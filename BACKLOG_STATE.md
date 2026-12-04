# BACKLOG_STATE — Competitor Analysis ▸ Backlog sub-tab (started + LIVE 2026-10-19)

Owner ask (2026-10-19): a view of a company's contracted backlog / remaining performance obligations (RPO) in
Competitor Analysis next to Bonds — amount, customers (counterparty breakdown like the neocloud chart he shared),
other helpful metrics; refine first, then build; cards + good UI; push to markets.digantdc.com. Follow-up the same
day: "build this for all companies".

## What is live (2026-10-19 ~18:00 SGT, deploy 523ab4b7, deploy verify OK)
- Tab: every company page, `#company=SYM&sec=backlog`; sub-nav chip shows the amount.
- Files: web/company_backlog.js (?v=1) + .css (?v=1), hooks in web/company.js (?v=33: CV_SECS 'backlog', pane #cv-blg,
  blgRender(S,null) early + blgRender(S,peers) in cvRepaintPeers, blgRedraw in cvShowPane), index.html tags,
  _headers no-cache rules, pipeline/build_backlog.py → web/data/backlog.json (~0.9 MB).
- Daily refresh: run_close_refresh.sh line after build_asset_floor (SEC frames cached; recent quarters re-pulled;
  IFRS misses re-probed every 30 days; ledger auto-merged when state/backlog/ledger_*.json is newer).
- Page blocks (in order): verdict callout + pills (visibility, growth, concentration, circularity, credit) · KPI tiles
  (RPO + filing link, growth, coverage yrs, book-to-bill, prepaid, vs market cap, size rank, funding, company tally +
  gap vs RPO, next-12m, contract life, debt vs backlog) · who the backlog is with (stacked bar, counterparties with
  ratings, owners, backstops, stakes it holds in its customers, sources) · who it sells to (Business-profile chips,
  every company without a ledger split) · backlog over time (SEC bars + TTM revenue line) · exposure (company as a
  customer elsewhere) · peer matrix · counterparty board (7 group sets) · who funds whom (partner × company) · who is on
  the hook (buyer totals) · largest backlogs on the Cockpit · how to read.

## Data
- SEC layer: us-gaap RevenueRemainingPerformanceObligation (USD+EUR frames) + revenue frames (fiscal Q4 derived) +
  ContractWithCustomerLiability; IFRS 20-F filers via companyconcept (ifrs-full TransactionPriceAllocatedTo…);
  ADR → home listing aliases via dup_lines.json (32). 715 companies (549 current US). Scale-slip guard (neighbours).
- Ledger: state/backlog/ledger_{a1,a2,b1,b2,c1,c2,c3}.json (7 research lanes, briefs in state/briefs/backlog-*.md;
  survey in state/LANE_backlog-survey.md) → `build_backlog.py merge-ledger` → data/backlog_ledger.json (81 rows).
  Merge: drops CEG (lane's own price estimate), dedupes warrant double-listing, strips research-note phrasing,
  re-converts foreign rows at TradingView FX closes (data/fx_series.parquet; house rule), marks buyer rows
  (META, NVDA commitments) and flow rows (IT-services deal TCV, bookings).
- Confidence: conf h/m/l chips on the page; press-only figures flagged. Unverified from the owner's chart: Nvidia ~10%
  of CoreWeave (only the $2B purchase is in filings); Hut 8 Beacon Point tenant = Nvidia is press-only; Cipher $11.4B
  from a management call; Lambda $50B press-only (estimate).

## Open / next
- [ ] company.js hooks are UNCOMMITTED: the file also carries another session's uncommitted bond-tab fix (2026-10-19);
      whoever commits company.js next carries both. My other files are committed by path.
- [ ] Ledger is a point-in-time research snapshot (to 2026-10-19). Refresh = re-run the lane briefs with fresh agents
      (one per brief, ≤5 at once), then merge-ledger + build + deploy. Q3-26 results land late Oct–Nov.
- [ ] Omitted for lack of a disclosed figure: Airbus (units only), Safran, Rolls-Royce civil, Hitachi, Mitsubishi
      Electric, Suzlon (GW only), CRRC/CRCC/CSCEC (new contracts, no backlog), HD HHI/HD KSOE (no verified amount),
      Dassault Systèmes, NEC, Fujitsu; LMT/NOC/HII have SEC RPO but no customer split.
- [ ] Next-12-month split exists only where curated (frames carry totals only); an R-page parser could add it.

## v2 — conversion & execution (LIVE 2026-10-19 ~20:00 SGT, deploy 63bd9551, company_backlog.js/css ?v=3)
- Owner ask: refresh the ledger when Q3 lands; add backlog→revenue conversion (quarterly/annual) and execution metrics;
  check the web for what else is reported. Survey: state/LANE_backlog-v2-survey.md.
- Pipeline (build_backlog.py): new SEC series — contract assets (unbilled), receivables, RPO % (non-dimensional,
  22 current filers), contract-liability revenue recognised, operating cash flow, capex. derive_v2(): conv_q, conv_y
  (+ a year earlier), b2b_ttm, implied 12-month orders + growth, backlog-vs-revenue growth gap, billings, unbilled days,
  prepaid months, DSO, cRPO + cover, delivered-vs-scheduled, prepaid converted, OCF/revenue, capex/revenue, capex/backlog.
- 2026-10-19 late — new 12-month conversion (owner asked why CRWV showed 2.6%/qtr but 25%/12m): conv_12 = the last four
  quarterly rates summed (each quarter's revenue / its opening backlog, conv_basis "q"), falling back to TTM revenue /
  year-ago backlog ("y") only when a quarter is missing or the sum leaves 0..6x; conv_12_0 = same basis a year earlier.
  conv_y/conv_y0 keep the old reading (card uses conv_y only for the fast-grower note) so a data-only publish never
  changes what the live JS shows. The year-ago denominator inflated fast growers (45 of 123 cos disagreed with
  the per-quarter tile by >1.5x; now 2 of 131, both genuine). JS series (chart) uses the same rule. company_backlog.js v8.
  history tuple now [end, rpo, ttm, revq, cl, ca, ar, pct]. Fixed: fiscal-Q4 "quarter" carrying the full year (Oracle
  every May; 47 rows affected) + isolated-spike guard (neighbour test — a growth run never trips it).
- 2026-10-20 — "Backlog over time" for ledger-only companies (54, e.g. APLD) drew empty dashed boxes: company-reported
  bars were outline-only (meant to contrast with SEC bars, but nothing to contrast with when every point is
  company-reported). Now filled at 38% with a dashed edge + legend swatch; bars sit at their dates (ledger dates are
  irregular) and are capped at 56px; ledger rows carry rev_hist (TradingView TTM revenue from web/data/fin shards,
  TV FX at each quarter end) so the revenue line draws — skipped when the ledger's own revenue disagrees >25% or the
  measure is one segment (SEG_SCOPE: cloud/segment/division/defence backlog). 64 rows carry it. JS v11, CSS v8.
- 2026-10-20 sweep of all 54 company-reported charts: blgSeries no longer mixes an SEC series with ledger points that
  measure something else — another currency (WIPRO: INR RPO next to USD deal wins, 0.01x 'drop'), a flow (INFY/WIPRO
  deals won), or a non-RPO measure >1.5x off the nearest SEC point (TLN PPA value $18B vs RPO $4B: chart dropped,
  1 point each). Kept mixes: NBIS (RPO), ESLT, GD (levels agree). Heading/legend name the ledger measure (lease TCV,
  deals won → flow note); zero-height bars get 2px; date labels thinned to >=46px apart. 53 charts draw. JS v12.
- Page: "Conversion & execution" card after the KPI tiles (verdict, 3 tile groups with sparklines, backlog bridge
  quarter/12m, orders vs revenue, conversion over time); peer matrix + largest-backlogs gain Conv. 12m and B2B 12m;
  how-to-read definitions + pitfalls. Revenue surprise deliberately NOT shown (consensus-based; house rule).
- Ledger v2 fields (refresh brief): next12m_pct + prior, orders_q/ttm, b2b_reported, rev_q, funded_pct, units, MW
  contracted/energised, eac_net_bn — shown when present.

## Q3 refresh (automatic)
- pipeline/backlog_due.py: a row is due when TradingView's latest reported quarter (web/data/fin `qe`, refreshed daily)
  is >10 days after the row's as_of; private rows every 30 days. Writes state/backlog/due.json + due_chunk_<k>.json.
- Brief: state/briefs/backlog-refresh.md (git-ignored, on disk). Output state/backlog/ledger_r<YYYYMMDD>_<k>.json; the
  merge applies refresh files last (field-wise, old headline → prior point, `refreshed` stamp).
- Claude scheduled task `backlog-q3-refresh` (Tue+Fri 11:30 SGT, self-disables after 2026-12-20): detector → ≤2 research
  agents → merge → build → deploy → log here → push the owner only on material changes. Runs while the app is open.

## Open (v2)
- [x] 12-month share parser BUILT 2026-10-19 20:00 (owner: "build the 12-month backlog share parser when SEC allows").
      www.sec.gov/Archives had 403'd ("Undeclared Automated Tool") ~19:30; it reopened by 20:00 with the earnings-ledger
      UA (sec_ua). See "## 12-month share parser" below.
- [ ] company.js still uncommitted (another session's bond-tab change shares the file).

## Charts ▸ Backlog group (2026-10-19 late, owner: "add the counterparty data to Charts, 1–2 charts to compare companies")
- Files: web/company_cmp_backlog.js + .css (?v=1), tags in index.html after company_backlog.*, _headers no-cache rule.
  Hook-in only (wraps cmpRender + cmpDrawAll; zero edits to company_compare.js / company.js); "Backlog" chip appended to
  the chart-group filter (CMP_GROUPS untouched, so head-to-head is unaffected; LS 'blg' restored after render).
- One full-width panel, two charts: (1) backlog by counterparty, stacked bars, $B or Mix %; highlight chips for named
  counterparties (sum across the set, ×n companies), and a highlight re-ranks bars by what that counterparty owes;
  (2) a counterparty-risk scatter with editable axes (top-customer share, IG share, named share, size, ~1-yr growth from
  ledger prior[] or SEC yoy, backlog/revenue, debt/backlog); bubble = backlog; ring = circular (equity/guarantee tie).
  Default axes = first pair covering ≥ half the best pair's count (top×IG for AI names; size×growth elsewhere).
- Sets: the Charts peer set (+ pins; SEC-only peers as hatched "no split" bars) or the Backlog tab's curated groups.
  Default: peers if ≥3 ledger rows there, else the company's ledger group, else where it is a customer (then it is
  auto-highlighted, e.g. NVDA), else peers if ≥2 with SEC RPO, else a one-line note.
- Limits: only 26/81 ledger rows carry top-customer share and 22 carry IG share (mostly AI infra); defence/grid/IT rows
  are mostly undisclosed, so their comparison is size and growth. Extra generic names (regions, "private clients")
  are kept out of the highlight chips (BC_GEN2).

## Update cadence (set 2026-10-19, owner: "assess and set the right frequency")
Evidence: next reports bucketed by week — of 553 SEC backlog companies ~430 report 19 Oct–15 Nov (peak ~150/week), then
a trickle; of 77 listed ledger companies 53 (69%) report in the same 4 weeks. Data changes in quarterly bursts, so each
layer follows its trigger; fixed weekly/monthly runs would sit weeks behind in exactly the weeks that matter.
| Layer | Changes when | Cadence | How |
|---|---|---|---|
| SEC RPO, revenue, contract assets/liabilities, OCF, capex (715 cos) | each 10-Q/10-K, bursts after quarter-end | nightly (06:15 close run), ~30–60 s, cache re-pulls only recent quarters | build_backlog.py |
| 12-month share (filing time bands) | same filings (immutable per accession) | nightly, 240 s budget, only new filings | backlog_rpo_timing.py |
| IFRS 20-F filers | annual 20-F (Mar–Apr) | hits re-read monthly; misses re-probed quarterly, ≤120 probes a night | build_backlog.py constants |
| Ledger: listed companies (77) | quarterly results + contract news | research only when due: new quarter reported (TradingView `qe`), or 8-K item 1.01 for AI-infra US names | backlog_due.py nightly (no LLM) + Claude task Tue+Fri in Jan,Feb,Apr,May,Jul,Aug,Oct,Nov (`backlog-q3-refresh`, retitled "reporting months") and Fri in Mar,Jun,Sep,Dec (`backlog-ledger-refresh-quiet`) |
| Ledger: private (4) | funding / contract news | every 30 days | backlog_due.py |
| FX on foreign ledger rows | fixed at the balance-date close | at each merge | merge-ledger |
| Market cap / funding ratios | daily prices | daily with the Cockpit | rotation/fundamentals |
Cost: nightly SEC work ≈1–5 min, no tokens; a Claude run with nothing due is one detector call; research tokens scale with
companies that actually reported (same total as a quarterly batch, spread so no single run hits usage limits).
Page: header says "checked nightly · ledger refreshed after each report"; counterparty card shows "researched <date>";
How to read has an "Update schedule" entry.

## Ledger refresh log
- 2026-10-19 22:55 · parser v4 re-read (1,837 banded filings) · live: 12-month share 218 current cos, longer first band 156, delivered-vs-scheduled 155 · chained publish hit an rsync race on another job's data/ma.json; re-published by hand (13b3717a), live verified

## Sub-pages (LIVE 2026-10-19 ~23:52 SGT, deploy 7d9ba0db; company_backlog.js ?v=10, .css ?v=7)
Owner ask: the tab was too long and text-heavy — split it into pages, hide sources behind a "+", give "same megawatts,
stacked" its own readable page with "who is on the hook" only there, put numbers in "who the backlog is with"; the goal is a
company-first view, then the rest. Assessed: split by SCOPE (company / peer set / AI-campus network / whole Cockpit).
- Tabs under the Backlog header (BLG.pg, reset to the company page when another company opens; no URL param — company.js
  rebuilds the hash): `<SYM> backlog` · `Peer backlogs <n>` · `Same megawatts <n>` (dot when the company is in it) ·
  `Largest backlogs #rank`. blgGoPage() keeps the tabs in view with company.js's own CV.el/.cv-top rule.
- Company page (APLD ~4,000 px → ~1,000 px): verdict, pills, tiles, who the backlog is with (name, $ and % printed on each
  bar segment ≥6% wide), its own campus rows ("Same megawatts, stacked" mini table: host, tenant or GPU operator), notes &
  sources folded in a `<details>` (+), who it sells to, backlog over time, conversion & execution, in other companies'
  backlogs, how to read. Companies without campus rows but with a prose chain (MSFT, GOOGL…) show it as one "Overlap" line.
- Peer backlogs: peer matrix + counterparty board (chain text replaced by a link to Same megawatts) + who funds whom.
- Same megawatts: blgMwRows() builds one row per named AI-campus lease from the ledger GRAPH (campus_host customers with
  $ > 0, 12 rows) + campuses known only from a prose chain whose developer is not a campus host (Crusoe Abilene → Oracle →
  OpenAI). Look-through rule: GPU-cloud tenants (group gpu_cloud) → their named buyers (whole contract, all sites); AI labs
  = direct; hyperscalers / Nvidia end the line ("own cloud"); prose `chain` fills operators (Nvidia → Lambda → Anthropic)
  and anchor buyers (Fluidstack → Anthropic). "In backlogs" counts the host + resellers (gpu_cloud/hyperscaler rows) —
  10 of 13 leases sit in two backlogs. Grouped by tenant (CoreWeave 3 campuses $36.0B, Fluidstack 3, …). Then "Who is
  on the hook" (buyer totals, rating, share, supplier chips with $). Chain parsing is heuristic: a new ledger chain whose
  entity names are not ledger rows or cp keys lands as "not disclosed" — add the name to BLG_CP_SYMS or the ledger.
- Largest backlogs: top 25 + the open company pinned with its rank (blgTopList cached on BLG.d._top).
- Snapshot before the change: state/snapshots/company_backlog.{js,css}.20261019-234258.pre-pages.

## 2026-10-20 — Charts ▸ Backlog panel: wasted space fixed (LOCAL, not published; company_cmp_backlog.js/css v3)
Owner (screenshot: 2 companies, no customer split → ~650 px panel, mostly an empty scatter box): "a lot of space is
wasted in backlog".
- `bcCanScatter(items)`: the counterparty-risk scatter is rendered only when some metric pair has ≥ 3 companies. Below
  that the column is dropped (no empty 300 px .bc-plot, no axis selects), `.bc-body.one` gives the bars the full width,
  and one muted line says why + points to the curated groups. SNDK peer set: 650 → 278 px at 2000 px.
- Name column capped: `minmax(118px, min(30%, 250px))` (was 30% of the row at any width).
- Footnote → `<details class="cv-more bc-more">` "How to read · sources" (open state kept in BC.more across repaints).
- Verified: SNDK peer set (one column), AI infrastructure group (15 bars + scatter, two columns), 375 px no overflow.

## 2026-10-23 — counterparty panel moved: Charts tab → Backlog ▸ Peer backlogs (LOCAL, not published)
Owner: "backlog belongs in its own section". Lane report: state/LANE_backlog-panel-move.md.
- Peer backlogs page = peer matrix → "Contracted backlog by counterparty" panel (company_cmp_backlog.js, now a
  `section.cv-card#blg-bc`) → Who funds whom. Charts tab: no Backlog chip, no panel (cmpRender/cmpDrawAll wraps gone;
  a saved 'blg' group falls back to All inside cmpRender). company_compare.js / company.js untouched.
- Panel API called by company_backlog.js: bcPrep(S) · bcScope(S) · bcShellHtml() · bcMountIn(el) · bcRedraw().
  Peer set = BLG.peers (+ CMP.rows/pins when the Charts tab has the same company). Default set re-derived on every
  paint until the reader clicks a set chip (a late peer set still counts).
- Board (blgBoardHtml) retired from the page; kept in the file as the fallback when the panel script is missing.
  Counterparty mode survives as the panel's auto-highlight (NVDA → AI infrastructure, Nvidia lit, "it is the customer").
  Not carried over: buyer-side rows (META, NVDA purchase commitments; still on their own company page), per-group
  headings, the text breakdown line (in-bar labels + hover tips instead). Stakes/backstops columns = Who funds whom.
- Who funds whom follows the panel's set (blgFundsFor/blgFundsSync); peer set with < 2 funded companies → the company's
  own curated group, said in the heading, only if it has a ledger row or is a counterparty; no set (KO) → hidden.
- Also fixed (inherited from Charts): set chips overflowed at 375 px (.cmp-seg flex:none); bottom quadrant labels
  collided on a phone-width scatter (now only the tl/br pair below 460 px).
- Snapshots: state/snapshots/company_{cmp_backlog,backlog}.{js,css}.20261023-1940.pre-move. Test:
  tests/test_backlog_panel_move.py (7 static checks). index.html ?v= bumps pending (main session).
