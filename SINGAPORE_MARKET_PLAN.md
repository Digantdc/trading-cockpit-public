# Adding Singapore (SGX) to markets.digantdc.com — feasibility + build plan

**Date:** 2026-08-23 · **Status:** Phases 0-3 live (Fundamentals + Capital shipped 2026-08-24) · **Every number below was probed live today**, not assumed.

---

## 0. Decisions taken (2026-08-23, owner)

* **Options tab** → option **A**: the existing per-region "not available" message. No SG options engine.
* **Universe** → **USD 150M floor, USD 2M/day liquidity gate** (219 names, 8 of 11 GICS sectors valid).
* **Scope** → **Phases 0 and 1 first** (bug fix, `.SI` plumbing, universe + seed). Fundamentals /
  Capital / Macro deferred until the performance tabs prove the market is worth it.

### Built (Phase 0 + 1, 2026-08-23)

**Dedupe rule chosen: `primary_only: True`, `ccy: None`.** One rule does both jobs — it drops the
dual counters (Z74/Z77 Singtel, NS8U/P7VU HPH Trust, the Stoneweg and IREIT pairs) *and* the
secondary lines of companies primary elsewhere (IHH, NIO, AvePoint, Ambiq, Top Glove, Emperador,
Shangri-La), 21 rows in all, leaving **zero duplicate company names**. Currency is deliberately
*not* filtered: J36, H78 and D01 quote in USD as genuine primaries, and six S-REITs holding
US/UK/EU assets quote in USD, GBP or EUR because their rents do.

**Result: 198 names**, of which 74 clear USD 2M/day. Sector depth after the dedupe is
**7 of 11** GICS buckets at `MIN_SECTOR_N = 8` — Real Estate 60 · Industrials 47 · Cons Disc 19 ·
Cons Staples 17 · Financials 15 · InfoTech 13 · Materials 9 · Health Care 6 · Utilities 5 ·
Comm Services 4 · Energy 3. (§6.2 predicted 8 of 11 at this floor *before* the dedupe was chosen;
dropping IHH and Top Glove as secondary lines is what takes Health Care under the threshold. The
thinness is inherent to a 198-name market and must be stated on the tab, not floored away.)

### Verified in the running dashboard (2026-08-23)

History seed: **438,497 bars, 198/198 symbols, 0 empty, 2.4 min** over the anonymous TV websocket.
Engines rebuilt clean. Singapore rows per tab output:

| File | total rows | Singapore |
|---|---|---|
| rotation.json | 8,454 | **198** |
| ma.json | 39,915 | 940 |
| volume.json | 35,505 | 867 |
| swing.json | 7,854 | 185 |
| chartpat.json | 2,101 | 47 |
| candles.json | 1,380 | 46 |
| highlow.json | 827 | 14 |
| spark.json (series + meta) | 8,528 | 198 |

Frontend confirmed live at localhost:8799: region picker lists Singapore, `tvUrl('D05.SI')` resolves
to `SGX:D05`, the Rotation tab renders **"71 of 198 rows · as of 2026-08-21"** at the new $2M gate
with sector bands and momentum tiers computed, and the Capital block shows the existing generic
*"not available for Singapore — the capital view is US-only"* message, which is exactly the Option-A
behaviour chosen for Options too.

**One additive UI change** (does NOT touch `DEFAULT_VAL`): the Avg $ value dropdown's lowest rung was
$10M, so the USD 2M/day figure was not even selectable. Added **≥ $2M/day** and **≥ $5M/day** options
in `web/index.html`. The $50M default is unchanged; India gains the same rungs.

### Phase 2 + 3 — Fundamentals and Capital (2026-08-24)

**Superseded by work that landed outside this session.** Both layers were rewritten multi-market on
2026-08-23: `pipeline/fetch_fundamentals.py` (US, India, Japan, Korea, HK, Taiwan, Canada, Singapore
in one pass), `pipeline/markets.py` (per-market registry — Singapore: `TVC:SG10Y`, ERP 5.00%, tax
17%), and a rewritten `fetch_valuation.py`. `fetch_us_fundamentals.py` is now a deprecation shim.

That work also **routed around §2's hard limit**: it derives cost of debt as `cod_basis: "TV effective
(annual)"` rather than from SEC XBRL frames, so the Capital credit block exists for Singapore after
all — 57% cost-of-debt coverage, 61% accruals, 60% DSO. The claim in that code's own docstring that
the US half is "byte-for-byte unchanged, 0.000% median drift" has NOT been independently verified here.

**What this session fixed: 48 of Singapore's 198 names had no fundamentals and no capital rows.**
`fetch_fundamentals.MIN_MCAP` was a single global USD 300M constant while Singapore's universe was
built at USD 150M, so every name between the two floors sat on the Rotation tab with empty columns —
silently. The missing 48 had a median cap of SGD 256M and a max of 369M; the smallest included name
was SGD 382M = USD 301M. Fixed with `market_floor_usd(mkey)`, which reads the per-market override
from `fetch_intl_universe.MARKETS` — the universe's own floor — and is now used by BOTH layers.
Rebuilt all 8 markets: **8,264 rows, Singapore 198/198 on both**.

Verified live on markets.digantdc.com:

| | Singapore |
|---|---|
| fundamentals.json | 198/198 rows, 11 sector rows |
| valuation.json | 198/198 rows, 11 sector rows |
| P/B · dividend yield · D/E · shareholder yield | 100% |
| ROE | 99% · P/S 98% · payout 98% · revenue growth 97% |
| WACC · CoE · ROIC(taxed) | 98% |
| P/E 86% · forward P/E 71% · analyst upside 64% · F-score 63% |
| ROIC 58% (the other 42% get ROE — masked sectors, by design) |
| implied multiple 38% · required g 46% (reverse DCF needs positive FCF) |

Sector percentiles behave as predicted: **7 of 11** SG sectors clear `MIN_SECTOR_N = 8` and carry
`_p` percentiles (Real Estate 60, Industrials 47, Cons Disc 19, Cons Staples 17, Financials 15,
InfoTech 13, Materials 9). The four thin ones — Health Care 6, Utilities 5, Comm Services 4, Energy 3
— publish raw values and **no percentile at all**, which is the correct refusal to rank three names.
Gating is per FIELD, not per sector: Materials has `pb_p` on all 9 but no `pe_p`, because only 7 of
the 9 have a P/E. The sector leaderboard still prints medians for n=3 pools, but shows `n` beside
them.

### The masked-sector gap is now the biggest one, and Singapore is the worst case

`MASK_SECTORS = {Financials, Real Estate}` nulls every EV- and cash-flow-based Capital column. On the
Capital view CICT and DBS render as a full row of em-dashes; Yangzijiang gets ROIC−WACC +35.8pp,
Exit 1.3×, EV/EBITDA 7.9×, Req g −29.8%, FDep 75%.

| market | names | Fin+RE | | blank Capital row | |
|---|---|---|---|---|---|
| **Singapore** | 198 | **75** | **38%** | **77** | **39%** |
| United States | 3,484 | 846 | 24% | 1,138 | 33% |
| India | 504 | 94 | 19% | 103 | 20% |
| Hong Kong | 930 | 168 | 18% | 269 | 29% |
| Canada | 484 | 80 | 17% | 115 | 24% |
| Japan | 1,422 | 218 | 15% | 231 | 16% |
| Korea | 508 | 59 | 12% | 65 | 13% |
| Taiwan | 717 | 49 | 7% | 61 | 9% |

The data to fill those rows is **already computed and already in the file** — CICT carries WACC
5.47%, CoE 6.44%, equity/assets 61.4% (⇒ aggregate leverage 38.6%, against the MAS 50% cap), P/B
1.12 as P/NAV, distribution yield 4.83%, payout 65.7%. Nothing is missing except a column set for
masked sectors. That is a cross-market display change, not a Singapore one — **not done unilaterally.**

### Open item the Singapore build surfaced but must NOT decide alone

The frontend liquidity gate is `DEFAULT_VAL = 50,000,000` (app.js:6136), raised from $10M on
2026-08-18 with $25M explicitly assessed and declined. Measured against the live store, that gate
already hides most of every non-US market — it is not a Singapore problem, it is a cross-market one:

| Region | names | ≥ $50M/day | ≥ $10M/day | ≥ $2M/day | visible at default |
|---|---|---|---|---|---|
| US | 3,570 | 1,507 | 2,536 | 3,225 | **42.2%** |
| Taiwan | 748 | 126 | 305 | 529 | 16.8% |
| Korea | 537 | 65 | 212 | 398 | 12.1% |
| Japan | 1,442 | 172 | 514 | 1,104 | 11.9% |
| Canada | 495 | 59 | 166 | 288 | 11.9% |
| Hong Kong | 957 | 88 | 273 | 557 | 9.2% |
| India | 507 | 31 | 243 | 447 | 6.1% |
| **Singapore** | **198** | **7** | **31** | **71** | **3.5%** |

(Counted off the rebuilt `rotation.json`, on the exact `avg_val20` field the frontend filters —
which `common.avg_vol_val` already converts to USD, so the gate is FX-consistent across markets.)

So Singapore opens showing 7 names until the Avg $ value filter is cleared or lowered — the same
condition India has lived with at 32. The USD 2M/day figure decided for Singapore is honoured in the
**universe** (198 names selected at a USD 150M cap floor, 74 of them clearing 2M/day); making it the
**viewing** default would mean either a per-region gate or reopening a constant that was set with a
documented rationale eight days ago. **Not changed unilaterally — his call.** The three candidates:

1. **Per-region floor** — `REGION_VAL_FLOOR = {US: 50M, India: 5M, Singapore: 2M, …}`, applied when
   the region filter is pinned. Most correct, touches the shared filter path on every tab.
2. **Leave it** — Singapore behaves like India; clear the filter to see the tape. Zero code.
3. **Scale by market median** — gate at a percentile of the region's own dollar-volume distribution
   rather than an absolute number. Most elegant, and it silently changes what every existing market
   shows, so it needs its own before/after check.

**Two pre-existing bugs fixed in passing, both found by this work:**
1. `dividend_yield_recent` → `dividends_yield_current` (§3.6) — restores US shareholder yield.
2. `patch_tv_map` in **both** `fetch_us_universe.py` and `fetch_intl_universe.py` wrote tickers as
   siblings of the cache's `map` key instead of into it. `tv_map.py` reads only `map`, so every
   seeded ticker was invisible to the resolver, re-probed against the scanner, and then **deleted**
   when the resolver rewrote the file in its own shape. Now writes into `map`, migrates legacy flat
   files, and clears the symbol from `unresolved`. The live file was migrated: `map` 8,343 → 8,541.
3. `fetch_intl_universe` also overwrote `asia_scan.json` wholesale on a `--markets` run, which would
   have shrunk the shared TV-ticker cache to just Singapore. Now merges (4,261 rows across 6
   markets, verified).

---

## 1. Verdict in one paragraph

TradingView alone carries **Universe, all Performance tabs, and the whole Fundamentals tab** for
Singapore — coverage and field fill-rates are close to the US tape, and 10 years of daily bars pull
anonymously through the existing websocket seeder. **Capital is ~75% buildable** from TV; the
missing quarter is the SEC-XBRL half (accruals, DSO/DIO, marginal-vs-legacy cost of debt), which has
**no free bulk equivalent anywhere in Singapore** and must be dropped, re-derived, or hand-parsed
from SGXNet PDFs. **Options is the one that genuinely cannot be built** in its current shape:
Singapore has no single-stock options market at all, so there is no chain to fetch from TV, IBKR, or
SGX. IBKR adds execution and delayed quotes but contributes **nothing analytical** that TV does not
already serve better. Filings go to **SGX (SGXNet), not MAS**.

Honest scale check before committing: the whole SGX tape is **538 listed stocks; 167 above USD 300M;
32 above USD 10M/day turnover**. The current dashboard holds 8,328 names. Singapore is a
one-to-two-day build that adds a ~170-name market — worth doing because it is his home market and
the currency friction is zero, not because it broadens the tape.

---

## 2. Where Singapore companies actually file — the answer is not MAS

| Venue | What it holds | Machine-readable? | Verdict |
|---|---|---|---|
| **SGXNet** (`sgx.com` company announcements) | THE repository for listed issuers: quarterly/half-year/full-year results, annual reports, material announcements, insider dealings. SGX RegCo is the frontline regulator. | `api.sgx.com/announcements/v1.0/...` returned **HTTP 403** to a plain client today — Cloudflare-gated. Reachable with browser-like headers or the CDP puller already used for FX history. Payloads are **PDFs**, not XBRL. | Needed only for the Capital credit block + REIT specifics |
| **ACRA** (BizFile+ / BizFinx) | Statutory annual returns and **full XBRL financial statements** for *Singapore-incorporated* companies | Yes, XBRL — but **charged per document extract**, which breaks the no-usage-billed-data rule. And it does not cover foreign-incorporated SGX issuers: Jardine Matheson and Hongkong Land (Bermuda), DFI Retail (Bermuda), IHH (Malaysia), several China-domiciled names. | **Rejected** — billing model + coverage holes |
| **MAS** | Prospectuses and offer documents (OPERA portal) — IPO, rights, bond offers. Plus the **free public macro API** (SGS yields, SORA, MAS bill rates). MAS is the statutory regulator *above* SGX RegCo; periodic financials do **not** go to it. | OPERA is a PDF search portal. The macro API (`eservices.mas.gov.sg/api/action/datastore/...`) responded today but served a **maintenance page** (Sunday) — re-verify on a weekday. | Use for the **SG risk-free rate** only |

**The structural consequence:** the US Capital tab gets its working-capital and cost-of-debt block
from SEC XBRL `frames` — one call returns every filer for a concept, ~15 HTTP calls for the whole
tape. **Singapore has no analogue.** No free bulk endpoint returns "interest expense, all SGX
filers, FY2025". Per-name PDF parsing of ~167 annual reports is the only route, and that is a
different class of work from everything else in this plan.

---

## 3. What was measured today

### 3.1 TradingView `singapore` scanner — coverage

```
660 instruments: 538 stock · 84 fund (81 ETF) · 38 dr (ADR)
      currency:  519 SGD · 14 USD · 2 HKD · 2 EUR · 1 GBP
      exchange:  SGX (100%)
```

Cross-check against SGX's own free API (`api.sgx.com/securities/v1.1`, HTTP 200, no auth):
564 stocks · 36 reits · 15 businesstrusts · 39 adrs · 92 etfs — plus **373 DLCs, 147 structured
warrants, 17 company warrants** that TradingView does not carry at all. TV rolls REITs and business
trusts into `type=stock`, so **TV's cash-equity coverage of SGX is effectively complete.**

### 3.2 Universe survival through the existing pipeline filters

| Gate | Result |
|---|---|
| ≥ USD 300M mcap (FX-converted, the existing floor) | **167** of 538 |
| Dropped by `SKIP_INDUSTRIES` | **0** |
| Industries unmapped by `INDUSTRY_GICS` (→ "Other") | **0** — the existing GICS map covers Singapore clean |
| ≥ USD 10M/day turnover (the existing liquidity gate) | **32** |
| ≥ USD 5M/day · ≥ USD 2M/day | 49 · **74** |
| `is_primary = false` | 17 (Singtel Z77 dual counter, HPH Trust USD/SGD counters, NIO / AvePoint / Ambiq secondary lines) |
| Non-SGD lines among the keepers | 13 (**J36, H78, D01 are legitimately USD-quoted primaries** — a blanket `currency == SGD` filter would delete Jardine Matheson and Hongkong Land) |

### 3.3 Fundamental field fill-rate (n=167 names ≥ USD 300M)

| Block | Fill | Read |
|---|---|---|
| Balance sheet — assets, equity, debt, net debt, current ratio | **99%** | as good as the US tape |
| Income + cash flow — revenue, EBIT, EBITDA, net income, FCF, OCF, capex | **92–98%** | fine |
| Margins + returns — gross, operating, FCF margin, ROIC, ROE, ROA | **94–96%** | fine |
| Valuation — P/E, P/B, P/S, EV/Rev, EV | **88–99%** | fine |
| **Dividends — `dividends_yield_current` 100%, DPS 97%, payout 98%, consecutive-payout-years 100%** | **97–100%** | the block that matters most here |
| Analyst — target price, recommendation, next-FY EPS | **74–83%** | thinner than US, workable on the top tier |
| Earnings surprise (EPS / revenue) | **17–23%** | **unusable** — SGX issuers mostly report half-yearly and TV has little consensus history |
| `interest_expense_ttm`, `ebit_interest_cover_ttm`, `long_term_debt`, `operating_income_ttm` | **0%** | **absent for every market** — this is why the Capital credit block needs SEC/SGXNet |
| `total_debt_yoy_growth_fq` | 12% | drop for SG |

### 3.4 History — the seeder already works

`tv_ws_history.py --tickers SGX:D05,SGX:A17U,SGX:BS6,TVC:STI --bars 2600` returned
**10,400 rows, 4/4 tickers, back to April 2016** with volume. Deep history is a solved problem.

### 3.5 Options — the negative result

`tradingview.com/symbols/SGX-{D05,S68,Z74,C6L}/options-chain/` → **HTTP 404 on all four.** TV serves
no options surface for SGX because there is essentially no SGX single-stock options market to serve.
IBKR is the same story: SGX-DT lists **index** derivatives (MSCI Singapore / SiMSCI, Nikkei 225,
FTSE China A50) and IBKR routes SGX cash equities, but there are no single-stock option chains to
request. `SGX:CN1!` and `SGX:NK1!` are live on TV; the STI itself is `TVC:STI` / `FTSEST:STI`.

### 3.6 Live bug found while probing (fix regardless of Singapore)

`fetch_us_fundamentals.py:339` reads `dividend_yield_recent`, which TradingView now returns **null
for every symbol in every market**. Confirmed against the live file: `div_yield` is **0/3510
filled**, and because line 340 does `.fillna(0)`, **`shy` (shareholder yield) has silently been
buyback-yield-only for the entire US tape** — every dividend payer understated. `dividends_yield_current`
is 100% filled. One-line fix, and a prerequisite for Singapore anyway.

---

## 4. Tab-by-tab feasibility

| Tab | Singapore? | Source | Work |
|---|---|---|---|
| **Rotation / Fundamentals** | ✅ full | TV `singapore` scanner, one call | new `fetch_sg_fundamentals` path or generalise the US one to take a market arg |
| **MA, Swing, Volume, High–Low, Candles, Patterns** | ✅ full | ohlcv parquet — market-agnostic once the universe + seed exist | universe + seed only |
| **Macro / FX** | ✅ full | `TVC:STI` + SGD crosses (SGD is already a home currency in `engine_fx`) | add STI + SGS yields to the macro instrument list |
| **Capital (Companies)** | 🟡 ~75% | TV scanner covers the reverse-DCF inputs, capex intensity, cash conversion, goodwill, asset turns | **Drops:** accruals from working capital, DSO/DIO, marginal-vs-legacy cost of debt, SBC — all SEC-XBRL-only |
| **Gap board** | ❌ as coded | hardwired to `america/scan` | a separate SG gap pass is possible; the measured gap edge was US-derived and should not be assumed to transfer |
| **Picks / Options Picks** | ❌ | engines are explicitly US-only | out of scope |
| **Options** | ❌ **not buildable** | no SGX single-stock options exist anywhere | see §5 |
| **IBD / Paper** | n/a | US-specific by design | out of scope |

---

## 5. The Options problem — three honest options

Singapore's retail leverage market is **not** options. It is 373 Daily Leverage Certificates and 147
structured warrants, issuer-quoted by Macquarie and SocGen, listed on SGX and visible in SGX's own
free API but absent from TradingView.

| Option | What it delivers | Cost | Verdict |
|---|---|---|---|
| **A. Say so on the tab** | Options tab shows the existing "not available for Singapore" region message (the pattern already exists at `app.js:5495`) | ~0 | **Recommended default.** Honest, zero maintenance |
| **B. SG index-vol panel** | SiMSCI / Nikkei / A50 futures + options settlement, OI and term structure from SGX daily derivatives files | ~1 day + a new source with unverified free-tier access | index-level only — no per-name grid, so it does not fit the tab's shape |
| **C. SGX leverage board** | A genuinely new board off SGX's free API: every DLC and warrant with underlying, strike, expiry, moneyness, effective gearing, issuer spread, days to expiry | ~2 days, new engine, new tab | The most *useful* of the three if he actually trades warrants. DLCs are daily-reset and path-dependent — they are not options and must not be scored like them |

---

## 6. Singapore-specific design calls — where cloning Japan would go wrong

1. **37% of the universe is masked into blankness.** GICS mix at the USD 300M floor: Real Estate 49
   (33 of them S-REITs), Financials 12 — and `MASK_SECTORS = {Financials, Real Estate}` nulls
   `ev_s, ebit_ev, fcf_yield, gross_margin, fcf_margin, nd_ebitda, fcf_conv, rule40, roic`. Cloning
   the US logic gives a Singapore tab where the biggest and most-liquid third of the market is empty
   cells. **A REIT metric block is not a nice-to-have, it is the tab**: distribution yield, DPU
   growth, P/NAV, aggregate leverage vs the MAS 50% cap, interest coverage vs the 1.5× threshold that
   gates leverage above 45%. TV supplies yield/DPS/payout/book-value/total-liabilities at 97–100%;
   interest coverage is the one field it does not have.
2. **Sector depth.** At USD 300M only **7 of 11** GICS buckets clear `MIN_SECTOR_N = 8`, so
   within-sector percentiles — the one design rule of the Fundamentals tab — are undefined for
   Energy, Utilities, Materials and Comm Services. At **USD 150M it is 8 of 11 and n = 219**.
   Recommend **a USD 150M floor for Singapore**, documented as a per-market rule exactly like Korea's
   `is_primary` and Hong Kong's currency rule. Alternative: pool the thin buckets into an
   Asia-ex-Japan percentile pool — more code, and it changes what the percentile *means*.
3. **Liquidity gate.** USD 10M/day leaves 32 names and makes the tab look broken. Use **USD 1–2M/day
   for Singapore** (74 names at 2M). Defensible: he is SGD-resident, so there is no FX friction and
   his size clears these books.
4. **Deduping is the Hong Kong problem, not the Korea problem.** Do **not** require `is_primary`
   (drops legitimate lines) and do **not** filter `currency == SGD` (drops Jardine Matheson USD 23B
   and Hongkong Land USD 23B). Dedupe on the counter pairs instead: Z74/Z77 (Singtel), P7VU/NS8U
   (HPH Trust), the Stoneweg stapled pair — keep the SGD counter where both exist, keep the USD line
   where it is the only one.
5. **Secondary listings of foreign companies** (NIO, AvePoint, Ambiq, IHH, China Medical) — decide
   whether SGX secondary lines belong in the Singapore sector medians. Recommend **excluding**
   non-primary lines whose home listing is elsewhere, unlike Hong Kong where H-shares *are* the market.
6. **Currency plumbing:** add `".SI": "SGD"` to `common._VAL_CCY`. `fx_series.parquet` already carries
   SGD (it is a home currency in `engine_fx`), so `usd_divisor` starts working immediately.
7. **Risk-free rate:** `fetch_valuation.py` discounts at the 10Y UST. Singapore names should discount
   at the **10Y SGS** (MAS API) — otherwise every SG reverse-DCF carries a US rate against SGD cash
   flows. Cheap fix, material to the output.
8. **Symbol convention:** `.SI` suffix in the store (matches the market's convention), `tv_map`
   rule `SGX:{code}`, mirrored into `web/app.js TV_SUFFIX`. Codes are alphanumeric (D05, A17U,
   BS6, C38U) — no zero-padding or dot-class handling needed, so simpler than HK or Canada.
9. **Index constituents:** `TVC:STI` and `FTSEST:STI` both quote, but no scanner symbolset for STI
   membership was found (unlike `SYML:SP;SPX`). STI 30 membership would have to come from the SPDR
   STI ETF (`SGX:ES3`) holdings or a wiki table, with the same MIN_COUNT guard the other indices use.
10. **Trading calendar:** `market_calendar.py` is NYSE-only. SGX has its own holidays (Chinese New
    Year, Hari Raya, Vesak, Deepavali) that no existing calendar covers. Low-risk for now — the
    nightly's `any_market_open` gate is weekday-only — but a Singapore session gate will be needed
    before any SG-specific stamping.
11. **Timing is already right.** SGX closes 17:00 SGT; the 22:30 SGT nightly captures settled SG
    closes the same day. **No new cron job needed.**

---

## 7. Build phases

| Phase | Work | Files | Effort |
|---|---|---|---|
| **0. Prereqs** | Fix the `dividend_yield_recent` → `dividends_yield_current` bug (fixes US shareholder yield too). Add `.SI` → SGD to `_VAL_CCY`, `SUFFIX_RULES`, `TV_SUFFIX`, `region_of` in all four places that define it (`watchlists`, `make_watchlists`, `fetch_extras`, `app.js`). | `fetch_us_fundamentals.py`, `common.py`, `tv_map.py`, `watchlists.py`, `make_watchlists.py`, `fetch_extras.py`, `web/app.js` | ~1h |
| **1. Universe + history** | Add `"Singapore"` to `fetch_intl_universe.MARKETS` (`scan: "singapore"`, `suffix {SGX: ".SI"}`, `primary_only: False`, `ccy: None` + explicit counter-dedupe), `MIN_ROWS_MARKET["Singapore"] = 120`, USD 150M floor override. Seed 10y history for ~219 names. Add Singapore to `REGION_ORDER` / `TRADEABLE_REGIONS` / `REGION_LABELS` / `sectorOrder`. | `fetch_intl_universe.py`, `seed_history.py`, `engine_rotation.py`, `app.js` | ~4h + seed runtime |
| | **→ At the end of Phase 1, MA / Swing / Volume / High–Low / Candles / Patterns / Rotation all light up for Singapore with no further work.** | | |
| **2. Fundamentals** | Generalise the US fundamentals path to take a market argument, run the `singapore` scan, merge into `fundamentals.json` (or a sibling file the client merges, the way `options_india.json` does). Add the REIT block + SG-specific masking. | `fetch_us_fundamentals.py` → parameterised, `app.js` | ~4h |
| **3. Capital** | Same parameterisation for the TV half. **Explicitly null and label** the SEC-derived columns for SG rather than leaving them silently blank. Swap in the SGS 10Y risk-free. Decide the REIT treatment for reverse DCF (an S-REIT's FCF is not a growth asset — recommend NAV/DPU-based columns instead of a reverse DCF for the 33 REITs). | `fetch_valuation.py`, `app.js` | ~1–1.5 days |
| **4. Macro / FX** | STI to the macro instrument list, SGS 2Y/10Y yields, SGD crosses already present. | `engine_macro.py`, `fetch_indices.py` | ~2h |
| **5. Options** | Per the §5 decision. Default (A) is a one-line region message. | `app.js` | ~0 (A) / ~2 days (C) |
| **6. Ops** | Freshness indicator picks up SG automatically (aged against newest session held). Re-run `deploy_public.sh`. Bump the `?v=` cache buster. | — | ~30m |

**Total for the recommended scope (Phases 0–4 + Options A): ~2.5 days of work**, of which the seed is
unattended runtime.

---

## 8. What IBKR actually contributes

Nothing analytical. `ibkr_source.py` is delayed-quote-only (market data type 3, no live subscription)
and exists specifically to serve instruments TradingView's scanner will not — which for Singapore is
the empty set. IBKR matters for Singapore in exactly two ways: **execution** (it routes SGX cash
equities), and **SGX Level 1 market data**, which is a flat monthly subscription — permitted under
the no-usage-billed rule, but pointless when TV already serves the same closes for free. It also
remains the case that the Gateway has had no `:4001` listener since 2026-08-14, which is why Options
Picks is frozen; that is a separate problem and this plan does not depend on it.
