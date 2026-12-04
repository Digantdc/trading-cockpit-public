#!/usr/bin/env python3
"""line_status.py — which universe lines stopped trading, and what became of them (2026-11-11).

WHY. data/universe.csv is append-only (fetch_us_universe.merge_universe and the intl builder never drop
a row), so a line TradingView stopped serving stays in every table with its last price: on 2026-11-11
the Competitor Analysis page listed 292 lines with no bar for over a week, and the business profiles'
rival chips pointed at them 162 times (QRVO and WBD 12 times each). But a stale bar is NOT proof a line
is dead: bar_repair.py's TradingView check of those lines found 148 still trading there — our stored
history had frozen (106 split/adjustment re-seeds the nightly 25% guard refused, 41 missed fills, one
exchange move). Calling those "no longer trading" would trade one silent error for another.

WHAT. For every universe line whose last bar in data/ohlcv.parquet is more than STALE_DAYS calendar days
behind its own market's newest bar (per region, so a market holiday never trips it), one status:
  moved   the same company under a new code `to`   (a board move, new ticker, rename, holding swap)
  merged  absorbed by the company trading as `to`   (the page links the buyer)
  gone    TradingView no longer lists it, or lists it with no bars (taken private, delisted)
  halted  TradingView still lists it with no newer bar (suspended)
  feed    TradingView still trades it: OUR history stopped (repair: bar_repair.py --apply)
  stale   not (yet) confirmed either way with TradingView
Evidence, strongest first: pipeline/fin_successors.json (curated, checked with TradingView symbol search
and bar dates) → data/run_state/symbol_status.json (bar_repair.py's TradingView verdicts: delisted /
renamed / suspended / behind / no_bars) → nothing (stale). A renamed verdict without a curated entry is
the same company when the new code barely traded alongside the old one (fewer than SAME_OVERLAP bars in
the SAME_DAYS before the old line's last: EQR → VMRK 0, MGPI → CASK 1), else a merger (INDV → SUPN: 63 —
Supernus traded every day beside it). The call is kept once made (data/run_state/line_status.json),
because a later re-seed gives the new line the old line's history.

NOT_TRADING (everything but `feed`) leaves the company view's peer picks and the Markets sector
aggregates; the finder still finds them (ranked after live lines, labelled) so an old ticker lands on
a page that explains itself.

  python3 pipeline/line_status.py           # counts by status and market; writes the run_state record
  python3 pipeline/line_status.py --tv      # first ask TradingView about stale lines not yet checked
                                            # (bar_repair dry run: never writes the price store)
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data"
OHLCV = DATA / "ohlcv.parquet"
UNIVERSE = DATA / "universe.csv"
STATUS = DATA / "run_state" / "symbol_status.json"
RECORD = DATA / "run_state" / "line_status.json"
TV_PLAN = DATA / "run_state" / "line_status_tv_plan.json"
SUCCESSORS = Path(__file__).resolve().parent / "fin_successors.json"

STALE_DAYS = 7          # calendar days behind the line's own market (≈ qa_stale_series' 5 sessions)
SAME_DAYS = 90          # window before a renamed line's last bar in which its successor's own bars are counted
SAME_OVERLAP = 10       # fewer successor bars than this in that window = the same company under a new ticker
RECHECK_DAYS = 14       # a `feed` / `halted` verdict older than this is asked again (--tv)
NOT_TRADING = frozenset({"moved", "merged", "gone", "halted", "stale"})


def _load(p, default):
    try:
        return json.loads(Path(p).read_text())
    except (OSError, ValueError):
        return default


def bar_span():
    """{symbol: (first, last)} ISO dates from the price store (~1 s: two columns, grouped in Arrow)."""
    import pyarrow.parquet as pq
    t = pq.read_table(str(OHLCV), columns=["symbol", "date"])
    g = t.group_by("symbol").aggregate([("date", "min"), ("date", "max")]).to_pydict()
    out = {}
    for s, a, b in zip(g["symbol"], g["date_min"], g["date_max"]):
        if a is not None and b is not None:
            out[s] = (a.date().isoformat(), b.date().isoformat())
    return out


def overlap_bars(pairs):
    """{(old, new): bars `new` printed in the SAME_DAYS before `old`'s last bar} — reads only those symbols."""
    if not pairs:
        return {}
    import pyarrow.parquet as pq
    t = pq.read_table(str(OHLCV), columns=["symbol", "date"],
                      filters=[("symbol", "in", sorted({n for _o, n, _l in pairs}))]).to_pydict()
    dates = {}
    for s, d in zip(t["symbol"], t["date"]):
        dates.setdefault(s, []).append(d.date().isoformat())
    out = {}
    for o, n, last in pairs:
        lo = (dt.date.fromisoformat(last) - dt.timedelta(days=SAME_DAYS)).isoformat()
        out[(o, n)] = sum(1 for d in dates.get(n, []) if lo <= d < last)
    return out


def regions():
    import csv
    with open(UNIVERSE, newline="") as f:
        return {r["symbol"]: (r.get("region") or "US") for r in csv.DictReader(f)}


def _days(a, b):
    return (dt.date.fromisoformat(a) - dt.date.fromisoformat(b)).days


def classify(span, region_of, status=None, succ=None, prev=None, overlap=None, stale_days=STALE_DAYS):
    """Pure core: {symbol: {"st", "last", ["to", "why", "same"]}} for the stale universe lines.
    overlap: {(old, new): successor bars before the switch} (overlap_bars); a pair missing from it is a merger."""
    status, succ, prev, overlap = status or {}, succ or {}, prev or {}, overlap or {}
    ref = {}
    for s, reg in region_of.items():
        if s in span and span[s][1] > ref.get(reg, ""):
            ref[reg] = span[s][1]
    out = {}
    for s, reg in sorted(region_of.items()):
        if s not in span:
            continue
        last = span[s][1]
        if _days(ref[reg], last) <= stale_days:
            continue
        rec = {"st": "stale", "last": last}
        st = status.get(s) or {}
        kind = st.get("status")
        if kind in ("suspended", "behind", "no_bars") and st.get("last_bar") != last:
            kind = None                                    # it moved since that verdict: unconfirmed again
        c = succ.get(s)
        to = None
        if c and c.get("to") in region_of and c["to"] != s:
            to, same, why = c["to"], bool(c.get("same")), c.get("why")
        elif kind == "renamed" and st.get("successor") in region_of and st["successor"] != s:
            to, why = st["successor"], None
            p = prev.get(s) or {}
            if p.get("to") == to and isinstance(p.get("same"), bool):
                same = p["same"]                           # decided once; a re-seed must not flip it
            else:
                same = (s, to) in overlap and overlap[(s, to)] < SAME_OVERLAP
        if to:
            rec.update(st="moved" if same else "merged", to=to, same=same)
            if why:
                rec["why"] = why
        elif kind in ("delisted", "no_bars", "renamed"):   # renamed to a code we do not carry: gone from here
            rec["st"] = "gone"
        elif kind == "suspended":
            rec["st"] = "halted"
        elif kind == "behind":
            rec["st"] = "feed"
        out[s] = rec
    return out


def build(write=False, verbose=False):
    """Classify from the current files; with write=True also save the run_state record (sticky `same`)."""
    prev = (_load(RECORD, {}) or {}).get("rows") or {}
    succ = (_load(SUCCESSORS, {}) or {}).get("map") or {}
    span, reg, status = bar_span(), regions(), _load(STATUS, {})
    pairs = [(s, v["successor"], span[s][1]) for s, v in status.items()
             if isinstance(v, dict) and v.get("status") == "renamed" and v.get("successor") in reg
             and s in span and s not in succ and (prev.get(s) or {}).get("to") != v.get("successor")]
    out = classify(span, reg, status, succ, prev, overlap_bars(pairs))
    if write:
        RECORD.parent.mkdir(parents=True, exist_ok=True)
        tmp = RECORD.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({"as_of": dt.date.today().isoformat(), "stale_days": STALE_DAYS,
                                   "rows": out}, indent=1, sort_keys=True))
        tmp.replace(RECORD)
    if verbose:
        reg = regions()
        c = Counter(r["st"] for r in out.values())
        print(f"line_status: {len(out)} lines with no bar for over {STALE_DAYS} days — "
              + ", ".join(f"{k} {c[k]}" for k in ("moved", "merged", "gone", "halted", "feed", "stale") if c[k]))
        by = Counter((reg.get(s), r["st"]) for s, r in out.items())
        for m in sorted({k[0] for k in by}, key=lambda m: -sum(v for k, v in by.items() if k[0] == m)):
            print(f"  {m:<12} " + " ".join(f"{st} {by[(m, st)]}" for st in ("moved", "merged", "gone", "halted", "feed", "stale")
                                          if by[(m, st)]))
    return out


def unchecked(rows, status, today=None):
    """Stale lines TradingView has not ruled on at their current last bar (or whose live-side verdict aged)."""
    today = today or dt.date.today().isoformat()
    out = []
    for s, r in rows.items():
        st = status.get(s) or {}
        if r["st"] == "stale":
            out.append(s)
        elif r["st"] in ("feed", "halted") and _days(today, st.get("checked") or "2000-01-01") > RECHECK_DAYS:
            out.append(s)
    return sorted(out)


def ask_tv(rows):
    """bar_repair dry run on the unchecked lines: its verdicts land in symbol_status.json; its plan goes to a
    file of our own so a hand-made bar_repair plan is never overwritten. Never writes the price store."""
    syms = unchecked(rows, _load(STATUS, {}))
    if not syms:
        print("line_status --tv: every stale line already has a TradingView verdict")
        return 0
    print(f"line_status --tv: asking TradingView about {len(syms)} line(s): {', '.join(syms[:20])}"
          + (" …" if len(syms) > 20 else ""))
    import bar_repair
    bar_repair.run(symbols=set(syms), apply=False, hole_regions=(), plan_path=TV_PLAN, verbose=True)
    return len(syms)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--tv", action="store_true", help="ask TradingView about unchecked stale lines first")
    a = ap.parse_args(argv)
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    if a.tv:
        try:
            ask_tv(build())
        except Exception as e:                             # noqa: BLE001 — a failed check keeps yesterday's verdicts
            print(f"line_status --tv: TradingView check failed ({e!r}); keeping the recorded verdicts")
    build(write=True, verbose=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
