-- warehouse/views.sql -- read-only VIEWs over the platform's parquet/csv stores.
--
-- Paths below are RELATIVE TO THE REPO ROOT and are resolved at runtime by
-- cockpit.warehouse (which os.chdir()s to the repo root before running this
-- file, so it works the same whether invoked as `bin/cockpit q ...` or
-- `python3 -m cockpit.warehouse ...` from anywhere).
--
-- Every statement here is a VIEW, not a copy: querying one re-reads the same
-- parquet the pipeline just wrote, so results are always current and no data
-- is duplicated on disk. ohlcv especially (736 MB / 34.9M rows) must stay a
-- view -- never CREATE TABLE/materialize it.
--
-- The columnar web/data/*.json boards (rotation, fundamentals, valuation, ...)
-- are NOT here -- DuckDB can't read their shape directly (most are a
-- dict-of-dict keyed by symbol; see pipeline/common.py write_json). Those are
-- flattened into board_<name> TABLEs by cockpit.warehouse.refresh() instead.

-- ohlcv: daily OHLCV bars for every symbol in the universe.
-- grain: one row per (symbol, date) trading session.
-- key columns: symbol, date, open, high, low, close, volume.
-- source writer: pipeline/fetch_*.py (per-market fetchers) -> data/ohlcv.parquet,
--   read by pipeline/common.py load_panel(). VIEW ONLY -- 736 MB / 34.9M rows.
CREATE OR REPLACE VIEW ohlcv AS
SELECT * FROM read_parquet('data/ohlcv.parquet');

-- benchmarks: daily OHLCV for benchmark & sector-ETF symbols used as the
-- regime/RS baseline (SPY, QQQ, ^GSPC, ^VIX, XLB/XLC/XLE/XLF/XLI/XLK/XLP/
-- XLRE/XLU/XLV/XLY -- see pipeline/config.py BENCHMARK_SYMBOLS).
-- grain: one row per (symbol, date).
-- key columns: symbol, date, open, high, low, close, volume.
-- source writer: the benchmark fetch step feeding pipeline/common.py
--   load_benchmarks() -> data/benchmarks.parquet.
CREATE OR REPLACE VIEW benchmarks AS
SELECT * FROM read_parquet('data/benchmarks.parquet');

-- valuation_history: nightly snapshot of the Capital/DCF model, one row per
-- symbol per session -- the time series behind the "Capital" board
-- (web/data/valuation.json holds only the latest snapshot of these same
-- fields; query valuation_history for anything over time).
-- grain: one row per (symbol, date).
-- key columns: symbol, date, wacc, fdep, implied_x, implied_g, roic,
--   roic_spread (= ROIC - WACC), req_g0, req_cagr, hurdle, ev_ebitda_now,
--   x_vs_now, accruals, sbc_rev, fcf_sbc_yield, cod_eff, cod_spread.
-- source writer: pipeline/fetch_valuation.py -> data/valuation_history.parquet.
CREATE OR REPLACE VIEW valuation_history AS
SELECT * FROM read_parquet('data/valuation_history.parquet');

-- iv_history: daily implied/historical vol per symbol -- the time series
-- behind the IV rank/percentile shown on the Options board.
-- grain: one row per (symbol, date).
-- key columns: symbol, date, iv, hv.
-- source writer: pipeline/engine_options.py / engine_option_lenses.py
--   -> data/iv_history.parquet.
CREATE OR REPLACE VIEW iv_history AS
SELECT * FROM read_parquet('data/iv_history.parquet');

-- macro_history: daily close for macro/economic series (TradingView
-- ECONOMICS feed + TVC sovereign curve) -- the time series behind
-- web/data/country_macro.json.
-- grain: one row per (symbol, date); symbol is a macro series ticker
--   (e.g. an ECONOMICS:{ISO}GDP-style code), NOT an equity.
-- key columns: symbol, date, close.
-- source writer: pipeline/fetch_country_macro.py -> data/macro_history.parquet.
CREATE OR REPLACE VIEW macro_history AS
SELECT * FROM read_parquet('data/macro_history.parquet');

-- fx_series: daily FX cross rate, listing currency per USD -- what
-- pipeline/common.py usd_divisor()/price_divisor() read to convert non-USD
-- figures to USD.
-- grain: one row per (symbol=currency code e.g. 'INR', date).
-- key columns: symbol, date, value (currency units per 1 USD).
-- source writer: pipeline/engine_fx.py -> data/fx_series.parquet.
CREATE OR REPLACE VIEW fx_series AS
SELECT * FROM read_parquet('data/fx_series.parquet');

-- fx_pairs_ohlc: daily OHLCV bars for FX pairs (swing/momentum inputs on FX,
-- distinct from fx_series which is the single daily cross used for USD
-- conversion).
-- grain: one row per (symbol=FX pair, date).
-- key columns: symbol, date, open, high, low, close, volume.
-- source writer: pipeline/engine_fx.py / pipeline/fetch_fx_swing.py
--   -> data/fx_pairs_ohlc.parquet.
CREATE OR REPLACE VIEW fx_pairs_ohlc AS
SELECT * FROM read_parquet('data/fx_pairs_ohlc.parquet');

-- short_interest: latest FINRA short-interest settlement per US symbol (not
-- a time series -- one row per symbol, refreshed in place each settlement).
-- grain: one row per symbol.
-- key columns: symbol, si, si_prev, shares_out, settle (settlement date, text).
-- source writer: pipeline/fetch_short_interest.py -> data/short_interest.parquet.
CREATE OR REPLACE VIEW short_interest AS
SELECT * FROM read_parquet('data/short_interest.parquet');

-- rv_forecast: realized-volatility forecast per symbol/horizon/model
-- (the M-0xx RV model family).
-- grain: one row per (symbol, asof, horizon, model).
-- key columns: symbol, asof, horizon, forecast, model.
-- source writer: pipeline/model_rv.py -> data/rv_forecast.parquet.
CREATE OR REPLACE VIEW rv_forecast AS
SELECT * FROM read_parquet('data/rv_forecast.parquet');

-- chain_history: archived US options-chain snapshots, one consolidated file
-- per trading date. Per-symbol intraday snapshot files that sometimes land
-- in same-named subdirectories (e.g. data/chain_history/2026-09-22/AAPL.parquet)
-- are NOT included here -- only the top-level <date>.parquet per session.
-- grain: one row per (date, symbol, expiry, strike, right) quote.
-- key columns: date, symbol, expiry, dte, strike, right, bid, ask, mid, last,
--   iv, oi, volume, delta, spot.
-- source writer: pipeline/archive_chains.py -> data/chain_history/<date>.parquet.
CREATE OR REPLACE VIEW chain_history AS
SELECT * FROM read_parquet('data/chain_history/*.parquet');

-- india_options_chains: archived India (NSE) options-chain snapshots, one
-- file per pull date. NOTE THE COLUMN NAMES DIFFER FROM chain_history: there
-- is no `symbol` column -- the underlying is `root`, the specific contract is
-- `contract`, the snapshot date is `pull_date` (not `date`), and the
-- put/call flag is `"option-type"` (not `right`).
-- grain: one row per (pull_date, root, expiration, strike, "option-type") quote.
-- key columns: pull_date, root, contract, expiration, strike, "option-type",
--   bid, ask, iv, delta, gamma, theta, vega, theoPrice.
-- source writer: pipeline/engine_options_india.py
--   -> data/india_options_chains/<date>.parquet.
CREATE OR REPLACE VIEW india_options_chains AS
SELECT * FROM read_parquet('data/india_options_chains/*.parquet');

-- universe: static per-symbol reference/master list.
-- grain: one row per symbol.
-- key columns: symbol, name, sector, industry, earnings_date, lists (pipe-
--   separated watchlist ids), region, earn_est (estimated-vs-actual earnings
--   date flag; see pipeline/common.py earnings_estimated()).
-- source writer: the universe-build step (pipeline/fetch_us_universe.py and
--   the per-market fetchers) -> data/universe.csv.
CREATE OR REPLACE VIEW universe AS
SELECT * FROM read_csv_auto('data/universe.csv', header=true);
