"""yfinance-symbol -> TradingView-ticker resolution, cached in data/tv_symbol_map.json.

Suffix rules are ported from web/app.js TV_SUFFIX (keep in sync). US symbols
(no suffix) carry no exchange information, so candidates are probed against the
TradingView scanner (NASDAQ/NYSE/AMEX) in batches; hits AND misses are cached
so reruns never re-probe.
"""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import tv_source

MAP_PATH = config.DATA_DIR / "tv_symbol_map.json"

SUFFIX_RULES = [  # ported from web/app.js TV_SUFFIX
    (".KS", lambda s: f"KRX:{s}"), (".KQ", lambda s: f"KRX:{s}"),
    (".TWO", lambda s: f"TPEX:{s}"), (".TW", lambda s: f"TWSE:{s}"),
    (".T", lambda s: f"TSE:{s}"), (".HK", lambda s: f"HKEX:{int(s)}"),
    (".NS", lambda s: f"NSE:{s}"), (".BO", lambda s: f"BSE:{s}"),
    (".AS", lambda s: f"EURONEXT:{s}"), (".ST", lambda s: f"OMXSTO:{s.replace('-', '_')}"),
    (".L", lambda s: f"LSE:{s}"), (".TO", lambda s: f"TSX:{s.replace('-', '.')}"),
    (".V", lambda s: f"TSXV:{s}"), (".SI", lambda s: f"SGX:{s}"),
    # Europe (2026-08-30). ".PA" must be listed before ".AS" is irrelevant (both
    # map to EURONEXT) but ".DE"/".SW" are distinct books and get their own.
    (".DE", lambda s: f"XETR:{s}"), (".PA", lambda s: f"EURONEXT:{s}"),
    (".SW", lambda s: f"SIX:{s}"),
    (".MI", lambda s: f"MIL:{s}"), (".MC", lambda s: f"BME:{s}"),
    (".CO", lambda s: f"OMXCOP:{s.replace('-', '_')}"),
    (".HE", lambda s: f"OMXHEX:{s.replace('-', '_')}"),
    (".OL", lambda s: f"OSL:{s}"), (".WA", lambda s: f"GPW:{s}"),
    # Australia (2026-09-07). ASX codes are plain alphanumerics with no class
    # separator of any kind, so this needs no replace() unlike the Nordics,
    # Canada or the NSE. ".AX" cannot collide with ".AS" (Amsterdam) — the
    # match is on the full suffix, not a prefix.
    (".AX", lambda s: f"ASX:{s}"),
    # China A-shares 2026-09-07. Numeric codes, no class separator.
    (".SS", lambda s: f"SSE:{s}"), (".SZ", lambda s: f"SZSE:{s}"),
]
SPECIAL = {"^GSPC": ["SP:SPX", "TVC:SPX"], "^VIX": ["CBOE:VIX"]}
US_EXCHANGES = ("NASDAQ", "NYSE", "AMEX", "CBOE", "OTC")   # CBOE = Cboe-listed ETFs/stocks, OTC = ADRs


def candidates(sym):
    if sym in SPECIAL:
        return list(SPECIAL[sym])
    for suf, fmt in SUFFIX_RULES:
        if sym.endswith(suf):
            try:
                cands = [fmt(sym[: -len(suf)])]
            except ValueError:      # e.g. non-numeric .HK code
                return []
            # NSE codes may contain & or - (M&M, BAJAJ-AUTO); TV encodes both
            # as _ — probe the underscore variant too, scanner picks the winner
            if suf == ".NS" and ("&" in cands[0] or "-" in cands[0].split(":")[1]):
                cands.append(cands[0].replace("&", "_").replace("-", "_"))
            return cands
    base = sym.replace("-", ".")    # BRK-B -> BRK.B
    return [f"{ex}:{base}" for ex in US_EXCHANGES]


def resolve(symbols, batch=400):
    """{yf_symbol: tv_ticker} for every symbol the scanner recognizes."""
    cache = (json.loads(MAP_PATH.read_text()) if MAP_PATH.exists()
             else {"map": {}, "unresolved": []})
    known, unresolved = cache["map"], set(cache["unresolved"])

    todo = [s for s in symbols if s not in known and s not in unresolved]
    if todo:
        cand = {s: candidates(s) for s in todo}
        probes = [t for lst in cand.values() for t in lst]
        found = set()
        for i in range(0, len(probes), batch):
            found |= set(tv_source.scan(probes[i:i + batch], columns=("name", "close")))
            time.sleep(0.5)
        for s, lst in cand.items():
            hit = next((t for t in lst if t in found), None)
            if hit:
                known[s] = hit
            else:
                unresolved.add(s)
        MAP_PATH.write_text(json.dumps(
            {"map": known, "unresolved": sorted(unresolved)}, indent=1))
        print(f"tv_map: probed {len(todo)} new symbols -> "
              f"{sum(1 for s in cand if s in known)} resolved, "
              f"{sum(1 for s in cand if s in unresolved)} unresolved")
    return {s: known[s] for s in symbols if s in known}
