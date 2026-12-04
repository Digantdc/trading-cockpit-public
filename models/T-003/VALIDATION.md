# T-003 · Countries board — Correctness Review

**Status:** `n/a` — a tool. Reviewed for correctness, **not validated for predictive use**; the board
makes no forward claim. · **Review date:** 2026-08-31 · **Reviewer:** internal

## Scope and method

The two estimator families, the market × sector cell construction, the country recombination, the
cross-listing dedupe, and the macro series behind the board. The review method was a **full
independent replication**: the aggregation chain was rebuilt in Python from `rotation.json` +
`fundamentals.json` (10,593 merged rows, 217 cells) and matched the shipped board for **20 of 20
markets**. Evidence: `COUNTRY_METRICS_AUDIT.md`, `COUNTRIES_EXPANSION_SPEC.md`,
`MARKET_WEIGHT_SPEC.md`.

## Findings

**HIGH (correctness) — Tier 1: four metrics use the wrong recombination weight.** `countryAgg`
recombines sector cells with a cap-weighted arithmetic mean for everything that is not a price
multiple. That is valid only when the metric's denominator *is* market cap.

| Metric | Correct weight | Board (world mix) vs truth | Rank damage |
|---|---|---|---|
| Op Margin | revenue | US 20.2 vs **17.0** · Korea 17.7 vs **12.1** | 19% of pairs flip; Korea #5→#15 |
| Return (ROIC) | invested capital | US 15.9 vs **12.2** · Korea 12.6 vs **6.8** | 16% flip; Korea #6→#15 |
| Rev G | prior-period revenue | Korea 21.0 vs **10.9** · Germany **+2.2 vs −0.7** (sign flips) | 10% flip; India #4→**#1** |
| EPS G | prior-period net income | Korea 149.4 vs **64.2** · Netherlands 36.3 vs **10.8** | 13% flip |

Biased **upward in 19 of 20 markets**, because cap ÷ revenue is highest in the high-margin sectors, so
cap-weighting over-represents them in the revenue, earnings and capital bases. The All-markets row
inherits all of it: Op Mgn 18.35% against a pooled truth of 15.48%, Return 13.91% against 10.19%.
*What changes:* the four metrics must be recombined Sum/Sum on their own denominators.

**MEDIUM — Tier 2 leakage.** `EV/S` recombines on cap when the correct weight is revenue (errors to
+22%). `cod_eff`, `dso`, `capex_int` and `accruals` all take cap-weighted means of ratios whose
denominators are debt, revenue, revenue and total assets — `cod_eff` worst, since cap and debt are
near-uncorrelated. `med_roic` and `med_roic_cap` sit on the same board computed by two different
estimators, both labelled a return on capital, with no tooltip explaining the disagreement.

**MEDIUM — the same estimator family reaches the Capital face.** The client-side sector aggregate
prefers a cap-weighted mean of per-company ROIC over the Sum/Sum form, and that ROIC feeds the
aggregate DCF, so the upward bias propagates into aggregate Exit ×, Req g, Hurdle, FDep and the Burns
verdict. **Tracked as condition C4 on M-002**, not as a dependency of this tool — the three engines
documented here do not feed a model.

**MEDIUM — the legend contradicts the default.** The board says median; the default ⚖ family shows a
cap-weighted ratio of sums, and `applyAgg` overwrites every `med_*` key with the `wt_*` aggregate
before anything downstream reads it. The practical consequence: India's weighted P/E is 22.2× against
the US 21.4×, while the **median** Indian company is 33.4× against a US median of 22.9×.

**LOW — Tier 3.** `cov_pb` does not exist, so P/B alone is weighted by full sector cap including names
with negative or missing book value.

**LOW — macro symbol traps.** `ECONOMICS:xxGDG` is not `xxGDPD` (the deflator); the sovereign curve
starts at 1Y because the 3M instrument is quoted as a price; external-debt series mix currencies.
Every macro symbol must be verified against a published figure before display.

## What the review confirmed as correct

The four price multiples, verified to the decimal, and the whole chain reproducing for all 20 markets.
The cross-listing dedupe, which removed roughly $18T of double-counted capitalisation. Free-float
weighting on `Wt %` with full cap retained on `Mkt Cap`. The world-mix mode, which is what makes
"expensive" separable from "differently composed" at all.

## Rating and reliance

**Rating: FIT FOR LIMITED USE (tool).** CAN rely on the four price multiples, on the world-mix
standardisation, on World % / Coverage after dedupe, and on the ≈ Typical family as genuine medians.
CANNOT rely on Op Margin, Return, Rev G, EPS G or EV/S on the ⚖ family, on any country ranking that
turns on those four, or on a macro cell that has not been checked against a published figure.

## Next-review triggers

The Tier 1 estimator fix is applied (this review is superseded on that day); a market is added; the
dedupe rule or the free-float source changes; a new macro series is put on the board; or `qa_checks`
C12 reports a GICS coverage gap in any market.
