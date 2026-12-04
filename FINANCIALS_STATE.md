# FINANCIALS_STATE — Competitor Analysis ▸ Financials sub-tab (checkpoint; resume from here, never from a transcript)

Spec: FINANCIALS_SPEC.md (the refined prompt, the source assessment, the design decisions).

## Built 2026-10-01 — LIVE pending deploy of this session
- `pipeline/fetch_financials.py` → `web/data/fin/00..ff.json` (256 shards, FNV-1a(sym) & 0xff) + `_index.json`.
  First full run: 16,460 companies with statements (14,154 quarterly), 87 s, shards ≤ 320 KB (mean 236 KB).
  Wired into `run_close_refresh.sh` right after fetch_valuation.py (anchored, md5-checked, snapshot in state/snapshots/).
- `web/company_fin.js` (FIN state, fin*; loaded BEFORE company.js) + `web/company_fin.css` (fin-*). index.html: both ?v=3/2.
  `pipeline/public_assets/_headers`: no-cache for both.
- `web/company.js` (4 anchored edits): CV_SECS gains ['financials','Financials'] (2nd tab); cvPageHtml adds pane #cv-fin;
  cvRepaintPeers calls finRender(S, CV.peers); cvShowPane calls finRedraw(). Hash: #company=SYM&sec=financials.
- Page (verdict first): health sentence + numbers line → 6 tiles with 12-quarter sparklines (revenue growth, EPS growth,
  net margin, FCF, net debt/cash, dividend per share; banks: ROE, total assets, net income instead of margin/FCF/debt)
  → "vs peers" rank line (rev_g, eps_g, op_margin, fcf_margin, nd_ebitda over CV.peers, Fundamentals-face fields)
  → 6 charts (revenue+YoY, net income+margin, EPS+YoY, margins, FCF vs capex, assets vs debt; banks: EPS vs DPS)
  → statement tables (Quarterly 12 · Annual 6 · TTM 13 computed from quarters, else TradingView's 8) with YoY/QoQ rows
  → latest quarter | latest FY side by side (income, balance sheet, cash flow, every scalar the scanner serves)
  → Outlook: company guidance (company_guidance.json) | Street (TradingView next-Q/FY revenue, EPS, EBITDA, NI, FCF,
  capex with implied growth; last quarter delivered vs expected; next report date) → caveats.
  Controls: period view (localStorage company-fin-view), reporting currency | USD (company-fin-usd; rate stored per company).
- Guidance: `state/briefs/guidance.md` (agent brief) · `pipeline/build_company_guidance.py plan|merge|status` ·
  batches g01–g06 (214 watchlist + Nifty names) dispatched to 6 cockpit-researcher agents 2026-10-01; merge →
  `web/data/company_guidance.json`. Re-run `merge` whenever new jsonl lines land, then deploy (data-only publish).
- Verified in the built-in browser (localhost:8799): AAPL (tooltips, Quarterly/Annual/TTM), 7203.T (JPY, Mar FY, USD toggle),
  0001.HK (half-yearly → Quarterly disabled, annual + TTM), JPM (bank layout), RELIANCE.NS (INR, FY cash-flow fallback);
  0 console errors.

## Conventions worth knowing
- Arrays are NEWEST FIRST in the shards; the page reverses for display. 16 quarters stored, 12 shown (4 spare for YoY).
- Scalars duplicating an array's first element are dropped at fetch time (s.fq.rev etc. are read from q.rev[0]).
- Signs as TradingView serves them: s.*.capex, div, rd negative (outflows); q/y/t.capex positive ("unchanged" series);
  s.ttm.bb = net issuance (negative = buybacks). The page shows capex/dividends/R&D as positive amounts, buybacks as "net buybacks".
- FY labels = TradingView's fiscal_period_fy convention (the calendar year holding most of the FY); quarter labels carry the month.
- Growth is never computed off a non-positive base (null → "—").

## Follow-ups (not started)
1. SEC XBRL company-facts (verified reachable, SEC_CONTACT UA) to add US history for operating income, OCF, capex, cash, equity.
2. Guidance waves beyond the watchlist (top names by cap per market) and a refresh rule: re-run a company's batch after its
   earnings date (fin shard `rel` changes) — a small `todo --stale` in build_company_guidance.py would list them.
3. Peer medians of 3-year CAGR / margin trend would need the peers' shards (up to 20 fetches) — deliberately not done.

## 2026-10-01 — LIVE
- Deployed twice: company.js?v=26 (early paint hook after cvBase), company_fin.js?v=3, company_fin.css?v=2, fin/ shards (16,460
  records, as_of 2026-10-01), company_guidance.json. Verified live: markets.digantdc.com/#company=NVDA&sec=financials painted;
  fin/_index.json, a shard, the guidance file and company_fin.js all 200.
- Guidance wave 1 result: g02 40/40, g03 40/40, g04 40/40, g06 14/14, g05 22/40, g01 40/40 — merged and published 2026-10-01 (196 companies on file). The session-wide WebSearch cap (200) ran out mid-wave, so g05 SKIPPED 18 Indian
  names (ICICIBANK, AXISBANK, KOTAKBANK, HINDUNILVR, MARUTI, TITAN, NTPC, POWERGRID, ULTRACEMCO, TRENT, TMCV, ADANIENT, DIXON,
  KAYNES, PERSISTENT, COFORGE, CGPOWER, POLYCAB): re-plan them as g07 in a fresh session (`plan --list <file> --start 7`).
  Several conf "m" entries took figures from wire copies / search extracts with the official URL as src — the page shows the
  confidence pill ("secondary report") so the reader knows.
- Known, pre-existing: at 375 px the Overview header (cv-id / cv-one US-analogue pill) is 72 px wider than the viewport; not from this tab.

## 2026-10-01 (later) — owner feedback round 1, applied
Owner: "12q" badge cryptic · verdict/tiles did not follow Quarterly/Annual/TTM · gross and EBITDA margin lines same colour ·
charts too small, no period names at the bottom · raw-number tables plain white.
- Badge removed. finMetrics(view)/finBasis(view): verdict, tiles and sparklines follow the picker (last quarter YoY · FY vs
  prior FY · TTM vs a year earlier; flows TTM or FY to match; balance sheet at the matching period-end); the header says so.
- Margins: gross blue (--accent), EBITDA orange (--cvc-orange), net violet (--cvc-violet).
- Charts: panels are inserted empty and drawn at their REAL pixel width (finDrawCharts + ResizeObserver, redraw on
  pane show) — the old 640-unit viewBox scaled the text to ~5 px. Grid minmax(460px); 11 px axis text; every period
  name on the x-axis when ≥38 px per slot (fiscal sub-label when ≥56 px; the tooltip always has it). ROOT CAUSE of the
  missing names: the label helper reused finAt (numbers only) → every label was ''. Bar value labels sit inside the bar
  when a line shares the plot.
- Tables: amount rows tinted darker as values rise within the row + a Trend sparkline column; growth rows red→green by
  size (heatStyle, ±25/±40 % = full); margin/ratio rows by the change on the previous period (▲▼; debt/assets and
  capex/revenue inverted); legend line under the table. Latest-quarter | latest-FY table gains YoY chips on the 9
  history lines. company_fin.js v6, css v4.
- Round 2 (same day): tile titles name the two periods compared (finBasis: "Jun-26 quarter vs Jun-25 (Q3 FY26 vs Q3 FY25)" ·
  "FY25 vs FY24" · "12 months to Jun-26 vs to Jun-25"), the net-margin/FCF/net-debt tiles say their own period, and every
  sparkline has a caption (first period · series name · last period; last bar emphasised). company_fin.js v8, css v6. LIVE.
- Round 3 (same day, owner): (1) projections moved from a bottom card into the statement tables as amber columns after the
  latest actual — "Street estimate" (TradingView next-Q / next-FY / NTM) and "Company guidance" (items whose period and unit
  fit the view and row; ranges kept; revenue-growth guidance converted to a revenue range off the year-ago base); growth
  rows show the implied growth; finProjections / finGuideKind / finGuideRow. Unplaced guidance, note, source, confidence,
  last quarter vs the Street and the next report date go in a strip under the table (finGuideStripHtml). finOutlookHtml
  removed. (2) Latest-quarter | latest-FY statements: a one-sentence read each ("Of every $100 of revenue… / equity funds
  58% of the assets… / capex took 95% of operating cash flow…"), a profit funnel, a funding stack (assets vs funded-by)
  and a cash waterfall, plus share-of-base bars (% of revenue / assets / OCF) in every row. company_fin.js v9, css v7.
  Published by targeted publish (a .deploy-hold from the deep-value session's AF-1 face is up; only company_fin.js/css and
  the two ?v= bumps in the live snapshot's index.html shipped — verified by md5; hold left in place).
- Round 4 (owner: "a lot of space is wasted" on the balance-sheet card): the funding-stack legend had been a third child of a
  two-column grid and fell into the 76-px label column (one legend entry per line, wrapped) — bar + legend now wrapped in
  .sb so the legend runs inline. Latest-statement grid: two cards per row from 1150 px (three only ≥1900 px); the cash-flow
  card spans the row with read + waterfall left and table right, so no half-row is empty. company_fin.js v10, css v10.
- Round 5 (owner): Annual is the default period view (localStorage key moved to company-fin-view2 so an earlier Quarterly click no longer overrides it). company_fin.js v11.

- 2026-10-01 (chart readability, separate session): finChartSvg now draws a dashed zero line for the right-axis series when it dips below 0, five right-axis ticks (was 3 → only "0%" showed), a value label on every point of a ≤6-period single line (dodging the bar labels), and sign-coloured dots on YoY/margin lines (`sign: true`). CSS: .zero.ln0, .lab.pt. Cache: css v11, js v12. Verified on STX annual + quarterly at 439px and 894px panel widths, no label overlaps. Not published.
- Round 6 (2026-10-01, owner: "share waterfall from revenue to net income"): the income-statement card's profit funnel is
  replaced by a share-of-revenue WATERFALL — Revenue 100% → Cost of revenue → Gross profit → R&D → Other operating costs →
  Operating income → Interest, tax & other → Net income — each bar labelled with its % of revenue (bold) and the amount.
  TradingView's scanner has NO cost-of-sales / SG&A / interest / tax lines (checked america/metainfo: only *_estimate_*), so
  every cost step is the gap between two reported profit lines; the tooltip names the formula, the caption says so. Anchors
  present decide the steps (banks: Revenue → Operating costs & provisions → Operating income → …; missing OI collapses to
  "Operating costs, interest & tax"); a step that goes UP (non-operating gain) is green with a "+"; steps under 1% show one
  decimal. Negative levels draw a zero line (RIVN: operating income −50%, net income −50%). finWaterfallHtml(rows, base,
  money, cap) is generic (rows {name, v, kind tot|step|end, tip}); geometry goes out as CSS vars --a/--h/--e/--z so the SAME
  markup renders as columns (≥641 px) or as rows name · floating bar · value (≤640 px, phone) — no SVG, text native-size.
  `fun` (full bars) remains for the cash-flow card. company_fin.js v13, css v12. Verified AAPL, JPM, RIVN at desktop + 375 px.
- Round 7 (2026-10-02, owner: "understand how gross profit, EBITDA, net income and other metrics arrive from revenue"):
  EBITDA joins the waterfall as a subtotal between gross profit and operating income, with its own "Depreciation &
  amortisation" step (= EBITDA − operating income) — shown only when the arithmetic holds (EBITDA ≤ gross profit and
  ≥ operating income), else the chain skips it as before. "Other operating costs" is then gross profit − R&D − EBITDA
  (tooltip says "before depreciation & amortisation"). Caption now spells the chain in words (revenue − cost of making
  what was sold = gross profit; − running costs = EBITDA; − D&A = operating income; − interest, tax, other = net income).
  Narrow layout switched from a viewport media query to a container query on .fin-stmt (container-type:inline-size,
  @container ≤620 px) so the rows form also applies inside the two-cards-per-row grid (card ≈ 580 px at 1250 px viewport).
  AAPL Jun-26: 100 → −50 → GP 50 → R&D −11 → other −4 → EBITDA 36 → D&A −3 → OI 33 → interest/tax −5 → NI 27.
  company_fin.js v14, css v13. Verified AAPL (full width + 1250 px two-card grid), RIVN (EBITDA −37%), JPM (no EBITDA).

## 2026-10-20 — revenue → cash waterfall + two tile visuals fixed (LOCALHOST; company_fin.js v15, css v14)
Owner asked (from a company's FY26 tiles) for the FCF-vs-net-cash difference and a revenue → net profit waterfall.
- **Tile fixes:** Net cash/Net debt tile drew TOTAL DEBT history under a net-cash headline → now `finMiniBars`: cash vs
  debt at the period end. Net buybacks tile drew DPS history (flat zero for non-payers) → when the headline is buybacks /
  none: FCF vs buybacks vs dividends, 12 months, "% of FCF returned". Dividend payers keep the DPS sparkline.
  TradingView has NO history for cash, net debt, OCF, EBIT or buybacks (probed all `_fy_h`/`_fq_h` names + metainfo:
  only the 9+2 lines in HIST_Y exist), so a true net-cash trend needs SEC company-facts (follow-up 1).
- **Waterfall panel** `finFlowPanelHtml` (first, full-width in .fin-grid; classes `fin-flow*` — `fin-wf*` belongs to the
  older quarter waterfall in finLatestHtml, do not reuse): follows the picker. Revenue → cost of sales → GP → R&D/SG&A →
  EBITDA → D&A → EBIT → (TTM only: interest & other → pre-tax → tax, from pre_tax_margin_ttm) → NI → non-cash & WC → OCF →
  capex → FCF; then FCF → dividends → net buybacks (only when a 12-month window = the view: TTM, or FY when qe == fye) →
  investments & acquisitions (icf + capex) → debt & other financing (fincf − div − bb) → change in cash. Steps are
  differences between reported subtotals, so bars always add up; missing subtotals merge step names. Note line: FCF is a
  flow, net cash a balance (cash − debt at the period end); debt change > 1% of revenue explained (moves cash, not net cash).
  Hidden for banks/insurers (finIsBook).
- **Fetcher:** SCAL_T += icf, fincf, div (TTM) and ptm (pre_tax_margin_ttm, in RATIOS). Shards refetched 2026-10-20 12:3x
  (16,568 records).
- Verified localhost: SNDK y/t/q, AAPL (Sep FY, buybacks folded in FY view), TSLA (net issuance), RELIANCE (₹), JPM (no
  panel); 375 px no overflow, labels wrap; no console errors. NOT PUBLISHED — awaiting owner's go.

## 2026-10-20 — owner round 8: guidance as a table, long notes folded (LOCAL, not published)
Owner: "company guidance is text heavy → cards/table/graphs"; "Reading the colours", waterfall caption, Source and As-of
paragraphs → shorter or behind a Guide dropdown.
- finGuideStripHtml REPLACED by finOutlookHtml(P) (section .fin-ol — NOT .fin-outlook, a dead round-1 rule still styles that
  name): two cards (last quarter vs the Street · next report with countdown) beside a table, one row per guided item:
  Guided (range; qualifier words only, full text on hover) · Comparable actual · bars from zero (actual blue, guided amber +
  hatched range) · What it implies (chip: +x% to +y% vs year-ago, ±pp for margins; or "actual above/within/below the range"
  when the guidance predates the last report). finGuideRef maps rev/revg/gm/om/ebitda/ni/eps/fcf/capex/oi/opex(=rev−oi);
  company "FY2026" = the year ENDING 2026 (Mar-FY names land right); next-quarter match on the Q digit; no comparator for
  adjusted/non-GAAP items or a currency other than the reporting one. "in table ↑" tags items the amber column placed
  (finProjections now returns placed:Set). Street line shows the actual on the Street's basis (estimate moved by
  TradingView's surprise %), * + tooltip with the reported figure when they differ (ADI adjusted EPS, ASML FX).
- Folded: finMore(key,label,body) → <details class="cv-more"> (+ box, same look as Backlog's Notes & sources; open state
  kept across repaints via FIN_MORE + a capture 'toggle' listener). Table note → one-line swatch legend + "How to read";
  waterfall caption → one line + "How the steps are built"; statement-card footers one short line; page Source → "Sources &
  method"; company.js cvCaveatsHtml → "Data as of <main date> (exceptions) · no fair value" + "Sources, dates & how peers
  are picked". Phone (≤600px): guidance rows stack as blocks.
- Cache: company.css v11, company_fin.css v15, company_fin.js v16, company.js v39. Verified localhost META, AAPL, ADI, ASML
  (stale), AUROPHARMA.NS (Mar FY), CIFR (none) at 1500px + 375px; 0 console errors.
- NOT PUBLISHED: company_fin.js also carries another session's unfinished 2026-10-20 work (tile mini-bars, revenue→cash
  waterfall; live is still v14). Publish both together once that lands, or on the owner's word.

## 2026-10-20 — owner: two header lines removed (LOCAL, not published; company_fin.js v17, css v16)
- The `.fin-meta` intro line ("Everything below follows the period picked…", earlier "The company's own statements over
  time…") is gone; `.fin-head` now holds only the Quarterly/Annual/TTM picker, right-aligned.
- The verdict's numbers line (`.fin-hl2`: revenue %, CAGR, net margin, FCF×NI, net cash, "up in N of N years") is no
  longer rendered — the owner said it repeats the tiles. finVerdict still computes hl2 (unused); the headline stays.
- Same day, owner ("space is wasted, both in the same line"): `.fin-head` row removed; the picker now sits on the title
  line inside `.fin-top` (h3 + .fin-ctls, flex, wraps below the title on narrow screens). company_fin.js v18, css v17.
  Verified: 2000 px = one 26 px row; 375 px wraps, no overflow. `.fin-head` CSS rules are now unused.
- Round 8b (same day, owner): (1) "From revenue to cash" panel (the other session's finFlowPanelHtml) moved AFTER the six
  charts (finPanelsHtml pushes it last; it spans the row). (2) "Does the guided-item table add value or merge it into the
  statement table?" — measured over 686 guided items / 164 companies: 55% fit a table row in the right period (222 q, 154 y),
  42% have NO row (non-GAAP opex/op margin/tax rate/adj. EBITDA margin/OCF; TradingView keeps no history for them), and
  18 were placed in the WRONG column by the old rule (any "Q" item went into the next quarter, any "FY" item into FY+1:
  ASML's reported Q3 GM sat in Dec-26, HPE FY2027 in FY26). Done: ONE HOME per item — finGuidePer(it,g) decides the period
  (next / done / neither; Q digit or month name "September 2026 quarter"; company FY = year ending) for both the table column
  and the list; the table column takes only next-period, row-fitting, non-adjusted items (finGuideAdj: adjusted/non-GAAP stay
  out of rows that hold reported history, except revenue/capex); the Outlook list shows only the rest ("Other guided
  items") plus one line "In the table above (amber column): …"; the guidance cells carry the company's wording on hover.
  company_fin.js v19, css v18 (versions shared with the other session's bumps). Verified META y/q, ASML q, HPE y, LRCX q.
- Round 9 (2026-10-20, owner: "graph colours and number fonts look off"; "hard to follow the statements — how net debt came
  in, what the % means, what was added or subtracted"):
  CHARTS (finChartSvg rewritten): chart text was ui-monospace → page font + tabular numerals. ONE AXIS: a growth/margin
  series sharing a panel with bars is a row of figures under the bars (signed, green/red; ≥+300% growth as "4.7×", below
  −100% as "loss"; thinned when the widest label won't fit) — the dual-axis line crossed the bars and sat on their labels.
  Bar value labels outside the bar end (every bar when the slot fits), bars square at the baseline / 3px rounded at the
  data end with a 2px gap; lines-only Margins chart gets de-collided end labels (colour key + value in text colour).
  Colours: primary bars = skin accent (EPS too); series 2/3 = validated reference palette orange #eb6834 / aqua #1baf7a
  (dark #d95926 / #199e70) as --fin-s2/--fin-s3 on #cv-fin (the --cvc-violet/--cvc-orange vars never existed in any
  skin). dataviz validator: all-pairs PASS light + dark (aqua 2.82:1 in light → direct labels carry it). Legend for a
  strip series reads "±% YoY growth: row under the bars".
  STATEMENTS (finLatestHtml tables → bridge()): every row is a reported line or the gap between two (TradingView has no
  cost lines); steps signed (+/−), results "=", "÷ diluted shares = EPS"; columns per period: amount · "% of revenue" /
  "% of assets" / "% of op. cash flow" (named in the header) · "vs a year ago" (chips ≥300% as multiples). Income chain
  follows the waterfall order (shared incRows → wfRows). Balance sheet: What it owns (cash + other current = current;
  + long-term = total; goodwill memo) · How it is funded (current + long-term liabilities = total; + equity [+ minority
  if any] = total assets) · Debt → net debt (short + long [+ leases] = total debt; − cash = net debt, "net cash" tag) ·
  Ratios with their formula under the name. Cash flow: OCF − capex = FCF; − dividends; + other investing; + debt,
  buybacks & other financing = change in cash (adds up exactly); memo: 12-month buybacks, DPS, employees. A block's first
  figure never carries "=" (banks have no cash line). Container ≤560px hides "vs a year ago", ≤380px the % column; one
  period-header row per layout (colspan 3/2/1). Class names bh1/bh2 (styles.css owns a global .h2 → flex).
  Verified the screenshot company y + q, JPM, 7203.T, AAPL q at 1500 px, 375 px and dark; 0 console errors.
  company_fin.js v22, css v20. NOT published (same hold as round 8).
- PUBLISHED 2026-10-20 ~14:10 SGT on the owner's word ("publish everything together now"): rounds 8, 8b, 9 together with the
  other session's same-day work (tile mini-bars, "From revenue to cash" panel). deploy_public.sh rc=0 (10 changed files),
  `bin/cockpit deploy verify` OK — live company_fin.js v22, company_fin.css v20, company.js v39, company.css v11.

## 2026-10-23 — statement table removed; estimates move onto the charts (company_fin.js v23, css v21)
Owner (screenshot of the Annual table FY20–FY26): "all this data is already in the graphs above; only Estimates are new —
remove it, find the best place for the estimates". Checked: of the table's 21 rows, revenue/YoY, net income/margin, EPS/YoY,
gross/EBITDA/net margins, FCF/capex/FCF margin, total assets/debt/debt÷assets are all charted; only gross-profit and EBITDA
amounts, NI YoY, assets YoY, FCF÷NI, capex÷revenue, DPS (tile for payers) and QoQ were table-only (derivable / minor).
- finTablesHtml + finHeat deleted (and the .fin-tbl/.fin-legend/.fo-in CSS). The Outlook (finOutlookHtml) takes the
  table's place in `.fin-olwrap`; it now lists EVERY guided item, tagging those drawn on a chart "on the chart ↑".
- Estimates = one more slot at the right of each chart they fit (spec.proj in finChartSvg): amber band + dashed divider,
  Street estimate as a hollow dashed-amber bar (lines: dashed segment + hollow dot), company guidance as an amber I-beam
  (bars[].rng / lines[].rng), implied growth / margin in the strip row (italic), x label "FY26E" / "Sep-26E" / "Next 12m"
  with "Street est." under it. Charts: revenue, net income (implied net margin), EPS, margins (EBITDA/net implied, gross
  from guidance), FCF vs capex (implied FCF margin). Balance sheet has no estimate. Tooltip on the slot lists Street,
  guidance and implied figures. finProjections now returns head/sub; FIN.pj holds it for the Outlook.
- Banks/insurers (finIsBook): NO revenue estimate — the Street's is net revenue vs TradingView's gross (JPM FY26E $208.5B
  vs $279.1B reported = a false −25%; the old table showed it).
- Label thinning (pre-existing overlaps found at 440-px panels): strip width 8 px/char (measured 31.6 px for "+23%", was
  6.1), x labels by longest label × 6 px, bar labels by widest × 6.4 px; all thinned from the right end.
- Verified (localhost, overlap check via getBBox): META y/q/t, ASML q/y, HPE y/q, LRCX q, JPM y, 7203.T y, 0001.HK y,
  AAPL y/q/t at 1024, 2000 and 375 px; headless-Chrome screenshot of HPE; 0 new console errors.

## 2026-10-23 (later) — price reaction after the report + waterfall comparison (company_fin.js v25, css v23)
- **Reaction rows** in the Outlook's "Last quarter vs the Street" card (finReaction / finReactionRows): close before the
  report day → first close after it (two sessions: covers before-open and after-close releases; the scanner has no
  timing field), and → the 5th session after ("N days" while incomplete); peers = median of FIN.P rows over the same
  days, chip = gap in points. Closes from cvSpark() (126 sessions); older reports show nothing. Half-yearly / no-Street
  names get a "Last report" card (.fo-rxcard, hidden while empty); finRender's same-company path refills .fo-rx when
  peers land. Checked NFLX (−6.9% vs peers −0.9% on an EPS beat), HPE, ASML, JPM, TSLA, 0001.HK, 7203.T, MAT.
- **Waterfall comparison** (owner: "recent quarter in normal colours, previous quarter shaded"): the panel heading has
  period buttons (drive the page picker, FIN.view) and compare buttons (FIN.cmp, localStorage company-fin-cmp, default
  prev): quarter → previous quarter or the same quarter a year ago; year → year before; TTM → a year earlier. The
  comparison is a thin shaded bar under each line + a change column (totals green/red growth; steps neutral). History
  exists only for rev/gp/ebitda/ni/fcf/capex (OCF = FCF + capex), so EBIT, D&A, interest/tax and the uses of cash
  show "—". Seasonal note when the same quarter a year ago also moved ≥8% on its previous quarter (MAT +23%).
  A click inside the panel keeps it at the same screen position after the repaint.

## 2026-11-11 — missing Financials closed: last good records, new codes, SEC filings, stubs (company_fin.js v28, css v26)
Owner: "Some companies are missing financials section in Competitor Analysis. Check and update all."
- Found: 159 of 16,788 company pages showed "No statement history". 133 = TradingView stopped serving the line
  (last price bars Jul–Nov: takeovers EA/KVUE/QRVO/WBD, renames EQR→VMRK, holding swaps 9508.T→642A.T, TPEx→TWSE and
  TSXV→TSX moves, HK temporary counters); 25 = no statements yet (new listings, SPACs, funds); 1 = skipped one night
  (KGN.AX). Root cause: fetch_financials rewrote every shard from that night's rows, so a dropped line lost its
  record; universe.csv is append-only, so dead lines stay in the company list (and in rival chips: QRVO/WBD 12 each).
- fetch_financials.fill_gaps: fresh TradingView > same company under a new code (`via`, pipeline/fin_successors.json,
  31 entries, checked by symbol search + bar dates) > last good TradingView record (`kept` = its date) > SEC row
  (`src:"sec"`, data/fin_sec.json; yesterday's SEC row kept if tonight's file lacks it) > stub in fin/_none.json
  ({none: gone|new|none, last, first, succ, succ_why}). `last` = last price bar when >7 days old. A failed scanner
  chunk keeps yesterday's records untouched. `--seed-from DIR` recovered 47 records from
  state/snapshots/web_public.pre-data-1013 (as of 2026-10-10). _index.json gains n_fresh/n_via/n_kept/n_sec/n_none.
- pipeline/fin_sec_backfill.py (new, lane-built, 20 tests): SEC companyfacts → the same record schema for US names
  without a TradingView record; CIK checked by name (rejected EQR's wrong archive CIK); validation vs live TV records
  in its docstring (MSFT/NVDA/WMT exact; banks' fcf and dimension-only debt differ). Runs before fetch_financials in
  run_close_refresh.sh; ~4 s warm (7-day cache).
- Page: amber `.fin-status` note says which source (new line + link / last record + date / SEC filing + form);
  empty pages say why (stopped trading on <date> + successor link / listed on <date>, no report yet / fund-shell);
  Sources fold names SEC; a passed "next report" date is hidden.
- Result: 16,732 of 16,788 pages with statements (16,628 fresh · 30 via · 44 kept · 30 SEC). Left 56: 31 non-US
  lines delisted before 10-10 (no free source; e.g. Schroders, Beazley, ARC Resources), 21 new listings, 4 shells.
- Verified localhost: AAPL unchanged; 9508.T, EQR, KVUE, ROKU, EA, QRVO, WBD, AXIA, ACCV, SDR.L; 0 console errors.
- Open: the company list itself still offers dead lines (universe append-only) — a "delisted" flag/redirect in the
  company finder would be the cleaner fix; successor map is hand-kept (re-run the symbol-search check when the
  stub:gone count grows).
