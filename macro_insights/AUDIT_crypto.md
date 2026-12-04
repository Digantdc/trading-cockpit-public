# Macro tab / Crypto face (₿): Phase 1 audit

Date: 2026-09-25 (SGT). Scope: a read-only audit of the face, its feed and the pipeline behind it.
Probes used TradingView only: the anonymous scanner, plus the websocket through `pipeline/tv_ws_history.pull_daily`.
They live in `<scratchpad>/macro_insights_probe/`:
- `crypto_probe.py`, which writes `tv_crypto_bars.csv` and `scanner_btc_listings.csv`
- `crypto_equity_link.txt`

No project file was edited except this document.

## 0. Verdict in plain English

The face is a clean **price board**. It lists the top 150 coins by market value, one row per coin.
Above the board sit a cap-weighted "composite" return strip and Bitcoin dominance. Dominance is
Bitcoin's share of total crypto market value. The owner cannot act on anything on the face today:

1. **It has no memory.** `crypto.json` is a single snapshot that is overwritten on every weekday run.
   That leaves no dominance trend, no "what changed since yesterday", no regime flag and no base rate.
   The face's own guide says crypto earns its place as a *risk-appetite gauge*. A gauge with no history
   cannot say whether today's reading is high or low.
2. **The two headline numbers are weaker than they look.**
   - The composite is 59% Bitcoin by weight, and stablecoins and wrapped/staked copies dilute it.
     A stablecoin is a coin pegged to $1, such as USDT or USDC. So the composite adds very little
     beyond BTC's own move. Today it reads 1D +0.22%, while the median coin is +2.66%.
   - Our dominance (58.14%) sits about 1.3 points below TradingView's own `CRYPTOCAP:BTC.D` (59.41%).
     That gap is larger than the whole 3-week range of our series (57.4 to 58.5).
3. **It has no equity bridge.** The owner has no crypto sleeve. The face exists because crypto moves
   stocks he does trade, yet nothing on it names those stocks. From our own bars, MSTR and COIN have
   a beta to BTC of 1.2 to 1.5. QQQ has a daily correlation of 0.46 to BTC.
4. **Gauges shows BTC too, from a different and gappy series.** The two faces disagree on Bitcoin's 1-day
   move today: −2.62% on Gauges, −0.29% on Crypto.

All of this is fixable with data we already have or can reach. The TradingView websocket serves 12 years of
BTC, total market cap, dominance and stablecoin-share history, with depth verified below. The equity bar store
already holds the crypto-linked stocks.

## 1. Inventory: what the face shows and where each number comes from

Route: `#macro/crypto`, which is tab `crypto` (`web/app.js:4040-4065`). The strip is drawn by `cryptoTop()` (`app.js:4732-4749`).
The face blurb is at `app.js:7994`. There is no horizon selector, by design (`app.js:8045-8048`). There is no sector,
signal or watchlist filter (`noSector`, `hasWatchlist:false`). Default sort is `rank` ascending.
The run cadence is once per weekday, in `run_close_refresh.sh:159`. It fires 06:15-07:54 SGT, which is 22:15-23:54 UTC of
the day before. The retired nightly job was `run_all.sh:122`. There are no weekend runs, although crypto trades 24/7.
The history depth is **zero**: every run overwrites the file. The only trace of earlier runs is 13 stdout lines in
`data/cron_close.log`, from 09-05 to 09-25, holding dominance and composite 1D.

| Element | Shows | Source (TradingView) | Pipeline (`pipeline/fetch_crypto.py`) | Feed field (`web/data/crypto.json`) | Renderer |
|---|---|---|---|---|---|
| Strip: composite | 1D/1W/1M/3M/YTD returns, cap-weighted over 150 coins | derived | `wavg()` :354-363 | `composite.chg_*`, `n`, `total_cap_usd` | `cryptoTop` :4737-4743 |
| Strip: universe | "$2.88T of a $2.91T universe (953 coins cleared the floor)" | derived | :338, :384-385 | `universe_coins`, `universe_cap_usd` | :4742-4743 |
| Strip: BTC dominance | 58.14% | derived: BTC cap ÷ sum of all 953 deduped caps | :338-340 | `btc_dominance_pct` | :4744 |
| Coin | name + derived ticker | `crypto/scan` `base_currency_desc`, `name` | `build_coins` :207-235, `strip_quote` | `coin`, `symbol` | col :4048 |
| # | rank by market value | derived | :349-350 | `rank` | :4051 |
| Price | last price on the reference row | `close` on the row with the highest close×volume among USD-quoted spot rows | :219, `price_round` :193 | `price` | :4052 |
| Market Value | $T/B/M | `market_cap_calc`, which is TradingView's price × supply | :223 | `cap_usd` | :4053 |
| Δ1D | % | scanner `change`, measured against the prior **UTC 00:00** daily close | :227 | `chg_1d` | heat [0,4] |
| Δ1W / 1M / 3M / YTD | % | `Perf.W/1M/3M/YTD` on the reference row | :228-232 | `chg_1w/1m/3m/ytd` | heat [0,10/20/35/50] |
| (not shown) | 6M change | `Perf.6M` | :231 | `chg_6m`, also `composite.chg_6m` | not rendered |
| Volume | $M | close × `volume` on the reference row, which is **not** 24-hour cross-exchange volume | :220 | `vol_usd` | :4062 |
| Listings | count of pairs merged into this row | derived | :234 | `n_listings` | :4063 (hidden on narrow screens) |
| (not shown) | reference exchange | `exchange` | :233 | `ref_exchange` | not rendered, although the Coin tooltip promises it |

Filters (`:116-120`): `currency==USD`, `market_cap_calc>0`, `type==spot`. The liquidity floor is $1,000 (`:346`), and it dropped 158 of
953 coins today. The QA gate (`qa_checks.py:185`) checks only that the rows are present, the columns exist and each symbol is unique.

**Gauges BTC row.** This row comes from a different source: `engine_macro.py:60` (`BTC-USD`), which maps to `BITSTAMP:BTCUSD` (`:154`).
It is a live scanner value stamped at `today_utc` inside `build_close()` (`:216-231`) and appended to `data/macro_series.parquet`.
The board then drops non-US-session rows (`:333-341`) and forward-fills. The Home brief reuses this row (`build_home.py:756`).

## 2. Data quality and freshness (run on the actual files, as of 2026-09-25)

`crypto.json` is fresh: `as_of` is 2026-09-25, with 150 rows and 14 columns, and the public copy is identical.
Across all columns there is exactly one null: `chg_1w` for MemeCore (row 37). There are no duplicate symbols.

**Checked against TradingView, and it holds:**
- BTC price is 84,137.8 against 14 USD listings from 84,035 to 84,670.
- BTC Δ1W, 1M, 3M and YTD (10.50 / 6.53 / 40.93 / −3.84) sit inside the spread across listings.
- SOL is 116.42 against `COINBASE:SOLUSD` at 116.52.
- `change` matches the UTC-daily-bar arithmetic: BITSTAMP 84,383.03 to 84,084.30 is −0.354%, and the scanner says −0.351%.

**Not verified:**
- ETH and the alt-coin market values (the `COINBASE:ETHUSD` websocket pull failed, probably a transient error).
- Stablecoin caps.
- Any alt Perf value except by internal consistency.

### Defects

| # | Sev | Defect | Evidence |
|---|---|---|---|
| D1 | HIGH | **No history is stored, so no trend, change or base rate can be computed.** The face cannot answer its own stated question ("is risk appetite rising?"). Dominance and the composite are points, not series. | `fetch_crypto.py:366-388` overwrites the file. `method` says "no daily price history for crypto". The guide text at `app.js:4043` admits it. The only history is 13 log lines (`data/cron_close.log:14370…36743`). |
| D2 | HIGH | **The BTC series behind Gauges and Home is gappy and not a close.** Since the 07-09 reseed, every value is a run-time snapshot (a reading taken whenever the job ran), not the UTC daily close. Against the TradingView close for the same date, the median gap is 0.26% and the worst is **−4.35% (09-03)**. It is missing 21 of the last 77 days, mostly weekends, plus 09-19 to 09-21 and 09-23. Because of the 09-23 gap, Gauges "Δ1D" for BTC is really a **2-day** move: −2.62% on Gauges against −0.29% on the Crypto face. That breaks the cross-tab rule that a column with the same name must hold the same number. | Probe on `macro_series.parquet` BTC-USD against `BITSTAMP:BTCUSD`. Up to 07-09 it matches with 0.000% gap (n=739). After that n=56, median 0.26%, p95 1.79%, max 4.35%. `macro.json` BTC `chg1d:-2.62`, and its spark shows `86412.34, 86412.34, 84150.7`. `engine_macro.py:216-231, 333-341`. |
| D3 | MED | **Dominance is biased and drifts when the universe changes.** The denominator is all 953 deduped coins. That includes wrapped and staked copies (WBTC $9.8B, JITOSOL, LSETH, METH, CBETH, MSOL) and a long tail of small coins. Ours is 58.14% against TradingView's `CRYPTOCAP:BTC.D` at 59.41%. Our universe total is $2.907T against `CRYPTOCAP:TOTAL` at $2.843T. On 09-16 the universe jumped from 849 to 950 coins, which moves dominance without any market move. | `fetch_crypto.py:337-340`. Probe `tv_crypto_bars.csv`. Log lines `cron_close.log:23098` (849) and `:24920` (950). TradingView BTC.D over 09-04 to 09-25 is 59.0-60.2; ours is 57.4-58.5. |
| D4 | MED | **The composite is mostly BTC and is diluted.** BTC is 58.7% of the weight. Stablecoins are 10.2% of cap across 11 coins and always read about 0%. Wrapped coins double-count their underlying. Today the composite 1W is +10.7%. Excluding stablecoins and wrapped coins it is +11.9%. Excluding BTC as well it is +14.7%. The median coin is +18.2%. The "alt breadth" story (90% of coins up on the week, 65% beat BTC over 1M) is invisible. | Probe on `crypto.json`. `wavg` :354-363 has no exclusions. |
| D5 | MED | **Perf values are clipped on young listings.** When the reference exchange's listing is younger than the horizon, TradingView returns the since-listing change. About 10 non-stablecoin rows show identical 3M/6M/YTD values, or identical 1M/3M/6M/YTD values. Examples: PONS +395.12% on all four (the listing is 30 bars old); Neo 6M = YTD = −15.48; Derive, OKB, Toncoin, Virtuals, edgeX, Decred, Pieverse, STONK. The docstring drops `Perf.Y` for exactly this reason (`fetch_crypto.py:58-63`) but keeps 3M/6M/YTD. The same effect shows on BTC listings: `BYBIT:BTCUSD` has 6M = YTD = 18.04 against 26.8 elsewhere, and `COINJAR` shows 1W +4.6 against 10.2. It only reaches the board if such a venue wins the close×volume contest. | Probe on `crypto.json` and `scanner_btc_listings.csv`. `CRYPTOCOM:PONSUSD` has n=30 bars. `build_coins` :219. |
| D6 | MED | **The 1-day window and the date stamp are misaligned.** Δ1D measures from UTC 00:00. At the 06:15 SGT run it covers about 22 hours of the day. If a run slips to 08:15 SGT or later, it covers only about 15 minutes of a new UTC day and reads close to 0. `as_of` uses the SGT date, while the same snapshot's BTC point on Gauges is stamped with the UTC date, a day earlier. No time of day is recorded. | `fetch_crypto.py:366` (`dt.date.today()`). Run times at `cron_close.log:35334` and similar. `engine_macro.py:216` (`today_utc`). |
| D7 | LOW | **The strip labels the pre-floor count as having "cleared the floor".** 953 is the count before the floor. 795 coins actually cleared it (158 were dropped). | `app.js:4743`. `fetch_crypto.py:384` is `len(coins)`, taken before `:346`. The log line reads "dropped 158 coins". |
| D8 | LOW | **Prices below $0.000001 render as 0.** `price_round` keeps 6 decimals, so BTT is stored as `0.0`, and SHIB/PEPE/BONK keep one significant figure (6e-06). | `fetch_crypto.py:193-197`. Renderer `app.js:4052`. |
| D9 | LOW | **The copy does not match the code.** (a) The Coin tooltip promises the reference exchange and listing count "beside the ticker", but only the ticker is drawn. (b) The guide says "the composite has a level but no chart"; there is no level at all. (c) Market Value is described as "identical across every exchange". In fact it is price × supply per listing, and BTC listings range from $1.688T to $1.701T. (d) 6M ships in the feed and the composite but is not shown. (e) Rows have no `tv` field, so unlike the Gauges and FX boards there is no TradingView chart link. (f) "62,968 rows" is a hard-coded constant. | `app.js:4043, 4048, 4053`. Probe `scanner_btc_listings.csv`. |
| D10 | LOW | **Volume is not a liquidity measure.** It uses the USD-fiat pair only: BNB shows $2.2M and TRX $1.1M, because their real trading is on USDT pairs. The $1,000 floor is only a guard against dead feeds. This is labelled honestly, but the column takes screen space and adds nothing to a decision. | `fetch_crypto.py:31-44`. The column tooltip at :4062. 29 of 150 rows show under $100k. |
| D11 | LOW | **There is no weekend capture.** Crypto trades Saturday and Sunday, but the only run is Monday to Friday. The largest crypto risk-off moves often land on weekends and surface only on Monday, already blended into the 1W figure. | `run_close_refresh.sh` schedule. The log shows no 09-06/07, 09-13/14 or 09-20/21 fetches. |

## 3. Actionability audit: can the owner do something with each element?

| Element | Question it answers | What it leaves unanswered |
|---|---|---|
| Composite strip | "Did crypto go up or down, cap-weighted?" This is roughly BTC's own return. | No verdict (risk-on or risk-off). No comparison to its own history. It cannot tell BTC-led from alt-led moves. No "Δ since yesterday". Nothing about what it means for his equities. |
| BTC dominance | "What share of crypto value is BTC?" | No trend: rising or falling over 1W/1M? The guide's key claim, "rising dominance in a falling market means risk is leaving the speculative tail first", can never be checked, because nothing records direction. No base rate for what follows. The level sits about 1.3 points off the figure the owner sees on TradingView (D3). |
| 150-row board | "Which coins moved most?" | No ranking for any purpose, since sort by column is the only tool. No stablecoin/wrapped tagging. No grouping by segment (L1 platforms, DeFi, meme coins, exchange tokens). No breadth summary (the share of coins up, or beating BTC). No trend or state flags such as "above its 50-day average" or "new 52-week high". 150 rows is far more than a macro reader needs. |
| Δ1D…YTD heat | Relative momentum across coins | The heat bands are fixed (±4 to ±50). There is no z-score against each coin's own volatility, and no persistence measure. Clipped perf values (D5) can top the sorts. |
| Volume, Listings | Rough venue breadth | Nothing to act on (D10). |
| Gauges BTC row | Level, 1D/5D/1M/YTD, 20-day realised volatility, distance from the 50- and 200-day averages, RSI, z90 | This is the closest thing to a signal on the platform, but it sits on the gappy snapshot series (D2), and nothing links it to the Crypto face. |

**Missing entirely** (the gap between this face and what a macro reader needs):
- **A verdict with a ranked shortlist at the top.** For example: "Crypto risk appetite: RISING (BTC +10.5% on the week,
  dominance −0.3 pt, alt breadth 90%). Equities most exposed: MSTR β1.46, COIN β1.20, MARA β1.20, HOOD β1.00." β (beta) means
  how much a stock moves for each 1% move in BTC.
- **Base rates from our own history.** For example: when BTC drops 20% or more below its 60-day high, what does QQQ, or the
  owner's crypto-sensitive names, do over the next 20 sessions? Give n, hit rate, median and CI.
- **Equity bridge.** The stocks that ride crypto (miners, exchanges, BTC-treasury companies, fintech, AI-hosting miners)
  should appear with their rolling beta to BTC and their current RS (relative strength) against BTC.
- **What changed since yesterday.** Dominance change, composite change, rank changes and new 52-week highs or lows.
- **Alerting.** No crash-type trigger. The owner's validated "two crash types" work could take a BTC-led risk-off flag.
- **Stablecoin-supply signal.** `CRYPTOCAP:USDT.D` (Tether's share of crypto value) rising is the standard "cash on the
  sidelines / flight to safety inside crypto" read. It is reachable from TradingView and not used.

## 4. Data assets already on disk or reachable (TradingView and IBKR only)

| Asset | Where | Depth / coverage | Use |
|---|---|---|---|
| Crypto board snapshot | `web/data/crypto.json` | 150 coins × 14 fields, today only | Cross-section: breadth, segments, stablecoin share |
| Snapshot trace | `data/cron_close.log` (stdout lines) | 13 runs 09-05 to 09-25: dominance, composite 1D, top-8 rows | Seed for a daily-snapshot archive (thin) |
| BTC daily | `data/macro_series.parquet` `BTC-USD` | 795 rows, 2024-07-01 to 2026-09-24. Exact TradingView closes up to 07-09, snapshots after (D2) | Needs repair before use |
| **BTC long history** | TradingView websocket `BITSTAMP:BTCUSD`, `CRYPTO:BTCUSD`, `INDEX:BTCUSD` | Verified back to **2013-01** (5,000 bars, and more is available) | BTC regime, drawdown, realised-volatility base rates |
| **Total crypto cap and dominance** | Websocket `CRYPTOCAP:TOTAL` (from 2014-03), `TOTAL2` (excluding BTC, from 2014-04), `TOTAL3` (excluding BTC and ETH, from 2017-07), `BTC.D` (from 2014-04), `USDT.D` (from 2015-03), `OTHERS.D` (from 2014-03) | 12 years daily, verified in the probe | A dominance trend matching the owner's TradingView figure (fixes D3); alt-season and stablecoin flight measures |
| Per-coin history | Websocket `<EXCH>:<COIN>USD` (for example `COINBASE:SOLUSD` from 2021-06) | Per listing, and young listings are short (PONS: 30 bars) | Composite index level, per-coin trend states |
| **Crypto-linked equities** | `data/ohlcv.parquet` | MSTR/MARA/RIOT from 2016; CLSK 2016; HUT 2018; BTBT 2018; COIN 2021-04; HOOD 2021-07; IREN 2021-11; CIFR 2020-12; WULF 2014; CORZ 2024-01; CRCL 2025-06; BLSH 2025-08; GLXY; XYZ; APLD; NVDA; QQQ | Equity bridge: rolling beta, event studies |
| Measured link, feasibility only | Probe `crypto_equity_link.txt`: last 250 US sessions of daily returns | Correlation / beta to BTC: MSTR 0.81/1.46, COIN 0.75/1.20, MARA 0.62/1.20, HOOD 0.62/1.00, IREN 0.38/0.90, NVDA 0.36/0.30, QQQ 0.46/0.20 | Ranked exposure list |
| Base-rate feasibility (**unvalidated**) | Same probe | BTC 20% or more below its 60-day high, 31 fresh episodes since 2021-06: QQQ next-20-session median +0.44% against +1.73% on all days. Episodes overlap and cluster, and there is no CI. This is shown only to prove the join works. | Candidate insight; must go through a train/test validation before it is shown |
| Macro context | `data/macro_series.parquet`, `web/data/macro.json` | VIX, MOVE, HYG/LQD, DXY, US yields from 2024-07; Gauges regime | Cross-asset risk read (BTC against credit and volatility) |
| Gaps | ETF flows (IBIT and similar), funding rates, open interest, on-chain data | IBIT/FBTC are not in the bar store. Perpetual rows (`.P`) exist in the scanner but carry no market cap, and funding is not probed | Named gap. Would need a probe, and must be neither Yahoo nor usage-billed |

## 5. Notes for Phase 2 (not recommendations yet)

- Fix D2 first. Other faces read this series, and it gives Gauges a false 1D. The fix is to seed and append BTC from TradingView
  daily bars (`BITSTAMP:BTCUSD` or `CRYPTO:BTCUSD`) instead of run-time stamps, using the same websocket as the 07-09 reseed.
- Start a daily append-only archive of the snapshot fields (dominance, composite, breadth, stablecoin share), or better, derive
  them from `CRYPTOCAP:*` history so the trend exists on day one.
- Consider moving the "risk-appetite read" (BTC trend, dominance, USDT.D, alt breadth, equity bridge) up next to the Gauges verdict.
  The 150-coin board could then shrink to a top-20 plus segment summary.
