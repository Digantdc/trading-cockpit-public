# DESIGN — Macro › 💱 FX face: from reference board to decision page (Phase 1 design)

Date 2026-09-25 · Inputs: `AUDIT_fx.md`, `BENCH_fx.md` · Probe + measurement scripts and raw output:
`scratchpad/macro_insights_probe/fx/` (`probe3.py`, `verify_scan.py`, `measure.py`, `measure2.py`, `measure3.py`, `today.py`,
`fx_all.parquet` = every probed series merged, `*_out.txt`). TradingView only (anonymous chart socket through
`pipeline/tv_ws_history.pull_daily`, one socket at a time, and the scanner through `pipeline/tv_source.scan`). No Yahoo,
no IBKR market-data requests, nothing billed per use. Nothing under the project was edited except this file.

**The design in one line:** put a verdict and a "what FX did to your markets, in S$" table on top. Then show only the
FX→equity rules that survived measurement, labelled honestly. Move the 27×27 board underneath. None of this can ship
until the history gaps and the frozen carry are fixed (P0), because every number on the face depends on them.

---

## 1. Data feasibility probe (STEP 1)

Checks: a second TV symbol means OANDA through the scanner. "Published" means a figure I found on the web and matched.

| Series | TV symbol | ok | bars | first | Latest vs check | Usable? |
|---|---|---|---|---|---|---|
| USD legs, Asia + G10 | `FX_IDC:USD{JPY,KRW,TWD,IDR,THB,MYR,PHP,MXN,BRL,SGD,INR}`, `EURUSD`, `AUDUSD` | yes | 6000 | 2003-09 | USDJPY / USDSGD / EURUSD / AUDUSD / USDCNH within 0.003% of OANDA | **Yes** |
| USD/CNH | `FX_IDC:USDCNH` | yes | 3841 | 2012-01 | 0.002% vs OANDA | Yes (starts 2012) |
| SGD/INR direct | `FX_IDC:SGDINR` | yes | 5037 | 2007-06 | its inverse `INRSGD` is 0.31% off | Triangulate from the USD legs instead (audit L5) |
| KRW / TWD / IDR inverses | `FX_IDC:KRWUSD`, etc. | yes | – | – | 0.2–0.5% off the USD leg | **Don't use** the inverse symbols; triangulate |
| Nikkei 225 | `TVC:NI225` | yes | 6000 | 2002-04 | 65,513.77 on 09-24; published 65,513.94 | **Yes** |
| KOSPI | `KRX:KOSPI` | yes | 6000 | 2002-05 | 7,080.92 on 09-23 = published 7,080.92 | **Yes** |
| TAIEX | `TWSE:IX0001` | yes | 6000 | 2001-11 | matches the scanner (same source) | Yes (the scanner is not an independent check) |
| Nifty 50 | `NSE:NIFTY` | yes | 6000 | 2002-07 | 23,063.1 on 09-24 = published 23,063.10 | **Yes** |
| STI | `TVC:STI` | yes | 6000 | 2002-12 | matches the scanner | Yes |
| Hang Seng | `HSI:HSI` (not `TVC:HSI`, which fails) | yes | 6000 | 2002-06 | matches the scanner | Yes |
| Shanghai / JCI / SET | `SSE:000001`, `IDX:COMPOSITE`, `SET:SET` | yes | 6000 | 2001-02 | match the scanner | Yes |
| India IT / Bank Nifty | `NSE:CNXIT`, `NSE:BANKNIFTY` | yes | 6000 | 2002 | match the scanner | Yes (exporter/importer baskets) |
| Currency indices | `TVC:DXY` (1999), `EXY/JXY/BXY/SXY/AXY` (2007) | yes | 4.8–7k | – | DXY 101.27 on the scanner | Yes (G10 only, no SGD/INR index) |
| Broad / EM dollar | `FRED:DTWEXBGS`, `FRED:DTWEXEMEGS` | yes | 5193 | 2006-01 | last print 09-18 (weekly lag) | Yes, as a regime cross-check |
| 3M bills (carry) | `TVC:IN03MY`, `TVC:SG03MY` (2000), `TVC:JP03MY` (2011), `TVC:US03MY` | yes | 3.9–7k | – | IN 5.39 = RBI 91-day cut-off 5.3900%; SG 1.72 vs MAS 6M bill 1.74% on 09-15 | **Yes** (consistent 3M carry, deeper than 2Y) |
| CFTC positioning (TFF) | `COT3:097741/099741/232741_F_LMP_L/_S/_OI` | yes | 1058 wk | 2006-06 | JPY lev-fund 110,302 / 87,132 and OI 542,802; EUR 103,260 / 131,416 / 920,035; AUD 92,993 / 31,858 / 493,141: **exact match** with the cftc.gov report of 2026-09-15 | **Yes** (context only, §2) |
| FX implied vol | `CME:EUVL`, `CME:JPVL`, `CME:EUVL1!`, `CBOE:EVZ` | **no** | – | – | – | Not on TV. Use a realized-vol cone |
| SGD/INR effective rates | `FRED:NBSGBIS`, `RBSGBIS`, `NBINBIS`, `RBINBIS` | **no** | – | – | – | Not on TV. BIS REER is served for US/CN only |

Sources: [CFTC TFF 2026-09-15](https://www.cftc.gov/dea/futures/financial_lf.htm) ·
[Nikkei 09-24](https://www.tradingkey.com/analysis/stocks/more/262184314-japan-south-korea-stocks-kospi-nikkei-softbank-kioxia-tradingkey) ·
[KOSPI 09-23](https://www.businesskorea.co.kr/news/articleView.html?idxno=277657) ·
[Nifty 09-24](https://www.business-standard.com/amp/markets/news/stock-market-live-september-24-sensex-today-nifty-gift-nifty-nse-share-price-brent-crude-oil-price-126092400122_1.html) ·
[RBI 91-day](https://tradersunion.com/news/central-banks/show/3450164-rbi-treasury-bill-auction-cutoff-yield/) ·
[SG T-bill](https://growbeansprout.com/t-bill-auction-24-sep-2026).
Probe politeness: 35 symbols pulled one at a time with 0.8 s sleeps, about 1–8 s each. There were no repeated errors.
An 11-year history is too short for these base rates. Every study below uses 2004→2026.

## 2. Measured, not asserted (STEP 2)

> Methodology note (added 2026-09-25, fix lane): the rules in pipeline/baserates/fx.py were pre-registered *after* the Phase-1 lane work had already looked at similar patterns in this history, so every label shipped today is in-sample. Only rows logged to data/insights_ledger.jsonl from 2026-09-25 onward are out-of-sample. The feed carries this as `sample_note`, shown as a 'Sample' row in every evidence drawer.

I wrote each rule down before running it (see the docstrings in `measure*.py`). Method: each trigger is declustered, so
after a hit the next one can't start until the horizon has passed. The unconditional baseline samples every h sessions.
The CI is a 95% bootstrap of the mean. The split-half cut falls at 2015-05. Returns are in USD unless noted.

| # | Rule, stated in advance | n (events) | Conditional mean / hit | Unconditional | Split halves | Label |
|---|---|---|---|---|---|---|
| R1 | In SPY's worst 10% of 21-day windows (2004-26, non-overlapping monthly grid), how did USD move against SGD and INR? | 29 | USD/SGD **+0.91%** (CI 0.45 to 1.36), rose in 76% of cases. USD/INR **+2.26%** (CI 1.58 to 2.99), rose in 90% | USD/SGD −0.09, USD/INR +0.28 | SGD: +1.22 and +0.59, both CIs > 0. INR: +3.02 and +1.46, both CIs > 0 | **VALIDATED** (a hedge/risk fact that happens at the same time, not a forecast) |
| R1b | Same sample: how volatile were SPY's 21-day returns in each home currency? | 282 | SD 4.24% in USD, **3.86% in SGD**, **3.90% in INR**. corr(SPY, USD/SGD) = −0.42 | – | – | VALIDATED (descriptive statistic) |
| R2a | DXY up 3% or more over 63d → Asia ex-JP basket (equal-weight KOSPI/TAIEX/STI/Nifty/SET/JCI in USD), next 63d | 34 | +1.86% (CI −3.05 to 7.39), hit 56% | +2.54% | +2.98 / +0.98 | **NULL** (t = −0.23) |
| R2b | DXY down 3% or more over 63d → same basket, next 63d | 32 | +5.08% (CI 1.97 to 8.53), hit 69% | +2.54% | +7.66 / +3.08 (second-half CI spans 0) | **DESCRIPTIVE** (t = 1.26) |
| R3 | USD/INR up 2% or more over 21d → Nifty next 21d in INR (in SGD) | 90 | +0.50% (+0.04% in S$) | +1.08% (+0.76%) | +0.77 / +0.11 | **DESCRIPTIVE**: softer, not negative (t = −0.67) |
| R4 | USD/JPY down 3% or more over 10d (yen spike / carry unwind) → Nikkei next 21d in JPY | 62 | +1.24%, hit 73% | +0.81% | +0.81 / +1.75 | **NULL**: no measured damage to the Nikkei |
| R5 | USD/KRW up 5%+ over 63d → KOSPI in USD next 63d. USD/TWD up 3%+ → TAIEX in USD | 26 / 27 | +5.23 / +2.00 | +2.91 / +2.67 | halves disagree | **NULL** |
| R6 | Monthly: rank 7 Asian markets by currency strength over 3M. Top 3 minus bottom 3, equity return in USD over the next 21d | 279 months | **−0.23%/month** (CI −0.62 to +0.17), hit 46% | 0 | −0.29 / −0.16 | **NULL**: a currency-strength leaderboard is **not** a market-tilt signal |
| R8 | USD/KRW down 5%+ over 63d (won strong) → KOSPI in USD, next 63d | 22 | +5.29% (CI 1.3 to 9.7) | +2.91% | +7.30 / +2.88 (second-half median −1.6) | **DESCRIPTIVE** |
| R9 | Pooled: any of the 6 Asian currencies up 5%+ over 63d → its own market in USD, next 63d | 82 (43 quarter clusters) | +5.13%. Clustered by quarter: +3.96% (CI 1.3 to 6.6) | +2.44 (clustered +2.58) | +6.46 / +3.51 | **DESCRIPTIVE**: t falls from about 2.2 to **0.83** once events are clustered by quarter |
| R7 | Realized-vol cone: σ₁M = rv20·√(21/252). Share of 21-day moves that land inside ±1σ and ±2σ (2004-26) | 281 each | ±1σ: SGD 63%, INR 62%, JPY 68%, KRW 69%. ±2σ: SGD 94%, **INR 89%**, JPY 91%, KRW 93% | target 68 / 95 | – | **VALIDATED** as a calibration. The tails are fat, so show the measured hit rate beside the band |
| COT | Leveraged-fund net position as % of OI at the 3-year ≥90th / ≤10th percentile → currency index 13w later (bench probe) | 7–11 per side | all CIs span 0 | – | – | **NULL**: show as context only |

**Read-across.** Two things hold up. (1) The USD cushions an SGD/INR holder of US stocks exactly when it matters.
(2) A realized-vol range is a usable stop/hedge band once it carries its measured miss rate. Everything that tries to
forecast an equity market from its currency comes out DESCRIPTIVE or NULL. That includes the most obvious one, R6, "tilt
toward markets with strong currencies". So the leaderboard must be framed as **translation** (what FX did to your S$
returns), never as a buy list. That result is itself a key finding and the face should say it.

## 3. Design (STEP 3)

### (a) Verdict line: one sentence, computed nightly in `build_fx_insights.py`
Three slots, each chosen by a fixed rule:
1. **Dollar regime.** DXY 63d change: +3% or more = STRONG, −3% or less = WEAK, otherwise NEUTRAL. A qualifier comes
   from the 21d change: "firming" at +1.5% or more, "softening" at −1.5% or less. It uses the same thresholds as R2, so
   the verdict and the evidence cards agree. Gauges shares this definition.
2. **Home-currency story.** Whichever of his markets has the largest |FX effect on its S$ return, YTD|. FX effect =
   (1+r_S$)/(1+r_local) − 1.
3. **Rarest move.** The currency (among the 12 legs of his markets) whose 3M move sits at the most extreme 20-year
   percentile. It is shown only when that percentile is ≥ 95 or ≤ 5.

Template: "Dollar **{regime}**{, qualifier} (DXY {d21}% 1M, {d63}% 3M). In S$: {story}. Rarest move: {ccy} {move}% in 3M,
a {pct}th-percentile 3-month move since 2003 ({effect} on {market} YTD in S$)."

**Worked example, 2026-09-24 NY close** (true TV sessions, not today's broken fx.json): "Dollar **NEUTRAL, firming**
(DXY +2.1% 1M, +0.1% 3M). In S$: the rupee is the story. SGD/INR is up 7.4% YTD, which turns Nifty's −11.7% into
**−17.7%** in S$. Rarest move: KRW +11.4% vs USD in 3M, a **99th-percentile** 3-month move since 2003 (+5.0 pts on KOSPI
YTD in S$: +68.0% local becomes +76.5%)."

### (b) Key findings: at most 5 cards, each with evidence

Every card has the same evidence block:
`Rule · Window 2004-09→2026-09 · n events (clusters) · mean | median | hit % · 95% CI · baseline · split halves ·
label [VALIDATED | DESCRIPTIVE | NULL] · re-measured {date}`. The plain-English sentence comes first and each term is
defined inline. The card state is ACTIVE when the rule's trigger is on today, otherwise REFERENCE.

| Card | Wording template (today's numbers) | What it means for equities |
|---|---|---|
| K1 USD cushion (VALIDATED) | "When US stocks have their worst months, the dollar usually rises. In SPY's worst 10% of months (n=29 since 2004) USD rose +0.9% vs SGD (76% of the time) and +2.3% vs INR (90%). Worked example: S$100k of US stock in a −7.8% month lost about S$6.9k, not S$7.8k." | Don't hedge the USD on the US book. In S$, a US drawdown is about 0.9× what it is in USD, and about 0.73× in INR. Size US risk in home currency. |
| K2 What FX did to your markets (arithmetic) | Table: market · local YTD · S$ YTD · FX effect. Today: KOSPI +68.0 → +76.5 (**+5.0**); Nifty −11.7 → −17.7 (**−6.8**); TAIEX +65.8 → +62.6 (−1.9); Nikkei +30.1 → +27.8 (−1.8); S&P +12.5 → +12.0 (−0.45); HSI −0.45; STI 0 | Returns in S$ are what he banks. For the 3–6 month value sleeve, set hurdles in S$. India needs about 7 pts more local return this year just to break even. |
| K3 Strength rank ≠ tilt (NULL) | "Tilting toward the Asian markets whose currency rose most in 3 months did **not** beat the weakest-currency markets over the next month: −0.23%/month, CI −0.62 to +0.17, 279 months." | The leaderboard explains past S$ returns. Don't use it to pick markets. |
| K4 Rare move + what followed (DESCRIPTIVE) | "KRW is up 11.4% in 3M (99th pct). Past cases of an Asian currency rising 5%+ in 3M: that market then returned +4.0% over 3M in USD vs +2.6% normally (43 quarter clusters, t 0.83). Not a reliable signal." | Korea's currency windfall is already in the price. Don't add exposure because of the currency. Your S$ gain exists only if you sell. |
| K5 Rule watch (rotates): INR shock / weak dollar / yen spike | Shows the rule nearest its trigger with its distance, e.g. "Yen-spike rule (USD/JPY −3% in 10d): not active. USD/JPY is **+2.8%** in 10d, the opposite direction. When it fired (n=62), the Nikkei was **not** hurt: +1.2% vs +0.8% over the next month." | Carry-unwind fear alone is no reason to cut Japan. INR shock (inactive, USD/INR +0.4% in 21d): Nifty softer afterwards, not negative. |

### (c) Ranked recommendations / shortlist (top of the face, under the verdict)

Ranked by evidence label first, then by how much of his book they touch:
1. **Keep the US book unhedged** in SGD and INR terms. [K1 VALIDATED] Always shown.
2. **Judge the India sleeve in S$.** The INR drag is −6.8 pts YTD. Show the break-even local return needed for a flat
   S$ outcome. [K2 arithmetic]
3. **Use the 2σ one-month band for hedge and stop sizing, and quote its miss rate.** USD/SGD 1.2555–1.3029 (misses 6%
   of months). USD/INR 93.96–97.97 (misses **11%**, the fattest tails). USD/JPY 149.3–168.8. [R7 VALIDATED]
4. **Currency-driven equity ideas: none qualify today.** Show the KRW / weak-dollar / INR cards as DESCRIPTIVE context
   with their distance to trigger. [K3–K5]
The shortlist table is "Currency tailwind/headwind for your markets": 7 rows ranked by |FX effect in S$, YTD|, plus 1M
and 3M columns, the currency's 3M 20-year percentile, and a chip for any active rule.

### (d) Columns and controls: keep, add, demote

- **Keep:** pairs table core (last, Δ1D/5D/1M/3M/YTD, 52w Pos, Vol 20d, Z 90d, vs 50d/200d, spark); numeraire chips;
  board; region filter.
- **Add:** `3M pct (since 2003)` column (percentile of the 3M move against its own history, from the deep store).
  Freshness line (e). "What changed" strip, at most 5 lines ranked by rarity: new 20-year-percentile extreme, |z90|
  crossing 2, trend flip, rule turning ACTIVE, COT crossing its 90th/10th percentile (labelled context).
- **Demote** into a collapsed "FX-trader columns" group: ATR %, Δ1M/ATR, Carry, Carry 20d. He has no FX sleeve, and
  these are the stale ones. Re-show carry as **3M-bill carry** (`TVC:xx03MY`, verified) with carry ÷ vol once fixed (P2).
- **Board:** moves below the verdict, cards and shortlist, and is collapsed by default on first visit. The ▦ toggle
  already exists (`state.fxBoardHidden`). Leave the palette as it is.
- **Fix copy:** the Trend chip is "descriptive", painted neutral until the fade study is reproduced (M3). The horizon
  tip says it only moves the board (M4). Currency count: 27 / 26 rows (L1). Remove the duplicate `defaultSort` (L2).
- **Don't add:** retail sentiment, consensus targets, fair value / PPP, intraday strength meters (bench §8).

### (e) Freshness display (one line under the verdict)
"Spot: NY close {as_of} · history {n_missing}/30 sessions missing · carry: {carry_as_of} ({tenor}) · base rates
re-measured {br_as_of}, 2004→ · COT: week of {cot_date}". Spot older than 2 sessions turns AMBER. Carry older than 5
turns AMBER, older than 10 RED, and the carry column is greyed. It is aged against the newest session-dated file, per
the freshness-indicator rule.

### (f) Placement: stay a Macro face
FX isn't a sleeve he trades. It's the lens that converts every country's equity return into his currency. Its readers
(Countries/Markets USD restatement `countryToUsd` app.js:8530-8554, engine_macro FX blocks, M-022) all sit in or next to
Macro. A separate Cross-Asset tab would put the "what does FX do to my equities" answer one click further from the
country board it modifies. The nav consolidation of 09-03 also argues against adding tabs. **Keep it as the 💱 face.**
Syndicate the verdict line into Home's hero (a one-line `fx_verdict` in home.json) so the answer reaches him without
opening Macro. (The Gauges/Commodities/Crypto split question belongs to those lanes. The dollar-regime definition here
is the shared one.)

### (g) Build items

**PIPELINE**
| Pri | Item | Effort |
|---|---|---|
| P0 | Make `fx_series` self-healing: each close run upserts the last 10 `FX_IDC` bars for the 26 USD legs via `tv_ws_history.pull_daily` (one socket, concurrency 1) under the **session** date. Drop the US-holiday gate (engine_fx.py:207-214). Backfill the 68 missing weekdays once. | S |
| P0 | Change columns by **session**, not row: `pct_change_over` / `build_board` (engine_fx.py:278, 287-291) look back on the date index. Re-emit the 09-24 values and diff them against the TV bars (USD/KRW 1D should read −0.05). | S |
| P0 | Carry refresh: read live 2Y from `macro_history` (16/25) plus a 3M fallback `TVC:xx03MY`, with a curve/spike guard (\|Δ\| > 150bp/day, or 2Y outside [min(5Y,10Y) − 250bp, max + 250bp] → hold the last good value; TW02Y case). Stamp `swing_as_of` / `carry_as_of` in fx.json. Schedule `fetch_fx_swing.py` (ATR bars) in run_close_refresh.sh after engine_fx. | S |
| P1 | Deep store `data/fx_deep.parquet` (keep it separate so `fx_series` stays capped at tail(1650)): 26 FX_IDC legs + TVC:DXY/EXY/JXY/AXY + NIFTY/CNXIT/BANKNIFTY/STI/NI225/KOSPI/IX0001/HSI/SSE/SET/JCI + AMEX:SPY, 6000 bars, 2003→. **Detached**: `nohup python pipeline/seed_fx_deep.py &`, one symbol at a time, JSON checkpoint per symbol, resumes on restart, stops after 5 consecutive failures. Nightly: upsert the last 10 bars. About 45 symbols, a few minutes. | S |
| P1 | `pipeline/build_fx_insights.py` → `web/data/fx_insights.json` (~20 KB): verdict slots, K2 translation table, shortlist, 3M 20y percentiles, rule states and distance to trigger, the cone, what-changed (diffs yesterday's json). Base-rate cards are **re-measured weekly** (Sunday, reuse `measure*.py` logic: declustered, bootstrap CI, split halves, quarter-clustered t). Labels are assigned by rule: VALIDATED = CI excludes the baseline and both halves have the same sign with CI > 0 | M |
| P1 | Add a `pct3m_20y` field to engine_fx `build_row` (reads fx_deep) | S |
| P2 | COT3 weekly (EUR/JPY/AUD/GBP/CAD/CHF/MXN/BRL + DXY 098662): lev-fund and asset-manager net % OI with its 3-year percentile, as context only; verify against cftc.gov on first run | S |
| P2 | Carry ÷ vol from 3M bills, plus an unwind flag (top-3 carry pair falling ≥ 2σ in 10d); the flag stays DESCRIPTIVE until measured | M |
| P2 | Add `fx_verdict` to `build_home.py` → home.json hero line | S |

**UI**
| Pri | Item | Effort |
|---|---|---|
| P1 | New module `web/fx_insights.js`: `window.fxInsightsHtml(env)` fetches `data/fx_insights.json` once and renders the verdict, freshness line, cards (evidence block behind a ▸), shortlist and what-changed. Script tag in `web/index.html` **before** `app.js` (line 279); bump the `?v=` cache busters. | M |
| P1 | One hook in app.js at `fxTopHtml` (6164-6166): `(window.fxInsightsHtml ? window.fxInsightsHtml(env) : '') + fxNumChipsHtml(env) + fxBoardHtml(env)`. Board collapsed on first visit (default `state.fxBoardHidden`, app.js:16620). Snapshot + md5 before the edit, because peers edit app.js concurrently. | S |
| P1 | Copy fixes: desc app.js:4073, column guide 5992, horizon tip 8066, face tip 7991, chip caption 6160 ("22" → 27); dedupe `defaultSort` 4076/4085 | S |
| P1 | Column `3M pct (since 2003)` in the `fx.columns` def (app.js:4086-4125); FX-trader column group collapsed | S |
| P2 | Trend chip painted neutral, tip "descriptive — fade study not reproduced" | S |

**QA** (`pipeline/qa_checks.py`, next to C11/C15)
| Pri | Check | Effort |
|---|---|---|
| P0 | C17 `fx_session_coverage`: any FX_IDC session in the last 30 missing from fx_series → AMBER (RED if 3 or more) | S |
| P0 | C18 `fx_store_age`: carry or ATR store older than 5 sessions → AMBER, older than 10 → RED. `swing_as_of` missing → RED | S |
| P1 | C19 `fx_change_sanity`: recompute Δ1D/Δ1M from session dates for 6 key pairs; \|feed − recomputed\| > 0.05pp → AMBER; yield-curve spike guard hits get logged | S |
| P1 | C20 `fx_insights_integrity`: every card has n ≥ 20, CI, as_of ≤ 8 days, label in the allowed set, verdict slots non-null; the deep store's last date equals fx_series' last date | S |

## 4. Risks and open points
- Quarter clustering is the honest n for pooled FX events. Several "strong" results (R9 t ≈ 2.2 → 0.83) disappear
  under it, so the card builder must always report the clustered figure.
- SPY is used for R1 because `SP:SPX` on the socket stops at 2016. `TVC:SPX` (1990) is available as an alternative.
- KRW/TWD/IDR inverse FX_IDC symbols run 0.2–0.5% off. The build must triangulate every cross from the USD legs.
- Implied vol (IBKR CME FX options) stays out of scope until the 100-request budget is reviewed. The realized cone,
  with its measured miss rate, is the substitute.
