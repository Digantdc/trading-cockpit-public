# M-012 — High/Low Retest Strength — Development Document

Model ID: M-012 · Version: v1 · Owner: Digant · Date: 2026-09-03 · Tier: 2 (Medium × Medium)
Status: production · Code: `pipeline/engine_highlow.py` · Data: `web/data/highlow.json`

## 1. Purpose and intended use
When price re-enters ±1 ATR of a prior 100-day, 250-day or all-time high/low (level frozen
≥10 sessions back), estimate the per-direction probability that level breaks — a bullish
breakout at a high, a bearish breakdown at a low — within 10 sessions. Shown on the Highs &
Lows tab as Strength/"Break 10d"; consumed as the veto gate inside M-011's `quality_dip`
track. Out of scope: sizing, stops, any use outside these two named consumers.

## 2. Business need and materiality
Highs and lows are watched informally by every discretionary trader; this replaces the
eyeball read with a fitted, out-of-time-tested probability plus the measured base rate
behind it, and gives M-011 a cross-checked veto rather than a second, correlated rule.
Materiality **Medium**: feeds one veto inside a Medium-materiality screen and is displayed
directly as "the one confirmed edge" on its own tab — not auto-sized, but mis-calibration
here would propagate into the screen that relies on it.

## 3. Data and event definition
Local OHLCV panel (`data/ohlcv.parquet`, ~1,700 names — S&P 500 + Nifty + Digant's own
watchlists, not the 10k+-name scanner universe). Event: close enters ±1 ATR of a level
frozen ≥10 sessions back after being >1 ATR away (no lookahead in the level itself). Label:
a close ≥ level+0.5 ATR (high) or ≤ level−0.5 ATR (low) within 10 sessions. 2,450,784 events
over the full panel history (282s to compute). Region (US/nonUS, from `universe.csv`) gates
whether a drift bucket uses its own region (≥100 events, `DRIFT_MIN_REGION`) or falls back
to global.

## 4. Methodology and alternatives considered
11 features: level-duration dummies (250d/ATH), approach side (`from_above`), retest vs
first test, regime (risk-on/off), relative volume, prior touches, 10-bar range (ATRs),
volatility vs 60d ago, distance to level (ATRs). `is_high` was dropped (constant within a
direction). **Alternative rejected**: a single shared model across both directions was
anti-calibrated on lows — one `dist_atr` weight cannot serve both directions, and approach
side carries first-order signal — so the design was split into two independent per-direction
logistic regressions, each StandardScaler-normalized. Separately, EB-pooled break rates
(duration×direction×kind×regime) and region-aware drift buckets (up10/up20/exp20) are
descriptive base rates, not from the logistic fit.

## 5. Training protocol and overfitting evidence
Per direction: a chronological 18-month (548-day) holdout evaluates AUC and tercile
calibration; the production model is then **refit on the full history including that
holdout** for live scoring. This is a real gap (see VALIDATION.md M-1): the exact weights
scoring today's rows were never themselves out-of-time tested — only an earlier version of
the model, on a now-absorbed holdout, was.

## 6. Performance
| direction | holdout AUC | base rate | n (holdout) | top coefficient |
|---|---|---|---|---|
| highs | 0.722 | 62.2% | 123,183 (22,777) | Distance to level +0.88 |
| lows | 0.738 | 52.9% | 76,817 (11,430) | Distance to level −0.89 |

Calibration terciles (pred→real): highs 40.9→46.1 \| 60.2→60.2 \| 85.4→87.6; lows
32.7→30.8 \| 47.5→43.0 \| 80.1→79.1 — both monotonic and tight. Qualitatively: a level
approached from the far side (momentum) breaks ~85% of the time almost mechanically; a true
test is closer to a coin flip, and true support tests carry a measured +3pp up-drift (Highs
& Lows tab description).

Calibration is genuinely tested, unlike most rule engines here — but it describes the
HOLDOUT-era model, not the production model refit on all data afterward (§5); read Strength
as directionally meaningful, not a certified live probability.

## 7. Assumptions and limitations
Assumptions: a logistic link on 11 additive features (no interactions) captures the
break/hold boundary adequately; the 548-day holdout is representative of current-regime
behaviour; EB pooling with the stock's own record is the right prior-strength tradeoff for
thin-history names. Limitations: the model is overwhelmingly a distance-to-level score
(coefficient ≥7x every other feature) — most of the AUC is one variable; no frozen,
versioned production model exists to audit between runs, since coefficients refit on all
data (holdout included) every run; base rates differ sharply by approach, so reading
Strength without Approach can mislead; thin regions (<100 events) fall back to a global
drift bucket with no flag surfaced.

## 8. Implementation, monitoring, governance
`pipeline/engine_highlow.py`: event collection over the panel → `feat_frame()` builds the
11-feature matrix → per-direction `LogisticRegression(max_iter=1000)` on the chronological
holdout for AUC/calibration (printed to `data/eng_highlow.log`) → refit on all data for
production scoring → pool/drift aggregation → active rows (last 2 sessions, deduplicated
ATH>250d>100d per symbol/direction). No drift/PSI monitoring exists beyond that per-run
printed log. Retrain: no persisted coefficients to refresh (both models refit every run);
quarterly is the tier-2 governance checkpoint to reassess the feature set/holdout design,
not a weight refresh. Solo owner/developer; the anti-calibration fix (§4) is documented in
the code's own docstring.

**Change log** — initial registration 2026-09-03; no prior dated card existed.
2026-09-24 (v1.1): coefficient persistence. Every run appends the per-direction StandardScaler mean/scale, coefficients, intercept, n_events and holdout AUC/Brier on the trailing 548 days, with a sha256 version, to `models/M-012/coef_history.jsonl`. `highlow.json` carries the latest summary under `fit`. Model, features and scored rows are unchanged; the first run's 1,525 rows were byte-identical. First persisted fit: highs AUC 0.716 / Brier 0.200 on n 113,075; lows AUC 0.733 / Brier 0.205 on n 86,925.
