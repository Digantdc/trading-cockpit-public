# LANE face:crypto — ₿ Crypto → equities insight engine (2026-09-25, resumed after the 17:22 SGT kill)
**Inherited:** pipeline/baserates/crypto.py (rules + helpers + measure(), never run; ledger had no cr_ rows). Kept after review; fixed before first registration: month-end groupby crashed (grouper length); rank rule now uses the NEXT CALENDAR MONTH as its forward window (truly non-overlapping, was t+1..t+21) + Wilson share>0; scratch fallback for store-missing symbols (BITF). **New:** pipeline/engine_crypto_insights.py, data/insights_basetable_crypto.json, data/insights/crypto.json, tests/test_crypto_insights.py (9 pass), data/xasset_probe_import/crypto/extra_symbols.parquet (NASDAQ:BITF, 1 TV-socket pull). No shared file edited, no .bak needed.
**Run:** `python3 pipeline/baserates/crypto.py` (weekly, ~15 s, writes part + ledger) → `python3 pipeline/engine_crypto_insights.py` (1.4 s) → `python3 -m pytest -q tests/test_crypto_insights.py`.
**Output today:** neutral STATE LINE (label null): BTC $84,376 (+19.1% vs 200d, 64th pctl), dominance 59.4%, TOTAL3 +11.4%/30d, DVOL 36 (4th pctl), "no validated equity-timing signal: 9 tests". 5 findings (exposure rank, weekend sign, weekend gap size, no index timing, DVOL context), 4 recs (1 private), exposure table 18 names + private owner table (top 20 of 30 material: ASST 1.82, MSTR, BMNR, SBET, MARA…). Weekend monitor: not armed (09-18→09-20 BTC +0.4%); 1 armed weekend in the last 52. Block validates; 45 KB (public 40 KB).
**Beta alignment (deliberate):** table betas are weekly vs IBIT (BTC priced at the US close = synchronous). Joining BTC's UTC close to the NEXT US session attenuates co-movement: MSTR 1.31→1.01, COIN 1.18→0.95, MARA 1.04→0.74, BTDR 0.93→0.28 and flips HOOD/MARA/IREN/BTDR regimes; mode='same' matches IBIT within 0.03. Next-session joins are used for every TIMING rule. Regime band 0.10 (weekly corr s.e. ≈0.12 at 52 obs), not the design's 0.05.
**Evidence (q = BH across all 4 faces' parts, 108 tests; diff units: return / rate / rho):**
| id | n | n_eff | ep | diff | 95% CI | halves | q | label |
|---|---|---|---|---|---|---|---|---|
| cr_beta_rank_xs (Spearman, next month) | 55 | 55 | 55 | +0.417 | [+0.349, +0.481] | +0.452 / +0.383 | 0.002 | VALIDATED |
| cr_wknd_open_sign_pool4 | 62 | 62 | 43 | +0.154 | [+0.058, +0.257] | +0.207 / +0.250 | 0.014 | VALIDATED |
| cr_wknd_open_sign_mara | 62 | 62 | 43 | +0.168 | [+0.056, +0.282] | +0.230 / +0.221 | 0.019 | VALIDATED |
| cr_wknd_open_sign_riot | 62 | 62 | 43 | +0.126 | [+0.010, +0.246] | +0.184 / +0.207 | 0.095 | VALIDATED (q marginal) |
| cr_wknd_open_sign_clsk | 28 | 28 | 21 | +0.221 | [+0.089, +0.335] | +0.276 / +0.239 | 0.008 | VALIDATED |
| cr_wknd_open_sign_mstr (control) | 31 | 31 | 23 | +0.169 | [+0.021, +0.291] | +0.159 / +0.267 | 0.065 | VALIDATED |
| cr_wknd_open_sign_coin | 26 | 26 | 20 | +0.145 | [-0.017, +0.275] | +0.084 / +0.291 | 0.187 | PROVISIONAL (90% only) |
| cr_wknd_open_sign_iren (control) | 19 | 19 | 15 | +0.289 | [+0.148, +0.386] | +0.285 / +0.317 | 0.004 | PROVISIONAL (n_eff 19) |
| cr_wknd_open_sign_hood (control) | 21 | 21 | 17 | +0.077 | [-0.136, +0.263] | -0.081 / +0.346 | 0.686 | NULL |
| cr_wknd_open_sign_qqq (control) | 83 | 83 | 60 | -0.020 | [-0.130, +0.095] | +0.047 / -0.075 | 0.854 | NULL |
| cr_wknd_gapsize_mara / riot | 62 | 62 | 43 | +0.041 / +0.035 | [+0.023, +0.061] / [+0.023, +0.049] | +0.032/+0.060 ; +0.031/+0.046 | 0.002 | VALIDATED |
| cr_wknd_gapsize_coin / clsk | 26 / 28 | 26 / 28 | 20 / 21 | +0.033 / +0.032 | [+0.015, +0.055] / [+0.014, +0.051] | +0.022/+0.060 ; +0.021/+0.063 | 0.002 | VALIDATED |
| cr_crash25_qqq / iwm | 155 | 20 | 18 | +0.018 / +0.011 | [-0.011, +0.048] / [-0.017, +0.041] | +0.020/+0.016 ; +0.018/+0.003 | 0.44 / 0.63 | NULL |
| cr_domup_totdn_qqq / iwm | 259 | 29 | 22 | -0.009 / -0.011 | [-0.026, +0.013] / [-0.028, +0.008] | -0.003/-0.020 ; -0.001/-0.027 | 0.57 / 0.44 | NULL |
| cr_usdt5_qqq | 1017 | 60 | 19 | +0.004 | [-0.004, +0.012] | +0.005 / -0.001 | 0.549 | NULL |
| cr_mvrv_lt1_qqq / gt3_qqq | 428 / 134 | 11 / 5 | 4 / 2 | -0.008 / +0.010 | [-0.039, +0.028] / [-0.017, +0.034] | -0.001/-0.021 ; +0.009/+0.011 | 0.79 / 0.61 | NULL |
| cr_below200_qqq / iwm | 1320 | 29 | 8 | -0.006 / -0.009 | [-0.024, +0.014] / [-0.032, +0.012] | +0.003/-0.015 ; -0.010/-0.008 | 0.71 / 0.58 | NULL |
| cr_below200_basket (context) | 612 | 14 | 5 | +0.016 | [-0.103, +0.150] | -0.033 / +0.094 | 0.860 | DESCRIPTIVE |
| cr_etf_outflow_coin (context) | 21 | 10 | 7 | -0.040 | [-0.110, +0.040] | -0.016 / -0.026 | 0.500 | DESCRIPTIVE |
| cr_dvol_low_coin_dd (context) | 661 | 43 | 9 | -0.014 | [-0.036, +0.004] | -0.022 / -0.001 | 0.316 | DESCRIPTIVE |
**Vs Phase 1:** the gap target is now the Monday OPEN (task), so the quiet-weekend base is already 62-70% same-side; COIN drops to PROVISIONAL (was 82% on the close), MSTR (a control) passes. Weekend episodes merge consecutive armed weekends (conservative). Beta as a precise level: median |next-month − trailing| = 0.35 (shown as the ± band; no separate test, the lib label is two-sided so a "wrong-way" test would mislabel). Pi-Cycle not ported; perp-premium tests excluded (units unverified).
**Open issues:** (1) all four face blocks are 45-75 KB each, so the assembled feed will exceed 150 KB unless the assembler slims evidence (e.g. drop method/ci90/reasons, or ship evidence separately). (2) RIOT q 0.095 sits on the gate: it may flip between weekly runs. (3) BITF needs a store/registry entry. (4) Monday gap arming needs the 08:15 SGT Monday rung to run the engine after the Sunday UTC bar (00:00 UTC) is final.
