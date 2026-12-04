"""contracts.py — `cockpit contracts`: a schema contract per web/data/*.json
file the front end actually fetches, so a pipeline change that silently drops
or retypes a column is caught before the owner notices a blank column on the
live site (lane B-C, 2026-09-25).

WHY THIS EXISTS. Nothing today asserts that e.g. fundamentals.json still has
an `op_margin` column of numeric type after tonight's engine run. `build`
writes one small JSON contract per data file into tests/contracts/ (checked
in, human-diffable); `check` re-reads the real files and reports drift.

DISCOVERY. `build` finds its target file list itself, by regex-scanning the
TEXT of web/*.js (never by reading web/app.js "whole" into a Read tool — this
is a plain `Path.read_text()` + `re.finditer` in a script, which costs no
tokens and touches nothing an agent-facing guard hook cares about). Three
call shapes cover how this codebase references a data file:
  fetch(DATA_DIR + 'name.json')       <- _RE_DATA_DIR_CALL
  file: 'name.json'                   <- _RE_FILE_KEY   (the TABS registry)
  'data/name.json'                    <- _RE_LITERAL
A name containing "/" (bonds_hist/<symbol>.json's per-symbol files) is
skipped — that's a directory of many small files sharing one shape, not one
file with one schema, and grep-based discovery has no principled way to
enumerate "every symbol that might exist"; it is a known, deliberate gap.

SHAPE VOCABULARY mirrors cockpit/atlas.py's `_json_summary` (columnar /
row_list / row_dict_by_symbol / bespoke / list) for readability, but is its
own small implementation — contracts are meant to be an independent source of
truth, so a future change to atlas's summarizer can't silently change what a
contract considers "the schema" out from under this module.

TYPES are inferred from a bounded sample (first 200 rows) of each file, not a
full scan — these files run 1-20MB and build/check are on-demand operations,
not part of the 30-minute health loop, but there is no reason to parse
thousands of rows just to learn a column is a string. int+float in the same
column normalises to "number" (this codebase's JSON routinely mixes whole and
fractional values in the same numeric column) so ordinary sampling variance
doesn't flap the contract.

USAGE
  python3 -m cockpit.contracts build [--web-dir DIR] [--data-dir DIR] [--out-dir DIR]
  python3 -m cockpit.contracts check [--data-dir DIR] [--contracts-dir DIR]
  from cockpit.contracts import build, check

BREAKING vs FINE (check's own contract)
  BREAKING (exit 1): file missing, a required top-level key missing, a
  column present in the contract but gone from the file, or a column whose
  inferred type changed.
  FINE (exit 0 contribution): a new top-level key or a new column — additive
  changes are exactly what a growing platform does constantly and are never
  treated as drift.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

from cockpit.settings import ROOT, WEB_DIR, WEB_DATA_DIR

CONTRACTS_DIR = ROOT / "tests" / "contracts"
SAMPLE_N = 200

_RE_DATA_DIR_CALL = re.compile(r"DATA_DIR\s*\+\s*['\"]([A-Za-z0-9_.\-]+\.json)['\"]")
_RE_FILE_KEY = re.compile(r"file:\s*['\"]([A-Za-z0-9_./\-]+\.json)['\"]")
_RE_LITERAL = re.compile(r"['\"]data/([A-Za-z0-9_./\-]+\.json)['\"]")


# ==========================================================================
# Pure helpers — no filesystem beyond an already-read text/object. Unit-
# tested directly.
# ==========================================================================

def discover_from_text(text: str) -> set:
    """Every *.json data-file basename `text` (one web/*.js file's source)
    references, via any of the three known call shapes. Names containing
    "/" (a sub-directory of per-item files) are dropped."""
    names = set()
    for rx in (_RE_DATA_DIR_CALL, _RE_FILE_KEY, _RE_LITERAL):
        names.update(rx.findall(text or ""))
    return {n for n in names if "/" not in n}


def infer_type(v) -> str:
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    if isinstance(v, str):
        return "str"
    if isinstance(v, list):
        return "list"
    if isinstance(v, dict):
        return "dict"
    return type(v).__name__


def merge_type(a: str, b: str) -> str:
    if a == b:
        return a
    types = {a, b}
    if types <= {"int", "float", "number"}:
        return "number"
    if "null" in types:
        base = next(iter(types - {"null"}), "null")
        return f"{base}|null" if "|null" not in base else base
    return "mixed"


def detect_shape(obj) -> tuple:
    """(shape, top_level_keys) — top_level_keys is [] for a bare list."""
    if isinstance(obj, list):
        return "list", []
    if not isinstance(obj, dict):
        return "scalar", []
    top_keys = sorted(obj.keys())
    rows, cols = obj.get("rows"), obj.get("cols")
    if isinstance(cols, list) and isinstance(rows, list):
        return "columnar", top_keys
    if isinstance(rows, list):
        return "row_list", top_keys
    if isinstance(rows, dict):
        return "row_dict_by_symbol", top_keys
    return "bespoke", top_keys


def sample_rows(obj, shape: str, sample_n: int = SAMPLE_N) -> list:
    """Dict-shaped "rows" to sample for column typing, for every shape this
    module knows about — never more than `sample_n` of them."""
    if shape == "row_dict_by_symbol":
        rows = obj.get("rows") or {}
        return [v for v in list(rows.values())[:sample_n] if isinstance(v, dict)]
    if shape == "row_list":
        rows = obj.get("rows") or []
        return [r for r in rows[:sample_n] if isinstance(r, dict)]
    if shape == "list":
        return [r for r in obj[:sample_n] if isinstance(r, dict)]
    if shape == "columnar":
        cols, rows = obj.get("cols") or [], obj.get("rows") or []
        out = []
        for r in rows[:sample_n]:
            if isinstance(r, (list, tuple)):
                out.append(dict(zip(cols, r)))
        return out
    if shape == "bespoke":
        return [obj] if isinstance(obj, dict) else []
    return []


def infer_columns(rows: list) -> dict:
    columns: dict = {}
    for r in rows:
        for k, v in r.items():
            t = infer_type(v)
            columns[k] = merge_type(columns[k], t) if k in columns else t
    return dict(sorted(columns.items()))


def schema_of(obj, sample_n: int = SAMPLE_N) -> dict:
    """{shape, required_keys, columns} for an already-parsed JSON object."""
    shape, top_keys = detect_shape(obj)
    columns = infer_columns(sample_rows(obj, shape, sample_n))
    return {"shape": shape, "required_keys": top_keys, "columns": columns}


def diff_schema(contract: dict, current: dict) -> dict:
    """{missing_keys, added_keys, missing_columns, added_columns,
    type_changes, breaking} between a stored contract and a freshly computed
    schema_of(). `breaking` is True iff anything other than an addition
    changed — the one rule `check()`'s exit code follows."""
    c_keys, cur_keys = set(contract.get("required_keys", [])), set(current.get("required_keys", []))
    c_cols, cur_cols = contract.get("columns", {}), current.get("columns", {})
    missing_keys = sorted(c_keys - cur_keys)
    added_keys = sorted(cur_keys - c_keys)
    missing_columns = sorted(set(c_cols) - set(cur_cols))
    added_columns = sorted(set(cur_cols) - set(c_cols))
    type_changes = {k: (c_cols[k], cur_cols[k]) for k in c_cols
                     if k in cur_cols and cur_cols[k] != c_cols[k]}
    breaking = bool(missing_keys or missing_columns or type_changes)
    return {
        "missing_keys": missing_keys, "added_keys": added_keys,
        "missing_columns": missing_columns, "added_columns": added_columns,
        "type_changes": type_changes, "breaking": breaking,
    }


# ==========================================================================
# I/O wrappers
# ==========================================================================

def discover_data_files(web_dir: Path = WEB_DIR) -> set:
    names = set()
    for p in sorted(web_dir.glob("*.js")):
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        names.update(discover_from_text(text))
    return names


def build_contract(path: Path, sample_n: int = SAMPLE_N) -> dict:
    obj = json.loads(path.read_text(encoding="utf-8"))
    schema = schema_of(obj, sample_n)
    return {
        "file": path.name,
        "format": "json",
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        **schema,
    }


def build(web_dir: Path = WEB_DIR, data_dir: Path = WEB_DATA_DIR, out_dir: Path = CONTRACTS_DIR) -> dict:
    """Writes tests/contracts/<name>.json for every discovered file that
    exists under `data_dir` right now (a file the frontend references but
    the pipeline hasn't produced yet — e.g. an optional encrypted book — is
    silently skipped, not an error). Returns {name: contract}."""
    out_dir.mkdir(parents=True, exist_ok=True)
    written = {}
    for name in sorted(discover_data_files(web_dir)):
        path = data_dir / name
        if not path.is_file():
            continue
        try:
            contract = build_contract(path)
        except Exception as e:  # noqa: BLE001 - one bad file must not sink the whole build
            contract = {"file": name, "format": "json", "parse_error": str(e),
                        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        (out_dir / name).write_text(json.dumps(contract, indent=2) + "\n", encoding="utf-8")
        written[name] = contract
    return written


def check(data_dir: Path = WEB_DATA_DIR, contracts_dir: Path = CONTRACTS_DIR) -> tuple:
    """(rc, report_lines). rc is 1 iff ANY contract shows a breaking change
    (missing file/key/column or a type change); added keys/columns never
    trip it."""
    if not contracts_dir.is_dir():
        return 0, [f"contracts check: no contracts dir at {contracts_dir} (run `contracts build` first)"]

    lines = []
    any_breaking = False
    for cpath in sorted(contracts_dir.glob("*.json")):
        try:
            contract = json.loads(cpath.read_text(encoding="utf-8"))
        except Exception as e:
            lines.append(f"{cpath.name}: UNREADABLE contract ({e})")
            any_breaking = True
            continue
        name = contract.get("file", cpath.name)
        data_path = data_dir / name
        if not data_path.is_file():
            lines.append(f"{name}: MISSING (expected under {data_dir})")
            any_breaking = True
            continue
        try:
            obj = json.loads(data_path.read_text(encoding="utf-8"))
        except Exception as e:
            lines.append(f"{name}: PARSE ERROR ({e})")
            any_breaking = True
            continue
        current = schema_of(obj)
        d = diff_schema(contract, current)
        if not (d["breaking"] or d["added_keys"] or d["added_columns"]):
            lines.append(f"{name}: OK")
            continue
        if d["breaking"]:
            any_breaking = True
        tag = "BREAKING" if d["breaking"] else "ok (additive only)"
        lines.append(f"{name}: {tag}")
        if d["missing_keys"]:
            lines.append(f"  missing keys: {', '.join(d['missing_keys'])}")
        if d["missing_columns"]:
            lines.append(f"  missing columns: {', '.join(d['missing_columns'])}")
        if d["type_changes"]:
            changes = ", ".join(f"{k}: {old}->{new}" for k, (old, new) in d["type_changes"].items())
            lines.append(f"  type changes: {changes}")
        if d["added_keys"]:
            lines.append(f"  added keys (fine): {', '.join(d['added_keys'])}")
        if d["added_columns"]:
            lines.append(f"  added columns (fine): {', '.join(d['added_columns'])}")
    return (1 if any_breaking else 0), lines


def contracts_main(argv=None) -> int:
    argv = list(argv if argv is not None else [])
    ap = argparse.ArgumentParser(prog="cockpit contracts", description="schema contracts for web/data/*.json")
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="write tests/contracts/<name>.json from the real data files")
    b.add_argument("--web-dir", type=Path, default=WEB_DIR)
    b.add_argument("--data-dir", type=Path, default=WEB_DATA_DIR)
    b.add_argument("--out-dir", type=Path, default=CONTRACTS_DIR)

    c = sub.add_parser("check", help="compare stored contracts against the real data files now")
    c.add_argument("--data-dir", type=Path, default=WEB_DATA_DIR)
    c.add_argument("--contracts-dir", type=Path, default=CONTRACTS_DIR)

    args = ap.parse_args(argv)
    if args.cmd == "build":
        written = build(web_dir=args.web_dir, data_dir=args.data_dir, out_dir=args.out_dir)
        print(f"contracts build: wrote {len(written)} contract(s) to {args.out_dir}")
        for name in sorted(written):
            tag = "parse_error" if "parse_error" in written[name] else written[name].get("shape", "?")
            print(f"  {name}  ({tag})")
        return 0
    if args.cmd == "check":
        rc, lines = check(data_dir=args.data_dir, contracts_dir=args.contracts_dir)
        for line in lines:
            print(line)
        print("OK — no breaking schema changes" if rc == 0 else "BREAKING schema changes found")
        return rc
    ap.error(f"unknown command {args.cmd!r}")
    return 2  # pragma: no cover - ap.error() exits


if __name__ == "__main__":
    sys.exit(contracts_main(sys.argv[1:]))
