# Sector weight, size and GDP build — refined spec (2026-08-30)

## What was asked (verbatim, 5 items)
1. Check India multiples/data accuracy — "Rev G looks too high".
2. Market cap on Fundamentals / Capital / Performance, so companies sort by size and
   show their % share of the market.
3. P/E on the sector leaderboard.
4. Replace the leaderboard's MEDIANS with sector-WEIGHTED figures
   ("TCS's share of IT and its forward P/E contribution").
5. Sector contribution to the country's GDP.

## What is actually wrong, measured (answers #1)

**The India numbers are faithfully carried.** A live TradingView scanner call on
2026-08-30 reproduced every stored value exactly (RELIANCE ₹17.38T cap, P/E 23.31,
Rev G +15.00; TCS P/E 17.02, Rev G +7.70). No transport, FX or rounding defect.

**The defect is the SECTOR AXIS, not the values.** `universe.csv` derives GICS-11 from
TradingView's coarse industry taxonomy through one lookup table
(`fetch_us_universe.INDUSTRY_GICS`). Several TV industries straddle two or three GICS
sectors, and the table has to pick one. India's "Information Technology" bucket
therefore contains, among 52 names:

| Name | Filed | GICS-11 truth |
|---|---|---|
| Eternal (Zomato) | IT | Consumer Discretionary |
| Info Edge (Naukri) | IT | Communication Services |
| PB Fintech | IT | Financials |
| Motilal Oswal Financial | IT | Financials |
| CRISIL | IT | Financials |
| Hitachi Energy India | IT | Industrials |
| APAR Industries | IT | Industrials |
| Honeywell Automation India | IT | Industrials |
| Zen Technologies, Data Patterns | IT | Industrials (Aerospace & Defense) |

Eternal alone carries +190.5% revenue growth and $32.8B of cap. That is why India IT
prints a **+17.5% median Rev G** against ~6-13% for the actual IT-services majors.

It is **not an India-only bug**: the same table files SPOT, RDDT, PINS, MTCH, TME,
BIDU, Z, FWONA and Thomson Reuters as Information Technology in the US and Canada.
99 names above $2B sit in the buckets GICS splits differently.

**Second, separate finding:** a MEDIAN over an equal-weighted sector is the wrong
summary for a market question. Canada Materials shows a +49.5% median Rev G because
the sector is 185 names, most of them junior miners growing from nothing. The typical
company and the sector are different objects.

## What gets built

### A. Sector-axis fix (correctness)
- `pipeline/sector_overrides.py` — a curated, sourced symbol→GICS-11 override table
  covering every India name in an ambiguous TV industry and every global name ≥$2B in
  the four buckets GICS genuinely splits.
- `pipeline/fix_sectors.py` — idempotent post-pass over `universe.csv`; runs in
  `run_all.sh` after each universe build, so every engine inherits one axis.
- Solar module/cell makers (Waaree, Premier, Emmvee) stay in IT: GICS puts solar
  cell and module manufacturers in Semiconductors & Semiconductor Equipment.

### B. Size and share (answers #2)
- `mcap` (USD, FX-normalised) shipped on rotation and valuation rows — it already
  existed on fundamentals rows but was never surfaced.
- Two new columns on all three company faces: **Mkt Cap** and **Wt %** (share of that
  company's own market's covered cap). Sortable.
- Denominator is stated: the covered universe, not the true exchange total.

### C. Weighted leaderboard (answers #3 and #4)
A **Weighted ⟷ Typical** toggle on every sector board and the country board.
Weighted is the default. Weighted does NOT mean "cap-weighted mean of a ratio" —
that estimator is upward-biased by high-multiple names. It means the sector is
rebuilt as one synthetic company and the ratio is taken once:

| Column | Weighted definition |
|---|---|
| P/E, Fwd P/E | Σ market cap ÷ Σ earnings (aggregate = harmonic, index convention) |
| EV/S, EV/EBITDA, P/B | Σ EV ÷ Σ revenue, etc. |
| Rev G | Σ revenue_TTM ÷ Σ revenue_prior − 1 |
| EPS G | Σ net income ÷ Σ net income prior − 1 (aggregate earnings growth) |
| Op Mgn | Σ EBIT ÷ Σ revenue |
| Return | Σ NOPAT ÷ Σ invested capital (Σ NI ÷ Σ equity for banks/REITs) |
| FCF Yld | Σ FCF ÷ Σ market cap |
| Breadth (Mgn Exp, Rev Acc, Beat Both, Profit%) | cap-weighted share |
| Returns (1W…1Y) | Σ cap_begin × r ÷ Σ cap_begin — an exact index return |
| Capital-face rates (WACC, Perp g, ROIC−WACC…) | cap-weighted mean, labelled as such |
- **P/E added** to the fundamentals board (`med_pe` was already computed and unused).
- Each sector row carries its **top 5 contributors** — symbol, weight %, and that
  name's contribution to the sector's Fwd P/E — which is the literal "TCS's share of
  IT" ask.
- Coverage % shipped per weighted cell; a cell built on under 60% of sector cap is
  faded, because an aggregate over half a sector is not the sector.

### D. GDP (answers #5, with the fake precision removed)
GDP-by-industry is a national-accounts statistic on the ISIC/NIC taxonomy. It does not
crosswalk cleanly to GICS-11 (Consumer Discretionary spans vehicle *manufacturing* and
*retail trade*). Rather than invent a mapping, ship the two ratios that are exactly
computable and answer the same question:
- **Cap/GDP** — the sector's listed market cap as a % of the country's nominal GDP.
- **Rev/GDP** — the sector's listed revenue as a % of nominal GDP (caveats stated:
  revenue is not value added, and multinationals earn abroad).
- A per-country strip: total listed cap ÷ GDP (the Buffett indicator per market) and
  the World Bank agriculture / industry / services value-added split as real-economy
  context, kept on ITS OWN taxonomy and never crosswalked into the GICS table.
- `pipeline/gdp.py` — World Bank API (free, no key, no per-call billing), cached to
  `data/gdp.json` with indicator id, vintage year and fetch date. Taiwan is not a
  World Bank reporter and carries a stated DGBAS figure with its year.

## Out of scope, deliberately
- No point-in-time history: fundamentals remain a snapshot, so nothing here is
  backtestable, exactly as the tab already says.
- No float adjustment on the weights — full cap, stated.


---

## SHIPPED 2026-08-30 21:55 IST

Live at https://markets.digantdc.com (Cloudflare Pages, project digantdc-markets).

Data layer
- `pipeline/sector_overrides.py` (93 curated symbol→GICS-11 entries) + `pipeline/fix_sectors.py`,
  wired into `run_all.sh` and `run_close_refresh.sh` after every universe build. 85 names moved.
  India IT: 52 names → 37; median Rev G 17.5% → 14.7%.
- `pipeline/gdp.py` → `data/gdp.json` + `web/data/gdp.json`. World Bank, 7 markets live +
  Taiwan as a stated DGBAS constant.
- `fetch_fundamentals.py`: USD levels in `derive()`, `sector_rows()` rewritten to ship
  `med_*` / `wt_*` / `cov_*` + `cap`, `cap_share`, `rev`, `cap_gdp`, `rev_gdp`, `top`;
  new `market_totals` block.
- `fetch_valuation.py`: `mcap_u` on every row, `wt_*` cap-weighted sector aggregates,
  EV/EBITDA aggregate masked for Financials/Real Estate like the ratio columns.
- `engine_rotation.py`: `mcap` joined from the fundamentals snapshot (97% of rows),
  cap-weighted sector and market returns using BEGIN-of-window weights, `cap` / `cap_share`.

Front end (app.js) — note the boards had just been rebuilt by a parallel session to aggregate
the FILTERED rows live, so the weighted face had to be implemented client-side too:
- `_wtAgg()` reconstructs every level from ratios already on the row (revenue = cap ÷ P/S,
  net income = cap ÷ P/E, EV = EV/S × revenue, invested capital = 100 × EBIT ÷ ROIC …), so the
  weighted face costs ZERO extra payload. The pre-tax IC reconstruction is exact because the
  statutory rate is constant inside a market × sector bucket and cancels.
- `applyAgg()` stamps the chosen family onto the keys the ~50 existing column definitions
  already read, so sorting, the country standardization, the verdict strip and the export all
  follow the toggle without knowing it exists. Medians stay reachable as `typ_*`.
- `⚖ Weighted / ≈ Typical` chip on all three sector boards and the country board; on Weighted
  the country own/world mix switches from company counts to sector cap.
- `Mkt Cap` + `Wt %` company columns on all three faces; `Mkt Cap` / `Wt %` / `Cap/GDP`
  (+ `Rev/GDP` on Fundamentals) on the sector boards; `Mkt Cap` / `Cap/GDP` on the country
  board; `P/E` added next to `Fwd P/E`.
- `aggCell()` fades any weighted cell built on under 60% of sector cap and carries the other
  face plus the coverage figure in its tooltip. Wt % carries the top five constituents.

---

# Addendum — Wt % is now float-adjusted (2026-08-30, later same day)

## The defect

The size pair shipped above answered *"how big is this business"* twice. `Mkt Cap`
was full capitalisation, and `Wt %` was that same number over the market's total —
which is **not** how much of a market a name is in any sense a holder can act on.

The tooltip already conceded the point ("the right number for how big is this
business and the wrong one for how much of it can I buy") but the *weight* column
was built on it anyway. On the India tape that is not a refinement:

| | free float | Wt % before | Wt % now |
|---|---|---|---|
| HDFC Bank | 99.6% | 2.58% | **5.52%** |
| ICICI Bank | 97.2% | 2.38% | **4.96%** |
| Reliance | 48.6% | 4.04% | **4.22%** |
| L&T | 84.8% | 1.29% | **2.35%** |
| Infosys | 89.1% | 1.08% | **2.06%** |
| TCS | 28.2% | 1.97% | **1.19%** |
| **LIC** | **10.0%** | **1.24%** | **0.27%** |

The visible symptom was the ordering: LIC (96.5% government-held) outranked Infosys,
and TCS outranked both banks. The new column reproduces the published Nifty 500
ordering — HDFC Bank, ICICI, Reliance, Bharti — because that is what an index
provider computes.

India is the worst case on the tape and that is why it surfaced there first: its
covered universe is **47% free float**, the lowest of the twenty markets. Norway is
49% (Equinor is two-thirds state-owned), Poland 54%, Korea 68%, Hong Kong 70%; the
US is 94%, which is why the defect was invisible on the US board.

## What changed

**Source.** `float_shares_percent_current` added to the scanner call in
`fetch_fundamentals.py` — 97–100% populated in all twenty markets. Every row now
ships `float_pct` and `mcap_ff` (free-float cap, USD); `engine_rotation.py` carries
both onto `rotation.json` so the momentum face never has to fetch the 12.6MB
fundamentals payload just to weight a column.

**Rule, applied in one direction only.**

- `Wt %` — company **and** sector — is float-adjusted, on both sides of the ratio.
  Weights still sum to exactly 100.00% per market (verified on all 20).
- `Mkt Cap` stays **full** cap. What a business is worth and how much of it can be
  bought are different questions and both belong on the row.
- Sector *aggregate ratios* (P/E, ROIC, growth) stay on full cap. "The sector as one
  company" means the whole company, and Sum/Sum is invariant to scaling both sides.
- Cap-weighted *returns* stay on full cap begin-of-window weights, unchanged.
- A name with no vendor float factor falls back to full cap for its own weight
  rather than being dropped from the denominator — one missing datum must not
  inflate every other name in the market.

**Both numbers stay reachable.** The Mkt Cap cell now carries, on hover, the cap in
the currency its Close is quoted in (`₹8.48T (8.48 lakh crore)` for TCS — the fix for
reading a dollar cap beside a rupee price) plus the float factor and the investable
cap. The Wt % cell carries the unadjusted weight beside the adjusted one. The sector
board's top-five constituent list is ranked and weighted on float too, so it explains
the number it sits under.

**Also:** `fmtMoney` gained a trillion tier. NVDA printed `$5,243.0B` and the US
covered cap `$60,317.0B`; they now read `$5.24T` and `$60.32T`.

## Known data limit

TradingView's float factor for **LICI is 10.0%** against a true ~3.5% (GoI holds
96.5%), so its weight is still roughly 3× too high at 0.27%. Every other India name
spot-checked matches the published promoter holding within ~2pp (TCS 28.21 vs 28.23,
HUL 37.74 vs 38.1, Bajaj Finance 43.74 vs 45.3). Not corrected by hand — a
hand-patched vendor field is how a taxonomy rots.

---

# Addendum — basis honesty, market totals, collapsed legends (2026-08-31)

## What was asked (verbatim, 4 items)

1. UPDATE the returns to market cap weighted based on each sector for all markets.
2. Explanation below the table takes too much space — one line then read more, or better.
3. Should the capital leaderboard also move to weighted average instead of median?
   Same legend problem there.
4. Add a total row at the foot of the Fundamentals and Capital leaderboards
   (same as the Performance one).

## Assessment: #1 and #3 were already shipped, and that is the finding

The returns on the sector leaderboard and the Capital board have been cap-weighted
since 2026-08-30 — `⚖ Weighted` is the persisted default, `AGG_MAP` stamps `wt_*`
onto the `med_*` keys the columns read, and returns use begin-of-window weights,
`cap / (1 + r)`. Nothing needed switching on.

That the owner asked for both anyway is the defect. The board never said what it
was doing where the eye lands:

* every column tooltip on the momentum and Capital boards still opened with the
  word **"Median"** in both modes — on the default mode, a description of an
  estimator the board is not using;
* the momentum board's title said `green = money rotating in`, while the
  Fundamentals and Capital titles did say `cap-weighted` / `median`;
* the one fact that changes what every number means sat in the middle of a
  nine-line legend nobody reads.

So the fix is disclosure, not re-aggregation.

## Real defects found while assessing, and fixed

**RS Mkt was on two different bases at once.** `liveSecsRs` subtracted the market's
**median** 3-month return from a sector return that followed the chip. On the
default mode that is not a relative strength at all — it is the weighted-vs-median
gap of the whole tape with a sector effect buried in it. US Materials printed
`RS Mkt −0.4%` while the same row read `3M +3.1%` against a `+1.3%` market. The
market baseline now follows the chip, so the column reconciles by inspection:
India Capital Goods `5.1 − 4.5 = +0.6`, Metal & Mining `−5.2 − 4.5 = −9.7`.

**The country board recombined sector RETURNS on today's cap.** `countryAgg`
weighted every metric by `s.cap`, which for a return puts back exactly the
look-ahead the name-level weights avoid — and it did not reconcile: the US row
read `3M +1.5% · 6M +11.3% · YTD +13.6%` where the sector board's market total
read `+1.3% · +10.1% · +12.8%`, though both are the same weighted sum over the
same names. `_wtAgg` now exports `capb_1w … capb_1y` (the begin-of-window cap each
return was pooled on) and `countryAgg` uses it as the cross-sector weight for the
return columns, building one world-weight map per weight basis. The two boards now
agree to the last printed digit on all twenty markets.

**`countryPerfSecs` is dead.** `rotCountryHtml` feeds every face from
`liveSecs(cRows, 'sector_raw')`; the median-only per-market×sector builder is
unreferenced. Since deleted (app.js v295).

## What changed

**A. The basis is stated where the eye is (#1, #3)**

* `basisTips(cols, skip)` stamps every column tooltip on the momentum and Capital
  boards with what the chip is doing — `⚖ WEIGHTED — the sector rebuilt as ONE
  COMPANY at market-cap weights, not a median` — and strips the stale leading
  "Median" from the body so the two halves cannot contradict each other. Breadth
  columns get their own line (share of **CAP** on ⚖, share of **NAMES** on ≈).
  A tip that already spells out both modes is skipped, detected by the `⚖` in its
  own text rather than by a list that would rot. `ad`, `leader` and the two `idx`
  columns are exempt: a headcount and a real index symbol do not follow the chip.
* The momentum board's title now carries `· cap-weighted` / `· median`, as the
  other two already did.

**B. Legends: one line open, the rest on demand (#2, #3)**

`legendBlock(id, lead, rest)` + `basisLead(extra)`. The line that stays on screen
is generated from the live chip, so it can never describe the other mode; the rest
sits behind a `Read more` pill, remembered per board in `dash-leg-<id>`. Applied to
all four boards (perf, fund, cap, countries). Measured at 1238px: **211px → 33px**,
about 85% of the block reclaimed. Toggling flips one class and does **not**
`render()` — repainting thousands of rows to open a paragraph is not a trade worth
making.

**C. Pinned market total on every board (#4)**

The per-bucket aggregation was extracted from `liveSecs` into `secAggRow(rows,
region, market, sector)`. `secTotalRow` calls it over a whole market and
`applyAgg`s the result, so the total is built by the same function as the rows and
rendered through the same column cell functions — including the Capital board's
coverage-fading wrapper. It therefore cannot drift from the rows in definition,
formatting, fading or the ⚖ / ≈ switch. Only `leader` is overridden (a market's
top momentum name is a different question).

* It is **not** the sum of the sector rows. A Sum/Sum multiple over a market is
  not the sum of its sectors' multiples, and the median of a market is not the
  median of its sectors' medians. The only correct total is a re-aggregate over
  the underlying companies.
* Banded mode (no region filter) closes **each market band** with its own total —
  20 bands, 20 totals — never one pooled across Tokyo and Mumbai. Verified: every
  total's name count and market cap matches its band header exactly.
* The momentum board's old hand-keyed 15-cell `TOT` map and `marketTotalRow` are
  deleted; that board now uses the shared path and keeps its market-index cells by
  joining `idx_ticker` / `idx_1m` / `idx_ytd` onto the total row (the Sector cell's
  own renderer picks the ticker up and links the market chart). `rs_region_3m` is
  nulled there — a market cannot lead itself.

## Verified in the browser

US whole tape, ⚖ Weighted: Perf total `3,593 · $105.88T · 100.0% · 344% · +0.1% /
+3.9% / +1.3% / +10.1% / +12.8%`; Fundamentals total `Fwd P/E 19.0× · P/E 22.0× ·
EV/S 3.4× · FCF Yld 2.8% · Rev G +9.9% · Op Mgn 16.6% · Return 12.8%`; Capital
total `ROIC−WACC +19.1pp · ROIC 28.9% · Exit 15.4× · EV/EBITDA 16.2× · Perp g
7.22% · Req g 14.4% · Hurdle −2.6pp`. Country own-mix returns equal the sector
totals exactly on all 20 markets. Flipping to ≈ Typical moves the total with the
rows (India market 3M `+4.5%` → `+4.7%`) and RS Mkt reconciles in both modes. No
console errors.

## Known gap, not fixed

`Breadth 50d` on the country board still recombines sectors on full sector cap
while each sector's own breadth is over the cap it could **evaluate**, so the
country row can differ from the sector board's total by a point (US 57 vs 56).
Closing it needs a per-breadth denominator exported for every breadth key; the
1-point error is smaller than the coverage caveat already on the column.

## Follow-up same day — "still shows median"

Reported against the Capital board's `ROIC−WACC` header tooltip. Two causes, one
stale and one real.

**Stale:** the page was running a cached `app.js`. Verified in a clean load that
every `th[data-vsort]` on that board already carried the `⚖ WEIGHTED —` stamp.

**Real, and the more useful half:** striking the leading word "Median" was not
enough. Four Capital tips and five country tips went on describing **"the typical
company in this sector"** — the `≈` estimator spelled out in words rather than
named — and that is the exact phrase in the reported screenshot: *"Negative means
the typical company in this sector destroys value as it grows."* A prefix that
says "not a median" above a body that says "the typical company" is worse than
either alone.

So the de-median pass became a table, `DEMEDIAN`, applied under `⚖` only, most
specific pattern first so a looser one cannot re-match what an earlier one already
replaced, with `■` standing in for the unit word until the end (the same tip
serves a sector row and a market row):

    ^Median (.)                                      -> capitalise, drop the word
    the typical company|name in this sector          -> the <unit> as a whole
    the market’s|sector’s|its|this market’s typical … -> the <unit> as a whole
    the typical company|name                         -> the <unit> as a whole

`basisTips(cols, skip, unit)` now takes the unit, and the **Countries board** gets
the stamp too, in the `market` unit — it obeys the same chip and had the same
stale phrasing. Segment-label tooltips were carrying it as well and are now
mode-aware: the sector board's `Returns` block, the country board's six-window
`Returns` block, and the `Vs index` block, which claimed a gap against "the median
beside it" when on `⚖` the neighbour is not a median. Four mode-independent asides
lost a misleading "median" too (`a median 8.6% WACC` -> `an 8.6% WACC`,
`a median P/E can look reasonable` -> `a headline P/E`, `a median over dozens` ->
`an aggregate over dozens`, `read it before any median on the row` -> `any figure`).

**Why it was read wrong twice.** The chip pair carried the same soft pill styling
as `Filtered` / `Full tape` beside it, so the one control that decides what every
number MEANS looked like one filter among several. The active `⚖` / `≈` chip is now
a solid accent fill (`button.ctry-mix.agg-chip.active`), and the basis word in each
board title moved out of the muted grey run into accent (`.basis-word`).

**Audit, not spot-check.** A DOM sweep over `.rot-board [data-tip]` across all six
board × face combinations (sector perf/fund/cap, country perf/fund/cap) for
`/\b[Mm]edian\b|\btypical (company|name)\b/`, excluding tips that legitimately
describe BOTH modes, returns **zero** hits under `⚖`. Under `≈` the original
median wording is untouched, which is correct there.

## Addendum — 2026-09-17: share classes and float overrides
- **A+H companies are weighted by share class** (Hang Seng / CSI convention):
  the Hong Kong line carries H-share capital at the H class float, the China
  line A-share capital at the A class float. Weights ship in
  `web/data/dup_lines.json` `split` (`w_cap`, `w_lvl`); every total runs through
  `pipeline/share_classes.weighted_view` (browser: `scaleSplit` in app.js). Full
  write-up: DATA_CONSISTENCY_FINDINGS.md Phase 3.
- **Null floats**: `pipeline/float_overrides.py` fills a TV-null float with a
  sourced class float, only where TV serves nothing. First entry China Mobile
  0941.HK = 28.7% (parent 68.79%, Annual Report 2025). A served value is never
  overridden (LICI's vendor error stays as documented above).
