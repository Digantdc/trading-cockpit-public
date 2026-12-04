"""Nominal GDP and real-economy composition per market, from the World Bank.

WHY IT IS HERE. The sector boards can say what share of a country's LISTED
market a sector is. They could not say anything about the country's ECONOMY,
which is the more useful comparison: India's Information Technology sector is
~8% of the Nifty-500 tape but the IT-services industry is a low-single-digit
share of Indian GDP, and that gap is the whole point.

WHAT IS AND IS NOT COMPUTED HERE — read this before adding a "sector share of
GDP" column. GDP by industry is a NATIONAL-ACCOUNTS statistic on the ISIC/NIC
taxonomy. It does not crosswalk cleanly onto GICS-11: Consumer Discretionary
spans vehicle MANUFACTURING and retail TRADE, which are different ISIC
divisions; Financials includes insurance, which national accounts splits from
banking; and listed companies are a biased subset of any industry. So this
module ships two things and refuses to invent a third:

  1. NOMINAL GDP in current US dollars, one number per market. That lets the
     sector boards compute two ratios EXACTLY, from our own data:
        Cap/GDP = sector listed market cap / nominal GDP
        Rev/GDP = sector listed revenue    / nominal GDP
     Both are honest: no taxonomy is crossed, only a denominator added. The
     caveats that DO apply are stated on the columns — revenue is not value
     added (it double-counts along the supply chain), and a multinational's
     revenue is largely earned outside the country whose GDP is the divisor.

  2. The World Bank's own three-way value-added split (agriculture, industry
     incl. manufacturing, services) as REAL-ECONOMY CONTEXT, kept on its own
     taxonomy in its own panel and never merged into a GICS row.

SOURCE. World Bank Indicators API — free, no key, no per-request charge, so it
sits inside the "no usage-billed data" rule. Indicator ids and the vintage year
are carried in the output so the dashboard can print provenance.

TAIWAN is not a World Bank reporter (it is not a UN member). Its figure comes
from the Directorate-General of Budget, Accounting and Statistics and is
carried as a stated constant with its year — update it when DGBAS publishes.
"""
import json
import ssl
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
from common import fetch_with_retry

try:
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:                                # noqa: BLE001
    CTX = ssl.create_default_context()

OUT = config.DATA_DIR / "gdp.json"
WEB_OUT = config.WEB_DATA_DIR / "gdp.json"

# market key (markets.py)  ->  World Bank ISO-3
ISO3 = {
    "US": "USA", "India": "IND", "Japan": "JPN", "Korea": "KOR",
    "Hong Kong": "HKG", "Canada": "CAN", "Singapore": "SGP",
    # Europe, added with those four markets 2026-08-30 — without them Cap/GDP
    # and Rev/GDP were blank for a third of the country board.
    "UK": "GBR", "Germany": "DEU", "France": "FRA", "Switzerland": "CHE",
    "Netherlands": "NLD", "Italy": "ITA", "Spain": "ESP", "Sweden": "SWE",
    "Denmark": "DNK", "Norway": "NOR", "Poland": "POL", "Finland": "FIN",
    "Australia": "AUS",   # added 2026-09-07
    "China": "CHN",       # added 2026-09-07
}

# Taiwan: DGBAS national accounts, nominal GDP in current US$. The fallback
# only: 2026-11-06 the stated $855bn (a pre-print forecast) sat 7.7% under
# DGBAS's 2025 print (per-capita US$39,477 x 23.3M ~ $920bn, = TradingView
# ECONOMICS:TWGDP $920.6bn) and QA C14 blocked the publish. _taiwan() now
# follows the vendor's print as fetch_country_macro last saw it.
TAIWAN = {
    "gdp_usd": 920.6e9,
    "year": 2025,
    "source": "DGBAS (Taiwan) national accounts — not a World Bank reporter",
}
# Written by fetch_country_macro.reconcile_gdp(): the vendor's own Taiwan
# level and print date, captured BEFORE it pins the Gauges face to this file.
VENDOR = config.DATA_DIR / "gdp_vendor.json"


def _taiwan():
    """DGBAS level for Taiwan: the vendor's last print when it is at least as
    new as the stated constant (TradingView republishes DGBAS), else the
    constant. Both Macro faces then read this one number — Gauges is pinned
    to gdp.json for Taiwan — so a new print can never split them (C14)."""
    t = dict(TAIWAN)
    try:
        v = (json.loads(VENDOR.read_text()).get("markets") or {}).get("Taiwan") or {}
        lvl, asof = v.get("gdp_usd"), str(v.get("asof") or "")
        if lvl and asof[:4].isdigit() and int(asof[:4]) >= int(t["year"]):
            t = {"gdp_usd": float(lvl), "year": int(asof[:4]),
                 "source": "DGBAS national accounts via TradingView ECONOMICS:TWGDP"}
    except (OSError, ValueError):
        pass
    return t

INDICATORS = {
    "gdp_usd": "NY.GDP.MKTP.CD",          # GDP, current US$
    "va_agri": "NV.AGR.TOTL.ZS",          # agriculture, forestry, fishing, % of GDP
    "va_ind": "NV.IND.TOTL.ZS",           # industry incl. construction, % of GDP
    "va_manuf": "NV.IND.MANF.ZS",         # manufacturing, % of GDP
    "va_serv": "NV.SRV.TOTL.ZS",          # services, % of GDP
}

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/124 Safari/537.36"


def _wb(indicator, iso3s):
    """Most recent non-empty value per country for one indicator."""
    url = (f"https://api.worldbank.org/v2/country/{';'.join(iso3s)}"
           f"/indicator/{indicator}?format=json&per_page=200&mrnev=1")
    req = urllib.request.Request(url, headers={"User-Agent": UA})

    def _once():
        with urllib.request.urlopen(req, timeout=45, context=CTX) as r:
            return json.load(r)

    payload = fetch_with_retry(_once, label=f"World Bank {indicator}")
    if not isinstance(payload, list) or len(payload) < 2 or payload[1] is None:
        return {}
    out = {}
    for rec in payload[1]:
        iso = rec.get("countryiso3code")
        val = rec.get("value")
        if iso and val is not None:
            out[iso] = (float(val), rec.get("date"))
    return out


def build():
    iso3s = sorted(set(ISO3.values()))
    got = {}
    for field, ind in INDICATORS.items():
        try:
            got[field] = _wb(ind, iso3s)
            print(f"  {ind:18s} {len(got[field])}/{len(iso3s)} countries")
        except Exception as e:                   # noqa: BLE001
            print(f"  {ind:18s} FAILED ({type(e).__name__}: {e})")
            got[field] = {}

    markets = {}
    for mkey, iso in ISO3.items():
        rec = {"iso3": iso, "source": "World Bank Indicators API"}
        for field in INDICATORS:
            hit = got.get(field, {}).get(iso)
            if hit:
                rec[field] = round(hit[0], 4 if field != "gdp_usd" else 0)
                rec[field + "_year"] = hit[1]
        if "gdp_usd" not in rec:
            continue                             # never ship a market with no GDP
        rec["year"] = rec.get("gdp_usd_year")
        markets[mkey] = rec
    tw = _taiwan()
    markets["Taiwan"] = {"iso3": "TWN", "gdp_usd": tw["gdp_usd"],
                         "gdp_usd_year": str(tw["year"]),
                         "year": str(tw["year"]), "source": tw["source"],
                         "stated": True}

    env = {
        "as_of": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "indicators": INDICATORS,
        "method": (
            "Nominal GDP in current US dollars and the World Bank's three-way "
            "value-added split, most recent non-empty year per country "
            "(mrnev=1). Used by the sector boards ONLY as a denominator for "
            "Cap/GDP and Rev/GDP — no GICS-to-national-accounts crosswalk is "
            "performed anywhere, because none is defensible: Consumer "
            "Discretionary spans vehicle manufacturing and retail trade, which "
            "are different ISIC divisions. Taiwan is not a World Bank reporter "
            "and carries a stated DGBAS figure."),
        "markets": markets,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(env, indent=1))
    WEB_OUT.parent.mkdir(parents=True, exist_ok=True)
    WEB_OUT.write_text(json.dumps(env, separators=(",", ":")))
    print(f"  wrote {OUT.name} — {len(markets)} markets")
    for m, r in sorted(markets.items(), key=lambda kv: -kv[1]["gdp_usd"]):
        print(f"    {m:12s} ${r['gdp_usd']/1e12:6.2f}T  ({r.get('year')})")
    return env


def load():
    """Read the cache; empty dict if it has never been built."""
    if not OUT.exists():
        return {}
    try:
        return json.loads(OUT.read_text())
    except Exception:                            # noqa: BLE001
        return {}


if __name__ == "__main__":
    build()
