# 📊 Gauges face — audit (Phase 1, read-only) · 2026-09-25

**Verdict.** The face is a 71-row instrument board with a 5-item regime strip. It is fed every night, but
**four data defects make parts of it wrong today**:
- the store loses a US session whenever the close run crosses 08:00 SGT (4 of the last 11 sessions are missing, so "Δ1D" is really a 2-day change);
- IBKR's "no data" value of −1 was saved as a real price;
- VIX3M and VVIX have been stuck at their 09-01 values for 17 sessions;
- DJI has been stuck since 09-22.

It also **answers no question the owner can act on**. It has no verdict, no ranking of what is unusual, no
measured base rate, no link to the equities he trades, no staleness marker and no alerting. The good news:
TradingView's chart websocket serves every missing leader-grade gauge. That covers credit spreads, breadth, put/call, SKEW, VIX9D and NFCI, with 20–28 years of daily history, and a first probe already gives honest, measured drawdown odds.

Probe artefacts (scratchpad, not project): `…/scratchpad/macro_insights_probe/`: `ws_gauges_deep.parquet`,
`ws_probe2.parquet` (TV websocket pulls, 41 symbols), `base_rate_probe.py`, `dd_probe.py`.

---
## 1. Inventory: what the face shows today

| Element | What it is | Where drawn |
|---|---|---|
| Face switch | 7 faces; Gauges = tab id `macro`, route `#macro/gauges` | `MACRO_FACES` app.js:7988, `curMacroFace` :7999 |
| Horizon row | **Deliberately absent**: the engine ships fixed 1D/5D/1M/YTD windows | `macroChromeHtml` app.js:8034-8048 |
| Regime strip | chip RISK ON/NEUTRAL/OFF · SPY>200d ✓/✗ · VIX · VIX/VIX3M · HYG/LQD z · SOX/NDX 1m · one-line note | `macroTopHtml` app.js:6231 |
| Board | 71 rows, banded by REGION (US, Global, KR, TW, JP, HK, India) → CLASS sections | tab def `macro:` app.js:4128-4170 |
| Columns | Symbol (TV chart link) · Name · Last · Δ1D · Δ5D · Δ1M · YTD · 52w Pos · Z 90d · vs 50d · vs 200d · RSI 14 · Trend · 4M spark | app.js:4141-4168 |
| Controls | Region filter (reuses the sector control) · Class filter (reuses the signal control) · column sort · sections by `cls` | app.js:4133-4139 |
| Guide text | "A context board, not a screen: no forward base rates are attached… read it, don't filter it" | app.js:5986 |
| Downstream | Home tab reuses `regime` and 16 gauge rows (SPY, VIX, US10Y, HYG/LQD, DXY, …) | build_home.py:251, 753-765, 805 |

**Row mix (71):** Futures 4 · Index/ETF 10 · Volatility 4 · Credit 2 · Rates 5 · US ratios 4 · Commodity 3 (CL, GOLD, **DXY**) · Crypto 1 ·
per-country blocks 15 (USD/x + SGD/x + index for KR/TW/JP/HK/IN) · India Index 8 · India Sector 12 · India ratios 3.

### Lineage (source → pipeline → feed → renderer)

| Block | Source symbols (engine key → TV) | Leading edge | History | Feed fields |
|---|---|---|---|---|
| Futures, ETFs, indices, VIX, MOVE, HYG/LQD, yields, CL/GC/DXY/BTC | `TV_MAP` engine_macro.py:143-155 (32 tickers) | TV **scanner** snapshot `tv_source.live_closes`, stamped at `today_utc()` (:216-229) | `data/macro_series.parquet`, stored ∪ today, **clipped to 800 rows** (:260) | `rows[]`: last, chg1d/5d/1m/3m, ytd, rng52w, rv20, vs50d, vs200d, rsi14, z90, trend, spark (90 pts), tv, region (`stats_row` :295) |
| VIX3M, VVIX | not in TV_MAP (the scanner does not serve them) | `data/tv_overlay_extra.json` (**file absent**) → IBKR `ibkr_source.index_closes` on :4001 (:241-249) | same parquet | same |
| India indices/sectors (20) | TV tickers verbatim | `tv_ws_history.py --patch-india-macro` (10 bars, websocket), before the engine | same parquet | same |
| Country FX crosses (10) | `data/fx_series.parquet` (engine_fx store) | engine_fx | since 2020-02 | same; **identical to fx.json values** (checked 8 pairs) |
| Ratios (7) | num/den of the above (:89-100, :360-368) | derived | derived | same, rv20 null by design (the only nulls in the feed: 7) |
| Regime | `common.build_regime()` over `data/benchmarks.parquet` (SPY, ^VIX) | common.py:625-646 | since 2016-07 | `regime{label, spy_above200, vix, vix_3m_ratio, hyg_lqd_z90, sox_ndx_chg1m, note}` |

**Cadence.** Once a day, from `run_close_refresh.sh` (06:15 SGT, Tue–Sat): patch-india-macro :153 → macro_history :156 → engine_fx →
engine_macro :163. The 22:30 run_all path was retired on 09-05, and the 12:00 India-morning job has not logged since 09-04.
**Depth.** macro_series holds 54 symbols from 2024-07-01 only (the 800-row window), 521–795 rows per symbol.

---
## 2. Data-quality and freshness defects (checked on the actual files)

| ID | Sev | Defect | Evidence | Fix direction |
|---|---|---|---|---|
| G1 | **HIGH** | **Rows are stamped with the wall-clock UTC date, not the session date → a missing session every time the run passes 08:00 SGT.** If engine_macro runs after 00:00 UTC, day D's settled close is written as D+1. The next run overwrites D+1 with the real D+1 close, so D is lost. | engine_macro.py:216,229 (`today_utc()`). The 09-22 run, headed "capturing the **2026-09-21** US close" (cron_close.log:30549), logged FX "merged … ..**2026-09-22**" (:31398). The same happened on 09-24. US sessions missing from macro_series since 07-01: **07-16, 07-29, 07-31, 08-06, 09-10, 09-14, 09-21, 09-23** (^GSPC/^VIX/HYG; checked against the TV SPY calendar). | Stamp the close with its **session date** (`last_us_session` of the close time). Backfill the holes from the websocket. fx_series shows the same pattern (FX auditor). |
| G1a | HIGH | Result: **Δ1D spans 2 sessions** on the day after a hole, and `ffill(limit=3)` hides the hole. | Feed 09-24: US10Y Δ1D "+0.25" = 4.955 (09-22) → 5.208 (really +15.5 bp on 09-23, then +9.8 bp). MOVE "+26%" = 78.56 → 104.58 over 2 sessions. CL "+5.18%" likewise. rv20 / RSI / z90 are computed over the gaps. engine_macro.py:353 ffill. | Same as G1, plus a guard: no Δ1D across a hole. |
| G2 | **HIGH** | **The IBKR "no data" sentinel −1.0 was stored as a price.** `if v and v == v` accepts −1. | ibkr_source.py:30-31. Parquet: `^VIX3M −1.0 @2026-07-21`, `^VVIX −1.0 @2026-07-30`. Shipped damage: **VVIX Δ1M = +90.40 pts** (= 89.4 − (−1.0)). **VIX/VIX3M 52w low = −17.64 → 52w Pos 99.0** (41.4 without the sentinel). VIX3M 52w low = −1 → 52w Pos 63.3. The VVIX spark ships three −1.0 points. | Reject v ≤ 0. Purge the two rows. Reseed from the websocket. |
| G3 | **HIGH** | **VIX3M and VVIX stale since 2026-09-01 (17 sessions), shown as current with Δ1D 0.00.** Their only live source is IBKR at 06:15 SGT, and the Gateway is not listening then. | cron_close.log: "IBKR source unavailable: [Errno 61] Connect call failed ('127.0.0.1', 4001)" in 13 of the last 14 runs (e.g. :36786). The last successful IBKR patch is at :420. `data/tv_overlay_extra.json` does not exist. The **regime strip shows VIX/VIX3M 0.8871, which is the 09-01 value**; the true 09-24 value is 15.67/18.43 = **0.850**. | The scanner does not serve them, but the **TV websocket does**: VIX3M from 2007-12, VVIX from 2006-03, 09-24 closes 18.43 / 90.57. Add them to the websocket patch and drop the IBKR dependency. |
| G4 | MED | **DJI stale since 09-22**: the scanner dropped `TVC:DJI`. | Log "tv live 31/32 (missing ['^DJI'])" from 09-23 (:33196). Probe: TVC:DJI NOT SERVED; **DJ:DJI = 51,349.98**. The feed shows 52,054.19 with Δ1D 0.00, i.e. 1.35% too high. | engine_macro.py:148 `"^DJI": "DJ:DJI"`. |
| G5 | MED | **Rows are one-shot live snapshots and are never re-settled.** | Stored vs TV settled close: VIX off by up to **7.1%** (07-30: 18.30 vs 17.09), with 10 days >2% in Jul–Sep. SOX −3.3% (09-04). **MOVE stamped one session late** on ~16 days (stored[t] = TV[t−1], e.g. 07-14 77.775 = TV 07-13), because MOVE's EOD print lands after the scanner read. | Re-settle the trailing ~10 bars from the websocket every run (the India patch already does this). |
| G6 | MED | **HYG/LQD is labelled "credit risk appetite" but is driven by duration**, and its history is spliced across two price bases. | Basis: rows before 2026-07-01 are Yahoo dividend-adjusted (a constant −0.461% for HYG, −0.350% for LQD vs TV); rows after are TV unadjusted, so later ex-dividend drops read as price moves. Meaning: on the 09-23/24 rate shock, HYG/LQD z90 = **+1.77** and 52w Pos **100** ("appetite strong"), while HY OAS (`FRED:BAMLH0A0HYM2` via TV) was **2.73%, +0.03 over 1M**. LQD (about 8 years of rate sensitivity) simply fell more than HYG (about 3 years). The strip reads a rates move as a credit signal. | Headline credit with HY and IG OAS (TV-served since 1999). Keep HYG/LQD only as a secondary row. Reseed the ETF history on one basis. |
| G7 | MED | **Duplicate NIFTY row with conflicting numbers**, and Asian stamps are gated on the US calendar. | `^NSEI` (country block, :108) and `NSE:NIFTY` (India Index) are the same index: **Δ1D −1.14% vs −1.64%**, rv20 8.7 vs 9.6. ^NSEI (scanner) is missing 09-23; the websocket series has it. Asian stamps require `is_us_session` (:220-229), so an Asian close on a US holiday is lost (^KS11 has 37 missing sessions), and the board drops non-US-session rows (:337-343). | Drop the ^NSEI row. Stamp each region on its own calendar. |
| G8 | MED | **No staleness is visible anywhere, and QA is silent.** | Feed `as_of 2026-09-24` while 3 rows are 2–17 sessions old. There is no per-row date. qa_report.json (09-24) has **0 macro findings**: qa_checks.py:172 only checks the envelope and uniqueness. Home repeats the stale and sentinel values (build_home.py:753-805). | Add a per-row `asof` + `age_sessions` and a QA check (row age > 2 sessions, value ≤ 0, \|Δ\| > 8σ). |
| G9 | MED | **History capped at 800 rows**, so the store can never deepen, and any deep seed would be clipped on the next run. | engine_macro.py:260 `tail(800)`; every symbol starts 2024-07-01. | Keep a separate deep gauge store for base rates; the engine keeps its window. |
| G10 | LOW-MED | **The method footnote is wrong.** It says put/call, S&P breadth (S5FI/S5TH) and non-US 10Y yields are "omitted for lack of a free daily source". | engine_macro.py:428 and docstring :7-8. The websocket serves USI:PCC (2006), INDEX:S5TH (1990), S5FI (2006). macro_history already holds 132 TVC sovereign tenors (daily, since 2016). | Rewrite when the series are added. |
| G11 | LOW | **Unit quirks and dead payload.** DXY is classed "Commodity". Yield rows show vs50d/vs200d as a % of the yield level (US10Y vs200d +18.05%) while their Δ columns are in points. rv20 of a vol index (VIX 96.8, India VIX 106) is vol-of-vol and unlabelled. `rv20` and `chg3m` ship but are never rendered. | :59, :318-321; app.js:4141-4168 | Use bp for rates. Reclass DXY as FX. |
| G12 | LOW | **Futures "close" is a snapshot about 15 min into the next Globex session** (06:15 SGT = 18:15 ET), not the settlement. ES/CL/GC carry 16–17 rows dated on non-SPY sessions. | Parquet check | Settle futures from the websocket (G5). |

**Spot-verified OK** against TV (websocket settled closes, median diff 0.000% over ~550 overlapping days): VIX, US10Y, US02Y, DXY, SOX, NDX, SMH, SPY, SPX,
MOVE (apart from the lag days), and the latest HYG/LQD. Also checked against the TV scanner now: KS11, TWII, GOLD, BTC, US13W, USD/INR. N225/HSI/NSEI/CL/India VIX differ only by
today's live move. **Could not verify externally** (no web access in this lane): HY/IG OAS, NFCI and breakeven levels as served by TV.

---
## 3. Actionability audit: can the owner DO something with each element?

| Element | Question it answers | What it leaves unanswered |
|---|---|---|
| Regime chip + note | "Is SPY above its 200-day average and is VIX in its lower two-thirds?" | Only 2 inputs (common.py:625). It is blind to rates, credit spreads, breadth and vol-of-rates: on 09-24 it read **RISK ON** during a +25 bp / 2-session 10Y shock (z90 3.45, 52w high), MOVE at z90 5.40, LQD and ZN at 52w lows, and only 45% of the S&P above its 200-day while SPX sat 1.4% off its high. The note claims "breakouts and momentum get their best pooled odds" but shows **no n, hit rate or date**. There is no "changed since yesterday" and no days-in-regime count. |
| Strip items (VIX/VIX3M, HYG/LQD z, SOX/NDX) | Current level of each | No threshold hit-rate or equity consequence. VIX/VIX3M is stale (G3). HYG/LQD is mislabelled (G6). |
| Board, 71 rows × 14 columns | "Where is each instrument versus its own recent history?" | **No ranking of what is abnormal.** z90 exists but the board is sorted by class, so the rate shock sits among 71 rows. There is no verdict, and nothing reaches the equities he holds. |
| Z 90d / 52w Pos / RSI / Trend | How stretched each row is | They are descriptive only: no forward base rate, no "stretched → what happens next" (the guide at app.js:5986 admits this). |
| Country FX blocks (10 rows) | USD/x and SGD/x levels | **Pure duplicate of the 💱 FX face** (same values). |
| CL, GOLD, BTC rows | Price changes | Duplicates of 🛢 Commodities and ₿ Crypto, with no link to the equity sleeves. |
| India Index / Sector / ratios (23) | India tape and leadership | The most relevant block for his book, but it has no India verdict (India VIX regime, midcap/smallcap risk appetite, which sectors lead) and no link to the Market × sector face. |
| Alerting | none | alerts.py:157 `macro_threshold_move` covers only country_macro (10Y/CPI). There is no alert for VIX term-structure inversion, a MOVE spike, credit widening or a breadth collapse. |

**Missing gauges that leading dashboards show** (Koyfin / MacroMicro / CNN Fear & Greed / GS risk appetite / StockCharts):
credit spreads (HY/IG OAS), the curve (10y−2y, 10y−3m), breakevens and real yields, breadth (% above the 50/200-day average, advance/decline), put/call, SKEW,
VIX9D (short-end term structure), NFCI (financial conditions), and cross-asset vol (OVX/GVZ/VXN). **All of them are verified servable through TV (§4).**

**Equity translation the face never makes** (what the owner needs): what a rate shock means for his sleeves, e.g.
utilities/REITs/regional banks, India banks, SGD/INR carry. VIX level and term structure translate into the options sleeve (is premium cheap or dear to buy?).
Drawdown odds translate into sizing the 25% momentum sleeve.

---
## 4. Data assets for an insights layer

| Asset | Content | Depth / coverage |
|---|---|---|
| `data/macro_series.parquet` | 54 gauge symbols, daily close | 2024-07-01 →, 521–795 rows; holes (G1), sentinels (G2); **clipped at 800 rows** |
| `data/macro_history.parquet` | 677 symbols: 545 ECONOMICS (monthly/quarterly/annual; US CPI since 1914, US unemployment since 1948, USINTR since 1971, M2, PMI-type series) + 132 TVC sovereign tenors | tenors daily from 2016 (US 1Y–30Y, 2,614 rows); appended nightly |
| `data/benchmarks.parquet` | SPY, QQQ, ^GSPC, ^VIX, 11 SPDR sector ETFs (OHLCV) | 2016-07 → 2026-09-24, 2,570 rows; drives `build_regime` |
| `data/ohlcv.parquet` | full equity panel (34.9M rows) | for per-market and per-sector equity-implication studies (US/India/SG) |
| `data/fx_series.parquet`, `fx_yields.parquet` | 27 ccy per USD; 1Y/2Y yields | 2020-02 →; 2022-10 → |
| `data/crash_odds.parquet` | per-name 12-month crash odds (8,279 rows) | could feed "at-risk names under this regime" |
| **TV websocket, verified 2026-09-25** (`tv_ws_history.py --tickers`) | CBOE:VIX 1998 · VIX3M 2007 · VVIX 2006 · VIX9D 2011 · SKEW 1998 · VXN 2001 · OVX 2007 · GVZ 2008 · TVC:MOVE 2002 · FRED:BAMLH0A0HYM2 (HY OAS) 1999 · FRED:BAMLC0A0CM (IG OAS) 1999 · FRED:T10Y2Y 1998 · FRED:T10YIE 2003 · FRED:NFCI 1971 (weekly) · INDEX:S5TH 1990 · S5FI 2006 · MMTH 2002 · NCTH 2018 · USI:PCC 2006 · USI:ADD 1998 · TVC:US10Y 1996 · US02Y 1998 · US03MY 1998 · DXY 1999 · SPY/NDX/SOX 1998 · SMH 2000 · RSP 2003 · XLU/XLY/XLP 1998 · KRE 2006 · EEM 2003 · INDA 2012 · HYG 2007 · LQD 2002 · DJ:DJI 2016 · SP:SPX 2016 | ~7,000 bars max per pull. **AMEX:IEF/TLT not found** (try NASDAQ:). FRED-via-TV is delivered by TradingView; the owner should confirm it counts as "TV data". |
| Scanner (not websocket) | serves DJ:DJI, VIX, MOVE, US10Y, HYG, DXY; **does NOT serve** VIX3M, VVIX, SKEW, S5TH/S5FI, PCC, VIX9D, TVC:DJI | live leading edge only |

---
## 5. Proof of feasibility: measured base rates from TV history (probe, illustrative)

SPY **price** return (the websocket series has no dividends). Samples are non-overlapping and run 1998/2007→2026. Base = all non-overlapping windows. 95% CI = ±1.96 s.e.
These are not yet haircut for multiple testing or regime overlap. **DESCRIPTIVE, not validated.**

| Condition (today's value) | n | SPY fwd return, hit / mean [CI] | P(21d drawdown ≤ −5%) | Base |
|---|---|---|---|---|
| VIX/VIX3M ≥ 1, backwardation (now **0.85**) | 72 | 21d: 70.8% / +1.29% [+0.03, +2.55] | **29.2% ± 10.5** | 60.1% / +0.66% (n=333); DD 19.5% |
| VIX/VIX3M < 0.85, steep contango | 117 | 21d: 61.5% / +0.80% [+0.22, +1.38] | **10.3% ± 5.5** | same |
| HY OAS +50 bp over 1M (now +0.03) | 42 / 77 | 63d: 69.0% / +1.53% [−1.43, +4.49] | **35.1% ± 10.7** | 63d 70.3% / +2.00% |
| S5TH < 50%, i.e. under half the S&P above its 200-day (now **45.1**) | 93 | n/a | **34.4% ± 9.7** | 19.5% |
| MOVE ≥ 120 (now 104.6) | 59 | n/a | 25.4% ± 11.1 | 19.5% |
| US10Y +20 bp in 2 sessions (now **+25.3 bp**) | 46 | 21d: 60.9% / +0.43% [−1.48, +2.35] ≈ base | n/a | 60.1% / +0.66% |

**What this means for the design.** Gauges forecast **risk** (drawdown odds, and so position size and option premium), and almost never **direction**.
Most directional CIs overlap the base rate; the one exception, backwardation, is a contrarian +. The insights layer should therefore lead with
"drawdown odds vs normal → sizing", not with market calls. Worked example: a swing book that risks 1% per trade at the 19.5% base drawdown odds
might cut to about 0.6% per trade when breadth is under 50% (34% odds). Today's mix: term structure calm (lowest-risk bucket), but breadth is narrow and a rates/vol shock is live. That conflict is exactly the verdict the face should print.

---
## 6. Hand-off to Phase 2 (priorities, not built)
1. **Fix the data first** (G1–G5, G8): stamp by session date; re-settle the trailing 10 bars plus VIX3M/VVIX/DJ:DJI through the websocket patch; reject values ≤ 0; purge and backfill the holes; add a per-row age and QA rules.
2. **A deep gauge store** (a new parquet, seeded detached from the websocket back to 1998, outside the 800-row window) for base rates.
3. **Content:** swap in credit OAS, the curve, breakevens, breadth, PCC, SKEW, VIX9D and NFCI. Demote HYG/LQD. Drop the ^NSEI duplicate.
4. **Top of face:** a risk verdict built from several inputs with measured drawdown odds (n, CI) → 3–5 ranked "abnormal today" findings (\|z\| ranking, 2-session guard) →
   "for your book" lines (US/India/SG equities, sectors hurt or helped, the SGD/INR angle, option premium cheap or dear) → evidence drawer.
5. **Scope:** move the 10 FX-cross rows to 💱 FX, and CL/GOLD/BTC to their faces (keep links). Consider promoting the India block to its own India-gauges section with an India verdict.
6. **Alerts:** VIX/VIX3M crossing 1, HY OAS +50 bp/1M, S5TH crossing 50, MOVE z > 3, 10Y ±20 bp over 2 sessions.
