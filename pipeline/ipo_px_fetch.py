"""IPO aftermarket bars — every IPO symbol's TradingView daily closes since listing, pulled twice.

    python3 pipeline/ipo_px_fetch.py                   # full: every symbol without stored bars (resumable)
    python3 pipeline/ipo_px_fetch.py --only IN --max 40
    python3 pipeline/ipo_px_fetch.py --recent 5        # nightly: new listings in full + the last bars of the rest
    python3 pipeline/ipo_px_fetch.py --refresh         # weekly: every symbol again in full
    python3 pipeline/ipo_px_fetch.py --status          # progress from the files, no network
    python3 pipeline/ipo_px_fetch.py --overviews 20    # also read ≤20 missing Nasdaq deal overviews (US terms)

Why twice. TradingView's chart websocket serves a symbol's daily bars split-adjusted (`adjustment:"splits"`,
what its charts show) or unadjusted (`adjustment:"none"`, what printed that day; probe 2026-10-20: NASDAQ:NVDA
2024-06-07 closes 1208.88 unadjusted vs 120.888 adjusted). An issue price is on the listing day's share basis,
so the split factor f = adjusted ÷ unadjusted close on the first bar, and every return against the offer uses
offer × f (a 10:1 split since listing → f 0.1; a 1:10 consolidation → f 10; India's 1:1 bonus → f 0.5; a
Chinese 10送4 → f 0.714). Dividends are not adjusted (the "splits" series is split-only).

Benchmarks. The local index of each market from 2020-12-01 (BENCH below; every symbol resolves on TradingView:
SP:SPX, NSE:CNX500 (NSE:NIFTY as the fallback), HSI:HSI, TSE:TOPIX, TWSE:TAIEX, KRX:KOSPI, KRX:KOSDAQ,
SSE:000300, SSE:000688 (STAR 50), SZSE:399006 (ChiNext)). Re-pulled in full on every run (ten short series).

Storage (data/ipo_history/px/)
  sym/<SYMBOL>.json.gz   {"sym","tz","ccy","from","d0","dd","c","a","o1","at"}: d0 = first session date kept
                         (≥ LEAD_DAYS before the listing date: an older company on a recycled symbol is cut off),
                         dd = day gaps to each next bar, c = unadjusted closes, a = split-adjusted closes,
                         o1 = the first bar's unadjusted open. 6 significant figures.
  bench/<KEY>.json.gz    an index series in the same shape (c only).
  _index.json            {"symbols": {sym: {st, from, first, last, n, at, tries, err}}, "bench": {...}, "runs": [...]}
                         st: ok · no_tv (TradingView cannot resolve it) · empty (no bar on or after the listing)
                         · error (socket trouble; asked again next run). Written atomically every
                         CHECKPOINT_EVERY symbols, so an interrupted run loses at most that many.
  fetch.log              the detached full run's log (nohup … >> fetch.log).

Modes. Full (default) pulls every symbol whose index entry is missing, errored, older than its listing date
(a recycled symbol), or no_tv/empty for RETRY_DAYS. --refresh pulls all again. --recent D also tail-pulls the
last max(D, days since the stored last bar) + TAIL_PAD bars of every ok symbol and merges them; when the
overlap's adjusted ÷ unadjusted ratio moved (a split since the last pull) the symbol is pulled again in full.
--max-seconds bounds the run (default 600 s with --recent): new listings first, then the stalest tails.

Protocol: the anonymous chart websocket of pipeline/tv_ws_history.py (_ws_pull: unauthorized_user_token,
heartbeat echo, series_completed terminator) with an adjustment parameter. An anonymous chart session holds
ONE series ("exceed limit of series in the session" otherwise), so each symbol opens two chart sessions on
the same socket (splits + none), waits for both, deletes them and moves to the next symbol; one socket serves
many symbols (≈0.2–1.4 s each). At most MAX_SOCKETS (4) sockets, BUSY_SOCKETS (2) when another TradingView
websocket job is running (ps), series starts ≥ START_GAP_S apart across all sockets, one run at a time (.lock).
Yield: while a scheduled cockpit job runs (pgrep -f SCHEDULED_PATTERN: run_gap / run_close_refresh / run_all /
run_options / run_india_morning — they use TradingView too and publish on schedule) and is not this process's
own ancestor (the nightly wiring), no new symbol starts: sockets close, the pull re-checks every 60 s and resumes
after; PAUSE / RESUME lines in the log, pauses + paused_min in the run record. --no-yield turns it off.
Market data from TradingView only; no usage-billed calls.
"""
from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import gzip
import json
import os
import random
import re
import ssl
import string
import subprocess
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ipo_common as ic  # noqa: E402
import ipo_hist_common as hc  # noqa: E402

WS_URL = "wss://data.tradingview.com/socket.io/websocket?from=chart%2F&type=chart"
ADJS = ("splits", "none")

MAX_SOCKETS = 4
BUSY_SOCKETS = 2
START_GAP_S = 0.2
SESSION_TIMEOUT_S = 30
RECV_TIMEOUT_S = 12
RETRIES = 2
CHECKPOINT_EVERY = 40
RETRY_DAYS = 14
LEAD_DAYS = 0                    # bars kept from the listing date on: TradingView often starts a series BEFORE it
                                 # (a placeholder bar at the offer price, Taiwan's emerging board, KONEX before a
                                 # KOSDAQ move, an uplisting) and day 1 is the first session ON or after list_date
SAME_FROM_DAYS = 10
TAIL_PAD = 5
SPLIT_TOL = 0.002
SUSPECT_BAND = (0.45, 2.2)       # scanner last ÷ stored last adjusted close outside this = a split since? pull in full
MAX_BARS = 5000
RECENT_MAX_SECONDS = 600
BENCH_MAX_SECONDS = 90           # a bounded run gives the ten index series at most this long (outage / yield pause)
FRESH_HOURS = 6
BENCH_FROM = "2020-12-01"
SIG = 6

# key -> (TradingView symbol, label, fallback symbols)
BENCH = {
    "US": ("SP:SPX", "S&P 500", ()),
    "IN": ("NSE:CNX500", "Nifty 500", ("NSE:NIFTY",)),
    "HK": ("HSI:HSI", "Hang Seng", ("TVC:HSI",)),
    "JP": ("TSE:TOPIX", "TOPIX", ()),
    "TW": ("TWSE:TAIEX", "TAIEX", ()),
    "KR": ("KRX:KOSPI", "KOSPI", ()),
    "KOSDAQ": ("KRX:KOSDAQ", "KOSDAQ", ()),
    "CN": ("SSE:000300", "CSI 300", ()),
    "STAR": ("SSE:000688", "STAR 50", ()),
    "CHINEXT": ("SZSE:399006", "ChiNext", ()),
}
EXCHANGE_TZ = {"NASDAQ": "America/New_York", "NYSE": "America/New_York", "AMEX": "America/New_York",
               "SP": "America/New_York", "NSE": "Asia/Kolkata", "BSE": "Asia/Kolkata", "HKEX": "Asia/Hong_Kong",
               "HSI": "Asia/Hong_Kong", "TSE": "Asia/Tokyo", "TWSE": "Asia/Taipei", "TPEX": "Asia/Taipei",
               "KRX": "Asia/Seoul", "SSE": "Asia/Shanghai", "SZSE": "Asia/Shanghai"}
OTHER_WS_JOBS = ("tv_ws_history.py", "fetch_commodities.py", "build_ipo_history.py --bars-only")
# Yield (coordinator rule 2026-10-20): the scheduled cockpit jobs use TradingView too and publish on schedule —
# while one runs (and is not this process's own parent, as in the nightly wiring) no new symbol starts: the
# sockets close, the pull re-checks every YIELD_SLEEP_S and resumes when it is gone; the pause is logged.
SCHEDULED_PATTERN = "run_gap.sh|run_close_refresh.sh|run_all.sh|run_options.sh|run_india_morning.sh"
YIELD_CHECK_S = 15
YIELD_SLEEP_S = 60

PX_DIR = hc.HIST_DIR / "px"
HIST_JSON = hc.OUT_PATH


def set_px_dir(path, hist_json=None):
    """Point the store elsewhere (tests)."""
    global PX_DIR, HIST_JSON
    PX_DIR = Path(path)
    if hist_json is not None:
        HIST_JSON = Path(hist_json)


def sym_dir() -> Path:
    return PX_DIR / "sym"


def bench_dir() -> Path:
    return PX_DIR / "bench"


def index_path() -> Path:
    return PX_DIR / "_index.json"


def lock_path() -> Path:
    return PX_DIR / ".lock"


def now_iso() -> str:
    return hc.now_iso()


def _today() -> str:
    return hc.today()


def _sig(v, n=SIG):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    return float(f"{f:.{n}g}")


# --------------------------------------------------------------------------- series store (pure)
def encode_series(bars, sym, meta=None) -> dict:
    """bars: {date_iso: (open_raw, close_raw, close_adj)} -> the compact stored record."""
    days = sorted(d for d, v in bars.items() if v and v[1])
    rec = {"sym": sym}
    rec.update({k: v for k, v in (meta or {}).items() if v is not None})
    if not days:
        rec.update(d0=None, dd=[], c=[], a=[], o1=None)
        return rec
    base = dt.date.fromisoformat(days[0])
    prev = base
    dd = []
    for d in days[1:]:
        cur = dt.date.fromisoformat(d)
        dd.append((cur - prev).days)
        prev = cur
    rec["d0"] = days[0]
    rec["dd"] = dd
    rec["c"] = [_sig(bars[d][1]) for d in days]
    if any(len(bars[d]) > 2 and bars[d][2] is not None for d in days):
        rec["a"] = [_sig(bars[d][2]) if len(bars[d]) > 2 and bars[d][2] is not None else None for d in days]
    rec["o1"] = _sig(bars[days[0]][0])
    return rec


def decode_series(rec) -> tuple[list[str], list, list, float | None]:
    """(dates, raw closes, adjusted closes (raw when the record has none), first raw open)."""
    if not rec or not rec.get("d0"):
        return [], [], [], None
    cur = dt.date.fromisoformat(rec["d0"])
    dates = [cur.isoformat()]
    for g in rec.get("dd") or []:
        cur = cur + dt.timedelta(days=int(g))
        dates.append(cur.isoformat())
    c = list(rec.get("c") or [])
    a = list(rec.get("a") or c)
    n = min(len(dates), len(c), len(a))
    return dates[:n], c[:n], a[:n], rec.get("o1")


def bars_of(rec) -> dict:
    dates, c, a, o1 = decode_series(rec)
    out = {}
    for i, d in enumerate(dates):
        out[d] = (o1 if i == 0 else None, c[i], a[i])
    return out


def _safe(sym) -> str:
    return ic._safe_name(str(sym).replace(":", "__"))


def series_path(sym) -> Path:
    return sym_dir() / f"{_safe(sym)}.json.gz"


def bench_path(key) -> Path:
    return bench_dir() / f"{_safe(key)}.json.gz"


def write_gz_json(path, obj) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with gzip.open(tmp, "wt", encoding="utf-8") as fh:
            json.dump(obj, fh, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return path


def read_gz_json(path):
    try:
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError, EOFError):
        return None


def read_series(sym):
    return read_gz_json(series_path(sym))


def read_bench(key):
    return read_gz_json(bench_path(key))


def load_index() -> dict:
    d = ic._read_json(index_path())
    if not isinstance(d, dict) or not isinstance(d.get("symbols"), dict):
        d = {"version": 1, "symbols": {}, "bench": {}, "runs": []}
    d.setdefault("bench", {})
    d.setdefault("runs", [])
    return d


def save_index(idx) -> None:
    idx["saved_at"] = now_iso()
    idx["runs"] = (idx.get("runs") or [])[-20:]
    ic.atomic_write_json(index_path(), idx)


def cut_from(bars: dict, list_date) -> dict:
    """Bars from LEAD_DAYS before the listing date on (pre-listing bars and an older company on a recycled
    symbol are dropped)."""
    if not list_date:
        return dict(bars)
    lo = (dt.date.fromisoformat(list_date) - dt.timedelta(days=LEAD_DAYS)).isoformat()
    return {d: v for d, v in bars.items() if d >= lo}


def merge_tail(stored: dict, tail: dict, tol=SPLIT_TOL) -> tuple[dict | None, str]:
    """Tail bars into stored bars ({date: (o, c_raw, c_adj)}). (merged, "ok") — or (None, why) when the
    symbol must be pulled again in full: no overlapping session, or the overlap's adjusted ÷ unadjusted
    ratio moved by more than tol (a split, consolidation or bonus issue since the stored pull)."""
    if not tail:
        return dict(stored), "no tail bars"
    overlap = sorted(set(stored) & set(tail))
    if not overlap:
        return None, "no overlap"
    for d in overlap:
        s, t = stored[d], tail[d]
        if not (s[1] and s[2] and t[1] and t[2]):
            continue
        rs, rt = s[2] / s[1], t[2] / t[1]
        if abs(rt / rs - 1.0) > tol:
            return None, f"split since the stored pull ({d}: {rs:.4g} → {rt:.4g})"
    merged = dict(stored)
    first = min(stored)
    for d, v in tail.items():
        if d < first:
            continue
        o = merged[d][0] if d in merged else None
        merged[d] = (o, v[1], v[2])
    return merged, "ok"


# --------------------------------------------------------------------------- planning (pure)
def wanted_symbols(rows, only=None) -> dict:
    """{tv_symbol: {"from": earliest list date, "cc", "id"}} for rows TradingView prices."""
    only = {c.strip().upper() for c in (only or []) if c.strip()}
    out: dict[str, dict] = {}
    for r in rows:
        s, day = r.get("tv_symbol"), r.get("list_date")
        if not s or not day or r.get("trading") is False:
            continue
        if only and str(r.get("cc") or "").upper() not in only:
            continue
        e = out.get(s)
        if e is None or day < e["from"]:
            out[s] = {"from": day, "cc": r.get("cc"), "id": r.get("id"), "last": r.get("last"),
                      "last_asof": r.get("last_asof")}
    return out


def suspect_split(w, e) -> bool:
    """The scanner's latest close (newer than the stored bars) is a split-sized jump from the stored last
    adjusted close: pull in full rather than tail (a tail merge would also catch it, one night later)."""
    try:
        last, lc = float(w.get("last") or 0), float(e.get("lc") or 0)
    except (TypeError, ValueError):
        return False
    if not (last > 0 and lc > 0) or not w.get("last_asof") or str(w["last_asof"]) <= str(e.get("last") or ""):
        return False
    q = last / lc
    return not (SUSPECT_BAND[0] <= q <= SUSPECT_BAND[1])


def _age_days(at, today) -> float:
    try:
        return (dt.date.fromisoformat(today) - dt.date.fromisoformat(str(at)[:10])).days
    except (TypeError, ValueError):
        return 1e9


def _age_hours(at, now=None) -> float:
    try:
        t = dt.datetime.fromisoformat(str(at))
    except (TypeError, ValueError):
        return 1e9
    now = now or dt.datetime.now(t.tzinfo)
    return (now - t).total_seconds() / 3600.0


def needs_full(entry, list_date, today) -> bool:
    if not entry:
        return True
    st = entry.get("st")
    if st == "error" or st == "resplit":
        return True
    if st in ("no_tv", "empty"):
        return _age_days(entry.get("at"), today) >= RETRY_DAYS
    frm = entry.get("from")
    if frm and list_date and abs(hc._days_apart(frm, list_date)) > SAME_FROM_DAYS:
        return True
    if st == "ok" and entry.get("first") and list_date and str(entry["first"]) < str(list_date):
        return True                                       # stored with pre-listing bars (before LEAD_DAYS = 0)
    return st != "ok"


def full_bars(list_date, today) -> int:
    start = (dt.date.fromisoformat(list_date) - dt.timedelta(days=LEAD_DAYS + 3)).isoformat()
    n = (hc.weekdays_apart(start, today) or 0) + 30
    return int(max(40, min(MAX_BARS, n)))


def tail_bars(entry, today, recent) -> int:
    last = entry.get("last") or today
    n = max(int(recent or 0), hc.weekdays_apart(last, today) or 0) + TAIL_PAD
    return int(max(5, min(MAX_BARS, n)))


def plan(want: dict, idx: dict, mode="full", recent=0, max_n=None, today=None, now=None) -> list[dict]:
    """Jobs [{sym, kind: full|tail, n_bars, from, cc}] in priority order: full pulls newest listing first,
    then tails stalest first (oldest stored last bar)."""
    today = today or _today()
    syms = idx.get("symbols") or {}
    fulls, tails = [], []
    for s, w in want.items():
        e = syms.get(s)
        if mode == "refresh" or needs_full(e, w["from"], today) or (mode == "recent" and e and suspect_split(w, e)):
            fulls.append({"sym": s, "kind": "full", "n_bars": full_bars(w["from"], today), "from": w["from"],
                          "cc": w.get("cc")})
        elif mode == "recent" and e and e.get("st") == "ok":
            if _age_hours(e.get("at"), now) < FRESH_HOURS:
                continue
            tails.append({"sym": s, "kind": "tail", "n_bars": tail_bars(e, today, recent), "from": w["from"],
                          "cc": w.get("cc"), "_last": e.get("last") or ""})
    fulls.sort(key=lambda j: j["from"], reverse=True)
    tails.sort(key=lambda j: j["_last"])
    for j in tails:
        j.pop("_last", None)
    jobs = fulls + tails
    if max_n is not None:
        jobs = jobs[:max_n]
    return jobs


# --------------------------------------------------------------------------- applying results (pure-ish)
def apply_result(job, res, idx, at=None) -> str:
    """Store one pull result; returns the symbol's new state. res = {"st", "bars": {adj: {date: (o, c)}},
    "tz", "ccy", "err"}. A tail whose merge fails turns into st "resplit" (pulled in full next)."""
    at = at or now_iso()
    sym = job["sym"]
    syms = idx.setdefault("symbols", {})
    prev = syms.get(sym) or {}
    st = res.get("st") or "error"
    entry = {"st": st, "from": job.get("from"), "at": at, "cc": job.get("cc")}
    if st != "ok":
        entry["tries"] = int(prev.get("tries", 0)) + 1
        entry["err"] = str(res.get("err") or "")[:160] or None
        if job.get("kind") == "tail" and st == "error" and prev.get("st") == "ok":
            syms[sym] = dict(prev, tail_err=entry["err"])          # keep the stored series, retry next run
            return "error"
        syms[sym] = entry
        return st
    raw = (res.get("bars") or {}).get("none") or {}
    adj = (res.get("bars") or {}).get("splits") or {}
    bars = {}
    for d, (o, c) in raw.items():
        a = adj.get(d)
        if c and a and a[1]:
            bars[d] = (o, c, a[1])
    meta = {"tz": res.get("tz"), "ccy": res.get("ccy"), "from": job.get("from")}
    if job.get("kind") == "tail":
        stored = bars_of(read_series(sym))
        merged, why = merge_tail(stored, bars)
        if merged is None:
            entry.update(st="resplit", err=why, tries=0)
            syms[sym] = dict(prev, **entry)
            return "resplit"
        bars = merged
        meta["tz"] = meta["tz"] or prev.get("tz")
    bars = cut_from(bars, job.get("from"))
    if not bars:
        entry.update(st="empty", tries=int(prev.get("tries", 0)) + 1,
                     err=f"no bar on or after {job.get('from')}" if (raw or adj) else "no bars")
        syms[sym] = entry
        return "empty"
    rec = encode_series(bars, sym, dict(meta, at=at))
    write_gz_json(series_path(sym), rec)
    days = sorted(bars)
    entry.update(first=days[0], last=days[-1], n=len(days), tz=meta["tz"], tries=0, lc=_sig(bars[days[-1]][2]))
    syms[sym] = entry
    return "ok"


def apply_bench(key, sym, label, res, idx, at=None) -> str:
    at = at or now_iso()
    st = res.get("st") or "error"
    b = idx.setdefault("bench", {})
    if st != "ok":
        prev = b.get(key) or {}
        b[key] = dict(prev, err=str(res.get("err") or "")[:160], tried=at,
                      st=prev.get("st") if prev.get("st") == "ok" else st)
        return st
    raw = (res.get("bars") or {}).get("splits") or (res.get("bars") or {}).get("none") or {}
    bars = {d: (o, c) for d, (o, c) in raw.items() if d >= BENCH_FROM and c}
    if not bars:
        b[key] = {"st": "empty", "symbol": sym, "label": label, "tried": at}
        return "empty"
    rec = encode_series(bars, sym, {"label": label, "tz": res.get("tz"), "at": at, "key": key})
    write_gz_json(bench_path(key), rec)
    days = sorted(bars)
    b[key] = {"st": "ok", "symbol": sym, "label": label, "first": days[0], "last": days[-1], "n": len(days),
              "last_close": _sig(bars[days[-1]][1]), "at": at}
    return "ok"


# --------------------------------------------------------------------------- websocket (network)
def _enc(func, params) -> str:
    m = json.dumps({"m": func, "p": params}, separators=(",", ":"))
    return f"~m~{len(m)}~m~{m}"


def _rid(prefix) -> str:
    return prefix + "".join(random.choices(string.ascii_lowercase + string.digits, k=12))


_SPLIT_RE = re.compile(r"~m~\d+~m~")


def _ssl_ctx():
    import certifi
    return ssl.create_default_context(cafile=certifi.where())


def _bar_date(ts, tz) -> str:
    try:
        zi = ZoneInfo(tz) if tz else dt.timezone.utc
    except Exception:                                    # noqa: BLE001 — an unknown zone name
        zi = dt.timezone.utc
    return dt.datetime.fromtimestamp(float(ts), zi).date().isoformat()


async def _connect(ctx):
    import websockets
    ws = await websockets.connect(WS_URL, ssl=ctx, origin="https://www.tradingview.com", max_size=2 ** 24,
                                  open_timeout=20, close_timeout=5)
    await ws.send(_enc("set_auth_token", ["unauthorized_user_token"]))
    return ws


async def _close(ws):
    if ws is None:
        return
    try:
        await ws.close()
    except Exception:                                    # noqa: BLE001
        pass


async def _pull_symbol(ws, sym, n_bars, adjs=ADJS) -> dict:
    """Both adjustments of one symbol over an open socket -> {"st", "bars": {adj: {date: (o, c)}}, "tz",
    "ccy", "err"}."""
    sess = {}
    for a in adjs:
        cs = _rid("cs_")
        sess[cs] = a
        await ws.send(_enc("chart_create_session", [cs, ""]))
        await ws.send(_enc("resolve_symbol", [cs, "sds_sym_1", "=" + json.dumps(
            {"adjustment": a, "symbol": sym}, separators=(",", ":"))]))
        await ws.send(_enc("create_series", [cs, "sds_1", "s1", "sds_sym_1", "1D", int(n_bars), ""]))
    raw = {a: {} for a in adjs}
    done, errs, meta = set(), [], {}
    try:
        while len(done) < len(sess):
            msg = await asyncio.wait_for(ws.recv(), timeout=RECV_TIMEOUT_S)
            frame = msg if isinstance(msg, str) else msg.decode("utf-8", "replace")
            for pkt in _SPLIT_RE.split(frame):
                if not pkt:
                    continue
                if pkt.startswith("~h~"):
                    await ws.send(f"~m~{len(pkt)}~m~{pkt}")
                    continue
                try:
                    d = json.loads(pkt)
                except ValueError:
                    continue
                t, p = d.get("m"), d.get("p") or []
                if not p or p[0] not in sess:
                    continue
                a = sess[p[0]]
                if t in ("timescale_update", "du"):
                    blk = p[1].get("sds_1") if len(p) > 1 and isinstance(p[1], dict) else None
                    for bar in (blk or {}).get("s", []) if isinstance(blk, dict) else []:
                        v = bar.get("v") or []
                        if len(v) >= 5:
                            raw[a][v[0]] = (v[1], v[4])
                elif t == "symbol_resolved" and len(p) > 2 and isinstance(p[2], dict):
                    meta.setdefault("tz", p[2].get("timezone"))
                    meta.setdefault("ccy", p[2].get("currency_code"))
                    meta.setdefault("pro", p[2].get("pro_name"))
                elif t == "series_completed":
                    done.add(p[0])
                elif t in ("symbol_error", "series_error"):
                    errs.append(f"{t} {str(p[1:])[:100]}")
                    done.add(p[0])
                elif t in ("critical_error", "protocol_error"):
                    errs.append(f"{t} {str(p[1:])[:100]}")
                    done.add(p[0])
    finally:
        for cs in sess:
            try:
                await ws.send(_enc("chart_delete_session", [cs]))
            except Exception:                            # noqa: BLE001
                pass
    tz = meta.get("tz") or EXCHANGE_TZ.get(sym.split(":", 1)[0])
    bars = {a: {_bar_date(ts, tz): v for ts, v in raw[a].items()} for a in adjs}
    if errs and not any(bars.values()):
        resolve = any("resolve" in e or "symbol_error" in e or "invalid" in e for e in errs)
        crit = any(e.startswith(("critical_error", "protocol_error")) for e in errs)
        return {"st": "error" if (crit or not resolve) else "no_tv", "err": "; ".join(errs)[:160]}
    if not all(bars.values()):
        if any(bars.values()):
            return {"st": "error", "err": "one adjustment came back empty"}
        return {"st": "empty", "err": "resolved, no bars", "tz": tz, "ccy": meta.get("ccy")}
    return {"st": "ok", "bars": bars, "tz": tz, "ccy": meta.get("ccy"), "pro": meta.get("pro")}


class _StartGap:
    """Series starts ≥ gap seconds apart across every socket."""

    def __init__(self, gap):
        self.gap = gap
        self.lock = asyncio.Lock()
        self.next = 0.0

    async def wait(self):
        async with self.lock:
            now = asyncio.get_running_loop().time()
            start = max(now, self.next)
            self.next = start + self.gap
            delay = start - now
        if delay > 0:
            await asyncio.sleep(delay)


async def _yield_monitor(go, probe, log, stats, every=None, sleep_s=None):
    """Clears `go` while probe() reports a scheduled job, sets it again when none is left (logged)."""
    every = YIELD_CHECK_S if every is None else every
    sleep_s = YIELD_SLEEP_S if sleep_s is None else sleep_s
    while True:
        running = await asyncio.to_thread(probe)
        if running:
            go.clear()
            t0 = time.monotonic()
            stats["pauses"] = stats.get("pauses", 0) + 1
            log(f"  [{dt.datetime.now():%H:%M:%S}] PAUSE — scheduled job running: {running[0]} "
                f"(sockets closed, re-check every {sleep_s:.0f} s)")
            while running:
                await asyncio.sleep(sleep_s)
                running = await asyncio.to_thread(probe)
            waited = time.monotonic() - t0
            stats["paused_s"] = stats.get("paused_s", 0.0) + waited
            log(f"  [{dt.datetime.now():%H:%M:%S}] RESUME after {waited / 60:.1f} min")
            go.set()
        await asyncio.sleep(every)


async def _ws_pull_many(jobs, sockets, on_result, deadline=None, adjs_of=None, probe=None, log=print,
                        stats=None):
    """Pull jobs over `sockets` sockets; on_result(job, res) as each finishes. Jobs not started before the
    deadline (time.monotonic()) are left alone. probe() -> [running scheduled jobs] pauses the pull."""
    import websockets
    ctx = _ssl_ctx()
    queue: asyncio.Queue = asyncio.Queue()
    for j in jobs:
        queue.put_nowait(j)
    gap = _StartGap(START_GAP_S)
    go = asyncio.Event()
    go.set()
    stats = stats if stats is not None else {}
    if probe is not None and probe():
        go.clear()
    mon = asyncio.create_task(_yield_monitor(go, probe, log, stats)) if probe is not None else None

    async def worker():
        ws = None
        try:
            while True:
                if not go.is_set():                      # a scheduled job runs: free the socket, wait
                    await _close(ws)
                    ws = None
                    try:
                        if deadline is None:
                            await go.wait()
                        else:
                            await asyncio.wait_for(go.wait(), timeout=max(0.0, deadline - time.monotonic()))
                    except asyncio.TimeoutError:
                        return
                if deadline is not None and time.monotonic() > deadline:
                    return
                try:
                    job = queue.get_nowait()
                except asyncio.QueueEmpty:
                    return
                adjs = adjs_of(job) if adjs_of else ADJS
                res = {"st": "error", "err": "not tried"}
                for _attempt in range(RETRIES + 1):
                    try:
                        if ws is None:
                            ws = await _connect(ctx)
                        await gap.wait()
                        res = await asyncio.wait_for(_pull_symbol(ws, job["sym"], job["n_bars"], adjs),
                                                     timeout=SESSION_TIMEOUT_S)
                    except (asyncio.TimeoutError, websockets.exceptions.WebSocketException, OSError) as e:
                        res = {"st": "error", "err": f"{type(e).__name__}: {e}"[:160]}
                        await _close(ws)
                        ws = None
                    except Exception as e:               # noqa: BLE001 — never kill the worker
                        res = {"st": "error", "err": f"{type(e).__name__}: {e}"[:160]}
                        await _close(ws)
                        ws = None
                    if res.get("st") != "error":
                        break
                    if "critical_error" in str(res.get("err")):
                        await _close(ws)
                        ws = None
                try:
                    on_result(job, res)
                except Exception as e:                   # noqa: BLE001
                    print(f"  WARN storing {job['sym']} failed: {type(e).__name__}: {e}", flush=True)
        finally:
            await _close(ws)

    n = max(1, min(int(sockets), len(jobs)))
    try:
        await asyncio.gather(*(worker() for _ in range(n)))
    finally:
        if mon is not None:
            mon.cancel()
            try:
                await mon
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                pass


def default_pull(jobs, sockets, on_result, deadline=None, adjs_of=None, probe=None, log=print, stats=None):
    asyncio.run(_ws_pull_many(jobs, sockets, on_result, deadline=deadline, adjs_of=adjs_of, probe=probe,
                              log=log, stats=stats))


# --------------------------------------------------------------------------- statements outside the universe
# P/S at IPO needs the revenue of the fiscal year before listing; web/data/fin/ (fetch_financials) covers only the
# cockpit universe (2,504 of the IPO rows). The same anonymous TradingView scanner fields for every OTHER IPO
# symbol go to px/fin_extra.json in the fin-shard record shape (cur, fy, fye, yl, y.rev, t.rev). Per-market
# endpoints (not global: there fundamental_currency_code reads USD while the _h arrays stay in the reporting
# currency). ~14 calls; refreshed when older than FIN_MAX_AGE_DAYS (the nightly --recent run does it weekly).
FIN_COLS = ["total_revenue_fy_h", "fiscal_period_fy_h", "fiscal_period_end_fy", "fiscal_period_fy",
            "total_revenue_ttm_h", "total_revenue_ttm", "fundamental_currency_code", "currency"]
FIN_SLUG = {"US": "america", "IN": "india", "HK": "hongkong", "JP": "japan", "TW": "taiwan", "KR": "korea",
            "CN": "china"}
FIN_CHUNK = 300
FIN_NY = 8
FIN_MAX_AGE_DAYS = 7
FIN_GAP_S = 1.0


def fin_path() -> Path:
    return PX_DIR / "fin_extra.json"


def _num(v):
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if f == f and f not in (float("inf"), float("-inf")) else None


def fin_record(d) -> dict | None:
    """One scanner row -> {cur, lc, fy, fye, yl, y: {rev}, t: {rev}} (the fin-shard shape), None without revenue."""
    if not isinstance(d, dict):
        return None
    y = [_num(x) for x in (d.get("total_revenue_fy_h") or [])[:FIN_NY]]
    yl = [int(x) for x in (d.get("fiscal_period_fy_h") or [])[:FIN_NY] if _num(x) is not None]
    while y and y[-1] is None:
        y.pop()
    t = [_num(x) for x in (d.get("total_revenue_ttm_h") or [])[:1]]
    if not (t and t[0] is not None) and _num(d.get("total_revenue_ttm")) is not None:
        t = [_num(d.get("total_revenue_ttm"))]
    if not any(v is not None for v in y) and not (t and t[0] is not None):
        return None
    fye = None
    if _num(d.get("fiscal_period_end_fy")):
        try:
            fye = dt.datetime.fromtimestamp(int(d["fiscal_period_end_fy"]), dt.timezone.utc).strftime("%Y-%m-%d")
        except (OverflowError, OSError, ValueError):
            fye = None
    fy = d.get("fiscal_period_fy")
    try:
        fy = int(fy) if fy not in (None, "") else None
    except (TypeError, ValueError):
        fy = None
    rec = {"cur": d.get("fundamental_currency_code") or d.get("currency"), "lc": d.get("currency"), "fy": fy,
           "fye": fye, "yl": yl[:len(y)], "y": {"rev": y}, "t": {"rev": t if t and t[0] is not None else []}}
    return rec


def _scan_market(cc, tickers):
    import tv_source
    return tv_source.scan(tickers, columns=FIN_COLS, url=f"https://scanner.tradingview.com/{FIN_SLUG[cc]}/scan")


def fetch_fin_extra(rows, sym_by_tv=None, scan=None, log=print, today=None, force=False, sleep=time.sleep) -> dict:
    """Statement fields for IPO symbols outside the cockpit universe -> px/fin_extra.json (atomic)."""
    today = today or _today()
    prev = ic._read_json(fin_path()) or {}
    if not force and prev.get("as_of") and _age_days(prev["as_of"], today) < FIN_MAX_AGE_DAYS:
        return {"skipped": f"fresh ({prev.get('as_of')})", "n": prev.get("n")}
    if sym_by_tv is None:
        try:
            import fetch_fundamentals as ff
            sym_by_tv = ff.joins()[0]
        except (Exception, SystemExit) as e:                            # noqa: BLE001
            log(f"  WARN fin: symbol joins unavailable ({type(e).__name__}: {e}) — every IPO symbol asked")
            sym_by_tv = {}
    by_cc: dict[str, set] = {}
    for r in rows:
        s = r.get("tv_symbol")
        if s and r.get("trading") is not False and s not in sym_by_tv and r.get("cc") in FIN_SLUG:
            by_cc.setdefault(r["cc"], set()).add(s)
    scan = scan or _scan_market
    recs = dict((prev.get("symbols") or {}))
    info = {"wanted": sum(len(v) for v in by_cc.values()), "calls": 0, "failed": 0, "got": 0}
    for cc, syms in sorted(by_cc.items()):
        syms = sorted(syms)
        for i in range(0, len(syms), FIN_CHUNK):
            chunk = syms[i:i + FIN_CHUNK]
            try:
                res = scan(cc, chunk)
                info["calls"] += 1
            except Exception as e:                        # noqa: BLE001 — a failed chunk keeps last week's records
                info["failed"] += 1
                log(f"  WARN fin {cc} chunk {i // FIN_CHUNK + 1}: {type(e).__name__}: {e}"[:200])
                continue
            for s_, d in (res or {}).items():
                rec = fin_record(d)
                if rec:
                    recs[s_] = rec
                    info["got"] += 1
            sleep(FIN_GAP_S)
    if info["calls"]:
        ic.atomic_write_json(fin_path(), {"as_of": today, "fetched_at": now_iso(), "source":
                                          "TradingView scanner (per-market endpoints), statement history arrays",
                                          "n": len(recs), "symbols": recs})
    info["n"] = len(recs)
    return info


# --------------------------------------------------------------------------- process hygiene
def other_ws_jobs(ps_text=None) -> list[str]:
    """Command lines of other TradingView websocket jobs running now (ps)."""
    if ps_text is None:
        try:
            ps_text = subprocess.run(["ps", "-eo", "pid,command"], capture_output=True, text=True,
                                     timeout=10).stdout
        except Exception:                                # noqa: BLE001
            return []
    me = str(os.getpid())
    out = []
    for line in ps_text.splitlines():
        line = line.strip()
        if not line or line.split(" ", 1)[0] == me or "grep" in line:
            continue
        if any(j in line for j in OTHER_WS_JOBS):
            out.append(line[:160])
    return out


def ancestors(pid=None, ps_text=None) -> set[int]:
    """This process and its parents (pid ← ppid chain from one `ps -eo pid=,ppid=`)."""
    pid = int(pid or os.getpid())
    if ps_text is None:
        try:
            ps_text = subprocess.run(["ps", "-eo", "pid=,ppid="], capture_output=True, text=True, timeout=10).stdout
        except Exception:                                # noqa: BLE001
            return {pid}
    parent = {}
    for line in ps_text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            parent[int(parts[0])] = int(parts[1])
    out, cur = set(), pid
    while cur and cur not in out:
        out.add(cur)
        cur = parent.get(cur, 0)
    return out


def scheduled_running(pgrep_text=None, anc=None) -> list[str]:
    """`pgrep -fl SCHEDULED_PATTERN` minus this process's own ancestors → ["pid command", …]."""
    if pgrep_text is None:
        try:
            pgrep_text = subprocess.run(["pgrep", "-fl", SCHEDULED_PATTERN], capture_output=True, text=True,
                                        timeout=10).stdout
        except Exception:                                # noqa: BLE001 — no pgrep: never block the pull
            return []
    anc = ancestors() if anc is None else anc
    out = []
    for line in pgrep_text.splitlines():
        pid, _, cmd = line.strip().partition(" ")
        if not pid.isdigit() or int(pid) in anc:
            continue
        out.append(f"{pid} {cmd}"[:120])
    return out


def _pid_alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except PermissionError:                              # alive, owned by someone else
        return True
    except (OSError, ValueError, TypeError):
        return False


def take_lock() -> tuple[bool, str]:
    p = lock_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    d = ic._read_json(p) if p.exists() else None
    if isinstance(d, dict) and d.get("pid") and int(d["pid"]) != os.getpid() and _pid_alive(d["pid"]):
        return False, f"pid {d['pid']} since {d.get('started')}"
    ic.atomic_write_json(p, {"pid": os.getpid(), "started": now_iso(), "argv": sys.argv[1:]})
    return True, ""


def release_lock() -> None:
    p = lock_path()
    d = ic._read_json(p) if p.exists() else None
    if isinstance(d, dict) and d.get("pid") == os.getpid():
        try:
            p.unlink()
        except OSError:
            pass


# --------------------------------------------------------------------------- run
def load_rows(path=None) -> list[dict]:
    return hc.rows_from_columnar(ic._read_json(path or HIST_JSON) or {})


def run(rows, mode="full", only=None, max_n=None, recent=0, max_seconds=None, sockets=None, pull=None,
        bench=True, log=print, today=None, probe=None) -> dict:
    """One fetch run. pull(jobs, sockets, on_result, deadline, adjs_of) is injectable (tests); probe() lists
    the scheduled jobs the pull yields to (None = never yield)."""
    ystats: dict = {}
    if pull is None:
        def pull(jobs, sk, cb, dl, ad):
            default_pull(jobs, sk, cb, dl, ad, probe=probe, log=log, stats=ystats)
    today = today or _today()
    idx = load_index()
    want = wanted_symbols(rows, only)
    jobs = plan(want, idx, mode=mode, recent=recent, max_n=max_n, today=today)
    t0 = time.monotonic()
    deadline = t0 + max_seconds if max_seconds else None
    info = {"mode": mode, "started": now_iso(), "wanted": len(want), "jobs": len(jobs),
            "full": sum(1 for j in jobs if j["kind"] == "full"), "tail": sum(1 for j in jobs if j["kind"] == "tail"),
            "ok": 0, "no_tv": 0, "empty": 0, "error": 0, "resplit": 0, "sockets": sockets}
    done = {"n": 0}

    def on_result(job, res):
        st = apply_result(job, res, idx)
        info[st] = info.get(st, 0) + 1
        done["n"] += 1
        if done["n"] % CHECKPOINT_EVERY == 0 or done["n"] == len(jobs):
            save_index(idx)
            el = time.monotonic() - t0
            rate = done["n"] / el if el > 0 else 0.0
            eta = (len(jobs) - done["n"]) / rate / 60.0 if rate > 0 else 0.0
            log(f"  [{dt.datetime.now():%H:%M:%S}] {done['n']}/{len(jobs)} ok {info['ok']} no_tv {info['no_tv']} "
                f"empty {info['empty']} error {info['error']} resplit {info['resplit']} · {rate:.1f}/s · "
                f"ETA {eta:.0f} min")

    log(f"ipo_px_fetch {mode}: {len(want)} symbols wanted, {len(jobs)} to pull ({info['full']} full, "
        f"{info['tail']} tail), {sockets} sockets")
    if jobs:
        pull(jobs, sockets, on_result, deadline, None)
        resplit = [{"sym": j["sym"], "kind": "full", "n_bars": full_bars(j["from"], today), "from": j["from"],
                    "cc": j.get("cc")} for j in jobs
                   if (idx["symbols"].get(j["sym"]) or {}).get("st") == "resplit"]
        if resplit and (deadline is None or time.monotonic() < deadline):
            log(f"  {len(resplit)} symbols split since the last pull — pulling them again in full")
            pull(resplit, sockets, on_result, deadline, None)
    if bench:
        bres = {}

        def on_bench(job, res):
            bres[job["sym"]] = res

        bjobs = []
        for key, (sym, label, fallbacks) in BENCH.items():
            bjobs.append({"sym": sym, "kind": "bench", "n_bars": full_bars(BENCH_FROM, today), "key": key})
        bdl = time.monotonic() + BENCH_MAX_SECONDS if max_seconds else None
        pull(bjobs, min(2, sockets or 2), on_bench, bdl, lambda j: ("splits",))
        for key, (sym, label, fallbacks) in BENCH.items():
            res = bres.get(sym) or {"st": "error", "err": "not pulled"}
            used = sym
            if res.get("st") != "ok" and fallbacks:
                for fb in fallbacks:
                    fres = {}
                    pull([{"sym": fb, "kind": "bench", "n_bars": full_bars(BENCH_FROM, today)}], 1,
                         lambda j, r: fres.update(r=r), bdl, lambda j: ("splits",))
                    if (fres.get("r") or {}).get("st") == "ok":
                        res, used = fres["r"], fb
                        break
            st = apply_bench(key, used, label + ("" if used == sym else f" ({used})"), res, idx)
            info[f"bench_{key}"] = st
    info["finished"] = now_iso()
    info["seconds"] = round(time.monotonic() - t0)
    info["pauses"] = ystats.get("pauses", 0)
    info["paused_min"] = round(ystats.get("paused_s", 0.0) / 60.0, 1)
    idx.setdefault("runs", []).append(info)
    save_index(idx)
    return info


def status(rows=None, log=print) -> dict:
    idx = load_index()
    rows = rows if rows is not None else load_rows()
    want = wanted_symbols(rows)
    syms = idx.get("symbols") or {}
    by_cc: dict[str, dict] = {}
    for s, w in want.items():
        e = syms.get(s) or {}
        c = by_cc.setdefault(w.get("cc") or "?", {"want": 0})
        c["want"] += 1
        st = e.get("st") or "pending"
        c[st] = c.get(st, 0) + 1
    tot = {"want": len(want)}
    for c in by_cc.values():
        for k, v in c.items():
            if k != "want":
                tot[k] = tot.get(k, 0) + v
    log(f"ipo_px_fetch status (index saved {idx.get('saved_at')}): {json.dumps(tot)}")
    for cc in sorted(by_cc, key=lambda c: hc.MARKETS.index(c) if c in hc.MARKETS else 99):
        log(f"  {cc:<3} {json.dumps(by_cc[cc])}")
    for k, b in (idx.get("bench") or {}).items():
        log(f"  bench {k:<8} {b.get('st')} {b.get('symbol')} {b.get('first')}→{b.get('last')} n={b.get('n')}")
    lk = ic._read_json(lock_path()) if lock_path().exists() else None
    if isinstance(lk, dict):
        log(f"  lock: pid {lk.get('pid')} ({'alive' if _pid_alive(lk.get('pid')) else 'stale'}) since "
            f"{lk.get('started')} argv {lk.get('argv')}")
    runs = idx.get("runs") or []
    if runs:
        log(f"  last run: {json.dumps(runs[-1])[:400]}")
    return {"total": tot, "by_cc": by_cc}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", default=None, help="comma-separated market codes (US,IN,HK,JP,TW,KR,CN)")
    ap.add_argument("--max", type=int, default=None, help="pull at most N symbols this run")
    ap.add_argument("--recent", type=int, default=None, help="nightly: also tail-pull the last N days of every symbol")
    ap.add_argument("--refresh", action="store_true", help="pull every symbol again in full")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--max-seconds", type=int, default=None)
    ap.add_argument("--sockets", type=int, default=None)
    ap.add_argument("--no-bench", action="store_true")
    ap.add_argument("--no-yield", action="store_true", help="do not pause while a scheduled cockpit job runs")
    ap.add_argument("--overviews", type=int, default=0, help="also read up to N missing Nasdaq deal overviews")
    ap.add_argument("--fin", action="store_true", help="refresh px/fin_extra.json now (else weekly with --recent)")
    a = ap.parse_args(argv)
    if a.status:
        status()
        return 0
    ok, why = take_lock()
    if not ok:
        print(f"ipo_px_fetch: another run holds the lock ({why}) — skipped")
        return 0
    try:
        rows = load_rows()
        if not rows:
            print(f"ipo_px_fetch: no rows in {HIST_JSON} — nothing to do")
            return 0
        others = other_ws_jobs()
        sockets = a.sockets or (BUSY_SOCKETS if others else MAX_SOCKETS)
        sockets = max(1, min(MAX_SOCKETS, sockets))
        if others:
            print(f"  other TradingView websocket jobs running → {sockets} sockets: {others[:2]}")
        mode = "refresh" if a.refresh else ("recent" if a.recent is not None else "full")
        max_s = a.max_seconds if a.max_seconds is not None else (RECENT_MAX_SECONDS if mode == "recent" else None)
        only = a.only.split(",") if a.only else None
        info = run(rows, mode=mode, only=only, max_n=a.max, recent=a.recent or 0, max_seconds=max_s,
                   sockets=sockets, bench=not a.no_bench, log=lambda m: print(m, flush=True),
                   probe=None if a.no_yield else scheduled_running)
        print(f"ipo_px_fetch done: {json.dumps(info)[:700]}", flush=True)
        if a.fin or mode == "recent":
            try:
                fi = fetch_fin_extra(rows, log=lambda m: print(m, flush=True), force=a.fin)
                print(f"  fin_extra: {json.dumps(fi)[:300]}", flush=True)
            except Exception as e:                       # noqa: BLE001 — statements are optional here
                print(f"  WARN fin_extra failed: {type(e).__name__}: {e}", flush=True)
        if a.overviews:
            try:
                import ipo_us_overview as uo
                oi = uo.backfill(budget=a.overviews, log=lambda m: print(m, flush=True))
                print(f"  overviews: {json.dumps(oi)[:300]}", flush=True)
            except Exception as e:                       # noqa: BLE001 — terms are optional here
                print(f"  WARN overview top-up failed: {type(e).__name__}: {e}", flush=True)
        return 0
    finally:
        release_lock()


if __name__ == "__main__":
    sys.exit(main())
