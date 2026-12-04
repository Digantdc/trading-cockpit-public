# T-002 · Cost-of-capital calculator — Validation Report

**Class:** tool · calculator with **`review_as_model = true`**, so it is rated rather than merely
reviewed (PRA SS1/23 deterministic quantitative method; SR 26-2 immaterial-model tier).
**Rating: FIT FOR PURPOSE — WITH CONDITIONS** · **Date:** 2026-09-01 · **Next review:** 2027-09 (12m)

## Scope

The CAPM cost of equity, the market-value-weighted WACC, `roic_net`, `cost_of_debt_q` (effective,
marginal, `debt_scale`) and the `markets.py` assumption table. Out of scope: the reverse-DCF inversion
that consumes them (M-002) and the lens suite (M-003).

## Evidence reviewed

`CAPITAL_METRICS_AUDIT.md` §4.1-4.3 and §2.2 (the metric-by-metric audit against a live tape),
`HURDLE_BASE_ANALYSIS.md` §2 (the beta-window study), `FUNDAMENTALS_ASSESSMENT.md` §5 (the
cost-of-debt design), `DATA_CONSISTENCY_FINDINGS.md` (C3, C8), and a code read of the WACC block,
`roic_net` and `cost_of_debt_q`. Independently re-derived: the WACC weights and `roic_net`'s
cash-netting. Relied on as reported: the 1,785-filer debt-base measurement and the beta-perturbation
results.

## Findings

**HIGH (correctness — corrected in code).** The effective cost of debt divided interest accruing on
**all** indebtedness by the SEC `LongTermDebt` family alone, overstating every filer whose debt is not
mostly bonds (Microsoft 7.73% against a real coupon near 3%). A per-row `debt_scale` — median 1.13×,
2.35× at the 90th percentile across 1,785 filers, floored at 1.0 — is implemented in
`cost_of_debt_q`. **However, `CAPITAL_METRICS_AUDIT.md` still lists §4.1 as not done.** The code and
the audit disagree; resolve the status, do not touch the code.

**MEDIUM.** The discount rate is published with **no uncertainty**. One beta per name, clipped to
[0.3, 3.0]; a WACC clipped to [0.05, 0.20], where a row at a bound is censored rather than measured.
The beta5 / beta1 badge is the only visible signal that a rate is unstable, and the window choice
alone moves **8% of ◆ Capital verdicts** (IBM: WACC 7.6% vs 10.6%, required growth −4.5% vs +17.9%).

**MEDIUM.** `cod_spread` and `cod_marg` — the sharpest credit read on the face — cover **2.3%** of
the tape. At that coverage the column reads as absent for almost everyone and should be a badge
(audit §4.2/4.3).

**MEDIUM.** `credit_warn` is a decile threshold wearing an absolute label. It is not a credit opinion.

**LOW.** ERP is a convention (mature-market 5.00% plus the sovereign rating's default spread), not a
measurement, and is applied uniformly within a market regardless of where revenue is earned.

**LOW.** The sovereign-yield cache goes stale after 7 days by design; `RF_FALLBACK = 4.71%` is a US
number and would be wrong for any other market if it were ever reached.

## What the review confirmed as correct

The after-tax treatment of debt and the statutory-marginal choice for NOPAT. Cash-netted invested
capital, with a floor on the base and a cap on the result. The `rf + 2pp` fallback, which prevents a
missing filing from producing an all-equity WACC on a levered company. The marginal rate being
**nulled and flagged `cod_pending`** rather than computed on a partial accrual. `debt_scale` floored
at 1.0. Every `rf_sym` verified live 2026-08-23 and every tax rate carrying a `tax_note`.

## Reliance

**CAN rely on** WACC, ROIC and ROIC − WACC as ranking-grade inputs within a market, and on the
assumption table being what `markets.py` documents.
**CANNOT rely on** a clipped WACC as a level, on `cod_spread` / `cod_marg` as coverage-wide reads, on
`credit_warn` as a credit opinion, or on any single-name rate having a stated confidence interval.

## Conditions

| ID | Condition | Status |
|---|---|---|
| C1 | Resolve the code-vs-audit disagreement on `debt_scale` (§4.1 listed open, fix shipped) | open |
| C2 | Demote `cod_spread` / `cod_marg` to badges while coverage stays near 2.3% | open |
| C3 | Mark rows whose WACC sits at either clip bound, so a censored rate is visible as censored | open |
| C4 | Keep `qa_checks` C8 in the nightly path | check written, `run_all.sh` wiring open |
| C5 | Re-verify every `rf_sym`, ERP and tax rate on each market addition | standing |

## Next-review triggers

A market is added or an ERP / tax rate changes; the beta source, window or clip changes; the WACC clip
band moves; SEC interest coverage drops materially; `qa_checks` C8 fails on two consecutive nights; or
the outputs are proposed for an automatic sizing rule, which voids the reliance statement above.
