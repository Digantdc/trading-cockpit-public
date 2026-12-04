# M-012 — High/Low Retest Strength — Validation Report

Model ID: M-012 · Version validated: v1 · Validator: internal model-risk review (lane S)
Date: 2026-09-03 · Tier: 2 · Scope: initial registration review of the shipped model and
its own printed evidence (`data/eng_highlow.log`), not an independent re-fit. Materials:
`pipeline/engine_highlow.py` source, the engine's run log. No independent re-computation of
AUC/calibration was performed.

## 1. Executive summary
**Purpose**: initial registration validation. **Scope**: the per-direction logistic design,
its holdout evidence, and how it feeds M-011. **Limitations of this validation**: no
independent replication of the fit; the run log is undated in its own text (file mtime
2026-09-01 used as the evidence date). **Conclusion**: the discrimination is real and
better than any other signal on this dashboard, but the exact production weights were never
themselves out-of-time tested (see M-1). **Rating**: FIT FOR LIMITED USE. **Reliance**: on
the engine's own printed log for every number cited. **Findings**: 0 High, 1 Medium, 2 Low.

## 2. Conceptual soundness
Sound, and better-evidenced than most of this dashboard's technical signals: the docstring
itself documents a real design iteration (a single shared model was anti-calibrated on
lows; splitting by direction and adding `from_above` fixed it). Separating the fitted
probability (Strength) from the descriptive EB/drift pools is the right structure.

## 3. Data quality and appropriateness
2,450,784 events from a no-lookahead level definition (frozen ≥10 sessions back) is a large,
sensibly-built sample. The panel is the same ~1,700-name (S&P 500 + Nifty + watchlists) set
used across M-011/Swing/Volume, not the full scanner universe — a coverage limit, not a
defect. Region bucketing (≥100 events) was not independently audited for coverage gaps.

## 4. Implementation review
Code matches the docstring's claims: StandardScaler + `LogisticRegression(max_iter=1000)`,
a chronological (not random) 548-day holdout, and a printed coefficient/AUC audit trail.
Not independently re-run; figures are taken from the engine's own log as printed.

## 5. Findings

| ID | Sev | Observation | Risk if unaddressed | Recommendation |
|---|---|---|---|---|
| M-1 | Medium | Production model refits on ALL data, including the 548-day holdout used to measure AUC (0.72/0.74) and calibration. | The exact weights scoring today's rows were never themselves out-of-time tested — only an earlier, holdout-excluding version was. | Hold out a genuinely unseen recent window from the production refit, or re-measure AUC on a fresh window post-refit. |
| L-1 | Low | No rolling/periodic re-evaluation exists; one historical holdout stands in for ongoing monitoring. | Silent degradation would not be caught between manual reviews. | Add a quarterly rolling-AUC check as part of the tier-2 monitoring cadence. |
| L-2 | Low | Thin regions (<100 events) fall back to a global drift bucket with no flag surfaced to the row consumer. | A thin-region row's up10/up20/exp20 may read as region-specific when it is not. | Carry a `region_thin` flag on affected rows. |

## 6. Rating and reliance
**Rating: FIT FOR LIMITED USE.** May rely on: Strength/"Break 10d" as a directionally
meaningful, better-than-chance signal (holdout AUC 0.72-0.74); its use as M-011's
`quality_dip` veto, exactly as built; the measured approach-side asymmetry (momentum ~85%
vs true-test ~coin-flip) as a qualitative read on its own. May NOT rely on: Strength as a
calibrated probability of the CURRENT production model (calibration was measured on a
holdout since folded into the refit); Strength read without Approach, since one feature
(distance to level) carries most of the discrimination; any use beyond the two named
consumers without re-checking region coverage.

## 7. Conditions
- **C1** (open) — Hold out a genuinely unseen window from the production refit, or
  re-measure AUC/calibration after the refit, to confirm the model actually scoring today.
- **C2** (open) — Add a rolling/periodic re-evaluation rather than one static holdout.
- **C3** (open) — Surface a thin-region flag for drift buckets under 100 events.

## 8. Next-validation trigger
Re-validate at 12 months (tier-2 default), or sooner if C1's re-measurement shows AUC has
drifted materially from 0.72/0.74, or if the feature set changes.
