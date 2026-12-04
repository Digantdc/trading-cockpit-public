#!/usr/bin/env python3
"""Per-session coverage gate for the bar stores (2026-09-06).

WHY THIS EXISTS. The 2026-07-16 US close was never written: the nightly did not
run that evening, and the 614 US names (plus all 15 benchmarks) whose history
predates the 2026-08-02 universe expansion carry no bar for that session -- the
names seeded on 08-02 got it from the websocket history, so the store showed
2,973 US symbols on 07-16 against ~3,575 on the sessions either side. Nothing
said so for seven weeks. Every engine that pivots the panel wide (model_crash,
engine_attribution, growth-model's Moonshot) turns one missing row into NaN for
every rolling window that spans it -- SMA200, 252-day vol, breadth -- so
Moonshot's regime gate read breadth 0.44 instead of ~0.62 for the 2026-07-31
and 2026-08-31 cohorts.

WHAT IT DOES. For each of the trailing N NYSE sessions it counts the US symbols
with a bar in ohlcv.parquet and the symbols with a bar in benchmarks.parquet,
and compares each session against the MEDIAN of the 20 sessions before it. A
session under 90% of that median is THIN. Sessions absent from the store count
as ZERO, so a wholly missing day is caught rather than skipped. It prints one
WARN line per thin session, writes data/run_state/coverage_report.json, and
exits 3 when anything is thin (0 clean, 2 when a store could not be read).
run_close_refresh.sh runs it right after fetch_today_tv.py and turns a non-zero
exit into a log WARN plus one Notification Center banner; qa_checks.py C15 puts
the same report on the QA table. It never blocks the run -- the repair is a
targeted websocket backfill (tv_ws_history.pull_daily), not a retry.

The pure functions (is_us_symbol, us_sessions, session_counts, thin_sessions)
are exercised offline in tests/test_session_coverage.py; main() only wires them
to the files.

  python3 pipeline/coverage_check.py                  # nightly: trailing 25 sessions
  python3 pipeline/coverage_check.py --sessions 60    # look further back
  python3 pipeline/coverage_check.py --ohlcv data/ohlcv.parquet.bak_X --report -   # audit a copy
"""
import argparse
import datetime as dt
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import market_calendar

LOOKBACK = 20        # sessions in the baseline median
FLOOR = 0.90         # a session under this share of its baseline is thin
SESSIONS = 25        # trailing sessions checked each night
REPORT_PATH = config.DATA_DIR / "run_state" / "coverage_report.json"

RC_OK, RC_UNREADABLE, RC_THIN = 0, 2, 3


def is_us_symbol(sym) -> bool:
    """US listing = no exchange suffix and not an index ('^GSPC'). The same
    '' -> 'US' rule as qa_checks.SUFFIX2MKT and fetch_today_tv.region()."""
    s = str(sym)
    return "." not in s and not s.startswith("^")


def us_sessions(end, n):
    """The `n` NYSE sessions ending at `end` (inclusive when it is a session),
    oldest first. Rule-based calendar, so it can be asked about any date."""
    out = []
    ts = pd.Timestamp(end).normalize()
    guard = 0
    while len(out) < n and guard < n * 3 + 30:     # 3x clears any weekend/holiday run
        if market_calendar.is_us_session(ts):
            out.append(ts)
        ts -= pd.Timedelta(days=1)
        guard += 1
    return list(reversed(out))


def session_counts(bars, sessions, us_only=True):
    """Distinct symbols with a bar on each session, as a Series indexed by
    `sessions`; a session with no rows at all counts as 0, never as missing.
    `bars` needs columns symbol and date."""
    df = bars[["symbol", "date"]]
    if us_only:
        df = df[df["symbol"].map(is_us_symbol)]
    per = df.groupby("date")["symbol"].nunique()
    return per.reindex(pd.DatetimeIndex(sessions), fill_value=0).astype(int)


def thin_sessions(counts, lookback=LOOKBACK, floor=FLOOR):
    """Sessions whose count sits under `floor` x the median of the `lookback`
    sessions strictly before them. The first `lookback` entries only feed later
    baselines and are never flagged themselves."""
    out = []
    vals = counts.values
    for i in range(lookback, len(counts)):
        base = float(pd.Series(vals[i - lookback:i]).median())
        if base <= 0:
            continue
        ratio = float(vals[i]) / base
        if ratio < floor:
            out.append({"session": str(counts.index[i].date()), "count": int(vals[i]),
                        "baseline_median": base, "ratio": round(ratio, 4)})
    return out


def load_bars(path, start):
    """symbol/date columns from `start` on. pyarrow applies the date filter
    before pandas ever sees the 23M-row store."""
    import pyarrow.parquet as pq
    tbl = pq.read_table(str(path), columns=["symbol", "date"],
                        filters=[("date", ">=", pd.Timestamp(start))])
    df = tbl.to_pandas()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    return df


def check_store(path, sessions, lookback=LOOKBACK, floor=FLOOR, us_only=True):
    counts = session_counts(load_bars(path, sessions[0]), sessions, us_only=us_only)
    return counts, thin_sessions(counts, lookback, floor)


def run(ohlcv=None, bench=None, n_sessions=SESSIONS, lookback=LOOKBACK, floor=FLOOR,
        end=None, report_path=REPORT_PATH):
    """Check both stores; returns (report dict, exit code)."""
    end = pd.Timestamp(end) if end is not None else market_calendar.last_settled_us_session()
    sessions = us_sessions(end, n_sessions + lookback)
    report = {"checked_at": dt.datetime.now().isoformat(timespec="seconds"),
              "end_session": str(end.date()), "sessions_checked": n_sessions,
              "lookback": lookback, "floor": floor, "stores": {}, "verdict": "OK"}
    rc = RC_OK
    stores = (("ohlcv", Path(ohlcv or config.OHLCV_PARQUET), True),
              ("benchmarks", Path(bench or config.BENCHMARKS_PARQUET), False))
    for label, path, us_only in stores:
        try:
            counts, thin = check_store(path, sessions, lookback, floor, us_only)
        except Exception as e:
            print(f"WARN: coverage_check could not read {path.name}: {e}")
            report["stores"][label] = {"path": str(path), "error": str(e)}
            rc = max(rc, RC_UNREADABLE)
            continue
        checked = counts.iloc[lookback:]
        report["stores"][label] = {
            "path": str(path), "us_only": us_only,
            "counts": {str(d.date()): int(c) for d, c in checked.items()},
            "thin": thin}
        span = f"{checked.index[0].date()}..{checked.index[-1].date()}"
        if thin:
            rc = max(rc, RC_THIN)
            for t in thin:
                print(f"WARN: THIN SESSION {path.name} {t['session']}: {t['count']} symbols vs "
                      f"trailing-{lookback} median {t['baseline_median']:.0f} "
                      f"({t['ratio']:.0%} < {floor:.0%})")
        else:
            print(f"coverage {path.name}: {len(checked)} sessions {span} clean — min "
                  f"{int(checked.min())} / median {checked.median():.0f} symbols per session")
    report["verdict"] = {RC_OK: "OK", RC_UNREADABLE: "UNREADABLE", RC_THIN: "THIN"}[rc]
    if report_path:
        Path(report_path).parent.mkdir(parents=True, exist_ok=True)
        Path(report_path).write_text(json.dumps(report, indent=1))
    return report, rc


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--ohlcv", default=None, help="bar store (default data/ohlcv.parquet)")
    ap.add_argument("--benchmarks", default=None, help="benchmark store (default data/benchmarks.parquet)")
    ap.add_argument("--sessions", type=int, default=SESSIONS, help="trailing sessions to check")
    ap.add_argument("--lookback", type=int, default=LOOKBACK, help="sessions in the baseline median")
    ap.add_argument("--floor", type=float, default=FLOOR, help="thin below this share of the baseline")
    ap.add_argument("--end", default=None, help="last session to check (default: last settled US session)")
    ap.add_argument("--report", default=str(REPORT_PATH), help="report path, or '-' to skip writing")
    a = ap.parse_args(argv)
    _, rc = run(a.ohlcv, a.benchmarks, a.sessions, a.lookback, a.floor, a.end,
                None if a.report == "-" else a.report)
    return rc


if __name__ == "__main__":
    sys.exit(main())
