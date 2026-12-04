# M-020 — Crash-Odds Model — Validation Report

Model ID: M-020 · Date: 2026-09-04 · Validator: self-validated during build (lane J) ·
Rating: NOT RELIABLE

## Scope
Same-session self-validation against the build-validate-models 7-lane checklist, not an
arm's-length review (independent replication is open condition C3 in MODEL_CARD.json). Numbers
are taken directly from `state/crash_model/run.log` and cross-checked against
`data/crash_odds.parquet`; no independent re-implementation, and training was not re-run.

## Findings
High: (1) purged out-of-fold AUC is 0.5517 (Brier 0.14259, within 0.0016 of the naive
constant-base-rate Brier of ~0.1442) — no material discriminative power once look-ahead is
purged; blocks any use. Medium: (2) the gate step's chronological split lacks the 12-month
embargo the final OOF calibration applies to overlapping 252-day-forward labels, which plausibly
explains why gate (AUC 0.7218, still a loss to the 0.7250 baseline) looked more competitive than
purged OOF; (3) survivorship — only 0.21% of panel symbols end more than 30 days before the
panel's max date, so measured P(crash) is a lower bound, not an absolute rate. Low: (4)
p_crash_12m is degenerate — isotonic calibration produces only 34 distinct values and pins 60.2%
of the scored universe (4,986/8,279 names) at a single floor probability (0.1545); (5)
hyperparameters and feature set are inherited unchanged from Moonshot's bake-off, not freshly
searched or VIF-pruned for this panel (flagged as a v1.1 follow-up in the module docstring).

## Conclusion
NOT RELIABLE for any use. Correctly retired at v1 — not wired into any tab, screen, run script or
decision. See MODEL_CARD.json `validation` block for the full reliance statement and the
conditions (C1-C3) a v2 attempt would need to close, starting with re-running the gate itself
under the same embargo as the purged OOF stage.
