# EARNINGS_DD_STATE — Competitor Analysis ▸ Earnings (started 2026-11-11)

Owner ask (2026-11-11, verbatim gist): a quarterly earnings-report deep dive to understand management commentary, key
targets and future contracts, segmented into key risks, best vs worst case, who said what and key milestones — e.g.
IREN, AMD, SNDK and other IT/AI names that just reported. A new page in Competitor Analysis. Study how leading
platforms and experts dissect a report and build all of it; detailed and deeper; easy to read with good UI, cards and
charts. Goal: understand what management is hiding, highlighting, the key risks and other data points. Refine the
prompt first, then publish on markets.digantdc.com.

## Refined prompt (what a top buy-side analyst would ask of every report)
For every AI/tech company that has just reported, a forensic, source-backed read of the latest quarter that answers:
1. VERDICT — was it a good quarter, and did it strengthen or weaken the thesis? Grade, tone vs the last call, the
   3–5 takeaways, what to watch next (dated).
2. NUMBERS — reported vs the company's OWN guidance (first) and vs the Street (second, from TradingView); YoY/QoQ;
   segments; the company's own KPIs over time; the quality of the beat (organic vs one-off, price vs volume, cash vs
   accruals).
3. GUIDANCE — new vs prior guide (raised / held / cut / new / withdrawn) and any change in HOW they guide.
4. TARGETS & MILESTONES — a promises ledger: each stated target (set when, due when, status hit / on track / at risk /
   slipped / dropped) and a dated timeline of milestones done and next.
5. CONTRACTS & BACKLOG — new and amended contracts (counterparty, value, term, start, prepayment), RPO/backlog,
   customer concentration.
6. WHO SAID WHAT — verbatim quotes by speaker (CEO, CFO, others) tagged by topic and signal; the analyst Q&A: who
   asked what, and how well it was answered (direct / partial / deflected / refused).
7. HIGHLIGHTED vs PLAYED DOWN — what management put front and centre vs what was buried, dropped, redefined or
   dodged, with the evidence (10-Q notes, non-GAAP reconciliation, working capital, financing, dilution, changed KPI
   definitions, guidance-style changes).
8. QUALITY OF EARNINGS — cash conversion, accruals, DSO/inventory, capex funding, SBC and dilution, one-offs, the
   GAAP vs non-GAAP gap (TradingView-computed checks beside the researched ones).
9. RISKS — ranked by severity × probability, with trend, evidence and mitigant.
10. SCENARIOS — best / base / worst case over the next 4–6 quarters in OPERATING terms (revenue, margin, a KPI; never
    price targets): story, drivers, the number each implies, probability, and the triggers that tell you which one is
    unfolding.
11. MARKET REACTION — the reaction-day move vs the stock's normal earnings move, drift since.
12. READ-ACROSS — what the report says about peers and the AI chain; a Season board comparing every covered company.
Rules: every claim sourced to filings / releases / decks / call transcripts; numbers TradingView shows live are not
restated from text; no price targets, fair values or buy/sell language.

## Design (decided 2026-11-11)
- Tab: `#company=SYM&sec=earnings` on every company page — hook-in module, the Product Lab pattern.
- Files: web/company_earnings.js + web/company_earnings.css (new); hooks in web/company.js (CV_SECS 'earnings', pane
  #cv-edd, eddRender/eddRedraw beside plabRender/plabRedraw); tags in web/index.html.
- Data: research lanes write state/edd/out/E<nn>.json (schema state/briefs/edd-schema.md) →
  `python3 pipeline/build_earnings_dd.py` validates + merges + adds TradingView numbers → web/data/edd/co/<SYM>.json
  (quarters newest first) + web/data/edd/index.json (Season rows, coverage, as_of).
- Platform study: state/edd/PLATFORM_DISSECTION.md (lane edd-platforms).

## Wave 1 (24 companies, 6 lanes, Opus cockpit-researcher; briefs state/briefs/edd-E01..E06.md)
E01 AI compute & CPUs (AMD ARM QCOM INTC) · E02 memory, storage & foundry (SNDK WDC STX TSM) · E03 AI data-centre hosts
& servers (IREN CORZ SMCI VRT) · E04 hyperscalers (MSFT GOOGL META AMZN) · E05 networking & optics (ANET ALAB LITE COHR)
· E06 software, devices & semicap (PLTR AAPL LRCX KLAC). Pacing: ≤ 6 agents at once incl. builder.
Wave 2 candidates: GEV ETN BE VST CEG OKLO IONQ CDNS TER FN GLW ASML + new reporters NVDA (11-17) CRWV (11-10)
NBIS (11-12) AMAT (11-12) CSCO (11-12).

## Progress
- [x] 2026-11-11 00:20 SGT refined prompt + design + this file; platform study lane launched
- [x] 00:35 SGT platform study done (state/edd/PLATFORM_DISSECTION.md, Sonnet, ~50k tokens, 2 min) → schema
      state/briefs/edd-schema.md (adds KPI change badges, guidance record, GAAP→non-GAAP bridge, prep-vs-Q&A topics,
      12-test red-flag scorecard, filing changes) + lane briefs edd-E01..E06.md + build brief edd-build.md
- [x] 00:45 SGT launched lanes E01 E02 E03 E04 E05 (Opus cockpit-researcher) + build lane (Opus cockpit-builder)
- [x] ~00:33 SGT ALL SIX AGENTS CUT OFF by the 5-hour limit (429, reset 05:00) ~30 min after launch: each research lane
      had written 3 of 4 companies (15 objects, --check 0 errors); the builder had written build_earnings_dd.py + 20 tests +
      web/company_earnings.js (1,028 lines, syntax OK) but no CSS / hooks. LESSON: 6 concurrent Opus agents empty the
      5-hour window in ~30 min — run ≤ 3 at once; weekly went 31% → 45%.
- [x] 05:05 SGT fresh agents (no transcript resumes): build-2 (CSS + hooks + build + browser check, brief
      state/briefs/edd-build-2.md) · gap fill INTC→E01, TSM→E02, VRT→E03 · gap fill AMZN→E04, COHR→E05
- [x] 05:25 SGT build-2 done (state/LANE_edd-build.md): web/company_earnings.css, hooks in company.js (?v=48) +
      index.html, tests/test_company_earnings_web.py (26 tests pass), browser-checked 1280 + 375 px, dark + light.
      INTC + AMZN landed (17 objects). Main session fix: Street surprise only on the TOTAL revenue tile (was on every
      "… revenue" segment tile) → company_earnings.js ?v=2. Main session browser pass: all 6 IREN pages + Season OK.
- [ ] E06 (PLTR AAPL LRCX KLAC) — HELD until the 5-hour window resets (10:00 SGT): the window was at 57% with 2 gap
      fills still running. Resume: one fresh cockpit-researcher (opus) on state/briefs/edd-E06.md.
- [x] 10:05 SGT VRT landed (gap-fill agent cut off by the limit right after writing it) → 20 objects, --check 0 errors
- [x] 10:15 SGT WAVE 1 PUBLISHED (20 companies): deploy_public.sh --strict rc=0 (deploy 59c6b05b, log
      state/edd/deploy_w1.log), `bin/cockpit deploy verify` OK; live check #company=AMD&sec=earnings OK, all edd JSON 200;
      public build grepped for holdings words — only company wording ("positions TPUs as…")
- [x] 10:35 SGT E06 landed (PLTR h, AAPL h, LRCX m — no transcript, qa empty, KLAC m) → 24 objects, --check 0 errors →
      build → deploy_public.sh --strict (log state/edd/deploy_w1b.log). Lane corrections to our notes: Apple CEO is John
      Ternus since 2026-09-01 (call transcript + SEC release); Apple dropped "net cash neutral"; KLA split 10-for-1 Jun-26.

- [x] 2026-11-28 23:30 SGT VISUAL FIRST (owner on the Moves cards: "nothing changed — it just filled with text. Use Infographics,
      Cards"; a text-card pass went live 22:4x and was replaced the same night): Financials ▸ Quarter read has Text ▸ Off · On
      (edd.txt.v2); every section leads with a picture from structured fields — quarter / thesis / tone lit on scales + guide dots,
      shown-vs-played-down and severity count bars, risk grid (bubbles open rows), reaction strip (usual move shaded), Watch-next date
      rail with countdowns, status bar for the promises ledger, ranked contract value bars, Q&A rows striped by answer quality — with
      short labels and every research sentence on tap (.edd-x). tests/company_earnings_render.test.js: 66 deep dives, 14,831 texts
      still on their pages, ≥30% of words behind taps (34% median). ig_company.js reads the call rows. Season untouched.

## Refresh (set 2026-11-11, owner: "Yes, set it up") — deep dives follow the reports
- Trigger: `python3 pipeline/build_earnings_dd.py --due` (no LLM, ~1 s) lists every company in the universe that reported
  a quarter in the last 35 days (earnings ledger, primary row; the ledger rebuilds in the 06:15/08:15 close runs) with no
  deep dive for that period end. Universe = state/edd/universe.json: Product Lab lanes minus the healthcare and eVTOL lanes
  (L10 L11 L23 L24 L25 L26), plus ORCL, minus RKLB ASTS; covered companies always stay in. Order: forced → already covered →
  reported in the last 14 days → older, largest market cap first inside each step. ≤ 3 lanes × 4 companies per run, the
  rest wait (names older than 35 days drop off). Writes state/edd/due.json + state/edd/due/<lane>.in.json (the previous
  deep dive of covered companies, cut to the keys a refresh grades: targets, guidance, KPIs, milestones…; both git-ignored).
- Research: one cockpit-researcher (Opus) per lane, prompt from due.json: schema state/briefs/edd-schema.md + refresh rules
  state/briefs/edd-refresh.md (confirm the report is out or skip; covered names carry every open target forward and grade
  it, add the guide-vs-actual record, KPI change badges, tone shift, milestone done/slipped). Output state/edd/out/R<date>-<n>.json;
  the builder merges by quarter end (newest as_of wins).
- `--summary <files>` prints one line per deep dive (grade, thesis, red flags, slipped targets, guide cuts, dropped KPIs) and
  a MATERIAL line, most reasons first — the run's alert text.
- Schedule: Claude scheduled task `earnings-dd-refresh` — Wed + Sat 13:30 SGT, year-round (cron `30 13 * * 3,6`), Auto mode.
  Wed/Sat keep it off the Tue/Fri backlog (11:30) and Product Lab (13:30) agent runs. Usage guard first: weekly ≥ 85% or
  5-hour ≥ 60% → skip; weekly ≥ 70% or 5-hour ≥ 30% → 1 lane; else 3. Steps: --due → lanes → --check → --summary → build →
  deploy_public.sh --strict → deploy verify → log line below → commit by path (R files + this file) + push → one ntfy alert
  when something published.
- Cost estimate (from wave 1): one lane of 4 ≈ 3% of the weekly limit and ≈ 20% of a 5-hour window; a full 3-lane run
  ≈ 9% weekly. Peak season (two full runs a week) ≈ 18% of the weekly limit; off-season runs cost almost nothing.
- By hand: `--due` (add `--force SYM,SYM` to redo a company, `--max-lanes N`) → spawn the lanes in due.json → the same steps.
- Backlog at set-up (2026-11-11): 40 due — first run takes CRWV ETN FLEX GEV · PWR TER CCJ CEG · VST MPWR ON STM; waiting
  ENTG NVT IONQ FN BWXT ONTO STRL FORM SIMO MOD OKLO … (then NVDA 11-18 reports, AMAT/CSCO/NBIS 11-12 …).

## Refresh log
- 2026-11-11 · scheduled task earnings-dd-refresh CREATED (Auto mode; first run Sat 2026-11-14 13:30 SGT, after the
  weekly limit resets Fri 17:00 SGT — it was at 63% at set-up)
- 2026-11-12 · catch-up 1 (by hand, owner ask) · added: CRWV ETN NVT PWR ENTG CCJ CEG VST MPWR ON STM IONQ · skipped: none · material: CCJ weak + guide cut; IONQ 1 KPI dropped, 3 red flags; VST 1 target slipped · waiting: 27 · publish: ok (deploy 1a918481, verify OK) · lanes: 3 · CRWV transcript paywalled → its Q&A empty (quotes from the release)
- 2026-11-13 · catch-up 2 (by hand) · added: MOD CAMT ONTO BWXT OKLO + redo META LRCX (Q&A now 8 each) · lanes cut off 00:59 by the 5-hour limit (window shared with other sessions) → FN ACMR IPGP QBTS RGTI re-run 09:00 as R20261113-4/-5 · material: OKLO thesis weakened; MOD target missed; META 3 red flags · publish: ok (deploy 1027552f, verify OK) · covered 41
- 2026-11-13 · catch-up 2b · added: FN ACMR IPGP QBTS RGTI (R20261113-4/-5) · material: RGTI weak, thesis weakened, 2 roadmap targets slipped; ACMR cash_vs_profit + dilution; FN add-backs jump (Pillar Two) · publish: ok (deploy 6b7bb787, verify OK) · covered 46 · due 20 (Sat 11-14 run)
- 2026-11-13 · catch-up 3 (by hand, 1 lane — 5-hour window at 52%) · added: NBIS CSCO AMAT NVTS · material: NBIS ARR target slipped + guide to low end, 5 red flags; CSCO stopped reporting hyperscaler AI orders; NVTS 6 red flags (new lawsuits, 55% one distributor) · publish: ok (deploy fef9916e, verify OK) · covered 50 · due 16
- 2026-11-13 · catch-up 4 (by hand, 3 lanes from 13:59; lane 3 hit the 5-hour cap after writing all 4) · added: BE FLEX GEV GLW ASML CDNS TER LEU SMR TXN WOLF TSLA · material: SMR thesis weakened, 2 targets slipped; GEV target slipped + guide cut (Wind); WOLF guide cut; LEU 3 red flags; ASML bookings dropped; TSLA guide cut · notes: ASML year-ago % from recalled Q3-25 figures; BE warrant 'fair value' reworded · publish: ok (deploy b5066c25, verify OK) · covered 62 · due 4 (FORM SIMO STRL AMKR running)
- 2026-11-13 · catch-up 5 (by hand, 1 lane) · added: FORM SIMO STRL AMKR · material: FORM capex guide cut + one-offs in GM; SIMO 2 red flags (−$256M OCF, inventory build); AMKR missed own GM guide · notes: all 10-Q fetches truncated (FORM STRL AMKR concentration/Part II missing) · publish: ok (verify OK) · covered 66 · BACKLOG CLEAR (0 due)

## Resume recipe (fresh session)
1. `ls state/edd/out/` — lanes with output; `python3 pipeline/build_earnings_dd.py --check` validates them.
2. Missing lanes: spawn cockpit-researcher (model opus) with "Working directory: …/sp500-dashboard. Read
   state/briefs/edd-schema.md fully, then state/briefs/edd-E<nn>.md, and do what it says". A cut-off lane keeps its
   written companies; a fresh small agent finishes the missing symbols (never a transcript resume).
3. Build lane report: state/LANE_edd-build.md. Then build → verify → deploy → commit by path.

## 2026-11-12 owner ask: "why are Numbers/Management/… missing for CRWV; fix for all"
- Diagnosis: CRWV (and every name but the 24 covered) has no researched deep dive, so company_earnings.js eddPagesNav
  disables num/mgmt/tgt/risk (`off = !has && id !== 'season' && id !== 'sum'`). Universe = 88 names; 39 due on 11-12
  (`--due --max-lanes 99`; CRWV in lane 1). Covered gaps: META qa=0, LRCX no transcript (qa 0, said 5), PLTR qa 3.
- Plan A (UI, main session): Numbers live for EVERY company from the fin shard — port fin_block to JS (pseudo-Q
  {tv:{fin,q}}), latest-quarter TV tiles (rev/EPS + Street rev_surp/eps_surp, y/y, q/q, margins), reuse eddDrawRev +
  eddQualityHtml. Builder build(): add `q` (valuation ranks) to rxl rows, `uni` (88 syms) and `due` {sym: report_date}
  to index.json so the light card + disabled-tab tips say "queued — reported Q3 on …" or "outside the AI/tech universe".
- Plan B (research): 3 Opus lanes per fresh 5-hour window (`--due --max-lanes 3 --force CRWV` first). Scheduled one-off
  `earnings-dd-catchup-3` (2026-11-13 03:30 SGT, --force META,LRCX) exists but was saved WITHOUT Auto mode (may pause);
  catch-up 1/2 creation was blocked by the permission classifier. Regular run Sat 11-14 13:30 takes the next 12.
- [x] 17:00 SGT resumed (5-hour 0%, weekly 16%): lanes R20261112-1 (CRWV ETN NVT PWR), -2 (ENTG CCJ CEG VST),
      -3 (MPWR ON STM IONQ) launched — Opus cockpit-researcher, `--due --max-lanes 3 --force CRWV`.
- [x] UI shipped locally (company_earnings.js ?v=3, .css ?v=2): Numbers is live for EVERY company with a fin shard
      (eddFinBlock = JS port of fin_block; eddNumLiteHtml: latest-quarter tiles + Street surprise, 12q chart,
      eddQualityHtml with rxl[s].q ranks); eddStatus → queued / after next report / not on the research list, shown as
      the light card's chip + line and the disabled tabs' tooltip. Builder: index.json gains uni (88) + due {sym:
      {report, fp}}; rxl rows carry q (LITE_Q_KEYS). Browser-checked CRWV (queued), JPM (not on list), AMD (covered).
- [x] 18:15 SGT built (36 covered) + published + verified. 2026-11-13 22:55 SGT backlog cleared by hand: 66 covered, 0 due — next batch needs a fresh 5-hour window (catch-up-3 task 11-13 03:30 SGT,
      saved WITHOUT Auto mode; else the Sat 11-14 13:30 run). META/LRCX Q&A redo rides catch-up-3 (--force META,LRCX).
