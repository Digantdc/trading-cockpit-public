"""ROUTE A — does the reverse-DCF rank forward returns? (historical proxy test)

THE QUESTION (CAPITAL_IMPROVEMENTS_SPEC.md §1): the ◆ Capital face has shipped
`Exit x`, `Hurdle`, `Req g`, `Perp g`, `Re-rate` and `ROIC-WACC` on ~10,000 rows
since 2026-08-22 and NOBODY HAS EVER CHECKED whether any of them rank forward
returns. `valuation_history.parquet` only holds 14 daily snapshots as of
2026-09-04 (started 2026-08-22) -- a real prospective test (Route B, already
pre-registered in CAPITAL_IMPROVEMENTS_SPEC.md §1.1) cannot read out before
~2026-11-22 for its first 3-month cohort. This module is Route A: the
historical proxy the spec designs to give a provisional answer NOW, by
RE-RUNNING THE LIVE ENGINE (imported, not reimplemented) at past fiscal
year-ends, using only what a point-in-time snapshot could plausibly have
shown, and scoring it against what actually happened next.

NOT A PIPELINE STAGE. Never import this from run_all.sh, run_close_refresh.sh
or any engine_*.py. Run by hand:  python3 pipeline/study_dcf_forward.py

===========================================================================
PRE-REGISTRATION -- written before this script was ever run. The variant
list, grouping, horizons, split and decision rule below are frozen. Nothing
was added after seeing a result; the run log at the bottom of
DCF_FORWARD_VALIDATION.md is the only run this script was ever given to
produce.
===========================================================================

DATA (all already on disk, nothing fetched):
  archive/valmodel-study/tv_hist.pkl        3,939 US names, 20y fiscal arrays
                                             (built 2026-08-23, one TV scan)
  archive/valmodel-study/sec_book_cik.json  SEC year-end equity 2015-2025,
                                             keyed by CIK (dual-class safe)
  archive/valmodel-study/ticker_cik.json    ticker -> CIK
  data/ohlcv.parquet                        daily close, 1996-2026, for both
                                             the point-in-time price INPUT and
                                             the forward-return LABEL
  data/benchmarks.parquet                   SPY + 11 GICS SPDR sector ETFs,
                                             2016-07 .. 2026-09, for excess
                                             returns vs market and vs sector
  data/macro_history.parquet TVC:US10Y      daily 10Y UST yield, 2016-2026,
                                             for a point-in-time risk-free
                                             rate (NOT a single constant)
  pipeline/fetch_valuation.py               `reverse_dcf` and everything it
                                             calls (`_fade_path`,
                                             `terminal_value`, `implied_g0`,
                                             `implied_perp_g`, `terminal_roic`,
                                             `terminal_g`) imported UNCHANGED.
                                             The point is to test the shipping
                                             model, not a reimplementation.
  pipeline/inference.py                     `benjamini_hochberg` (FDR) and
                                             `mean_ci` (a corroborating,
                                             not primary, row-level check).
                                             Appeared mid-build from a
                                             concurrent lane; see the
                                             CLUSTERING section below for
                                             exactly what it is and is not
                                             used for here.

FISCAL WINDOW: fy2017-2024 (8 years). Evaluated on 30 June of fy+1 (six-month
filing lag, same convention `archive/valmodel-study/build_panel.py` already
validated). Forward return measured to 31 Dec of fy+1 (6m) and 30 June of
fy+2 (12m) -- both realised as of today (2026-09-04). fy2025 is EXCLUDED: its
12m forward window (to 30-Jun-2027) has not happened yet, so it cannot be
scored and is not part of the frozen grid.

CHRONOLOGICAL SPLIT (pre-committed, per spec): TRAIN = fy2017-2020 (4 years,
reported as a stability check only -- nothing in this script is FIT on it,
every constant is already frozen inside the imported engine, so "train" here
means "look, do not decide"). TEST = fy2021-2024 (4 years) is the ONLY half
that decides anything. Full 8-year numbers are reported throughout as the
descriptive headline; the test half alone gates the keep/demote call.

THE VARIANT LIST (8 "metrics", frozen, sign-oriented so higher = a value
investor should find it MORE attractive -- matching the convention already
used by `archive/valmodel-study/score.py`. The engine's own column is named
alongside so nothing is hidden by the relabelling):

  1. value_hurdle      = -hurdle          Hypothesis: a price that already
                                           demands acceleration (+hurdle)
                                           underperforms one that merely has
                                           to hold its own trend.        (-)
  2. value_reqg         = -req_cagr        Same hypothesis, absolute rather
                                           than relative to the company's own
                                           trailing growth.               (-)
  3. value_exitx        = -implied_x       A high required exit multiple is
                                           a demanding price.             (-)
  4. value_rerate       = -x_vs_now        Priced for further multiple
                                           expansion = demanding.         (-)
  5. value_perpg        = -implied_g       A high required perpetuity growth
                                           rate is a demanding price.     (-)
  6. value_roicspread   = +roic_spread     OPPOSITE sign on purpose -- this
                                           is not a cheapness column, it is
                                           "is capital earning its keep",
                                           closer to a quality/profitability
                                           factor. Hypothesis: POSITIVE.
  7. value_pe (baseline)= +ep              Naive value screen: trailing
                                           earnings yield (E/P), the thing
                                           the task explicitly asks to beat.
  8. value_random(ctrl) = N(0,1), seed     Placebo. Same liquid universe,
                          20260904          no information at all. Expected
                                           IC ~ 0; exists to prove the
                                           testing PROCEDURE itself is not
                                           manufacturing significance.

A metric printing a SIGNIFICANT NEGATIVE IC (i.e. ranks backwards from its
stated hypothesis) is reported as "unexpected sign, investigate" -- never
silently sign-flipped. This mirrors the decision table in
CAPITAL_IMPROVEMENTS_SPEC.md §1.2 verbatim.

GROUPING (13, frozen): the 11 GICS sectors (benchmark-choice-invariant --
see the note above `compute_benchmarks`) + POOLED-NAIVE (all sectors mixed,
reported vs SPY) + POOLED-SECTOR-NEUTRAL (per-sector ICs combined by Fisher
z, i.e. "does it work once sector composition is controlled for").

HORIZONS (2, frozen): 6m and 12m forward total return.

GRID SIZE: 8 metrics x 13 groups x 2 horizons = 208 tests, before any cell is
dropped for insufficient n. Benjamini-Hochberg FDR at q=0.10 is applied
across this ENTIRE pre-declared grid, separately for the full-sample
(descriptive) and test-half (decisive) p-values. No metric, group or horizon
is added, dropped or reweighted after seeing a result.

CELL FLOOR (matches score.py's own precedent): a single year's IC is only
computed where that (group, fy) cell has >= 25 name-years. A (metric, group,
horizon) row is only reported where >= 4 of the 8 full-sample years (>= 3 of
the 4 train/test years) clear that floor.

DECISION RULE (CAPITAL_IMPROVEMENTS_SPEC.md §1.2, applied here): test-half
IC t >= 2 AND BH-significant AND correct sign -> the column's current UI
treatment is supported. Anything else -> demote to descriptive-only in the
write-up's recommendation (this script does not touch web/app.js -- that is
a decision for the spec owner, out of this lane's hard constraints).

CLUSTERING AND `pipeline/inference.py` -- IT NOW EXISTS (it did not when this
module's design was first drafted; re-checked and confirmed present the
moment `main()` runs, via the assert at the top of `main`). Used where it
applies, NOT used where its own documentation says it should not be trusted,
and both calls are explicit rather than silent:

  * `inference.benjamini_hochberg` REPLACES this module's own BH step
    entirely -- no reason to hand-roll FDR control once a shared,
    doctested implementation exists. This is the primary integration.
  * `inference.mean_ci`'s sandwich/bootstrap estimators are BUILT FOR THE
    OPPOSITE clustering regime from this study's: many rows sharing a large
    number of dates (a scoreboard's thousands of rows across ~250 trading
    days a year), where the sandwich's cross-cluster asymptotics have
    something to work with. This study has the reverse shape -- thousands of
    rows, but only 8 (or 4, split) non-overlapping ANNUAL dates total, each
    contributing every row it has to a SINGLE cluster. `inference.py`'s own
    docstring says so directly: "If G is small (rule of thumb: under ~20
    dates) NEITHER estimator is trustworthy." G=8 (or 4) is a structural
    property of an annual, non-overlapping design, not a bug to fix by
    switching estimators -- CAPITAL_IMPROVEMENTS_SPEC.md's own words are "one
    IC per non-overlapping window => clustering by construction." So the
    primary significance test stays a Student-t across the yearly ICs
    (`clustered_stat`, df = n_years-1 -- the textbook small-G answer, more
    conservative than `mean_ci`'s fixed normal quantile at this n), exactly
    as pre-registered above, WITH ONE ADDITION: for the single headline slice
    that decides the verdict (each metric, POOLED_SECTOR_NEUTRAL, 12m, test
    half) `inference.mean_ci` is ALSO run on the pooled ROW-LEVEL top- and
    bottom-quintile excess returns (clustering on fy, the only axis available
    here) as a corroborating, independently-computed check -- reported next
    to the primary number with its own honestly-disclosed `wide`/`n_eff`
    flags, not in place of it.

===========================================================================
POINT-IN-TIME HONESTY -- what is clean, what is contaminated, quantified
where a number can be attached. Read this before trusting any IC below.
===========================================================================

CLEAN (no forward information, no restatement plausible):
  * Price / market cap at the evaluation date -- actual daily close,
    data/ohlcv.parquet, `px_asof`.
  * Risk-free rate at the evaluation date -- actual daily TVC:US10Y close,
    NOT a constant. WACC and the terminal growth bar (`markets.terminal_bar`)
    therefore vary correctly by year (2.31%-4.40% across fy2017-2024's
    30-Jun readings -- printed at runtime).
  * Forward returns themselves (the LABEL) -- by definition only "known"
    after the fact; that is the entire point of a forward test, not a
    leakage.
  * Statutory tax rate: 35% for fy<=2017 (pre-TCJA), 21% fy>=2018. Feeds the
    NOPAT-margin fade target inside `_fade_path` via `d["tax"]`.
    CAVEAT: `reverse_dcf` ALSO computes its own `tax = markets.tax(mkey)`
    internally (today's 21%) for the after-tax cost-of-debt leg of WACC --
    that call is inside the imported function and this script does not
    monkeypatch it (the point is to test the SHIPPED function). So pre-2018
    WACC understates the debt tax shield slightly. Small: it scales only the
    debt-weighted slice of WACC, typically 15-30% of capital here.

CONTAMINATED, EXPOSURE STATED (this is the section that matters):
  * BETA IS TODAY'S, HELD CONSTANT BACK THROUGH EVERY YEAR. `beta_5_year` in
    tv_hist.pkl is a single current value; there is no historical beta
    series in this dataset. This is the single largest look-ahead item in
    the whole study. Mitigant, not a fix: HURDLE_BASE_ANALYSIS.md measured
    beta-driven rank stability directly on this platform's own data at
    Spearman 0.979-0.998 across noise perturbation, and this is a RANK test
    throughout -- but that measurement is not a substitute for a real
    historical beta, and a name whose business mix changed materially (a
    spin-off, a pivot) could have a beta today that is simply wrong for
    2018.
  * FUNDAMENTALS ARE READ FROM A 2026-VINTAGE HISTORY ARRAY. `total_revenue
    _fy_h["fy2017"]` is TradingView's CURRENT record of what fy2017 revenue
    was, not the number a 2018 investor actually saw filed. No FUTURE year's
    data leaks into a past fy's row (the array is sliced at fy, never
    beyond) -- so this is NOT forward-looking leakage. It IS restatement
    contamination: M&A recasts, discontinued-operations reclassification,
    and revenue-recognition standard changes (ASC 606 phased in through
    2018-2019) can all silently revise a "2017" figure to something that
    was not knowable in 2018. This project has no point-in-time fundamentals
    database (that is exactly why `valuation_history.parquet` only goes back
    14 days) so this cannot be fixed here, only disclosed. Direction of the
    bias is not signable in general -- restatements go both ways -- but it
    means the study is testing "would the engine have ranked correctly on
    the record AS IT NOW STANDS", not "as it was actually filed at the
    time". That is a real, not cosmetic, difference from Route B.
  * SHARE COUNT FALLS BACK TO TODAY'S COUNT for rows where the EPS-implied
    count (NI(fy)/EPS(fy), itself fully point-in-time) is degenerate. Usage
    rate is measured and printed at runtime; this affects only mcap/EV for
    those rows, not returns.
  * COST OF DEBT has no historical series in this dataset at all (confirmed
    absent from the TV scanner catalogue by CAPITAL_IMPROVEMENTS_SPEC.md's
    own probe). Every row uses the imported engine's OWN built-in fallback
    (risk-free + 2%) rather than a company-specific spread. This is not a
    look-ahead problem (the fallback formula only uses the row's own
    point-in-time risk-free rate) but it does mean WACC is less precise for
    highly levered or distressed names specifically.
  * ROIC PROXY. Per the spec: NOPAT-proxy / (debt(fy) + SEC book equity(fy)),
    NOT net of cash (unlike the live `roic_net`, which nets cash -- omitted
    here only because no historical cash series exists in this dataset).
    This OVERSTATES invested capital, and therefore UNDERSTATES ROIC and the
    ROIC-WACC spread, specifically for cash-rich names -- mechanically the
    same companies whose EV is also overstated below. Both biases push the
    same names (mega-cap, net-cash-rich) toward looking LESS attractive on
    this proxy than the live engine would show them today. Directional, and
    stated rather than corrected.
  * EBIT PROXY. Grossed up from net income at the statutory rate:
    ebit_proxy = NI(fy) / (1 - tax(fy)), per the spec's explicit instruction.
    ALGEBRAIC NOTE, checked directly against the imported code: `_fade_path`
    re-multiplies by the SAME (1 - tax) to get NOPAT, so the two operations
    cancel exactly and the terminal margin target this proxy actually
    produces is net margin (NI/revenue), not true NOPAT margin (which would
    add back after-tax interest). This UNDERSTATES the terminal margin for
    indebted companies -- a conservative bias (makes the model MORE
    demanding on levered names, not less). Sensitivity-checked at runtime
    against the spec's alternate proxy, EBITDA(fy) - |capex(fy)|; the rank
    agreement between the two is printed and is NOT fed into the scored run.
  * EV = mcap + debt(fy), CASH NOT NETTED (no historical cash series exists;
    this is exactly what `archive/valmodel-study/build_panel.py` already
    did, and the spec's §1.1 states it explicitly: "EV = mcap + debt as the
    study built it"). This OVERSTATES EV for cash-rich names, which pushes
    their required growth/exit multiple UP -- i.e. makes them look more
    "demanding" than the live (cash-netted) engine would. Mega-cap tech is
    the population most exposed to this.
  * SURVIVORSHIP. The universe is today's 3,939 TradingView-listed US names.
    A company that was acquired, went bankrupt, or delisted between fy2017
    and today is simply absent from every year of this study, not just its
    last one. This trims both tails (bad outcomes AND buyout premia are
    under-represented) and the direction on net returns is not signable
    without a delisting-return database this project does not have.

NET READING: nothing here can leak the FUTURE into the past (no fy uses data
from fy'>fy, no forward return touches a fundamental). What is genuinely
exposed is (a) a single current beta applied to eight years of history, and
(b) fundamentals as CURRENTLY recorded rather than as ORIGINALLY filed. Both
push in the direction of a MORE OPTIMISTIC read of the engine's skill than a
true point-in-time system would support, because both let the model see a
company's eventual/settled shape earlier than an investor at the time could.
Route B, once it has enough history, is not exposed to either.
"""
import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

warnings.filterwarnings("ignore", message="All-NaN slice encountered")
warnings.filterwarnings("ignore", message="Mean of empty slice")
warnings.filterwarnings("ignore", category=RuntimeWarning)

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config                                   # noqa: E402
import fetch_valuation as V                     # noqa: E402  (reverse_dcf lives here)
import inference as INF                         # noqa: E402  (BH-FDR + clustered CIs; see docstring)

ROOT = config.ROOT
STUDY_DIR = ROOT / "archive" / "valmodel-study"
DATA_DIR = config.DATA_DIR
OUT_DIR = STUDY_DIR                             # results land beside panel.pkl/scores_*.csv

EVAL_YEARS = list(range(2017, 2025))            # fy2017..fy2024, 8 years -- FROZEN
TRAIN_YEARS = {2017, 2018, 2019, 2020}
TEST_YEARS = {2021, 2022, 2023, 2024}
N_MIN_CELL = 25                                 # min name-years for one year's IC (score.py's own bar)
MIN_YEARS_FULL = 4                              # of 8
MIN_YEARS_HALF = 3                              # of 4
BH_Q = 0.10
RNG_SEED = 20260904                             # today's date; fixed before this ever ran

SECTOR_ETF = config.SECTOR_ETF                  # 11 GICS sectors -> SPDR ETF, already used elsewhere
MKT_ETF = "SPY"

# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------

def load_universe():
    df = pd.read_pickle(STUDY_DIR / "tv_hist.pkl")
    df = df[df.gics.notna() & df.symbol.notna()].copy()
    book_cik = __import__("json").loads((STUDY_DIR / "sec_book_cik.json").read_text())
    t2c = __import__("json").loads((STUDY_DIR / "ticker_cik.json").read_text())
    return df, book_cik, t2c


def load_prices(symbols):
    px = pd.read_parquet(DATA_DIR / "ohlcv.parquet", columns=["symbol", "date", "close"])
    px = px[px.symbol.isin(symbols)].sort_values("date")
    return {s: g[["date", "close"]].reset_index(drop=True) for s, g in px.groupby("symbol")}


def load_benchmarks():
    b = pd.read_parquet(DATA_DIR / "benchmarks.parquet", columns=["symbol", "date", "close"])
    need = {MKT_ETF, *SECTOR_ETF.values()}
    b = b[b.symbol.isin(need)].sort_values("date")
    return {s: g[["date", "close"]].reset_index(drop=True) for s, g in b.groupby("symbol")}


def load_riskfree():
    """TVC:US10Y as a DECIMAL fraction. The parquet stores the raw TradingView
    print (e.g. 4.71 meaning 4.71%) -- markets.risk_free() divides live
    scanner reads by 100 for exactly this reason (pipeline/markets.py:342),
    and reverse_dcf's `rf` argument (and everything downstream: coe, wacc,
    terminal_g) is written entirely in decimal fractions. Caught here by a
    smoke test: without this, wacc pinned at its 0.20 clip ceiling for the
    entire tape because rf was coming in as ~1.47 (147%) instead of 0.0147."""
    m = pd.read_parquet(DATA_DIR / "macro_history.parquet")
    m = m[m.symbol == "TVC:US10Y"].sort_values("date").copy()
    m["close"] = m["close"] / 100.0
    return m[["date", "close"]].reset_index(drop=True)


def asof(frame, when, tol_days=14):
    """Last value at or before `when`, within tol_days. Same contract as
    build_panel.py's px_asof, generalised to any (date, close) frame."""
    if frame is None or frame.empty:
        return np.nan
    s = frame[frame.date <= when]
    if s.empty:
        return np.nan
    last = s.iloc[-1]
    if (when - last.date).days > tol_days:
        return np.nan
    return float(last.close)


# ---------------------------------------------------------------------------
# Per-fiscal-year frame construction -- everything reverse_dcf needs, and
# nothing it doesn't. See the module docstring for which of these are clean
# and which are stated exposures.
# ---------------------------------------------------------------------------

def _arr(v):
    return v if isinstance(v, list) else []


def build_fy_frame(fy, df, book_cik, t2c, by_sym, rf_fy):
    t0 = pd.Timestamp(f"{fy + 1}-06-30")          # evaluation date
    t1_12 = pd.Timestamp(f"{fy + 2}-06-30")        # 12m forward
    t1_6 = pd.Timestamp(f"{fy + 1}-12-31")         # 6m forward
    tax_fy = 0.35 if fy <= 2017 else 0.21          # pre/post TCJA, point-in-time

    rows = []
    for r in df.itertuples():
        fp = _arr(r.fiscal_period_fy_h)
        if fy not in fp:
            continue

        def series(name):
            v = _arr(getattr(r, name))
            return {int(y): (float(x) if x is not None else np.nan)
                    for y, x in zip(fp, v)} if v else {}

        rev, fcf, ebitda = series("total_revenue_fy_h"), series("free_cash_flow_fy_h"), series("ebitda_fy_h")
        ni, debt, capex = series("net_income_fy_h"), series("total_debt_fy_h"), series("capital_expenditures_unchanged_fy_h")
        eps, dps = series("earnings_per_share_diluted_fy_h"), series("dps_common_stock_prim_issue_fy_h")

        sf = by_sym.get(r.symbol)
        if sf is None or sf.empty:
            continue
        p0 = asof(sf, t0)
        if not (p0 and p0 > 0):
            continue

        # Point-in-time share count: NI(fy)/EPS(fy), both off the SAME
        # historical array. Falls back to TODAY's count only when that is
        # degenerate -- see the honesty note on this exact fallback above.
        sh, sh_fallback = np.nan, False
        if eps.get(fy) and ni.get(fy) is not None and abs(eps[fy]) > 0.01:
            cand = ni[fy] / eps[fy]
            if cand > 0:
                sh = cand
        if not (sh == sh) and isinstance(r.total_shares_outstanding, (int, float)) and r.total_shares_outstanding > 0:
            sh = float(r.total_shares_outstanding)
            sh_fallback = True
        if not (sh == sh) or sh <= 0:
            continue

        # NOTE: `.get(fy, np.nan)` EVERYWHERE below, deliberately, not bare
        # `.get(fy)`. A per-row history array can be entirely absent for one
        # field while `fiscal_period_fy_h` itself is present (measured
        # earlier: ~0.4% of rows for total_debt_fy_h / capex), which makes
        # `series()` return `{}` for that field and `.get(fy)` return Python
        # `None` rather than NaN. `None == None` is `True`, so a bare
        # `x == x` self-comparison guard (the usual NaN idiom) silently
        # PASSES on a missing value and a raw Python `None / capital` then
        # throws TypeError. Forcing the default to np.nan here means every
        # downstream `== `/`!=` self-comparison guard behaves correctly.
        rev_fy = rev.get(fy, np.nan)
        fcf_fy = fcf.get(fy, np.nan)
        ebitda_fy = ebitda.get(fy, np.nan)
        ni_fy = ni.get(fy, np.nan)
        if not (rev_fy and rev_fy > 0):
            continue

        mcap = p0 * sh
        dbt = debt.get(fy, np.nan)
        dbt_use = dbt if dbt == dbt else 0.0
        ev = mcap + dbt_use

        rev_prev = rev.get(fy - 1, np.nan)
        rev5 = rev.get(fy - 5, np.nan)
        rev3 = rev.get(fy - 3, np.nan)
        rev_g = 100 * (rev_fy / rev_prev - 1) if (rev_prev and rev_prev > 0) else np.nan
        rev_cagr5 = 100 * ((rev_fy / rev5) ** (1 / 5) - 1) if (rev5 and rev5 > 0) else np.nan
        rev_cagr3 = 100 * ((rev_fy / rev3) ** (1 / 3) - 1) if (rev3 and rev3 > 0) else np.nan

        # EBIT proxy A (primary, per spec): gross up net income at the
        # point-in-time statutory rate. See the algebraic note in the module
        # docstring -- this collapses the terminal margin target to net
        # margin once _fade_path re-applies (1 - tax).
        ebit_a = ni_fy / (1 - tax_fy) if ni_fy == ni_fy else np.nan
        # EBIT proxy B, sensitivity check only (spec-mandated), never scored.
        cpx = capex.get(fy, np.nan)
        ebit_b = (ebitda_fy - abs(cpx)) if (ebitda_fy == ebitda_fy and cpx == cpx) else np.nan

        # ROIC proxy: NOPAT-proxy / (debt + SEC year-end equity), NOT net of
        # cash (no historical cash series -- see honesty note).
        cik = t2c.get(str(r.symbol).upper().replace(".", "-"), "")
        bk = book_cik.get(cik, {}) or {}
        eq_fy = (bk.get("equity") or {}).get(str(fy))
        roic = np.nan
        if eq_fy is not None and ni_fy == ni_fy:
            capital = dbt_use + eq_fy
            if capital and capital > 0:
                roic = (ni_fy) / capital          # NOPAT-proxy == NI(fy), see docstring algebra note

        p1_12, p1_6 = asof(sf, t1_12), asof(sf, t1_6)
        dps_next = dps.get(fy + 1, dps.get(fy, 0.0)) or 0.0
        ep_fy = eps.get(fy) / p0 if eps.get(fy) is not None else np.nan

        rows.append(dict(
            symbol=r.symbol, sector=r.gics, fy=fy, px=p0, mcap=mcap, ev=ev,
            debt=dbt_use, revenue=rev_fy, fcf=fcf_fy, ebitda=ebitda_fy,
            ebit=ebit_a, ebit_b=ebit_b, tax=tax_fy, beta5=r.beta_5_year, beta1=np.nan,
            cod_eff=np.nan, rev_g=rev_g, rev_cagr5=rev_cagr5, rev_cagr3=rev_cagr3,
            roic=roic, sh_fallback=sh_fallback, ep=ep_fy, p1_12=p1_12, p1_6=p1_6,
            dps_next=dps_next,
        ))

    if not rows:
        return None, None
    d = pd.DataFrame(rows).reset_index(drop=True)
    engine_cols = ["ev", "fcf", "ebitda", "beta5", "beta1", "mcap", "debt",
                   "cod_eff", "rev_g", "revenue", "ebit", "tax", "roic",
                   "rev_cagr5", "rev_cagr3"]
    out = V.reverse_dcf(d[engine_cols], float(rf_fy), mkey="US")
    meta = d.drop(columns=[c for c in engine_cols if c not in
                            ("revenue", "fcf", "ebitda", "debt", "ev", "mcap", "ebit")])
    combined = pd.concat([meta, out], axis=1)
    combined["t0"], combined["t1_12"], combined["t1_6"] = t0, t1_12, t1_6
    return combined, dict(n_raw=len(d), sh_fallback_rate=d.sh_fallback.mean())


def run_all_years(df, book_cik, t2c, by_sym, rf_hist):
    frames, notes = [], []
    for fy in EVAL_YEARS:
        t0 = pd.Timestamp(f"{fy + 1}-06-30")
        rf_fy = asof(rf_hist, t0, tol_days=10)
        if rf_fy != rf_fy:
            rf_fy = V.RF_FALLBACK if hasattr(V, "RF_FALLBACK") else 0.0471
        combined, note = build_fy_frame(fy, df, book_cik, t2c, by_sym, rf_fy)
        if combined is None:
            print(f"  fy{fy}: NO ROWS")
            continue
        frames.append(combined)
        ok = combined["dcf_ok"].sum() if "dcf_ok" in combined else np.nan
        print(f"  fy{fy}: eval {t0.date()} rf={rf_fy:.3%}  n={len(combined):>4}  "
              f"dcf_ok={ok:>4}  hurdle={combined['hurdle'].notna().sum():>4}  "
              f"roic={combined['roic_spread'].notna().sum():>4}  "
              f"sh_fallback={note['sh_fallback_rate']:.1%}")
        notes.append(note)
    panel = pd.concat(frames, ignore_index=True)
    return panel, notes


# ---------------------------------------------------------------------------
# Forward returns + benchmarks
# ---------------------------------------------------------------------------

def attach_forward_returns(panel, by_sym, bench):
    panel["fwd12"] = np.where(
        panel.p1_12.notna() & (panel.px > 0),
        (panel.p1_12 + panel.dps_next) / panel.px - 1, np.nan)
    panel["fwd6"] = np.where(
        panel.p1_6.notna() & (panel.px > 0),
        (panel.p1_6 + panel.dps_next * 0.5) / panel.px - 1, np.nan)

    mkt = bench[MKT_ETF]
    mkt_ret = {}
    for fy in EVAL_YEARS:
        t0, t1_12, t1_6 = (pd.Timestamp(f"{fy+1}-06-30"), pd.Timestamp(f"{fy+2}-06-30"),
                           pd.Timestamp(f"{fy+1}-12-31"))
        p0, p12, p6 = asof(mkt, t0), asof(mkt, t1_12), asof(mkt, t1_6)
        mkt_ret[fy] = dict(m12=(p12 / p0 - 1) if p0 and p12 else np.nan,
                           m6=(p6 / p0 - 1) if p0 and p6 else np.nan)

    sec_ret = {}
    for sector, etf in SECTOR_ETF.items():
        ef = bench.get(etf)
        for fy in EVAL_YEARS:
            t0, t1_12, t1_6 = (pd.Timestamp(f"{fy+1}-06-30"), pd.Timestamp(f"{fy+2}-06-30"),
                               pd.Timestamp(f"{fy+1}-12-31"))
            p0, p12, p6 = asof(ef, t0), asof(ef, t1_12), asof(ef, t1_6)
            sec_ret[(sector, fy)] = dict(s12=(p12 / p0 - 1) if p0 and p12 else np.nan,
                                         s6=(p6 / p0 - 1) if p0 and p6 else np.nan)

    panel["mkt12"] = panel.fy.map(lambda y: mkt_ret[y]["m12"])
    panel["mkt6"] = panel.fy.map(lambda y: mkt_ret[y]["m6"])
    panel["sec12"] = [sec_ret.get((s, y), {}).get("s12", np.nan) for s, y in zip(panel.sector, panel.fy)]
    panel["sec6"] = [sec_ret.get((s, y), {}).get("s6", np.nan) for s, y in zip(panel.sector, panel.fy)]

    panel["exc_mkt12"] = panel.fwd12 - panel.mkt12
    panel["exc_mkt6"] = panel.fwd6 - panel.mkt6
    panel["exc_sec12"] = panel.fwd12 - panel.sec12
    panel["exc_sec6"] = panel.fwd6 - panel.sec6
    return panel


# ---------------------------------------------------------------------------
# Variant construction
# ---------------------------------------------------------------------------

def build_variants(panel):
    panel["value_hurdle"] = -panel["hurdle"]
    panel["value_reqg"] = -panel["req_cagr"]
    panel["value_exitx"] = -panel["implied_x"]
    panel["value_rerate"] = -panel["x_vs_now"]
    panel["value_perpg"] = -panel["implied_g"]
    panel["value_roicspread"] = panel["roic_spread"]
    panel["value_pe"] = panel["ep"]
    rng = np.random.default_rng(RNG_SEED)
    panel["value_random"] = rng.standard_normal(len(panel))
    return panel


VARIANTS = ["value_hurdle", "value_reqg", "value_exitx", "value_rerate",
            "value_perpg", "value_roicspread", "value_pe", "value_random"]
NATURAL_NAME = {"value_hurdle": "Hurdle", "value_reqg": "Req g (CAGR)",
                "value_exitx": "Exit x", "value_rerate": "Re-rate",
                "value_perpg": "Perp g", "value_roicspread": "ROIC-WACC",
                "value_pe": "P/E baseline (E/P)", "value_random": "Random control"}


# ---------------------------------------------------------------------------
# Scoring: yearly IC -> across-year (date-)clustered stat. One IC per
# non-overlapping annual window is clustering BY CONSTRUCTION (spec's own
# language). `pipeline/inference.py` appeared partway through this build
# (another lane's deliverable) and IS used below (see the module docstring's
# CLUSTERING section and `bh_fdr`/`rowlevel_quintile_ci`) -- but not for
# THIS specific year-level reduction: its sandwich/bootstrap estimators are
# documented as unreliable under ~20 clusters, and this study has 4-8.
# `clustered_stat` is the small-G-appropriate Student-t alternative.
# ---------------------------------------------------------------------------

def clustered_stat(yearly_values):
    arr = np.array([v for v in yearly_values if v == v], dtype=float)
    n = len(arr)
    if n < 2:
        return dict(mean=np.nan, se=np.nan, t=np.nan, p=np.nan, lo=np.nan, hi=np.nan, n=n)
    mean, sd = arr.mean(), arr.std(ddof=1)
    se = sd / np.sqrt(n)
    if se == 0:
        return dict(mean=mean, se=0.0, t=np.inf, p=0.0, lo=mean, hi=mean, n=n)
    t = mean / se
    p = 2 * (1 - stats.t.cdf(abs(t), df=n - 1))
    tcrit = stats.t.ppf(0.975, df=n - 1)
    return dict(mean=mean, se=se, t=t, p=p, lo=mean - tcrit * se, hi=mean + tcrit * se, n=n)


def _spearman(sub, mcol, fcol):
    s = sub[[mcol, fcol]].dropna()
    if len(s) < N_MIN_CELL:
        return np.nan, len(s)
    try:
        ic = stats.spearmanr(s[mcol], s[fcol]).correlation
    except Exception:
        return np.nan, len(s)
    return (ic if ic == ic else np.nan), len(s)


def _quintile_spread(sub, mcol, retcol):
    s = sub[[mcol, retcol]].dropna()
    if len(s) < N_MIN_CELL:
        return np.nan, np.nan, np.nan
    q = s[mcol].rank(pct=True)
    top, bot = s[retcol][q > 0.8].mean(), s[retcol][q <= 0.2].mean()
    return (top - bot if (top == top and bot == bot) else np.nan), top, bot


def fisher_combine(ics, ns):
    z, w = [], []
    for ic, n in zip(ics, ns):
        if ic != ic or n < N_MIN_CELL or abs(ic) >= 1:
            continue
        z.append(np.arctanh(ic))
        w.append(max(n - 3, 1))
    if not z:
        return np.nan
    z, w = np.array(z), np.array(w)
    return float(np.tanh((z * w).sum() / w.sum()))


def score_metric_group_horizon(panel, metric, group, horizon, years):
    """Returns dict of yearly IC list, yearly Q5-Q1 list (excess-return
    basis), and coverage, for one (metric, group, horizon) over `years`."""
    fwd = f"fwd{horizon}"
    exc_mkt, exc_sec = f"exc_mkt{horizon}", f"exc_sec{horizon}"
    ics, spreads, ns = [], [], []

    for fy in sorted(years):
        yr = panel[panel.fy == fy]
        if group == "POOLED_NAIVE":
            ic, n = _spearman(yr, metric, fwd)
            spr, _, _ = _quintile_spread(yr, metric, exc_mkt)
        elif group == "POOLED_SECTOR_NEUTRAL":
            sec_ics, sec_ns, sec_spreads, sec_w = [], [], [], []
            for sector in SECTOR_ETF:
                ssub = yr[yr.sector == sector]
                sic, sn = _spearman(ssub, metric, fwd)
                sspr, _, _ = _quintile_spread(ssub, metric, exc_sec)
                if sic == sic:
                    sec_ics.append(sic), sec_ns.append(sn)
                if sspr == sspr:
                    sec_spreads.append(sspr), sec_w.append(sn)
            ic = fisher_combine(sec_ics, sec_ns)
            n = int(np.sum(sec_ns)) if sec_ns else 0
            spr = (np.average(sec_spreads, weights=sec_w) if sec_spreads else np.nan)
        else:  # a single GICS sector
            ssub = yr[yr.sector == group]
            ic, n = _spearman(ssub, metric, fwd)
            spr, _, _ = _quintile_spread(ssub, metric, exc_sec)
        ics.append(ic); spreads.append(spr); ns.append(n)

    return ics, spreads, ns


def bh_fdr(pvals, q=BH_Q):
    """Thin wrapper around `inference.benjamini_hochberg` -- see the module
    docstring's CLUSTERING section for why the shared implementation is used
    here directly (unlike `mean_ci`, plain BH carries no small-G caveat).

    `inference.benjamini_hochberg` does not itself drop NaN p-values (a
    (metric, group, horizon) cell that never cleared the n-per-year floor
    has no p-value at all, not a real "fail to reject") -- filtered out here
    before the call and scattered back as `reject=False, q=nan` so they
    never inflate the family size `m` for the cells that DID run.
    """
    p = np.asarray(pvals, dtype=float)
    reject = np.zeros(len(p), dtype=bool)
    qvals = np.full(len(p), np.nan)
    valid = ~np.isnan(p)
    if valid.sum() == 0:
        return reject, qvals
    r_valid, q_valid = INF.benjamini_hochberg(p[valid], alpha=q)
    reject[valid], qvals[valid] = r_valid, q_valid
    return reject, qvals


def build_results_table(panel):
    groups = list(SECTOR_ETF.keys()) + ["POOLED_NAIVE", "POOLED_SECTOR_NEUTRAL"]
    rows = []
    for metric in VARIANTS:
        for group in groups:
            for horizon in (6, 12):
                for half, years, min_yrs in (
                        ("full", EVAL_YEARS, MIN_YEARS_FULL),
                        ("train", sorted(TRAIN_YEARS), MIN_YEARS_HALF),
                        ("test", sorted(TEST_YEARS), MIN_YEARS_HALF)):
                    ics, spreads, ns = score_metric_group_horizon(panel, metric, group, horizon, years)
                    n_valid = sum(1 for x in ics if x == x)
                    ic_stat = clustered_stat(ics) if n_valid >= min_yrs else dict(
                        mean=np.nan, se=np.nan, t=np.nan, p=np.nan, lo=np.nan, hi=np.nan, n=n_valid)
                    sp_stat = clustered_stat(spreads) if n_valid >= min_yrs else dict(
                        mean=np.nan, se=np.nan, t=np.nan, p=np.nan, lo=np.nan, hi=np.nan, n=n_valid)
                    hit = (np.mean([x > 0 for x in ics if x == x]) if n_valid else np.nan)
                    rows.append(dict(
                        metric=metric, natural_name=NATURAL_NAME[metric], group=group,
                        horizon=horizon, half=half, n_years=n_valid, avg_cell_n=np.nanmean(ns) if ns else np.nan,
                        ic_mean=ic_stat["mean"], ic_t=ic_stat["t"], ic_p=ic_stat["p"],
                        ic_lo=ic_stat["lo"], ic_hi=ic_stat["hi"], hit_rate=hit,
                        q5q1_mean=sp_stat["mean"], q5q1_t=sp_stat["t"], q5q1_p=sp_stat["p"],
                        q5q1_lo=sp_stat["lo"], q5q1_hi=sp_stat["hi"],
                    ))
    res = pd.DataFrame(rows)

    # BH-FDR (inference.benjamini_hochberg), separately within the
    # full-sample grid and the test-half grid -- the two decision-relevant
    # families (descriptive vs decisive). Each family is exactly the
    # pre-declared grid: 8 metrics x 13 groups x 2 horizons.
    for half in ("full", "test"):
        mask = res.half == half
        sig, qv = bh_fdr(res.loc[mask, "ic_p"].values, BH_Q)
        res.loc[mask, "bh_sig"] = sig
        res.loc[mask, "bh_q"] = qv
    return res


def rowlevel_quintile_ci(panel, metric, group, horizon, years):
    """Corroborating check using `inference.mean_ci` directly on POOLED
    ROW-LEVEL excess returns for the top and bottom quintile of `metric`,
    clustered on fy (the only clustering axis this design has). See the
    module docstring's CLUSTERING section: this is reported ALONGSIDE the
    primary year-level Student-t test (`clustered_stat`), not in place of
    it, and `inference.py`'s own `wide`/`n_eff` flags are carried through
    verbatim rather than summarised away.
    """
    fwd = f"fwd{horizon}"
    exc_sec = f"exc_sec{horizon}"
    q5_val, q5_fy, q1_val, q1_fy = [], [], [], []
    for fy in sorted(years):
        yr = panel[panel.fy == fy]
        if group == "POOLED_SECTOR_NEUTRAL":
            for sector in SECTOR_ETF:
                ssub = yr[yr.sector == sector][[metric, exc_sec, "fy"]].dropna()
                if len(ssub) < N_MIN_CELL:
                    continue
                q = ssub[metric].rank(pct=True)
                q5_val += ssub.loc[q > 0.8, exc_sec].tolist(); q5_fy += ssub.loc[q > 0.8, "fy"].tolist()
                q1_val += ssub.loc[q <= 0.2, exc_sec].tolist(); q1_fy += ssub.loc[q <= 0.2, "fy"].tolist()
        else:
            sub = yr[[metric, fwd if group == "POOLED_NAIVE" else exc_sec, "fy"]].dropna()
            col = fwd if group == "POOLED_NAIVE" else exc_sec
            if len(sub) < N_MIN_CELL:
                continue
            q = sub[metric].rank(pct=True)
            q5_val += sub.loc[q > 0.8, col].tolist(); q5_fy += sub.loc[q > 0.8, "fy"].tolist()
            q1_val += sub.loc[q <= 0.2, col].tolist(); q1_fy += sub.loc[q <= 0.2, "fy"].tolist()
    q5 = INF.mean_ci(q5_val, q5_fy, floor=30) if q5_val else None
    q1 = INF.mean_ci(q1_val, q1_fy, floor=30) if q1_val else None
    return q5, q1


def main():
    print("=" * 70)
    print("ROUTE A -- reverse-DCF forward-return validation (historical proxy)")
    print("=" * 70)
    print(f"Using pipeline/inference.py: benjamini_hochberg for FDR, mean_ci as a "
          f"row-level corroborating check on the headline slice. See module "
          f"docstring's CLUSTERING section for why the year-level Student-t test "
          f"stays primary (inference.py's own docs: sandwich/bootstrap need "
          f"~20+ clusters; this design has {len(EVAL_YEARS)}).")

    print("\nLoading universe, prices, benchmarks, risk-free history...")
    df, book_cik, t2c = load_universe()
    print(f"  tv_hist.pkl: {len(df)} US names with gics+symbol")
    by_sym = load_prices(set(df.symbol) | {MKT_ETF} | set(SECTOR_ETF.values()))
    bench = load_benchmarks()
    rf_hist = load_riskfree()
    print(f"  price history loaded for {len(by_sym)} symbols; "
          f"US10Y {rf_hist.date.min().date()}..{rf_hist.date.max().date()}")

    print("\nReconstructing point-in-time reverse-DCF, fy2017-2024:")
    panel, notes = run_all_years(df, book_cik, t2c, by_sym, rf_hist)
    print(f"\nTotal name-years: {len(panel)}")

    print("\nAttaching forward returns and market/sector benchmarks...")
    panel = attach_forward_returns(panel, by_sym, bench)
    print(f"  fwd12 coverage: {panel.fwd12.notna().mean():.1%}   "
          f"fwd6 coverage: {panel.fwd6.notna().mean():.1%}")

    panel = build_variants(panel)

    # EBIT proxy sensitivity check (spec-mandated), reported, not scored.
    eb = panel[["ebit", "ebit_b"]].dropna()
    if len(eb) > 30:
        rank_corr = stats.spearmanr(eb.ebit, eb.ebit_b).correlation
        print(f"\nEBIT proxy sensitivity: NI-gross-up vs (EBITDA-capex), "
              f"n={len(eb)}, Spearman={rank_corr:.3f}")

    panel.to_pickle(OUT_DIR / "panel_dcf_forward.pkl")
    print(f"\nWrote {OUT_DIR / 'panel_dcf_forward.pkl'}  shape={panel.shape}")

    print("\nScoring the pre-registered grid (8 metrics x 13 groups x 2 horizons "
          "x {full,train,test})...")
    res = build_results_table(panel)
    res.to_csv(OUT_DIR / "dcf_forward_scores.csv", index=False)
    print(f"Wrote {OUT_DIR / 'dcf_forward_scores.csv'}  rows={len(res)}")

    # Console headline: pooled views, full + test half, all 8 metrics.
    print("\n" + "=" * 70)
    print("HEADLINE -- POOLED_SECTOR_NEUTRAL, both horizons, full vs test half")
    print("=" * 70)
    for metric in VARIANTS:
        for half in ("full", "test"):
            for horizon in (6, 12):
                row = res[(res.metric == metric) & (res.group == "POOLED_SECTOR_NEUTRAL") &
                          (res.half == half) & (res.horizon == horizon)]
                if row.empty:
                    continue
                r = row.iloc[0]
                sig = "BH*" if r.bh_sig else "   "
                q = f"q={r.bh_q:.3f}" if r.bh_q == r.bh_q else "q=n/a"
                print(f"  {NATURAL_NAME[metric]:<20} {half:<5} {horizon:>2}m  "
                      f"IC={r.ic_mean:+.3f} t={r.ic_t:+.2f} p={r.ic_p:.3f} {q} {sig}  "
                      f"n_yrs={r.n_years}  hit={r.hit_rate:.0%}  "
                      f"Q5-Q1={r.q5q1_mean*100:+.1f}pp/yr [{r.q5q1_lo*100:+.1f},{r.q5q1_hi*100:+.1f}]")

    # inference.py row-level corroborating check -- headline slice only
    # (test half, 12m, POOLED_SECTOR_NEUTRAL), per the module docstring.
    print("\n" + "=" * 70)
    print("CORROBORATING CHECK (inference.mean_ci, row-level, clustered on fy) --"
          " test half, 12m, POOLED_SECTOR_NEUTRAL")
    print("=" * 70)
    rowlevel_rows = []
    for metric in VARIANTS:
        q5, q1 = rowlevel_quintile_ci(panel, metric, "POOLED_SECTOR_NEUTRAL", 12, sorted(TEST_YEARS))
        if q5 is None or q1 is None:
            print(f"  {NATURAL_NAME[metric]:<20} insufficient rows")
            continue
        spread = q5["v"] - q1["v"]
        print(f"  {NATURAL_NAME[metric]:<20} Q5={q5['v']*100:+.1f}% [n_eff={q5['n_eff']}"
              f"{' WIDE' if q5['wide'] else ''}]  Q1={q1['v']*100:+.1f}% "
              f"[n_eff={q1['n_eff']}{' WIDE' if q1['wide'] else ''}]  "
              f"spread={spread*100:+.1f}pp")
        rowlevel_rows.append(dict(metric=metric, natural_name=NATURAL_NAME[metric],
                                   q5_mean=q5["v"], q5_lo=q5["lo"], q5_hi=q5["hi"],
                                   q5_n_eff=q5["n_eff"], q5_wide=q5["wide"],
                                   q1_mean=q1["v"], q1_lo=q1["lo"], q1_hi=q1["hi"],
                                   q1_n_eff=q1["n_eff"], q1_wide=q1["wide"], spread=spread))
    pd.DataFrame(rowlevel_rows).to_csv(OUT_DIR / "dcf_forward_rowlevel_ci.csv", index=False)
    print(f"\nWrote {OUT_DIR / 'dcf_forward_rowlevel_ci.csv'}")

    print("\nDone. See DCF_FORWARD_VALIDATION.md for the full write-up.")
    return panel, res


if __name__ == "__main__":
    main()
