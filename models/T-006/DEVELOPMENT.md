# T-006 — Options tag audit harness · Development

**ID** T-006 · **Class** Tool · report (validation harness) · **Status** production · **Version** v1 (2026-08-14)
**Code** `pipeline/engine_options_audit.py` → `web/data/options_audit.json` · **Region** US · **Owner** Digant

## 1. Purpose and use

Give the options tab the audit every other tab already had: measure each shipped strategy threshold against a
defensible forward outcome, and **retire the ones that cannot beat doing nothing**.

Its role is governance, not signalling. Its numbers set and retired the thresholds in **M-004** and **M-005**,
and **M-006** reads `options_audit.json` directly to decide which Option Pricer cells may be heat-shaded. It is not
fetched by `app.js`; its figures reach the UI as hard-quoted tooltip text and via `option_lenses.json`.

## 2. Data and inputs

`data/iv_history.parquet` (T-007) for `iv30`, and the dashboard OHLCV panel for realised vol. Everything else
the tags use — spread, straddle price, open interest, expected move — is **unobservable historically** and is
excluded rather than approximated.

## 3. Methodology

**Outcome.** `vol_pnl = iv30(t) − realised vol(t+1 … t+FWD)`, `FWD = 21` sessions, in annualised vol points:
what a variance seller captures and a buyer pays, before costs. Direction is deliberately **not** the outcome —
a delta-hedged premium trade is specifically not betting on it.

**Baseline.** Each rule is scored as its conditional mean `vol_pnl` **minus the unconditional baseline over the
same rows** (+1.33 on the published panel). The variance risk premium makes the baseline already positive, so
"sell_premium made money" is not evidence of anything: a rule must beat **always selling**. Buy-side rules are
sign-flipped so positive always means the rule beat its always-on alternative.

**Inference.** Moving-block bootstrap, `BLOCK` = 21-day blocks over **DATES**, `BOOT` = 2,000 reps, 95%
percentile CI — because overlapping 21-session forward windows across hundreds of cross-correlated names are
far from independent. The i.i.d. version of this test is exactly what once passed six candlestick patterns
that later proved to be noise.

**Reconstruction.** Percentile fields are rebuilt from raw IV over `PCT_WIN` = 252 with `RV_WIN` = 20 to match
the engine's `rv20`. Below `MIN_ROWS` = 5,000 the harness reports "insufficient", never a verdict.

## 4. How it was built

`pipeline/engine_options_audit.py` → `web/data/options_audit.json`:
`{as_of, method, baseline_vol_pnl, n_symbol_days, n_symbols, rows[{rule, n, side, conditional_vol_pnl,
edge_vol_pts, ci95, verdict, note}]}`. Run from `run_options.sh`. The `method` string carries the design and
the *WHAT CANNOT BE AUDITED* list verbatim, so the limits travel with the numbers.

## 5. Assumptions and limitations

`iv30` on the underlying stands in for the premium a seller would have received · close-to-close realised vol
over 21 sessions is what the seller delivers against · 21-day date blocks capture the induced dependence · no
regime change between the audit window and live use.

Limits: **~11 months, one vol regime, no chronological split** · **eight rules, no multiplicity correction**
(the dashboard applies BH everywhere else) · `exp_move`, `straddle_edge`, `atm_spread_pct` and `oi_total` are
not reconstructible, so `avoid_illiquid` is untestable and `long_premium` only partly testable · survivorship
in the IV panel flatters short-vol results · `vol_pnl` is an **upper bound** on a real delta-hedged short.

## 6. Testing done (correctness)

The estimator was read against its own output and cross-checked against an independent implementation:
`valuation-models/option_lenses_validate.py` reproduces the same four house cells on a wider 297,173
symbol-day panel with the **same sign and overlapping CIs** — e.g. `VRP > 8`: +1.91 [+0.69, +3.33] there vs
**+1.27 [+0.54, +2.07]** here. The difference is expected: the house panel drops every row without a strict
252-session percentile and loses its first year.

## 7. Published run (`web/data/options_audit.json`, as_of 2026-07-31)

Panel **141,296 symbol-days / 604 names**, baseline **+1.33** vol pts.

| Rule | n | Edge | 95% CI | Verdict |
|---|---:|---:|---|---|
| `sell_premium` (VRP>8 & RV%ile>60) | 6,662 | +2.69 | [+0.26, +4.49] | EDGE |
| leg: VRP > 8 alone | 38,147 | +1.27 | [+0.54, +2.07] | EDGE |
| leg: RV %ile > 60 alone | 68,056 | +0.01 | [−0.63, +0.66] | none → **retired a shipped threshold** |
| `long_premium` vol leg (VRP < 2) | 61,308 | +0.72 | [+0.35, +1.11] | EDGE (partial) |
| IV %ile ≤ 10 (buy) | 7,516 | +2.76 | [+1.57, +4.53] | EDGE |
| IV %ile ≥ 90 (sell) | 27,381 | +1.79 | [+0.19, +2.98] | EDGE |
| IV rank ≥ 80 (desk default) | 10,616 | +0.68 | [−2.80, +4.08] | none |
| RV %ile ≥ 80 (old proxy) | 33,510 | +0.01 | [−1.22, +1.25] | none |

**5 of 8 EDGE · 1 threshold retired.** Note that the industry-default `IV rank ≥ 80` trigger does not clear
its own baseline.

## 8. Classification reasoning (T0-T3)

T0 passes (a block-bootstrap design over overlapping windows is not simple arithmetic), but **T1 fails**: the
harness measures what already happened — a conditional mean and its bootstrap CI over a closed sample — and
forecasts nothing. First "no" stops the test ⇒ **Tool · report**. The thresholds it *tuned* are carded as
models (M-004, M-005), which is the correct place for the fitted-parameter risk.

## 9. Frequency and operations

**Scoring** nominally daily via `run_options.sh`; in practice the published run is refreshed only when the IV
history has extended materially (current run is a month behind its own input). **Data refresh** daily ·
**Retrain** n/a (no fitted parameters) · **Revalidation** 24m · **Monitoring** re-run when the IV history
covers a second vol regime, then re-read M-004's thresholds against the new output.

## 10. Change log

| Version | Date | Change |
|---|---|---|
| v1 | 2026-08-14 | Built the moment `fetch_iv_history.py` made an IV time series available. Retired `sell_premium`'s RV-percentile leg (+0.01) and starred the IV-percentile columns. |
