"""M-027 shared constants and helpers (frozen with SPEC.md v1.0 — change only through a SPEC amendment).

Paths resolve from this file: models/M-027/code/ -> sp500-dashboard root = parents[3]; sibling repos one level up.
Overrides for tests / relocation: M027_DVL_DIR (deep-value-lab), M027_GM_DIR (growth-model), M027_ART_DIR.
"""
import math
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
MODEL_DIR = HERE.parent                                   # models/M-027
COCKPIT = MODEL_DIR.parents[1]                            # sp500-dashboard
ESTATE = COCKPIT.parent                                   # Trading View
DVL = Path(os.environ.get("M027_DVL_DIR", ESTATE / "deep-value-lab"))
GM = Path(os.environ.get("M027_GM_DIR", ESTATE / "growth-model"))
ART = Path(os.environ.get("M027_ART_DIR", MODEL_DIR / "artifacts"))
DATA = COCKPIT / "data"
WEB_DATA = COCKPIT / "web" / "data"

F_DATASET = DVL / "data" / "dataset.parquet"
F_PITFUND = DVL / "data" / "pit_fund.parquet"
F_HARNESS = COCKPIT / "archive" / "valmodel-study" / "panel_dcf_forward.pkl"
F_TVHIST = COCKPIT / "archive" / "valmodel-study" / "tv_hist.pkl"
F_DELIST = GM / "data" / "delist_register.csv"
F_M001 = GM / "validation" / "wf_preds" / "deep_v4a_from2009_rf_a.parquet"
F_BENCH = DATA / "benchmarks.parquet"
F_OHLCV = DATA / "ohlcv.parquet"
F_VALHIST = DATA / "valuation_history.parquet"
F_VALMODELS = WEB_DATA / "valuation_models.json"
F_FUND = WEB_DATA / "fundamentals.json"
F_SI = DATA / "short_interest.parquet"
F_OUT_JSON = WEB_DATA / "us_ranker.json"

# ---- frozen design (SPEC §3-§8) ------------------------------------------------------------------------------
MCAP_MIN = 300e6
DV_MIN = 1e6
PRICE_MIN = 1.0
MIN_NAMES_DATE = 500
MIN_NAMES_CELL = 20
FIRST_FORMATION = pd.Timestamp("2012-01-01")
TEST_YEARS = [2021, 2022, 2023, 2024]
FWD_YEAR = 2025
TRAIN_DESC = (pd.Timestamp("2012-01-01"), pd.Timestamp("2019-12-31"))
HORIZONS = {"12m": {"col": "fwd_252", "months": 12, "sessions": 252},
            "6m": {"col": "fwd_126", "months": 6, "sessions": 126}}
BH_Q = 0.10
SEED_PLACEBO = 20261019
SEED_GBM = 27
GBM_CFG = dict(max_iter=200, learning_rate=0.05, max_leaf_nodes=15, min_samples_leaf=500, l2_regularization=1.0)
PREC_K = 50
SECTORS = ["Communication Services", "Consumer Discretionary", "Consumer Staples", "Energy", "Financials",
           "Health Care", "Industrials", "Information Technology", "Materials", "Real Estate", "Utilities"]
BANK_INDUSTRIES = {"Regional Banks", "Major Banks", "Savings Banks"}
BANK_SIC = {6021, 6022, 6029, 6035, 6036}
VARIANTS = ["B_MOM", "B_EP", "B_M001", "V_ROUTE", "V_EQ", "V_FIT", "V_GBM", "V_EQMOM", "P_RAND"]
CANDIDATES = ["V_ROUTE", "V_EQ", "V_FIT", "V_GBM", "V_EQMOM"]
BASELINES = ["B_MOM", "B_EP", "B_M001"]
PRIMARY = "V_EQ"

# sub-features: name -> (raw column, sign). Ranked within (date, sector); sign -1 means lower raw = more attractive.
SUB = {
    "tbm": ("tbm", +1), "nep7": ("nep7", +1),                       # bank VAL
    "divy": ("div_y", +1), "y2": ("y2", +1),                         # yield VAL
    "hurdle": ("hurdle", -1), "ebit_ev": ("ebit_ev", +1),            # dcf VAL (+ fallback)
    "roa": ("roa", +1), "gpa": ("gpa", +1), "accr": ("accr", -1), "shchg": ("sh_chg", -1),   # QUAL
    "vol": ("vol_252", -1),                                          # LVOL
    "mom": ("mom_12_1", +1), "ep": ("ey", +1),                       # baselines
}
QUAL_SUBS = {"bank": ["roa", "shchg"], "yield": ["roa", "gpa", "accr", "shchg"], "dcf": ["roa", "gpa", "accr", "shchg"]}
LABELS = {"tbm": "Tangible book / price", "nep7": "Normalised E/P (7y median)", "divy": "Dividend yield",
          "y2": "Cash-earnings yield (EBITDA-5y or GP / EV)", "hurdle": "Reverse-DCF hurdle (low = easy)",
          "ebit_ev": "EBIT / EV", "roa": "Return on assets", "gpa": "Gross profit / assets",
          "accr": "Accruals (low = cash-backed)", "shchg": "Share count change (low = no dilution)",
          "vol": "12m volatility (low)", "mom": "12-1 momentum", "ep": "Trailing E/P"}


def sic_to_gics(sic):
    """Frozen SIC -> GICS-11 approximation for delisted names (SPEC §2). Returns None when unknown."""
    try:
        s = int(sic)
    except (TypeError, ValueError):
        return None
    if 100 <= s <= 999: return "Consumer Staples"
    if 1000 <= s <= 1099 or 1400 <= s <= 1499: return "Materials"
    if 1200 <= s <= 1399: return "Energy"
    if s == 1531: return "Consumer Discretionary"
    if 1500 <= s <= 1799: return "Industrials"
    if 2000 <= s <= 2199: return "Consumer Staples"
    if 2200 <= s <= 2399 or 2500 <= s <= 2599 or 3100 <= s <= 3199: return "Consumer Discretionary"
    if 2400 <= s <= 2499 or 2600 <= s <= 2699: return "Materials"
    if 2700 <= s <= 2799: return "Communication Services"
    if 2830 <= s <= 2836: return "Health Care"
    if 2840 <= s <= 2844: return "Consumer Staples"
    if 2800 <= s <= 2899 or 3000 <= s <= 3099 or 3200 <= s <= 3399: return "Materials"
    if 2900 <= s <= 2999: return "Energy"
    if 3400 <= s <= 3499: return "Industrials"
    if 3570 <= s <= 3579: return "Information Technology"
    if 3500 <= s <= 3599: return "Industrials"
    if 3630 <= s <= 3639 or s == 3651: return "Consumer Discretionary"
    if 3660 <= s <= 3679: return "Information Technology"
    if 3600 <= s <= 3699: return "Industrials"
    if 3710 <= s <= 3716 or s == 3714 or 3750 <= s <= 3759: return "Consumer Discretionary"
    if 3700 <= s <= 3799: return "Industrials"
    if s == 3812: return "Industrials"
    if 3820 <= s <= 3829 or s == 3861: return "Information Technology"
    if 3840 <= s <= 3851: return "Health Care"
    if 3800 <= s <= 3999: return "Consumer Discretionary"
    if 4610 <= s <= 4619: return "Energy"
    if 4000 <= s <= 4799: return "Industrials"
    if 4800 <= s <= 4899: return "Communication Services"
    if 4950 <= s <= 4959: return "Industrials"
    if 4900 <= s <= 4999: return "Utilities"
    if 5120 <= s <= 5122: return "Health Care"
    if 5140 <= s <= 5149 or 5400 <= s <= 5499 or s == 5912: return "Consumer Staples"
    if 5170 <= s <= 5172: return "Energy"
    if 5000 <= s <= 5199: return "Industrials"
    if 5200 <= s <= 5999: return "Consumer Discretionary"
    if 6500 <= s <= 6553 or s == 6798: return "Real Estate"
    if 6000 <= s <= 6799: return "Financials"
    if 7000 <= s <= 7099 or 7200 <= s <= 7299 or 7500 <= s <= 7599 or 7900 <= s <= 7999 or 8200 <= s <= 8299:
        return "Consumer Discretionary"
    if 7370 <= s <= 7379: return "Information Technology"
    if 7310 <= s <= 7319 or 7800 <= s <= 7899: return "Communication Services"
    if 7300 <= s <= 7399: return "Industrials"
    if s == 8731 or 8000 <= s <= 8099: return "Health Care"
    if 8700 <= s <= 8799: return "Industrials"
    return None


def route_of(sector, is_bank):
    """SPEC §4: bank / yield / dcf."""
    if sector == "Financials" and bool(is_bank):
        return "bank"
    if sector in ("Consumer Staples", "Utilities"):
        return "yield"
    return "dcf"


def within_rank(df, col, by=("date", "sector"), sign=+1):
    """Centred percentile rank (rank - 0.5) / n within each group, NaN-preserving; sign -1 ranks low raw values high."""
    x = df[col].astype(float) * sign
    g = x.groupby([df[b] for b in by])
    r = g.rank(method="average")
    n = g.transform("count")
    return (r - 0.5) / n


def nw_se(x, lag):
    """Newey-West (Bartlett) standard error of the mean of a 1-D series (one observation per rebalance date)."""
    x = np.asarray(x, dtype=float)
    x = x[np.isfinite(x)]
    n = len(x)
    if n < 3:
        return float("nan")
    u = x - x.mean()
    s = float(np.dot(u, u)) / n
    for k in range(1, min(lag, n - 1) + 1):
        w = 1.0 - k / (lag + 1.0)
        s += 2.0 * w * float(np.dot(u[k:], u[:-k])) / n
    return math.sqrt(max(s, 0.0) / n)


def t_pvalue(t, df):
    from scipy import stats
    if not np.isfinite(t) or df < 1:
        return float("nan")
    return float(2.0 * stats.t.sf(abs(t), df))


def summarize(series, h_months):
    """Across-date summary of a per-date statistic (SPEC §7)."""
    x = pd.Series(series, dtype=float).dropna()
    n = int(len(x))
    if n < 3:
        return dict(n_dates=n, mean=None, sd=None, icir=None, se_nw=None, t=None, p=None, p_cons=None,
                    se_naive=None, by_year={})
    m, sd = float(x.mean()), float(x.std(ddof=1))
    se = nw_se(x.values, max(h_months - 1, 0))
    t = m / se if se and se > 0 else float("nan")
    df_cons = max(int(n // max(h_months, 1)) - 1, 1)
    by_year = {}
    if isinstance(x.index, pd.DatetimeIndex):
        by_year = {int(y): round(float(v), 5) for y, v in x.groupby(x.index.year).mean().items()}
    if n < 2 * max(h_months, 1):            # SPEC A1: fewer than two non-overlapping windows -> not measurable
        return dict(n_dates=n, mean=m, sd=sd, icir=(m / sd if sd > 0 else None), se_nw=None, t=None, p=None,
                    p_cons=None, se_naive=sd / math.sqrt(n), by_year=by_year, not_measurable=True)
    return dict(n_dates=n, mean=m, sd=sd, icir=(m / sd if sd > 0 else None), se_nw=se, t=t,
                p=t_pvalue(t, n - 1), p_cons=t_pvalue(t, df_cons), se_naive=sd / math.sqrt(n), by_year=by_year)


def bh(pvals, q=BH_Q):
    """BH through the shared, doctested pipeline/inference.py implementation (NaN p -> not rejected, q NaN)."""
    sys.path.insert(0, str(COCKPIT / "pipeline"))
    import inference as INF  # noqa: E402
    p = np.asarray(pvals, dtype=float)
    ok = np.isfinite(p)
    rej = np.zeros(len(p), dtype=bool)
    qv = np.full(len(p), np.nan)
    if ok.any():
        r, qq = INF.benjamini_hochberg(p[ok], alpha=q)
        rej[ok], qv[ok] = r, qq
    return rej, qv


def jsonable(o):
    if isinstance(o, dict):
        return {str(k): jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [jsonable(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        f = float(o)
        return round(f, 6) if math.isfinite(f) else None
    if isinstance(o, (np.bool_,)):
        return bool(o)
    if isinstance(o, pd.Timestamp):
        return o.strftime("%Y-%m-%d")
    return o


def log(msg, t0=[None]):
    import time
    if t0[0] is None:
        t0[0] = time.time()
    print(f"[{time.time() - t0[0]:7.1f}s] {msg}", flush=True)
