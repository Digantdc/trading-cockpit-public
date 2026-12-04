# LANE face:commodities — insight engine (2026-09-25 ~18:10 SGT, resumed after the 17:22 kill)
Status: DONE. Block data/insights/commodities.json status ok, as_of 2026-09-24, validate_face_block = [], 0.7 s, 48 KB compact.

## Inherited vs this lane
- Inherited (killed attempt, reviewed and kept): pipeline/baserates/commodities.py: 27 rules, roll-free builder (new-contract base on roll day), weekly after-market betas with a 13-week block bootstrap, owner screen, basetable writer. It had never run (no cm_ ids in the ledger), so it was still pre-registration.
- Fixed before first registration: OVX→XLE/SPY/XLE-vm now align "next" (OVX closes 16:15 ET, after the equity close; this removes a look-ahead). Current picks only (window_closed false). Betas cut at the last complete Fri-Fri week.
- New: pipeline/engine_commodities_insights.py, data/insights_basetable_commodities.json (raw p_boot + face-level BH), tests/test_commodities_insights.py (6 tests).

## Output (09-24 settles)
- STATE LINE, label null, tone amber: "Oil (WTI, roll-free) +20.4% in a month (95th pct of 5y), Brent +20.6%; OVX 54.5 at its 85th pct of 3y; gold -8.4% (2nd pct), copper -0.4% (42nd pct). No validated equity signal from these moves themselves."
- Findings: OVX dip odds, raw vs vol-matched; transmission read-through; oil→rupee anti-myth; big-oil-month tilt; gold-miner leverage. The band-calibration finding ranks 6th and moves into the dip-odds table note.
- 4 context recs. The owner rec is private. Every forecast rule fails VALIDATED+material, so no rec changes an action.
- Tables: basket transmission (7 rows, public); owner transmission (private; 37 tickers pass, the top 15 are shown); OVX dip odds with a vol-matched column.
- 7 chips; tested_null 11; 14 freshness rows, all ok. The "size India for ~1.4× vol" wording is gone.

## Evidence (diff: pp for events and returns, beta for cm_tx; q = BH across the 4 parts, 108 tests)
| id | n | n_eff | ep | diff | 95% CI | halves | q | label |
|---|---|---|---|---|---|---|---|---|
| cm_tx_brn_xle / upstream / omc / paints | 873/556/556/556 | =n | =n | +.41/+.26/-.11/-.13 | [.34,.48]/[.20,.32]/[-.21,-.03]/[-.17,-.10] | same sign | ≤.016 | VALIDATED (context weights) |
| cm_tx_hg_metal / hg_fcx / gc_gdx | 790/532/873 | =n | =n | +.25/+1.06/+1.76 | [.18,.32]/[.82,1.32]/[1.61,1.92] | same sign | .002 | VALIDATED (context weights) |
| cm_tx_brn_usdinr | 873 | 873 | 873 | -0.01 | [-.03,+.01] | -.06/+.01 | .413 | NULL (anti-myth) |
| cm_oilm_nsenergy | 909 | 50 | 21 | +1.40 | [-0.02,+2.94] | +0.56/+1.78 | .137 | PROVISIONAL (90% only) |
| cm_oilm_xle / omc / usdinr, cm_oilq_usdinr | 922/623/955/940 | 50/31/50/35 | 22/10/23/20 | -0.58/+0.16/-0.36/-0.14 | all span 0 | mixed | ≥.41 | NULL |
| cm_cuau_xlb / us10y | 1316/1262 | 43/41 | 23/24 | +0.14/+0.65 | span 0 | mixed | ≥.86 | NULL |
| cm_ovx_xle | 863 | 63 | 18 | +10.12 | [+2.39,+17.93] | +19.2/+3.0 | .038 | PROVISIONAL (non-overlap CI spans 0) |
| cm_ovx_omc | 572 | 43 | 15 | +8.40 | [-0.45,+17.96] | +6.6/+9.7 | .156 | PROVISIONAL (90% only) |
| cm_ovx_nifty | 843 | 61 | 19 | +5.63 | [+0.04,+11.99] | +2.4/+8.3 | .118 | PROVISIONAL (q>.10) |
| cm_ovx_spy / nsenergy | 863/843 | 63/61 | 18/19 | +4.73/+2.56 | span 0 | +/± | ≥.23 | DESCRIPTIVE |
| cm_ovx_xle_vm / nifty_vm | 863/843 | 63/61 | 18/19 | +4.68/+4.36 | [-2.67,+11.85]/[-0.77,+10.18] | +/+ | .41/.23 | DESCRIPTIVE: OVX adds nothing beyond trailing vol |
| cm_ovx_band (inside 1σ, share minus 68.27%) | 4529 | 216 | 216 | +5.10 (73.4%) | [+1.57,+8.57] | +3.7/+6.5 | .027 | PROVISIONAL |
| cm_curve_xle / cot_gold_gdx / xs_carry / xs_mom | 1877/946/380/380 | 38/27/380/380 | 8/14/380/380 | +1.39/+0.83/+0.65/+0.36 | span 0 | mixed | ≥.44 | NULL |

## Deviations from the brief (labels are code-assigned, not edited)
- OVX→OMC and OVX→Nifty come out PROVISIONAL, not DESCRIPTIVE: at 90% they pass, and at 95% they fail or miss q. The copy calls them weaker. The vol-matched tests are DESCRIPTIVE, so the copy says an ATR stop already covers it.
- Cu/Au→XLB is NULL on daily data with a 63-day block, not PROVISIONAL. The band calibration is PROVISIONAL, not FACT.

## How to run
`python3 pipeline/baserates/commodities.py` (weekly, ~15 s; also runs via BR.run_all) → `python3 pipeline/engine_commodities_insights.py` (daily after fetch_commodities, <1 s) · `python3 -m pytest -q tests/test_commodities_insights.py` → 6 passed (plus test_insights_lib: 44 passed together).

## Open issues
- Feed budget: gauges 46 KB + commodities 48 KB. The assembler must trim evidence (e.g. drop ci90/method/rule text for the non-shown ids) to fit 150 KB.
- Implied-vs-actual gap reversion is unmeasured (DESIGN PL9). Baskets are current members (survivorship). Owner screen: US/IN/KR/HK/JP/TW/SG only (.TO/.V/.AS/.ST skipped).
