"""TradingView scanner-API live layer.

Anonymous HTTP endpoint (scanner.tradingview.com) returning the current daily
bar for many symbols in one call. Update modes measured 2026-07-06: FX, crypto
and TVC yields/indices stream real-time; US equities/ETFs and CBOE:VIX are
~15-min delayed; CME/CBOT/NYMEX/COMEX futures ~10-min delayed. CBOE:VIX3M and
CBOE:VVIX are not served anonymously (yfinance/cache covers them); the TAIEX
lives at TWSE:IX0001.

Used by engine_fx.py and engine_macro.py to patch TODAY's row on top of cached
parquet history, with yfinance as gap-filler — a yfinance outage or rate limit
can no longer take the FX/Macro tabs down (2026-07-06 incident).
"""
import json
import socket
import ssl
import time
import urllib.error
import urllib.request

try:  # the python.org framework build has no system CAs wired up; certifi does
    import certifi
    _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    _SSL_CTX = ssl.create_default_context()

SCAN_URL = "https://scanner.tradingview.com/global/scan"
COLUMNS = ("name", "close", "open", "high", "low", "volume", "update_mode", "time")


# A single transient network blip used to take a whole scheduled run down: on
# 2026-07-30 the 12:15 SGT India refresh died two seconds in on a DNS lookup
# ("[Errno 8] nodename nor servname provided") inside the FIRST batch of
# fetch_today_tv, and because that step is unguarded under `set -e` every India
# dataset went stale for the day. The endpoint itself was fine a minute later.
# Retries are bounded and only cover transport errors — a bad request or a
# changed payload still fails fast and loud.
RETRIES = 3
BACKOFF_SEC = (2, 6)


def scan(tickers, columns=COLUMNS, timeout=25, url=None):
    """{tv_ticker: {column: value}} for every ticker the scanner recognizes.

    Transport failures (DNS, reset connection, timeout) are retried up to
    RETRIES times with a short backoff before giving up.

    `url` overrides the global endpoint. The premarket_* columns engine_gap needs
    are only served by the per-country endpoints (america/scan), not by
    global/scan, which returns them as nulls.
    """
    body = json.dumps({"symbols": {"tickers": list(tickers)},
                       "columns": list(columns)}).encode()
    req = urllib.request.Request(
        url or SCAN_URL, data=body,
        headers={"Content-Type": "application/json", "User-Agent": "Mozilla/5.0"})
    for attempt in range(RETRIES):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:
                payload = json.load(resp)
            break
        except (urllib.error.URLError, socket.gaierror, socket.timeout,
                ConnectionError, TimeoutError) as e:
            if attempt == RETRIES - 1:
                raise
            wait = BACKOFF_SEC[min(attempt, len(BACKOFF_SEC) - 1)]
            print(f"TV scanner {type(e).__name__} ({e}) — retry "
                  f"{attempt + 2}/{RETRIES} in {wait}s")
            time.sleep(wait)
    return {row["s"]: dict(zip(columns, row["d"])) for row in payload.get("data", [])}


def live_closes(tv_by_key, label=""):
    """tv_by_key: {engine_key: tv_ticker}. Returns ({engine_key: close}, missing).
    Any network/HTTP failure returns ({}, all keys) — callers treat TV as an
    optional layer, never a hard dependency."""
    try:
        res = scan(list(tv_by_key.values()))
    except Exception as e:  # noqa: BLE001 — any failure just disables the live layer
        print(f"TV scanner unavailable{' for ' + label if label else ''}: {e}")
        return {}, list(tv_by_key)
    out, missing = {}, []
    for key, tkr in tv_by_key.items():
        c = res.get(tkr, {}).get("close")
        if isinstance(c, (int, float)):
            out[key] = float(c)
        else:
            missing.append(key)
    return out, missing
