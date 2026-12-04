# DESIGN: 📊 Gauges face → "Risk gauges" (Phase 1 design, 2026-09-25)

Inputs: `AUDIT_gauges.md` (defects G1–G12), `BENCH_gauges.md` (features F1–F16). Probes and raw data are in
`scratchpad/macro_insights_probe/gauges/`:
- `gauge_hist_all.parquet`: 92 TradingView symbols with long daily history, which the build phase can reuse as its seed
- `own_panel_breadth.parquet`, `measure.py`, `measure2.py`, `measure_out.json`, `measure2_out.txt`
- `verify/`: published CBOE and FRED files used for the cross-checks

## 0. The design in one paragraph
Gauges forecast **risk, not direction**. Measured on our own history, six simple flags sort the next month into a
calm, normal or stressed bucket:
- **the odds of a ≥5% dip within 21 sessions are 11.7% in the calm bucket, against 18.0% on all days and 36.9% in the stressed bucket**, and this held in both halves of 2008–2026;
- the same US flags carry over to the Nifty (16.2% / 20.9% / 36.6%);
- none of the six has a 3-month *direction* edge: every forward-return test failed.

So the face leads with a **risk-and-sizing verdict**, then gives 3–5 ranked findings, each with its evidence block. The 71-row
board stays below it, with fixes: correct data, a long-history percentile, a per-row age, and duplicates moved out.
It stays a Macro face. The verdict itself is exported to Home and the Picks toolbar, because sizing decisions are made there.

---
## 1. Step 1: data feasibility (TradingView websocket `pull_daily`, anonymous; no Yahoo, no IBKR, nothing billed)

| Series (TV symbol) | OK | Bars | First | Latest | Verified against |
|---|---|---|---|---|---|
| CBOE:VIX / VIX3M / VVIX / VIX9D / SKEW | ✓ | 9000/4694/5098/3953/9000 | 1991/2007/2006/2011/1990 | 09-24: 15.67 / 18.43 / 90.57 / 14.11 / 146.04 | **CBOE's own history CSVs (cdn.cboe.com)**: median diff 0.000% over 4.0k–9.0k overlapping days; 0 days >0.5% in the last 2 years. The CBOE file ends 09-22 (VIX3M 17.61 = TV) |
| TVC:MOVE | ✓ | 5865 | 2002 | 104.58 | Second TV path only (our scanner store matches except the known one-day lag, per the audit). ICE publishes no free print, so this row is **usable with that caveat** |
| FRED:BAMLH0A0HYM2 (HY OAS) | ✓ | 7764 | 1996 | 2.73 @09-23 | FRED page (bench) |
| FRED:BAMLC0A0CM (IG) / BAMLEMCBPIOAS (EM) | ✓ | 7763/7000 | 1996/1999 | 0.77 / 1.31 @09-23 | **FRED fredgraph CSV: exact** (09-21..23) |
| FRED:T10Y2Y / T10Y3M / T10YIE | ✓ | 7000 each | 1998/1998/2003 | 0.31 / 0.94 / 2.33 @09-24 | **FRED CSV: exact**, last 3 days |
| FRED:NFCI / ANFCI / STLFSI4 (weekly) | ✓ | 2907/2907/1708 | 1971/1971/1993 | −0.555 / −0.573 / −0.9075 @09-18 | NFCI: FRED (bench). **STLFSI4: FRED CSV exact** |
| INDEX:S5TH / S5FI / MMTH / MMFI | ✓ | 5089/4987/6218/6218 | 1990/2006/2002/2002 | 45.12 / 25.44 / 45.4 / 29.2 | **Own equity panel (3,308 US names)**: % above 200d vs MMTH, corr **0.997** over 2 years, level 47.6 vs 45.4; % above 50d vs MMFI, corr 0.997 |
| INDEX:HIGN / LOWN, USI:ADD / PCCE / PCC | ✓ | 6.3k/6.3k/8.3k/4.9k/5.0k | 2001/2001/1993/2007/2006 | 20 / 142 / −877 / 0.73 | Not independently verified: **descriptive rows only** until checked |
| AAII:BULLISH / BEARISH / NEUTRAL | ✓ | 2042 wk | 1987 | 32.7/48.1/19.2 | aaii.com (bench) |
| TVC:SPX, AMEX:SPY, NASDAQ:NDX/SOX, sector ETFs (XLU/XLF/XLK/XLE/XLRE/KRE/IWM/RSP) | ✓ | 2.7k–9k | 1990–2015 | — | SPX/SPY/NDX/SOX match stored series (audit) |
| **Targets:** NSE:NIFTY / BANKNIFTY / CNXSMALLCAP, TVC:STI / HSI / NI225 / KOSPI, AMEX:EWS | ✓ | 5.6k–7k | 1998–2004 | Nifty 23,115 @09-25 | NIFTY matches the scanner row NSE:NIFTY |
| FX_IDC:USDINR / USDSGD | ✓ | 7000 | 1999 | 95.93 / 1.2792 → SGD/INR 74.99 | matches fx_series (FX lane) |
| NSE:INDIAVIX, TVC:IN10Y / SG10Y / JP10Y / CN10Y / KR10Y / DE10Y | ✓ | 4.0k–7k | 1997–2010 | India VIX 12.38; IN10Y 7.14; SG10Y 2.51 | IN/SG 10Y match macro_history tenors |
| COT:13874A_F_NCP_L/S, COT3:…_AMP_L | ✓ | 1.5k/1.0k wk | 1997/2006 | — | Tuesday-dated; lag 3 days in any test |
| MISS | ✗ | — | — | TVC:SKEW, USI:NYHGH, NAAIM, ECONOMICS:USNFCI, TVC:DJI (use DJ:DJI) | — |

Caveats:
- FRED-via-TV (the ICE spread series) could lose its long history: FRED itself now shows only 3 years of the ICE series. Cache the history once, in the deep store.
- Own-panel Asia breadth counts only today's index members (survivor-only), which biases its history upward. Show its percentile **from 2016**, labelled "current members".

## 2. Step 2: measured evidence (rules pre-stated in `measure.py` before any run; 2008-01 → 2026-08)

Definitions:
- **DD21**: 1 if the index closes ≥5% below today's close at any point in the next 21 sessions (about a month). This measures the odds of a dip.
- **RV21**: the realised volatility over the next 21 sessions, annualised.
- **R63**: the price return over the next 63 sessions (about 3 months).
- **Base**: the average over all days.
- **CI**: the 90% range from a moving-block bootstrap (63-day blocks), on the condition-minus-base difference.
- **Halves**: the same difference measured separately on 2008–16 and on 2017–26.
- **VALIDATED** means the CI excludes 0 and both halves share its sign. Anything else is DESCRIPTIVE ONLY.

**Risk count (the verdict engine):** one point for each of these six flags.
- S5TH < 50: under half the S&P above its 200-day average.
- VIX/VIX3M ≥ 0.95: the vol curve is flattening toward inversion.
- HY OAS up ≥ 0.30 pt over 21 sessions: credit widening.
- MOVE ≥ its trailing-3-year 80th percentile: bond-market fear.
- SPX below its 200-day average.
- VIX ≥ its trailing-3-year 80th percentile.

The thresholds are conventional round numbers, not fitted. The buckets were fixed in advance: 0–1 / 2 / 3+.

| # | Rule (pre-stated) | Target | Outcome | Days / episodes | Cond vs base | 90% CI of diff | Halves | Verdict | Now |
|---|---|---|---|---|---|---|---|---|---|
| E1 | Risk count 0–1 | SPX | DD21 | 3221 / 14 | **11.7% vs 18.0%** | [−9.6, −3.5] | −8.2 / −4.6 | VALIDATED | ✓ (1) |
| E1 | Risk count 2 | SPX | DD21 | 400 / 48 | 18.5% vs 18.0% | [−5.0, +6.5] | +0.4 / +1.0 | DESCRIPTIVE (≈ base) | |
| E1 | Risk count 3+ | SPX | DD21 | 1070 / 28 | **36.9% vs 18.0%** | [+12.0, +26.0] | +20.6 / +16.2 | VALIDATED | |
| E1 | same buckets 0–1 / 3+ | SPX | RV21 | — | **12.5% / 27.8% vs 16.4%** | both exclude 0 | stable | VALIDATED | |
| E1 | same buckets 0–1 / 3+ | any | R63 | — | 2.6% / 2.1% vs 2.7% | span 0 | flip | DESCRIPTIVE | |
| E2 | US risk count → NIFTY, from the next Asian close: 0–1 / 3+ | NIFTY | DD21 | 3180 / 1033 | **16.2% / 36.6% vs 20.9%** | [−7.7, −1.6] / [+8.4, +22.8] | stable | VALIDATED | ✓ |
| E2 | Risk 3+ → STI (same-day approximation) | STI | DD21 | 1070 | 30.1% vs 15.9% | [+6.7, +21.3] | +19.1 / +6.3 | VALIDATED | |
| E3 | VIX/VIX3M ≥ 1 | SPX | DD21 / RV21 | 480 / 45 | 35.4% / 33.0% vs 18.0% / 16.4% | [+6.1, +26.5] | stable | VALIDATED | |
| E3 | VIX/VIX3M < 0.85 | SPX | DD21 | 1226 / 39 | 9.5% vs 18.0% | [−12.2, −4.8] | stable | VALIDATED | (0.850: at the edge) |
| E4 | HY OAS +0.50 pt / 21 sessions | SPX | DD21 | 636 / 33 | 37.3% vs 18.0% | [+10.7, +27.3] | stable | VALIDATED | |
| E4 | same | SPX | R63 | | 1.9% vs 2.7% | [−4.0, +2.4] | flip | DESCRIPTIVE | |
| E5 | S5TH < 50 (any context) | SPX | DD21 | 1214 / 20 | 34.1% vs 18.0% | [+8.9, +22.9] | stable | VALIDATED | ✓ |
| E5b | *post-hoc:* S5TH < 50 **and nothing else flagged** | SPX | DD21 | 76 / 13 | **11.8% vs 18.0%** | [−15.6, +6.6] | −13.9 / −2.9 | DESCRIPTIVE | ✓ |
| E5b | *post-hoc:* same | SPX | RV21 | 76 / 13 | 12.0% vs 16.4% | [−6.5, −1.7] | stable | VALIDATED | ✓ |
| E5c | *post-hoc:* S5TH < 50 **and ≥1 other flag** | SPX | DD21 | 1138 / 18 | 35.6% vs 18.0% | [+9.9, +24.7] | stable | VALIDATED | |
| E5d | *post-hoc:* breadth-only → NIFTY | NIFTY | DD21 | 75 / 13 | 6.7% vs 20.9% | [−21.5, −2.3] | stable | VALIDATED (n small) | ✓ |
| E6 | MOVE ≥ its 3-year 80th pct (*post-hoc* as a single flag) | SPX | DD21 | 996 / 22 | 33.0% vs 18.0% | [+5.5, +23.0] | stable | VALIDATED | ✗ (104.6 vs 109.3) |
| E7 | US10Y +20 bp in 2 sessions | USD/INR | 21d change | 50 / 25 | +1.31% vs +0.42% | [+0.32, +1.49] | +1.2 / +0.2 | VALIDATED (weak 2nd half) | ✓ (+25 bp) |
| E7b | *post-hoc:* same | **SGD/INR** | 21d change | 50 / 25 | **+1.32% vs +0.47%** | [+0.42, +1.33] | +0.8 / +0.9 | VALIDATED | ✓ |
| E7c | same (sector excess vs SPY / Nifty) | XLU, KRE, XLRE, XLF, XLK, IWM, BANKNIFTY | excess21 | 50 / 25 | XLF −1.1, BankNifty −2.0, XLU +0.8 | all span 0 | mixed | DESCRIPTIVE | ✓ |
| E8 | India VIX ≥ its 3-year 80th pct | NIFTY | DD21 / RV21 | 653 / 21 | 17.8% vs 20.9% / 21.1% vs 16.9% | DD spans 0 / RV [+0.7, +8.1] | RV unstable | DESCRIPTIVE / RV only | |
| E9 | DXY +3% in 63 sessions | Nifty-in-USD minus SPX | 63d | 1015 / 27 | +0.5% vs −1.0% | [−0.2, +3.2] | same sign | DESCRIPTIVE (sign opposite the textbook) | |
| E10 | *post-hoc*, options sleeve: VIX minus next-21d realised vol, by VIX/VIX3M bucket | SPX | vol pts | 4678 | median +3.9 / +4.6 / +5.6 / +5.9 (<0.85 … ≥1); **P(realised > VIX) = 17 / 15 / 20 / 25%** | — | both halves positive in every bucket | DESCRIPTIVE (overlapping) | 0.85–0.95 bucket |
| E11 | Near 52-week high (≤3%) and S5TH < 50 vs near high and S5TH ≥ 50 | SPX | DD21 | 52 / 7 | 23.1% vs 11.2% | [−6.7, +40.0] | same sign | DESCRIPTIVE (n = 7) | ✓ |

Reading:
- The flags earn their place as **risk and vol forecasters** (E1–E6). They move dip odds by 2× in both directions, and realised vol by 2.2× (12.5% → 27.8%). Not one of them has a 3-month direction edge. This agrees with BENCH §5.
- **Breadth alone is not the alarm; breadth plus any second flag is.** The audit's "S5TH < 50 → 34%" figure comes from co-occurrence with the other flags (E5b vs E5c). That is exactly today's state, and the verdict wording must say so.
- The one validated **equity-plus-currency** transmission (E7b): a US 10-year rate spike is followed by INR weakening about 0.85 pt more than usual against SGD over the next month.

Caveats:
- All figures are price-only and use overlapping daily samples; the bootstrap CI handles the overlap.
- 2008–2026 contains the GFC, 2020 and 2022, so 3+ days cluster in about 28 episodes.
- The post-hoc rows (E5b–E5d, E6, E7b, E10) are screening grade. They must be re-run out-of-sample in the build, as pre-registered rules.
- Days by count: 0 = 52%, 1 = 17%, 2 = 8.5%, 3+ = 22%.

---
## 3. Step 3: design

### (a) Verdict line: what it prints and how it is computed
`engine_gauges_insights.py` computes the six flags from the deep store and gets the risk count. It looks up the bucket's
**frozen base-rate table**, rebuilt weekly and stored in `gauges_insights.json → basetable`. It then prints:

> **CALM, BUT NARROW (1 of 6 risk flags: breadth).** In the past, 21-session dip odds (≥5%) were **11.7%** in this bucket vs **18.0%** normal
> (US; Nifty 16.2% vs 20.9%). Expected SPX volatility ≈ **12–13%** vs 16% normal. Nearest trigger: **MOVE 104.6 vs 109.3** (4% away).
> A 2nd flag moves the book to NORMAL odds (18.5%); a 3rd moves it to STRESSED (36.9%). *Risk forecast, not direction: no flag predicts 3-month returns.*

Template:
`{LABEL} ({k} of 6 risk flags: {flag names}). 21-session dip odds {p_b}% vs {p_all}% normal (n={days}, {ep} episodes, CI …); Nifty {p_n}% vs {p_nall}%. Expected SPX vol ≈ {rv_b}% vs {rv_all}%. Nearest trigger: {flag} {value} vs {threshold} ({dist}% away).`

The label table is fixed:

| Flags | Label |
|---|---|
| 0 | CALM |
| 1 | CALM, BUT {flag} |
| 2 | NORMAL RISK |
| 3–4 | STRESSED |
| 5–6 | STRESSED (broad) |

Rules for the line:
- Show "days in bucket" and the change since yesterday (↑/↓ with the flag that changed).
- The old 2-input regime chip stays, relabelled **"Swing-engine regime"** (it drives engine_swing). The risk verdict sits beside it; neither replaces the other.
- **Sizing translation**, shown under the verdict because it is the action. The measured 21-session vol ratio is RV_bucket / RV_all: 0.76 in the calm bucket, 1.03 in the normal bucket and 1.70 in the stressed bucket.
- Worked example: a swing sleeve that risks 1% of equity per trade at normal vol would scale to about 1% ÷ 1.70 ≈ **0.6% per trade** in a STRESSED bucket. In a calm bucket it stays at 1% and is **not levered up**.
- Printed as *"measured vol ratio → the same ATR stop means ×0.59 size"*. It is information only, not an order.

### (b) Key findings (at most 5, ranked by |lift| × validated, then by being "live today")
Each finding card has 3 lines:

1. **Plain English**: what is happening and how rare it is.
2. **For your book**: the equity, sector, market, currency or sizing implication.
3. **Evidence chip**: it expands to show n days, episodes, cond vs base, 90% CI, the halves, the verdict, the as-of date and the rule text.

Today's instances (as of 09-24/25):

| Rank | Rule (fires when) | Wording template → today | Equity implication | Evidence status |
|---|---|---|---|---|
| F1 | S5TH < 50 AND SPX ≤ 3% below its 52-week high (divergence) | "The index is {1.2}% below its high, yet only {45}% of S&P stocks are above their 200-day ({20}th percentile since 2007; {25}% above the 50-day, {10}th). A few leaders are carrying it." | **Momentum sleeve:** new breakouts sit in a narrow tape, so require a relative-strength leader in a group that has its own breadth. Breadth alone does **not** raise dip odds (E5b); **breadth plus one more flag does** (E5c: 35.6%). | E11 DESCRIPTIVE (n = 7) + E5b/E5c. Show both |
| F2 | US10Y moves ≥ 20 bp in 2 sessions, or MOVE z90 > 3 | "10-year yield +{25} bp in 2 sessions; bond-market fear (MOVE {104.6}) at the {75}th percentile, {4}% under the stress trigger." | **SGD-based India holdings:** after such spikes, INR weakened against SGD by **+1.32% vs +0.47%** over the next month (E7b, validated). That is roughly a 0.85-pt extra currency drag on top of the Nifty move, so **don't add India on currency grounds this month**. Sector effects (US financials −1.1, Bank Nifty −2.0 vs Nifty) are **descriptive only**. | E7/E7b VALIDATED; E7c DESCRIPTIVE |
| F3 | HY OAS at or below its 10th pct while MOVE is at or above its 70th pct (calm credit, rates stress) | "Credit is at its calmest in years (HY spread {2.73}, {4}th pct; IG {0.77}, {2}nd pct), while bond volatility is high." | **Value sleeve:** stress is sitting in rates, not credit. The first real risk signal is **HY OAS +0.30 pt over 21 sessions** (a flag); at +0.50, dip odds historically doubled (E4: 37.3%). Leveraged value names are the ones to review first if it fires. | E4 VALIDATED (for the change, not the level) |
| F4 | Options premium read (always shown in a compact form) | "VIX {15.7} ({37}th pct); curve in contango (VIX/VIX3M {0.85}). In this bucket VIX has overstated the next month's realised vol by a median of {4.6} pts, and bought premium beat it only {15}% of the time." | **Options sleeve:** premium is usually dear. Historically, structures that finance long premium (spreads) fit better than naked long calls or puts. Long premium did best only in backwardation (25%). | E10 DESCRIPTIVE |
| F5 | Asia breadth vs US breadth, from the own panel (percentile since 2016) | "Nifty 50: only {32}% of names above their 200-day ({6}th pct); Nifty-500 proxy {47}%; Singapore {28}%; Taiwan 50 {100}% ({99}th)." | **Where to look for momentum entries:** Taiwan leadership is broad, while India large-caps and Singapore are narrow. Per-market breadth → per-market drawdown odds are **not yet measured**, so this is descriptive, the same as E11. | DESCRIPTIVE (build must measure it; P1) |

Rules for the findings list:
- Findings come from a **rule library**: one JSON entry per rule, holding rule text, inputs, a wording template, an implication template and a basetable key. The list is never free text.
- A rule with no validated evidence can still show, marked **DESCRIPTIVE**, but it ranks below validated ones.
- Never show more than 5 cards.
- A card whose inputs are older than 2 sessions is hidden and listed under "stale inputs".

### (c) Ranked recommendations: the "For your book" shortlist (max 5, derived from the live findings)
1. **Sizing:** risk bucket CALM → keep normal per-trade risk (vol ratio 0.76); do not lever up. Watch **MOVE 109.3** and **VIX/VIX3M 0.95**: either one flipping moves the bucket to NORMAL.
2. **Momentum entries:** narrow tape (F1), so favour leaders inside groups with their own breadth; per-market breadth favours Taiwan, not India or Singapore (F5, descriptive).
3. **India via SGD:** a US rate spike is live, so expect an INR drag vs SGD of about +0.85 pt over the month (F2, validated). Timing adds is a currency call, not an equity one.
4. **Options:** premium is usually dear (F4), so prefer financed structures. Revisit if VIX/VIX3M ≥ 1.
5. **Value sleeve:** no action. Credit is calm; the trigger is HY OAS +0.30 in 21 sessions.

Each line links to its finding card. Recommendations are phrased as "historically …" or "watch …", never as buy or sell orders.

### (d) Board changes (keep what works)
| Action | What | Why |
|---|---|---|
| ADD column | **Pctl**: percentile vs full history (since 2007, or since first bar if later), with a tooltip for the start year | P1 in the bench; z90 only looks back 90 days |
| ADD column | **Age**: sessions since the row's last new bar (as-of date in the tooltip); amber at 2, red at 3+ | G3/G8 |
| ADD rows (US Risk block) | VIX9D/VIX; SKEW; HY, IG and EM OAS; T10Y2Y and T10Y3M; T10YIE; NFCI, ANFCI and STLFSI4 (weekly; Age allows 7 days); S5TH, S5FI and MMTH; HIGN−LOWN; USI:ADD (10-day sum); PCCE (10-day avg); AAII bull−bear | Leader parity; all TV-served |
| ADD rows (Asia) | IN10Y, SG10Y, JP10Y, KR10Y, CN10Y in the country blocks; India VIX percentile; own-panel % above 200-day for Nifty 50, Nifty-500 proxy, Hang Seng, KOSPI 200, Nikkei 225, Taiwan 50, SG | F14/F4; no leader has Asian breadth |
| RELABEL | HYG/LQD → "HYG/LQD (duration-heavy, not credit)" in the strip tooltip and row name; the credit headline moves to HY OAS | G6 |
| DEMOTE | RSI 14 and the Trend column into a "Technicals" column group, collapsed by default; z90 stays | they don't answer any gauge question |
| UNITS | Rates rows: Δ in bp; vs50d/vs200d shown as bp difference, not %. DXY moves to class FX | G11 |
| REMOVE | ^NSEI duplicate (keep NSE:NIFTY) | G7 |
| MOVE OUT | 10 country FX-cross rows → 💱 FX face (identical values). CL, GOLD and BTC rows → one "see 🛢 / ₿" link row | Duplicates |
| CONTROLS | Keep the Region and Class filters. Add a class chip **"Risk inputs"** that filters to the 6 verdict inputs | Traceability |
| GUIDE | Rewrite app.js:5986. The claim "no forward base rates are attached" becomes false once the evidence cards exist | Honesty |

### (e) Freshness display
- The verdict carries a stamp: *"as of US close 09-24 · Asia 09-25 · 6/6 inputs fresh"*. If any verdict input has Age > 2, the verdict is shown **greyed**, with "VERDICT STALE: {input} last {date}", and it is not exported to Home or Picks.
- Each row has an Age cell. Weekly series (NFCI, AAII, COT) have their own threshold of 8 calendar days.
- `basetable` carries `built_on`, a sample window and a rule hash. The evidence drawer shows them.
- Dates are **session dates** (fixes G1), never wall-clock UTC.

### (f) Placement: stay a Macro face, rename it, and export the verdict
**Stay** at `#macro/gauges`, relabelled **"📊 Risk gauges"**. The reasons:
1. The 2026-09-03 nav consolidation deliberately cut tabs, and a 7th top-level tab would undo that.
2. The reader acts on this at **sizing time** (Picks, Home), so exporting the verdict line (a Home card; a risk-bucket chip in the Picks toolbar) matters more than a separate page.
3. The FX-cross and commodity rows that made it a catch-all move to their own faces, so what remains is a coherent risk board.

**Split** only the India block, as a collapsible "India gauges" section with its own sub-line (India VIX pct, Nifty breadth, SGD/INR). Do not make it a new tab.
Revisit a stand-alone "Risk" tab only if the rule library grows past about 12 cards.

### (g) Build items
**PIPELINE**

| ID | Pri | Eff | Item |
|---|---|---|---|
| PL1 | P0 | S | engine_macro.py:216,229: stamp with the **session date** of the close (market_calendar last session), per region calendar; guard so Δ1D is never computed across a hole |
| PL2 | P0 | S | ibkr_source.py:30-31: reject v ≤ 0. Purge `^VIX3M` 07-21 and `^VVIX` 07-30 (−1.0) from macro_series (with a .bak) |
| PL3 | P0 | S | engine_macro.py:148: `"^DJI": "DJ:DJI"` |
| PL4 | P0 | M | Generalise `tv_ws_history.patch_india_macro` (:195) into `patch_macro_ws`. Re-settle the trailing 10 bars for all 54 macro symbols. Source VIX3M/VVIX from CBOE: and drop the IBKR path. Backfill the 8 missing US sessions. Runs before engine_macro in run_close_refresh.sh:153 |
| PL5 | P0 | M | **Deep store** `data/gauge_history.parquet`. Seed ~95 symbols (the §1 list plus targets) back to 1990 **detached**: `nohup python3 pipeline/seed_gauge_history.py --batch 20 --checkpoint data/.gauge_seed.ckpt &`, one socket, gap 0.5s, stop after 3 consecutive failures. Nightly append of 10 bars. Never clipped (G9). The scratch `gauge_hist_all.parquet` can serve as the seed after a re-pull check |
| PL6 | P0 | M | `pipeline/engine_gauges_insights.py` → `web/data/gauges_insights.json`, containing {verdict, flags[6]{name, value, threshold, dist_pct, on, age}, bucket, findings[≤5], recs[≤5], rows_pctl{sym: pctl, age}, basetable, freshness}. Runs after engine_macro, in under 5 s |
| PL7 | P1 | M | `basetable` builder, run weekly (Sunday, launchd or the close job's Sunday rung). Re-runs measure.py logic with **frozen pre-registered rules**. Writes n / episodes / cond / base / CI / halves / verdict per rule. A rule that loses VALIDATED is auto-demoted |
| PL8 | P1 | M | Own-panel breadth per market (reuse `breadth_check.py` logic) nightly → gauge_history, as `BREADTH:<market>_200/_50`. Label it survivor-only. Then measure per-market breadth → own-index DD21 (turns F5 from descriptive into evidence) |
| PL9 | P1 | S | Board content in engine_macro: add the §3(d) rows (from the deep store), drop ^NSEI, move the FX crosses and CL/GOLD/BTC out, DXY → FX, rates in bp, fix the footnote at :428 |
| PL10 | P2 | M | COT positioning percentiles (ES, NQ, ZN, DX, JPY, GC, CL). Tuesday-dated, with a 3-day lag. Evidence required before any card is shown |
| PL11 | P2 | S | build_home.py:751-805: read the verdict from gauges_insights.json and stop reusing the stale regime values |

**UI** (new module; app.js is touched only at the hook points)

| ID | Pri | Eff | Item |
|---|---|---|---|
| UI1 | P0 | M | New `web/gauges_insights.js` defines `window.gaugesInsightsHtml(env)`. It renders the verdict, sizing line, flag ladder (6 pills with distance-to-trigger), findings cards (evidence drawer) and recs. It fetches `data/gauges_insights.json` itself and paints on its own, using the home.js pattern |
| UI2 | P0 | S | app.js:4138 `customTop: macroTopHtml` → `customTop: env => (window.gaugesInsightsHtml ? window.gaugesInsightsHtml(env) : '') + macroTopHtml(env)`. index.html: add `<script src="gauges_insights.js?v=1">` before app.js:279, and bump `app.js?v=` |
| UI3 | P0 | S | app.js:6237-6244 strip: relabel the regime chip "Swing-engine regime"; HYG/LQD tooltip → "duration-heavy"; VIX/VIX3M reads the fresh value |
| UI4 | P1 | S | app.js:4141-4168 columns: add Pctl and Age (joined from `rows_pctl`); group RSI and Trend under "Technicals" |
| UI5 | P1 | S | Text: MACRO_FACES label and desc at app.js:7992, tab desc at :4131, guide at :5986 |
| UI6 | P2 | S | Picks toolbar risk-bucket chip plus a Home card, both reading gauges_insights.json (home.js; no app.js change) |

Palette: keep the original subtle red/green. Bucket colours reuse the existing chip-green, chip-amber and chip-red classes.

**QA** (qa_checks.py; today only :172 envelope)

| ID | Pri | Eff | Check |
|---|---|---|---|
| QA1 | P0 | S | C17a macro row Age > 2 sessions (weekly series: > 8 days) → AMBER; any **verdict input** stale → RED |
| QA2 | P0 | S | C17b value ≤ 0 on a price or vol series; \|Δ1D\| > 8σ of its 1-year history; Δ1D spanning a missing session → RED |
| QA3 | P0 | S | C17c duplicate instrument (same TV symbol or same index under two keys) → AMBER |
| QA4 | P1 | S | C17d re-settle drift: stored vs websocket-settled close on the trailing 10 bars differs by more than 0.5% → AMBER (catches G5 and the MOVE lag) |
| QA5 | P1 | S | C17e gauges_insights.json: basetable older than 10 days, or a rule hash mismatch → AMBER. A verdict bucket that disagrees with the flags recomputed from macro.json → RED |

## 4. Honesty rules for this face
- Every number that sounds like a forecast carries n, CI and the VALIDATED or DESCRIPTIVE label. Direction claims are never made: all R63 tests failed.
- There are no borrowed thresholds without our own measurement (anti-pattern 2). A card is "descriptive" until the weekly basetable validates it.
- The post-hoc rules (E5b–E5d, E6, E7b, E10) enter the rule library as **pre-registered from 2026-09-25**. Their shown verdict comes from the weekly re-run, and the drawer flags "post-hoc discovery".

## 5. Open questions for the owner / main session
1. Is FRED-via-TradingView acceptable as "TV data"? It covers the ICE OAS series, NFCI and T10Y2Y. The recommendation is yes, because TradingView delivers it and it is not billed.
2. Should the sizing line print a number (×0.59), or only the vol ratio? The default is to print the ratio plus the worked example, not a per-trade % for his account.
3. Should the risk-bucket chip be shown on Picks from day one, or after 4 weeks of shadow display?
