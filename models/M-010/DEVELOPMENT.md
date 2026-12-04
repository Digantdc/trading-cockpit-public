# M-010 — Dealer gamma / OI positioning (GEX) — Development Document

**Model ID** M-010 · **Name** Dealer gamma / OI positioning · **Version** v1 · **Owner/Developer** Digant
**Date** 2026-08-15 · **Status** production-diagnostic · **Materiality** Low · **Complexity** Medium
**Code** `pipeline/engine_options_ibkr.py` (calls `gamma_profile()` in `pipeline/engine_options.py`)

## 1. Purpose & use
Compute what standing option positions oblige market makers to DO, not just where they sit: net
dealer dollar-gamma per 1% spot move (`gex_1pct_musd`), the regime it implies (`gex_regime`:
long/short gamma), the spot level where that regime flips (`gamma_flip`), and the strike carrying
the densest hedging flow (`gamma_peak_strike`). Read as an OI-tab diagnostic overlay alongside the
walls, and as a strike-snap input to Options Picks (M-005): the chosen strike snaps to
`gamma_peak_strike` when it falls inside the structure's delta-target range; `gex_regime` otherwise
only adds an advisory note to the M-005 thesis, never changing which structure is picked.

## 2. Business need
Positioning data (OI, walls, max pain) says WHERE contracts sit but not what that position
structurally obliges the other side of the trade to do. A long-gamma book dampens moves — the
mechanism behind a genuine pin; a short-gamma book amplifies them, which is why a name can trend
violently through a strike that looks like resistance. Without this layer, a wall on the OI tab
reads the same whether it is stabilising or explosive.

## 3. Data & inputs
Per name per run: the IBKR sampled option chain (strikes nearest spot plus round-number strikes in
a band around spot, per expiry — not point-in-time, a live daily snapshot) with per-contract IV and
open interest, restricted to expiries ≤90 days. Open interest is IBKR exchange end-of-day, so an
intraday read reflects the prior session's positioning. Quotes/IV are live OPRA when the account is
entitled, else 15-minute delayed. IBKR has no bulk-chain endpoint, so each expiry is sampled rather
than fetched in full.

## 4. Methodology
`gex_1pct_musd` = the dollar change in aggregate dealer delta for a 1% move in spot, in $ millions,
summed over the sampled chain's per-contract Black-Scholes gamma × OI × 100 × S² × 0.01, signed +
for calls and − for puts under the dealer-long-calls/short-puts convention. `gamma_flip` = the spot
at which that net gamma crosses zero, found by re-pricing the whole profile across a ±25% grid
around spot and linearly interpolating the nearest zero-crossing. `gamma_peak_strike` = the strike
carrying the most absolute dollar gamma. `gex_regime` = `long_gamma` (dampening) or `short_gamma`
(amplifying) from the sign of `gex_1pct_musd`. Gamma is restricted to `dte ≤ 90` because gamma
scales ~1/√T, so a LEAPS strike carries almost none and folding it in would dilute the number.

## 5. How built
`gamma_profile()` lives in `pipeline/engine_options.py` (the shared pure-math module also used by
the yfinance engine) and is imported by `pipeline/engine_options_ibkr.py`, the production IBKR
source, so both engines stay in lockstep. Computed inside `engine_options_ibkr.py`'s per-symbol
walk over the full sampled chain frames, and written onto both `web/data/options.json` and
`web/data/oi.json`.

## 6. Assumptions
Dealers are net long calls and short puts (the standard convention from typical customer flow);
open interest itself never records which side is the dealer, since every contract has both. Per-
contract Black-Scholes gamma at the row's own IV and dte fairly approximates the hedging gamma a
market maker actually carries. The sampled chain is dense enough near spot that the profile's shape
and the flip level are usable even though absolute levels are understated. The ≤90-day cutoff is
the right restriction because gamma scales ~1/√T.

## 7. Limitations
The sign convention is an assumption, not a measurement, and INVERTS for covered-call ETFs and
heavily overwritten single names, where customers are net call sellers. Absolute gex/gamma levels
are understated because the chain is sampled, not the full exchange book — compare a name against
its own history, not against other names. No forward test exists that `gamma_flip` predicts
dampened or amplified realized moves, because no daily-OI history was stored to test convergence
against. `max_pain` is retained on the file as a legacy field but is a folk metric — it assumes
every contract is held to expiry and ignores that OI has two sides; prefer `gamma_peak_strike`.
Coverage is partial: `gex_regime`/`gamma_peak_strike` filled on 853 of 1,451 OI rows (~59%),
`gamma_flip` on 366 (~25%) on the 2026-08-15 measurement.

## 8. Testing done
No independent replication or backtest. Checks performed: internal consistency of the ±25% grid
search (a nearest zero-crossing is well-defined whenever one exists inside the grid); the
2026-08-15 fill-rate count (853/1,451 `gex_regime` and `gamma_peak_strike`, 366/1,451 `gamma_flip`,
live split 544 `long_gamma` / 309 `short_gamma`); one data bug found and fixed the same run
(`oi_chg` read the wrong JSON key, filled 0 that run). No forward test of the dampening/amplifying
claim exists.

## 9. Performance
`gex_regime`/`gamma_peak_strike` fill: 853 of 1,451 rows (59%), split 544 long / 309 short.
`gamma_flip` fill: 366 of 1,451 rows (25%). `max_pain` (legacy) fill: 1,441 of 1,451 rows. Forward
test of the dampen/amplify claim: none exists.

## 10. Classification reasoning (T0–T3)
**T0**: yes — a full ±25% re-pricing grid to locate the gamma-flip level, summed per-contract
across a sampled chain, is far beyond simple arithmetic. **T1**: yes — the model estimates
unobservable dealer positioning; open interest never reveals which side of a contract is the
dealer. **T2**: yes — Black-Scholes gamma plus a customer-flow sign convention are both theoretical
assumptions, and the sign convention is documented to be wrong for whole classes of names.
**T3**: yes — `gamma_peak_strike` mechanically changes M-005's strike choice. All four pass ⇒
**model**, subtype **structural**; `fitted_to_data = false` because nothing here is calibrated to
data — the sign convention and the Black-Scholes formula are fixed constructs, not fitted
parameters.

## 11. Frequency & operations
Computed daily inside `engine_options_ibkr.py`'s per-symbol walk during the `run_options.sh`
US-session ladder. Data refresh daily. Retrain: n/a (no fitted parameters) — there is nothing
calibrated to data to retrain; a future re-audit would test the sign convention itself, not refit a
coefficient. Revalidation every 24 months. Monitoring: the `gex_regime` long/short split (544/309
live) and each field's fill-rate are the practical drift signals; neither has a stored history yet.

## 12. Change log
- **2026-08-14**: pre-gamma assessment (`OPTIONS_ASSESSMENT.md`) rates OI walls / max pain
  "genuinely useful for strike selection... keep as-is" — written before the gamma layer existed.
- **2026-08-15 (v1)**: gamma layer shipped — `gex_1pct_musd`, `gex_regime`, `gamma_flip`,
  `gamma_flip_dist_pct`, `gamma_peak_strike`. `max_pain` demoted in the companion metrics guide to a
  flagged folk metric ("assumes every contract held to expiry, ignores OI has two sides"); retained
  on the file, not removed. One data bug (`oi_chg` reading the wrong key) found and fixed same-run.
