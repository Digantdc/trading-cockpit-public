# PRODUCT_LAB_STATE — Competitor Analysis ▸ Product sub-tab (started 2026-10-27)

Owner ask (2026-10-27): one page per company that explains the PRODUCT and the technology in depth — what they build and
how it works, R&D, how it is made, suppliers and customers, whether it is the bottleneck / critical element of its chain,
the moat, the next few years' line-up, whether it is a breakthrough, where it stands against competitors in product
development, management commentary from the calls, leadership interviews and product showcases, the company site link,
and for loss-makers the plan to become profitable. Refine the prompt to what a top hedge-fund product analyst would
ask, then build it with cards and graphics, and ship it on markets.digantdc.com.

## Design (decided 2026-10-27)
- Tab: `#company=SYM&sec=product` on every company page (hook-in module, same pattern as Backlog).
- Files: web/company_product.js + web/company_product.css (new), hooks in web/company.js (CV_SECS 'product', pane
  #cv-plab, plabRender(S, peers) in cvRepaintPeers + cvSecEarly, plabRedraw in cvShowPane), tags in web/index.html.
- Data: research lanes write state/plab/out/L<nn>.json (one JSON array per lane; schema state/briefs/product-lab-schema.md)
  → `python3 pipeline/build_product_lab.py` validates + merges → web/data/plab/co/<SYM>.json (one file per company)
  + web/data/plab/index.json (coverage rows, theme landscape, ranks, as_of). Theme definitions: state/plab/product_themes.json (tracked; data/ and web/data/ are git-ignored).
- Pages inside the tab (split by scope): `<SYM> product` (verdict · tiles · products · value chain · moat · roadmap ·
  race · management · leadership + links · profitability plan · risks · sources) · `Landscape` (themes, ranked
  companies, startups to watch, best-positioned shortlist) · `Race` (the company's arena as a dense matrix) ·
  `Coverage` (every profiled company, sortable).
- Companies without a deep profile get a light card from company_profiles.json (products/customers/moat/competitors
  chips) + the coverage count + a link to the company site.
- Live numbers (R&D % of revenue, gross/operating margin, revenue growth, margin history) come from TradingView via the
  Financials shards (web/data/fin/<xx>.json) and fundamentals — never from the research text.

## Wave 1 universe (56 companies, 12 lanes; briefs state/briefs/product-lab-L01..L12.md; lanes.json lists symbols)
L01 AI compute · L02 foundry & memory · L03 WFE/litho · L04 packaging/test · L05 optics · L06 power & cooling ·
L07 power gen & nuclear fuel · L08 power semis & materials · L09 neoclouds/servers · L10 healthcare A (LLY NOVO ISRG VRTX)
· L11 healthcare B (CRSP ALNY INSM TEM) · L12 frontier (TSLA RKLB ASTS IONQ). Research agents: cockpit-researcher on Opus,
≤ 6 at once (owner's session limit), fetch budget 4 searches + 6 fetches per company.

## Progress
- [x] 2026-10-27 schema brief + 12 lane briefs + this state file
- [x] lanes L01–L06 done 23:05–23:35 SGT (30 profiles, Opus, ~360–490k tokens and 40–53 min each)
- [x] L07, L09, L10, L11, L12 done by 00:30 SGT 10-28 · L08 cut off by the OWNER'S USAGE LIMIT (429, reset 03:30 SGT) after
      4 of 5 companies; NVTS + ENTG cited marketbeat.com (banned → builder skips them). Gap fill = fresh small agent
      (state/briefs/product-lab-L08b.md: append WOLF, replace the two sources), never a transcript resume.
      Lesson: 12 Opus lanes × ~300–490k tokens in one evening hit the 5-hour limit — ≤ 6 concurrent AND ≤ ~8 per window.
- [x] pipeline/build_product_lab.py (validate + merge + index + landscape ranks) — `--check` validates lane files
- [x] state/plab/product_themes.json (21 themes in 4 groups)
- [x] web/company_product.js/.css (v1) + company.js hooks (v42, 5 anchored edits, snapshots in state/snapshots/*.pre-product) + index.html tags
- [x] UI fixture L00.json deleted (NVDA superseded by L01)
- [x] 2026-10-27 ~23:40 SGT FIRST PUBLISH: deploy 036c99dc (30 profiles) — the first attempt hit a Cloudflare auth error because the
      wrangler OAuth token expired at the minute the upload started (tokens last 1 h; `wrangler whoami` refreshes them —
      deploy_public.sh now gets one in front of it when run by hand); re-run published clean
- [x] localhost verification (browser: company page, Landscape, Race, Coverage, AAPL fallback, 375 px — no console errors, no overflow)
- [x] 2026-10-28 ~05:30 SGT WAVE 1 COMPLETE: 56 profiles, 0 validation errors (L08b gap fill wrote WOLF + replaced two
      MarketBeat sources with official pages; NVTS/ENTG notes disclose their call quotes came via a third-party transcript)
- [x] deploys: 036c99dc (30) · d6e6cd3b (53) · final (56) — see state/plab/deploy_4.log; `bin/cockpit deploy verify` OK
- Known gaps (wave 1; links FILLED 10-28 by the links lane below): interview links on only 8 of 56 profiles (IR/filings used the budget); no official transcripts for
  most companies (quotes come from releases, decks, 10-Ks or named press); Q3-26 calls for most names land late
  Oct–Nov 2026 → the first refresh should run mid-November.
- [x] 2026-10-28 refresh mechanism: `--due` + refresh brief + scheduled task `product-lab-refresh` + first pass — see Refresh below
- [ ] follow-ups: wave 2 L23–L26 (held — see Wave 2 below), SEO text for the product page (pipeline/seo_pages.py)

## Wave 2 (started 2026-10-28 07:36 SGT — 56 more companies → ~112 profiles; briefs state/briefs/product-lab-L13..L26.md)
L13 CPU/mobile/AI-connectivity silicon (INTC QCOM ARM ALAB) · L14 design software, AI platforms & quantum (CDNS SNPS PLTR RGTI
QBTS) · L15 test/probe/inspection (TER FORM CAMT ONTO) · L16 back-end process, substrates & rack integration (6146.T ACMR
3037.TW FLEX) · L17 storage (STX WDC SIMO) · L18 optics & networking (CIEN CSCO 300502.SZ GLW IPGP) · L19 grid builders & on-site
power (PWR STRL NVT BE) · L20 analog & power management (ADI TXN STM MPWR) · L21 nuclear fuel & SMRs (CCJ UEC NNE SMR) · L22 AI
data-centre hosts & servers (IREN CORZ APLD HPE) · L23 gene editing, FcRn & organs (NTLA BEAM ARGX UTHR) · L24 metabolic, liver &
oncology (VKTX MDGL SMMT) · L25 AI in biology (NTRA GH RXRX SDGR) · L26 eVTOL, lunar & Earth observation (ACHR JOBY LUNR PL).
All 56 symbols verified present in web/data/cv/index.json; lanes.json extended to 112 symbols (no duplicates).
Pacing rule in force: ≤ 6 lanes at once, ~8 lanes (≈ 40 companies) per 5-hour window; measure `get_usage` between batches.
- [x] 07:47–08:45 SGT batch 1 = L13–L18 (25 companies, Opus, 275–430k tokens and 31–51 min per lane) — 5-hour window 21% → 91%,
      weekly 67% → 77% (two sibling sessions were running too)
- [x] 08:31–09:10 SGT batch 2a = L19–L22 (16 companies) in the fresh window — window 33% at 09:13, weekly 81%
- [x] 09:05 SGT `--check` 0 errors (5 warnings: en-dash year ranges 6146.T / 3037.TW, APLD 'not dated', no quotes 3037.TW + SIMO) ·
      build 97 profiles · deploy_public.sh --strict rc=0 (deploy fab18512, log state/plab/deploy_w2a.log) · deploy verify OK ·
      41 new company files live (curl 200)
- [x] builder fix 2cd22cd: norm_when (links session, 07:59) crashed with KeyError on 'End-2026' → `.lower()` before the lookup
- [ ] HELD by the parent session's pacing decision (owner away; the weekly headroom is needed for his other work and the daily
      data check): L23 (NTLA BEAM ARGX UTHR) · L24 (VKTX MDGL SMMT) · L25 (NTRA GH RXRX SDGR) · L26 (ACHR JOBY LUNR PL) = 15
      companies wait for the weekly reset 2026-10-30 17:00 SGT, unless the owner says "continue now".
      RESUME: from the sp500-dashboard folder spawn 4 cockpit-researcher agents (model opus; ≤ 6 at once) with the prompt
      "Working directory: ~/Trading View/sp500-dashboard. Read state/briefs/product-lab-schema.md fully, then
      state/briefs/product-lab-L<nn>.md, and do what the lane brief says: write ONE valid JSON array to state/plab/out/L<nn>.json,
      re-writing the whole file after each company; the web budget in the brief is a hard cap — when it is used up, finish the
      rest from knowledge and stop; reply in ≤ 10 lines" for nn = 23, 24, 25, 26 → `python3 pipeline/build_product_lab.py --check`
      → build → `bash deploy_public.sh --strict` → `bin/cockpit deploy verify` → commit by path (state/plab/out/L2[3-6].json, this
      file) + push. A cut-off lane is finished by a fresh small agent told which symbols are missing (pattern: product-lab-L08b.md).
- Wave-2 caveats (each profile's notes say so): Q3-26 reports after 10-28 are not in (most of the 41 report late Oct–Nov → the
  refresh job picks them up); no official transcripts for most → quotes from releases, filings, decks or named press; ADI / TXN /
  MPWR / CSCO / IPGP quotes came via third-party transcript pages the builder does not ban; 3037.TW (site certificate failed) and
  SIMO (IR 403) have no quotes; INTC's concentration is the FY2023 split (labelled); interview links are empty on most of the 41
  (the links lane can run its batches on them next); APLD's Polaris Forge 2 tenant is an unnamed hyperscaler, not CoreWeave as the
  brief guessed; FLEX plans to spin off Cloud & Power Infrastructure in early 2027; CORZ stays independent after the vote.

## Refresh (set 2026-10-28) — profiles follow the reports, not the clock
- Trigger: `python3 pipeline/build_product_lab.py --due` (no LLM, ~1 s) lists every profile whose company reported a quarter
  after the profile's `as_of` (TradingView report dates `rel` / `nxt` in web/data/fin, refreshed nightly), or that was written
  within 14 days after a report but carries no quote from it (the wave-1 miss: LRCX's 10-21 call), or that is older than
  120 days (the only rule for listings TradingView has no dates for, e.g. 0522.HK). It writes state/plab/due.json (reasons,
  lanes, the agent prompt per lane, next reports; committed with each refresh) and one input file per lane,
  state/plab/due/R<date>-<n>.in.json (the current profiles; git-ignored, regenerated every run). Lanes: ≤ 5 companies grouped
  by theme, ≤ 6 lanes per run, the rest wait for the next run. `--force SYM,SYM` adds symbols by hand; `--today` simulates a date.
- Research: one cockpit-researcher (Opus) per lane follows state/briefs/product-lab-refresh.md — reads the current profile and
  updates only what the report changed (mgmt.quotes, guidance_gist, credibility, plan_to_profit, roadmap statuses + new items,
  verdict.watch, products[].stage, new sources with new ids, as_of = today; ≈ 2 searches + 4 fetches per company) and writes
  state/plab/out/R<date>-<n>.json. The builder reads L*.json and R*.json; the newest as_of wins per symbol (a later file wins a
  tie), so a refreshed row replaces the wave row and the page header shows the new profile date.
- `--diff state/plab/out/R<date>-<n>.json` prints one line per refreshed profile (what moved) and a MATERIAL summary (stance /
  position / breakthrough / bottleneck / plan-to-profit changes) for the log line and the owner notification.
- Schedule: Claude scheduled task `product-lab-refresh` — Tue + Fri 13:30 SGT in Feb, May, Aug, Nov (cron `30 13 * 2,5,8,11 2,5`),
  the same mechanism as backlog-q3-refresh, which runs at 11:30 on the same days with ≤ 2 agents — the 2-hour stagger keeps the
  owner's ceiling of ≤ 6 concurrent agents / ≈ 8 per 5-hour window. Steps: --due → spawn lanes → --check → --diff → build →
  deploy_public.sh --strict → deploy verify → log line below → commit by path (R files, due.json, this file) + push → ntfy only
  on a material change. Off-season reporters (Oracle, Broadcom, Micron…) wait for the next reporting month; a profile with a
  schema error is skipped by the builder, so the old row stays live until the lane is fixed.
- By hand: `--due` → spawn the lanes in due.json (one Opus cockpit-researcher per lane with its `prompt`, prefixed by the
  working directory) → the same steps. Page wording unchanged: the header tooltip and How to read already say "re-checked
  after each earnings season".

## Refresh log

- 2026-10-28 · scheduled task product-lab-refresh CREATED (Auto mode; first run Tue 2026-11-03 13:30 SGT)
- 2026-10-28 · refreshed: LRCX (R20261028-1 — the wave-1 lane had missed the 10-21 report; one Opus lane, 2 searches + 4 fetches, ~11 min) · material: none (December-quarter guide raised to $8.60bn ±$0.4bn; China back to 35% of revenue, so verdict.one no longer says China's share is falling; +3 quotes, +2 roadmap items, +3 sources; no transcript readable) · left out: none · publish: ok (deploy 2427b71c, deploy verify OK) · scheduled task product-lab-refresh NOT yet created: the auto-mode permission classifier refused create_scheduled_task — the parent session was refused too (auto-mode classifier); full definition ready in state/briefs/product-lab-refresh-task.md (git-ignored) for the owner to create, or allow mcp__scheduled-tasks__create_scheduled_task and ask a session to retry
- 2026-12-03 · refreshed: 089030.KS 007660.KS CRDO MRVL 403870.KS NNE CRM SNOW · material: NNE plan_to_profit (STS transport ~$1.2M revenue in four months since May 2026 purchase) · left out: none · publish: ok

## Links lane (2026-10-28, side session product-lab-links) — leadership interviews, showcases, call pages
- Gap after wave 1: interviews on 8/56 profiles, showcases on 32/56 (research budgets went to filings and calls).
  Fix = separate cheap LINK lanes, never profile rewrites: brief state/briefs/product-lab-links.md (git-ignored; 6 batches
  B1–B6 of ≈10 companies, Sonnet cockpit-researcher, ≤22 searches + ≤22 fetches per batch; per-company leaders, official
  domains and the links the profile already had). Batch map state/plab/links/_batches.json (tracked).
- Lane output state/plab/links/B<n>.json = [{s, interviews[{t,u,d,outlet}], showcase[{t,u,d}], transcripts[{t,u,d}]}] —
  links only. Rule for the agents: a URL is either a page they opened or copied verbatim from a search result.
- Builder: merge-links runs in EVERY build and --check (load_links + merge_links, called from load_rows): fills an empty
  interviews / showcase / transcripts list, appends URLs the profile lacks (utm- and YouTube-id-aware dedupe, newest
  first), drops bad URLs + BAD_HOST + LINK_BAD_HOST aggregators with warnings, caps 6/5/4 per group, touches no other
  field. Summary line "merge-links: …" on every run.
- pipeline/plab_links_check.py: liveness of every batch URL (YouTube through oEmbed; 403/429/timeouts = blocked, NOT
  dead); --prune removes the dead entries from the batch files; --profiles adds the profiles' own links. Run it after
  every link lane, before the build.
- Result 2026-10-28 ~09:00 SGT (deploy 0fac59a3, deploy_public.sh --strict rc=0, log state/plab/deploy_links.log): +95 interviews, +39 showcases, +15 call pages → 48/56 · 49/56 · 54/56 profiles. 150 URLs,
  0 dead, 11 behind anti-bot 403 walls (TSMC, SCMP, Fierce, CoreWeave IR — fine in a browser). 5 entries dropped by hand
  (a podcast directory, the Dow Jones rendering host ×2, an unverified MassDevice item, a paywalled STAT+ piece).
- Still without interviews (8): 005930.KS 300308.SZ AMKR CRDO ETN FN INSM MOD. Without showcases (7): 0522.HK BWXT CEG ENTG FN KLIC LLY.
  Next pass (when wanted): Korean/Japanese-language searches for Samsung, Amkor (Korea), Advantest; CNBC/Bloomberg name
  queries for CRDO FN MOD ETN; the Q4-style IR event lists render by JavaScript, so fireside-chat pages need a browser.
  Owner decision 2026-10-28: no second link pass now — the refresh lane (`--due`) fills these gaps when each company's
  profile comes due; its brief should carry the two lists above and the search hints.
- Follow-up found by lane B2: KLIC's leaders block is stale — Dr. Raj Talluri was appointed President & CEO on 2026-08-17
  (investor.kns.com); the profile still says Lester Wong, interim. Fix in the next refresh lane, not here.

## UI changes (2026-10-28, owner screenshots)
- Roadmap timeline v2: axis fixed 2025→2030 with later items past a break; labels placed collision-free (rows above/below,
  centred or flagged, seeded multi-pass). Sweep: 97 profiles × 340/700/959 px → 0 overlaps / crossings / clips / drops.
- Coverage v2: grouped by SEGMENT (main theme → 9 chain segments: tools & materials · chips & foundry · memory · networking
  & optics · servers & GPU clouds · power, grid & cooling · nuclear · healthcare · frontier; PLAB_SEGS in company_product.js —
  map any NEW theme id there, unmapped ones fall back by theme group). GICS sector was assessed and rejected as the default:
  68 of 97 are Information Technology. Group-by chips: Segment · Sector · Theme group · Main theme · None. Every column name
  opens sort + tick-box filters (Company: market, size, pick; Sector; Stance; Position; Moat score + width; Breakthrough;
  Themes: segment + any theme; Score bins; Profile date + evidence; The call: words, bottleneck, sole source, P&L, conviction).
  State in PLAB.cov + localStorage 'plab.cov.v1' (the Product page is not in the URL).

## Resume recipe (fresh session)
1. `ls state/plab/out/` — which lanes have output; `python3 pipeline/build_product_lab.py --check` validates them.
2. Missing lanes: spawn cockpit-researcher (model opus) with "Read state/briefs/product-lab-L<nn>.md and do what it says".
3. `python3 pipeline/build_product_lab.py` → `bash deploy_public.sh` → `bin/cockpit deploy verify` → commit by path.
4. After a link lane (state/plab/links/B<n>.json): `python3 pipeline/plab_links_check.py --prune`, then step 3.
- 2026-11-10 · refreshed: ONTO 300308.SZ CCJ CEG LEU OKLO SMR VST ETN FLEX GEV PWR MPWR NVTS ON STM WOLF TEM ALNY CRSP INSM VRTX LLY NOVO-B.CO IONQ PLTR ASTS RKLB · material: plan_to_profit figures rolled to Q3 for SMR NVTS WOLF TEM CRSP INSM IONQ ASTS RKLB (INSM near-breakeven → loss widened, operating loss $89.4M); no stance/position/breakthrough moves; OKLO first Aurora plant slipped to 2028-2029 · left out: none · publish: ok

## 2026-11-28 · Production + Buyers pages, visual product page → see state/PLAB_PRODUCTION_STATE.md
Owner: "Product page is text heavy" + production QoQ/YoY, ramps planned vs actual, transitions, customer split.
New pages Production · Buyers (web/plab_prod.js); company page products = lifecycle board, + Anatomy, Generation leap,
Production strip; text folds in company_product.js v6. Data: pipeline/build_plab_prod.py ← state/plab/prod/P*.json.

## Wave 3 — AI sector, US → Taiwan → Korea (started 2026-11-29 09:05 SGT; owner: "start building product pages for other companies … AI sector … US, then Taiwan, Korea")
Universe = AI names in the owner's watchlists (Trading View/watchlist/*.txt) + the obvious AI majors, not yet profiled,
present in web/data/cv/index.json. Cross-listings reuse the home profile (plabKeyFor → cvSameCompany): 2330.TW → TSM,
ASX → 3711.TW. SKHY ↔ 000660.KS and UMC ↔ 2303.TW miss cvSameCompany's 2% market-cap match → explicit ADR map needed.
Lane briefs state/briefs/product-lab-L28..L44.md (as_of 2026-11-29; shared tail: "check" leads must be verified).
- US (7 lanes, 31): L28 MSFT GOOGL AMZN · L29 META ORCL SPCX · L30 APH CLS TTMI SMTC AAOI · L31 RMBS SITM MTSI GFS TSEM ·
  L32 CAT VICR POWL TLN NRG · L33 GLXY HUT WULF CIFR RIOT · L34 IBM CRM NOW SNOW DDOG
- Taiwan (6 lanes, 29): L35 2454.TW 3661.TW 3443.TW 5274.TWO · L36 2317.TW 2382.TW 3231.TW 6669.TW 2376.TW ·
  L37 2308.TW 3017.TW 3324.TWO 2059.TW 3653.TW · L38 2383.TW 2368.TW 8046.TW 3189.TW 6274.TWO ·
  L39 3711.TW 2449.TW 6223.TWO 6515.TW 2408.TW · L40 2345.TW 3665.TW 3533.TW 2303.TW 2327.TW
- Korea (4 lanes, 19): L41 009150.KS 007660.KS 000150.KS 222800.KS 353200.KS · L42 010120.KS 267260.KS 298040.KS 034020.KS 001440.KS ·
  L43 089030.KS 058470.KS 095340.KS 403870.KS 039030.KS · L44 035420.KS 018260.KS 017670.KS 066570.KS
- Later US wave (not briefed): PANW CRWD NET MDB APP PATH · SYM AUR MBLY ZBRA SERV · LSCC KEYS MKSI UCTT ICHR VECO AEHR NVMI · NTAP NOK.
Pacing: ≤ 6 lanes at once, ≈ 7–8 per 5-hour window. Window 1 (to 12:20 SGT): L28–L33 launched 09:05, L34 when one ends.
Window 2: Taiwan L35–L40. Window 3: Korea L41–L44 + visual-scene lanes for every new profile (plab_vis_digest.py → V lanes).
After each wave: `python3 pipeline/build_product_lab.py --check` → build → add the lanes to state/plab/lanes.json (this
also grows the earnings deep-dive universe — by design) → scenes → localhost check → deploy_public.sh --strict → deploy verify → commit by path.
RESUME: spawn cockpit-researcher (model opus) per missing lane with "Working directory: ~/Trading View/sp500-dashboard.
Read state/briefs/product-lab-schema.md fully, then state/briefs/product-lab-L<nn>.md, and do what the lane brief says …";
a cut-off lane is finished by a fresh small agent told which symbols are missing (pattern L08b), never a transcript resume.
### Wave 3 log
- 09:05 SGT L28–L33 launched (6 Opus lanes); 5-hour window 1 %, weekly 21 % at launch.
- 09:35 SGT twins fix (526a091) LIVE via a sibling session's deploy (verify OK; SKHY shows "profiled under 000660.KS").
- 09:37 SGT L28 (MSFT GOOGL AMZN) + L29 (META ORCL SPCX) done, --check 0 errors; window 45 %, weekly 27 % → L34 launched.
  SPCX: xAI + X are a third segment ("SI"); Colossus GPU rentals (Google, Anthropic) → listed_names "xAI" → SPCX.
  ORCL call quotes via a third-party transcript (no IR transcript); SPCX 424B4 too large to fetch (8-K / 10-Q used).
- 09:50 SGT L30–L33 done (0 errors after the L31 agent fixed TSEM's product role) → build 124 profiles; lanes.json += L28–L33;
  Coverage segment "AI models & software" (software_ai split from Frontier tech; company_product.js v10).
  PUBLISHED deploy 0ce5dd4e (deploy_public.sh --strict rc=0, log state/plab/deploy_w3_us1.log), deploy verify OK, live n=124.
  Brief leads that were stale (profiles carry the corrected facts): NRG CEO Robert Gaudette (2026-04-30), Cipher Mining →
  Cipher Digital (2026-02-24), Vicor "2nd Gen VPD", TeraWulf sold its Abernathy JV stake. L22's CORZ/APLD still say "Cipher Mining".
  Scenes (picture story) not yet made for the 26 — they show Classic until the V lanes run.
- 09:52 SGT window 58 %, weekly 29 % (6 lanes ≈ 6 % weekly, ≈ 8 % of a window each) → Taiwan L35–L37 launched early; L38–L40 after the 12:20 reset.
- 09:55 SGT scene digests written: V10 (MSFT GOOGL AMZN META ORCL SPCX APH CLS TTMI SMTC AAOI RMBS SITM) · V11 (MTSI GFS TSEM
  CAT VICR POWL TLN NRG GLXY HUT WULF CIFR RIOT). V-lane prompt: "Read state/briefs/plab-visual-schema.md fully (incl. the
  ADDENDUM) and state/plab/visual/in/V<nn>.in.json; write ONE JSON array to state/plab/visual/V<nn>.json …; no web" → then
  `python3 pipeline/build_plab_prod.py` (writes web/data/plab/vis/). Launch after the 12:20 reset with L38–L40.
- 11:01 SGT L34 (IBM CRM NOW SNOW DDOG) done, 0 errors (82 min — longest lane). All 31 US written. Window 82 %, weekly 32 %
  → nothing new until the 12:20 reset. L34 ships with Taiwan batch 1 (L35–L37, running since 09:52).
- 11:20 SGT L35–L37 done (0 errors) → build 143; lanes.json += L34–L37. PUBLISHED (log state/plab/deploy_w3_tw1.log).
  Corrections found: Wiwynn CEO William Lin (Emily Hong = chair); Gigabyte chairman Dandy Yeh; GUC's TSMC stake % unconfirmed
  (left out). Window hit 96 % at 11:15 (siblings too) → timer wakes the session 12:22 for L38–L41 + V10/V11.
  Deploy 13cef0aa verify OK; live check must use the hashed URL (index.html inlines data hashes; plain /data/plab/index.json
  is an immutable edge copy and can look stale — the app never requests it).
- 14:09 SGT window reset (6 %, weekly 35 %); owner: "continue … token efficiency + faster completion" → L38–L43 launched; digests V12 (L34 + 5 TW) and V13 (9 TW) written
- 15:05 SGT Product ▸ BUILD-OUT page (owner: SpaceX data centres, 13 GW / $1T path, bear→bull, capex, rental prices, scale):
  web/plab_build.js + .css (hook: 1 line in company_product.js plabPaint; chip only where data exists), pipeline/build_plab_build.py,
  data state/plab/build/SPCX.json (sites C1/C2/Starbase/Cochise, targets, scale vs Nvidia racks, capex/funding, $/W-yr ladder,
  scenarios, gates; numbers from the AI compute ledger + Nomura Figs 8–9 + 5 web searches). Musk's YE27 range is $500B–$1T
  ($500B "more likely", Q3 call 20-Oct). PUBLISHED deploy eff16c5a (carried sibling fix cf8d57d), verify OK. Brief state/briefs/plab-buildout.md.
  Next candidates for the same page: CRWV NBIS IREN ORCL MSFT META AMZN (data from the compute ledger).
- 14:56 SGT L38 L39 L40 (Taiwan done, 29) + L42 L43 (Korea) built → 174 profiles; lanes.json += L38–L40, L42, L43; PUBLISHED (log state/plab/deploy_w3_tw2.log). Twins now UMC → 2303.TW, ASX → 3711.TW. Running: L41 L44 + scenes V10–V13.
- 15:19 SGT L41 + L44 done → ALL 79 wave-3 profiles researched (177 total); lanes.json += L41, L44; PUBLISHED (log state/plab/deploy_w3_kr.log). Scenes: V11 done (VICR leap dropped — unrelated metrics); V10 V12–V16 running, V17 (L44) queued.
- 20:34 SGT scenes V10–V19 done (V15–V17 cut by the 5-hour limit at 18:40, gap-filled by fresh V18/V19) → 177/177 profiles have scenes; plab_story.js v5 ("N dies", evo better:higher). Build-out pages for CRWV, NBIS, ORCL (agents, brief state/briefs/plab-buildout-lane.md); renderer now data-driven (cap scale, year columns, headings, funding/need, price marks). FINAL PUBLISH dc6312c5 verify OK; live (hashed): plab 177, vis 177, build CRWV NBIS ORCL SPCX.
- 21:44 SGT Build-out pages for IREN, MSFT, GOOGL, AMZN, META (5 agents, ~210–280k tokens each, ~20–25 min); renderer: runrate_lab (META = carrying cost, not revenue). PUBLISHED (log state/plab/deploy_buildout2.log); live build rows = 9 (SPCX CRWV NBIS ORCL IREN MSFT GOOGL AMZN META).

- 2026-11-29: Build-out units → $M per MW-yr; gates permanent (state/plab/gates_ledger.json, --due, brief state/briefs/plab-gates-results.md); commit df8c467. Results written by scheduled task plab-gates-results (Tue–Sat 09:30 SGT); stock moves nightly via run_all.sh.
- 2026-11-29: Build-out cases on one horizon: bear/base/bull at end-2027 on all nine pages (CRWV, IREN were end-2028; ORCL May-2028, now with a Dec-27E column; META 2030, now with a 2027E column). Card capex = 2027 spend everywhere (MSFT, AMZN were 2026–27). build_plab_build.py refuses another date, a missing 2027 column, or run-rate ≠ GW × price; chart markers sit on the 2027 column.
