# T-002 · Cost-of-capital calculator (WACC / ROIC / cost of debt) — Development Document

**Code:** `pipeline/fetch_valuation.py` (cost-of-capital block ~lines 740-800, `cost_of_debt_q`
~line 1030) + `pipeline/markets.py` (384 lines) · `roic_net` imported from `fetch_fundamentals`
**Class:** tool · calculator, **`review_as_model = true`** · **Version:** v2

## Purpose and use

Supply one defensible discount rate and one defensible return-on-capital figure per name, per market.
Consumed by **M-002** (the reverse DCF's discount rate and terminal fade) and **M-003** (cost of
equity for the D, B and K lenses), and displayed directly as the `WACC`, `ROIC−WACC`, `CoD`,
`CoD New` and `Spread` columns on the Companies ◆ Capital face.

## Business need

Both valuation layers were written for one market and hardcoded four US constants: the risk-free rate
(`^TNX`), a 5% equity risk premium, a 4% terminal growth bar, and a 21% tax rate inside `roic_net`.
**None survives a border crossing.** An INR cash flow discounted at the UST yield is wrong by roughly
2pp before any company-specific input is read, and a flat 21% overstates NOPAT — and therefore ROIC —
for every Japanese, Korean and Canadian name while understating Hong Kong's. So the constants became
a table keyed by the same `region` string `universe.csv` uses, and both layers read the table.

## Methodology

```
coe   = rf + beta5.clip(0.3, 3.0) × erp
cod   = cod_eff where it sits in [1%, 25%], else rf + 2pp
wacc  = (coe × mcap + cod × (1 − tax) × debt) / (mcap + debt),  clipped to [0.05, 0.20]
roic  = 100 × EBIT × (1 − tax) / (debt + equity − cash)
```

Cost of debt falls back to `rf + 2pp` rather than to nothing, so a missing filing cannot silently
produce an **all-equity WACC on a levered company**. `wacc_alt` is the identical calculation on the
1-year beta; it values nothing and exists only to say how much of the discount rate is an artefact of
the estimation window.

**Why the 5-year beta, and not by convention.** Measured on the live tape: the two betas correlate
just **+0.33**, they disagree by more than 0.5 on **45%** of names, and the 1-year figure goes
negative for defensive names — KO −0.04, AT&T −0.45 — which breaks CAPM outright (AT&T's cost of
equity would price below the risk-free rate). The clip only rescues those rows by overriding the
input, and an input that needs rescuing for a fifth of the tape is not an input. The 5-year window
also has five times the observations. But the **disagreement is real information**: IBM prints
beta 0.69 vs 1.47, WACC 7.6% vs 10.6%, and its required growth swings from −4.5% to +17.9% — flipping
the verdict from "priced low" to "terminal bet" on the estimation window alone. Across the tape **8%
of verdicts move**, so the alternative is surfaced beside the number rather than replacing it.

**`cost_of_debt_q` — two numbers, measured differently on purpose.**
*Effective* — annualise one quarter's interest over the average debt across that quarter, choosing the
most recent quarter where the balance was **stable** (|change| < 15%), so a raise distorts at most one
quarter instead of smearing across twelve.
*Marginal* — `4 × (interest_after − interest_before) / (debt_after − debt_before)`, where the "after"
quarter must be one the new debt was outstanding for **all** of; where no full post-raise quarter has
been filed the row is nulled and flagged `cod_pending`.

**The debt-base correction (`debt_scale`, 2026-08-23).** The numerator is an SEC interest-expense
concept that accrues on **all** indebtedness — finance leases and short-term borrowings included —
while the denominator is the SEC `LongTermDebt` family, which is bonds and term loans only. Dividing
one by the other overstates every filer whose debt is not mostly bonds: Microsoft printed **7.73%**
against a real weighted-average coupon near **3%**, because $2.4bn of interest on a $128.8bn book was
charged against the $40.3bn the tag captures. Measured across **1,785 filers**, the full book is a
median **1.13×** the tagged long-term figure, 1.40× at the 75th percentile, **2.35×** at the 90th, and
more than 1.5× on **22%** of rows. `debt_scale` is that ratio, per row, floored at 1.0 (interest
accrues on at least the tagged debt) and capped so a bad join cannot divide the rate to nothing.

## The assumption table (`markets.py`)

Per market: `region`, scanner slug, currency, symbol suffixes, exchange filter, `rf_sym` (the local
sovereign 10Y — all seven original symbols **verified live 2026-08-23**), `erp` and `tax` with a
`tax_note`. ERP by Damodaran convention: mature-market **5.00%** (US, Canada, Singapore, Germany)
plus the sovereign rating's default spread, up to **7.20%** for India (Baa3); Japan 5.68%, Korea
5.38%, HK / Taiwan / UK 5.47%. Tax rates are the **statutory marginal** rate, not an effective rate,
because `NOPAT = EBIT × (1 − t)` asks what the next dollar of operating profit is taxed at — effective
rates embed one-off credits and prior-year settlements that a perpetuity must not capitalise. US 21%
federal (state tax is not added: it is deductible and varies 0-11.5% by domicile, which the scanner
does not serve); India 25.17% (22% new-regime base + 10% surcharge + 4% cess); Japan 30.62%;
Hong Kong 16.5%. The sovereign-yield cache (`data/sovereign_yields.json`) is treated as **stale**
beyond `RF_MAX_AGE_DAYS = 7`, not as a fallback; `RF_FALLBACK = 4.71%` is used only if the live fetch
fails.

## Assumptions and limitations

CAPM holds well enough to rank. Invested capital is net of cash. Interest accrues on at least the
tagged long-term debt. **One beta per name with no history**, so the discount rate carries no
confidence interval. The WACC clip `[0.05, 0.20]` censors both tails and a row at a bound is a
censored answer, not a measured one. Cost of debt is SEC-only outside the vendor's field, so non-US
rows lean on the vendor's effective rate or on `rf + 2pp`. ROIC is masked for Financials and Real
Estate, because invested capital is not a capital base when debt is the raw material. ERP is a
convention applied uniformly within a market regardless of where the company earns its revenue.

## Testing done

Correctness review: independent re-derivation of the WACC weights and of `roic_net`'s cash-netting;
the debt-base ratio measured across 1,785 filers; the beta-window comparison measured on the live tape
and out of sample in `HURDLE_BASE_ANALYSIS.md`; nightly `qa_checks.py` **C8**, which asserts
`wacc ∈ [0.05, 0.20]` along with the other DCF identities, and **C3**, which watches the SEC interest
family's null rate.

## Classification reasoning

* **T0 complex?** No, and this is where the chain would stop even if T1 did not: CAPM plus a
  value-weighted average is closed-form arithmetic, exactly the kind of deterministic calculation
  SR 26-2 excludes.
* **T1 estimates an unknown — NO.** Given beta, the ERP, the tax rate and the debt book, every output
  is determined. Under platform rule (a) — *classify the estimation step, not the arithmetic wrapper*
  — the estimation lives in whatever produces beta and the ERP, which here are **inputs**, not
  products of this code.
* **T2 theory with assumptions — yes** (CAPM), but T1 already failed, so the class is settled.
* **T3 changes a decision — yes**, indirectly: it sets the hurdle every valuation column is measured
  against.

**Verdict: `tool · calculator` with `review_as_model = true`.** It is material and input-sensitive —
1pp of WACC moves M-002's implied growth by roughly **7.7pp**, and the beta window alone moves 8% of
verdicts — and it feeds two models. That is precisely the PRA SS1/23 "deterministic quantitative
method" condition, so it is tiered and validated like a model even though it is classified as a tool.
This is why T-002 carries a rated validation rather than the `status: n/a` the other tools use.

## Frequency and operations

Computed **daily** inside `fetch_valuation` on `run_all.sh` 22:30 SGT and the 06:15-09:15 SGT
settled-close ladder. Data refresh daily. **Retrain n/a** — nothing is estimated; the assumption table
is a documented convention reviewed on a re-audit. Revalidation 12 months.

## Change log

| Version | Date | Change |
|---|---|---|
| v1 | 2026-08-22 | US-only: hardcoded `^TNX`, ERP 5%, terminal bar 4%, tax 21% inside `roic_net` |
| **v2** | 2026-08-23 | `markets.py` assumption table keyed by the universe's own region string (rf symbol, ERP, statutory tax, `tax_note`); `roic_net` takes `tax` as a required argument; `cost_of_debt_q` gains the `debt_scale` correction and the effective/marginal split with `cod_pending` |
