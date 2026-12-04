#!/usr/bin/env python3
"""Reference session calendar per region, from TradingView, for QA C24 (2026-09-30).

WHY. Every coverage gate on the daily store derives its session calendar from
the store itself (qa_stale_series.region_sessions, coverage_check.py): a date
is a session when half a region's names have a bar on it. A session missing
for a WHOLE market is therefore not a session at all -- Asia-wide holes
(09-10, 09-21, 09-23), Japan/Korea 09-29 and 1,028 Sunday-dated ASX rows sat
in data/ohlcv.parquet for weeks behind green gates (state/SESSION_BARS_FIX.md).
C24 (qa_session_calendar.py) judges the store against a calendar that does
not come from the store: this one.

WHAT. For every universe region with >= MIN_NAMES names, the REFS most-traded
names (median close x volume over the store's last PICK_DAYS days, last bar
within FRESH_DAYS of the region's newest) are pulled from TradingView's chart
websocket -- tv_ws_history, the anonymous free feed resync_recent_bars.py
uses -- for N_BARS daily bars. Each bar's session-open epoch is dated in the
exchange's own timezone (session_clock.session_date; the zone comes from one
scanner call), and a bar whose session is still trading is dropped
(session_clock.bar_is_final), so the calendar lists only sessions that were
final when it was built. A reference whose pull fails or comes back short
keeps its previous sessions: one bad night loses nothing, and the next
45-bar pull heals it.

Output data/session_calendar.json (~30 KB):
  {"generated_at", "n_bars", "failed": [tv tickers],
   "regions": {region: {"names": n, "refs": [
       {"symbol", "tv", "tz", "pulled_at", "sessions": ["YYYY-MM-DD", ...]}]}}}
The nightly never raises: a failure prints a WARN and the old file stays.

  python3 pipeline/build_session_calendar.py            # nightly (run_close_refresh.sh)
  python3 pipeline/build_session_calendar.py --dry-run  # print, write nothing
"""
import argparse
import asyncio
import datetime as dt
import json
import os
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import session_clock

DATA = Path(__file__).resolve().parent.parent / "data"
OHLCV_PATH = DATA / "ohlcv.parquet"
UNIVERSE_PATH = DATA / "universe.csv"
TV_MAP_PATH = DATA / "tv_symbol_map.json"
CALENDAR_PATH = DATA / "session_calendar.json"

REFS = 2                # reference names per region
N_BARS = 45             # daily bars per pull; C24 judges the last 30 sessions
MIN_BARS = 20           # a pull with fewer final sessions is treated as failed
MIN_NAMES = 20          # smaller regions (the 2-name "Europe" bucket) are skipped
PICK_DAYS = 60          # store window the references are ranked over
FRESH_DAYS = 7          # a candidate's last bar is this close to its region's newest
CONCURRENCY, TIMEOUT, RETRIES, GAP = 4, 25, 2, 0.2      # tv_ws_history.pull_daily's
SCAN_COLS = ("time", "timezone", "current_session", "update_mode")


def pick_refs(bars, region_of, k=REFS, spare=2, min_names=MIN_NAMES, fresh_days=FRESH_DAYS,
              seasoned=0.8):
    """{region: [symbol, ...]} -- up to k + spare names per region, most traded
    first (median close x volume; ties by symbol), whose last bar is within
    `fresh_days` of the region's newest bar and who have bars on at least
    `seasoned` of the most-covered name's dates (a fresh IPO's first-week
    turnover tops the table but its history is too short to be a calendar).
    Freshness is relative to the region, so a market the fetch has dropped
    entirely still gets references (and its missing tail shows up in C24)."""
    df = bars[["symbol", "date", "close", "volume"]].copy()
    df["region"] = df["symbol"].map(region_of)
    df = df.dropna(subset=["region"])
    out = {}
    for reg, g in df.groupby("region"):
        if g["symbol"].nunique() < min_names:
            continue
        last = g.groupby("symbol")["date"].max()
        n = g.groupby("symbol")["date"].nunique()
        ok = last[(last >= last.max() - pd.Timedelta(days=fresh_days))
                  & (n >= seasoned * n.max())].index
        adv = (g[g["symbol"].isin(ok)].assign(v=lambda x: x["close"] * x["volume"])
               .groupby("symbol")["v"].median().fillna(0.0))
        ranked = sorted(adv.items(), key=lambda kv: (-kv[1], kv[0]))
        out[reg] = [s for s, _ in ranked[:k + spare]]
    return out


def sessions_from_bars(epochs, tz, cut=None):
    """Sorted ISO exchange-local dates of a pull's bar epochs, without any date
    on or after `cut` (the date of a session still trading)."""
    days = {session_clock.session_date(t, tz) for t in epochs}
    return sorted(d.isoformat() for d in days if cut is None or d < cut)


def live_cut(row, tz, now):
    """First date the calendar must NOT list for one ticker: its current bar's
    date while that session can still change, None once it is final. No scanner
    row -> today at the exchange (conservative: today's session waits a night)."""
    if not row or not isinstance(row.get("time"), (int, float)) or row["time"] <= 0:
        return now.astimezone(session_clock.zone(tz) or dt.UTC).date()
    day = session_clock.session_date(row["time"], tz)
    if session_clock.bar_is_final(day, tz, row.get("current_session"),
                                  row.get("update_mode"), now):
        return None
    return day


def merge(old, fresh, k=REFS):
    """Region block for the new file: this run's good references first, topped
    up to k with the previous file's references for that region (a failed pull
    keeps yesterday's sessions rather than leaving the region blind)."""
    refs = list(fresh)
    have = {r["tv"] for r in refs}
    for r in sorted((old or {}).get("refs", []), key=lambda r: r.get("pulled_at", ""),
                    reverse=True):
        if len(refs) >= k:
            break
        if r.get("tv") not in have:
            refs.append(r)
            have.add(r.get("tv"))
    return refs


def _pull(tickers, n_bars):
    import tv_ws_history
    return asyncio.run(tv_ws_history._pull_all(list(tickers), n_bars, CONCURRENCY,
                                               TIMEOUT, RETRIES, GAP))


def _scan(tickers):
    import tv_source
    return tv_source.scan(list(tickers), columns=SCAN_COLS)


def _load_store(path, days=PICK_DAYS):
    import pyarrow.parquet as pq
    since = pd.Timestamp.today().normalize() - pd.Timedelta(days=days)
    df = pq.read_table(str(path), columns=["symbol", "date", "close", "volume"],
                       filters=[("date", ">=", since)]).to_pandas()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    return df


def build(bars, universe, tv_map, old=None, pull=_pull, scan=_scan, now=None,
          n_bars=N_BARS, k=REFS):
    """Pure-ish core (network only through `pull`/`scan`). bars: store window
    symbol/date/close/volume; universe: {symbol: region}; tv_map: {symbol: tv
    ticker}. Returns (calendar dict, [failed tv tickers])."""
    now = now or dt.datetime.now(dt.UTC)
    stamp = now.astimezone().isoformat(timespec="seconds")
    names = pd.Series(universe, dtype=object).value_counts()
    queue = {reg: [s for s in syms if s in tv_map]
             for reg, syms in pick_refs(bars, universe, k=k).items()}
    good, failed = {reg: [] for reg in queue}, []
    while True:             # round 1: top k per region; then spares for any short region
        batch = {reg: q[:k - len(good[reg])] for reg, q in queue.items()
                 if q and len(good[reg]) < k}
        if not batch:
            break
        for reg, syms in batch.items():
            queue[reg] = queue[reg][len(syms):]
        inv = {tv_map[s]: (reg, s) for reg, syms in batch.items() for s in syms}
        try:
            rows = scan(list(inv)) or {}
        except Exception as e:  # noqa: BLE001 -- no scanner: every ref cut at today
            print(f"WARN: build_session_calendar scan failed ({type(e).__name__}: {e})")
            rows = {}
        try:
            raw = pull(list(inv), n_bars) or {}
        except Exception as e:  # noqa: BLE001 -- the previous calendar stays
            print(f"WARN: build_session_calendar pull failed ({type(e).__name__}: {e})")
            raw = {}
        for tkr, (reg, sym) in inv.items():
            row = rows.get(tkr) or {}
            tz = session_clock.zone_name(row.get("timezone"), sym)
            days = sessions_from_bars((raw.get(tkr) or {}).keys(), tz, live_cut(row, tz, now))
            if len(days) < MIN_BARS:
                failed.append(tkr)
                continue
            good[reg].append({"symbol": sym, "tv": tkr, "tz": tz, "pulled_at": stamp,
                              "sessions": days})
        if not raw:         # the feed is down: spares would fail the same way
            break
    old_regions = (old or {}).get("regions", {})
    regions = {}
    for reg in sorted(set(good) | set(old_regions)):
        if reg not in names.index:          # region left the universe: drop it
            continue
        refs = merge(old_regions.get(reg), good.get(reg, []), k=k)
        if refs:
            regions[reg] = {"names": int(names.get(reg, 0)), "refs": refs}
    cal = {"generated_at": stamp, "n_bars": n_bars,
           "source": "TradingView chart websocket (tv_ws_history), dated in each "
                     "exchange's timezone (session_clock); final sessions only",
           "failed": sorted(failed), "regions": regions}
    return cal, failed


def write_atomic(path, obj):
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, separators=(",", ":")))
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="print, write nothing")
    ap.add_argument("--bars", type=int, default=N_BARS)
    ap.add_argument("--out", default=str(CALENDAR_PATH))
    args = ap.parse_args(argv)
    t0 = time.time()
    try:
        uni = pd.read_csv(UNIVERSE_PATH, dtype=str, usecols=["symbol", "region"]).dropna()
        tv_map = json.loads(TV_MAP_PATH.read_text())["map"]
        bars = _load_store(OHLCV_PATH)
        out = Path(args.out)
        old = json.loads(out.read_text()) if out.exists() else None
        cal, failed = build(bars, dict(zip(uni["symbol"], uni["region"])), tv_map,
                            old=old, n_bars=args.bars)
    except Exception as e:  # noqa: BLE001 -- nightly-safe: the old calendar stays
        print(f"WARN: build_session_calendar failed ({type(e).__name__}: {e}); "
              f"previous calendar kept")
        return 0
    n_refs = sum(len(r["refs"]) for r in cal["regions"].values())
    last = {reg: max(max(x["sessions"]) for x in r["refs"])[5:]
            for reg, r in cal["regions"].items()}
    print(f"session_calendar: {len(cal['regions'])} regions, {n_refs} refs "
          f"({len(failed)} failed{': ' + ', '.join(failed) if failed else ''}), "
          f"{time.time() - t0:.0f}s; last session: "
          + " ".join(f"{reg}={d}" for reg, d in sorted(last.items())))
    if args.dry_run:
        for reg, r in sorted(cal["regions"].items()):
            for x in r["refs"]:
                print(f"  {reg:12s} {x['tv']:18s} {x['tz']:20s} {len(x['sessions'])} sessions "
                      f"{x['sessions'][0]}..{x['sessions'][-1]}")
        return 0
    if not cal["regions"]:
        print("WARN: build_session_calendar got no references; previous calendar kept")
        return 0
    write_atomic(args.out, cal)
    print(f"  -> {args.out} ({Path(args.out).stat().st_size / 1024:.0f} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
