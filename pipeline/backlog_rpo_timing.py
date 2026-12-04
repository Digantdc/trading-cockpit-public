#!/usr/bin/env python3
"""backlog_rpo_timing.py — the share of backlog due within 12 months, read from each filing's XBRL instance.

Why a parser (2026-10-19): companies tag the timing of their remaining performance obligations with a DIMENSION —
us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionStartDateAxis (a typed member holding the
band's start date) — carrying the band's share (RevenueRemainingPerformanceObligationPercentage) or amount
(RevenueRemainingPerformanceObligation) and its length (…ExpectedTimingOfSatisfactionPeriod1, an ISO duration such as
P12M). The SEC JSON APIs (frames, companyconcept) serve only non-dimensional facts, so the bands live only in the
filing: only 22 current filers tag the share without a dimension, which is all build_backlog.py could read before.

Source: https://www.sec.gov/Archives/edgar/data/<cik>/<accession>/ — index.json → the extracted instance (*_htm.xml for
inline XBRL), fetched gzip (~10:1). A filing never changes, so results are cached per accession for good in
data/backlog_cache/rpo_timing.json as {accession: {instant: {"m": months, "p": share, "a": amount, "t": total}}}.

SEC GATE. On 2026-10-19 www.sec.gov answered 403 "Your Request Originates from an Undeclared Automated Tool" to this
machine while data.sec.gov worked. Every run therefore starts with ONE probe; on a 403 the run is skipped (no retries,
no hammering) and data/backlog_cache/rpo_timing_status.json says "blocked". When SEC allows again, the nightly
build_backlog.py run fills the cache under a time budget, newest filings first.

Usage:
  python3 pipeline/backlog_rpo_timing.py probe                 # one request: is the archive open?
  python3 pipeline/backlog_rpo_timing.py backfill --budget-s 1800   # fill the cache now (detach for long runs)
  python3 pipeline/backlog_rpo_timing.py report [SYM ...]       # what was parsed for these companies
  python3 pipeline/backlog_rpo_timing.py selftest               # parse the built-in sample instances
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

CACHE_DIR = ROOT / "data" / "backlog_cache"
RESULTS = CACHE_DIR / "rpo_timing.json"
STATUS = CACHE_DIR / "rpo_timing_status.json"
ARCHIVE = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/"
PROBE_URL = "https://www.sec.gov/Archives/edgar/data/789019/000119312526323660/index.json"   # a Microsoft 10-K folder
AXIS = "RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionStartDateAxis"
PER_FILING_MAX_MB = 40
PARSER_V = 4                       # v2: consecutive bands summed up to 12 months; v3: timing-only extension axes allowed
                                   # (Lockheed) + company-specific "within the next year" facts (Boeing); v4: bands keyed by
                                   # context, so cumulative bands sharing a start date (Lockheed's 10-K: 12m and 24m) stay apart
TIMING_DIM = re.compile(r"TimingOfSatisfaction|PerformanceObligation\w*Period|RemainingPerformanceObligation\w*Axis|FiscalYearAxis|TimeBandAxis|RecognitionPeriodAxis", re.I)
TWELVE_M = re.compile(r"(?:WithinNext(?:Fiscal)?Year|Next(?:Twelve|12)Months?|Within(?:One|1)Year|Within(?:Twelve|12)Months|NextFiscalYear)Member", re.I)
_EXPL_DIM = re.compile(r"<(?:[\w-]+:)?explicitMember\b[^>]*dimension=\"([^\"]+)\"[^>]*>\s*([^<\s]+)\s*<", re.S)
_ANY_FACT = re.compile(r"<((?:[\w-]+:)?\w*RemainingPerformanceObligation\w*)[\s][^>]*?contextRef=\"([^\"]+)\"[^>]*>\s*([^<]*?)\s*</", re.S)

_CTX = re.compile(r"<(?:[\w-]+:)?context\b[^>]*\bid=\"([^\"]+)\"[^>]*>(.*?)</(?:[\w-]+:)?context>", re.S)
_TYPED = re.compile(r"<(?:[\w-]+:)?typedMember\b[^>]*dimension=\"[^\"]*?" + AXIS + r"\"[^>]*>\s*<[^>]+>\s*([^<\s]+)\s*<", re.S)
_EXPL = re.compile(r"<(?:[\w-]+:)?explicitMember\b", re.S)
_TYPED_ANY = re.compile(r"<(?:[\w-]+:)?typedMember\b", re.S)
_INSTANT = re.compile(r"<(?:[\w-]+:)?instant>\s*([\d-]{10})\s*<", re.S)
_ENDDATE = re.compile(r"<(?:[\w-]+:)?endDate>\s*([\d-]{10})\s*<", re.S)


def _fact(name):
    # <us-gaap:NAME ... contextRef="c" ...>value</us-gaap:NAME> — the name must end at a space or '>'
    return re.compile(r"<(?:[\w-]+:)?" + name + r"[\s>][^>]*?contextRef=\"([^\"]+)\"[^>]*>\s*([^<]*?)\s*</", re.S)


_PCT = _fact("RevenueRemainingPerformanceObligationPercentage")
_AMT = _fact("RevenueRemainingPerformanceObligation")
_PER = _fact("RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionPeriod1")
_DUR = re.compile(r"^P(?:(\d+(?:\.\d+)?)Y)?(?:(\d+(?:\.\d+)?)M)?(?:(\d+(?:\.\d+)?)D)?$")


def months_of(iso):
    m = _DUR.match((iso or "").strip().upper())
    if not m or not any(m.groups()):
        return None
    y, mo, dd = (float(x) if x else 0.0 for x in m.groups())
    return round(y * 12 + mo + dd / 30.44)


def _num(s):
    try:
        return float(str(s).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def parse_instance(xml):
    """{instant: {"m": months, "p": share, "a": amount, "t": total RPO, "bands": n}} for the FIRST time band at each
    balance date (the band starting right after it). Contexts that carry any other dimension (a segment, a product
    line, Microsoft's 'commercial' RPO) are ignored: the page is about the whole company."""
    ctx = {}
    for cid, body in _CTX.findall(xml):
        inst = _INSTANT.search(body) or _ENDDATE.search(body)
        if not inst:
            continue
        typed = _TYPED.search(body)
        expl = _EXPL_DIM.findall(body)
        other = [dm for dm, mem in expl if not TIMING_DIM.search(dm)]        # a segment, a product line, 'commercial'
        n_typed = len(_TYPED_ANY.findall(body))
        if typed and n_typed == 1 and not other:
            ctx[cid] = ("band", inst.group(1), typed.group(1)[:10])
        elif n_typed == 0 and not expl:
            ctx[cid] = ("total", inst.group(1), None)
        elif n_typed == 0 and not other and len(expl) == 1 and TWELVE_M.search(expl[0][1]):
            ctx[cid] = ("y1", inst.group(1), None)                          # "within the next fiscal year" member
    bands, totals = {}, {}                                   # bands keyed by CONTEXT: two bands may share a start
    for cid, v in _PCT.findall(xml):
        c = ctx.get(cid)
        if c and c[0] == "band" and _num(v) is not None:
            bands.setdefault(cid, {"inst": c[1], "start": c[2]})["p"] = _num(v)
    for cid, v in _AMT.findall(xml):
        c = ctx.get(cid)
        if c and _num(v) is not None:
            if c[0] == "band":
                bands.setdefault(cid, {"inst": c[1], "start": c[2]})["a"] = _num(v)
            else:
                totals[c[1]] = _num(v)
    for cid, v in _PER.findall(xml):
        c = ctx.get(cid)
        if c and c[0] == "band" and months_of(v) is not None:
            bands.setdefault(cid, {"inst": c[1], "start": c[2]}).setdefault("ms", set()).add(months_of(v))
    out = {}
    for inst in sorted({b["inst"] for b in bands.values()}):
        try:
            di = dt.date.fromisoformat(inst)
        except ValueError:
            continue
        t = totals.get(inst)
        mine = []
        for b in bands.values():
            if b["inst"] != inst:
                continue
            start = b["start"]
            try:
                ds = dt.date.fromisoformat(start)
            except ValueError:
                continue
            ms = sorted(b.get("ms") or [])
            m = 12 if 12 in ms else (ms[0] if ms else None)
            pv, a = b.get("p"), b.get("a")
            if pv is not None and 1 < pv <= 100:
                pv = pv / 100.0                                  # a few filers tag 45 for 45%
            if pv is None and a is not None and t:
                pv = a / t
            mine.append((ds, m, pv, a))
        mine = [x for x in mine if x[1] is not None and x[2] is not None and 0 <= x[2] <= 1.0001]
        mine.sort(key=lambda x: (x[0], x[1]))
        first = [x for x in mine if -5 <= (x[0] - di).days <= 45]   # bands starting right after the balance date
        if not first:
            continue
        f0 = first[0]                                        # the shortest band at the first start
        twelve = [x for x in mine if x[0] == f0[0] and x[1] == 12]
        if twelve:                                           # a 12-month band at the first start (plain or cumulative)
            out[inst] = {"m": 12, "p": round(min(twelve[0][2], 1.0), 4), "first": [f0[1], round(f0[2], 4)],
                         "t": t, "bands": len(mine)}
            continue
        # incremental bands: walk the shortest band at each start until they cover 12 months (6 + 6, four quarters)
        walk, seen_start = [], set()
        for x in mine:
            if x[0] >= f0[0] and x[0] not in seen_start:
                seen_start.add(x[0])
                walk.append(x)
        cum_p, cum_m = 0.0, 0
        for ds, m, pv, a in walk:
            if m is None or pv is None or not (0 <= pv <= 1.0001):
                break
            offset = (ds - f0[0]).days / 30.44
            if abs(offset - cum_m) > 1.5:
                break                                            # a gap or an overlapping (cumulative) band: stop
            if cum_m + m > 12.5 and cum_m > 0:
                break
            cum_p += pv
            cum_m += m
            if cum_m >= 11.5:
                break
        if 11.5 <= cum_m <= 12.5:
            m_out, p_out = 12, cum_p
        elif f0[1] > 12:
            m_out, p_out = f0[1], f0[2]                          # e.g. Alphabet: "just over half within 24 months"
        else:
            m_out, p_out = cum_m, cum_p                          # only a 6-month band disclosed before "thereafter"
        if not (0 < p_out <= 1.0001):
            continue
        out[inst] = {"m": int(round(m_out)), "p": round(min(p_out, 1.0), 4), "first": [f0[1], round(f0[2], 4)],
                     "t": t, "bands": len(mine)}
    # fallback (v3): no standard bands — company-specific facts for the next year (Boeing: …PercentRecognized on a
    # WithinNextFiscalYearMember; others: an amount element named for the next twelve months, no dimension)
    for tag, cid, val in _ANY_FACT.findall(xml):
        c = ctx.get(cid)
        v = _num(val)
        if not c or v is None or c[1] in out:
            continue
        local = tag.split(":")[-1]
        if c[0] == "y1" and re.search(r"Perc", local, re.I):
            pv = v / 100.0 if 1 < v <= 100 else v
            if 0 < pv <= 1:
                out[c[1]] = {"m": 12, "p": round(pv, 4), "first": [12, round(pv, 4)], "t": totals.get(c[1]), "bands": 0, "how": "member"}
        elif c[0] == "total" and re.search(r"NextTwelveMonths|Next12Months|WithinOneYear|WithinTwelveMonths", local) and totals.get(c[1]):
            pv = v / totals[c[1]]
            if 0 < pv <= 1:
                out[c[1]] = {"m": 12, "p": round(pv, 4), "first": [12, round(pv, 4)], "t": totals.get(c[1]), "bands": 0, "how": "element"}
    return out


# ------------------------------------------------------------------ fetch
def _edgar():
    from build_earnings_ledger import Edgar
    return Edgar(cache_dir=CACHE_DIR / "archive")


def _status(**kw):
    try:
        st = json.loads(STATUS.read_text())
    except (OSError, ValueError):
        st = {}
    st.update(kw)
    st["checked"] = dt.datetime.now().isoformat(timespec="seconds")
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    STATUS.write_text(json.dumps(st, indent=1))
    return st


def probe(edgar=None):
    """ONE plain request to a known filing folder, no retries, no sleep. True = the archive serves this machine."""
    import gzip
    import urllib.error
    import urllib.request
    from build_earnings_ledger import CTX, sec_ua
    req = urllib.request.Request(PROBE_URL, headers={"User-Agent": sec_ua(), "Accept-Encoding": "gzip"})
    try:
        with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
            raw = r.read()
            json.loads(gzip.decompress(raw) if raw[:2] == b"\x1f\x8b" else raw)
        _status(archive="ok", last_error=None)
        return True
    except urllib.error.HTTPError as e:
        body = e.read() or b""
        body = gzip.decompress(body) if body[:2] == b"\x1f\x8b" else body
        why = "Undeclared Automated Tool" if b"Undeclared Automated Tool" in body else f"HTTP {e.code}"
        _status(archive="blocked" if e.code == 403 else "error", last_error=why)
        return False
    except Exception as e:                                       # noqa: BLE001 — DNS / timeout
        _status(archive="error", last_error=str(e)[:200])
        return False


def _instance_name(index_json):
    items = (index_json.get("directory") or {}).get("item") or []
    names = [i.get("name", "") for i in items]
    pick = [n for n in names if n.endswith("_htm.xml")]
    if not pick:                                                 # pre-inline XBRL: the instance is the .xml that is
        pick = [n for n in names if n.endswith(".xml") and not re.search(r"(_cal|_def|_lab|_pre|FilingSummary|MetaLinks)", n)
                and not n.startswith("R")]                       # not a linkbase, not a rendered R page
    return pick[0] if pick else None


def parse_filing(edgar, cik, acc):
    base = ARCHIVE.format(cik=int(cik), acc=acc.replace("-", ""))
    idx = edgar.get_json(base + "index.json", f"idx/{acc}.json")
    name = _instance_name(idx or {})
    if not name:
        return {}
    raw = edgar.get(base + name, f"inst/{acc}.xml", kind="text")
    if raw is None or len(raw) > PER_FILING_MAX_MB * 1e6:
        return {}
    xml = raw.decode("utf-8", "replace") if isinstance(raw, (bytes, bytearray)) else raw
    edgar.path(f"inst/{acc}.xml").unlink(missing_ok=True)       # keep the parse, not the multi-MB instance
    return parse_instance(xml)


def load_results():
    try:
        return json.loads(RESULTS.read_text())
    except (OSError, ValueError):
        return {}


def fill(wanted, budget_s=240.0, edgar=None, verbose=True):
    """wanted: [(cik, accession)] newest first. Parses what is not cached yet, within budget_s, behind the gate.
    Returns the full results dict {accession: {instant: {...}}} (cached + new)."""
    from build_earnings_ledger import EdgarBlocked
    res = load_results()
    def stale(a):
        r = res.get(a)
        if r is None:
            return True
        if r.get("_v") == PARSER_V:
            return False
        has_band = any(isinstance(x, dict) and "p" in x for x in r.values())
        if has_band:
            return True                                       # v4 changed how bands combine: re-read every filing with one
        return r.get("_v") not in (3,)                        # empty under v3 rules stays empty under v4
    todo = [(c, a) for c, a in wanted if a and stale(a)]
    if not todo:
        return res
    edgar = edgar or _edgar()
    if not probe(edgar):
        if verbose:
            print(f"rpo_timing: SEC archive not serving this machine — {len(todo)} filings wait for the next run", flush=True)
        return res
    t0, n_new, n_hit = time.time(), 0, 0
    try:
        for cik, acc in todo:
            if time.time() - t0 > budget_s:
                break
            try:
                r = parse_filing(edgar, cik, acc)
            except EdgarBlocked:
                _status(archive="blocked", last_error="403 during the run")
                break
            except Exception as e:                               # noqa: BLE001 — one bad filing never stops the run
                r = {"_err": str(e)[:120]}
            r["_v"] = PARSER_V
            res[acc] = r
            n_new += 1
            if n_new % 50 == 0:                                  # checkpoint: a killed run keeps what it parsed
                tmp = RESULTS.with_suffix(".tmp")
                tmp.write_text(json.dumps(res, separators=(",", ":")))
                tmp.replace(RESULTS)
            n_hit += 1 if any(isinstance(v, dict) and "p" in v for v in r.values()) else 0
    finally:
        tmp = RESULTS.with_suffix(".tmp")
        tmp.write_text(json.dumps(res, separators=(",", ":")))
        tmp.replace(RESULTS)
        left = sum(1 for c, a in wanted if a and stale(a))
        _status(parsed=len(res), with_band=sum(1 for v in res.values() if any(isinstance(x, dict) and "p" in x for x in v.values())),
                last_run_new=n_new, waiting=left)
    if verbose:
        print(f"rpo_timing: parsed {n_new} filings in {time.time() - t0:.0f}s ({n_hit} with a timing band); "
              f"{sum(1 for c, a in wanted if a and stale(a))} still waiting", flush=True)
    return res


def lookup(res, acc, end):
    """The parsed first band for balance date `end` from filing `acc` (±10 days), or None."""
    r = res.get(acc) or {}
    try:
        de = dt.date.fromisoformat(end)
    except ValueError:
        return None
    best = None
    for inst, v in r.items():
        if inst.startswith("_") or not isinstance(v, dict):
            continue
        try:
            gap = abs((dt.date.fromisoformat(inst) - de).days)
        except ValueError:
            continue
        if gap <= 10 and (best is None or gap < best[0]):
            best = (gap, v)
    return best[1] if best else None


# ------------------------------------------------------------------ selftest
SAMPLE_PCT = """<xbrli:xbrl xmlns:xbrli="x" xmlns:xbrldi="y" xmlns:us-gaap="z">
<xbrli:context id="c-1"><xbrli:entity><xbrli:identifier scheme="s">1</xbrli:identifier></xbrli:entity>
 <xbrli:period><xbrli:instant>2026-06-30</xbrli:instant></xbrli:period></xbrli:context>
<xbrli:context id="c-2"><xbrli:entity><xbrli:identifier scheme="s">1</xbrli:identifier><xbrli:segment>
 <xbrldi:typedMember dimension="us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionStartDateAxis"><us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionStartDateAxis.domain>2026-07-01</us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionStartDateAxis.domain></xbrldi:typedMember>
 </xbrli:segment></xbrli:entity><xbrli:period><xbrli:instant>2026-06-30</xbrli:instant></xbrli:period></xbrli:context>
<xbrli:context id="c-3"><xbrli:entity><xbrli:identifier scheme="s">1</xbrli:identifier><xbrli:segment>
 <xbrldi:typedMember dimension="us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionStartDateAxis"><us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionStartDateAxis.domain>2027-07-01</us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionStartDateAxis.domain></xbrldi:typedMember>
 </xbrli:segment></xbrli:entity><xbrli:period><xbrli:instant>2026-06-30</xbrli:instant></xbrli:period></xbrli:context>
<xbrli:context id="c-4"><xbrli:entity><xbrli:identifier scheme="s">1</xbrli:identifier><xbrli:segment>
 <xbrldi:explicitMember dimension="srt:ProductOrServiceAxis">msft:CommercialMember</xbrldi:explicitMember>
 <xbrldi:typedMember dimension="us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionStartDateAxis"><us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionStartDateAxis.domain>2026-07-01</us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionStartDateAxis.domain></xbrldi:typedMember>
 </xbrli:segment></xbrli:entity><xbrli:period><xbrli:instant>2026-06-30</xbrli:instant></xbrli:period></xbrli:context>
<us-gaap:RevenueRemainingPerformanceObligation contextRef="c-1" unitRef="usd" decimals="-6">104000000000</us-gaap:RevenueRemainingPerformanceObligation>
<us-gaap:RevenueRemainingPerformanceObligationPercentage contextRef="c-2" unitRef="pure" decimals="2">0.45</us-gaap:RevenueRemainingPerformanceObligationPercentage>
<us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionPeriod1 contextRef="c-2">P12M</us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionPeriod1>
<us-gaap:RevenueRemainingPerformanceObligationPercentage contextRef="c-3" unitRef="pure" decimals="2">0.30</us-gaap:RevenueRemainingPerformanceObligationPercentage>
<us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionPeriod1 contextRef="c-3">P24M</us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionPeriod1>
<us-gaap:RevenueRemainingPerformanceObligationPercentage contextRef="c-4" unitRef="pure" decimals="2">0.99</us-gaap:RevenueRemainingPerformanceObligationPercentage>
</xbrli:xbrl>"""
SAMPLE_AMT = """<xbrl><context id="i1"><entity><identifier scheme="s">2</identifier></entity><period><instant>2025-12-31</instant></period></context>
<context id="b1"><entity><identifier scheme="s">2</identifier><segment><xbrldi:typedMember dimension="us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionStartDateAxis"><x>2026-01-01</x></xbrldi:typedMember></segment></entity><period><instant>2025-12-31</instant></period></context>
<us-gaap:RevenueRemainingPerformanceObligation contextRef="i1" unitRef="usd" decimals="-6">2,000</us-gaap:RevenueRemainingPerformanceObligation>
<us-gaap:RevenueRemainingPerformanceObligation contextRef="b1" unitRef="usd" decimals="-6">1200</us-gaap:RevenueRemainingPerformanceObligation>
<us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionPeriod1 contextRef="b1">P1Y</us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionPeriod1>
</xbrl>"""
SAMPLE_24 = SAMPLE_PCT.replace(">P12M<", ">P24M<").replace(">0.45<", ">51<")


def selftest():
    a = parse_instance(SAMPLE_PCT)
    assert a["2026-06-30"]["m"] == 12 and a["2026-06-30"]["p"] == 0.45 and a["2026-06-30"]["bands"] == 2, a
    b = parse_instance(SAMPLE_AMT)
    assert b["2025-12-31"]["m"] == 12 and abs(b["2025-12-31"]["p"] - 0.6) < 1e-9, b
    c = parse_instance(SAMPLE_24)
    assert c["2026-06-30"]["m"] == 24 and c["2026-06-30"]["p"] == 0.51, c
    q = SAMPLE_PCT
    for i, (start, per, val) in enumerate([("2026-07-01", "P3M", "0.10"), ("2026-10-01", "P3M", "0.12"),
                                           ("2027-01-01", "P3M", "0.08"), ("2027-04-01", "P3M", "0.10")]):
        q = q.replace("</xbrli:xbrl>", f"""<xbrli:context id="q{i}"><xbrli:entity><xbrli:segment><xbrldi:typedMember dimension="us-gaap:{AXIS}"><d>{start}</d></xbrldi:typedMember></xbrli:segment></xbrli:entity><xbrli:period><xbrli:instant>2025-06-30</xbrli:instant></xbrli:period></xbrli:context>
<us-gaap:RevenueRemainingPerformanceObligationPercentage contextRef="q{i}" unitRef="pure">{val}</us-gaap:RevenueRemainingPerformanceObligationPercentage>
<us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionPeriod1 contextRef="q{i}">{per}</us-gaap:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionPeriod1></xbrli:xbrl>""")
    qq = parse_instance(q.replace("2026-07-01", "2025-07-01", 1) if False else q)
    # quarterly bands for the 2025-06-30 balance date start 2026-07-01 — a year AFTER it, so no first band there
    assert "2025-06-30" not in qq, qq
    q2 = q.replace("<xbrli:instant>2025-06-30</xbrli:instant>", "<xbrli:instant>2026-06-30</xbrli:instant>")
    q2 = q2.replace('contextRef="c-2"', 'contextRef="c-x"')         # drop the 12-month band so the quarters lead
    r2 = parse_instance(q2)["2026-06-30"]
    assert r2["m"] == 12 and abs(r2["p"] - 0.40) < 1e-9 and r2["first"] == [3, 0.1], r2
    lmt = SAMPLE_PCT.replace('<xbrli:segment>\n <xbrldi:typedMember', '<xbrli:segment>\n <xbrldi:explicitMember dimension="lmt:RevenueRemainingPerformanceObligationExpectedTimingOfSatisfactionPeriodAxis">lmt:PeriodOneMember</xbrldi:explicitMember><xbrldi:typedMember', 1)
    assert parse_instance(lmt)["2026-06-30"]["p"] == 0.45, parse_instance(lmt)
    ba = ("""<xbrl><context id="t"><entity><identifier scheme="s">3</identifier></entity><period><instant>2026-06-30</instant></period></context>
<context id="y"><entity><identifier scheme="s">3</identifier><segment><xbrldi:explicitMember dimension="ba:FiscalYearAxis">ba:WithinNextFiscalYearMember</xbrldi:explicitMember></segment></entity><period><instant>2026-06-30</instant></period></context>
<context id="f"><entity><identifier scheme="s">3</identifier><segment><xbrldi:explicitMember dimension="ba:FiscalYearAxis">ba:WithinNextFourFiscalYearsMember</xbrldi:explicitMember></segment></entity><period><instant>2026-06-30</instant></period></context>
<us-gaap:RevenueRemainingPerformanceObligation contextRef="t" unitRef="usd">715261000000</us-gaap:RevenueRemainingPerformanceObligation>
<ba:RevenueRemainingPerformanceObligationPercentRecognized contextRef="f" unitRef="pure">0.62</ba:RevenueRemainingPerformanceObligationPercentRecognized>
<ba:RevenueRemainingPerformanceObligationPercentRecognized contextRef="y" unitRef="pure">0.21</ba:RevenueRemainingPerformanceObligationPercentRecognized></xbrl>""")
    rb = parse_instance(ba)["2026-06-30"]
    assert rb["m"] == 12 and rb["p"] == 0.21 and rb["how"] == "member", rb
    cum = SAMPLE_PCT.replace("2027-07-01", "2026-07-01")      # 12m 45% and 24m 30% now share the first start …
    cum = cum.replace(">0.30<", ">0.75<")                     # … as cumulative bands (24m = 75%)
    rc = parse_instance(cum)["2026-06-30"]
    assert rc["m"] == 12 and rc["p"] == 0.45, rc
    assert months_of("P12M") == 12 and months_of("P1Y") == 12 and months_of("P2Y6M") == 30 and months_of("x") is None
    assert lookup({"A": a}, "A", "2026-07-03")["p"] == 0.45 and lookup({"A": a}, "A", "2026-08-30") is None
    print("rpo_timing selftest: OK (percentage bands, amount bands, 24-month first band, four quarterly bands summed, segment contexts ignored, timing extension axis, next-fiscal-year member, cumulative bands sharing a start)")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", choices=("probe", "backfill", "report", "selftest"))
    ap.add_argument("syms", nargs="*")
    ap.add_argument("--budget-s", type=float, default=1800.0)
    a = ap.parse_args(argv)
    if a.cmd == "selftest":
        return selftest()
    if a.cmd == "probe":
        ok = probe()
        print("rpo_timing: SEC archive", "OPEN" if ok else "BLOCKED", "·", json.dumps(json.loads(STATUS.read_text())))
        return 0 if ok else 3
    data = json.loads((ROOT / "web" / "data" / "backlog.json").read_text())
    if a.cmd == "backfill":
        try:
            wanted = [tuple(x) for x in json.loads((CACHE_DIR / "timing_wanted.json").read_text())]
        except (OSError, ValueError):
            print("rpo_timing: run build_backlog.py once first (it writes data/backlog_cache/timing_wanted.json)")
            return 2
        fill(wanted, budget_s=a.budget_s)
        return 0
    res = load_results()
    rows, alias = data["rows"], data.get("alias", {})
    try:
        accs = json.loads((CACHE_DIR / "accs.json").read_text())
    except (OSError, ValueError):
        accs = {}
    for s in a.syms or ["MSFT", "ORCL", "NOW", "CRM", "WDAY", "PWR", "KLAC", "BA", "LMT", "GOOG"]:
        r = rows.get(alias.get(s, s))
        if not r:
            print(f"{s:6} — no SEC row")
            continue
        acc = accs.get(alias.get(s, s)) or {}
        got = [(e, lookup(res, acc.get(e), e)) for e in sorted(acc)[-5:]]
        print(f"{s:6}", "; ".join(f"{e}: {('%d%% within %dm' % (round(v['p'] * 100), v['m'])) if v else ('no bands' if acc.get(e) in res else 'not parsed')}" for e, v in got))
    return 0


if __name__ == "__main__":
    sys.exit(main())
