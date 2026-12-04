# BENCH_fx — 💱 FX face vs the leading FX platforms (Phase 1, read-only)

Date 2026-09-25 · Lane: FX benchmark · Probes: `scratchpad/macro_insights_probe/fx/` (`probe_baserates.py`,
`fx_probe_hist*.parquet`, all TradingView anonymous chart socket via `pipeline/tv_ws_history.py`, no Yahoo).
Reader: SG-based, SGD/INR base, trades US/India/Asia equities (70% value · 25% swing · 5% options). No FX sleeve,
so **every FX insight must end in an equity action**: a market/sector tilt, a currency-translation effect on his
holdings, or a risk-sizing change.

## 1. What the face has today (so the gap is concrete)
`engine_fx.py` → `web/data/fx.json` (as_of 2026-09-24): 27-currency cross board (1D…60M horizon, row "vs BOARD"
average = a crude strength score) + 78 rows (USD/SGD/INR-first) with chg 1D–6M/YTD, 52w range position, rv20,
z90 stretch, ATR%, move/ATR, 2Y carry, SMA50/200 distance, trend label, 60-day spark. History: `fx_series.parquet`
since 2020-02, `fx_yields.parquet` (2Y) since 2022-10. Renderer: `fxNumChipsHtml`/`fxBoardHtml` (app.js ~6150-6230).
**Missing:** no verdict line, no ranked shortlist, no "vs its own history" percentile beyond 52w, no measured
base rates, no translation of FX into his equity P&L, no positioning, no expected-range cone, no event calendar,
no "what changed" feed. The data is rich; the *decision layer* is absent.

## 2. Leaders — what they show and HOW they turn data into a decision
| Platform | What the FX view shows | Actionability pattern | Browsed? |
|---|---|---|---|
| Bloomberg **FXFM** (FX Rate Forecast Model) | Option-implied probability distribution of a pair over a date range; probability calculator | **Probability of a scenario** ("chance USD/JPY stays in range / touches X by date") — turns vol into odds | yes [B1] |
| Bloomberg **WCRS** (World Currency Ranker) | Ranks currencies by spot return, interest return, total return, vol, carry, CDS, PPP, forecasts; single/historical/multi-basket ranking | **Ranked leaderboard across factors + historical rank** — "who is winning and on what" | partial [B2][B3] |
| Bloomberg **FXIP / WCR** | Portal snapshot of spot for currency baskets vs chosen base | **One-screen snapshot** priced in your own base currency | yes [B4] |
| Bloomberg **VCA / VOLC / ECSU / ALRT / WIRP / FXFC** | Implied vs realized vol rich/cheap vs history; currency reaction to eco surprises; alerts; rate-path odds; ranked forecaster accuracy | **Rich/cheap vs own history**, **reaction base rates to events**, **alerts**, **forecasters ranked by track record** | yes [B1] |
| TradingView **Forex heat map / cross rates** | 9-ccy matrix, cross-rate or %-change mode, 1D…All horizons, regional variants (G7&BRICS, APAC) | **Matrix colour = relative strength**; one click to chart; no verdict | yes [T1][T2] |
| TradingView **currency indices + COT** | TVC:DXY/EXY/JXY/BXY/SXY/AXY/CXY; COT/COT2/COT3 (Legacy, Disaggregated, Traders-in-Financial-Futures) | Raw series + Pine COT indicators; user builds the signal | yes [T3][T4] + probe |
| **Koyfin** FX dashboards | Currency table + graph + market matrix; graph FX vs stocks/yields/eco; correlation, beta | **Cross-asset link** (FX vs equities/yields, correlation/beta); watchlists; no verdict | yes [K1][K2] |
| **Investing.com** currency heat map | 8 majors, 30m/1h/5h/daily; 5-level colour by position vs prior bar high/low/close | **Intraday strength colour-coding**, speculator oriented | yes [I1] |
| **MarketMilk** (BabyPips) strength meter / heat map | Strength per currency across 5m…1W; FX snapshot | **Strength ranking by timeframe** ("strong vs weak" pairing) | no (403) [M1] |
| **finviz** forex | Performance bars per currency vs USD over D/W/M/Q/H/Y + mini charts | **Sorted performance bars** — instant ranking | no (JS page) |
| **FXStreet Forecast Poll** | Experts' 1W/1M/1Q bias (bull/bear/sideways) + average forecast price | **Consensus bias + target**; no track record shown | yes [F1] |
| **Myfxbook Community Outlook / IG Client Sentiment** | % retail long vs short per pair, avg entry; IG text "first time net-long since…" | **Contrarian retail-crowd signal**; no measured track record published | no (403) [S1]; IG via search [S2][S3] |
| **Barchart / Tradingster / COTbase** (CFTC COT) | Net positions by trader group; Barchart **COT Index 0-100** vs own range flags extremes; Tradingster tables incl. USD index (OI 43,744 on 2026-09-15) | **Percentile-of-own-range extremes** on weekly positioning | Tradingster yes [C2]; Barchart/COTbase via search/partial [C1][C3] |
| **BIS EER** (NEER/REER) | Trade-weighted nominal & CPI-real indices, broad 64 economies, monthly (daily nominal) | **Competitiveness / long-run over-/under-valuation context** (level vs 2020 base, not a fair value) | yes [R1] |
| **Carry-to-vol monitors** (bank strategy, BIS/BdF research) | Rate differential ÷ implied vol = ex-ante Sharpe per pair; ranked | **Ranked risk-adjusted carry + "carry unwind" risk when vol spikes** | search only [V1][V2] |

## 3. The actionability patterns, distilled (what actually makes a leader "actionable")
1. **Rank, don't list** — WCRS, finviz, MarketMilk, TV matrix: the answer to "which currency is winning" is a sorted list.
2. **Place today vs its own history** — Barchart COT Index 0-100, Bloomberg VCA rich/cheap: percentile, not level.
3. **Convert volatility into odds / ranges** — FXFM: "probability EUR/USD > X by date".
4. **Cross-asset link** — Koyfin correlation/beta vs equities; Bloomberg ECSU reaction to data. Nobody publishes a
   *measured forward base rate* for the equity consequence — this is the owner's gap and our differentiator.
5. **Alert on change** — Bloomberg ALRT, IG "first time since…" headlines: the change is the news.
6. **Crowd/consensus overlays** (sentiment %, forecast polls) — popular, but unmeasured (see §7).

## 4. Data feasibility under house rules (probed 2026-09-25, TradingView anonymous socket)
| Series | TV symbol | Depth found | Verdict |
|---|---|---|---|
| Spot FX (USD pairs) | `FX_IDC:USDSGD`, `FX_IDC:USDINR` … | 6000 daily bars → **2003-09** | reseed `fx_series` (today only 2020) → ~23y base rates |
| Currency indices | `TVC:DXY/EXY/JXY/BXY/SXY/AXY` | 2006-12 / 2007 → today | yes (G10 only; no SGD/INR index on TV) |
| CFTC Traders-in-Financial-Futures | `COT3:<cftc>_F_LMP_L/_S` (leveraged funds), `_AMP_` (asset mgr), `_DP_` (dealer), `_OI` | **weekly since 2006-06-13**, n=1058, latest 2026-09-15 | yes: EUR 099741, JPY 097741, AUD 232741, MXN 095741, BRL 102741, DXY 098662 (+GBP/CAD/CHF/NZD by code); **no INR/SGD/CNY/KRW** |
| REER | `FRED:RBUSBIS`, `FRED:RBCNBIS`, `FRED:RNUSBIS` | monthly 1994 → 2026-07 | US/China only on TV; SG/IN REER **not served** → own CPI-deflated basket (`ECONOMICS:SGCPI` 1961+, `ECONOMICS:INCPI` 2011+) = estimate |
| FX implied vol | `CBOE:EVZ` not served; no CME CVOL on TV | — | realized-vol cone on TV; implied only via IBKR CME FX options (6E/6J/6A; no SGD/INR) — flat sub, stream not snapshot, inside the 100-request cap |
| Equity legs | `NSE:NIFTY` 2002+, `TVC:STI` 2002+, `SP:SPX` 2016+ (socket cap) | ok | enough for FX→equity base rates |
| Rates for carry | `fx_yields.parquet` (2Y, 26 ccy since 2022-10) | 4y | deepen via TV `TVC:xx02Y` socket history for carry base rates |
COT values need the P3 "verify against a published figure" check (CFTC TFF weekly) before first use.

## 5. Early measured base rates (probe, 2026-09-25 — DESCRIPTIVE until P3 re-verifies)
Overlapping windows inflate n and shrink CIs; the non-overlapping episode count is the honest n.
- **USD is a cushion for an SGD/INR investor in US stocks** (SPX 2016-07→2026-09, n=2319 overlapping 12m windows):
  corr(USD/SGD 12m, SPX 12m) = **−0.46**; SPX's SGD-terms 12m s.d. 11.3% vs 12.4% in USD. In SPX's worst 5% of
  21-day windows (n=128 overlapping, SPX −11.4% avg), USD rose **+1.2% vs SGD** (73% of windows) and +1.4% vs INR.
  Worked example: S$100k of US stock in a −11% month loses ~S$10k, not S$11k, because the dollar rose ~1%.
  → Equity implication: hedging USD back to SGD would have *raised* volatility; the face should say so.
- **INR shock → Nifty** (2003-2026): after USD/INR +≥2% in 21 sessions, Nifty fwd 21d **+0.66%** (95% CI 0.10–1.22,
  n=856 overlapping, ~41 episodes) vs **+1.22%** unconditional (CI 1.05–1.38); in USD terms +0.36% vs +1.02%.
  Direction as expected, CIs overlap → show as DESCRIPTIVE "softer, not negative".
- **COT leveraged-fund extremes** (net % OI, 3-year percentile ≥90 / ≤10 → fwd 13w currency index, 2006-2026):
  JPY crowded-long +0.01% (CI −1.02/+1.04, ~11 episodes), crowded-short −0.38% (CI −1.69/+0.92); EUR crowded-short −1.28% (CI −2.72/+0.16,
  ~7 episodes); AUD both sides CI spans 0. **No contrarian edge measured.** Today (2026-09-15): JPY lev-fund net
  at the 91st pct (crowded long), EUR 21st, AUD 78th. → show positioning as context, never as a signal.

## 6. Feature matrix (feature → leaders → value to THIS owner → replicable? → data)
| # | Feature | Leaders | Value to owner (equity action) | Replicable (TV/IBKR)? | Data needed |
|---|---|---|---|---|---|
| F1 | Verdict line + home-currency P&L translation ("this month SGD +1.1% vs USD = −1.1% on your US book in S$") | Bloomberg FXIP/WCR (snapshot in own base) | **High** — the only FX number that touches his P&L daily | Yes | fx_series (have) |
| F2 | Ranked currency-strength leaderboard, multi-horizon agreement (1W/1M/3M all same sign) | WCRS, finviz, MarketMilk, TV heat map, Investing | High — picks the markets whose currency tailwind adds to equity return (Asia ex-JP, India) | Yes (board avg exists) | fx_series |
| F3 | Extremes vs own 20y history (percentile of 1M/3M move, not 52w only) | Barchart COT Index, Bloomberg VCA | High — "INR's 3M fall is a top-3% move since 2003" frames risk for India sleeve | Yes after reseed to 2003 | FX_IDC socket 6000 bars |
| F4 | FX→equity base-rate cards (when X, market Y did Z; n, hit, CI) | none publish measured; Koyfin/ECSU descriptive | **Highest differentiation** — directly sizes India/Asia/US tilts | Yes | FX + NIFTY/STI/SPX/HSI/KOSPI/N225 from TV |
| F5 | USD-cushion / hedge verdict per base (SGD, INR) | none | High for 70% value sleeve (hedge or not) | Yes (probe done) | fx + SPX |
| F6 | Carry-to-vol ranking + carry-unwind flag (JPY funding, high-carry EM falling while vol rises) | WCRS carry tab, bank monitors, BIS | Medium-high — carry unwinds (Aug-2024 style) hit Nikkei/EM equities; risk-size signal | Yes (realized vol); implied via IBKR optional | fx_yields (deepen), rv20 |
| F7 | Expected-range cone 1M/3M (±1σ, ±2σ) with calibration hit-rate | Bloomberg FXFM | Medium — hedge/option structure sizing, stop placement for swing trades on ADRs | Yes realized-vol cone; implied for G10 via IBKR | fx_series, rv |
| F8 | "What changed" feed: new 52w/20y extremes, trend flips, z90≥2, positioning crossings | Bloomberg ALRT, IG "first time since" | Medium-high — reason to open the face | Yes | derived |
| F9 | Positioning context (COT3 lev-fund/asset-mgr net % OI percentile) — DESCRIPTIVE | Barchart, Tradingster, COTbase | Medium — context for JPY/EUR/AUD/MXN/BRL moves; no edge measured | Yes (COT3 since 2006) | COT3 socket, weekly |
| F10 | Dollar/risk regime tag (DXY trend × vol; AUD/JPY, KRW as risk-on proxies) linked to Gauges | WCRS historical rank, GS RAI | Medium — cross-face regime consistency | Yes | TVC:DXY, FX_IDC |
| F11 | Real-value context (CPI-deflated trade-weighted SGD/INR, S$NEER-style band proxy) | BIS EER, WCRS PPP, MAS S$NEER band* | Medium for value sleeve; must not become fair value | Partial (own basket + ECONOMICS CPI; weights static) | FX_IDC, ECONOMICS:*CPI |
| F12 | Event overlay: MAS MPS, RBI, FOMC, BoJ dates next to the pairs they move | TV calendar, Bloomberg ECO/WIRP | Medium — avoid adding India/Japan risk into a policy day | Partial (static calendar) | dates table |
| F13 | Retail sentiment % long/short | Myfxbook, IG, FXStreet | Low — no track record; not on TV/IBKR | **No** | — |
| F14 | Consensus forecasts / targets | FXFC, FXStreet poll, WCRS fcst | Excluded by house rule | **No** | — |
*MAS runs policy on an undisclosed S$NEER band (general knowledge, not browsed) — any proxy is an estimate.

## 7. Ranked build list (value-to-owner × feasibility)
1. **F1 Verdict + home-currency translation strip** — 1 sentence + 3 numbers: "SGD vs USD 1M, what it did to a
   S$ holder of US / India stock". Trivial data, maximal relevance.
2. **F4 FX→equity base-rate cards** (3-5 cards, each n / hit / mean / 95% CI / non-overlap n; "DESCRIPTIVE" badge when
   CI spans the unconditional). Seed: INR shock→Nifty, USD in SPX drawdowns, JPY +3%/21d → N225/exporters,
   DXY 3M trend → Asia ex-JP equities, KRW/TWD weakness → KOSPI/TAIEX (semis).
3. **F2 Ranked strength leaderboard** (top 3 / bottom 3 with horizon agreement) — upgrade of existing vs-BOARD column.
4. **F5 Hedge verdict** per base (measured cushion; re-computed nightly on rolling 5y) — feeds the value sleeve.
5. **F3 Own-history percentile** on every row (reseed fx_series to 2003 via socket, detached job).
6. **F8 What-changed feed** (max 5 lines, ranked by percentile rarity, each with freshness date).
7. **F6 Carry-to-vol + unwind flag** (realized vol; badge the 2Y-carry tenor; no implied until IBKR budgeted).
8. **F7 Expected-range cone** for USD/SGD, USD/INR, USD/JPY with its own calibration (% of past months inside ±1σ).
9. **F10 Regime tag** shared with Gauges (one definition, one colour).
10. **F9 COT positioning context** for the 6-9 CME currencies, explicitly labelled "no measured edge (13w, 2006-26)".
11. **F12 Event overlay** (static dates file, refreshed quarterly).
12. **F11 Real-value context** — last, estimate-labelled, never a target.

## 8. Anti-patterns — do NOT copy
1. **Unmeasured crowd-sentiment scores** (Myfxbook %, IG "contrarian" text, FXStreet bias). No published track
   record (the IG explainer offers one 2016 anecdote [S3]); our closest measurable analog, COT extremes, shows no
   13-week edge. Also not served by TV/IBKR.
2. **Forecast / fair-value targets** (FXFC consensus, FXStreet "average forecast price", WCRS forecasted spot, PPP
   "fair value"). Violates the no-fair-value/consensus rule; replace with the realized-vol cone + base rates.
3. **Intraday multi-timeframe strength meters and wall-of-colour matrices** (Investing 30m/1h, MarketMilk 5m-1W,
   full-colour heat maps). Built for FX speculators; he has no FX sleeve, and he already rejected a colour-wall
   heat map (keep the subtle red/green). The 27×27 board should demote below the verdict/shortlist, not grow.

## 9. Hand-offs for P2 (DESIGN_fx / SPEC)
- Keep FX under Macro (it is the lens for every country tab); demote the 27×27 board behind the verdict + shortlist.
- Pipeline: detached socket reseed (FX_IDC 2003+, COT3 2006+, TVC indices, NIFTY/STI/N225/KOSPI/TAIEX) →
  `fx_insights.json` (verdict, leaderboard, cards, changes) built nightly; UI in its own module (`fx_insights.js`),
  one hook in `fxTopHtml`. Every card carries n, non-overlap n, CI, window, as-of date.
- P3 must re-verify: COT values vs CFTC TFF report; CPI series vs published prints (TV ECONOMICS traps memory).

## Sources
[B1] Bloomberg "Tools for the FX market" cheat sheet (FXFM, VCA, VOLC, ECSU, ALRT, WIRP, FXFC):
https://umanitoba.ca/asper/sites/asper/files/2021-08/Tools%20for%20FX%20Market%20cheat%20sheet.pdf ·
FXFM probability calculator: https://www.fx-markets.com/technology/trading-systems/1556028/bloomberg-offers-probability-calculator-for-fx
[B2] WCRS description: https://bookdown.org/robohay/bloomberg/this-is-a-list-of-functions.html
[B3] WCRS tabs (search summary): https://www.chegg.com/homework-help/questions-and-answers/bloomberg-terminal-type-wcrs-describe-type-information-retrieve-screen-use-information-ple-q25964410
[B4] FXIP / WCR: https://lippincottlibrary.wordpress.com/2016/02/19/fx-functions/
[T1] https://www.tradingview.com/markets/currencies/cross-rates-overview-heat-map/ ·
[T2] https://www.tradingview.com/script/gC19jeF9-Forex-Heatmap/ ·
[T3] https://www.tradingview.com/blog/en/commitments-of-traders-reports-on-tradingview-29284/ ·
[T4] https://www.tradingview.com/script/ysFf2OTq-LibraryCOT/
[K1] https://www.koyfin.com/help/global-bonds-yield-curves-fx/ · [K2] https://www.koyfin.com/data-coverage/currencies/
[I1] https://www.investing.com/tools/currency-heatmap · [M1] https://marketmilk.babypips.com/heat-map
[F1] https://www.fxstreet.com/rates-charts/forecast
[S1] https://www.myfxbook.com/community/outlook · [S2] https://www.dailyfx.com/analysis/USDCAD-IG-Client-Sentiment-202309191424.html ·
[S3] https://tanalys.se/trading-with-ig-client-sentiment-data/
[C1] https://www.barchart.com/futures/commitment-of-traders · [C2] https://www.tradingster.com/cot/legacy-futures/098662 ·
[C3] https://cotbase.com/
[R1] https://data.bis.org/topics/EER · [V1] https://www.bis.org/publ/bppdf/bispap81.pdf ·
[V2] https://www.banque-france.fr/en/publications-and-statistics/publications/carry-trades-and-volatility-risk
