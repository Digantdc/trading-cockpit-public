"""Shared pieces of the ETFs tab pipeline (lane A: scan + profiles + build).

Paths, the TradingView HTTP helpers (scanner POST with throttle-aware retries,
browser-style page GET with gzip), the profile bucket function and the
taxonomy rules that turn TradingView's fund labels + fund names into the
tab's  asset class -> segment -> theme  tree (brief state/briefs/etf-dashboard.md §7).

Market data comes only from TradingView (owner rule). Nothing here is
usage-billed: the scanner and the public symbol pages are anonymous.
"""
import gzip
import json
import os
import random
import re
import socket
import ssl
import tempfile
import time
import urllib.error
import urllib.request
import zlib
from pathlib import Path

try:  # the python.org framework build has no system CAs wired up; certifi does
    import certifi
    SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:  # pragma: no cover
    SSL_CTX = ssl.create_default_context()

# --------------------------------------------------------------------------- paths
ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "data" / "etf"
SCAN_JSON = DATA / "scan.json"
SCAN_HIST = DATA / "scan_hist"
PROFILES_DIR = DATA / "profiles"
PROFILE_FILES = PROFILES_DIR / "f"            # one JSON per fund: AMEX-SPY.json
CRAWL_STATE = PROFILES_DIR / "_crawl_state.json"
LABELS_JSON = DATA / "labels.json"
METRICS_JSON = DATA / "metrics.json"          # lane B
UND_JSON = DATA / "underlyings.json"          # etf_underlyings.py: single-stock fund -> its stock
WEEKLY_PARQUET = DATA / "weekly.parquet"      # lane B
WEB_DATA = ROOT / "web" / "data"
WEB_ETF_JSON = WEB_DATA / "etf.json"
WEB_ETF_DIR = WEB_DATA / "etf"
WEB_P_DIR = WEB_ETF_DIR / "p"
WEB_HOLDERS_JSON = WEB_ETF_DIR / "holders.json"
LOGS = ROOT / "logs"

N_BUCKETS = 64
WEB_M_DIR = WEB_ETF_DIR / "m"                 # phase 2: one columnar file per non-US market

# --------------------------------------------------------------------------- markets (phase 2, 2026-11-06)
# Brief state/briefs/etf-asia.md decisions 1-7. US stays the default page (etf.json); every other market
# ships in its own web/data/etf/m/<ID>.json. `scan` = the TradingView scanner path; `bench` = the
# benchmark fund every market-relative metric uses (beta, corr, capture, RS); `cash` = the T-bill / cash
# fund Sharpe and Sortino subtract (a candidate outside the US: etf_metrics keeps it only when its daily
# history passes CASH_OK, else the cash rate is 0 and markets[].rf says so).
MARKETS = [
    {"id": "US", "name": "United States", "short": "US", "flag": "🇺🇸", "scan": "america",
     "cur": "USD", "tz": "America/New_York", "bench": "AMEX:SPY", "bench_n": "SPDR S&P 500 ETF",
     "cash": "AMEX:BIL"},
    {"id": "JP", "name": "Japan", "short": "Japan", "flag": "🇯🇵", "scan": "japan",
     "cur": "JPY", "tz": "Asia/Tokyo", "bench": "TSE:1306", "bench_n": "NEXT FUNDS TOPIX ETF",
     "cash": None},
    {"id": "KR", "name": "South Korea", "short": "Korea", "flag": "🇰🇷", "scan": "korea",
     "cur": "KRW", "tz": "Asia/Seoul", "bench": "KRX:069500", "bench_n": "KODEX 200 (KOSPI 200)",
     "cash": "KRX:153130"},
    {"id": "TW", "name": "Taiwan", "short": "Taiwan", "flag": "🇹🇼", "scan": "taiwan",
     "cur": "TWD", "tz": "Asia/Taipei", "bench": "TWSE:0050", "bench_n": "Yuanta Taiwan Top 50 ETF",
     "cash": None},
    {"id": "HK", "name": "Hong Kong", "short": "Hong Kong", "flag": "🇭🇰", "scan": "hongkong",
     "cur": "HKD", "tz": "Asia/Hong_Kong", "bench": "HKEX:2800", "bench_n": "Tracker Fund of Hong Kong",
     "cash": None},
    {"id": "IN", "name": "India", "short": "India", "flag": "🇮🇳", "scan": "india",
     "cur": "INR", "tz": "Asia/Kolkata", "bench": "NSE:NIFTYBEES", "bench_n": "Nifty 50 (NIFTYBEES)",
     "cash": "NSE:LIQUIDBEES"},
]
MARKET = {m["id"]: m for m in MARKETS}
MARKET_IDS = [m["id"] for m in MARKETS]
EXCH_MARKET = {"NSE": "IN", "BSE": "IN", "KRX": "KR", "HKEX": "HK", "TWSE": "TW", "TPEX": "TW",
               "TSE": "JP", "NAG": "JP", "FSE": "JP", "SSE_JP": "JP"}
FX_FIELDS = ("aum", "fund_flows.1M", "fund_flows.3M", "fund_flows.YTD", "fund_flows.1Y",
             "fund_flows.3Y", "fund_flows.5Y")   # money columns in the fund's fundamental currency


def market_of(tvsym, row=None):
    """Market id of a fund: the scan row's `mk` (fetch_etf_scan sets it), else the exchange prefix
    (every exchange outside EXCH_MARKET is a US venue: AMEX, NASDAQ, NYSE, CBOE, BATS)."""
    if isinstance(row, dict) and row.get("mk") in MARKET:
        return row["mk"]
    return EXCH_MARKET.get(str(tvsym).split(":", 1)[0], "US")


def fund_key(tvsym, mk=None):
    """The tab's fund key `s`: the plain ticker for a US fund (every v1 link keeps working),
    TICKER.MK elsewhere (069500.KR, 0050.TW, 2800.HK, 1306.JP, NIFTYBEES.IN) - never collides."""
    mk = mk or market_of(tvsym)
    p = plain(tvsym)
    return p if mk == "US" else f"{p}.{mk}"


def fx_rate(fx, ccy):
    """Units of `ccy` per 1 USD from scan.json's fx block ({"rates": {ccy: per_usd}}); None = unknown
    (a money column then stays null - never a wrong number)."""
    c = str(ccy or "").strip().upper()
    if not c:
        return None
    if c == "USD":
        return 1.0
    v = num(((fx or {}).get("rates") or {}).get(c))
    return v if v and v > 0 else None


def to_usd(v, ccy, fx):
    v, r = num(v), fx_rate(fx, ccy)
    return None if v is None or r is None else v / r

# --------------------------------------------------------------------------- http
SCAN_URL = "https://scanner.tradingview.com/america/scan"
SCAN_HEADERS = {
    "Content-Type": "application/json",
    "User-Agent": "Mozilla/5.0",
    "Origin": "https://www.tradingview.com",
    "Referer": "https://www.tradingview.com/",
}
BROWSER_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/141.0.0.0 Safari/537.36")
PAGE_HEADERS = {
    "User-Agent": BROWSER_UA,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
    "Accept-Encoding": "gzip",
    "Referer": "https://www.tradingview.com/",
}


def bucket(s):
    """Profile shard 0..63 for a PLAIN ticker (SPY, not AMEX:SPY)."""
    return zlib.crc32(str(s).encode()) % N_BUCKETS


def plain(tvsym):
    """AMEX:SPY -> SPY."""
    return tvsym.split(":", 1)[-1]


def page_url(tvsym, sub=""):
    """AMEX:SPY -> https://www.tradingview.com/symbols/AMEX-SPY/ (sub='holdings/' for the list)."""
    ex, s = tvsym.split(":", 1)
    return f"https://www.tradingview.com/symbols/{ex}-{s.replace('/', '.')}/{sub}"


def profile_path(tvsym):
    return PROFILE_FILES / (tvsym.replace(":", "-").replace("/", ".") + ".json")


def scanner_post(body, url=SCAN_URL, min_rows=0, retries=4, timeout=60, log=print):
    """POST one scanner body; a short/empty reply is a throttle and is retried
    (fetch_us_universe.py 2026-08-21 lesson: a throttled scan returns 200 + no rows)."""
    data = json.dumps(body).encode()
    last = None
    for attempt in range(retries):
        req = urllib.request.Request(url, data=data, headers=SCAN_HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
                payload = json.load(r)
            n = len(payload.get("data") or [])
            if n < min_rows:
                raise RuntimeError(f"only {n} rows (expected >= {min_rows}) - throttled?")
            return payload
        except (urllib.error.URLError, socket.gaierror, socket.timeout, ConnectionError,
                TimeoutError, RuntimeError, json.JSONDecodeError) as e:
            last = e
            if attempt == retries - 1:
                break
            wait = (3, 10, 25, 45)[min(attempt, 3)] * (1 + random.random() * 0.3)
            log(f"  scanner {type(e).__name__} ({e}) - retry {attempt + 2}/{retries} in {wait:.0f}s")
            time.sleep(wait)
    raise RuntimeError(f"scanner failed after {retries} tries: {last}")


def http_get(url, headers=None, timeout=40):
    """GET -> (status, body bytes). HTTP errors return their status instead of raising;
    transport errors return (None, message)."""
    req = urllib.request.Request(url, headers=headers or PAGE_HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX) as r:
            body = r.read()
            if (r.headers.get("Content-Encoding") or "").lower() == "gzip":
                body = gzip.decompress(body)
            return r.status, body
    except urllib.error.HTTPError as e:
        try:
            retry_after = e.headers.get("Retry-After")
        except Exception:  # noqa: BLE001
            retry_after = None
        return e.code, (retry_after or "").encode()
    except (urllib.error.URLError, socket.gaierror, socket.timeout, ConnectionError,
            TimeoutError, OSError) as e:
        return None, str(e).encode()


# --------------------------------------------------------------------------- io
def write_json_atomic(path, obj, indent=None, compact=True):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    seps = (",", ":") if compact and indent is None else None
    fd, tmp = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False, indent=indent, separators=seps, allow_nan=False)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def epoch_to_date(ts):
    if ts is None:
        return None
    try:
        return time.strftime("%Y-%m-%d", time.gmtime(float(ts)))
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def num(v):
    """float or None (rejects bool, NaN, inf, strings)."""
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        return f if f == f and f not in (float("inf"), float("-inf")) else None
    return None


WS_RE = re.compile(r"\s+")


# --------------------------------------------------------------------------- taxonomy
# TradingView's fund classification (FactSet's ETF taxonomy) arrives as scanner codes
# (category/focus/niche/strategy/weighting/selection) and hashes (asset_class,
# holdings_region, leverage). fetch_etf_profiles.py decodes them into labels.json; the
# rules below map those labels + the fund name onto the tab's tree
#   ac (asset class) -> seg (segment) -> th (theme)
# with leverage, single-stock, option-income and buffer as overlay FLAGS, never segments.
AC_ORDER = ["Equity", "Bonds", "Commodities", "Crypto", "Currency", "Multi-asset & alternatives"]
CLS_FIELD = {
    "Asset Class": "asset_class", "Category": "category", "Focus": "focus", "Niche": "niche",
    "Strategy": "strategy", "Geography": "holdings_region", "Weighting scheme": "weighting_scheme",
    "Selection criteria": "selection_criteria",
}


def labels_for(row, prof, maps):
    """TradingView labels for one fund: the crawled page's own Classification block first,
    else the scanner codes decoded through labels.json maps."""
    out = dict((prof or {}).get("cls") or {})
    for key, field in CLS_FIELD.items():
        if out.get(key):
            continue
        code = (row or {}).get(field)
        if code is None:
            code = (prof or {}).get(field)
        if code is None or code == "":
            continue
        lab = ((maps or {}).get(field) or {}).get(str(code))
        if lab:
            out[key] = lab
    return out


GICS = {
    "information technology": "Technology", "technology": "Technology",
    "financials": "Financials", "health care": "Health care", "healthcare": "Health care",
    "consumer discretionary": "Consumer discretionary", "consumer staples": "Consumer staples",
    "energy": "Energy", "industrials": "Industrials", "materials": "Materials",
    "utilities": "Utilities", "real estate": "Real estate",
    "communication services": "Communication services", "telecommunications": "Communication services",
    "telecommunication services": "Communication services",
}
SECTORS = ["Technology", "Financials", "Health care", "Consumer discretionary", "Consumer staples",
           "Energy", "Industrials", "Materials", "Utilities", "Real estate", "Communication services"]

# theme rules: (regex on niche label / fund name, theme). First match wins.
THEME_RULES = [
    (r"semiconductor|(?<!blue )\bchip|\bic design\b", "Semiconductors"),
    (r"cyber ?security|\bcyber\b", "Cybersecurity"),
    (r"robotic|artificial intelligence|\bA\.?I\.?\b|automation|machine learning|big data", "AI & robotics"),
    (r"quantum", "AI & robotics"),
    (r"cloud|software|saas|data cent", "Cloud & software"),
    (r"internet|e-?commerce|online retail|social media|digital (economy|consumer)|\bfang", "Internet"),
    (r"big tech|mega ?cap tech|magnificent|\bmags\b", "Big tech"),
    (r"genom|biotech|gene therap|immunology|crispr", "Biotech & genomics"),
    (r"uranium|nuclear", "Nuclear & uranium"),
    (r"gold miner|silver miner|precious metals? min|junior miner|\bminers?\b|metals? (and|&) mining|"
     r"copper miner|rare earth|strategic metal|critical (metal|mineral)|steel|lithium miner", "Gold & metal miners"),
    (r"lithium|battery|electric vehicle|\bEVs?\b|autonomous|clean|renewable|solar|wind\b|hydrogen|"
     r"green energy|alternative energy|energy transition|clean ?tech|smart grid|electrification", "Clean energy & EV"),
    (r"blockchain|crypto|bitcoin|digital asset|fintech|digital payment|payments|financial technology|"
     r"ether|\bdefi\b|web ?3|on-?chain", "Fintech & crypto equities"),
    (r"aerospace|defen[cs]e|space\b|satellite|drone", "Space & defense"),
    (r"infrastructure|grid\b|utilities & infrastructure|pipeline", "Infrastructure"),
    (r"natural resource|agribusiness|timber|forestry|farmland|agricultur|global resources|"
     r"upstream|commodity producers", "Natural resources"),
    (r"cannabis|marijuana|psychedelic", "Cannabis"),
    (r"video ?gam|e-?sports|gaming|betting|casino|gambling|igaming", "Gaming"),
    (r"\besg\b|sustainab|low carbon|carbon (transition|reduction|neutral)|climate|paris[- ]aligned|"
     r"fossil fuel free|responsible|social(ly)? (aware|responsible)|impact|gender|diversity|"
     r"shariah|islamic|catholic|christian|biblical|faith|values", "ESG"),
    (r"water", "Water"),
    (r"housing|home ?builder|homebuild", "Housing"),
    (r"broad thematic|disruptive|innovation|next gen|future|transformational|exponential|"
     r"multi-?theme|megatrend|thematic", "Innovation (multi-theme)"),
    (r"health(care)? innovation|medical device|med ?tech|healthcare tech|digital health|telemedicine",
     "Biotech & genomics"),
    (r"travel|leisure|airline|hotel|cruise", "Travel & leisure"),
    (r"millennial|gen ?z|consumer brand|luxury|\bpets?\b|\baging\b|longevity|obesity|glp-?1|education|"
     r"sports|consumer", "Consumer trends"),
    (r"shipping|transport|logistic|reshoring|onshoring|manufactur|industrial revolution|"
     r"supply chain|freight", "Industrial trends"),
    (r"broad technology|technology", "Technology"),          # sector, not a theme
]
THEME_RULES = [(re.compile(p, re.I), t) for p, t in THEME_RULES]
SECTOR_NICHE_TO_THEME = {          # sector-fund niches that are themes in the tab's tree
    "Semiconductors", "Software", "Software & services", "Internet", "Biotechnology",
    "Gold miners", "Silver miners", "Metals & mining", "Copper miners", "Aerospace & defense",
    "Cybersecurity", "Genomic advancements", "Junior gold miners", "Uranium", "Nuclear energy",
    "Robotics & AI", "Lithium & battery", "Cloud computing", "Internet & direct marketing retail",
    "Precious metals miners", "Rare earth & strategic metals", "Video games & esports",
    "Clean energy", "Solar energy", "Renewable energy", "Electric vehicles", "Blockchain",
    "Fintech", "Infrastructure", "Space", "Cannabis",
}
REGION_RULES = [
    (r"^global$|^global ex|^world|^all.?country", None),     # handled in region()
]
COUNTRY_THEMES = ["China", "Japan", "India", "Taiwan", "South Korea", "Brazil", "Canada",
                  "U.K.", "Germany", "Mexico"]

BUFFER_RE = re.compile(r"buffer|defined (outcome|wealth|protection)|shield|managed floor|\bfloor\b|"
                       r"barrier|accelerat|structured outcome|downside (protection|hedge)|"
                       r"\bprotect(ed|ion)\b|100% protection|tail hedge", re.I)
HEDGED_EQ_RE = re.compile(r"hedged equity|collar", re.I)
OI_RE = re.compile(r"covered call|buy-?write|option(s)? income|premium income|high income|"
                   r"enhanced (dividend )?income|target income|yield ?max|income strategy|"
                   r"option(s)? strategy|put-?write|0dte|growth (&|and) income|yield premium|"
                   r"equity premium|premium yield|option overlay|income blast|"
                   r"\byieldboost|weekly ?income|daily income|\bmax(imum)? income|"
                   r"option[- ]enhanced|call writing|\bboost(ed)? income|income & growth option|"
                   r"autocallable|\bbuywrite", re.I)
NOT_OI_RE = re.compile(r"weekly ?pay", re.I)
CRYPTO_RE = re.compile(r"bitcoin|\bbtc\b|ether(eum)?\b|\beth\b|solana|\bsol\b|\bxrp\b|ripple|crypto|"
                       r"digital asset|dogecoin|\bdoge\b|litecoin|cardano|avalanche|polkadot|"
                       r"chainlink|\bsui\b|hedera|\bhbar\b|tron\b|stellar|\bbnb\b|"
                       # 2026-11-03: newer coin trusts TradingView files under Currency (ZCSH, HYPG, NRR, TRXS, TCAN, TXXH)
                       r"zcash|\bzec\b|hyperliquid|\bhype\b|\bnear\b|\btrx\b|canton|stak(ed|ing)|aptos|"
                       r"bittensor|\btao\b|injective|\bondo\b|shiba|\bshib\b|\bbonk\b|\bpengu\b", re.I)
VOL_RE = re.compile(r"\bvix\b|volatility (index )?futures|volatility etf|short vol|long vol", re.I)
# 2026-11-06 (lane D2): "S&P 500 Low Volatility ETF" (SPLV, SPHD, XMLV, 00713.TW ...) matched "volatility
# etf" and was filed Long VIX; a low / minimum / defined / limited / managed volatility stock fund is a
# factor fund, never a VIX product (a name that says VIX still is one)
LOWVOL_RE = re.compile(r"\b(low|lower|min(imum)?|defined|limited|managed)[- ]vol(atility)?\b", re.I)
# TradingView's "Digital economy" niche covers crypto-industry stock funds (BITQ, FDIG, WGMI, DAPP…) as well as
# internet funds; when the niche reads as Internet, the fund's own name or index decides (2026-11-03)
CRYPTO_EQ_RE = re.compile(r"blockchain|crypto|bitcoin|digital asset|on-?chain|\bdefi\b|web ?3|fintech|"
                          r"digital (payment|banking)", re.I)


def _theme_from(text):
    for rx, th in THEME_RULES:
        if text and rx.search(text):
            return th
    return None


def _region(geo):
    g = (geo or "").strip()
    gl = g.lower()
    if not g:
        return "Global (incl. US)"
    if gl in ("global", "world") or gl.startswith("global ex-u.s.") is False and gl == "global":
        return "Global (incl. US)"
    if gl.startswith("global ex") or "ex-u.s." in gl and "developed" not in gl and "emerging" not in gl:
        return "International (ex-US)"
    if "emerging" in gl or "frontier" in gl:
        return "Emerging markets"
    if "developed" in gl and ("europe" in gl):
        return "Europe"
    if "developed" in gl and ("asia" in gl or "pacific" in gl):
        return "Asia-Pacific"
    if "developed" in gl:
        return "Developed markets"
    if "europe" in gl or "eurozone" in gl:
        return "Europe"
    if "asia" in gl or "pacific" in gl:
        return "Asia-Pacific"
    if "latin" in gl or "south america" in gl:
        return "Latin America"
    if gl in ("north america",):
        return "North America"
    if gl in ("hong kong",):
        return "China"
    for c in COUNTRY_THEMES:
        if gl == c.lower():
            return c
    if gl in ("u.s.", "united states"):
        return None
    if "middle east" in gl or "africa" in gl:
        return "Other single country"
    return "Other single country"


_SIZE = {"large cap": "US large cap", "mega cap": "US large cap", "total market": "US total market",
         "mid cap": "US mid cap", "small cap": "US small cap", "micro cap": "US small cap",
         "extended market": "US small & mid cap", "small & mid cap": "US small & mid cap",
         "smid cap": "US small & mid cap"}

_FACTOR_STRAT = {"Value": "Value", "Growth": "Growth", "Momentum": "Momentum",
                 "Low volatility": "Low volatility", "Low beta": "Low volatility",
                 "Equal": "Equal weight", "Multi-factor": "Multi-factor", "Dividends": "Dividend",
                 "Quality": "Quality", "High dividend yield": "Dividend",
                 "Volatility hedged": "Multi-factor", "Earnings": "Multi-factor",
                 "Revenue": "Multi-factor", "Buyback": "Multi-factor", "Copycat": "Multi-factor",
                 "Technical": "Momentum"}
_FACTOR_NAME = [(re.compile(p, re.I), t) for p, t in [
    (r"low vol|min(imum)? vol|low beta|managed volatility|defensive", "Low volatility"),
    (r"momentum", "Momentum"), (r"quality|moat|profitab", "Quality"),
    (r"dividend|aristocrat|div growth|shareholder yield|buyback|income", "Dividend"),
    (r"equal[- ]weight", "Equal weight"), (r"value", "Value"), (r"growth", "Growth"),
    (r"multi-?factor|factor|smart beta|fundamental|rafi", "Multi-factor")]]

_BOND_NAME = [(re.compile(p, re.I), seg, th) for p, seg, th in [
    (r"box\b|0-3 month|0-1 year|t-?bill|treasury bill|money market|cash management|ultra.?short treasur",
     "T-bills & cash", "T-bills"),
    (r"ultra.?short|enhanced short|short maturity|liquidity", "T-bills & cash", "Ultra-short bond"),
    (r"municipal|muni\b|tax[- ]exempt|tax[- ]free", "Munis", "National"),
    (r"\btips\b|inflation", "TIPS", "Broad"),
    (r"high yield|junk|fallen angel", "High yield", "Broad"),
    (r"senior loan|bank loan|leveraged loan", "Floating rate & loans", "Senior loans"),
    (r"\bclo\b|collateralized loan", "Floating rate & loans", "CLO"),
    (r"floating rate|floater", "Floating rate & loans", "Floating rate notes"),
    (r"preferred", "Preferreds", "Preferreds"),
    (r"convertible", "Convertibles", "Convertibles"),
    (r"mortgage|\bmbs\b|securitized|asset.backed", "MBS & securitized", "Agency MBS"),
    (r"emerging|\bem\b|international|global|world|ex-us|euro", "International & EM", "International developed"),
    (r"treasury|government|\bgovt\b", "Treasuries", "Broad"),
    (r"corporate|credit", "Corporate IG", "Broad"),
]]


# ---- phase 2 (2026-11-06): funds listed outside the US. TradingView's holdings_region hash for single
# Asian countries is ONE code (voted China 54, Japan 47, Korea 33, Taiwan 29, India 24 ... across US funds),
# so a fund without its own page reads "China" whatever it holds. build_etf.local_geography replaces such a
# label with the country the fund's name / index names, or the fund's home market when it names none.
HOME_GEO = {"JP": "Japan", "KR": "South Korea", "TW": "Taiwan", "HK": "Hong Kong", "IN": "India"}
HOME_LABEL = {"JP": "Japan", "KR": "Korea", "TW": "Taiwan", "HK": "Hong Kong", "IN": "India"}
GEO_NAME = [(re.compile(p, re.I), g) for p, g in [
    (r"hang seng china|china enterprises|hscei|\bh[- ]shares?\b|csi ?\d{3}|\bcsi\b|\ba[- ]shares?\b|china|"
     r"chinese|shanghai|shenzhen|\bszse\b|\bsse ?\d+|\bsse\b|star ?50|chinext|\bgba\b|\bmsci china", "China"),
    (r"hong kong|hang seng|\bhsi\b|\bhk ?100\b", "Hong Kong"),
    (r"japan|nikkei|topix|\bjpx\b", "Japan"),
    (r"korea|kospi|kosdaq|\bkrx\b", "South Korea"),
    (r"taiwan|taiex|\btwse\b|\btpex\b", "Taiwan"),
    (r"india|nifty|sensex", "India"),
    (r"vietnam", "Vietnam"), (r"indonesia", "Indonesia"), (r"australia|asx", "Australia"),
    (r"singapore", "Singapore"), (r"thailand", "Thailand"), (r"malaysia", "Malaysia"),
    (r"philippine", "Philippines"),
    (r"s&p ?500|nasdaq|dow jones|\bdjia\b|\bfang\b|russell|philadelphia|phlx|\bu\.?s\.?a?\b|"
     r"united states|america|\bus\b", "U.S."),
    (r"emerging", "Emerging Markets"), (r"europe|euro ?stoxx|eurozone", "Europe"),
    (r"latin america|brazil|mexico", "Latin America"),
    (r"asia|pacific|asean", "Asia-Pacific"),
    (r"global|world|acwi|international|developed|all country", "Global"),
]]
CASH_RE = re.compile(r"money market|\bcash\b|liquid(?!ity)|overnight|call money|\bcd\b|cd rate|kofr|"
                     r"\b1d rate\b|repo\b|t-?bills?\b|treasury bills?|short[- ]term fund|\bmmf\b", re.I)


GEO_REGIONS = ("Emerging Markets", "Europe", "Latin America", "Asia-Pacific", "Global")
# brands, not places (2026-11-06 D2: "ChinaAMC Hang Seng ..." and "Nippon India ETF Hang Seng BeES" are
# Hong Kong funds; "Korea Investment & Securities ... WTI" names its issuer, not Korea)
BRAND_GEO_RE = re.compile(r"global x|bank of america|international paper|china ?amc|china asset management|"
                          r"china southern|nippon india|korea investment|hang seng investment", re.I)


# currency tails ("- TWD - Taiwan Dollar") and exclusions ("ex China", "ex A and B") name no holdings
GEO_NOISE_RE = re.compile(r"\b(taiwan dollar|japan yen|south korean won|korean won|hong kong dollar|"
                          r"indian rupee|chinese yuan|renminbi)\b|\bex[- ](china|japan|u\.?s\.?a?|hong kong|"
                          r"korea|taiwan|india|a ?(&|and) ?b)\b", re.I)
CHINA_STRONG_RE = re.compile(r"china|chinese|shanghai|shenzhen|\bszse\b|\bsse\b|\bsse ?\d|chinext|star ?50|"
                             r"\b[ah][- ]shares?\b|hscei|\bgba\b", re.I)


def geo_hits(text):
    """Every place a fund's name / index names, in GEO_NAME order (brands, currency tails and
    "ex <place>" exclusions removed)."""
    t = GEO_NOISE_RE.sub(" ", BRAND_GEO_RE.sub(" ", text or ""))
    hits = list(dict.fromkeys(g for rx, g in GEO_NAME if rx.search(t)))
    if "China" in hits and "Hong Kong" in hits:
        # "Hang Seng China Enterprises" is China; "CSI HK100" (a bare CSI) is Hong Kong
        hits.remove("Hong Kong" if CHINA_STRONG_RE.search(t) else "China")
    return hits


def geo_from_name(text):
    """The geography a fund's name / index names: a region word first ("Asia ex Japan" is a region),
    else the ONE country named; None when it names no place, "Asia-Pacific" for several countries."""
    hits = geo_hits(text)
    regions = [h for h in hits if h in GEO_REGIONS]
    if regions:
        return regions[0]
    if len(hits) > 1:
        return "Asia-Pacific" if "U.S." not in hits else None
    return hits[0] if hits else None


_SIZE_HOME = {"large cap": "large cap", "mega cap": "large cap", "total market": "total market",
              "mid cap": "mid cap", "small cap": "small cap", "micro cap": "small cap",
              "extended market": "small & mid cap", "small & mid cap": "small & mid cap",
              "smid cap": "small & mid cap"}

# name rules for funds listed outside the US (classify(home=...), 2026-11-06 D2)
HOME_SINGLE_RE = re.compile(r"single[- ]stock", re.I)
HOME_NOT_CASH_RE = re.compile(r"cash ?cow|cash ?flow|free cash|dividend|equity|stock|covered call|corp(orate)?\b|"
                              r"\bgrade\b|high yield|coupon|cash pay|\d+\+ ?y(ea)?rs?|\d+ ?y(ea)?rs?\+|"
                              r"\b([3-9]|\d\d+) ?y(ea)?rs?\b|blend|balanced|allocation|\b\d+ ?/ ?\d+\b",
                              re.I)
HOME_FX_RE = re.compile(r"\b(us )?dollar\b.*\b(futures|index)\b|\b(yen|euro|yuan|renminbi)\b.*\bfutures\b", re.I)
HOME_NOT_FX_RE = re.compile(r"equity|stock|hedged|bond|treasur|gold|oil|s&p 500|nasdaq", re.I)
HOME_GREEN_RE = re.compile(r"clean|renewable|solar|green|alternative energy|new energy|hydrogen|transition", re.I)
HOME_SECTOR_NAME = [(re.compile(p, re.I), s) for p, s in [
    (r"financials?\b|\bbanks?\b|\bbanking\b|insurance|securities firms?|brokerage", "Financials"),
    (r"health ?care|pharma", "Health care"),
    (r"real estate|\breits?\b|\bj-?reit|propert(y|ies)", "Real estate"),
    (r"utilit(y|ies)", "Utilities"),
    (r"consumer discretionary", "Consumer discretionary"),
    (r"consumer staples|food (and|&) beverage", "Consumer staples"),
    (r"telecom|communication services", "Communication services"),
    (r"\bindustrials\b|\bindustrial sector|shipbuild|machinery|construction", "Industrials"),
    (r"materials\b|chemicals?\b", "Materials"),
    (r"\benergy\b", "Energy"),
]]
# words in a fund's name that describe its share class or an exclusion, not what it holds: "TOPIX
# (Yearly Dividend Type)", "Nifty 50 ETF - Growth Units", "TOPIX Ex-Financials"
HOME_NAME_NOISE_RE = re.compile(r"\b(yearly|annual|semi-?annual|quarterly|monthly|bi-?monthly)\s+(dividend|div|"
                                r"distribution)s?\b|\bdividend type\b|\bdistribution type\b|\bmonthly div\b|"
                                r"\bgrowth\s+(units?|option|plan)\b|\bunits?\s*-?\s*growth\b|-\s*growth\b|"
                                r"\bex[- ][a-z&]+|futures?\b|value chain", re.I)
HOME_NAME_KEEP = {"s&p", "msci", "ftse", "nikkei", "topix", "nifty", "kospi", "kosdaq", "taiwan", "japan",
                  "korea", "india", "china", "us", "global", "asia"}


def home_name_text(name, issuer=None):
    """A non-US fund's name for the name rules: share-class / exclusion noise and the issuer's own
    words removed ("Quantum Nifty 50 ETF" is not a quantum-computing fund, "Value Partners ..." not a
    value fund)."""
    t = HOME_NAME_NOISE_RE.sub(" ", name or "")
    drop = {w for w in re.findall(r"[a-z0-9&]+", (issuer or "").lower()) if len(w) > 2} - HOME_NAME_KEEP
    if drop:
        t = " ".join(w for w in t.split() if w.lower().strip("().,-") not in drop)
    return t


HOME_BROAD_THEMES = {"Infrastructure", "Natural resources", "Travel & leisure", "Consumer trends",
                     "Innovation (multi-theme)", "Industrial trends", "ESG", "Water", "Housing"}
HOME_FACTOR_NAME = [(re.compile(p, re.I), t) for p, t in [
    (r"dividend|aristocrat|div growth|shareholder yield", "Dividend"),
    (r"low vol|min(imum)? vol|low beta|managed volatility|defensive", "Low volatility"),
    (r"momentum", "Momentum"), (r"quality|moat|profitab", "Quality"),
    (r"equal[- ]weight", "Equal weight"), (r"\bvalue\b", "Value"), (r"\bgrowth\b", "Growth")]]


def _maturity(niche):
    n = (niche or "").lower()
    if "ultra" in n:
        return "Short"
    if "short" in n:
        return "Short"
    if "intermediate" in n:
        return "Intermediate"
    if "long" in n:
        return "Long"
    return "Broad"


def classify(name, labels, index=None, lev=1.0, issuer=None, home=None):
    """-> {ac, seg, th, oi, buf, single}. `labels` = TradingView classification labels.
    home = the fund's market id outside the US (JP KR TW HK IN): a broad equity fund on its own
    market goes to Broad market > "<Market> large cap" (as SPY is "US large cap" in the US), a cash /
    money-market fund to T-bills & cash > Money market, and home-market bonds take the domestic
    (category) rules. None = v1 (US) behaviour, unchanged."""
    L = labels or {}
    A, C, F, N = L.get("Asset Class"), L.get("Category"), L.get("Focus"), L.get("Niche")
    S, G, W = L.get("Strategy"), L.get("Geography"), L.get("Weighting scheme")
    nm = name or ""
    text = " | ".join(x for x in (nm, index or "", F or "", N or "") if x)
    buf = 1 if BUFFER_RE.search(nm) else 0
    oi = 1 if ((OI_RE.search(nm) or S in ("Buy-write", "Put-write", "Option overlay"))
               and not NOT_OI_RE.search(nm)) else 0
    if buf:
        oi = 0
    single = 1 if (W == "Single asset" and A in ("Equity", None)
                   and not CRYPTO_RE.search(F or "")) else 0
    if not single and re.search(r"\b(TSLA|NVDA|MSTR|COIN|AAPL|AMZN|META|MSFT|GOOGL?|AMD|PLTR|NFLX|"
                                r"HOOD|SMCI|AVGO|ARM|MU|SNOW|UBER|SHOP|BABA|DIS|PYPL|SQ|RIVN|"
                                r"LCID|NKE|JPM|XOM|BRKB?|LLY|UNH|MARA|RIOT|CRWV|IONQ|RGTI|"
                                r"OKLO|SMR|ASTS|RKLB|HIMS|SOFI|APP|CVNA|TSM|ORCL|INTC|NVO)\b",
                                nm) and (abs(lev) != 1 or oi):
        single = 1
    out = {"oi": oi, "buf": buf, "single": single}

    def done(ac, seg, th):
        out.update(ac=ac, seg=seg, th=th)
        return out

    # --- crypto: spot/futures trusts and ETFs on coins (TradingView files them under
    # Currency "Long Bitcoin, short USD" or Alternatives); crypto EQUITY funds stay Equity
    is_crypto = (A in ("Currency", "Alternatives", "Commodities", None)
                 and (CRYPTO_RE.search(F or "") or CRYPTO_RE.search(nm))
                 and not (A is None and re.search(r"miner|blockchain|equit|compan|industry|"
                                                   r"innovator|economy", nm, re.I)))
    if is_crypto:
        t = (F or "") + " " + nm
        fut = bool(re.search(r"futures|strategy|derivative", nm + " " + (N or ""), re.I)) \
            or N == "Derivative"
        if re.search(r"bitcoin|\bbtc\b", t, re.I) and not re.search(r"ether|solana|xrp", t, re.I):
            seg = "Bitcoin"
        elif re.search(r"ether|\beth\b", t, re.I) and not re.search(r"bitcoin|solana|xrp", t, re.I):
            seg = "Ether"
        else:
            seg = "Basket & other coins"
        if seg == "Basket & other coins":
            th = ("Solana" if re.search(r"solana|\bsol\b", t, re.I) and not re.search(r"bitcoin|ether", t, re.I)
                  else "XRP" if re.search(r"\bxrp\b|ripple", t, re.I) and not re.search(r"bitcoin|ether", t, re.I)
                  else "Crypto basket" if re.search(r"index|basket|10|large cap|multi|bitcoin.*ether|ether.*bitcoin", t, re.I)
                  else "Other coins")
        elif oi:
            th = f"{seg} option income"
        else:
            th = f"{seg} {'futures' if fut else 'spot'}"
        return done("Crypto", seg, th)

    # --- volatility products (VIX futures) -> alternatives
    lowvol = bool(LOWVOL_RE.search(nm)) and not re.search(r"\bvix\b", nm, re.I)
    if not lowvol and (VOL_RE.search(nm) or (A == "Alternatives"
                                              and re.search(r"volatil", (C or "") + (F or ""), re.I))):
        return done("Multi-asset & alternatives", "Volatility",
                    # "Short-Term Futures" (UVXY, VXX) names the futures tenor, not the direction
                    "Short VIX" if lev < 0 or re.search(r"\bshort\b(?![- ]term)|inverse", nm, re.I) else "Long VIX")

    # --- funds listed outside the US (2026-11-06 D2): TradingView's labels for Asian funds are mostly ONE
    # generic set (Size and style / Total market / Broad-based, or Asset allocation for a CD-rate fund), so
    # the fund's name decides cash, currency, preferreds and single-stock funds before the labels do
    if home in HOME_GEO:
        txt = f"{nm} | {index or ''}"
        if HOME_SINGLE_RE.search(nm):
            out["single"] = 1
        if CASH_RE.search(txt) and A not in ("Equity", "Commodities") and not HOME_NOT_CASH_RE.search(nm):
            return done("Bonds", "T-bills & cash",
                        "T-bills" if re.search(r"t-?bills?\b|treasury bills?", txt, re.I) else "Money market")
        if A in ("Equity", "Currency", None) and HOME_FX_RE.search(nm) and not HOME_NOT_FX_RE.search(nm):
            return done("Currency", "Currency",
                        "US dollar" if re.search(r"dollar|\busd\b", nm, re.I) else "Single currency")
        if A in ("Equity", None) and re.search(r"preferred (stock|shares?|securities)|\bpreferreds\b", nm, re.I):
            return done("Bonds", "Preferreds", "Preferreds")

    # --- asset class from TradingView, name hints when the fund is not decoded yet
    if A == "Equity":
        ac = "Equity"
    elif A == "Fixed income":
        ac = "Bonds"
    elif A == "Commodities":
        ac = "Commodities"
    elif A == "Currency":
        ac = "Currency"
    elif A in ("Alternatives", "Asset allocation"):
        ac = "Multi-asset & alternatives"
        # TradingView files buffer / option-income funds on stock indexes as Alternatives
        if (buf or oi or HEDGED_EQ_RE.search(nm)) and not re.search(r"bond|treasur|credit", nm, re.I):
            ac = "Equity"
        elif re.search(r"\bbox\b", nm, re.I):
            return done("Bonds", "T-bills & cash", "T-bill alternatives")
    elif A:
        ac = "Multi-asset & alternatives"
    else:
        ac = ("Bonds" if re.search(r"bond|treasur|muni|fixed income|t-bill|credit|yield|income|"
                                   r"loan|mortgage|tips\b|duration|maturity|aggregate", nm, re.I)
              and not re.search(r"dividend|equity|stock|high income|premium income", nm, re.I)
              else "Commodities" if re.search(r"gold|silver|platinum|palladium|oil|crude|natural gas|"
                                               r"commodit|copper|agricultur|wheat|corn|soybean|"
                                               r"sugar|coffee|carbon credit", nm, re.I)
              and not re.search(r"miner|equit|stock|producers|companies", nm, re.I)
              else "Currency" if re.search(r"currency|dollar|yen|euro\b|franc|sterling|yuan", nm, re.I)
              and not re.search(r"hedged|equity", nm, re.I)
              else "Multi-asset & alternatives" if re.search(r"allocation|multi-asset|managed futures|"
                                                              r"merger|arbitrage|long/short|"
                                                              r"long-short|market neutral|hedge",
                                                              nm, re.I)
              else "Equity")

    if ac == "Equity":
        if buf:
            return done(ac, "Income & options", "Buffer / defined outcome")
        if HEDGED_EQ_RE.search(nm):
            return done(ac, "Income & options", "Hedged equity")
        if oi:
            return done(ac, "Income & options",
                        "Single-stock option income" if single else "Covered call & option income")
        if C == "Sector" or F == "Theme":
            th = None
            if F == "Theme" or (N in SECTOR_NICHE_TO_THEME):
                th = _theme_from(N or "") or _theme_from(nm)
                if th == "Internet" and CRYPTO_EQ_RE.search(f"{nm} {index or ''}"):
                    th = "Fintech & crypto equities"
            if F == "Theme" and (th is None or th == "Technology"):
                th = "Technology" if th == "Technology" else (_theme_from(nm) or "Other themes")
            if th and th != "Technology" and th not in SECTORS:
                return done(ac, "Theme", th)
            sec = GICS.get((F or "").lower()) or (th if th in SECTORS else None)
            if sec is None and N:
                sec = GICS.get(N.lower())
            if sec:
                return done(ac, "Sector", sec)
            th = _theme_from(nm)
            if th and th not in SECTORS:
                return done(ac, "Theme", th)
            return done(ac, "Sector", th if th in SECTORS else "Other sectors")
        if S == "ESG" or re.search(r"\besg\b|sustainab|paris[- ]aligned|climate|shariah|islamic|"
                                   r"catholic|values", nm, re.I):
            return done(ac, "Theme", "ESG")
        if C == "High dividend yield":
            return done(ac, "Factor & style", "Dividend")
        if N in ("Value", "Growth"):
            return done(ac, "Factor & style", N)
        fac = _FACTOR_STRAT.get(S or "")
        if S == "Fundamental" or (fac is None and S not in (None, "Vanilla", "Active",
                                                            "Exchange-specific", "Price-weighted",
                                                            "Fixed asset allocation")):
            for rx, t in _FACTOR_NAME:
                if rx.search(nm):
                    fac = t
                    break
            else:
                fac = fac or ("Multi-factor" if S == "Fundamental" else None)
        if fac:
            return done(ac, "Factor & style", fac)
        if home in HOME_GEO and C in (None, "Size and style") and N in (None, "Broad-based"):
            # generic labels outside the US: a sector word, then a theme, then a factor the name /
            # index names ("MSCI Taiwan Financials", "Taiwan EV Supply Chain", "Taiwan High Dividend")
            txt = home_name_text(nm, issuer)                      # the NAME only: an index title
            # (STAR 50 = "...Science & Technology Innovation Board") reads as a theme it is not.
            # Order: a specific theme ("Semiconductor Materials & Equipment" is semiconductors), a sector
            # word, a broad theme ("REITs Real Estate Infrastructure" is real estate), a factor.
            th = _theme_from(txt)
            if th and th not in SECTORS and th not in HOME_BROAD_THEMES:
                return done(ac, "Theme", th)
            sec = next((v for rx, v in HOME_SECTOR_NAME if rx.search(txt)), None)
            if sec and not (sec == "Energy" and HOME_GREEN_RE.search(txt)):
                return done(ac, "Sector", sec)
            if th and th not in SECTORS:
                return done(ac, "Theme", th)
            if th == "Technology" or re.search(r"\btech\b", txt, re.I):
                return done(ac, "Sector", "Technology")
            for rx, t in HOME_FACTOR_NAME:
                if rx.search(txt):
                    return done(ac, "Factor & style", t)
        if C is None and F is None:   # undecoded fund: name rules
            th = _theme_from(nm)
            if th and th not in SECTORS:
                return done(ac, "Theme", th)
            for rx, t in _FACTOR_NAME[:-1]:
                if rx.search(nm):
                    return done(ac, "Factor & style", t)
            sec = next((v for k, v in GICS.items() if re.search(r"\b" + re.escape(k) + r"\b", nm, re.I)), None)
            if sec:
                return done(ac, "Sector", sec)
        if home in HOME_GEO and G == HOME_GEO[home]:
            sz = _SIZE_HOME.get((F or "").lower())
            return done(ac, "Broad market", f"{HOME_LABEL[home]} {sz or 'broad market'}")
        reg = _region(G) if G else None
        if reg and reg != "North America":
            return done(ac, "Country & region", reg)
        size = _SIZE.get((F or "").lower())
        if size is None:
            m = re.search(r"large|mega|s&p 500|nasdaq.?100|total (stock )?market|mid.?cap|small.?cap|"
                          r"micro.?cap|russell 2000|dow jones|extended", (index or "") + " " + nm, re.I)
            size = ("US small cap" if m and re.search(r"small|micro|russell 2000", m.group(0), re.I)
                    else "US mid cap" if m and re.search(r"mid", m.group(0), re.I)
                    else "US total market" if m and re.search(r"total", m.group(0), re.I)
                    else "US small & mid cap" if m and re.search(r"extended", m.group(0), re.I)
                    else "US large cap" if m else None)
        if size:
            return done(ac, "Broad market", size)
        return done(ac, "Broad market", "Other broad equity")

    if ac == "Bonds":
        nl = nm.lower()
        G_us = (G or "U.S.") in ("U.S.", "North America")
        if home in HOME_GEO:            # (cash / money-market names are filed before the labels)
            G_us = G_us or G == HOME_GEO[home]
        if not G_us and G:
            return done(ac, "International & EM",
                        "Emerging markets" if re.search(r"emerging|frontier", G, re.I)
                        or re.search(r"emerging", nl) else "International developed")
        if C == "Government, treasury" or C == "Government, broad-based":
            if N == "Ultra-short term":
                return done(ac, "T-bills & cash", "T-bills")
            if N == "Floating rate":
                return done(ac, "T-bills & cash", "Treasury floating rate")
            if S == "Bullet maturity":
                return done(ac, "Treasuries", "Target maturity")
            mat = _maturity(N)
            return done(ac, "Treasuries", {"Short": "Short (1-3y)", "Intermediate": "Intermediate (3-10y)",
                                           "Long": "Long (10y+)", "Broad": "Broad maturities"}[mat])
        if C == "Government, inflation-linked":
            mat = _maturity(N)
            return done(ac, "TIPS", "Short TIPS" if mat == "Short" else "Broad TIPS")
        if C == "Government, local authority/municipal":
            if F == "High yield" or "high yield" in nl:
                return done(ac, "Munis", "High-yield munis")
            if re.search(r"california|new york|new jersey|massachusetts|pennsylvania|ohio|"
                         r"minnesota|michigan|arizona|oregon|virginia|texas|florida", nl):
                return done(ac, "Munis", "State munis")
            if _maturity(N) == "Short":
                return done(ac, "Munis", "Short munis")
            return done(ac, "Munis", "National munis")
        if C == "Government, mortgage-backed":
            return done(ac, "MBS & securitized", "Agency MBS")
        if C and "asset-backed" in C:
            return done(ac, "MBS & securitized", "Securitized (ABS/CMBS)")
        if C == "Government, non-native currency":
            return done(ac, "International & EM", "Emerging markets" if "emerging" in nl
                        or "em " in nl else "International developed")
        if C == "Corporate, bank loans":
            return done(ac, "Floating rate & loans",
                        "CLO" if re.search(r"\bclo\b|collateralized|aaa", nl) or F == "Investment grade"
                        else "Senior loans")
        if C == "Corporate, preferred":
            return done(ac, "Preferreds", "Preferreds")
        if C == "Corporate, convertible":
            return done(ac, "Convertibles", "Convertibles")
        if C == "Corporate, broad-based":
            if "preferred" in nl:
                return done(ac, "Preferreds", "Preferreds")
            if N == "Floating rate":
                return done(ac, "Floating rate & loans", "Floating rate notes")
            if F == "High yield":
                return done(ac, "High yield", "Fallen angels" if "fallen angel" in nl else
                            "Short duration" if _maturity(N) == "Short" else "Broad high yield")
            if F == "Broad credit" and not re.search(r"investment grade|corporate bond", nl):
                return done(ac, "Aggregate", "Core plus & multisector")
            if S == "Bullet maturity":
                return done(ac, "Corporate IG", "Target maturity")
            return done(ac, "Corporate IG", {"Short": "Short IG", "Intermediate": "Intermediate IG",
                                             "Long": "Long IG", "Broad": "Broad IG"}[_maturity(N)])
        if C == "Broad market, broad-based":
            if N == "Ultra-short term":
                return done(ac, "T-bills & cash", "Ultra-short bond")
            if N == "Floating rate":
                return done(ac, "Floating rate & loans", "Floating rate notes")
            if F == "High yield":
                return done(ac, "High yield", "Broad high yield")
            if F == "Broad credit":
                return done(ac, "Aggregate", "Core plus & multisector")
            return done(ac, "Aggregate", {"Short": "Short aggregate", "Intermediate": "Core aggregate",
                                          "Long": "Long aggregate", "Broad": "Core aggregate"}[_maturity(N)])
        for rx, seg, th in _BOND_NAME:
            if rx.search(nm):
                return done(ac, seg, th)
        return done(ac, "Aggregate", "Core aggregate")

    if ac == "Commodities":
        t = " ".join(x for x in (C or "", F or "", nm) if x)
        if re.search(r"carbon", t, re.I):
            return done(ac, "Other commodities", "Carbon credits")
        if re.search(r"\bgold\b", F or "", re.I) or (not F and re.search(r"\bgold\b", nm, re.I)
                                                     and not re.search(r"silver|platinum|precious", nm, re.I)):
            return done(ac, "Gold", "Gold")
        if C == "Precious metals" or re.search(r"silver|platinum|palladium|precious", t, re.I):
            th = ("Silver" if re.search(r"silver", F or nm, re.I) and not re.search(r"gold|platinum", F or "", re.I)
                  else "Platinum & palladium" if re.search(r"platinum|palladium", F or nm, re.I)
                  else "Precious basket")
            return done(ac, "Silver & precious", th)
        if re.search(r"natural gas", t, re.I):
            return done(ac, "Natural gas", "Natural gas")
        if C == "Energy" or re.search(r"\boil\b|crude|brent|wti|gasoline|heating oil|energy", t, re.I):
            return done(ac, "Oil & energy", "Crude oil" if re.search(r"crude|\boil\b|brent|wti", t, re.I)
                        else "Energy basket")
        if C == "Agriculture" or re.search(r"agricult|grain|wheat|corn|soybean|sugar|coffee|cocoa|"
                                           r"cotton|livestock|cattle", t, re.I):
            return done(ac, "Agriculture", "Grains" if re.search(r"grain|wheat|corn|soybean", t, re.I)
                        else "Softs" if re.search(r"sugar|coffee|cocoa|cotton", t, re.I)
                        else "Broad agriculture")
        if C == "Industrial metals" or re.search(r"copper|aluminum|nickel|zinc|base metal|"
                                                 r"industrial metal|lithium|uranium", t, re.I):
            return done(ac, "Industrial metals", "Copper" if re.search(r"copper", t, re.I)
                        else "Uranium" if re.search(r"uranium", t, re.I) else "Base metals")
        return done(ac, "Broad", "Broad basket")

    if ac == "Currency":
        t = (F or "") + " " + nm
        if re.search(r"long usd|u\.?s\.? dollar bullish|dollar index|usd bull", t, re.I):
            return done(ac, "Currency", "US dollar")
        if re.search(r"basket|emerging|g10|multi", t, re.I):
            return done(ac, "Currency", "Currency basket")
        return done(ac, "Currency", "Single currency")

    # multi-asset & alternatives
    t = " ".join(x for x in (C or "", F or "", N or "", nm) if x)
    if A == "Asset allocation" or re.search(r"allocation|multi-asset|target (date|risk)|balanced|"
                                            r"conservative|moderate|aggressive|retirement", t, re.I):
        th = ("Target risk" if F == "Target risk" or re.search(r"conservative|moderate|aggressive|growth allocation", nm, re.I)
              else "Target date" if re.search(r"target date|20[3-7]\d", t, re.I)
              else "Income allocation" if re.search(r"income", N or nm, re.I)
              else "Global macro & tactical" if re.search(r"macro|tactical|risk parity|all weather", t, re.I)
              else "Balanced")
        return done(ac, "Allocation", th)
    if re.search(r"managed futures|trend[- ]following|\bcta\b", t, re.I):
        return done(ac, "Managed futures", "Managed futures")
    if re.search(r"merger|arbitrage|event.driven", t, re.I):
        return done(ac, "Merger arb", "Merger arb")
    if re.search(r"long/short|long-short|market neutral|hedge|multi-strategy|absolute return|"
                 r"global macro|tail risk|alternative", t, re.I):
        return done(ac, "Long-short / hedged",
                    "Market neutral" if re.search(r"neutral", t, re.I)
                    else "Multi-strategy" if re.search(r"multi-strategy|hedge fund|absolute return|alternative", t, re.I)
                    else "Tail risk" if re.search(r"tail risk", t, re.I)
                    else "Global macro" if re.search(r"macro", t, re.I) else "Long-short equity")
    return done(ac, "Other alternatives", "Other alternatives")
