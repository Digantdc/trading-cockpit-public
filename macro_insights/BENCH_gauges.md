# BENCH — 📊 Gauges face vs the leading risk-gauge platforms (2026-09-25)

Lane: Phase 1 benchmark, READ-ONLY on the project. Probes + raw outputs live in
`scratchpad/macro_insights_probe/gauges/` (`probe_ws.py`, `baserates.py`, `baserates_out.txt`, `SYMBOLS_confirmed.txt`).
Reader: SG-based investor, SGD/INR base, trades US/India/Asia equities; 70% value (3-6 mo+) / 25% momentum swing /
5% options (up to 8-9 mo). Every gauge must end in an equity action: sector, market, currency exposure or sizing.

## 1. Verdict (read this first)

**The leaders win on one thing we lack: every good gauge platform answers "how unusual is today, and what
happened next the last times it was this unusual?"** Our face shows 71 rows × 15 columns of *moves* (1D…YTD,
z90, RSI) plus a two-input regime chip. It never says whether a reading is extreme versus long history, never
shows a track record, and never says what to do. The fix is not more rows — it is a verdict line, a ranked
"what's unusual today" list with measured base rates, and a composite with its components visible.

Key findings
1. **All three items our feed says it "omitted for lack of a free daily source" are on TradingView.** S&P
   breadth (INDEX:S5TH/S5FI since 1990/2006), CBOE put/call (USI:PCCE since 2007) and non-US 10Y yields
   (TVC:IN10Y, SG10Y, JP10Y…) all pull through our own `tv_ws_history.py` socket. So do the official stress
   indices (FRED:NFCI, STLFSI4), ICE high-yield/IG/EM credit spreads (FRED:BAMLH0A0HYM2 etc.), AAII sentiment,
   CFTC Commitments of Traders (COT:/COT3:) and SKEW. Three were checked against the published figure (§4).
2. **The stale VIX3M/VVIX rows (IBKR, frozen since 09-01) have a TradingView route**: CBOE:VIX3M/CBOE:VVIX are
   current to 09-24, with history back to 2007/2006.
3. **Today's tape has a divergence our face cannot show.** The S&P 500 is 1.2% below its 52-week high, yet only
   45% of its members are above their 200-day average (20th percentile since 2007) and 25% above the 50-day
   (10th pct). Credit is extremely calm (HY spread 2.73 pts, 4th pct) while bond volatility is high (MOVE 105,
   75th pct) and retail investors are bearish (AAII bull-minus-bear −15, 16th pct). The chip says "RISK ON".
4. **Most "fear = buy" textbook rules are weak when measured on our own history** (§5): VIX backwardation shows
   no 3-month edge; only breadth washouts and AAII extreme bearishness lean positive, and even those have
   confidence intervals that overlap the all-days baseline. This is exactly why every insight must carry n + CI.
5. Leaders that publish a track record (SentimenTrader, BofA) show modest hit rates — BofA's famous sell
   signal is ~60% right with a 2-3% average pullback (§2). A verdict with a visible, honest record beats a
   confident unmeasured score.

## 2. What the leaders show and how they turn data into a decision

| Platform | What the segment view shows | Actionability pattern | Browsed? |
|---|---|---|---|
| CNN Fear & Greed | 0-100 score from 7 equal-weight parts: S&P vs 125-day avg, NYSE 52w highs vs lows, McClellan volume breadth, put/call, junk-bond spread, VIX vs its 50-day avg, 20-day stocks-vs-bonds return | **Single score + 5 labels** (Extreme Fear…Extreme Greed), each part scored by how far it sits from its own norm; compares now vs 1 wk/1 mo/1 yr ago. No track record published. | No (cnn.com 451; methodology from CNN-cited 3rd-party pages) |
| Goldman Sachs Risk Appetite Indicator (RAI) | Composite of ~27 z-scored risk premia / pro-cyclical pair trades across equity, credit, rates, FX, commodities (e.g. small vs large, EM vs DM, AUD/JPY) | **Composite z-score + decomposition** into macro factors (global growth PC1, positioning); published with conditional drawdown framing ("speed limit" at record appetite). | No (GS page 403; search summaries) |
| BofA Bull & Bear + FMS | 0-10 blend of hedge-fund positioning, flows, global breadth, credit technicals; FMS cash level, "most crowded trade" | **Hard thresholds with a record**: >8 = contrarian sell, <2 = buy; Cash Rule ≤4.0% = sell. 17 sells since 2002, avg −2-3% over 2-3 months, ~60% hit rate. | Partly (3rd-party write-ups; BofA itself paywalled) |
| Chicago Fed NFCI / ANFCI | 105 measures → one index; risk, credit, leverage sub-indexes; ANFCI strips out the business cycle | **Zero = average since 1971, + = tighter**; sub-index split shows WHERE stress sits; leverage sub-index flagged as early warning. Weekly. | Yes |
| St Louis Fed STLFSI4 | 18 weekly series (7 rates, 6 spreads, 5 other) | **Zero = normal**; above/below zero is the whole read. | Yes (FRED) |
| OFR Financial Stress Index (added) | 33 daily variables in 5 categories (credit, equity valuation, funding, safe assets, volatility) × 3 regions (US, other advanced, EM) | **Stacked contribution chart**: shows which category and which region is driving stress today. Best decomposition pattern found. | Yes |
| MacroMicro | Macro dashboards, 25 "MM Fundamental Indices" per asset, cycle charts, COT, backtests, custom watchlist dashboards | **Composite fundamental index per asset + cycle position + turning-point indicators**, plus a backtest tool. | No (site 403; own-page search snippets) |
| Koyfin | Cross-asset market dashboards: world indices, sectors, factors, yields/curves, FX, commodities, credit | **Purely descriptive**: curated tables + multi-horizon changes; the user supplies the judgement. Strength is layout, not verdicts. | Yes (feature page) |
| StockCharts Market Summary | Equities in depth, intermarket, bonds, commodities, currencies; % above MA ($SPXA200R), McClellan, bullish %, ratio charts | **Breadth + ratio charts with "Info" explainers**; extremes read by eye (e.g. % above 200d at 70% = year high). | Yes (help page) |
| TradingView Markets (US) | Indices, market breadth (adv/dec, new highs/lows), futures, FX, yields, economic calendar | **Descriptive + calendar**: "what's scheduled that could move this". No verdicts. | Yes |
| finviz futures map | Heatmap of futures (indices, energy, metals, grains, softs, rates, FX) by horizon | **Glance heatmap**: colour + size, ranked by move. No interpretation. | No (page body not rendered) |
| Bloomberg WEI / WB / GLCO | World equity indices, world bond yields & curves, global commodities, multi-horizon change | **Monitor pattern**: dense multi-horizon table with colour; the analyst layers judgement. | Partly (library guides) |
| SentimenTrader | 21-indicator Risk-On/Off composite, TCTM risk-warning model, per-indicator pages | **Signal + forward-return table**: every signal ships with horizons, win rate, avg/median return, n, and an all-days comparison; composites trigger on percentile/range-rank thresholds. The gold standard for "measured, not textbook". | Yes (blog posts) |
| AAII Sentiment Survey (added) | Weekly bull/neutral/bear % vs long-run averages (37.5/31.0/31.5) | **Extreme vs historical average** with a contrarian caveat. | Yes |

## 3. Actionability patterns, distilled (what to borrow)

- **P1 Percentile vs long history** (CNN, NFCI "0 = average", AAII vs avg): turn every reading into "how rare is
  this" (e.g. "10th percentile since 2007"). Our z90 only compares with the last 90 days — it calls a
  three-month-old crisis level "normal".
- **P2 Composite with visible parts** (CNN, GS RAI, NFCI subindexes, OFR categories): one headline number, but the
  parts are shown so the reader sees *why*. OFR's category × region contribution bars are the clearest form.
- **P3 Threshold signals with a track record** (BofA >8, SentimenTrader tables): a signal is only shown with
  n, hit rate, forward return, and the all-days baseline beside it.
- **P4 Divergence / confirmation checks** (StockCharts breadth vs index, intermarket ratios): the index says one
  thing, participation or credit says another — flagged, not left to the eye.
- **P5 Change vs 1 wk / 1 mo ago** (CNN, Koyfin): direction of travel of the gauge itself, not just the asset.
- **P6 Calendar context** (TradingView): which scheduled event could flip the gauge this week.
- **P7 Cross-asset → equity translation** (GS RAI factors, MacroMicro per-asset indices): each gauge is tied to
  the assets it moves. Leaders mostly stop at the macro level; for this owner we must go one step further to
  sector / market / currency.

## 4. Data feasibility under house rules (probed 2026-09-25, TradingView chart socket, anonymous)

All via `pipeline/tv_ws_history.pull_daily` — no Yahoo, no billing. First date = history depth.

| Need (leader that uses it) | TradingView symbol(s) | History | Checked vs published |
|---|---|---|---|
| % of S&P above 200d / 50d (CNN, StockCharts, BofA breadth) | INDEX:S5TH, S5FI; all-US MMTH/MMFI; NDX NDTH; S5TW (20d) | 1990 / 2006 / 2002 | — |
| New highs / lows (CNN strength) | INDEX:HIGN, INDEX:LOWN | 2001 | — |
| Adv/dec & up/down volume (CNN breadth, McClellan) | USI:ADD, ADVN.NY, UVOL, DVOL, TRIN | 1971-98 | — |
| Put/call (CNN) | USI:PCCE (equity), PCC, PC, PCCI | 2006-07 | — |
| Vol complex (CNN, GS) | CBOE:VIX, VIX9D, VIX3M, VVIX, SKEW; TVC:MOVE; NSE:INDIAVIX | 1990-2011 | — |
| Credit spreads (CNN junk demand, NFCI credit) | FRED:BAMLH0A0HYM2 (HY OAS), BAMLC0A0CM (IG), BAMLEMCBPIOAS (EM corp) | 1996-99 | HY 2.73 @09-23 = FRED |
| Official stress indices | FRED:NFCI, ANFCI, STLFSI4 (weekly) | 1971 / 1993 | NFCI −0.555 @09-18 = FRED |
| Curve (GS, NFCI) | FRED:T10Y2Y, T10Y3M; TVC:US02Y…; TVC:IN10Y, SG10Y, JP10Y, CN10Y, KR10Y, DE10Y | 1997-2006 | — |
| Retail sentiment | AAII:BULLISH / BEARISH / NEUTRAL (weekly) | 1987 | 32.7/19.2/48.1 = aaii.com |
| Positioning (BofA/MacroMicro COT) | COT:<cftc>_F_NCP_L/_S (legacy); COT3:<cftc>_F_AMP_L/_S, _LMP_L/_S (asset mgr / leveraged funds) | 1997 / 2006 wk | — (names via TV symbol-search) |
| GS-style pair trades | RSP/SPY, IWM/SPY, EEM/SPY, XLY/XLP, KRE/SPY, HG1!/GC1!, FX:AUDJPY | 1998-2006 | — |
| Liquidity | FRED:WALCL (Fed balance sheet), RRPONTSYD, DTWEXBGS (broad USD) | 2002-06 | — |
| NOT on TV | BofA FMS/B&B, GS RAI, NAAIM, fund flows, CNN F&G itself, India FPI flows (not probed) | — | — |

Caveats: FRED now restricts ICE spread series to 3 years on its own site (licence note, April 2026); TV still
served 1996+ history today — cache it once, do not depend on it staying. `SP:SPX` returned only 10 years
anonymously; use `TVC:SPX` (1990+). COT is Tuesday-dated, published Friday — lag it 3 days in any backtest.
Beyond the US, per-market breadth (% of names above 200d for India, SG, HK, KR, TW, JP) can be computed from our
own daily equity panel — no leader offers this for Asia, and it fits the owner's markets.

## 5. Probe-grade base rates from our own data (worked example of the pattern)

Method: S&P 500 (TVC:SPX) forward price return after a condition first fires; episodes de-clustered (a new
episode needs 21+ trading days since the last day that fired); 90% bootstrap CI on the episode mean; baseline =
all days in the same window. Price-only, overlapping horizons, NOT haircut — screening evidence, not a verdict.

| Condition (since) | Episodes | 63-day mean / median / up % | 90% CI of mean | All-days 63d | Read |
|---|---|---|---|---|---|
| Breadth washout: S5FI < 15 (2007) | 20 | +4.6% / +5.9% / 80% | [+1.0, +8.0] | +2.5% / 72% | leans positive, CI overlaps base |
| AAII bull−bear < −20 (1990) | 42 | +4.5% / +4.8% / 79% | [+2.2, +6.6] | +2.5% / 70% | leans positive, CI just overlaps base |
| VIX/VIX3M > 1 (backwardation) (2008) | 45 | +2.2% / +3.7% / 67% | [+0.1, +4.0] | +2.7% / 73% | no edge — "stress" label ≠ bad forward odds |
| HY spread +1.0 pt in 63d (1997) | 21 | −0.4% / +2.2% / 62% (21d mean −1.4%) | [−4.2, +3.0] | +2.1% / 68% | leans negative, wide CI |
| Equity put/call 10d avg > 0.75 (2007) | 21 | +2.2% / +5.4% / 62% | [−0.6, +4.9] | +2.5% / 72% | no edge |
| Index ≤2% off 52w high AND S5TH < 50 (2007) | 5 | +3.8% / +6.8% / 60% | [−1.4, +8.8] | +2.5% / 72% | n too small → DESCRIPTIVE only |

Worked example (plain English): "breadth washout" means fewer than 15% of S&P 500 stocks trade above their
50-day average — almost everything has been sold. In the 20 times this happened since 2007, the index was
higher 63 trading days (~3 months) later 16 times, by +4.6% on average, versus +2.5% on a random day. On a
S$10,000 US-equity sleeve that is ~S$460 vs ~S$250 — but the 90% range for the true average (+1.0% to +8.0%)
still contains +2.5%, so the honest label is "suggestive, not proven". Today S5FI is 25 (10th percentile), close
to but not in washout territory.

## 6. Feature matrix

Value: H/M/L to THIS owner. Replicable: Y = TV/IBKR today, P = partial/proxy, N = no house-rule source.

| # | Feature | Leaders | Value to owner | Replicable | Data needed |
|---|---|---|---|---|---|
| F1 | Verdict line + "what's unusual today" ranked list (readings in top/bottom decile of history) | CNN, SentimenTrader, AAII | H — the abandoned-dashboard fix | Y | percentile of each gauge vs its full TV history |
| F2 | Long-history percentile column (replace / sit beside z90) | CNN, NFCI, AAII | H — says "rare" vs "normal" correctly | Y | 15-35 yr daily history per row (TV socket) |
| F3 | Signal cards with measured base rate (n, hit %, fwd 21/63d, CI, all-days base) | SentimenTrader, BofA | H — owner's core ask | Y | history + SPX/Nifty/STI forward returns; engine like §5 |
| F4 | Breadth block: % above 50/200d, new highs−lows, adv/dec (US) + own-panel breadth per market (IN/SG/HK/KR/TW/JP) | CNN, StockCharts, TV Markets | H — momentum sleeve lives on breadth | Y (US via TV; Asia from own panel) | S5TH/S5FI/MMTH/HIGN/LOWN/ADD; daily panel |
| F5 | Index-vs-breadth / credit-vs-equity divergence flags | StockCharts, GS | H — today's key finding | Y | F4 + SPX distance to high + HY OAS |
| F6 | Composite risk-appetite score with parts visible (own GS/CNN-style, equal-weight percentile of ~7 parts) | CNN, GS RAI, OFR | M-H — one number to size by, but must be measured | Y | F2 inputs; validate vs forward returns before labelling |
| F7 | Official stress indices (NFCI + sub-indexes, STLFSI4) with "0 = average" framing | Chicago Fed, St Louis Fed, OFR | M — slow, weekly, trustworthy anchor | Y (NFCI/ANFCI/STLFSI4; OFR categories not on TV) | FRED: symbols on TV |
| F8 | Credit block on real spreads (HY/IG/EM OAS) not only HYG/LQD price ratio | NFCI, CNN, Bloomberg | M-H — cleaner stress read for value sleeve | Y | FRED:BAML* via TV |
| F9 | Equity-implication line per gauge (sector / market / SGD-INR / sizing) | none fully (GS factors partly) | H — the owner's differentiator | Y (logic + own base rates) | mapping table + measured sector betas to each gauge |
| F10 | Direction-of-travel: gauge now vs 1 wk / 1 mo ago | CNN, Koyfin | M | Y | existing history |
| F11 | Positioning: CFTC COT net spec / asset-manager & leveraged-fund nets as percentile (ES, NQ, 10Y, USD, JPY, crude, gold) | MacroMicro, BofA | M — crowding warning for swing trades | Y (weekly, Tue-dated) | COT:/COT3: symbols |
| F12 | Retail sentiment (AAII) + put/call as contrarian gauges | CNN, AAII, SentimenTrader | M — only with base rate beside it | Y | AAII:*, USI:PCCE |
| F13 | Event calendar strip (FOMC, CPI, RBI, MAS, earnings of index heavyweights) | TradingView, Bloomberg | M — options sleeve timing | P (TV economic calendar; not probed here) | TV calendar endpoint — probe needed |
| F14 | Asia rate & vol context: IN10Y/SG10Y/JP10Y/CN10Y/KR10Y, India VIX percentile | Bloomberg WB | M — SGD/INR base | Y | TVC:*10Y, NSE:INDIAVIX |
| F15 | Heatmap glance of futures/cross-asset by horizon | finviz, Koyfin, Bloomberg | L — we already have the table | Y | existing |
| F16 | Fund-manager survey / fund flows | BofA FMS, EPFR | L-M | N (no TV/IBKR source) | — skip |

## 7. Ranked shortlist — value to owner × feasibility

| Rank | Feature | Why first | Effort |
|---|---|---|---|
| 1 | F2 long-history percentile column + reseed history (fix VIX3M/VVIX via CBOE: symbols) | Unlocks F1/F3/F5/F6; one detached pull of ~40 symbols | S |
| 2 | F1 verdict line + ranked "unusual today" list (top/bottom decile, sorted by rarity) | Directly answers "what matters now" | S |
| 3 | F4 breadth block (US from TV, Asia from own panel) | Missing pillar of every leader; momentum sleeve depends on it | M |
| 4 | F3 signal cards with base rates (engine generalising §5, SPX + Nifty 50 + STI targets) | Owner's empirical-only rule; SentimenTrader pattern | M |
| 5 | F5 divergence flags (index near high + weak breadth; tight credit + high MOVE) | Today's real finding; cheap once F2/F4 exist | S |
| 6 | F9 equity-implication line per gauge (e.g. "MOVE 75th pct → rate-sensitive sectors: measured beta …") | Converts macro into his trades; must use measured sector sensitivities | M |
| 7 | F8 credit on OAS (HY/IG/EM) replacing ratio-only credit | Better stress read, 30-yr history | S |
| 8 | F6 composite risk-appetite score, parts shown, published with its own track record | One number for sizing — only after F3 validates it | M |
| 9 | F7 NFCI/STLFSI anchors with sub-index split | Trusted, slow confirmation | S |
| 10 | F11 COT positioning percentiles (weekly) | Crowding check for 25% swing + options | M |
| 11 | F14 Asia yields + India VIX percentiles in the country blocks | SGD/INR base relevance | S |

Equity translation the DESIGN lane should wire (examples, each to be MEASURED before shipping as advice):
breadth washout → value sleeve adds on schedule / swing sleeve waits for S5FI to turn up; HY spread widening →
cut position size, avoid high-leverage value names; MOVE high → watch rate-sensitive sectors (US REITs/utilities,
India financials) and INR; USD (DTWEXBGS) up + USD/INR up → SGD-based India exposure hurt twice; Asia breadth
weak while US strong → prefer US over India/HK for new momentum entries.

## 8. Anti-patterns (do NOT copy)

1. **An unmeasured sentiment score shown as a verdict** (CNN-style 0-100 with "Extreme Fear" labels and no
   track record). Our §5 probe shows the classic "fear = buy" inputs (VIX backwardation, put/call) carry no
   measurable edge at 3 months. Any composite ships with its base-rate table or is labelled DESCRIPTIVE.
2. **Hard thresholds borrowed from someone else's history** (BofA ">8 = sell", "VIX/VIX3M > 1 = stress",
   "cash < 4%"). Thresholds must be fitted on our data with a train/test split and shown with n and CI; the
   same threshold means different things in different markets (India VIX ≠ VIX).
3. **Fair-value / target / "upside" framing** (MacroMicro-style "fundamental index says X is cheap", strategist
   targets, consensus). House rule: no fair-value or consensus-target columns — express everything as
   percentile, base rate, or hurdle.
4. (Also avoid) **Dense descriptive monitors with no summary** (Koyfin / Bloomberg WEI style) — that is our
   current face. Heatmap-only glance boards (finviz) add colour, not decisions.

## 9. Open questions for DESIGN / main session

- Target index per market for base rates: SPX for US; Nifty 50 (NSE:NIFTY) for India; STI (TVC:STI? not probed)
  for SG — probe STI/HSI/KOSPI depth before committing.
- Does the TV economic calendar have an anonymous endpoint that fits house rules (not probed here)?
- Should breadth become its own face (📶 Breadth) rather than more Gauges rows? Leaders treat it as a pillar;
  our Gauges table is already 71 rows. Recommendation: keep Gauges = verdict + unusual list + composite; move
  per-country blocks to the Countries face; breadth as a Gauges sub-panel, not a new tab, unless it exceeds ~12 rows.
- The regime chip (`common.build_regime`: SPY vs 200d + VIX tercile) should stay the swing-engine regime, but
  the face's verdict should be the broader measured composite (F6) once validated; show both, labelled.

## Sources

- CNN Fear & Greed methodology (via CNN-cited explainers): https://www.cnn.com/markets/fear-and-greed ·
  https://supertype.ai/notes/fear-greed-index-part1 · https://www.cnn.com/2025/04/07/business/what-is-cnn-fear-and-greed-index
- GS RAI: https://www.gspublishing.com/content/research/en/reports/2024/09/09/c8696d93-9b51-4115-b3ce-d0e846f17284.html ·
  https://www.investing.com/news/stock-market-news/goldman-sachs-record-risk-appetite-might-create-speed-limit-for-returns-432SI-3450174
- BofA Bull & Bear / FMS: https://valueaddvc.com/blog/bofa-bull-bear-indicator-at-97-the-sell-signal-vs-what-markets-did-next ·
  https://kodiaktrades.substack.com/p/hartnetts-august-fund-manager-survey
- Chicago Fed NFCI: https://www.chicagofed.org/research/data/nfci/about · https://fred.stlouisfed.org/series/NFCI
- St Louis Fed STLFSI4: https://fred.stlouisfed.org/series/STLFSI4 · HY OAS: https://fred.stlouisfed.org/series/BAMLH0A0HYM2
- OFR FSI: https://www.financialresearch.gov/financial-stress-index/
- MacroMicro: https://en.macromicro.me/getting-started · https://support.macromicro.me/hc/en-001/categories/8672308943119-Charts-data
- Koyfin: https://www.koyfin.com/features/market-dashboards/
- StockCharts: https://help.stockcharts.com/charts-and-tools/research-tools/market-summary ·
  https://chartschool.stockcharts.com/table-of-contents/index-and-market-indicator-catalog
- TradingView Markets: https://www.tradingview.com/markets/usa/ · COT tickers: https://www.tradingview.com/script/ysFf2OTq-LibraryCOT/
- finviz: https://finviz.com/futures_performance · https://finviz.com/map?t=futures
- Bloomberg WEI/WB/GLCO: https://lerner.udel.edu/seeing-opportunity/bloomberg-functions-list/ · https://library.fgcu.edu/bloomberg/world_bond_market
- SentimenTrader: https://sentimentrader.com/blog/the-risk-onoff-indicator-shifts-to-a-bullish-status ·
  https://sentimentrader.com/blog/sentiment-composite-risk-off-model
- AAII: https://www.aaii.com/sentimentsurvey
