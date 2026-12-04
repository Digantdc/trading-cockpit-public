# BENCH: ₿ Crypto face vs the leading crypto-data platforms (2026-09-25)

This is a Phase 1 benchmark lane. It did not change the project. Probes and raw outputs are in
`scratchpad/macro_insights_probe/crypto/`: `ss.py` (symbol search), `probe_ws.py`, `ws1/ws2.parquet`,
`baserates.py`, `baserates2.py`, `baserates_out.txt` and `SYMBOLS_confirmed.txt`.

**Reader.** Based in Singapore, with SGD and INR as base currencies. Trades US, India and Asia equities. The book is
70% value (held 3–6 months or more), 25% momentum swing and 5% options. **He holds no crypto.** So every crypto reading
has to end in an equity action: which names are exposed, how big the gap risk is, or how to size.
Crypto-linked names he already tracks: WL_06 has IREN, CORZ, MARA, RIOT and CLSK (bitcoin miners that now also host
AI data centres), plus CRWV and NBIS. SOFI is on the cockpit list.

## 1. Verdict (read this first)

**Every leader does two jobs we don't: (a) it says how unusual today's reading is versus history, and (b) it
splits crypto into readable parts: leverage, fund flows, holder cost basis and breadth.** Today our face is a
snapshot of 150 coin rows, a cap-weighted composite and BTC dominance. It has no history, no percentiles, no verdict,
and nothing that links a reading to the equities he trades. TradingView (TV) serves almost everything the leaders
use, going back to 2013–2021, through our own `tv_ws_history.py` socket. That includes Glassnode, Coin Metrics,
Deribit, CME, CFTC COT and Binance/OKX/Bybit open interest. So the gap is design, not data.

Key findings
1. **The leaders' data is on TV.** Examples: spot-ETF flows (`GLASSNODE:BTC_TOTAL_USSPOTETFFLOWSUSD`, from 2024-01),
   realized cap (`COINMETRICS:BTC_MARKETCAPREAL`, from 2013), SOPR, stablecoin supply, BTC implied volatility
   (`DERIBIT:DVOL`, from 2021), perp premium and open interest (`BINANCE:BTCUSDT.P_PREMIUM`/`_OI`), CME curve and
   COT, and every CRYPTOCAP dominance series. **Not on TV:** liquidations, MVRV Z-score, NUPL, exchange netflows.
   Two IntoTheBlock series stopped updating in 2025. We rebuilt MVRV from TV parts and it matches the discontinued
   series at r = 0.995 (§3).
2. **For QQQ/IWM, crypto is mostly not a timing signal.** We ran about 80 de-clustered tests of 12 crypto conditions
   against forward 21- and 63-session returns in QQQ, IWM, ARKK and crypto-linked equities. Almost every 95%
   confidence interval overlaps the all-days baseline (§4). Only one clears it, and only barely: USDT supply growing
   more than 5% in 30 days. With this many tests, one or two false positives are expected, so treat it as a
   candidate, not a rule.
3. **The measured value is in crypto-linked equities, not the index.**
   (a) **Weekend gap.** When BTC moves 5% or more between Friday and Sunday, Monday's move in COIN has the same sign
   84% of the time (n = 19). For RIOT it is 79% and for MARA 74%. For QQQ it is 53%, no better than a coin flip.
   (b) **Outflows keep going.** When 7-day ETF net flows are in the bottom decile, BTC falls a median −5.5% over the
   next 21 sessions (30% of cases up, n = 10) and COIN falls −8.7%. This is momentum, not a contrarian buy.
   (c) **The miners have split into two groups.** In 2026, IREN, CORZ, CIFR and APLD move more with QQQ than with
   BTC (120-day correlation vs QQQ 0.49–0.55, vs BTC 0.39–0.40). MARA, CLSK and COIN still move mainly with BTC.
   Correlation measures how often two prices move together on the same day; 1 = always, 0 = unrelated.
4. **Textbook cycle-top rules missed the 2025 top.** BTC peaked on 2025-10-06 at $124.7k. MVRV at that peak was
   2.28. MVRV is market cap ÷ realized cap, where realized cap values every coin at the price it last moved. Popular
   sell rules use a threshold of 3.5 (Glassnode) or 3.7. The Pi-Cycle cross last fired on 2021-04-12 and never fired
   in 2024–25. LookIntoBitcoin itself warns the Pi-Cycle may stop working after the ETFs. A fixed-threshold
   checklist, like CoinGlass's 30-indicator one, would not have told him to cut crypto-beta names in 2025.
5. **Dominance depends on how it is defined.** Today BTC's share of total crypto market value reads 59.41% on TV
   (top 125 coins), 58.14% in our feed (top 150 coin rows) and 56.96% on CoinGecko (all coins). Pick one definition,
   label it, and compare it only with its own history.

**Today's reading (2026-09-25).**
- BTC is $84.1k, 33% below its 1-year high. That drawdown sits at the 45th percentile of history.
- Implied volatility (DVOL) is 36.2, the 4th percentile since 2021, so options are pricing an unusually calm market.
- ETF net inflow over the last 7 days is +$2.03B, the 90th percentile since launch.
- Perp premium is at the 38th percentile. Binance open interest is down 8.5% in 30 days.
- MVRV is 1.57: the average coin is sitting on a 57% paper gain.
- Our altcoin-season index is 58, which is neutral.
- Put together: calm, leverage-light and supported by inflows. No measured equity edge, but the low volatility means
  gap risk in the BTC-driven names (MARA, CLSK, COIN) is likely under-priced.

## 2. What the leaders show and how they turn data into a decision

| Platform | What the segment view shows | Actionability pattern | Browsed? |
|---|---|---|---|
| CoinGlass | Funding rates, open interest (OI) by exchange, liquidations and a liquidation heatmap, long/short ratios, spot-ETF flows by fund, altcoin-season index, 4-hour RSI heatmap, 30-indicator "Bull Market Peak" checklist | **Heatmap plus ranked lists** (top OI change, gainers). The **peak checklist** gives each indicator a current value, a target, a `hit_status` and a progress %, then shows a "Hold/Sell" share. No track record is published. Framing: funding = positioning bias, OI = leverage intensity, heatmap = where forced selling sits. | Yes: homepage, API docs; peak page renders empty (JS), content from API docs + press |
| Glassnode | On-chain cycle metrics (MVRV, SOPR, realized price, holder cohorts, exchange flows), derivatives, ETF flows. Weekly "Week On-chain" | **Threshold bands** (MVRV > 3.5 = late cycle, < 1 = capitulation). **Threshold alerts** (e.g. SOPR 7-day > 1 for 3 days). **Workbench backtest**: NAV, drawdown and Sharpe vs buy-and-hold. The best "signal with a record" pattern in this segment, but it is do-it-yourself. | Yes: MVRV guide, backtesting article |
| CoinMarketCap | Fear & Greed (5 parts: momentum, Volmex implied vol, options put/call, stablecoin supply ratio, CMC social/search), Altcoin Season (top 100, 90 days, 75/25 cut-offs), dominance, CMC20/100, ETF flows | **One score plus a label.** Shows now vs yesterday, last week and last month, plus the **1-year high and low**. Contrarian text ("extreme fear may be a buying opportunity"). No record. | Yes |
| CoinGecko | Total cap, BTC/ETH dominance, stablecoin cap and share, DeFi cap, heatmap, Fear & Greed | Descriptive. The heatmap sizes tiles by cap and colours them by change. No verdict. | Yes (global charts) |
| alternative.me | Crypto Fear & Greed 0–100. Weights: volatility 25, momentum/volume 25, social 15, surveys 15 (paused), dominance 10, Google Trends 10 | **One score, 5 labels.** Now vs 1 day, 1 week and 1 month ago. "Extreme fear = opportunity". **No record.** | Yes |
| Blockchaincenter | Altcoin Season Index: share of the top 50 coins (ex-stablecoins and wrapped tokens) that beat BTC over 90 days | **Named regime** (≥ 75 Altcoin Season, ≤ 25 Bitcoin Season). Season calendar since 2017, streak statistics, the list of coins beating BTC. Explicitly descriptive. | Yes (59 today) |
| Spot-ETF trackers (Farside, SoSoValue, CoinGlass ETF) | Daily net flow per fund, cumulative flow, assets, volume, premium to NAV | **Tape plus streaks** ("4th straight day of inflows"). CoinGlass says flows are a medium-term sentiment read, not a short-term signal. | CoinGlass ETF yes. Farside 403, SoSoValue search only |
| Artemis | Crypto protocol fundamentals (fees, revenue, P/S, TVL, users), stablecoin flows by chain and issuer, **crypto and equities side by side**, AI analyst | **Cross-asset comparison tables and screeners.** Puts COIN/HOOD next to ETH/SOL on the same metrics. | Yes (about.artemis.ai; terminal page 404) |
| Messari | Research, screener over 40k assets, "Signals": mindshare %, sentiment, ranked commentators (KOLs), topic summaries | **Ranked by attention** (mindshare and its change). Sentiment has **no validated record** (per its own docs). | Docs yes. Homepage 403 |
| LookIntoBitcoin / BM Pro, checkonchain | Free cycle charts: MVRV Z-score, Pi-Cycle top, RHODL, 200+ on-chain charts | **Cycle bands with anecdotal record** ("picked tops within 3 days") plus a caveat that the post-ETF structure may break it. | Yes (Pi-Cycle page) |
| TradingView (heatmap, CRYPTOCAP) | Heatmap. TOTAL/TOTAL2/TOTAL3/OTHERS and dominance indices, built from the top 125 coins | Charting only. The user supplies the verdict. | Heatmap page did not render. Method from TV help search. **Data verified by probe** |
| Deribit DVOL / Volmex | 30-day BTC/ETH implied volatility index, the crypto version of VIX. Volmex also publishes a funding-rate index | Volatility level, read like VIX | No (general knowledge). Data probed |

The patterns that work for this reader are the percentile-vs-history view (CMC's 1-year high/low, Glassnode
bands), the regime label with explicit cut-offs (altcoin season), the flow tape with streaks, and cross-asset
tables (Artemis). None of the leaders pairs a verdict with its own measured forward record. Glassnode comes closest
but leaves the backtest to the user.

## 3. What TradingView actually serves (verified 2026-09-25)

Legend: ✓ verified. The Status column states each series' last date and anything that needs checking before use.

| Need (leader feature) | TV symbol | History | Status |
|---|---|---|---|
| Total cap / ex-BTC / ex-BTC and ETH / small caps | CRYPTOCAP:TOTAL, TOTAL2, TOTAL3, OTHERS, TOTALES | 2014-03 / 2017-07 | ✓ to 09-25 |
| Dominance (BTC, ETH, USDT, USDC, all stablecoins, top-10 excluded) | CRYPTOCAP:BTC.D, ETH.D, USDT.D, USDC.D, STABLE.C.D, OTHERS.D | 2014–2018; STABLE.C.D only from 2025-05 | ✓. Definition differs from CoinGecko (§1 finding 5) |
| Altcoin-season index | from the scanner snapshot: top-50 ex-stablecoins/wrapped, 3-month change > BTC | snapshot now; daily history needs storing or TOTAL3ESBTC as a proxy | ✓ **58 vs Blockchaincenter 59** |
| Funding / leverage bias | BINANCE:BTCUSDT.P_PREMIUM (premium index); VOLMEX:BFR (funding index) | 2019-12 / 2025-02 | ✓. Premium units look like % per 8 hours: **confirm before use** |
| Open interest | BINANCE:BTCUSDT.P_OI (in BTC), BYBIT:…_OI, OKX:BTCUSDT.P_OI (in USD) | 2020-04 / 2021-08 | ✓ to 09-25 |
| CME curve (calendar spread) | CME:BTC1!, BTC2!, ETH1! | 2017-12 | ✓. 1-to-2 month spread is 6.1% annualised, 47th percentile |
| Positioning (COT) | COT:133741_F_NCP_L/S, COT3:133741_F_LMP_L/S (leveraged funds), _AMP_ (asset managers) | weekly, 2018-04 | ✓ last 09-15 (Tuesday report dates) |
| Spot-ETF flows | GLASSNODE:BTC_TOTAL_USSPOTETFFLOWSUSD, per fund BTC_IBIT_…, ETH_ETH_… | 2024-01 / 2024-08 | ✓ but **use 5–7-day sums**: see the check below |
| Holder cost basis / MVRV | COINMETRICS:BTC_MARKETCAPREAL ÷ CRYPTOCAP:BTC; ÷ GLASSNODE:BTC_SUPPLY = realized price | 2013 | ✓ vs IntoTheBlock MVRV: r = 0.995, median ratio 1.006 |
| Profit-taking (SOPR) | GLASSNODE:BTC_SOPR | 2013 | ✓ to 09-23 |
| Stablecoin liquidity | CRYPTOCAP:USDT, GLASSNODE:USDT_SUPPLY, USDC_SUPPLY | 2015 / 2017 | ✓ |
| Implied volatility | DERIBIT:DVOL, ETHDVOL | 2021-03 / 2023-02 | ✓ |
| Liquidations, MVRV Z-score, NUPL, exchange netflow | none found | none | ✗ Not replicable. The Z-score could be derived from realized cap, but it is a threshold tool (§7) |

**Worked example (MVRV).** BTC market cap $1.689T ÷ realized cap $1.074T = **1.57**. In plain terms, the market
values bitcoin 57% above what holders paid in aggregate. Realized price = $1.074T ÷ 20.09M coins = **$53.5k**, against
spot at $84.4k.

**ETF-flow check vs published figures.** 2026-09-21: Glassnode on TV $1,014M vs The Block's $999M for that Monday
(match). 2026-09-22: $1,000M vs $715M in SoSoValue-sourced reports (40% apart). Nov 2024 and Feb 2025: dates line up,
daily sizes differ 10–70% (Farside figures from general knowledge; Farside blocks fetching). Glassnode counts on-chain
coin moves; issuers report shares created. Use weekly sums, flag DESCRIPTIVE, never compare single days.

## 4. Measured base rates (our own TV history, de-clustered; 95% bootstrap CI of the mean)

Method: each crypto condition is lagged one day, because a crypto daily bar closes at 20:00 ET, after the US close.
Episodes are de-clustered: once a signal fires, repeat fires are ignored for h sessions. "Base" is the mean over all
days. Some baselines are skewed: BTC's all-days mean is inflated by 2013–17, and MARA/RIOT means by a few
multi-baggers, so read medians for those.

| Condition (at crypto close) | Target, horizon | n | Mean [CI] | Median | Hit % | Base mean / hit | Read |
|---|---|---|---|---|---|---|---|
| USDT supply +5% in 30 days | QQQ, 21 sessions | 60 | +2.4% [1.4, 3.5] | +3.3% | 72 | 1.3% / 66 | **Only CI clear of base, barely.** Candidate |
| BTC +40% in 30 days | QQQ, 63 sessions | 19 | +6.0% [3.0, 9.0] | +7.0% | 89 | 4.1% / 74 | Leans positive, CI overlaps |
| BTC −25% in 30 days | QQQ, 63 sessions | 15 | +5.9% [1.4, 10.2] | +5.0% | 93 | 4.1% / 74 | No damage to QQQ |
| BTC −25% in 30 days | MARA / RIOT / IREN, 21 sessions | 22 / 22 / 5 | −4.2 / −6.3 / −8.4% | −8.4 / −3.3 / −16.0% | 36 / 41 / 20 | +5.5 / +3.7 / +8.1% | **Miners keep falling. No bounce edge** |
| ETF 7-day flow, bottom decile (2024+) | BTC / COIN, 21 sessions | 10 / 10 | −5.5 / −9.6% [−20.9, 0.1] | −5.5 / −8.7% | 30 / 40 | 9.2 / 2.4% | Outflows persist (momentum). Small n |
| ETF 7-day flow, top decile (2024+) | QQQ / COIN, 21 sessions | 9 / 9 | +3.4% [1.4, 5.6] / +21% [5.0, 37.9] | +3.0 / +7.7% | 89 / 78 | 1.3 / 2.4% | Leans positive. n = 9, DESCRIPTIVE |
| DVOL top quintile (high implied vol) | ARKK / IREN, 21 sessions | 20 / 12 | −0.7 / −6.1% | −1.4 / −15.3% | 35 / 17 | 1.6 / 8.1% | Speculative growth weak. CI overlaps |
| Perp premium, top decile (7-day average) | COIN / QQQ, 21 sessions | 10 / 18 | 0.0 / +1.3% | −11.4 / +3.1% | 30 / 67 | 2.4 / 1.3% | No QQQ edge. Crypto names soft |
| BTC dominance +2 pts and TOTAL down (30 days) | QQQ / IWM, 21 sessions | 29 | +2.3 / +1.3% | +2.7 / +1.2% | 69 / 59 | 1.3 / 0.8% | "Risk leaving the tail" has **no equity edge** |
| MVRV < 1 ("capitulation, buy") | BTC, 63 sessions | 11 | +21% [−2.7, 48.8] | **−8.5%** | 45 | 31% / 58 | Textbook buy rule not supported |
| MVRV > 3 ("overheated, sell") | BTC, 21 sessions | 11 | **+22%** [0.4, 49] | +15.2% | 82 | 9.2% / 57 | Textbook sell rule **wrong** at 1 month |
| Weekend BTC move ≥ 5% | Monday: COIN / RIOT / MARA / QQQ | 19 | same-sign 84 / 79 / 74 / 53% | | | corr 0.41 / 0.41 / 0.38 / 0.23 | **Gap-risk tool, not alpha** |

Beta over 250 sessions (how far a stock moves per 1% move in BTC; then per 1% in QQQ): MARA 1.20/2.30,
CLSK 1.22/2.41, COIN 1.22/1.81, RIOT 1.00/2.60, IREN 0.92/2.86, CORZ 0.56/1.98, QQQ 0.20/1.00.
BTC's correlation with QQQ is 0.37 over 60 days and 0.46 over 250 days.

## 5. Feature matrix

Legend: ✓ replicable, ◐ partly, ✗ no.

| Feature | Leaders | Value to this owner | Replicable under house rules? | Data needed |
|---|---|---|---|---|
| Verdict line + "what it means for your equities" | none do the equity half; CMC/F&G do a label | **High**. The reason the face exists | ✓ | Everything below plus the WL_06 map |
| History + percentile of every gauge vs its own history | CMC (1y high/low), Glassnode bands, checkonchain | **High**. Fixes the "no history" defect | ✓ TV socket, 2013+ | nightly append to a crypto parquet |
| Crypto → equity exposure table (beta, 120-day correlation vs BTC and vs QQQ, which regime each name is in) | Artemis (side-by-side only) | **High**. WL_06 is where the risk sits | ✓ | TV equity + BTC closes |
| Weekend-gap monitor (BTC Fri→Sun move → Monday same-sign odds) | none | **High** for the swing sleeve | ✓ measured | INDEX:BTCUSD daily, equity closes |
| Measured base-rate cards (n, hit, CI, "no edge" said aloud) | Glassnode Workbench (DIY), CoinGlass hit status (no record) | **High**. Owner rule | ✓ | the §4 engine, refreshed |
| Leverage temperature: perp premium, OI, CME calendar spread, COT leveraged-fund net | CoinGlass, The Block, Glassnode | Medium. Sizing and gap risk for crypto-beta names | ✓ (liquidations ✗) | _PREMIUM, _OI, CME:BTC1!/2!, COT3:133741 |
| Spot-ETF flow tape (7-day sum, streak, percentile since 2024) | Farside, SoSoValue, CoinGlass | Medium. Outflow-momentum finding | ◐ Glassnode on TV; daily figures differ from issuers | GLASSNODE:BTC_TOTAL_USSPOTETFFLOWSUSD |
| Dominance + altcoin-season regime (one labelled definition) | CMC, Blockchaincenter, TV | Medium. Breadth of speculative appetite | ✓ (58 vs 59 verified) | scanner chg_3m, BTC.D, OTHERS.D |
| Implied-vol percentile (DVOL), next to VIX on Gauges | Deribit, Volmex, CMC F&G input | Medium. Calm = under-priced gap risk | ✓ | DERIBIT:DVOL |
| Stablecoin liquidity (USDT+USDC growth, stablecoin share) | Artemis, Glassnode, CoinGecko | Medium. The one near-edge (§4) | ✓ | CRYPTOCAP:USDT, USDC.D, STABLE.C.D |
| On-chain cycle context (MVRV, realized price, SOPR) as percentile bands | Glassnode, LookIntoBitcoin, checkonchain | Low–medium. Context for 3–6-month holds of crypto-beta | ✓ (derived, verified) | COINMETRICS realized cap, GLASSNODE SOPR/SUPPLY |
| "What changed" chips (crossed a percentile band since yesterday) | Glassnode/CoinGlass alerts | Medium | ✓ (chips; no push needed) | stored history |
| Composite Fear & Greed score | alternative.me, CMC, CoinGecko | Low. Unmeasured | ◐ inputs yes, social/survey ✗ | n/a (anti-pattern) |
| Liquidation heatmap, long/short ratio | CoinGlass | Low. Intraday tool | ✗ not on TV | n/a |
| Protocol fundamentals, token unlocks, mindshare | Artemis, Messari | Low. No crypto sleeve | ✗ / not needed | n/a |

## 6. Ranked features (value to owner × feasibility)

1. **Verdict + "for your equities" shortlist.** Open with one sentence (e.g. "Calm, leverage-light, inflows +$2.0B
   in 7 days"), then a ranked list of the equity names exposed. BTC-regime names first (COIN, MARA, CLSK, RIOT), then
   AI-regime names (IREN, CORZ, CIFR, APLD) marked "moves with QQQ now".
2. **Crypto → equity exposure table.** Beta and 120-day correlation to BTC vs QQQ for WL_06 plus COIN, HOOD, MSTR and
   IBIT, with a flag when a name changes regime. This is the measured miner split (§1 finding 3c).
3. **Store history and show percentile ranks.** Store history for every series in §3 and show each reading as a
   percentile of its own history, with a 1-year high/low. This is the precondition for everything else. One TV-socket
   seed covers 2013 onwards.
4. **Base-rate cards.** Show n, median, hit % and CI against the baseline, and say "no measured edge" in plain words
   for the nulls: most of §4.
5. **Weekend-gap monitor.** Shown Sunday night SGT: "BTC −6% since Friday → Monday same-sign odds COIN 84%, RIOT 79%,
   MARA 74% (n = 19)". A sizing and stop tool for the swing sleeve.
6. **Spot-ETF flow tape.** 7-day sum, streak and percentile since 2024, with the Glassnode-vs-issuer caveat. Bottom
   decile gets an outflow-momentum warning for COIN and miners.
7. **Leverage temperature.** Perp premium, OI change, CME calendar spread and the COT leveraged-fund net, each as a
   percentile, rolled into one chip. No composite weights until they are measured.
8. **DVOL percentile, cross-linked to VIX on Gauges.** Today it is at the 4th percentile: gap risk is cheap to hedge
   and easy to under-size.
9. **Dominance + altcoin-season regime.** One definition, labelled, with Blockchaincenter's 75/25 cut-offs and a
   season streak.
10. **Stablecoin liquidity line** (USDT+USDC 30-day growth). The only near-edge found; show it with its CI and the
    multiple-testing warning.
11. **MVRV / realized price as a descriptive band.** Show where today sits versus 2013+ history. Never as a buy or
    sell trigger.
12. **"What changed" chips.** A gauge crossing its 10th or 90th percentile since the last run.

## 7. Anti-patterns: do NOT copy

1. **Unmeasured composite sentiment scores** (alternative.me, CMC and CoinGecko Fear & Greed; Messari
   mindshare/sentiment). They mix social volume, Google Trends and paused surveys with fixed weights, publish no
   record, and push textbook contrarian text. Messari's own docs say sentiment has no validated history. If the face
   shows risk appetite, it shows measured components with their own base rates.
2. **Fixed-threshold cycle-top checklists and "fair value" models** (CoinGlass's 30-indicator peak checklist with
   Hold/Sell %, Pi-Cycle, MVRV > 3.5, power-law and rainbow bands). They broke on our own data: the 2025-10-06 top came
   at MVRV 2.28 and Pi-Cycle never fired. They are also price-target models, which the no-fair-value rule forbids.
3. **Intraday derivatives-trader tooling as headline content** (liquidation heatmaps, 4-hour RSI heatmaps, 24-hour
   top-gainer lists, long/short ratios). The levels are model-estimated, the horizon is hours, and TV does not serve
   them. His horizons are 1–4 weeks and 3–6 months.

## 8. Implications for the build (input to DESIGN / SPEC)

- **Keep Crypto under Macro, but reframe it as "Crypto → equities".** There is no crypto sleeve, and its measured use
  is gap and beta risk in about 10 equities he tracks. The exposure table and weekend-gap monitor should also appear
  in the Company view of those tickers. Do not create a standalone tab.
- Start a nightly `crypto_series.parquet` built with `tv_ws_history.pull_daily`, with a one-off detached seed (about
  45 symbols; the probe took about 2 minutes). Keep `crypto.json` as the snapshot and add a `insights` block.
- QA before use: pin `_PREMIUM` units and the Glassnode ETF date offset; show per-row freshness (Glassnode/Coin Metrics
  run 2–3 days behind); fail loudly when a series stops updating (as INTOTHEBLOCK did in 2025); label every dominance
  figure with its definition.

## Sources
https://www.coinglass.com/ · https://docs.coinglass.com/reference/bull-market-peak-indicator · https://www.coinglass.com/bull-market-peak-signals · https://thedefiant.io/news/markets/bitcoin-top-signals-coinglass · https://www.coinglass.com/FundingRate · https://www.coinglass.com/pro/futures/LiquidationHeatMap
https://www.coinglass.com/etf/bitcoin · https://docs.glassnode.com/further-information/metric-guides/mvrv/mvrv-ratio · https://research.glassnode.com/backtesting-in-workbench/ · https://coinmarketcap.com/charts/fear-and-greed-index/ · https://coinmarketcap.com/charts/altcoin-season-index/ · https://www.coingecko.com/en/global-charts
https://alternative.me/crypto/fear-and-greed-index/ · https://www.blockchaincenter.net/en/altcoin-season-index/ · https://farside.co.uk/btc/ · https://sosovalue.com/assets/etf/us-btc-spot · https://about.artemis.ai/
https://docs.messari.io/user-guides/messari-features/signals · https://www.lookintobitcoin.com/charts/pi-cycle-top-indicator/ · https://www.tradingview.com/support/solutions/43000550480-where-do-i-find-crypto-market-capitalization-and-dominance/ · https://www.theblock.co/news/markets/2026-09-22-spot-bitcoin-etfs-1-billion-daily-inflow-416005 · https://www.kucoin.com/news/flash/u-s-bitcoin-spot-etfs-see-714-74m-net-inflow-on-sept-22
