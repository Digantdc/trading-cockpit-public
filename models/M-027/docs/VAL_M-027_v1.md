# VAL — M-027 US 12-month sector-routed ranker, v1 (2026-10-19)

**Rating: NOT FIT** for the stated use (rank US names within sector for a 12-month hold). Reliance: rank_pct may be
read as a DESCRIPTION of the routed composite (cheapness by business model + quality + low volatility); it may NOT
be relied on to beat 12-1 momentum, trailing P/E or M-001 over 12 months, and no per-sector edge may be claimed.
Validator: self-validation in a separate pass after a frozen SPEC (independence by role and session), plus an
independent re-implementation by a separate agent (§4). As performed: 7 lanes below, on run 1 and amendment A1.

## 1. Conceptual soundness
- Target, horizon and claim match the decision (within-sector 12m rank for a review list; rank-only). Sound.
- Routing follows the platform's own valuation engine (bank P/TBV + P/E-n7 pair; DDM + cash-multiple pairs for
  staples/utilities; reverse DCF elsewhere). Non-bank financials and REITs ride the dcf route (literal brief); the
  engine's finer routes (insurer, REIT, BDC) were not tested — observation V-6.
- Equal weights as the primary is the right parsimony call; the result (fitted challengers lose) supports it.
- The baseline set is right, with one caveat: M-001 targets P(+150%), a right-tail event, so a negative rank IC
  against the median excess (−0.096) is not a refutation of M-001's own claim (V-5).

## 2. Data
- Point in time: SEC facts as first reported, filed-date joins, 455-day staleness; hurdle evaluated at its own
  30 June close; labels from the formation close. Leakage tests pass (fy-series first-reported, hurdle carry).
- Survivorship: 93 delisted symbols; ~4 in 5 historical delistings missing from the base build (V-3). Measured
  effect of the delisted names present: IC 0.111 -> 0.119, decile spread 0.0 -> +2.3 pp — the missing ones would
  plausibly move the bottom decile further (distressed, high-vol names), direction not signable for the IC.
- Coverage holes in US filers (META, GOOGL, BRK-B absent; XOM 2/177 dates; GE excluded; DIS, UNH partial) (V-3).
- Today's sector for history; TV-vintage fundamentals and today's beta inside the hurdle (harness disclosures).
- SI: not measurable (no FINRA history on disk) — the brief's SI component could not be tested (V-4).

## 3. Implementation
Code: models/M-027/code (panel, validate, calibrate, report, card, score), runner pipeline/model_us_ranker.py,
16 unit tests (synthetic, no network) green. Deterministic re-run equals run 1 on every decisive field (max abs
diff 0.0, 0 BH flips). Card passes model-risk-platform validate_card (0 errors, 0 warnings). --score 1-2 s.

## 4. Independent replication
Separate agent, own code written from SPEC.md only (never opened models/M-027/code/), numbers frozen in
`validation_replication/replication.json` (sha256 recorded) BEFORE it opened results_run1.json; pre-stated tolerance
IC +/-0.005, NW t +/-0.15. Universe rebuilt from the raw deep-value-lab dataset: 278,199 rows -> 277,887 after the
312 sector-less rows, identical (symbol, date) keys both ways; evaluation population 226,008 rows / 164 dates
(83,143 / 48 in test), equal to the developer's.

| number (test 2021-24, 12m) | replicated | developer | pass |
|---|---|---|---|
| B_MOM mean IC / NW t | +0.028706 / 0.9781 | +0.028706 / 0.978102 | yes |
| B_EP mean IC / NW t | +0.075885 / 2.5111 | +0.075885 / 2.511148 | yes |
| V_EQ mean IC / NW t | +0.118982 / 2.9388 | +0.118982 / 2.938795 | yes |
| V_EQ − B_MOM mean / NW t | +0.090276 / 1.3213 | +0.090276 / 1.321306 | yes |

Max difference 4.8e-07 (rounding); per-date ICs match on all 164 dates; train-window ICs, by-year means, ex-delisted
ICs and the 2-of-4-years count also match. Its NW matches statsmodels HAC; ranking only within (date, sector)
(not route) would move V_EQ to +0.1157 (t 2.86), so the match is not convention-insensitive. JPM 2023-06-30 traced
independently (tbm 0.5904 = (equity 303.1 − goodwill 52.1) / 2.922B shares / 145.44; V_EQ 0.5904).
Validator notes added as findings V-7..V-9: the train-window V_EQ is effectively a different score (hurdle absent
before 2018-07: 82% of train dcf rows lack it vs 29% in test); tbm keeps preferred equity and skips non-goodwill
intangibles when that tag is missing (base-build definition); the raw dataset holds 61,591 duplicate (symbol, date)
rows, all delisted symbols outside the universe (harmless here).

## 5. Performance (test 2021-24; full tables in artifacts/results_tables.md)
Frozen inference: V_EQ 12m pooled IC +0.119 (NW t 2.94, BH q 0.020) — SIGNAL yes; vs B_MOM +0.090 (t 1.32, 2/4
years) — NOT beaten; vs B_EP +0.043 (t 2.94, 4/4) and vs B_M001 +0.213 (t 2.73, 4/4) — beaten. Decile spread
+2.3 pp (s.e. 8.3), precision@50 54.9% vs 49.5% (lift s.e. 4.7 pp). Train-window and forward reads disagree in
sign with the test window (2012-19 decile spread −12.2 pp; 2025 IC −0.140). By-year IC decays 0.258 -> 0.018.
6m: V_EQ beats momentum under the frozen inference (q 0.033) but not after calibration.

## 6. Calibration and robustness
- Rank-valid only; no level claim is made, so no reliability curve applies (stated, not omitted).
- Inference calibration (A1): persistent placebos show the frozen NW t is ~2x too large for persistent scores
  (pooled 12m kappa 1.98). After calibration nothing at 12m is significant, including V_EQ's own IC (t 1.49).
- Robustness: by route (yield +0.163, dcf +0.124, bank +0.025); without delisted names (+0.111); 6m vs 12m;
  challengers (V_FIT −0.049, V_GBM −0.082 vs V_EQ); adding momentum (V_EQMOM +0.114, t 4.63 frozen / 2.34
  calibrated) does not beat momentum alone either (+0.085, t 1.64).

## 7. Governance
Inventory: MODEL_CARD.json auto-discovered by the Hub registry include[] (localhost; .deploy-hold on). Tier 2.
Monitoring designed (card.monitoring): fundamentals age, dcf fallback share, names scored, matured forward IC vs
momentum; first matured cohort 2027-10. No approval requested: NOT FIT -> shadow descriptive output only.

## Findings
| id | severity | finding | owner | due |
|---|---|---|---|---|
| V-1 | High | No baseline beaten at 12m after calibration; momentum not beaten even under the frozen inference. Use blocked as a ranker. | Digant | closed by NOT FIT |
| V-2 | High | Date-clustered NW inference is anti-conservative for persistent scores in 40-60-name sectors (placebo passes 6 frozen cells; one survives calibration). No per-sector claim; future platform studies of persistent signals need a placebo calibration. | Digant | 2026-12-31 |
| V-3 | Medium | Base panel: ~4 in 5 delistings and several large US filers missing or partial (XBRL tag / ticker mapping). Fix in deep-value-lab build, then re-run. | Digant | 2027-01-31 |
| V-4 | Medium | Short interest untestable (no FINRA history on disk); the brief's SI component is absent from every variant. A history pull needs owner approval. | Digant | owner decision |
| V-5 | Low | M-001 comparison uses a right-tail model on a median-excess target; its negative IC is expected, not a finding against M-001. | — | — |
| V-6 | Low | Non-bank financials and REITs scored on the dcf route; the valuation engine's finer routes untested. | Digant | v2 |
| V-7 | Medium | Train-window V_EQ is not the test-window score (no hurdle before 2018-07; 82% vs 29% of dcf rows without it), so "flat in 2012-19" reads the EBIT/EV fallback; the sign flips in hurdle-free inputs (yield-route dividend and EBITDA yields) still show the regime change. | Digant | v2 |
| V-8 | Low | tbm (base-build definition) keeps preferred equity and skips non-goodwill intangibles when the tag is missing. | Digant | v2 |
| V-9 | Low | Raw base dataset carries 61,591 duplicate (symbol, date) rows (delisted symbols outside the universe). | Digant | with V-3 |
