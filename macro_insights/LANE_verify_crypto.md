# LANE verify:crypto — adversarial check of the ₿ Crypto face (2026-09-25, read-only)

**Scope:** independent recompute (own code, not the engine/baserates modules) of evidence rows, look-ahead,
labels, materiality, live values, private flags in web/data/macro_insights.json faces.crypto,
data/insights_basetable_crypto.json, data/insights_basetable.json (108-row global basetable), pipeline/baserates/crypto.py (read only).

**Recomputed independently from data/xasset_history.parquet (own script, no engine imports):**
- cr_wknd_open_sign_pool4: my sign-match diff (armed − quiet) = +0.1526 vs stored +0.1543, both inside the
  stored 95% CI [0.0576, 0.2574]. n=62 distinct armed weekends matches; n_episodes=43 (consecutive-weekend
  merge) is a documented, conservative choice. MATCH.
- beta_btc (52-wk, vs IBIT): MSTR 1.309 vs 1.31, COIN 1.176 vs 1.18, GLXY 1.254 vs 1.25, MARA 1.038 vs 1.04. MATCH.
- BTC vs 200d: +19.07% / 64.5th pctl since 2014 vs claimed "+19.1% / 64th pctl". MATCH.
- DVOL: 36.04, 4.1st pctl since 2021-03 vs claimed "36 (4th pctl)". MATCH.
- TOTAL3 30d chg: +11.40% vs claimed +11.4%; my crude pctl 67.8 vs chip's 69.8 (different window method, not material).
- Dominance 59.41 / −0.83pt 1M vs claimed "59.4% / −0.8 pt". MATCH.
- Weekend-arming status: BTC Fri 09-18→Sun 09-20 = +0.358% vs claimed "+0.4%", correctly below the 5% ARM trigger. MATCH.
- BH q: recomputed BH-FDR from p_boot across all 108 basetable rows myself — 0 mismatches vs stored q_bh
  (incl. every cr_ row). n_tests_bh=108 confirms BH is applied across the WHOLE basetable (all 4 faces), per contract.
- Label-gate spot check: n_eff>=20 & n_episodes>=10 correctly enforced (e.g. IREN q=0.004 but n_eff=19 -> PROVISIONAL,
  not VALIDATED; RIOT q=0.095 sits on the BH gate, flagged as "may flip" in the lane note — correct self-awareness).
  Look-ahead: BTC UTC close -> "next US session" applied to every timing rule (crash25/dom/usdt/mvrv/below200);
  GLASSNODE/COINMETRICS publish_lag_sessions=2 applied. Betas are contemporaneous co-movement (not a forward
  timing test) and are labelled as such — no leakage found.
- "9 pre-registered tests" (cr_f_no_timing) = exactly crash25×2 + domup×2 + usdt5×1 + mvrv×2 + below200×2. MATCH.
- private:true correctly set on the owner exposure table + its rows + rec #4; false on the public table/recs 1-3.

**Issues found (none are wrong numbers):**
- S3: evidence-budget slimming (LANE_assemble, level 6/8) drops full CI/n/split-half records for several
  rules cited in findings/table cells (per-name wknd sign for RIOT/MARA/CLSK/COIN/IREN, gapsize RIOT/COIN/CLSK,
  below200_basket, etf_outflow_coin) — only 15/26 crypto evidence rows survive into the served feed's `evidence{}`.
  Numbers in the visible text match insights_basetable_crypto.json, but a reader can't audit those specific CIs
  from the public feed alone. Fix: ship the dropped fields in a lazy-loaded evidence-detail endpoint, or raise the budget.
- S2: verdict text "does not time QQQ, IWM or (by extension) India/Asia indices" extends an only-tested-on-US-index
  finding to unmeasured markets. Fix: drop "by extension" or add "not separately tested" inline.
- S3: findings/recs phrase the beta×(-10%) illustrative figure as "has typically meant -13%/-18.2%" (empirical
  tense) while the table tooltip calls the same number "Illustrative, not a forecast or a target." Fix: align
  tense, e.g. "implies about -13% (beta x -10%, not a forecast)".

**Verdict:** the crypto face's numbers, labels, gates, BH-q, and look-ahead handling all check out against an
independent recompute. No S1 (wrong number/label) found. 2 wording/hygiene issues (S2/S3) above.
