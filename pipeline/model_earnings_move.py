#!/usr/bin/env python3
"""M-026 earnings-move + IV-crush model (US) — thin runner. The model lives in models/M-026/code/.

    python3 pipeline/model_earnings_move.py --score          # nightly: web/data/earnings_moves.json + forward log (<60 s)
    python3 pipeline/model_earnings_move.py panel            # rebuild models/M-026/artifacts/panel.parquet (~30 s)
    python3 pipeline/model_earnings_move.py validate         # walk-forward validation + final fit (detach it: ~15 min)
    python3 pipeline/model_earnings_move.py scoreboard       # score matured forward issues -> forward/scoreboard.json
    python3 pipeline/model_earnings_move.py panel validate --score   # steps run in the order given

Detached:  nohup python3 pipeline/model_earnings_move.py panel validate > models/M-026/artifacts/validate.out 2>&1 &
Reads data on disk only (earnings ledger, US daily bars, IBKR IV30 history, universe, fundamentals, options/calendar
JSON); never fetches. See models/M-026/SPEC.md (frozen) and MODEL_CARD.json.
"""
from __future__ import annotations

import sys
from pathlib import Path

CODE = Path(__file__).resolve().parents[1] / "models" / "M-026" / "code"
sys.path.insert(0, str(CODE))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    steps = [a.lstrip("-") for a in argv]
    bad = [s for s in steps if s not in ("panel", "validate", "score", "scoreboard")]
    if bad:
        print(f"unknown step(s): {bad}\n{__doc__}", file=sys.stderr)
        return 2
    for s in steps:
        if s == "panel":
            import m026_panel
            m026_panel.build_panel()
        elif s == "validate":
            import m026_validate
            m026_validate.run()
        elif s == "score":
            import m026_score
            rc = m026_score.main()
            if rc:
                return rc
        elif s == "scoreboard":
            import m026_score
            m026_score.scoreboard(write=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
