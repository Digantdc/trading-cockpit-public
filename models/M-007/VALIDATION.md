# M-007 — Wing pricing: SHAPE × VOL — Validation Report

**Model ID** M-007 · **Version validated** v1 · **Validator** In-engine measurement review (Digant)
**Date** 2026-08-13 · **Rating** FIT FOR LIMITED USE

## 1. Scope
Full review of the SHAPE × VOL decomposition as shipped in `pipeline/engine_options_wings.py`: the
driftless-GBM null, the regime-normalisation, the moving-block bootstrap, the exclusion rules
(`deal_pinned`, `drift_driven`), and the verdict thresholds. This is an in-engine measurement
review, not an independent third-party replication — no separate validator re-derived the pipeline
from a clean checkout. Not in scope: a forward P&L test (none exists yet — see Medium-1) and per-name statistical support
(none is claimed).

## 2. Replication / evidence reviewed
`engine_options_wings.py` header and code; the pooled SHAPE/VOL bootstrap output logged on the
2026-08-13 and 2026-08-31 runs; `models/M-007/export_outputs.py` and its exclusion logic;
`OPTIONS_ASSESSMENT.md`; `valuation-models/OPTION_MODELS_ASSESSMENT.md` (wing edge cited as
"measured support", 126 names). The 2026-08-31 pooled re-run was compared against the 2026-08-13
headline as a self-replication check (up wing 2.05 [1.73, 2.39] vs 2.07 [1.75, 2.46]; down 1.94 vs
1.91) — both within the reported CIs.

## 3. Findings by severity
**Medium (3)**
1. No forward P&L test exists; the measured object is a barrier-touch frequency, not a return.
   Establishing that buying these wings earns money needs historical option chains, which this
   project only began banking 2026-08-29. *Change needed*: run a forward test once the chain store
   has depth (tracked as M-008 condition C1; the same store would serve M-007).
2. Per-name `wing_edge` carries no confidence interval — only the pooled figures are bootstrapped —
   yet the ranked list is read and acted on per name. *Change needed*: ship a per-name uncertainty
   signal (bootstrap CI, or at minimum an `n_obs`-scaled shrinkage) before per-name ranking is relied
   on for structure choice.
3. `verdict()` runs the liquidity gate before the drift test, so a name that is both illiquid and
   drift-driven is labelled `untradeable` rather than `drift_driven` and keeps a high `wing_edge`.
   The outputs exporter re-applies the drift rule as a workaround; the engine itself does not.
   *Change needed*: reorder the two tests inside `verdict()`.

**Low (4)**
1. The 1.5sd barrier fails the both-wings discriminating test (down-wing CI includes 1) and must
   not be read as a tail statement — correctly disclosed in the card, but easy to miss on the raw
   output file, which carries the number with no accompanying flag.
2. No sensitivity test has been run on `LOOKBACK`, `MIN_OBS`, or the 20-day `σ_then` window.
3. No stored history of the pooled SHAPE/VOL series — drift over months must be read from run logs
   rather than a time series.
4. Single-owner development with no independent code review before this validation.

**High**: none.

## 4. Rating
**FIT FOR LIMITED USE.** The pooled fat-tail claim is measured to this platform's bootstrap
standard and survives the both-wings discriminating test at the two barriers that matter (2.0sd,
2.5sd). Nothing here supports a claim that buying wings makes money, and no per-name figure carries
statistical support — both are read as limitations on use, not as reasons to withhold the pooled
finding.

## 5. Reliance
**May use**: reading whether a name's 2sd wing is dear or cheap versus its own tape, alongside the
verdict word; the structure nudge inside Options Picks (M-005) at the 1.3/0.8 thresholds; the
pooled SHAPE table as evidence that far-OTM wings on this panel were underpriced over 2023-26.
**May not use**: sizing, entering or exiting a trade off `wing_edge`; ranking a single name on its
own `wing_edge` as if it carried a confidence interval; reading the 1.5sd row as a tail statement;
applying the model to deal-pinned or drift-driven names, which the engine excludes for a reason;
treating a European option as paid off by a touch (the barrier statistic is American-style).

## 6. Conditions
- **C1** (done): every surface carrying `wing_edge` states it is a pricing diagnostic, not a sizing
  signal.
- **C2** (open, worked around in the exporter): move the drift test ahead of the liquidity gate in
  `verdict()`.
- **C3** (open): ship a per-name uncertainty signal before any per-name ranking is acted on.
- **C4** (open): re-run the pooled measurement on a second regime once the panel spans one, and
  re-tune the 1.5/0.8 verdict thresholds on that re-audit.

## 7. Next-validation trigger
Scheduled: 24 months from 2026-08-13, or sooner on either of: (a) the option-chain history store
gains enough depth to attempt the forward P&L test in C1, which would materially change this
rating; (b) the panel accumulates a second volatility regime, triggering the re-audit in C4.
