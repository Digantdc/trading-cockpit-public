"""FINRA consolidated short interest -> data/short_interest.parquet.

Free, unauthenticated, no per-use billing (see the never-billed-data rule).
US-listed only — Nifty/Asia names get nulls downstream and that is expected.

FINRA reports twice a month (settlement on ~the 15th and month-end) and
disseminates ~7-8 business days later, so the newest row here is always two to
three weeks old. That staleness is fine: days-to-cover autocorrelates 0.976
from one period to the next, and the edge measured in
SHORT_INTEREST_ASSESSMENT.md was measured entering on the PUBLICATION date,
not the settlement date. Refresh twice a month; nightly adds nothing.
"""
import json
import ssl
import sys
import time
import urllib.request
from datetime import date, timedelta
from io import StringIO
from pathlib import Path

import certifi
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import tv_map
import tv_source

URL = "https://api.finra.org/data/group/otcMarket/name/consolidatedShortInterest"
CTX = ssl.create_default_context(cafile=certifi.where())
OUT = config.DATA_DIR / "short_interest.parquet"
EXCHANGE_TIERS = {"NNM", "NYSE", "NGS", "AMEX", "NCM", "NYSE MKT"}


def _post(body, timeout=90):
    req = urllib.request.Request(URL, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, context=CTX, timeout=timeout) as r:
                return r.read().decode()
        except Exception as e:  # noqa: BLE001 — FINRA 5xx/timeouts are routine
            if attempt == 3:
                print(f"FINRA request failed: {e}")
                return ""
            time.sleep(2 * (attempt + 1))
    return ""


def candidate_dates(back=70):
    """Settlement dates are the 15th and month-end (or the prior settling day).
    Probe recent candidates newest-first rather than hard-coding a calendar."""
    today = date.today()
    out = []
    for d in (today - timedelta(days=i) for i in range(back)):
        if d.day in (13, 14, 15, 16) or (d + timedelta(days=1)).month != d.month \
                or (d + timedelta(days=2)).month != d.month:
            out.append(d.isoformat())
    return out


def latest_settlement():
    for d in candidate_dates():
        txt = _post({"limit": 1, "compareFilters": [
            {"fieldName": "settlementDate", "fieldValue": d,
             "compareType": "equal"}]}, timeout=45)
        if txt.strip() and len(txt.strip().split("\n")) > 1:
            return d
    return None


def fetch_settlement(settle):
    frames = []
    for offset in range(0, 60000, 5000):
        txt = _post({"limit": 5000, "offset": offset, "compareFilters": [
            {"fieldName": "settlementDate", "fieldValue": settle,
             "compareType": "equal"}]})
        if not txt.strip():
            break
        d = pd.read_csv(StringIO(txt), low_memory=False)
        if d.empty:
            break
        frames.append(d)
        if len(d) < 5000:
            break
        time.sleep(0.25)
    if not frames:
        return pd.DataFrame()
    si = pd.concat(frames, ignore_index=True)
    si = si[si["marketClassCode"].isin(EXCHANGE_TIERS)]
    si = si.rename(columns={"symbolCode": "symbol",
                            "currentShortPositionQuantity": "si",
                            "previousShortPositionQuantity": "si_prev"})
    for c in ("si", "si_prev"):
        si[c] = pd.to_numeric(si[c], errors="coerce")
    si = si.dropna(subset=["symbol", "si"]).drop_duplicates("symbol")
    return si[["symbol", "si", "si_prev"]]


def shares_outstanding(symbols):
    """Current share count from the TradingView scanner. TV serves float and
    shares outstanding but returns NULL for short_interest itself, which is why
    the position data has to come from FINRA."""
    mapping = tv_map.load_map() if hasattr(tv_map, "load_map") else {}
    if not mapping:
        p = config.DATA_DIR / "tv_symbol_map.json"
        mapping = json.load(open(p)).get("map", {}) if p.exists() else {}
    tick = {s: mapping[s] for s in symbols if mapping.get(s)}
    out = {}
    items = list(tick.items())
    for i in range(0, len(items), 400):
        chunk = items[i:i + 400]
        try:
            r = tv_source.scan([t for _, t in chunk],
                               columns=("name", "total_shares_outstanding_current"))
            for s, t in chunk:
                v = r.get(t, {}).get("total_shares_outstanding_current")
                if v:
                    out[s] = float(v)
        except Exception as e:  # noqa: BLE001 — partial coverage is acceptable
            print(f"  share-count chunk failed: {str(e)[:80]}")
    return out


def main():
    settle = latest_settlement()
    if not settle:
        print("no published settlement date found in the last 70 days")
        return
    print(f"latest published settlement: {settle}")
    if OUT.exists():
        have = pd.read_parquet(OUT, columns=["settle"])
        if not have.empty and str(have["settle"].iloc[0]) == settle:
            print("  already current — skipping bulk fetch")
            return
    si = fetch_settlement(settle)
    if si.empty:
        print("no rows returned")
        return
    print(f"  {len(si):,} exchange-listed symbols")

    so = shares_outstanding(si["symbol"].tolist())
    si["shares_out"] = si["symbol"].map(so)
    si["settle"] = settle
    print(f"  share counts for {si['shares_out'].notna().sum():,}")

    si.to_parquet(OUT, index=False)
    print(f"wrote {OUT} ({len(si):,} rows)")


def load():
    """{symbol: {...}} for engines; empty dict when the file isn't there yet."""
    if not OUT.exists():
        return {}
    d = pd.read_parquet(OUT)
    return {r.symbol: r for r in d.itertuples()}


if __name__ == "__main__":
    main()
