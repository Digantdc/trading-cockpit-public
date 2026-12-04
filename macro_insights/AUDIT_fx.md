# AUDIT — Macro › 💱 FX face (Phase 1, read-only)

Date 2026-09-25 · Scope: `web/app.js` FX face, `pipeline/engine_fx.py`, `pipeline/fetch_fx_swing.py`,
`data/fx_series.parquet`, `data/fx_pairs_ohlc.parquet`, `data/fx_yields.parquet`, `web/data/fx.json`.
Probe scripts and outputs: `scratchpad/macro_insights_probe/fx_probe.py`, `tv_fx_bars.csv`. These are TradingView
websocket bars pulled 2026-09-25 to check the stored values.

**Verdict in one line:** the face is well built as a reference board, but its core numbers are wrong on some days.
The daily history has been missing about 1 session in 4 since 2026-09-01, so "Δ1D" and "Δ1M" sometimes cover extra
sessions, and in the live feed some of them have the wrong sign. The swing columns (ATR, carry) stopped updating on
09-01 and the page doesn't show it. On top of that the face has no verdict, no ranking, no base rate and no link to
the owner's equities.

---

## 1. Inventory — what the face shows and where each number comes from

| Element | What it shows | Source → pipeline → feed field → renderer | Cadence / depth |
|---|---|---|---|
| Face button + tip | Long prose description | static, `MACRO_FACES` app.js:7991; tab `desc` app.js:4073 | n/a |
| Horizon selector (shared) | 1D…60M chips | `state.macroHorizon` → `macroChromeHtml` app.js:8034-8072 | Drives the **board only** (app.js:6177) |
| "Priced in" chips | USD / SGD / INR numeraire | `r.num` → `fxNumChipsHtml` app.js:6150; filter app.js:14277 | 26 rows per view |
| ▦ Board toggle | hides board | `state.fxBoardHidden` app.js:16620 | persisted in localStorage |
| Currency board | 27×26 = 702 cells: rate + % change over H; "vs board" column = equal-weight mean of the row | `FX_IDC:USDxxx` / `xxxUSD` scanner quote → `fetch_tv_today` → `fx_series.parquet` → `build_board` engine_fx.py:269 → `board.matrix[b][q].{rate,chg[H]}` → `fxBoardHtml` app.js:6168-6224 | once a day (close run); 1D…60M from ~6.5y |
| Pairs table, 20 columns | pair, last, Δ1D/5D/1M, Δ1M/ATR, Carry 20d, Carry, Δ3M/6M, YTD, 52w Pos, Vol 20d, ATR %, Z 90d, vs 50d/200d, Trend chip, 60-bar spark | `build_row` engine_fx.py:336-405 → `rows[]` → tab `fx.columns` app.js:4086-4125 | the same run |
| Swing block columns | `atr_pct`, `move_atr` from `fx_pairs_ohlc.parquet`; `carry`, `carry_20d`, `carry_tenor` from `fx_yields.parquet` | `FX_IDC:BASEQUOTE` bars / `TVC:cc02Y` (01Y fallback) → `fetch_fx_swing.py` → parquet → `load_pair_bars` / `load_yields` engine_fx.py:302-322 | **not scheduled**; last written 2026-09-01 |
| Filters | Region (AMER/APAC/EMEA), "All trends" (up/flat/down) | `sectionField:'region'`, `signalField:'trend'` app.js:4075-4084 | n/a |
| Column guide | use z90 / trend / chg1m | app.js:5989-5994 | static |
| Other readers of fx.json / fx_series | USD restatement of market returns on the Countries and Markets faces (`countryToUsd` app.js:8540, `CTRY_FX_KEY` app.js:8530); `engine_macro` per-country FX blocks (Gauges); `build_country_lens`; `model_crash`; M-022 `build_dataset_mkt.py` | | |

**Cadence:** `engine_fx.py` runs once, in `run_close_refresh.sh:162` (launchd `com.digant.sp500dashboard.close`,
06:15 SGT with an 08:15 fallback). `run_all.sh:125` and `run_india_morning.sh:38` still call it, but neither job is
loaded anymore (the 2026-09-05 consolidation). Nothing calls `fetch_fx_swing.py`: the only reference outside the
file itself is `DATA_MANIFEST.md:27,29`.

**History depth:** `fx_series.parquet` holds 44,550 rows: 27 currencies × 1,650 sessions, 2020-02-25 → 2026-09-24.
Everything up to 09-01 was reseeded from TradingView bars. After that, each run appends that day's live snapshot.
The file is capped at `tail(1650)` (engine_fx.py:231).

## 2. Data quality and freshness (measured on the actual files)

**Feed nulls** (`fx.json`, 78 rows): all zero except `atr_pct`/`move_atr` = 1 (INR/NOK) and
`carry`/`carry_20d`/`carry_tenor` = 3 (the PKR rows). The top-level `as_of` = 2026-09-24. No field carries a
per-block as-of date.

**Levels checked against TradingView** (FX_IDC daily bars for USDMXN, KRW, JPY, EURUSD, INR, SGD, CNH, BRL, PHP):
stored values agree with TV closes to within 0.00–0.12%. The residue comes from the snapshot timing: the stored
value is the scanner quote at run time, while the TV bar closes at 17:00 New York. **Levels are fine. Session
coverage is not.**

Could not verify: AUDUSD (the websocket pull returned no bars in the probe, though the scanner shows 0.70135 against
our 1/0.7010), and any cross that isn't a direct FX_IDC symbol.

### Defects

| # | Sev | Defect | Evidence |
|---|---|---|---|
| H1 | **HIGH** | **About 1 in 4 FX sessions has been missing from the history since 09-01, and nothing fills them.** Missing September sessions: 09-07, 09-10, 09-14, 09-21, 09-23. TradingView has bars for all five. Cause: engine_fx.py:207-214 files the live quote under `market_calendar.today_utc()` at the moment `engine_fx` runs, not under the session the run is capturing. A close run that reaches engine_fx after 08:00 SGT (00:00 UTC) files the previous New York session under the *next* date, and the next day's run overwrites it. After 09-01, history only grows from live snapshots, so a missed or mis-dated run leaves a permanent gap. | `data/cron_close.log`: run "2026-09-22 06:20 — capturing the 2026-09-21 US close" (l.30549) printed "merged … 2026-09-22" (l.31399). Run "capturing the 2026-09-23 US close" (l.33564) printed "… 2026-09-24" (l.35016). Parquet has 68 missing weekdays in total. |
| H2 | **HIGH** | **Δ columns count rows, not sessions, so on the days after a gap they cover extra sessions, and some show the wrong sign.** `pct_change_over` (engine_fx.py:287-291) and `build_board` (l.278) look back n *rows*. The default sort and the heat colouring both run off `chg1d`. | Live feed vs true TV session changes, 2026-09-24: USD/KRW Δ1D **+0.75 vs −0.05**; USD/JPY Δ1M **+0.43 vs −0.33**; USD/MXN Δ1D +2.43 vs +1.25; USD/BRL Δ1D +1.77 vs +0.48, Δ5D +0.74 vs +1.31; USD/SGD Δ1D +0.34 vs +0.01. "5 rows back" = 09-15 (7 sessions); "21 rows back" = 08-19. `rv20`, `z90`, `rng52w`, all 702 board cells and the downstream readers (§1) inherit the same error. |
| H3 | **HIGH** | **The swing block (ATR %, Δ1M/ATR, Carry, Carry 20d) has been frozen since 2026-09-01, and nothing on screen says so.** `fetch_fx_swing.py` has no scheduler, which is exactly the "seeded, never refreshed" failure its own docstring describes (fetch_fx_swing.py:5-8). ATR is computed on bars that end 09-01 and then divided by the 09-24 price. Carry uses 09-01 yields. No QA check covers the age of either store (qa_checks.py C11, l.1236, checks depth only). | Both files: every symbol's last date is 2026-09-01. US 2Y was 4.36 in the store vs 4.93 in `macro_history` (+57bp). Carry shown vs carry live: USD/SGD 2.63 vs 2.99, USD/JPY 2.56 vs 3.03, USD/INR −1.91 vs −1.50, USD/KRW 0.64 vs 0.96. |
| M1 | MED | **TradingView's TW02Y print is unreliable.** Re-enabling the carry refresh as-is would break TWD carry. | `macro_history` TW02Y: 1.66 (09-23), then 4.50 (09-24), then 4.66 (09-25). Live scanner: 3.34, with 5Y at 1.84 and 10Y at 2.76, which is an impossible curve. The refresh needs a curve-consistency / spike guard. The same artefact now sits in the Countries sovereign-curve block (out of scope here). |
| M2 | MED | **Δ1M/ATR is inflated for high-volatility pairs because the ATR is stale.** August ATR is set against a larger September move. | ATR% ÷ daily realized sd: median 1.17, but USD/MXN 0.64 and SGD/MXN 0.58. These pairs show Δ1M/ATR of 11.7 and 13.8, the "most stretched" on the board. |
| M3 | MED | **The Trend chip comes with contradictory guidance, and the research claim behind it can't be reproduced.** The desc says the chip is a measured FADE signal (−0.39% over 20 sessions, t −6.9). The column guide says "Trend tells you the standing direction". The chip paints `up` green, which reads as bullish. No script for the study exists anywhere in the estate (grep for `demean` finds only M-022 code). No n and no refresh. | app.js:4073 vs app.js:5992; models/T-011/DEVELOPMENT.md §3 |
| M4 | MED | **The horizon selector claims more than it does.** Its tip says it sets "the change window every Δ column on this tab" (app.js:8066). It only moves the board (app.js:6177). The table's Δ columns are fixed. | code read |
| L1 | LOW | **Currency and row counts are out of date.** The face tip and chip caption say 22 currencies; the desc lists 21 codes (no CNH, NZD, SEK, DKK, NOK or PLN) and says "22 rows per view". Actual: 27 currencies, 26 rows per view. The engine docstring still says "Yahoo", "12×11" and "~22 pairs", and `fetch_tv_today` says "11 pairs" when it fetches 26. | app.js:7991, 6160, 4073; engine_fx.py:1-7, 193, 455 |
| L2 | LOW | **Duplicate `defaultSort` key in the tab def.** The first one is dead code. | app.js:4076 and 4085 |
| L3 | LOW | **The US-holiday gate drops real FX sessions** (`is_us_session`), 9–11 per year, e.g. 2026-09-07. | engine_fx.py:212 |
| L4 | LOW | **"vs board" is equal-weighted and double-counts pegs.** It includes the HKD peg, CNY and CNH, and DKK (tracks EUR). | USD 12M: 2.15 with them, 2.45 without. SGD 12M: 1.96 vs 2.27. |
| L5 | LOW | **INR crosses on FX_IDC are coarse.** INRNZD has only 33 distinct closes in 405 bars, and INRMYR/CNY/CHF sit 0.4–0.8% off the triangulated rate. So ATR on those INR rows is partly tick noise. INR/NOK has no symbol in either direction, so its ATR is null and its chart link is dead. | pairs-store vs triangulation comparison; scanner shows INRNOK and NOKINR absent |
| L6 | LOW | **The USD view is quoted against market convention for EUR, GBP, AUD and NZD** (USD/EUR 0.879 rather than EUR/USD 1.1376). The desc calls this the tradeable view, but a broker quotes the other way round. | fx.json rows |

## 3. Actionability audit — can the owner do anything with each element?

| Element | Question it answers | What it leaves unanswered |
|---|---|---|
| Board, 702 cells | "Which currency moved against which, over H?" | **No ranking.** You have to scan 27 rows to find the strongest and weakest. No sense of size: is +1.5% over 1M large *for this currency* (no z-score against its own history)? No "what changed since yesterday". No equity link. |
| "vs board" column | "Did X strengthen broadly?" | The column isn't sortable and isn't turned into a strength ranking or a USD-regime label. Pegs are double-counted (L4). |
| Numeraire chips | "How are SGD and INR doing against everything?" | No summary line such as "SGD is at its 52-week high against 9 of 26". No answer to "what does this do to my holdings?" |
| Pairs table, 20 columns | "Where is each pair against its range, trend and volatility?" | **No verdict and no shortlist.** 20 columns of descriptive statistics. The one measured finding (fade the strong side) isn't turned into a flag. No forward base rate (n, hit rate, fwd 20-day return, CI) for any state. Carry isn't ranked against volatility (carry ÷ vol). |
| Trend chip / z90 / 52w Pos | "Is it stretched?" | Contradictory guidance (M3). No alert when a pair crosses \|z\| ≥ 2 or makes a new 52-week extreme. |
| Δ1M/ATR, ATR % | "How far has it moved, in daily ranges?" | Stale (H3). The owner has no FX sleeve, so a stop size for trading the FX pair itself doesn't apply. |
| Carry / Carry 20d | "What does holding the pair earn?" | Stale (H3). The owner holds equities, not FX, so the question that matters is a different one: does a wide carry plus a stretched rate mean carry-unwind risk for his markets (USD/JPY in Aug 2024)? Nothing measures that. |

**Questions the face never answers** (all of these need the equity implication the owner profile requires):
1. **Home-currency drag on foreign holdings.** Worked example: SGD/INR is +7.25% YTD, at 92% of its 52-week range. A Nifty holding up 10% YTD in INR is up only 1.10 / 1.0725 − 1 = **+2.6% in SGD**. KRW is the reverse: SGD/KRW is −4.8% YTD, at 6% of its range, so Korean stocks held in SGD got roughly a +5% tailwind. The face shows the inputs but never does this calculation.
2. **Measured link between FX regime and equities**, e.g. forward 20- and 60-session returns for EM-Asia, India or Singapore indices, sectors or baskets when the dollar ("vs board") is in the top decile of 1M strength, with n, hit rate and CI.
3. **Exporter and importer tilt.** Examples: USD/INR near its 52-week high means a tailwind for India IT; a weak KRW or TWD helps Korean and Taiwanese exporters; JPY strength has hurt Nikkei exporters. None of this is measured, and there's no sector map.
4. **"What changed since yesterday":** trend flips, new 52-week extremes, \|z\| crossing 2, vs-board rank moves. No alerting.
5. **One verdict up top:** USD regime (strong / neutral / weak) + home-currency status + the top 3 moves that matter to his markets.

**What leading platforms offer that we don't** (pointers only; the benchmark lane has the detail):
- A ranked currency-strength view (Bloomberg WCRS, Finviz Forex performance, TradingView heatmap).
- Carry-to-vol ranking and forward-implied rates (Bloomberg FXFA, LSEG).
- CFTC positioning (COT) and central-bank meeting calendars (Investing.com, FXStreet).
- Implied vol and risk reversals (Bloomberg OVDV). We can't source these: TradingView carries no FX options.

## 4. Data already on disk for an insights layer

| Asset | Coverage / depth | Use | Caveats |
|---|---|---|---|
| `data/fx_series.parquet` | 27 ccy per USD, 1,650 sessions, 2020-02-25 → 2026-09-24. Up to 09-01 it is TV bars that match FX_IDC exactly. | Board, 20- and 60-day forward outcomes of FX states, USD regime | 68 missing weekdays (H1, L3). Backfill from `tv_ws_history.pull_daily(FX_IDC:*)` first; the probe shows TV serves every missing session. |
| `data/fx_pairs_ohlc.parquet` | 77 FX_IDC crosses, OHLC, 420 bars 2025-01-22 → 2026-09-01 | True-range ATR | Frozen (H3). INR crosses are coarse (L5). |
| `data/fx_yields.parquet` | 26 ccy, 2Y (1Y for MXN, MYR, IDR, NOK), 420 obs → 2026-09-01 | Carry | Frozen. No PKR. |
| `data/macro_history.parquet` TVC curves | 21 countries, 01Y–30Y, daily since 2016, current to 09-24/25 | **Live carry source for 16 of 25 carry currencies**, and 10 years of carry history for carry-regime base rates | Missing MX, BR, CN, TH, MY, ID, PH, VN, NZ. TW02Y spike (M1). |
| `data/macro_history.parquet` ECONOMICS | 545 series: current account, reserves, external debt, policy rate, CPI | Currency-vulnerability score (twin deficits, real rates) | Monthly or quarterly; watch the traps in memory `tv-economics-series-traps`. |
| `data/ohlcv.parquet` | 16,555 symbols, median start 2016-04, → 09-24 | Market and sector baskets (SG banks, India IT, KR/TW/JP exporters) for measured FX→equity base rates | 763 MB: load columns and symbols selectively. |
| `data/benchmarks.parquet` | SPY, QQQ, 11 SPDR sectors, ^GSPC, ^VIX since 2016-07 | USD regime → US sector response | |
| `data/macro_series.parquet` | 54 series since 2024-07: DXY, NIFTY + NSE sector indices, HSI, KS11, TWII, N225, HYG, GC, CL | Short-window checks of FX→index links | Only about 2 years deep. |
| `models/T-011/*` | Tool card, development and validation docs | Home for any new FX signal's validation record | The fade claim can't be reproduced (M3). |

## 5. Fix order for Phase 2 (owner approval needed; nothing edited in Phase 1)

1. **H1 + H2.** Make `fx_series` self-healing. Upsert the last ~10 FX_IDC daily bars for all 26 USD legs on every run (the same TV websocket pull as the 09-01 reseed). File each quote under the session it belongs to, not the wall-clock date. Drop the US-holiday gate for FX. Add a QA check that fails if any TV FX session is missing from the last 30.
2. **H3.** Add `fetch_fx_swing.py` (or read carry straight from `macro_history`) to the close run, with a spike/curve guard (M1). Stamp `swing_as_of` in fx.json and show its age in the column headers.
3. **Insights strip**, built on the fixed data: USD-regime verdict; the owner's home-currency drag on each market he trades (worked like §3.1); a ranked vs-board strength list; state changes since yesterday. Each claim should carry its measured n, hit rate, forward return and CI from `fx_series` × `ohlcv` baskets.
4. **Clean-up:** M3/M4 copy fixes, then L1–L6.
