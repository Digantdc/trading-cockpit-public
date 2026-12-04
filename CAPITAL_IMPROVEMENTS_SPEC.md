# ◆ Capital & ▦ Fundamentals — Improvement Spec (Lane L1)

**Date:** 2026-09-01 · **Status:** spec only, nothing built · **Author:** L1 lane agent (read-only pass)
**Evidence:** every number below measured tonight on `web/data/valuation.json` (as_of 2026-08-31T21:10Z, 10,087 rows / 20 markets), `data/valuation_history.parquet`, `archive/valmodel-study/panel.pkl`, one live TV scanner probe. Nothing quoted from docs without re-measuring.
**House rules honoured:** TV+IBKR only, no per-use billing, no yfinance; no model reaches a UI slot without edge-lab-standard validation (chronological train/test, date-clustered inference, BH correction). A validation route is stated for **every** proposed model.

---

## Verdict up front

1. **The DCF has never been tested against forward returns, and the data to test it properly does not exist yet on disk — but a usable historical proxy test does.** `valuation_history.parquet` holds 76,188 rows × 18 metrics × 10,119 symbols but only **10 daily snapshots** (2026-08-22..31). No 3m/6m/12m forward-return test can run on it before ~2026-11-22 (first 3m cohort). The valmodel-study panel (25,875 company-years, fy2017-2025, forward 12m returns on 22,282) plus `tv_hist.pkl`'s 20-year `_fy_h` arrays support a **historical reverse-DCF re-run now**, on ~13,407 non-Fin/RE FCF-positive company-years. §1 is that design. Until it runs, the face's own label — "no forward base rate is attached to any of it" (`web/app.js:8228`) — is the only honest claim, and it is already there.
2. **The SEC family did NOT repopulate tonight, and the reason is no longer the 403.** The frames call succeeded (log: `SEC frames: {'d_y0': 'CY2025'…}`) and then died on `NameError: name 'norm_sym' is not defined` — `pipeline/fetch_valuation.py:446` calls `norm_sym()` which the file never imports (`fetch_us_fundamentals.py:29` has the import; fetch_valuation.py does not). Latent since the multi-market refactor, masked by the 403 (a `None` reply short-circuited the comprehension). Measured: `cod_marg`, `cod_spread`, `sbc_rev`, `sbc_ocf`, `fcf_sbc_yield`, `debt_raised_pct` are **0 of 10,087 rows** in tonight's valuation.json; the history parquet dates the family's death to exactly 2026-08-24. One-line fix, flagged to the owner as a task chip. **Everything in §4 that needs SEC data is blocked behind it.**
3. **Half the tape has no read.** 4,926 of 10,087 rows (48.8%) carry no verdict — Singapore 62.2%, Hong Kong 61.1%, Korea 57.7%, US 50.4%. Decomposed: 2,003 masked Financials/Real Estate, 1,787 FCF ≤ 0, 461 FCF missing, ~675 model-ran-but-neutral. Only **16 rows** lack even one fallback input — the ladder in §3 can give ~99.7% of the tape *some* read without inventing anything.
4. **The bank fix is the single largest coverage gain and its evidence already clears the validation bar.** US Financials: 662 rows, 0% on every DCF column; Real Estate 180 rows, 0%. The valmodel study measured P/TBV + 7y-normalised P/E at IC 0.246, t 3.41 over 8 chronological windows — the strongest, best-evidenced result anywhere on this platform. All required TV fields verified live tonight (§2, §5).
5. **Most of the 2026-08-23 audit shipped; five items remain** — implied reinvestment rate (modal-only today, `web/app.js:8111-8113`), terminal spread promotion (`g0_thin` exists on 1,881 rows, attached to one column), interest coverage (TV does **not** serve interest expense — probed tonight; SEC-only, so US-only and blocked on item 2), net dilution (buildable **today** from `buyback_yield`, already pulled), FDep relabel (tooltip fixed, gate still fires). §4.
6. **Copy drift is real and cheap to fix:** `web/index.html:144` and `:150` still say "US names only" on a 20-market tape; `web/app.js:4901` still describes the CoD debt-base bug that `:8328`'s tooltip says was fixed. §6.

---

## 0. Measured state of the tape (2026-09-01, all numbers produced tonight)

| Fact | Value | Where measured |
|---|---|---|
| valuation.json rows / markets | 10,087 / 20 | `web/data/valuation.json` as_of 2026-08-31T21:10Z |
| Null-verdict share | 48.8% (4,926) | vdict key absent |
| Null-verdict by market (worst) | SG 62.2%, HK 61.1%, Korea 57.7%, US 50.4% | per-market count |
| Verdict distribution where present | terminal_bet 2,217 · priced_low 1,681 · demanding 593 · burns_capital 382 · credit_warn 288 | vdict values |
| US Financials / Real Estate DCF coverage | 0.0% of 662 / 0.0% of 180 rows | joined vs rotation.json `sector_raw` |
| US Utilities / Health Care `implied_x` coverage | 24.7% of 89 / 33.9% of 513 | same join |
| SEC family (`cod_marg` `cod_spread` `sbc_rev` `sbc_ocf` `fcf_sbc_yield` `debt_raised_pct`) | **0 rows — absent since 2026-08-24** | key-union count; history parquet per-date counts |
| SEC failure mode tonight | `NameError: norm_sym` at `pipeline/fetch_valuation.py:446` after a **successful** frames call | `data/close_oneshot_2026-08-31.log` |
| valuation_history.parquet | 76,188 rows · 18 metrics · 10,119 symbols · **10 dates** (08-22..08-31) | parquet read |
| valmodel panel | 25,875 company-years fy2017-2025 · fwd-12m non-null 22,282 · non-Fin/RE FCF>0 **13,407** (~1.5-1.7k/yr) | `archive/valmodel-study/panel.pkl` |
| `g0_thin` (WACC−g_t thin-spread flag) | 1,881 rows, attached only to Req g | key count; `fetch_valuation.py:1533` |
| `rev_g` invented input | `.fillna(0.05)` still live | `fetch_valuation.py:774` |
| Terminal reinvestment + ROIC fade | shipped and live (`terminal_value` `:577`, `terminal_roic` `:555`, `implied_perp_g` `:591`) | code read |
| CoD consistent debt base | shipped — tooltip `web/app.js:8328` documents the scaling; stale contradiction remains at `:4901` | code read |
| Implied reinvestment rate | computed in the Expectations modal only (`web/app.js:8111-8113`), not a column | code read |

TV scanner probe (one call, three symbols, flat sub — verifying field existence, not pulling data):
**Served:** `book_tangible_per_share_fq`, `return_on_tang_equity_fy`, `gross_profit_ttm`, `gross_profit_fy_h`, `earnings_per_share_diluted_fy_h`, `ebitda_fy_h`, `dividends_yield_current`, `industry`, `total_shares_outstanding_fundamental`, `float_shares_outstanding`.
**NOT served (None on AAPL/JPM/CAT):** `interest_expense_ttm`, `interest_coverage_ttm/fy`, `oper_income_fy_h`, `total_shares_outstanding_fy_h`, `total_equity_fy_h`, `book_value_per_share_fy_h`, `cash_n_short_term_invest_fy_h`, `total_deposits_fy/fq`, `net_interest_margin_fy`, `nonperf_loans_loan_asset_fy`, `loan_loss_allowances_fy`, `efficiency_ratio_fy`.
Consequences: interest coverage is SEC-only (US-only); no bank NIM/deposit columns are possible from TV; share-count and equity **histories** do not exist in the scanner.

---

## 1. THE DCF VALIDATION TEST — the test the face has never had

**Question:** do `Exit ×`, `Hurdle`, `Req g`, `ROIC−WACC`, `Perp g` (and `Re-rate`, which I add — it is the band's one orthogonal column, −0.104 vs EV/EBITDA) actually rank forward returns within sector × market? Nobody has ever checked. The vdict tooltip honestly says so; this test decides whether that sentence gets deleted or made permanent.

### 1.1 Two routes, run in this order

**Route A — historical re-run (runs NOW, decides provisional keep/demote).**
Re-run the *live engine* historically on the valmodel-study panel:

* **Inputs per (symbol, fy):** revenue/FCF/EBITDA/debt/assets from `tv_hist.pkl`'s `_fy_h` arrays (verified present); EV = mcap + debt as the study built it; EBIT proxied by `net_income_fy_h` grossed up at the statutory rate (TV serves no EBIT/oper-income history — probed tonight) — sensitivity-check the proxy against `ebitda_fy_h − capex_fy_h`; ROIC = proxy-NOPAT / (debt + SEC year-end equity from `sec_book_cik.json`, 2015-2025); g0 = trailing revenue growth from the same arrays.
* **Engine:** import `_fade_path` / `terminal_value` / `implied_perp_g` / `implied_g0` from `pipeline/fetch_valuation.py` (`:628/:577/:591/:677`) — the point is to test the shipping model, not a reimplementation.
* **WACC:** rf from the historical 10Y (already in the study's `coe` construction), current 5y beta held constant per name. Stated limitation — but audit §2.2 measured rank stability under beta noise at Spearman 0.979-0.998, and this is a **rank** test.
* **Scoring:** identical to the study — score on 30 June of fy+1, forward 12m total return with dividends; within sector-year Spearman IC; **t of the eight yearly ICs (fy2017-2024) is the date-clustered statistic** (one IC per non-overlapping window ⇒ clustering by construction); Q5−Q1 in pp/yr.
* **Chronological split:** parameters/orientation frozen on fy2017-2020, verdict read on fy2021-2024. Report both halves; only the test half decides.
* **Multiplicity:** BH-FDR at q = 0.10 across the full grid — 6 metrics × 11 sectors (+ pooled) ≈ 72 tests. Pre-register the grid before running; no metric added after seeing results.
* **Expected samples:** ~13,407 eligible company-years, ~750-950 per sector-year cell in the big sectors; Utilities/Staples cells run 20-90 — report but do not headline cells under n=30.
* **Known biases, stated in the artifact:** survivorship (today's listings only — trims both tails), constant-beta WACC, EBIT proxy, EV without cash netting. All bias *level*, not ordering; the test is ordinal throughout.

**Route B — the pre-registered prospective test (the real one).**
`valuation_history.parquet` already snapshots all 18 metrics daily. Add forward returns from the dashboard's own close panel (`fetch_today_tv` history) — **not** more snapshots, they exist. Cohorts: monthly (22nd), horizons 3m/6m/12m; overlapping cohorts ⇒ **date-clustered (Newey-West by cohort) SEs mandatory**. First 3m readout ~2026-11-22; 12m readout 2027-09. Pre-register now, in this file: metrics = the 6 above, grouping = within sector × market, decision thresholds identical to Route A. Route B confirms or overturns Route A's provisional verdicts; Route A never gets to overrule Route B.

### 1.2 Decision rule per column (pre-committed)

| Column | If test-half IC t ≥ 2 after BH | If t < 2 (fails) |
|---|---|---|
| `Exit ×` | keeps percentile heat, verdict logic unchanged | **demote to context**: drop `implied_x_p` heat, tooltip gains "measured: no forward edge (IC x.xx, t x.x)" — same treatment candles got |
| `Re-rate` | promote per audit — it is the orthogonal one | keep as read-out (it is a fact about the price), kill any implicit edge claim |
| `Req g` / `Hurdle` | keep; re-quote in buckets not decimals (audit §2.2 stands regardless) | relabel "the argument to have with management" — explicitly an *interpretation* column; ⚠ language softened |
| `Perp g` | keep `>WACC` flag logic | fold into Exit × tooltip as secondary read; column stays (it drives vdict) but is stated non-predictive |
| `ROIC−WACC` | keeps "read this first" copy | keeps the column (it is an accounting fact, not a forecast) but loses the priority framing and `burns_capital` demotes from verdict to badge |
| vdict chips | may state measured base rates per chip | tooltip keeps today's "descriptive, no forward base rate" sentence verbatim, now with the measurement attached |

A **negative** significant IC on any column triggers investigation, not sign-flipping — pre-committing to that avoids the swing-score OOS sign-flip trap edge-lab already documented.

### 1.3 Also validated by the same harness
The §2 sector models (banks pair, EV/GP, Real-Estate warranted-book) re-run under the *same* split/clustering/BH regime before shipping — the study's published numbers were full-sample; the chronological-split version is the shipping gate. Cost: one script, `archive/valmodel-study/score.py` already computes per-year ICs; the split is a filter on its output.

---

## 2. Sector-specific valuation models — implementation spec

Fixes the measured holes: US Financials 662 rows / Real Estate 180 rows at 0% coverage; Utilities 24.7%, Health Care 33.9% `implied_x`. Canada amplifies it — Financials is 32% of that market's cap (`fundamentals.json` sectors block).

### 2.1 Routing (pipeline/fetch_valuation.py)
Replace the blanket `MASK_SECTORS = {"Financials", "Real Estate"}` (`:250`) with an industry-keyed route. `industry` is served by the scanner (probed tonight) and already flows through the universe (`engine_rotation.py:508`); add it to fetch_valuation's `COLS_BASE`. Routes and models exactly as VALUATION_MODEL_ASSESSMENT §11.2's table (bank / bdc / exclude-SPAC / insurer / assetmgr / lender / reit / developer / rdcf); preferred-line and dual-ADR filters mandatory before any book-based column ships (ZIONP/BBD are the proof cases).

### 2.2 The three model families and their inputs (all verified served tonight)

| Model | Fields | New derived | Validation route |
|---|---|---|---|
| **Banks: P/TBV + 7y-norm P/E, ROTCE gate** | `book_tangible_per_share_fq`, `return_on_tang_equity_fy`, `earnings_per_share_diluted_fy_h` | `ptbv`, `pe_n7`, `rote`, `val_score` | Route A re-scored with chronological split (§1.3); ships only if test-half t ≥ 2 (full-sample was t 3.41, +12.5pp/yr — margin is there) |
| **Staples + Health Care: EV/GP (+ payer-only div yield for Staples)** | `gross_profit_ttm` (`gross_profit_fy_h` for a 5y-norm variant), `dividends_yield_current` | `ev_gp`, `div_yield` | same; full-sample Staples pair t 3.70, HC t ≈ 1.3 — **HC may fail the split gate; if so it ships as a context column, no heat, no verdict** |
| **Real Estate: warranted book (ROE/ROTCE vs P/B), div-coverage gate** | `price_book_fq`, `return_on_tang_equity_fy`, `dividend_payout_ratio_ttm` (already pulled in fundamentals) | `pb`, `rote`, `warr_resid` (regression residual, NOT the (ROTCE−g)/(COE−g) formula — measured 0.190 vs 0.101) | same; full-sample t 2.59 |

Utilities (div yield + 5y-norm EV/EBITDA, full-sample t 3.29) and Energy (yield + P/CFO; `cash_f_operating_activities_ttm` already in fetch_valuation's pull) follow once the first three land.

### 2.3 Integration decisions
* **Sector-conditional Implied band** (VALUATION_MODEL_ASSESSMENT §9.5) — band header names the model in use; max face width stays 23 columns. This is the owner's design call to confirm.
* **Percentile treatment:** `val_score` = within-route percentile of the composite (rank-average of the two z-ranked metrics), one heat scale per route — never percentile the ingredients separately (the g-Gap double-count lesson, audit §3).
* **Verdicts:** banks get `Cheap vs returns` / `Rich vs returns` / `Low-return bank`; routed rows leave `vdict` fed by the route model, so §3's ladder rung 1 is this section.
* **Sector aggregate row:** a Financials median across five models is not a number — the sector row splits by route or drops (assessment §9.3); Sum/Sum discipline from the 2026-08-31 aggregate rebuild applies to any new multiple.
* **History from day one:** every new derived field joins `HIST_FIELDS` so `valuation_history.parquet` accumulates it — Route B must be able to test these columns the same way.
* **IT and Materials stay blank on purpose** with an explicit "no measured edge" label — full-sample best candidates t 0.90 / 0.71. Filling them would be decoration.

### 2.4 Coverage arithmetic (measured tonight, US)
Routing + EV/GP + warranted book fills ~1,676 of the 2,559 US rows currently at 0-34% coverage; ~357 IT/Materials blanks stay deliberately blank. Global effect is larger: 2,003 masked Fin/RE rows across 20 markets get their rung-1 model wherever the fields exist (TV serves the book/GP fields in every market — same scanner schema; coverage to be measured per market at build time).

---

## 3. Verdict-null fix — the fallback ladder

48.8% of rows have no read. The ladder gives every row the **best available** read, each rung honestly labelled — no rung fabricates a DCF where the model is undefined.

| Rung | Condition | Read produced | Rows it catches (measured) |
|---|---|---|---|
| 1 | routed sector (§2) | route verdict (`Cheap/Rich vs returns` …) | 2,003 (Fin/RE globally) |
| 2 | rDCF ran, no verdict fired | `Neutral` chip (explicit, instead of blank) — "model ran, no strong read" | ~675 |
| 3 | FCF ≤ 0, EV+revenue exist | `EV/Sales` context read vs sector median + `Pre-FCF` chip; loss-making biotech additionally gets the below-tangible-book **flag** (tail effect, IC 0.028 / Q5−Q1 +35pp — flag, never a ranked column) | ≤ 2,248 (dcf_ev+dcf_rev present on 50% of nulls) |
| 4 | quality inputs exist | `accruals`/`ocf_ebitda` quality-only read ("cash-backed" / "accrual-heavy") | 55% of nulls have accruals |
| 5 | nothing else | `No read` chip with the reason (FCF missing / mask / thin data) | 16 rows end here |

Rung 2 and 5 are copy + a `vdict_src` field; rungs 3-4 are ~30 lines in `verdict()` (`fetch_valuation.py:1484`). **Rungs 3-4 carry no forward-edge claim** — they are labelled context; only rung 1 rests on measured IC, and only after §1.3's split gate. Post-build acceptance test: null-verdict share ≤ 5% per market (from 30-62%).

---

## 4. Open audit items (6.2-6.6) — dispositions

| Item | Disposition | Detail |
|---|---|---|
| **6.2 Implied reinvestment rate** | ADOPT — column | Already computed in the modal (`web/app.js:8111-8113`: `rr = g / roic`); promote `req_g0/roic` to a pipeline field + column, red > 100%. Zero new data. Validation: it is an *identity*, not a signal — no IC gate needed; it ships as context, no heat. |
| **6.3 Terminal spread WACC−g_t** | ADOPT — promote | `g0_thin` exists (1,881 rows) attached to Req g only (`fetch_valuation.py:1533`). Emit `wacc - gbar` as a Confidence-band column; it is the fragility statistic FDep was standing in for. Identity ⇒ no IC gate; context, absolute thresholds (red < 3pp). |
| **6.4 Interest coverage** | ADOPT — US-only, **blocked on the norm_sym fix** | TV serves no interest expense in any market (probed tonight). EBIT_ttm (pulled) ÷ SEC interest ladder (`SEC_FLOW` `:315`). Lands near cod_eff's coverage (~35% US). Non-US stays blank with the reason in the tooltip. Context column; credit verdicts stay badges. |
| **6.5 Net dilution** | ADOPT — cheaper than the audit thought | `buyback_yield` is **already pulled** (`fetch_fundamentals.py` COLS_BASE) — it is net share-count change as a yield, sign included. Surface it on the Capital face next to SBC (join from fundamentals.json, zero new fetch). TV's share-count *history* does not exist (probed); no need — the field is the delta. Validation: descriptive; if a ranked version is ever wanted it enters the §1 grid first. |
| **6.6 Growth percentile for Req g** | ADOPT — lookup table | The audit's §4.7 SEC revenue-CAGR distribution becomes a static JSON (bucket → percentile); cell shows "requires p94 of realised 7y growth". Recompute the table annually. No IC claim — it converts units, it does not predict. |
| **FDep relabel** | ADOPT — finish it | Tooltip already reframed as structure ("largely a fact about the VALUATION" `web/app.js:8287`); remaining: stop calling the ⚠ "low confidence" (`lowconf` fires on 58% of covered rows — that is a fact-of-structure marker, not a filter), rename the flag `terminal-heavy`, and let 6.3's spread carry the fragility duty. |
| `rev_g` fillna(0.05) | ADOPT — small fix | 405-row invented input (`fetch_valuation.py:774`): null instead, or flag `g0_imputed` and exclude from percentiles. |

---

## 5. Data adds from TV scanner — shortlist (all availability verified live tonight, one probe call)

| # | Field | Use | Feeds |
|---|---|---|---|
| 1 | `industry` | Financials/RE routing key | §2.1 |
| 2 | `book_tangible_per_share_fq` | P/TBV | banks, BDC P/NAV |
| 3 | `return_on_tang_equity_fy` | ROTCE gate; warranted book | banks, REITs |
| 4 | `earnings_per_share_diluted_fy_h` | 7y-normalised P/E (20y array) | banks; Graham-on-normalised for lenders |
| 5 | `gross_profit_ttm` | EV/GP | Staples, HC, Industrials secondary |
| 6 | `gross_profit_fy_h` | 5y-norm EV/GP variant; margin-trend context | same |
| 7 | `ebitda_fy_h` | 5y-normalised EV/EBITDA | Utilities |
| 8 | `dividends_yield_current` (into valuation.py; fundamentals already pulls it) | payer-only DDM legs — **blank for non-payers, never zero** (zero-filling halves the IC, measured) | Utilities, Staples, Energy, Comm Svcs |
| 9 | `price_book_fq` / `book_value_per_share_fq` | P/B for warranted-book regression | REITs, developers |
| 10 | `total_shares_outstanding_fundamental` | per-share bridge for the history arrays; sanity-check vs `buyback_yield` | §4 6.5 |

All ride the existing nightly scanner call — zero new HTTP, zero billing. **Rejected from the shortlist:** every bank-specific field probed (deposits, NIM, NPLs, efficiency ratio) — not served; interest expense — not served; share-count/equity/oper-income histories — not served.

---

## 6. Copy fixes (exact locations)

1. `web/index.html:144` (▦ Fundamentals face tooltip) — "US names only." is false: fundamentals.json carries 10,087 names / 20 markets. Replace with the sector-percentile caveat that surprise/estimate columns are US-dense.
2. `web/index.html:150` (◆ Capital face tooltip) — same "US names only" falsehood; also "blank where free cash flow is not positive" becomes wrong once §2 routes ship — reword to name the per-sector model.
3. `web/app.js:4901` (`avoidWhy`) — still says "CoD itself divides interest on ALL indebtedness by long-term debt only", contradicting the fixed tooltip at `:8328` which documents the full-book scaling. Delete the stale sentence; keep the 2%-coverage warning for `cod_marg`/Spread.
4. `CAPITAL_TAB_GUIDE.md` — gains the per-route section (assessment §11.4) and drops remaining g-Gap references once §2 ships.
5. Cache buster: any app.js/index.html edit bumps `?v=` (standing rule).

---

## 7. ADOPT / REJECT

**ADOPT** (ranked by value): ① §1 validation test, Route A now + Route B pre-registered (it gates everything else's claims); ② banks routing + P/TBV+normP/E (fills the largest hole, best evidence on the platform); ③ verdict ladder §3 (48.8% → ≤5% null); ④ Real Estate warranted-book + Utilities pair + Staples EV/GP; ⑤ audit items 6.2/6.3/6.5 (identities, near-free); ⑥ 6.4 interest coverage after the norm_sym fix; ⑦ 6.6 growth percentile; ⑧ copy fixes §6; ⑨ `rev_g` imputation flag.

**REJECT** (each with the measured reason): forward-DCF fair-value column (ranks the assumption generator — established twice); variable horizons (four options measured, META case disqualified it, `fetch_valuation.py:138-154`); filling IT/Materials with any model (best t 0.90/0.71 — noise); mid-cycle P/E for Industrials (IC 0.005, t 0.13); P/AFFO for REITs (FFO in no available feed — 3,771 fields checked in the study); reserve NAV for Energy (no 1P/2P feed; book stand-in t 0.87); PTRS/real-options for biotech (licensed data); SOTP (no segment feed); LBO floor (no ranking output); TV bank-fundamental columns (fields not served — probed tonight); zero-filled dividend yield (halves the IC); formula warranted P/TBV (0.101 vs 0.190 for the regression); ranking the biotech below-tangible-book signal (tail effect — it is a flag); any new data vendor (house rule; nothing here needs one).

## 8. Build order & gates

| # | Item | Gate before shipping |
|---|---|---|
| 0 | norm_sym one-liner (task chip filed; outside this lane's write scope) | next run shows cod_marg/sbc_rev > 0 |
| 1 | Route A validation run + artifact | pre-registered grid; results recorded in this file's family regardless of outcome |
| 2 | §6 copy fixes + §4 identity columns (6.2/6.3/6.5, FDep relabel) | `.deploy-hold`; owner review at :8799 |
| 3 | Banks route (+filters) | Route A split-gate t ≥ 2 on banks pair; round-trip nightly assertion extended to routed rows |
| 4 | Verdict ladder | null-share ≤ 5%/market acceptance test |
| 5 | RE / Utilities / Staples routes; sector-row split decision (owner call) | same split gate per route |
| 6 | 6.4 interest coverage; 6.6 percentile | SEC family live again |
| 7 | Route B first readout (2026-11-22) → confirm/overturn provisional demotions | pre-registration above |

Everything above is one nightly scanner call's worth of new fields, zero new vendors, zero usage billing.
