# LANE verify:fx — adversarial verification · 2026-09-25 ~18:45 SGT · PASS (1 open issue, 1 wording nit)
Scope: recomputed evidence independently (pyarrow->pandas, own bootstrap; insights_lib used only for L.load-
equivalent reads, never baserates/engine) vs data/insights/fx.json, insights_basetable_fx.json,
insights_basetable.json, web/data/macro_insights.json.

MATCHED exactly (within bootstrap noise): fx_cushion_sgd/_2016, fx_cushion_inr/_2016 — n/n_eff/n_episodes/
diff/CI/split-half all reproduce (e.g. sgd: n_cond 572, n_eff 65, ep 46, diff +1.095% CI[0.73,1.47] vs
engine +1.10% [0.71,1.48]). BH q_bh: recomputed step-up BH over all 108 basetable rows (fx25+gauges30+
commod27+crypto26) — 0 mismatches, incl. all 7 VALIDATED fx rows q 0.0023-0.0042≤0.10. Hedge-cost FACT
(SG-US -2.46, IN-US +1.22), translation FACT (Nifty -11.7%->-17.7% S$, currency leg -6.8%, S$100k worked
example S$7,314/S$8,038, ratio 0.88/0.79), and fx_krw_3m chip (+12.85%, pctl99.1, reciprocal-return
convention correct — my first naive check used -Δ(USDKRW)=11.4% and was WRONG) all reproduce exactly.
Live check: fresh anonymous TV websocket pull (tv_ws_history.py, 3 symbols) vs store: USDINR 95.945 and
DXY 101.249 exact match; USDSGD 1.27845 vs stored 1.27897 (0.04%, immaterial, not quoted verbatim anywhere).
Look-ahead/lag: cushion correctly same-window ("not a forecast"); dollar_regime/single_shock/cot_extreme all
enter at the next target-session after the lagged driver print (FX-closes-after-Asia contract obeyed); COT
lag_bd=3 correct.

Issues
1. [S2] insights_lib._const_evidence (insights_lib.py:247-303; used by fx_cone_* and fx_strength_rank_tilt)
   never sets `ci_nonoverlap`, so label()'s own documented VALIDATED gate ("CI on the non-overlapping windows
   also excludes 0", insights_lib.py:446,478) is silently skipped for every _const_evidence rule. Checked
   independently for the 3 VALIDATED cone rows (INR/CNH/JPY): non-overlap-only CIs all exclude 0 too, so no
   label flips today, but it's dead code that could mislabel a future run. Fix: add ci_nonoverlap in
   _const_evidence from the already-computed `no` series vs `const`.
2. [S3] Finding fx_f_translation: "(currency effect -6.8%)" is the FX-leg-alone return (correct), not the
   additive residual (-17.7-(-11.7)=-6.0pp); a reader adding -11.7+-6.8=-18.5% gets 0.8pp off -17.7%. Both
   numbers are individually right; reword to "(the S$ leg alone: -6.8%; legs compound, not add)".
3. [S3] web/data/macro_insights.json = 152,756 compact bytes vs 153,600 (150KB) cap — passes validate_feed
   (0 errors) but only 0.55% headroom (fx block 51KB); FX lane note's own open issue 1, confirmed still open.
4. [S2, already disclosed] Rules were pre-registered after Phase-1 saw similar patterns (fx.py header, FX
   lane open issue 4) — only the forward ledger is truly out-of-sample. Standing, cross-face caveat, not
   FX-specific and not repeated in the reader-facing verdict/finding text.

No BH, materiality, label-contract or private:true violations found beyond #1. verdict.tone=neutral, label
chips never green/red, private=False correctly on all 4 FX tables (no owner-list data on this face).
