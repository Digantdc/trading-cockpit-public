# LANE assemble — Macro insight feed assembled + wired (2026-09-25 ~18:30 SGT)

Inherited: nothing. No file on my list had been started by the killed attempts (no .bak, no new files).
run_close_refresh.sh was already modified at 12:55 by a peer; I took that as the base (.bak = that state).

## What changed
- NEW pipeline/measure_macro_baserates.py: runs baserates/{gauges,fx,commodities,crypto}, refreshes each part file, then one BH q across all 108 rows and code labels -> data/insights_basetable.json.
  Weekly guard: re-measures only if > 6 days old, a face is missing, or a rule hash is new. `--force` / `--status`. Never raises.
  Ran with --force: 36.5 s. Labels: 30 VALIDATED, 18 PROVISIONAL, 12 DESCRIPTIVE, 48 NULL. These match the engines' own labels exactly.
- NEW pipeline/build_macro_insights.py: imports the 4 engines and calls main(); writes labels, q and reasons from the basetable (only when the rule hash matches).
  After that relabel it re-checks the verdict (no VALIDATED term = no verdict word, amber) and tested_null (NULL only).
  A failed or invalid face keeps its last good block as 'stale'. It also builds backdrop[] (Risk, Dollar, Oil/metals, Crypto, href #macro/<face>) and changed[] (verdict, labels, live findings, flag count, chips crossing p10/p90, status; a same-session rebuild merges).
  Other outputs: feed as_of = oldest face; method_note; <= 150 KB through slim levels 0-8; one data/insights_ledger.jsonl line per face per run. Never raises.
- pipeline/xasset_symbols.json: added SSE:000300, FX_IDC:USDHKD, FX_IDC:USDCNY, NASDAQ:BITF. Topup seeded all 4 from TV, 4 websocket pulls with no errors: 5085 / 12000 / 11580 / 1655 bars.
- run_close_refresh.sh: fetch_fx_swing yields+pairs run before engine_fx; seed_xasset --upsert --until-done, measure_macro_baserates and build_macro_insights run after engine_macro. All `|| echo WARN`.
- run_all.sh: the same steps using `step` (fetch lines inside the fetch block). Both files pass bash -n / zsh -n. Written as temp file + mv.
- build_public.sh step 2b-iii: public macro_insights.json drops private:true objects at any depth and every applies_to, and sets public:true. Tested on a copy: 0 private, 0 applies_to, and no owner-only ticker leaks. The script was NOT run.
- pipeline/run_status.py: "macro_insights" is added to REF_EXEMPT as a snapshot. It is dated 2026-09-24 and never raises `latest`.
- DATA_MANIFEST.md: regenerated with data_manifest.py (to scratch, diffed, then written), plus a hand-written "Macro insight layer" section. Re-append that section after the next regen.
- NEW tests/test_build_macro_insights.py: 10 tests (contract/backdrop, relabel drops verdict word, hash mismatch, failed -> stale last good, changed merge/revert, chip p90 crossing, budget slimming, ledger, public sanitiser, weekly guard).
- Backups: *.bak_2026-09-25_mi (xasset_symbols, 3 shell scripts, run_status, DATA_MANIFEST). Snapshots: state/snapshots/*.pre-mi-1814 and similar.

## Verified
- `python3 -m pytest -q tests/test_build_macro_insights.py tests/test_insights_lib.py tests/test_commodities_insights.py tests/test_crypto_insights.py`: 63 passed.
- web/data/macro_insights.json: validate_feed = [] at 149.2 KB (slim level 6). All 4 faces are status ok with as_of 2026-09-24.

## Open issues
- Budget is tight: the raw blocks total about 200 KB and there is about 4 KB of headroom even at level 8. If it goes over, the feed is still written, with a WARN contract line. Face owners should slim their tables (fx_translation 5.4 KB, the column tips 5.9 KB) or the renderer should load the evidence separately.
- The --until-done upsert in the close run takes about 8-9 min each night (297 symbols, 80 per child run, 60 s gaps).
- Not wired (these files are not mine): qa_checks C18/C21/macro AMBER checks, run_india_morning.sh fx_swing lines, the Monday 08:15 crypto re-run and the weekend crypto rung (launchd), market_calendar 2025-01-09, app.js SESSION_REF_EXEMPT += macro_insights, and data_manifest.py DESCRIBE entries.
