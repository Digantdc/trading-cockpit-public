"""bin/cockpit decisions — the owner decision log from the terminal (2026-10-26).

A thin pass-through to model-risk-platform/pipeline/decisions_store.py, the one writer of
decisions.json (the Model Hub's Approve / Reject buttons use the same module):

  bin/cockpit decisions                      every decision: verdict and action state
  bin/cockpit decisions --open               only the open ones
  bin/cockpit decisions show D-003
  bin/cockpit decisions decide D-003 approve|reject|option N [--note "..."]
  bin/cockpit decisions reopen D-003
  bin/cockpit decisions action D-003 doing|waiting|done [--summary ...] [--evidence ...] [--until ...]
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = Path(os.environ.get("MRM_PIPELINE", ROOT.parent / "model-risk-platform" / "pipeline"))


def main(argv=None) -> int:
    argv = list(argv or [])
    if not argv or argv[0].startswith("--"):
        argv = ["list"] + argv
    if str(STORE) not in sys.path:
        sys.path.insert(0, str(STORE))
    try:
        import decisions_store
    except ImportError as e:
        print(f"cockpit decisions: cannot load {STORE}/decisions_store.py ({e})", file=sys.stderr)
        return 2
    return int(decisions_store.main(argv) or 0)
