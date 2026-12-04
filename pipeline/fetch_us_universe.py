"""Full US-listed equity universe from TradingView's scanner API.

Why this exists (2026-08-02): the US slice of data/universe.csv was only the
S&P 500 + Nasdaq 100 + Dow 30 plus the owner's watchlists -- 614 names. That is
an index universe, not a market. The Sector Rotation tab is supposed to answer
"where is the money going in THIS market", and it cannot do that off 614 names:
every US-listed company outside the S&P was invisible, so Rocket Lab (RKLB,
$39bn), AST SpaceMobile, IonQ, CoreWeave and ~2,500 others never appeared, and
every foreign major that trades in New York as an ADR -- HSBC, TSM, ASML, ARM,
SONY, BABA, SAP, NVO -- was missing entirely (HSBC only existed as its Hong
Kong line, 0005.HK, so it landed in the Hong Kong section instead of the US one).

This pulls the whole US tape in three scanner calls (TradingView-only, per the
never-Yahoo data rule):

  1. type=stock, is_primary        -> primary listings (common stock)
  2. type=dr                       -> depositary receipts (ADRs) of foreign issuers
  3. type=stock, NOT is_primary,
     country != United States      -> foreign companies with a genuine (non-ADR)
                                      New York line, e.g. Ferrovial (NASDAQ:FER,
                                      primary in Amsterdam) and Thomson Reuters
                                      (NASDAQ:TRI, primary in Toronto)

Call 3 is narrow on purpose. `is_primary=False` also catches every secondary share
class and preferred of US companies whose main line call 1 already has -- GOOGM,
GOOGN, BRK.B, JPM/PM, BAC/PB and ~390 others -- which would double-count real
companies in the sector medians. Two rules cut them out without any fuzzy
name-matching: preferreds always carry "/" in the TV symbol, and a genuine
foreign secondary listing is by definition not US-domiciled.

Both are capped at MIN_MCAP and restricted to real exchanges (NASDAQ / NYSE /
AMEX / CBOE). OTC is deliberately excluded: 1,076 of the 1,347 ADRs are unsponsored
pink-sheet lines with no usable bar data, and the store cannot maintain them.
That exclusion costs less than it sounds -- SK hynix, for instance, comes in on
its sponsored NASDAQ ADR (SKHY), not the OTC line HXSCL -- while its Korean
listing 000660.KS stays tracked in the Korea section, so the company shows up
once per market. SpaceX comes in too, as NASDAQ:SPCX (listed 2026-06-12, ~$1.44tn,
the largest name on the US tape); it and SKHY are why engine_rotation.MIN_BARS
had to drop from 64 sessions to 15 -- both are too new to clear a 3-month floor.

Outputs (all additive -- nothing is ever deleted):
  data/universe.csv          new rows appended; EXISTING rows are left untouched
                             (their GICS sector/industry came from a cleaner
                             source and must not be overwritten by TV taxonomy)
  data/asia_indices.json     + "US_Listed" and "US_ADR" membership lists, so the
                             frontend market picker can filter to them
  data/tv_symbol_map.json    pre-seeded with the exact TV ticker for every new
                             name, so fetch_today_tv never has to probe for them
  data/us_scan.json          raw scan cache (the history seeder reads it)

Run order: after fetch_indices.py (which rewrites asia_indices.json from its own
job list and would otherwise drop the two US keys), before seed_history.py.
"""
import argparse
import csv
import datetime as dt
import json
import random
import ssl
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config

try:
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    CTX = ssl.create_default_context()

SCAN_URL = "https://scanner.tradingview.com/america/scan"
UA = "Mozilla/5.0"
COLS = ["name", "description", "market_cap_basic", "close",
        "average_volume_10d_calc", "sector", "industry", "type", "exchange",
        "earnings_release_next_date", "country"]

MIN_MCAP = 300e6            # below this a US listing is a genuine microcap
OK_EXCHANGES = {"NASDAQ", "NYSE", "AMEX", "CBOE"}
SCAN_CACHE = config.DATA_DIR / "us_scan.json"
INDICES_JSON = config.DATA_DIR / "asia_indices.json"
TV_MAP_JSON = config.DATA_DIR / "tv_symbol_map.json"

# TradingView industry -> GICS-11, the taxonomy the rest of the dashboard speaks.
# Mapping by INDUSTRY, not by TV's coarse `sector`, because TV's sectors cut
# across GICS in ways that would wreck the rotation read: "Electronic Technology"
# holds both Semiconductors (GICS Information Technology) and Aerospace & Defense
# (GICS Industrials), and TV's "Finance" holds REITs (GICS Real Estate). Same
# reasoning as engine_rotation.INDIA_BY_INDUSTRY.
INDUSTRY_GICS = {
    # --- Commercial Services
    "Advertising/Marketing Services": "Communication Services",
    "Commercial Printing/Forms": "Industrials",
    "Financial Publishing/Services": "Financials",   # Moody's / S&P Global
    "Miscellaneous Commercial Services": "Industrials",
    "Personnel Services": "Industrials",
    # --- Communications
    "Major Telecommunications": "Communication Services",
    "Specialty Telecommunications": "Communication Services",
    "Wireless Telecommunications": "Communication Services",
    # --- Consumer Durables
    "Automotive Aftermarket": "Consumer Discretionary",
    "Electronics/Appliances": "Consumer Discretionary",
    "Home Furnishings": "Consumer Discretionary",
    "Homebuilding": "Consumer Discretionary",
    "Motor Vehicles": "Consumer Discretionary",
    "Other Consumer Specialties": "Consumer Discretionary",
    "Recreational Products": "Consumer Discretionary",
    "Tools & Hardware": "Industrials",               # Stanley Black & Decker
    # --- Consumer Non-Durables
    "Apparel/Footwear": "Consumer Discretionary",
    "Beverages: Alcoholic": "Consumer Staples",
    "Beverages: Non-Alcoholic": "Consumer Staples",
    "Consumer Sundries": "Consumer Staples",
    "Food: Major Diversified": "Consumer Staples",
    "Food: Meat/Fish/Dairy": "Consumer Staples",
    "Food: Specialty/Candy": "Consumer Staples",
    "Household/Personal Care": "Consumer Staples",
    "Tobacco": "Consumer Staples",
    # --- Consumer Services
    "Broadcasting": "Communication Services",
    "Cable/Satellite TV": "Communication Services",
    "Casinos/Gaming": "Consumer Discretionary",
    "Hotels/Resorts/Cruise lines": "Consumer Discretionary",
    "Media Conglomerates": "Communication Services",
    "Movies/Entertainment": "Communication Services",
    "Other Consumer Services": "Consumer Discretionary",
    "Publishing: Books/Magazines": "Communication Services",
    "Publishing: Newspapers": "Communication Services",
    "Restaurants": "Consumer Discretionary",
    # --- Distribution Services
    "Electronics Distributors": "Information Technology",   # Arrow / Avnet
    "Food Distributors": "Consumer Staples",                # Sysco
    "Medical Distributors": "Health Care",                  # McKesson
    "Wholesale Distributors": "Industrials",                # Fastenal / WESCO
    # --- Electronic Technology
    "Aerospace & Defense": "Industrials",                   # RKLB, LUNR, BA, LMT
    "Computer Communications": "Information Technology",
    "Computer Peripherals": "Information Technology",
    "Computer Processing Hardware": "Information Technology",
    "Electronic Components": "Information Technology",
    "Electronic Equipment/Instruments": "Information Technology",
    "Electronic Production Equipment": "Information Technology",
    "Semiconductors": "Information Technology",
    "Telecommunications Equipment": "Information Technology",
    # --- Energy Minerals
    "Coal": "Energy", "Integrated Oil": "Energy",
    "Oil & Gas Production": "Energy", "Oil Refining/Marketing": "Energy",
    # --- Finance (REITs and developers break out to Real Estate under GICS)
    "Finance/Rental/Leasing": "Financials",
    "Financial Conglomerates": "Financials",
    "Insurance Brokers/Services": "Financials",
    "Investment Banks/Brokers": "Financials",
    "Investment Managers": "Financials",
    "Life/Health Insurance": "Financials",
    "Major Banks": "Financials",
    "Multi-Line Insurance": "Financials",
    "Property/Casualty Insurance": "Financials",
    "Real Estate Development": "Real Estate",
    "Real Estate Investment Trusts": "Real Estate",
    "Regional Banks": "Financials",
    "Savings Banks": "Financials",
    "Specialty Insurance": "Financials",
    # --- Health Services / Health Technology
    "Hospital/Nursing Management": "Health Care",
    "Managed Health Care": "Health Care",
    "Medical/Nursing Services": "Health Care",
    "Services to the Health Industry": "Health Care",
    "Biotechnology": "Health Care", "Medical Specialties": "Health Care",
    "Pharmaceuticals: Generic": "Health Care",
    "Pharmaceuticals: Major": "Health Care",
    "Pharmaceuticals: Other": "Health Care",
    # --- Industrial Services (the oil-services half is GICS Energy)
    "Contract Drilling": "Energy",
    "Engineering & Construction": "Industrials",
    "Environmental Services": "Industrials",
    "Oil & Gas Pipelines": "Energy",
    "Oilfield Services/Equipment": "Energy",
    # --- Non-Energy Minerals
    "Aluminum": "Materials", "Construction Materials": "Materials",
    "Forest Products": "Materials", "Other Metals/Minerals": "Materials",
    "Precious Metals": "Materials", "Steel": "Materials",
    # --- Process Industries
    "Agricultural Commodities/Milling": "Consumer Staples",   # ADM / Bunge
    "Chemicals: Agricultural": "Materials",
    "Chemicals: Major Diversified": "Materials",
    "Chemicals: Specialty": "Materials",
    "Containers/Packaging": "Materials",
    "Industrial Specialties": "Materials",
    "Pulp & Paper": "Materials",
    "Textiles": "Consumer Discretionary",
    # --- Producer Manufacturing
    "Auto Parts: OEM": "Consumer Discretionary",
    "Building Products": "Industrials", "Electrical Products": "Industrials",
    "Industrial Conglomerates": "Industrials",
    "Industrial Machinery": "Industrials", "Metal Fabrication": "Industrials",
    "Miscellaneous Manufacturing": "Industrials",
    "Office Equipment/Supplies": "Industrials",
    "Trucks/Construction/Farm Machinery": "Industrials",
    # --- Retail Trade (staples retailers are Consumer Staples under GICS)
    "Apparel/Footwear Retail": "Consumer Discretionary",
    "Department Stores": "Consumer Discretionary",
    "Discount Stores": "Consumer Staples",          # WMT / COST / TGT
    "Drugstore Chains": "Consumer Staples",
    "Electronics/Appliance Stores": "Consumer Discretionary",
    "Food Retail": "Consumer Staples",
    "Home Improvement Chains": "Consumer Discretionary",
    "Internet Retail": "Consumer Discretionary",
    "Specialty Stores": "Consumer Discretionary",
    # --- Technology Services
    "Data Processing Services": "Information Technology",
    "Information Technology Services": "Information Technology",
    "Internet Software/Services": "Information Technology",
    "Packaged Software": "Information Technology",
    # --- Transportation
    "Air Freight/Couriers": "Industrials", "Airlines": "Industrials",
    "Marine Shipping": "Industrials", "Other Transportation": "Industrials",
    "Railroads": "Industrials", "Trucking": "Industrials",
    # --- Utilities
    "Alternative Power Generation": "Utilities",
    "Electric Utilities": "Utilities", "Gas Distributors": "Utilities",
    "Water Utilities": "Utilities",
    # --- TV's catch-all. Only two US names land here (Limbach, mechanical
    # construction services; Pangaea Logistics, shipping) and both are plainly
    # Industrials -- better there than alone in an "Other" sector band.
    "Miscellaneous": "Industrials",
    # --- appears only outside the US (added with the Asia pass, 2026-08-02)
    "Catalog/Specialty Distribution": "Consumer Discretionary",
}

# not operating companies -- closed-end funds, BDCs, unit trusts and sovereign
# entities that TV files under type=stock. They would pollute the Financials /
# Real Estate sector medians. Shared with fetch_intl_universe.py.
SKIP_INDUSTRIES = {"Investment Trusts/Mutual Funds", "General Government"}

# --- THROTTLE GUARD -------------------------------------------------------
# TradingView rate-limits anonymous callers by returning HTTP 200 with an EMPTY
# data array — never an error status. Reproduced 2026-08-21: ~12 rapid calls and
# every subsequent scan came back with 0 rows for several minutes, then
# recovered on its own. The retry loop below only ever caught EXCEPTIONS, so a
# throttled reply counted as a successful scan of an empty market and sailed
# straight through to the writers. This file rewrites us_scan.json, patches
# universe.csv, asia_indices.json and tv_symbol_map.json — the joins every other
# engine depends on — so a silent empty scan does not blank one tab, it
# de-sectors the whole pipeline. Two guards, same design as
# fetch_us_fundamentals: a floor inside the retry loop so a short reply is
# RETRIED, and a comparison against the file already on disk so a degraded run
# cannot overwrite a good one.
MIN_ROWS_STOCK = 2000       # US primary listings over $300M; live tape ~3.5k
MIN_ROWS_ADR = 100          # ADRs are a smaller pool but never near zero
MIN_KEEP_FRAC = 0.5         # abort if the universe halves against the last run



def scan(filters, rng=(0, 8000), min_rows=0):
    body = json.dumps({
        "columns": COLS, "filter": filters, "range": list(rng),
        "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
        "markets": ["america"]}).encode()
    req = urllib.request.Request(SCAN_URL, data=body, headers={
        "Content-Type": "application/json", "User-Agent": UA})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
                payload = json.load(r)
            n = len(payload.get("data", []))
            if n < min_rows:
                raise RuntimeError(f"only {n} rows (expected >{min_rows}) — "
                                   "TradingView is throttling this caller")
            break
        except Exception as e:                       # noqa: BLE001 transport + throttle
            if attempt == 3:
                raise
            wait = 15 * (attempt + 1)                # a throttle outlasts 3s
            wait *= 1 + random.random() * 0.3         # jitter (2026-09-04) so a shared
                                                       # DNS/throttle blip doesn't retry in lockstep
            print(f"  scanner {type(e).__name__} ({e}) — retry {attempt + 2}/4 in {wait:.1f}s")
            time.sleep(wait)
    return [dict(zip(COLS, d["d"]), tv=d["s"]) for d in payload.get("data", [])]


def clean(rows, kind, min_mcap, foreign_only=False):
    """scanner rows -> [{symbol, name, sector, industry, earnings_date, tv, ...}]."""
    out, dropped = {}, {"exchange": 0, "mcap": 0, "industry": 0, "unmapped": 0,
                        "pref": 0, "domestic": 0}
    for r in rows:
        if r.get("exchange") not in OK_EXCHANGES:
            dropped["exchange"] += 1
            continue
        # TV writes preferred shares as BASE/Px (JPM/PM, BAC/PB) -- not companies
        if "/" in str(r.get("name") or ""):
            dropped["pref"] += 1
            continue
        # secondary-listing pass only: a US-domiciled non-primary line is another
        # share class of a company the primary pass already has (GOOGM, BRK.B)
        if foreign_only and (r.get("country") or "") == "United States":
            dropped["domestic"] += 1
            continue
        if (r.get("market_cap_basic") or 0) < min_mcap:
            dropped["mcap"] += 1
            continue
        ind = (r.get("industry") or "").strip()
        if ind in SKIP_INDUSTRIES:
            dropped["industry"] += 1
            continue
        gics = INDUSTRY_GICS.get(ind)
        if not gics:
            # a TV industry we have never seen -- park it in Other rather than
            # guess, and print it so the map can be extended next run
            dropped["unmapped"] += 1
            gics = "Other"
        # store convention: dots become dashes (BRK.B -> BRK-B), matching the
        # rest of universe.csv and the parquet keys
        sym = str(r.get("name") or "").upper().replace(".", "-")
        if not sym:
            continue
        e = r.get("earnings_release_next_date")
        earn = (dt.datetime.fromtimestamp(e, dt.UTC).date().isoformat()
                if isinstance(e, (int, float)) and e > 0 else "")
        out[sym] = {"symbol": sym,
                    "name": (r.get("description") or sym).strip(),
                    "sector": gics, "industry": ind or "", "earnings_date": earn,
                    "tv": r["tv"], "kind": kind,
                    "mcap": r.get("market_cap_basic"),
                    "country": r.get("country") or "",
                    "adv_val": (r.get("close") or 0) * (r.get("average_volume_10d_calc") or 0)}
    print(f"  {kind}: kept {len(out)} of {len(rows)}  "
          f"(dropped: {dropped['exchange']} off-exchange, {dropped['mcap']} sub-cap, "
          f"{dropped['pref']} preferred, {dropped['domestic']} domestic share-class, "
          f"{dropped['industry']} funds, {dropped['unmapped']} unmapped-industry)")
    return out


def merge_universe(rows):
    """Append the new names to universe.csv. Existing rows are never rewritten."""
    with open(config.UNIVERSE_CSV, newline="") as f:
        existing = list(csv.DictReader(f))
    fields = list(existing[0].keys())
    # self-heal: a preferred share is never a company, and an earlier run of this
    # script (before the "/" rule) let two of them in. Dropping them here means a
    # tightened rule cleans up after itself instead of leaving rows behind forever.
    pruned = [r["symbol"] for r in existing if "/" in r["symbol"]]
    if pruned:
        existing = [r for r in existing if "/" not in r["symbol"]]
        print(f"  pruned {len(pruned)} preferred-share rows: {pruned}")
    have = {r["symbol"] for r in existing}
    added = []
    for sym, r in sorted(rows.items()):
        if sym in have:
            continue
        added.append({"symbol": sym, "name": r["name"], "sector": r["sector"],
                      "industry": r["industry"], "earnings_date": r["earnings_date"],
                      "lists": "", "region": "US"})
    if added or pruned:
        with open(config.UNIVERSE_CSV, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(existing + added)
    print(f"universe.csv: {len(existing) + len(pruned)} -> {len(existing) + len(added)} "
          f"rows (+{len(added)} new US names, -{len(pruned)} pruned)")
    return [r["symbol"] for r in added]


def patch_indices(rows):
    """Add US_Listed / US_ADR membership so the frontend picker offers them."""
    idx = json.loads(INDICES_JSON.read_text()) if INDICES_JSON.exists() else {}
    idx["US_Listed"] = sorted(rows)
    idx["US_ADR"] = sorted(s for s, r in rows.items() if r["kind"] == "adr")
    INDICES_JSON.write_text(json.dumps(idx, indent=1))
    print(f"asia_indices.json: US_Listed={len(idx['US_Listed'])} "
          f"US_ADR={len(idx['US_ADR'])}")


def patch_tv_map(rows):
    """Seed the exact TV ticker for every name so fetch_today_tv never probes.

    Writes INTO the cache's `map` key, not the top level. tv_map.py stores this
    file as {"map": {...}, "unresolved": [...]} and reads only `map`; writing the
    tickers as siblings of `map` (what this did until 2026-08-23) meant the
    resolver never saw them, re-probed every one against the scanner, and then
    rewrote the file in its own shape — deleting the seeded entries outright.
    Caught while adding Singapore. Legacy flat files are migrated on first write.
    """
    raw = json.loads(TV_MAP_JSON.read_text()) if TV_MAP_JSON.exists() else {}
    if "map" not in raw:                     # legacy flat file -> canonical shape
        raw = {"map": {k: v for k, v in raw.items() if k != "unresolved"},
               "unresolved": raw.get("unresolved", [])}
    m, unresolved = raw["map"], set(raw.get("unresolved") or [])
    n = 0
    for sym, r in rows.items():
        if m.get(sym) != r["tv"]:
            m[sym] = r["tv"]
            n += 1
        unresolved.discard(sym)              # a seeded ticker is resolved by definition
    TV_MAP_JSON.write_text(json.dumps(
        {"map": m, "unresolved": sorted(unresolved)}, indent=1, sort_keys=True))
    print(f"tv_symbol_map.json: {n} tickers written ({len(m)} total)")


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--min-mcap", type=float, default=MIN_MCAP,
                    help="market-cap floor in USD (default 300e6)")
    ap.add_argument("--dry-run", action="store_true",
                    help="scan and report, write nothing")
    a = ap.parse_args()
    t0 = time.time()

    print("scanning US primary listings…")
    stocks = clean(scan([
        {"left": "type", "operation": "equal", "right": "stock"},
        {"left": "is_primary", "operation": "equal", "right": True},
        {"left": "market_cap_basic", "operation": "egreater", "right": a.min_mcap},
    ], min_rows=MIN_ROWS_STOCK), "stock", a.min_mcap)

    print("scanning US depositary receipts (ADRs)…")
    adrs = clean(scan([
        {"left": "type", "operation": "equal", "right": "dr"},
        {"left": "market_cap_basic", "operation": "egreater", "right": a.min_mcap},
    ], min_rows=MIN_ROWS_ADR), "adr", a.min_mcap)

    print("scanning foreign secondary listings (non-ADR New York lines)…")
    secondary = clean(scan([
        {"left": "type", "operation": "equal", "right": "stock"},
        {"left": "is_primary", "operation": "equal", "right": False},
        {"left": "market_cap_basic", "operation": "egreater", "right": a.min_mcap},
    ]), "secondary", a.min_mcap, foreign_only=True)

    rows = dict(stocks)
    n_adr = n_sec = 0
    for src, tag in ((adrs, "adr"), (secondary, "secondary")):
        for k, v in src.items():
            if k in rows:
                continue
            rows[k] = v
            n_adr += tag == "adr"
            n_sec += tag == "secondary"
    print(f"US-listed universe: {len(rows)} names "
          f"({len(stocks)} primary + {n_adr} ADR + {n_sec} foreign secondary)")

    if a.dry_run:
        print("dry run — nothing written")
        return
    # Nothing below this line is reversible: merge_universe, patch_indices and
    # patch_tv_map all rewrite files other engines read. Check against the last
    # good scan BEFORE any of them run.
    if SCAN_CACHE.exists():
        try:
            prev = len(json.loads(SCAN_CACHE.read_text()))
        except Exception:                            # noqa: BLE001 unreadable = no baseline
            prev = 0
        if prev and len(rows) < prev * MIN_KEEP_FRAC:
            raise SystemExit(
                f"ABORT: {len(rows)} names is under {MIN_KEEP_FRAC:.0%} of the {prev} "
                f"in {SCAN_CACHE.name} — refusing to overwrite the universe and its "
                "downstream joins with a degraded scan. Re-run once TradingView "
                "stops throttling.")
    SCAN_CACHE.write_text(json.dumps(rows, indent=1, sort_keys=True))
    added = merge_universe(rows)
    patch_indices(rows)
    patch_tv_map(rows)
    if added:
        print(f"NEXT: seed price history for the {len(added)} new names — "
              f"python3 pipeline/seed_history.py")
    print(f"runtime {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
