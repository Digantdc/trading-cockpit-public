#!/usr/bin/env python3
"""ETF daily history from the TradingView chart websocket (ETFs tab, Lane B).

WHAT. Two daily series per US-listed ETF/ETN, both on ONE anonymous websocket:
  tr  = `dividends`-adjusted close  (total return: dividends reinvested, splits
        adjusted) -- the basis every return on the tab defaults to;
  px  = `splits`-adjusted close     (price return), plus split-adjusted volume.
Stored long in data/etf/bars.parquet  [sym (TV pro symbol, e.g. "AMEX:SPY"),
date, tr, px, volume]; etf_metrics.py turns it into data/etf/metrics.json.

PROTOCOL NOTES (probed 2026-11-03).
  * An anonymous chart session carries ONE series ("exceed limit of series in
    the session"), so a fund = two chart sessions on the same socket.
  * TradingView back-adjusts by a multiplicative factor (the tr/px ratio steps
    only on ex-dates), so a later dividend or split rescales the WHOLE stored
    history by one constant -- the basis of the nightly splice below.
  * Full history is served anonymously (SPY back to its 1993-01-29 launch in
    ~1 s), so the seed asks for 12,000 bars: "since launch" is truly since
    launch for every US fund (the oldest, SPY, has ~8,500 bars).
  * During the US session the last bar is the PART day; bars after the last
    final session (session_clock.bar_is_final) are dropped at pull time.

MODES.
  --seed     full history for every fund in the universe, AUM-desc; <=4 sockets,
             fund-request starts >=0.25 s apart with jitter, per-fund timeout
             + 2 retries; checkpoints to data/etf/bars_parts/ every 100 funds
             (a restart skips funds already done); progress in
             data/etf/bars_progress.json; log logs/etf_bars_seed.log; compacts
             into bars.parquet at the end. Run it detached (nohup).
  --update   nightly, budget <=10 min: last 30 bars per fund; on the overlap
             the fresh/stored ratio must be constant within 0.2% (per series)
             -> rescale the stored history by it and append the new dates;
             otherwise (or a new fund / a gap) re-pull the full history.
             Prints counts (spliced, rescaled, re-pulled, failed, stale) and
             the data-guard flags; log logs/etf_bars_update.log.
  --compact  fold checkpoint parts into bars.parquet.
  --status   one-line progress summary.
  --und      with --update: the STOCKS single-stock leveraged funds multiply (NVDA for NVDL ...),
             listed by etf_underlyings.py in data/etf/underlyings.json, into their own store
             data/etf/und/bars.parquet (same columns; ~5 years each, enough for every single-stock
             fund's life); an empty store pulls them all. Log logs/etf_bars_und.log.

MARKETS (phase 2, 2026-11-06, state/briefs/etf-asia.md). scan.json also lists the JP, KR, TW, HK
and IN funds (row "mk"); they share this store (symbols never collide: KRX:069500, TSE:1306).
A bar counts only once it is FINAL in its own exchange's zone (session_clock: Tokyo 15:30, Seoul
15:30, Taipei 14:30, HK 16:10, India 16:00 + feed delay + settle), so an Asian part day is never
stored. --markets JP,KR... limits a run to those markets; the stale check uses each market's
own benchmark calendar (etf_common.MARKETS).

UNIVERSE. data/etf/scan.json {rows:{tvsym:{aum,...}}} (Lane A) when present,
else our own scanner query (america, typespecs has etf -- ETNs carry the etf
typespec on TradingView too -- is_primary). Never writes scan.json.

POLITENESS. <=4 concurrent sockets, opened >=3 s apart (TradingView answers
HTTP 429 to sockets opened ~0.3-0.6 s apart); fund requests start >=0.25 s apart
(seed) with jitter. A refused open (HTTP 403/429) delays the next open 30 s,
doubling; 5 refusals in a row with no successful open STOP the run. A run of 12
failed fund requests pauses every worker (60 s, doubling); 4 pauses with no
success STOP the run (checkpoint kept, exit 3). It never routes around a block.

DATA GUARD. One-day moves >50% that reverse the next day are FLAGGED (listed in
the progress file and the log), never fixed.
"""
import argparse
import asyncio
import datetime as dt
import json
import logging
import os
import random
import re
import ssl
import string
import sys
import time
import urllib.request
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import etf_common as ec  # noqa: E402
import session_clock  # noqa: E402

try:
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:  # pragma: no cover
    CTX = ssl.create_default_context()

ROOT = Path(__file__).resolve().parent.parent
ETF_DIR = ROOT / "data" / "etf"
LOG_DIR = ROOT / "logs"
WS_URL = "wss://data.tradingview.com/socket.io/websocket?from=chart%2F&type=chart"
ORIGIN = "https://www.tradingview.com"
SCAN_URL = "https://scanner.tradingview.com/america/scan"
TZ = "America/New_York"
COLS = ["sym", "date", "tr", "px", "volume"]

SEED_BARS = 12000          # > SPY's ~8,500 sessions: full history for every US fund
UND_BARS = 1300            # --und stocks: ~5 years; the oldest single-stock fund launched in 2022
UND_JSON = ETF_DIR / "underlyings.json"
UPDATE_BARS = 30
SPLICE_TOL = 0.002         # fresh/stored ratio constant within 0.2% on the overlap
MIN_OVERLAP = 3
STALE_SESSIONS = 5
GUARD_MOVE = 0.5           # one-day move > 50% ...
GUARD_REVERSE = 0.5        # ... whose next day undoes at least half of it (log terms)
BACKOFF_S = (60, 120, 240, 480)     # fund-request failure runs: pause every worker
OPEN_GAP_S = 3.0                    # socket opens >= 3 s apart: TradingView answers HTTP 429
OPEN_JITTER_S = 1.0                 # to opens ~0.3-0.6 s apart (probed 2026-11-03)
OPEN_BACKOFF_S = (30, 60, 120, 240, 480)   # consecutive refused opens; then STOP
REPULL_GAP_S = 0.25                 # --update full re-pulls start >= 0.25 s apart (the seed's pace)


def paths(root=None):
    r = Path(root) if root else ETF_DIR
    return {"dir": r, "bars": r / "bars.parquet", "parts": r / "bars_parts",
            "progress": r / "bars_progress.json", "scan": r / "scan.json"}


# ----------------------------------------------------------------- utilities
def _enc(func, params):
    m = json.dumps({"m": func, "p": params}, separators=(",", ":"))
    return f"~m~{len(m)}~m~{m}"


def _rid(prefix):
    return prefix + "".join(random.choices(string.ascii_lowercase + string.digits, k=12))


_PKT = re.compile(r"~m~\d+~m~")


def _packets(raw):
    """Payloads of one websocket frame (~m~<len>~m~<payload> framing). Split on
    the markers rather than trusting <len>, whose unit (UTF-16 units) can differ
    from Python's code points on exotic text."""
    return [p for p in _PKT.split(raw) if p]


def _atomic_write_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, path)


def write_json(path, obj):
    _atomic_write_bytes(path, json.dumps(obj, indent=1, default=str).encode())


def write_parquet(df, path):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    out = df.copy()
    out["sym"] = out["sym"].astype("category")
    out.to_parquet(tmp, index=False, compression="zstd")
    os.replace(tmp, path)


def read_json(path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def last_final_date(now=None, tz=TZ):
    """Latest session date (in `tz`, default New York) whose daily bar is final at `now` (a bar
    dated today counts only after the close + feed delay + settle)."""
    now = now or dt.datetime.now(dt.UTC)
    today = now.astimezone(session_clock.zone(tz)).date()
    if session_clock.bar_is_final(today, tz, None, "delayed_streaming_900", now):
        return today
    return today - dt.timedelta(days=1)


def final_cutoffs(now=None):
    """{market id: last final session date} - every market judged in its own zone."""
    return {m["id"]: last_final_date(now, m["tz"]) for m in ec.MARKETS}


def cutoff_for(cuts):
    """sym -> its market's last final date (the callable pull_many takes as max_date)."""
    return lambda sym: cuts.get(ec.market_of(sym), cuts.get("US"))


def get_logger(mode):
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    log = logging.getLogger(f"etf_bars.{mode}")
    if not log.handlers:
        log.setLevel(logging.INFO)
        fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
        fh = logging.FileHandler(LOG_DIR / f"etf_bars_{mode}.log")
        fh.setFormatter(fmt)
        log.addHandler(fh)
        sh = logging.StreamHandler(sys.stdout)
        sh.setFormatter(fmt)
        log.addHandler(sh)
    return log


# ------------------------------------------------------------------ universe
def _scanner_universe(log):
    body = json.dumps({
        "columns": ["name", "aum", "launch_date"],
        "filter": [{"left": "typespecs", "operation": "has", "right": ["etf"]},
                   {"left": "is_primary", "operation": "equal", "right": True}],
        "range": [0, 12000],
        "sort": {"sortBy": "aum", "sortOrder": "desc", "nullsFirst": False},
        "markets": ["america"]}).encode()
    req = urllib.request.Request(SCAN_URL, data=body, headers={
        "Content-Type": "application/json", "User-Agent": "Mozilla/5.0",
        "Origin": "https://www.tradingview.com", "Referer": "https://www.tradingview.com/"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
                payload = json.load(r)
            rows = payload.get("data") or []
            if len(rows) < 3000:
                raise RuntimeError(f"only {len(rows)} ETF rows -- scanner throttling?")
            return [(d["s"], float(d["d"][1] or 0.0)) for d in rows]
        except Exception as e:  # noqa: BLE001 -- transport + throttle
            if attempt == 3:
                raise
            wait = 15 * (attempt + 1) * (1 + random.random() * 0.3)
            log.warning("scanner %s (%s) -- retry in %.0fs", type(e).__name__, e, wait)
            time.sleep(wait)


def load_universe(log, root=None, und=False):
    """([(tvsym, aum)] AUM-desc, source). scan.json (Lane A) when present.
    und=True: the stocks/ADRs in underlyings.json, most-used first (ETF underlyings such as DRAM
    already sit in the fund store)."""
    if und:
        j = read_json(UND_JSON, {}) or {}
        st = j.get("stocks") or {}
        uni = [(s, float(v.get("funds") or 0)) for s, v in st.items()
               if isinstance(v, dict) and v.get("type") in ("stock", "dr")]
        if not uni:
            log.warning("--und: no stocks in %s -- run pipeline/etf_underlyings.py first", UND_JSON)
        return sorted(uni, key=lambda kv: (-kv[1], kv[0])), "underlyings.json"
    p = paths(root)["scan"]
    j = read_json(p)
    rows = j.get("rows") if isinstance(j, dict) else None
    if isinstance(rows, dict) and len(rows) >= 100:
        uni = []
        for sym, r in rows.items():           # US$ AUM orders the markets together (aum is local)
            r = r if isinstance(r, dict) else {}
            aum = r.get("aum_usd", r.get("aum") if ec.market_of(sym, r) == "US" else None)
            uni.append((sym, float(aum) if isinstance(aum, (int, float)) else 0.0))
        src = "scan.json"
    else:
        uni = _scanner_universe(log)
        src = "scanner"
    uni = sorted(dict(uni).items(), key=lambda kv: -kv[1])
    return uni, src


def filter_markets(uni, markets, rows=None):
    """Keep the universe entries of the listed market ids (None = all)."""
    if not markets:
        return uni
    want = {m.strip().upper() for m in markets.split(",") if m.strip()}
    return [(s, a) for s, a in uni if ec.market_of(s, (rows or {}).get(s)) in want]


# ------------------------------------------------------------ websocket engine
class Refused(Exception):
    """TradingView refused the connection (HTTP 403/429)."""


class SymbolError(Exception):
    """Permanent: TradingView does not know the symbol."""


class _Gate:
    """Global start throttle (gap + jitter between starts) and polite back-off."""

    def __init__(self, gap, jitter, open_gap=OPEN_GAP_S, open_jitter=OPEN_JITTER_S):
        self.gap, self.jitter = gap, jitter
        self.open_gap, self.open_jitter = open_gap, open_jitter
        self.lock = asyncio.Lock()
        self.open_lock = asyncio.Lock()
        self._next = 0.0
        self._next_open = 0.0
        self.open_block_until = 0.0
        self.open_level = 0     # refused opens since the last successful open
        self.pause_until = 0.0
        self.level = 0          # back-off rounds since the last success
        self.fails = 0          # consecutive failures since the last success
        self.stop = False

    async def wait_open(self):
        """Socket opens: >= open_gap apart, and not while a refusal back-off runs."""
        loop = asyncio.get_running_loop()
        while not self.stop:
            async with self.open_lock:
                now = loop.time()
                start = max(now, self._next_open, self.open_block_until, self.pause_until)
                self._next_open = start + self.open_gap + random.uniform(0, self.open_jitter)
            if start > now:
                await asyncio.sleep(start - now)
            if loop.time() >= max(self.open_block_until, self.pause_until) - 1e-3:
                return

    def opened(self):
        self.open_level = 0

    def refused(self, log, err):
        loop = asyncio.get_running_loop()
        if loop.time() < self.open_block_until:
            return                  # a back-off is already running
        if self.open_level >= len(OPEN_BACKOFF_S):
            self.stop = True
            log.error("STOP: TradingView refused %d socket opens in a row (%s) -- checkpoint "
                      "kept; re-run later", self.open_level, err)
            return
        wait = OPEN_BACKOFF_S[self.open_level]
        self.open_level += 1
        self.open_block_until = loop.time() + wait
        log.warning("socket open refused (%s): next open in %ds (%d/%d)", err, wait,
                    self.open_level, len(OPEN_BACKOFF_S))

    async def wait(self):
        loop = asyncio.get_running_loop()
        while True:
            async with self.lock:
                now = loop.time()
                start = max(now, self._next, self.pause_until)
                self._next = start + self.gap + random.uniform(0, self.jitter)
            if start > now:
                await asyncio.sleep(start - now)
            if loop.time() >= self.pause_until - 1e-3:
                return

    def success(self):
        self.fails = 0
        self.level = 0

    def failure(self, log, threshold=12):
        self.fails += 1
        if self.fails >= threshold:
            loop = asyncio.get_running_loop()
            if loop.time() < self.pause_until:
                return              # already pausing
            if self.level >= len(BACKOFF_S):
                self.stop = True
                log.error("STOP: TradingView keeps refusing (%d back-offs, no success) -- "
                          "checkpoint kept; re-run later", self.level)
                return
            wait = BACKOFF_S[self.level]
            self.level += 1
            self.fails = 0
            self.pause_until = loop.time() + wait
            log.warning("back-off %d/%d: %d failed fund requests in a row -- pausing all "
                        "workers %ds", self.level, len(BACKOFF_S), threshold, wait)


class _Route:
    __slots__ = ("req", "kind")

    def __init__(self, req, kind):
        self.req, self.kind = req, kind


class _FundReq:
    def __init__(self, sym):
        self.sym = sym
        self.bars = {"tr": {}, "px": {}}
        self.done = set()
        self.info = {}
        self.fut = asyncio.get_running_loop().create_future()

    def _fail(self, exc):
        if not self.fut.done():
            self.fut.set_exception(exc)

    def feed(self, kind, m, p):
        if m in ("timescale_update", "du"):
            ser = p[1].get("sds_1") if len(p) > 1 and isinstance(p[1], dict) else None
            for bar in (ser or {}).get("s", []) or []:
                v = bar.get("v")
                if v and len(v) >= 5 and v[4] is not None:
                    self.bars[kind][v[0]] = v
        elif m == "symbol_resolved":
            if len(p) > 2 and isinstance(p[2], dict):
                self.info = p[2]
        elif m == "series_completed":
            self.done.add(kind)
            if len(self.done) == 2 and not self.fut.done():
                self.fut.set_result(True)
        elif m == "symbol_error":
            self._fail(SymbolError(f"{self.sym}: {p[2] if len(p) > 2 else p}"))
        elif m in ("series_error", "critical_error"):
            self._fail(RuntimeError(f"{m} {self.sym}: {str(p)[:200]}"))


class _Conn:
    """One websocket; a reader task routes packets to fund requests by chart session."""

    def __init__(self, log):
        self.log = log
        self.ws = None
        self.routes = {}
        self.dead = False
        self.reader = None

    async def open(self):
        import websockets
        try:
            self.ws = await asyncio.wait_for(
                websockets.connect(WS_URL, ssl=CTX, origin=ORIGIN, max_size=2 ** 25), 20)
        except Exception as e:  # noqa: BLE001
            status = (getattr(getattr(e, "response", None), "status_code", None)
                      or getattr(e, "status_code", None))
            self.dead = True
            if status in (403, 429):
                raise Refused(f"HTTP {status}") from e
            raise
        await self.ws.send(_enc("set_auth_token", ["unauthorized_user_token"]))
        self.reader = asyncio.create_task(self._read())

    def _fail_all(self, exc):
        self.dead = True
        for r in list(self.routes.values()):
            r.req._fail(exc)

    async def _read(self):
        try:
            async for raw in self.ws:
                if isinstance(raw, (bytes, bytearray)):
                    raw = raw.decode("utf-8", "replace")
                for pk in _packets(raw):
                    if pk.startswith("~h~"):
                        await self.ws.send(f"~m~{len(pk)}~m~{pk}")     # heartbeat echo
                        continue
                    try:
                        d = json.loads(pk)
                    except ValueError:
                        continue
                    m, p = d.get("m"), d.get("p") or []
                    cs = p[0] if p and isinstance(p[0], str) else None
                    r = self.routes.get(cs)
                    if r is not None:
                        r.req.feed(r.kind, m, p)
                    elif m in ("critical_error", "protocol_error"):
                        self._fail_all(RuntimeError(f"{m}: {str(p)[:200]}"))
            self._fail_all(ConnectionError("socket closed by server"))
        except asyncio.CancelledError:
            raise
        except Exception as e:  # noqa: BLE001
            self._fail_all(e)

    async def fetch(self, sym, n_bars, timeout):
        if self.dead:
            raise ConnectionError("socket is closed")
        req = _FundReq(sym)
        cs = {"tr": _rid("cs_"), "px": _rid("cs_")}
        for kind, c in cs.items():
            self.routes[c] = _Route(req, kind)
        try:
            for kind, adj in (("tr", "dividends"), ("px", "splits")):
                c = cs[kind]
                sym_spec = "=" + json.dumps({"adjustment": adj, "symbol": sym}, separators=(",", ":"))
                await self.ws.send(_enc("chart_create_session", [c, ""]))
                await self.ws.send(_enc("resolve_symbol", [c, "sds_sym_1", sym_spec]))
                await self.ws.send(_enc("create_series", [c, "sds_1", "s1", "sds_sym_1", "1D", n_bars, ""]))
            await asyncio.wait_for(req.fut, timeout)
        finally:
            for c in cs.values():
                self.routes.pop(c, None)
                if not self.dead:
                    try:
                        await self.ws.send(_enc("chart_delete_session", [c]))
                    except Exception:  # noqa: BLE001
                        self.dead = True
        return req

    async def close(self):
        self._fail_all(ConnectionError("socket closed by client"))
        if self.reader:
            self.reader.cancel()
        if self.ws is not None:
            try:
                await asyncio.wait_for(self.ws.close(), 5)
            except Exception:  # noqa: BLE001
                pass


class _Holder:
    """A socket slot: opens (gap-throttled) on demand, reopens after a failure."""

    def __init__(self, gate, log):
        self.gate, self.log = gate, log
        self.conn = None
        self.lock = asyncio.Lock()

    async def get(self):
        async with self.lock:
            if self.conn is None or self.conn.dead:
                await self.gate.wait_open()
                if self.gate.stop:
                    raise ConnectionError("run stopped")
                c = _Conn(self.log)
                await c.open()
                self.gate.opened()
                self.conn = c
            return self.conn

    async def drop(self, conn):
        async with self.lock:
            if self.conn is conn:
                self.conn = None
        await conn.close()

    async def close(self):
        if self.conn is not None:
            await self.conn.close()
            self.conn = None


def bars_frame(sym, req, max_date):
    """Long frame [sym, date, tr, px, volume] from a finished request; bars
    dated after `max_date` (the last FINAL session) are dropped."""
    tz = session_clock.zone_name((req.info or {}).get("timezone"), sym)
    tr, px, vol = {}, {}, {}
    for ts, v in req.bars["tr"].items():
        tr[session_clock.session_date(ts, tz)] = float(v[4])
    for ts, v in req.bars["px"].items():
        d = session_clock.session_date(ts, tz)
        px[d] = float(v[4])
        vol[d] = float(v[5]) if len(v) > 5 and v[5] is not None else np.nan
    dates = sorted(d for d in set(tr) | set(px) if d <= max_date)
    if not dates:
        return pd.DataFrame(columns=COLS)
    return pd.DataFrame({
        "sym": sym,
        "date": pd.to_datetime(dates),
        "tr": [tr.get(d, np.nan) for d in dates],
        "px": [px.get(d, np.nan) for d in dates],
        "volume": [vol.get(d, np.nan) for d in dates],
    })


async def pull_many(syms, n_bars, on_result, log, *, sockets=4, depth=1, gap=0.25,
                    jitter=0.15, timeout=40.0, retries=2, deadline=None, max_date=None):
    """Pull `syms` over <= `sockets` websockets (`depth` funds in flight on each).
    on_result(sym, frame_or_None, error_or_None) is called once per symbol.
    Returns stats dict. `deadline` (epoch seconds) stops starting new funds."""
    max_date = max_date or last_final_date()
    gate = _Gate(gap, jitter)
    holders = [_Holder(gate, log) for _ in range(max(1, min(4, sockets)))]
    queue = asyncio.Queue()
    for s in syms:
        queue.put_nowait((s, 0))
    stats = {"ok": 0, "empty": 0, "failed": 0, "skipped": 0, "retries": 0}

    async def worker(holder):
        while True:
            if gate.stop or (deadline and time.time() > deadline):
                return
            try:
                sym, attempt = queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            conn = None
            try:
                conn = await holder.get()
                await gate.wait()
                if gate.stop:
                    queue.put_nowait((sym, attempt))
                    return
                req = await conn.fetch(sym, n_bars, timeout)
                frame = bars_frame(sym, req, max_date(sym) if callable(max_date) else max_date)
                gate.success()
                stats["ok" if len(frame) else "empty"] += 1
                on_result(sym, frame, None if len(frame) else "no bars")
            except SymbolError as e:
                gate.success()           # the socket works; the symbol does not
                stats["failed"] += 1
                on_result(sym, None, f"symbol_error: {e}")
            except Exception as e:  # noqa: BLE001 -- transport, timeout, refusal
                err = f"{type(e).__name__}: {str(e)[:160]}"
                if conn is None:                          # the socket never opened
                    if isinstance(e, Refused):
                        gate.refused(log, err)
                    else:
                        gate.failure(log)
                        log.warning("socket open failed: %s", err)
                    queue.put_nowait((sym, attempt))      # not the fund's fault (left over if stopped)
                    continue
                if conn.dead or isinstance(e, asyncio.TimeoutError):
                    await holder.drop(conn)
                gate.failure(log)
                stats["nfail_logged"] = stats.get("nfail_logged", 0) + 1
                if stats["nfail_logged"] <= 30:
                    log.warning("fund request failed (%s, attempt %d): %s", sym, attempt + 1, err)
                if gate.stop:
                    queue.put_nowait((sym, attempt))      # left over for the next run
                elif attempt < retries:
                    stats["retries"] += 1
                    queue.put_nowait((sym, attempt + 1))
                else:
                    stats["failed"] += 1
                    on_result(sym, None, err)

    tasks = [asyncio.create_task(worker(h)) for h in holders for _ in range(max(1, depth))]
    try:
        await asyncio.gather(*tasks)
    finally:
        for h in holders:
            await h.close()
    stats["skipped"] = queue.qsize()
    stats["stopped"] = gate.stop
    stats["leftover"] = []
    while not queue.empty():
        stats["leftover"].append(queue.get_nowait()[0])
    return stats


# ------------------------------------------------------------------ storage
def read_bars(root=None, columns=None):
    p = paths(root)["bars"]
    if not p.exists():
        return pd.DataFrame(columns=columns or COLS)
    df = pd.read_parquet(p, columns=columns)
    if "sym" in df.columns:
        df["sym"] = df["sym"].astype(str)
    return df


def done_symbols(root=None):
    """Symbols already pulled: in bars.parquet or in a pending checkpoint part."""
    import pyarrow.parquet as pq
    P = paths(root)
    done = set()
    if P["bars"].exists():
        done |= set(pq.read_table(P["bars"], columns=["sym"]).column("sym").to_pandas().astype(str).unique())
    if P["parts"].exists():
        for f in sorted(P["parts"].glob("part_*.parquet")):
            done |= set(pq.read_table(f, columns=["sym"]).column("sym").to_pandas().astype(str).unique())
    return done


def compact(root=None, log=None):
    """Fold checkpoint parts into bars.parquet (a part carries complete
    histories, so its symbols replace theirs in the base); archive the parts."""
    P = paths(root)
    parts = sorted(P["parts"].glob("part_*.parquet")) if P["parts"].exists() else []
    if not parts:
        if log:
            log.info("compact: no parts to fold")
        return 0
    new = pd.concat([pd.read_parquet(f) for f in parts], ignore_index=True)
    new["sym"] = new["sym"].astype(str)
    base = read_bars(root)
    if len(base):
        base = base[~base["sym"].isin(set(new["sym"]))]
        new = pd.concat([base, new], ignore_index=True)
    new = (new.drop_duplicates(["sym", "date"], keep="last")
              .sort_values(["sym", "date"]).reset_index(drop=True))
    new = new[COLS]
    write_parquet(new, P["bars"])
    chk = pd.read_parquet(P["bars"], columns=["sym"])
    if len(chk) != len(new):
        raise RuntimeError(f"compact verify failed: wrote {len(new)} rows, read {len(chk)}")
    arch = P["parts"] / f"compacted_{dt.datetime.now():%Y%m%d_%H%M%S}"
    arch.mkdir(parents=True, exist_ok=True)
    for f in parts:
        os.replace(f, arch / f.name)
    if log:
        log.info("compact: %d parts -> bars.parquet (%d funds, %d rows); parts archived in %s",
                 len(parts), new["sym"].nunique(), len(new), arch.name)
    return len(new)


# --------------------------------------------------------------- data guard
def guard_flags(df):
    """One-day moves > 50% that reverse the next day (at least half of the move
    undone, in log terms). Flag only -- never fixed. Returns a list of dicts."""
    out = []
    if df is None or df.empty:
        return out
    d = df.sort_values(["sym", "date"])
    sym = d["sym"].to_numpy()
    same_prev = np.r_[False, sym[1:] == sym[:-1]]
    same_next = np.r_[sym[1:] == sym[:-1], False]
    dates = d["date"].to_numpy()
    for col in ("px", "tr"):
        x = d[col].to_numpy(dtype=float)
        with np.errstate(divide="ignore", invalid="ignore"):
            l1 = np.log(x / np.r_[np.nan, x[:-1]])            # move into t
            l2 = np.r_[l1[1:], np.nan]                          # move into t+1
        big = same_prev & same_next & (np.abs(np.expm1(l1)) > GUARD_MOVE)
        rev = (np.sign(l2) == -np.sign(l1)) & (np.abs(l1 + l2) <= GUARD_REVERSE * np.abs(l1))
        for i in np.nonzero(big & rev)[0]:
            out.append({"sym": str(sym[i]), "date": str(pd.Timestamp(dates[i]).date()),
                        "series": col, "move": round(float(np.expm1(l1[i])), 4),
                        "next": round(float(np.expm1(l2[i])), 4)})
        bad = ~np.isfinite(x) | (x <= 0)
        for i in np.nonzero(bad)[0][:50]:
            out.append({"sym": str(sym[i]), "date": str(pd.Timestamp(dates[i]).date()),
                        "series": col, "move": None, "next": None, "note": "non-positive/NaN"})
    seen, uniq = set(), []
    for f in out:
        k = (f["sym"], f["date"], f.get("note"))
        if k not in seen:
            seen.add(k)
            uniq.append(f)
    return uniq


def stale_funds(df, n_sessions=STALE_SESSIONS, bench=None):
    """{sym: last_date} for funds whose last bar is > n sessions behind the as_of, each market on
    its own benchmark's calendar (bench=None) -> (stale, US as_of); bench=<sym>: one calendar."""
    if df is None or df.empty:
        return {}, None
    if bench is None:
        mk = df["sym"].astype(str).map(lambda x: ec.market_of(x))
        out, us_as_of = {}, None
        for m, g in df.groupby(mk.to_numpy(), sort=False):
            st, a = stale_funds(g, n_sessions, ec.MARKET[m]["bench"])
            out.update(st)
            if m == "US":
                us_as_of = a
        return out, us_as_of
    cal = np.sort(df.loc[df["sym"] == bench, "date"].unique())
    if not len(cal):
        cal = np.sort(df["date"].unique())
    as_of = cal[-1]
    last = df.groupby("sym", sort=False)["date"].max()
    pos = np.searchsorted(cal, last.to_numpy(), side="right") - 1   # session index of last bar
    behind = (len(cal) - 1) - pos
    st = last[behind > n_sessions]
    return {s: str(pd.Timestamp(d).date()) for s, d in st.items()}, str(pd.Timestamp(as_of).date())


# ------------------------------------------------------------------- splice
def splice(stored, fresh, tol=SPLICE_TOL, min_overlap=MIN_OVERLAP):
    """Splice a fresh tail onto a stored history (both frames: date, tr, px,
    volume; sorted by date). Returns (frame_or_None, status, info):
      status 'spliced'  -- ratio 1 on the overlap; new dates appended
             'rescaled' -- a dividend/split re-based TradingView's history: the
                           whole stored history is multiplied by the (constant)
                           fresh/stored ratio, volume divided by the split ratio
             'stepped'  -- TradingView back-adjusted for a dividend/split dated INSIDE
                           the fresh window (its ex-date lag catching up): the ratio is
                           constant on the overlap's oldest >= min_overlap bars, steps
                           once, and is constant after the step. Every stored bar older
                           than the fresh window takes the OLD-side ratio (it is before the
                           event); the fresh bars replace the rest. 2026-11-06: 612 of 625
                           nightly full re-pulls were exactly this (and their 12,000-bar
                           pulls at the update's pace drew "banned by ip").
             'repull'   -- overlap too short / a hole / ratio not constant within
                           `tol` (data revised): caller pulls the full history
             'failed'   -- no fresh bars.
    """
    if fresh is None or len(fresh) == 0:
        return None, "failed", {}
    if stored is None or len(stored) == 0:
        return None, "repull", {"why": "new fund"}
    s = stored.set_index("date").sort_index()
    f = fresh.set_index("date").sort_index()
    ov = s.index.intersection(f.index)
    if len(ov) < min_overlap:
        return None, "repull", {"why": f"overlap {len(ov)}"}
    lo, hi = f.index.min(), s.index.max()
    if not s.loc[lo:hi].index.equals(f.loc[lo:hi].index):
        return None, "repull", {"why": "dates differ on the overlap (hole)"}
    ratios, step_at = {}, {}
    for col in ("tr", "px"):
        a = f.loc[ov, col].to_numpy(dtype=float)
        b = s.loc[ov, col].to_numpy(dtype=float)
        with np.errstate(divide="ignore", invalid="ignore"):
            r = a / b
        if not np.all(np.isfinite(r)) or np.any(r <= 0):
            return None, "repull", {"why": f"{col}: non-finite ratio"}
        if r.max() / r.min() - 1 > tol:
            k = one_step(r, tol, min_overlap)
            if k is None:
                return None, "repull", {"why": f"{col}: ratio drift {r.max() / r.min() - 1:.4%}"}
            step_at[col] = str(pd.Timestamp(ov[k]).date())
            r = r[:k]                                  # the old-side ratio scales the older history
        ratios[col] = float(np.median(r))
    out = s.copy()
    out["tr"] = out["tr"] * ratios["tr"]
    out["px"] = out["px"] * ratios["px"]
    if "volume" in out.columns:
        out["volume"] = out["volume"] / ratios["px"]
    out = pd.concat([out.drop(index=f.index.intersection(out.index)), f[out.columns]]).sort_index()
    rescaled = abs(ratios["tr"] - 1) > 1e-6 or abs(ratios["px"] - 1) > 1e-6
    out = out.reset_index().rename(columns={"index": "date"})
    status = "stepped" if step_at else ("rescaled" if rescaled else "spliced")
    info = {"ratio_tr": ratios["tr"], "ratio_px": ratios["px"], "new": int((f.index > hi).sum())}
    if step_at:
        info["step_at"] = step_at
    return out, status, info


def one_step(r, tol=SPLICE_TOL, min_overlap=MIN_OVERLAP):
    """Index k of the single step in an overlap ratio series r (oldest first): r[:k] constant within
    tol, r[k:] constant within tol, k >= min_overlap. None when r is not one clean step."""
    r = np.asarray(r, dtype=float)
    k = 1
    while k < len(r) and max(r[:k + 1].max(), r[0]) / min(r[:k + 1].min(), r[0]) - 1 <= tol:
        k += 1
    if k < min_overlap or k >= len(r):
        return None
    tail = r[k:]
    if tail.max() / tail.min() - 1 > tol:
        return None
    return k


# --------------------------------------------------------------------- seed
def run_seed(args):
    log = get_logger("seed")
    P = paths(args.root)
    P["parts"].mkdir(parents=True, exist_ok=True)
    uni, src = load_universe(log, args.root)
    if args.syms:
        want = [s.strip() for s in args.syms.split(",") if s.strip()]
        uni = [(s, dict(uni).get(s, 0.0)) for s in want]
    uni = filter_markets(uni, args.markets)
    if args.limit:
        uni = uni[: args.limit]
    done = set() if args.force else done_symbols(args.root)
    todo = [s for s, _ in uni if s not in done]
    cuts = final_cutoffs()
    max_date = cutoff_for(cuts)
    prog = {"mode": "seed", "state": "running", "pid": os.getpid(),
            "started": dt.datetime.now().isoformat(timespec="seconds"),
            "universe_source": src, "n_universe": len(uni), "already_done": len(uni) - len(todo),
            "todo": len(todo), "ok": 0, "empty": [], "failed": {}, "parts": 0,
            "max_date": {k: str(v) for k, v in cuts.items()}, "bars": args.bars,
            "markets": args.markets}
    log.info("seed: %d funds in universe (%s), %d already done, %d to pull; bars=%d; bar "
             "cutoff %s; sockets=%d gap=%.2fs", len(uni), src, prog["already_done"], len(todo),
             args.bars, {k: str(v) for k, v in cuts.items()}, args.sockets, args.gap)
    write_json(P["progress"], prog)
    buf, t0 = [], time.time()
    state = {"last_flush": time.time(), "seq": 0}

    def flush(final=False):
        if not buf:
            return
        df = pd.concat(buf, ignore_index=True)[COLS]
        state["seq"] += 1
        f = P["parts"] / f"part_{dt.datetime.now():%Y%m%d_%H%M%S}_{state['seq']:04d}.parquet"
        write_parquet(df, f)
        buf.clear()
        state["last_flush"] = time.time()
        prog["parts"] += 1
        done_n = prog["ok"] + len(prog["empty"]) + len(prog["failed"])
        rate = done_n / max(1e-9, time.time() - t0)
        prog.update({"updated": dt.datetime.now().isoformat(timespec="seconds"),
                     "rate_per_min": round(rate * 60, 1),
                     "eta_min": round((len(todo) - done_n) / rate / 60, 1) if rate > 0 else None})
        write_json(P["progress"], prog)
        log.info("checkpoint %s: %d/%d done (ok %d, empty %d, failed %d), %.1f funds/min, ETA %s min",
                 f.name, done_n, len(todo), prog["ok"], len(prog["empty"]), len(prog["failed"]),
                 rate * 60, prog["eta_min"])

    def on_result(sym, frame, err):
        if frame is not None and len(frame):
            buf.append(frame)
            prog["ok"] += 1
        elif err == "no bars":
            prog["empty"].append(sym)
        else:
            prog["failed"][sym] = err
            log.warning("failed %s: %s", sym, err)
        if len(buf) >= args.flush_every or time.time() - state["last_flush"] > 120:
            flush()

    stats = asyncio.run(pull_many(todo, args.bars, on_result, log, sockets=args.sockets,
                                  depth=1, gap=args.gap, jitter=args.jitter,
                                  timeout=args.timeout, retries=2, max_date=max_date))
    flush(final=True)
    prog["state"] = "stopped" if stats.get("stopped") else "pulled"
    prog["stats"] = {k: v for k, v in stats.items() if k != "leftover"}
    prog["elapsed_min"] = round((time.time() - t0) / 60, 1)
    write_json(P["progress"], prog)
    log.info("seed pull %s in %.1f min: ok %d, empty %d, failed %d, retries %d, left %d",
             prog["state"], prog["elapsed_min"], prog["ok"], len(prog["empty"]),
             len(prog["failed"]), stats["retries"], stats["skipped"])
    if stats.get("stopped"):
        return 3
    if not args.no_compact:
        n = compact(args.root, log)
        df = read_bars(args.root)
        flags = guard_flags(df)
        stale, as_of = stale_funds(df)
        prog.update({"state": "finished", "rows": int(n), "funds": int(df["sym"].nunique()),
                     "as_of": as_of, "stale": stale, "guard": flags,
                     "finished": dt.datetime.now().isoformat(timespec="seconds")})
        write_json(P["progress"], prog)
        log.info("seed finished: %d funds, %d rows, as_of %s, stale %d, guard flags %d",
                 prog["funds"], n, as_of, len(stale), len(flags))
        for fl in flags[:40]:
            log.info("  guard: %s", fl)
    return 0


# ------------------------------------------------------------------- update
def run_update(args):
    log = get_logger("und" if args.und else "update")
    P = paths(args.root)
    t0 = time.time()
    deadline = t0 + args.budget_min * 60 - 45          # keep ~45 s to splice + write
    uni, src = load_universe(log, args.root, und=args.und)
    if args.syms:
        want = [s.strip() for s in args.syms.split(",") if s.strip()]
        uni = [(s, dict(uni).get(s, 0.0)) for s in want]
    if not args.und:
        uni = filter_markets(uni, args.markets)
    if args.limit:
        uni = uni[: args.limit]
    if not uni:
        log.error("update: empty universe (%s)", src)
        return 2
    base = read_bars(args.root)
    if base.empty:
        if not args.und:
            log.error("update: no bars.parquet -- run --seed first")
            return 2
        base = pd.DataFrame({c: pd.Series(dtype="float64") for c in COLS})   # --und: first run pulls all
        base["sym"], base["date"] = base["sym"].astype(object), pd.to_datetime(base["date"])
    cuts = final_cutoffs()
    max_date = cutoff_for(cuts)
    order = [s for s, _ in uni]
    log.info("update: %d funds (%s); stored %d funds / %d rows; bar cutoff %s",
             len(order), src, base["sym"].nunique(), len(base), {k: str(v) for k, v in cuts.items()})

    # stored slices by symbol (sorted, contiguous)
    base = base.sort_values(["sym", "date"]).reset_index(drop=True)
    syms_arr = base["sym"].to_numpy()
    starts = np.r_[0, np.nonzero(syms_arr[1:] != syms_arr[:-1])[0] + 1]
    ends = np.r_[starts[1:], len(base)]
    slices = {syms_arr[a]: (a, b) for a, b in zip(starts, ends)} if len(base) else {}

    fresh = {}
    errors = {}

    def on_fresh(sym, frame, err):
        if frame is not None and len(frame):
            fresh[sym] = frame
        else:
            errors[sym] = err

    need = [s for s in order if s in slices]
    new_funds = [s for s in order if s not in slices]
    stats1 = asyncio.run(pull_many(need, args.bars, on_fresh, log, sockets=args.sockets,
                                   depth=args.depth, gap=args.gap, jitter=args.jitter,
                                   timeout=20.0, retries=2, deadline=deadline, max_date=max_date))
    t_pull = time.time() - t0
    counts = {"spliced": 0, "rescaled": 0, "stepped": 0, "repulled": 0, "failed": 0, "skipped": 0,
              "new": len(new_funds)}
    out_frames, repull, why = {}, list(new_funds), {}
    for s in need:
        a, b = slices[s]
        if s not in fresh:
            if s in errors:
                counts["failed"] += 1
            else:
                counts["skipped"] += 1
            continue
        stored = base.iloc[a:b][["date", "tr", "px", "volume"]]
        frame, status, info = splice(stored, fresh[s][["date", "tr", "px", "volume"]])
        if status in ("spliced", "rescaled", "stepped"):
            counts[status] += 1
            frame.insert(0, "sym", s)
            out_frames[s] = frame
        elif status == "repull":
            repull.append(s)
            why[s] = info.get("why")
        else:
            counts["failed"] += 1

    # full re-pulls: new funds, holes, revised data
    got = {}

    def on_full(sym, frame, err):
        if frame is not None and len(frame):
            got[sym] = frame
        else:
            errors[sym] = err

    if repull and time.time() < deadline:
        log.info("update: full re-pull of %d funds (%d new, %d revised/gapped)", len(repull),
                 len(new_funds), len(repull) - len(new_funds))
        # full histories at the SEED's pace: 12,000-bar pulls at the 30-bar pace drew "banned by ip"
        # from TradingView on 2026-11-06 (09:16, 625 re-pulls)
        asyncio.run(pull_many(repull, UND_BARS if args.und else SEED_BARS, on_full, log,
                              sockets=args.sockets, depth=1,
                              gap=max(args.gap, REPULL_GAP_S), jitter=max(args.jitter, 0.15),
                              timeout=40.0, retries=2,
                              deadline=deadline + 30, max_date=max_date))
    for s in repull:
        if s in got:
            counts["repulled"] += 1
            out_frames[s] = got[s]
        elif s in errors:
            counts["failed"] += 1     # a stored history is kept as is
        else:
            counts["skipped"] += 1    # budget ran out before this fund

    # rebuild: untouched funds keep their stored rows
    keep_mask = ~base["sym"].isin(set(out_frames))
    merged = pd.concat([base[keep_mask]] + [f[COLS] for f in out_frames.values()], ignore_index=True)
    merged = merged.sort_values(["sym", "date"]).reset_index(drop=True)
    write_parquet(merged, P["bars"])
    flags = guard_flags(merged)
    stale, as_of = stale_funds(merged)
    elapsed = time.time() - t0
    prog = read_json(P["progress"], {}) or {}
    prog["update"] = {"finished": dt.datetime.now().isoformat(timespec="seconds"),
                      "elapsed_s": round(elapsed, 1), "pull_s": round(t_pull, 1),
                      "universe_source": src, "funds": int(merged["sym"].nunique()),
                      "rows": int(len(merged)), "as_of": as_of, "counts": counts,
                      "stale_n": len(stale), "stale": stale, "guard": flags,
                      "repull_why": dict(list(why.items())[:200]),
                      "errors": dict(list(errors.items())[:200]),
                      "pull_stats": {k: v for k, v in stats1.items() if k != "leftover"}}
    write_json(P["progress"], prog)
    log.info("update done in %.1fs (pull %.1fs): spliced %d, rescaled %d, stepped %d, re-pulled %d, "
             "failed %d, skipped %d (budget), new %d; as_of %s; stale %d; guard flags %d",
             elapsed, t_pull, counts["spliced"], counts["rescaled"], counts["stepped"], counts["repulled"],
             counts["failed"], counts["skipped"], counts["new"], as_of, len(stale), len(flags))
    for fl in flags[:40]:
        log.info("  guard: %s", fl)
    return 3 if stats1.get("stopped") else 0


def run_status(args):
    P = paths(args.root)
    prog = read_json(P["progress"], {}) or {}
    parts = sorted(P["parts"].glob("part_*.parquet")) if P["parts"].exists() else []
    print(json.dumps({k: prog.get(k) for k in ("mode", "state", "pid", "started", "updated", "todo",
                                                "ok", "rate_per_min", "eta_min", "parts", "as_of",
                                                "funds", "rows")}, default=str))
    print(f"pending parts: {len(parts)}; failed {len(prog.get('failed') or {})}; "
          f"empty {len(prog.get('empty') or [])}")
    if prog.get("update"):
        u = prog["update"]
        print("last update:", u.get("finished"), u.get("counts"), "elapsed_s", u.get("elapsed_s"))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--seed", action="store_true")
    g.add_argument("--update", action="store_true")
    g.add_argument("--compact", action="store_true")
    g.add_argument("--status", action="store_true")
    ap.add_argument("--root", help="data dir (default data/etf) -- tests/trials only")
    ap.add_argument("--syms", help="comma list of TV symbols instead of the universe")
    ap.add_argument("--limit", type=int, help="first N funds by AUM")
    ap.add_argument("--force", action="store_true", help="seed: re-pull funds already done")
    ap.add_argument("--no-compact", action="store_true")
    ap.add_argument("--bars", type=int, default=None)
    ap.add_argument("--sockets", type=int, default=4)
    ap.add_argument("--depth", type=int, default=2, help="update: funds in flight per socket")
    ap.add_argument("--gap", type=float, default=None)
    ap.add_argument("--jitter", type=float, default=None)
    ap.add_argument("--timeout", type=float, default=40.0)
    ap.add_argument("--flush-every", type=int, default=100)
    ap.add_argument("--budget-min", type=float, default=10.0)
    ap.add_argument("--markets", help="comma market ids (US,JP,KR,TW,HK,IN) - default every market")
    ap.add_argument("--und", action="store_true",
                    help="update: single-stock funds' underlying stocks -> data/etf/und/ (see etf_underlyings.py)")
    a = ap.parse_args(argv)
    a.sockets = max(1, min(4, a.sockets))
    if a.und:
        if not a.update:
            ap.error("--und works with --update (an empty store pulls every stock)")
        a.root = a.root or str(ETF_DIR / "und")
    if a.seed:
        a.bars = a.bars or SEED_BARS
        a.gap = max(0.25, a.gap if a.gap is not None else 0.25)
        a.jitter = a.jitter if a.jitter is not None else 0.15
        fn = run_seed
    elif a.update:
        a.bars = a.bars or UPDATE_BARS
        a.gap = a.gap if a.gap is not None else 0.05
        a.jitter = a.jitter if a.jitter is not None else 0.05
        fn = run_update
    elif a.compact:
        return compact(a.root, get_logger("seed")) and 0
    else:
        return run_status(a)
    log = get_logger("seed" if a.seed else ("und" if a.und else "update"))
    try:
        return fn(a)
    except Exception:  # noqa: BLE001 -- logged for the detached run
        log.exception("fatal")
        return 1


if __name__ == "__main__":
    sys.exit(main())
