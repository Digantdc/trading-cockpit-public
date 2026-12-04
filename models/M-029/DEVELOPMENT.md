# M-029 · FX Trend chip (SMA 50/200 state) — Development Document

**ID** M-029 · **version** v1 (registered 2026-10-26) · **owner** Digant · **class** model · rule
(owner override, D-006) · **tier** 4 (Low × Low) · **status** context-only, not validated ·
**code** `pipeline/engine_fx.py` `build_row()` (field `trend`) · **upstream** T-011 FX / Currencies Board.

## 1. Why this entry exists
Owner decision **D-006** (2026-10-26): split the FX board. T-011 stays a tool · calculator; its Trend
chip is registered here as its own rule model, because the chip was disclosed as a backtested **fade**
signal ("currencies that strengthened gave back −0.39% over the next 20 sessions, t = −6.9, hit 43.5%,
2020-26 liquid pairs, per-currency demeaned, date-clustered bootstrap" — T-011 DEVELOPMENT.md §3, as
registered 2026-09-03 from the FX tab's own copy). Under policy rule (b) a backtested signal is a model.

## 2. What the chip computes (unchanged by this registration)
Per FX board row (26 currencies × vs USD / SGD / INR = 78 rows): SMA50 and SMA200 of the cross's daily
level. **up** = last > SMA50 > SMA200; **down** = last < SMA50 < SMA200; **flat** otherwise, or when fewer
than 200 sessions exist. 50 and 200 are conventions, not fitted. On fx.json as_of 2026-10-23: 32 up,
28 flat, 18 down.

## 3. Classification
The rule alone is a fixed moving-average order test, so T0 (complex) is **no** and the test outcome is
*tool*. The disclosed fade reading is a claim about the next 20 sessions (T1, T2), and it invites a
trade (T3). The owner's override (`classification.override`, D-006) governs it as a rule model; the
engine keeps `test_class = tool` beside the effective class so the disagreement stays visible.
`fitted_to_data = false`: nothing is tuned.

## 4. Evidence
- **The t = −6.9 claim is not reproducible.** No saved script in the estate produces it
  (`pipeline/engine_fx_insights.py` lists it under `unreproduced`; `pipeline/baserates/fx.py` docstring).
- **Pre-registered replacement test** `fx_trend_fade_dxy` (rule frozen 2026-09-25, hash d4a3dded):
  when DXY's chip reads up, DXY's next-21-session change is below its all-days average. Measured
  2026-10-20 (`data/insights_basetable_fx.json`): mean +0.236% vs all-days +0.083%, difference
  **+0.15pp** (the wrong sign for a fade), 95% CI −0.15 to +0.47pp, p = 0.31, BH q = 0.50,
  n = 1,718 days (115 non-overlapping, 31 episodes), 2004-01-02 → 2026-09-18, halves +0.36 / −0.01pp.
  Label **NULL**. It tests DXY only, so the pairs-level claim is untested rather than refuted.

## 5. Frequency
Daily with the board (`run_all.sh` 22:30 SGT). Retrain n/a. Re-validation 36 months (tier 4) or on a
trigger; the DXY test re-measures with the Macro insight basetable.

## 6. Change log
| Version | Date | Change |
|---|---|---|
| v1 | 2026-10-26 | Registered as its own rule model, split from T-011 (D-006); rule unchanged |
