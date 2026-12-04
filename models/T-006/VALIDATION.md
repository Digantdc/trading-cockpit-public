# T-006 — Options tag audit harness · Correctness review

**Date** 2026-09-03 · **Reviewer** Internal model-risk review (desk lane O1)
**Status — n/a (tool): reviewed for correctness, not validated for predictive use.**
It is itself a validation instrument; what is reviewed is whether its estimator answers the question it claims.

## Scope and evidence

The outcome definition, the baseline, the bootstrap design and the published run
(`web/data/options_audit.json`, as_of 2026-07-31, 141,296 symbol-days / 604 names, baseline +1.33), read
against the code, `OPTIONS_ASSESSMENT.md` and the independent replication in
`valuation-models/OPTION_LENSES_VALIDATION.md`.

**The design is right for the question.** The outcome (`vol_pnl`, not stock direction), the benchmark (beat
always-selling, not merely be positive) and the clustering (21-day blocks over dates) are each the correct
choice, and the harness prints its own *WHAT CANNOT BE AUDITED* list into the output so the limits travel with
the numbers. The weaknesses below are about **sample**, not method.

## Findings

**Medium — no chronological split and no multiplicity correction**, in a house that applies both everywhere
else. The independent lens validation later split the same estimator and tiered this audit's own starred cell
(`IV %ile ≤ 10`, +2.76) as **"none"** because it sign-flips between halves (train −0.21 / test +3.18). The
audit's verdicts should be read as **full-sample only**.

**Medium — one vol regime.** The published window does not contain the March-2025 shock (−18.83 vol pts of
baseline in the wider panel) that dominates a short-vol rule's risk, so the CIs understate tail exposure.

**Low — the combined-leg verdict rests on the wrong comparison.** `sell_premium`'s CI [+0.26, +4.49] overlaps
the VRP-alone CI [+0.54, +2.07] so heavily that the two are not separated; the retirement decision was
correctly made on the RV leg's own null result rather than on that comparison, but the output does not say so.

**Low — the output is not fetched by `app.js`.** Its numbers reach the UI as hard-quoted tooltip text and via
`option_lenses.json`, so a stale audit cannot be detected from the tab.

**Low — the published run is a month behind its own input** (as_of 2026-07-31 while `iv_history.parquet` now
runs to 2026-09-01).

## Reliance

**May rely on** the estimator's design, the baseline construction and the CIs as full-sample statements about
the panel; and on the harness's own statement of what cannot be audited.
**May not rely on** any verdict as an out-of-sample result, on the CIs as covering tail regimes, or on the
grid as multiplicity-corrected.

## Next review trigger

The IV history covering a second vol regime; a chronological split or BH correction being added; any threshold
change made on its output; or 24 months.

## Addendum 2026-09-24 — audit refresh (monitoring evidence, not a re-tune)

`python3 pipeline/engine_options_audit.py` was re-run offline from `data/iv_history.parquet` and the OHLCV panel,
without the Gateway. The new run is **as_of 2026-08-24**: 161,932 symbol-days over 652 names, panel 2025-08-15 →
2026-08-24, baseline **+1.59**. as_of now trails the IV history (to 2026-09-23) by exactly the 21-session forward
window that the outcome needs, so the Low finding that *the published run is a month behind its own input* is
**resolved**.

Two earlier runs are compared, because the one the cards quote is not the file that was archived:
**R0** is the run the M-004, M-006 and T-006 cards cite (as_of 2026-07-31, 141,296 / 604, baseline +1.33).
**R1** is the last published file before this refresh (as_of 2026-08-14, 157,226 / 648, baseline +1.56).

| Rule (edge = conditional vol_pnl − baseline, vol pts) | Side | R0 07-31 | R1 08-14 | **08-24** | 95% CI 08-24 | Verdict 08-24 |
|---|---|---:|---:|---:|---|---|
| sell_premium, both legs (VRP>8 & RV%ile>60) | sell | +2.69 | +2.60 | **+2.59** | [+0.26, +4.72] | EDGE |
| VRP > 8 alone (the live M-004 sell leg) | sell | +1.27 | +1.25 | **+1.20** | [+0.59, +2.00] | EDGE |
| RV %ile > 60 alone (retired leg) | sell | +0.01 | +0.10 | **+0.12** | [−0.53, +0.80] | no measured edge |
| long_premium vol leg (VRP < 2) | buy | +0.72 | +0.60 | **+0.55** | [+0.28, +0.99] | EDGE |
| IV %ile ≤ 10 (cheap vol) | buy | +2.76 | +2.93 | **+2.67** | [+1.93, +4.55] | EDGE |
| IV %ile ≥ 90 (rich vol) | sell | — | +1.80 | **+1.73** | [+0.50, +2.96] | EDGE |
| IV rank ≥ 80 | sell | — | +1.01 | **+1.02** | [−2.03, +3.90] | no measured edge |
| RV %ile ≥ 80 (old proxy) | sell | — | +0.19 | **+0.20** | [−0.93, +1.46] | no measured edge |

(— = not quoted in the cards. For each rule, n grows by 1–8% from R1, for example VRP > 8: 42,979 → 43,733.)

**The M-004 thresholds hold.** Every tag leg keeps its sign and stays within ±1 vol pt of the figure the cards
quote:
- VRP > 8: +1.27 → +1.20.
- VRP < 2: +0.72 → +0.55.
- IV %ile ≤ 10: +2.76 → +2.67.
- Two-leg sell_premium: +2.69 → +2.59.
- The retired RV %ile > 60 leg is still null (+0.12, CI straddles zero), so the retirement stands.

Every verdict matches R1. **No threshold was re-tuned.** M-004 `cadence.last_retrain` stays 2026-08-14.

**How much this proves.** The panel is an expanding window from the first strict-252 IV percentile, so this is a
stability check and not an out-of-sample re-test. About 87% of these rows were in R0 and 97% in R1. The roughly
4,700 new symbol-days cover only 6 new dates, which is too few for a 21-day block bootstrap on their own. Both
Medium findings still stand: there is no chronological split or multiplicity correction, and the panel covers
one vol regime. One side effect: `option_lenses.json` (M-006) now reads this run, so its heat-cell evidence is
the 08-24 audit (`audit_as_of` 2026-08-24).

## Addendum 2026-10-26 — D-005 re-run (the "month behind" finding is a forward window, not staleness)

Owner decision D-005 asked for a re-run because `as_of` looked a month behind `iv_history.parquet`. Re-run as a
detached job (`data/manual_options_audit_2026-10-26.log`); it reads only `iv_history.parquet` and the OHLCV
panel and makes **no IBKR call**. Inputs run through **2026-10-23**; the run is **as_of 2026-09-24**, 175,722
symbol-days over 667 names, baseline **+1.65**, and it is **byte-identical** to the file the scheduled
`run_options.sh` step (after every chain refresh; also `run_options_fix.sh`) wrote on 2026-10-24. `as_of` is the
last date whose 21-session outcome is complete, so it always trails the input by that window. v1.1 now writes
`inputs_through`, `fwd_sessions` and `as_of_note` beside `as_of` so the lag reads as what it is
(`tests/test_options_audit_inputs_through.py`).

| rule | side | n | edge | 95% CI | verdict |
|---|---|---|---|---|---|
| sell_premium (VRP > 8 & RV %ile > 60) | sell | 8,290 | +2.45 | [+0.29, +4.64] | EDGE |
| VRP > 8 alone | sell | 46,924 | +1.28 | [+0.54, +1.98] | EDGE |
| RV %ile > 60 alone (retired leg) | sell | 84,414 | −0.00 | [−0.53, +0.78] | no measured edge |
| long_premium vol leg (VRP < 2) | buy | 79,572 | +0.55 | [+0.10, +0.92] | EDGE |
| IV %ile ≤ 10 (cheap vol) | buy | 11,024 | +1.91 | [+0.16, +4.03] | EDGE |
| IV %ile ≥ 90 (rich vol) | sell | 30,992 | +1.71 | [+0.35, +2.93] | EDGE |
| IV rank ≥ 80 | sell | 12,648 | +0.98 | [−1.70, +4.10] | no measured edge |
| RV %ile ≥ 80 (old proxy) | sell | 42,193 | +0.10 | [−0.88, +1.40] | no measured edge |

Every verdict matches the 09-24 addendum; no threshold re-tuned. One cell weakened: IV %ile ≤ 10 is still EDGE
but its lower bound fell from +1.93 (as_of 08-24) to **+0.16** — the cheap-vol leg M-005 leans on is now barely
clear of zero. Cards refreshed to this run: M-004, M-005, T-006 (M-006 already cited it). The M-005 engine's
thesis strings still quote the 2026-08-14 numbers (+2.57 / +1.18 / +0.71) — a code change, left open.
