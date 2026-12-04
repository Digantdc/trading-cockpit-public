# INVENTORY_SIBLINGS - Bonds & Credit and Nation Tracker (writers' source for P4; read-only inventory, 2026-10-09)
Format: 14 sections with the 8 fields id / route / anchors / what it measures / key figures / how to use it in 3 moves / beginner takeaway / traps. Grouped Nation ids add one block per tab after the 8 fields. "(static)" = in index.html; "(dynamic)" = built by app.js inside the named parent. Selectors were checked against source, not a live browser. Figures marked "as built" come from the 2026-10-06..08 data files: stories must use placeholders.
BONDS nav (localhost:8802, public /bonds/): `<nav id="nav">` is rebuilt by renderNav() on every route as `button[data-tab]`: Home · Issuer · Ratings · Universe · Bonds · Curve · About (About has no story). Hash `#tab=<id>` or `#issuer=<T>[&sec=overview|peers|bonds]`; empty hash = Home. Click handler on #nav calls go("#tab=...").
BONDS header: theme `#themeBtn` (auto > light > dark; `#themeIcon`, `#themeLabel`; LS bonds-theme) · skins `#skin-btn` (inserted after #themeBtn by skins.js; popover `#skin-pop`, cards `.sk-card[data-skin-id]`; LS dash-skin) · search `#q` + `#sr` (key "/") · badges `#asofBadge`, `#builtBadge` · switcher `#dash-switch` · tooltip host `#tip` (a hovered element's title moves to data-tip).
BONDS data -> tab: home.json -> Home · issuers.json -> Universe, Issuer header/ratings/peers, search, badges · actions.json (lazy) -> Ratings, Issuer rating history · bonds.json (9.8 MB, lazy) -> Bonds, Issuer curve + Bonds section · curve.json -> Curve, Issuer curve overlay · hist/<T>.json + _index + _us10y -> Issuer "Bond vs stock" (727 tickers) · peers_ext.json (lazy) -> Issuer > Peers Performance/Fundamentals faces · run_status.json -> badges · by_symbol.json -> read by the Cockpit only.
NATION nav (localhost:8800, public /nation/): `<nav id="nav">` is built once per country by switchCountry() as `button[data-id]`: Home · P&L · Balance Sheet · Ministries · Capex · Map 3D · Politics · Population · Health · Education · Income · Housing · Transport · Port & Air · Defence · MAS & Money · Economy · Resilience · Targets · Regions · Peers (21; Peers has no story). Hash `#<id>` (Singapore) or `#cn/<id>` (China lane, tab list from data/cn/_tabs.json). A click calls show(id) and history.replaceState; setting location.hash also works (hashchange -> show).
NATION header: theme `#themeBtn` (LS sgnt-theme; `#themeIcon`, `#themeLabel`) · skins `#skin-btn` / `#skin-pop` (a skin change re-renders the open tab) · country `#countrySel` (sg, cn) · badges `#freshBadge`, `#srcBadge` · `#tagline` · switcher `#dash-switch` · money-basis chips `.basisbar .chip[data-basis]` (LS sgnt-basis; only on tabs with money series).
NATION data -> tab: web/data/<id>.json -> the tab of the same id (home pnl balance ministries capex politics population health education income housing transport portair defence money economy resilience targets regions peers) · _basis.json -> basis chips (CPI, population, GDP) · regions.json + _electoral.json + geo/*.geojson -> Map 3D (regions.json is also the Regions tab) · data/cn/* -> China lane. Every tab JSON is {meta, blocks[]} drawn by one generic renderer, so the DOM classes are shared (anatomy on the next line).
NATION anatomy (dynamic, in #main, in this order): optional `.ctl.basisbar`, `.verdict` (h1 + p), `.kpis` (`.kpi` = `.k` label, `.v` value, `.d` change, `.asof` date), then repeated `h2.sec` + `.sub` + `.grid.g1|g2|g3` holding `.card` (h3, `.note`, `.chartbox` = svg, or `.rankbars .rb`, or `.tw table[data-sortable]`, then `.src`), and a closing `.src` provenance block. Cards and tiles have NO ids: address them by order (`.grid .card:nth-child(n)`, `.kpis .kpi:nth-child(n)`) or by h3 / `.k` text (the engine needs a text-match helper).
SHARED: tip_cards.js and skins.js are byte-identical to the Cockpit's; build_public.sh rsyncs each web/ whole into /bonds/ and /nation/, so a new web/tutor*.js ships with it. Deep link: use `?tour=<id>` on both (the local servers are SimpleHTTPRequestHandler subclasses, which ignore the query; Nation: "#pnl&tour=x" is read as a tab id and falls back to Home).

## bonds-home
- **id**: bonds-home
- **route**: `#tab=home` (empty hash also lands here). Nav: click `#nav button[data-tab="home"]` -> go("#tab=home") -> renderHome(). Tour link: `/bonds/?tour=bonds-home`.
- **anchors**:
  - `#nav button[data-tab="home"]` (dynamic, in #nav; recreated on every route)
  - `#asofBadge` (static): "as of <date> (TRACE session)", turns warn colour after 3 days
  - `section.verdict .pill` (dynamic, in #main): two pills, spread state (tight/normal/wide/stressed) and trend; `section.verdict h1` is the headline
  - `.kpis .kpi` (dynamic, in #main): 12 tiles in fixed order, US 2Y, US 10Y, US 30Y, IG median g-spread, HY median g-spread, LQD, HYG, MOVE, Downgrades 30d, Upgrades 30d, Distressed issuers, Universe; label in `.kpi .k` (the engine needs a label match or nth-child)
  - `.legend` (dynamic): the rating colour-code strip, green = investment grade, amber to red = junk
  - `#boards section.card.board` (dynamic): 5 cards; face toggles `button.chip[data-bface="mispriced|moves|edge|tape|size"][data-bid="mva|better|mva_eu|downgrades|upgrades|distressed|fallen|rising|movers_dn|movers_up|biggest"]`
  - `.att .chip.lnk` (dynamic, in section.verdict): the "Attention" names, `data-go="#issuer=<T>"`
  - `#homesec` + `input[data-f="listed"]` + `.chip[data-f="mkt"][data-v="us|eu|row"]` (dynamic): the filter bar
- **what it measures**: How nervous the corporate-bond market is today. It reads the extra yield companies pay over government bonds (the spread), how many companies were recently upgraded or downgraded, and which companies bond buyers price differently from the rating agencies. One verdict, twelve gauges, five shortlists.
- **key figures**:
  - HY median g-spread: the extra yearly interest junk-rated companies pay over US Treasuries, in basis points (1 bp = 0.01%); verdict bands under 300 tight, under 450 normal, under 700 wide, above stressed.
  - IG median g-spread: the same for safe (investment-grade) companies; under about 90 bp calm, over 200 bp means even safe credit is being repriced.
  - US 10Y (with 2Y, 30Y): what the government pays to borrow; when it rises, existing bond prices fall whatever any company does.
  - HYG vs LQD (and TLT): live junk-bond and safe-bond funds; HYG falling while LQD and TLT hold is credit stress, all three falling is only rates.
  - MOVE: the bond market's VIX; under 80 calm, 100-130 unsettled, over 150 disorder.
  - Downgrades 30d / Upgrades 30d: rating cuts and raises in a month; agencies cut fast and raise slowly, so watch the ratio.
  - Distressed issuers: companies with a bond at 1,000 bp or more over Treasuries or yielding 10% or more; zero is a valid reading.
  - Gap (▼n / ▲n) in the boards: notches the market prices a company harsher (▼) or kinder (▲) than its official rating.
- **how to use it in 3 moves**:
  1. Read the two pills and the headline: mood (state) and direction (trend) before any number.
  2. Compare the gauges: HY vs IG spread, then HYG vs LQD and TLT to decide whether a move is credit or just interest rates.
  3. Open a shortlist (Mispriced > Market harsher), then click a row or an Attention name to land on its Issuer page.
- **beginner takeaway**: A bond is a loan to a company. The extra interest it pays over a government loan is the market's price for risk; when that price is low investors feel safe, and when it jumps trouble is usually near.
- **traps**:
  - Spreads are medians of single bonds, not an official index, so they run tighter than published index numbers.
  - "Listed only" is ON by default (LS bonds-listed) and sector/market filters persist (LS bonds-sector-home): the viewer's counts may differ from the script.
  - Prints are FINRA/TRACE about 4 hours delayed, European quotes 15 minutes; the "as of" date can be 1-3 days old.
  - Attention names are family keys, not tickers (FB = Meta, CHTR/WARNER = a split-off family).
  - A one-day bond move is mostly noise; "0 distressed issuers" is a normal reading, so never script a non-zero count.
  - tip_cards.js folds the verdict h1 into a lead plus "N more" bullets, so spotlight `section.verdict`, not the h1 text.
  - Face-chip counts change with the Listed / sector / market filters.

## bonds-issuer
- **id**: bonds-issuer
- **route**: `#issuer=<T>` (e.g. `#issuer=ORCL`) opens Overview; `&sec=peers` or `&sec=bonds` deep-links a section. Nav: `#nav button[data-tab="issuer"]` re-opens the last issuer (with its remembered section) or shows a "Pick an issuer" card. Search: focus `#q` (key "/"), type, click `#sr button[data-t]`; any `tr[data-t]` row or `.chip.lnk[data-go]` also lands here. Tour link: `/bonds/?tour=bonds-issuer#issuer=ORCL`.
- **anchors**:
  - `#q` + `#sr` (static; the result buttons `#sr.open button[data-t]` are dynamic)
  - `section.card.ihead` (dynamic, in #main): name, `.tk.big` family key, sector, bond count, face, `.subs` sub-issuer chips
  - `section.card.strip` (dynamic): the stock strip, `.m` metrics (1D to 1Y, Mkt cap) and the 52-week `.range` bar
  - `.isec button[data-isec="overview|peers|bonds"]` (dynamic): the section toggle
  - `.agencies` (dynamic, Overview): five rating boxes (S&P, Moody's, Fitch, Official, Market-implied) made of `.rc` chips; below it `#stepbox` (rating-history chart) and `#actlist`
  - `#histbox` (Bond vs stock) and `#curvebox` (issuer curve scatter) (dynamic, Overview)
  - `#peers` (dynamic, Peers): chips `#pctl .chip[data-f="face"][data-v="credit|perf|fund"]` and `.chip[data-f="peers"][data-v="industry|sector|rating"]`, one-line `#pverdict`, `#ptable .wrap[data-tbl="peers"]` with row classes `self` and `med`
  - `#ibonds .wrap[data-tbl="ibonds"]` + `#bcnt` (dynamic, Bonds section)
- **what it measures**: One company's debt laid next to its share price. It shows what the three rating agencies say, what bond traders actually charge (the spread), how that compares with rival companies, and every bond the company has issued, so you can see whether the market agrees with the official rating.
- **key figures**:
  - Official rating: the harshest of S&P, Moody's and Fitch; the one index funds must obey.
  - Market-implied rating and Gap: the rating today's spread would earn; ▼2 means the market prices the company two notches harsher than the agencies.
  - Spread (weighted g-spread, bp): extra yield over government bonds, averaged by bond size.
  - Δ med and Δ 10y: spread minus the peer median; Δ 10y compares the same ~10-year point so bond length cannot distort it.
  - Dur and DTS: how far prices move for a 1-point rise in yields, and for a proportional widening of spreads (duration x spread).
  - Debt $B and Bonds: how much the company owes and across how many bonds.
  - Rating history steps: one line per agency; read the shape (staircase down vs slow climb), not the level.
  - Issuer curve: each dot a bond, yield against years to maturity; the dashed line is what same-rated peers pay.
- **how to use it in 3 moves**:
  1. Search a company (press /), stay on Overview, read the five rating boxes and the Gap sentence.
  2. Confirm direction: rating-history steps (cut fast, raise slowly) and Bond vs stock (credit often moves before equity; read spread, not price).
  3. Click Peers: choose Industry / Sector / Same rating, read the verdict line and Δ 10y against the median row; finish in Bonds to find the exact bond.
- **beginner takeaway**: A rating is the agencies' opinion; the spread is the market's vote. When they disagree, check whether rivals disagree too before believing the market.
- **traps**:
  - Section memory: LS bonds-isec makes `#tab=issuer` reopen the last section; set `&sec=` or click `[data-isec]` first so the script is deterministic.
  - bonds.json (9.8 MB) loads on first need: `#curvebox` and `#ibonds` show "loading bonds.json" before the chart/table exist; wait for `svg` / `.wrap[data-tbl="ibonds"]`.
  - Unlisted families show "unlisted / not matched" in the strip; Bond vs stock says "history seeding" for issuers missing from hist/_index.json (727 tickers; at build NFLX, SBUX, COST, TGT, MU, AMD, UBRT, ABNB were missing).
  - Moody's trail is one dated point (history starts 2026-09); S&P and Fitch trails are deeper.
  - Peers need at least 3 unsecured priced bonds and $1B of debt; "Similar size only" is on by default; same-company twin stacks (BCS and BARC.L) are counted once.
  - Family key is not the ticker (Meta = FB, Alphabet = GOOG, Uber = UBRT): join on `stock.sym`.
  - One wide dot on the curve is usually a stale quote; negative spreads are tender offers.
  - ▼ = market harsher is the opposite of what beginners guess; say it in words.

## bonds-ratings
- **id**: bonds-ratings
- **route**: `#tab=ratings`. Nav: click `#nav button[data-tab="ratings"]` -> renderRatings(). Tour link: `/bonds/?tour=bonds-ratings#tab=ratings`.
- **anchors**:
  - `#ratbars` (dynamic, in #main): the monthly up/down bars, 36 months; caption `#rattitle`
  - `.chip[data-f="win"][data-v="30d|90d|1y|5y"]` (dynamic): time window, default 90d
  - `.chip[data-f="dir"][data-v="all|down|up"]` (dynamic): direction
  - `.chip[data-f="ag"][data-v="all|snp|moodys|fitch"]` (dynamic): agency; it re-cuts the bars as well
  - `input[data-f="cross"]` (dynamic): "Crossings only" (fallen angels and rising stars)
  - `#ratcount` (dynamic): "N actions since <date>"
  - `#rattbl .wrap[data-tbl="ratings"]` (dynamic): the table; headers `th[data-k="date|issuer|to|agency|notches|flags|gs_w|st_chg"]`
  - `#ratsec` (dynamic): sector select, rebuilt once actions.json has loaded
- **what it measures**: Every credit-rating change by S&P, Moody's and Fitch over 36 months, one row per company, agency and move. Bars count upgrades above the line and downgrades below it; the table names who moved, from what to what, and whether they crossed the line between safe (investment grade) and risky (junk).
- **key figures**:
  - Monthly bars: up and down counts per month; the solid base of a bar is the part that crossed the investment-grade line.
  - From → To: the rating before and after in the agency's own letters (Baa2 = BBB).
  - Notches: size of the move; one notch = BBB to BBB-; negative = downgrade.
  - Flags: Fallen angel (safe to junk), Rising star (junk to safe), Default.
  - Agency: who moved; S&P from the bond's rating trail, Moody's and Fitch from the issuer's bond page.
  - Official now / Implied / Spread: where the company stands today compared with the move.
  - Stock 1D / 1M / 1Y: did the share price already react.
  - Rating ladder (About guide): AAA to BBB- investment grade; BB+ and below high yield (junk); CCC and below distressed; D default.
- **how to use it in 3 moves**:
  1. Read the bars: are cuts outnumbering raises lately? Flip the agency chip to see each agency's pattern.
  2. Narrow the table: pick a window (30d to 5y), Downgrades or Upgrades, tick Crossings only.
  3. Click a row to open the company; compare its new rating with Implied and Spread to see whether the market moved first.
- **beginner takeaway**: Agencies cut fast and raise slowly; the rare events that matter most are companies crossing the investment-grade line, because big funds are forced to buy or sell.
- **traps**:
  - Dates are those of the rating trail on that bond, not the agency press release.
  - Moody's history only accumulates from 2026-09 (one dated point per issuer), so Moody's rows are sparse; S&P and Fitch go back years.
  - Rows are actions, not companies: one company can appear three times, once per agency.
  - "Listed only" (default on) hides unlisted issuers; the sector filter is remembered (LS bonds-sector-ratings).
  - Bars follow the agency chip but not the window, direction or sector filters.
  - First paint shows "loading actions.json" in `#ratbars` and `#rattbl`; wait for `.wrap[data-tbl="ratings"]`.
  - The current month is partial, so its bar is short.

## bonds-universe
- **id**: bonds-universe
- **route**: `#tab=universe`. Nav: click `#nav button[data-tab="universe"]` -> renderUniverse(). Tour link: `/bonds/?tour=bonds-universe#tab=universe`.
- **anchors**:
  - `input[data-f="q"]` (dynamic, in #main): ticker / issuer / sub-issuer search
  - `.chip[data-f="bucket"][data-v=""|ig|hy|nr|bbb|split]` (dynamic): rating-band chips, All ratings / IG / HY / NR / BBB only / Split
  - `.chip[data-f="mkt"][data-v=""|US|EU]` (dynamic): market chips
  - `#unisec` (dynamic): sector select
  - `input[data-f="minDebt"]`, `input[data-f="harsh"]`, `input[data-f="dist"]`, `input[data-f="gov"]` (dynamic): min debt $B, "market harsher by >= N notches", Distressed only, Include agency / government
  - `#ucount` (dynamic): "N families (listed) · sector · M with European listings"
  - `#utbl .wrap[data-tbl="universe"]` (dynamic): the table; `th[data-k="gap"|"gs_w"|"out"|"dts_w"]`; band tags `th.gate-id|rate|spr|size|eq`
  - `.cfilter` (dynamic, the ▾ in each header) opens `#colmenu` (dynamic popover in body)
- **what it measures**: The screener of every borrower: about 2,900 issuer families (all of one company's bonds grouped into one row), US and European. Filter by rating band, sector, market and size, then sort by how far the market's view differs from the agencies', or by spread, to build a shortlist.
- **key figures**:
  - Ticker / Issuer: the family key and name; one row per company, not per bond.
  - Sector, Mkt cap: what the company does and the size of its shares.
  - S&P, Moody's, Fitch, Implied: the three official ratings and the market-implied one, as colour chips.
  - Gap: official minus implied in notches (▼ market harsher, ▲ kinder).
  - Spread, 10y: weighted g-spread, and the spread of the bond nearest 10 years, in bp.
  - Dur, DTS, DV01 $/bp: price sensitivity to rates, to spread, and the dollar swing per 1 bp.
  - Debt $B, Bonds: total owed and number of bonds.
  - Distressed $, Last action: face value of bonds in distress; the latest rating change.
- **how to use it in 3 moves**:
  1. Pick a band: IG, HY, or "BBB only" (the cliff edge above junk), plus a market chip.
  2. Add a size or mood filter: min debt $B, "market harsher by >= 2 notches", Distressed only.
  3. Sort a header (Gap or Spread; click twice to reverse), use the ▾ funnel for column filters, click a row for the Issuer page.
- **beginner takeaway**: A screener turns 2,900 borrowers into a shortlist: filter for what you care about, sort by how much the market disagrees with the label, then open the few that stand out.
- **traps**:
  - Government and agency borrowers stay hidden until "Include agency / government" is ticked; "Listed only" is on by default and persisted.
  - The table is fitted to the window height (it scrolls inside its box) and paged at 150 rows with `button.more[data-more="universe"]`.
  - First click on a number header sorts high to low, a second click reverses; column filters are session-only.
  - Family keys with a slash (GE/ELECTRIC) are split-off families; two keys can share one stock.
  - European-only families show "-" under Traded (exchange quotes carry no volume); the Mkt column reads US / EU / US+EU.
  - The sector choice is remembered per tab (LS bonds-sector-universe).

## bonds-bonds
- **id**: bonds-bonds
- **route**: `#tab=bonds`. Nav: click `#nav button[data-tab="bonds"]` -> renderBonds(). Tour link: `/bonds/?tour=bonds-bonds#tab=bonds`.
- **anchors**:
  - `.chip[data-f="kind"][data-v="corporate"|"government"|""]` (dynamic, in #main): the pool; Corporate is the default
  - `.chip[data-f="bucket"][data-v=""|ig|hy|bbb|bb|b|ccc|nr]` (dynamic): rating band
  - `input[data-f="yMin"]`, `input[data-f="yMax"]`, `input[data-f="minGs"]`, `input[data-f="maxPx"]`, `input[data-f="minVol"]` (dynamic): maturity range in years, min spread bp, max price, min traded $M
  - `input[data-f="dist"]`, `input[data-f="exSec"]` (dynamic): Distressed only, Exclude secured
  - `#bcount` (dynamic): "N US + M European bonds · of 22,000"
  - `#btbl .wrap[data-tbl="bonds"]` (dynamic; exists only after the 9.8 MB bonds.json has parsed)
  - `th.gate-id|term|spr|risk|size|rate` (dynamic): the six column bands BOND · TERMS · PRICE · RISK · SIZE · RATING; sortable `th[data-k="gs"|"ytw"|"dur"|"vol"]`
  - `button.more[data-more="bonds"]` (dynamic): "show 300 more"
- **what it measures**: The bond-by-bond screener: about 22,000 individual bonds with price, yield, spread over the matching government yield, duration, size, traded volume and ratings. Use it to hunt for one kind of bond, such as junk bonds maturing in 3-7 years paying 300 bp or more, instead of a whole company.
- **key figures**:
  - Price: percent of face value (100 = par); the last print, about 4 hours delayed.
  - YTW: yield-to-worst, the lowest yield you could earn at today's price once call dates are counted.
  - g-spread: YTW minus the government yield at the same maturity, in bp (≈ marks the dashboard's own arithmetic).
  - Yrs and Maturity: time until the bond is repaid.
  - Dur (with Mac, Cvx, DV01, DTS): how far the price moves when yields move; DTS measures credit-spread risk.
  - Outstanding $M and Traded $M: how big the bond is and how much traded in the session (liquidity).
  - S&P / Moody's / Fitch / Implied: the bond's ratings and the market-implied notch.
  - Flags: "distressed" and "secured" tags beside the name.
- **how to use it in 3 moves**:
  1. Choose the pool: Corporate or Government, US or Europe, and a rating chip such as HY.
  2. Set the numbers: maturity min-max, min spread bp, max price, min traded $M; tick Distressed only or Exclude secured.
  3. Sort by g-spread or by traded volume (the default), read the RISK block, click a row to open the Issuer.
- **beginner takeaway**: A bond's spread pays you for taking risk, its duration tells you how much the price swings when interest rates move, and its trading volume tells you whether you could actually sell it.
- **traps**:
  - bonds.json (9.8 MB) parses on first open; `#btbl` shows "loading bonds.json" first, so wait for `.wrap[data-tbl="bonds"]`.
  - The default pool is Corporate; government bonds appear only after switching the kind chip.
  - European rows have no traded volume ("-"); US prints are about 4 hours delayed and roughly two in five bonds last printed more than a day ago.
  - One wide-spread bond is usually a bad quote; negative spreads are tender offers; a low price on a long low-coupon bond is a rates effect, not distress.
  - Secured and pass-through paper (hollow dots, "secured" tag) is rated on collateral, not on the company.
  - Paged at 300 rows; the table height is fitted to the window and scrolls inside its box.

## bonds-curve
- **id**: bonds-curve
- **route**: `#tab=curve`. Nav: click `#nav button[data-tab="curve"]` -> renderCurve(). Tour link: `/bonds/?tour=bonds-curve#tab=curve`. The tab re-renders on a window resize (debounced 250 ms).
- **anchors**:
  - `#tsybox` (dynamic, in #main): the Treasury curve chart; its sibling card "Tenors" holds the yield and 1D-change table
  - `table.bench` (dynamic): government curves by currency (US, DE, GB, CH, SE, NO, DK, AU, CA at 2Y / 5Y / 10Y / 30Y)
  - `.etfs .etf` (dynamic): five fund cards, LQD, HYG, JNK, TLT, MOVE, each with 1D / 1W / 1M / YTD / 1Y
  - `.grid.g2 .card` (dynamic): the two top rows of cards
  - `.calsw .chip[data-f="cal"][data-v="us"|"eu"]` (dynamic): calibration set toggle, US or Europe
  - `#calbox table.cal` (dynamic): median g-spread by rating row and maturity bucket (1-3y, 3-7y, 7-15y, 15-30y, all); hovering a cell shows p25-p75
  - `#calnote` (dynamic): the one-line explanation of the table
  - `p.note.fx` (dynamic): "FX at build, USD per unit"
- **what it measures**: The price of borrowing at every length, and what each credit rating costs on top. The Treasury curve shows what the US government pays from 1 month to 30 years; the fund strip shows live bond-fund moves; the rating table shows the typical extra yield for each notch, the ruler behind every market-implied rating.
- **key figures**:
  - Treasury yield by tenor (1M to 30Y) and its 1D change in bp: the risk-free price of time.
  - Curve shape (2Y vs 10Y vs 30Y): short yields above long ones is "inverted", a classic warning sign.
  - Government curves by currency: the floor under euro, pound and Swiss-franc bonds.
  - LQD / HYG / JNK: live tape for safe and junk corporate bonds; TLT: long government bonds, pure rates; MOVE: rate-volatility gauge.
  - Calibration median g-spread (bp) and n: the typical extra yield for each rating in each maturity bucket, and how many bonds sit behind it.
  - FX at build: the exchange rates used to turn euro and pound bond sizes into dollars.
- **how to use it in 3 moves**:
  1. Read the curve: does it slope up (normal) or do short yields sit above long (inverted)? Note 2Y, 10Y and 30Y.
  2. Separate rates from credit: compare HYG and LQD with TLT in the fund strip.
  3. In "What each rating trades at today", read one rating row across the buckets (hover a cell for the range) and flip US / Europe.
- **beginner takeaway**: Interest rates are the floor; a company's rating decides how far above that floor it must pay. The rating table is the price list.
- **traps**:
  - Fund quotes are exchange prices (up to about 15 minutes delayed) while corporate bond prints are about 4 hours delayed; do not subtract one from the other.
  - LQD has long duration and falls when yields rise even if credit is fine; read it against TLT.
  - Calibration cells with a small n are noisy (n is printed under each median); the Europe set is calibrated inside Europe over each currency's own curve.
  - Some tenors are blank where no benchmark exists (for example 30Y for some currencies).
  - Hover text lives in `#tip` and is moved from title on first hover: never select by `[title]`.
  - Median g-spreads run tighter than published index spreads.

## nation-home
- **id**: nation-home
- **route**: `#home` (empty hash or `#` also lands here). Nav: click `#nav button[data-id="home"]` -> show("home") -> renderBlocks(). Tour link: `/nation/?tour=nation-home#home`.
- **anchors**:
  - `#freshBadge`, `#srcBadge` (static): "built <date>", "19 tabs · 354 sources"
  - `#countrySel` (static): Singapore / China
  - `#nav` (static; the 21 buttons are dynamic)
  - `.verdict` (dynamic): h1 "Singapore, read as a company" plus the one-paragraph budget, economy, currency, debt and people summary
  - `.kpis .kpi` (dynamic): 16 tiles; label `.k`, date `.asof`
  - `h2.sec` (dynamic): "The five questions this platform answers", "What the platform holds", "Named gaps"
  - `.grid.g3 .card .legend a[href="#pnl"]` etc. (dynamic): the five question cards link to the tabs
  - `.tw table[data-sortable]` (dynamic): "Tabs built" (coverage, sources, blocks, built) and "No official series exists" (the named gaps)
- **what it measures**: Singapore read as a company: one headline paragraph, sixteen vital signs (budget balance, revenue, investment returns, GDP, prices, jobs, currency, home and car costs, port volume, defence) and a map of the other tabs. It also lists what official sources do not publish; gaps are named, never filled.
- **key figures**:
  - Budget balance (FY): the year's surplus or deficit after investment returns are counted.
  - Revenue (FY): the money the government raises, mostly taxes.
  - Investment returns: income from past savings that the government may spend each year.
  - Debt that funds spending: borrowing actually used to pay for things (tiny next to gross debt).
  - GDP: the size of the economy for the year.
  - Inflation, Unemployment: how fast prices rise and how many people lack jobs.
  - Population: how many people live here, citizens and others.
  - COE Cat A: the price of a 10-year right to own a car, a vivid cost-of-living tile.
- **how to use it in 3 moves**:
  1. Read the headline paragraph: budget, economy, currency, debt, people.
  2. Scan the tiles and note each tile's date tag (FY estimate, calendar year, month, quarter).
  3. Click a link in a "five questions" card (for example P&L) to jump to the tab that answers it.
- **beginner takeaway**: A country keeps books like a company: money in, money out, savings, debts and plans. This site puts them side by side and shows the source of every number.
- **traps**:
  - Tiles mix date bases: FY (financial year from 1 April, FY2026 is a budget estimate), calendar year, month and quarter.
  - Home has no money-basis chips and its verdict text stays in nominal dollars.
  - tip_cards.js folds `.verdict > p` into a lead sentence, bullets and a "N more" `<details>` (classes `tcb-lead`, `tcb-pts`, `tcb-more`), so spotlight `.verdict`, not the paragraph.
  - The last refresh was PARTIAL (2026-10-06: 7 sources failed, 24 skipped), so tabs show different "built" times; never quote dates in captions.
  - "Debt that funds spending" is not gross government debt (see nation-books).
  - `#countrySel` swaps the whole shell to the China lane (different tab ids, no Population or Regions tab).

## nation-books
- **id**: nation-books
- **route**: `#pnl` then `#balance`. Nav: click `#nav button[data-id="pnl"]`, later `[data-id="balance"]` (or set location.hash). Tour link: `/nation/?tour=nation-books#pnl`.
- **anchors**:
  - `#nav button[data-id="pnl"]`, `#nav button[data-id="balance"]` (dynamic, built once per country)
  - `.basisbar .chip[data-basis="nominal|real|percap|realpc|pctgdp"]` (dynamic, first child of #main; on both tabs)
  - `.verdict` (dynamic): "Singapore Inc., FY…" on P&L, "The balance sheet, decoded" on Balance Sheet
  - `.kpis .kpi` (dynamic): 8 tiles per tab
  - `h2.sec` (dynamic): P&L Revenue · Expenditure · Fiscal position · The full statement · What the money is spent on; Balance Sheet Debt: what it is actually for · Reserves and the return on them · The full position
  - `.grid .card` found by its `h3` text (dynamic, text from the builder, years change): "Operating revenue by line", "What moved the balance, FY… → FY…" (waterfall), "NIRC dependency", "Debt by purpose", "Debt as a share of GDP"
  - `.chartbox svg` and `.legend` (dynamic): the chart inside a card; donut shares
  - `.tw table[data-sortable]` (dynamic): "Income statement, S$ million" (18 rows) and "Government debt outstanding, S$ million, end-year" (12 rows)
- **what it measures**: How the Singapore government earns, spends and owes. The P&L shows tax and other revenue against spending, the primary balance, and the investment returns that close the gap. The Balance Sheet shows total debt, why almost none of it funds spending, and the reserves behind it.
- **key figures**:
  - Operating revenue and Total expenditure (FY): what comes in and goes out in the year.
  - Primary balance: revenue minus spending before investment returns and top-ups; negative is normal here.
  - NIRC (Net Investment Returns Contribution): the slice of returns on the national reserves the government may spend, up to half the expected long-run real return.
  - Overall budget balance: the bottom line after returns, transfers and fund top-ups.
  - Gross government debt and % of GDP: the headline debt number.
  - Issued for spending vs issued for non-spending: only the first pays for things; the rest (CPF-linked Special SGS, bond-market building) is matched by assets.
  - Official foreign reserves: the published part of the national savings.
  - Revenue / GDP and Expenditure / GDP: the size of the state relative to the economy.
- **how to use it in 3 moves**:
  1. On P&L, follow revenue mix (donut), then expenditure by sector, then the "What moved the balance" waterfall.
  2. Find the structural fact: the NIRC dependency card shows how much spending power comes from past savings rather than this year's taxes.
  3. On Balance Sheet, compare the two lines in "Debt as a share of GDP" (total vs issued for spending only), then the reserves chart.
- **beginner takeaway**: Debt is not always borrowing to spend. Judge a country's books by what the debt is for and what it owns, not by the headline number.
- **traps**:
  - The financial year (FY) starts on 1 April and FY2026 is an estimate; Balance Sheet debt is calendar year-end.
  - Ratios differ by design: P&L uses MOF's published percentages on MOF's GDP estimate, Balance Sheet divides by SingStat's nominal GDP, so they do not tie exactly.
  - Basis chips restate money series, persist (LS sgnt-basis) and re-render the whole tab (spotlighted nodes are replaced); put "Nominal" back at the end of a story. Verdict text and some tiles stay nominal.
  - Primary balance below zero while the overall balance is above zero is not an error.
  - GIC and Temasek portfolio values are not published; the tab shows none. "Other revenue" is a residual so the stack ties out.
- **per-tab detail**
  ### P&L · `#pnl` · 17 blocks · basis chips yes
  - Sections: Revenue · Expenditure · Fiscal position · The full statement · What the money is spent on.
  - Tiles: Operating revenue, Total expenditure, Primary balance, NIRC, Overall budget balance, Revenue / GDP, Expenditure / GDP, Development spend.
  - Teach with: "Operating revenue by line" (stacked bar, 11 lines), "Revenue mix FY…" (donut), "Expenditure by sector" (4 official sectors), "Operating vs development expenditure", "Revenue, expenditure and the balance".
  - Also: "As a share of GDP", "What moved the balance" (waterfall, 7 items), "NIRC dependency" (line), the full "Income statement" table.
  - Gist: the budget written as an income statement; tax lines in, ministry spending out, investment returns and transfers close the gap.
  - Traps: ratios are MOF's own percentages; FY estimate; NIRC counts as a source of funds but is not "operating revenue".
  ### Balance Sheet · `#balance` · 12 blocks · basis chips yes
  - Sections: Debt: what it is actually for · Reserves and the return on them · The full position.
  - Tiles: Gross government debt, … as % of GDP, Issued for spending, Issued for non-spending, Special SGS (CPF), Official foreign reserves, NIRC to the budget, External debt.
  - Teach with: "Debt by purpose" (non-spending vs SINGA spending), "Debt by instrument" (7 instruments), "Debt as a share of GDP" (two lines), "Maturity profile".
  - Also: "Official foreign reserves, year-end", "Net Investment Returns Contribution to the budget", the "Government debt outstanding" table.
  - Gist: the Constitution bars borrowing to fund spending; debt exists to absorb CPF money, build a benchmark yield curve, and since 2021 fund long-lived infrastructure (SINGA).
  - Traps: ratios recomputed here; reserves are only the published slice; "External debt" is zero.

## nation-spending
- **id**: nation-spending
- **route**: `#ministries` then `#capex`. Nav: `#nav button[data-id="ministries"]`, `[data-id="capex"]`. Tour link: `/nation/?tour=nation-spending#ministries`.
- **anchors**:
  - `#nav button[data-id="ministries"]`, `#nav button[data-id="capex"]` (dynamic)
  - `.basisbar .chip[data-basis]` (dynamic; both tabs)
  - `.verdict` (dynamic): "Segment reporting, FY…" and "The capital budget, FY…"
  - `.kpis .kpi` (dynamic): 5 tiles on Ministries, 6 on Capex
  - `.rankbars .rb` (dynamic): the ranked ministry bars ("Ministry allocations, FY…", "Development expenditure by ministry, FY…")
  - `.grid .card` by `h3` text (dynamic): "Ministry spending over time", "Share of all ministry spending", "Capital intensity of the state", "Capitalised, and the depreciation not yet charged"
  - `.tw table[data-sortable]` (dynamic): "All ministries, FY…" with a `svg.spark` per row
  - `h2.sec` (dynamic): Who gets what · Twenty years of allocations · The segment table | Where the capital goes · Nationally significant infrastructure (SINGA) · The announced pipeline
- **what it measures**: Where the government's money goes. Ministries splits spending across the 17 ministries like a company's segment report, with growth over ten years. Capex isolates the capital budget (land, infrastructure, buildings) and the SINGA way of capitalising big long-life projects.
- **key figures**:
  - Total ministry spending (FY): the whole budget by ministry.
  - Largest ministry and its share: who gets the biggest slice (Defence at build).
  - Fastest grower (10y): the ministry whose spending compounds fastest, a signal of shifting priorities.
  - Development share: how much of spending is capital rather than running costs.
  - Development expenditure (Capex): the capital budget in dollars.
  - Share of all spending and % of GDP (Capex): how big capital spending is relative to everything else.
  - Largest capital ministry: who builds most (Transport at build).
  - SINGA capitalised: big projects recorded as assets now, depreciation charged later.
- **how to use it in 3 moves**:
  1. Ministries: read the ranked allocation bars, then compare Operating vs Development.
  2. Look at the 20-year share lines: reallocation between ministries is the clearest signal of national priorities.
  3. Capex: see who gets the capital budget, then the SINGA card to see the cost that is still to come.
- **beginner takeaway**: A budget shows priorities. Compare who gets the biggest slice today with how the slices have moved over twenty years.
- **traps**:
  - Ministry totals exclude special transfers and top-ups to endowment and trust funds, which belong to no ministry.
  - Ministry names change over time (MSE/MEWR, MCI/MDDI); the "Minister" column is empty in the data.
  - Capex excludes capital spending by statutory boards funded from their own balance sheets (HDB, PSA, LTA); "% of GDP" uses the latest published GDP year.
  - SINGA depreciation is nil because the assets are not yet in service; the cost still runs through future budgets.
  - "The announced pipeline" is a placeholder note ("Nothing is shown until an official announcement"): do not spotlight it.
- **per-tab detail**
  ### Ministries · `#ministries` · 10 blocks · basis chips yes
  - Sections: Who gets what · Twenty years of allocations · The segment table.
  - Tiles: Total ministry spending, Largest ministry, Fastest grower (10y), Development share, Ministries.
  - Teach with: "Ministry allocations, FY…" (rank), "Operating vs development, FY…" (stacked bar), "Ministry spending over time" (12 largest), "Share of all ministry spending" (8 lines).
  - Table: Ministry · Sector · Minister · FY S$m · % of spend · % of GDP · YoY · 10y CAGR · Dev share · FY05→ sparkline.
  - Gist: segment reporting, the way a company reports its divisions.
  - Traps: see story-level; text sort on header click.
  ### Capex · `#capex` · 11 blocks · basis chips yes
  - Sections: Where the capital goes · Nationally significant infrastructure (SINGA) · The announced pipeline.
  - Tiles: Development expenditure, Share of all spending, % of GDP, 10-year growth, Largest capital ministry, SINGA capitalised.
  - Teach with: "Development expenditure by ministry" (rank), "Capital budget over time", "Capital intensity of the state" (two % lines), "Capital spending by economic class".
  - Also: "Capitalised, and the depreciation not yet charged" (3 lines: in year, cumulative, depreciation).
  - Gist: capex is money spent on things that last; SINGA records them as assets and spreads the charge over their life.
  - Traps: the pipeline block is empty text; statutory-board capex excluded.

## nation-people
- **id**: nation-people
- **route**: `#population`, `#health`, `#education`, `#income`, `#housing` in that order. Nav: `#nav button[data-id="population"]` … `[data-id="housing"]`. Tour link: `/nation/?tour=nation-people#population`.
- **anchors**:
  - `#nav button[data-id="population"|"health"|"education"|"income"|"housing"]` (dynamic)
  - `.basisbar .chip[data-basis="realpc"]` (dynamic; on Health, Education, Income, Housing, NOT on Population)
  - `.verdict` (dynamic): one paragraph per tab, title carries the year
  - `.kpis .kpi` (dynamic): 15 / 12 / 8 / 8 / 8 tiles; Population has a second `.kpis` block (citizenship grants)
  - `h2.sec` (dynamic): the section order is listed per tab below
  - `.chartbox svg` (dynamic): line, stacked-bar and donut charts; `.legend` carries donut shares
  - `.rankbars .rb` (dynamic): Housing town rankings, Income expenditure by category
  - `.tw table[data-sortable]` + `button.showall` (dynamic): Housing tables (24 to 41 rows) collapse to 25
- **what it measures**: Who lives in Singapore and how they fare: how many people (citizens, permanent residents, non-residents), how long they live and what health costs, what schooling produces, what households earn and how unequal that is, and what homes cost.
- **key figures**:
  - Total fertility rate (Population): births per woman; 2.1 keeps a population steady and Singapore is far below.
  - Non-resident share (Population): people here on work, student or dependant passes; a policy lever that moves.
  - Life expectancy at birth (Health): how long a newborn can expect to live.
  - Government health spend (Health, use the "Real, per person" chip): true cost growth once inflation and population are removed.
  - Tertiary-qualified share, 25+ (Education): adults holding a diploma or degree.
  - Median household income and Gini after transfers (Income): typical monthly income, and inequality after taxes and transfers (0 equal, 1 one person has all).
  - HDB Resale Price Index (Housing): the public-flat price level as an index, not dollars.
  - Home ownership (Income): share of resident households that own their home.
- **how to use it in 3 moves**:
  1. Population: split the headline into citizens, permanent residents and non-residents, then read the ageing arithmetic (fertility vs replacement).
  2. Health and Education: compare what each costs with what it produces; click "Real, per person" to see the true growth of the cost.
  3. Income and Housing: compare Gini before and after transfers, then HDB vs private price indices and the three private regions.
- **beginner takeaway**: People are the country's real balance sheet: how many, how old, how healthy, how educated, how well paid and how housed.
- **traps**:
  - Mixed time bases: government spending is by financial year (FY), outcomes by calendar year.
  - Derived series are labelled as such on the page (net migration, spend per student, beds per 1,000): say "derived".
  - Basis chips persist and re-render the tab; Population has none.
  - HDB and URA price indices use different bases, so compare shape not level; HDB stock figures were last published for FY2021.
  - Gini "market income" and "after transfers" differ by design; deciles exclude employer CPF.
  - Citizenship and PR grants come in three region buckets only: nothing by country or ethnic group is published.
- **per-tab detail**
  ### Population · `#population` · 25 blocks · no basis chips
  - Sections: Citizens, residents, and everyone else · Who the non-residents are · Ageing, and the arithmetic behind it · Citizenship and permanent residence granted · Where they live.
  - Tiles: Total population, Citizens, Permanent residents, Non-residents, Density, Median age, Total fertility rate, Live births.
  - Teach with: "Population by residency status" (stacked bar), "Non-resident share of the population", "Non-residents by pass type" (donut), "Fertility and births" (replacement line 2.1).
  - Gist: one headline number hides three very different groups; births are below replacement, which is why the non-resident share exists.
  - Traps: "resident" = citizens + permanent residents; "Net migration" is derived; the Where they live section points to Regions and Map 3D.
  ### Health · `#health` · 19 blocks · basis chips yes
  - Sections: What it costs · What it buys · Why it is growing · The load on the system · The bill coming due.
  - Tiles: Operating expenditure, Development expenditure, Govt health spend per head, Life expectancy at birth, Further years at 65, Infant mortality, Doctors and Nurses per 10,000, Acute beds per 1,000, Acute admissions, Hypertension, Obese.
  - Teach with: "Government health expenditure" (switch to Real, per person), "Life expectancy", "Healthcare inflation vs headline", "Acute beds per 1,000 population".
  - Gist: health is the fastest-compounding budget line, and it buys one of the longest lives on earth.
  - Traps: total national health spending (public plus private) is not published as a series; risk-factor lines are sparse survey years.
  ### Education · `#education` · 19 blocks · basis chips yes
  - Sections: What it costs · What it produced · Cohort outcomes · Teachers and schools · After school.
  - Tiles: Education budget, Spend per primary pupil, Spend per university student, Total enrolment, Tertiary-qualified 25+, Mean years of schooling, Reach secondary school, Reach post-secondary.
  - Teach with: "Education expenditure", "Government spending per student, per year" (derived), "Highest qualification attained, 25 and over", "What happens to a primary-one cohort".
  - Gist: the budget barely grew per head in real terms, while the stock of qualifications turned over completely in a generation.
  - Traps: per-student spend is derived (not an MOE figure); spending is FY, enrolment calendar year.
  ### Income · `#income` · 19 blocks · basis chips yes
  - Sections: What households earn · The distribution · How they live · What they spend it on · What they own and owe.
  - Tiles: Median household income, Per household member, Gini market income, Gini after transfers, Top / bottom decile, Resident households, Home ownership, Average household size.
  - Teach with: "Median monthly household income", "Household income by decile", "Gini coefficient" (the gap between lines is what taxes and transfers do), "Resident households by dwelling type".
  - Gist: typical income, how far apart the top and bottom are, and what the state's transfers change.
  - Traps: employment income includes employer CPF; expenditure survey runs about every five years (2023); resident employed households only.
  ### Housing · `#housing` · 22 blocks · basis chips yes
  - Sections: Prices · The public housing stock, town by town · Government Land Sales · The resale market, town by town.
  - Tiles: HDB Resale Price Index, Private residential PPI, Core Central Region, Rest of Central Region, Outside Central Region, Private vacancy rate, HDB dwelling units, Households in HDB.
  - Teach with: "HDB Resale Price Index", "Non-landed prices by region" (CCR prime, RCR fringe, OCR suburbs), "Resale price by town" and "Price per m² by town" (rank bars).
  - Gist: two housing markets, public (about 8 in 10 households) and private; suburbs have run ahead of prime districts.
  - Traps: HDB and URA indices not comparable in level; GLS table and BTO price table are long lists; resale figures are built from published month-town-flat-type medians.

## nation-infra
- **id**: nation-infra
- **route**: `#transport`, `#portair`, then `#map`. Nav: `#nav button[data-id="transport"|"portair"|"map"]`. `#map` is special: show("map") dynamically imports map.js and calls initMap(#main), so it has no `.verdict` or `.kpis`. Tour link: `/nation/?tour=nation-infra#transport`.
- **anchors**:
  - `#nav button[data-id="transport"|"portair"|"map"]` (dynamic)
  - `.verdict` + `.kpis .kpi` (dynamic; Transport 8 tiles, Port & Air 8 tiles plus a 5-tile Changi block)
  - `.basisbar .chip[data-basis]` (dynamic; Transport only)
  - `.tw table[data-sortable]` (dynamic): "Rail pipeline" (38 rows), "Tuas Port phases", "Terminal consolidation", "Changi Terminal 5, as announced"
  - `#mMetric` (dynamic, Map): the Colour select, 11 options from regions.json
  - `#m3d` + `[data-layer="mrt"|"mrtfuture"|"stations"|"hdb3d"|"landuse"|"subzones"|"electoral"|"roadres"|"roads"|"buildings"]` (dynamic, Map): the 3D-extrude chip and the layer chips (mrt, mrtfuture and stations start on)
  - `#map` inside `.maprow` (dynamic, Map): the GL canvas host; `#mStat` badge reads "55 planning areas" once ready
  - `#mLegend`, `#mTitle`, `#mSel`, `#mRail` (dynamic, Map side cards): colour legend, title, clicked-area detail, rail-line legend
- **what it measures**: How the country moves and what is being built. Transport covers the car-ownership permit auction (COE), the vehicle fleet and the rail lines under construction. Port & Air covers container ships, ship fuel and Changi flights. Map 3D draws the island itself and colours it by any indicator.
- **key figures**:
  - COE Cat A: the auction price of a 10-year right to own a family car, before the car itself.
  - Vehicles on the road and Cars per household: how many vehicles, and how few cars per home.
  - Electric vehicles: how fast the fleet is changing.
  - Container throughput (m TEU): boxes moved through the port; a TEU is one 20-foot container.
  - Bunker sales (m tonnes): ship fuel sold, the port's second business.
  - Changi passengers and Cities served: how connected the airport is.
  - Rail pipeline: stations under construction or announced, by line.
  - Map legend (`#mLegend`): the number each planning area is painted by.
- **how to use it in 3 moves**:
  1. Transport: read the COE price chart, then "Quota, bids and successful bids" (price = demand over a fixed supply).
  2. Port & Air: the container-throughput and bunker lines, the Tuas consolidation tables, Changi passengers.
  3. Map 3D: pick a Colour metric, tick 3D extrude, toggle the rail and HDB-blocks layers, click an area and read Selected.
- **beginner takeaway**: Singapore earns as a hub for ships and planes and rations cars by auction; the map shows where all of it physically sits.
- **traps**:
  - COE is a licence to own a car for ten years, not the car; the quota is policy, the price is demand.
  - Port and Air numbers are calendar-year operator statistics; "largest bunkering port" is a dated official claim, not a rank series.
  - Map 3D needs WebGL, the unpkg libraries (maplibre-gl 4.7.1, deck.gl 9.0.35) and OneMap tiles; the style only finishes loading after a composited frame, so a hidden tab or a headless capture can stay blank. Wait for `#mStat` to leave "loading…".
  - The map is destroyed when you leave the tab and re-created by a theme or skin change; layer toggles are not remembered.
  - hdb_blocks (11 MB) and landuse (10 MB) load only on first toggle; wait for the chip to show `.on`.
  - Port & Air has no basis chips; on Transport COE prices can be deflated but not divided by population.
- **per-tab detail**
  ### Transport · `#transport` · 13 blocks · basis chips yes
  - Sections: The Certificate of Entitlement · The fleet · The rail network being built.
  - Tiles: COE Cat A, COE Cat B, COE Cat D motorcycle, COE Cat E open, Vehicles on the road, Private & company cars, Cars per household, Electric vehicles.
  - Teach with: "COE quota premium by category" (5 lines), "Quota, bids and successful bids", "Vehicle population by type", "Fleet mix" (donut), "Vehicle population by make" (rank, 20).
  - Also: "Cars per resident household" (derived), "Electric vehicle population", table "Rail pipeline" (Line · Stage · Station · Code · Target · Level · Status).
  - Gist: the right to own a car is auctioned twice a month against a fixed quota; the price clears wherever demand puts it.
  - Traps: cars per household is derived; the rail pipeline is also the dashed green layer on Map 3D.
  ### Port & Air · `#portair` · 16 blocks · no basis chips
  - Sections: The port · Tuas Port · Changi.
  - Tiles: Container throughput, Cargo throughput, Bunker sales, Vessel arrivals, Singapore Registry, Changi passengers, Aircraft movements, Airfreight; second block Airlines, Cities served, Countries / territories, Weekly scheduled flights, New city links.
  - Teach with: "Container throughput", "Cargo and bunker volumes", "Vessel arrivals", "Passenger movements", "Aircraft movements and airfreight".
  - Tables: "Tuas Port phases" (6), "Terminal consolidation" (4), "World standing, as officially claimed" (3), "Changi Terminal 5, as announced" (20).
  - Gist: the port and the airport are the economy's physical engine; Tuas gathers every container terminal onto one site.
  - Traps: MPA publishes no numeric world-rank series, only dated statements; the Changi network tiles are dated January 2025; only government-published T5 figures appear.
  ### Map 3D · `#map` · special module (map.js), no JSON blocks
  - Controls: `#mMetric` (Resident population, Population density, Population change 2015→2025, Aged 65 and over, Living in HDB / condominiums / landed, Land area, HDB resale price, per m², 5-year change), `#mElect` + `#mEYear` (constituency overlay), `#m3d`, ten `[data-layer]` chips.
  - Side cards: `#mTitle` / `#mNote` / `#mLegend` (planning areas), `#mETitle` / `#mENote` / `#mELegend` (constituencies), `#mRail`, `#mSel`, `#mFiles` ("Layers loaded").
  - Interaction: click an area to fill `#mSel`; with a metric chosen the 55 planning areas are coloured and extruded; the basemap is OneMap (SLA).
  - Gist: the island as data, painted and raised by any indicator, with rail, stations and 13,000+ HDB blocks on top.
  - Traps: external CDN scripts and tiles; GL context freed on leaving; the constituency overlay is boundary data, so keep captions neutral and skip election colouring in a beginner story.

## nation-money
- **id**: nation-money
- **route**: `#money` (label "MAS & Money") then `#economy`. Nav: `#nav button[data-id="money"]`, `[data-id="economy"]`. Tour link: `/nation/?tour=nation-money#money`.
- **anchors**:
  - `#nav button[data-id="money"]`, `#nav button[data-id="economy"]` (dynamic)
  - `.basisbar .chip[data-basis]` (dynamic; both tabs)
  - `.verdict` (dynamic): "Money and the currency, …" and "The economy, …"
  - `.kpis .kpi` (dynamic): 8 tiles per tab
  - `h2.sec` (dynamic): Money The currency · The curve · Bank lending · The household balance sheet · MAS monetary policy decisions · Central Provident Fund; Economy What the economy is made of · Prices · Jobs · Trade
  - `.grid .card` by `h3` text (dynamic): "SGD per unit of foreign currency, indexed to Jan-2005 = 100", "SGS yield curve", "10-year minus 2-year", "Assets, liabilities and net worth", "GDP by industry", "Two-way trade as a share of GDP"
  - `.chartbox svg` + `.legend` (dynamic): line, bar and donut charts
  - `.tw table[data-sortable]` + `button.showall` (dynamic): "Every MAS Monetary Policy Statement since 2001" (64 rows, collapsed to 25)
- **what it measures**: The money system and the economy it serves. MAS & Money covers the Singapore dollar, interest rates, bank lending, household assets and debt, and every central-bank policy statement since 2001. Economy covers how big the economy is, what it is made of, inflation, jobs and trade.
- **key figures**:
  - SGD per USD: how many Singapore dollars buy one US dollar; below 100 on the indexed chart means the Singapore dollar is stronger than in 2005.
  - 10-year SGS and SORA 3M: the long government yield and the short overnight benchmark.
  - 10Y − 2Y slope: below zero is an inverted curve, a classic warning.
  - Household debt / GDP: household borrowing relative to the economy (derived).
  - Nominal GDP: the size of the economy in that year's dollars.
  - CPI inflation vs MAS core: how fast prices rise, with and without housing and private transport.
  - Unemployment (overall vs resident): the jobless rate, higher for residents than for all workers.
  - Trade / GDP: exports plus imports relative to GDP (above 100% means an entrepot).
- **how to use it in 3 moves**:
  1. Money: read the currency chart (below 100 = stronger), then the yield curve today vs five years ago and the 10Y − 2Y slope.
  2. Household balance sheet: assets (mostly housing and CPF) against liabilities (mostly mortgages), then the policy-decision bars.
  3. Economy: GDP by industry shares, then trade as a share of GDP, then inflation and unemployment.
- **beginner takeaway**: Singapore steers its money through the exchange rate rather than an interest rate, and its economy is so open that trade is almost twice the size of GDP.
- **traps**:
  - MAS does not publish the S$NEER level or its band; the chart shows bilateral rates, not the index MAS targets.
  - The bank-lending table starts in July 2021 (re-based); the NPL ratio ends 2019; 26 policy statements are left unlabelled on purpose and shown as verbatim text.
  - Household debt / GDP and the curve slope are derived here and labelled so.
  - Industry charts use complete years only; the real GDP growth tile is a mean of quarterly rates and may be labelled "H1".
  - Basis chips restate money series (M3, loans) but not rates or indices; clicking re-renders the tab.
  - CPF is the retirement system, a mortgage-financing system and the biggest liability behind Special SGS: household and government balance sheets are one story seen from two ends.
- **per-tab detail**
  ### MAS & Money · `#money` · 24 blocks · basis chips yes
  - Sections: The currency · The curve · Bank lending · The household balance sheet · MAS monetary policy decisions · Central Provident Fund.
  - Tiles: SGD per USD, 10-year SGS, SORA 3M compounded, 10Y − 2Y slope, M3 money supply, Bank loans outstanding, Household net worth, Household debt / GDP.
  - Teach with: the Jan-2005 = 100 currency index (USD, EUR, GBP, JPY, MYR), "SGS yield curve" (Today vs Five years ago), "Benchmark yields and SORA", "10-year minus 2-year".
  - Also: "Business loans by industry", "Consumer loans mix", "Household assets" (donut), "Policy decisions by year" (tightening / neutral / easing), the 64-row statement table, CPF balance and flow lines.
  - Gist: policy is set on the exchange rate and announced as changes to the slope, width and centre of a hidden band.
  - Traps: S$NEER level not published; two money-supply vintages spliced at July 2021.
  ### Economy · `#economy` · 16 blocks · basis chips yes
  - Sections: What the economy is made of · Prices · Jobs · Trade.
  - Tiles: Nominal GDP, Real GDP growth, CPI inflation, MAS core inflation, Unemployment, Resident unemployment, Employed persons, Trade / GDP.
  - Teach with: "GDP by industry" (stacked bar), "Industry shares of GDP", "Output mix" (donut), "Real GDP growth", "Inflation" (CPI vs MAS core).
  - Also: "Unemployment rate", "Labour force and employment", "Merchandise trade", "Two-way trade as a share of GDP", "Current account balance".
  - Gist: the entrepot is the economy; wholesale and retail trade, manufacturing and finance are the largest industries.
  - Traps: real GDP growth is derived from the chained-volume level; goods-trade surplus is not the whole current account.

## nation-state
- **id**: nation-state
- **route**: `#defence` then `#politics` (they sit far apart in the nav: 15th and 7th). Nav: `#nav button[data-id="defence"]`, `[data-id="politics"]`. Tour link: `/nation/?tour=nation-state#defence`.
- **anchors**:
  - `#nav button[data-id="defence"]`, `#nav button[data-id="politics"]` (dynamic)
  - `.basisbar .chip[data-basis]` (dynamic; Defence only)
  - `.verdict` (dynamic): "Defence and security, FY…" and "Parliament and the vote, …"
  - `.kpis .kpi` (dynamic): Defence 8 tiles; Politics four `.kpis` blocks (31 tiles)
  - `h2.sec` (dynamic): Defence The defence budget · Order of battle, as officially stated · National Service · The home front; Politics has 10 sections (listed below)
  - `.grid .card` by `h3` text (dynamic): "Defence as a share", "Defence against the other big ministries", "National vote share", "From people to valid votes, 2025" (waterfall), "Who holds the vote" (donut)
  - `.tw table[data-sortable]` + `button.showall` (dynamic): "Publicly announced platforms and formations" (26), "2025 general election results" (32), "Members of Parliament" (107), "Statutory boards" (61)
  - `.chartbox svg` + `.legend` (dynamic)
- **what it measures**: How the state protects itself and how it is chosen and run. Defence shows the defence and home-affairs budgets, officially stated equipment, national service and civil-defence statistics. Politics shows twenty years of general elections, who can vote, the constituencies, MPs, town councils, statutory boards and crime.
- **key figures**:
  - Defence budget (FY): the largest single ministry allocation.
  - % of GDP and % of government spending: how heavy defence is for the economy and for the budget.
  - Home Affairs budget: the internal-security counterpart.
  - Quantity status (platform table): whether MINDEF has officially published a count at all.
  - National vote share and elected seats: how votes cast turn into seats won.
  - Turnout: share of registered electors who voted in contested constituencies.
  - GRC vs SMC: Group Representation Constituencies elect a team, Single Member Constituencies elect one MP.
  - "From people to valid votes": how the headline population narrows to the votes cast (citizens aged 21 and over only).
- **how to use it in 3 moves**:
  1. Defence: compare the defence line with the other big ministries and the "% of GDP" guideline, then scan "Quantity status" in the platform table.
  2. Politics: read vote share and seats across elections, then the 2025 results table (GRC or SMC, margin).
  3. Follow "Who can vote": people, citizens, electors, valid votes.
- **beginner takeaway**: A state pays for its protection and organises how it is run; both are published openly, except the few things officials choose not to publish, which the tabs say plainly.
- **traps**:
  - MINDEF publishes no force strength and few fleet quantities: the tab shows "Quantity status" and infers nothing, so captions must not fill the gaps.
  - Defence "% of GDP" is MINDEF's own ratio on its own GDP figure and will not tie to P&L or Balance Sheet.
  - Politics: keep captions neutral and descriptive, with no party advocacy. The section "Who lives there, and how it voted (ecological, derived)" gives place-level correlations, not how any person voted: leave it out of a beginner story.
  - "Elected seats" and "Seats in results file" differ because the Elections Department file has no rows for one 2025 GRC (the verdict says so); teach the GRC / SMC structure rather than comparing tallies.
  - "Crime and policing" includes sexual-offence series; in a teen-facing story use only the scams vs physical-crime totals.
  - Defence has basis chips, Politics has none; long tables collapse to 25 rows.
- **per-tab detail**
  ### Defence · `#defence` · 15 blocks · basis chips yes
  - Sections: The defence budget · Order of battle, as officially stated · National Service · The home front.
  - Tiles: Defence budget, % of GDP, % of government spending, 10-year growth, Development (capital) share, Home Affairs budget, SAF NS enlistment (annual average), Fire fatalities.
  - Teach with: "Defence expenditure" (operating vs development), "Defence as a share" (line), "Defence against the other big ministries", "Home Affairs expenditure".
  - Tables: "Publicly announced platforms and formations" (Service · Platform · Type · Qty · In service · Quantity status), "Home Team strength, as disclosed" (8 point-in-time disclosures).
  - Also: "Average annual NS enlistment, by uniformed service", "Fire occurrences", "Emergency medical service calls".
  - Gist: the biggest single line in the budget, kept near 3% of GDP, with unusual openness about what is not disclosed.
  - Traps: NS intake only as rounded multi-year averages; SAF and Home Team headcounts are never a series.
  ### Politics · `#politics` · 40 blocks · no basis chips
  - Sections: Twenty years of general elections · Every constituency, 2025 · Who can vote · Where the electorate was born · Who lives there, and how it voted (ecological, derived) · The people in it · The constituency register · Who runs the ground · The statutory boards · Crime and policing.
  - First tile block: PAP vote share, Elected seats, Seats in results file, Opposition seats, Turnout, GRCs, SMCs, Sitting MPs, Office-holders.
  - Story-safe subset: "Parliaments" table, "National vote share" and "Turnout" lines, "Who can vote" (waterfall + donuts), "Current constituencies", "Town councils" (19), "Statutory boards" (61, HDB builds flats, LTA runs transport).
  - Skip or caveat: the ecological scatter cards and "Where the electorate was born" (the page itself says no official data records how people born in any country vote).
  - Gist: how votes become seats, who may vote, and which bodies actually operate the country (boards, not ministries).
  - Traps: Walkovers cast no votes, so vote share and seat share move differently; the MP and office-holder tables are long lists.

## nation-future
- **id**: nation-future
- **route**: `#resilience`, `#targets`, then `#regions`. Nav: `#nav button[data-id="resilience"|"targets"|"regions"]`. Tour link: `/nation/?tour=nation-future#resilience`.
- **anchors**:
  - `#nav button[data-id="resilience"|"targets"|"regions"]` (dynamic)
  - `.basisbar .chip[data-basis]` (dynamic; Resilience only)
  - `.verdict` (dynamic): "What Singapore runs on", "Promised versus delivered", "Fifty-five Singapores"
  - `.kpis .kpi` (dynamic): Resilience 10, Targets 7, Regions 6 tiles
  - `.rankbars .rb` (dynamic): Regions' five rankings, Targets' "Latest actual as a share of the target", Resilience's "Export market concentration"
  - `.tw table[data-sortable]` (dynamic): "Official statements on dependency" (12), "National targets" (16), "Planning areas" (49)
  - `.grid .card` by `h3` text (dynamic): "Non-oil domestic exports by market", "Share of non-oil domestic exports", "Water sold by type"
  - `h2.sec` (dynamic): the section order is listed per tab below
- **what it measures**: What Singapore depends on and what it has promised. Resilience shows imported food, gas and water and how concentrated exports are. Targets scores 16 published national goals against their measured outcomes. Regions compares the 55 planning areas by people, density, age and home prices.
- **key figures**:
  - Food imported and Electricity from imported gas: official dependency statements (over 90% and about 95% at build).
  - NEWater supplied: recycled water as a share of water sold, the dependency Singapore engineered down.
  - Top-4 export markets and HHI: how concentrated exports are (Herfindahl index: 0 spread out, 1 a single market).
  - On Track / Behind / Met / Unknown (Targets): the scoreboard of promises.
  - Latest actual as a share of target: a progress bar per target (a ceiling target can exceed 100% and still be bad).
  - Planning areas, Most populous, Densest: the 55 areas and their extremes.
  - People per km² (Regions): density; 6 areas have no residents.
  - HDB resale price by area: the same numbers colour the 3D map.
- **how to use it in 3 moves**:
  1. Resilience: read the dependency statements, then exports by market (share lines).
  2. Targets: scan the scorecard (Target, Actual, Status), then the progress bars.
  3. Regions: sort the planning-area table by Density or HDB %, then open Map 3D to see it painted.
- **beginner takeaway**: Strengths and risks are the same facts: trade and imports make Singapore rich and exposed. The scorecard shows whether promises are kept, and the region table shows the island is 55 different places.
- **traps**:
  - Food and electricity dependencies are quoted official statements, not series; sea-level and coastal data was not fetched and the tab says so.
  - HHI is computed here, only over the markets SingStat lists separately.
  - Targets: a goal with no published number is left out; Actual can be text ("<10"); Status is the agency's own or "unknown"; for emissions and waste the target is a ceiling.
  - Regions densities use the Master Plan polygon area (differs from the Population tab); area populations exist only for census and mid-decade years.
  - "Local food production" mixes three units on one axis: read each line against itself.
  - Basis chips: Resilience yes, Targets and Regions no.
- **per-tab detail**
  ### Resilience · `#resilience` · 20 blocks · basis chips yes
  - Sections: The dependencies, as the government states them · Food · Energy · Water · Trade concentration · What this tab still cannot show.
  - Tiles: Food imported, Electricity from imported gas, NEWater supplied, Potable water sold, Two-way trade / GDP, Top-4 export markets, Export concentration (HHI), Electricity generated, Container throughput, Local food production value.
  - Teach with: table "Official statements on dependency" (Topic · Statement · Publisher · As at), "Water sold by type" (potable vs NEWater), "Share of non-oil domestic exports" (United States vs Mainland China), "Export market concentration" (rank).
  - Also: "Local food production", "Electricity generation and consumption", "Energy imports by type", "Two-way merchandise trade as a share of GDP".
  - Gist: the numbers that make Singapore rich are the same ones that make it exposed.
  - Traps: the last block is a note on what could not be fetched; do not promise coastal data.
  ### Targets · `#targets` · 9 blocks · no basis chips
  - Sections: The scorecard · The measured series behind the targets.
  - Tiles: Targets tracked, With a measured actual, Policy areas, On Track, Unknown, Behind, Met.
  - Teach with: table "National targets" (Area · Target · Agency · Target value · Unit · By · Actual · As of · Status · src), then "Latest actual as a share of the target" (rank).
  - Also: lines "Greenhouse gas emissions", "Electric vehicles", "NEWater".
  - Gist: national promises scored like an earnings result: target vs measured actual vs status.
  - Traps: two solar rows (original target met, revised target unknown); a "Status" of unknown is honest, not a gap in the page.
  ### Regions · `#regions` · 10 blocks · no basis chips
  - Sections: Population by planning area · Every area, side by side.
  - Tiles: Planning areas, Populated areas, Land area, Residents mapped, Most populous, Densest.
  - Teach with: rank cards "Residents, 2025", "People per km²", "Population change 2015 → 2025", "Share living in HDB flats", "HDB resale price by area, rolling 12 months".
  - Table: "Planning areas" (Area · Region · Constituency · Pop · km² · Density · Δ2015-2025 · 65+ % · HDB % · Condo % · Landed % · Resale S$ · S$/m²).
  - Gist: Singapore is 55 very different places, from new-town estates to military ground and the port.
  - Traps: six areas record no residents; the page links onward to Map 3D.

## Cross-cutting notes for the engine and story writers
- Insertion: neither site has a `.ctl-views` toolbar. Put `▶ Tour` in the header row (`header .hrow`, after `#skin-btn`); avoid `#nav` (Bonds rebuilds it on every route). A per-tab caret can live at the top of `#main`.
- Ready checks: Bonds = `#asofBadge` text is not "loading…" and `#main .loading` is gone; heavy tables wait for `.wrap[data-tbl="…"]`. Nation = `#main .verdict` exists (Map 3D: `#mStat` is not "loading…").
- Re-render hazards: Bonds `route()` empties `#main` and rebuilds `#nav` on every hash change; a resize re-renders Issuer, Ratings and Curve. Nation re-renders the open tab on theme cycle, skin change (`dash-skin-change`) and basis-chip click, so re-resolve spotlight targets after any of them. Every Bonds hashchange re-renders the page, so change the hash only inside a `route` step.
- Click hazards (Bonds): a ghost click on `tr[data-t]` or `.chip.lnk[data-go]` leaves the tab for the Issuer page by design. Titles are moved to `data-tip` on first hover, so never select by `[title]`.
- Persisted viewer state to reset or tolerate: Bonds LS bonds-listed, bonds-isec, bonds-sector-<tab>, bonds-theme, dash-skin; Nation LS sgnt-basis, sgnt-theme, dash-skin. Tables sort and filter in memory only.
- Text-match spotlights: Nation cards, tiles and sections carry no ids and Bonds KPI tiles carry none either; the engine needs a helper that finds `.card` by its `h3` text, `.kpi` by its `.k` label, `h2.sec` by text (or nth-child fallbacks).
- Placeholder sources (Bonds): home.json `kpis[].{label,value,delta}`, `state`, `trend`, `boards[id].rows`; issuers.json rows keyed by `t` with `official_l`, `implied_l`, `gap`, `gs_w`, `gs_10y`, `dur_w`, `dts_w`, `ytw_w`, `px_w`, `out`, `n`, `down_90`, `up_90`, `stock.{sym,close,chg,m1,y1,mcap}`; curve.json `treasury.US10Y.y`, `etfs["AMEX:HYG"].close`, `calibration["3-7y"][code].median`; actions.json `rows`, `monthly`.
- Placeholder sources (Nation): the tab JSON `blocks[type=kpis].items[].{label,value,unit,asof}` (home.json's top-level `kpis` array is empty), table rows in `blocks[type=table].rows`, ranks in `blocks[type=rank].items`.
- Cast (Bonds): every cast.json symbol has a bond family except TSLA, SPOT and PDD (RACE is EU-only, key RACE.MI). Key remaps: META = FB, GOOGL = GOOG, UBER = UBRT; join on `stock.sym`. At build, "market harsher" examples: ORCL ▼2, CRM ▼2, NVDA ▼2, FB ▼5; "market kinder": KO ▲3, PEP ▲3, HD ▲3, DIS ▲3. Bond-vs-stock history is missing for NFLX, SBUX, COST, TGT, MU, AMD, UBRT, ABNB (the card says "history seeding"). Pairs with history on both sides: KO/PEP, ORCL/CRM, AAPL/MSFT, NKE/HD, GOOGL/META (GOOG/FB), AMZN/WMT, plus F/GM and JPM/MS.
- Cast (Nation): there are no companies. Versus pairs from the page's own data: MINDEF vs MOH (Ministries), Tampines vs Bedok (Regions), HDB RPI vs private PPI (Housing), citizens vs non-residents (Population), COE Cat A vs Cat B (Transport), Singapore vs a peer (Peers tab), Singapore vs China (`#countrySel`).
- Not covered by a story id: Bonds About (the best plain-English source: `#tab=about&sec=guide` rating ladder, `#tab=about&sec=issuerguide` how to read an issuer page), Nation Peers (World Bank cross-country tables), the China lane (`#cn/<id>`; People, Ethnicity, Languages, Provinces replace Population and Regions).
- Not verified: no live-browser DOM check (read-only lane); `.tcb-*` classes appear only at runtime; `?tour=` surviving Nation's `history.replaceState` follows URL rules but was not run; WebGL map capture in headless Chrome untested; all figures are from the 2026-10-06..08 builds.
