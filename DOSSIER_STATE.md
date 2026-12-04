# 360° company dossier — checkpoint (resume here; spec = DOSSIER_SPEC.md)

Owner ask 2026-11-29 (session "Anthropic finances and unit economics analysis"): make every company page a one-stop
holistic view — unit economics, bear→bull, commitments + how achieved/lost, what the price assumes, balance-sheet gaps —
for ALL companies, treating his list as a starting point. Memory: company-dossier-standard.md.
Anthropic (ANT) + OpenAI economics are built by a separate session ("Anthropic token pricing and competitor analysis");
ANT's 360° links to / merges that work rather than redoing it.

## Decisions
- 14 lenses in 5 groups (spec §1); his six = L02 L04 L07 L08 L09 L10; eight added.
- Auto layer for every company from data already on the platform; researched layer from 360° lanes + existing modules
  (EDD, Product Lab, Build-out, compute ledger, backlog ledger, debt ledger, guidance) merged per lens.
- Sub-tab `dossier`, label "360°", 2nd after Overview; All companies board "360° coverage".
- Cases at end-2027; reference paths (flat / trend / Street) when not researched, labelled "not forecasts".

## Lanes
| lane | agent | scope | status |
|---|---|---|---|
| dossier-pipeline | cockpit-builder (Opus) | pipeline/build_dossier.py, web/data/dossier/, CLI, tests, nightly hook | M1 DONE ~00:26 (16,861 cos, 256 buckets, ~16 s); 429 cut-off mid-M2; resumed 01:05 SGT |
| dossier-ui | cockpit-builder (Opus) | web/company_dossier.js/.css, company.js hooks, coverage board | started 01:04 SGT 11-30 |
| D01 research | cockpit-researcher (Opus) | DELL ORCL CRWV | DONE 11-30 ~01:45 SGT; --check fixed (E-estimate provenance, 4 notes), merged: all three RRRRRRRRRRRRRR |
| D02 research | cockpit-researcher (Opus) | NVDA MU SPCX | DONE 11-30 ~02:45 SGT; --check OK; all three RRRRRRRRRRRRRR. NVDA CEO resigned 11-12, REINSTATED 11-23 (8-K) |
| D03 research | cockpit-researcher (Opus) | MSFT GOOGL AMZN | DONE 11-30 ~11:30 SGT: --check OK, every lane row is on its page, RRRRRRRRRRRRRR (twin lines too) |
| D04 research | cockpit-researcher (Opus) | META AVGO AMD | DONE 11-30 ~11:30 SGT: --check OK, every lane row is on its page, RRRRRRRRRRRRRR (twin lines too) |
| D05 research | cockpit-researcher (Opus) | TSM 000660.KS ASML | DONE 11-30 ~11:30 SGT: --check OK, every lane row is on its page, RRRRRRRRRRRRRR (twin lines too) |
| D06–D08 research | cockpit-researcher (Opus) | AMAT LRCX KLAC · ANET LITE COHR · GEV VRT CEG | packs ready; start after the 14:00 SGT usage reset |
| D09 research | cockpit-researcher (Opus) | NBIS IREN (MRVL pack exists, but MRVL reports in early Dec) | packs ready; queued after D06–D08 |
| dossier-ui | (see above) | 360° tab + board | DONE ecfe078; main-session fixes: Perp g label, object-safe text items (MU), ?v=3 |

Checks 11-30: render suite 6,000 pages PASS; moves/earnings/compute suites PASS; 55 pytest PASS; readability sweep (9 views
× 19 looks × L/D) 0 hard <3:1, 0 below-AA in skins; browser DELL/CRWV (375 px)/board, no console errors.
Verdict line now names both horizons: Capital's read is long-run (implied perpetual g vs the terminal bar), the hurdle is
the 7-year path (NVDA: "Demanding long-run … · accepts a slowdown over 7 years …").
Broker scrub: state/plab/build/GOOGL.json credited a TPU-per-GW estimate to a named broker (3 places) → "an analyst".
Open for other owners: NVDA Product Lab profile + backlog ledger (Jul-26) stale; SPCX compute tab says Anthropic/Google
rent on a 90-day exit, press says Anthropic runs to May-2029; Cursor cost $60B on file vs $42.5B GAAP in the Q3 release.

Main-session builder fixes (6c7e94a): E + note counts as provenance; `<k>_src`/`<k>_note` per field; near-duplicate
merge of researched lists (lane wording wins, items carry `_m` = module); L10 placement only on a metric the cases rise
on. Researchers have no shell: the main session runs `--check` + build after each lane.
run_close_refresh.sh (with the 360° line, after build_case/build_labs) committed by the Anthropic session in ba14036;
Case + AI models tabs LIVE ~02:10 SGT (company.js v61). Our UI lane's company.js/index.html lines (CV_SECS 'dossier',
pane, dosRender hooks, company_dossier tags, v62) are uncommitted until the 360° tab ships — commit them with it.
Open: ORCL Build-out models ~1.9 GW live vs Oracle's slides ~3 GW at FY26 / ~10 GW by FY28 (Product Lab owns it).

## Wave 2 — resume here (a fresh session is cheapest: everything it needs is in this section)
**Done 11-30 11:25 SGT:** D03–D05 (nine companies, plus twin lines 2330.TW ASML.AS GOOG SKHY) are live and checked on the
site: 14 × R, every lane row on its page. Commit 548be8c, deploy verify OK.
**To do: D06 AMAT LRCX KLAC · D07 ANET LITE COHR · D08 GEV VRT CEG · D09 NBIS IREN.** Lane inputs and packs are on disk. Before
starting, rebuild them (two commands per lane, about a minute in all): the debt and commitment data changed on 11-30.
**When:** check usage first. Start no new lane at ≥ 85% of the week (81% at 11:27 SGT; it resets 4 Dec 17:00 SGT), and run ≤ 3
lanes at once. Wave 1: three lanes used 0.55–0.81M tokens each, and the 5-hour window went from 6% to 58%, other sessions
included. AVGO reports on 9 Dec 2026: refresh its lane after that.

Steps, from sp500-dashboard/:
1. `python3 pipeline/build_dossier.py plan --syms AMAT,LRCX,KLAC --lane D06`, then `python3 pipeline/dossier_pack.py D06`
   (the pack holds the on-file layer, exact SEC XBRL facts and filing links; state/dossier/pack/ is git-ignored).
2. One Opus cockpit-researcher per lane. The prompts are in state/briefs/dossier-wave2-prompts.md (COMMON + the lane's block).
   Each lane writes one staged file per company: state/dossier/stage/<LANE>_<SYM>.json (git-ignored).
3. For each lane: `build_dossier.py --check` on each staged file, then `python3 pipeline/dossier_lane.py audit <files>`. Fix
   what they flag, then check the biggest claims against the filing text or the SEC facts in the pack. Agents' reports are
   claims, not facts.
4. `python3 pipeline/dossier_lane.py sizes <file>` → `dossier_lane.py join D06 AMAT,LRCX,KLAC` → `python3 pipeline/build_dossier.py`
   → `dossier_lane.py complete <file>`. It must report 0 lane items missing. Explain every list that got shorter.
5. `python3 -m pytest -q tests/test_build_dossier.py` · `node tests/company_dossier_render.test.js` ·
   `node tests/company_debt_render.test.js` · check each company's six 360° pages in a browser at 1280 and 375 px. Find the
   panel by its own page buttons and confirm the text changes on each page: .dos-top alone is only the header.
6. Commit by path (out/, in/, LANE report, this table), push, then deploy under the usual rules. Check the live site itself.
**Ownership:** the session "Anthropic finances and unit economics analysis" owns build_dossier.py, company_dossier.js,
DOSSIER_SPEC.md and run_close_refresh.sh. Send it the exact case instead of editing them, and ask it before each merge and deploy.

Notes from the main session, kept as written (the D03–D05 merge they ask for is done, see above):
- **UNBLOCKED 2026-11-30 (main session):** both builder rules below are in and live. Merge D03–D05, build, run the render
  test, commit, push, deploy; then confirm AVGO reads $179B and META's "owed to it" about $30B.
- **Look-alike rows no longer dropped (11:30 SGT, found by wave 2):** one near-duplicate rule had hidden 864 real items at
  232 companies since launch: 417 product lines, 199 guidance lines, 69 dates, 62 loans (CoreWeave 12 → 22,
  Cleveland-Cliffs 7 → 14), 53 customers, 29 commitments and others. Product lines were compared by their "growing" or
  "core" label, not their name. Rules: spec §4 "Repeats"; tests: class Repeats. A real repeat inside a module still goes
  (172 checked by rule, 14 read).

## Coordination (2026-11-30 ~01:10 SGT, with the Anthropic session)
- company.js v61 has CV_SECS `case` (Case, ANT only) after Overview and `ai` (AI models, 11 labs) after AI compute; 360°
  goes between `overview` and `case`.
- ANT research is NOT redone here: build_dossier.py merges web/data/case/<SYM>.json (case-v1, from the 424B4) as module
  `case` (priority lanes > case > modules > auto) and state/labs/labs.json as `labs` (ai_lab L02 KPIs). Their Case tab
  is the deep dive for ANT's L02/L04/L07/L08/L10/L12. ANT L10: price needs > bull at end-2027 (2030 = horizon note).

## Commitments + debt fixes (main session, 2026-11-30 morning)
- **Live errors fixed (3abc2ea, deployed ~10:05 SGT):** near-term debt understated by ~$695B at 352 US companies (dropped
  part-year row, no commercial paper, December tables read as today's, bonds as all debt); 2,334 companies shown as
  covered now read "must refinance" or "short" (126 US). Wrong-company pairs (KEY.TO←EQX, 2258.TW←IMOS, CNQ~CM.TO) and
  ~30 SEO 301s; one reviewed list now (`pipeline/adr_home.json`, 268 pairs). L08 filled 12.8% → 74.9% (US 43% → 72.5%).
- **L07 from SEC filings:** a new nightly step before the dossier build writes `data/commitments.json` (101 tags × 6
  quarters). Today's file = cached frames + 105 cached companyfacts; cross-check 285 of 287 equal. The first full pull is
  the Tue 2026-12-01 06:15 run, or the owner starts it. It uses the owner's own SEC contact, which Claude sessions must
  never load or trigger a lookup of (the SEC client looks it up even in offline mode).
- **US L07 filled 19.6% → 53.1% (now 50.2%, see "Old figures" below):** 48.1% real data + 187 spot-sale companies by rule. Non-US: 11.6k now show debt by year
  (still P: backlog is SEC-only).
- **Second debt pass (same morning): live errors found by checking every filer against TradingView at the same date.**
  Debt & loans card, over 2,636 comparable companies: the headline matches TradingView at 92.6% (was 80.4%) and is off
  by $218B in all (was $1,580B). 194 had no total ($1.08T; Ford and GM read "No borrowings tagged"), 139 were too low
  ($497B; T-Mobile $6.3B of $86B, Chevron, ConEd, Realty Income, Deere) and 20 counted tags twice ($16B; IBM, Yum, ADI).
  Current debt changed at 106 filers (30 down $45.5B: JBS, IBM, ICE, CBL; 76 up $64.5B). TeraWulf's card read $8.4–8.9B
  for $5.2B (one set of notes listed twice). 360° 12-month debt: 146 down (~$121B
  non-bank, some from that morning's first fix: NXP, PH, Danaher) and 88 up (~$13B); 739 companies now count from a
  newer balance sheet. 28 funding answers moved. Rules: spec §1a 3, 7 and 10–13; tests/test_build_debt_totals.py, the
  Maturities tests and tests/company_debt_render.test.js. Left as filed: mortgage REIT repo (PMT, CIM, RITM),
  sale-and-leaseback financing (CZR) and part-tagged totals (WMT); 72 cards show TradingView's figure in a note.
- **L07 text and directions:** `pipeline/commitments_text.json` (26 amounts, 17 companies, each re-checked against its
  saved filing), the direction rules and the prune rule are in spec L07. Live before: META showed 10 contracts ($643B)
  as owed TO it, most of them its own purchases; NVDA's $29B of purchases pointed the wrong way. Two-sided bars now
  share one start line, and no amount runs off the card on phones.
- **Old figures (third pass, ~12:00 SGT):** checking wave 2 showed Amazon's "owed to it" tile a quarter behind (496B; its
  Sep-26 10-Q says 578B, only in words) and tagged backlogs were never checked for age. 162 more out-of-date figures
  (Petrobras Dec-2024, Kinder Morgan, Home Depot) are now shown with their date and not added. **US L07 filled is 50.2%,
  not 53.1%:** 45.2% real data (42.8% filings + 2.4% researched) + 5.1% spot-sale rule (190 companies). 107 US companies
  say "only an older figure is on file". Tuesday's pull should refresh some of them. Backlog ledger figures one quarter
  behind (39, such as Siemens Energy and Rheinmetall) still count, shown with their own date.
- **Wave 2 checked live (11:24 SGT, 548be8c):** 14 listings all researched; AVGO is owed 179.2B and META 29.8B. Nothing
  counts twice at MSFT (677 of RPO + 17 of Anthropic's newer minimum, plus receivables) or AMZN (330 + 138 + 110 = 578).
- **After the first pull, check** data/commitments.json: offline false, n ≈ 3,500, check.share ≥ 0.97; then spot-check a
  bank (deposits), a REIT (rent) and a retailer (leases).
- Open: TradingView's cash flow for ASX (US line) contradicts itself (3 other twin pairs differ > 25%); dup_lines.json marks
  8803.T as a duplicate of 8966.T (a company and its REIT): the dedupe engine should use adr_home.same_company.

## Next
1. Pipeline milestone 1 (auto lenses for all) → UI lane can test on real data.
2. Research lanes D01/D02 → merge → browser check (dark, 375 px) → deploy → coverage card to owner.

## Pipeline (lane dossier-pipeline, 2026-11-30 ~01:30 SGT — report state/LANE_dossier-pipeline.md)
- Built: `pipeline/build_dossier.py` → web/data/dossier/ (meta.json, index.json, 256 buckets b00–bff; bucket =
  fnv1a32(SYM) & (meta.nb−1)); 16,861 companies, 14 lenses, 16.5 s, 0 errors. Nightly in run_close_refresh.sh (line 255).
- Merges: 360° lanes (state/dossier/out, must pass `--check`) > case-v1 (web/data/case, ANT) > labs (state/labs) > EDD >
  Product Lab > Build-out > compute > backlog ledger > debt ledger > guidance > auto; twin lines share modules.
- CLI: `show SYM` · `due` · `plan --syms … --lane ID` (D01 input written: DELL ORCL CRWV) · `--check`.
- Test: tests/test_build_dossier.py (15 pass). Coverage now: R on 1,485 lens-cells (190 companies), 130 companies due.
- Next for the pipeline: merge D01/D02 outputs when they land (rebuild only), re-run `--check`; nb stays 256 unless the
  file budget says otherwise (`--nb 64`).
