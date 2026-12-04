# LANE verify:commodities — adversarial audit (2026-09-25 ~19:05 SGT)
Verdict: PASS, no S1 found. Numbers, labels and live values check out on independent recompute.

## What I checked
- Read DESIGN/AUDIT/GAP_ANALYSIS(critic §A1-A8)/LANE_face/LANE_fix _commodities.md,
  data/insights/commodities.json (full), pipeline/baserates/commodities.py (rule text only, not imported).
- Independently recomputed 3 rows from data/xasset_history.parquet with fresh code (no insights_lib/
  baserates import): cm_tx_brn_xle beta 0.4080 (feed 0.40819, n 873/874, 1-day boundary, immaterial);
  cm_tx_gc_gdx beta 1.7552 (feed 1.756413); cm_ovx_xle hit_on 0.31402/n_on 863 exact match, base
  0.21295 vs feed 0.212852 (0.04pp rounding) — diff/CI/label unaffected. Script scratchpad/verify_cm3.py.
- Live values vs TradingView (anonymous websocket, 1 socket, concurrency=1, 3 symbols, 0.7s gaps):
  CL1! 09-24 close 94.61 = feed exact; OVX 09-24 close 54.45 = feed exact; GC1! 4298.0 matches the
  fix lane's post-fix value exact. No IBKR calls (TCP port check only, incidental).
- Every commodities evidence row's q_bh/label cross-checked against the global cross-face
  data/insights_basetable.json (108 tests, q_max 0.1): 0 mismatches, errors={}.
- Materiality gate hand-verified for the 5 VALIDATED transmission rows (formula |effect_1sd| >=
  0.25*sigma_target); cm_tx_brn_omc correctly VALIDATED-but-material=false (not used in a rec).
- Look-ahead: OVX->XLE align="next" (OVX settles after equity close) reproduced exactly with a
  1-day signal shift. Brent->USDINR is same-week co-movement (not forecast) — correctly NULL, no
  overreach. PROVISIONAL rows all carry a `reasons` string matching the definition; GAP_ANALYSIS
  critic item A2 explicitly names cm_ovx_xle for PROVISIONAL demotion — matches.
- Verdict label=null despite 5 VALIDATED transmission rows — correct per critic A7 (only Gauges
  gets a verdict word; commodities' forecast rules are PROVISIONAL/NULL). No size-multiplier
  language (grepped). Worked S$10,000 examples present, jargon defined inline.
- Private flags correct: owner transmission table + rec[0] (PBF/APA/...) private:true; public
  table/recs use only already-public tickers (XLE/GDX/NEM/BPCL/IOC/HINDPETRO/NIFTY/USDINR).
- 6/6 tests pass (test_commodities_insights.py).

## Issues (all S3, none block)
- UI not wired: web/commodity_insights.js doesn't exist yet; app.js still shows only the fixed
  futures board. Expected — UI1/UI2 are a separate not-yet-run lane per MACRO_INSIGHTS_STATE.md.
- QA1-5 (session_date/front-consistency/sanity/cross-face/basetable-integrity) from DESIGN
  §(g) not yet in pipeline/qa_checks.py (grepped, no commodities C19-22 hooks) — no automated
  guard yet vs future rule_hash drift or stale basetable.
- AUDIT D10 (front-mismatch WARN still a bare `print`, not escalated to QA) remains open.

No file edited (read-only audit). No app_js/wiring/registry requests.
