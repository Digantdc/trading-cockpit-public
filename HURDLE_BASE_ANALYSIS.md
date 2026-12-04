# Which lookback? — measured, 2026-08-25

Two questions, both answered out-of-sample on real data rather than by convention:
**(1)** what trailing revenue window should Hurdle compare against, and
**(2)** is the 5-year beta the right one for WACC.

Method in one line: at each past origin, compute the trailing estimate, then measure
what the company/stock **actually did next**, and score the windows against each other
on the *same* names and the *same* origins.

---

## 1 · Revenue window — the Hurdle base

**Data:** 20 years of fiscal revenue for 3,491 US names (`total_revenue_fy_h`).
**Test:** trailing CAGR over w years → realised CAGR over the **next 5 years**.
**Sample:** 9,100 matched observations across 1,979 names, every window on identical rows.

| trailing window | MAE | RMSE | **Spearman** | bias |
|---|---|---|---|---|
| 1y (TTM — today's base) | 0.1422 | 0.2359 | 0.178 | −1.5pp |
| 3y | 0.1093 | 0.1793 | 0.216 | −1.8pp |
| **5y** | 0.1019 | 0.1651 | **0.222** | −2.2pp |
| 7y | **0.0976** | **0.1551** | 0.194 | −1.6pp |
| 10y | 0.0984 | 0.1609 | 0.158 | −1.0pp |

**Three findings.**

1. **Going multi-year is the win, and it is not close.** TTM's error is ~40% worse than
   any multi-year window. This alone justifies changing the base.
2. **5y beats 3y on every metric.** Not a tie — lower error and better ranking.
3. **Ranking power peaks exactly at 5 years and decays after.** 7y and 10y have slightly
   lower absolute error but materially worse Spearman (0.194, 0.158 vs 0.222). Hurdle's
   job is comparative — which names must accelerate versus decelerate — so **ranking is
   the criterion, and it selects 5y.** This is the empirical form of "7 years describes a
   company that no longer exists."

**Every window is optimistic by 1–2pp.** Trailing growth systematically overstates the
next five years. That is the deceleration base rate showing up as a measurable bias, and
it belongs in the tooltip.

### The cyclicality question — the hypothesis was wrong, but something better turned up

Split by each name's own revenue-growth volatility (data-driven, not sector labels):

| | steady third: MAE / Spearman | volatile third: MAE / Spearman |
|---|---|---|
| 1y | 0.0661 / 0.324 | 0.2391 / 0.083 |
| 3y | 0.0480 / 0.446 | 0.1874 / 0.061 |
| **5y** | 0.0450 / **0.474** | 0.1740 / 0.066 |
| 7y | **0.0438** / 0.441 | **0.1660** / 0.044 |
| 10y | 0.0443 / 0.390 | 0.1668 / 0.014 |

**A shorter window does not help cyclicals — the longer windows have LOWER error for
them** (5y/7y beat 3y). The intuition that "5 years is stale for a company in a different
cycle now" does not survive contact with the data.

**What is true is worse, and more useful:** for volatile names **no trailing window has
meaningful ranking power at all** — Spearman 0.014 to 0.083, against 0.39–0.47 for steady
names. Trailing growth tells you almost nothing about a cyclical's next five years. The
fix is not a shorter window, it is **flagging the row**: Hurdle should carry a marker when
a name's own revenue-growth volatility sits in the top third, the same way FDep marks a
low-confidence valuation.

---

## 2 · Beta window — keep 5-year

**Data:** daily returns 1999–2026, 3,496 US names, market proxy = equal-weight top-300 by
market cap (**corr 0.956 with SPY**). Matched origins, matched names.

**Predicting realised beta over the next 2 years** (10 origins, ~2,314 names each):

| window | MAE | Spearman |
|---|---|---|
| 1y | 0.3192 | 0.612 |
| 2y | 0.2922 | 0.604 |
| **3y** | **0.2871** | 0.607 |
| 5y | 0.2888 | 0.601 |

**Predicting realised beta over the next 5 years** (4 origins, ~2,061 names each):

| window | MAE | Spearman |
|---|---|---|
| 1y | 0.3267 | 0.518 |
| 2y | 0.2959 | 0.534 |
| 3y | 0.2759 | 0.576 |
| **5y** | **0.2692** | **0.599** |

**Stability — mean |beta(t) − beta(t−1y)|:**

| 1y | 2y | 3y | 5y |
|---|---|---|---|
| 0.343 | 0.188 | 0.149 | **0.073** |

**Verdict: 5-year, and the existing choice is correct.** Over two years 3y and 5y are a
statistical tie (0.6% apart). Over **five** years — the horizon a 7-year DCF actually
discounts over — 5y wins on both error and ranking. And it is **twice as stable**: a
3-year beta would drift 0.149/yr versus 0.073, which at a 5% ERP is 0.74pp versus 0.37pp
of WACC churn a year, i.e. ~5.7pp versus ~2.8pp of annual Req g noise from beta drift
alone. 1-year is worst on every measure, confirming the note already in the code.

**Caveat worth stating on the tab.** A beta MAE of ~0.27 is ~1.4pp of cost-of-equity
error, which at the model's own 7.7pp-per-pp sensitivity is **~11pp on Req g**. The
published ±8pp precision is optimistic; beta estimation alone exceeds it.

---

## 3 · What changes if Hurdle moves to a 5-year base

| basis | coverage | median | "must accelerate" |
|---|---|---|---|
| today (intercept vs TTM) | 98% | **+7.7pp** | 58.8% |
| CAGR vs TTM | 98% | +0.5pp | 51.5% |
| CAGR vs trailing 3y | 99% | +3.0pp | 58.8% |
| **CAGR vs trailing 5y** | 95% | **−1.3pp** | **45.8%** |

3y and 5y **disagree on direction for 18.5% of rows**, median gap 5.5pp — this is a real
choice, not a cosmetic one.

**On a live screen (Req g CAGR vs each base):**

| | Req g | as CAGR | TTM | 3y | 5y | Hurdle today | → 3y | → **5y** |
|---|---|---|---|---|---|---|---|---|
| SNDK | 54.2 | 24.7 | 175.3 | 49.3 | — | **blank** | **−24.6** | 3y (no 5y history) |
| MU | 45.6 | 21.3 | 167.0 | 6.7 | 11.8 | **blank** | +14.5 | **+9.5** |
| NVDA | 73.6 | 32.3 | 70.7 | 100.0 | 66.9 | +2.9 | −67.7 | **−34.6** |
| GOOGL | 47.2 | 21.9 | 20.2 | 12.8 | 17.2 | +27.0 | +9.1 | **+4.7** |
| NFLX | 41.7 | 19.7 | 17.6 | 12.7 | 12.6 | +24.1 | +7.0 | **+7.1** |
| META | 22.1 | 11.6 | 27.7 | 19.9 | 18.5 | −5.6 | −8.3 | **−6.9** |
| INCY | −12.0 | −3.0 | 26.9 | 14.8 | 14.0 | −38.9 | −17.8 | **−17.0** |

SNDK and MU currently show **nothing** — the ±100% guard blanks them because their TTM
prints are +175% and +167%. On a multi-year base both get a real number, and they say
opposite things: SNDK's price accepts a 25-point slowdown from its 3-year record; MU's
still needs ~10 points of acceleration over its 5-year record, because the 5-year CAGR
averages the cycle down to 11.8%.

NVDA moves from "+2.9, must accelerate" to "−34.6, accepts a large slowdown". The 3-year
base (100% CAGR) is visibly the wrong one for it; the 5-year (66.9%) is the sober read.

---

## Recommendation

1. **Req g displays the 7-year CAGR**; intercept and year-1 rate move to the tooltip.
2. **Hurdle = required CAGR − trailing 5-year revenue CAGR**, with a **5y → 3y → TTM**
   fallback ladder and a basis marker on the cell, matching the existing `cf_basis` /
   `bs_basis` / ⏱ convention.
3. **Keep `beta_5_year`.** Measured, not assumed.
4. **New flag:** mark Hurdle where the name's revenue-growth volatility is top-third —
   there the column has no demonstrated ranking power.
5. Document the 1–2pp optimistic bias in any trailing base, and correct the stated Req g
   precision from ±8pp to something honest about beta error.

---

## Shipped — 2026-08-25

All five recommendations are live. One refinement surfaced during the build.

**The volatility flag needed a recency cap.** Run over the full 20-year array it flagged
companies for hypergrowth they left behind a decade ago — Meta reads 0.462 across its
whole history (2008–2012 revenue went $272m → $3.7bn) against **0.153** over the last ten
years, and Incyte 0.613 against **0.116**. Both were being marked as unpredictable
cyclicals on the strength of their startup years. Capping the window at the ten most
recent observations moves the flag on **328 US names** and moves them the right way:
Wolfspeed and Broadcom come in, Meta and Incyte drop out, Micron and Nvidia stay.

**Live result on the US tape:**

| | before | after |
|---|---|---|
| Hurdle coverage (of rows with Req g) | 98.0% | **99.6%** |
| basis used | TTM only | 5y 1,611 · 3y 53 · TTM 15 |
| median Hurdle | +7.7pp | **−1.6pp** |
| "must accelerate" | 58.8% | **45.1%** |
| volatility-flagged | — | 470 (28%) |

Round-trip assertion still passes at 3,158 rows, median error 4.2e-15 — the forward and
reverse runs remain the same model.

**Files touched:** `pipeline/fetch_valuation.py` (`_path_cagr`, `_rev_history`, the ladder
in `reverse_dcf`, the pooled flag in `main`), `web/app.js` (Req g and Hurdle columns, the
Expectations panel's break-even annotation), `web/styles.css` (`.hbasis`),
`CAPITAL_METRICS_PLAYBOOK.md` §4/§5/§8, `CAPITAL_QUICK_MODEL.md` §2.

## Not fixed here — the SEC half is broken

Unrelated to this work and pre-dating it, but it showed up in every run:

```
! SEC unavailable (NameError: name 'norm_sym' is not defined)
coverage: … marginal 0% … SBC 0%
```

**SBC/Rev, FCF−SBC Yld and the marginal cost-of-debt badge are silently blank tape-wide.**
The playbook quotes real values for these from 2026-08-23, so it broke after that. It is a
plain NameError, not a data or credentials problem — though `SEC_CONTACT` also still needs
setting.
