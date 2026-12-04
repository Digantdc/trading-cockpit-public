# 360° company dossier — the standard every company page meets

Owner goal (2026-11-29): markets.digantdc.com is the one-stop answer for ANY company — "unit economics, Bear to Bull case,
company's commitments, how it can be achieved/lost, what are the assumptions baked in the stock price, key gaps in the
company's balance sheet" — and "the rules should apply across all companies", and "it's not a wholistic ask, treat this as
a starting point". His six items are lenses L02 L10 L07 L08 L09 L04 below; L01 L03 L05 L06 L11 L12 L13 L14 are the
additions a full analyst file needs (how it earns, moat, cash quality, funding/credit, positioning, risk register,
people/capital allocation, what to watch).

State/checkpoint: `DOSSIER_STATE.md`. Builder: `pipeline/build_dossier.py`. UI: `web/company_dossier.js/.css`
(sub-tab `#company=SYM&sec=dossier`, label **360°**). Research brief: `state/briefs/dossier-research.md`.

## 0. Rules (all lenses, all companies)

1. **Every company, every lens.** All ~16k listings on the site get a dossier. Each lens is `R` researched, `A` auto,
   `P` partial or `N` none — and an `N`/`P` always says why ("no SEC filings for KRX names", "no listed options",
   "not researched yet — queue #12"). Nothing is silently blank.
2. **Starting-point rule.** An ask about one company (a post, a chart, one metric) = this checklist for that company and
   its named rivals; a new metric found for one company becomes a slot in its archetype for every company (§3).
3. **Inverted framing.** Never print a fair value, price target, upside or consensus aggregate. Cases are fundamentals at
   end-2027; the price's requirement is placed among them ("price needs ≈ the base case"). Capital's Read vocabulary.
4. **One case date: end-2027 (calendar).** Company goals with other dates stay as gates (L08), never as the case date.
5. **Pictures first, prose on tap** (text-heavy-pages-cards v2): every answer drawn from structured fields; all research
   text kept in the DOM behind taps; one Text switch.
6. **Sources.** Market data from TradingView/IBKR only; filings from SEC/MOPS/official IR; researched numbers carry a
   source id, a date and a tag — `R` reported · `G` guided · `E` our estimate (with the arithmetic in `note`). No Yahoo,
   no usage-billed calls, no broker names, no holdings, no local paths.
7. **Freshness.** A researched lens older than the company's last report (fin shard `rel`) or 120 days is `R·stale`
   and the company joins `due`.

## 1. The 14 lenses

Each lens: the question it answers · auto layer (every company, from data already on the platform) · researched layer
(lanes, or existing research modules merged in) · the picture. `deep` = the existing tab that holds the detail.

### A · How it makes money

**L01 engine — Who pays it, for what, and how much repeats?**
- auto: revenue TTM + growth (fin shard), gross margin, archetype, profile `one`/`more`/`prod`/`cust`/`up`/`dn` chips.
- researched: `segments[] {name, rev, rev_pct, growth, margin, period, src}`, `pricing` (per unit · subscription ·
  usage · contract · project · ads · interest), `recurring_pct`, `top_customer_pct` (+ who), `geo[] {region, pct}`.
- picture: segment mix bar with a growth arrow per segment; concentration meter. deep: Product, Financials.

**L02 unit — What does one unit earn, cost and pay back?**
- auto (generic, all): gross margin; incremental operating margin (Δ EBIT TTM ÷ Δ revenue TTM vs a year earlier);
  capex intensity (`capex_int`); FCF margin; ROIC (`roic`/`roic_t`) vs WACC (`wacc`); asset turn — each with peer ticks.
- researched: the archetype's KPI set (§3) as `kpis[] {k, v, unit, period, trend[], tag, src, note}`, a unit P&L
  `waterfall[] {step, v, unit}` (price per unit → cost layers → contribution) and `payback_yrs`.
- picture: unit waterfall, payback bar, KPI tiles with peer ticks. deep: AI compute (neoclouds), Product.

**L03 moat — Why can't rivals take this?**
- auto: named rivals (`riv`), gross-margin and ROIC percentile in the peer set, gross-margin stability over 8 quarters
  (price-power proxy), relative strength vs sector.
- researched: `share[] {product, pct, rivals[{name,pct}], src}`, `moat {grade: none|narrow|wide, evidence[]}`,
  `threats[]` (who is gaining, with evidence).
- picture: share bars vs rivals; moat ladder with evidence chips. deep: Peers, Product ▸ Race.

### B · Quality of the numbers

**L04 quality — Is growth real, or carried by the balance sheet?** *(owner's "key gaps in the balance sheet")*
- auto: the 12 gap tests (`web/data/gaps/`) + `accruals`, `dso`, `dio`, `goodwill_pct` with peer percentiles.
- researched: `notes[] {test, cause, mgmt_says, fixable, src}` for each red test (EDD red flags merge here).
- picture: 12-test strip, red tests opened into before→after bars. deep: Financials ▸ Quality tests.

**L05 cash — Does profit become cash, after the real costs?**
- auto: OCF/EBITDA (`ocf_ebitda`), FCF ÷ net income, SBC/revenue (`sbc_rev`), FCF-after-SBC yield (`fcf_sbc_yield`),
  capex history (fin `_fq_h`), working-capital days.
- researched: `capex_split {maint, growth}`, `capitalised[]` (software, interest), `oneoffs[]`.
- picture: profit→cash waterfall (net income → +D&A → −working capital → −capex → −SBC → FCF after SBC).

### C · Obligations

**L06 funding — Can it pay its debts and fund its plan?**
- auto: cash, total debt, net debt/EBITDA, interest cover, `debt_raised_pct`, what falls due in 12 and 24 months
  (rules in §1a), ratings (`company_bonds` moodys/snp/fitch + market-implied), cash runway for loss-makers (cash ÷ burn).
- researched: `facilities[] {name, size, drawn, rate, maturity, recourse, backing, src}` (debt ledger merges here),
  `off_bs[] {kind, amount, note, src}` (leases signed not commenced, SPVs/JVs, vendor financing, guarantees),
  `covenants[]`.
- picture: maturity wall vs cash + FCF line; rating ladder; runway gauge. deep: Financials ▸ Bonds & debt.

**L07 commitments — What has it promised and signed, and what has been promised to it?** *(owner's "commitments")*
- auto: both directions from SEC filings (nightly commitments step) and the balance sheet. Owed BY it: borrowings by when
  they fall due (every market), lease payments by year, purchase obligations, leases signed not started, deposits, claims,
  clean-up, earn-outs, pensions; shown but never added: guarantees and letters of credit (only if called), buyback
  authority (optional), guided capex (planned). Owed TO it: backlog (RPO) or, where none is reported, customer
  prepayments; contracted rent; customer loans and leases; undrawn credit lines (shown, not added). `wall` = every firm
  dated amount, both sides, by year. "No backlog" is an answer only in industries that sell on the spot (shops,
  restaurants, oil and gas producers, miners), never pipelines, drillers, shippers or banks.
- amounts filers give only in words (`pipeline/commitments_text.json`: 27 amounts at 17 companies, ~$4.0T, such as
  Alphabet's 924.4B of purchases and Amazon's 578B backlog) replace the tag or ledger figure for that item. Each has its
  filing number and is re-checked against the saved filing by a test.
- **old figures are shown with their date, never added up**, on either side and from any source (`outdated`): a
  quarter-end figure more than 135 days before the latest balance sheet, or a year-end one more than 400 days before it,
  when the next annual report is out (Petrobras: Dec-2024). A company with any backlog on file never gets the spot-sale
  answer. On the page, the header carries the newest date, and older figures show their own.
- direction: a company's own backlog is owed to it. A ledger of what it buys (META, NVDA) is owed by it, except
  warrants. Contracts read from its reports have no direction unless one was recorded (`na`), because wording rules
  cannot tell. Build-out bars for finished periods are dropped. Where a lane or Case has rows on a side, the report and
  backlog-ledger contracts on that side are dropped, so nothing counts twice (AVGO reads 179B, not 358B).
- researched: `ledger[] {dir: by|to, kind: capex_plan|purchase|compute_contract|offtake|lease|target|buyback|ma|other,
  counterparty, amount_usd, ccy, start, end, status, cpty_credit, src}` — both directions; `mismatch[]` (e.g. 5-year GPU
  contracts funded by 15-year leases; customer's own funding gap). Backlog ledger + Build-out targets merge here.
- picture: two-sided bars by year (owed BY it ↔ owed TO it); counterparty concentration bars. deep: Financials ▸ Backlog.

**L08 delivery — How does it get achieved, and how is it lost?** *(owner's "how it can be achieved/lost")*
- auto: **funding test, next 24 months** — sources (cash + 2 × TTM operating cash + undrawn credit: the debt ledger, else
  the filing's own remaining-capacity tag, never capacity minus drawn) vs uses (capex: guided, else 2 × TTM; + 2 × cash
  burn; + debt falling due). Three answers: **funded** · **must refinance $X** (plans are funded, part of the debt must be
  rolled over) · **short $X** (short even before any debt falls due). No maturity dates → test both ends (all debt due,
  and only what is known to be): when they agree that is the answer, else the range is shown. Notes explain customer-
  finance arms, dealers' floor plans, utilities and REITs, which raise outside money by design; **credibility** = past targets hit ÷ graded (EDD promises ledger) where present.
- researched: `gates[] {date, what, threshold, status: pass|fail|pending, evidence, src}`, `paths_up[] {what, metric}`,
  `paths_down[] {what, metric}` (2–3 each: what must go right / what breaks it and the number that shows it first).
- picture: sources-vs-uses bars with the gap; gate rail with countdowns; hit-rate meter. deep: Product ▸ Build-out.

### D · The market's bet

**L09 priced — What does today's price assume?** *(owner's "assumptions baked in the stock price")*
- auto (all): Capital's inverted DCF — `req_cagr` (FCF growth path the price needs), `req_g0`, `hurdle` (needed −
  delivered base), `implied_g` (perpetual growth implied), `implied_x` vs `ev_ebitda_now` (`x_vs_now`), `wacc`;
  delivered revenue/FCF 3-year CAGR (fin shard); Street path (TradingView estimates, labelled "Street"); the needed
  end-2027 FCF (today's FCF compounded on the required path to 2027-12-31). One plain sentence built from fields:
  "At $X the price needs FCF to grow ~Y% a year (then Z% forever) at a W% cost of capital; it delivered V% over 3 years."
  Read in Capital's vocabulary + peer percentile.
- researched: optional `note` (why the delivered base misleads, e.g. one-off FCF).
- picture: needs-vs-did ladder on one axis — delivered 3y · Street · needed — with the L10 case markers on it.
  deep: Markets ▸ Capital.

**L10 cases — Bear → Base → Bull at end-2027, and which one is priced in?** *(owner's "Bear to Bull case")*
- auto: three **reference paths, labelled "not forecasts"** — flat (TTM held), trend (3y CAGR continues), Street
  (TradingView FY+1/FY+2, extended at FY+2's rate to end-2027) — each with end-2027 revenue and FCF, plus "price needs ≈
  <path>" from L09.
- researched: `cases {bear|base|bull: {rev_2027, ebit_margin_2027, fcf_2027, drivers[{k, v, unit}], must_be_true[]}}`,
  `swing[] {driver, delta, fcf_impact}`; the builder computes "price needs ≈ <case>" by placing L09's needed 2027 FCF
  between the cases. Existing Build-out and EDD best/base/worst merge here (Build-out first).
- picture: fan chart (history → three end-2027 points) with the needed point overlaid; tornado of swing factors.

**L11 positioning — Who is already in, and what is the market braced for?**
- auto: short interest % float + days to cover (`short_interest.parquet`, US), options IV vs realised and implied
  earnings move (US options data), RS 1M/3M, 52-week position, IPO lock-up dates (`ipo.json`).
- researched: `notes[]` (ownership shifts, insider selling programmes, index events).
- picture: gauges (SI, IV/RV), RS sparkline. deep: Moves, Options Desk.

### E · Risks, people, triggers

**L12 risks — What kills it, and what would show it first?**
- auto: flags from L04/L06/L07/L08 — red gap tests, maturities > cash + FCF, top customer > 25%, share count +5%/yr,
  negative FCF with < 12 months runway, rating cut or negative outlook, funding coverage < 1.
- researched: `risks[] {risk, kind: regulatory|legal|concentration|technology|supply|geopolitics|accounting|key_person|
  refinancing|competition|demand, likelihood 1-3, severity 1-3, early_metric, status, src}` (≥5).
- picture: likelihood × severity bubble grid; early-warning chips. deep: Financials ▸ Earnings (risks & scenarios).

**L13 people — Do the people running it allocate capital well, and are they aligned?**
- auto: share count change over 3 years, buybacks vs SBC, dividend payout and cover, ROIC − WACC (`roic_spread`)
  history, `goodwill_pct` (M&A reliance), `debt_raised_pct`.
- researched: `mgmt[] {role, name, since}`, `pay_tied_to[]`, `insider {own_pct, net_12m}`, `flags[]` (dual class,
  related party, auditor change, restatement), guidance credibility (from EDD).
- picture: 3-year capital-allocation waterfall (OCF → capex / buybacks / dividends / M&A / debt paydown); dilution bar.

**L14 watch — What happens next, and which numbers change the view?**
- auto: next earnings date (fin `nxt`), debt maturities ≤ 12 months, gate dates (L08), lock-ups, ex-dividend.
- researched: `watch[] {metric, threshold, means}` (≥3: "gross margin < 20% → bear path"), `dates[] {date, what}`.
- picture: dated rail with countdowns; threshold cards.

**Summary verdict (auto, from fields — never a fair value):** one line of reads, e.g. "Demanding (needs 24%/yr, did 11%) ·
real growth (0 red tests) · funding gap $12B over 24 m · next print 9 Dec". Then 14 tiles in groups A–E, each a mini
picture + status chip + one-line read; tap → the group page.

## 1a. Reading debt and schedules (rules learned 2026-11-30; tests pin each one)

1. **A 10-Q table's first row is the rest of the fiscal year, not 12 months.** Date every row with
   `pipeline/schedules.py` before adding anything up.
2. **The table holds long-term debt only.** Commercial paper, bank lines and floor plans come from the current-debt line,
   and TradingView's short-term debt line adds what SEC tags miss (NextEra's matches its filing to the dollar). It may
   raise a filing's figure, never lower it.
3. **Count from the latest balance date,** not from the table's date. When TradingView's quarter is newer than the
   filing (739 companies, most of them annual filers), its balance sheet gives the total, the current line and the date
   (Spotify's $1.6B had been repaid in March). A table listing more than is owed today has been repaid: drop it and say so.
4. **Inside one row the timing is unknown.** Current debt within the row's limits dates the lump; only more than the row
   can hold is extra borrowing (Domino's 2027 notes).
5. **"Not tagged" is not "none".** Caterpillar tags no plain total; use total debt to decide there is no debt.
6. **Bonds stand for all debt only at 80–110% of it** (the median is 46%).
7. **Tags that overlap are never added:** purchase commitments use the filer's largest single tag. A short-term tag
   equal to the current long-term tag is the same line (17 of 17 filers; IBM, ICE and Yum stood at double), one equal to
   current long-term + paper already holds both (ADI), and a "current" tag can be the whole debt (JBS, CBL, Neogen).
8. **Never pair listings on market value.** `adr_home.json` (read by hand), then a strict name rule; market value may
   only veto. A wrong pair puts one company's debt on another company's page.
9. **Check against the filing** before shipping a change that moves an answer.
10. **A tag's name is weaker evidence than where the line sits on the balance sheet.** TradingView's short-term line =
    current debt + current leases, within 2% at 1,045 of 1,190 filers, so `build_debt.totals_from` checks every non-bank
    at the filing's own date (quarter, year end, or an earlier quarter's total). Use the filing's current-lease tag; if
    there is none, 19% of leases (the median of 1,641), never a quarter. It may raise a figure only when part of the
    line is untagged (Autodesk) or its total debt has room for the extra (floor plans, NextEra). It never lowers a sum
    of separate borrowings (Amazon's $380M), and never touches a tag named for short-term paper (HASI) or a bank.
11. **No long-term tag means the tags make no total.** Use TradingView's total, leases out (add the current and long-term
    lease tags when there is no total tag: GM), unless the filing's own lines already add up to it (CoreWeave). Leases
    stay in (`lease_in`) only where the filing tags none, as with Caterpillar. Until 2026-11-30 Ford's $162B and GM's
    $127B read "No borrowings tagged", and T-Mobile's $86B read $6.3B. The pack marks it: `debt_src`, `cur_src`, `chk`, `tv_m` (a note: its total is well above the tags),
    `cur_tv_m` (card only), and `lease.cur_m`.
12. **Commercial paper above all current debt is the size of the programme,** not paper outstanding (NXP, Camden).
13. **Nothing is due twice.** With no room outside the table, current debt is debt the table lists later (a convertible
    holders can call: Stride, Cheesecake Factory), so it moves up. Bond face value is capped at the debt owed. On the
    card, a filed line equal to a researched one counts once when the sum is over 1.3× the balance sheet (TeraWulf).
    Without research, lines over 1.15× the filing's total overlap, so the total stands (TradingView backs it on 52 of
    58 cards).

## 2. Status and coverage

- `R` researched (a 360° lane record or a merged research module, with sources) · `A` auto metrics complete ·
  `P` partial (some auto metrics; archetype KPIs or researched parts missing) · `N` none (+ `why`).
- Company line in the index: archetype · 14-character status string (L01…L14) · counts R/A/P/N · `due` flag.
- Coverage board (All companies ▸ **360° coverage**): companies × lenses matrix (status-coloured cells), filters by market /
  archetype / status, and a ranked **research next** queue (largest market cap and owner watchlist names first).

## 3. Archetype library (L02 KPIs · L10 drivers · L07 what to look for)

The builder maps every company to one archetype (TradingView industry + sector + profile, plus `ARCH_OVERRIDE` for AI
names). Adding a metric the owner found for one company = add it to that archetype's KPI list here and in the builder.

| id | examples | L02 unit KPIs | L10 drivers | L07 look for |
|---|---|---|---|---|
| ai_lab | ANT | $/M tokens in·out by tier; tokens served; compute $ per revenue $; gross margin; revenue per GW; ARR | tokens × price; compute $/GW | multi-year cloud/compute contracts, chip deals, DC JVs |
| neocloud | CRWV NBIS IREN | $/MW-yr (critical IT); $/GPU-hr; capex per MW; utilisation; contract years; cost of debt; payback | MW online × $/MW-yr × utilisation | leases, DDTLs, take-or-pay, GPU orders |
| hyperscaler | MSFT GOOGL AMZN META ORCL | cloud growth; AI run-rate; capex/revenue; capex per GW; RPO; depreciation life; cloud margin | GW × revenue per GW | RPO, leases not commenced, purchase obligations, PPAs |
| chip_design | NVDA AMD AVGO MRVL | units × ASP; data-centre share; GM; inventory days; top-customer share | units × ASP × GM | foundry prepayments, purchase obligations |
| memory | MU SNDK 000660 | bit growth; ASP/GB; cost/GB; HBM share and price; GM | bits × (ASP − cost/bit) | capex plan, customer prepayments |
| foundry_osat | TSM ASX AMKR | wafer ASP; utilisation; node mix; advanced-packaging capacity; capex/revenue | wafers × ASP | capex, customer prepayments |
| semicap | ASML AMAT LRCX KLAC | system ASP × units; installed-base service %; China mix; backlog | WFE market × share | backlog, customer deposits |
| hardware_systems | DELL SMCI HPE | AI server backlog and shipments; GM per server; inventory and receivable days; vendor financing | servers × ASP × GM | backlog, financing receivables, inventory purchase commitments |
| networking_optics | ANET LITE COHR CRDO | units × ASP; 800G/1.6T mix; GM; top-customer share | units × ASP | supply and capacity deals |
| software_saas | CRM NOW SNOW DDOG | ARR; NRR; gross retention; CAC payback; Rule of 40; SBC % | customers × ARR/customer × NRR | RPO, multi-year deals |
| internet_platform | GOOGL META | users; ARPU; take rate; ad price growth | users × ARPU | capex, content commitments |
| power_utility | CEG VST NEE | rate base growth; allowed ROE; $/MWh realised; capacity factor; PPA price and tenor; $/kW capex | MW × CF × $/MWh | PPAs, data-centre contracts, capex plan |
| power_equipment | GEV ETN VRT | backlog; book-to-bill; price per MW; margin on backlog; lead time | orders × price × margin | backlog, capacity expansion |
| nuclear_smr | OKLO SMR CCJ | overnight $/kW; LCOE; licensing timeline; fuel cost/lb | MW × $/MWh at COD | offtake (binding vs MOU), government funding |
| oil_gas | XOM OXY | production; breakeven $/bbl; reserve life; F&D cost | volume × (price − cost) | capex, LNG contracts |
| miners | FCX NEM | AISC per oz/lb/t; grade; reserve life | volume × (price − AISC) | capex, streams |
| bank | JPM D05 | NIM; loan growth; cost of risk; CET1; ROTE; deposit beta | loans × NIM − credit cost | capital-return plan |
| insurer | — | combined ratio; reserve development; investment yield | premium × (1 − CR) + float × yield | reinsurance |
| reit | EQIX DLR | occupancy; rent spreads; NOI growth; cap rate; WALT | area/MW × rent × occupancy | development pipeline, maturities |
| retail_consumer | COST WMT | same-store sales; traffic × ticket; sales per sq ft; GM; inventory turns | stores × sales/store × margin | leases |
| auto_ev | TSLA | units; ASP; GM per vehicle; battery $/kWh | units × ASP × GM | battery supply deals, capex |
| pharma_biotech | LLY | sales per asset; patent expiry $ by year; pipeline by stage; cash runway | assets × sales × success odds | milestones, royalties, licences |
| aero_defence | BA LMT | backlog; book-to-bill; deliveries; unit price; margin | deliveries × price × margin | fixed-price exposure |
| transport | DAL | RASM vs CASM; load factor; fuel per ASM | ASMs × load × yield − CASM | aircraft orders, leases |
| telecom_media | — | ARPU; churn; subs; capex/sales; content cost | subs × ARPU | spectrum, content |
| space | SPCX ASTS RKLB | launches/yr; $/kg; subs × ARPU; constellation capex | launches × price; subs × ARPU | launch and government contracts |
| crypto_miner | — | hash price; cost per BTC; J/TH; BTC per share | EH/s × hash price − power | power contracts, converts |
| general | (fallback) | the generic L02 set | revenue × margin | — |

## 4. Data contract

**Research lane output** (`state/dossier/out/<lane>.json`, git-ignored like all lane output):
```json
{"lane": "D01", "as_of": "2026-11-30",
 "companies": {"DELL": {"as_of": "2026-11-30", "archetype": "hardware_systems",
   "lenses": {"L02": {"read": "≤20 words", "kpis": [{"k": "AI server backlog", "v": 18.4, "unit": "$B", "period": "Oct-26 qtr", "tag": "R", "src": "s1"}]},
              "L10": {"read": "…", "cases": {"bear": {"rev_2027": 0, "ebit_margin_2027": 0, "fcf_2027": 0, "drivers": [], "must_be_true": []}, "base": {}, "bull": {}}, "swing": []}},
   "verify": [{"claim": "what the owner's post said", "verdict": "confirmed|corrected|unverified", "src": "s2"}],
   "sources": [{"id": "s1", "title": "", "url": "", "date": "2026-11-25", "kind": "10-Q|8-K|IR|release|transcript|official"}]}}}
```
Every lens object has `read` (≤ 20 words, plain English) plus its §1 fields. Amounts in USD (`amount_usd`) unless the
field says otherwise; the builder re-converts foreign amounts at TradingView FX closes.

**Repeats** (`dedupe_items`, `same_loans`; each rule has a test). Two modules describing one gate, risk or date in
different words: the first wording stays (token Jaccard ≥ 0.5, or ≥ 0.25 in the same month), and loans need the same
figures too. Inside one module, rows are different items however alike they read (9.000% and 9.750% notes, GAAP and
non-GAAP, "due within 12 months" and "due later"), so only a true repeat goes: the same words, with no field that
differs apart from `src` and `why`. Product Lab joins several lists of its own, so it also drops an event it repeats:
same date, ≥ 0.4, figures that agree. Lanes and the Case never drop a look-alike. A `[name, group, stage]` row is
compared by name. A loan listed by both a lane and the debt ledger at the same amount shows once, so list loans one by
one in a lane, not as one total.

**Builder output** (`web/data/dossier/`): `index.json` = `{as_of, lenses[{id,label,group,q}], archetypes{}, coverage{L01:
{R,A,P,N}}, co{SYM: [archetype, status14, nR, nA, nP, nN, due]}}` + bucket files `b<NN>.json` (bucket count chosen so
the public build stays under the 20,000-file cap) holding per-company `{arch, status, verdict, lenses{Lxx: {st, why,
src: auto|<module>|<lane>, as_of, read, auto{…}, res{…}}}}`. Merge order per lens: 360° lane (newest) > existing research
module (EDD, Product Lab, Build-out, compute ledger, backlog ledger, debt ledger, guidance) > auto.

**Builder CLI:** `build_dossier.py` (build all) · `show SYM` (text coverage card + reads) · `due [--n 40]` (stale or
missing researched lenses, ranked) · `plan --syms A,B,C --lane D02` (lane input with the auto layer prefilled) ·
`--check` (validate lane files: schema, sources on every number, banned valuation words, end-2027 case date).

## 5. Done-test

A company is **360° complete** when every lens is `R` or `A` (an `N` only with a structural why), L02 has ≥ 3 archetype
KPIs with sources, L07 has both directions where they exist, L08 has ≥ 2 gates and both paths, L10 has three end-2027
cases with drivers and swing factors, L12 has ≥ 5 risks with early-warning metrics, L14 has ≥ 3 thresholds, and every
owner-shared claim is in `verify` (confirmed / corrected / unverified).

## 6. Process — what happens when the owner shares a starting point

1. Verify the shared numbers against primary sources (`verify[]`).
2. `build_dossier.py show SYM` → see which lenses are thin for that company and its rivals.
3. Research every missing lens (≤ 3 Opus lanes at once; brief `state/briefs/dossier-research.md`).
4. Generalise: a new metric → archetype KPI slot (§3) → every company of that archetype shows it (filled or `N` + why).
5. `build_dossier.py` → verify in the browser (dark, 375 px) → deploy → reply with the coverage card.
