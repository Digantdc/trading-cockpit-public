#!/usr/bin/env python3
"""build_earnings_ledger.py — the US earnings-date LEDGER, from SEC EDGAR 8-K item 2.02 (lane E2, 2026-10-16).

WHY THIS EXISTS. Days-to-earnings reaches about twelve tabs from the nightly TradingView field, but nothing kept
a HISTORY of report dates, so no earnings-move or IV-crush study could run (ROADMAP_2026H2 §5 model 6 waits on
exactly this), and TV's next date is known to skip whole quarters (fetch_today_tv.py's earnings guard). Every US
filer furnishes its earnings press release on Form 8-K under item 2.02 ("Results of Operations and Financial
Condition") within four business days of the release — in practice the same day. EDGAR's submissions JSON lists
every filing with its item numbers, its "date of report" and its acceptance time: a free, public, complete record
of WHEN each quarter was reported and whether it landed before the open or after the close.

    python3 pipeline/build_earnings_ledger.py probe [--n 40]     # feasibility probe (stratified by size)
    python3 pipeline/build_earnings_ledger.py build              # full ledger (cached, resumable, idempotent)
    python3 pipeline/build_earnings_ledger.py nightly            # incremental refresh + ledger + calendar
    python3 pipeline/build_earnings_ledger.py calendar           # web/data/earnings_calendar.json only
    python3 pipeline/build_earnings_ledger.py stats              # earnings-move seed statistics (ledger x bars)

WHAT IT WRITES (new files only)
  data/earnings_ledger.parquet      the ledger (columns below), atomic replace
  data/edgar_cache/                 every SEC response, gzipped as received; _checkpoint.json = run progress
  web/data/earnings_calendar.json   next 30 days for names on any watchlist, paper-only symbols stripped

LEDGER COLUMNS
  symbol, cik        universe symbol (BRK-B form) and SEC CIK (one CIK can carry two lines: GOOG + GOOGL)
  report_date        the 8-K's FILING date (EDGAR rows) / the TradingView date (TV rows)
  event_date         the 8-K's "date of report" = the day of the release; falls back to report_date when that
                     field is missing, after the filing, or more than MAX_FILING_LAG_D before it
                     (event_basis says which)
  accepted_et        EDGAR acceptance time, US/Eastern wall clock (see ACCEPTANCE TIME)
  accept_basis       how the stamp was read: 'utc' | 'double' (offset twice, corrected) | None (unknown)
  session            before_open | during_market | after_close | None (filed on a later day: release time unknown)
  session_basis      'acceptance' (the 8-K's own time) | 'usual' (TV/expected rows: the company's habit over its
                     last 8 releases when >= 75% agree — it calls the next release right 94% of the time) | None
  reaction_date      the first NYSE session that can price the release (after_close -> the next session);
                     None when the session is unknown
  period_end         the fiscal quarter the release reports: the matching 10-Q/10-K period, or inferred
  period_inferred    True when that quarter's 10-Q/10-K is not out yet and the quarter end was inferred
  fiscal_period      '2026-Q3' — TradingView's own label for that quarter when it has one, else derived from the FYE
  kind               quarterly | prelim (an earlier pre-announcement — in the quarter still open, also a lone early
                     2.02 such as TSLA's deliveries 8-K until the release is filed) | supplemental (an extra 2.02 the
                     same week) | other (a 2.02 outside any reporting window: investor day, restatement, ...)
  primary            True on THE release of a quarter — the row an earnings-move study should use
  status             reported | expected (TV's next date, one row per name, rebuilt every run)
  estimated          expected rows: True when the tape's date is fetch_today_tv's last + 13 weeks estimate
  accession, source  EDGAR accession number; 'edgar_8k' | 'tv'
  fetched_at         UTC time the underlying response was fetched (cache file mtime / tape fetch time)

ACCEPTANCE TIME. The submissions JSON's acceptanceDateTime ends in 'Z', and for about half of all CIKs it IS UTC.
For the other half the stamp carries the UTC offset twice (true 06:31:44 ET reads 14:31:44Z, not 10:31:44Z: +4h in
summer, +5h in winter — a timezone double conversion). The mode is a property of the CIK — not of the form, filing
agent or year (CAT, MS, AWK, BCO, ANET, DGX vote 'double' in every year 2003-2026, across all 38 of MS's pages) — so
it is voted per CIK from its own stamps (ts_evidence): EDGAR accepts filings only 06:00-22:00 ET, so a plain reading
of 06:00-09:59 cannot be twice-offset and a reading outside 06:00-22:00 cannot be plain UTC. Stamps before mid-2003
(the old system's, outside EDGAR hours for every filer) and SEC-generated forms (EFFECT notices are stamped 00:15)
do not vote; the CIK needs a 3:1 majority (1,759 'double', 1,668 'utc', 5 undecided of 3,432 US CIKs). Undecided
CIKs keep only stamps that read 06:00-09:59. Verified against the "Accepted" line of 77 EDGAR filing-index pages
(probe names, two random out-of-sample draws, and four CIKs the 2003 rule re-moded): every claimed time exact.
session compares the ET wall clock with 09:30 and 16:00 only when the acceptance DAY (ET) is the release day; an
8-K accepted the next morning for an evening release says nothing about the hour of the release. The filing DATE
rolls to the next business day after 17:30 ET, so report_date can be a day after event_date for an ordinary
after-close release. Price check (`stats`, 2016-26 releases whose move was 4%+ and 3x a normal day): the move is on
the classified session for 89.8% of after_close, 81.8% of before_open and 74.3% of during_market releases.

TV ROWS. ADRs and other foreign filers furnish results on 6-K, which carries no item numbers, and a few US names
have no CIK. For those (and for any quarter EDGAR has not shown yet) the ledger keeps TradingView's LAST report date
from the tape (web/data/fin shards' `rel`) as a 'tv' row, accumulated run over run — so TV-only history grows from
today. TV's NEXT date becomes the one 'expected' row per name.

INCREMENTAL. Every response is cached (data/edgar_cache/). `build` refetches a company's main submissions JSON only
when its cache is older than --max-age-h; older pages are kept until SEC re-cuts them (the listing's range moves).
`nightly` refetches only the companies that (a) were never fetched, (b) filed an 8-K since the last daily EDGAR form
index read, (c) have a TV date within the last 4 days, or (d) fall on today's 1/7 rolling slice — so a quiet night
costs a few hundred requests, not 3,600. The ledger itself is re-derived from the cache every run (idempotent).

RULES. SEC EDGAR only (plus the TV dates already on the tape). User-Agent "sp500-dashboard/1.0 (<SEC_CONTACT>)",
built exactly as fetch_valuation.py builds it. At most RATE requests/s through ONE limiter shared by every worker
(SEC's cap is 10/s). A 403 stops the run (a missing contact or a rate block; retrying makes it worse) — except
S3's AccessDenied body, which is how www.sec.gov/Archives answers a file that does not exist (a holiday's index).
Exit codes: 0 ok, 3 some fetches failed or the --budget-s ran out (ledger still rebuilt from cache), 2 blocked.
"""
from __future__ import annotations

import argparse
import bisect
import calendar as _cal
import datetime as dt
import gzip
import json
import os
import random
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from zoneinfo import ZoneInfo

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

DATA = ROOT / "data"
WEB = ROOT / "web" / "data"
CACHE = DATA / "edgar_cache"
LEDGER = DATA / "earnings_ledger.parquet"
CALENDAR = WEB / "earnings_calendar.json"
CHECKPOINT = CACHE / "_checkpoint.json"
PROBE_OUT = CACHE / "_probe.json"
UNIVERSE = DATA / "universe.csv"
FIN_DIR = WEB / "fin"
FUNDAMENTALS = WEB / "fundamentals.json"
BENCH = DATA / "benchmarks.parquet"
OHLCV = DATA / "ohlcv.parquet"
ENV_SH = HERE / "env.sh"

SUB_URL = "https://data.sec.gov/submissions"
TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
DAILY_IDX_URL = "https://www.sec.gov/Archives/edgar/daily-index/{y}/QTR{q}/form.{ymd}.idx"

RATE = 8.0                    # requests/s across ALL workers; SEC's published cap is 10/s
WORKERS = 4
HISTORY_START = "2015-01-01"  # older submission pages are skipped (US daily bars start 2016-07)
MAX_FILING_LAG_D = 7          # item 2.02 is due within 4 business days; a longer gap is a mis-keyed date of report
PERIOD_WINDOW_D = 130         # a release reports a quarter that ended at most this long ago
PERIODIC_SLACK_D = 7          # ...and comes no later than a week after that quarter's 10-Q/10-K
CLUSTER_GAP_D = 5             # 2.02s within this many days of each other are one release (plus supplements)
TV_MATCH_D = 5                # a TV date within this of an EDGAR release is the same event
CAL_DAYS = 30
CAL_MAX_BYTES = 50 * 1024
ET = ZoneInfo("America/New_York")
EDGAR_OPEN, EDGAR_CLOSE = dt.time(6, 0), dt.time(22, 0)
STAMP_ERA_START = "2003-07-01"   # acceptance stamps before this are not trusted (and 2.02 only starts 2004-08)
OPEN_ET = dt.time(9, 30)
CLOSE_ET = dt.time(16, 0)
PERIODIC_FORMS = {"10-Q", "10-K", "10-KT", "10-QT", "10-K405", "10-KSB", "10-QSB"}
SIZE_EDGES = ((200e9, "mega"), (10e9, "large"), (2e9, "mid"), (0.0, "small"))
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")

try:
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:                                    # noqa: BLE001
    CTX = ssl.create_default_context()

try:                                                  # DNS stalls sail past urlopen's timeout (common.py)
    from common import with_deadline as _with_deadline
except Exception:                                    # noqa: BLE001
    _with_deadline = None


# ------------------------------------------------------------------ small helpers
def norm_us(s):
    """fetch_fundamentals.norm_us, verbatim: TV/SEC 'BRK.B' -> universe 'BRK-B' (US only)."""
    return str(s or "").replace(".", "-").upper()


def to_date(v):
    if v is None or v == "":
        return None
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


_ACC_RE = re.compile(r"(\d{4})-(\d\d)-(\d\d)[T ](\d\d):(\d\d):(\d\d)")


def _as_et(naive_utc):
    return naive_utc.replace(tzinfo=dt.timezone.utc).astimezone(ET).replace(tzinfo=None)


def parse_accept(v, mode="utc"):
    """acceptanceDateTime -> naive US/Eastern wall clock (DST-aware). mode 'utc': the stamp is UTC, as labelled.
    mode 'double': the stamp carries the UTC offset TWICE (see ACCEPTANCE TIME) — convert, then remove it again."""
    m = _ACC_RE.match(str(v or ""))
    if not m:
        return None
    try:
        once = _as_et(dt.datetime(*map(int, m.groups())))
    except ValueError:
        return None
    return _as_et(once) if mode == "double" else once


SEC_GENERATED_FORMS = {"EFFECT", "UPLOAD", "CT ORDER", "LETTER", "QUALIF", "ORDER", "SEC STAFF LETTER",
                       "SEC STAFF ACTION"}   # stamped by SEC systems (EFFECT at 00:15), not by the filer: no vote


def ts_evidence(stamps, dates=None, forms=None):
    """(utc votes, double votes) over a CIK's acceptance stamps, read as plain UTC. EDGAR accepts filings only
    06:00-22:00 ET: a reading at 06:00-09:59 is impossible if the stamp were offset twice (the true time would be
    01:00-05:59), and a reading outside 06:00-22:00 is impossible if it were plain UTC. Stamps of filings dated
    before STAMP_ERA_START do not vote: the old system's stamps read outside EDGAR hours for every filer (NVE,
    Seaboard, Akamai, F5 all flip from 'double' to 'utc' votes in 2003 and stay there)."""
    u = d = 0
    for i, v in enumerate(stamps):
        if dates is not None and str(dates[i] or "") < STAMP_ERA_START:
            continue
        if forms is not None and str(forms[i] or "").strip().upper() in SEC_GENERATED_FORMS:
            continue
        t = parse_accept(v)
        if t is None:
            continue
        if EDGAR_OPEN <= t.time() < dt.time(10, 0):
            u += 1
        elif not EDGAR_OPEN <= t.time() < EDGAR_CLOSE:
            d += 1
    return u, d


def ts_mode(u, d):
    """The CIK's mode only on a clear vote (3:1); a coin-flip CIK gets None and its non-decisive stamps are dropped."""
    if d and d >= 3 * u:
        return "double"
    if u and u >= 3 * d:
        return "utc"
    return None


def has_item(items, code):
    return code in [s.strip() for s in str(items or "").split(",")]


def size_bucket(mcap):
    if mcap is None or not isinstance(mcap, (int, float)) or mcap != mcap or mcap <= 0:
        return None
    for edge, name in SIZE_EDGES:
        if mcap >= edge:
            return name
    return None


def utc_now():
    return dt.datetime.now(dt.timezone.utc)


def iso_utc(ts):
    return dt.datetime.fromtimestamp(ts, dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def atomic_write_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp{os.getpid()}.{threading.get_ident()}")
    with open(tmp, "wb") as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def atomic_write_json(path, obj, **kw):
    atomic_write_bytes(path, json.dumps(obj, **kw).encode())


def sec_ua(env=None, env_sh=ENV_SH):
    """fetch_valuation.py's SEC_UA. Reads SEC_CONTACT from the environment (the run_*.sh wrappers source env.sh);
    a manual run that did not source it falls back to the export line in env.sh. The value is never printed."""
    contact = (os.environ if env is None else env).get("SEC_CONTACT", "").strip()
    if not contact:
        try:
            m = re.search(r"""^\s*export\s+SEC_CONTACT=["']?([^"'\s#]+)""", Path(env_sh).read_text(), re.M)
            contact = m.group(1).strip() if m else ""
        except OSError:
            contact = ""
    return f"sp500-dashboard/1.0 ({contact})" if contact else "sp500-dashboard/1.0"


# ------------------------------------------------------------------ transport
class RateLimiter:
    """Hands out request slots at most `rate` per second, shared by every thread (slots are spaced 1/rate apart)."""

    def __init__(self, rate, clock=time.monotonic, sleep=time.sleep):
        self.interval = 1.0 / float(rate)
        self.clock, self.sleep = clock, sleep
        self.next = 0.0
        self.lock = threading.Lock()

    def wait(self):
        with self.lock:
            now = self.clock()
            slot = max(now, self.next)
            self.next = slot + self.interval
        if slot > now:
            self.sleep(slot - now)
        return slot


class EdgarBlocked(RuntimeError):
    """SEC answered 403 twice: missing contact in the User-Agent, or a rate block. The run must stop."""


def _urlopen(req, timeout=60):
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
        return r.read(), (r.headers.get("Content-Encoding") or "").lower()


class Edgar:
    """Cached, rate-limited GET for SEC JSON/text. Every response lands in cache_dir/<rel>.gz (atomic)."""

    def __init__(self, cache_dir=CACHE, rate=RATE, ua=None, opener=None, offline=False, sleep=time.sleep):
        self.cache = Path(cache_dir)
        self.limiter = RateLimiter(min(float(rate), 10.0), sleep=sleep)
        self.ua = ua or sec_ua()
        self.opener = opener or _urlopen
        self.offline = offline
        self.sleep = sleep
        self.stats = Counter()
        self._lock = threading.Lock()

    def _bump(self, k, n=1):
        with self._lock:
            self.stats[k] += n

    def path(self, rel):
        return self.cache / (rel + ".gz")

    def age_s(self, rel):
        p = self.path(rel)
        return time.time() - p.stat().st_mtime if p.exists() else None

    def cached(self, rel, max_age_s=None):
        p = self.path(rel)
        if not p.exists():
            return None
        if max_age_s is not None and time.time() - p.stat().st_mtime > max_age_s:
            return None
        try:
            return gzip.decompress(p.read_bytes())
        except (OSError, EOFError):
            return None                              # a torn file: refetch

    def get(self, url, rel, max_age_s=None, kind="json"):
        raw = self.cached(rel, max_age_s)
        if raw is not None:
            self._bump("cache_hits")
            return raw
        if self.offline:
            raw = self.cached(rel, None)             # offline: any age beats nothing
            self._bump("offline_hits" if raw is not None else "offline_miss")
            return raw
        body, gz = self._fetch(url, kind)
        if body is None:
            return None
        atomic_write_bytes(self.path(rel), gz)
        return body

    def get_json(self, url, rel, max_age_s=None):
        raw = self.get(url, rel, max_age_s, "json")
        return json.loads(raw) if raw is not None else None

    def _fetch(self, url, kind, tries=4):
        req = urllib.request.Request(url, headers={"User-Agent": self.ua, "Accept-Encoding": "gzip"})
        forbidden = 0
        for a in range(tries):
            self.limiter.wait()
            try:
                call = lambda: self.opener(req)      # noqa: E731
                data, enc = (_with_deadline(call, 90, label="sec") if _with_deadline and self.opener is _urlopen
                             else call())
                body = gzip.decompress(data) if enc == "gzip" or data[:2] == b"\x1f\x8b" else data
                if kind == "json":
                    json.loads(body)                 # a truncated body is a retry, never a cache entry
                gz = data if (enc == "gzip" or data[:2] == b"\x1f\x8b") else gzip.compress(body, 6)
                self._bump("requests")
                self._bump("bytes_gz", len(gz))
                self._bump("bytes_raw", len(body))
                return body, gz
            except urllib.error.HTTPError as e:
                self._bump(f"http_{e.code}")
                if e.code == 404:
                    return None, None
                if e.code == 403:
                    try:
                        err = e.read() or b""
                        err = gzip.decompress(err) if err[:2] == b"\x1f\x8b" else err
                    except Exception:                # noqa: BLE001
                        err = b""
                    if b"<Code>AccessDenied</Code>" in err:
                        self._bump("missing_s3")     # www.sec.gov/Archives answers a MISSING file (a holiday's
                        return None, None            # daily index) with S3's AccessDenied: not a rate block
                    forbidden += 1
                    if forbidden >= 2:
                        raise EdgarBlocked(f"SEC 403 twice on {url} — check SEC_CONTACT / rate") from e
                    self.sleep(15)
                    continue
                if a == tries - 1:
                    raise
                self.sleep(2.0 * (a + 1) + (8 if e.code == 429 else 0))
            except EdgarBlocked:
                raise
            except Exception:                        # noqa: BLE001 — network stall, torn body, DNS
                self._bump("net_errors")
                if a == tries - 1:
                    raise
                self.sleep(2.0 * (a + 1))
        return None, None


# ------------------------------------------------------------------ SEC payloads
def load_cik_map(edgar, max_age_s=7 * 86400):
    """universe ticker -> CIK, the lossless direction (fetch_valuation.cik_by_ticker's rule)."""
    m = edgar.get_json(TICKERS_URL, "company_tickers.json", max_age_s) or {}
    out = {norm_us(v.get("ticker")): int(v["cik_str"]) for v in m.values() if v.get("ticker")}
    if not out:
        raise RuntimeError("SEC company_tickers.json came back empty")
    return out


def sub_rel(name):
    return f"submissions/{name}"


def _page_matches(page, listing):
    """A cached older page is still the page SEC lists: same count and date range (SEC re-cuts pages)."""
    try:     # measured: filingFrom is the page's first date (+-1 day); filingTo is only an upper bound (gaps of
        #          a week+ when the next block starts later), and can read a day BEFORE the page's last date
        fd = page.get("filingDate") or []
        lo, hi = to_date(min(fd)), to_date(max(fd))
        f_lo, f_hi = to_date(listing.get("filingFrom")), to_date(listing.get("filingTo"))
        return (len(fd) == int(listing.get("filingCount", -1)) and None not in (lo, hi, f_lo, f_hi)
                and abs((lo - f_lo).days) <= 3 and hi <= f_hi + dt.timedelta(days=3))
    except (TypeError, ValueError):
        return False


def fetch_company(edgar, cik, max_age_s=None, since=HISTORY_START):
    """(main submissions JSON, [older pages reaching back to `since`]) — None when SEC has no such CIK."""
    name = f"CIK{int(cik):010d}.json"
    main = edgar.get_json(f"{SUB_URL}/{name}", sub_rel(name), max_age_s)
    if not main:
        return None, []
    pages = []
    for f in (main.get("filings") or {}).get("files") or []:
        if str(f.get("filingTo") or "9999") < since or not f.get("name"):
            continue
        url, rel = f"{SUB_URL}/{f['name']}", sub_rel(f["name"])
        page = edgar.get_json(url, rel, None)
        if page is not None and not _page_matches(page, f):
            page = edgar.get_json(url, rel, 0)
        if page is not None:
            pages.append(page)
    return main, pages


def company_filings(main, pages=()):
    """Every filing (deduplicated by accession) from the recent block and the older pages, each tagged with the
    CIK's timestamp mode — one vote over all its stamps since STAMP_ERA_START (the mode is a property of the CIK:
    CAT, MS, AWK, BCO, ANET, DGX vote 'double' in every year 2003-2026, across all 38 of MS's pages). Filings
    before the era get no mode, so their stamps are not read."""
    blocks = [((main or {}).get("filings") or {}).get("recent") or {}] + [p for p in pages if p]
    seen, tot_u, tot_d = {}, 0, 0
    for b in blocks:
        acc = b.get("accessionNumber") or []
        n = len(acc)

        def col(k):
            v = b.get(k)
            return v if isinstance(v, list) and len(v) == n else [None] * n
        fd, rd, ad, fm, it = (col("filingDate"), col("reportDate"), col("acceptanceDateTime"), col("form"),
                              col("items"))
        u, d = ts_evidence(ad, fd, fm)
        tot_u, tot_d = tot_u + u, tot_d + d
        for i in range(n):
            if acc[i] and acc[i] not in seen:
                seen[acc[i]] = {"accession": acc[i], "form": (fm[i] or "").strip().upper(),
                                "filing_date": fd[i], "report_date": rd[i], "accepted": ad[i], "items": it[i]}
    mode = ts_mode(tot_u, tot_d)
    for f in seen.values():
        f["ts_mode"] = mode if str(f["filing_date"] or "") >= STAMP_ERA_START else None
    return list(seen.values())


def classify_session(accepted_et, event_date):
    if accepted_et is None or event_date is None or accepted_et.date() != event_date:
        return None
    t = accepted_et.time()
    if t < OPEN_ET:
        return "before_open"
    return "after_close" if t >= CLOSE_ET else "during_market"


def earnings_events(filings):
    """Every original 8-K carrying item 2.02, oldest first. 8-K/A amendments are corrections, not releases."""
    out = []
    for f in filings:
        if f.get("form") != "8-K" or not has_item(f.get("items"), "2.02"):
            continue
        filed = to_date(f.get("filing_date"))
        if filed is None:
            continue
        event, basis = to_date(f.get("report_date")), "8k_date"
        if event is None or event > filed or (filed - event).days > MAX_FILING_LAG_D:
            event, basis = filed, "filing_date"
        mode = f.get("ts_mode")
        acc = parse_accept(f.get("accepted"), mode or "utc")
        if mode is None and acc is not None and (str(filed) < STAMP_ERA_START
                                                 or not EDGAR_OPEN <= acc.time() < dt.time(10, 0)):
            acc = None                               # no evidence which way the stamp is offset: claim nothing
        out.append({"accession": f.get("accession"), "report_date": filed, "event_date": event,
                    "event_basis": basis, "accepted_et": acc, "accept_basis": mode,
                    "session": classify_session(acc, event)})
    out.sort(key=lambda e: (e["event_date"], e["accepted_et"] or dt.datetime.min, e["accession"] or ""))
    return out


def periodic_reports(filings):
    """[(period_end, first filing date, form)] for original 10-Q/10-K-type reports, by period end."""
    by_end = {}
    for f in filings:
        if f.get("form") not in PERIODIC_FORMS:
            continue
        pe, fd = to_date(f.get("report_date")), to_date(f.get("filing_date"))
        if pe is None or fd is None or (fd - pe).days < 10:     # IBM's Q1-2014 10-Q is keyed to its filing day
            continue
        if pe not in by_end or fd < by_end[pe][1]:
            by_end[pe] = (pe, fd, f["form"])
    return sorted(by_end.values())


# ------------------------------------------------------------------ fiscal calendar
def _month_end(y, m):
    return dt.date(y, m, _cal.monthrange(y, m)[1])


def nominal_month(d):
    """(year, month) of the month end nearest d — a 52/53-week quarter ending Feb 1 or Jan 3 is a January or
    December quarter."""
    if d.day >= 15:
        return d.year, d.month
    return (d.year, d.month - 1) if d.month > 1 else (d.year - 1, 12)


def fye_month(mmdd):
    """submissions' fiscalYearEnd 'MMDD' -> the nominal month of the fiscal year end (e.g. '0201' -> 1)."""
    s = str(mmdd or "").strip()
    if len(s) != 4 or not s.isdigit():
        return None
    m, d = int(s[:2]), int(s[2:])
    if not 1 <= m <= 12:
        return None
    return m if d >= 15 else (m - 1 if m > 1 else 12)


def add_months_end(d, k):
    y, m = d.year, d.month + k
    while m > 12:
        y, m = y + 1, m - 12
    while m < 1:
        y, m = y - 1, m + 12
    return _month_end(y, m)


def next_quarter_end(p):
    """The quarter end after p: three month ends on for a month-end filer, 13 weeks on for a 52/53-week one."""
    if p == _month_end(p.year, p.month):
        return add_months_end(p, 3)
    return p + dt.timedelta(days=91)


def grid_quarter_end_before(d, fye_m):
    """The latest fiscal quarter end (month-end grid anchored on the FYE month) strictly before d."""
    fye_m = fye_m or 12
    qms = {((fye_m - 1 + 3 * k) % 12) + 1 for k in range(4)}
    y, m = d.year, d.month
    for _ in range(15):
        me = _month_end(y, m)
        if m in qms and me < d:
            return me
        y, m = (y, m - 1) if m > 1 else (y - 1, 12)
    return None


_TV_QF = re.compile(r"^\s*([QH])(\d)\s+FY\s*(\d{2,4})\s*$", re.I)


def tv_label(qf):
    """TV's 'Q3 FY26' -> '2026-Q3' (the platform's fiscal_period_current form); None when unparseable."""
    m = _TV_QF.match(str(qf or ""))
    if not m:
        return None
    y = int(m.group(3))
    y = y + 2000 if y < 100 else y
    return f"{y}-{m.group(1).upper()}{m.group(2)}"


def tv_label_map(fin_row):
    """{'Jun-26': '2026-Q3', ...} from a fin shard row's quarter labels (ql) and fiscal labels (qf)."""
    out = {}
    for ql, qf in zip((fin_row or {}).get("ql") or [], (fin_row or {}).get("qf") or []):
        lab = tv_label(qf)
        if ql and lab:
            out[str(ql)] = lab
    return out


def next_label(lab):
    """'2026-Q2' -> '2026-Q3'; '2026-Q4' -> '2027-Q1'; anything else -> None."""
    m = re.match(r"^(\d{4})-Q([1-4])$", str(lab or ""))
    if not m:
        return None
    y, q = int(m.group(1)), int(m.group(2))
    return f"{y + 1}-Q1" if q == 4 else f"{y}-Q{q + 1}"


def _ql_key(y, m):
    return f"{MONTHS[m - 1]}-{y % 100:02d}"


def fiscal_label(period_end, fye_m, tv_map=None):
    """'2026-Q3' for the quarter ending `period_end`: TV's own label for it; else the quarter after TV's label for
    the quarter before (a quarter TV has not loaded yet keeps TV's numbering); else derived from the FYE month with
    TV's naming rule — a fiscal year ending Jan-May is named for the year it began, Jun-Dec for the year it ends
    (matches 100% of the 57.7k US quarter labels in web/data/fin, measured 2026-10-16)."""
    if period_end is None:
        return None
    y, m = nominal_month(period_end)
    if tv_map:
        for key in (_ql_key(y, m), _ql_key(period_end.year, period_end.month)):
            if key in tv_map:
                return tv_map[key]
        py, pm = (y, m - 3) if m > 3 else (y - 1, m + 9)
        if _ql_key(py, pm) in tv_map:
            return next_label(tv_map[_ql_key(py, pm)])
    if not fye_m:
        return None
    k = (m - fye_m) % 12
    if k % 3:
        return None
    q = {0: 4, 3: 1, 6: 2, 9: 3}[k]
    fy = y if m <= fye_m else y + 1                  # the calendar year the fiscal year ends in ...
    return f"{fy - 1 if fye_m <= 5 else fy}-Q{q}"    # ... except TV names a Jan-May year for the year it began


def assign_periods(events, periodic, fye_m=None):
    """Tag each release with the quarter it reports (in place). See the module doc's period_end / kind."""
    ends = [p[0] for p in periodic]
    for e in events:
        E = e["event_date"]
        i = bisect.bisect_left(ends, E) - 1
        P = periodic[i] if i >= 0 and (E - periodic[i][0]).days <= PERIOD_WINDOW_D else None
        if P and P[1] >= E - dt.timedelta(days=PERIODIC_SLACK_D):
            e.update(period_end=P[0], period_inferred=False, kind="quarterly")
            continue
        nxt = next_quarter_end(P[0]) if P else grid_quarter_end_before(E, fye_m)
        if P and nxt < E:
            e.update(period_end=nxt, period_inferred=True, kind="quarterly")     # 10-Q not filed yet
        elif P:
            e.update(period_end=P[0], period_inferred=False, kind="other")       # mid-quarter 2.02
        elif nxt and (E - nxt).days <= 100:
            e.update(period_end=nxt, period_inferred=True, kind="quarterly")
        else:
            e.update(period_end=None, period_inferred=False, kind="other")
    return events


def mark_primary(events):
    """Within each quarter: releases a week or more apart are separate clusters; the LAST cluster's first 2.02 is
    the release (primary), earlier clusters are pre-announcements, later 2.02s in that week are supplements."""
    groups = defaultdict(list)
    for e in events:
        e["primary"] = False
        if e.get("kind") == "quarterly":
            groups[e["period_end"]].append(e)
    for evs in groups.values():
        evs.sort(key=lambda e: (e["event_date"], e["accepted_et"] or dt.datetime.min))
        clusters = [[evs[0]]]
        for e in evs[1:]:
            if (e["event_date"] - clusters[-1][-1]["event_date"]).days > CLUSTER_GAP_D:
                clusters.append([e])
            else:
                clusters[-1].append(e)
        for c in clusters[:-1]:
            for e in c:
                e["kind"] = "prelim"
        clusters[-1][0]["primary"] = True
        for e in clusters[-1][1:]:
            e["kind"] = "supplemental"
    _hold_early_current_quarter(groups)
    return events


def _hold_early_current_quarter(groups):
    """The quarter whose 10-Q/10-K is not out yet may so far hold only a PRE-announcement (TSLA's deliveries 8-K two
    days after quarter end, EQT's operating update a week before its release). When the company pre-announced in
    at least two of its last four reported quarters and this quarter's lone release came more than a week earlier
    in the quarter than its usual release lag — or at under half that lag whatever its habit (MGY's 2.02 one day
    after quarter end against a usual 35) — it stays a prelim until the release itself is filed."""
    done = sorted(((pe, evs) for pe, evs in groups.items() if not evs[0].get("period_inferred")),
                  key=lambda kv: kv[0])
    lags = [(e["event_date"] - pe).days for pe, evs in done[-8:] for e in evs if e["primary"]]
    pre = sum(any(e["kind"] == "prelim" for e in evs) for _pe, evs in done[-4:])
    if len(lags) < 4:
        return
    lags.sort()
    typical = lags[len(lags) // 2]
    latest = max(groups)
    for pe, evs in groups.items():
        if pe != latest or not evs[0].get("period_inferred"):     # only the quarter still open today
            continue
        for e in evs:
            lag = (e["event_date"] - pe).days
            if e["primary"] and lag < typical - 7 and (pre >= 2 or lag <= typical / 2):
                e["primary"], e["kind"] = False, "prelim"
                for x in evs:
                    if x["kind"] == "supplemental":
                        x["kind"] = "prelim"


# ------------------------------------------------------------------ trading calendar
class Sessions:
    """NYSE sessions from the SPY bars (2016-07 on); weekdays outside that range (no holiday list needed there:
    no bars exist before it, and dates after it are estimates anyway)."""

    def __init__(self, dates=()):
        self.days = sorted(set(dates))
        self.first = self.days[0] if self.days else None
        self.last = self.days[-1] if self.days else None

    @classmethod
    def load(cls, bench=BENCH):
        try:
            import pandas as pd
            b = pd.read_parquet(bench, columns=["symbol", "date"])
            d = b.loc[b.symbol == "SPY", "date"]
            return cls(x.date() for x in pd.to_datetime(d))
        except Exception:                            # noqa: BLE001
            return cls()

    def on_or_after(self, d):
        if d is None:
            return None
        if self.days and self.first <= d <= self.last:
            i = bisect.bisect_left(self.days, d)
            return self.days[i] if i < len(self.days) else None
        while d.weekday() >= 5:
            d += dt.timedelta(days=1)
        return d

    def after(self, d):
        return None if d is None else self.on_or_after(d + dt.timedelta(days=1))

    def before(self, d):
        if self.days and self.first < d <= self.last + dt.timedelta(days=1):
            i = bisect.bisect_left(self.days, d) - 1
            return self.days[i] if i >= 0 else None
        d -= dt.timedelta(days=1)
        while d.weekday() >= 5:
            d -= dt.timedelta(days=1)
        return d


def reaction_date(e, sessions):
    """The first session that can price the release; None when the release time is unknown. Measured on 2016-26
    releases with a 4%+ move: when the 8-K was furnished on a LATER day than its date of report, the move came the
    day after that date 62% of the time and on it 38% — a coin the ledger does not toss."""
    s = e.get("session")
    if s is None:
        return None
    d = e["accepted_et"].date() if e.get("accepted_et") is not None else e["event_date"]
    return sessions.after(d) if s == "after_close" else sessions.on_or_after(d)


# ------------------------------------------------------------------ tape inputs (TV fields already on disk)
def load_universe(path=UNIVERSE):
    import pandas as pd
    u = pd.read_csv(path, dtype={"symbol": str})
    u["earn_est"] = u.get("earn_est")
    return u


def load_fin(symbols, fin_dir=FIN_DIR):
    """{symbol: {rel, nxt, qe, fpc, fye, fym, ql, qf}} from the TV financials shards, for `symbols` only."""
    want, out = set(symbols), {}
    for p in sorted(Path(fin_dir).glob("*.json")):
        if p.name.startswith("_"):
            continue
        try:
            d = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        rows = d.get("rows", d) if isinstance(d, dict) else {}
        for s in want.intersection(rows):
            r = rows[s] or {}
            out[s] = {k: r.get(k) for k in ("rel", "nxt", "qe", "fpc", "fye", "fym", "ql", "qf")}
    return out


def fin_fetched_at(fin_dir=FIN_DIR):
    try:
        return json.loads((Path(fin_dir) / "_index.json").read_text()).get("fetched_at")
    except (OSError, ValueError):
        return None


def load_mcaps(path=FUNDAMENTALS):
    try:
        rows = json.loads(Path(path).read_text()).get("rows") or {}
        return {s: r.get("mcap") for s, r in rows.items() if isinstance(r, dict)}
    except (OSError, ValueError, AttributeError):
        return {}


# ------------------------------------------------------------------ per-company derivation
def company_events(main, pages):
    """(events with periods + primary flags, periodic reports, FYE month) for one CIK's submissions."""
    filings = company_filings(main, pages)
    periodic = periodic_reports(filings)
    fm = fye_month((main or {}).get("fiscalYearEnd"))
    events = mark_primary(assign_periods(earnings_events(filings), periodic, fm))
    return events, periodic, fm


LEDGER_COLS = ["symbol", "cik", "report_date", "event_date", "event_basis", "accepted_et", "accept_basis",
               "session", "session_basis", "reaction_date", "period_end", "period_inferred", "fiscal_period", "kind",
               "primary", "status", "estimated", "accession", "source", "fetched_at"]


def edgar_rows(symbol, cik, events, fm, tv_map, sessions, fetched_at):
    rows = []
    for e in events:
        rows.append({
            "symbol": symbol, "cik": int(cik), "report_date": e["report_date"], "event_date": e["event_date"],
            "event_basis": e["event_basis"], "accepted_et": e["accepted_et"],
            "accept_basis": e.get("accept_basis"), "session": e["session"],
            "session_basis": "acceptance" if e["session"] else None,
            "reaction_date": reaction_date(e, sessions), "period_end": e.get("period_end"),
            "period_inferred": bool(e.get("period_inferred")),
            "fiscal_period": fiscal_label(e.get("period_end"), fm, tv_map), "kind": e.get("kind"),
            "primary": bool(e.get("primary")), "status": "reported", "estimated": False,
            "accession": e["accession"], "source": "edgar_8k", "fetched_at": fetched_at})
    return rows


def tv_fye_month(fin_row):
    fye = to_date((fin_row or {}).get("fye"))
    if fye:
        return nominal_month(fye)[1]
    fym = (fin_row or {}).get("fym")
    return int(fym) if isinstance(fym, (int, float)) and 1 <= fym <= 12 else None


def tv_quarter(fin_row, release):
    """(period_end, fiscal_period, inferred) for a TV-dated release: the fiscal quarter that ended at least 10 days
    before it. TV's own qe/fpc only when they name THAT quarter — on a report night TV's statements still show the
    previous one (AA on 2026-10-15: rel = today, qe = 2026-06-30)."""
    fin_row = fin_row or {}
    fm = tv_fye_month(fin_row)
    target = grid_quarter_end_before(release - dt.timedelta(days=10), fm or 12)
    qe, fpc = to_date(fin_row.get("qe")), fin_row.get("fpc")
    if target is None:
        return None, None, False
    if qe and nominal_month(qe) == nominal_month(target):
        return qe, fpc, False
    lab = fiscal_label(target, fm, tv_label_map(fin_row))
    if lab is None and qe and fpc and nominal_month(next_quarter_end(qe)) == nominal_month(target):
        lab = next_label(fpc)
    return target, lab, True


def tv_reported_row(symbol, cik, fin_row, edgar_dates, sessions, fetched_at, usual=None):
    """TV's last report date as a 'tv' row when no EDGAR release sits within TV_MATCH_D days of it. Its session is
    the company's usual one when its EDGAR history has one (94% of next releases follow it, measured 2016-26)."""
    rel = to_date((fin_row or {}).get("rel"))
    if rel is None:
        return None
    if any(abs((d - rel).days) <= TV_MATCH_D for d in edgar_dates):
        return None
    pe, lab, inferred = tv_quarter(fin_row, rel)
    return {"symbol": symbol, "cik": int(cik) if cik else None, "report_date": rel, "event_date": rel,
            "event_basis": "tv", "accepted_et": None, "session": usual, "session_basis": "usual" if usual else None,
            "reaction_date": reaction_date({"session": usual, "event_date": rel}, sessions),
            "period_end": pe, "period_inferred": inferred, "fiscal_period": lab, "kind": "quarterly",
            "primary": True, "status": "reported", "estimated": False, "accession": None, "source": "tv",
            "fetched_at": fetched_at}


def tv_expected_row(symbol, cik, next_date, estimated, sessions, fetched_at, today, fin_row=None, usual=None):
    d = to_date(next_date)
    if d is None or d < today:
        return None
    pe, lab, _inf = tv_quarter(fin_row, d) if fin_row else (None, None, False)
    return {"symbol": symbol, "cik": int(cik) if cik else None, "report_date": d, "event_date": d,
            "event_basis": "tv", "accepted_et": None, "session": usual, "session_basis": "usual" if usual else None,
            "reaction_date": reaction_date({"session": usual, "event_date": d}, sessions),
            "period_end": pe, "period_inferred": pe is not None, "fiscal_period": lab, "kind": "quarterly",
            "primary": True, "status": "expected", "estimated": bool(estimated), "accession": None,
            "source": "tv", "fetched_at": fetched_at}


def to_frame(rows):
    import pandas as pd
    df = pd.DataFrame(rows, columns=LEDGER_COLS)
    for c in ("report_date", "event_date", "reaction_date", "period_end", "accepted_et"):
        df[c] = pd.to_datetime(df[c], errors="coerce")
    df["cik"] = df["cik"].astype("Int64")
    for c in ("period_inferred", "primary", "estimated"):
        df[c] = df[c].astype("boolean").fillna(False).astype(bool)
    df = df.sort_values(["symbol", "event_date", "accepted_et", "source"], na_position="last", kind="stable")
    return df.reset_index(drop=True)


def merge_tv_history(new_df, old_df):
    """Keep every 'tv' reported row an earlier run saw (TV's `rel` moves on each quarter) unless an EDGAR release
    now covers it. EDGAR rows are always re-derived; expected rows are always replaced."""
    if old_df is None or old_df.empty:
        return new_df
    old = old_df[(old_df.source == "tv") & (old_df.status == "reported")]
    if old.empty:
        return new_df
    ed = new_df[new_df.source == "edgar_8k"][["symbol", "event_date", "report_date"]]
    have = set(zip(new_df.loc[new_df.source == "tv", "symbol"], new_df.loc[new_df.source == "tv", "report_date"]))
    by_sym = defaultdict(list)
    for s, e, r in ed.itertuples(index=False):
        by_sym[s].extend([e, r])
    keep = []
    for r in old.itertuples(index=False):
        if (r.symbol, r.report_date) in have:
            continue
        if any(abs((d - r.report_date).days) <= TV_MATCH_D for d in by_sym.get(r.symbol, ())):
            continue
        keep.append(r._asdict())
    if not keep:
        return new_df
    return to_frame(new_df.to_dict("records") + keep)


def write_parquet_atomic(df, path=LEDGER):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp{os.getpid()}")
    df.to_parquet(tmp, index=False)
    os.replace(tmp, path)


# ------------------------------------------------------------------ checkpoint
class Checkpoint:
    def __init__(self, path=CHECKPOINT, **base):
        self.path = Path(path)
        self.state = {"pid": os.getpid(), "started_at": utc_now().strftime("%Y-%m-%dT%H:%M:%SZ"), **base}
        self.t0 = time.time()
        self._last = 0.0

    def update(self, force=False, **kw):
        self.state.update(kw)
        now = time.time()
        if not force and now - self._last < 5:
            return
        self._last = now
        done, total = self.state.get("done", 0), self.state.get("total", 0)
        el = now - self.t0
        self.state["elapsed_s"] = round(el, 1)
        if done and total and done < total:
            self.state["eta_s"] = round(el / done * (total - done))
        self.state["updated_at"] = utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")
        atomic_write_json(self.path, self.state, indent=1, default=str)

    @staticmethod
    def read(path=CHECKPOINT):
        try:
            return json.loads(Path(path).read_text())
        except (OSError, ValueError):
            return {}


# ------------------------------------------------------------------ daily index (nightly incremental)
def parse_form_index(text, forms=("8-K",)):
    """CIKs of every filing of `forms` in an EDGAR daily form.YYYYMMDD.idx (fixed-width text)."""
    out, body = set(), False
    for line in text.splitlines():
        if not body:
            body = line.startswith("-----")
            continue
        toks = line.split()
        if len(toks) < 4:
            continue
        form = line.split("  ")[0].strip()
        if form in forms and toks[-3].isdigit():
            out.add(int(toks[-3]))
    return out


def et_today():
    return dt.datetime.now(ET).date()


def daily_8k_ciks(edgar, start, end, today_et=None):
    """(CIKs that filed an 8-K on days start..end inclusive, the last day safely read). Dates are US/Eastern: the
    06:15 SGT run is 18:15 ET the previous evening, when that day's index is not published yet. A missing index
    counts as a holiday (nothing filed) only once it is two days old; until then the day is re-read next run."""
    today_et = today_et or et_today()
    ciks, last_ok, d = set(), None, start
    while d <= end:
        if d.weekday() < 5:
            q = (d.month - 1) // 3 + 1
            url = DAILY_IDX_URL.format(y=d.year, q=q, ymd=d.strftime("%Y%m%d"))
            fresh = None if d < today_et - dt.timedelta(days=3) else 6 * 3600
            raw = edgar.get(url, f"daily-index/form.{d:%Y%m%d}.idx", fresh, kind="text")
            if raw is not None:
                ciks |= parse_form_index(raw.decode("latin-1"))
            elif d >= today_et - dt.timedelta(days=2):
                break                                # not published yet: stop here, resume from d next run
        last_ok = d
        d += dt.timedelta(days=1)
    return ciks, last_ok


# ------------------------------------------------------------------ fetch orchestration
def fetch_many(edgar, ciks, max_age_s, ckpt=None, budget_s=None, workers=WORKERS):
    """Fetch (or serve from cache) every CIK's submissions. Returns {cik: error string} for failures."""
    errors, done, t0 = {}, 0, time.time()
    ciks = list(dict.fromkeys(int(c) for c in ciks))
    if ckpt:
        ckpt.update(force=True, phase="fetch", total=len(ciks), done=0, errors=0)
    stop = threading.Event()

    def one(cik):
        if stop.is_set():
            return cik, "skipped (budget)"
        if budget_s and time.time() - t0 > budget_s:
            stop.set()
            return cik, "skipped (budget)"
        try:
            fetch_company(edgar, cik, max_age_s)
            return cik, None
        except EdgarBlocked:
            stop.set()
            raise
        except Exception as e:                       # noqa: BLE001
            return cik, f"{type(e).__name__}: {str(e)[:120]}"

    blocked = None
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(one, c) for c in ciks]
        for f in as_completed(futs):
            try:
                cik, err = f.result()
            except EdgarBlocked as e:
                blocked = str(e)
                continue
            done += 1
            if err:
                errors[cik] = err
            if ckpt:
                ckpt.update(done=done, errors=len(errors), requests=edgar.stats["requests"],
                            bytes_gz=edgar.stats["bytes_gz"], last_cik=cik)
    if ckpt:
        ckpt.update(force=True, done=done, errors=len(errors), requests=edgar.stats["requests"],
                    bytes_gz=edgar.stats["bytes_gz"], blocked=blocked)
    if blocked:
        raise EdgarBlocked(blocked)
    return errors


def build_ledger(edgar, universe, fin, sessions, today=None, old_df=None, ckpt=None):
    """Derive the whole ledger from the cache (no network beyond what `edgar` serves from cache)."""
    today = today or dt.date.today()
    cikmap = load_cik_map(edgar, None)
    us = universe[universe.region == "US"]
    fin_at = fin_fetched_at() or utc_now().strftime("%Y-%m-%dT%H:%M:%SZ")
    by_cik, rows, cov = {}, [], Counter()
    for i, r in enumerate(us.itertuples(index=False)):
        sym = r.symbol
        cik = cikmap.get(norm_us(sym))
        fr = fin.get(sym) or {}
        events, fm, fetched_at = [], None, None
        if cik:
            if cik not in by_cik:
                main, pages = fetch_company(edgar, cik, None)
                ev, _per, f_m = company_events(main, pages) if main else ([], [], None)
                age = edgar.age_s(sub_rel(f"CIK{cik:010d}.json"))
                by_cik[cik] = (ev, f_m, iso_utc(time.time() - age) if age is not None else None)
            events, fm, fetched_at = by_cik[cik]
        er = edgar_rows(sym, cik, events, fm, tv_label_map(fr), sessions, fetched_at) if events else []
        rows.extend(er)
        usual = usual_session([e["session"] for e in events if e.get("primary")])[0]
        cov["edgar" if er else ("no_cik" if not cik else "no_202")] += 1
        tvr = tv_reported_row(sym, cik, fr, [e["event_date"] for e in events] + [e["report_date"] for e in events],
                              sessions, fin_at, usual)
        if tvr:
            rows.append(tvr)
        est = str(getattr(r, "earn_est", "") or "").strip() in ("1", "1.0")
        exp = tv_expected_row(sym, cik, getattr(r, "earnings_date", None), est, sessions, fin_at, today, fr, usual)
        if exp:
            rows.append(exp)
        if ckpt and i % 250 == 0:
            ckpt.update(phase="derive", derived=i)
    df = merge_tv_history(to_frame(rows), old_df)
    return df, cov


# ------------------------------------------------------------------ probe
def pick_probe(universe, mcaps, cikmap, n=40, seed=7):
    us = universe[universe.region == "US"]
    by_bucket = defaultdict(list)
    for s in us.symbol:
        b = size_bucket(mcaps.get(s))
        if b and cikmap.get(norm_us(s)):
            by_bucket[b].append(s)
    rng = random.Random(seed)
    per = n // len(SIZE_EDGES)
    out = []
    for _edge, b in SIZE_EDGES:
        pool = sorted(by_bucket[b])
        out += [(s, b) for s in rng.sample(pool, min(per, len(pool)))]
    return out


def probe(args):
    import statistics as st
    edgar = Edgar(rate=args.rate, offline=args.offline)
    universe = load_universe()
    mcaps = load_mcaps()
    cikmap = load_cik_map(edgar)
    picks = pick_probe(universe, mcaps, cikmap, args.n, args.seed)
    fin = load_fin([s for s, _ in picks])
    today = dt.date.today()
    t0 = time.time()
    before = Counter(edgar.stats)
    fetch_many(edgar, [cikmap[norm_us(s)] for s, _ in picks], None)
    fetch_s = time.time() - t0
    req = edgar.stats["requests"] - before["requests"]
    win_lo = dt.date(today.year - 3, today.month, 1)
    res, hours = [], Counter()
    for sym, bucket in picks:
        cik = cikmap[norm_us(sym)]
        main, pages = fetch_company(edgar, cik, None)
        ev, per, fm = company_events(main, pages)
        files = [edgar.path(sub_rel(f"CIK{cik:010d}.json"))] + [
            edgar.path(sub_rel(f["name"])) for f in (main.get("filings") or {}).get("files") or []
            if str(f.get("filingTo") or "9999") >= HISTORY_START]
        gz = sum(p.stat().st_size for p in files if p.exists())
        raw = sum(len(gzip.decompress(p.read_bytes())) for p in files if p.exists())
        recent = (main.get("filings") or {}).get("recent") or {}
        rec_from = min(recent.get("filingDate") or ["?"])
        # SEC baseline: every 10-Q/10-K period in the window, hit when a 2.02 is tagged to it
        tagged = {e["period_end"] for e in ev if e.get("kind") in ("quarterly", "prelim", "supplemental")}
        exp_sec = [p for p in per if win_lo <= p[1] <= today - dt.timedelta(days=7)]
        hit_sec = sum(1 for p in exp_sec if p[0] in tagged)
        # TV baseline: TV's own quarter list (ql), hit when a 2.02 lands within 110 days after the quarter end
        fr = fin.get(sym) or {}
        exp_tv, hit_tv = 0, 0
        for ql in fr.get("ql") or []:
            try:
                mon, yy = str(ql).split("-")
                qe = _month_end(2000 + int(yy), MONTHS.index(mon) + 1)
            except (ValueError, IndexError):
                continue
            if not (win_lo <= qe <= today - dt.timedelta(days=75)):
                continue
            exp_tv += 1
            hit_tv += any(qe - dt.timedelta(days=10) < e["event_date"] <= qe + dt.timedelta(days=110) for e in ev)
        prim = [e for e in ev if e["primary"]]
        rel = to_date(fr.get("rel"))
        lag_f = lag_e = None
        if rel and prim:
            near = min(prim, key=lambda e: abs((e["event_date"] - rel).days))
            if abs((near["event_date"] - rel).days) <= 30:
                lag_f, lag_e = (near["report_date"] - rel).days, (near["event_date"] - rel).days
        for e in ev:
            if e["accepted_et"] and e["event_date"] >= win_lo:
                hours[e["accepted_et"].hour] += 1
        sess = Counter(e["session"] or "unknown" for e in prim if e["event_date"] >= win_lo)
        res.append({"symbol": sym, "bucket": bucket, "cik": cik, "category": main.get("category"),
                    "fye": main.get("fiscalYearEnd"), "recent_n": len(recent.get("accessionNumber") or []),
                    "recent_from": rec_from, "pages": len(files) - 1, "kb_gz": round(gz / 1024, 1),
                    "kb_raw": round(raw / 1024, 1), "n_202": len(ev),
                    "n_202_3y": sum(e["event_date"] >= win_lo for e in ev),
                    "kinds": dict(Counter(e["kind"] for e in ev if e["event_date"] >= win_lo)),
                    "exp_sec": len(exp_sec), "hit_sec": hit_sec, "exp_tv": exp_tv, "hit_tv": hit_tv,
                    "tv_rel": str(rel) if rel else None, "lag_filing_vs_tv": lag_f, "lag_event_vs_tv": lag_e,
                    "sessions_3y": dict(sess),
                    "event_basis_filing": sum(e["event_basis"] == "filing_date" for e in ev),
                    "filed_after_event": sum((e["report_date"] - e["event_date"]).days > 0 for e in ev)})
    tot = lambda k: sum(r[k] for r in res)                                   # noqa: E731
    lags_f = [r["lag_filing_vs_tv"] for r in res if r["lag_filing_vs_tv"] is not None]
    lags_e = [r["lag_event_vs_tv"] for r in res if r["lag_event_vs_tv"] is not None]
    summary = {
        "as_of": str(today), "n": len(res), "fetch_s": round(fetch_s, 1), "requests": req,
        "hit_rate_sec": round(tot("hit_sec") / max(1, tot("exp_sec")), 4), "exp_sec": tot("exp_sec"),
        "hit_rate_tv": round(tot("hit_tv") / max(1, tot("exp_tv")), 4), "exp_tv": tot("exp_tv"),
        "names_with_202": sum(r["n_202"] > 0 for r in res),
        "hit_rate_tv_10q_filers": round(sum(r["hit_tv"] for r in res if r["exp_sec"]) /
                                        max(1, sum(r["exp_tv"] for r in res if r["exp_sec"])), 4),
        "exp_tv_10q_filers": sum(r["exp_tv"] for r in res if r["exp_sec"]),
        "no_10q_names": [r["symbol"] for r in res if not r["exp_sec"]],
        "sessions_primary_3y": dict(sum((Counter(r["sessions_3y"]) for r in res), Counter())),
        "lag_filing_vs_tv": {"n": len(lags_f), "median": st.median(lags_f) if lags_f else None,
                             "share_0": round(sum(x == 0 for x in lags_f) / max(1, len(lags_f)), 3),
                             "share_le1": round(sum(abs(x) <= 1 for x in lags_f) / max(1, len(lags_f)), 3)},
        "lag_event_vs_tv": {"n": len(lags_e), "median": st.median(lags_e) if lags_e else None,
                            "share_0": round(sum(x == 0 for x in lags_e) / max(1, len(lags_e)), 3)},
        "kb_gz_mean": round(st.mean(r["kb_gz"] for r in res), 1),
        "kb_raw_mean": round(st.mean(r["kb_raw"] for r in res), 1),
        "pages_mean": round(st.mean(r["pages"] for r in res), 2),
        "accept_hour_et": dict(sorted(hours.items())),
    }
    n_us = int((universe.region == "US").sum())
    summary["full_universe_estimate"] = {
        "us_names": n_us, "requests": round(n_us * (1 + summary["pages_mean"])),
        "minutes_at_rate": round(n_us * (1 + summary["pages_mean"]) / args.rate / 60, 1),
        "cache_mb_gz": round(n_us * summary["kb_gz_mean"] / 1024, 1)}
    atomic_write_json(PROBE_OUT, {"summary": summary, "rows": res}, indent=1, default=str)
    print(json.dumps(summary, indent=1, default=str))
    print(f"{'sym':7}{'size':6}{'pages':>6}{'kb_gz':>8}{'n202':>6}{'sec':>7}{'tv':>7}{'lagF':>6}  sessions")
    for r in res:
        print(f"{r['symbol']:7}{r['bucket']:6}{r['pages']:>6}{r['kb_gz']:>8}{r['n_202_3y']:>6}"
              f"{r['hit_sec']:>3}/{r['exp_sec']:<3}{r['hit_tv']:>3}/{r['exp_tv']:<3}"
              f"{'' if r['lag_filing_vs_tv'] is None else r['lag_filing_vs_tv']:>6}  {r['sessions_3y']}")
    return summary


# ------------------------------------------------------------------ build / nightly
def run_build(args, nightly=False):
    import pandas as pd
    t0 = time.time()
    edgar = Edgar(rate=args.rate, offline=args.offline)
    ckpt = Checkpoint(mode="nightly" if nightly else "build")
    prev = Checkpoint.read()
    universe = load_universe()
    us = universe[universe.region == "US"]
    today = dt.date.today()
    cikmap = load_cik_map(edgar)
    ciks = sorted({cikmap[norm_us(s)] for s in us.symbol if cikmap.get(norm_us(s))})
    errors, idx_last = {}, prev.get("last_index_date")
    if not args.offline:
        if nightly:
            todo = set()
            have = {c for c in ciks if edgar.path(sub_rel(f"CIK{c:010d}.json")).exists()}
            todo |= set(ciks) - have                                         # (a) never fetched
            tet = et_today()
            start = to_date(idx_last) + dt.timedelta(days=1) if idx_last else tet - dt.timedelta(days=4)
            start = max(start, tet - dt.timedelta(days=10))
            try:
                filed, last_ok = daily_8k_ciks(edgar, start, tet - dt.timedelta(days=1), tet)
                todo |= filed & set(ciks)                                    # (b) filed an 8-K since last read
                idx_last = str(last_ok or idx_last or "")
            except EdgarBlocked:
                raise
            except Exception as e:                                           # noqa: BLE001
                print(f"earnings_ledger: daily index unavailable ({e}); TTL refresh only", file=sys.stderr)
            near = set()
            for s, d in zip(us.symbol, us.get("earnings_date", pd.Series(dtype=str))):
                dd = to_date(d) if isinstance(d, str) else None
                if dd and today - dt.timedelta(days=4) <= dd <= today + dt.timedelta(days=1) and cikmap.get(norm_us(s)):
                    near.add(cikmap[norm_us(s)])
            todo |= near                                                     # (c) TV says it just reported
            wk = today.toordinal() % 7
            todo |= {c for c in ciks if c % 7 == wk and (edgar.age_s(sub_rel(f"CIK{c:010d}.json")) or 1e9) > 6 * 86400}
            max_age = 0                                                      # selected names: always refetch
            sel = sorted(todo)
        else:
            sel, max_age = ciks, args.max_age_h * 3600
        print(f"earnings_ledger: {len(sel)} of {len(ciks)} CIKs selected ({'nightly' if nightly else 'build'})")
        errors = fetch_many(edgar, sel, max_age, ckpt, budget_s=args.budget_s)
    ckpt.update(force=True, phase="derive")
    fin = load_fin(us.symbol)
    sessions = Sessions.load()
    old = pd.read_parquet(LEDGER) if LEDGER.exists() else None
    edgar.offline = True                                                     # derive strictly from the cache
    df, cov = build_ledger(edgar, universe, fin, sessions, today, old, ckpt)
    write_parquet_atomic(df)
    rep = df[df.status == "reported"]
    summary = {"phase": "done", "rows": int(len(df)), "symbols": int(df.symbol.nunique()),
               "edgar_rows": int((rep.source == "edgar_8k").sum()), "tv_rows": int((rep.source == "tv").sum()),
               "expected_rows": int((df.status == "expected").sum()), "coverage": dict(cov),
               "fetch_errors": len(errors), "error_sample": dict(list(errors.items())[:5]),
               "requests": edgar.stats["requests"], "bytes_gz": edgar.stats["bytes_gz"],
               "runtime_s": round(time.time() - t0, 1), "ledger_bytes": LEDGER.stat().st_size,
               "last_index_date": idx_last}
    ckpt.update(force=True, **summary)
    print(json.dumps(summary, indent=1, default=str))
    if args.calendar or nightly:
        run_calendar(args, ledger=df)
    return 3 if errors else 0


# ------------------------------------------------------------------ calendar
def paper_only_symbols_local(paper, wl):
    """alerts.py's _paper_only_symbols rule on already-loaded envelopes: paper-book symbols on no watchlist."""
    on_lists = set()
    for lst in ((wl or {}).get("lists") or {}).values():
        on_lists.update(lst)
    return {r["symbol"] for r in ((paper or {}).get("rows") or []) if r.get("symbol")} - on_lists


def load_lists_and_paper():
    """(watchlists envelope, paper envelope, paper-only set) — loaded and stripped EXACTLY as alerts.py does
    (build_home.load + alerts._paper_only_symbols), with the local copy of the rule as a second, stricter pass."""
    try:
        import alerts as _alerts
        import build_home as _bh
        wl = _bh.load("watchlists.json") or {}
        paper = _bh.load("paper.json") or {}
        private = set(_alerts._paper_only_symbols())
    except Exception:                                # noqa: BLE001
        wl, paper, private = {}, {}, set()
        for name in ("watchlists.json", "paper.json"):
            try:
                d = json.loads((WEB / name).read_text())
            except (OSError, ValueError):
                d = {}
            if name == "watchlists.json":
                wl = d
            else:
                paper = d
    return wl, paper, private | paper_only_symbols_local(paper, wl)


def usual_session(rows, k=8, share=0.75):
    """('after_close', 0.88) when one session label covers >= `share` of the last k classified releases."""
    lab = [s for s in rows if s][-k:]
    if len(lab) < 3:
        return None, None
    s, n = Counter(lab).most_common(1)[0]
    return (s, round(n / len(lab), 2)) if n / len(lab) >= share else (None, round(n / len(lab), 2))


def ledger_next_estimate(prim_dates, today):
    """The release ~4 quarters before the next one, + 52 weeks (same weekday: companies keep their week). Needs a
    rhythm: at least four releases, and a candidate one quarter after the last (45-150 days); else None. Measured
    against the next actual 8-K on the July snapshots: exact 55%, within 3 days 75% (TV's own date: 67-77% exact),
    so it only stands in when TV has no date or only its last + 13 weeks guess, and flags big disagreements."""
    if len(prim_dates) < 4:
        return None
    last = prim_dates[-1]
    for d in prim_dates:
        cand = d + dt.timedelta(weeks=52)
        one_quarter_on = last + dt.timedelta(days=45) < cand <= last + dt.timedelta(days=150)
        if one_quarter_on and cand >= today - dt.timedelta(days=3):
            return cand
    return None


SESSION_SHORT = {"before_open": "bmo", "after_close": "amc", "during_market": "dmh"}


def calendar_rows(ledger, universe, wl, symbols, today, days=CAL_DAYS):
    u = universe.drop_duplicates("symbol").set_index("symbol")
    lists_of = defaultdict(list)
    names = list(((wl or {}).get("lists") or {}).keys())
    for i, (ln, members) in enumerate(((wl or {}).get("lists") or {}).items()):
        for s in members:
            lists_of[s].append(i)
    rep = ledger[(ledger.status == "reported") & ledger.primary] if ledger is not None and len(ledger) else None
    by_sym = {s: g.sort_values("event_date") for s, g in rep.groupby("symbol")} if rep is not None else {}
    out, horizon = [], today + dt.timedelta(days=days)
    for s in sorted(symbols):
        if s not in u.index:
            continue
        r = u.loc[s]
        tv = to_date(r.get("earnings_date")) if isinstance(r.get("earnings_date"), str) else None
        tv_est = str(r.get("earn_est") or "").strip() in ("1", "1.0")
        g = by_sym.get(s)
        led, when, wshare, last, n_hist = None, None, None, None, 0
        if g is not None and len(g):
            ed = [x.date() for x in g.event_date]
            led = ledger_next_estimate(ed, today)
            when, wshare = usual_session(list(g.session.where(g.session.notna(), None)))
            last, n_hist = ed[-1], len(ed)
        if tv and not tv_est:
            date, basis = tv, "tv"
        elif led:
            date, basis = led, "ledger"
        elif tv:
            date, basis = tv, "tv_est"
        else:
            continue
        if not today <= date <= horizon:
            continue
        sec = r.get("sector")                               # GICS sector from universe.csv; the bell panel filters on it
        row = {"s": s, "n": str(r.get("name") or "")[:28], "d": str(date), "b": basis,
               "w": SESSION_SHORT.get(when), "l": lists_of.get(s, []),
               "g": sec.strip() if isinstance(sec, str) and sec.strip() else "\u2014"}
        if wshare is not None and when:
            row["ws"] = wshare
        if last:
            row["last"] = str(last)
        if tv and led and abs((tv - led).days) > 10:
            row["chk"] = (tv - led).days                      # TV vs the company's own rhythm: worth a look
        out.append({k: v for k, v in row.items() if v not in (None, "", [])})
    out.sort(key=lambda x: (x["d"], x["s"]))
    return out, names


def run_calendar(args, ledger=None):
    import pandas as pd
    today = dt.date.today()
    universe = load_universe()
    if ledger is None:
        ledger = pd.read_parquet(LEDGER) if LEDGER.exists() else None
    wl, paper, private = load_lists_and_paper()
    on_lists = set()
    for lst in ((wl or {}).get("lists") or {}).values():
        on_lists.update(lst)
    paper_syms = {r["symbol"] for r in ((paper or {}).get("rows") or []) if r.get("symbol")}
    symbols = (on_lists | paper_syms) - private
    rows, names = calendar_rows(ledger, universe, wl, symbols, today)
    env = {"as_of": str(today), "fetched_at": utc_now().strftime("%Y-%m-%dT%H:%M:%SZ"),
           "method": ("Next 30 days of report dates for names on any watchlist. d = date; b = basis: tv (the "
                      "tape's TradingView date), ledger (same quarter last year + 52 weeks, from SEC 8-K item "
                      "2.02 history; used when TV has no date or only its last+13w estimate), tv_est; w = the "
                      "company's usual release time from its EDGAR acceptance times (bmo before 09:30 ET, amc "
                      "after 16:00, dmh in between; ws = share of its last 8 releases); chk = TV minus the ledger "
                      "estimate in days when they disagree by more than 10; l = indexes into lists; g = the "
                      "GICS sector from data/universe.csv (an em dash when unknown)."),
           "window_days": CAL_DAYS, "lists": names, "n": len(rows), "rows": rows}
    blob = json.dumps(env, separators=(",", ":")).encode()
    if len(blob) > CAL_MAX_BYTES:                        # stay under budget: drop names first, then last dates
        for r in rows:
            r.pop("n", None)
        blob = json.dumps(env, separators=(",", ":")).encode()
    while len(blob) > CAL_MAX_BYTES and rows:          # still over: drop the furthest-out dates, re-measure
        rows[:] = rows[: max(0, min(len(rows) - 1, int(len(rows) * CAL_MAX_BYTES / len(blob)) - 1))]
        env["n"], env["truncated"] = len(rows), True
        blob = json.dumps(env, separators=(",", ":")).encode()
    atomic_write_bytes(CALENDAR, blob)
    print(f"earnings_calendar: {len(rows)} rows, {len(blob) / 1024:.1f} KB -> {CALENDAR}")
    return env


# ------------------------------------------------------------------ stats (the seed of ROADMAP §5 model 6)
def bars_by_symbol(symbols, path=OHLCV, cols=("symbol", "date", "open", "close")):
    """Yield (symbol, bars sorted by date) for `symbols`, one parquet row group at a time. ohlcv.parquet is sorted
    by symbol; the last symbol of each group is carried into the next in case it straddles the boundary. Peak
    memory is one row group (~1M rows), not the 35M-row panel."""
    import pandas as pd
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(path)
    vs = pa.array(sorted(symbols), type=pa.string())
    carry = None
    for i in range(pf.num_row_groups):
        t = pf.read_row_group(i, columns=list(cols))
        df = t.filter(pc.is_in(t["symbol"], value_set=vs)).to_pandas()
        if carry is not None:
            df = pd.concat([carry, df], ignore_index=True)
            carry = None
        if df.empty:
            continue
        last = df["symbol"].iloc[-1]
        carry, df = df[df.symbol == last], df[df.symbol != last]
        for s, g in df.groupby("symbol", sort=False):
            yield s, g.sort_values("date")
    if carry is not None and not carry.empty:
        yield carry["symbol"].iloc[0], carry.sort_values("date")


def event_moves(ledger, path=OHLCV, start="2016-07-08"):
    """One row per primary EDGAR release with a bar on its reaction session: ret (close-to-close on the reaction
    session), gap (open vs prior close), prev/next session returns, and the name's median |daily return| on
    non-event days (base)."""
    import numpy as np
    import pandas as pd
    ev = ledger[(ledger.source == "edgar_8k") & (ledger.status == "reported") & ledger.primary
                & ledger.reaction_date.notna() & (ledger.reaction_date >= start)]
    by_sym = {s: g for s, g in ev.groupby("symbol")}
    recs = []
    for s, g in bars_by_symbol(set(by_sym), path):
        d = g["date"].values.astype("datetime64[D]")
        c, o = g["close"].values.astype(float), g["open"].values.astype(float)
        if len(d) < 60:
            continue
        ret = np.full(len(d), np.nan)
        gap = np.full(len(d), np.nan)
        ret[1:] = c[1:] / c[:-1] - 1
        gap[1:] = o[1:] / c[:-1] - 1
        e = by_sym[s]
        R = e["reaction_date"].values.astype("datetime64[D]")
        idx = np.searchsorted(d, R)
        ok = (idx >= 2) & (idx < len(d))
        ok[ok] = d[idx[ok]] == R[ok]
        quiet = np.isfinite(ret)
        for j in idx[ok]:
            quiet[max(0, j - 1):j + 2] = False
        base = float(np.nanmedian(np.abs(ret[quiet]))) if quiet.sum() >= 60 else np.nan
        for k in np.nonzero(ok)[0]:
            j = idx[k]
            recs.append({"symbol": s, "session": e["session"].iloc[k], "reaction_date": R[k],
                         "ret": ret[j], "gap": gap[j], "prev": ret[j - 1],
                         "next": ret[j + 1] if j + 1 < len(d) else np.nan, "base": base})
    df = pd.DataFrame(recs)
    if not df.empty:
        df = df[np.isfinite(df.ret) & (df.ret.abs() < 1.5) & np.isfinite(df.base) & (df.base > 0)]
    return df


def tv_forward_check(ledger, snaps=None, today=None):
    """How well did the tape's TV next date (as saved in the universe.csv backups) and the ledger's own
    same-quarter-last-year estimate (from releases known at that date) call the NEXT actual 8-K 2.02 release?"""
    import pandas as pd
    today = today or dt.date.today()
    snaps = snaps if snaps is not None else sorted(DATA.glob("universe.csv.bak_*"))
    prim = ledger[(ledger.source == "edgar_8k") & ledger.primary & (ledger.status == "reported")]
    dates = {s: sorted(x.date() for x in g.event_date) for s, g in prim.groupby("symbol")}
    out = {}
    for p in snaps:
        m = re.search(r"(\d{4}-\d{2}-\d{2})", Path(p).name)
        if not m:
            continue
        snap = dt.date.fromisoformat(m.group(1))
        try:
            u = pd.read_csv(p, dtype={"symbol": str})
        except (OSError, ValueError):
            continue
        u = u[u.get("region", pd.Series(dtype=str)) == "US"] if "region" in u else u
        tv_d, led_d = [], []
        for sym, ed in zip(u.symbol, u.get("earnings_date", pd.Series(dtype=str))):
            ds = dates.get(sym)
            if not ds:
                continue
            nxt = [x for x in ds if x > snap]
            if not nxt or nxt[0] >= today:
                continue
            actual = nxt[0]
            t = to_date(ed) if isinstance(ed, str) else None
            if t:
                tv_d.append((t - actual).days)
            le = ledger_next_estimate([x for x in ds if x <= snap], snap)
            if le:
                led_d.append((le - actual).days)

        def summ(v):
            n = len(v)
            return {"n": n, "exact": round(sum(x == 0 for x in v) / n, 3) if n else None,
                    "within1": round(sum(abs(x) <= 1 for x in v) / n, 3) if n else None,
                    "within3": round(sum(abs(x) <= 3 for x in v) / n, 3) if n else None,
                    "off_gt7": round(sum(abs(x) > 7 for x in v) / n, 3) if n else None}
        out[str(snap)] = {"tv": summ(tv_d), "ledger_est": summ(led_d)}
    return out


def run_stats(args, ledger=None):
    """Median |reaction-day move| by sector, size and session, n, and the timing checks. Writes
    data/edgar_cache/_stats.json and prints a compact table."""
    import numpy as np
    import pandas as pd
    led = ledger if ledger is not None else pd.read_parquet(LEDGER)
    t0 = time.time()
    mv = event_moves(led)
    u = load_universe().set_index("symbol")
    mc = load_mcaps()
    mv["sector"] = mv.symbol.map(u["sector"]).fillna("?")
    mv["size"] = mv.symbol.map(lambda s: size_bucket(mc.get(s)) or "?")
    mv["abs"] = mv.ret.abs()
    mv["x"] = mv["abs"] / mv["base"]
    mv["recent"] = mv.reaction_date >= np.datetime64(dt.date.today() - dt.timedelta(days=3 * 365))

    def agg(g):
        return {"n": int(len(g)), "med_abs_pct": round(100 * float(g["abs"].median()), 2),
                "med_x_normal_day": round(float(g["x"].median()), 2),
                "p90_abs_pct": round(100 * float(g["abs"].quantile(0.9)), 2)}
    res = {"as_of": str(dt.date.today()), "events": int(len(mv)), "symbols": int(mv.symbol.nunique()),
           "span": [str(mv.reaction_date.min())[:10], str(mv.reaction_date.max())[:10]],
           "all": agg(mv), "last_3y": agg(mv[mv.recent]),
           "by_size": {k: agg(g) for k, g in mv.groupby("size")},
           "by_sector": {k: agg(g) for k, g in mv.groupby("sector")},
           "by_session": {k: agg(g) for k, g in mv.groupby(mv.session.fillna("unknown"))}}
    chk = {}
    for sname, g in mv.groupby(mv.session.fillna("unknown")):
        if sname == "after_close":       # the move should come the session AFTER the acceptance day
            chk[sname] = round(float((g["abs"] > g["prev"].abs()).mean()), 3)
        else:                            # the move should come ON the reaction session, not the next one
            chk[sname] = round(float((g["abs"] > g["next"].abs()).mean()), 3)
    res["timing_check_share_reaction_on_classified_day"] = chk
    mv["adj"] = np.where(mv.session == "after_close", mv["prev"].abs(), mv["next"].abs())   # the rival session
    peak = np.maximum(mv["abs"], mv["adj"])
    sig = mv[(peak >= 0.04) & (peak >= 3 * mv["base"])]
    res["timing_check_big_moves"] = {      # of the 4%+ (and 3x normal) moves: share on the classified session
        k: {"n": int(len(g)), "share": round(float((g["abs"] > g["adj"]).mean()), 3)}
        for k, g in sig.groupby(sig.session.fillna("unknown"))}
    big = mv[mv["abs"] >= 0.03]                    # moves of 3%+: how much of the day's move was already in the open
    res["open_gap_share_of_move_3pct_plus"] = {
        k: round(float((g["gap"].abs() / g["abs"]).clip(upper=2).median()), 2)
        for k, g in big.groupby(big.session.fillna("unknown"))}
    res["tv_forward_check"] = tv_forward_check(led)
    res["runtime_s"] = round(time.time() - t0, 1)
    atomic_write_json(CACHE / "_stats.json", res, indent=1, default=str)
    print(json.dumps({k: res[k] for k in ("events", "symbols", "span", "all", "last_3y", "by_size",
                                          "by_session", "timing_check_share_reaction_on_classified_day",
                                          "timing_check_big_moves",
                                          "open_gap_share_of_move_3pct_plus", "tv_forward_check", "runtime_s")},
                     indent=1, default=str))
    print("by_sector:")
    for k, v in sorted(res["by_sector"].items(), key=lambda kv: -kv[1]["med_abs_pct"]):
        print(f"  {k:26} n={v['n']:>6}  med|move|={v['med_abs_pct']:>5}%  x normal day={v['med_x_normal_day']}")
    return res


# ------------------------------------------------------------------ CLI
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("probe", "build", "nightly", "calendar", "stats"):
        p = sub.add_parser(name)
        p.add_argument("--rate", type=float, default=RATE, help="requests/s (capped at 10)")
        p.add_argument("--offline", action="store_true", help="serve everything from data/edgar_cache")
        p.add_argument("--max-age-h", type=float, default=20.0, help="build: refetch main JSON older than this")
        p.add_argument("--budget-s", type=float, default=None, help="stop fetching after this many seconds")
        p.add_argument("--calendar", action="store_true", help="build: also write the calendar")
        p.add_argument("--n", type=int, default=40)
        p.add_argument("--seed", type=int, default=7)
    a = ap.parse_args(argv)
    if a.cmd == "probe":
        probe(a)
        return 0
    if a.cmd in ("build", "nightly"):
        if a.cmd == "nightly" and a.budget_s is None:
            a.budget_s = 900.0
        try:
            return run_build(a, nightly=a.cmd == "nightly")
        except EdgarBlocked as e:
            print(f"earnings_ledger: STOPPED — {e}", file=sys.stderr)
            Checkpoint(mode=a.cmd, last_index_date=Checkpoint.read().get("last_index_date")).update(
                force=True, phase="blocked", error=str(e))
            return 2
    if a.cmd == "calendar":
        run_calendar(a)
        return 0
    if a.cmd == "stats":
        run_stats(a)
        return 0
    return 1


if __name__ == "__main__":
    sys.exit(main())
