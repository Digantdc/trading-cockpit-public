# tests/ — regression suite for the engine arithmetic that has bitten this platform

The first automated test suite this platform has had (W1-2, 2026-09-04). Every
test here encodes one **real, documented past defect**, found and fixed in this
directory's own audit files, so it can never silently come back. This is not
coverage for its own sake — there is no test here that isn't tied to a specific
incident below.

## Running

`pytest` is **not installed** in this environment (`python3 -m pytest --version`
=> `No module named pytest`), so the suite is written in plain `unittest`
(no `import pytest`, no fixtures, no `pytest.approx`) and runs as:

```
python3 -m unittest discover -s tests -p "test_*.py" -v
```

35 tests, ~1.8s wall including interpreter startup (the coverage-gate fixtures
build 45-session frames of 3,575 symbols) — well under the 30-second budget. Fully offline: no network, no IBKR Gateway, and no
parquet files are read (the two tests that would otherwise touch
`data/fx_series.parquet` monkeypatch `common._FX_LATEST` instead, and restore
it in `tearDown`). Nothing here depends on the nightly having run.

If `pytest` is later installed, `python3 -m pytest tests/ -v` runs the exact
same suite unmodified — `unittest.TestCase` classes are natively collected by
pytest, so no changes are needed either way.

## What each test locks down

| Test file | Test(s) | Incident | Source |
|---|---|---|---|
| `test_sum_sum_aggregation.py` | `test_margin_denominator_weighted_equals_pooled_truth`, `test_margin_cap_weighted_disagrees_loudly` | Country board recombined sector cells with a **cap-weighted mean** of op margin / ROIC / growth instead of summing numerator and denominator separately (Σnum/Σden). Measured upward-biased in 19/20 markets (US op margin 20.2% board vs 17.0% true); reordered 10–19% of market-pair rankings. Fixed 2026-09-04, W0-1. The bug lives only in `web/app.js` (`_wtAgg`/`countryAgg`, JS, not importable) — these tests encode the pure-Python equivalent of the correctness rule on a hand-built fixture (a 60%-margin $10 company beside an 8%-margin $1,000 giant) and assert the denominator-weighted form equals Σnum/Σden exactly while cap-weighting misses it by ~31 points. | `COUNTRY_METRICS_AUDIT.md` §4–5 |
| `test_sum_sum_aggregation.py` | `test_growth_weighted_by_prior_period_base_equals_pooled_growth`, `test_growth_cap_weighted_disagrees_loudly` | Same bug, growth-rate form: Rev G / EPS G must be weighted by **prior-period base**, not cap. Same fixture, extended with `revenue_prev`; asserts the telescoping identity Σ(prev·g)/Σprev = pooled growth exactly, and that cap-weighting misses it (17.1% vs a true 5.43%). | `COUNTRY_METRICS_AUDIT.md` §4–5 |
| `test_terminal_reinvestment.py` | `test_reinvestment_haircut_matches_the_audited_overstatement` | The DCF terminal used to assume **zero reinvestment** (terminal FCF = NOPAT grown at g, with no `g/ROIC` cost charged). Reproduces the audit's own worked figures to the decimal: overstatement is exactly 100.0% at ROIC=8% and exactly 50.0% at ROIC=12% (both at the file's g=4% terminal bar), against the real, currently-shipped `pipeline/fetch_valuation.terminal_value`. | `CAPITAL_METRICS_AUDIT.md` §2.1/§8 |
| `test_terminal_reinvestment.py` | `test_zero_reinvestment_terminal_is_never_smaller` | "A zero-reinvestment terminal is strictly larger" — swept across a ROIC x g grid straddling ROIC below/at/above WACC; the reinvestment-consistent terminal is strictly smaller than the naive form in every cell with g>0. | `CAPITAL_METRICS_AUDIT.md` §2.1 |
| `test_terminal_reinvestment.py` | `test_terminal_value_falls_as_growth_rises_when_roic_below_wacc` | "A growing terminal self-funds its growth": with ROIC held below WACC (8% vs 10%), terminal value now **falls** as the assumed growth rate rises — the opposite of the pre-fix formula, which rose monotonically in g regardless of whether the company earned its cost of capital on the incremental capital. | `CAPITAL_METRICS_AUDIT.md` §2.1 |
| `test_unit_traps.py` | `test_currency_suffix_mapping_covers_the_gbx_and_krw_jpy_listings` | The `.L`→GBP / `.KS`,`.KQ`→KRW / `.T`→JPY suffix table itself — the first place either trap below can reappear. | `pipeline/common.py:167-182`, `qa_checks.py` C6 |
| `test_unit_traps.py` | `test_gbx_pence_price_conversion_is_correct`, `test_usd_divisor_excludes_the_pence_factor_for_market_cap`, `test_using_the_wrong_divisor_on_a_price_reproduces_the_100x_bug` | **GBX pence trap**: LSE quotes price in pence but market cap in pounds. `price_divisor()` must apply a x100 correction that `usd_divisor()` (for cap) must NOT — getting this backwards was measured overstating London's dollar volume by exactly 100x ($654bn/day vs a true $9.0bn). Reproduces that exact 100x figure on a hand-built quote (5000p → correct $63.29 vs the wrong-function $6329.11). | `pipeline/common.py:176-182`, `qa_checks.py` C6 |
| `test_unit_traps.py` | `test_krw_market_cap_is_not_1000x_wrong` | **KRW/JPY scale**: before per-market FX conversion, the liquidity gate was ~1,480x too lenient for Korea. Asserts a hand-built KRW 1.35 trillion cap converts to exactly USD 1.00bn at a 1350 rate, and explicitly rules out landing 1000x high or low. | `pipeline/common.py:155-157`, `qa_checks.py` C6 |
| `test_unit_traps.py` | `test_symbol_with_no_suffix_is_treated_as_already_usd` | Control: a plain US ticker gets neither correction — confirms the fix is opt-in per suffix, not a blanket multiplier. | `pipeline/common.py:185-244` |
| `test_percentile_pooling.py` | `test_company_sits_at_a_different_percentile_at_home_than_globally`, `test_global_pool_paints_the_wrong_country_picture_in_both_directions` | Percentiles must pool **within sector x market**, never globally — a global pool would "paint every Japanese name green on value and every Indian name red." Built from the plan's own Health Care/P/B numbers (Japan 8 cheap names, India 8 expensive names, 20-name filler): the same India P/B=6.5 company reads 62.5th percentile at home vs 13.9th globally; the Japan cluster's priciest name (worst at home, 12.5th) reads 66.7th globally — both directions of the effect, reproduced against the real, currently-shipped `pipeline/fetch_fundamentals.pct_ranks`. | `GLOBAL_FUNDAMENTALS_PLAN.md` §4 |
| `test_scoreboard_scoring.py` | `test_entry_is_close_of_first_session_on_or_after_pick_date` | Entry must be the close of the first session **on or after** the pick date (never before — that would be lookahead). A Saturday pick date must snap forward to the following Monday's close, not back to the prior Friday's. | `pipeline/engine_ibd.py:9-17`, `engine_picks.py:823-825` |
| `test_scoreboard_scoring.py` | `test_horizons_are_5_10_15_20_sessions_with_identical_window_alpha` | W1–W4 are exactly 5/10/15/20 **trading** sessions after entry (`HORIZONS`), and each horizon's alpha subtracts the benchmark **over the identical window** — recomputed independently from the raw SPY series in the test, not trusted from any other field on the row. | `pipeline/engine_ibd.py:40`, `:388-434` |
| `test_scoreboard_scoring.py` | `test_unelapsed_horizon_is_none_not_zero` | An unelapsed horizon (W3/W4 on a 12-session-old fixture) is `None`, never `0.0` — checked at the per-call row level (`score_entry`). | `pipeline/engine_ibd.py:17`, `:407-420` |
| `test_scoreboard_scoring.py` | `test_scoreboard_excludes_unelapsed_calls_from_every_stat`, `test_a_zero_instead_of_blank_upstream_silently_shifts_the_track_record` | The blank-vs-zero contract at the layer it actually matters: the published aggregate (`scoreboard()`). Two data fixtures (honest: unelapsed call is `None`; regressed: same call misrepresented as `0.0`) through the same real function show n_calls, hit rate and median alpha all silently shift once an unfinished call starts counting as a realized flat call — the exact mechanism by which "a blank-versus-zero regression here would silently invent a track record." | `pipeline/engine_ibd.py:572-614` |
| `test_gitignore_trap.py` | `test_real_gitignore_has_no_trailing_comment_lines`, `test_known_sensitive_patterns_are_present_as_clean_standalone_lines` | gitignore has **no trailing-comment syntax** — `pipeline/env.sh   # carries SEC_CONTACT` is read as one literal (non-matching) pattern, and the real file (which carries the owner's email) leaks. Found and fixed while writing the first commit. Checks the repo's actual `.gitignore` has zero such lines, and that the sensitive patterns this incident put at risk are still present as clean, exact, standalone lines. | `WAVE_BUILD_STATE.md` W1-1 |
| `test_gitignore_trap.py` | `test_checker_is_not_vacuous_it_catches_the_actual_incident`, `test_clean_file_has_no_false_positives` | Self-check on the checker itself: it must flag the exact historical defect line and must not flag a well-formed file. | — |
| `test_session_coverage.py` | `test_incident_session_is_flagged_at_83_percent`, `test_absent_session_counts_as_zero_not_skipped`, `test_floor_is_strict_at_90_percent`, `test_first_lookback_sessions_only_feed_the_baseline`, `test_growing_universe_is_not_a_false_positive`, `test_non_us_rows_do_not_mask_a_thin_us_session`, `test_us_symbol_rule`, `test_us_sessions_skip_weekends_and_holidays`, `test_window_places_the_incident_past_the_baseline`, `test_thin_store_is_amber_clean_store_is_ok`, `test_missing_report_is_informational_not_red` | **Thin session 2026-07-16**: the nightly never wrote that US close, so the 614 US names (and all 15 benchmarks) whose history predates the 2026-08-02 expansion had no 07-16 bar — 2,973 of ~3,575 US symbols (83% of the trailing median), benchmarks 0 of 15 — unnoticed for seven weeks while every wide-pivot 200-day window went NaN across the hole (growth-model's Moonshot regime gate read breadth 0.44, not ~0.62). Reproduces the incident's own numbers through the real `coverage_check.session_counts` / `thin_sessions` on the real rule-based NYSE calendar: 83% is flagged; a wholly absent session counts as 0, not skipped; the 90% floor is strict (3,217 thin / 3,218 clean of 3,575); the first 20 sessions only feed the baseline; a growing universe is not a false positive; and pooling non-US rows would have hidden the hole at 94% — which is why the count is US-only. Also drives `qa_checks.c15_session_coverage` on a temp report (thin → AMBER, clean → OK, no report → informational). Backfilled 2026-09-06 via `tv_ws_history.pull_daily`. | `pipeline/coverage_check.py`, `run_close_refresh.sh`, `qa_checks.py` C15 |
| `test_session_calendar.py` | `AssessTest` (7), `C24Test` (4), `BuilderTest` (4) | **Whole-market holes and Sunday-dated bars, 2026-09-30**: 1,028 ASX rows dated Sunday (UTC dating) and Asia-wide holes (09-10/09-21/09-23, Japan/Korea 09-29) sat in `ohlcv.parquet` for weeks because coverage_check / C15 / C18 derive each region's sessions from the store, where a session missing for a whole market is not a session. C24 judges the store against a TradingView reference calendar (two liquid names per region, dated in the exchange's timezone). Locks down: a hole under 50% of names is RED only in a region's last 3 due sessions and only when every covering reference traded (else AMBER); a holiday is no hole; a session that closed after the last fetch is not due; new listings do not dilute older sessions; weekend rows are AMBER unless a reference traded that day; a missing/stale calendar or uncovered region is one AMBER row; the builder dates BHP's 23:00-UTC open as the Sydney date, drops a live bar, skips fresh IPOs, uses a spare name when a pull fails and keeps yesterday's refs when the feed is down. Mutation-checked (9/9 rule breaks caught). Replayed on the pre-fix store it reads Japan/Korea 09-29 RED and the 1,028 Sunday rows AMBER. | `pipeline/qa_session_calendar.py`, `pipeline/build_session_calendar.py`, `run_close_refresh.sh`, `qa_checks.py` C24 |
| `test_gateway_watch_farms.py` | `FarmNameTests` (2), `SummarizeFarmsTests` (4), `ClassifyTests` (6), `ProbePlumbingTests` (1), `PushTests` (3) | **Half-dead IB Gateway after a competing login, 2026-10-01**: the Gateway re-joined with hfarm OK, secdefsg OK, apachmds inactive and NO usfarm/usopt/ushmds line while reqSecDefOptParams timed out for 3h+; `gateway_watch.py` said SECDEF_DOWN with the remedy "wait for it to return", but only a full quit + relaunch fixed it. Pins the 21xx farm-name parser (colon and `upon demand.` tails, dotted names like `usfarm.nj`), the farm table + `us_farms_missing` flag (None when never connected), the remedy switch with verdict names / exit codes / the leading `GATEWAY <VERDICT>` token unchanged, the queue plumbing that carries the farm snapshot out of the probe thread, and the one-off push under its own dedupe key. Offline: socket and probe thread stubbed. | `state/LANE_options-refresh-2026-10-01.md`, `pipeline/gateway_watch.py` docstring step 2b |

## Method

- **Real functions over reimplementations, wherever importable.** `common.usd_divisor`/`price_divisor`,
  `fetch_valuation.terminal_value`, `fetch_fundamentals.pct_ranks`, and
  `engine_ibd.score_entry`/`scoreboard` are the actual, currently-shipped
  pipeline functions, imported with `sys.path.insert(0, ".../pipeline")` (the
  same flat-import convention every pipeline module already uses internally)
  and exercised directly.
- **The one exception is Sum/Sum aggregation** (`test_sum_sum_aggregation.py`):
  that bug lives only in `web/app.js` (`_wtAgg`/`countryAgg`), which is JS and
  cannot be imported into a Python test. That file instead encodes the pure-
  Python equivalent of the audit's own stated rule ("aggregate a fraction by
  summing the numerator and summing the denominator — never average the
  fraction") and checks it algebraically against a hand-built fixture.
- **Every fixture is hand-built and hand-verified**, with the arithmetic shown
  in each test's docstring — never a snapshot of live data (which changes
  nightly and would make the suite flaky and undocumented).
- **No network, no Gateway, no parquet.** `common._FX_LATEST` is seeded
  directly in `test_unit_traps.py` instead of reading `data/fx_series.parquet`;
  `score_entry`/`scoreboard` fixtures are tiny hand-built `DataFrame`/`dict`
  objects, never `data/ohlcv.parquet`.

## Verification performed before delivery

Every test above was confirmed to actually **bite**: the real defect was
temporarily reintroduced against the real pipeline function via monkeypatch
(never by editing pipeline source), the test was re-run and confirmed to
fail, the monkeypatch was reverted, and the test was re-run and confirmed to
pass again. See `state/LANE_W1_E.md` for the pass/fail matrix. No pipeline
source file was modified in the course of building or verifying this suite.
