# M-018 — Volume Climax Base Rates — Development Document

Model ID: M-018 · Version: v1 · Owner: Digant · Date: 2026-09-03 · Tier: 4 (Low × Low)
Status: production-context · Code: `pipeline/engine_volume.py` · Data: `web/data/volume.json`

## 1. Purpose, business need and use
Flags record-volume bars (quarter/year/all-time — HVQ/HVY/HVE) and attaches an EB-pooled,
region-aware forward base rate for what similar events did next, so "the biggest volume bar
in months" gets a measured continuation/reversal context instead of an assumed one. Volume
Climax tab context only — not a screen, not sized, not fed to any other model. Materiality
**Low**.

## 2. Methodology and how built
Tier (highest reached): HVE if `volume >= emax` (expanding all-time max) and >=400 bars
(`HVE_MIN_BARS`, avoiding a spurious call on short-history names); else HVY if
`volume >= ymax` (prior 252-session max); else HVQ (`volume >= qmax`, prior 63-session
max) — all computed with the current bar excluded (`.shift(1)`), so the definition is
lookahead-free by construction. One row per event within the trailing `ACTIVE_WIN=252`
sessions. Bar type from close location (`_bar_type`: accum/distrib/neutral); nearest MA
within 1 ATR (`_near_ma`). Forward base rates pooled hierarchically (own -> region
[>=30 events, `REGION_EXP_MIN`] -> global), same structure as `engine_highlow.py`, capped
at `POOL_SAMPLE=200,000` events. Frozen field-schema contract: `pipeline/VOLUME_SPEC.md`.

## 3. Performance and limitations
The event definition is clean and no-lookahead. Region matters materially (Korean climaxes
resolve far more bearishly than US or Taiwanese ones, per the tab's own copy) — but **no
held-out/train-test evaluation of the pooled base rates themselves was found** in reviewed
evidence; `VOLUME_SPEC.md` is a build/schema contract, not a backtest. Region-conditioned
rates fall back to global below 30 events with no thin-region flag surfaced.

## 4. Classification, frequency, change log
Model · ml (empirical-Bayes): pooled base rates estimate forward continuation odds (T1/T2)
and are shown as decision context (T3); production-context, not a screen input. Scoring
daily (`run_all.sh`); retrain n/a (EB pools recompute automatically from the trailing
252-session window every run; no persisted coefficients).

**Change log** — initial registration 2026-09-03; no prior dated card or backtest existed.
