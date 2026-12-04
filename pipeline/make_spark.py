"""Emit web/data/spark.json — last 126 closes per symbol for row sparklines."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common


def main():
    panel = common.load_panel()
    meta = common.load_meta()
    uni = common.load_universe()
    series = {}
    for sym, df in panel.items():
        closes = df["close"].tail(126).tolist()
        series[sym] = [round(float(c), 2) for c in closes]

    # shared date axis (US calendar via a liquid reference) so the frontend can
    # anchor a paper trade's entry_date to an index; and a symbol -> [name, sector]
    # map so client-scored paper rows can show identity without loading the universe.
    ref = next((c for c in ("NVDA", "AAPL", "MSFT", "AMD", "AVGO") if c in panel), None)
    if ref is None:
        us = [s for s in panel if s in uni.index and str(uni.loc[s, "region"]) == "US"]
        ref = us[0] if us else next(iter(panel))
    dates = [str(d)[:10] for d in panel[ref]["close"].tail(126).index]
    sym_meta = {}
    for sym in series:
        if sym in uni.index:
            r = uni.loc[sym]
            nm = r["name"] if isinstance(r["name"], str) else sym
            sec = r["sector"] if isinstance(r["sector"], str) and r["sector"] else None
            sym_meta[sym] = [nm, sec]

    out = {"as_of": meta["as_of"], "days": 126, "dates": dates,
           "series": series, "meta": sym_meta}
    p = config.WEB_DATA_DIR / "spark.json"
    p.write_text(json.dumps(out, separators=(",", ":")))
    print(f"wrote {p}  symbols={len(series)}  dates={len(dates)}  bytes={p.stat().st_size:,}")


if __name__ == "__main__":
    main()
