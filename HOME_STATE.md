# HOME TAB rebuild — state + resume protocol (2026-09-03)

Resume rule: read THIS file only; never replay a transcript. Localhost-first: `.deploy-hold` is set;
owner reviews at http://localhost:8799/#home and says "publish" to release (`rm .deploy-hold`, then
`./deploy_public.sh`). Cache-bust `?v=` in web/index.html on every home.js / app.js / styles.css edit.

## Refined prompt (owner ask 2026-09-03, made precise)
1. Home was an inventory of scanner cards (9 cards × top-8 rows, ~59MB of envelopes, ranked on raw
   family stats) — replace it with a VERDICT-FIRST page: what the tape is doing, what to act on today
   (stocks AND options, all 20 markets) and WHY, how the calls have scored, what the platform is for
   and how to navigate it. Great visuals, no clutter, every element traceable to a decision.
2. House rules kept: no blended cross-family score (measured worse: 49.1% vs 54.0% up10); every row
   carries its own family's validated stat and evidence label; $50M/day gate; TV + IBKR data only;
   nothing new is modelled — Home only SELECTS from the scanner envelopes.
3. Research first (trading-platform home pages), then build, verify on localhost, hold the deploy.

## What shipped
- `pipeline/build_home.py` → `web/data/home.json` (~90KB, ~1s). Sections: regime + 16 gauges; 20
  market composites (top-40 free-float cap-weighted, 126 sessions, local ccy) with returns, breadth,
  10Y + Δ1M/3M, CPI, policy; GICS sector × market heat (1W/1M/3M/YTD, breadth, leader; India folded
  onto GICS); stocks shortlist = true level tests / gap reversals / Daily Picks (latest two dates) /
  value buy-ready (WL Value_Core_BuyReady) / value candidates (priced_low, ROIC−WACC≥5, hurdle≤−5,
  liquid, ≤3 per market) / crash list; options = sell/long-premium cells, Options Picks latest run,
  Strategy Board top edges (P(emp)−P(model)≥1pp), India index vol + long-premium + rich; four
  scoreboards; liquidity-gated counts; `sets` + `diff` vs the previous build (rotated in place).
  Wired into run_all.sh, run_close_refresh.sh, run_india_and_notify.sh, run_options.sh, run_picks.sh.
- `web/home.js` (loaded before app.js): hero (KPIs, freshness, diff chips) → templated auto-brief →
  world board (sortable tiles; click = focus shortlists on a market) → heat matrix (horizon toggle,
  cell click → Markets tab on that country) → stocks + options shortlists (→ opens the tab with the
  row's search applied via state.tabFilters seeding) → track record tiles → guide (pillars, funnel
  with evidence tags + live counts, five-minute routine; folds with the existing dash-guide store) →
  legacy nine cards behind <details>, lazy (calls homeSections()/ensureHomeData()).
- `web/app.js` renderHome(): one-line delegation to renderHome2(); legacy page remains the fallback
  when home.json is missing (older public mirror).
- `web/styles.css`: `.h2-*` block appended (theme-token based; heat fills computed per theme).
- Verified in the browser 2026-09-03 16:50 SGT: no console errors from the new files, →/focus/heat
  clicks land on the right tabs with filters, dark mode, legacy band loads 9 cards.

## Open / next
- [x] PUBLISHED 2026-09-03 ~17:05 SGT (owner: "push it on markets.digantdc.com"): .deploy-hold released,
      PUBLISH_STRICT deploy OK (6 files uploaded), live checks passed — index has home.js?v=3 / app.js?v=358,
      data/home.json served with track.paper nulled (build_public.sh step 2b-ii) and public:true.
- [ ] Tonight's ladders: options.json (08-31) refreshes at the 21:35 SGT rung; build_home re-runs after
      it, so the options shortlist and the "3 sessions behind" chip clear on their own.
- [ ] Ideas not built (owner's call): alert dots on shortlist rows (spec §6 HOME_REDESIGN_SPEC.md);
      per-market drill (tile → sector → constituents in place); a regime sparkline (needs regime history).

## Country lens on the Today strip (2026-09-25, published)
- Owner ask: pick a country and the Today strip explains THAT market — US, India, Taiwan, HK, Korea, Japan
  as buttons, the other 16 in a "More" dropdown. The bar sets HOME.focus (same state as world-tile click /
  shortlist chips), so one choice turns the whole page (strip, readout, shortlists). Global = old gauges.
- Data: `pipeline/build_country_lens.py` → `web/data/country_lens.json` (~220KB, lazy-fetched on first
  click), run at the end of build_home.py. Market band = benchmark index + implied vol (VIX/INDIAVIX/VHSI/
  VSTOXX fut/VXFXI) or 20d realised + USD cross (fx.json) + 2Y/10Y/slope + breadth (home.json markets).
  Economy band = 15 prints whose level/as-of/Δ are COPIED from country_macro.json (cross-tab rule); history
  store gives spark + 10y range pin. Seven templated readout chips (trend/vol/fx/10Y/CPI/GDP/policy room),
  never summed. Index/vol symbols (LENS) live in macro_history.parquet via macro_history.lens_symbols(),
  refreshed nightly by --append (new lens symbols auto-seed 800 bars).
- Guards: yields de-spiked (one-bar ≥100bp reversals dropped); a ≥100bp one-session step flags the tile
  `suspect` (amber ⚠, excluded from chips) — Taiwan TW02Y/TW10Y vendor re-point since 09-24.
- Fixed at source same day: fetch_country_macro trade balance for IN/KR/TW/CN (vendor ships USD; was
  divided by FX → India −$0.3bn, China $17.7bn); China's 7 sovereign tenors seeded into the store.
- Open (spawned as tasks): yield bad-print guard for Macro tab/Home sovereign card; Global gauges' 1D is a
  2-day move when engine_macro ffills a missing close (SPY −0.8% vs SPX −0.02% on 09-24).

## Guide panel rebuilt — 2026-10-02 (PUBLISHED same day, deploy_public.sh --strict OK)
- `h2Guide()` in web/home.js (home.js ?v=26, styles.css ?v=195): the three text pillars are cards with proof
  chips; the funnel follows the CURRENT nav (①–⑦ + ★, 2026-09-03 order — the old guide still listed MA / Swing /
  Patterns / Volume as steps and IBD as ⑨), each step with its faces as one-click chips (Macro faces route by
  hash `#macro/<face>` because `msectors` is a nav alias, not a TABS key; Model Hub by `#mrm/<view>`); a
  "New since September" board (`H2_NEW`, newest first, 8 shown + "older" fold, fresh dot ≤10 sessions);
  the routine is five numbered cards. New handlers in homeBind: `data-h2hash` → h2Route, `data-h2cv` →
  h2OpenCompany (sets CV.sec then cvGo), `data-h2act` → h2Act ('skins' clicks #skin-btn), `data-h2new`.
- WHEN A FEATURE SHIPS: add one entry to `H2_NEW` (d, t, w, s, chips, and go|hash|cv|act) and bump home.js ?v=.
- Markets face chips (Performance … ▣ Asset floor) are informational: the Markets face has no deep-link state.
- Verified in the browser (light, dark, 375px: no overflow; all 7 Macro routes, #mrm/outputs, #company=AAPL&sec=financials;
  hide/show + localStorage dash-guide; older/fewer; Skins button). tests/test_skins.py: 22 pass, 1 PRE-EXISTING fail
  (web/skins.css stale vs generator — another session's company_fin/mi-tile fonts, not this change).
- 2026-10-02 (2nd pass, owner: "a lot of extra details … isn't needed"): H2_NEW trimmed to five — Model Hub v6, Macro insights,
  Competitor Analysis (Financials folded into its line), 22 markets, Funnel reordered; dropped Run-status card, Asset floor,
  Financials, Skins, Alerts cards; pillar chips lose QA gate + ntfy alerts; Markets face chips lose ▣ Asset floor. home.js ?v=27.
  deploy_public.sh --strict OK; bin/cockpit deploy verify: live matches local.

## Today strip in labelled trays — 2026-10-05
- Owner: "these cards are great, but there is a lot of information together — segment it". Tiles unchanged; they now sit
  in trays (faint common region + caption). Global: US stocks · Volatility · Rates & credit · Dollar, commodities & crypto ·
  Asia stocks (by gauges `cls`; unknown cls → "Other"). Country: Market = Stocks (index + breadth) · Volatility · Currency ·
  Rates (by lens `kind`); Economy = Growth · Prices & policy · Labour & sentiment · External & fiscal (by lens `band`).
- The lens readout chips moved OFF the line above the strip onto their tray (H2_RO_TRAY: trend→Stocks, vol, fx, rates→Rates,
  growth→Growth, infl+policy→Prices & policy); trend/vol/fx drop their label (tray names them). A chip whose tray is absent
  stays on the head line next to UPTREND/DOWNTREND. Revert = put `ro` back in h2LensHead and drop the tray wrapper.
- CSS (styles.css "Today strip in labelled trays"): trays shrink to --tmin per tile before wrapping and grow by tile count up
  to --tw (Global 122/132px, lens 126/140px); widened from the old 112px floor because the 1D/1M line overflowed it.
  Caption ink = ink-2 mixed 72% with text (the plain ink-2 fell to 4.15 on the tray tint in dark skins); chip <small> loses
  its .7 opacity in trays (was 2.8:1). Readability sweep, Home only (Global, US, Korea × 38 looks): no tray/chip element
  under 4.5; remaining flags are the pre-existing Classic accent ones. Verified 1800/1500/1440/1100/375px, light + dark:
  no overflow, no clipped captions. home.js ?v=28, styles.css ?v=198.

## Country bar is the owner's own list + SGD cross — 2026-10-12
- Owner: "Add Singapore here … +/- to add or remove countries … in currency, add Singapore conversion rate alongside USD".
- Bar (web/home.js `h2LensBar`): buttons come from `h2LensPins()` — default `H2_LENS_DEF` (US India Taiwan HK Korea Japan
  Singapore), overridden per browser by localStorage `h2-lens-pins` (JSON array of market ids). `±` flips `HOME.lensEdit`:
  the bar becomes an edit row on its own line (− on pinned, + dashed on the rest, Reset, Done) — one click each, no dialog.
  Unpinned markets stay under More (the select is hidden when nothing is left). Handlers: `data-lens-edit`, `data-lens-pin`
  (+ `data-on`), `data-lens-reset` in homeBind.
- Currency tray (pipeline/build_country_lens.py): `HOME_CCY = "SGD"`; each lens adds `SGD/<ccy>` beside `USD/<ccy>` (US: DXY +
  `USD/SGD`; Singapore: `USD/SGD` only), rows copied from fx.json via `fx_tile()`; readout chip `fx_home` ("−0.1% vs SGD 3M")
  rides the Currency tray (H2_RO_TRAY / H2_RO_BARE). FX quoted under 10 now prints 4 decimals on the tile (1.2804, not 1.28).
- Verified on localhost: add/remove/reset, reload persistence, More fallback, US/SG/TW/AU/JP lenses, 375px no overflow, no
  console errors; pre-existing tiles and chips byte-identical to the previous build. home.js ?v=31, styles.css ?v=201.
