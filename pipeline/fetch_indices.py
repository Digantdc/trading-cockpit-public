"""Agent I — main-index constituents (US + Asia).

Fetches the constituent lists of each covered flagship index and writes
data/asia_indices.json as {index_name: [yfinance_symbol, ...]}. fetch_extras.py
merges these with the TradingView watchlists, so constituents get OHLCV history,
universe rows, region tags and a frontend filter entry.

Sources:
  S&P 500     TradingView scanner symbolset SYML:SP;SPX       (authoritative)
  Nasdaq 100  TradingView scanner symbolset SYML:NASDAQ;NDX   (authoritative)
  Dow 30      TradingView scanner symbolset SYML:DJ;DJI       (authoritative)
  KOSPI 200   en.wikipedia.org/wiki/KOSPI_200            (constituent table)
  Nikkei 225  en.wikipedia.org/wiki/Nikkei_225           (tyo2 template links)
  Taiwan 50   zh.wikipedia 0050 ETF page                 (twse.com.tw pdf links)
  Hang Seng   en.wikipedia.org/wiki/Hang_Seng_Index      (constituent table)
  Nifty 50 / Next 50 / Midcap 150 / Smallcap 250 (= Nifty 500 together)
              TradingView india scanner symbolsets SYML:NSE;NIFTY / NIFTYJR /
              NIFTYMIDCAP150 / NIFTYSMLCAP250            (authoritative)

The US benchmarks (IXIC/RUT excluded: no clean membership table and ~no overlap
with an S&P-500-based universe) are tracked as index levels on the Macro tab.

Resilience: each index has a minimum plausible count; a source that fails or
comes back too small keeps the previous run's list for that index (if any).
"""
import io
import json
import re
import ssl
import sys
import urllib.request
from pathlib import Path

import certifi
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
from common import fetch_with_retry

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")
CTX = ssl.create_default_context(cafile=certifi.where())

OUT_PATH = config.DATA_DIR / "asia_indices.json"

# index -> minimum plausible constituent count (guards against parse breakage)
MIN_COUNT = {"S&P_500": 400, "Nasdaq_100": 90, "Dow_30": 25,
             "KOSPI_200": 150, "Nikkei_225": 180, "Taiwan_50": 40, "Hang_Seng": 60,
             "Nifty_50": 45, "Nifty_Next_50": 45, "Nifty_Midcap_150": 140,
             "Nifty_Smallcap_250": 230}

# NSE sector indices (added 2026-07-25). Authoritative constituents from the
# TradingView india scanner (SYML:NSE;<code>), the same source as the Nifty caps
# above. These surface under "India" in the frontend market picker so the MA /
# Swing / Volume / High-Low tabs can be narrowed to one sector's companies. Codes
# mirror engine_macro.INSTRUMENTS. Display names use "_"; the frontend renders
# them with spaces. Bank Nifty is included as the banking-sector filter.
NSE_SECTOR_INDICES = [
    ("Nifty_IT", "CNXIT"), ("Nifty_Bank", "BANKNIFTY"),
    ("Nifty_Auto", "CNXAUTO"), ("Nifty_Pharma", "CNXPHARMA"),
    ("Nifty_FMCG", "CNXFMCG"), ("Nifty_Metal", "CNXMETAL"),
    ("Nifty_Energy", "CNXENERGY"), ("Nifty_Realty", "CNXREALTY"),
    ("Nifty_PSU_Bank", "CNXPSUBANK"), ("Nifty_Pvt_Bank", "NIFTYPVTBANK"),
    ("Nifty_Financial_Services", "CNXFINANCE"),
    ("Nifty_Infrastructure", "CNXINFRA"), ("Nifty_Media", "CNXMEDIA"),
]
MIN_COUNT.update({
    "Nifty_IT": 8, "Nifty_Bank": 10, "Nifty_Auto": 12, "Nifty_Pharma": 15,
    "Nifty_FMCG": 12, "Nifty_Metal": 12, "Nifty_Energy": 30, "Nifty_Realty": 8,
    "Nifty_PSU_Bank": 10, "Nifty_Pvt_Bank": 8, "Nifty_Financial_Services": 15,
    "Nifty_Infrastructure": 25, "Nifty_Media": 8,
})


def get(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})

    def _once():
        with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
            return r.read().decode("utf-8", errors="replace")

    return fetch_with_retry(_once, label=url)


SCANNER_URL = "https://scanner.tradingview.com/america/scan"


def _tv_index_members(symbolset: str) -> list[str]:
    """Authoritative index membership straight from TradingView's scanner
    (the real-time constituent set), per the TradingView/IBKR-only data rule.
    `symbolset` is TradingView's index component set, e.g. "SYML:SP;SPX". US
    tickers work as-is on yfinance once dots become dashes (BRK.B -> BRK-B)."""
    body = json.dumps({
        "columns": ["name"],
        "range": [0, 5000],
        "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
        "symbols": {"symbolset": [symbolset]},
        "markets": ["america"],
    }).encode()
    req = urllib.request.Request(
        SCANNER_URL, data=body,
        headers={"Content-Type": "application/json", "User-Agent": UA})

    def _once():
        with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
            return json.load(r)

    payload = fetch_with_retry(_once, label=symbolset)
    syms = [row["s"].split(":")[-1].upper().replace(".", "-")
            for row in payload.get("data", [])]
    return sorted({s for s in syms if s})


INDIA_SCANNER_URL = "https://scanner.tradingview.com/india/scan"


def _tv_india_members(symbolset: str) -> list[str]:
    """NSE index membership from TradingView's india scanner (authoritative,
    verified 2026-07-21: NIFTY=50, NIFTYJR=50, NIFTYMIDCAP150=150,
    NIFTYSMLCAP250=250). Returns store-form symbols (<NSE code>.NS).

    TV tickers encode both "&" and "-" as "_" (NSE:M_M is M&M, NSE:BAJAJ_AUTO
    is BAJAJ-AUTO). The store keys use the real NSE code, so every underscore
    name is disambiguated by probing both variants against the scanner —
    whichever quote exists is the real code. Must stay in step with the
    tv_ws_history.py seeder, which applies the same rule.
    """
    body = json.dumps({
        "columns": ["name"],
        "range": [0, 600],
        "symbols": {"symbolset": [symbolset]},
        "markets": ["india"],
    }).encode()
    req = urllib.request.Request(
        INDIA_SCANNER_URL, data=body,
        headers={"Content-Type": "application/json", "User-Agent": UA})

    def _once():
        with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
            return json.load(r)

    payload = fetch_with_retry(_once, label=symbolset)
    bases = sorted({row["s"].split(":")[-1].upper()
                    for row in payload.get("data", []) if row.get("s")})
    plain = [b for b in bases if "_" not in b]
    odd = [b for b in bases if "_" in b]
    resolved = {}
    if odd:
        cand = {b: [f"NSE:{b.replace('_', '&')}", f"NSE:{b.replace('_', '-')}"]
                for b in odd}
        probes = [t for lst in cand.values() for t in lst]
        body = json.dumps({"symbols": {"tickers": probes},
                           "columns": ["name"]}).encode()
        req = urllib.request.Request(
            INDIA_SCANNER_URL, data=body,
            headers={"Content-Type": "application/json", "User-Agent": UA})

        def _once2():
            with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
                return json.load(r)

        hits = {row["s"] for row in fetch_with_retry(
            _once2, label=f"{symbolset} odd-name probe").get("data", [])}
        for b, lst in cand.items():
            hit = next((t for t in lst if t in hits), None)
            resolved[b] = hit.split(":")[-1] if hit else b.replace("_", "-")
    return sorted(f"{resolved.get(b, b)}.NS" for b in plain + odd)


def nifty_50() -> list[str]:
    return _tv_india_members("SYML:NSE;NIFTY")


def nifty_next_50() -> list[str]:
    return _tv_india_members("SYML:NSE;NIFTYJR")


def nifty_midcap_150() -> list[str]:
    return _tv_india_members("SYML:NSE;NIFTYMIDCAP150")


def nifty_smallcap_250() -> list[str]:
    return _tv_india_members("SYML:NSE;NIFTYSMLCAP250")


def sp_500() -> list[str]:
    return _tv_index_members("SYML:SP;SPX")


def nasdaq_100() -> list[str]:
    return _tv_index_members("SYML:NASDAQ;NDX")


def dow_30() -> list[str]:
    return _tv_index_members("SYML:DJ;DJI")


def kospi_200() -> list[str]:
    html = get("https://en.wikipedia.org/wiki/KOSPI_200")
    for t in pd.read_html(io.StringIO(html), flavor="lxml"):
        cols = set(map(str, t.columns))
        if {"Company", "Symbol"} <= cols and len(t) >= MIN_COUNT["KOSPI_200"]:
            syms = t["Symbol"].astype(str).str.zfill(6)
            return sorted(f"{s}.KS" for s in syms if s.isdigit())
    raise RuntimeError("KOSPI 200 table not found")


def nikkei_225() -> list[str]:
    html = get("https://en.wikipedia.org/wiki/Nikkei_225")
    # components are {{tyo2|XXXX}} template links rendered as >XXXX</a>
    codes = re.findall(r'Template:Tyo2"\},"params":\{"1":\{"wt":"(\d{4})"', html)
    if not (MIN_COUNT["Nikkei_225"] <= len(set(codes)) <= 260):
        codes = re.findall(r">(\d{4})</a>", html)
    codes = sorted(set(codes))
    if not (MIN_COUNT["Nikkei_225"] <= len(codes) <= 260):
        raise RuntimeError(f"Nikkei parse suspicious: {len(codes)} codes")
    return [f"{c}.T" for c in codes]


def taiwan_50() -> list[str]:
    # 0050 ETF (tracks FTSE TWSE Taiwan 50) holdings on zh.wikipedia; each
    # holding links to the company's TWSE pdf: twse.com.tw/pdf/ch/2330_ch.pdf
    html = get("https://zh.wikipedia.org/wiki/"
               "%E5%85%83%E5%A4%A7%E5%8F%B0%E7%81%A3%E5%8D%93%E8%B6%8A50"
               "%E8%AD%89%E5%88%B8%E6%8A%95%E8%B3%87%E4%BF%A1%E8%A8%97%E5%9F%BA%E9%87%91")
    codes = sorted(set(re.findall(r"twse\.com\.tw/pdf/ch/(\d{4})_ch\.pdf", html)))
    if len(codes) < MIN_COUNT["Taiwan_50"]:
        raise RuntimeError(f"Taiwan 50 parse suspicious: {len(codes)} codes")
    return [f"{c}.TW" for c in codes]


def hang_seng() -> list[str]:
    html = get("https://en.wikipedia.org/wiki/Hang_Seng_Index")
    for t in pd.read_html(io.StringIO(html), flavor="lxml"):
        cols = set(map(str, t.columns))
        if {"Ticker", "Name"} <= cols and len(t) >= MIN_COUNT["Hang_Seng"]:
            out = []
            for tick in t["Ticker"].astype(str):        # "SEHK: 5"
                m = re.search(r"(\d+)", tick)
                if m:
                    out.append(f"{m.group(1).zfill(4)}.HK")
            return sorted(set(out))
    raise RuntimeError("Hang Seng table not found")


def main():
    prev = {}
    if OUT_PATH.exists():
        prev = json.loads(OUT_PATH.read_text())
    out = {}
    jobs = [("S&P_500", sp_500), ("Nasdaq_100", nasdaq_100), ("Dow_30", dow_30),
            ("KOSPI_200", kospi_200), ("Nikkei_225", nikkei_225),
            ("Taiwan_50", taiwan_50), ("Hang_Seng", hang_seng),
            ("Nifty_50", nifty_50), ("Nifty_Next_50", nifty_next_50),
            ("Nifty_Midcap_150", nifty_midcap_150),
            ("Nifty_Smallcap_250", nifty_smallcap_250)]
    # NSE sector indices via the same india scanner helper (default-arg binds the
    # symbolset per iteration so the closures don't all capture the last code)
    jobs += [(name, (lambda ss=f"SYML:NSE;{code}": _tv_india_members(ss)))
             for name, code in NSE_SECTOR_INDICES]
    for name, fn in jobs:
        try:
            syms = fn()
            if len(syms) < MIN_COUNT[name]:
                raise RuntimeError(f"only {len(syms)} constituents")
            out[name] = syms
            print(f"{name}: {len(syms)} constituents")
        except Exception as e:
            if name in prev:
                out[name] = prev[name]
                print(f"{name}: source failed ({e}) — kept previous "
                      f"{len(prev[name])} constituents")
            else:
                print(f"{name}: FAILED ({e}) — no previous list, skipping")
    OUT_PATH.write_text(json.dumps(out, indent=1))
    print(f"wrote {OUT_PATH} ({sum(len(v) for v in out.values())} symbols)")


if __name__ == "__main__":
    main()
