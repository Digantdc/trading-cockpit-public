# SEO + AEO pages: state (resume here)

Owner ask (2026-10-20): when people search any company or do competitor analysis, the site should come
first. Example: "CRWV backlog" should land on our page, and competitor-analysis searches on the
Competitor Analysis ▸ Charts view. The site must be well optimised for SEO and for AEO (answer engines:
AI models citing the site). "Treat this as a starting point, refine, add anything."

Context: the site went indexable 2026-10-19 (`.seo-index`, `pipeline/seo_public.py`). Owner has
verified Google Search Console + Bing. Plan: `GTM_PLAN.md` §7 Phase 2.

## What gets built

| URL | Pages | Content |
|---|---|---|
| `/stock/<slug>/` | one per primary listing, within the file budget | Company page = "Competitor analysis": key facts, business, named competitors, the app's default peer set with a verdict table vs the peer median, the Charts view's three default scatters as static SVG (perf 6M×1M · growth × fwd P/E or ROE × P/B · Delivered g × Req g or delivered × implied ROE), 6-month relative performance, financial history, backlog / bonds summaries, FAQ, method. Deep links into `/#company=SYM&sec=charts|backlog|financials|peers|bonds` |
| `/stock/<slug>/backlog/` | every company in `backlog.json` (~715) | RPO, growth, coverage, conversion, book-to-bill, prepayments, timing band, disclosed counterparties, quarterly history chart + table, group peers |
| `/markets/`, `/markets/<market>/`, `/markets/<market>/<sector>/` | 1 + 22 + ≤242 | Market overview, sector table, biggest companies; full company lists per sector (the crawl path to every company page) |
| `/sectors/<sector>/` | 11 | Global sector leaders and per-market breakdown |
| `/llms.txt`, `/sitemap.xml` index + `/sitemaps/*.xml` | — | Answer-engine index; sitemaps with true lastmod (content-hash based) |

Slug = symbol lowercased, `.`→`-` (`D05.SI` → `d05-si`). Duplicate lines (`dup_lines.json`, e.g. GOOG,
TSM) get no page; `_redirects` sends them to the kept line.

## Rules applied

- No fair value, upside, analyst rating or consensus aggregate (memory: no-fair-value-columns). Valuation reads
  are the platform's inverted lens: Req g vs Delivered g, Hurdle, ROIC−WACC, implied vs delivered ROE.
- Factual, comparative language only. No buy/sell wording (MAS grey zone). A not-advice line on every page.
- Static HTML, no JavaScript on these pages: AI crawlers don't run JS.
- **Cloudflare Pages free plan = 20,000 files per site.** The rest of the site uses about 2.7k. The generator
  budgets to a soft cap of 19,000 total. Company pages are prioritised: all non-China listings, then China by
  market cap. `publish` re-checks the real count and trims the lowest priority. Never let a deploy cross 20k: a
  failed deploy freezes the whole live site.
- Output `seo_site/` is generated and **gitignored**. The weekly backup does `git add -A`, so without the ignore it
  would commit 16k files.
- Refresh cadence: weekly (pages carry an "as of" date), or `--force`. Only changed files are rewritten, so wrangler
  uploads only those. Changed URLs go to IndexNow after the deploy.

## Files

- `pipeline/seo_kit.py`: formatting, SVG charts, page shell, CSS.
- `pipeline/seo_pages.py`: data, peers, pages, sitemaps, budget. CLI: `build [--force] [--only A,B]`, `publish <OUT>`, `status`.
- `pipeline/seo_usecases.py` (compare, screens, scanners), `seo_extra.py` (research, IPOs), `seo_macro.py` (macro faces).
- `pipeline/seo_compute.py` (2026-11-24): `/research/ai-compute-economics/` report page + `/stock/<slug>/ai-compute/` for the AI compute
  tab's covered names; PDF/XLSX in `sitemaps/files-1.xml` and llms.txt. New download edition → `build_compute_econ.py` then `seo_compute.py build`.
- `pipeline/seo_edge/functions/[[path]].js`: the edge composer (live app at every public URL).
- `pipeline/seo_edge/qa/`: the view QA. `sim_setup.sh <dir>` builds a local copy of a live publish; `edge_server.mjs`
  runs the real function under Node; `seo_qa.mjs` drives headless Chrome and checks each page opens its app view.
- Hooks: `build_public.sh` step 6b runs `seo_pages.py publish`, then `seo_public.py`. `deploy_public.sh` calls
  `indexnow_ping.py --changed` after a successful publish.

## Go-live gates

- `.seo-index`: site indexable (ON since 2026-10-19).
- `.seo-pages-live`: **the page families ship only when this file exists.** Create it on the owner's "publish" word.
  Until then `seo_pages.py publish` prints "built for localhost review only". The next nightly deploy then carries
  them, or run `bash deploy_public.sh`.
- Preview: launch config `seo-pages-preview` (http://127.0.0.1:8815, serves `seo_site/`).

## Budget (measured 2026-10-20)

15,366 primary listings have a market cap. Budget 19,000 − other site files 2,716 − backlog 652 − hubs ~277 →
**15,315 company pages (99.7%)**. Free plan is enough; no Cloudflare upgrade needed. Pro ($20/mo, 100k files) only
if we add per-company subpages or "X vs Y" pair pages later.

## Progress

- [x] seo_kit + seo_pages core (company page), sample reviewed in browser (CRWV, DBS bank, backlog)
- [x] backlog pages (652)
- [x] hubs (markets, sectors), llms.txt, sitemaps, `_redirects` for dup lines
- [x] robots groups for AI crawlers. All UA probes return 200. Owner should still confirm Cloudflare ▸ Security ▸ Bots:
      "Block AI bots" OFF, AI Crawl Control not blocking.
- [x] real 404.html (live site answered every unknown path 200 with the app = soft 404s)
- [x] hooks: build_public 6b `seo_pages.py publish` → `seo_public.py`; deploy_public `indexnow_ping.py --changed`
- [x] research + IPO pages (`pipeline/seo_extra.py`, agent lane, report `state/LANE_seo_extra.md`): 37 pages (/research/ + 28 models, /ipos/ + 7 markets). Upstream bug flagged as a task: 4 India deal sizes in ipo_history.json (10x+ the company value; masked on the pages).
- [x] FINAL build 2026-10-20 01:3x SGT: 16,178 pages, checker clean (0 bad JSON-LD / broken links / dup titles / pages >150 KB); dry run 18,901 files.
- [x] full build 2026-10-20: 15,215 company + 652 backlog + 274 hub pages = 16,142 files, 274 s. Checker: 0 bad JSON-LD,
      0 broken links, 0 duplicate titles; "forbidden word" hits are false positives (business-driver text, a company
      named Consensus). Head-to-head vs named competitors added for "X vs Y" searches.
- [x] publish dry run on a clone of web_public: 18,864 files (cap 20,000); sitemap index (companies 15,867 URLs, hubs
      274, core 4); robots with AI groups; llms.txt; 334 redirects; 404.html; 30 _headers rules.
- [x] IndexNow deploy hook also requires `.seo-pages-live` (otherwise Bing would be sent 16k not-yet-live URLs).
- [x] QA 2026-10-20: every page opens its exact app view (see Decisions log). Built 16,160 pages, 18,896 files.
- [x] **LIVE 2026-10-20 ~14:20 SGT** (owner: "publish once all checks pass"). `.seo-pages-live` created; pre-flight
      build_public (18,896 files, 0 over 25 MiB, `wrangler pages functions build` OK) → `deploy_public.sh --status-only`
      (ships the verified snapshot as built; 16,173 files uploaded + Functions bundle + _routes.json).
      Live checks: 42/42 pages open their exact app view (seo_qa.mjs against markets.digantdc.com); every family
      200 + composed; /stock/crwv → 308 slash; dup line → 301; unknown → 404; robots/sitemaps (15,654 company + 506 hub
      URLs)/llms.txt 200; GPTBot, ClaudeBot, PerplexityBot, OAI-SearchBot, Googlebot, bingbot get 200 + crawler copy;
      pages.dev mirror sends x-robots-tag: noindex (set in the function: _headers rules skip Function responses).
- [x] Title casing fix after go-live (screen + compare-family titles: "Lowest Forward P/E"; crumbs no longer lower-case
      acronyms) → rebuilt 163 pages, redeployed; the deploy hook pinged IndexNow with the changed URLs.
- [x] IndexNow full ping (sitemap mode): 16,161 URLs accepted (HTTP 200 ×2). changed_urls.txt empty.
- [x] Google Rich Results Test (live Googlebot render) on /stock/crwv/, /markets/compare/forward-pe/,
      /screens/lowest-forward-pe/singapore/: crawled OK; Breadcrumbs valid (+ Dataset on compare, 1 non-critical =
      no license — deliberately none, TradingView data); Googlebot's rendered DOM IS the app view (CRWV Charts pane,
      ▦ grid with med_fwd_pe selected, Singapore + th.sorted fwd_pe), own canonical, crawler copy removed after paint.
      Note: skins.js tabTitle() prefixes the daily skin glyph to document.title, so Google sees "⚡ CoreWeave …".
      DONE 2026-10-20 (owner: "drop the emoji on search pages"): skins.js tabTitle() returns early when
      <meta name="app-route"> exists (cache-buster skins.js?v=9); the app at / keeps its glyph. Verified locally (sim +
      15/15 QA), live, and in Google's render ("CoreWeave (CRWV) Competitors, Backlog & Valuation").
- [x] Cloudflare checked by owner 2026-10-20 (new dashboard: Security ▸ Settings ▸ "Configure AI bot policies"):
      Search, Agent, Training all "Allow (do not block)"; Bot Preference Sync OFF (live robots.txt = ours, verified).
- [x] Owner resubmitted sitemap.xml in Search Console 2026-10-20 (GSC had read it before go-live: Type "Sitemap",
      4 pages). Now Type "Sitemap index", Success, 0 discovered while Google fetches the children. Children verified
      live as Googlebot: valid XML, 200 application/xml, companies-1 15,651 + hubs-1 506 + core 4 = 16,161 URLs, 0 dups,
      0 off-host, lastmods valid; 12 random URLs 200; robots.txt has no Disallow. Next: discovered → ~16,161 within
      a day or two, then indexed count under GSC ▸ Indexing ▸ Pages over weeks.
- [ ] Watch: Functions free tier 100k invocations/day (Cloudflare dashboard ▸ Workers & Pages ▸ digantdc-markets ▸
      Metrics). Above it → Workers Paid $5/mo.
- [x] (was) owner review → `touch .seo-pages-live` → `bash deploy_public.sh` → `python3 pipeline/indexnow_ping.py`
      (sitemap mode = every URL once) → `: > state/seo/changed_urls.txt` → owner resubmits sitemap.xml in Search Console

## Decisions log

- 2026-10-20 (QA pass, owner: "all pages exactly the same as the app … all use cases covered"):
  * Use-case families added (`pipeline/seo_usecases.py`): /markets/compare/ (Countries board, families valuation · returns ·
    capital · macro-economy via dash-ctryfamily + face seeds) and /markets/compare/<metric>/ (31 ▦ grid metrics via
    dash-rotctrygridm; text = macro_grid.json, the app's own precomputed grid); /screens/<screen>/[<market>/] (7 screens ×
    22 markets: Markets table + face seed + sort=key.dir, $50M/day gate as the app); /scanners/ (11 scanner tabs, app
    defaults). Macro faces (/macro/…) in `pipeline/seo_macro.py` (agent lane).
  * `<meta name="app-state">` seeds → the composer writes localStorage before the app boots (grid metric, face, family).
  * Routes now state EVERY Markets filter (U.rot_q) so nothing a returning visitor set leaks into a page's view.
  * APP BUG FIXED (web/app.js bootRoute, cache-buster 461→462): #macro…?query and #macro/countries?query filed the
    filters under the alias tab, so shared links to the ▦/🌐 boards silently dropped their filters. Now applied to
    'rotation'. Found by the session-mode QA (gics=Energy leaked into the P/E grid).
  * QA tools, now in `pipeline/seo_edge/qa/`: seo_qa.mjs (Node + headless Chrome over CDP; fresh = new storage per page,
    session = one returning visitor) reads each page's app-route/app-state and checks the app's live state (tab, face,
    filters, sort, grid metric, family, company sym/sec, canonical, crawler copy removed). Serve the sim with
    edge_server.mjs (wrangler pages dev drops connections on long runs).
  * RESULTS: static 16,160/16,160; browser fresh 636/636 (every non-company page + 5 companies per market + 20 backlog),
    session 170/170. Byte check: a composed page keeps every line of the app's index.html.
  * Company pages now open Competitor Analysis ▸ **Charts** (`#company=SYM&sec=charts`), the owner's original example
    for competitor-analysis searches (was Overview). Re-QA after the switch: fresh 130/130 (110 companies across all
    22 markets + 20 backlog), session 57/57 (company pages interleaved with hubs).
  * Pixel proof (scratchpad shot_pair.mjs: public page vs the app at the same route + settings, fresh storage, same
    viewport): with prefers-reduced-motion (the daily skin animates its background), compare/forward-pe and the
    SG lowest-P/E screen are 0-pixel identical; CRWV Charts and US tech differ only in the 24×16 px animated logo badge.
  * The app.js fix went live with the normal deploy (live serves app.js?v=462.6edc789e1e53).
  * Static validation of all 16,143 pages: 0 problems (valid symbols, regions, GICS, metrics, families, sorts, tabs,
    model ids; filters cleared).
- 2026-10-20 (later) owner: "EXACT same view as markets.digantdc.com". The static app-look design was not enough →
  **edge composer** `pipeline/seo_edge/functions/[[path]].js` (Cloudflare Pages Function). For /stock/, /markets/,
  /sectors/, /ipos/, /research/ (`_routes.json`) it returns the LIVE app shell with `<base href="/">`, a first-in-head
  script that replaceState()s the address to `/#<route>` (+ CV_BOOT for companies), this page's own head tags
  (title/description/canonical/JSON-LD, between `<!--ssr-head-->` markers), and the crawlable text (`<!--ssr-body-->`)
  at the end of body, removed once the app paints. Result: people get the exact app view, crawlers get the text, and
  Google gets this URL's title/canonical. Routes come from `<meta name="app-route">`: companies `#company=SYM`,
  backlog `&sec=backlog`, markets `#rotation?sector=<Region>[&gics=<Sector>]`, sectors `#rotation?gics=…`, /markets/
  `#countries`, /sectors/ `#msectors`, research `#mrm/<id>`, IPOs `#ipo/live?m=<Market>`. The static page stays the
  fallback (function error, passThroughOnException). `<base>` matters: without it the preload scanner fired 55
  requests under /stock/<x>/ per view (404s + 55 invocations). Verified locally with `wrangler pages dev` (launch config
  `edge-compose-test`, port 8817): CRWV, NVDA, CRWV backlog, SG financials, India IPOs, M-013 all open the real app;
  1 request/one invocation per page view; `wrangler pages functions build` compiles.
  **Limit:** Pages Functions free tier = 100,000 invocations/day (one per public-page view; assets are free). Above
  that, upgrade to Workers Paid ($5/mo, 10M/month). The $20 zone Pro plan does not raise it.
  Go-live installs it: `seo_pages.py publish` (live) copies pipeline/seo_edge/functions → sp500-dashboard/functions
  (wrangler pages deploy picks up ./functions from deploy_public.sh's cwd) and writes `_routes.json`; not live → it
  removes its own functions dir.
- 2026-10-20 owner chose "Match the app's look": seo_kit carries the cockpit's tokens (styles.css light + dark via prefers-color-scheme), page-header + nav-bar groups (links into the app; Competitor Analysis lit with the ticker chip), a dashed 'Browse' row for the public pages, and company.css's cv-top sub-tabs (jump links), header card + tiles, returns strip, overview grid, chart boxes. Own 9 KB CSS, NOT the app's 225 KB stylesheet (fast; can't break when app CSS changes). Money in the app's compact style ($33.9B); bond count = company_bonds n_all (as the app).
- Static pages, not Pages Functions: crawlable by every engine with no runtime limits (Functions = 100k req/day free).
- One rich page per company (+ backlog page where SEC data exists), not a page per tab: the 20k-file cap, and
  topic subpages for 16k companies would be thin.
- Peer set = port of company.js cvPickPeers (comp / ind / indm / secm / route, size bands, rho from the packs), so
  the static page and the app show the same peers. Verified: CRWV app Charts says "20 peers (Competitors, similar
  size)", same as the page.
- Charts = the app's CV_SC_DEFAULT scatters (book businesses: CV_SC_BOOK), skipped when the subject lacks a value.
