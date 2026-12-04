# T-011 — FX / Currencies Board — Validation Report (correctness review)

Tool ID: T-011 · Validator: internal model-risk review (lane S) · Date: 2026-09-03
Tier: 4 · Status: n/a (tool — reviewed for correctness, not validated for predictive use;
a deterministic calculator, and the one disclosed backtest is a research aside, not the
tool's own output). Scope: read of `pipeline/engine_fx.py` against its own docstring and
the FX tab's UI copy; the 2020-26 Trend-chip backtest was not independently recomputed.

## Findings
- **Low** — Module docstring says it "fetches ~2y of daily FX from Yahoo", but the actual
  call is gated behind `ALLOW_YF=1` and off by default; live history relies on the
  persisted, TradingView-reseeded parquet. Documentation drift, not a functional defect.
- **Low** — The docstring's "12x11 cross-rate matrix" figure is stale: it predates the
  2026-08-30 Nordic+Warsaw expansion, and the board now spans 27 currencies.
- **Low (classification note)** — The Trend chip carries a disclosed, backtested fade
  implication (t=-6.9). It stays a descriptive statistic under tool·calculator today, but
  is worth reconsidering at the next full classification pass given rule (b).
  **Resolved 2026-10-26 (D-006):** the chip is registered as its own rule model, M-029
  (NOT VALIDATED: the t = −6.9 figure is unreproduced, the pre-registered DXY re-test NULL).

## Conclusion
The cross-rate, momentum, ATR and carry arithmetic read correctly against the code. No
correctness defect was found; the findings are documentation-drift and a forward-looking
classification note, not scoring errors.

## Next-validation trigger
Re-review at 36 months (tier-4 default), or sooner if the Trend chip is ever proposed as a
screening or sizing input.
