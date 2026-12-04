# T-008 — IBD Scoreboard — Validation Report (correctness review)

Tool ID: T-008 · Validator: internal model-risk review (lane S) · Date: 2026-09-03
Tier: 4 · Status: n/a (tool — reviewed for correctness, not validated for predictive use;
it reports realized outcomes of a third party's calls, not a dashboard-generated forecast).
Scope: read of `pipeline/engine_ibd.py` against its own documented anchoring/horizon rules.

## Findings
- **Medium** — Two price sources (main OHLCV panel, IBKR-sourced IBD store) are blended by
  a "deeper store wins unless stale" rule; no reconciliation check between their
  adjustment bases was found, so a silent disagreement on overlapping names would not be
  caught.
- **Low** — `IBD_GICS` is a hand-maintained sector dict for names outside `universe.csv`; a
  newly-flagged name shows no verified sector until manually patched.
- **Low** — Sector alpha subtracts the raw SPDR ETF return rather than a beta-adjusted
  sector return, so it can conflate sector beta with stock-specific performance.

## Conclusion
The no-lookahead anchoring rule and null-until-elapsed horizon handling are correctly
implemented and read as documented against the live output schema. No correctness defect
was found in the core scoring logic; the findings above are data-reconciliation and
attribution-precision gaps, not scoring errors.

## Next-validation trigger
Re-review at 36 months (tier-4 default), or sooner if the two price sources are found to
disagree materially on a spot check.
