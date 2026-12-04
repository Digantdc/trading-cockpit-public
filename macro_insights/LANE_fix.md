# LANE fix — verifier + regression issues on the Macro insight build · 2026-09-25 ~19:10 SGT · DONE
No rule, parameter or target changed, so measure_macro_baserates --force was not needed (basetable 10:09Z kept; C22 hash check OK).

## Fixed
- Gauges S2 materiality: 3 action sentences are now gated on the engine's own `material` flag: g_f_other 3+ implication,
  g_f_live 3p branch (latent) and verdict.equity_line 3p branch (latent, same defect, not in the report). Below the bar they now read
  "review trigger ..., not an automatic change; keep the ATR-based size", with the gap and the bar shown
  (today +8.8 pp vs a +9.6 pp bar). recs[] was already gated. New helper `_mbar` = 0.25 × sigma_target.
- Gauges S3: the verdict now ends "no flag count or flag we tested has predicted 3-month returns".
- Crypto S2: dropped "(by extension) India/Asia" from the equity line, the cr_f_no_timing implication and the no-timing rec.
  All three now say India/Asia were not separately tested. applies_to is unchanged.
- Crypto S3 tense: the beta × −10% figures now read "implies about … (illustrative, not a forecast)" in the equity line,
  cr_f_exposure and private rec #4.
- FX S3 translation: the parenthetical now reads "(the S$ leg alone: −x%; the two legs compound, they do not add)". The translation
  finding lead said the S$ return was the local return "plus" the currency move; it now gives (1 + local) × (1 + currency) − 1.
- FX S2 disclosure: build_macro_insights.py adds a `sample_note` to the feed (labels are in-sample; only ledger rows from 2026-09-25 on are out-of-sample).
  macro_insights.js shows it as a "Sample" row in every non-FACT evidence drawer. There is also a methodology note in DESIGN_fx.md §2.
  index.html now loads macro_insights.js?v=2.
- FX S3 feed size: slim level 4 also blanks `method` and `measured_at` (null; the keys stay for the schema) on NULL rows that are
  listed only under "Tested, no edge". Those rows never show a drawer. Feed: 153,585 B at level 6 (15 B headroom) → 152.8 KB at level 5.
  Headroom at level 8 is now about 6.7 KB.

## Skipped (with reason)
- FX S2 `_const_evidence` ci_nonoverlap: already implemented. The function is in pipeline/baserates/fx.py:247-303, not
  insights_lib.py. Its lines 272-285 set ci_nonoverlap from the non-overlapping series. The stored cone rows carry the exact values the
  verifier computed independently, and label() uses them: fx_cone_sgd and fx_cone_krw are PROVISIONAL with the reason "non-overlapping windows alone span 0".
- Crypto S3 evidence slimming (11 rows): would need about 8.9 KB against about 6.7 KB of headroom. The full rows remain in data/insights_basetable.json.
  The proper fix is a lazily loaded evidence sidecar, which needs a renderer change plus a sanitiser step in build_public.sh (shared script). Left to the owner.
- Commodities S3: UI wiring and QA1-5 were already done (macro_insights.js FACES includes commodities; qa C19-C23 ship; C22 and C23 are OK).
  D10 (find_front WARN → QA row) needs a qa_checks.py edit and is left to the QA owner.

## Files
pipeline/engine_gauges_insights.py, engine_crypto_insights.py, engine_fx_insights.py, build_macro_insights.py; web/macro_insights.js;
web/index.html (?v bump only); macro_insights/DESIGN_fx.md; tests/test_macro_insights_fix.py (new, 4 tests); rebuilt
data/insights/*.json, web/data/macro_insights.json, web/data/home.json, web_public/. Backups: *.bak_2026-09-25_mi. Snapshots: state/snapshots/*.pre-mi-1854.

## Verified
- pytest: test_macro_insights_fix, build_macro_insights, insights_lib, commodities/crypto_insights, qa_macro_checks → 92 passed.
- build_macro_insights --no-ledger (same-session rebuild, forward ledger not duplicated): 4 faces ok, 0 contract errors, 149.2 KB.
- build_home OK. build_public.sh rc 0: public macro_insights has 0 private objects, 0 applies_to, public:true and sample_note. No web_public file is over 25 MiB.
- qa_checks --no-fail: RED 15 / AMBER 30 / OK 24, the same as before this lane (the REDs are options/TWS). C19-C23 OK.
- node --check passes on every web/*.js.

## Open / residual
- Browser check at localhost:8799 is still not done (no browser used in this lane). Check the gauges and crypto cards and the new "Sample" drawer row before releasing .deploy-hold.
- The feed budget stays tight. Any new table or evidence needs the evidence sidecar or per-face table slimming.
