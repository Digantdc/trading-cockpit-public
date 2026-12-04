# M-019 — Realized-Volatility Forecaster — Validation Report

Model ID: M-019 · Date: 2026-09-04 · Validator: self-validated during build (lane H) ·
Rating: FIT WITH CONDITIONS

## Scope
Independent re-derivation was not performed by a separate session/role (condition C2 in
MODEL_CARD.json); this is a same-session self-validation against the build-validate-models
7-lane checklist, not an arm's-length review.

## Findings
No High findings. Medium: (1) no monitoring plan designed yet, required before live
wiring; (2) independent replication still open; (3) sample is 300 liquid US names only —
do not extrapolate to illiquid or non-US symbols without re-validating. Low: (1) GARCH(1,1)
not raced — `arch` not installed; (2) "h trading days" are printed bars, not calendar days.

## Conclusion
FIT WITH CONDITIONS for the reported out-of-sample comparison itself (QLIKE/MSE/DM tables
are reproducible and conceptually sound); NOT FIT for live decision use until C1-C3 in
MODEL_CARD.json close. See that file's `validation` block for the full reliance statement.
