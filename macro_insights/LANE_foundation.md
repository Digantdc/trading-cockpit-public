# LANE foundation: shared store + statistics library (2026-09-25, resumed after the 13:15 SGT kill)

**Inherited from the killed attempt and kept after review:** data/xasset_history.parquet (293 symbols, probe import
+ topup + four upsert runs), pipeline/xasset_store.py, pipeline/seed_xasset_history.py, pipeline/xasset_symbols.json
and pipeline/insights_lib.py. The attempt covered every contract function. The review found no statistical errors.
These files are new, so there are no .bak copies. The store's .bak holds its post-import state.
**Finished in this lane:** pipeline/baserates/__init__.py, tests/test_insights_lib.py (38 tests),
macro_insights/FEED_SCHEMA.md and macro_insights/fixture_macro_insights.json.

## Fixes to inherited code
- Session date: since 2026-05-29, CME crypto futures (BTC1!, BTC2!, ETH1!) trade 24/7. TV prints one weekend
  bar that opens Friday 21:00 UTC, and ts+6h labelled it **Saturday**. Now `roll_weekend` moves Sat/Sun to Monday,
  both in `session_date_from_ts` and in the probe import. I re-dated the 45 stored rows (no collisions, same row count).
- Bar finality: an evening-open bar (for example that weekend bar) is final only after its session date's close.
  Before, it counted as final 23 h after the open.
- `--upsert` also counts a symbol as due when its newest bar is `final=False` and its session has closed since.
  This catches Asia and India closes after a 13:00 SGT run. NSE session_hours is now 6.5, not 7. Each @adj series now
  uses the same session_hours as its base series.
- Store rewrites are atomic: write to .tmp, then os.replace. They keep the 99% floor (a frame that fails the floor
  goes to common.guarded_to_parquet, which quarantines it and raises).
- `make_evidence` with vol-matched strata: `base` is now the MATCHED base (mean - diff). `base_raw` holds the all-days
  base. Before, the fields did not add up (base + diff != mean).
- Added: `split_half_note`, `evidence_chip_text`, `validate_face_block`, `validate_feed`.
- Topped up to full depth: USI:PCCI (now from 2007) and INDEX:S5TW (from 2006). **SP:SPX and DJ:DJI stop at 2016-07.**
  TV serves only 2572 bars anonymously. The registry notes this. Faces must use TVC:SPX (1990+) for base rates.

## Verification
- Session convention: fresh pulls agree exactly with the imported probe rows on the same dates. 288 symbols
  checked, max relative difference 0 (`probe_check` in data/xasset_seed_state.json).
- 0 duplicate (symbol, session_date) keys. Weekend rows only appear where expected: crypto, month-end report
  dates, and NSE's special sessions.
- 5 spot-checks, all exact on final bars: USDSGD 1.27897 and USDINR 95.945 (both vs fx_series), VIX 15.67,
  US10Y 5.208 and SPX 7704.13 (vs macro_history), all for 09-24. The only differences are on in-progress 09-25 bars.
- `--import-probes` rerun is idempotent (0 rows added).
- `python3 -m pytest -q tests/test_insights_lib.py`: 38 passed. The fixture passes `validate_feed`.
- Smoke test on the real store: VIX in its top 20% → SPX dip ≥5% within 21 days comes out PROVISIONAL raw
  (90% only) and NULL once vol-matched, as the critic predicted.

## Store currency (see the update line below)
- A detached `--upsert --until-done` fires at 10:32 UTC (India closes 10:00 UTC). Log: data/xasset_upsert_20260925.log.
- Crypto's 09-25 UTC bar cannot be final until 00:00 UTC on 09-26 (08:00 SGT). Until then, crypto's latest final bar is 09-24.

## How to run
`python3 pipeline/seed_xasset_history.py --status` (no network) | `--upsert --bars 20 [--until-done]` (nightly) |
`--topup [--symbols A,B]` | `--import-probes`.

## Open issues / requests
- wiring: add `seed_xasset_history.py --upsert --until-done` to the close run, AMBER on failure. It never raises.
- Face agents: put rules in pipeline/baserates/<face>.py (`RULES` + `measure(ctx)`), prefix evidence ids with the
  face, and call `baserates.run_all()` from measure_macro_baserates.py.
- Neither pipeline/measure_macro_baserates.py nor the assembler is built here.
