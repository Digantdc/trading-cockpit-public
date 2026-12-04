# M-027 — US 12-month sector-routed ranker — SPEC v1.0 (G0, FROZEN 2026-10-19 before any fit)

Lane E3 (brief `state/briefs/E3_us_sector_routed_ranker.md`, ROADMAP_2026H2 §5 model 4). Nothing below may be
changed after the first outcome is computed; any change is a dated amendment at the bottom with its reason, and an
amendment made after outcomes are seen is reported as such and never silently adopted.

## 0. Decision, user, action
- Decision: which US names the owner reviews each month for the 70% value sleeve, ranked WITHIN their sector for a
  12-month hold. User = the owner, discretionary, no autopilot. Frequency = monthly (month-end).
- Action that changes: the within-sector top decile is the review list on the Markets faces; nothing is traded by it.
- Materiality Medium, complexity Medium -> Tier 2 (self-validation in 7 lanes, written challenge log, shadow first).

## 1. Unit, target, horizon (one sentence each)
- Unit = (US common stock, month-end formation date t).
- Target = the 252-session forward price return from the close on t, minus the median forward return of the same
  GICS sector's universe names on t ("excess vs sector median"); second read = minus SPY's return over the same window.
- Horizons = 12 months (252 sessions, PRIMARY, decides) and 6 months (126 sessions, secondary); both in the BH family.
- Claim type = RANK only (within-sector percentile). No level, probability or expected-return claim is made.

## 2. Data (all on disk, read-only; nothing fetched)
- Base panel: `deep-value-lab/data/dataset.parquet` — monthly formations, SEC XBRL facts AS FIRST REPORTED joined on
  filed-date <= t, split chain, delisted names carried to their terminal close (labels fwd_126/fwd_252).
  `deep-value-lab/data/pit_fund.parquet` — per-filing snapshots used for the multi-year normalised fields.
- Reverse-DCF hurdle: the DCF forward-validation harness panel `archive/valmodel-study/panel_dcf_forward.pkl`
  (`pipeline/study_dcf_forward.py`, imported nowhere, read as a file). Annual, evaluated 30 June fy+1; a formation t
  uses the latest t0 <= t with t - t0 < 366 days (Fama-French-style July..June hold). Survivors only; TV-vintage
  fundamentals (restatement exposure stated in the harness docstring).
- Sector: GICS-11 from `archive/valmodel-study/tv_hist.pkl` (else `web/data/valuation_models.json`) for survivors;
  delisted names via SIC (`growth-model/data/delist_register.csv`) -> GICS-11 table in code. Today's sector is used
  for history (mild look-ahead, stated). Bank = TV industry in {Regional Banks, Major Banks, Savings Banks} or SIC
  6021/6022/6029/6035/6036.
- SPY: `data/benchmarks.parquet` (from 2016-07; covers every test date). M-001: `growth-model/validation/wf_preds/
  deep_v4a_from2009_rf_a.parquet` (v4 champion = the US model inside v5; walk-forward OOT, monthly 2020-01..2025-08).
- Short interest: `data/short_interest.parquet` is current-only (one settlement); no FINRA history is on disk
  (`archive/si_raw` is gone). SI is therefore NOT MEASURABLE historically and is excluded from every scored variant.

## 3. Universe (point in time, per formation date)
deep-value-lab `elig` (mcap >= $10M, dv63 >= $20k, SEC equity present, >= 252 sessions, not mcap_suspect) AND price
>= $1 AND mcap >= $300M AND 63-session mean dollar volume >= $1M AND sector known. A formation date is used
only if >= 500 names pass; a (date, sector) cell enters within-sector statistics only with >= 20 names.

## 4. Routes and components (each a within-(date, sector) percentile rank, oriented higher = more attractive)
Route (frozen): bank -> VAL = mean(r(TBV/mcap), r(normalised E/P)); Consumer Staples and Utilities ("yield") ->
VAL = mean(r(dividend yield), r(Y2)) with Y2 = median-5y EBITDA / EV (utilities) or GP_ttm / EV (staples);
everything else, including non-bank financials and real estate ("dcf") -> VAL = r(-hurdle), falling back to
r(EBIT_ttm / EV) where the harness has no hurdle (flagged `val_fallback`).
- normalised E/P = median of the last <= 7 fiscal-year net incomes as first reported (>= 3 required) / mcap.
- median-5y EBITDA = median of the last <= 5 fiscal-year (EBIT + D&A) as first reported (>= 3 required).
- QUAL: bank = mean(r(ROA), r(-share change)); others = mean(r(ROA), r(GP/assets), r(-accruals), r(-share change)).
- LVOL = r(-252-session realised volatility). MOM = r(12-1 momentum). EP = r(trailing E/P, TTM else FY).
- A component is the mean of its available sub-ranks; it is missing only if all sub-ranks are missing.

## 5. Variants (frozen; 9) — every score is re-ranked within (date, sector) before scoring
B_MOM = MOM · B_EP = EP (unrouted trailing P/E) · B_M001 = M-001 OOT probability (overlap rows only) ·
V_ROUTE = VAL · **V_EQ = mean(VAL, QUAL, LVOL), >= 2 present — the PRIMARY candidate (no fitted parameter)** ·
V_FIT = per-route OLS of the within-sector target rank on centred VAL/QUAL/LVOL (weights refit each cutoff) ·
V_GBM = HistGradientBoostingRegressor on the sub-ranks of V_EQ's inputs + route, target = within-sector target
rank; fixed config, no search (max_iter 200, learning_rate 0.05, max_leaf_nodes 15, min_samples_leaf 500,
l2 1.0, seed 27) · V_EQMOM = mean(VAL, QUAL, LVOL, MOM) · P_RAND = one fixed random number per symbol (seed
20261019) — a persistent placebo that inherits the overlapping-window autocorrelation a real slow signal has.
Evaluation population per date = universe rows with V_EQ, MOM and EP all present (identical for every variant);
a variant score missing inside it is set to the neutral 0.5.

## 6. Split (chronological, rolling cutoff)
TEST = formations 2021-01..2024-12 (48 dates, all 12m labels matured). FORWARD READ = 2025-01..2025-08, descriptive,
outside BH. Rolling cutoff: for test year Y the fitted variants are trained on formations >= 2012-01 whose label
window closes before Y-01-01 (12m: t <= (Y-2)-12-31; 6m: t <= (Y-1)-06-30) — purge = one full horizon. First cutoff
= "train through 2020". TRAIN-window statistics (formations 2012-01..2019-12) are descriptive stability reads only.

## 7. Metrics and inference
Per date: pooled within-sector Spearman IC (score rank vs target rank, both within sector); per-sector IC;
top-minus-bottom within-sector decile spread of the target (equal weight); precision@50 (pooled top-50 by
within-sector rank: share beating their sector median, and share beating SPY) vs the date's base rate.
Across dates: mean, ICIR = mean/sd of the monthly IC, Newey-West s.e. (Bartlett, lag = horizon months - 1),
t = mean/s.e., p two-sided Student-t df = n_dates - 1. Also printed, never used to pass: the conservative p with
df = n_dates/h_months - 1, the naive s.e., and per-calendar-year means.
- IC family = 9 variants x 12 groups (11 sectors + POOLED) x 2 horizons = 216 tests, BH q = 0.10 (test window).
- Paired family = {V_ROUTE, V_EQ, V_FIT, V_GBM, V_EQMOM} minus {B_MOM, B_EP, B_M001} x 2 horizons, POOLED = 30 tests,
  per-date IC difference on identical rows (M-001 on its overlap rows), NW t, BH q = 0.10.

## 8. Decision rule (frozen)
1. Champion = V_EQ unless V_FIT or V_GBM beats it on the paired 12m POOLED test IC difference with NW t >= 2.
2. SIGNAL = champion's 12m POOLED test IC > 0 and BH-significant in the IC family.
3. BEATS = champion minus B_MOM, B_EP and B_M001 (overlap) each > 0, BH-significant in the paired family, and
   positive in >= 3 of the 4 test years.
4. SIGNAL and BEATS -> FIT WITH CONDITIONS (shadow first). SIGNAL only -> NOT FIT as a ranker (descriptive output,
   headline says which baseline it fails). No SIGNAL -> NOT FIT. Headline is written from this table, verbatim.
5. A sector earns "edge" only if its 12m test IC cell is BH-significant; a significant NEGATIVE cell is
   "investigate", never sign-flipped. Calibration check: P_RAND must pass in no cell, else inference is broken.

## 9. Survivorship and contamination (reported, not fixed)
Delisted names present in the panel are kept. Coverage vs the SEC delisting register is measured and printed; the
champion and B_MOM are re-scored without delisted names to size the bias. Today's sector, the harness' TV-vintage
hurdle, today's beta inside the hurdle, and SI absence are listed as exposures.

## 10. Output and surfacing
`pipeline/model_us_ranker.py --score` -> `web/data/us_ranker.json`: per current US name {symbol, sector, route,
rank_pct, score, components (top 5 by contribution), as_of} + a header carrying the verdict, headline and staleness;
< 60 s. Not wired into any tab (no app.js / index.html edits in this lane).

## Amendments
A1 (2026-10-19, AFTER the decisive run 1 — frozen md5 7e01238a; reporting only, never used to upgrade a claim).
Run 1 failed its own calibration check: the persistent placebo P_RAND cleared BH in 6 sector cells (5 at 12m, 1 at
6m) while staying silent POOLED. Cause: a fixed per-symbol score carries a constant-over-time IC component (its
correlation with each name's multi-year idiosyncratic drift) that no date-clustered / Newey-West s.e. can see; in
40-60-name sectors it dominates. Added, beside the frozen numbers: (a) a placebo-calibrated read — K = 300 independent
persistent placebos on the same populations; per (group, horizon) kappa = sd of their NW t; calibrated t = t / kappa,
p from the normal, BH q = 0.10 over the same families (paired family: kappa from placebo-minus-placebo pairs);
(b) forward-read t and p are written "not measurable" when n_dates < 2 x horizon months (8 dates < 24). The frozen
§8 verdict is computed from run 1 unchanged; A1 can only withdraw a frozen-rule pass, never add one.
