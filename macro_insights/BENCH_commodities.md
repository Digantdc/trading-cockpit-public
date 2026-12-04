# BENCH — Commodities (🛢 face) vs the leading platforms
Lane: P1 benchmark (read-only on the project) · 2026-09-25 · probes + outputs in
`scratchpad/macro_insights_probe/commodities/` (probe_tv_symbols.*, probe2.*, probe_backadj.*, demo_*.json).
Reader: SG-based, SGD/INR base, trades US/India/Asia equities (70% value / 25% swing / 5% options), no commodity sleeve.
So every commodity insight has to end in an **equity action**: which sector, market or currency, and how much risk to take.

## 0. Bottom line
1. **The leaders turn commodity data into decisions in four ways.** (a) They compare today with the market's own
   history ("how unusual is this?"): the CME CVOL 2-year 0–100 index, the 3-year COT Index, Barchart's 100-session strength.
   (b) They rank a leaderboard: finviz performance bars, Bloomberg CRR/FMV. (c) They show the curve and how it moved:
   Barchart and Bloomberg CCRV. (d) They map commodities to equities, which only Bloomberg does (BI, SPLC, CPLY).
   Our face has only the ranked columns. It has no history, no percentiles, no equity link and no verdict.
2. **The "no history" limit can be removed.** The anonymous TV chart socket serves daily history for every one of our 11 roots
   back to 1979–1990. It also serves the 2nd-month contract (a curve history), **back-adjusted** continuous series,
   CBOE OVX/GVZ/VXSLV implied vol from 2007–2011, BCOM from 1991, CFTC COT managed-money data from 2006
   (legacy COT from 1986), and EIA weekly stock changes from 1982. §3 has the details. All of it is TV only and none is usage-billed.
3. **Our own history does not back up the textbook signals.** Cross-sectional carry and 12-1 momentum on 17 TV roots,
   1992–2026, earn +3.4%/yr and +4.2%/yr long-short, but both 95% CIs span zero, and both are negative after 2010.
   Gold managed-money crowding at the extremes shows no separation in forward returns (§5). **So the face should stay
   descriptive, measure what "unusual" means, and put its effort into the equity link, not into commodity trade calls.**
4. **The highest-value gap for this owner is the commodity → equity transmission table.** It would give measured betas of
   the sectors, markets and currencies he trades (NSE Energy/Metal/Auto/FMCG, USDINR, USDSGD, US energy/miners)
   to oil, copper and gold, together with how unusual today's move is. No retail leader offers this.

## 1. Baseline: what our 🛢 face does today (app.js tab def ~4002, `commoditiesTop` 4709; fetch_commodities.py)
11 roots (GC SI HG CL NG ZC ZS ZW KC SB CT). The row shows last price, Δ1D/1W/1M/3M/YTD (scanner Perf.*), and the curve state
(front, next1 and next2, picked by open interest), with basis % and annualised roll yield. A cross-check against TVC spot
applies a 2% gate. The summary is one pb-strip: "N of 11 backwardated · best/worst roll".
**It is a same-day scanner snapshot with no stored history.** There is no percentile, benchmark, vol, positioning,
inventory, seasonality or equity link. The 11 roots cover **55.9% of BCOM weight**. It misses Brent (10.3%), diesel/gas-oil/RBOB
(11.5%), LME base metals (8.1%), soy oil/meal (6.0%), livestock (4.3%) and cocoa (1.6%) (BCOM factsheet, 31 Aug 2026).

## 2. Platforms: what each shows and how it turns data into a decision
| Platform | What the segment view shows | Actionability pattern | Browsed? |
|---|---|---|---|
| **Barchart** Opinion / Seasonal / COT | Opinion page: an overall % Buy from 13 technical indicators (short/medium/long), with Strength (vs the past 100 sessions for futures) and 3-day Direction. It also shows a "Snapshot Opinion" for yesterday / last week / last month and pivot S/R levels. The Seasonal Returns page is a month × year grid with Average and % Positive rows. The COT page links disaggregated charts plus a "COT Index study" (commercial net vs its long-run range). A per-contract menu offers futures prices, spreads and "Trader's Cheat Sheet". | A single verdict number and a signal-vote table. Signal lists re-rank every 10 min. There is a track record only via a separate "P&L" view on the signal lists. The CL Dec-26 opinion read **16% → 96% → 72% Buy** across month/week/day (seen 2026-09-25), so the verdict churns. | yes |
| **CME Group** CVOL + research | 30-day implied-vol indices across asset classes, plus DnVar/UpVar/**Skew**/ATM/Convexity. Delayed/EOD data needs a login; history is licensed via DataMine, or real-time via MDP. CME research turns skew into a 2-year 0–100 "diffusion index" and reports 3-month forward returns: **contrarian for gold, silver, copper, WTI, ULSD, RBOB** (2007–23), trend-following for Treasuries/soy oil, no effect for grains. | Percentile vs own history, then a measured forward return **per market**, with sign differences stated. This is the best-practice pattern for us. | yes |
| **CME QuikStrike** | Free web tools: options OI heatmap by strike/expiry, vol term structure, Vol2Vol expected range. | "Where positioning sits" plus the expected ±range from implied vol. | no (search) |
| **finviz** futures | Horizontal ranked bars of performance across all futures (D/W/M/MTD/Q/HY/Y/YTD), filterable by Indices/Rates/Energy/Metals/Grains/Softs & Meats/Currencies. Also offers maps (treemap) and charts. 15-min delayed; real-time is Elite only. | A pure cross-asset leaderboard that shows who is moving. No verdict. | yes |
| **TradingView** futures markets + COT data | Futures market pages (Overview/Performance/Technicals) with a "Tech rating" (Strong buy…Sell) per contract. **COT data is published as symbols** (COT: legacy, COT2: disaggregated, COT3: TFF) with a Pine LibraryCOT and 4 built-in COT indicators. CME data is free at a 10-min delay. | Tech-rating vote (unmeasured). COT is raw data, not a signal. | yes |
| **Bloomberg** BCOM + terminal | BCOM: 25 contracts, production + liquidity weights with caps (≤33% per group, ≤15% per commodity), 5-day roll on business days 6–10. Factsheet shows sector weights and TR/ER by horizon. Terminal: CRR ranked returns, FMV index movers, CCRV forward curves, SEAG seasonality, CRCK crack spreads, CPLY playbook, **SPLC supply chain / BI industries** (the commodity → equity bridge). | Benchmark-relative ranking plus the curve plus an explicit equity link (supply chain, industry primers). | yes (PDFs) |
| **Investing.com** | "Commodities Futures Technical Analysis Summary" per timeframe (5m…monthly): Strong Sell…Strong Buy, from MA and indicator votes. | Vote-count verdict with no track record. | partly (page seen) |
| **CFTC COT** (source) | Weekly, as of Tuesday, released Friday. Disaggregated categories: producer/merchant, swap dealer, **managed money** (CTAs/CPOs/funds), other reportables. | Raw positions; interpretation left to third parties (Williams/Briese 3-yr COT Index). | yes |
| **Equity Clock** / **Seasonax** / **MRCI** | Seasonal average-year charts and monthly tables (EC). Screener ranked by win-rate / average / annualised return (Seasonax). "≥80% reliable" dated seasonal trades (MRCI). | Calendar window plus hit-rate. The windows are chosen in-sample, and none shows a CI or out-of-sample test. | EC yes; others search only |
| **EIA WPSR** | Weekly stocks by product and region vs the 5-year average/range, in CSV/JSON. | Surprise vs the normal range. | yes |
| **Factor research** (Erb-Harvey 2006, Gorton-Hayashi-Rouwenhorst 2013, Koijen et al. *Carry* 2018; GS/BCOM Roll Select, GSAM Carry Index) | Long backwardated/winners, short contangoed/losers. Returns are tied to low inventories. | A ranked long/short list from carry and momentum. | search only |
| **SentimenTrader** | Hedger-positioning indicators with a backtest engine (forward returns, win rates, drawdown). | Every signal ships with its own track-record table. | no (search) |

## 3. Data feasibility: probed on the TV anonymous chart socket (2026-09-25, `probe_tv_symbols.json`, `probe2.json`)
| Need | TV symbol(s) | Result | Verified against a published figure |
|---|---|---|---|
| Price history per root | `COMEX:GC1!` … `ICEUS:CT1!`, plus `ICEEUR:BRN1!`, `CBOT:ZL1!/ZM1!`, `ICEUS:CC1!`, `CME:LE1!/HE1!`, `COMEX:ALI1!` | 1979–1990 → today (ALI 2014+). **`NYMEX:RB1!`/`HO1!` returned nothing** → re-probe | scanner already cross-checks vs TVC spot (≤0.84%) |
| Curve history | `<root>2!` for every root | resolves, same depth. `CL7!`/`CL12!` do **not** resolve → deeper curve history must be archived nightly from the scanner | — |
| Investor (roll-inclusive) returns | resolve JSON `"backadjustment":"default"` | works anonymously. **Additive** (Panama) adjustment: 98% of daily diffs match the unadjusted series | — |
| Implied vol | `CBOE:OVX` (2007+), `CBOE:GVZ` (2008+), `CBOE:VXSLV` (2011+) | resolves | to do (CBOE close) |
| Broad benchmark | bare `BCOM` (`TVC:BCOM`, `SP:SPGSCI`, `TVC:CRB` fail) | 1991+ | **yes**: Aug-2026 return 7.05% vs factsheet BCOMTR 7.39%. The 0.34pp gap is about one month of T-bill income, so this is the **excess-return** BCOM |
| Positioning | `COT2:<cftc>_F_MMP_L` / `_MMP_S` (managed money long/short), `_F_OI`; legacy `COT:<cftc>_F_NCP_L` | weekly 2006-06-13 → 2026-09-15 (legacy 1986+). `COT:…_NCP_S` failed once → re-probe | to do (CFTC table) |
| Inventories | `ECONOMICS:USCOSC` (crude stock Δ), `USGSCH` (gasoline Δ), `USNGSC` (gas storage Δ) | 1982/1990/1994+, dated by week ending | **yes**: USCOSC −390k/−640k/+2,970k for w/e 09-04/11/18 = EIA levels 424,069→423,429→426,398 kb |
| Equity side | `macro_series.parquet` has NSE CNXENERGY/CNXMETAL/CNXAUTO/CNXFMCG, NIFTY, SPY, SMH, ^HSI, ^KS11 | present (only since 2024-07) → reseed deeper via tv_ws_history. **No US sector ETFs (XLE/XME/GDX) and no STI** → add | — |
CFTC codes used: gold 088691, WTI 067651, copper 085692, corn 002602, nat-gas 023651. Silver 084691, soybeans 005602,
wheat 001602, coffee 083731, sugar 080732, cotton 033661 still need re-probing.

## 4. Feature matrix
Value = to THIS owner (1–5). Feas = replicable under house rules with TV/IBKR only (1–5).
| # | Feature | Leaders that have it | Value | Replicable? / data needed | Feas |
|---|---|---|---|---|---|
| F1 | **"How unusual is today" ladder** per row: 1M move z-score, curve basis percentile, implied-vol percentile, COT crowding percentile, each vs 5y and full history | CME CVOL diffusion index, COT Index, Barchart strength | 5 | Yes: `1!/2!` + OVX/GVZ + COT2 histories (§3) | 5 |
| F2 | **Commodity → equity transmission table**: rolling betas and hit rates of the sectors/markets/FX he trades to oil, copper, gold and ags, plus "today's move implies X for sector Y" | Bloomberg SPLC/BI/CPLY only | 5 | Yes: TV history for NSE sector indices, XLE/XME/GDX/ITB, USDINR/USDSGD, STI (add the missing ones). Needs the measured n/CI | 4 |
| F3 | **Implied-vol regime → risk sizing**: OVX/GVZ percentile, the 1-month 1-σ range ("options price ±$14.6 on CL"), with vol expensive/cheap flagged for the options sleeve | CME CVOL, QuikStrike Vol2Vol | 4 | Yes for level. **Skew no** (needs CVOL = licensed, or IBKR option chains under the 100-request cap) | 5 |
| F4 | **Cross-asset ratio gauges**: copper/gold (growth vs fear), gold/silver, Brent–WTI, oil in INR and SGD | Bloomberg, widely charted | 4 | Yes: TV history + fx_series | 5 |
| F5 | **Benchmark-relative leaderboard**: rank the rows by horizon vs BCOM, plus sector sub-totals | finviz perf bars, Bloomberg CRR/FMV, TV Performance tab | 3 | Yes: bare `BCOM` verified | 5 |
| F6 | **Positioning crowding (COT managed-money net % OI, 3y percentile)** shown with its *measured* forward base rate | Barchart COT Index, CFTC, SentimenTrader, TV COT | 3 | Yes: COT2 MMP_L/S (2006+). Needs CFTC tie-out | 5 |
| F7 | **Coverage to ~80% of BCOM**: add Brent, soy oil/meal, cocoa, live cattle/hogs (78.1%), COMEX aluminium (81.6%), RBOB/ULSD (88.2% if re-probe succeeds) | Barchart, BCOM | 3 | Yes: symbols resolve (§3) | 5 |
| F8 | **Curve depth and shift**: full dated curve today vs 1w/1m ago; backwardation-depth percentile since 1983 | Barchart forward curve, Bloomberg CCRV | 3 | Partly: today's curve from the scanner; the shift needs a nightly curve archive (start now); depth history only `1!/2!` | 4 |
| F9 | **Inventory surprise** (EIA crude/gasoline/gas Δ vs the same week's 5y average) → oil/gas equities | EIA, Bloomberg | 3 | Yes: TV ECONOMICS verified vs EIA. Levels via anchored cumsum or a level symbol (to probe) | 4 |
| F10 | **"Changed since last visit" / regime-crossing flags** (curve flips, vol percentile crosses 90, COT extreme) | Barchart alerts, TV alerts, Bloomberg | 4 | Yes as a derived feed row. Push alerts are out of scope | 3 |
| F11 | **Seasonality table** (month × year, % positive, mean ± CI, n) with a multiple-testing warning | Barchart, Equity Clock, Seasonax, MRCI, Bloomberg SEAG | 2 | Yes: 1979+ history | 5 |
| F12 | **Carry + momentum rank** (cross-sectional) | GS curve/backwardation strategies, BCOM Roll Select, academic | 2 | Yes, but the demo **fails a 95% CI** on 17 roots → show as DESCRIPTIVE only | 5 |

## 5. Feasibility demos: can our own history produce n / hit rate / CI? (not validated findings)
- **WTI curve state → next quarter** (back-adjusted CL1!, quarterly non-overlapping, 1991–2026). Backwardated: +1.96%,
  n=66, CI [−3.4, +7.4], 56% up. Contango: −0.46%, n=76, CI [−7.2, +6.3], 57% up. The direction fits the storage theory, but the CIs
  overlap almost completely. CL has been in backwardation on 50.8% of sessions since 1983. **Today: −3.97% (CL2 below CL1).**
- **Gold managed-money crowding** (COT2 MMP_L−MMP_S as % of OI, 156-wk percentile; 13-wk forward GC1!, non-overlapping, 2008+).
  ≥80th percentile: +2.05%, n=16, CI [−1.9, +6.0]. ≤20th: +2.66%, n=16, CI [−1.3, +6.6]. All: +2.35%, n=73. **There is no separation
  between crowded and washed-out readings.** Today: net 32.5% of OI, 67th percentile.
- **Cross-sectional carry / 12-1 momentum, 17 roots, monthly L/S tertiles 1992–2026** (`demo_xs_carry_mom.json`). Carry: +3.35%/yr,
  CI [−3.6, +10.3], Sharpe 0.16; post-2010 −3.09%/yr. Momentum: +4.16%/yr, CI [−3.2, +11.5], Sharpe 0.19; post-2010 −0.81%/yr.
  Caveat: the 1!/2! carry signal is contaminated by seasonal curves (NG, ags, livestock); the literature uses 12-month spreads.
- **Implied vol today:** OVX 54.45 = 89.7th percentile since 2007 (87.0th over 5y). GVZ 22.58 = 80th. VXSLV 37.8 = 75th.
  *Worked example:* OVX 54.45 means options price a 54.45% annualised move. One month is 54.45/√12 ≈ 15.7%, so on CL at $93
  that is a 1-σ range of about ±$14.6 over the next month.
Takeaway for design: every "signal" row must show its own measured n/CI. Rows that fail (carry, momentum, COT) are labelled
DESCRIPTIVE, **not dropped**. They still describe the physical market that drives the equities.

## 6. Ranked build list (value × feasibility; ties broken by value)
| Rank | Feature | V×F | Why first / what it replaces |
|---|---|---|---|
| 1 | F1 "How unusual is today" ladder | 25 | It is the CME/COT-Index pattern on our own data. It also powers the verdict line ("Oil vol at the 90th percentile, curve in steep backwardation") |
| 2 | F2 Commodity → equity transmission table | 20 | It turns every commodity move into "what this means for NSE Energy/Metal, USDINR, XLE…". This is the owner's real use |
| 3 | F3 Implied-vol regime → sizing and the options sleeve | 20 | 1-σ range in plain money terms; flags vol expensive or cheap for the 5% sleeve |
| 4 | F4 Cross-asset ratios (Cu/Au, Au/Ag, Brent–WTI, oil in INR/SGD) | 20 | Growth-vs-fear regime input for the 25% swing sleeve; oil-in-INR is the India import-bill lens |
| 5 | F5 Benchmark-relative leaderboard vs BCOM | 15 | Replaces unranked Δ columns; a two-line change once `BCOM` is fetched |
| 6 | F6 COT crowding with its measured base rate | 15 | Honest version of the most-sold retail signal (demo: no gold edge) |
| 7 | F7 Coverage to ~80–88% of BCOM | 15 | Brent is the benchmark Asia actually pays; its absence is the biggest coverage hole |
| 8 | F8 Curve shift + depth percentile | 12 | Start the nightly curve archive now; the history compounds |
| 9 | F9 Inventory surprise | 12 | Oil only at first; verified series |
| 10 | F10 Changed-since-last-visit flags | 12 | Feeds the Home verdict; cheap once F1 exists |
| 11 | F11 Seasonality with CI | 10 | Only with n, CI and a multiple-testing note; low priority |
| 12 | F12 Carry/momentum rank | 10 | DESCRIPTIVE context (the existing roll-yield column), never labelled a signal |
Separation advice (for SPEC): 🛢 could leave Macro as its own "Commodities" tab only if F2 ships. Without the equity bridge it is
a Macro context face. F1/F3/F4 give ~4 verdict inputs that Home and Macro Gauges can share.

## 7. Equity-transmission hypotheses to MEASURE (not claims; each needs a beta, n and CI from our panel)
Oil ↑ → USDINR ↑ (India imports most of its crude) and NSE CNXENERGY mixed (upstream vs refiners/OMCs), while paints, aviation and
autos come under cost pressure. Oil ↑ → US XLE ↑ with a lag vs CL. Copper ↑ → NSE CNXMETAL, US XME, and KOSPI/Taiwan cyclicals.
Gold ↑ with real yields ↓ → GDX; gold in INR for Indian jewellers. Ags/sugar/palm → Indian FMCG margins and SG agri names.
Each row should show the correlation or beta since 2010 and the hit rate of the "same-direction month", and state that the result is
DESCRIPTIVE when the CI spans zero.

## 8. Anti-patterns: what the leaders do that this owner should NOT copy
1. **Unmeasured composite technical votes as a verdict.** Barchart Opinion (a 13-indicator average), Investing.com and TradingView
   "Strong Buy" tech ratings. There is no forward track record on the page, and the verdict churns (CL Dec-26: 16% → 96% → 72%
   Buy in a month). Our verdict must come from measured base rates, not an indicator vote.
2. **Price forecasts, targets and consensus paths.** Bank outlook price targets (e.g. the GS Commodities Outlook), Bloomberg CPF/EEO
   consensus, "fair value" oil prices. They break the no-fair-value/consensus rule and cannot be checked from our own data.
3. **Textbook signals presented without their CI.** "COT extreme = reversal", "seasonal buy on Dec 24, sell Aug 21 (9 of 10 years)"
   and "carry pays" all come as ungraded rules. The seasonal windows are chosen in-sample, and our demos show COT crowding
   and carry/momentum do not clear a 95% CI on TV data. Show them with n and CI, or label them DESCRIPTIVE.
(Also avoid: full-colour treemaps. The owner reverted the wall-of-colour heat map; keep the subtle red/green.)

## 9. Open items for the DESIGN / feasibility lanes
Re-probe `NYMEX:RB1!/HO1!`, `COT:…_NCP_S`, the remaining CFTC codes, and an EIA stock-*level* symbol. Tie one COT2 value to the
CFTC table and one OVX close to CBOE. Decide the seasonal-carry fix (12-month spread or de-seasonalised basis). Reseed
macro_series equity series deeper than 2024-07 and add XLE/XME/GDX, STI and USDSGD for F2. Start a nightly full-curve archive.

## Sources
Barchart Opinion https://www.barchart.com/futures/quotes/CLZ26/opinion · Seasonal https://www.barchart.com/futures/quotes/CLZ26/seasonality-chart ·
COT https://www.barchart.com/futures/commitment-of-traders · Signals help https://www.barchart.com/education/technical-indicators/trend-seeker
CME CVOL https://www.cmegroup.com/market-data/cme-group-benchmark-administration/cme-group-volatility-indexes.html ·
CVOL skew research https://www.cmegroup.com/insights/economic-research/2023/is-cvol-skew-a-leading-indicator-of-price-trends-in-commodities-bonds-and-currency-markets.html ·
QuikStrike https://www.cmegroup.com/tools-information/quikstrike.html
finviz https://finviz.com/futures_performance · TradingView futures https://www.tradingview.com/markets/futures/quotes-energy/ ·
TV COT https://www.tradingview.com/blog/en/commitments-of-traders-reports-on-tradingview-29284/ · https://www.tradingview.com/script/ysFf2OTq-LibraryCOT/ ·
COT2 symbol example https://www.tradingview.com/symbols/COT2-033661_F_MMP_S_OTHER/minds/
BCOM factsheet https://assets.bbhub.io/professional/sites/27/BCOM.pdf · Bloomberg commodities-for-equities functions
https://umanitoba.ca/asper/sites/asper/files/2021-08/Commodities%20for%20equities%20cheat%20sheet.pdf
Investing.com https://www.investing.com/technical/commodities-technical-summary · CFTC notes
https://www.cftc.gov/MarketReports/CommitmentsofTraders/DisaggregatedExplanatoryNotes/index.htm
Equity Clock https://charts.equityclock.com/crude-oil-futures-cl-seasonal-chart · Seasonax https://www.seasonax.com/seasonality-screener/ · MRCI https://www.mrci.com/web/index.php
EIA WPSR https://www.eia.gov/petroleum/supply/weekly/ · EIA stocks https://www.eia.gov/dnav/pet/pet_stoc_wstk_dcu_nus_w.htm
Erb-Harvey https://www.nber.org/system/files/working_papers/w11222/w11222.pdf · Gorton-Hayashi-Rouwenhorst https://www.nber.org/papers/w13249 ·
Koijen et al. Carry https://www.nber.org/papers/w19325 · GS curve/backwardation strategies
https://www.goldmansachs.com/what-we-do/FICC-and-equities/products-and-business-groups/products/index-methodologies-docs/gs-commodity-enhanced-curve-strategy.pdf ·
SentimenTrader https://sentimentrader.com/education/sentiment-indicator/gold-hedgers-position
