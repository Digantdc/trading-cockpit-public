# MACRO INSIGHTS engagement — state + resume protocol (started 2026-09-25)

Resume rule: read THIS file only; never replay a transcript. Lane/agent docs live in `macro_insights/`.
Prior engagement: MACRO_TAB_STATE.md (09-03 merge). Standing rules that bind this one: TV/IBKR data only
(never Yahoo), no usage-billed sources, no fair-value/upside columns, keep subtle red/green, cache-bust `?v=`,
snapshot+md5 app.js before writing (peer sessions), deploy_public.sh after the change (no .deploy-hold present).

## Refined prompt (owner ask 2026-09-25, made precise)
Owner: "FX, Gauges, Commodities, Crypto dashboards on Macro haven't been updated for a while. Gap analysis,
comparative analysis vs leading platforms per segment, then enhance — more actionable: insights,
recommendations, key findings. Starting point, build on it. Some can be separated from Macro."

1. AUDIT each face (💱 FX, 📊 Gauges, 🛢 Commodities, ₿ Crypto): what it shows, source → pipeline → feed,
   cadence, history depth, freshness/data-quality defects, and what a user cannot ACT on today.
2. BENCHMARK each segment against the leaders (FX: Bloomberg FXFM/WCRS, TradingView heatmap/strength, Koyfin,
   Investing.com, FXStreet/Myfxbook sentiment, CFTC COT · Gauges: Koyfin/MacroMicro dashboards, CNN Fear & Greed,
   GS/BofA risk-appetite, Chicago Fed NFCI, StockCharts · Commodities: Barchart, CME CVOL/QuikStrike, finviz,
   BCOM, COT, seasonality · Crypto: CoinGlass, Glassnode, CoinMarketCap/CoinGecko, Artemis, TV heatmap,
   alternative.me Fear & Greed). Output a feature matrix + the ACTIONABILITY PATTERN each leader uses + what is
   replicable under house rules.
3. DATA FEASIBILITY: probe TradingView (scanner + tv_ws_history chart socket) for the series the best ideas
   need; verify each against a published figure before it is used.
4. DESIGN per face: verdict line → 3-5 key findings → ranked "what it means for the equities you trade"
   (SG/India/US base; 70% value / 25% momentum swing / 5% options) → evidence (measured base rate, n, CI;
   anything unmeasured labelled DESCRIPTIVE). Decide what stays under Macro vs moves out, with reasons.
5. BUILD: pipeline insights feed from history (long seeds run detached), UI in a separate module with minimal
   app.js hooks, QA checks, cache-bust.
6. VERIFY: adversarial numeric check of every claim; browser check on localhost; then publish.
Success = each face opens with a verdict + ranked shortlist, every insight carries its evidence, freshness is
visible per row, no other tab regresses, public deploy passes.

## Scout facts (main session, 2026-09-25)
- Feeds refresh nightly (fx/macro/commodities/crypto.json all dated 09-24/25) — "not updated" = design, not data.
- Faces last touched: engine_fx/engine_macro 09-01, fetch_commodities/crypto 09-04 (Wave 5). Summaries are one
  pb-strip each (fxTopHtml 6164, macroTopHtml 6231, commoditiesTop 4709, cryptoTop 4732; tab defs 4003-4140;
  MACRO_FACES 7988). No findings, no recommendations, no base rates.
- macro_series.parquet (Gauges) = 54 symbols but only since 2024-07; ^VIX3M/^VVIX STALE since 09-01, ^DJI 09-22.
- Commodities + crypto = scanner SNAPSHOTS, no history at all. fx_series since 2020, fx_yields since 2022-10.
- tv_ws_history.py = anonymous TV chart-socket history puller (macro_history.py uses it; ~2600 bars/symbol).

## Phases
- [x] P1 Understand+Benchmark (wf_5562d4a1-b37, 14 agents) → macro_insights/{AUDIT,BENCH,DESIGN}_<seg>.md + GAP_ANALYSIS.md
      (§1-7 synthesis + 21-issue critic). Probe history (277 TV symbols, 65 MB) copied to data/xasset_probe_import/.
- [x] P2 decisions (main session, 2026-09-25 ~13:00):
  * PLACEMENT: all four stay Macro faces (ids/routes unchanged); labels → 📊 Risk gauges / 💱 FX → your money /
    🛢 Commodities → equities / ₿ Crypto → equities; order sectors·countries·bonds·gauges·fx·commodities·crypto;
    Backdrop strip (Risk·Dollar·Oil/metals·Crypto) on EVERY Macro face + Home card. No new nav entry.
  * SCOPE: P0a correctness (R1-R8) + insight layer for ALL FOUR faces (critic rules applied; a face with no VALIDATED
    term shows a neutral STATE LINE, no verdict word). Existing boards/tables stay below the insights, unchanged.
    Deferred P1: row moves on Gauges (FX crosses/CL/GOLD/BTC rows stay, but read settled values), Picks risk chip,
    Company-view exposure row, ETF-issuer archive, event calendar build (probe only now), COT.
  * STATS: 95% moving-block bootstrap; n_eff = non-overlapping forward windows in-condition AND ≥10 episodes;
    halves same sign; BH q≤0.10 across basetable for VALIDATED; materiality |effect| ≥ 0.25σ(target, horizon) for a
    rec to change an action; Gauges tested INCREMENTALLY vs trailing RV21 tercile; sizing stated as dip odds, never
    a size multiplier; forward ledger data/insights_ledger.jsonl.
  * SAFETY: .deploy-hold placed 12:58 (release at own deploy); snapshots *.bak_2026-09-25_mi; QA C18-C22 AMBER-only
    10-session burn-in; C3 baselines re-seeded; Home want-list remap; picks regime-break log; US13W survives.
- [ ] P3 Build workflow wf_8a4867ff-764 (19 agents: foundation, calendar probe, fix:{fx,gauges,commodities,crypto},
      face:{gauges,fx,commodities,crypto}, assemble, ui, qa, verify:{4}, regression, fix). Lane notes → macro_insights/LANE_*.md.
      If killed: read LANE_*.md to see what landed, then Workflow resumeFromRunId (cached agents replay).
  * 13:15 KILLED by weekly usage limit. Done then: fix:crypto (LANE_P0-6_crypto_R6.md, requests in
    REQUESTS_crypto_lane.json), probe:calendar (PROBE_calendar.md: GO FOMC/CPI/NFP/ECB/BoJ/RBI 2014+, NO-GO MAS).
    Partial (compiling) edits left by foundation/fix:fx/fix:gauges/fix:commodities; originals in *.bak_2026-09-25_mi.
    Peer "Fix Home gauges showing 2-day moves as 1D" [b02934, idle] had already put a session-true layer into
    engine_macro.py at 12:42 (in the .bak) — authoritative for Gauges R1/R2.
  * 17:05 RESUMED as wf_c0ab281b-78b (script scratchpad/macro-faces-build-resume.js; builders = cockpit-builder,
    verifiers/regression = cockpit-auditor). If killed again: same recipe — read LANE_*.md, diff vs .bak, new run.
  * 17:35 second kill (session limit). DONE + cached: foundation (38/38 tests; LANE_foundation.md), fix:fx
    (68 FX holes → 0; ATR/carry live; LANE_fix_fx.md), fix:gauges (VIX3M/VVIX/DJI/BTC fixed; LANE_fix_gauges.md),
    fix:commodities (LANE_fix_commodities.md). Face lanes left baserates/{4}.py + gauges engine/block.
    Detached pid 4322 upserts Asia/India 09-25 bars at ~18:32 SGT.
  * 17:56 RESUMED same run (resumeFromRunId wf_c0ab281b-78b; face prompts carry a partial-state note).
- [x] P3 DONE 2026-09-25 ~19:00 (17/17 agents): 4 face engines, measure_macro_baserates.py (108 rules, one BH pass:
      30 VALIDATED / 18 PROVISIONAL / 12 DESCRIPTIVE / 48 NULL), build_macro_insights.py → web/data/macro_insights.json
      (149 KB, cap 150), ledger data/insights_ledger.jsonl, web/macro_insights.{js,css}, Backdrop strip on all 7 Macro faces
      + Home card, QA C19–C23 AMBER-only until 2026-10-09 (peer took C18). 4 adversarial verifiers: 0 S1; fix pass done.
- [x] P4 browser check (4 faces + Home, console clean) · .deploy-hold released · deploy_public.sh OK · deploy verify: live = local
      (app.js v434, macro_insights.js v2; public feed private rows 0).
- OPEN (P1): feed budget tight (sidecar for evidence); crypto price rounding (BTT 0.0); SG03MY thin; event-calendar overlay
  (PROBE_calendar GO); Picks risk chip; Company-view exposure row; Gauges row moves; COT; DATA_MANIFEST regen loses the
  hand-written section; forward-ledger scoring view.

## 2026-09-30 — face pages (owner: "too text heavy, split it in segments, use cards … currency board can have a separate page")
Measured before: the insight block alone was 1,218–1,934 px and 1,244–1,578 words per face at 1440 px, so the board
started 1.5–3.4 screens down (FX pairs table at ~3,400 px). Feed and engines UNCHANGED — this is presentation only.
- Each of the four faces is now PAGES under the face row: gauges Summary · Instruments · Evidence; fx Summary ·
  Currency board · Pairs table · Evidence; commodities Summary · Futures board · Stock exposure · Evidence; crypto
  Summary · Coins · Linked stocks · Evidence. Route `#macro/<face>/<page>` (first page stays out of the hash; a hash
  names its page outright, the face button returns to the page you left — session memory in `state.macroPage`).
- Files: `web/macro_insights.js` (frame, kit, generic + Evidence pages, backdrop pills), `web/macro_pages.js`
  (face-specific Summary / board / stocks builders; NEW script tag), `web/macro_insights.css` (rewritten; Home's
  `.h2-bd*` block kept). app.js: 7 anchored splices — four `customTop` hooks now call `macroFaceTop(face, env, legacy)`,
  `MACRO_PAGES`, `macroRoute` (optional `/page`), `macroHash`. Snapshots `state/snapshots/*.20260930_1755.pre-macropages`.
- Summary = call banner → "For your equities" (folded) → tiles with a figure (percentile meter, sparkline + trigger
  line, proximity marker) → one chart card + "Do next" action cards → finding cards (effect bar: tick 0, band 95% range)
  → level rows. Prose is folded to its first clause; the whole text is one click away and on Evidence.
- Pages without the face's table hide `#table-wrap`, `#controls`, `#metric-guide` through `main:has(.mi-page[data-mi-table="0"])`;
  the Δ-horizon row shows only on the currency board; the toolbar's ▦ Board toggle is hidden (replaced by the two pages).
- Degrades: feed missing → face opens on its board; `macro_pages.js` missing or a builder throws → generic pages;
  any exception in the frame → legacy top, table as before; cached pre-0930 app.js → `macroInsightsHtml` compat cards.
- Renderer contract: `macro_insights/FEED_SCHEMA.md` §3 (ids the pages key on). Test: `node tests/macro_pages_render.test.js`
  (15 pages × real feeds, 3 degraded modes, public feed, text-split invariants).
- Fixed in passing: the MOVE gauge chip printed as "+10,661.3%" (label matched /move/i); odds gaps no longer wear
  green/red ink; "−0.0%" prints as "0.0%".
- OPEN: engines could supply `recs[].action/detail/topic` and a short `findings[].takeaway` so the split heuristics retire;
  commodities/crypto have no history for sparklines; Briefing view still hides the page bar (pre-existing).

### Face pages — PENDING at the 2026-09-30 ~18:45 cut-off (usage limit). Localhost only, NOT published, nothing committed.
Audit lane (cockpit-auditor, ~1,400 comparisons): every figure on all 15 pages matches its feed; app.js has exactly the
7 intended hunks; no TDZ path, no unescaped feed text on a live path. Its findings, still to fix:
1. Board tiles dropped a qualifier the legacy strip carried: crypto composite "1D" is a `chg_1d_window_hours` (1.1 h)
   move (macro_pages.js crypto board); "Steepest contango" ranks Nat gas' 12-month spread (`term.spread_kind`) against
   front-next spreads and its tip talks about a roll (commodities board). Say so on the tile, not only in the fold.
2. OVX table 'Diff' / 'vs vol-matched' print "%" for a gap between two odds — should read "pp".
3. Gauges dots use `flag_ladder.on` while the "n/6" text uses `verdict.count` — read one source.
4. `levelsCard` default name is unescaped when no `o.name` is passed (unreachable today; escape it).
5. Ordinals: JS rounds half-up, the feed half-even (pctl 10.5 → "11th" vs feed text "10th"; 62.5 → "63rd" vs "62nd").
6. `termVal` treats any non-integer under 1 as a fraction (a percentile of 0.6 would print "+60.00%") — latent.
7. Legacy hashes `#fx` / `#gauges` keep the remembered page while `#macro/fx` resets to Summary — pick one rule.
8. Render test does not catch a builder returning a non-string (silent generic fallback) — tighten.
Also open: `python3 -m unittest discover -s tests -p "test_*.py"` → 724 run, 2 FAILED, not yet looked at (no Python
was changed here); final `?v=` bump for macro_insights.js / macro_pages.js / macro_insights.css (files changed after
the first bump; a PEER session has since edited index.html — re-snapshot + md5 first); `python3 -m cockpit.atlas build`;
publish only on the owner's "publish" (wrangler login showed EXPIRED). Rollback: restore the four
`state/snapshots/*.20260930_1755.pre-macropages` files and delete web/macro_pages.js.
