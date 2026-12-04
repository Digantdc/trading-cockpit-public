"""Agent D — data pipeline.

Fetches ~10y of daily auto-adjusted OHLCV for all current S&P 500 constituents
plus benchmark symbols, the constituent universe (name/sector/industry) from
Wikipedia, and best-effort next earnings dates from yfinance.

Outputs (see SPEC.md):
  data/ohlcv.parquet       long format: symbol,date,open,high,low,close,volume
  data/benchmarks.parquet  same format for config.BENCHMARK_SYMBOLS
  data/universe.csv        symbol,name,sector,industry,earnings_date
  data/meta.json           {as_of, n_symbols, date_min, date_max,
                            failed_symbols, generated_at}
"""
import datetime as dt
import io
import json
import ssl
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import certifi
import pandas as pd
import yfinance as yf

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common

WIKI_URL = "https://en.wikipedia.org/wiki/List_of_S%26P_500_companies"
CHUNK_SIZE = 100
EARNINGS_BUDGET_SEC = 8 * 60
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


# ---------------------------------------------------------------- helpers

def with_retry(fn, tries=4, base_delay=3, label=""):
    """Call fn(); on exception retry with exponential backoff."""
    for attempt in range(tries):
        try:
            return fn()
        except Exception as e:
            if attempt == tries - 1:
                raise
            wait = base_delay * (2 ** attempt)
            print(f"  retry {label or fn}: {type(e).__name__}: {e} — "
                  f"sleeping {wait}s (attempt {attempt + 1}/{tries})")
            time.sleep(wait)


# ---------------------------------------------------------------- constituents

def fetch_constituents() -> pd.DataFrame:
    """Scrape current S&P 500 constituents from Wikipedia.

    Returns DataFrame with columns symbol (yfinance dash form), name,
    sector, industry.
    """
    ctx = ssl.create_default_context(cafile=certifi.where())

    def _get():
        req = urllib.request.Request(WIKI_URL, headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=30, context=ctx) as r:
            return r.read().decode("utf-8")

    html = with_retry(_get, label="wikipedia")
    tables = pd.read_html(io.StringIO(html))
    table = None
    for t in tables:
        cols = set(map(str, t.columns))
        if {"Symbol", "Security", "GICS Sector", "GICS Sub-Industry"} <= cols:
            table = t
            break
    if table is None:
        raise RuntimeError("constituents table not found on Wikipedia page")
    df = pd.DataFrame({
        "symbol": table["Symbol"].astype(str).str.strip().str.replace(".", "-", regex=False),
        "name": table["Security"].astype(str).str.strip(),
        "sector": table["GICS Sector"].astype(str).str.strip(),
        "industry": table["GICS Sub-Industry"].astype(str).str.strip(),
    })
    df = df.drop_duplicates(subset="symbol").reset_index(drop=True)
    if len(df) < 480:
        raise RuntimeError(f"only {len(df)} constituents scraped — page layout changed?")
    print(f"constituents scraped: {len(df)}")
    return df


# ---------------------------------------------------------------- OHLCV

def _wide_to_long(wide: pd.DataFrame, symbols: list[str]):
    """Stack a group_by='ticker' wide frame into long rows; return (frames, missing)."""
    frames, missing = [], []
    if wide is None or wide.empty:
        return frames, list(symbols)
    if not isinstance(wide.columns, pd.MultiIndex):
        # single-ticker fallback: columns are plain fields
        wide = pd.concat({symbols[0]: wide}, axis=1)
    have = set(wide.columns.get_level_values(0))
    for sym in symbols:
        if sym not in have:
            missing.append(sym)
            continue
        sub = wide[sym].rename(columns=str.lower)
        keep = [c for c in ("open", "high", "low", "close", "volume") if c in sub.columns]
        sub = sub[keep].dropna(how="all")
        sub = sub[sub["close"].notna()]
        if sub.empty:
            missing.append(sym)
            continue
        idx = sub.index
        if getattr(idx, "tz", None) is not None:
            idx = idx.tz_localize(None)
        sub = sub.copy()
        sub.index = pd.to_datetime(idx).normalize()
        sub = sub.reset_index()
        sub.columns = ["date"] + keep
        sub.insert(0, "symbol", sym)
        frames.append(sub[["symbol", "date", "open", "high", "low", "close", "volume"]])
    return frames, missing


def download_ohlcv(symbols: list[str], label: str):
    """Download 10y daily bars in chunks; returns (long_df, failed_symbols)."""
    frames, retry_pool = [], []
    chunks = [symbols[i:i + CHUNK_SIZE] for i in range(0, len(symbols), CHUNK_SIZE)]
    for ci, chunk in enumerate(chunks, 1):
        print(f"[{label}] chunk {ci}/{len(chunks)} ({len(chunk)} tickers)...")
        try:
            wide = with_retry(
                lambda c=chunk: yf.download(
                    c, period=f"{config.HISTORY_YEARS}y", interval="1d",
                    auto_adjust=True, group_by="ticker", threads=True,
                    progress=False),
                tries=3, base_delay=10, label=f"{label} chunk {ci}")
        except Exception as e:
            print(f"  chunk {ci} failed outright ({e}); will retry symbols individually")
            retry_pool.extend(chunk)
            continue
        got, missing = _wide_to_long(wide, chunk)
        frames.extend(got)
        retry_pool.extend(missing)

    # second pass: retry stragglers one at a time
    failed = []
    if retry_pool:
        print(f"[{label}] retrying {len(retry_pool)} symbols individually: {retry_pool}")
        for sym in retry_pool:
            try:
                time.sleep(1)
                wide = with_retry(
                    lambda s=sym: yf.download(
                        s, period=f"{config.HISTORY_YEARS}y", interval="1d",
                        auto_adjust=True, group_by="ticker", threads=False,
                        progress=False),
                    tries=3, base_delay=5, label=sym)
                got, missing = _wide_to_long(wide, [sym])
                if got:
                    frames.extend(got)
                else:
                    failed.append(sym)
            except Exception as e:
                print(f"  {sym} failed for good: {e}")
                failed.append(sym)

    if not frames:
        raise RuntimeError(f"[{label}] no data downloaded at all")
    long_df = pd.concat(frames, ignore_index=True)
    long_df = long_df.sort_values(["symbol", "date"]).reset_index(drop=True)
    long_df = long_df.drop_duplicates(subset=["symbol", "date"], keep="last")
    return long_df, failed


# ---------------------------------------------------------------- earnings

def _next_earnings(sym: str, today: dt.date) -> str:
    """Next upcoming earnings date for sym, ISO string or ''."""
    last_err = None
    for attempt in range(2):
        try:
            cal = yf.Ticker(sym).calendar
            dates = []
            if isinstance(cal, dict):
                dates = cal.get("Earnings Date") or []
            elif isinstance(cal, pd.DataFrame) and "Earnings Date" in cal.index:
                dates = [d for d in pd.to_datetime(cal.loc["Earnings Date"]).dt.date]
            ups = sorted(
                d.date() if isinstance(d, dt.datetime) else d
                for d in dates
                if isinstance(d, (dt.date, dt.datetime)))
            ups = [d for d in ups if d >= today]
            return ups[0].isoformat() if ups else ""
        except Exception as e:
            last_err = e
            time.sleep(2)
    return ""


def fetch_earnings(symbols: list[str]) -> dict:
    """Best-effort next-earnings map; hard-capped at EARNINGS_BUDGET_SEC."""
    out = {s: "" for s in symbols}
    today = dt.date.today()
    t0 = time.time()
    try:
        with ThreadPoolExecutor(max_workers=12) as ex:
            futs = {ex.submit(_next_earnings, s, today): s for s in symbols}
            try:
                for fut in as_completed(futs, timeout=EARNINGS_BUDGET_SEC):
                    sym = futs[fut]
                    try:
                        out[sym] = fut.result()
                    except Exception:
                        out[sym] = ""
            except TimeoutError:
                pending = sum(1 for f in futs if not f.done())
                print(f"earnings phase hit {EARNINGS_BUDGET_SEC}s budget; "
                      f"skipping {pending} remaining symbols")
            finally:
                ex.shutdown(wait=False, cancel_futures=True)
    except Exception as e:
        print(f"earnings phase aborted safely: {type(e).__name__}: {e}")
    n = sum(1 for v in out.values() if v)
    print(f"earnings dates found for {n}/{len(symbols)} symbols "
          f"in {time.time() - t0:.0f}s")
    return out


# ---------------------------------------------------------------- main

def main():
    t_start = time.time()
    config.DATA_DIR.mkdir(parents=True, exist_ok=True)

    # 1. constituents ------------------------------------------------------
    uni = fetch_constituents()
    symbols = uni["symbol"].tolist()

    # 2. OHLCV -------------------------------------------------------------
    ohlcv, failed = download_ohlcv(symbols, "sp500")
    print(f"ohlcv: {ohlcv['symbol'].nunique()} symbols, {len(ohlcv):,} rows, "
          f"failed={failed}")

    # 3. benchmarks --------------------------------------------------------
    bench, bench_failed = download_ohlcv(config.BENCHMARK_SYMBOLS, "benchmarks")
    if bench_failed:
        raise RuntimeError(f"benchmark symbols failed: {bench_failed}")

    # 4. earnings (best-effort, can never crash the run) --------------------
    ok_symbols = sorted(ohlcv["symbol"].unique())
    try:
        earnings = fetch_earnings(ok_symbols)
    except Exception as e:                       # belt and braces
        print(f"earnings phase swallowed: {e}")
        earnings = {}

    # 5. write outputs ------------------------------------------------------
    ohlcv.to_parquet(config.OHLCV_PARQUET, index=False)
    bench.to_parquet(config.BENCHMARKS_PARQUET, index=False)

    uni_ok = uni[uni["symbol"].isin(ok_symbols)].copy()
    uni_ok["earnings_date"] = uni_ok["symbol"].map(lambda s: earnings.get(s, ""))
    uni_ok = uni_ok.sort_values("symbol")
    uni_ok.to_csv(config.UNIVERSE_CSV, index=False,
                  columns=["symbol", "name", "sector", "industry", "earnings_date"])

    as_of = str(ohlcv["date"].max())[:10]
    meta = {
        "as_of": as_of,
        "n_symbols": int(ohlcv["symbol"].nunique()),
        "date_min": str(ohlcv["date"].min())[:10],
        "date_max": str(ohlcv["date"].max())[:10],
        "failed_symbols": sorted(failed),
        "generated_at": dt.datetime.now().isoformat(timespec="seconds"),
    }
    config.META_JSON.write_text(json.dumps(meta, indent=2))
    print(f"meta.json: {meta}")

    # 6. QC -----------------------------------------------------------------
    print("\n=== QC ===")
    bars = ohlcv.groupby("symbol").size()
    n_deep = int((bars >= 1000).sum())
    print(f"symbols with >=1000 bars: {n_deep} (need >=480)")
    assert n_deep >= 480, f"only {n_deep} symbols with >=1000 bars"

    # NOTE: threshold is 1500 (not the full ~2515 bars of 10y) because XLC
    # incepted Jun 2018 (~2020 bars max) and XLRE late 2015; a strict 10y
    # requirement is unsatisfiable for them.
    bbars = bench.groupby("symbol").size()
    for s in config.BENCHMARK_SYMBOLS:
        assert s in bbars.index, f"benchmark {s} missing"
        assert bbars[s] >= 1500, f"benchmark {s} has only {bbars[s]} bars"
    print(f"benchmarks: all {len(config.BENCHMARK_SYMBOLS)} present, "
          f"bars {int(bbars.min())}-{int(bbars.max())} (need >=1500)")

    today = dt.date.today()
    staleness = (today - dt.date.fromisoformat(as_of)).days
    print(f"last bar {as_of} — {staleness} calendar days old (need <=5)")
    assert staleness <= 5, f"data stale: last bar {as_of}"

    n_uni = len(pd.read_csv(config.UNIVERSE_CSV))
    print(f"universe.csv rows: {n_uni} vs ohlcv symbols: {meta['n_symbols']}")
    assert n_uni == meta["n_symbols"], "universe row count mismatch"

    n_earn = int((uni_ok["earnings_date"].astype(str).str.len() > 0).sum())
    print(f"symbols with earnings_date: {n_earn}/{n_uni} "
          f"({n_earn / n_uni * 100:.1f}%)")

    # 7. verify common.py loaders -------------------------------------------
    print("\n=== common.py verification ===")
    panel = common.load_panel()
    print(f"load_panel: {len(panel)} symbols")
    b = common.load_benchmarks()
    print(f"load_benchmarks: {len(b)} symbols")
    reg = common.build_regime()
    print(f"build_regime last row:\n{reg.tail(1)}")
    current = common.regime_on(reg, pd.Timestamp(as_of))
    print(f"current regime: {current}")

    print(f"\nALL QC PASSED — total runtime {time.time() - t_start:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
