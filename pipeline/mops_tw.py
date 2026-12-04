#!/usr/bin/env python3
"""mops_tw.py — Taiwan filings for Earnings ▸ Growth quality (2026-11-28, state/GAPS_STATE.md).

TradingView has no receivable / inventory / payable balances for Taiwan, so the Gap board's Taiwan rows read the
companies' own quarterly reports from MOPS (Market Observation Post System, the TWSE filing site; free, no key):

    https://mopsov.twse.com.tw/server-java/t164sb01?step=1&CO_ID=<code>&SYEAR=<yyyy>&SSEASON=<q>&REPORT_ID=C

One page per company and quarter (~650 KB HTML) holds the consolidated balance sheet (this quarter end, the last
year end, the same quarter a year earlier), the income statement (quarter, same quarter last year, year to date both
years) and the cash-flow statement (year to date both years), every row keyed by its TW-IFRS account code
(1170 receivables, 130X inventories, 2170 payables, 2130 contract liabilities, …). We keep the coded rows only:

    data/gaps_cache/mops/<code>_<yyyy>Q<q>.json   {"bs": {"dates": [...], "rows": {code: [v, ...]}}, "is": …, "cf": …,
                                                  "lease_recv": [...], "fetched": iso}   (TWD, units, not thousands)
    data/gaps_cache/mops/_missing.json            {"<code>_<yyyy>Q<q>": iso}  — no report yet; retried after 7 days

A crawl is polite (one request every ~2 s, backs off on errors, stops after 8 failures in a row) and resumable: cached
quarters are never refetched, so it can run detached under a time budget and pick up where it stopped.

    python3 pipeline/mops_tw.py crawl [--season 2026Q3] [--budget-s 3600] [--sym 6669.TW,2330.TW]
    python3 pipeline/mops_tw.py show 6669.TW
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import json
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
CACHE = ROOT / "data" / "gaps_cache" / "mops"
ROTATION = ROOT / "web" / "data" / "rotation.json"
URL = "https://mopsov.twse.com.tw/server-java/t164sb01?step=1&CO_ID={co}&SYEAR={y}&SSEASON={q}&REPORT_ID=C"
UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
GAP_S = 1.0                                         # the server takes ~5 s to build a page: ~1 request / 6 s per worker
MISSING_RETRY_DAYS = 7
CODE = re.compile(r"^[0-9A-Z]{4,6}$")

try:
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:                                    # noqa: BLE001
    CTX = ssl.create_default_context()


def latest_season(today=None):
    """the newest quarter every company must have filed: Q1 by 15 May, Q2 by 14 Aug, Q3 by 14 Nov, Q4 by 31 Mar"""
    t = today or dt.date.today()
    y = t.year
    if t >= dt.date(y, 11, 15):
        return y, 3
    if t >= dt.date(y, 8, 15):
        return y, 2
    if t >= dt.date(y, 5, 16):
        return y, 1
    if t >= dt.date(y, 4, 1):
        return y - 1, 4
    return y - 1, 3


def co_id(sym):
    return sym.split(".")[0]


def _num(s):
    s = (s or "").replace(",", "").replace(" ", "").strip()
    if not s or s in ("-", "—"):
        return None
    neg = s.startswith("(") and s.endswith(")")
    s = s.strip("()")
    try:
        v = float(s) * 1000.0                          # MOPS statements are in thousands of TWD
    except ValueError:
        return None
    return -v if neg else v


def _cells(row):
    return [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", c))).strip()
            for c in re.findall(r"(?is)<t[dh][^>]*>(.*?)</t[dh]>", row)]


def _dates(hdr):
    out = []
    for c in hdr[2:]:
        m = re.findall(r"(\d{4})/(\d{1,2})/(\d{1,2})", c)
        if m:
            y, mo, d = m[-1] if "To" not in c else (m[0][0], *re.findall(r"To(\d{1,2})/(\d{1,2})", c)[0]) if re.findall(r"To(\d{1,2})/(\d{1,2})", c) else m[-1]
            out.append(f"{int(y):04d}-{int(mo):02d}-{int(d):02d}")
        else:
            out.append(None)
    return out


def parse(raw):
    """{"bs"|"is"|"cf": {"dates": [...], "rows": {code: [values]}}, "lease_recv": [...]} or None (no statements)"""
    t = raw.decode("utf-8", "ignore")
    out, lease = {}, None
    for tb in re.findall(r"(?is)<table.*?</table>", t)[:6]:
        rows = re.findall(r"(?is)<tr.*?</tr>", tb)
        if len(rows) < 3:
            continue
        title = " ".join(_cells(rows[0]))
        key = "bs" if "Balance Sheet" in title else "is" if "Comprehensive Income" in title else \
            "cf" if "Cash Flows" in title else None
        if not key or key in out:
            continue
        hdr = _cells(rows[1])
        body = {}
        for r in rows[2:]:
            c = _cells(r)
            if len(c) >= 3 and CODE.match(c[0]):
                vals = [_num(x) for x in c[2:]]
                body.setdefault(c[0], vals)                # first occurrence wins
                if key == "bs" and re.search(r"finance lease[s]? receivable|lease payments receivable", c[1], re.I):
                    v = vals[:]
                    lease = v if lease is None else [(a or 0) + (b or 0) if (a is not None or b is not None) else None
                                                    for a, b in zip(lease, v)]
        out[key] = {"dates": _dates(hdr), "rows": body}
    if "bs" not in out:
        return None
    out["lease_recv"] = lease
    return out


def fetch(co, y, q, timeout=60):
    """(parsed | None, status) — status 'ok', 'missing' (no report), 'retry' (throttled / error page / network)"""
    req = urllib.request.Request(URL.format(co=co, y=y, q=q), headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        return None, "missing" if e.code == 404 else "retry"
    except Exception:                                # noqa: BLE001
        return None, "retry"
    p = parse(raw)
    if p:
        return p, "ok"
    txt = raw.decode("utf-8", "ignore")
    if len(raw) < 20000 and not re.search(r"(?i)security|too frequent|overrun|頻繁", txt):
        return None, "missing"                         # a short page without statements: not filed (yet)
    return None, "retry"


def _rel(co, y, q):
    return f"{co}_{y}Q{q}"


def cached(co, y, q):
    p = CACHE / f"{_rel(co, y, q)}.json"
    try:
        return json.loads(p.read_text()) if p.exists() else None
    except (OSError, ValueError):
        return None


def latest_cached(sym, today=None):
    """the newest cached report for a symbol, looking back two quarters from the latest due season"""
    y, q = latest_season(today)
    for _ in range(3):
        d = cached(co_id(sym), y, q)
        if d:
            d["season"] = f"{y}Q{q}"
            return d
        y, q = (y, q - 1) if q > 1 else (y - 1, 4)
    return None


def taiwan_universe():
    rows = json.loads(ROTATION.read_text())
    rows = rows.get("rows", rows) if isinstance(rows, dict) else rows
    out = [r for r in rows if r.get("region") == "Taiwan" and (r.get("sector_raw") or r.get("sector")) != "Financials"]
    out.sort(key=lambda r: -(r.get("mcap") or 0))      # biggest first: a budgeted run covers what matters most
    return [r["symbol"] for r in out if r.get("symbol")]


def crawl(season=None, budget_s=3600, syms=None, part=(0, 1)):
    CACHE.mkdir(parents=True, exist_ok=True)
    y, q = season or latest_season()
    miss_p = CACHE / ("_missing.json" if part[1] == 1 else f"_missing_{part[0]}of{part[1]}.json")
    try:
        missing = json.loads(miss_p.read_text())
    except (OSError, ValueError):
        missing = {}
    todo = (syms or taiwan_universe())[part[0]::part[1]]   # --part k/n: every n-th company (parallel workers)
    t0, n_ok, n_miss, fails, done = time.time(), 0, 0, 0, 0
    for sym in todo:
        if time.time() - t0 > budget_s:
            print(f"mops: budget reached after {done} companies", flush=True)
            break
        co = co_id(sym)
        tries = [(y, q), (y, q - 1) if q > 1 else (y - 1, 4)]  # a late filer: the quarter before
        for yy, qq in tries:
            rel = _rel(co, yy, qq)
            if cached(co, yy, qq):
                break
            m = missing.get(rel)
            if m and (dt.date.today() - dt.date.fromisoformat(m)).days < MISSING_RETRY_DAYS:
                continue
            for attempt in range(3):                   # a dropped or throttled request: back off, same quarter again
                p, st = fetch(co, yy, qq)
                time.sleep(GAP_S)
                if st != "retry":
                    break
                time.sleep(10 * (attempt + 1))
            if st == "ok":
                p["fetched"] = dt.date.today().isoformat()
                tmp = CACHE / f".{rel}.tmp"
                tmp.write_text(json.dumps(p, separators=(",", ":")))
                tmp.replace(CACHE / f"{rel}.json")
                missing.pop(rel, None)
                n_ok += 1
                fails = 0
                break
            if st == "missing":
                missing[rel] = dt.date.today().isoformat()
                n_miss += 1
                fails = 0
                continue
            fails += 1
            wait = min(120, 15 * fails)
            print(f"mops: {sym} {yy}Q{qq} not served (try {fails}) — waiting {wait}s", flush=True)
            time.sleep(wait)
            if fails >= 8:
                print("mops: 8 failures in a row — stopping; the next run resumes", flush=True)
                miss_p.write_text(json.dumps(missing))
                return 3
            break
        done += 1
        if done % 25 == 0:
            miss_p.write_text(json.dumps(missing))
            print(f"mops: {done}/{len(todo)} · new {n_ok} · not filed {n_miss} · {time.time() - t0:.0f}s", flush=True)
    miss_p.write_text(json.dumps(missing))
    print(f"mops: done {done}/{len(todo)} · new {n_ok} · not filed {n_miss} · {time.time() - t0:.0f}s", flush=True)
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("crawl")
    c.add_argument("--season", help="e.g. 2026Q3 (default: the newest quarter due)")
    c.add_argument("--budget-s", type=int, default=3600)
    c.add_argument("--sym", help="comma list of cockpit symbols")
    c.add_argument("--part", default="0/1", help="k/n — this worker takes every n-th company from k (two workers: 0/2, 1/2)")
    s = sub.add_parser("show")
    s.add_argument("sym")
    a = ap.parse_args()
    if a.cmd == "show":
        d = latest_cached(a.sym)
        print(json.dumps(d, indent=1)[:4000] if d else "no cached report")
        return 0
    season = None
    if a.season:
        m = re.match(r"^(\d{4})Q([1-4])$", a.season)
        season = (int(m.group(1)), int(m.group(2))) if m else None
    k, n = (int(x) for x in a.part.split("/"))
    return crawl(season, a.budget_s, a.sym.split(",") if a.sym else None, (k, n))


if __name__ == "__main__":
    sys.exit(main())
