# M-015 — Chart Pattern Scanner — Development Document

Model ID: M-015 · Version: v1 · Owner: Digant · Date: 2026-09-03 · Tier: 4 (Low × Low)
Status: context-only · Code: `pipeline/engine_chartpat.py` · Data: `web/data/chartpat.json`

## 1. Purpose, business need and use
Detects 9 classic chart geometries (flags, pennants, triangles, cups, doubles) at their
formation bar and attaches this detector's OWN measured forward-outcome record, instead of
repeating textbook lore. Context only on the Chart Patterns tab — not a screening input,
not sized, not fed to any other model. Materiality **Low**: 0 of 36 backtested cells beat a
matched control, so no decision currently relies on it.

## 2. Methodology and how built
ATR(14)-scaled zigzag (reversal threshold `ZZ_K=1.5xATR`, tuned down from 3.0 — a 3-ATR
confirmation move inside a 3-ATR-tall pattern would itself BE the breakout, making the
pattern untradeable by construction) turns bars into pivots; each pivot is usable only from
its own confirmation bar, so no detector reads the future into the geometry. Breakout =
close beyond the trigger within `RES_WIN=40` sessions; failure = stop hit first; neither =
unresolved (excluded from `brk_rate`). Pooling: pattern x region hierarchical empirical
Bayes (region needs >=30 resolved events, `REGION_MIN`), then the symbol's own instances
shrunk toward that — a raw own-count rate is never shown.

## 3. Performance and limitations
**0 of 36 backtested cells (9 patterns x outcome cuts) beat a matched control; pennants
measured inverted** (underperform rather than confirm the textbook direction). This is the
honest finding driving the context-only status, not a defect to fix. No held-out/train-test
split beyond the matched-control comparison is documented, and the regime span of the
36-cell result is not detailed in available evidence.

## 4. Classification, frequency, change log
Model · rule: EB-pooled odds per pattern imply forward continuation (T1/T2), still shown as
decision context (T3) even though 0/36 beat controls — hence context-only, not removed.
Scoring daily (`run_all.sh`); retrain n/a (geometry constants set once by design; EB odds
recompute automatically from the full trailing history every run).

**Change log** — initial registration 2026-09-03; no prior dated card existed.
