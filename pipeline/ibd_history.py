"""Daily OHLCV history for IBD-email tickers that are not S&P 500 constituents.

Most IBD names (OOMA, EZPW, HG, ORKA, ...) sit outside data/ohlcv.parquet, so the
IBD tab needs its own small store. Never-Yahoo policy: bars come from IBKR
(reqHistoricalData on the Gateway at 127.0.0.1:4001) — a flat-subscription call,
not a per-request billed one. clientId 14 is reserved for this fetcher
(1 = ibkr MCP, 12 = options engine, 13 = index quotes).

Output: data/ibd_ohlcv.parquet, long format `symbol,date,open,high,low,close,volume`,
ADJUSTED_LAST (split- and dividend-adjusted, matching the main parquet's basis).
Incremental — an existing store is only extended from its last bar, so a re-run
after the nightly refresh costs a few seconds per symbol.

Run standalone:  python3 pipeline/ibd_history.py [--full] [SYMBOL ...]
"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config

STORE = config.DATA_DIR / "ibd_ohlcv.parquet"
EMAILS_JSON = config.DATA_DIR / "ibd_emails.json"
CLIENT_ID = 14
DURATION_FULL = "2 Y"          # enough for a 200-SMA plus a 52-week range
PACE_SEC = 1.5                 # IBKR pacing: <60 historical requests / 10 min

# IBD writes about the primary listing; these need an explicit exchange/currency
# because SMART routing alone resolves them ambiguously.
CONTRACT_OVERRIDES = {
    "KB":   {"primaryExchange": "NYSE"},    # KB Financial Group ADR
    "UBS":  {"primaryExchange": "NYSE"},    # UBS Group AG ADR
    "NVS":  {"primaryExchange": "NYSE"},    # Novartis ADR
    "CCEP": {"primaryExchange": "NASDAQ"},  # Coca-Cola Europacific ADR
    "TSEM": {"primaryExchange": "NASDAQ"},  # Tower Semiconductor ADR
    "DLO":  {"primaryExchange": "NASDAQ"},  # DLocal
    "CM":   {"primaryExchange": "NYSE"},    # Canadian Imperial Bank
    "TECK": {"primaryExchange": "NYSE"},    # Teck Resources cl.B
    "HG":   {"primaryExchange": "NYSE"},    # Hamilton Insurance Group
    "RBC":  {"primaryExchange": "NYSE"},    # RBC Bearings (not Royal Bank)
    "SEI":  {"primaryExchange": "NYSE"},    # Solaris Energy Infrastructure
    "OUT":  {"primaryExchange": "NYSE"},    # Outfront Media
    "CVE":  {"primaryExchange": "NYSE"},    # Cenovus Energy (TSX/NYSE dual-list -> US)
    "P":    {"primaryExchange": "NYSE"},    # Everpure (ex-Pure Storage) — a bare
                                            # single-letter ticker SMART-resolves
                                            # to the wrong contract without this
    "FRO":  {"primaryExchange": "NYSE"},    # Frontline plc (Oslo/NYSE dual-list)
    "SBLK": {"primaryExchange": "NASDAQ"},  # Star Bulk Carriers (Greek)
    "TSAT": {"primaryExchange": "NASDAQ"},  # Telesat (TSX/Nasdaq dual-list)
    "TSM":  {"primaryExchange": "NYSE"},    # Taiwan Semiconductor ADR
    "BUD":  {"primaryExchange": "NYSE"},    # Anheuser-Busch InBev ADR
}


BENCH = "SPY"          # fetched alongside so alpha is measured on the same calendar
                       # as the names (the shared benchmarks.parquet is missing
                       # 2026-07-16, which would silently skew every alpha column)


def ibd_symbols(with_bench=False):
    """Every symbol mentioned across the curated IBD emails."""
    data = json.loads(EMAILS_JSON.read_text())
    syms = sorted({e["symbol"] for e in data["entries"]})
    return syms + [BENCH] if with_bench else syms


def fetch_industries():
    """Cache TradingView's industry label per IBD symbol -> data/ibd_sectors.json.

    Display-only detail beneath the GICS sector the engine assigns; one scanner
    call for all 60. A failure is non-fatal — the column just renders blank.
    """
    import tv_map
    import tv_source
    out_path = config.DATA_DIR / "ibd_sectors.json"
    try:
        m = tv_map.resolve(ibd_symbols())
        res = tv_source.scan(list(m.values()), columns=("sector", "industry"))
        out = {s: res[t]["industry"] for s, t in m.items()
               if res.get(t, {}).get("industry")}
    except Exception as e:  # noqa: BLE001
        print(f"industry lookup unavailable: {type(e).__name__}: {e}")
        return {}
    out_path.write_text(json.dumps(out, indent=1, sort_keys=True))
    print(f"wrote {out_path} — {len(out)} industries")
    return out


def load_store() -> pd.DataFrame:
    if not STORE.exists():
        return pd.DataFrame(columns=["symbol", "date", "open", "high", "low",
                                     "close", "volume"])
    df = pd.read_parquet(STORE)
    df["date"] = pd.to_datetime(df["date"])
    return df


# A call is tracked for 20 trading sessions (W4) and then frozen by engine_ibd, so
# once the store holds bars this far past a symbol's NEWEST email there is nothing
# left for a nightly pull to change — the engine reads a bar from weeks ago either
# way. Any 33-calendar-day span holds at least 23 weekdays and at most 2 market
# holidays, so 33 days of stored bars guarantees the 20 sessions the freeze needs.
# Re-fetching anyway cost a Gateway round-trip per settled name every night and grew
# the run as the email log grew. A symbol that shows up in a NEW email drops out of
# this set immediately, and the incremental duration below is derived from its last
# stored bar, so the skipped stretch is backfilled in one request.
SETTLED_DAYS = 33


def settled(store: pd.DataFrame) -> set:
    """Symbols whose every tracked call is past W4 AND already has the bars to
    prove it — safe to leave untouched on a nightly refresh."""
    if not len(store):
        return set()
    data = json.loads(EMAILS_JSON.read_text())
    newest = {}
    for e in data["entries"]:
        d = pd.Timestamp(e["email_date"])
        newest[e["symbol"]] = max(newest.get(e["symbol"], d), d)
    have = store.groupby("symbol")["date"].max()
    return {s for s, last_email in newest.items()
            if s in have.index
            and (have[s] - last_email).days >= SETTLED_DAYS}


def _fetch_one(ib, symbol, duration):
    from ib_async import Stock
    kw = CONTRACT_OVERRIDES.get(symbol, {})
    c = Stock(symbol, "SMART", "USD", **kw)
    details = ib.qualifyContracts(c)
    if not details:
        return None, f"{symbol}: contract did not qualify"
    for wts in ("ADJUSTED_LAST", "TRADES"):
        bars = ib.reqHistoricalData(c, endDateTime="", durationStr=duration,
                                    barSizeSetting="1 day", whatToShow=wts,
                                    useRTH=True, formatDate=1, timeout=60)
        if bars:
            df = pd.DataFrame([{"symbol": symbol, "date": pd.Timestamp(b.date),
                                "open": b.open, "high": b.high, "low": b.low,
                                "close": b.close, "volume": b.volume}
                               for b in bars])
            return df, None if wts == "ADJUSTED_LAST" else f"{symbol}: unadjusted (TRADES)"
    return None, f"{symbol}: no bars returned"


def fetch(symbols=None, full=False, client_id=CLIENT_ID):
    """Extend data/ibd_ohlcv.parquet. Returns (store_df, notes[]).

    Symbols already covered are topped up from their last stored bar; `full`
    forces a complete 2-year re-pull. IBKR being down is a hard failure here —
    unlike the quote layers, there is no cached alternative for these names.
    """
    import time

    explicit = bool(symbols)          # a named symbol always gets fetched, settled
    symbols = list(symbols or ibd_symbols(with_bench=True))   # or not
    store = load_store()
    notes = []

    have = {s: g["date"].max() for s, g in store.groupby("symbol")} if len(store) else {}

    # BENCH is never settled — every open call's alpha is measured against it.
    done = set() if (full or explicit) else (settled(store) - {BENCH})
    if done:
        symbols = [s for s in symbols if s not in done]
        print(f"  settled past W4, not refreshed: {len(done)} symbols "
              f"({', '.join(sorted(done)[:12])}{' …' if len(done) > 12 else ''})")
    try:
        from ib_async import IB
    except ImportError:
        notes.append("ib_async not installed — cannot fetch IBD history")
        return store, notes

    ib = IB()
    try:
        ib.connect("127.0.0.1", 4001, clientId=client_id, timeout=20)
        ib.RequestTimeout = 30   # default 0 waits forever; see ibkr_source.py (2026-09-15 hang)
    except Exception as e:  # noqa: BLE001
        notes.append(f"IBKR Gateway unreachable: {type(e).__name__}: {e}")
        return store, notes

    fetched = []
    try:
        ib.reqMarketDataType(3)
        for i, sym in enumerate(symbols):
            last = have.get(sym)
            if not full and last is not None:
                gap_days = (pd.Timestamp.today().normalize() - last).days
                if gap_days <= 1:
                    continue
                duration = f"{max(gap_days + 4, 5)} D"
            else:
                duration = DURATION_FULL
            try:
                df, note = _fetch_one(ib, sym, duration)
            except Exception as e:  # noqa: BLE001 — one bad symbol must not stop the run
                df, note = None, f"{sym}: {type(e).__name__}: {e}"
            if note:
                notes.append(note)
            if df is not None and len(df):
                fetched.append(df)
                print(f"  [{i + 1}/{len(symbols)}] {sym}: {len(df)} bars "
                      f"({df['date'].min().date()} → {df['date'].max().date()})")
            time.sleep(PACE_SEC)
    finally:
        if ib.isConnected():
            ib.disconnect()

    if fetched:
        parts = ([store] if len(store) else []) + fetched   # never concat an empty frame
        store = pd.concat(parts, ignore_index=True)
        store = (store.sort_values(["symbol", "date"])
                      .drop_duplicates(["symbol", "date"], keep="last")
                      .reset_index(drop=True))
        STORE.parent.mkdir(parents=True, exist_ok=True)
        store.to_parquet(STORE, index=False)
        print(f"wrote {STORE} — {store['symbol'].nunique()} symbols, {len(store)} rows")

    missing = sorted(set(symbols) - set(store["symbol"].unique()))
    if missing:
        notes.append(f"no history for: {', '.join(missing)}")
    return store, notes


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    _, notes = fetch(symbols=args or None, full="--full" in sys.argv)
    fetch_industries()
    for n in notes:
        print("NOTE:", n)
