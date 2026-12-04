# Fundamentals Expansion — Assessment
**Date:** 2026-08-21 · **Status:** assessment only, nothing built · **Scope:** what to add to markets.digantdc.com

---

## Verdict up front

1. **Your Step 1 screener matrix already exists and is live on the Rotation tab.** ROIC, net-debt/EBITDA
   and revenue acceleration are all in `fundamentals.json` for 3,499 US names, each with a
   within-sector percentile. Nothing to build — this is a *filter preset*, not a data project.
2. **The feed was never broken** — a transient TradingView throttle during probing made it look that
   way. But it exposed a real latent bug, now fixed: a throttle landing on the nightly run would
   silently overwrite good data with an empty file. See §0.
3. **Step 2 is only half missing.** Re-probed on a healthy API: TradingView *does* serve total debt,
   operating cash flow, total assets, equity, capex, ROA, goodwill and 5-year beta. It does **not**
   serve interest expense, DSO/DIO, or SBC — those three need SEC XBRL. See §3.
4. **Do not add a DCF fair-value column.** Add a *reverse* DCF (market-implied growth) instead.
   Reasoning below — this is the one place your plan should change.
5. **Build the 3–5yr financial history.** Not for display — for backtesting. It is the only way any of
   this becomes trustworthy, and it costs ~0 tokens because no model reads it.

---

## 0. The "breakage" — what it actually was, and the real bug underneath

**Not broken.** `fetch_us_fundamentals.py` → `scan()` runs clean: 6,717 rows in 3.5s, 3,497 names
written, ROIC/ROE coverage 94%. Data refreshed 2026-08-21 13:47 UTC.

What happened: ~12 rapid probe calls tripped a TradingView rate limit. Its throttle response is
**HTTP 200 carrying an empty `data` array and nulls in every fundamental column** — never an error
status. Diagnosis during that window looked like a targeted removal of `market_cap_basic`; it was a
timing artifact. It cleared on its own after several minutes.

### The real bug (found by accident, verified by simulation, now fixed)

The throttle signature defeated both existing safeguards:

- `scan()`'s 3-attempt retry only catches **exceptions**. A throttled reply is a *successful*
  response, so it sailed straight through and returned an empty DataFrame.
- `main()` then wrote `{"n":0,"rows":{}}` over a good 2.9MB file **and exited 0**. Simulated and
  confirmed: the file is destroyed, the tab goes blank, and nothing in the cron log says why.

Fixed with two guards:

| Guard | Behaviour |
|---|---|
| `MIN_SCAN_ROWS = 3000` inside the retry loop | A short response is raised into the retry path; backoff widened 3s → 15/30/45s, since a throttle outlasts 3s. 4 attempts. |
| `MIN_KEEP_FRAC = 0.5` before the write | Compares against the `n` in the file on disk; aborts with a `SystemExit` rather than overwriting. Also catches a partial tape that clears the row floor but loses the join. |

Both verified against the live file — empty scan and 400-row degraded scan each blocked, file intact
at 2,912,568 bytes; a normal run still writes and exits 0.

**Still exposed:** `fetch_us_universe.py`, `fetch_intl_universe.py`, `fetch_indices.py` and
`fetch_extras.py` all hit the same scanner with zero guards and write files — `universe.csv` is
load-bearing for every join in the pipeline. Not yet patched.

## 1. Your three-step funnel, priced honestly

Your diagram is structurally right. What it is missing is a *cost model* — the three steps have wildly
different costs, and that should drive where each metric lives.

| Tier | What | Mechanism | Marginal cost | Coverage |
|---|---|---|---|---|
| **1. Screen** | ROIC, ND/EBITDA, rev accel | TradingView scanner, 1 call | ~0 | 3,499 US · **already built** |
| **2. Quality check** | DSO/DIO, SBC, accruals, ROIC−WACC | SEC XBRL `frames` API | ~50 HTTP calls total | US only (3,615 of 8,315) |
| **3. Qualitative** | Customer concentration, moat, regulatory | LLM reads 10-K | **~30–60k tokens per company** | on-demand only |

The rule that falls out: **Tier 3 must never be a universe-wide column.** At 3,500 names it is a
six-figure token bill to produce a field you will read for eight of them. It belongs behind a
"deep-dive this ticker" action on your shortlist. Tiers 1 and 2 are effectively free and belong on
every row.

---

## 2. Step 1 — already done

Live in `fundamentals.json`, rendered by `web/app.js`:

| Your requirement | Field | Coverage | Notes |
|---|---|---|---|
| High ROIC (>15%) | `roic` + `roic_p` | 71.7% | `ret_p` falls back to ROE for banks/REITs |
| Low ND/EBITDA (<2.0x) | `nd_ebitda` | 56.5% | derived — TV serves no such field |
| Positive revenue acceleration | `rev_accel` | 88.3% | TTM growth − last-FY growth |

Plus composites you may not be using: `q_score` (quality), `v_score` (value), `g_score` (growth),
`qv_score` (Greenblatt: quality × cheapness), `garp`, and `f_score` (0–6 Piotroski-style checklist,
87% covered).

**One design point worth internalising:** every metric ships as raw value *and* within-sector
percentile, oriented so 100 = most attractive. Your hard thresholds (>15%, <2.0x) are the weaker way
to use this file. A 15% ROIC is mediocre for software and exceptional for a utility. `roic_p > 80`
is the same idea, sector-adjusted, and it never returns an empty screen in a beaten-down sector.

**Recommendation:** ship your matrix as a one-click preset on the Rotation tab —
`roic_p ≥ 75 AND nd_ebitda ≤ 2.0 AND rev_accel > 0` — rather than adding columns. Half a day, not a project.

---

## 3. Step 2 — the real gap

Re-probed on a healthy API against the 25 largest US names (the first probe ran inside the throttle
window and its conclusions were wrong — see §0).

**Available from TradingView today, free, and not currently pulled:**

| Field | Populated | Unlocks |
|---|---|---|
| `total_debt` / `total_debt_fq` | 25/25 | denominator for cost of debt |
| `cash_f_operating_activities_ttm` | 24/25 | **accruals ratio**, SBC %, cash conversion |
| `total_assets` | 25/25 | **accruals ratio**, goodwill % |
| `total_equity_fq` | 25/25 | leverage on a book basis |
| `capital_expenditures_ttm` | 24/25 | capex intensity vs history |
| `return_on_assets` | 24/25 | returns where ROIC is null |
| `goodwill` | 24/25 | acquisition-driven earnings flag |
| `beta_5_year` | 22/25 | **better WACC input** than the `beta_1_year` in use now |
| `asset_turnover_current` | 24/25 | capital efficiency |

The headline consequence: **the accruals ratio — the single highest-value metric on this page — is
computable from TradingView alone, today.** `(net_income_ttm − cash_f_operating_activities_ttm) ÷
total_assets`. All three inputs confirmed present. No SEC dependency, no new data source.

**Genuinely absent, confirmed on a healthy API — these need SEC XBRL:**
`interest_expense_*` (all variants), `days_sales_outstanding`, `days_inventory`, `days_payable`,
`cash_conversion_cycle`, `accounts_receivables_net_current_fq`, `total_inventory_fq`,
`stock_based_compensation_ttm`, `altman_z_score`, `piotroski_f_score`.

### The right source: SEC XBRL `frames`, not `companyfacts`

The obvious approach — one `companyfacts` call per company — is 3,615 calls at a 10 req/s limit.
The `frames` endpoint inverts it: **one fact, all filers, one call.**

```
https://data.sec.gov/api/xbrl/frames/us-gaap/ShareBasedCompensation/USD/CY2026Q1.json
```

~8 concepts × 6 quarters ≈ **50 calls for the entire US tape.** Free, official, no API key, no
usage billing (satisfies the no-usage-billed-data rule). Requires a declared `User-Agent`.

| Metric | XBRL concepts | Why it earns a column |
|---|---|---|
| **DSO** | `AccountsReceivableNetCurrent` ÷ revenue × 91 | Receivables outrunning revenue = revenue recognised before cash. Classic pre-blowup tell. |
| **DIO** | `InventoryNet` ÷ COGS × 91 | Your semi names (WOLF, AMAT, ADTN) live and die on this. Rising DIO into falling orders = writedown coming. |
| **SBC % of OCF** | `ShareBasedCompensation` ÷ `NetCashProvidedByUsedInOperatingActivities` | Your AI universe is the worst offender. >30% means "FCF" is largely paid in shares. |
| **Net dilution** | `WeightedAverageNumberOfDilutedSharesOutstanding` y/y | **Better than SBC alone.** SBC net of buybacks is what actually reaches you. |
| **Accruals ratio** | (`NetIncomeLoss` − OCF) ÷ `Assets` | **Highest-value item here.** Sloan's accrual anomaly is the most replicated fundamental effect in the literature. Nearly free once you hold NI, OCF, assets. |
| **Interest coverage** | `OperatingIncomeLoss` ÷ `InterestExpense` | Distress screen; ND/EBITDA misses fixed-charge stress. |
| **Effective cost of debt** | `InterestExpense` ÷ avg `DebtLongtermAndShorttermCombinedAmount` | Your cost-of-debt thesis — see §5. |

**Coverage caveat, stated plainly:** SEC covers the US only. That is 3,615 of 8,315 symbols. Japan
(1,439), HK (957), Taiwan (748), Korea (536), India (524) have no equivalent single-call source —
India would need NSE/BSE XBRL, the rest are per-exchange. **Tier 2 should ship US-only and say so
in the tab**, rather than showing a column that is blank for 57% of the universe.

---

## 4. Step 3 — correct, but never a column

Customer concentration is the item worth having. Two routes:

- **XBRL** `ConcentrationRiskPercentage1` exists but is sparsely and inconsistently tagged. Not
  reliable enough for a screen.
- **Text** — 10-K "Concentration of Credit Risk" note and Item 1A. Reliable, but needs a model to
  read the filing. ~30–60k tokens per company.

So: **on-demand, shortlist only.** A button on a row, not a nightly job. Same for moat and
regulatory risk — those are judgments, and a judgment auto-generated for 3,500 names is noise with
a confident tone.

---

## 5. DCF, WACC and cost of capital — where your reasoning is right, and the one correction

### Your cost-of-debt insight is the strongest idea in your message
> *"if cost of debt for one company is 10% while for another it's 5% in the same sector, bond issuers
> demand higher return due to higher risk or poor credit quality"*

Correct, and it is genuinely useful because **it is an outside opinion.** Every other metric on the
dashboard is your read of the company. Cost of debt is the *credit market's* read — a different set
of participants, with better information about downside, pricing the same company. When the equity
tape is euphoric and the credit tape is demanding 10%, the credit tape is usually right.

#### Concrete build spec

**Formula:** `effective cost of debt = interest expense (TTM) ÷ average total debt`

| Input | Source | Status |
|---|---|---|
| Total debt | TradingView `total_debt` | ✅ available, 25/25 populated |
| Interest expense | SEC XBRL `InterestExpense` / `InterestExpenseDebt` | ❌ not in TV — **this is the blocker** |

So cost of debt is a **Tier 2 (SEC) item**, not a free TradingView one. TV supplies the denominator
and nothing else. One `frames` call per quarter covers the whole US tape.

**Four caveats that must be built in, or the column misleads:**

1. **It is the cost of *existing* debt, not new debt.** A company that issued at 3% in 2021 still
   prints 3% while its marginal cost is 9%. Backward-looking by construction.
2. **Mask Financials.** For a bank, interest expense *is* cost of goods sold. The ratio is not a
   credit signal there — mask it exactly as `ev_s` and `nd_ebitda` already are.
3. **Floor the debt balance.** A company with $8M of debt produces a wild ratio off rounding.
   Require `total_debt` above ~1% of assets before computing.
4. **Meaningless for net-cash names.** Much of the AI cohort (NVDA net debt −$67.8bn) has trivial
   debt. Expect the column to be blank or uninformative for exactly the names you follow most.

**How to read it:** within-sector percentile, cross-referenced against equity sentiment. The signal
is the *divergence* — credit demanding 10% while the equity tape is euphoric means two markets
disagree about the same balance sheet, and credit has the better downside information. That
divergence is the column's whole reason to exist; the level on its own tells you little.

#### Marginal cost of debt — the "latest raise and what it cost" column

This is the fix for caveat 1, and it is buildable. Tested against SEC data 2026-08-22.

**The actual coupon is NOT obtainable at scale.** `DebtInstrumentInterestRateStatedPercentage` is a
*dimensioned* fact — tagged per instrument under a `DebtInstrumentAxis` member. Consequences,
measured not assumed:

| Route | Result |
|---|---|
| `companyconcept` API (per company) | **404** — the API serves undimensioned facts only |
| `frames` API (all filers) | 76 filers |
| DERA bulk quarterly `num.txt` (has a `segments` column) | 1,157 rows, but only **70 of 5,319 filings = 1.3%** |

The bulk file *does* carry it properly when present — e.g.
`DebtInstrument=FourPointFivePercentSeniorNotes → 0.0450`, dated. It is simply too rare to be a
column. Reading it from 8-K/424B prospectus text would work but is per-company LLM parsing, so it
belongs in Tier 3, on-demand, not in a nightly job.

**What IS obtainable, with good coverage, is the marginal rate — derived:**

```
marginal cost of new debt  ≈  Δ(annualised interest expense)  ÷  Δ(debt balance)
```

| Input | Concept | Coverage |
|---|---|---|
| Interest expense, quarterly | `InterestExpenseDebt` | good via `companyconcept` |
| Debt balance | `LongTermDebt` | good |
| Did they raise, and how much | `ProceedsFromIssuanceOfLongTermDebt` | **890 filers** via `frames` — one call |

**Validated against a known answer.** META's own WACC sheet states a 5.75% weighted-average coupon
on its April-2026 $25bn issue. Rebuilding that from SEC data alone:

| | Value | Error vs the true 5.75% |
|---|---|---|
| Effective (accounting) cost of debt | 4.24% | **1.51pp off** |
| **Derived marginal cost** | **5.23%** | **0.52pp off** |
| Spread, new money over legacy book | **+99bp** | — |

The derived marginal rate lands **3× closer** to the real coupon than the accounting rate does. It
also reads correctly in direction and magnitude: META is paying about a point more for new money
than its legacy book suggests, because the older debt was issued in the cheap-rate era.

**The three-column set to build:**

1. `debt_raised_ltm` — from `ProceedsFromIssuanceOfLongTermDebt`. Who tapped the market, and for how much.
2. `cost_of_debt_marginal` — Δinterest ÷ Δdebt. What the market charged them.
3. `cost_of_debt_spread` — marginal minus effective. **The actual signal:** how much more the market
   demands today than the company has historically paid.

Read column 3 as a within-sector percentile. A name raising size at a widening spread while its
equity is being re-rated upward is two markets disagreeing — and credit is the better-informed side
on downside.

**Known weakness, stated plainly:** the derivation needs a debt balance from the comparable
year-ago date, which is not always filed. The META figure above interpolated mid-2025 debt from the
two surrounding year-ends, and that interpolation is most of the 0.52pp error. Where the year-ago
balance is missing, the column should be null rather than interpolated — better blank than
confidently wrong. Expect real coverage below the 890-filer ceiling once that rule is enforced.

**Possible upgrade, not verified:** live bond yields (FINRA TRACE or credit-spread data) would give
a true marginal rate with no derivation at all. I have not checked access terms or whether it is
free — worth a separate look before committing.

### Fair value: yes it helps — but not the way you described

> *"I want to find stocks with higher fair value than current price and invest"*

This is the standard idea and it works poorly as a *screen*, for one reason: **DCF output is
dominated by inputs, so ranking 3,500 auto-generated DCFs ranks your assumption generator, not the
companies.** Your own META model shows the mechanics — terminal value is the majority of enterprise
value, so terminal growth and WACC drive the answer, and both are assumptions. Table 1 in that file
spans a ±2% WACC / ±1% terminal-g box; the corner-to-corner spread on a name like META is
comfortably 2–3×. A screen that says "sorted by upside" is really "sorted by which names my script
assumed the most growth for."

It works *superbly* for a single name you already care about, where you set the assumptions
deliberately and defend them. That is exactly what the DCF skill is for. Keep using it that way.

### The variant that does work universe-wide: reverse DCF

Flip it. Instead of *"what is it worth"*, ask *"what does today's price already assume?"* Price
becomes an input, and the output is an expectation you can check against reality.

**Your META model already does this** — Section 8, "REVERSE DCF... what does today's price
require?", producing a required exit multiple and a required perpetuity growth rate. That section is
more valuable than the fair-value section above it, and it is the one that generalises.

Worked example, the way it would read as a column:

> **AMAT** — at today's EV and an 9.5% WACC, the price implies **11% FCF growth for 10 years**.
> AMAT has delivered **6%** over the last 5 years. → *implied growth is 1.8× delivered growth.*

Now compare that across the sector. The ranking is of **how much the market is asking each company
to beat its own track record by** — assumption-light, monotone, comparable, and it directly answers
"is this priced for perfection". This is what I would build instead of a fair-value column.

### Your sensitivity-toggle instinct: confirmed, and you already have it

A WACC × terminal-growth toggle is exactly right, and it is the standard institutional presentation.
Your META file already ships it — Table 1, 5×5, odd dimensions, base case in the shaded centre cell,
every cell a full DCF recalculation. Nothing to fix.

For the *dashboard*, though, an interactive DCF per name across 3,500 companies is not meaningful
(see above). The right split:
- **Dashboard** → reverse-DCF implied-growth column, universe-wide.
- **DCF skill** → full model with sensitivity toggles, on-demand, for shortlisted names.

### One honest note on relevance to how you actually trade

DCF fair value speaks to your **stock sleeve** (WOLF, SOFI, ADTN, HLIT, NOK) on a multi-quarter
horizon. It has essentially no bearing on the far-OTM call sleeve — a name being 40% undervalued on
a 7-year DCF does not move a September expiry. Worth keeping the two lenses separate so a bullish
DCF doesn't leak into an options sizing decision.

---

## 6. Other metrics worth adding, ranked

**Tier A — add these**

| Metric | Source | Rationale |
|---|---|---|
| Accruals ratio | SEC | Best-validated fundamental anomaly available to you. |
| Net share count Δ y/y | SEC | True dilution. SBC gross overstates; net of buybacks is what you bear. |
| DIO + DSO | SEC | Highest-value pair for your semiconductor concentration. |
| Gross margin Δ (TTM vs FY) | TV | You have `opm_delta`; gross is the cleaner pricing-power read, unmixed with opex discipline. |
| Reverse-DCF implied growth | derived | §5. The single best addition on this page. |
| Effective cost of debt + sector percentile | SEC | Your insight; outside opinion. |

**Tier B — only if Tier A proves out**

Capex intensity vs 5yr average (AI-capex cycle; META is at 54% of revenue), OCF/EBITDA, goodwill %
of assets, R&D capitalisation flag.

**Tier C — skip**

Altman-Z (built for 1960s manufacturers; misfires on asset-light tech), PEG (already rejected in
your codebase for good reason — unbounded, sign-flips), EV/EBITDA as a standalone (you hold
`ebit_ev`, which is the better-behaved yield form).

---

## 7. "Is 3–5 years of financials per company a waste of tokens?"

**It is not a token question at all** — and that framing is worth correcting because it changes the answer.

Storing 5 years of quarterly financials for 3,615 US names is roughly 20 fields × 20 quarters ×
3,615 ≈ 1.4M cells ≈ **~40MB of parquet**. No language model reads it; the pipeline writes it and
the browser renders it. **Token cost ≈ zero.** Tokens are only spent when a model *interprets* a
company — which is Tier 3, and which stays on-demand.

So the real question is whether the history earns its build time. It does, for one reason your own
code already flags:

> *"SNAPSHOT ONLY: there is no point-in-time fundamentals history behind this, so nothing here can
> be backtested."* — `fetch_us_fundamentals.py`

Every fundamental metric on the dashboard today is an **untested hypothesis.** Given that you
re-validated the entire indicator set in edge-lab and hold a "no measured edge" bar for everything
else, a fundamentals block that cannot be tested is one you should not be trading. History converts
"ROIC > 15% sounds good" into "high-ROIC names in this universe returned X ± Y over Z, t = N".

**Two build rules that matter more than the depth:**
- **Quarterly, not annual.** 5 annual points is 5 observations per name — far too few to measure anything.
  20 quarterly points is a dataset.
- **Stamp the SEC filing date, not the period-end date.** Q4 numbers are not knowable on 31 Dec; they
  are knowable ~60 days later. Backtesting on period-end dates manufactures lookahead bias and will
  make every metric look profitable. `frames` gives you both — use `filed`, not `end`.

**Depth recommendation:** 5 years quarterly for the US. Start by accumulating forward from today
(cheap, one call per quarter, always correct) *and* backfill history in parallel. Do not delay the
forward accumulation waiting on the backfill.

---

## 8. Suggested sequence

| # | Task | Effort | Gate |
|---|---|---|---|
| 0 | **Diagnose the zero-row scanner break** | hours | blocks everything |
| 1 | Ship the Step 1 matrix as a Rotation preset | half day | — |
| 2 | SEC XBRL `frames` loader → 8 concepts, filing-date stamped | 1–2 days | needs #0 for the join |
| 3 | Tier A columns + sector percentiles | 1 day | needs #2 |
| 4 | Reverse-DCF implied-growth column | 1 day | needs #2 (FCF history) |
| 5 | Backfill 5yr quarterly history → backtest Tier A | 2–3 days | the credibility step |
| 6 | On-demand deep-dive (concentration/moat) on shortlist rows | 1 day | after #3 |

Steps 1–4 are additive to the existing Rotation tab. Step 5 is what makes any of it trustworthy.

---

## 9. Reverse DCF: does the implied-terminal-growth test work for every company?

**Tested 2026-08-22 against the live META model and the 3,500-name US universe. Short answer: the
logic is sound, the 3% threshold is roughly right, but it does not work for all companies — and it
degrades hardest on exactly the cohort you follow.**

### Your rule, run on META

At $545.83 the market is paying $1,364bn for the operating business. Backing out what that requires:

| | |
|---|---|
| PV of explicit FY26–32 free cash flow | $127bn |
| Terminal value the price requires | $1,237bn — **91% of enterprise value** |
| Required perpetuity growth | **6.14%** |
| Required exit multiple on FY32E EBITDA | 9.55x |

6.14% > 3%, so your rule says overvalued — and the model's own forward DCF independently agrees
(−36.5% to $346.67). **The rule fires correctly here.**

### Weakness 1 — implied growth is WACC-leveraged about 1.25 : 1

Implied g is not assumption-free. It is what is left after you *fix* WACC, so all the WACC error
lands on it. Recomputed across a plausible WACC band on the same cash-flow stream:

| WACC | Implied g | Implied exit multiple |
|---|---|---|
| 8.94% | 3.59% | 8.37x |
| 9.94% | 4.87% | 8.95x |
| **10.94% (base)** | **6.14%** | **9.55x** |
| 11.94% | 7.39% | 10.19x |
| 12.94% | 8.62% | 10.86x |

A 4pp WACC band produces a **5pp swing in implied g** — wider than the input. So the method does not
remove assumptions, it reduces them from two (growth path *and* WACC) to one (WACC). Real progress,
but a name whose implied g sits near 3% is inside the error bar and cannot be called either way.
META survives this because it is decisively expensive across the entire band, not because the method
is robust.

### Weakness 2 — your EV/EBITDA instinct is the better variable, so lead with it

Over the same WACC band the implied **exit multiple moves ±13%** while implied **g moves ±40%**.
Three times more stable, because g sits inside a `(WACC − g)` denominator that explodes as g
approaches WACC, while the multiple has no such pathology.

**But read it carefully — it is not the free lunch it looks like.** META must exit at 9.55x FY32
EBITDA while trading at 12.71x LTM today. That *looks* undemanding, and contradicts the 6.14% growth
reading. The resolution: FY32 EBITDA is $254bn against roughly $107bn LTM. Requiring a lower multiple
on a vastly larger base is still an enormous terminal value. **The required multiple is conditional on
the projected EBITDA path** — an aggressive forecast makes the required multiple look cheap and hides
the aggression.

So neither variable escapes the explicit forecast. Use both: the multiple as the stable primary
screen, g as the sanity check, and treat a disagreement between them as a signal that the forecast
itself is doing the work.

### Weakness 3 — it is undefined for half the universe

| | Count | Share |
|---|---|---|
| FCF missing | 1,056 | 30% |
| FCF present but ≤ 0 | 741 | 21% |
| **Usable** | **1,699** | **49%** |

### Weakness 4 — the deepest one, and it targets your universe

For META the explicit seven-year forecast contributes **9% of enterprise value**; the terminal
carries 91%. The free cash flow stream is *negative* in FY26 and FY27 (−$38.5bn, −$25.0bn) because
capex runs above 50% of revenue.

When 91% of the answer is terminal, "reverse DCF" reduces to *solve for the terminal number* — a very
thin analytical claim dressed as rigour. The method is most trustworthy for mature, cash-generative,
low-capex businesses and least trustworthy for capex-heavy compounders. **Your AI-bottleneck universe
is the second category.** Any name in a heavy investment phase will systematically screen as
overvalued on this test, because current FCF is depressed by growth spending the terminal has to
justify.

### Verdict and the build that follows

Your reasoning is right; the scope is too broad. Build it as:

1. **Primary column — implied exit multiple** vs the company's own current EV/EBITDA and its sector
   median. Stable, directly comparable to an observable.
2. **Secondary column — implied g minus 3%**, as a continuous spread, not a pass/fail. Ranked within
   sector.
3. **A "forecast dependency" flag** — PV of explicit FCF as a share of EV. Below ~30%, mark the row
   low-confidence. This is the guard that stops META-type names from being read as precise.
4. **Null, never estimate**, for the 51% without positive FCF. Blank beats confidently wrong.
5. **Threshold against nominal GDP (~3–4%), not a hard 3%**, and only if the model is built in
   nominal terms — which it is.

### On adding DCF fair value with the WACC × terminal-growth sensitivity grid

**Yes — but as an on-demand per-company panel, not a universe column.** A 5×5 grid is 25 numbers per
name; it is a detail view by construction and cannot be a column. And a fair value auto-generated for
3,500 names ranks your assumption generator, for the reasons in §5.

The right shape is the one your META file already is: universe screen (Tiers 1–2) → shortlist of
5–20 → full DCF with sensitivity grid, assumptions set deliberately, for those names only. The DCF
skill already produces exactly this artifact, correctly built — odd-dimension grid, base case in the
shaded centre cell, every cell a full recalculation. Nothing to redesign; it just needs to be
reachable from a shortlisted row rather than run ad hoc.


---

## 10. BUILT — ◆ Capital, third face of Sector Rotation (2026-08-22)

`pipeline/fetch_valuation.py` → `web/data/valuation.json` → third toggle beside
▦ Fundamentals. Mutually exclusive with it; choice persisted; lazy-fetched on
first toggle. Hooked into `run_all.sh` and `run_close_refresh.sh`.

**Columns.** Read verdict · Impl × · EV/EBITDA · Δ vs now · Impl g · g Gap ·
FDep · WACC · CoD · CoD New · Spread · Basis · Raised · Accruals · OCF/EBITDA ·
SBC · Goodwill · DSO · DIO · Capex % · ROA · Asset T.

**Sources.** TradingView scanner (current) for the reverse DCF, accruals, capex
intensity, cash conversion. SEC XBRL `frames` (last completed fiscal year) for
cost of debt, DSO, DIO, SBC — 48 calls for the whole US tape, disk-cached since
the figures are annual. Risk-free rate reads `^TNX` from the macro parquet the
pipeline already maintains.

### Validation

Working-capital figures reproduce known values exactly:

| | Computed | Reality |
|---|---|---|
| AAPL DIO | 10d | ~9–11d |
| COST DIO | 32d | ~30–33d |
| KO DIO | 88d | ~85–90d |
| NVDA DIO | 125d | ~100–130d |
| NVDA DSO | 65d | ~53–70d |

**Coverage:** accruals 92% · capex 67% · SBC 56% · OCF/EBITDA 56% · implied
multiple 45% (matches the 49% positive-FCF ceiling) · cost of debt 33% · DSO 41%
· DIO 28% (real absence — most software carries no inventory) · **marginal cost
of debt 4.9%**.

### What is weak, stated plainly

**Marginal cost of debt is the weakest column** — 172 names, and biased. Median
6.81%, range 1.0–25.5%, which is sane for the rate environment, and Verizon's
spurious 29% is gone after the same-concept pairing and the 20%-growth
materiality gate. But META still derives 2.0% against its known 5.75% coupon:
annual interest matched to an average of two year-end balances understates
whenever issuance was mid-year, and the faster the book grew the worse it gets —
backwards for a screen meant to find heavy issuers. 185 rows carry the ⏱ mark.
**Fixing this properly needs quarterly interest and debt, which means per-company
`companyfacts` calls rather than `frames`.** Not attempted here.

**Most "demanding" names are also low-confidence.** 785 rows read `terminal_bet`
against only 91 clean `demanding`, and 1,136 rows sit under the 30% FDep floor.
That is the §9 finding showing up in the data rather than a bug: on capex-heavy
names the explicit period carries little of enterprise value, so the implied
figures are largely a statement about the terminal assumption. The ⚠ mark says so
on every affected row.

**Nothing here is backtested,** for the same reason as the fundamentals face —
no point-in-time history behind the source.

### Not done

Throttle guards still absent from `fetch_us_universe.py`, `fetch_intl_universe.py`,
`fetch_indices.py`, `fetch_extras.py`. No capital-specific sector leaderboard —
the ◆ Capital face currently shows the momentum leaderboard above the table.

---

## 11. Throttle guards — final state (2026-08-22)

| File | Status | Why |
|---|---|---|
| `fetch_us_fundamentals.py` | **guarded** | row floor 3000 + 50% baseline check |
| `fetch_valuation.py` | **guarded** | same pattern |
| `fetch_us_universe.py` | **guarded now** | per-call floors (2000 stocks / 100 ADR) + baseline check before `merge_universe`, `patch_indices`, `patch_tv_map` |
| `fetch_intl_universe.py` | **guarded now** | per-market floors (Japan 800, HK 400, Taiwan 300, Korea/India 250, Canada 200) + baseline check, skipped on an explicit `--markets` subset |
| `fetch_indices.py` | already safe | `MIN_COUNT` per index, falls back to the previous constituent list |
| `fetch_extras.py` | **needs none** | never calls the scanner — reads the existing parquet/CSV and appends via yfinance, so a failure adds nothing rather than destroying anything |

Verified: throttled scan retries 4× at 15/30/45s then raises; a 50-name degraded
run aborts with `us_scan.json` intact at 1,046,150 bytes and `asia_scan.json` at
1,000,965; real dry-runs still return 3,496 US and 4,063 international names with
no false positive.

---

## 12. Accuracy audit of every ◆ Capital metric

**Method.** Three independent checks: (a) recompute each derived metric from the
raw scanner payload and compare to the shipped file; (b) recompute each
SEC-derived metric from the raw frames cache; (c) feed the reverse-DCF function
the reference META model's own cash-flow stream and see whether it reproduces
that model's published answers.

### Result: 2 real bugs found and fixed, 0 remaining arithmetic errors

**Bug 1 — EBITDA grew on the wrong path (material, in the primary column).**
Free cash flow was grown on a fading path while year-7 EBITDA was grown at a
constant starting rate. At a 20% starter that overstated terminal EBITDA by 82%
and **understated the implied exit multiple — the primary column — by about 45%**.
Both now travel the same cumulative fade. NewMarket moved from 18.1× to 14.7×
against a current 14.0×, which is the difference between "the price demands a
30% re-rating" and "the price demands roughly today's multiple".

**Bug 2 — terminal discounted one period too far.** The terminal was discounted
at 7.0 while explicit flows used the mid-year convention (6.5). On the reference
model that moved the required exit multiple from 9.55× to 10.06× — a 5% error
against the benchmark. Now 6.5, matching the reference.

**Reverse-DCF mechanism validated.** Fed the META model's own FCF stream, WACC
and enterprise value, the function reproduces its **required exit multiple
exactly (9.55× vs 9.55×)** and its implied perpetuity growth to within 0.14pp
(6.00% vs 6.14%). The math is right; where the live column differs from the
hand-built model it is the FCF *path convention* differing, not the engine.

**Arithmetic clean.** 105 independent recomputations across 15 names covering
accruals, capex intensity, goodwill %, OCF/EBITDA, EV/EBITDA, Δ vs now, g Gap and
spread — **0 mismatches**. 24 SEC-derived recomputations (DSO, DIO, SBC) across 10
names — **0 mismatches**.

**Two masks added.** `accruals` and `dso` are now nulled for Financials and Real
Estate, for the same reason `fcf_conv` already was: a bank's operating cash flow
is dominated by loan origination and repayment, and its receivables are not trade
receivables. Accruals coverage drops 92% → 71%, correctly.

### Confidence by metric

| Trust | Metrics | Basis |
|---|---|---|
| **High** | DSO, DIO, SBC, accruals, OCF/EBITDA, capex %, goodwill %, ROA, asset turnover, EV/EBITDA | recomputed to the decimal; DIO/DSO also match published reality (AAPL 10d, COST 32d, KO 88d, NVDA 125d/65d) |
| **Medium** | Impl ×, Δ vs now, FDep, Impl g, g Gap, WACC | engine validated against the reference model, but every output depends on a *stated convention* for the cash-flow path and on CAPM inputs (5-yr beta, 5.0% ERP). Directionally sound, not precise. Read FDep first |
| **Low** | CoD, CoD New, Spread | arithmetic verified, but structurally biased low for mid-year issuers — META derives 2.5% against a known 5.75% coupon. 172 names for the marginal rate. ⏱ marks the worst-affected rows |

The cost-of-debt bias is not fixable with annual data: it needs quarterly interest
and debt, which means per-company `companyfacts` calls instead of `frames`.
