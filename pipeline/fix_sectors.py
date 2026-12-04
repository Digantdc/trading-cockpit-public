"""Apply sector_overrides.py to universe.csv. Idempotent; safe to run twice.

Runs in run_all.sh after each universe build, so every downstream engine reads
ONE sector axis. Without it the GICS-11 column is whatever
fetch_us_universe.INDUSTRY_GICS could infer from TradingView's coarser industry
strings, which files Eternal, Info Edge, PB Fintech, CRISIL and Motilal Oswal
as Information Technology in India, and Spotify, Reddit, Pinterest, Baidu,
Match and Zillow as Information Technology in the US.

Prints a diff and exits 0 whether or not anything moved. --dry to look first.
"""
import csv
import shutil
import sys
from collections import Counter
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
from sector_overrides import OVERRIDES, sector_for


def main(dry=False):
    path = config.UNIVERSE_CSV
    rows = list(csv.DictReader(open(path, newline="")))
    if not rows:
        print("fix_sectors: universe.csv empty — nothing to do")
        return
    fields = list(rows[0].keys())

    moves, seen = [], 0
    for r in rows:
        sym, old = r.get("symbol"), r.get("sector") or ""
        if sym in OVERRIDES:
            seen += 1
        new = sector_for(sym, old)
        if new != old:
            moves.append((sym, r.get("region"), old, new))
            r["sector"] = new

    print(f"fix_sectors: {len(OVERRIDES)} overrides, {seen} present in universe, "
          f"{len(moves)} moved")
    for sym, reg, old, new in moves[:60]:
        print(f"    {sym:14s} {str(reg)[:9]:10s} {old:24s} -> {new}")
    if len(moves) > 60:
        print(f"    … {len(moves) - 60} more")
    if moves:
        by = Counter(f"{o} -> {n}" for _, _, o, n in moves)
        print("  net flows:")
        for k, v in by.most_common(12):
            print(f"    {v:4d}  {k}")

    if dry:
        print("  DRY RUN — nothing written")
        return
    if not moves:
        return
    bak = path.with_suffix(f".csv.bak_{date.today():%Y-%m-%d}_presectorfix")
    if not bak.exists():
        shutil.copy2(path, bak)
        print(f"  backup -> {bak.name}")
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"  wrote {path.name} ({len(rows)} rows)")


if __name__ == "__main__":
    main(dry="--dry" in sys.argv)
