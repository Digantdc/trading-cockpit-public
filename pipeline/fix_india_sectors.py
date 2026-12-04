"""One-shot: put India's `sector` column on GICS-11, like every other region.

India was the ONLY region in universe.csv still carrying TradingView's RAW
sector taxonomy -- "Finance", "Producer Manufacturing", "Electronic Technology",
21 values against the GICS-11 the other six regions use. It came in through the
index-membership path (fetch_indices.py) rather than fetch_intl_universe.py,
which is where the INDUSTRY_GICS remap lives.

THIS IS A CORRECTNESS BUG, not a cosmetic one. fetch_us_fundamentals masks
EV-based multiples, gross/FCF margin and net-debt/EBITDA for
MASK_SECTORS = {"Financials", "Real Estate"} -- because for a bank, debt IS the
business. India writes "Finance", so the mask can never fire, and every Indian
bank would render EV/Sales, gross margin, ROIC and net-debt/EBITDA as if it were
an operating company. Within-sector percentile pools would also be cut on a
different taxonomy from every other market.

Measured before writing: 106 distinct India industries, of which INDUSTRY_GICS
maps all but 18 -- and all 18 of those are ETFs, which keep sector "ETF" exactly
as the US pass files them.

Idempotent: rerunning on an already-fixed file changes nothing.
"""
import csv
import shutil
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
from fetch_us_universe import INDUSTRY_GICS

GICS11 = set(INDUSTRY_GICS.values()) | {"ETF", "Other"}
ETF_HINTS = ("ETF", "Exchange Traded Fund", "Investment Trusts/Mutual Funds",
             "BeES", "Nifty")


def is_etf(row):
    ind = row.get("industry") or ""
    return (row.get("sector") == "ETF" or "ETF" in ind
            or ind == "Investment Trusts/Mutual Funds"
            or any(h in ind for h in ETF_HINTS))


def main(apply=False):
    rows = list(csv.DictReader(open(config.UNIVERSE_CSV, newline="")))
    fields = list(rows[0].keys())
    changed, unmapped, etfs, already = 0, [], 0, 0

    for r in rows:
        if r.get("region") != "India":
            continue
        old = r.get("sector") or ""
        if old in GICS11 and old != "ETF":
            already += 1
            continue
        if is_etf(r):
            new = "ETF"
            etfs += 1
        else:
            new = INDUSTRY_GICS.get(r.get("industry") or "")
            if not new:
                unmapped.append((r["symbol"], r.get("industry")))
                continue
        if new != old:
            r["sector"] = new
            changed += 1

    print(f"India rows remapped : {changed}")
    print(f"  already GICS-11   : {already}")
    print(f"  filed as ETF      : {etfs}")
    print(f"  unmapped (skipped): {len(unmapped)}")
    for s, i in unmapped[:15]:
        print(f"      {s:22s} {i}")

    from collections import Counter
    after = Counter(r["sector"] for r in rows if r.get("region") == "India")
    print("\nIndia sectors after:")
    for k, v in after.most_common():
        flag = "" if k in GICS11 else "   <-- NOT GICS-11"
        print(f"  {k:26s} {v:4d}{flag}")

    if not apply:
        print("\nDRY RUN — pass --apply to write")
        return
    bak = config.UNIVERSE_CSV.with_suffix(
        f".csv.bak_{date.today():%Y-%m-%d}_preindiagics")
    if not bak.exists():
        shutil.copy2(config.UNIVERSE_CSV, bak)
        print(f"\nbackup -> {bak.name}")
    with open(config.UNIVERSE_CSV, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print(f"wrote {config.UNIVERSE_CSV.name} ({len(rows)} rows)")


if __name__ == "__main__":
    main(apply="--apply" in sys.argv)
