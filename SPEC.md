# S&P 500 Swing + Options Dashboard — Build Spec

Local web dashboard scanning all S&P 500 constituents nightly. Python pipeline computes
empirically-backed signals; a static single-page frontend renders them. **Every probability
shown is a measured historical base rate, never a textbook number.**

## Directory layout

```
sp500-dashboard/
  SPEC.md                    this file
  run_all.sh                 fetch + all engines in order
  pipeline/
    config.py                paths, constants, sector-ETF map          [DONE - do not modify]
    common.py                shared math: indicators, outcomes, EB     [DONE - do not modify]
    fetch_data.py            agent D  -> data/*.parquet, universe.csv
    engine_ema.py            RETIRED 2026-07-10 (crosses: no edge; tests: dup of MA tab; 8x21 state folded into engine_ma)
    engine_ma.py             agent E1 -> web/data/ma.json (incl. ema_cross/ema_cross_days)
    engine_fib.py            RETIRED 2026-07-10 (levels <= baseline drift; ratio doesn't rank; swing_dir folded into engine_highlow)
    engine_highlow.py        agent E2 -> web/data/highlow.json (per-direction break model, approach side, up10/up20 drift)
    engine_confluence.py     RETIRED 2026-07-10 (measured: 2-family stacking WORSE than 1-family, 49.1% vs 54.0% up10; odds were circular copies)
    fetch_short_interest.py  FINRA short interest -> data/short_interest.parquet  (added 2026-08-18)
    engine_swing.py          agent E3 -> web/data/swing.json
    engine_options.py        agent E4 -> web/data/options.json
    engine_candles.py        agent P1 -> web/data/candles.json   (added 2026-07-15)
    engine_chartpat.py       agent P2 -> web/data/chartpat.json  (added 2026-07-15)
    ibd_history.py           IBKR history for non-S&P IBD names -> data/ibd_ohlcv.parquet
    engine_ibd.py            IBD email tracker -> web/data/ibd.json  (added 2026-07-19)
  data/                      parquet/csv store (pipeline-internal)
  web/
    index.html  app.js  styles.css     agent F (vanilla JS, no build step)
    data/*.json                        engine outputs consumed by frontend
```

Engine agents: do NOT modify `config.py`, `common.py`, other agents' files, or `web/` frontend
files. Extra helpers go inside your own module.

## Data store (written by fetch_data.py)

- `data/ohlcv.parquet` — long format, columns: `symbol,date,open,high,low,close,volume`
  (auto-adjusted), ~10y daily, all constituents.
- `data/benchmarks.parquet` — same format for: SPY, QQQ, ^GSPC, ^VIX, XLB, XLC, XLE, XLF,
  XLI, XLK, XLP, XLRE, XLU, XLV, XLY.
- `data/universe.csv` — `symbol,name,sector,industry,earnings_date` (earnings_date ISO or
  empty; best-effort from yfinance calendar).
- `data/meta.json` — `{as_of, n_symbols, date_min, date_max, failed_symbols[], generated_at}`.

Loaders in `common.py`: `load_panel()`, `load_benchmarks()`, `load_universe()`, `load_meta()`.

## Short interest (added 2026-08-18)

`fetch_short_interest.py` pulls FINRA's free consolidated short-interest API into
`data/short_interest.parquet`; `engine_swing.py` joins it. Full research write-up in
`SHORT_INTEREST_ASSESSMENT.md`. The points that constrain any future use:

- **IBKR cannot supply this.** Its API exposes shortable shares to *borrow*, not short
  interest; the Securities Lending Dashboard figure is GUI-only licensed data. TradingView
  returns null for `short_interest`/`short_interest_ratio`/`days_to_cover`. FINRA is the source.
- **Direction is the opposite of the folk reading.** High short interest predicts
  UNDERperformance, not squeezes: highest days-to-cover decile -1.33% 21-session alpha vs SPY
  against -0.15% for the lowest, monotonic across all ten deciles, D10-D1 t = -11.2 over
  270,867 observations; holds out of sample (2024-26 t = -5.3) and among >$50M/day names
  (t = -16.3). Top-decile names beat SPY 42.4% of the time vs 45.9% for the rest.
- **Entry must be the PUBLICATION date, not the settlement date** — FINRA disseminates ~8
  business days late, and ranking on settlement date is look-ahead. The figures above already
  pay that lag. Staleness is survivable because days-to-cover autocorrelates 0.976
  period-to-period and 79.7% of top-decile names are still top-decile two weeks later.
- **The change in short interest is noise** (t = -1.1). Only the level informs.
- **Not significant on this dashboard's own watchlist names** (t = -1.2, 38 symbols). It is a
  broad-tape filter, not a watchlist signal, and NOT a gate anywhere — same standing as
  rvol5/gap5d in the picks screen.
- US-listed only; India/Asia rows are null by design. Data updates twice a month, so the
  fetcher self-skips when the newest settlement date is already stored.

## Shared conventions

- Distances/separations in **ATR(14) units**, 2 decimals, signed: positive = price above level.
- Probabilities as **0–100 floats** (one decimal). Returns/moves as signed % floats.
- Horizons: **10 and 20 sessions** forward.
- Pooled odds are **empirical-Bayes blended** with the symbol's own record:
  `common.eb_blend(k_own, n_own, pool_rate, M=20)`.
- **Regime conditioning (new vs. the NSE original):** every signal family pools separately by
  `common.build_regime()` regime class (`risk_on` = SPY>200-DMA & VIX tercile 1-2,
  `risk_off` = SPY<200-DMA & VIX tercile 3, else `neutral`). Rows report both the
  all-regime odds and the current-regime odds.
- **R-expectancy (new):** from forward MFE/MAE (`common.fwd_outcomes`), report
  `exp_r = median(MFE_atr) / |median(MAE_atr)|` per pool — edge quality, not just direction.
- Every JSON file is an envelope: `{"as_of": "YYYY-MM-DD", "method": "<footnote text>",
  "rows": [...]}`. `as_of` = last bar date in the data. `method` = 2-4 sentence plain-English
  description of definitions + caveats (rendered as the table footnote).
- Nulls allowed anywhere; frontend renders them as "—".
- Common row fields (all engines): `symbol, name, sector, close, avg_vol20, avg_val20,
  days_to_earnings` (int or null). `avg_val20` is **USD** as of 2026-07-21:
  `common.avg_vol_val(df, n, sym=sym)` divides native close×volume by the latest
  ccy-per-USD rate from `data/fx_series.parquet` (was native currency before, which
  made the $10M liquidity gate ~96x too lenient for INR names, ~1,480x for KRW).

## JSON schemas (frontend contract)

### ema.json — EMA 8/21 crosses + pullback tests
Row per active signal (cross within last 10 sessions, or test today):
`signal` ("bull_cross"|"bear_cross"|"support_8"|"support_21"|"resistance_8"|"resistance_21"),
`days_ago`, `ema8`, `ema21`, `sep_atr` (8-21 gap), `dist_atr` (close vs signal EMA),
`strength` (0-1 trend-force rank: |gap| x slope agreement, cross-sectional pctile),
`n_tests` (pool size), `hold10, hold20, up10, up20` (%), `exp10, exp20` (median fwd move %),
`exp10_iqr` ([lo,hi]), `exp_r10`, `rvol` (signal-day rel. volume), `hold10_regime`
(current-regime odds), `regime` (current class).
Definitions: cross = EMA8 crossing EMA21; test = close entering ±1 ATR of the 8- or 21-EMA
after ≥15 of prior 20 closes on one side of it; cross "held" = stack still in cross direction
and price moved with it at horizon; test "held" = no close beyond 1 ATR past the EMA and
finishes on original side. Pool: type x EMA x side x stack (+ regime split).

### ma.json — EMA 8/21/50 + SMA 100/200 support/resistance tests
One row per symbol × MA (snapshot, not signal-gated). A test is an EPISODE: it begins
when the close enters the ±1 ATR band with the one-sided precondition met, and stays
live while the close remains in the band. Fields: `ma` (8|21|50|100|200), `ma_type`
("EMA"|"SMA"), `pos` ("above"|"below"), `streak_d` (sessions on current side),
`side` ("support"|"resistance"|null — filled while an episode is live), `active`,
`testing_d` (consecutive sessions within 1 ATR of the MA; 0 = out of band),
`testing_start` (ISO date the band run began, null if out), `new` (bool — episode
absent at the previous session's close; null when inactive), `tests_own` (the stock's
own resolved test count for this MA × side — the EB blend's n; filled for ALL rows,
side implied from `pos` when inactive), `ema_cross`/`ema_cross_days` (8×21 state),
`ma_price`, `dist_atr`, `slope_20d` (% per 20d), `n_tests` (pool size),
`hold10, hold20, up10, up20, exp10, exp20, exp_r10, rvol`.
Envelope extras: `new_count` / `expired_count` — live-signal set delta vs the
previous session (rendered in the scan line).

### fib.json — Fibonacci retracements of the dominant 1-year swing
`common.dominant_swing()` gives the swing; ratios 23.6/38.2/50/61.8/78.6. Up-swing
retracements = support, down-swing = resistance. Active = close within ±1 ATR of level today.
Fields: `level_pct`, `side`, `level_price`, `dist_atr`, `swing_pct` (swing size %),
`swing_age_d`, `conf` (null or "50d"/"100d"/"200d"/combos — SMA within 1 ATR of level),
`n_tests`, `hold10, hold20, up10, up20, exp10, exp20, exp_r10, hold10_regime, regime`.
Pool: ratio x side x conf-bucket (+ regime).

### highlow.json — 100d / 250d / ATH high-low retests
Active = close within ±1 ATR of a prior 100d/250d/all-time high or low today (level set ≥10
sessions ago). Fields: `level_type` ("100d_high".."ath_low"), `level_price`, `dist_atr`,
`retest_kind` ("test"|"retest"), `rvol`, `touches`, `strength` (logistic-model continuation
probability, %), `pool_rate` (pooled base rate %, duration x direction x kind x regime,
EB-blended), `top_drivers` ([{feature, contrib}] top-3 signed logistic contributions),
`hold10_regime, regime`. Train logistic (sklearn, standardized) on full event history;
features ≈ duration class, direction, retest kind, regime, RVOL, prior touches, 10-bar range
in ATRs, vol vs 60d ago, dist_atr, days since level set. Report coef table in `method`.

### confluence.json — 2+ families firing on the same symbol
Reads ema/ma/fib/highlow JSONs, joins per symbol. Fields: `fam_count`, `families`
(["MA","EMA","Fib","H&L"]), `agree` ("Aligned"|"Mixed"), `stacked` (bool: any two family
levels within 1 ATR), `signals`: [{family, label (human string), dir ("bull"|"bear"),
dist_atr, odds10, odds20 (that family's hold/strength %)}]. Odds stay per-family, never
blended.

### swing.json — NEW swing-entry quality metrics (one row per symbol, all 500)
Not signal-gated; this is the "which names are entry-ready" ranking layer:
- `rs_1m, rs_3m, rs_6m` — return percentile vs all S&P 500 (0-100)
- `rs_sector` — 3m return minus its sector ETF's (%, signed)
- `trend_eff` — Kaufman efficiency ratio 20d (0-1)
- `pullback_atr` — distance below 20d high in ATRs (0 = at highs)
- `bbw_pctile` — Bollinger-width percentile vs own 1y (low = coiled base)
- `vol_accum` — 20d up-day volume / down-day volume ratio
- `obv_slope` — 20d OBV linear slope, normalized by avg volume (signed)
- `gap_follow` — % of past-1y gaps >1% that continued gap direction over next 3 sessions
- `atr_pct` — ATR(14) as % of price
- `si_pct` — short interest as % of shares outstanding (null for non-US names)
- `si_dtc` — days to cover = short shares / this row's ADV20 (null for non-US)
- `si_chg` — % change in short interest vs the prior reporting period (CONTEXT ONLY,
  measured t = -1.1, does not predict; only the level does)
- `si_date` — FINRA settlement date the reading describes (published ~8 business days later)
- `days_to_earnings`
- `setup` — tag: "breakout_ready" | "pullback_buy" | "coiled_base" | "oversold_reversal" |
  "none" (rule-based from the above)
- `score` — 0-100 composite
- `score_hold10, score_up10, score_exp10` — empirical forward stats of this score decile,
  measured over the full 3y x 500-symbol history (the score must be backtested, not asserted)

### options.json — options-trading dashboard (one row per symbol)
From yfinance option chains (nearest ~30d and ~60-90d expiries) + OHLCV:
- `iv30` — ATM IV, ~30d expiry (%, null if chain unavailable)
- `rv20, rv60` — realized vol, annualized %
- `vrp` — iv30 − rv20 (the variance risk premium, signed)
- `rv_pctile` — RV20 percentile vs own 1y (IV history isn't free; this is the honest proxy —
  say so in method)
- `term_slope` — IV(60-90d) − IV(30d), signed (negative = front elevated/backwardation)
- `skew` — IV(~5% OTM put) − IV(~5% OTM call), same expiry (positive = puts bid).
  FIXED-PERCENT moneyness, so NOT comparable across names: 5% out is ~0.3 sd on a
  90%-vol name and ~1.3 sd on a 20%-vol name. Read within a name, not across.
- `skew_25d` — IV(25Δ put) − IV(25Δ call). Delta is COMPUTED from each contract's own
  stored IV (Black-Scholes) rather than fetched, because IBKR only streams modelGreeks
  when the per-contract OPRA feed is entitled and ticking, and the persisted chain rows
  never carried delta. Null rather than extrapolated when the sampled strikes don't
  bracket 25 delta. Which of `skew` / `skew_25d` is more comparable across names is an
  OPEN EMPIRICAL QUESTION — a synthetic smile parameterised in percent-moneyness makes
  `skew` look stable and `skew_25d` look unstable, but that test assumes its own answer.
  Both ship until real chains across a range of vol levels decide it.
- `call_wing` — IV(25Δ call) − IV(ATM), vol points: what a call BUYER pays above ATM.
  Skew is put-minus-call and says nothing about the call side. Negative (usual in
  equities) = the call wing trades below ATM vol. Pairs with `wing_edge`: that says
  whether the tape REACHES the strike, this says what the strike COSTS.
- `emp_move_mean` — MEAN |move| over the near-expiry horizon; drives `straddle_edge`
- `iv_src` — "chain" (ATM IV off real option quotes) | "model" (underlying tick-106 IV)
- `iv30_hist`, `iv_rank`, `iv_pctile`, `iv_chg_5d`, `iv_hi_1y`, `iv_lo_1y`, `iv_n_obs`
  — TRUE IV rank from `data/iv_history.parquet` (fetch_iv_history.py). Prefer
  `iv_pctile` over `iv_rank`: rank divides by a hi-lo range one spike can set, and the
  audit measured it at −0.90 with a CI four times wider than percentile's +2.74
- `exp_move` — ATM straddle price / spot for near expiry (%)
- `emp_move` — median |move| over same horizon, past 3y (%)
- `straddle_edge` — emp_move / exp_move (>1 = options historically underpriced the move)
- `atm_spread_pct` — ATM bid-ask spread as % of mid (liquidity)
- `oi_total`, `opt_vol` — chain totals; `pc_ratio` — put/call OI ratio
- `days_to_earnings`, `earnings_inside` (bool: earnings before near expiry)
- `strategy` — rule-based tag: "long_premium" (cheap vol + trend), "sell_premium"
  (rich vol + range), "pre_earnings_iv" (IV ramp window), "avoid_illiquid", "neutral"
Persist the daily snapshot to `data/options_history/<date>.csv` so true IV-rank accrues
over time.

### options_picks.json — Options Picks (added 2026-08-15)

`pipeline/engine_options_picks.py`. Daily Picks answers "which stock"; this answers
"which STRUCTURE" — the same bullish view is a long call when vol is cheap and a bull
put spread when it is rich. Tab lives under My Lists with the same ▦ Thesis toggle.

**Decision order:** gates (OI ≥5k, ATM spread ≤12%, $10M/day, 14–70 DTE) → **vol regime**
(the ONLY measured step: `iv_pctile` ≤10 / ≥90 and `vrp` <2 / >8, thresholds taken from
the audit, not rounded) → direction lean (trend descriptor, **NOT measured**) → structure
→ real chain strikes at delta targets, snapped to `gamma_peak_strike` when it falls inside
→ pricing off the quote book when present, Black-Scholes otherwise (`px_src` says which).

**Three things it deliberately does NOT do:**
1. **Never ranks on R:R.** Sorting spreads by reward/risk surfaces the widest, least
   likely ones. R:R is reported as a consequence and is `null` for long calls/straddles,
   where profit is unbounded and any ratio is an artifact of the payoff grid's truncation
   (the first version printed R:R 35.10 on a CSX long call for exactly that reason).
   `be_move_ratio` — breakeven distance ÷ mean |move| over the horizon — is the quality
   read instead, and it works for bounded and unbounded structures alike.
2. **Stands aside on CONFLICT.** `iv_pctile` and `vrp` answer different questions (vol vs
   its own history; vol vs what the stock is realizing) and can disagree. ALB on
   2026-08-14: `iv_pctile` 0 with `vrp` +8.8. Two measured signals pointing opposite ways
   is an absence of a read, not a buy with a caveat — the engine declines.
3. **Forces no trade.** 37 names produced no structure and 2 were conflicts on the first
   run; 6 picks from ~45 eligible.

**Wing/gamma adjustments:** `wing_edge` >1.3 downgrades a bull call spread to an outright
long (an underpriced wing is a bad thing to be SHORT); <0.8 upgrades an outright to a
spread; `short_gamma` warns against short premium; `long_gamma` pins the short strike.

**Scoring:** `pnl_if_expiry_now` = intrinsic at today's spot − cost, ×100. **Not a
mark-to-market** (that needs live quotes for both legs); it ignores remaining time value,
so a day-one long-premium row reads near −100% of risk. Rows under 3 sessions are
`too_early` for that reason. Append-only log at `data/options_picks_log.json`,
10-session cooldown, one name per sector.

**NOTHING HERE IS VALIDATED.** No structure has been tested against forward P&L. The vol
regime has a measured basis; direction, strike choice and the structure mapping do not.
That is why it scores itself forward — judge it on the scoreboard, not the R:R column.

### options_audit.json — strategy-tag audit (added 2026-08-14)

`pipeline/engine_options_audit.py`. The options tab was the last one here shipping
asserted thresholds with no measurement. It stayed that way because auditing a vol
signal needs an IV time series; `fetch_iv_history.py` supplies one.

Outcome variable: **`vol_pnl = iv30(t) − realized_vol(t+1..t+21)`**, in vol points —
what a variance seller captures and a buyer pays. Not stock direction, which a
delta-hedged premium trade is specifically not betting on. Every rule is scored as its
conditional mean MINUS the unconditional baseline, **in the direction of the trade it
implies**, because the variance risk premium makes the baseline positive: a sell rule
must beat *always selling*, not merely make money. CIs are moving-block bootstrap,
21-day blocks, clustered by DATE.

**PROVISIONAL RESULT 2026-08-14** — FULL UNIVERSE, 134,604 symbol-days, 602 symbols,
baseline **+1.09** vol pts:

| rule | side | n | edge | 95% CI | verdict |
|---|---|---|---|---|---|
| sell_premium (VRP>8 & RV%ile>60) | sell | 5,838 | +2.31 | [+0.07, +4.80] | EDGE (marginal) |
| — leg: VRP > 8 alone | sell | 35,834 | **+1.18** | [+0.45, +1.98] | **EDGE** |
| — leg: RV %ile > 60 alone | sell | 63,628 | −0.08 | [−0.63, +0.71] | no measured edge |
| long_premium vol leg (VRP<2) | buy | 58,597 | **+0.71** | [+0.31, +1.11] | **EDGE** |
| IV %ile ≤ 10 (cheap vol) | buy | 7,428 | **+2.57** | [+1.54, +4.50] | **EDGE** |
| IV %ile ≥ 90 (rich vol) | sell | 24,710 | +1.54 | [+0.06, +3.10] | EDGE (marginal) |
| IV rank ≥ 80 | sell | 8,552 | −0.31 | [−3.24, +5.72] | no measured edge |
| RV %ile ≥ 80 (the old proxy) | sell | 30,849 | −0.24 | [−1.31, +1.27] | no measured edge |

**STABLE across a half-sample (296 symbols) and the full run — trust these most:**
VRP>8 alone EDGE in both; RV%ile>60 alone nothing in both; long_premium's VRP<2 buy leg
EDGE in both; IV%ile≤10 EDGE in both (the strongest result either way); IV rank ≥80 and
RV%ile ≥80 both nothing in both. **FLIPPED when the sample doubled:** the combined
`sell_premium` tag (−0.44 lower bound → +0.07) and IV%ile≥90 (−0.29 → +0.06). Both flips
are toward significance at the very margin, which is what doubling n does to a
positive-but-noisy effect — and neither would survive Benjamini-Hochberg across 8 tests.
Lean on the six stable rows, not the two marginal ones.

**What this changes:**

1. **`sell_premium` vs its own VRP leg — a judgement call, not a clear finding.** On the
   half-sample the combined tag was insignificant and that justified retiring the RV leg
   as "dilutive"; at FULL sample the combined tag clears zero (+2.31 [+0.07, +4.80]) and
   that justification no longer holds as stated. The narrower case for retirement: the RV
   leg has no standalone edge in either sample, VRP-alone is far more robust (+0.45 lower
   bound over 35,834 obs vs +0.07 over 5,838), the combined lower bound would not survive
   multiple-testing correction, and the CIs overlap so heavily there is no evidence the
   combination BEATS VRP alone. Shipped as retired (`TH_SP_RVPCT = None`); the opposite
   choice is defensible and is a one-line revert.
2. **`rv_pctile` — starred in the playbook as "the regime switch" — has no measured
   edge** (−0.55, CI spans zero). Its replacement `iv_pctile` does. The star swap made
   on 2026-08-14 was reasoned; this measures it.
3. **IV percentile beats IV rank decisively**: +2.74 [+1.41, +4.79] vs −0.90 [−3.65,
   +4.20], a CI four times wider. Rank divides by a high-low range that one spike sets.
   Prefer percentile.
4. **The edge is on the BUY side** — both buy rules pass, one of five sell rules does.
   Cheap vol is more informative than rich vol (IV%ile≤10 passes at +2.74; IV%ile≥90
   fails at +1.51). Relevant to a long-premium style.

**LIMITS — read before acting.** The panel spans 2025-08→2026-07, roughly 11 months:
rolling 252-day percentile windows consume the first year of a 2-year history, so
there is ONE regime and NO train/test split. Eight tests, no Benjamini-Hochberg
correction applied — under BH only the strongest would clearly survive. `vol_pnl`
ignores transaction costs and the fact that you cannot trade 30-day IV directly; you
trade options with strikes, skew and gamma P&L. `straddle_edge`, `atm_spread_pct` and
`oi_total` need historical option CHAINS that nobody stores, so `long_premium` is only
partly testable and `avoid_illiquid` is not testable at all. **Treat every row as a
provisional candidate, not a validated edge**, and re-run with a chronological split
once the history is long enough — the same bar that was applied to Highs & Lows.

### oi.json — dealer gamma added 2026-08-15

The tab showed WHERE positions sit and nothing about what they oblige the other side to
DO. Added, computed inside `fetch_chain_ibkr` because only there do the full sampled
frames exist (oi.json persists just the top-5 strikes per side):

- `gex_1pct_musd` / `gex_regime` — net dealer dollar-gamma per 1% move in spot ($m), over
  expiries ≤90d only (gamma ~1/√T; LEAPS carry almost none). Positive = dealers sell
  strength and buy weakness, DAMPENING moves — that is what a pin actually is. Negative =
  the reverse, which AMPLIFIES moves and is why a name can trend violently straight
  through strikes that look like walls.
- `gamma_flip` / `gamma_flip_dist_pct` — spot at which net gamma crosses zero, located by
  re-pricing the profile across a ±25% grid. Above it hedging stabilises; below it
  destabilises. It moves as the book changes; it is not a support line.
- `gamma_peak_strike` — strike carrying the most absolute dollar gamma: densest hedging
  flow, and the better pin candidate than max pain.
- `oi_chg` — OI change vs the previous snapshot. The LEVEL of OI is mostly stale; what got
  OPENED is the news.
- `vol_oi` — today's volume ÷ standing OI. Above 1 = more traded today than the entire
  existing book = new positioning, not churn.
- `oi_notional_musd` — OI × 100 × spot, so a wall on a $5 stock and one on a $500 stock
  are comparable; the raw contract count makes the first look 10× bigger.

**THE GAMMA SIGN IS AN ASSUMPTION, NOT A MEASUREMENT.** Open interest never records who
is long and who is short — every contract has both sides. Dealers-long-calls/short-puts
is a heuristic from typical customer flow and it **inverts** for covered-call ETFs and
heavily overwritten single names, where customers are net call sellers. **Levels are
understated** because the chain is sampled; the profile SHAPE and the flip level survive
sampling better than the magnitude, since gamma concentrates near spot and the sampler is
centred there. Compare a name against its own history, not against other names.

**MAX PAIN demoted to ⚠.** Folk metric, unvalidated here: it assumes every contract is
held to expiry and ignores that OI has two sides, so it treats a strike as pulling spot
when the position may already be hedged or spread off. No forward test of convergence
exists in this project because there is no stored daily-OI history to run one against.
Playbook now stars `gex_regime` / `vol_oi` / `c_dist_pct` and warns `max_pain` /
`mp_dist_pct` / `oi_total`. Nothing on this tab has a forward base rate — it remains a
positioning MAP, now with a regime attached.

### options_wings.json — far-OTM wing pricing (added 2026-08-14)

`pipeline/engine_options_wings.py` → `web/data/options_wings.json`. Full assessment that
motivated it: `OPTIONS_ASSESSMENT.md`.

Everything else on the options tab describes AT-THE-MONEY vol. Nothing priced the trade
actually being put on — a far-OTM call. This does, and it decomposes into the two forces
so they read separately:

```
wing_edge = SHAPE × VOL
```

- `shape_up{15,20,25}` / `shape_dn{...}` — empirical P(TOUCH a barrier z sd away inside
  the near expiry) ÷ driftless-lognormal P(same) = 2·N(−z). The barrier is in sd of the
  vol prevailing **at the time of each observation**, not today's — that normalisation
  strips the vol REGIME and leaves the distribution's SHAPE. Skipping it produces
  nonsense: a naive empirical-vs-implied ratio ranked CFG at 13× purely because its 3y
  window holds the 2023 regional-bank episode while its IV today is 22%.
- `vol_factor` — median realized vol over the option's life ÷ today's `iv30`. <1 = IV
  above subsequent realized = the premium seller's edge (the term SHAPE removes).
- `wing_edge` = `shape_up20 × vol_factor`; `wing_strike_pct` / `wing_strike` put the 2sd
  barrier in today's money so the row names a real strike.
- `wing_sym` — `shape_dn20 ÷ shape_up20`. ~1 = both tails fat (a real distributional
  property); well below 1 = the up-tail is DRIFT, not tails.
- `verdict` — precedence: `deal_pinned` | `untradeable` (liquidity gates: sampled OI <5k
  or ATM spread >12%) | `earnings_inside` | `drift_driven` | `wing_cheap` (≥1.5) |
  `wing_rich` (≤0.8) | `fair` | `no_read`.

**Two exclusions that the pooled statistics cannot catch, both found by inspecting the
top of the ranked list rather than by trusting it:**

`deal_pinned` — a name trading at an announced all-cash takeout price. Caught by AES,
which topped the cheap-wing list at 11.35 with RV20 of 4.2% and a close frozen at
$14.70-14.73. Deal stocks are not diffusions: the forward distribution is a step function
(closes at $X, or breaks and gaps down), the 3y window still holds normal pre-announcement
trading, and a far-OTM call on one is a bet on a topping bid, which no vol model prices.
Detected by recent RV collapsing below 30% of the name's own trailing-year normal AND a
20-day price band under 4% — both conditions, so ordinarily calm stocks are not swept up.
Caught exactly 1 of 139 names, no false positives.

`drift_driven` — `shape_up20 ≥ 1.5` while `shape_dn20 < 1.0`. The POOLED both-wings test
is what establishes fat tails over drift *in aggregate*, and it cannot speak to a single
name. Individually, a fat up-wing with a thin down-wing is not a tail property at all: it
is a stock that trended hard across the window, so upside excursions look fat and downside
ones look thin. AEP (3.61 up / 0.75 down) and RGTI (3.21 / 0.62) both topped the cheap
list on exactly that pattern; buying their calls is a momentum bet in a volatility
costume. Compare ABBV (3.03 / 1.99) — fat on both sides, genuine. Also verified that SHAPE
is NOT an artifact of vol LEVEL: Spearman corr(IV30, shape_up20) = +0.14 and
corr(IV30, shape_dn20) = −0.01, essentially flat across IV quintiles.

**MEASURED 2026-08-14, 139 names with IV, ~16-session horizon, 3y, 100,035 observations
over 742 dates**, CIs moving-block bootstrapped in 21-day blocks and **clustered by date**
(the standard that retired the candle and chartpat tabs — overlapping forward windows on
correlated names are far from independent):

| barrier | lognormal | SHAPE up | SHAPE down |
|---|---|---|---|
| 1.5 sd | 13.36% | 1.41 [1.23, 1.63] | 1.22 [0.97, 1.49] |
| 2.0 sd | 4.55% | **2.07 [1.75, 2.46]** | **1.91 [1.44, 2.46]** |
| 2.5 sd | 1.24% | **3.65 [3.03, 4.40]** | **3.75 [2.74, 4.90]** |

`vol_factor` median 0.84 (p25 0.72, p75 0.97).

**The both-wings test is why this is not just the bull market.** Drift fattens only the
upside; vol-clustering fattens both. At 2.0 and 2.5 sd the wings are statistically
indistinguishable and both CIs exclude 1 → the fat tail is a distributional property, not
2023-26 drift. At 1.5 sd the put wing's CI includes 1 (0.97) and the call wing's does not
— that asymmetry IS the drift, so do not read the 1.5 sd row as a tail statement.

Net at the 2 sd wing: 2.07 × 0.84 ≈ **1.7** — on this sample the fat tail more than paid
for the variance risk premium. First measured support in this project for the far-OTM
call style.

**NOT a P&L backtest.** A touch is not a profit: it ignores premium paid, path, and
whether you'd have sold into the touch. `wing_edge` is a PRICING diagnostic — dear or
cheap vs the tape — never an expected return. One regime (2023-08→2026-08); SHAPE's
regime-normalisation is the defence, not a claim about 2008. Do not size off `wing_edge`
and do not colour-code it as an edge until a P&L audit exists.

### candles.json — candlestick pattern events (agent P1, added 2026-07-15)

**AUDIT VERDICT 2026-07-15 — CONTEXT-ONLY, NO TRADEABLE EDGE.** Full report:
`archive/candle_audit_2026-07-15.md`. All 13 patterns (206k events) were tested against a
matched control: bars passing the SAME prior-move gate, in the same decile of that gate
variable, same trend_ctx × side200 × regime × region, directly standardized to the pattern's
cell mix. Result: edges span −1.9pp to +1.3pp; **0 of 15 tests survive Benjamini-Hochberg**
once CIs are moving-block-bootstrapped by date (21-day blocks). The date-clustering is the
whole ballgame — naive i.i.d. tests would have passed SIX patterns; overlapping 10d windows
across 1,228 names inflate SEs ~1.7× (variance ×2.9, effective N ≈ N/3). hammer (−1.67pp)
and three_white (−1.93pp) lean INVERTED vs matched post-decline bars; harami_bear and
doji-after-a-rise lean correct; none is tradeable, none reliably fadeable. No excursion edge
either (every exp_r within ±0.10 of control). Matched control DOES explain three_black's
apparent inversion (post-decline bars rise 55.0% regardless) but makes hammer look WORSE.
Consequences shipped: tab desc states the verdict, Edge10 is deliberately NOT color-coded
(coloring would imply an edge that does not exist — same reasoning as the retired MA stack
score chip), default sort moved off edge10 → rvol, PLAYBOOK avoid-block lists every pattern.
Do not "restore" the coloring or re-rank on edge10 without a NEW audit that beats this one.
2026-07-18: "Visual pattern guide" panel above the table (customTop, front-end only) — mini
SVG cards for all 13 shapes, hidden behind a ▦ Visuals button next to ⓘ Guide (session-only
toggle, zero space when closed). Cards REPLACE the quick-chips on this tab (noChips): same
faceted live counts, same click-to-filter; copy restates the audit verdict.

Detects 1–3 bar candlestick patterns on daily bars over the FULL history (stats pools) and
emits live rows for patterns whose completion bar is within the last 3 sessions.
**Every displayed probability is a measured pooled base rate — never a textbook claim.**
Patterns (quantitative definitions documented in `method`; textbook prior-move gates apply,
e.g. hammer requires a preceding decline): `hammer, shooting_star, bull_engulf, bear_engulf,
morning_star, evening_star, piercing, dark_cloud, harami_bull, harami_bear, doji,
three_white, three_black`. Doji direction is context-implied (after decline = bull candidate).

Row fields (plus common fields incl. `region`): `pattern`, `dir` ("bull"|"bear"),
`days_ago` (0–2), `trend_ctx` ("pullback"|"extended"|"flat" — prior 10-bar move in ATRs,
≤−2 / ≥+2 / else), `side200` ("above"|"below" 200-SMA), `rvol`, `atr_pct`,
`fib_zone` (which retracement band of the dominant 1y swing the bar printed in, e.g.
"38–50" — CONTEXT ONLY, no odds: fib levels measured no-edge 2026-07-10, say so in method),
`n_own`, `n_pool`, `up10, up20, exp10, exp20, exp_r10`, `base_up10` (symbol's own
unconditional 10d up-rate), `edge10` (up10 − base_up10), `up10_regime`, `regime`,
`pool_scope` ("region"|"global").

Pooling: pattern × side200, hierarchical own → region → global empirical-Bayes blend
exactly like engine_volume.py (region layer needs ≥30 events, else global; never pool
across markets without shrinkage — the Korea lesson). Regime split per build_regime().

### chartpat.json — multi-week chart patterns (agent P2, added 2026-07-15)

**AUDIT VERDICT 2026-07-15 — CONTEXT + TRADE GEOMETRY, NO DIRECTIONAL EDGE.** Full report:
`archive/chartpat_audit_2026-07-15.md`. All 9 patterns (181k instances) tested vs matched
controls (same trigger/stop distances in ATRs, same trend_ctx × side200 × regime × region),
date-clustered (SEs inflate 2.38×, effective N ≈ N/5.7). **0 of 36 tests survive BH.**
- **Brk% and Tgt% are PURE GEOMETRY, not skill.** asc_triangle breaks out 54.0% vs a matched
  control's 54.1% — because its trigger sits as close as its stop (1.27 vs 1.29 ATR). A high
  Tgt% just means a near target. Every pattern lands within ~1pp of its control.
- **The bull-beats-bear gap is equity DRIFT.** double_bottom / double_top have near-identical
  geometry; the control reproduces their 15.7pp gap to 0.1pp. Residual attributable to the
  patterns: +0.49pp, p≈0.8. These patterns are NOT inverted — they are nothing.
- **No R-expectancy edge:** no pattern beats its control, 7 of 9 are worse. Bull patterns'
  positive expectancy (+0.06..+0.20 R) is drift available from any matched bar.
- **Engine is clean:** independent truncation replay re-derived 118,702 instances from bars
  ≤ t with ZERO lookahead. (An earlier build DID leak — a 3×ATR zigzag pivot's existence
  encodes a later 3-ATR reversal, which inside a 3-ATR coil IS the breakout; sym_triangle
  showed an impossible 81% brk%. Fixed via zigzag confirmation bar + ZZ_K 3.0→1.5 → 46.8%.
  Do not raise ZZ_K back.)
- Fixed 2026-07-15: forming rows whose close was ALREADY at/through their own stop (dead on
  arrival, 1.25% of instances) are now dropped.
Consequences shipped: tab desc states the verdict, Brk%/Tgt%/Up10/Exp R are deliberately NOT
color-coded, default sort moved off brk_rate → dist_trigger_atr (proximity to the decision),
PLAYBOOK avoid-block lists every pattern. What the tab IS for: a shortlist of names in a
defined structure plus trigger / stop / measured-move / R:R levels to MANAGE a trade taken
for other reasons. Take direction from Highs & Lows (approach side) or Swing (score).
2026-07-18: "Visual pattern guide" panel above the table (customTop, front-end only) — mini
SVG cards for all 9 structures with the dashed trigger drawn, hidden behind a ▦ Visuals
button next to ⓘ Guide (session-only toggle, zero space when closed). Cards REPLACE the
quick-chips on this tab (noChips): same faceted live counts, same click-to-filter; copy
restates the audit verdict.

ATR-zigzag pivot detection + geometric rules over the FULL history; live rows = patterns
`forming` now or `breakout` within the last 5 sessions. Patterns: `bull_flag, bear_flag,
pennant, asc_triangle, desc_triangle, sym_triangle, cup_handle, double_bottom, double_top`.
Historical instances of the same detector provide the measured stats: `brk_rate` (% of
forming instances that resolved in pattern direction), post-breakout `up10, up20, exp10,
exp20, exp_r10`, and `tgt_rate` (% that hit the measured-move target before the pattern
stop within 40 sessions).

Row fields (plus common fields incl. `region`): `pattern`, `dir`, `status`
("forming"|"breakout"), `start_date`, `days_in_pattern`, `trigger_price` (breakout level),
`stop_price` (pattern invalidation), `target_mm` (measured-move projection),
`target_fib` (1.618 extension of the pattern leg — REFERENCE GEOMETRY ONLY, no odds
attached; fib measured no-edge 2026-07-10, say so in method), `rr`
((target_mm−trigger)/(trigger−stop), pattern-direction signed), `dist_trigger_atr`,
`tightness_atr` (consolidation range in ATRs), `size_atr` (pole height / cup depth),
`vol_dry` (consolidation avg volume / pole avg volume), `rvol`, `n_pool`, `brk_rate`,
`up10, up20, exp10, exp20, exp_r10, tgt_rate`, `up10_regime`, `regime`, `pool_scope`.

Pooling: pattern × region hierarchical (≥30 events per region bucket, else global; EB
toward the pool where a symbol has own instances). Detection sanity bar: per-pattern
historical instance counts printed at run time — a detector firing on >2% of bars or
almost never must be re-tuned before shipping.

Design constraints carried over from the 2026-07-10 levels audit: NO cross-family
confluence scoring (measured anti-predictive), fib shown as geometry only, and both
engines report edge relative to the symbol's own base rate so thin edges are visible
as thin.

## Two-key sorting, every tab (2026-08-02)

`state.sort[tab]` grew from `{key, dir}` to `{key, dir, key2, dir2}`. Every tab gets it
for free because every tab sorts through `sortRowsAndGroups`, which now builds its
comparator once in `sortComparator()` and applies it to flat rows and to grouped tabs
alike (groups are still ordered by their best member value, now on the primary key with
the secondary as tie-break).

- **UI lives in the existing header menu**, not a shift-click: a header click already
  opens the filter/sort menu, so a hidden modifier would be undiscoverable. The menu
  shows `↓ Sort desc / ↑ Sort asc` (primary) and, when a DIFFERENT column holds the
  primary, `↓ Then desc / ↑ Then asc` (secondary) plus a one-line explanation of what
  tie-break actually means. Promoting a column to primary keeps the existing secondary
  unless that column WAS the secondary.
- **Header badges only appear when two keys are live** — `G ▼¹` / `V ▼²`. A single sort
  renders exactly as it always did, so nothing changes for one-key use.
- **Composite scores are now integers** (`q_score`, `v_score`, `g_score`, `qv_score`,
  `garp` — `.round(0)` in `composites()` and emitted via `int_fields`). This is a
  correctness fix for the feature, not cosmetics: the cells render with `fmtNum(v, 0)`
  while the values carried two decimals, so two rows both DISPLAYING "98" sorted as
  though untied and the secondary key looked broken on screen. Displayed value and
  sorted value are now the same number. Exact G ties went from 94% to 100% of names —
  which is the point: a tie-break is only useful where ties exist.
- **Where a secondary earns its keep**: scores, integer percentiles, F score, Read /
  Momentum tier, sector, Basis — columns that repeat. Under a raw price or return it
  does almost nothing, because exact ties barely occur there. The menu says so.
- Known gap: `mom_score` (from `engine_rotation`) still carries one decimal while
  rendering as an integer, so it has the same display-vs-sort mismatch if used as a
  primary key. Fixing it means a rotation re-run; not done here.

### fundamentals.json — US valuation & quality snapshot (added 2026-08-02)
Feeds the **▦ Fundamentals** toggle on the Sector Rotation tab. Written by
`pipeline/fetch_us_fundamentals.py` from ONE TradingView scanner call (~3.9k rows ×
55 columns, ~2.8MB, ~2s, flat-sub — no per-use billing). A second envelope, not part of
`rotation.json`, and fetched by the frontend only when the toggle is first switched on, so
the momentum view's first paint is unchanged. `rows` is keyed by plain ticker and merged
onto the rotation rows client-side.

- **Everything is a within-sector percentile.** Raw fundamental levels do not compare across
  sectors — a 12× utility beside a 40× software name says nothing. Every metric ships as raw
  value + a `*_p` percentile oriented so **100 = most attractive** (valuation and leverage
  percentiles are inverted, so the cheapest / least-levered name in a sector scores 100).
  The table prints the raw number and shades it by the percentile (`heatPct` column option),
  so green means "attractive for its sector" in every column regardless of direction.
  Sectors with **<8** populated names get no percentile at all — ranking three names against
  each other and printing "100" would be a fabricated number.
- **Sector masking is a correctness requirement, not a nicety.** EV multiples, gross/FCF
  margin and net-debt/EBITDA are structurally invalid for Financials and Real Estate — debt
  IS the business, so EV double-counts the balance sheet. Measured on the live tape: gross
  margin is 41% populated in Finance vs 76% overall, EV/EBITDA 39% vs 64%. Those fields are
  NULLED for those two sectors and ROE stands in for ROIC (`ret_basis` records which).
- **Forward P/E is derived, because TradingView serves no such column.** Every candidate
  field name was probed against the live endpoint and returns null; `close ÷
  earnings_per_share_forecast_next_fy` reproduces their screener exactly (ADI 371.86/12.408
  = 29.97). It is the primary earnings multiple here: trailing P/E is populated for 69% of
  the tape vs 93% for consensus EPS, so a trailing-P/E screen silently deletes ~1,000 names
  that lose money today but are profitable on estimates. Same story for net-debt/EBITDA,
  EBIT/EV, FCF conversion and the F-score — all derived, none served.
- **PEG is deliberately absent.** TV's `price_earnings_growth_ttm` is 50% populated and runs
  −253…+399 with σ=17 on this tape (it explodes near zero growth and flips sign on either
  input). Replaced by `garp` = G percentile + V percentile − 100, bounded −100…+100.
- **`f_score` is NOT Piotroski.** TV serves no F-score and several of his nine tests need
  prior-year balance-sheet lines this call does not carry; these are the six that are
  reproducible. Null unless ≥4 tests could be evaluated, so a data-poor name cannot score 0
  and read as junk.
- **`fdiv` (the Read column) is computed client-side at merge**, because it needs
  `mom_score` from `rotation.json`: leading + cheap + accelerating = `backed`; leading +
  priciest decile + decelerating = `crowded`; quality + cheap + NOT moving = `setup`. This
  is the whole point of the toggle — whether momentum is backed by a business or is
  re-rating.
- **Honest limits.** SNAPSHOT ONLY: the scanner serves current values, there is no
  point-in-time fundamentals history, so nothing on this tab can be backtested the way
  edge-lab validated the Highs & Lows rows, and no forward base rate is attached to any
  column. TTM-vs-last-FY (`opm_delta`, `rev_accel`) is the only time dimension one call
  exposes. Of the metrics here only three families have durable out-of-sample support —
  value (FCF yield, EBIT/EV), quality (returns on capital, accruals) and PEAD (`surprise`);
  the rest is screening furniture and the playbook (`PLAYBOOK.rotation_fund`) says so.
- **US only.** Non-US rotation rows keep blanks and the leaderboard says why; the other
  markets have the same per-market scanner endpoints and drop in the same way.
- Runs in the fetch block of `run_all.sh` and `run_close_refresh.sh`, after
  `fetch_us_universe.py` — it joins to that file's GICS-11 buckets (with `universe.csv` as
  fallback, because the scan file dedupes multi-class lines that the rotation tab still
  ranks; without it GOOGL, BRK-B, BF-B and FOXA drop out). Fundamentals move quarterly, so
  it deliberately does NOT ride the 22:30 intraday job. Coverage: 3,432 of 3,442 US rotation
  names (the 10 misses are sub-$300M microcaps below the scan floor).

### ibd.json — Investor's Business Daily email tracker (added 2026-07-19)
Scores every stock named in the forwarded IBD daily emails, forward in time. Source of
truth is the hand-curated `data/ibd_emails.json` (append new emails there, then re-run);
`pipeline/ibd_history.py` keeps `data/ibd_ohlcv.parquet` — an IBKR-sourced store for the
~34 IBD names that sit outside the S&P universe — and `pipeline/engine_ibd.py` scores.
Two frontend tabs read this one file, split on `section`: `bases` (bullish call, scored
long) and `breakdowns` (bearish call, scored short).

**Anchoring (no lookahead):** the email describes the PREVIOUS session (`action_date`),
so `signal_close` is that session's close, but all performance runs from `entry_close` =
the close of the first session ON OR AFTER `email_date` — the first actionable price.
`entry_slip_pct` is the gap between them: how much of the move was already gone.

**Horizon alignment:** the two history sources disagree on which sessions exist (the main
parquet is missing 2026-07-16 for most US names; the IBKR store has it). Horizons are
therefore resolved to DATES on a shared reference calendar (union of all IBD symbols'
sessions) and each symbol read as-of that date, so W1 is the same session on every row.
`stale_bars` counts horizons where an older close had to stand in.

**Tracking ends at W4 (added 2026-07-30).** A call is followed for 20 trading sessions and
the row then FREEZES on the W4 bar: `close/last_date`, `ret_now`, `alpha_now`,
`sec_alpha_now`, `hi_since/lo_since`, `mfe/mae/range`, the MA block, `atr_pct`, the 52-week
fields, `sell_rule_hit`, `state_now` and `verdict` are all computed as of that session and
never move again, so `ret_now == ret_w4` for a settled call. Flagged by
`window_closed` + `window_end_date` (`bars_after_window` counts the sessions ignored since);
envelope carries `tracking_window {sessions, n_closed, n_open}`; the UI marks the row
`fin` beside Last Px and `▪` beside Sess. W1–W4 still resolve against the full series
(`last_avail`), so the freeze never blanks a horizon. Rationale: IBD writes about a
four-week horizon, and re-grading a settled call off next month's price rewrote history on
every nightly run. `ibd_history.py` mirrors this — a symbol whose newest email is
`SETTLED_DAYS` (33) behind its last stored bar is skipped by the nightly IBKR pull (an
explicitly named symbol or `--full` still fetches).

Row fields: identity (`symbol, name, section, email_date, signal_date, subject, note,
pattern, state, stage, days_since, sessions_since`), IBD's printed ratings (`comp, rs,
eps_rating, atr21_pct_ibd, ad_rating`), levels (`buy_point, buy_zone_hi, alt_entry,
vs_bp_pct`), anchoring (`signal_close, entry_date, entry_close, entry_slip_pct,
provisional_entry`), performance (`close, last_date, ret_w1..w4, alpha_w1..w4 (vs SPY),
call_w1..w4, date_w1..w4, ret_now, call_now, alpha_now, spy_ret`), excursions (`hi_since,
lo_since, hi_since_date, lo_since_date, mfe_pct, mae_pct, best_call_pct, worst_call_pct,
range_since_pct`), MAs on the latest bar (`ema8, ema21, sma50, sma100, sma200`, each with
a signed `d_*` distance, plus `ma_above_n, vs_50dma`), context (`atr_pct, rvol_signal,
avg_vol20, avg_val20, hi_52w, off_52w_hi, rng52w_pos`), and IBD-rule outcomes: bases get
`triggered, trigger_date, days_to_trigger, max_gain_from_bp, sell_rule_hit,
in_buy_zone_now`; breakdowns get `reclaimed_entry, recovered_50dma`.

`call_*` and `call_alpha_*` flip sign for breakdowns so POSITIVE ALWAYS MEANS IBD WAS
RIGHT; `ret_*` and `alpha_*` are the raw absolute and raw-vs-SPY numbers and do NOT flip.
Never mix a flipped and an unflipped series in one aggregate — doing so reports the
breakdown section's alpha hit rate upside down. `verdict` ∈ working | failed | no_trigger
(base never closed above its entry, so there was no trade) | too_early | no_data.

Data source: all 60 names AND the SPY benchmark are read from `data/ibd_ohlcv.parquet`
(IBKR, ADJUSTED_LAST, 2y) rather than the main store, so the whole tab sits on one
adjustment basis and one gap-free calendar.

Envelope extras: `scoreboard` (`bases`/`breakdowns`/`all`, each with `n_calls`,
`verdicts`, and per-horizon `w1..w4`/`now` blocks of `n, hit_rate, median, mean, best,
worst, median_alpha, alpha_hit_rate`; bases add `with_buy_point, triggered, trigger_rate,
sell_rule_hit, sell_rule_rate`, breakdowns add `recovered_50dma`), plus `n_emails`,
`email_range`, `missing_history`, `session_gaps`, `curated_at`.

Honesty constraint: this is a SMALL, YOUNG sample — a few dozen calls over four weeks,
with overlapping windows on a common tape. Hit rates must be presented as a first read,
never as a measured edge, and any horizon with n < 10 marked provisional in the UI.

## Per-tab filter memory (2026-08-02)

`state.filters` used to be ONE object shared by every tab, so a selection was destroyed on
every tab switch. The `sector` control shows why: it is a GICS-sector filter on most tabs but
a REGION filter on rotation / macro / fx (`sectorFieldKey`). Picking "United States" on Sector
Rotation and opening Moving Averages hit the sanity check in `renderControls` — "United
States" is not a GICS sector, so it wrote the shared value back to `''` — and returning showed
All regions. `switchTab` did the same to `signal` unconditionally.

Each tab now owns its filter set (`state.tabFilters[tab]`), with `state.filters` **aliased** to
the active tab's entry so every existing `state.filters.x = …` handler keeps working unchanged.

- `defaultFilters(tab)` is the per-tab baseline: `$10M/day` gate + time-aware `defaultWl()`,
  except ★ Watchlist which opens on All markets. This replaces the old `_prevWl` shuffle in
  `switchTab` — and unlike that hack, a market chosen ON the Watchlist tab now sticks.
- `switchTab` parks the outgoing set and swaps in the incoming one. It only does this when the
  tab actually changes: boot calls `switchTab(state.tab)` when there is no URL hash, and that
  call must still fall through to `render()` or the first paint is blank.
- `syncFilterInputs()` repaints search / dir / status / rvol / val. `renderControls` rebuilds
  the sector / signal / stack selects from state every render, but those five are plain inputs
  that were only ever READ — harmless while filters were global, wrong once they are per-tab.
- Persisted to `localStorage['dash-filters']` as `{day, tabs}`. The day stamp exists for `wl`
  alone: `defaultWl()` is deliberately time-aware (India names during NSE hours, S&P 500
  otherwise) and must be re-derived daily, so on a new day the saved `wl` is dropped and every
  other filter restored. Unknown tab keys are dropped on load; a corrupt store is swallowed.
- The single persist point is the END of `renderControls` — that is where the keepSector /
  keepSig / keepStack corrections land, so the validated set is what gets stored.
- **Reset is now per-tab.** Resetting the rotation view no longer wipes the sector set up on
  Swing.

## Scheduled runs: three jobs, three different purposes (2026-08-02)

| SGT | LaunchAgent | Script | What it is for |
|-----|-------------|--------|----------------|
| 06:15 daily | `…dashboard.close` | `run_close_refresh.sh` | **Settled closes, all 7 markets.** No options, no Gateway. |
| 12:00 Mon–Fri | `…dashboard.india` | `run_india_and_notify.sh` | India in-session + India options. |
| 22:30 daily | `…dashboard` | `run_and_notify.sh` | US IBKR options, which must be read IN-SESSION. |

The 06:15 job was added when the universe reached seven markets across six timezones.
There is no shared open, and an intraday snapshot stamped as a DAILY bar is exactly what
the pipeline then has to repair — so "refresh at the close" is the only timing that yields
one consistent snapshot. That window is real and it is narrow:

```
Taiwan  closes 13:30 SGT    India  closes 18:00 SGT
Japan   closes 14:00 SGT    US/CA  close  04:00 SGT (EDT) / 05:00 (EST)
Korea   closes 14:30 SGT    Asia reopens  08:00 SGT
HK      closes 16:00 SGT
```

06:15 SGT sits inside it year-round: >1h after the US/Canada close in both DST regimes
(enough for the TV scanner's 15-min equity delay), ~1h45 before Tokyo reopens. Every bar
it writes is a true settled close.

- **The 22:30 run's US bars are intraday BY DESIGN** — 22:30 SGT is 10:30 ET (summer) /
  9:30 ET (winter), chosen so IBKR option chains are read in-session. Before the 06:15 job,
  those provisional US bars were only repaired by the *next* day's 12:00 India run, so
  **Friday's US/Canada close stayed a mid-session snapshot on the public site all weekend**
  (the India job is Mon–Fri). 06:15 Saturday SGT now settles it.
- **The agent fires daily; the guard decides.** `market_calendar.py --check-us` returns
  true only when TODAY's UTC date is a US session — and 06:15 SGT *is* 22:15 UTC the same
  UTC day, after the US close. That skips Sunday/Monday SGT and US holidays (on which
  nothing new settles that 22:30 has not already captured for Asia). Day logic lives in one
  place, not duplicated into the plist schedule. Verified Mon→Mon: skip, RUN×5, skip, skip.
- It also runs `fetch_indices` → `fetch_us_universe` → `fetch_intl_universe` →
  `seed_history` first, so IPOs and index changes join daily rather than only at 22:30.

## Asia coverage: the whole listed tape (2026-08-02)

`pipeline/fetch_asia_universe.py` does for Japan / Korea / Hong Kong / Taiwan what
`fetch_us_universe.py` did for the US. Those four were tracked only through their headline
index — Nikkei 225 (223 names), KOSPI 200 (205), Hang Seng (87), Taiwan 50 (51), 566 in total —
so their rotation medians and breadth were index statistics, and every company outside the
index was invisible on every tab. Now **3,471 names**: Japan 1,394, Korea 478, Hong Kong 921,
Taiwan 678 (+2,910 net new rows).

- **The cap floor is converted per market.** TradingView reports `market_cap_basic` in the
  LISTING currency, so a shared `300e6` literal would mean $2M in Tokyo, $210k in Seoul and
  $38M in Hong Kong. The floor goes through `common.usd_divisor()` — the same latest-FX path
  the $10M/day gate uses — so all five markets are cut at the same real size. This is the one
  thing to re-check if the numbers ever look lopsided between markets.
- **Per-market filter rules differ, and the differences are load-bearing:**
  - *Japan* — `exchange == TSE`. Nagoya/Fukuoka/Sapporo list duplicates of TSE names (TSE:8306
    and NAG:8306 are the same bank); keeping both double-counts them in every sector median.
  - *Korea* — `is_primary` REQUIRED. Korea's non-primary lines are preferred shares (005935
    Samsung pfd, 005387 Hyundai pfd) and TV gives them the PARENT's market cap, so they clear
    the floor and duplicate their own common line near the top of the leaderboard. 64 dropped.
  - *Hong Kong* — `is_primary` must **NOT** be required. HK's non-primary lines are the
    H-shares of mainland companies plus HSBC: HKEX:5 (HSBC), 1398 (ICBC), 9988 (Alibaba),
    3750 (CATL), 939, 3988. Requiring primary would drop most of the Hang Seng. Duplicates are
    excluded on currency instead — the RMB dual-counter lines (HKEX:80700 vs HKEX:700) quote
    in CNY, so `currency == HKD` keeps exactly one counter. 25 dropped.
  - *Taiwan* — `is_primary` required (2 fail). TWSE → `.TW`, TPEX → `.TWO` off the exchange
    field, so the suffix is exact.
- **Korea suffix caveat (cosmetic).** TradingView exposes no KOSPI/KOSDAQ sub-market anywhere
  in the scanner (`submarket` blank, `listed_exchange` null, `exchange` = "KRX" for both), so a
  newly added KOSDAQ name is written `.KS`. Nothing downstream cares: `tv_map` maps both `.KS`
  and `.KQ` to `KRX:<code>`, `common._VAL_CCY` maps both to KRW, every `region_of()` maps both
  to Korea, and `make_watchlists` already swaps between them. Codes already in the store keep
  their existing suffix (`korea_known_codes()`), so no duplicate row can be created — verified:
  561 of the 566 pre-existing Asian rows were matched by the scan, 0 duplicated.
- Symbol forms verified round-trip against existing store keys: `0005.HK`, `0700.HK`,
  `9988.HK`, `005930.KS`, `7203.T`, `2330.TW`. HK codes are zero-padded to 4 digits because
  `tv_map` does `HKEX:{int(code)}`.

**Options gate widened to all regions at the same time.** `engine_options_ibkr.options_universe()`
now gates the WHOLE engine (not just the US chain walk) to real index membership — every list in
`asia_indices.json` except the broad `*_Listed` / `US_ADR` keys — plus watchlist names. Without
it, phase 1 emits an OHLCV row per panel symbol and `options.json` would have gone from ~1,700
rows to ~8,000, the extra ~6,300 carrying nothing but realized vol. Measured after both
expansions: 1,719 symbols (US 629 · India 524 · Japan 223 · Korea 205 · HK 87 · Taiwan 51) —
the pre-expansion split exactly, plus 15 index members that the stale `universe.csv` had missed.

## US coverage: the whole listed tape (2026-08-02)

The US slice used to be an INDEX universe — S&P 500 + Nasdaq 100 + Dow 30 + the owner's
watchlists, 614 names — which meant the Sector Rotation tab's "market" numbers (sector
medians, breadth, adv/dec, RS-vs-market) were S&P statistics wearing a market label, and
whole classes of company were simply absent from the read. Now `pipeline/fetch_us_universe.py`
pulls the full tape from TradingView's `america` scanner in two calls:

- **primary listings** — `type=stock, is_primary`, market cap ≥ $300M, on NYSE / NASDAQ /
  AMEX / CBOE → ~3,025 names. This is what was missing for anything that never joined an
  index: RKLB ($39bn), ASTS, LUNR, IONQ, CRWV and ~2,400 others.
- **depositary receipts** — `type=dr`, same cap floor and exchanges → ~271 ADRs, so foreign
  majors that trade in New York (HSBC, TSM, ASML, ARM, SONY, BABA, SAP, NVO) sit in the US
  sector bands next to their domestic peers instead of only in their home market's section.

Decisions of record:
- **OTC excluded.** 1,076 of the 1,347 ADRs and 71 of the primary lines are pink-sheet
  quotes with no maintainable bar data. This does NOT cost SK hynix: it has a sponsored
  NASDAQ ADR, **SKHY** (~$875bn, ~$6bn/day), which is in — it is simply a very new listing,
  which is what forced the `MIN_BARS` change below. Its Korean line 000660.KS stays tracked
  in the Korea section, so the same company appears once per market, as intended.
- **`engine_rotation.MIN_BARS` cut from 64 to 15 sessions.** The old floor was 3M+1, which
  hid every recent listing for its entire first quarter — and the two biggest names this
  expansion adds are both new listings: **SpaceX** (`NASDAQ:SPCX`, listed 2026-06-12,
  ~$1.44tn, ~$9bn/day, 34 bars) and **SK hynix's ADR** (`NASDAQ:SKHY`, ~$8.6bn/day, 16
  bars). At the old floor the largest company on the US tape stayed out of the rotation read
  until October. 15 is the genuine floor — the shortest window the tab prices (3W) and the
  minimum ATR(14) needs. Short-history names carry null 3M/6M/1Y and therefore a null Mom
  Score (the blend needs all three); `median` skips nulls, so they join the 1W/2W/3W sector
  medians — where a newly listed megacap belongs — without touching the long-horizon ones.
  Their 52w range position is necessarily degenerate and reads as a near-extreme.
- **Vendor classification is taken as-is.** TradingView files SPCX under Specialty
  Telecommunications → GICS Communication Services (the Starlink revenue base) rather than
  with the launch names in Industrials / Aerospace & Defense. Defensible either way, and
  hand-overriding single tickers is how a taxonomy rots: `INDUSTRY_GICS` is edited, never
  individual symbols.
- **$300M cap floor, no liquidity floor at ingest.** The UI's $10M/day gate is the right
  place to hide untradeable names — the ENGINE should still count them, because breadth and
  sector medians are supposed to describe the market, not the tradeable slice of it.
- **Closed-end funds and unit trusts dropped** (TV industry `Investment Trusts/Mutual Funds`,
  31 names): they are not operating companies and would distort Financials / Real Estate.
- **GICS-11 assigned BY INDUSTRY, not by TV's coarse sector** (`INDUSTRY_GICS`, same pattern
  as `engine_rotation.INDIA_BY_INDUSTRY`). TV's "Electronic Technology" holds both
  Semiconductors and Aerospace & Defense; its "Finance" holds REITs. Mapping off the coarse
  sector would have filed Rocket Lab under Information Technology and every REIT under
  Financials.
- **Existing universe.csv rows are never rewritten** — only appended to. The pre-existing
  GICS sectors came from a cleaner source and must not be clobbered by TV taxonomy.
- **Options are pinned to the old set.** `engine_options_ibkr.options_universe()` gates the
  US chain walk to index members + watchlist names (the same ~614). One pass over those
  already costs 8–13h on the Gateway; 3,340 would not finish inside a day, and the extra
  names mostly have no liquid options. Every other engine sees the full universe.

`pipeline/seed_history.py` backfills ~10y of daily bars for any universe row the parquet
does not carry, over the same anonymous TV chart websocket as `tv_ws_history`. It commits in
chunks, so the parquet IS the checkpoint and a re-run resumes exactly where it stopped. Both
scripts are in `run_all.sh` (after `fetch_indices.py`, which rewrites `asia_indices.json` and
would otherwise drop the `US_Listed` / `US_ADR` keys), so new listings and IPOs join
automatically. Bars are split-adjusted, not dividend-adjusted — the same seam
`fetch_today_tv.py` already documents.

## India coverage (2026-07-21)

Universe extended with the full **Nifty 500** (= Nifty 50 + Next 50 + Midcap 150 +
Smallcap 250 exactly) plus liquid NSE index/sector/commodity ETFs (WL_12_India_ETFs.txt).
Decisions of record:
- **Smallcap 250 included**: completes the Nifty 500; the F&O and liquidity gates do the
  filtering, membership should not.
- **BSE not tracked as a venue**: NSE carries ~93% of cash volume and ~100% of F&O; BSE-only
  listings are microcaps. SENSEX is tracked as an index level on Macro. BSE-listed duplicates
  of NSE names are deliberately absent.
- Constituents: TradingView india scanner symbolsets (SYML:NSE;NIFTY / NIFTYJR /
  NIFTYMIDCAP150 / NIFTYSMLCAP250) in `fetch_indices.py` → `asia_indices.json` keys
  `Nifty_50 / Nifty_Next_50 / Nifty_Midcap_150 / Nifty_Smallcap_250` (frontend indices
  dropdown picks them up automatically).
- History: TV chart-websocket seeder `pipeline/tv_ws_history.py` (anonymous, ~2,600 daily
  bars, split-adjusted / dividend-raw — same basis as the nightly TV patcher). The old 44
  India names were RESEEDED onto this basis (their Yahoo history was div-adjusted; mixing
  bases within a symbol creates phantom drift at the seam).
- TV symbol quirk: NSE codes may contain `&` or `-` (M&M, BAJAJ-AUTO); TV tickers encode
  both as `_`. `fetch_indices._tv_india_members` and the seeder disambiguate by probing
  both variants against the scanner; `tv_map.candidates` probes the underscore variant too.
- Macro tab: `India Index` block (Nifty 50 / Next 50 / Mid150 / Small250 / 500, Bank Nifty,
  Sensex, India VIX) + `India Sector` block (12 NSE sector indices) + 3 India regime ratios
  (MID150/NIFTY, SML250/NIFTY, BANKNIFTY/NIFTY). These series are keyed by TV ticker in
  `macro_series.parquet`; their leading edge comes ONLY from
  `tv_ws_history.py --patch-india-macro` in run_all.sh (the scanner API does not serve most
  NSE sector indices), so they are deliberately NOT in engine_macro's TV_MAP.
- NSE equity data on TV is **streaming real-time** to anonymous sessions; SENSEX is 15-min
  delayed.
- **Two scheduled runs** (2026-07-21): the 22:30 SGT nightly (run_all.sh — unchanged, plus
  engine_options_india on FRIDAYS or when its JSON is missing) and an India morning run
  (run_india_morning.sh, LaunchAgent com.digant.sp500dashboard.india, 12:15 SGT = 09:45 IST
  Mon–Fri): bars for the whole universe (also repairs prior-day US rows to settled closes),
  India macro websocket patch, FX + macro (with MACRO_TV_SKIP_CLASSES guarding pre-open US
  stamps), the six scanner engines, sparks. No IBKR/options/IBD in the morning run.

## Frontend (agent F)

Static, vanilla JS + CSS, no build step, `python3 -m http.server` friendly. Fetches
`./data/*.json`. Look/feel mirrors the NSE screenshots: light theme, blue accent (#2962ff-ish),
compact data-dense tables.

- Top nav grid: **Trend & Levels** (Moving Averages, EMA 8/21, Fibonacci, Highs & Lows,
  Confluence) · **Swing Entry** (Swing Scanner) · **Options** (Options Scanner).
- Under it: description paragraph + scan line (`N symbols · as_of · computed <date>`), both
  from the JSON envelope.
- Controls: text search (symbol/name), sector dropdown, signal/side dropdown, min-RVOL and
  min-liquidity selects, sort by clicking any column header (default sort = the tab's
  headline odds column, desc). A simple "Conditions" AND-row builder (column, operator,
  value) is nice-to-have — implement last.
- Table: sticky header, ⓘ tooltip per column (title attr fine), green/red signal coloring
  (bull/bear), grouped rows per symbol where a symbol has multiple signals (like the
  screenshots), thousands separators, page footer = `method` text.
- Multi-signal symbols: first row carries name/close, continuation rows indent.
- Handle missing JSON files gracefully (tab shows "engine not run yet").

## Verification (every agent)

Run your engine end-to-end, print row count + 3 sample rows + sanity checks (odds within
[0,100], no NaN leakage into JSON, pool sizes reported). An engine that has never run
successfully is not done.

## Home tab (front-end only, added 2026-07-18)

`#home` (default landing tab, nav group ⓪) — daily-brief card grid rendered client-side
from the SAME envelopes the tabs load (no new pipeline output; visiting Home warms every
tab's cache). Everything is liquidity-gated at the $10M/day default. The header carries a
universe selector (same lists/indices/countries as the tabs' watchlist dropdown, shared
option builder wlOptionsHtml) with its OWN state: defaults to All markets, persisted in
localStorage (dash-home-wl), never touches the tabs' filter. It gates every stock card and
the live-signals counts; macro cards are exempt, and the MA +new/−expired delta only shows
unfiltered (the engine computes it over the whole signal set). Cards, in order:
levels in play (Break10 model, low-test = breakdown warning), top swing setups (score +
decile up10), structures (trade geometry only, audit caveat), fresh climaxes (Base Up20
region-pooled), fresh 8×21 EMA crosses (descriptor-only caveat), options vol extremes
(straddle edge / VRP, ⚠ earnings-inside), most-stretched macro (z90), and LAST a
cross-scanner overlap card (count of families firing per name, ≥3 to list) that is a
NAVIGATION AID ONLY — no odds, deliberately unranked framing, tooltip cites the retired
engine_confluence verdict (2+ families resolved WORSE than one, 49.1% vs 54.0% up10;
do not promote it into a quality ranking). Plus the regime strip (reuses macroTopHtml)
and a live-signals count strip (chips jump to tabs). Card ⓘ tooltips restate each tab's
audit verdict — the brief must not re-import edge claims the tabs debunk. No Top Movers /
index-membership cards: the envelopes store no per-symbol daily change or membership
history (would need a pipeline change).

## Chrome density (front-end only, 2026-07-18)

Goal: the top of every tab is chrome, the rest is data. Layout is THREE slim rows —
nav / controls / playbook+scan-line — then the table fills the viewport.
- Nav group labels are the circled step number only (⓪–⑦); the step name lives in the
  `title`. Keeps all 13 tabs on one row at ~1900px.
- The Table/Briefing view toggle sits inline in the controls row (after ⚙ Columns), not on
  its own line.
- The scan line (row counts / as-of / signal delta) rides at the right of the playbook
  strip via `margin-left:auto`, not its own row.
- `.regime-strip` note flows inline (no `flex-basis:100%`) so the strip is one line.

**Structural constraint — do not regress:** `#scan-line` is a PERMANENT node in
index.html, a sibling of `#pb-body` inside `#playbook`. renderPlaybook writes only to
`#pb-body`. Never move `#scan-line` with appendChild into a container whose innerHTML is
reassigned: innerHTML DESTROYS the node, so the next render gets null and throws, aborting
render() before the table draws (symptom: a tab stuck on "Loading…" with its controls and
playbook rendered — caught in verification 2026-07-18).

## Briefing view (✦), 2026-07-20

Replaced the generic metric scatter that used to sit behind the ✦ toggle. The scatter
was one visualization shared by all twelve scanner tabs: it required you to choose two
metrics before it said anything, it plotted `avoid` columns (the ones this project's own
backtests killed) exactly as readily as `use` columns, and at 6,090 MA rows it drew a
blob. It stayed unused because nothing about it was actionable.

**Files.** `web/briefing.js` = shared component library (bfHead / bfVerdict / bfSection /
bfCard / bfCards / bfMatrix / bfHist / bfSpark / bfRankBars + bfCountBy / bfMean /
bfMedian / bfTop / bfLiquid / bfBySymbol / bfEarn). `web/bf_tabs.js` = the per-tab
renderers. Both load BEFORE app.js; they call app.js helpers (esc, fmtNum, tvUrl,
heatStyle …) at render time, so load order costs nothing.

**Contract.** `window.BRIEFINGS[tab] = { views: [{id, label, tip, html(ctx)}] }` where
`ctx = {env, rows, all, tabCfg, tab}` (`rows` = post-filter, `all` = pre-filter). Each
`html` returns an HTML string. `renderBriefing` in app.js builds the segmented control,
appends `SCATTER_VIEW` to every tab as the escape hatch, and wraps the call in try/catch
so one broken renderer degrades to a visible message instead of killing the tab.

**Shape of every briefing:** dense stat header → ONE computed verdict sentence → ranked
setup cards (click through to TradingView) → honesty note.

**The ranking rule — do not regress.** Shortlists rank ONLY on each tab's PLAYBOOK `use`
columns. Where the edge-lab work found nothing, the tab SAYS so rather than implying an
edge: candles and chartpat lead with "no pattern beats its matched control", swing labels
its score an organizing heuristic that failed out-of-sample, macro/fx/oi state they are
context boards with no forward base rate. Volume ranks on region base rate × tier ×
recency × close strength and de-ranks Korea (47.3% up-20d, net bearish) rather than
hiding it. A briefing that launders a dead signal into a confident-looking top-10 is
worse than no briefing.

**Gotchas found while building.**
- `straddle_edge = emp_move ÷ exp_move`, so **>1 = options UNDERPRICED the move
  (cheap → long premium)**, <1 = rich → sell premium. The pipeline's `long_premium` rule
  requires `>1.05`. Easy to invert; inverting it tells you to sell what is cheap.
- Colour = direction, not goodness. The macro class matrix marks `Volatility ↓` because a
  green (rising) vol complex is risk-OFF.
- FX rows key on `pair`, not `symbol`, and carry no `avg_val20` / `days_to_earnings` — so
  no `bfLiquid` / `bfEarn` there.
- Most option-chain fields are null for much of the universe; the RV block is always
  present. Renderers must never emit NaN/null/undefined.

## ▦ Metrics: two faces, and the Options Thesis de-duplication (2026-08-15)

Two changes to the three list tabs (Daily Picks, Options Picks, Paper Trades) and the
Options Picks Thesis view. Both are front-end only — no engine or JSON schema changed.

**1. Options Thesis stopped reprinting the trade spec.** `opicksThesisCols()` used to open
with the full `opicksBase()` — Structure, Expiry, Debit/Credit, Px Src — plus Px @ call,
all of which are byte-identical columns in the ▦ Track view. The first screenful of the
Thesis view was therefore a copy of the view you had just switched away from, and the
reasoning you switched *for* began off the right edge. The anchor is now Symbol / Name /
Sector / Called / Strategy only, the same "a row must still say what it is" rule
`opicksAnchorCols()` already followed for the Metrics view.

Seven fields the engine had always written but never displayed were added in the freed
width, all frozen at pick time like everything else in that view:

| Column | Field | Why it earns a column |
|---|---|---|
| IV rank | `iv_rank` | Disagrees with IV %ile exactly when the year held one spike — a wide gap means an outlier is doing the work |
| IV30 | `iv30` | The absolute vol level the percentile is only a rank of; a bottom decile at 25 vol and at 95 vol are the same signal and different premiums |
| Str edge | `straddle_edge` | Second opinion on the vol call — VRP compares implied to realized vol, this compares realized *travel* to price paid |
| Typical | `emp_move_mean` | The denominator of BE / typical, so a 1.05 on a 4%-mover and on an 18%-mover stop looking alike |
| Call wing | `call_wing` | Cited in every generated thesis string since the engine shipped; had no column. Read against `wing_edge` as a skew |
| γ peak | `gamma_peak_strike` | The reason a strike sits where it does rather than on its delta target (strikes snap to it) |
| Chain OI / Spread | `oi_total`, `atm_spread_pct` | Whether the structure is tradeable at all. A 15% ATM spread eats an entire edge measured in single vol points |

Breakevens now carry the % distance from the pick-date close in their tooltip, which is
what Px @ call was actually being kept for.

**2. ▦ Metrics split into ▦ Performance and ▦ Fundamentals.** One view could not answer
both "what has this stock been doing" and "is there a business under it" without a
45-column row. The new `f-wlfund` button appears only while ▦ Metrics is on and swaps the
face, exactly as ▦ Fundamentals does on Sector Rotation. Persisted as `dash-wlfund`.

- **Performance** — the Sector Rotation performance block folded in per symbol: `r_1w`,
  `r_2w`, `r_3w`, `r_1m`, `r_3m`, `rs_sec_1m`, `rs_reg_3m`, `vs50d`, `from_52w_high`,
  `rng52w_pos`, `atr_pct`, `avg_val20`, plus the existing Mom / Accel, the technical reads
  and the options-vol reads. Covers all seven markets.
- **Fundamentals** — `fundamentals.json` folded in per symbol: the `fdiv` Read verdict
  (recomputed here through the same `fundVerdict()` because it needs momentum from
  rotation *and* value/growth from fundamentals), Q / V / G / GARP, Fwd P/E, P/E, FCF Yld,
  Rev G, Rev Acc, EPS G, Op Mgn, Mgn Δ, Return, FCF Conv, Surprise, F, ND/EBITDA, Mkt Cap.
  US-only, because that snapshot is US-only; India rows read blank, never zero.

Every field is `m_`-prefixed, including the `_p` percentile fields that drive `heatPct`
shading — the host rows already use `pe`, `rr`, `close` and `strategy` for their own
meanings and an unprefixed merge would silently overwrite them.

**Three columns were cut**, each because this project's own testing found nothing behind
it: swing **Score** (decile spread sign-flipped across the 2016-22/23-26 split),
chart **Pattern** (0 of 36 tests beat matched controls), **Candle** (0 of 15 survived
Benjamini-Hochberg). **Level and Approach were kept** — they are the only signal family
here that survived out-of-sample validation — but merged into one column: the chip shows
the level, an arrow for the side price came from, and the derived test/mom verdict, since
`approach` is stored raw as `below`/`above` and means opposite things at a high and a low.

`fundamentals.json` is fetched on demand by `loadFundamentals()` when the Fund face is
first opened, so a list's first paint never pays for it. Toggling either face resets the
tab's sort to its `defaultSort` (the faces share no columns, so a carried key would fall
back to column 0). Two pre-existing bugs fixed in passing: the ▦ Thesis sort reset only
ever covered `picks`, never `opicks`; and ▦ Thesis stayed lit while ▦ Metrics was on
despite being inert (the columns getter checks `wlExtra` first) — it is now hidden there.

## ▦ Metrics on every per-symbol tab (2026-08-15, same day, follow-up)

The two faces were extended from the three list tabs to every per-symbol scanner:
`ma, highlow, swing, volume, candles, chartpat, options, oi, ibd_bases, ibd_breaks, gap`.
The motivating case: filter IBD Bases or Volume Climax down to nine names, then ask what
those nine companies have been doing and whether there is a business under them.

NOT extended to `home` / `macro` / `fx` (no equity rows to join), `ibd_summary` (cohort
statistics, not symbols), or `rotation` — the tab these columns were lifted from, which
carries its own ▦ Fundamentals face already.

**Implementation: one property redefinition, not nine edited tabs.** All 20 consumers of
`tabCfg.columns` read that single property, so a loop after the TABS literal replaces it
with a getter and preserves the tab's own array behind `_ownColsFn`. `_ownColsFn` is a
FUNCTION, not a captured value, because `gap` already defines `columns` as a getter that
rebuilds per call and snapshotting it would freeze it. `col(tab, key)` — which borrows
column definitions across tabs — was repointed at `_ownColsFn` for the same reason it
must never see the metric view: every borrow would otherwise return undefined while the
toggle is on.

**Anchors are derived, not tabulated.** Each tab already declares what it is about twice:
`signalField` (what its chip filter groups on) and `defaultSort.key` (what it ranks by).
`ownAnchorCols()` pulls those two from the tab's own definitions, so a tab cannot be added
to the metric list with an anchor key that does not exist. Results: ma → Side + Hold 10d,
swing → Setup + Score, highlow → Level + Break 10d, volume → Tier + Days Ago, candles →
Pattern + RVOL, chartpat → Pattern + Dist→Trig, options → Strategy + Edge, oi → Book +
OI Total, gap → Read + Gap (ATR), ibd_* → Verdict + Email.

**Sources are per face now.** Loading all ten for either face cost 54 MB a session and
most of it was never read. `candles.json` + `chartpat.json` (1.9 MB) became dead load the
moment the Candle and Pattern columns were cut. The Fundamentals face reads exactly two
files — `rotation` (the Read verdict needs momentum) and `fundamentals` — where it had
been pulling seven more to render columns it does not have.

| Face | Sources | Payload |
|---|---|---|
| Fundamentals | rotation, fundamentals | **7.8 MB** (was 54) |
| Performance | ma, swing, volume, oi, options, highlow, rotation | **49.8 MB** |

**The heavy pair became opt-in rather than dropped.** `ma.json` (19 MB) and `volume.json`
(19.8 MB) were 39 MB of Performance's 47 and supply three columns between them — MA,
MA Dist, Climax. Deleting the columns to avoid the cost throws away data in use; paying
39 MB for three columns is a bad default on a phone. So neither: they are fetched only
when one of two things is true, and the columns always remain in the view.

| Situation | ma/volume fetched? | Payload |
|---|---|---|
| Performance on a light tab (IBD, Gap, Highs & Lows…) | no | **11 MB** |
| Performance on the Moving Averages tab | ma only — it IS the tab's own file | 29.8 MB |
| Performance on Volume Climax | volume only — same reason | ~30 MB |
| ⤓ MA + Climax pressed (persisted as `dash-wlheavy`) | both | 49.8 MB |

When a source is absent the three cells print a muted **`·`**, never the `—` that means
"this name has no reading", with a tooltip naming the missing file. A blank that silently
means "we did not fetch it" is exactly the class of quiet lie the rest of this dashboard
is built to avoid — the same reason `days_to_earnings` shows `—` for unknown rather than
0, and the same reason the paper book keeps its losers. `wlMetricsBySymbol()` tolerates an absent source and
emits nulls, so a face never renders a column it did not pay for.

## MA column bug + per-tier climax ages (2026-08-15)

**The MA column read "SMA200" on every row. That was a bug, not a preference.**
`wlBetterMaRow(a, b)` returns the winning ROW — that is the contract `wlBuildRows()` uses
(`maBy.set(sym, g ? wlBetterMaRow(g, r) : r)`). But `wlMetricsBySymbol()` passed it to its
`pick()` helper, whose comparator must return a BOOLEAN ("keep cand"). A row object is
always truthy, so every symbol kept the LAST `ma.json` row it saw — and the engine writes
each symbol's five rows in the order EMA8, EMA21, EMA50, SMA100, **SMA200**. Every line
therefore reported the 200-day SMA and its distance, on all fourteen metric tabs.

Fixed by adapting the shared rule to a boolean rather than duplicating it:
`pick(get('ma'), (cand, cur) => wlBetterMaRow(cur, cand) === cand)`. Argument order gives
first-wins on ties, so the result is deterministic.

The MA universe never needed changing — the engine already emits exactly EMA 8/21/50 and
SMA 100/200 per symbol. `wlBetterMaRow` gained one tiebreak: where two MAs sit within
0.1 ATR of price (the same event, effectively), the FASTER MA wins, because an 8-EMA touch
and a 200-SMA touch are different readings and reporting the slow one for a name pinned to
its 8 is the less useful of the two. Verified against raw rows: SHC → EMA8 (0.25, nearest,
no live test), AMZN → EMA21 (0.31 beats EMA8's −0.54), YOU → SMA200 (correct: it is the
only row carrying `side: support`, testing at −0.05 ATR).

**Climax gained per-tier ages.** `volume.json` holds one row per climax EVENT, so a symbol
carries many across the three nested tiers — HVQ (highest volume of the quarter), HVY (of
the year), HVE (ever). The merge was collapsing that to a single freshest row, discarding
the question worth asking: when did this name last print each KIND of climax. It now keeps
the freshest of every tier and exposes them as three sortable columns — **HVQ d / HVY d /
HVE d** — while the Climax chip itself shows the freshest tier with its age inline
(`HVY 33d`), colour-coded by rarity (HVE red, HVY amber, HVQ grey), with all three ages in
the tooltip. A blank HVE is normal — most names have never printed one in range.

## Metrics view: one row per symbol, and one setup palette (2026-08-15)

**Rows repeated down the block.** Six tabs emit several rows per symbol — Moving Averages
one per MA (five), Volume Climax one per climax EVENT, Highs & Lows one per level, Candles
and Chart Patterns one per pattern, OI one per expiry. In each tab's OWN view those rows
are distinct readings and belong. In ▦ Metrics every column but the anchor is a per-SYMBOL
join, so COHR printed seven identical lines and XYL five.

`dedupeSymbols()` collapses to one row per symbol, applied AFTER `sortRowsAndGroups()` so
the survivor is whichever row the CURRENT sort ranks highest — sort Moving Averages by
Hold 10d and each name is represented by its best-holding MA row. Grouped tabs take
`g.slice(0, 1)` since a group is already one symbol. The scan line switches wording with
it: counting "rows" when there is exactly one per name would be a lie, so it reads
`237 of 502 symbols (one row per name in ▦ Metrics — this tab's own view has 2,048 rows,
several per symbol)`. Toggling ▦ Metrics off restores the multi-row view untouched
(verified: 1,003 filtered rows / 86 symbols on screen vs 237 / 237).

**Setup printed twice on Swing Scanner.** The derived anchor for that tab IS `setup`, and
the metric view carries its own `m_setup` — same tag, same row, twice. `wlMetricView()`
now drops any metric column whose LABEL the anchor already shows; the anchor's copy wins
because it is the tab's own column, carrying the tab's own tooltip and header filter.

**Setup is coloured everywhere now.** The palette was an inline map inside the Swing tab's
own column definition, so every other surface that showed the tag — Daily Picks thesis,
the whole ▦ Metrics view — rendered it flat grey and the four setups were
indistinguishable. Extracted to a shared `SETUP_CHIP` / `setupChip()`: green =
breakout_ready (pressing highs), blue = pullback_buy (dip in a leader), amber =
coiled_base, red = oversold_reversal (washout in a name still in a long uptrend). Colour
means the same thing on every tab or it is worse than no colour at all.

## Heavy sources load themselves; prose goes two-tier (2026-08-15)

**The ⤓ MA + Climax button is gone.** It worked — clicking it did turn the muted `·` into
EMA8 / HVY 65d — but it was the wrong control. On Moving Averages and Volume Climax the
file is already loaded, so the button looked inert exactly where a user would first try
it; everywhere else it asked you to request data you had already requested by opening the
view. `ma.json` + `volume.json` are now fetched in the BACKGROUND after first paint: the
table appears on the light 11 MB set and the three cells fill themselves in. Measured
locally, light sources complete at ~67 ms and the heavy pair at ~320 ms; on a real
connection the gap is the whole point. `state.wlHeavy` and `dash-wlheavy` are retired.

**Prose is layered, not deleted.** 584 column tips and 19 tab descriptions had reached
~110k characters, with one tooltip at 6,082 — not a tooltip, an essay you cannot dismiss.
But that text is *why* this dashboard is trustworthy: it is where every "+2.57 vol points
[+1.54, +4.50]" and every "0 of 36 tests beat matched controls" lives. Deleting it would
buy a tidy hover with the platform's credibility.

`tipSplit()` cuts each string at the last real sentence boundary inside ~230 characters:

| | before | after |
|---|---|---|
| longest column tip | 1,295 | **287** |
| average column tip | 176 | **134** |
| Sector Rotation desc | 4,256 | **224** |
| Options Picks desc | 2,102 | **139** |
| Daily Picks desc | 1,514 | **109** |

The hover shows the lead plus `› full detail in ⓘ Guide`. The Guide shows the lead inline
with the remainder folded into a per-entry `<details>` "MORE" chip, so a guide page is one
readable line per column until you ask for the evidence. Applied at RENDER time rather
than by rewriting 584 strings: the lead sentences were already written as definitions, the
evidence stays attached to the column it belongs to, and there is no second copy of the
text to drift out of sync. The guide's desc is a `<div>`, not a `<p>` — a `<p>` auto-closes
on block content and was hoisting the `<details>` out of itself.

## ✓ Shortlist — a scratch mark for cross-face comparison (2026-08-15)

**The workflow it fixes:** screen a sector on ▦ Fundamentals, like six names on Rev Acc
and EPS G, switch to ▦ Performance — and carry six tickers in your head.

**Why not the star.** ☆ IS the paper-trade action since 2026-08-15: marking six names to
compare them would open six real positions and score them forward forever, polluting the
track record the star exists to keep honest. A shortlist needs to be free of consequence,
so it is a separate mark.

**What it is.** ＋ in every Symbol cell, ✓ when set, click to drop. It writes nothing but
a list of tickers to `localStorage['dash-shortlist']`. The mark is not the useful part —
the FILTER is: `✓ Shortlist (6)` in the toolbar collapses any tab to just those names, on
either metrics face, on every tab, surviving reloads and tab switches. `✕` clears it.

It reuses the call site of the retired ⊕ (paper-trade-from-any-tab, removed the same day),
so every Symbol cell on every tab already had somewhere to put it — no column definitions
were touched. `SHORT_TABS` gates the control to tabs whose rows are equities with a
`symbol`; FX is pairs, macro is series, home and ibd_summary have no row set of their own.

`syncShortBtns()` is deliberately outside `renderControls()`: clicking a ＋ must update the
count without a full re-render, and `renderControls` needs the row set, which marks do not
change. While the filter is ON, dropping a name re-renders so its row leaves immediately.

Verified end to end: marked 4 names on Volume Climax / Fundamentals → filtered to 4 rows →
switched to Performance (same 4, now with returns) → switched to Moving Averages (same 4)
→ cleared, 237 rows restored.

**One bug caught in review:** the mark's colours were hard-coded to a light-mode grey
(`#ccd2da`), which on the dark theme rendered the UNSET ＋ nearly white — louder than the
SET ✓ — i.e. exactly backwards. Both now come from `--muted` / `--bull`, the same
theme-flipping variables `.wl-star` uses.

## Data freshness: ageing every tab against the newest session (2026-08-18)

**The failure this fixes.** Options Picks sat at `as_of 2026-08-14` for four days while
every other tab was on `2026-08-18`, and nothing on the page said so. The scan-line printed
`· as of 2026-08-14` — a correct date, rendered exactly like a correct answer. The header
badge, which does track stale datasets, was showing `refreshing…` the whole time because a
10-hour India run holds `run_status_india.json` at `state: running`, and an in-flight record
outranks a finished one in `loadRunStatus`.

**Two causes behind the stale file itself**, both independent:

1. `run_all.sh` fetched the raw chain and stopped. `engine_options_wings.py`,
   `engine_options_audit.py` and `engine_options_picks.py` — which build the Wings, Tag
   Audit and Options Picks tabs — existed only inside the one-shot `run_options_fix.sh`,
   which is in no launchd job. Options Picks could only ever move when that script was run
   by hand. `fetch_iv_history.py` was stranded there too, which is why `iv_history.parquet`
   had not moved since 2026-08-15 and `iv_rank` / `iv_pctile` — the only *measured* inputs
   the picks engine has — were frozen with it. **All four now live in `run_options.sh`**;
   see the section below.
2. The IBKR fetch had failed every night since 2026-08-15. Two distinct modes, and the
   check that distinguishes them is `lsof -nP -iTCP:4001 -sTCP:LISTEN`:
   `ConnectionRefused` = nothing listening (IBKR Desktop holds an *outbound* session to
   IBKR and opens no local API socket unless the API is enabled); error 1100 + contract
   lookup timeout = socket up, uplink dead.

**The indicator.**

- `run_status.py` gains `dataset_dates()` → `dates` ({dataset: as_of}) and `latest` (newest
  session across every built file). Read from the files themselves, not from the run log,
  so a tab refreshed out-of-band is still reported correctly. `options_picks` joins the
  nightly's `expected` set now that the nightly produces it.
- `app.js` keeps `LATEST_SESSION`, seeded from `latest` and raised by every envelope that
  loads — `run_status.json` is only rewritten by a wrapped run, so an out-of-band refresh
  would otherwise be measured against a stale reference and under-report the gap.
- `sessionsBehind()` counts **weekdays**, not calendar days: without excluding weekends
  every Monday would flag Friday's perfectly current data. Holidays are not modelled, so a
  gap spanning one reads a session high — that errs toward flagging, which is the right
  direction for a staleness warning.
- `freshHtml()` replaces the bare date in the scan-line with the date plus a chip
  (amber at 1 session, red at 2+). `staleBanner()` prints a red banner above the table on
  any tab that is behind, naming the gap and — via `STALE_CAUSE`, keyed by file — the
  specific thing to restart. A warning that does not say what to restart is a dead end.
- Tabs merging two envelopes keep `as_of_min` and are aged on the **older** source. The
  Options Scanner merges the US chain with the India one and takes the newer date as its
  headline `as_of`; a current India file was hiding a US chain two sessions behind.
- The badge appends `N stale` in **every** state, `refreshing…` included — the whole point
  is that a run in progress must not be able to hide what the last one left behind.


## US options become their own job (2026-08-18)

**Directive:** Options Picks is US-only work and should run whenever the US market is open,
with no dependency on India.

**There was no dependency in the code** — none of `engine_options_picks.py`,
`engine_options_wings.py` or `engine_options_audit.py` reads an Indian row, and India
options are a separate file built by a separate job off live TradingView chains. The
coupling was entirely at runtime, and it was real:

- the chain was fetched at the **tail** of a 46-minute `run_all.sh` whose other 40 minutes
  are Asia, India, FX and macro;
- **no job on this machine takes a lock.** The 12:00 SGT India job ran 10.5 hours on
  2026-08-18 and was still executing `engine_chartpat.py` at 23:16 while the nightly ran the
  same engines. Nothing prevents that;
- the nightly is gated on `market_calendar.py --check` (**any** market open, because Asia
  trades US holidays), which is right for the nightly and wrong for a US-only chain.

**`run_options.sh`** now owns the whole thing: `--check-us` gate → Gateway socket check →
`fetch_iv_history.py` → `run_options_parallel.py` → wings → audit → picks → publish. It is
removed from `run_all.sh` entirely (`--skip-options` is kept as an accepted no-op) so the
two can never compete for CPU or for the same files.

**The ladder is the other half of the fix.** `com.digant.sp500dashboard.options` fires at
23:30, 00:30, 01:30, 02:30 and 03:30 SGT — 11:30 to 15:30 ET, all inside one US session,
and all after the 22:30 nightly has finished. A **success** writes
`data/run_state/options_US_<NY-date>.done` and every later rung exits in ~15 ms. A **failed
Gateway writes no marker**, so the next rung tries again: the moment the API port comes back
the chain refreshes inside the same session. One attempt per night with no retry is what let
a dead Gateway go unnoticed from 2026-08-15 to 08-18; `notify_once` now says so on the day.

The marker is dated in **New York**, not Singapore — the 00:30-03:30 SGT rungs are still the
same US afternoon, and a local date would roll over at SGT midnight and re-run a session
already in the can (the trap `run_picks.sh` documents for its own ladder).

`run_status.py` drops `options` / `oi` / `options_picks` from the nightly's `expected` list:
they are no longer that run's to owe. Their staleness is still reported, because the `dates`
map ages every dataset against `latest` regardless of which job built it — which is exactly
why that map is a better instrument than a per-run expected list.
