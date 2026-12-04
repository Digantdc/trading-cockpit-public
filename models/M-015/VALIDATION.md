# M-015 — Chart Pattern Scanner — Validation Report (correctness review)

Model ID: M-015 · Validator: internal model-risk review (lane S) · Date: 2026-09-03
Tier: 4 · Scope: registration review against the engine's own in-code backtest
methodology; the 36-cell result was not independently recomputed.

## Findings
- **L-1 (Low)** — 0 of 36 backtested cells (9 patterns x outcome cuts) beat a matched
  control; pennants measured inverted. *Change:* none required — status is correctly
  context-only; keep the odds framed as descriptive, never as a signal.
- **L-2 (Low)** — No train/test split beyond the matched-control comparison is documented;
  regime span of the 36-cell result is unclear. *Change:* if this detector is ever
  reconsidered for decision use, run a dated, regime-labelled re-test first.

## Rating: NOT RELIABLE (as a trading signal)
**May use**: as a descriptive "what shape printed" read, exactly as labelled. **May not
use**: to trade any of the 9 patterns on the odds shown, and never read pennants as
continuation — they measured inverted against their own control.

## Next-validation trigger
Re-validate at 36 months (tier-4 default), or immediately if anyone proposes using this
detector's odds as a screening or sizing input.
