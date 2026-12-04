# DATA_MANIFEST — what lives under data/ and web/data/

Generated 2026-09-25 by `python3 pipeline/data_manifest.py` (read-only; rerun after a pipeline run).

Neither folder is in git: the market data comes from TradingView and IBKR, and the
data files below total 1.4 GB (logs and backups are counted at the bottom).
A replicator rebuilds it by running the pipeline (see README.md, "Replicate").

- **rows** — parquet: footer row count; JSON: length of the main collection
  (key in brackets), `N keys` for a symbol-keyed object, else `object`; CSV/TSV: data lines.
- **as_of** — the file's own as_of field; parquet: newest value of its date column;
  folders: newest date in a file name (or the newest modification date).
- **produced by** — scripts in `pipeline/` (or the named run script) that write the
  file, found by a static scan of the code; `—` means nothing in this repo writes it
  (a hand-made fixture or a legacy file).
- **what it is** — the file's own `method` text where it carries one.

| path | size | rows | as_of | produced by | what it is |
|---|---:|---:|---|---|---|
| data/_cache/ (41 files: 41 .parquet) | 190.8 MB | 1,726,014 (parquet) | mtime 2026-09-04 | model_crash.py | Model working cache (crash-odds fits) |
| data/alerts.jsonl | 42.9 KB | 84 |  | alerts.py |  |
| data/alerts_state.json | 2.3 KB | object (3 keys) |  | — |  |
| data/asia_indices.json | 227.4 KB | object (47 keys) |  | fetch_indices.py, fetch_intl_universe.py, fetch_us_universe.py |  |
| data/asia_scan.json | 3.1 MB | 12,801 keys |  | fetch_intl_universe.py |  |
| data/benchmarks.parquet | 1.6 MB | 38,058 | 2026-09-24 | fetch_data.py, fetch_today_tv.py | Daily bars for the benchmark indices and ETFs |
| data/chain_history/ (551 files: 551 .parquet) | 6.4 MB | 121,936 (parquet) | 2026-09-22 | archive_chains.py, engine_options_ibkr.py | Banked per-strike option chains, one parquet (or folder) per session |
| data/commodity_curves.parquet | 18.4 KB | 294 | 2026-09-24 | fetch_commodities.py |  |
| data/crash_odds.parquet | 151.7 KB | 8,279 | 2026-08-31 | model_crash.py |  |
| data/crypto_breadth.parquet | 18.7 KB | 1 | 2026-09-25 | fetch_crypto.py |  |
| data/fcf_persistence_2026-08-23.txt | 2.3 KB | — |  | — |  |
| data/fx_pairs_ohlc.parquet | 940.8 KB | 33,649 | 2026-09-24 | fetch_fx_swing.py | FX swing-block store: daily OHLC per currency pair |
| data/fx_series.parquet | 435.8 KB | 51,288 | 2026-09-24 | engine_fx.py | Daily FX history store behind the FX board |
| data/fx_yields.parquet | 55.2 KB | 11,356 | 2026-09-24 | fetch_fx_swing.py | FX swing-block store: short-rate / yield series per currency |
| data/gap_history/ (30 files: 30 .json) | 252.7 KB | — | 2026-09-24 | engine_gap.py | Daily snapshots of the pre-open gap board |
| data/gateway_status.json | 293 B | object (7 keys) | 2026-09-25 | gateway_watch.py |  |
| data/gdp.json | 8.1 KB | 22 (markets) | 2026-09-24 | gdp.py | Nominal GDP in current US dollars and the World Bank's three-way value-added split, most recent non-empty yea… |
| data/home_counts_history.json | 2.8 KB | object (6 keys) |  | build_home.py |  |
| data/ibd_emails.json | 181.3 KB | private |  | appended by hand from forwarded e-mails | Owner's own record — name and size only |
| data/ibd_ohlcv.parquet | 2.1 MB | 91,086 | 2026-09-15 | ibd_history.py |  |
| data/ibd_sectors.json | 5.6 KB | 179 keys |  | ibd_history.py |  |
| data/identity_lines.json | 2.0 MB | 15,920 (rows) | 2026-09-24 | fetch_fundamentals.py |  |
| data/india_options_chains/ (36 files: 36 .parquet) | 162.9 MB | 2,296,571 (parquet) | 2026-09-24 | engine_options_india.py | Per-symbol NSE option chains |
| data/india_options_meta.json | 240.6 KB | 1,114 (symbols) | 2026-09-18 | engine_options_india.py |  |
| data/insights/ (4 files: 4 .json) | 243.6 KB | — | mtime 2026-09-25 | engine_commodities_insights.py, engine_crypto_insights.py, engine_fx_insights.py, engine_gauges_insights.py |  |
| data/insights_basetable.json | 144.6 KB | object (9 keys) |  | measure_macro_baserates.py | Benjamini-Hochberg q across every test row of every face (FACT rows excluded); |
| data/insights_basetable_commodities.json | 68.8 KB | object (8 keys) |  | — |  |
| data/insights_basetable_crypto.json | 45.3 KB | object (6 keys) |  | — | Pre-BH labels (q_bh null) with raw p_boot; |
| data/insights_basetable_fx.json | 39.9 KB | object (6 keys) |  | — |  |
| data/insights_basetable_gauges.json | 41.2 KB | object (8 keys) |  | — | raw p_boot per row; q_bh/labels here are PRE-BH (the assembler applies BH across all faces) |
| data/insights_ledger.jsonl | 2.6 KB | 4 |  | — |  |
| data/insights_rule_ledger.json | 35.7 KB | 108 keys |  | — |  |
| data/iv_history.parquet | 1.7 MB | 343,077 | 2026-09-23 | fetch_iv_history.py | Daily implied-vol history per optionable US name (IBKR) |
| data/macro_history.parquet | 3.4 MB | 612,607 | 2026-12-31 (period end) | macro_history.py | History store behind the Macro tab's change columns (ECONOMICS + sovereign curves) |
| data/macro_history_seed.json | 14.8 KB | object (8 keys) | 2026-09-07 | macro_history.py |  |
| data/macro_series.parquet | 206.4 KB | 29,187 | 2026-09-25 | engine_macro.py, tv_ws_history.py | Daily history store behind the Macro board |
| data/meta.json | 286 B | object (9 keys) | 2026-09-24 | fetch_data.py, fetch_extras.py, fetch_today_tv.py | Panel metadata: symbol count, date range, failed symbols |
| data/model_artifacts/ (3 files: 2 .json, 1 .joblib) | 3.9 MB | — | mtime 2026-09-04 | model_crash.py | Fitted model files and calibration (crash-odds model) |
| data/model_outputs.json | 11.5 MB | object (7 keys) |  | model-risk-platform engine (run via engine_models.py) | Model Hub vintage history: every scoring date's published picks and entry prices. Irreplaceable: not re-derivable, restore from the rebuild kit's data pack |
| data/model_tracking/ (7 files: 7 .json) | 2.2 MB | — | mtime 2026-09-25 | model-risk-platform engine (run via engine_models.py) | Per-pick forward tracking per model (moved out of the Model Hub feed 2026-09-25; not published) |
| data/mrm_hub_history.json | 435 B | 1 (rows) |  | — |  |
| data/ohlcv.parquet | 728.0 MB | 34,900,316 | 2026-09-24 | bar_repair.py, fetch_data.py, fetch_extras.py, fetch_today_tv.py, seed_history.py | Daily OHLCV bars for the whole multi-market universe — the panel every engine reads |
| data/oi_snapshot.json | 778.0 KB | 416 (symbols) | 2026-09-15 | engine_options_ibkr.py |  |
| data/options_history/ (17 files: 17 .csv) | 765.4 KB | — | 2026-09-15 | engine_options.py, engine_options_ibkr.py | Daily snapshots of the US options board |
| data/options_history_india/ (36 files: 36 .csv) | 351.7 KB | — | 2026-09-24 | engine_options_india.py | Daily snapshots of the India options board |
| data/options_ibkr_checkpoint.json | 208.4 KB | object (5 keys) | 2026-09-22 | engine_options_ibkr.py, run_options_parallel.py |  |
| data/options_picks_log.json | 25.9 KB | private |  | engine_options_picks.py | Owner's own record — name and size only |
| data/options_raw/ (671 files: 671 .json) | 2.0 MB | — | mtime 2026-09-16 | engine_options.py, engine_options_ibkr.py | Per-symbol raw option-chain pulls |
| data/paper_trades.json | 10.0 KB | private |  | paper_add.py / paper_import.py / serve_local.py (Paper tab) | Owner's own record — name and size only |
| data/picks_log.json | 182.4 KB | private |  | engine_picks.py | Owner's own record — name and size only |
| data/qa_baseline.json | 229.1 KB | object (4 keys) | 2026-09-01 | qa_checks.py | Null-rate + row-count baseline for qa_checks.py C3. |
| data/qa_fixtures/ (6 files: 5 .json, 1 .parquet) | 12.6 MB | 27 (parquet) | 2026-09-16 | — | Frozen bad inputs the QA suite replays |
| data/reference/ (1 files: 1 .sqlite) | 12.0 KB | — | mtime 2026-09-25 | — |  |
| data/run_state/ (171 files: 130 .done, 36 no-ext, 4 .json, 1 .superseded-1140) | 183.6 KB | — | 2026-09-25 | bar_repair.py, coverage_check.py, engine_picks.py, fetch_today_tv.py, run_close_refresh.sh, run_options.sh, options_gateway_watchdog.sh, run_guard.sh | Run gates: per-session done markers, notification markers, coverage report |
| data/run_timings.tsv | 6.0 KB | 153 |  | run_all.sh, run_engine.sh | Per-stage timings of every nightly run |
| data/rv_forecast.parquet | 2.0 MB | 759,618 | 2026-09-03 | model_rv.py |  |
| data/rv_universe.json | 3.1 KB | object (7 keys) | 2026-09-03 | model_rv.py |  |
| data/sec_frames_cache.json | 2.7 MB | 43 (data) |  | fetch_valuation.py |  |
| data/share_class_report.json | 46.5 KB | object (5 keys) | 2026-09-24 | fetch_fundamentals.py |  |
| data/short_interest.parquet | 166.8 KB | 7,074 |  | fetch_short_interest.py | FINRA consolidated short interest |
| data/sovereign_yields.json | 758 B | object (3 keys) | 2026-09-25 | markets.py |  |
| data/tv_symbol_map.json | 429.2 KB | 16,568 (map) |  | bar_repair.py, fetch_intl_universe.py, fetch_us_universe.py, tv_map.py | Symbol -> TradingView ticker resolution cache |
| data/universe.csv | 1.5 MB | 16,553 |  | fetch_data.py, fetch_extras.py, fetch_intl_universe.py, fetch_today_tv.py, fetch_us_universe.py, fix_india_sectors.py, fix_sectors.py | The symbol universe: one row per listed line with market, sector and liquidity fields |
| data/us_scan.json | 1008.9 KB | 3,452 keys |  | fetch_us_universe.py |  |
| data/valuation_history.parquet | 11.5 MB | 312,131 | 2026-09-24 | fetch_valuation.py |  |
| data/valuation_models_raw.json | 17.3 MB | 22 (markets) | 2026-09-24 | engine_valuation_models.py |  |
| data/warehouse.duckdb | 16.0 MB | — |  | — |  |
| data/xasset_history.parquet | 35.9 MB | 1,446,847 | 2026-09-25 | xasset_store.py |  |
| data/xasset_probe_import/ (126 files: 39 .py, 28 .parquet, 26 .csv, 16 .txt, 15 .json, 2 .pyc) | 65.1 MB | 2,429,523 (parquet) | mtime 2026-09-25 | — |  |
| data/xasset_seed_state.json | 77.6 KB | 294 (symbols) |  | — |  |
| web/data/attribution.json | 4.0 MB | 15,429 (rows) | 2026-09-16 | engine_attribution.py | Per-symbol split of the 21- and 63-session (~1M/~3M) return into MARKET, SECTOR and RESIDUAL components, all… |
| web/data/bonds_by_symbol.json | 1.1 MB | 1,925 (rows) |  | bonds-credit-dashboard repo (pipeline/build.py) |  |
| web/data/bonds_hist/ (384 files: 384 .json) | 6.1 MB | — | mtime 2026-09-25 | — |  |
| web/data/candles.json | 1.3 MB | 2,715 (rows) | 2026-09-24 | engine_candles.py | Each pattern is defined quantitatively in ATR(14) units, never by eye: hammer = lower shadow >= 2x the body w… |
| web/data/chartpat.json | 2.7 MB | 4,374 (rows) | 2026-09-24 | engine_chartpat.py | Patterns are found on an ATR(14) zigzag: a 1.5-ATR reversal turns the bars into pivot highs and lows, and eve… |
| web/data/commodities.json | 16.7 KB | 11 (rows) | 2026-09-25 | engine_commodities_insights.py, fetch_commodities.py | TradingView only (anonymous scanner futures/scan + anonymous chart websocket). |
| web/data/company_bonds.json | 3.4 MB | 1,925 (rows) |  | — |  |
| web/data/country_lens.json | 222.6 KB | 22 (markets) | 2026-09-25 | build_country_lens.py | Daily tiles: TradingView closes from data/macro_history.parquet (benchmark index, implied-vol index or 20-ses… |
| web/data/country_macro.json | 378.4 KB | 22 (markets) | 2026-09-25 | fetch_country_macro.py | Per-country macro from the TradingView ECONOMICS feed plus the TVC sovereign curve. |
| web/data/crypto.json | 42.7 KB | 150 (rows) | 2026-09-25 | engine_crypto_insights.py, fetch_crypto.py | Anonymous TradingView crypto scanner (scanner.tradingview.com/crypto/scan), a same-day SNAPSHOT -- as_of is t… |
| web/data/dup_lines.json | 37.6 KB | 333 (symbols) | 2026-09-24 | fetch_fundamentals.py | Lines that are a second listing of a company already counted elsewhere on the tape — a cross-listing or a dua… |
| web/data/fundamentals.json | 19.4 MB | 15,920 (rows) | 2026-09-24 | fetch_fundamentals.py | One TradingView scanner call per market — US, India, Japan, Korea, Hong Kong, Taiwan, Canada, Singapore — ove… |
| web/data/fx.json | 171.3 KB | 78 (rows) | 2026-09-24 | engine_fx.py, engine_fx_insights.py | Levels are TradingView FX_IDC daily closes (interbank composite, indicative mid, not tradeable) for 27 curren… |
| web/data/gap.json | 24.6 KB | 41 (rows) | 2026-09-24 | engine_gap.py | PRE-OPEN GAP BOARD — what is in play before the US bell, built from TradingView's premarket fields over every… |
| web/data/gdp.json | 6.6 KB | 22 (markets) | 2026-09-24 | gdp.py | Nominal GDP in current US dollars and the World Bank's three-way value-added split, most recent non-empty yea… |
| web/data/highlow.json | 975.0 KB | 1,607 (rows) | 2026-09-24 | engine_highlow.py | A test = close entering ±1 ATR of a prior 100-day, 250-day or all-time high/low (level frozen 10 sessions bac… |
| web/data/home.json | 111.2 KB | 22 (markets) | 2026-09-25 | build_home.py | Home feed: every row is selected by its own family's validated statistic and labelled with that family's evid… |
| web/data/ibd.json | 539.9 KB | 204 (rows) | 2026-09-24 | engine_ibd.py | Every stock IBD flagged in the forwarded daily emails, scored forward. |
| web/data/ma.json | 12.0 MB | 78,795 (rows) | 2026-09-24 | engine_ma.py | Every symbol appears with its posture vs each MA — EMA 8/21/50 and SMA 100/200 — (above/below, streak of sess… |
| web/data/macro.json | 71.3 KB | 70 (rows) | 2026-09-25 | engine_macro.py | One board for the whole tape: US index futures, core ETFs/indexes, volatility complex (VIX, VIX3M, VVIX, MOVE… |
| web/data/macro_insights.json | 149.2 KB | object (8 keys) | 2026-09-24 | build_macro_insights.py |  |
| web/data/models.json | 331.6 KB | 381 (rows) | 2026-09-15 | engine_option_models.py | Five models over one row per symbol. |
| web/data/mrm_boot.json | 48.5 KB | 33 (models) | 2026-09-24 | build_mrm_boot.py | Slim Model Hub file loaded at page boot |
| web/data/mrm_docs/ (56 files: 56 .md) | 285.1 KB | — | mtime 2026-09-03 | model-risk-platform engine (run via engine_models.py) | Development and validation write-ups per model, served to the Model Hub |
| web/data/mrm_hub.json | 74.4 KB | 33 (entries) | 2026-09-24 | build_mrm_hub.py |  |
| web/data/mrm_models.json | 2.6 MB | 33 (models) | 2026-09-24 | model-risk-platform engine (run via engine_models.py) | Model Hub feed: every model and tool card, scored (full) |
| web/data/oi.json | 2.2 MB | 3,513 (rows) | 2026-09-15 | engine_options.py, engine_options_ibkr.py, run_options.sh | GAMMA (added 2026-08-15): gex_1pct_musd is net dealer dollar-gamma per 1% move in spot, $m, over expiries <=9… |
| web/data/option_lenses.json | 611.4 KB | 355 (rows) | 2026-09-15 | engine_option_lenses.py | Every model on the old five faces is INVERTED into one shape: implied (what the option price charges) against… |
| web/data/options.json | 280.4 KB | 440 (rows) | 2026-09-15 | engine_options.py, engine_options_ibkr.py, patch_options_iv.py, run_options.sh | Data source: Interactive Brokers API (IB Gateway). |
| web/data/options_audit.json | 3.1 KB | 8 (rows) | 2026-08-24 | engine_options_audit.py | Audits the options tab's own strategy thresholds against a measured outcome, using the daily IV history from… |
| web/data/options_india.json | 95.0 KB | 211 (rows) | 2026-09-24 | engine_options_india.py | Source: TradingView anonymous options surface (NSE_DLY 15-min-delayed entitlement, pulled after the 15:30 IST… |
| web/data/options_picks.json | 33.5 KB | 24 (rows) | 2026-09-15 | engine_options_picks.py | One STRUCTURE per name, not just a name. |
| web/data/options_strategies.json | 1.1 MB | 1,056 (rows) | 2026-09-15 | engine_options_strategies.py | Every structure in options_structures.TEMPLATES priced off the BANKED per-strike chain (data/chain_history),… |
| web/data/options_wings.json | 161.2 KB | 344 (rows) | 2026-09-15 | engine_options_wings.py | wing_edge = SHAPE x VOL, the two forces that set a far-OTM option's value, measured separately so they can be… |
| web/data/paper.json | 98.1 KB | private |  | engine_paper.py | Owner's own record — name and size only |
| web/data/picks.json | 282.2 KB | 103 (rows) | 2026-09-24 | engine_picks.py | MY OWN SCREEN, LOGGED AND SCORED FORWARD — the names the scanner ranked highest at 21:00 SGT each day, kept w… |
| web/data/qa_report.json | 13.3 KB | 46 (checks) | 2026-09-25 | qa_checks.py | Result of the qa_checks.py consistency suite |
| web/data/rotation.json | 10.6 MB | 16,452 (rows) | 2026-09-24 | engine_rotation.py | Every liquid company scored top-down for sector rotation. |
| web/data/run_status.json | 4.7 KB | object (17 keys) | 2026-09-25 | run_status.py | Last nightly run: state, duration, warnings, per-dataset dates |
| web/data/run_status_india.json | 1.7 KB | object (17 keys) | 2026-09-16 | run_status.py | Last India run: state, duration, warnings, per-dataset dates |
| web/data/spark.json | 12.8 MB | 16,555 (series) | 2026-09-24 | make_spark.py | Last 126 closes per symbol for the row sparklines |
| web/data/swing.json | 7.6 MB | 15,543 (rows) | 2026-09-24 | engine_swing.py | Entry-readiness metrics for every name in the multi-market universe (not signal-gated). |
| web/data/valuation.json | 11.6 MB | 15,920 (rows) | 2026-09-24 | fetch_valuation.py |  |
| web/data/valuation_models.json | 20.2 MB | 15,921 (rows) | 2026-09-24 | engine_valuation_models.py | Every model is INVERTED: the lens solves it for the assumption that makes today's price fair, sets that again… |
| web/data/volume.json | 13.5 MB | 72,058 (rows) | 2026-09-24 | engine_volume.py | A volume-climax bar is a day whose share volume beat every prior day in its lookback window (the current bar… |
| web/data/watchlists.json | 445.0 KB | object (4 keys) | 2026-09-24 | make_watchlists.py | Watchlist / index / region filter map for the front end |
| web/data/world_cap.json | 5.0 KB | object (9 keys) | 2026-09-24 | fetch_world_cap.py | TradingView global scanner, every listed company above $50M, counted once at its HOME listing so a company qu… |

## Not listed (not needed to run the pipeline)

| kind | files | size |
|---|---:|---:|
| run logs (*.log, *.err, *.out) | 73 | 33.0 MB |
| backup copies (*.bak*, backup_*/ and optbackup_*/ folders) | 70 | 786.6 MB |
| lock and one-off state files (*.lock, *.state) | 3 | 10 B |
| one-off shell scripts left in data/ | 2 | 2.2 KB |

## Macro insight layer (2026-09-25, hand-written; re-append after a regeneration)

| path | written by | cadence | what it is |
|---|---|---|---|
| data/xasset_history.parquet | seed_xasset_history.py `--upsert --until-done` (close run) | nightly | Cross-asset daily bars (TV websocket only) for every symbol in pipeline/xasset_symbols.json; 297 registry symbols (SSE:000300, FX_IDC:USDHKD, FX_IDC:USDCNY, NASDAQ:BITF added 2026-09-25) |
| data/insights_basetable_<face>.json | baserates/<face>.py via measure_macro_baserates.py | weekly | One face's pre-registered rule results, raw p-values, PRE-BH labels, plus the face's extras (vol matrix, transmission tables) |
| data/insights_basetable.json | measure_macro_baserates.py | weekly (> 6 days old, or a new rule hash) | All four faces' rules with Benjamini-Hochberg q across the whole table and the code-assigned label (VALIDATED / PROVISIONAL / DESCRIPTIVE / NULL) |
| data/insights_rule_ledger.json | baserates.check_rule | on first sighting of a rule | First registered hash per rule id; a later hash makes the rule post-hoc |
| data/insights/<face>.json | engine_<face>_insights.py (run by build_macro_insights.py) | nightly | Staged face block (verdict, findings, recs, tables, chips, evidence) |
| data/insights_ledger.jsonl | build_macro_insights.py | one line per face per run | Forward-scoring record: date, verdict word, terms with values and labels, live findings, risk flags on |
| web/data/macro_insights.json | build_macro_insights.py | nightly | The assembled feed (<= 150 KB): backdrop, four face blocks, changed-since-last-session; the public copy drops every private:true object and applies_to (build_public.sh step 2b-iii) |
| data/fx_pairs_ohlc.parquet, data/fx_yields.parquet | fetch_fx_swing.py `--block pairs` and `--block yields` (close run, before engine_fx) | nightly | Now scheduled; upsert of trailing settled bars. fx_series.parquet is session-dated from 2019-06-11 |
