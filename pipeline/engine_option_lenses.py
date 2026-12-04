#!/usr/bin/env python3
"""engine_option_lenses.py — Model Lab v2: six option lenses over one row per symbol.

Spec: valuation-models/OPTION_LENS_SPEC.md. Background: OPTION_MODELS_ASSESSMENT.md.

WHY THIS EXISTS. The Model Lab tab ran five faces (Pricer / Smile / Event / Density /
Edge) that each held one or two good numbers and told the reader nothing about which to
act on. This engine inverts every one of them into the same shape ◆ Capital uses:

    IMPLIED (what the option price charges)  vs  DELIVERED (what the underlying has done)
    -> HURDLE = implied - delivered, POSITIVE = the option charges more than delivered
    -> H %ile (that hurdle's rank inside its own lens)  -> one-word READ

Six lenses: V Vol · E Event · S Skew & tails · T Term & reversion · F Surface ·
X Exercise & carry (context-only, never a verdict). Auto = Event when the earnings
decomposition exists and the date sits inside the far expiry, else Vol.

TWO MODELS ARE NEW HERE, and they are the only two the assessment found worth adding:
  HAR-RV (Corsi) — the Vol lens's DELIVERED side. The shipped VRP compares implied vol
      with PAST realised vol; the honest hurdle compares it with FORECAST realised vol
      over the same 21 sessions the seller is actually short.
  AR(1) on each name's own IV history — the Term lens. Gives phi, a half-life in
      sessions, and the IV the name is expected to carry in 21 sessions.

NOTHING ELSE IS NEW. Every other field is read off models.json / options.json /
options_wings.json and re-labelled into the lens grammar. No new data source, no
network call, no billed request: everything below is on disk.

HEAT ONLY WHERE MEASURED. Two cells in this whole file have a measured forward edge
(options_audit.json, 141k symbol-days, date-clustered block bootstrap): sell when
VRP > 8 (+1.27 vol pts over always-selling) and buy when IV sits in its bottom decile
(+2.76). They are carried into lenses[].evidence with their CIs. Every other lens is
"none" or "untested" with the calendar reason attached, and the face must not shade it.

DELIBERATE OMISSION: no theoretical-price-vs-market column anywhere. That is the
fair-value mistake in options clothing — it restates the vol input and reads as a signal.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import math
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config                      # noqa: E402

OUT = config.WEB_DATA_DIR / "option_lenses.json"
VALIDATION = config.ROOT / "valuation-models" / "option_lenses_validation.json"

# ---- HAR-RV settings -----------------------------------------------------------
FWD = 21                 # sessions of realised vol the option seller is short
HAR_YEARS = 3            # pooled fit window (chronological)
HAR_TRAIN_YEARS = 2      # first 2 of the 3 -> train; the 3rd is the held-out year
HAR_LAGS = (1, 5, 22)    # Corsi's daily / weekly / monthly components
RV_CLIP = (1.0, 300.0)   # vol pts: keeps a handful of blow-ups from owning the OLS
FCST_CLIP = (1.0, 200.0)
EWMA_LAMBDA = 0.94       # RiskMetrics fallback

# ---- the VALIDATED HAR object (M-006 finding H-1) -------------------------------
# option_lenses_validate.py fit A, frozen on the 3 years ending at the first IV-history
# date and scored strictly out-of-sample (option_lenses_validation.json -> panel.
# har_coef_frozen). Vector order = [const, rv1, rv5, rv22]. Its regressors are
# CLOSE-TO-CLOSE uncentred RV, sqrt(252 * mean(r^2 over n sessions)) * 100 — NOT the
# Yang-Zhang components the rolling refit uses — so each vector is only ever applied to
# its own regressors and the two are compared on FORECASTS, never coefficient by
# coefficient. Never edit these numbers in place: a new validated fit gets a new version.
# From M-006 v1.2 (decision D-004, 2026-10-26) this is the ONLY vector the nightly run uses.
FROZEN_HAR = {
    "version": "M-006-HAR-v1-frozen-2024-08-14",
    "coef": [10.13232, 0.03276, 0.09428, 0.58941],
    "regressors": "close-to-close uncentred RV over 1/5/22 sessions",
    "fit_window": ["2021-08-14", "2024-08-14"],      # end exclusive
    "n_fit": 443884,
    "source": "valuation-models/option_lenses_validation.json panel.har_coef_frozen",
}
COEF_KEYS = ("const", "rv1", "rv5", "rv22")
HOLDOUT_TRAIN_FRAC = 2 / 3   # experiment only: first 2/3 of dates train the refit, last 1/3 scores
HAR_HISTORY = config.ROOT / "models" / "M-006" / "coef_history.jsonl"
EXPERIMENT_DIR = config.ROOT / "models" / "M-006" / "experiments"
# D-004 (owner-approved 2026-10-26): the nightly path runs FROZEN_HAR and nothing else.
MODEL_VERSION = "v1.2"
DEPLOY_RULE = ("frozen validated coefficients (FROZEN_HAR) on every nightly run — no "
               "re-fit on this path (D-004, 2026-10-26); the v1.1 rolling Yang-Zhang refit "
               "runs only under --har-refit-experiment and never writes option_lenses.json")

# ---- AR(1) settings ------------------------------------------------------------
AR_WINDOW = 252          # sessions of own IV history
AR_MIN_OBS = 120
PHI_CLIP = (0.5, 0.999)

# ---- gate (playbook order: spread first) ---------------------------------------
GATE_SPREAD_MAX = 8.0
GATE_OI_MIN = 2000
GATE_VOL_MIN = 200


# ------------------------------------------------------------------ small helpers
def _r(v, nd=2):
    """Round for JSON, dropping anything non-finite. Nulls stay null."""
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return round(f, nd)


def _load_json(p):
    try:
        return json.loads(Path(p).read_text())
    except (OSError, ValueError):
        return None


def _ord(p) -> str:
    """'2nd', '11th', '90th' — percentiles are read aloud in the Read strings."""
    n = int(round(float(p)))
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def _grp_pos(sym: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Row position inside each symbol block and that block's length.

    The frame is sorted by (symbol, date), so a rolling window computed over the WHOLE
    column is correct everywhere except the first n-1 rows of each block, which this
    lets us invalidate in one vectorised step instead of 614 groupby calls.
    """
    n = len(sym)
    starts = np.flatnonzero(np.r_[True, sym[1:] != sym[:-1]])
    lens = np.diff(np.r_[starts, n])
    pos = np.arange(n) - np.repeat(starts, lens)
    return pos, np.repeat(lens, lens)


# ------------------------------------------------------------------ lens V: HAR-RV
def _qlike(actual_pts: np.ndarray, fcst_pts: np.ndarray) -> np.ndarray:
    """QLIKE on the variance scale (Patton 2011), inputs in annualised vol points."""
    a = (np.asarray(actual_pts, float) / 100.0) ** 2
    f = (np.asarray(fcst_pts, float) / 100.0) ** 2
    return a / f - np.log(a / f) - 1.0


def _har_frame(universe: set[str]) -> dict | None:
    """Every per-row array the frozen forecast, its monitor and the refit experiment share.

    Rows are (symbol, date) over the last HAR_YEARS + 0.7 years, sorted by symbol then date.
    lr = close-to-close log return; the close-to-close uncentred RV over 1/5/22 sessions,
    sqrt(252 * mean(r^2 over n)) * 100, is X_cc — the regressors FROZEN_HAR was fitted and
    validated on. rv20 (naive baseline) and fwd (the TARGET) are close-to-close exactly as
    options_audit.json defines the seller's liability: lr.rolling(21).std()*sqrt(252)*100,
    shifted -21. None when there is no OHLC parquet or no row for the universe.
    """
    try:
        df = pd.read_parquet(config.OHLCV_PARQUET,
                             columns=["symbol", "date", "open", "high", "low", "close"],
                             filters=[("symbol", "in", universe)])
    except (OSError, ValueError) as e:
        print(f"  WARN: no OHLC parquet ({type(e).__name__}) — HAR skipped", flush=True)
        return None
    if df.empty:
        return None

    last_date = df["date"].max()
    df = df[df["date"] >= last_date - pd.Timedelta(days=int(365.25 * (HAR_YEARS + 0.7)))]
    df = df.sort_values(["symbol", "date"], kind="stable").reset_index(drop=True)

    o_, h_, l_, c_ = (df[k].to_numpy(dtype=float).copy()
                      for k in ("open", "high", "low", "close"))
    sym = df["symbol"].to_numpy()
    pos, glen = _grp_pos(sym)
    bad = ~(np.isfinite(o_) & np.isfinite(h_) & np.isfinite(l_) & np.isfinite(c_)) \
        | (o_ <= 0) | (h_ <= 0) | (l_ <= 0) | (c_ <= 0)

    prev_c = np.r_[np.nan, c_[:-1]]
    with np.errstate(divide="ignore", invalid="ignore"):
        lr = np.log(c_ / prev_c)
        ovn = np.log(o_ / prev_c)                                  # overnight
        oc = np.log(c_ / o_)                                       # open-to-close
        rs = np.log(h_ / c_) * np.log(h_ / o_) + np.log(l_ / c_) * np.log(l_ / o_)
    first = pos == 0
    for arr in (lr, ovn):
        arr[first] = np.nan
    for arr in (lr, ovn, oc, rs):
        arr[bad] = np.nan
        arr[~np.isfinite(arr)] = np.nan

    def roll_mean(a, n, need):
        """Rolling mean over n rows, invalidated wherever the window crosses a symbol."""
        s = pd.Series(a).rolling(n, min_periods=n).mean().to_numpy()
        s[pos < need] = np.nan
        return s

    # naive baseline + the target, both close-to-close (the audit's ruler)
    rv20 = pd.Series(lr).rolling(20, min_periods=20).std().to_numpy() * math.sqrt(252) * 100
    rv20[pos < 20] = np.nan
    fwd = pd.Series(lr).rolling(FWD, min_periods=FWD).std().to_numpy() * math.sqrt(252) * 100
    fwd = np.r_[fwd[FWD:], np.full(FWD, np.nan)]                  # shift(-FWD)
    fwd[pos > glen - 1 - FWD] = np.nan                            # window crosses a symbol

    lr2 = lr ** 2
    cc = {}
    for n in HAR_LAGS:
        with np.errstate(invalid="ignore"):
            cc[n] = np.sqrt(roll_mean(lr2, n, n) * 252.0) * 100.0
    X_cc = np.column_stack([np.ones(len(df))] + [cc[n] for n in HAR_LAGS])
    # EWMA(0.94) as a benchmark: the same recursion as the fallback in har_forecast()
    codes = pd.factorize(sym)[0]
    ew = pd.Series(lr2).groupby(codes).transform(
        lambda s: s.ewm(alpha=1 - EWMA_LAMBDA, adjust=False, min_periods=20).mean())
    with np.errstate(invalid="ignore"):
        ewma = np.sqrt(ew.to_numpy(dtype=float) * 252.0) * 100.0
    return {"df": df, "sym": sym, "pos": pos, "dates": df["date"].to_numpy(),
            "last_date": last_date, "lr": lr, "ovn": ovn, "oc": oc, "rs": rs,
            "roll_mean": roll_mean, "rv20": rv20, "fwd": fwd, "X_cc": X_cc, "ewma": ewma}


def _score(yt: np.ndarray, cands: dict) -> dict:
    """RMSE / MAE / bias / R2 / QLIKE per candidate on one common set of matured rows,
    each forecast clipped to FCST_CLIP exactly as deployed."""
    sst = float(((yt - yt.mean()) ** 2).sum())
    out = {}
    for k, f in cands.items():
        fc = np.clip(f, *FCST_CLIP)
        e = fc - yt
        out[k] = {"rmse": round(float(np.sqrt((e ** 2).mean())), 3),
                  "mae": round(float(np.abs(e).mean()), 3),
                  "bias": round(float(e.mean()), 3),
                  "r2": round(1.0 - float((e ** 2).sum()) / sst, 4) if sst > 0 else None,
                  "qlike": round(float(np.mean(_qlike(yt, fc))), 5),
                  "n": int(len(yt))}
    return out


def _frozen_oos_monitor(F: dict, frozen_vec: np.ndarray) -> dict | None:
    """Champion monitor, no fitting: the FROZEN coefficients against EWMA(0.94) and naive
    RV20 on every matured row dated on/after the frozen fit window's end — data the frozen
    set never saw, so this is a genuine out-of-sample read that lengthens by one session a
    night. Two windows: everything since the fit end, and the latest 252 matured sessions
    (the drift-sensitive one). Overlapping 21-session targets make these fit statistics,
    not significance tests."""
    X_cc, fwd, rv20, ewma, dates = F["X_cc"], F["fwd"], F["rv20"], F["ewma"], F["dates"]
    lo, hi = RV_CLIP
    oos_from = np.datetime64(FROZEN_HAR["fit_window"][1])
    ok = (np.isfinite(X_cc).all(axis=1) & np.isfinite(fwd) & np.isfinite(rv20)
          & np.isfinite(ewma) & (dates >= oos_from)
          & (X_cc[:, 1:] >= lo).all(axis=1) & (X_cc[:, 1:] <= hi).all(axis=1)
          & (fwd >= lo) & (fwd <= hi))
    if ok.sum() < 500:
        return None
    pred = X_cc @ frozen_vec
    udates = np.unique(dates[ok])
    out = {}
    for name, d0 in (("since_fit_end", udates[0]), ("last_252", udates[max(len(udates) - 252, 0)])):
        m = ok & (dates >= d0)
        out[name] = {"window": [str(pd.Timestamp(d0).date()), str(pd.Timestamp(udates[-1]).date())],
                     "n_dates": int(len(np.unique(dates[m]))),
                     "table": _score(fwd[m], {"frozen": pred[m], "ewma94": ewma[m],
                                              "naive_rv20": rv20[m]})}
    return out


def har_forecast(universe: set[str]) -> tuple[dict, dict]:
    """Pooled HAR-RV forecast of the next 21 sessions' realised vol, per symbol — FROZEN.

    DEPLOYED OBJECT (D-004, owner-approved 2026-10-26; M-006 v1.2). Every nightly run
    applies the VALIDATED coefficients FROZEN_HAR (pooled OLS fitted 2021-08-14..2024-08-14,
    scored out of sample in option_lenses_validation.json) to the close-to-close RV
    regressors they were fitted on. Nothing is re-fitted on this path. Until v1.1 the
    engine re-fitted a Yang-Zhang pooled OLS every run and deployed it whenever it beat the
    frozen set on an in-run holdout; that rolling refit was never validated in the form it
    shipped, so it now runs ONLY under `--har-refit-experiment` (har_refit_experiment(),
    which never writes option_lenses.json) as the registered next M-006 experiment.

    TARGET — close-to-close realised vol over the NEXT 21 sessions, annualised, EXACTLY as
    options_audit.json defines the seller's liability. Using the audit's own outcome is what
    keeps vol_hurdle comparable with the two measured cells.

    MONITOR — _frozen_oos_monitor(): frozen vs EWMA(0.94) vs naive RV20 (RMSE, MAE, bias,
    R2, QLIKE) on matured rows after the fit window, written to meta.har.oos_monitor and one
    line per run to models/M-006/coef_history.jsonl. No coefficient is estimated for it.

    FALLBACK — EWMA(lambda 0.94) on squared log returns wherever the regressors cannot be
    built; rv_fcst_basis records which ran.
    """
    t0 = time.time()
    F = _har_frame(universe)
    if F is None:
        return {}, {"basis": "unavailable"}
    df, sym, X_cc, rv20, lr = F["df"], F["sym"], F["X_cc"], F["rv20"], F["lr"]
    last_date = F["last_date"]
    frozen_vec = np.asarray(FROZEN_HAR["coef"], dtype=float)

    mon = _frozen_oos_monitor(F, frozen_vec)
    vec = [float(v) for v in frozen_vec]
    sha = hashlib.sha256(json.dumps(vec).encode()).hexdigest()[:12]
    diag = {
        "har_mode": "frozen",
        "coef_source": "frozen",
        "coef": dict(zip(COEF_KEYS, vec)),
        "coef_version": f"frozen-{FROZEN_HAR['fit_window'][1]}-{sha}",
        "coef_sha": sha,
        "model_version": MODEL_VERSION,
        "refit_coef": None,
        "frozen": {k: FROZEN_HAR[k] for k in ("version", "coef", "regressors",
                                              "fit_window", "n_fit")},
        "deploy_rule": DEPLOY_RULE,
        "regressors": "close-to-close uncentred RV 1/5/22",
        "oos_monitor": mon,
    }

    # ---- per-symbol forecast from each symbol's latest complete regressor row
    out: dict[str, dict] = {}
    have = np.isfinite(X_cc).all(axis=1)
    pred_all = X_cc @ frozen_vec
    for i in np.flatnonzero(have)[::-1]:          # frame is date-sorted inside each block
        s = sym[i]
        if s in out:
            continue
        out[s] = {"rv_fcst": float(np.clip(pred_all[i], *FCST_CLIP)),
                  "rv_fcst_basis": "HAR-RV frozen",
                  "rv1": float(X_cc[i, 1]), "rv5": float(X_cc[i, 2]), "rv22": float(X_cc[i, 3]),
                  "rv20_cc": float(rv20[i]) if np.isfinite(rv20[i]) else None}

    # ---- EWMA(0.94) fallback for anything HAR could not reach
    missing = set(universe) - set(out)
    if missing:
        sub = df[df["symbol"].isin(missing)]
        lr_s = pd.Series(lr, index=df.index)
        for s, g in sub.groupby("symbol", sort=False):
            r = lr_s.loc[g.index].dropna()
            if len(r) < 20:
                continue
            var = float(r.pow(2).ewm(alpha=1 - EWMA_LAMBDA, adjust=False).mean().iloc[-1])
            if var > 0:
                out[s] = {"rv_fcst": float(np.clip(math.sqrt(var * 252) * 100, *FCST_CLIP)),
                          "rv_fcst_basis": "EWMA(0.94)"}
    n_har = sum(1 for v in out.values() if v["rv_fcst_basis"].startswith("HAR"))
    diag["n_har"], diag["n_ewma"] = n_har, len(out) - n_har
    diag["basis"] = "HAR-RV pooled OLS (frozen)" if n_har else "EWMA(0.94) only"
    diag["secs"] = round(time.time() - t0, 1)
    _append_har_history(diag, last_date)
    tbl = ((mon or {}).get("since_fit_end") or {}).get("table") or {}
    print(f"  HAR: {len(out)} symbols ({n_har} frozen HAR, {len(out) - n_har} EWMA), deployed "
          f"{diag['coef_version']}; OOS since {FROZEN_HAR['fit_window'][1]} RMSE "
          + " / ".join(f"{k} {v['rmse']}" for k, v in tbl.items())
          + f" ({diag['secs']}s)", flush=True)
    return out, diag


def har_refit_experiment(universe: set[str], write: bool = True) -> dict:
    """EXPERIMENT ONLY — never on the nightly path, never writes option_lenses.json.

    The v1.1 rolling refit, kept so the registered next M-006 experiment ("rolling-refit
    validation on the chronological split", card development.next_experiment) can run it:
    a Yang-Zhang pooled OLS on the last HAR_YEARS, fitted on the first 2/3 of the window's
    panel dates (purged of the last FWD sessions, whose targets would overlap the test) and
    raced against the FROZEN set, EWMA(0.94) and naive RV20 on the last 1/3 of dates, plus
    the full-window refit vector and a close-to-close refit (the only like-for-like drift
    comparison with the frozen coefficients). One split inside one window is NOT the
    registered validation — it is the screening read that motivated it. Result ->
    models/M-006/experiments/har_refit_<data date>.json when `write`.

    REGRESSORS — Yang-Zhang volatility over rolling 1 / 5 / 22-session windows: per bar
    o = ln(O/C[-1]), c = ln(C/O), rs = Rogers-Satchell; over n sessions
    YZ = mean(o^2) + k*mean(c^2) + (1-k)*mean(rs), k = 0.34/(1.34 + (n+1)/(n-1)), and at
    n = 1 that collapses to overnight^2 + RS.
    """
    t0 = time.time()
    F = _har_frame(universe)
    if F is None:
        return {"error": "no OHLC frame"}
    dates, fwd, rv20, ewma, X_cc = F["dates"], F["fwd"], F["rv20"], F["ewma"], F["X_cc"]
    roll_mean, ovn, oc, rs = F["roll_mean"], F["ovn"], F["oc"], F["rs"]
    last_date = F["last_date"]
    feats = {}
    for n in HAR_LAGS:
        k = 0.0 if n == 1 else 0.34 / (1.34 + (n + 1) / (n - 1))
        yz = roll_mean(ovn ** 2, n, n) + k * roll_mean(oc ** 2, n, n) \
            + (1.0 - k) * roll_mean(rs, n, n)
        with np.errstate(invalid="ignore"):
            feats[n] = np.sqrt(np.maximum(yz, 0.0) * 252.0) * 100.0
    X_all = np.column_stack([np.ones(len(dates))] + [feats[n] for n in HAR_LAGS])
    frozen_vec = np.asarray(FROZEN_HAR["coef"], dtype=float)

    fit_from = last_date - pd.Timedelta(days=int(365.25 * HAR_YEARS))
    lo, hi = RV_CLIP
    ok = np.isfinite(X_all).all(axis=1) & np.isfinite(fwd) & np.isfinite(rv20) \
        & (dates >= np.datetime64(fit_from))
    ok &= (X_all[:, 1:] >= lo).all(axis=1) & (X_all[:, 1:] <= hi).all(axis=1) \
        & (fwd >= lo) & (fwd <= hi)

    def ols(X, mask):
        b, *_ = np.linalg.lstsq(X[mask], fwd[mask], rcond=None)
        return b

    def _day(x):
        return str(pd.Timestamp(x).date())

    res = {"experiment": "M-006 HAR rolling-refit screen (single in-window split)",
           "data_as_of": _day(last_date), "run_at":
           dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
           "frozen_version": FROZEN_HAR["version"], "n_fit": int(ok.sum()),
           "holdout": None}
    udates = np.unique(dates[ok])
    if len(udates) >= 6 * FWD:
        k_cut = int(len(udates) * HOLDOUT_TRAIN_FRAC)
        cut, purge_from = udates[k_cut], udates[k_cut - FWD]
        tr = ok & (dates < purge_from)
        te = ok & (dates >= cut) & np.isfinite(X_cc).all(axis=1) & np.isfinite(ewma)
        res.update({"n_train": int(tr.sum()), "n_test": int(te.sum()),
                    "train_window": [_day(udates[0]), _day(udates[k_cut - FWD - 1])],
                    "test_window": [_day(cut), _day(udates[-1])]})
        if tr.sum() > 500 and te.sum() > 500:
            b_tr = ols(X_all, tr)
            res["holdout"] = _score(fwd[te], {"refit": X_all[te] @ b_tr,
                                              "frozen": X_cc[te] @ frozen_vec,
                                              "ewma94": ewma[te], "naive_rv20": rv20[te]})
            res["holdout_refit_coef"] = dict(zip(COEF_KEYS, (round(float(v), 4) for v in b_tr)))
    if ok.sum() > 500:
        res["refit_coef"] = dict(zip(COEF_KEYS, (round(float(v), 6) for v in ols(X_all, ok))))
    ok_cc = np.isfinite(X_cc).all(axis=1) & np.isfinite(fwd) & (fwd >= lo) & (fwd <= hi) \
        & (dates >= np.datetime64(fit_from))
    if ok_cc.sum() > 500:
        res["refit_cc_coef"] = dict(zip(COEF_KEYS, (round(float(v), 4) for v in ols(X_cc, ok_cc))))
    res["secs"] = round(time.time() - t0, 1)
    if write:
        p = EXPERIMENT_DIR / f"har_refit_{res['data_as_of']}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(f".{p.name}.tmp")
        tmp.write_text(json.dumps(res, indent=1))
        tmp.replace(p)
        res["written"] = str(p)
    return res


def _append_har_history(diag: dict, last_date) -> None:
    """One line per run -> models/M-006/coef_history.jsonl (the coefficient audit trail).

    Carries what was deployed (source, version stamp, vector, model version) and the frozen
    set's out-of-sample monitor table. v1.1 lines also carried a refit vector and an in-run
    holdout; from v1.2 (D-004) refit_coef is null on every nightly line. A failure to write
    is a warning, never a failed run.
    """
    mon = diag.get("oos_monitor") or {}
    line = {
        "run_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "data_as_of": str(pd.Timestamp(last_date).date()),
        "model_version": diag.get("model_version"),
        "coef_source": diag.get("coef_source"),
        "coef_version": diag.get("coef_version"),
        "coef": diag.get("coef"),
        "refit_coef": diag.get("refit_coef"),
        "frozen_version": FROZEN_HAR["version"],
        "n_har": diag.get("n_har"),
        "oos_monitor": {w: {"window": v.get("window"),
                            "table": {k: {m: t[m] for m in ("rmse", "mae", "bias", "qlike", "n")}
                                      for k, t in (v.get("table") or {}).items()}}
                        for w, v in mon.items()},
    }
    try:
        HAR_HISTORY.parent.mkdir(parents=True, exist_ok=True)
        with HAR_HISTORY.open("a") as fh:
            fh.write(json.dumps(line, separators=(",", ":")) + "\n")
    except OSError as e:
        print(f"  WARN: could not append {HAR_HISTORY.name} ({e})", flush=True)


# ------------------------------------------------------------------ lens T: AR(1)
def iv_reversion(universe: set[str]) -> dict:
    """Demeaned AR(1) on each name's own daily IV over the last 252 sessions.

    x_t = iv_t - mean;  phi = sum(x_t * x_{t-1}) / sum(x_{t-1}^2), clipped to [0.5, 0.999]
    because phi <= 0 is a fitting artefact on a series this persistent and phi = 1 makes
    the half-life infinite. half_life_td = ln(0.5)/ln(phi) in SESSIONS, iv_exp_21d is the
    level the process is expected to sit at in 21 sessions. Needs >= 120 observations.
    """
    try:
        iv = pd.read_parquet(config.DATA_DIR / "iv_history.parquet")
    except (OSError, ValueError) as e:
        print(f"  WARN: no iv_history ({type(e).__name__}) — Term lens empty", flush=True)
        return {}
    iv = iv[iv["symbol"].isin(universe)].dropna(subset=["iv"])
    iv = iv.sort_values(["symbol", "date"], kind="stable")
    out = {}
    for s, g in iv.groupby("symbol", sort=False):
        v = g["iv"].to_numpy(dtype=float)[-AR_WINDOW:]
        v = v[np.isfinite(v) & (v > 0)]
        if len(v) < AR_MIN_OBS:
            continue
        mu = float(v.mean())
        x = v - mu
        den = float((x[:-1] ** 2).sum())
        if den <= 0:
            continue
        phi = float(np.clip((x[1:] * x[:-1]).sum() / den, *PHI_CLIP))
        out[s] = {"phi": phi,
                  "iv_mean_1y": mu,
                  "iv_last_hist": float(v[-1]),
                  "half_life_td": float(math.log(0.5) / math.log(phi)),
                  "phi21": float(phi ** 21),
                  "ar_n": int(len(v))}
    print(f"  AR(1): {len(out)} symbols", flush=True)
    return out


# ------------------------------------------------------------------ gate
def build_gate(spread, oi, vol):
    """Liquidity gate, playbook order: spread, then open interest, then volume.

    A MISSING spread is not a failure — it means no in-session quote book came back for
    that name this run, and the face shows "?" rather than condemning it. ok is
    True / False / None and the three states are all different.
    """
    if spread is None:
        return {"spread_pct": None, "oi_total": _r(oi, 0), "opt_vol": _r(vol, 0),
                "ok": None, "why": "no in-session quote book — spread unknown"}
    g = {"spread_pct": _r(spread), "oi_total": _r(oi, 0), "opt_vol": _r(vol, 0)}
    if spread > GATE_SPREAD_MAX:
        return {**g, "ok": False,
                "why": f"ATM spread {spread:.1f}% > {GATE_SPREAD_MAX:.0f}%"}
    if oi is not None and oi < GATE_OI_MIN:
        return {**g, "ok": False, "why": f"open interest {oi:,.0f} < {GATE_OI_MIN:,}"}
    if vol is not None and vol < GATE_VOL_MIN:
        return {**g, "ok": False, "why": f"option volume {vol:,.0f} < {GATE_VOL_MIN:,}"}
    if oi is None or vol is None:
        return {**g, "ok": None,
                "why": f"spread {spread:.1f}% passes; open interest/volume not reported"}
    return {**g, "ok": True,
            "why": f"spread {spread:.1f}%, OI {oi:,.0f}, volume {vol:,.0f}"}


# ------------------------------------------------------------------ reads
def cheap_cell_phrase(audit, validation) -> str:
    """How the bottom-decile buy cell may be described TODAY, in its own words.

    Hardcoding "+2.76, CI +1.57 to +4.53" would keep asserting an edge after the audit or
    the chronological lane moved, which is the exact overstatement this whole build exists
    to stop. The phrase is rebuilt from whatever the two files currently say, and it
    downgrades itself when the test half does not hold.
    """
    full = next((r for r in (audit or {}).get("rows", [])
                 if "IV %ile <= 10" in (r.get("rule") or "")), None)
    lane = ((validation or {}).get("tiers") or {}).get("V:ivpct_le10_buy") or {}
    if lane and lane.get("tier") != "edge":
        return (f"the bottom decile — worth {lane.get('edge')} vol pts on the test half "
                f"{lane.get('ci95')} but NOT confirmed as an edge on the chronological "
                f"split, so it is measured, not proven")
    e = (lane.get("edge") if lane else None) or (full or {}).get("edge_vol_pts")
    ci = (lane.get("ci95") if lane else None) or (full or {}).get("ci95")
    if e is None:
        return "the bottom decile"
    return (f"the bottom decile, the one buy-side cell with measured edge "
            f"(+{e} vol pts, CI +{ci[0]} to +{ci[1]})")


def read_vol(hurdle, pctile, impl, deliv, basis, cheap_phrase="the bottom decile"):
    """Vol lens read. The bottom-decile IV leg is tested FIRST on purpose.

    It is the strongest single cell measured on this tab and it is the only place the two
    legs can genuinely disagree — an IV in its own bottom decile that still sits 8 points
    above a forecast is a name whose realised vol has collapsed even faster than its
    implied, and the percentile cell wins (8 of 614 rows on this run).
    """
    src = "ex-earnings IV" if basis == "iv_exearn" else "IV"
    if pctile is not None and pctile <= 10:
        why = (f"{src} {impl:.1f} sits in the {_ord(pctile)} percentile of its own year — "
               f"{cheap_phrase}")
        if hurdle is not None:
            why += (f"; the forecast says the stock delivers {deliv:.1f} over the next "
                    f"21 sessions, a {hurdle:+.1f} pt hurdle")
        return "Vol cheap", why + "."
    if hurdle is not None and hurdle >= 8:
        return "Vol rich", (f"{src} {impl:.1f} against a {deliv:.1f} forecast for the next "
                            f"21 sessions — the option charges {hurdle:+.1f} vol pts more "
                            f"than the stock is expected to deliver.")
    if pctile is not None and pctile >= 90 and hurdle is not None and hurdle > 0:
        return "Vol rich", (f"{src} {impl:.1f} is in the {_ord(pctile)} percentile of its "
                            f"own year and still {hurdle:+.1f} vol pts above the "
                            f"{deliv:.1f} forecast.")
    if hurdle is not None and hurdle <= -4:
        return "Vol cheap", (f"{src} {impl:.1f} against a {deliv:.1f} forecast — the option "
                             f"charges {hurdle:+.1f} vol pts, less than the stock is "
                             f"expected to deliver.")
    if hurdle is None:
        if pctile is None:
            return None, None
        return "Fair", (f"{src} {impl:.1f} in the {_ord(pctile)} percentile of its own "
                        f"year; no realised-vol forecast on this name.")
    return "Fair", (f"{src} {impl:.1f} against a {deliv:.1f} forecast — a {hurdle:+.1f} "
                    f"vol pt hurdle, inside the noise.")


def read_event(hurdle, ratio, ei, ee, dte):
    if hurdle is None:
        return None, None
    when = f" in {dte:.0f} days" if dte is not None else ""
    if hurdle >= 2 and ratio is not None and ratio >= 1.25:
        return "Event rich", (f"The chain prices a {ei:.1f}% earnings move{when} against a "
                              f"{ee:.1f}% average actually delivered — {hurdle:+.1f} move "
                              f"pts rich, ratio {ratio:.2f}.")
    if hurdle <= -2:
        return "Event cheap", (f"The chain prices a {ei:.1f}% earnings move{when} against a "
                               f"{ee:.1f}% average actually delivered — {hurdle:+.1f} move "
                               f"pts, the market is underpaying for the gap.")
    return "Fair", (f"The chain prices a {ei:.1f}% earnings move{when} against {ee:.1f}% "
                    f"delivered — {hurdle:+.1f} move pts, no gap worth trading.")


def read_skew(dn_h, up_h, p_dn, e_dn, p_up, e_up):
    if dn_h is None and up_h is None:
        return None, None
    if dn_h is not None and dn_h >= 5:
        return "Puts rich", (f"The density charges {p_dn:.1f}% for a -10% move the stock has "
                             f"made {e_dn:.1f}% of the time — {dn_h:+.1f} prob pts.")
    if up_h is not None and up_h <= -5:
        return "Calls cheap", (f"The density charges {p_up:.1f}% for a +10% move the stock "
                               f"has made {e_up:.1f}% of the time — {up_h:+.1f} prob pts.")
    if up_h is not None and up_h >= 5:
        return "Calls rich", (f"The density charges {p_up:.1f}% for a +10% move the stock "
                              f"has made {e_up:.1f}% of the time — {up_h:+.1f} prob pts.")
    if dn_h is not None and dn_h <= -5:
        return "Puts cheap", (f"The density charges {p_dn:.1f}% for a -10% move the stock "
                              f"has made {e_dn:.1f}% of the time — {dn_h:+.1f} prob pts.")
    return "Fair", ("Risk-neutral and empirical tails agree within 5 prob pts "
                    f"(down {dn_h:+.1f}, up {up_h:+.1f})."
                    if dn_h is not None and up_h is not None else
                    "Risk-neutral and empirical tails agree within 5 prob pts.")


def read_term(hurdle, iv30, mean, exp21, hl):
    if hurdle is None:
        return None, None
    hls = f", half-life {hl:.0f} sessions" if hl is not None else ""
    if hurdle >= 5:
        return "Vol elevated", (f"IV {iv30:.1f} against a {mean:.1f} one-year mean; AR(1) "
                                f"expects {exp21:.1f} in 21 sessions{hls} — {hurdle:+.1f} "
                                f"vol pts to give back.")
    if hurdle <= -5:
        return "Vol depressed", (f"IV {iv30:.1f} against a {mean:.1f} one-year mean; AR(1) "
                                 f"expects {exp21:.1f} in 21 sessions{hls} — {hurdle:+.1f} "
                                 f"vol pts to gain back.")
    return "Anchored", (f"IV {iv30:.1f} sits near its {mean:.1f} one-year mean; AR(1) "
                        f"expects {exp21:.1f} in 21 sessions{hls}.")


def read_surface(rich_vp, rich_k, cheap_vp, rmse):
    if rich_vp is None:
        return None, None
    at = f" at the {rich_k:g} strike" if rich_k is not None else ""
    noise = f" (curve RMSE {rmse:.2f})" if rmse is not None else ""
    if rmse is not None and rich_vp <= 2 * rmse:
        return "Curve clean", (f"The richest contract sits {rich_vp:+.1f} vol pts above the "
                               f"name's own smile{at} — inside twice the fit error{noise}.")
    if rich_vp >= 2:
        return "Contract rich", (f"The richest contract sits {rich_vp:+.1f} vol pts above the "
                                 f"name's own smile{at}{noise}.")
    if cheap_vp is not None and cheap_vp <= -2:
        return "Contract cheap", (f"The cheapest contract sits {cheap_vp:+.1f} vol pts below "
                                  f"the name's own smile{noise}.")
    return "Curve clean", (f"No contract sits more than 2 vol pts off the name's own "
                           f"smile{noise}.")


# ------------------------------------------------------------------ lens metadata
TIER_RANK = {"edge": 3, "weak": 2, "untested": 1, "none": 0}


def lens_meta(audit, validation, cov, n_auto):
    """The six lens cards, with evidence attached only where something was measured.

    Two sources, and they are NOT the same test. options_audit.json scores a rule on the
    FULL 141k symbol-day panel; option_lenses_validation.json (the L3-V lane, written by a
    sibling agent and read defensively — absent is a normal state) re-scores it on a
    CHRONOLOGICAL TEST HALF. Where both exist the forward number is carried alongside as
    fwd_* and it is the one that decides heat, because a cell that only clears on the full
    sample is exactly the failure mode the candlestick work found. Its tier keys are
    "<LENS>:<cell>", so anything the lane measures for a lens lands on that lens's card
    without this engine needing to know the cell names in advance.
    """
    ev_vol, tiers = {}, (validation or {}).get("tiers") or {}
    if not isinstance(tiers, dict):
        tiers = {}
    tiers = {k: v for k, v in tiers.items() if isinstance(v, dict)}
    # the L3-V lane's names for the two cells options_audit.json already measures
    FWD_KEY = {"VRP > 8 (sell premium)": "V:vrp_gt8_sell",
               "IV %ile <= 10 (buy premium)": "V:ivpct_le10_buy"}
    used_fwd = set()

    def attach_fwd(cell, key):
        v = tiers.get(key)
        if not v:
            return cell
        used_fwd.add(key)
        cell.update({"fwd_tier": v.get("tier"), "fwd_edge": v.get("edge"),
                     "fwd_ci95": v.get("ci95"), "fwd_n": v.get("n")})
        if v.get("note"):
            cell["fwd_note"] = v["note"]
        cell["source"] = "options_audit.json + option_lenses_validation.json"
        return cell

    def audit_cell(rule_frag, label, side):
        for r in (audit or {}).get("rows", []):
            if rule_frag in (r.get("rule") or ""):
                cell = {"edge_vol_pts": r.get("edge_vol_pts"), "ci95": r.get("ci95"),
                        "tier": "edge" if (r.get("verdict") or "").upper() == "EDGE"
                        else "none",
                        "n": r.get("n"), "side": side, "source": "options_audit.json"}
                ev_vol[label] = attach_fwd(cell, FWD_KEY.get(label, ""))
                return
    audit_cell("leg: VRP > 8 alone", "VRP > 8 (sell premium)", "sell")
    audit_cell("IV %ile <= 10", "IV %ile <= 10 (buy premium)", "buy")

    def lane_cells(lens_id):
        """Everything the L3-V lane measured for this lens that is not already a card."""
        out = {}
        for k, v in tiers.items():
            if not k.startswith(f"{lens_id}:") or k in used_fwd:
                continue
            out[k.split(":", 1)[1]] = {
                "edge_vol_pts": v.get("edge"), "ci95": v.get("ci95"),
                "tier": v.get("tier"), "n": v.get("n"),
                "source": v.get("source") or "option_lenses_validation.json",
                **({"fwd_note": v["note"]} if v.get("note") else {})}
        return out

    def finish(lens):
        """Merge the lane's own cells in and derive the card's tier + what may be shaded."""
        lens["evidence"] = {**lens.get("evidence", {}), **lane_cells(lens["id"])}
        heat = [c for c, v in lens["evidence"].items()
                if (v.get("fwd_tier") or v.get("tier")) == "edge"]
        best = max((TIER_RANK.get(v.get("fwd_tier") or v.get("tier"), 0)
                    for v in lens["evidence"].values()), default=None)
        if best is not None:
            lens["tier"] = {v: k for k, v in TIER_RANK.items()}[best]
        lens["heat_cells"] = heat
        return lens

    return [finish(x) for x in [
        {"id": "V", "name": "Vol", "short": "Vol",
         "question": "What volatility is the option charging, and what is the stock "
                     "forecast to deliver over the same 21 sessions?",
         "hurdle": "vol_hurdle", "implied": "vol_impl", "delivered": "rv_fcst",
         "cols": ["vol_impl", "rv_fcst", "vol_hurdle", "h_pct", "iv_pctile", "rv20",
                  "vrp", "rv_fcst_basis"],
         "tier": "edge", "evidence": ev_vol,
         "evidence_note": "Two cells are measured on 141k symbol-days with a date-clustered "
                          "block bootstrap and are the only cells on this tab that may be "
                          "heat-shaded. The HAR forecast carries no banked cell of its "
                          "own: each run deploys the validated frozen fit unless the "
                          "rolling refit beats it on a held-out third (meta.har).",
         "n": cov.get("V", 0), "auto_on": n_auto.get("V", 0)},
        {"id": "E", "name": "Event", "short": "Event",
         "question": "What earnings-day move is the chain charging, and what has this "
                     "name actually printed on its past earnings days?",
         "hurdle": "event_hurdle", "implied": "earn_iv", "delivered": "emp_earn",
         "cols": ["earn_iv", "emp_earn", "event_hurdle", "h_pct", "event_edge",
                  "iv_exearn", "vrp_exearn", "vrp_ev_share", "days_to_earnings"],
         "tier": "none", "evidence": {},
         "evidence_note": "Untested: the two-expiry decomposition needs a full banked "
                          "earnings season before a forward test can run (~Nov 2026). "
                          "Null means no event inside the window, never a zero.",
         "n": cov.get("E", 0), "auto_on": n_auto.get("E", 0)},
        {"id": "S", "name": "Skew & tails", "short": "Skew",
         "question": "What probability does the option surface put on a +/-10% move, and "
                     "how often has it actually happened?",
         "hurdle": "tail_dn_hurdle", "implied": "p_dn10", "delivered": "emp_dn10",
         "cols": ["p_dn10", "emp_dn10", "tail_dn_hurdle", "h_pct", "p_up10", "emp_up10",
                  "tail_up_hurdle", "skew_25d", "call_wing", "wing_edge", "emp_n"],
         "tier": "none", "evidence": {},
         "evidence_note": "Untested: the Breeden-Litzenberger density needs 3-12 months of "
                          "chain history before a forward test is possible (books have "
                          "persisted 3 sessions). wing_edge alone carries measured support "
                          "from options_wings.json on 126 names.",
         "n": cov.get("S", 0), "auto_on": 0},
        {"id": "T", "name": "Term & reversion", "short": "Term",
         "question": "Where is IV against its own one-year mean, and where does its own "
                     "AR(1) expect it in 21 sessions?",
         "hurdle": "reversion_hurdle", "implied": "iv30", "delivered": "iv_exp_21d",
         "cols": ["iv30", "iv_mean_1y", "iv_exp_21d", "reversion_hurdle", "h_pct",
                  "half_life_td", "phi", "term_slope", "near_dte", "far_dte"],
         "tier": "untested", "evidence": {},
         "evidence_note": "Testable today on 24 months of IV history and pre-registered in "
                          "the L3-V lane; no forward result banked yet.",
         "n": cov.get("T", 0), "auto_on": 0},
        {"id": "F", "name": "Surface", "short": "Surface",
         "question": "Does any listed contract sit off this name's own volatility smile?",
         "hurdle": "surface_hurdle", "implied": "rich_vp", "delivered": "smile_atm",
         "cols": ["smile_atm", "smile_skew", "smile_curv", "smile_rmse", "surface_hurdle",
                  "h_pct", "rich_vp", "rich_k", "cheap_vp", "cheap_k", "smile_n"],
         "tier": "none", "evidence": {},
         "evidence_note": "Untested: 3 sessions of per-contract books. A residual off a "
                          "quadratic fitted to 10 strikes is a measurement, not a signal.",
         "n": cov.get("F", 0), "auto_on": 0},
        {"id": "X", "name": "Exercise & carry", "short": "Carry",
         "question": "What does early exercise, the dividend and the greeks cost to carry "
                     "this position? (a ruler, never a verdict)",
         "hurdle": None, "implied": None, "delivered": None,
         "cols": ["am_prem_c", "am_prem_p", "am_mny_c", "am_mny_p", "exdiv_risk",
                  "atm_delta", "atm_gamma", "atm_vega", "atm_theta", "theta_vega",
                  "div_y", "div_basis", "n_div", "fwd", "r_free"],
         "tier": "ruler", "evidence": {},
         "evidence_note": "Context-only by design: an American premium and a theta/vega "
                          "ratio are facts about the contract, not a view. Read is always "
                          "'Ruler'.",
         "n": cov.get("X", 0), "auto_on": 0},
    ]]


# ------------------------------------------------------------------ main
def _rev_shrink():
    """MZ slope of actual 21-session IV change on the AR(1)-implied change, from
    valuation-models/option_lenses_validation.json; 1.0 if the file is absent."""
    try:
        v = json.loads((config.BASE_DIR / "valuation-models" / "option_lenses_validation.json").read_text()) \
            if hasattr(config, "BASE_DIR") else \
            json.loads((Path(__file__).resolve().parents[1] / "valuation-models" / "option_lenses_validation.json").read_text())
        sl = float((v.get("reversion_mz") or {}).get("slope") or 1.0)
        return sl if 0.2 <= sl <= 1.5 else 1.0
    except Exception:
        return 1.0


REV_SHRINK = _rev_shrink()


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else list(argv)
    t0 = time.time()
    models = _load_json(config.WEB_DATA_DIR / "models.json") or {}
    opts = _load_json(config.WEB_DATA_DIR / "options.json") or {}
    wings = _load_json(config.WEB_DATA_DIR / "options_wings.json") or {}
    audit = _load_json(config.WEB_DATA_DIR / "options_audit.json") or {}
    validation = _load_json(VALIDATION)

    M = {r["symbol"]: r for r in models.get("rows", [])}
    O = {r["symbol"]: r for r in opts.get("rows", [])}
    W = {r["symbol"]: r for r in wings.get("rows", [])}
    if not O:
        print("ABORT: options.json is empty — nothing to build", flush=True)
        return 1

    # Universe: every row of models.json OR options.json that carries an IV30. Names
    # without one have no option price to invert and would be six columns of nulls.
    universe = sorted({s for s, r in O.items() if r.get("iv30") is not None}
                      | {s for s, r in M.items() if r.get("iv30") is not None})
    print(f"universe {len(universe)} names "
          f"({len(set(universe) & set(M))} with Option Pricer rows)", flush=True)

    if "--har-refit-experiment" in argv:
        # EXPERIMENT ONLY (D-004): the v1.1 rolling refit, raced against the frozen set.
        # Writes models/M-006/experiments/ and returns before option_lenses.json is touched.
        res = har_refit_experiment(set(universe))
        print(json.dumps({k: res.get(k) for k in ("data_as_of", "n_fit", "train_window",
                          "test_window", "holdout", "refit_coef", "refit_cc_coef",
                          "written")}, indent=1), flush=True)
        return 0
    har, har_diag = har_forecast(set(universe))
    banked = ((validation or {}).get("panel") or {}).get("har_coef_frozen")
    if banked is not None:
        # FROZEN_HAR must BE the validated vector; a mismatch is flagged, never silent
        har_diag["frozen_matches_validation"] = bool(
            len(banked) == 4 and np.allclose(banked, FROZEN_HAR["coef"], atol=5e-6))
        if not har_diag["frozen_matches_validation"]:
            print(f"  WARN: FROZEN_HAR {FROZEN_HAR['coef']} != banked {banked}", flush=True)
    race = (validation or {}).get("forecasters")
    if isinstance(race, dict):
        # The lane races HAR / EWMA / naive on the IV-history panel with a frozen
        # out-of-window fit; this engine's own R-squared is on the OHLCV panel with the
        # deployed fit. Two different samples, carried side by side rather than merged.
        har_diag["lane_race"] = {k: {m: v.get(m) for m in
                                     ("mz_r2", "qlike", "rmse", "bias_vol_pts")}
                                 for k, v in race.items() if isinstance(v, dict)}
        har_diag["lane_race_note"] = ("option_lenses_validation.json, IV-history panel, "
                                      "frozen out-of-window HAR fit — a different sample "
                                      "from the in-run holdout above, not a restatement "
                                      "of it.")
    rev = iv_reversion(set(universe))

    cheap_phrase = cheap_cell_phrase(audit, validation)
    rows: dict[str, dict] = {}
    for s in universe:
        m, o, w = M.get(s, {}), O.get(s, {}), W.get(s, {})

        def g(k, *srcs):
            for src in (srcs or (o, m)):
                if src.get(k) is not None:
                    return src[k]
            return None

        iv30 = g("iv30", o, m)
        row = {
            "name": g("name", o, m), "sector": g("sector", o, m),
            "close": _r(g("close", o, m)), "avg_val20": _r(g("avg_val20", o, m), 0),
            "iv_src": o.get("iv_src"), "book_ok": m.get("book_ok"),
            "days_to_earnings": g("days_to_earnings", o, m),
        }

        # ---- gate ------------------------------------------------------------
        gate = build_gate(o.get("atm_spread_pct"), o.get("oi_total"), o.get("opt_vol"))
        row["gate"] = gate

        # ---- V Vol -----------------------------------------------------------
        iv_ex = m.get("iv_exearn")
        has_ev = m.get("earn_iv") is not None and m.get("emp_earn") is not None
        # iv_exearn is only a DIFFERENT number when the two-expiry decomposition actually
        # separated a jump; where it equals iv30 the decomposition added nothing.
        use_ex = has_ev and iv_ex is not None and abs(iv_ex - (iv30 or 0)) > 1e-9
        vol_impl = iv_ex if use_ex else iv30
        h = har.get(s, {})
        rv_f = h.get("rv_fcst")
        row["vol_impl"] = _r(vol_impl)
        row["vol_impl_basis"] = "iv_exearn" if use_ex else "iv30"
        row["rv_fcst"] = _r(rv_f)
        row["rv_fcst_basis"] = h.get("rv_fcst_basis")
        row["vol_hurdle"] = _r(vol_impl - rv_f) if (vol_impl is not None and rv_f is not None) else None
        row["iv30"] = _r(iv30)
        row["iv_pctile"] = _r(g("iv_pctile", o, m), 1)
        row["iv_rank"] = _r(o.get("iv_rank"), 1)
        row["rv20"] = _r(g("rv20", o, m))
        row["rv60"] = _r(o.get("rv60"))
        row["vrp"] = _r(g("vrp", o, m))
        row["rv_yz"] = _r(m.get("rv_yz"))

        # ---- E Event ---------------------------------------------------------
        ei, ee = m.get("earn_iv"), m.get("emp_earn")
        row["earn_iv"] = _r(ei)
        row["emp_earn"] = _r(ee)
        row["event_hurdle"] = _r(ei - ee) if (ei is not None and ee is not None) else None
        row["event_edge"] = _r(m.get("event_edge"), 3)
        row["iv_exearn"] = _r(iv_ex)
        row["vrp_exearn"] = _r(m.get("vrp_exearn"))
        row["vrp_ev_share"] = _r(m.get("vrp_ev_share"), 3)
        if m.get("earn_note"):
            row["earn_note"] = m["earn_note"]

        # ---- S Skew & tails --------------------------------------------------
        p_dn, e_dn = m.get("p_dn10"), m.get("emp_dn10")
        p_up, e_up = m.get("p_up10"), m.get("emp_up10")
        row["p_dn10"], row["emp_dn10"] = _r(p_dn, 1), _r(e_dn, 1)
        row["p_up10"], row["emp_up10"] = _r(p_up, 1), _r(e_up, 1)
        row["tail_dn_hurdle"] = _r(p_dn - e_dn, 1) if (p_dn is not None and e_dn is not None) else None
        row["tail_up_hurdle"] = _r(p_up - e_up, 1) if (p_up is not None and e_up is not None) else None
        row["emp_n"] = m.get("emp_n")
        row["skew_25d"] = _r(o.get("skew_25d"), 3)
        row["skew"] = _r(o.get("skew"), 3)
        row["call_wing"] = _r(o.get("call_wing"), 3)
        row["wing_edge"] = _r(w.get("wing_edge"), 3)
        row["wing_strike_pct"] = _r(w.get("wing_strike_pct"), 1)
        row["wing_verdict"] = w.get("verdict")
        row["vol_factor"] = _r(w.get("vol_factor"), 3)

        # ---- T Term & reversion ---------------------------------------------
        rv_ = rev.get(s, {})
        if rv_ and iv30 is not None:
            exp21 = rv_["iv_mean_1y"] + (iv30 - rv_["iv_mean_1y"]) * rv_["phi21"]
            row["iv_mean_1y"] = _r(rv_["iv_mean_1y"])
            row["phi"] = _r(rv_["phi"], 4)
            row["half_life_td"] = _r(rv_["half_life_td"], 1)
            row["iv_exp_21d"] = _r(exp21)
            # Shrunk by the measured Mincer-Zarnowitz slope (OPTION_LENSES_VALIDATION:
            # IV gives back ~69% of what the AR(1) promises), so the vol points shown
            # are the expected give-back, not the model's. Raw kept beside it.
            row["reversion_hurdle_raw"] = _r(iv30 - exp21)
            row["reversion_hurdle"] = _r((iv30 - exp21) * REV_SHRINK)
            row["ar_n"] = rv_["ar_n"]
        row["term_slope"] = _r(o.get("term_slope"))
        row["near_dte"] = o.get("near_dte")
        row["far_dte"] = o.get("far_dte")

        # ---- F Surface -------------------------------------------------------
        for k, nd in (("smile_atm", 2), ("smile_skew", 4), ("smile_curv", 4),
                      ("smile_rmse", 3), ("rich_vp", 2), ("rich_k", 2),
                      ("cheap_vp", 2), ("cheap_k", 2)):
            row[k] = _r(m.get(k), nd)
        row["smile_n"] = m.get("smile_n")
        row["surface_hurdle"] = row["rich_vp"]

        # ---- X Exercise & carry ---------------------------------------------
        for k, nd in (("am_prem_c", 3), ("am_prem_p", 3), ("am_mny_c", 2),
                      ("am_mny_p", 2), ("atm_delta", 3), ("atm_gamma", 5),
                      ("atm_vega", 4), ("atm_theta", 4), ("theta_vega", 3),
                      ("fwd", 2), ("r_free", 2), ("div_y", 2)):
            row[k] = _r(m.get(k), nd)
        row["exdiv_risk"] = m.get("exdiv_risk")
        row["div_basis"] = m.get("div_basis")
        row["n_div"] = m.get("n_div")

        # ---- auto lens -------------------------------------------------------
        dte, far = row["days_to_earnings"], row["far_dte"]
        if (row["event_hurdle"] is not None and dte is not None and far is not None
                and dte <= far):
            row["lens_auto"] = "E"
            row["lens_why"] = (f"Earnings in {dte} days sit inside the far expiry "
                               f"({far} DTE) and the two-expiry decomposition ran.")
        else:
            row["lens_auto"] = "V"
            if row["event_hurdle"] is None:
                row["lens_why"] = "No earnings decomposition on this name — Vol is the read."
            elif far is None:
                row["lens_why"] = ("No far expiry quoted this run, so the event cannot be "
                                   "placed inside a window — Vol is the read.")
            else:
                row["lens_why"] = (f"Earnings in {dte} days fall beyond the far expiry "
                                   f"({far} DTE) — Vol is the read.")

        # ---- reads, one vocabulary ------------------------------------------
        rv_read, rv_why = read_vol(row["vol_hurdle"], row["iv_pctile"], row["vol_impl"],
                                   row["rv_fcst"], row["vol_impl_basis"], cheap_phrase)
        ev_read, ev_why = read_event(row["event_hurdle"], row["event_edge"],
                                     row["earn_iv"], row["emp_earn"], dte)
        sk_read, sk_why = read_skew(row["tail_dn_hurdle"], row["tail_up_hurdle"],
                                    row["p_dn10"], row["emp_dn10"],
                                    row["p_up10"], row["emp_up10"])
        tm_read, tm_why = read_term(row.get("reversion_hurdle"), row["iv30"],
                                    row.get("iv_mean_1y"), row.get("iv_exp_21d"),
                                    row.get("half_life_td"))
        sf_read, sf_why = read_surface(row["rich_vp"], row["rich_k"], row["cheap_vp"],
                                       row["smile_rmse"])
        reads = {"V": rv_read, "E": ev_read, "S": sk_read, "T": tm_read,
                 "F": sf_read, "X": "Ruler"}

        if row["lens_auto"] == "E" and ev_read:
            row["vdict"], row["vdict_why"] = ev_read, ev_why
        else:
            row["vdict"], row["vdict_why"] = rv_read, rv_why
        if row["vdict"] is None:
            row["vdict"] = "No read"
            row["vdict_why"] = ("Neither an IV percentile nor a realised-vol forecast is "
                                "on this row.")
        # The gate outranks every model on the tab: an option you cannot get filled on
        # at a sane price has no read, however rich the vol looks.
        if gate["ok"] is False:
            row["vdict"] = "Illiquid"
            row["vdict_why"] = f"Gate: {gate['why']} — no Read until the quote is tighter."
            reads = {k: "Illiquid" for k in reads}
        row["reads"] = {k: v for k, v in reads.items() if v}

        rows[s] = {k: v for k, v in row.items() if v is not None}

    # ---- h_pct: hurdle percentile INSIDE the row's own auto lens -------------
    # V hurdles are vol points and E hurdles are move points; ranking them in one pool
    # would compare two different rulers. Low percentile = the cheap side, same
    # direction as the equity face.
    HURDLE_OF = {"V": "vol_hurdle", "E": "event_hurdle"}
    n_auto = {"V": 0, "E": 0}
    for lens, fld in HURDLE_OF.items():
        vals = [(s, r[fld]) for s, r in rows.items()
                if r.get("lens_auto") == lens and r.get(fld) is not None]
        n_auto[lens] = sum(1 for r in rows.values() if r.get("lens_auto") == lens)
        if len(vals) < 5:
            continue
        arr = np.array([v for _, v in vals], dtype=float)
        order = arr.argsort().argsort()
        pct = order / max(len(arr) - 1, 1) * 100.0
        for (s, v), p in zip(vals, pct):
            rows[s]["h_pct"] = round(float(p), 1)
            rows[s]["h_val"] = v
            if rows[s].get("vdict_why") and rows[s]["vdict"] not in ("Illiquid", "No read"):
                rows[s]["vdict_why"] = (rows[s]["vdict_why"].rstrip(".")
                                        + f" (hurdle percentile {p:.0f}).")

    # ---- coverage -----------------------------------------------------------
    n = len(rows)
    COV_FIELD = {"V": "vol_hurdle", "E": "event_hurdle", "S": "tail_dn_hurdle",
                 "T": "reversion_hurdle", "F": "surface_hurdle", "X": "theta_vega"}
    cov = {k: round(sum(1 for r in rows.values() if r.get(f) is not None) / n * 100, 1)
           for k, f in COV_FIELD.items()}
    cov_n = {k: sum(1 for r in rows.values() if r.get(f) is not None)
             for k, f in COV_FIELD.items()}

    gate_counts = {"ok": 0, "failed": 0, "unknown": 0}
    for r in rows.values():
        gate_counts["ok" if r["gate"]["ok"] is True else
                    "failed" if r["gate"]["ok"] is False else "unknown"] += 1
    vdicts: dict[str, int] = {}
    for r in rows.values():
        vdicts[r["vdict"]] = vdicts.get(r["vdict"], 0) + 1

    lenses = lens_meta(audit, validation, cov_n, n_auto)
    heat = [f"{l['id']}:{c}" for l in lenses for c in l["heat_cells"]]

    fwd_gate = ("chronological forward test PENDING (L3-V lane): "
                if not validation else
                f"forward test {validation.get('as_of', 'run')} (chronological split, "
                "same date-clustered bootstrap): ")
    gate_str = (
        f"heat on {len(heat)} measured cell{'s' if len(heat) != 1 else ''} only "
        f"({', '.join(heat) if heat else 'none'}); "
        f"options_audit.json n={audit.get('n_symbol_days', 0):,} symbol-days, 21-day "
        "moving-block bootstrap clustered by DATE, scored against the always-sell "
        f"baseline of {audit.get('baseline_vol_pnl')} vol pts. Every other cell is shown "
        "unshaded. "
        + fwd_gate
        + ("HAR-RV, the vol hurdle, AR(1) reversion and the two cells re-scored on a "
           "chronological split are pre-registered and not yet banked."
           if not validation else
           f"{len((validation.get('tiers') or {}))} lens/cell tiers loaded from "
           "option_lenses_validation.json; where a cell has a TEST-half tier it is the "
           "one that decides heat, and a cell that clears only on the full sample is "
           "shown but not shaded."))

    as_of = opts.get("as_of") or models.get("as_of") or str(dt.date.today())
    payload = {
        "as_of": as_of,
        "built": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "version": 1,
        "n": n,
        "gate": gate_str,
        "models_as_of": models.get("as_of"),
        "options_as_of": opts.get("as_of"),
        "audit_as_of": audit.get("as_of"),
        "validation_file": str(VALIDATION.name) if validation else None,
        "har": har_diag,
        "gate_counts": gate_counts,
        "vdicts": dict(sorted(vdicts.items(), key=lambda kv: -kv[1])),
        "coverage": cov,
        "coverage_n": cov_n,
        "universe_note": (
            f"{n} US names carrying an IV30 on {as_of}: every options.json row with an "
            f"IV30, {len(set(universe) & set(M))} of which also carry an Option Pricer row. "
            "Coverage below 100% is a DATA limit, not a model choice — the Skew and "
            "Surface lenses need the per-contract quote book (which has persisted three "
            "sessions and reached "
            f"{cov_n['F']} names), the Event lens needs two expiries straddling an "
            "earnings date, and the liquidity gate needs an in-session spread "
            f"({gate_counts['ok'] + gate_counts['failed']} names this run). A null is "
            "'not measured on this name', never a zero."),
        "method": (
            "Every model on the old five faces is INVERTED into one shape: implied (what "
            "the option price charges) against delivered (what the underlying has done or "
            "is forecast to do), differenced into a HURDLE where POSITIVE means the option "
            "charges more than the underlying delivers, then ranked as h_pct inside the "
            "row's own auto lens. NEW IN THIS BUILD: rv_fcst, a pooled HAR-RV forecast of "
            "the next 21 sessions' close-to-close realised vol from close-to-close realised "
            "vol over 1/5/22-session windows, with the VALIDATED pooled coefficients frozen "
            "on 2021-08..2024-08 (const 10.132, 0.033, 0.094, 0.589; M-006 v1.2, decision "
            "D-004 2026-10-26) — nothing is re-fitted nightly (meta.har: coef_version, and "
            "oos_monitor = the frozen set against EWMA(0.94) and naive RV20 on matured rows "
            "after the fit window); EWMA(0.94) where "
            "the regressors cannot be built; and the Term lens's demeaned AR(1) on each name's "
            "own 252-session IV history giving phi, a half-life in sessions and the IV "
            "expected in 21 sessions. The Vol hurdle deliberately replaces the shipped VRP's "
            "PAST realised vol with a FORECAST of the same 21 sessions the seller is short. "
            "The liquidity gate is checked before any model and overrides every Read; a "
            "missing spread is 'unknown', not 'failed'. No theoretical price is shown "
            "against a market price anywhere: that restates the vol input and reads as a "
            "signal. Exercise & carry is a ruler and never returns a verdict."),
        "heat_cells": heat,
        "lenses": lenses,
        "rows": rows,
    }
    OUT.write_text(json.dumps(payload, separators=(",", ":"), allow_nan=False))
    print(f"rows {n} | coverage {cov} | gate {gate_counts}", flush=True)
    print(f"wrote {OUT} ({OUT.stat().st_size / 1024:.0f} KB) in {time.time() - t0:.1f}s",
          flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
