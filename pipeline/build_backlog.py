#!/usr/bin/env python3
"""build_backlog.py — Competitor Analysis ▸ BACKLOG: what every US filer has under contract (2026-10-19).

The owner's ask: a company's contracted backlog / remaining performance obligations (RPO) — the amount, who it is
with, and the numbers that tell you how good it is. Two layers feed the sub-tab:

  1. SEC XBRL frames (official, free, every US filer). One call returns one concept for one period for EVERY
     filer, so ~290 calls cover nine years:
       us-gaap RevenueRemainingPerformanceObligation   quarter-end instants (USD, EUR)   — the backlog itself
       us-gaap ContractWithCustomerLiability(+Current)  quarter-end instants              — cash customers prepaid
       us-gaap revenue (RevenueFromContractWithCustomerExcludingAssessedTax, Revenues, …IncludingAssessedTax)
           3-month and 12-month durations → a quarterly series per company; the fiscal Q4 nobody files as a
           3-month figure is the year minus its three quarters → trailing-12-month revenue at every RPO date
     Frames carry only non-dimensional facts, i.e. the TOTAL; the "% within 12 months" split is dimensional and
     comes from the curated layer where a company discloses it.
  2. data/backlog_ledger.json — the hand-curated counterparty ledger (who the backlog is with, who owns or
     guarantees whom, every number sourced to a filing or release). `merge-ledger` builds it from the research
     lanes' state/backlog/ledger_*.json after validating them.

Derived per company (latest point): RPO, growth vs a year and a quarter earlier, coverage (RPO ÷ trailing revenue
= years of revenue already signed), net backlog added in the quarter and the implied book-to-bill
((ΔRPO + quarter revenue) ÷ quarter revenue), customer prepayments (contract liabilities) and their share of RPO,
rank by size among US filers.

GUARDS. XBRL scale slips are real (2025-12-31: one dredging contractor tagged $763.2B for $763.2M): a point more
than 300x (or under 1/300) the company's own median is rescaled by 1000 and listed in the row's `fix`. Coverage
above 60 years is shown as n/m by the page. A latest point older than 200 days is marked stale.

Usage:
  python3 pipeline/build_backlog.py                 # fetch (cached) + build web/data/backlog.json
  python3 pipeline/build_backlog.py --offline       # rebuild from the cache only
  python3 pipeline/build_backlog.py merge-ledger    # validate state/backlog/ledger_*.json -> data/backlog_ledger.json
Needs SEC_CONTACT (env, or the export line in pipeline/env.sh) — SEC refuses requests without a contact address.
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import math
import re
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import adr_home  # noqa: E402
from build_earnings_ledger import (Edgar, EdgarBlocked, atomic_write_json,  # noqa: E402
                                   load_cik_map)

DATA = ROOT / "data"
WEB = ROOT / "web" / "data"
CACHE = DATA / "backlog_cache"
OUT = WEB / "backlog.json"
LEDGER = DATA / "backlog_ledger.json"
LEDGER_IN = ROOT / "state" / "backlog"
ROTATION = WEB / "rotation.json"
BONDS = WEB / "company_bonds.json"
DUP_LINES = WEB / "dup_lines.json"
FX_SERIES = DATA / "fx_series.parquet"          # TradingView FX closes: local currency per USD
FIN_DIR = WEB / "fin"                           # Financials tab shards (TradingView _h history), fetch_financials.py
SEG_SCOPE = re.compile(r"cloud|segment|division|defen[cs]e backlog", re.I)   # backlog of one business, not the company
IFRS_PROBE = CACHE / "ifrs_probe.json"

FRAMES = "https://data.sec.gov/api/xbrl/frames/{tax}/{tag}/{unit}/{period}.json"
CONCEPT = "https://data.sec.gov/api/xbrl/companyconcept/CIK{cik:010d}/{tax}/{tag}.json"
RPO_TAG = "RevenueRemainingPerformanceObligation"
CL_TAGS = ("ContractWithCustomerLiability", "ContractWithCustomerLiabilityCurrent")
REV_TAGS = ("RevenueFromContractWithCustomerExcludingAssessedTax", "Revenues",
            "RevenueFromContractWithCustomerIncludingAssessedTax")
RPO_UNITS = ("USD", "EUR")
# v2 (2026-10-19): conversion, execution and cash-quality inputs — all USD frames
CA_TAG = "ContractWithCustomerAssetNetCurrent"            # unbilled: revenue recognised, not yet invoiced (instant)
AR_TAG = "AccountsReceivableNetCurrent"                   # receivables (instant) -> DSO
PCT_TAG = "RevenueRemainingPerformanceObligationPercentage"  # % of RPO in the first timing band, when untagged by band
CLRR_TAG = "ContractWithCustomerLiabilityRevenueRecognized"  # revenue out of the opening contract liability (year)
OCF_TAG = "NetCashProvidedByUsedInOperatingActivities"    # operating cash flow (year)
CAPEX_TAG = "PaymentsToAcquirePropertyPlantAndEquipment"  # capex (year)
FIRST_YEAR = 2017                 # revenue history starts a year before the first RPO disclosures (ASC 606, 2018)
RPO_FIRST_YEAR = 2018
FRESH_DAYS = 260                  # periods ending within this many days are re-pulled (late filers, 10-K/A)
FRESH_MAX_AGE_S = 20 * 3600
STALE_DAYS = 200
SCALE_X = 300.0
ACTIVE_SINCE = "2024-07-01"
TIMING_BUDGET_S = 240              # nightly cap for the 12-month-share parser (backlog_rpo_timing.py); cache fills over runs
TIMING_PER_CO = 5                  # filings per company the parser may read: latest first, then a year ago       # rows whose latest RPO is older than this are dropped (deregistered, stopped)
IG_CODE = 660                     # company_bonds.json rating code: 660 = BBB- (the investment-grade floor)
IFRS_RPO = "TransactionPriceAllocatedToRemainingPerformanceObligations"   # ifrs-full (20-F filers; frames do not serve it)
IFRS_REV = ("Revenue", "RevenueFromContractsWithCustomers")
IFRS_REPROBE_DAYS = 90            # misses: IFRS 20-F filers rarely start tagging RPO mid-year — quarterly is enough
IFRS_HIT_MAX_AGE_S = 30 * 86400   # hits: 20-F is annual (filed Mar–Apr) — monthly catches it within weeks
IFRS_PROBE_CAP = 120              # spread the quarterly re-probe over nights instead of one 800-request burst


# ------------------------------------------------------------------ periods
def today():
    return dt.date.today()


def quarter_periods(first_year, upto):
    """CY{y}Q{q} labels for every calendar quarter that has ENDED by `upto`."""
    out = []
    for y in range(first_year, upto.year + 1):
        for q in (1, 2, 3, 4):
            end = dt.date(y, 3 * q, 30 if q in (2, 3) else 31)
            if end < upto:
                out.append((f"CY{y}Q{q}", end))
    return out


def annual_periods(first_year, upto):
    """CY{y} through the CURRENT year: SEC files a fiscal year that ends mid-year (Oracle, May) under the
    calendar year it overlaps, so this year's frame already holds years that have closed."""
    return [(f"CY{y}", dt.date(y, 12, 31)) for y in range(first_year, upto.year + 1)]


def d(s):
    return dt.date.fromisoformat(str(s)[:10])


# ------------------------------------------------------------------ fetch
def frame_rows(edgar, tax, tag, unit, period, period_end, offline=False):
    """One frame = one concept, one period, every filer → list of {cik, val, end, start?, accn}."""
    fresh = (today() - period_end).days < FRESH_DAYS
    rel = f"frames/{tax}_{tag}_{unit}_{period}.json"
    url = FRAMES.format(tax=tax, tag=tag, unit=unit, period=period)
    js = edgar.get_json(url, rel, FRESH_MAX_AGE_S if (fresh and not offline) else None)
    return (js or {}).get("data") or []


def fetch_all(edgar, offline=False):
    t0 = time.time()
    up = today()
    qs = quarter_periods(FIRST_YEAR, up)
    ys = annual_periods(FIRST_YEAR, up)
    rpo_q = [(p, e) for p, e in qs if e.year >= RPO_FIRST_YEAR]
    out = {"rpo": {}, "cl": {t: {} for t in CL_TAGS}, "revq": {t: {} for t in REV_TAGS},
           "reva": {t: {} for t in REV_TAGS}, "ca": {}, "ar": {}, "pct": {}, "clrr": {}, "ocf": {}, "capex": {}}
    for unit in RPO_UNITS:
        for p, e in rpo_q:
            for r in frame_rows(edgar, "us-gaap", RPO_TAG, unit, p + "I", e, offline):
                out["rpo"].setdefault(int(r["cik"]), {})[r["end"]] = (float(r["val"]), r.get("accn"), unit)
    for tag in CL_TAGS:
        for p, e in rpo_q:
            for r in frame_rows(edgar, "us-gaap", tag, "USD", p + "I", e, offline):
                out["cl"][tag].setdefault(int(r["cik"]), {})[r["end"]] = float(r["val"])
    for key, tag, unit in (("ca", CA_TAG, "USD"), ("ar", AR_TAG, "USD"), ("pct", PCT_TAG, "pure")):
        for p, e in rpo_q:
            for r in frame_rows(edgar, "us-gaap", tag, unit, p + "I", e, offline):
                out[key].setdefault(int(r["cik"]), {})[r["end"]] = float(r["val"])
    for key, tag in (("clrr", CLRR_TAG), ("ocf", OCF_TAG), ("capex", CAPEX_TAG)):
        for p, e in ys:
            if e.year < RPO_FIRST_YEAR:
                continue
            for r in frame_rows(edgar, "us-gaap", tag, "USD", p, e, offline):
                if r.get("start"):
                    out[key].setdefault(int(r["cik"]), {})[(r["start"], r["end"])] = float(r["val"])
    for tag in REV_TAGS:
        for p, e in qs:
            for r in frame_rows(edgar, "us-gaap", tag, "USD", p, e, offline):
                if r.get("start"):
                    out["revq"][tag].setdefault(int(r["cik"]), {})[(r["start"], r["end"])] = float(r["val"])
        for p, e in ys:
            for r in frame_rows(edgar, "us-gaap", tag, "USD", p, e, offline):
                if r.get("start"):
                    out["reva"][tag].setdefault(int(r["cik"]), {})[(r["start"], r["end"])] = float(r["val"])
    print(f"backlog: frames pulled in {time.time() - t0:.1f}s · {dict(edgar.stats)}", flush=True)
    return out


def fetch_native_revenue(edgar, cik, unit, offline=False):
    """Non-USD RPO filers (ASML reports in EUR): their revenue from companyconcept, same tag order."""
    q, a = {}, {}
    for tag in REV_TAGS:
        js = edgar.get_json(CONCEPT.format(cik=cik, tax="us-gaap", tag=tag), f"concept/{cik}_{tag}.json",
                            None if offline else 7 * 86400)
        for f in ((js or {}).get("units") or {}).get(unit) or []:
            if not f.get("start") or not f.get("end"):
                continue
            n = (d(f["end"]) - d(f["start"])).days
            key = (f["start"], f["end"])
            if 80 <= n <= 100:
                q.setdefault(tag, {})[key] = float(f["val"])
            elif 350 <= n <= 380:
                a.setdefault(tag, {})[key] = float(f["val"])
    return q, a


# ------------------------------------------------------------------ revenue series
def quarterly_series(qrows_by_tag, arows_by_tag):
    """{end: (start, value)} — one revenue figure per fiscal quarter.

    Per tag: the filed 3-month quarters, plus the fiscal Q4 derived as the year minus the three quarters inside it
    (10-Ks report the year, not the fourth quarter). Across tags: the LARGEST figure for a quarter — `Revenues` is
    the total line where a company uses it for the total and the contract-revenue tag for a sub-line; where the
    contract tag IS the total line the two agree."""
    merged = {}
    for tag in REV_TAGS:
        qr = qrows_by_tag.get(tag) or {}
        ar = arows_by_tag.get(tag) or {}
        quarters = {}
        for (s, e), v in qr.items():
            quarters[e] = (s, v)
        # a "quarter" carrying the fiscal year's value (seen 2026-10-19: Oracle tags its FY under a 3-month
        # context every May) is dropped, so the real Q4 is derived below as the year minus three quarters
        for (s, e), v in ar.items():
            for qe in [qe for qe, (qs_, qv) in quarters.items() if abs((d(qe) - d(e)).days) <= 10 and v > 0 and qv >= 0.6 * v]:
                del quarters[qe]
        for (s, e), v in ar.items():
            ds, de = d(s), d(e)
            inside = [(qe, qs_v) for qe, qs_v in quarters.items()
                      if d(qs_v[0]) >= ds - dt.timedelta(days=6) and d(qe) <= de - dt.timedelta(days=40)]
            if len(inside) != 3:
                continue
            if any(abs((d(qe) - de).days) <= 10 for qe in quarters):
                continue                                     # Q4 was filed as a quarter after all
            last_end = max(d(qe) for qe, _ in inside)
            q4 = v - sum(x[1] for _, x in inside)
            if q4 <= 0 and v > 0:
                continue                                     # restated quarters: the subtraction is not a quarter
            quarters[e] = ((last_end + dt.timedelta(days=1)).isoformat(), q4)
        for e, (s, v) in quarters.items():
            # bucket ends within a week (52/53-week calendars drift a few days between tags)
            key = next((k for k in merged if abs((d(k) - d(e)).days) <= 7), e)
            if key not in merged or v > merged[key][1]:
                merged[key] = (s, v)
    # last line of defence: an ISOLATED spike (a quarter above 2.5x both neighbours — the shape a full-year value
    # leaves) is dropped; a growth run never trips it because each quarter sits near the one before
    ends = sorted(merged, key=lambda k: d(k))
    drop = set()
    for i, k in enumerate(ends):
        v = merged[k][1]
        nb = [merged[ends[j]][1] for j in (i - 1, i + 1) if 0 <= j < len(ends) and merged[ends[j]][1] and merged[ends[j]][1] > 0]
        if v and nb and all(v > 2.5 * x for x in nb) and (len(nb) == 2 or v > 3.5 * nb[0]):
            drop.add(k)
    return {k: x for k, x in merged.items() if k not in drop}


def annual_rows(arows_by_tag):
    out = {}
    for tag in REV_TAGS:
        for (s, e), v in (arows_by_tag.get(tag) or {}).items():
            if e not in out or v > out[e]:
                out[e] = v
    return out


def ttm_at(end, qseries, annual):
    """Trailing-12-month revenue for the four fiscal quarters ending at `end`; the fiscal year if one ends there."""
    de = d(end)
    for ae, v in annual.items():
        if abs((d(ae) - de).days) <= 10:
            return v
    ends = sorted(qseries, key=lambda k: d(k))
    q0 = next((k for k in ends if abs((d(k) - de).days) <= 10), None)
    if q0 is None:
        return None
    chain, cur = [q0], q0
    while len(chain) < 4:
        start = d(qseries[cur][0])
        prev = next((k for k in ends if abs((d(k) - (start - dt.timedelta(days=1))).days) <= 8), None)
        if prev is None or prev in chain:
            return None
        chain.append(prev)
        cur = prev
    return sum(qseries[k][1] for k in chain)


def quarter_rev_at(end, qseries):
    de = d(end)
    k = next((k for k in qseries if abs((d(k) - de).days) <= 10), None)
    return qseries[k][1] if k else None


# ------------------------------------------------------------------ guards
def fix_scale(points):
    """points {end: value}: rescale 1000x slips. A slip is a point more than 300x away (either way) from BOTH its
    time neighbours (an endpoint: from its one neighbour AND the company's median) — a genuine one-quarter jump of
    that size does not happen to an established backlog, while steady fast growth never trips it."""
    ends = sorted(e for e, v in points.items() if v and v > 0)
    if len(ends) < 3:
        return points, []
    med = statistics.median(points[e] for e in ends)

    def off(a, b):
        return a / b > SCALE_X or a / b < 1.0 / SCALE_X

    fixes, out = [], dict(points)
    for i, e in enumerate(ends):
        v = points[e]
        refs = [points[ends[j]] for j in (i - 1, i + 1) if 0 <= j < len(ends)]
        if len(refs) == 1:
            refs.append(med)
        if all(off(v, r) for r in refs):
            out[e] = v / 1000.0 if v > refs[0] else v * 1000.0
            fixes.append(f"{e} {'÷' if v > refs[0] else '×'}1000")
    return out, fixes


def near(points_by_end, target, tol):
    best = None
    for e in points_by_end:
        gap = abs((d(e) - target).days)
        if gap <= tol and (best is None or gap < best[0]):
            best = (gap, e)
    return best[1] if best else None


# ------------------------------------------------------------------ universe
def load_universe(all_regions=False):
    rows = json.loads(ROTATION.read_text())
    rows = rows.get("rows", rows) if isinstance(rows, dict) else rows
    if all_regions:
        return {r["symbol"]: r for r in rows if r.get("symbol")}
    us = {}
    for r in rows:
        if (r.get("region") or "United States") == "United States" and r.get("symbol"):
            us[r["symbol"]] = r
    return us


_STOP = {"inc", "corp", "corporation", "ltd", "limited", "plc", "sa", "se", "ag", "nv", "n", "v", "holding", "holdings",
         "co", "company", "sponsored", "adr", "the", "group", "class", "a", "b", "h", "new", "york", "re", "registry",
         "shares", "ord", "spa", "s", "p", "asa", "ab", "oyj", "kk", "tbk", "bhd", "de", "cv"}


def _tokens(name):
    return {t for t in re.split(r"[^a-z0-9]+", str(name or "").lower()) if t and t not in _STOP}


def home_aliases(rows, all_rows):
    """A US line that is a second listing (ADR) of a company whose HOME line the Cockpit also carries: the home page
    (ASML.AS, SAP.DE, 2330.TW) shows the backlog and debt filed under the US line. Pairs come from adr_home (a reviewed
    list, then a strict name match): market value alone used to be enough, and put Equinox Gold's debt on Keyera's page
    and ChipMOS's on Foxtron's (2026-11-30)."""
    try:
        dup = json.loads(DUP_LINES.read_text()).get("symbols") or {}
    except (OSError, ValueError):
        dup = {}
    want = {u: m for u, m in dup.items() if m != "US" and u in rows and u in all_rows}
    for u, h in adr_home.load().items():                     # dual listings dup_lines does not list
        if u in rows and u in all_rows and h in all_rows:
            want.setdefault(u, all_rows[h].get("region"))
    notes = []
    out = {h: u for u, h in adr_home.pairs(want, all_rows, report=notes).items()}
    for n in notes:
        print("home_aliases:", n, file=sys.stderr)
    return out


def probe_ifrs(edgar, cik_of, universe, raw, have_ciks, offline=False):
    """20-F filers that report under IFRS: frames serve only us-gaap, so ask companyconcept for the IFRS 15 tag —
    but only for US-listed universe CIKs that file NO us-gaap revenue at all (that is what an IFRS filer looks like
    from the frames side). Misses are remembered for IFRS_REPROBE_DAYS so a nightly run stays cheap."""
    us_gaap = set()
    for tag in REV_TAGS:
        us_gaap |= set(raw["reva"][tag]) | set(raw["revq"][tag])
    try:
        seen = json.loads(IFRS_PROBE.read_text())
    except (OSError, ValueError):
        seen = {}
    cands = sorted({cik for sym, cik in cik_of.items() if sym in universe} - us_gaap - set(have_ciks))
    found, n_probe = {}, 0
    for cik in cands:
        rec = seen.get(str(cik))
        if rec and rec.get("none") and (today() - d(rec["none"])).days < IFRS_REPROBE_DAYS:
            continue
        if offline and not edgar.path(f"concept/{cik}_ifrs_{IFRS_RPO}.json").exists():
            continue
        if not rec and n_probe >= IFRS_PROBE_CAP and not offline:
            continue                                         # never-probed ones wait for the next night
        if rec and rec.get("none") and n_probe >= IFRS_PROBE_CAP and not offline:
            continue
        n_probe += 1
        js = edgar.get_json(CONCEPT.format(cik=cik, tax="ifrs-full", tag=IFRS_RPO), f"concept/{cik}_ifrs_{IFRS_RPO}.json",
                            None if offline else IFRS_HIT_MAX_AGE_S)
        units = (js or {}).get("units") or {}
        if not units:
            seen[str(cik)] = {"none": today().isoformat()}
            continue
        unit = max(units, key=lambda u: len(units[u]))
        pts = {}
        for f in units[unit]:
            if f.get("end") and f.get("val") is not None and "start" not in f:
                pts[f["end"]] = (float(f["val"]), f.get("accn"))
        if not pts:
            seen[str(cik)] = {"none": today().isoformat()}
            continue
        rev = {}
        for tag in IFRS_REV:
            rj = edgar.get_json(CONCEPT.format(cik=cik, tax="ifrs-full", tag=tag), f"concept/{cik}_ifrs_{tag}.json",
                                None if offline else IFRS_HIT_MAX_AGE_S)
            for f in ((rj or {}).get("units") or {}).get(unit) or []:
                if f.get("start") and f.get("end") and 350 <= (d(f["end"]) - d(f["start"])).days <= 380:
                    rev[f["end"]] = max(rev.get(f["end"], 0.0), float(f["val"]))
        found[cik] = (unit, pts, rev)
        seen[str(cik)] = {"hit": today().isoformat(), "unit": unit}
    if not offline:
        atomic_write_json(IFRS_PROBE, seen, indent=0)
    print(f"backlog: IFRS probe — {n_probe} asked, {len(found)} report the IFRS 15 figure", flush=True)
    return found


def load_ratings():
    try:
        js = json.loads(BONDS.read_text())
    except (OSError, ValueError):
        return {}
    out = {}
    for sym, r in (js.get("rows") or {}).items():
        if isinstance(r, dict) and r.get("official") is not None:
            out[sym] = (r.get("official"), r.get("official_l"))
    return out


# ------------------------------------------------------------------ build
def timing_lookup(timing, acc, end):
    if not acc or acc not in timing:
        return None
    import backlog_rpo_timing as rpt
    return rpt.lookup(timing, acc, end)


def by_cik_have(rows):
    return {r["cik"] for r in rows.values()}


def r1(v):
    return None if v is None or (isinstance(v, float) and not math.isfinite(v)) else round(v / 1e6, 1)


def _ratio(a, b, lo=None, hi=None):
    if a is None or b is None or not b:
        return None
    v = a / b
    if (lo is not None and v < lo) or (hi is not None and v > hi):
        return None
    return round(v, 4)


def derive_v2(hist, annual, cl, ann_rev):
    """Conversion, order momentum and cash quality from the history tuple
    [end, rpo, ttm, revq, cl, ca, ar, pct] (money in millions). Every figure is a ratio of the company's own numbers,
    so the row currency never matters. Quarter-ago = 91±25 days, year-ago = 365±45 days, as for growth."""
    by = {h[0]: h for h in hist}
    last = hist[-1]
    e = d(last[0])

    def at(days, tol, ref=None):
        ref = ref or e
        k = near({h[0]: 1 for h in hist if d(h[0]) < ref}, ref - dt.timedelta(days=days), tol)
        return by.get(k) if k else None

    def conv12(h0, want=None):
        """12-month conversion ending at h0: each of the last four quarters' revenue / the backlog that quarter
        opened with, summed ("q"), so it reads on the same scale as conv_q when the backlog grows fast (a year-ago
        denominator makes a fast grower look quick). Falls back to 12-month revenue / backlog a year ago ("y") when
        a quarter is missing (annual-only filers, gaps) or the sum leaves 0..6x. want= forces one basis (year-earlier
        comparisons must read on the same basis as the current figure)."""
        if want != "y":
            rates, cur = [], h0
            for _ in range(4):
                p = at(91, 25, d(cur[0]))
                if not p or cur[3] is None or not p[1] or p[1] <= 0:
                    break
                rates.append(cur[3] / p[1])
                cur = p
            v = _ratio(sum(rates), 1, 0, 6) if len(rates) == 4 else None
            if v is not None or want == "q":
                return v, "q"
        y = at(365, 45, d(h0[0]))
        return _ratio(h0[2], y[1] if y else None, 0, 6), "y"

    hq, hy = at(91, 25), at(365, 45)
    hy2 = at(365, 45, d(hy[0])) if hy else None
    rpo, ttm, revq, clv, cav, arv, pct = last[1], last[2], last[3], last[4], last[5], last[6], last[7]
    o = {}
    # A. conversion
    o["conv_q"] = _ratio(revq, hq[1] if hq else None, 0, 1.5)                 # quarter revenue / opening backlog
    o["conv_y"] = _ratio(ttm, hy[1] if hy else None, 0, 6)                     # 12-month revenue / backlog a year ago
    o["conv_y0"] = _ratio(hy[2] if hy else None, hy2[1] if hy2 else None, 0, 6)   # the same, a year earlier
    o["conv_12"], basis = conv12(last)                                         # 12 months, same scale as conv_q (card)
    if o["conv_12"] is not None:
        o["conv_basis"] = basis
        o["conv_12_0"] = conv12(hy, basis)[0] if hy else None                  # the same, a year earlier
    if pct:
        o["crpo_pct"] = pct
        o["crpo"] = round(rpo * pct, 1)
        o["crpo_cov"] = _ratio(rpo * pct, ttm, 0, 50)                          # next-12m contracted / TTM revenue
    if hy and hy[7] and hy[1]:
        o["realiz"] = _ratio(ttm, hy[1] * hy[7], 0, 20)                        # delivered vs scheduled a year ago
    # B. order momentum
    if hy and ttm and ttm > 0:
        book = rpo - hy[1] + ttm
        o["book_y"] = round(book, 1)
        o["b2b_ttm"] = round(book / ttm, 3)
        if hy2 and hy[2] and hy[2] > 0:
            book0 = hy[1] - hy2[1] + hy[2]
            o["book_yoy"] = _ratio(book - book0, abs(book0), -5, 50) if book0 else None
        if hy[2] and hy[2] > 0 and hy[1] and hy[1] > 0:
            o["rev_yoy"] = round(ttm / hy[2] - 1, 4)
            o["gap"] = round((rpo / hy[1] - 1) - (ttm / hy[2] - 1), 4)          # backlog growth - revenue growth
    if hq and revq and clv is not None and hq[4] is not None:
        o["bill_q"] = round(revq + clv - hq[4], 1)                              # calculated billings
    if hy and ttm and clv is not None and hy[4] is not None:
        bill = ttm + clv - hy[4]
        o["bill_y"] = round(bill, 1)
        if hy2 and hy[2] and hy2[4] is not None:
            bill0 = hy[2] + hy[4] - hy2[4]
            o["bill_yoy"] = _ratio(bill - bill0, abs(bill0), -5, 50) if bill0 else None
    # C. cash quality
    o["ub_days"] = round(cav / revq * 91.25, 1) if cav is not None and revq and revq > 0 else None
    o["pp_m"] = round(clv / (ttm / 12.0), 2) if clv is not None and ttm and ttm > 0 else None
    o["dso"] = round(arv / ttm * 365, 1) if arv is not None and ttm and ttm > 0 else None
    # annual: cash conversion, capex, deferred-revenue conversion (latest fiscal year in the frames)
    fy = None
    for key in ("ocf", "capex", "clrr"):
        for (st, en) in (annual.get(key) or {}):
            if 350 <= (d(en) - d(st)).days <= 380 and (fy is None or en > fy[1]):
                fy = (st, en)
    if fy:
        val = lambda key: next((v for (st, en), v in (annual.get(key) or {}).items() if abs((d(en) - d(fy[1])).days) <= 10), None)
        rev_fy = next((v for en, v in ann_rev.items() if abs((d(en) - d(fy[1])).days) <= 10), None)
        o["fy"] = fy[1]
        ocf, capex, clrr = val("ocf"), val("capex"), val("clrr")
        o["ocf_rev"] = _ratio(ocf, rev_fy, -5, 5)
        o["capex_rev"] = _ratio(capex, rev_fy, 0, 10)
        rpo_fy = near({h[0]: h[1] for h in hist}, d(fy[1]), 45)
        o["capex_bl"] = _ratio(capex / 1e6 if capex else None, by[rpo_fy][1] if rpo_fy else None, 0, 10)
        cl_open = near(cl, d(fy[0]) - dt.timedelta(days=1), 15)
        o["clrr_r"] = _ratio(clrr, cl[cl_open] if cl_open else None, 0, 3)     # share of opening prepayments recognised
        o["ocf_y"] = r1(ocf)
        o["capex_y"] = r1(capex)
    return {k_: v for k_, v in o.items() if v is not None}


def timing_wanted(raw, cik_of, universe):
    """[(cik, accession)] for the 12-month-share parser, most useful first: every company's latest RPO filing, then its
    filing about a year earlier (delivered-vs-scheduled needs it), then the rest of its last TIMING_PER_CO."""
    ciks = {c for s_, c in cik_of.items() if s_ in universe}
    tiers = [[] for _ in range(TIMING_PER_CO)]
    accs = {}
    for cik in ciks:
        pts = raw["rpo"].get(cik) or {}
        ends = sorted((e for e, x in pts.items() if x[2] == "USD" and x[1]), reverse=True)
        if not ends or ends[0] < ACTIVE_SINCE:
            continue
        accs[cik] = {e: pts[e][1] for e in ends[:TIMING_PER_CO]}
        order = [ends[0]]
        ya = near({e: 1 for e in ends[1:]}, d(ends[0]) - dt.timedelta(days=365), 45)
        if ya:
            order.append(ya)
        order += [e for e in ends[1:TIMING_PER_CO] if e not in order]
        for i, e in enumerate(order[:TIMING_PER_CO]):
            tiers[i].append((cik, pts[e][1]))
    seen, out = set(), []
    for tier in tiers:
        for x in tier:
            if x[1] not in seen:
                seen.add(x[1])
                out.append(x)
    return out, accs


def build_rows(raw, cik_of, universe, edgar, offline=False, timing=None):
    rows, alias, by_cik = {}, {}, {}
    for sym, cik in cik_of.items():
        if sym in universe:
            by_cik.setdefault(cik, []).append(sym)
    for cik, syms in by_cik.items():
        pts = raw["rpo"].get(cik)
        if not pts:
            continue
        unit = max(set(u for _, _, u in pts.values()), key=lambda u: sum(1 for x in pts.values() if x[2] == u))
        rpo = {e: v for e, (v, a, u) in pts.items() if u == unit}
        acc = {e: a for e, (v, a, u) in pts.items() if u == unit}
        if not rpo or max(rpo) < ACTIVE_SINCE:
            continue
        rpo, fixes = fix_scale(rpo)
        if unit == "USD":
            qser = quarterly_series({t: raw["revq"][t].get(cik) or {} for t in REV_TAGS},
                                    {t: raw["reva"][t].get(cik) or {} for t in REV_TAGS})
            ann = annual_rows({t: raw["reva"][t].get(cik) or {} for t in REV_TAGS})
        else:
            qn, an = fetch_native_revenue(edgar, cik, unit, offline)
            qser, ann = quarterly_series(qn, an), annual_rows(an)
        cl_tot = raw["cl"]["ContractWithCustomerLiability"].get(cik) or {}
        cl_cur = raw["cl"]["ContractWithCustomerLiabilityCurrent"].get(cik) or {}
        cl = {**cl_cur, **cl_tot} if unit == "USD" else {}
        cl, cl_fix = fix_scale(cl)
        fixes += [f"prepaid {x}" for x in cl_fix]
        ca = raw["ca"].get(cik) or {} if unit == "USD" else {}
        ar = raw["ar"].get(cik) or {} if unit == "USD" else {}
        pct = raw["pct"].get(cik) or {}
        ca, ca_fix = fix_scale(ca)
        fixes += [f"unbilled {x}" for x in ca_fix]
        hist = []
        band = None
        for e in sorted(rpo):
            ttm = ttm_at(e, qser, ann)
            revq = quarter_rev_at(e, qser)
            cle, cae, are, pce = near(cl, d(e), 10), near(ca, d(e), 10), near(ar, d(e), 10), near(pct, d(e), 10)
            pv = pct[pce] if pce else None
            pv = pv / 100.0 if pv and pv > 1.0 and pv <= 100 else pv          # a few filers tag 45 for 45%
            if pv is None and timing:
                tb = timing_lookup(timing, acc.get(e), e)                      # the filing's own time bands
                if tb and tb.get("m") == 12:
                    pv = tb["p"]
                elif tb and e == max(rpo):
                    band = tb                                                  # a 24- or 36-month first band
            hist.append([e, r1(rpo[e]), r1(ttm), r1(revq), r1(cl[cle]) if cle else None,
                         r1(ca[cae]) if cae else None, r1(ar[are]) if are else None,
                         round(pv, 4) if pv is not None and 0 < pv <= 1 else None])
        last = hist[-1]
        e_last = d(last[0])
        k = {"end": last[0], "rpo": last[1], "ttm": last[2], "revq": last[3], "cl": last[4], "acc": acc.get(last[0])}
        y = near({h[0]: 1 for h in hist[:-1]}, e_last - dt.timedelta(days=365), 45)
        q = near({h[0]: 1 for h in hist[:-1]}, e_last - dt.timedelta(days=91), 25)
        hy = next((h for h in hist if h[0] == y), None)
        hq = next((h for h in hist if h[0] == q), None)
        k["yoy"] = round(last[1] / hy[1] - 1, 4) if hy and hy[1] and hy[1] > 0 else None
        k["qoq"] = round(last[1] / hq[1] - 1, 4) if hq and hq[1] and hq[1] > 0 else None
        k["cov"] = round(last[1] / last[2], 3) if last[2] and last[2] > 0 else None
        if hq and last[3] and last[3] > 0:
            k["add"] = round(last[1] - hq[1], 1)
            k["b2b"] = round((last[1] - hq[1] + last[3]) / last[3], 3)
        elif hy and last[2] and last[2] > 0:               # an annual-only discloser: the year's book-to-bill
            k["add_y"] = round(last[1] - hy[1], 1)
            k["b2b_y"] = round((last[1] - hy[1] + last[2]) / last[2], 3)
        k["clp"] = round(last[4] / last[1], 4) if last[4] and last[1] and last[1] > 0 else None
        k["stale"] = (today() - e_last).days > STALE_DAYS
        k.update(derive_v2(hist, {kk: raw[kk].get(cik) or {} for kk in ("clrr", "ocf", "capex")} if unit == "USD" else {},
                           cl, ann))
        if band and "crpo_pct" not in k:
            k["band_m"], k["band_p"] = band["m"], band["p"]
        if "crpo_pct" in k:
            k["n12_src"] = "frames" if pct else "filing"
        sym = sorted(syms, key=lambda s: (-(universe[s].get("mcap") or 0), len(s)))[0]
        rows[sym] = {"cik": cik, "ccy": unit, "h": hist, "k": k}
        if fixes:
            rows[sym]["fix"] = fixes
        for s in syms:
            if s != sym:
                alias[s] = sym
    # IFRS 20-F filers (SAP, …): annual RPO + annual revenue in the filing currency
    for cik, (unit, pts, rev) in probe_ifrs(edgar, cik_of, universe, raw, by_cik_have(rows), offline).items():
        syms = by_cik.get(cik) or []
        if not syms or max(pts) < ACTIVE_SINCE:
            continue
        vals, fixes = fix_scale({e: v for e, (v, a) in pts.items()})
        hist = []
        for e in sorted(vals):
            ttm = next((v for re_, v in rev.items() if abs((d(re_) - d(e)).days) <= 10), None)
            hist.append([e, r1(vals[e]), r1(ttm), None, None, None, None, None])
        last = hist[-1]
        e_last = d(last[0])
        k = {"end": last[0], "rpo": last[1], "ttm": last[2], "revq": None, "cl": None, "acc": pts[last[0]][1]}
        y = near({h[0]: 1 for h in hist[:-1]}, e_last - dt.timedelta(days=365), 45)
        hy = next((h for h in hist if h[0] == y), None)
        k["yoy"] = round(last[1] / hy[1] - 1, 4) if hy and hy[1] and hy[1] > 0 else None
        k["qoq"] = None
        k["cov"] = round(last[1] / last[2], 3) if last[2] and last[2] > 0 else None
        if hy and last[2] and last[2] > 0:
            k["add_y"] = round(last[1] - hy[1], 1)
            k["b2b_y"] = round((last[1] - hy[1] + last[2]) / last[2], 3)
        k["clp"] = None
        k["stale"] = (today() - e_last).days > STALE_DAYS + 200      # annual filers: a year-old figure is current
        k.update(derive_v2(hist, {}, {}, {}))
        sym = sorted(syms, key=lambda s: (-(universe[s].get("mcap") or 0), len(s)))[0]
        rows[sym] = {"cik": cik, "ccy": unit, "h": hist, "k": k, "ifrs": True}
        if fixes:
            rows[sym]["fix"] = fixes
        for s_ in syms:
            if s_ != sym:
                alias[s_] = sym
    # size rank among USD filers whose latest point is current
    live = sorted((r["k"]["rpo"], s) for s, r in rows.items() if r["ccy"] == "USD" and not r["k"]["stale"])
    n_live = len(live)
    for i, (_, s) in enumerate(reversed(live)):
        rows[s]["k"]["rank"] = i + 1
    return rows, alias, n_live


# ------------------------------------------------------------------ curated ledger
GROUPS = {
    "gpu_cloud": "GPU clouds",
    "campus_host": "AI campus hosts",
    "hyperscaler": "Hyperscalers",
    "chip_supplier": "Chip suppliers",
    "power_infra": "Power for AI",
    "power_grid": "Power, grid & electrification",
    "aero_defense": "Aerospace & defence",
    "ships_rail": "Ships, rail & construction",
    "it_software": "IT services & cloud software",
}
CP_TYPES = ("bigtech", "ailab", "nvidia", "neocloud", "gov", "utility", "airline", "other")
GENERIC_CP = re.compile(r"customers|segment|export|others?\b|undisclosed|governments?\b|airlines|utilities", re.I)
BUYER = re.compile(r"commitment|purchase obligation|obligations to", re.I)   # rows that record a BUYER's side
CP_SYM = {"Microsoft": "MSFT", "Meta": "META", "Amazon": "AMZN", "Google": "GOOGL", "Oracle": "ORCL",
          "Apple": "AAPL", "Nvidia": "NVDA", "CoreWeave": "CRWV", "Nebius": "NBIS", "IREN": "IREN", "AMD": "AMD",
          "Broadcom": "AVGO"}
CP_BOND = {"GOOGL": "GOOG"}       # the bonds pack files Alphabet under GOOG
US_GOV_RATING = (740, "AA+")
YAHOO = re.compile(r"yahoo\.", re.I)
# rows the merge leaves out, with the reason (a lane's own estimate where the filing has no figure, etc.)
LEDGER_DROP = {
    "CEG": "total was the research lane's own price assumption (MW x capacity factor x $/MWh); SEC RPO stands alone",
}


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) else None


_SEED = re.compile(r"\s*[;,(]?\s*\(?[^;()]*\bseed\b[^;()]*\)?", re.I)
_NOTE = re.compile(r"\s*\[(search excerpt|date approx\.?)\]", re.I)


def clean_text(v):
    """Research-lane prose → page text: drop clauses about the brief's seed figures and fetch bookkeeping."""
    if not isinstance(v, str):
        return v
    t = _NOTE.sub("", _SEED.sub("", v)).strip(" ;,")
    t = re.sub(r"(resulting )?(stake )?%? ?not in (the )?sources read", "stake % not disclosed", t, flags=re.I)
    t = re.sub(r"\b(not read at source|per search summary|from search summaries)\b", "", t, flags=re.I)
    t = re.sub(r"\s{2,}", " ", t).replace("( ", "(").replace(" )", ")")
    return t or None


def validate_ledger_row(r, problems):
    rid = r.get("id")
    if not rid or not r.get("name"):
        problems.append(f"row without id/name: {str(r)[:80]}")
        return None
    out = {k: r.get(k) for k in ("id", "name", "listed", "group", "measure", "measure_note", "as_of", "side", "flow",
                                 "next12m_pct", "duration_yrs", "rev_ttm_bn", "rev_ttm_as_of", "debt_bn",
                                 "debt_note", "top_customer_rev_pct", "chain", "conf", "flags", "notes",
                                 # v2 refresh fields (2026-10-19): conversion + order momentum the company reports
                                 "next12m_pct_prior", "orders_q_bn", "orders_ttm_bn", "orders_as_of", "b2b_reported",
                                 "rev_q_bn", "funded_pct", "units", "mw_contracted", "mw_energised", "refreshed",
                                 "eac_net_bn", "eac_as_of", "researched")}
    if out["group"] not in GROUPS:
        problems.append(f"{rid}: unknown group {out['group']!r}")
        out["group"] = "gpu_cloud" if "cloud" in str(out["group"]) else "power_grid"
    out["side"] = out.get("side") or ("buyer" if BUYER.search(str(out.get("measure") or "")) else "seller")
    out["total_bn"] = _num(r.get("total_bn"))
    srcs = []
    for s in r.get("sources") or []:
        u = str(s.get("u") or "")
        if YAHOO.search(u):
            problems.append(f"{rid}: dropped a Yahoo source link")
            u = ""
        srcs.append({"id": s.get("id"), "t": clean_text(s.get("t")), "u": u, "d": s.get("d"), "kind": s.get("kind")})
    out["sources"] = srcs
    ids = {s["id"] for s in srcs}
    cust = []
    for c in r.get("customers") or []:
        bn = _num(c.get("bn"))
        if bn is None:
            continue
        t = c.get("type") if c.get("type") in CP_TYPES else "other"
        cust.append({"name": c.get("name") or "Other / undisclosed", "type": t, "bn": bn, "what": c.get("what"),
                     "up_to": bool(c.get("up_to")), "delivered": c.get("delivered"),
                     "src": [x for x in (c.get("src") or []) if x in ids]})
    out["customers"] = cust
    if out["total_bn"] and cust:
        tot = sum(c["bn"] for c in cust)
        if abs(tot - out["total_bn"]) > 0.03 * out["total_bn"] + 0.05:
            problems.append(f"{rid}: customers sum {tot:.1f} vs total {out['total_bn']:.1f}")
    out["equity"] = [{"holder": e.get("holder"), "type": e.get("type") if e.get("type") in CP_TYPES else "other",
                      "what": e.get("what"), "pct": _num(e.get("pct")),
                      "src": [x for x in (e.get("src") or []) if x in ids]} for e in (r.get("equity") or [])]
    holders = {e["holder"] for e in out["equity"] if e.get("holder")}
    out["support"] = [{"party": s.get("party"), "type": s.get("type") if s.get("type") in CP_TYPES else "other",
                       "kind": s.get("kind"), "what": s.get("what"), "bn": _num(s.get("bn")),
                       "src": [x for x in (s.get("src") or []) if x in ids]} for s in (r.get("support") or [])
                      # a warrant already listed under equity is the same instrument, not a second link
                      if not (s.get("party") in holders and re.search(r"warrant|shares|stake|equity", str(s.get("what") or ""), re.I)
                              and not _num(s.get("bn")))]
    out["prior"] = [{"as_of": p.get("as_of"), "total_bn": _num(p.get("total_bn")),
                     "src": [x for x in (p.get("src") or []) if x in ids]}
                    for p in (r.get("prior") or []) if _num(p.get("total_bn")) is not None]
    for k in ("measure_note", "notes", "chain"):
        out[k] = clean_text(out.get(k))
    for lst, keys in (("customers", ("what",)), ("equity", ("what",)), ("support", ("what",))):
        for x in out[lst]:
            for kk in keys:
                x[kk] = clean_text(x.get(kk))
    return out


# ---- FX: research lanes converted foreign order books at central-bank / Treasury rates; the house rule is
# market data from TradingView only, so every converted row is re-converted here at the TradingView close.
CCY_SYM = [("HK$", "HKD"), ("NT$", "TWD"), ("C$", "CAD"), ("A$", "AUD"), ("S$", "SGD"), ("€", "EUR"), ("£", "GBP"),
           ("¥", "JPY"), ("₩", "KRW"), ("₹", "INR"), ("CHF", "CHF"), ("SEK", "SEK"), ("NOK", "NOK"), ("DKK", "DKK"),
           ("RMB", "CNY"), ("CNY", "CNY"), ("HKD", "HKD"), ("CAD", "CAD"), ("AUD", "AUD"), ("TWD", "TWD"),
           ("SGD", "SGD"), ("KRW", "KRW"), ("JPY", "JPY"), ("INR", "INR"), ("EUR", "EUR"), ("GBP", "GBP"), ("PLN", "PLN")]
_UNIT = [(r"lakh\s*(?:crore|cr)", 1000.0), (r"(?:crore|cr)\b", 0.01), (r"(?:tn|trn|trillion|T)\b", 1000.0),
         (r"(?:bn|billion|B)\b", 1.0), (r"(?:m|mn|million|M)\b", 0.001)]
_FX = None


def tv_fx(ccy, on):
    """local-per-USD TradingView close on the last trading day <= `on` (within 10 days)."""
    global _FX
    if _FX is None:
        try:
            import pandas as pd
            df = pd.read_parquet(FX_SERIES)
            _FX = {c: g.sort_values("date")[["date", "value"]].values.tolist() for c, g in df.groupby("symbol")}
        except Exception:                                # noqa: BLE001
            _FX = {}
    rows = _FX.get(ccy) or []
    best = None
    for dte, v in rows:
        dd = dte.date() if hasattr(dte, "date") else d(dte)
        if dd <= on and (on - dd).days <= 10:
            best = (dd, float(v))
    return best


def rev_history(sym):
    """[[quarter end, trailing-12-month revenue in USD bn], ...] oldest first, from the Financials tab's TradingView
    history (web/data/fin shards): the revenue line for charts drawn from company-reported backlog points, which have
    no SEC revenue beside them. Converted at the TradingView FX close of each quarter end."""
    try:
        from fetch_financials import shard_of
        rec = json.loads((FIN_DIR / f"{shard_of(sym)}.json").read_text()).get(sym)
    except (ImportError, OSError, ValueError):
        return None
    if not rec:
        return None
    out = []
    for v, lab in zip((rec.get("t") or {}).get("rev") or [], rec.get("ql") or []):
        try:
            m = dt.datetime.strptime(lab, "%b-%y").date()
        except (TypeError, ValueError):
            continue
        if v is None:
            continue
        end = m.replace(day=calendar.monthrange(m.year, m.month)[1])
        fx = tv_fx(rec.get("cur"), end) if rec.get("cur") != "USD" else (end, 1.0)
        rate = fx[1] if fx else rec.get("usd")
        if rate:
            out.append([end.isoformat(), round(v / rate / 1e9, 3)])
    return out[::-1] or None


def local_amount(note):
    """'Order backlog €80.5bn → USD …' → (80.5, 'EUR') in local BILLIONS; None when no figure can be read."""
    t = str(note or "").split("→")[0].split("->")[0]
    for sym, ccy in CCY_SYM:
        for m in re.finditer(re.escape(sym) + r"\s?([\d][\d.,]*)\s*([A-Za-z ]{1,12})", t):
            num = float(m.group(1).replace(",", ""))
            tail = m.group(2).strip()
            for pat, mult in _UNIT:
                if re.match(pat, tail, re.I):
                    return num * mult, ccy
    return None


def reconvert_fx(row, problems):
    if "fx_converted" not in (row.get("flags") or []) or not row.get("total_bn"):
        return
    la = local_amount(row.get("measure_note"))
    on = d(row["as_of"]) if row.get("as_of") and re.match(r"\d{4}-\d\d-\d\d", str(row["as_of"])) else today()
    fx = tv_fx(la[1], on) if la else None
    if not la or not fx:
        problems.append(f"{row['id']}: FX not re-converted (no local figure / TradingView rate) — kept the lane's USD")
        row["flags"] = list(row.get("flags") or []) + ["fx_unverified"]
        return
    usd = la[0] / fx[1]
    f = usd / row["total_bn"]
    if abs(f - 1) > 0.25:
        problems.append(f"{row['id']}: FX re-conversion moved total {row['total_bn']:.1f} → {usd:.1f} (x{f:.2f}) — check the note")
    def sc(v):
        return round(v * f, 3) if isinstance(v, (int, float)) and not isinstance(v, bool) else v
    row["total_bn"] = round(usd, 3)
    for c in row.get("customers") or []:
        c["bn"] = sc(c.get("bn"))
    for x in row.get("support") or []:
        x["bn"] = sc(x.get("bn"))
    for x in row.get("prior") or []:
        x["total_bn"] = sc(x.get("total_bn"))
    for k in ("rev_ttm_bn", "debt_bn"):
        row[k] = sc(row.get(k))
    head = re.split(r"\s*(?:→|->)\s*USD", str(row.get("measure_note") or ""))[0].strip()
    row["measure_note"] = f"{head} → USD at the TradingView close ({la[1]} {fx[1]:.4g}/$, {fx[0].isoformat()})"
    row["ccy_local"] = la[1]
    row["local_bn"] = round(la[0], 3)


FLOW = re.compile(r"deals? won|bookings|order intake|new contracts|TCV of", re.I)


def merge_ledger():
    rows, problems = {}, []
    files = sorted(LEDGER_IN.glob("ledger_*.json"))
    for f in files:
        try:
            arr = json.loads(f.read_text())
        except ValueError as e:
            problems.append(f"{f.name}: not valid JSON ({e})")
            continue
        for r in arr if isinstance(arr, list) else []:
            if r.get("id") in LEDGER_DROP:
                problems.append(f"{r.get('id')}: dropped — {LEDGER_DROP[r.get('id')]}")
                continue
            v = validate_ledger_row(r, problems)
            if v:
                reconvert_fx(v, problems)
                v["flow"] = bool(FLOW.search(str(v.get("measure") or "")))
                m = re.match(r"ledger_r(\d{4})(\d\d)(\d\d)", f.name)
                if m and v["id"] in rows:
                    # a refresh file (state/briefs/backlog-refresh.md): the newer research wins field by field,
                    # lists replace whole; the old headline figure becomes a prior point
                    base, old_tot, old_asof = rows[v["id"]], rows[v["id"]].get("total_bn"), rows[v["id"]].get("as_of")
                    merged = dict(base)
                    merged.update({k: x for k, x in v.items() if x not in (None, [], "", {})})
                    if old_asof and old_asof != merged.get("as_of") and old_tot is not None and \
                            not any(pp.get("as_of") == old_asof for pp in merged.get("prior") or []):
                        merged["prior"] = (merged.get("prior") or []) + [{"as_of": old_asof, "total_bn": old_tot, "src": []}]
                    merged["refreshed"] = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
                    merged["researched"] = merged["refreshed"]
                    rows[v["id"]] = merged
                    continue
                if m:
                    v["refreshed"] = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
                # the research date the page shows: a refresh file's stamp, else the lane file's own date
                v["researched"] = v.get("refreshed") or dt.date.fromtimestamp(f.stat().st_mtime).isoformat()
                if v["id"] in rows:
                    problems.append(f"{v['id']}: duplicate (kept {f.name})")
                rows[v["id"]] = v
    atomic_write_json(LEDGER, {"built": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                               "files": [f.name for f in files], "rows": rows}, indent=1, ensure_ascii=False)
    print(f"merge-ledger: {len(rows)} rows from {len(files)} files → {LEDGER.relative_to(ROOT)}")
    for p in problems:
        print("  !", p)
    return rows, problems


def curated_block(universe, all_rows=None):
    try:
        led = json.loads(LEDGER.read_text()).get("rows") or {}
    except (OSError, ValueError):
        return {}, {}, {}
    ratings = load_ratings()

    def rating_of(name):
        if name == "US Government":
            return US_GOV_RATING
        sym = CP_SYM.get(name)
        if not sym:
            return None
        return ratings.get(CP_BOND.get(sym, sym)) or ratings.get(sym)

    cur, groups, cp = {}, {g: {"label": lab, "ids": []} for g, lab in GROUPS.items()}, {}
    for rid, r in led.items():
        r = dict(r)
        tot = r.get("total_bn")
        is_named = lambda c: c["type"] != "other" and not GENERIC_CP.search(c["name"] or "")   # noqa: E731
        r["seg_split"] = any(GENERIC_CP.search(c["name"] or "") and c["type"] != "other" for c in r["customers"])
        ig = sum(c["bn"] for c in r["customers"] if is_named(c) and (rating_of(c["name"]) or (0,))[0] >= IG_CODE)
        named = sum(c["bn"] for c in r["customers"] if is_named(c))
        # investment-grade share OF THE NAMED PART: the undisclosed remainder has no rating to read
        r["ig_share"] = round(ig / named, 3) if named else None
        r["named_share"] = round(named / tot, 3) if tot else None
        top = max(r["customers"], key=lambda c: c["bn"] if is_named(c) else -1, default=None)
        r["top_share"] = round(top["bn"] / tot, 3) if top and tot and is_named(top) else None
        circ = [e["holder"] for e in r["equity"]] + [s["party"] for s in r["support"]]
        cust_names = {c["name"] for c in r["customers"]}
        r["circular"] = sorted({x for x in circ if x in cust_names or x in ("Nvidia", "Google", "Microsoft",
                                                                            "Amazon", "OpenAI", "Anthropic")})
        if rid in universe or (all_rows and rid in all_rows):
            r["sym"] = rid
            rh = rev_history(rid)
            if rh and not SEG_SCOPE.search(r.get("measure") or ""):
                ref, at = r.get("rev_ttm_bn"), r.get("rev_ttm_as_of")
                if ref and at:                           # the ledger's revenue is another scope (segment): don't mix
                    nr = min(rh, key=lambda x: abs((d(x[0]) - d(at)).days))
                    if abs((d(nr[0]) - d(at)).days) > 46 or not 0.75 <= nr[1] / ref <= 1.33:
                        rh = None
                if rh:
                    r["rev_hist"] = rh
        cur[rid] = r
        groups.setdefault(r["group"], {"label": r["group"], "ids": []})["ids"].append(rid)
        if r.get("side") == "buyer":
            continue                                     # its "customers" are its vendors: not a buyer's exposure
        for c in r["customers"]:
            # buyer exposure is about NAMED buyers (labs, hyperscalers, neoclouds, Nvidia); segment labels such as
            # "Commercial Airplanes customers" or "Defense customers" are a company's own split, not a buyer
            if c["type"] not in ("bigtech", "ailab", "nvidia", "neocloud") or GENERIC_CP.search(c["name"] or ""):
                continue
            e = cp.setdefault(c["name"], {"type": c["type"], "sym": CP_SYM.get(c["name"]), "in": []})
            e["in"].append([rid, c["bn"]])
    for name, e in cp.items():
        rt = rating_of(name)
        if rt:
            e["rating"] = rt[1]
            e["ig"] = rt[0] >= IG_CODE
        e["total_bn"] = round(sum(x[1] for x in e["in"]), 1)
    for g in groups.values():
        g["ids"].sort(key=lambda i: -(cur[i].get("total_bn") or 0))
    return cur, {k: v for k, v in groups.items() if v["ids"]}, cp


def build(offline=False):
    edgar = Edgar(cache_dir=CACHE, offline=offline)
    try:
        cik_of = load_cik_map(edgar)
    except EdgarBlocked as e:
        print(f"backlog: SEC blocked ({e}) — set SEC_CONTACT", file=sys.stderr)
        return 2
    universe = load_universe()
    all_rows = load_universe(all_regions=True)
    ins = list(LEDGER_IN.glob("ledger_*.json"))
    if ins and (not LEDGER.exists() or max(f.stat().st_mtime for f in ins) > LEDGER.stat().st_mtime):
        merge_ledger()                                   # data/ is git-ignored: rebuild the merged ledger from state/
    raw = fetch_all(edgar, offline)
    wanted, accs_by_cik = timing_wanted(raw, cik_of, universe)
    atomic_write_json(CACHE / "timing_wanted.json", wanted)
    try:
        import backlog_rpo_timing as rpt
        timing = rpt.load_results() if offline else rpt.fill(wanted, budget_s=TIMING_BUDGET_S)
    except Exception as e:                                   # noqa: BLE001 — the share is optional, the tab is not
        print(f"backlog: 12-month share parser skipped ({e})", flush=True)
        timing = {}
    rows, alias, n_live = build_rows(raw, cik_of, universe, edgar, offline, timing=timing)
    sym_of_cik = {r["cik"]: s_ for s_, r in rows.items()}
    atomic_write_json(CACHE / "accs.json", {sym_of_cik[c]: a for c, a in accs_by_cik.items() if c in sym_of_cik})
    homes = home_aliases(rows, all_rows)
    for home, us_sym in homes.items():
        alias.setdefault(home, us_sym)
    cur, groups, cp = curated_block(universe, all_rows)
    latest = max((r["k"]["end"] for r in rows.values() if not r["k"]["stale"]), default=None)
    out = {
        "as_of": today().isoformat(),
        "built_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "latest_end": latest,
        "n": len(rows), "n_live": n_live,
        "cols": ["end", "rpo", "ttm", "revq", "cl", "ca", "ar", "pct"],
        "unit": "millions (row ccy)",
        "src": "SEC XBRL frames: us-gaap RevenueRemainingPerformanceObligation, ContractWithCustomerLiability, "
               "revenue (3- and 12-month); curated counterparty ledger from company filings and releases",
        "rows": rows, "alias": alias, "homes": len(homes), "cur": cur, "groups": groups, "cp": cp,
    }
    atomic_write_json(OUT, out, separators=(",", ":"), ensure_ascii=False)
    kb = OUT.stat().st_size / 1024
    fixed = sum(1 for r in rows.values() if r.get("fix"))
    print(f"backlog: {len(rows)} companies ({n_live} current) · {len(cur)} curated · latest {latest} · "
          f"{fixed} with scale fixes · {kb:.0f} KB → {OUT.relative_to(ROOT)}")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", nargs="?", default="build", choices=("build", "merge-ledger"))
    ap.add_argument("--offline", action="store_true", help="cache only, no network")
    a = ap.parse_args(argv)
    if a.cmd == "merge-ledger":
        merge_ledger()
        return 0
    return build(a.offline)


if __name__ == "__main__":
    sys.exit(main())
