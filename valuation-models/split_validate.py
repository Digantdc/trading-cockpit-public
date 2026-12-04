"""Chronological-split validation of every ◇ Models route (pre-registered).

WHAT THIS IS. The August study (`archive/valmodel-study/`) measured every candidate
valuation metric on the FULL sample, fy2017-2024, and those full-sample t-stats are
what `pipeline/engine_valuation_models.py` currently hard-codes as each route's
evidence. A full-sample t-stat is not a gate: the metric set was chosen after
looking at the same eight years it is scored on. CAPITAL_IMPROVEMENTS_SPEC.md
lines 47-85 pre-registered the fix — freeze the grid, split the years
chronologically, and let only the TEST half decide.

THE DESIGN, unchanged from the pre-registration:
  * score on 30 June of fy+1 (six-month filing lag), forward 12m TOTAL return to
    30 June of fy+2 with the following year's declared dividend added back;
  * within-(route, fiscal-year) Spearman rank IC against that forward return;
  * the statistic is the t of the YEARLY ICs — one IC per non-overlapping year, so
    the observations are date-clustered by construction rather than by correction;
  * Q5-Q1 in points a year as the same fact in PM units;
  * TRAIN fy2017-2020 / TEST fy2021-2024. Both halves are reported; only the test
    half decides;
  * Benjamini-Hochberg FDR at q = 0.10 across the WHOLE grid, which is written to
    split_results.json BEFORE any scoring runs;
  * a NEGATIVE significant IC triggers investigation, never a sign flip.

TIER RULE (pre-committed): edge = test-half t >= 2 AND BH pass · weak = 1.3 <= t < 2
· none otherwise · investigate = t <= -2.

Run:  python3 valuation-models/split_validate.py            (full run)
      python3 valuation-models/split_validate.py --dry       (write the grid only)
Checkpoints per route to split_ckpt.json; a rerun resumes from there
(--fresh discards them).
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

# The routing table and the DCF are IMPORTED, never re-implemented: the whole
# point of the exercise is to score the rows the way the shipping face routes
# them and to run the shipping engine's own fade schedule.
import engine_valuation_models as E                                # noqa: E402
from fetch_valuation import (PROJ_YEARS, FADE_CAP, FADE_FLOOR,     # noqa: E402
                             ERP, forward_ev, terminal_g, terminal_roic,
                             _fade_path, implied_g0)

RESULTS = HERE / "split_results.json"
CKPT = HERE / "split_ckpt.json"

TRAIN = (2017, 2020)
TEST = (2021, 2024)
MIN_CELL = 25          # verbatim from archive/valmodel-study/score.py
MIN_YRS_FULL = 6       # of 8 — a candidate scored on fewer is reported untested
MIN_YRS_HALF = 3       # of 4
Q_FDR = 0.10
STUDY_RF = 0.0471      # the constant risk-free the study baked into panel.coe
TAX = 0.21             # US statutory; the EBIT proxy is grossed up at this rate

# US 10Y Treasury yield at the SCORING date (30 June of fy+1), decimal. Constant
# within a year, so it moves the cross-section only through each name's beta.
RF_AT_EVAL = {2017: 0.0285, 2018: 0.0200, 2019: 0.0066, 2020: 0.0145,
              2021: 0.0298, 2022: 0.0381, 2023: 0.0436, 2024: 0.0425}

# ---------------------------------------------------------------- the grid
# engine model id -> panel column, ALREADY oriented higher = more attractive.
# dcf_fv is not in the panel and is rebuilt below; ncav has no history to rebuild
# from (see UNTESTABLE).
METRIC_OF = {
    "ptbv": "warr_ptbv",          # warranted P/TBV from ROTE vs the traded P/TBV
    "pe_n7": "ep_n7",             # 7y-mean EPS / price
    "cca_pe": "ep",               # trailing EPS / price
    "cca_gp": "gp_ev",            # gross profit / EV
    "cca_ebitda": "ebitda_ev",
    "cca_ebitda_n5": "ebitda_ev_n5",
    "cca_sales": "sales_ev",
    "cca_cfo": "ocf_p",           # operating cash flow per share / price
    "cca_fcf": "fcf_ev",
    "cca_pb": "bp",               # book / market cap
    "pnav": "bp",                 # same column; P/NAV is P/B on a marked book
    "ddm": "dy",                  # dividend yield, PAYERS ONLY (NaN, never 0)
    "rim": "ri",                  # residual-income value / market cap - 1
    "graham": "graham",
    "dcf_fv": "dcf_up",           # rebuilt here from the shipping engine
}
UNTESTABLE = {
    "ncav": "NCAV needs current assets and total liabilities per fiscal year. "
            "TradingView serves no history array for either (probed: "
            "cash_n_short_term_invest_fy_h and the balance-sheet detail lines are "
            "not served), and SEC frames were pulled for equity/goodwill/intangibles "
            "only. The biotech_loss below-net-cash flag therefore cannot be "
            "re-measured on this panel.",
}

# Models whose fair value runs through ENTERPRISE value. `fetch_valuation` masks
# these on Financials/Real Estate and the engine masks them by ROUTE; the same
# mask is applied here so a consensus never averages a number the face would not
# have shown.
EV_MASKED = {"dcf_fv", "cca_ebitda", "cca_ebitda_n5", "cca_sales", "cca_gp",
             "cca_fcf"}
FIN_ROUTES = E.FIN_ROUTES          # bank bdc spac insurer assetmgr lender reit

# Consensus = the mean of the within-(route, year) percentile ranks of every
# applicable model's upside. Within one route-year the percentile rank of a
# peer-multiple upside IS the percentile rank of its driver yield (fv = peer x
# driver, and the peer multiple is a constant inside the group), so ranking the
# panel metric and ranking the engine's `up_*` are the same operation.
CONSENSUS_POOL = ["dcf_fv", "ddm", "rim", "graham", "pe_n7", "cca_ebitda",
                  "cca_ebitda_n5", "cca_sales", "cca_gp", "cca_pe", "cca_pb",
                  "cca_cfo", "cca_fcf", "ptbv"]
MIN_CONSENSUS_MODELS = 3

# The pairs the assessment actually recommends as pairs (§4).
PAIRS = {"bank": ["ptbv", "pe_n7"], "utility": ["ddm", "cca_ebitda_n5"],
         "staples": ["ddm", "cca_gp"], "energy": ["ddm", "cca_cfo"]}

# The two reverse-DCF read-outs ◆ Capital ships, scored on the routes where the
# forward DCF is the primary. Both are oriented so higher = more attractive by
# negation: a LOW required-growth hurdle and a LOW implied exit multiple are the
# attractive states.
CAPITAL_CANDIDATES = {"capital_hurdle": "cap_hurdle_neg",
                      "capital_exit_x": "cap_exit_x_neg"}
CAPITAL_ROUTES = ["industrial", "consdisc", "comm", "it", "materials"]


def build_grid():
    """Every (route, model, candidate) cell, frozen before a single IC is run."""
    grid = []
    for r, (prim, sec, _reason, _ev) in E.ROUTES.items():
        if r == "spac":
            continue                        # no operating business to value
        if r == "bank":
            # ROUTES["bank"] ships the two as ONE primary pair; scored as
            # primary, secondary and pair so the composite claim is separable.
            cands = [("ptbv", "primary"), ("pe_n7", "secondary")]
        else:
            cands = [(m, "primary") for m in prim[:1]] + \
                    [(m, "secondary") for m in sec[:1]]
        for mid, kind in cands:
            if mid in UNTESTABLE:
                grid.append({"route": r, "model_id": mid, "candidate": kind,
                             "metric": None, "note": UNTESTABLE[mid]})
            else:
                grid.append({"route": r, "model_id": mid, "candidate": kind,
                             "metric": METRIC_OF[mid]})
        if r in PAIRS:
            grid.append({"route": r, "model_id": "+".join(PAIRS[r]),
                         "candidate": "pair", "metric": "pair_" + r})
        if r == "biotech_loss":
            grid.append({"route": r, "model_id": "ncav", "candidate": "flag",
                         "metric": None, "note": UNTESTABLE["ncav"]})
        grid.append({"route": r, "model_id": "consensus", "candidate": "consensus",
                     "metric": "cons_" + r})
        if r in CAPITAL_ROUTES:
            for cid, col in CAPITAL_CANDIDATES.items():
                grid.append({"route": r, "model_id": cid, "candidate": "capital",
                             "metric": col})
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


def load_panel():
    p = pd.read_pickle(STUDY / "panel.pkl")
    p = p[(p.fy >= TRAIN[0]) & (p.fy <= TEST[1]) & p.fwd.notna()].copy()
    # trim the 1% tails of forward return so one meme year cannot own an IC
    lo, hi = p.fwd.quantile([0.005, 0.995])
    p["fwd"] = p.fwd.clip(lo, hi)

    h = pd.read_pickle(STUDY / "tv_hist.pkl")
    h = h[h.symbol.notna()].drop_duplicates("symbol").set_index("symbol")
    hist = _hist_maps(h, ["total_revenue_fy_h", "free_cash_flow_fy_h",
                          "net_income_fy_h", "ebitda_fy_h", "total_debt_fy_h",
                          "capital_expenditures_unchanged_fy_h"])

    def at(col, off=0):
        m = hist[col]
        return np.array([(m.get(s) or {}).get(f - off, np.nan)
                         for s, f in zip(p.symbol, p.fy)], dtype=float)

    p["rev"] = at("total_revenue_fy_h")
    p["rev5"] = at("total_revenue_fy_h", 5)
    p["fcf_a"] = at("free_cash_flow_fy_h")
    p["ni"] = at("net_income_fy_h")
    p["ebitda_a"] = at("ebitda_fy_h")
    p["debt"] = at("total_debt_fy_h")
    p["capex"] = at("capital_expenditures_unchanged_fy_h")
    p["name"] = p.symbol.map(h["name"])
    p["ebit_live"] = p.symbol.map(h["ebit_ttm"])
    p["ebitda_live"] = p.symbol.map(h["ebitda_ttm"])

    # SEC year-end book equity, keyed by CIK for the reason build_panel.py states
    book = json.loads((STUDY / "sec_book_cik.json").read_text())
    t2c = json.loads((STUDY / "ticker_cik.json").read_text())
    eq = []
    for s, f in zip(p.symbol, p.fy):
        b = book.get(t2c.get(str(s).upper().replace(".", "-"), ""), {}) or {}
        eq.append((b.get("equity") or {}).get(str(f), np.nan))
    p["equity"] = pd.to_numeric(pd.Series(eq, index=p.index), errors="coerce")
    return p


def route_panel(p):
    """The engine's own routing, applied to company-years."""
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


def build_dcf(p, ebit_mode="ni_grossup"):
    """Run ◆ Capital's OWN forward and reverse DCF on company-years.

    Returns (dcf_up, hurdle, implied_x). Every function that touches the fade
    schedule is imported from fetch_valuation, so this cannot drift from the
    shipping engine.

    THE EBIT PROXY. TradingView serves no operating-income history array, so EBIT
    is proxied. `ni_grossup` grosses net income up at the 21% statutory rate —
    note that NOPAT = EBIT x (1 - t) then collapses back to net income exactly, so
    the proxy's real content is "NOPAT = net income", i.e. it ignores the interest
    add-back and understates the terminal margin on levered names. `ebitda_ratio`
    is the sensitivity check: historical EBITDA scaled by the LIVE sector-median
    EBIT/EBITDA ratio.
    """
    beta = ((p.coe - STUDY_RF) / ERP).clip(0.3, 2.5)
    rf = p.fy.map(RF_AT_EVAL).astype(float)
    wacc = (rf + beta * ERP).clip(0.05, 0.20)
    gt = terminal_g(wacc, 0.04)
    if ebit_mode == "ni_grossup":
        ebit = p.ni / (1 - TAX)
    else:
        ratio = (p.ebit_live / p.ebitda_live.where(p.ebitda_live > 0))
        med = ratio.where(ratio.between(0, 1.2)).groupby(p.sector).median()
        ebit = p.ebitda_a * p.sector.map(med).fillna(ratio.median())
    nopat = ebit * (1 - TAX)
    ic = p.debt.clip(lower=0) + p.equity
    roic = (nopat / ic.where(ic > 0)).replace([np.inf, -np.inf], np.nan)
    roic_t = terminal_roic(roic, wacc)
    g0 = ((p.rev / p.rev5.where(p.rev5 > 0)) ** (1 / 5) - 1)
    g0 = g0.where(np.isfinite(g0)).clip(FADE_FLOOR, FADE_CAP).fillna(0.05)
    yrs = pd.Series(float(PROJ_YEARS), index=p.index)
    net_debt = p.debt.fillna(0.0)
    d = pd.DataFrame({"revenue": p.rev, "fcf": p.fcf_a, "ebit": ebit,
                      "tax": pd.Series(TAX, index=p.index),
                      "ev": p.mcap + net_debt}, index=p.index)
    ok = (p.rev > 0) & p.fcf_a.notna() & ebit.notna() & (p.mcap > 0) & p.debt.notna()
    dd = d.fillna(0.0)

    ev_fwd = forward_ev(dd, g0, wacc, gt, yrs, roic_t).where(ok)
    eq_fwd = ev_fwd - net_debt
    dcf_up = (eq_fwd / p.mcap - 1).where(eq_fwd > 0)

    # reverse: the growth and the exit multiple today's price already demands
    pv, f_fin, fade = _fade_path(dd, g0, wacc, gt, yrs)
    disc_n = (1 + wacc) ** (yrs - 0.5)
    tv_req = (d["ev"] - pv) / disc_n
    ebitda_n = p.ebitda_a * fade
    implied_x = (tv_req * (1 + wacc) ** 0.5 / ebitda_n.where(ebitda_n > 0)).where(ok)
    implied_x = implied_x.where(implied_x.between(0, 500))
    req_cagr = implied_g0(dd, wacc, gt, yrs, roic_t).where(ok) * 100
    req_cagr = req_cagr.where(req_cagr.between(-49, 149))     # off the solver bounds
    hurdle = req_cagr - g0 * 100
    return dcf_up, hurdle, implied_x


def add_candidates(p):
    """Every composite column the grid names, built once for the whole panel."""
    # pairs and consensus are means of WITHIN-(route, year) percentile ranks
    def pct(col):
        s = p[col]
        return s.groupby([p.route, p.fy]).rank(pct=True).where(s.notna())

    ranks = {}
    for mid in set(CONSENSUS_POOL) | {m for v in PAIRS.values() for m in v}:
        col = METRIC_OF[mid]
        if col not in p.columns:
            continue
        ranks[mid] = pct(col)

    for r, members in PAIRS.items():
        rr = pd.concat([ranks[m] for m in members], axis=1)
        p["pair_" + r] = rr.mean(axis=1).where(rr.notna().all(axis=1) &
                                               (p.route == r))

    for r in p.route.unique():
        pool = [m for m in CONSENSUS_POOL
                if not (r in FIN_ROUTES and m in EV_MASKED) and m in ranks]
        rr = pd.concat([ranks[m] for m in pool], axis=1)
        n_ok = rr.notna().sum(axis=1)
        p["cons_" + r] = rr.mean(axis=1).where((n_ok >= MIN_CONSENSUS_MODELS) &
                                               (p.route == r))
        p.loc[p.route == r, "cons_n"] = n_ok[p.route == r]
    return p


# ----------------------------------------------------------------- scoring
def score_cell(g, m):
    """score.py's function, verbatim in method, split into halves.

    One IC per fiscal year within the route; the t of those yearly ICs is the
    date-clustered statistic because the windows do not overlap.
    """
    n_tot = len(g)
    sub = g[g[m].notna() & np.isfinite(g[m])]
    cov = len(sub) / n_tot if n_tot else 0.0
    ics, spreads, cells = {}, {}, {}
    for fy, gy in sub.groupby("fy"):
        if len(gy) < MIN_CELL:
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


# -------------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true", help="write the grid, score nothing")
    ap.add_argument("--fresh", action="store_true", help="ignore split_ckpt.json")
    a = ap.parse_args()
    t0 = time.time()

    grid = build_grid()
    as_of = pd.Timestamp.utcnow().strftime("%Y-%m-%d")
    head = {"grid": grid, "as_of": as_of,
            "split": {"train": list(TRAIN), "test": list(TEST)},
            "gate": ("chronological split fy2021-24 (train fy2017-20); "
                     "heat = test-half t>=2 + BH q0.10"),
            "universe": "US, company-years, fy2017-2024, 30-Jun scoring date",
            "min_cell": MIN_CELL, "q_fdr": Q_FDR, "results": []}
    RESULTS.write_text(json.dumps(head, indent=1))
    print(f"grid pre-registered: {len(grid)} cells -> {RESULTS.name}", flush=True)
    if a.dry:
        for c in grid:
            print(f"  {c['route']:<13} {c['candidate']:<10} {c['model_id']}")
        return

    print("• panel", flush=True)
    p = load_panel()
    p["route"] = route_panel(p)
    print(f"  {len(p)} company-years, {p.symbol.nunique()} symbols, "
          f"{p.route.nunique()} routes", flush=True)

    print("• rebuilding ◆ Capital's DCF historically", flush=True)
    dcf_up, hurdle, implied_x = build_dcf(p, "ni_grossup")
    # THE LIVE FACE NEVER SHOWS A DCF ON A FINANCIAL OR REAL-ESTATE NAME:
    # fetch_valuation's `dcf_ok` is keyed off MASK_SECTORS {Financials, Real
    # Estate}, so `fv_dcf_fv` is populated on 3 of 323 asset managers and 0 of
    # 222 insurers on the live tape. Scoring a DCF the face cannot render would
    # be measuring a column that does not exist, so the same mask is applied.
    masked = p.route.isin(set(FIN_ROUTES) | {"developer"})
    dcf_up = dcf_up.mask(masked)
    p["dcf_up"] = dcf_up
    p["cap_hurdle_neg"] = -hurdle
    p["cap_exit_x_neg"] = -implied_x
    alt_up, _, _ = build_dcf(p, "ebitda_ratio")
    both = p.dcf_up.notna() & alt_up.notna()
    sens = (float(stats.spearmanr(p.dcf_up[both], alt_up[both]).correlation)
            if both.sum() > 100 else None)
    print(f"  dcf_up cov {p.dcf_up.notna().mean():.3f} · hurdle "
          f"{hurdle.notna().mean():.3f} · exit_x {implied_x.notna().mean():.3f} · "
          f"EBIT-proxy rank sensitivity rho {sens}", flush=True)

    print("• pairs + consensus", flush=True)
    p = add_candidates(p)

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
            rec = {"route": r, "model_id": c["model_id"],
                   "candidate": c["candidate"], "n_route_cy": int(len(gr))}
            m = c.get("metric")
            if m is None or m not in gr.columns:
                rec.update({"tier": "untested", "why": c.get("note",
                            "metric not built on this panel")})
                got.append(rec)
                continue
            cov, n_cy, ics, spreads, cells = score_cell(gr, m)
            tr = [v for y, v in ics.items() if TRAIN[0] <= y <= TRAIN[1]]
            te = [v for y, v in ics.items() if TEST[0] <= y <= TEST[1]]
            sp_te = [v for y, v in spreads.items() if TEST[0] <= y <= TEST[1]]
            te_cells = [v for y, v in cells.items() if TEST[0] <= y <= TEST[1]]
            ic_f, t_f, _ = t_of(list(ics.values()))
            ic_tr, t_tr, _ = t_of(tr)
            ic_te, t_te, p_te = t_of(te)
            rec.update({"metric": m, "n_years": len(ics), "n_cy": int(n_cy),
                        "cov": round(cov, 3),
                        "ic_full": _r(ic_f), "t_full": _r(t_f, 2),
                        "ic_train": _r(ic_tr), "t_train": _r(t_tr, 2),
                        "n_train": len(tr), "n_test": len(te),
                        "ic_test": _r(ic_te), "t_test": _r(t_te, 2),
                        "q5q1_test": _r(np.mean(sp_te) * 100, 1) if sp_te else None,
                        "p_test": _r(p_te, 4),
                        # the SMALLEST scored year cell in the test half — a
                        # cell under 30 names is reported but never headlined
                        "n_cell_min_test": min(te_cells) if te_cells else None,
                        "thin": bool(te_cells and min(te_cells) < 30),
                        "cells_by_year": {str(k): v for k, v in sorted(cells.items())},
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

    head["results"] = rows
    head["n_tests_scored"] = n_scored
    head["dcf_ebit_proxy_rank_rho"] = _r(sens, 3) if sens else None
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

    hdr = f"{'route':<13}{'cand':<10}{'model':<16}{'cov':>6}{'ic_f':>7}{'t_f':>6}" \
          f"{'ic_tr':>7}{'t_tr':>6}{'ic_te':>7}{'t_te':>6}{'q5q1':>7}{'tier':>12}"
    print("\n" + hdr)
    for x in sorted(rows, key=lambda z: (z["route"], z["candidate"])):
        print(f"{x['route']:<13}{x['candidate']:<10}{str(x['model_id'])[:15]:<16}"
              f"{_s(x.get('cov')):>6}{_s(x.get('ic_full')):>7}{_s(x.get('t_full')):>6}"
              f"{_s(x.get('ic_train')):>7}{_s(x.get('t_train')):>6}"
              f"{_s(x.get('ic_test')):>7}{_s(x.get('t_test')):>6}"
              f"{_s(x.get('q5q1_test')):>7}{x['tier']:>12}")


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


if __name__ == "__main__":
    main()
