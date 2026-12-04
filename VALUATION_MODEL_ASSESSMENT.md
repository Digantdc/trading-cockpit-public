# Valuation models by sector — assessment for ◆ Capital

**Date:** 2026-08-23 · **Status:** assessment only, nothing implemented, awaiting approval
**Evidence:** `archive/valmodel-study/` — 25,875 company-years, 8 annual forward-return windows
**Source document:** *Hedge Fund Sector Analysis Valuation Models* (used as the hypothesis list, not the answer)

---

## 1. The verdict in six lines

1. **Three sectors are broken, not one.** Financials is 0% covered, Real Estate is 0%,
   and **Utilities is only 24.7% covered and Health Care 33.4%** — you have been reading
   a sector median for Utilities built from 22 of 89 names.
2. **Banks are fixable and the fix is strong.** P/TBV combined with a 7-year normalised
   P/E ranks banks at **IC +0.246, t 3.41, top-quintile-minus-bottom +12.5pp a year** over
   8 years. That is the best result anywhere in this study, including every sector the
   reverse DCF currently covers.
3. **"Financials" is not one thing.** 40% banks, 20% BDCs and SPACs, 16% insurance,
   13% asset managers, 9% leasing. One model for all 676 is indefensible; the study
   routes them into five groups, and one of those groups gets excluded rather than valued.
4. **The PDF is right about banks and wrong about three other sectors.** Mid-cycle P/E
   for Industrials — its named secondary — measures **IC +0.005, t 0.13**, a coin flip.
   DDM for Consumer Staples is real but only half the story. NAV for Energy is the weakest
   of six candidates tested there.
5. **The best model nobody named is EV/Gross Profit.** Not in the PDF at all. It wins
   Consumer Staples (IC 0.133) and Health Care (0.108), and it is computable on 91-100%
   of every sector.
6. **Keep the reverse DCF where it earns its place** — Industrials, Consumer Discretionary,
   Consumer Staples, Communication Services, Energy. Replace it in Financials, Real Estate,
   Utilities and Health Care, and add a second model beside it elsewhere.

---

## 2. What is actually wrong today

The Capital face runs one model — a reverse DCF — across the whole tape. It is undefined
without positive free cash flow and structurally invalid where borrowing is the business,
so it silently thins out sector by sector:

| Sector | Names | Exit × defined | Median Exit × | Median EV/EBITDA | Median FDep |
|---|---:|---:|---:|---:|---:|
| Financials | 680 | **0.0%** | — | — | — |
| Real Estate | 182 | **0.0%** | — | — | — |
| Utilities | 89 | **24.7%** | 8.15 | 12.94 | 25.6% |
| Health Care | 518 | **33.4%** | 13.13 | 15.04 | 25.4% |
| Information Technology | 545 | 53.6% | 16.76 | 16.89 | 24.1% |
| Materials | 247 | 57.9% | 8.73 | 9.93 | 29.0% |
| Industrials | 528 | 62.9% | 12.22 | 13.03 | 26.5% |
| Energy | 150 | 66.0% | 4.43 | 7.72 | 40.3% |
| Communication Services | 109 | 67.0% | 7.44 | 8.95 | 31.6% |
| Consumer Discretionary | 335 | 67.8% | 10.53 | 11.75 | 28.7% |
| Consumer Staples | 125 | 76.8% | 9.55 | 10.61 | 31.5% |

Two things follow. First, **Utilities is nearly as broken as Financials** — the sector row
you read is a quarter of the sector, and the quarter that survives the FCF test is the
quarter not currently building anything, which is a systematic bias, not random thinning.
Second, where the model does run, **it is largely re-ranking EV/EBITDA**: Exit × correlates
**+0.894** with today's EV/EBITDA across the tape. That is not a criticism of the reverse
DCF — its independent content lives in `Re-rate` and `Hurdle`, which is exactly what the
Capital guide already says — but it does mean that in the backtest, EV/EBITDA is a fair
stand-in for how well the reverse DCF *ranks*, and I use it that way below.

---

## 3. How each model was tested

Anyone can list pros and cons. The question is which model actually sorts a sector's
names, so each candidate was scored on three things, and **any one of them can disqualify
a model**:

| | What it measures | Why it can disqualify |
|---|---|---|
| **Coverage** | share of a sector's company-years where the metric is even *defined* | a model that is null on half a sector cannot be that sector's primary column, however elegant |
| **IC** | mean within-sector-year Spearman rank correlation with forward 12-month total return, plus the **t-stat of the eight yearly ICs** | the t-stat stops one lucky year carrying a model |
| **Q5−Q1** | top-quintile minus bottom-quintile forward return, points per year | the same fact in units you can act on |

**Construction.** One TradingView scanner call returns 20 years of annual EPS, DPS, EBITDA,
FCF, revenue, debt, gross profit and capex for 3,939 US names. SEC XBRL `frames` supplies
year-end book equity, goodwill and intangibles 2015-2025 (needed because TradingView carries
no equity history, and without it no P/TBV or residual-income test is possible). Each company
is scored on 30 June of the year *after* its fiscal year end — a six-month filing lag that
also absorbs fiscal-year labelling offsets — and held for twelve months, with the following
year's declared dividend added back so the yield-heavy sectors are not judged on price alone.
Metrics are all oriented so **higher = more attractive**. The top and bottom 0.5% of forward
returns are clipped.

**Honest limits, stated up front:**

* **Eight windows.** fy2017-2024. That is enough to separate a t of 3.4 from a t of 0.1,
  and not enough to trust a difference between an IC of 0.09 and 0.10.
* **Survivorship.** The universe is names listed *today*. Bankruptcies and takeouts are
  absent, which trims both tails. This biases against deep-value metrics (the cheap names
  that went to zero are missing) and against takeover-driven returns — so if anything the
  P/TBV and normalised-P/E results below are *understated*, not flattered.
* **Enterprise value in the backtest is mcap + debt, no cash netting** (no cash history is
  available). This makes EV-based metrics slightly conservative for cash-rich names. The
  live implementation would use TradingView's proper EV, as the Capital face does now.
* **Two measures had to be proxied.** REIT FFO and energy DACF are non-GAAP and no feed
  carries them, so both are approximated by cash from operations, rebuilt as FCF + capex.
  Neither is exact. **That proxy failing is itself a finding** — see §6.
* **Dividend yield was ranked among payers only.** Zero-filling non-payers roughly halves
  the signal (Utilities IC 0.180 → 0.141; Staples 0.129 → 0.065; Comm Services 0.105 → −0.016).
  Any DDM column must therefore be **blank for non-payers, never zero** — a genuine
  implementation constraint, not a footnote.

---

## 4. The model library — what each one is good and bad at

The PDF's eight, plus three it does not mention that the data says matter.

### From the source document

**DCF / reverse DCF.** The only framework that separates operations from capital structure
and forces an explicit driver. Reverse-run — price in, expectation out — it stops being an
assumption generator and becomes a testable claim, which is why it is the right spine for
the tab. *Fails* on anything without positive free cash flow (51% of the US tape), and
collapses into "solve for the terminal" when the explicit period is a small share of EV.
*Structurally invalid* where debt is raw material rather than financing.

**Dividend Discount (Gordon / multistage).** Grounded in cash actually paid, immune to
accounting noise. *Cannot value a non-payer at all*, is hypersensitive to the (r−g) gap,
and treats a buyback-only company as worthless. Measured here: real in Utilities (t 2.80),
Staples (t 2.78) and Energy, **and it is beaten by the plain dividend yield in every one
of them** — the Gordon growth term subtracts more than it adds.

**Graham revised formula.** Fast, formulaic, carries its own margin of safety. *Designed in
the 1950s for asset-heavy industrials*, overvalues declining businesses on high trailing EPS
and undervalues asset-light ones. Measured: it is the surprise of the study. Best single
metric in **Consumer Discretionary** (IC 0.103, t 2.32) and in **leasing / consumer finance**
(0.172, t 2.27) — both sectors of exactly the type Graham designed it for. Dead in Materials
(−0.044) and Utilities.

**Multiples (relative).** Market-based, instantly communicable, the only family with
near-total coverage. *Cannot tell you a whole sector is mispriced*, and is distorted by
non-GAAP adjustment. Within the family the variants differ far more than the textbooks
suggest — see EV/Gross Profit below.

**Sum-of-the-Parts.** Correct for conglomerates. *Not implementable here*: no segment-level
data feed exists in TradingView or SEC frames for 3,500 names. Excluded on buildability.

**LBO / floor valuation.** Requires a debt-capacity and IRR structure per name. *Not
implementable at tape scale*, and gives a floor rather than a ranking. Excluded.

**NAV (Net Asset Value).** Right when assets mark to market more reliably than operations do.
Approximated here by P/TBV. Measured: **decisive in banks** (IC 0.195) and for BDCs, where NAV
per share *is* book value per share. **Weak in Energy** (0.067, t 0.87), which is where the PDF
puts it as primary — because a real 1P/2P reserve NAV needs reserve reports that no feed carries,
and the book-value stand-in is not the same thing.

**Residual Income / EVA.** Value above the cost of capital; the theoretically correct partner
to book value. Measured: strong in **banks** (0.180, t 2.97) and **Utilities** (0.178, t 2.85)
— the two sectors where book value is a real constraint on earnings. Its formula cousin,
"warranted P/TBV = (ROTCE − g) / (COE − g)", scores 0.101 in banks; the same idea fitted as a
**regression of P/TBV on ROTCE**, scoring the residual, scores **0.190** — nearly double, because
it does not have to assume a cost of equity.

**Real Options.** Correct for a biotech pipeline. *Needs per-programme PTRS data* that does not
exist in any feed here. Excluded on buildability — and §6 shows what to do instead.

### Not in the source document, and they matter

**EV / Gross Profit.** Gross profit is the cleanest line on the income statement — above R&D,
above SBC, above restructuring, above every discretionary choice that makes EBITDA arguable.
Measured: **best in Consumer Staples (0.133, t 2.34) and Health Care (0.108)**, second in
Industrials, and computable on **91-100% of every sector**. The single biggest omission from
the source matrix.

**EV / CFO (cash from operations).** The buildable stand-in for both REIT FFO and energy DACF,
and a metric in its own right. Strong in **Utilities (P/CFO 0.172, t 2.46)** and the best single
metric in **insurance (0.129, t 3.28)**, where it beats every book-based measure — a direct
contradiction of the PDF's "Financials → P/TBV" row.

**Normalised (cyclically-adjusted) earnings yield.** Average EPS over 5 or 7 years against price
— Graham-Dodd's own idea, and the mechanism the PDF gestures at with "mid-cycle P/E". Measured:
**excellent in banks** (7-year: 0.174, t **3.30**, 96% coverage) where it smooths the credit cycle,
and **dead in Industrials** (0.005, t 0.13) where the PDF actually recommends it.

---

## 5. Recommendation by sector

Every runner-up below was rejected on a measured number, not a preference.

| Sector | Primary | Secondary | Measured (primary or pair) | Runner-up rejected, and why |
|---|---|---|---|---|
| **Financials** | route by sub-group — see §7 | — | banks pair: **IC 0.246, t 3.41, +12.5pp** | see §7 |
| **Real Estate** | ROE / ROTCE vs P/B (warranted book) | Gordon DDM among payers | ROE 0.102 t 2.37 · ROTCE 0.099 t **2.59** | **P/AFFO — the PDF's primary — rejected: not buildable.** The FFO proxy scores 0.034, t 0.61 |
| **Utilities** | Dividend yield (payers only) + **5y-normalised EV/EBITDA** | Residual income | pair **0.209, t 3.29, +14.7pp** | Gordon DDM alone 0.124 — the growth term *subtracts*; plain yield beats it |
| **Health Care** | EV/Gross Profit | EV/Sales | 0.108 / 0.107, both t ≈ 1.3 | **rDCF and real options rejected: no PTRS feed exists.** In loss-making biotech nothing ranks — see §6 |
| **Consumer Staples** | Dividend yield (payers only) + **EV/Gross Profit** | EV/EBITDA 5y norm | pair **0.183, t 3.70, +14.3pp** — highest t in the study | DDM alone 0.112 t 2.78; EV/EBITDA alone 0.114 t 1.87. The pair beats both |
| **Energy** | Dividend yield (payers) + P/CFO (DACF proxy) | reverse DCF (66% covered) | pair 0.174 t 1.66, **+14.4pp** | **NAV / P/TBV — the PDF's primary — rejected at 0.067, t 0.87.** Real reserve NAV needs 1P/2P data no feed carries |
| **Industrials** | **keep reverse DCF**, add EV/Gross Profit | EV/Sales | EV/EBITDA 0.086 t 1.17; EV/GP 0.074 t **1.61** | **Mid-cycle P/E — the PDF's secondary — rejected at 0.005, t 0.13, Q5−Q1 −17.7pp.** Normalising Industrials destroys the signal |
| **Consumer Disc.** | **keep reverse DCF**, add Graham formula | EV/Sales | Graham **0.103, t 2.32, +7.8pp** | Graham on *normalised* EPS is worse (0.095) — the trailing-EPS version wins, which is the version Graham wrote |
| **Comm. Services** | **keep reverse DCF**, add DDM among payers | EV/Gross Profit | DDM 0.125 t 1.95, **+23.5pp** | zero-filling non-payers turns the DDM IC **negative** (−0.016) — payers-only or not at all |
| **Info. Technology** | **keep reverse DCF** as primary | EV/Sales + EV/CFO | nothing clears t 1.7; best pair 0.069 t 0.90 | no alternative beat the incumbent. **Honest answer: no measured edge — leave it alone** |
| **Materials** | **keep reverse DCF** as primary | EV/CFO 5y norm | best candidate 0.048, t 0.71 | every model tested is inside noise. **Say "no edge here" rather than promote a column** |

**Read the t-stat column, not the IC column.** Four sectors clear t ≈ 2.3 or better on a
specific pairing — Financials/banks, Utilities, Consumer Staples, Real Estate. Those four
are where implementation is justified. Industrials, IT and Materials do not clear it, and
the correct action there is to leave the reverse DCF as primary and add at most one
descriptive column.

---

## 6. The three sectors where a textbook answer is not buildable

**REITs — P/AFFO.** The PDF's primary, and the industry standard. FFO is a Nareit non-GAAP
measure: net income plus real-estate depreciation, less gains on sale. It is not in the
us-gaap XBRL taxonomy (filers tag it in custom extensions, which the `frames` API does not
serve) and TradingView has no FFO field — I checked all 3,771 scanner fields. The closest
buildable proxy is cash from operations, and it **measures 0.034, t 0.61** on REITs, i.e.
nothing. Meanwhile ROE (0.102, t 2.37) and ROTCE (0.099, t **2.59**) both work. So the
recommendation for REITs is the *return* side of the AFFO argument rather than the multiple:
rank a REIT by what its book earns and what the market pays for that book, and show
dividend coverage as the quality gate. This is an honest substitution, and the guide should
say so in those words.

**Biotech — risk-adjusted DCF and real options.** Correct in principle, and impossible here:
PTRS by trial phase is a licensed dataset. Measured, **no metric ranks loss-making biotech**
— 746 company-years, best IC 0.074 at t 1.09. But one number is interesting: P/TBV in
loss-making biotech has a Q5−Q1 spread of **+35pp a year** on an IC of only 0.028. That
combination means the relationship is not monotonic — it is a **tail effect**, the classic
"trading below net cash" case. The right implementation is therefore a **flag, not a ranked
column**: mark the names where market cap sits below tangible book, and rank nothing else.

**Energy — reserve NAV.** 1P/2P reserves and reserve-life index come from reserve reports,
not from any feed available here. The book-value stand-in scores 0.067 at t 0.87. Dividend
yield plus P/CFO is what is actually available and it measures better.

---

## 7. Financials — the plan for the empty tab

The sector cannot take one model because it is not one business. Live census, 676 names
above the $300m floor:

| Sub-group | Names | Share | What it actually is | Recommended model | Measured |
|---|---:|---:|---|---|---|
| **Banks & thrifts** | 272 | 40% | spread lenders; book value is the binding constraint | **P/TBV + 7y normalised P/E**, ROTCE as the quality gate | **IC 0.246, t 3.41, +12.5pp/yr** |
| **BDCs, closed-end, SPACs** | 132 | 20% | TradingView's "Financial Conglomerates" bucket — ARCC, OBDC, MAIN plus ~40 SPAC shells | **P/NAV (= P/B)** for BDCs; **exclude SPACs entirely** | only 11% have 5 years of EPS — nothing else is computable |
| **Insurance + brokers** | 105 | 16% | underwriting + float investing | **P/CFO primary**, P/TBV secondary | P/CFO **0.129, t 3.28**; book measures only 0.037-0.042 |
| **Asset managers & brokers** | 88 | 13% | fee businesses with real free cash flow | **earnings yield**, DDM secondary | 0.106 t 1.11 — weak; **the reverse DCF would also work here and currently is not run** |
| **Leasing & consumer finance** | 64 | 9% | spread lenders on hard assets | **Graham formula on normalised EPS** | **0.172, t 2.27, +24.8pp** |
| Other / unmapped | 15 | 2% | — | leave blank | — |

### The bank result in detail

This is the strongest finding in the study, so here is the full ladder (1,967 company-years,
8 annual windows):

| Model | Coverage | IC | t | Hit rate | Q5−Q1 |
|---|---:|---:|---:|---:|---:|
| **P/TBV + normalised P/E** | 95% | **0.246** | 3.41 | 88% | **+12.5pp** |
| P/TBV + norm P/E + ROTCE | 95% | 0.240 | **4.46** | 88% | +11.3pp |
| P/TBV + norm P/E + div yield | 95% | 0.240 | 4.01 | 88% | +10.2pp |
| Residual income + normalised P/E | 81% | 0.229 | 3.79 | 88% | +10.8pp |
| P/TBV alone | 81% | 0.195 | 2.48 | 88% | +10.3pp |
| Warranted P/TBV, regression residual | 81% | 0.190 | 2.72 | 88% | +7.0pp |
| Residual income alone | 81% | 0.180 | 2.97 | 88% | +6.6pp |
| Normalised P/E (7y) alone | 96% | 0.174 | 3.30 | 75% | +11.6pp |
| Warranted P/TBV, **formula** (ROTCE−g)/(COE−g) | 81% | 0.101 | 2.15 | 88% | +3.4pp |

Four things to take from that table:

* **The PDF's answer is right** — P/TBV is the best single metric for banks, at IC 0.195.
* **But normalised P/E is nearly as good and better covered** (96% vs 81%), and it is more
  statistically reliable (t 3.30 vs 2.48). The two together add: **0.246**, well above either.
* **The formula version of "warranted P/TBV" is the weakest thing on the list** (0.101).
  Imposing a cost of equity costs you half the signal versus fitting the P/TBV-on-ROTCE
  relationship to the tape each year (0.190). If a warranted-book column is built, build the
  regression version.
* **ROTCE earns its place as a third leg**, not for IC — it lowers it slightly, 0.246 → 0.240 —
  but because it takes the t-stat to **4.46**, i.e. it makes the same ranking far more stable
  year to year. That is the same argument the Capital face already makes for `ROIC−WACC`:
  a returns gate in front of a cheapness reading.

**Live buildability, checked on today's tape:** 251 of 272 banks (92%) have all three inputs.
Sector medians: P/TBV **1.61**, 7-year normalised P/E **16.8**, ROTCE **13.2%**, dividend yield
2.29%. Running the composite on today's data puts BBD, ZIONP, ITUB, WAL and OZK at the cheap
end and CLBK, TFIN, EBC at the demanding end — which reads correctly, with one caveat: **ZIONP
is a preferred line and BBD/BBDO are dual ADR listings**, so a preferred/dual-class filter is
required before this ships.

**All inputs already exist.** `book_tangible_per_share_fq`, `return_on_tang_equity_fy` and
`earnings_per_share_diluted_fy_h` (20 years) all come from the same single TradingView scanner
call the tab already makes. **No new data source, no new vendor, no new billing.**

---

## 8. What I would change, and what I would leave alone

**Change (justified by t ≥ 2.3):**
1. **Financials** — five sub-group routes, banks first. Fills 676 blank rows.
2. **Real Estate** — ROE/ROTCE vs P/B, dividend coverage as the gate. Fills 182 blank rows.
3. **Utilities** — dividend yield + 5y-normalised EV/EBITDA, replacing a reverse DCF that
   only runs on 22 of 89 names.
4. **Consumer Staples** — add dividend yield + EV/Gross Profit beside the existing reverse DCF.

**Add one column, keep the incumbent primary:**
5. **Health Care** — EV/Gross Profit, plus a "below tangible book" flag for loss-making biotech.
6. **Industrials** and **Consumer Discretionary** — EV/Gross Profit and the Graham formula
   respectively, as secondary columns only.

**Leave alone, and say so on the face:**
7. **Information Technology** and **Materials** — nothing tested beats the reverse DCF, and
   in Materials nothing tested beats noise. The honest headline for Materials is "no measured
   edge", not a promoted column.

**Do not build,** and record why: SOTP (no segment feed), LBO (no ranking output), real
options / rDCF (no PTRS feed), P/AFFO (FFO not in any available taxonomy), reserve NAV
(no 1P/2P feed), mid-cycle P/E for Industrials (measured dead).

---

## 9. Risks and open questions before implementation

1. **Eight windows is not many.** The four sectors I would act on clear t 2.3-4.5, which is
   sound. Nothing below t 2 should be shipped as a ranking column.
2. **The Capital face is a snapshot.** Every model here would inherit that — none of it is
   backtestable *from the dashboard's own stored data* after the fact. Worth considering
   whether `valuation_history.parquet` should start carrying the new columns from day one.
3. **Sub-group routing changes what the sector row means.** A Financials median built from
   five different models is not a comparable number. The sector aggregate row for Financials
   probably has to become five rows, or be dropped.
4. **Preferred lines and dual listings** must be filtered before any book-based column ships —
   ZIONP topping the bank screen is the proof.
5. **Column budget.** The face already carries 20 columns in six bands. Adding per-sector
   models means either sector-conditional columns (the column *changes* with the sector
   filter) or more width. **This is the main design decision and I would want your call
   before building** — my recommendation is sector-conditional columns in the Implied band,
   with the band header naming the model in use.

---

## 10. Approval gate

Nothing has been built. Awaiting your go-ahead on, in priority order:

- **(a)** Financials sub-group routing — the highest-value and best-evidenced change
- **(b)** Real Estate, Utilities, Consumer Staples
- **(c)** the three secondary columns (Health Care, Industrials, Consumer Discretionary)
- **(d)** the column-budget decision in §9.5

Supporting scripts, panel and per-sector score tables: `archive/valmodel-study/`.

---

## 11. Build plan — what gets built, what changes

Nothing in this section has been started. It is the spec to approve or amend.

### 11.0 Deploy safety — the first action, before any code

`deploy_public.sh` publishes to markets.digantdc.com automatically after every nightly
pipeline run, and there is **no `.deploy-hold` in place right now**. So step one of
implementation is to write one:

```
touch .deploy-hold   # "Capital sector-model rebuild in progress — do not publish"
```

Nothing reaches the public site until you read the local build on `localhost:8799`
and say go. Releasing is `rm .deploy-hold`. **This is not done yet** — placing it today
would hold back tonight's publish of the *current, working* dashboard, which you did not
ask for.

### 11.1 The scale of what gets filled

`Exit ×` is blank on **2,052 of 3,509 rows — 58.5% of the tape**, not just on Financials:

| Sector | Blank rows | of | What fills them |
|---|---:|---:|---|
| Financials | 680 | 680 | sub-group routing (§7) |
| Health Care | 345 | 518 | EV/Gross Profit |
| Information Technology | 253 | 545 | *nothing — no model tested beats it* |
| Industrials | 196 | 528 | EV/Gross Profit as secondary |
| Real Estate | 182 | 182 | ROE/ROTCE vs P/B |
| Consumer Discretionary | 108 | 335 | Graham formula |
| Materials | 104 | 247 | *nothing — no model beats noise* |
| Utilities | 67 | 89 | div yield + 5y-norm EV/EBITDA |
| Energy | 51 | 150 | div yield + P/CFO |
| Comm. Services | 36 | 109 | DDM among payers |
| Consumer Staples | 29 | 125 | div yield + EV/Gross Profit |

Roughly **1,695 of the 2,052 blank rows become populated**; the ~357 in IT and Materials
stay blank on purpose and get an explicit "no measured edge" label rather than a filled
column built on a dead signal.

### 11.2 Pipeline — `pipeline/fetch_valuation.py`

**Data.** No new source, no new vendor, no new billing. Nine columns are added to the
existing `COLS` list on the scanner call the file already makes:

```
book_tangible_per_share_fq   return_on_tang_equity_fy   book_value_per_share_fq
earnings_per_share_diluted_fy_h   ebitda_fy_h   gross_profit_fy_h
dividends_yield_current   dps_estimate_ntm   industry
```

**New derived per-row fields:** `ptbv`, `pe_n7` (7-year normalised P/E), `rote`, `ev_gp`,
`ev_ebitda_n5`, `p_cfo`, `div_yield`, `pnav`, plus two that drive everything else —
`val_model` (which model scored this row) and `val_score` (its within-group percentile).

**The structural change.** `MASK_SECTORS = {"Financials", "Real Estate"}` — a blanket
blackout — is replaced by a **routing table keyed on `industry`**:

| Route | Industries | Model |
|---|---|---|
| `bank` | Regional / Major / Savings Banks | P/TBV + 7y normalised P/E, ROTCE gate |
| `bdc` | Financial Conglomerates that file as BDCs | P/NAV |
| `exclude` | SPAC shells in the same bucket | no row |
| `insurer` | P&C / Multi-line / Life / Specialty / brokers | P/CFO, P/TBV secondary |
| `assetmgr` | Investment Managers, Banks/Brokers | earnings yield; reverse DCF also valid here |
| `lender` | Finance/Rental/Leasing | Graham on normalised EPS |
| `reit` | Real Estate Investment Trusts | ROE/ROTCE vs P/B, dividend coverage gate |
| `developer` | Real Estate Development | EV/EBITDA |
| `rdcf` | everything else | unchanged reverse DCF |

**Two filters that must land before any book-based column ships:** preferred lines
(ZIONP currently tops the bank screen) and dual-class ADR duplicates (BBD/BBDO).

**Sector aggregates.** The Financials row in `sectors[]` cannot stay one row — a median
across five different models is not a comparable number. It becomes five sub-group rows,
or is dropped.

**History.** New columns go into `HIST_FIELDS` from day one so `valuation_history.parquet`
starts accumulating them immediately; otherwise none of this is checkable after the fact.

### 11.3 Front end — `web/app.js`, `web/index.html`

**The one real design decision (§9.5).** The Implied band becomes **sector-conditional**:
the column set switches with the active sector filter, and the band header names the model
in use — `Implied · reverse DCF`, `Implied · P/TBV + normalised P/E`, `Implied · yield + normalised EV/EBITDA`.
The alternative — adding every model's columns permanently — would take the face past
30 columns and put four blank cells beside every populated one.

**The column arithmetic.** The face carries **23 columns today** — 21 data columns across the
six bands, plus the Read chip and Mom. But that is the *maximum* any row uses, and almost no row
uses it: CAT populates 20 of 21, NEE 14 of 21, and **JPM and SPG populate 4 of 21** (WACC,
Goodwill, Eq/Assets, Asset T — and nothing else). Adding the eight new columns permanently would
take the face to 31 and put four blank cells beside every populated one. Sector-conditional keeps
the **maximum width at 23**, unchanged, while raising a bank row from 4 populated columns to ~9
and a REIT row from 4 to ~10.

**New columns**, only visible on the sectors that use them: `P/TBV`, `Norm P/E`, `ROTCE`,
`EV/GP`, `P/CFO`, `Div Yld`, `P/NAV`, `Warranted P/B`.

**New Read chips** per route — banks get `Cheap vs returns` / `Rich vs returns` / `Low-return
bank`; REITs get a dividend-coverage verdict; the existing chips are untouched on rDCF rows.

**Two honesty features:** an explicit **"no measured edge"** label on Materials and IT so
neither reads as a filled screen, and a **below-tangible-book badge** for loss-making
biotech — a flag, not a ranked column, because that signal is a tail effect (IC 0.028,
Q5−Q1 +35pp), not a monotonic ranking.

**Cache buster:** bump `?v=` on `app.js` and `styles.css` in `index.html`, or you will see
stale code.

### 11.4 Docs

`CAPITAL_TAB_GUIDE.md` gains a per-route section in the same plain-English register as the
existing one, including the substitutions stated in those words — "P/AFFO is not buildable,
here is what replaced it and why". `SPEC.md` gains the routing table. This file stays as the
evidence of record.

### 11.5 What deliberately does NOT change

* The reverse DCF stays **primary** for Industrials, Consumer Discretionary, Communication
  Services, Information Technology and Materials, and secondary for Energy.
* `ROIC−WACC`, `Accruals`, `FDep`, `WACC`, the Quality / Working Cap / Credit / Intensity
  bands, and every existing tooltip — untouched.
* No new data source, no new API, no usage-billed request.
* Cron schedule, run scripts and the other nine tabs — untouched.

### 11.6 Sequence and gates

1. `.deploy-hold` in place.
2. Pipeline routing + new fields; verify on `localhost:8799` against the numbers in §7.
3. Front-end sector-conditional band; you review it locally.
4. Docs.
5. **You approve → `rm .deploy-hold` → next nightly run publishes to markets.digantdc.com.**

Estimated shape: the pipeline half is straightforward, the sector-conditional column band is
the larger and riskier piece since it touches the shared table renderer.
