# M-018 — Volume Climax Base Rates — Validation Report (correctness review)

Model ID: M-018 · Validator: internal model-risk review (lane S) · Date: 2026-09-03
Tier: 4 · Scope: registration review of the event definition and pooling logic against
`pipeline/engine_volume.py` and `VOLUME_SPEC.md`; no backtest document for the pooled base
rates was located, so none was independently recomputed.

## Findings
- **M-1 (Medium)** — No held-out/train-test evaluation of the pooled forward base rates
  (e.g. Base Up20 by tier x type x trend x region) was found; `VOLUME_SPEC.md` documents
  the build/field contract, not a performance study. *Change:* run and document a held-out
  test analogous to `engine_highlow.py`'s (M-012) holdout before any decision use.
- **L-1 (Low)** — Region-conditioned rates fall back to global below 30 events
  (`REGION_EXP_MIN`) with no flag surfaced on the row. *Change:* add a thin-region flag.

## Rating: NOT VALIDATED
The event definition (record-volume tiering, no lookahead) is sound; the absence of a
backtest is the finding here, not evidence of failure. **May use**: tier, bar type and MA
context as a purely descriptive flag. **May not use**: the pooled base rate to screen, rank
or size, and do not assume the region effect is stable without a dated, quantified study.

## Next-validation trigger
Re-validate once a held-out test of the pooled base rates exists (condition M-1), or at 36
months (tier-4 default) otherwise.
