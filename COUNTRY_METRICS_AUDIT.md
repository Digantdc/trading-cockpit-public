# Country board — estimator audit
**2026-09-02 · Countries tab (🌐) + Market × sector grid · localhost, nothing deployed**

---

## Verdict in one paragraph

The board is **not** showing medians, despite what its own legend says. On the ⚖ Weighted
family — the default, and the one your screenshot is on — every cell is a **cap-weighted
ratio of sums**. For the four price multiples that is exactly right and I verified it to the
decimal. For **operating margin, return on capital, revenue growth and EPS growth it is
wrong**: those are recombined across sectors on *market-cap* weights when the arithmetic
requires *revenue*, *invested capital* and *prior-period* weights. The error is large
(US operating margin reads 20.2% against a true 17.0%; world return on capital reads 13.9%
against a true 10.2%), it is **upward-biased in 19 of 20 markets**, and it reorders the
leaderboard — 19% of all market pairs flip on Op Margin, 16% on Return.

And the headline question: **India is not expensive on the basis you are reading.** India's
weighted P/E is 22.2× against the US at 21.4×. It is the *median Indian company* that is
expensive — 33.4× against the US median of 22.9×. Those are two different facts and the
board is currently answering the first one.

---

## 1. What the numbers actually are

There are two families, chosen by the ⚖ / ≈ chip:

| Chip | What each market × sector cell is | How cells recombine into a country row |
|---|---|---|
| **⚖ Weighted** (default) | the sector solved as **one company**: Σ market cap ÷ Σ earnings | cap-weighted **harmonic** mean for the 4 price multiples; cap-weighted **arithmetic** mean for everything else |
| **≈ Typical** | the **median company** in that sector | count-weighted arithmetic mean of those medians |

So on ⚖ the word "median" never applies. `applyAgg()` (`web/app.js:5522`) literally overwrites
every `med_*` key with the `wt_*` aggregate before anything downstream sees it — the key names
survive, the medians do not.

**Replication check.** I rebuilt the whole chain independently in Python from
`rotation.json` + `fundamentals.json` (10,593 merged rows, 217 market × sector cells) and
reproduced your screenshot exactly:

```
board  →  US 21.4   India 22.2   Korea 10.5   Taiwan 20.1   Japan 15.7   HK 12.2
mine   →  US 21.4   India 22.2   Korea 10.5   Taiwan 20.1   Japan 15.7   HK 12.2
All-markets row: board 19.0×   mine 19.04×
```

Every one of the 20 markets matched. So what follows is not a guess about what the code
*might* do — it is what it *does*.

---

## 2. "Each country's sector medians recombined at the GLOBAL sector weights"

Ignore the word *medians* (see §4). The sentence describes **direct standardization** — the
same estimator epidemiologists use for age-adjusted death rates. In plain English:

> *Take each country's eleven sector numbers, but pretend every country has the same
> industry mix as the world. Whatever is left of the difference is about the companies,
> not about which industries the country happens to have listed.*

**Worked example — India.** India's actual listed market is nothing like the world's:

| Sector | India weight | World weight |
|---|---|---|
| Information Technology | 7.4% | **26.9%** |
| Financials | **24.7%** | 17.4% |
| Materials | **10.7%** | 4.5% |
| Communication Services | 3.6% | **10.6%** |

*Own mix* multiplies India's sector P/Es by the left column → **21.9×**. That is the real,
tradeable number: what you pay for the Indian market as it exists.

*World mix* multiplies the **same** India sector P/Es by the right column → **22.2×**. That is
India priced as if it were as tech-heavy and as bank-light as the world.

The gap between them (+0.3 turns) **is** the composition effect. It is small, and it points
the *opposite* way to the usual story: India's bank-and-materials-heavy mix makes it look
slightly *cheaper* than its companies actually are. Strip the mix out and India gets more
expensive, not less. So India's rating is a fact about Indian companies, not about the
composition of the Indian tape.

---

## 3. So is India expensive?

Depends entirely on which question you are asking, and the board is currently answering only one.

| | India | US | Read |
|---|---|---|---|
| **⚖ Weighted, world mix** (screenshot) | **22.2×** | 21.4× | India ≈ the US. Not expensive. |
| **⚖ Weighted, own mix** | 21.9× | 21.8× | Dead level with the US. |
| **≈ Typical** (median company) | **33.4×** | 22.9× | India is **10 turns** more expensive. |

The weighted number is dominated by Reliance, HDFC, TCS, Infosys and the other index heavies,
which are rated roughly like US megacaps. The median number is where India's real premium
lives: the mid-cap tail trades at 33× while the US mid-cap tail trades at 23×.

**Neither is "the" answer.** If you are sizing an index ETF, 22× is the number. If you are
stock-picking in India — which is what you actually do — **33× is the number that matters to
you**, and the board's default hides it. That is a UX finding, not a maths one, and it is the
single most consequential thing in this document for how you use the tab.

---

## 4. Data-inconsistency findings, ranked by what they cost you

### 🔴 Tier 1 — wrong numbers that reorder the board

`countryAgg()` recombines sector cells across sectors with a **cap-weighted arithmetic mean**
for everything that is not a price multiple. That is only valid when the metric's denominator
*is* market cap. For four metrics it is not, and the recombination breaks.

| Metric | Correct weight | Board (world mix) vs truth | Rank damage |
|---|---|---|---|
| **Op Margin** | revenue | US 20.2 vs **17.0** · Korea 17.7 vs **12.1** · Singapore 16.4 vs **11.7** | 19% of pairs flip. Korea #5→#15, Singapore #9→#17 |
| **Return (ROIC)** | invested capital | US 15.9 vs **12.2** · Korea 12.6 vs **6.8** · Germany 8.9 vs **6.2** | 16% flip. Korea #6→#15, Spain #5→#13 |
| **Rev G** | prior-period revenue | Korea 21.0 vs **10.9** · Germany **+2.2 vs −0.7** (sign flips) · US 12.6 vs **9.6** | 10% flip. India #4→**#1** |
| **EPS G** | prior-period net income | Korea 149.4 vs **64.2** · Netherlands 36.3 vs **10.8** · Italy 49.5 vs **32.5** | 13% flip |

**Why it always biases upward:** market cap ÷ revenue is highest exactly in the high-margin,
high-growth sectors. Cap-weighting therefore hands those sectors several times their true
share of the revenue (or earnings, or capital) base. Technology carries 26.9% of world cap but
nothing like 26.9% of world revenue — and it is the highest-margin sector on the board.

The bottom "All markets" row inherits all of it: it prints **Op Mgn 18.35%** where the pooled
truth is **15.48%**, and **Return 13.91%** where the truth is **10.19%**.

### 🟠 Tier 2 — wrong, smaller, but it leaks into the DCF

5. **EV/S** recombines on cap when the correct weight is **revenue**. Errors up to +22%
   (Korea 2.2× vs 1.8×; Netherlands 3.3× vs 2.8×; Germany 1.6× vs 1.4×). Only 4% of pairs
   flip, so it is cosmetic on the ranking but wrong on the level.
6. **`wt_roic_cap` is a cap-weighted mean of per-company ROIC** (`app.js:5361`) and
   `app.js:5404` deliberately *prefers* it over the Sum/Sum form sitting two lines above.
   This is the ROIC that feeds `aggDcf`'s terminal reinvestment haircut, so the upward bias
   propagates into **Exit ×, Req g, Hurdle, FDep and the Burns verdict** on the Capital face.
   Worst single finding on that face.
7. **`cod_eff`, `dso`, `capex_int`, `accruals`** all take cap-weighted means of ratios whose
   denominators are debt, revenue, revenue and total assets. `cod_eff` is the worst — cap and
   debt are near-uncorrelated, so a low-cap high-debt utility barely enters "the market's cost
   of debt".
8. **`med_roic` and `med_roic_cap` sit on the same board** computed by two different
   estimators, both labelled a return on capital. They will disagree and no tooltip says why.

### 🟡 Tier 3 — structural, cheap to fix

9. **`cov_pb` does not exist.** The other three price multiples are weighted by the cap that
   actually carries a positive denominator; P/B is weighted by *full* sector cap. Sectors with
   negative or missing book value (biotech, buyback-negative-equity staples) get 100% weight
   from a minority of names. Measured bias is small — India +1.5%, HK +0.9%, US +0.5% — but
   it is free to fix and P/B also never shows the <60%-coverage fade the others do.
10. **The ≈ Typical family loses the harmonic rule entirely.** With `secAgg === 'med'`, the
    four price multiples become a *count-weighted arithmetic mean of sector medians*. An
    arithmetic mean of multiples is upward-biased against any pooled median, so the ≈ column
    overstates. Same for the return columns, which ignore begin-of-window weights and become
    a mean of sector median returns — not a portfolio return anyone earned.
11. **1–2 name sectors** return no value (`_lsMed` needs 3) but still add to the row's
    displayed company count.
12. **P/E coverage is unlabelled at country level.** Loss-makers are excluded from both
    numerator and denominator, so the P/E is computed on 84–98% of each market's cap —
    Italy 83.7%, HK 89.5%, Korea 91.8%, US 93.0%, India 96.2%. This is a defensible choice
    but it means the board's P/E is systematically *below* an index P/E that nets losses,
    and the country row never says so.

### ⚪ Tier 4 — the labels are simply false

13. The legend you quoted, `app.js:7589`, says **"each country's sector medians recombined at
    the GLOBAL sector weights"** — and five clauses earlier the *same sentence* says
    "the sector weights are market cap". It contradicts itself. Same defect in the Own mix
    tooltip (7515), the World mix tooltip (7517), the Market column header tip (7381) and the
    Full tape chip (7524).
14. `app.js:6531` — the 1-month return tooltip says **"equal-weight — a few megacaps cannot
    drag it"** while `basisTips` prepends "⚖ WEIGHTED — … not a median" directly in front of
    it. Under ⚖ megacaps drag it a great deal.
15. Seven Capital-face tooltips open with the word "Median" unconditionally while displaying a
    cap-weighted mean or a DCF solve.

---

## 5. Which estimator is actually right?

Your instinct — "probably weighted average is better" — is right for the *market* question and
wrong as a blanket rule. Three distinct estimators, three distinct jobs:

| Estimator | Answers | Use it for |
|---|---|---|
| **Weighted (ratio of sums)** | *"What does this market cost as a portfolio?"* | Every valuation multiple, every margin, every growth rate, every return on capital — **provided the weight is the metric's own denominator**, not cap by default |
| **Median** | *"What does a typical company here look like?"* | The stock-picker's read. India 33× vs US 23× is invisible on the weighted family |
| **Plain arithmetic mean** | nothing | **Never.** It has no financial interpretation, it is outlier-dominated, and for ratios it is provably biased upward |

**The one rule that fixes Tier 1:** a metric is a fraction; aggregate it by summing the
numerator and summing the denominator. Never average the fraction.

- P/E → Σcap ÷ Σearnings ✅ *(already correct — this is why P/E replicated exactly)*
- Op margin → ΣEBIT ÷ Σrevenue ❌ *(currently a cap-weighted mean of margins)*
- ROIC → ΣNOPAT ÷ Σinvested capital ❌
- Rev growth → Σrevenue ÷ Σprior revenue − 1 ❌
- EPS growth → Σnet income ÷ Σprior net income − 1 ❌

Note that the *sector* cells already do this correctly. The bug is purely in the second stage
— recombining sectors into a country — where one cap-weighted rule was applied to everything.

**And keep both families.** The weighted/median gap is not noise, it is the single most
informative number on the tab: India 22× weighted vs 33× median is the whole story of that
market in two numbers. Suppressing either one loses it.

---

## 6. Proposed fix (nothing applied — awaiting approval)

**A. Carry the right denominators out of `_wtAgg`.** It already computes `rev`; add
`rev_prev`, `ni`, `ni_prev`, `ic`, `ebit` as sector totals. Roughly 6 lines.

**B. Give `countryAgg` / `ctryCombine` a weight-basis map** instead of defaulting everything
to cap:

```
med_op_margin → rev      med_roic   → ic        med_ev_s → rev
med_rev_g     → rev_prev med_eps_g  → ni_prev   med_fcf_yield → cap (already right)
```

Growth recombines on `(1+g)` then converts back, so a −100% sector cannot poison the sum.
This makes the country row *identical* to pooling every company in the market — which is the
correctness test, and the one P/E already passes.

**C. Add `cov_pb`**, route it through `CTRY_RATIO_COV`, and let P/B take the <60% fade.

**D. Switch `_roic` at `app.js:5404`** to prefer the Sum/Sum `V('roic')` over the cap-weighted
mean, so the Capital face's terminal, Exit ×, Hurdle and Burns stop inheriting the bias.

**E. Rewrite the five on-screen strings** so they are true in *both* families:
> "each country's per-sector figures — cap-weighted on ⚖, medians on ≈ — recombined at the
> GLOBAL sector weights"

**F. Surface the weighted-vs-median gap.** Add a "typical vs market" delta so India's
22× / 33× split is visible without toggling the chip. This is the change most likely to
change a decision you actually make.

**Expected visible impact:** Op Margin, Return, Rev G and EPS G columns all fall in most
markets (US Op Mgn 20.2 → 17.0, world Return 13.9 → 10.2); Korea, Singapore, Sweden and
Poland drop sharply down the Op Margin and Return leaderboards; India rises to #1 on Rev G.
The four price-multiple columns — including the P/E that prompted this — **do not move at all.**

**Deploy gate:** `.deploy-hold` is in place. Nothing reaches markets.digantdc.com until you
say so.
