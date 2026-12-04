# Seasonality face (Macro ▸ 📅 Seasonality) — state file

Started 2026-10-23. Resume from this file; never re-derive. Owner ask (verbatim gist): month / quarter / week
performance over the last 30 years, test "H1 beats H2" and "October is always down", country-wise indexes
(S&P, Nasdaq, Nifty…), interactive charts + cards, a new tab in Macro; "think like a top trader, go deeper,
refine the prompt first, then build".

## Refined prompt (what we are building)

**Question the page answers:** *Which calendar patterns in world equity indexes are real enough to act on, which
are folklore, and what do they say about the next few weeks from today?*

**Universe:** the benchmark index of each of the Cockpit's 22 markets, plus US depth (S&P 500, Nasdaq Composite,
Nasdaq-100, Dow, Russell 2000), India depth (Nifty 50, Sensex, Nifty Bank), Euro Stoxx 50, CSI 300. TradingView
daily closes only. Local currency AND US-dollar view (owner invests from Singapore; Nifty in USD ≠ Nifty in INR).

**Windows:** last 10 / 20 / 30 complete years (default 30Y = 1996–2025) and Full history (daily data, capped at
1950). The current year is never in the statistics; it is drawn as "this year so far" against them.

**What the owner asked:** month, quarter, week-of-year, H1 vs H2, "October is down".

**What a top trader would also ask (built in):**
1. *Real or luck?* Every pattern carries a label — **Holds up / Leans / Noise** — from a fixed rule: t-test,
   first-half vs second-half agreement, median agrees with mean, and Benjamini–Hochberg across every test on the
   screen (12 months × ~29 indexes ≈ 350 tests; ~17 would look "significant" at 5% by pure luck — the page says so).
2. *Mean or a couple of crashes?* Median and hit rate beside every mean; every year's value as a dot (Oct 1987,
   Oct 2008 visible as the outliers they are).
3. *Does it still work?* 10Y/20Y/30Y/Full switch + early-half vs late-half check on every cell.
4. *Down, or just volatile?* Realized volatility by month next to returns ("October is the crash month, not the
   down month" — test it).
5. *What does it say now?* From-today outlook (1W, 1M, 3M, to year-end, 6M, 12M) per index with hit rates;
   this year's path over the seasonal path.
6. *Cycles.* Year filters: US presidential cycle (2026 = midterm year), India general-election years, after an
   up/down year, January up/down.
7. *Same everywhere?* Cross-market matrix + agreement count; local vs USD.
8. *Tradeable?* Simple rules vs buy-and-hold: Sell in May (hold Nov–Apr), H2 only, skip September —
   CAGR, max drawdown, time invested (no costs, no dividends, cash at 0% — stated).
9. *Finer timing:* turn-of-month, day-of-week, week-of-year, Santa rally, first five days, January barometer,
   pre-holiday sessions.
10. *What's normal pain?* Annual return vs intra-year max drawdown, every year.
11. *Halves done right:* calendar H1/H2 AND the "Halloween" halves (Nov–Apr vs May–Oct), each year paired.

**Pages** (`#macro/seasonality/<page>`): Summary · Months · Year path · Halves & quarters · Weeks & days ·
Calendar · Method. Summary-first (verdict call → tiles → path chart + "what it means now" → holds-up / myths
cards → cross-market from-today strip). Dense matrices, numbers on bars, one-line explanations with a folded
"How to read", plain English, no LaTeX, subtle red/green, reference lines in --cvc-orange.

## Architecture
- Data: `pipeline/build_seasonality.py` (+ `pipeline/seasonality_universe.json`) → `data/seasonality_history.parquet`
  → `web/data/seasonality/index.json` (all indexes: monthly returns, vol, from-today fwd, per-year daily-derived
  series, meta) + `web/data/seasonality/d/<id>.json` (daily closes, lazy per focus index).
- UI: `web/seasonality.js` + `web/seasonality.css` (hook-in); app.js edits = registry lines only (TABS.mseason
  virtual tab, MACRO_FACE_TAB, MACRO_FACES, MACRO_PAGES, curMacroFace, macroRoute, switchTab face map, chrome
  horizon exclusion). Stats computed in the browser (deterministic: t-test + halves + BH, no bootstrap) so
  every window / currency / year filter recomputes; Python carries a reference implementation for parity tests.
- Nightly: one line in `run_close_refresh.sh` (`build_seasonality.py --append`), main session adds it.

## Lanes
| id | owner | status |
|---|---|---|
| season-data | cockpit-builder agent, brief `state/briefs/season-data.md`, report `state/LANE_season-data.md` | started |
| season-ui | main session (seasonality.js/.css + app.js/index.html registry) | started |

## Progress log
- 2026-10-23: recon done (TV anonymous socket returns 20k daily bars: SPX→1875, DJI→1947, NI225→1949,
  IXIC→1971, SENSEX→1979, NIFTY→1990). Spec written. Lanes started.
- 2026-10-23 UI built (localhost): web/seasonality_kit.js (stats + calendar + pack decode, matches scipy),
  web/seasonality.js (7 pages, SVG charts), web/seasonality.css; app.js registry patched (snapshot
  state/snapshots/app.js.season_20261023_195301.bak; app.js?v=467); index.html links. Route #macro/seasonality
  verified in the browser (face button, nav, page frame). Test: `node tests/seasonality_render.test.js`
  (parity vs index.json `ref` + every page × 6 toolbar states + every chart).
- 2026-10-23 data lane DONE (state/LANE_season-data.md): 29 indexes (Australia dropped: TV free feed has ASX 200
  only from 2016), 39 pytest pass, S&P anchors match, store = xasset within 0.01%. JS mirrors its rules (pre-holiday
  = next WEEKDAY has no session — fixed to match). Parity test PASS: 754 stat blocks + 650 daily year-values,
  42 page renders, 73 charts. Full-history S&P check vs published stats: Sep −0.63% (45% up), Oct +0.89%,
  Nov–Apr +7.0% vs May–Oct +2.1%, 1987-10-19 −20.46%.
- Browser pass (1440 + 800 px, light + dark, Hypno skin): every page OK. Fixes made: region grouping (TSX sat
  among Asia), claim tiers ("Holds up in N markets"), end-label margins, full-width year path + strategy chart,
  hindsight caveat on Skip September, chip/footers contrast (readability sweep: dark-mode ON chips were 1.1–3.0:1
  → ink on accent tint), reference labels moved above the plot.
- Nightly: run_close_refresh.sh line 242 `build_seasonality.py --append` (snapshot in state/snapshots/).
  Atlas rebuilt. Cache-busters: seasonality.css v3, seasonality_kit.js v2, seasonality.js v2, app.js v467.
- Out of scope, flagged as a task chip: publish gate BLOCK[C16] = TECK (US) / TECK-B.TO double count.
- 2026-10-24 00:53 SGT PUBLISHED: deploy_public.sh → https://ac30e34f.digantdc-markets.pages.dev, `bin/cockpit
  deploy verify` OK, markets.digantdc.com/#macro/seasonality renders (all seasonality files 200, hashed). Two
  earlier attempts (21:15, 21:45) failed because other sessions' publishes rebuilt web_public mid-upload; the
  wrangler OAuth token had also expired (revived with `CI=true wrangler whoami </dev/null`). Task chips raised:
  publish lock for deploy_public.sh; C16 TECK double count.
- 2026-10-24 03:20 SGT PUBLISHED Seasonals page (owner sent a TradingView "Seasonals" screenshot: "add this kind
  of view … so I understand every month return as well"): #macro/seasonality/seasonals = each picked year as its
  own line from 1 Jan (this year bold blue + dot; ≤5 lines; chips for the last 10 years + any picked older year,
  Quick: Last 3 / Last 5 / same US-cycle years / Best & worst; Median + "All years faintly" toggles) with the month
  table drawn in the same SVG underneath (rows per year + Median + Up %, Year column), hover = month column lit
  through chart + table + tooltip (each year's month return and year-to-date). Year colours follow the year
  (P.sy = [[year, slot]]), palette validated with the dataviz script: aqua, violet, yellow, magenta (--se-y1..4).
  app.js MACRO_PAGES gains 'seasonals' (app.js v468); seasonality.js v5, css v4. Test: 48 renders, 79 charts PASS.
- Open ideas (not built): Australia via another TV source if one appears; India Diwali / Budget-day windows;
  US OpEx week; sector seasonality; a Home card with the from-today verdict.
