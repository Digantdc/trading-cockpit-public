#!/usr/bin/env python3
"""IPO monitor — nightly fetch runner (spec: state/briefs/ipo-monitor.md §3 "Refresh" and §7).

    python3 pipeline/fetch_ipo.py                  every source, live
    python3 pipeline/fetch_ipo.py --only us,nse    module keys (us in hk jp tw kr cn preipo) and/or source ids
    python3 pipeline/fetch_ipo.py --offline        newest raw-cache copies, zero requests (dev)
    options: --budget N (default 40) · --today YYYY-MM-DD · -v

What it does, per source module `ipo_src_<key>.py` (imported lazily by name, so a missing or broken
module is one failed source and nothing else):
  1. gives the module its own ipo_common.Http with a request allowance (budget guard, below);
  2. calls `fetch(http, today)` under try/except with a wall-clock guard (SOURCE_TIMEOUT_S);
  3. writes `data/ipo/<source id>.json` through ipo_common.write_snapshot(id, rows, status, error).
     A failure (exception, timeout, 0 rows, every feed of the module down) writes status "failed",
     which KEEPS the previous snapshot's rows and their fetched_at — build_ipo.py serves them for 3
     days and then drops them (spec §3). The same rule holds one level down: when ONE feed of a
     module fails and the others deliver, the rows only that feed knew are kept from the previous
     snapshot for 3 days from the fetch that last saw them (carry_failed_feeds; `_seen_at` on the row);
  4. stamps the snapshot with what build_ipo.py needs for the Sources footer: `module`, `payload`
     ("rows" | "pre_ipo"), `feeds` (one entry per feed of the module — Nasdaq / NYSE / SEC for `us` —
     with its own status, row count and note), `requests`, `secs`;
  5. prints one summary line.
Always exits 0: the nightly line is `fetch_ipo.py && build_ipo.py`, and a dead source must never stop
the build from serving the other markets.

Budget guard (spec §7: <=40 requests per run). Every module has a reserve (RESERVE, sums to 40). A
module may use its reserve plus whatever earlier modules left unused, but never the reserve of a module
that has not run yet, so one slow market cannot starve the others. The fixed-cost sources run
first and are reserved exactly what one run costs (pre-IPO = 11: every seeded Kalshi series, or names
would come and go with the night's slack). The two with optional calls run last and share what is
left: India (5 core calls, then the book of each open issue, then terms of new forthcoming issues) and
the US (2 calendar months + NYSE, then the SEC daily index, then overviews and submissions). Measured
on the first live pull, 2026-10-13: a cold night's core calls alone are ~38, so under 40 the optional
US layers (lock-up, CIK, SIC sector) mostly fill in on the second run of the day, when the 6-hour raw
copies of the calendars make room, or over later nights — raw copies under data/ipo/raw/ are free.
v1.1 added two optional layers that cost nothing on a typical night: Taiwan's company-profile files
(0 requests while its saved table knows every code; 2-3 on a cold table, for a new code, or once a week)
and Korea's company pages (each company once ever, <=8 a run; a first backlog of ~45 companies, then only
new names). Korea therefore runs LAST: its pages take what India and the US left over and never the other
way round — the open-issue books and the SEC layers keep their slack.
A module whose request was turned away is flagged "budget-capped" on its line; what it loses is always
an optional layer. `--budget N` raises the total for a run; the reserves (40 in all) stay the floor.
What 48 buys since v1.1 (counted 2026-10-13, verification pass): the 38 core calls of any night plus
10 optional ones. A typical night wants ~46 (38 core + ~8 India books / SEC layers), so Korea reads
~2 company pages — more on a second run of the day, when raw copies make room. A fully cold night (no
raw copies, an empty Taiwan table) wants ~56: Taiwan's 2 profile files and the ~8 India / US calls
take the whole slack, Korea makes its 4 list calls and reads no company page that run. Nothing core
is ever lost; --budget 56 would also clear Korea's backlog at 8 pages a run. By the module caps the
ceiling is 81 (jp 1, tw 7, cn 2, hk 6, preipo 11, in 15, us 27, kr 12).

`--offline` rebuilds snapshots from the raw archive: no request is made, a miss leaves the existing
snapshot untouched, and a rebuilt snapshot keeps the time of the newest raw copy as fetched_at (never
"now" — nothing was fetched). The same holds for a live run in which a module sent no request because
every page was still inside its raw-copy TTL (a second run the same morning).
"""
from __future__ import annotations

import argparse
import collections
import importlib
import json
import re
import signal
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ipo_common as ic  # noqa: E402

# run order = fixed-cost sources first, the ones with optional detail calls last; Korea after India and
# the US since v1.1 (its once-ever company pages are the least urgent optional layer — see the doc)
MODULES = ("jp", "tw", "cn", "hk", "preipo", "in", "us", "kr")
# Requests each module is guaranteed. Fixed-cost sources get exactly what one run costs (jp 1 page,
# tw 4 feeds, kr 3 list pages + KIND, cn <=2 pages, hk 6 pages, preipo 4 Hyperliquid + 1 Polymarket + the
# 6 seeded Kalshi series; tw's profile files and kr's company pages come out of the slack, not a reserve); the rest is split over the two with optional calls: in = tracker + NSE
# handshake + 2 lists + past issues + 2 open-issue books, us = 2 calendar months + NYSE + 2 index days.
RESERVE = {"jp": 1, "tw": 4, "kr": 4, "cn": 2, "hk": 6, "preipo": 11, "in": 7, "us": 5}
BUDGET_TOTAL = 40            # spec §7. Measured 2026-10-13 (first live pull): core calls ~38 on a cold night,
                             # ~46 with every optional layer of a typical night, module caps allow ~77 -> --budget
SOURCE_TIMEOUT_S = 300       # wall clock per module (a hung socket must not hold the close run)
FEED_CARRY_DAYS = 3          # spec §3: a failed source keeps its last rows this long (= build_ipo.MAX_AGE_DAYS)
# snapshot id when a module cannot even be imported (its SOURCE["id"] is unknown then)
KNOWN_IDS = {"us": "nasdaq", "in": "nse", "hk": "aastocks", "jp": "jpx", "tw": "twse", "kr": "kr38",
             "cn": "eastmoney", "preipo": "preipo"}
KINDS = ("official", "exchange_calendar", "tracker", "market_implied")
_OK, _FAILED = "ok", "failed"


class SourceTimeout(BaseException):
    """Raised inside a module's fetch() when it runs past SOURCE_TIMEOUT_S. A BaseException on
    purpose: the source modules guard optional calls with `except Exception`, which must not
    swallow the one-shot alarm."""


class BudgetHttp(ic.Http):
    """ipo_common.Http that remembers when the request allowance turned a call away (`refused`), so
    "used its whole allowance" and "wanted more than its allowance" are not confused."""
    refused = 0

    def _request(self, method, url, *a, **kw):
        try:
            return super()._request(method, url, *a, **kw)
        except ic.IpoFetchError as e:
            if "request budget" in str(e):
                self.refused += 1
            raise


# --------------------------------------------------------------------------- module discovery
def load_module(key, importer=importlib.import_module):
    """(module, None) or (None, 'why') — never raises; a syntax error is a failed source."""
    try:
        return importer(f"ipo_src_{key}"), None
    except BaseException as e:      # noqa: BLE001 — SyntaxError, ImportError, SystemExit at import
        if isinstance(e, KeyboardInterrupt):
            raise
        return None, f"import ipo_src_{key}: {type(e).__name__}: {e}"


def _descriptor(d) -> dict | None:
    if not isinstance(d, dict) or not d.get("id"):
        return None
    markets = d.get("markets") or []
    if isinstance(markets, str):
        markets = [markets]
    return {"id": str(d["id"]), "name": str(d.get("name") or d["id"]), "url": d.get("url") or None,
            "kind": d.get("kind") if d.get("kind") in KINDS else "tracker",
            "markets": [str(m) for m in markets], "note": d.get("note") or None}


def describe(mod, key) -> list[dict]:
    """Feed descriptors of a module, primary (SOURCE — names the snapshot file) first.

    The lanes name their extra feeds differently (SUB_SOURCES, SOURCES, EXTRA_SOURCES); all are read.
    `umbrella` marks a primary that is only a container for its SUB_SOURCES (the pre-IPO module).
    """
    out, seen = [], set()

    def add(d):
        x = _descriptor(d)
        if x and x["id"] not in seen:
            seen.add(x["id"])
            out.append(x)

    add(getattr(mod, "SOURCE", None))
    for attr in ("SUB_SOURCES", "SOURCES", "EXTRA_SOURCES"):
        v = getattr(mod, attr, None)
        if isinstance(v, (list, tuple)):
            for d in v:
                add(d)
    if not out:
        out.append({"id": KNOWN_IDS.get(key, key), "name": f"ipo_src_{key}", "url": None,
                    "kind": "tracker", "markets": [], "note": None})
    subs = getattr(mod, "SUB_SOURCES", None)
    if isinstance(subs, (list, tuple)) and subs:
        sub_ids = {d.get("id") for d in subs if isinstance(d, dict)}
        out[0]["umbrella"] = out[0]["id"] not in sub_ids
    return out


def _norm_status(s) -> str | None:
    s = str(s).strip().lower() if s is not None else ""
    return s if s in (_OK, _FAILED, "stale") else None


def _short(s, n=220) -> str | None:
    if s is None:
        return None
    if isinstance(s, (list, tuple)):
        s = "; ".join(str(x) for x in s[:4])
    s = " ".join(str(s).split())
    return (s[: n - 1] + "…") if len(s) > n else (s or None)


def feed_health(mod, descs, result, rows, n_entries=None) -> list[dict]:
    """Per-feed status of the fetch that just ran: descriptor + status / rows / run_note / fetched_at.

    Read, in this order, from whatever the module exposes: the return value's own "sources" list
    (pre-IPO module), source_status() (US), LAST_RUN / last_run / STATS keyed by feed id or holding a
    "feeds" dict keyed "<id>_<page>" (India, Hong Kong), and finally the rows themselves — a feed that
    no row cites contributed nothing this run. `n_entries` is the size of a non-row payload (the
    pre-IPO list), whose entries carry no `sources` to count.
    """
    got: dict[str, dict] = {}

    def put(i, status, n=None, note=None, fetched_at=None):
        status = _norm_status(status)
        if i and status and i not in got:
            got[i] = {"status": status, "rows": n if isinstance(n, int) else None,
                      "run_note": _short(note), "fetched_at": fetched_at}

    if isinstance(result, dict) and isinstance(result.get("sources"), list):
        for s in result["sources"]:
            if isinstance(s, dict):
                put(s.get("id"), s.get("status"), s.get("rows"), s.get("error") or s.get("run_note"),
                    s.get("fetched_at"))
    fn = getattr(mod, "source_status", None)
    if callable(fn):
        try:
            for s in fn() or []:
                if isinstance(s, dict):
                    put(s.get("id"), s.get("status"), s.get("rows"), s.get("run_note"), s.get("fetched_at"))
        except Exception:               # noqa: BLE001 — health is advisory
            pass
    for attr in ("LAST_RUN", "last_run", "STATS", "LAST_INFO"):
        run = getattr(mod, attr, None)
        if not isinstance(run, dict):
            continue
        feeds = run.get("feeds") if isinstance(run.get("feeds"), dict) else {}
        for d in descs:
            i = d["id"]
            v = run.get(i)
            if isinstance(v, dict) and v.get("status"):
                put(i, v.get("status"), v.get("rows"), v.get("note") or v.get("error") or v.get("errors"),
                    v.get("fetched_at"))
                continue
            mine = {k: f for k, f in feeds.items()
                    if isinstance(f, dict) and (k == i or str(k).startswith(i + "_"))}
            if mine:
                ok = [k for k, f in mine.items() if f.get("status") == _OK]
                bad = [f"{k}: {f.get('error') or 'failed'}" for k, f in mine.items() if f.get("status") != _OK]
                put(i, _OK if ok else _FAILED, sum(int(f.get("rows") or 0) for f in mine.values()),
                    f"{len(ok)}/{len(mine)} pages" + (" · " + "; ".join(bad) if bad else ""),
                    next((f.get("fetched_at") for f in mine.values() if f.get("fetched_at")), None))
    cites = collections.Counter(s for r in rows if isinstance(r, dict) for s in (r.get("sources") or []))
    delivered = bool(rows) or bool(n_entries)
    out = []
    for n, d in enumerate(descs):
        h = got.get(d["id"])
        if h is None:
            if d.get("umbrella"):           # a container: as healthy as the best feed under it
                any_ok = any(g["status"] == _OK for g in got.values())
                h = {"status": _OK if (any_ok or (delivered and not got)) else _FAILED,
                     "rows": n_entries if n_entries else None, "run_note": None, "fetched_at": None}
            elif cites.get(d["id"]) or (n == 0 and delivered):
                h = {"status": _OK, "rows": n_entries if (n == 0 and n_entries) else None,
                     "run_note": None, "fetched_at": None}
            else:
                h = {"status": _FAILED, "rows": 0, "run_note": "contributed no rows this run", "fetched_at": None}
        if cites.get(d["id"]):
            h["rows"] = cites[d["id"]]          # rows that cite the feed: the number the footer shows
        out.append({**d, **h})
    return out


# --------------------------------------------------------------------------- one source
class _Alarm:
    """signal.alarm wall-clock guard (main thread, POSIX); a no-op anywhere else."""

    def __init__(self, seconds):
        self.seconds = int(seconds or 0)
        self.on = (self.seconds > 0 and hasattr(signal, "SIGALRM")
                   and threading.current_thread() is threading.main_thread())
        self._prev = None

    def _fire(self, signum, frame):
        raise SourceTimeout(f"no result after {self.seconds}s")

    def __enter__(self):
        if self.on:
            self._prev = signal.signal(signal.SIGALRM, self._fire)
            signal.alarm(self.seconds)
        return self

    def __exit__(self, *exc):
        if self.on:
            signal.alarm(0)
            # getsignal() gives None for a handler that was not installed from Python: restore the default
            signal.signal(signal.SIGALRM, self._prev if self._prev is not None else signal.SIG_DFL)
        return False


def _split_result(result):
    """fetch() return value -> (payload kind, entries, error)."""
    if isinstance(result, dict):
        if isinstance(result.get("pre_ipo"), list):
            return "pre_ipo", [x for x in result["pre_ipo"] if isinstance(x, dict)], None
        if isinstance(result.get("rows"), list):
            return "rows", [x for x in result["rows"] if isinstance(x, dict)], None
        return "rows", [], f"fetch() returned a dict without 'pre_ipo' or 'rows' (keys {sorted(result)[:6]})"
    if isinstance(result, (list, tuple)):
        return "rows", [x for x in result if isinstance(x, dict)], None
    return "rows", [], f"fetch() returned {type(result).__name__}, expected a list of rows"


def _raw_newest(ids) -> str | None:
    """fetched_at of the newest raw-cache copy under data/ipo/raw/<id>/ for any of `ids`."""
    best = None
    for i in ids:
        src = ic.RAW_DIR / i
        try:
            days = sorted((d for d in src.iterdir() if d.is_dir()), reverse=True)
        except OSError:
            continue
        for day in days[:2]:
            for meta in day.glob("*.meta.json"):
                try:
                    fa = json.loads(meta.read_text("utf-8")).get("fetched_at")
                except (OSError, ValueError):
                    continue
                if fa and (best is None or str(fa) > best):
                    best = str(fa)
            if best:
                break
    return best


def _name_key(mod, row):
    """(market, normalised name) of a row — the module's own norm_name() when it has one (it knows
    the market's legal suffixes and aliases), else case / punctuation folded. None for a blank name."""
    name = row.get("name")
    key = None
    fn = getattr(mod, "norm_name", None)
    if callable(fn):
        try:
            key = fn(name)
        except Exception:               # noqa: BLE001 — a helper of the module; the fold below serves
            key = None
    if not key:
        key = " ".join(re.sub(r"[\W_]+", " ", str(name or "").casefold()).split())
    return (row.get("market"), key) if key else None


def carry_failed_feeds(mod, prev, entries, feeds, now=None) -> tuple[list[dict], dict]:
    """Spec §3 at feed level: "a failure keeps that source's last snapshot (<= 3 days old)".

    A module with several feeds (US = Nasdaq + NYSE + SEC, India = NSE + InvestorGain, Hong Kong =
    AAStocks + HKEXnews, Korea = 38.co.kr + KIND) still returns rows when one of them is down — and
    without this, every deal only the dead feed knew would vanish from the tab that same night.
    -> (rows of the previous snapshot that cite a feed which failed tonight and that tonight's fetch
    does not have, {feed id: rows kept}). A kept row carries `_seen_at` = the fetch that last really
    saw it, so it ages out FEED_CARRY_DAYS after THAT fetch, however long the feed stays down
    (build_ipo ignores the key). A deal tonight's rows already hold — same id, or same name in the
    same market under a new id — is never duplicated."""
    failed = {f["id"] for f in feeds if f.get("status") == _FAILED and not f.get("umbrella")}
    if not failed or not any(f.get("status") == _OK for f in feeds):
        return [], {}
    if not isinstance(prev, dict) or prev.get("payload") not in (None, "rows"):
        return [], {}
    have_ids = {r.get("id") for r in entries if isinstance(r, dict)}
    have_names = {k for k in (_name_key(mod, r) for r in entries if isinstance(r, dict)) if k}

    def want(r):
        if not any(s in failed for s in (r.get("sources") or [])):
            return False
        key = _name_key(mod, r)
        return not (key and key in have_names)

    kept = ic.stale_rows(prev, have_ids, want, max_age_days=FEED_CARRY_DAYS, now=now)
    per_feed: dict[str, int] = {}
    for r in kept:
        for s in r.get("sources") or []:
            if s in failed:
                per_feed[s] = per_feed.get(s, 0) + 1
    return kept, per_feed


def _stamp(src_id, extra: dict):
    """Add build_ipo's bookkeeping keys to a snapshot that write_snapshot just wrote."""
    path = ic.snapshot_path(src_id)
    try:
        payload = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return
    if isinstance(payload, dict):
        payload.update(extra)
        ic.atomic_write_json(path, payload)


def _read_raw_snapshot(src_id) -> dict:
    try:
        obj = json.loads(ic.snapshot_path(src_id).read_text("utf-8"))
        return obj if isinstance(obj, dict) else {}
    except (OSError, ValueError):
        return {}


def run_source(key, today, *, allowance=None, offline=False, verbose=False,
               importer=importlib.import_module, http_factory=None, timeout_s=SOURCE_TIMEOUT_S) -> dict:
    """Fetch one module and write its snapshot. Never raises (KeyboardInterrupt aside).

    Returns {"module","id","status","rows","error","secs","requests","capped","feeds","payload","written"}.
    """
    t0 = time.monotonic()
    res = {"module": key, "id": KNOWN_IDS.get(key, key), "status": _FAILED, "rows": 0, "error": None,
           "secs": 0.0, "requests": 0, "capped": False, "feeds": [], "payload": "rows", "written": False}
    mod, err = load_module(key, importer)
    descs = describe(mod, key) if mod is not None else [
        {"id": res["id"], "name": f"ipo_src_{key}", "url": None, "kind": "tracker", "markets": [], "note": None}]
    res["id"] = descs[0]["id"]
    prev = _read_raw_snapshot(res["id"])
    http, result, entries = None, None, []
    if mod is None:
        res["error"] = err
    elif not callable(getattr(mod, "fetch", None)):
        res["error"] = f"ipo_src_{key} has no fetch(http, today)"
    else:
        make = http_factory or BudgetHttp
        http = make(min_gap_s=1.5, max_requests=allowance, offline=offline, verbose=verbose)
        try:
            with _Alarm(timeout_s):
                result = mod.fetch(http, today)
            res["payload"], entries, res["error"] = _split_result(result)
            if res["error"] is None and not entries:
                res["error"] = "fetch() returned 0 rows — treated as a failed fetch"
        except KeyboardInterrupt:
            raise
        except BaseException as e:      # noqa: BLE001 — incl. SystemExit from a module and SourceTimeout
            res["error"] = f"{type(e).__name__}: {e}"
    res["requests"] = int(getattr(http, "n_requests", 0) or 0)
    is_rows = res["payload"] == "rows"
    feeds = feed_health(mod, descs, result, entries if is_rows else [], None if is_rows else len(entries))
    if res["error"] is None and feeds and not any(f["status"] == _OK for f in feeds):
        res["error"] = "every feed of the module failed: " + "; ".join(
            f"{f['id']} ({f.get('run_note') or 'failed'})" for f in feeds)
    res["status"] = _OK if res["error"] is None else _FAILED
    res["carried"] = 0
    if res["status"] == _OK and is_rows and not offline:
        # one feed of the module down, the others fine: its rows of the last good fetch stay <= 3 days
        try:
            kept, per_feed = carry_failed_feeds(mod, prev, entries, feeds)
        except Exception as e:          # noqa: BLE001 — the carry is a safety net, never a failure
            kept, per_feed = [], {}
            print(f"  ! ipo fetch {key}: feed carry skipped ({type(e).__name__}: {e})", file=sys.stderr)
        if kept:
            entries = entries + kept
            res["carried"] = len(kept)
            for f in feeds:
                n = per_feed.get(f["id"])
                if n:
                    f["rows"] = n
                    f["run_note"] = _short(f"{f.get('run_note') or 'failed'} · {n} rows kept from the last "
                                           f"good fetch (dropped after {FEED_CARRY_DAYS} days)")
    res["rows"] = len(entries) if res["status"] == _OK else 0
    res["secs"] = round(time.monotonic() - t0, 1)
    if res["status"] == _FAILED:
        for f in feeds:                 # the module did not deliver, so no feed of it did
            if f["status"] == _OK:
                f["status"], f["run_note"] = _FAILED, f.get("run_note") or "module fetch failed"
    res["feeds"] = feeds
    res["error"] = _short(res["error"], 400)
    said = " ".join([res["error"] or ""] + [f.get("run_note") or "" for f in feeds])
    res["capped"] = bool(not offline and (getattr(http, "refused", 0) or "request budget" in said))

    stamp = {"module": key, "payload": res["payload"], "feeds": feeds, "requests": res["requests"],
             "secs": res["secs"], "capped": res["capped"], "offline": bool(offline)}
    if res["status"] == _OK:
        ic.write_snapshot(res["id"], entries, _OK)
        if offline:
            stamp["fetched_at"] = (_raw_newest([d["id"] for d in descs]) or prev.get("fetched_at")
                                   or ic._now_iso())
        elif res["requests"] == 0:
            # a live run that sent nothing: every page came from a raw copy still inside its TTL (a
            # second run the same morning). The rows are as old as that copy, not as old as "now".
            newest = _raw_newest([d["id"] for d in descs])
            if newest:
                stamp["fetched_at"] = newest
        _stamp(res["id"], stamp)
        res["written"] = True
    elif offline and prev.get("rows"):
        pass                            # an offline miss says nothing about the live source: leave it alone
    else:
        ic.write_snapshot(res["id"], [], _FAILED, res["error"])
        if prev.get("rows") and prev.get("payload"):
            stamp["payload"] = prev["payload"]      # the rows that were kept are the previous payload
        _stamp(res["id"], stamp)
        res["written"] = True
    res["kept_rows"] = len(prev.get("rows") or []) if res["status"] == _FAILED else 0
    return res


# --------------------------------------------------------------------------- the run
def allowance_for(key, remaining_keys, used, total=BUDGET_TOTAL) -> int:
    """Requests `key` may make: its reserve plus the slack earlier modules left, never the reserve of
    a module still to run (`remaining_keys` = the ones after `key`)."""
    left = max(0, int(total) - int(used))
    later = sum(RESERVE.get(k, 2) for k in remaining_keys)
    return max(0, min(left, max(RESERVE.get(key, 2), left - later)))


def select(only, importer=importlib.import_module) -> tuple[list[str], list[str]]:
    """--only tokens -> (module keys in run order, unknown tokens). A token is a module key or any
    feed id of a module (nasdaq, nyse, sec -> us; nse, investorgain -> in; ...)."""
    if not only:
        return list(MODULES), []
    want = [t.strip().lower() for t in only.split(",") if t.strip()]
    by_id = {key: key for key in MODULES}
    for key in MODULES:
        by_id.setdefault(KNOWN_IDS[key], key)
    if not all(t in by_id for t in want):           # a feed id (nyse, investorgain, kind...): ask the modules
        for key in MODULES:
            mod, _ = load_module(key, importer)
            if mod is not None:
                for d in describe(mod, key):
                    by_id.setdefault(d["id"].lower(), key)
    keys = {by_id[t] for t in want if t in by_id}
    return [k for k in MODULES if k in keys], [t for t in want if t not in by_id]


def summary_line(r) -> str:
    feeds = ""
    if len(r["feeds"]) > 1:
        feeds = "  feeds: " + ", ".join(
            f"{f['id']} {f['status']}" + (f" {f['rows']}" if f.get("rows") is not None else "")
            for f in r["feeds"] if not f.get("umbrella"))
    tail = ""
    if r["status"] == _FAILED:
        kept = f" (kept {r['kept_rows']} rows of the last snapshot)" if r.get("kept_rows") else ""
        tail = f"  ERROR {r['error']}{kept}"
    cap = " budget-capped" if r["capped"] else ""
    what = "names" if r["payload"] == "pre_ipo" else "rows "
    kept = f" ({r['carried']} kept from a failed feed's last fetch)" if r.get("carried") else ""
    return (f"ipo fetch {r['module']:<7} {r['id']:<10} {r['status']:<6} {r['rows']:>4} {what} "
            f"{r['requests']:>2} req{cap} {r['secs']:>6.1f}s{feeds}{kept}{tail}")


def run(only=None, offline=False, budget=BUDGET_TOTAL, today=None, verbose=False,
        importer=importlib.import_module, http_factory=None, out=print) -> list[dict]:
    today = ic.today_str(today)
    keys, unknown = select(only, importer)
    for t in unknown:
        out(f"ipo fetch: --only token {t!r} matches no module or source id (modules: {', '.join(MODULES)})")
    results, used = [], 0
    fx_live = ic.FX_LIVE
    if offline:
        # "--offline = zero requests" has to hold for the one call that does not go through Http: the
        # Hong Kong and China modules convert a market cap with ipo_common.fx_per_usd, whose live path
        # is a TradingView scanner request. Offline they read the static table.
        ic.FX_LIVE = False
        ic.reset_fx_cache()
    try:
        for n, key in enumerate(keys):
            allow = None if offline else allowance_for(key, keys[n + 1:], used, budget)
            try:
                r = run_source(key, today, allowance=allow, offline=offline, verbose=verbose,
                               importer=importer, http_factory=http_factory)
            except KeyboardInterrupt:
                raise
            except BaseException as e:      # noqa: BLE001 — a bug in this runner must not stop the others
                r = {"module": key, "id": KNOWN_IDS.get(key, key), "status": _FAILED, "rows": 0,
                     "error": f"runner: {type(e).__name__}: {e}", "secs": 0.0, "requests": 0, "capped": False,
                     "feeds": [], "payload": "rows", "written": False, "kept_rows": 0, "carried": 0}
            used += r["requests"]
            results.append(r)
            out(summary_line(r))
    finally:
        if offline:
            ic.FX_LIVE = fx_live
            ic.reset_fx_cache()
    ok = sum(1 for r in results if r["status"] == _OK)
    capped = [r["module"] for r in results if r["capped"]]
    out(f"ipo fetch done {today}: {ok}/{len(results)} sources ok · {used}/{budget} requests"
        + (" (offline: none sent)" if offline else "")
        + (f" · budget-capped: {', '.join(capped)} (optional layers fill in on later runs; --budget N raises it)"
           if capped else ""))
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Fetch every IPO source into data/ipo/<id>.json (always exits 0).")
    ap.add_argument("--only", help="comma-separated module keys and/or source ids, e.g. us,nse,jpx")
    ap.add_argument("--offline", action="store_true", help="serve the newest raw-cache copies; no requests")
    ap.add_argument("--budget", type=int, default=BUDGET_TOTAL, help="request budget for the whole run (default 40)")
    ap.add_argument("--today", help="YYYY-MM-DD (default: today)")
    ap.add_argument("-v", "--verbose", action="store_true")
    try:
        a = ap.parse_args(argv)
        run(only=a.only, offline=a.offline, budget=a.budget, today=a.today, verbose=a.verbose)
    except KeyboardInterrupt:
        print("ipo fetch: interrupted", file=sys.stderr)
    except SystemExit as e:             # argparse: --help exits 0, a bad flag must still not fail the run
        if e.code not in (0, None):
            print("ipo fetch: bad arguments — nothing fetched", file=sys.stderr)
    except Exception as e:              # noqa: BLE001
        print(f"ipo fetch: runner error {type(e).__name__}: {e}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
