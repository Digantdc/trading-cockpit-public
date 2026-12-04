# M-010 — Dealer gamma / OI positioning (GEX) — Validation Report

**Model ID** M-010 · **Version validated** v1 · **Validator** In-engine review (Digant), documented
in `OPTIONS_METRICS_GUIDE.md` §4 · **Date** 2026-08-15 · **Rating** NOT VALIDATED

## 1. Scope
Review of the gamma-exposure layer added 2026-08-15: `gex_1pct_musd`, `gex_regime`, `gamma_flip`,
`gamma_peak_strike` (`gamma_profile()` in `pipeline/engine_options.py`, called from
`pipeline/engine_options_ibkr.py`), and the retained legacy `max_pain` field. This is an in-engine
review — a fill-rate audit and an explicit disclosure of the sign-convention assumption — not an
independent third-party replication, and it includes no forward test of the model's central claim
(that a gamma regime dampens or amplifies subsequent realized moves), because no daily gamma/OI
history existed to test one against.

## 2. Replication / evidence reviewed
`engine_options.py::gamma_profile()` and its docstring; `engine_options_ibkr.py`'s `METHOD_OI`
column-glossary text; `OPTIONS_ASSESSMENT.md` (2026-08-14, pre-gamma); `OPTIONS_METRICS_GUIDE.md`
(2026-08-15, post-gamma, its explicit companion). The 2026-08-15 fill-rate counts (853/1,451
`gex_regime`, 366/1,451 `gamma_flip`, split 544 `long_gamma`/309 `short_gamma`) were read from that
guide, not independently recomputed.

## 3. Findings by severity
**High (1)**
1. The dealer-sign convention (dealers long calls, short puts) cannot be verified from open
   interest alone — every contract has both a long and a short side, and OI does not say which is
   the dealer — yet `gex_regime` and `gamma_peak_strike` are read on the OI tab and mechanically
   change M-005's strike choice today. The convention is documented to invert for covered-call ETFs
   and heavily overwritten single names, and no test exists that checks whether it holds for the
   names it is actually applied to. *Change needed*: test the convention itself where an inversion
   is plausible (condition C2), and run a forward test of the regime's predictive claim once data
   permits (condition C1).

**Medium (3)**
1. Absolute `gex_1pct_musd` levels are understated by chain sampling (strikes nearest spot plus
   round numbers, not the full exchange book), and the understatement is not uniform across names —
   comparing magnitude across names is unsafe even though the shape and flip level are more robust.
2. Coverage is partial and uneven: `gex_regime`/`gamma_peak_strike` fill on ~59% of OI rows,
   `gamma_flip` on ~25% (a clean zero-crossing must exist inside the ±25% grid) — a large share of
   the universe carries no gamma read at all, silently, unless the empty field is checked.
3. `max_pain` is retained on the file after being demoted in the documentation, with no
   corresponding primary/secondary label change on the UI — a reader who does not know the metrics
   guide's judgement would not know one is preferred over the other.

**Low (3)**
1. Open interest is exchange end-of-day; an intraday read reflects the prior session's positioning,
   not the current one, and this is easy to forget when reading the tab live.
2. No stored history of the `gex_regime` split or of fill-rates over time — drift has to be
   re-measured from a single run rather than read off a series.
3. Solo-owner development; no independent second-person review of the gamma mathematics.

## 4. Rating
**NOT VALIDATED.** The Black-Scholes gamma arithmetic, the ≤90-day scaling cutoff and the ±25%
grid-search flip-finder are correctly implemented and conceptually sound — this is standard desk
practice, not a novel or dubious method. What is missing is evidence for the two things that turn
correct arithmetic into a reliable signal: that the dealer-sign convention holds for the names it
is applied to, and that the resulting regime read actually predicts dampened or amplified moves.
Neither has been tested.

## 5. Reliance
**May use**: the Black-Scholes gamma arithmetic and the grid-search flip-finder as correctly
implemented; `gamma_peak_strike` as a better-grounded pin candidate than `max_pain`, since it
weights by gamma dealers must actually hedge rather than by raw intrinsic value; `gex_regime` and
`gamma_flip` as a hedging-flow overlay read against a name's own history. **May not use**: the
dealer-sign convention as observed fact; `gex_1pct_musd` magnitude compared across different names;
`max_pain` as a primary read; `gamma_flip` as a support/resistance price level — it moves as the
book changes and marks a hedging-regime boundary, not a technical level.

## 6. Conditions
- **C1** (open, blocked on data depth): run a forward test of `gamma_flip`/`gex_regime` against
  subsequent realized volatility or realized range, once enough daily gamma/OI history is stored.
- **C2** (open): test the dealer-sign convention itself — e.g. check whether known
  heavily-overwritten or covered-call names show the documented inversion in practice.
- **C3** (open; partially addressed in documentation only): give `max_pain` and
  `gamma_peak_strike` a clear primary/secondary label on the UI, not just in the docs.
- **C4** (open): store daily gamma/OI snapshots going forward so a convergence or dampening test
  becomes possible.

## 7. Next-validation trigger
Scheduled: 24 months from 2026-08-15, or sooner on either of: (a) enough daily gamma/OI history
accumulates to attempt the forward test in C1 — the change that would let this graduate past
"diagnostic"; (b) any evidence, from C2 or otherwise, that the sign convention is inverted for a
material share of the covered universe rather than the disclosed edge cases.
