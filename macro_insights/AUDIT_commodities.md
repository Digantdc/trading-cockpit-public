# Macro tab / Commodities face (🛢) — Phase 1 audit

Date: 2026-09-25 (SGT). Scope: read-only audit of the face, the feed and the pipeline behind it.
Probes (TradingView only: the anonymous scanner and the websocket via `pipeline/tv_ws_history.py --tickers … --out`)
live in `<scratchpad>/macro_insights_probe/` (`probe_cont.py/json`, `futs_hist.parquet`, `baserate_demo.py`).
No project file was edited except this document.

## 0. Verdict in plain English

The face is a well-labelled futures price board with one unusual column, the TERM STRUCTURE.
Term structure means the shape of the futures curve: CONTANGO when later contracts cost more than the
front one, BACKWARDATION when they cost less. Today it cannot be trusted as a signal, and even where it
is right the owner cannot act on it:

1. **The numbers are partly wrong.** During US summer time (EDT), the CME metal and energy rows show
   the first ~36 minutes of the NEXT Globex session, not the settled close. During a contract roll, the
   price and the curve on one row come from different contracts. Gold and silver curve readings flip on
   illiquid one-month contracts.
2. **It has no memory.** It is one snapshot, overwritten daily. That leaves no base rate, nothing on
   what changed since yesterday, no record of when a curve flipped, and no alerts.
3. **It has no equity bridge.** The owner has no commodity sleeve, and nothing on the face says which
   sector, market, currency or stock a move matters for.

The raw material to fix all three is already reachable. The TradingView websocket serves `1!`/`2!`
continuous history back to 1998. The scanner serves dated contracts with real expiry dates. The equity
bar store covers 16,555 symbols from 2016.

## 1. Inventory: what the face shows and where each number comes from

Route: `#macro/commodities` → tab `commodities` (`web/app.js:4002-4039`). Verdict strip `commoditiesTop()`
(`app.js:4709-4730`). The loader lifts `term.*` into flat fields (`app.js:13910-13920`). Face blurb:
`app.js:7993`. There is no horizon selector, by design (`app.js:8045-8048`).

| Element | Shows | Source symbol (TradingView) | Pipeline (`pipeline/fetch_commodities.py`) | Feed field (`web/data/commodities.json`) | Renderer |
|---|---|---|---|---|---|
| Verdict strip | "N of 11 in backwardation · best roll X · worst roll Y", plus the cross-check line | derived | `cross_check()` :315 | `rows[].term.state/roll_yield_annualized_pct`, `cross_check[]` | `commoditiesTop` :4709 |
| Commodity | label + exchange | `ROOTS` table :115-127 | `build_row` :267 | `label`, `exchange` | col `label` :4012 |
| Last | price + unit | `<EXCH>:<ROOT>1!` continuous | `fetch_continuous` :173, `build_row` :276 | `price`, `unit` | col `price` :4015 |
| Δ1D | % | `1!` scanner `change` | :277 | `chg_1d` | heat [0,1.5] |
| Δ1W / Δ1M / Δ3M / YTD | % | `1!` `Perf.W/1M/3M/YTD` | :278-282 | `chg_1w/1m/3m/ytd` (also `chg_6m`, never shown) | heat [0,3/6/10/15] |
| Curve (chip) | Contango / Backwardation | dated contracts (`GCZ2026` …) | `fetch_dated` :187, `find_front` :204 (max open interest), `next_months` :229, `roll_calc` :255 | `term.state` → `curve_state` | col :4023 |
| Roll / yr | % a year | front vs next1 dated | `roll_calc` :261 `(front/next1−1)×12/months` | `term.roll_yield_annualized_pct` → `roll_yield` | heat [0,10] |
| Open Int | contracts | **`1!` row**, not the front dated contract | :283 | `open_interest` | col :4036 |
| (feed only) | basis %, front/next1/next2 contract, close and OI; currency; 3-symbol cross-check | TVC:GOLD, TVC:SILVER, FX:USOIL | `cross_check` | `term.basis_pct`, `term.front/next1/next2`, `currency`, `cross_check` | not rendered |

- **Universe:** 11 roots. Metals: GC, SI, HG (COMEX). Energy: CL, NG (NYMEX). Grains: ZC, ZS, ZW (CBOT). Softs: KC, SB, CT (ICEUS). There is no Brent, no PGMs (platinum-group metals), no aluminium, iron ore, uranium or lithium, and no cattle or hogs.
- **Cadence:** one fetch a day in `run_close_refresh.sh:158` (launchd `com.digant.sp500dashboard.close`, 06:15 SGT Tue–Sat). The file mtime is 06:36 SGT. `run_all.sh:121` still carries the step, but that 22:30 nightly was retired (`run_close_refresh.sh:155`).
- **History depth:** none. `guarded_write_json` (:360) overwrites the snapshot and only refuses a file that shrinks. `as_of` is the FETCH date (2026-09-25 for the US 09-24 session). It is exempted from the freshness reference by `SESSION_REF_EXEMPT` (`app.js:12934`) and `REF_EXEMPT` (`pipeline/run_status.py:122`).
- **QA:** `pipeline/qa_checks.py:181-184` has a snapshot family with req_cols `root, label, group, price, open_interest` plus a null-rate drift check. Nothing checks `term.*`.
- **Home:** `build_home.py` does not read this feed, so commodities never reach the Home verdict.
- **Gauges face overlap:** `engine_macro.py:57-59` builds CL (`NYMEX:CL1!`), GOLD (`COMEX:GC1!`) and DXY rows from `data/macro_series.parquet` (`CL=F`/`GC=F`, 2024-07-01→2026-09-24, 571 rows each). Those rows carry richer stats than this face (rv20, z90, RSI14, vs50d/vs200d, 52-week range, trend, spark). They cover only 2 commodities, and DXY is filed under "Commodity" (`engine_macro.py:59`).

## 2. Data-quality and freshness audit (measured on the actual files)

Feed state: 11/11 rows, **0 nulls in any column**, all 11 roots resolved front, next1 and next2 contracts.
The cross-check passes: GC +0.84% vs TVC spot (expected carry), SI +0.68%, CL −0.09% vs FX:USOIL.
I checked the file against TradingView's own daily bars, pulled through the websocket on 2026-09-25 00:10 ET.

| # | Sev | Defect | Evidence |
|---|---|---|---|
| D1 | HIGH | **CME metals and energy show next-session Globex prints, not the settled close (EDT months).** The 06:15 run fetches at ~18:36 ET, and Globex reopened at 18:00 ET, so `price` and `chg_1d` for GC, SI, HG, CL and NG cover ~36 minutes of 09-25 trading. CBOT grains and ICE softs are shut at that hour and match the settle exactly. | CL: feed 94.29 (Δ1D −0.34%) vs 09-24 settle 94.61. The real session move was **+2.66%**. NG: feed 3.168 (**−3.91%**) vs settle 3.297, when the real move was **+9.06%**. GC: feed 4306.5 (+0.20%) vs settle 4298.0, real −0.47%. HG −0.25%, SI +0.27%. Every one equals `price/settle−1` exactly. ZC 527.5 = settle; SB 17.59 vs 17.58. `run_close_refresh.sh:17-19` claims "Every bar this run writes is a true close", which is false for Globex in EDT. In EST, 06:15 SGT is 17:15 ET, inside the 17:00-18:00 maintenance halt, so the rows are clean then. Saturday-SGT runs are clean too. The same prints are written into `macro_series` (`CL=F` 09-24 = 94.27, `GC=F` = 4306.5), so the Gauges history is contaminated as well. |
| D2 | HIGH | **One row mixes two contracts during every roll window.** Price, Δ, momentum and OI come from TradingView's `1!`, which rolls at EXPIRY. The curve comes from the max-OI dated contract, which rolls at the OI crossover. | Today, NG1! = NGV2026 (expires 2026-09-28, OI 24k) while the curve uses NGX2026 (OI 451k). SB1! = SBV2026 (expires 09-30, OI 85k) while the curve uses SBH2027 (OI 599k). The SB chip reads **Backwardation +17.9%/yr** (Mar→May), yet the Oct price on the same row rolls into Mar at **+5.9% contango**. The `find_front` WARN (`fetch_commodities.py:219-225`) fired on **30 log lines across 11 consecutive runs**: SB from 09-09, NG from 09-10, CL from 09-11 to 09-17 (`data/cron_close.log:16149…36715`). Nothing escalated it (see D10). |
| D3 | HIGH | **Δ1W/1M/3M/YTD include roll gaps.** The scanner `Perf.*` on `1!` is unadjusted, so in backwardation every roll prints as a fake fall, and in contango as a fake rise. | CL, as_of 09-23 run: Δ1W **−15.03%** = 89.63 (CLX) / 105.39 (CLV a week earlier). The same-contract CLX move over that week was 100.38→89.63 = **−10.7%**, so about 4 points is the V→X roll gap. The Gauges face inherits the same gaps through `CL=F`/`GC=F`. |
| D4 | HIGH | **Gold, silver and copper curve readings are noise.** `next_months` (:229-240) takes the first later month with OI > 0, which for GC and SI is an illiquid serial month (GCF2027: OI 576, volume 4; SIF2027: OI 288). A ×12 annualisation then magnifies stale quotes. | GC roll/yr over the last 14 runs: −5.26, −16.34, −10.42, **+4.13 (Backwardation)**, −5.31, −12.46, −4.55, −29.08, −10.32, −5.43, −9.46, **+1.23 (Backwardation)**, −1.16, −3.11. SI flipped to Backwardation on 09-16 and HG on 09-22. Gold's carry should sit near minus the short rate (about −4 to −5%/yr). Measured from the liquid GCG2027 today it is **−5.3%/yr**, against the feed's −3.11%. |
| D5 | MED | **Seasonal spreads annualised as carry.** NG Nov→Dec is the winter premium, not a yearly cost, yet `×12` turns it into the strip's headline "worst roll Natural Gas **−111%/yr**" (it was −169%/yr on 09-11). CL's +48.9%/yr comes from a 3.9% one-month spread. `basis_pct`, the honest number, is in the feed but not rendered. | `fetch_commodities.py:261`, `app.js:4715-4723`. The fix is to compare seasonal roots 12 months apart (NGX26 vs NGX27) and show basis alongside. |
| D6 | MED | **`expiration` was wrongly declared broken.** It is a YYYYMMDD integer (20260928) that was read as Unix seconds, and `utcfromtimestamp(20260928)` = 1970-08-23 12:02, which is exactly the "placeholder" the docstring reports. Real expiries are available, which would give days-to-expiry, roll-window flags and day-count annualisation. | Probe `probe_cont.json`: NGV2026 20260928, SBV2026 20260930, GCZ2026 20261229. Wrong claim at `fetch_commodities.py:38-45, 397` and `state/LANE_W5_I.md:6`. |
| D7 | MED | **Open Int shows the wrong contract.** The column shows the `1!` row's OI, but its tooltip says it is the field used to identify the front month (`app.js:4036`). | NG shows 26,447 against a front of 440,374. SB shows 84,761 against 599,139. |
| D8 | MED | **The same-named column disagrees across faces.** Gauges Δ1D is computed from `macro_series`, which has missing session rows in September (09-07, 09-10, 09-14, 09-21, 09-23), so its "1D" can span two sessions. | CL Δ1D: Commodities **−0.34%**, Gauges **+5.18%** (09-22→09-24), true settle-to-settle **+2.66%**. GOLD Δ1D: +0.20% / −2.14% / −0.47%. This breaks the cross-tab alignment rule. |
| D9 | MED | **The strip text is hard-coded reassurance.** It prints "inside the platform's 2% gate" whatever `within_gate` says (`app.js:4726-4728`). It also says "10-minute delayed" (:4729), and the Last tooltip says "Front-month settlement" (:4015). Neither is true: CME rows are next-session prints (D1), ICE and CBOT rows are settled, and NG/SB are not the curve's front (D2). | |
| D10 | MED | **Persistent pipeline WARNs are invisible.** QA req_cols have no `term.*`, and the front-month mismatch WARN is only a `print`. | `qa_checks.py:181-184`, D2 log lines. |
| D11 | LOW | The cross-check covers 3 of 11 roots (no ags, softs, NG or HG), and its note hard-codes "COMEX Dec future" (`fetch_commodities.py:338-340`), which will be false after the December roll. | |
| D12 | LOW | Fetched but never shown: `chg_6m`, `basis_pct`, the next1/next2 contract names and months, and `currency`. The reader cannot see WHICH months the chip compares (SB's Mar→May against an Oct price). | |
| D13 | LOW | Heat scales are fixed per column, not scaled to each commodity's volatility. A ±1.5% day is routine for NG and rare for gold, so the colour says nothing about unusualness. | `app.js:4020-4022` |
| D14 | LOW | Annualisation counts whole calendar months (`months_between` :243), not days to expiry. `as_of` is the fetch date, and no row carries a price timestamp. DXY is filed as a "Commodity" on Gauges. | |

What I could not verify: the next1/next2 closes at fetch time (thin serial months re-quote between calls),
the OI figures beyond spot checks (KC1! 80,370 and SB1! 84,761 match live), and anything outside
TradingView's own data. That is by design, since no second vendor is allowed.

## 3. Actionability audit: can the owner DO anything with each element?

The intended reader holds equities only, so every element is judged by one
test: does it change a position, a sector tilt, a currency hedge or a risk size?

| Element | Question it answers | What it leaves unanswered |
|---|---|---|
| Verdict strip | "How many curves pay a long futures holder, and which pays best or worst?" This is a carry question for someone who holds futures, which the owner does not. | No verdict for equities, no ranked shortlist, nothing on what changed since yesterday, no base rate. The headline is driven by ×12 seasonality (D5) and noise (D4). |
| Last | The price level. | Whether the level is unusual: no 52-week or 5-year percentile, no z-score, no distance from the 200-day. Gauges has these, but only for CL and gold. |
| Δ1D…YTD | The raw % move. | Whether the move is unusual for that commodity (not scaled to volatility, D13). The figures are contaminated by D1 and D3. There is no ranking, and no read-through to the stocks or markets exposed. |
| Curve chip | Contango or backwardation today. | How long the curve has been in this state, and whether it just flipped. How often a flip matters: what XLE, NIFTY ENERGY or oil importers did after CL moved into backwardation, with n, hit rate and CI. Whether the move is a real flip or noise (D4). |
| Roll / yr | The carry to a futures holder. | Nothing for an equity holder unless it is recast as a supply-tightness gauge (deep backwardation = tight physical market), with its history and percentile. |
| Open Int | Contract depth. | Nothing for the owner, and no change in OI or positioning. CFTC COT is free public data but not wired. |
| Missing entirely | | **An equity map from commodity to sectors, markets, currencies and names** (e.g. oil feeds XLE and ONGC/Reliance, and hurts Indian OMCs (oil marketing companies such as IOC and BPCL), paints and airlines, INR and Korea/Japan importers; copper feeds FCX, SCCO, Hindalco and NIFTY METAL; gold feeds miners). Also: cross-commodity ratios (copper/gold as a growth gauge, oil/gold); an inflation and terms-of-trade link to INR and SGD, the owner's base currencies; flip and extreme alerts; the Brent–WTI spread; Brent itself; the metals behind the AI/power theme (aluminium, uranium, lithium); a portfolio-exposure view (which of HIS holdings or watchlists are commodity-sensitive). |

**Bottom line:** no element gives the owner a decision today. The one distinctive column (the curve) is
the least reliable one, and it is framed for a futures holder rather than an equity holder.

## 4. Data assets for an insights layer (on disk or TradingView-reachable)

| Asset | Where | Depth / coverage | Use | Caveat |
|---|---|---|---|---|
| Continuous futures daily OHLCV | TradingView websocket (`tv_ws_history.py --tickers … --bars N --out`), not stored yet | **Measured:** CL1!, CL2!, GC1!, HG1!, NG1!, ZC1!, SB1! and TVC:GOLD returned 7,000 bars each, back to **1998-10/11** (7,000 was the cap requested; more is likely available) | 28-year history of level, momentum, volatility and percentile. The `1!`/`2!` spread reconstructs curve-state history, which gives flip base rates. | Unadjusted, so roll gaps must be removed first (D3). The `2!` roll can lag `1!`. |
| Dated contracts with real expiry, OI and volume | Scanner `futures/scan` (already called daily) | Full live curve per root (NG alone lists 200+ rows) | A 12-month curve snapshot stored daily, days-to-expiry, a seasonal-clean 12-month spread, liquidity-filtered next month | Snapshot only, so the history has to be accumulated from now on. |
| `macro_series.parquet` CL=F / GC=F | `data/` | 2024-07-01→2026-09-24, 571 rows, 5 missing September sessions | Only for what Gauges already shows | Next-session contamination (D1) and roll gaps. **Do not use for base rates.** |
| Equity bars `ohlcv.parquet` | `data/` (763 MB) | 16,555 symbols, 2016-07-06→2026-09-24, ~2,570 bars each. Includes XOM, CVX, COP, OXY, SLB, FCX, SCCO, NEM, AA, CCJ, LIN, ADM, BG, MOS, NTR, CF, DE, DAL, UAL, KO, HSY, SBUX, TSN | Commodity→equity betas, forward-return base rates, "stocks most exposed to today's move" | No ETFs (GLD, USO, XME, GDX absent). |
| `benchmarks.parquet` | `data/` | SPY, QQQ, 11 sector SPDRs (incl. XLE, XLB), ^VIX, ^GSPC, 2016-07→ (2,570 rows) | Sector excess-return base rates (XLE−SPY, XLB−SPY) | |
| India indices | `macro_series` (NSE:CNXMETAL, CNXENERGY, NIFTY …) | 2024-07→ (556 rows). Deeper history via the websocket | India read-through (metals, energy, OMC/paint proxies) | Short history on disk. |
| FX `fx_series.parquet` | `data/` | 27 currencies, 2020-02-25→2026-09-24 (1,650 rows): AUD, CAD, NOK, BRL, MXN (commodity FX) and INR, SGD (owner's base currencies) | Oil→INR and commodity→FX links for currency-exposure notes | 6.5-year history. |
| `macro_history.parquet` | `data/` | 677 symbols incl. ECONOMICS CPI and rates (e.g. USIRYY, INGDP…), from 1997 | Inflation and terms-of-trade context | Monthly or quarterly. |
| Existing house machinery | `common.guarded_to_parquet`, the `qa_checks` family registry, `run_status` | | A new `commodities_history.parquet` plus QA rows, following house patterns | |

**Feasibility probe (not a finding to ship).** I bucketed CL curve state, measured by the
`CL2!/CL1!−1` spread with a ±0.5% band, against XLE's 63-session forward return in excess of SPY,
2016-07→2026. The result shows **no edge**:

| CL curve state | n (overlapping windows) | Hit rate | n (non-overlapping) |
|---|---|---|---|
| Backwardation | 830 | 41% | 14 |
| Contango | 484 | 41% | 8 |
| Flat | 1,192 | 36% | 18 |

Mean excess return by bucket is +1.0%, −1.5% and −0.9% on the overlapping windows, and it changes
sign on the non-overlapping samples. The textbook claim "backwardation = tight market = energy
equities outperform" is therefore **not** supported at that horizon in our own history. That is
exactly why the insights layer must show measured base rates rather than rules of thumb. The roll-day
artefacts were not cleaned (`baserate_demo.py`), so treat this as a feasibility check, not a verdict.

## 5. Pointers for Phase 2 (for the synthesis lane; nothing implemented)

1. **Fix the data before adding insights.**
   - D1: fetch the CME rows from the settle. Either take the websocket daily-bar close for the session,
     or schedule the fetch inside the 17:00–18:00 ET halt.
   - D2 and D6: pick the front by real expiry plus an OI/volume floor, and take price, Δ and OI from
     that same contract.
   - D3: back-adjust, or compute returns from the dated front contract.
   - D4: require a liquidity floor on the next month.
   - D5: compare seasonal roots 12 months apart, and render `basis_pct`.
   - Wire D10 into QA.
2. **Start a history store now** (daily curve snapshot plus a websocket backfill of `1!`/`2!` from 1998),
   because the curve base rates cannot exist without it.
3. **Recast the face for an equity holder.** Lead with a verdict and a ranked "what matters for your
   book" list: each commodity's unusual move (z-score, percentile), its equity/market/FX read-through
   with measured betas and forward base rates (n, hit, CI), and flips and extremes flagged since
   yesterday. That covers copper/gold and oil→INR, among others. The futures-holder carry detail moves
   into a drill-down.
