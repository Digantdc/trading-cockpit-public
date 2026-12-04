# M-025 Regime Model — development document v1

Lane E1 · built 2026-10-16 · owner Digant · Tier 2 (materiality Medium × complexity Medium)
Spec frozen before any data was profiled: `models/M-025/SPEC.md` (md5 in `artifacts/SPEC.md5`).
Every number below is reproducible from the logged runs (`experiments.log` E000–E014; E015 on 2026-10-19 hardened
the production path without a refit — `docs/CHG_M-025_2026-10-19.md`).

## 1. The answer first

**No regime model beats the logistic baseline out of sample.** The two- and three-state hidden Markov
models (HMM) and the two Gaussian mixtures, fitted on an 11-input panel of gauges, credit, curve,
breadth and FX, do not beat the 11-input logistic regression on the same inputs. That logistic, in turn,
is not reliably better than simply quoting the long-run base rate. What does work is the simplest model in
the race: a **two-input persistence logistic** that reads today's VIX against its own past year and SPY's
last 21 sessions. It is the published probability.

| | Brier (lower is better) | Brier skill vs base rate (95% CI) | AUC (95% CI) | calibration slope |
|---|---|---|---|---|
| Base rate (B0) | 0.179 | 0 | — | — |
| **Persistence logistic (B1, published)** | **0.157** | **0.12 (0.06 to 0.18)** | **0.71 (0.65 to 0.76)** | **1.04** |
| 11-input logistic baseline (M1) | 0.173 | 0.03 (−0.05 to 0.11) | 0.62 (0.56 to 0.69) | 0.48 |
| HMM 2-state (M2) | 0.174 | 0.03 (−0.02 to 0.08) | 0.52 (0.44 to 0.61) | 0.56 |
| HMM 3-state (M3) | 0.169 | 0.05 (−0.01 to 0.12) | 0.55 (0.46 to 0.63) | 0.71 |
| Gaussian mixture 2 (M4) | 0.173 | 0.03 (−0.01 to 0.08) | 0.53 (0.44 to 0.63) | 0.67 |
| Gaussian mixture 3 (M5) | 0.174 | 0.03 (−0.01 to 0.08) | 0.48 (0.40 to 0.57) | 0.52 |

Walk-forward 2007–2023: 4,278 sessions, base rate 22.7 %, 48 separate risk-off episodes. Hold-out
2024-01 → 2026-09 (679 sessions, 8 episodes), looked at once after the champion was frozen: persistence
logistic skill 0.08 (CI −0.04 to 0.17), AUC 0.69; the HMM/mixture skills are −0.01 to 0.00.

Worked example of what the published number means. On 2026-10-15 VIX closed at 16.5, which sits at the
39th percentile of its last 252 closes, and SPY was up 2.3 % over 21 sessions. The model says
P(risk-off within 21 sessions) = 0.17, against a 26-year base rate of 0.22. In the 2007–2023 walk-forward
the model's probabilities ran from 0.07 to 0.59; on days it said 0.35–0.50 the event followed 41 % of the time,
on days it said under 0.15 it followed 11 % of the time.

## 2. Decision, target, horizon (G0)

- **Decision it informs**: the risk posture of the 25 % swing sleeve and the reading of the platform's
  hand-threshold base-rate cells. Context only: it never sizes a position.
- **Target (frozen before fitting)**: y(t) = 1 if SPY's close 21 sessions after t is more than 5 % below
  its close at t, OR VIX's close 21 sessions after t is above the 80th percentile of the 252 VIX closes
  ending that day; otherwise 0. Both legs are judged at the END of the 21-session window (so the label is a
  forecast, not a restatement of today's VIX). A path version (VIX above its percentile on ANY of the 21
  days) was pre-registered as sensitivity S1.
- **Why it matters what the label is**: the event is 22.7 % common, and it is mostly the VIX leg. Alone,
  the VIX leg happens 19.9 % of the time and the SPY −5 % leg 10.3 %. Section 6 shows the model has real
  skill on the VIX leg and almost none on the SPY leg.
- **Success criteria (stated before modelling)**: S-a skill CI excludes 0; S-b AUC ≥ 0.70 and skill ≥ 0.10;
  S-c beats persistence; S-d a regime model beats the logistic; S-e calibration (ECE ≤ 0.05, slope
  0.75–1.25); S-f HMM transition stability. Outcome in section 7.

## 3. Data (G1)

All inputs are TradingView bars already on disk in `data/xasset_history.parquet` (final bars only). No
history pull was needed: the 26-year panel was built from the store. No IBKR call, no usage-billed call.

| input | symbol | history in store | timing at the decision (US close of t) |
|---|---|---|---|
| S&P 500 ETF | AMEX:SPY | 1993-01 → | same session |
| VIX | CBOE:VIX | 1991-01 → | same session |
| NYSE net advances | USI:ADD | 1993-11 → | same session |
| HY option-adjusted spread | FRED:BAMLH0A0HYM2 | 1996-12 → | value dated d used from d+1 (publication lag) |
| 10y − 3m Treasury | FRED:T10Y3M | 1998-09 → | d+1 |
| AUD/JPY | FX:AUDJPY | 1999-10 → | bar closes 17:00 ET, used the next session |
| Dollar index | TVC:DXY | 1999-01 → | next session |
| Copper, gold (back-adjusted) | COMEX:HG1!@adj, GC1!@adj | 1990-12 → | next session; roll-free returns |

Panel: 2000-01-03 → 2026-10-15, **6,737 sessions**, every feature present on every session; 6,716 labelled
(to 2026-09-16). One defect found and handled before any fit: INDEX:S5TH (% of S&P 500 above its 200-day)
is monthly before 2007, so it was replaced by a breadth measure with daily history (experiments.log E001).
The six-flag incumbent (B2) needs VIX3M and MOVE and therefore exists only from 2007-12.

## 4. Features (G2)

Thirteen candidates were listed in priority order in the spec; the pruning rule (drop a candidate whose
rank correlation with an already-kept one exceeds 0.85 on the first training window, 2000-01 → 2006-11)
removed two: 21-session realised vol (0.90 with log VIX) and the HY spread level (0.90 with log VIX). The
frozen set F (11): log VIX, VIX percentile in its trailing year, SPY 21-session return, SPY vs its 200-day
average, NYSE breadth oscillator, HY spread 21-session change, 10y−3m level, its 63-session change, AUD/JPY
21-session change, DXY 21-session change, copper-minus-gold 63-session return. Definitions, lags, expected
signs and where else each input is used: `code/regime_data.py` FEATURE_DOC; audit in
`artifacts/feature_audit.json`.

Two inputs overlap the label by construction and are flagged as such: the VIX percentile today is the
same rule as the label's VIX leg, applied 21 sessions earlier; the SPY 21-session return is the label's SPY
leg, looking back instead of forward. They are the persistence terms, which is why B1 exists.

## 5. Methods and protocol (G3)

- **B0** base rate of the training window. **B1** L2 logistic (C = 1) on the two persistence inputs.
  **B2** logistic on the six-flag count from `pipeline/baserates/gauges.py` (the incumbent hand rule).
  **M1** L2 logistic (C = 1) on all 11 inputs. **M2/M3** Gaussian HMM, 2 or 3 states, full covariance,
  fitted by Baum-Welch EM (own implementation, `code/hmm.py`, because hmmlearn is not installed; checked
  against brute-force enumeration and against statsmodels' Markov-switching regression).
  **M4/M5** Gaussian mixture, 2 or 3 components (scikit-learn). 10 EM restarts, ≤ 500 iterations,
  reg 1e-3, seed 20261016. Nothing was tuned.
- **From states to a probability**: for each state, the share of training days in that state that were
  followed by risk-off (weighted by the state probability), then today's state probabilities times those
  rates. The HMM uses FILTERED probabilities only (data up to the day), so the backtest equals live use.
- **Walk-forward**: refit every January on all earlier data (expanding window from 2000), score that year.
  A training row needs its 21-session label to have closed before the test year starts (purge).
  Development years 2007–2023 (17 folds); hold-out 2024–2026 run once after the freeze.
- **Inference**: one prediction per day and overlapping 21-day labels make naive standard errors far too
  small. Every comparison uses the daily loss difference between two models with three dependence-robust
  methods (63-session block bootstrap, Newey-West with 42 lags, calendar-month clusters); the largest p
  is reported. Benjamini-Hochberg across the pre-registered family of 10 comparisons (q ≤ 0.10).
- Reproduce: `python3 models/M-025/code/walkforward.py dev` (88 s), `evaluate.py dev`, `evaluate.py freeze`,
  `walkforward.py holdout`, `evaluate.py holdout`, `walkforward.py final`.

## 6. Results (G4)

**Pre-registered test family (Brier, development):**

| comparison | Brier difference (neg = first better) | p (max of 3 methods) | BH q | reading |
|---|---|---|---|---|
| M1 vs B0 | −0.0054 | 0.46 | 0.76 | logistic not reliably better than the base rate |
| M1 vs B1 | +0.0163 | 0.0065 | 0.053 | persistence beats the 11-input logistic |
| M2 / M3 / M4 / M5 vs M1 | +0.0006 / −0.0042 / −0.0005 / +0.0002 | 0.55–0.98 | 0.79–0.98 | no regime model beats the logistic |
| M2 / M3 / M4 / M5 vs B1 | +0.017 / +0.012 / +0.016 / +0.016 | 0.012–0.036 | 0.053–0.071 | persistence beats every regime model |

On AUC the same family says the same, more strongly: every regime model ranks worse than persistence
(q = 0.001) and three (M2, M4, M5) rank worse than the logistic (q ≤ 0.08).

**Calibration of the published model (B1, development):** reliability by 0.1 bin — predicted 0.09 → observed
0.08 (n 637); 0.14 → 0.14 (1,407); 0.25 → 0.19 (844); 0.35 → 0.33 (654); 0.45 → 0.42 (555); 0.53 → 0.62
(181). ECE 0.022, calibration intercept −0.05, slope 1.04. It over-predicts a little in the 0.2–0.3 bin and
under-predicts its top bin. Top decile: predicted 0.50, observed 0.52 (CI 0.48–0.57). Figure: `fig1_reliability.png`.

**Where the skill comes from (descriptive):** AUC of B1 against the VIX leg alone 0.74, against the SPY
−5 % leg alone 0.62. Refit on each leg as its own label (validator challenge A): VIX leg skill 0.15, AUC 0.74;
SPY leg skill 0.01, AUC 0.59. The model forecasts "VIX elevated against its past year a month from now"
well and "SPY down 5 %" barely at all.

**By period:** B1 skill 0.21 in 2007–09, 0.06 in 2010–19, 0.15 in 2020–23, 0.08 in the hold-out; positive
in 12 of 17 development years and all 3 hold-out years (`fig4_bss_by_year.png`). M1 swings from +0.46
(2009) to −0.53 (2019): its 11 coefficients are not stable (log VIX has the opposite sign to the latest
fold in 13 of 17 folds, the HY spread change in 10, DXY in 9) — the over-confidence behind its 0.48
calibration slope.

**Against the incumbent six-flag count (2010–2023, where it exists, n 3,522):** B1 Brier 0.1443 vs 0.1468
(difference −0.0025, p 0.66), AUC 0.684 vs 0.619 (p 0.066). The persistence logistic is not a reliably
better ranker than the existing count; its gains are a calibrated number, 26 years of record, two inputs.

**Sensitivity S1 (path label, base rate 49 %):** same order — B1 skill 0.27, AUC 0.79; M1 0.25, 0.78; HMM-3
0.10, 0.64.

**HMM stability (S-f):** across the 17 yearly refits the stay-probabilities barely move — HMM-2 diagonal
0.995 / 0.993 (ranges 0.0045 / 0.0095), HMM-3 0.996 / 0.992 / 0.985 (ranges 0.002 / 0.007 / 0.009);
expected stays ≈ 270, 120 and 65 sessions. The stress state (highest VIX mean, ≈ 30) has the highest
follow-on risk-off rate in 16 of 17 folds. But the middle "caution" state is NOT riskier than calm: in 9
of 17 folds its training rate is lower, and out of sample calm was followed by risk-off 20 % of the time, caution 13 %,
stress 44 % (hold-out: 32 %, 10 %, 27 %). The stress-state probability is below 0.01 or above 0.99 on 93 % of days — the
full-covariance model is very sure of itself. Stable is not the same as useful: the states describe the level
of fear, while the label is about fear relative to the past year (`fig3_transition_stability.png`).

## 7. Criteria outcome

| criterion | B1 persistence | M1 logistic | M2–M5 regime |
|---|---|---|---|
| S-a skill CI > 0 | pass | fail | fail |
| S-b AUC ≥ 0.70 and skill ≥ 0.10 | pass (0.71, 0.12) | fail | fail |
| S-c beats persistence | n/a (it is persistence) | fail | fail |
| S-d regime beats logistic | — | — | **fail (headline)** |
| S-e calibrated | pass | fail (slope 0.48) | fail |
| S-f HMM stability | — | — | pass (state label published as descriptive) |

Champion by the pre-registered rule (lowest Brier among variants passing S-a, if it beats M1 at q ≤ 0.10):
**B1** (`artifacts/champion_frozen.json`). Disclosure: the first coded version of the rule looked only at
M1–M5; the spec says "variants", so it was corrected before the rule was run (E007). Under the narrow
reading the champion would be M1 — the regime models lose either way.

## 8. Assumptions register

| # | assumption | evidence | key |
|---|---|---|---|
| A1 | TradingView closes for SPY/VIX are final and correctly dated | store `final` flag; replication from raw parquet matched to 0.00002 Brier | yes |
| A2 | FRED values are public the next business day | platform convention (gauges.py); only M1–M5 use them | no |
| A3 | The relation between today's VIX percentile and next month's is stable | B1 VIX-percentile coefficient 0.60–0.84 in all 20 folds; SPY-return coefficient −0.07 to −0.15 (2008 fold +0.02) | yes |
| A4 | Dividends do not matter for a −5 % monthly threshold | ~0.15 % per 21 sessions | no |
| A5 | Overlapping daily labels are handled by block / HAC / cluster inference | three methods, max p reported | yes |
| A6 | The label is the decision-relevant event | owner-defined; challenge A shows the ranking holds for −4/−6 %, Q75/Q85 | yes |

## 9. Limitations

1. It mostly predicts the VIX leg; do not read it as a drawdown forecast (SPY leg AUC 0.59).
2. Probabilities live in 0.07–0.59; there is no "90 % risk-off" day in 26 years, so it cannot flag a crash.
3. The relative VIX leg can fire from calm markets (a VIX move from 12 to 15 after a quiet year counts).
4. The hold-out has only 8 episodes; its CI includes zero.
5. The HMM state is descriptive. It must not condition base-rate cells as if predictive without its own test.
6. US only (SPY, VIX); not for other markets.

## 10. Monitoring plan (G6) and retrain

| metric | when | threshold → action | owner |
|---|---|---|---|
| input freshness: VIX's last close must be the SPY session used; newest session ≤ 2 weekdays behind the run date | nightly, regime.json `status` / `stale_reasons` / `freshness` | otherwise status "stale", no ledger row (guard added 2026-10-19; before it a VIX bar up to 3 sessions old was forward-filled silently — F9) | Digant |
| forward ledger (`forward/ledger.csv`), one row per as-of | nightly | starts 2026-10-15; first row matures 2026-11-13 | — |
| forward Brier skill vs base rate, last 126 matured rows | monthly from 63 matured (~2027-01) | < 0 for 2 consecutive months → suspend publication, re-validate | Digant |
| calibration-in-the-large (mean p − observed), 126 rows | monthly | gap > 0.10 → recalibration review (light path) | Digant |
| drift: PSI of vix_pct1y and spy_ret21, last 252 sessions vs the training deciles | nightly, regime.json `monitoring` | above the p95 of the input's own rolling-252 PSI history (1.91 / 1.01) → note in the monthly review; above its 2000–2026 maximum (4.13 / 2.04), or an input outside its training range → refit review. The 0.10 / 0.25 rule of thumb is exceeded in about 60 % of historical windows for these persistent inputs, so it is not used (F8) | Digant |
| scheduled refit on the frozen spec (`--refit`) | quarterly (Tier 2) | change memo `docs/CHG_M-025_<date>.md` | Digant |
| re-validation | 12 months or any trigger | full G5 | Digant |

Kill switch: create `models/M-025/SUSPENDED` (its text = the reason). The nightly `--score` then publishes status
"suspended" with p_riskoff_21d withheld and keeps logging shadow ledger rows for the re-validation; delete the file
to resume. No schedule edit is needed.

## 11. Pre-mortem

| failure | plausibility × impact | control |
|---|---|---|
| Reader treats p as a crash forecast | high × medium | calibration_note + caption: mostly the VIX leg, range 0.07–0.59 |
| HMM state used as a gate for base-rate cells | medium × medium | state_source text says descriptive; condition C3 |
| VIX regime break (e.g. long low-vol era) shifts the percentile mapping | medium × medium | monthly forward skill + PSI; quarterly refit |
| Stale VIX/SPY bar silently reused | low × medium | status "stale" + freshness block; ledger refuses stale rows |
| Overlap makes the first months of forward record look decisive | high × low | no verdict before 63 matured rows (≈ 3 independent months) |

## 12. Files

`code/regime_data.py` panel · `code/hmm.py` HMM · `code/regime_models.py` variants · `code/walkforward.py`
harness · `code/evaluate.py` metrics/tests/freeze · `code/metrics.py` inference · `code/feature_audit.py` G2 ·
`code/replicate_b1.py` independent replication · `code/challenges.py` validator tests · `code/report_stats.py`
tables/figures · `code/monitor_ref.py` drift bands (`artifacts/monitor_ref.json`) · `code/write_card.py` card ·
`pipeline/model_regime.py` nightly runner · `tests/test_model_regime.py` (18 tests) · `docs/CHG_M-025_2026-10-19.md`.
