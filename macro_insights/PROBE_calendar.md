# PROBE: TradingView economic calendar for an event overlay (2026-09-25)

## Verdict: GO for FOMC, US CPI, NFP, ECB, BoJ, RBI (2014 onward). NO-GO for MAS: keep a hand-maintained list.

## Request shape (anonymous, no cookie, python requests)
GET https://economic-calendar.tradingview.com/events
  ?from=2024-09-01T00:00:00.000Z&to=2024-09-30T23:59:59.000Z&countries=US,IN,SG,JP,EU
Headers: Origin: https://www.tradingview.com, User-Agent: Mozilla/5.0 (Referer optional)
Response: {"status":"ok","result":[...]} (HTTP 200, Cache-Control max-age=3)

## Fields per event
id, title, country, indicator, ticker (e.g. ECONOMICS:JPPIN), comment, category, period,
referenceDate, source, source_url, actual/forecast/previous (+ *Raw), currency, unit,
importance, date (UTC ISO).
- importance: -1 low, 0 medium, 1 high. For Sep 2024 across 5 countries: 393 / 133 / 30.
  Older rows are rated lower: RBI and BoJ decisions are 0 in 2018, while BoJ was 1 in 2023.
  Filter on title, not importance.
- actual/forecast/previous are present for data releases and rate decisions, e.g. NFP
  2018-01-05 actual 148 vs forecast 190, and Fed 2024-09-18 actual 5 vs forecast 5.25.
  Speeches and press conferences have nulls.

## History depth
- Before 2013: 0 rows for every country tested (1995 to 2012).
- 2013: sparse (US Jan 2013 has 13 rows). Usable from 2014 onward (125+ US rows a month).
- **Hard cap of 2000 rows per response**: a full US year and a 2010-2025 request both return
  exactly 2000, silently truncated. Fetch month by month (a month is at most ~600 rows).
- Rate limits: a burst of 15 back-to-back year requests all returned 200 (~1.8 s each).
  No 429 seen and no rate-limit headers. Plan 0.5-1 s sleeps. About 150 monthly calls cover 2014-2026.

## Titles to match exactly (skip anything containing "Speech")
US: "Fed Interest Rate Decision", "Non Farm Payrolls", "Inflation Rate YoY" (CPI headline;
    "CPI" is the index level)
EU: "ECB Interest Rate Decision" (plus "Deposit Facility Rate" on the same timestamp)
JP: "BoJ Interest Rate Decision"
IN: "RBI Interest Rate Decision" (6 a year in 2018 and 2023, as expected)
SG: "Semi-Annual Monetary Policy Decision" (to 2018) / "Monetary Policy Statement" (2019+).
    **Incomplete**: only 1 row a year for 2014-2019 and for 2021-23 (e.g. Oct-2014 and
    Apr-2015 missing); the 2022 Jan off-cycle and Jul MPS are missing too; complete only for 2026.
    Most rows are "MAS xx-Week Bill Auction" noise.

## Spot-check against published schedules (by date; web search NOT run)
The dates below match the published schedules as I recall them. No web search or central-bank
page was opened, so re-check them against the official sites before we rely on them.
- FOMC 30-31 Jan 2018 -> feed 2018-01-31 19:00Z (actual 1.5 = forecast): matches.
- RBI MPC 6-7 Feb 2018 -> feed 2018-02-07: matches.
- ECB Governing Council 25 Jan 2018 -> feed 2018-01-25: matches.
- MAS: the feed misses the Oct-2014/Apr-2015 statements and the 2022 off-cycle moves.

## Implications for measuring event-day |move|
- 2014-2026 gives about 100 FOMC, about 150 each of NFP and CPI, about 100 ECB, about 100 BoJ
  and about 75 RBI events: enough to compare event-day |ret| with the base rate by bootstrap.
- Map to trading days by local session: e.g. FOMC at 18:00-19:00Z hits the SPX same day but
  Nifty and USD/INR the next day. BoJ at around 03:00Z hits Nifty the same day.
- MAS: keep a static list (about 25 dates since 2014, from MAS press releases), or drop it.
  Its effect lands on USD/SGD only.
- Suggested fetcher: monthly loop, filter by title, dedupe by id, store a small
  data/macro_events.parquet (date_utc, country, title, actual, forecast, previous).

## Scripts (scratchpad, not project code)
(session scratchpad) cal.py, cal2.py, cal3.py
