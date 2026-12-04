# M-029 · FX Trend chip — Validation status

**Status:** not validated · **Rating:** NOT VALIDATED — fade claim unreproduced; pre-registered DXY
re-test NULL · **Registered:** 2026-10-26 (owner decision D-006) · **Tier:** 4 (Low × Low).

No model validation has been performed. This page records what exists so the rating is not read as
a pass.

| ID | Sev. | Observation | Remediation | Status |
|---|---|---|---|---|
| O-1 | High | The disclosed fade claim (−0.39%/20d, t = −6.9) is not reproducible from any saved script | Closes when the claim is off every surface (C2), or a pre-registered pairs-level test reproduces it | open |
| O-2 | Medium | The only reproducible re-test (DXY 2004-26, `fx_trend_fade_dxy`) is NULL: +0.15pp, CI −0.15 to +0.47pp, q = 0.50 — opposite in sign to a fade | Recorded; re-measured with the basetable | standing |
| O-3 | Low | The figure survives in the Δ1M / ATR and Carry 20d column tooltips (`web/app.js`) | Main session rewords both tooltips | open |

**Use.** CAN rely on the chip as a description of moving-average order. CANNOT rely on it as a forecast
in either direction. Conditions: C1 (standing) no surface presents the chip or extension as a fade
signal until a reproducible pairs-level test passes; C2 (open, due 2026-11-30) remove the figure from
the two tooltips.
