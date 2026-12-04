#!/usr/bin/env python3
"""export_model_outputs.py — run every models/*/export_outputs.py before engine_models (2026-09-03).

Each dashboard-native model card lives in models/<ID>/ (MODEL_CARD.json + DEVELOPMENT.md +
VALIDATION.md). A card that publishes a ranked list ships an `export_outputs.py` beside it: a
standalone script that reads web/data (or data/) and writes models/<ID>/outputs.json — the file
the card's `outputs.source` points at. Contract for that file: model-risk-platform/pipeline/
MODELS_SCHEMA.md, "schema v3 → exporter contract".

This runner is deliberately dumb: it runs each exporter in its own process with cwd = the
dashboard root, logs a failure and moves on. It exits 0 whatever happens — run_all.sh calls it
with `|| true` as well — so a broken exporter can never block the nightly. The engine then
reports that entry as outputs_status "empty" with the reason, which is the loud path we want.

    python3 pipeline/export_model_outputs.py            # all exporters
    python3 pipeline/export_model_outputs.py M-002 T-003  # only these ids
"""
import glob, json, os, subprocess, sys, time

DASH = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TIMEOUT_S = 600


def _rows_written(mdir):
    """Best-effort count of what the exporter produced, for the summary line only."""
    for name in ("outputs.json", "outputs.csv"):
        p = os.path.join(mdir, name)
        if not os.path.exists(p): continue
        try:
            if name.endswith(".json"):
                d = json.load(open(p))
                rows = d.get("rows") if isinstance(d, dict) else d
                return name, len(rows or [])
            with open(p) as fh: return name, max(sum(1 for _ in fh) - 1, 0)
        except Exception: return name, None
    return None, None


def main(argv):
    only = set(argv)
    scripts = sorted(glob.glob(os.path.join(DASH, "models", "*", "export_outputs.py")))
    if only: scripts = [s for s in scripts if os.path.basename(os.path.dirname(s)) in only]
    ok, failed, t0 = [], [], time.time()
    for s in scripts:
        mid = os.path.basename(os.path.dirname(s)); t1 = time.time()
        try:
            r = subprocess.run([sys.executable, s], cwd=DASH, capture_output=True, text=True, timeout=TIMEOUT_S)
            if r.returncode == 0:
                f, n = _rows_written(os.path.dirname(s))
                ok.append(mid)
                print(f"  [export] {mid}: ok in {time.time() - t1:.1f}s" + (f" → {f} ({n} rows)" if f else " (no outputs file written)"))
            else:
                failed.append(mid)
                tail = (r.stderr or r.stdout or "").strip().splitlines()[-3:]
                print(f"  [export] {mid}: FAILED rc={r.returncode} — " + " | ".join(tail))
        except subprocess.TimeoutExpired:
            failed.append(mid); print(f"  [export] {mid}: FAILED — timed out after {TIMEOUT_S}s")
        except Exception as e:
            failed.append(mid); print(f"  [export] {mid}: FAILED — {e}")
    print(f"export_model_outputs: {len(ok)} ok, {len(failed)} failed of {len(scripts)} exporters "
          f"in {time.time() - t0:.1f}s" + (f" — failed: {', '.join(failed)}" if failed else ""))
    return 0            # never blocks the run; the engine reports empty outputs loudly


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
