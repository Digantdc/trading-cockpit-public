#!/usr/bin/env python3
"""secdef_probe.py — does this IBKR API endpoint answer reqSecDefOptParams for these names?

Written 2026-09-16 after TWS was found answering contract lookups and market data while
reqSecDefOptParams hung for every underlying it had not already cached (NFLX, NEE, NOW,
MSFT, NVDA ... 75 names in one session). Use it to compare endpoints (TWS on 4001 vs an
IB Gateway on 4002) or to check a suspect name before blaming the pipeline.

Read-only: connects with readonly=True and no startup sync, resolves each stock, then
requests its option secdef parameters once, each call under its own timeout.

    python3 pipeline/secdef_probe.py NFLX NEE NOW AAPL            # TWS default :4001
    python3 pipeline/secdef_probe.py --port 4002 NFLX AAPL         # an IB Gateway on 4002
    python3 pipeline/secdef_probe.py --timeout 30 NFLX             # patient single name

Exit 0 when every name answered, 1 when some did not, 2 when the connection itself failed.
clientId 16 is reserved for this script (see gateway_watch.py for the others).
"""
import argparse
import asyncio
import sys
import time

from ib_async import IB, Stock, StartupFetchNONE

CLIENT_ID = 16


async def probe(host, port, names, timeout, connect_timeout):
    ib = IB()
    t0 = time.monotonic()
    try:
        await asyncio.wait_for(
            ib.connectAsync(host, port, clientId=CLIENT_ID, timeout=connect_timeout,
                            readonly=True, fetchFields=StartupFetchNONE),
            connect_timeout + 5)
    except Exception as e:                                        # noqa: BLE001
        print(f"CONNECT FAILED {host}:{port} after {time.monotonic() - t0:.1f}s: "
              f"{type(e).__name__}: {e}")
        return 2
    sv = ib.client.serverVersion()
    print(f"connected {host}:{port} in {time.monotonic() - t0:.2f}s (server version {sv})")
    bad = 0
    for sym in names:
        t1 = time.monotonic()
        try:
            cds = await asyncio.wait_for(
                ib.reqContractDetailsAsync(Stock(sym, "SMART", "USD")), timeout)
            if not cds:
                print(f"  {sym:6} contract lookup returned nothing ({time.monotonic() - t1:.1f}s)")
                bad += 1
                continue
            con = cds[0].contract.conId
            t2 = time.monotonic()
            params = await asyncio.wait_for(
                ib.reqSecDefOptParamsAsync(sym, "", "STK", con), timeout)
            smart = [p for p in params if p.exchange == "SMART"]
            n_exp = max((len(p.expirations) for p in smart), default=0)
            n_k = max((len(p.strikes) for p in smart), default=0)
            status = "OK" if smart else "EMPTY"
            if not smart:
                bad += 1
            print(f"  {sym:6} lookup {t2 - t1:4.1f}s  secdef {time.monotonic() - t2:4.1f}s  "
                  f"{status}: {len(params)} param sets, SMART {n_exp} expiries x {n_k} strikes")
        except Exception as e:                                    # noqa: BLE001
            bad += 1
            print(f"  {sym:6} FAILED after {time.monotonic() - t1:.1f}s: {type(e).__name__}"
                  f"{': ' + str(e) if str(e) else ''}")
    ib.disconnect()
    print(f"{len(names) - bad}/{len(names)} answered")
    return 1 if bad else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("names", nargs="*", default=["AAPL", "NFLX", "NEE", "NOW"])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=4001)
    ap.add_argument("--timeout", type=float, default=15.0, help="per request, seconds")
    ap.add_argument("--connect-timeout", type=float, default=10.0)
    a = ap.parse_args()
    sys.exit(asyncio.run(probe(a.host, a.port, [n.upper() for n in a.names],
                               a.timeout, a.connect_timeout)))


if __name__ == "__main__":
    main()
