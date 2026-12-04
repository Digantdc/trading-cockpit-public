# ◆ Capital — DCF, reverse DCF, and where research becomes a number

Assessment only. Nothing has been built, nothing deployed, nothing pushed to
markets.digantdc.com. Written 2026-08-22 against the live `valuation.json`
(3,509 US rows, built 21:02 SGT) and against live probes of the SEC, USAspending
and openFDA endpoints, all run today.

---

## Verdict up front

1. **You already run the reverse DCF.** It is the ◆ Capital face — `Impl ×`,
   `Impl g`, `g Gap`, `FDep`, `WACC`, built by `pipeline/fetch_valuation.py:430`.
   Nothing needs adding to do "Step 1" of the workflow you described.

2. **But it answers a different question than the one in your example.** Your
   text says *"the market requires 10.35% FCF growth."* That is the growth rate
   of the **explicit forecast period**. The tab solves for the **terminal**
   growth rate and the **exit multiple** instead, holding the explicit path
   fixed at the company's own revenue growth. Those are two different
   inversions of the same model, and the one in your example — the one a PM
   actually argues about — **is the one currently missing.** It is the single
   highest-value, lowest-cost addition here: ~60 lines, no new data source,
   works on every row the tab already covers. I built and ran it today; live
   output is in §3.

3. **Yes, run both directions — but the pair is not two opinions.** The forward
   DCF uses identical arithmetic to the reverse DCF with one input swapped. Feed
   it 25% and $1,766.98m comes out deterministically. It is a *units
   conversion* (growth points → dollars of upside), not corroboration. What the
   pair genuinely buys you is **elasticity**: how much value each 1pp of growth
   is worth, which tells you how right you have to be. §2 and §3.

4. **Forward DCF must never be a column.** A forward DCF across 3,509 names
   ranks your assumption generator, not the companies — which is why the file's
   own docstring rejects it. It belongs behind a per-name panel on a shortlist.
   That was already the conclusion in `FUNDAMENTALS_ASSESSMENT.md` §4 for all
   Tier-3 work, and it still holds.

5. **On "how do I turn moat research into a metric" — do not set a growth rate.
   Set the things that produce one.** Sustainable growth is an identity:
   `g = reinvestment rate × ROIC`. And a moat is not a growth rate at all — it
   is a **duration**, the number of years ROIC stays above WACC. Those are two
   different model parameters, and knowing which one your research touches is
   most of the discipline. §5.

6. **Will it help you invest? For understanding, yes. For measured edge, unknown
   — and on your own universe, mostly silent.** Of your 135 US watchlist names,
   84 get a reverse DCF at all and **13 clear the confidence floor**. CRWV,
   NBIS, OKLO, IONQ, RGTI, SMCI, MP, AAOI, AEHR, WOLF and SOFI all return
   nothing, because the model is undefined without positive free cash flow.
   §6 — read it before deciding how much of this to build.

---

## 1. What is already built

`pipeline/fetch_valuation.py` → `web/data/valuation.json`, refreshed on the
06:15 SGT settled-close run.

| | Live count | Share of 3,509 US rows |
|---|---|---|
| Rows with a WACC | 3,424 | 97.6% |
| Rows with a reverse DCF (`implied_g`, `fdep`) | 1,639 | 46.7% |
| Rows with an implied exit multiple (`implied_x`) | 1,456 | 41.5% |
| **Rows clearing the FDep ≥ 30% confidence floor** | **740** | **21.1%** |
| Median WACC | 8.60% | |

The 53% that return nothing are not a bug — 51% of the US tape has missing or
negative free cash flow, and the file nulls those rather than estimating them.
That decision is right and should not be revisited.

**Current inversion, precisely:** hold enterprise value fixed, grow today's FCF
at the company's own TTM revenue growth for 7 years while fading both growth and
FCF margin toward maturity, subtract that present value from EV, and ask what
terminal value the residual demands. Report it as an **exit multiple** (primary)
and a **perpetuity growth rate** (secondary — it sits inside a `WACC − g`
denominator and swings ~3× harder for the same inputs).

---

## 2. The correction to the mental model

Your Step 1 → Step 3 loop implies the two runs are independent checks. They are
not. Written out:

```
reverse DCF :  EV_market , assumptions  ->  g_implied
forward DCF :  g_mine    , assumptions  ->  EV_model
```

Same discount rate, same horizon, same fade, same terminal bar. The only new
information entering the second run is **`g_mine`**. So:

- $1,766.98m is not evidence. It is 25% expressed in dollars.
- If `g_mine = g_implied`, the forward DCF returns today's price **exactly**.
  That is a useful unit test, and worth having as an assertion in the code.
- The whole analytical content of the pitch lives in Step 2. Steps 1 and 3 are
  arithmetic around it.

**What the pair does buy you, which one run alone does not:**

**(a) A denominated gap.** "The gap is 14.65 growth points" cannot be sized.
"+77% to fair value" can. That alone justifies the panel.

**(b) Elasticity — how much you have to be right by.** Your own numbers:

```
EV 1,000  at g = 10.35%
EV 1,766.98 at g = 25.00%
+76.7% of value for +14.65pp of growth  =  5.2% of value per 1pp
```

Read that the other way and it is uncomfortable: you must be right about a
**14.65pp FCF CAGR beat, sustained seven years**, to earn 77%. If your growth
call lands halfway — 17.7% instead of 25% — you get ~38%, before any multiple
compression. A thesis that needs to be *mostly* right to pay is a different
trade from one that pays if you are *directionally* right, and only running both
directions shows you which one you have.

**(c) The break-even.** The most decision-useful single number is not fair value
— it is **the growth rate at which you lose money**, i.e. `g_implied` itself.
Everything above it is your margin of safety measured in growth points. That is
your "is 10.35% an easy hurdle" question, answered as a number instead of a
judgement.

---

## 3. The missing inversion — built and run on live data today

Your example's "10.35%" is a **starting FCF growth rate for the explicit
period**. The tab does not currently produce that number. It is a bisection
solve on the existing engine: find the `g0` at which the forward model returns
today's enterprise value. Monotone in `g0`, so bisection is safe and converges in
~40 iterations, vectorised across all rows in under a second.

Prototype run against the live TradingView scanner, this evening
(`scratchpad/dcf_roundtrip.py`, ~90 lines, reusing the module's own constants):

| | EV $bn | WACC | own rev g | **req g0** | **hurdle** | Impl g (built) | Impl × | EV/EBITDA | FDep |
|---|---|---|---|---|---|---|---|---|---|
| NVDA | 5,128 | 15.8% | 70.7% | **71.8%** | **+1.1pp** | 12.7% | 28.2× | 31.0× | 18% |
| MSFT | 3,640 | 10.1% | 17.8% | **26.5%** | **+8.7pp** | 5.4% | 14.0× | 18.3× | 21% |
| META | 1,422 | 10.6% | 27.7% | **14.9%** | **−12.8pp** | 1.3% | 6.9× | 13.0× | 36% |
| KO | 421 | 6.3% | 7.4% | **−8.0%** | **−15.4pp** | 2.4% | 19.5× | 24.5× | 23% |
| ADTN | 1.1 | 10.2% | 15.8% | **8.4%** | **−7.4pp** | 2.1% | 7.4× | 11.6× | 38% |
| HLIT | 1.3 | 10.8% | −28.1% | **23.8%** | **+51.8pp** | 8.2% | 28.2× | 18.0× | 19% |
| NOK | 55.5 | 10.3% | 13.0% | **25.3%** | **+12.2pp** | 6.0% | 13.4× | 14.7× | 18% |
| WOLF | 2.1 | 11.6% | −12.2% | *undefined* | — | — | — | — | — |
| SOFI | 24.3 | 14.4% | 34.1% | *undefined* | — | — | — | — | — |

Read the `hurdle` column and the tab starts answering the PM question directly:

- **NVDA +1.1pp** — the price requires it to keep compounding at almost exactly
  the rate it just posted, for seven years. Not "priced for perfection" in the
  lazy sense; priced for *continuation*. Whether that is demanding is a judgement
  about the AI capex cycle, which is precisely where your research should go.
- **MSFT +8.7pp** — must accelerate from 17.8% to 26.5%. That is a real hurdle
  and nobody looking at a 18× EV/EBITDA would have guessed it.
- **META −12.8pp** — the price is content with a 13-point deceleration. This is
  the same conclusion the built `Impl ×` reaches (6.9× exit vs 13.0× today), but
  in units you can argue with an analyst about.
- **HLIT +51.8pp** — revenue fell 28% and the price still demands 23.8% growth.
  That is the column earning its keep.
- **WOLF, SOFI** — negative free cash flow. Silent, correctly.

**Two guards this column needs before it ships:**

1. **The KO pathology.** KO's WACC is 6.32% against a 4.00% terminal bar — a
   2.3pp spread, so the terminal multiple is `1/(0.0632−0.04) = 43×` free cash
   flow. At that spread the model says a static Coca-Cola is worth 46% more than
   its price, so it solves to −8% required growth. It is arithmetically correct
   and economically meaningless. **369 of 1,639 reverse-DCF rows (22.5%) sit
   inside a 3pp WACC-minus-terminal spread** and would print the same way. Those
   rows must be flagged (or the answer given as an exit multiple instead), the
   same way `FDep` already flags terminal dominance.
2. **Clamp and mask exactly as the existing function does** — negative FCF,
   non-positive EV, thin EBITDA. The prototype's −1,819% on WOLF is what happens
   without it.

**Cost to ship: one function, ~60 lines, zero new HTTP calls, runs inside the
existing nightly job.** Two new columns (`req g0`, `hurdle`) in the Implied band.

---

## 4. The trap: growth and discount rate are one unknown wearing two hats

Any reverse DCF solves one equation. Price is a function of **both** growth and
the discount rate, so "the market requires 10.35%" always means *"…assuming the
market uses my WACC."*

If the market is discounting at 12% where you use 10%, the "expectation gap" you
found is a **risk-perception gap** dressed as a growth gap — and buying it is
taking the other side of a risk view, not a growth view. Those are different
trades with different failure modes.

This is not a reason to skip the reverse DCF. It is a reason to present the
answer as a **pair**, and there are two cheap ways:

- **Break-even WACC at consensus growth.** Hold growth at the company's own run
  rate and solve for the discount rate the price implies. Same bisection, same
  engine. If it returns 14% on a company you think deserves 9%, the market's
  disagreement is about risk, not growth — and the credit band on the same row
  (`CoD New`, `Spread`) is a live, independent check on that, since lenders price
  risk directly. **This is the strongest cross-check on the tab and it is one
  more solve away.**
- **A 3×3 grid** (g × WACC) in the per-name panel rather than a single number.

The existing design instinct here is already correct — `Impl ×` is primary
precisely *because* it is the least WACC-sensitive output. Keep that ordering.

---

## 5. Step 2 — how research becomes a number instead of a guess

This is the part of your message that matters, and the honest answer is that
"you determine that a tailwind will allow 25% growth" is exactly where most
DCF work quietly turns into astrology. Three rules make it auditable.

### 5.1 Never type a growth rate. Derive it.

```
g  =  reinvestment rate  ×  ROIC
     where reinvestment rate = (capex − D&A + Δ working capital) ÷ NOPAT
```

This converts an opinion into a balance-sheet claim you can check next quarter.
Worked, using your 25%:

| If ROIC is… | …then 25% FCF growth requires reinvesting | Verdict |
|---|---|---|
| 40% (NVDA-class) | 62% of NOPAT | plausible, check capex guidance |
| 20% (good industrial) | **125% of NOPAT** | impossible without raising capital — so the model must also show the dilution or the debt |
| 12% (average) | **208% of NOPAT** | the claim is not a growth claim, it is a financing claim |

Same "25%", three completely different theses, and the test costs no new data —
capex, D&A, NOPAT and ROIC are all already in `valuation.json` and
`fundamentals.json`. **This check should run automatically inside the per-name
panel: whenever you enter a growth rate, the panel prints the reinvestment rate
it implies and colours it red above 100% of NOPAT.** That one behaviour prevents
most bad DCFs.

### 5.2 A moat is a duration, not a growth rate

Pricing power, switching costs and network effects do not primarily make a
company grow faster — they make excess returns **last longer**. In this model
that is the length of the explicit period and the shape of the fade, not `g0`.

Note the tension with work already done: `fetch_valuation.py` tested variable
horizons across the tape and rejected them, because handing META 15 years lifted
its FDep to 0.70 and flipped it from "demanding" to "priced low" purely by
assumption. **That verdict stands for the universe-wide column and should not be
reopened.** The resolution is placement: the horizon stays fixed at 7 years for
every scanner row, and becomes an **explicit, sourced, logged override in the
per-name panel** — where a 15-year advantage period has to be justified by a
contracted backlog, a patent expiry date, a regulated franchise term, and where
the override is written down and scored later. The original objection was that
the model was *told* to assume 15 years with no evidence. Evidence is the fix,
not a different formula.

### 5.3 The evidence ladder — the format every research claim must fit

Five fields. If a claim cannot fill all five, it is not usable in a valuation.

| Field | Example |
|---|---|
| **Claim** | "800V datacenter conversion pulls forward two years of demand" |
| **Numeric anchor** | RPO/backlog +38% y/y; gross margin +6.1pp over 3 years |
| **Source** | 10-Q, XBRL tag, URL, date pulled |
| **Parameter it moves** | `g0` +4pp for 3 years — *not* the terminal, *not* the horizon |
| **Falsifier** | "gross margin flat or down in the next two 10-Qs kills it" |

The falsifier is the field that makes this different from a story. It also makes
the thesis mechanically checkable later, which §6.2 depends on.

### 5.4 Where the anchors actually come from — measured, not assumed

Every source below was probed today. Coverage is the real number returned, not
an estimate. All are free and none are usage-billed, so all pass the standing
data rule.

**Tier A — free, official, whole-tape, can run nightly:**

| Anchor | Source | Coverage probed today | What it evidences |
|---|---|---|---|
| **Gross margin, 3-year trend** | SEC frames `GrossProfit` ÷ `Revenues` | **2,394 filers** (CY2025) | pricing power — the most direct moat proxy that exists in numbers |
| **R&D intensity** | SEC frames `ResearchAndDevelopmentExpense` | **2,278 filers** | reinvestment in the moat |
| **ROIC − WACC, and its trend** | already in `valuation.json` | 3,424 WACC rows | is there a moat at all — no spread, no moat |
| **Reinvestment rate** | capex, D&A, NOPAT already held | tape-wide | the §5.1 check |
| **Contracted future revenue (RPO)** | SEC frames `RevenueRemainingPerformanceObligation` | **602 filers** | "new product cycle" as a booked number, not a narrative |

Demo of the gross-margin anchor, pulled live this evening across a sample of
tracked names (3 SEC calls for the whole tape, not per name):

```
sym      GM23   GM24   GM25   Δ 23→25
MRVL     41.6   41.3   51.0    +9.4      <- mix shift to custom silicon, visible
ADTN     28.8   35.1   38.3    +9.5
CRDO     61.9   64.8   68.0    +6.1
HLIT     45.9   49.2   48.5    +2.6
CRM      75.5   77.2   77.7    +2.2
NVDA     72.7   75.0   71.1    -1.6
AMKR     14.5   14.8   14.0    -0.5      <- no pricing power, structurally
KLIC     48.3   38.1   42.5    -5.8
```

**Caveat found in the same probe, stated rather than hidden:** RPO is unreliable
per-name without a sanity gate — SNDK returned $59.8bn against ~$8bn of revenue
(a dimensional/fiscal-alignment artefact), while MU's $5.0bn is plausible. RPO
needs an RPO-to-revenue cap before it can be shown, and even then it is thin for
semis and hardware, which is most of your universe. Ship it as a per-name check,
not a column.

**Tier B — free, official, per-name, on demand:**

| Anchor | Endpoint | Verified today |
|---|---|---|
| Federal contract awards & obligations | `api.usaspending.gov` POST `/v2/search/spending_by_award/` | ✅ no key — test query returned live Palantir award IDs and dollar amounts |
| FDA clearances / approvals | `api.fda.gov` | ✅ no key |
| Filing text: moat language, customer concentration, guidance | EDGAR full-text search + 10-K Item 1/1A/7, 8-K EX-99.1 | free; needs an LLM read, ~30–60k tokens per company |
| Patents & forward citations | PatentsView → USPTO Open Data Portal | free but **API key now required** (legacy API retired Feb 2025; migrated to data.uspto.gov Mar 2026, 45 calls/min) |
| Product launches, pricing, competitor moves | web + IR sites | on demand |

**Confirmed unusable, so it does not get built:** `ConcentrationRiskPercentage1`
returned **25 filers** today. Customer concentration has to come from filing
text, exactly as the earlier assessment concluded.

### 5.5 The thing that makes this rigorous rather than decorative

Write each thesis to `data/expectations_log.json` — one record per name, in the
§5.3 five-field shape, plus the `g0` you assumed and the date. Then **score your
own growth forecasts forward** the way `picks_log.json` and `paper_trades.json`
already score picks: four, eight and twelve quarters later, compare the FCF
growth you assumed against what the company actually delivered.

After ~30 entries you own something almost nobody has: **a measured calibration
curve for your own Step 2.** If your 25% calls land at 12%, the correct response
is not to stop researching — it is to haircut every future estimate by the
measured bias, which makes every subsequent forward DCF better. This is the same
append-only, never-delete-a-loser discipline the rest of the dashboard already
runs on, applied to forecasts instead of trades. It costs almost nothing and it
is the only part of this proposal that compounds.

---

## 6. Will running both actually help you invest?

### 6.1 On your universe, mostly it will not — and that is the headline

Measured against your 135 US watchlist names:

| | Count | Share |
|---|---|---|
| In `valuation.json` | 128 | 95% |
| Reverse DCF defined | 84 | 62% |
| **Clearing the FDep ≥ 30% confidence floor** | **13** | **10%** |

The 13: ADEA, ADTN, ALB, APTV, CRM, EQT, IBM, INOD, MBLY, META, MITK, NXT, SNDK.

Returning nothing at all: CRWV, NBIS, OKLO, IONQ, RGTI, QBTS, SMCI, MP, AAOI,
AEHR, ACMR, AMKR, CAMT, COHR, IREN, CORZ, NVTS, USAR, TMC, SERV, PONY, AUR,
OUST, HSAI, **WOLF and SOFI** — two of your five positions.

This is structural, not fixable. A DCF requires positive free cash flow, and the
AI-bottleneck cohort you trade is defined by spending ahead of cash. **Any
investment in this workflow is an investment in the mega-cap / profitable-compounder
slice of your list, not the thematic core of it.** That is a legitimate thing to
want — it is where position sizing and holding decisions actually differ from
trading decisions — but it should be a conscious choice, not a surprise after the
build.

### 6.2 It cannot be tested today, and the fix costs nothing — but only if started now

◆ Capital is a **snapshot**. There is no `valuation_history` anywhere in the
repo (checked). So no column on this tab — existing or proposed — can be
validated against forward returns the way Highs & Lows was in edge-lab, and none
of it carries a measured base rate.

**Fix: append each night's rows to `data/valuation_history.parquet`** — symbol,
date, and the dozen numeric fields. A few MB a year in parquet, ~10 lines inside
the existing job. It pays nothing today and everything in twelve months, when
"does a large negative `hurdle` predict anything at 6/12 months?" becomes a
question you can answer instead of argue about. **Every night this is not
running is a night of data that cannot be recovered**, which is why it ranks
second in §7 despite having no immediate payoff.

### 6.3 The horizon problem, specific to how you trade

An expectations gap closes over one to three years, if it closes at all. Your
options work is far-OTM calls with weeks of life. **There is no mechanism by
which a DCF gap pays inside that.** Treat this tab as informing *which names
deserve equity exposure and how large*, and keep entries where they already come
from — Highs & Lows, Swing, the measured vol-regime work. Bolting a valuation
gate onto an options screen would repeat the mistake edge-lab spent months
undoing.

### 6.4 The base rate you are missing, and how to get it for 16 HTTP calls

The load-bearing question in your example is not "what is it worth at 25%" — it
is **"how often does anything actually sustain 25% FCF growth for seven
years?"** You do not have that number, and without it the upside is unpriced.

It is obtainable: SEC frames for `NetCashProvidedByUsedInOperatingActivities`
and capex, annual, CY2018–CY2025 — **two concepts × eight periods = 16 calls for
the entire US tape.** That yields (a) the realised distribution of 7-year FCF
CAGRs, and (b) the transition matrix: of companies growing FCF >25% over three
years, what share kept it up for the next four. That number is the haircut every
Step-2 growth claim should be multiplied by, and it is a one-off afternoon.

This is the most empirically valuable item in the whole document and it is
independent of everything else here.

---

## 7. Build plan, ranked by value per unit of cost

| # | Item | Effort | New data | Why here |
|---|---|---|---|---|
| **1** | `req g0` + `hurdle` columns, with the thin-WACC-spread guard | ~60 lines | none | The inversion your workflow actually needs; works on all 1,639 covered rows |
| **2** | Nightly append to `valuation_history.parquet` | ~10 lines | none | Zero payoff today, only chance to make the tab testable later |
| **3** | FCF-growth persistence base rate, one-off study | half a day | 16 SEC calls | Prices the upside in every forward DCF you will ever run |
| **4** | Per-name **Expectations panel** (private build only): forward DCF, g slider, break-even g, break-even WACC, elasticity per 1pp, live reinvestment-rate check | ~1 day | none | Step 3, correctly placed; §5.1 guard built in |
| **5** | Research anchor block: 3-year gross-margin trend, R&D intensity, reinvestment rate, ROIC−WACC | ~half day | 6 SEC calls/night | Turns "moat" into columns with sourced numbers |
| **6** | `expectations_log.json` + forward scoring of my own growth calls | ~half day | none | The only part that compounds |
| **7** | On-demand deep research per shortlist name (EDGAR text, USAspending, openFDA, patents, web) | per name | free APIs, LLM read | Tier 3 — a button, never a nightly job |

Items 1–3 are the ones I would do regardless. Items 4–6 are worth it only if you
intend to actually use the panel on the ~13 names it can speak to. Item 7 is
on-demand by nature and needs no build at all — I can run it per name today.

**Public-site note:** items 4 and 6 contain your own theses and must be
**private-only**, stripped by `build_public.sh` exactly as Paper Trades already
is. markets.digantdc.com should get items 1, 2 and 5 — which are descriptive
columns — and nothing that reveals a position or a view.

---

## 8. What I need approval on

1. **Scope:** items 1–3 only, or 1–6?
2. **The `hurdle` column's honesty rule:** flag or null the 22.5% of rows inside
   a 3pp WACC-minus-terminal spread? Recommend **flag with a ⚠, matching FDep**,
   rather than null — a KO reading of −8% is informative once you know why.
3. **Deployment:** nothing goes to markets.digantdc.com until you have seen it on
   localhost. The public build ships columns 1, 2, 5 only.
4. **A name to demonstrate item 7 on**, end to end, so you can judge whether the
   qualitative half is worth its token cost before committing to it.
