"""M-025 variants (SPEC.md): B0 climatology, B1 persistence, B2 six-flag incumbent, M1 logistic,
M2/M3 Gaussian HMM (2/3 states), M4/M5 Gaussian mixture (2/3 components).

Every fitted object is a plain dict of numbers (JSON-serialisable), so the nightly --score path needs
neither sklearn pickles nor a refit. sklearn is used only to FIT the logistic and mixture models.

Fold geometry (row positions on the SPY panel, c = first test row):
  fit rows   [0, c)          features known by c-1 -> scaler, HMM and GMM fits
  label rows [0, c-22]       t + 21 < c (label matured before the test year) -> logistic fits, readouts
  test rows  [c, e)
"""
from __future__ import annotations

import math

import numpy as np

import hmm as HMM

SEED = 20261016
C_L2 = 1.0
REG = 1e-3
N_RESTARTS = 10
N_ITER = 500
TOL = 1e-6
VARIANTS = ["B0", "B1", "B2", "M1", "M2", "M3", "M4", "M5"]
NAMES = {"B0": "Climatology (base rate)", "B1": "Persistence logistic (VIX pct + SPY 21d)",
         "B2": "Six-flag count logistic (incumbent)", "M1": "Logistic baseline (11 features)",
         "M2": "HMM 2-state", "M3": "HMM 3-state", "M4": "Gaussian mixture 2", "M5": "Gaussian mixture 3"}
STATE_LABELS = {2: ["calm", "stress"], 3: ["calm", "caution", "stress"]}


def sigmoid(z):
    return 1.0 / (1.0 + np.exp(-np.clip(z, -40, 40)))


# ------------------------------------------------------------------ pieces
def fit_scaler(X):
    mu = np.nanmean(X, axis=0)
    sd = np.nanstd(X, axis=0)
    sd[sd == 0] = 1.0
    return {"mu": mu.tolist(), "sd": sd.tolist()}


def apply_scaler(sc, X):
    return (np.asarray(X, float) - np.asarray(sc["mu"])) / np.asarray(sc["sd"])


def fit_logit(Z, y):
    from sklearn.linear_model import LogisticRegression
    ok = ~(np.isnan(Z).any(axis=1) | np.isnan(y))
    if ok.sum() < 50 or len(np.unique(y[ok])) < 2:
        return None
    m = LogisticRegression(C=C_L2, penalty="l2", solver="lbfgs", max_iter=5000).fit(Z[ok], y[ok])
    return {"coef": m.coef_[0].tolist(), "intercept": float(m.intercept_[0]), "n": int(ok.sum())}


def predict_logit(L, Z):
    if L is None:
        return np.full(len(Z), np.nan)
    p = sigmoid(np.asarray(Z, float) @ np.asarray(L["coef"]) + L["intercept"])
    p[np.isnan(np.asarray(Z, float)).any(axis=1)] = np.nan
    return p


def fit_gmm(Z, K):
    from sklearn.mixture import GaussianMixture
    ok = ~np.isnan(Z).any(axis=1)
    g = GaussianMixture(n_components=K, covariance_type="full", reg_covar=REG, n_init=N_RESTARTS,
                        max_iter=N_ITER, tol=TOL, random_state=SEED).fit(Z[ok])
    return {"K": K, "weights": g.weights_.tolist(), "means": g.means_.tolist(),
            "covars": g.covariances_.tolist(), "converged": bool(g.converged_), "n_iter": int(g.n_iter_),
            "lower_bound": float(g.lower_bound_)}


def gmm_post(G, Z):
    lg = HMM.log_gauss(np.asarray(Z, float), np.asarray(G["means"]), np.asarray(G["covars"]))
    lg = lg + np.log(np.asarray(G["weights"]))[None, :]
    lg -= lg.max(axis=1, keepdims=True)
    w = np.exp(lg)
    w /= w.sum(axis=1, keepdims=True)
    w[np.isnan(np.asarray(Z, float)).any(axis=1)] = np.nan
    return w


def fit_hmm(Z, K):
    m = HMM.GaussianHMM(n_states=K, reg_covar=REG, n_iter=N_ITER, tol=TOL, n_restarts=N_RESTARTS,
                        seed=SEED).fit(Z)
    return m


def order_states(means, vix_col):
    """Ascending in the vix_log mean: state 0 = calm ... last = stress."""
    return np.argsort(np.asarray(means)[:, vix_col])


def readout(W, y):
    """Regime-conditional base rates r_j = sum w_j y / sum w_j over labelled rows."""
    ok = ~(np.isnan(W).any(axis=1) | np.isnan(y))
    W, y = W[ok], y[ok]
    base = float(y.mean()) if len(y) else float("nan")
    mass = W.sum(axis=0)
    r = np.where(mass >= 1.0, (W * y[:, None]).sum(axis=0) / np.maximum(mass, 1e-12), base)
    return r.tolist(), mass.tolist()


# ------------------------------------------------------------------ one fold
def fit_fold(X, ys: dict, c, flag=None, vix_col=0, persist_cols=(1, 2), with_mix=True):
    """X: (T, d) raw features for the WHOLE panel (only rows < c are used to fit).
    ys: {'y': array(T), 'y_s1': array(T)}. flag: (T,) six-flag count or None. Returns a fit dict."""
    T = len(X)
    fit_idx = np.arange(0, c)
    lab_idx = np.arange(0, max(c - 21, 0))                  # pos + 21 < c
    sc = fit_scaler(X[fit_idx])
    Z = apply_scaler(sc, X)
    out = {"c": int(c), "scaler": sc, "n_fit": int(len(fit_idx)), "n_lab": int(len(lab_idx)), "labels": {}}
    pc = list(persist_cols)
    if with_mix:
        hm = {}
        for K in (2, 3):
            m = fit_hmm(Z[fit_idx], K)
            m.reorder(order_states(m.means_, vix_col))
            hm[K] = m
        gm = {}
        for K in (2, 3):
            g = fit_gmm(Z[fit_idx], K)
            o = order_states(g["means"], vix_col)
            g["weights"] = [g["weights"][i] for i in o]
            g["means"] = [g["means"][i] for i in o]
            g["covars"] = [g["covars"][i] for i in o]
            gm[K] = g
        out["hmm"] = {K: hm[K].to_dict() for K in hm}
        out["gmm"] = gm
        # causal state probabilities on the labelled rows (filter over [0, c): uses x up to c-1 only)
        filt = {K: hm[K].filter(Z[:c]) for K in hm}
        post = {K: gmm_post(gm[K], Z[:c]) for K in gm}
    for lab, yv in ys.items():
        y = np.asarray(yv, float)
        yl = y[lab_idx]
        L = {"base": float(np.nanmean(yl)), "n_pos": int(np.nansum(yl))}
        L["M1"] = fit_logit(Z[lab_idx], yl)
        L["B1"] = fit_logit(Z[lab_idx][:, pc], yl)
        if flag is not None:
            fl = np.asarray(flag, float)[lab_idx][:, None]
            okf = ~np.isnan(fl[:, 0])
            L["B2"] = fit_logit(fl[okf], yl[okf]) if okf.sum() >= 252 else None
        else:
            L["B2"] = None
        if with_mix:
            for K, key in ((2, "M2"), (3, "M3")):
                r, mass = readout(filt[K][lab_idx], yl)
                L[key] = {"r": r, "mass": mass}
            for K, key in ((2, "M4"), (3, "M5")):
                r, mass = readout(post[K][lab_idx], yl)
                L[key] = {"r": r, "mass": mass}
        out["labels"][lab] = L
    return out


def predict_fold(fit, X, rows, flag=None, persist_cols=(1, 2), label="y", e=None):
    """Probabilities for every variant on `rows` (positions). HMM filters run over [0, e) so the state
    at row t uses x_0..x_t only."""
    rows = np.asarray(rows)
    e = int(rows.max()) + 1 if e is None else int(e)
    Z = apply_scaler(fit["scaler"], X)
    L = fit["labels"][label]
    pc = list(persist_cols)
    out = {"B0": np.full(len(rows), L["base"])}
    out["M1"] = predict_logit(L["M1"], Z[rows])
    out["B1"] = predict_logit(L["B1"], Z[rows][:, pc])
    if flag is not None and L.get("B2") is not None:
        out["B2"] = predict_logit(L["B2"], np.asarray(flag, float)[rows][:, None])
    else:
        out["B2"] = np.full(len(rows), np.nan)
    states = {}
    if "hmm" in fit:
        for K, key in ((2, "M2"), (3, "M3")):
            m = HMM.GaussianHMM.from_dict(fit["hmm"][K] if K in fit["hmm"] else fit["hmm"][str(K)])
            f = m.filter(Z[:e])[rows]
            out[key] = f @ np.asarray(L[key]["r"])
            states[key] = f
        for K, key in ((2, "M4"), (3, "M5")):
            g = fit["gmm"][K] if K in fit["gmm"] else fit["gmm"][str(K)]
            w = gmm_post(g, Z[rows])
            out[key] = w @ np.asarray(L[key]["r"])
            states[key] = w
    return out, states
