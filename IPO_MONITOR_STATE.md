# IPO MONITOR — engagement state (resume here; ≤60 lines)
Owner ask (2026-10-12): an IPO monitor tab on markets.digantdc.com — upcoming IPOs, grey-market premium, deal size,
sector × country view, cards + great UI; research the best IPO trackers (incl. pre-IPO markets like Hyperliquid) first,
refine the prompt into a spec, then build. Official sources allowed for IPO data; post-listing prices stay TV/IBKR.

## Status (updated 2026-10-13 ~20:00 SGT) — v1.2 LIVE (paged)
- [x] Research (state/research/ipo/*.md) → spec (state/briefs/ipo-monitor.md) → build (workflow wf_9ea58f7c-e38, all 11 lanes done).
- [x] Pipeline: pipeline/ipo_common.py, ipo_src_{us,in,hk,jp,tw,kr,cn,preipo}.py, fetch_ipo.py (--budget, --only, --offline),
      build_ipo.py (--check, --no-tv, --dry-run). 15 feeds, 314 rows, 7 markets, 7 pre-IPO names. 554 tests: python3 -m pytest -q tests/test_ipo_*.py
- [x] Tab: web/ipo.js + web/ipo.css (hook-in, zero app.js edits), node tests/ipo_render.test.js. index.html: ipo.css?v=3, IPO_BOOT_HASH
      line, ipo.js?v=3, IPOs nav button (step ②). Readability sweep on #ipo, 38 looks: 0 under 3:1, worst 4.45 (app-wide header ink).
- [x] Nightly: run_close_refresh.sh:148-149 and run_all.sh:101-102 (fetch_ipo --budget 56, then build_ipo), after build_asset_floor.
- [x] Main-session decisions: debut read = last 20 MAIN-BOARD deals of $50M+ (size unknown counts) — all-listings read was 15 Indian
      SME issues (25% above offer → "Quiet"); now 65% → "Steady". Budget 56/run. Dim states use muted ink, never opacity.
- [x] PUBLISHED 2026-10-13 17:42 SGT, selective (owner: "publish only the IPO files once it's verified"): 4 files uploaded
      (ipo.js, ipo.css, data/ipo.json, index.html + 4 IPO lines), 1733 unchanged. https://markets.digantdc.com/#ipo verified
      (11 blocks, 111 cards, 0 console errors). .deploy-hold untouched; live app.js still the pre-hold build.
- [x] Polish v1.1 (workflow wf_39c11a2a-b3f, builder + independent verifier; 608 tests): Taiwan sectors + English names from
      TWSE/TPEx company profiles, Korea sectors + KRX codes from 38.co.kr company pages (registry, ≤8 pages a run — 25 of 50 Korea
      rows still "Other" until the backlog is read, ~5-10 runs), `name_en` shown first with the native name muted, Polymarket/Kalshi
      "not IPO" lines dropped, topic card without a stage pill, cap 700 KB, nightly --budget 56. "Other" 135/301 → 73/310.
- [x] RE-PUBLISHED 2026-10-13 18:40 SGT, selective again: 4 files (ipo.js?v=4, ipo.css?v=4, data/ipo.json 344 rows, index.html
      version bump). Verified on the hashed URL and markets.digantdc.com; live app.js unchanged; hold untouched.
- [x] PAGES (2026-10-13 evening, owner: "a lot of data on a single page — segment it"; done in the main session): the tab now
      paints one part at a time behind a sticky page bar — Summary (#ipo: verdict, six numbers, This week) · Live deals (#ipo/live:
      cards; opens on deals still ahead of listing, "Just listed" = last 14 days) · Market × sector (#ipo/matrix: a cell click lists
      its deals below) · Listed (#ipo/listed) · Pipeline (#ipo/pipeline) · Pre-IPO (#ipo/preipo) · Guide (#ipo/guide, with Sources).
      Each page shows only the chips that shape it (pageF in web/ipo.js); a page change is a history entry; the nav button and a
      bare #ipo open the Summary; a deal row on another page opens its card on Live deals. #ipo/all = the old one-page layout
      (kept for the render test). index.html boot line now matches #ipo/<page>. ipo.js?v=6, ipo.css?v=6.
      Tests: node tests/ipo_render.test.js → 26,998 checks (section 9b = pages; CPU-bound, IPO_TEST_TIMEOUT_S=900 on a loaded Mac).
      Contrast sweep over the 7 pages × 38 looks: 0 under 3:1. PUBLISHED selectively 19:5x SGT (3 files: ipo.js, ipo.css, index.html).
- [ ] Not committed to git (owner has not asked). Commit set = the files above + tests/fixtures/ipo/ + state/briefs/ipo-monitor.md.

## v2 (owner 2026-10-16: filters on every metric · Market × sector first · 5-year history by year) — LIVE 2026-10-16 21:1x SGT
- Brief + data contract: state/briefs/ipo-v2-filters-history.md. Lanes hit the usage limit ~15:40; main session finished them.
- Data: pipeline/ipo_hist_{common,us,jp,hk,in,cn,kr,tw,fetch}.py + build_ipo_history.py → web/data/ipo_history.json (columnar,
  2.1 MB, 7,461 rows 2021→today; 5,750 TV-priced; day-1 for 5,262 of 6,230 non-SPAC). Checkpoints data/ipo_history/<cc>.json,
  raw archive data/ipo_history/raw/, TV bars cache data/ipo_history/tv_bars.json (5,752 symbols, pulled once each).
  US direct listings (RBLX COIN SQSP ZIP AMPL WRBY BGXX) flagged is_direct from Nasdaq's deal overview → no size. US symbols the
  scanner misses are retried under the other two venues (name-checked). 1,261 symbols not on TV = delisted/acquired/renamed
  (US 2021 non-SPAC: 196 of 463) and Beijing (TV does not carry it).
- UI: ipo.js/ipo.css ?v=7 — Market × sector is the landing page (bare #ipo), period selector (#ipo?per=2021); Summary at
  #ipo/summary; By year at #ipo/history; search + "＋ Filter" (20 fields) on every page. Render test PASS 29,462 checks;
  Python 804 tests (tests/test_ipo_*.py); readability sweep 9 views × 38 looks: 0 under 3:1 (worst 4.44).
- Nightly: run_close_refresh.sh (ipo_hist_fetch --recent 2 in background beside fetch_ipo; build_ipo_history after build_ipo),
  run_all.sh (2 steps after build_ipo). Snapshots state/snapshots/*.pre_ipo_v2. Public data refresh rides the nightly
  data-only publish (stage_public_data.sh copies all of web/data).
- PUBLISHED selectively (owner: "publish the IPO files once it's verified"): Uploaded 4 files (ipo.js, ipo.css,
  data/ipo_history.json, index.html with only the two ?v= bumps — public index keeps its non-defer tags). Verified on
  2e93f15f.digantdc-markets.pages.dev + markets.digantdc.com; app.js/styles.css unchanged; .deploy-hold untouched.
  Pre-publish copies: state/snapshots/web_public_pre_ipo_v2_*/.
- Fixed in passing: ipo_common.gics "Hospitality" no longer reads as Health Care; ipo_hist_kr marks a run incomplete when
  38.co.kr refuses. Not committed to git (owner has not asked).
- 2026-10-20 India size unit fix (LOCALHOST; not deployed by hand): NSE's "Rs. 7450 million Equity Shares" was read as a share
  count × price (4 of 1,078 issues: PNGJL $63.0 bn, BANSALWIRE $22.8 bn, WCIL $8.2 bn, GREENASIA $0.49 bn; India 2024 showed
  $115 bn). ipo_hist_in parser fixed (now $131 m / $89 m / $59 m / $6.3 m; India 2024 $21.6 bn, 2026 $13.9 bn). Nightly
  `--recent 2` never revisits older rows: after any India parser fix run `python3 pipeline/ipo_hist_in.py --resize` (no
  network). build_ipo_history.guard_sizes blanks any size > 10× mcap ÷ (1 + since) → stats.size_rejected + WARN (0 rows
  now; next highest 3.1×, a SPAC unit). seo_extra's 10× mask kept. `--no-tv` builds drop TradingView's sectors (1,168 rows
  differed): rebuild with TradingView. Pre-fix copies: state/snapshots/*.pre_in_size_fix (in.json = the checkpoint before --resize).

## v3 REVAMP (owner 2026-10-20: "completely useless … too confusing to conclude anything") — BUILT 17:15 SGT, deploying
- STATUS: UI swapped in 16:42 (ipo.js?v=10 core+Now+Pipeline · NEW ipo_hist.js?v=3 History+Performance · ipo.css?v=9);
  data web/data/ipo_perf.json (+ ipo_perf_sector.json) from pipeline/ipo_px_fetch.py · ipo_us_overview.py · ipo_kind.py ·
  build_ipo_perf.py; nightly wired (run_close_refresh.sh:310, run_all.sh:106, non-fatal, time-capped). Tests: 881 python
  (tests/test_ipo_*.py) + node tests/ipo_render.test.js 338 checks in ~4 s. Lane reports: state/LANE_ipo-v3-{data,ui}.md.
- Main-session rulings: second listings (HK A+H, SK hynix ADS) stay in Institutional (kind badge + filter); direct listings
  out; day 1 = first bar ON/AFTER list_date (TV placeholder bars at the offer gave d1 = 0 on 285 rows); multi-class
  fallback (implied value) only for IPOs ≤ 24 months old, older keep Nasdaq's count + val_note 'shares_up' (Rivian $67.1B);
  quiet period = Nasdaq's date (pricing + 40 d), 25 days is practice not a rule (FINRA 2241: 10 days).
- LIVE 17:16 + 17:50 SGT (deploy_public.sh --strict; deploy verify "live matches local"; ipo.js?v=11 ipo_hist.js?v=5 ipo.css?v=10).
  Independent audit state/AUDIT_ipo-v3.md: 6/6 PASS (11 names recomputed from raw bars, cohort sums reconcile). Fixed after it:
  D1 second listings valued at today's share count (SK hynix ADS $1.09T → $724B at IPO); D2 survivorship line on Performance
  ("returns cover N of M; K delisted/not on TV left out"); D3 merged SPACs via EDGAR former names / SIC 6770 for $10.00 US
  rows (pipeline/ipo_us_sec_names.py → data/ipo_history/us_sec_names.json, 40 found, nightly before build_ipo_history;
  tests/test_ipo_us_sec_names.py); D4 first bar > 30 days late = recycled ticker → px_status 'reused', no prices (Cue Health);
  D6 index base = first trading session; D7 multiples ≥ 1,000× print ">1,000×"; D8 size cap 2.0 MB; D5 seo_extra.py now
  prefers ipo_perf d1/since (public SEO medians). A separate session added tick-box column options (owner: "select any
  option from all metrics — e.g. NSE and KRX"; snapshots *.pre-colpick) — both changes coexist; render test 344 checks.
- Open: exact multi-class counts need SEC XBRL dei:EntityCommonStockSharesOutstanding; non-US value at IPO uses today's
  shares (dilution overstates); India pipeline thin (3 rows) — feed limit; weekly full px refresh not scheduled
  (`ipo_px_fetch.py --refresh`, ~30 min detached); HanJung NCS (kr:n2065) list date a week late; atlas not rebuilt.
- Refined prompt = spec: state/briefs/ipo-v3-revamp.md (4 pages Now · Pipeline · History · Performance; Guide → ⓘ drawer;
  ≤2 lines of filter chrome; column filters; calendar matrix market × week; value at IPO vs now; split-corrected returns).
- Lanes (fresh agents; each writes its own report, main session merges here):
  A data  → state/LANE_ipo-v3-data.md  (ipo_px_fetch.py detached pull splits+none bars + indices, Nasdaq overview backfill,
            kind column, build_ipo_perf.py → web/data/ipo_perf.json, tests, nightly wiring)
  B UI    → state/LANE_ipo-v3-ui.md    (web/ipo.js + ipo.css rewrite, render test, ?v= bumps in web/index.html)
  C rules → state/research/ipo/lockup_rules.md + .json (lock-up / quiet-period conventions per market, sourced)
- Probe 2026-10-20: TradingView websocket `adjustment:"none"` returns UNADJUSTED bars (NVDA 2024-06-07 1208.88 vs 120.888)
  → split factor = adj/raw close on day 1; today's since_ret (last/offer−1) is wrong after any split/bonus issue.
- Data issues found: FPOs in India history (Vodafone Idea FPO $2.16B, Omfurn FPO); SK hynix 2026 US ADS ($26.5B) is a second
  listing; US 2026 YTD $150B is 50% SpaceX ($75B). US has no lead-manager data (2 of 2,286 rows).
- Resume rule: if a lane dies, relaunch a FRESH agent from its LANE file + the brief; never replay a transcript.

## Column filters = tick boxes on EVERY column (owner 2026-10-20: "select any option from all metrics, e.g. NSE and KRX") — LIVE 17:5x SGT
- ipo.js (shared dtable menu, so all 8 tables on 4 pages): text columns list values; Market columns (cal/deb/sup/wd colMkt,
  pipeline o.cc col, ipo_hist lg col via K.mktFv) list Market · Exchange · Board groups (fv → [group, value], fg order);
  number/date columns list RANGES with counts (binsOf: fixed edges per unit LAD usd/pct/pp/share/x/days, 1-2-5 autoLad
  for raw numbers like local prices, dates = weeks around today or calendar years) + "no value", ticks OR together, typed
  min/max stays under "or type a range". Range key "lo..hi" (number lo ≤ v < hi; date inclusive) rides the existing
  `in` filter + address (=a|b). Preset chip row dropped from the menu (pills still name old preset ranges).
- Verified: Now › Market NSE+KRX = 14 of 19 deals (8+6), pill "Market: NSE, KRX", #ipo?cal.mkt=%3DNSE%7CKRX; History lg
  years/exchanges/boards/sizes. Render test 344 PASS (new "ticks:" block). ipo.js v11 · ipo_hist.js v4 · ipo.css v10. Deployed.
- 18:1x SGT (owner showed the Cockpit's own value filter: "i need this kind of filter"): options are now REAL checkboxes —
  <label class="ipo-cm-o"><input type=checkbox data-ipo-mpick …><span>value</span><b>count</b></label>, count right-aligned, as
  #colmenu .cm-item in styles.css. The label passes its click to the input once (delegated handler acts on the input).
  ipo.js v12 · ipo.css v11. Deployed, live matches local.

## Selective publish recipe while .deploy-hold exists (the hold blocks deploy_public.sh even with --status-only)
1. Check web_public/ still equals live (md5 every file vs https://markets.digantdc.com/; HTML differs only by Cloudflare's injected
   script). 2. Copy web/ipo.js, web/ipo.css, web/data/ipo.json into web_public/ (never the SAMPLE fixture). 3. In
   web_public/index.html bump/patch ONLY the IPO lines (never copy web/index.html — it carries held changes). 4. Test the directory
   with the `public-snapshot-check` preview (port 8813, root .claude/launch.json). 5. From sp500-dashboard/:
   `wrangler pages deploy "$PWD/web_public" --project-name "$(cat .cf-pages-project)" --branch main --commit-dirty=true`
   (PATH needs /opt/homebrew/bin; expect "Uploaded N files" with N = the files you changed). 6. Verify the 3 hosts.
   PUBLIC DATA GOES STALE: nightly runs refresh web/data/ipo.json locally but nothing publishes under the hold.

## Known gaps (v2)
- No TradingView price for 51 listed rows: Beijing exchange (30, TV does not carry it), India BSE-SME tracker-only rows (20, no
  ticker), one Korea code TV does not know. HK and Taiwan publish no deal size. bench_ret is null everywhere.
- TradingView's own IPO calendar (tradingview.com/ipo-calendar/) loads rows over a channel the network log cannot see — not used.
- US filed rows live only while Nasdaq/NYSE/EDGAR windows show them. HK band bottoms are only known for deals seen while open.
- SEC daily index for "yesterday" is usually 403 at 06:15 SGT; it is picked up on the next run.

## Decisions
- Tab id `ipo`, label "IPOs", nav step ② beside Markets. Zero app.js edits. Tokens-only CSS.

## Files
- IPO_MONITOR_STATE.md (this) · state/research/ipo/ (lane reports) · state/briefs/ipo-monitor.md (spec)

## Platform facts for the builders (collected 2026-10-12, verified in code)
- Custom tab contract (web/app.js render(), ~16176-16392): `TABS.ipo = { virtual:true, sources:[], build: fn→env, custom: env→html,
  customTop?: env→html (paints into #custom-top), file:'ipo.json', title, desc, group:false, hasRvol:false, hasVal:false,
  hasWatchlist:false, noSector:true }`. render() hides #controls/#qchips/#playbook for custom tabs and sets
  #table-wrap.innerHTML = custom(env). Model: TABS.mrm at app.js:21145 (mrm_hub idiom, virtual + own fetch).
- Nav: `<button class="nav-item" data-tab="ipo">IPOs</button>` in web/index.html step-② group (line ~60, after Markets);
  initEvents() (app.js:17708) binds click→switchTab(dataset.tab) at app.js load, so TABS.ipo must exist before a click
  (ipo.js is a classic script after app.js → fine). bootRoute() (app.js:21322) runs before ipo.js: a `#ipo` deep link lands
  on home unless ipo.js calls switchTab('ipo') itself when location.hash starts with '#ipo'. mrm's hashchange idiom applies.
- Helpers available to ipo.js: esc, isNil, fmtNum, fmtInt, fmtPct, fmtSignedPct, tvUrl(sym), dispSym, heatStyle, tipShort;
  briefing.js: bfHead(parts[{value,label,tone,sub,tip}]), bfVerdict(tone,headline,sub), bfSection(title,sub,body),
  bfCard({symbol,name,sector,tone,badge,badgeTone,rank,why,metrics[{k,v,tone,tip}],tip}) (whole card links to TradingView),
  bfCards, bfMatrix(rowKeys[[k,label]], colKeys, cell(rk,ck)→{v,txt,sub,tone,tip}, {span,mid,corner}), bfSpark, bfRankBars,
  bfEmpty, bfNote. Chip classes: chip chip-green/red/blue/grey/amber/dim. Tooltips: data-tip attr. .bf-cards = auto-fill 288px grid.
- Tokens only (web/styles.css:4-54): --bg --panel --border --accent --accent-soft --text --muted --bull(-bg) --bear(-bg)
  --amber(-bg) --blue-chip(-bg) --grey-chip(-bg) --thead --row-border --hover. Never hex.
- Vocabularies: region (22) = Australia Canada China Denmark Finland France Germany Hong Kong India Italy Japan Korea
  Netherlands Norway Poland Singapore Spain Sweden Switzerland Taiwan UK United States; sector_raw (GICS-11 + Other).
- Pipeline: pipeline/config.py ROOT/DATA_DIR/WEB_DATA_DIR; common.write_json(path, rows, method, as_of, extra) envelope writer;
  common._live_fx(ccy) = units per USD via TV FX_IDC (cached); tv_source.scan(tickers, columns) anonymous scanner
  (certifi TLS). TV scanner has NO ipo_date column (nulls). Tests: unittest under tests/, sys.path insert pipeline/, no network.
- Shared files snapshotted: state/snapshots/*.20261012_215332.pre_ipo (index.html md5 4c51220b…, run_close_refresh fb5873c7…,
  run_all 47c083f6…). Nightly hook: one line after build_asset_floor in run_close_refresh.sh:147 and run_all.sh:100.
- Research workflow run wf_9d6b74e1-102 → state/research/ipo/*.md + state/briefs/ipo-monitor.md.
