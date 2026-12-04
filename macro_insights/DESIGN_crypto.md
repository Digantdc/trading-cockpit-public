# DESIGN: Macro › ₿ Crypto face, from a price board to "Crypto → your equities" (Phase 1 design)

Date: 2026-09-25 (SGT). Inputs: `AUDIT_crypto.md` and `BENCH_crypto.md`.
Probe and measurement scripts, plus their raw output, are in `scratchpad/macro_insights_probe/crypto/`:
- `probe3.py` → `ws3.parquet`
- `xcheck.py` → `crypto_all_wide.parquet`, which merges all 94 probed series (wide format)
- `measure.py` + `measure_fix.py` → `measure_out.txt`, `measure_fix_out.txt`, `m1_weekend.csv`, `m2_beta.csv`
- `today.py` → `today_crypto.json`

Data came from TradingView only: the anonymous chart socket through `pipeline/tv_ws_history.pull_daily` (one socket, concurrency 1)
and the scanner through `pipeline/tv_source.scan`. No Yahoo, no IBKR market-data requests, nothing billed per use.
No project file was edited except this one.

**The design in one line.** He holds no crypto, so the face should answer one question: *which of my stocks does crypto move,
by how much, and is there a gap coming on Monday?* The top of the face gets:
- a state verdict
- a measured exposure ranking
- a weekend-gap monitor

The descriptive gauges come next, each shown as a percentile of its own history. The 150-coin board moves to the bottom, collapsed.
Every crypto→index timing rule we tested failed, and the face says so in plain words.

---

## 1. Data feasibility probe (STEP 1)

"Second-source" means a different TradingView symbol, or an identity that must hold. "Published" means a figure found on the web.

| Series | TV symbol | ok | bars | first | Latest value vs check | Usable? |
|---|---|---|---|---|---|---|
| BTC daily (UTC close) | `INDEX:BTCUSD`, `BITSTAMP:BTCUSD`, `COINBASE:BTCUSD` | yes | 5000 / 5000 / 4283 | 2013-01 / 2013-01 / 2014-12 | 84,102.6 / 84,123.4 / 84,087.7. Max venue spread over the last 250 days is 0.11%. Audit: 14 USD listings, 84,035–84,670 | **Yes** (INDEX = primary) |
| ETH daily | `INDEX:ETHUSD`, `COINBASE:ETHUSD` | yes | 4063 / 3778 | 2015-08 / 2016-05 | 2,674.6 vs 2,675.0 | Yes |
| Total cap, ex-BTC, ex-BTC/ETH, ex-stables | `CRYPTOCAP:TOTAL/TOTAL2/TOTAL3/TOTALES/TOTAL2ES/OTHERS` | yes | 3361–4592 | 2014-03 (TOTAL3 2017-07) | TOTAL $2.843T | **Yes**. Top-125 definition, labelled |
| BTC dominance | `CRYPTOCAP:BTC.D` | yes | 4558 | 2014-04 | 59.41. Identity BTC.D = BTC/TOTAL holds to 0.002pt (median 0.000, n=4531). Implied BTC supply (cap ÷ price) matches `GLASSNODE:BTC_SUPPLY` within 0.01%. Web: tv-hub "59.2%, Sept" | **Yes**. Replaces our 58.14 (audit D3) |
| Stablecoin share / supply | `CRYPTOCAP:USDT.D`, `USDT`, `USDC`, `STABLE.C(.D)` | yes | 4220 / 2478 / 495 | 2015-03 / 2018-12 / 2025-05 | USDT $183.73B vs CoinMarketCap live $183.72B. `GLASSNODE:USDT_SUPPLY` within 0.02% | **Yes** (STABLE.C only since 2025-05) |
| Alt breadth proxy | `CRYPTOCAP:TOTAL3ESBTC`, `OTHERS.D` | yes | 4558 | 2014-04 | Our alt-season index 58 vs Blockchaincenter 59 (bench) | Yes |
| Perp premium (funding proxy) | `BINANCE:BTCUSDT.P_PREMIUM` | yes | 2468 | 2019-12 | −0.033. Recomputing it as (perp ÷ index − 1)×100 gives −0.039; corr 0.89, slope 0.84 | **Yes. Units = % (not bp, not per 8h).** A point-in-time close, so use a 7-day mean |
| Open interest | `BINANCE:BTCUSDT.P_OI` (BTC), `OKX:` (USD), `BYBIT:` | yes | 1861 / 2351 / 1695 | 2021-08 / 2020-04 | Binance $ ÷ OKX $ = 3.36, against a 1-year median of 3.22 (consistent) | Yes (Binance = primary) |
| BTC implied vol | `DERIBIT:DVOL` | yes | 2012 | 2021-03 | 36.18 vs `VOLMEX:BVIV` 38.69 (independent provider; r=0.994, median ratio 0.95) | **Yes** |
| CME curve | `CME:BTC1!`, `BTC2!` | yes | 2208 | 2017-12 | 84,670 / 85,100. 1→2 spread 6.1% annualised | Yes |
| CFTC COT, CME bitcoin | `COT:133741_F_NCP_L/_S/_OI`, `COT3:133741_F_LMP_*`, `_AMP_*` | yes | 441 weeks | 2018-04 | 16,744 / 14,276 / OI 20,773 on 09-15 = **exact match** with cftc.gov `deacmesf` | **Yes** (weekly, Tuesday) |
| Spot-ETF flows | `GLASSNODE:BTC_TOTAL_USSPOTETFFLOWSUSD`, `BTC_IBIT_…`, `BTC_FBTC_…` | yes | 976–981 | 2024-01 | 09-21: $1,014M vs The Block $999M. 09-22: $1,000M vs $715M (SoSoValue-sourced) | **Weekly sums only** (daily sizes differ by up to 40%). Lags 2–3 days |
| ETF issuer-side flow proxy | scanner `shares_outstanding`, `nav`, `aum` on `NASDAQ:IBIT`, `CBOE:FBTC`, `AMEX:GBTC` | yes | snapshot | today | IBIT: 1.4073B shares × NAV 47.83 = $67.3B = scanner `aum` $67.25B | **Yes, going forward.** Δshares × NAV is the issuer method. There is no history, so start storing it now |
| Realized cap → MVRV | `COINMETRICS:BTC_MARKETCAPREAL` ÷ `CRYPTOCAP:BTC` | yes | 5000 | 2013 | MVRV 1.57. The benchmark matched IntoTheBlock at r=0.995 | Yes, descriptive only (lags 2 days) |
| ETF prices | `NASDAQ:IBIT`, `CBOE:FBTC`, `AMEX:GBTC` | yes | 678 / 678 / 2863 | 2024-01 | Scanner = socket | Yes. **IBIT is the BTC proxy at US close** (§2 M2 note) |
| Crypto-linked equities | COIN MSTR HOOD MARA RIOT CLSK HUT BTDR WULF IREN CORZ CIFR APLD GLXY CRCL XYZ SOFI NBIS CRWV QQQ IWM NDX | yes | 328–5000 | varies | Scanner = socket | Yes (most are already in `ohlcv.parquet`; IBIT/FBTC are not) |
| Funding-rate history | `BINANCE:BTCUSDT.P_FUNDING` | **no** | – | – | – | Not on TV. Use the premium (above) or `VOLMEX:BFR` (2025-02+) |
| Liquidations, MVRV-Z, NUPL, exchange netflows | – | **no** | – | – | – | Not replicable (benchmark) |
| Discontinued | `INTOTHEBLOCK:BTC_MVRV`, `…OPENINTEREST` | stale | – | – | Ends 2025-08 / 2025-03 | **Never use.** This is why QA needs a staleness check per series |

Sources: [CFTC CME short-format COT](https://www.cftc.gov/dea/futures/deacmesf.htm), [CoinMarketCap USDT](https://coinmarketcap.com/currencies/tether/),
[tv-hub BTC dominance Sept 2026](https://www.tv-hub.org/guide/bitcoin-dominance), [The Block ETF inflow 09-22](https://www.theblock.co/news/markets/2026-09-22-spot-bitcoin-etfs-1-billion-daily-inflow-416005),
[Blockchaincenter alt-season](https://www.blockchaincenter.net/en/altcoin-season-index/). DVOL has no published number for today, so it is verified against the independent Volmex BVIV instead.

---

## 2. Measured, not asserted (STEP 2)

Every rule and its pass criterion were written into `measure.py`'s docstring **before** it ran.

**Pass = VALIDATED.** The CI clears the baseline, and both halves of the sample (first half / second half) agree in sign.
Anything else is DESCRIPTIVE ONLY.

**Timing.** A crypto daily bar dated D closes at 00:00 UTC on D+1 (20:00 ET on D, 08:00 SGT on D+1). Equity entries are
therefore lagged to the next US session.

| # | Rule (pre-stated) | Target | n | Effect vs baseline | CI | Split halves | Verdict |
|---|---|---|---|---|---|---|---|
| M1a | \|BTC Fri-bar → Sun-bar\| ≥ 5% ⇒ Monday close vs Friday close has the same sign | COIN | 22 (2021+) | 82% same-sign (small weekends: 55% pooled) | Wilson [61, 93] | 82 / 82 | **VALIDATED** |
| | | RIOT | 65 (2016+) | 72% | [60, 82] | 62 / 82 | **VALIDATED** |
| | | MARA | 65 | 68% | [56, 78] | 56 / 79 | **VALIDATED** (weak first half) |
| | | CLSK | 41 | 66% | [51, 78] | 60 / 71 | **VALIDATED, borderline** |
| | | MSTR / HOOD / IREN / QQQ | 65 / 17 / 16 / 65 | 58 / 53 / 69 / 48% | lower bound < 50 | – | Fail. **QQQ is a coin flip (control)** |
| M1b | Same trigger ⇒ Monday **open-gap size** larger | COIN / MARA / RIOT / CLSK | 22–65 | Median \|gap\| 3.4 / 4.1 / 4.0 / 4.1% vs 1.6 / 2.1 / 1.7 / 2.0% on quiet weekends. p90 \|Monday move\| 15–20% | Mann-Whitney p < 0.001 for all four | Big > small in both halves, all four | **VALIDATED** (sizing and stops) |
| M2a | Trailing 250-day BTC beta predicts next-63-day realized beta (level) | 13 crypto-linked names, month-ends 2022+ | 647 | Spearman 0.44; median abs error 0.25 | – | 0.53 / 0.33 | **Fail** as a precise number |
| M2b | Same, as a **ranking within a date** (which name is most exposed) | same | 54 dates | Mean rank corr 0.56; **positive on 100% of dates** | – | – | **VALIDATED** (show rank; show the beta with a ±0.25 band) |
| M2c | Regime label (120-day corr vs BTC > vs QQQ) persists 63 sessions | same | 647 | 77% persist (> 70% bar) | – | 73 / 81 | **VALIDATED** |
| M3 | DVOL in bottom quintile (expanding percentile) ⇒ next-30-day realized BTC vol ÷ DVOL higher | BTC | 29 / 29 (30-day sampled) | Ratio 0.92 vs 0.80. Realized > implied 34% vs 17% | Diff +0.11 [−0.01, +0.24] | +0.09 / +0.15 | **DESCRIPTIVE ONLY** (misses by a hair) |
| | Same ⇒ next-21-session worst drawdown | COIN / MARA / QQQ | 32 / 25 | −13.7 vs −7.7%, −13.3 vs −10.0%, −3.1 vs −2.3% | MWU p 0.14 / 0.22 / 0.47 | – | DESCRIPTIVE ONLY |
| M4 | Weekly ETF flow (Fri→Fri) in bottom decile of expanding history ⇒ next 20 sessions | BTC / COIN / MARA / QQQ | 21 weeks | BTC −4.4% vs +1.2% base, COIN −4.0 vs +1.6, QQQ +0.1 vs +1.8 | BTC [−9.5, +0.7] | **+2.6 / −10.7** | **DESCRIPTIVE ONLY.** Halves flip: this is a 2025–26 effect, and it downgrades the benchmark's "outflows persist" |
| M5 | USDT supply +5% in 30 days ⇒ QQQ next 21 sessions | QQQ | 60 | +2.45% vs +1.55% same-era base | [1.37, 3.52], which includes the base | 1.73 / 3.16 vs base 1.21 / 1.76 | **DESCRIPTIVE ONLY** (the benchmark's one "near-edge" fails once the base is era-matched) |
| M6 | BTC below its 200-day SMA ⇒ next 63 sessions | Crypto-equity basket / QQQ | 48 / 78 (21-session sampled) | Basket mean diff −19.0pt, **median −6.7% vs −2.4%**. QQQ −2.1pt | [−43.6, +2.9] / [−5.6, +1.4] | −43.3 / +8.8 (QQQ −1.9 / −1.6) | **DESCRIPTIVE ONLY** |

Already tested and null in the benchmark (§4 there, not re-run):
- BTC crash −25% in 30 days → QQQ/IWM
- dominance +2pt with TOTAL down → QQQ/IWM
- MVRV < 1 / > 3 → BTC
- perp premium top decile → QQQ

**Bottom line.** Two things are measured: *exposure rank / regime* and the *weekend gap* (sign for COIN/RIOT/MARA/CLSK, size for all four).
Nothing crypto-based times QQQ, IWM or (by extension) Asian indices. That is a useful negative, and the face should say it.

**Alignment note (a build requirement).** BTC's UTC close is 4 hours after the US close. That lowers every same-day correlation.
IBIT is BTC sampled at 16:00 ET: IBIT vs INDEX correlation is only 0.91, and MARA's 120-day corr is 0.54 against IBIT vs 0.49
against INDEX. Use IBIT returns (2024-01+) for betas and correlations, and INDEX:BTCUSD before that. Label a regime "mixed" when
the correlation gap is under 0.05. MARA is the example: 0.54 vs QQQ 0.53.

---

## 3. Design (STEP 3)

### (a) Verdict line: a state, not a forecast (computed nightly in `build_crypto_insights.py`)

Three inputs, each scored −1 / 0 / +1:
- **Trend:** +1 if BTC is above its 200-day average *and* its 30-day return is > 0. −1 if both are the other way. Otherwise 0.
- **Flows:** the weekly ETF sum as a percentile since 2024. +1 at ≥ 70th, −1 at ≤ 30th.
- **Stress:** −1 if any of these is true: DVOL ≥ 80th percentile, 7-day premium ≥ 90th, 30-day OI change ≥ 90th. Otherwise 0.

The label comes from the sum: ≥ 2 = **SUPPORTIVE**, ≤ −2 = **STRESSED**, otherwise **MIXED**.

The label is explicitly *descriptive*: M4 and M6 show that no part of it predicts QQQ. So the second half of the sentence is always
the equity translation, built only from validated rules.

Template:
> **Crypto tape {LABEL}**: BTC ${px} ({vs200:+}% vs its 200-day average, {r30:+}% in 30 days); ETF net {flow7} over 7 days
> ({pct}th percentile since 2024); leverage {light/normal/hot}. **For your equities:** crypto does not time QQQ/IWM (tested, no
> edge). Your exposure is concentrated in {top-3 BTC-led names}. {n} of your tracked miners now move with QQQ, not BTC. {weekend-gap sentence if armed}

Today (worked):
> **Crypto tape SUPPORTIVE**: BTC $84.1k (+18.6% vs its 200-day average, +6.4% in 30 days); ETF net +$1.97B over 7 days (89th
> percentile); leverage light (open interest −8.5% in 30 days, premium at the 38th percentile). For your equities: crypto does
> not time QQQ/IWM. Exposure is concentrated in MSTR, COIN and HOOD. IREN, CORZ, CIFR, APLD, RIOT and CLSK now move with QQQ.

### (b) Key findings: at most 5 cards

Each card shows: rule · plain-English line · equity implication · an evidence drawer (▸).
The drawer holds: n, effect vs base, CI, halves, span, label, last re-measured.

| # | Label | Plain-English template (today's numbers) | Equity implication |
|---|---|---|---|
| K1 | VALIDATED (rank) | "**Who moves with bitcoin.** Beta = how far a stock moves per 1% in BTC. Of 21 tracked names, MSTR (1.49), COIN (1.23) and HOOD (1.02) are BTC-led: their 120-day correlation with BTC beats their correlation with QQQ. Example: if BTC falls 10%, MSTR's typical move is about −15% (±2.5pt)." | Size crypto-beta names as if each were 1.0–1.5× a BTC position. The ranking is reliable (right order on 100% of test dates); the exact beta is ±0.25 |
| K2 | VALIDATED (regime) | "**The miners split.** IREN, CORZ, CIFR, APLD, WULF, HUT, RIOT and CLSK now correlate more with QQQ (0.50–0.59) than with BTC (0.23–0.47). A label like this holds 3 months later 77% of the time." | For WL_06, the AI-infra risk is QQQ risk. A BTC-led sell-off will not be the main driver, and crypto hedges will not hedge them |
| K3 | VALIDATED (gap) | "**Weekend gap monitor.** Armed when BTC moves ≥ 5% between the Friday and Sunday UTC closes. Then Monday goes the same way for COIN 82%, RIOT 72%, MARA 68%, CLSK 66% of the time (QQQ 48%: none). The open gap is about 2× normal: a median of 3.4–4.1% vs 1.6–2.1%, and 1 Monday in 10 moves 15–20%." Today: not armed (Thursday). | Monday 08:15 SGT, before the US open: widen or respect stops and halve new entries in those four. The sign odds are a risk tool, not an entry signal |
| K4 | DESCRIPTIVE | "**Calm is not safety.** Options price BTC at DVOL 36 (DVOL is the 30-day implied-vol index, the crypto VIX), the 4th percentile since 2021. When it has been this low, realized vol beat it 34% of the time vs 17% otherwise. That test just misses significance." | Context only. Don't read low crypto vol as low gap risk in COIN/MARA |
| K5 | DESCRIPTIVE | "**Flows and breadth.** ETF +$1.97B over 7 days (89th percentile), 4 straight inflow days. BTC dominance (TradingView top-125 definition) 59.4%, −0.6pt in 30 days. Alt breadth: season index 58 (neutral; ≥ 75 = alt season). Bottom-decile outflow weeks were followed by weakness in 2025–26 but not in 2024, so this is not a rule." | None stated. If the flow percentile drops to ≤ 10th, the card shows the descriptive history for COIN/MARA |

A **"Tested, no edge"** list is collapsed under the cards. Each line gives n and CI:
- USDT growth → QQQ
- BTC < 200-day average → crypto equities
- dominance up + TOTAL down → QQQ/IWM
- BTC −25% crash → QQQ
- MVRV bands
- premium extremes

This stops the face from quietly implying signals that failed.

### (c) Ranked shortlist ("For your equities"), directly under the verdict

This is an exposure table of the 21 names. It is ranked by BTC beta and grouped by regime. Only names in the cockpit/WL lists or
held are bold.

| Column | Definition |
|---|---|
| Name | Ticker. Click → Company view |
| Regime | BTC-led / QQQ-led / mixed (\|Δcorr\| < 0.05) |
| β BTC | 250-day, vs IBIT. Shows a ±0.25 band tooltip |
| β QQQ | 250-day |
| corr BTC / QQQ | 120-day |
| 1M | 21-session return |
| Gap odds | Only for COIN/RIOT/MARA/CLSK: same-sign % and n |
| "If BTC −10%" | β × −10%, the illustrative move. It is not a forecast and not a target, so it does not break the no-fair-value rule |

Today's top rows: MSTR 1.49 (BTC-led), CRCL 1.33 (BTC-led), GLXY 1.32 (QQQ-led), COIN 1.23 (BTC-led), CLSK 1.22 (QQQ-led),
MARA 1.21 (mixed), BTDR 1.04, HOOD 1.02 (BTC-led), RIOT 1.01 (QQQ-led) … CORZ 0.56, XYZ 0.36, QQQ 0.21.

Ranked recommendations (at most 4, each linked to its card):
1. **Size by rank.** Treat MSTR, COIN, HOOD and CRCL as BTC positions of 1.0–1.5×. (K1)
2. **Monday gap protocol.** When the monitor is armed, apply it to COIN/RIOT/MARA/CLSK only. (K3)
3. **Hedge WL_06 AI-infra miners with QQQ logic, not BTC.** (K2)
4. **Do not use crypto to time index, US or Asia entries.** (tested list)

### (d) Columns and controls: keep, add, demote

- **Keep:** the 150-coin board, its Δ1D…YTD heat and its sort. It works. Collapse it by default below the insights (state key
  `cryptoBoardHidden`) with a "show all 150 / top 25" toggle.
- **Fix the composite strip** (pipeline):
  - composite **ex-stablecoins and wrapped coins**, plus the median coin
  - breadth: % of coins up on the week, % beating BTC over 1M
  - dominance read from `CRYPTOCAP:BTC.D` with the label "TradingView top-125"
  - "795 cleared the floor" (the post-floor count; audit D7)
- **Add:**
  - a **6M** column (already in the feed)
  - a `Type` tag: stable / wrapped / coin
  - a TV chart link, the same as the other boards
- **Demote to a hidden "Venue" group:** Volume and Listings (audit D10).
- **Gauges strip on this face**, one line of chips. Each chip shows value · percentile of its own history · 1-year high/low:
  BTC drawdown from its 1-year high, BTC.D, USDT.D, DVOL, 7-day premium, 30-day OI change, CME 1–2 spread, COT leveraged-fund net,
  ETF weekly flow, MVRV.
  - No composite "fear & greed" score (benchmark anti-pattern).
  - A chip that crosses its 10th or 90th percentile since the last run gets a "changed" dot. This is the what-changed feature.

Today's chip readings:

| Chip | Value | Percentile |
|---|---|---|
| BTC drawdown from 1-year high | −32.6% | 44th |
| BTC.D | 59.4 (30-day change −0.6pt) | 32nd |
| USDT.D | 6.46 | 83rd |
| DVOL | 36.2 | 4th |
| 7-day premium | −0.044% | 38th |
| OI 30-day change | −8.5% | 19th |
| CME 1–2 spread | 6.1% | 47th |
| COT leveraged-fund net | −6,354 | 36th |
| ETF 7-day flow | +$1.97B | 89th |
| MVRV | 1.57 | 46th |

### (e) Freshness display (one line under the verdict)

`BTC & dominance: UTC close 09-24 + live 09-25 06:20 SGT · ETF flows to 09-22 (Glassnode, 2–3 day lag) · realized cap 09-23 · COT 09-15 (weekly) · equities: US close 09-24`

- Each input carries its own expected lag: CRYPTOCAP/INDEX/DERIBIT ≤ 1 day, Glassnode/Coin Metrics ≤ 4 days, COT ≤ 10 days.
  An input past its lag turns amber. A stale verdict input greys out that verdict term, and the score is computed without it.
- Record the fetch time (`fetched_at_utc`) and stamp `as_of` with the UTC bar date (audit D6).
- The dashboard freshness badge keeps crypto in REF_EXEMPT (the 09-16 rule).

### (f) Placement: stay a Macro face, renamed "₿ Crypto → equities", and mirror it in the Company view

- **No standalone tab.** There is no crypto sleeve (70/25/5 value/swing/options), and a standalone tab would invite trading coins.
- **Stay under Macro.** The only validated outputs are *equity-specific* risk facts (exposure rank, regime, Monday gap).
- **Mirror in the Company view.** Those facts belong where the decision is made: the Company view of COIN, MARA, IREN and the others.
  The same `crypto_insights.json` feeds one row there: "β BTC 1.21 · mixed regime · gap monitor: not armed".
- **Link from Gauges.** The Gauges BTC row links here, and its BTC series is repaired (P0) so the two faces agree
  (cross-tab rule: same-named columns must be identical).
- **Not merged into Gauges.** Crypto failed every index-timing test, so it must not feed the Gauges risk verdict.

### (g) Build items

**PIPELINE**

| ID | Pri | Eff | Item |
|---|---|---|---|
| PL1 | P0 | M | `pipeline/crypto_history.py` → `data/crypto_series.parquet`, a long table [symbol, date, OHLCV]. One-off seed of about 50 symbols (§1 list, plus IBIT/FBTC/GBTC): run **detached** (`nohup … &`) with concurrency 1, 6 symbols per batch, 2 s sleeps and a per-batch checkpoint file; stop after 3 consecutive empty batches. The probe did 94 series in about 3 minutes. Nightly: append the last 20 bars for all symbols from the existing close rung (after `fetch_crypto.py`, `run_close_refresh.sh:159`). The 20-bar overlap self-heals weekend gaps. |
| PL2 | P0 | S | **Fix audit D2.** `macro_series.parquet` BTC-USD comes from `INDEX:BTCUSD` UTC daily closes (reuse PL1). Stop the run-time snapshot at `engine_macro.py:216-231`. Backfill the 21 missing days. Gauges and Crypto 1D must then agree. |
| PL3 | P0 | M | `pipeline/build_crypto_insights.py` → `web/data/crypto_insights.json` (~15 KB), holding {verdict{label, terms[], text}, gauges[{sym, value, pctl, hi1y, lo1y, asof, lag_ok}], exposure[{t, regime, beta_btc, band, beta_qqq, corr_btc, corr_qqq, r21, gap}], weekend_gap{armed, btc_move, since, names[]}, findings[≤5], recs[≤4], tested_null[], changed[], freshness{}}. Betas come from IBIT returns (2024+). What-changed diffs against `crypto_insights_prev.json`. Runs in under 5 s. |
| PL4 | P1 | S | Weekend-gap arming: the 08:15 SGT Monday rung runs after the Sunday UTC bar closes at 08:00 SGT, so it uses the closed bar. The 06:15 rung uses the live scanner BTC vs Friday's UTC close, labelled "provisional". No new launchd job. |
| PL5 | P1 | S | Base-rate re-measure every Sunday (reuse `measure.py` / `measure_fix.py`), stored as `basetable` with a rule hash. Labels are assigned by rule (VALIDATED only if the CI clears the base and the halves agree), never by hand. |
| PL6 | P1 | S | `fetch_crypto.py` fixes: composite ex-stable/wrapped, median and breadth (D4); `universe_coins` after the floor (D7); `as_of` = UTC date plus `fetched_at_utc` (D6); prices to 4 significant figures (D8); reference row prefers listings with ≥ 400 bars (D5); `tv` field (D9e); stable/wrapped `type` tag. |
| PL7 | P1 | S | ETF issuer-flow proxy: store scanner `shares_outstanding`, `nav` and `aum` nightly for IBIT/FBTC/GBTC/ARKB/BITB in `data/crypto_etf_snap.parquet`. Δshares × NAV gives the issuer-side flow, used to cross-check Glassnode weekly sums. Its history starts accruing now, so it is P1, not P0. |
| PL8 | P2 | S | Store a daily cross-section archive: breadth, alt-season and composite ex-stables into `data/crypto_breadth.parquet`, because the scanner has no history for these. |

**UI** (new module; app.js touched only at the hook points, after a snapshot + md5 because peers edit it concurrently)

| ID | Pri | Eff | Item |
|---|---|---|---|
| UI1 | P0 | M | New `web/crypto_insights.js` defines `window.cryptoInsightsHtml(env)`. It fetches `data/crypto_insights.json` once (home.js pattern) and renders the verdict, freshness line, exposure table, gap monitor, findings cards with an evidence drawer, recs, the "Tested, no edge" list and the gauge chips. Keep the original subtle red/green palette. Script tag in `web/index.html` **before** `app.js` (line 279). Bump `app.js?v=` and add `crypto_insights.js?v=1`. |
| UI2 | P0 | S | Hook at app.js:4046: `customTop: env => (window.cryptoInsightsHtml ? window.cryptoInsightsHtml(env) : '') + cryptoTop(env)`. |
| UI3 | P1 | S | `cryptoTop` (app.js:4732-4749): new strip fields (ex-stables composite, median, breadth, TV-defined dominance, post-floor count). Drop the "rising dominance … liquidity appetite" claim; it was tested with no equity edge. |
| UI4 | P1 | S | Copy at app.js:4043 (desc): remove "no history stored" and "agrees across every exchange"; say "no crypto sleeve, the face measures your equity exposure". Face label/blurb at :7994 → "₿ Crypto → equities". Columns: add 6M and Type, move Volume and Listings to a hidden group, board collapsed by default. |
| UI5 | P1 | M | `web/company.js`: for tickers in `exposure[]`, add a row "Crypto link: β BTC x (±0.25) · regime · gap monitor state", linking to `#macro/crypto`. company.js is not the 1.5 MB file. |
| UI6 | P2 | S | Gauges BTC row → link to this face. Home: one line from `crypto_insights.verdict` (home.js / build_home.py:756 stops reusing the snapshot row). |

**QA** (`qa_checks.py`, next free C-number; the Gauges design uses C17e, so this is C18)

| ID | Pri | Eff | Item |
|---|---|---|---|
| QA1 | P0 | S | Staleness per series against its expected lag (§3e). Any series that stops updating goes RED; this is the INTOTHEBLOCK precedent. `crypto_insights.json` older than 1 session → AMBER. |
| QA2 | P0 | S | Identities, all RED on failure: \|BTC.D − 100·BTC/TOTAL\| < 0.05pt; implied supply vs `GLASSNODE:BTC_SUPPLY` < 0.5%; INDEX vs BITSTAMP vs COINBASE < 0.5%; crypto.json BTC price vs INDEX < 1%; **Gauges BTC Δ1D = Crypto BTC Δ1D** (cross-tab rule). |
| QA3 | P1 | S | Units and range guards: \|premium\| < 1 (% units); \|daily ETF flow\| < $3B, with verdicts using weekly sums only; DVOL in 15–200; betas in −1 to 4. A regime flip on more than 5 names in a day → AMBER (data problem, not market). |
| QA4 | P1 | S | `basetable` older than 10 days, or a rule-hash mismatch → AMBER. Any card labelled VALIDATED whose stored CI or halves no longer pass → RED. |

---

## 4. Risks and open points

- **Small n.** The COIN gap has n=22; CLSK's Wilson lower bound is 51%. These are re-measured weekly, and a name that drops below
  the bar loses its gap-odds cell automatically.
- **Regime labels near ties flip easily.** MARA is 0.54 vs 0.53, so the "mixed" band is required. Always compute with IBIT
  alignment, never the UTC close.
- **Glassnode ETF daily sizes are unreliable.** Show weekly sums only. PL7 adds the issuer-side check over time.
- **Survivorship.** The miners list is today's list. Delisted crypto equities are absent, which flatters nothing here because no
  return edge is claimed.
- **Multiple testing.** More than 80 benchmark tests plus 6 here. Only rules with a mechanical reason (overlapping exposure,
  weekend price discovery) are promoted. The single statistical "near-edge" (USDT) failed the era-matched base.
