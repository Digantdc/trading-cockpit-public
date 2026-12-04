"""TradingView anonymous-websocket deep-history puller (India).

Exists because most NSE sector indices (CNXAUTO, CNXPHARMA, CNXMETAL, ...) are
NOT served by the scanner API (scanner.tradingview.com) -- only the streaming
chart websocket carries them. This is also the general TV-only deep-history
seeder: unlike fetch_today_tv.py (scanner API, one current bar, whole
universe, ~8s), this pulls thousands of daily bars per symbol over a
websocket session, at deliberately low concurrency so it stays anonymous and
polite. Protocol (auth token, adjustment=splits, heartbeat echo,
series_completed terminator) is lifted verbatim from the working prototype at
<scratchpad>/ws_test.py.

CLI:
  --patch-india-macro [--bars N]   nightly-safe: pulls INDIA_MACRO_TICKERS
                                    (default 10 bars) and upserts into
                                    data/macro_series.parquet. Never raises;
                                    exits 0 with a WARN line on partial
                                    failure so it can sit in run_all.sh.
  --tickers A,B,C --bars N --out F.parquet   ad-hoc pull to a parquet file.
"""
import argparse
import asyncio
import datetime as dt
import json
import random
import re
import ssl
import string
import sys
import time
from pathlib import Path

import certifi
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common

CTX = ssl.create_default_context(cafile=certifi.where())
WS = "wss://data.tradingview.com/socket.io/websocket?from=chart%2F&type=chart"

MACRO_PARQUET = config.DATA_DIR / "macro_series.parquet"

# NSE sector/breadth indices maintained nightly alongside the equity universe.
# Most of these (CNX* sector gauges) have no scanner-API route -- websocket only.
INDIA_MACRO_TICKERS = [
    "NSE:NIFTY", "NSE:NIFTYJR", "NSE:NIFTYMIDCAP150", "NSE:NIFTYSMLCAP250",
    "NSE:CNX500", "NSE:BANKNIFTY", "NSE:INDIAVIX", "BSE:SENSEX", "NSE:CNXIT",
    "NSE:CNXAUTO", "NSE:CNXPHARMA", "NSE:CNXFMCG", "NSE:CNXMETAL",
    "NSE:CNXENERGY", "NSE:CNXREALTY", "NSE:CNXPSUBANK", "NSE:NIFTYPVTBANK",
    "NSE:CNXFINANCE", "NSE:CNXINFRA", "NSE:CNXMEDIA",
]


def _enc(func, params):
    m = json.dumps({"m": func, "p": params}, separators=(",", ":"))
    return f"~m~{len(m)}~m~{m}"


def _rid(prefix):
    return prefix + "".join(random.choices(string.ascii_lowercase + string.digits, k=12))


async def _ws_pull(symbol, n_bars):
    """One chart-websocket session -> {epoch: [epoch,o,h,l,c,v]}. Mirrors ws_test.py
    exactly: unauthorized_user_token, adjustment=splits, heartbeat echo, and
    returns whatever bars were collected if the stream stalls before
    series_completed (partial data beats none for a flaky anonymous socket)."""
    import websockets
    out = {}
    async with websockets.connect(WS, ssl=CTX, origin="https://www.tradingview.com",
                                   max_size=2**24) as ws:
        cs = _rid("cs_")
        await ws.send(_enc("set_auth_token", ["unauthorized_user_token"]))
        await ws.send(_enc("chart_create_session", [cs, ""]))
        await ws.send(_enc("resolve_symbol", [cs, "sds_sym_1",
            "={\"adjustment\":\"splits\",\"symbol\":\"" + symbol + "\"}"]))
        await ws.send(_enc("create_series", [cs, "sds_1", "s1", "sds_sym_1", "1D", n_bars, ""]))
        buf = ""
        try:
            while True:
                msg = await asyncio.wait_for(ws.recv(), timeout=12)
                buf += msg if isinstance(msg, str) else msg.decode()
                for h in re.findall(r"~m~\d+~m~(~h~\d+)", buf):
                    await ws.send(f"~m~{len(h)}~m~{h}")       # heartbeat echo
                for m in re.findall(r"~m~\d+~m~(\{.*?\})(?=~m~|$)", buf):
                    try:
                        d = json.loads(m)
                    except Exception:
                        continue
                    if d.get("m") in ("timescale_update", "du"):
                        sds = d["p"][1].get("sds_1", {})
                        for bar in sds.get("s", []):
                            v = bar["v"]
                            out[v[0]] = v
                    if d.get("m") == "symbol_error":
                        raise RuntimeError(f"symbol_error {symbol}: {d['p']}")
                    if d.get("m") == "series_completed":
                        return out
                buf = buf[-10000:]
        except asyncio.TimeoutError:
            return out


class _StartThrottle:
    """Global limiter so connection *starts* stay ~gap seconds apart even
    though up to `concurrency` sockets are open at once (anonymous-socket
    politeness, matches the prototype's observed-safe pacing)."""

    def __init__(self, gap):
        self.gap = gap
        self.lock = asyncio.Lock()
        self._next = 0.0

    async def wait(self):
        async with self.lock:
            now = asyncio.get_event_loop().time()
            start = max(now, self._next)
            self._next = start + self.gap
            delay = start - now
        if delay > 0:
            await asyncio.sleep(delay)


async def _pull_all(tv_tickers, n_bars, concurrency, timeout, retries, gap):
    sem = asyncio.Semaphore(concurrency)
    throttle = _StartThrottle(gap)
    results = {}

    async def worker(symbol):
        async with sem:
            bars = {}
            for attempt in range(retries + 1):
                await throttle.wait()
                try:
                    bars = await asyncio.wait_for(_ws_pull(symbol, n_bars), timeout=timeout)
                except Exception:
                    bars = {}
                if bars:
                    break
            results[symbol] = bars

    await asyncio.gather(*(worker(s) for s in tv_tickers))
    return results


def pull_daily(tv_tickers, n_bars=2600, concurrency=4, timeout=25, retries=2, gap=0.2):
    """Pull daily OHLCV history for a list of TV tickers (e.g. "NSE:RELIANCE")
    over the anonymous chart websocket, `concurrency` sessions at a time.
    Returns a long DataFrame [symbol,date,open,high,low,close,volume] --
    symbol is the TV ticker exactly as passed in. Bar date = the session date
    from the prototype's fromtimestamp() (already correct IST calendar
    dates for NSE/BSE sessions), normalized to a plain date. Symbols that
    fail every attempt are simply absent from the result -- diff the input
    list against df['symbol'].unique() to find them."""
    tv_tickers = list(dict.fromkeys(tv_tickers))   # de-dup, keep order
    results = asyncio.run(_pull_all(tv_tickers, n_bars, concurrency, timeout, retries, gap))

    rows = []
    for sym, bars in results.items():
        for ts, v in bars.items():
            d = dt.datetime.fromtimestamp(ts).date()
            rows.append({
                "symbol": sym, "date": pd.Timestamp(d),
                "open": float(v[1]), "high": float(v[2]), "low": float(v[3]),
                "close": float(v[4]), "volume": float(v[5]) if len(v) > 5 else 0.0,
            })
    df = pd.DataFrame(rows, columns=["symbol", "date", "open", "high", "low", "close", "volume"])
    if not df.empty:
        df = (df.drop_duplicates(["symbol", "date"], keep="last")
                .sort_values(["symbol", "date"]).reset_index(drop=True))
    return df


def _patch_macro_parquet(path, long_df):
    """Upsert (symbol,date)->close rows into macro_series.parquet, replacing
    matching rows and preserving dtypes -- same upsert shape as
    fetch_today_tv.patch_parquet, trimmed to the macro store's 3-col schema."""
    df = pd.read_parquet(path)
    df["date"] = pd.to_datetime(df["date"])
    new = long_df[["symbol", "date", "close"]].copy()
    for col in new.columns:
        new[col] = new[col].astype(df[col].dtype)
    key = pd.MultiIndex.from_frame(df[["symbol", "date"]])
    df = df[~key.isin(pd.MultiIndex.from_frame(new[["symbol", "date"]]))]
    df = pd.concat([df, new], ignore_index=True).sort_values(["symbol", "date"])
    # Row-count floor (2026-09-01): whole-store rewrite; a truncated read must
    # not propagate. patch_india_macro's except already treats the raise as a
    # WARN-and-return, honouring its never-raise contract.
    common.guarded_to_parquet(df, path, index=False)
    return len(new)


def patch_india_macro(bars=10):
    """Nightly hook: pull INDIA_MACRO_TICKERS (short window) and upsert into
    macro_series.parquet. Never raises -- prints a WARN line and returns on
    any failure so a bad night doesn't break run_all.sh."""
    t0 = time.time()
    try:
        df = pull_daily(INDIA_MACRO_TICKERS, n_bars=bars, concurrency=4)
    except Exception as e:
        print(f"WARN: tv_ws_history patch-india-macro pull failed: {e}")
        return
    got = sorted(df["symbol"].unique()) if not df.empty else []
    missing = [t for t in INDIA_MACRO_TICKERS if t not in got]
    if df.empty:
        print(f"WARN: tv_ws_history patch-india-macro got 0 rows for {len(INDIA_MACRO_TICKERS)} tickers")
        return
    try:
        n = _patch_macro_parquet(MACRO_PARQUET, df)
    except Exception as e:
        print(f"WARN: tv_ws_history patch-india-macro upsert failed: {e}")
        return
    msg = f"patch-india-macro: {len(got)}/{len(INDIA_MACRO_TICKERS)} tickers, {n} rows upserted, {time.time()-t0:.1f}s"
    if missing:
        msg += f" | WARN missing: {missing}"
    print(msg)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--patch-india-macro", action="store_true")
    ap.add_argument("--bars", type=int, default=None)
    ap.add_argument("--tickers", type=str, default=None, help="comma-separated TV tickers")
    ap.add_argument("--out", type=str, default=None, help="output parquet path (ad-hoc pulls)")
    ap.add_argument("--concurrency", type=int, default=4)
    args = ap.parse_args()

    if args.patch_india_macro:
        patch_india_macro(bars=args.bars or 10)
        return

    if args.tickers:
        tickers = [t.strip() for t in args.tickers.split(",") if t.strip()]
        n_bars = args.bars or 2600
        df = pull_daily(tickers, n_bars=n_bars, concurrency=args.concurrency)
        got = sorted(df["symbol"].unique()) if not df.empty else []
        missing = [t for t in tickers if t not in got]
        if args.out:
            df.to_parquet(args.out, index=False)
            print(f"wrote {len(df)} rows, {len(got)}/{len(tickers)} tickers -> {args.out}")
        else:
            print(df)
        if missing:
            print(f"missing: {missing}")
        return

    ap.print_help()


if __name__ == "__main__":
    main()
