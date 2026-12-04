# M-013 — Pre-open Gap Board — Validation Report (correctness review)

Model ID: M-013 · Validator: internal model-risk review (lane S) · Date: 2026-09-03
Tier: 4 · Scope: registration review of the shipped board against its own in-code
backtest citations; the 2.1M name-day study was not independently recomputed.

## Findings
- **M-1 (Medium)** — No live scoreboard exists to confirm the historical OPEN-gap edge
  (+1.14%/10d, reversal band) survives on the PREMARKET-indication numbers the live board
  actually shows; the drift between the two is recorded but not yet quantified. *Change:*
  build a forward scoreboard from the `data/gap_history/` snapshots once enough accrue.
- **L-1 (Low)** — Single regime (2018-2026, US only), one board design, no train/test split
  specific to this board. *Change:* none required at Low materiality; note as a caveat.

## Rating: FIT FOR LIMITED USE
**May use**: the reversal bucket (-3..-8% gap, trend intact) and the fade/avoid labelling
for big gap-ups as same-day discretionary context; `gap_atr` over `gap_usd` as the quality
read. **May not use**: as an auto-traded or sized signal — it has no forward scoreboard of
its own, and the live premarket number has not been validated against the backtested open
gap it is evidenced on.

## Next-validation trigger
Re-validate at 36 months (tier-4 default), or sooner once `data/gap_history/` holds enough
sessions to test whether the premarket-read edge matches the backtested open-gap edge.
