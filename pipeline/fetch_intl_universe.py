"""Full listed equity universe for Japan, Korea, Hong Kong, Taiwan, Canada and Singapore.

The non-US sibling of fetch_us_universe.py, and the same argument: those markets
were tracked only through their headline index -- Nikkei 225 (223 names), KOSPI
200 (205), Hang Seng (87), Taiwan 50 (51) -- so Sector Rotation's sector medians,
breadth and adv/dec for them were index statistics wearing a market label, and any
company outside the index was invisible on every tab. Canada was worse still: it
had TWO names in the whole universe, both watchlist stragglers, and was excluded
from the rotation read entirely (engine_rotation.TRADEABLE_REGIONS) because you
cannot rank sectors off two companies.

One scanner call per market (TradingView-only, per the never-Yahoo rule), capped
at MIN_MCAP_USD. The cap floor is the reason this is not just a loop: TradingView
reports `market_cap_basic` in the LISTING currency, so a naive shared "300e6"
floor would mean $2M in Tokyo, $210k in Seoul and $38M in Hong Kong. The floor is
converted per market through common.usd_divisor(), the same latest-FX path the
$10M/day liquidity gate uses, so all five markets are cut at the same real size.

Per-market filtering rules differ, and the differences are NOT incidental:

  Japan   exchange must be TSE. Nagoya/Fukuoka/Sapporo carry duplicate listings of
          companies already on TSE (TSE:8306 and NAG:8306 are the same bank), and
          keeping both would double-count them in every sector median.
  Korea   is_primary required. Korea's non-primary lines are PREFERRED shares
          (KRX:005935 Samsung pfd, KRX:005387 Hyundai pfd), and TV reports them
          with the PARENT's market cap, so they would sail past the cap floor and
          duplicate their own common line near the top of the leaderboard.
  HK      is_primary must NOT be required -- this is the trap. Hong Kong's
          non-primary lines are the H-shares of mainland companies plus HSBC,
          i.e. HKEX:5 (HSBC), 1398 (ICBC), 9988 (Alibaba), 3750 (CATL), 939, 3988.
          Filtering on is_primary would drop most of the Hang Seng. Duplicates are
          excluded on currency instead: the RMB dual-counter lines (HKEX:80700 vs
          HKEX:700) quote in CNY, so currency == HKD keeps exactly one counter.
  Taiwan  is_primary required (only 2 rows fail it). TWSE -> .TW, TPEX -> .TWO,
          taken from the exchange field, so the suffix is exact.
  Singapore is_primary required, and that ONE rule does BOTH jobs. SGX carries dual
          COUNTERS of the same issuer (Z74/Z77 Singtel, NS8U/P7VU HPH Trust, and
          the Stoneweg and IREIT pairs) AND secondary lines of companies primary
          somewhere else (IHH in KL, NIO / AvePoint / Ambiq in New York, Top Glove
          and Emperador in KL / Manila). is_primary drops all 21 of them and leaves
          ZERO duplicate company names -- verified on the live tape 2026-08-23.
          currency must NOT be filtered, and this is the trap that mirrors Hong
          Kong's: SGX's non-SGD lines are genuine primaries, not duplicate
          counters. Jardine Matheson, Hongkong Land and DFI Retail quote in USD
          (~USD 50B between them), and five S-REITs holding US/UK/EU assets --
          Prime US, KORE US, Digital Core, NTT DC, United Hampshire, IREIT --
          quote in USD, GBP or EUR because their rents do. A currency == SGD rule
          would delete all of them.
          The cap floor is USD 150M here, not the USD 300M every other market
          uses, because SGX is small in absolute terms: 538 listed stocks, 167
          above USD 300M. At 300M only 7 of 11 GICS buckets clear
          fetch_us_fundamentals.MIN_SECTOR_N and a third of the market is
          S-REITs. 150M gives 198 names. Rationale and the measured numbers are
          in SINGAPORE_MARKET_PLAN.md.
  Canada  behaves like Hong Kong, NOT like Korea: is_primary would drop Shopify,
          both Brookfields, Restaurant Brands, Teck, Bombardier and Rogers, whose
          US line or A-class TV treats as primary. Two other cuts instead --
          exchange must be TSX/TSXV (NEO re-lists 631 TSX names almost 1:1, and
          CSE adds 5 microcaps), and preferreds are excluded on the `.PR.` /
          `.PF.` infix Canada uses instead of the US "/" (RY.PR.S, TD.PF.I).
          currency == CAD drops 18 USD-quoted duplicate lines. 466 names, no
          duplicate codes.

Taxonomy caveat that applies to every market: TV's "Miscellaneous Commercial
Services" is a true catch-all -- it holds Cintas, Rollins and Booz Allen
(Industrials, where INDUSTRY_GICS sends the bucket) alongside Shopify, PayPal,
Block, Fiserv and Wise (fintech) and Medpace, ICON and Charles River (CROs). ~92
US names plus Shopify's Canadian line sit in Industrials as a result. Splitting it
would mean per-ticker overrides, which is exactly the thing that rots -- so the
bucket stays whole and the imprecision is documented instead.

Symbols with a class/series suffix keep the store's dash form, because tv_map
resolves .TO with `TSX:{code.replace('-', '.')}` -- so TSX:TECK.B is stored as
TECK-B.TO and TSX:BIP.UN as BIP-UN.TO.

Known cosmetic limitation, Korea only: TradingView does not expose a KOSPI vs
KOSDAQ sub-market anywhere in the scanner (submarket is blank, listed_exchange is
null, exchange is "KRX" for both), so a newly added KOSDAQ name is written with
the .KS suffix. Nothing downstream cares -- tv_map maps BOTH .KS and .KQ to
KRX:<code>, common._VAL_CCY maps both to KRW, and every region_of() maps both to
Korea; make_watchlists already treats the two as interchangeable. Codes already in
the store keep whatever suffix they have, so no duplicate row can be created.

Outputs, all additive (nothing is ever deleted):
  data/universe.csv        new rows appended; EXISTING rows are left untouched
  data/asia_indices.json   + JP_/KR_/HK_/TW_/CA_Listed membership lists
  data/tv_symbol_map.json  exact TV ticker per name, so fetch_today_tv never probes
  data/asia_scan.json      raw scan cache (seed_history.py reads it). The file keeps
                           its original name now that Canada is in here too — it is
                           referenced by seed_history.SCAN_CACHES.

Run order: after fetch_indices.py (which rewrites asia_indices.json from its own
job list and would drop the five keys), before seed_history.py.
"""
import argparse
import csv
import datetime as dt
import json
import ssl
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common
from fetch_us_universe import INDUSTRY_GICS, SKIP_INDUSTRIES

try:
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    CTX = ssl.create_default_context()

UA = "Mozilla/5.0"
COLS = ["name", "description", "market_cap_basic", "close",
        "average_volume_10d_calc", "sector", "industry", "type", "exchange",
        "is_primary", "currency", "earnings_release_next_date"]

MIN_MCAP_USD = 300e6            # same real-size floor as the US pass
SCAN_CACHE = config.DATA_DIR / "asia_scan.json"
INDICES_JSON = config.DATA_DIR / "asia_indices.json"
TV_MAP_JSON = config.DATA_DIR / "tv_symbol_map.json"

# region -> scanner market, exchange->suffix map, extra rules. See module docstring
# for why primary_only and ccy differ per market; they are load-bearing.
MARKETS = {
    "Japan":     {"scan": "japan",     "list_key": "JP_Listed",
                  "suffix": {"TSE": ".T"}, "primary_only": False, "ccy": None},
    "Korea":     {"scan": "korea",     "list_key": "KR_Listed",
                  "suffix": {"KRX": ".KS"}, "primary_only": True, "ccy": None},
    "Hong Kong": {"scan": "hongkong",  "list_key": "HK_Listed",
                  "suffix": {"HKEX": ".HK"}, "primary_only": False, "ccy": "HKD"},
    "Taiwan":    {"scan": "taiwan",    "list_key": "TW_Listed",
                  "suffix": {"TWSE": ".TW", "TPEX": ".TWO"},
                  "primary_only": True, "ccy": None},
    "Canada":    {"scan": "canada",    "list_key": "CA_Listed",
                  "suffix": {"TSX": ".TO", "TSXV": ".V"},
                  "primary_only": False, "ccy": "CAD"},
    "Singapore": {"scan": "singapore", "list_key": "SG_Listed",
                  "suffix": {"SGX": ".SI"}, "primary_only": True, "ccy": None,
                  "min_mcap_usd": 150e6},
    # --- India, added 2026-09-01 --------------------------------------------
    # India was the ONE market in the store whose universe was never scanned.
    # It came in through fetch_indices as Nifty 50 + Next 50 + Midcap 150 +
    # Smallcap 250 — the Nifty 500 and nothing else — so the India tab was an
    # INDEX, not a market, and every other market on the tape was a cap floor.
    # The cost was 568 companies above the same USD 300M floor that the other
    # nineteen markets are cut at, 96 of them trading over USD 5M/day, and the
    # miss was structural rather than stale: NSE index membership is reset
    # semi-annually on a trailing average, so a company that re-rates between
    # reviews is invisible here until the next reconstitution catches up.
    # Sansera Engineering is the worked example — USD 2.6bn, 331st by market
    # cap on the NSE, above the smallest Midcap-150 member, and in none of the
    # four index sets.
    # The filters are unusually simple because the tape is: all 1,075 NSE rows
    # above the floor are is_primary and quote INR, and there is not one
    # non-primary line among them, so primary_only and ccy are belt-and-braces
    # rather than load-bearing. The exchange filter IS load-bearing — BSE
    # re-lists NSE names close to 1:1 (BSE:SANSERA carries the same cap).
    "India":     {"scan": "india", "list_key": "IN_Listed",
                  "suffix": {"NSE": ".NS"}, "primary_only": True, "ccy": "INR"},
    # --- Europe, added 2026-08-30 (see markets.py for why these four) --------
    # primary_only is True for all four and it is load-bearing: without it
    # Germany returns 6,000 rows of GETTEX/LS/LSX/FWB/SWB/DUS re-listings for
    # ~210 real companies, Switzerland doubles through BX Swiss, and the UK
    # picks up 865 LSIN international-order-book lines. Measured 2026-08-30.
    # ccy is "GBX", not "GBP", and that is not a typo: clean() matches this
    # against the scanner's `currency` field, and TradingView reports LSE
    # equities as GBX because they QUOTE IN PENCE. Setting it to GBP would
    # drop all 491 real London lines and keep the one that happens to quote
    # in pounds. The market-cap side is still in pounds — see markets.py.
    "UK":        {"scan": "uk", "list_key": "GB_Listed",
                  "suffix": {"LSE": ".L"}, "primary_only": True, "ccy": "GBX"},
    "Germany":   {"scan": "germany", "list_key": "DE_Listed",
                  "suffix": {"XETR": ".DE"}, "primary_only": True, "ccy": "EUR"},
    "France":    {"scan": "france", "list_key": "FR_Listed",
                  "suffix": {"EURONEXT": ".PA"}, "primary_only": True, "ccy": "EUR"},
    "Switzerland": {"scan": "switzerland", "list_key": "CH_Listed",
                  "suffix": {"SIX": ".SW"}, "primary_only": True, "ccy": "CHF"},
    # --- Europe phase 2, 2026-08-30 -----------------------------------------
    "Netherlands": {"scan": "netherlands", "list_key": "NL_Listed",
                  "suffix": {"EURONEXT": ".AS"}, "primary_only": True, "ccy": "EUR"},
    "Italy":     {"scan": "italy", "list_key": "IT_Listed",
                  "suffix": {"MIL": ".MI"}, "primary_only": True, "ccy": "EUR"},
    "Spain":     {"scan": "spain", "list_key": "ES_Listed",
                  "suffix": {"BME": ".MC"}, "primary_only": True, "ccy": "EUR"},
    # Stockholm only. NGM is a separate junior book that carried 72 names above
    # the floor in the 2026-08-30 survey; it is left out for the same reason
    # TSXV-style venues are treated cautiously — a different listing standard.
    "Sweden":    {"scan": "sweden", "list_key": "SE_Listed",
                  "suffix": {"OMXSTO": ".ST"}, "primary_only": True, "ccy": "SEK"},
    # --- Europe phase 3, 2026-08-30 -----------------------------------------
    "Denmark":   {"scan": "denmark", "list_key": "DK_Listed",
                  "suffix": {"OMXCOP": ".CO"}, "primary_only": True, "ccy": "DKK"},
    "Norway":    {"scan": "norway", "list_key": "NO_Listed",
                  "suffix": {"OSL": ".OL"}, "primary_only": True, "ccy": "NOK"},
    # GPW main market only; NewConnect is the junior book, same call as NGM.
    "Poland":    {"scan": "poland", "list_key": "PL_Listed",
                  "suffix": {"GPW": ".WA"}, "primary_only": True, "ccy": "PLN"},
    "Finland":   {"scan": "finland", "list_key": "FI_Listed",
                  "suffix": {"OMXHEX": ".HE"}, "primary_only": True, "ccy": "EUR"},
    # --- Australia, added 2026-09-07 (see markets.py for why) ---------------
    # The simplest market entry in this table, because the ASX is the simplest
    # tape: one exchange, one currency, no share-class or preferred encoding.
    # primary_only is load-bearing but for an unusual reason — it is not
    # removing re-listings of AUSTRALIAN companies (there are none; the ASX is
    # the only Australian book TradingView serves) but FOREIGN ones: the seven
    # New Zealand names cross-listed in Sydney (FPH, IFT, AIA, MEZ, MCY, CEN)
    # and the ASX leg of Rio Tinto's dual-listed structure, whose primary is
    # the LSE line already carried under UK. Without it this market would quietly
    # import New Zealand under an Australian label.
    "Australia": {"scan": "australia", "list_key": "AU_Listed",
                  "suffix": {"ASX": ".AX"}, "primary_only": True, "ccy": "AUD"},
    # --- China A-shares, added 2026-09-07 (see markets.py) -------------------
    # ccy="CNY" is the B-share filter and it is load-bearing, not belt-and-
    # braces: 71 lines come back quoted in USD (SSE 900xxx) or HKD (SZSE
    # 200xxx/201xxx) carrying their parent A-share's market cap.
    "China":     {"scan": "china", "list_key": "CN_Listed",
                  "suffix": {"SSE": ".SS", "SZSE": ".SZ"},
                  "primary_only": True, "ccy": "CNY"},
}

# Preferred-share markers inside the TV code. The US pass keys off "/" (JPM/PM);
# Canada instead uses dotted series infixes (RY.PR.S, TD.PF.I), which would
# otherwise sail past every other filter carrying the parent's market cap.
PREF_INFIX = (".PR.", ".PF.")

# --- RESCUE LINES ----------------------------------------------------------
# Listings the scan filters hide although they are the company's only usable line
# in a covered market (found 2026-10-07 auditing the Company view's competitor
# chips: 4,203 unresolved names, of which these were the only large public ones
# a scan rule, not a cap floor or an uncovered market, kept out). Each market's
# rescue codes are fetched BY TICKER after its scan — no type / is_primary filter —
# and clean() lets them through the primary-only rule. Everything else (venue,
# currency, cap floor, preferred infix, industry) still applies to them.
RESCUE_LINES = {
    "Italy":       {"ISP": "TradingView flags Intesa Sanpaolo's own MIL line is_primary=False"},
    "France":      {"URW": "Unibail-Rodamco-Westfield is a stapled security — type=fund on TradingView"},
    "Netherlands": {"NRP": "NEPI Rockcastle: primary book is Johannesburg (not covered); Amsterdam is the covered line"},
    "Australia":   {"EBO": "EBOS Group: primary book is NZX (not covered); ASX is the covered line",
                    "LNW": "Light & Wonder: the ASX CDI (type=dr) is its primary line since the NASDAQ delisting"},
}

# --- THROTTLE GUARD -------------------------------------------------------
# TradingView rate-limits anonymous callers by returning HTTP 200 with an EMPTY
# data array — never an error status. Reproduced 2026-08-21: ~12 rapid calls and
# every subsequent scan came back with 0 rows for several minutes, then
# recovered on its own. The retry loop below only ever caught EXCEPTIONS, so a
# throttled reply counted as a successful scan of an empty market and sailed
# straight through to the writers. This file rewrites asia_scan.json, patches
# universe.csv, asia_indices.json and tv_symbol_map.json — the joins every other
# engine depends on — so a silent empty scan does not blank one tab, it
# de-sectors the whole pipeline. Two guards, same design as
# fetch_us_fundamentals: a floor inside the retry loop so a short reply is
# RETRIED, and a comparison against the file already on disk so a degraded run
# cannot overwrite a good one.
# Per market, not global: Japan returns ~1.5k and Korea ~500, so one shared
# floor would either miss a throttled Japan or reject a healthy Korea.
MIN_ROWS_MARKET = {'Japan': 800, 'Hong Kong': 400, 'Taiwan': 300,
                   'Korea': 250, 'Canada': 200, 'Singapore': 150,
                   # India raised 250 -> 640 on 2026-09-01 with the switch
                   # from Nifty-500 membership to a scanned cap floor:
                   # 1,073 NSE names clear USD 300M, so ~60% of measured,
                   # the same rule the European floors use.
                   'India': 640,
                   # Europe: floors set at ~60% of the primary-listing counts
                   # measured 2026-08-30 (UK 394, DE 208, FR 215, CH 159 above
                   # the $300M floor), which catches a throttled empty reply
                   # without rejecting a market that simply had a quiet week.
                   'UK': 240, 'Germany': 120, 'France': 130, 'Switzerland': 90,
                   # phase 2, same ~60%-of-measured rule (NL 64, IT 130, ES 100, SE 233)
                   'Netherlands': 38, 'Italy': 78, 'Spain': 60, 'Sweden': 120,
                   # phase 3 (measured DK 58, NO 113, PL 89, FI 68)
                   'Denmark': 34, 'Norway': 66, 'Poland': 52, 'Finland': 40,
                   # Australia: 344 primary ASX names measured above the floor
                   # 2026-09-07, same ~60%-of-measured rule
                   'Australia': 200,
                   # China: 4,925 CNY primary names measured 2026-09-07; same
                   # ~60%-of-measured rule as every other market here
                   'China': 2900}
MIN_KEEP_FRAC = 0.5         # abort if the universe halves against the last run



def scan(market, filters, rng=(0, 9000), min_rows=0, tickers=None):
    """One scanner call. With `tickers` (["MIL:ISP", ...]) the rows come by ticker and no filter applies."""
    body = json.dumps(
        {"columns": COLS, "symbols": {"tickers": list(tickers)}} if tickers else
        {"columns": COLS, "filter": filters, "range": list(rng),
         "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
         "markets": [market]}).encode()
    req = urllib.request.Request(
        f"https://scanner.tradingview.com/{market}/scan", data=body,
        headers={"Content-Type": "application/json", "User-Agent": UA})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
                payload = json.load(r)
            n = len(payload.get("data", []))
            if n < min_rows:
                raise RuntimeError(f"only {n} rows (expected >{min_rows}) — "
                                   "TradingView is throttling this caller")
            break
        except Exception as e:                     # noqa: BLE001 transport only
            if attempt == 2:
                raise
            print(f"  scanner {type(e).__name__} ({e}) — retry {attempt + 2}/3")
            time.sleep(3)
    return [dict(zip(COLS, d["d"]), tv=d["s"]) for d in payload.get("data", [])]


def store_symbol(region, exchange, code, suffix, known_codes):
    """TV ticker -> the store's symbol key for this market."""
    if suffix == ".HK":
        # tv_map does HKEX:{int(code)}, so the store key is the zero-padded 4-digit
        # form it round-trips from (HKEX:5 <-> 0005.HK)
        try:
            code = f"{int(code):04d}"
        except ValueError:
            return None
    if region == "Korea":
        # keep whatever suffix the store already uses for this code (.KQ for the
        # KOSDAQ names seeded earlier) — see the docstring's Korea note
        return known_codes.get(code, code + suffix)
    if region == "India":
        # NSE codes carry BOTH separators and TradingView treats them
        # DIFFERENTLY, which is the trap here. "&" is served literally in the
        # ticker and in `name` (NSE:M&M, NSE:J&KBANK, NSE:GVT&D) so it must be
        # left alone, while "-" is encoded as "_" (NSE:BAJAJ_AUTO is
        # BAJAJ-AUTO, NSE:NAM_INDIA is NAM-INDIA). The store already holds the
        # dash form for both of those from the fetch_indices path, so mapping
        # "_" back to "-" is what stops this scan re-adding BAJAJ_AUTO.NS
        # beside the existing BAJAJ-AUTO.NS. tv_map.candidates() closes the
        # loop from the other side: for .NS it probes the "_" variant of any
        # code containing "&" or "-", so both spellings resolve.
        # Codes containing a DOT are dropped (return None): the six of them
        # are all REIT lines (NSE:KRT.RR, EMBASSY.RR, BAGMANE.RR,
        # MINDSPACE.RR, BIRET.RR, NXST.RR) and tv_map's .NS rule has no way to
        # round-trip a dot — Canada gets a `.`->`-` swap only because its rule
        # reverses it. The dotless InvITs (NHIT, CUBEINVIT, VERTIS) are
        # unaffected and do come in, as S-REITs do in Singapore.
        if "." in code:
            return None
        code = code.replace("_", "-")
    if region in ("Sweden", "Denmark", "Finland"):
        # The three Nasdaq Nordic books separate a share class with an UNDERSCORE
        # (OMXSTO:VOLV_B, OMXCOP:NOVO_B, OMXCOP:MAERSK_B). tv_map resolves those
        # suffixes back through {code.replace('-', '_')}, so the store key has to
        # hold the dash form or Novo Nordisk resolves to nothing.
        code = code.replace("_", "-")
    if region == "Canada":
        # tv_map resolves .TO as TSX:{code.replace('-', '.')}, so a dotted class
        # code round-trips only in its dash form: TSX:TECK.B <-> TECK-B.TO
        code = code.replace(".", "-")
    return code + suffix


def clean(region, rows, min_mcap_local, known_codes, rescue=()):
    cfg = MARKETS[region]
    out = {}
    drop = {"exchange": 0, "mcap": 0, "pref": 0, "ccy": 0, "industry": 0, "unmapped": 0}
    for r in rows:
        ex = r.get("exchange")
        if ex not in cfg["suffix"]:
            drop["exchange"] += 1
            continue
        if cfg["primary_only"] and not r.get("is_primary") and str(r.get("name") or "") not in rescue:
            drop["pref"] += 1
            continue
        if cfg["ccy"] and r.get("currency") != cfg["ccy"]:
            drop["ccy"] += 1
            continue
        if any(x in str(r.get("name") or "") for x in PREF_INFIX):
            drop["pref"] += 1
            continue
        if (r.get("market_cap_basic") or 0) < min_mcap_local:
            drop["mcap"] += 1
            continue
        ind = (r.get("industry") or "").strip()
        if ind in SKIP_INDUSTRIES:
            drop["industry"] += 1
            continue
        gics = INDUSTRY_GICS.get(ind)
        if not gics:
            drop["unmapped"] += 1
            gics = "Other"
        code = str(r.get("name") or "").strip()
        sym = store_symbol(region, ex, code, cfg["suffix"][ex], known_codes)
        if not sym or sym in out:
            continue
        e = r.get("earnings_release_next_date")
        earn = (dt.datetime.fromtimestamp(e, dt.UTC).date().isoformat()
                if isinstance(e, (int, float)) and e > 0 else "")
        out[sym] = {"symbol": sym, "name": (r.get("description") or sym).strip(),
                    "sector": gics, "industry": ind or "", "earnings_date": earn,
                    "tv": r["tv"], "region": region,
                    "mcap": r.get("market_cap_basic")}
    print(f"  {region}: kept {len(out)} of {len(rows)}  (dropped: "
          f"{drop['exchange']} other-venue, {drop['mcap']} sub-cap, "
          f"{drop['pref']} preferred, {drop['ccy']} dual-counter, "
          f"{drop['industry']} non-companies, {drop['unmapped']} unmapped-industry)")
    return out


def korea_known_codes():
    """{bare code: existing store symbol} so a KOSDAQ name keeps its .KQ suffix."""
    known = {}
    with open(config.UNIVERSE_CSV, newline="") as f:
        for row in csv.DictReader(f):
            s = row["symbol"]
            for suf in (".KS", ".KQ"):
                if s.endswith(suf):
                    known[s[: -len(suf)]] = s
    return known


def merge_universe(rows):
    with open(config.UNIVERSE_CSV, newline="") as f:
        existing = list(csv.DictReader(f))
    fields = list(existing[0].keys())
    have = {r["symbol"] for r in existing}
    added = [{"symbol": s, "name": r["name"], "sector": r["sector"],
              "industry": r["industry"], "earnings_date": r["earnings_date"],
              "lists": "", "region": r["region"]}
             for s, r in sorted(rows.items()) if s not in have]
    if added:
        with open(config.UNIVERSE_CSV, "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=fields)
            w.writeheader()
            w.writerows(existing + added)
    print(f"universe.csv: {len(existing)} -> {len(existing) + len(added)} rows "
          f"(+{len(added)} new non-US names)")
    return [r["symbol"] for r in added]


def patch_indices(by_region):
    idx = json.loads(INDICES_JSON.read_text()) if INDICES_JSON.exists() else {}
    for region, rows in by_region.items():
        idx[MARKETS[region]["list_key"]] = sorted(rows)
    INDICES_JSON.write_text(json.dumps(idx, indent=1))
    print("asia_indices.json: " + "  ".join(
        f"{MARKETS[r]['list_key']}={len(v)}" for r, v in by_region.items()))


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
    ap.add_argument("--min-mcap-usd", type=float, default=MIN_MCAP_USD)
    ap.add_argument("--markets", type=str, default=None,
                    help="comma-separated subset, e.g. 'Japan,Taiwan'")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    t0 = time.time()

    want = ([m.strip() for m in a.markets.split(",")] if a.markets else list(MARKETS))
    known = korea_known_codes()
    all_rows, by_region = {}, {}
    for region in want:
        cfg = MARKETS[region]
        # cap floor converted into the listing currency — see module docstring.
        # A market may override the shared floor (Singapore: USD 150M, because
        # the whole tape is 538 names); an EXPLICIT --min-mcap-usd still wins
        # everywhere, so a deliberate sweep stays uniform.
        floor_usd = (cfg.get("min_mcap_usd", a.min_mcap_usd)
                     if a.min_mcap_usd == MIN_MCAP_USD else a.min_mcap_usd)
        probe = "x" + next(iter(cfg["suffix"].values()))
        div = common.usd_divisor(probe)
        floor = floor_usd * div
        print(f"scanning {region} (floor ${floor_usd/1e6:.0f}M ≈ "
              f"{floor:,.0f} local @ {div:,.3f}/USD)…")
        # is_primary is pushed into the SCAN, not just into clean(), wherever the
        # market wants primary listings only. It was a post-scan filter until
        # 2026-08-30 and Germany exposed why that is not enough: six regional
        # venues (GETTEX, LS, LSX, FWB, SWB, DUS) re-list every German company,
        # so the market returned the full 9,000-row cap and XETR — the actual
        # book — was truncated out of it. Germany kept 40 names of a real 208.
        # Filtering server-side removes the duplicates before the cap applies.
        # Provably a no-op for the markets that were already correct: Korea
        # (~500), Taiwan (~700) and Singapore (~200) never came close to the
        # cap, so the same rows survive either way — verified after the change.
        filters = [
            {"left": "type", "operation": "equal", "right": "stock"},
            {"left": "market_cap_basic", "operation": "egreater", "right": floor},
        ]
        if cfg["primary_only"]:
            filters.append({"left": "is_primary", "operation": "equal", "right": True})
        rows = clean(region, scan(cfg["scan"], filters,
                     min_rows=MIN_ROWS_MARKET.get(region, 0)), floor, known)
        if region in RESCUE_LINES:                   # see RESCUE_LINES
            codes = RESCUE_LINES[region]
            tick = [f"{ex}:{c}" for c in codes for ex in cfg["suffix"]]
            got = clean(region, scan(cfg["scan"], [], tickers=tick), floor, known, rescue=set(codes))
            print(f"  rescue lines: kept {', '.join(sorted(got)) or 'none'} of {', '.join(tick)}")
            rows.update(got)
        by_region[region] = rows
        all_rows.update(rows)

    print(f"Non-US listed universe: {len(all_rows)} names across {len(by_region)} markets")
    if a.dry_run:
        print("dry run — nothing written")
        return
    # Same reasoning as the US pass: merge_universe / patch_indices / patch_tv_map
    # below rewrite shared joins, so the baseline check happens first. Scoped to
    # the markets actually requested — a deliberate --markets Japan run scans a
    # fraction of the universe and must not read as a collapse.
    if SCAN_CACHE.exists() and not a.markets:
        try:
            prev = len(json.loads(SCAN_CACHE.read_text()))
        except Exception:                            # noqa: BLE001
            prev = 0
        if prev and len(all_rows) < prev * MIN_KEEP_FRAC:
            raise SystemExit(
                f"ABORT: {len(all_rows)} names is under {MIN_KEEP_FRAC:.0%} of the "
                f"{prev} in {SCAN_CACHE.name} — refusing to overwrite the universe "
                "and its downstream joins with a degraded scan.")
    # MERGE, never overwrite: with --markets the scan holds only the requested
    # markets, and a plain write would shrink asia_scan.json to that subset —
    # silently dropping the cached TV tickers seed_history.py resolves from for
    # every other market. Caught adding Singapore (2026-08-23), which is a
    # one-market run by definition.
    cached = {}
    if SCAN_CACHE.exists():
        try:
            cached = json.loads(SCAN_CACHE.read_text())
        except Exception:                            # noqa: BLE001 corrupt cache
            cached = {}
    cached.update(all_rows)
    SCAN_CACHE.write_text(json.dumps(cached, indent=1, sort_keys=True))
    added = merge_universe(all_rows)
    patch_indices(by_region)
    patch_tv_map(all_rows)
    if added:
        print(f"NEXT: seed price history for the {len(added)} new names — "
              f"python3 pipeline/seed_history.py")
    print(f"runtime {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
