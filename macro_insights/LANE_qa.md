# LANE qa: QA coverage for the Macro insight layer + corrected feeds (2026-09-25, about 18:50 SGT)

**Numbering:** the plan's C18-C22 ship as **C19-C23**. A peer (stale US price series, 18:22) shipped C18 first
(qa_stale_series.py, ohlcv staleness), and cockpit/health.py keys its RED alerts by ID. The mapping: plan C18 is C19 freshness,
C19 is C20 value sanity, C20 is C21 cross-face, C21 is C22 insight integrity, and C22 is C23 size. The peer's C17 and C18 are untouched.

## Files
- NEW pipeline/qa_macro_checks.py: C19-C23 plus self_test(). It is a read-only leaf module and imports no engine.
- pipeline/qa_checks.py: 15 anchored edits. Snapshot at state/snapshots/qa_checks.py.pre-mi-1838; md5 checked; atomic replace.
  Edits: the import, run_all after c18, the self-test hook, `--reseed-files/--reason` + reseed_files(), and the C3 `c3_hole` columns (tolerated under 50% null).
- data/qa_baseline.json: C3 re-seeded for fx/macro/commodities/crypto.json only. 4 revision records; every other entry is byte-identical.
- NEW data/qa_fixtures/macro_prefix_2026-09-25/ (the pre-fix feeds and stores) · NEW tests/test_qa_macro_checks.py (25 tests, offline).

## Checks (AMBER-only through MI_BURN_IN_UNTIL = 2026-10-09; a native RED reads RED from 10-10)
- C19: row age vs the registry `expected_lag_days` (business days; calendar days for utc) for the fx/macro/commodities/crypto feeds.
  Also: ATR/carry as_of (missing is RED, over 5 sessions AMBER, over 10 RED); fx_series weekday holes; macro_series holes vs a TV
  reference calendar; commodity_curves growth; insights freshness[] re-aged today; xasset age plus scattered holes.
- C20: v<=0; |d1D| over 8x the trailing-60 sd (today excluded); d1D across a missing session; the 2Y-5Y curve impossibility (co-flags the C17
  step); commodity price/contract/session vs its curve front plus the basis identity; adjusted level <=0 or shown as a price.
- C21: BTC/CL/GOLD d1D on the same session within 0.05pp (RED above 0.25). BTC is checked against TV's settled bar when Crypto's 1D is the in-progress
  UTC day. FX crosses Gauges vs FX. One row per instrument.
- C22: feed label equals the basetable label (same rule_hash); the full VALIDATED gate (n_eff, episodes, q, CI, halves, non-overlap, Wilson);
  basetable at most 10 days old; a verdict word needs a VALIDATED term; tested_null rows are NULL; no verdict term on a stale input.
- C23: macro_insights.json at most 150 KB; no published web/ file over 25 MiB (build_public excludes and compaction mirrored).

## Verified
- Before (12:38 report): RED 15 / AMBER 13 / OK 18. The pre-patch code on today's tape: 15 / 27 / 19. **After: 15 / 30 / 24 (69 rows). No new RED.**
  Status changes: 3 new AMBER rows (C19 xasset, C20 macro feeds, C20 macro_history) and OK summaries for C19-C23. C3 severities are unchanged.
- `qa_checks.py --self-test`: PASS 10/10. The pre-fix fixtures read natively RED on C19, C20 ×2, C21 and C22 (a tampered label), and burn-in emits no RED.
- pytest (qa_macro_checks, stale_series, session_coverage, unit_traps, cockpit_runner, insights_lib, build_macro_insights): 147 passed. A full run takes 12 s (was 7 s).

## Live AMBERs (true findings)
1. TVC:SG03MY has holes on 09-01, 09-02 and 09-08. It is thin at TradingView, and the fx hedge-cost FACT reads it.
2. crypto.json shows BTT price 0.0: fetch_crypto rounds to 6 decimals (the true price is about 3.7e-7).
3. TVC:TW02Y 4.66 minus TW05Y is 2.82pp off the curve norm (C17 REDs the same +284bp step).

## Open issues / requests
- fetch_crypto.py: round prices to significant digits, and add `chg_1d_settled` (C21 uses it automatically when present).
- Docs owner: record the plan C18-C22 to shipped C19-C23 mapping in GAP_ANALYSIS/STATE; add a data_manifest DESCRIBE entry for the fixture dir.
- Use `--reseed-files` only after a deliberate feed-shape change; the baseline otherwise stays frozen.
