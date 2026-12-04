#!/usr/bin/env python3
"""decisions_sync.py — bring the Model Hub up to date after a decision is written.

WHY (2026-10-26). The owner decision log (model-risk-platform/pipeline/decisions.json) reaches
the page through two built files: the feed web/data/mrm_models.json (engine_models.py copies
the log into `decisions` and counts `decisions_open` per entry) and the summary
web/data/mrm_hub.json (build_mrm_hub.py ranks the open ones and lists the decided ones).
Re-running the engine for one click would take minutes, so this patches just those fields of
the feed and rebuilds the summary — about a second. The next nightly engine run writes the
same values from scratch.

Called by serve_local.py after an Approve / Reject on the hub and by decisions_store.py's CLI.

  python3 pipeline/decisions_sync.py            patch the feed + rebuild mrm_hub.json
  python3 pipeline/decisions_sync.py --check    say what would change, write nothing
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FEED = ROOT / "web" / "data" / "mrm_models.json"
LOG = Path(os.environ.get("MRM_DECISIONS", ROOT.parent / "model-risk-platform" / "pipeline" / "decisions.json"))


def _write_compact(path, obj):
    """Same bytes layout as engine_models.write_json_atomic (compact, ASCII) via temp + rename."""
    text = json.dumps(obj, separators=(",", ":"), default=str)
    tmp = str(path) + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def patch_feed(feed, items):
    """Copy the log into the feed exactly as engine_models.py does. Returns the open count."""
    feed["decisions"] = items
    n_open = sum(1 for d in items if d.get("status") == "open")
    for m in feed.get("models") or []:
        m["decisions_open"] = sum(1 for d in items if d.get("model_id") == m.get("id") and d.get("status") == "open")
    for k in ("summary",):
        if isinstance(feed.get(k), dict):
            feed[k]["open_decisions"] = n_open
    counts = (feed.get("meta") or {}).get("counts")
    if isinstance(counts, dict):
        counts["open_decisions"] = n_open
    return n_open


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args(argv)
    items = (json.loads(LOG.read_text()) or {}).get("items") or []
    feed = json.loads(FEED.read_text())
    before = sum(1 for d in feed.get("decisions") or [] if d.get("status") == "open")
    if a.check:
        after = sum(1 for d in items if d.get("status") == "open")
        print(f"decisions_sync --check: feed has {before} open, log has {after} open; {len(items)} in the log")
        return 0
    n_open = patch_feed(feed, items)
    _write_compact(FEED, feed)
    sys.path.insert(0, str(ROOT / "pipeline"))
    import build_mrm_hub
    rc = build_mrm_hub.main(["--no-history"]) or 0
    print(f"decisions_sync: feed patched ({before} → {n_open} open of {len(items)}); mrm_hub.json rebuilt rc={rc}")
    return rc


if __name__ == "__main__":
    sys.exit(main())
