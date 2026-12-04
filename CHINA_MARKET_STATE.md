# China A-shares (SSE + SZSE) — market #22, live 2026-09-07

Owner ask: "add China market to markets.digantdc.com". **Done and live-verified.**

## Why it was the only market worth adding

Measured 2026-09-07 against every other candidate (`MISSING_MARKETS.md`):

- **4,988 CNY primary names** above the same USD 300M floor
- **USD 289bn/day** — more than Japan, Taiwan, Hong Kong, Korea, Canada, India,
  the UK and Australia COMBINED; second only to the US
- **Median name USD 20.5M/day** — second only to the US across all 22 markets
- **11.87% of world market cap** — takes coverage from **80.0% to 91.9%**
- Everything else missing is a rounding error: the next 15 viable markets
  together add ~3 points

## The two traps

1. **B-shares are a dual counter.** 71 lines come back quoted in USD (SSE 900xxx)
   or HKD (SZSE 200xxx/201xxx) carrying their parent A-share's market cap — the
   Hong Kong problem in a different dress. `ccy="CNY"` is load-bearing, not
   belt-and-braces. With `is_primary` pushed server-side only 1 survived to be
   dropped by the currency filter, but the filter is what makes it deterministic.
2. **Terminal bar hits the floor.** China's 10-year is 1.68%, so rf − 0.70pp =
   0.98% falls below `TERMINAL_FLOOR`, and every Chinese name is capped at the
   1.00% floor rather than a market-implied bar. Intended behaviour, but China is
   the ONE market whose terminal growth ceiling is an assumption rather than a
   market-priced number. Read its Perp-g-vs-bar column with that in mind.

Otherwise the cleanest tape after Australia: two exchanges, one currency, no
class separators, zero non-alphanumeric codes, no minor-unit trap.

## Rate inputs

rf `TVC:CN10Y` **1.68%** · ERP **5.68%** (Moody's A1, CRP +0.68) · tax **25%**
(the 15% HNTE rate is real and widely used, so NOPAT is understated for tech
names holding that status — one statutory rate per market is what the registry
can express).

## Delivered

- universe 11,347 → **16,335 rows**; `CN_Listed=4,988`
- history **10,166,944 bars back to 2005, 0 empty pulls**, 46.3 min detached
- fundamentals 5,064 scanned → 4,988 joined; valuation, rotation, macro, Home all
  carry China; `home.json markets=22`
- QA **RED 13 — identical to the build that was already live**, zero findings
  mention China
- live-verified on markets.digantdc.com: 22 markets, 4,986 rotation rows,
  all 11 GICS sectors, $12.16T

## Open

- **Analytics-only.** A-shares need Stock Connect; the ETF bridge in
  `ROADMAP_2026H2.md` §4C-10 is what would make these rows actionable.
- Sector overrides have not been reviewed for Chinese industry strings
  (`sector_overrides.py`) — worth a pass, as TV's taxonomy misfiled ~85 names
  elsewhere.
