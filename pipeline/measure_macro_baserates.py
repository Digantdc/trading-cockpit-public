#!/usr/bin/env python3
"""Weekly re-measure of the Macro insight base rates -> data/insights_basetable.json.

For each face (gauges, fx, commodities, crypto) this imports
pipeline/baserates/<face>.py, runs its pre-registered rules (measure) and
refreshes that face's part file (data/insights_basetable_<face>.json, which
the face engine also reads for its extras). It then applies ONE
Benjamini-Hochberg q across every row of every face and re-labels each row
with the code-assigned contract label (insights_lib.label via
baserates.assemble): VALIDATED / PROVISIONAL / DESCRIPTIVE / NULL / FACT.

  python3 pipeline/measure_macro_baserates.py           weekly guard: skips unless the
                                                        basetable is > 6 days old, a
                                                        face is missing, or a rule
                                                        hash is not in the table
  python3 pipeline/measure_macro_baserates.py --force   re-measure now
  python3 pipeline/measure_macro_baserates.py --status  print the table summary only

No network, no IBKR. Reads the local stores only (data/xasset_history.parquet,
fx_series, the needed ohlcv tickers through pyarrow filters inside the face
modules). A face that raises keeps its PREVIOUS rows (flagged stale) so one
broken face never empties the others. Never raises out of main(); exit 0.
"""
from __future__ import annotations

import argparse
import datetime as _dt
import importlib
import json
import sys
import time
import traceback
from collections import Counter
from pathlib import Path

PIPE = Path(__file__).resolve().parent
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

MAX_AGE_DAYS = 6.0


def _now_iso() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _read(path: Path) -> dict:
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return {}


def measure_face(face: str, ctx: dict) -> dict:
    """Run one face's rules, refresh its part file, return {id: evidence}."""
    mod = importlib.import_module(f"baserates.{face}")
    c = dict(ctx)
    if face == "gauges":
        return mod.measure_part(c)["evidence"]
    if face == "fx":
        evs = mod.measure(c)
        mod.write_part(evs, errors=c.get("errors"))
        if c.get("errors"):
            print(f"WARN fx rule errors: {c['errors']}")
        return evs
    if face == "commodities":
        return mod.measure(c)  # writes its own part (evidence + transmission tables)
    if face == "crypto":
        evs = mod.measure(c)
        mod.write_part(evs, measured_at=c["measured_at"])
        return evs
    return mod.measure(c)


def due(BR, path: Path, faces, max_age: float) -> tuple[bool, str]:
    """Weekly guard. Due when the table is missing/older than max_age days, a
    face has no rows, or a current rule hash is not in the table."""
    t = BR.read_basetable(path)
    if not t.get("measured_at"):
        return True, "no basetable yet"
    age = BR.basetable_age_days(path)
    if age is None or age > max_age:
        return True, f"basetable {age:.1f} d old > {max_age:g}" if age is not None else "basetable age unknown"
    have = {e.get("rule_hash") for e in t.get("evidence", {}).values()}
    for f in faces:
        try:
            mod = importlib.import_module(f"baserates.{f}")
            rules = getattr(mod, "RULES", [])
        except Exception as e:
            return True, f"baserates.{f} import failed ({type(e).__name__})"
        if not any(e.get("face") == f for e in t.get("evidence", {}).values()):
            return True, f"no {f} rows"
        miss = [r["id"] for r in rules if BR.hash_rule(r) not in have]
        if miss:
            return True, f"{f}: {len(miss)} rule(s) not measured under the current hash ({miss[0]} ...)"
    return False, f"basetable {age:.1f} d old (weekly guard: <= {max_age:g})"


def run(faces, path: Path, force: bool = False, max_age: float = MAX_AGE_DAYS) -> dict | None:
    import baserates as BR

    if not force:
        is_due, why = due(BR, path, faces, max_age)
        if not is_due:
            print(f"measure_macro_baserates: skip ({why}); --force to re-measure")
            return None
        print(f"measure_macro_baserates: due ({why})")
    ctx = {"measured_at": _now_iso(), "today": _dt.date.today()}
    prev = BR.read_basetable(path)
    by_face, errors, timing = {}, {}, {}
    for f in faces:
        t0 = time.time()
        try:
            by_face[f] = measure_face(f, ctx)
        except Exception as e:  # keep the last good rows of this face
            errors[f] = f"{type(e).__name__}: {e}"[:300]
            old = {k: dict(v, stale=True) for k, v in prev.get("evidence", {}).items() if v.get("face") == f}
            if not old:  # fall back to the face's part file
                part = _read(BR.DATA / f"insights_basetable_{f}.json")
                old = {k: dict(v, stale=True, face=f) for k, v in part.get("evidence", {}).items()}
            by_face[f] = old
            print(f"WARN baserates.{f}: {errors[f]} (kept {len(old)} previous rows)")
            traceback.print_exc(limit=3)
        timing[f] = round(time.time() - t0, 1)
    table = BR.assemble(by_face, ctx["measured_at"])
    table["errors"] = errors
    table["faces"] = {f: {"rows": sum(1 for e in table["evidence"].values() if e.get("face") == f),
                          "labels": dict(Counter(e["label"] for e in table["evidence"].values() if e.get("face") == f)),
                          "seconds": timing.get(f), "stale": f in errors} for f in faces}
    table["labels"] = dict(Counter(e["label"] for e in table["evidence"].values()))
    table["note"] = ("Benjamini-Hochberg q across every test row of every face (FACT rows excluded); labels are "
                     "code-assigned by insights_lib.label. Rule hashes: data/insights_rule_ledger.json.")
    BR.write_basetable(table, path)
    return table


def summary(table: dict) -> str:
    lines = [f"basetable measured_at {table.get('measured_at')}  rows {len(table.get('evidence', {}))}  "
             f"BH tests {table.get('n_tests_bh')}  labels {table.get('labels')}"]
    for f, s in (table.get("faces") or {}).items():
        lines.append(f"  {f:12s} rows {s['rows']:3d}  {s['labels']}  {s.get('seconds')}s" + ("  STALE" if s.get("stale") else ""))
    if table.get("errors"):
        lines.append(f"  errors: {table['errors']}")
    return "\n".join(lines)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--force", action="store_true", help="re-measure even if the basetable is fresh")
    ap.add_argument("--status", action="store_true", help="print the current table summary; no measuring")
    ap.add_argument("--faces", default="gauges,fx,commodities,crypto")
    ap.add_argument("--max-age-days", type=float, default=MAX_AGE_DAYS)
    ap.add_argument("--out", default=None, help="basetable path (tests: a scratch file)")
    a = ap.parse_args(argv)
    try:
        import baserates as BR
        path = Path(a.out) if a.out else BR.BASETABLE
        faces = [f for f in a.faces.split(",") if f in BR.FACES]
        if a.status:
            print(summary(BR.read_basetable(path)))
            return 0
        t0 = time.time()
        table = run(faces, path, force=a.force, max_age=a.max_age_days)
        if table is not None:
            print(summary(table))
            print(f"measure_macro_baserates: wrote {path} in {time.time() - t0:.1f}s")
    except Exception as e:  # never fail the close run
        print(f"WARN measure_macro_baserates: {type(e).__name__}: {e}")
        traceback.print_exc(limit=5)
    return 0


if __name__ == "__main__":
    sys.exit(main())
