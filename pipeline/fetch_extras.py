"""Extend the stored universe with every equity from the TradingView watchlists.

Runs AFTER fetch_data.py: appends watchlist-only symbols to ohlcv.parquet and
universe.csv, and tags every symbol with its watchlist memberships + region.
The frontend map (web/data/watchlists.json) is owned by make_watchlists.py.
"""
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
from watchlists import parse_all

RETRY_SUFFIX = {".KS": ".KQ", ".TW": ".TWO"}

# yfinance returns no usable shortName for these KOSDAQ listings (garbage
# "SYMBOL,0P000...,NNN" strings) — hand-mapped identity
NAME_FIX = {
    "039030.KS": ("EO Technics", "Technology", "Semiconductor Equipment & Materials"),
    "089030.KS": ("Techwing", "Technology", "Semiconductor Equipment & Materials"),
    "095340.KS": ("ISC Co", "Technology", "Semiconductor Equipment & Materials"),
    "222800.KS": ("Simmtech", "Technology", "Semiconductor Equipment & Materials"),
    "357780.KS": ("Soulbrain", "Technology", "Semiconductor Equipment & Materials"),
    "403870.KS": ("HPSP", "Technology", "Semiconductor Equipment & Materials"),
}


def region_of(sym: str) -> str:
    for suf, reg in ((".KS", "Korea"), (".KQ", "Korea"), (".TW", "Taiwan"),
                     (".TWO", "Taiwan"), (".T", "Japan"), (".HK", "Hong Kong"),
                     (".NS", "India"), (".BO", "India"), (".AS", "Europe"),
                     (".ST", "Europe"), (".L", "Europe"), (".TO", "Canada"),
                     (".V", "Canada"), (".SI", "Singapore")):
        if sym.endswith(suf):
            return reg
    return "US"


def download_long(symbols, period="10y"):
    frames = []
    got = set()
    for chunk_start in range(0, len(symbols), 50):
        chunk = symbols[chunk_start:chunk_start + 50]
        data = yf.download(chunk, period=period, interval="1d", auto_adjust=True,
                           group_by="ticker", threads=True, progress=False)
        for s in chunk:
            try:
                df = data[s].dropna(how="all") if len(chunk) > 1 else data.dropna(how="all")
            except KeyError:
                continue
            if df.empty or df["Close"].dropna().empty:
                continue
            out = df.reset_index()
            out.columns = [c.lower() for c in out.columns]
            out = out.rename(columns={"index": "date"})[
                ["date", "open", "high", "low", "close", "volume"]].dropna(subset=["close"])
            out.insert(0, "symbol", s)
            frames.append(out)
            got.add(s)
    return frames, got


def main():
    t0 = time.time()
    lists, _alts = parse_all(verbose=False)
    # Asia main-index constituents (fetch_indices.py) ride the same machinery
    idx_path = config.DATA_DIR / "asia_indices.json"
    index_lists = json.loads(idx_path.read_text()) if idx_path.exists() else {}
    lists.update(index_lists)
    long = pd.read_parquet(config.OHLCV_PARQUET)
    uni = pd.read_csv(config.UNIVERSE_CSV, dtype={"symbol": str})
    have = set(long["symbol"].unique())

    wanted = sorted({s for syms in lists.values() for s in syms})
    extras = [s for s in wanted if s not in have]
    print(f"watchlist symbols: {len(wanted)} | already stored: {len(wanted)-len(extras)} "
          f"| to fetch: {len(extras)}")

    frames, got = download_long(extras)
    # retry Korean KOSDAQ / Taiwan OTC variants
    misses = [s for s in extras if s not in got]
    retries = {s: s[: s.rfind(".")] + RETRY_SUFFIX[s[s.rfind("."):]]
               for s in misses if s[s.rfind("."):] in RETRY_SUFFIX}
    if retries:
        rframes, rgot = download_long(list(retries.values()))
        frames += rframes
        remap = {v: k for k, v in retries.items()}
        for f in rframes:
            alt = f["symbol"].iloc[0]
            got.add(remap.get(alt, alt))
        # membership map must use the symbol that actually has data
        for orig, alt in retries.items():
            if alt in rgot:
                for name, syms in lists.items():
                    lists[name] = [alt if x == orig else x for x in syms]
    failed = sorted(set(extras) - got - set(retries))
    print(f"fetched: {len(got)} | failed: {len(failed)} {failed[:15]}")

    if frames:
        add = pd.concat(frames, ignore_index=True)
        add["date"] = pd.to_datetime(add["date"]).dt.tz_localize(None)
        long = pd.concat([long, add], ignore_index=True)
        long = long.drop_duplicates(subset=["symbol", "date"], keep="last")
        long.to_parquet(config.OHLCV_PARQUET, index=False)

    stored = set(long["symbol"].unique())

    # ---- names/sectors for new symbols (best effort)
    new_syms = sorted(stored - set(uni["symbol"]))
    def info_row(s):
        try:
            info = yf.Ticker(s).info
            return {"symbol": s, "name": info.get("shortName") or s,
                    "sector": info.get("sector") or "", "industry": info.get("industry") or "",
                    "earnings_date": ""}
        except Exception:
            return {"symbol": s, "name": s, "sector": "", "industry": "", "earnings_date": ""}
    if new_syms:
        with ThreadPoolExecutor(max_workers=12) as ex:
            rows = list(ex.map(info_row, new_syms))
        uni = pd.concat([uni, pd.DataFrame(rows)], ignore_index=True)

    # ---- membership + region tags for every symbol
    memb = {}
    for name, syms in lists.items():
        for s in syms:
            if s in stored:
                memb.setdefault(s, []).append(name)
    uni["lists"] = uni["symbol"].map(lambda s: "|".join(memb.get(s, [])))
    uni["region"] = uni["symbol"].map(region_of)
    for s, (nm, sec, ind) in NAME_FIX.items():
        m = uni["symbol"] == s
        uni.loc[m, ["name", "sector", "industry"]] = [nm, sec, ind]
    uni = uni.drop_duplicates(subset=["symbol"]).sort_values("symbol")
    uni.to_csv(config.UNIVERSE_CSV, index=False)

    # ---- frontend watchlist map now owned by make_watchlists.py (runs
    # unconditionally in run_all.sh); rebuild here off the store just written
    import make_watchlists
    make_watchlists.main()

    meta = json.loads(config.META_JSON.read_text())
    meta["n_symbols"] = int(long["symbol"].nunique())
    meta["watchlist_extras"] = len(new_syms)
    meta["failed_watchlist_symbols"] = failed
    config.META_JSON.write_text(json.dumps(meta, indent=2))

    print(f"universe now {meta['n_symbols']} symbols "
          f"({uni['region'].value_counts().to_dict()})")
    print(f"runtime {time.time()-t0:.0f}s")


if __name__ == "__main__":
    main()
