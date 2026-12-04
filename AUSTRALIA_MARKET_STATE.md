# Australia (ASX) — market #21

> **China A-shares landed as market #22 on 2026-09-07** — see `CHINA_MARKET_STATE.md`.
> The file-by-file checklist below is what was followed for it.

Owner ask (2026-09-07): "include australian stock market on markets.digantdc.com".
Resume from here if this session is interrupted.

## Why it qualified (measured 2026-09-07 from the BUILT tape, not assumed)

20-day averages out of `rotation.json` — the figures the platform actually shows.
An earlier draft of this file claimed Australia was "2nd ex-US/Japan"; that was
wrong, taken from the European-only figures in the code comments rather than a
full cross-market measurement. The real ranking:

| # | market | $bn/day | names | median $M |
|---|---|---|---|---|
| 1 | US | 659.9 | 3,611 | 28.60 |
| 2 | Japan | 55.9 | 1,452 | 4.63 |
| 3 | Taiwan | 34.1 | 762 | 5.43 |
| 4 | Hong Kong | 23.9 | 969 | 3.29 |
| 5 | Korea | 19.5 | 556 | 5.16 |
| 6 | Canada | 12.2 | 506 | 3.04 |
| 7 | India | 10.7 | 1,069 | 3.53 |
| 8 | UK | 8.6 | 376 | 3.88 |
| **9** | **Australia** | **5.68** | **339** | **4.99** |
| 10 | Germany | 4.4 | 207 | 2.48 |
| 11 | France | 4.3 | 215 | 1.85 |
| 12+ | Switzerland 3.1 · Italy 2.6 · Netherlands 2.3 · Singapore 1.6 · Spain 1.4 · Sweden 1.4 · Denmark 0.8 · Norway 0.7 · Poland 0.6 · Finland 0.5 | | | |

**So: a mid-sized tape, not a top-tier one.** It is the largest market that was
still missing; it beats all of continental Europe; among non-Asian markets
outside the US only London is bigger.

What actually earns it a place is DEPTH, not size: median name **$4.99M/day,
5th of 21** — behind only the US (28.60), Amsterdam (6.77), Taiwan (5.43) and
Korea (5.16), and ahead of Japan (4.63). 105 of 339 clear $10M/day, 31 clear
$50M. Unlike Copenhagen or Amsterdam you do not have to read its median beside
a name count.

## Why it was cheap to add

The cleanest tape of the 21. ONE exchange (ASX), ONE currency (AUD), 1,628 stock
rows / 1,581 primary, zero unmapped industries, zero non-alphanumeric tickers.
None of the traps other markets needed code for apply: no pence minor-unit (ASX
quotes dollars), no Nordic share-class underscore, no Canadian dotted preferred
series, no NSE `&`/`-` encoding.

`primary_only=True` is load-bearing but for an unusual reason — it removes
FOREIGN lines, not Australian re-listings: the CDI counter (BHPCD), the ASX leg
of Rio Tinto's DLC (the LSE line comes in under UK), and seven NZX-primary New
Zealand names (FPH, IFT, AIA, MEZ, MCY, CEN). Without it this market silently
imports New Zealand under an Australian label.

## Rate inputs (all live-verified 2026-09-07)

- risk-free `TVC:AU10Y` **5.201%** → terminal bar **4.50%** (rf − 0.70pp)
- ERP **5.00%** — Moody's Aaa, CRP +0.00, same as US/Canada/NL/SE/DK/NO
- tax **30.0%** statutory company rate
- **Caveat recorded in the UI:** Australia's dividend imputation refunds company
  tax to *resident* shareholders, so this 30% is the FOREIGN holder's basis.
  Right for a cross-border board, but it understates what an Australian holder
  gets from a fully franked payer.

## Data coverage

- **All seven sovereign tenors 1Y–30Y** — the FIRST market here with a complete
  curve; every `TENOR_MARKETS` count gained one.
- **26 of 28 ECONOMICS series.** Missing only `EDTGDP` (the vendor ratio only six
  markets get) and `M2`. Every other `n_mkt` in `fetch_country_macro.SERIES`
  gained one.
- GDP **USD 1.7985T** — World Bank (`AUS`) and `ECONOMICS:AUGDP` agree to 4 s.f.,
  an independent cross-check.
- ⚠ **`AUGDG` (govt debt/GDP) prints 18.8**, which reads low against the figures
  usually published for Australia. Likely a Commonwealth-net rather than general-
  government-gross basis. Inside the (0,400) band so it ships; worth verifying
  against a published figure before anyone leans on that column — same treatment
  the Spain/Italy ERP notches got.

## Files changed

pipeline: `markets.py` · `fetch_intl_universe.py` · `fetch_fundamentals.py`
(MIN_SCAN_ROWS 240, set off the MEASURED 401-row scan, not the 344 universe) ·
`fetch_country_macro.py` · `gdp.py` · `tv_map.py` · `common.py` · `qa_checks.py` ·
`watchlists.py` · `engine_rotation.py` · `build_home.py` · `fetch_today_tv.py`
(own thin-fetch bucket, so an ASX failure is visible)
web: `app.js` (7 structural lists + 4 prose blocks; v=397) · `home.js` (5
hardcoded "20"s made to READ `counts.markets`, so #22 never desyncs; v=7) ·
`index.html`

Ordered lists slot Australia **after Singapore**, not appended — keeps APAC
contiguous and Europe one unbroken run of twelve. `engine_rotation.REGION_ORDER`
and `app.js TABS.rotation.sectorOrder` must stay in step.

No `DOM_NAME` entry needed: TradingView's `country` string is "Australia",
already equal to the market key.

## Progress — COMPLETE 2026-09-07

- [x] universe scan — 339 names, `universe.csv` 10,998 → 11,337, `AU_Listed=339`
- [x] `gdp.py` — 21 markets, AUS $1.7985T
- [x] `seed_history` — 339/339 symbols, 779,466 bars back to 1990, **0 empty pulls**
- [x] `fetch_world_cap --exchanges-only` — ASX denominator 821 companies
- [x] full `run_all.sh --skip-options` — 60m; fundamentals + valuation + rotation
      all carry 339 `.AX` rows
- [x] `macro_history --seed --only <35 AU symbols>` — 25,164 rows; Australia now
      has 80/81 series with change data, identical to the US
- [x] `fetch_country_macro` + `build_home` re-run — 21 markets, 21/21 sparks
- [x] localhost verified: Markets, Macro country board, Fundamentals, Capital, Home
- [x] **published to markets.digantdc.com** — live-verified 21 markets, 339 AU rows

### Bug I introduced and fixed

`fetch_country_macro.py` was left with `n_mkt=30_KEEP` — a **regex backtracking
trap** in my own bulk-edit script. The pattern `n_mkt=(\d+)(?!_KEEP)` was meant to
skip sentinel-protected values, but `\d+` backtracks: on `20_KEEP` it matched just
`2`, saw `0` (not `_KEEP`), and bumped it to `30_KEEP`. Single-digit `6_KEEP`
survived because `\d+` cannot shrink below one char. The file then failed to
parse and the whole macro stage was skipped in the first pipeline run. Fixed, and
every one of the 26 `n_mkt` values re-verified against the probe.

### QA gate

Published over a RED gate, **deliberately and with owner approval**. RED 14 /
AMBER 9 / OK 15 — and **zero findings mention Australia**. The build that was
already live was RED 13 with the identical C1/C3/C4 ids: chronic options-family
staleness (`oi.json` 4 trading days behind) plus India `days_to_earnings` drift.
The one extra RED is `candles.json`, same India/Canada/France drift family.

Worth knowing: `run_all.sh` AND `run_close_refresh.sh` both gate the publish on
QA, so while the options family stays stale **only the ungated 12:00
`run_india_morning.sh` can publish**.

### Open

- `AUGDG` (govt debt/GDP) prints **18.8** — reads low for Australia, likely a
  Commonwealth-net rather than general-government-gross basis. Unverified.
- Utilities is the one sector under the 8-name floor (3 names), so it falls back
  to the global percentile pool. Every other GICS sector has its own.
