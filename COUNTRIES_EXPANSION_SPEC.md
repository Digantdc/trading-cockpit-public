# 🌐 Countries / Macro / FX — expansion spec (Lane L2)

Written 2026-09-01 against the live tape: `web/data/country_macro.json` (as_of
2026-08-30, 20 markets), `fx.json` (as_of 2026-09-01, 78 rows, 0% null on
rv20/chg/z90 post-repair), `macro.json` (71 rows), `gdp.json` (20 markets), the
four FX/macro parquets, and **three live TradingView probes run today** (two
scanner calls over 300 candidate ECONOMICS symbols; one websocket history pull).
Every number below is measured, none quoted from docs. READ-ONLY lane: this file
is the only artifact.

---

## Verdict up front

**The Countries board already fetches more than it shows, and TradingView serves
far more than it fetches.** Two columns (`bot_usd_bn`, `slope_30_10`) are in the
shipped JSON with full/16-of-20 coverage and simply never rendered
(`app.js:6264-6284` lists 16 keys; those two are absent). Five new ECONOMICS
series verified live today (current account %GDP, core CPI, PPI, industrial
production, retail sales — 20/20, 18/20, 20/20, 20/20, 19/20 markets) can ship
in the existing `fetch_country_macro.py` ECON map with ~30 lines and one
verification pass. The chart websocket **does serve full ECONOMICS history**
(measured today: `USIRYY` monthly to 1993, `INCAG` annual to 1970, via the
existing `tv_ws_history.py --tickers` path), which unlocks the z-vs-5y cell that
fixes the one structural weakness of every macro column: levels of national
series are not comparable across countries, but each country's distance from its
own history is. The biggest operational gap is not a column at all:
**`fetch_country_macro.py` is wired into no run script** (grepped `run_*.sh`;
zero hits) — the file refreshes only when someone runs it by hand, and
`qa_checks.py:161` already expects `cad="weekly"`.

### Ranked adoption shortlist

| # | Item | Cost | Blocked on |
|---|---|---|---|
| 1 | Wire `fetch_country_macro.py` into `run_close_refresh.sh` (weekly guard, after `gdp.py` at line 106) | 3 lines | nothing |
| 2 | Render `bot_usd_bn` + `slope_30_10` (§1) | UI only | nothing |
| 3 | Five new ECONOMICS series (§2) + sanity bands | ~30 lines + verification pass | per-series verification (§2.3) |
| 4 | FX columns on the board (§4) | UI only — fx.json already loaded for the USD toggle | nothing |
| 5 | Macro verdict strip on the board (§7) | UI only | nothing |
| 6 | CRP column replacing any ratings idea (§5) | UI only — `erp` already ships per market | nothing |
| 7 | `country_macro_history.parquet` + z/trend cells (§6) | new writer + one backfill run | item 3 shipped first |
| 8 | World Bank reserves + CA cross-check in `gdp.py` (§3) | ~20 lines | nothing |

---

## §0 Measured state of the lane (2026-09-01)

- `country_macro.json`: 20/20 markets carry GDP; `bot_usd_bn` 20/20 non-null
  (US −73.3, Germany +17.8, Korea 0.0); `slope_30_10` 16/20 (30Y null for HK,
  Sweden, Norway, Poland); `slope_10_2` 19/20 (Norway); 1Y null for 5 markets.
- `fx.json`: 78 rows; `last/chg1d/chg1m/ytd/rv20/z90` **0 nulls**; `atr_pct`
  12/78 null and `carry` 15/78 null because `fx_pairs_ohlc.parquet` and
  `fx_yields.parquet` both end **2026-07-29** and `fx_yields` carries no
  SEK/DKK/NOK/PLN (measured ccy list) — the ASSESSMENT_STATE 0.2 open item.
- USD-base rows exist for **all 14** currencies the 20 markets map to
  (`CTRY_CCY`, app.js:6336) — the §4 FX columns need no new data.
- `macro.json`: 71 rows, no Europe or Singapore band — region classes are US,
  Global, KR, TW, JP, HK, India only (measured class Counter; `COUNTRIES`
  list engine_macro.py:103-109).
- `fetch_country_macro.py` appears in no `run_*.sh`; `country_macro.json` as_of
  lags the tape by 2 days already.

---

## §1 Render what is already pulled

### 1a. `bot_usd_bn` — balance of trade

- **Segment**: `eco` (Economy), after `unemp` (`ctrySegs`, app.js:6557-6558).
- **Column spec** (append to `countryMacroCols()`, app.js:6264):
  `['bot_usd_bn', 'Trade', tooltip, v => isNil(v) ? '—' : (v>0?'+$':'−$') + fmtNum(Math.abs(v),1) + 'bn', [0, 15]]`
- **Heat caveat — size bias**: the raw $bn column mostly ranks economy size
  (US −73.3 vs Sweden +0.1). The heat should run on **annualized % of GDP**,
  computed in the cell from the row's own `gdp_usd_tn`
  (`bot*12/1000/gdp_usd_tn*100`); display stays $bn/month. Measured on today's
  file that puts Singapore at ~+16.8%/GDP and the US at ~−2.9% — the read the
  raw column inverts.
- **Cadence trap for the tooltip**: `_bot_lcl` is the latest **monthly** trade
  balance for most markets (fetch_country_macro.py:85,173-174 converts at the
  live cross). Verify cadence per market during §2.3 (websocket bar spacing
  shows it directly); any quarterly reporter must not be annualized ×12.
- **Tooltip**: "Balance of trade, latest month, converted to USD billions.
  Positive = exports exceed imports. Shaded by the annualized share of GDP, not
  the raw figure — a $17bn German month and a $0.1bn Swedish month are the same
  economy-relative surplus. Read beside Ext debt: a persistent deficit is how
  external debt accumulates."

### 1b. `slope_30_10` — long-end slope

- **Segment**: `crv` (Sovereign curve), directly after `slope_10_2`
  (app.js:6560).
- **Column spec**: `['slope_30_10', '30−10', tooltip, v => isNil(v) ? '—' : fmtSigned(v,2), [0.3, 1]]`
  (measured range today 0.09..1.20; slope_10_2 uses `[0, 1.5]`).
- **Tooltip**: "30-year less 10-year, percentage points. The 10−2 slope prices
  the cycle; this one prices what comes after it — term premium, long-horizon
  inflation risk and duration supply. Japan's 1.20 against Singapore's 0.09 is
  a statement about who must sell the most long paper. Blank where the market
  has no 30Y on TradingView (HK, Sweden, Norway, Poland)."
- Both keys must also be appended to the `dbt`/`crv` key lists in `ctrySegs`
  and are then automatically sortable (app.js:7282-7283 builds the sortable set
  from `countryMacroCols()`).

## §2 New TV ECONOMICS series — probed live today

Two scanner calls, 2026-09-01: 120-symbol suffix discovery over US/IN/JP/DE,
then 180-symbol coverage over all 20 ISOs. Results:

| Series | Symbol pattern | Coverage | Missing | Sample sanity |
|---|---|---|---|---|
| Current account %GDP | `ECONOMICS:<ISO>CAG` | **20/20** | — | US −3.6, TW +17.4, SG +16.7, DE +4.5 |
| Core CPI YoY | `ECONOMICS:<ISO>CIR` | 18/20 | IN, HK | US 2.5, JP 1.8, CH 0.3 |
| PPI YoY | `ECONOMICS:<ISO>PPIYY` | **20/20** | — | US 4.7, DE 3.0 — but SG 33.4, HK 17.7 (see bands) |
| Industrial prod. YoY | `ECONOMICS:<ISO>IPYY` | **20/20** | — | TW +25.6 (AI cycle), DE −0.1 |
| Retail sales YoY | `ECONOMICS:<ISO>RSYY` | 19/20 | IN | US +5.0, DE −2.5 |
| FX reserves | `ECONOMICS:<ISO>FER` | 20/20 | — | **absolute, mixed ccy** — see REJECT |
| M2 | `ECONOMICS:<ISO>M2` | 20/20 | — | **absolute local ccy** — no YoY series served |
| Budget balance %GDP | `GBG/GBGDP/GB/BUD/GOVB/FB/FBG` | **0/20** | all | no suffix recognized; only `GBV` (absolute monthly value) exists |
| Manufacturing PMI | `MANPMI/MPMI/PMI` | **0/20** | all | not served; `BCOI` exists 19/20 but see REJECT |

### 2.1 ADOPT (5 series → ECON map, fetch_country_macro.py:75-86)

`"CAG": "cur_acct_gdp"`, `"CIR": "core_cpi_yy"`, `"PPIYY": "ppi_yy"`,
`"IPYY": "indprod_yy"`, `"RSYY": "retail_yy"`. Sanity bands (BANDS, :92-95):
`cur_acct_gdp (−30, 30)`, `core_cpi_yy (−5, 40)`, `ppi_yy (−30, 60)`,
`indprod_yy (−30, 40)`, `retail_yy (−30, 40)`. PPI needs the widest band and
the loudest tooltip: HK is quarterly and oil-levered small economies (SG 33.4,
NO 23.4 today) print swings no CPI ever will.

**Column placement**: `core_cpi_yy` beside `cpi_yy` in `eco`; a new fourth
macro segment `act` ("Activity") for `indprod_yy`, `retail_yy`, `ppi_yy`,
`bot_usd_bn`; `cur_acct_gdp` joins the `dbt` segment (it is the flow that
drives `ext_debt_gdp`, the stock two columns right — that adjacency is the
point). Keeps `eco` at 7 columns instead of one 11-wide slab.

### 2.2 REJECT

- **`BCOI` as a level column.** It is each country's *own* business survey on
  its own scale — measured today: US 55.6 (ISM convention), Germany 88.8 (Ifo),
  Japan 22 (Tankan), India 111.1, UK −36 (CBI). A cross-country column of these
  is numerology. Only route to a slot: z-vs-own-history once §6 exists.
- **PMI**: not served anonymously (S&P Global licenses it). No free source in
  the allowed set. Drop the idea.
- **`FER`/`M2`/`GBV` as direct columns**: absolutes in vendor-inconsistent
  currency — exactly the `_ext_debt_lcl` trap (fetch_country_macro.py:137-146,
  which took a dual-reading heuristic and one shipped wrong number, Denmark
  7.1% vs real ~110%, to get right). Reserves go via World Bank instead (§3);
  M2 YoY becomes computable from §6 history (monthly bars confirmed) and can be
  proposed then; budget balance has **no adoptable source** — TV lacks the
  ratio, WB's `GC.*` fiscal indicators run 2-3 years stale — reject for now
  and note it as the one hole in a twin-deficits read (CA side ships, fiscal
  side doesn't).

### 2.3 Verification protocol (house trap rule — GDPD/03M precedent)

Per series, per market, **before** shipping: compare the scanner value against
the latest print from the named publisher; pass = same value ±0.1 (rates) or
±0.5pp (ratios) allowing one release of lag; any fail ⇒ that market's key is
dropped (band-check style, never patched). Publishers to check against:
**CAG** — BEA (US), RBI BoP (IN), MoF (JP), Eurostat/ECB (EU12), C&SD (HK),
CBC (TW), MAS (SG), ONS (UK), SCB/DST/SSB (Nordics), NBP (PL).
**CIR** — BLS (US), e/national stat office; **definition trap**: "core" is a
national convention, not one formula — JP excludes fresh food (BoJ), SG
excludes accommodation+private transport (MAS), US/EU exclude food+energy. The
tooltip must say "national definition"; never present the column as one method.
**PPIYY** — BLS final-demand (US), BoJ CGPI (JP), Destatis (DE), C&SD (HK,
quarterly), SingStat manufactured-products (SG). **IPYY** — Fed G.17 (US),
MOSPI IIP (IN), METI (JP), MOEA (TW). **RSYY** — Census advance retail (US),
METI (JP), Eurostat (EU). Record the check in the fetch docstring the way the
GDPD and 03M traps are recorded (fetch_country_macro.py:15-24).

## §3 World Bank additions (gdp.py pattern, api.worldbank.org — free, allowed)

Add to `INDICATORS` (gdp.py:75), same `_wb()` batch call, weekly cadence with
the existing `gdp.py` slot in `run_close_refresh.sh:106`:

- **`FI.RES.TOTL.CD`** — total reserves incl. gold, current USD. This is the
  clean form of what TV's `FER` serves dirty (one currency, one definition).
  Display as **months of imports** where `FI.RES.TOTL.MO` exists (the IMF
  adequacy convention) or reserves/GDP otherwise; annual, so it lives in the
  `dbt` segment as a stock beside `ext_debt_gdp` — the two sides of the
  external balance sheet.
- **`BN.CAB.XOKA.GD.ZS`** — current account %GDP, annual. NOT a column: the
  cross-check for `CAG` in §2.3 (a second source makes that verification
  scriptable instead of manual), and the fallback where a market's CAG ever
  gets band-dropped.
- Taiwan is not a WB reporter (the board already carries a stated DGBAS GDP,
  app.js:7397) — reserves for TW stay TV-`FER` with the dual-reading heuristic,
  or blank. Blank is acceptable; a silent unit guess is not.

## §4 FX columns on the Countries board

`fx.json` is already fetched by the board for the USD toggle
(`countryToUsd`, app.js:6353-6372); every one of the 14 needed USD-base rows
exists with 0 nulls (measured, §0). Zero pipeline work.

- **New segment** `fxs` ("Currency"), rendered from `state.data.fx` rows keyed
  by `CTRY_CCY[market]`, placed after `dbt`: `fx_last` (USD/XXX level, `sig`
  format), `fx_1m` (`chg1m`), `fx_ytd` (`ytd`), `fx_z90` (`z90`).
- **Direction convention, stated in every tooltip**: rows quote XXX-per-USD, so
  **up = local currency weaker**. Heat must be `[0, −2]`-style (negative span):
  a falling cross is the green end for the board's natural reader (a USD
  investor whose local returns it converts). Korea today: `chg1m` −4.09, `ytd`
  −4.87 — the won strength that flips Korea's performance ranking, currently
  explained only in a tooltip (app.js:7536), becomes visible as data.
- US row prints — (no cross); Euro-bloc markets share the EUR row (6 of 20).
- Loading: mirror the `fxMissing` pattern (app.js:7233) — if the segment is on
  and fx.json is absent, kick `loadTab('fx')` and repaint.

## §5 Sovereign rating display

**REJECT printing agency letter grades.** The dashboard auto-publishes to a
public Cloudflare Pages site; Moody's/S&P letter ratings are licensed data
whose redistribution their terms restrict, and a per-country ratings column is
redistribution. **ADOPT the Damodaran-derived form the codebase already owns**:
`markets.py:216-246` sets each market's ERP as 5.00% mature-market base + the
rating-implied country risk premium, and `valuation.json` already ships `erp`
per market to the board (read at app.js:7419).

- **Column** `crp` in the `rate` segment (capital face), derived in the cell:
  `(K[market].erp − 0.0500) * 100` pp. Today's values: 0.00 (US, CA, NL, SE,
  DK, NO), +0.30 (FI), +0.38 (KR), +0.47 (HK, TW, UK†, CH†, FR†), +0.68 (JP),
  +0.72 (IT), +0.79 (PL), +0.99 (ES), +2.20 (IN).
- **Label bands, not letter grades**: 0 → "prime", <0.5 → "low", <1.0 →
  "moderate", ≥1.0 → "elevated". Tooltip: "Country risk premium embedded in
  this market's ERP — the sovereign default spread, Damodaran convention at a
  1.0× multiplier. Derived from the rating, not the rating itself." One number,
  already licensed-clean, already driving the WACCs — showing it also makes the
  ERP column self-explanatory.
- † Audit note while shipping: markets.py maps UK/CH/FR to 5.47% alongside
  Aa3 HK/TW; the UK/France notches (Aa3/Aa3) are worth a re-check against the
  current actions the file itself flags (:239-241). Display inherits whatever
  the registry says — this spec changes presentation, not inputs.

## §6 `country_macro_history.parquet`

- **Schema**: `{date: datetime64, market: str, key: str, value: float64}` —
  long form, one row per (release-month, market, series). Keys = the ECON
  output keys + curve tenors (`c_10Y` etc.) + `slope_10_2`/`real_10y` computed
  at write time.
- **Writer**: in `fetch_country_macro.build()`, after the JSON: read existing
  parquet → concat today's rows stamped with the series' own last-bar date (not
  run date) → `drop_duplicates(["date","market","key"], keep="last")` →
  `common.guarded_to_parquet(df, path, index=False)`. The upsert only ever
  grows, so the 60% floor (common.py:341-374, unit-tested against the real
  27-row fx wipe) is pure insurance — exactly the class of writer it was built
  for. ~45 keys × 20 markets ≈ 900 rows/write; trivially idempotent.
- **Backfill: CONFIRMED FEASIBLE, measured today.** The chart websocket serves
  deep ECONOMICS history: `tv_ws_history.py --tickers
  "ECONOMICS:USIRYY,ECONOMICS:INCAG,ECONOMICS:JPPPIYY" --bars 400` returned
  monthly bars 1993→2026-07 for USIRYY/JPPPIYY and **annual** bars 1970→2025
  for INCAG (cadence differs per series — the bar spacing is also the §1/§2
  cadence verification for free). One detached overnight run over ~20 markets ×
  ~15 monthly series at the file's polite concurrency=4 seeds 30+ years;
  ~150k rows ≈ single-digit MB. Run it as a detached OS process per house rule,
  never agent-supervised.
- **The cell it unlocks** (the actual point): each macro cell gains
  `z5y` = (last − mean of trailing 60 monthly obs) / sd (≥20 obs required,
  else blank) and a 24-obs sparkline — the exact `stats_row` conventions the
  Macro tab already uses (engine_macro.py:295-326). Heat then shades **z, not
  level**, wherever levels are non-commensurable: inflation regimes, PPI
  swings, and the only legitimate future for BCOI. "Swiss CPI 0.4%" is a fact;
  "Swiss CPI 1.8σ below its own five years" is a read.

## §7 Verdict + shortlist strip (house rule: verdict first)

The board's strip today ranks only face columns (`best()`, app.js:7479-7503)
and ignores the macro block entirely. When `+ Macro` is on, append one macro
line built by a `bestM()` twin of `best()` that reads `mval(market, key)`
(app.js:7268-7273) instead of `val(r,k)` and skips the `cov` gate (country
facts have no coverage fraction). Four ranked entries — the 3-4 columns that
rank a country per face, mirroring the stock faces:

1. **Real 10Y** (`real_10y`, high) — "Best paid real rate — Sweden +2.86 · far
   end Taiwan −0.64" (today's tape). The cross-border rate read.
2. **Curve slope** (`slope_10_2`, high) — steepest = growth being priced;
   inverted flagged red. Poland +1.64 / Taiwan +0.23 today.
3. **Inflation** (`cpi_yy`, low) — the deflator for every nominal face column.
4. **External position** (`cur_acct_gdp`, high, once §2 ships; until then
   `govt_debt_gdp`, low) — the funding-risk end.

Same `one()` markup, same "· far end" suffix (the 20-market spread argument at
app.js:7474-7478 applies to macro columns identically).

## §8 Quick gaps — Macro tab and FX tab (measured, max 5 each)

**Macro tab** (`macro.json`, engine_macro.py):
1. **No Europe or Singapore band** — 12 of 20 markets have no row here:
   measured classes stop at US/Global/KR/TW/JP/HK/India (`COUNTRIES`,
   engine_macro.py:103-109). Add (DAX, FTSE 100, CAC, SMI, STI) + USD/SGD
   crosses as new country blocks; TVC/XETR index symbols exist in the same
   families the file already uses. FX side is already in `fx_series.parquet`
   (27 ccys measured).
2. **No non-US sovereign yields** — the method footnote still says foreign 10Y
   has "no free daily source" (engine_macro.py:7-8,429-431) while
   `fetch_country_macro.py` fetches 20 live `TVC:xx10Y` every run. Add a
   "Global rates" class (JP/DE/GB/IN/CN 10Y) fed from the same symbols; the
   footnote claim is measured-false today.
3. **No US curve-slope row** — US02Y and US10Y are both fetched (:53,55) but
   the 10−2 spread, the one rates ratio with a regime read, is not in `RATIOS`
   (:89-100). Add as a pts-unit ratio row (computed as difference, not
   quotient — needs a small special case).
4. **Yahoo-keyed namespace debt** — every series key is still a Yahoo ticker
   (`ES=F`, `^VIX`; INSTRUMENTS :31-86) with TV_MAP translating, and `import
   yfinance` runs unconditionally (:18) though gated by ALLOW_YF at :191. Works,
   but every new instrument costs a fake-Yahoo key invention; migrate keys to
   TV symbols when Europe lands (item 1 forces the choice anyway).
5. **India VIX has no term structure / percentile context** — INDIAVIX row
   carries level+z90 only; VIX gets VIX3M and the VIX/VIX3M regime ratio while
   the India band gets nothing comparable. At minimum add INDIAVIX 1y
   percentile (computable from the parquet history already stored, 54 symbols
   measured).

**FX tab** (`fx.json`, engine_fx.py):
1. **Stale swing layer** — `fx_pairs_ohlc.parquet` and `fx_yields.parquet` end
   2026-07-29 (measured), leaving `atr_pct` 12/78 and `carry` 15/78 null. The
   0.2 repair agent owns the refresh; the tab-side fix is a staleness stamp on
   the ATR/Carry columns when the underlying parquet date lags `as_of` by >5
   sessions, so the columns say "stale", not blank.
2. **No Nordic/PLN yields** — `fx_yields` ccy list has no SEK/DKK/NOK/PLN
   (measured), so carry is blank on every pair the four newest board currencies
   touch. `TVC:SE02Y/DK02Y/NO02Y/PL02Y` are the same family the file already
   pulls; extend the yield puller's list.
3. **No verdict strip** — the tab opens on a 78-row table + board with no
   ranked read (fx TABS entry, app.js:3109; contrast the Countries strip).
   Add three entries from existing fields: most stretched (|z90|, sign-aware),
   best carry-to-vol (`carry`/`rv20` — computed in the strip, both fields 0-null
   on the carry-covered rows), biggest 1M mover in ATR units (`move_atr`).
4. **Carry-to-vol not a column** — `carry` and `rv20` sit 6 columns apart; the
   FRM-standard ratio (carry earned per unit of realized vol) is the one-number
   attractiveness rank and costs a derived column beside `carry_20d`.
5. **Measured FX fade edge is tooltip-only** — the 2020-26 result (strengthened
   currencies give back −0.39%/20d, t=−6.9; weak side does NOT bounce, t=1.6)
   lives in the desc/tooltips (app.js:3112,3134). Surface it: a small "fade
   candidate" chip on rows with `move_atr` ≤ −8 or `rng52w` ≥ 95 vs USD — the
   pre-registered condition, displayed, not a new model.

---

## §9 Consolidated ADOPT / REJECT

**ADOPT**: wire fetch_country_macro into run_close_refresh (weekly);
`bot_usd_bn` + `slope_30_10` columns; ECONOMICS `CAG/CIR/PPIYY/IPYY/RSYY` with
sanity bands + §2.3 verification; WB `FI.RES.TOTL.CD`(+`.MO`) and
`BN.CAB.XOKA.GD.ZS` cross-check; FX segment on the board (4 cols, inverted
heat); CRP derived column with neutral band labels; history parquet + websocket
backfill + z5y/spark cells; `bestM()` macro verdict strip; Macro-tab Europe/SG
bands, global-10Y class, 10−2 row; FX-tab Nordic yields, staleness stamps,
carry/vol column, verdict strip, fade chip.

**REJECT**: BCOI level column (non-commensurable national scales — measured US
55.6 vs DE 88.8 vs JP 22 vs IN 111.1); PMI (not served; licensed); TV `FER`/
`M2`/`GBV` absolutes as columns (mixed-currency trap, Denmark ext-debt
precedent); budget-balance column (no TV ratio suffix exists — 7 candidates
probed 0/20; WB fiscal 2-3y stale); agency letter-grade ratings (licensing +
public deploy); REER/PPP fair-value columns (BIS REER not in the allowed source
set; WB REER annual-only — too stale for a trading read).

## §10 Validation route (house rule: no UI slot without edge-lab standard)

Every column in this spec is **descriptive context, and must be labeled as
such — none claims a forward edge, so none needs a backtest to ship.** The
three items that brush against signal-hood, and their routes if ever promoted:

- **FX fade chip (§8-FX-5)**: displays an already-measured pooled result
  (per-currency demeaned, date-clustered bootstrap, t=−6.9). Promotion to a
  scored signal ⇒ edge-lab re-run: chronological train/test split at 2023,
  date-clustered SEs, BH correction across the strategy family, forward ledger
  before any sizing language.
- **Curve-slope / real-yield country ranking (§7)**: if the strip ever becomes
  "overweight steep-curve markets", that is a country-rotation model ⇒ validate
  on country index forward returns (the board's own med_3m by market), monthly
  rebalance, from 2000 where index history allows, date-clustered inference,
  BH across the 4 strip metrics. Until then the strip stays a ranked *reading*.
- **z5y stretch cells (§6)**: z-scores are display normalization. Any
  mean-reversion claim ("CPI z>2 fades") ⇒ same route as the fade chip.

## §11 CFA/FRM method notes for the master map

See structured output `cfa_frm_inputs`; the load-bearing ones: Fisher real-rate
comparison (live), Damodaran CRP (adopt as display), direct standardization
(already the board's core estimator), carry-to-vol (adopt), twin-deficits
(half-adoptable: CA yes, fiscal no source), term-spread recession read (extend
with 30−10), z-normalization for non-commensurable series (adopt via §6),
survey-level cross-country comparison (reject), PPP/REER fair value (reject on
source constraints).
