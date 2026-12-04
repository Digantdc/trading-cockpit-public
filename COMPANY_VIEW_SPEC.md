# COMPANY_VIEW_SPEC — the Company view on the Trading Cockpit (2026-09-25)

Owner ask: click any ticker or name anywhere in the cockpit → a detailed Company view: the Bonds &
Credit site's Issuer page as the floor (identity header, returns strip, ratings block, bond-vs-stock,
issuer curve) plus a peer comparison across EVERY Markets face (Performance · Fundamentals · Capital ·
Bonds · Models) with the exact Markets columns, peer medians and the subject's rank. Verdict first.

Design inputs: bonds-dashboard Issuer page (web/app.js renderIssuer 1195-1222, peers 961-1193,
ratingsPanel 1251-1268, charts.js), and a 2026-09-24 survey of peer views (Koyfin percentile-rank
cohorts, Bloomberg RV comp sheets / RVC scatter, CapIQ quick comps with mean/median rows, IB spreading
convention 8-12 peers within a size band, Simply Wall St "peer average" row + one generated sentence,
Stockopedia per-row winner marks, Morningstar named competitors + industry comparables). Rejected
on purpose: fair-value / price-target chips, composite letter grades, colour-wall heat, crowd peers,
detail-first layouts.

## 1. Files and architecture (no big edits to app.js)

| File | Role |
|---|---|
| `web/company.js` (NEW) | the view: routing, click hooks, data loading, header, strip, verdict, peer set, face tables, bonds block, caveats. Classic script loaded AFTER app.js; it may call app.js top-level functions/consts by name (same global lexical scope). |
| `web/company_charts.js` (NEW) | `CVC` global only: a namespaced port of bonds-dashboard/web/charts.js (SVG, no libs) plus the Company panels (§7). |
| `web/company.css` (NEW) | all Company styles, classes prefixed `cv-`; reuses the cockpit's CSS variables. |
| `web/index.html` | add `<link rel="stylesheet" href="company.css?v=1">` next to styles.css and the two script tags after app.js. Re-check md5 right before editing (peer sessions edit it); keep a `.bak_<date>_precompany` copy. |
| `web/app.js` | NOT edited (router facts in §2). Only if something truly cannot be done from company.js: backup first (`app.js.bak_2026-09-25_precompany`), md5-check before writing, smallest change, bump `app.js?v=`. |
| `web/data/company_bonds.json`, `web/data/bonds_hist/` | the bonds pack (§8), already generated. |

Public site: build_public.sh rsyncs web/ so the new files ship untouched. Never write local paths,
personal or vendor names into files that are published or committed.

## 2. Entry, routing, leaving

* Route: `#company=<SYMBOL>` (cockpit symbol exactly as in rotation.json rows, e.g. `GOOG`,
  `ENTERO.NS`, `0700.HK`). Optional `&face=perf|fund|cap|bonds|val` and `&peers=ind|indm|secm|route`.
* Open from: every ticker cell and every name cell on every table tab (Markets, Watchlist, Levels,
  Gaps, scanners, Picks, Options…). FACTS (verified 2026-09-25): the symbol cell is rendered by
  `identityCols()` (app.js:1059) as `wlStar(v) + paperPlus(v) + <a class="sym" href="${tvUrl(v)}"
  target="_blank">dispSym(v)</a>` — today a plain click opens the TradingView chart. The name cell
  is `td.name-cell` (plain text). NEW BEHAVIOUR: one capture-phase delegated `click` listener on
  `document` in company.js: a PLAIN left click on `a.sym` or `td.name-cell` → `preventDefault()` +
  `openCompany(sym)`; cmd/ctrl/shift/middle click → leave the browser default alone (the TradingView
  chart in a new tab, exactly as today). Ignore the ★/☆ toggle and paper controls. Get the row's
  symbol from the anchor text/href or the row's data attribute (read renderTable ~15360 for what the
  `tr` carries); map display symbols back with the rows (dispSym strips `.NS`). Update the symbol
  column tooltip text only via company.js if cheap; otherwise leave it.
  Also make the Home tab's tickers open it if they are plain `a.sym` links (home.js paints them).
* Also: a `Company` nav button injected by company.js right after the Markets nav item, showing the
  last-viewed ticker as a small chip (localStorage `company-last`); a `⌕ find a company` typeahead in
  the view header (matches symbol or name over rotation rows, shows top 8, keyboard-navigable).
* Rendering: company.js owns a `#company-view` layer appended to `body` (fixed, full-height below the
  top nav, own scroll, z-index above tab content). It overlays; the cockpit nav stays usable.
* ROUTER FACTS (verified 2026-09-25, NO app.js EDIT NEEDED):
  - app.js `hashchange` (16982) returns early when the hash is not a tab id → `#company=…` is ignored
    by app.js. company.js adds its own `hashchange` listener: company hash → open; anything else →
    close the layer.
  - BUT app.js `bootRoute()` (~20953) runs synchronously when app.js loads: an unknown hash routes to
    Home and `switchTab` rewrites the URL with `history.replaceState('#home')` BEFORE company.js
    runs. Fix: in index.html, IMMEDIATELY BEFORE the app.js script tag, add one inline line:
    `<script>try{var m=/^#company=([^&?]+)/.exec(location.hash);if(m)window.CV_BOOT=decodeURIComponent(m[1]);}catch(e){}</script>`
    company.js then (after app.js has booted) does `switchTab('rotation')` so the tab underneath is
    Markets, and opens `window.CV_BOOT`, writing `#company=SYM` back with `history.replaceState`.
  - `switchTab` uses `replaceState` (no hashchange), so a nav click will NOT fire hashchange:
    company.js must also close the layer on any `.nav-item` click (delegated).
  - Opening from a click: `history.pushState(null, '', '#company=' + encodeURIComponent(sym))` then
    render (pushState does not fire hashchange). Back → browser pops to the tab hash → hashchange →
    company.js closes the layer. `← Back` button and Esc: `history.back()` when the view was opened
    in-app, else `location.hash = '#rotation'`. Switching company inside the view (peer row click,
    typeahead) pushes a new entry.
  Verify by reloading `#company=GOOG` directly: it must open the view, with Markets underneath.

## 3. Data

Reuse whatever app.js already holds (variables like rotation env / fundData / valData / vmData /
bondsData — find them near `mergeFundamentals` 10350, `mergeValuation` 10431, `mergeValModels`
11617, `mergeBonds` 12400 and the loaders they depend on). If a feed is not loaded yet, fetch it
yourself from the same `DATA_DIR` and cache in module scope; show a skeleton meanwhile. Feeds:

| Feed | Use | Notes |
|---|---|---|
| rotation.json (rows[16,443]) | identity, close, returns r_1w r_1m r_3m r_6m r_1y ytd, atr_pct, from_52w_high, rng52w_pos, avg_val20, avg_vol20, days_to_earnings, beta_1y, mcap, mcap_ff, float_pct, mom_score, accel, mom_bucket, sector, region, rs_* | the Performance face |
| fundamentals.json (rows{sym}) | the Fundamentals face; `_p` = within-sector percentile, `_g` = global percentile; q_score v_score g_score qv_score | market field per row |
| valuation.json (rows{sym}) | the Capital face: wacc coe roic roic_spread implied_x implied_g req_cagr hurdle hurdle_basis dcf_g0 x_vs_now vdict ev_ebitda_now … | |
| valuation_models.json (rows{sym}) | `industry` (TradingView industry string — the PEER KEY), `route` (business model: bank, insurer, comm…), `sector`, `market`, lens fields, vdict/vdict_why | the ◇ Models face |
| bonds_by_symbol.json (rows{sym}) | the Bonds face (official_l implied_l gap gs_w gs_10y ytw_w px_w dur_w dts_w dv01_usd n out …) | 1,929 issuers |
| spark.json (series{sym}: 126 closes, dates[]) | 1D change (last two closes), relative-performance chart | |
| dup_lines.json | share-class twins (split{sym:{w_cap,w_lvl,twin,home}}) | say "A+H twin of X" in the header; never list a twin as its own peer |
| company_bonds.json + bonds_hist/<sym>.json | the Bonds block (§8) | load only when the view opens; hist per company on demand |

Rows for the tables MUST come from the same assembly the Markets tab uses (boardRows 7628 + the
merge* functions), so every number equals what Markets shows (cross-tab alignment rule). Study how
the ★ Watchlist tab mirrors Markets faces (`wlMarketsCols` ~1112, `wlDerive`, `WL_MKT_SRC`) — the
Company view mirrors the same way.

## 4. Peer set (rule-based, editable)

Subject S. Candidate pool = the de-duplicated Markets universe (boardRows output), minus S, minus S's
share-class twins. Cuts (chips, counts shown):
1. **Industry** — same `industry` (valuation_models.json), all markets. DEFAULT.
2. **Industry · same market** — plus same `market`.
3. **Sector · same market** — same overridden sector (rotation `sector`) and market.
4. **Business model** — same `route` (valuation_models.json), all markets.
5. **Size class** (added at review, 2026-09-25) — any industry, any market, ¼×–4× market cap;
   chosen explicitly, never an automatic fallback. TradingView's industry strings split the largest
   platforms four ways (GOOG/META Internet Software/Services, MSFT/Tencent Packaged Software, AMZN
   Internet Retail), so for mega caps this is the like-for-like set.
Toggle **Similar size only** (default ON): market cap within ¼×–4× of S (USD `mcap`). If the chosen
cut has < 5 peers with the size filter, drop the size filter; if still < 5, fall to the next cut
(Industry → Industry·market → Sector·market). Cap at 20 peers: keep the 20 nearest by |log(cap/capS)|.
Sort default: market cap desc. Peer set edits: `✕` on a peer row removes it, `+ add` uses the
typeahead; edits persist in localStorage `company-peers:<SYM>` and a `reset` chip clears them.
Header line: "Internet Software/Services · 12 peers within ¼–4× its market cap · worldwide".
Medians exclude S. Ranks are 1 = best, using each column's better-direction (see §6).

## 4b. Peer rules as shipped (co-movement pass, 2026-09-25)

Owner feedback: CoreWeave's peers were software companies and Veeva (Health Care) sat among them.
Cause: the Industry cut matched only TradingView's industry string, which (a) mislabels some
companies (CoreWeave = Packaged Software; its real rivals are split across Packaged Software and
Data Processing Services, IREN is filed under Financials) and (b) spans cockpit sectors (Packaged
Software holds Veeva in Health Care, Take-Two and Roblox in Communication Services).
Audit (9,057 companies over $1B, spark.json residual returns): 33% of Industry sets held a
company from another sector (66% counted on raw labels); the median residual correlation between a
company and its Industry set was 0.09 against 0.47 for the 20 names it trades with most.
Shipped in web/company.js:
* Co-movement engine (cvResid / cvRho): daily log returns over spark.json's window, minus beta x
  the median move of the listing's OWN market; correlation of residuals within a time-zone block
  (US+Canada, Europe, Asia-Pacific); series unchanged on >20% of days are dropped. In-browser.
* Cuts: Competitors (co-movement + 0.05 same sector + 0.15 same industry and sector; rho >= 0.15;
  size band 1/10-10x, then 1/30-30x) · Trades with (co-movement only) · Industry and Industry ·
  same market (now also same sector) · Sector · same market · Business model · Size class.
* Default: Competitors only when the market rejects the label (home-market Industry set median rho
  < 0.25), the co-moving set is solid (median >= 0.30) and >= 30% of it shares the sector; else
  Industry. Sample of 1,112: 26% default to Competitors; the default set's median rho 0.09 -> 0.25.
* One sector vocabulary for matching (CV_SEC_NORM maps India's exchange sector names to GICS).
* One row per company (name-key collapse: share classes, preference lines, A/H pairs).
* The page says why a set leads (amber line) and lists the correlations of the peers shown.
* Key-stat tiles give the reason for a missing value (no positive forward EPS, no reverse DCF,
  none on TradingView's bond screener: CoreWeave's bonds are absent from TradingView's data).
Follow-ups outside the view: India sector labels and IREN-type misfilings at the pipeline (task).

## 5. Page sections (single page, sticky sub-nav chips Overview · Peers · Bonds that scroll)

1. **Header** — name, ticker, market · currency, sector › industry › business model, share-class
   note, links `Stock on TradingView ↗` (find an existing TV URL builder in app.js or bonds
   app.js — the bonds site builds one from stock.sym; else map the cockpit suffix to the TV
   exchange, e.g. .NS→NSE, .HK→HKEX, .T→TSE, .L→LSE, .DE→XETR, .SZ→SZSE, .SS→SSE, .KS→KRX,
   .TW→TWSE, .TO→TSX, .SI→SGX, .AX→ASX, .PA/.AS→EURONEXT, .MC→BME, .SW→SIX, .MI→MIL, .ST→OMXSTO,
   .CO→OMXCOP, .OL→OSL, .WA→GPW, .HE→OMXHEX, no suffix→ no exchange prefix), `Bonds & Credit ↗`
   (`bondsUrl(sym)` app.js ~264, only when bonds exist), the ☆/★ toggle (reuse app.js's), the
   typeahead, `← Back`.
   URL helpers already in app.js: `tvUrl(sym)` (249, TradingView chart URL), `dispSym(sym)` (245),
   `esc(s)` (16), `wlStar(sym)` (584), `bondsUrl(sym)` (264).
   Key-stat tiles (8): Mkt cap, Wt % (float-adjusted, as Markets), $/day, fwd P/E, ROIC−WACC,
   Hurdle (with basis), Official / Implied rating (or "no priced bonds"), next earnings (with the
   `~` estimated flag as Markets shows it). Measured tags as small chips: mom_bucket, Capital vdict.
2. **Returns strip** — close + 1D (spark), 1W 1M 3M 6M YTD 1Y, ATR %, beta, 52-week position bar
   (rng52w_pos) with "x % off high". Same pos/neg colouring as the Markets returns.
3. **Verdict card** (four lines + one closing line; every line ends with "rank r of N peers"):
   * Performance: 3M vs peer median, momentum score vs median, off-high vs median.
   * Fundamentals: ROIC (quality) rank, Rev G (growth) rank, fwd P/E (price) rank + Q/V/G scores.
   * Capital (as built): required revenue CAGR `req_cagr` for the projection years vs delivered
     (`req_cagr − hurdle`, the Hurdle column's own definition over `hurdle_basis`) — "a +4.9pp hurdle
     (the 5th most demanding of 18 in its peer group; peer median −4.3pp)", then ROIC−WACC vs the
     median peer as its own sentence. No reverse DCF (banks, negative FCF) → the Models-face lens.
     Inverted framing only (implied vs delivered), never fair value or upside.
   * Bonds: "Rated {official_l}; the market prices it {implied_l} ({gap} notches harsher/kinder) at
     {gs_w} bp — {r}th widest of N peers with priced bonds (median {m} bp)". Or "no priced bonds".
   * Closing tension line, chosen by rule from the four ranks: e.g. quality-leader-priced-as-median,
     priced-for-growth-not-delivered, momentum-without-fundamentals, credit-disagrees-with-equity.
   Plain English, one idea per sentence, numbers inline with units.
4. **Peers** — chips (§4) · face chips Performance | Fundamentals | Capital | Bonds | Models ·
   the table (§6) · below it, side by side: the positioning scatter and the relative-performance
   chart (§7).
5. **Bonds block** (only when company_bonds.json has the symbol) — port of the Issuer overview:
   ratings pills S&P / Moody's / Fitch / Official / Market-implied with the notch sentence
   ("AA+: 9 notches above junk"), the market sentence ("Market prices X like A-, five notches
   below S&P's AA+, on a weighted g-spread of 78 bp across 25 unsecured priced bonds"), last action
   by agency, "n actions on record; last 90 days d down / u up", then three charts: rating history
   (step), bond vs stock (benchmark bond price left axis, stock close right axis, 10y yield faint)
   when `hist`=1 else "history seeding", issuer curve (YTW vs years, hollow = secured, red =
   distressed, government curve of the main currency, dashed rated-peers line from the calibration
   medians). Debt stack line: n bonds · face · DV01 · maturities · subsidiaries.
6. **Caveats / as-of** — one line per feed with its as_of; the peer rule in words; "TradingView
   screener fundamentals; bonds FINRA/TRACE 4h-delayed + European venues".

## 5b. Layout as shipped (owner feedback 2026-09-25)

Full screen width (no max-width). Overview · Peers · Bonds are real sub-tabs (`&sec=peers|bonds`
in the hash, Overview when absent; replaceState, so every history entry carries its own sub-tab;
the sub-tab is kept when you move between companies in-app). The header, key stats and returns
strip sit above every sub-tab, as on the Bonds & Credit issuer page. Overview = verdict beside
relative performance, then the positioning scatter (with its own Face picker) beside a Credit card
(ratings read + debt stack + link to Bonds). Peers = controls + the full-width table only. Bonds =
ratings + rating history, bond vs stock + issuer curve, then every priced bond (coupon + maturity,
currency, years, YTW, g-spread, price, duration, face, official and implied rating). Sub-tab
buttons carry counts (peers in the set, bonds in the family).

## 6. Face tables — identical columns to Markets

Columns per face = the Markets arrays: identityCols() + `TABS.rotation.perfColumns` (perf),
`rotFundCols()` (fund), `rotValCols()` (cap), `rotBondsCols()` (bonds), `rotModelCols(lens)` (val,
lens = the auto route lens of S, with the same picker Markets has if cheap). Honour each column's
`render`, `cellClass`, `heatPct`, `num`, `tip`, group/section headers and `hideNarrow`, and the
same subtle heat classes renderTable applies (find the cell-class logic in renderTable; do not
invent a new colour system). Rows: S (highlighted `cv-self`, tagged "this company", kept visible
under any sort) + peers, sorted by clicking headers (default cap desc). Footer rows: **Peer median**
(numeric columns, excludes S) and **Rank** (S's rank r/N per column; direction = the column's
better-is-higher flag if it has one, else infer: returns/momentum/quality/growth/yield/spread
tightness higher-better; multiples, leverage, ATR, spread, gap lower-better; keep a small explicit
map for ambiguous keys). A small dot marks the best peer per column (Stockopedia-style winner
mark), one hue, no fills.

## 7. Charts (company_charts.js, global `CVC` only)

Port `lineChart`, `stepChart`, `scatterChart` from bonds-dashboard/web/charts.js verbatim in
behaviour (SVG, container-width, resize-safe, CSS-variable colours, tooltip). Then panels — each
`(box: HTMLElement, data) → void`, clears the box, safe to re-call:
* `CVC.relPerf(box, {subject:{sym,name,closes:[[date,px]]}, peers:[{sym,name,closes}], label})`
  → rebased-to-100 lines: subject (accent), equal-weight peer median (muted), peers faint on hover.
* `CVC.scatter(box, {rows:[{sym,name,x,y,self}], xLabel, yLabel, xFmt, yFmt, diag, logX, logY})`
  → subject filled + labelled, peers hollow with labels when ≤ 20; `diag` draws the 45° line
  ("priced as delivered"). Default pairs: perf x=r_6m y=r_1m; fund x=rev_g y=fwd_pe; cap
  x=dcf_g0 y=implied_g×100 with diag; bonds x=official code y=gs_w; val x=mult_peer y=mult_own.
  Two selects above the chart list the face's numeric columns.
* `CVC.ratingHistory(box, {row})` — from snp_hist/moodys_hist/fitch_hist (`[[date,code]]`), one
  line per agency, dots at actions, junk line at 655, y labels via `CVC.ratingLabel(code)`.
* `CVC.bondVsStock(box, {hist, us10y, stockName})` — hist = bonds_hist file, us10y = `_us10y.json`.
* `CVC.issuerCurve(box, {row, curve})` — bonds `[years,ytw,secured,distressed,price,ccy,sym]`,
  government curve of `row.main_ccy` via `curve.ccy_gov` + `curve.treasury`/`curve.curves`,
  dashed peers line = calibration[bucket][official].median/100 + interpolated gov yield at
  `curve.bucket_mid`, `calibration_eu` when the family is EU / non-USD.
* `CVC.ratingLabel(code)`, `CVC.ratingClass(code)` ('aaa','a','bbb','bb','b','ccc','d','nr').
Test each panel standalone against the real data files before integration (a scratch HTML page
under the session scratchpad served from the cockpit server is fine).

## 8. Bonds pack contract

`web/data/company_bonds.json` = `{meta, curve, rows{sym}}`; per row: identity (fam name industry
country ccys kind mkt n mat_min mat_max n_subs subs siblings bench bench_desc main_ccy), ratings
(snp snp_l moodys moodys_l fitch fitch_l official official_l agency implied implied_l gap n_gs
junk_dist split worst best), credit (out dv01_usd gs_w gs_10y dts_w px_w px_rates_w px_credit_w
dur_w ytw_w), history (snp_hist moodys_hist fitch_hist `[[date,code]]`, last_by, actions newest
first, n_actions down_90 up_90), `bonds`, `hist`. Codes: 10 per notch, 750 = AAA, 660 = BBB-, 500 =
NR, junk below 660 (line at 655). `bonds_hist/<sym>.json` = `{t, as_of, bond{sym,desc,price,ytw},
stock{sym,close}}` with `[[date, v]]` arrays; `bonds_hist/_us10y.json` = `{sym, y:[[date,v]]}`.
The `/` in a symbol becomes `__` in the filename. Refreshed twice a day by bonds-dashboard/run_all.sh.

## 9. Style rules

Cockpit tokens and existing classes for tables, chips, pills, pos/neg text; monospace numbers;
subtle red/green only on signed returns/deltas (the owner reverted a colour-wall heat map). New
classes `cv-*` only. Works at 1280 px and at phone width (tables scroll horizontally inside their
wrap). Dark theme first (the cockpit default), light must not break.

## 10. Verification (do it, do not ask)

Serve: the cockpit is already running at http://127.0.0.1:8799 (launchd; never start http.server).
Check `#company=GOOG` (bonds + hist), `NVDA`, `JPM` (route bank), `ENTERO.NS` (India, no bonds),
`0700.HK` or the Tencent line, `DTE.DE`. Verify: opens from a Markets ticker click AND from a direct
URL reload; Back returns to the tab; all five faces render with the same values as Markets for the
same symbol (spot-check three cells); medians/ranks correct on one column by hand; charts draw;
console clean. Screenshot GOOG for the report. Then bump `?v=` for any touched cockpit file.

## 11. Pointers into app.js

`C()` 723 (column helper: `{key,label,tip,...opts}`), identityCols 1059, fmt helpers 22-112,
fmtCompactNum 14987, wlMarketsCols 1112, TABS 3354, capCols 7203, boardRows 7628,
mergeFundamentals 10350, mergeValuation 10431, rotValCols 10842, rotFundCols 11081,
mergeValModels 11617, rotModelCols 11720, mergeBonds 12400, rotBondsCols 12463, renderTable 15360,
render 15765, switchTab 16137, bondsUrl 264, watchlist store WL_KEY ~276, esc 16, dispSym 245,
tvUrl 249, wlStar 584, splitHash 13519, state 13532, loadTab 13774, sparkData/loadSpark 15670,
hashchange 16982, bootRoute ~20953. Data globals (undefined = never fetched, null = failed) with
their loaders: dupData/loadDupLines 7682/7691, fundData/loadFundamentals 10336/10338,
valData/loadValuation 10421/10423, vmData/loadValModels 11341/11343, bondsData/loadBonds
12387/12389. `DATA_DIR` line 10.

## 12. Lane split and checkpoints

Lane A (company.js + company.css + index.html hooks) and Lane B (company_charts.js) run in
parallel against §7's contract; Lane A integrates at the end. Both append progress to
`COMPANY_VIEW_STATE.md` (what is done, what is next, exact file/line) every ~30 minutes of work so a
fresh agent can resume after an interruption without replaying a transcript. Write files early and
often; never keep a large file only in memory.
