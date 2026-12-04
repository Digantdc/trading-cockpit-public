#!/usr/bin/env python3
"""M-027 — US 12-month sector-routed ranker (lane E3). Thin runner over models/M-027/code/.

  python3 pipeline/model_us_ranker.py panel      build artifacts/panel.parquet (outcome-blind, ~1-2 min)
  python3 pipeline/model_us_ranker.py validate   walk-forward validation -> artifacts/results.json (detach it)
  python3 pipeline/model_us_ranker.py card       MODEL_CARD.json + results tables from results.json
  python3 pipeline/model_us_ranker.py --score    web/data/us_ranker.json for today's US names (< 60 s)
      [--out PATH] [--check]   --check builds and validates the feed in memory, writes nothing

Data on disk only (SPEC §2); nothing here fetches. run_close_refresh.sh runs --score nightly (since 2026-10-30).
"""
import argparse
import sys
from pathlib import Path

CODE = Path(__file__).resolve().parents[1] / "models" / "M-027" / "code"
sys.path.insert(0, str(CODE))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", nargs="?", choices=["panel", "validate", "card", "score"], default=None)
    ap.add_argument("--score", action="store_true", help="score today's US names -> web/data/us_ranker.json")
    ap.add_argument("--out", default=None, help="output path for --score (default web/data/us_ranker.json)")
    ap.add_argument("--check", action="store_true", help="--score without writing")
    a = ap.parse_args(argv)
    cmd = "score" if a.score else a.cmd
    if cmd is None:
        ap.print_help()
        return 2
    if cmd == "panel":
        import m027_panel
        m027_panel.build()
    elif cmd == "validate":
        import m027_validate
        m027_validate.main()
    elif cmd == "card":
        import m027_card
        m027_card.main()
    elif cmd == "score":
        import m027_score
        return m027_score.main(out=a.out, check=a.check)
    return 0


if __name__ == "__main__":
    sys.exit(main())
