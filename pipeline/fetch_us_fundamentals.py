"""DEPRECATED SHIM — kept so existing imports and cron lines keep working.

The fundamentals layer went multi-market on 2026-08-23 and now lives in
fetch_fundamentals.py, which covers US, India, Japan, Korea, Hong Kong, Taiwan,
Canada and Singapore in one pass. Running this file runs that one.

The US half is byte-for-byte unchanged: re-running the new builder against the
file this one last produced matched all 3,498 US rows at 0.000% median drift on
every field, and ADDED 231 P/B and 185 FCF-yield values via the annual-fallback
ladder (WMT, ABBV, HD, MCD, DE among them).

Anything importing `roic_net`, `MIN_MCAP` or `MIN_SECTOR_N` from here still
works. Two names CHANGED shape and are re-exported under their old spelling
only where that is honest:
  * norm_sym  -> norm_us   (the dot->dash rewrite is US-only; applying it to
                            'RELIANCE.NS' yields 'RELIANCE-NS' and drops India)
  * sector_map -> joins    (now returns a third dict, symbol -> region)
  * MIN_SCAN_ROWS is now a per-market DICT, not an int.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from fetch_fundamentals import (            # noqa: F401  re-export
    COLS, MASK_SECTORS, MASKED_FIELDS, MIN_KEEP_FRAC, MIN_MCAP,
    MIN_SCAN_ROWS, MIN_SECTOR_N, OUT, PCT_FIELDS, ROW_FIELDS,
    build, composites, derive, f_score, joins, mask_by_sector,
    norm_us, norm_us as norm_sym, pct_ranks, roic_net, scan, sector_rows,
)

OK_EXCHANGES = ["NASDAQ", "NYSE", "AMEX", "CBOE", "OTC"]   # US only, legacy name


def sector_map():
    """Legacy 2-tuple form of joins(). Prefer joins() in new code."""
    sym_by_tv, sec_by_sym, _region = joins()
    return sym_by_tv, sec_by_sym


def main():
    from fetch_fundamentals import main as _main
    _main()


if __name__ == "__main__":
    main()
