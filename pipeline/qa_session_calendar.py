#!/usr/bin/env python3
"""C24 -- whole-market session holes and weekend-dated bars in data/ohlcv.parquet,
judged against a TradingView reference calendar (2026-09-30).

WHY THIS EXISTS. coverage_check.py / C15 and C18 derive each region's session
calendar from the store itself (qa_stale_series.region_sessions: a date is a
session when half a region's names have a bar). A session missing for a WHOLE
market is then not a session there, so Asia-wide holes (09-10, 09-21, 09-23,
07-16), Japan/Korea 09-29 and 1,028 Sunday-dated ASX rows (UTC dating) sat in
the store for weeks behind green gates (state/SESSION_BARS_FIX.md). This
check's calendar comes from TradingView instead: data/session_calendar.json,
two liquid names per region, pulled nightly by build_session_calendar.py and
dated in each exchange's own timezone.

WHAT IT DOES. Per universe region, over its last WINDOW_SESSIONS reference
sessions that were DUE in the store -- final (session_clock.bar_is_final, with
the longest feed delay) when fetch_today_tv last ran, per
data/run_state/fetch_today_report.json -- it reports
  HOLE     a session a reference traded on where fewer than HOLE_SHARE of the
           region's names (those with a bar on or before that date in the
           window) have a bar;
  WEEKEND  store rows dated Saturday or Sunday on a day no reference traded
           (a real weekend session, e.g. NSE's Sunday budget day, is on the
           calendar and passes).
Severity: AMBER; RED only for a hole in the region's last RED_SESSIONS due
sessions that every reference covering that date traded on, so one halted or
glitched name cannot turn the gate RED. A session that closed after the last
fetch is not due yet, however the store got its bars (a resync or bar_repair
run writes part of a session between fetches). The next fetch re-reads the last
two sessions (fetch_today_tv [1]/[2]), so a fresh hole usually heals on its
own; an older one is planned with resync_recent_bars.py (--apply needs the
owner's OK). A missing or stale calendar is one AMBER row, and the weekend test
still runs without it.

A LEAF MODULE like qa_stale_series: pandas/pyarrow, the standard library and
session_clock (stdlib-only); no fetch, engine or network code.

  python3 pipeline/qa_session_calendar.py        # print C24 rows standalone
"""
import datetime as dt
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import session_clock                                     # leaf: stdlib + zoneinfo

DATA = Path(__file__).resolve().parent.parent / "data"
OHLCV_PATH = DATA / "ohlcv.parquet"
UNIVERSE_PATH = DATA / "universe.csv"
CALENDAR_PATH = DATA / "session_calendar.json"
FETCH_REPORT_PATH = DATA / "run_state" / "fetch_today_report.json"

WINDOW_SESSIONS = 30    # trailing due reference sessions judged per region
RED_SESSIONS = 3        # a confirmed hole this recent is RED
HOLE_SHARE = 0.5        # under this share of the region's names = whole-market hole
MIN_NAMES = 20          # smaller regions (the 2-name "Europe" bucket) are skipped
WINDOW_DAYS = 75        # calendar days read from the store (30 sessions + long holidays)
STALE_H = 30            # calendar this much older than the last fetch = stale


def load_window(path, days=WINDOW_DAYS, today=None):
    import pyarrow.parquet as pq
    since = pd.Timestamp(today or pd.Timestamp.today()).normalize() - pd.Timedelta(days=days)
    df = pq.read_table(str(path), columns=["symbol", "date"],
                       filters=[("date", ">=", since)]).to_pandas()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    return df


def _when(s):
    """Aware datetime from an ISO stamp; a naive one is machine-local (fetch_today_tv)."""
    t = dt.datetime.fromisoformat(str(s))
    return t if t.tzinfo else t.astimezone()


def fetch_time(path=None):
    """When fetch_today_tv last ran (its report's generated_at), or None."""
    try:
        return _when(json.loads(Path(path or FETCH_REPORT_PATH).read_text())["generated_at"])
    except Exception:  # noqa: BLE001 -- the caller falls back
        return None


def assess(bars, region_of, calendar, horizon=None, window=WINDOW_SESSIONS,
           red_n=RED_SESSIONS, share=HOLE_SHARE, min_names=MIN_NAMES):
    """Pure core. bars: symbol/date (normalized); region_of: {symbol: region};
    calendar: session_calendar.json as a dict, or None; horizon: aware datetime
    of the last fetch (None = every calendar session is due). Returns
    {region: {"names", "due": [Timestamp], "calendar": bool,
              "holes": [(date, have, of, traded_refs, recent, confirmed)],
              "weekend": [(date, rows, names)]}}."""
    cal = (calendar or {}).get("regions", {})
    df = bars[["symbol", "date"]].drop_duplicates()
    df = df.assign(region=df["symbol"].map(region_of)).dropna(subset=["region"])
    out = {}
    for reg, g in df.groupby("region"):
        if g["symbol"].nunique() < min_names:
            continue
        refs = [r for r in (cal.get(reg) or {}).get("refs", []) if r.get("sessions")]
        sets = [set(pd.to_datetime(r["sessions"])) for r in refs]
        spans = [(min(s), max(s)) for s in sets]
        tz = refs[0]["tz"] if refs else None
        due = sorted(d for d in set().union(*sets) if horizon is None
                     or session_clock.bar_is_final(d.date(), tz, "out_of_session", None,
                                                   horizon))[-window:]
        first = np.sort(g.groupby("symbol")["date"].min().values)
        per = g.groupby("date")["symbol"].nunique()
        slot = out[reg] = {"names": int(g["symbol"].nunique()), "due": due,
                           "calendar": bool(refs), "holes": [], "weekend": []}
        for i, d in enumerate(due):
            of = int(np.searchsorted(first, d.to_datetime64(), side="right"))
            have = int(per.get(d, 0))
            if not of or have >= share * of:
                continue
            traded = [r["tv"] for r, s in zip(refs, sets) if d in s]
            covering = sum(lo <= d <= hi for lo, hi in spans)
            slot["holes"].append((d, have, of, traded, i >= len(due) - red_n,
                                  len(traded) == covering))
        start = due[0] if due else g["date"].max() - pd.Timedelta(days=45)
        wk = g[(g["date"] >= start) & (g["date"].dt.dayofweek >= 5)
               & ~g["date"].isin(list(set().union(*sets)))]
        for d, w in wk.groupby("date"):
            slot["weekend"].append((d, len(w), int(w["symbol"].nunique())))
    return out


def _hole_txt(h):
    d, have, of, traded, recent, confirmed = h
    tag = (", recent" if recent else "") + ("" if confirmed else f", only {'/'.join(traded)}")
    return f"{d.date()} {d.day_name()[:3]} ({have}/{of}{tag})"


def c24_session_calendar(rep, ohlcv_path=None, universe_path=None, calendar_path=None,
                         fetch_report_path=None, today=None):
    ohlcv_path = Path(ohlcv_path or OHLCV_PATH)
    calendar_path = Path(calendar_path or CALENDAR_PATH)
    try:
        bars = load_window(ohlcv_path, today=today)
        uni = pd.read_csv(universe_path or UNIVERSE_PATH, dtype=str,
                          usecols=["symbol", "region"]).dropna()
    except Exception as e:  # noqa: BLE001 -- a QA check reports, never raises
        rep.add("C24", "AMBER", "ohlcv.parquet", None, "unreadable", "-",
                f"Session-calendar check skipped: {type(e).__name__}: {e}")
        return
    calendar, cal_at = None, None
    try:
        calendar = json.loads(calendar_path.read_text())
        cal_at = _when(calendar["generated_at"])
    except Exception as e:  # noqa: BLE001
        calendar = None
        why = "missing" if isinstance(e, FileNotFoundError) else f"unreadable ({type(e).__name__})"
        rep.add("C24", "AMBER", "session_calendar.json", None, why, "present",
                f"No TradingView reference calendar ({why}): whole-market holes cannot be "
                f"judged; weekend-dated bars still are. Build it with "
                f"python3 pipeline/build_session_calendar.py.")
    horizon = fetch_time(fetch_report_path)
    if horizon is None:           # no fetch report: the newest thing we know was written
        horizon = min(t for t in (cal_at, dt.datetime.fromtimestamp(
            ohlcv_path.stat().st_mtime).astimezone()) if t is not None)
    if cal_at and (horizon - cal_at).total_seconds() > STALE_H * 3600:
        rep.add("C24", "AMBER", "session_calendar.json", None,
                f"{(horizon - cal_at).total_seconds() / 3600:.0f}h behind", f"<= {STALE_H}h",
                f"The reference calendar ({cal_at:%Y-%m-%d %H:%M}) predates the last fetch "
                f"({horizon:%Y-%m-%d %H:%M}): sessions after it are not judged. Rebuild with "
                f"python3 pipeline/build_session_calendar.py.")
    res = assess(bars, dict(zip(uni["symbol"], uni["region"])), calendar, horizon)
    n_ok = 0
    for reg, r in sorted(res.items()):
        if r["holes"]:
            red = any(rec and conf for _, _, _, _, rec, conf in r["holes"])
            rows = sorted(r["holes"], key=lambda h: h[0], reverse=True)
            txt = "; ".join(_hole_txt(h) for h in rows[:8]) + (
                f" +{len(rows) - 8} more" if len(rows) > 8 else "")
            fix = ("The next fetch re-reads the last two sessions (fetch_today_tv [1]/[2]); "
                   "if it persists, plan" if red else "Plan")
            rep.add("C24", "RED" if red else "AMBER", "ohlcv.parquet", reg,
                    f"{len(rows)} hole(s)", f">= {HOLE_SHARE:.0%} of names on each "
                    f"reference session",
                    f"{len(rows)} of the last {len(r['due'])} {reg} sessions TradingView's "
                    f"reference names traded have bars for under half of {reg}'s names "
                    f"(have/of, newest first): {txt}. {fix} the refill with python3 "
                    f"pipeline/resync_recent_bars.py --pull, then its dry run; --apply "
                    f"needs the owner's OK.")
        if r["weekend"]:
            n = sum(w[1] for w in r["weekend"])
            days = ", ".join(f"{d.date()} {d.day_name()[:3]} ({k})"
                             for d, k, _ in r["weekend"][-6:])
            rep.add("C24", "AMBER", "ohlcv.parquet", reg, f"{n} weekend rows",
                    "0 rows dated Sat/Sun",
                    f"{n} {reg} bars are dated on a weekend no reference traded -- "
                    f"mis-dated sessions (UTC dating, see session_clock.py): {days}. "
                    f"resync_recent_bars.py's plan deletes weekend-dated rows.")
        if not r["holes"] and not r["weekend"] and r["calendar"]:
            n_ok += 1
    blind = sorted(reg for reg, r in res.items() if not r["calendar"])
    if blind and calendar is not None:
        rep.add("C24", "AMBER", "session_calendar.json", None, f"{len(blind)} region(s)",
                "every region", f"No reference sessions for {', '.join(blind)}: their "
                f"whole-market holes are not judged. Rebuild with "
                f"python3 pipeline/build_session_calendar.py.")
    rep.ok_summary("C24", n_ok, f"regions whose last {WINDOW_SESSIONS} TradingView "
                                f"reference sessions are all in the store")


class _Report:                            # standalone runs only
    def __init__(self):
        self.checks = []

    def add(self, cid, sev, dataset, market, measured, threshold, verdict):
        self.checks.append(dict(id=cid, severity=sev, dataset=dataset, market=market,
                                measured=measured, threshold=threshold, verdict=verdict))

    def ok_summary(self, cid, n_clean, what):
        if n_clean:
            self.add(cid, "OK", "(summary)", None, n_clean, "-",
                     f"{n_clean} {what} passed with no issue.")


def main(argv=None):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--ohlcv", default=None, help="store to judge (default data/ohlcv.parquet)")
    ap.add_argument("--fetch-report", default=None, help="fetch_today_report.json to read "
                    "the last fetch time from")
    ap.add_argument("--today", default=None, help="anchor the store window (YYYY-MM-DD)")
    args = ap.parse_args(argv)
    rep = _Report()
    c24_session_calendar(rep, ohlcv_path=args.ohlcv, fetch_report_path=args.fetch_report,
                         today=args.today)
    for c in rep.checks:
        print(f"{c['severity']:5s} {c['market'] or '-':12s} {c['measured']!s:16s} {c['verdict']}")
    return 1 if any(c["severity"] == "RED" for c in rep.checks) else 0


if __name__ == "__main__":
    sys.exit(main())
