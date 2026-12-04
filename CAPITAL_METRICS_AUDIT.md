# ◆ Capital — metric-by-metric accuracy audit

> **STATUS 2026-08-23: items 1–4 of §8 are BUILT AND LIVE**, plus the two renames.
> What shipped, and what it did to the live tape:
>
> | Fix | Shipped effect, measured against the 2026-08-22 file |
> |---|---|
> | **1. Terminal funds its own growth** (`terminal_roic`, `terminal_value`) | median `Req g` 1.6% → **16.4%**, median `Hurdle` −5.9pp → **+8.7pp**, 281 of 918 negative hurdles flipped positive. 642 rows turned out to have **no** perpetuity growth rate that reaches their price — they now print `>WACC` instead of a blank |
> | **2. `ROIC−WACC` added** | 2,383 rows (68%). 53% of them negative. A new `Burns capital` chip fires on 76 rows that used to read `Priced low` |
> | **3. `g Gap` deleted, one percentile for the band** | `Exit ×` and `ROIC−WACC` carry percentile heat; `Perp g`, `Req g`, `Hurdle` render against absolute thresholds |
> | **4. Exit multiple rolled the missing half-year** | `Exit ×` +4.2% at the median; 60 of 1,083 negative `Re-rate` rows flipped positive |
> | **Renames** | `Impl ×` → **`Exit ×`**, `Δ vs now` → **`Re-rate`**, `Impl g` → **`Perp g`** (so it cannot be confused with `Req g`, the seven-year rate) |
>
> Also fixed in passing: `credit_warn` no longer overwrites a more specific verdict;
> the `Hurdle` base rate is now quoted in revenue units (§4.7); two duplicate-column
> bugs (`beta5`/`beta1`) that had pandas warning on every run. Nightly round-trip
> assertion still passes at 3.97e-15 across 1,240 rows.
>
> **Not yet done:** §4.1 (CoD debt-base mismatch), §4.2/4.3 (Spread demotion),
> §4.4 (`Raised` dead code), §4.5 (SBC vintage), and §6.2–6.6.
>
> Everything below is the original audit, unedited, as the record of what was measured.


Written 2026-08-23 against the live `valuation.json` (3,509 US rows, built
2026-08-22 22:31 SGT), a fresh TradingView scanner pull (6,800 rows), the on-disk
`sec_frames_cache.json`, and 6 new SEC `frames` calls run today. Every number
below is measured on that data, not asserted. Nothing has been changed.

The question asked: **are the metrics accurate enough to read current market
expectations off the reverse DCF, and then run a forward DCF against them?**

---

## Verdict up front

**The architecture is right and the arithmetic is mostly right. One economic
assumption is wrong in a way that biases every implied number in the same
direction, and the band is carrying eight columns of what is really two
dimensions.**

1. **Sound and worth defending:** reverse-first design, one shared `_fade_path`
   for both directions with a nightly round-trip assertion, mid-year discounting
   of the terminal (I re-derived it — the `yrs − 0.5` exponent is correct, not a
   fudge), nulling rather than estimating negative-FCF rows, the denominator
   guards, and the measured rejection of variable horizons. That is a more
   disciplined valuation layer than most sell-side models.

2. **The one real economic error: the terminal assumes zero reinvestment.**
   Terminal free cash flow is set equal to NOPAT while the business grows at 4%
   forever — which is only true at infinite ROIC. At the tape's median ROIC of
   ~12% the terminal cash flow is overstated **50%**; at 8% ROIC, **100%**; at
   5% ROIC, **339%**. Every implied number is therefore flattering, and the bias
   scales with how capital-hungry the business is, so **the cheapest-looking
   names are disproportionately the ones that cannot convert growth into value.**
   Correcting it moves median implied perpetuity growth +1.8pp, median required
   growth +15.4pp, and flips 408 of 1,074 negative Hurdles positive. §2.1

3. **`g Gap` is not a column.** It is `Impl g − 4%`: max deviation 1.1e-16, and
   its within-sector percentile is **identical to `Impl g`'s on 100.0% of 1,640
   rows**. Two columns, one number, double weight in the heat map. §3

4. **The Implied band is 8 columns carrying ~2 dimensions.** PCA on the
   within-band ranks: PC1 = 76.9%, PC1+PC2 = 91.5%. `Req g` and `Hurdle` — added
   yesterday as the missing inversion — rank-correlate **+0.925 and +0.955** with
   `Impl g`. They are conceptually distinct and worth keeping *as a reading*,
   because they are in units a PM can argue with. They are not worth
   percentile-ranking, because doing so counts one factor three times. §3

5. **`FDep` is a cheapness column wearing a confidence label.** Spearman with FCF
   yield **+0.753**, with EV/EBITDA **−0.689** (the source comments record −0.33,
   which materially understates it). So gating the Implied band on FDep discards
   precisely the expensive names the band exists to judge, and the ⚠ fires on
   **69% of covered rows** — that is the default state, not a filter. §2.4

6. **Accuracy failures outside the DCF:** `CoD` divides interest on *all*
   indebtedness by *long-term debt only* (MSFT prints 7.73% against a real
   weighted-average coupon near 3%); `Spread` and `CoD New` are live on **2.3% of
   the tape** while the guide calls Spread "THE SIGNAL"; the credit verdict is 86%
   a mechanical decile and overwrites better verdicts; `Raised` has dead code that
   silently costs coverage. §4

7. **Only 469 of 3,509 rows (13%)** have both `Impl ×` and `Req g` present *and*
   unflagged. That is the real size of the tab's trustworthy universe, and it
   should be stated on the face.

---

## 1. What is correct — do not touch these

| | Why it holds up |
|---|---|
| **Reverse before forward** | A forward DCF across 3,509 names ranks the assumption generator. The file says so and acts on it. Correct. |
| **One `_fade_path`, called twice** | The forward and reverse runs cannot drift. The nightly round-trip assertion (feed `req_g0` back, must return EV within 0.5%) is real engineering discipline and I confirmed it converges. |
| **Mid-year terminal discounting at `yrs − 0.5`** | Re-derived from scratch: with mid-year flows the perpetuity value at time *N* is `CF/(w−g)·(1+w)^0.5`, so discounting `f(1+g)/(w−g)` at `(1+w)^(N−0.5)` is *exactly* right. The 5% "error against the benchmark" the comment cites was the benchmark being wrong, not this. (But see §2.3 — the same quantity is then mislabelled when it is turned into a multiple.) |
| **Symmetric margin fade toward NOPAT margin** | The right instinct: capex intensity should not be frozen forever, and under-investors should fade *down*. The execution is what §2.1 corrects, not the idea. |
| **Nulling negative-FCF rows** | 51% of the tape. Estimating them would be fabrication. |
| **`MIN_EBITDA_MARGIN`, `MAX_EBITDA_MULT`, `MIN_REV_FOR_SBC`** | Division-by-almost-nothing guards, each with a measured justification. |
| **Masking Financials / Real Estate** | Correct, and the decision to keep `Eq/Assets` unmasked for banks is a good one. |
| **`valuation_history.parquet`** | Running since 2026-08-22, 2 sessions on disk. The only path to ever validating any of this. |
| **The horizon decision** | Four options measured, the best-scoring one rejected because it only relabels assumption as forecast. That reasoning is right. |

---

## 2. The DCF and reverse DCF — conceptual soundness

### 2.1 THE ERROR: the terminal assumes growth is free

`_fade_path` fades the free-cash-flow margin toward `NOPAT / revenue`, and
`forward_ev` then capitalises that final flow as `f·(1+g_t)/(w − g_t)`. In plain
English: **from year 8 onward the company grows 4% a year forever and spends
nothing to do it.**

Sustainable growth is an identity: `g = reinvestment rate × ROIC`. Growing at 4%
with a 12% ROIC costs a third of NOPAT every year, forever. Terminal free cash
flow should be `NOPAT × (1 − g_t / ROIC)`, not `NOPAT`.

Measured on 1,260 rows with a usable ROIC and an implied multiple:

| ROIC bucket | n | median ROIC | terminal cash flow overstated by |
|---|---|---|---|
| < 6% | 173 | 5.2% | **+339%** |
| 6–10% | 387 | 8.0% | **+100%** |
| 10–15% | 333 | 12.1% | **+50%** |
| 15–25% | 253 | 18.4% | **+28%** |
| > 25% | 113 | 32.8% | **+14%** |

Because the terminal carries the majority of enterprise value on most rows, this
is not a rounding issue. Re-solving the live tape with a reinvestment-consistent
terminal (`ROIC` clipped to 2–60%, everything else identical):

```
implied perpetuity growth   median 4.67%  ->  6.63%     (+1.80pp median, +5.32pp at p90)
required starting growth    median 2.20%  -> 22.71%     (+15.40pp median, +67.9pp at p90)
"demanding" (g_gap > 0)     1,433 rows    ->  1,971     (538 newly demanding, 0 removed)
Hurdle sign                 408 of 1,074 negative rows turn POSITIVE
rank correlation, before vs after:  implied_g 0.904   req_g0 0.862
```

Three things follow:

- **The bias is one-directional.** Nothing gets more expensive. Every row on the
  tab currently reads less demanding than the price actually is.
- **It is not a constant, so it corrupts the ranking.** The haircut scales with
  `1/ROIC`, so low-return, capital-hungry businesses are flattered most. The rank
  correlation before/after is 0.86–0.90 — i.e. **10–14% of the ordering is this
  assumption**, and it moves systematically in favour of the worst businesses.
- **The model has no ROIC term at all**, which is why this could happen. Adding
  one fixes the terminal *and* unlocks the most valuable missing column (§5.1).

**Fix:** `f_terminal = f × (1 − g_t/ROIC)`, ROIC from invested capital already in
the frame (`NOPAT / (debt + equity)`), clipped, and null where ROIC ≤ g_t rather
than printing a negative terminal. ~10 lines inside `_fade_path`.

### 2.2 The inverse is well-conditioned in rank and badly conditioned in level

`Req g` and `Hurdle` are the columns the workflow leans on, so how much they can
be trusted matters more than for anything else here. Two separate tests:

**Level — fragile.** A +1pp move in WACC moves `Req g` by **+7.73pp** (90th
percentile 11.89pp) and `Hurdle` identically. Worked examples at +3pp of WACC:

| | WACC | Req g | at +3pp | Impl × | at +3pp | Impl g | at +3pp |
|---|---|---|---|---|---|---|---|
| NVDA | 15.8% | 71.8% | 86.0% | 28.2× | 33.9× | 12.7% | 16.2% |
| MSFT | 10.1% | 26.7% | 45.8% | 14.0× | 17.1× | 5.5% | 9.2% |
| META | 10.4% | 13.5% | 30.6% | 6.8× | 8.5× | 1.0% | 5.6% |
| KO | 6.1% | −11.3% | +20.5% | 19.2× | 23.6× | 2.1% | 5.8% |
| XOM | 6.2% | −22.3% | +6.3% | 6.3× | 7.9× | −1.1% | 3.2% |

A 5-year beta carries a standard error around 0.20, which is ~1pp of cost of
equity. **NVDA's "+1.1pp Hurdle" therefore sits inside a band of roughly ±8pp.**
Printing it to one decimal place is a precision claim the input cannot support.

**Rank — robust.** Perturbing every beta by N(0, 0.20) and re-solving:

| | rank corr | rows changing decile | top-decile survival |
|---|---|---|---|
| `Impl ×` | 0.998 | 14.6% | 94% |
| `FDep` | 1.000 | 4.3% | 98% |
| `Impl g` | 0.985 | 30.6% | 88% |
| `Hurdle` | 0.980 | 36.0% | 92% |
| `Req g` | 0.979 | 36.5% | 90% |

So: **use these to sort, not to quote.** The one thing that does not survive is
the *sign* of Hurdle — the headline read, "must it accelerate?" — which flips on
**5.2% of rows from beta noise alone**, before the §2.1 correction moves 38% of
the negative ones.

**Also note the two inversions run different models on fast growers.**
`FADE_CAP` clips the explicit path's growth at 25%, which binds on **18.9% of the
tape**; relaxing it to 50% moves `Impl ×` by **−34.5%** for those names. `Req g`
solves for growth and is unaffected. On NVDA-type rows the two columns are
answering questions about two different companies.

Minor but silent: **405 rows have no TTM revenue growth and are handed 5%**
(`.fillna(0.05)`). That is an invented input with no flag.

### 2.3 `Impl ×` is not quite the exit multiple it claims to be

`tv_req = (EV − pv)·(1+w)^(yrs−0.5)` is the *perpetuity-formula* terminal, which
under the mid-year convention equals `EV₇ / (1+w)^0.5`. The actual enterprise
value at year 7 is `(EV − pv)·(1+w)^7`. So the column labelled "the exit multiple
someone must pay in seven years", and compared directly against today's spot
EV/EBITDA, is **3–6% too low**:

```
median understatement 4.2%   (p10 3.1%, p90 5.7%)
median Impl x  10.73x -> 11.18x
median Delta vs now  -2.48x -> -2.03x ;  60 of 1,083 negative rows flip positive
```

It scales with WACC — 3.0% at low beta, 6.3% at high beta — so it is not a
harmless constant, it tilts the cross-section toward high-beta names looking
cheaper than they are. **The discounting is right; only the multiple is
mislabelled.** Fix is `implied_x = tv_req * (1+wacc)**0.5 / ebitda_n`, and
`implied_g` must keep using the unadjusted `tv_req` because its inversion is
already internally consistent.

### 2.4 `FDep` measures expensiveness, not confidence

| | Spearman | n |
|---|---|---|
| FDep vs FCF yield | **+0.753** | 1,639 |
| FDep vs EV/EBITDA | **−0.689** | 1,457 |
| FDep vs FCF conversion | +0.149 | 1,362 |

`FDep = PV(explicit)/EV`, and for a fixed horizon and discount rate that is just
the cash-flow yield times an annuity factor. It is a re-scaled FCF yield.

Consequences, all measurable:

- The ⚠ fires on **1,125 of 1,641 covered rows (69%)**. A flag at 69% is not a
  filter.
- The tab's stated reading order is "check FDep before believing block 1" — which
  means the confidence gate systematically rejects the expensive names, i.e. the
  ones where knowing what the price demands matters most. It is circular.
- The source comment defends the metric by noting low-FDep names trade at 15.6×
  vs 10.0×. That is the correlation, offered as a defence of the correlation.

FDep is still worth showing as a *decomposition* ("9% of META's value is in the
next seven years") — that is a genuinely useful fact. It is not a confidence
statistic. The thing that actually makes a terminal fragile is the **`WACC − g_t`
spread**, and that is already computed (`g0_thin`) but only attached to `Req g`.

### 2.5 The trap that remains, correctly identified but unresolved

Any reverse DCF solves one equation in two unknowns; "the price requires 26.5%"
always means "…assuming the market discounts at my 10.1%". `Impl g` moves roughly
**1pp for every 1pp of WACC** and its Spearman with WACC is +0.456; `Req g`'s is
+0.573. A meaningful part of what the tab reads as a *growth* disagreement is a
*risk* disagreement. The prior assessment proposed break-even WACC as the pair —
that recommendation stands and is one more bisection on machinery that already
exists.

---

## 3. Redundancy — eight columns, two dimensions

Spearman on the live tape, |ρ| ≥ 0.70, Implied + Confidence bands:

```
implied_g  g_gap          +1.000   <- EXACT. identical percentiles on 100.0% of rows
implied_g  hurdle         +0.955
implied_g  req_g0         +0.925
req_g0     hurdle         +0.905
implied_x  implied_g      +0.896
implied_x  ev_ebitda_now  +0.894   <- Impl x is mostly today's multiple
fdep       implied_x      -0.860
implied_x  hurdle         +0.849
fdep       req_g0         -0.760
fdep       fcf_sbc_yield  +0.756
```

PCA on the within-band ranks (n = 1,423, 8 columns): **PC1 76.9%, PC1+PC2 91.5%,
PC1–PC3 96.1%.**

How much genuinely new ordering does `Impl ×` add over plain EV/EBITDA? Take the
rank residual after projecting out EV/EBITDA: it correlates −0.29 with ROIC,
−0.17 with FCF yield, −0.17 with gross margin. So the residual is small and is
mostly a quality tilt — which is what the reverse DCF *should* add, but it is a
thin layer on top of a multiple.

The one column that is genuinely orthogonal is **`Δ vs now`**: +0.280 with
`Impl ×`, **−0.104 with EV/EBITDA**. It is the real residual and the most
underweighted column on the face.

**By contrast the Quality / Working-Cap / Intensity bands are clean** — the
highest |ρ| among `accruals, ocf_ebitda, sbc_rev, fcf_sbc_yield, goodwill_pct,
dso, dio, capex_int, roa, asset_turn, equity_assets, cod_eff` is **0.514**
(capex intensity vs asset turnover, which is the point of showing both). That
half of the tab is well designed and the SBC/OCF cull on 2026-08-23 was correct.

---

## 4. Accuracy of the non-DCF metrics

### 4.1 `CoD` — numerator and denominator are different debt
> **STATUS 2026-09-03 (model-hub review, T-002 condition C1):** SHIPPED — `cost_of_debt_q` now scales the interest numerator to the same debt base (`debt_scale`); the finding below is the historical record. The "Not yet done" note at the top of this file predates the fix.

The numerator is SEC interest expense (`InterestExpense` /
`InterestExpenseNonoperating` / `InterestExpenseDebt`), which accrues on *all*
indebtedness including finance leases. The denominator is the SEC `LongTermDebt`
family only. TradingView's `total_debt` against that same base:

```
median 1.13x   p75 1.40x   p90 2.35x
>1.5x on 393 of 1,785 rows (22%)   >2x on 234 (13%)
median displayed CoD 5.85%  ->  4.76% on a consistent base
median absolute change 0.68pp, p90 4.13pp
```

| | TV total debt | SEC base | ratio | CoD shown | on full base |
|---|---|---|---|---|---|
| MSFT | $128.8bn | $40.3bn | 3.20× | **7.73%** | 2.42% |
| NVDA | $12.8bn | $8.5bn | 1.51× | 4.82% | 3.18% |
| VZ | $188.5bn | $143.4bn | 1.31× | 5.52% | 4.20% |
| JNJ | $49.0bn | $37.3bn | 1.31× | 3.00% | 2.29% |
| META | $112.3bn | $83.7bn | 1.34× | 3.22% | 2.40% |

Microsoft's real weighted-average coupon is near 3%. The tab says 7.73% and ranks
it in the expensive quintile of its sector.

**Good news: the DCF is largely insulated.** Re-running WACC on the corrected
rate moves the median row by **0.00pp** and only **3% of rows by more than
0.5pp** — cost of debt is after-tax and weight-damped. So this is a *display and
verdict* problem, not a valuation problem.

Second issue, unflagged: META's effective rate is read off CY2025Q2, before its
debt went $28.8bn → $83.7bn. `cod_pending` flags the *marginal* rate as
unmeasurable but nothing says the *effective* rate predates a tripling of the
book.

### 4.2 `CoD New` and `Spread` — 2.3% coverage

`cod_marg` = 82 rows. `cod_spread` = 81 rows. Out of 3,509. The tab guide calls
Spread "**THE SIGNAL on this row**" and the priority note ranks it second of
three. It is right that credit is the only genuinely independent opinion on the
dashboard — but two columns that are blank 97.7% of the time should be a badge on
the ~80 rows that have them, not two columns of width on 3,428 empty cells.

### 4.3 The `credit_warn` verdict is a decile in disguise

```
credit_warn fires on 125 rows
  108 of them on  cod_eff_p < 10  alone  (a within-sector decile: it fires on
                                          9.0% of covered rows BY CONSTRUCTION)
    6 of them on  cod_spread > 1.5
and it OVERWRITES a more specific verdict on 68 of 125 rows:
  35 priced_low, 30 terminal_bet, 3 demanding
```

So the least informative verdict, computed off the metric §4.1 shows is
definitionally wrong on 22% of rows, is clobbering the informative ones. Credit
should be a separate badge, not a verdict that wins precedence.

### 4.4 `Raised` — dead code costing coverage

```python
dnew, dold = None, None
for q in reversed(Q_INST):
    ...
    else: dold = col.where(dold.isna(), dold) if dold is not None else col   # built
dold = pd.Series([... Q_INST[max(0, len(Q_INST) - 5)] ...])                  # overwritten
```

The loop's backward-coalescing `dold` is discarded by the very next line, and
`dnew` is pinned to `CY2026Q2I` with **no fallback at all** — a filer that has
not yet filed that instant gets nothing even though `CY2026Q1I` is on disk
(`qdebt_CY2026Q2I` covers 2,369 filers vs 2,572 for Q1I). Coverage is 581 rows.
Also `debt_raised_pct <= 0` is nulled, so deleveraging — informative, and the
other half of the credit story — is invisible.

### 4.5 `SBC/Rev` — mixed vintage and mixed source

Numerator is SEC FY2025 share-based compensation; denominator is TradingView TTM
revenue as of Aug-2026.

```
median error -4.4%   p10 -19.4%   p90 +1.6%
482 rows (24.9%) understated by more than 10%
136 rows  (7.0%) understated by more than 25%
```

Separately, the column is **not masked for Financials**, where the SEC `Revenues`
tag is a different concept from TV's revenue entirely — AX, COLB, GBCI, WTFCN,
EXR and CCI all disagree by ~95%. Either mask it with the rest or take both sides
from one source.

For scale: SEC FY2025 OCF and TV TTM OCF disagree by **more than 25% on 13.7% of
rows**. Any ratio that crosses the two sources inherits that.

### 4.6 Correct but worth a tooltip line

| Metric | Status |
|---|---|
| `Accruals` | Sloan, correct sign convention, period-end assets rather than average — documented. Best-evidenced column on the face. Keep as-is. |
| `ROA`, `Asset T` | Deliberately recomputed rather than taken from the vendor, with the SanDisk discrepancy documented. Right call. |
| `DSO`, `DIO` | Internally consistent (CY2025Q4 balance ÷ CY2025 flow) — the only issue is that they are ~8 months stale sitting beside fresh TV columns, while TTM revenue is a median +4.8% (p90 +22.6%) above the FY2025 base used here. |
| `OCF/EBITDA` | Both from TV TTM. Clean. |
| `Eq/Assets` | Clean, and correctly left unmasked for banks. |
| `EV/EBITDA` | The yardstick, not scored. Correct. |
| duplicated block | The `thin` / `cod_spread` cleaning block in `derive()` is written twice, identically. The second run is a no-op — harmless now, a trap on the next edit. |
| doc drift | `CAPITAL_TAB_GUIDE.md` says g Gap is "Impl g minus **3%**". The code and the app tooltip say **4%**. |

### 4.7 The Hurdle base rate is quoted in the wrong units

The `Hurdle` tooltip prices a positive reading with the FCF-growth persistence
study: "13.4% sustained 25% FCF growth for seven years… of 25–50% growers 9.3%
stayed above 25% and 53.3% went backwards."

But `req_g0` is a **revenue** growth rate — `implied_g0`'s own docstring says so
explicitly: *"the solved rate is a required REVENUE growth rate… It is not an FCF
growth rate."* I measured the revenue equivalent today (SEC `Revenues` +
`RevenueFromContractWithCustomerExcludingAssessedTax`, CY2018 / CY2021 / CY2025,
2,607 filers positive in all three years, 48% attrition so these are **upper
bounds**):

| 2018→21 CAGR | n | median 21→25 | still >25% | still >15% | **decelerated** |
|---|---|---|---|---|---|
| < 0% | 679 | 5.7% | 14.4% | 24.6% | 15.0% |
| 0–10% | 845 | 4.3% | 2.6% | 9.8% | 50.2% |
| 10–25% | 588 | 5.3% | 5.3% | 18.7% | 83.7% |
| 25–50% | 240 | 9.3% | **12.1%** | 33.3% | **93.8%** |
| > 50% | 255 | 7.4% | **27.1%** | 36.9% | **98.0%** |

Unconditionally, 9.6% of filers sustained >25% revenue growth over four years,
20.5% >15%. Over the full seven years: 11.7% of survivors above 25%, 21.5% above
15% — **6.1% and 11.2% of the CY2018 filer base once attrition counts as
failure.**

Two readings change. Sustaining fast growth is *slightly* more common in revenue
than in FCF (12.1% vs 9.3%), but **deceleration is near-universal — 93.8% for the
25–50% bucket against the 53.3% currently quoted.** The median company lands at
~5% no matter what it did before. That is much stronger support for the model's
fade convention than the tab currently claims, and a much harsher prior on any
positive Hurdle.

---

## 5. Column-by-column verdict

Coverage is out of 3,509 rows.

### KEEP AS IS
| Column | Cov. | Why |
|---|---|---|
| `Δ vs now` | 41.5% | The only genuinely orthogonal column in the band (−0.104 vs EV/EBITDA). Under-promoted. |
| `EV/EBITDA` | 51.3% | The yardstick. |
| `Accruals` | 71.0% | Best out-of-sample evidence on the whole dashboard. |
| `OCF/EBITDA` | 55.7% | Clean, orthogonal. |
| `FCF−SBC Yld` | 65.5% | Right idea, bounded, the number dilution actually costs. |
| `Goodwill` | 97.2% | Clean. |
| `Eq/Assets` | 99.7% | Clean; the bank-inclusion call is right. |
| `DSO` / `DIO` | 39.1% / 28.3% | Correct; label the vintage. |
| `Capex %` | 66.4% | Clean and explains FDep. |
| `ROA` / `Asset T` | 96.1% | Correctly recomputed. |
| `WACC` | 97.6% | The assumption, correctly surfaced with the β-disagreement flag. |

### FIX
| Column | Fix | Cost |
|---|---|---|
| `Impl g` | Reinvestment-consistent terminal (§2.1). Currently understated ~1.8pp at the median. | ~10 lines |
| `Req g` / `Hurdle` | Same fix; then stop printing to 0.1pp — show a band or buckets (§2.2). Re-price the Hurdle tooltip with the **revenue** base rate (§4.7). | ~10 lines + copy |
| `Impl ×` | Multiply by `(1+wacc)^0.5` so it is the year-7 EV/EBITDA it claims to be (§2.3). Leave the discounting alone. | 1 line |
| `FDep` | Keep as a decomposition, drop the ⚠ gate (fires on 69%), relabel — it is not a confidence statistic (§2.4). | copy + threshold |
| `CoD` | Consistent debt base for numerator and denominator; flag rows whose effective rate predates a material raise (§4.1). | ~15 lines |
| `SBC/Rev` | One source for both sides, or mask for Financials (§4.5). | 2 lines |
| `Raised` | Remove the dead `dold` loop, add a backward fallback for `dnew`, stop nulling deleveraging (§4.4). | ~8 lines |
| `Read` chip | Credit becomes a separate badge instead of overwriting 68 of 125 better verdicts (§4.3). | ~5 lines |

### DROP
| Column | Cov. | Why |
|---|---|---|
| **`g Gap`** | 46.7% | `Impl g − 0.04`. ρ = 1.000, percentiles identical on 100.0% of rows. Keep the 4% line as a colour threshold on `Impl g`; delete the column and `g_gap_p`. |
| **`Impl g` percentile** (not the column) | — | +0.925/+0.955 with `Req g`/`Hurdle`. Rank on one of them, show the others as read-outs. Three percentile scales on one factor triple-weights it in the heat map. |
| **`Basis`** | 45.5% | Housekeeping in a scarce column slot. Fold into the `CoD` tooltip. |

### DEMOTE TO A BADGE
| Column | Cov. | Why |
|---|---|---|
| `CoD New` | **2.3%** (82 rows) | Genuinely informative where it exists; 97.7% blank. |
| `Spread` | **2.3%** (81 rows) | Same. It may well be the best signal here — it just is not a column. |

---

## 6. What to add, ranked by value per unit of cost

### 6.1 `ROIC − WACC` — the value-creation spread *(highest value, near-zero cost)*

Both halves already exist: `roic` on the ▦ Fundamentals face (TradingView
`return_on_invested_capital`), `wacc` on ◆ Capital. Nobody has ever subtracted
them. Measured today:

```
coverage 2,505 rows (71%)      median spread  -3.3pp
share of the tape destroying value (ROIC < WACC):        65%
Spearman with implied_x  -0.053     <- essentially orthogonal to the whole band
Spearman with hurdle     -0.256
```

And the punchline:

> **49% of the rows the tab labels "Priced low" have a ROIC below their own
> WACC** — businesses where growth destroys value, being flagged as attractive
> because their price does not demand much growth. Conversely 39% of
> "Demanding" / "Terminal" rows earn above their cost of capital.

This is the single most valuable addition on the list. It is a subtraction of two
existing fields, it is nearly uncorrelated with everything else on the face, and
it repairs a real failure mode in the Read chip. It is also *required* by the
§2.1 terminal fix, so the two land together.

### 6.2 Implied reinvestment rate — turns `Req g` into a checkable claim

`reinvestment = Req g ÷ ROIC`, shown as a share of NOPAT, red above 100%.

Same 25% required growth means three different theses:

| If ROIC is… | 25% growth requires reinvesting | Verdict |
|---|---|---|
| 40% | 62% of NOPAT | plausible — check capex guidance |
| 20% | **125% of NOPAT** | needs external capital; the model must show the dilution |
| 12% | **208% of NOPAT** | not a growth claim, a financing claim |

Free once ROIC is in the frame, and it is the guard that stops a forward DCF from
becoming astrology.

### 6.3 Terminal spread `WACC − g_t` (or the multiple `1/(WACC − g_t)`)

This is the real fragility statistic that `FDep` was standing in for. **30% of
rows have WACC below 7%**, i.e. a perpetuity multiple above 33×. Already computed
as `g0_thin` but attached only to `Req g` — promote it to the Confidence band for
the whole implied block.

### 6.4 Interest coverage — `EBIT ÷ interest expense`

The Credit band prices debt but never asks whether it can be serviced. Both
inputs are already pulled (`ebit_ttm` from TV, interest from the SEC ladder), and
coverage would land near `cod_eff`'s 35% rather than Spread's 2.3% — a
better-covered credit column to lead the band with while Spread becomes a badge.

### 6.5 Net dilution — change in shares outstanding, y/y

`SBC/Rev` measures the grant expense. What an owner actually loses is the *net*
share count change after buybacks, which can be negative. TradingView carries
`total_shares_outstanding` history. Orthogonal to both existing SBC columns.

### 6.6 Growth-percentile for `Req g`

Given the §4.7 distribution, show where each row's required growth sits in the
realised 7-year revenue-CAGR distribution: "this price requires the 94th
percentile outcome." That converts a number nobody has intuition for into a
probability, and it is a lookup against a table computed today.

**Deliberately not recommended:** a forward-DCF column (still ranks the
assumption generator), variable horizons (already tested and correctly rejected),
and RPO/customer-concentration columns (probed in the prior assessment at 602 and
25 filers — per-name checks at best).

---

## 7. On the workflow: reverse DCF, then forward DCF

The two runs share one code path and one set of assumptions. Feeding your growth
number into the forward model does not corroborate the reverse solve; it converts
growth points into dollars. That was established in the prior assessment and
nothing here changes it.

What this audit does change is the **presentation of the answer**. Given that a
1pp WACC error moves required growth 7.7pp (§2.2) and the terminal assumption
moves it 15.4pp at the median (§2.1), a single number like "the market requires
10.35%" is false precision. The defensible output is a **range**: solve `req_g0`
across a WACC grid of ±1.5pp and both terminal conventions, and report the box.
On most names that box will be wide enough to change the conclusion — which is
the honest finding, not a failure.

And the ordering should be: **ROIC − WACC first** (does growth create value at
all?), *then* the implied expectation (how much growth is priced?), *then* your
own forecast. Running steps two and three on a business that earns below its cost
of capital is arithmetic in service of a question that was already answered.

---

## 8. Suggested build order

| # | Item | Effort | Unlocks |
|---|---|---|---|
| 1 | ROIC into the frame; reinvestment-consistent terminal | ~20 lines | Fixes §2.1 across `Impl g`, `Req g`, `Hurdle`, `FDep` |
| 2 | `ROIC − WACC` column | ~5 lines | §6.1 — the largest single gain on the face |
| 3 | Drop `g Gap` + its percentile; single percentile for the band | ~10 lines | §3 — removes the double-count |
| 4 | `(1+wacc)^0.5` on `Impl ×` | 1 line | §2.3 |
| 5 | `CoD` consistent debt base; credit becomes a badge; `Raised` dead code | ~30 lines | §4.1, §4.3, §4.4 |
| 6 | Re-price the `Hurdle` tooltip with the revenue base rate | copy | §4.7 |
| 7 | Implied reinvestment rate; terminal spread promoted; interest coverage | ~40 lines | §6.2–6.4 |
| 8 | Net dilution; growth percentile | ~30 lines | §6.5–6.6 |

Items 1–4 are the ones I would do regardless — they are corrections, not features,
and the tab is currently publishing a one-directional optimistic bias to
markets.digantdc.com. Nothing here needs a new data source or a single extra
nightly HTTP call.

---

# Sector aggregates rebuilt as one company (2026-08-31)

## What was asked, and what was actually wrong

Asked: make Req g a cap-weighted average instead of a median, because 34.8% on
India Industrials looked too high.

**It was already cap-weighted.** The median was 31.3%; weighting *raised* it to
34.8%, because the sector's big names (HAL 9.1% of cap at 42.4%, ABB, BHEL,
POWERINDIA) are the demanding ones. Re-running the whole thing as a proper
one-company solve lands at 38.4%. **The estimator was never what made Req g
large.** India Industrials trades at 25.8× EV/EBITDA — 44.9× free cash flow —
against a 14.8% cap-weighted WACC and a 6.2% terminal bar. A no-growth business
at that discount rate is worth ~11.6× FCF, so the price does require roughly
that much growth. The number is the market, not the maths.

Four things *were* wrong, all found on the way.

## 1. Mean of ratios where Sum/Sum was available

`EV/EBITDA`, `Exit ×` and `Re-rate` were cap-weighted MEANS of per-company
values. The code's own comment claimed no aggregate form existed — it did: the
pipeline already ships revenue, FCF, EBIT, EBITDA and EV per row so the
Expectations panel can re-run the model, and those five sum.

| India Industrials | before | after |
|---|---|---|
| EV/EBITDA | 35.0× | **25.8×** |
| Exit × | 41.8× | **32.9×** |
| Re-rate | +7.3× | **+7.2×** |
| Perp g | 12.53% | **>WACC** |

35.0× came from a distribution running 5.4× to 98.1× — a mean of ratios has no
upper bound. Same defect the country board's P/E had, fixed the same way.

## 2. The three multiple columns failed their own identity

`Re-rate` is defined as `Exit × − EV/EBITDA`. Each was averaged over a different
population, so they did not subtract: 41.8 − 25.0 = 16.8, printed as 7.3.
**0 of 217 sector rows violate the identity now** (previously essentially all).

## 3. Filtered and Full tape disagreed by 40% on the same cell

Same 91 names, same nominal formula, two implementations: the engine's Sum/Sum
(25.0×) and the browser's cap-weighted mean (35.0×), and the chip you pressed
decided which you saw. Both sides now run the same solve with the same
per-market constants. Worst residual gap across every India sector: **1.3pp**,
on ROIC−WACC, from a small ROIC-coverage difference.

## 4. Coverage was invisible, and much worse than it needed to be

A per-company reverse DCF needs positive free cash flow, so it silently dropped
names — 44 of India's 91 Industrials, **including the sector's largest**
(ADANIENT, $44.9B). The column was a 62%-of-cap figure presenting itself as the
sector, with nothing on the row saying so.

Root cause: `dcf_*` inputs were nulled wherever the *panel* could not run. But a
negative cash flow is a perfectly good addend in a sum. The levels now ship
wherever they exist and the panel is gated on a separate `dcf_ok` flag.
**Median sector coverage across the whole tape is now 100%; one row of 160 sits
under 60%** (Netherlands Consumer Discretionary, 3 of 4 names). Every solved
cell carries its coverage in the hover and fades below 60%.

## Also fixed

- **ROIC units in the aggregate.** `d["roic"]` is a percent by the time
  `sector_rows` runs; feeding 19.1 to `terminal_roic` instead of 0.191 killed the
  reinvestment haircut and understated required growth by several points.
- **Structural mask restored.** The first cut of the aggregate printed
  EV-multiples and Req g for Financials and Real Estate. Masked again, on both
  the engine and the client path.
- **DSO, Capex %, Accruals → Sum/Sum.** India Industrials capex intensity read
  **11.4% as a mean against 8.2%**; Utilities read **71.0% against 32.2%**. DSO
  moved 120.6 → 125.7 (the mean was the flattering one there).
- **Per-market constants in the browser DCF.** Tax and terminal bar were
  hardcoded at the US 21% / 4% and applied to twenty markets. An Indian name
  re-solved in the panel came back 1–4pp off the row above it (BEL 92.9% against
  a shipped 89.2%). The pipeline always used the right pair; only the browser
  copy did not — which is exactly the drift the panel's round-trip check exists
  to catch.
- **`>WACC` instead of a blank.** An unbounded perpetuity solve is the model's
  most demanding reading, not a missing input. India Industrials, Health Care,
  Consumer Discretionary and Utilities all read `>WACC` — with FDep at 7.9%,
  92% of that sector's value is a terminal assumption.
- **`fmtMoney` gained a trillion tier** (NVDA `$5,243.0B` → `$5.24T`).

## What did NOT change, deliberately

Sector aggregate ratios for P/E, growth and margins stay full-cap Sum/Sum;
cap-weighted RETURNS keep begin-of-window weights; WACC, CoD and the hurdle base
stay cap-weighted means, because a rate genuinely is the rate of the weighted
portfolio. Only things the model *solves* were changed, because a solve selects
its own population and an average of solves hides that.
