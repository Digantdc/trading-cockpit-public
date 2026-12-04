"""Append a paper trade — 'I bought this today' — to data/paper_trades.json.

Usage:
    python3 pipeline/paper_add.py NVDA --note "breakout follow-through"
    python3 pipeline/paper_add.py WOLF --date 2026-07-20 --target 45
    python3 pipeline/paper_add.py AMD MU ARM        # several at once, today's date

Date defaults to today (the return is anchored on the close of the first real
session on or after it, so a weekend/holiday date snaps to the next open). Entries
are only appended, never de-duplicated or removed — the same name on two dates is
two independent paper trades, and that is intentional. Re-run engine_paper.py after
to refresh web/data/paper.json.
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config

TRADES_JSON = config.DATA_DIR / "paper_trades.json"


def add(symbols, date, note, target):
    src = json.loads(TRADES_JSON.read_text())
    name_by = {}
    try:
        import common
        u = common.load_universe()
        name_by = {s: (u.loc[s, "name"] if s in u.index else None) for s in symbols}
    except Exception:  # noqa: BLE001 — name is cosmetic, filled by the engine anyway
        pass
    added = []
    for sym in symbols:
        entry = {"entry_date": date, "symbol": sym.upper()}
        nm = name_by.get(sym.upper())
        if isinstance(nm, str):
            entry["name"] = nm
        if note:
            entry["note"] = note
        if target is not None:
            entry["target"] = target
        src["entries"].append(entry)
        added.append(sym.upper())
    TRADES_JSON.write_text(json.dumps(src, indent=2))
    print(f"added {len(added)} paper trade(s) on {date}: {', '.join(added)}")
    print("now refresh:  python3 pipeline/engine_paper.py")


def main():
    ap = argparse.ArgumentParser(description="append paper trade(s)")
    ap.add_argument("symbols", nargs="+", help="one or more tickers")
    ap.add_argument("--date", default=str(pd.Timestamp.today().date()),
                    help="entry date YYYY-MM-DD (default: today)")
    ap.add_argument("--note", default=None, help="reason / context, shows on hover")
    ap.add_argument("--target", type=float, default=None, help="reference price target")
    a = ap.parse_args()
    add(a.symbols, a.date, a.note, a.target)


if __name__ == "__main__":
    main()
