# M-028 Country relative-return ranker — frozen G0 specification

Frozen 2026-10-19 (lane E4), BEFORE any data pull, feature audit or fit. Changes after this point go into
`experiments.log` with a reason. The target, horizons, baselines and success criteria below do not change for v1.

## Decision
- Decision-maker: the owner. Frequency: monthly, after the last session of each calendar month.
- Decision it informs: which of the 22 Cockpit markets to lean toward (top third) or away from (bottom third)
  in the country sleeve for the next quarter to half-year, against the cap-weighted world composite.
  It is CONTEXT on the Macro tab; it never sizes or places a position.
- Surfaces (recommendation only, no edits in v1): Macro 🌐 Countries board and the Macro verdict strip.

## Universe and clock
- Markets: the 22 keys of `web/data/world_cap.json` `by_exchange` (US, India, Japan, Korea, Hong Kong, Taiwan,
  Canada, Singapore, UK, Germany, France, Switzerland, Netherlands, Italy, Spain, Sweden, Denmark, Norway,
  Poland, Finland, Australia, China). Candidate symbols per market: `code/universe.py`.
- Composite of market i, in USD: P_i(d) = local PRICE index close × USD per local unit, both the latest final
  close at or before date d (as-of join). Preference order, fixed: (1) TradingView local price index × TradingView
  FX leg; (2) the US-listed iShares MSCI country ETF close (already USD) when (1) is shorter than 15 years or the
  only local index is a total-return index (XETR:DAX, OSL:OBX). Every market's choice is flagged on the card.
- Clock: US sessions (TVC:SPX dates). Rebalance date t = last US session of each calendar month.
  Session t+h = the h-th US session after t.

## Target (exact) and horizons
**y_i(t,h) = P_i(t+h)/P_i(t) − 1 − R_W(t,h)**, h ∈ {63, 126} US sessions, where
R_W(t,h) = Σ_j w_j(t)·[P_j(t+h)/P_j(t) − 1] over markets with data at t, and w_j(t) ∝ cap_j(2026-10-16)·P_j(t)/P_j(2026-10-16)
(cap weights from world_cap.json back-drifted by each composite's own USD price; issuance is ignored — disclosed).
The forecast is the RANK of y across the markets available at t. Because R_W is common to all markets on a date,
every rank metric below is invariant to the world-composite approximation; it only moves the level of y.
Price returns only (no dividends) for every market; the dividend-yield difference across markets is a disclosed bias.
Undefined while t+h has not closed.

## Inputs allowed (point-in-time rules)
Closes ≤ t only. ECONOMICS prints: reference date ≤ t − 45 days (CPI, ToT ≤ t − 75 days); policy-rate decisions
dated on decision day, used from t+1. Valuation snapshots (data/valuation_history.parquet, since 2026-08-22) are
too short for training and are NOT a v1 input.

## Baselines that must be beaten out of sample (identical splits)
| id | baseline |
|---|---|
| B1 | 12-1 momentum of the USD composite: P_i(t−21)/P_i(t−252) − 1 |
| B2 | yield-differential carry rank: 2Y yield of the market's CURRENCY − US 2Y (EUR markets all use TVC:DE02Y); fallback where no 2Y history: policy-rate differential (ECONOMICS:xxINTR − USINTR) |
| B3 | equal weight (no information): IC 0 by construction; the long-only comparison is top-third vs all-markets equal weight |

## Variants (pre-registered; nothing else is compared in v1; ≤ 5 × 2 horizons = 10 tests)
| id | variant |
|---|---|
| V1 | z(B1) + z(B2), equal weights, cross-sectional z per date |
| V2 | V1 + real policy rate (policy − CPI YoY) + curve slope (10Y − 2Y), equal weights |
| V3 | V2 + terms-of-trade momentum (6-month change of ECONOMICS:xxTOT) |
| V4 | pooled ridge on the V3 features (per-date cross-sectional z), alpha from a fixed grid {0.1, 1, 10, 100} chosen on the training window only |
| V5 | V1 with 6-1 momentum in place of 12-1 (sensitivity, never the headline) |

## Validation protocol
- Rolling-origin walk-forward, expanding window, refit each January; first test year = the first year with
  ≥ 8 years of training rebalance dates. Purge: drop training dates whose window t..t+h crosses the cutoff.
  Embargo one month. Final hold-out: rebalance dates from 2024-01-31 on, untouched until the final read.
- Date-clustered inference: one observation per rebalance date (the cross-sectional Spearman IC of that date).
  Mean IC with Newey-West s.e. (lag 2 for h=63, 5 for h=126) and a moving-block bootstrap over dates
  (block 3 / 6 months); the larger s.e. is reported. n is stated as dates, never market-months.
- Multiple testing: Benjamini-Hochberg across all horizon × variant comparisons against B1, q ≤ 0.10.
- Reported for every variant and baseline: walk-forward mean rank IC ± s.e.; top-minus-bottom third spread of y
  (mean, HAC s.e.); one-way turnover of the top third per rebalance; per-year hit rate = share of rebalance dates
  in each calendar year with a positive top-minus-bottom spread; hold-out values beside the walk-forward ones.

## Success criteria (stated before modelling)
A variant is adopted only if, out of sample, its mean IC beats B1 by ≥ 0.03 with BH q ≤ 0.10 AND its hold-out
top-minus-bottom spread is positive after 0.25 % one-way cost per unit turnover. Otherwise the headline is
**"nothing beats 12-1 momentum of the composites"** and B1 (or nothing) is what gets displayed.

## Data-sufficiency gate (G1) — checked before any fit
The usable target panel (the longest stretch where composite and USD leg both exist without a hole > 31 days)
must be ≥ 15 years for at least 11 of the 22 markets. Below that, STOP: no fit, no output file; the lane hands the
main session the exact TradingView symbols and puller to extend the panel (docs/PULL_PLAN.md). Re-check with
`python3 models/M-028/code/inventory.py --gate` (exit 0 PASS, 3 STOP).
Rationale: 22 markets × monthly dates with 3- and 6-month overlapping labels give roughly n/3 and n/6 effective
dates; a 2016+ panel leaves ~40 test dates (s.e. of mean IC ~0.07–0.09) and misses 2008 and the 2011–12 euro crisis.

## Scope and tier
In scope: 22 markets, USD investor, 63/126-session ranks, monthly. Out of scope: daily timing, hedged returns,
single stocks, leverage. Tier 3 (context display only); self-validation plus one independent review before display.

## G1 result (2026-10-19)
See `docs/INVENTORY_2026-10-19.md` (generated by `code/inventory.py`) and the lane report state/LANE_E4_country_rr.md.
