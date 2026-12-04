# M-014 — Swing Setup Score — Validation Report (correctness review)

Model ID: M-014 · Validator: internal model-risk review (lane S) · Date: 2026-09-03
Tier: 3 · Scope: registration review of the shipped, already-downgraded score against the
inventory's recorded history; the out-of-sample sign-flip test was not independently
reproduced.

## Findings
- **H-1 (High, already mitigated)** — The composite sign-flips out-of-sample and was
  already removed from the one screen that used it (M-011), 2026-08-15. Status correctly
  reads "retired to heuristic", not production; no further change needed beyond keeping it
  out of any screen.
- **L-1 (Low)** — The in-sample decile separation that justified the 2026-07 re-weight
  (56.9% vs 51.8% up-rate) was itself modest, before any out-of-sample decay. *Change:*
  none required at Low materiality; noted as context for any future reinstatement decision.

## Rating: NOT RELIABLE (for screening/ranking use)
**May use**: as descriptive, per-symbol component context (which of RS/vol-expansion/
pullback is elevated) on its own tab. **May not use**: to screen, rank, or size — it
sign-flips out-of-sample and was already removed from M-011 for exactly this reason; do
not assume the in-sample decile separation generalizes forward.

## Next-validation trigger
Re-validate at 24 months (tier-3 default), or immediately if anyone proposes reinstating
it as a screening input — a genuine held-out test and a diagnosis of the sign-flip failure
mode would be required first.
