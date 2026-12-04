# M-016 — Candlestick Pattern Scanner — Validation Report (correctness review)

Model ID: M-016 · Validator: internal model-risk review (lane S) · Date: 2026-09-03
Tier: 4 · Scope: registration review of the shipped detector against its own 2026-07-15
audit (as described in the engine and the Candlesticks tab copy); not independently
recomputed.

## Findings
- **L-1 (Low)** — 0 of 15 audited tests survive multiple-testing correction against a
  matched control; edges span only -1.9pp to +1.3pp. *Change:* none required — status is
  correctly context-only; keep the tab's explicit redirect to Highs & Lows/Swing.
- **L-2 (Low)** — Hammer and Three White Soldiers measure INVERTED relative to their
  claimed bullish direction. *Change:* consider flagging these two specifically as
  "measured inverted" in the UI rather than only in the audit record.

## Rating: NOT RELIABLE (as a trading signal)
**May use**: as a descriptive "what shape printed" read only, per the tab's own copy; the
date-clustered, matched-control audit methodology as a template for other pattern
detectors. **May not use**: to trade any of the 13 patterns on `edge10` — 0 of 15 tests
survive correction; never read Hammer or Three White Soldiers as bullish confirmation.

## Next-validation trigger
Re-validate at 36 months (tier-4 default), or immediately if this detector's odds are ever
proposed as a screening or sizing input.
