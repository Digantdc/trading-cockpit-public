# T-010 — Macro Gauges — Validation Report (correctness review)

Tool ID: T-010 · Validator: internal model-risk review (lane S) · Date: 2026-09-03
Tier: 4 · Status: n/a (tool — reviewed for correctness, not validated for predictive use;
a data-restatement and ratio pipeline, not a forecast). Scope: read of
`pipeline/engine_macro.py` and its downstream use by M-009.

## Findings
- **Medium** — M-009 reads this engine's US13W as its risk-free input, falling back to
  US02Y then to 0. A silent drop to r=0 (both sources stale or missing) carries no visible
  flag on either the Macro or Option Pricer tab, understating longer-dated option value with no
  warning to the user.
- **Low** — Foreign (non-US) 10Y government yields have no free daily source; disclosed in
  the engine's own method footnote, but per-country rate context stays incomplete for
  Korea/Taiwan/Japan/HK/India.
- **Low** — Yahoo is correctly gated behind `ALLOW_YF=1` (off by default) but no visible UI
  flag distinguishes a TV-sourced value from a Yahoo-emergency-sourced one if the switch is
  left on after an emergency use.

## Conclusion
The instrument fetch and regime-ratio arithmetic are correct as read against the code, and
the Yahoo gate is a genuinely good control, not a defect. The open risk is the SILENT
fallback chain feeding M-009 — worth a visible flag, not a redesign.

## Next-validation trigger
Re-review at 36 months (tier-4 default), or immediately if M-009's risk-free input is ever
observed at r=0 in production.
