#!/usr/bin/env python3
"""build_plab_build.py — Product tab ▸ Build-out page data (2026-11-29).

Validates the research files state/plab/build/<SYM>.json (one company each: sites, targets, scale, capex, pricing,
scenarios, gates, sources — every number tagged r/g/d/e) and writes ONE small file for web/plab_build.js:
web/data/plab/build/index.json = {"v", "as_of", "rows": {SYM: profile}}. Stdlib only. --check validates only.

Gates are a permanent record (owner 2026-11-29: dates stay after they pass, with the result and the stock price).
state/plab/gates_ledger.json remembers every gate once built. A PAST gate that a refreshed research file drops is
carried forward; a future gate dropped before its date is let go. Each past gate with an exact date (on, else when)
gets its stock move px from web/data/spark.json (TradingView closes): close before the date → close of the session
after it, so pre-market, intraday and after-close news all count. It is computed once and kept in the ledger after the
126-day sparkline window rolls past it. Results (res, tag, on, rsrc) are written into the research file by the
results refresh (state/briefs/plab-gates-results.md). --due prints past gates with no result yet. --today YYYY-MM-DD.
"""
import bisect, calendar, datetime as dt, glob, json, os, re, sys
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "state", "plab", "build")
OUT = os.path.join(ROOT, "web", "data", "plab", "build")
LEDGER = os.path.join(ROOT, "state", "plab", "gates_ledger.json")
SPARK = os.path.join(ROOT, "web", "data", "spark.json")
NEED = ("s", "as_of", "title", "verdict", "tiles", "targets", "years", "sites", "scenarios", "sources")
STATUS = {"operational", "partial", "construction", "permit", "proposed"}
TAGS = {"met", "missed", "slipped", "mixed"}
WHEN = re.compile(r"^(\d{4})(?:-(\d{2})(?:-(\d{2}))?|-Q([1-4])|-H([12]))?$")
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
HORIZON = "end-2027"   # owner 2026-11-29: every page's bear/base/bull at one date, so the pages compare


def check(d, f):
    errs = [f"{f}: missing {k}" for k in NEED if k not in d]
    for s in d.get("sites", []):
        if s.get("status") not in STATUS:
            errs.append(f"{f}: site {s.get('name')} status {s.get('status')!r}")
        if len(s.get("online") or []) != len(d.get("years") or []):
            errs.append(f"{f}: site {s.get('name')} online[] length != years[]")
    ids = {x.get("id") for x in d.get("sources", [])}
    for t in d.get("tiles", []):
        for i in t.get("src") or []:
            if i not in ids:
                errs.append(f"{f}: tile {t.get('k')} cites unknown source {i}")
    if d.get("scenario_when") != HORIZON:
        errs.append(f"{f}: scenario_when {d.get('scenario_when')!r}: every page's cases sit at {HORIZON}")
    col = d.get("scenario_col") or HORIZON[-4:]
    if not any(col in str(y) for y in d.get("years") or []):
        errs.append(f"{f}: no {col!r} column in years[] for the scenario markers (add one or set scenario_col)")
    for c in d.get("scenarios", []):
        gw, pr, rr = c.get("gw"), c.get("price"), c.get("runrate")
        if all(isinstance(v, (int, float)) for v in (gw, pr, rr)) and abs(gw * pr - rr) > max(2, 0.06 * rr):
            errs.append(f"{f}: {c.get('k')} run-rate {rr} != GW x price {gw * pr:.1f}")
    return errs


def gate_warnings(d, f):
    """Gate problems warn rather than block, so one odd date never hides a company's page."""
    out = []
    for g in d.get("gates", []):
        w = g.get("what", "")[:40]
        if not span(g.get("when")):
            out.append(f"{f}: gate {w!r} when {g.get('when')!r} (use YYYY-MM-DD | YYYY-MM | YYYY-Qn | YYYY-H1)")
        if g.get("on") and not DAY.match(str(g["on"])):
            out.append(f"{f}: gate {w!r} on {g.get('on')!r} is not YYYY-MM-DD")
        if g.get("tag") and g["tag"] not in TAGS:
            out.append(f"{f}: gate {w!r} tag {g.get('tag')!r} (met | missed | slipped | mixed)")
    return out


def span(w):
    """(first, last) calendar day a gate can fall on."""
    m = WHEN.match(str(w or ""))
    if not m:
        return None
    y = int(m[1])
    if m[3]:
        d = dt.date(y, int(m[2]), int(m[3]))
        return d, d
    a, b = (int(m[2]),) * 2 if m[2] else (int(m[4]) * 3 - 2, int(m[4]) * 3) if m[4] else \
        (int(m[5]) * 6 - 5, int(m[5]) * 6) if m[5] else (1, 12)
    return dt.date(y, a, 1), dt.date(y, b, calendar.monthrange(y, b)[1])


def gate_day(g):
    return g.get("on") or g.get("when")


def is_past(g, today):
    s = span(gate_day(g))
    return bool(s) and s[1] < today


def merge_gates(gates, old, today):
    """Research gates + past ledger gates the research file no longer lists; a stock move already found is kept."""
    key = lambda g: (g.get("when"), g.get("what"))
    have, whens, prev = {key(g) for g in gates}, {g.get("when") for g in gates}, {key(g): g for g in old}
    carried = [dict(g, carried=True) for g in old if key(g) not in have and g.get("when") not in whens and is_past(g, today)]
    out = []
    for g in list(gates) + carried:
        g = dict(g)
        p = (prev.get(key(g)) or {}).get("px")
        if p and not g.get("px") and p.get("at") == gate_day(g):
            g["px"] = p
        out.append(g)

    def mid(g):
        s = span(gate_day(g))
        return s[0] + (s[1] - s[0]) / 2 if s else dt.date.max
    out.sort(key=mid)
    return out, len(carried)


def reaction(spark, sym, day):
    """Close before the gate day → close of the session after it (skipping days with no print for this symbol)."""
    dates, ser = spark.get("dates") or [], (spark.get("series") or {}).get(sym)
    if not ser or len(ser) > len(dates):
        return None
    off = len(dates) - len(ser)      # each series is the symbol's last N closes, right-aligned to the US date axis
    val = lambda k: ser[k - off] if off <= k < len(dates) else None
    i = bisect.bisect_left(dates, day)
    j = i + 1 if i < len(dates) and dates[i] == day else i
    k0 = i - 1
    while k0 >= off and val(k0) is None:
        k0 -= 1
    k1 = j
    while k1 < len(dates) and val(k1) is None:
        k1 += 1
    if i == 0 or k0 < off or k1 >= len(dates):
        return None          # before the window or the listing, or the closing session is not in yet
    c0, c1 = val(k0), val(k1)
    return {"at": day, "d0": dates[k0], "c0": c0, "d1": dates[k1], "c1": c1, "r": round((c1 / c0 - 1) * 100, 1)}


def last_close(spark, sym):
    dates, ser = spark.get("dates") or [], (spark.get("series") or {}).get(sym) or []
    if len(ser) > len(dates):
        return None
    for k in range(len(ser) - 1, -1, -1):
        if ser[k] is not None:
            return {"d": dates[len(dates) - len(ser) + k], "c": ser[k]}
    return None


def load(path, empty):
    try:
        return json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError):
        return empty


def main(argv):
    today = dt.date.fromisoformat(argv[argv.index("--today") + 1]) if "--today" in argv \
        else dt.datetime.now(ZoneInfo("Asia/Singapore")).date()
    rows, errs, warns = {}, [], []
    for f in sorted(glob.glob(os.path.join(SRC, "*.json"))):
        d = json.load(open(f, encoding="utf-8"))
        e = check(d, os.path.basename(f))
        errs += e
        warns += gate_warnings(d, os.path.basename(f))
        if not e:
            rows[d["s"]] = d
    for e in errs:
        print("  ERROR:", e)
    for w in warns:
        print("  WARN:", w)
    build = not ({"--check", "--due"} & set(argv))
    ledger = load(LEDGER, {})
    ledger.setdefault("rows", {})
    spark = load(SPARK, {}) if build else {}
    due, n_past, n_res, n_carry, n_px = [], 0, 0, 0, 0
    for sym, d in rows.items():
        gates, nc = merge_gates(d.get("gates") or [], ledger["rows"].get(sym, []), today)
        n_carry += nc
        for g in gates:
            if not is_past(g, today):
                continue
            n_past += 1
            n_res += bool(g.get("res"))
            if not g.get("res"):
                due.append({"s": sym, "when": g.get("when"), "on": g.get("on"), "what": g.get("what"), "carried": bool(g.get("carried"))})
            day = gate_day(g)
            if build and not g.get("px") and DAY.match(str(day)):
                r = reaction(spark, sym, day)
                if r:
                    g["px"], n_px = r, n_px + 1
        d["gates"] = gates
        if build:
            d["last"] = last_close(spark, sym)
            ledger["rows"][sym] = gates
    if "--due" in argv:
        print(json.dumps(due, ensure_ascii=False, indent=1))
        return 0
    print(f"build_plab_build: {len(rows)} companies · {len(errs)} errors · gates: {n_past} passed, {n_res} with results, "
          f"{len(due)} awaiting results, {n_carry} carried forward, {n_px} new stock moves")
    if not build or not rows:
        return 1 if errs else 0
    os.makedirs(OUT, exist_ok=True)
    doc = {"v": 1, "as_of": max(r["as_of"] for r in rows.values()), "rows": rows}
    with open(os.path.join(OUT, "index.json"), "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, separators=(",", ":"))
    ledger.update(v=1, note="Every Build-out gate once built; past gates are carried forward and keep their stock move "
                            "(px). Written by pipeline/build_plab_build.py — do not hand-edit.")
    ledger.pop("as_of", None)    # no date stamp: the file only changes when a gate or a stock move does
    with open(LEDGER, "w", encoding="utf-8") as fh:
        json.dump(ledger, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    print(f"build_plab_build: wrote web/data/plab/build/index.json ({os.path.getsize(os.path.join(OUT, 'index.json')) // 1024} KB)"
          " + state/plab/gates_ledger.json")
    return 1 if errs else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
