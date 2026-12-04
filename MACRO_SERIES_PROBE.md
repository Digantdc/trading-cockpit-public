# Macro series probe — what TradingView actually carries for the 20 Countries markets

Probed 2026-09-03. Machine-readable catalog: `<scratchpad>/macro_probe/SERIES_CATALOG.json`
(91 series, per-market resolution, history depth, cadence, tenor matrix). No pipeline or
web-data file was modified.

## Method

1. **Existence + current value** — `scanner.tradingview.com/global/scan` (anonymous, via
   `tv_source.scan`), 180 symbols per call, columns `name, description, close, update_mode,
   type, time, currency`. Two waves: 2,811 candidate symbols → 1,358 resolved, then 1,280
   follow-ups → 277 resolved. Unrecognised tickers come back absent, so a batch of mostly
   junk costs nothing.
2. **Real suffix names for the gaps** — `symbol-search.tradingview.com/symbol_search/v3`
   (anonymous). This is how `GBP`, `GSG`, `BCOI`, `CLI`, `EDTGDP`, `PDG`, `LG`, `DIR` were
   found; guessing suffixes from Trading Economics wording missed all of them.
3. **History depth + cadence** — `tv_ws_history.pull_daily(n_bars=2600, concurrency=3)` on
   128 economics symbols (US/IN/JP) **and all 224 sovereign tenors**, detached, ~15 min,
   **352/352 returned**. Cadence is inferred from the median date gap. The websocket serves
   ECONOMICS symbols fine — one bar per published observation, not one per calendar day.
4. **Verification** — six published figures via web search (below).

## The finding that shapes the tab

**Nothing on the ECONOMICS feed is daily.** The deepest cadence is weekly (US `CBBS`,
India `FER`); everything else is monthly, quarterly or annual. Only the TVC sovereign
tenors are daily. So:

| Cadence | Series class | Horizons that mean anything |
|---|---|---|
| daily | TVC tenors, DXY/GOLD/VIX | 1D 1W 1M 3M 6M 12M 24M 36M 48M 60M |
| weekly | US CBBS, IN FER | 1W → 60M |
| monthly | CPI/UR/IP/RS/INTR/M2… | 1M → 60M |
| quarterly | GDPYY, GDPQQ, HDG, ED | 3M → 60M |
| annual | GDP, GDPPC, GDG, **GBP**, CAG, PDG | 12M → 60M only |

A 1D or 1W column on a macro row is structurally always zero. Either grey those cells per
row-cadence, or reserve 1D/1W for the sovereign-curve block.

History is deep where it matters: US `IRYY` 1,339 monthly bars from **1914**, `IPYY` from
1920, `UR`/`LFPR` from 1948, `GDPQQ` from 1947. Annual ratios are the shallow ones —
`GDG` 86 bars, `GDP`/`GDPPC` 66 from 1960, `PDG` 31 from 1995, `CAG` 46 from 1980.
India is consistently the shortest series (`UR` only 90 bars from 2018-11, `CPI` from 2011,
no `RSYY`/`RSMM`/`CIR`/`PDG` at all).

## Verification (6 published figures)

| Symbol | TV value | Published | Result |
|---|---|---|---|
| `USUR` | 4.1 (Jul-26) | BLS 4.1% | PASS (bonus: `USLFPR` 61.4 and `USNFP` −23,000 also exact) |
| `INIRYY` | 4.45 (Jul-26) | MoSPI 4.45% prov. | PASS |
| `JPGDG` | 248.7 | 248.7% | PASS |
| `DECAG` | 4.5 | Eurostat 4.4% (Dec-25) | PASS (rounding/vintage) |
| `KRINTR` | 3.00 (Aug-26) | BoK hiked to 3.00% | PASS |
| `USGBP` | −5.9 | CBO FY2025 deficit 5.9% of GDP | PASS — **new series, verified** |
| `GBBCOI` | **−36** | UK mfg PMI 51.7 (Aug-26) | **FAIL — not a PMI** |

## Traps found (beyond the two already in the memory)

- **`BCOI` is not a PMI outside the US.** `USBCOI` is the ISM PMI (54.6, 50 = neutral); every
  other market is a national confidence survey on its own scale — IN 111.1, DE 88.8 (ifo),
  JP 22 (Tankan DI), KR 81, **GB −36** (net balance). Levels are not comparable. There is
  **no per-country PMI** on the feed: `MPMI`/`SPMI`/`CPMI`/`PMI`/`ISM` do not exist.
- **`CCI` has the same defect** — US 51.7, JP 35.5, KR 104.5, DE −26.6 (GfK net balance).
- **`WAG` mixes units.** US = Average Hourly Wages (USD 32.4/hr); everyone else = a monthly
  wage in local currency (JP 646,206). Use `WG` (Wage Growth YoY, 14 markets) instead.
- **`CU` mixes units.** US 76.3 / IN 77.4 / DE 77.9 are percentages; JP 107.2 and KR 105.3
  are index levels (2020=100).
- **`HPI` mixes concept.** Index level for US/JP/DE, but the *YoY rate* for CN/RU/MY.
  `HPIYY` is clean but exists for only 6 of 20.
- **`LEI` mixes concept.** The US variant is the "Coincident Economic Activity Index", not
  the Conference Board leading index.
- **Mixed level-vs-YoY labels:** `EMC`, `HST`, `PSC`, `GDPQQ` ("Real GDP QoQ" vs "GDP Growth
  Rate"), `NO` (US/JP/KR absolute currency, DE an index).
- **`CCR` is Consumer Credit, not a credit rating.** No sovereign-rating series exists.
- **Absolutes inherit the `ED` currency problem.** `CA`, `M2`, `CBBS`, `GFCF`, `GBV`, `GDPCP`
  are in each market's own currency (KR's `CA` looks like USD millions) — use their **%
  change**, never their level, or take the ratio twin (`CAG`, `GBP`, `GDG`).
- `ESI` (ZEW, 5 markets) is stale to 2021-03 and `SBSI` to 2015-02 — dead, drop both.
- `TVC:USOIL` / `TVC:UKOIL` are **not served by global/scan** (DXY, GOLD, SILVER, VIX are).

## Recommended series

Every row below resolves for ≥16 of 20 markets in comparable units unless noted.
Bracketed = coverage.

- **Growth** · `GDPYY` [20, quarterly] · `GDPQQ` [20, q] · `FYGDPG` [20, annual] ·
  `GDP` USD [20, a] · `GDPPC` [19, a] · `GDPPCP` PPP [19, a] · `IPYY` [20, monthly] ·
  `MPRYY` [18, m] · `RSYY` [19, m] · `CLI` OECD 100=trend [10, m — the only standardised
  sentiment/leading series]
- **Prices** · `IRYY` [20, m] · `CIR` core [18, m] · `PPIYY` [20, m] · `IRMM` [20, m] ·
  optional `SI` [9] · `IE` [8]
- **Labour** · `UR` [20, m] · `YUR` [19] · `LFPR` [20] · `EMR` [17] · `WG` [14]
- **External** · `CAG` % GDP [20, a] · `BOT` [20, m, convert] · `TOT` index [20] ·
  `FER` USD [20, m] · `EDTGDP` [6 — use as the clean cross-check on the existing `ED`
  currency heuristic] · `ED` [20, keep the heuristic]
- **Fiscal** · **`GBP` government budget % GDP [20, a — NEW, verified, the biggest gap the
  board has today]** · `GDG` [20] · `GSG` [16] · `CTR` [20] · `STR` [19] · `SSR` [19]
- **Money & credit** · `INTR` [20, m] · `BLR` [16] · `DIR` [11] · `PDG` [16, a] ·
  `HDG` [19, q] · `M2` [20, m — as % change] · `CBBS` [19, m/weekly — as % change] ·
  `LG` [7]
- **Sentiment** · `BCOI` [19] and `CCI` [18] **only as z-scores or changes**, never levels
- **Sovereign curve** · daily, ≥2,600 bars (≈2016) for the core tenors. Coverage out of 20:
  `05Y` 20, `10Y` 20, `02Y` 19, `03Y` 17, `20Y` 17, `06M` 16, `30Y` 16, `01Y` 15, `03M` 15,
  `07Y` 14, `01M` 13, `04Y` 13, `15Y` 13, `25Y` 6, `50Y` 6, `40Y` 4. Take
  **1Y/2Y/5Y/10Y/30Y** as the shipped curve (today's set) and add **3Y and 20Y** — both
  beat 1Y on coverage. Thin markets: TW has only 02Y/05Y/10Y/20Y/30Y, NO six; NL/SE/DK/FI
  have no 1Y. **`03M` is still a price, not a yield.** Full matrix in
  `SERIES_CATALOG.json → tenor_matrix`.

## Caveats

- Cadence for series not in the US/IN/JP history sample is inferred from observation-date
  patterns and should be confirmed before it drives horizon gating (`FYGDPG` is annual
  despite the inferred label).
- Some deep tenors are sparse rather than short (NL `25Y` reports 2,600 bars back to 1999) —
  check bar density, not just first date, before drawing a 60M change.
- 2,600 bars was the requested cap, not an observed limit; the true depth may be greater.
