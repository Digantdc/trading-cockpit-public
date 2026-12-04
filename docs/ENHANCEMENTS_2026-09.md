# ENHANCEMENTS_2026-09 — competitor gap analysis and ranked enhancement specs

Compiled 2026-09-25. Extends `COMPETITIVE_BENCHMARK.md` (2026-09-01, 10 retail platforms verified live)
with the data-science / institutional-quant / AI-research / Asia-retail classes the first pass skipped,
plus a fresh read of what the Cockpit itself now holds. Sources are tagged inline: **[R1]** = verified
2026-09-25 by a dedicated fetch lane (`state/LANE_R1.md`, 18/22 claims verified, 4 unverified — those four
are still marked unverified below, not upgraded); **[BM]** = fetched live 2026-09-01 for the 10 retail
platforms in `COMPETITIVE_BENCHMARK.md` (its own institutional-yardstick rows were domain knowledge even
there, so this report tags those **[DK]** instead, see the note before the matrix); **[DK]** = domain
knowledge, not independently checked this round. Jargon is defined inline at first use. No LaTeX; formulas
are plain text. This report makes no fair-value, upside or consensus recommendations — see house rules below.

---

## 1. Verdict

The Cockpit's real lead is **honesty at scale**, not any single feature: reverse-DCF-style valuation
(implied growth "Req g" and a break-even hurdle return, called "Hurdle") priced across ~16,400 names in 22
markets with per-market discount rates, next to labels that say plainly when a signal family has **no
measured edge** (candle patterns 0/15, chart patterns 0/36 past a buy-and-hold baseline). Nobody in either
pass — 10 retail platforms in 2026-09 or 15 quant/institutional/Asia platforms today — ships both at any
price, including $2,500+/month terminals. The three biggest gaps: **(1) no portfolio/risk view against the
live IBKR book**, proven valuable at every price point competitors sell it at, and now the single largest
open item since alerting shipped today; **(2) large stores of data the pipeline already collects and never
shows** — 34.9M price bars back to 1990 (site shows 126 closes), a return-attribution file nobody reads, an
options archive (164MB of India chains, 122k US contracts, IV history since 2024-08) with no chart; **(3) no
signal-research workbench** (pick a column, get quintile returns and a rank correlation with forward
performance) — the product every quant platform in this pass sells, and the one gap that genuinely needs new
backend infrastructure first.

**Top 5 moves** (full specs in §5; ranked list re-orders the plan's preliminary 15 — see each spec for why):
1. **Portfolio & risk lens** against the live IBKR book, private/localhost only — moved to #1 now that alerting is done.
2. **Return-attribution** in Company view — the data is already published and unread.
3. **Time machine** (as-of dates on Markets, Δ Req g / Δ Hurdle) — cheap, and the only way to show the DCF-validation result as a receipt instead of an unexplained demotion.
4. **Options history faces** (India skew/term, US IV-rank) — moved up from #15; the archiving is essentially done, a paid competitor (Market Chameleon) proves demand.
5. **Earnings ledger** — tiny effort, unblocks two currently-blocked items at once.

---

## 2. What changed since the 09-01 benchmark

- **Alerting shipped** (today, ntfy, owner-approved) — closes the #1 gap `COMPETITIVE_BENCHMARK.md` §5 found
  ("universal among all ten competitors, absent here"). This report does not re-recommend it.
- **Company view shipped** (Overview/Peers/Bonds; 20 nearest peers across 5 faces, scatter, 126-day relative
  performance, rating history, bond-vs-stock, issuer curve) — closes part of the "polish" gap the benchmark
  flagged against Koyfin/TIKR-style dashboards.
- **DCF-vs-forward-returns test finished: 0 of 624 cells significant.** ("Cells" = market × sector buckets
  tested; "significant" means the historical relationship between implied growth and what actually happened
  next could plausibly be zero — pure noise — at conventional statistical confidence.) The Capital tab's
  valuation columns were relabelled descriptive-only in response. This *is* the honesty behavior the
  benchmark identified as unique (§4, H1) — the platform found its own moat's weak spot and disclosed it.
- **Australia + China A shipped** (22 markets, 91.9% of world market cap) — ROADMAP §6 Wave 1 done; Saudi
  stayed blocked (no TradingView 10-year yield).
- **Crypto and commodities faces shipped**; bonds shipped beyond the original plan (7 tabs, TRACE + European
  bonds, ratings, market-implied rating, 1,883 issuers of rating history).
- **M-019 (realized-volatility forecaster) validated, not deployed**; a crash-odds model was tried and
  retired (AUC — area under the ROC curve, a 0.5-to-1 score for how well a model ranks who crashes; 0.5 is a
  coin flip — 0.552 is barely above chance, not worth shipping).
- **A parallel engagement (this same date) is rebuilding the backend** — pipeline runner, alert routing, a
  DuckDB warehouse, tests, a handbook. Two items below (Signal Lab, and indirectly the two open ML models in
  `ROADMAP_2026H2.md` §5) depend on that work's step **B5** landing; everything else in this report does not.

---

## 3. Capability × platform matrix

Twenty capability rows, split into three tables of six columns each (Cockpit repeated as the anchor column)
so no row runs off the page. Cells: **✓** = strong/shipped, **◐** = partial or unverified detail, **✗** =
absent. Source tags per cell follow the brief's convention: **[R1]** verified 2026-09-25, **[BM]** verified
2026-09-01 (retail platforms only), **[DK]** domain knowledge/not independently verified. Bloomberg cells are
**[DK]** throughout — `COMPETITIVE_BENCHMARK.md` labels its own Bloomberg row "characterized from domain
knowledge... NOT verified by browsing," and the 2026-09-25 verification lane also could not confirm it
(LANE_R1.md row 7: bloomberg.com returned 403/SSL on every fetch attempt).

### Table 3A — Cockpit vs. TradingView, Koyfin, TIKR, Finviz, Bloomberg

| Capability | Cockpit | TradingView | Koyfin | TIKR | Finviz | Bloomberg |
|---|---|---|---|---|---|---|
| Data breadth | 16.4k names, 22 mkts, 91.9% world cap [inv] | 100+ exchanges, 50+ countries [BM] | 100K+ securities, 40-ctry yields [BM] | 100K+ stocks, 92 countries [BM] | US-only, ~11.6k stocks [BM] | Global incl. OTC/derivatives [DK] |
| PIT fundamentals (point-in-time: as it was reported then, not restated since) | ◐ valuation_history since 08-22 only [inv] | ◐ depth unpublished [BM] | ✗ 10-yr fin, not PIT-labelled [BM] | ✗ 30-yr, not PIT-labelled [BM] | ✗ 3-8 yr [BM] | ◐ BQL point-in-time queries exist [DK] |
| Estimates (forward consensus) | ✗ rejected by owner [inv] | ✓ FactSet consensus [BM] | ✓ 10-yr est (Plus+) [BM] | ✓ 1-5 yr fwd [BM] | ✗ [BM] | ✓ deep [DK] |
| Transcripts/filings search | ✗ | ✗ not offered [BM] | ✓ search [BM] | ✓ full history, CapIQ [BM] | ✗ | ✓ [DK] |
| Screener builder | ✗ fixed boards only [BM] | ✓ 400+ fields, Pine Screener [BM] | ✓ 5,900+ criteria [BM] | ✓ "thousands" [BM] | ✓ ~70 filters, core product [BM] | ✓ FQL/BQL [DK] |
| Saved screens | ◐ URL state, not named [inv] | ✓ watchlists/alerts by tier [BM] | ✓ dashboards [BM] | ✓ 10→unlimited [BM] | ✓ presets 50/200 [BM] | ✓ [DK] |
| Alerts | ✓ shipped today, ntfy [inv] | ✓ 3→1,000, webhooks [BM] | ✓ price/tech/valuation-crossing [BM] | ◐ weak, news digests [BM] | ✓ unlimited, Elite [BM] | ✓ any field/condition [DK] |
| Charting | ◐ links out to TradingView [BM] | ✓ category-defining [BM] | ✓ strong multi-asset [BM] | ◐ basic, 2026 upgrade [BM] | ◐ static free/Elite intraday [BM] | ◐ good, not the draw [DK] |
| Factor/risk lens | ✗ planned, §5 #8 | ✗ | ◐ limited [DK] | ✗ | ◐ correlations tool [BM] | ✓ PORT/attribution [DK] |
| Portfolio analytics (live book) | ✗ paper book only [inv] | ◐ watchlists/paper trading [BM] | ✓ tracking free, analytics paid [BM] | ◐ tracking only [BM] | ◐ portfolios 50/100 [BM] | ✓ full PORT [DK] |
| Signal research/backtest | ✓ train/test + "no edge" labels, unique [BM §4] | ◐ Pine tester, user-coded [BM] | ✗ | ✗ | ✗ removed (HTTP 410) [BM] | ◐ exists, no honesty labels [DK] |
| Options analytics + history | ◐ chains/Greeks live; archive not yet charted [inv] | ◐ shallow chains [BM] | ✗ waitlist page [BM] | ✗ | ◐ delayed quotes/export [BM] | ✓ full surface [DK] |
| Alt data (insider/13F/short/borrow/congress) | ✗ short interest collected, not shown [inv] | ◐ [DK] | ✗ | ◐ ownership only [BM] | ◐ insider via alerts [BM] | ✓ [DK] |
| Macro/calendar | ✓ 7 faces (grid/countries/FX/gauges/commodities/crypto/bonds) [inv] | ✓ 60+ agencies + calendar [BM] | ✓ FRED + Trading Economics [BM] | ✗ | ◐ calendar + heat maps [BM] | ✓ deepest available [DK] |
| AI assistant / GenAI research | ✗ rejected, usage-billed [R1 notes] | ✗ | ✗ | ✗ | ✗ | ◐ unverified [DK] |
| API/export | ✓ full pipeline ownership [BM] | ◐ webhooks + Pine, no data API [BM] | ✗ none [BM] | ✗ scraping = ban [BM] | ✓ Elite CSV API [BM] | ✓ BQL/BPIPE [DK] |
| Mobile | ✗ no layout yet | ✓ | ◐ [DK] | ◐ [DK] | ◐ [DK] | ✓ Bloomberg Anywhere [DK] |
| Valuation modeling (reverse-DCF at scale) | ✓✓ ~16.4k names × 22 mkts, per-mkt WACC/ERP/tax, unique [BM] | ✗ | ✗ templates only [BM] | ◐ per-stock manual builder [BM] | ✗ | ✗ DIY Excel/BQL [BM] |
| Validation honesty ("no measured edge" labels / OOS disclosure) | ✓ unique [BM §4 H1] | ✗ | ✗ | ✗ | ✗ removed rather than disclose [BM] | ✗ no honesty labelling [BM] |
| Price / month | $0 marginal (TV+IBKR subs held) [BM] | $0-239.95 + exch. fees [BM] | $0-79 (advisor 209-299) [BM] | $0-119.95 [BM] | $0-39.50 [BM] | ~$2,500-2,700, 2-yr contract [BM] |

### Table 3B — Cockpit vs. Market Chameleon, Unusual Whales, Portfolio123, QuantConnect, moomoo

| Capability | Cockpit | Market Chameleon | Unusual Whales | Portfolio123 | QuantConnect | moomoo |
|---|---|---|---|---|---|---|
| Data breadth | 16.4k names, 22 mkts [inv] | US optionable only [BM] | US options, 11K+ tickers [BM] | ~15K US/CA/EU + delisted [BM] | US eq ~27.5K + opt/fut/FX/crypto [BM] | Asia+US retail app [DK] |
| PIT fundamentals | ◐ since 08-22 only [inv] | ✗ not PIT-labelled [BM] | ✗ thin, API only [BM] | ✓✓ FactSet PIT, 470+ metrics, 20-yr [BM] | ✓ Morningstar, 900 fields, PIT-flavored [BM] | ✗ [DK] |
| Estimates | ✗ | ✗ | ✗ | ✗ none productized [BM] | ✗ | ◐ ratings shown [DK] |
| Transcripts/filings search | ✗ | ✗ | ✗ | ✗ | ✗ | ✗ |
| Screener builder | ✗ | ✓ 18 multi-leg strategy types [BM] | ✓ options + stock screeners [BM] | ✓✓ 470+ metrics, ranking systems [BM] | ✓ code-based [BM] | ◐ [DK] |
| Saved screens | ◐ URL state | ◐ [DK] | ✓ saved flow filters 10/unl [BM] | ✓ saved ranking systems [BM] | ✓ saved algorithms [BM] | ◐ [DK] |
| Alerts | ✓ shipped today | ◐ unusual-activity, delivery unverified [BM] | ✓✓ 25/unl, email/SMS/Discord [BM] | ◐ weekly emails only [BM] | ✓ email/SMS/webhook/Telegram [BM] | ◐ [DK] |
| Charting | ◐ links out | ◐ [DK] | ✓ 1-min SPX exposure charts [BM] | ◐ [DK] | ◐ via backtest reports [DK] | ✓ mobile-first [DK] |
| Factor/risk lens | ✗ | ✗ | ✓ GEX/DEX/Vanna/Charm (options-Greek dealer-exposure metrics) [BM] | ◐ via ranking systems [DK] | ◐ code your own [DK] | ✗ |
| Portfolio analytics | ✗ paper only | ◐ watchlists, rest unverified [BM] | ◐ portfolios, no risk metrics [BM] | ✓ live routing to Tradier/IBKR, Sharpe/Sortino [BM] | ✓✓ live algo trading is the product [BM] | ✓ brokerage app view [DK] |
| Signal research/backtest | ✓ train/test + honesty labels | ✓ 30+ strategies × 12 earnings, implied-vs-actual [BM] | ✗ zero hit-rates published [BM] | ✓✓ sims w/ slippage, delisted names, ML+holdout [BM] | ✓✓✓ survivorship-free from 1998, OPRA from 2012 [BM] | ✗ |
| Options analytics + history | ◐ archive uncharted | ✓✓ IV rank/history since 2014, earnings crush [BM] | ✓✓ real-time flow, dark pool [BM] | ✗ none [BM] | ✓ backtestable chains + Greeks/IV [BM] | ◐ [DK] |
| Alt data | ✗ | ✗ | ✓ dark pool, congress trades [BM] | ✗ | ✗ | ✓ order-size-segmented capital flow [R1] |
| Macro/calendar | ✓ 7 faces | ◐ calendars only [BM] | ◐ econ calendar [BM] | ✗ minimal [BM] | ✓ FRED 560 series free [BM] | ◐ [DK] |
| AI assistant | ✗ rejected | ✗ | ✗ | ◐ AI Factor blends ML models in, not GenAI chat [R1] | ✗ | ✗ [DK] |
| API/export | ✓ | ◐ CSV export only [BM] | ✓✓ 100+ endpoints, first-party MCP server [BM] | ✓ API + DataMiner [BM] | ✓✓✓ Python/C#, self-host LEAN [BM] | ✗ none known [DK] |
| Mobile | ✗ | ◐ [DK] | ✓ [DK] | ◐ [DK] | ◐ [DK] | ✓✓ mobile-first [DK] |
| Valuation modeling | ✓✓ unique | ✗ | ✗ | ✗ DIY via formulas [BM] | ✗ you code it [BM] | ✗ |
| Validation honesty | ✓ unique | ◐ shows losing strategies as data, not verdicts [BM §4 H1] | ✗ | ◐ [DK] | ◐ OOS possible, not labelled "no edge" [DK] | ✗ |
| Price / month | $0 marginal | $0-99 (second-hand pricing) [BM] | $50-120 (+API $150-375) [BM] | $0-~200 (JS-gated page) [BM] | $0-336+ + compute nodes [BM] | $0, commissions instead [DK] |

### Table 3C — Cockpit vs. WorldQuant BRAIN, Qlib/Alphalens, OpenBB, Two Sigma Venn, AlphaSense/Fiscal.ai

| Capability | Cockpit | WorldQuant BRAIN | Qlib/Alphalens | OpenBB | Two Sigma Venn | AlphaSense/Fiscal.ai |
|---|---|---|---|---|---|---|
| Data breadth | 16.4k names, 22 mkts [inv] | ◐ unpublished [DK] | ◐ research dataset zoo [R1] | ✓✓ "if it has an endpoint, OpenBB can ingest it" [R1] | ◐ manager-uploaded [DK] | ✓ 500M+ documents (AlphaSense) [R1]; Fiscal.ai unverified [R1 #9] |
| PIT fundamentals | ◐ since 08-22 only | ◐ unconfirmed [DK] | ✓✓ "Point-in-Time database" [R1] | ◐ depends on connected source [DK] | ✗ returns-based, not fundamentals [DK] | ◐ unverified [DK] |
| Estimates | ✗ | ✗ | ✗ | ✓ via connected providers [DK] | ✗ | ◐ surfaced from sell-side docs [DK] |
| Transcripts/filings search | ✗ | ✗ | ✗ | ◐ depends on source [DK] | ✗ | ✓✓✓ core product, sentence-level citations [R1] |
| Screener builder | ✗ | ✓ alpha expression language [DK] | ✓ code-based [DK] | ✓ custom views [R1] | ✗ risk platform, not a screener | ◐ search-based discovery [DK] |
| Saved screens | ◐ URL state | ✓ saved alpha submissions [DK] | ✓ saved configs [DK] | ✓ saved dashboards [R1] | ✓ saved portfolios/scenarios [R1] | ✓ saved searches/alerts [DK] |
| Alerts | ✓ shipped today | ✗ | ✗ a library, no alerting [DK] | ◐ depends on provider [DK] | ◐ risk-threshold plausible [DK] | ✓ document/news alerts [DK] |
| Charting | ◐ links out | ◐ simulation charts [DK] | ◐ research plots [DK] | ✓ terminal-style [DK] | ✓ risk/scenario charts [DK] | ✗ document search, not charts [DK] |
| Factor/risk lens | ✗ planned | ◐ factor/alpha correlation checks [DK] | ✓✓✓ IC/turnover/returns "tear sheet" (Alphalens) [R1] | ◐ plugin-dependent [DK] | ✓✓✓ 18-factor Factor Lens + scenarios — the core product [R1] | ✗ |
| Portfolio analytics | ✗ paper only | ✗ | ◐ backtest portfolio stats [DK] | ✓ portfolio module [DK] | ✓✓ manager risk/exposure — the core product [R1] | ✗ |
| Signal research/backtest | ✓ train/test + honesty labels | ✓✓ "Sharpe ~2.03... simulated alphas" [R1] | ✓✓ Quant Model Zoo + backtest workflow [R1] | ◐ via connected engine [DK] | ◐ risk-based, not alpha backtest [DK] | ✗ |
| Options analytics + history | ◐ archive uncharted | ✗ equities-focused | ✗ equities-focused | ◐ depends on source [DK] | ✗ | ✗ |
| Alt data | ✗ | ◐ ingested internally, not user-facing [DK] | ✗ | ✓ aggregates connectors [DK] | ✗ | ◐ expert calls/transcripts [DK] |
| Macro/calendar | ✓ 7 faces | ✗ | ✗ | ✓ macro modules [DK] | ◐ macro scenario shocks [DK] | ◐ macro research docs [DK] |
| AI assistant | ✗ rejected | ✗ | ✗ | ✓✓ "Your AI, on your data" [R1] | ✗ | ✓✓✓ GenAI, cited, "no hallucinations" claimed [R1]; Fiscal.ai ships API/MCP into Claude/ChatGPT [R1] |
| API/export | ✓ | ✓ submission API [DK] | ✓✓ open-source library [R1] | ✓✓ connect-anything [R1] | ✓ institutional API [DK] | ✓ Fiscal.ai API/MCP [R1] |
| Mobile | ✗ | ✗ | ✗ a library | ◐ [DK] | ◐ [DK] | ✓ [DK] |
| Valuation modeling | ✓✓ unique | ✗ | ✗ | ◐ DIY via connected models [DK] | ✗ | ✗ |
| Validation honesty | ✓ unique | ◐ marketing Sharpe, not a self-critique [DK] | ◐ tear sheets are honest-by-design, but it's a library not a labelled verdict [R1/DK] | ✗ aggregator, not a signal source | ✗ risk tool, not signal validation | ✗ |
| Price / month | $0 marginal | ◐ free to use; WorldQuant pays for accepted alphas [DK] | $0, open source [R1] | ◐ free tier + paid Workspace, price not fetched [DK] | ◐ institutional, not published [DK] | ◐ enterprise, not published [DK] |

**Reading the matrix:** the Cockpit is the only ✓✓ on valuation modeling and validation honesty across all 16
columns, and the only column with alerting *and* a 22-market reverse-DCF *and* an honesty label at $0
marginal cost. It is last or near-last on portfolio analytics, factor/risk lens, screener builder, and AI
assistant/GenAI research — the four rows §5 spends the most recommendations on.

---

## 4. Gap status table

Status against the 09-01 benchmark's gap list, plus the ROADMAP's own open items, as read on 2026-09-25.
"DONE/BUILT" needs no new recommendation below; "OPEN/PARTIAL/BLOCKED" items map to a spec in §5 where one
exists, or to a ROADMAP §5 model where the fix is a model, not a UI feature.

| Gap | Status | Detail | Maps to |
|---|---|---|---|
| Alerting | **DONE** | ntfy, owner-approved, shipped today | closed — not re-recommended |
| Portfolio / live-book lens | OPEN | no risk layer against the live IBKR book | §5 #1 |
| Saved views | PARTIAL | URL state only, no named/persisted screens | §5 #8 |
| Historical option chains | PARTIAL | archive exists (India 164MB/36 sessions, US 122k contracts, IV since 2024-08); no chart | §5 #4 |
| Payload size | PARTIAL | 160MB public; valuation_models.json 20.2 MiB near the 25 MiB Cloudflare Pages cap | backend Part 3, step B0 (not a UI recommendation — engineering already scoped there) |
| DCF vs. forward returns | **DONE** | 0/624 cells significant → Capital valuation columns demoted to descriptive-only | closed — the finding itself is what §5 #3 (time machine) makes visible as a receipt |
| Time machine (as-of dates) | OPEN | valuation_history running since 08-22 but no as-of view | §5 #3 |
| Same-sector, 20-markets scatter | PARTIAL | building blocks exist, no chart | folded into §5 #7 (Company view v2) |
| Return attribution | BUILT, NOT ON | attribution.json published (15.4k rows), read by no page, reruns unscheduled | §5 #2 |
| Money flows (not percentages) | OPEN | no dollar-flow view by sector/market | folded into §5 #9 (rotation visuals) |
| Distributions / cones | OPEN | no implied-vs-realized move cones, no Req g distributions | folded into §5 #4 (options) and §5 #7 (Company view v2) |
| Regime-conditioned base rates | PARTIAL | options vol-regime cells already do this; not generalized elsewhere | depends on §5 #14 (regime model) |
| Event windows (CPI/FOMC/earnings) | OPEN | fomc_study.py precedent exists; not generalized | §5 #13 |
| ETF bridge | OPEN | no ETF mapped to country/sector rows | §5 #12 |
| Crash-odds model | RETIRED | AUC 0.552 (barely above a coin flip) — correctly not shipped | closed, no recommendation |
| Realized-vol forecaster (M-019) | VALIDATED, NOT DEPLOYED | beats naive at 5/21/63 days, p ≤ 2.2e-8 | feeds §5 #4 (options history/vol cones) once wired in |
| Regime model | OPEN | ROADMAP §5 model 3; needs 25-yr gauge rebuild from index bars | §5 #14 |
| US point-in-time sector ranker | OPEN | ROADMAP §5 model 4; needs a PIT SEC XBRL panel | gated on backend step B5 (warehouse); not re-spec'd here — full spec already in ROADMAP §5 |
| Country relative-return model | OPEN | ROADMAP §5 model 5; needs a 20+ year country panel | gated on backend step B5; not re-spec'd here — full spec already in ROADMAP §5 |
| Earnings-move model | BLOCKED | no earnings-date history to train against | unblocked by §5 #5 (earnings ledger) |
| M-022 India/Korea shadow lists | SHIPPED, NOT SURFACED | validated, live only in Model Hub | owner decision — see §7 |
| Crypto + commodities faces | **DONE** | shipped as Macro faces | closed |
| Bonds | **DONE, beyond plan** | 7 tabs, TRACE + EU bonds, ratings, market-implied rating | closed |
| Australia + China A | **DONE** | 22 markets, 91.9% of world cap | closed |
| Saudi Arabia | BLOCKED | no TradingView 10-year sovereign yield | no workaround found; leave blocked |

---

## 5. Recommendations, ranked

Re-ranked from the plan's preliminary 15 (each block says "held" or "moved" with why). Numbers in
parentheses after each title are the plan's original rank. "✓" on a plan item meant "no new data source
needed" — most of the top-ranked items below inherited that mark; it is the main reason they moved up.

### 1. Portfolio & risk lens, private/localhost only (was #5 — **moved up 5→1**)

Alerting (the benchmark's #1 gap) shipped today, which makes this the largest remaining *proven* gap —
`COMPETITIVE_BENCHMARK.md` §5 called it "proven at every price point" a month ago and nothing has closed it since.

- **What the owner sees:** the live IBKR book joined to the Cockpit's own boards — exposure by market,
  sector and factor; Req g/Hurdle vs. what each holding actually delivered; historical VaR (Value at Risk —
  a "how much could this lose on a bad day/month, at some confidence level" figure) and ES (Expected
  Shortfall — the average loss *beyond* that VaR line, i.e. how bad the bad case really is); 2020/2022
  stress replays; a trade journal.
- **Decision it changes:** whether a position is sized right for the risk it actually contributes, not just
  its P/L, and whether the book matches the owner's own 70% value / 25% momentum / 5% options allocation.
- **Competitor proof:** every benchmarked platform ships some version — Koyfin (free tracking → paid
  analytics), Portfolio123 (live routing to IBKR/Tradier + Sharpe/Sortino), Composer (Sharpe/DD/CAGR),
  QuantConnect (live algo trading is the whole product), Bloomberg/FactSet (full PORT) [BM].
- **Data route + house-rules check:** IBKR **Flex Web Service** — a standalone HTTPS API returning
  pre-configured daily statements via a token, no live Gateway connection required [R1 #14, verified]. Flat
  cost, not usage-billed. The owner must generate the Flex token first (§7).
- **Effort:** 2-3 sessions.
- **Dependencies:** none technical; gated on the owner creating the Flex token.
- **Validation needed:** not a signal, so no edge test — the bar is arithmetic correctness (positions and
  P/L tie out to IBKR's own statement on a known day) before it earns a UI slot.
- **Public vs private:** **private/localhost only.** `build_public.sh` must strip it exactly as it already
  strips the paper book.

### 2. Return-attribution column, Company view (was #1 — held near the top)

- **What the owner sees:** for any name, its 1M/3M move split into "moved with the market," "moved with its
  sector," and "residual" (idiosyncratic — what's left after removing both). Worked example: a stock up 8%
  over one month, where the market was +1% and its sector +7%, has roughly 0% residual — it rode the sector,
  it didn't do anything of its own.
- **Decision it changes:** whether recent strength is a reason to look at *that company* specifically, or
  just sector beta — the exact "idiosyncratic strength" input ROADMAP §5 model 7 already earmarks for picks.
- **Competitor proof:** Two Sigma Venn's Factor Lens and Bloomberg PORT both sell attribution as a
  headline paid feature [R1, BM].
- **Data route + house-rules check:** `attribution.json` already exists (15.4k rows) — a pure "collected
  but not shown" item. Needs its nightly rerun scheduled (currently orphaned) and one Company view hook.
- **Effort:** 1 session.
- **Dependencies:** none.
- **Validation needed:** an identity check — market + sector + residual should reconstruct the total return
  to a rounding tolerance. Already how ROADMAP §5 model 7 defines it ("statistical, not ML").
- **Public vs private:** public.

### 3. Time machine: as-of dates on Markets + Δ Req g / Δ Hurdle (was #2 — held near the top)

- **What the owner sees:** an as-of date control on the Markets board. Pick 2026-08-22 and Req g / Hurdle /
  Exit× render as they were computed that day, next to today's value and the delta. Worked example: "XYZ's
  Req g was 9% on Aug 22, is 14% today — the market now demands roughly 50% more growth than it did five
  weeks ago."
- **Decision it changes:** turns the DCF-vs-forward-returns finding (already DONE: 0 of 624 market×sector
  cells significant) from a silent column demotion into a checkable receipt — "here is what the model said
  then, here is what happened since" — which is the honesty behavior that differentiates the platform.
- **Competitor proof:** Portfolio123's point-in-time discipline and Bloomberg's as-of queries are the paid
  version of this same capability [BM].
- **Data route + house-rules check:** `valuation_history.parquet`, already running since 2026-08-22 — no
  new source.
- **Effort:** 1-2 sessions.
- **Dependencies:** none (works directly off the parquet; can move onto DuckDB warehouse views later, once
  step B5 ships, without needing to wait for it now).
- **Validation needed:** none new — it is a viewer over history that has already been honestly tested.
- **Public vs private:** public.

### 4. Options history faces (was #15 — **moved up 15→4**)

Re-ranked because, on inspection, this item's data collection is essentially finished — like #2, it turned
out to be closer to a "collected but not shown" item than a "new data source" item, even though the plan's
own ✓ marks didn't flag it that way.

- **What the owner sees:** two new option-analytics faces — India NSE skew/term-structure history (the
  platform's longest options archive: 36 sessions, 164MB of chains) and a US implied-volatility-rank history
  (673 names, since 2024-08) — charted the way Market Chameleon charts "IV rank" and "IV vs HV" today.
- **Decision it changes:** whether an option's current pricing (its implied volatility) is cheap or rich
  *relative to its own history*, not just a single day's snapshot — missing context behind every Strategy
  Board recommendation today.
- **Competitor proof:** Market Chameleon charges $69-99/mo specifically for "what actually happened the last
  12 times" on IV and earnings moves; its IV history (since 2014) is the one depth dimension this report
  flags the Cockpit still trails on [BM, R1 #20 verified].
- **Data route + house-rules check:** `india_options_chains` (164MB, 36 sessions), `chain_history` (122k US
  contracts), `iv_history` (673 names since 2024-08) — all already collected from IBKR/TradingView, zero new
  data cost.
- **Effort:** 2 sessions.
- **Dependencies:** none technical; most valuable once the US options Gateway is stable again (stale since
  09-15 per the inventory), though the India board alone justifies shipping now.
- **Validation needed:** spot-check a handful of charted IV-rank points against raw `chain_history` rows by
  hand before shipping — the ordinary bar for any new chart over historical data, not a full edge test.
- **Public vs private:** public (the India NSE board is already public; nothing here is book-specific).

### 5. Earnings ledger (was #3 — held)

- **What the owner sees:** nothing directly yet — this is plumbing. Append each name's next-earnings-date
  read nightly instead of overwriting it, so a real earnings-date history starts accumulating.
- **Decision it changes:** none by itself. It stays in the top 5 because it is the cheapest possible way to
  unblock two separately-valuable, currently-BLOCKED items at once: event windows (§5 #14) and the
  earnings-move model (`ROADMAP_2026H2.md` §5, model 6).
- **Competitor proof:** Market Chameleon's 12-quarter implied-vs-actual-move tables are the shipped version
  of what an earnings ledger eventually enables [BM].
- **Data route + house-rules check:** diff `universe.csv` nightly instead of overwrite → parquet; optionally
  backfill US history via EDGAR 8-K filings (free; `SEC_CONTACT` is already wired per the inventory).
- **Effort:** tiny — well under 1 session.
- **Dependencies:** none. Everything downstream depends on it.
- **Validation needed:** none for the ledger itself; validation applies later, to whatever model consumes it.
- **Public vs private:** public (a data field, not a view).

### 6. Signal Lab (was #4 — **moved down 4→6**, the one genuine infrastructure dependency)

Still arguably the single most powerful feature in this report, but honestly sequenced behind five items
that need no new backend, because it structurally cannot ship before the backend rebuild's warehouse step.

- **What the owner sees:** pick any column on any board, get quintile forward returns (split the universe
  into 5 equal-sized buckets by that column's value, show what each bucket actually returned next), rank IC
  (information coefficient — the correlation between a signal's rank and the forward-return rank; the
  standard rough measure of whether a signal orders winners over losers at all), decay (how fast the edge
  fades as the holding period lengthens), and turnover — sliced by market, sector and regime, with a
  Benjamini-Hochberg correction (a standard statistical adjustment for testing many signals at once, so
  "significant" results aren't just false positives from trying enough combinations) and a deflated Sharpe
  ratio (a Sharpe ratio — return per unit of risk taken — adjusted down for how many variants were tried).
- **Decision it changes:** whether to trust any new column or model *before* it earns a UI slot — generalizes
  the one-off edge-lab scripts that already produced the "no measured edge" labels into a reusable workbench.
- **Competitor proof:** the most direct parallel in the whole report — WorldQuant BRAIN (alpha simulation,
  "Sharpe ~2.03" on simulated alphas), Microsoft Qlib + Alphalens (IC/turnover/returns "tear sheets"),
  Portfolio123 (PIT sims with holdout) [R1, BM].
- **Data route + house-rules check:** `ohlcv` (34.9M bars since 1990) + `valuation_history` (point-in-time
  since 08-22, with n disclosed) — both already collected — via the new DuckDB warehouse (one queryable
  layer over the existing parquet/JSON, no data duplication).
- **Effort:** 3-4 sessions.
- **Dependencies:** **backend step B5 (warehouse) must ship first.** This is the only recommendation in this
  report genuinely blocked on new infrastructure.
- **Validation needed:** the tool itself performs the validation step for everything else; its own bar is
  just correctness (spot-check IC/decay math against a hand-computed example).
- **Public vs private:** private first, as a research tool; specific validated outputs can graduate to
  public columns later, under the same standard as everything else on the platform.

### 7. Company view v2 (was #6 — held)

- **What the owner sees:** extends today's shipped peer work — a long-history price chart with event
  markers (TradingView's open-source Lightweight Charts, Apache 2.0 licensed — attribution is the only
  obligation [R1 #19 verified]); volatility cones (implied vs. realized move bands, fed by the validated
  M-019 forecaster); peer quadrants (growth × margin, ROIC × reinvestment); peer-rank history over time; a
  supply-chain map drawn from the existing watchlist taxonomy.
- **Decision it changes:** whether a name's peer-relative standing is new or has persisted — turns today's
  one-time snapshot into a trend.
- **Competitor proof:** Bloomberg SPLC (supply-chain mapping), FactSet Revere, Koyfin and Market Chameleon
  dashboards each cover part of this; no retail competitor combines all of it for one name [BM].
- **Data route + house-rules check:** `ohlcv`, `iv_history`, `rv_forecast` (M-019 output), `valuation_history`,
  and the existing watchlist files — all already collected, no new source.
- **Effort:** 2-3 sessions.
- **Dependencies:** none blocking; event markers are better once the earnings ledger (§5 #5) exists.
- **Validation needed:** none new for the display layer; the vol cones inherit M-019's existing validation
  (beats naive realized-vol forecast at 5/21/63 days, p ≤ 2.2e-8).
- **Public vs private:** public.

### 8. Screener builder + saved screens + command palette (was #7 — held)

- **What the owner sees:** an ad-hoc filter builder over the Markets arrays (additive, not a replacement for
  the fixed verdict-first boards), named saved screens, and a Cmd/Ctrl-K command palette to jump to any
  ticker, tab, column or glossary entry.
- **Decision it changes:** how fast a specific question gets answered — e.g. "every name that just crossed
  into WL_15 buy-tier with Req g under 8%" — without manually paging through boards.
- **Competitor proof:** every terminal-class competitor monetizes exactly this — Finviz's screener is its
  core product, TIKR sells 10→unlimited saved screens, Koyfin ships 5,900+ filter criteria [BM].
- **Data route + house-rules check:** the existing Markets arrays; screens saved in browser localStorage plus
  a shareable, URL-encoded link — the link carries the *screen definition*, never a personal watchlist,
  which respects the owner's standing rejection of watchlists-in-URLs.
- **Effort:** 2-3 sessions (a new module, not an app.js edit — app.js stays frozen until backend milestone M8).
- **Dependencies:** none.
- **Validation needed:** none in the statistical sense — a UX tool, not a signal; correctness bar is that a
  filter returns the same rows as the equivalent manual read of the board.
- **Public vs private:** public.

### 9. Factor lens (was #8 — held)

- **What the owner sees:** daily factor returns per market — size, value, momentum, quality, low-volatility
  — per-stock factor exposures, and a plain "what's working right now" readout.
- **Decision it changes:** whether a stock's move belongs to a broad, known factor (e.g. "cheap stocks are
  working this month") rather than the stock itself — a second, complementary lens to return-attribution
  (§5 #2), which splits by market/sector instead of by factor.
- **Competitor proof:** Two Sigma Venn (18-factor Factor Lens, the core paid product) and institutional Barra
  models are the paid version of this [R1, DK].
- **Data route + house-rules check:** `ohlcv` + fundamentals, both already collected.
- **Effort:** 2-3 sessions.
- **Dependencies:** cleaner with the DuckDB warehouse (§5 #6) but does not strictly require it.
- **Validation needed:** factor definitions need the same train/test discipline as any other signal before
  a "this factor is working" verdict earns a UI slot — route it through Signal Lab (§5 #6) once that exists,
  or edge-lab in the meantime.
- **Public vs private:** public.

### 10. Rotation visuals (was #9 — held)

- **What the owner sees:** a Relative Rotation Graph (RRG — a scatter plot with two axes: how strong a
  sector/market is relative to a benchmark, and whether that relative strength is accelerating or fading) for
  sectors × markets; dollar flows (splitting a change in float-adjusted market cap into a price effect and a
  shares-outstanding effect); breadth internals (what fraction of names are actually participating in a move).
- **Decision it changes:** whether a sector/market's move is broad and accelerating (rotate in) or already
  fading (avoid chasing it) — a faster read than paging through the existing composites one at a time.
- **Competitor proof:** StockCharts' RRG charts are a named, verified feature [R1 #18]; moomoo's segmented
  capital-flow view is the Asia-retail analogue [R1].
- **Data route + house-rules check:** existing composites; no new source.
- **Effort:** 2 sessions.
- **Dependencies:** none.
- **Validation needed:** none beyond correctness of the two-axis math (RS-Ratio, RS-Momentum) — this is a
  visualization of existing, already-shown numbers, not a new signal claim.
- **Public vs private:** public.

### 11. Short-side risk (was #10 — held)

- **What the owner sees:** a FINRA short-interest history (free, public) surfacing the platform's own
  already-validated finding that high short interest predicts *underperformance*, not squeezes (t ≈ −11.2,
  per memory) — plus IBKR borrow fee/availability where it can be sourced cleanly.
- **Decision it changes:** whether heavy short interest in a name is a reason for caution (the measured
  finding) rather than a squeeze setup (the popular but unvalidated narrative) — directly corrects a common
  misread with the platform's own evidence.
- **Competitor proof:** Fintel, Ortex, iBorrowDesk and moomoo all sell this as a standalone product [BM, R1].
- **Data route + house-rules check:** FINRA short-interest data is free and public. The IBKR side needs a
  terms check first: the 2026-09-25 verification lane could locate IBKR's short-availability FTP files
  (`usa.txt` etc. on ftp2/ftp3.interactivebrokers.com) but **could not locate or confirm their usage terms**
  [R1 #13 — row itself verified; the terms sub-claim specifically was not] — read those terms (or ask IBKR)
  before shipping this file's data, not after.
- **Effort:** 1-2 sessions.
- **Dependencies:** the IBKR terms check above; FINRA side has none.
- **Validation needed:** the underperformance flag is already validated (t ≈ −11.2, per memory); showing it
  is presentation, not new research. Any *new* derived signal built on top of it would need its own test.
- **Public vs private:** public, once the IBKR terms check clears; FINRA-only version can ship regardless.

### 12. Glossary tooltips + lineage (was #11 — held)

- **What the owner sees:** every column header gets a hover tooltip — plain-English definition, a worked
  numeric example, its data source, its as-of date, and its sample size (n) where relevant.
- **Decision it changes:** whether a column can be trusted or acted on without leaving the page to ask what
  it means — supports the platform's own house style (plain English, jargon defined inline) at the UI level,
  not just in reports like this one.
- **Competitor proof:** Koyfin and TIKR both ship inline metric definitions as a stated feature [BM].
- **Data route + house-rules check:** one shared `docs/glossary.yaml`, also consumed by the backend rebuild's
  handbook chapter 11 (generated, not hand-written) — building it once serves both.
- **Effort:** 1 session.
- **Dependencies:** best sequenced alongside the handbook milestone (M5) so the glossary is written once, not twice.
- **Validation needed:** none (documentation, not a signal).
- **Public vs private:** public.

### 13. ETF bridge (was #14 — **moved up 14→13**, ahead of two costlier items)

Re-ranked slightly above event windows and the regime model: it is cheap (1-2 sessions), needs no new data
source, and it is the only recommendation that makes two entire markets (China A, and Saudi if it ever
un-blocks) actionable rather than analytics-only.

- **What the owner sees:** every country and sector row mapped to a tradable US-listed ETF, plus a small ETF
  board.
- **Decision it changes:** turns an analytics-only market or sector view into something the owner can
  actually act on through IBKR, instead of a read-only comparison.
- **Competitor proof:** Koyfin and TradingView both map country/sector views to tradable instruments [BM].
- **Data route + house-rules check:** TradingView scanner's `fund` type (33% of the US scanner, 6,585 lines,
  already probed and currently excluded from the universe per `ROADMAP_2026H2.md` §7).
- **Effort:** 1-2 sessions.
- **Dependencies:** none.
- **Validation needed:** none beyond correctly mapping each row to its ETF (a data-quality check, not an
  edge test).
- **Public vs private:** public.

### 14. Event windows (was #12 — **moved down 12→14**, behind its own dependency)

- **What the owner sees:** studies of what happens around CPI releases, FOMC meetings, and earnings seasons,
  across all 22 markets; also a "rating change → stock reaction" study using the bonds rating histories.
- **Decision it changes:** whether a specific macro or company event has historically mattered for a given
  name/sector/market, with an actual measured base rate instead of a guess.
- **Competitor proof:** Bloomberg's event-study tooling is the institutional version of this [BM/DK].
- **Data route + house-rules check:** `macro_history` (677 series, already collected), `ohlcv`, bonds
  `rating_hist` (1,883 issuers) — all in hand. The earnings-season leg needs the earnings ledger (§5 #5)
  first, which is why this item sits below it despite being on the plan's original list at #12.
- **Effort:** 2 sessions.
- **Dependencies:** §5 #5 (earnings ledger) for the earnings-season leg; the CPI/FOMC/rating legs can start now.
- **Validation needed:** the same train/test + Benjamini-Hochberg discipline as any other base-rate claim,
  per `ROADMAP_2026H2.md` §5's standing rule — `fomc_study.py` from June is the existing precedent to extend.
- **Public vs private:** public.

### 15. Regime model (was #13 — **moved down 13→15**, the largest remaining dependency)

- **What the owner sees:** every hit-rate cell on the platform shown conditioned on the current market
  regime (risk-on/risk-off), the way options vol-regime cells already work — generalized everywhere else.
- **Decision it changes:** replaces hand-set thresholds with a measured, regime-aware base rate — e.g. "this
  setup wins X% of the time, but only Y% in a risk-off regime," instead of one blended number.
- **Competitor proof:** institutional macro desks build regime overlays like this routinely; no retail
  competitor in this pass ships one openly [DK].
- **Data route + house-rules check:** TradingView websocket history to rebuild the 16 gauges back 25 years
  (today's gauge history is only ~2 years) — a Hidden Markov / Gaussian-mixture model (a standard way to
  infer a small number of unobserved "regimes" — like risk-on/risk-off — from observed data) on the result.
- **Effort:** 3 sessions; ships as a Model Hub card, per `ROADMAP_2026H2.md` §5 model 3.
- **Dependencies:** the 25-year gauge rebuild is the long pole — the largest single data-engineering task of
  any item in this report, which is why it ranks last despite being conceptually simple.
- **Validation needed:** regime-conditional hit rates are already measured for options; this generalizes
  them, so it needs transition-matrix stability checks (does the model's notion of "regime" stay consistent
  over time) before every other tab's base rates start depending on it.
- **Public vs private:** public.

### Also recommended, smaller

- **CSV export + a print/PDF stylesheet** for any board and the Company view. Trivial engineering, no data
  cost; Finviz Elite's CSV export API is the closest competitor precedent [BM].
- **A mobile layout for Home and Company.** No competitor in this class is desktop-only; moomoo (mobile-first)
  and TradingView (full app) are the sharpest contrast [R1/DK]. Effort: 1-2 sessions once app.js's per-tab
  split (backend milestone M8) makes the relevant code easier to touch in isolation.
- **A daily brief written from templates — the "AI with receipts" idea, but at $0 marginal cost.** Built from
  Home's existing diff engine and the alerts feed, pushed by ntfy: plain sentences assembled from
  pre-written templates and real numbers ("XYZ crossed into WL_15 buy-tier; Req g fell from 11% to 8% over
  5 sessions"), each with its source column named inline — no LLM call, so it cannot violate the no-usage-
  billed-data rule. AlphaSense's sentence-level citations and Fiscal.ai's API/MCP-into-Claude pattern [R1]
  are the paid-AI version of "receipts, not prose"; the template approach gets the receipts without the
  usage-billed generation. A genuine LLM-narrated version (reading the day's numbers and writing prose about
  them) is a later option worth revisiting only if a **local model** (run on the owner's own hardware, so
  there is no per-call bill) becomes practical — not recommended now, and not recommended as an API-billed
  feature under any circumstance the house rules currently allow.

---

## 6. Not recommended

Consolidates the plan's list with the fuller owner-rejection set from the 2026-09-25 inventory. None of
these are re-opened by this report.

| Item | Reason |
|---|---|
| Fair value / upside / consensus / price targets; DCF or REER/PPP fair values | Owner rejected outright. Every model on the platform is inverted instead (implied growth/hurdle vs. delivered), never a target price. |
| Blended cross-family scores; new composite technical scores | Owner rejected. Verdict-first design keeps each family's honesty separate rather than averaging a validated result into an unvalidated one. |
| More technical scanners | 5 already ship as context-only; no measured edge was found for any of them (candles 0/15, patterns 0/36). Adding more repeats a result already returned. |
| Intraday / real-time data | This is where every competitor's marginal cost lives (TV per-exchange fees, Market Chameleon/Finviz feed add-ons, Unusual Whales' whole pricing ladder). EOD + in-session options is the correct trade under the no-usage-billed-data rule — Koyfin charging $299/mo and still serving non-US EOD is the supporting datum [BM §5]. |
| Paid or metered option/data history; bought option history | Conflicts directly with the no-usage-billed-data house rule. The in-house archive (`chain_history`, `india_options_chains`) gets there at $0, just slower. |
| Persisting streamed greeks; Heston/SABR pricing models | Owner rejected. The Bjerksund-Stensland model already in use is judged sufficient for the option structures currently scored; Heston/SABR (option-pricing models with more free parameters than this scale of data can reliably fit) would add complexity without a demonstrated need. |
| Put/call ratio or open interest as standalone signals | Owner rejected as *signals* — shown as context elsewhere is fine, treated as a verdict is not. |
| Warrants | Not reachable via TV + IBKR (zero rows of type warrant/right/unit across all 8 equity-market endpoints tried, per `ROADMAP_2026H2.md` §7). Singapore's options-free market is the one place they'd matter most, but the options sleeve is only 5% of the owner's stated allocation. |
| Turkey | Hyperinflation poisons the WACC (weighted-average cost of capital, the discount-rate family) calculation. |
| Printed agency letter grades; PMI/BCOI levels used directly [DK] | Owner rejected; the bonds board already computes a market-implied rating instead of quoting agency letters directly, and raw single-series macro levels are superseded by the platform's composite gauges — the same "don't show an unvalidated shortcut next to a validated one" logic as the blended-score rejection. |
| Heat-map recolouring | Tried (a CVD-safe palette) and explicitly reverted 2026-09-17 — "looked worse, wall of colour." Keep the original subtle red/green. |
| Watchlists in URLs | Owner rejected. Saved *screens* (§5 #8) are fine to encode in a shareable URL; personal watchlists are not. |
| In-site LLM chat / AI assistant on usage-billed API calls | Conflicts with the no-usage-billed-data rule. Addressed instead by the $0 template-based daily brief (§5, smaller items); a local-model option is a later possibility, not a current recommendation. |

---

## 7. Owner decisions needed

1. **COT and economic-calendar sources.** CFTC's Commitments of Traders report (a free weekly reading of who's
   long/short in futures markets) and standard econ calendars are official and free, but sit outside the
   TV+IBKR house rule. Decide whether to carve out a narrow exception for specific free, official sources, or
   hold the line at TV+IBKR only.
2. **IBKR Flex token.** Required to build §5 #1 (portfolio & risk lens). This is an account credential — only
   the owner can generate it in IBKR account management; this report does not attempt it and no assistant
   session should ever be asked to enter or hold it.
3. **M-022 India/Korea shadow lists going public.** They are validated but currently paper-tracked (SHADOW)
   inside Model Hub only. Decide whether they graduate to a visible pick list on a public tab, or stay
   internal until more forward history accumulates.
4. **IBKR short-interest/borrow file terms.** The 2026-09-25 verification lane confirmed IBKR's
   short-availability FTP files exist (ftp2/ftp3.interactivebrokers.com) but its fetch could not locate their
   usage-terms text [R1 #13]. Decide whether to read/confirm those terms (or ask IBKR directly) before §5 #11
   ships its IBKR leg, ship the FINRA-only version now and hold the IBKR leg, or accept the risk as-is.
5. **Regime model scheduling.** Its 25-year gauge rebuild is the single largest data-engineering task in this
   report (§5 #15). Decide whether to schedule it now alongside the backend rebuild's middle milestones, or
   defer it — nothing else in this report depends on it, so deferring costs nothing but the wait.

---

## 8. Build order mapped to backend milestones

The parallel backend engagement (Part 3 of the plan this report was commissioned from) defines milestones
M0-M8; **M3 ships the DuckDB warehouse (step B5)**, the one dependency any item below actually needs. Most
of this report's recommendations do not require the backend rebuild at all — they can start as soon as
someone is free to build them, in parallel with M0-M2.

| When | Item(s) | Why |
|---|---|---|
| **Now, no backend dependency** | §5 #2 return-attribution, §5 #3 time machine, §5 #4 options history faces, §5 #5 earnings ledger, §5 #8 screener/saved-screens/palette, §5 #13 ETF bridge | Each uses only data already collected and files that already exist; none touch the pipeline runner, warehouse, or app.js. |
| **Now, sequenced with M5 (handbook)** | §5 #12 glossary tooltips | Shares one `docs/glossary.yaml` with the handbook's generated chapter 11 — build it once, not twice. |
| **Now, gated on an owner action (not engineering)** | §5 #1 portfolio & risk lens (needs the Flex token, §7-2); §5 #11 short-side risk's IBKR leg (needs the terms check, §7-4) | Both are ready to build the moment the owner acts; the FINRA half of #11 can start immediately regardless. |
| **Independent engineering, any time** | §5 #7 Company view v2, §5 #9 factor lens, §5 #10 rotation visuals | No backend dependency; §5 #7's event markers improve once §5 #5 (earnings ledger) lands but don't require it to ship a first version. |
| **After §5 #5 (earnings ledger)** | §5 #14 event windows (earnings-season leg only — the CPI/FOMC/rating legs can start now) | The earnings-season study needs earnings dates to exist as history, not just as the next upcoming one. |
| **After M3 / step B5 (warehouse)** | §5 #6 Signal Lab | Explicitly "the base for Signal Lab" per the backend plan's own description of B5 — this is the one hard technical dependency in the whole report. Also unlocks `ROADMAP_2026H2.md` §5 models 4 (US point-in-time sector ranker) and 5 (country relative-return model), which already have full specs there and are not re-specified here. |
| **Largest standalone lift, schedule opportunistically** | §5 #15 regime model | Its 25-year gauge rebuild doesn't depend on the warehouse, but at 3 sessions plus a full data-engineering rebuild it is the single biggest task in this report — worth scheduling deliberately rather than fitting into a gap. |
| **Blocked on M8 (app.js split)** | none | Every recommendation here is scoped as new files/modules by design, so none wait on the app.js split — consistent with the backend plan's own rule that app.js is not touched before M8. |

---

*Compiled 2026-09-25 for the R2 lane. Extends `COMPETITIVE_BENCHMARK.md` (2026-09-01) and
`ROADMAP_2026H2.md` (2026-09-03/04). Verification backing: `state/LANE_R1.md` (18/22 claims verified, 4
unverified and left that way here). No new web research performed in this lane; all citations trace to the
three source documents above plus the 2026-09-25 read-only inventory audit supplied in the brief.*
