# The reverse DCF, step by step

What the ◆ Capital tab actually computes, in order, with two names carried the whole way
through. Live inputs, 2026-08-25. Every number here was re-derived from the raw inputs and
matches the shipped `valuation.json`.

---

## The idea in one line

A **normal DCF** guesses the future and produces a value: *"I think it grows 15%, so it's
worth $180."* You then compare that to the price and argue about whose guess is better.

A **reverse DCF** refuses to guess. It takes **the price as given** and solves backwards
for the assumption that would make the price correct: *"at $214bn, revenue has to compound
25.5% a year for seven years."* Nobody's opinion enters. The output is not a valuation —
it is **a description of what the market already believes**, converted into a claim about
the business that you can check against evidence.

That is the whole tab. Every column is that one sentence expressed a different way.

---

## How it actually runs — it is a DCF in a loop

The most common misreading is that a reverse DCF is a *different calculation* from a DCF,
or that it borrows a present value some earlier DCF worked out. Neither is true. **The
reverse DCF contains an ordinary forward DCF and runs it over and over.** Same code — the
two directions share one function on purpose so they cannot drift apart.

**The analogy.** A mortgage calculator normally runs forwards: loan + rate + term →
monthly payment. Now suppose you know you can afford $2,000 a month and want the house
price that supports it. You do not build a second calculator — you use the same one and
try prices until the payment lands on $2,000. That is the whole trick. The DCF is the
calculator; the share price is the payment you are matching.

```
        ┌─────────────────────────────────────────────┐
        │  guess a growth rate                        │
        └──────────────────┬──────────────────────────┘
                           ↓
        ┌─────────────────────────────────────────────┐
        │  RUN THE FORWARD DCF  (the ordinary kind)   │
        │   · grow revenue on the fade schedule       │
        │   · fade the cash-flow margin               │
        │   · discount 7 years back at WACC   → PV    │
        │   · add a terminal value            → PV    │
        │                        total = a valuation  │
        └──────────────────┬──────────────────────────┘
                           ↓
        ┌─────────────────────────────────────────────┐
        │  compare that valuation to TODAY'S PRICE    │
        │     too low  → guess higher                 │
        │     too high → guess lower                  │
        │     equal    → STOP. that guess is Req g    │
        └─────────────────────────────────────────────┘
                     ↑                    │
                     └────── 48 times ────┘
```

### Solve A — the seven-year PV is a MOVING PART

It is an output of each guess, not an input. Matching SNDK's $214,060m price:

| guess | **PV of the 7 years** | PV of terminal | total | verdict |
|---|---|---|---|---|
| 20.00% | 65,879 | 37,362 | 103,241 | too low → guess higher |
| 30.00% | 79,108 | 48,304 | 127,412 | too low |
| 40.00% | 94,449 | 61,671 | 156,121 | too low |
| 50.00% | 112,169 | 77,855 | 190,024 | too low |
| **56.22%** | **124,516** | **89,531** | **214,048** | **MATCH** |
| 65.00% | 143,846 | 108,372 | 252,219 | too high |
| 80.00% | 182,613 | 147,873 | 330,486 | too high |

The PV column runs 65,879 → 182,613. It is recomputed every single iteration, because the
guess IS the growth rate and the growth rate determines the cash flows. Both halves move
together, and only the matching row's figures are ever reported.

### Solve B — here it really is fixed, and most of the work is subtraction

```
1. Pin growth at the company's own record (SNDK: 175% clipped to 25%)
2. Run the DCF forwards ONCE           → PV of 7 years = 72,245   [frozen]
3. Terminal PV = price − that
                = 214,060 − 72,245     = 141,815   ← plain subtraction
4. Un-discount to year-7 money  ×3.2159 = 456,061
5. NOW one small solve: what growth rate
   makes the terminal formula equal 456,061?      → 16.22%
```

Steps 1–4 involve no guessing at all. Only step 5 needs a solver, and it inverts the
terminal formula alone rather than the whole model. **This is why the two solves give
different-looking answers from one price:** Solve A lets the seven years absorb the
pressure, Solve B forces all of it into the terminal.

### What the dependency actually is

| | |
|---|---|
| Is there a separate DCF whose answer gets borrowed? | **No** |
| Does the reverse DCF contain a DCF? | **Yes — completely. It calls one 48 times** |
| Is the DCF's *valuation* ever shown? | **No. It is discarded every iteration** |

That last row is the design decision. A forward DCF's natural output is "this is worth
$180bn", and the tab never says that. Run across 3,500 names a forward DCF ranks whoever
chose the assumptions, not the companies. So the engine is used purely as **a machine to be
inverted**, and the only thing kept is the guess that made it match the price.

A check on every run feeds the solved growth back through the forward model and confirms it
returns the original price. Last run: **3,158 rows, median error 4.2e-15** — proof the two
directions are one model pointed two ways.

---

## The five inputs it reads off the company

Everything comes from four trailing figures plus the price:

| | SNDK | META |
|---|---|---|
| Revenue (TTM) | $20,248m | $228,247m |
| Free cash flow | $11,494m | $40,976m |
| EBIT | $12,468m | $86,927m |
| EBITDA | $12,617m | $109,660m |
| **Enterprise value** (the price) | **$214,060m** | **$1,445,463m** |

*Enterprise value = market cap + debt − cash: what you'd pay for the whole business
including its debts. It is used rather than market cap because free cash flow is available
to lenders and owners alike.*

---

## Step 1 — WACC, the discount rate

**WACC** (weighted average cost of capital) is the return the business must beat for its
capital to be worth supplying. Cost of equity comes from CAPM — the market's risk-free
rate plus beta times the equity risk premium — blended with the after-tax cost of debt at
market-value weights. Every constant is per market.

| | SNDK | META |
|---|---|---|
| 5-year beta | 5.19, **clipped to the model's 3.0 ceiling** | 1.25 |
| cost of equity | 4.71% + 3.0 × 5.0% = **19.7%** | 4.71% + 1.25 × 5.0% = 10.9% |
| **WACC** | **19.69%** | **10.52%** |

**This single number does more work than anything else on the tab.** A 1pp error moves the
required growth ~7.7pp. SNDK's severity is largely its discount rate, not its business —
at META's 10.5% it would look ordinary.

## Step 2 — the growth path: a fade, not a flat rate

The model never applies one growth rate for seven years. It draws a **straight line** from
a starting intercept down to the terminal bar (4% ≈ long-run nominal GDP), and applies the
seven points on that line:

```
g(year) = intercept + (4% − intercept) × year/7
```

Year 1 has already taken one step down; year 7 sits exactly on the bar. **No year grows at
the intercept** — which is why the Req g column reports what the path *compounds to*.

Why a fade rather than a flat rate: it is what companies actually do. Of companies that had
just grown revenue 25–50% over three years, **93.8% decelerated** over the next four.

## Step 3 — the margin fade (the step nobody expects)

Growing free cash flow at the revenue rate silently assumes capital intensity stays
frozen forever. For a company mid-build-out that is not a forecast, it is a freeze-frame.

So the **free-cash-flow margin fades in step with growth**, toward the margin the business
would run at maturity — NOPAT margin, i.e. operating profit after tax — because once growth
is at the bar, capex only has to cover depreciation and free cash flow converges on NOPAT.

**It is symmetric, and the two examples move in opposite directions:**

| | today's FCF margin | matures toward | direction |
|---|---|---|---|
| **SNDK** | 56.8% | **48.6%** | fades **down** — today's margin is above what it can sustain |
| **META** | 18.0% | **30.1%** | fades **up** — spending 39% of revenue on capex is suppressing it |

Without this, Meta's free cash flow could never recover in the model and the terminal would
have to carry everything. This step alone moved its FDep from 25% to 35%.

## Step 4 — discounting, mid-year

Each year's cash flow is divided by `(1 + WACC)^(year − 0.5)`. The half-year is the
**mid-year convention**: cash arrives through the year, not in a lump on 31 December.

## Step 5 — the terminal value, which must pay for its own growth

Everything past year 7 is one number:

```
Terminal = FCF₇ × (1 + g) × (1 − g/ROIC_T) ÷ (WACC − g)
                              ↑ the reinvestment brake
```

Two pieces deserve attention.

**`1 − g/ROIC_T` — growth is not free.** Compounding at g costs `g ÷ ROIC` of every dollar
of profit, forever, to fund the capital it requires. Without this term the model hands that
cash to the owner *and* spends it.

**`ROIC_T` is not today's return.** Competition erodes excess returns, so terminal ROIC
fades halfway from today's toward WACC (capped at 60%, floored at WACC):

- SNDK: ROIC 88.1% → capped 60% → 19.69 + 0.5 × (60 − 19.69) = **39.8%**
- META: ROIC 24.3% → 10.52 + 0.5 × (24.3 − 10.52) = **17.4%**

**The ceiling this creates matters.** If terminal ROIC only equals WACC, the whole terminal
collapses to NOPAT ÷ WACC *no matter how fast it grows* — because growth at your cost of
capital creates nothing. A price above that ceiling cannot be justified by any growth rate
at all. That is what the **`>WACC`** flag means, and it is the most demanding statement the
tab can make.

## Step 6 — the two inversions

Now there are two unknowns — the growth path and the terminal — and one equation:

```
price  =  PV(seven explicit years)  +  PV(terminal)
```

You cannot solve for both. So the model **pins one and solves for the other, twice.** These
are alternatives, not a sequence: each loads the entire gap onto one assumption. Adding
them together double-counts.

| | pin this | solve for | produces |
|---|---|---|---|
| **Solve A** | terminal at 4% forever | the growth path | **Req g**, **Hurdle** |
| **Solve B** | growth at the company's own record (capped 25%) | the terminal | **Perp g**, **Exit ×**, **Re-rate**, **FDep** |

Neither is closed-form — the margin fade makes value a piecewise polynomial in g — so both
run **bisection**: guess, run the model forwards, compare to the price, halve the interval,
48 times. It is the *same* forward engine both directions, which is why the round-trip
assertion (feed the answer back, get the price) holds to 4e-15.

---

# Worked all the way through

## SNDK — Solve A

Bisection lands on an intercept of **56.22%**, fading to 4%:

| yr | growth | revenue | FCF margin | FCF | PV @19.69% |
|---|---|---|---|---|---|
| 1 | 48.8% | 30,121 | 55.6% | 16,749 | 15,310 |
| 2 | 41.3% | 42,562 | 54.4% | 23,173 | 17,698 |
| 3 | 33.8% | 56,966 | 53.3% | 30,355 | 19,369 |
| 4 | 26.4% | 71,995 | 52.1% | 37,528 | 20,007 |
| 5 | 18.9% | 85,617 | 51.0% | 43,635 | 19,437 |
| 6 | 11.5% | 95,429 | 49.8% | 47,529 | 17,689 |
| 7 | 4.0% | **99,246** | 48.6% | **48,278** | 15,012 |

- explicit PV **124,523**
- terminal at 4%: `48,278 × 1.04 × (1 − 0.04/0.398) ÷ (0.1969 − 0.04)` = **287,942**, discounted ÷1.1969^6.5 = **89,537**
- **124,523 + 89,537 = 214,060 = the price.** ✓

Revenue **×4.90**, so the column reads **25.5% CAGR**. In English: *revenue must go from
$20bn to $99bn by 2033 — bigger than Micron is today — and only then is a plain 4% business.*

## SNDK — Solve B

Its trailing growth is +175% (a spin-off artefact), clipped to the model's 25% cap, fading
to 4% → revenue ×2.329 to $47.2bn, year-7 FCF $22,944m.

- explicit PV **72,245** — only **33.8% of the price**. *That is the FDep column.*
- residual **141,815** must come from the terminal; un-discounted ×3.2159 → **456,061**
- invert the terminal formula for g: `22,944 × (1+g) × (1 − g/0.398) ÷ (0.1969 − g) = 456,061` → **g = 16.22%**. *That is Perp g.*
- terminal EBITDA = 12,617 × 2.329 = 29,391; **Exit × = 456,061 × √1.1969 ÷ 29,391 = 16.98×** against 16.97× today → **Re-rate +0.01×**

**The closing line:** at its own growth and a *normal* 4% terminal, this business is worth
**$114.8bn** against a **$214.1bn** price — **46% less**. The 16.22% is simply the number
that closes that gap.

## META — the same machine, the opposite answer

Solve A lands on an intercept of **22.59%** → revenue ×2.19 → **11.8% CAGR**. Note the FCF
margin climbing 18.0% → 30.1% as the capex build normalises.

Solve B is the striking one. **Both companies get the identical 2.329× revenue path** —
both clipped to the same 25% cap — so the growth assumption is held *exactly equal*:

| | SNDK | META |
|---|---|---|
| revenue path (Solve B) | ×2.329 | ×2.329 |
| explicit PV as % of price (FDep) | 33.8% | 35.1% |
| terminal required | $456,061m | $1,798,797m |
| **Perp g the price demands** | **16.22%** | **2.90%** |
| Exit × vs today | 16.98× vs 16.97× → **+0.01** | 7.40× vs 13.18× → **−5.78** |
| value at a normal 4% terminal | $114.8bn vs $214.1bn → **−46%** | $1,531.7bn vs $1,445.5bn → **+6%** |

Same engine, same growth assumption, and one comes out 46% short of its price while the
other comes out 6% ahead of it. **The difference is entirely price against cash flow** —
which is the point of running it backwards.

---

## Which column comes from which step

| Column | Step | Reads |
|---|---|---|
| **ROIC−WACC** | 1 | Does capital earn more than it costs? The gate before any price question |
| **Req g** | 6A | Required 7-year revenue CAGR, terminal pinned at 4% |
| **Hurdle** | 6A | Req g minus the trailing 5-year CAGR — must it accelerate? |
| **Perp g** | 6B | The rate the terminal demands forever |
| **Exit ×** | 6B | The same terminal as an EV/EBITDA multiple |
| **Re-rate** | 6B | Exit × minus today's multiple |
| **FDep** | 6B | Share of price carried by the seven visible years |
| **WACC** | 1 | The assumption everything rests on |

---

## The guardrails (and why blanks are informative)

| Guard | What it does |
|---|---|
| Bisection bounds [−50%, +150%] | A row finishing on a bound didn't solve, it ran out of room — **nulled**, not reported at the bound |
| Thin WACC spread (< 3pp over the bar) | The perpetuity multiple is enormous and the answer is about that spread, not the business — **⚠ flagged**, not nulled |
| FDep < 30% | The terminal carries nearly everything — **⚠**, read the implied columns as indicative |
| Negative free cash flow | The whole path is a margin applied to revenue — **nulled**. This is ~51% of the tape |
| EBITDA under 5% of revenue, or negative EV | Multiples become noise or flip sign — multiple columns **nulled** |
| `>WACC` | No growth rate justifies the price. Returned as a **flag**, not a blank |
| Financials / Real Estate | Masked entirely — a bank's operating cash flow and receivables mean something different |

## How to read it, in order

1. **ROIC−WACC first.** Below zero, growth destroys value and every price column is
   answering a question that doesn't matter yet.
2. **Pick one solve.** Req g if you can argue about growth; Exit × if you can argue about
   what buyers pay. Never both at once.
3. **Discount by FDep and the β badge.** Under 30%, you are reading a terminal assumption.
4. **Check the cash** (Accruals, OCF/EBITDA). The model's input is free cash flow — if
   profit isn't converting, the input is wrong before the arithmetic starts.
5. **Rank, never quote.** The honest precision on Req g is about ±11pp: beta estimation
   alone carries ~0.27 of error, which is ~1.4pp of cost of equity.

**What it cannot do.** None of it is validated against forward returns. It tells you what
the price believes, not what happens next.
