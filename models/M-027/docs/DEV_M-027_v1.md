# DEV — M-027 US 12-month sector-routed ranker, v1 (2026-10-19, lane E3)

Numbers below come from `artifacts/results.json` (run 1, re-run identical) and `artifacts/calibration.json`
(SPEC amendment A1). Tables with every cell: `artifacts/results_tables.md`. Reproduce: see §8.

## 1. Purpose, decision, scope (G0, frozen in SPEC.md v1.0 before any fit)
The 70% value sleeve needs a monthly review list: US names ranked **within their sector** for a 12-month hold.
ROADMAP_2026H2 §5 model 4 asks whether a sector-ROUTED value read (banks: P/TBV + normalised P/E; consumer
staples and utilities: a yield pair; everything else: the reverse-DCF hurdle) plus quality and low volatility
ranks 12-month excess return out of sample, and whether it beats three baselines: 12-1 momentum, the unrouted
trailing P/E, and M-001's own 12m rank. Tier 2 (Medium materiality, Medium complexity). Rank claim only.

## 2. Data (G1)
- **Base panel = deep-value-lab's US point-in-time panel**, not the DCF harness panel, and why: the harness panel is
  annual (8 evaluation dates, 4 in the test half — the reason it found 0 of 624 cells; one observation per year
  cannot carry a monthly design), survivor-only, and built from 2026-vintage TradingView arrays. deep-value-lab joins
  SEC XBRL facts **as first reported** on filed-date <= formation date, carries a split chain, and keeps delisted
  names to their terminal close. The harness is still used, read-only, for what only it has: the reverse-DCF
  hurdle (annual, 30 June, carried July..June).
- Universe (SPEC §3): 277,887 name-months, 2,504 symbols, 177 month-end formations 2012-01..2026-09 (12m labels
  matured to 2025-08); 1,015 names/date in 2012 rising to 1,991 in 2024. Routes: bank 126 / yield 110 / dcf 1,270
  names per date (medians). Sector source: tv_hist gics 2,406 symbols, SIC table 93 (delisted), valuation_models 5.
- **Survivorship**: 93 delisted symbols in the universe (1.2% of rows); the SEC delisting register lists 3,597
  delistings 2012-2025, of which 86 are present (most absent ones were too small for the $300M floor, but the
  base build's own estimate is ~1 in 5 historical delistings carried). Bias sized in §5.
- **Coverage holes (defect, stated)**: the base panel carries 69% of today's US-listed names >= $10B. Most of the gap is
  foreign private issuers (IFRS, out of scope by design), but some US filers are missing or partial through XBRL
  tag / ticker mapping in the base build: META, GOOGL and BRK-B absent; XOM on 2 of 177 dates; GE flagged
  mcap_suspect; DIS 89/177, UNH 131/177.
- Field coverage (panel_meta.json): normalised E/P 80-95% from 2016 (17-28% in 2012: fewer than 3 fiscal years
  filed); dividend yield 70% of yield-route rows (missing tag = missing, never zero); GP/assets ~47% of dcf rows;
  hurdle only from 2018-07 (dcf fallback to EBIT/EV: 75% of dcf rows before 2018-07, 16-25% in 2019-2025).
- Hand trace (G1): JPM 2023-06-30 — mcap $425.0B at 145.44; TBV/mcap 0.590 (TBV ~$86/share); 7-year median of
  first-reported net income FY2016-22 = $32.474B (24.4, 24.7, 29.1, 32.5, 36.4, 37.7, 48.3) -> normalised E/P
  0.0764; route bank; V_EQ 0.590. Matches the filings.
- No historical short interest is on disk (`archive/si_raw` gone; `data/short_interest.parquet` is one settlement):
  SI is NOT MEASURABLE and is in no variant.

## 3. Features (G2) — definition, sign, lag, leakage
Every input is a within-(date, sector, route) centred percentile, oriented higher = more attractive; baselines rank
within (date, sector). Availability: SEC facts at filed date (<= formation), stale after 455 days; prices at the
formation close; hurdle at its 30 June evaluation close. No feature uses data dated after the formation (tests
`test_fy_series_keeps_first_reported…`, `test_hurdle_carry_never_uses_a_future_t0`).

Univariate evidence (12m, IC within route cells, train 2012-19 -> test 2021-24; t = NW): the sign **flips** between
windows for most value inputs — yield-route dividend yield −0.099 (t −5.0) -> +0.085 (+2.5); EBITDA-5y/EV −0.003 ->
+0.188 (+5.0); bank hurdle −0.139 -> +0.142; dcf E/P −0.032 -> +0.073; dcf low-vol +0.044 -> +0.127. Bank P/TBV
(+0.063 -> +0.117) and normalised E/P (+0.026 -> +0.092) keep their sign. Accruals in dcf turn wrong-signed in test
(−0.038, t −3.7). This is the first warning that a 2021-24 pass would be a regime read.

Correlation / persistence: V_EQ's rank autocorrelation is 0.975 at 1 month, 0.72 at 12, 0.53 at 36; momentum's is
0.89 / 0.01 / 0.04. Persistence matters for inference (§6).

## 4. Training protocol (G3)
Rolling cutoff: test years 2021-2024 (+ 2025 forward read), each refit on formations >= 2012-01 whose label closed
before 1 January of the test year (12m: <= Y-2-12-31; 6m: <= Y-1-06-30) — purge = one horizon. V_EQ has no fitted
parameter. V_FIT = per-route OLS on centred VAL/QUAL/LVOL (no search). V_GBM = HistGradientBoosting, one fixed
configuration (SPEC §5), seed 27 — 1 trial. Folds checkpointed (artifacts/folds/); experiment log appended before
each run. Seeds: GBM 27, placebo 20261019, calibration 20261100..20261299.

## 5. Results (G4) — test 2021-24, pooled within-sector, 12m unless stated
| variant | IC | ICIR | NW t | top-bottom decile | prec@50 vs base |
|---|---|---|---|---|---|
| V_EQ (primary) | +0.119 | 1.11 | 2.94 | +2.3 pp (t 0.3) | 54.9% vs 49.5% |
| B_MOM 12-1 momentum | +0.029 | 0.35 | 0.98 | +5.3 pp (t 1.7) | 45.5% |
| B_EP trailing P/E | +0.076 | 0.95 | 2.51 | −1.6 pp | 51.9% |
| B_M001 (overlap rows) | −0.096 | −0.90 | −2.52 | +4.9 pp | 44.7% vs 49.9% |
| V_ROUTE value only | +0.071 | 0.86 | 2.14 | +0.6 pp | 48.2% |
| V_FIT / V_GBM | +0.070 / +0.037 | | 2.41 / 2.34 | −2.7 / −1.2 pp | |
| V_EQMOM (+momentum) | +0.114 | 1.50 | 4.63 | +4.9 pp | 58.1% |
| P_RAND placebo | +0.002 | | 0.29 | +1.0 pp | 49.5% |

- Paired (identical rows): V_EQ − B_MOM +0.090 (t 1.32, 2 of 4 years: 2021 +0.35, 2022 +0.09, 2023 −0.01,
  2024 −0.06) — **fails**; V_EQ − B_EP +0.043 (t 2.94, 4/4); V_EQ − B_M001 +0.213 (t 2.73, 4/4). Challenger rule:
  V_FIT − V_EQ −0.049 (t −2.79), V_GBM − V_EQ −0.082 — fitting on 2012-19 learned the growth regime's weights
  (negative yield-route VAL weight) and lost.
- By year, V_EQ IC 2021 +0.258, 2022 +0.122, 2023 +0.077, 2024 +0.018; decile spread +25.8, +9.0, −1.5, −24.0 pp.
  Train window 2012-19: IC +0.018 (t 0.6), decile spread −12.2 pp (t −2.6). 2025 forward read (8 formations,
  not measurable): IC −0.140, decile spread −60 pp; M-001 +0.137 there.
- By route: yield +0.163 (t 3.5), dcf +0.124 (2.5), bank +0.025 (1.2; low-vol hurts banks, −0.098).
- 6m: V_EQ +0.119 (t 4.92) and V_EQ − B_MOM +0.075 (t 2.46, BH q 0.033, 3/4 years) under the frozen inference.
- SPY read: the equal-weight top decile trailed SPY by 5.9 pp/yr (the universe trailed mega-cap SPY); top-50
  share beating SPY 36.2% vs a 35.8% base.
- Survivorship: dropping the 737 delisted test rows moves V_EQ IC 0.119 -> 0.111 and the decile spread +2.3 ->
  0.0 pp; B_MOM 0.029 -> 0.022.
- Costs: top-decile monthly turnover 11% (V_EQ) vs 30% (momentum); at 20 bp a round trip the drag is ~0.3 pp/yr
  — immaterial next to the regime swings above.
- Frozen §8 verdict: SIGNAL yes, BEATS {MOM no, EP yes, M001 yes} -> **NOT FIT**.

## 6. Inference and calibration (rank-valid only; amendment A1)
Run 1 failed its own calibration check: the persistent placebo cleared BH in 6 sector cells. A fixed per-symbol score
carries a constant IC component (its correlation with each name's multi-year drift) that no date-clustered s.e. sees.
With 200 persistent placebos, the sd of the NW t is 1.98 pooled at 12m (26% of placebos beyond ±1.96; 95% critical
|t| 3.91), 1.8-3.5 in sectors, 1.56 pooled at 6m. Calibrated: V_EQ 12m t 2.94 -> 1.49 (empirical p 0.13), no 12m
cell passes BH, no paired test passes; at 6m V_EQ (3.16, q 0.042) and V_EQMOM (3.65) survive, V_EQ − B_MOM does not
(1.49). The fixed placebo is the persistence worst case (1.0 at every lag vs V_EQ's 0.72 at 12m), so the true
inflation for V_EQ is somewhat below 2 — still enough to remove its 12m significance. Momentum (12m rank
autocorrelation ~0) is close to calibrated under the frozen inference.

## 7. Limitations and assumptions
Assumptions A1-A5 in MODEL_CARD.json. Limitations: momentum not beaten; regime-dependent; SI absent; base-panel
holes; live score uses the live hurdle (cash netted) on a fundamentals snapshot repriced to today (dcf fallback
share 44% live vs ~22% in test); today's sector for history.

## 8. Deployment and reproduction
`python3 pipeline/model_us_ranker.py panel` (6 s) -> `validate` (35 s, detached) -> `python3 models/M-027/code/
m027_calibrate.py` (2 min, detached) -> `card` -> `--score` (1-2 s; `--check` writes nothing). Output
`web/data/us_ranker.json` (2,227 rows, 0.49 MB) + `forward/issued.parquet`. Not scheduled, not in any tab.
Surfaces, if the owner wants it shown as a descriptor: Markets ▦ Fundamentals `rotFundCols()` web/app.js:11684
(beside `C('f_score')` :11738), ◆ Capital `rotValCols()` web/app.js:11432 (beside `C('hurdle')` :11474), Model
Hub Outputs `mrmOutputsHtml()` web/app.js:21258 via a models/M-027/export_outputs.py that
pipeline/export_model_outputs.py:41 would auto-run (deliberately not created).

## 9. Pre-mortem (what would make a future pass wrong)
| failure | plausibility x impact | control |
|---|---|---|
| A 2021-style value year repeats and the feed is read as a forecast | High x High | status NOT FIT in the feed header; must_not list |
| Persistent-score t-stats read at face value | High x High | calibration.json; placebo check in tests |
| Base panel goes stale (fundamentals frozen 2026-09-04) | High x Medium | fundamentals_age_days + monitoring breach at 75 days |
| Mega-cap holes (META, GOOGL, XOM) hide the names that matter | Medium x Medium | coverage line in the card; fix in deep-value-lab mapping |
| Live hurdle definition drifts from the harness proxy | Medium x Low | fallback share monitored; rank-only use |
