"""M-028 universe: the 22 Cockpit markets and every candidate TradingView series per market.

One place for the symbols the inventory checks today and the model will read later. Candidates are in
preference order; the inventory picks the deepest one on disk. Pseudo-symbol 'FXS:<CCY>' is engine_fx's
data/fx_series.parquet column (value = units of CCY per USD).

FX orientation: 'usd_per_ccy' (EURUSD, AUDUSD, GBPUSD, TVC currency indexes EXY/BXY/AXY/SXY/JXY, all
proportional to USD per unit — checked 2026-10-19: ratio to 100×rate within ±0.3 %, monthly return corr ≥ 0.999)
or 'ccy_per_usd' (USDxxx pairs, FXS:*).
"""
from __future__ import annotations

# (market, world_cap by_exchange key, ECONOMICS iso, currency)
_BASE = [
    ("US", "US", "USD"), ("India", "IN", "INR"), ("Japan", "JP", "JPY"), ("Korea", "KR", "KRW"),
    ("Hong Kong", "HK", "HKD"), ("Taiwan", "TW", "TWD"), ("Canada", "CA", "CAD"), ("Singapore", "SG", "SGD"),
    ("UK", "GB", "GBP"), ("Germany", "DE", "EUR"), ("France", "FR", "EUR"), ("Switzerland", "CH", "CHF"),
    ("Netherlands", "NL", "EUR"), ("Italy", "IT", "EUR"), ("Spain", "ES", "EUR"), ("Sweden", "SE", "SEK"),
    ("Denmark", "DK", "DKK"), ("Norway", "NO", "NOK"), ("Poland", "PL", "PLN"), ("Finland", "FI", "EUR"),
    ("Australia", "AU", "AUD"), ("China", "CN", "CNY"),
]

# Local composite candidates (price index unless flagged in TOTAL_RETURN).
IDX = {
    "US": ["TVC:SPX", "SP:SPX"],
    "India": ["NSE:NIFTY"],
    "Japan": ["TVC:NI225"],
    "Korea": ["TVC:KOSPI", "KRX:KOSPI"],
    "Hong Kong": ["HSI:HSI", "TVC:HSI"],
    "Taiwan": ["TWSE:TAIEX", "TWSE:IX0001"],
    "Canada": ["TSX:TSX"],
    "Singapore": ["TVC:STI"],
    "UK": ["FTSE:UKX"],
    "Germany": ["XETR:DAX"],
    "France": ["EURONEXT:PX1"],
    "Switzerland": ["SIX:SMI"],
    "Netherlands": ["EURONEXT:AEX"],
    "Italy": ["INDEX:FTSEMIB"],
    "Spain": ["BME:IBC"],
    "Sweden": ["OMXSTO:OMXS30"],
    "Denmark": ["OMXCOP:OMXC25"],
    "Norway": ["OSL:OBX"],
    "Poland": ["GPW:WIG20"],
    "Finland": ["OMXHEX:OMXH25"],
    "Australia": ["ASX:XJO"],
    "China": ["SSE:000300", "SSE:000001"],
}
TOTAL_RETURN = {"XETR:DAX", "OSL:OBX"}          # performance indexes: dividends reinvested

FX_EUR = [("FX_IDC:EURUSD", "usd_per_ccy"), ("TVC:EXY", "usd_per_ccy"), ("FXS:EUR", "ccy_per_usd")]
FX = {
    "US": [],
    "India": [("FX_IDC:USDINR", "ccy_per_usd"), ("FXS:INR", "ccy_per_usd")],
    "Japan": [("FX_IDC:USDJPY", "ccy_per_usd"), ("TVC:JXY", "usd_per_ccy"), ("FXS:JPY", "ccy_per_usd")],
    "Korea": [("FX_IDC:USDKRW", "ccy_per_usd"), ("FXS:KRW", "ccy_per_usd")],
    "Hong Kong": [("FX_IDC:USDHKD", "ccy_per_usd"), ("FXS:HKD", "ccy_per_usd")],
    "Taiwan": [("FX_IDC:USDTWD", "ccy_per_usd"), ("FXS:TWD", "ccy_per_usd")],
    "Canada": [("FX_IDC:USDCAD", "ccy_per_usd"), ("FXS:CAD", "ccy_per_usd")],
    "Singapore": [("FX_IDC:USDSGD", "ccy_per_usd"), ("FXS:SGD", "ccy_per_usd")],
    "UK": [("FX_IDC:GBPUSD", "usd_per_ccy"), ("TVC:BXY", "usd_per_ccy"), ("FXS:GBP", "ccy_per_usd")],
    "Germany": FX_EUR, "France": FX_EUR, "Netherlands": FX_EUR, "Italy": FX_EUR, "Spain": FX_EUR,
    "Finland": FX_EUR,
    "Switzerland": [("FX_IDC:USDCHF", "ccy_per_usd"), ("TVC:SXY", "usd_per_ccy"), ("FXS:CHF", "ccy_per_usd")],
    "Sweden": [("FX_IDC:USDSEK", "ccy_per_usd"), ("FXS:SEK", "ccy_per_usd")],
    "Denmark": [("FX_IDC:USDDKK", "ccy_per_usd"), ("FXS:DKK", "ccy_per_usd")],
    "Norway": [("FX_IDC:USDNOK", "ccy_per_usd"), ("FXS:NOK", "ccy_per_usd")],
    "Poland": [("FX_IDC:USDPLN", "ccy_per_usd"), ("FXS:PLN", "ccy_per_usd")],
    "Australia": [("FX_IDC:AUDUSD", "usd_per_ccy"), ("TVC:AXY", "usd_per_ccy"), ("FXS:AUD", "ccy_per_usd")],
    "China": [("FX_IDC:USDCNY", "ccy_per_usd"), ("FX_IDC:USDCNH", "ccy_per_usd"), ("FXS:CNY", "ccy_per_usd")],
}

# US-listed bridge ETF (USD). None of these maps exists on the platform today (no `etf_bridge` in the atlas,
# no country ETF in world_cap.json); on disk: SPY, EWA, EWS, INDA only. Exchange prefixes as TradingView prints
# them (NYSE Arca = AMEX, Cboe BZX = CBOE); the three CBOE ones are unverified.
ETF = {
    "US": "AMEX:SPY", "India": "AMEX:INDA", "Japan": "AMEX:EWJ", "Korea": "AMEX:EWY", "Hong Kong": "AMEX:EWH",
    "Taiwan": "AMEX:EWT", "Canada": "AMEX:EWC", "Singapore": "AMEX:EWS", "UK": "AMEX:EWU", "Germany": "AMEX:EWG",
    "France": "AMEX:EWQ", "Switzerland": "AMEX:EWL", "Netherlands": "AMEX:EWN", "Italy": "AMEX:EWI",
    "Spain": "AMEX:EWP", "Sweden": "AMEX:EWD", "Denmark": "CBOE:EDEN", "Norway": "CBOE:ENOR",
    "Poland": "AMEX:EPOL", "Finland": "CBOE:EFNL", "Australia": "AMEX:EWA", "China": "NASDAQ:MCHI",
}
ETF_ALT = {"China": ["AMEX:FXI"]}

# Sovereign tenors. Norway has no 2Y on TradingView (store holds NO01Y/NO03Y/NO05Y/NO10Y).
Y2 = {m: [f"TVC:{iso}02Y"] for m, iso, _ in _BASE}
Y2["Norway"] = ["TVC:NO03Y", "TVC:NO01Y"]
Y10 = {m: [f"TVC:{iso}10Y"] for m, iso, _ in _BASE}
Y3M = {"US": ["TVC:US03MY"], "Singapore": ["TVC:SG03MY"], "India": ["TVC:IN03MY"], "Japan": ["TVC:JP03MY"]}

# Monthly / event ECONOMICS series (TradingView ECONOMICS feed via data/macro_history.parquet).
CPI = {m: [f"ECONOMICS:{iso}IRYY"] for m, iso, _ in _BASE}
CPI["India"] = ["ECONOMICS:INIRYY", "ECONOMICS:INCPI"]
POL = {m: [f"ECONOMICS:{iso}INTR"] for m, iso, _ in _BASE}
TOT = {m: [f"ECONOMICS:{iso}TOT"] for m, iso, _ in _BASE}

MARKETS = [
    {"market": m, "iso": iso, "ccy": ccy, "idx": IDX[m], "fx": FX[m], "etf": ETF[m],
     "etf_alt": ETF_ALT.get(m, []), "y2": Y2[m], "y10": Y10[m], "y3m": Y3M.get(m, []),
     "cpi": CPI[m], "pol": POL[m], "tot": TOT[m]}
    for m, iso, ccy in _BASE
]
MARKET_NAMES = [r["market"] for r in MARKETS]

# Global commodity legs for a terms-of-trade construct (all deep on disk in xasset_history).
COMMODITIES = ["NYMEX:CL1!", "ICEEUR:BRN1!", "NYMEX:NG1!", "COMEX:HG1!", "COMEX:GC1!", "CBOT:ZS1!",
               "CBOT:ZW1!", "CBOT:ZC1!", "BCOM"]
