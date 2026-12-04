"""Chronological-split validation of the ◇ Models **v2 lens** metrics (pre-registered).

WHAT CHANGED FROM v1. `split_validate.py` scored the FAIR-VALUE models (ddm, rim,
graham, the cca_* peer multiples, the DCF) — "what is this worth?". The owner's
verdict on that face was that fair values are useless. LENS_SPEC.md replaces them
with INVERTED reads — "what does the price already assume, and what is the
business delivering?" — one HURDLE per lens (implied minus delivered, positive =
the price needs more than is being delivered) plus five cross-lens state metrics.
This file re-runs the SAME pre-registered split machinery on that new grid.

Nothing about the statistical design moves:
  * score on 30 June of fy+1 (six-month filing lag), forward 12m TOTAL return to
    30 June of fy+2 with the following year's declared dividend added back;
  * within-(route, fiscal-year) Spearman rank IC against that forward return,
    every metric first ORIENTED so higher = more attractive (the `orient` field
    records which way each one was flipped);
  * the statistic is the t of the YEARLY ICs — one IC per non-overlapping year;
  * Q5-Q1 in points a year as the same fact in PM units;
  * TRAIN fy2017-2020 / TEST fy2021-2024; only the test half decides;
  * Benjamini-Hochberg FDR at q = 0.10 across the WHOLE grid, and the grid is
    written to split_results_v2.json BEFORE any scoring runs;
  * a NEGATIVE significant IC triggers investigation, never a sign flip.

TIER RULE (pre-committed, identical to v1): edge = test-half t >= 2 AND BH pass ·
weak = 1.3 <= t < 2 · none otherwise · investigate = t <= -2 · untested when the
route-years do not reach 25 names often enough (>=6 of 8 years, >=3 of 4 test).

THE GRID (frozen here, in code, before the run):
  per route  — the PRIMARY lens hurdle named by LENS_SPEC's auto-lens table
               (D div_hurdle · B roe_hurdle, rote_hurdle on banks/insurers/lenders ·
                C norm_prem, plus n5_prem as the declared EV twin · P mult_prem ·
                E growth_share · G graham_hurdle · K cap_years · F floor_pct);
  every route — the five cross-lens candidates: gvm, cap_years, growth_share,
                cycle_pos, norm_prem (a candidate already registered as that
                route's primary is not registered twice).

HISTORICAL RECONSTRUCTION. Every lens input is rebuilt per (symbol, fiscal year)
from archive/valmodel-study/panel.pkl + tv_hist.pkl + the SEC book frames, on the
panel's own point-in-time convention. Stated proxies, all of them visible in the
output file's `proxies` block:
  * COE(year) = 10Y UST at the scoring date + 5% x beta, beta held CONSTANT per
    name (TradingView serves one beta, not a history) — so COE moves across years
    only through the risk-free;
  * WACC ~ COE (no debt-cost history exists on this panel; levered names' WACC is
    therefore overstated and their cap_years understated);
  * EBIT ~ net income grossed up at 21%, so NOPAT collapses back to net income —
    the interest add-back is missing and levered names' ROIC is understated;
  * g = min(gbar, 3%) = 3% flat, as LENS_SPEC specifies;
  * peer medians are taken within (route, fiscal year) on the US panel — the live
    face uses route x market, which is the same thing on a US-only panel.

Run:  python3 valuation-models/split_validate_v2.py            (full run)
      python3 valuation-models/split_validate_v2.py --dry       (write the grid only)
Checkpoints per route to split_ckpt_v2.json (--fresh discards them).
"""
import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
STUDY = ROOT / "archive" / "valmodel-study"
sys.path.insert(0, str(ROOT / "pipeline"))

# The routing table is IMPORTED, never re-implemented: the cells must be the rows
# the shipping face actually routes into each lens.
import engine_valuation_models as E                                # noqa: E402

RESULTS = HERE / "split_results_v2.json"
CKPT = HERE / "split_ckpt_v2.json"

TRAIN = (2017, 2020)
TEST = (2021, 2024)
MIN_CELL = 25          # verbatim from archive/valmodel-study/score.py
MIN_YRS_FULL = 6       # of 8 — a candidate scored on fewer is reported untested
MIN_YRS_HALF = 3       # of 4
Q_FDR = 0.10
STUDY_RF = 0.0471      # the constant risk-free the study baked into panel.coe
ERP = 0.05             # fetch_valuation.ERP; LENS_SPEC's "5% x beta"
TAX = 0.21             # US statutory; the EBIT proxy is grossed up at this rate
G_FLAT = 0.03          # LENS_SPEC: g = min(gbar, 3%)
CAP_MAX = 60.0         # cap_years cap ("perpetual" above this)

# US 10Y Treasury yield at the SCORING date (30 June of fy+1), decimal. Constant
# within a year, so it moves the cross-section only through each name's beta.
RF_AT_EVAL = {2017: 0.0285, 2018: 0.0200, 2019: 0.0066, 2020: 0.0145,
              2021: 0.0298, 2022: 0.0381, 2023: 0.0436, 2024: 0.0425}

# ---------------------------------------------------------------- the grid
# metric -> (+1 if higher = more attractive, -1 if lower = more attractive).
# The scored column is metric x orient, so a POSITIVE IC always means "the metric
# ranks the way LENS_SPEC claims it does".
ORIENT = {"div_hurdle": -1, "roe_hurdle": -1, "rote_hurdle": -1,
          "norm_prem": -1, "n5_prem": -1, "mult_prem": -1,
          "growth_share": -1, "graham_hurdle": -1, "cap_years": -1,
          "floor_pct": +1, "gvm": +1, "cycle_pos": -1}

# LENS_SPEC "Auto lens per route": (primary lens, its hurdle metric).
PRIMARY = {
    "bank":      ("B", "rote_hurdle"),
    "bdc":       ("B", "roe_hurdle"),
    "reit":      ("B", "roe_hurdle"),
    "insurer":   ("P", "mult_prem"),
    "assetmgr":  ("P", "mult_prem"),
    "health":    ("P", "mult_prem"),
    "developer": ("P", "mult_prem"),
    "lender":    ("G", "graham_hurdle"),
    "consdisc":  ("G", "graham_hurdle"),
    "utility":   ("D", "div_hurdle"),
    "staples":   ("D", "div_hurdle"),
    "comm":      ("D", "div_hurdle"),
    "energy":    ("C", "norm_prem"),
    "materials": ("C", "norm_prem"),
    "industrial": ("K", "cap_years"),
    "it":        ("K", "cap_years"),
    "biotech_loss": ("F", "floor_pct"),
    "spac":      ("F", "floor_pct"),
}
# LENS_SPEC line 26: lens C carries an EV twin. Registered as a second primary
# cell on the two routes whose primary lens IS C, never anywhere else.
PRIMARY_EV = {"energy": ("C", "n5_prem"), "materials": ("C", "n5_prem")}

# The cross-lens candidates, scored on EVERY route where they can be built.
CROSS = [("P", "gvm"), ("K", "cap_years"), ("E", "growth_share"),
         ("C", "cycle_pos"), ("C", "norm_prem")]

FIN_ROUTES = E.FIN_ROUTES          # bank bdc spac insurer assetmgr lender reit

# LENS_SPEC line 27: the route multiple RM behind lens P (mult_prem, mult_pct).
# Two entries = the spec's "EV/Sales & P/E": both premia and both percentile
# ranks are averaged.
ROUTE_MULT = {"bank": ["ptbv"], "insurer": ["pcfo"], "assetmgr": ["pe"],
              "lender": ["ptbv"], "reit": ["pb"], "bdc": ["pb"],
              "utility": ["ev_ebitda"], "staples": ["ev_gp"], "health": ["ev_gp"],
              "industrial": ["ev_gp"], "energy": ["pcfo"],
              "consdisc": ["ev_sales", "pe"], "comm": ["ev_sales", "pe"],
              "it": ["ev_sales", "pe"], "materials": ["ev_ebitda"],
              "developer": ["ev_ebitda"], "biotech_loss": [], "spac": []}

UNBUILDABLE = {
    "floor_pct": (
        "floor_pct needs NCAV (current assets - total liabilities) or net cash "
        "per fiscal year. TradingView serves no history array for current "
        "assets, total liabilities or cash (probed in v1: "
        "cash_n_short_term_invest_fy_h and the balance-sheet detail lines are "
        "not served), and the SEC frames were pulled for equity/goodwill/"
        "intangibles only. Lens F is therefore untestable on this panel, exactly "
        "as `ncav` was in v1."),
}


def build_grid():
    """Every (route, lens, metric) cell, frozen before a single IC is run."""
    grid = []

    def add(route, lens, metric, kind):
        cell = {"route": route, "lens": lens, "metric": metric,
                "candidate": kind, "orient": ORIENT[metric],
                "model_id": metric}
        if metric in UNBUILDABLE:
            cell["note"] = UNBUILDABLE[metric]
        elif metric == "cap_years" and route in FIN_ROUTES:
            cell["note"] = ("LENS_SPEC line 37: lens K is None on financial "
                            "routes. Invested capital = debt + equity is not a "
                            "capital base when debt is the raw material, so no "
                            "cap_years is built or scored here.")
        elif metric == "gvm" and not ROUTE_MULT.get(route):
            cell["note"] = ("LENS_SPEC line 27 defines no route multiple for "
                            f"`{route}`, so mult_pct — and therefore gvm — has "
                            "nothing to rank against.")
        grid.append(cell)

    for r in E.ROUTES:
        lens, metric = PRIMARY[r]
        add(r, lens, metric, "primary")
        if r in PRIMARY_EV:
            lens_ev, metric_ev = PRIMARY_EV[r]
            add(r, lens_ev, metric_ev, "primary_ev")
        for lens_c, m in CROSS:
            if m == metric:
                continue           # already registered as this route's primary
            add(r, lens_c, m, "cross")
    return grid


# ------------------------------------------------------------------- panel
def _hist_maps(h, cols):
    """{column: {symbol: {fiscal_year: value}}} out of the _fy_h arrays."""
    out = {c: {} for c in cols}
    for sym, r in h.iterrows():
        fp = r["fiscal_period_fy_h"]
        if not isinstance(fp, list):
            continue
        yrs = [int(y) for y in fp]
        for c in cols:
            v = r[c]
            if not isinstance(v, list):
                continue
            out[c][sym] = {y: (float(x) if x is not None else np.nan)
                           for y, x in zip(yrs, v)}
    return out


HCOLS = ["earnings_per_share_diluted_fy_h", "dps_common_stock_prim_issue_fy_h",
         "ebitda_fy_h", "net_income_fy_h", "total_revenue_fy_h",
         "total_debt_fy_h", "gross_profit_fy_h", "free_cash_flow_fy_h"]


def load_panel():
    p = pd.read_pickle(STUDY / "panel.pkl")
    p = p[(p.fy >= TRAIN[0]) & (p.fy <= TEST[1]) & p.fwd.notna()].copy()
    # trim the 1% tails of forward return so one meme year cannot own an IC
    lo, hi = p.fwd.quantile([0.005, 0.995])
    p["fwd"] = p.fwd.clip(lo, hi)

    h = pd.read_pickle(STUDY / "tv_hist.pkl")
    h = h[h.symbol.notna()].drop_duplicates("symbol").set_index("symbol")
    hist = _hist_maps(h, HCOLS)
    syms, fys = list(p.symbol), list(p.fy)

    def at(col, off=0):
        m = hist[col]
        return np.array([(m.get(s) or {}).get(f - off, np.nan)
                         for s, f in zip(syms, fys)], dtype=float)

    def med_last(col, k, need):
        """Median of the <=k fiscal values ENDING at fy (>= `need` present)."""
        m = hist[col]
        out = []
        for s, f in zip(syms, fys):
            d = m.get(s) or {}
            v = [d.get(f - j) for j in range(k)]
            v = [x for x in v if x is not None and x == x]
            out.append(float(np.median(v)) if len(v) >= need else np.nan)
        return np.array(out, dtype=float)

    p["eps"] = at("earnings_per_share_diluted_fy_h")
    p["eps5"] = at("earnings_per_share_diluted_fy_h", 5)
    p["eps_n7"] = med_last("earnings_per_share_diluted_fy_h", 7, 4)   # spec: median
    p["dps"] = at("dps_common_stock_prim_issue_fy_h")
    p["dps5"] = at("dps_common_stock_prim_issue_fy_h", 5)
    p["ebitda"] = at("ebitda_fy_h")
    p["ebitda_n5"] = med_last("ebitda_fy_h", 5, 3)
    p["ni"] = at("net_income_fy_h")
    p["rev"] = at("total_revenue_fy_h")
    p["rev1"] = at("total_revenue_fy_h", 1)
    p["debt"] = at("total_debt_fy_h")
    p["gp"] = at("gross_profit_fy_h")
    p["name"] = p.symbol.map(h["name"])

    # SEC year-end book, keyed by CIK for the reason build_panel.py states (a
    # ticker-keyed dict lets the preferred lines overwrite the big banks).
    book = json.loads((STUDY / "sec_book_cik.json").read_text())
    t2c = json.loads((STUDY / "ticker_cik.json").read_text())
    eq, gw, it = [], [], []
    for s, f in zip(syms, fys):
        b = book.get(t2c.get(str(s).upper().replace(".", "-"), ""), {}) or {}
        eq.append((b.get("equity") or {}).get(str(f), np.nan))
        gw.append((b.get("goodwill") or {}).get(str(f), 0.0))
        it.append((b.get("intang") or {}).get(str(f), 0.0))
    p["equity"] = pd.to_numeric(pd.Series(eq, index=p.index), errors="coerce")
    gw = pd.to_numeric(pd.Series(gw, index=p.index), errors="coerce").fillna(0.0)
    it = pd.to_numeric(pd.Series(it, index=p.index), errors="coerce").fillna(0.0)
    p["tbv"] = (p.equity - gw - it).where(p.equity > 0)
    return p


def route_panel(p):
    """The engine's own routing, applied to company-years (v1, verbatim)."""
    route = pd.Series([E.IND_ROUTE.get(i) for i in p.industry], index=p.index,
                      dtype=object)
    route = route.fillna(pd.Series([E.SEC_ROUTE.get(s) for s in p.sector],
                                   index=p.index, dtype=object))
    route = route.mask(p.industry.astype(str).str.contains("REIT", na=False), "reit")
    spac = (route == "bdc") & ((p.rev.fillna(0) < 1e6) |
                               p.name.astype(str).str.contains("Acquisition",
                                                               case=False, na=False))
    route = route.mask(spac, "spac")
    route = route.mask((route == "health") & p.industry.isin(E.BIOTECH_IND)
                       & (p.ni < 0), "biotech_loss")
    return route.fillna("industrial")


# --------------------------------------------------------------- the lenses
def _pos(s):
    """A multiple is only a multiple when its denominator was positive."""
    return s.where(np.isfinite(s) & (s > 0))


def build_lenses(p):
    """Every lens field LENS_SPEC names, rebuilt per (symbol, fiscal year)."""
    # --- discount rates. beta is recovered from the panel's own constant COE.
    beta = ((p.coe - STUDY_RF) / ERP).clip(0.3, 2.5)
    rf = p.fy.map(RF_AT_EVAL).astype(float)
    coe = (rf + beta * ERP).clip(0.05, 0.20)
    wacc = coe                       # STATED PROXY: no debt-cost history exists
    p["coe_y"], p["wacc"] = coe, wacc
    g = G_FLAT

    ev = p.ev.where(p.ev > 0)
    mcap = p.mcap.where(p.mcap > 0)

    # --- D  Dividend (payers only, yield >= 0.5%)
    d0 = p.dps.where(p.dps > 0)
    dy = d0 / p.px
    d0 = d0.where(dy >= 0.005)
    ddm_g_impl = ((coe * p.px - d0) / (p.px + d0)).where(d0.notna())
    dps_g5 = ((p.dps / p.dps5.where(p.dps5 > 0)) ** (1 / 5) - 1)
    dps_g5 = dps_g5.where(np.isfinite(dps_g5) & (p.dps > 0))
    p["div_hurdle"] = (ddm_g_impl - dps_g5) * 100

    # --- B  Book / tangible book
    pb = _pos(mcap / p.equity.where(p.equity > 0))
    ptbv = _pos(mcap / p.tbv.where(p.tbv > 0))
    roe = (p.ni / p.equity.where(p.equity > 0))          # spec/task: NI / equity
    rote = (p.ni / p.tbv.where(p.tbv > 0))
    p["pb"], p["ptbv"] = pb, ptbv
    p["roe_hurdle"] = ((g + pb * (coe - g)) - roe) * 100
    p["rote_hurdle"] = ((g + ptbv * (coe - g)) - rote) * 100

    # --- C  Cycle (EPS twin, then the EV twin)
    eps_n7 = p.eps_n7.where(p.eps_n7 > 0)
    p["cycle_pos"] = (p.eps / eps_n7).where(eps_n7.notna())
    pe_norm = _pos(p.px / eps_n7)
    pe_trail = _pos(p.px / p.eps.where(p.eps > 0))
    peer_pe = pe_trail.groupby([p.route, p.fy]).transform("median")
    p["norm_prem"] = (pe_norm / peer_pe.where(peer_pe > 0) - 1) * 100
    ev_eb_n5 = _pos(ev / p.ebitda_n5.where(p.ebitda_n5 > 0))
    peer_n5 = ev_eb_n5.groupby([p.route, p.fy]).transform("median")
    p["n5_prem"] = (ev_eb_n5 / peer_n5.where(peer_n5 > 0) - 1) * 100

    # --- P  Peers: the route multiple, its premium and its percentile
    p["pe"] = pe_trail
    p["pcfo"] = _pos(1.0 / p.ocf_p.where(p.ocf_p > 0))   # ocf_p = OCF / mcap
    p["ev_ebitda"] = _pos(ev / p.ebitda.where(p.ebitda > 0))
    p["ev_gp"] = _pos(ev / p.gp.where(p.gp > 0))
    p["ev_sales"] = _pos(ev / p.rev.where(p.rev > 0))
    prem = pd.Series(np.nan, index=p.index)
    mult_pct = pd.Series(np.nan, index=p.index)
    for r, cols in ROUTE_MULT.items():
        m = p.route == r
        if not cols or not m.any():
            continue
        prems, pcts = [], []
        for c in cols:
            s = p[c].where(m)
            med = s.groupby([p.route, p.fy]).transform("median")
            prems.append((s / med.where(med > 0) - 1) * 100)
            pcts.append(s.groupby([p.route, p.fy]).rank(pct=True) * 100)
        prem = prem.mask(m, pd.concat(prems, axis=1).mean(axis=1, skipna=True))
        mult_pct = mult_pct.mask(m, pd.concat(pcts, axis=1).mean(axis=1, skipna=True))
    p["mult_prem"] = prem
    rev_g = (p.rev / p.rev1.where(p.rev1 > 0) - 1)
    growth_pct = rev_g.where(np.isfinite(rev_g)).groupby([p.route, p.fy]).rank(pct=True) * 100
    p["gvm"] = growth_pct - mult_pct

    # --- E  Earnings power. EBIT ~ NI/(1-t) so NOPAT collapses to NI (stated).
    nopat = p.ni
    epv_ev = (nopat / wacc) / ev
    p["growth_share"] = ((1 - epv_ev) * 100).clip(0, 100).where(epv_ev.notna())

    # --- G  Graham (EPS > 0)
    Y = np.maximum(rf + 0.01, 0.044) * 100
    eps_pos = p.eps.where(p.eps > 0)
    gimpl = ((p.px * Y / (4.4 * eps_pos)) - 8.5) / 2
    eps_g5 = ((p.eps / p.eps5.where(p.eps5 > 0)) ** (1 / 5) - 1) * 100
    eps_g5 = eps_g5.where(np.isfinite(eps_g5) & (p.eps > 0))
    p["graham_hurdle"] = (gimpl - eps_g5).replace([np.inf, -np.inf], np.nan)

    # --- K  CAP years (financial routes excluded, LENS_SPEC line 37)
    ic = (p.debt.clip(lower=0) + p.equity).where(lambda s: s > 0)
    roic = (nopat / ic).replace([np.inf, -np.inf], np.nan)
    eva = (roic - wacc) * ic
    mva = ev - ic
    cap = (mva / eva).where((eva > 0) & (mva > 0))
    p["roic_spread"] = (roic - wacc) * 100
    p["cap_years"] = cap.clip(upper=CAP_MAX).mask(p.route.isin(FIN_ROUTES))

    # --- F  Floor: not buildable on this panel (see UNBUILDABLE)
    p["floor_pct"] = np.nan

    # oriented scoring columns: higher = more attractive, always
    for m, o in ORIENT.items():
        p["s_" + m] = p[m] * o
    return p


# ----------------------------------------------------------------- scoring
def score_cell(g, m):
    """v1's function, verbatim in method, split into halves."""
    n_tot = len(g)
    sub = g[g[m].notna() & np.isfinite(g[m])]
    cov = len(sub) / n_tot if n_tot else 0.0
    ics, spreads, cells = {}, {}, {}
    for fy, gy in sub.groupby("fy"):
        if len(gy) < MIN_CELL:
            continue
        if gy[m].nunique() < 3:          # a clipped constant cannot rank
            continue
        ic = stats.spearmanr(gy[m], gy.fwd).correlation
        if ic != ic:
            continue
        ics[int(fy)] = float(ic)
        cells[int(fy)] = int(len(gy))
        q = gy[m].rank(pct=True)
        top, bot = gy.fwd[q > 0.8].mean(), gy.fwd[q <= 0.2].mean()
        if top == top and bot == bot:
            spreads[int(fy)] = float(top - bot)
    return cov, len(sub), ics, spreads, cells


def t_of(vals):
    a = np.array(vals, dtype=float)
    if len(a) < 2:
        return np.nan, np.nan, np.nan
    sd = a.std(ddof=1)
    if not sd:
        return float(a.mean()), np.nan, np.nan
    t = a.mean() / (sd / np.sqrt(len(a)))
    p = float(2 * stats.t.sf(abs(t), len(a) - 1))
    return float(a.mean()), float(t), p


def bh(pvals, q=Q_FDR):
    """Benjamini-Hochberg step-up. Returns a boolean mask in input order."""
    idx = [i for i, v in enumerate(pvals) if v == v]
    if not idx:
        return [False] * len(pvals)
    order = sorted(idx, key=lambda i: pvals[i])
    m = len(order)
    keep, kmax = [False] * len(pvals), -1
    for rank, i in enumerate(order, 1):
        if pvals[i] <= q * rank / m:
            kmax = rank
    for rank, i in enumerate(order, 1):
        if rank <= kmax:
            keep[i] = True
    return keep


def tier_of(t_test, passed):
    if t_test != t_test:
        return "untested"
    if t_test <= -2:
        return "investigate"
    if t_test >= 2 and passed:
        return "edge"
    if t_test >= 1.3:
        return "weak"
    return "none"


def _r(v, nd=4):
    if v is None:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if f != f or np.isinf(f) else round(f, nd)


def _s(v):
    return "" if v is None else f"{v}"


# -------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="write the grid, score nothing")
    ap.add_argument("--fresh", action="store_true", help="ignore split_ckpt_v2.json")
    a = ap.parse_args()
    t0 = time.time()

    grid = build_grid()
    as_of = pd.Timestamp.utcnow().strftime("%Y-%m-%d")
    head = {
        "version": 2,
        "grid": grid,
        "as_of": as_of,
        "split": {"train": list(TRAIN), "test": list(TEST)},
        "gate": ("chronological split fy2021-24 (train fy2017-20); "
                 "heat = test-half t>=2 + BH q0.10"),
        "universe": "US, company-years, fy2017-2024, 30-Jun scoring date",
        "min_cell": MIN_CELL, "q_fdr": Q_FDR,
        "orient": ORIENT,
        "orient_note": ("every metric is scored as metric x orient, so a POSITIVE "
                        "ic/t always means the metric ranks the way LENS_SPEC "
                        "claims (low hurdle / low multiple / high floor = "
                        "attractive). A significantly NEGATIVE t is an "
                        "`investigate`, never a sign flip."),
        "proxies": {
            "coe": "10Y UST at 30-Jun of fy+1 + 5% x beta, beta constant per name",
            "wacc": "= COE (no cost-of-debt history on this panel; levered names' "
                    "WACC is overstated, so their cap_years is understated)",
            "ebit": "net income grossed up at 21%, so NOPAT = net income exactly "
                    "(no interest add-back; levered ROIC understated)",
            "g": "flat 3% (LENS_SPEC: g = min(gbar, 3%))",
            "peer_median": "within (route, fiscal year) on the US panel",
            "book": "SEC year-end equity/goodwill/intangibles keyed by CIK",
            "eps_n7": "MEDIAN of <=7 fiscal EPS ending at fy (>=4 present)",
            "ebitda_n5": "MEDIAN of <=5 fiscal EBITDA ending at fy (>=3 present)",
        },
        "results": []}
    RESULTS.write_text(json.dumps(head, indent=1))
    print(f"grid pre-registered: {len(grid)} cells -> {RESULTS.name}", flush=True)
    if a.dry:
        for c in grid:
            print(f"  {c['route']:<13} {c['lens']:<2} {c['candidate']:<10} "
                  f"{c['metric']}{'  [unbuildable]' if 'note' in c else ''}")
        return

    print("• panel", flush=True)
    p = load_panel()
    p["route"] = route_panel(p)
    print(f"  {len(p)} company-years, {p.symbol.nunique()} symbols, "
          f"{p.route.nunique()} routes", flush=True)

    print("• rebuilding the v2 lens fields historically", flush=True)
    p = build_lenses(p)
    for m in ORIENT:
        print(f"  {m:<14} cov {p[m].notna().mean():.3f}", flush=True)

    ck = {}
    if CKPT.exists() and not a.fresh:
        try:
            ck = json.loads(CKPT.read_text())
        except Exception:
            ck = {}

    rows = []
    for r, gr in p.groupby("route"):
        cells = [c for c in grid if c["route"] == r]
        if not cells:
            continue
        if r in ck and not a.fresh:
            rows += ck[r]
            print(f"  {r:<13} resumed from checkpoint ({len(ck[r])})", flush=True)
            continue
        got = []
        for c in cells:
            rec = {"route": r, "lens": c["lens"], "metric": c["metric"],
                   "model_id": c["metric"], "candidate": c["candidate"],
                   "orient": c["orient"],
                   "orient_txt": "lower_is_better" if c["orient"] < 0
                                 else "higher_is_better",
                   "n_route_cy": int(len(gr))}
            col = "s_" + c["metric"]
            if "note" in c or gr[c["metric"]].notna().sum() == 0:
                rec.update({"tier": "untested", "cov": 0.0,
                            "why": c.get("note", "metric is empty on this route")})
                got.append(rec)
                continue
            cov, n_cy, ics, spreads, ycells = score_cell(gr, col)
            tr = [v for y, v in ics.items() if TRAIN[0] <= y <= TRAIN[1]]
            te = [v for y, v in ics.items() if TEST[0] <= y <= TEST[1]]
            sp_te = [v for y, v in spreads.items() if TEST[0] <= y <= TEST[1]]
            te_cells = [v for y, v in ycells.items() if TEST[0] <= y <= TEST[1]]
            ic_f, t_f, _ = t_of(list(ics.values()))
            ic_tr, t_tr, _ = t_of(tr)
            ic_te, t_te, p_te = t_of(te)
            rec.update({"n_years": len(ics), "n_cy": int(n_cy),
                        "cov": round(cov, 3),
                        "ic_full": _r(ic_f), "t_full": _r(t_f, 2),
                        "ic_train": _r(ic_tr), "t_train": _r(t_tr, 2),
                        "n_train": len(tr), "n_test": len(te),
                        "ic_test": _r(ic_te), "t_test": _r(t_te, 2),
                        "q5q1_test": _r(np.mean(sp_te) * 100, 1) if sp_te else None,
                        "p_test": _r(p_te, 4),
                        # the SMALLEST scored year cell in the test half — a cell
                        # under 30 names is reported but never headlined
                        "n_cell_min_test": min(te_cells) if te_cells else None,
                        "thin": bool(te_cells and min(te_cells) < 30),
                        "cells_by_year": {str(k): v for k, v in sorted(ycells.items())},
                        "ics_by_year": {str(k): round(v, 4)
                                        for k, v in sorted(ics.items())}})
            if len(ics) < MIN_YRS_FULL or len(te) < MIN_YRS_HALF:
                rec["tier"] = "untested"
                rec["why"] = (f"{len(ics)}/8 yearly ICs, {len(te)}/4 in the test "
                              f"half — under the pre-registered minimum "
                              f"({MIN_YRS_FULL}/{MIN_YRS_HALF}); route-years never "
                              f"reach {MIN_CELL} names on this metric")
                rec["t_test"] = rec["t_test"] if len(te) >= 2 else None
                rec["p_test"] = None
            got.append(rec)
        ck[r] = got
        CKPT.write_text(json.dumps(ck, indent=1))
        rows += got
        print(f"  {r:<13} {len(got)} cells", flush=True)

    pv = [x.get("p_test") if x.get("p_test") is not None else np.nan for x in rows]
    keep = bh(pv, Q_FDR)
    n_scored = sum(1 for v in pv if v == v)
    for rec, k in zip(rows, keep):
        rec["bh_pass"] = bool(k)
        if rec.get("tier") != "untested":
            rec["tier"] = tier_of(rec.get("t_test") if rec.get("t_test") is not None
                                  else np.nan, k)
        # the same p under a normal reference, reported ONLY as a sensitivity:
        # 4 yearly ICs give the t 3 degrees of freedom and BH is unforgiving there.
        t = rec.get("t_test")
        rec["p_test_normal"] = (_r(float(2 * stats.norm.sf(abs(t))), 4)
                                if t is not None else None)
    keep_n = bh([x["p_test_normal"] if x.get("p_test_normal") is not None else np.nan
                 for x in rows], Q_FDR)
    for rec, k in zip(rows, keep_n):
        rec["bh_pass_normal"] = bool(k)

    # (route, lens) -> the ONE cell that decides that lens's tier on that route:
    # the route's own primary hurdle where the lens is its primary, else the
    # cross-lens candidate for that lens (norm_prem, not cycle_pos, carries C).
    canon = {"P": "gvm", "K": "cap_years", "E": "growth_share", "C": "norm_prem"}
    chosen = {}
    for rec in rows:
        r, ln = rec["route"], rec["lens"]
        prim = rec["candidate"] == "primary"
        if not (prim or rec["metric"] == canon.get(ln)):
            continue
        if (r, ln) in chosen and not prim:
            continue           # the route's own primary always wins its lens
        chosen[(r, ln)] = rec
    lens_tier = {}
    for rec in rows:
        rec["lens_tier_cell"] = False
    for (r, ln), rec in chosen.items():
        rec["lens_tier_cell"] = True
        lens_tier.setdefault(r, {})[ln] = {
            "metric": rec["metric"], "orient": rec["orient"],
            "tier": rec["tier"], "t_test": rec.get("t_test"),
            "ic_test": rec.get("ic_test"), "q5q1_test": rec.get("q5q1_test"),
            "candidate": rec["candidate"]}

    head["results"] = rows
    head["lens_tier"] = lens_tier
    head["lens_tier_note"] = ("engine lookup: lens_tier[route][lens].tier. The "
                              "route's primary lens is decided by its own hurdle "
                              "cell; every other lens by its cross-lens candidate "
                              "(P->gvm, K->cap_years, E->growth_share, "
                              "C->norm_prem). A missing (route, lens) was never "
                              "registered: show the lens, never heat it.")
    head["n_tests_scored"] = n_scored
    head["runtime_s"] = round(time.time() - t0, 1)
    RESULTS.write_text(json.dumps(head, indent=1))
    ok = sum(1 for x in rows if x["tier"] == "edge")
    print(f"\n{len(rows)} cells · {n_scored} scored · BH q{Q_FDR} over {n_scored} "
          f"tests · edge {ok} · weak "
          f"{sum(1 for x in rows if x['tier'] == 'weak')} · none "
          f"{sum(1 for x in rows if x['tier'] == 'none')} · investigate "
          f"{sum(1 for x in rows if x['tier'] == 'investigate')} · untested "
          f"{sum(1 for x in rows if x['tier'] == 'untested')}", flush=True)
    print(f"runtime {head['runtime_s']}s -> {RESULTS.name}", flush=True)

    hdr = f"{'route':<13}{'ln':<3}{'cand':<11}{'metric':<15}{'or':>3}{'cov':>6}" \
          f"{'ic_f':>7}{'t_f':>6}{'ic_tr':>7}{'t_tr':>6}{'ic_te':>7}{'t_te':>6}" \
          f"{'q5q1':>7}{'tier':>12}"
    print("\n" + hdr)
    for x in sorted(rows, key=lambda z: (z["route"], z["candidate"], z["metric"])):
        print(f"{x['route']:<13}{x['lens']:<3}{x['candidate']:<11}"
              f"{str(x['metric'])[:14]:<15}{x['orient']:>3}"
              f"{_s(x.get('cov')):>6}{_s(x.get('ic_full')):>7}{_s(x.get('t_full')):>6}"
              f"{_s(x.get('ic_train')):>7}{_s(x.get('t_train')):>6}"
              f"{_s(x.get('ic_test')):>7}{_s(x.get('t_test')):>6}"
              f"{_s(x.get('q5q1_test')):>7}{x['tier']:>12}")


if __name__ == "__main__":
    main()
