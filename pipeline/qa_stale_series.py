#!/usr/bin/env python3
"""C18 -- per-symbol staleness and holes in data/ohlcv.parquet (2026-09-25).

WHY THIS EXISTS. On 2026-09-25, 82 US universe names had no bar for more than
a week -- MNST since 08-10, TEAM 08-06, APH 09-02 -- while the store's max date
was current. fetch_today_tv's 25% guard had locked them out (see
bar_repair.py), and nothing said so: the only coverage gates (fetch_today_tv's
thin-fetch floor, coverage_check.py / C15) count symbols per session in
aggregate, and 82 of 3,683 is 2% -- far inside a 90% floor. The Model Hub
then persisted entry_close=None for 38 picks and dropped them from its
forward stats. This check looks at every symbol instead of every session.

WHAT IT DOES. Reads symbol/date/close/volume for the trailing WINDOW_DAYS
(pyarrow date filter) and universe.csv's region column; derives each region's
session calendar from the store itself (dates on which half its names have a
bar -- bar_repair.region_sessions, so 22 markets need no holiday tables) and
reports, per region:
  STALE  universe names whose last bar is more than N_SESSIONS region sessions
         behind the region's latest session, or that have no bar in the window;
  HOLES  liquid US names (median traded value >= LIQUID_USD a day) missing a
         session inside the trailing HOLE_SESSIONS -- TV always has a bar for
         them, so a hole is a missed fetch (IBM 07-14..07-27, MRVI, ANF);
  RETIRE names bar_repair.py found delisted or renamed on TradingView
         (data/run_state/symbol_status.json) -- counted apart, because they
         need retiring from universe.csv, not a re-fetch.
Severity: AMBER for any of the three; RED only when a region's stale share
reaches RED_SHARE (a systemic fetch or mapping break -- C15's scale). A few
stale names should not withhold the whole publish; the repair is
`python3 pipeline/bar_repair.py` (dry run) then `--apply`.

A LEAF MODULE, like qa_checks' other imports (market_calendar, yield_guard):
pandas/pyarrow and the standard library only, no fetch or engine code. It
also owns region_sessions(), which bar_repair.py imports, so the check and the
repair agree on what a missed session is.

  python3 pipeline/qa_stale_series.py            # print C18 rows standalone
"""
import json
import sys
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parent.parent / "data"
OHLCV_PATH = DATA / "ohlcv.parquet"
UNIVERSE_PATH = DATA / "universe.csv"
STATUS_PATH = DATA / "run_state" / "symbol_status.json"

N_SESSIONS = 5          # more than this many region sessions behind = stale
RED_SHARE = 0.05        # a region this stale is broken, not unlucky
HOLE_SESSIONS = 20      # trailing US sessions searched for holes
LIQUID_USD = 5e6        # median daily traded value that makes a hole a miss
WINDOW_DAYS = 150       # calendar days read from the store
SESSION_SHARE = 0.5     # a date is a region session when half its names have a bar


def region_sessions(bars, region_of, share=SESSION_SHARE, min_names=20):
    """{region: DatetimeIndex} -- the dates on which at least `share` of the
    region's symbols carry a bar. Derived from the store itself, so 22 markets
    need no holiday tables; regions under `min_names` symbols are skipped."""
    df = bars[["symbol", "date"]].copy()
    syms = df["symbol"].unique()
    df["region"] = df["symbol"].map(dict(zip(syms, map(region_of, syms))))
    out = {}
    for reg, g in df.groupby("region"):
        n = g["symbol"].nunique()
        if n < min_names:
            continue
        per = g.groupby("date")["symbol"].nunique()
        out[reg] = pd.DatetimeIndex(sorted(per[per >= share * n].index))
    return out


def load_window(path, days=WINDOW_DAYS, today=None):
    import pyarrow.parquet as pq
    since = pd.Timestamp(today or pd.Timestamp.today()).normalize() - pd.Timedelta(days=days)
    df = pq.read_table(str(path), columns=["symbol", "date", "close", "volume"],
                       filters=[("date", ">=", since)]).to_pandas()
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    return df


def assess(bars, universe, status=None, n=N_SESSIONS, hole_sessions=HOLE_SESSIONS,
           liquid=LIQUID_USD):
    """Pure core. bars: symbol/date/close/volume; universe: symbol -> region.
    Returns {region: {"names", "stale": [(sym, last|None, behind|None, adv)],
    "retire": [(sym, status, successor)], "holes": [(sym, [dates], adv)]}};
    "retire" also holds names TV has no newer bar for ('suspended'), while the
    store's last bar is still the one bar_repair recorded."""
    status = status or {}
    reg_of = dict(universe)
    sessions = region_sessions(bars, lambda s: reg_of.get(s, "?"))
    adv = (bars.assign(v=bars["close"] * bars["volume"])
           .groupby("symbol")["v"].median())
    last = bars.groupby("symbol")["date"].max()
    out = {}
    for sym, reg in sorted(reg_of.items()):
        cal = sessions.get(reg)
        if cal is None or not len(cal):
            continue
        slot = out.setdefault(reg, {"names": 0, "stale": [], "retire": [], "holes": []})
        st = status.get(sym) or {}
        kind = st.get("status")
        if kind == "suspended" and (sym not in last.index
                                    or str(last[sym].date()) != st.get("last_bar")):
            kind = None                     # it traded again since: judge normally
        if kind in ("delisted", "renamed", "suspended"):
            slot["retire"].append((sym, kind, st.get("successor")))
            continue
        slot["names"] += 1
        a = float(adv.get(sym, 0.0) or 0.0)
        if sym not in last.index:
            slot["stale"].append((sym, None, None, a))
            continue
        behind = int(len(cal) - cal.searchsorted(last[sym], side="right"))
        if behind > n:
            slot["stale"].append((sym, str(last[sym].date()), behind, a))
    us_cal = sessions.get("US")
    if us_cal is not None and len(us_cal) and "US" in out:
        win = us_cal[-hole_sessions:]
        liquid_us = {s for s, r in reg_of.items() if r == "US" and adv.get(s, 0) >= liquid
                     and not (status.get(s, {}).get("status") in ("delisted", "renamed"))}
        recent = bars[(bars["date"] >= win[0]) & bars["symbol"].isin(liquid_us)]
        for sym, d in recent.groupby("symbol")["date"]:
            have = pd.DatetimeIndex(d.unique())
            span = win[(win >= have.min()) & (win <= have.max())]
            miss = span.difference(have)
            if len(miss):
                out["US"]["holes"].append((sym, [str(x.date()) for x in miss],
                                           float(adv[sym])))
    return out


def _names(stale, k=8):
    """Most-traded first: 'APH (15 sessions, last 2026-09-02), ...'."""
    rows = sorted(stale, key=lambda r: -r[3])
    txt = ", ".join(f"{s} ({b} sessions, last {d})" if b is not None
                    else f"{s} (no bar in {WINDOW_DAYS}d)" for s, d, b, _ in rows[:k])
    return txt + (f" +{len(rows) - k} more" if len(rows) > k else "")


def c18_stale_series(rep, ohlcv_path=None, universe_path=None, status_path=None,
                     n=N_SESSIONS, today=None):
    ohlcv_path = ohlcv_path or OHLCV_PATH
    universe_path = universe_path or UNIVERSE_PATH
    status_path = Path(status_path or STATUS_PATH)
    try:
        bars = load_window(ohlcv_path, today=today)
        uni = pd.read_csv(universe_path, dtype=str, usecols=["symbol", "region"]).dropna()
        status = json.loads(status_path.read_text()) if status_path.exists() else {}
    except Exception as e:  # noqa: BLE001 -- a QA check reports, never raises
        rep.add("C18", "AMBER", "ohlcv.parquet", None, "unreadable", "-",
                f"Per-symbol staleness skipped: {type(e).__name__}: {e}")
        return
    res = assess(bars, zip(uni["symbol"], uni["region"]), status, n=n)
    n_ok = 0
    for reg, r in sorted(res.items()):          # one row per region with stale names
        stale, names = r["stale"], max(r["names"], 1)
        if not stale:
            n_ok += 1
            continue
        share = len(stale) / names
        sev = "RED" if share >= RED_SHARE else "AMBER"
        rep.add("C18", sev, "ohlcv.parquet", reg, f"{len(stale)} stale",
                f"<= {n} sessions behind",
                f"{len(stale)} of {r['names']} {reg} names ({share:.1%}) have no bar for "
                f"more than {n} sessions -- most traded first: {_names(stale)}. "
                f"Plan the repair with python3 pipeline/bar_repair.py, then --apply.")
    retire = {reg: r["retire"] for reg, r in res.items() if r["retire"]}
    if retire:                                  # one row: universe hygiene, all regions
        n_ret = sum(len(v) for v in retire.values())
        kinds = pd.Series([k for v in retire.values() for _, k, _ in v]).value_counts()
        ex = "; ".join(f"{reg} {len(v)} ("
                       + ", ".join(f"{s}->{succ}" if succ else s for s, _, succ in v[:4])
                       + (" ..." if len(v) > 4 else "") + ")"
                       for reg, v in sorted(retire.items(), key=lambda kv: -len(kv[1])))
        rep.add("C18", "AMBER", "universe.csv", None, f"{n_ret} retire", "0",
                f"{n_ret} universe names have no live TradingView listing to fetch "
                f"({', '.join(f'{c} {k}' for k, c in kinds.items())}): {ex}. Retire them "
                f"from universe.csv (a renamed name's successor is tracked already).")
    holes = [h for r in res.values() for h in r["holes"]]
    if holes:
        rep.add("C18", "AMBER", "ohlcv.parquet", "US", f"{len(holes)} holed",
                f"no missed session in the trailing {HOLE_SESSIONS}",
                f"{len(holes)} liquid US names (>= ${LIQUID_USD / 1e6:.0f}M/day) miss "
                f"sessions: " + ", ".join(f"{s} ({len(d)})" for s, d, _ in
                                          sorted(holes, key=lambda h: -h[2])[:8])
                + ". Fill with python3 pipeline/bar_repair.py --apply.")
    rep.ok_summary("C18", n_ok, f"regions with no series more than {n} sessions stale")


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


def main():
    rep = _Report()
    c18_stale_series(rep)
    for c in rep.checks:
        print(f"{c['severity']:5s} {c['market'] or '-':12s} {c['measured']!s:12s} {c['verdict']}")
    return 1 if any(c["severity"] == "RED" for c in rep.checks) else 0


if __name__ == "__main__":
    sys.exit(main())
