# COMPETITIVE_BENCHMARK — Trading Cockpit vs 10 retail platforms + institutional class

Phase 3 deliverable (ASSESSMENT_STATE). All competitor facts fetched live from public marketing/pricing/docs
pages on 2026-09-01 (no accounts, no logins, no forms). Institutional rows are characterized from domain
knowledge, **not** verified. Sourcing caveats at the end of §2.

---

## 1. Verdict

**Vs the fundamentals terminals (Koyfin/TIKR/Finviz/TradingView):** the Cockpit wins outright on valuation
modeling — the reverse-DCF axis (Exit ×, Req g, Hurdle, ROIC−WACC on ~10k names, per-market WACC) is
**empty across all ten platforms** — and on country/sector standardization and validation honesty. It loses on
fundamentals history (TIKR: 30 yrs; Cockpit: XBRL-era TTM-centric), estimates/transcripts (none), and polish.
**Vs the options specialists (MarketChameleon/UnusualWhales/OptionStrat):** wins on breadth (valuation +
options + macro in one surface) and on scoring 24 structures empirical-vs-model; loses on real-time flow (UW),
IV history since 2014 (MC), and shipped evidence — MC's 12-quarter implied-vs-actual tables exist today, the
Cockpit's options scoreboard is n=0. **Vs the quant platforms (P123/QuantConnect/Composer):** wins on
turnkey verdict-first output; loses badly on point-in-time rigor, survivorship-free history, live deployment.
**Vs institutional:** wins only on price per unit of coverage; that is the whole point.
**Three highest-leverage gaps:** (1) **alerting** — universal among all ten competitors, absent here;
(2) **portfolio/risk vs the live IBKR book** — proven value at every price point, and the data is already on hand;
(3) **validation depth** — chain history + DCF-vs-forward-returns, because the platform's honesty standard is its
moat and two whole tabs (DCF, Options Picks) currently fail it.

---

## 2. Feature matrix

### Table A — Cockpit vs fundamentals-terminal class + institutional yardstick

| Dimension | **Trading Cockpit** | Koyfin | TIKR | Finviz (Elite) | TradingView | Institutional (BBG/FactSet/LSEG) |
|---|---|---|---|---|---|---|
| Coverage / universe | 10,389 syms, 20 mkts (US full tape, Nifty 500, JP/KR/HK/TW/CA/SG, 12 EU) | "100K+ global securities", 40-country yields | 100K+ stocks, 92 countries, 136 exchanges | US-only, ~11,632 stocks | 100+ exchanges, 50+ countries, multi-asset | Global, all listed + OTC + derivatives |
| Fundamentals depth | SEC XBRL (US) + TV scanner fields; TTM-centric, no estimates/transcripts | 10-yr fin/10-yr est (Plus+); transcripts w/ search | 5→30 yrs by tier; est 1→5 yrs fwd; full transcript history (CapIQ data) | 3 yrs free / 8 yrs Elite; no est/transcripts | Statements + FactSet consensus; history depth unpublished | 20-40+ yrs, PIT, segments, est revisions, transcripts |
| Valuation modeling | **Reverse-DCF on ~10k names × 20 mkts, per-market WACC/ERP/tax** | None (templates/formulas only) | Per-stock model builder (guided + advanced); reverse-DCF taught, manual, 1 stock at a time | None | None | DIY in Excel add-in/BQL; no at-scale reverse-DCF product |
| Screening | Fixed verdict-first boards; no ad-hoc filter builder | 5,900+ filter criteria | "Thousands" of filters; 10→unlimited saved | ~70 filters, presets 50/200; the core product | 400+ fields; Pine Screener = any indicator as filter | Formula-language screening (FQL/BQL), full universe |
| Backtest / validation honesty | edge-lab train/test + BH; **"no measured edge" labels in UI** (candles 0/15, patterns 0/36) | None | None | **Removed** — backtests.ashx = HTTP 410; affiliates still sell it | Pine strategy tester (user-coded); no built-in signal validation | Backtesting modules exist; no honesty labelling |
| Options analytics | IBKR chains, VRP/skew/GEX/max-pain, 24-structure board emp-vs-model, Bjerksund-Stensland, B-L density; **no chain history yet** | None — "Options are coming" waitlist page | None | Delayed quotes + export only | Chains/quotes; shallow | Full surface: vol, exotics, OVME/OVDV-class analytics |
| Macro / country | World Bank + country boards, own-mix vs world-mix standardization, per-market discount-rate cols | Strong: FRED + Trading Economics dashboards | None (fund-ownership instead) | Calendar + heat maps only | 60+ statistical agencies, econ calendar | Deepest available; economists' forecasts |
| Portfolio & risk | Paper book only; **no risk layer** | Tracking free; analytics Premium; advisor reporting | Tracking + watchlists | Portfolios 50/100; Correlations tool | Watchlists + paper trading | Full PORT/attribution/risk models |
| Alerting | **None** | Price, technical, valuation-crossings (P/E, EV/EBITDA), news/filings; email+push; limits unpublished | Weak: news-feed digests; help center 403s, unverified | Elite: **unlimited** email+push — price, screener-match, insider, ratings, news, filings | Price/technical/watchlist: 3→1,000 by tier; webhook from Essential; watchlist-alert slots 2 (Prem)/15 (Ult) | Full: any field, any condition, mobile/terminal |
| Charting | Links out to TradingView | Strong multi-asset | Basic (2026 upgrade) | Static free / intraday+studies Elite | Category-defining | Good, not the draw |
| Data latency | EOD + some delayed; options refresh in-session only | US live/15-min mix; **non-US EOD even at $299/mo** | Delayed/EOD-class | 1-min delayed free; real-time Elite | Delayed free; real-time = per-exchange add-on fee | Real-time everything |
| Extensibility / API | **Full pipeline ownership**; arbitrary local compute | No API ("restrictions from our data providers") | No API; scraping = account termination | Elite CSV export API (screener/portfolio/groups/options/news) | No data API; outbound webhooks; Pine | Excel add-ins, BQL/BPIPE, enterprise feeds |
| Price / month | **$0 marginal** (TV + IBKR subs already held) | $0 / $39 / $79 (advisor $209-299) | $0 / $24.95 / $54.95 / $119.95 | $0 / $39.50 ($24.96 annual) | $0 / $14.95 / $29.95 / $59.95 / $239.95 + exchange fees | ~$1,000-2,700/mo/seat |

### Table B — Cockpit (column in Table A) vs options + quant class

| Dimension | Mkt Chameleon | Unusual Whales | OptionStrat | Portfolio123 | QuantConnect | Composer |
|---|---|---|---|---|---|---|
| Coverage | US optionable universe only | US options, 11K+ tickers; CME via API | US options only | ~15K US/CA/EU stocks **+ delisted names** | US eq (~27.5K), options, futures, FX, crypto | US stocks/ETFs/options; crypto killed 2026-01 |
| Fundamentals | Light; stock data ~1998, IV history 2014 | Thin (API endpoints only) | None | **FactSet, point-in-time**, 470+ metrics, 20-yr backtest data | Morningstar, 900 fields, 8K US eq, from 1998, PIT-flavored | None — price/technicals only |
| Valuation | None | None | None | None productized (DIY via formulas) | None (you code it) | None |
| Screening | Specialist screeners; 18 multi-leg strategy types | Options + stock screeners; saved flow filters 10/unl | Optimizer: forecast → ranked trades by POP | 470+ metrics, formula language, **ranking systems** | Code-based universe selection | Sort/filter blocks in symphonies |
| Backtest / validation | **30+ strategies × last 12 earnings; implied vs actual move shown** | None; no hit rates published anywhere | None (flow-history tracking only) | Strongest retail PIT: sims w/ slippage, delisted names, ML w/ holdout | **LEAN, open source; survivorship-free from 1998; OPRA minute from 2012** | Daily backtests (no delisted universe); **public OOS-since-live stats per symphony** |
| Options depth | IV rank/percentile, term structure, IV vs HV, earnings crush, blocks/sweeps | Real-time flow, GEX/DEX/Vanna/Charm, dark pool, 1-min SPX MM exposure (Max) | 50+ templates, P/L heatmaps, Greeks, model-only POP (lognormal) | None | Backtestable chains + Greeks/IV dataset | Automated CC/CSP/wheel only |
| Macro | Calendars only | Econ calendar | None | Minimal | FRED 560 series free | None |
| Portfolio & risk | Watchlists (rest unverified) | Portfolios 5/unl; no risk metrics | Saved-strategy tracking | Live strategies → **Tradier/IBKR routing**; Sharpe/Sortino | Live algo trading is the product | Auto-execution + rebalance; Sharpe/DD/CAGR |
| Alerting | Unusual-activity screens; delivery unverified | 25/unl custom flow alerts; email, SMS, **Discord webhook**, push | Flow alerts (Live Flow tier), push + Discord | Weekly rebalance emails only | Notify API: email/SMS/webhook/Telegram, 20→3,600/hr by tier | None user-configurable |
| Latency | 15-min delayed default | Real-time flow all paid tiers | Free delayed / paid real-time (flat) | EOD, nightly | Historical + real-time live nodes | Daily eval, 15:45-16:00 ET execution window |
| API | None found; CSV export | **100+ endpoints, REST+WS, first-party MCP server**; $150-375/mo | None | API + DataMiner (PIT bulk, upper tiers) | Maximal: Python/C#, self-host LEAN, REST | Free REST API; 500 req/s backtest endpoint |
| Price / mo | $0 / 39 / 69 / 79 / 99 *(second-hand)* | $50 / 75 / 120 (+API) | $0 / 39.99 / 99.99 *(second-hand)* | $0 / ~25 → ~200 *(page JS-gated)* | $0 / ~60 → ~336+ + compute nodes | $0 build+backtest / $32 Trading Pass |

**Sourcing caveats:** Market Chameleon pricing pages timed out on every attempt (figures from 2026 reviews +
own page titles); OptionStrat 403-blocks all fetching (2026 reviews, consistent); P123 pricing page is
JS-rendered (features verified first-party, prices review-sourced); TradingView USD prices cross-verified
(page geo-served INR); Unusual Whales prices captured mid-20%-off sale (list prices shown).

---

## 3. Per-platform notes

**Koyfin** — Bloomberg-style multi-asset dashboards on CapIQ data at retail prices; macro/global-yields coverage
is its real differentiator. Users pay for 10-yr fundamentals + transcript search + dashboards ($39-79).
Options module is literally a waitlist page. Non-US prices are EOD even at $299/mo — the Cockpit's 20-market
EOD posture is not unusual, it is the industry norm at every price below institutional. **Learn:** alert triggers
on *valuation* crossings (P/E, EV/EBITDA) — maps directly onto Req g / Exit × thresholds. **Can't learn:** its data
depth is a CapIQ contract, not engineering.

**TIKR** — CapIQ-grade fundamentals/estimates/transcripts at 1/10th of a seat; 30-yr history on Ultimate is the
deepest retail history seen. Teaches reverse-DCF in its blog and ships a per-stock model builder — validation that
demand exists for exactly what the Cockpit automates at 10k-name scale. Alerting is its weakest surface.
Aggressively anti-programmatic ("scraping = permanent closure"). **Learn:** the guided model UX (3 drivers:
growth/margin/exit multiple) as a per-stock drill-down from the Capital tab. **Can't learn:** history depth.

**Finviz** — the fastest US screener + heat maps; Elite ($24.96/mo annual) is the alerting benchmark: unlimited
email+push across price, **screener-match** (new symbol enters a saved screen), insider, ratings, news, filings,
one-click chart price alerts (Feb 2026). Backtesting was quietly amputated — backtests.ashx returns HTTP 410
while affiliate reviews still sell it. **Learn:** screener-match alerts are the exact pattern for "name crossed into
WL_15 buy tier"; heat-map information density. **Can't learn:** nothing on validation — it removed its only tool.

**TradingView** — already the Cockpit's charting and primary data source. As a competitor: 400+ screener fields,
Pine Screener (any community indicator as a screen filter), and tier-ladder alerting 3→1,000 with webhooks from
Essential. Watchlist-wide alerts are scarce (2 slots even at $59.95 Premium). No valuation modeling, no signal
validation, history depth unpublished. **Learn:** webhook-first alert architecture; also the Cockpit already holds
alert_create via MCP — TV can *be* the Cockpit's alert executor. **Can't learn:** social/community moat.

**Market Chameleon** — the closest prior art to the Cockpit's empirics culture: 30+ option strategies backtested
over the last 12 earnings per symbol, **implied move at the time vs actual realized**, win rates and losing
strategies shown. Users pay $69-99 for "what actually happened the last 12 times." IV history reaches only 2014;
US-only; 15-min delayed unless you pay feeds. **Learn:** per-symbol implied-vs-actual tables are the shipped
version of the IV-crush studies — and proof people pay for base rates. **Can't learn:** its decade of archived IV
is exactly what chain-archiving (Phase 0.6) has only just started collecting.

**Unusual Whales** — real-time institutional flow + dealer positioning (GEX/DEX/Vanna/Charm, dark pool,
congress trades), delivered as alerts (email/SMS/Discord webhook). $50-120/mo dashboard priced almost entirely
on alert limits + SPX GEX refresh cadence; API $150-375/mo, ships a first-party MCP server. Publishes **zero**
hit-rate stats for its signals — volume of data substitutes for evidence of edge. **Learn:** Discord-webhook alert
delivery is cheap and effective; alert limits as the pricing axis shows where users feel value. **Can't learn:**
real-time OPRA flow is a data cost the house rules exclude.

**OptionStrat** — strategy builder (50+ templates, P/L heatmaps) + flow feed, flat $39.99-99.99 with real-time
included. Its chance-of-profit is **model-only** (lognormal from IV; its own docs admit it excludes IV change and
path risk) — precisely the gap the Cockpit's empirical-vs-model board attacks. No backtester, no API. **Learn:**
the optimizer inversion (forecast → ranked trades) as a UX pattern for the strategy board. **Can't learn:** nothing
about validation — it has none.

**Portfolio123** — retail-priced point-in-time FactSet engine: 470+ metrics, ranking systems, sims with slippage
and delisted names, ML with holdout, order routing to IBKR/Tradier. This is what institutional-grade validation
costs when bought (~$83-200/mo + usage-billed ML compute). EOD, no options, near-zero TA. **Learn:** the PIT
discipline standard — the Cockpit's XBRL/TV history is *not* PIT, so long-horizon fundamental backtests are
quietly biased; say so in the UI. **Can't learn:** delisted-name coverage requires a vendor contract.

**QuantConnect** — the validation ceiling: open-source LEAN, survivorship-free equities from 1998 on the full
SIP, OPRA minute options from 2012, one-click live deployment; ~$60-336/mo + compute nodes. No screener, no
valuation, everything is code. Even its alerting (Notify API: email/SMS/webhook/Telegram) out-ships the Cockpit.
**Learn:** what "arbitrary validation" costs when you don't own history — and that the Cockpit could outsource a
one-off options-strategy backtest to QC data rather than wait years for its own archive. **Can't learn:** 28 years
of tick data.

**Composer** — visual/AI strategy builder with one-click auto-trading ($32/mo flat, $0 commissions); the
community symphony database shows **out-of-sample performance since each strategy went live, updated
daily** — the industry's closest analogue to edge-lab's train/test honesty, and it's a *marketing* feature. No
fundamentals, no survivorship handling, fixed 15:45-16:00 ET execution window. **Learn:** publishing OOS-since-
labelled performance per signal family (the forward collector already exists — Phase 0.7). **Can't learn:**
brokerage-integrated execution is out of scope for a single-user local app.

### Institutional yardstick (characterized from domain knowledge — NOT verified by browsing)

| Row | Characterization |
|---|---|
| **Bloomberg Terminal** (~$2,500-2,700/mo, 2-yr contract) | The benchmark for breadth + real-time + alerting; valuation modeling is still DIY (Excel/BQL templates) — no at-scale reverse-DCF product; the moat is the network (IB chat), not analytics honesty. No signal-validation labelling. |
| **FactSet** (~$1,000-3,000+/mo by package) | Deepest ownership/estimates/PIT fundamentals; formula-language screening across global universe; strong portfolio attribution. Valuation = templates, per-name. |
| **LSEG Workspace** (~$1,800+/mo full) | Refinitiv data estate: strongest in FI/FX/macro + news (Reuters); equity analytics behind FactSet; Eikon-successor UX. |

Common thread: even at $30k+/yr/seat, **nobody ships measured base rates, "no edge" labels, or at-scale
reverse-DCF as a product**. Institutional users build those themselves — which is what this platform is.

---

## 4. Edge analysis — five hypotheses tested against what was actually seen

**H1. Measured-base-rate honesty / "no measured edge" labelling — CONFIRMED, unique.** Zero of ten
platforms label any signal family as having no edge. Closest partials: Market Chameleon *shows* losing strategy
stats (but frames them as data, not verdicts); Composer shows OOS-since-live performance (but only for
user-made strategies, not for its own signal library). Finviz *removed* its backtester rather than show results.
The demotion of candles (0/15) and chart patterns (0/36 past BH) with the label left visible in the UI has no
commercial counterpart at any price, institutional included.

**H2. Reverse-DCF at 20-market scale — CONFIRMED, unique.** The valuation-modeling row is empty across
all ten: Koyfin/Finviz/TV/MC/UW/OptionStrat/QC/Composer have nothing; TIKR has a per-stock manual builder;
P123 could DIY it in formulas but doesn't productize it. Nobody computes implied growth / hurdle / ROIC−WACC
across ~10k names, and nobody does per-market WACC/ERP/tax at all. Caveat the platform's own records
demand: the DCF layer is **unvalidated vs forward returns** — unique and unproven are different claims.

**H3. Empirical-vs-model options probabilities — PARTIALLY REFUTED as unique.** Market Chameleon is
genuine shipped prior art: implied-vs-actual earnings moves per symbol over 12 quarters, plus 30+ strategy
backtests with win rates. OptionStrat's POP is model-only (admitted in its own docs); UW publishes no
probabilities at all. The Cockpit's version is broader (24 structures, all-condition not just earnings, VRP/GEX
context) — but MC has evidence on screen today and the Cockpit's Options Picks scoreboard is n=0. Verdict:
unique in scope, not in kind; the differentiator is unproven until the forward ledger fills.

**H4. $0 marginal data cost — REFINED, mostly confirmed.** Flat-fee subs are common (OptionStrat includes
real-time in $40; Composer is $32 all-in), so "flat cost" alone is not the edge. What no competitor offers:
this *breadth* at zero marginal cost — replicating the Cockpit's surface commercially requires roughly
TIKR Pro ($55) + Finviz Elite ($25) + Market Chameleon Total ($99) + a TV paid tier ($30), ≈ **$200+/mo,
four logins, and still no reverse-DCF or 20-market coverage**. Meanwhile Koyfin/TIKR contractually forbid the
programmatic access the Cockpit's pipeline is built on. Confirmed in the form: "$0 marginal for the union."

**H5. Full pipeline ownership enabling arbitrary validation — CONFIRMED with a real caveat.** No terminal-class
competitor allows user-side validation at all (no APIs, anti-scraping clauses). But "arbitrary validation" is
purchasable: QC sells survivorship-free 1998+ / OPRA-2012+ infrastructure, P123 sells PIT FactSet. The Cockpit
owns the pipe but not the history — no PIT fundamentals, no delisted names, options archive starting now.
Ownership is the edge only where TV+IBKR history suffices (price/vol studies, gap boards, IV-crush going
forward); for deep options backtests the honest statement is "buy a month of QC rather than wait three years."

---

## 5. Gap priorities — ranked by competitor-proven user value, with feasibility under house constraints

1. **Alerting — confirmed #1.** Universal: 9 of 10 ship it (only Composer doesn't, and it auto-trades instead).
   Proven forms to copy: screener-match (Finviz: "new name entered saved screen" → tier-crossing into
   WL_15/WL_16), valuation-crossing (Koyfin: P/E crossings → Req g / Hurdle / Exit × thresholds — no one else
   can alert on reverse-DCF because no one else computes it), flow/condition alerts with Discord/webhook
   delivery (UW), price alerts (all). *Feasibility:* high — nightly pipeline already diffs state; emit alerts from
   run_all.sh tail via email/Telegram/ntfy push at $0; TV alert_create (MCP) already available for price levels.
   EOD cadence is fine: Koyfin's valuation alerts are effectively EOD too.
2. **Portfolio & risk layer vs the live IBKR book.** Proven at every tier (Koyfin free tracking → Premium
   analytics; Composer Sharpe/DD; P123 sims + IBKR routing). *Feasibility:* high — IBKR portfolio is already
   readable flat-cost; join positions to the boards (per-position Req g, sector/country exposure, drawdown);
   paper book rails exist. Known-deferred in ASSESSMENT_STATE, but competitors say it is the #2 value surface.
3. **Saved views / URL state.** Every platform monetizes saved screens (TIKR 10/30/unlimited; Finviz 50/200;
   UW 10/unlimited) — proof users treat saved state as core value. *Feasibility:* trivial — hash-encode
   tab+filter state in the URL; no backend.
4. **Historical option chains.** MC's IV-since-2014 and QC's OPRA-since-2012 are paid proof the archive is the
   asset. *Feasibility:* structural — 0.6 archiving starts the clock at $0; buying history conflicts with
   no-per-use-billing (UW Data Shop is metered); consider a one-off QC month for any urgent study.
5. **Payload (197MB).** No competitor ships >5MB initial loads. *Feasibility:* medium — per-tab lazy loading +
   split JSONs; pure engineering, no data cost.
6. **DCF validation vs forward returns.** No competitor validates valuation signals either — open space, but the
   house standard (edge-lab before UI slots) makes this an integrity debt, not a feature race. *Feasibility:* high —
   forward collector (0.7) + quarterly IC of Req g vs realized returns.
7. **Intraday — deliberately declined.** Real-time is where every competitor's marginal costs live (TV
   per-exchange fees, MC/Finviz feed add-ons, UW's whole price ladder). Staying EOD+in-session-options is the
   correct trade under house rules; Koyfin charging $299/mo and still serving non-US EOD is the supporting datum.

---

*Compiled 2026-09-01. Competitor claims are their own; prices change; second-hand figures flagged inline.*
