# M-019 — Realized-Volatility Forecaster — Development Document

Model ID: M-019 · Version: v1 · Owner: Digant · Date: 2026-09-04 · Tier: Medium x Medium
Status: deployed (shadow columns) since 2026-10-16 — see MODEL_CARD.json `monitoring` · Code: `pipeline/model_rv.py` · Data: `data/rv_forecast.parquet`

## 1. Purpose, business need and use
Forecasts annualised realised vol over the next 5/21/63 trading days per symbol, in vol
points, to replace the trailing-20-day proxy several options numbers (VRP, wing pricing,
Strategy Board P(model)) currently use as if it were a forecast. Not yet wired to any
decision — this document and MODEL_CARD.json report whether any candidate earns that use.

## 2. Methodology and how built
Target, models and validation protocol are frozen in the `pipeline/model_rv.py` module
docstring (reproduced there in full to avoid the two documents drifting apart). In brief:
close-to-close log returns, zero-mean annualised realised variance/vol; four candidates
(naive RV20, RiskMetrics EWMA 0.94, HAR-RV fit on log RV with Duan smearing, GARCH(1,1)
skipped — `arch` not installed); anchored walk-forward folds one per calendar year
2021-2026, per-symbol embargo against label leakage; QLIKE and MSE on the variance scale;
Diebold-Mariano with date-clustering and Newey-West (bandwidth horizon-1, Bartlett kernel,
Harvey-Leybourne-Newbold small-sample correction); Benjamini-Hochberg FDR across the 6
(model x horizon) tests. Sample: top-300 US-region single-name equities by trailing 730d median dollar volume (close*volume); >= 2000 daily bars and last print within 30d of 2026-09-03; index ETFs excluded from ranking and supplied separately.

## 3. Assumptions and limitations
See MODEL_CARD.json `development.assumptions` / `development.limitations` — not
duplicated here to keep one source of truth per the model's own generation script.

## 4. Testing performed
Walk-forward out-of-sample scoreboard, reproducible by rerunning
`python3 pipeline/model_rv.py`. Full numeric table in MODEL_CARD.json
`development.performance.scoreboard` and `.diebold_mariano`.
