#!/usr/bin/env python3
"""build_mrm_boot.py — the SLIM Model Hub file every page loads at boot.

WHY (2026-09-17). web/data/mrm_models.json is 17MB raw / 1.9MB compressed and
was fetched on EVERY page, Home included, before the watchlist picker could
paint — because model picks become virtual watchlists in every tab's picker.
Measured: 76% of it is `tracking` history and the rest is dominated by
`outputs.recommendations` and `outputs.rows`, two identical 1.3MB copies. The
boot path uses almost none of that. Exactly what it reads, and nothing else:

  mrmVirtualLists()  id, outputs.as_of, outputs.recommendations[].symbol/.basket
  mrmBadge()         id, name, classification.class (model vs tool pill colour)

So this writes those fields only. The full file still ships and still loads —
lazily, when the Model Hub tab is opened. Same `models` shape as the full feed
for the fields it carries, so the app's consumers read either without a branch.

Idempotent, atomic, and it never writes a boot file from a feed it cannot read:
a missing or malformed mrm_models.json leaves any previous boot file in place,
and the app falls back to the full feed if the boot file is absent.
"""
import json
import os
import sys
from pathlib import Path

WEB_DATA = Path(__file__).resolve().parent.parent / "web" / "data"
SRC = WEB_DATA / "mrm_models.json"
OUT = WEB_DATA / "mrm_boot.json"


def slim(m):
    o = m.get("outputs") or {}
    recs = o.get("recommendations")
    if not isinstance(recs, list):
        recs = o.get("rows") if isinstance(o.get("rows"), list) else []
    keep = []
    for r in recs:
        if isinstance(r, dict) and r.get("symbol"):
            row = {"symbol": str(r["symbol"])}
            if r.get("basket") is True:
                row["basket"] = True
            keep.append(row)
    cls = (m.get("classification") or {}).get("class")
    return {
        "id": m.get("id"),
        "name": m.get("name"),
        **({"classification": {"class": cls}} if cls else {}),
        "outputs": {"as_of": o.get("as_of"), "recommendations": keep},
    }


def main():
    try:
        feed = json.loads(SRC.read_text())
    except Exception as e:                       # noqa: BLE001
        print(f"build_mrm_boot: cannot read {SRC.name} ({type(e).__name__}) — boot file left as it was")
        return 0
    models = feed.get("models")
    if not isinstance(models, list) or not models:
        print(f"build_mrm_boot: {SRC.name} carries no models array — boot file left as it was")
        return 0
    out = {"as_of": feed.get("as_of"), "boot": True, "models": [slim(m) for m in models if m.get("id")]}
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(out, separators=(",", ":")))
    os.replace(tmp, OUT)
    raw_full, raw_boot = SRC.stat().st_size, OUT.stat().st_size
    print(f"build_mrm_boot: {len(out['models'])} models -> {OUT.name} "
          f"{raw_boot / 1024:.0f}KB (full feed {raw_full / 1024:.0f}KB, {raw_full / max(raw_boot, 1):.0f}x smaller)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
