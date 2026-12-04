# M-008 — Strategy Board: 24 structures × 4 expiry rungs — Development Document

**Model ID** M-008 · **Name** Strategy Board · **Version** v2 · **Owner/Developer** Digant
**Date** 2026-08-28 (v1), 2026-08-30 (v2 fix) · **Status** research (no forward P&L test)
**Materiality** Medium · **Complexity** High
**Code** `pipeline/engine_options_strategies.py` + `pipeline/options_structures.py`
**Files this document describes**: both engine files above, `models/M-008/export_outputs.py`

## 1. Purpose & use
For every symbol with a banked option chain, price all 24 named multi-leg structures in
`options_structures.TEMPLATES` at every expiry rung the chain can fill (near ~21d, mid ~55d, far
~120d, LEAPS ~300d), gate them on liquidity, and score each one twice: `P_model` (risk-neutral,
from the legs' own implied vol) and `P_emp` (empirical, from the underlying's own realised
distribution over the same horizon). Rank on `edge_pp = P_emp − P_model`. Used as a research
shortlist on the Options tab's Strategy Board: the intended workflow is to choose the name and the
directional view elsewhere (Swing, Options Scanner VRP, chart patterns), and come to this board only
to choose the structure. Nothing on the board is a trade instruction.

## 2. Business need
The options tab could describe a CHAIN but not a TRADE. Options Picks (M-005) emits one structure
per name from a hand-written handful; the ~30 structures a trader actually chooses between
(verticals, straddles, condors, calendars, jade lizards, synthetics) had no representation. And
every broker screen — TradingView's own "win rate" included — reports the risk-neutral probability,
which is by construction edge-free: it is the number that makes the option's price fair, so ranking
on it just sorts cheap lottery tickets against expensive near-certainties.

## 3. Data & inputs
Per symbol per day: the banked per-strike chain (`data/chain_history/<date>`, real strike, bid/ask,
per-contract IV, open interest for every listed expiry — point-in-time, but banking only began
2026-08-29, so it is one day deep at first and no retrospective run is possible yet) and ~2,500
daily closes from the TradingView OHLCV panel for the empirical distribution (point-in-time,
survivorship-biased — overlapping windows, so `n_eff = n ÷ dte` is the honest count, not the raw
row count). Legs are priced at bid/ask mid where a book exists and at the settlement close
otherwise; a structure whose target strike is absent from the sampled chain is DROPPED rather than
extrapolated. Per the engine's own guide, the earliest boards (pre-2026-08-29) priced against a
partly modelled smile/book rather than a fully observed one — mechanics and greeks were always
real, only the probability surface's inputs were incomplete.

## 4. Methodology
One payoff evaluator over four primitives (long/short × call/put) plus a template table covers all
24 structures. `P_model` = risk-neutral P(payoff > 0) under a lognormal at the legs' IV. `P_emp` =
the same probability measured on the underlying's own dte-day realised returns, after three
corrections: (1) winsorise the per-window rescale denominator at its own 5th/95th percentile; (2)
moment-match — standardise, then rescale so the distribution's sd is exactly `iv·√T`, removing the
level error by construction and leaving only skew/kurtosis to carry edge; (3) martingale dedrift —
shift so `E[S_T] = S·exp(rT)` measured ON THE SAMPLE, because assuming the lognormal identity on a
fat-tailed sample leaves residual positive drift that favours every upside structure. `edge_pp =
P_emp − P_model`. Greeks are full Black-Scholes per position in contract units at `r = 0`.

## 5. How built
`options_structures.py` holds the payoff evaluator, `TEMPLATES` (24 entries grouped into 8
families — see `MODEL_CARD.json.components`), the strike snapper, the liquidity verdict and both
probability functions. `engine_options_strategies.py` walks the banked chain, fills the four expiry
buckets, applies the evidence gate, and writes `web/data/options_strategies.json`. Constants:
`MIN_N_EFF` 40, `TOP_PICKS_PER_SYM` 2, `KEEP_PER_SYM` 8, `RISK_FREE` 0.0, `MIN_LEG_OI` 250,
`MIN_SHORT_LEG_OI` 1000, `MAX_LEG_SPREAD_PCT` 15.0, `DELTA_NEUTRAL_PER_CONTRACT` 12.0. Expiry
floors: near ≥21d, mid ≥55d, far ≥120d, LEAPS ≥300d. `models/M-008/export_outputs.py` collapses the
board's up-to-8 rows per symbol to the single highest-`edge_pp` row that clears `n_eff ≥ 40` and is
not `thin_history`, for a one-row-per-name outputs view.

## 6. Assumptions
European exercise throughout, though US single-stock options (and the index ETFs) are American —
the early-exercise premium bites on deep ITM puts and on calls into a dividend. The position is
held to expiry and exits at intrinsic — no path, no early close, no assignment, no roll. Today's
mid is an achievable entry; round-trip spread and commission are not modelled. The underlying's own
~10-year realised distribution is the right reference for the next `dte` days once moment-matched to
today's implied vol. Removing drift is the correct null because a directional view is meant to come
from outside the board. Greeks priced at `r = 0` (validated against an external builder). Dividends
default to zero unless a yield is passed.

## 7. Limitations
NOT VALIDATED — no forward P&L test of any structure exists, because that needs historical option
chains and nothing stored them before 2026-08-29. No bootstrap: `n_eff` and `sd_ratio` are the only
uncertainty signals shipped, against a platform standard of date-clustered block bootstrap CIs
everywhere else. The far and LEAPS rungs cannot clear the evidence bar at any name on any day
(`n_eff` ~19 and ~7 against a bar of 40), so their empirical half is blanked; mechanics, greeks and
the liquidity verdict remain real. Calendars value the surviving back leg at intrinsic and are
understated — read their payoff as a floor. Edge is measured pre-cost; the median pick's +2.2pp
sits inside a plausible round-trip spread on many names. Only 24 of ~88 structure×rung combinations
per symbol survive to the file (`KEEP_PER_SYM` 8). Liquidity gating is strict enough that most
high-edge rows fail it (24 of 141 per-symbol best rows passed on 2026-08-31).

## 8. Testing done
Greeks validated against TradingView's own strategy builder (NVDA Sep-11 217.5C: delta 50.67 vs
50.40, gamma 1.70 vs 1.73, vega 16.31 vs 16.37, rho 3.59 vs 3.61; net cost, breakeven and max loss
exact). PDE consistency checked: theta = −½σ²S²Γ for a delta-hedged book, and the synthetic prices
out at delta 100 with gamma/theta/vega exactly zero, as put-call parity requires. A variance
diagnostic across 213 symbol-expiry pairs found and then closed the `sd_ratio` bias (see Change
log). Column redundancy checked by Spearman on 960 rows (5th %ile ↔ max loss ρ +0.995). No forward
P&L test.

## 9. Performance
Edge median (v2, after the fix): +0.2pp (was +9.7pp under the v1 defect). Edge quartiles: −1.8pp /
+1.6pp. Rows with positive edge: 53% (was 100% under the defect). P&L/Risk median: +0.000. Median
top pick: +2.2pp edge, P&L/Risk +0.010, pre-cost. Board size (2026-08-31): 1,408 rows, 176 symbols,
21 picks passing the liquidity gate. No forward P&L figure exists — see Validation.

## 10. Classification reasoning (T0–T3)
**T0 (complex)**: yes — 24 templates, a shared payoff evaluator, two probability engines, a
moment-match/dedrift calibration, a liquidity gate and an evidence gate are far beyond arithmetic.
**T1 (estimates unknown)**: yes — both `P_model` and `P_emp` estimate an unknown forward outcome
(will this structure finish in profit). **T2 (theory/assumptions)**: yes — Black-Scholes, European
exercise, expiry-intrinsic exit, moment-matching and martingale dedrift are all assumptions that
could be (and in the v1 case, were measurably) wrong. **T3 (decision use)**: yes — it ranks a
research shortlist that a trader chooses a structure from. All four pass ⇒ **model**, subtype
**structural** (`fitted_to_data = true`: the empirical distribution is fitted fresh to each name's
own return history on every run, though no coefficient persists between runs).

## 11. Frequency & operations
Scored daily inside the `run_options.sh` US-session ladder, after `engine_options_ibkr.py` banks
the per-strike chain into `data/chain_history`. Data refresh daily. Retrain: n/a (no fitted
parameters) — the empirical distribution is re-estimated from each name's own returns on every run,
there is nothing to schedule a retrain for. Revalidation every 12 months, or sooner per the trigger
below. Monitoring: the board-level edge distribution is the standing bias check (median ≈ 0, ~53%
positive is the current healthy reading); every row ships `n_eff` and `sd_ratio` as a per-row
uncertainty signal; there is no stored history of the board-level distribution yet, so drift must be
re-measured rather than read off a series (open item, same gap as M-007).

## 12. Change log
- **2026-08-28 (v1)**: first board — 24 templates × 4 rungs priced off the banked chain, liquidity-
  gated, ranked on `edge_pp`. Empirical POP rescaled each historical window by `iv ÷ trailing-20d
  realised vol`. Median edge +9.7pp, 100% of rows positive (later found to be a variance artifact).
- **2026-08-30 (v2)**: variance-artifact fix — winsorise the rescale denominator at its own
  5th/95th percentile, moment-match the standardised distribution to exactly `iv·√T`, dedrift on
  the sample. Every row now ships `sd_ratio`. Evidence gate added (`n_eff < 40` blanks the
  empirical half). Median edge fell to +0.2pp, positive share to 53% — the expected signature of an
  unbiased estimator on fairly priced options, not a discovery reversed.
