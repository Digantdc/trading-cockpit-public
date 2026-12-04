# LANE P0-6 / P0-7 (crypto slice): R6 data-correctness fixes for the Crypto feed (2026-09-25)

**Files changed:** `pipeline/fetch_crypto.py` (backup at `.bak_2026-09-25_mi`). **New file:** `data/crypto_breadth.parquet`.
Feed backup: `web/data/crypto.json.bak_2026-09-25_mi`, which is the 06:36 SGT production file. app.js is untouched; the copy changes are requested in the structured return.

## What changed
- **Dominance (D3).** `btc_dominance_pct` now holds TradingView's `CRYPTOCAP:BTC.D` from one global-scanner call, labelled "TradingView top-125 dominance". New block `dominance{}` adds BTC.D change over 1D/1W/1M in points, USDT.D with its 1M change in points, and CRYPTOCAP:TOTAL. The old board-derived figure is kept as `btc_dominance_board_pct` and `dominance.btc_d_board`. It is also the labelled FALLBACK if the scanner read fails.
- **Composite (D4).** `composite` is now cap-weighted over the top 150 board coins, excluding four classes:
  - `EXCLUDE_STABLE`: 23 live names plus defensive extras.
  - `EXCLUDE_GOLD`: XAUT and PAXG.
  - `EXCLUDE_WRAPPED`: 10 live names plus defensive extras, e.g. WBTC, JITOSOL, METH, CBETH, MSOL, LSETH.
  - Tokenized stocks: a regex on "tokenized stock/ETF (xStock)", about 100 names.

  Every excluded board coin is named each run in `composite.excluded`. The old definition survives as `composite_all`. Each row gains a `kind` field.
- **Breadth.** New `breadth{}` block, computed on the same set: median coin change, % of coins up, % beating BTC, and the cap-weighted change excluding BTC ("alts"), each over 1D/1W/1M. "% above own 200-day" was skipped because there is no per-coin history. `peg_suspects` logs any coin not on the stablecoin list that trades like a $1 peg (none today).
- **Floor count (D7).** `universe_coins` keeps its meaning: the deduped count before the floor. New fields `coins_cleared_floor` and `coins_dropped_floor` hold the post-floor counts.
- **Dating (D6).** `as_of` is now the UTC date, not the SGT date. New fields `fetched_at_utc`, `as_of_basis` and `chg_1d_window_hours` record when the snapshot was taken and how much of the UTC day the 1D change covers.
- **Archive (P0-7).** Each run upserts one row per UTC day into `data/crypto_breadth.parquet`: composite ex, alts, median, % up, % beating BTC, BTC changes, both dominance figures, USDT.D, TOTAL and the n counts. A later run on the same UTC day replaces that day's row. Writes go through `common.guarded_to_parquet` with a 0.99 floor, and an archive failure never blocks crypto.json. The first row is 2026-09-25.

## Before → after (from the backup file vs this run at 05:06 UTC)
| Defect | Before | After | TradingView check |
|---|---|---|---|
| D3 dominance | 58.14 (board) | 59.41 (BTC.D) | ws BTC.D 59.412; CRYPTOCAP:BTC/TOTAL = 59.412 ✓ |
| BTC.D 1W / 1M change | absent | +0.39 / −0.83 pt | ws +0.41 / −0.85 ✓ |
| D4 composite 1W | +10.72 (n 150, incl. 18 stable/gold/wrapped) | +10.92 (n 132); median coin +17.7; 94.7% of coins up; 71.8% beat BTC | recomputed from the rows ✓ |
| D7 count | "953 cleared the floor" (really 795) | `universe_coins` 935, `coins_cleared_floor` 631 | log line ✓ |
| D6 stamp | as_of = SGT date, no time | as_of 2026-09-25 (UTC), fetched 05:06:49Z, window 5.11 h | — |

Coin values checked against websocket bars (COINBASE is the reference venue for each):

| Coin | Price | 1D | 1W | 1M |
|---|---|---|---|---|
| BTC | 84,198.5 vs 84,186.0 | −0.22 vs −0.24 | 10.28 vs 10.27 | 7.22 vs 7.21 |
| ETH (was unverified) | 2,679.18 vs 2,679.47 | −0.30 vs −0.29 | 9.57 vs 9.57 | 9.69 vs 9.70 |
| SOL | — | −0.56 vs −0.56 | 14.62 vs 14.61 | 20.46 vs 20.48 |
| XRP | — | — | 18.29 vs 18.35 | 6.83 vs 6.85 |

Two more checks:
- **USDT cap:** 183.72B vs CRYPTOCAP:USDT 183.73B.
- **USDT.D:** 6.46 vs 6.455, and its 1M change is −0.55 vs −0.551 pt.

Finding: TradingView's `Perf.W` / `Perf.1M` for crypto are measured from the close 8 / 31 daily bars back. That is 7 or 30 full UTC days plus the partial current day. They are not 7 or 30 bars back.

## How verified
- `--dry-run`, then a real run. The QA contract holds: `composite` and `btc_dominance_pct` are present, the required columns are present, and all 150 symbols are unique.
- Websocket `pull_daily`: 9 symbols, concurrency 1. Bars are in the scratchpad `verify_bars.parquet`.
- No IBKR, no Yahoo, and none of the run scripts.

## Open issues
1. **The liquidity floor depends on the time of day.** `volume` is the current UTC day's volume. At 05:06 UTC only 631 coins clear $1,000; at the 22:15 UTC production run it is about 795. The board's lower ranks, and the cleared count, therefore depend on when the run fires.
   - Fix options: the previous day's volume, or `volume` summed over listings.
   - This manual run also left the live feed with a 1D covering only 5 h. The next 06:15 SGT run overwrites it and replaces the archive row for 09-25.
2. **D5 is not fixed.** Clipped Perf values on young listings still affect 3M/6M/YTD, including `composite.chg_3m` at +51.7. Breadth is limited to 1D/1W/1M for this reason.
3. **Weekend capture (D11).** The archive gains rows only on weekdays until a weekend rung exists.
4. **Wiring.** No change is needed: `run_close_refresh.sh:159` already runs this script, and the archive is written inside it. Add `data/crypto_breadth.parquet` to the backup/rebuild-kit manifest, because it is irreplaceable history.
