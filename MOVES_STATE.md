# MOVES_STATE — Competitor Analysis ▸ Moves ("why did it move?") (started 2026-11-19)

Owner ask (2026-11-19, gist): today X gives him the news, sentiment and quick read on why a stock moved (1D–1M, 3M):
why it dropped/rose, the investor concerns and key risks, whether it was macro, the whole sector, the sub-sector or the
company, whether the concerns are valid or the market over-reacted. Build a new Competitor Analysis tab that does this
deeper than X, from official and top-rated sources: pros/cons, over-reaction vs accurate, a final invest-or-not
verdict, and valuation now vs 1M ago (P/E and other useful metrics). Ask what a top hedge-fund PM would ask and build it.
Easy to read, cards and charts. Token-efficient, fast, built in phases across 5-hour windows.

## What a top PM asks of a big move (the refined prompt — every page answers part of it)
1. SIZE — how big is it for THIS stock (σ, percentile of its own history), vs market, sector, sub-industry, peers?
2. ATTRIBUTION — market beta vs sector vs sub-industry vs stock-specific (quant, every company, every window).
3. CATALYST — the dated events, day by day; was it genuinely new information or narrative/rotation?
4. FUNDAMENTALS vs PRICE — how much did estimates/guidance change vs the price? (multiple compression = sentiment)
5. THESIS — does it break the long-term story (demand, moat, unit economics, balance sheet) or only the timing?
6. FLOWS & POSITIONING — crowding, de-grossing, momentum unwind, tax-loss season, ETF/index flows, lock-ups, short
   reports, short interest, options skew/IV, insider buys/sells, sell-side actions.
7. VALUATION RESET — P/E, fwd P/E, EV/S, EV/EBITDA, FCF yield, implied growth then vs now; vs own history and peers.
8. ODDS — what happened next after moves like this (base rates from our own price history).
9. READ-ACROSS — who else is hit, who is the cause, cleanest exposure.
10. CATALYSTS AHEAD & KILL CRITERIA — what resolves the debate, when; what would prove the view wrong.
11. VERDICT — over-reaction / fair / under-reaction; thesis intact/dented/broken; stance (attractive · wait for trigger ·
    avoid · ahead of itself) with conviction. A research view, not personal advice; no price targets / fair values.

## Design (decided 2026-11-19)
- Tab `#company=SYM&sec=moves` (label "Moves"), hook-in module like Earnings: web/company_moves.js + .css; hooks in
  web/company.js (CV_SECS 'moves', pane #cv-mv, mvRender/mvRedraw); tags in web/index.html.
- Pages: Summary · What moved it · The story · Valuation · Odds & positioning · Movers (board across companies).
- Quant layer (EVERY company, no LLM): pipeline/build_moves.py → web/data/moves/s/<nn>.json (256 shards, shard_of as
  fetch_financials) + web/data/moves/index.json (movers board, industry group board, research coverage, backdrop).
  Contract: state/briefs/mv-data.md.
- Research layer (big movers): Opus cockpit-researcher lanes write state/mv/out/M<nn>.json (schema
  state/briefs/mv-schema.md) + one market backdrop state/mv/out/backdrop.json (brief state/briefs/mv-backdrop.md);
  build_moves.py merges → web/data/moves/co/<SYM>.json. Grounding numbers for lanes: state/mv/screen.json.
- UI brief: state/briefs/mv-ui.md.

## Phases
- P1 (window 1, 2026-11-19): data builder + UI builder + backdrop research (3 Opus) → then research R01–R03 (12 names)
  as slots free. R01 NVDA SNDK INTC MRVL · R02 IREN NBIS CRWV DELL · R03 LITE CRDO STRL BE.
- P2 (window 2): main-session integration + browser check (1280/375, dark/light) → publish → more lanes (MU STX WDC
  SMCI ALAB CIEN TER SIMO APLD IONQ QBTS RGTI OKLO SMR CCJ UEC …) → `build_moves.py --due` (big own-moves without a fresh
  dossier) + scheduled refresh task with the usage guard (as earnings-dd-refresh).
- P3: insider Form 4 feed (SEC, free), forward-EPS snapshot history matures (true PIT fwd P/E), alert on big own-moves.

## Progress
- [x] 2026-11-19 17:55 SGT refined prompt + design + briefs + screen.json (as_of 2026-11-18; SPY −5.1% 1M, QQQ −8.1%,
      SMH −15.9%; AI-infra names −25…−47%)
- [x] 18:05 SGT launched 3 Opus lanes (5-hour window 14%, weekly 23%, window resets 19:40 SGT): mv-data (builder,
      state/briefs/mv-data.md) · mv-ui (builder, state/briefs/mv-ui.md) · mv-backdrop (researcher). Next: R01–R03 on
      state/briefs/mv-research.md as slots free (prompt: "LANE=M01, companies NVDA SNDK INTC MRVL").
- [x] 18:20 SGT backdrop done (risk_off; 15 dated events; 20 sources, 8 tier2 search-summary only). Main session
      checked its big days against ohlcv/benchmarks: SPY −4.4% 11-05, NVDA −9.3%, SNDK −22.3%, NVDA 11-12 low −14.3%,
      11-16 NVDA −4.1% AMD −5.6% INTC −7.0% — all match. Key facts: Fed held 3.75–4.00% 10-28 (hike bias), Dem midterm
      sweep 11-03 (data-centre pushback), NVDA board ousted Huang 11-12, export curbs 11-16, NVDA Q3 11-17, MRVL buys
      LITE all-stock 11-02, Anthropic IPO 11-18. Launched M01 (NVDA SNDK INTC MRVL).
- [ ] 18:25 SGT 5-hour window at 70% (resets 19:40 SGT) with 3 lanes running → NO new lanes until the reset. After
      19:40: finish any cut-off lane with a fresh agent, then M02 (IREN NBIS CRWV DELL) + M03 (LITE CRDO STRL BE).
- [x] ~19:00 SGT limit hit: mv-ui + M01 cut off AFTER finishing their files (UI 6 pages, 11 tests incl. node render
      suite, browser-checked; M01 4 dossiers valid). mv-data done (state/LANE_mv-data.md): 16,750 recs, 80 s, 4.2 GB peak,
      moves/ = 114 MB raw / ~26 MB gzip (target 60 MB missed — chart dates per record are half; P3: one calendar per
      market in index.json saves ~27 MB, needs a UI change). Fwd-P/E snapshots start 2026-11-19 (true PIT from ~12-18).
- [x] window 2: launched M02 (IREN NBIS CRWV DELL), M03 (LITE CRDO STRL BE), M04 (MU STX SMCI ALAB). Main session:
      index.json gains `due` (queued names), auto line uses "−", Movers board defaults to US (company_moves.js ?v=2),
      rebuilt (4 dossiers), browser-checked MRVL Summary + Movers, deploy_public.sh --strict started (log
      state/mv/deploy_p1.log). Next: when M02–M04 land → --check → build → deploy → verify → commit by path + push.
- [x] P1 deploy 182e3321 (4 dossiers) — `bin/cockpit deploy verify` OK; public build has no book/holdings files.
- [x] M02 M03 M04 landed → 16 dossiers, --check 0 errors (5 warnings: PM answers from our quant data, no web source).
      Verdicts: MU attractive (overreaction, intact); wait: NVDA SNDK INTC MRVL IREN NBIS CRWV DELL LITE CRDO STRL BE STX
      SMCI ALAB. Built (researched=16) → deploy state/mv/deploy_p1b.log. --due queue now 11: 300502.SZ 300308.SZ 0522.HK
      WOLF ANET ENTG AMD AVGO MPWR CORZ COHR.
- [x] 2026-11-19 22:30 SGT owner: "Yes, set it up" → scheduled task `moves-research-refresh` (Mon + Thu 15:30 SGT,
      Auto mode): usage guard → `build_moves.py --due --max-lanes L` (lanes of ≤ 4 with prompts + grounding files
      state/mv/due/<id>.in.json = our quant rec + the previous dossier; a backdrop lane B<date> when backdrop.json is
      ≥ 10 days old and L ≥ 2, written to backdrop.new.json then promoted) → ≤ 3 Opus cockpit-researcher lanes → --check
      → serial_job full build → deploy --strict → verify → log below → commit by path + push → one ntfy alert.
      Lanes take US names first (FIRST_MKT). Owner asked to run now → window at 92%, so one-off task
      `moves-research-catchup-1` fires 2026-11-20 00:50 SGT (after the 00:40 reset) for the 11 queued names. 22 tests.
      23:51 SGT owner: "start the run now, then continue after limit reset" (5-hour at 94%) → main session started US
      lanes M20261119-1 (WOLF ANET ENTG AMD) + -2 (AVGO MPWR CORZ COHR); the 00:50 one-off waits for them, researches
      what is still due (incl. 300502.SZ 300308.SZ 0522.HK), then builds/publishes/commits the M20261119 + M20261120 files.
- [x] 2026-11-20 owner: "research more companies, not just the queued ones" → research universe widened in
      build_moves.py --due: the owner's AI names (Earnings universe + his TradingView watchlist exports, matched via
      tv_ticker; used only to pick/order, never written to web output) + researched names, then US caps ≥ $10B and
      others ≥ $25B (WIDE_MCAP_US / WIDE_MCAP_INTL); order = focus names first, US first within. Queue: 176 due
      (46 focus, 130 big caps). Refresh task now runs up to BATCHES=2 (2nd batch only when 5-hour < 50% and weekly
      < 70%). Ran it at 09:30 SGT. One-off pushes for the spare weekly allowance were blocked by Auto mode.
- [ ] P3: slimming (one calendar per market in index.json, ~27 MB), Form 4 insider feed, alert on big own-moves.

## Resume recipe (fresh session)
1. Read this file. `ls state/mv/out/` + lane reports `state/LANE_mv-*.md`.
2. Missing lanes: spawn a fresh agent on the matching brief (never a transcript resume); research lanes keep the
   companies already written — a small fresh agent finishes the rest.
3. `python3 pipeline/build_moves.py --check` then build → browser check → deploy_public.sh --strict → deploy verify →
   commit by path + push.

- [x] 2026-11-28 owner: "too text heavy — add cards, UI enhancements without losing context" → company page cards
      (company_moves.js ?v=10, .css ?v=6): Text ▸ Brief · Full switch on researched names (mv.txt.v1; Brief clamps / folds,
      "more" opens a card in place and names what it hides, e.g. "show 2 more lines"; Full shows every word); Summary verdict = 4 tiles (conviction dots) + numbered reason
      cards (bold lead from mvGist) + reaction / trigger / kill cards; driver cards with a share ring; concern cards
      (severity stripe, validity + severity chips, priced-in meter); catalysts as date cards with a countdown. Story: one
      share-of-move strip numbered like the list, validity bar + concern cards, bull/bear point cards, flows as lines +
      analyst tally (rows > 5 fold). Odds: base rate as tiles, PM Q&A cards with the short answer first. Numbers in
      research text in bold (mvRich). Render suite now checks every research text of every dossier is still on its pages
      (91 dossiers, 8,292 texts). What moved it / Valuation unchanged.
- [x] 2026-11-28 (2) owner on the card pass: "it looks like nothing changed. It just filled with text. Use Infographics,
      Cards" → v2 VISUAL FIRST, WORDS ON TAP (company_moves.js ?v=12, .css ?v=8): Summary = a dashboard — The call (reaction /
      thesis / stance as lit scales, conviction dots, why + trigger + kill as tap rows) · The move (big %, sparkline, size and
      rank strips) · What moved it (lead % + split bar) · Why it moved (ranked share bars by level) · Worries map (validity ×
      severity grid, numbered bubbles filled by priced-in) · Bull vs bear (balance bar + points) · Price vs the numbers · Valuation
      reset (a month ago → now on the 3-year range) · What's next (date rail with countdowns). The story = day by day: chart with
      ◆ events (tap an event row → its marker lights), event rows with the day's move bar, The Street balance bar, flows one
      line each. Odds: gauges on positioning tiles, PM answers short-first. Every research sentence sits in a .mv-x under its
      item (Text ▸ On opens all, mv.txt.v2); render suite still checks all 91 dossiers keep every text. Fixed: v1's .mv-vt
      verdict-tile rules had restyled the Valuation "Then vs now" card (class collision).
- [x] 2026-11-28 (3) owner: "Summary looks good. Do the same for the other tabs: a better way to represent the valuation table;
      the story chart is hard to read and the text below it too heavy" → v3 (company_moves.js ?v=14, .css ?v=10): Valuation =
      4 verdict tiles (multiples over the month, vs peers, vs own 3 years, implied growth) + one card per measure (now big,
      3M → 1M → now on a track with the peer median and the 3-year band; the table and range card are gone). Chart (What moved
      it + The story) = % from the first day, the stock's area, each line named at its end, a lane of every day's move
      (research days in their kind's colour, big days red/green, scale = typical days, outliers clipped) and numbered research
      pins. The story = numbered event cards with a short label (clause before : ; —), full text on tap. Big-move days = bar
      rows with the numbered event label, tap for the text.
- [x] 2026-11-21 Valuation ▸ Then vs now gains a Market cap row (3M / 1M / now in USD, % + $ change): val.{now,m1,m3}.mc = TV cap at fund_d × px_D/px_f (today's share count, today's FX); test_market_cap_moves_with_price.

## Refresh log
- 2026-11-20 (catch-up) · added: AVGO (M20261119-2) WOLF ANET ENTG AMD MPWR CORZ COHR 300502.SZ 300308.SZ 0522.HK · backdrop: fresh · skipped: none (schema slips fixed: CORZ/COHR dates, ENTG/AMD own-data citations, AMD StockTwits source + 4 analyst actions/1 timeline row/1 bear point resting on it dropped) · attractive: COHR 0522.HK · avoid: none · waiting: 0 · publish: ok · lanes: 3 (M20261119-1 never wrote a file)
- 2026-11-20 (run 2, 10:00 SGT, extended to rolling lanes on a peer session's relay of an owner request) · added/updated: 24 (BTDR RIOT INOD NOW ASST FCEL RDDT TEAM DDOG ASTS FPS UUUU FCX OUST CAT AEHR CRM NVTS WDC INFQ VST WULF RKLB LEU) · backdrop: fresh · skipped: none (schema fixes: source ids renumbered to s<n> in ASTS/FPS/UUUU, 7 unsourced bull/bear points and 7 unsourced timeline rows dropped, UUUU driver date fixed, LEU 'short squeeze' wording neutralised) · attractive: TEAM · avoid: ASST BTDR · waiting: 152 · publish: ok · batches: 6 lanes · lanes: 3 rolling
- 2026-11-20 (run 2b, 12:11 SGT after the 5-hour reset) · added/updated: 8 (MKSI CRWD LUNR STM NXT.AX 6274.TWO 8358.TWO 4062.T) · backdrop: fresh · skipped: AMD RMBS ACMR FN (permission check blocked the lane; no further lanes started) · attractive: MKSI · avoid: none (CRWD stretched) · waiting: ~140 · publish: ok · batches: 2 lanes · lanes: 3
- 2026-11-23 · added/updated: 24 (IREN NVDA WOLF HUT AMKR NVMI ONTO MOD CORZ 2308.TW 009150.KS LYC.AX APP INSM MSTR BBD GKOS RKT COIN PBR-A PBR ALNY ACM FIS) · backdrop: fresh · skipped: none (fixed 5 month-only dates, 21 own-data citations in M20261123-6, dropped 1 undated SEMCO analyst action) · attractive: NVMI ONTO · avoid: none · waiting: 127 · publish: ok · batches: 2 · lanes: 3
