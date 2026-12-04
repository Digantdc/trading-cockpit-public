# M-020 — Crash-Odds Model — Development Document

Model ID: M-020 · Version: v1 · Owner: Digant · Date: 2026-09-04 · Tier: Low x Medium
Status: retired · Code: `pipeline/model_crash.py` · Data: `data/crash_odds.parquet`

## 1. Purpose, business need and use
Estimates P(a name suffers a >=40% peak-to-trough drawdown within 12 months) from price/volume/
regime information alone — the mirror image of growth-model's Moonshot Odds Model (P(+150% in
12m)), intended as a tail-risk lens for the 70% value sleeve and the options book. v1 tests
whether price/volume alone gets there; the purged read says it does not. Not wired to any
decision — this document and MODEL_CARD.json report that result plainly.

## 2. Methodology and how built
Target, features and validation protocol are frozen in the `pipeline/model_crash.py` module
docstring (reproduced there in full to avoid this document drifting from the code). In brief:
point-in-time monthly panel; target dd = min(forward 252 daily closes)/C_t - 1, y_crash=1 if
dd<=-0.40 at any point observed, y_crash=0 only if the full window was observed and never
breached, else dropped; RandomForest(depth=6, leaf=200, 400 trees, max_features=0.5) inherited
unchanged from Moonshot's own bake-off; a chronological GATE (12-cohort out-of-time window,
2024-09-30..2025-08-31, 108 matured cohorts, 498,407 train / 85,732 test rows, 32 features)
against a trailing-rvol_12m baseline, then a FINAL model fit on all matured cohorts (667,002
rows, 116,525 positives) calibrated via purged year-block out-of-fold isotonic regression
(12-month embargo each side, folds 2016-2025) for production scoring. No fundamentals (not
point-in-time before 2026-08-22) or short interest (single undated snapshot) — both excluded on
leakage grounds, not tested and rejected.

## 3. Assumptions and limitations
See MODEL_CARD.json `development.assumptions` / `development.limitations` — not duplicated here
to keep one source of truth. Headline limitation: purged out-of-fold AUC is 0.5517 (Brier
0.14259) — barely above chance, and the only number here computed on a properly embargoed split.

## 4. Testing performed
Two-stage chronological backtest (gate vs baseline, then purged year-block OOF calibration),
reproducible by rerunning `pipeline/model_crash.py` (not rerun for this document — training was
already complete when this write-up was done). Full run trace in `state/crash_model/run.log`;
full numeric table in MODEL_CARD.json `development.performance`.
