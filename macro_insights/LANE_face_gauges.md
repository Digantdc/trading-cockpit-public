# LANE face:gauges: Risk-gauges insight engine (2026-09-25, resumed after the 17:22 SGT kill)
**Files (all new, no .bak):** `pipeline/baserates/gauges.py` (30 pre-registered rules + `risk_panel` + `measure`/`measure_part`), `pipeline/engine_gauges_insights.py`, `data/insights_basetable_gauges.json`, `data/insights/gauges.json`.
**Inherited, reviewed and kept:** all of baserates/gauges.py. Its 30 rule hashes were already in the ledger (first_seen 09-25), so I did not change them: editing a rule would make it post-hoc. The engine skeleton was also kept (flag ladder, vol matrix, chips, freshness, cross-face BH).
**Fixed/finished this session (engine only):**
1. The verdict word now follows the evidence. CALM needs the live 0-1 term to be VALIDATED. It is PROVISIONAL, because on non-overlapping months alone the 95% CI spans 0, so a 0-1 count reads **"NO EXTRA RISK[, BUT X]"**. STRESSED needs the live 3+ term VALIDATED. Tone is amber only when stressed or stale (before, it was amber whenever the live term was not VALIDATED).
2. Verdict text: S&P and Nifty dip odds vs a vol-matched day and vs all days; both split-halves stated plainly (Nifty calm 2nd half −0.06 pp, i.e. "weak"); the top-vol-third increment (39.4% vs 16.9%); a readable nearest trigger. The reasons behind a label are in plain English (REASON_PLAIN).
3. Findings: fixed the garbled halves wording and the Bank Nifty sign. Credit materiality is now computed (it was hard-coded). The INR gate uses the Nifty's own 21-session σ (5.9% since 2008 → 1.5 pt bar; SGD drag 0.94 pt → context). A rule labelled NULL can never become a card. Rec 2 now names the nearest OFF flag.
4. Status is `stale` when a verdict input or the basetable (>10 d, hash mismatch, missing) is stale. Rows no longer carry q_scope/ledger/face. Block: 46 KB compact.
**Today (US close 09-24):** 1/6 (breadth S5TH 45.1) → `NO EXTRA RISK, BUT NARROW`, neutral. Nearest trigger: MOVE 104.6 vs 109.2 (4.2% below, 0.3 of a typical month's change). US10Y +25 bp in 2 sessions (the rupee finding is live).
## Evidence (BH q across 108 tests in the fx+gauges+commodities+crypto parts; 95% block bootstrap, block = h; diffs in pp or %; * = post-hoc)
| rule | n | n_eff | ep | diff | 95% CI | halves | label |
|---|---|---|---|---|---|---|---|
| risk01_spx_dd21_vm | 3198 | 176 | 17 | −2.5 | [−4.0,−0.9] | −3.5/−1.4 | PROVISIONAL (non-overlap CI spans 0) |
| risk01_spx_dd21_raw | 3198 | 176 | 17 | −6.5 | [−9.5,−3.9] | −8.5/−4.6 | PROVISIONAL (same) |
| risk01_nifty_dd21_vm | 3157 | 174 | 16 | −2.4 | [−4.3,−0.5] | −4.5/−0.1 | PROVISIONAL (same) |
| risk01_nifty_dd21_raw | 3157 | 174 | 16 | −4.9 | [−7.7,−2.2] | −8.5/−1.2 | PROVISIONAL (same) |
| risk2_spx / nifty_dd21_raw | 394 | 74 | 50/48 | +0.8 / −2.1 | [−5.6,+7.9] / [−9.8,+6.8] | flip | DESCRIPTIVE |
| risk3p_spx_dd21_vm | 1086 | 80 | 28 | +8.8 | [+4.3,+13.7] | +9.5/+7.5 | VALIDATED |
| risk3p_spx_dd21_raw | 1086 | 80 | 28 | +19.0 | [+12.2,+26.3] | +21.2/+16.0 | VALIDATED |
| risk3p_nifty_dd21_vm | 1055 | 76 | 28 | +8.0 | [+2.5,+13.4] | +11.0/+2.7 (weak) | VALIDATED |
| risk3p_nifty_dd21_raw | 1055 | 76 | 28 | +15.3 | [+8.0,+22.2] | +21.1/+6.2 | VALIDATED |
| oas50_spx_dd21_vm | 619 | 57 | 36 | +9.2 | [+1.3,+16.9] | +7.7/+11.0 | VALIDATED (q .066; not material: bar 9.6) |
| oas50_spx_dd21_raw | 619 | 57 | 36 | +18.2 | [+9.4,+27.0] | +16.4/+20.8 | VALIDATED |
| us10y20_usdinr_21 | 59 | 28 | 26 | +1.2 | [+0.4,+2.0] | +1.7/−0.0 | PROVISIONAL (halves disagree) |
| us10y20_sgdinr_21* | 59 | 28 | 26 | +0.9 | [+0.3,+1.6] | +1.0/+0.7 | PROVISIONAL (post-hoc) |
| us10y20_banknifty_x21 | 53 | 27 | 24 | −2.7 | [−5.1,−0.3] | −3.8/−0.6 | PROVISIONAL |
| pcce75_spx_r21 | 3296 | 177 | 16 | +0.2 | [−0.0,+0.5] | +0.3/+0.3 | PROVISIONAL (90% only) |
**NULL, tested with no edge (n_eff/ep, diff, CI):** breadthonly_vm* 14/12 −5.7 [−16.5,+10.1]; risk2 vm spx 74/50 −4.2 [−11.1,+3.0], nifty 74/48 −2.6 [−9.4,+5.1]; r63 direction for risk01, risk3p, s5th50, oas50, pcce75 and vr1 (all CIs span 0); vr1_r21 +0.5 [−1.5,+2.5]; sector excess after a rate spike: XLF −1.1 [−3.5,+1.5], KRE −0.4, XLU +1.0, XLRE +1.1 (n_eff 11).
**Critic cross-check:** in the top vol third, S&P dip odds are 16.9% with 0-1 flags and 39.4% with 3+ (critic: 17.9/39.7). In the bottom third, 0-1 gives 10.4% vs 10.4% for all days, so the flags add nothing there.
## How to run / verify
`python3 pipeline/baserates/gauges.py [--ledger scratch.json]` (weekly, about 1 min) → part. `python3 pipeline/engine_gauges_insights.py` (nightly, 0.7 s) → `data/insights/gauges.json`.
Verified: `validate_face_block` returns [] on the live block. A re-measure reproduces the part exactly (fixed seed). Fault injection: with no part → status `stale`, label None, 0 findings; a build exception → status `failed` plus the error, exit 0.
## Open issues
- There is no unit-test file: tests/ is not in my file list. Suggested: `tests/test_gauges_insights.py` covering the label rules, NULL never becoming a card, and the failed path.
- The q values come from the parts on disk (108 tests). When `measure_macro_baserates.py` → `insights_basetable.json` exists, the engine prefers it automatically if its hashes match.
- OAS vm (q 0.066, CI low +1.3) is the most fragile VALIDATED row. Two rows sit below their own materiality bar: OAS vm 9.2 vs a 9.6 bar, and INR against the holding's σ. The recs treat both as triggers or context.
- Options-premium (E10) and Asia-breadth (F5) cards were not built. Both are DESCRIPTIVE in the design and P1.
