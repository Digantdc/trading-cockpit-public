# M-006 — Option Lens Suite V/E/S/T/F/X · Development

**ID** M-006 · **Class** Model · ml · **Status** production (4 of 6 registered cells hold on the test half)
**Version** v1 (2026-09-02) · **Code** `pipeline/engine_option_lenses.py` → `web/data/option_lenses.json`
(merged onto `models.json` rows with an `ol_` prefix) · **Region** US · **Owner** Digant

## 1. Purpose and use

Ask the option market six questions and answer each in **one comparable shape**:

> IMPLIED (what the option price charges) − DELIVERED (what the underlying has done or is forecast to do)
> = **HURDLE**, positive meaning the option charges more → ranked as `h_pct` inside its own lens → a one-word **Read**.

| Lens | Question | Hurdle |
|---|---|---|
| **V** Vol | What vol is the option charging, and what is the stock forecast to deliver over the same 21 sessions? | `vol_hurdle` |
| **E** Event | What earnings-day move is the chain charging vs what this name has actually printed? | `event_hurdle` |
| **S** Skew & tails | What probability does the surface put on ±10%, and how often has it happened? | `tail_dn/up_hurdle` |
| **T** Term & reversion | Where is IV against its own one-year mean, and where does its AR(1) expect it in 21 sessions? | `reversion_hurdle` |
| **F** Surface | Does any listed contract sit off this name's own smile? | `surface_hurdle` |
| **X** Exercise & carry | What do early exercise, the dividend and the greeks cost to carry? | *(ruler — never a verdict)* |

Read on the Option Pricer lens dropdown and as `ol_*` columns and chips on the options grid. V and T are ranking
inputs for the 5% options sleeve; **E, S and F carry no heat and no verdict**; X is explicitly a ruler.

## 2. Business need

The shipped VRP compares implied vol with **past** realised vol. Measured on a held-out year, naive `rv20` has
a Mincer-Zarnowitz slope of **0.759** with a **+10.49** intercept — it under-reacts so badly that the raw VRP
is a biased hurdle by construction. The sleeve needed a delivered-vol benchmark aligned to the **same 21
sessions the seller is short**, and a way to see when a name's IV is simply mean-reverting rather than
mispriced.

## 3. Data and inputs

Everything is on disk: **no network call and no billed request.**

| Source | Used for | Caveats |
|---|---|---|
| `web/data/models.json` (M-009) | greeks, smile fits, density for S / F / X | per-contract books have persisted 3 sessions |
| `web/data/options.json` + `oi.json` (T-005) | `iv30`, `vrp`, `iv_pctile`, ATM spread, sampled OI, contract volume | IV on 614 of 4,021 rows; OI sampled and EOD |
| `web/data/options_wings.json` (M-007) | `wing_edge` displayed inside lens S | a pricing diagnostic, 126 names |
| `data/iv_history.parquet` (T-007) | AR(1) reversion, `iv_pctile`, the validation panel | 312,967 rows / 621 names from 2024-08-14; **no delisted backfill** |
| Dashboard OHLCV panel | Yang-Zhang realised vol for the HAR regressors and the forward outcome | survivorship-biased |

## 4. Methodology

**V — Vol.** `vol_hurdle = iv30 − rv_fcst`, where `rv_fcst` is a **pooled HAR-RV OLS** (Corsi):
`fwd21 RV ~ a + b1·RV_1d + b5·RV_5d + b22·RV_22d`, fitted across every name, with **EWMA(0.94)** where the
regressors cannot be built.

**E — Event.** Earnings-day IV from a two-expiry decomposition, minus the empirical mean earnings-day move.

**S — Skew & tails.** Breeden-Litzenberger risk-neutral P(±10%) from the smile, minus the realised frequency.

**T — Term & reversion.** Per name, a **demeaned AR(1)** on 252 sessions of its own IV:
`φ = Σ(x−m)(x_lag−m) / Σ(x_lag−m)²`, `iv_exp_21d = m + (iv−m)·φ²¹`, `reversion_hurdle = iv30 − iv_exp_21d`.

**F — Surface.** The residual of each listed contract off a quadratic smile fitted to that name's strikes.

**X — Exercise & carry.** American early-exercise premium, dividend carry, theta/vega. A ruler by design.

**Gate.** Checked **before** any lens and overriding every Read: `GATE_SPREAD_MAX` 8.0%, `GATE_OI_MIN` 2,000,
`GATE_VOL_MIN` 200. A missing spread is `unknown`, never `failed`.

**Deliberate omission:** no theoretical price is shown against a market price anywhere — that is the
fair-value mistake in options clothing; it restates the vol input and reads as a signal.

## 5. How it was built

`pipeline/engine_option_lenses.py`:
`har_forecast()` (`HAR_LAGS` (1,5,22), `HAR_YEARS` 3 with `HAR_TRAIN_YEARS` 2 held out for an in-run R²,
`RV_CLIP` (1,300), `FCST_CLIP` (1,200), `EWMA_LAMBDA` 0.94) · `iv_reversion()` (`AR_WINDOW` 252,
`AR_MIN_OBS` 120, `PHI_CLIP` (0.5, 0.999)) · `build_gate()` · `read_vol` / `read_event` / `read_skew` /
`read_term` / `read_surface` · `lens_meta()` · `_rev_shrink()`. `FWD` = 21 throughout.

**Heat is not a code constant.** `lens_meta()` reads `valuation-models/option_lenses_validation.json` and
`web/data/options_audit.json` and shades **only** cells whose tier is `edge` — currently five. A cell cannot be
shaded without a banked result.

## 6. Assumptions

1. One pooled HAR regression fairly approximates per-name vol dynamics across a 614-name cross-section.
2. A HAR forecast of close-to-close realised vol is comparable, in vol points, with a 30-day constant-maturity
   **model** IV on the underlying — no strike, expiry, spread or roll on either side.
3. Each name's IV is a stationary mean-reverting AR(1) over 252 sessions with φ bounded to (0.5, 0.999).
4. The past 24 months of IV are informative about the next 21 sessions (no regime change under the forecast).
5. A cell that keeps edge on a chronological test half **within one regime** is more trustworthy than one that
   does not — the tier rule tests stability, not generality.

## 7. Limitations

- **E, S and F have no measurement of any kind** and, on 20-23% coverage, cannot be tested until the chain
  books and an earnings season have accrued (~Nov 2026 for E; 3-12 months for S and F).
- The frozen HAR forecast runs **−1.34 vol pts** against the realised outcome on the validation panel
  (`rv20` −0.37), so a `hurdle > 8` line is really **~6.7 points of true richness** — **not** comparable with
  the VRP's 8 without that adjustment.
- The **deployed coefficients are re-fitted every run** and differ materially from the validated frozen set
  (const 7.48 vs 10.13; RV_1d 0.121 vs 0.033). *Update 2026-09-24:* the refit now ships only if it beats the
  frozen set on held-out RMSE, and much of this gap is a regressor-definition difference (Yang-Zhang vs
  close-to-close), not drift. See VALIDATION.md §8.
- The AR(1) reversion hurdle **over-promises size by ~31%** (MZ slope 0.69) and is displayed unshrunk.
- `iv30` is a model IV on the underlying, so every vol-point figure is an upper bound on a real delta-hedged
  position.
- Survivorship: the IV history holds only today's options universe — the bias that most flatters short-vol edges.
- One vol shock in 24 months (2025-03) and it sits entirely in the **train** half.

## 8. Testing done

`valuation-models/option_lenses_validate.py` — a **pre-registered** grid (registered 2026-09-02 before any
scoring; no candidate added afterwards) over **297,173 symbol-days / 614 US names / 2024-08-14 → 2026-08-03**,
unconditional baseline `vol_pnl` **+0.38**, chronological split at 2025-08-23, 21-day moving-block bootstrap
over **dates**, 2,000 reps, Benjamini-Hochberg q0.10.

**(1) Forecaster race** (held-out year; DM t > 1.96 beats naive):

| Forecaster | MZ intercept | MZ slope | R² | RMSE | QLIKE | DM t (SE) |
|---|---:|---:|---:|---:|---:|---:|
| naive_rv20 | +10.49 | 0.759 | 0.563 | 17.87 | 8.4933 | — |
| ewma94 | +7.64 | 0.824 | 0.614 | **16.34** | 8.3634 | **9.62** |
| har | −3.65 | **1.167** | 0.577 | 16.91 | **8.3429** | 2.42 |

HAR coefficients used for the panel hurdle were **frozen** on 2021-08-14 → 2024-08-14 (n 443,884) —
`const +10.132 · RV_1d +0.033 · RV_5d +0.094 · RV_22d +0.589` — entirely before the IV history starts, so every
panel row is out-of-sample.

**(2) Rank IC vs `vol_pnl`** (Spearman within date, Newey-West lag 21):

| Predictor | Full IC | t | % dates > 0 | Train | Test |
|---|---:|---:|---:|---:|---:|
| `hurdle_har` | **0.1259** | 9.5 | 90% | 0.1306 | 0.1207 |
| `vrp` | 0.1026 | 7.58 | 89% | 0.1006 | 0.1049 |
| `rev_pred → fwd_iv_chg` | **−0.4406** | −12.33 | 1% | −0.4842 | −0.4165 |

MZ regression of the actual 21-session IV change on the AR(1)-implied change: **slope 0.69**, intercept +1.12,
R² 0.2461 — IV gives back about 69% of what the AR(1) promises.

**(3) Cells** — tier `edge` requires the **test-half** CI to exclude zero in the trade direction **and** the
train half to agree in sign:

| Cell | Test edge | Test CI | Train | Tier |
|---|---:|---|---:|---|
| `V:vrp_gt8_sell` | +1.50 | [+0.83, +2.40] | +2.16 | **edge** |
| `V:hurdle_gt8_sell` | +1.65 | [+0.61, +2.43] | +2.45 | **edge** |
| `V:ivpct_ge90_sell` | +1.74 | [+0.12, +2.83] | +2.76 | **edge** |
| `T:rev_ge5_sell` | +1.56 | [+0.12, +2.46] | +2.53 | **edge** |
| `V:ivpct_le10_buy` | +3.18 | [+1.71, +4.68] | **−0.21** | none (sign flip) |
| `T:rev_le5_buy` | +2.36 | [+0.13, +3.63] | **−1.30** | none (sign flip) |

**Internal cross-check.** The same estimator reproduces the four house cells from `web/data/options_audit.json`
(T-006) with the same sign and overlapping CIs — e.g. `VRP > 8`: +1.91 [+0.69, +3.33] here vs +1.27
[+0.54, +2.07] published. The point estimates differ because the house panel drops every row without a strict
252-session percentile and loses its first year (141,296 vs 297,173 symbol-days).

## 9. Performance (live feed, as_of 2026-08-31)

| Metric | Value |
|---|---|
| HAR hurdle rank IC vs `vol_pnl` | 0.1259 (t 9.5) vs 0.1026 (t 7.58) for raw VRP |
| Registered cells keeping test-half edge | 4 of 6 |
| Coverage | V 614 · T 611 · X 605 · E 139 · S 122 · F 122 (of 614) |
| Gate | ok 23 · failed 103 · unknown 488 |
| Reads | Fair 248 · Vol cheap 215 · Illiquid 103 · Vol rich 41 · Event rich 4 · Event cheap 3 |

## 10. Classification reasoning (T0-T3)

| Test | Result | Why |
|---|---|---|
| **T0 complex** | pass | A fitted pooled OLS and a per-name AR(1) inside a six-lens suite — nowhere near simple arithmetic or a fixed rule. |
| **T1 estimates unknown** | pass | It forecasts unobserved future realised vol (HAR) and future IV (AR(1)). |
| **T2 theory / fitted** | pass | `fitted_to_data = true`: pooled OLS coefficients and per-name φ are estimated parameters that can be wrong. |
| **T3 decision use** | pass | The hurdle decides whether premium is bought or sold on the 5% sleeve. |

⇒ **Model · ml.** Subtype `ml` because the delivered side is a fitted forecaster, not a closed-form identity.

## 11. Frequency and operations

- **Scoring: daily** — `run_options.sh` phase-gated ladder 21:35-05:05 SGT, after the chain walk and the pricer.
- **Data refresh: daily.**
- **Retrain: annual (governance cadence).** *Stated gap:* the validated object is the **frozen** 2021-08 →
  2024-08 fit; the deployed engine **re-fits the pooled OLS on a rolling 3-year window on every run** (latest:
  `const 7.4764 · rv1 0.1208 · rv5 0.1248 · rv22 0.5432`, n 438,130, train 2023-09-02 → 2025-09-01, held-out
  R² 0.6081 vs naive 0.5054). Production coefficients therefore drift daily and are not the ones that were
  tested. The governance ask is to pin them and re-validate once a year. **Mitigated 2026-09-24:** `FROZEN_HAR`
  is pinned in the engine. Each run scores the refit against it on the last third of the window's dates (the
  refit is trained on the first two thirds, with a 21-session purge) and deploys the refit only if its RMSE is
  ≤ the frozen set's. The deployed vector, its version stamp and the holdout table are logged to
  `models/M-006/coef_history.jsonl`.
- **Revalidation: 12m. Monitoring:** the per-run forecaster race is already printed into the feed; add
  coefficient drift against the frozen set and per-lens coverage as alerting series.

## 12. Change log

| Version | Date | Change |
|---|---|---|
| v1 | 2026-09-02 | Rebuilt five Option Pricer faces into six lenses on one row, all inverted into implied − delivered = hurdle. Added the pooled HAR-RV forecaster and the per-name AR(1). Heat restricted to cells with a banked forward edge; no theoretical-price-vs-market column anywhere. |
| v1.1 | 2026-09-24 | H-1 mitigation: `FROZEN_HAR` pinned; a per-run holdout compares the refit, frozen, EWMA(0.94) and naive RV20 forecasts; the refit ships only if its RMSE ≤ the frozen set's; `coef_source`, the holdout table and the versioned vector go to `meta.har` and to `models/M-006/coef_history.jsonl`. First run: refit deployed (18.11 vs 19.66). |
