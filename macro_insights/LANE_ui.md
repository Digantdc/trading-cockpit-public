# LANE ui: Macro insight layer in the dashboard UI (2026-09-25)

## What changed
- NEW web/macro_insights.js (v=1). Fetches data/macro_insights.json once (no-store). Exposes window.macroInsightsHtml(face, env) and window.macroBackdropHtml(face), and calls render() when the fetch resolves on a Macro face. A missing or broken feed returns ''.
  Per-face layout: kicker + verdict pill, or a "State" pill when label is null (amber outline when tone is amber) → first sentence of the verdict, with the rest and the terms under "Full reading" → the "For your equities" line → ranked recs (≤4; private recs tagged "your list") → changed-since list → freshness line (stale inputs named and greyed; per-input ages behind a disclosure) → ≤5 finding cards, each with an evidence pill and a ▸ drawer (rule, n/n_eff/episodes, condition, base, diff, 95% CI, halves, q, material, span, method, measured_at; FACT shows its inputs) → generic tables (first one open; fmt-driven; today/on rows highlighted; private rows/tables tagged; ticker opens the Company view) → "Tested, no edge" <details> → chips (value · percentile · since-year, with the 1-year range in the tooltip).
  Pills: VALIDATED neutral outline, PROVISIONAL amber, others grey; never green or red. "Hide insights" per face is stored in localStorage key dash-mi-hide (reads and writes wrapped in try/catch). Open drawers survive a re-render.
- NEW web/macro_insights.css (v=1). Uses theme tokens only (dark mode follows :root[data-theme]); cards use a wrapping grid; tables sit in overflow-x wrappers.
- web/app.js (bak: web/app.js.bak_2026-09-25_mi_ui; snapshot: state/snapshots/app.js.pre-mi-1824):
  - hooks on the customTop of commodities, crypto, fx and macro (gauges); macroChromeHtml appends the backdrop on every face;
  - MACRO_FACES relabelled and reordered to sectors, countries, bonds, gauges, fx, commodities, crypto (ids, routes and MACRO_FACE_TAB unchanged);
  - fx copy fixes: the board average drops the pegs (HKD, DKK, CNH) and the header says so; 27 currencies and 26 rows; the unreproduced "t −6.9 fade" claim is removed; the Trend chip is grey with no bull/bear cell class; the column guide is neutral; a ⚑ row flag now appears on the pair cell;
  - gauges: a "Swing-engine regime" title and a grey regime chip; the HYG/LQD tip, desc and guide are relabelled duration-heavy; the Last cell shows its as-of date and a greyed ⚠ when stale;
  - commodities: the strip is rewritten (spread, contracts and a gate that is read, not assumed); the worked example is built from live rows, not hard-coded; desc and the price, Δ1D, open-interest and roll tooltips are corrected; the curve chips are grey, with a new Flat chip; a new Spread column (plain ink, contracts in its tooltip); the loader lifts basis and roll_flag;
  - crypto: all 6 requests from REQUESTS_crypto_lane.json are in; the worked example uses live composite and median-coin numbers, not hard-coded ones.
- web/index.html: macro_insights.css?v=1 + macro_insights.js?v=1 (after app.js); app.js v=433→434, home.js v=21→22.
- pipeline/build_home.py: macro_backdrop() adds home.json.backdrop (items + risk verdict: label/count/flags_on/nearest_trigger/status). Re-run done: home.json 112 KB.
- web/home.js: an h2Backdrop "Macro backdrop" card (4 links to the faces; the Risk item shows flag count + nearest trigger and greys when stale) sits after the hero. The regime chip is titled "Swing-engine regime" and is grey.

## Verified
- node --check passes on app.js, macro_insights.js and home.js. build_home.py ran clean.
- Built-in browser, localhost:8799 at 1366 px: all 7 Macro faces show the backdrop; the 4 insight faces render (5 cards each; tables 2/4/3/2); Home shows 4 backdrop items; Markets shows no insight markup; no horizontal overflow; zero console errors. Hide/Show toggle and the ticker → Company view (#company=MSTR) both work.
- Screenshots: macro_insights/shots/{gauges,fx,commodities,crypto,home}.png (headless Chrome, 1366 wide).

## Open issues
- Dark mode is only token-checked, not screenshotted. Overflow was checked at 1366 px only; 1280 and 1440 rely on the wrapping grid and the table wrappers.
- Skipped: the optional "as of" dates in the fx column headers. Column tips are static strings with no env access, and the freshness line already dates every input.
- The Macro-board Trend chip (macro tab) is still green/red because nobody asked for that change. The same owner rule applies to it.
- The insight block is tall: the long finding copy comes from the feed. "Hide insights" collapses it.
