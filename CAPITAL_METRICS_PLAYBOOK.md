# ◆ Capital — every metric, what to look for, and what it costs you

Live data, 2026-08-23. Every number below is off the tab, not illustrative.
Sector medians are equal-weight within GICS sector, which is also what the green/red
shading is scored against — **a number is only "high" relative to its own sector.**

---

## The 30-second scan

Read left to right, stop at the first gate that fails. Live counts:

```
3,509   every US name
1,090   ROIC−WACC > 0      capital earns more than it costs
  740   + Re-rate  < 0     price accepts a de-rating
  487   + Hurdle   < 0     price accepts a slowdown
  455   + Accruals < 0     profit is cash-backed
  404   + FDep clean       the reading can be trusted
```

Then check the **CoD badge**. If it is red, lenders disagree with you, and they see
downside first.

**Honest denominator:** only **451 rows** have every implied column present *and*
unflagged. That is the tab's real universe; everything else is partial.

---

## 1 · ROIC−WACC — the gate

| | |
|---|---|
| **Is** | What a dollar of capital earns, minus what it costs to raise |
| **Direction** | **Higher better.** Zero is the line that matters, not the ranking |
| 🟢 | **> +5pp.** Growth compounds value. Reinvestment is good news |
| 🔴 | **< 0.** Every dollar reinvested makes you poorer. An undemanding price is the market being *right* |
| **Sector medians** | Staples +3.3 · Energy +1.7 · Industrials +0.6 · Comm Svcs −0.4 · **IT −2.2** · Health Care −2.9 |

**Semis — same industry, opposite businesses**

| | ROIC−WACC | Read |
|---|---|---|
| **NVDA** | **+84.6pp** | earns 100% on capital against a 15.8% cost. Growth is nearly free |
| **MU** | **+42.2pp** | the cycle is at the top; this will not hold, but today it prints |
| **TXN** | **+12.3pp** | the durable one — fabs owned, returns steady |
| **AVGO** | **+8.0pp** | positive despite 55% goodwill; the acquisitions are earning |
| **ARM** | **−6.3pp** | licensing model, but the capital base is not yet earning its keep |
| **MRVL** | **−10.0pp** | **the flag.** Acquired its way to scale and the returns have not shown up |
| **WOLF** | **−33.1pp** | destroys 33 cents per dollar per year |

**Implication:** MRVL and WOLF are not cheap-and-early, they are *capital-consuming*.
Every quarter of capex compounds the problem rather than the moat. For WOLF — a
position — this is the number that says the thesis is a turnaround, not a compounder,
and turnarounds need a balance-sheet catalyst, not patience.

---

## 2 · Exit × — what someone must pay later

| | |
|---|---|
| **Is** | *(Reverse DCF)* The EV/EBITDA multiple a buyer must pay in **7 years** for today's price to work |
| **Direction** | **Lower better** |
| 🟢 | Below today's EV/EBITDA — the price is satisfied with a de-rating |
| 🔴 | Well above today's multiple — needs 7 years of growth **and** a re-rating on top |
| **Never** | Read it alone. "22×" is meaningless without the multiple beside it |

**IT median 16.8× against a current 16.9×** — the sector is broadly priced to hold its
multiple. Individual names diverge violently: ADBE needs **7.0×** against 11.1× today;
NOW needs **32.0×** against 45.8×; MRVL needs **87.0×**.

---

## 3 · Re-rate — the one genuinely independent column

| | |
|---|---|
| **Is** | *(Reverse DCF)* Exit × minus today's EV/EBITDA, in turns |
| **Direction** | **Lower/negative better** |
| 🟢 | **Negative.** The price already assumes a de-rating — you win if the multiple merely compresses less than feared |
| 🔴 | **Positive.** The market must pay MORE in 7 years than today, *after* the growth arrives. Two things must go right |
| **Why it matters** | Exit × correlates +0.89 with the EV/EBITDA next to it and mostly re-ranks a multiple you can already see. The **difference** correlates −0.10 with it. This is the part a plain screen does not give you |

**Software — the cleanest contrast on the tab**

| | Exit × | today | Re-rate | ROIC−WACC | Read |
|---|---|---|---|---|---|
| **NOW** | 32.0× | 45.8× | **−13.8×** | +0.5pp | huge de-rating priced in, but capital barely clears its cost |
| **ADBE** | 7.0× | 11.1× | **−4.1×** | **+45.1pp** | de-rating priced in **and** superb returns — the combination to look for |
| **CRM** | 11.5× | 15.4× | −3.9× | +1.9pp | undemanding price, thin value creation |
| **MRVL** | 87.0× | 77.2× | **+9.9×** | −10.0pp | must re-rate 13% higher *and* grow, on negative returns |

**Implication:** ADBE and NOW both look "cheap" on Re-rate. Only ADBE is actually
cheap — NOW's +0.5pp ROIC−WACC means the de-rating is the market pricing a business
that does not compound. Re-rate without ROIC−WACC is a value trap detector that
cannot detect value traps.

---

## 4 · Req g — the growth the price needs

| | |
|---|---|
| **Is** | *(Reverse DCF)* The **compound annual** revenue growth required for 7 years, terminal pinned at 4% |
| **Direction** | **Lower better** |
| 🟢 | Below what the company already does |
| 🔴 | Far above it, especially with ⚠ |
| ⚠ | WACC sits within 3pp of the 4% bar — the answer is about that spread, not the business |
| **Precision** | **±11pp.** A 1pp WACC error moves the solve 7.7pp, and a 5-year beta carries ~0.27 of error against the beta stocks actually realise — ~1.4pp of cost of equity. Rank on it, never quote it |

**IT IS A CAGR, NOT A FLAT RATE.** The model fades linearly from a starting intercept to
the 4% bar over seven years — the first year is the fastest, year seven is already at the
bar, and no year grows at the intercept. Hover the cell for that schedule. Reporting the
intercept (which this column did until 2026-08-25) was not cosmetic: Hurdle subtracted it
from a realised trailing rate and was therefore biased demanding by (intercept − 4)/7 —
8pp on Sandisk, 10pp on Nvidia — which put the tape's median Hurdle at +7.7pp against
+0.5pp like-for-like and mislabelled 209 rows as "must accelerate".

**Translate it to dollars.** NVDA's 32.3% is $253B → $1.86T of revenue. That is the claim.

## 5 · Hurdle — the PM question as a number

| | |
|---|---|
| **Is** | *(Reverse DCF)* Req g minus the company's trailing **5-year revenue CAGR**. Must it accelerate? |
| **Direction** | **Lower/negative better** |
| 🟢 | **Negative.** The price already accepts a slowdown — you get paid for continuation |
| 🔴 | **Large positive.** The price needs acceleration, and acceleration is roughly a 1-in-8 event |
| **Base** | 5y → 3y → TTM ladder; the cell marks the rung when it is not 5y |
| ⚠ | Top third of the tape by its own revenue-growth volatility — **the column has no measured power there** |
| **Base rate** | Of companies that just grew revenue 25–50% for three years: **12.1%** stayed above 25%, **93.8% decelerated.** Above 50%: 27.1% and **98.0%** |

**WHY FIVE YEARS** — measured 2026-08-25 on 9,100 name-origin pairs from 20 years of
filings, each window scored against the growth actually delivered over the following five:

| window | MAE | Spearman |
|---|---|---|
| 1y (TTM) | 0.1422 | 0.178 |
| 3y | 0.1093 | 0.216 |
| **5y** | 0.1019 | **0.222** |
| 7y | **0.0976** | 0.194 |
| 10y | 0.0984 | 0.158 |

Any multi-year base beats the trailing year by ~40% on error. 7y and 10y edge 5y on
absolute error but are worse at RANKING, which is this column's whole job — so ranking
picks five. **Every** trailing base is optimistic by 1–2pp; growth decelerates. And for
the volatile third, no window works at all (Spearman 0.014–0.083 against 0.39–0.47 for
steady names) — hence the ⚠ rather than a different lookback. Full method in
`HURDLE_BASE_ANALYSIS.md`.

## 6 · Perp g — growth required forever

| | |
|---|---|
| **Is** | *(Reverse DCF)* The rate the price requires **in perpetuity** |
| **Direction** | **Lower better.** 4% ≈ long-run nominal GDP |
| 🟢 | Below 4% — the price does not require outgrowing the economy forever |
| 🔴 | Above 4% — nothing outgrows the economy indefinitely |
| 🔴🔴 | **`>WACC`** — **no growth rate justifies the price.** A business earning only its cost of capital is worth at most NOPAT ÷ WACC however fast it grows. The price is above that ceiling, so it needs *excess returns forever*, not growth |

**`>WACC` prints on 642 rows tape-wide.**
This is the most demanding statement the model makes.

---

## 7 · FDep — can you believe any of the above

| | |
|---|---|
| **Is** | *(DCF)* Share of enterprise value carried by the explicit 7 years, rest is terminal guess |
| **Direction** | **Higher better** |
| 🟢 | **> 40%.** Most of the value is in cash flows you can reason about |
| 🔴 | **⚠ under 30%.** The terminal is doing the work; read block 1 as indicative |
| **Not a defect** | At 40× cash flow, 7 years mathematically cannot carry the value. The flag falls on expensive and capex-heavy names, so the flag itself is information |

ARM **3%**, MRVL **5%**, SNOW **9%** — for these, the "valuation" is essentially one
terminal assumption. EQT **79%**, TDOC **89%**, ADBE **52%** — near-fully explained by
the visible seven years.

---

## 8 · WACC — the assumption everything rests on

*(DCF input)* Discount rate: CAPM cost of equity + after-tax cost of debt, market
weights. Not a score. **β** flags a row whose 1-year beta implies a WACC 2.5pp away.

**The 5-year window is measured, not assumed** (2026-08-25, daily returns 1999–2026,
3,496 US names, matched origins). Against the beta each stock actually went on to realise
over the FOLLOWING five years — the horizon a 7-year DCF discounts over — 5y wins on both
error (MAE 0.269 vs 0.276 at 3y, 0.327 at 1y) and ranking (0.599 vs 0.576, 0.518). Over a
2-year horizon 3y and 5y are a tie. The decider is stability: a 5-year beta moves 0.073 a
year against 0.149 for a 3-year, i.e. 0.37pp vs 0.74pp of WACC churn, i.e. ~2.8pp vs
~5.7pp of annual Req g noise from beta drift alone.
ARM 20.0% and NVDA 15.8% versus PFE/ABBV/MRK at 6% is most of why the growth columns
differ so much across sectors.

---

## 9 · Accruals — the best-evidenced column here

| | |
|---|---|
| **Is** | (Net income − operating cash flow) ÷ assets. Profit the cash flow statement does not confirm |
| **Direction** | **Lower/negative better** |
| 🟢 | **Negative.** Cash arrives ahead of reported profit |
| 🔴 | **Positive.** Earnings are running ahead of cash — Sloan's accrual anomaly, the most replicated fundamental effect in the literature |
| **Sector medians** | all negative, −3.0 (Utilities) to −8.3 (Comm Svcs) — **positive is unusual, not just below average** |

**The positives worth knowing:** **NVDA +13.1** (the highest on your watchlist —
receivables and inventory building far ahead of collections during the ramp),
**GOOGL +6.4**, **HON +4.5**, **NFLX +2.9**, **MRVL +1.7**, **NKE +0.6**.

**Implication for NVDA:** +13.1 against an IT median of −6.4 means roughly 13% of the
asset base is profit that has not become cash. In a demand ramp that is mechanical —
you build and ship before you collect. It becomes the warning if revenue growth slows
while it stays high: that is the signature of channel stuffing or a collections
problem, and it precedes the guide-down. Watch DSO (65 days) alongside it.

---

## 10 · OCF/EBITDA — cash conversion

**Higher better.** 🟢 above ~0.9 · 🔴 persistently under 0.6.
IT median 0.94. **NOK 0.35** and **NFLX 0.37** are the outliers here — for NOK it is
provisions and restructuring eating cash; for NFLX, content amortisation means EBITDA
overstates cash generation structurally. Not a fraud signal, a **model** signal: EBITDA
multiples flatter both.

---

## 11 · SBC/Rev — how much of the business you are paying for in your own equity

> **NOT ON THE TAB RIGHT NOW (2026-08-31).** Both stock-comp columns were removed from ◆ Capital because they printed blank on 100% of rows in all twenty markets — their SEC XBRL source 403s any User-Agent without a contact address, and TradingView serves no stock-comp field. The pipeline still computes them; set `SEC_CONTACT=<email>` and restore the two column definitions in `rotValCols()` to bring them back. Everything below stays valid for when they return.


| | |
|---|---|
| **Direction** | **Lower better** |
| 🟢 | Under ~3% for a tech name; under 1% elsewhere |
| 🔴 | **Double digits.** Reported profit and free cash flow both add SBC back, so headline FCF overstates what an owner keeps by exactly this |
| **Sector medians** | **IT 5.7%** · Health Care 4.6% · Comm Svcs 1.6% · Industrials 0.7% · Staples 0.6% |

**The example you asked about — ARM**

| | SBC/Rev | vs IT median | ROIC−WACC | FCF−SBC Yld |
|---|---|---|---|---|
| **SNOW** | **31.8%** | 5.6× | −69.2pp | −0.4% |
| **ARM** | **20.4%** | **3.6×** | −6.3pp | +0.2% |
| **NOW** | 13.3% | 2.3× | +0.5pp | +2.0% |
| **AVGO** | 10.0% | 1.8× | +8.0pp | +1.4% |
| **MRVL** | 6.8% | 1.2× | −10.0pp | +0.5% |
| **NVDA** | 2.5% | 0.4× | +84.6pp | +2.2% |
| **TXN** | 2.2% | 0.4× | +12.3pp | +2.0% |

**What ARM's 20.4% actually costs you.** One dollar in five of revenue is being paid to
staff in stock. That is not an expense you can cut — it is the compensation structure,
and in a talent war it ratchets up rather than down. Three concrete consequences:

1. **The reported cash flow is fiction at the margin.** ARM's FCF−SBC yield is **+0.2%**.
   Strip the stock comp out and the business returns essentially nothing to an owner at
   this price, despite looking cash-generative on headline FCF.
2. **You are diluted every year.** Unless the company buys back at least the grant value,
   your share of the business shrinks. At 20% of revenue, that buyback would consume
   most of the operating cash flow.
3. **It is pro-cyclical in the wrong direction.** When the stock falls, the company must
   issue *more* shares to deliver the same compensation value — so dilution accelerates
   exactly when the price is worst.

Compare **NVDA at 2.5%**: same talent market, same sector, an eighth of the intensity,
and a +2.2% FCF−SBC yield. The difference is not accounting, it is how much of the
business the outside shareholder actually owns in five years.

---

## 12 · FCF−SBC Yld — what an owner really keeps

> **NOT ON THE TAB RIGHT NOW (2026-08-31).** Both stock-comp columns were removed from ◆ Capital because they printed blank on 100% of rows in all twenty markets — their SEC XBRL source 403s any User-Agent without a contact address, and TradingView serves no stock-comp field. The pipeline still computes them; set `SEC_CONTACT=<email>` and restore the two column definitions in `rotValCols()` to bring them back. Everything below stays valid for when they return.


Free cash flow **after** stock comp, over market cap. **Higher better.**
🟢 above ~5% · 🔴 negative.
**Read it only when SBC/Rev is already high** — for the other 75% of the tape it is
within noise of the FCF yield on the ▦ Fundamentals face (ρ 0.95), but on the
top-SBC decile it reorders **54%** of names.
**SOFI −23.4%** is the extreme on your list.

---

## 13 · Goodwill — the acquisition premium sitting on the balance sheet

| | |
|---|---|
| **Is** | Goodwill ÷ total assets. The part of the balance sheet that is *premium paid*, not productive assets |
| **Direction** | **Lower better** |
| 🟢 | Under ~10% |
| 🔴 | **Over ~40%.** Write-down risk, and reported returns on the *pre-writedown* base flatter the business |
| **Sector medians** | Staples 13.5% · **IT 12.5%** · Comm Svcs 11.7% · Health Care 0.0% · Energy 0.0% |

**The example you asked about — MRVL**

| | Goodwill | vs IT median | ROIC−WACC | Accruals | Read |
|---|---|---|---|---|---|
| **AVGO** | **54.6%** | 4.4× | **+8.0pp** | −2.4 | serial acquirer, and the deals **earn** |
| **CRM** | 55.6% | 4.4× | +1.9pp | −6.8 | acquisitions barely clear the cost of capital |
| **MRVL** | **51.5%** | **4.1×** | **−10.0pp** | **+1.7** | acquisitions **do not** earn |
| **IBM** | 49.1% | 3.9× | +4.9pp | −2.7 | earns modestly |
| **ADBE** | 46.9% | 3.7× | **+45.1pp** | −10.9 | the deals compound |
| **NVDA** | 8.1% | 0.6× | +84.6pp | +13.1 | grown, not bought |

**What MRVL's 51.5% means, and the downside.** Just over half of Marvell's balance
sheet is the premium it paid for Inphi, Innovium and Cavium — not fabs, not IP that
shows up as an asset, not cash. Three implications:

1. **Impairment risk is a real, dated event.** Goodwill is tested annually. If the
   custom-silicon ramp disappoints, the auditor forces a write-down — a single-quarter
   non-cash charge that can run into the billions and re-prices the equity immediately.
   AVGO carries the same 55% and is safe from this *because its returns justify the
   carrying value*; MRVL at **−10.0pp ROIC−WACC** does not clear that test.
2. **It is the direct evidence the M&A has not worked.** 51.5% goodwill and negative
   ROIC−WACC in the same row is one statement, not two: capital was deployed at a
   premium and is not earning the cost of that capital.
3. **Book-value support is illusory.** In a drawdown, equity/assets of 67.6% looks like
   a cushion, but half of those assets are an accounting entry that evaporates in the
   scenario where you would want the cushion.

**The contrast that makes the point:** AVGO and MRVL both run ~55% goodwill. AVGO is
`+8.0pp` and MRVL is `−10.0pp`. **Goodwill is never a red flag on its own — it is a red
flag conditional on ROIC−WACC.** Always read the two together.

---

## 14 · Eq/Assets — how much is owned outright

**Higher better.** 🟢 above ~50% · 🔴 negative (buybacks have taken book equity below zero).
The one leverage read Financials and Real Estate get, since the rest of the band is
masked for them — it is a capital ratio in all but name.
**Negative equity: LOW −13.3%, SBUX −27.1%, ABBV −4.4%, MCD −1.7%.** For mature
cash-generators this is deliberate (debt-funded buybacks), not distress — but it means
there is no book-value floor, and refinancing risk is the whole downside.

---

## 15 · DSO — days of sales unpaid

**Lower better.** 🟢 below sector median · 🔴 **rising while revenue is flat** — sales
booked before the cash arrives. IT median **63.5** days.
**CRM 126, SNOW 102, MRVL 97, HLIT 87** — enterprise sales cycles run long, so the
level is not the signal; the *trend against revenue* is.

---

## 16 · DIO — days of inventory

**Lower better.** 🟢 below sector median · 🔴 **rising into slowing orders** — a
write-down forming. IT median **94** days. Blank for software: a real absence.
**TXN 231, MU 133, NVDA 125, MRVL 126.** TXN's 231 days is deliberate strategy (it
stockpiles to serve during shortages); MU's 133 in a memory upcycle is the one to
watch, because memory inventory is the most price-perishable in the sector.

---

## 17 · CoD + the marginal badge

| | |
|---|---|
| **Is** | What the whole existing debt book costs. The badge is what the **newest** money cost, minus that |
| **Direction** | **Lower better** |
| 🟢 | Below sector median; a green badge means it refinanced cheaper |
| 🔴 | **Red badge.** Credit is charging more for new money than it has historically paid — credit reprices before equity does |
| ⏱ | No stable quarter available; approximate |

**WOLF 10.6% against an IT median of 4.7%** — more than double. Lenders are pricing
this as distressed while the equity trades on a turnaround story. That is two markets
disagreeing, and on your own dashboard the credit side has the better track record for
seeing downside first.

---

## 18 · Debt Δ — change in the debt book

**Lower better**, but not automatically bad. Change over four quarters as a share of
market cap; negative means paying down.
🔴 **A large raise + a red CoD badge** is the pairing that matters: the company needed
money and the market made it pay up.
**CRM +18.0%** is the biggest raise among the mega-caps here. **VZ +9.5%**, **META +3.9%**
(the AI build). **EQT −7.9%** and **SBUX −3.3%** are deleveraging.

---

## 19 · Capex % — what it spends to stand still

**Not simply good or bad.** Capex ÷ revenue.
This is usually *why* FDep is low — heavy spending suppresses today's free cash flow, so
the explicit forecast carries less of the value.
**MSFT 34.9%, META 39.1%, GOOGL 29.7%, ORCL 82.6%** — the AI build-out. **MU 28.0%,
INTC 25.6%, WOLF 27.4%** — fab construction.
🔴 The red flag is **capex % rising while Asset T falls**: spending more to generate
each dollar of sales.

---

## 20 · Asset T — sales per dollar of assets

**Higher better.** Revenue ÷ total assets.
**COST 3.40, WMT 2.50** (retail turns inventory fast) versus **ORCL 0.26, INTC 0.28,
WOLF 0.22** (asset-heavy). Read against Capex %: the two together tell you whether
capital intensity is buying growth or just replacing itself.

---

## 21 · Read — the roll-up chip

| Chip | Means |
|---|---|
| 🟢 **Priced low** | Perp g ≤ 4%, earnings cash-backed, **and** ROIC above WACC |
| 🟠 **Burns capital** | Same undemanding price and cash-backed earnings — but ROIC **below** WACC. Cheap because growth subtracts |
| 🔴 **Demanding** | Price needs growth above the economy's, forever |
| 🔴 **Terminal** | Demanding **and** ⚠ FDep — nearly all terminal assumption |
| 🟠 **Credit** | Lenders price this balance sheet worse than its peers |

Live: 839 Terminal · 484 Priced low · 193 Demanding · 76 Burns capital · 53 Credit.

---

## Three habits

1. **ROIC−WACC before anything about price.** Below zero, the valuation columns answer a
   question that does not matter yet.
2. **Never read a level in isolation — read it against its sector median.** MRVL's 51.5%
   goodwill is 4.1× its sector; ARM's 20.4% SBC is 3.6×. The same absolute number means
   different things in Staples and IT.
3. **Two columns are almost always one read.** Goodwill × ROIC−WACC. Accruals × DSO.
   Capex % × Asset T. Re-rate × ROIC−WACC. SBC/Rev × FCF−SBC Yld. Single columns lie;
   pairs rarely do.

**What this tab cannot do:** it is a snapshot. No column has been validated against
forward returns and none carries a measured base rate — the one exception is the Hurdle
deceleration statistic, which is a base rate about companies, not about this dashboard's
predictive power. Point-in-time history has been accumulating since 2026-08-22.
