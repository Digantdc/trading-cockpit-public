# ◆ Capital — plain-English guide

One line on what this face is for: **the other two tabs tell you what a company
is doing; this one tells you what the price already assumes, and what the bond
market thinks of the same company.**

---

## The 30-second mental model

The row is split into **six coloured bands**, each with a tag in the header and a
vertical rule marking where it starts. They run left to right in the order the
question is actually asked, so you can **stop at whichever band disqualifies the
name** and never scroll further.

| Band | Colour | The question it answers | Columns |
|---|---|---|---|
| **Implied** | purple | Does capital earn its keep, and what does the price demand? | **ROIC−WACC** · Exit × · EV/EBITDA · Re-rate · Req g · Hurdle · Perp g |
| **Confidence** | grey | Can I believe that reading? | FDep · WACC |
| **Quality** | amber | Is the reported profit actually cash? | Accruals · OCF/EBITDA · Goodwill · Eq/Assets |
| **Working Cap** | blue | Is cash getting stuck in the business? | DSO · DIO |
| **Credit** | red | What do lenders charge — do they agree? | CoD (+ marginal-rate badge) · Debt Δ |
| **Intensity** | teal | What does it spend to stand still? | Capex % · Asset T |

**Which numbers come out of the model.** Five columns are produced by running the
DCF backwards and are tagged **(Reverse DCF)** in their tooltips: `Exit ×`,
`Re-rate`, `Req g`, `Hurdle`, `Perp g`. `FDep` is tagged **(DCF)** — it is the only
column with a forward-discounted component, the present value of the explicit seven
years over the market's enterprise value. `WACC` is tagged **(DCF input)**: it feeds
the model rather than coming out of it. Everything else on the face — `ROIC−WACC`
included — is plain accounting with no discounting in it at all.

Two placements are deliberate. **Confidence sits second**, not late, because it is
the gate on everything to its left — putting it further right would let you act on
an implied multiple before seeing that it rests on a terminal guess. **Credit sits
late** because it is the outside opinion: form your own view of the business first,
then check whether the lenders agree with you.

Bands are **borders, not fills**. Every cell already carries within-sector heat
where green means attractive; tinting cells by band would put two colour systems on
the same pixels and make green ambiguous.

**The one-line screen:** `ROIC−WACC` positive, `Re-rate` negative, `Hurdle`
negative, `Accruals` negative. ROIC−WACC leads it as of 2026-08-23 and is the one
gate that cannot be argued with — below zero, growth destroys value and no
valuation reading rescues the name. Re-rate rather than `Exit ×` because Exit ×
correlates +0.89 with today's EV/EBITDA and mostly re-ranks the multiple you can
already see, while the DIFFERENCE between them is −0.10 against it and is the part
a plain screen does not give you.

## Every column, plainly

### Block 1 — does capital earn its keep, and what does the price demand

| Column | In plain terms | Good / bad |
|---|---|---|
| **ROIC−WACC** | What a dollar of capital EARNS in the business, minus what that dollar COSTS. **Read this first, before anything about price.** Below zero, every dollar the company reinvests makes the owner poorer — growth is bad news, and "the price demands little growth" becomes the market being right rather than an opportunity | **Positive = good.** 53% of covered US names are negative. ROIC is computed net of cash, so a company sitting on treasuries is not penalised for holding them |
| **Exit ×** | "For today's price to make sense, someone must buy this business in 7 years at this multiple of its earnings then." Renamed from `Impl ×` on 2026-08-23 — "implied" said which direction the model ran, not what the number is. **The band's ranking column** | **Lower = cheaper.** Compare to EV/EBITDA beside it, not to other sectors |
| **EV/EBITDA** | What it costs today, on the same measure. The reference point | Not scored — it's the yardstick |
| **Re-rate** | Exit × minus today's multiple. "Does the price need the market to pay MORE for this later?" Renamed from `Δ vs now` — a delta symbol says arithmetic happened, not what it means. **The most under-read column here**: it is the only genuinely independent number in the band (+0.28 against Exit ×, −0.10 against EV/EBITDA) | **Negative is good** — the price is happy with a de-rating. Positive means it needs a re-rating on top of 7 years of growth |
| **Req g** | "For today's price to make sense, revenue must grow at this rate for seven years." The terminal is pinned at 4% and the GROWTH is solved for, which is the opposite of what Exit × does. ⚠ means WACC is within 3pp of the 4% bar | **Lower = the price demands less.** **Do not read the decimal** — a 1pp error in WACC moves this 7.7pp, and a five-year beta carries about that much estimation error, so the honest precision is roughly ±8pp. Its RANKING is far sturdier than its level |
| **Hurdle** | Req g minus what the company actually just did. **The PM question as a number** — is that an easy bar, or priced for perfection? | **Negative = the price already accepts a slowdown.** The measured base rate, in the right units (revenue, not FCF): of companies that just grew 25–50% for three years, 12.1% stayed above 25% over the next four and **93.8% decelerated**. Whatever a company just did, the median lands near 5%. A positive hurdle bets against the strongest regularity in the data |
| **Perp g** | The same demand expressed as "grow forever at X%". Renamed from `Impl g` so it cannot be confused with Req g: **Req g is the seven-year rate, this is the perpetual one.** Shaded against the 4% bar, which is where the deleted `g Gap` column's information went | Lower = less demanded. Above 4% the price needs the company to outgrow the whole economy forever. **`>WACC` is not an error** — see below |

**Two things were deleted on 2026-08-23 and one was added.** `g Gap` is gone: it was
`Perp g − 4%` and nothing else, a Spearman of 1.000 with identical within-sector
percentiles on 100.0% of rows, so it painted one fact red twice. Only `Exit ×` and
`ROIC−WACC` now carry percentile shading — `Perp g`, `Req g` and `Hurdle` rank-correlate
+0.93 to +0.96 with each other, and giving each its own heat scale meant an expensive
name lit four cells for one reason and visually drowned the rest of the row.

**`>WACC` on Perp g means no growth rate at all justifies the price.** Since
2026-08-23 the terminal has to fund its own growth — growing at *g* costs *g ÷ ROIC*
of profit every year, forever, which the model previously handed to the owner as well
as spending. A business earning only its cost of capital is therefore worth at most
NOPAT ÷ WACC no matter how fast it grows, because growth at your cost of capital
creates nothing. A price above that ceiling is not asking for growth; it is asking the
company to earn **above** its cost of capital in perpetuity. 642 rows read that way,
and it is the most demanding statement on this face.

### Block 2 — how much to trust block 1

| Column | In plain terms | Good / bad |
|---|---|---|
| **FDep** | "How much of the valuation comes from cash flows I can actually reason about, versus a guess about year 8 onward?" **The honesty column** | **Higher = better.** ⚠ under 30% means the terminal guess is doing nearly all the work — read block 1 as indicative only |
| **WACC** | The discount rate used. Higher = the model treats it as riskier | Context, not a score. A 5-year beta over 2 pushes this near 15% |

### Block 3 — are the earnings real

| Column | In plain terms | Good / bad |
|---|---|---|
| **Accruals** | Profit the cash flow statement doesn't back up. The best-evidenced red flag on this whole dashboard | **Negative is good.** Positive = reported profit is running ahead of cash |
| **OCF/EBITDA** | How much claimed profitability turns into actual cash | Higher = better. Persistently well under 1 is the same warning as Accruals |
| **SBC/Rev** | ~~REMOVED 2026-08-31~~ — blank on 100% of rows in all twenty markets (SEC XBRL 403s a User-Agent with no contact address; TradingView has no stock-comp field). Still computed by the pipeline; set `SEC_CONTACT` and restore the column defs in `rotValCols()`. |
| **Goodwill** | How much of the balance sheet is the premium paid for acquisitions rather than real assets | Lower = better. High = write-down risk, and reported returns may flatter |

### Block 4 — is the business straining

| Column | In plain terms | Good / bad |
|---|---|---|
| **DSO** | Days of sales sitting unpaid in customers' hands | Lower = better. **Rising while revenue is flat = sales booked before cash arrives** |
| **DIO** | Days of inventory sitting in warehouses | Lower = better. **Rising into slowing orders = a write-down forming.** Blank for software — a real absence, not missing data |
| **Capex %** | Capex as a share of revenue. Explains *why* a name looks expensive: heavy spending suppresses cash flow today | Not simply good or bad — on an infrastructure build-out, high is the strategy |
| **CoD** | What the company's whole existing debt pile costs. The denominator is the full book, not just tagged bonds, so lease-heavy filers no longer read high | Lower = better. ⏱ = no stable quarter was available, read as approximate |
| **CoD badge** | The small chip beside CoD: what the *newest* money cost, minus what the book costs. Red = credit is charging more than this company has historically paid; green = it refinanced cheaper; grey `new` = a raise too recent to rate | **Red and large = credit is repricing them**, and credit usually sees trouble before equity. Exists on ~2% of names, which is why it is a badge and not a column |
| **Debt Δ** | Change in the debt book over four quarters, as a share of market cap. Negative means they paid debt down | Big raise + a red CoD badge is the pairing to look at |
| **Asset T** | Sales per dollar of assets | Higher = better. Falling while Capex % rises = spending more to stand still |

### The Read column

| Chip | Means |
|---|---|
| **Priced low** | Perpetuity growth at/below the 4% ceiling, earnings cash-backed, **and** ROIC above WACC. The last clause was added 2026-08-23 — without it, 26% of this chip sat on value destroyers |
| **Burns capital** | The same undemanding price and cash-backed earnings, but ROIC is BELOW WACC. Cheap because growth here subtracts, not because the market missed something. This is the trap Priced low used to hide |
| **Demanding** | The price needs growth above the economy's, forever — or, on `>WACC` rows, needs excess returns forever because no growth rate reaches the price |
| **Terminal** | Demanding *and* ⚠ FDep — the valuation is nearly all terminal guess |
| **Credit** | Lenders price this balance sheet worse than its peers'. **No longer overwrites a more specific read** (it used to clobber a better verdict on 68 of 125 rows) |

---

## Three habits that make it faster

1. **Check ROIC−WACC before you read anything about price.** Below zero, the
   valuation columns are answering a question that does not matter yet.
2. **Always pair Exit × with EV/EBITDA.** Alone, "22×" means nothing. Next to a
   current 15×, it means the price needs a 47% re-rating — which is what Re-rate
   prints for you.
3. **Check FDep before believing anything in block 1.** ⚠ rows are a statement
   about the terminal assumption, not about the business.
4. **Green means good, everywhere.** Shading is within-sector percentile with the
   direction already flipped, so you never have to remember whether high or low is
   better for a given column. A 12× utility is never compared to a 40× software name.

## What this tab cannot tell you

It is a **snapshot**, though a clock is now running on that. There is no
point-in-time history *yet*, so nothing here has been backtested against forward
returns — but since 2026-08-23 every nightly run appends its rows to
`data/valuation_history.parquet`, which is the only way the limitation ever
lifts (implied expectations cannot be reconstructed after the fact — they depend
on the price and trailing fundamentals as they stood that night). Nothing changes
for today's reading. In roughly twelve months it becomes a query — unlike
Highs & Lows. It tells you what the price assumes and what credit charges. It does
not tell you what happens next, and no column carries a measured forward base rate.
