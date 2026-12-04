# Competitor Analysis ▸ Financials — spec (2026-10-01)

## The refined prompt (what is being built)

Add a **Financials** sub-tab to Competitor Analysis (Overview · Financials · Charts · Peers · Bonds) that answers,
for any of the 16.5k listings on the cockpit, three questions in this order:

1. **Is the business healthy and which way is it going?** — a one-line verdict first, then six tiles: revenue
   growth (YoY · QoQ · 3-year CAGR), EPS growth, margins (gross · EBITDA · net, with the change against the
   same quarter a year ago), free cash flow (margin and conversion of earnings into cash), balance sheet
   (net cash or net debt, ND/EBITDA, debt/assets, current ratio) and shareholder returns (dividends, buybacks).
   Each tile carries a 12-quarter sparkline, so the trend is visible without reading a table.
2. **What do the raw numbers look like over the last 3 years, quarter by quarter and year by year?** — six
   charts (revenue + YoY%, net income + margin, EPS + YoY%, margins, free cash flow vs capex, assets vs debt)
   and three statement tables (income, balance sheet, cash flow) in a Quarterly · Annual · Trailing-12-month
   view, with YoY and QoQ growth rows under revenue and EPS, in the reporting currency or USD. A fourth
   table shows the latest quarter and latest fiscal year side by side with every statement line the source
   carries (operating income, R&D, cash, equity, current assets/liabilities, operating cash flow, capex,
   dividends paid, buybacks, shares, employees).
3. **What has the company itself said about the next quarter and year?** — an Outlook card: the company's
   own guidance (metric · period · range · source link · date), and separately, clearly labelled, what the
   Street expects (TradingView's next-quarter / next-year revenue and EPS, with the growth those numbers
   imply, and last quarter's actual against the estimate).

Peer context stays where the Peers/Charts tabs already put it; this tab adds a one-line "vs peers" strip
(rank within the peer set on revenue growth, EPS growth, FCF margin and leverage) so the two views agree.

## Sources — what was checked, what was chosen

| Source | Coverage | Verdict |
|---|---|---|
| **TradingView scanner, history arrays** (`_fq_h` 32 quarters · `_fy_h` 20 years · `_ttm_h` 8) | all 22 markets, same 31 fields everywhere: revenue, gross profit, EBITDA, net income, diluted EPS, free cash flow, capex, total assets, total debt (+ annual DPS, basic EPS) | **Backbone.** One anonymous call per 400 tickers, no auth, no billing, consistent across markets. Companies that report half-yearly (CK Hutchison, many HK/SG names) have no quarterly arrays — annual + TTM are shown and the page says so. |
| TradingView scanner, latest scalars (`_fq` / `_fy` / `_ttm`) | operating income, cash, equity, liabilities, current assets/liabilities, operating/investing/financing cash flow, dividends paid, net buybacks (TTM), R&D, shares, employees, ROE/ROA | **Latest-statement table.** No history for these lines from TradingView. |
| TradingView estimates (`*_forecast_next_fq/fy`, `*_estimate_fy`, surprise %) | revenue/EPS next quarter and year; EBITDA/NI/FCF/capex for the fiscal year | **Street column of the Outlook card**, labelled as estimates. Not company guidance. |
| **SEC XBRL company-facts API** (`data.sec.gov/api/xbrl/companyfacts`) | US filers only; every tag with full history (operating income, OCF, capex, equity, cash…) | Verified working (Apple: 503 tags). **Phase 2**: fills the history gaps for US names. Tag heterogeneity (Revenues vs RevenueFromContractWithCustomer…) and Q4 derivation (FY − 9M) make it a separate build. |
| Other regulators (NSE/BSE, HKEX, EDINET, DART, MOPS, TWSE) | per-market, HTML/PDF, no common schema | Not machine-readable at the cockpit's scale. TradingView already normalises them. |
| IBKR `reqFundamentalData` (Refinitiv statements) | global, needs the Gateway up, ≤100 requests | Possible enrichment for watchlist names later; not a backbone (Gateway is often down). |
| **Company guidance** | official press releases / 8-K Ex-99.1 / results decks / calls | Not structured anywhere free. Written by researcher agents from the official source, with link + date, into `web/data/company_guidance.json` (same model as the business profiles). First wave = the owner's watchlist names; "no guidance on file" otherwise. |

## Design decisions
- Statement data ships as **256 shards** (`web/data/fin/<2 hex>.json`, FNV-1a of the cockpit symbol), ~150 KB
  each, fetched lazily when the tab opens — the Markets tabs never load them. 16 quarters (12 shown + 4 for YoY),
  6 fiscal years, 8 TTM points. Index: `web/data/fin/_index.json`.
- Values are stored in the **reporting currency** (TradingView converts to the listing currency) with the
  per-company units-per-USD rate, so the page can toggle USD without a second fetch. EPS/DPS to 4 dp.
- Fiscal labels follow TradingView's own convention (Toyota's year to Mar-2026 is "FY2025", as in Japan); every
  quarter is labelled both ways: "Q1 FY25 · Jun-26".
- **Inverted framing kept** ([[no-fair-value-columns]]): no fair values, no price targets. Street numbers appear
  only as "what is expected to be delivered", beside what the company guided and what it delivered last quarter.
- Banks / insurers (sector Financials): EBITDA, FCF and net-debt tiles are replaced by ROE, equity/assets and
  the income lines that mean something for a book business.
- Refresh: `pipeline/fetch_financials.py` runs in the settled-close job after `fetch_valuation.py` (statements
  move quarterly; the Street numbers daily). Shards whose content did not change are byte-identical, so
  Cloudflare's hash dedupe uploads only the changed ones.
- Guidance: `pipeline/build_company_guidance.py plan|merge|status` + brief `state/briefs/guidance.md`; agents
  write `state/guidance/out/gNN.jsonl`; merge writes `web/data/company_guidance.json`.

## Files
- `pipeline/fetch_financials.py` (new) → `web/data/fin/*.json`
- `web/company_fin.js`, `web/company_fin.css` (new; global `FIN`, `fin*`)
- `web/company.js` (4 anchored edits: CV_SECS, pane, repaint hook, pane-show hook) · `web/index.html` (links + ?v=)
- `pipeline/public_assets/_headers` (no-cache for the two new files) · `run_close_refresh.sh` (one step)
- `pipeline/build_company_guidance.py`, `state/briefs/guidance.md` → `web/data/company_guidance.json`
- Checkpoint: `FINANCIALS_STATE.md`
