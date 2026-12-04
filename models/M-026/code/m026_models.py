"""M-026 model wrappers. Every model exposes fit(df) -> self and predict(df) -> DataFrame[q25, q50, q75] in PERCENT
(crush models: the ratio). Targets are modelled on log(y + 0.1) (move) / log(y) (crush); quantiles are equivariant under
that monotone transform, so back-transforming a log-quantile gives the quantile of y.

    A1  OLSMove        pooled OLS on log|move| + homoscedastic training-residual quantiles
    A2  GBMPoint       HistGradientBoosting squared error on log|move| (point only: q50 column, q25/q75 NaN)
    A3  GBMQuant       HistGradientBoosting quantile loss q25/q50/q75 on log|move| (crossings sorted away)
    S1  StackIV        OLS on log|move| over [stage-A q50, B1x, B1, IV state] fit on IV-era rows + residual quantiles
    S3  GBMQuant(iv)   A3 with the IV features added (missing before 2024-08; trees route NaN)
    KO  CrushOLS       OLS on log crush + residual quantiles      KG  GBMQuant on log crush (IV era)
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from m026_common import LOG_EPS, QS, SEED, from_log, to_log

SECTORS = ["Communication Services", "Consumer Discretionary", "Consumer Staples", "Energy", "Financials",
           "Health Care", "Industrials", "Information Technology", "Materials", "Real Estate", "Utilities", "?"]
SESSIONS = ["after_close", "before_open", "during_market"]
SIZES = ["mega", "large", "mid", "small", "?"]

MOVE_NUM = ["prev_med8", "prev_disp8", "n_prev", "prev_last", "prev_scaled8", "base_vol", "pre21", "abs_pre21",
            "days_since_last", "log_mcap_pit", "log_adv63", "mkt_rv21", "is_q4"]
CAT = ["sector", "session"]
IV_NUM = ["iv", "iv_pctile", "iv_hv", "iv_runup", "B1", "B1x"]
CRUSH_NUM = ["iv", "iv_pctile", "iv_hv", "iv_runup", "B1", "B1x", "a_q50", "prev_crush_med", "n_prev_crush",
             "base_vol", "prev_med8", "log_mcap_pit"]

GBM_GRID = [  # frozen by SPEC (6 configurations, learning rate 0.05, no early stopping); chosen once on 2020
    {"max_leaf_nodes": 15, "min_samples_leaf": 200, "max_iter": 300},
    {"max_leaf_nodes": 15, "min_samples_leaf": 800, "max_iter": 300},
    {"max_leaf_nodes": 31, "min_samples_leaf": 200, "max_iter": 300},
    {"max_leaf_nodes": 31, "min_samples_leaf": 800, "max_iter": 300},
    {"max_leaf_nodes": 15, "min_samples_leaf": 400, "max_iter": 600},
    {"max_leaf_nodes": 31, "min_samples_leaf": 400, "max_iter": 150},
]
CRUSH_GBM = {"max_leaf_nodes": 7, "min_samples_leaf": 60, "max_iter": 150}


def _codes(s, cats):
    m = {c: i for i, c in enumerate(cats)}
    return s.map(lambda x: m.get(x, m.get("?", len(cats) - 1))).astype(float).to_numpy()


def _qframe(index, q25, q50, q75):
    a = np.vstack([q25, q50, q75]).T
    if np.isfinite(a).all(axis=1).any():
        a = np.sort(a, axis=1)            # remove quantile crossings
    return pd.DataFrame(a, index=index, columns=["q25", "q50", "q75"])


# ------------------------------------------------------------------ OLS family
class _OLSBase:
    """Least squares on a design built by `design(df, fit)`; residual quantiles give the band."""

    def __init__(self):
        self.beta = None
        self.rq = None
        self.stats = {}
        self.cols = []

    def design(self, df, fit):                      # pragma: no cover - abstract
        raise NotImplementedError

    def target(self, df):                           # pragma: no cover - abstract
        raise NotImplementedError

    def inverse(self, z):                           # pragma: no cover - abstract
        raise NotImplementedError

    def fit(self, df):
        X = self.design(df, fit=True)
        z = self.target(df)
        ok = np.isfinite(X).all(axis=1) & np.isfinite(z)
        X, z = X[ok], z[ok]
        self.beta, *_ = np.linalg.lstsq(X, z, rcond=None)
        r = z - X @ self.beta
        self.rq = {q: float(np.quantile(r, q)) for q in QS}
        self.n_fit = int(ok.sum())
        self.resid_sd = float(np.std(r, ddof=X.shape[1]))
        return self

    def predict(self, df):
        X = self.design(df, fit=False)
        zh = X @ self.beta
        return _qframe(df.index, *(self.inverse(zh + self.rq[q]) for q in QS))

    def coef_table(self, df=None):
        return dict(zip(self.cols, (float(b) for b in self.beta)))


def _imp(self, df, col, fit, transform=None, flag=True):
    """Impute col with its training median (+ missing flag); returns list of arrays and names."""
    x = df[col].to_numpy(float)
    if transform is not None:
        with np.errstate(divide="ignore", invalid="ignore"):
            x = transform(x)
    if fit:
        self.stats[col] = float(np.nanmedian(x)) if np.isfinite(x).any() else 0.0
    miss = ~np.isfinite(x)
    x = np.where(miss, self.stats[col], x)
    out, names = [x], [col]
    if flag:
        out.append(miss.astype(float))
        names.append(col + "_missing")
    return out, names


class OLSMove(_OLSBase):
    """A1: pooled OLS on log(|move| + 0.1) with move-only features."""

    def design(self, df, fit):
        cols, names = [np.ones(len(df))], ["const"]
        spec = [("prev_med8", lambda x: np.log(x + LOG_EPS), True), ("prev_disp8", None, True),
                ("prev_last", lambda x: np.log(x + LOG_EPS), False),
                ("prev_scaled8", lambda x: np.log(x + LOG_EPS), True),
                ("base_vol", lambda x: np.log(np.maximum(x, 0.05)), True),
                ("pre21", lambda x: np.clip(x, -0.5, 1.0), False), ("abs_pre21", lambda x: np.clip(x, 0, 1.0), False),
                ("days_since_last", lambda x: np.log(np.clip(x, 20, 400)), True),
                ("log_mcap_pit", None, True), ("log_adv63", None, False),
                ("mkt_rv21", lambda x: np.log(np.maximum(x, 3.0)), False)]
        for col, tr, fl in spec:
            a, n = _imp(self, df, col, fit, tr, fl)
            cols += a
            names += n
        cols.append(df["is_q4"].astype(float).to_numpy())
        names.append("is_q4")
        cols.append(np.minimum(df["n_prev"].fillna(0).to_numpy(float), 8) / 8.0)
        names.append("n_prev_frac")
        for s in SESSIONS[1:]:
            cols.append((df["session"] == s).astype(float).to_numpy())
            names.append("session_" + s)
        for s in SECTORS[:-1]:
            if s == "Industrials":
                continue                                   # reference sector
            cols.append((df["sector"] == s).astype(float).to_numpy())
            names.append("sector_" + s)
        self.cols = names
        return np.column_stack(cols)

    def target(self, df):
        return to_log(df["y_move"].to_numpy(float))

    def inverse(self, z):
        return from_log(z)


class StackIV(_OLSBase):
    """S1: log|move| on log stage-A q50, log B1x, log B1, iv_pctile, log iv_hv, log iv_runup, session."""

    def design(self, df, fit):
        a = np.log(df["a_q50"].to_numpy(float) + LOG_EPS)
        cols = [np.ones(len(df)), a, np.log(df["B1x"].to_numpy(float)), np.log(df["B1"].to_numpy(float))]
        names = ["const", "log_a_q50", "log_B1x", "log_B1"]
        for col, tr in (("iv_pctile", None), ("iv_hv", np.log), ("iv_runup", np.log)):
            x, n = _imp(self, df, col, fit, tr, flag=False)
            cols += x
            names += n
        for s in SESSIONS[1:]:
            cols.append((df["session"] == s).astype(float).to_numpy())
            names.append("session_" + s)
        self.cols = names
        return np.column_stack(cols)

    def target(self, df):
        return to_log(df["y_move"].to_numpy(float))

    def inverse(self, z):
        return from_log(z)

    def predict(self, df):
        out = super().predict(df)
        bad = ~(np.isfinite(df["a_q50"]) & np.isfinite(df["B1x"]) & np.isfinite(df["B1"])).to_numpy()
        out.loc[bad] = np.nan                               # S1 is undefined without its three anchors
        return out


class CrushOLS(_OLSBase):
    """KO: log crush on log K2 (IV_pre/IV), log(B1x/B1), iv_pctile, log iv_hv, log(stage-A q50 / B1x), session, size."""

    def design(self, df, fit):
        k2 = np.log(df["iv_pre"].to_numpy(float) / df["iv"].to_numpy(float))
        xb = np.log(df["B1x"].to_numpy(float) / df["B1"].to_numpy(float))
        mi = np.log((df["a_q50"].to_numpy(float) + LOG_EPS) / df["B1x"].to_numpy(float))
        cols = [np.ones(len(df)), k2, xb, mi]
        names = ["const", "log_K2", "log_B1x_over_B1", "log_model_over_B1x"]
        for col, tr in (("iv_pctile", None), ("iv_hv", np.log)):
            x, n = _imp(self, df, col, fit, tr, flag=False)
            cols += x
            names += n
        for s in SESSIONS[1:]:
            cols.append((df["session"] == s).astype(float).to_numpy())
            names.append("session_" + s)
        for s in ("large", "mid", "small"):
            cols.append((df["size"] == s).astype(float).to_numpy())
            names.append("size_" + s)
        self.cols = names
        return np.column_stack(cols)

    def target(self, df):
        return np.log(df["y_crush"].to_numpy(float))

    def inverse(self, z):
        return np.exp(z)

    def predict(self, df):
        out = super().predict(df)
        bad = ~(np.isfinite(df["iv_pre"]) & np.isfinite(df["iv"]) & np.isfinite(df["B1x"]) & np.isfinite(df["B1"])
                & np.isfinite(df["a_q50"])).to_numpy()
        out.loc[bad] = np.nan
        return out


# ------------------------------------------------------------------ gradient boosting
def _gbm_matrix(df, num, cat=CAT):
    X = [df[c].astype(float).to_numpy() for c in num]
    if "sector" in cat:
        X.append(_codes(df["sector"].fillna("?"), SECTORS))
    if "session" in cat:
        X.append(_codes(df["session"].fillna("after_close"), SESSIONS))
    return np.column_stack(X), [len(num) + i for i in range(len(cat))]


class GBMQuant:
    """A3 / S3 / KG: one HistGradientBoosting quantile model per quantile on the log target."""

    def __init__(self, num, cfg, target="move", cat=CAT, threads=None):
        self.num, self.cfg, self.target_kind, self.cat = list(num), dict(cfg), target, list(cat)
        self.models = {}

    def _z(self, df):
        y = df["y_move" if self.target_kind == "move" else "y_crush"].to_numpy(float)
        return to_log(y) if self.target_kind == "move" else np.log(y)

    def _inv(self, z):
        return from_log(z) if self.target_kind == "move" else np.exp(z)

    def fit(self, df):
        from sklearn.ensemble import HistGradientBoostingRegressor
        X, catidx = _gbm_matrix(df, self.num, self.cat)
        z = self._z(df)
        ok = np.isfinite(z)
        self.n_fit = int(ok.sum())
        for q in QS:
            m = HistGradientBoostingRegressor(loss="quantile", quantile=q, learning_rate=0.05,
                                              max_iter=self.cfg["max_iter"],
                                              max_leaf_nodes=self.cfg["max_leaf_nodes"],
                                              min_samples_leaf=self.cfg["min_samples_leaf"], l2_regularization=1.0,
                                              categorical_features=catidx or None, early_stopping=False,
                                              random_state=SEED)
            m.fit(X[ok], z[ok])
            self.models[q] = m
        return self

    def predict(self, df):
        X, _ = _gbm_matrix(df, self.num, self.cat)
        return _qframe(df.index, *(self._inv(self.models[q].predict(X)) for q in QS))

    def feature_names(self):
        return self.num + self.cat


class GBMPoint:
    """A2: HistGradientBoosting squared error on log|move|; point forecast only (q50 column)."""

    def __init__(self, num, cfg, cat=CAT):
        self.num, self.cfg, self.cat = list(num), dict(cfg), list(cat)

    def fit(self, df):
        from sklearn.ensemble import HistGradientBoostingRegressor
        X, catidx = _gbm_matrix(df, self.num, self.cat)
        z = to_log(df["y_move"].to_numpy(float))
        ok = np.isfinite(z)
        self.model = HistGradientBoostingRegressor(loss="squared_error", learning_rate=0.05,
                                                   max_iter=self.cfg["max_iter"],
                                                   max_leaf_nodes=self.cfg["max_leaf_nodes"],
                                                   min_samples_leaf=self.cfg["min_samples_leaf"],
                                                   l2_regularization=1.0, categorical_features=catidx or None,
                                                   early_stopping=False, random_state=SEED)
        self.model.fit(X[ok], z[ok])
        return self

    def predict(self, df):
        X, _ = _gbm_matrix(df, self.num, self.cat)
        q50 = from_log(self.model.predict(X))
        nan = np.full(len(df), np.nan)
        return pd.DataFrame({"q25": nan, "q50": q50, "q75": nan}, index=df.index)


# ------------------------------------------------------------------ baselines fitted on a training window
class SectorSizeRate:
    """B3: training-window empirical q25/q50/q75 of |move| by sector x size (n >= 30), else sector, else all."""

    def __init__(self, min_n=30):
        self.min_n = min_n

    def fit(self, df):
        y = df["y_move"]
        self.cell = {k: g.quantile(list(QS)).to_numpy() for k, g in y.groupby([df["sector"], df["size"]])
                     if len(g) >= self.min_n}
        self.sec = {k: g.quantile(list(QS)).to_numpy() for k, g in y.groupby(df["sector"]) if len(g) >= self.min_n}
        self.all = y.quantile(list(QS)).to_numpy()
        return self

    def predict(self, df):
        out = np.empty((len(df), 3))
        for i, (s, z) in enumerate(zip(df["sector"], df["size"])):
            out[i] = self.cell.get((s, z), self.sec.get(s, self.all))
        return pd.DataFrame(out, index=df.index, columns=["q25", "q50", "q75"])


class ScaledImplied:
    """B1k: q_p = k_p * B1, k_p = the B1-weighted p-quantile of y/B1 on training rows (pinball-optimal per quantile;
    k_0.5 is the MAE-optimal scale)."""

    def __init__(self, col="B1"):
        self.col = col

    def fit(self, df):
        y, x = df["y_move"].to_numpy(float), df[self.col].to_numpy(float)
        ok = np.isfinite(y) & np.isfinite(x) & (x > 0)
        r, w = y[ok] / x[ok], x[ok]
        o = np.argsort(r)
        cw = np.cumsum(w[o]) / w.sum()
        self.k = {q: float(r[o][min(np.searchsorted(cw, q), len(r) - 1)]) for q in QS}
        self.n_fit = int(ok.sum())
        return self

    def predict(self, df):
        x = df[self.col].to_numpy(float)
        return pd.DataFrame({"q25": self.k[0.25] * x, "q50": self.k[0.5] * x, "q75": self.k[0.75] * x},
                            index=df.index)


class RatioBand:
    """Crush baselines K0/K1/K2: a point (column or constant) with a band from training ratio quantiles y/point."""

    def __init__(self, kind):
        self.kind = kind                                     # 'K0' | 'K1' | 'K2'

    def point(self, df):
        if self.kind == "K0":
            return np.full(len(df), self.k0)
        if self.kind == "K1":
            p = df["prev_crush_med"].to_numpy(float)
            return np.where(np.isfinite(p), p, self.k0)
        return (df["iv_pre"] / df["iv"]).to_numpy(float)

    def fit(self, df):
        y = df["y_crush"].to_numpy(float)
        self.k0 = float(np.nanmedian(y))
        p = self.point(df)
        ok = np.isfinite(y) & np.isfinite(p) & (p > 0)
        r = y[ok] / p[ok]
        self.rq = {q: float(np.quantile(r, q)) for q in QS}
        # the point forecast itself stays the baseline's own number; the band rescales it
        return self

    def predict(self, df):
        p = self.point(df)
        return pd.DataFrame({"q25": p * self.rq[0.25], "q50": p, "q75": p * self.rq[0.75]}, index=df.index)


def halfnormal_frame(df, col):
    """B1 / B1x as quantile frames: point is E|move| -> q_p = point / sqrt(2/pi) * z_p; MAE uses the point itself."""
    from m026_common import halfnormal_q
    x = df[col].to_numpy(float)
    return pd.DataFrame({"q25": halfnormal_q(x, 0.25), "q50": halfnormal_q(x, 0.5), "q75": halfnormal_q(x, 0.75),
                         "point": x}, index=df.index)
