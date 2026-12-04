# Cockpit screen inventory — the story writers' source (audited 2026-10-09; every anchor DOM-probed on http://localhost:8799, fresh profile, 1400×1000)
NAV: ⓪ Home → ① Macro → ② Markets (+ the injected `Competitor Analysis` button `.nav-item.cv-nav` right after Markets) → ③ Levels → ④ Pre-open Gaps → ⑤ Technicals ▾ (Moving Averages · Swing Scanner · Candlesticks · Chart Patterns · Volume Climax) → ⑥ Options ▾ (Options Scanner · Strategy Board · Open Interest) → ⑦ Model Hub → ★ Tracked ▾ (Paper Trades · Model Picks · IBD Calls) → ⇄ site switch. Header ids `#nav-grid` `#dash-switch` `#run-badge` `#theme-btn` `#skin-btn`. Dropdown items (`.nav-dd-menu`) are hidden until `.nav-dd-btn[data-default="Technicals|Options|Tracked"]` is opened — route by hash instead.
TAB IDS (hash): `home` · macro = `msectors`(`#macro`) `countries` `mbonds` `macro`(=Risk gauges) `fx` `commodities` `crypto` · `rotation`(Markets) · `highlow` · `gap` · `ma` `swing` `candles` `chartpat` `volume` · `options` `optstrat` `oi` · `mrm` · `paper` `picks`(+`opicks`) `ibd_summary`(+`ibd_bases` `ibd_breaks`) · `watchlist`(no nav button) · `models`(Option Pricer, reached from Hub M-009) · Company layer `#company=SYM`.
TOOLBAR `#controls` (web/index.html L170–265). Filters `.ctl-filters`: `#f-search` `#f-watchlist`(popover `#colmenu.wl-menu`) `#f-sector`(REGION picker on Markets/Picks, "All regions") `#f-gics`(scope chip) `#f-dir` `#f-status` `#f-stack` `#f-val`(Avg $ value gate, default ≥$50M/day) `#f-short`("✓ Shortlist") `#f-shortclear`.
TOOLBAR views `.ctl-views` (the ▶ Tour slot goes right after `#f-guide`): `#f-guide`(ⓘ Guide → `#metric-guide`) `#f-visuals`(▦ Visuals) `#f-rotlead`(▤ Leaderboard) `#face-group`>`#f-face-perf|fund|bonds|cap|val|scan` (+`#f-face-floor` ▣ Asset floor, injected by asset_floor.js) `#f-valmodel` `#f-ol-lens` `#picks-kind`>`#f-picks-stk|opt` `#f-picksview` `#f-paperwait` `#f-fxboard` `#view-table` `#view-chart`(✦ Briefing) `#more-tray`>`#f-cols` `#f-reset` + `#f-more`(⋯).
BELOW THE TOOLBAR: `#qchips`(RETIRED 2026-08-23 — an empty div everywhere except ▣ Asset floor; use `th[data-key=…] .cfilter` instead) · `#playbook`>`#pb-body`(★ Filter by / ⚠ No measured edge chips) `#scan-line`(count + as-of) `#mb-tab`(model pill) · `#tab-crumb` `#demo-warn` `#metric-guide`(Guide) `#custom-top`(boards, leaderboards, face bars) `#table-wrap`>`table.scanner` · `#chart-panel`>`#bf-switch` `#bf-body` `#chart-scatter`(`#chart-x` `#chart-y` `#chart-canvas` `#chart-hint`) `#chart-tip`. Header menu on click: `#colmenu`.
DATA → TAB: rotation.json=Markets base rows · fundamentals.json=▦ Fundamentals (+Macro grid/Countries) · valuation.json=◆ Capital · valuation_models.json=◇ Valuation Models · bonds_by_symbol.json=🏦 face + Macro▸Bonds · company_bonds.json+bonds_hist/=Company▸Bonds · spark.json=Company strip/relative-performance · fin/*.json shards+company_guidance.json=Company▸Financials · company_profiles.json=Company▸Business.
DATA → TAB: country_macro.json+world_cap.json+gdp.json=Macro▸Countries/Market×sector · macro.json=Risk-gauges board · fx.json=FX · commodities.json · crypto.json · macro_insights.json=Summary/Evidence pages of the 4 cross-asset faces + Home Backdrop · home.json+country_lens.json=Home · highlow.json=Levels · gap.json=Gaps · ma/swing/candles/chartpat/volume.json=⑤ Technicals.
DATA → TAB: options.json(+options_india.json, options_wings.json)=Options Scanner · options_strategies.json=Strategy Board · oi.json=Open Interest · models.json+option_lenses.json=Option Pricer · mrm_boot/mrm_hub/mrm_cards/mrm_models.json(+mrm_docs/)=Model Hub · picks.json=Model Picks · options_picks.json=Option picks · paper.json / paper.enc.json=Paper Trades · ibd.json=IBD Calls · watchlists.json=`#f-watchlist` picker · asset_floor.json=▣ Asset floor · dup_lines.json=de-dupe · run_status.json=`#run-badge`.
SECTION FIELDS: id · route · anchors · what it measures · key columns · 3 moves · beginner takeaway · traps · evidence note. `(dynamic: parent …)` = created at render time inside the named stable parent. Column keys are `th[data-key]` values on that screen. No live numbers are quoted except platform constants; the engine resolves figures at play time. Any column named under `key columns` can be spotlighted as `th[data-key="<key>"]` on the face/tab the section names (a data cell is `tr[data-sym="SYM"]` + its column position — prefer the header).

## CROSS-CUTTING FACTS (found while probing — they change how a story is built)
1. **Toolbar is hidden (`#controls{display:none}`) on:** Home, Macro ▸ Bonds, the Summary / Evidence / Stocks pages of Risk gauges · FX · Commodities · Crypto (their Board / Pairs pages show it), Model Hub, IBD Summary, any "engine not run" error board. The `.ctl-views` ▶ Tour slot does not exist there; those screens need another insertion point (Home rail, face bar `.mac-facebar`, `.h6-top`, `.ibd-faces`).
2. **`#qchips` is retired** (empty) — the old quick-filter chips are gone. Spotlight `th[data-key=…]` (header click opens `#colmenu`: Sort desc/asc, Then desc/asc, value filter) or the playbook chips `.pb-chip`.
3. **Default watchlist is time-aware** (`defaultWl()`): 11:00–19:00 SGT → `region:India`, else `index:S&P_500`; Markets (`rotation`) and the Strategy Board are exempt. During India hours Levels/MA/Swing/Candles/ChartPat/Volume/Options open on Indian names and `#oi` (US-only) opens with **0 rows**. Safe deep link: append `?wl=index%3AS%26P_500` (the `&` of S&P must be `%26`).
4. **The liquidity gate** `#f-val` defaults to ≥ $50M/day (`DEFAULT_VAL`) and hides roughly four of five Markets rows. `val=0` in the hash = "Avg $ value: any". Rows render 400 at a time ("400 shown — scroll for more"), so `tr[data-sym="X"]` exists only for rendered rows: deep-link with `search=`, `gics=` or `sector=` so the cast rows are on screen.
5. **Markets faces are one-of-N toggles persisted in localStorage** (`dash-rotfund` `dash-rotval`=Capital `dash-rotmodels`=Valuation `dash-rotbonds`; other tabs `dash-wlextra/wlfund/wlcap/wlval/wlscan`). On Markets, clicking the LIT face button returns to Performance — check `.active-btn` before clicking. `#f-face-scan` is hidden on Markets and `#f-face-bonds` is hidden everywhere except Markets.
6. **Hash grammar:** `#tab?search=&sector=&val=&wl=&gics=&sort=key.d|key.a` (unknown keys ignored; `sector` is the REGION on Markets) · `#macro[/sectors|countries|bonds|gauges|fx|commodities|crypto[/summary|board|pairs|stocks|evidence]]` · `#company=SYM[&sec=overview|financials|charts|peers|bonds][&face=perf|fund|cap|bonds|val][&peers=comp|co|ind|indm|secm|route|size]` · `#mrm[/home|outputs|scorecard|models|tools|decisions|compare|policy | /M-012/outputs|development|validation|calibration|versions|monitoring]`.
7. **A ticker (`a.sym`) or company-name (`td.name-cell`) click anywhere opens the Competitor Analysis**, not TradingView (company.js capture handler). A click on any other cell of a row toggles the ＋ shortlist mark (`tr.row-marked`); `#f-short` then shows only marked names.
8. **US options data is stale today:** options.json, options_strategies.json, oi.json, options_picks.json all have as_of 2026-09-15 (IB Gateway down) — `#scan-line` reads "… 17 sessions behind". Options stories must teach definitions and use placeholders, never "today's" claims.
9. **Playbook-strip quirks:** ◇ Valuation Models shows momentum keys `mom_sec accel rs_reg_1m` that are not columns there; ◆ Capital shows the raw key `cod_marg`; Gaps, Strategy Board, Bonds face, Paper, Picks have an EMPTY strip. Don't spotlight `#pb-body` on those; `#playbook` itself is always present. (`#pb-body` can report HIDDEN to a visibility test — it is `display:contents`; spotlight `#playbook` or `.pb-chip`.)
10. **Evidence vocabulary on screen:** `★ Filter by` (what to screen on) · `⚠ No measured edge` · chips `CONFIRMED −11.3pp` / `CANDIDATE +6.2pp` (Levels) · `INVERTED (OOS)` (pennant) · banners `⚑ NO MEASURED EDGE` / `⚑ NEVER RE-TESTED` / `DESCRIPTIVE ONLY — TESTED 2026-09-04 AND NOT PROVEN` · Home funnel tags `measured / descriptive / context / candidate` · insight tags `VALIDATED / PROVISIONAL`. Rating ladder in the Hub: FIT · LIMITED · NOT VALIDATED · NOT RELIABLE · NOT FIT.
11. **The ☆ star is a paper-trade action** (opens a simulated long at today's close; unstar closes it). My Watchlist as a tab was retired 2026-08-15 (route `#watchlist` still renders an empty shell). The paper book is private: the public site mirrors it encrypted/locked.
12. **Sector axis:** `sector` = GICS-11 on US/Asia, NSE buckets on India; the Macro grid and the `gics=` scope use GICS-11 (`sector_raw`). Names: Information Technology · Financials · Industrials · Communication Services · Consumer Discretionary · Health Care · Consumer Staples · Energy · Materials · Utilities · Real Estate.

---
## A. MARKETS (② — tab `rotation`, nav `.nav-item[data-tab="rotation"]`)

### markets
- **id:** markets (the tab as a whole)
- **route:** `#rotation`. Filters ride in the hash: `#rotation?sector=United%20States&gics=Consumer%20Staples&search=KO&val=0&sort=mom_score.d` (here `sector` = REGION, `gics` = sector band, `val=0` lifts the $ gate). Faces: click `#f-face-perf|fund|cap|val|bonds` → `setFace(key)`; fresh browsers open on Performance. A KO-and-PEP staples view: `#rotation?sector=United%20States&gics=Consumer%20Staples` (≈62 rows, both present).
- **anchors:**
  - `#f-sector` — region picker ("All regions", 22 markets); decides which market the leaderboard shows
  - `#f-val` — "Avg $ value" floor, default ≥ $50M/day: the liquidity gate (`#f-search` and `#f-watchlist` sit beside it)
  - `#face-group` — the face switch: `#f-face-perf` `#f-face-fund` `#f-face-cap` `#f-face-val` `#f-face-bonds` (+`#f-face-floor`); the lit one has `.active-btn`
  - `.rot-board` (dynamic: parent `#custom-top`) — the sector leaderboard; `#f-rotlead` hides/shows it, `#f-gics` (static chip, hidden until scoped) undoes a sector scope
  - `#playbook .pb-chip.pb-use` — the "★ Filter by" chips (click opens a column menu) · `#scan-line` — "N of 16.6k rows · x% of the markets' cap · as of date"
  - `#table-wrap table.scanner` — `th[data-key=…]` headers (click → `#colmenu`), `tr[data-sym="KO"]` rows (dynamic, only 400 rendered at a time)
  - `#f-guide` → `#metric-guide` (the ⓘ Guide panel) · `#view-chart` (✦ Briefing)
- **what it measures:** One table of every listed company the platform covers (~16.6k rows, 22 markets), grouped region → sector. Top-down: the leaderboard shows where money is rotating, the table ranks each company, and five faces re-cut the same rows through different lenses (momentum, business, price assumptions, valuation models, credit).
- **key columns:**
  - `symbol` (Symbol) — ticker; ☆ opens a paper trade; clicking the ticker or name opens the Competitor Analysis
  - `mcap` (Mkt Cap) — company size in US dollars, every market converted at the live rate
  - `ff_wt` (Wt %) — its share of its own market, float-adjusted (index-style weight) · `ff_wt_sec` (Wt % Sec) — share of its sector inside that market
  - `close` (Close) — last price in local currency · `avg_val20` (Avg $ Val) — average dollars traded per day over 20 sessions (what the gate filters on)
  - `days_to_earnings` (Earn (d)) — days to the next report ("~" = estimated by the platform)
- **3 moves:**
  1. Choose a market in `#f-sector`; read the `.rot-board` — green sectors are where money is flowing in.
  2. Click a sector row to scope the table (undo with `#f-gics` ✕), then click a `th[data-key=…]` header → `#colmenu` → "Sort desc".
  3. Click a company name to open its Competitor Analysis, or press `#f-face-fund` / `#f-face-cap` to see the same list through another lens.
- **beginner takeaway:** Markets is a map, not a verdict: it shows where to look (which market, sector, names); the faces then ask whether the business and the price deserve a closer look.
- **traps:** (1) The $50M/day default gate hides most rows (thin names such as most of Singapore and India's small caps) — say so before a viewer wonders where a stock went. (2) The leaderboard opens on India (the first market with data), not the US — set `#f-sector` first when the story is American.
- **evidence note:** Home tags ② Markets `descriptive`. The Performance strip reads "★ Filter by Mom Score · Mom Sec · Accel · RS Mkt" with no "⚠ No measured edge" chips and its ⓘ says "a DESCRIPTIVE momentum map, not a measured forward edge… take the actual entry from Highs & Lows (the one confirmed edge)".

### markets-performance
- **id:** markets-performance (face `perf`)
- **route:** `#rotation`, face button `#f-face-perf` → `setFace('perf')` (default; localStorage `dash-rotfund/rotval/rotmodels/rotbonds` all "0"). On Markets a click on a lit face returns to Performance, so this click is safe when already on it.
- **anchors:**
  - `#f-face-perf` — "▦ Performance" (lit = `.active-btn`)
  - `th[data-key="mom_score"]` — Mom Score (bar); header click opens the sort/filter menu `#colmenu`
  - `th[data-key="mom_sec"]` — Mom Sec (the same blend ranked inside its sector)
  - `th[data-key="rs_reg_1m"]` — RS Mkt (1-month return minus its market's median)
  - `th[data-key="accel"]` — Accel (RS 2W − RS 1M)
  - `#pb-body .pb-chip` — "★ Filter by Mom Score · Mom Sec · Accel · RS Mkt ⓘ"
  - `.rot-board` — leaderboard titled "SECTOR LEADERBOARD — <market>"
  - `tr[data-sym="KO"]` (dynamic) — one company row
- **what it measures:** What each stock has been doing: returns from 1 week to 1 year, how those compare with its own sector and its own market (relative strength), a 0–100 momentum rank, whether strength is speeding up, how far it sits from its 50-day average and 52-week high, daily movement size and liquidity.
- **key columns:**
  - `mom_score` (Mom Score) — 0–100 momentum rank within its own MARKET (100 = strongest in the region); `mom_bucket` (Mom Tier) is the same number as a word: leader ≥80, strong, neutral, weak, laggard
  - `mom_sec` (Mom Sec) — the same blend ranked inside its own SECTOR
  - `rs_sec_1m` (RS Sec) / `rs_reg_1m` (RS Mkt) — 1-month return minus its sector's / market's median, in points
  - `accel` (Accel) — RS 2W − RS 1M: positive = the last two weeks are stronger than the month
  - `r_1m` `r_3m` `r_6m` `r_1y` (1M/3M/6M/1Y) — % returns over 21/63/126/252 sessions
  - `from_52w_high` (vs High) — % below the 52-week high (0 = at the high) · `above50` (Trend) — ▲▲ above both its 50- and 200-day averages
- **3 moves:**
  1. Confirm `#f-face-perf` is lit, then click `th[data-key="mom_score"]` → "Sort desc": leaders float to the top.
  2. Read Mom Score beside Mom Sec: high market rank but low sector rank = carried by a hot sector, not leading its group.
  3. Check Accel (speeding up or cooling) and vs High, then click the ticker for the full picture.
- **beginner takeaway:** Performance is a rear-view mirror that ranks stocks against their neighbours — handy for finding names, not a promise about next week.
- **traps:** (1) Mom Score ranks within the stock's own market, Mom Sec within its sector — same blend, two yardsticks; say which one you mean. (2) Accel is a description (the last two weeks vs the month), not a forecast.
- **evidence note:** No measured edge is claimed. `#pb-body` shows only ★ chips (no ⚠ chips) and the ⓘ says no window "predicted the next 1–2 weeks when tested" and that raw momentum inputs were "flat/sign-flipping out-of-sample (edge-lab 2026-07-18)".

### markets-fundamentals
- **id:** markets-fundamentals (face `fund`)
- **route:** `#rotation`, click `#f-face-fund` → `setFace('fund')` (loads fundamentals.json on first use; `dash-rotfund`="1"). Deep-link example: `#rotation?sector=United%20States&gics=Consumer%20Staples` then click.
- **anchors:**
  - `#f-face-fund` — "▦ Fundamentals" (first click loads fundamentals.json)
  - `th[data-key="fdiv"]` — "Read" chips: Backed · Crowded · Setup · Neutral
  - `th[data-key="v_score"]` — V bar, 0–100 within sector (`q_score` and `g_score` sit beside it)
  - `th[data-key="fwd_pe"]` — Fwd P/E, shaded by percentile inside its sector
  - `th[data-key="surprise"]` — last quarter's earnings/revenue surprise
  - `#pb-body` — "★ Filter by Read · V · Surprise ⓘ ⚠ No measured edge Upside · Rating ⓘ"
  - `.rot-board` — "SECTOR FUNDAMENTALS — ALL MARKETS"
  - `#mb-tab` — model pill T-001
- **what it measures:** Whether there is a real business under the price: a one-word Read that crosses momentum with value and growth, three 0–100 scores against sector peers (Quality, Value, Growth), P/E, free-cash-flow yield, growth, margins, return on capital, debt and last quarter's surprise. Every cell is shaded by its percentile INSIDE its own sector.
- **key columns:**
  - `fdiv` (Read) — Backed (leading, not expensive, growth speeding up) · Crowded (leading but priciest decile, growth slowing) · Setup (quality and cheap, not moving yet) · Neutral
  - `q_score` `v_score` `g_score` (Q / V / G) — within-sector percentiles; V=100 means cheapest in its sector
  - `fcf_yield` (FCF Yld) — free cash flow ÷ market cap · `fwd_pe` (Fwd P/E) — price ÷ next year's expected earnings
  - `rev_g` (Rev G) — revenue growth, last 12 months vs a year earlier · `gross_margin` / `op_margin` — profit left per dollar of sales (before / after running costs)
  - `ret_val` (Return) — return on invested capital (return on equity for banks/REITs) · `surprise` (Surprise) — last quarter's beat/miss
- **3 moves:**
  1. Click `#f-face-fund`; scan `th[data-key="fdiv"]` for green Backed / red Crowded chips.
  2. Put two same-sector names side by side (e.g. KO and PEP via the staples deep link): compare Q·V·G bars and Fwd P/E — shading is sector-relative.
  3. Sort `v_score` desc (cheapest first), then check `surprise` and `rev_g` to see whether the cheap name is also improving.
- **beginner takeaway:** Fundamentals asks "is the business good, and is the price sensible for its sector?" — a company is only ever compared with its own industry.
- **traps:** (1) Upside (analyst price target) and Rating (consensus mark) carry "⚠ No measured edge" — sentiment colour, never teach them as signals. (2) P/E is blank for roughly a third of names (no positive earnings): blank is not cheap.
- **evidence note:** `#pb-body` quote: "★ Filter by Read · V · Surprise" and "⚠ No measured edge Upside · Rating". The ⓘ adds: the face is "a snapshot with no point-in-time history", so nothing on it "has been or can be validated against forward returns from this data source"; the Read tip says "Descriptive, like every other column here — no forward base rate is attached".

### markets-capital
- **id:** markets-capital (face `cap`)
- **route:** `#rotation`, click `#f-face-cap` → `setFace('cap')` (loads valuation.json; `dash-rotval`="1").
- **anchors:**
  - `#f-face-cap` — "◆ Capital" (first click loads valuation.json)
  - `th[data-key="vdict"]` — "Read" chips: Demanding · Terminal · Priced low · Burns capital · Credit
  - `th[data-key="roic_spread"]` — ROIC−WACC, the column to read first
  - `th[data-key="x_vs_now"]` — Re-rate (Exit × `implied_x` and EV/EBITDA `ev_ebitda_now` sit beside it)
  - `th[data-key="hurdle"]` — Hurdle (Req g `req_cagr` beside it)
  - `.dcflink` (dynamic: parent `#table-wrap`) — Exit × cells that open the Expectations panel `#dcfpanel` (growth slider)
  - `#pb-body` — "★ Filter by ROIC−WACC · Accruals · Re-rate ⓘ ⚠ No measured edge Perp g · cod_marg ⓘ"
  - `.rot-board` — "SECTOR CAPITAL METRICS — ALL MARKETS" · `#mb-tab` — M-002, T-002
- **what it measures:** What the price already assumes, and whether the business earns its cost of capital. First ROIC−WACC (what a dollar in the business earns minus what it costs); then a reverse DCF: the exit multiple and yearly growth today's price requires, the re-rating it counts on, and how far that growth must beat the company's own record.
- **key columns:**
  - `vdict` (Read) — Demanding · Terminal · Priced low · Burns capital · Credit (price-vs-ceiling read)
  - `roic_spread` (ROIC−WACC) — in points; below zero, growth destroys value
  - `implied_x` (Exit ×) vs `ev_ebitda_now` (EV/EBITDA) — the multiple the price needs in 7 years vs the multiple paid today; `x_vs_now` (Re-rate) is the gap
  - `req_cagr` (Req g) — yearly revenue growth the price needs for 7 years · `hurdle` (Hurdle) — Req g minus what the company actually delivered (positive = needs to accelerate)
  - `fdep` (FDep) — share of value carried by the 7-year forecast; low = rests on the terminal guess (⚠)
  - `accruals` (Accruals) — profit the cash-flow statement doesn't confirm (positive is the bad direction)
- **3 moves:**
  1. Click `#f-face-cap`; read ROIC−WACC first (sort `th[data-key="roic_spread"]`), before any price column.
  2. For a name with a positive spread, read Exit × against EV/EBITDA → Re-rate: how much re-rating is baked in.
  3. Read Req g vs Hurdle and glance at FDep before trusting any of it.
- **beginner takeaway:** Capital turns the question around: instead of "what is it worth?", it asks "what does today's price assume has to happen?" — and whether the company can even earn its keep.
- **traps:** (1) The reverse-DCF columns are blank when free cash flow isn't positive (about half the tape) — blank is "model undefined", not zero. (2) Nothing here is a fair value or target; the tooltips call these columns "DESCRIPTIVE ONLY".
- **evidence note:** Column tooltips quote "⚠ DESCRIPTIVE ONLY — TESTED 2026-09-04 AND NOT PROVEN" (624-cell grid, nothing cleared multiple-testing correction; prospective Route B reads out ~2026-11-22). Strip: "★ Filter by ROIC−WACC · Accruals · Re-rate" and "⚠ No measured edge Perp g · cod_marg" (the second prints as a raw key).

### markets-valuation
- **id:** markets-valuation (face `val`, "◇ Valuation Models")
- **route:** `#rotation`, click `#f-face-val` → `setFace('val')` (loads valuation_models.json; `dash-rotmodels`="1"). The lens dropdown `#f-valmodel` appears only while this face is on.
- **anchors:**
  - `#f-face-val` — "◇ Valuation Models" (first click loads valuation_models.json)
  - `#f-valmodel` (dynamic visibility: only while this face is on) — lens dropdown: Auto, D Dividend, E Earnings power, G Graham, B Book, F Floor, P Peers, C Cycle, K CAP
  - `th[data-key="vm_route_name"]` — Route (which kind of business; decides which model may speak)
  - `th[data-key="vm_vdict"]` — Read chips
  - `th[data-key="vm_implied"]` — Implied (its partner `vm_delivered` is the next column)
  - `th[data-key="vm_hurdle"]` — Hurdle (`vm_h_pct` H %ile beside it)
  - `.rot-board` — "SECTOR LENS READS — ALL MARKETS" · `#mb-tab` — model pill M-003
- **what it measures:** Capital's question — what does the price assume? — put through eight valuation models. Each reduces to three numbers: what the price IMPLIES, what the business has DELIVERED, and the HURDLE between them. Auto picks the model that fits each business type (banks on book, REITs on warranted book, utilities and staples on yield, industrials on the Capital DCF).
- **key columns:**
  - `vm_route_name` (Route) — what kind of business this is; decides which model may speak
  - `vm_vdict` (Read) — Demanding · Priced low · In line · Peak earnings · Trough · Turnaround bet · Below IC · Floor
  - `vm_lens_name` (Lens) — which of the 8 models this row is using
  - `vm_implied` (Implied) vs `vm_delivered` (Delivered) — same unit, e.g. dividend growth needed vs achieved
  - `vm_hurdle` (Hurdle) — implied minus delivered (positive = price needs MORE than delivered) · `vm_h_pct` (H %ile) — rank of that hurdle within its route
  - `vm_ctx` (Context) — the one or two numbers that make the pair legible
- **3 moves:**
  1. Click `#f-face-val`; leave `#f-valmodel` on Auto and read Route → Read first.
  2. Compare Implied with Delivered on one row, then sort `vm_hurdle` to see who asks for the most.
  3. Pick one lens in `#f-valmodel` to force it on every row and see what that model flatters or punishes.
- **beginner takeaway:** Different businesses need different yardsticks — a bank isn't valued like a software company — and each model here just asks what the price is counting on.
- **traps:** (1) The grey FV and Upside columns are context only — never shaded, never part of the Read; do not present them as targets. (2) Heat appears only where a lens passed its pre-registered test (t ≥ 2.2); plain cells are "context only", not missing.
- **evidence note:** Face tooltip: "Heat only where the model has measured edge (t≥2.2); grey means context only"; the lens dropdown counts edge routes per lens (e.g. "C Cycle · edge on 2 routes"). The strip shows leftover momentum keys (see cross-cutting #9); the ⓘ Guide lists the 8 models the data cannot build.

### markets-bonds
- **id:** markets-bonds (face `bonds`, "🏦 Bonds")
- **route:** `#rotation`, click `#f-face-bonds` → `setFace('bonds')` (Markets only; `dash-rotbonds`="1"). Source bonds_by_symbol.json.
- **anchors:**
  - `#f-face-bonds` — "🏦 Bonds" (Markets only; hidden on every other tab)
  - `th[data-key="bd_gap"]` — Gap in notches (▼ = market harsher than the agencies)
  - `th[data-key="bd_official_l"]` — Official rating (`bd_implied_l` Implied beside it)
  - `th[data-key="bd_gs_w"]` — Spread over government bonds, in basis points
  - `th[data-key="bd_out_dist"]` — Distressed face amount
  - `a.mrm-lnk` (dynamic: cells of `bd_t`) — "Bonds ↗", opens the issuer on Bonds & Credit
  - `.rot-board` — "BONDS BY SECTOR — ALL MARKETS · N bond families"
- **what it measures:** What the credit market says about the same company. Each issuer's bonds beside its stock: the agencies' rating versus the rating its bonds actually trade at, how many notches apart, the extra yield over government bonds, bond prices, debt outstanding and recent rating actions. Blank where a company has no priced bonds.
- **key columns:**
  - `bd_official_l` (Official) — the harshest agency rating (green investment grade, amber high yield, red CCC and below)
  - `bd_implied_l` (Implied) — the rating the bond market is pricing, from spreads
  - `bd_gap` (Gap) — Official minus Implied in notches; ▼ = market harsher than the agencies (where downgrades come from)
  - `bd_gs_w` (Spread) — extra yield over the matched government bond, in basis points (100 bp = 1%)
  - `bd_px_w` (Wtd px) / `bd_ytw_w` (YTW) — average bond price (% of par) / yield if held to the earliest call or maturity
  - `bd_out` (Debt) — face amount of priced bonds · `bd_last_date` (Last action) — latest upgrade/downgrade
- **3 moves:**
  1. Click `#f-face-bonds`; sort `th[data-key="bd_gap"]` ascending to put "market harsher than agencies" names first.
  2. Read Spread beside Wtd px: a low price with a modest spread is interest-rate effect; with a wide spread it is credit worry.
  3. Click "Bonds ↗" to open that issuer's full bond page on Bonds & Credit.
- **beginner takeaway:** Stock buyers and bond buyers look at the same company; when the bond market is gloomier than the rating agencies, that is worth noticing.
- **traps:** (1) Only ~1,700 of ~16,400 names have priced bonds — blanks are normal, not errors; Asian markets, Australia and Canada show only their USD/EUR paper. (2) Gap ▼ means "bonds trade worse than the label", not "will be downgraded".
- **evidence note:** No playbook strip (`#pb-body` empty) and no forward test is attached — descriptive. The face tooltip: "Blank where the company has no priced bonds. Markets only." Source: FINRA/TRACE (4-hour-delayed) and European venues.

### markets-scanners
- **id:** markets-scanners (face `scan`, "▦ Scanners") — NOT on Markets
- **route:** open any scanner or Tracked tab (best: `#highlow?wl=index%3AS%26P_500`), then click `#f-face-scan` → `setFace('scan')` (`dash-wlscan`="1"). On `#rotation` the button exists but is hidden (verified), so this story must route away from Markets. Valid hosts: ma · highlow · swing · volume · candles · chartpat · options · oi · gap · ibd_bases · ibd_breaks · paper · picks · opicks.
- **anchors:**
  - `#f-face-scan` — "▦ Scanners" (hidden on `#rotation`; visible on the scanner and Tracked tabs)
  - `#face-group` — on a host tab it also holds Performance / Fundamentals / Capital / Valuation
  - `th[data-key="m_ma"]` — MA under test (`m_dist_atr` beside it)
  - `th[data-key="m_setup"]` — today's swing setup
  - `th[data-key="m_vol_tier"]` — freshest volume climax (HVQ / HVY / HVE)
  - `th[data-key="m_iv_pctile"]` — IV %ile (`m_vrp`, `m_straddle_edge` beside it)
  - `th[data-key="m_gex"]` — dealer gamma regime (`m_oi_bias` beside it)
  - `#scan-line` — "N of M symbols (one row per name in ▦ Metrics…)"
- **what it measures:** What the OTHER scanners say about one name, in a single row: the moving average under test and the distance from it, the nearest prior high/low and how price approaches it, today's swing setup, the freshest volume-climax bar, and the options read (IV percentile, variance premium, straddle edge, dealer gamma, open-interest tilt).
- **key columns:**
  - `m_ma` / `m_dist_atr` (MA / MA Dist) — the moving average being tested and distance in ATRs (typical daily moves)
  - `m_level` (Level) — nearest 100d/250d/all-time high or low and how price is approaching it
  - `m_setup` (Setup) — swing pattern if any · `m_vol_tier` (Climax) — freshest record-volume bar (HVQ/HVY/HVE)
  - `m_iv_pctile` (IV %ile) — share of the past year options volatility spent below today
  - `m_vrp` (VRP) — implied minus realised volatility · `m_straddle_edge` (Str edge) — >1: options have under-priced this name's moves
  - `m_gex` (Gamma) — dealer hedging dampens (long_gamma) or amplifies (short_gamma) moves
- **3 moves:**
  1. Go to a scanner tab (e.g. Levels) and press `#f-face-scan`.
  2. Read one row across: trend context → level → setup → volume → options.
  3. Press `#f-face-scan` again to return to that tab's own columns.
- **beginner takeaway:** One row, every scanner's opinion about the same stock — a cross-check, not a count of votes to add up.
- **traps:** (1) Do not describe it as part of Markets — the tab simply has no such face (tooltip: "Markets has no such face"). (2) The mix of evidence is uneven: IV %ile has a measured edge, MA and volume reads do not — never sum them.
- **evidence note:** No strip of its own; the host tab's strip stays (on Levels: "★ Filter by Approach · Level · Break 10d … ⚠ No measured edge near_ma"). The IV %ile tip: "★ The strongest MEASURED signal in the options family: buying the bottom decile scored +2.57 vol points [+1.54, +4.50]"; the straddle-edge tip warns of a "measured −18% bias — read the ranking, not the level".

### markets-leaderboard
- **id:** markets-leaderboard (▤ Leaderboard, `#f-rotlead`)
- **route:** `#rotation` (the board is open by default; `#f-rotlead` hides/shows it, remembered in `dash-rotlead`). Pick the market first: `#rotation?sector=United%20States`. It re-cuts with the active face (Performance/Fundamentals/Capital/Valuation/Bonds boards have different columns).
- **anchors:**
  - `#f-rotlead` — "▤ Leaderboard" toggle (`.active-btn` while shown)
  - `table.rot-lead.sec-main` (dynamic: inside `.rot-board` in `#custom-top`) — the board
  - `th.rot-th[data-sort="med_1m"]` — sortable header (also `breadth50`, `rs_region_1m`, `leader`)
  - `tr[data-gsec="FMCG"]` (dynamic: one row per sector) — a click scopes the table below to that sector
  - `tr.rot-total` — the pinned "All sectors (market)" row
  - `[data-secagg="wt"]` / `[data-secagg="med"]` — "⚖ Weighted" / "≈ Typical"
  - `[data-cscope="filtered"]` / `[data-cscope="full"]` — Filtered / Full tape
  - `.seg-chip` — column-block chips (Sector · Size · Returns · Vs index · Breadth & leadership); `.rot-gclear` (dynamic, when scoped)
- **what it measures:** The sector ranking for the chosen market: each sector's size, weight, median returns, share of stocks above their 50-day average, how many are up vs down, how it compares with the market, and its best performer. Green = money rotating in. A sector row click scopes the table below to that sector.
- **key columns:**
  - `sector` (Sector) — GICS sector; link opens its index chart · `n` (#) — number of liquid companies
  - `med_1m` (1M) / `med_3m` (3M) / `med_ytd` (YTD) — the sector's median company return over the window
  - `idx_1m` (1M idx) — the real cap-weighted sector index, for reference
  - `breadth50` (Breadth 50d) — share of the sector above its 50-day average · `ad` (Adv/Dec) — names up vs down over a month
  - `rs_region_1m` (RS Mkt) — sector 1M minus the whole market's 1M · `leader` (Leader (1M)) — best 1-month name that clears the $ gate
- **3 moves:**
  1. Set `#f-sector` to a market and sort `th[data-sort="med_1m"]` (click the header).
  2. Flip `[data-secagg]` between ⚖ Weighted (big companies count more) and ≈ Typical (the middle company) to see whether a few giants carry the sector.
  3. Click a sector row: the table below shows only that sector (click again or the All sectors row to undo).
- **beginner takeaway:** Before picking a stock, find the neighbourhood where money is flowing: sectors are the neighbourhoods and breadth tells you whether the whole street is moving or only one house.
- **traps:** (1) The default market is India, not the US. (2) The two "idx" columns are real indexes and cannot be filtered; the rest re-cut with the table's gate and filters — if they disagree with the index, a few megacaps (or the gate) are the reason.
- **evidence note:** Descriptive — Home funnel tag ② `descriptive`. The legend says weighted returns use each name's cap "at the START of the window" to avoid look-ahead; no forward claim is made.

### markets-briefing
- **id:** markets-briefing (✦ Briefing, `#view-chart`)
- **route:** `#rotation`, click `#view-chart` (→ `state.view='chart'`; `#view-table` returns). Markets has NO tab-specific briefing (verified): `#bf-body` reads "This tab has no briefing of its own. Scatter is below." and `#bf-switch` holds a single "Scatter" pill.
- **anchors:**
  - `#view-chart` — "✦ Briefing" (`.active` when on; `#view-table` returns)
  - `#bf-switch` — a single "Scatter" pill (Markets has no briefing of its own)
  - `#bf-body` — the notice "This tab has no briefing of its own. Scatter is below."
  - `#chart-x` — X-axis select (default Accel) · `#chart-y` — Y-axis select (default Mom Score)
  - `#chart-canvas` — the scatter (hover = tooltip `#chart-tip`, click = TradingView)
  - `#chart-hint` — "N points · colored by sector · hover for details · click to open TradingView"
- **what it measures:** A scatter plot of the names currently in the table: pick any two numeric columns of the active face for the X and Y axes (default Accel × Mom Score on Performance). It shows how the list is shaped — clusters, outliers, leaders — rather than ranking it.
- **key columns:** (the axis options, same keys as the face's columns)
  - `accel` (Accel) × `mom_score` (Mom Score) — the default pair: speeding up vs how strong
  - `r_1m` `r_3m` — short vs medium return · `rs_reg_1m` (RS Mkt) — beating the market
  - `from_52w_high` (vs High) · `atr_pct` (ATR %) — near highs vs how jumpy
  - `mcap` (Mkt Cap) · `avg_val20` (Avg $ Val) — size and liquidity
- **3 moves:**
  1. Click `#view-chart`; read the one-line notice, then the dots (each is a company, coloured by sector).
  2. Change `#chart-x` / `#chart-y` (e.g. ATR % vs 3M return) to ask a new question.
  3. Hover a dot for name and values; click it to open TradingView in a new tab.
- **beginner takeaway:** A scatter lets your eyes find the odd ones out — the stock that is strong but calm, or jumpy but going nowhere — before you read a single number.
- **traps:** (1) Markets has no verdict briefing (other tabs do) — don't promise "setups worth acting on". (2) The dots are only the rows that pass the filters and the $50M/day gate; a dot click leaves the site for TradingView, not the Competitor Analysis.
- **evidence note:** None attached. Briefing views elsewhere rank only on playbook ★ columns ("where this project's own backtests found no measured edge, the card says so"); Markets simply has the scatter.

---
## B. COMPETITOR ANALYSIS (the Company view — layer `#company-view`, code web/company.js + company_compare.js + company_fin.js + company_charts.js)
Opened by: clicking any ticker (`a.sym`) or name (`td.name-cell`) on any table · the finder `.cv-find input` · the nav button `.nav-item.cv-nav` (reopens the last company) · a hash. Closed by `.cv-back` ("← Back") or Esc. The header strip (`#cv-ov`, `#cv-strip`) and the sub-tab bar `.cv-subnav` sit above every sub-tab; only the chosen pane `.cv-pane[data-cvpane=…]` is shown. A fresh page needs ~5–9 s before every card has painted ("Loading…" skeletons).

### company-overview
- **id:** company-overview
- **route:** `#company=KO` (same as `&sec=overview`, the default). Sub-tab button `.cv-subnav [data-cvsec="overview"]`; other companies by `#company=PEP`, the finder, or a ticker click.
- **anchors:**
  - `.cv-subnav [data-cvsec="overview"]` — the sub-tab bar (Overview · Financials · Charts · Peers · Bonds) inside `.cv-top`
  - `.cv-find input` — "⌕ find a company" box · `.cv-back` — "← Back"
  - `#cv-ov .cv-tiles` — the eight `.cv-tile`s under the company name (`.cv-tk` ticker, `.cv-tags` chips)
  - `#cv-strip` — returns strip with the `.cv-range` 52-week bar
  - `#cv-biz` — Business (what it does, products, competitor chips)
  - `#cv-verdict .cmp-card` — the four verdict cards; `.cmp-call` is the one-line call above them
  - `#cv-relperf` — 6-month price path rebased to 100 vs the peer median
  - `#cv-credit` — rating snapshot · `#cv-cav` — as-of dates and the peer rule
- **what it measures:** One company against its nearest rivals on a single page: who it is (size, weight, liquidity), how it has traded, what the business does, and a plain-English verdict that ranks it among up to 20 peers on performance, fundamentals, capital and credit — with a 6-month price path against the peer median and a snapshot of its bonds.
- **key columns:** (the eight tiles; same keys as the Markets table)
  - `mcap` (Mkt cap) · `ff_wt` (Wt % float) · `avg_val20` ($/day — 20-day average traded)
  - `fwd_pe` (Fwd P/E, with trailing in small type) · `roic_spread` (ROIC−WACC, with WACC)
  - `hurdle` (Hurdle — growth the price needs vs delivered) · `bd_official_l` / `bd_implied_l` (Official / Implied rating, "N notches above junk")
  - `days_to_earnings` (Next earnings) · strip: `r_1w` `r_1m` `r_3m` `r_6m` `ytd` `r_1y`
- **3 moves:**
  1. Read the eight tiles left to right: size, liquidity, price multiple, return on capital, what the price needs, credit, next report.
  2. In `#cv-verdict` read each card's rows: the company's value, the peer median (med) and its rank n/N (1 = best); the pill (Top third / Mid-pack…) sums the card.
  3. Scroll to `#cv-relperf` (is it beating its peers over six months?) and `#cv-credit`, then pick another sub-tab.
- **beginner takeaway:** The Overview answers "how does this company stack up against its rivals?" — size, trend, business model and a rank on the four things investors argue about.
- **traps:** (1) Ranks follow each row's own direction (lower is better for multiples, spreads, volatility) and the card pills are relative to THIS peer set, not an absolute grade. (2) The default peer set is "Competitors" (names whose daily moves track it), which can differ from its TradingView industry — the Peers tab says which cut is active.
- **evidence note:** Descriptive throughout. Footer `#cv-cav`: "Nothing on this page is a fair value or a price target." The Capital card is framed "price needs vs business delivered" and its columns are the "DESCRIPTIVE ONLY — TESTED … NOT PROVEN" ones from ◆ Capital.

### company-financials
- **id:** company-financials
- **route:** `#company=KO&sec=financials`; sub-tab button `.cv-subnav [data-cvsec="financials"]`. Data: one shard of `fin/` fetched on first open.
- **anchors:**
  - `.cv-subnav [data-cvsec="financials"]` — the sub-tab button
  - `.fin-verdict .fin-hl` — the one-line health read (`.fin-hl2` carries the numbers)
  - `.fin-kpis .fin-kpi` — six tiles, each with a sparkline
  - `.fin-ctl [data-finview="q"|"y"|"t"]` — Quarterly · Annual (default) · Trailing 12 months
  - `.fin-grid .fin-panel` — six charts (hover shows `.fin-tip`)
  - `.fin-tables .fin-stmt` — Income statement · Balance sheet · Cash flow; `.fin-latest` = latest quarter beside latest fiscal year
  - `.fin-guidestrip` — Outlook: company guidance vs what the Street expects
  - `[data-finusd]` (dynamic, non-USD reporters only) — reporting currency / USD toggle
- **what it measures:** The company's own statements over time, verdict first: a one-line health read, six headline tiles, six charts, the three statement tables for the latest quarter beside the latest fiscal year, and an Outlook strip with what the company guided next to what the Street expects.
- **key columns:** (tile and series names — not table columns)
  - Revenue growth (`rev`) — year on year, with 3-year CAGR · EPS growth (`eps`) — earnings per share growth
  - Net margin (`nm`) — profit per dollar of sales, with gross and EBITDA margins
  - Free cash flow (`fcf`) — cash left after capex; FCF margin and "× net income" (cash conversion)
  - Net debt / net cash (`debt`) with ND/EBITDA and current ratio · Shareholder returns (`dps`, buybacks)
  - Balance-sheet bars: assets vs liabilities and equity (`.fin-stack`)
- **3 moves:**
  1. Read `.fin-hl` — the sentence is rule-based (growth, margins, cash-backing, debt).
  2. Click `[data-finview="q"]` (Quarterly) then `[data-finview="y"]` (Annual) to see the same charts at two speeds; hover a bar for values.
  3. Scroll to `.fin-guidestrip`: last quarter vs the Street's expectation, next report date, and any company guidance.
- **beginner takeaway:** The statements are the story behind the price: is revenue growing, are margins widening, does profit turn into cash, and is the debt manageable?
- **traps:** (1) Amounts are in the reporting currency (a USD toggle appears only for non-USD names); half-yearly reporters have the Quarterly button disabled ("not reported quarterly"). (2) "Company guidance — none on file" is normal: guidance is written for watchlist names first; the Street column is labelled as estimates.
- **evidence note:** Reported data plus rule-based wording — no forward claim. Footer: "Source: TradingView statement history, as of …"; the Outlook strip separates "Company guidance" from the Street estimate.

### company-charts
- **id:** company-charts
- **route:** `#company=KO&sec=charts`; sub-tab `.cv-subnav [data-cvsec="charts"]`. Peer set is whatever the Peers tab has chosen.
- **anchors:**
  - `.cmp-filter [data-cmp-grp="perf"]` — group chips (all · perf · fund · cap · bonds)
  - `#cmp-pinbar` — pinned companies (`.cmp-pin`; default = the two closest competitors), "clear pins"
  - `[data-cmp-find]` — the "+ compare any company…" box (16k listings)
  - `#cmp-grid .cmp-panel[data-cmp-id="p-trend"]` — one chart (others: p-rel p-risk f-margin f-quality f-price c-hurdle c-value b-rating b-gap b-lev)
  - `[data-cmp-ax="x"]` / `[data-cmp-ax="y"]` — a panel's axis selects ("↺ default" resets)
  - `#cmp-h2h table.cmp-h2t` — head-to-head heat grid with the "KO beats N% of its peers" verdict line
  - `#cmp-h2h .cmp-seg` — "All 21 / Pinned only" row filter
  - `.cv-subnav [data-cvsec="charts"]` — the sub-tab button
- **what it measures:** The company and its peers as dots on linked small charts, one question each (leading or fading? strong but jumpy? is growth profitable? what is paid for growth? does the price need acceleration? agencies vs bond buyers?), plus a head-to-head grid shading each value by its place among the peers and scoring the share beaten.
- **key columns:** (default X × Y of the panels)
  - `r_6m` × `r_1m` (p-trend: Leading / Recovering / Fading / Lagging) · `atr_pct` × `r_3m` (p-risk: Strong & steady … Weak & jumpy)
  - `gross_margin` × `op_margin` (f-margin) · `rev_g` × `ret_val` (f-quality: Compounder / Cash cow / Buying growth)
  - `rev_g` × `ev_s` (f-price: Cheap growth … Pricey, slow) · `_cv_del` × `req_cagr` (c-hurdle: growth delivered vs needed)
  - `roic_spread` × `ev_ebitda_now` (c-value) · `_cv_notch` × `bd_gs_w` (b-rating: agency rating vs bond spread)
- **3 moves:**
  1. Press the `Performance` chip (`[data-cmp-grp="perf"]`) and read the corner labels of "Trend vs the latest month".
  2. Hover a dot: that company lights up in every panel; click it to pin it (it keeps its colour everywhere, up to 5). Type a rival in `[data-cmp-find]` to pin it.
  3. Scroll to `#cmp-h2h`: the one-line verdict ("KO beats N% of its peers…"), then sort a column header or tick "Pinned only".
- **beginner takeaway:** Pictures beat tables for rivals: the corner a company sits in tells its story — leading, fading, pricey, cheap — and it keeps one colour across every chart.
- **traps:** (1) Default pins are the two closest competitors (for KO: KDP and CCEP, not PEP) — a KO-vs-PEP story must pin PEP itself. (2) A dashed pin outside the peer set is a "guest": drawn and lined up but never counted in medians or ranks (the + moves it in).
- **evidence note:** Descriptive. Footnote: "Shaded corners: green = better than the peer median on both axes, red = worse on both… Dashed lines = peer medians." Each axis keeps its own direction (lower is better for multiples, volatility, leverage, spreads).

### company-compare
- **id:** company-compare (the Peers sub-tab — the peer table on every Markets face; the Competitor Analysis charts that use the same peer set are in `company-charts`)
- **route:** `#company=KO&sec=peers` with optional `&face=fund` (perf|fund|cap|bonds|val) and `&peers=comp` (comp|co|ind|indm|secm|route|size). Sub-tab `.cv-subnav [data-cvsec="peers"]`.
- **anchors:**
  - `.cv-subnav [data-cvsec="peers"]` — the sub-tab button
  - `[data-cvcut="comp"]` — peer-set chips with counts (comp · co · ind · indm · secm · route · size)
  - `[data-cvsize]` — "Similar size only" · `[data-cvaddpeer]` — "+ add"
  - `.cv-peerline` — the rule that built the set, with the closest co-movers and correlations
  - `[data-cvface="fund"]` — face chips (perf · fund · cap · bonds · val)
  - `#cv-tw table.scanner` — the peer table; `tr.cv-med` = peer median row, `tr.cv-foot` = rank row, `tr[data-sym]` = one peer (✕ drops it)
  - `.cv-lens` (dynamic: only on the Models face) — which lens every row is read on
- **what it measures:** The company's row and up to 20 peers on any Markets face (Performance, Fundamentals, Capital, Bonds, Models), with the peer median and the company's rank in each column. The peer set follows an editable rule (default: names whose daily moves track it over six months, nudged toward the same industry and sector).
- **key columns:** (the face's own columns — same keys, order and shading as Markets)
  - perf: `mom_score` (Mom Score) · `rs_reg_1m` (RS Mkt) · `r_3m` (3M) · fund: `fwd_pe` (Fwd P/E) · `fcf_yield` (FCF Yld) · `rev_g` (Rev G)
  - cap: `roic_spread` (ROIC−WACC) · `hurdle` (Hurdle) · bonds: `bd_gs_w` (Spread) · models: `vm_hurdle` (Hurdle on the company's own lens)
  - plus the rank row: "Rank" 1 = best in that column's own direction, ● marks the best value
- **3 moves:**
  1. Read `.cv-peerline` (why these peers), then try another `[data-cvcut]` chip and watch the counts.
  2. Click `[data-cvface="fund"]`, then `"cap"`: same peers, new lens; read the median row and the company's rank row.
  3. ✕ a peer that doesn't belong or "+ add" one (type PEP); edits are remembered per company in this browser.
- **beginner takeaway:** A number means little alone; the peer table puts it next to the rivals' numbers and gives the company a rank.
- **traps:** (1) Ranking direction differs per column (lower is better for multiples, spreads, hurdles, ATR) — never say "higher rank number = better". (2) "Similar size only" keeps peers within ¼×–4× its market cap (1/10×–10× for Competitors / Trades with); under 5 peers it relaxes the filter, then the cut.
- **evidence note:** Descriptive. Table note: "Consensus and fair-value context columns are shown as Markets shows them but never summarised or ranked." Cut chips carry the rule on hover ("Only correlations of 0.15 or more count").

### company-bonds
- **id:** company-bonds
- **route:** `#company=KO&sec=bonds`; sub-tab `.cv-subnav [data-cvsec="bonds"]`. Also the "Credit" card `#cv-credit` on the Overview and the header link "Bonds & Credit ↗" (opens the full issuer page on the sibling site).
- **anchors:**
  - `.cv-subnav [data-cvsec="bonds"]` — the sub-tab button
  - `#cv-bonds .cv-pills` — S&P · Moody's · Fitch · Official · Market-implied, with the plain-English lines under them
  - `#cv-rh` — Rating history (one line per agency, dots at actions)
  - `#cv-bvs` — Bond vs stock (bond price left axis, stock close right axis)
  - `#cv-curve` — Issuer curve (yield-to-worst vs years to maturity)
  - `.cv-bondlist` — every priced bond, nearest maturity first
  - `#cv-credit` — the Overview's rating snapshot, linking here
- **what it measures:** The company's debt as the bond market sees it: agency ratings versus the rating its bonds trade at, distance to the junk line, rating history, whether bond prices and the stock agree, borrowing cost by maturity, and every bond with its yield, spread, price, duration and face amount.
- **key columns:** (bond-list columns and pill fields)
  - `bd_official_l` (Official) / `bd_implied_l` (Market-implied) — rating letters (BBB- is the investment-grade floor, one notch above junk)
  - `bd_gs_w` (G-spread) — extra yield over the government curve, in basis points
  - Bond list: Years (to maturity) · YTW (yield to worst) · G-spread · Price (% of par) · Dur (rate sensitivity) · Face (US$ outstanding)
  - Flags `secured` and `distressed` — secured paper is left out of the market-implied rating
- **3 moves:**
  1. Read the pills: Official vs Market-implied — equal, or does the bond market see a different grade?
  2. Hover `#cv-rh` dots (agency actions) and `#cv-bvs` (do bond price and stock move together?).
  3. Look at `#cv-curve`: longer bonds usually pay more; a dot far above the line is a bond the market doubts.
- **beginner takeaway:** Lenders get paid first and ask hard questions; the bond market's view of the same company is a second opinion on its health.
- **traps:** (1) Many names have NO priced bonds (the pane then says so: "No corporate bond family is matched…") — pick a bond issuer such as KO for the story. (2) "Market-implied" is a statistical read of spreads, not a published rating, and history charts may say "history seeding" for newer families.
- **evidence note:** Descriptive. Sources in the caveat footer: bonds from FINRA/TRACE (4-hour-delayed) and European venues; ratings from the Bonds & Credit pack; no forward test is attached.

---
## C. HOME (⓪)

### home
- **id:** home
- **route:** `#home` (also what an empty hash boots into). Nav `.nav-item[data-tab="home"]`. The toolbar is hidden here (see cross-cutting #1); the page is `.h2` inside `#table-wrap`.
- **anchors:**
  - `#h2-guide` — "What this cockpit is": pillars, `.h2-funnel` (8 steps with evidence tags), routine; `.guide-toggle` (Hide ✕)
  - `#h2-heat` — "Where money is rotating": horizon buttons `.h2-hz[data-hz="1M"]`, cells `.h2-cell[data-go="rotation"]` (click → Markets scoped to that sector in that market)
  - `#h2-today` — hero: date, regime `.reg-chip`, gauges `.h2-strip`
  - `.h2-fc[data-focus]` — country lens bar (Global · US · India · Taiwan · HK · Korea · Japan · More ▾ `.h2-lens-more`)
  - `#h2-backdrop .h2-bd-item` — four pills (Risk · Dollar · Oil/metals · Crypto) · `.h2-brief` — five cards
  - `#h2-world .h2-tile[data-mkt]` — 22 market tiles; sort buttons `.h2-hz[data-sort]`
  - `#h2-stocks` and `#h2-options` — shortlists by evidence band; each row ends in a → `[data-go]` button
  - `#h2-track` — track-record tiles
- **what it measures:** The day's brief on one page: the market regime and a sector-by-market heat map, the macro backdrop in four words, a board of 22 markets, today's stock and option shortlists grouped by how strong the evidence behind each is (measured → descriptive), and a track record of every call scored forward.
- **key columns:** (fields in each block — Home has no sortable table)
  - Regime chip "RISK ON / NEUTRAL / RISK OFF" (grey, never green/red) — a 2-input read (S&P 500 vs its 200-day average + the VIX tercile)
  - Heat cell — cap-weighted % return of one sector in one market over the chosen window; hover shows breadth and the leader
  - World tile — 126-session sparkline, 1D/1W/1M/YTD returns, breadth (% of value above the 50-day), 10-year yield and its change, CPI
  - Shortlist row — setup chip · evidence tag (`measured` / `provisional` / `descriptive`) · the family's own statistic as a bar (e.g. Break 10d, hurdle, VRP) · → opens the tab with the row applied
  - Track tile — share of calls up after 1–4 weeks, median alpha vs SPY, working / failed counts
- **3 moves:**
  1. Read the hero: regime chip, the gauges strip, and the one-line Backdrop pills.
  2. Pick a horizon button (e.g. `1M`) in `#h2-heat`, find the greenest cell and click it — Markets opens on that sector in that market.
  3. Click a country chip (`.h2-fc[data-focus="India"]`) or a world tile: every shortlist narrows to that market; use a row's → to open its tab.
- **beginner takeaway:** Home is the morning briefing — weather first (regime and heat), then the map of markets, then a short list where each name is labelled by how much evidence stands behind it.
- **traps:** (1) The shortlists are "a starting point, not a trade"; the evidence tags (measured vs descriptive) are the point — don't read the list as recommendations. (2) The regime chip is the swing engine's 2-input read, not a full risk verdict (the Risk-gauges backdrop pill is the fuller one).
- **evidence note:** Home's own funnel tags each step: ① Macro `context` · ② Markets `descriptive` · ③ Levels `measured` · ④ Gaps `candidate` · ⑤ Technicals `descriptive` · ⑥ Options `measured` · ⑦ Model Hub `context` · ★ Tracked `measured`. House rule on the page: "No blended cross-family score (measured worse, 49.1 vs 54.0 up10)".

---
## D. MACRO (①) — one nav entry, seven faces
Face switch: the face bar `.mac-facebar` > `button.mac-face[data-mface="sectors|countries|bonds|gauges|fx|commodities|crypto"]` (active = `.active`; click → `switchTab('msectors'|'countries'|'mbonds'|'macro'|'fx'|'commodities'|'crypto')`). The four cross-asset faces add a page bar `nav.mi-tabs > button.mi-tab[data-mi-go=…]` (Summary · board · stocks · Evidence). The four Backdrop pills (`.mi-bd` > `.mi-bd-item`, dynamic, Risk · Dollar · Oil/metals · Crypto) sit under the face bar on ALL seven faces and each opens its face.

### macro-sectors
- **id:** macro-sectors (face "▦ Market × sector" — the Macro home)
- **route:** `#macro` (canonical; `#macro/sectors` also resolves). Face button `.mac-face[data-mface="sectors"]`.
- **anchors:**
  - `.mac-facebar .mac-face[data-mface="sectors"]` — the face button (bar holds all seven faces)
  - `[data-cgridm]` — metric select (45 metrics in 4 groups)
  - `[data-cgridv="vs"]` — reading mode buttons (val · vs · rank)
  - `table.ctry-grid` (inside `.ctry-gridface` in `#custom-top`) — markets down, GICS sectors across
  - `tr.ctry-gridworld` — the "All markets" row under the grid; `td.ctry-gridtot` — each market's own total
  - `[data-cpick]` — market name cells (tick to compare; "Only picked" `[data-conly]` appears after a tick)
  - `[data-secagg="wt"]` — Stat chips (Weighted / Typical) · `[data-cmix="world"]` — Mix chips · `[data-cscope="full"]` — Tape chips
  - `.ctry-gridface .block-title` — "MARKET × SECTOR — FWD P/E …"
- **what it measures:** One metric for every market (rows) against the eleven GICS sectors (columns), with a World row underneath and each market's overall figure on the right. Reading DOWN a column compares the same industry across borders — the one comparison with no sector-composition effect to correct for.
- **key columns:** (metric keys in `[data-cgridm]`)
  - `med_fwd_pe` (Fwd P/E — the default) · `med_pb` (P/B) · `med_fcf_yield` (FCF Yld)
  - `med_roic_spread` (ROIC−WACC) · `med_rev_g` (Rev G) · `med_3m` (3M) · `breadth50` (Breadth 50d) · `cap_gdp` (Market cap / GDP)
- **3 moves:**
  1. Choose a metric in `[data-cgridm]` (start with Fwd P/E) and read one sector column from top to bottom.
  2. Switch `[data-cgridv="vs"]` ("vs World"): each cell becomes the market minus the world row for that industry.
  3. Tick two market names (`[data-cpick]`) → "Only picked" to compare just them; flip Own mix / World mix to see composition effects.
- **beginner takeaway:** A country that looks "cheap" may just own cheap industries; comparing the SAME industry across countries is the fair test.
- **traps:** (1) ⚖ Weighted treats each sector as one company (big firms count more); ≈ Typical shows the middle company — say which is on. (2) Shading is relative to THIS grid, not to the table's cuts on other tabs — a green cell here is not green anywhere else.
- **evidence note:** Descriptive/context (Home tags ① Macro `context`). Captions state "snapshot, no forward base rates"; Capital-family metrics carry the "descriptive only" caveat.

### macro-countries
- **id:** macro-countries (face "🌐 Countries")
- **route:** `#macro/countries`; face button `.mac-face[data-mface="countries"]`.
- **anchors:**
  - `.ctry-fam [data-cfam="summary"]` — Family chips (summary · macro · perf · fund · cap)
  - `.mac-hzbar .fxb-h[data-h="12M"]` — Δ horizon chips (1D … 60M)
  - `[data-mshow="chg"]` — Level / Δ / Level+Δ
  - `table.rot-lead.ctry-main` — one row per market; `th.rot-th` headers sort
  - `[data-cpick]` — tick markets (then `[data-conly]` "Only picked" / `[data-cclear]`, dynamic)
  - `.ctry-verdict .ctry-pick` — three one-line standouts
  - `[data-cmix="world"]` — Own mix / World mix · `[data-secagg]` — Weighted / Typical
  - `[data-cviz="plot"]` — bubble plot of any two columns
- **what it measures:** One row per market comparing the economy, the government bond curve, debt and the companies' aggregates side by side, with the change over a horizon you pick. The Summary family opens on ten headline columns: how much value companies create, how demanding prices are against that economy's own ceiling, earnings quality, then yields, inflation, growth and debt.
- **key columns:** (Summary family)
  - `med_roic_spread` (ROIC−WACC) — value created above cost of capital · `perp_vs_bar` (Perp g vs bar) — growth the price needs minus the market's own ceiling (country-neutral)
  - `med_accruals` (Accruals) — profit not backed by cash (positive = worse) · `pct_demanding` (Demanding) — share of companies priced above that ceiling
  - `c_10Y` (10Y yield) · `slope_10_2` (10Y − 2Y, the curve slope) · `cpi_yy` (CPI YoY) · `gdp_yy` (Real GDP YoY) · `govt_debt_gdp` (Govt debt / GDP) — macro-feed series, each with its Δ over the chosen horizon (their `th` keys come from the feed)
- **3 moves:**
  1. Read the `.ctry-verdict` lines (best value creation, least demanding, cleanest earnings), then sort a column header.
  2. Change `[data-mshow]` to "Δ" (what moved) and pick a horizon chip `.fxb-h[data-h="12M"]`.
  3. Tick two markets with `[data-cpick]` and press "Only picked" for a head-to-head.
- **beginner takeaway:** Countries differ in interest rates, inflation and how pricey their companies are; this table puts them side by side with the same yardstick.
- **traps:** (1) "Demanding" and "Perp g vs bar" are measured against EACH market's own ceiling (set from its government bond yield) — don't compare raw growth numbers across countries. (2) The economics feed has no daily series except yields and FX, so on monthly/annual columns the 1D–6M chips read as "vs the prior print" and 12M–60M as "vs 1 to 5 years ago".
- **evidence note:** Context. The Capital-family columns inherit "DESCRIPTIVE ONLY — TESTED 2026-09-04 AND NOT PROVEN"; macro series are from TradingView's economics feed (see its per-series cadence).

### macro-bonds
- **id:** macro-bonds (face "🏦 Bonds")
- **route:** `#macro/bonds`; face button `.mac-face[data-mface="bonds"]` (tab `mbonds`). The toolbar is hidden on this face.
- **anchors:**
  - `.mac-facebar .mac-face[data-mface="bonds"]` — the face button
  - `.block-title` — "BONDS BY MARKET — 22 MARKETS — N bond families …"
  - `table.rot-lead.sec-main` (dynamic: parent `#custom-top`) — one row per market plus a pinned total
  - `th[data-mbsort="wt_gs"]` — sortable headers (20 of them: `out`, `med_gap`, `pct_harsher` …)
  - `.seg-chip` — column-block chips (Market · Debt · Spread · Ratings · Stress · Rate risk · Names)
  - `.rot-legend` — definitions and sources
- **what it measures:** The corporate bond market of every covered market on one board: how many issuers are covered, debt outstanding and its share of equity value, spreads over the government 10-year, how far bond prices disagree with the agencies' ratings, the share of distressed bonds, and recent rating moves — with the widest and tightest issuers.
- **key columns:**
  - `n` (Families) · `cov` (Coverage %) · `out` (Debt) · `debt_cap` (Debt/Cap %) — size and screener reach
  - `wt_gs` (Wt spread) / `med_gs` (Med spread) — debt-weighted vs typical issuer spread over government bonds, in bp
  - `med_gap` (Med gap) — median agency-vs-market notch gap (▼ = market harsher) · `pct_harsher` (% harsher) — share priced two or more notches below their rating
  - `pct_ig` (% IG) — share investment-grade · `dist_share` (Distressed %) · `down_90` / `up_90` (↓90 / ↑90) — rating actions in 90 days
- **3 moves:**
  1. Click `th[data-mbsort="wt_gs"]` to put the widest-spread markets first.
  2. Compare Med gap and % harsher: where does the bond market doubt the agencies most?
  3. Click a Widest / Tightest / Top debt issuer name — it opens that issuer on Bonds & Credit.
- **beginner takeaway:** Bond markets price risk country by country; a wide spread means lenders want more pay for the same promise.
- **traps:** (1) Coverage is "screener reach, not credit depth": Asian markets, Australia and Canada show only USD/EUR paper, so a low Debt/Cap is not a clean balance sheet. (2) Spread columns are weighted by face outstanding — one giant stack can move Wt spread while Med spread stays put.
- **evidence note:** Context/descriptive; no forward test. Legend: "Source: the TradingView bond screener (FINRA/TRACE prints, 4h-delayed) and the European venues… bonds only — loans, commercial paper and private notes are not in it."

### macro-gauges
- **id:** macro-gauges (face "📊 Risk gauges")
- **route:** `#macro/gauges` (Summary), `#macro/gauges/board` (Instruments), `#macro/gauges/evidence`; face button `.mac-face[data-mface="gauges"]` (tab `macro`); page buttons `.mi-tab[data-mi-go="summary|board|evidence"]`. Toolbar hidden on Summary/Evidence, shown on Instruments.
- **anchors:**
  - `.mac-facebar .mac-face[data-mface="gauges"]` — the face button
  - `nav.mi-tabs .mi-tab[data-mi-go]` — page buttons (summary · board · evidence)
  - `.mi-call` — the verdict ("NORMAL RISK · 2 of 6 US risk flags on …")
  - `.mi-tiles` — six flag tiles, each "now vs trigger"
  - `.mi-body` — "FOR YOUR EQUITIES", "CHANGED SINCE LAST SESSION", the flag ladder
  - `#table-wrap table.scanner` (Instruments page) with `th[data-key="z90"]` and `tr.section-row` bands
  - `.mi-asof` — "insights as of …" badge
- **what it measures:** The US risk count — six pre-registered warning flags (market breadth, credit spreads widening, bond-market fear, equity fear, a flat volatility curve, the S&P 500 below its 200-day average) — read as dip odds against a volatility-matched day, then the instrument board of gauges, credit, yields, futures and per-country index blocks.
- **key columns:** (Instruments board)
  - `last` (Last) · `chg1d` / `chg5d` / `chg1m` (Δ1D/Δ5D/Δ1M) — level and recent changes (points for yields/vol, % otherwise)
  - `z90` (Z 90d) — distance from the 90-day average in standard deviations; beyond ±2 = stretched
  - `rsi14` (RSI 14) — >70 stretched up, <30 stretched down · `vs200d` (vs 200d) · `trend` (Trend) — up / down / flat · `rng52w` (52w Pos)
- **3 moves:**
  1. Read `.mi-call` and the six tiles: which flags are ON and how far the nearest is from flipping.
  2. Open Evidence (`[data-mi-go="evidence"]`) to see which findings are validated and which found no edge.
  3. Open Instruments and scan Z 90d / trend for the stretched gauges.
- **beginner takeaway:** The risk count is a smoke detector, not a crystal ball: more flags on means a larger chance of a dip in the next month, and says nothing about the direction after that.
- **traps:** (1) It forecasts dip risk, not direction — never call a flag count "bullish" or "bearish". (2) The Summary/Evidence pages need the insight feed: if it is missing the face opens on Instruments with a notice, and if the latest build failed a banner says these are "the last good build".
- **evidence note:** Summary text: "This forecasts dip risk, not direction: no flag count or flag we tested has predicted 3-month returns"; Evidence page grades each finding (validated / provisional / no edge — "3+ flags" is the validated one, many others "NULL: the 95% range includes zero").

### macro-fx
- **id:** macro-fx (face "💱 FX → your money")
- **route:** `#macro/fx` (Summary), `#macro/fx/board` (Currency board), `#macro/fx/pairs` (Pairs table), `#macro/fx/evidence`; face button `.mac-face[data-mface="fx"]`; page buttons `.mi-tab[data-mi-go="summary|board|pairs|evidence"]`. Toolbar hidden on Summary/Evidence/Board, shown on Pairs.
- **anchors:**
  - `.mac-facebar .mac-face[data-mface="fx"]` — the face button
  - `nav.mi-tabs .mi-tab[data-mi-go]` — page buttons (summary · board · pairs · evidence)
  - `.mi-call` — verdict ("USD CUSHION HOLDS …")
  - `.mi-tiles` — USD/SGD · USD/INR · SGD/INR · USD cushion · Hedging cost · Largest currency effect
  - `.mac-hzbar .fxb-h[data-h]` — Δ horizon chips (Currency board page)
  - `table.fxb` (inside `.fxb-scroll`) — the 27-currency cross grid with AMER / APAC / EMEA bands
  - `th[data-key="move_atr"]` — Δ1M / ATR on the Pairs page (`carry`, `z90`, `trend` beside it)
- **what it measures:** What currencies did to your S$ and ₹ returns (translation, the US-dollar cushion in bad months, hedging cost), then the currency board (every cross among 27 currencies) and the pairs table: momentum, stretch, interest-rate carry and trend per pair.
- **key columns:** (Pairs table)
  - `pair` (Pair) — quoted as units of the second currency per 1 of the first · `chg1m` (Δ1M) · `move_atr` (Δ1M / ATR) — the 1-month move in units of the pair's ordinary daily range (stretch)
  - `carry` (Carry) — annual interest difference earned by being long the pair · `carry_20d` (Carry 20d) — the same for a 20-session hold
  - `z90` (Z 90d) · `trend` (Trend: rate > SMA50 > SMA200) · `atr_pct` (ATR %) — daily movement budget
- **3 moves:**
  1. On Summary read the call and the translation tile: what the currency did to India's return in S$.
  2. Open Currency board; read a row left to right — all green = that currency strengthened against the board; change `.fxb-h[data-h]`.
  3. Open Pairs and sort `th[data-key="move_atr"]` to find the most stretched crosses; check carry beside it.
- **beginner takeaway:** If your investments are in one currency and you count in another, the exchange rate is part of your return — sometimes the biggest part.
- **traps:** (1) Quotes are indicative TradingView composites, not tradeable prices. (2) Carry is earned only while you hold the position; its sign flips with direction.
- **evidence note:** Mixed and labelled: tile "USD cushion vs S$ — VALIDATED" (dollar rose in SPY's worst months), but "the strong-dollar rule tested no edge for Asian stocks"; Δ1M/ATR tip cites a measured reversion (strongest-vs-USD currencies gave back −0.39% over the next 20 sessions, t = −6.9). Pairs view `#pb-body` is empty.

### macro-commodities
- **id:** macro-commodities (face "🛢 Commodities → equities")
- **route:** `#macro/commodities` (Summary), `/board` (Futures board), `/stocks` (Stock exposure), `/evidence`; face button `.mac-face[data-mface="commodities"]`; `.mi-tab[data-mi-go="summary|board|stocks|evidence"]`. Toolbar shown on the Futures board only.
- **anchors:**
  - `.mac-facebar .mac-face[data-mface="commodities"]` — the face button
  - `nav.mi-tabs .mi-tab[data-mi-go]` — page buttons (summary · board · stocks · evidence)
  - `.mi-call` — verdict ("STATE · WTI −0.2% in 1 month …")
  - `.mi-tiles` — WTI · Brent · Nat gas · Copper · Gold · OVX · GVZ with 5-year percentiles
  - `th[data-key="curve_state"]` — Curve (Backwardation / Contango / Flat) on the Futures board
  - `th[data-key="basis"]` — Spread (`roll_yield` Roll / yr beside it)
  - `.pb-strip` — "N of 11 curves in backwardation …" · `.mi-table` — Stock exposure page
- **what it measures:** What this month's commodity moves map to in stocks (measured co-movement, not a forecast), then the eleven benchmark futures — metals, energy, grains and softs — with their term structure: backwardation (the later contract is cheaper, so rolling a long position pays) or contango (it costs).
- **key columns:**
  - `label` (Commodity) · `price` (Last) · `chg_1m` (Δ1M) / `chg_ytd` (YTD) — roll-free % changes
  - `curve_state` (Curve) — Backwardation / Contango / Flat · `basis` (Spread) — later contract ÷ front − 1, not annualised
  - `roll_yield` (Roll / yr) — the spread scaled to a year · `open_interest` (Open Int) — contracts still open
- **3 moves:**
  1. Read `.mi-call` and the tiles: which commodities moved, and how unusual that is against five years.
  2. Open Futures board; sort `th[data-key="basis"]` — steepest backwardation / contango.
  3. Open Stock exposure to see which stocks carry a measured beta to the month's moves.
- **beginner takeaway:** Commodities feed companies' costs and profits; the shape of the futures curve tells you whether holding the commodity pays or costs.
- **traps:** (1) The Spread is NOT annualised (Roll / yr magnifies noise when contracts are <45 days apart — values are capped and flagged). (2) Root symbols collide across exchanges (ZN is Treasury notes at CBOT and zinc at Shanghai) — rows are exchange-pinned.
- **evidence note:** Summary says "No validated equity signal from these moves themselves"; exposure rows are "co-movement, not a forecast".

### macro-crypto
- **id:** macro-crypto (face "₿ Crypto → equities")
- **route:** `#macro/crypto` (Summary), `/board` (Coins), `/stocks` (Linked stocks), `/evidence`; face button `.mac-face[data-mface="crypto"]`; `.mi-tab[data-mi-go="summary|board|stocks|evidence"]`. Toolbar shown on Coins only.
- **anchors:**
  - `.mac-facebar .mac-face[data-mface="crypto"]` — the face button
  - `nav.mi-tabs .mi-tab[data-mi-go]` — page buttons (summary · board · stocks · evidence)
  - `.mi-call` — verdict ("STATE · BTC +x% vs its 200-day average …")
  - `.mi-tiles` — BTC vs 200-day · BTC dominance · TOTAL3 · USDT dominance · DVOL
  - `th[data-key="cap_usd"]` — Market Value on the Coins page (150 coins)
  - `th[data-key="chg_1w"]` — Δ1W
  - `.mi-table` — Linked stocks page: β BTC, β QQQ, "If BTC −10%"
- **what it measures:** Which stocks move with bitcoin and the Monday weekend-gap monitor, then the top coins by market value — one row per coin, with a cap-weighted composite and Bitcoin dominance. The Weekend gap monitor notes that after a sharp bitcoin weekend move, crypto-linked stocks tend to open on its side on Monday with about twice the usual gap.
- **key columns:**
  - `coin` (Coin) · `rank` (#) · `price` (Price) · `cap_usd` (Market Value)
  - `chg_1d` / `chg_1w` / `chg_1m` / `chg_3m` / `chg_ytd` (Δ%) · `vol_usd` (Volume — reference-exchange dollar volume, a relative liquidity rank) · `n_listings` (Listings)
- **3 moves:**
  1. Read the Summary call and tiles (is bitcoin stretched? how dominant is it?).
  2. Open Linked stocks: which equities have the highest bitcoin beta, and what a −10% bitcoin move implies for them.
  3. Open Coins and sort by `cap_usd` or `chg_1w`.
- **beginner takeaway:** Crypto and stocks sometimes move together; this face shows which stocks are most tied to bitcoin and says plainly that bitcoin does not time the stock market.
- **traps:** (1) `vol_usd` is the reference exchange's volume, NOT a 24-hour cross-exchange figure (that field is empty). (2) The daily archive of the composite only began 2026-09-25, so trend views are short.
- **evidence note:** "No validated equity-timing signal: 9 pre-registered crypto tests on QQQ/IWM found nothing" (Summary text); exposure rows are measured co-movement, not forecasts.

---
## E. LEVELS (③) and PRE-OPEN GAPS (④)
Both are scanner tabs: the toolbar is present, with the face group (`#f-face-perf|fund|cap|val|scan`) and ✦ Briefing. Model pills sit in `#mb-tab` (Levels M-012, Gaps M-013).

### levels
- **id:** levels (tab `highlow`; "was Highs & Lows")
- **route:** `#highlow` — safest form `#highlow?wl=index%3AS%26P_500` (see cross-cutting #3). Nav `.nav-item[data-tab="highlow"]`. Briefing: click `#view-chart` → `#bf-switch` pills "Briefing · Approach × Level · Scatter".
- **anchors:**
  - `th[data-key="approach"]` — the dominant column; cells carry the chips `.chip-amber` "CANDIDATE +6.2pp" and `.chip-red` "CONFIRMED −11.3pp"
  - `th[data-key="level_type"]` — which prior extreme (100d / 250d / all-time high or low)
  - `th[data-key="strength"]` — Break 10d bar
  - `th[data-key="up10"]` — Up 10d (measured drift base rate)
  - `#pb-body` — "★ Filter by Approach · Level · Break 10d ⓘ ⚠ No measured edge Near MA ⓘ"
  - `#mb-tab` — MODEL M-012 · `#scan-line` — "N symbols (N rows) · as of date"
  - `#view-chart` → `#bf-switch` (Briefing · Approach × Level · Scatter) and `#bf-body`
- **what it measures:** Whether price is retesting a prior 100-day, 250-day or all-time high or low (within ±1 ATR) — and HOW it arrived. A level approached from the far side breaks about 85% of the time mechanically; a true test is nearer a coin flip. Break 10d is the model chance of breaking within 10 sessions; Up 10d/20d are measured drift rates.
- **key columns:**
  - `level_type` (Level) — which prior extreme: 100d / 250d / all-time high or low · `retest_kind` (Kind) — first test or retest
  - `approach` (Approach) — the side price came from; bold "test" = a true test (high from below, low from above)
  - `dist_atr` (Dist (ATR)) — distance from the level in ATRs · `touches` (Touches) — times it has been touched before
  - `strength` (Break 10d) — model chance the level breaks within 10 sessions (at a LOW that is a breakdown) · `pool_rate` (Break Base) — plain pooled rate to compare
  - `up10` (Up 10d) / `exp20` (Exp 20d) — measured drift base rates · `near_ma` (Near MA) — descriptive only
- **3 moves:**
  1. Filter `th[data-key="approach"]` (its ▾ funnel, or the ★ Approach chip) to see true tests only.
  2. Read Break 10d per direction: at a HIGH a break is a bullish breakout, at a LOW it is a bearish breakdown.
  3. Look for the two chips; open ✦ Briefing for the shortlist of true support tests and the Approach × Level matrix.
- **beginner takeaway:** A level is a line the market remembers; what matters is how price arrives at it — from the near side it is a real test, from the far side it usually just runs through.
- **traps:** (1) "CONFIRMED −11.3pp" is a NEGATIVE result (an all-time low tested from above underperforms — an avoid filter, never an entry); "CANDIDATE +6.2pp" is a qualified maybe — "read it, do not size off it". (2) A high Break 10d on a low is a warning, not an attraction.
- **evidence note:** The only tab with out-of-sample survivors. Tab text: "ONE confirmed result (all-time low tested from above, −11.3pp, p<0.001, survives multiple-testing correction) and ONE qualified candidate (a low approached from below, +6.2pp, p=0.018, null in the true 2000–15 pre-sample)"; other buckets are "descriptive pool rates". Strip: "⚠ No measured edge Near MA".

### gaps
- **id:** gaps (tab `gap`, "Pre-open Gaps")
- **route:** `#gap`. Nav `.nav-item[data-tab="gap"]`. No watchlist filter on this tab (`#f-watchlist` hidden); the Briefing toggle shows only "Scatter" ("This tab has no briefing of its own").
- **anchors:**
  - `.gap-strip` (in `#custom-top`) — "Live premarket for <date> — gaps are still forming." or "⚠ Premarket board … session closed"
  - `th[data-key="bucket"]` — Read chips: Reversal · Too deep · Fade / avoid · In play
  - `th[data-key="gap_atr"]` — Gap (ATR), the ranking column
  - `th[data-key="gap"]` — Gap % (pre-market indication)
  - `th[data-key="premarket_val"]` — PM $Vol
  - `th[data-key="above200"]` — >200d (`rs_6m` RS 6m beside it)
  - `th[data-key="note"]` — Why (the measured reason behind the Read)
  - `#mb-tab` — MODEL M-013
- **what it measures:** Every name that gapped away from its prior close in the pre-market, read by what the measurement says rather than by the size of the gap: REVERSAL (a gap DOWN of 3–8% in a name above its 200-day average with 6-month relative strength over 60), TOO DEEP (past −8%), FADE (gap-ups) and IN PLAY (other news).
- **key columns:**
  - `bucket` (Read) — Reversal (green) · Too deep (amber) · Fade / avoid (red) · In play (grey)
  - `gap` (Gap %) — the pre-market indication vs the previous close · `gap_atr` (Gap (ATR)) — the same gap in the stock's own normal-day units
  - `atr_pct` (ATR%) — normal daily travel (Reversal needs ≥4%) · `premarket_val` (PM $Vol) — dollars traded pre-market (separates a real move from a thin print)
  - `rs_6m` (RS 6m) and `above200` (>200d) — is the longer uptrend intact? · `days_to_earnings` (Earn) · `in_picks` (On list)
- **3 moves:**
  1. Read `.gap-strip`: is it a live pre-market board or an old one?
  2. Filter Read = Reversal (`th[data-key="bucket"]` ▾) and sort `gap_atr` ascending (largest down-gaps in ATRs first).
  3. Check PM $Vol (real money?) and >200d (a dip in an uptrend, not a falling knife), then read the Why note.
- **beginner takeaway:** A gap is overnight news; the data say what kind of stock gapped, and which way, matters more than how big the gap is.
- **traps:** (1) The pre-market gap is not the gap at the open — "re-check the actual open before acting". (2) Only a CANDIDATE: bands came from one grid search over 2018–26 with no holdout; the ±0.44 is the discovery sample's own error bar.
- **evidence note:** Tab text: "REVERSAL … is the only measured-positive band: +1.14pp of 10-session alpha vs SPY over 8,642 cases. A CANDIDATE, not a validated edge … the out-of-sample re-test is pending. Gap-UPS fade monotonically the bigger they are." Tip-card pill: "candidate edge". Home tag ④ `candidate`.

---
## F. TECHNICALS (⑤) — five tabs, one honest message: "context, not triggers"
Group banner (nav tooltip): "Step 5 — technical CONTEXT … none of them carries a measured edge. Use them to size and time an entry you already decided on from Levels, Gaps, Markets or Picks." All five are scanner tabs (toolbar + faces + ✦ Briefing). Recommended routes carry `?wl=index%3AS%26P_500`.

### tech-ma
- **id:** tech-ma (tab `ma`, "Moving Averages")
- **route:** `#ma?wl=index%3AS%26P_500`. Nav: `.nav-dd-btn[data-default="Technicals"]` → `.nav-item[data-tab="ma"]`. Briefing pills "Briefing · MA × Side · Scatter".
- **anchors:**
  - `#f-stack` — "MA stack: any" dropdown (this tab only)
  - `th[data-key="side"]` — Side (support / resistance, while a test is live)
  - `th[data-key="hold10"]` — Hold 10d, the only per-symbol odds number
  - `th[data-key="rvol"]` — RVOL
  - `th[data-key="ema_cross"]` — 8×21 chip (▲/▼ + days since the cross)
  - `th[data-key="testing_d"]` — Testing (sessions in the ±1 ATR band; blue NEW chip)
  - `#pb-body` — "★ Filter by Side · Hold 10d · RVOL ⓘ ⚠ No measured edge 8×21 · MA stack ⓘ"
  - `#mb-tab` — MODEL M-017
- **what it measures:** Every stock against its moving-average stack (EMA 8, EMA 21, EMA 50, SMA 100, SMA 200): above or below, for how long, how far in ATRs, and — while price is testing an average — which side (support from above, resistance from below) and how often such tests held.
- **key columns:**
  - `ma` (MA) / `pos` (Pos) — which average, and whether the close is above or below it
  - `side` (Side) — support (testing from above) or resistance (from below); filled only while a test is live
  - `dist_atr` (Dist (ATR)) — distance in typical daily ranges · `testing_d` (Testing) — sessions inside the ±1 ATR band
  - `hold10` (Hold 10d) — % of similar past tests that held after 10 sessions (the only per-symbol odds number)
  - `rvol` (RVOL) — volume vs its 20-day average (1.0 = normal) · `ema_cross` (8×21) — context only
- **3 moves:**
  1. Filter `th[data-key="side"]` to "support" (price pulling back to an average from above).
  2. Sort `th[data-key="hold10"]` descending; check `rvol` for conviction on the test day.
  3. Ignore the 8×21 chip and the MA-stack dropdown as entries — they are descriptions.
- **beginner takeaway:** A moving average is the market's rolling average price — a reference line showing where price sits relative to its recent past, not a button to press.
- **traps:** (1) Up / Exp / Exp R are pooled per MA × side, so they repeat across names and cannot rank them. (2) Over 10 years of S&P data bear EMA 8/21 crosses beat bull crosses on up-20d (55.5% vs 54.8%) and "held" only 42% of the time — the cross is a description, not a signal.
- **evidence note:** Banner: "⚑ NO MEASURED EDGE — the MA cross (×4) and stack (×7) families came back NO EDGE in edge-lab's out-of-sample re-test (2000→2026, train/test split, Benjamini-Hochberg corrected). This tab is kept as CONTEXT". Strip chips as above.

### tech-swing
- **id:** tech-swing (tab `swing`, "Swing Scanner")
- **route:** `#swing?wl=index%3AS%26P_500`; nav dropdown "Swing Scanner". Briefing pills "Briefing · Score & Setups · Scatter".
- **anchors:**
  - `th[data-key="setup"]` — Setup chip (breakout_ready · pullback_buy · coiled_base · oversold_reversal)
  - `th[data-key="score"]` — Score 0–100 bar
  - `th[data-key="pullback_atr"]` — Pullback (ATRs below the 20-day high)
  - `th[data-key="bbw_pctile"]` — BBW %ile (low = coiled)
  - `th[data-key="si_pct"]` — SI % (`si_dtc` Days Cvr beside it)
  - `#pb-body` — "★ Filter by Score · Pullback · BBW %ile ⓘ ⚠ No measured edge RS 1m · RS 3m · Trend Eff · Vol Accum ⓘ"
  - `#mb-tab` — MODEL M-014
- **what it measures:** Entry-readiness for the whole universe: relative strength, trend efficiency, how deep the pullback is, how tightly the price range is coiled, volume accumulation and a rule-based setup tag. The 0–100 Setup Score blends 50% volatility-expansion percentile, 30% pullback depth and 20% 6-month relative strength.
- **key columns:**
  - `setup` (Setup) — breakout_ready · pullback_buy · coiled_base · oversold_reversal (or none)
  - `score` (Score) — the blended 0–100 readiness number · `pullback_atr` (Pullback) — distance below the 20-day high in ATRs (0 = at highs)
  - `bbw_pctile` (BBW %ile) — range tightness vs its own year (low = coiled) · `rs_sector` (RS Sector) — 3-month return minus its sector ETF
  - `trend_eff` (Trend Eff) — 1 = straight-line trend, 0 = chop · `vol_accum` (Vol Accum) — up-day vs down-day volume
  - `si_pct` (SI %) / `si_dtc` (Days Cvr) — short interest as % of shares / days to cover (US only)
- **3 moves:**
  1. Filter Setup (e.g. pullback_buy) with the column funnel.
  2. Sort Score; read Pullback and BBW %ile beside it to see the shape of the setup.
  3. Glance at SI % before deciding — heavily shorted names have lagged.
- **beginner takeaway:** Swing readiness describes how a chart is set up — coiled, pulled back, pressing highs — not which way it will break.
- **traps:** (1) The Score is sign-unstable (train −1.1pp, test +2.5pp): "not a queue to trade down". (2) Do not read short interest as a squeeze setup: the most-shorted decile ran −1.33% 21-session alpha vs −0.15% for the least-shorted (t −11.2); SI Chg is context only.
- **evidence note:** Banner: "⚑ NO MEASURED EDGE — swing_score and every one of its components came back NO EDGE in edge-lab's out-of-sample re-test". Short interest is the measured exception (a negative: high level → lower later returns), stated in its own column tips.

### tech-candles
- **id:** tech-candles (tab `candles`, "Candlesticks")
- **route:** `#candles?wl=index%3AS%26P_500`; nav dropdown "Candlesticks". Briefing pills "Briefing · Pattern × Context · Scatter".
- **anchors:**
  - `#f-visuals` — "▦ Visuals" (`.active-btn` when open)
  - `.pg-grid .pg-card` (dynamic: parent `#custom-top`) — 13 pattern cards; a click filters the table
  - `#f-dir` — Direction select (Bullish / Bearish)
  - `th[data-key="pattern"]` — pattern name (green = bullish, red = bearish)
  - `th[data-key="trend_ctx"]` — pullback / extended / flat
  - `th[data-key="edge10"]` — Edge10 (shown but deliberately not coloured)
  - `#pb-body` — "★ Filter by Pattern · Trend ctx · RVOL ⓘ ⚠ No measured edge Edge10 · Up 10d · Exp R · every pattern ⓘ"
  - `#mb-tab` — MODEL M-016
- **what it measures:** 1–3 bar candlestick patterns completed in the last 3 sessions — a description of WHAT printed (hammer, engulfing, doji…), the trend context it printed in (pullback, extended, flat), which side of its 200-day average it was on and the relative volume behind it.
- **key columns:**
  - `pattern` (Pattern) — green = bullish, red = bearish · `days_ago` (Age) — 0 = today (max 2)
  - `trend_ctx` (Trend ctx) — pullback (fell ≥2 ATRs) · extended (rose ≥2 ATRs) · flat · `side200` (200-SMA) — above or below the 200-day
  - `rvol` (RVOL) — volume vs normal · `atr_pct` (ATR %) · `n_pool` (N) — past events behind the odds
  - `up10` (Up 10d) / `edge10` (Edge10) — descriptive pool rate / pattern's own-direction rate minus the stock's base rate (deliberately not coloured)
- **3 moves:**
  1. Press `#f-visuals` and read a pattern card (a mini diagram with a live count); click it to filter.
  2. Read Trend ctx: a hammer belongs in a pullback, not at the end of a run.
  3. Check RVOL for participation; leave Up 10d / Edge10 as description only.
- **beginner takeaway:** Candlesticks are a vocabulary for how a day went — good for describing a chart, not for predicting the next one.
- **traps:** (1) Up 10d is "the base rate of the market, not the pattern": every pattern sits within ±0.10 of its matched control. (2) A bullish pattern after an extended run is the textbook trap the Trend ctx column exists to show.
- **evidence note:** Banner: "CONTEXT ONLY — this tab tells you WHAT printed, not what to do … all 13 [patterns] tested against a matched control and NONE of them beat it … 0 of 15 tests survive multiple-testing correction once the confidence intervals are clustered by date."

### tech-chartpat
- **id:** tech-chartpat (tab `chartpat`, "Chart Patterns")
- **route:** `#chartpat?wl=index%3AS%26P_500`; nav dropdown "Chart Patterns". Briefing pills "Briefing · Trigger Distance · Scatter".
- **anchors:**
  - `#f-visuals` → `.pg-grid .pg-card` (dynamic) — 9 structure cards
  - `#f-status` — Forming / Breakout select (`#f-dir` Direction beside it)
  - `th[data-key="status"]` — Forming / Breakout chips; a red `INVERTED (OOS)` chip rides on pennant breakouts
  - `th[data-key="dist_trigger_atr"]` — Dist→Trig
  - `th[data-key="rr"]` — R:R
  - `th[data-key="trigger_price"]` — Trigger (`stop_price` Stop and `target_mm` Target MM beside it)
  - `#pb-body` — "★ Filter by Status · Dist→Trig · R:R ⓘ ⚠ No measured edge Brk% · Tgt% · Up 10d · Exp R · every pattern ⓘ"
  - `#mb-tab` — MODEL M-015
- **what it measures:** Multi-week structures (flags, pennants, triangles, cups, double tops/bottoms) found from price pivots: forming (geometry in place, trigger not yet crossed) or breakout (trigger crossed in the last 5 sessions) — with the trigger, the stop (where the idea is wrong), a measured-move target and the reward-to-risk.
- **key columns:**
  - `pattern` · `status` (Status) — forming / breakout · `days_in_pattern` (Days) — how long it has been building
  - `trigger_price` (Trigger) · `stop_price` (Stop) · `target_mm` (Target MM) — the three prices that define the plan
  - `rr` (R:R) — reward ÷ risk (2 = target pays twice the risk) · `dist_trigger_atr` (Dist→Trig) — how close the decision is, in ATRs
  - `vol_dry` (VolDry) — <1 = volume drying up while it builds · `brk_rate` (Brk%) — geometry, not edge
- **3 moves:**
  1. Set `#f-status` to Forming; sort `dist_trigger_atr` so the nearest decisions come first.
  2. Read Trigger, Stop, Target and R:R as a trade plan.
  3. Take the direction from other evidence — never from Brk% or Tgt%.
- **beginner takeaway:** A chart pattern gives you a plan — a line to watch, a line that proves you wrong, a target — but not a forecast.
- **traps:** (1) Pennant breakouts are INVERTED out of sample (−9.9pp, survives correction): "fade it or skip it, do not follow it". (2) Brk% and Tgt% only reflect how near the trigger and target sit; a matched control scores the same.
- **evidence note:** Banner: "CONTEXT + TRADE GEOMETRY — the structures are real, the direction call is not … NONE of the 9 patterns carries edge: 0 of 36 tests survive correction". A row-level flag: `INVERTED (OOS)` (the Levels chips are the other row-level evidence marks).

### tech-volume
- **id:** tech-volume (tab `volume`, "Volume Climax")
- **route:** `#volume?wl=index%3AS%26P_500`; nav dropdown "Volume Climax". Briefing pills "Briefing · Region × Tier · Scatter".
- **anchors:**
  - `th[data-key="region"]` — Region
  - `th[data-key="tier"]` — HVQ / HVY / HVE chips
  - `th[data-key="bar_type"]` — Type (accum · distrib · neutral)
  - `th[data-key="days_ago"]` — Days Ago
  - `th[data-key="pool_up20"]` — Base Up20
  - `#pb-body` — "★ Filter by Region · Tier · Type ⓘ ⚠ No measured edge Near MA ⓘ"
  - `#mb-tab` — MODEL M-018
- **what it measures:** Record-volume bars over the last 12 months across the whole universe — highest volume of the quarter (HVQ), the year (HVY) or ever (HVE) — with where the bar printed (price, nearest moving average, accumulation vs distribution) and how similar past climaxes resolved in that region.
- **key columns:**
  - `tier` (Tier) — HVE ⊃ HVY ⊃ HVQ (nested; HVE rarest) · `bar_type` (Type) — accum (up bar, strong close) · distrib (down bar, weak close) · neutral
  - `days_ago` (Days Ago) — sessions since the bar · `rvol` (RVOL) · `dol_vol` ($ Vol) — dollars traded that day, the institutional footprint
  - `region` (Region) — climaxes resolve very differently by market · `pool_up20` (Base Up20) — % of similar past events higher 20 sessions later
  - `fwd20` (Fwd 20d) — this event's own realised move
- **3 moves:**
  1. Filter Region first (markets differ), then Tier.
  2. Filter Type = accum for strong-close bars; sort `days_ago` ascending for the freshest.
  3. Read $ Vol and Base Up20 together; treat Base Up20 as context.
- **beginner takeaway:** A volume climax is the day everybody showed up — it tells you something changed, not which way things go next.
- **traps:** (1) "Untested" is not "no edge" and not "validated" — never say "proven" or "refuted". (2) Region flips the sign: Korea's record-volume bars have marked tops (net bearish) while Taiwan and the US have leaned bullish; pooling hides that.
- **evidence note:** Banner: "⚑ NEVER RE-TESTED — the volume-climax families were not in edge-lab's out-of-sample sweep, so nothing here is validated; untested is not the same as no-edge". The playbook's ⚠ chip is only Near MA ("added no edge").

---
## G. OPTIONS (⑥) — three tabs. DATA STATE TODAY: US options files are as of 2026-09-15 (Gateway down), `#scan-line` shows "… 17 sessions behind"; teach definitions, use placeholders, never claim "today".

### options-scanner
- **id:** options-scanner (tab `options`, "Options Scanner")
- **route:** `#options` (US + India rows; with `?wl=index%3AS%26P_500` for US names only). Nav: `.nav-dd-btn[data-default="Options"]` → `.nav-item[data-tab="options"]`. Briefing pills "Briefing · Regimes · Scatter".
- **anchors:**
  - `th[data-key="strategy"]` — Strategy chips: long_premium (green) · sell_premium (red) · pre_earnings_iv (amber) · avoid_illiquid (grey)
  - `th[data-key="iv_pctile"]` — IV %ile
  - `th[data-key="vrp"]` — VRP
  - `th[data-key="straddle_edge"]` — Edge
  - `th[data-key="atm_spread_pct"]` — Spread % (execution cost)
  - `#pb-body` — "★ Filter by IV %ile · Edge · Earn (d) ⓘ ⚠ No measured edge P/C · Skew · RV %ile · IV Rank ⓘ"
  - `#scan-line` — freshness ("… 17 sessions behind") · `#mb-tab` — MODELS M-004 M-007 T-005
- **what it measures:** An options snapshot per stock from live chains: implied vs realised volatility, where today's implied volatility sits in its own one-year history, the variance risk premium, term structure, skew, and the straddle edge — whether options have historically under-priced this name's actual moves.
- **key columns:**
  - `iv30` (IV30) — at-the-money implied volatility, ~30-day expiry (annualised %) · `rv20` (RV20) — what the stock actually did over 20 sessions
  - `vrp` (VRP) — IV30 minus RV20: positive = options price more movement than delivered (rich) · `iv_pctile` (IV %ile) — share of the past year IV spent below today
  - `iv_rank` (IV Rank) — position in the one-year high–low range (superseded by IV %ile) · `straddle_edge` (Edge) — historical average move ÷ the move the straddle prices; >1 = options under-priced moves
  - `exp_move` (Exp Move) vs `emp_move_mean` (Emp Mean) — priced vs actual typical move · `atm_spread_pct` (Spread %) — what it costs to trade
  - `strategy` (Strategy) — rule-based tag, a way to sort, not a call
- **3 moves:**
  1. Read `#scan-line` first (how old is this board?), then filter `th[data-key="iv_pctile"]` — low = cheap options, high = rich.
  2. Cross-check `straddle_edge` (>1) and `vrp`; note Earn (d) ⚠ — earnings inside the option's life crush implied vol.
  3. Check Spread % before anything else: a wide market eats a small edge twice.
- **beginner takeaway:** An option's price is a bet on how much the stock will move; this board asks whether that bet is cheap or expensive compared with how the stock really behaves.
- **traps:** (1) Strategy tags are "rule-based starting points that have NOT been validated against forward returns" — unlike the vol-regime cells. (2) Don't compare IV levels across rows whose IV Src differ; RV %ile and IV Rank carry no measured edge.
- **evidence note:** Measured vol-regime cells, 134,604 symbol-days: IV percentile ≤10 preceded +2.57 vol points of edge (95% CI +1.54 to +4.50) for buying; VRP >8 preceded +1.18 (CI +0.45 to +1.98) for selling; strip warns "⚠ No measured edge … RV %ile, IV Rank". Home tags ⑥ Options `measured`.

### options-strategy
- **id:** options-strategy (tab `optstrat`, "Strategy Board")
- **route:** `#optstrat` (US-only; opens on all names, not time-aware). Nav: Options ▾ → Strategy Board. Briefing pills "Briefing · Scatter" (the Briefing is a card list headed "N setups clear the bar" — describe it as a ranked list of complete orders, not as advice).
- **anchors:**
  - `th[data-key="top_pick"]` — Pick / alt chip
  - `th[data-key="structure"]` — one of the 24 named structures
  - `th[data-key="bucket"]` — Expiry rung (near ≈21d · mid ≈55d · far ≈120d · leaps ≈300d)
  - `th[data-key="edge_pp"]` — Edge
  - `th[data-key="p_emp"]` — P(emp) (hover shows P(model))
  - `th[data-key="max_loss"]` — Max Loss (`legs` Legs and `breakevens` beside the order columns)
  - `#scan-line` — freshness · `#mb-tab` — MODEL M-008 (`#pb-body` is empty on this tab)
- **what it measures:** Twenty-four named option structures (spreads, straddles, butterflies, condors, calendars…) priced off the stored chain at four expiry rungs, then ranked. Two probabilities: P(model), what the legs' own volatility implies — the broker-screen "win rate", no edge by construction — and P(emp), the same payoff measured on the stock's own history with drift removed.
- **key columns:**
  - `top_pick` (Pick) — the best one or two structures for the name · `structure` (Structure) — e.g. bull call spread · `direction` (View)
  - `edge_pp` (Edge) — P(emp) − P(model) in percentage points: the ONLY column here that can carry edge · `p_emp` (P(emp)) — empirical chance of profit (hover for P(model))
  - `ev_lot` (Exp P&L) — average dollar outcome per one-lot · `ev_on_risk` (Return/Risk) — that average per dollar at risk
  - `net_cost` (Net $) — debit (+) or credit (−) · `max_loss` (Max Loss) — blank/∞ means naked short legs · `legs` / `breakevens`
- **3 moves:**
  1. Filter Pick = pick (the best per name), sort `edge_pp`.
  2. Hover Edge for the number of independent windows behind it; a ⚠ means the stock's history ran far wider than today's IV.
  3. Read Legs, Max Loss and Breakeven as one complete order; double the Spread % to get the real cost of getting in and out.
- **beginner takeaway:** A "win rate" printed on a broker screen is just what the option's price implies; the useful question is whether the stock has actually behaved differently from that.
- **traps:** (1) A large edge on a handful of independent windows is noise — read it with the window count. (2) Structures with naked short legs have unbounded loss (Max Loss ∞); never present them as "safe".
- **evidence note:** Tab text: "P(model) … contains NO EDGE by construction"; Edge: "THE ONLY COLUMN ON THIS BOARD THAT CAN CARRY EDGE". Home tags the Strategy Board edge cells `measured`, but no playbook strip is shown. Edge rows arrive BLANK if the evidence bar isn't met.

### options-oi
- **id:** options-oi (tab `oi`, "Open Interest")
- **route:** `#oi?wl=index%3AS%26P_500` (without it the tab opens EMPTY during India hours — cross-cutting #3). Nav: Options ▾ → Open Interest. Briefing pills "Briefing · Pin Map · Scatter".
- **anchors:**
  - `th[data-key="book"]` — near / long chips
  - `th[data-key="gex_regime"]` — Gamma chip (long_gamma green, short_gamma red)
  - `th[data-key="c_strike"]` — Call K (`p_strike` Put K and their OI columns beside it)
  - `th[data-key="gamma_flip_dist_pct"]` — γ Flip Dist (`gamma_peak_strike` γ Peak beside it)
  - `th[data-key="oi_notional_musd"]` — OI $M
  - `th[data-key="max_pain"]` — Max Pain (the demoted folk metric)
  - `#pb-body` — "★ Filter by Gamma · OI $M · C Dist ⓘ ⚠ No measured edge Max Pain · MP Dist · OI Total ⓘ"
  - `#view-chart` → `#bf-switch` (Briefing · Pin Map · Scatter) · `#mb-tab` — MODEL M-010
- **what it measures:** The single biggest open-interest strike per symbol in two books — NEAR (expiries to 90 days: the tradeable call and put "walls" that can pin price into expiry) and LONG (90–365 days: LEAPS and institutional positioning) — plus the dealer gamma regime: whether option-dealer hedging dampens or amplifies the stock's moves.
- **key columns:**
  - `c_strike` / `c_oi` (Call K / C OI) and `p_strike` / `p_oi` (Put K / P OI) — the biggest standing call and put positions and their size in contracts
  - `gex_regime` (Gamma) — long_gamma (dealers sell strength / buy weakness: moves dampen, pins hold) or short_gamma (the reverse: moves amplify)
  - `gamma_flip_dist_pct` (γ Flip Dist) — how far spot is from the price where the regime flips · `gamma_peak_strike` (γ Peak) — where hedging flow is densest
  - `oi_notional_musd` (OI $M) — size in dollars (fair across a $5 and a $500 stock) · `oi_bias` (Bias) — call_heavy / put_heavy / balanced
- **3 moves:**
  1. Read the Gamma chip BEFORE the walls: long_gamma means a wall can hold; short_gamma means price can run through it.
  2. Sort `oi_notional_musd` for the biggest bets in dollars, then read Call K / Put K distances.
  3. Open Pin Map (Briefing) to see names sitting near the heaviest strike into expiry.
- **beginner takeaway:** Option sellers have to hedge by trading the stock; where the biggest option positions sit can steer how the stock behaves around those prices.
- **traps:** (1) The gamma sign rests on an ASSUMPTION (dealers are net long calls, short puts); the sampled chain also understates GEX levels. (2) Max Pain is a folk metric — it ignores that open interest has two sides; use γ Peak instead.
- **evidence note:** Strip: "⚠ No measured edge Max Pain · MP Dist · OI Total". Column tip: "⚠ FOLK METRIC, UNVALIDATED HERE … no forward test of max-pain convergence exists in this project". The Briefing is "a positioning map, not a signal — no forward base rate is attached".

---
## H. MODEL HUB (⑦)

### modelhub
- **id:** modelhub (tab `mrm`)
- **route:** `#mrm` (settles to `#mrm/home`). Pages `#mrm/home|outputs|scorecard[/table|/cards]|models|tools|decisions|compare|policy`; one entry `#mrm/M-012/outputs` (sub-tabs `/development|validation|calibration|versions|monitoring`). Nav `.nav-item[data-tab="mrm"]`. The toolbar is hidden on every Hub page.
- **anchors:**
  - `nav.h6-nav a.h6-pill` — eight page links (`href="#mrm/home|outputs|scorecard|models|tools|decisions|compare|policy"`; `.on` = current)
  - `#h6-find` — finder ("Find a model or tool…")
  - `.h6-call` — verdict line ("N of M models need action; start with …")
  - `#h6-pins` — "Your outputs" (pinned lists; ★ pins)
  - `.h6-tiles` — Health of the estate tiles
  - `.h6-oc` — output cards (Outputs page; cadence badge + as-of + freshness)
  - `.h6-rate` — rating chips (FIT · LIMITED · NOT VALIDATED · NOT RELIABLE · NOT FIT)
  - `.h6-tab` — an entry's sub-tabs (Summary · Outputs · Development · Validation · Versions · Monitoring · Dev doc · Validation doc)
- **what it measures:** Model risk management for every quantitative model and tool on the platform: what each is for, how it was built and validated, what list it produces and how often it runs, how its outputs did against a benchmark, and what needs attention. Entries are tiered by materiality (T1–T4) and rated on a trust ladder.
- **key columns:** (fields on Models / Scorecard rows)
  - ID (e.g. M-012) and name · Rating — FIT · LIMITED · NOT VALIDATED · NOT RELIABLE · NOT FIT (`.h6-rate`)
  - Tier — T1 (most oversight) to T4 · Runs — cadence: Intraday · Daily · Weekly · Monthly · On demand
  - Latest output — as-of date, "on time" or "late" · Needs you — open actions and decisions
  - Scorecard live columns — Live excess @H (return vs benchmark at the model's horizon), Beat (benchmark), Churn, Matured, Primary metric (e.g. Rank IC), State
- **3 moves:**
  1. Read `.h6-call`, then press Outputs (`a.h6-pill[href="#mrm/outputs"]`): each model's latest list, how often it runs and whether it is on time.
  2. Open Scorecard (table or cards) to compare models side by side by rating and live record.
  3. Click one model (or type in `#h6-find`) and walk its tabs: Outputs → Development → Validation → Monitoring.
- **beginner takeaway:** Every number on this site comes from a model, and the Hub is its report card: it says which models earned trust and which are still on probation.
- **traps:** (1) NOT VALIDATED means "not yet independently tested", not "wrong"; a model "in production while rated NOT VALIDATED" is exactly what the Hub flags. (2) Counts move daily (35 entries today: 24 models + 11 tools; 9 publish ranked lists) — use placeholders.
- **evidence note:** The Hub is the evidence ledger: ratings come from independent validation records. The Scorecard states "Tracked live N · Beat benchmark k /n" — on 2026-10-09 that was 0 of 6 tracked rankers. Home tags ⑦ Model Hub `context`.

---
## I. TRACKED (★) — three forward-scored call records on one scorecard, plus the watchlist

### tracked-paper
- **id:** tracked-paper (tab `paper`, "Paper Trades")
- **route:** `#paper`. Nav: `.nav-dd-btn[data-default="Tracked"]` → `.nav-item[data-tab="paper"]`. `#f-paperwait` ("◷ Waiting") flips between BOOK (simulated longs) and WAITING (names you want at a lower price, with a target).
- **anchors:**
  - `.paper-sb .psb-card` — five horizon cards (W1 · W2 · W3 · W4 · To Date)
  - `.paper-add` — `#pa-sym` (symbol), `#pa-date` (entry date), `#pa-note`, `#pa-add-btn` (Add)
  - `#f-paperwait` — "◷ Waiting" Book ⇄ Waiting switch
  - `th[data-key="verdict"]` — Verdict chip
  - `th[data-key="alpha_now"]` — α To Date (`ret_now` To Date beside it)
  - `.wl-star` — ☆ / ★ in the Symbol cell (★ = open paper trade)
  - `.paper-rm` — ✕ remove (moves the trade to a removed list)
- **what it measures:** Your own simulated long positions, scored forward: "if I had bought this on my pick date, how much would I be up or down after 1–4 weeks?" Each entry is priced at the first close on or after your chosen date; removed trades move to a removed list, never deleted, so a loser cannot quietly vanish.
- **key columns:**
  - `verdict` (Verdict) — working (in the money to date) · failed (under water) · too early (nothing has elapsed)
  - `sessions_since` (Sess) — trading sessions since entry · `ret_now` (To Date) — return from entry close to the latest close
  - `alpha_now` (α To Date) — return minus SPY over the same window (the honest test) · `sec_alpha_now` (α Sec) — minus the stock's sector ETF
  - `ret_w1` … `ret_w4` (W1–W4) — return at 5/10/15/20 sessions (blank until reached, never zero)
  - `mfe_pct` (MFE) / `mae_pct` (MAE) — best and worst the position ever got from entry
- **3 moves:**
  1. Add a trade: type a symbol in `#pa-sym`, choose the date, press Add — or press ☆ beside any ticker on any tab (it opens a paper trade at today's close).
  2. Read the `.psb-card` row: what share of trades is in profit at each horizon, and the median.
  3. Sort `th[data-key="alpha_now"]`: did each trade beat simply owning SPY?
- **beginner takeaway:** Paper trading is practice with real prices — the point is to find out honestly whether your picks beat just owning the market.
- **traps:** (1) The paper book is private: the public site shows an encrypted, locked mirror (☆ and ✕ edits stay in that browser), so a public-site story should rely on the Add form and the empty/locked state. (2) A horizon not yet reached is BLANK, never zero; a rising market lifts every long, which is why α matters.
- **evidence note:** No claim of edge: tab text — "Not a screen and carries no measured base rate: it is my own hypothetical book, kept honest by never dropping a loser." No playbook strip.

### tracked-picks
- **id:** tracked-picks (tab `picks`, nav "Model Picks"; option structures are tab `opicks`)
- **route:** `#picks` (Stock picks) / `#opicks` (Option picks); the toolbar pair `#picks-kind` > `#f-picks-stk` / `#f-picks-opt` switches them; `#f-picksview` ("▦ Thesis") flips Track ⇄ Thesis on the same rows.
- **anchors:**
  - `.picks-sb table.picks-sb-tbl` — Track record: Horizon · n · Beat SPY · Median α · Median · Range
  - `#picks-kind` — `#f-picks-stk` "Stock picks" / `#f-picks-opt` "Option picks"
  - `#f-picksview` — "▦ Thesis" (Track ⇄ Thesis)
  - `th[data-key="track"]` — Quality dip / Momentum chip
  - `th[data-key="pick_date"]` — Called
  - `th[data-key="alpha_now"]` — α To Date
  - `#f-sector` — Country picker (US / India) · `#mb-tab` — MODEL M-011
- **what it measures:** The cockpit's own daily screen: each evening's top names on two tracks (Quality dip — a pullback above the 200-day average; Momentum), US and India, kept whether they work or not and scored forward at 1–4 weeks against SPY and the stock's sector. Thesis shows the reasoning frozen at pick time.
- **key columns:**
  - `pick_date` (Called) — the evening it was picked; entry is the next close you could have paid · `track` (Track) — Quality dip or Momentum · `rank` (#) — rank within its own track
  - `verdict` (Verdict) — working / failed / too early · `ret_now` (To Date) · `alpha_now` (α To Date) — vs SPY
  - `ret_w1` … `ret_w4` — returns at 5/10/15/20 sessions · `mfe_pct` / `mae_pct`
  - Thesis: `setup` (Setup) · `up10` (up10 — odds of that setup on pick day) · `stop_1_5_atr_pct` (Stop 1.5× — a sizing yardstick, not a recommendation) · `rationale` (Thesis)
- **3 moves:**
  1. Read the Track record table: n, "Beat SPY" share, median α per horizon, and the honest-read note under it.
  2. Press `#f-picksview` (Thesis) for the frozen reasoning; hover a ticker for the written rationale.
  3. Sort `th[data-key="alpha_now"]`; switch `#f-picks-opt` to see option structures and their P&L if expired now.
- **beginner takeaway:** A track record you cannot edit is the only honest way to judge a stock picker — this one included.
- **traps:** (1) Do not call any number here "edge": rows marked "prov." rest on fewer calls than the platform's floor for reading a rate. (2) Picks made on the same evening share that evening's tape, so the engine clusters its confidence intervals by pick date.
- **evidence note:** On-screen text: "THE HONEST READ: across four independent two-year regimes no version of this screen … produced SPY-relative alpha clearing two standard errors — directional edge at 5-10 sessions is not in this data. What held up in every regime including 2022 is right-tail frequency: 38-47% of momentum-track names touch +10% within ten sessions against 13-18% for a random liquid name."

### tracked-ibd
- **id:** tracked-ibd (tab `ibd_summary`, nav "IBD Calls"; faces `ibd_bases`, `ibd_breaks`)
- **route:** `#ibd_summary`; the face switch lives in `#custom-top`: `.ibd-faces > [data-ibdface="ibd_summary"|"ibd_bases"|"ibd_breaks"]` (Summary · Bases · Breakdowns). The toolbar is hidden on Summary (visible on the two ledgers).
- **anchors:**
  - `.ibd-faces [data-ibdface="ibd_bases"]` — face switch (Summary · Bases · Breakdowns), in `#custom-top`
  - `.ibd-sum-top` — headline counts (calls, emails, bases triggered, breakdowns recovered)
  - `.ibd-board table.ibd-sb` — scorecard per side (two `.ibd-board`s: bases then breakdowns)
  - `.ibd-vchips .ibd-vchip` — verdict chips; a click lights those calls in the grid
  - `.ibd-heat` — every call, weekly, coloured by the stock's own return
  - `.ibd-prov` — "prov." marker on rows with too few resolved calls
  - `.ibd-note` — how to read the signs
- **what it measures:** A scorecard on someone else's published stock calls: an investor newsletter's daily "bases and breakouts" (bullish) and "breakdowns" (bearish), tracked forward from the first price a reader could actually act on, with hit rates and median alpha against SPY and against the stock's sector at 1–4 weeks and to date, plus a heat grid of every call.
- **key columns:** (scorecard `table.ibd-sb`)
  - Horizon — W1–W4 (5/10/15/20 sessions) and Now · n — calls that reached the horizon
  - Hit rate — share where the call was right (50% = coin flip) · Median call — middle outcome, sign-flipped so positive = right
  - Median α / α hit rate — vs SPY · Median α Sec / α Sec hit rate — vs the stock's own sector ETF · Worst … Best
  - Ledger columns (Bases tab): `verdict` · `email_date` · `entry_slip_pct` (Slip — how much of the move was gone when the email arrived) · `call_alpha_now`
- **3 moves:**
  1. Read `.ibd-sum-top`, then the Bases scorecard row by row: n first, then Hit rate and Median α.
  2. Compare it with the Breakdowns board — remember a FALLING stock is a win there.
  3. Click a verdict chip (e.g. working) to light those calls in `.ibd-heat`; open a ledger face for the per-call rows.
- **beginner takeaway:** Scoring someone else's predictions the same way you score your own shows whether following them would have paid.
- **traps:** (1) Scorecard figures are sign-flipped (positive = the call was right) while the heat grid shows the stock's own return (red = it fell) — say which you are pointing at. (2) The whole table covers a few dozen calls over a few weeks: rows marked "prov." are provisional.
- **evidence note:** On-screen: "EXTERNAL CALLS, SCORED FORWARD … This is not a scanner and carries no measured base rate: it is a scorecard on somebody else's published opinions." Bases ledger strip: "★ Filter by Verdict · Slip · α To Date". Home tags ★ Tracked `measured` (the scoring is).

### watchlist
- **id:** watchlist (the personal list: the star ☆, the picker `#f-watchlist`, and the retired tab `#watchlist`)
- **route:** `#watchlist` still resolves but has no nav button — My Watchlist as a tab was retired 2026-08-15 and an unstarred browser shows an empty shell ("★ 0 tracked"). The LIVE watchlist controls are on every table: the picker `#f-watchlist` (works anywhere it is visible, e.g. `#rotation`), the ☆ in the Symbol column, and the ＋ shortlist (`#f-short`). Story advice: start on `#rotation`, open the picker, then star a row.
- **anchors:**
  - `#f-watchlist` — the picker button ("All watchlists"); opens the popover `#colmenu.wl-menu` (dynamic: parent `body`; the same element id the column-header menu uses)
  - `.wl-search` — filter box inside the popover (dynamic)
  - `.wl-row[data-val]` — a list, index or country (≈83 rows under COUNTRIES · WATCHLISTS `.wl-seclab`; dynamic)
  - `.wl-star` — ☆ / ★ in the Symbol column (★ = open paper trade)
  - `#f-short` — "✓ Shortlist" (shows only ＋-marked names) · `#f-shortclear` — "✕"
  - `tr.row-marked` (dynamic) — a row marked ＋ by clicking a non-link cell
  - `.wl-bar` (legacy tab `#watchlist`) — "★ N tracked", `#wl-add-in`, `#wl-add-btn`, `#wl-export`, `#wl-import`, `#wl-copy`
  - `.wl-empty` (legacy tab) — "Your watchlist is empty. Click the ☆ beside any symbol…"
- **what it measures:** It measures nothing — it is how you build your own short list. A watchlist filters any table to a named list, an index or a country; the star opens a simulated position that is scored forward; the shortlist marks a few names so you can flip faces (Fundamentals → Performance) on just those.
- **key columns:** (what is on a watchlist row once starred — legacy tab, folded into the ▦ Scanners face)
  - `symbol` (Symbol with ☆) · `_wl_note` (Note — your own words) · `ma` / `side` (trend context) · `setup` / `score` (swing readiness)
  - Candle and chart-pattern columns (`cdl_pattern`, `cp_pattern`, `trigger_price`, `stop_price`, `rr`) · `vol_tier` (climax) · `iv30` / `vrp` / `straddle_edge` (options)
- **3 moves:**
  1. Open `#f-watchlist`, type in `.wl-search`, pick a list or an index (the table narrows to it).
  2. Click a cell (not the name) in two rows to mark them ＋, press `#f-short` — now only those names show; switch `#f-face-fund` and back.
  3. Press ☆ on a ticker: it becomes a paper trade (see tracked-paper).
- **beginner takeaway:** A watchlist is your short list of interesting companies — filter the huge table down to the few you care about, then watch how they do.
- **traps:** (1) The star is not a bookmark: it opens a paper trade at today's close (unstarring closes it). (2) Stars, shortlist marks and notes live in this browser only (localStorage) — "A link restores the VIEW, never the book".
- **evidence note:** None — a workflow tool. Tab text (legacy): "Companies whose setup you liked, tracked in one place across every market… this tab pulls the key metric from each scanner". Curated lists are not gated by the liquidity floor.

---
## APPENDIX 1 — ROUTE & READY TABLE (for the engine and the bundle test; every row was loaded in headless Chrome on a fresh profile)
Format: id · deep link · pre-click (only if not already `.active-btn`) · "ready" selector to wait for. `WL` = `?wl=index%3AS%26P_500`. Allow up to ~10 s on a cold load (Company view ~9 s; ma.json is 19 MB).
- markets · `#rotation` · – · `#table-wrap table.scanner tbody tr`
- markets-performance · `#rotation` · `#f-face-perf` · `th[data-key="mom_score"]`
- markets-fundamentals · `#rotation` · `#f-face-fund` · `th[data-key="fdiv"]`
- markets-capital · `#rotation` · `#f-face-cap` · `th[data-key="roic_spread"]`
- markets-valuation · `#rotation` · `#f-face-val` · `th[data-key="vm_vdict"]`
- markets-bonds · `#rotation` · `#f-face-bonds` · `th[data-key="bd_gap"]`
- markets-scanners · `#highlow`+WL · `#f-face-scan` · `th[data-key="m_ma"]`
- markets-leaderboard · `#rotation?sector=United%20States` · – · `.rot-board table.rot-lead`
- markets-briefing · `#rotation` · `#view-chart` · `#chart-canvas`
- company-overview · `#company=KO` · – · `#cv-verdict .cmp-card`
- company-financials · `#company=KO&sec=financials` · – · `.fin-kpis .fin-kpi`
- company-charts · `#company=KO&sec=charts` · – · `#cmp-grid .cmp-panel`
- company-compare · `#company=KO&sec=peers` · – · `#cv-tw tr[data-sym]`
- company-bonds · `#company=KO&sec=bonds` · – · `.cv-bondlist tbody tr`
- home · `#home` · – · `#h2-heat table.h2-heat`
- macro-sectors · `#macro` · – · `table.ctry-grid`
- macro-countries · `#macro/countries` · – · `table.ctry-main`
- macro-bonds · `#macro/bonds` · – · `th[data-mbsort]`
- macro-gauges · `#macro/gauges` · – · `.mi-tiles`
- macro-fx · `#macro/fx` · – · `.mi-tiles`
- macro-commodities · `#macro/commodities` · – · `.mi-tiles`
- macro-crypto · `#macro/crypto` · – · `.mi-tiles`
- levels · `#highlow`+WL · – · `th[data-key="approach"]`
- gaps · `#gap` · – · `.gap-strip`
- tech-ma · `#ma`+WL · – · `th[data-key="hold10"]`
- tech-swing · `#swing`+WL · – · `th[data-key="score"]`
- tech-candles · `#candles`+WL · – · `th[data-key="pattern"]`
- tech-chartpat · `#chartpat`+WL · – · `th[data-key="status"]`
- tech-volume · `#volume`+WL · – · `th[data-key="tier"]`
- options-scanner · `#options`+WL · – · `th[data-key="iv_pctile"]`
- options-strategy · `#optstrat` · – · `th[data-key="edge_pp"]`
- options-oi · `#oi`+WL · – · `th[data-key="gex_regime"]`
- modelhub · `#mrm` · – · `.h6-call`
- tracked-paper · `#paper` · – · `.paper-sb`
- tracked-picks · `#picks` · – · `.picks-sb`
- tracked-ibd · `#ibd_summary` · – · `.ibd-board`
- watchlist · `#rotation` · click `#f-watchlist` · `.wl-menu .wl-row`

## APPENDIX 2 — CAST CHECK (`bin/cockpit sym`, 2026-10-09; coverage moves daily, so the engine must read live data)
All 30 cast names are in the Markets universe with region "United States" (BABA, PDD, SPOT, RACE are US-listed). One deep link brings both names of a same-sector pair onto one Markets table (both rows verified for KO/PEP):
- Consumer Staples — KO/PEP, COST/TGT: `#rotation?sector=United%20States&gics=Consumer%20Staples`
- Information Technology — NVDA/AMD, AAPL/MSFT, INTC/MU, ORCL/CRM: `…&gics=Information%20Technology`
- Communication Services — NFLX/DIS, GOOGL/META, SPOT/RBLX: `…&gics=Communication%20Services`
- Consumer Discretionary — MCD/SBUX, NKE/HD, TSLA/RACE, BABA/PDD: `…&gics=Consumer%20Discretionary`
- DIFFERENT sectors, so no single scope shows both: AMZN (Consumer Discretionary) / WMT (Consumer Staples); UBER (Industrials) / ABNB (Consumer Discretionary) — use ＋ marks + `#f-short`, or two Company views.
- Capital face / Company Capital card: the reverse DCF is BLANK for AMD, TSLA, AMZN, INTC, BABA, PDD, ORCL (model undefined — typically no positive free cash flow) — good for teaching "blank ≠ zero", bad for a head-to-head Hurdle.
- Bonds face / Company ▸ Bonds: no priced bonds for TSLA, GOOGL, SPOT, PDD (RACE has bonds but no agency rating); every other cast name has rated, priced bonds. RACE has no options row.
- Valuation-model routes/lenses differ by business type (KO/PEP/WMT/COST/TGT = staples route, lens D Dividend; MCD/SBUX/NKE/HD = consumer-discretionary route, lens G Graham; NVDA/AMD/MU/INTC = it route, lens C Cycle) — a ready-made "different yardsticks for different businesses" story.

## APPENDIX 3 — SCREENS FOUND THAT ARE NOT IN THE CATALOGUE (candidates for a later phase)
- ▣ Asset floor (`#f-face-floor`, a sixth Markets face; chips live in `#qchips`: Tier 3 net-net · Tier 2 < ⅔ tangible book · Tier 1 < ½ book · Profitable only · No dilution · Include thin names; US base-rate strip).
- Option picks `#opicks` (via `#f-picks-opt`), IBD ledgers `#ibd_bases` / `#ibd_breaks`, Option Pricer `#models` (Hub M-009), Hub pages `#mrm/outputs|scorecard|models|tools|decisions|compare|policy` and entry tabs.
- Macro Evidence / Stocks pages (`#macro/<face>/evidence|stocks`), the ⓘ Guide panel (`#f-guide` → `#metric-guide`, with ★/⚠ playbook rows and a column tile grid), ▦ Visuals (`#f-visuals`), the header run-status badge `#run-badge`, the theme and skin buttons `#theme-btn` `#skin-btn`, and the column chooser `#f-cols` (inside the ⋯ menu).

## APPENDIX 4 — CODE POINTERS FOR THE ENGINE BUILDER (file:line as of 2026-10-09; peers edit these files, re-grep before relying on a number)
- Routing: `web/app.js` bootRoute 21322 · hashchange 17362 · switchTab 16523 · macroRoute 8158 · MACRO_FACES 8118 · splitHash/viewQuery/applyViewQuery 13840/13765/13785 (VIEW_KEYS = search sector signal stack dir status rvol val wl gics) · defaultWl 13651 · DEFAULT_VAL 13675.
- Faces and toolbar: setFace 16867 (click wiring 16927–16932) · face visibility rules 14794–14800 · renderControls 14663 · render() 16149 (hides `#controls` for `custom:` tabs and errors: 16268–16401) · WL_METRIC_TABS 5694–5698 (hosts of ▦ Scanners).
- Table and menus: renderTable 15732 (th `data-key`, `tr[data-sym]`, row-click = shortlist mark) · openFilterMenu 15418 (`#colmenu`) · renderPlaybook 14876 · PLAYBOOK 6041–6142 · renderGuide 15038 · renderBriefing 15154 (+ `bf_tabs.js` BRIEFINGS per tab) · CHART_DEFAULTS 13940 · renderChips 15077 (returns immediately — retired).
- Markets: TABS.rotation 4229 · rotationTopHtml (leaderboard) 10517 · rotColumns 10475 · rotFundCols 11384 · rotValCols 11132 · rotModelCols 12023 · rotBondsCols 12766 · FUND_VERDICT_META 10675 · VAL_VERDICT_META 10730 · VM_VERDICT_META 11721 · asset floor face: `web/asset_floor.js`.
- Scanners: hlValidatedEdge (Levels chips) 3370 · gapCols 4891 / GAP_DESC_STATIC 4843 · TABS.ma 3413 · swing 3514 · volume 3560 · candles 3613 · chartpat 3667 · optstrat 3734 · options 3882 · oi 3963 · picks 4426 · paper 4471 · ibd_summary 4359 · watchlist 5536.
- Macro: macroChromeHtml 8190 · country grid ctryGridFaceHtml 9421 · Countries board rotCountryHtml 9821 · TABS.mbonds 13061 · TABS.macro (Risk gauges) 4185 · fx 4127 · commodities 4054 · crypto 4097 · pages `web/macro_insights.js` PAGES 39, macroFaceTop 675, macroBackdropHtml 716; the CSS rule that hides the toolbar on non-table pages is `web/macro_insights.css:334`.
- Company: `web/company.js` CV_SECS 44 · cvHashOpts 62 · cvOpenFromHash 144 · cvInjectNav 267 · cvPageHtml 527 · cvPeersHtml 1277 · `web/company_compare.js` CMP_CHARTS 60 · cmpShellHtml 331 · cmpVerdictHtml 1194 · `web/company_fin.js` finTilesHtml 348 · finPanelsHtml 542 · finPaint 979.
- Home: `web/home.js` renderHome2 955 · h2Heat 584 · H2_FUNNEL 822 (evidence tags) · h2Guide ~899. Model Hub: `web/mrm6_core.js` h6TopHtml 370 · pages `web/mrm6_pages.js` (h6HomeHtml 81, h6OutputsHtml 226, h6ScoreHtml 1705).
- Hover briefs (hand-written, reusable for captions): `web/tip_cards.js` CARDS 422–560. Platform evidence texts: PLAYBOOK `why` / `avoidWhy`, tab `desc` strings and `bin/cockpit gloss <column>` (worked examples for ~40 columns: r_1m rs_1m mom_bucket roic_spread exit_multiple hurdle iv_pctile vrp gex straddle_edge …).
