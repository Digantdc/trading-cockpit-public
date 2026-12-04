# LANE verify:gauges — adversarial audit (2026-09-25)
**Scope:** independent recompute of faces.gauges (web/data/macro_insights.json) + data/insights/gauges.json
vs pipeline/baserates/gauges.py + engine_gauges_insights.py. Own pyarrow/pandas/numpy code reading
data/xasset_history.parquet directly; insights_lib used only for load() and the schema validator, not for
the stats themselves.

## Verdict: numbers PASS; one real S2 wording defect (materiality gate not applied in one finding)
**Reproduced exactly:** today's 6 flags (breadth ON, others OFF; thresholds 109.2013/19.49/7200.7173);
vol terciles (SPX 0.10663 mid, Nifty 0.08981 bottom); headline VALIDATED row g_risk3p_spx_dd21_vm — n=1086,
n_eff=80, ep=28, raw +19.00pp, vol-matched +8.80pp, halves +9.54/+7.54pp — exact match. OAS50 materiality
bar (9.61pp vs diff 9.18pp, material=False) and MOVE typical_moves 0.32 exact. TV scanner cross-check:
TVC:MOVE 09-24 settled close 104.5805 = store exactly. Look-ahead: OAS lagged 1bd; Nifty via next-session
map; US10Y->FX via next-session map — all correct per contract. Label/BH gates spot-checked on 6 rows,
all match code's own reasons[]. Schema: validate_face_block() = []. Freshness ages all pass. 14 tested_null
ids confirmed NULL. No post-hoc row mislabeled VALIDATED.

## Issues
1. **[S2] Materiality gate skipped in "What 3+ flags have meant" finding.**
   `pipeline/engine_gauges_insights.py:390-394` (g_f_other implication) unconditionally says "this is the
   state that would change behaviour ... stagger entries" whenever `other=="3p"`, never checking
   `e_oth.get('material')`. Underlying effect is below the engine's own bar for BOTH markets: SPX +8.80pp
   vs bar 9.61pp, Nifty +8.04pp vs bar 10.16pp (`data/insights/gauges.json` → `g_risk3p_spx_dd21_vm.material`
   / `g_risk3p_nifty_dd21_vm.material` = false). This finding IS shown today (live:false, still rendered),
   contradicting the STATISTICS CONTRACT materiality clause, and inconsistent with the correctly-hedged
   sibling findings `g_f_credit` (line 413-414) and `g_f_rates_inr` (line 449). Note the top-level `recs[]`
   IS gated correctly (line 478 checks `e_us.get("material")`), so today's rec #1 is fine — only the
   finding's own sentence overreaches. Same unconditional text sits in g_f_live's `bucket=="3p"` branch
   (~line 373-375), latent today (bucket is "01") but will fire identically once count hits 3.
   **Fix:** gate both implication strings on material, mirroring g_f_credit's above/below-bar phrasing.
2. **[S3] "no flag has predicted 3-month returns" overgeneralizes** — only bucket/composite r63 tests exist
   (risk01/risk3p/oas50/s5th50/pcce75/vr1); individual curve/move/trend/vix flags alone were never tested
   vs r63. All listed r63 tests are correctly NULL; wording should say "no flag we tested."

## Not checked (time-boxed)
Bootstrap CI internals (block_bootstrap_diff) not re-implemented — point estimates/n/n_eff/episodes/halves/
gates were exhaustively cross-checked instead. FX/Commodities/Crypto faces out of scope (separate lanes).
