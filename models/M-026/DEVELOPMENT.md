# M-026 Earnings-move and IV-crush model (US) — development document v1

Lane E2b, 2026-10-19. Spec frozen 2026-10-16 before any fit (`SPEC.md`, md5 `4dcb97ac…` in `artifacts/SPEC.md5`,
unchanged). Every number below is copied from `artifacts/results_tables.md` (registered evaluation, generated from
`artifacts/results.json`) or `artifacts/checks.json` (validator checks, outside the registered family), both written by
the logged run E11 in `experiments.log`. Independent challenge: `VALIDATION.md`.

## 0. Plain-English summary

**What it answers.** For each upcoming US earnings report: how big will the stock's move be on the first session that
can react (close before the release to close on that session), with a middle-50% band, and how much will IV30 fall
that day (IV30 on the reaction session ÷ IV30 the session before)?

**Verdict.**
- **Move: FORECAST, narrowly.** The shipped model (A3, gradient-boosting quantiles on the name's own release history)
  has a lower out-of-sample error than every benchmark the brief named: 3.8% lower mean absolute error than the
  calibrated IV30-implied move in 2025-26 (3.58 vs 3.72 percentage points on 3,914 releases), 3.4% lower than the
  name's own 8-release median and 5.1% lower than the sector × size base rate in 2024-26 (22,044 releases). All
  significant after week-clustered inference and Benjamini-Hochberg across 53 registered comparisons.
- **The edge over the options market is not proven.** The IV benchmarks are proxies built from IBKR's 30-day IV, not
  traded straddle prices (only 5 sessions of chain history exist). Against the fairest IV proxy (a trading-day IV30
  move, post hoc) the gap is 2.8%. Use the model-vs-implied ratio as a screen for names worth pricing by hand, not as
  a sell/buy signal.
- **Crush: DESCRIPTIVE.** The registered crush model (KO, an OLS) did not beat the simplest name-level baseline (K1 =
  the name's median past crush, MAE 0.078 vs 0.075, BH p 0.10). So `crush_ratio_expected` is K1. A challenger (KG,
  gradient boosting) did beat every crush baseline (MAE 0.065, 17% lower than K1, in all 7 quarterly folds); it is
  shown beside it as `crush_ratio_kg` until its forward record decides, because it was not the pre-registered
  candidate.

**Worked example (NVDA, report 2025-02-26 after the close).** T-1 = 2025-02-26 (close before the release), R =
2025-02-27. Close-to-close return −8.48% → target 8.48. IV30 64.29 on T-1, 58.42 on R → crush 0.909. The brief's
IV formula gives √(2/π) × 64.29 × √(1/365) = 2.69% (a one-day diffusion move — far below the event); the IV-excess
event move from IV30 rising off 37.78 twenty-five sessions earlier gives 12.00%. NVDA's previous 8 releases had a
median move of 7.85%.

## 1. Problem framing (G0)

| item | answer |
|---|---|
| Decision | Before a report, the options sleeve (5% of the book) chooses: own event premium, sell it (defined risk), or stand aside; and whether long premium held through the report should be closed first |
| Decision-maker, frequency | The owner; nightly output, acted on 1-5 sessions before a report |
| Action that changes | Expected move well below the implied move → sell premium / skip long premium; well above → the reverse. Expected crush → the vega loss on long premium held through the release |
| Out of scope | Direction of the move; non-US names; releases without an 8-K item 2.02; intraday timing; sizing; any automatic trading |
| Tier | Medium materiality (shadow output for a small sleeve), Medium complexity |
| Minimum useful performance | Beat each of the brief's three baselines out of sample (BH p < 0.05, ≥ 2% for the IV benchmarks) |

## 2. Data (G1)

| source | fields used | history | point-in-time |
|---|---|---|---|
| `data/earnings_ledger.parquet` (lane E2) | release date, EDGAR acceptance time → session, reaction session, fiscal period | 2004→; bars limit the panel to 2016-10→ | yes (acceptance times) |
| `data/ohlcv.parquet` (TradingView daily) | close, open, volume | 2016-07→ | yes (adjusted closes) |
| `data/iv_history.parquet` (IBKR daily IV30 + HV) | iv, hv | 2024-08-14→, 685 symbols | yes |
| `data/benchmarks.parquet` (SPY) | NYSE session calendar, market 21-session realised vol | 2016-07→ | yes |
| `data/universe.csv`, `web/data/fundamentals.json` | sector, market cap | today only | **no** — stated look-ahead |

Population waterfall (`artifacts/panel_meta.json`): 154,936 ledger rows → 138,286 primary reported EDGAR releases →
122,542 with a known session → 82,445 measurable (bars on R and T-1, R an NYSE session) → 80,946 from 2016-10-03 →
76,552 with C(T-1) ≥ $5 → **66,493 releases, 2,676 names** with median 63-session dollar volume ≥ $2M. IV-era subset
(IV30 on both T-1 and R): 4,519 releases. Releases per year 5,231-7,983 from 2017.

Point-in-time rules: every feature of a release uses bars and IV dated ≤ T-1 and earlier releases of the same name
only; targets use C(R), C(T-1), IV30(R), IV30(T-1) exactly (no imputation). Known look-aheads, all stated: sector is
today's label; size is today's market cap × C(T-1)/C(today) (today's share count); the universe is today's survivors.

Hand trace: NVDA 2025-02-27 (section 0) traced from the raw bars, ledger and IV history and matched the panel to the
printed digits; the independent replication (VALIDATION.md §4) re-derives targets for a random sample.

## 3. Targets and benchmarks

- **y_move** = |C(R) / C(T-1) − 1| × 100. R = the ledger's reaction session (after-close releases → next session).
- **y_crush** = IV30(R) / IV30(T-1).
- **B1** (the brief's IV move): √(2/π) × IV30(T-1) × √(dte/365), dte = calendar days T-1 → R. On T-1 this is a
  one-day diffusion move, so it sits far below event moves (MAE 4.35 pp; its band covers 23% of outcomes).
- **B1k**: k × B1 with k fitted per fold on that fold's IV-era training releases (MAE-optimal; k fell from 2.93 to
  2.37 as IV-era data accrued). The strongest registered IV benchmark.
- **B1x**: the event move carried by IV30's rise over its level 25 sessions before R (the last IV30 whose 30-day
  window excludes the event).
- **B2**: the name's median |move| over its previous ≤ 8 releases (needs ≥ 4). **B3**: training-window median by sector
  × size bucket (n ≥ 30, else sector, else all).
- Crush baselines: **K0** pooled median; **K1** the name's median past crush (≥ 2 IV-era releases, else K0); **K2**
  IV(T-25)/IV(T-1), the run-up reversing.
- Bands for B1/B1k/B1x assume a half-normal move; B2/B3 use empirical quantiles.

## 4. Features (G2)

All at the T-1 close. Importance = out-of-sample permutation importance of A3's median model (fit before
2025-10-01, measured on the next 12 months; MAE on the log target).

| feature | definition | expected sign | found | OOS importance |
|---|---|---|---|---|
| prev_med8 | median |move| of the previous ≤ 8 releases | + | + (largest OLS term, +0.22 per sd) | 0.065 |
| sector | universe sector | — | Utilities, Real Estate, Financials, Energy small; IT large | 0.017 |
| base_vol | median |daily return| over 63 sessions, event days masked | + | + (+0.13 per sd) | 0.012 |
| log_mcap_pit | log market cap at T-1 (today's shares) | − | − (−0.16 per sd) | 0.005 |
| log_adv63 | log median dollar volume, 63 sessions | − | + given size (+0.11 per sd) | 0.003 |
| prev_last | the latest previous |move| | + | + | 0.002 |
| pre21, abs_pre21 | 21-session return into T-1 and its size | + on abs | abs +, signed − | 0.001 / 0.001 |
| prev_disp8 | sd of log previous moves | band width | + | 0.001 |
| prev_scaled8 | median past move/normal-day multiple × today's normal day | + | + | 0.001 |
| days_since_last | days since the previous release | + | + | 0.001 |
| session, is_q4, n_prev, mkt_rv21 | release session, fiscal Q4, history length, SPY 21d vol | +, +, ·, + | ≈ 0 | ≤ 0.0001 |
| IV block (S1, S3, crush only) | iv, iv_pctile (252d), iv_hv, iv_runup = IV(T-1)/IV(T-25), B1, B1x | + | adds nothing to the move (§6.3) | — |

Excluded (SPEC): IV term structure (iv_history has one tenor; chain_history 5 sessions) and the short-interest decile
(one 2026-09-30 FINRA snapshot on disk — using it on 2016-26 history would be look-ahead; it is logged on every
forward issue so it can be tested after about four quarters).

## 5. Models and training protocol (G3)

| id | model | role |
|---|---|---|
| A1 | pooled OLS on log(|move|+0.1), move-only features + missing flags; band from training residual quantiles | brief's OLS |
| A2 | gradient boosting, squared error on the log target (point only) | brief's GBM |
| A3 | gradient boosting, quantile loss q25/q50/q75 on the log target | brief's quantile GBM — **champion** |
| S1 | OLS stack: log A3-q50 (out of sample), log B1x, log B1, IV percentile, IV/HV, IV run-up, session | registered IV candidate |
| S3 | A3 with the IV block added (missing before 2024-08) | challenger |
| KO / KG | OLS / gradient-boosting quantile on log crush | registered crush candidate / challenger |

- Rolling origin: 24 quarterly cutoffs 2021Q1-2026Q4; each fold trains on R < cutoff − 7 days and tests the next
  quarter; every model refit every fold.
- Tuning once, before any test fold: 6 gradient-boosting configurations (learning rate 0.05, L2 1.0, no early
  stopping), train R < 2019-12-25, validate 2020 by mean pinball. Chosen: 31 leaves, 400 per leaf, 150 iterations
  (1.494 vs 1.502-1.518 for the rest). Learning rate and L2 were fixed a priori, not searched; crush GBM settings
  (7 leaves, 60 per leaf, 150 iterations) also fixed a priori.
- Selection window 2021-23 picks the champion; headline window 2024→ is never used for a choice.
- IV-era deviation (stated in SPEC): IV history starts 2024-08-14, so IV models train on IV-era releases before each
  cutoff and are tested 2025Q1→ (the first fold trains on one earnings season, 553 releases).

## 6. Results (G4)

### 6.1 Champion
Selection window 2021-23 (20,872 releases): mean pinball A1 1.5544, A3 1.5521 → **A3**. A3 also beats A1 in 2024-26
(MAE −0.6%, p < 0.001).

### 6.2 Move vs the history baselines, 2024-26 (22,044 releases, 145 weeks)

| model | vs B2 MAE | vs B2 pinball | vs B3 MAE | vs B3 pinball |
|---|---|---|---|---|
| A1 OLS | −2.8% | −3.9% | −4.5% | −5.4% |
| A2 GBM point | −1.1% (BH p 0.051, fails) | — | −2.9% | — |
| **A3 GBM quantile** | **−3.4%** [−2.6, −4.2] | **−4.5%** | **−5.1%** [−4.6, −5.6] | **−6.0%** |
| S3 (+IV) | −3.5% | −4.6% | −5.1% | −6.1% |

A3 MAE 4.34 pp vs B2 4.49 and B3 4.60. A3 is the best of A3/B2/B3 in every calendar year 2021-26 (2026: 4.34 vs 4.57
vs 4.52) and in every size bucket, session and sector (gain vs B2 +1.9% Health Care to +7.6% Communication Services).

### 6.3 Move vs the IV benchmarks, 2025-26 (3,914 releases, 90 weeks)

| model | vs B1 MAE | vs B1k MAE | vs B1k pinball | vs B1x MAE | vs B1x pinball |
|---|---|---|---|---|---|
| A3 | −17.8% | **−3.8%** [−2.5, −5.4] | −3.4% | −9.3% | −5.6% |
| S1 (registered IV stack) | −17.1% | −3.0% | −3.4% | −8.5% | −5.6% |
| S3 | −18.1% | −4.2% | −4.2% | −9.7% | −6.3% |

On one common sample (3,833 releases): MAE A3 3.55, S3 3.54, S1 3.58, B1k 3.69, B2 3.72, B3 3.75, B1x 3.90, B1 4.32.
The IV block adds nothing measurable: S1's MAE is 0.8% higher than A3's (p 0.17) with equal pinball; S3's is 0.1% lower (p 0.50).
Post hoc (checks C4): the brief's formula inflates Monday reactions by √3 (126 releases: B1k mean 8.95 vs actual
5.28); a trading-day IV30 benchmark B1t fixes that and is 1.1% better than B1k; A3 still beats it by 2.8% MAE
[1.6, 4.1] and 2.3% pinball.

### 6.4 Bands
A3's [q25, q75] covers 47.3% of 2024-26 outcomes (2024 46%, 2025 47%, 2026 49%; by predicted-size quintile 46.7-47.6%;
by sector 44.9-50.1%) — inside the SPEC's 45-55% calibration bar overall and every year; 53.1% of outcomes land above
q50 (median about 3 points low). Mean outcome / mean q50 = 1.38 (a median, not a mean: |moves| are right-skewed).
B2's band covers only 38%.

### 6.5 Crush, 2025-26 (3,914 releases)

| forecast | MAE (ratio) | median forecast | median actual | [q25,q75] cover |
|---|---|---|---|---|
| K0 pooled median | 0.0899 | 0.794 | 0.818 | 0.53 |
| **K1 name's median past crush (shipped)** | **0.0783** | 0.794 | 0.818 | 0.61 |
| K2 run-up reversal | 0.1063 | 0.820 | 0.818 | 0.54 |
| KO OLS (registered) | 0.0753 (vs K1 −3.8%, BH p 0.10 — fails) | 0.810 | 0.818 | 0.52 |
| KG GBM (challenger) | 0.0649 (vs K1 −17.1% [−13.1, −20.8]) | 0.818 | 0.818 | 0.47 |

Typical crush: IV30 falls to 0.82 of its T-1 level on the reaction session (after-close 0.81, before-open 0.82).

### 6.6 Decision-economics proxy (read with care)
Spearman correlation of log(model / implied) with log(actual / implied): 0.20-0.34 depending on the implied proxy. Most
of it is mechanical: when the implied proxy is noisy, any forecast divided by it correlates with the actual divided by
it. No-skill controls on the same rows (checks C1): with B1k as denominator a constant scores −0.01, the sector × size
rate 0.15, the name's median 0.17, A3 0.20, S1 0.22. The model's increment over the best naive control is about 0.05
— real but small, and against a proxy, not a tradeable price.

### 6.7 Overfitting and controls
Train vs test pinball (A3): 1.29 / 1.34 (2021 cutoff), 1.38 / 1.89 (2024), 1.50 / 1.76 (2026-07) — the gap is mostly
2024-26 being a larger-move regime (MAE rises 2.94 → 4.41 pp from 2021 to 2025 for every model). Label-shuffle
control 2024Q1: A3 trained on shuffled targets 2.15 vs B3 2.03 vs real A3 1.89. Six tuning trials, chosen once.

## 7. Decision

Registered rule (SPEC): MOVE = FORECAST (S1 beats B1, B1k, B1x by ≥ 2% at BH p < 0.05 and the champion beats B2 and
B3); CRUSH = DESCRIPTIVE (KO fails vs K1), ship K1. Validator overlay **OV-1** (`OVERLAYS.json`, expires 2027-01-31):
the shipped move is A3, not S1 — the IV stack adds nothing over A3, inherits the weekend inflation and was weaker in
the lead-time test; A3 carries the same FORECAST evidence inside the registered family. S1 and KG are computed every
night and logged as challengers.

## 8. Production path (G6)

`python3 pipeline/model_earnings_move.py --score` (thin runner → `models/M-026/code/m026_score.py`): loads the saved
fit, builds targets, rebuilds features through the panel's own per-symbol code, writes `web/data/earnings_moves.json`,
appends every row to `forward/issued.parquet` and rescores `forward/scoreboard.json`. Measured 7.8 s in-process,
12.5 s wall including the scoreboard (brief limit 60 s). No fetches. First issue 2026-10-19: 380 rows.

- **Targets**: every US row of `web/data/earnings_calendar.json`, every optionable US name in `web/data/options.json`
  with a report ≤ 45 days out (ledger TV 'expected' row, else universe.csv earnings_date), and filed releases whose
  reaction session has not printed yet. Non-US calendar rows are listed under `skipped` (M-026 is US-only).
  Reaction session: before-open/mid-day → the report day, after-close → next NYSE session (SPY calendar, then weekdays
  minus listed NYSE closures).
- **Fields**: `exp_move_model_pct` (q50) with `band_q25`/`band_q75`; `implied_move_pct` = the brief's formula with the
  live IV30 and the days from the IV date to the reaction session (on T-1 this is the validated B1, a one-day diffusion
  move); `implied_move_cal_pct` = the best registered IV benchmark on the validated sample (B1k, k × the T-1 IV move)
  and the denominator of `ratio_model_vs_implied`; `implied_event_move_pct` (B1x, inside the IV30 window only);
  `straddle_move_pct` (options.json near-expiry ATM straddle / spot when earnings fall inside that expiry — context,
  not validated); `crush_ratio_expected` (+q25/q75, `crush_basis` K1 or K0) and `crush_ratio_kg`; `iv30`, `iv_date`,
  `base_rate_q50`, `n_events` (past measured releases), `n_used` (≤ 8), `confidence` (high = ≥ 8 releases, known
  session, TV date, liquid; medium = ≥ 4 with a known session; low otherwise) and `flags`.
- **Lead time**: rows far from the report use today's features. In a fixed-fit test on 2,830 releases (checks C5) A3's
  MAE was 3.67 / 3.68 / 3.67 pp at 1 / 5 / 10 sessions before the reaction — stable. The scoring path reproduced the
  panel's features exactly at lead 1 (normal-day vol differed by up to 0.40 pp before the upcoming release's own
  reaction day was masked; fixed in E11).
- **Where it would surface (no edits made)**: Options Scanner `Earn (d)` column with the ⚠ IV-crush flag,
  `web/app.js:3972` (tab `options`, defined at `web/app.js:3889`) — add Exp move / vs implied / crush beside it;
  Options Picks `EARNINGS INSIDE` note `pipeline/engine_options_picks.py:344-347` (replace the flat −23% crush with
  `crush_ratio_expected`) and its `Earn (d)` column `web/app.js:4710`; the `pre_earnings_iv` tier
  `pipeline/engine_options.py:76` (5-21 day window) and `:816-824` (`strategy_tag`); the bell panel's Earnings tab
  (the calendar) `web/alert_feed.js:359` (`earnModel`) fed at `:390` (`loadCal`); the Watchlist tab's options
  `Earn(d)` column `web/app.js:5624`.

## 9. Assumptions register

| # | assumption | evidence | key |
|---|---|---|---|
| A1 | The ledger's reaction session is right (acceptance time vs 09:30/16:00 ET) | lane E2 classification; IV timing check below | yes |
| A2 | Close-to-close T-1 → R measures the event; intraday reversals do not matter for straddles held to the close | design choice | no |
| A3 | IV30 at T-1 is pre-release for after-close reporters | median IV(T-1)/IV(T-2) 1.007 (after-close) vs 1.009 (before-open) — no drop before R (C3) | yes |
| A4 | Today's sector and share count stand in for point-in-time ones | look-ahead accepted; size enters only via log cap | no |
| A5 | The history → event-size relation is stable | A3 best in every year 2021-26 and every fold | yes |
| A6 | IV30-based proxies are fair stand-ins for the implied move | **not testable** without straddle history (V-2) | yes |

## 10. Limitations
Survivor-only universe; foreign private issuers (6-K) and releases with unknown session absent; IV block only since
2024-08 (4,519 releases); no straddle benchmark; size of the edge over IV proxies is 2-4%; crush is descriptive; the
model forecasts size, never direction.

## 11. Monitoring
`forward/scoreboard.json` (rewritten by every `--score`): each event scored on its last issue dated ≤ T-1 against the
printed reaction; MAE of the model vs `implied_move_cal_pct`, the base rate and the name median on the same events,
band coverage, crush MAE for K1 and KG. Thresholds in MODEL_CARD.json `monitoring`; read per earnings season
(~2,000 US releases mature per quarter). Retrain quarterly by rerunning `panel validate`.

## 12. Reproduction
```
python3 pipeline/model_earnings_move.py panel validate      # ~12 min; detach with nohup (see the runner docstring)
cd models/M-026/code && python3 m026_checks.py && python3 m026_report.py && python3 m026_card.py
python3 pipeline/model_earnings_move.py --score
python3 -m pytest -q tests/test_model_earnings_move.py
```
Seed 26; sklearn 1.6.1; data snapshot and code md5 stamped in `artifacts/panel_meta.json`, `results.json` and
`fit_final.joblib`.
