#!/usr/bin/env python3
"""M-011 Daily Picks -- exporter: ranks the CURRENT day's picks into outputs.csv.

Standalone; run with cwd = sp500-dashboard (called by pipeline/export_model_outputs.py
immediately before engine_models.py). Reads the live web/data/picks.json already built
by pipeline/engine_picks.py -- this script never re-runs the screen and never invents a
pick. It takes every row whose pick_date equals the latest pick_date in the file (both
tracks, both regions -- typically 3-8 names) and writes one CSV row each, carrying the
track, the FROZEN rationale as the thesis, and a rank-derived numeric column so the MRM
outputs table (which always sorts descending on one numeric column) recovers the
original per-track rank order: rank_score = 1/rank, so rank 1 sorts above rank 2.

Every row is screen=true: engine_picks.py already applied the full two-track gate
cascade (liquidity floor, earnings gate, sector cap, cooldown, per-track score/RS/ATR
and, for quality_dip, the Highs & Lows veto) before it ever reached picks_log.json, so
there is no separate "did it pass" flag to carry -- being in today's row set IS passing.

Never aborts the nightly run: if picks.json is missing, unreadable or has no rows, this
still writes a header-only outputs.csv and exits 0.

Run:  python3 models/M-011/export_outputs.py     (cwd must be sp500-dashboard)
"""
import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent                    # models/M-011
SRC = Path.cwd() / "web" / "data" / "picks.json"
OUT = ROOT / "outputs.csv"

FIELDS = ["symbol", "name", "sector", "track", "track_label", "rank", "rank_score",
          "screen", "thesis", "as_of"]


def main() -> int:
    rows, as_of = [], None
    try:
        d = json.loads(SRC.read_text())
        all_rows = d.get("rows") or []
        as_of = d.get("as_of")
        dates = sorted({r.get("pick_date") for r in all_rows if r.get("pick_date")})
        latest = dates[-1] if dates else None
        for r in all_rows:
            if latest and r.get("pick_date") != latest:
                continue
            rank = r.get("rank")
            rank_score = round(1.0 / rank, 4) if isinstance(rank, (int, float)) and rank else 0.0
            rows.append({
                "symbol": r.get("symbol"), "name": r.get("name"), "sector": r.get("sector"),
                "track": r.get("track"), "track_label": r.get("track_label"),
                "rank": rank, "rank_score": rank_score, "screen": True,
                "thesis": r.get("rationale") or "",
                "as_of": latest or as_of,
            })
    except Exception as e:                                  # noqa: BLE001 -- must exit 0 regardless
        print(f"M-011 export_outputs: could not read {SRC}: {e}")
        rows = []

    with OUT.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    stamp = rows[0]["as_of"] if rows else (as_of or "n/a")
    print(f"M-011 export_outputs: wrote {len(rows)} row(s) to outputs.csv (pick_date={stamp})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
