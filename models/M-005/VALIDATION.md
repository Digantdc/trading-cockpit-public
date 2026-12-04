# M-005 — Options Picks structure selector · Validation report

**Date** 2026-09-03 · **Validator** Internal model-risk review (desk lane O1) — code read, live-feed
replication and evidence review; no independent backtest was built.
**Rating — NOT VALIDATED (structure, direction, strikes) · FIT FOR LIMITED USE (vol-regime legs only)**
**Findings** High 1 · Medium 4 · Low 2

## 1. Scope

In scope: the six-step cascade in `pipeline/engine_options_picks.py` — gates, vol regime, direction lean,
structure map, strike selection, pricing — the `conviction()` ranking, the portfolio rules, the forward
scoreboard, and the platform exporter. Out of scope: the upstream feeds, each carded separately (T-005 chain
pipeline, M-004 tags, M-007 wings, M-010 dealer gamma).

## 2. Evidence reviewed

- `web/data/options_picks.json` (12 live picks across two vintages, as_of 2026-08-31) and the tab's scoreboard.
- `web/data/options_audit.json` (T-006) for the inherited vol-regime legs.
- `OPTIONS_ASSESSMENT.md`, `OPTIONS_METRICS_GUIDE.md`, and the tab's own `trackDesc` copy in `web/app.js`,
  which already states: *no structure tested against forward P&L*.
- Source read of the engine; independent re-implementation of `conviction()` in `models/M-005/export_outputs.py`.

## 3. Findings

### High

**H-1 — Structure selection, the model's entire purpose, has no forward-P&L test.** Seven templates, chosen by
a regime × direction map, and not one of them has ever been scored against what it would have paid. The status
is *self-tracking*, not validated. The engine is honest about this and the tab says so; this report formalises
it into a rating. *Change required:* until a per-structure forward test exists, published structures are
proposals for hand review and must not be sized off (C1).

### Medium

**M-1 — Direction gates half the structure table and is explicitly unmeasured.** The bull / neutral / bear lean
comes from close vs SMA50/SMA200. The edge-lab re-validation found momentum and MA-stack inputs flat or
sign-flipping out of sample, and the engine labels the lean as unmeasured. An unmeasured input selecting half
the decision space is the largest structural weakness after H-1. *Change:* pre-register a direction test, or
drop the lean and publish neutral-only structures (C4).

**M-2 — Cost, breakeven and R:R inherit Black-Scholes theo whenever no book exists.** `px_src` records this
per row, which is the right disclosure, but every derived economic column silently changes meaning with it.
*Change:* log the fill actually achieved against the published cost so the theo-vs-quote gap becomes
measurable (C3).

**M-3 — Wing and gamma adjustments can flip the structure and are unmeasured.** `wing_edge` > 1.3 downgrades a
spread to an outright and < 0.8 does the reverse; strikes are snapped to `gamma_peak_strike`, which rests on
M-010's dealer-sign assumption. Nothing measures how often either changes the published trade.

**M-4 — The scoreboard is being read too early.** Six matured picks (hit rate 33.3%, median P&L −62, median
−77.2% of risk) is noise in both directions. *Change:* re-read at ≥30 matured picks, split by structure and by
vol regime, with a minimum-n gate before any number is displayed as a result (C2).

### Low

**L-1 — Multiple vintages in one feed** mean a symbol can appear twice with different structures (C appears
twice in the current feed). Correct behaviour, but it makes the ranked list read as longer than the live book.
**L-2 — No benchmark structure is priced alongside the chosen one.** The obvious comparison — express the same
regime as the simplest possible structure — is cheap to add and would give the structure decision something to
beat.

## 4. Section notes

**Conceptual soundness.** The decision order is the right one and is honest about its own evidence: the
measured step comes first and every later step is labelled as reasoning. **Refusing to rank on R:R is the
single best design choice here** — sorting spreads by payout surfaces the widest, least likely trades. The gap
is between "the regime is measured" and "the trade is chosen", and it is wide.

**Data quality.** Three upstream feeds with known holes: sampled OI (T-005) undercounts the book, wings are a
diagnostic (M-007), dealer gamma rests on a sign assumption (M-010). `straddle_edge` is null on many rows,
which silently blocks `long_straddle`; `atm_spread_pct` is null on most, which weakens the spread gate.

**Implementation.** Clean and self-contained. `conviction()` matches the documented ranking and was replicated
exactly by the exporter.

**Replication.** The 12 live picks were re-ranked from the feed with an independent implementation of
`conviction()`; order and values reproduce. Scoreboard figures were read from the feed, not recomputed.

**Backtesting.** None at structure level. The inherited vol-regime evidence is one regime, ~11 months,
overlapping windows and a survivorship-filtered IV history; the independent lens panel (M-006) later found
that the strongest of those legs, `iv_pctile ≤ 10`, sign-flips between chronological halves.

**Benchmarking / Sensitivity / Monitoring / Governance.** See L-2 and M-4. Nothing measures how the pick set
changes as the thresholds move, nor how often an adjustment flips a structure. The append-only log plus
`score_forward()`/`scoreboard()` is the right monitoring shape; what is missing is a per-structure breakdown
with a minimum-n gate.

## 5. Reliance

**May rely on**
- The buy-premium / sell-premium call implied by the vol regime (`iv_pctile`, `vrp`) — audited (T-006).
- The gates (liquidity, spread, DTE) as a hard exclusion list.
- The published structure as a **starting proposal for hand review**, read with `px_src` and the caveats strip.

**May not rely on**
- The structure map, the direction lean, the strike choice or the wing/gamma adjustments as measured signals.
- R:R as a ranking or an expectancy.
- Theo-priced rows (`px_src = theo`) as fillable prices.
- The scoreboard as evidence in either direction at n = 6.
- **The platform's forward tracking as a score of the trade: it follows the UNDERLYING symbol's price, not the
  structure's P&L.**

## 6. Conditions

| ID | Condition | Status |
|---|---|---|
| C1 | Do not size off this engine; treat published structures as proposals for hand review while the structure map is untested. | standing |
| C2 | Re-read the scoreboard at ≥30 matured picks, split by structure and by vol regime, before any claim of edge. | open |
| C3 | Log the fill actually achieved against the published cost so the theo-vs-quote gap is measurable. | open |
| C4 | Pre-register a direction test, or drop the lean to neutral-only structures. | open |

## 7. What a validation would need

A forward-P&L test at structure level: for each template, the realised payoff at expiry intrinsic against
(a) the same view expressed as the simplest structure and (b) not trading, over enough matured picks to
separate them — with the vol regime held fixed, since that leg is already measured and would otherwise carry
the result. Nothing short of that changes the NOT VALIDATED rating on structure choice.

## 8. Next validation trigger

Whichever comes first: (a) ≥30 matured picks in the log; (b) any change to the structure map, the direction
rule or the thresholds; (c) the T-006 audit is re-run; (d) 12 months from this date.
