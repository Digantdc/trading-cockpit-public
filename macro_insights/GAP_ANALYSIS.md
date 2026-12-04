# Macro cross-asset faces: gap analysis and build plan (FX · Gauges · Commodities · Crypto)

Date: 2026-09-25 (SGT). Lead-analyst synthesis of the twelve Phase 1 lane docs in this folder
(`AUDIT_*`, `BENCH_*`, `DESIGN_*` × fx / gauges / commodities / crypto). The lane docs hold the evidence, line numbers
and probe paths; this doc settles conflicts between them and fixes one plan. Read-only phase: nothing else was edited.

**Reader.** Singapore-based, SGD/INR base, trades US / India / Asia equities: 70% value (3–6 months+), 25% momentum
swing, 5% options (up to 8–9 months). He holds **no** FX, commodity or crypto sleeve. These four faces exist only
because they move the stocks he does hold, so every output must end in an equity, market, currency or sizing action.

**Terms used below.** *Base rate*: what happened next, historically, after the same condition (n = number of cases,
hit = share that went the stated way, CI = 95% confidence interval). *Declustered*: overlapping days from one episode
counted once. *Split-half*: the result must hold with the same sign in the first and the second half of history.
*Percentile vs own history*: where today's reading sits among all past readings of the same series (50th = typical).

---

## 1. Executive verdict

1. **FX** has the most data of the four (27×27 board, 20-column pairs table) and no decision layer. Leaders (Bloomberg WCRS/FXIP, finviz, FXFM) rank and translate; we only describe. **Biggest gap: no home-currency translation.** Nothing tells him SGD/INR +7.4% YTD turned Nifty −11.7% into −17.7% in S$. It is also wrong underneath: 1 in 4 September sessions is missing and some Δ columns have the wrong sign.
2. **Gauges** is 71 rows plus a 2-input regime chip that read RISK ON during the 09-23/24 rate and vol shock. Leaders (CNN F&G, SentimenTrader, NFCI, StockCharts) say how unusual today is against decades of history. **Biggest gap: no long-history percentile and no risk verdict.** We measured one: a 6-flag count moves 21-day ≥5% dip odds from 11.7% to 36.9%. VIX3M/VVIX have been frozen since 09-01 and Δ1D spans 2 sessions.
3. **Commodities** is a single-day futures snapshot that answers a futures-carry question he never faces. Leaders (Barchart, CME CVOL, Bloomberg SPLC) show extremes and map commodities to equities. **Biggest gap: no commodity → equity transmission.** Brent → XLE +0.41, OMCs −0.11 and paints −0.16 are measured and stable. Prices are also next-session Globex prints (NG shown −3.9% on a +9.1% day).
4. **Crypto** is a 150-coin price board with no memory. Leaders (Glassnode, CoinGlass, Artemis) show percentiles, flows and leverage. **Biggest gap: no equity exposure ranking.** He needs "which of my stocks does BTC move, and is a Monday gap coming?" The BTC series that feeds Gauges and Home is gappy and not a close.
5. **Common to all four:** no verdict, no ranked shortlist, no base rates, no what-changed, no staleness shown and no QA coverage. Our edge is **measured forward base rates tied to equities**, which none of the ~35 leaders surveyed publishes. The data is not the constraint: TradingView serves 12–47 years for almost every input.

---

## 2. Gap matrix

Cell legend: **HAVE** / **PART** (partial or broken) / **MISS**. The last column names the leader pattern to match or beat.

| Capability | FX | Gauges | Commodities | Crypto | Leader reference |
|---|---|---|---|---|---|
| Verdict / score | MISS | PART: 2-input regime chip (SPY>200d, VIX tercile), blind to rates, credit, breadth | MISS: strip headline is ×12-annualised roll | MISS: composite is 59% BTC and stable-diluted | CNN F&G, GS RAI (score); WCRS (regime) |
| Ranked shortlist | MISS: "vs board" not sortable | MISS: sorted by asset class | MISS | PART: ranked by cap, not by relevance to him | finviz, WCRS, Bloomberg CRR |
| Base-rate evidence (n, hit, CI) | MISS: Trend chip cites t −6.9, unreproducible | MISS: regime note claims "pooled odds", no n | MISS | MISS | SentimenTrader, BofA (partial); nobody ties base rates to equities |
| History depth | PART: 2020+ with gaps; TV has 2003+ | PART: 2024-07+, clipped to 800 rows; TV 15–35 y | MISS: snapshot only; TV 1979+ | MISS: snapshot only; TV 2013+ | Barchart/CME CVOL (2–3 y own-history index) |
| Freshness / as-of | PART: swing block (ATR, carry) frozen 09-01, no as-of | MISS: VIX3M/VVIX 09-01, DJI 09-22 shown as current | PART: fresh, but next-session prints; "10-minute delayed" text untrue | PART: fresh file; UTC vs SGT stamp; no weekend runs | Every leader shows a per-series timestamp |
| Cross-asset → equity link | MISS: no home-currency drag, no FX → index rate | MISS: no sector/market/sizing line | MISS | MISS (MSTR/COIN β 1.2–1.5 measured, not shown) | Bloomberg ECSU/SPLC, Koyfin corr/beta, Artemis |
| Positioning / sentiment | MISS (COT3 on TV) | MISS (AAII, PCCE, COT on TV) | PART: OI shown from the wrong contract; COT2 on TV | MISS (ETF flows, OI, perp premium on TV) | Barchart COT Index, Glassnode, CoinGlass |
| Term structure / vol | PART: rv20 ok; ATR stale; no implied vol on TV | PART: VIX/VIX3M stale; no VIX9D, SKEW, OAS, curve | PART: curve present but metals read illiquid months; no OVX/GVZ | MISS (DVOL, CME curve on TV) | CME CVOL, Bloomberg FXFM, Deribit DVOL |
| Alerts / what changed | MISS | MISS (alerts.py covers only country 10Y/CPI) | MISS | MISS | Bloomberg ALRT, IG "first time since" |

Score: 0 HAVE, 12 PART, 24 MISS out of 36. The faces are not out of date so much as they were never given a decision layer.

---

## 3. Defects to fix first (deduplicated by root cause)

Most of the defects the four audits found come from **eight root causes**. Fix the root once and every face benefits.

| # | Root cause | Where | Faces hit | Evidence (lane docs) | Fix |
|---|---|---|---|---|---|
| R1 | **Wall-clock stamping.** Live quotes are saved under `today_utc()` at run time, so when the run slips past 08:00 SGT, day D lands on D+1 and D is lost. A US-holiday gate also drops real FX/Asia sessions | `engine_fx.py:207-214,212`; `engine_macro.py:216,229,220-229,337`; `fetch_crypto.py:366` | FX, Gauges, Crypto, Home | FX missing 09-07/10/14/21/23 (68 weekdays overall); 8 US macro sessions since July; BTC missing 21 of 77 days | Stamp by **session date**. Every run upserts the trailing 10–20 settled bars from the TV websocket under their bar date, which self-heals. One-time backfill. Drop the US gate for non-US series |
| R2 | **Row-count deltas.** Δ counts rows, not sessions, and `ffill(limit=3)` hides the holes | `engine_fx.py:278,287-291`; `engine_macro.py:353` | FX (702 board cells, rv20, z90, countryToUsd, M-022), Gauges | USD/KRW 1D +0.75 vs TV −0.05; USD/JPY 1M +0.43 vs −0.33; US10Y "+25bp" and MOVE "+26%" are 2-day moves | Deltas by session date. Never compute Δ1D across a hole: show it blank and flag |
| R3 | **Frozen inputs shown as current** | `fetch_fx_swing.py` not scheduled; VIX3M/VVIX only from IBKR (Gateway down 13 of 14 runs); `engine_macro.py:148` TVC:DJI dropped | FX, Gauges, Home | Carry off by up to 0.5 pp; regime ratio 0.887 vs true 0.850; DJI 52,054 vs 51,350 | Carry from live `macro_history` 2Y; VIX3M/VVIX from `CBOE:` via websocket (matches CBOE CSVs exactly); DJ:DJI. Stamp `as_of` per block |
| R4 | **Bad values stored as prices** | `ibkr_source.py:30-31` (−1.0 sentinel); TW02Y vendor spikes; HYG/LQD Yahoo-adjusted splice before 07-01 | Gauges, FX carry | VVIX Δ1M +90 pts; VIX/VIX3M 52w Pos 99 (41 true); TW02Y 1.66 → 4.50 | Reject v ≤ 0; purge rows; extend the new C17 bad-print guard to all 2Y inputs; re-seed HYG/LQD from TV only |
| R5 | **Futures contract logic** | `fetch_commodities.py:204-240,261,276-283,38-45` | Commodities, Gauges CL/GOLD | Fetch at ~18:36 ET is after the Globex reopen (NG −3.91% shown vs +9.06% true); price from 1! but curve from max-OI month; CL Δ1W −15% vs −10.7% same-contract; GC roll/yr swings +4 to −29%; NG "−111%/yr"; YYYYMMDD read as epoch | Websocket settle for the last complete session; back-adjusted deltas; one contract per row with an OI floor; 12-month-apart spread for seasonal roots |
| R6 | **Definitional bias** | `fetch_crypto.py:337-363`; FX "vs board"; Gauges HYG/LQD label | Crypto, FX, Gauges | Dominance 58.14 vs TV BTC.D 59.41 (the gap exceeds its 3-week range); composite +10.7% vs median coin +18.2%; USD "vs board" 2.15 vs 2.45 ex-pegs | Dominance from `CRYPTOCAP:BTC.D` (labelled "TV top-125"); composite ex-stable/wrapped plus median and breadth; drop pegs from vs-board; relabel HYG/LQD "duration-heavy", credit read from HY OAS |
| R7 | **Copy that is false** | app.js 4043, 4073 vs 5992, 4726-4729, 4743, 7991, 6160, 8066; `engine_macro.py:428` | All four | "Inside the 2% gate" hard-coded; "10-minute delayed"; "22 currencies" (27); Trend = fade (4073) vs standing direction (5992); "953 cleared the floor" (795); "no free source" for data TV serves | Copy pass in P0 (false statements) and P1 (the rest) |
| R8 | **QA blindness** | `qa_checks.py:172,181-185`; C11 depth only; `find_front` WARN print-only (11 runs) | All four | `qa_report.json` has 0 macro/commodity/crypto findings while all of the above is live | New checks C18–C22 (§6) |

**Cross-face disagreements today.** These break the house rule that a same-named column holds the same number everywhere.

| Series | Face A | Face B | TradingView truth | Cause |
|---|---|---|---|---|
| BTC Δ1D | Gauges −2.62% | Crypto −0.29% | −0.35% | R1+R2 |
| CL Δ1D | Gauges +5.18% | Commodities −0.34% | +2.66% | R1+R5 |
| GOLD Δ1D | Gauges −2.14% | Commodities +0.20% | −0.47% | R1+R5 |
| NIFTY Δ1D | Gauges ^NSEI −1.14% | Gauges NSE:NIFTY −1.64% | NSE:NIFTY | duplicate row, ^NSEI missing 09-23 |

---

## 4. Shared insight framework (one shape, one renderer, one evidence style)

All four lane designs independently proposed the same structure (verdict → ≤5 finding cards with an evidence drawer →
ranked "for your equities" list → tested-no-edge list → demoted board). They also proposed **four** renderer modules,
**four** deep stores, **three** CI conventions and clashing QA numbers. This section merges them.

### 4.1 Pipeline

- **One deep store**, `data/xasset_history.parquet`: a long table [symbol, session_date, o, h, l, c, c_adj, source, fetched_at_utc].
  About 200 unique TV symbols after dedupe; NSE:NIFTY, SPY, USDINR and US10Y are each used by 3–4 faces.
  It lives in `data/` and is never published, so the 25 MiB deploy limit does not apply.
  - Seed: `pipeline/seed_xasset_history.py`, run **detached** (nohup, one socket, concurrency 1, batches of 6–20 with
    sleeps, per-symbol checkpoint, resumable). Seed first from the lane probe parquets already in the scratchpad.
  - Nightly: upsert the trailing 10–20 bars per symbol. This one step is also the R1 self-heal for `fx_series` and `macro_series`.
- **Session-date convention (one rule).** `session_date` = the exchange-local trading date of the bar. For crypto it is
  the UTC date. CME futures use TV ts + 6h. `fetched_at_utc` is always stored. Evidence joins lag the target by one
  session whenever the driver closes after the target market (BTC's UTC close is 4 h after the US close; FX closes after Asia).
- **One library**, `pipeline/insights_lib.py`: percentile vs own history, declustering, moving-block bootstrap, Wilson
  interval, split-half, labeller, rule hash, per-series expected-lag freshness.
- **One weekly measurement**, `pipeline/measure_macro_baserates.py`. It ports the four lane `measure*.py`/`baserates*.py`
  scripts, frozen and pre-registered, and writes `data/insights_basetable.json` (rule, rule_hash, n, n_eff, stats, label,
  measured_at). It runs inside the Monday 06:15 close run when the basetable is older than 6 days, so no new launchd job is needed.
- **Four face engines**, one file each (`engine_{fx,gauges,commodity,crypto}_insights.py`, each under 5 s). Each reads the store
  and the basetable and writes a staged block to `data/insights/<face>.json`.
- **One assembler**, `build_macro_insights.py`, writes `web/data/macro_insights.json` (target ≤150 KB). If a face engine
  fails, the assembler keeps that face's last good block with `status:"stale"`. One failure never blanks the other three.

### 4.2 Feed shape (`web/data/macro_insights.json`, schema 1)

```
{ schema:1, built_at_utc, backdrop:[{face, label, tone, line}],          // 4 lines for the strip + Home
  faces:{ fx|gauges|commodities|crypto: {
    as_of, built_at_utc, status:"ok|stale|failed",
    verdict:{label, tone:"neutral|amber", text, equity_line, sizing?, terms:[{id,name,value,state,input}]},
    findings:[{id, title, plain, implication, evidence_id, live, today}],          // ≤5
    recs:[{rank, text, finding_ids[], applies_to[]}],                              // ≤4
    tables:[{id, title, columns:[{key,label,fmt,tip}], rows[], note}],             // shortlist, translation, exposure, flag ladder
    chips:[{id, label, value, pctl, hist_from, hi1y, lo1y, changed}],
    changed:[{what, from, to, since}],
    tested_null:[evidence_id],
    evidence:{ <id>:{rule, rule_hash, target, horizon, n, n_eff, hit, median, mean, base,
                    diff, ci:[lo,hi], ci_level:95, method, split_half:[h1,h2], span, label, measured_at} },
    freshness:[{input, as_of, expected_lag, age, ok}], stale:[input ids] } } }
```

Face-specific blocks (FX translation table, Gauges flag ladder, Commodities transmission table, Crypto exposure table)
are all `tables[]` entries. The renderer needs no per-face code beyond a column formatter.

### 4.3 One label rule (code-assigned, never by hand)

| Label | Rule | Where shown |
|---|---|---|
| **VALIDATED** | Pre-stated rule; 95% block-bootstrap CI of (conditional − base) excludes 0; both halves same sign; n_eff ≥ 20 declustered episodes (Wilson bound > 50% for sign-odds rules) | Can drive the verdict, recs and sizing |
| **PROVISIONAL** | Passes at 90% or on overlapping samples but fails 95% on non-overlapping samples, or the target was chosen after seeing results | Card, amber outline, never in the verdict |
| **DESCRIPTIVE** | Measured; CI spans the base | Card or chip as context only |
| **NULL** | Pre-stated test, no edge | "Tested, no edge" list with n and CI |

The Commodities lane used 90% CIs throughout. Its labels must be re-derived at 95% on the first basetable run, and some
(OMC dip odds [+1, +19] at 90%) may drop to PROVISIONAL. The build must accept that demotion.

### 4.4 One renderer, one evidence chip

- `web/macro_insights.js` exposes `window.macroInsightsHtml(face, env)` and `window.macroBackdropHtml(face)`.
  It fetches the feed once (home.js pattern), with a script tag before `app.js` (index.html:279, now `app.js?v=431`).
- **app.js touch points (5 lines only):** the customTop wrappers at 4010 (commodities), 4046 (crypto), 4077 (fx) and 4138 (gauges),
  of the form `customTop: (env,f) => (window.macroInsightsHtml ? window.macroInsightsHtml('fx', env) : '') + fxTopHtml(env,f)`,
  plus the Backdrop strip appended inside `macroChromeHtml()` (painted above every Macro face, app.js:16168).
- **Evidence chip:** `VALIDATED · n 29 · +0.91% [0.45, 1.36] · halves ✓`. A small outlined pill in a neutral colour, amber for
  PROVISIONAL, grey for DESCRIPTIVE and NULL. Label chips are never green or red. The original subtle red/green palette stays
  reserved for values. Click ▸ opens the drawer (rule text, n/n_eff, base, CI, halves, span, measured_at).
- **Each face reads top to bottom the same way:** verdict (1 sentence + "For your equities:" line) → freshness line →
  ≤5 cards → ranked table → "Tested, no edge" (collapsed) → chips → the existing board, collapsed or demoted.

### 4.5 Today's verdicts (worked, from the lane measurements; to be recomputed by the engines)

| Face | Verdict | For your equities |
|---|---|---|
| Gauges | **CALM, BUT NARROW**: 1 of 6 risk flags (S5TH 45%). Nearest trigger: MOVE 104.6 vs 109.3 | 0–1 flags: SPX 21-day ≥5% dip odds 11.7% vs 18.0% base (Nifty 16.2% vs 20.9%). Normal size. **Live:** US10Y +25 bp in 2 sessions; after that, SGD/INR rose +1.32% vs +0.47% over the next month: ~0.85 pt extra drag on S$-held India |
| FX | **Dollar neutral, firming**; SGD/INR +7.4% YTD; KRW 3M move at the 99th percentile since 2003 | Nifty −11.7% local = −17.7% in S$. The USD cushion (validated) says keep the US book unhedged: in SPY's worst months USD/SGD rose +0.91% |
| Commodities | **Oil SHOCK UP** (+20.5% in a month, 95th pct of 5 y), **oil vol HIGH** (OVX 85th pct); metals growth pulse | Dip odds (≥7% within a month): XLE 32% vs 21%, OMCs 39% vs 30%, Nifty 14% vs 8%. Read-through: XLE +8.6 pp implied vs +0.7 actual; paints −3.3 pp |
| Crypto | **SUPPORTIVE** (BTC +18.6% vs its 200-day average, ETF +$1.97B in 7 days, leverage light) | Crypto does not time QQQ/IWM (tested). Exposure is concentrated in MSTR/COIN/HOOD; WL_06 miners (IREN, CORZ, CIFR, APLD) now move with QQQ, not BTC |

**Cross-face read (the Backdrop strip's job).** India is where today's validated risks converge: oil-vol dip odds for the
Nifty and OMCs, the US-rate-spike → INR drag and the −6 pt YTD currency translation. The strip lists these side by side.
It **must not add them up**. The joint effect has not been measured, and the two dip rules use different thresholds (≥5% vs ≥7%).

---

## 5. Placement decision

**Decision: all four stay as Macro faces. No new nav entry and no "Brief" face. Instead:**
1. A one-line **Backdrop strip** (four verdict chips: Risk · Dollar · Oil/metals · Crypto) is painted by `macroChromeHtml()` above
   all four cross-asset faces. Each chip jumps to its face. The same four lines go into a Home card (`home.json`).
2. Faces are renamed to say what they answer: **📊 Risk gauges**, **💱 FX → your money**, **🛢 Commodities → equities**,
   **₿ Crypto → equities**. Suggested order within Macro: Market × sector · Countries · Bonds · Risk gauges · FX · Commodities · Crypto.
   Risk gauges leads the cross-asset group because it carries the sizing verdict.
3. The verdicts are **exported to where decisions are made**, not duplicated in a new tab: the Home card; a Picks toolbar
   risk-bucket chip (Gauges); a Company-view row for crypto- and commodity-exposed tickers (`company.js`, not app.js);
   and P2 read-through chips on Markets Energy/Materials rows.
4. Content moves: Gauges' 10 FX-cross rows move to FX. Gauges CL/GOLD/BTC rows are removed, and a link chip reads the
   settled Commodities/Crypto values. The ^NSEI duplicate is dropped.

**Why.**
- The nav was consolidated on 2026-09-03 (Countries → Macro; FX and Gauges folded in; Picks merged). Macro was then extended on purpose:
  Bonds on 09-23, Market × sector as the home face on 09-25. The owner wants fewer nav entries and a decisive face.
- A "Cross-Asset" tab would add an entry without adding a decision. It would split FX from `countryToUsd` and the country board
  that use it, and a standalone commodities/crypto tab invites trading them without a sleeve.
- A Brief face would be an 8th face that duplicates Home and costs a click. The strip gives the same cross-face read at zero clicks on every face.
- All four lane designs reached "stay under Macro" independently.
- **Rejected:** Crypto merged into Gauges. Crypto failed every index-timing test, so it must not feed the risk verdict.

---

## 6. Prioritised build plan

Lanes: PIPELINE / UI / QA. Effort: S ≤ half a day, M 1–2 days. The order is fixed: **correctness before insights**. An
insight layer on top of the R1–R5 numbers would give wrong verdicts with confident evidence chips.

### P0 (this engagement)

| ID | Lane | Eff | Item | Depends | Delivers |
|---|---|---|---|---|---|
| P0-1 | PIPELINE | M | Session-date stamping + trailing-bar websocket upsert for `fx_series`, `macro_series` (incl. BTC from `INDEX:BTCUSD`); drop US-holiday gate for non-US series; one-time backfill (68 FX weekdays, 8 US sessions, 21 BTC days) | — | R1; cross-face BTC agreement |
| P0-2 | PIPELINE | S | Deltas by session date (`engine_fx.py:278,287-291`); no Δ across a hole (`engine_macro.py:353`) | P0-1 | R2; USD/KRW 1D = −0.05 on 09-24 |
| P0-3 | PIPELINE | S | Unfreeze: `CBOE:VIX3M/VVIX`, `DJ:DJI`, carry from live 2Y with curve/spike guard (TW02Y), schedule or fold `fetch_fx_swing.py`; per-block `as_of` | P0-1 | R3 |
| P0-4 | PIPELINE | S | Reject IBKR v ≤ 0 and purge −1.0 rows; re-seed HYG/LQD from TV | — | R4 |
| P0-5 | PIPELINE | M | `fetch_commodities.py` contract fix: websocket settle, roll-free Δ, one contract per row, OI floor, YYYYMMDD expiry, seasonal spread; same values feed `macro_series` CL=F/GC=F | — | R5; CL/GOLD cross-face agreement |
| P0-6 | PIPELINE | S | `fetch_crypto.py`: dominance from `CRYPTOCAP:BTC.D`; composite ex-stable/wrapped plus median and breadth; post-floor count; UTC `as_of` + `fetched_at_utc` | — | R6 |
| P0-7 | PIPELINE | S | Start the **compounding archives now** (no history exists): commodity dated curves, crypto ETF issuer snapshot (IBIT/FBTC/GBTC shares × NAV), crypto breadth cross-section | — | Future curve-shift / flow / breadth cards |
| P0-8 | UI | S | Remove false copy (§3 R7): commodities gate/10-minute text and ×12 headline; FX counts, Trend-chip contradiction (paint neutral), horizon tip; crypto floor count; Gauges strip → "Swing-engine regime", HYG/LQD "duration-heavy" | snapshot+md5 | R7 |
| P0-9 | QA | S | **C18** per-series session coverage and age vs expected lag (all four feeds + stores; swing/carry >5 sessions AMBER, >10 RED). **C19** value sanity: v ≤ 0, \|Δ1D\| > 8σ, Δ across a hole, 2Y curve impossibility (with C17), commodity front ≠ curve front. **C20** cross-face agreement: BTC/CL/GOLD Δ1D within 0.05 pp; FX crosses; duplicate instruments | P0-1..6 | R8 |
| P0-10 | PIPELINE | M | `seed_xasset_history.py` **detached** seed (~200 symbols, checkpointed) + nightly upsert | P0-1 convention | History depth for every card |
| P0-11 | PIPELINE | M | `insights_lib.py` + `measure_macro_baserates.py` (port the lane scripts, 95% unified, rule hashes) → `insights_basetable.json` | P0-10 | Labels for every finding below |
| P0-12 | PIPELINE | M×4 | Four face engines + assembler → `web/data/macro_insights.json`. Build order Gauges → FX → Commodities → Crypto: verdict, ≤5 findings, recs, ranked table, tested-null, chips, freshness | P0-11 | The validated findings (next table) |
| P0-13 | UI | M | `web/macro_insights.js` (one renderer, evidence chip + drawer), 4 customTop wrappers + Backdrop strip in `macroChromeHtml`, face renames, boards collapsed under the insights (FX 27×27, crypto 150-coin), cache-bust `app.js?v=` and `macro_insights.js?v=1` | P0-12 (build against a fixture first) | Verdict-first faces |
| P0-14 | QA | S | **C21** insights integrity: every VALIDATED card matches the basetable label; verdict recomputed from its terms; rule_hash unchanged; basetable ≤10 days; n_eff ≥ 20; stale verdict inputs greyed and excluded. **C22** feed size ≤150 KB and no `web/` file >25 MiB | P0-12 | Trust in the labels |

**Validated findings P0 delivers** (label subject to re-measure at 95% in P0-11):

| Face | Finding | Measured result | Equity action |
|---|---|---|---|
| Gauges | 6-flag risk bucket | SPX 21d ≥5% dip odds 11.7% (0–1 flags) / 18.0% base / 36.9% (3+); Nifty 16.2 / 20.9 / 36.6; realised vol 12.5% vs 27.8% | Size: the same ATR stop takes ×0.59 size when stressed |
| Gauges | HY OAS +0.50 over 21 sessions | Dip odds 37.3% vs 18.0%, CI [+10.7, +27.3], n_eff 33 | Review leveraged value names on the trigger |
| Gauges | US10Y +20 bp in 2 sessions → INR | USD/INR (pre-stated) validated; SGD/INR +1.32% vs +0.47% next 21d (post-hoc target: shown as derived) | ~0.85 pt S$ drag on India holdings; live now |
| FX | USD cushion | SPY worst-decile months: USD/SGD +0.91% [0.45, 1.36], USD/INR +2.26%, n 29, halves agree | Keep the US book unhedged; size US risk in S$ |
| FX | Home-currency translation | Arithmetic on verified bars (Nifty −6.8 pts, KOSPI +5.0 pts YTD) | Set India hurdles in S$ |
| FX | Realised-vol range cone | ±2σ holds SGD 94%, INR 89%, JPY 91%, KRW 93% (281 months) | Stop and hedge sizing; INR's fat tails |
| Commodities | Transmission betas (weekly, after market) | Brent → XLE +0.41, ONGC/OIL +0.26, OMCs −0.11, paints −0.16; Cu → NSE Metal +0.25, FCX +1.06; Au → GDX +1.76 | "Where commodities touch your book" table |
| Commodities | OVX ≥ 3y p80 → dip odds | XLE 31.5% vs 21.3%; OMCs 38.8% vs 30.1%; Nifty 13.8% vs 8.0% (90% CI in lane; re-check at 95%) | Size energy users and India exposure for ~1.4× vol; live now |
| Commodities | OVX band calibration | 1σ band holds 73.4% vs 68% fair; realised/implied 0.64 | Oil options usually overprice movement |
| Crypto | Exposure rank + regime | Rank corr 0.56, positive on 100% of dates; regime persists 77% at 63 sessions | Treat MSTR/COIN/HOOD/CRCL as 1.0–1.5× BTC; hedge WL_06 miners with QQQ logic |
| Crypto | Weekend gap monitor | BTC Fri→Sun ≥5%: Monday same sign COIN 82% (n 22), RIOT 72%, MARA 68%, CLSK 66%; open gap ~2× normal | Monday 08:15 SGT: respect stops, halve new entries in those four |

### P1

| ID | Lane | Eff | Item | Depends |
|---|---|---|---|---|
| P1-1 | PIPELINE | S | What-changed feeds on all four (diff vs the previous block: label changes, flag crossings, new 20-y extremes, \|z\| ≥ 2, curve flips on liquid months, crypto chips crossing p10/p90) | P0-12 |
| P1-2 | PIPELINE | S | Home card from `backdrop[]` (`build_home.py`); Picks risk-bucket chip | P0-12 |
| P1-3 | UI | M | Board columns: Gauges Pctl + Age, rates in bp, Technicals group; FX "3M pct since 2003", FX-trader columns collapsed; Commodities z, pctl, basis, months, IV pctl, heat on z, Roll/yr → "Futures detail"; Crypto 6M, Type, TV link, Volume/Listings hidden | P0-10 |
| P1-4 | PIPELINE | S | Gauges board content: HY/IG/EM OAS, 10y−2y, 10y−3m, breakevens, NFCI/STLFSI4, S5TH/S5FI/ADD, PCCE, AAII, VIX9D, SKEW, Asia 10Y; move the FX crosses; drop ^NSEI | P0-10 |
| P1-5 | UI | M | Company view exposure row (crypto β/regime/gap state; commodity driver β) in `company.js` | P0-12 |
| P1-6 | PIPELINE | S | Crypto weekend-gap arming on the Monday 08:15 rung (closed Sunday bar; 06:15 = "provisional") | P0-12 |
| P1-7 | PIPELINE | M | FX carry-to-vol from 3M bills + unwind flag (DESCRIPTIVE until measured); FX strength leaderboard (explanatory only, per the NULL below) | P0-10 |
| P1-8 | PIPELINE | M | Own-panel breadth per Asian market, then measure breadth → own-index dip odds | P0-11 |
| P1-9 | UI | S | Remaining copy/docstring fixes; duplicate defaultSort (app.js:4076/4085); Brent row | — |

### P2

COT/COT2/COT3 positioning percentiles on all four (weekly, 3-day lag, verified against cftc.gov; DESCRIPTIVE: no measured edge
anywhere) · EIA inventory surprise · commodity coverage (ALI, ZL/ZM, CC, LE/HE, BCOM benchmark column) · Markets Energy/Materials
read-through chip · measure the commodity "implied vs actual gap" reversion before calling it a signal · Gauges composite
risk-appetite score **only if** it beats the 6-flag count out of sample · FX event overlay and REER (US/China only on TV) ·
IBKR CME FX-option implied vol (within the 100-request cap) if the realised-vol cone proves insufficient.

### Findings that FAILED measurement (show as "Tested, no edge" or DESCRIPTIVE, never as a signal)

| Face | NULL (tested, no edge) | DESCRIPTIVE / PROVISIONAL only |
|---|---|---|
| FX | Currency-strength rank → market tilt (−0.23%/mo, CI −0.62 to +0.17); strong-dollar rule; yen spike → Nikkei; KRW/TWD-weak rule; COT extremes, 13 weeks (EUR/JPY/AUD) | Weak dollar → Asia ex-JP (t 1.26); INR −2% shock → Nifty; strong Asian currency → own market (t 0.83 clustered). **Drop** the Trend-chip "fade, t −6.9" claim until a script reproduces it |
| Gauges | Every 3-month direction test; VIX/VIX3M > 1; put/call > 0.75; sector excess after a rate spike (XLF/KRE/XLU/BankNifty) | S5FI < 15 washout (+4.6% vs +2.5%); AAII bull−bear < −20; breadth-alone dip odds; index-near-high divergence (n 7); VIX premium by term bucket; HY OAS *level* (context only) |
| Commodities | CL curve state → XLE; WTI backwardation → next quarter; cross-sectional carry and momentum (CIs span 0, negative post-2010); gold COT crowding; oil → rupee at any horizon (keep as the anti-myth card); Cu/Au leads yields; sugar/wheat → FMCG; "OMCs lag after oil spikes" | PROVISIONAL: big oil month → NSE Energy −Nifty +3.1 pp; Cu/Au top tercile → XLB−SPY. DESCRIPTIVE: OVX dip odds for SPY and NSE Energy; implied-vs-actual gap column |
| Crypto | All crypto → QQQ/IWM timing (~80 lane tests); BTC −25% crash; dominance + TOTAL down; MVRV bands; Pi-Cycle; perp-premium extremes; USDT +5%/30d (fails era-matched base); weekend-gap sign for MSTR/HOOD/IREN/QQQ; beta as a precise level | ETF-outflow decile (halves flip: 2025–26 only); BTC < 200d → crypto equities; low DVOL → gap risk (misses by a hair) |

---

## 7. Risks

- **Anonymous TradingView socket.** It is unofficial. Symbols vanish (TVC:DJI 09-22) or go silently stale (INTOTHEBLOCK
  series ended in 2025), and throttling is possible.
  - Mitigations: concurrency 1; detached, checkpointed seeds; per-series expected-lag staleness (C18) turns a dead series RED rather than showing it as current;
    fallback symbol pairs (CBOE:/TVC:, INDEX:/BITSTAMP:/COINBASE:); last-good face blocks marked stale; engines never fail the close run (`|| echo WARN`).
  - The deep store is our own asset and goes into the weekly backup release.
  - IBKR is not a fallback for these series: the Gateway wedges, and the 100-request cap is shared with the options job.
- **Vendor bad prints.** TW02Y spikes; Glassnode daily ETF flow (daily sizes differ by up to 40%, so use weekly sums only); coarse FX_IDC INR crosses
  (triangulate from USD legs); FRED series lag 1–7 days. Handle with guards in C17/C19 and freshness per series.
- **Overfitting and multiple testing.** More than 150 tests were run across the lanes. At 95%, several false positives are expected.
  - Controls: rules pre-stated and hashed; weekly re-measure with automatic demotion; post-hoc targets labelled PROVISIONAL;
    an n_eff floor; split halves; promote only rules with a mechanism (exposure, weekend price discovery, vol → drawdown).
  - Never combine flags across faces (§4.5) without measuring the combination.
  - Survivorship: today's miner, OMC and paint baskets exclude delisted names. No return edge is claimed from them, only exposure.
  - Regime breaks are real: ETF-era crypto, post-2010 commodity carry. The halves test catches some, not all.
- **app.js concurrency.** Peer sessions edit the 1.5 MB file (v=430 → 431 during this audit).
  - Take a snapshot + md5 before, and re-check the md5 immediately before each Edit. Serialise all app.js edits through the main session.
  - Limit app.js changes to the 5 hook lines plus copy lines; all logic lives in `macro_insights.js`.
  - Bump the `?v=` cache busters on every edit.
- **Public deploy.** No file may exceed 25 MiB. `macro_insights.json` targets ≤150 KB (C22) and the deep store stays in `data/`.
  `fundamentals.json` (20.3 MB) and `valuation_models.json` (21.2 MB) are already close to the limit, which is unrelated to this work but worth watching.
- **Public-site privacy.** The public site is a sanitised showcase. Recs name WL_06 and held tickers, so the public build must strip
  `recs[].applies_to` and watchlist references, or render a generic version. Run localhost-first review under `.deploy-hold`
  for the UI wave. The data-correctness fixes (P0-1…P0-6) can publish on the normal path.
- **Compute.** Engines target under 5 s each; the weekly measure runs detached. Measurement scripts load only the needed tickers from
  `ohlcv.parquet`, never the full panel (load_panel peaks at 9.3 GB).
- **Readability.** Four faces × (verdict + 5 cards + table) can become a new wall. Hard caps: 1 sentence, ≤5 cards, ≤4 recs, and the
  "tested, no edge" list collapsed by default.

---

## Critic review (adversarial pass, 2026-09-25)

Scope: this doc plus the DESIGN_* files, spot-checks of AUDIT_*/BENCH_* and the lane probe scripts and outputs in the
session scratchpad (`macro_insights_probe/`). Where a check was cheap I re-ran the lane's own script with one thing
changed; every number below comes from those re-runs. Severity: **S1** changes the P0 plan or a shipped verdict,
**S2** changes a finding's label or wording, **S3** hygiene.

### A. Findings whose measurement does not support the label they are given

1. **S1: the n_eff floor is undefined, and as written it demotes today's Gauges verdict.** §4.3 requires
   "n_eff ≥ 20 declustered episodes". The Gauges lane counted episodes as runs of the condition separated by more than 21 sessions.
   On that count, the calm bucket that drives today's verdict has **14 episodes for SPX (16 after my OAS-lag fix) and 13–15 for the Nifty**,
   so by this doc's own rule "CALM, 11.7%" is not VALIDATED. The count is the wrong measure for a persistent state:
   the same bucket holds **180 non-overlapping 21-session windows**. *Required:* before any label is computed,
   `insights_lib` defines n_eff once, as non-overlapping forward windows inside the condition with a minimum episode count
   (e.g. ≥ 10) as a second gate. Store both numbers in `evidence{}`. Re-derive every label with that definition.
2. **S1: the Commodities "live now" sizing finding fails at 95%.** I re-ran `commodities/design/measure.py` M4 with a
   95% block bootstrap (it was 90%):
   - OVX ≥ its 3-year 80th percentile → OMC dip odds: CI **[−1.6, +21.3]**, 15 episodes.
   - Same trigger → Nifty dip odds: CI **[−0.1, +13.2]**, 17 episodes.
   - Same trigger → XLE: CI [+2.8, +20.2], but only **18 episodes**, and the second half is just +3.0 pp against +19.5 in the first.

   §4.3 anticipated this demotion for the OMCs alone. In fact all three fall, and the XLE row fails the episode floor as well.
   *Required:* in §4.5 and the P0 findings table, relabel OVX → OMC/Nifty as DESCRIPTIVE and OVX → XLE as PROVISIONAL. Remove
   "size India exposure for ~1.4× vol; live now". Drop the Nifty/OMC leg of the §4.5 "India convergence" read.
3. **S1: "×0.59 size when stressed" double-counts volatility for an ATR-sized book.** The ratio compares forward realised vol
   in the stressed bucket (27.8%) with the all-days base (16.4%). But an ATR stop already sizes from trailing vol, and
   **forward vol ÷ trailing vol ≈ 1 in every bucket** (medians: 1.01 for 0–1 flags, 0.85 for 2, 0.95 for 3+; re-run on `gauges/measure.py` data).
   Applying ×0.59 on top of ATR sizing would shrink the position twice. The flags add information about **dip odds beyond trailing vol only
   when vol is already high**. Within the top third of trailing vol, dip odds are 17.9% with 0–1 flags and 39.7% with 3+. Within the bottom
   third, the calm bucket (10.2%) is no better than trailing vol alone (≈10%).
   *Required:* P0-11 adds a pre-stated **incremental test against a trailing-RV21 baseline**, and the verdict claims only what beats it.
   The sizing line becomes a dip-odds statement ("tail risk ×2 vs a vol-matched day"), not a vol multiplier.
   Today's CALM verdict should read "no extra risk beyond what ATR already shows".
4. **S2: the whole Gauges lane used 90% CIs, not only Commodities** (`gauges/measure.py` `np.percentile(diffs,[5,95])`).
   §4.3 names only Commodities. At 95%, with HY OAS lagged one session for FRED publication (it was same-day, a small
   look-ahead), E1 and E4 survive: calm −6.4 pp [−10.4, −2.9]; stressed +19.0 [+11.4, +26.8]; OAS +0.5 +18.6 [+9.2, +28.4].
   E7 survives at [+0.14, +1.68], but its second half is only **+0.23**. The Nifty calm bucket's second half is only **−1.5 pp**.
   *Required:* the text states the weak second halves (India legs) and does not describe them as "stable".
5. **S2: the Crypto exposure rank was validated on a metric chosen after the pre-stated one failed.** The pre-stated M2 PASS rule
   was pooled Spearman > 0.5 with both halves > 0.4. The result was **0.44, with halves 0.53 / 0.33**, a FAIL. The doc cites the
   within-date cross-sectional Spearman instead (0.56, positive on 100% of dates, n = 54 overlapping month-ends).
   *Required:* label it PROVISIONAL (post-hoc metric), or pre-register the cross-sectional metric and re-measure it on non-overlapping dates.
6. **S2: the USD cushion is robust, but its size is overstated for today's regime.** I checked all 21 phases of the monthly grid:
   USD/SGD is +0.64 to +1.48 and USD/INR +1.49 to +2.50. The quoted INR figure (+2.26%, 90% hit) comes from the luckiest end;
   INR hit rates across phases run 62–93%. The lane's own first, pre-stated run (SP:SPX 2016–26) gave **+0.51 [−0.19, +1.21],
   hit 46%**, and DESIGN_fx does not disclose it. The 2016+ declustered set gives SGD +0.52 (68%) and INR +0.84.
   *Required:* report the median across phases and a 2016+ figure next to the 2004+ one. The worked example becomes "≈0.93×", not 0.9×.
7. **S2: three of the four §4.5 verdicts are built from terms §4.3 bars from any verdict.**
   - Crypto "SUPPORTIVE": BTC vs its 200-day is NULL/DESCRIPTIVE for equities; ETF flow is DESCRIPTIVE (halves flip); leverage was untested.
     The GLASSNODE flow also mismatched a published figure (1,000 vs 715 $M on 09-22).
   - FX "Dollar neutral, firming": the strong-dollar rule is NULL.
   - Commodities "Oil SHOCK UP / metals growth pulse": the oil-month rule is PROVISIONAL, Cu/Au is PROVISIONAL, and the curve is NULL.

   *Required:* a face with no VALIDATED term shows a **state line** ("Oil +20.5% in a month, 95th pct; no validated equity signal
   from that") with a neutral tone and no label word. Only Gauges (and FX translation/cushion as exposure facts) gets a verdict word.
8. **S2: the effect sizes are not tested for materiality.** E7b's 0.85 pt one-month INR drag is about a fifth of the Nifty's
   one-month σ (~4.5%). Its USD/INR second half is +0.23. For a 3–6-month value sleeve, "don't add India on currency grounds this month"
   (DESIGN_gauges F2) is overreach. *Required:* a rec may change an action only when |effect| ≥ 0.25 × the target's σ over the same
   horizon. Below that, it is context.
9. **S2: no multiple-testing control and no forward record.** More than 150 tests were run at 95% with a halves filter, and no FDR step.
   Pre-registering "from 2026-09-25" rules that were discovered on the full sample does not make them out-of-sample.
   *Required:* (a) run Benjamini–Hochberg across the basetable and show the q-value in the drawer. (b) Add a P0
   **verdict/finding ledger** (`data/insights_ledger.jsonl`: daily label, terms, live flags). Score it forward like
   `model_tracking/`. It is the only true out-of-sample test these rules will ever get, and it costs an S.

### B. Data and verification

10. **S1: back-adjusted Brent goes negative, so P0-5's "back-adjusted deltas" breaks if it is implemented literally.**
    `fut_backadj.parquet` ICEEUR:BRN1! has a minimum of **−55.3** and averages −27.2 in 2016. CL1! also dips to −34.9.
    `verify_out.json` records BRN vs Dated Brent weekly corr **0.41** with a 98% level gap. DESIGN_commodities cites 0.91 / 1.6%,
    a figure no saved output reproduces. The lane's betas are sound, because `load.py` uses `adj.diff()/unadj.shift()`;
    my re-run of that index against Dated Brent gives corr **0.92**. *Required:* P0-5 specifies Δ = adj.diff()/unadj.shift() and never
    pct_change on an adjusted level. C19 flags any adjusted level ≤ 0. The saved verify output is regenerated so it matches the doc.
11. **S3:** house rules hold. Every input is TV-served (TV's FRED:/GLASSNODE:/COINMETRICS: mirrors included). Nothing is Yahoo,
    nothing is usage-billed, and IBKR is not used. P0-4 still re-seeds HYG/LQD, which carries the Yahoo splice.
    `BINANCE:BTCUSDT.P_PREMIUM` units are still unconfirmed, so keep it out of every card until verified.

### C. Leader capabilities missed that matter to this owner

12. **S2: event calendar with measured move sizes.** BENCH_gauges F13 and BENCH_fx F12 found it: FOMC/CPI/RBI/MAS dates, plus our own
    measured SPX/Nifty/USDINR |move| on event days vs other days. It then fell to P2, and only as an "FX overlay". For a 5% options sleeve
    (up to 9 months) and 25% swing, it is the most-used leader feature (TV, Bloomberg ECO). *Required:* probe the TV calendar endpoint in P0
    (an S job). Build it in P1.
13. **S2: hedge cost is missing from "keep the US book unhedged".** The rec cites the cushion but not the carry the owner would pay or earn
    to hedge. It is available from `TVC:US03MY` − `TVC:SG03MY` (both verified in DESIGN_fx). *Required:* one line in the FX verdict.
14. **S2: the equity side is fixed baskets, not his book.** The transmission and exposure tables use OMC/paint/miner baskets. The leader
    pattern (Koyfin/Bloomberg factor exposure) ranks **his** names. *Required:* the ranked tables score `watchlists.json` plus WL_15/16 and the
    current picks by driver beta (Brent, Cu, Au, BTC, USD/INR) from `ohlcv.parquet`. The baskets stay as evidence rows.

### D. P0 size and dependencies

15. **S1: P0 is too big to be one wave.** It has 14 items, 5×M plus the M×4 engines: roughly 15–18 working days. The insight layer then
    waits on a detached ~200-symbol seed (P0-10), then the basetable, before anything reaches the owner. *Required:* split it.
    - **P0a (correctness, publishes on the normal path):** P0-1…P0-6, P0-8, P0-9 (AMBER-only, see 18), and the ledger.
    - **P0b (one vertical slice):** lib + basetable + **Gauges engine only** + renderer + Home card (move P1-2 up). This proves the feed,
      renderer and labels end to end on the one face with a real verdict.
    - **P1:** FX (translation table + cushion), then Commodities and Crypto. Use a state line until each has a VALIDATED term (see 7).
16. **S2: P0-7 depends on unprobed data.** It needs the ETF issuer archive (IBIT/FBTC/GBTC shares × NAV). No probe shows TV serving
    ETF shares outstanding or NAV daily. *Required:* move it to P1 behind a probe. The commodity dated-curve archive can stay.

### E. Placement

17. **S2: the strip location is stated two ways, and the sizing verdict is buried.** §5.1 says the strip goes above the four
    cross-asset faces. §4.4 paints it in `macroChromeHtml()`, which is every Macro face, including the Market × sector home face.
    *Required:* pick one. My recommendation: all faces, because it costs one line and Market × sector is what he reads first. The Home card
    and Picks chip carry the only validated sizing verdict. They are P1 while four face engines are P0, so they move to P0b.

### F. Regressions the plan does not guard against

18. **S1: Home, Picks and options consumers of `macro.json` break silently.**
    - `build_home.py:763` pulls `GOLD`, `CL`, `BTC` and `NSEI` rows. §5.4 and P1-4 remove CL/GOLD/BTC and drop the ^NSEI row, which is
      the one Home reads. Home's gauges strip would lose four tiles with no error.
    - `engine_picks.py:493-617` stamps `regime_at_pick` and `vix_at_pick` from `macro.json` `regime`. P0-3 changes the VIX3M input
      (0.887 → 0.850), which changes regime labels partway through the picks track record.
    - Home already shows that 2-input regime (`build_home.py:814`, `home.js:109/129`). After P0 it would say RISK ON beside a Gauges verdict
      that disagrees, which breaks the cross-tab alignment rule.
    - `engine_option_models.py:64` takes the risk-free rate from the `macro.json` US13W row.

    *Required:*
    - Remap Home's `want` list (NSEI → NSE:NIFTY; CL/GOLD/BTC read from the settled commodities/crypto values) in the same change that
      removes the rows.
    - Log a dated regime-definition break in the picks tracking.
    - Retire or relabel Home's regime chip when the risk-count verdict lands.
    - Add a test that US13W survives.
19. **S1: the QA gate will turn RED on the fixes themselves.**
    - `qa_checks.py:170-190` runs C3 null-regression drift on fx/macro/commodities/crypto.json. P0-2 deliberately blanks Δ across holes,
      and §5 removes rows. Both raise null and row-count drift.
    - `commodities.json` requires `open_interest`, and `crypto.json` requires `composite`/`btc_dominance_pct`. P0-5 and P0-6 must keep them.
    - The gate is already chronically RED and blocks the 06:15 publish. New RED checks C18–C22 would block it further.

    *Required:* re-seed the C3 baselines in the same deploy as P0-2. Launch C18–C22 **AMBER-only for a 10-session burn-in**.
20. **S1: the restamp and backfill write to shared stores.** `engine_rotation.py:113,459` (first-wins ^GSPC and India sector columns),
    `engine_options_india.py:764` and `common.usd_divisor` (latest `fx_series` value per currency, all market sizing) all read
    `macro_series`/`fx_series`. The one-time backfill is exactly the read-modify-write that once wiped `fx_series` (`common.py:716`;
    QA fixture `fx_series_wiped_27row`). *Required:* the backfill goes through the existing floor guard. Snapshot both parquets first.
    Diff the rotation India columns and `usd_divisor` for all 26 currencies before and after, and add both diffs to the P0-1 acceptance test.
21. **S3:** keep `MACRO_FACES` ids and `macroRoute` hashes unchanged; renames touch labels only. The insight verdicts use fixed windows and
    must not read `state.macroHorizon`. The board under them still does, so the collapsed board must keep the shared horizon buttons working.
