# M-007 — Wing pricing: SHAPE × VOL — Development Document

**Model ID** M-007 · **Name** Wing pricing — SHAPE × VOL · **Version** v1 · **Owner/Developer** Digant
**Date** 2026-08-13 (re-run and reproduced 2026-08-31) · **Status** production (pricing diagnostic)
**Materiality** Low · **Complexity** Medium · **Code** `pipeline/engine_options_wings.py`
**Files this document describes**: `engine_options_wings.py`, `models/M-007/export_outputs.py`

## 1. Purpose & use
Estimate, per US single name, how often the underlying touches a barrier 2 standard deviations
away within the near option's remaining life, and compare that empirical touch frequency with
what a constant-sigma lognormal — the model a wing is actually priced off — says it should be.
The output (`wing_edge`, a one-word verdict) is read on the Options Scanner's wing columns and in
the Option Pricer's Skew & tails lens, and it nudges Options Picks (M-005) between an outright and a
spread (`wing_edge > 1.3` downgrades to an outright, `< 0.8` upgrades to a spread). It is a pricing
read, never a sizing signal, an entry, or an expected return.

## 2. Business need
Every other published options number (iv30, vrp, term_slope, exp_move) describes at-the-money
volatility. None of them prices the contract the 5% options sleeve actually buys: a far-OTM wing.
Black-Scholes prices that wing off one constant sigma; real names cluster volatility, so a barrier
that is 2sd away today is often only 1sd away three weeks later. That gap is measurable and it is
what a wing buyer is really paying for or selling.

## 3. Data & inputs
Per name: ~3 years (`LOOKBACK` 756 sessions) of daily high/low/close from the TradingView OHLCV
panel (point-in-time, but today's listings only — survivorship-biased), plus today's `iv30`,
near-expiry `dte`, `oi_total`, `atm_spread_pct` and `days_to_earnings` from the IBKR chain summary
(`web/data/options.json`, not point-in-time — a live snapshot). A row needs ≥300 bars and ≥120
usable forward windows (`MIN_OBS`) or it is not written. `iv30` is a 30-day constant-maturity model
IV applied at the near expiry's actual dte (22–46d on the current panel) — a small, unavoidable
mismatch until a per-name term structure is fetched.

## 4. Methodology
`wing_edge = SHAPE × VOL`.
**SHAPE** = empirical P(the forward high over `horizon` sessions exceeds a barrier `z·σ_then·√T`
above spot) ÷ `2·N(−z)`, the driftless-GBM touch probability from the reflection principle.
`σ_then` is the 20-day realised vol AT EACH HISTORICAL OBSERVATION, not today's — normalising by
the vol that prevailed then strips out the volatility regime and leaves the distribution's shape,
which is exactly what a constant-sigma model misses. **VOL** = median realised vol over the
option's remaining life ÷ today's `iv30`; below 1 means IV sat above what the name went on to
deliver (the premium seller's edge). Barriers `z ∈ {1.5, 2.0, 2.5}`; the headline is the 2.0sd up
wing. `wing_sym = shape_dn ÷ shape_up` at 2sd separates a genuine two-sided fat tail from a trend.
Pooled confidence intervals are a moving-block bootstrap (2,000 reps, 21-day blocks) resampled over
DATES, because overlapping 16–33-session forward windows sampled daily across cross-correlated
names are nowhere near independent observations.

## 5. How built
`pipeline/engine_options_wings.py` → `web/data/options_wings.json`. `wing_row()` builds one row per
symbol; `p_touch_lognormal()` is the driftless-GBM null; `deal_pinned()` and `verdict()` are the
exclusion and labelling rules; `date_clustered_ci()` produces the pooled bootstrap. Constants:
`LOOKBACK` 756, `MIN_OBS` 120, `VOL_FLOOR` 0.02, `ZS` (1.5, 2.0, 2.5), `Z_HEADLINE` 2.0,
`BOOT_REPS` 2000, `BLOCK` 21. Verdict thresholds: `wing_cheap` ≥ 1.5, `wing_rich` ≤ 0.8, liquidity
gate `oi_total` ≥ 5000 and `atm_spread_pct` ≤ 12, drift rule `shape_up20` ≥ 1.5 with `shape_dn20` <
1.0. `models/M-007/export_outputs.py` re-applies the drift rule to rows the engine already tagged
`untradeable` (verdict order runs the liquidity gate first), because otherwise an illiquid trending
name would outrank every genuine fat-tail name on the exported list.

## 6. Assumptions
1. The driftless lognormal is the correct null, because it is what the wing is priced off; the
   both-wings test is what establishes the empirical excess is not simply drift.
2. Normalising each historical observation by the vol that prevailed then removes the regime and
   isolates shape — the defence against "vol was higher in 2023" (which alone had once ranked one
   name at 13× on this error).
3. Barrier probabilities use intraday high/low, i.e. an American-style TOUCH; a European option
   that finishes below the barrier after touching it pays nothing.
4. `iv30` (30-day constant maturity) applied at the near expiry's actual dte is a small mismatch,
   accepted as unavoidable pending a per-name term structure.
5. A 3-year window contains enough of a name's own behaviour for its empirical touch frequency to
   be meaningful (`MIN_OBS` 120 windows is the floor).

## 7. Limitations
Not a P&L backtest — touching a strike ignores the premium paid, the path and the exit. One
regime only (2023-08 → 2026-08); SHAPE's normalisation is the defence, not a claim about a crisis
regime. Overlapping forward windows inflate the nominal observation count, which is why CIs are
date-clustered rather than i.i.d. Deal-pinned names break the diffusion premise entirely and are
excluded, not ranked, on a heuristic rule. A name can carry a fat up-wing and a thin down-wing — a
trend wearing a volatility costume — and is labelled `drift_driven` and excluded. The engine's own
verdict order runs the liquidity gate before the drift test, so an illiquid drift name is labelled
`untradeable` rather than `drift_driven`; the exporter re-applies the drift rule as a workaround
(open condition C2). Coverage is 109–126 rows — names with a usable `iv30` only, not the full
option universe.

## 8. Testing done
Pooled SHAPE at three barriers with date-clustered moving-block bootstrap CIs, recomputed and
logged on every run. The both-wings test at 2.0sd and 2.5sd (fat tails vs drift) passes; at 1.5sd
it fails and the engine reports the failure rather than hiding it. Self-replication: the
2026-08-31 run reproduced the 2026-08-13 headline (2.05 [1.73, 2.39] vs 2.07 [1.75, 2.46] on the up
wing). No forward P&L test exists and none is claimed.

## 9. Performance
SHAPE 2.0sd, up/down: 2.07 [1.75, 2.46] / 1.91 [1.44, 2.46]. SHAPE 2.5sd, up/down: 3.65 [3.03,
4.39] / 3.75 [2.74, 4.90]. SHAPE 1.5sd, down: 0.97 (CI includes 1 — not read as a tail statement).
VOL factor median 0.84 (p25 0.72, p75 0.97). Net wing at 2sd (SHAPE × VOL) ≈ 1.7. Sample: 100,035
observations, 742 dates, 139 names, 3 years. No forward P&L figure exists.

## 10. Classification reasoning (T0–T3)
**T0 (complex)**: yes — date-clustered block bootstrap and regime-normalised barriers are well
past simple arithmetic. **T1 (estimates unknown)**: yes — a forward touch probability is an
unobservable, uncertain future quantity. **T2 (theory/assumptions)**: yes — the driftless-lognormal
null via the reflection principle is a theoretical construct that could be wrong (and is measurably
wrong at 1.5sd on the down side). **T3 (decision use)**: yes — it changes M-005's structure choice
between an outright and a spread. All four pass ⇒ **model**, subtype **ml** (empirical odds fitted
to each name's own 3-year tape, not a fixed rule).

## 11. Frequency & operations
Scored daily inside the `run_options.sh` US-session ladder (21:35–05:05 SGT), after
`engine_options_ibkr.py` writes `options.json`. Data refresh daily. No fitted coefficients persist
between runs (the pooled SHAPE/VOL figures and the 1.5/0.8 verdict thresholds are re-estimated
fresh each run); a re-audit that re-tunes those thresholds is targeted at a semi-annual cadence.
Revalidation every 24 months. Monitoring: the pooled SHAPE CIs and VOL median print on every run,
and the verdict mix (`wing_cheap` / `wing_rich` / `untradeable` / `drift_driven`) is the drift
monitor — no stored history of the pooled series exists yet (open item).

## 12. Change log
- **2026-08-13 (v1)**: first measurement — SHAPE × VOL decomposition, regime-normalised barriers,
  date-clustered moving-block bootstrap, `deal_pinned`/`drift_driven` exclusions. 139 names, 100,035
  observations, 742 dates.
- **2026-08-31**: pooled bootstrap re-run reproduces the v1 headline within noise (no methodology
  change); exporter's drift-rule workaround (condition C2) remains open in the engine itself.
