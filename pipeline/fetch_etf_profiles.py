#!/usr/bin/env python3
"""Polite crawler of TradingView fund pages -> one profile per ETF + the code->label maps.

For every fund in data/etf/scan.json (largest AUM first) it GETs the public
symbol page https://www.tradingview.com/symbols/<EXCH>-<SYM>/ (anonymous,
browser UA, gzip), reads the <script type="application/prs.init-data+json">
blob whose data.symbol describes the fund, and keeps: description, index
tracked, launch date, issuer/brand/advisor, legal structure, replication,
tax treatment, dividend treatment, region, homepage, ISIN/CUSIP, top-10
holdings (all fields), asset-type + sector + region exposure, holdings count.
The rendered "Classification" block (Asset Class|Equity|Category|Size and
style|Focus|Large cap|...) pairs each scanner code/hash with its label; those
pairs, voted across the crawl, become data/etf/labels.json.

A second, lighter page (/holdings/) carries the holdings "as of" date
(holding_report_date) that the main page omits; it is fetched after the main
pages (phase 2 of --seed, and alongside each refresh in --budget runs).

Politeness (brief §8): <= 3 concurrent requests, jittered >= 0.4 s gaps between
request starts, exponential backoff shared by all workers on 429/403/5xx (and
the gap widens), stop after 20 consecutive failed requests, checkpoint every
fund (one atomic file each) so a restart resumes where it stopped. A single-
instance lock keeps a nightly run from overlapping the seed.

  python3 pipeline/fetch_etf_profiles.py --seed            # every fund still missing (+ hd phase)
  python3 pipeline/fetch_etf_profiles.py --budget 400      # nightly: new funds, then oldest > 28 d
  python3 pipeline/fetch_etf_profiles.py --only SPY,QQQ    # these funds now
  python3 pipeline/fetch_etf_profiles.py --labels-only     # rebuild labels.json from what is on disk
  python3 pipeline/fetch_etf_profiles.py --status          # one line of crawl progress

Log: logs/etf_profiles.log. Checkpoints: data/etf/profiles/f/*.json + _crawl_state.json.
"""
import argparse
import collections
import fcntl
import html as htmlmod
import json
import os
import random
import re
import signal
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import etf_common as ec  # noqa: E402

MAX_WORKERS = 3
MIN_GAP = 0.4                 # s between request starts; actual gap = gap * U(1, 2)
MAX_GAP = 6.0
REFRESH_DAYS = 28
MAX_CONSEC_FAIL = 20
MAX_ATTEMPTS = 5
LOG_PATH = ec.LOGS / "etf_profiles.log"
LOCK_PATH = ec.PROFILES_DIR / ".crawl.lock"

BLOB_RE = re.compile(r'<script[^>]*type="application/prs\.init-data\+json"[^>]*>(.*?)</script>', re.S)
STRIP_RE = re.compile(r"<script\b.*?</script>|<style\b.*?</style>|<noscript\b.*?</noscript>", re.S | re.I)
TAG_RE = re.compile(r"<[^>]+>")
INVISIBLE = dict.fromkeys(map(ord, "﻿​‌‍‪‬⁠\xa0"), " ")

# rendered "Classification" keys -> the scanner field whose code/hash they label
CLS_FIELD = {
    "Asset Class": "asset_class", "Category": "category", "Focus": "focus", "Niche": "niche",
    "Strategy": "strategy", "Geography": "holdings_region", "Weighting scheme": "weighting_scheme",
    "Selection criteria": "selection_criteria",
}
CLS_STOP = {"Profile", "What's in the fund", "Exposure type", "Top 10 holdings", "Community",
            "News", "Ideas", "Breakdown by region", "Key stats", "Fund info"}
KEEP_FIELDS = (
    "index_tracked", "launch_date", "issuer", "brand", "primary_advisor", "distributor",
    "legal_structure_tr", "replication_method_tr", "tax_type_tr", "tax_type_dist_tr",
    "dividend_treatment", "holdings_region_specific_tr", "homepage", "cusip",
    "holding_report_date", "top_holdings", "etf_asset_type_exposure", "etf_region_exposure",
    "etf_holdings_count", "first_bar_time_1d", "shares_outstanding", "expense_ratio", "aum",
    "actively_managed", "asset_class", "category", "focus", "niche", "strategy",
    "weighting_scheme", "selection_criteria", "holdings_region", "leverage", "index_provider",
    "all_time_high", "all_time_high_day", "instrument_name", "short_name", "pro_symbol",
)

_log_lock = threading.Lock()


def log(msg):
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    with _log_lock:
        print(line, flush=True)
        try:
            ec.LOGS.mkdir(parents=True, exist_ok=True)
            with open(LOG_PATH, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except OSError:
            pass


# --------------------------------------------------------------------------- parsing
def _flatten_text(node):
    """ast_business_description {type:root, children:[str | {children:[...]}, ...]} -> text."""
    if node is None:
        return ""
    if isinstance(node, str):
        return node
    if isinstance(node, list):
        return "".join(_flatten_text(n) for n in node)
    if isinstance(node, dict):
        if "children" in node:
            return _flatten_text(node["children"])
        for k in ("text", "value", "content"):
            if isinstance(node.get(k), str):
                return node[k]
    return ""


def symbol_blobs(html):
    """Every data.symbol dict in the page's init-data blobs."""
    out = []
    for raw in BLOB_RE.findall(html):
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(d, dict):
            continue
        for v in d.values():
            if isinstance(v, dict) and isinstance(v.get("data"), dict):
                sym = v["data"].get("symbol")
                if isinstance(sym, dict):
                    out.append(sym)
    return out


FUND_KEYS = ("ast_business_description", "issuer", "top_holdings", "index_tracked",
             "etf_asset_type_exposure", "legal_structure_tr")


def find_symbol_blob(html, tvsym=None, need=None):
    """The data.symbol dict that describes the fund: must carry `need` when given, else
    the one with the most fund fields (ties -> pro_symbol match, then size)."""
    best, best_score = None, None
    for sym in symbol_blobs(html):
        if need and need not in sym:
            continue
        score = (sum(1 for k in FUND_KEYS if k in sym),
                 1 if tvsym and sym.get("pro_symbol") == tvsym else 0, len(sym))
        if best_score is None or score > best_score:
            best, best_score = sym, score
    return best


def page_tokens(html):
    """Rendered text tokens (tags stripped, entities decoded, invisible chars removed)."""
    body = STRIP_RE.sub(" ", html)
    out = []
    for t in TAG_RE.split(body):
        t = htmlmod.unescape(t).translate(INVISIBLE).strip()
        if t:
            out.append(ec.WS_RE.sub(" ", t))
    return out


def classification_pairs(tokens):
    """{'Asset Class': 'Equity', 'Category': 'Size and style', ...} from the rendered block."""
    try:
        i = tokens.index("Classification")
    except ValueError:
        return {}
    pairs, j, end = {}, i + 1, min(len(tokens), i + 60)
    while j < end:
        t = tokens[j]
        if t in CLS_STOP:
            break
        if t in CLS_FIELD and j + 1 < len(tokens):
            nxt = tokens[j + 1]
            if nxt not in CLS_FIELD and nxt not in CLS_STOP:
                pairs[t] = nxt
                j += 2
                continue
        j += 1
    return pairs


def parse_fund_page(html, tvsym=None):
    """Main fund page -> profile dict (None when the page carries no fund blob)."""
    sym = find_symbol_blob(html, tvsym)
    if not sym:
        return None
    prof = {k: sym.get(k) for k in KEEP_FIELDS if sym.get(k) is not None}
    desc = _flatten_text(sym.get("ast_business_description"))
    if desc:
        prof["description"] = ec.WS_RE.sub(" ", desc).strip()
    isin = sym.get("isin_displayed") or sym.get("isin")
    if isin:
        prof["isin"] = isin
    cls = classification_pairs(page_tokens(html))
    if cls:
        prof["cls"] = cls
    return prof


def parse_holdings_page(html, tvsym=None):
    """/holdings/ page -> {'holding_report_date': epoch, 'etf_holdings_count': n} or None."""
    sym = find_symbol_blob(html, tvsym, need="holding_report_date")
    if not sym:
        return None
    out = {}
    for k in ("holding_report_date", "etf_holdings_count"):
        if sym.get(k) is not None:
            out[k] = sym[k]
    return out


# --------------------------------------------------------------------------- labels
def leverage_label(row):
    flag = row.get("leveraged_flag") or ""
    ratio = row.get("leverage_ratio") or ""
    if flag in ("", "Non-leveraged") and not ratio:
        return "Non-leveraged"
    return f"{flag} {ratio}".strip()


def harvest_labels(profiles, scan_rows):
    """Vote code -> label across the crawl. profiles {tvsym: prof}; scan_rows {tvsym: row}."""
    votes = collections.defaultdict(lambda: collections.defaultdict(collections.Counter))
    for tvsym, prof in profiles.items():
        cls = prof.get("cls") or {}
        row = scan_rows.get(tvsym) or {}
        for key, field in CLS_FIELD.items():
            lab = cls.get(key)
            code = prof.get(field) if prof.get(field) is not None else row.get(field)
            if lab and code is not None and code != "":
                votes[field][str(code)][lab] += 1
    for row in scan_rows.values():          # leverage hash: co-occurs with flag + ratio
        code = row.get("leverage")
        if code:
            votes["leverage"][str(code)][leverage_label(row)] += 1
    maps, conflicts = {}, []
    for field, codes in votes.items():
        m = {}
        for code, cnt in codes.items():
            (lab, n), *rest = cnt.most_common()
            m[code] = lab
            if rest and rest[0][1] > 0.1 * n:
                conflicts.append({"field": field, "code": code, "votes": dict(cnt)})
        maps[field] = dict(sorted(m.items()))
    return {"maps": maps, "conflicts": conflicts,
            "votes": {f: {c: dict(cnt) for c, cnt in codes.items()} for f, codes in votes.items()}}


def load_profiles():
    out = {}
    if not ec.PROFILE_FILES.exists():
        return out
    for p in ec.PROFILE_FILES.glob("*.json"):
        d = ec.read_json(p)
        if isinstance(d, dict) and d.get("tv"):
            out[d["tv"]] = d
    return out


def write_labels(scan_rows=None, profiles=None):
    if scan_rows is None:
        scan_rows = (ec.read_json(ec.SCAN_JSON, {}) or {}).get("rows") or {}
    if profiles is None:
        profiles = load_profiles()
    lab = harvest_labels(profiles, scan_rows)
    out = {"generated": time.strftime("%Y-%m-%dT%H:%M:%S"), "n_profiles": len(profiles),
           "maps": lab["maps"], "conflicts": lab["conflicts"], "votes": lab["votes"]}
    ec.write_json_atomic(ec.LABELS_JSON, out, indent=1, compact=False)
    return out


# --------------------------------------------------------------------------- crawling
class Pacer:
    """One clock for all workers: jittered gaps between request starts + shared backoff."""

    def __init__(self, gap=MIN_GAP):
        self.floor = gap                      # --gap raises the floor the gap relaxes back to
        self.lock = threading.Lock()
        self.gap = gap
        self.next_t = 0.0
        self.pause_until = 0.0

    def wait(self, stop):
        with self.lock:
            now = time.monotonic()
            t = max(now, self.next_t, self.pause_until)
            self.next_t = t + self.gap * (1 + random.random())
        while not stop.is_set():
            d = t - time.monotonic()
            if d <= 0:
                return True
            time.sleep(min(d, 1.0))
        return False

    def backoff(self, secs):
        with self.lock:
            self.pause_until = max(self.pause_until, time.monotonic() + secs)
            self.gap = min(MAX_GAP, self.gap * 1.6)

    def ok(self):
        with self.lock:
            self.gap = max(self.floor, self.gap * 0.97)


class Crawl:
    def __init__(self, state):
        self.state = state
        self.pacer = Pacer(max(MIN_GAP, float(state.get("_gap") or MIN_GAP)))
        self.workers = max(1, min(MAX_WORKERS, int(state.get("_workers") or MAX_WORKERS)))
        self.stop = threading.Event()
        self.lock = threading.Lock()
        self.consec_fail = 0
        self.stop_reason = None
        self.n_ok = self.n_fail = self.n_gone = 0
        self.codes = collections.Counter()

    def _get(self, url):
        """GET with retries/backoff -> (status, text) ; status 200/404 are final."""
        last = None
        for attempt in range(MAX_ATTEMPTS):
            if not self.pacer.wait(self.stop):
                return None, "stopped"
            st, body = ec.http_get(url)
            self.codes[st] += 1
            if st == 200:
                with self.lock:
                    self.consec_fail = 0
                self.pacer.ok()
                return 200, body.decode("utf-8", "replace")
            if st == 404:
                with self.lock:
                    self.consec_fail = 0
                return 404, ""
            last = st
            with self.lock:
                self.consec_fail += 1
                n = self.consec_fail
            if n >= MAX_CONSEC_FAIL:
                self.halt(f"{n} consecutive failed requests (last HTTP {st}) - stopping; "
                          "TradingView may be refusing page fetches")
                return st, ""
            if st in (403, 429) or st is None or (isinstance(st, int) and st >= 500):
                ra = None
                try:
                    ra = float(body.decode() or "nan") if st in (403, 429) else None
                except ValueError:
                    ra = None
                wait = (ra if ra and ra == ra else 0) or (15 * 2 ** attempt)
                wait = min(wait, 600) * (1 + random.random() * 0.3)
                log(f"  HTTP {st} on {url} - backing off {wait:.0f}s (attempt {attempt + 1}/"
                    f"{MAX_ATTEMPTS}, {n} consecutive failures)")
                self.pacer.backoff(wait)
                continue
            return st, ""          # other 4xx: no point retrying
        return last, ""

    def halt(self, reason):
        if not self.stop.is_set():
            self.stop_reason = reason
            log("STOP: " + reason)
            self.stop.set()

    def fetch_main(self, tvsym, scan_row):
        st, text = self._get(ec.page_url(tvsym))
        now = time.strftime("%Y-%m-%dT%H:%M:%S")
        if st == 404:
            self.n_gone += 1
            self.state.setdefault("gone", {})[tvsym] = now[:10]
            log(f"  404 {tvsym}")
            return "gone"
        if st != 200:
            self._fail(tvsym, st, "main")
            return "fail"
        prof = parse_fund_page(text, tvsym)
        if not prof:
            self._fail(tvsym, "noblob", "main")
            return "fail"
        old = ec.read_json(ec.profile_path(tvsym), {}) or {}
        prof["tv"] = tvsym
        prof["fetched_at"] = now
        for k in ("holding_report_date", "hd_fetched_at"):      # keep the last hd until refreshed
            if k not in prof and k in old:
                prof[k] = old[k]
        ec.write_json_atomic(ec.profile_path(tvsym), prof)
        self.n_ok += 1
        self.state.get("fail", {}).pop(tvsym, None)
        th = prof.get("top_holdings") or []
        log(f"  ok {tvsym} top={len(th)} cls={len(prof.get('cls') or {})} "
            f"aum={(scan_row.get('aum') or 0) / 1e9:.2f}bn")
        return "ok"

    def fetch_hd(self, tvsym):
        st, text = self._get(ec.page_url(tvsym, "holdings/"))
        if st not in (200, 404):
            self._fail(tvsym, st, "hd")
            return "fail"
        got = parse_holdings_page(text, tvsym) or {} if st == 200 else {}   # 404 = no list
        p = ec.profile_path(tvsym)
        prof = ec.read_json(p, {}) or {}
        if not prof:
            return "fail"
        prof["holding_report_date"] = got.get("holding_report_date")
        prof["hd_fetched_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
        ec.write_json_atomic(p, prof)
        log(f"  hd {tvsym} {ec.epoch_to_date(got.get('holding_report_date'))}")
        return "ok"

    def _fail(self, tvsym, code, what):
        self.n_fail += 1
        f = self.state.setdefault("fail", {}).setdefault(tvsym, {"n": 0})
        f.update(n=f["n"] + 1, code=code, what=what, at=time.strftime("%Y-%m-%dT%H:%M:%S"))
        log(f"  FAIL {what} {tvsym} ({code})")

    def run(self, jobs, scan_rows, label, save_every=10, labels_every=250):
        """jobs: [(kind, tvsym)] processed by MAX_WORKERS threads in order."""
        it = iter(jobs)
        it_lock = threading.Lock()
        done = [0]
        t0 = time.time()
        total = len(jobs)

        def worker():
            while not self.stop.is_set():
                with it_lock:
                    try:
                        kind, tvsym = next(it)
                    except StopIteration:
                        return
                try:
                    if kind == "main":
                        self.fetch_main(tvsym, scan_rows.get(tvsym) or {})
                    else:
                        self.fetch_hd(tvsym)
                except Exception as e:  # noqa: BLE001 - one bad page never kills the crawl
                    self._fail(tvsym, f"{type(e).__name__}: {e}"[:120], kind)
                with it_lock:
                    done[0] += 1
                    n = done[0]
                if n % save_every == 0:
                    self.save_state(label)
                if n % 25 == 0 or n == total:
                    el = time.time() - t0
                    rate = n / el if el else 0
                    eta = (total - n) / rate / 60 if rate else 0
                    log(f"[{label}] {n}/{total} ok={self.n_ok} fail={self.n_fail} "
                        f"gone={self.n_gone} {rate:.2f}/s gap={self.pacer.gap:.2f}s "
                        f"ETA {eta:.0f} min")
                if kind == "main" and labels_every and self.n_ok and n % labels_every == 0:
                    try:
                        write_labels(scan_rows)
                    except Exception as e:  # noqa: BLE001
                        log(f"  labels refresh failed: {e}")

        threads = [threading.Thread(target=worker, daemon=True) for _ in range(self.workers)]
        for t in threads:
            t.start()
        for t in threads:
            while t.is_alive():
                t.join(timeout=1.0)
        self.save_state(label)
        return done[0]

    def save_state(self, label):
        with self.lock:
            st = self.state
            st.update(updated=time.strftime("%Y-%m-%dT%H:%M:%S"), phase=label,
                      run_ok=self.n_ok, run_fail=self.n_fail, run_gone=self.n_gone,
                      http_codes={str(k): v for k, v in self.codes.items()},
                      stop_reason=self.stop_reason,
                      profiles_on_disk=len(list(ec.PROFILE_FILES.glob("*.json")))
                      if ec.PROFILE_FILES.exists() else 0)
            ec.write_json_atomic(ec.CRAWL_STATE, st, indent=1, compact=False)


# --------------------------------------------------------------------------- planning
def _age_days(iso):
    try:
        return (time.time() - time.mktime(time.strptime(iso[:19], "%Y-%m-%dT%H:%M:%S"))) / 86400
    except (TypeError, ValueError):
        return 1e9


def _aum_usd(r):
    """US$ AUM for ordering (phase 2: non-US rows carry aum_usd; their aum is local currency)."""
    if "aum_usd" in r or ec.market_of("", r) != "US":
        return ec.num(r.get("aum_usd")) or 0
    return ec.num(r.get("aum")) or 0


def plan(mode, scan_rows, state, budget=None, only=None, hd=True):
    by_aum = sorted(scan_rows, key=lambda s: -_aum_usd(scan_rows[s]))
    have = {}
    if ec.PROFILE_FILES.exists():
        for p in ec.PROFILE_FILES.glob("*.json"):
            d = ec.read_json(p, {}) or {}
            if d.get("tv"):
                have[d["tv"]] = d
    gone = state.get("gone") or {}
    jobs = []
    if mode == "only":
        want = []
        idx = {ec.plain(s): s for s in scan_rows if ec.market_of(s, scan_rows[s]) == "US"}
        idx.update({ec.fund_key(s, ec.market_of(s, scan_rows[s])).upper(): s for s in scan_rows})
        for x in only:
            x = x.strip().upper()
            if not x:
                continue
            want.append(x if ":" in x else idx.get(x, x))
        jobs = [("main", s) for s in want if ":" in s]
        if hd:
            jobs += [("hd", s) for s in want if ":" in s]
        return jobs
    missing = [s for s in by_aum if s not in have and _age_days((gone.get(s) or "") + "T00:00:00") > 7]
    if mode == "seed":
        jobs = [("main", s) for s in missing]
        if hd:
            # phase 2: holdings date for every fund that has (or will have) a profile
            jobs += [("hd", s) for s in by_aum if not (have.get(s) or {}).get("hd_fetched_at")]
        return jobs
    # budget: new funds first, then the oldest profiles past REFRESH_DAYS
    stale = sorted((s for s in have if s in scan_rows
                    and _age_days(have[s].get("fetched_at")) > REFRESH_DAYS),
                   key=lambda s: have[s].get("fetched_at") or "")
    pick = (missing + stale)[: budget or 0]
    jobs = [("main", s) for s in pick]
    if hd:
        jobs += [("hd", s) for s in pick]
    return jobs


def status_line():
    st = ec.read_json(ec.CRAWL_STATE, {}) or {}
    rows = (ec.read_json(ec.SCAN_JSON, {}) or {}).get("rows") or {}
    have = {p.stem for p in ec.PROFILE_FILES.glob("*.json")} if ec.PROFILE_FILES.exists() else set()
    aum_all = sum(_aum_usd(r) for r in rows.values()) or 1
    aum_have = sum(_aum_usd(r) for s, r in rows.items()
                   if s.replace(":", "-").replace("/", ".") in have)
    return (f"profiles {len(have)}/{len(rows)} funds ({aum_have / aum_all:.1%} of AUM); "
            f"phase {st.get('phase')} updated {st.get('updated')} ok={st.get('run_ok')} "
            f"fail={st.get('run_fail')} stop={st.get('stop_reason')}")


def crawl_workers(args):
    return max(1, min(MAX_WORKERS, args.workers))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--seed", action="store_true", help="every fund still missing a profile")
    g.add_argument("--budget", type=int, help="nightly: N funds (new first, then oldest > 28 d)")
    g.add_argument("--only", help="comma list of tickers (SPY, AMEX:SPY or a fund key like 069500.KR)")
    g.add_argument("--labels-only", action="store_true", help="rebuild labels.json and exit")
    g.add_argument("--status", action="store_true", help="print crawl progress and exit")
    ap.add_argument("--no-hd", action="store_true", help="skip the /holdings/ date pages")
    ap.add_argument("--workers", type=int, default=MAX_WORKERS, help=f"concurrent requests (1-{MAX_WORKERS})")
    ap.add_argument("--gap", type=float, default=MIN_GAP,
                    help="s between request starts (floor; >= the default). 2026-11-06: TradingView answered "
                         "HTTP 403 to a 3-worker 0.4 s seed run beside the bars seed; --workers 1 --gap 2 "
                         "= the US seed's measured average pace")
    ap.add_argument("--start-delay", type=float, default=0, help="seconds to wait before the first request")
    args = ap.parse_args(argv)

    if args.status:
        print(status_line())
        return 0
    scan = ec.read_json(ec.SCAN_JSON, {}) or {}
    scan_rows = scan.get("rows") or {}
    if args.labels_only:
        out = write_labels(scan_rows)
        print(f"labels.json: {out['n_profiles']} profiles, "
              + ", ".join(f"{k} {len(v)}" for k, v in out["maps"].items())
              + f", {len(out['conflicts'])} conflicts")
        return 0
    if not scan_rows:
        log("no data/etf/scan.json - run fetch_etf_scan.py first")
        return 2

    ec.PROFILE_FILES.mkdir(parents=True, exist_ok=True)
    lock_f = open(LOCK_PATH, "w")
    try:
        fcntl.flock(lock_f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log("another fetch_etf_profiles.py holds the crawl lock - exiting")
        return 3
    lock_f.write(str(os.getpid()))
    lock_f.flush()

    state = ec.read_json(ec.CRAWL_STATE, {}) or {}
    mode = "seed" if args.seed else "budget" if args.budget is not None else "only"
    state.update(mode=mode, started=time.strftime("%Y-%m-%dT%H:%M:%S"), pid=os.getpid(),
                 stop_reason=None)
    state["_workers"], state["_gap"] = args.workers, args.gap
    jobs = plan(mode, scan_rows, state, budget=args.budget,
                only=(args.only or "").split(",") if args.only else None, hd=not args.no_hd)
    n_main = sum(1 for k, _ in jobs if k == "main")
    log(f"start {mode}: {n_main} fund pages + {len(jobs) - n_main} holdings-date pages "
        f"(workers {crawl_workers(args)}, gap >= {max(MIN_GAP, args.gap)}s)")
    crawl = Crawl(state)
    if args.start_delay > 0:
        log(f"start delay {args.start_delay:.0f}s (cool-down)")
        time.sleep(args.start_delay)

    def on_term(signum, _frame):
        crawl.halt(f"signal {signum}")
    signal.signal(signal.SIGTERM, on_term)
    signal.signal(signal.SIGINT, on_term)

    main_jobs = [j for j in jobs if j[0] == "main"]
    hd_jobs = [j for j in jobs if j[0] == "hd"]
    if main_jobs:
        crawl.run(main_jobs, scan_rows, f"{mode}:main")
    if hd_jobs and not crawl.stop.is_set():
        if mode == "seed":    # only funds that now have a profile
            hd_jobs = [j for j in hd_jobs if ec.profile_path(j[1]).exists()]
        crawl.run(hd_jobs, scan_rows, f"{mode}:hd", labels_every=0)
    lab = write_labels(scan_rows)
    crawl.state["finished"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    crawl.save_state(f"{mode}:done" if not crawl.stop.is_set() else f"{mode}:stopped")
    log(f"done {mode}: ok={crawl.n_ok} fail={crawl.n_fail} gone={crawl.n_gone} "
        f"http={dict(crawl.codes)} labels="
        + ",".join(f"{k}:{len(v)}" for k, v in lab["maps"].items())
        + (f" STOPPED: {crawl.stop_reason}" if crawl.stop_reason else ""))
    log(status_line())
    return 1 if crawl.stop_reason and not crawl.stop_reason.startswith("signal") else 0


if __name__ == "__main__":
    sys.exit(main())
