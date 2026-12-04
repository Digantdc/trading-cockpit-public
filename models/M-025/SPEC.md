# M-025 Regime Model — frozen G0 specification

Frozen 2026-10-16 (lane E1), BEFORE any data profiling, feature audit or fitting. Changes after this
point are logged in `experiments.log` with a reason; the target, horizon and success criteria below
do not change for v1.

## Decision
- Decision-maker: the owner (Digant). Frequency: daily, at or after the US close of session t.
- Decision it informs: the risk posture of the 25 % swing sleeve and the reading of every hand-threshold
  base-rate cell (gaps, levels, options vol-regime cells, M-001's regime gate, the six Macro risk flags).
  It is CONTEXT: it never sizes a position automatically.
- Surfaces (recommendation only, no edits in v1): Macro tab Risk-gauges face; Home regime read.

## Target (exact, one sentence) and horizon
Calendar: AMEX:SPY final daily closes from the TradingView store (`data/xasset_history.parquet`);
session t+21 = the 21st SPY session after t. VIX = CBOE:VIX final closes, taken on the SPY session date
(latest VIX close at or before that date).

**y(t) = 1 if [ SPY_close(t+21) / SPY_close(t) − 1 < −0.05 ] OR [ VIX_close(t+21) > Q0.80 of the 252
VIX closes ending at (and including) session t+21 ], else 0;** undefined while t+21 has not closed or
the VIX window holds fewer than 252 closes.

- Horizon: 21 SPY sessions (fixed). Output: P(y(t)=1 | information at the close of t) = `p_riskoff_21d`.
- Reading of "over the next 21 sessions": both components are evaluated at the END of the window
  (terminal state a month from now), so the label is a forecast, not a restatement of today's VIX.
- Pre-registered sensitivity label S1 (reported, never the headline): the VIX component is satisfied if
  ANY VIX close in t+1..t+21 is above its own trailing-252 80th percentile (path version).
- Descriptive decomposition (reported, not tested): y_spy (SPY leg alone), y_vix (VIX leg alone).
- Price only (TradingView closes are split-adjusted, dividends not added back: ~0.15 % per 21 sessions,
  immaterial against −5 %).

## Variants (fixed before fitting; nothing else is compared in v1)
| id | variant | role |
|---|---|---|
| B0 | climatology: training-window base rate (constant) | Brier reference (BSS) |
| B1 | persistence: logistic on the label's own inputs today (VIX percentile in trailing 252, SPY 21-session return) | "is it more than today's state?" |
| B2 | incumbent: logistic on the six-flag count (pipeline/baserates/gauges.py risk_panel) | the hand-threshold rule, row one; only from 2008-12 (VIX3M + 756-session quantiles) |
| M1 | logistic baseline: L2 logistic, C = 1.0, on the standardized feature set F | the benchmark the brief names |
| M2 | Gaussian HMM, 2 states, full covariance, on F | regime model |
| M3 | Gaussian HMM, 3 states, full covariance, on F | regime model |
| M4 | Gaussian mixture, 2 components, full covariance, on F | static mixture |
| M5 | Gaussian mixture, 3 components, full covariance, on F | static mixture |

HMM/GMM readout: p(t) = Σ_j w_t(j) · r_j, where w_t = causal state probabilities (HMM: forward-filtered,
never smoothed; GMM: responsibilities of x_t) and r_j = Σ w_t(j) y_t / Σ w_t(j) over the fold's labelled
training rows (the regime-conditional base rate). EM: 10 restarts (seed 20261016 + i), ≤ 500 iterations,
tol 1e-6 on mean log-likelihood, reg_covar 1e-3 on standardized inputs; best training log-likelihood wins.
No hyper-parameter is tuned; nothing is searched, so no tuned-vs-default claim is made.

## Features F (candidates, priority order; final set frozen by the G2 audit on the FIRST training window only)
vix_log, vix_pct1y, spy_ret21, spy_vs200, rv21_log, s5th, hy_oas, hy_oas_chg21, curve_10y3m, curve_chg63,
audjpy_ret21, dxy_ret21, cuau_ret63. Pruning rule: walk the list in order; drop a candidate whose |Spearman|
with an already-kept feature exceeds 0.85 on the first training window. Publication lags: FRED series lag one
business day; FX / futures / DXY bars close after the US cash close and enter at t+1 (align_signal mode next).
z-scored with the training window's mean and s.d. inside each fold.

## Validation protocol
- Chronological walk-forward, rolling (yearly) cutoff, expanding window from the panel start.
  Development OOS: test years 2007 … 2023 (17 folds). Final hold-out: test years 2024 … latest matured label,
  same walk-forward, evaluated ONCE after the champion is recorded (`artifacts/champion_frozen.json`).
- Purge: a training row t needs t+21 < first test session (label matured before the test year starts).
- Inference: paired daily loss differentials, circular moving-block bootstrap (block 63 sessions, 2000 draws,
  seed 20261016) as primary; Newey-West (lag 42) and month-clustered s.e. as cross-checks; the most
  conservative is reported. Benjamini-Hochberg across the variant family (q ≤ 0.10).
- Test family (primary = Brier, two-sided): M1 vs B0, M1 vs B1, M2..M5 vs M1, M2..M5 vs B1, champion vs B2
  (B2's sub-period). Second family: the same pairs on AUC.
- Report: Brier, BSS, AUC (block-bootstrap CI), reliability (10 fixed bins, n, mean p, observed, Wilson CI),
  ECE, calibration intercept/slope, by fold/year and by period; HMM transition matrices per fold
  (diagonal, expected durations, range across folds, stress-state identification consistency).

## Success criteria (stated before modelling)
- S-a skill: development-OOS BSS > 0 with a 95 % block-bootstrap CI excluding 0.
- S-b usefulness: AUC ≥ 0.70 and BSS ≥ 0.10.
- S-c beyond persistence: Brier better than B1 with BH q ≤ 0.10.
- S-d regime vs baseline: an HMM/GMM variant beats M1 on Brier with BH q ≤ 0.10. If none does, the
  headline says so and M1 (logistic) is the champion by parsimony.
- S-e calibration: ECE ≤ 0.05, calibration slope in [0.75, 1.25].
- S-f stability (for the published state label): HMM diagonal entries range < 0.05 across folds and the
  stress state is identified consistently (highest VIX mean = highest risk-off rate) in ≥ 90 % of folds.
- Champion rule: lowest development-OOS Brier among variants passing S-a, only if it beats M1 at q ≤ 0.10;
  otherwise M1. State label: HMM-3 filtered argmax (calm / caution / stress) if S-f holds; otherwise bands of
  the champion probability (< 0.25 calm, 0.25–0.50 elevated, ≥ 0.50 risk-off likely).

## Scope and tier
US large-cap equity risk state only (SPY/VIX). Not a timing signal for single stocks, not a size multiplier,
not for other markets. Materiality Medium (context on two tabs, informs a sleeve's posture by hand) ×
complexity Medium (HMM) → Tier 2 (policy.json: retrain 3 m, revalidate 12 m, monthly outcome loop).
