"""Rebuild web/data/watchlists.json (the frontend's watchlist-filter map).

Extracted from fetch_extras.py (2026-07-10): that writer is gated behind
ALLOW_YF=1 and never runs under the never-Yahoo policy, so WL_*.txt edits
stopped reaching the dashboard. This step needs no external data at all —
it parses the watchlist files and filters membership against symbols already
in data/ohlcv.parquet (the store defines the universe). Watchlist symbols
absent from the store are reported: they need a TV/IBKR history backfill
before they can appear in the filter.

REGIONS (2026-10-07). The `regions` map (symbol -> region) drives the picker's
Countries section and its index -> country nesting, the Model Hub outputs
market fallback and the Companies region tags. It used to come from a
hard-coded suffix list inherited from fetch_extras.region_of, written for the
eight-market tape: .SS/.SZ, .AX, .DE, .PA, .SW, .MI, .MC, .CO, .OL, .WA and .HE
all fell through to "US" and .AS/.ST/.L collapsed to "Europe", so 10,274 of
16,654 symbols were tagged US (3,703 are) and CN_Listed, AU_Listed and every
continental European index nested under the United States. The region now
comes from data/universe.csv's `region` column — the same strings every engine
keys its market constants by (markets.MARKETS) — and markets.market_of
(suffix -> market, longest suffix wins) covers what the column cannot: the
store's few non-universe keys (US preferred lines such as C/PN) and the two
watchlist stragglers the legacy fetch_extras path tagged "Europe" (BESI.AS,
SIVE.ST), which resolve to the Netherlands and Sweden.

"Europe" is therefore no longer a region value. Nothing in the front end
relies on it: the picker builds its country list from the values it finds, and
a saved `region:Europe` filter is reset to "all" by app.js wlValidVal (the `wl`
filter is re-derived each SGT day in any case). The 22 names must stay
identical to universe.csv / markets.MARKETS — the picker's REGION_ORDER and the
Model Hub market select compare them as plain strings.
"""
import json
import sys
import time
from collections import Counter
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import markets
from watchlists import parse_all

REGIONS = frozenset(markets.MARKETS)   # the 22 market names, as universe.csv writes them
LEGACY_BUCKETS = frozenset({"Europe"})  # pre-2026-08-30 fetch_extras tag; a bloc, not a market


def region_map(symbols, universe_csv=None):
    """{symbol: region} for `symbols`.

    universe.csv's `region` column is authoritative wherever it names a market;
    a blank tag, a legacy bucket ("Europe") or a symbol the universe does not
    carry falls back to markets.market_of (the suffix table). Also returns
    {symbol: universe_tag} for the symbols that fell back (None = absent), so the
    run log shows exactly which rows the column did not decide.
    """
    path = Path(universe_csv or config.UNIVERSE_CSV)
    tag = {}
    if path.exists():
        # keep_default_na: "NA" is a listed ticker (NA.TO), never a missing value
        uni = pd.read_csv(path, dtype=str, usecols=["symbol", "region"],
                          keep_default_na=False)
        tag = dict(zip(uni["symbol"], uni["region"].str.strip()))
    else:
        print(f"WARN: {path} missing — every region from the symbol suffix")
    out, fell = {}, {}
    for s in symbols:
        t = tag.get(s)
        if t and t not in LEGACY_BUCKETS:
            out[s] = t
        else:
            out[s] = markets.market_of(s)
            fell[s] = t
    return out, fell


def main():
    t0 = time.time()
    lists, alts = parse_all(verbose=False)
    # Asia main-index constituents (fetch_indices.py) shown as their own group
    idx_path = config.DATA_DIR / "asia_indices.json"
    index_lists = json.loads(idx_path.read_text()) if idx_path.exists() else {}
    lists.update(index_lists)

    long = pd.read_parquet(config.OHLCV_PARQUET, columns=["symbol", "date"])
    stored = set(long["symbol"].unique())

    # the store may hold the KOSDAQ/Taiwan-OTC variant instead (403870.KS -> .KQ)
    swap = {s: a for s, a in alts.items() if s not in stored and a in stored}
    lists = {name: [swap.get(s, s) for s in syms] for name, syms in lists.items()}

    missing = sorted({s for syms in lists.values() for s in syms} - stored)
    regions, fell = region_map(sorted(stored))

    wl_out = {"as_of": str(long["date"].max())[:10],
              "lists": {k: sorted({s for s in v if s in stored})
                        for k, v in lists.items() if k not in index_lists},
              "indices": {k: sorted({s for s in v if s in stored})
                          for k, v in index_lists.items()},
              "regions": regions}
    (config.WEB_DATA_DIR / "watchlists.json").write_text(
        json.dumps(wl_out, separators=(",", ":")))

    print(f"watchlists.json: {len(wl_out['lists'])} lists, "
          f"{len(wl_out['indices'])} indices, {len(stored)} symbols, "
          f"as_of {wl_out['as_of']}")
    print(f"per list: {[(k, len(v)) for k, v in wl_out['lists'].items()]}")
    by_reg = Counter(regions.values())
    print("regions: " + ", ".join(f"{r} {n}" for r, n in by_reg.most_common()))
    if fell:
        print(f"regions from suffix ({len(fell)}; universe.csv tag in brackets): "
              + ", ".join(f"{s} [{'absent' if t is None else (t or 'blank')}] -> {regions[s]}"
                          for s, t in sorted(fell.items())))
    unknown = sorted(set(regions.values()) - REGIONS)
    if unknown:
        print(f"WARN: region tag(s) with no markets.MARKETS entry — add the market there "
              f"or the engines price it with no constants: {unknown}")
    if missing:
        print(f"NOT IN STORE ({len(missing)}) — need TV/IBKR history backfill "
              f"before they show in the filter: {missing}")
    print(f"runtime {time.time()-t0:.1f}s")


if __name__ == "__main__":
    main()
