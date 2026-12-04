# ROADMAP_2026H2 — markets.digantdc.com: journey, state, and the next phase
*Written 2026-09-03 (Phase 4 of ASSESSMENT_STATE.md). **BUILD STARTED 2026-09-04** on the owner's
instruction ("start building everything as per phases … push it on local host only") — live progress in
`WAVE_BUILD_STATE.md`, everything held to http://localhost:8799 by `.deploy-hold`, nothing published.
Status per wave is in §8. Original note: plan only — nothing here was built yet. Evidence: JOURNEY / INVENTORY / SPECS_DIGEST / PRODUCT_PROBE lane files (scratchpad, 2026-09-03), world_cap.json, the 17 assessment docs in this directory.*

## 0. The ask, made precise

1. Reconstruct the platform's journey from evidence (origin, eras, turning points, recurring patterns) and state where it is today with numbers and a health check.
2. Assess it: where it is strong or unique, where it is behind, what is broken or never validated.
3. List improvements ranked by how much they change a decision, including genuinely new ways to look at the data rather than more columns.
4. Decide whether the Options and the Countries/Macro dashboards need updating, and what exactly.
5. Propose the next machine-learning models, grounded in what the platform's own validation says works, each with target, horizon, data readiness and a validation design.
6. Recommend which markets to add, ranked by uncovered world market cap, tradability from the IBKR account, and pipeline cost.
7. Recommend whether to expand into crypto, commodities/futures, bonds, ETFs and warrants, with data-feasibility evidence under the TradingView + IBKR only rule.
8. Package it as a next-phase plan in waves with gates, effort, and the decisions only the owner can make. Plan first; build after approval.

## 1. Verdict

- **Breadth is done.** In 62 days the platform went from a one-market scanner on yfinance (2026-07-03) to 20 markets, 10,978 companies, 21 tabs, 70 pipeline scripts, 7 scheduled ladders and 29 registered models. The 20 exchanges hold **80.9% of world market cap** ($140T of $173T, world_cap.json 2026-09-02). Adding markets now buys single-digit percentage points.
- **The next phase is depth and trust, not more breadth.** Four audits from the last two weeks found correctness bugs that are still live (country-board weighting, the SEC metric family dead on a NameError, a refuted score deleting 90% of Daily Picks candidates, an unsatisfiable picks gate). The nightly run took 197 minutes and failed last night; the options family is three sessions stale; app.js is 1.39MB with no git and no tests. Marginal breadth is now paid for in reliability.
- **The platform's edge is the honesty layer** — the only one of ten benchmarked products that labels signals with no measured edge, and the only one with reverse-DCF at 20-market scale. The two biggest competitive gaps are alerting (none) and a portfolio/risk lens on the live IBKR book (none). Both are cheap.
- **ML should follow the evidence.** The platform's own tests say 10-day directional prediction from technicals has no structure (AUC 0.505 across seven model families), while 12-month cross-sectional outcomes (Moonshot AUC 0.826), sector-routed valuation (banks t=3.41, staples t=3.70) and volatility signals (IV percentile, VRP) do. So the model program is: crash odds, realized-vol forecasting, a probabilistic regime model, a US 12-month sector-routed ranker on point-in-time SEC data, a country relative-return model, and an earnings-move model once the earnings ledger exists. Not another daily-direction classifier.
- **Products:** crypto and commodities are cheap and useful as boards and regime inputs (TradingView scanner serves both); warrants are not worth it yet; ETFs are the bridge that makes analytics-only markets tradable.
- **Markets:** Australia, China A-shares (analytics only) and Saudi Arabia are the only additions that move coverage materially (together roughly +11 points to ~92%), and they should wait behind the pipeline-robustness wave.

## 2. The journey (evidence in scratchpad JOURNEY.md)

| Era | Dates | What happened |
|---|---|---|
| 1 Pre-dashboard | Jun 2026 | Ad-hoc scripts and Pine indicators: gappers, Monte-Carlo option sims, PatternBT, MA Test. Watchlists WL_00–08 (AI-bottleneck universe). |
| 2 Origin | 07-03 → 07-15 | S&P-500-only, 7 tabs, on yfinance; same day widened to 694 symbols ("Trading Cockpit") with FX + Macro. 07-06 never-Yahoo rule, migrated to TradingView + IBKR. 07-10/15: three signal models retired, candle and chart-pattern audits (387k events) find no edge, kept as context only. |
| 3 Validation lab | 07-17 → 07-20 | edge-lab spun off as an independent re-test (77 of 83 "no edge" verdicts confirmed). Token-efficiency directive after a usage-limit burn. Home + Briefing added. |
| 4 India + public launch | 07-21 → 07-25 | Nifty 500 with its own job; digantdc.com bought; markets.digantdc.com live on Cloudflare Pages 07-25 (no-index, link-only). Paper Trades, Sector Rotation same day. |
| 5 Consolidation | 07-27 → 07-30 | Paper book hardened; utilities dashboard spun off; resume snapshot (6 markets, 17 tabs, 14 engines). |
| 6 Whole tape | 08-02 | US 614 → 3,437 names, Asia 566 → 3,471; three launchd ladders formalised; gap-up audit (83,773 events, no edge). |
| 7 Options rebuild | 08-14 → 08-18 | Four root causes fixed, IV history, wing pricing, dealer gamma, freshness indicator, options split into its own job. |
| 8 Fundamentals everywhere | 08-23 → 08-24 | Capital tab audited (terminal-value bug fixed), Singapore added, fundamentals + Capital for all markets, .deploy-hold introduced. |
| 9 Reliability + Europe | 08-29 → 08-31 | DST guard bug and dead Cloudflare token fixed; 12 European markets added (20 total); Countries board; Strategy Board variance fix; assessment engagement approved, localhost-first policy. |
| 10 Model risk + rebuilds | 09-01 → 09-03 | Cross-listing dedupe (−$18T double count); model-risk-platform and Model Hub (29 cards, SR 11-7 style tiering); Moonshot v3; nav consolidation; verdict-first Home; Countries → Macro merge with 40 series of history. |

What the pattern says: every era followed the same loop — measure, retire what fails, widen coverage behind a measured liquidity floor, then redesign the presentation verdict-first. The loop has never yet turned inward on engineering (version control, tests, runtime budget). That is the missing era.

## 3. Where it stands today (INVENTORY.md, 2026-09-03)

| Dimension | State |
|---|---|
| Universe | 10,978 companies, 20 markets, $300M cap floor ($150M Singapore), $10M/day liquidity gate, float-adjusted weights, cross-listings deduped |
| Surface | 21 tabs in a trade-funnel order; Home (verdict-first), Macro (Countries/FX/Gauges), Markets (Performance/Fundamentals/Capital/Models), five technical scanners, Options (Scanner/Strategy Board/OI), IBD, Model Hub |
| Pipeline | 70 Python scripts: ~15 fetchers, 24 engines, ~32 utilities; TradingView scanner + websocket history, IBKR chains, SEC XBRL, World Bank, TV ECONOMICS |
| Schedule | 7 launchd ladders (nightly 22:30, settled closes 06:15, gaps, India 12:00, US options in-session, picks ×2) + always-on local server; all auto-publish to Cloudflare |
| Histories | daily bars 23.4M rows from 1996; IV history since 2024-08; valuation snapshots daily since 2026-08-22; FX since 2020; macro 40 series with history; option chains archived daily since 08-31 |
| Models | 29 registered (1 tier-1, 8 tier-2, 7 tier-3, 13 tier-4); 21 production, 4 retired/heuristic; Moonshot AUC 0.826 out of time |
| Track record | four append-only scoreboards (Daily Picks, Options Picks, Paper, IBD) scored W1–W4 vs SPY and sector |
| Health today | last nightly FAILED (197 min, 3 warnings); options JSONs 2026-08-31; QA suite 2 red / 6 amber / 12 ok and not wired into the nightly; no git, no unit tests, app.js 18,711 lines |

Strengths (from the 10-product benchmark): reverse-DCF at 20-market scale and "no measured edge" labelling are unique; macro/country boards ahead of every retail product; marginal cost $0. Behind: alerting (9 of 10 competitors have it), portfolio/risk (all), saved views, option-chain history depth (Market Chameleon has 12 quarters, we have 3 days), fundamentals history (TIKR 30 years, we have TTM plus 12 days of snapshots).

## 4. Improvements, ranked by what changes a decision

### 4A. Correctness debt (found by audits, still live) — do first
1. Country board weighted family: operating margin, ROIC, revenue and EPS growth are cap-weighted instead of weighted by their true denominators; biased upward in 19 of 20 markets, reorders 10–19% of country pairs (COUNTRY_METRICS_AUDIT).
2. SEC metric family (cost of debt, SBC, debt change, interest coverage) dead on a `norm_sym` NameError, not the 403 everyone assumed (CAPITAL_IMPROVEMENTS_SPEC).
3. Daily Picks: the swing-score hard gate (a metric edge-lab refuted) deletes 90% of candidates; the `oversold_reversal` branch cannot fire (max score 57.5 < 60 required); three of four setup branches are dead (SIGNALS_ASSESSMENT, PICKS_GAP_ANALYSIS).
4. Five in-sample tables (MA, volume, highs/lows, chart patterns, gaps) labelled "Backtested"; the two confirmed Highs & Lows edges (snapback +6.15pp p=0.018, ATH-low avoid −11.3pp) carry no badge; the IBD cohort's negative alpha is unflagged; the Daily Picks scoreboard is computed but never rendered.
5. QA suite (C1–C13) runs standalone; wire it into the nightly tail so a red check blocks publish.

### 4B. Engineering floor (the missing era)
- **Version control**: a private git repo with the history scrub rules already used for the model repos. Concurrent sessions editing one 1.39MB file with mtime checks is the single biggest operational risk on the platform.
- **Split app.js** into per-tab modules (Home already lives in home.js; follow that pattern), keep the no-build-step deployment.
- **Unit tests for the arithmetic that has bitten**: Sum/Sum aggregates, percentile pooling, terminal value, scoreboard scoring, unit traps (GBX pence, KRW scale). Pytest over pipeline/, a headless smoke test over web/.
- **Runtime budget**: the nightly is 197 minutes and failing. Per-market parallel fetch, incremental history appends, and a hard per-stage time box with a partial-publish rule (publish what is fresh, mark the rest stale — the freshness indicator already exists).
- **Payload diet**: 171MB in web/data; per-tab lazy load and split JSON (the benchmark's gap #5).
- **URL state / saved views** (hash-encoded filters; Home deep-links already do this).
- **Gateway watchdog**: detect the wedged-Gateway signature (farms OK, contract lookups hang) and alert; it cannot restart (2FA) but it can stop burning rungs.

### 4C. New ways to look at the data (not more columns)
1. **Time machine**: render any board as of any past date from the histories the platform has started keeping (valuation since 08-22, IV since 2024, macro, chains since 08-31). This is also how forward validation becomes visible: "what the cockpit said on Aug 22 and what happened."
2. **Same sector, twenty markets**: banks on the P/TBV vs ROTCE line, utilities on yield vs normalised EV/EBITDA, across all markets on one chart. No retail product has this because none has the 20-market fundamentals tape.
3. **Return attribution**: split every 1M/3M move into market, sector and residual. Answers "did it move, or did the tape?"; feeds picks (idiosyncratic strength) and the portfolio lens.
4. **Money flows, not percentages**: cap-weighted dollar flows by sector and market ("$1.2T left Tech in Europe this month").
5. **Distributions instead of points**: implied vs realized 21-day move cones per name; Req g distributions per sector; probability bands rather than single values.
6. **Regime-conditioned base rates everywhere**: every hit-rate cell shown under the current regime with its n (the vol-regime cells already do this for options).
7. **Event windows across markets**: CPI, FOMC, earnings seasons (fomc_study.py from June is the precedent).
8. **Live-book overlay**: IBKR positions joined to every board — exposure by market/sector/factor, hurdle vs delivered for each holding, aggregate Greeks. Private only; build_public.sh must strip it like paper.json.
9. **Change-first**: generalise Home's diff engine into an alert feed (what crossed a threshold since yesterday) — this is the alerting gap.
10. **ETF bridge**: map every country and sector row to a US-listed ETF so analytics-only markets (China A, Saudi) still end in a tradable instrument.

### 4D. Options — update? Yes, on the calendar the data allows
Do now (no data gate): forward-graduate the two provisional vol-regime cells with the pre-registered O'Brien-Fleming sequential test; build the realized-vol forecaster (§5 model 2); cut the options universe to optionable-and-liquid (2,183 → ~300 rows); decouple Options Picks scoring from the Gateway (score nightly, grade only expired structures); quadratic smile fit with an arbitrage-quality gate.
Wait for data: structure backtests at 3/6/12 months of chain history (clock started 2026-08-31); earnings-crush model once an earnings-date ledger exists (EDGAR 8-K backfill, US only).
Do not: persist streamed greeks, buy vendor options history (per-use billing rule).

### 4E. Countries/Macro — update? Fix, then extend; no rebuild
The merge shipped 09-03 and is sound in structure. Order: fix the weighting bug (4A-1) → add the country-risk-premium column on the rate segment → surface the weighted-vs-median gap as its own column (India 22× vs 33× is the kind of thing that changes a decision) → World Bank reserves and current-account cross-checks → FX face verdict strip and Nordic/PLN yields → the long-history country panel (§5 model 5). Crypto and commodities boards belong here as additional faces (§7).

## 5. Machine-learning models to build next

Rule for every model: target and horizon fixed before training, chronological train/test with a rolling cutoff, date-clustered inference, Benjamini-Hochberg across variants, a MODEL_CARD.json in the Model Hub, and a forward scoreboard from day one. What the evidence supports is long-horizon cross-sectional outcomes and volatility, not short-horizon direction.

| # | Model | Target · horizon | Features | Data ready? | Validation | Use on the platform |
|---|---|---|---|---|---|---|
| 1 | **Crash-odds** (Moonshot mirror) | P(−40% or worse within 12m), all 20 markets | Moonshot's vol + regime family, leverage, FCF margin, SBC, liquidity, distance from highs, short-interest level (US) | Yes for price/vol features (bars from 1996); fundamentals point-in-time only since 08-22 → v1 price/vol, v2 adds fundamentals | Rolling out-of-time AUC, precision@k, calibration; same harness as Moonshot | Turns the crash list into probabilities; the risk lens on the live book |
| 2 | **Realized-vol forecaster** | RV over 5/21/63 days, per symbol | HAR-RV, GARCH(1,1), EWMA ensemble on daily bars; IV as an exogenous input where present | Yes | QLIKE and MSE vs naive 20-day RV, Diebold-Mariano | Feeds VRP, Strategy Board P(model), wing pricing; already OPTIONS_ROADMAP #2 |
| 3 | **Regime model** | P(risk-off over next 21 days) | Hidden Markov / Gaussian mixture on the 16 gauges, credit, curve, breadth, FX | Partly: gauge history is 2 years; rebuild gauges from index bars for 25 years | Regime-conditional hit rates already measured; transition-matrix stability | Replaces hand thresholds; every base-rate cell becomes regime-conditioned |
| 4 | **US 12-month sector-routed ranker** | 12m excess return rank vs sector | Sector-routed valuation (P/TBV+normPE for banks, yield pairs for staples/utilities, reverse-DCF hurdle elsewhere), quality, vol, short interest | Needs a point-in-time SEC XBRL panel (US only, free, already has SEC_CONTACT); non-US via forward collection | 8-window IC study already exists (banks t=3.41); extend to walk-forward with BH | The Capital/Models faces get a validated ordering; the DCF-vs-forward test (backlog #5) is its first deliverable |
| 5 | **Country relative-return model** | 3–6m rank of the 20 market composites | Yield changes, real rates, CPI momentum, FX momentum and carry, valuation gap vs own history, commodity terms of trade | Needs a 20+ year country panel: TV index history (websocket puller), TVC sovereign yields, ECONOMICS series; ~4,800 country-months | Walk-forward rank IC; honest about low n | The Macro verdict strip becomes a forecast, with an ETF bridge to act on it |
| 6 | **Earnings-move model** | |move| and IV-crush ratio per event, US | IV term structure, past 8 event moves, sector, size | Blocked on an earnings-date ledger (EDGAR 8-K backfill) | Out-of-sample MAE vs the straddle-implied move | Options Picks earnings tier |
| 7 | **Return attribution** (statistical, not ML) | market + sector + residual per name | Rolling betas | Yes | Identity check | §4C-3; also the picks' idiosyncratic-strength column |
| 8 | Later: dividend-cut / capital-raise odds; options structure P&L models (12 months of chains); cross-market pairs; EDGAR risk-factor change reader for US names (free text, LLM-scored, token cost to weigh) | | | | | |

Explicitly not: another daily-direction classifier, blended cross-family scores, or fair-value columns — all rejected on measurement.

## 6. Markets to add (world_cap.json, 2026-09-02; 20 markets = 80.9% of $173T)

| Market | Uncovered cap | World share | TradingView scanner | Tradable from IBKR (verify) | Notes |
|---|---|---|---|---|---|
| China A-shares (Shanghai/Shenzhen) | ≈$15–16T | ≈9% | `china` | Stock Connect for eligible clients; otherwise via ETFs | Largest gap by far; analytics + ETF bridge; own tax/ERP constants |
| Saudi Arabia (Tadawul) | $2.5T | 1.5% | `ksa` | No | Aramco dominates; analytics only |
| Australia (ASX) | $2.1T | 1.2% | `australia` | Yes, with listed options | Best next tradable market: banks, miners, REITs; strong TV fundamentals |
| Brazil (B3) | $1.1T | 0.6% | `brazil` | Limited | Commodity beta; high-rate regime |
| UAE (DFM/ADX) | $1.0T | 0.6% | `uae` | No | Analytics only |
| ASEAN block: Indonesia, Thailand, Malaysia, Philippines, Vietnam | $2.3T combined | 1.3% | one slug each | Mostly no | Relevant from Singapore; thin liquidity, gate at a measured floor as SGX was |
| Israel, Mexico, South Africa, Belgium/Austria/Ireland/Portugal | $0.5–0.7T each | ~0.3–0.4% each | yes | Partly | Euronext completion is cheap; the rest are marginal |
| Turkey | $0.4T | 0.3% | `turkey` | — | Rejected: hyperinflation poisons the WACC family |

Recommendation: Wave 1 = Australia + China A (analytics, ETF bridge) + Saudi, taking coverage to ~92%. Wave 2 = ASEAN + Brazil + UAE + Euronext completion, only if the runtime budget holds. Each market costs a history seed, a constants entry (RF/ERP/tax), a sector-override pass and nightly minutes; none should land before the runtime and reliability work in §4B.

## 7. New products (PRODUCT_PROBE.md, TradingView scanner, 2026-09-03)

| Product | Feasible with TV + IBKR? | Recommendation |
|---|---|---|
| **Crypto** | READY: 62,968 per-exchange pairs (no aggregated symbol), market cap populated and identical across exchanges so a cap-weighted composite is buildable after a one-pass dedupe; use close × volume for liquidity | Yes as a Macro face and regime input: top names by cap with a dollar-volume gate, BTC dominance, correlation with Nasdaq and the risk gauges, vol regime. Analytics first; trading through IBKR from Singapore must be verified and is outside the 70/25/5 allocation. |
| **Commodities / futures** | READY: 53,629 rows; all 11 commodity roots have live continuous contracts with open interest (COMEX GC1! OI 314k, CBOT ZC1! OI 1.0M); must filter by exchange because root names collide | Yes as a Macro face: energy, metals, ags with term structure (contango/backwardation = the roll yield), momentum, vol; links to commodity-exporting countries. CFTC positioning is free public data if wanted later. |
| **Bonds / rates** | PARTIAL: bond scanner holds 168,743 corporate ISINs but no sovereign tenors; yields stay on the direct-ticker path already used by Macro | Small: curve-shape change columns, credit via HYG/LQD; no new tab. |
| **ETFs** | READY: type `fund` is 33% of the US scanner (6,585 lines), currently excluded from the universe | Yes: the ETF bridge (§4C-10) — every analytics-only market and every sector row maps to a tradable line. |
| **Warrants / structured warrants (SGX, HKEX CBBCs)** | Not reachable: zero rows of type warrant/right/unit on all 8 equity-market endpoints tried; strike, expiry and underlying fields never populate | Defer. Pricing them would need issuer data outside the TV + IBKR rule; Singapore has no single-stock options so this is the only leverage there, but the options sleeve is 5% and US/India-served. |

Probe evidence (counts, fields, working payloads): Appendix A.

## 8. The next phase, in waves

Each wave is its own engagement with a state file, lane agents, detached compute and a localhost review before publish. Effort is in sessions of the current working style.

| Wave | Content | Status 2026-09-04 |
|---|---|---|
| **0 Trust** | §4A items 1–5; the nightly failure; options universe cut; qa_checks in the nightly tail | **COMPLETE.** Country board re-weighted (exact against the pooled truth on 45 checks); SEC family repaired; picks gates open 3 → 114 candidates; honesty labels done and the Daily Picks scoreboard rendered for the first time; QA gates the publish for real; options universe 4,594 → 492 on a root cause. |
| **1 Foundation** | git; app.js split; pytest; runtime budget; payload diet; URL state; Gateway watchdog | **MOSTLY DONE.** git (6+ commits, no secrets, email redacted pre-history); 24 tests, each locking a real past incident; shareable view URLs; local-server gzip; all 38 nightly stages timed. OPEN: partial publish, and the app.js split — see the note below. |
| **2 Act** | Alerting; live-book lens (private) | **ALERTING BUILT, NOT SWITCHED ON** — 7 crossing rules, local sinks only, external channels inert until the owner picks one. Live-book lens BLOCKED: the IBKR Gateway is down. |
| **3 Point-in-time data** | PIT stores; time machine; automatic forward-validation reporting | IN PROGRESS — the DCF-versus-forward-returns test (the §4A/§C top priority) is running. |
| **4 Models** | §5 models 1, 2, 3, 7 now; 4 and 5 after Wave 3; 6 after the earnings ledger | **M-019 realized-vol forecaster DONE** and validated (beats naive at 5/21/63 days, p ≤ 2.2e-8), deliberately not deployed. M-020 crash-odds training. Attribution and the shared inference module in build. |
| **5 Breadth** | Australia, China A, Saudi; crypto and commodities faces | Crypto and commodities feeds in build. Markets not started — correctly gated behind the runtime work. |
| Continuous | Options calendar unlocks (§4D); quarterly Moonshot retrain; monthly Model Hub review | Options universe cut done; the rest on schedule. |

**On the app.js split (Wave 1, deferred deliberately).** The file is 1.4MB and 18,700 lines and the
roadmap put the split last in this wave. It should stay last, and possibly wait: other sessions edit
this same file with no locking, and a wholesale split would turn every one of their in-flight edits
into a conflict with no merge history to fall back on. Now that the repo has git, the safe sequence is
to split one tab at a time, committing each, at a moment when no other session is working. That is an
owner scheduling decision, not a technical one.

What not to do in this phase: more technical scanners, intraday data, paid or metered data, fair-value columns, a blended score, warrants.

## 9. Decisions only the owner can make

1. Approve the wave order (trust → foundation → act → data → models → breadth), or reorder.
2. A private git repository for sp500-dashboard (yes/no; with the same history-scrub rules as the model repos).
3. Crypto and commodities as analytics boards under Macro (yes/no); whether to verify IBKR crypto access from the Singapore entity.
4. China A-shares and Saudi as analytics-only markets with an ETF bridge (yes/no).
5. Alert channel: Telegram, ntfy, or email.
6. The live-book lens stays localhost-only and is stripped from the public build (confirm).
7. Runtime budget for the nightly (proposal: 90 minutes) and whether partial publish is acceptable.

## 10. Resume protocol
Read this file, then ASSESSMENT_STATE.md. Each approved wave gets its own `<WAVE>_STATE.md` in this directory; lanes write `state/LANE_<X>.md`; the main session is the sole writer of state files. Never replay a transcript.

## Appendix A — TradingView scanner probe, 2026-09-03 (anonymous, request shape reused from fetch_intl_universe.py; ~31 calls, no throttling)

| Endpoint | Rows | What works | Caveats |
|---|---|---|---|
| `crypto/scan` | 62,968 pairs | `market_cap_calc`, `close`, `volume`, `currency==USD` filter (14,843 rows) | all per-exchange (no CRYPTO: aggregate); `24h_vol_cmc`, `circulating_supply`, `volatility.D` always null; dedupe by stripping the quote suffix, keep one reference exchange per coin |
| `futures/scan` | 53,629 | continuous `1!` contracts, `open_interest`, `expiration` on dated months | `root` returns EXCHANGE:CODE; names collide across exchanges (ES1! CME vs ASX24, ZN1! CBOT vs SHFE) → always filter `exchange`; sorting on volume surfaces NSE stock futures |
| `cfd/scan` | 650 | TVC GOLD/SILVER/PLATINUM, USOIL/UKOIL prices | volume null; backup for name gaps only |
| `bond/scan` | 168,743 | corporate and government bond ISINs with price, change, country | no benchmark tenors (US10Y etc. return 0) — sovereign yields stay on the direct-ticker path |
| `forex/scan` | 6,332 | streaming pairs across broker feeds | FX tab's 27-currency subset is deliberate |
| equity markets, `type in [warrant, structured, right, unit, bond, fund, dr]` | 0 warrant rows in singapore/hongkong/america/india/germany/uk/japan/korea | only stock, dr, fund (and 3 structured in Germany) exist as types | HKEX CBBCs and SGX structured warrants are not reachable through these endpoints |

Working payloads:
```
POST https://scanner.tradingview.com/crypto/scan
{"columns":["name","exchange","close","volume","market_cap_calc"],"range":[0,50],"sort":{"sortBy":"market_cap_calc","sortOrder":"desc"}}

POST https://scanner.tradingview.com/futures/scan
{"columns":["name","exchange","close","open_interest","expiration"],"filter":[{"left":"name","operation":"in_range","right":["GC1!","CL1!","NG1!"]}],"range":[0,30]}

POST https://scanner.tradingview.com/bond/scan
{"columns":["name","exchange","close","change","country"],"range":[0,60]}
```
Universe type mix today (no filter): america 19,931 lines = 59% stock, 33% fund, 8% dr; singapore 648 = 527 stock / 84 fund / 37 dr; hongkong 3,006 = 2,654 stock / 350 fund; india 8,646 = 7,859 stock / 787 fund.
