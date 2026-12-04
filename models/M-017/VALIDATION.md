# M-017 — MA Support/Resistance Episodes — Validation Report (correctness review)

Model ID: M-017 · Validator: internal model-risk review (lane S) · Date: 2026-09-03
Tier: 4 · Scope: registration review against the engine and the Moving Averages tab's own
UI copy describing the stack backtest; the 1.2M-symbol-day test was not independently
recomputed.

## Findings
- **L-1 (Low)** — The stack-alignment classifier is correctly retired as a signal
  (~1.2M symbol-day null/inverse result) but is still displayed as a browsing filter.
  *Change:* none required — the UI framing (descriptor, not edge) is the control; keep it
  explicit.
- **L-2 (Low)** — Episode-level Hold/Up/Exp odds have not been independently re-tested in
  this review. *Change:* if ever proposed as a screening input, run a dedicated
  out-of-sample test first.

## Rating: NOT RELIABLE (as a trend-following signal)
**May use**: MA-test episode flags and their EB-blended held-rate odds as descriptive
context; the stack bucket to browse/filter by trend structure. **May not use**: the stack
bucket as an entry edge — tested and retired; do not assume bull stacks continue or bear
stacks keep falling.

## Next-validation trigger
Re-validate at 36 months (tier-4 default), or immediately if the episode-level odds are
proposed as a screening input.
