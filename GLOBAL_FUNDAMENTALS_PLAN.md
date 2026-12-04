# Fundamentals + Capital → all 7 markets

Plan, 2026-08-23. Nothing built yet — awaiting approval.

## Verdict

**One website supplies everything: the TradingView scanner.** It covers all seven
markets at 93–100% fill, India included. India needs no separate source, and
**Zerodha cannot supply it in any case** — Kite Connect has no fundamentals
endpoint (verified against kite.trade/docs/connect/v3: User, Orders, GTT, Alerts,
Portfolio, Quotes, WebSocket, Historical candles, Postbacks, Mutual funds, Margins,
Publisher — no financial statements, no ratios, no market cap).

The work is not data acquisition. It is six correctness fixes that the current
US-only code hides.

## Source map

| Layer | Source | Verified |
|---|---|---|
| Fundamentals + Capital columns | TradingView scanner REST, per-market endpoints: `scanner.tradingview.com/{america,india,japan,korea,hongkong,taiwan,canada}/scan` | 7/7 live, this session |
| Field catalogue | Identical on every endpoint — 3,771 fields, **zero** difference US vs India | `/metainfo` diffed |
| Per-market risk-free rate | TradingView `TVC:{US,IN,JP,KR,HK,TW,CA}10Y` | all 7 resolve |
| FX (USD normalisation) | existing `data/fx_series.parquet` via `common.usd_divisor()` | in place |
| SBC + marginal-vs-legacy cost-of-debt spread | SEC XBRL `frames` — **stays US-only** | no TV field exists |

Flat-subscription / free sources only. No per-use billing, no Yahoo.

## Measured coverage at a $300M-equivalent floor (FY fields)

| Column | US | India | Japan | Korea | HK | Taiwan | Canada |
|---|---|---|---|---|---|---|---|
| effective_interest_rate_on_debt_fy | 96.0 | 93.5 | 93.1 | 98.4 | 98.4 | 97.8 | 92.9 |
| return_on_invested_capital_fy | 99.1 | 97.7 | 99.5 | 98.4 | 97.3 | 99.0 | 98.5 |
| total_assets_fy / total_equity_fy | 99.8 | 99.9 | 100.0 | 99.5 | 99.7 | 99.4 | 99.8 |
| free_cash_flow_fy | 99.5 | 99.5 | 100.0 | 99.3 | 99.3 | 99.3 | 99.8 |
| receivables_turnover_fy | 85.1 | 94.5 | 94.3 | 94.9 | 93.9 | 95.4 | 86.2 |
| sloan_ratio_fy (accruals) | 99.5 | 99.8 | 100.0 | 99.1 | 99.3 | 99.3 | 99.1 |
| eps_forecast_next_fy | 87.0 | 79.7 | 81.0 | 75.8 | 77.6 | 61.4 | 84.7 |

Rows added: ~3,510 US → ~8,200 across seven markets.

## The six changes that are actually the work

### 1. TTM → FY fallback ladder, with a per-row basis flag
India's *quarterly* balance-sheet and cash-flow fields are empty — `total_assets`
11.3%, `free_cash_flow_ttm` **1.3%** — because SEBI does not require a quarterly
balance sheet. The annual twins are 99.5–99.9%. Japan's `free_cash_flow_ttm` is
27.6% vs 100% on `_fy`; Hong Kong's is 69% vs 99%.

Fix: request TTM *and* FY, prefer TTM, fall back to FY, and record which basis the
row used — the pattern `cod_basis` already uses in `fetch_valuation.py`. Income
statement stays TTM-fresh everywhere (India P&L is 91–95% on TTM); only the
balance sheet and cash flow fall back.

**Honest limit to print on the tab:** for India and Japan the balance-sheet and
cash-flow half is annual, fiscal-year-end March, so it runs ~5 months stale in
August and ~11 months by the following March.

### 2. India sector taxonomy — a live bug, not just a gap
India is the **only** region in `universe.csv` still on TradingView's raw
taxonomy (`Finance`, `Producer Manufacturing`, `Electronic Technology` — 21
values). The other six are GICS-11. Consequence: `MASK_SECTORS = {"Financials",
"Real Estate"}` never fires for India, so **135 Indian financials would render
EV/Sales, gross margin, ROIC and net-debt/EBITDA** — precisely the noise the mask
exists to suppress.

Fix is one remap through the existing `INDUSTRY_GICS` (128 industries). Measured:
only 18 of 524 India rows fail to map, and all 18 are ETFs, which a fundamentals
screen drops anyway.

### 3. Per-market model constants — four constants × seven markets
The reverse DCF is currency- and country-specific in four places, all currently
hard-coded to the US:

- `RF` — `^TNX` only. An INR cash flow discounted at the UST yield is wrong by
  ~2pp. Fix: per-market `TVC:*10Y`, added to `engine_macro.INSTRUMENTS` (which
  already maps `^TNX → TVC:US10Y`).
- `ERP = 5%` — the US number. Needs a per-market equity risk premium.
- `TERMINAL_BAR = 4%` — a single perpetual growth bar cannot be right for both
  Japan (~2% nominal) and India (~10% nominal). Per-market bar, tied to nominal GDP.
- `tax = 0.21` in `roic_net()` — US federal. Statutory rates: India 25.2%, Japan
  30.6%, Korea 26%, HK 16.5%, Taiwan 20%, Canada 26.5%. At 21% everywhere, Japanese
  and Korean ROIC is overstated and Hong Kong's understated.

These four are assumptions and must be surfaced in the tab description, per the
existing rule that every DCF constant is stated on the page.

### 4. Percentile pooling = sector × market (measured, not asserted)
Median P/B *inside a single sector*, by market:

| Sector | Japan | HK | Canada | Korea | US | Taiwan | India |
|---|---|---|---|---|---|---|---|
| Health Care | 1.61 | 2.52 | 1.17 | 3.79 | 3.89 | 2.89 | **6.51** |
| Financials | 1.13 | 0.60 | 0.84 | 0.88 | 1.41 | 1.40 | **2.21** |
| Industrials | 1.43 | 1.31 | 2.23 | 3.02 | 3.26 | 3.60 | **6.15** |

A 4× spread inside one sector. Pooling percentiles globally would paint every
Japanese and Hong Kong name green on value and every Indian name red — a country
bet wearing the label of stock selection.

So: percentiles pool **within sector × market**, extending the tab's existing
design rule one dimension. Viability checked — of 77 populated sector×market
cells only 5 fall under the `MIN_SECTOR_N = 8` shading floor, covering 25 rows of
10,639, so the thin-cell guard barely bites.

Recommended addition: a **second, clearly-labelled global-sector percentile** so
the cross-market question ("is this cheap against its global peers") is still
answerable — as an explicit toggle, never blended into the per-market shade.

### 5. Currency normalisation
`market_cap_basic`, EV and revenue come in listing currency. Ratios are
currency-neutral and need nothing; absolute levels need `common.usd_divisor()`,
already used by the liquidity gate. Without it the $300M floor means $2M in Tokyo
and $210k in Seoul.

### 6. Front-end
Smaller than it looks — the merge is by `row.symbol` and is already
region-agnostic; `mergeFundamentals()` needs no change if intl rows are keyed by
universe symbol (`RELIANCE.NS`, `7203.T`, `005930.KS`). What changes:
- delete the US-only gate in `rotFundLeadHtml()` (app.js:5549)
- sector-aggregate board becomes per-market
- rewrite the two long descriptions that say "US only for now"
- basis badge (TTM vs FY) on affected cells
- bump `?v=` in `index.html`

File growth: `fundamentals.json` 2.9MB → ~6.8MB, `valuation.json` 2.0MB → ~4.7MB.
Both lazy-loaded on first toggle and gzipped by Cloudflare (~1.5MB on the wire).
Acceptable; shard per region only if load time actually degrades.

## Bonus found while probing

`fetch_us_fundamentals.py` states Piotroski F-score and Altman-Z "are all absent"
from TradingView. The fields exist under different names — `piotroski_f_score_fy`
is **74.4%** populated on the US tape (58–92% elsewhere), which would replace the
hand-rolled 6-of-9 `f_score`. `altman_z_score_fy` is 3–11% everywhere and stays
dropped. Worth doing, but separately — it changes an existing US column.

## Phasing

| Phase | Content | Risk |
|---|---|---|
| 1 | India GICS-11 remap + per-market constants + `TVC:*10Y` into macro | low, isolated |
| 2 | `fetch_us_fundamentals.py` → `fetch_fundamentals.py`, multi-market + TTM/FY ladder | medium |
| 3 | `fetch_valuation.py` multi-market; SEC block stays US-only | medium |
| 4 | Front-end de-gating, per-market sector board, descriptions | low |

Phases 1–3 are independent of 4 and can run as parallel agent lanes; phase 4
serialises through the main session since it is all one file (`web/app.js`).

Cron: both scripts already run in `run_all.sh` (L34–35) and
`run_close_refresh.sh` (L76–77). Non-US fundamentals move quarterly, so they
belong on the 06:15 SGT settled-close run only — no new job needed.

## What this will NOT deliver

- SBC and the marginal-vs-legacy cost-of-debt spread stay **US-only** (no TV
  field, and no non-US equivalent of SEC XBRL frames). Non-US rows show the
  effective rate only.
- Still a **snapshot**. No point-in-time history, so nothing here becomes
  backtestable — the same limitation the US version already carries.
- India/Japan balance-sheet and cash-flow columns are annual, not quarterly.
