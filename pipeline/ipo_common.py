"""IPO monitor — shared helpers for ipo_src_*.py, fetch_ipo.py and build_ipo.py.

CONTRACT (fixed so the source lanes can build in parallel; spec: state/briefs/ipo-monitor.md
§5 ROW and §7 "ipo_common.py API"). Stdlib only. The only pipeline imports are config
(paths) and, lazily, common._live_fx (TradingView FX_IDC cross) for fx_per_usd().

Http
    Http(min_gap_s=1.5, retries=1, max_requests=None, offline=False)
      .get(url, headers=None, params=None, timeout=25, cache=None, ttl_h=None, encoding=None) -> Resp
      .post_json(url, body, headers=None, timeout=25, cache=None, ttl_h=None, encoding=None) -> Resp
      .post_form(url, fields, ...)            # x-www-form-urlencoded (KIND pubofrprogcom.do)
    * per-host gap of min_gap_s seconds between requests (measured from the previous reply)
    * one retry on 5xx / transport error; HTTP status is NEVER raised — Resp.status carries it
      (404, 403, 500 all come back as a Resp); IpoFetchError only after the retry also fails on
      transport (DNS, reset, timeout, TLS) or when the request budget / offline cache misses
    * a retry counts against max_requests and is never sent past it; a host that answers 429, or
      whose requests fail host_fail_limit (2) times in a row (transport error or 5xx, each after
      its retry), is left alone for the rest of the run: later calls to it raise IpoFetchError
      without a request (.hosts_down says why). Raw-cache hits are still served.
    * UA_BROWSER by default; UA_SEC for SEC EDGAR (fetchers pass headers={"User-Agent": UA_SEC})
    * cache=("src", "key", "ext") stores the raw bytes under data/ipo/raw/<src>/<YYYYMMDD>/<key>.<ext>
      (+ .meta.json sidecar). ttl_h=None -> always fetch, just archive; ttl_h=N -> a copy younger
      than N hours is served without a request (Resp.from_cache=True). offline=True serves the
      newest archived copy of any age and raises IpoFetchError when there is none.
    * encoding="euc-kr" (38.co.kr) / "big5" / "gbk" decodes .text with that codec; otherwise the
      Content-Type charset, then a <meta charset>, then UTF-8 with replacement.
    * gzip/deflate replies are transparently decompressed. Resp.json() parses .text (BOM-safe).
    * .n_requests / .log for the nightly budget (fetch_ipo.py guards <=40 requests/run).

Rows
    new_row(**kw) -> dict with EVERY §5 ROW key present (None / False / [] / {} defaults), the
    nine `dates` sub-keys present, `updated` stamped. Unknown keys raise TypeError on purpose.
    `name_en` (str|None, optional — OPTIONAL_ROW_KEYS) is the English display name; `name` stays native.
    STATUSES, SIZE_BUCKETS, BOARDS, size_bucket(usd), derive_status(row, today), validate_row(row)
    (types, enums, real dates, positive prices, id/cc/market agreement; forbidden_keys(obj) /
    is_forbidden_key(k) find fair-value / upside / consensus / rating / target keys at any depth).
    derive_status: dates -> status when the source gave none; dates may ADVANCE a stale source
    status (open -> closed once the close date has passed) but never regress it; listed,
    withdrawn and postponed are terminal and always kept.

Parsers (every one returns None for blanks / "—" / "TBA" / "N/A" instead of raising)
    num(s)    -> float   first number in s; commas (Indian 2,00,000 too), unicode minus, %, x, ×,
                         :1 ratios; scale words after the number: k, thous., mn, MM, bn, tn, Cr/crore
                         (1e7), Lakh/lac (1e5), 千 천 (1e3), 万 萬 만 (1e4), 百万 百萬 백만 (1e6), 千万
                         천만 (1e7), 億 亿 억 (1e8), 十亿 십억 (1e9), 兆 조 (1e12). A CJK compound is
                         summed: "3億5,000万" -> 350,000,000, "1조 2,000억" -> 1.2e12.
    money(s)  -> float   num() after stripping currency tokens ($, US$, HK$, NT$, ₹, Rs., ¥, ₩, €,
                         £, USD, INR, HKD, JPY, KRW, TWD, CNY, RMB, ...). FIRST amount of a range
                         ("Rs.275 to Rs.289" -> 275.0; "1,416.2(OA219.9)" -> 1416.2) — use rng()
                         for bands.
    rng(s)    -> (lo, hi) first two amounts ("17.00-19.00", "₹258 - ₹271", "70,400~90,500",
                         "Rs.258 to Rs.271"); one amount -> (v, v); none -> (None, None)
    date(s, dayfirst=False) -> 'YYYY-MM-DD' | None   first date in s; dates_in(s) -> all of them.
                         ISO (-, /, ., 年月日), 20261016, 16-Oct-2026, 25-SEP-2026, Oct 17, 2025,
                         "Nov. 10, 2026 (Oct. 06, 2026)" (-> Nov 10; dates_in gives both),
                         10/16/2026 vs 17/10/2025 (auto when one field > 12, else dayfirst),
                         ROC 1150525 / 115/05/25 / 115年5月25日 (+1911), epoch ms 1791417600000
                         and epoch s (UTC date); negative / pre-1990 epochs (NYSE's
                         -62135596800000 sentinel) -> None; datetime / date objects pass through.
                         NOT parsed, on purpose (None, never a guessed day): year-less "15-Oct"
                         (ipo_src_in.short_date picks the nearest year), two-digit years
                         ("16-Oct-26": "12-Oct 23:37" would read as 2023), month-only "Mar 2027",
                         impossible days, and words that only start like a month ("Deco 5, 2026").
    pct(a, b)      -> a / b × 100    (GMP ₹85 on a ₹289 band top -> 29.41)
    chg_pct(a, b)  -> (a / b − 1) × 100  (listed ₹171 vs issue ₹167 -> +2.40)
    currency_of(s) -> ISO code hinted by the symbol/code in s, else None

FX
    fx_per_usd(ccy) -> units per USD: common._live_fx (TradingView) first, FX_FALLBACK table
    second (INR 95, HKD 7.8, JPY 158, TWD 32, KRW 1340, CNY 6.7 as of FX_FALLBACK_ASOF; GBP 0.78,
    EUR 0.92, AUD 1.5, SGD 1.33), None when unknown. Which path served each currency is in FX_USED and the
    one-line FX_NOTE (for ipo.json "method"). FX_LIVE=False or env IPO_OFFLINE=1 skips the
    live path (tests). to_usd(v, ccy) -> float | None.

Classification
    gics(text=None, sic=None, nyse_bucket=None) -> one of GICS11 or "Other"; order: NYSE bucket
    (text first for the ambiguous "Consumer Goods"/"Consumer Services"), then SIC range, then
    keywords on the name/industry text. is_spac_sic(sic) (6770 = blank check),
    is_spac_name(name) ("… Acquisition Corp"), is_reit_name(name).
    tv_symbol(exchange, code) -> "NASDAQ:CTY" | "NSE:X" | "HKEX:2636" (leading zeros stripped; an
    all-zero code is None) | "TSE:660A" | "TWSE:7812" | "TPEX:xxxx" | "KRX:005930" | "SSE:688xxx" |
    "SZSE:30xxxx" | "LSE:MTR" | "ASX:OWL" | None. NSE/BSE symbols take TradingView's spelling
    ("M&M" -> NSE:M_M, "BAJAJ-AUTO" -> NSE:BAJAJ_AUTO). Yahoo-style suffixes (.HK .T .KS .TW .SZ .SS
    .NS .BO .L .AX) are understood when exchange is None or names the same country — never against
    a given foreign exchange (NYSE "X.T" stays NYSE:X.T). NYSE American / Arca -> "AMEX:".
    flag(cc) -> regional-indicator emoji ("UK" -> 🇬🇧). MARKET_CC / CC_MARKET / CC_CCY /
    CC_BENCH map the Cockpit's 22 region names to ISO cc, currency and benchmark name.

Storage (all atomic: tmp file in the same directory + os.replace)
    atomic_write_json(path, obj)
    write_snapshot(src_id, rows, status, error=None)  -> data/ipo/<src_id>.json
        {"fetched_at","status","error","rows","n"}; a status="failed" write KEEPS the previous
        rows and their fetched_at (spec §3: a failure keeps the last snapshot) and records
        "failed_at"/"error".
    read_snapshot(src_id, max_age_days=3) -> payload | None (missing, unreadable or older than
        max_age_days by fetched_at; max_age_days=None disables the age check). Adds "age_days".
    append_history(src_id, payload) -> data/ipo/history/<src_id>/<YYYYMMDD>.json (one file per
        day; a later run the same day replaces it). read_history(src_id, days=10) -> [(date, payload)].
    stale_rows(prev_payload, have_ids, want=None, max_age_days=3) -> rows of the previous snapshot
        that tonight's fetch lacks, stamped `_seen_at`: the 3-day rule for ONE failed feed of a
        source whose other feeds delivered (fetch_ipo.carry_failed_feeds, ipo_src_tw's TPEx layer).
    set_data_dir(path) re-points IPO_DIR / RAW_DIR / HISTORY_DIR (tests use a temp dir).

Honesty rules the helpers enforce: no fair-value / upside / consensus / rating fields exist in
ROW; post-listing prices come from TradingView only (nothing here writes a `listing` price).
"""
from __future__ import annotations

import datetime as dt
import gzip
import http.client
import json
import math
import os
import re
import socket
import ssl
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from pathlib import Path

import config

# --------------------------------------------------------------------------- paths
IPO_DIR = config.DATA_DIR / "ipo"
RAW_DIR = IPO_DIR / "raw"
HISTORY_DIR = IPO_DIR / "history"


def set_data_dir(path):
    """Re-point every data path (tests pass a temp dir). Returns the new IPO_DIR."""
    global IPO_DIR, RAW_DIR, HISTORY_DIR
    IPO_DIR = Path(path)
    RAW_DIR = IPO_DIR / "raw"
    HISTORY_DIR = IPO_DIR / "history"
    return IPO_DIR


# --------------------------------------------------------------------------- HTTP
UA_BROWSER = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/129.0.0.0 Safari/537.36")
UA_SEC = "TradingCockpit/1.0 (markets.digantdc.com; research use)"

try:  # the python.org framework build has no system CAs wired up; certifi does (tv_source idiom)
    import certifi
    _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:  # pragma: no cover
    _SSL_CTX = ssl.create_default_context()

_DEFAULT_HEADERS = {
    "User-Agent": UA_BROWSER,
    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "close",
}
_TRANSPORT_ERRORS = (urllib.error.URLError, OSError, http.client.HTTPException,
                     ssl.SSLError, socket.timeout, TimeoutError, ConnectionError)
_META_RE = re.compile(rb'charset=["\']?\s*([A-Za-z0-9_\-]+)', re.I)


class IpoFetchError(Exception):
    """Transport failure after the retry, exhausted request budget, or offline cache miss."""


def _now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def _charset_of(headers) -> str | None:
    ct = ""
    for k, v in (headers or {}).items():
        if str(k).lower() == "content-type":
            ct = str(v)
            break
    m = re.search(r"charset=([\w\-]+)", ct, re.I)
    return m.group(1) if m else None


def _decode(data: bytes, encoding: str | None) -> str:
    if not data:
        return ""
    for enc in (encoding,):
        if enc:
            try:
                return data.decode(enc, errors="replace")
            except LookupError:
                break
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        pass
    m = _META_RE.search(data[:4096])
    if m:
        try:
            return data.decode(m.group(1).decode("ascii"), errors="replace")
        except (LookupError, UnicodeDecodeError):
            pass
    return data.decode("utf-8", errors="replace")


def _inflate(data: bytes, headers) -> bytes:
    enc = ""
    for k, v in (headers or {}).items():
        if str(k).lower() == "content-encoding":
            enc = str(v).lower()
    try:
        if "gzip" in enc or data[:2] == b"\x1f\x8b":
            return gzip.decompress(data)
        if "deflate" in enc:
            try:
                return zlib.decompress(data)
            except zlib.error:
                return zlib.decompress(data, -zlib.MAX_WBITS)
    except (OSError, EOFError, zlib.error):
        pass
    return data


class Resp:
    """One HTTP reply. .status is always set (never raised); .text is decoded lazily once."""

    __slots__ = ("status", "data", "url", "headers", "fetched_at", "from_cache", "encoding", "_text")

    def __init__(self, status, data, url, headers=None, fetched_at=None, from_cache=False,
                 encoding=None):
        self.status = int(status)
        self.data = data or b""
        self.url = url
        self.headers = dict(headers or {})
        self.fetched_at = fetched_at or _now_iso()
        self.from_cache = bool(from_cache)
        self.encoding = encoding or _charset_of(self.headers)
        self._text = None

    @property
    def text(self) -> str:
        if self._text is None:
            self._text = _decode(self.data, self.encoding)
        return self._text

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    def json(self, default=...):
        """json.loads(.text) — BOM-safe; `default` returned instead of raising on non-JSON."""
        try:
            return json.loads(self.text.lstrip("﻿").strip())
        except ValueError:
            if default is not ...:
                return default
            raise

    def __repr__(self):
        return (f"Resp({self.status}, {len(self.data)}B, {self.url!r}"
                f"{', cache' if self.from_cache else ''})")


def _safe_name(s: str) -> str:
    return re.sub(r"[^A-Za-z0-9._\-]+", "_", str(s)).strip("_") or "x"


class Http:
    """Polite fetcher: per-host gap, one retry, status carried, optional raw-cache. See module doc."""

    def __init__(self, min_gap_s=1.5, retries=1, max_requests=None, offline=False,
                 retry_backoff_s=2.0, sleep=time.sleep, urlopen=None, verbose=False,
                 host_fail_limit=2):
        self.min_gap_s = float(min_gap_s)
        self.retries = int(retries)
        self.max_requests = max_requests
        self.offline = bool(offline)
        self.retry_backoff_s = float(retry_backoff_s)
        self._sleep = sleep
        self._urlopen = urlopen or urllib.request.urlopen
        self.verbose = verbose
        self._last_hit: dict[str, float] = {}
        self.n_requests = 0
        self.log: list[dict] = []
        # politeness breaker: a host that rate-limits us (HTTP 429) or fails `host_fail_limit`
        # requests in a row (transport error or 5xx, each after its retry) is left alone for the
        # rest of this run — every later call to it raises IpoFetchError without touching the network
        self.host_fail_limit = max(1, int(host_fail_limit))
        self._host_fail: dict[str, int] = {}
        self.hosts_down: dict[str, str] = {}
        self.budget_refusals = 0                # calls max_requests turned away (never sent)

    def _budget_left(self) -> bool:
        return self.max_requests is None or self.n_requests < int(self.max_requests)

    def _host_failed(self, host, why):
        n = self._host_fail[host] = self._host_fail.get(host, 0) + 1
        if n >= self.host_fail_limit:
            self.hosts_down[host] = f"{n} requests in a row failed, last: {why}"

    # ----- public
    def get(self, url, headers=None, params=None, timeout=25, cache=None, ttl_h=None,
            encoding=None) -> Resp:
        if params:
            sep = "&" if "?" in url else "?"
            url = url + sep + urllib.parse.urlencode(params, doseq=True)
        return self._request("GET", url, None, headers, timeout, cache, ttl_h, encoding)

    def post_json(self, url, body, headers=None, timeout=25, cache=None, ttl_h=None,
                  encoding=None) -> Resp:
        if isinstance(body, (bytes, bytearray)):
            data = bytes(body)
        elif isinstance(body, str):
            data = body.encode("utf-8")
        else:
            data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        hdrs = {"Content-Type": "application/json", "Accept": "application/json"}
        hdrs.update(headers or {})
        return self._request("POST", url, data, hdrs, timeout, cache, ttl_h, encoding)

    def post_form(self, url, fields, headers=None, timeout=25, cache=None, ttl_h=None,
                  encoding=None) -> Resp:
        data = fields.encode("utf-8") if isinstance(fields, str) else \
            urllib.parse.urlencode(fields, doseq=True).encode("utf-8")
        hdrs = {"Content-Type": "application/x-www-form-urlencoded"}
        hdrs.update(headers or {})
        return self._request("POST", url, data, hdrs, timeout, cache, ttl_h, encoding)

    # ----- cache
    @staticmethod
    def _cache_paths(cache, day=None):
        src, key, ext = cache
        day = day or dt.date.today().strftime("%Y%m%d")
        p = RAW_DIR / _safe_name(src) / day / f"{_safe_name(key)}.{str(ext).lstrip('.')}"
        return p, p.with_name(p.name + ".meta.json")

    def _cache_read(self, cache, ttl_h, url, encoding) -> Resp | None:
        if not cache:
            return None
        p, meta_p = self._cache_paths(cache)
        if self.offline:
            src_dir = RAW_DIR / _safe_name(cache[0])
            days = sorted((d for d in src_dir.glob("*") if d.is_dir()), reverse=True) \
                if src_dir.exists() else []
            p = next((d / p.name for d in days if (d / p.name).exists()), None)
            if p is None:
                return None
            meta_p = p.with_name(p.name + ".meta.json")
        elif ttl_h is None or not p.exists():
            return None
        meta = {}
        try:
            meta = json.loads(meta_p.read_text("utf-8")) if meta_p.exists() else {}
        except (OSError, ValueError):
            meta = {}
        fetched_at = meta.get("fetched_at")
        if not self.offline:
            try:
                ts = dt.datetime.fromisoformat(fetched_at).timestamp() if fetched_at \
                    else p.stat().st_mtime
            except (ValueError, OSError):
                ts = p.stat().st_mtime
            if time.time() - ts > float(ttl_h) * 3600:
                return None
        try:
            data = p.read_bytes()
        except OSError:
            return None
        return Resp(meta.get("status", 200), data, meta.get("url", url), meta.get("headers"),
                    fetched_at=fetched_at, from_cache=True, encoding=encoding)

    def _cache_write(self, cache, resp: Resp):
        if not cache or not resp.ok:
            return
        p, meta_p = self._cache_paths(cache)
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            tmp = p.with_name(p.name + f".{os.getpid()}.tmp")
            tmp.write_bytes(resp.data)
            os.replace(tmp, p)
            atomic_write_json(meta_p, {"url": resp.url, "status": resp.status,
                                       "fetched_at": resp.fetched_at,
                                       "headers": {k: v for k, v in resp.headers.items()
                                                   if k.lower() in ("content-type", "last-modified",
                                                                    "etag", "date")}})
        except OSError as e:  # the cache is a convenience, never a failure
            print(f"  ! ipo raw cache write failed for {p}: {e}", file=sys.stderr)

    # ----- core
    def _request(self, method, url, data, headers, timeout, cache, ttl_h, encoding) -> Resp:
        cached = self._cache_read(cache, ttl_h, url, encoding)
        if cached is not None:
            self.log.append({"t": _now_iso(), "method": method, "url": url,
                             "status": cached.status, "ms": 0, "cache": True})
            return cached
        if self.offline:
            raise IpoFetchError(f"offline: no cached copy for {method} {url}")
        host = urllib.parse.urlsplit(url).hostname or url
        if host in self.hosts_down:
            raise IpoFetchError(f"{host} left alone for the rest of this run ({self.hosts_down[host]}) — "
                                f"{method} {url} not sent")
        if not self._budget_left():
            self.budget_refusals += 1
            raise IpoFetchError(f"request budget of {self.max_requests} exhausted ({method} {url})")

        hdrs = dict(_DEFAULT_HEADERS)
        for k, v in (headers or {}).items():      # case-insensitive override
            for dk in [d for d in hdrs if d.lower() == str(k).lower()]:
                del hdrs[dk]
            if v is not None:
                hdrs[k] = v
        last_exc = None
        backoff = max(self.retry_backoff_s, self.min_gap_s)   # a retry's pause also covers the host gap
        for attempt in range(self.retries + 1):
            if attempt == 0:
                wait = self._last_hit.get(host, -1e9) + self.min_gap_s - time.monotonic()
                if wait > 0:
                    self._sleep(wait)
            req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
            self.n_requests += 1
            t0 = time.monotonic()
            status, body, rh = None, b"", {}
            try:
                with self._urlopen(req, timeout=timeout, context=_SSL_CTX) as r:
                    body = r.read()
                    status = getattr(r, "status", None) or r.getcode()
                    rh = dict(r.headers.items()) if hasattr(r, "headers") else {}
            except urllib.error.HTTPError as e:
                status = e.code
                try:
                    body = e.read() or b""
                except Exception:          # noqa: BLE001 — body is optional on an error reply
                    body = b""
                rh = dict(e.headers.items()) if getattr(e, "headers", None) else {}
                # a retry is a request too: never one past the budget (max_requests)
                if 500 <= status < 600 and attempt < self.retries and self._budget_left():
                    self._last_hit[host] = time.monotonic()
                    self._note(method, url, status, t0, retry=True)
                    self._sleep(backoff)
                    continue
            except _TRANSPORT_ERRORS as e:
                last_exc = e
                self._last_hit[host] = time.monotonic()
                again = attempt < self.retries and self._budget_left()
                self._note(method, url, None, t0, retry=again, err=e)
                if again:
                    self._sleep(backoff)
                    continue
                self._host_failed(host, type(e).__name__)
                raise IpoFetchError(f"{method} {url}: {type(e).__name__}: {e}") from e
            self._last_hit[host] = time.monotonic()
            self._note(method, url, status, t0)
            if status == 429:                       # told to slow down: stop asking this host tonight
                self.hosts_down[host] = "HTTP 429 rate limit"
            elif status is not None and 500 <= status < 600:
                self._host_failed(host, f"HTTP {status}")
            else:
                self._host_fail.pop(host, None)
            resp = Resp(status, _inflate(body, rh), url, rh, encoding=encoding)
            self._cache_write(cache, resp)
            return resp
        raise IpoFetchError(f"{method} {url}: {last_exc}")   # pragma: no cover (loop always returns)

    def _note(self, method, url, status, t0, retry=False, err=None):
        rec = {"t": _now_iso(), "method": method, "url": url, "status": status,
               "ms": int((time.monotonic() - t0) * 1000), "cache": False}
        if retry:
            rec["retry"] = True
        if err is not None:
            rec["error"] = f"{type(err).__name__}: {err}"
        self.log.append(rec)
        if self.verbose:
            print(f"  http {method} {status if status is not None else 'ERR'} {rec['ms']}ms "
                  f"{url[:110]}{' (retry)' if retry else ''}", file=sys.stderr)


# --------------------------------------------------------------------------- ROW
STATUSES = ("filed", "approved", "open", "closed", "allotted", "listed", "withdrawn", "postponed")
_STATUS_RANK = {"filed": 0, "approved": 1, "open": 2, "closed": 3, "allotted": 4, "listed": 5}
TERMINAL_STATUSES = ("listed", "withdrawn", "postponed")
DATE_KEYS = ("filed", "approved", "open", "close", "priced", "allot", "grey", "list", "lockup")
NEXT_EVENTS = ("open", "close", "allot", "list", "price", "lockup")
DATE_PRECISIONS = ("day", "week", "tbd")
RANGE_POS = ("above", "within", "below")

# (name, upper bound in USD, exclusive)
SIZE_BUCKETS = (("micro", 50e6), ("small", 250e6), ("mid", 1e9), ("large", 5e9), ("mega", math.inf))

GICS11 = ("Communication Services", "Consumer Discretionary", "Consumer Staples", "Energy",
          "Financials", "Health Care", "Industrials", "Information Technology", "Materials",
          "Real Estate", "Utilities")
SECTORS = GICS11 + ("Other",)

ROW_KEYS = (
    "id", "name", "name_en", "ticker", "tv_symbol", "market", "cc", "exchange", "board", "sector", "industry",
    "status", "status_native", "date_precision", "dates", "next_event",
    "currency", "price_lo", "price_hi", "issue_price",
    "shares_offered", "shares_incl_shoe", "deal_size_lc", "deal_size_usd", "size_bucket",
    "mcap_usd", "fresh_pct", "lot_size", "lot_cost_lc",
    "gmp", "sub", "demand", "pre_price", "range_pos", "listing",
    "is_spac", "is_reit", "lead_managers", "urls", "sources", "updated",
)
# Keys added after v1 (2026-10-13). new_row() always writes them; validate_row() accepts a row that
# lacks them, so a snapshot row saved before the key existed (stale_rows, a kept feed layer) stays valid.
#   name_en  English / Latin display name when a source or TradingView gives one (Taiwan 英文簡稱,
#            38.co.kr 영문표기, the scanner's description); `name` stays the source's native name.
OPTIONAL_ROW_KEYS = ("name_en",)


def _row_defaults() -> dict:
    return {
        "id": None, "name": None, "name_en": None, "ticker": None, "tv_symbol": None, "market": None,
        "cc": None,
        "exchange": None, "board": None, "sector": "Other", "industry": None,
        "status": None, "status_native": None, "date_precision": "tbd",
        "dates": {k: None for k in DATE_KEYS}, "next_event": None,
        "currency": None, "price_lo": None, "price_hi": None, "issue_price": None,
        "shares_offered": None, "shares_incl_shoe": False, "deal_size_lc": None,
        "deal_size_usd": None, "size_bucket": None,
        "mcap_usd": None, "fresh_pct": None, "lot_size": None, "lot_cost_lc": None,
        "gmp": None, "sub": None, "demand": None, "pre_price": None, "range_pos": None,
        "listing": None,
        "is_spac": False, "is_reit": False, "lead_managers": [],
        "urls": {"official": None, "tracker": None}, "sources": [], "updated": None,
    }


def new_row(**kw) -> dict:
    """A §5 ROW with every key present. Unknown keys raise TypeError (catches typos early)."""
    row = _row_defaults()
    unknown = [k for k in kw if k not in row]
    if unknown:
        raise TypeError(f"new_row(): unknown ROW key(s) {unknown}; allowed: {list(ROW_KEYS)}")
    for k, v in kw.items():
        if k == "dates" and isinstance(v, dict):
            bad = [d for d in v if d not in DATE_KEYS]
            if bad:
                raise TypeError(f"new_row(): unknown dates key(s) {bad}; allowed: {list(DATE_KEYS)}")
            row["dates"].update(v)
        elif k == "urls" and isinstance(v, dict):
            row["urls"].update(v)
        else:
            row[k] = v
    if not row["updated"]:
        row["updated"] = _now_iso()
    return row


def size_bucket(usd) -> str | None:
    """micro <$50M · small $50–250M · mid $250M–1B · large $1–5B · mega >$5B; None when unknown."""
    if isinstance(usd, bool):
        return None
    try:
        v = float(usd)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(v) or v <= 0:
        return None
    for name, hi in SIZE_BUCKETS:
        if v < hi:
            return name
    return "mega"           # pragma: no cover


def _as_day(d) -> str | None:
    if d is None:
        return None
    if isinstance(d, dt.datetime):
        return d.date().isoformat()
    if isinstance(d, dt.date):
        return d.isoformat()
    s = str(d).strip()
    if re.match(r"\d{4}-\d{2}-\d{2}(?!\d)", s):
        try:                                     # "2026-13-45" is not a day, whatever its shape
            return dt.date.fromisoformat(s[:10]).isoformat()
        except ValueError:
            return None
    return date(s)


def status_from_dates(dates: dict, today) -> str | None:
    """Status implied by the dates ladder alone (None when no date says anything)."""
    t = _as_day(today)
    d = {k: _as_day((dates or {}).get(k)) for k in DATE_KEYS}
    if d["list"] and d["list"] <= t:
        return "listed"
    if d["allot"] and d["allot"] <= t:
        return "allotted"
    if d["priced"] and d["priced"] <= t:
        return "allotted"            # US: priced, trades next session
    if d["close"] and d["close"] < t:
        return "closed"              # the close day itself still counts as open
    if d["open"] and d["open"] <= t:
        return "open"
    if any(d[k] for k in ("open", "close", "allot", "list", "priced")) or d["approved"]:
        return "approved"            # terms / a date in the future
    if d["filed"]:
        return "filed"
    return None


def derive_status(row: dict, today) -> str:
    """Fill or advance row['status'] from the dates ladder. Terminal statuses are kept.

    - source gave no status      -> the dates' verdict, else 'filed' (pipeline row)
    - listed/withdrawn/postponed -> kept as-is (a listed row stays listed)
    - otherwise the dates may advance a stale status (open -> closed after the close date)
      but never move it backwards.
    Returns the status; also writes it back into row['status'].
    """
    cur = (row.get("status") or "").strip().lower() or None
    if cur in TERMINAL_STATUSES:
        return cur
    by_dates = status_from_dates(row.get("dates") or {}, today)
    if cur is None:
        new = by_dates or "filed"
    elif cur not in _STATUS_RANK:
        new = cur                    # unknown vocabulary: leave it for validate_row to flag
    elif by_dates and _STATUS_RANK.get(by_dates, -1) > _STATUS_RANK[cur]:
        new = by_dates
    else:
        new = cur
    row["status"] = new
    return new


def next_event(row: dict, today) -> dict | None:
    """{'what','date'} for the first dates-ladder event on/after today, else None."""
    t = _as_day(today)
    d = row.get("dates") or {}
    order = (("open", "open"), ("close", "close"), ("priced", "price"), ("allot", "allot"),
             ("list", "list"), ("lockup", "lockup"))
    best = None
    for key, what in order:
        day = _as_day(d.get(key))
        if day and day >= t and (best is None or day < best["date"]):
            best = {"what": what, "date": day}
    return best


_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
BOARDS = ("main", "sme", "gem", "growth", "standard", "prime", "star", "chinext", "kosdaq", "kospi",
          "emerging")                      # spec §5 enum + "kospi" (the Korea lane's main board)
_ID_RE = re.compile(r"^[a-z]{2}:\S{1,80}$")
_CCY_RE = re.compile(r"^[A-Z]{3}$")
_CC_RE = re.compile(r"^[A-Z]{2}$")
_TV_SYMBOL_RE = re.compile(r"^[A-Z0-9_]+:[A-Z0-9][A-Z0-9._\-]*$")
# honesty rule §8: these may never be a KEY anywhere in a row (token match: "operating" is fine;
# camelCase is split first, so "fairValue", "upsidePct" and "targetPrice" are caught too)
FORBIDDEN_KEY_RE = re.compile(r"(?:^|[^a-z])(?:fair[_ ]?value|upside|consensus|ratings?|price[_ ]?target|"
                              r"target[_ ]?price|target)(?:[^a-z]|$)")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def is_forbidden_key(key) -> bool:
    """True for a fair-value / upside / consensus / rating / target key in any spelling."""
    return bool(FORBIDDEN_KEY_RE.search(_CAMEL_RE.sub("_", str(key)).lower()))


def reads_as_name(s) -> bool:
    """True when an English short name reads as a company name and not as a symbol: five characters
    or more, or more than one word ("TAHO Pharma", "Nytex", "Hong-Wei"). "GS", "AMC", "SBI", "QBIC",
    "H2U" do not — as a deal's display name they read as the ticker of another company (Taiwan's
    exchanges publish only this short form; TPEx's own field name for it is "Symbol")."""
    t = " ".join(str(s or "").split())
    return len(t) >= 5 or " " in t


# A prediction-market question that pays when the IPO does NOT happen ("Will Oura not IPO before
# January 2027?", a bucket set's "No IPO by December 31, 2027", "… remain private through 2026").
# Its Yes price is the chance of no listing, so in an odds list it reads the wrong way round: the
# pre-IPO source leaves such a market out and build_ipo drops any that still arrives.
_NEGATED_IPO_RE = re.compile(
    r"\b(?:not|never|won['\u2019]?t|doesn['\u2019]?t|fails?\s+to)\s+(?:\w+\s+){0,3}?"
    r"(?:IPO|go(?:es)?\s+public|list(?:s|ed)?\b)"
    r"|\bno\s+IPO\b|\bIPO\s+(?:does\s+|will\s+)?not\b|\b(?:stays?|remains?|still(?:\s+be)?)\s+private\b", re.I)


def negated_ipo_question(*texts) -> bool:
    """True when any of the texts asks whether an IPO will NOT happen (see _NEGATED_IPO_RE)."""
    return any(_NEGATED_IPO_RE.search(str(t or "")) for t in texts)


def forbidden_keys(obj, path="row") -> list[str]:
    """Paths of every forbidden key at any depth of a row / entry (lists are walked too)."""
    out = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if is_forbidden_key(k):
                out.append(f"{path}.{k}")
            else:
                out.extend(forbidden_keys(v, f"{path}.{k}"))
    elif isinstance(obj, (list, tuple)):
        for x in obj:
            out.extend(forbidden_keys(x, path))
    return out


def _is_day(v) -> bool:
    if not (isinstance(v, str) and _DAY_RE.match(v)):
        return False
    try:
        dt.date.fromisoformat(v)
        return True
    except ValueError:
        return False


def _is_num(v) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def validate_row(row: dict) -> list[str]:
    """Contract problems as human-readable strings (empty list = valid).

    Every check is on a value that is PRESENT (None stays allowed wherever §5 allows it): key set,
    enums, real calendar dates, string / number / int / bool types (a bool is never a number, NaN
    and inf never pass, prices are positive, a band is low <= high), id shape `cc:code`, cc
    matching the market, an `EXCH:CODE` TradingView symbol, and no forbidden key at any depth."""
    probs = []
    if not isinstance(row, dict):
        return ["row is not a dict"]
    missing = [k for k in ROW_KEYS if k not in row and k not in OPTIONAL_ROW_KEYS]
    if missing:
        probs.append(f"missing keys {missing}")
    extra = [k for k in row if k not in ROW_KEYS and k != SEEN_KEY]     # SEEN_KEY: see stale_rows()
    if extra:
        probs.append(f"unknown keys {extra}")
    rid, cc = row.get("id"), row.get("cc")
    if not rid:
        probs.append("id empty")
    elif not (isinstance(rid, str) and _ID_RE.match(rid)):
        probs.append(f"id {rid!r} not 'cc:code'")
    elif isinstance(cc, str) and rid[:2] != cc.lower() and {rid[:2], cc.lower()} != {"uk", "gb"}:
        probs.append(f"id {rid!r} does not start with cc {cc!r}")
    if not (isinstance(row.get("name"), str) and row["name"].strip()):
        probs.append("name empty" if not row.get("name") else "name not a string")
    for k in ("name_en", "ticker", "tv_symbol", "exchange", "industry", "status_native", "currency", "cc",
              "updated"):
        v = row.get(k)
        if v is not None and not (isinstance(v, str) and v.strip()):
            probs.append(f"{k}={v!r} not a non-empty string")
    if isinstance(row.get("tv_symbol"), str) and not _TV_SYMBOL_RE.match(row["tv_symbol"]):
        probs.append(f"tv_symbol {row['tv_symbol']!r} not EXCH:CODE")
    if isinstance(cc, str) and not _CC_RE.match(cc):
        probs.append(f"cc {cc!r} not a 2-letter code")
    if isinstance(row.get("currency"), str) and not _CCY_RE.match(row["currency"]):
        probs.append(f"currency {row['currency']!r} not an ISO code")
    if row.get("board") is not None and row.get("board") not in BOARDS:
        probs.append(f"board {row.get('board')!r}")
    if row.get("status") not in STATUSES:
        probs.append(f"status {row.get('status')!r} not in STATUSES")
    if row.get("date_precision") not in DATE_PRECISIONS:
        probs.append(f"date_precision {row.get('date_precision')!r}")
    if row.get("sector") not in SECTORS:
        probs.append(f"sector {row.get('sector')!r} not GICS-11/Other")
    if row.get("size_bucket") not in (None,) + tuple(b for b, _ in SIZE_BUCKETS):
        probs.append(f"size_bucket {row.get('size_bucket')!r}")
    if row.get("range_pos") not in (None,) + RANGE_POS:
        probs.append(f"range_pos {row.get('range_pos')!r}")
    dates = row.get("dates")
    if not isinstance(dates, dict):
        probs.append("dates not a dict")
    else:
        for k in DATE_KEYS:
            if k not in dates:
                probs.append(f"dates.{k} missing")
            elif dates[k] is not None and not _is_day(dates[k]):
                probs.append(f"dates.{k}={dates[k]!r} not YYYY-MM-DD")
        for k in dates:
            if k not in DATE_KEYS:
                probs.append(f"dates.{k} unknown")
    ne = row.get("next_event")
    if ne is not None and (not isinstance(ne, dict) or ne.get("what") not in NEXT_EVENTS
                           or not _is_day(ne.get("date"))):
        probs.append(f"next_event {ne!r}")
    for k in ("price_lo", "price_hi", "issue_price", "deal_size_lc", "deal_size_usd", "mcap_usd",
              "fresh_pct", "lot_cost_lc"):
        v = row.get(k)
        if v is None:
            continue
        if not _is_num(v):
            probs.append(f"{k}={v!r} not numeric")
        elif v < 0 or (v == 0 and k in ("price_lo", "price_hi", "issue_price", "lot_cost_lc")):
            probs.append(f"{k}={v!r} not positive")
    lo, hi = row.get("price_lo"), row.get("price_hi")
    if _is_num(lo) and _is_num(hi) and lo > hi:
        probs.append(f"price_lo {lo!r} above price_hi {hi!r}")
    if _is_num(row.get("fresh_pct")) and not 0 <= row["fresh_pct"] <= 100:
        probs.append(f"fresh_pct={row['fresh_pct']!r} outside 0-100")
    for k in ("shares_offered", "lot_size"):
        v = row.get(k)
        if v is not None and not (isinstance(v, int) and not isinstance(v, bool)):
            probs.append(f"{k}={v!r} not int")
        elif v is not None and v <= 0:
            probs.append(f"{k}={v!r} not positive")
    for k in ("shares_incl_shoe", "is_spac", "is_reit"):
        if not isinstance(row.get(k), bool):
            probs.append(f"{k} not bool")
    for k in ("lead_managers", "sources"):
        if not isinstance(row.get(k), list):
            probs.append(f"{k} not a list")
        elif any(not (isinstance(x, str) and x.strip()) for x in row[k]):
            probs.append(f"{k} holds a non-string")
    for k in ("gmp", "sub", "demand", "pre_price", "listing"):
        if row.get(k) is not None and not isinstance(row.get(k), dict):
            probs.append(f"{k} not a dict/None")
    urls = row.get("urls")
    if not isinstance(urls, dict) or "official" not in urls or "tracker" not in urls:
        probs.append("urls needs official+tracker")
    elif any(v is not None and not isinstance(v, str) for v in urls.values()):
        probs.append("urls holds a non-string")
    market = row.get("market")
    if market and market not in MARKET_CC:
        probs.append(f"market {market!r} not a Cockpit region")
    elif market and isinstance(cc, str) and cc != MARKET_CC[market] and not (market == "UK" and cc == "UK"):
        probs.append(f"cc {cc!r} is not market {market!r}")
    for path in forbidden_keys(row):
        probs.append(f"forbidden field {path.split('.', 1)[1]}")
    return probs


# --------------------------------------------------------------------------- parsers
_NULLS = {"", "-", "—", "–", "--", "n/a", "na", "n.a.", "nil", "null", "none", "tba", "tbd",
          "nan", "not available", "pending", "n.a", "undefined", "#n/a"}
_CCY_SYMBOLS = re.compile(r"(?:US\$|HK\$|NT\$|A\$|S\$|C\$|R\$|₹|\$|¥|￥|€|£|₩|₫|₱|฿)")
_CCY_CODES = re.compile(r"(?i)(?<![A-Za-z])(?:Rs\.?|INR|USD|HKD|JPY|KRW|TWD|CNY|RMB|SGD|AUD|GBP|GBX|"
                        r"EUR|CAD|CHF|SEK|NOK|DKK|PLN|THB|IDR|MYR|PHP|VND)(?![A-Za-z])")
_CJK_CCY = re.compile(r"(?:元|円|원|圓)")
_NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?(?:[eE][-+]?\d+)?|\.\d+")
_MULT = [  # longest first; latin tokens need a word boundary, CJK/Hangul do not
    (r"crores?", 1e7), (r"cr", 1e7), (r"lakhs?", 1e5), (r"lacs?", 1e5),
    (r"trillions?", 1e12), (r"tn", 1e12), (r"billions?", 1e9), (r"bln", 1e9), (r"bn", 1e9),
    (r"millions?", 1e6), (r"mln", 1e6), (r"mn", 1e6), (r"mm", 1e6), (r"thousands?", 1e3), (r"thous\.?", 1e3),
    (r"k", 1e3), (r"m", 1e6), (r"b", 1e9), (r"t", 1e12),
]
_MULT_RE = re.compile(r"^(?:" + "|".join(p for p, _ in _MULT) + r")(?![A-Za-z])", re.I)
_MULT_VAL = [(re.compile(r"^(?:" + p + r")(?![A-Za-z])", re.I), m) for p, m in _MULT]
# CJK / Hangul scale words, longest first so 百万 (1e6) is never read as a bare 万 after a stray 百
_CJK_MULT = (("百万", 1e6), ("百萬", 1e6), ("千万", 1e7), ("千萬", 1e7), ("十亿", 1e9), ("十億", 1e9),
             ("백만", 1e6), ("천만", 1e7), ("십억", 1e9),
             ("万", 1e4), ("萬", 1e4), ("亿", 1e8), ("億", 1e8), ("兆", 1e12),
             ("억", 1e8), ("조", 1e12), ("만", 1e4), ("천", 1e3), ("千", 1e3))


def _cjk_mult(rest: str):
    """(multiplier, token) of the CJK scale word `rest` starts with, else (None, None)."""
    for tok, mv in _CJK_MULT:
        if rest.startswith(tok):
            return mv, tok
    return None, None


def _clean_numeric_text(s: str) -> str:
    s = str(s).replace(" ", " ").replace("−", "-").replace("‑", "-")
    s = _CCY_SYMBOLS.sub(" ", s)
    s = _CCY_CODES.sub(" ", s)
    s = _CJK_CCY.sub(" ", s)
    return s


def _numbers(s: str):
    """Yield (value, start, end, cjk_mult, unit_end) for every number in s with its trailing scale
    word applied. cjk_mult is the CJK scale it carried (else None); unit_end the offset after it."""
    text = _clean_numeric_text(s)
    for m in _NUM_RE.finditer(text):
        raw = m.group(0).replace(",", "")
        if raw.endswith("."):
            raw = raw[:-1]
        try:
            v = float(raw)
        except ValueError:
            continue
        # sign: a '-' directly before the number (spaces allowed) that is not a range separator
        before = text[:m.start()].rstrip()
        prev_num_end = None
        for pm in _NUM_RE.finditer(text[:m.start()]):
            prev_num_end = pm.end()
        if before.endswith("-") and (prev_num_end is None
                                     or text[prev_num_end:m.start()].strip() != "-"):
            v = -v
        elif before.endswith("(") and text[m.end():].lstrip().startswith(")") and \
                before.strip() == "(" :
            v = -v
        tail = text[m.end():]
        rest = tail.lstrip()
        mult, cjk, unit_end = 1.0, None, m.end()
        for cre, mv in _MULT_VAL:
            if cre.match(rest):
                mult = mv
                break
        else:
            mv, tok = _cjk_mult(rest)
            if mv:
                mult = cjk = mv
                unit_end = m.end() + (len(tail) - len(rest)) + len(tok)
        if mult != 1.0:
            v = float(f"{v * mult:.12g}")      # 852.18 × 1e7 -> 8521800000.0, not ...99.999999
        yield v, m.start(), m.end(), cjk, unit_end


def _first_amount(s: str) -> float | None:
    """First number of s; a CJK compound amount is summed ("3億5,000万" -> 350,000,000,
    "1조 2,000억" -> 1.2e12): the next number joins while it follows the previous scale word
    directly, carries a strictly smaller CJK scale and is itself below the step between the two."""
    vals = list(_numbers(s))
    if not vals:
        return None
    total, _, _, scale, end = vals[0]
    if scale is None or total < 0:
        return total
    text = _clean_numeric_text(s)
    for v, start, _, nscale, nend in vals[1:]:
        if nscale is None or nscale >= scale or text[end:start].strip() or not 0 <= v < scale:
            break
        total, scale, end = float(f"{total + v:.12g}"), nscale, nend
    return total


def _is_null(s) -> bool:
    if s is None:
        return True
    if isinstance(s, float) and math.isnan(s):
        return True
    return isinstance(s, str) and s.strip().lower() in _NULLS


def num(s) -> float | None:
    """First number in s (see module doc for the grammar). None for blanks / non-numbers."""
    if isinstance(s, bool):
        return None
    if isinstance(s, (int, float)):
        return None if (isinstance(s, float) and not math.isfinite(s)) else float(s)
    if _is_null(s):
        return None
    return _first_amount(str(s))


def money(s) -> float | None:
    """First amount in s with currency tokens ignored (₹852.18 Cr -> 8521800000.0)."""
    return num(s)


def rng(s):
    """(lo, hi): first two amounts; one amount -> (v, v); nothing -> (None, None)."""
    if isinstance(s, (int, float)) and not isinstance(s, bool):
        v = num(s)
        return (v, v)
    if isinstance(s, (tuple, list)) and len(s) == 2:
        return (num(s[0]), num(s[1]))
    if _is_null(s):
        return (None, None)
    vals = list(_numbers(str(s)))
    if not vals:
        return (None, None)
    if len(vals) == 1:
        return (vals[0][0], vals[0][0])
    lo, hi = vals[0][0], vals[1][0]
    # "10,000 - 15,000 Cr": a scale word only after the second amount applies to both
    text = _clean_numeric_text(str(s))
    tail = text[vals[1][2]:].lstrip()
    head = text[vals[0][2]:vals[1][1]].strip()
    if (_MULT_RE.match(tail) or _cjk_mult(tail)[0]) and not (_MULT_RE.match(head) or _cjk_mult(head)[0]):
        scaled_hi = hi
        raw_hi = float(_NUM_RE.search(text[vals[1][1]:vals[1][2]]).group(0).replace(",", ""))
        if raw_hi:
            lo = round(lo * (scaled_hi / raw_hi), 6)
    return (lo, hi)


def pct(a, b, nd=2) -> float | None:
    """a / b × 100 (GMP ₹85 on ₹289 -> 29.41). None when a or b is missing or b == 0."""
    a, b = num(a), num(b)
    if a is None or b is None or b == 0:
        return None
    return round(a / b * 100.0, nd)


def chg_pct(a, b, nd=2) -> float | None:
    """(a / b − 1) × 100: a return or premium (171 vs 167 -> 2.4)."""
    a, b = num(a), num(b)
    if a is None or b is None or b == 0:
        return None
    return round((a / b - 1.0) * 100.0, nd)


_CCY_HINTS = (
    ("HK$", "HKD"), ("HKD", "HKD"), ("NT$", "TWD"), ("TWD", "TWD"), ("US$", "USD"), ("USD", "USD"),
    ("S$", "SGD"), ("SGD", "SGD"), ("A$", "AUD"), ("AUD", "AUD"), ("C$", "CAD"), ("CAD", "CAD"),
    ("₹", "INR"), ("Rs.", "INR"), ("Rs ", "INR"), ("INR", "INR"), ("Lakh", "INR"), ("Cr", "INR"),
    ("₩", "KRW"), ("KRW", "KRW"), ("원", "KRW"), ("백만", "KRW"), ("억", "KRW"),
    ("RMB", "CNY"), ("CNY", "CNY"), ("元", "CNY"), ("亿", "CNY"), ("JPY", "JPY"), ("円", "JPY"),
    ("億", "JPY"), ("¥", "JPY"), ("￥", "JPY"), ("€", "EUR"), ("EUR", "EUR"), ("£", "GBP"),
    ("GBP", "GBP"), ("GBX", "GBX"), ("$", "USD"),
)


def currency_of(s) -> str | None:
    """ISO code hinted by a currency symbol/word in s ("HK$3,919" -> HKD, "$12" -> USD)."""
    if not isinstance(s, str) or not s.strip():
        return None
    for tok, code in _CCY_HINTS:
        if tok.isalpha():
            if re.search(r"(?<![A-Za-z])" + re.escape(tok) + r"(?![A-Za-z])", s):
                return code
        elif tok in s:
            return code
    return None


# ----- dates
_MONTHS = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6, "jul": 7, "aug": 8,
           "sep": 9, "sept": 9, "oct": 10, "nov": 11, "dec": 12}
_DATE_RE = re.compile(r"""
    (?P<iso>(?<!\d)(?P<iy>\d{4})[-/.年](?P<im>\d{1,2})[-/.月](?P<id>\d{1,2})日?(?!\d))
  | (?P<roc>(?<!\d)(?P<ry>1[0-2]\d)[-/.年](?P<rm>\d{1,2})[-/.月](?P<rd>\d{1,2})日?(?!\d))
  | (?P<dmy>(?<!\d)(?P<na>\d{1,2})[/\-.](?P<nb>\d{1,2})[/\-.](?P<ny>\d{4})(?!\d))
  | (?P<dmon>(?<![A-Za-z\d])(?<!\d\.)(?P<dd>\d{1,2})(?:st|nd|rd|th)?[\s\-/.]*(?P<dmn>[A-Za-z]{3,9})\.?,?[\s\-/.]*(?P<dy>\d{4})(?!\d))
  | (?P<mond>(?<![A-Za-z])(?P<mmn>[A-Za-z]{3,9})(?:\.\s*|\s+)(?P<md>\d{1,2})(?:st|nd|rd|th)?(?:,\s*|\s+)(?P<my>\d{4})(?!\d))
  | (?P<ymd8>(?<![\d.])(?P<ey>(?:19|20)\d{2})(?P<em>0[1-9]|1[0-2])(?P<ed>0[1-9]|[12]\d|3[01])(?![\d.]))
  | (?P<roc7>(?<![\d.])(?P<sy>1[0-2]\d)(?P<sm>0[1-9]|1[0-2])(?P<sd>0[1-9]|[12]\d|3[01])(?![\d.]))
  | (?P<epoch>(?<![\d.\-])(?P<ep>\d{10}|\d{12,13})(?![\d.]))
""", re.X)


def _mk_day(y, m, d) -> str | None:
    try:
        y, m, d = int(y), int(m), int(d)
        if not 1990 <= y <= 2100:
            return None
        return dt.date(y, m, d).isoformat()
    except (TypeError, ValueError):
        return None


def _epoch_day(v: float) -> str | None:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    if v >= 1e11:            # milliseconds
        v = v / 1000.0
    if not 631152000 <= v <= 4133980800:   # 1990-01-01 .. 2101-01-01, kills the 0001 sentinel
        return None
    return dt.datetime.fromtimestamp(v, tz=dt.timezone.utc).date().isoformat()


def dates_in(s, dayfirst=False) -> list[str]:
    """Every date found in s as 'YYYY-MM-DD', in order of appearance (see module doc)."""
    if s is None or isinstance(s, bool):
        return []
    if isinstance(s, dt.datetime):
        return [s.date().isoformat()]
    if isinstance(s, dt.date):
        return [s.isoformat()]
    if isinstance(s, (int, float)):
        if isinstance(s, float) and not math.isfinite(s):
            return []
        v = int(s)
        if v < 0:
            return []
        if 1000000 <= v <= 1299999:                       # ROC yyymmdd
            d = _mk_day(v // 10000 + 1911, v // 100 % 100, v % 100)
            return [d] if d else []
        if 19000101 <= v <= 21001231:                     # yyyymmdd
            d = _mk_day(v // 10000, v // 100 % 100, v % 100)
            return [d] if d else []
        d = _epoch_day(v)
        return [d] if d else []
    text = str(s).strip()
    if text.lower() in _NULLS:
        return []
    out = []
    for m in _DATE_RE.finditer(text):
        k = m.lastgroup
        day = None
        if k == "iso":
            day = _mk_day(m.group("iy"), m.group("im"), m.group("id"))
        elif k == "roc":
            day = _mk_day(int(m.group("ry")) + 1911, m.group("rm"), m.group("rd"))
        elif k == "dmy":
            a, b, y = int(m.group("na")), int(m.group("nb")), m.group("ny")
            if a > 12 and b <= 12:
                day = _mk_day(y, b, a)
            elif b > 12 and a <= 12:
                day = _mk_day(y, a, b)
            elif dayfirst:
                day = _mk_day(y, b, a)
            else:
                day = _mk_day(y, a, b)
        elif k == "dmon":
            mon = _month_num(m.group("dmn"))
            if mon:
                day = _mk_day(m.group("dy"), mon, m.group("dd"))
        elif k == "mond":
            mon = _month_num(m.group("mmn"))
            if mon:
                day = _mk_day(m.group("my"), mon, m.group("md"))
        elif k == "ymd8":
            day = _mk_day(m.group("ey"), m.group("em"), m.group("ed"))
        elif k == "roc7":
            day = _mk_day(int(m.group("sy")) + 1911, m.group("sm"), m.group("sd"))
        elif k == "epoch":
            day = _epoch_day(int(m.group("ep")))
        if day:
            out.append(day)
    return out


_FULL_MONTHS = ("january", "february", "march", "april", "may", "june", "july", "august",
                "september", "october", "november", "december", "sept")


def _full_month(w: str) -> bool:
    return any(fm.startswith(w) for fm in _FULL_MONTHS)


def _month_num(word) -> int | None:
    """Month number of an English month word: a 3-letter abbreviation, "Sept", or a prefix of the
    full name ("Octob", "November"). "Deco", "Mart", "Junk" and "Octopus" are not months."""
    w = str(word or "").lower()
    if len(w) == 3:
        return _MONTHS.get(w)
    return _MONTHS.get(w[:3]) if _full_month(w) else None


def date(s, dayfirst=False) -> str | None:
    """First date in s as 'YYYY-MM-DD', else None. dayfirst resolves ambiguous d/m/y vs m/d/y."""
    found = dates_in(s, dayfirst=dayfirst)
    return found[0] if found else None


def today_str(today=None) -> str:
    return _as_day(today) if today else dt.date.today().isoformat()


# --------------------------------------------------------------------------- FX
# Last-resort rates (only when TradingView gives nothing AND build_ipo has no live rate from the last
# 7 days). The six v1 currencies were re-set on 2026-10-13 to that day's live FX_IDC crosses, rounded
# (INR 95.2, HKD 7.85, JPY 158.2, TWD 32.1, KRW 1342, CNY 6.69): the first table had INR 84 / CNY 7.2 /
# JPY 150, which mis-sized India by 12% and China by 7% on a TradingView outage. Refresh when a rate
# has drifted more than ~5% (build_ipo's method line says whenever the table was used).
FX_FALLBACK_ASOF = "2026-10-13"
FX_FALLBACK = {"USD": 1.0, "INR": 95.0, "HKD": 7.8, "JPY": 158.0, "TWD": 32.0, "KRW": 1340.0,
               "CNY": 6.7, "GBP": 0.78, "EUR": 0.92, "AUD": 1.5, "SGD": 1.33}
FX_LIVE = True                 # tests set False; env IPO_OFFLINE=1 has the same effect
FX_USED: dict[str, str] = {}   # ccy -> "live" | "table" | "missing"
FX_NOTE = "FX: nothing looked up yet"
_FX_CACHE: dict[str, float | None] = {}


def _common_live_fx(ccy: str):
    """Raw hook: common._live_fx(ccy) (TradingView FX_IDC). Tests replace _LIVE_FX_FN."""
    import contextlib
    import io
    import common                                       # pandas/numpy — lazy on purpose
    with contextlib.redirect_stderr(io.StringIO()):       # we print our own fallback note
        return common._live_fx(ccy)


_LIVE_FX_FN = _common_live_fx


def _live_fx(ccy: str) -> float | None:
    """Live units per USD via _LIVE_FX_FN, or None. Never trusts common's 1.0 'no rate' sentinel."""
    try:
        r = _LIVE_FX_FN(ccy)
    except Exception:                                   # noqa: BLE001 transport / import only
        return None
    try:
        r = float(r)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(r) or r <= 0 or r == 1.0:
        return None
    return r


def _refresh_fx_note():
    global FX_NOTE
    parts = []
    for how, label in (("live", "live (TradingView FX_IDC)"), ("table", "table fallback"),
                       ("missing", "missing")):
        ccys = sorted(c for c, h in FX_USED.items() if h == how)
        if ccys:
            if how == "missing":
                parts.append(f"{label}: {', '.join(ccys)}")
            else:
                parts.append(f"{label}: " + ", ".join(
                    f"{c} {_FX_CACHE[c]:g}" for c in ccys if _FX_CACHE.get(c) is not None))
    FX_NOTE = "FX per USD — " + ("; ".join(parts) if parts else "nothing looked up yet")


def fx_per_usd(ccy) -> float | None:
    """Units of ccy per 1 USD. Live TradingView cross first, FX_FALLBACK second, None if unknown."""
    c = (ccy or "USD").strip().upper()
    if c in ("USD", "US$", "$"):
        return 1.0
    if c in ("GBX", "GBP PENCE", "PENCE"):
        g = fx_per_usd("GBP")
        return g * 100.0 if g else None
    if c in _FX_CACHE:
        return _FX_CACHE[c]
    rate, how = None, "missing"
    if FX_LIVE and not os.environ.get("IPO_OFFLINE"):
        rate = _live_fx(c)
        if rate:
            how = "live"
    if rate is None and c in FX_FALLBACK:
        rate, how = FX_FALLBACK[c], "table"
    _FX_CACHE[c] = rate
    FX_USED[c] = how
    _refresh_fx_note()
    return rate


def to_usd(v, ccy) -> float | None:
    """v (in ccy) converted to USD at fx_per_usd(ccy); None when either is missing."""
    v = num(v)
    if v is None:
        return None
    fx = fx_per_usd(ccy)
    if not fx:
        return None
    return v / fx


def reset_fx_cache():
    """Forget looked-up rates (tests; a long process wanting a fresh cross)."""
    _FX_CACHE.clear()
    FX_USED.clear()
    _refresh_fx_note()


# --------------------------------------------------------------------------- classification
_NYSE_BUCKETS = {
    "technology": "Information Technology", "healthcare": "Health Care", "health care": "Health Care",
    "financial": "Financials", "financials": "Financials", "financial services": "Financials",
    "energy": "Energy", "oil & gas": "Energy", "oil and gas": "Energy",
    "industrials": "Industrials", "industrial": "Industrials", "industrial goods": "Industrials",
    "basic materials": "Materials", "materials": "Materials", "utilities": "Utilities",
    "telecommunications": "Communication Services", "communication services": "Communication Services",
    "media": "Communication Services", "real estate": "Real Estate",
    "consumer goods": "Consumer Staples", "consumer staples": "Consumer Staples",
    "consumer services": "Consumer Discretionary", "consumer discretionary": "Consumer Discretionary",
    "consumer cyclical": "Consumer Discretionary", "consumer defensive": "Consumer Staples",
    "spac": "Financials", "blank check": "Financials",
}
_NYSE_AMBIGUOUS = {"consumer goods", "consumer services"}

# narrow ranges first, then the broad SIC divisions
_SIC_MAP = (
    (6770, 6770, "Financials"),                      # blank checks (SPAC)
    (6798, 6798, "Real Estate"),                     # REITs
    (6500, 6599, "Real Estate"),
    (2833, 2836, "Health Care"), (3841, 3851, "Health Care"), (8000, 8099, "Health Care"),
    (8731, 8731, "Health Care"), (5122, 5122, "Health Care"),
    (3570, 3579, "Information Technology"), (3661, 3679, "Information Technology"),
    (3820, 3829, "Information Technology"), (3861, 3861, "Information Technology"),
    (7370, 7379, "Information Technology"), (5045, 5045, "Information Technology"),
    (5065, 5065, "Information Technology"),
    (2711, 2741, "Communication Services"), (4812, 4899, "Communication Services"),
    (7310, 7319, "Communication Services"), (7800, 7841, "Communication Services"),
    (2840, 2844, "Consumer Staples"), (5140, 5149, "Consumer Staples"), (5180, 5182, "Consumer Staples"),
    (5411, 5499, "Consumer Staples"), (5912, 5912, "Consumer Staples"),
    (100, 999, "Consumer Staples"), (2000, 2199, "Consumer Staples"),
    (3630, 3639, "Consumer Discretionary"), (3651, 3652, "Consumer Discretionary"),
    (3711, 3716, "Consumer Discretionary"), (3751, 3751, "Consumer Discretionary"),
    (3873, 3873, "Consumer Discretionary"), (3911, 3915, "Consumer Discretionary"),
    (3942, 3949, "Consumer Discretionary"), (7011, 7011, "Consumer Discretionary"),
    (7200, 7299, "Consumer Discretionary"), (7500, 7699, "Consumer Discretionary"),
    (7900, 7999, "Consumer Discretionary"), (8200, 8299, "Consumer Discretionary"),
    (2200, 2399, "Consumer Discretionary"), (2500, 2599, "Consumer Discretionary"),
    (3100, 3199, "Consumer Discretionary"), (5200, 5999, "Consumer Discretionary"),
    (1221, 1241, "Energy"), (1311, 1389, "Energy"), (2900, 2999, "Energy"),
    (4950, 4959, "Industrials"), (4900, 4999, "Utilities"),
    (1000, 1499, "Materials"), (2400, 2499, "Materials"), (2600, 2699, "Materials"),
    (2800, 2899, "Materials"), (3000, 3099, "Materials"), (3200, 3399, "Materials"),
    (1500, 1799, "Industrials"), (3400, 3599, "Industrials"), (3600, 3699, "Industrials"),
    (3700, 3799, "Industrials"), (3800, 3899, "Industrials"), (3900, 3999, "Industrials"),
    (4000, 4799, "Industrials"), (5000, 5199, "Industrials"), (7300, 7399, "Industrials"),
    (8100, 8199, "Industrials"), (8700, 8999, "Industrials"),
    (6000, 6799, "Financials"),
)

# (sector, regex) checked in order; the first hit wins, so the specific go before the generic
_KEYWORDS = (
    ("Real Estate", r"\breits?\b|real[ -]?estate|\brealty\b|propert(?:y|ies)\b|\bestates?\b|home ?build|"
                    r"residential|\bhousing\b|land develop"),
    ("Health Care", r"pharma|\bbio(?:tech|pharm|logic|science|med|-)|\bbio\b|therapeut|medic|medtech|"
                    r"health|hospital(?!ity)|clinic|diagnos|\bdrugs?\b|vaccine|life ?science|dental|surgical|"
                    r"oncolog|genomic|\blabs?\b|laborator|wellness|nutraceut|ophthalm|orthop|"
                    r"\bcare\b|biolog"),
    ("Utilities", r"\butilit|power gen|power (?:grid|supply|transmission|distribution)|\bsolar\b|"
                  r"renewable|wind (?:energy|power|farm)|\bhydro|green energy|clean energy|"
                  r"water (?:supply|utility|works)|gas distribution|electric(?:ity)? (?:supply|utility|"
                  r"distribution)|\bpower\b"),
    ("Energy", r"\boil\b|\bgas\b|petrol|petrochem|\benergy\b|\bcoal\b|\blng\b|refin(?:ery|ing)|drilling|"
               r"oilfield|pipeline|upstream|exploration"),
    ("Information Technology", r"software|semi-?conductor|\bchips?\b|\bsaas\b|\bcloud\b|data ?cent|"
                               r"(?-i:\bIT\b)|information technology|technolog|\btech\b|computer|hardware|"
                               r"digital|\bai\b|artificial intelligence|sensor|optical|optoelectron|\bpcb\b|"
                               r"circuit|\bdisplay|(?-i:\bLED\b)|storage|electronic|electron|\bchip|"
                               r"photonic|\blaser|\bautomation\b|\bsmart\b|\bapp\b|\bcyber"),
    ("Communication Services", r"telecom|telecommunication|\bmedia\b|broadcast|entertainment|\bgam(?:e|ing)\b|"
                               r"advertis|publish|\bsocial\b|streaming|\bfilms?\b|\bmusic\b|wireless|"
                               r"internet|interactive|\bnews\b|\btv\b|television|\bvideo\b|content"),
    ("Financials", r"\bbanks?\b|banking|financ|insur|asset manag|wealth|capital market|securities|"
                   r"brokerage|\bbroker|lending|\bnbfc\b|microfinance|\bcredit\b|fintech|payment|"
                   r"\bexchange\b|acquisition corp|acquisition co\b|\bspac\b|blank check|mutual fund|"
                   r"leasing|\bloans?\b|investment|\bcapital\b|\bfund\b|\bholdings? (?:corp|ltd|limited)\b"),
    ("Materials", r"chemic|\bsteel|\bmetal|mining|\bmineral|cement|\bpaper\b|packag|\bglass\b|"
                  r"alumin|copper|\bgold\b|lithium|fertili[sz]|agrochem|plastic|polymer|\balloy|"
                  r"\bforest|lumber|pigment|\bdyes?\b|\bresin|\bores?\b|\bzinc\b|\biron\b|graphite|rare earth"),
    ("Industrials", r"construct|infrastructure|engineer|machin|industrial|aerospace|defen[cs]e|airline|"
                    r"aviation|logistic|shipping|transport|\brail|freight|\bports?\b|marine|"
                    r"electrical equip|capital goods|building (?:product|material)|staffing|consult|"
                    r"security service|\bwaste\b|environmental|\bcables?\b|\bwires?\b|\bpumps?\b|"
                    r"bearing|\btools?\b|manufactur|equipment|trading co|distribut|\bev charg|"
                    r"\brobot|\bdrones?\b|precision|\bcasting|\bforging|\bvalves?\b|\bcompressor|"
                    r"airport|\bbus\b|\bfleet\b|contractor|\bepc\b"),
    ("Consumer Discretionary", r"retail|apparel|fashion|footwear|textile|garment|jewel|automobile|automotive|"
                               r"\bautos?\b|\bmotors?\b|vehicle|\bev\b|electric vehicle|hotel|restaurant|"
                               r"travel|touris|leisure|casino|e-?commerce|consumer durable|furniture|"
                               r"home appliance|\beducation|edtech|\btoys?\b|luxury|department store|"
                               r"fitness|\bsports?\b|\bresort|hospitality|\bshoes?\b|\bbags?\b|"
                               r"\bcars?\b|\bbikes?\b|two-?wheeler|\bcycle|\bwatch(?:es)?\b|eyewear"),
    ("Consumer Staples", r"\bfoods?\b|beverage|dairy|grocer|supermarket|\bfmcg\b|personal care|"
                         r"household product|tobacco|\bagri|\bagro|\bseeds?\b|edible oil|\bsugar\b|"
                         r"\brice\b|poultry|\bmeat\b|snack|brewer|distill|liquor|\bwine\b|cosmetic|"
                         r"beauty|hygiene|consumer staple|consumer goods|\bfarm|\bmilk\b|\btea\b|"
                         r"\bcoffee\b|\bspices?\b|\bflour\b|nutrition|\bfrozen\b|\bdrinks?\b"),
)
_KEYWORD_RES = tuple((sec, re.compile(pat, re.I)) for sec, pat in _KEYWORDS)
_SPAC_NAME_RE = re.compile(r"acquisition\s+(?:corp|co\b|company|holdings|ltd|limited|plc|inc)|"
                           r"\bspac\b|blank[- ]check|special purpose acquisition", re.I)
_REIT_NAME_RE = re.compile(r"\breit\b|real estate investment trust|\binvit\b|infrastructure investment trust|"
                           r"business trust", re.I)


def is_spac_sic(sic) -> bool:
    """SIC 6770 = blank checks (SPAC hint for SEC-sourced rows)."""
    try:
        return int(sic) == 6770
    except (TypeError, ValueError):
        return False


def is_spac_name(name) -> bool:
    return bool(name) and bool(_SPAC_NAME_RE.search(str(name)))


def is_reit_name(name) -> bool:
    return bool(name) and bool(_REIT_NAME_RE.search(str(name)))


def _sic_sector(sic) -> str | None:
    try:
        code = int(str(sic).strip())
    except (TypeError, ValueError):
        return None
    for lo, hi, sec in _SIC_MAP:
        if lo <= code <= hi:
            return sec
    return None


def _keyword_sector(text) -> str | None:
    if not text:
        return None
    t = " ".join(str(x) for x in (text if isinstance(text, (list, tuple)) else [text]) if x)
    for sec, cre in _KEYWORD_RES:
        if cre.search(t):
            return sec
    return None


def gics(text=None, sic=None, nyse_bucket=None) -> str:
    """GICS-11 name or 'Other'. NYSE bucket (text first when the bucket is ambiguous) > SIC > keywords."""
    if nyse_bucket:
        b = str(nyse_bucket).strip().lower()
        if b in _NYSE_BUCKETS:
            if b in _NYSE_AMBIGUOUS:
                kw = _keyword_sector(text)
                if kw:
                    return kw
            return _NYSE_BUCKETS[b]
    sec = _sic_sector(sic) if sic is not None else None
    if sec:
        return sec
    sec = _keyword_sector(text)
    return sec or "Other"


# ----- TradingView symbols
_EXCH_ALIASES = {
    "NASDAQ": "NASDAQ", "NMS": "NASDAQ", "NGM": "NASDAQ", "NCM": "NASDAQ", "NGS": "NASDAQ", "NASD": "NASDAQ",
    "NYSE": "NYSE", "NEW YORK STOCK EXCHANGE": "NYSE", "XNYS": "NYSE",
    "AMEX": "AMEX", "NYSE AMERICAN": "AMEX", "NYSE MKT": "AMEX", "NYSE ARCA": "AMEX", "NYSEAMERICAN": "AMEX",
    "NYSEARCA": "AMEX", "ARCA": "AMEX", "NYSE MKT LLC": "AMEX", "NYSE AMERICAN LLC": "AMEX",
    "NSE": "NSE", "NSE INDIA": "NSE", "NATIONAL STOCK EXCHANGE": "NSE", "BSE": "BSE", "BOMBAY": "BSE",
    "HKEX": "HKEX", "SEHK": "HKEX", "HKG": "HKEX", "HK": "HKEX", "HKSE": "HKEX", "HONG KONG": "HKEX",
    "TSE": "TSE", "TYO": "TSE", "JPX": "TSE", "TOKYO": "TSE", "TOKYO STOCK EXCHANGE": "TSE", "XJPX": "TSE",
    "TWSE": "TWSE", "TAIEX": "TWSE", "TAIWAN": "TWSE", "TPEX": "TPEX", "TPEx": "TPEX", "OTC TAIWAN": "TPEX",
    "GRETAI": "TPEX", "ESB": "TPEX", "EMERGING": "TPEX",
    "KRX": "KRX", "KOSPI": "KRX", "KOSDAQ": "KRX", "KONEX": "KRX", "KSE": "KRX", "KOREA": "KRX",
    "SSE": "SSE", "SHANGHAI": "SSE", "SH": "SSE", "SHG": "SSE", "XSHG": "SSE", "STAR": "SSE",
    "SZSE": "SZSE", "SHENZHEN": "SZSE", "SZ": "SZSE", "SHE": "SZSE", "XSHE": "SZSE", "CHINEXT": "SZSE",
    "LSE": "LSE", "LON": "LSE", "LONDON": "LSE", "AIM": "LSE", "XLON": "LSE",
    "ASX": "ASX", "SGX": "SGX", "SES": "SGX", "SET": "SET", "TSX": "TSX", "TSXV": "TSXV",
    "EURONEXT": "EURONEXT", "XETR": "XETR", "XETRA": "XETR", "FWB": "FWB", "SIX": "SIX", "SWX": "SIX",
    "MIL": "MIL", "BIT": "MIL", "BME": "BME", "MCE": "BME", "OMXSTO": "OMXSTO", "OMXCOP": "OMXCOP",
    "OMXHEX": "OMXHEX", "OSL": "OSL", "GPW": "GPW", "WSE": "GPW", "IDX": "IDX", "TADAWUL": "TADAWUL",
}
_SUFFIX_EXCH = {".HK": "HKEX", ".T": "TSE", ".KS": "KRX", ".KQ": "KRX", ".TW": "TWSE", ".TWO": "TPEX",
                ".SZ": "SZSE", ".SH": "SSE", ".SS": "SSE", ".NS": "NSE", ".BO": "BSE", ".L": "LSE",
                ".AX": "ASX", ".SI": "SGX", ".BK": "SET", ".TO": "TSX", ".V": "TSXV"}
_NUMERIC_EXCH = {"HKEX", "TSE", "TWSE", "TPEX", "KRX", "SSE", "SZSE"}


def norm_exchange(exchange) -> str | None:
    """Canonical exchange name used in ROW.exchange and tv_symbol ('NASDAQ Global Select' -> NASDAQ)."""
    if not exchange:
        return None
    e = re.sub(r"\s+", " ", str(exchange).strip()).upper()
    if e in _EXCH_ALIASES:
        return _EXCH_ALIASES[e]
    for pre, canon in (("NASDAQ", "NASDAQ"), ("NYSE AMERICAN", "AMEX"), ("NYSE MKT", "AMEX"),
                       ("NYSE ARCA", "AMEX"), ("NYSE", "NYSE"), ("HKEX", "HKEX"), ("TPEX", "TPEX"),
                       ("TWSE", "TWSE"), ("KOSDAQ", "KRX"), ("KRX", "KRX"), ("TSE", "TSE"),
                       ("LSE", "LSE"), ("EURONEXT", "EURONEXT")):
        if e.startswith(pre):
            return canon
    return None


def tv_symbol(exchange, code) -> str | None:
    """TradingView 'EXCH:CODE' for a listing, or None when either part is unknown."""
    if code is None:
        return None
    c = str(code).strip().upper().replace(" ", "")
    if not c or c.lower() in _NULLS or c in ("-", "—"):
        return None
    ex = norm_exchange(exchange)
    for suf, canon in sorted(_SUFFIX_EXCH.items(), key=lambda kv: -len(kv[0])):
        if c.endswith(suf) and len(c) > len(suf):
            # a Yahoo suffix names the venue only when no exchange was given or it is the same
            # country's: NYSE "X.T" / Nasdaq "ABC.L" are US tickers, not Tokyo or London codes
            if ex is None or ex == canon or (EXCH_CC.get(ex) and EXCH_CC.get(ex) == EXCH_CC.get(canon)):
                c = c[: -len(suf)]
                ex = ex or canon
            break
    if ex is None:
        return None
    if ex in ("NSE", "BSE"):
        c = re.sub(r"-(?:EQ|SM|ST|BE|BZ|E1)$", "", c)
        c = c.replace("&", "_").replace("-", "_")     # TradingView: NSE:M_M, NSE:BAJAJ_AUTO
    if ex == "HKEX":
        if not c.isdigit():
            return None
        c = c.lstrip("0")
        if not c:                                     # "0" / "00000" is not a stock code
            return None
    elif ex == "KRX":
        if c.isdigit() and len(c) < 6:
            c = c.zfill(6)
    elif ex in ("SSE", "SZSE", "TWSE", "TPEX"):
        if not re.fullmatch(r"[0-9A-Z]{4,6}", c):
            return None
    elif ex == "TSE":
        if not re.fullmatch(r"[0-9][0-9A-Z]{3}", c):
            return None
    if not re.fullmatch(r"[A-Z0-9][A-Z0-9.\-_]{0,11}", c):
        return None
    return f"{ex}:{c}"


# ----- regions
MARKET_CC = {
    "United States": "US", "India": "IN", "Hong Kong": "HK", "Japan": "JP", "Taiwan": "TW",
    "Korea": "KR", "China": "CN", "UK": "GB", "Australia": "AU", "Canada": "CA", "Singapore": "SG",
    "Germany": "DE", "France": "FR", "Italy": "IT", "Spain": "ES", "Netherlands": "NL",
    "Switzerland": "CH", "Sweden": "SE", "Norway": "NO", "Denmark": "DK", "Finland": "FI", "Poland": "PL",
}
CC_MARKET = {v: k for k, v in MARKET_CC.items()}
CC_MARKET["UK"] = "UK"
CC_CCY = {"US": "USD", "IN": "INR", "HK": "HKD", "JP": "JPY", "TW": "TWD", "KR": "KRW", "CN": "CNY",
          "GB": "GBP", "UK": "GBP", "AU": "AUD", "CA": "CAD", "SG": "SGD", "DE": "EUR", "FR": "EUR",
          "IT": "EUR", "ES": "EUR", "NL": "EUR", "FI": "EUR", "CH": "CHF", "SE": "SEK", "NO": "NOK",
          "DK": "DKK", "PL": "PLN"}
CC_BENCH = {"US": "SPX", "IN": "NIFTY", "HK": "HSI", "JP": "NI225", "TW": "TAIEX", "KR": "KOSPI",
            "CN": "CSI300", "GB": "UKX", "UK": "UKX", "AU": "XJO", "SG": "STI", "CA": "TSX",
            "DE": "DAX", "FR": "CAC", "IT": "FTSEMIB", "ES": "IBEX", "NL": "AEX", "CH": "SMI",
            "SE": "OMXS30", "NO": "OBX", "DK": "OMXC25", "FI": "OMXH25", "PL": "WIG20"}
EXCH_CC = {"NASDAQ": "US", "NYSE": "US", "AMEX": "US", "NSE": "IN", "BSE": "IN", "HKEX": "HK",
           "TSE": "JP", "TWSE": "TW", "TPEX": "TW", "KRX": "KR", "SSE": "CN", "SZSE": "CN",
           "LSE": "GB", "ASX": "AU", "SGX": "SG", "TSX": "CA", "TSXV": "CA", "XETR": "DE", "FWB": "DE",
           "SIX": "CH", "MIL": "IT", "BME": "ES", "OMXSTO": "SE", "OMXCOP": "DK", "OMXHEX": "FI",
           "OSL": "NO", "GPW": "PL"}


def cc_of(market) -> str | None:
    return MARKET_CC.get(market)


def market_of(cc) -> str | None:
    return CC_MARKET.get((cc or "").upper())


def flag(cc) -> str:
    """Regional-indicator emoji for a 2-letter code ('IN' -> 🇮🇳, 'UK' -> 🇬🇧); '' when unknown."""
    if not cc:
        return ""
    c = str(cc).strip().upper()
    c = {"UK": "GB", "EN": "GB", "EL": "GR"}.get(c, c)
    if len(c) != 2 or not c.isascii() or not c.isalpha():
        return ""
    return "".join(chr(0x1F1E6 + ord(ch) - 65) for ch in c)


# --------------------------------------------------------------------------- storage
def atomic_write_json(path, obj, indent=None) -> Path:
    """Write JSON via a temp file in the same directory + os.replace (never a torn file)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=indent, default=_json_default,
                      separators=(",", ":") if indent is None else None, allow_nan=False)
            fh.write("\n")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass
    return path


def _json_default(o):
    if isinstance(o, (dt.date, dt.datetime)):
        return o.isoformat()
    if isinstance(o, Path):
        return str(o)
    if isinstance(o, set):
        return sorted(o)
    if isinstance(o, float) and not math.isfinite(o):
        return None
    raise TypeError(f"not JSON serialisable: {type(o).__name__}")


def _read_json(path) -> dict | list | None:
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def snapshot_path(src_id) -> Path:
    return IPO_DIR / f"{_safe_name(src_id)}.json"


def write_snapshot(src_id, rows, status, error=None) -> Path:
    """data/ipo/<src_id>.json = {"fetched_at","status","error","rows","n"}.

    status "ok" | "stale" | "failed". A "failed" write never discards rows: the previous
    snapshot's rows and fetched_at are kept (so read_snapshot ages them correctly) and only
    status / error / failed_at change.
    """
    path = snapshot_path(src_id)
    rows = list(rows or [])
    now = _now_iso()
    payload = {"src": src_id, "fetched_at": now, "status": status, "error": error,
               "rows": rows, "n": len(rows)}
    if status == "failed" and not rows:
        prev = _read_json(path) if path.exists() else None
        if isinstance(prev, dict) and prev.get("rows"):
            payload["rows"] = prev["rows"]
            payload["n"] = len(prev["rows"])
            payload["fetched_at"] = prev.get("fetched_at")
            payload["failed_at"] = now
    atomic_write_json(path, payload)
    return path


def read_snapshot(src_id, max_age_days=3) -> dict | None:
    """The snapshot payload, or None when missing/unreadable/older than max_age_days (by fetched_at).

    max_age_days=None skips the age check. The returned dict gains "age_days" (float).
    """
    path = snapshot_path(src_id)
    payload = _read_json(path) if path.exists() else None
    if not isinstance(payload, dict) or not isinstance(payload.get("rows"), list):
        return None
    age = None
    fa = payload.get("fetched_at")
    if fa:
        try:
            t = dt.datetime.fromisoformat(str(fa))
            now = dt.datetime.now(t.tzinfo) if t.tzinfo else dt.datetime.now()
            age = (now - t).total_seconds() / 86400.0
        except ValueError:
            age = None
    payload["age_days"] = round(age, 3) if age is not None else None
    if max_age_days is not None:
        if age is None or age > float(max_age_days):
            return None
    return payload


SEEN_KEY = "_seen_at"      # on a snapshot row kept from an earlier fetch: when it was last really fetched


def stamp_age_days(stamp, now=None) -> float | None:
    """Days since an ISO stamp (naive stamps are read in `now`'s zone); None when it is not a stamp."""
    try:
        t = dt.datetime.fromisoformat(str(stamp))
    except (TypeError, ValueError):
        return None
    now = now or dt.datetime.now(dt.timezone.utc)
    if t.tzinfo is None:
        t = t.replace(tzinfo=now.tzinfo)
    return (now - t).total_seconds() / 86400.0


def stale_rows(prev, have_ids, want=None, max_age_days=3, now=None) -> list[dict]:
    """Spec §3 ("a failure keeps that source's last snapshot, <= 3 days old") for PART of a source.

    Copies of the rows in the previous snapshot payload `prev` that tonight's fetch does not have
    (`have_ids`), that `want(row)` accepts (default: all) and that were last really fetched at most
    `max_age_days` ago. Each copy carries SEEN_KEY = that fetch's time — the row's own SEEN_KEY when
    it was already a kept row, else the snapshot's fetched_at — so a row ages out max_age_days after
    the fetch that last SAW it, however many nights the feed stays down. build_ipo ignores the key."""
    rows = prev.get("rows") if isinstance(prev, dict) else None
    if not isinstance(rows, list):
        return []
    have = set(have_ids or ())
    out = []
    for r in rows:
        if not isinstance(r, dict) or not r.get("id") or r["id"] in have:
            continue
        if want is not None and not want(r):
            continue
        seen = r.get(SEEN_KEY) or prev.get("fetched_at")
        age = stamp_age_days(seen, now)
        if age is None or age > float(max_age_days):
            continue
        row = dict(r)
        row[SEEN_KEY] = seen
        out.append(row)
        have.add(r["id"])
    return out


def append_history(src_id, payload, day=None) -> Path:
    """data/ipo/history/<src_id>/<YYYYMMDD>.json (one file per day; same-day runs replace it)."""
    d = (today_str(day) if day else dt.date.today().isoformat()).replace("-", "")
    path = HISTORY_DIR / _safe_name(src_id) / f"{d}.json"
    atomic_write_json(path, {"date": f"{d[:4]}-{d[4:6]}-{d[6:]}", "saved_at": _now_iso(),
                             "payload": payload})
    return path


def read_history(src_id, days=10) -> list[tuple[str, object]]:
    """[(YYYY-MM-DD, payload)] for the newest `days` files, oldest first."""
    d = HISTORY_DIR / _safe_name(src_id)
    if not d.exists():
        return []
    files = sorted(p for p in d.glob("????????.json"))[-int(days):] if days else \
        sorted(d.glob("????????.json"))
    out = []
    for p in files:
        obj = _read_json(p)
        if isinstance(obj, dict) and "payload" in obj:
            out.append((obj.get("date") or f"{p.stem[:4]}-{p.stem[4:6]}-{p.stem[6:]}", obj["payload"]))
    return out


# --------------------------------------------------------------------------- self-check
def _selfcheck(live_fx=False):
    ex = [("money", "$212,430,545"), ("money", "₹852.18 Cr"), ("money", "Rs.275 to Rs.289"),
          ("money", "1,416.2(OA219.9)"), ("money", "HK$3,919.13"), ("money", "Rs. 2,00,000"),
          ("money", "₹14.9k"), ("money", "12 Lakh"), ("money", "201,091 백만"), ("money", "5.6万"),
          ("num", "+8.39%"), ("num", "−32.5%"), ("num", "983.98:1"), ("num", "2.5x"),
          ("rng", "17.00-19.00"), ("rng", "₹258 - ₹271"), ("rng", "70,400~90,500"), ("rng", "35.3–38.8"),
          ("date", "16-Oct-2026"), ("date", "10/16/2026"), ("date", "17/10/2025"),
          ("date", "Nov. 10, 2026 (Oct. 06, 2026)"), ("date", "1150525"), ("date", "115/05/25"),
          ("date", 1791417600000), ("date", -62135596800000), ("date", "2026.09.23"),
          ("date", "Updated as on 29-Sep-2026 19:00:00"), ("date", "2026年11月10日"),
          ("dates_in", "2026-10-01 ~ 2026-10-08"), ("date", "w/k of 10/13/2026"), ("date", "TBA")]
    fns = {"money": money, "num": num, "rng": rng, "date": date, "dates_in": dates_in}
    for fn, s in ex:
        print(f"  {fn}({s!r}) -> {fns[fn](s)!r}")
    for ex_, code in (("NASDAQ Global Select", "CTY"), ("NSE", "FUSIONCX"), ("HKEX", "02636"),
                      ("TSE", "660A"), ("TWSE", "7812"), ("KRX", "5930"), (None, "001381.SZ"),
                      ("LSE", "MTR"), ("ASX", "OWL"), ("NYSE American", "TRT")):
        print(f"  tv_symbol({ex_!r}, {code!r}) -> {tv_symbol(ex_, code)!r}")
    for args in (dict(text="TRex Bio, Inc.", nyse_bucket="Healthcare"), dict(sic=6770), dict(sic=3674),
                 dict(text="Fusion CX Limited"), dict(text="Transsion Holdings", text_hint=None)):
        args.pop("text_hint", None)
        print(f"  gics({args}) -> {gics(**args)!r}  spac={is_spac_sic(args.get('sic'))}")
    global FX_LIVE
    FX_LIVE = bool(live_fx)
    for c in ("INR", "HKD", "KRW"):
        print(f"  fx_per_usd({c}) -> {fx_per_usd(c)}")
    print(f"  {FX_NOTE}")
    r = new_row(id="in:FUSIONCX", name="Fusion CX", market="India", cc="IN", exchange="NSE",
                currency="INR", price_lo=258, price_hi=271, dates={"open": "2026-10-13", "close": "2026-10-15"})
    print(f"  derive_status(today=2026-10-13) -> {derive_status(r, '2026-10-13')}; "
          f"next_event -> {next_event(r, '2026-10-13')}; size_bucket(1.2e9) -> {size_bucket(1.2e9)}; "
          f"validate -> {validate_row(r) or 'ok'}")
    print(f"  flag('IN') {flag('IN')}  flag('UK') {flag('UK')}  keys={len(ROW_KEYS)}")


if __name__ == "__main__":
    _selfcheck(live_fx="--fx" in sys.argv)
