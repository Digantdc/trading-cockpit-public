#!/usr/bin/env python3
"""Shim: the MRM platform engine lives in the model-risk-platform repo (single source).
Runs it in-process so run_all.sh needs no path changes.

Then writes web/data/mrm_boot.json (2026-09-17): the slim file the dashboard
loads at boot instead of the 17MB full feed. Done here rather than as its own
run-script step so it follows mrm_models.json EVERYWHERE this shim runs — no job
can refresh the full feed and leave a stale boot file behind. See
build_mrm_boot.py for what it keeps and why."""
import os, runpy, sys
# Default: the model-risk-platform checkout that sits NEXT TO this repo
# (<parent>/model-risk-platform/pipeline/engine_models.py); MRM_ENGINE overrides it.
_PARENT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
ENGINE = os.environ.get("MRM_ENGINE", os.path.join(_PARENT, "model-risk-platform", "pipeline", "engine_models.py"))
rc = 0
try:
    runpy.run_path(ENGINE, run_name="__main__")
except SystemExit as e:                  # an engine that ends with sys.exit() must not skip the boot file
    rc = e.code if isinstance(e.code, int) else (0 if e.code is None else 1)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# Forward record (2026-10-16, assessment Wave D1): one scorer for every dated list the engine just saved
# (data/model_outputs.json) -> web/data/forward_record.json with naive AND Newey-West s.e. per model. Runs
# here so it always follows the lists; main([]) so the shim's argv is never parsed. Never fails the step.
try:
    import forward_record
    forward_record.main([])
except Exception as e:                   # noqa: BLE001
    print(f"WARN: forward_record failed ({type(e).__name__}: {e}) — the Hub keeps its own live read")
try:
    import build_mrm_boot
    build_mrm_boot.main()
except Exception as e:                   # noqa: BLE001 — the boot file must never fail the engine step
    print(f"WARN: build_mrm_boot failed ({type(e).__name__}: {e}) — the app falls back to the full feed")
# Model Hub v5 (2026-09-25): the estate summary web/data/mrm_hub.json (+ private KRI history)
# follows the feed here for the same reason as the boot file. main([]) so the shim's own argv
# is never parsed as builder flags.
try:
    import build_mrm_hub
    build_mrm_hub.main([])
except Exception as e:                   # noqa: BLE001 — the hub summary must never fail the engine step
    print(f"WARN: build_mrm_hub failed ({type(e).__name__}: {e}) — the hub shows its not-built note")
# Model Hub v6 (2026-09-30): the compact card feed web/data/mrm_cards.json follows the hub summary
# here for the same reason. main([]) so the shim's own argv is never parsed as builder flags.
try:
    import build_mrm_cards
    build_mrm_cards.main([])
except Exception as e:                   # noqa: BLE001 — the card feed must never fail the engine step
    print(f"WARN: build_mrm_cards failed ({type(e).__name__}: {e}) — the hub falls back to its previous pages")
sys.exit(rc)
