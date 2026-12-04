# ◆ Capital — the quick mental model

The one-page compression of `CAPITAL_METRICS_PLAYBOOK.md`. Numbers live, 2026-08-24.

---

## 0 · The single equation everything hangs off

```
today's enterprise value  =  PV(7 years of cash flow)  +  PV(everything after)
                                  ↑ you can argue about this      ↑ this is a guess
```

Enterprise value (EV) = market cap + debt − cash: what you'd pay for the whole business,
debt included. PV = present value, i.e. discounted back at WACC.

The tab holds **price fixed** and asks what the two right-hand terms must be. That is a
*reverse* DCF: not "what is it worth" but "what does the price already believe".

**There are only two unknowns and you can solve for one at a time:**

| Solve | Pin this | Solve for this | Column |
|---|---|---|---|
| **A** | terminal at 4% (≈ nominal GDP) forever | the growth of the 7 explicit years | **Req g** |
| **B** | the 7 years at the company's own recent growth (capped 25%) | the terminal | **Perp g** and **Exit ×** |

**They are alternatives, never a sequence.** A and B describe the *same* price two ways.
Adding them ("59% for 7 years AND THEN 16% forever") double-counts and produces a number
no one is asking for.

---

## 1 · The four jobs every column does

| Job | Columns | The question |
|---|---|---|
| **① Gate** | ROIC−WACC | Should this business get capital at all? |
| **② Demand** | Req g · Hurdle · Perp g · Exit × · Re-rate | What does today's price already require? |
| **③ Trust** | FDep · WACC/β · Accruals · OCF/EBITDA · Goodwill · Eq/Assets | Can I believe ① and ②? |
| **④ Break** | Goodwill · Eq/Assets · DSO · DIO · CoD · Debt Δ | What kills it if I'm wrong? |

**① is a gate, not a score.** Below zero, every dollar reinvested makes the owner poorer,
growth is bad news, and ② is answering a question that doesn't matter yet.

**② is one number in five currencies.** Req g and Perp g are the two solves above.
Exit × is solve B expressed as a multiple instead of a rate. Hurdle and Re-rate are the
only two that are *differences* — and differences are the part a plain screener can't give you:

- **Hurdle** = Req g − the company's trailing **five-year** revenue CAGR. *Must it
accelerate?* Both sides are multi-year compound rates, which is what makes the subtraction
mean anything. The base falls back 5y → 3y → TTM where history is short and the cell says
which rung it used. A ⚠ marks a name in the top third of the tape by its own
revenue-growth volatility — there no trailing window predicts forward growth at all, so
the number is arithmetic rather than evidence. See `HURDLE_BASE_ANALYSIS.md` for the
measurement behind the window choice.

**③ decides how hard you're allowed to read ②.** FDep (the share of EV covered by the
visible 7 years) under 30% ⚠ means the terminal is doing the work. `β` on WACC means the
discount rate is unstable. Accruals positive means the profit the model runs on isn't cash.

---

## 2 · Translate Req g into dollars — the one habit that makes it click

The **Req g** cell shows the seven-year **CAGR** — what the price's required growth path
compounds to. Behind it the model runs a fade: a starting intercept stepping down in equal
increments to the 4% bar by year seven (hover the cell for that schedule). No single year
grows at the intercept, which is exactly why the cell reports the compounded rate instead.

Say the endpoint out loud in dollars and the number becomes a business question:

| | Req g (CAGR) | revenue in 7y | today → year 7 |
|---|---|---|---|
| **NVDA** | 32.3% | **7.3×** | $253B → **$1.86T** |
| **SNDK** | 24.7% | **4.7×** | $20.2B → **$95B** |
| **MU** | 21.3% | 4.0× | $90B → $362B |
| **GOOGL** | 21.9% | 4.0× | $446B → $1.79T |
| **NFLX** | 19.7% | 3.5× | $49B → $172B |
| **META** | 11.6% | 2.2× | $228B → $491B |
| **INCY** | −3.0% | 0.8× | $5.8B → $4.7B |

Sandisk at ~$95B of revenue in 2033 is **larger than Micron is today** — the row above it.
That is the actual claim in the price.

## 3 · Comparing two companies — the order that works

1. **Gate first.** One of them negative on ROIC−WACC? Stop. It isn't a valuation comparison.
2. **Never compare Req g levels across different WACCs.** A 1pp discount-rate error moves
   Req g ~7.7pp. Compare the *differences* instead: **Hurdle** (demand vs its own record),
   **Re-rate** (demand vs its own multiple), and **Perp g against the universal 4% bar**.
3. **Discount by ③.** FDep ⚠ or a β badge → the demand columns are directional, not precise.
4. **Check the cash.** Accruals + OCF/EBITDA. The model's input is free cash flow; if profit
   isn't converting, the input is wrong before the maths starts.
5. **Ask what breaks it.** Goodwill only matters *given* ROIC−WACC. DIO only matters *into*
   slowing orders. A red CoD badge means credit disagrees — credit reprices first.

**Pairs, never singles:** Goodwill × ROIC−WACC · Accruals × DSO · Capex% × Asset T ·
Re-rate × ROIC−WACC · Capex % × Asset T · Perp g × WACC.
(SBC/Rev × FCF−SBC Yld was the third pair — both columns were removed 2026-08-31, blank on every row until `SEC_CONTACT` is set.)

The dashed-underlined **Exit ×** and **Req g** cells are clickable — they open the
per-name **Expectations panel**, which runs this same model *forwards* on a growth slider
with the break-even marked. That is the fastest way to feel solve A vs solve B.

---

## 4 · Worked read of one screen (2026-08-24)

| | ROIC−WACC | Req g | Hurdle | Perp g | Exit × / now | Re-rate | FDep | WACC | Accruals | OCF/EBITDA | Read |
|---|---|---|---|---|---|---|---|---|---|---|---|
| **INCY** | +70.2 | −11.9% | −38.9 | −19.4% | 2.3 / 11.0 | −8.8 | 73% | 8.5% | −4.7 | 1.02 | Priced low |
| **META** | +13.8 | +21.9% | −5.7 | **+2.5%** | 7.2 / 13.0 | −5.8 | 36% | 10.5% β | −13.8 | 1.19 | Priced low |
| **MU** | +42.3 | +49.4% | — | +11.4% | 13.6 / 15.7 | −2.1 | ⚠27% | 15.6% β | −0.7 | 0.75 | Terminal |
| **NVDA** | +84.6 | +75.0% | +4.3 | +13.8% | 30.3 / 31.0 | −0.7 | ⚠18% | 15.8% β | **+13.1** | 0.76 | Terminal |
| **GOOGL** | +11.7 | +46.7% | +26.5 | +8.8% | 18.8 / 23.1 | −4.2 | ⚠18% | 10.8% | +6.3 | 1.05 | Terminal |
| **NFLX** | +19.0 | +41.3% | +23.7 | +9.4% | 9.0 / 10.5 | −1.4 | ⚠25% | 12.0% β | +2.9 | **0.37** | Terminal |
| **SNDK** | +68.4 | +59.9% | — | +16.6% | 18.8 / 18.2 | **+0.6** | 32% | **19.7%** | −1.1 | 0.93 | Demanding |

Ranked least- to most-demanding, after applying §3:

1. **META** — the only Perp g under the 4% bar (2.5%), a −5.8× de-rating already priced,
   +13.8pp returns, the most cash-backed earnings on the screen (accruals −13.8,
   OCF/EBITDA 1.19) and readable FDep at 36%. Momentum chip says *laggard 13* — the usual
   value/momentum tension, not a contradiction. Risk sits in capex at 39% of revenue.
2. **INCY** — arithmetically the cheapest: the price accepts revenue *shrinking* ~2.9% a
   year for seven years, and FDep 73% means almost none of it is a terminal guess. But
   "price accepts decline" for a pharma with a patent cliff is the market being *right*
   until you show the cliff is milder than −2.9%/yr. That is the whole work on this name.
3. **MU** — Re-rate −2.1× and +42pp returns, but every input is peak-cycle: revenue +167%
   TTM, DIO 141 days of the most price-perishable inventory in semis, FDep ⚠27%.
4. **NVDA** — the best business on the tape (+84.6pp) at a price needing $1.86T of revenue,
   82% of value in the terminal, and accruals +13.1 (highest here). Mechanical during a
   ramp; the warning is accruals staying high *while* growth slows. Watch with DSO 52d.
5. **GOOGL** — Re-rate −4.2× looks friendly until Hurdle: +26.5pp means growth must go
   20% → 47%. Accruals +6.3 alongside.
6. **NFLX** — Hurdle +23.7pp, and OCF/EBITDA **0.37** means content amortisation makes the
   10.5× EV/EBITDA far cheaper-looking than the cash supports. Read it on cash, not EBITDA.
7. **SNDK** — the most demanding row on the screen, and the only **positive Re-rate**:
   it must grow revenue 5.3× *and* be worth a higher multiple in seven years than today.

---

## 5 · The SNDK example in full — both solves, same price

Enterprise value $229B. Revenue $20.2B, free cash flow $11.5B (a 56.8% FCF margin — a
cycle-peak number), EBITDA $12.6B, WACC 19.7%.

**Solve A — Req g 59.9%** (terminal pinned at 4%). The path is 59.9% *fading linearly* to
4%, not 59.9% every year:

| yr | growth | revenue | FCF margin | FCF | PV @19.7% |
|---|---|---|---|---|---|
| 1 | 51.9% | 30,752 | 55.6% | 17,100 | 15,629 |
| 2 | 43.9% | 44,250 | 54.4% | 24,092 | 18,397 |
| 3 | 35.9% | 60,143 | 53.3% | 32,048 | 20,444 |
| 4 | 27.9% | 76,946 | 52.1% | 40,109 | 21,375 |
| 5 | 20.0% | 92,303 | 51.0% | 47,043 | 20,945 |
| 6 | 12.0% | 103,360 | 49.8% | 51,479 | 19,148 |
| 7 | 4.0% | **107,495** | 48.6% | **52,291** | 16,249 |

Explicit PV $132B + a 4%-forever terminal ≈ the $229B price. **Revenue 5.3×, FCF 4.6×.**

**Solve B — Perp g 16.6%** (growth pinned at its own record). Its TTM print of +175% is a
spin-off/upcycle artefact, so the engine caps the start at 25%, fading to 4%: revenue
2.33× to $47.2B by year 7. Those seven years are worth only **$72B — 32% of the price.**
The remaining $505B terminal requires **16.6% growth forever** to exist.

Same $229B, two descriptions. **Not 59.9% and then 16.6%.**

**The honest caveat: most of the severity is the discount rate.** SNDK's 19.7% WACC comes
from a 5-year beta of **5.19, clipped to the model's 3.0 ceiling**. Hold everything else:

| WACC | Req g | rev in 7y | Perp g |
|---|---|---|---|
| 19.7% (live) | 59.9% | 5.3× | 16.6% |
| 15.8% (= NVDA's) | 44.9% | 3.8× | 11.0% |
| 12.0% | 27.1% | 2.5× | 4.7% |

At a normal-tech discount rate SNDK is demanding but ordinary. **Rank on these columns,
never quote them to two decimals** — the stated precision on Req g is ±8pp.

---

## What this tab still cannot do

None of these columns has been validated against forward returns. It is a snapshot of what
the price believes, not evidence about what happens next. Point-in-time history has been
accumulating since 2026-08-22.
