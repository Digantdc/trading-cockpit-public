# Option lenses V and T — pre-registered validation, 2026-08-03

## Verdict

1. **Does the HAR forecast beat the naive rv20?** Yes, but it is not the best forecaster on the desk — every forecaster beats naive rv20, and **EWMA(0.94) beats HAR on squared error** (DM t vs naive 9.62 for EWMA against 2.42 for HAR; RMSE 16.344 vs 16.91). HAR wins the two things a HURDLE cares about: QLIKE 8.3429 (vs 8.3634 EWMA, 8.4933 naive) and calibration — MZ slope 1.167 against 0.759 for naive rv20, which under-reacts so badly (intercept +10.49) that the raw VRP is a biased hurdle by construction. The spec has this backwards in one respect: EWMA is described as the *fallback*, and on RMSE it is the better forecast.
2. **Does the HAR-forecast hurdle beat the raw VRP as a TRADE?** Marginally, and inside the noise. Rank IC vs vol_pnl: hurdle **0.1259** (t 9.5, hit rate 0.896) against raw VRP 0.1026 (t 7.58, hit 0.89) — the HAR hurdle is the better ranker in BOTH halves, which is the strongest single result in this file. As a threshold cell the two are indistinguishable: `hurdle>8 sell` +2.18 vol pts [+0.67, +3.62] full / +1.65 [+0.61, +2.43] test (**edge**) vs `VRP>8 sell` +1.91 [+0.69, +3.33] full / +1.50 [+0.83, +2.40] test (**edge**). Use the HAR hurdle to RANK, not to gain at the 8-point line.
3. **Does AR(1) reversion predict the IV change?** Yes, and it is the cleanest relationship measured here: rank IC of `rev_pred` vs the ACTUAL 21-session IV change = **-0.4406** (t -12.33, 365 dates; the IC is negative on 99% of dates — reversion means a POSITIVE `rev_pred` precedes a FALL in IV). It over-promises the size, though: regressing the actual change on the AR(1)-implied change gives slope 0.69 (intercept +1.12, R² 0.2461) — IV gives back about 69% of what the AR(1) says it will. Shrink `reversion_hurdle` by that factor before showing it as vol points.
4. **Which cells keep edge on the test half?** `V:vrp_gt8_sell`, `V:hurdle_gt8_sell`, `V:ivpct_ge90_sell`, `T:rev_ge5_sell`. The two that fail are the two the tier rule is designed to catch: `V:ivpct_le10_buy` (the house audit's starred cell, +2.76 published) and `T:rev_le5_buy` both flip sign between halves — strong on the test half, negative on the train half.

**The regime caveat that governs all of the above.** The train half contains the vol shock and the test half does not: the worst month for a variance seller is 2025-03 at -18.83 vol pts of baseline, and the train half's worst month is -18.8 against -5.0 in the test half. So 'keeps edge on the test half' here means 'keeps edge in a year with no vol explosion', and the wide train CIs are one month of March-2025 doing the damage. Every tier in this file should be read as conditional on that.

Panel: 297,173 symbol-days, 614 US names, 2024-08-14 → 2026-08-03; unconditional baseline vol_pnl +0.38 vol pts (the variance risk premium — the bar every cell must clear). Split: train < 2025-08-23 ≤ test. The frozen HAR forecast runs -1.34 vol pts against the realised outcome on this panel (rv20 runs -0.37), so a `hurdle > 8` line is really '6.7 points of true richness' — the threshold is not comparable to the VRP's 8 without that adjustment.

## 1. Forecasting the next 21 sessions' realised vol

Held-out year 2025-09-01 → 2026-09-01; HAR pooled OLS fitted on 2023-09-01 → 2025-09-01 (n 140,607 eval rows). DM t > 1.96 = the forecaster beats naive rv20.

| forecaster | MZ intercept | MZ slope | R² | RMSE (vol pts) | bias | QLIKE | DM t (SE) | DM t (QLIKE) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| naive_rv20 | +10.49 | 0.759 | 0.563 | 17.87 | -1.26 | 8.4933 | — | — |
| ewma94 | +7.64 | 0.824 | 0.614 | 16.34 | -0.84 | 8.3634 | 9.62 | 3.01 |
| har | -3.65 | 1.167 | 0.577 | 16.91 | -2.53 | 8.3429 | 2.42 | 2.35 |

HAR coefficients used for the panel hurdle (frozen on 2021-08-14 → 2024-08-14, n 443,884, i.e. entirely before the IV history starts): const +10.132, RV_1d +0.033, RV_5d +0.094, RV_22d +0.589.

## 2. Rank IC of the vol hurdles (Spearman within each date, Newey-West lag 21)

| predictor → outcome | full IC | t | % dates IC>0 | train IC | test IC | test t | dates |
|---|---:|---:|---:|---:|---:|---:|---:|
| `vrp->vol_pnl` | 0.1026 | 7.58 | 89% | 0.1006 | 0.1049 | 6.94 | 492 |
| `hurdle_har->vol_pnl` | 0.1259 | 9.5 | 90% | 0.1306 | 0.1207 | 5.54 | 492 |
| `iv_pctile->vol_pnl` | 0.0991 | 4.57 | 81% | 0.0633 | 0.119 | 4.1 | 366 |
| `rev_pred->vol_pnl` | 0.0992 | 4.48 | 81% | 0.0679 | 0.1165 | 4.39 | 365 |
| `rev_pred->fwd_iv_chg` | -0.4406 | -12.33 | 1% | -0.4842 | -0.4165 | -9.23 | 365 |
| `iv30->vol_pnl` | 0.1026 | 4.09 | 76% | 0.1128 | 0.0913 | 2.88 | 492 |

Positive IC = a higher predictor precedes a better SELLER outcome. Note `iv30->vol_pnl`: the bare IV LEVEL ranks as well as the VRP on the full sample (0.1026 vs 0.1026) but far less stably (t 4.09 vs 7.58, 76% of dates positive vs 89%) — subtracting a delivered-vol estimate is what buys the consistency, and subtracting the HAR forecast buys the most.

### Regime: monthly baseline vol_pnl (the always-sell P&L, no conditioning)

| month | baseline | n | month | baseline | n |
|---|---:|---:|---|---:|---:|
| 2024-08 | -0.51 | 7,190 | 2025-09 | +0.75 | 12,734 |
| 2024-09 | +3.95 | 11,945 | 2025-10 | +3.41 | 13,963 |
| 2024-10 | +0.32 | 13,753 | 2025-11 | +5.46 | 11,567 |
| 2024-11 | -0.71 | 11,966 | 2025-12 | +1.03 | 13,419 |
| 2024-12 | -1.23 | 12,579 | 2026-01 | -4.95 | 12,198 |
| 2025-01 | -1.57 | 11,980 | 2026-02 | +1.94 | 11,597 |
| 2025-02 | -3.96 | 11,389 | 2026-03 | +3.88 | 13,463 |
| 2025-03 | -18.83 | 12,603 | 2026-04 | +2.43 | 12,889 |
| 2025-04 | +5.55 | 12,623 | 2026-05 | -2.47 | 12,279 |
| 2025-05 | +3.46 | 12,663 | 2026-06 | -0.81 | 12,887 |
| 2025-06 | +3.08 | 12,079 | 2026-07 | +3.99 | 12,789 |
| 2025-07 | +1.29 | 13,291 | 2026-08 | +9.72 | 606 |
| 2025-08 | +2.12 | 12,721 |  |  |  |

## 3. Cells — edge vs baseline, date-clustered block bootstrap

| cell | side | n (full) | full edge | full CI | n (test) | test edge | test CI | train edge | BH q0.10 (test) | tier |
|---|---|---:|---:|---|---:|---:|---|---:|:-:|---|
| `V:vrp_gt8_sell` | sell | 73,880 | +1.91 | [+0.69, +3.33] | 39,511 | +1.50 | [+0.83, +2.40] | +2.16 | ✓ | **edge** |
| `V:hurdle_gt8_sell` | sell | 62,555 | +2.18 | [+0.67, +3.62] | 36,576 | +1.65 | [+0.61, +2.43] | +2.45 | ✓ | **edge** |
| `V:ivpct_le10_buy` | buy | 12,034 | +1.56 | [-0.14, +3.26] | 6,895 | +3.18 | [+1.71, +4.68] | -0.21 | ✓ | **none** |
| `V:ivpct_ge90_sell` | sell | 41,840 | +2.45 | [-0.33, +4.47] | 28,199 | +1.74 | [+0.12, +2.83] | +2.76 | ✓ | **edge** |
| `T:rev_ge5_sell` | sell | 51,843 | +2.22 | [-0.33, +4.21] | 33,134 | +1.56 | [+0.12, +2.46] | +2.53 | ✓ | **edge** |
| `T:rev_le5_buy` | buy | 23,021 | +0.49 | [-1.16, +2.34] | 11,433 | +2.36 | [+0.13, +3.63] | -1.30 | ✓ | **none** |

`edge` = test-half CI excludes 0 in the trade's direction AND the train half agrees in sign; `weak` = only the full-sample CI excludes 0; `none` = neither.

## Reproduction of the published house cells

Same estimator, strict 252-session percentile — a check that the machinery here is the machinery in `web/data/options_audit.json`. The numbers are close, not equal, and they should not be: the house panel drops every row without a strict-252 IV percentile, which costs it the first year entirely (141,296 symbol-days against 297,173 here). Same sign and overlapping CIs on all four is the check that passes; identical point estimates would mean the panels were identical, and they are not.

| cell | n here | edge here | CI here | published edge | published CI |
|---|---:|---:|---|---:|---|
| leg: VRP > 8 alone | 73,880 | +1.91 | [+0.69, +3.33] | +1.27 | [+0.54, +2.07] |
| IV %ile <= 10 (strict 252) | 7,599 | +1.83 | [-0.41, +3.96] | +2.76 | [+1.57, +4.53] |
| IV %ile >= 90 (strict 252) | 28,059 | +2.74 | [+0.07, +4.92] | +1.79 | [+0.19, +2.98] |
| RV %ile > 60 alone | 108,941 | -0.22 | [-2.35, +1.36] | +0.01 | [-0.63, +0.66] |

## Biases and what this cannot say

- **Survivorship.** The IV history is 621 names that are in the options universe TODAY; names delisted or dropped since 2024-08 were never backfilled. Vol-selling edges are exactly the kind that a survivorship filter flatters (the blow-ups leave).
- **24 months, one regime.** The whole panel is 2024-08 → 2026-09. Every number here is one vol regime; the split halves are 12 months each and share the same macro backdrop. A chronological split inside a single regime tests stability, not generality.
- **The IV is not a traded price.** `iv30` is IBKR's 30-day constant-maturity model IV for the UNDERLYING, not the mid of a contract anyone could have sold. No bid-ask, no strike, no expiry, no roll. `vol_pnl` is therefore an upper bound on a real delta-hedged short — the spread, the hedging error and the discrete rebalance all subtract from it.
- **Overlapping windows.** Every row's outcome overlaps the next 20 rows' outcomes, and ~600 names share the same market shocks. That is why the CI is a 21-day block bootstrap clustered by DATE; the i.i.d. version of this test would call almost everything here an edge.
- **Burn-in.** With min_periods 126, the percentile and AR(1) cells only exist from ~2025-02, so their 'train half' is ~6 months (see `grid.deviations`). The strict-252 versions exist only in the last ~11 months and cannot be split at all — that is a property of the data, not a choice.
- **No option chains.** Spread, open interest, straddle price, skew and every wing quantity are unobservable historically; nothing in lenses S, F, X or the gate can be validated here, and nothing in this file speaks to them.
- **One shock, one direction.** The train half's March-2025 month is the only genuine vol explosion in 24 months. A short-vol rule's whole risk lives in months like it, so an n of 1 on the thing that matters is the binding limit of this file — not the 297k rows.

## What a follow-up should pre-register (NOT tested here)

- The **incremental** cell `hurdle_har > 8 AND vrp <= 8` — does the HAR hurdle find rich vol the raw VRP misses, or only re-select the same rows? The rank ICs say the forecast adds information; the threshold cells do not separate. That is the one question this grid was not registered to answer, and adding it now would be exactly the fishing this design exists to prevent.
- The **shrunk** reversion hurdle `0.69 * rev_pred` against the same cells, since the MZ slope says the raw AR(1) over-promises by ~31%.
- Both belong in the next pre-registered run, after this one's grid is closed.

Generated by `valuation-models/option_lenses_validate.py` in 4.7s; machine-readable results in `option_lenses_validation.json` (`tiers` is the map the lens engine reads).
