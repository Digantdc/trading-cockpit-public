# NVDA — the two-direction workflow, end to end

Item 7 demo, run 2026-08-23. Every number below is either from the live
TradingView scanner, from NVIDIA's own SEC filings (CIK 1045810), or from the
company's reported guidance, and each is labelled with which. Nothing here is a
recommendation — it is a demonstration of what the workflow produces and what it
costs.

---

## Verdict up front

**The price is extrapolating last quarter's sequential growth rate for seven
straight years.** NVDA's enterprise value requires 71.8% revenue growth, fading
to 4%. The most recent quarter ($68.1bn → $78.0bn guided) annualises to 72.1%.
Run the forward DCF at that rate and it returns +1% against today's price.

That is a remarkably precise piece of information, and it cuts both ways:

- **The bull case is already fully paid for.** There is no upside from "the AI
  cycle continues at the current pace" — that is the price.
- **The asymmetry is severe.** At 30% growth — still roughly the 90th percentile
  of the entire US tape — the model says **−57%**. At 25%, an outcome only 4.2%
  of the 2018 tape achieved over seven years, **−62%**.
- **One hard number contradicts the narrative:** NVDA's own purchase
  obligations, the cash it commits to future supply, went from $20.7bn to
  $45.1bn in the year to Jan-2025 and then to $43.5bn and $45.8bn in the two
  quarters after. Flat, while revenue grew ~70%. Caveat in §2.3 — the tag
  changes in the FY2026 10-K, so the series does not cleanly extend.

**And the framing the ◆ Capital tab alone would have got wrong:** Hurdle reads
**+1.1pp**, which looks like nothing. The scale check is what makes it real —
that path puts NVDA at **$1,736bn of annual revenue by year seven, 6.8× today's
$253bn.** The rate is an easy hurdle; the destination is not.

---

## Step 1 — REVERSE. What the price already demands

From `valuation.json`, built tonight. Price and fundamentals are the scanner's.

| | |
|---|---|
| Market cap / enterprise value | $5,196bn / $5,128bn |
| Revenue TTM · FCF TTM · EBIT TTM | $253.5bn · $119.1bn · $162.3bn |
| WACC (5-yr beta 2.22, ERP 5.0%, rf 4.74%) | **15.8%** |
| **Required revenue growth, 7y fading to 4%** | **71.8%** |
| Its own trailing growth | 70.7% |
| **Hurdle** | **+1.1pp** |
| Required exit multiple on year-7 EBITDA | 28.2× (today 31.0×) |
| FDep — share of EV carried by the explicit 7 years | **18%** ⚠ |

Two readings that only appear when you look at both new columns together:

1. **Δ vs now is negative** (28.2× required against 31.0× today) — the price is
   content with a de-rating. On the multiple axis this is *not* an expensive
   stock.
2. **All of the demand is in the growth rate, none in the multiple.** That is the
   opposite of a hype valuation and it changes what you have to be right about:
   not "will the market still pay 30× in 2033", but "will revenue actually
   compound at 70%".

⚠ FDep 18% says the explicit seven years carry under a fifth of the value. Read
everything above as indicative.

### The scale check — the number the tab does not print

Running the required path forward: **$1,736bn of revenue in year seven.** Today's
$253.5bn × 6.8.

This is the single most useful thing the pair of runs produces, and it is not a
column anywhere. A +1.1pp hurdle and a 6.8× scale-up are the same statement, and
only one of them is checkable against the world.

---

## Step 2 — the research, as sourced anchors rather than a view

Each claim gets the five fields: claim, numeric anchor, source, the parameter it
moves, and what would kill it.

### 2.1 Pricing power — SEC `GrossProfit` ÷ `Revenues`, FY2024–FY2026

| | FY2024 | FY2025 | FY2026 |
|---|---|---|---|
| Revenue | $60.9bn | $130.5bn | $215.9bn |
| Gross margin | 72.7% | **75.0%** | **71.1%** |

Margin peaked in FY2025 and gave back 3.9pp in FY2026 while revenue grew 65%.
Growing into falling gross margin is mix or price, not pricing power. **Moves:
the terminal FCF margin (`mT`), downward — not the growth rate.**

### 2.2 Reinvestment in the moat — SEC `ResearchAndDevelopmentExpense`

$12.9bn (FY2025) → **$18.5bn (FY2026)**, +43%, 8.6% of revenue. Real and rising,
but growing slower than revenue, so R&D intensity is falling.

### 2.3 The demand anchor — SEC `PurchaseObligation`, quarterly

This is the right anchor for NVDA and the reason the generic ones fail (§2.5).
NVDA is fabless: its growth capacity is bought at TSMC and its packaging
partners, so the money it commits to future supply is a harder forward signal
than anything on its own balance sheet.

| 2024-01-28 | 2024-04-28 | 2024-07-28 | 2024-10-27 | 2025-01-26 | 2025-04-27 | 2025-07-27 |
|---|---|---|---|---|---|---|
| $20.7bn | $29.4bn | $39.8bn | $42.0bn | **$45.1bn** | $43.5bn | **$45.8bn** |

More than doubled through Jan-2025, then **flat for two quarters** while revenue
grew ~70%. **Moves: `g0`, downward.**

**The caveat, stated because it matters:** the FY2026 10-K does not file
`PurchaseObligation`. It files
`UnrecordedUnconditionalPurchaseObligationBalanceSheetAmount` at $22.7bn against
$7.6bn a year earlier — a different, narrower line, not comparable to the series
above. So the plateau is established through Jul-2025 and **not** through the
FY2026 year-end. Confirming or killing it needs the FY2026 10-K commitments note
read as text, which is a Tier-3 job.

### 2.4 The stress test — SEC `InventoryNet`

$10.1bn (FY2025) → **$21.4bn (FY2026)**, +112%, against revenue +65%. Inventory
growing 1.7× as fast as revenue is either a Rubin pre-build (the bull reading) or
demand landing softer than the build (the bear one). It is the same number either
way, which is what makes it a good falsifier rather than a good argument.

### 2.5 What the generic sources returned — measured, not assumed

| Source | Result for NVDA | Read |
|---|---|---|
| SEC `RevenueRemainingPerformanceObligation` | $2.3bn (FY2026), 1.1% of revenue | **Immaterial.** NVDA sells product, not subscriptions. Correctly ignored — this is why RPO is a per-name check and not a column |
| **USAspending.gov** federal awards | **zero awards** 2024-01 → 2026-08 | No government-demand anchor exists. It sells through OEMs and cloud providers, so the contracts are theirs |
| USPTO patents | not pulled — API key required since Feb-2025 | The one gap in the free-source set |
| SEC `ConcentrationRiskPercentage1` | not filed | Customer concentration — the biggest single risk here — is **text only**, and unresolved by this pass |

### 2.6 The identity check — `g = reinvestment rate × ROIC`

| | |
|---|---|
| NOPAT (EBIT × 0.79) | $128.2bn |
| Invested capital (debt + equity − cash) | $127.7bn |
| **ROIC** | **~100%** |
| Capex as a share of NOPAT | **5%** |
| Sustainable growth, capex only | **5.1%** |
| Sustainable growth, capex + a 10pp working-capital build | **15.2%** |
| Reinvestment rate needed to fund 71.8% | **72% of NOPAT** |

**Read this carefully, because the naive conclusion is wrong.** NVDA reinvests 5%
of NOPAT and the identity says that funds ~5% growth, so the required 71.8% looks
unfundable by a factor of fourteen. It is not — it is funded *off balance sheet*.
The fabs belong to TSMC; NVDA's growth capacity is bought with the purchase
commitments in §2.3, which never touch its capex line.

That is exactly why the identity earns its place in the workflow: it did not give
the answer, it **located** it. For a capital-light company the reinvestment test
points you at the supplier commitments, and those are the series that has
flattened.

---

## Step 3 — FORWARD. What each view is worth

Same engine, same fade, same WACC, growth swapped:

| View | EV $bn | vs price | Yr-7 revenue |
|---|---|---|---|
| **Break-even — what the price demands (71.8%)** | 5,128 | **−0%** | $1,736bn |
| Latest quarter annualised, $68.1→$78.0bn = **72.1%** | 5,157 | **+1%** | $1,746bn |
| 30% — still ~90th percentile of the US tape | 2,181 | **−57%** | $670bn |
| 25% — the outcome 4.2% of the tape achieved | 1,951 | **−62%** | $590bn |
| 15.2% — funded by its own reinvestment | 1,558 | −70% | $456bn |
| 5.1% — capex-only sustainable rate | 1,223 | −76% | $344bn |

**Elasticity: 1.9% of enterprise value per 1pp of growth.** Low, and that is the
warning rather than the comfort — it means the value is not sitting in the
explicit period at all (FDep 18%), so being right about the next two years buys
you almost nothing. You have to be right about the whole decade.

### The base rate, from tonight's study

`pipeline/study_fcf_persistence.py`, SEC filings CY2018→CY2025, 1,501 companies
with positive FCF at both ends:

- **99th percentile of realised 7-year FCF CAGR: 70.0%.**
- The price requires NVDA to sit **at or above the 99th percentile of the entire
  US tape, for seven years.**
- Only 13.4% of survivors (4.2% of the 2018 tape) sustained even 25%.
- And past speed does not carry: of companies growing FCF 25–50% over three
  years, **9.3%** were still above 25% over the next four; **53.3% went
  backwards.**

None of that says NVDA cannot. It says the prior is roughly one in a hundred,
and the price offers +1% for being right.

---

## What would kill each claim — check these, in these filings

1. **Purchase obligations.** The next 10-Q's commitments note. Another flat or
   down print through FY2027 Q1 kills the growth case outright; a step back to
   $60bn+ restores it. *The single highest-information line in the next filing.*
2. **Gross margin.** Two more quarters under 72% turns §2.1 from mix noise into
   a trend, and takes the terminal FCF margin with it.
3. **Inventory days.** If DIO keeps rising while sequential revenue growth slows
   below ~10%, the FY2026 build was demand that did not arrive.
4. **The sequential rate.** The whole valuation is $78bn → $89bn → $102bn …
   Any quarter under ~12% sequential breaks the extrapolation the price is making.
5. **Customer concentration.** Unresolved by this pass. If the top four customers
   are a majority of revenue, the growth assumption is really four capex budgets,
   and it should be modelled as four decisions rather than a market.

---

## What this demo cost, and what it did not settle

**Cost:** ~15 SEC API calls, 1 USAspending call, 1 web search, one scanner call,
and roughly 25 minutes. Well under the 30–60k token estimate for a filing read,
because the numeric anchors came from XBRL rather than from reading text.

**Not settled, and both need actual text parsing:** customer concentration, and
the FY2026 purchase-commitment figure on a basis comparable to §2.3. Those are
the two items worth spending an LLM read on, and neither can be got any other
way. Everything else above was free and structured.

**The honest limit:** nothing here is a forward-return prediction. It is the
price's assumption, made explicit, checked against the company's own filings and
against the base rate for that assumption. What it changes is position size and
what you watch next quarter — not an entry.
