"""Agent W — TradingView watchlist parser.

Parses the user's TradingView watchlist export files (comma-separated
EXCHANGE:SYMBOL tokens with ###SECTION markers) into yfinance symbols.

API:
    parse_all(verbose=True) -> (lists, alts)
        lists: {display_name: [yf_symbol, ...]}   (order preserved, deduped)
        alts:  {yf_symbol: fallback_yf_symbol}    (e.g. 403870.KS -> 403870.KQ)
    region_of(yf_symbol) -> "US"|"Korea"|"Taiwan"|"Japan"|"HK"|"India"|"EU"|"Other"

Run standalone to print the full mapping + skipped/unmapped report:
    python3 pipeline/watchlists.py
"""
import re
from pathlib import Path

# .../Trading View/sp500-dashboard/pipeline/watchlists.py -> .../Trading View
TV_ROOT = Path(__file__).resolve().parent.parent.parent
WL_DIR = TV_ROOT / "watchlist"

# display name -> source file (display order preserved everywhere downstream)
WATCHLIST_FILES = {
    # THE VALUE SLEEVE SITS FIRST (2026-08-23) because it is the 70% of the book.
    # Screened on ROIC-WACC off the ◆ Capital tape, NOT on a theme — a DCF needs
    # positive free cash flow, which is exactly what a spending-ahead-of-cash cohort
    # does not have, so this universe and the thematic lists below barely overlap by
    # construction. CORE is quality where the price is already undemanding; WATCH is
    # the same quality at a demanding price — the list to have bids ready on.
    # See Trading View/VALUE_WATCHLIST_2026-08-23.md.
    # US INDEX + SECTOR ETFs (registered 2026-08-29). The file existed and was
    # never wired in, so of SPY/QQQ/DIA/IWM only QQQ reached the price panel --
    # and it got there via the cockpit list, by accident. Registering it is what
    # puts INDEX OPTIONS on the Options tab: SPY is the most liquid options
    # underlying in the world, QQQ and IWM are close behind, and every one of
    # them is an ordinary US Stock contract on SMART/USD, so the chain walk
    # needs no new code path and OPRA already covers them. This is the cheap
    # 90% of "add index options" -- cash-settled SPX/NDX/RUT are Index
    # contracts (secType IND) and a separate piece of work.
    "US_Index_Sector_ETFs":         TV_ROOT / "WL_14_US_Sector_ETFs.txt",
    "Value_Core_BuyReady":          TV_ROOT / "WL_15_VALUE_CORE.txt",
    "Value_Watch_CrashList":        TV_ROOT / "WL_16_VALUE_WATCH.txt",
    "0_Cockpit":                    WL_DIR / "archive_2026-06/WL_00_COCKPIT.txt",
    "1_Daily_Packaging_Interconnect": WL_DIR / "1_Daily_Packaging_Interconnect.txt",
    "2_2027_Fabs_WFE_Memory":       WL_DIR / "2_2027_Fabs_WFE_Memory.txt",
    "3_2028_Power_800V":            WL_DIR / "3_2028_Power_800V.txt",
    "4_Compute_Designers_EDA":      WL_DIR / "4_Compute_Designers_EDA.txt",
    "5_Daily_Datacenter_Networking_Neocloud": WL_DIR / "5_Daily_Datacenter_Networking_Neocloud.txt",
    "6_Weekly_Upstream_Materials_Mining":     WL_DIR / "6_Weekly_Upstream_Materials_Mining.txt",
    "7_Weekly_Hyperscalers_AI_Software":      WL_DIR / "7_Weekly_Hyperscalers_AI_Software.txt",
    "8_Weekly_Frontier_PhysicalAI_Quantum":   WL_DIR / "8_Weekly_Frontier_PhysicalAI_Quantum.txt",
    "2027_Next_Bottleneck":         WL_DIR / "2027_Next_Bottleneck.txt",
    # Non-US/TW/KR/JP AI chokepoints (B27 research 2026-11-11): NL litho/bonding, DE turbines/power semis/
    # laser epi, Nordic+IT cable/engines, IL SiPho/inspection, CN optics/glass cloth.
    "AI_Chokepoints_Europe_Israel_China": WL_DIR / "AI_Chokepoints_Europe_Israel_China.txt",
    "9_India_Nifty":                TV_ROOT / "WL_09_India_Nifty.txt",
    "10_Asia_AI_Supply_Chain":      TV_ROOT / "WL_10_Asia_AI_Supply_Chain.txt",
    "11_ETFs_Thematic_Asia":        TV_ROOT / "WL_11_ETFs_Thematic_Asia.txt",
    "12_India_ETFs":                TV_ROOT / "WL_12_India_ETFs.txt",
    "AI_Packaging_Interconnect":    TV_ROOT / "AI_Packaging_Interconnect_watchlist.txt",
}

# US-listed prefixes: strip prefix, symbol works as-is on yfinance
US_PREFIXES = {"NASDAQ", "NYSE", "AMEX", "CBOE", "BATS", "OTC"}

# non-equity feeds: futures, indices, macro series, FX, crypto
EXCLUDE_PREFIXES = {"TVC", "CME", "CME_MINI", "NYMEX", "CBOT", "COMEX", "ICE",
                    "USI", "INDEX", "FRED", "FX", "FX_IDC", "OANDA", "FOREXCOM",
                    "BINANCE", "COINBASE", "CRYPTO", "BITSTAMP",
                    "MYX"}  # MYX: no reliable yfinance mapping

# index tickers exported under equity-exchange prefixes
INDEX_NAMES = {"NIFTY", "CNXMIDCAP", "INDIAVIX", "SENSEX", "BANKNIFTY"}

CCY = {"USD", "EUR", "JPY", "GBP", "CHF", "AUD", "CAD", "NZD",
       "SGD", "HKD", "CNY", "INR", "KRW", "TWD"}

# TV symbol quirks that need a hand-mapped yfinance symbol
SPECIAL = {"NSE:M_M": "M&M.NS", "OTC:KRKNF": "PNG.V", "BMV:LAZR": "LAZR", "LSX:A2PMY9": "KEEL"}  # same company, primary line in the store       # Mahindra & Mahindra

_TOKEN_RE = re.compile(r"[A-Z0-9_:.!&-]+")


def map_symbol(token: str):
    """TV token -> (yf_symbol | None, alt_yf_symbol | None, skip_reason | None)."""
    tok = token.strip().upper()
    if not tok or tok.startswith("#"):
        return None, None, "section"
    if not _TOKEN_RE.fullmatch(tok):
        return None, None, "section_text"          # stray header fragment
    if "/" in tok:
        return None, None, "ratio"
    if tok.endswith("1!") or tok.endswith("2!"):
        return None, None, "futures"
    if tok in SPECIAL:
        return SPECIAL[tok], None, None

    if ":" not in tok:                             # unprefixed = plain US ticker/ETF
        if len(tok) == 6 and tok[:3] in CCY and tok[3:] in CCY:
            return None, None, "fx_pair"
        return tok.replace(".", "-"), None, None

    prefix, sym = tok.split(":", 1)
    if prefix in EXCLUDE_PREFIXES:
        return None, None, f"excluded_{prefix.lower()}"
    if sym in INDEX_NAMES:
        return None, None, "index"
    if prefix in US_PREFIXES:
        return sym.replace(".", "-"), None, None
    if prefix == "KRX":
        return f"{sym}.KS", f"{sym}.KQ", None
    if prefix == "TWSE":
        return f"{sym}.TW", f"{sym}.TWO", None
    if prefix == "TSE":
        return f"{sym}.T", None, None
    if prefix == "HKEX":
        return f"{sym.zfill(4)}.HK", None, None
    if prefix == "NSE":
        return f"{sym}.NS", None, None
    if prefix == "BSE":
        return f"{sym}.BO", None, None
    if prefix == "EURONEXT":
        return f"{sym}.AS", f"{sym}.PA", None
    if prefix == "TPEX":
        return f"{sym}.TWO", f"{sym}.TW", None
    if prefix == "XETR":
        return f"{sym}.DE", None, None
    if prefix == "OMXHEX":
        return f"{sym}.HE", None, None
    if prefix == "MIL":
        return f"{sym}.MI", None, None
    if prefix == "OMXCOP":
        return f"{sym}.CO", None, None
    if prefix == "OMXSTO":
        return f"{sym}.ST", None, None
    if prefix == "LSE":
        return f"{sym}.L", None, None
    if prefix == "TSX":
        return f"{sym}.TO", None, None
    if prefix == "TSXV":
        return f"{sym}.V", None, None
    if prefix == "SGX":
        return f"{sym}.SI", None, None
    if prefix == "ASX":
        return f"{sym}.AX", None, None
    if prefix == "SSE":
        return f"{sym}.SS", None, None
    if prefix == "SZSE":
        return f"{sym}.SZ", None, None
    return None, None, "unmapped"


def region_of(sym: str) -> str:
    s = str(sym).upper()
    if "." not in s:
        return "US"
    suf = s.rsplit(".", 1)[1]
    return {
        "KS": "Korea", "KQ": "Korea",
        "TW": "Taiwan", "TWO": "Taiwan",
        "T": "Japan", "HK": "HK",
        "NS": "India", "BO": "India", "SI": "Singapore",
        "AS": "EU", "ST": "EU", "L": "EU", "PA": "EU", "DE": "EU",
        "MI": "EU", "SW": "EU", "BR": "EU", "MC": "EU", "OL": "EU",
        "CO": "EU", "HE": "EU",
        "AX": "Australia", "SS": "China", "SZ": "China",
    }.get(suf, "Other")


def parse_all(verbose: bool = True):
    """Parse every watchlist file. Returns (lists, alts); prints skips if verbose."""
    lists, alts = {}, {}
    skipped, unmapped, missing_files = [], [], []
    for name, path in WATCHLIST_FILES.items():
        if not path.exists():
            missing_files.append(str(path))
            lists[name] = []
            continue
        out, seen = [], set()
        for raw in path.read_text().split(","):
            tok = raw.strip()
            if not tok or tok.startswith("###"):
                continue
            yf_sym, alt, reason = map_symbol(tok)
            if yf_sym is None:
                rec = (name, tok, reason)
                (unmapped if reason == "unmapped" else skipped).append(rec)
                continue
            if yf_sym in seen:
                continue
            seen.add(yf_sym)
            out.append(yf_sym)
            if alt:
                alts[yf_sym] = alt
        lists[name] = out

    if verbose:
        total = len({s for syms in lists.values() for s in syms})
        print(f"watchlists parsed: {len(lists)} lists, {total} unique yf symbols")
        for name, syms in lists.items():
            print(f"  {name:42s} {len(syms):3d}  {syms}")
        if skipped:
            print(f"skipped non-equities ({len(skipped)}):")
            for name, tok, reason in skipped:
                print(f"  [{name}] {tok}  ({reason})")
        if unmapped:
            print(f"UNMAPPED symbols ({len(unmapped)}):")
            for name, tok, reason in unmapped:
                print(f"  [{name}] {tok}")
        if missing_files:
            print(f"MISSING watchlist files: {missing_files}")
    return lists, alts


if __name__ == "__main__":
    parse_all(verbose=True)
