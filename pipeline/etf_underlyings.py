#!/usr/bin/env python3
"""Single-stock leveraged and inverse ETFs -> the stock each one multiplies (ETFs tab).

WHY. Decay = what a 2x fund delivered minus 2 x what its underlying did over the same window.
For an index fund the underlying is the largest plain ETF on the same index (build_etf.add_relative).
A single-stock fund (NVDL, TSLL, MSTU ...) multiplies one stock, so its underlying is the stock.

HOW. Up to three clues per fund (etf_common.classify single-stock flag, leverage factor != 1):
  ticker   a ticker the fund name spells out next to Long / Short / Inverse / Bull / Bear / 2x
           ("2x Long NVDA", "Daily TSLA Bull 2X", "Corgi ASML 2x")
  holding  a non-cash US stock among its top-10 holdings (TSLL holds NASDAQ:TSLA)
  company  the index field or the fund name names a company that some ETF top-10 list also names
           ("Tesla, Inc.", "NVIDIA", "SpaceX" = "Space Exploration Technologies")
Every candidate is checked against TradingView's US list (one scanner request). A fund is resolved
only when every clue it has agrees on exactly one US-listed stock (or ETF). Two stocks named, clues
that disagree, or a foreign company known only by its name (SK hynix: the fund tracks the Seoul
listing; the US ADR trades on other hours) leave it unresolved, with the reason. Never guessed.

OUT. data/etf/underlyings.json
  {"v", "generated", "n_funds", "n_resolved",
   "u": {fund_tv: {"s": stock_tv, "how": "ticker+holding"}},
   "stocks": {stock_tv: {"n": name, "type": "stock" | "dr" | "fund", "funds": k}},
   "unresolved": {fund_tv: reason}}
Next steps: fetch_etf_bars.py --update --und pulls the stocks' total-return bars into data/etf/und/,
etf_metrics.py computes their returns on the funds' calendar (metrics.json "und"), and
build_etf.py measures decay against them.

  python3 pipeline/etf_underlyings.py            # resolve + write (one scanner request)
  python3 pipeline/etf_underlyings.py --dry-run  # print counts and the unresolved; write nothing
"""
import argparse
import collections
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import etf_common as ec  # noqa: E402
from build_etf import lev_factor  # noqa: E402  -- one leverage rule for the whole tab

V = 1
OUT_JSON = ec.UND_JSON
US_EXCH = {"NASDAQ", "NYSE", "AMEX", "CBOE", "BATS", "ARCA", "NYSEARCA", "OTC"}
OK_TYPES = {"stock", "dr", "fund"}

TICK = r"([A-Z][A-Z0-9]{0,5}(?:\.[A-Z])?)"
TICKER_PATTERNS = [re.compile(p) for p in (
    r"(?i:\b(?:long|short|inverse|bull|bear|ultra|ultrashort|ultrapro))\s+" + TICK + r"(?![\w.-])",
    r"(?<![\w.-])" + TICK + r"\s+(?i:bull|bear)\b",
    r"(?<![\w.-])" + TICK + r"\s+-?\d+(?:\.\d+)?[xX]\b",
)]
GENERIC_TICK = re.compile(r"(?<![\w.-])([A-Z][A-Z0-9]{1,5}(?:\.[A-Z])?)(?![\w.-])")
STOP = {"ETF", "ETFS", "ETN", "ETNS", "USD", "II", "III", "IV", "LONG", "SHORT", "DAILY", "TARGET",
        "BULL", "BEAR", "ULTRA", "INVERSE", "AND", "THE", "OF", "ON", "PLUS", "PRO", "MAX", "TREX",
        "REX", "US", "USA"}
BRAND_NOISE = re.compile(r"(?i)\bT-?REX\b|\bREX\b")
STRUCT = re.compile(r"(?i)\b(?:daily|target|long|short|inverse|bull|bear|ultra(?:short|pro)?|"
                    r"leveraged?|etfs?|etns?|shares|fund|plus|\d+(?:\.\d+)?x)\b|[-+]?\d+(?:\.\d+)?%?")
CASH_RE = re.compile(r"(?i)u\.?s\.? dollar|\bcash\b|money market|\bmoney\b|treasur|\bt-?bills?\b|"
                     r"\bbills?\b|govt|government|collateral|\bswap|futures?\b|repo\b|liquidity")
CO_CUT = re.compile(r"\s+-\s+(?:usd|benchmark|price return|total return|net return)\b.*$", re.I)
CO_DROP = re.compile(r"\b(?:incorporated|inc|corporation|corp|company|co|plc|ltd|limited|n v|nv|s a|"
                     r"sa|ag|se|holdings?|group|class [a-c]|cl [a-c]|sponsored|adr|ads|ordinary|"
                     r"shares?|common|stock|the)\b")
# nicknames a fund name uses for a company whose listed name differs
ALIASES = {"spacex": "space exploration technologies", "google": "alphabet",
           "facebook": "meta platforms", "microstrategy": "strategy"}


def log(msg):
    print(f"[etf_underlyings] {msg}", flush=True)


# --------------------------------------------------------------------------- pure helpers
def norm_company(s):
    """'Micron Technology, Inc. - Benchmark Price Return' -> 'micron technology'."""
    if not s:
        return None
    t = CO_CUT.sub("", str(s)).lower().replace("&", " and ")
    t = re.sub(r"[^a-z0-9 ]+", " ", t)
    t = CO_DROP.sub(" ", t)
    t = " ".join(t.split())
    t = ALIASES.get(t, t)
    return t if len(t) >= 3 else None


def strip_brand(name, brand=None):
    t = name or ""
    if brand:
        t = re.sub(re.escape(brand), " ", t, flags=re.I)
    return BRAND_NOISE.sub(" ", t)


def ticker_tokens(name, brand=None):
    """-> (pattern tickers, generic tickers) the fund name spells out, in order, deduplicated.
    Pattern = next to Long/Short/Inverse/Bull/Bear/Ultra or before '2x' (high precision);
    generic = any other all-caps word (used only when no pattern ticker validates)."""
    t = strip_brand(name, brand)
    pat = []
    for rx in TICKER_PATTERNS:
        for m in rx.finditer(t):
            if m.group(1) not in pat:
                pat.append(m.group(1))
    gen = [g for g in dict.fromkeys(GENERIC_TICK.findall(t)) if g not in STOP and g not in pat]
    return pat, gen


def ticker_variants(tok):
    """BRKB -> [BRKB, BRK.B]: fund names drop the share-class dot."""
    out = [tok]
    if len(tok) >= 4 and "." not in tok and tok[-1] in "AB":
        out.append(tok[:-1] + "." + tok[-1])
    return out


def company_phrases(name, brand=None, tickers=()):
    """Normalised company phrases the fund name leaves once brand, structure words and (second
    variant) the validated tickers are removed: 'T-Rex 2X Inverse NVIDIA Daily Target ETF' -> {'nvidia'}."""
    t = STRUCT.sub(" ", strip_brand(name, brand))
    out = set()
    for drop in (False, True):
        u = t
        if drop:
            for tk in tickers:
                u = re.sub(r"(?<![\w.-])" + re.escape(tk) + r"(?![\w.-])", " ", u)
        p = norm_company(u)
        if p:
            out.add(p)
    return out


def holding_symbols(top, etf_syms=frozenset()):
    """Exchange-qualified non-cash holdings; ETFs in the tab's own universe (collateral funds such
    as money-market ETFs) are left out here and only count when the name names them."""
    out = []
    for h in top or []:
        s, nm = h.get("symbol"), h.get("name") or ""
        if not s or ":" not in s or CASH_RE.search(nm) or s in etf_syms:
            continue
        if s not in out:
            out.append(s)
    return out


def is_us(sym):
    return sym.split(":", 1)[0].upper() in US_EXCH


def decide(clues, info):
    """clues: {"ticker": set, "holding": set, "company": set} of validated US symbols (empty set =
    no clue of that kind); info: symbol -> {"type", "n"}. -> (symbol, how) or (None, reason)."""
    have = {k: set(v) for k, v in clues.items() if v}
    if not have:
        return None, "no clue: the name, the top-10 holdings and the index name do not identify a US-listed stock"
    if len(have.get("ticker", ())) > 1:
        return None, "names two or more stocks: " + ", ".join(sorted(have["ticker"]))
    common = set.intersection(*have.values())
    if len(common) == 1:
        s = next(iter(common))
        if set(have) == {"company"} and (info.get(s) or {}).get("type") == "dr":
            return None, (f"foreign company named only by its name ({(info.get(s) or {}).get('n') or s}): "
                          "the fund tracks its home listing, which trades on other hours")
        return s, "+".join(k for k in ("ticker", "holding", "company") if k in have)
    if not common:
        return None, "clues disagree: " + "; ".join(f"{k} {', '.join(sorted(v))}" for k, v in sorted(have.items()))
    return None, "ambiguous: " + ", ".join(sorted(common))


def pick_listing(rows):
    """Several US rows for one ticker: exchange-listed before OTC, primary first, stock > dr > fund."""
    rank = {"stock": 0, "dr": 1, "fund": 2}
    rows = [r for r in rows if r["type"] in OK_TYPES]
    if not rows:
        return None
    return sorted(rows, key=lambda r: (r["s"].startswith("OTC:"), not r["primary"],
                                       rank.get(r["type"], 9)))[0]


def resolve(funds, lookup, name_map, etf_syms=frozenset()):
    """funds: [{tv, name, brand, idx, top}] (single-stock, lev != 1).
    lookup: ticker -> [{"s", "type", "n", "primary"}] (US scanner rows); name_map: company key ->
    set of exchange-qualified symbols (from every ETF's top 10). Pure: no I/O.
    -> (u {tv: {"s", "how"}}, unresolved {tv: reason}, info {symbol: {"n", "type"}})."""
    by_sym = {}
    for rows in lookup.values():
        for r in rows:
            by_sym[r["s"]] = r
    u, unresolved, info = {}, {}, {}
    for f in funds:
        pat, gen = ticker_tokens(f["name"], f.get("brand"))
        valid = {}
        for tok in pat or []:
            for v in ticker_variants(tok):
                row = pick_listing(lookup.get(v) or [])
                if row:
                    valid[tok] = row["s"]
                    break
        if not valid:                          # generic words count only when no pattern ticker validates
            for tok in gen:
                for v in ticker_variants(tok):
                    row = pick_listing(lookup.get(v) or [])
                    if row and row["type"] in ("stock", "dr"):
                        valid[tok] = row["s"]
                        break
        tick = set(valid.values())
        hold = {s for s in holding_symbols(f.get("top"), etf_syms - tick) if s in by_sym and is_us(s)}
        if tick and hold - tick:               # a named ticker decides between several holdings
            hold = hold & tick or hold
        comp = set()
        for p in company_phrases(f["name"], f.get("brand"), list(valid)) | {norm_company(f.get("idx"))}:
            for s in name_map.get(p) or ():
                if s in by_sym and is_us(s):
                    comp.add(s)
        sym, how = decide({"ticker": tick, "holding": hold, "company": comp},
                          {s: {"type": by_sym[s]["type"], "n": by_sym[s]["n"]} for s in tick | hold | comp})
        if sym:
            u[f["tv"]] = {"s": sym, "how": how}
            info[sym] = {"n": by_sym[sym]["n"], "type": by_sym[sym]["type"]}
        else:
            unresolved[f["tv"]] = how
    return u, unresolved, info


# --------------------------------------------------------------------------- I/O
def load_funds():
    """Single-stock funds with a leverage factor other than 1, classified exactly as build_etf does."""
    scan = ec.read_json(ec.SCAN_JSON, {}) or {}
    rows = scan.get("rows") or {}
    maps = (ec.read_json(ec.LABELS_JSON, {}) or {}).get("maps") or {}
    funds, name_map, profiles = [], collections.defaultdict(set), {}
    if ec.PROFILE_FILES.exists():
        for p in ec.PROFILE_FILES.glob("*.json"):
            d = ec.read_json(p)
            if isinstance(d, dict) and d.get("tv"):
                profiles[d["tv"]] = d
                for h in d.get("top_holdings") or []:
                    s = h.get("symbol")
                    k = norm_company(h.get("name"))
                    if s and ":" in s and k:
                        name_map[k].add(s)
    for tv, r in rows.items():
        prof = profiles.get(tv) or {}
        lev = lev_factor(r)
        if lev == 1:
            continue
        name = r.get("description") or prof.get("instrument_name") or ec.plain(tv)
        idx = prof.get("index_tracked")
        tax = ec.classify(name=name, labels=ec.labels_for(r, prof, maps), index=idx, lev=lev,
                          issuer=r.get("issuer") or prof.get("issuer"))
        if not tax.get("single"):
            continue
        funds.append({"tv": tv, "name": name, "brand": r.get("brand") or prof.get("brand"),
                      "idx": idx, "top": prof.get("top_holdings") or [], "lev": lev})
    return funds, dict(name_map), set(rows), scan.get("as_of")


def scanner_lookup(tickers, chunk=400):
    """One scanner request per 400 tickers: US rows that exist, with type and name."""
    out = collections.defaultdict(list)
    tickers = sorted(set(tickers))
    for i in range(0, len(tickers), chunk):
        part = tickers[i:i + chunk]
        body = {"columns": ["name", "description", "type", "is_primary"],
                "filter": [{"left": "name", "operation": "in_range", "right": part}],
                "markets": ["america"], "range": [0, 4 * len(part) + 50]}
        p = ec.scanner_post(body, log=log)
        for d in p.get("data") or []:
            nm, desc, typ, prim = d["d"]
            out[nm].append({"s": d["s"], "n": desc, "type": typ, "primary": bool(prim)})
        if i + chunk < len(tickers):
            time.sleep(1.0)
    return dict(out)


def candidate_tickers(funds, name_map, etf_syms):
    want = set()
    for f in funds:
        pat, gen = ticker_tokens(f["name"], f.get("brand"))
        for tok in pat + gen:
            want.update(ticker_variants(tok))
        for s in holding_symbols(f.get("top"), frozenset()):
            want.add(ec.plain(s))
        for p in company_phrases(f["name"], f.get("brand"), pat + gen) | {norm_company(f.get("idx"))}:
            for s in name_map.get(p) or ():
                want.add(ec.plain(s))
    return want


def run(dry=False):
    t0 = time.time()
    funds, name_map, etf_syms, as_of = load_funds()
    want = candidate_tickers(funds, name_map, etf_syms)
    log(f"{len(funds)} single-stock leveraged/inverse funds; {len(want)} candidate tickers to check")
    lookup = scanner_lookup(want)
    u, unresolved, info = resolve(funds, lookup, name_map, frozenset(etf_syms))
    cnt = collections.Counter(v["s"] for v in u.values())
    stocks = {s: {"n": info[s]["n"], "type": info[s]["type"], "funds": cnt[s]}
              for s in sorted(info, key=lambda k: (-cnt[k], k))}
    hows = collections.Counter(v["how"] for v in u.values())
    log(f"resolved {len(u)} of {len(funds)} funds onto {len(stocks)} underlyings "
        f"({sum(1 for v in stocks.values() if v['type'] != 'fund')} stocks/ADRs, "
        f"{sum(1 for v in stocks.values() if v['type'] == 'fund')} ETFs); by clue: {dict(hows)}")
    why = collections.Counter(r.split(":")[0] for r in unresolved.values())
    log(f"unresolved {len(unresolved)}: {dict(why)}")
    out = {"v": V, "generated": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "scan_as_of": as_of,
           "n_funds": len(funds), "n_resolved": len(u), "u": dict(sorted(u.items())),
           "stocks": stocks, "unresolved": dict(sorted(unresolved.items()))}
    if dry:
        for tv, r in sorted(unresolved.items())[:80]:
            log(f"  - {tv}: {r}")
    else:
        ec.write_json_atomic(OUT_JSON, out, indent=1, compact=False)
        log(f"wrote {OUT_JSON.relative_to(ec.ROOT)} in {time.time() - t0:.1f}s")
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    run(dry=a.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
