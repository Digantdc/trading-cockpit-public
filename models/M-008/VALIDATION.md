# M-008 — Strategy Board — Validation Report

**Model ID** M-008 · **Version validated** v2 · **Validator** In-engine review (Digant), documented
in `STRATEGY_BOARD_GUIDE.md` · **Date** 2026-08-30 · **Rating** NOT VALIDATED

## 1. Scope
Full review of the pricing, greeks, and both probability engines (`P_model`, `P_emp`) in
`pipeline/options_structures.py` and `pipeline/engine_options_strategies.py`, including the
2026-08-30 variance-artifact fix. This is an in-engine review with one external cross-check
(greeks vs TradingView's own strategy builder); it is not an independent third-party replication
of the full codebase, and — the central limitation of this validation — **no forward P&L test of
any structure exists**, because that requires historical option chains and the chain store
(`data/chain_history`) only began banking 2026-08-29.

## 2. Replication / evidence reviewed
`options_structures.py` and `engine_options_strategies.py` headers and code; `STRATEGY_BOARD_GUIDE.md`
in full, including its worked ABBV example and its documentation of the v1 defect; the
2026-08-31 output file (1,408 rows, 176 symbols); `valuation-models/OPTION_MODELS_ASSESSMENT.md`
(Strategy Board cited as already pricing structures on `p_emp` vs `p_model`, no independent claim
added there). Greeks were cross-checked against TradingView's builder on one worked example
(NVDA Sep-11 217.5C). No independent code review by a second person; no data reprocessing by the
validator outside the engine's own diagnostics.

## 3. Findings by severity
**High (2)**
1. **No forward P&L test exists for any of the 24 structures.** The board is a pricing and
   probability surface, not a strategy backtest — entry is today's price, exit is modelled at
   expiry intrinsic, and nothing on the board has been marked to a later real book. This is the
   finding that sets the rating; it stays open until the chain store spans several months
   (condition C1).
2. **The edge column was a pure variance artifact until 2026-08-30** — a noisy mean-reverting vol
   estimate sat in the empirical rescale's denominator, inflating its spread by a median 1.28×
   (above 1.0 on 213 of 213 symbol-expiry pairs measured) and making `edge_pp` positive on 100% of
   rows regardless of the structure or the name. Closed 2026-08-30 (v2), but kept as a High-severity
   finding because it is the strongest available evidence of how confidently wrong an unvalidated
   column on this board can be, and the same class of bug could recur in an untested corner.

**Medium (4)**
1. No bootstrap: `n_eff` and `sd_ratio` are the only uncertainty signals shipped, against a
   platform standard of date-clustered moving-block bootstrap CIs on every other measured tab.
2. The chain store is one day deep (banking began 2026-08-29); the current file's structure
   *selection* per symbol still inherits the v1, pre-fix top-8 ranking, so structures the biased
   ranking discarded (verticals, condors, short premium) are under-represented until the next full
   rebuild — a stated, not yet closed, side effect of the fix (condition C3 closed the re-ranking,
   but the selection pool itself refreshes only on the next full rebuild).
3. The far and LEAPS rungs cannot clear their own `n_eff ≥ 40` evidence bar at any name on any day
   (`n_eff` ~19 and ~7); their empirical half is blanked, and no rung comparison across near/mid vs
   far/leaps should be made on empirical grounds.
4. Edge is measured pre-cost: the median top pick's +2.2pp sits inside a plausible round-trip
   spread on many names, so a real-money reading needs a transaction-cost overlay that does not
   exist yet (condition C4).

**Low (3)**
1. Calendars value the surviving back leg at intrinsic, understating the true payoff — read only
   as a floor, never as an estimate.
2. European exercise is assumed throughout; deep ITM American puts and calls into a dividend carry
   assignment risk this engine does not model. Disclosed, and the affected structures are a minor
   share of the templates (protective puts, deep spreads), but not quantified.
3. Solo-owner development; no independent second-person code review before this validation, and no
   version control history predating this build.

## 4. Rating
**NOT VALIDATED.** Pricing, greeks and both probability engines were checked and the 2026-08-30 fix
removed a 1.28x variance artifact that had made 100% of rows positive — but no structure has ever
been tested against realised P&L. A "NOT VALIDATED" rating (rather than "NOT FIT") is used because
the mechanics are sound and cross-checked; what is missing is evidence, not a known defect in what
ships today.

## 5. Reliance
**May use**: choosing between structures once the name and the directional view are set elsewhere;
reading the mechanics — cost, max loss, breakevens, greeks, liquidity verdict — which are real at
every rung including far and LEAPS; reading the SIGN of `edge_pp` as a weak preference between two
otherwise similar structures on the same name. **May not use**: treating `edge_pp` as an expected
return, a realisable win rate, or a reason to size; comparing a near/mid row against a far/leaps row
on empirical grounds; acting on a row flagged `thin_history` or `untradeable`, or on a magnitude
smaller than the round-trip spread; reading calendars' payoff as anything but a floor; assuming
European exercise holds where it does not.

## 6. Conditions
- **C1** (open, blocked on data depth): run the forward P&L test once `data/chain_history` has
  several months of depth — re-price each shipped structure at a later banked date, mark to the
  real book, compare realised P&L with the `edge_pp` published on entry. Pre-register the horizon,
  the cost model, and the null (`edge_pp` has no relationship to realised P&L) before looking.
- **C2** (open): add a moving-block bootstrap CI on `edge_pp`, clustered by date.
- **C3** (done on the first full rebuild after 2026-08-30): re-rank on the corrected edge rather
  than inheriting the v1 selection.
- **C4** (open): model the round-trip spread and commission in `edge_pp`, or state the net figure
  alongside it.
- **C5** (done): keep the "NOTHING HERE IS VALIDATED" banner on the tab and in every export until
  C1 closes.

## 7. Next-validation trigger
Scheduled: 12 months from 2026-08-30, or immediately on either of: (a) `data/chain_history` reaches
enough depth to attempt the forward P&L test (C1) — the single change that would let this model
graduate out of "research"; (b) any recurrence of a variance- or bias-artifact of the kind found in
v1, on any column, at any rung.
