"""Backfill daily price history for universe symbols that have none.

data/universe.csv defines who SHOULD be tracked; data/ohlcv.parquet defines who
actually IS -- every engine iterates the parquet, so a universe row with no bars
is invisible everywhere. This closes that gap: it finds the symbols that are in
the universe but not (or barely) in the store and pulls ~10 years of daily bars
for each over TradingView's anonymous chart websocket (tv_ws_history.pull_daily),
the same route that re-seeded the FX and macro parquets.

Written for the 2026-08-02 US expansion (614 -> ~3,300 US names), but it is the
general backfill tool: run it after ANY universe change.

Designed for interruption. Symbols are pulled and committed in chunks, so a kill
or a dropped socket costs one chunk at most and a re-run picks up exactly where
it stopped -- there is no separate checkpoint file to keep in sync, because the
parquet itself IS the checkpoint.

Bars are split-adjusted, not dividend-adjusted (TV's `adjustment: splits`),
matching what fetch_today_tv.py appends nightly. The pre-2026-07 rows seeded
from yfinance are dividend-adjusted; that seam already exists across the store
and is documented in fetch_today_tv.py.

  python3 pipeline/seed_history.py                  # backfill everything missing
  python3 pipeline/seed_history.py --dry-run        # just report what is missing
  python3 pipeline/seed_history.py --limit 50       # first 50 (smoke test)
"""
import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import session_clock
import tv_map
import tv_ws_history

SCAN_CACHES = [config.DATA_DIR / "us_scan.json", config.DATA_DIR / "asia_scan.json"]

# Resume gate: pull a symbol only when the store has NOTHING for it. It is
# tempting to demand a minimum bar count instead, but that re-pulls every recent
# listing on every run forever -- after the 2026-08-02 backfill, 80 names sat
# under 70 bars simply because they are new (SPCX 34, SKHY 16), and a bar-count
# gate would have had the nightly chasing them indefinitely for bars that do not
# exist. Pass --min-bars N for a one-off repair pass over truncated history.
MIN_BARS = 1


def missing_symbols(min_bars=MIN_BARS):
    """(symbols needing a pull, total universe rows, total stored symbols)."""
    uni = pd.read_csv(config.UNIVERSE_CSV, dtype={"symbol": str})
    stored = pd.read_parquet(config.OHLCV_PARQUET, columns=["symbol"])
    counts = stored["symbol"].value_counts()
    good = set(counts[counts >= min_bars].index)
    want = [s for s in uni["symbol"].astype(str) if s not in good]
    return want, len(uni), int(counts.size)


def tv_tickers_for(symbols):
    """symbol -> TV ticker, preferring the exact tickers the fetchers cached."""
    cache = {}
    for p in SCAN_CACHES:                       # us_scan.json, asia_scan.json
        if p.exists():
            cache.update(json.loads(p.read_text()))
    known = {s: cache[s]["tv"] for s in symbols if s in cache}
    rest = [s for s in symbols if s not in known]
    if rest:
        known.update(tv_map.resolve(rest))       # probes + caches misses
    return known


def upsert(long_df):
    """Replace-or-append (symbol, date) rows in ohlcv.parquet, dtypes preserved."""
    if long_df is None or long_df.empty:
        return 0
    df = pd.read_parquet(config.OHLCV_PARQUET)
    new = long_df[["symbol", "date", "open", "high", "low", "close", "volume"]].copy()
    new["date"] = pd.to_datetime(new["date"])
    for col in new.columns:
        new[col] = new[col].astype(df[col].dtype)
    key = pd.MultiIndex.from_frame(df[["symbol", "date"]])
    df = df[~key.isin(pd.MultiIndex.from_frame(new[["symbol", "date"]]))]
    df = pd.concat([df, new], ignore_index=True).sort_values(["symbol", "date"])
    df.to_parquet(config.OHLCV_PARQUET, index=False)
    return len(new)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--bars", type=int, default=2600, help="daily bars per symbol (~10y)")
    ap.add_argument("--chunk", type=int, default=150, help="symbols per parquet commit")
    # 4, measured 2026-08-02 on the 2,730-name US backfill. The anonymous chart
    # socket silently drops sessions above that: concurrency 10 returned bars for
    # only 68% of symbols (884 of 2,730 empty) and needed a whole second pass,
    # while concurrency 4 over the leftovers came back 1,079 of 1,080. Higher is
    # not faster once you count the re-run.
    ap.add_argument("--concurrency", type=int, default=4)
    ap.add_argument("--limit", type=int, default=None)
    ap.add_argument("--min-bars", type=int, default=MIN_BARS)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    t0 = time.time()

    want, n_uni, n_stored = missing_symbols(a.min_bars)
    print(f"universe {n_uni} rows | stored {n_stored} symbols | "
          f"missing history: {len(want)}")
    if not want:
        print("nothing to do")
        return
    if a.limit:
        want = want[:a.limit]
        print(f"--limit {a.limit}: pulling {len(want)}")

    tv = tv_tickers_for(want)
    unresolved = [s for s in want if s not in tv]
    todo = [s for s in want if s in tv]
    if unresolved:
        print(f"unresolved on TradingView ({len(unresolved)}): {unresolved[:15]}"
              f"{' …' if len(unresolved) > 15 else ''}")
    if a.dry_run:
        print(f"dry run — would pull {len(todo)} symbols")
        return

    done = failed = rows_written = 0
    for i in range(0, len(todo), a.chunk):
        part = todo[i:i + a.chunk]
        inv = {tv[s]: s for s in part}
        df = tv_ws_history.pull_daily(list(inv), n_bars=a.bars,
                                      concurrency=a.concurrency, gap=0.15)
        # A history pull ends on the CURRENT bar: while that session is still
        # trading it is a part-day, which must never land in the daily panel
        # (2026-09-30, session_clock.py). fetch_today_tv writes it once final.
        df, n_live = session_clock.drop_live(df, session_clock.live_bars(list(inv)))
        if n_live:
            print(f"  held back {n_live} bar(s) of sessions still trading")
        got = set()
        if df is not None and not df.empty:
            df = df.copy()
            df["symbol"] = df["symbol"].map(inv)
            df = df[df["symbol"].notna()]
            got = set(df["symbol"])
            rows_written += upsert(df)
        done += len(got)
        failed += len(part) - len(got)
        el = time.time() - t0
        pct = (i + len(part)) / len(todo)
        print(f"[{i + len(part)}/{len(todo)}] +{len(got)} symbols  "
              f"({rows_written:,} bars, {failed} empty)  "
              f"{el / 60:.1f}m elapsed, ~{el / max(pct, 1e-9) / 60:.0f}m total",
              flush=True)

    print(f"seeded {done} symbols, {rows_written:,} bars, {failed} returned nothing "
          f"— {(time.time() - t0) / 60:.1f}m")
    if failed:
        print("NOTE: empty pulls are usually brand-new listings or symbols TV "
              "serves under a different exchange; re-run to retry them.")


if __name__ == "__main__":
    main()
