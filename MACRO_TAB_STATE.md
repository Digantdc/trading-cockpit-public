# MACRO TAB engagement — state + resume protocol (started 2026-09-03)

Resume rule: read THIS file only; never replay a transcript. Lanes write `state/LANE_<X>.md` (≤25 lines).
Localhost only (`.deploy-hold` stays). Cache-bust `?v=` on every app.js/styles.css edit.

## Refined prompt (owner ask 2026-09-03, made precise)
1. RENAME + MERGE: the Countries tab becomes **Macro**. The existing FX tab and Macro (gauges) tab fold into it as
   secondary faces. Primary face = the country comparison board.
2. CHANGES, NOT JUST LEVELS: every sovereign tenor (1Y/2Y/5Y/10Y/30Y, 10−2, real 10Y) and every macro series
   (GDP growth, CPI, policy rate, unemployment, government / household / external debt, and whatever else
   TradingView serves) gets a change over a selectable horizon — the FX board's 1D…60M ladder for daily
   series, "vs 1y / 3y / 5y ago" for monthly/quarterly/annual series — so the board answers "is this country's
   borrowing cost rising, is growth slowing, is debt building".
3. UNCLUTTER: ▦ Performance / ▦ Fundamentals / ◆ Capital on the country board become mutually exclusive
   faces (plus a compact Summary face with the headline column from each family) instead of additive bands.
4. UNDERSTAND FIRST: report what the Countries tab already holds (series, source symbol, cadence, caveats),
   then FX and Macro, before adding data.
5. EXTEND: probe TradingView ECONOMICS/TVC for additional per-country series (growth, prices, labour, external,
   fiscal, money & credit, sentiment, curve tenors), verify against published figures, add the ones that
   resolve for most of the 20 markets with usable history.
6. PERSPECTIVE: lead with a verdict strip (which markets' borrowing costs are rising fastest, where inflation
   is falling, where debt is building) — a ranked read, not only a grid.
7. Token efficiency + speed: parallel lanes, detached history seed, compact prompts, state files.

## What the tabs hold today (from code, 2026-09-03)
- Countries board (`pipeline/fetch_country_macro.py` → web/data/country_macro.json, nightly): 20 markets (ISO map);
  ECONOMICS:<ISO>{GDP, GDPYY, GDPPC, IRYY, INTR, GDG, HDG, ED, UR, BOT} → gdp_usd, gdp_yy, gdp_pc, cpi_yy, policy,
  govt_debt_gdp, hh_debt_gdp, ext debt (currency-basis rule), unemp, balance of trade; TVC:<ISO>{01Y,02Y,05Y,10Y,30Y}
  → curve, 10−2, real 10Y (03M is a price — excluded). Sanity BANDS drop out-of-range values. Levels only, no history.
  Traps recorded in memory tv-economics-series-traps (GDPD = deflator; ED mixed currencies).
- gdp.py → gdp.json (World Bank, annual); fetch_world_cap.py → world_cap.json (cap/GDP, coverage); company
  aggregates (ROIC−WACC, expectations, earnings quality, breadth, rate inputs) come from the Companies rows.
- FX tab (`engine_fx.py` → fx.json; data/fx_series.parquet 27 ccy per-USD daily since ~2024, reseeded from TV;
  data/fx_yields.parquet 1Y/2Y yields for 26 ccy since 2022-10 for carry): cross-rate board with the 1D…60M
  horizon chips (`state.fxHorizon`), ~22 pairs vs USD/SGD/INR with momentum, range, vol, stretch, trend, carry.
- Macro tab (`engine_macro.py` → macro.json; data/macro_series.parquet 54 symbols): risk gauges, regime ratios,
  credit (HYG/LQD), rates (2Y/5Y/10Y US), futures, commodities/crypto, per-country FX + index blocks
  (KR/TW/JP/HK/IN), India index/sector blocks; pct_over/pts_over horizons; sparklines.

## Lanes
- D  data probe (TV series catalog + history depth + verification) → MACRO_SERIES_PROBE.md (agent, running)
- R  UI reconnaissance map of Countries/FX/Macro renderers (agent, running)
- P  pipeline: sovereign + macro history seed (detached), nightly append, changes per horizon → country_macro.json v2
- U  UI: Macro tab (rename, faces, exclusive toggles, horizon selector, change columns, verdict strip)
- Main: spec (MACRO_TAB_SPEC.md), verify localhost, memory, reply.

## Status
- [x] D (MACRO_SERIES_PROBE.md + scratchpad macro_probe/{SERIES_CATALOG.json, hist.parquet 352 symbols}) · [x] R (map in scratchpad MACRO_UI_MAP.md) · [x] spec v1 (MACRO_TAB_SPEC.md) · [x] P (state/LANE_MACRO_P.md) · [x] U (state/LANE_MACRO_U.md) · [x] verify (browser: Countries Macro/Summary/Performance families, FX face, Gauges face, console clean) · [ ] reply · [ ] owner review → publish
Recon finding: the three faces are ALREADY exclusive in code (rotCountryHtml 8138); the width came from the `+ Macro` chip appending eco/crv/dbt bands to every face → Macro becomes its own family + a Summary family.
- 2026-09-03 ~14:40 SGT: usage limit killed lanes P and U mid-verification. On disk: macro_history.py + parquet seeded (644/700
  symbols), run_all.sh append hook, fetch_country_macro.py v2 → country_macro.json with series_meta (40) + verdicts; UI edits
  landed (index.html nav "Macro" three faces, app.js?v=352 / styles.css?v=165). Resume = verify feed + browser, then fix gaps.
- [x] PUBLISHED 2026-09-03 (owner: "push it on markets.digantdc.com"): .deploy-hold released, deploy_public.sh OK (86 files uploaded), live checks passed on markets.digantdc.com — app.js?v=352, nav Model Hub + Macro, mrm_models 18/11/6 decisions, mrm_docs served, country_macro 40 series.
- 2026-09-03 fix (app.js?v=355, published): the country board ignores the Shortlist filter (boardRows skipShort) — with a 41-name shortlist active the live Macro tab had collapsed to two markets. The table below the board still honours the shortlist; the '<n> of 10,900 companies aggregated' header still counts the filtered table rows (wording only).
- 2026-09-23 (app.js?v=425): sixth Macro face 🏦 Bonds — tab id 'mbonds', face id 'bonds', route #macro/bonds; virtual tab (sources: rotation) drawn by macroBondsHtml() into #custom-top: one row per market from bonds_by_symbol.json total rows (22 markets + pinned 'All markets'), Coverage % / Debt/Cap % joined to rotation.json regions{n,cap}, Govt 10y joined to country_macro.json c_10Y, optional Dur/DTS when the pipeline serves wt_dur/wt_dts; own sort state (state.mbondsSort, data-mbsort), legend 'mbonds', segment board 'macro:bonds'. No CSS change.
- 2026-09-25 (app.js?v=428 / styles.css?v=189, PUBLISHED): ▦ Market × sector is now the Macro HOME face — face id 'sectors', alias tab 'msectors' (state.tab 'rotation' + rotCountry + rotCtryGridFace), route bare #macro (Countries moved to #macro/countries; #countries still resolves), nav Macro data-tab="msectors". Drawn by ctryGridFaceHtml (grid alone, no board): Stat / Tape / Mix (All-sectors column only) / Currency (return metrics only) / Picked + Bloc/Min filters (no sector filter), default metric Fwd P/E via ctryGridKey(), own header sort (state.rotCtryGridSort {key, flip}, localStorage dash-rotctrygridsort; best-first, default = covered cap desc, picks pinned). Countries face "▦ Sector grid ↗" now jumps to the face (inline grid removed; Plot stays). ★ Filter by strip removed on every Macro face; region select hidden on the country/grid faces (board ignores it by design).
- 2026-09-25 (app.js?v=430 / styles.css?v=190, PUBLISHED): on every Macro face the scan-line strip (#playbook: scan-line + model pill) is MOVED into the toolbar row by pbInline() in renderPlaybook (class pb-inline, borderless); other tabs move it back. Country-face scan-line shortened to "N of M companies aggregated · as of …" (Markets-tab pointer in the tooltip) so the row fits at 1440px.
- 2026-10-25 (localhost; not published): Macro ▸ ▦ / 🌐 / 🏦 gain a View chip "Table • · Charts" — quadrant-chart panels like Competitor Analysis ▸ Charts, hook-in web/macro_charts.js + .css behind PUBLIC_ON=false (see state/MACRO_CHARTS_STATE.md). Same day, owner-approved data fix: fetch_country_macro.py v5 appends the scanner's live print before every non-daily change (the store ran 1–2 monthly prints behind, so the Countries Δ columns and verdicts ended early — UK CPI Δ12M −0.9 → −0.3), and ECONOMICS:EUINTR was seeded (euro policy Δ had been null). country_macro.json regenerated 23:05 SGT.
