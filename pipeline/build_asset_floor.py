#!/usr/bin/env python3
"""build_asset_floor.py — the ▣ Asset floor face's feed: web/data/asset_floor.json.

WHY (2026-10-01, lane AF). The deep-value study (deep-value-lab/docs/FINDINGS_2026-10-01.md) found
that no model is justified — every "price below asset value" ratio has no ranking power across the
US universe 2010-2024 — but that a CONSOLIDATED VIEW is: names priced at or below asset value exist
mostly outside the US, their inputs already sit in two feeds, and the honest thing to print beside
them is the measured base rate. This file is that view's data, computed once; the browser
(web/asset_floor.js) only filters and paints.

  inputs   web/data/fundamentals.json      market, mcap, pb, pe, shy, f_score, de, dup   (read-only)
           web/data/valuation_models.json  close, ptbv, floor_pct, route, sector, industry (read-only)
           web/data/rotation.json          r_1y, r_1m (21/252 sessions) -> 12-1 momentum  (read-only)
  output   web/data/asset_floor.json       schema 1, columnar rows + dictionaries (contract below)

Run by run_all.sh / run_close_refresh.sh right after engine_valuation_models.py (a failure WARNs and
never fails the run), or alone:

  python3 pipeline/build_asset_floor.py [--check]

  --check   build and print the self-checks and the per-market table; write nothing (exit 1 on a
            failed check)

Stdlib only. Nothing here fetches anything: market data reaches this file only through the three
TradingView-built feeds above.

RULES (identical to the study, docs/XSEC_SHORTLIST_2026-09-30.md):
  ey      = 1 / pe when pe > 0, else null (a loss or no P/E has no earnings yield)
  Tier 3  floor_pct >= 100 and ey > 0        (Graham net-net, profitable)
  Tier 2  0 < ptbv < 0.67 and ey > 0.10      (under 2/3 of tangible book, P/E under 10)
  Tier 1  0 < pb < 0.5 and ey >= 0.20        (under half of book, P/E 5 or less)
          a row takes the HIGHEST tier it meets; 0 = none
  read    floor (floor_pct >= 100) > below_tbv (0 < ptbv < 1) > below_book (0 < pb < 1)
          > asset_rich (1 <= ptbv < 1.5) > null — first match wins; a negative book never reads
          as "below book"
  mom     12-1 momentum = (1 + r_1y) / (1 + r_1m) - 1, in %: the close 21 sessions ago over the close
          252 sessions ago — the study's mom_12_1 exactly (deep-value-lab/code/build_dataset.py:36)
  size    USD market-cap bucket: <$50M · $50-300M · $300M-2B · $2-10B · >$10B (index 0-4)
  chk     1 when floor per share exceeds book per share by more than 5% (floor_pct * pb > 105): net
          current assets cannot exceed book value, so one of the two inputs is wrong or stale
  fbook   1 on the valuation engine's "spac" route (SPACs and investment holding companies), where
          the floor is book value — the trust or NAV — rather than net current assets
  dup     cross-listing duplicate lines (fundamentals dup = 1) are dropped: a company counts once

CONTRACT (asset_floor.json):
  schema, as_of (valuation_models), scanner_as_of, fund_as_of, mom_as_of (rotation), built_at,
  method, source, encoding, tiers[], reads[], size_buckets[], baserates{}, totals{}, markets[],
  dicts{market, sector, industry, read}, cols[], rows[[...]]
  rows are sorted tier desc, ey desc, mcap desc; a column named in dicts holds an index into it.
  markets[] is one row per market (sorted by candidates, then names): market, region (the Markets
  tab's region-filter value), names, tier3, tier2, tier1, cands, floor, below_book, below_tbv,
  n_pb, n_ptbv, pct_below_book, pct_below_tbv. totals has the same keys over every market.
"""
import argparse
import json
import math
import os
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "web" / "data"
FUND = DATA / "fundamentals.json"
VM = DATA / "valuation_models.json"
ROT = DATA / "rotation.json"
OUT = DATA / "asset_floor.json"

SCHEMA = 1
SGT = timezone(timedelta(hours=8))
SIZE_TARGET = int(1.5 * 1024 * 1024)          # the brief's ceiling; over it is reported, not an error
SOURCE = "deep-value-lab/docs/FINDINGS_2026-10-01.md"

SIZE_EDGES = (50e6, 300e6, 2e9, 10e9)
SIZE_BUCKETS = ["<$50M", "$50-300M", "$300M-2B", "$2-10B", ">$10B"]
# The Markets tab filters on REGION names; the feeds tag rows with MARKET names. They differ only for
# the US (engine_rotation.REGION_CANON, app.js REGION_OF_MARKET).
REGION_OF_MARKET = {"US": "United States"}

TIERS = [
    {"tier": 3, "label": "Tier 3", "short": "net-net",
     "rule": "Floor % ≥ 100 and earnings yield > 0",
     "words": "Net current assets (cash, receivables and inventory less every liability) or net cash cover "
              "the price, and the company made a profit over the last year: Graham's net-net with a profit test.",
     "measured": "Measured in the US as price ≤ NCAV: 27% gained more than 50% in a year, 28% lost more than "
                 "half, median +2.5% (universe +7.3%). About 13 names a month, median $57M. A lottery ticket."},
    {"tier": 2, "label": "Tier 2", "short": "< ⅔ tangible book",
     "rule": "0 < P/TBV < 0.67 and earnings yield > 10%",
     "words": "The price is under two-thirds of tangible book (book less goodwill and intangibles) and one "
              "year of earnings is worth more than a tenth of the price (P/E under 10).",
     "measured": "Not measured as a basket. The nearest measured screen, price < tangible book: 22% gained "
                 "more than 50%, 14% lost more than half, median +12.2%."},
    {"tier": 1, "label": "Tier 1", "short": "< ½ book",
     "rule": "0 < P/B < 0.5 and earnings yield ≥ 20%",
     "words": "The price is under half of book value and one year of earnings is worth at least a fifth of "
              "the price (P/E 5 or less).",
     "measured": "Measured exactly: 22% gained more than 50%, 13% lost more than half, median +12.5%. In the "
                 "investable set (≥ $300M, ≥ $1M/day) about 7 names a month, +5.4 ± 8.0 pp a year — the "
                 "only investable screen with a positive mean, and its interval spans zero."},
]
READS = [
    {"id": "floor", "label": "Floor", "rule": "Floor % ≥ 100",
     "words": "Net current assets or net cash per share are at least the price: the liquid part of the "
              "balance sheet alone covers what you pay. On SPACs and investment holding companies the "
              "floor is book value (the trust or NAV)."},
    {"id": "below_tbv", "label": "Below tangible book", "rule": "0 < P/TBV < 1",
     "words": "The price is under tangible book value: equity less goodwill and intangibles."},
    {"id": "below_book", "label": "Below book", "rule": "0 < P/B < 1",
     "words": "The price is under book value but not under tangible book (or tangible book is unknown): "
              "the cushion is goodwill and intangibles, which rarely fetch anything in a sale."},
    {"id": "asset_rich", "label": "Asset-rich", "rule": "1 ≤ P/TBV < 1.5",
     "words": "Not below asset value, but within half again of tangible book."},
]
READ_IDS = [r["id"] for r in READS]

# The study's §5 table (US, eligible = mcap ≥ $10M, $vol ≥ $20k/day, SEC equity known; 181 monthly
# cohorts, equal weight, 12-month hold; label = 12-month return minus the cohort's equal-weight mean).
# COPIED, not computed: the source is the findings document and the face prints it verbatim.
BASE_ROWS = [
    # screen, names/month, median mcap, mean excess pp, yearly mean, yearly se, median return %, gain>50 %, lose>50 %
    ("Universe", 1601, "$2.6B", 0.0, 0.0, 0.0, 7.3, 14, 11),
    ("Price < book", 230, "$725M", 6.7, 3.8, 2.5, 11.9, 21, 13),
    ("Price < tangible book", 152, "$542M", 9.0, 5.6, 3.1, 12.2, 22, 14),
    ("Price ≤ NCAV (net-net)", 13, "$57M", 21.6, 10.9, 9.9, 2.5, 27, 28),
    ("Price ≤ ⅔ NCAV (Graham)", 7, "$41M", 13.7, 4.3, 9.7, -3.5, 24, 32),
    ("P/B < 0.5 and EY ≥ 20%", 15, "$169M", 7.5, 3.9, 5.5, 12.5, 22, 13),
    ("Buffett-1950 (EY ≥ 50%, below book, profitable)", 8.6, "$90M", 8.5, 9.2, 10.6, 8.3, 21, 17),
]
BASE_KEYS = ["screen", "names_month", "median_mcap", "mean_excess_pp", "yearly_mean_pp", "yearly_se_pp",
             "median_ret_pct", "gain50_pct", "lose50_pct"]
BASERATES = {
    "strip": ("US 2010-24, names like these: below book gained >50% in a year 21% of the time and lost >50% "
              "13% (median +12% vs +7% universe); net-nets 27% / 28% (median +2.5%); P/B<0.5 & EY≥20% "
              "22% / 13%. Mostly small names; excess over peers of the same size ≈ 0; nothing measured "
              "outside the US."),
    "universe": ("US 2010-2024. Eligible = market cap ≥ $10M, ≥ $20k/day traded, SEC equity known. 181 "
                 "monthly cohorts, equal-weight baskets held 12 months. Excess = 12-month return minus the "
                 "cohort's equal-weight mean."),
    "rows": [dict(zip(BASE_KEYS, r)) for r in BASE_ROWS],
    "size_trap": ("Below-book names under $300M earned +24..+27 pp of excess, but so did every eligible name "
                  "under $300M (+22..+26 pp); above $2B below-book names lost 5–6 pp and the universe lost "
                  "4–5 pp. The deep-value basket's excess is almost entirely the small-cap (and survivorship) "
                  "effect, not the cheapness."),
    "investable": ("Restricted to an investable set (market cap ≥ $300M, ≥ $1M/day): price < book −2.3 ± "
                   "2.5 pp a year, price < tangible book −1.1 ± 3.0, net-nets about 2 names a month (yearly "
                   "−0.6 ± 7.9), P/B < 0.5 and EY ≥ 20% (about 7 a month) +5.4 ± 8.0 with 25% gaining "
                   "more than 50% and 9% losing more than half — the only investable screen with a positive "
                   "mean, and its interval spans zero."),
    "ranking": ("No classic cheapness ratio ranks forward returns: rank correlations of book/market, tangible "
                "book/market, NCAV/market cap and a composite all sit between −0.03 and +0.04, none "
                "significant. What does rank is share-count discipline: a falling share count t = 3.9 and "
                "buyback yield t = 3.2, both surviving the multiple-testing correction."),
    "traps": ("Inside the price-below-book set, the F-score and 12-1 momentum do not separate re-raters from "
              "value traps (AUC 0.49 and 0.48, where 0.5 is a coin flip). The study's F-score is the 9-point "
              "Piotroski score built from SEC filings; this face's F column is the Cockpit's 0–6 checklist."),
    "survivorship": ("The US panel still misses most delisted names: adding back one fifth of them cut the "
                     "headline excess returns by a fifth to a third, so every figure here flatters."),
    "outside_us": ("Nothing was measured outside the US: there is no book-value history for the other 21 "
                   "markets yet."),
    "source": SOURCE,
}

COLS = ["symbol", "market", "sector", "industry", "mcap", "close", "pb", "ptbv", "floor_pct", "ey", "shy",
        "f_score", "de", "mom", "size", "tier", "read", "chk", "fbook"]
DICT_COLS = ["market", "sector", "industry", "read"]


# ───────────────────────────── pure rules (unit-tested) ─────────────────────────────
def num(x):
    """A finite float, or None. Booleans are not numbers here."""
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        return None
    x = float(x)
    return x if math.isfinite(x) else None


def earnings_yield(pe):
    pe = num(pe)
    return (1.0 / pe) if (pe is not None and pe > 0) else None


def tier_of(floor_pct, ptbv, pb, ey):
    """The study's three screens; the highest one met wins, 0 = none."""
    if ey is None:
        return 0
    if floor_pct is not None and floor_pct >= 100 and ey > 0:
        return 3
    if ptbv is not None and 0 < ptbv < 0.67 and ey > 0.10:
        return 2
    if pb is not None and 0 < pb < 0.5 and ey >= 0.20:
        return 1
    return 0


def read_of(floor_pct, ptbv, pb):
    if floor_pct is not None and floor_pct >= 100:
        return "floor"
    if ptbv is not None and 0 < ptbv < 1:
        return "below_tbv"
    if pb is not None and 0 < pb < 1:
        return "below_book"
    if ptbv is not None and 1 <= ptbv < 1.5:
        return "asset_rich"
    return None


def size_bucket(mcap):
    mcap = num(mcap)
    if mcap is None or mcap <= 0:
        return None
    for i, edge in enumerate(SIZE_EDGES):
        if mcap < edge:
            return i
    return len(SIZE_EDGES)


def mom_12_1(r_1y, r_1m):
    """12-1 momentum in % from two close-to-close % returns (252 and 21 sessions)."""
    a, b = num(r_1y), num(r_1m)
    if a is None or b is None or (1 + b / 100.0) <= 0:
        return None
    return ((1 + a / 100.0) / (1 + b / 100.0) - 1) * 100.0


def floor_check(floor_pct, pb):
    """1 when the floor per share exceeds book per share by > 5% (impossible for net current assets)."""
    if floor_pct is None or pb is None or pb <= 0:
        return None
    return 1 if floor_pct * pb > 105.0 else None


def rnd(x, nd):
    return None if x is None else round(x, nd)


def is_dup(fr):
    d = fr.get("dup")
    return bool(d) and d not in (0, 0.0, "0", False)


# ───────────────────────────── build ─────────────────────────────
def build_rows(fund_rows, vm_rows, rot_by_sym):
    out = []
    dropped = 0
    for sym, fr in fund_rows.items():
        if not isinstance(fr, dict):
            continue
        if is_dup(fr):
            dropped += 1
            continue
        vr = vm_rows.get(sym) or {}
        rr = rot_by_sym.get(sym) or {}
        pb = num(fr.get("pb"))
        if pb is None:
            pb = num(vr.get("pb"))
        ptbv = num(vr.get("ptbv"))
        floor_pct = num(vr.get("floor_pct"))
        ey = earnings_yield(fr.get("pe"))
        mcap = num(fr.get("mcap"))
        fs = num(fr.get("f_score"))
        row = {
            "symbol": sym,
            "market": fr.get("market") or vr.get("market") or None,
            "sector": vr.get("sector") or rr.get("sector") or fr.get("sector") or None,
            "industry": vr.get("industry") or None,
            "mcap": mcap,
            "close": num(vr.get("close")) if num(vr.get("close")) is not None else num(rr.get("close")),
            "pb": pb,
            "ptbv": ptbv,
            "floor_pct": floor_pct,
            "ey": ey,
            "shy": num(fr.get("shy")),
            "f_score": int(fs) if fs is not None else None,
            "de": num(fr.get("de")),
            "mom": mom_12_1(rr.get("r_1y"), rr.get("r_1m")),
            "size": size_bucket(mcap),
            "tier": tier_of(floor_pct, ptbv, pb, ey),
            "read": read_of(floor_pct, ptbv, pb),
            "chk": floor_check(floor_pct, pb),
            "fbook": 1 if (vr.get("route") == "spac" and floor_pct is not None) else None,
        }
        out.append(row)
    out.sort(key=lambda r: (-r["tier"], -(r["ey"] if r["ey"] is not None else -1e9),
                            -(r["mcap"] or 0), r["symbol"]))
    return out, dropped


def _agg(rows):
    names = len(rows)
    t = {3: 0, 2: 0, 1: 0}
    floor = bb = btbv = npb = nptbv = 0
    for r in rows:
        if r["tier"] in t:
            t[r["tier"]] += 1
        if r["read"] == "floor":
            floor += 1
        if r["pb"] is not None:
            npb += 1
            if 0 < r["pb"] < 1:
                bb += 1
        if r["ptbv"] is not None:
            nptbv += 1
            if 0 < r["ptbv"] < 1:
                btbv += 1
    return {
        "names": names, "tier3": t[3], "tier2": t[2], "tier1": t[1], "cands": t[3] + t[2] + t[1],
        "floor": floor, "below_book": bb, "below_tbv": btbv, "n_pb": npb, "n_ptbv": nptbv,
        "pct_below_book": round(100.0 * bb / npb, 1) if npb else None,
        "pct_below_tbv": round(100.0 * btbv / nptbv, 1) if nptbv else None,
    }


def build_markets(rows):
    by = {}
    for r in rows:
        by.setdefault(r["market"] or "?", []).append(r)
    mk = []
    for m, rs in by.items():
        a = _agg(rs)
        a = {"market": m, "region": REGION_OF_MARKET.get(m, m), **a}
        mk.append(a)
    mk.sort(key=lambda a: (-a["cands"], -a["names"], a["market"]))
    return mk, _agg(rows)


# Wire precision per column. The feeds carry pb/ptbv/de/shy at 2 dp and floor_pct at 1 dp, so those
# are lossless. ey keeps 6 dp with a positive floor: a P/E of 20,000 is still a profit, and rounding it
# to 0 would drop the name from "Profitable only". mcap goes out in USD MILLIONS (1 dp) and close at 5
# significant figures — the two cuts that keep 15.5k rows under the 1.5 MiB target.
PREC = {"pb": 2, "ptbv": 2, "floor_pct": 1, "ey": 6, "shy": 2, "de": 2, "mom": 1}


def _sig(v, digits=5):
    if v == 0:
        return 0.0
    return round(v, max(0, digits - 1 - int(math.floor(math.log10(abs(v))))))


def wire(c, v):
    """One value as it goes on the wire (None stays None)."""
    if v is None:
        return None
    if c == "mcap":
        w = round(v / 1e6, 1)
    elif c == "close":
        w = _sig(v)
    elif c in PREC:
        w = round(v, PREC[c])
        if w == 0 and v > 0 and c == "ey":
            w = 10 ** -PREC[c]                   # still a profit
        elif w == 0 and v < 0 and c == "shy":
            w = -(10 ** -PREC[c])                # still dilution
    else:
        return v
    if w == 0:
        w = 0.0                                  # never write -0.0
    return int(w) if float(w).is_integer() else w


def encode(rows):
    """Columnar rows; DICT_COLS hold an index into dicts[col] (sorted, so the file is stable)."""
    dicts = {c: sorted({r[c] for r in rows if r[c] is not None}) for c in DICT_COLS}
    idx = {c: {v: i for i, v in enumerate(dicts[c])} for c in DICT_COLS}
    enc = []
    for r in rows:
        a = []
        for c in COLS:
            v = r[c]
            if v is None:
                a.append(None)
            elif c in idx:
                a.append(idx[c][v])
            else:
                a.append(wire(c, v))
        enc.append(a)
    return dicts, enc


def decode(payload):
    """The inverse of encode() — what the browser does. Used by --check and the tests."""
    cols, dicts = payload["cols"], payload.get("dicts") or {}
    out = []
    for a in payload["rows"]:
        o = {}
        for i, c in enumerate(cols):
            v = a[i]
            if v is not None and c in dicts:
                v = dicts[c][v]
            o[c] = v
        out.append(o)
    return out


def build(fund, vm, rot, built_at=None):
    """The payload alone (what gets written)."""
    return build_with_rows(fund, vm, rot, built_at)[0]


def build_with_rows(fund, vm, rot, built_at=None):
    """(payload, exact rows) — the exact rows are what the self-checks hold the wire to."""
    fund_rows = (fund or {}).get("rows") or {}
    vm_rows = (vm or {}).get("rows") or {}
    rot_rows = (rot or {}).get("rows") or []
    if isinstance(rot_rows, dict):                       # tolerate a symbol-keyed rotation feed
        rot_by_sym = rot_rows
    else:
        rot_by_sym = {r.get("symbol"): r for r in rot_rows if isinstance(r, dict) and r.get("symbol")}
    rows, dropped = build_rows(fund_rows, vm_rows, rot_by_sym)
    markets, totals = build_markets(rows)
    dicts, enc = encode(rows)
    n_mom = sum(1 for r in rows if r["mom"] is not None)
    method = (
        "One row per company in web/data/fundamentals.json, cross-listing duplicate lines dropped "
        f"({dropped} this run), joined by symbol to valuation_models.json (P/TBV, floor, sector, industry, "
        "close) and rotation.json (12-1 momentum from its 252- and 21-session returns, as that file stood "
        "when this ran - at worst one session older than the fundamentals, which a measure that skips the "
        "latest month does not notice). Earnings yield = 1 / trailing P/E where P/E > 0. Tiers are the "
        "deep-value study's three screens (Tier 3 net-net: Floor % >= 100 and profitable; Tier 2: P/TBV "
        "under 0.67 and EY over 10%; Tier 1: P/B under 0.5 and EY 20% or more; highest met wins). Nothing "
        "here is a forecast, a fair value or a score: no column carries a measured out-of-sample edge, "
        f"so nothing is shaded. Base rates are copied from {SOURCE} (US 2010-2024 only).")
    payload = {
        "schema": SCHEMA,
        "as_of": str((vm or {}).get("as_of") or (fund or {}).get("as_of") or "")[:10] or None,
        "scanner_as_of": (vm or {}).get("scanner_as_of"),
        "fund_as_of": (fund or {}).get("as_of"),
        "mom_as_of": (rot or {}).get("as_of"),
        "built_at": built_at or datetime.now(SGT).isoformat(timespec="seconds"),
        "method": method,
        "source": SOURCE,
        "encoding": ("columnar: rows[i][j] is column cols[j]; a column named in dicts holds an index into "
                     "dicts[column]; null = no value. ey is a fraction (0.1 = 10%); pb/ptbv are multiples; "
                     "floor_pct, shy and mom are percent; mcap is USD MILLIONS; close is the local-currency "
                     "price; size indexes size_buckets."),
        "n": len(rows),
        "dropped_dups": dropped,
        "coverage": {"mom": n_mom, "pb": totals["n_pb"], "ptbv": totals["n_ptbv"],
                     "floor_pct": sum(1 for r in rows if r["floor_pct"] is not None),
                     "ey": sum(1 for r in rows if r["ey"] is not None)},
        "tiers": TIERS,
        "reads": READS,
        "size_buckets": SIZE_BUCKETS,
        "baserates": BASERATES,
        "totals": totals,
        "markets": markets,
        "dicts": dicts,
        "cols": COLS,
        "rows": enc,
    }
    return payload, rows


def dumps(payload):
    return json.dumps(payload, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def write_atomic(path, payload):
    """Temp file in the same directory, then os.replace: a reader never sees a half-written file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    text = dumps(payload)
    fd, tmp = tempfile.mkstemp(prefix="." + path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o644)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return len(text.encode("utf-8"))


# ───────────────────────────── self-checks ─────────────────────────────
def self_checks(payload, exact_rows=None):
    """Returns a list of failure strings (empty = pass). Rules are checked on the exact (pre-wire) rows
    when given; the decoded wire rows must then agree with them on every key and categorical field."""
    fails = []
    wire_rows = decode(payload)
    rows = exact_rows if exact_rows is not None else wire_rows
    if len(wire_rows) != payload["n"]:
        fails.append(f"row count {len(wire_rows)} != n {payload['n']}")
    if exact_rows is not None:
        for e, w in zip(exact_rows, wire_rows):
            for k in ("symbol", "market", "sector", "industry", "tier", "read", "size", "f_score", "chk", "fbook"):
                if e[k] != w[k]:
                    fails.append(f"{e['symbol']}: {k} {e[k]!r} decoded as {w[k]!r}")
                    break
            if (e["ey"] is None) != (w["ey"] is None) or (e["ey"] is not None and (w["ey"] > 0) != (e["ey"] > 0)):
                fails.append(f"{e['symbol']}: earnings-yield sign lost on the wire")
            if (e["shy"] is not None) and ((w["shy"] >= 0) != (e["shy"] >= 0)):
                fails.append(f"{e['symbol']}: shareholder-yield sign lost on the wire")
            if len(fails) > 20:
                break
    syms = [r["symbol"] for r in rows]
    if len(set(syms)) != len(syms):
        fails.append("duplicate symbols in rows")
    for r in rows:
        t, ey = r["tier"], r["ey"]
        if t == 3 and not (r["floor_pct"] is not None and r["floor_pct"] >= 100 and ey is not None and ey > 0):
            fails.append(f"{r['symbol']}: tier 3 without its rule")
        if t == 2 and not (r["ptbv"] is not None and 0 < r["ptbv"] < 0.67 and ey is not None and ey > 0.10):
            fails.append(f"{r['symbol']}: tier 2 without its rule")
        if t == 1 and not (r["pb"] is not None and 0 < r["pb"] < 0.5 and ey is not None and ey >= 0.20):
            fails.append(f"{r['symbol']}: tier 1 without its rule")
        if r["read"] is not None and r["read"] not in READ_IDS:
            fails.append(f"{r['symbol']}: unknown read {r['read']}")
        if ey is not None and ey <= 0:
            fails.append(f"{r['symbol']}: non-positive earnings yield")
        if len(fails) > 20:
            break
    tot = payload["totals"]
    for k in ("names", "tier3", "tier2", "tier1", "cands", "below_book", "below_tbv"):
        s = sum(m[k] for m in payload["markets"])
        if s != tot[k]:
            fails.append(f"markets[].{k} sums to {s}, totals says {tot[k]}")
    for t in (3, 2, 1):
        n = sum(1 for r in rows if r["tier"] == t)
        if n != tot[f"tier{t}"]:
            fails.append(f"tier{t}: rows {n} != totals {tot['tier' + str(t)]}")
    return fails


def report(payload, nbytes):
    tot = payload["totals"]
    print(f"asset_floor: {payload['n']:,} names ({payload['dropped_dups']} duplicate lines dropped) · "
          f"tier 3 {tot['tier3']} · tier 2 {tot['tier2']} · tier 1 {tot['tier1']} · "
          f"candidates {tot['cands']} · as_of {payload['as_of']} · mom_as_of {payload['mom_as_of']}")
    cov = payload["coverage"]
    print("  coverage: " + ", ".join(f"{k} {v:,}" for k, v in cov.items()))
    print(f"  {'market':<13}{'names':>7}{'T3':>5}{'T2':>5}{'T1':>5}{'cands':>7}{'%<book':>8}{'%<TBV':>8}")
    for m in payload["markets"]:
        print(f"  {m['market']:<13}{m['names']:>7}{m['tier3']:>5}{m['tier2']:>5}{m['tier1']:>5}{m['cands']:>7}"
              f"{(m['pct_below_book'] if m['pct_below_book'] is not None else float('nan')):>8.1f}"
              f"{(m['pct_below_tbv'] if m['pct_below_tbv'] is not None else float('nan')):>8.1f}")
    flag = "" if nbytes <= SIZE_TARGET else f"  !! over the {SIZE_TARGET / 1048576:.1f} MiB target"
    print(f"  size {nbytes / 1024:.0f} KB{flag}")


def load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true", help="build and self-check; write nothing")
    ap.add_argument("--out", default=str(OUT), help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    try:
        fund, vm = load(FUND), load(VM)
    except (OSError, ValueError) as e:
        print(f"build_asset_floor: cannot read inputs ({e}); leaving {Path(args.out).name} as it was",
              file=sys.stderr)
        return 1
    try:
        rot = load(ROT)
    except (OSError, ValueError) as e:
        print(f"build_asset_floor: WARN rotation.json unreadable ({e}); 12-1 momentum left blank",
              file=sys.stderr)
        rot = {}
    payload, exact = build_with_rows(fund, vm, rot)
    fails = self_checks(payload, exact)
    nbytes = len(dumps(payload).encode("utf-8"))
    report(payload, nbytes)
    if fails:
        print("build_asset_floor: SELF-CHECK FAILED\n  " + "\n  ".join(fails[:20]), file=sys.stderr)
        return 1
    if args.check:
        print("  --check: self-checks pass; nothing written")
        return 0
    n = write_atomic(args.out, payload)
    print(f"wrote {args.out}  bytes={n:,}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
