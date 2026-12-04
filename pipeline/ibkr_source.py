"""IBKR delayed-quote helper (IB Gateway on 127.0.0.1:4001).

Supports the never-Yahoo policy. Since 2026-09-25 engine_macro reads VIX3M/VVIX
from TradingView's chart websocket (CBOE:VIX3M, CBOE:VVIX) and calls this only
when MACRO_IBKR_FALLBACK=1. Returns positive prices only. Account has no
live API market data subscription — market data type 3 (delayed 15-min) only.
clientId 13 is reserved for this helper (1 = ibkr MCP, 12 = options engine).
"""


def index_closes(symbols_exchanges, client_id=13, timeout=15):
    """[(symbol, exchange)] -> {symbol: last-or-close}. Empty dict when the
    Gateway is down/unreachable — callers treat IBKR as an optional layer."""
    try:
        from ib_async import IB, Index
    except ImportError:
        print("IBKR source unavailable: ib_async not installed")
        return {}
    ib = IB()
    out = {}
    try:
        ib.connect("127.0.0.1", 4001, clientId=client_id, timeout=timeout)
        # RequestTimeout defaults to 0 = wait forever. On 2026-09-15 this call never
        # returned after a TWS uplink drop (1100) and held the close refresh — and
        # every tab behind it — for 8 hours. Bounded, it degrades to {} like an outage.
        ib.RequestTimeout = timeout * 2
        ib.reqMarketDataType(3)
        contracts = [Index(sym, exch, "USD") for sym, exch in symbols_exchanges]
        ib.qualifyContracts(*contracts)
        for tk in ib.reqTickers(*contracts):
            # IBKR answers -1.0 for "no data" (not NaN). `if v and v == v` let it
            # through, and two -1.0 rows (VIX3M 07-21, VVIX 07-30) were stored as
            # prices until 2026-09-25 (VVIX 1M change +90 pts). Take the first
            # finite POSITIVE of last/close; otherwise report nothing.
            v = next((float(x) for x in (tk.last, tk.close)
                      if x is not None and x == x and float(x) > 0), None)
            if v is not None:
                out[tk.contract.symbol] = v
    except Exception as e:  # noqa: BLE001 — Gateway down is a normal condition
        print(f"IBKR source unavailable: {e}")
    finally:
        if ib.isConnected():
            ib.disconnect()
    return out
