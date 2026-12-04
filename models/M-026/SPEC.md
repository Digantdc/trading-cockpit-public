# M-026 — Earnings-move and IV-crush model (US) — SPEC, frozen 2026-10-16 before any fit

Lane E2b. Built on the lane E2 earnings ledger (data/earnings_ledger.parquet). Everything below was written
before a single model was fitted or a single out-of-sample loss was seen. artifacts/SPEC.md5 holds this
file's md5 at freeze time; any later change is logged in experiments.log with a reason.

## G0 — Problem framing
- Decision: for each upcoming US earnings report on an optionable name, the options sleeve (5% of the book)
  decides whether to own event premium, sell it (defined risk), or stand aside, and whether long premium
  held through the report should be closed first. Decision-maker: the owner. Frequency: nightly scan, acted
  on in the 1-5 sessions before a report.
- Action that changes: expected move well below the implied move -> sell premium or skip long premium;
  well above -> long premium or no short premium. Expected IV crush -> expected vega loss on long premium
  held through the release.
- Out of scope: the DIRECTION of the move; non-US names; names without 8-K item 2.02 history; intraday
  timing; position sizing; any automatic trading. Output is shadow information until the owner wires it.
- Tier: Medium materiality (decision support for a small sleeve, shadow first), Medium complexity.

## Targets and horizon (fixed)
- (a) MOVE: y_move = |C(R) / C(T-1) - 1| x 100, in percent. R = the ledger's `reaction_date` (first NYSE
  session able to price the release; after_close -> next session). T-1 = the NYSE session before R (SPY
  session calendar, data/benchmarks.parquet). C = adjusted daily close, data/ohlcv.parquet.
- (b) CRUSH: y_crush = IV30(R) / IV30(T-1). IV30 = IBKR's daily 30-day model IV on the underlying
  (data/iv_history.parquet `iv`, RTH bar close). Both dates must be present exactly; no imputation.
- Horizon: one event, T-1 close -> R close. Validation issues every forecast at the T-1 close.

## Population (all filters point-in-time at T-1)
Ledger rows source=edgar_8k, status=reported, primary=True, session known (before_open / during_market /
after_close), reaction_date from 2016-10-03 to the last bar; bars on R and on T-1; C(T-1) >= $5; median
63-session dollar volume (close x volume) >= $2M; volume on R > 0; |C(R)/C(T-1) - 1| < 1.5 (E2's data
guard). Universe = today's US universe.csv (survivors only: a stated limitation).

## Baselines that must be beaten out of sample (all point-in-time)
- B1  IV30-implied move, brief formula: sqrt(2/pi) * IV30(T-1) * sqrt(dte/365), dte = calendar days T-1 -> R.
      chain_history holds 5 sessions only, so no straddle benchmark exists; this proxy is used and said so.
- B1k B1 level-calibrated: k * B1, k = the MAE-optimal scalar on the fold's IV-era training events.
      (Any reading of "dte" in the brief formula is IV30 x a constant; B1k is the scale-free version.)
- B1x IV30 excess-variance event move: sqrt(2/pi) * sqrt(max(IV(T-1)^2*30 - IV(T-25)^2*29, IV(T-1)^2*dte)/365).
      IV(T-25) (25 sessions, ~35 calendar days before R) is the last IV30 whose window excludes the event.
- B2  the name's trailing 8-event median |move| (previous <= 8 panel events, needs >= 4).
- B3  sector x size base rate: median training-window |move| in the sector x PIT size cell (n >= 30, else
      sector, else all). Size = SIZE_EDGES of build_earnings_ledger on mcap_today x C(T-1)/C(last).
- Quantile versions for the pinball loss: B1/B1k/B1x -> half-normal with sigma = point/sqrt(2/pi)
  (q25 0.3186 sigma, q50 0.6745 sigma, q75 1.1503 sigma); B2 -> empirical quantiles of the previous <= 8
  moves; B3 -> the training cell's empirical quantiles.
- Crush baselines: K0 pooled training median crush; K1 the name's median past crush (>= 2 IV-era events)
  else K0; K2 run-up reversal IV(T-25)/IV(T-1).

## Features (all at the T-1 close; expected sign in brackets)
prev_med8 median |move| of the previous <= 8 events (+); prev_disp8 std of log(|move|+0.1) over them (band
width); n_prev (0-8); prev_last the latest previous |move| (+); prev_scaled8 median previous event multiple
(|move| / normal day then) x today's normal day (+); base_vol median |daily return| over 63 sessions ending
T-1, excluding +-1 session around earlier reaction days (+); pre21 C(T-1)/C(T-22)-1 and its absolute value
(+ on abs); days_since_last calendar days since the previous event's R (+); sector (categorical); session;
log_mcap_pit (-); log_adv63 (-); mkt_rv21 SPY 21-session realised vol (+); is_q4 fiscal Q4 release (+).
IV era: iv (IV30 at T-1), iv_pctile (share of the previous <= 252 sessions below it, >= 40 obs), iv_hv
(IV30 / IBKR HV), iv_runup IV(T-1)/IV(T-25), B1 and B1x as stacking inputs.
EXCLUDED: IV term structure (iv_history has one tenor; chain_history 5 sessions); short-interest decile (one
2026-09-30 snapshot -> look-ahead on history; logged at issue in forward/issued.parquet so it can be tested
once about four quarters accrue).

## Models
- A1 pooled OLS on log(y+0.1), move-only features; quantiles from training residual quantiles.
- A2 gradient boosting (sklearn HistGradientBoosting, squared error) on log(y+0.1); point only.
- A3 gradient boosting quantile q25/q50/q75 on log(y+0.1); crossings removed by sorting.
- S1 (pre-registered IV candidate) stacked OLS on log(y+0.1): log stage-A q50, log B1x, log B1, iv_pctile,
  log iv_hv, log iv_runup, session; quantiles from training residuals; fit on IV-era events only.
- S3 gradient boosting quantile with move-only + IV features (IV missing before 2024-08), long ledger.
- KO (pre-registered crush candidate) OLS on log crush: log K2, log(B1x/B1), iv_pctile, log iv_hv,
  log(stage-A q50 / B1x), session, size; quantiles from residuals.  KG gradient boosting quantile, same + sector.

## Training protocol
- Rolling origin, quarterly cutoffs c_k from 2021-01-01 to 2026-10-01. Fold k trains on R < c_k - 7 days
  (embargo; labels are one session so no purge is needed) and tests on c_k <= R < c_(k+1). Refit every fold.
- Hyperparameters fixed ONCE before the first test fold: train R < 2019-12-25, validate calendar 2020;
  grid of 6 gradient-boosting configurations (learning rate 0.05, no early stopping); selection by mean
  pinball (q25/q50/q75); trial count logged in experiments.log.
- SELECTION window = test quarters 2021Q1-2023Q4: picks the stage-A champion (lowest mean pinball).
  HEADLINE window = 2024Q1 onwards: never used for any choice.
- IV ERA (DEVIATION from the brief's "train <= 2023, test 2024-2026"): IV history starts 2024-08-14, so no
  IV model can train on <= 2023. IV-using models train on IV-era events with R < c_k and are tested on
  2025Q1 onwards (first fold trains on about one earnings season). Stated on the card.

## Metrics, inference, decision rule
- Primary: MAE in percentage points of the point forecast (move) / of the ratio (crush). Bands: mean
  pinball loss over q25/q50/q75; coverage of [q25, q75] (target 50%) overall, by year, by predicted-move
  quintile, by sector; share of outcomes above q50 (target 50%).
- Decision economics (proxy): Spearman IC of log(model q50 / B1x) vs log(y / B1x), and the mean
  (B1x - y) in the bottom vs top tercile of model/implied. Proxy because B1x is not a traded straddle.
- Inference: per-event loss differences, mean with cluster-robust (CR1) s.e., clusters = ISO week of R,
  p from t(G-1); relative improvement 1 - sum(L_model)/sum(L_base) with a 2,000-draw week-block bootstrap
  95% CI. Benjamini-Hochberg at q = 0.05 across every comparison listed above.
- MOVE = FORECAST only if S1 beats each of B1, B1k, B1x on MAE and pinball in the IV-era window (BH p < 0.05,
  improvement >= 2%) AND the stage-A champion beats B2 and B3 on MAE in the headline window (BH p < 0.05).
  Otherwise DESCRIPTIVE: the headline says nothing beats the implied move, and the output ships the stage-A
  champion's q25/q50/q75 as conditional base-rate bands if it beats B2 and B3, else the B3 bands.
- CRUSH = FORECAST only if KO beats K0, K1 and K2 on MAE (BH p < 0.05, >= 2%); otherwise the K baseline
  with the lowest IV-era MAE ships as crush_ratio_expected, labelled descriptive (selection disclosed).
- Bands are called calibrated only if headline-window coverage of [q25, q75] is 45-55% overall and in each
  test year; otherwise the observed coverage is printed beside the band.
- Forward scoreboard from day one: every --score run appends its rows to forward/issued.parquet; matured
  events (actual release matched within +-5 days) are scored on the last issue before T-1's close.
