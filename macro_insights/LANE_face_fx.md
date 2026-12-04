# LANE face:fx — FX insight engine · 2026-09-25 ~18:10 SGT · DONE (block ok, contract-valid)
Inherited (killed 17:22 attempt): pipeline/baserates/fx.py, 25 pre-registered rules + measure(). Reviewed against
contract + critic: rules kept verbatim (no fx ids were in the ledger, so first registration = this run); fixed one bug
(cushion phase summary used `P.eq`, i.e. DataFrame.eq, so all 4 cushion rules errored). New: pipeline/engine_fx_insights.py.
Files: baserates/fx.py (fixed), engine_fx_insights.py (new), data/insights_basetable_fx.json (25 rows, raw p), data/insights/fx.json.
Run: `python3 pipeline/baserates/fx.py` (3.3 s) then `python3 pipeline/engine_fx_insights.py` (0.5 s; BH across all
basetable parts on disk: fx+gauges+commodities+crypto = 108 tests; prefers data/insights_basetable.json when current).
Verified: validate_face_block 0 errors; test_insights_lib 38 passed; Nifty −11.7%→−17.7% S$ YTD and USD/INR ±2σ 93.96–97.97
match DESIGN_fx; cushion phase ranges ≈ critic re-run (SGD +0.44..+1.47, INR +1.57..+2.80).
Block: verdict label "USD CUSHION HOLDS" (SGD cushion VALIDATED 2004+ AND 2016+; the dollar-regime part is a state line,
strong-dollar rule NULL); 5 findings (cushion, translation FACT, cone, rank-tilt NULL, KRW 99th pct PROVISIONAL);
4 recs (only rec 1 changes an action: VALIDATED + material; cone rec is worded as context: INR |diff| 6.3pp < 0.25σ);
tables translation(8 mkts × 1M/3M/YTD/12M local/S$/₹) · cushion (21-phase median, 2004+ vs 2016+, hit range) · hedge
cost (SG−US 3M = −2.46%/yr, IN−US = +1.22%/yr) · cone; 12 chips (KRW 3M +12.8% = 99.1 pct); 12 tested_null;
block.unreproduced flags the Trend-chip "t −6.9" claim. Size 58.4 KB.
| rule | n | n_eff | ep | diff % | 95% CI | halves | q | label |
|---|---|---|---|---|---|---|---|---|
| fx_cushion_sgd | 572 | 65 | 46 | +1.10 | [+0.71,+1.48] | +1.27/+0.92 | .002 | VALIDATED |
| fx_cushion_sgd_2016 | 270 | 28 | 20 | +0.87 | [+0.43,+1.29] | +1.02/+0.74 | .002 | VALIDATED |
| fx_cushion_inr | 572 | 65 | 46 | +1.71 | [+1.21,+2.25] | +2.36/+1.04 | .002 | VALIDATED |
| fx_cushion_inr_2016 | 270 | 28 | 20 | +0.92 | [+0.38,+1.54] | +1.31/+0.58 | .004 | VALIDATED |
| fx_cone_inr / cnh / jpy (hold−95.45%) | 5906/3799/5909 | 282/181/282 | = n_eff | −6.32/−6.98/−4.52 | all exclude 0 | agree | .002 | VALIDATED (context) |
| fx_cone_sgd / krw | 5909/5898 | 282/281 | = | −2.78/−2.40 | exclude 0 | KRW 2nd half weak −0.67 | .014/.027 | PROVISIONAL (non-overlap CI & Wilson span 95.45%) |
| fx_krw_strong_kospi (ctx) | 477 | 21 | 15 | +4.02 | [−0.02,+7.82] | +5.23/+2.22 | .130 | PROVISIONAL (90% only) |
| fx_asia_ccy_strong_own (ctx) | 1153 | 39 | 23 | +1.42 | [−1.45,+4.21] | +1.61/+0.55 | .498 | DESCRIPTIVE |
| fx_weak_dollar_asia (ctx) | 1131 | 37 | 20 | +1.09 | [−1.36,+3.51] | +0.13/+2.18 | .614 | DESCRIPTIVE |
| fx_inr_shock_nifty (ctx) | 831 | 87 | 61 | −0.58 | [−2.26,+1.11] | −1.05/+0.03 | .686 | DESCRIPTIVE |
| fx_strong_dollar_asia | 1139 | 37 | 19 | −1.71 | [−4.51,+0.98] | −2.32/−1.10 | .414 | NULL |
| fx_strength_rank_tilt (vs 0) | 5904 | 282 | 282 | −0.18 | [−0.47,+0.13] | −0.24/−0.11 | .434 | NULL |
| fx_yen_spike_nikkei | 284 | 58 | 49 | +0.87 | [−0.60,+2.41] | +0.68/+1.16 | .414 | NULL |
| fx_krw_weak_kospi / twd_weak_taiex / trend_fade_dxy | 685/695/1715 | 26/26/114 | 20/17/30 | +1.41/+0.97/+0.16 | span 0 | disagree | ≥.48 | NULL |
| fx_cot_{jpy,eur,aud}_{long,short} (6) | 412–640 | 14–20 | 7–15 | −0.86..+0.44 | all span 0 | mixed | ≥.68 | NULL |
| fx_fact_translation / fx_fact_hedge_cost | – | – | – | −6.80 / −2.46 | inputs | – | – | FACT |
Open issues
1. Block is 58 KB and gauges 57 KB vs the 150 KB feed cap: the assembler should slim evidence (drop method/ci90/hold/reasons
   for NULL rows) or the fx face should drop the 6 COT rows to a summary.
2. China = SSE:000001 (CSI 300 not in store); HKD/CNY legs read from data/fx_series.parquet (2019+); cone/chips use CNH.
3. Cushion 2016+ hit range is wide (SGD 38–92%, INR 46–92%, 13 months/phase). 4. Pre-registration is post-discovery
   (Phase-1 saw similar results): only the forward ledger is out of sample. 5. Verdict word = standing exposure fact.
6. No engine unit test (not in my file list); suggest tests/test_engine_fx_insights.py (contract + no-raise on missing store).
