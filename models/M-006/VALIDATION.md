# M-006 — Option Lens Suite V/E/S/T/F/X · Validation report

**Date** 2026-09-03 · **Validator** Internal model-risk review (desk lane O1) — read of the pre-registered
validation, its machine-readable results and the engine code; the validation run itself was not recomputed.
**Rating — FIT FOR LIMITED USE: V and T as *rankers* · NOT VALIDATED for E, S, F and for threshold levels**
**Findings** High 1 · Medium 2 · Low 3

## 1. Scope

In scope: the six lenses in `pipeline/engine_option_lenses.py`, the HAR-RV forecaster and the AR(1) reversion
estimator, the liquidity gate, the hurdle→`h_pct`→Read construction, and the heat rule that decides which cells
may be shaded. Out of scope: the upstream feeds (T-005 chains, T-007 IV history, M-007 wings, M-009 pricer),
each carded separately.

## 2. Evidence reviewed

- `valuation-models/OPTION_LENSES_VALIDATION.md` and `option_lenses_validation.json` — a pre-registered grid
  over 297,173 symbol-days / 614 names / 2024-08-14 → 2026-08-03, chronologically split at 2025-08-23, with a
  21-day moving-block bootstrap clustered by date (2,000 reps) and Benjamini-Hochberg q0.10.
- `valuation-models/OPTION_MODELS_ASSESSMENT.md` (the survey that produced the design) and `OPTION_LENS_SPEC.md`.
- `web/data/options_audit.json` (T-006) for the house cells the suite carries as evidence.
- `web/data/option_lenses.json` — the live feed (614 rows, as_of 2026-08-31).
- Source read of the engine's constants, estimators, gate and `lens_meta()` heat rule.

## 3. Findings

### High

**H-1 — The deployed forecaster is not the one that was validated.** The pre-registered test deliberately
**froze** the HAR fit on 2021-08-14 → 2024-08-14 (`const +10.132 · RV_1d +0.033 · RV_5d +0.094 · RV_22d
+0.589`) so that every panel row was strictly out-of-sample. `har_forecast()` in production **re-fits the
pooled OLS on a rolling 3-year window on every run** (latest `const 7.4764 · rv1 0.1208 · rv5 0.1248 · rv22
0.5432`). The short-lag coefficients differ by a factor of ~3.7. The shipped forecaster has therefore never
been tested in the form it ships, and its coefficients drift daily with no drift monitoring.
*Change required:* freeze the deployed coefficients to the validated set — or re-validate the rolling refit —
and re-fit/re-validate annually (C1).

### Medium

**M-1 — Three of six lenses carry no evidence at all.** E (139 names), S (122) and F (122) are blocked by data
coverage, not by design: the per-contract book has persisted three sessions and no earnings season has been
banked. The engine handles this correctly — no heat, no verdict, nulls rather than zeros — but the suite's
six-lens symmetry implies six comparable readings when only two carry evidence.
*Change:* keep E, S and F unshaded and verdict-free until the data exists, then **re-register** a grid rather
than fishing on the current panel (C4).

**M-2 — Two displayed quantities are miscalibrated in known, quantified ways.**
(a) The frozen HAR runs **−1.34 vol pts** against the realised outcome on the panel (`rv20` −0.37), so
`hurdle > 8` is really ~6.7 points of true richness and is **not** comparable with the VRP's 8 — yet both are
shown as "8" on the same face (C3).
(b) The MZ regression puts the AR(1)'s slope at **0.69**: `reversion_hurdle` over-promises by ~31% and is
displayed unshrunk (C2).

### Low

**L-1 — Single-regime evidence.** 24 months; both halves share one macro backdrop; the only genuine vol
explosion (2025-03, baseline −18.83 vol pts) sits **entirely in the train half**. "Keeps edge on the test half"
here means "keeps edge in a year with no vol shock" (C5).
**L-2 — Thin sensitivity work.** No run exists for the thresholds (8 vol pts, ±5 `rev_pred`, the 10th/90th
percentiles), the φ clip, the pooling choice (one HAR for 614 names) or the 21-session horizon.
**L-3 — Survivorship.** The IV history holds only names in today's options universe. Short-vol edges are
exactly the kind a survivorship filter flatters, and every cell here is measured on it.

## 4. Section notes

**Conceptual soundness.** The central idea is right and is the best-argued piece of options work on the
dashboard: the shipped VRP measures implied against *past* realised vol, and the honest comparison is against a
*forecast* of the same 21 sessions the seller is short. The evidence supports it — naive `rv20`'s MZ slope of
0.759 with a +10.49 intercept makes the raw VRP a biased hurdle by construction, and HAR's 1.167 fixes the
calibration. Refusing to print a theoretical price against a market price, and making X explicitly a ruler, are
both correct.

**Data quality.** Coverage is the binding constraint and the engine says so: V 100%, T 99.5%, X 98.5%, but
E 22.6% and S/F 19.9%. Nulls are correctly "not measured on this name", never zeros. Percentile and AR(1)
cells only exist from ~2025-02 under `min_periods` 126, so their train half is about six months; the
strict-252 versions cannot be split at all — a property of the data, not a choice.

**Implementation.** Clean, self-contained and network-free; every constant is declared at the top of the file
and matches the validation's definitions. **Heat is data-driven rather than hard-coded** — `lens_meta()` reads
the tier map out of `option_lenses_validation.json`, so a cell cannot be shaded without a banked result. That
is the strongest governance control in the options stack. The refit (H-1) is the one real defect.

**Replication.** Not recomputed. Constants, lens definitions, gate values, coverage counts
(614/139/122/611/122/605), the five heat cells and the tier map were read against the live feed and the
validation JSON and agree. The validation's own house-reproduction table is the useful internal check: same
estimator against `web/data/options_audit.json` gives the same sign and overlapping CIs on all four shared
cells, with the difference explained by the house panel's strict-252 filter.

**Backtesting.** The grid was pre-registered before scoring, split chronologically, bootstrapped in 21-day
blocks clustered by date and BH-corrected — the most careful design in the options stack. It still tests
**stability inside a single regime**. The two cells that fail are precisely the two whose halves disagree,
which is the tier rule working as intended.

**Benchmarking.** Properly benchmarked on the forecast side: three forecasters raced on a held-out year with
MZ, QLIKE and Diebold-Mariano. The honest reading is that **EWMA(0.94) beats HAR on squared error**
(RMSE 16.34 vs 16.91, DM t 9.62 vs 2.42) and HAR wins only QLIKE and calibration — the right criterion for a
hurdle, but the spec's description of EWMA as a mere "fallback" understates it. On the trade side the benchmark
is always-sell (+0.38 on this panel), which every cell must beat rather than merely be positive.

**Sensitivity.** See L-2. The validation names the one incremental test that matters and **refuses to run it
post hoc**: whether `hurdle > 8 AND vrp ≤ 8` finds rich vol the raw VRP misses, or merely re-selects the same
rows. The rank ICs say the forecast adds information; the threshold cells do not separate.

**Monitoring.** Better than most: the feed already carries the per-run forecaster race and per-lens coverage.
Missing is drift monitoring on the re-fitted coefficients, a coverage alert on V and T, and a scheduled re-run
of the pre-registered grid.

**Governance.** Single owner, developer and validator, but the pre-registration and the machine-readable tier
map are real controls. The gap is that the pre-registration governs the **test** while the production code
re-fits the model under it.

## 5. Reliance

**May rely on**
- `vol_hurdle` and `reversion_hurdle` to **rank** premium richness across names — the panel's strongest result
  (the HAR hurdle wins the rank IC in both halves).
- The four cells tiered `edge` on the test half as sell/rich flags: `vrp > 8`, `hurdle > 8`, `iv_pctile ≥ 90`,
  `rev_pred ≥ +5`.
- The liquidity gate as a hard exclusion, and lens X as a ruler for carry and early-exercise cost.

**May not rely on**
- E, S or F hurdles as signals — unmeasured, 20-23% coverage.
- The HAR hurdle's 8-point line as comparable with the VRP's 8 (−1.34 vol-pt bias).
- `reversion_hurdle` shown in vol points without the 0.69 shrink.
- The two buy cells (`iv_pctile ≤ 10`, `rev_pred ≤ −5`) as measured — both sign-flip between halves.
- Any vol-point figure as attainable P&L: `iv30` is a model IV on the underlying, with no bid-ask, strike, roll
  or hedging error.

## 6. Conditions

| ID | Condition | Status |
|---|---|---|
| C1 | Freeze the deployed HAR coefficients to the validated set (or re-validate the rolling refit); re-fit and re-validate annually. | mitigated 2026-09-24: deploy rule + persisted coefficients (§8) |
| C2 | Apply the 0.69 MZ shrink to `reversion_hurdle` before showing it in vol points, or label it an upper bound. | open |
| C3 | State the frozen forecast's −1.34 vol-pt bias next to the hurdle threshold so `hurdle > 8` is not read as `VRP > 8`. | open |
| C4 | Keep E, S and F unshaded and verdict-free until the books and an earnings season accrue; re-register a grid then. | standing |
| C5 | Re-run the pre-registered grid after the next genuine vol shock. | open |

## 7. Next validation trigger

Whichever comes first: (a) the deployed coefficients are frozen or the refit is re-validated; (b) the chain
books reach 3+ months and E/S/F become testable; (c) a genuine vol shock enters the test window; (d) 12 months
from this date.

## 8. Addendum 2026-09-24 — H-1 mitigated: deploy rule + persisted coefficients

**What changed in `pipeline/engine_option_lenses.py`.** The validated vector is pinned as `FROZEN_HAR`
(`const +10.13232 · RV_1d +0.03276 · RV_5d +0.09428 · RV_22d +0.58941`, fitted 2021-08-14 → 2024-08-14, n 443,884,
version `M-006-HAR-v1-frozen-2024-08-14`). Each run now:

1. fits the rolling Yang-Zhang refit on the first two thirds of the 3-year window's panel dates, with the last
   21 sessions before the cut purged so no training target overlaps the test period;
2. scores four forecasts on the same rows in the last third: the refit, the frozen set on its own
   close-to-close regressors, EWMA(0.94) and naive RV20 (RMSE, MAE, bias, R², n; forecasts clipped as deployed);
3. **deploys the refit (re-fitted on the full window) only if its holdout RMSE ≤ the frozen set's**, otherwise
   the frozen coefficients; no holdout → frozen;
4. writes `coef_source`, the holdout table, the deployed vector and a version stamp (data date + sha256 of the
   vector) into `meta.har` of `web/data/option_lenses.json`, and appends one line to
   `models/M-006/coef_history.jsonl`. It also checks `FROZEN_HAR` against `panel.har_coef_frozen` in
   `option_lenses_validation.json` (`frozen_matches_validation`: true on this run).

**The coefficient gap in H-1 was mostly a definition gap, not drift.** The validation fitted the frozen set on
close-to-close uncentred RV (`sqrt(252·mean(r²))·100` over 1/5/22 sessions); the engine's refit uses Yang-Zhang
components, a less noisy daily estimator that earns a larger short-lag weight. Re-fitting the validation's own
definition on today's 3-year window (`refit_cc_coef`) gives `const 13.98 · 0.0352 · 0.1186 · 0.5421`: the short-lag
slope barely moved (0.033 → 0.035); what drifted is a +3.8 vol-pt level in the constant. Re-fitting 2021-08-14 →
2024-08-14 from today's OHLCV panel with that definition gives `9.424 · 0.0332 · 0.0926 · 0.6276` (n 478,202 on
664 names vs 614 at validation): the slopes reproduce and the rest is universe drift. The deploy rule therefore
compares **forecasts**, never coefficients.

**First run** (data to 2026-09-23, 355 names; train 2023-09-25 → 2025-08-04, test 2025-09-04 → 2026-08-24):

| Forecast (vol pts) | RMSE | MAE | Bias | R² | n |
|---|---:|---:|---:|---:|---:|
| Refit (Yang-Zhang, first 2/3) | **18.107** | **12.267** | −1.647 | **0.6404** | 85,186 |
| Frozen validated set | 19.655 | 12.977 | −4.780 | 0.5762 | 85,186 |
| EWMA(0.94) | 18.809 | 12.557 | −0.572 | 0.6119 | 85,186 |
| Naive RV20 | 20.533 | 13.841 | −0.956 | 0.5375 | 85,186 |

Decision: `coef_source = refit`, deployed `const 8.534738 · rv1 0.128361 · rv5 0.115092 · rv22 0.558412`,
version `refit-2026-09-23-af0deae7afe2`.

**What this closes and what it does not.** Closed: coefficients drifting unmonitored, and a deployed vector with
no out-of-sample check against the validated one. Every deployed vector is now versioned and logged with its
holdout evidence. **Still open, so H-1 is mitigated rather than closed:**
(i) the pre-registered rank-IC and threshold-cell evidence (IC 0.1259, the edge cells) was measured with the
frozen close-to-close hurdle, and the refit hurdle has not been scored on that grid. Re-running
`option_lenses_validate.py` with the refit hurdle closes H-1.
(ii) The RMSE rule is a point comparison on overlapping 21-session windows with no significance test, so a flip
on a small gap is noise. Watch the gap in `coef_history.jsonl`, and add an alert when `coef_source` flips.
(iii) The frozen set runs −4.78 vol pts against realised on this holdout, against −1.34 on the validation panel.
This is relevant to C3.
