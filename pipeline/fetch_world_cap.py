#!/usr/bin/env python3
"""World listed-equity capitalisation, for the two denominators the country
board cannot compute from its own tape.

The board knows what IT covers. It does not know what it MISSES, and both of
those are questions a reader asks the moment a market-cap column exists:

  "% of world"  needs the capitalisation of every listed company on earth, not
                just the twenty markets we carry. Summing our own rows answers
                a different question and flatters every one of them.
  "Coverage"    needs the capitalisation of everything listed on THIS market's
                exchanges, including the names below our size floor. This is
                the honesty column: a market at 40% coverage has a row built on
                less than half of itself, and no share-of-world figure says so.

Both come from the same TradingView scanner the rest of the pipeline uses.

TWO TRAPS, both measured rather than assumed:

1. CROSS-LISTINGS. A naive global sum is wildly wrong — NVIDIA alone appears on
   28 exchange lines (Bogota, Warsaw, Vienna, London, BSE...), each carrying its
   full capitalisation. Counting only the HOME line is what `is_primary` is for,
   and it is used here with one guard: some companies have no line flagged
   primary at all — Nestle, Roche, Novartis, UBS — and filtering on the flag
   alone deletes them from the world entirely. See _dedupe().

2. FOREIGN LISTINGS ON A LOCAL VENUE. The per-market coverage denominators have
   the same disease one level down: Frankfurt quotes most of the S&P 500 and
   Warsaw quotes NVIDIA, each at full company capitalisation. Left in, the
   twenty exchange totals summed to 233% of the entire world — Germany alone
   read $87T against a real ~$3T. The same primary-line filter removes them.

`country` is the company's DOMICILE, so the world split is by where a company
is FROM. The per-market totals count companies whose HOME listing is on that
market's exchanges, which is the comparable denominator for our own rows.
"""
import json
import re
import ssl
import sys
import time
import urllib.request
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common                                               # noqa: E402
import markets                                              # noqa: E402
import share_classes                                        # noqa: E402

try:
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    CTX = ssl.create_default_context()

UA = "Mozilla/5.0"
# Our market key -> TradingView's domicile string, where the two differ.
DOM_NAME = {"US": "United States", "UK": "United Kingdom", "Korea": "South Korea"}
OUT = Path(__file__).resolve().parent.parent / "web" / "data" / "world_cap.json"
# Below this a listing cannot move any figure on the board — the whole sub-$50M
# tail of 69,000 listings is a rounding error against a $200T world — and
# including it triples the page count for no visible change.
FLOOR_USD = 5e7
DUP_TOL = 0.01                       # keep in step with fetch_fundamentals
DUP_TOL_XLIST = 0.05                 # ditto, the cross-market window
PAGE = 1500
HK, CN = share_classes.HK, share_classes.CN
# The A+H class split (see _ah_class_caps) needs four more columns, on these two
# scans only; the other twenty calls are unchanged.
AH_COLS = ["total_shares_outstanding", "close", "description", "currency"]
_CLASS_B = re.compile(r"\bclass\s*b\b", re.I)


def _post(url, body, timeout=60):
    req = urllib.request.Request(
        url, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "User-Agent": UA})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
                return json.load(r)
        except Exception:                                   # noqa: BLE001
            if attempt == 3:
                raise
            time.sleep(4 * (attempt + 1))


def _dedupe(rows):
    """[(logoid, cap, bucket, is_primary)] -> {bucket: cap}, company counted once.

    A capitalisation window alone cannot do this job at world scale, and the
    reason is worth stating because the tape-level de-duplicator in
    fetch_fundamentals DOES use one. Inside our twenty curated markets two lines
    of a company agree to a fraction of a percent, so a 1% window is exact.
    Across the whole world the same company is quoted on venues that convert
    through their own stale FX — Apple reads $4,745B on NASDAQ and $4,624B on
    its Bogota line, 2.5% apart, and NVIDIA carries 28 such lines — so a 1%
    window leaves most of them uncounted, while the window wide enough to catch
    them (25%) starts fusing Adani Enterprises, Adani Power and Adani Ports into
    one company. There is no single threshold that does both.

    So this uses TradingView's own `is_primary` instead, which marks the home
    line and is exactly what a cross-listing is not. Its known failure is that
    some companies have NO line flagged primary at all — Nestle, Roche, Novartis
    and UBS among them — and filtering on it alone silently deletes them from
    the world; the fallback below catches precisely that case. Two sibling
    companies sharing a logoid (Samsung Electronics and Samsung Electro-
    Mechanics) are each primary on their home exchange and so both survive,
    which is the behaviour a capitalisation window could not deliver.
    """
    by = defaultdict(list)
    for lg, cap, bucket, prim in rows:
        if cap and cap > 0:
            by[lg].append((cap, bucket, bool(prim)))
    out, n = defaultdict(float), 0
    for lg, v in by.items():
        prim = [x for x in v if x[2]]
        if prim:
            # Every primary line is its own company; a second primary line at
            # the same capitalisation is a dual share class, so collapse those.
            prim.sort(key=lambda x: -x[0])
            used = [False] * len(prim)
            for i, (cap, bucket, _) in enumerate(prim):
                if used[i]:
                    continue
                for j in range(i + 1, len(prim)):
                    if not used[j] and abs(prim[j][0] - cap) / cap <= DUP_TOL:
                        used[j] = True
                out[bucket] += cap
                n += 1
        else:                       # TradingView flagged none — keep the largest
            cap, bucket, _ = max(v, key=lambda x: x[0])
            out[bucket] += cap
            n += 1
    return dict(out), n


def world_by_domicile():
    """Every listed company on earth above the floor, split by domicile."""
    url = "https://scanner.tradingview.com/global/scan"
    base = {"filter": [{"left": "market_cap_basic",
                        "operation": "greater", "right": FLOOR_USD}],
            "options": {"lang": "en"},
            "symbols": {"query": {"types": ["stock"]}, "tickers": []},
            "columns": ["logoid", "market_cap_basic", "country", "is_primary"],
            "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"}}
    total = _post(url, dict(base, range=[0, 2])).get("totalCount") or 0
    print(f"  world: {total:,} listings above ${FLOOR_USD / 1e6:.0f}M")
    rows = []
    for a in range(0, total, PAGE):
        d = _post(url, dict(base, range=[a, min(a + PAGE, total)])).get("data", [])
        if not d:
            continue
        for r in d:
            lg, cap, ctry, prim = r["d"]
            rows.append((lg or r["s"], cap, ctry or "Unknown", prim))
        time.sleep(0.1)
    by, n = _dedupe(rows)
    print(f"  world: {len(rows):,} lines -> {n:,} companies, "
          f"${sum(by.values()) / 1e12:,.1f}T")
    return by, n, len(rows)


def _fx_per_usd(mkey):
    """Units of the market's currency per USD, as the live tape recorded them.

    Taken from fundamentals.json's own `fx` block rather than re-fetched: the
    coverage ratio compares our covered cap against this total, and a rate that
    moved between the two calls would show up as a change in coverage.
    """
    f = getattr(_fx_per_usd, "_c", None)
    if f is None:
        try:
            env = json.loads((OUT.parent / "fundamentals.json").read_text())
            f = {k: v.get("per_usd") for k, v in (env.get("fx") or {}).items()}
        except Exception:                                   # noqa: BLE001
            f = {}
        _fx_per_usd._c = f
    v = f.get(mkey)
    if not v:
        # 2026-10-19: this fallback was silent and left Italy's cap_usd ~11 % low for weeks (per_usd missing → 1.0).
        print(f"WARN: fetch_world_cap: no per_usd for market {mkey!r} in fundamentals.json — using 1.0, cap_usd will be off")
        return 1.0
    return v


def _num(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return v if v == v and abs(v) != float("inf") else None


def _ah_class_caps(hk_data, cn_data):
    """{scanner symbol: CLASS cap in that line's local currency} for every A+H
    company the exchange scans can split, plus (n_split, n_fallback).

    The same rule as share_classes.link_share_classes, so the Hong Kong and
    China denominators partition a company exactly the way the tape's numerators
    do. Pairs: an HKEX line and an SSE/SZSE line of the same domicile that share
    a logoid with company caps within 5%, else an HK line and a China line of the
    same normalised name — the HK line marked 'Class H' or sharing the China
    line's logoid (Sanhua). Class cap = shares x close / fx, scaled so
    the two classes sum to the home line's company cap. Identical share counts,
    or unscaled class caps outside 0.5-1.5x company cap, leave the pair exactly
    as it was (no entry). B-shares and non-HKD/CNY counters never pair."""
    fx = {HK: _fx_per_usd(HK), CN: _fx_per_usd(CN)}
    ccy = {HK: "HKD", CN: "CNY"}

    def lines(data, mkt):
        out = []
        for r in data:
            d = r["d"]
            cap = _num(d[1])
            if not cap or cap <= 0 or d[7] != ccy[mkt]:
                continue
            out.append({"s": r["s"], "lg": d[0] or "", "ctry": d[3] or "",
                        "cap_u": cap / fx[mkt], "shs": _num(d[4]),
                        "close": _num(d[5]), "desc": d[6] or "", "mkt": mkt})
        return out

    H = lines(hk_data, HK)
    C = [c for c in lines(cn_data, CN) if not _CLASS_B.search(c["desc"])]
    pairs, used_h, used_c = [], set(), set()
    by_lg = defaultdict(list)
    for c in C:
        if c["lg"]:
            by_lg[c["lg"]].append(c)
    for h in sorted(H, key=lambda x: -x["cap_u"]):
        if not (h["lg"] and h["ctry"]):
            continue
        cands = [c for c in by_lg.get(h["lg"], ())
                 if c["s"] not in used_c and c["ctry"] == h["ctry"]
                 and abs(c["cap_u"] - h["cap_u"]) / max(c["cap_u"], h["cap_u"])
                 <= DUP_TOL_XLIST]
        if cands:
            c = min(cands, key=lambda c: abs(c["cap_u"] - h["cap_u"]))
            pairs.append((h, c))
            used_h.add(h["s"])
            used_c.add(c["s"])
    by_name = defaultdict(list)
    for c in C:
        if c["s"] not in used_c and c["ctry"]:
            by_name[(share_classes.norm_name(c["desc"]), c["ctry"])].append(c)
    for h in H:
        if h["s"] in used_h:
            continue
        nm = share_classes.norm_name(h["desc"])
        cands = [c for c in by_name.get((nm, h["ctry"]), ()) if c["s"] not in used_c]
        if not share_classes.is_h_line(h["desc"]):   # Sanhua: no 'Class H', same logoid
            cands = [c for c in cands if h["lg"] and c["lg"] == h["lg"]]
        if nm and cands:
            c = max(cands, key=lambda c: c["cap_u"])
            pairs.append((h, c))
            used_h.add(h["s"])
            used_c.add(c["s"])

    cls, n_split, n_fb = {}, 0, 0
    for h, c in pairs:
        home = {HK: h, CN: c}.get(h["ctry"]) or max((h, c), key=lambda x: x["cap_u"])
        co = home["cap_u"]
        if (not all(x["shs"] and x["shs"] > 0 and x["close"] and x["close"] > 0
                    for x in (h, c))
                or abs(h["shs"] - c["shs"]) <= 1e-9 * max(h["shs"], c["shs"])):
            n_fb += 1
            continue
        cc = {x["s"]: x["shs"] * x["close"] / fx[x["mkt"]] for x in (h, c)}
        tot = cc[h["s"]] + cc[c["s"]]
        if not (share_classes.RATIO_LO <= tot / co <= share_classes.RATIO_HI):
            n_fb += 1
            continue
        for x in (h, c):
            cls[x["s"]] = cc[x["s"]] * (co / tot) * fx[x["mkt"]]
        n_split += 1
    return cls, n_split, n_fb


def _belongs(data, mkey, cls=None):
    """[(key, cap, bucket, is_primary)] for the lines in `mkey`'s denominator:
    primary here, or issued by a company domiciled here. A+H class lines (`cls`)
    are forced in at their class cap under a key of their own, and the other
    lines of those companies (same logoid, cap within 1% — a second counter or
    a B-share) are left out so the company is not counted a second time."""
    want = DOM_NAME.get(mkey, mkey)
    cls = cls or {}
    sib = defaultdict(list)
    for r in data:
        if r["s"] in cls and r["d"][0] and r["d"][1]:
            sib[r["d"][0]].append(r["d"][1])
    rows = []
    for r in data:
        lg, cap, prim, ctry = r["d"][0], r["d"][1], r["d"][2], r["d"][3]
        if r["s"] in cls:
            rows.append(("cls:" + r["s"], cls[r["s"]], "t", True))
        elif cap and (prim or ctry == want) and not any(
                abs(cap - c0) / c0 <= DUP_TOL for c0 in sib.get(lg, ())):
            rows.append((lg or r["s"], cap, "t", prim))
    return rows


def exchange_totals():
    """Total listed cap on OUR markets' own exchanges, floor and filters off.

    This is the denominator of the coverage ratio, and it has to be built the
    same way our market rows are — by venue — or it would be comparing a set of
    exchanges against a set of domiciles and calling the difference coverage.

    A+H COMPANIES COUNT BY SHARE CLASS (2026-09-17), as the tape now does: the
    H-shares in Hong Kong's denominator (they were left out as non-primary and
    non-domiciled), the A-shares in China's at class cap rather than the whole
    company. See _ah_class_caps. Everything else is unchanged.
    """
    out, ah_data = {}, {}
    for mkey, m in markets.MARKETS.items():
        filt = [{"left": "market_cap_basic",
                 "operation": "greater", "right": FLOOR_USD}]
        if m.get("exchanges"):
            filt.append({"left": "exchange", "operation": "in_range",
                         "right": m["exchanges"]})
        body = {"filter": filt, "options": {"lang": "en"},
                "symbols": {"query": {"types": ["stock", "dr"]}, "tickers": []},
                "columns": ["logoid", "market_cap_basic", "is_primary",
                            "country"] + (AH_COLS if mkey in (HK, CN) else []),
                "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
                "range": [0, 9000], "markets": [m["scan"]]}
        url = f"https://scanner.tradingview.com/{m['scan']}/scan"
        try:
            data = _post(url, body).get("data", [])
        except Exception as e:                              # noqa: BLE001
            print(f"  {mkey}: FAILED ({type(e).__name__}) — coverage blank")
            continue
        # The per-market endpoints quote capitalisation in LOCAL currency, so
        # this is converted with the rate the tape itself used — read out of
        # fundamentals.json rather than fetched again — or the coverage ratio
        # would divide a dollar numerator by a yen denominator.
        # Only lines that BELONG to this market — primary here, or issued by a
        # company domiciled here. Both halves are needed and each covers the
        # other's failure. Without the domicile half, Switzerland read 1446%
        # coverage: TradingView flags no primary line for Nestle, Roche,
        # Novartis or UBS, so SIX's own denominator collapsed to $0.18T while
        # our tape still carried $2.54T of it. Without the primary half, the
        # German scanner returns tens of thousands of foreign cross-listings at
        # full company capitalisation — Frankfurt quotes most of the S&P 500 —
        # and the twenty totals summed to 233% of the entire world.
        rows = _belongs(data, mkey)
        by, n = _dedupe(rows)
        fx = _fx_per_usd(mkey)
        out[mkey] = {"cap_usd": by.get("t", 0.0) / fx, "n": n,
                     "ccy": m["ccy"], "per_usd": fx}
        print(f"  {mkey}: {len(rows):,} lines -> {n:,} companies")
        if mkey in (HK, CN):
            ah_data[mkey] = data
        time.sleep(1.5)
    # Both halves of an A+H company are needed before either market can be
    # re-counted by class, so Hong Kong is revisited once China has scanned.
    if HK in ah_data and CN in ah_data:
        if _fx_per_usd(HK) == 1.0 or _fx_per_usd(CN) == 1.0:
            # 1.0 is the no-fx-block fallback; HKD and CNY caps cannot be compared.
            print("  A+H class split SKIPPED — fundamentals.json has no HK/China fx")
            return out
        cls, n_split, n_fb = _ah_class_caps(ah_data[HK], ah_data[CN])
        for mkey in (HK, CN):
            before = out[mkey]["cap_usd"]
            by, n = _dedupe(_belongs(ah_data[mkey], mkey, cls))
            out[mkey].update(cap_usd=by.get("t", 0.0) / out[mkey]["per_usd"],
                             n=n, ah_split=n_split, ah_fallback=n_fb)
            print(f"  {mkey}: A+H by share class ({n_split} split, {n_fb} left "
                  f"whole) ${before / 1e12:,.2f}T -> "
                  f"${out[mkey]['cap_usd'] / 1e12:,.2f}T, {n:,} companies")
    return out


def main():
    # The world pass is ~50 pages and the exchange pass is 20 calls, so when
    # only the coverage denominators need rebuilding (a market added, a filter
    # changed) --exchanges-only reuses the world block already on disk rather
    # than re-walking 76,000 listings to arrive at the same number.
    reuse = "--exchanges-only" in sys.argv and OUT.exists()
    if reuse:
        old = json.loads(OUT.read_text())
        by_dom = old.get("by_domicile") or {}
        n_comp, n_lines = old.get("n_companies", 0), old.get("n_lines", 0)
        print(f"reusing world block from {OUT.name} "
              f"(${sum(by_dom.values()) / 1e12:,.1f}T, {n_comp:,} companies)")
    else:
        print("world capitalisation…")
        by_dom, n_comp, n_lines = world_by_domicile()
    print("exchange totals…")
    by_exch = exchange_totals()
    env = {
        # SETTLED SESSION, not the fetch wall clock (fixed 2026-09-18). This
        # stamp is what the platform ages every other file against, so a
        # rebuild outside the nightly window used to date it a day AHEAD of
        # the close it describes and read 19 current files as stale. The
        # wall clock is kept as `fetched_at` — it was never the session.
        "as_of": common.settled_session(),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "method": (
            "TradingView global scanner, every listed company above "
            f"${FLOOR_USD / 1e6:.0f}M, counted once at its HOME listing so a "
            "company quoted on five exchanges is not counted five times. Uses "
            "`is_primary`, with a fallback to the largest line for the "
            "companies TradingView flags no primary for at all (Nestle, Roche, "
            "Novartis, UBS). `by_domicile` is keyed by where a company is "
            "FROM; `by_exchange` counts companies whose home listing sits on "
            "that market's exchanges, the comparable denominator for our rows."),
        "floor_usd": FLOOR_USD,
        "n_companies": n_comp,
        "n_lines": n_lines,
        "total_usd": sum(by_dom.values()),
        "by_domicile": {k: round(v, 0) for k, v in
                        sorted(by_dom.items(), key=lambda kv: -kv[1])},
        "by_exchange": by_exch,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(env, separators=(",", ":")))
    print(f"wrote {OUT}  world ${env['total_usd'] / 1e12:,.1f}T "
          f"over {n_comp:,} companies")


if __name__ == "__main__":
    main()
