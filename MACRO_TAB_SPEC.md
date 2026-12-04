# Macro tab — design spec v1 (2026-09-03)

Owner goal: one holistic macro tab that compares the 20 covered markets on economic and fundamental parameters,
shows CHANGES over selectable horizons (is borrowing cost rising? is growth slowing? is debt building?), and
absorbs the FX and Macro-gauge tabs as secondary faces. Refined prompt and inventory: MACRO_TAB_STATE.md.

## 1. Information architecture
Nav: "Countries" → **Macro** (hash `#macro`; `#countries`, `#fx`, `#macro-old`/existing macro hash keep resolving).
Faces (segmented control under the tab title; one face at a time; remembered in localStorage):
- **🌐 Countries** (primary, default) — the country board, reworked (§2).
- **💱 FX** (secondary) — the existing FX board + pairs table, unchanged inside, sharing the tab's horizon chips.
- **📊 Gauges** (secondary) — the existing Macro tab (risk gauges, regime ratios, credit, rates, futures,
  commodities, per-country blocks), unchanged inside.
The FX and Macro nav entries disappear; their renderers are called by the Macro tab's face switch.

## 2. Countries face — layout
Row A (toolbar): search · watchlist/region · **Family segmented control: Summary | Macro | Performance |
Fundamentals | Capital** (mutually exclusive; replaces the additive ▦/◆ buttons) · Own mix / World mix ·
Filtered / Full tape · Weighted / Typical · Sector grid / Plot · Briefing · Reset.
Row B (horizon): **Δ horizon chips 1D · 1W · 1M · 3M · 6M · 12M · 24M · 36M · 48M · 60M** (state
`macroHorizon`, default 1M, shared with the FX face) + a **Show: Level | Δ | Level+Δ** toggle (default
Level+Δ: each daily-series cell shows the level with the change beneath it; Δ shows change only, heat-shaded).
Row C (verdict strip, §4).
Grid: Market identity columns fixed (Market · # · Mkt cap · Cap/GDP · World %) then the family's bands.

### Family → bands (COLUMNS chips within a family stay toggleable)
- **Summary**: one headline column per family: ROIC−WACC · Perp g vs bar · Accruals · Breadth (Demanding) ·
  10Y (level + Δ) · 10−2 · CPI (level + Δ12M) · GDP g (level + Δ12M) · Govt debt (level + Δ36M) · FX vs USD (Δ horizon).
- **Macro**: Growth (GDP $tn, real g, GDP/head, + new: q/q, industrial production, retail sales, PMI where served) ·
  Prices (CPI, core CPI, PPI, policy rate, real policy rate) · Labour (unemployment, wages where served) ·
  External (current account % GDP, trade balance, FX reserves, external debt % GDP, FX vs USD Δ) ·
  Fiscal (govt debt % GDP, budget balance % GDP) · Money & credit (household debt % GDP, private debt % GDP, M2 g
  where served) · Sovereign curve (1Y 2Y 5Y 10Y 30Y, 10−2, real 10Y) · Sentiment (consumer / business
  confidence where served). Exact list = the series that resolve in MACRO_SERIES_PROBE.md (§5 appended when known).
- **Performance**: the existing performance bands. **Fundamentals**: existing. **Capital**: existing
  (Return on capital · Expectations · Earnings quality · Breadth · Rate inputs).

### Change semantics (engine computes, UI only renders)
- Daily series (sovereign tenors, FX, policy rate as a step series): Δ over the selected horizon in **bp** for
  yields, **%** for FX; heat = red when borrowing cost / currency weakness rises, green when it falls; the
  60M chips need ≥5y history — cells show "—" with a tooltip "history starts YYYY-MM" until the seed covers it.
- Monthly/quarterly/annual series (CPI, GDP g, unemployment, debt ratios, current account…): Δ vs the value
  **N months ago on the series' own calendar** (12M / 24M / 36M / 60M chips map to 1y / 2y / 3y / 5y ago; 1D…6M
  chips show the latest print's change vs the previous print, labelled "vs prior print"). Units: pp.
- Every cell tooltip: as-of date of the level, the comparison date, both values, source symbol.
- Sort on any Δ column; the family header shows the active horizon ("Δ 3M").

## 3. Data contract — web/data/country_macro.json v2 (lane P)
```
{"as_of": "...", "horizons": ["1D","1W","1M","3M","6M","12M","24M","36M","48M","60M"],
 "series_meta": {"<key>": {"label","unit","cadence":"daily|monthly|quarterly|annual","source":"TVC:{ISO}10Y",
                           "family":"curve|growth|prices|labour|external|fiscal|credit|sentiment","verified": true}},
 "rows": [{"market":"US", ..., "<key>": level, "<key>_asof": "YYYY-MM-DD",
           "<key>_chg": {"1D": x, "1W": x, ...}, "<key>_chg_basis": {"1D": "YYYY-MM-DD", ...}}]}
```
History store: `data/macro_history.parquet` (long: date, symbol, close) seeded once via tv_ws_history.pull_daily
(detached, ~2600 bars) and appended nightly by the fetcher (last 10 bars upsert, never raises). Existing
fields keep their names so the current UI does not break before lane U lands.

## 4. Verdict strip (owner directive: lead with a verdict + ranked shortlist)
Three ranked lines computed by the engine for the active horizon (UI picks the horizon):
- "Borrowing cost rising fastest: <mkt> +X bp 10Y (Δ3M) · <mkt> · <mkt> — falling: <mkt> −Y bp"
- "Inflation cooling most: <mkt> −X pp CPI (12M) · … — heating: …"
- "Debt building: <mkt> +X pp govt debt/GDP (36M) · … — deleveraging: …"
plus the existing three value lines (ROIC−WACC, least demanding, fewest burning capital) on the Capital family.

## 5. Series catalog (from MACRO_SERIES_PROBE.md, 2026-09-03)
Probe: 91 ECONOMICS/TVC series resolved for the 20 markets; NOTHING on the ECONOMICS feed is daily (weekly at best),
only TVC tenors are daily → 1D/1W chips are meaningful for the curve and FX only; periodic rows read "vs prior print"
on the short chips and "vs N years ago" on 12M…60M. 6 of 7 spot checks matched published figures exactly.
v2 additions (coverage /20): curve 03Y + 20Y (17) · growth GDPQQ (20), IPYY (20), RSYY (19) · prices CIR core CPI (18),
PPIYY (20), real policy (derived) · labour YUR youth unemployment (19), WG wage growth (14) · external CAG current
account % GDP (20), TOT terms of trade Δ only (20), FER reserves % change only (20), EDTGDP cross-check (6) · fiscal
GBP budget balance % GDP (20, verified exactly — the board's biggest gap), GSG govt spending % GDP (16) · credit PDG
private debt % GDP (16), BLR bank lending rate (16), M2 % y/y only (20) · sentiment CCI, BCOI as 5y z-scores only.
Traps kept out: BCOI is NOT a PMI outside the US (UK −36 vs real PMI 51.7); no per-country PMI exists on the feed;
CCR = consumer credit, not a credit rating; WAG/CU/HPI/LEI mix units across countries; every absolute (CA, M2, CBBS,
GBV, GFCF, FER) inherits the external-debt currency ambiguity → ratios or % changes only. India has the thinnest
history (UR from 2018-11; no RSYY/CIR/PDG). symbol-search.tradingview.com/symbol_search/v3 is the discovery tool.
