"""findings.py — queryable store of validated/rejected trading-signal findings
(docs/findings.jsonl), so a question like "what do we know about gaps" or
"what actually passed validation" gets a sourced one-liner instead of a
re-derivation from memory notes and audit write-ups scattered across the repo.

WHY. Findings accumulate in prose across memory notes (validated-trading-
findings.md, gap-board-findings.md, ...), audit docs (DCF_FORWARD_VALIDATION.md,
SIGNALS_ASSESSMENT.md) and edge-lab re-tests. Nothing else lets you grep them
by topic or verdict in one shot, or tells you which ones are still candidates
vs already rejected.

USAGE
  python3 -m cockpit.findings facts                       # newest 15
  python3 -m cockpit.findings facts gap down                # word filter (AND, substring, case-insensitive)
  python3 -m cockpit.findings facts --verdict validated     # verdict filter
  python3 -m cockpit.findings facts gap --all                # no 15-row cap
  from cockpit.findings import load, search, validate

DATA. docs/findings.jsonl — one JSON object per line:
  id, topics (list[str]), claim, metric, value, n, window, test,
  verdict (validated|rejected|candidate|shadow|descriptive), date, source.
`validate()` checks every row against this shape; run it after any hand-edit
of the file (tests/test_cockpit_findings.py runs it against the real file on
every test pass, so a broken row fails CI, not just a manual check).
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from cockpit.settings import ROOT

DATA_FILE = ROOT / "docs" / "findings.jsonl"
VERDICTS = {"validated", "rejected", "candidate", "shadow", "descriptive"}
REQUIRED_KEYS = ("id", "topics", "claim", "metric", "value", "n", "window", "test", "verdict", "date", "source")
DEFAULT_LIMIT = 15


def load(path: Path = DATA_FILE) -> list[dict[str, Any]]:
    """Read and parse every row of docs/findings.jsonl. Raises ValueError with
    a line number on malformed JSON — this is the fast, trusting reader used
    by facts_main; run validate() first if the file may have been hand-edited."""
    text = path.read_text(encoding="utf-8")
    rows: list[dict[str, Any]] = []
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        try:
            rows.append(json.loads(line))
        except json.JSONDecodeError as e:
            raise ValueError(f"{path}:{lineno}: invalid JSON ({e})") from e
    return rows


def _matches(row: dict[str, Any], words: list[str]) -> bool:
    """True iff every word (case-insensitive substring) appears somewhere in
    the row's id, claim, metric, test or topics."""
    if not words:
        return True
    haystack = " ".join([
        str(row.get("id", "")),
        str(row.get("claim", "")),
        str(row.get("metric", "")),
        str(row.get("test", "")),
        " ".join(row.get("topics", []) or []),
    ]).lower()
    return all(w.lower() in haystack for w in words)


def search(words: list[str] | None = None, verdict: str | None = None,
           rows: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Filter rows by AND-of-substring words and/or an exact verdict match.
    Returns newest-first by `date`. Pass `rows` to filter an already-loaded
    or synthetic list instead of re-reading the real file (tests use this)."""
    rows = load() if rows is None else rows
    words = words or []
    out = [r for r in rows if _matches(r, words) and (verdict is None or r.get("verdict") == verdict)]
    out.sort(key=lambda r: str(r.get("date", "")), reverse=True)
    return out


def _format_row(row: dict[str, Any]) -> str:
    topics = ",".join(row.get("topics", []) or [])
    return (
        f"[{row.get('verdict', '?'):<10}] {row.get('date', '?')}  {row.get('id', '?')}\n"
        f"    {row.get('claim', '')}\n"
        f"    metric={row.get('metric')}={row.get('value')} n={row.get('n')} window={row.get('window')}"
        f" test={row.get('test')}\n"
        f"    topics=[{topics}] source={row.get('source')}"
    )


def facts_main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    p = argparse.ArgumentParser(prog="cockpit facts", add_help=True,
                                 description="Query validated/rejected trading-signal findings (docs/findings.jsonl).")
    p.add_argument("words", nargs="*", help="substring filter words (AND, case-insensitive)")
    p.add_argument("--verdict", choices=sorted(VERDICTS), help="filter to one verdict")
    p.add_argument("--all", action="store_true", help="show every match, not just the newest 15")
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return int(e.code or 2)

    try:
        rows = load()
    except (FileNotFoundError, ValueError) as e:
        print(f"facts: {e}", file=sys.stderr)
        return 1

    matches = search(a.words, a.verdict, rows=rows)
    if not matches:
        qualifiers = []
        if a.verdict:
            qualifiers.append(f"verdict={a.verdict}")
        if a.words:
            qualifiers.append(f"words={a.words}")
        print("facts: no findings match" + (" " + " ".join(qualifiers) if qualifiers else ""))
        return 0

    shown = matches if a.all else matches[:DEFAULT_LIMIT]
    for row in shown:
        print(_format_row(row))
    if not a.all and len(matches) > DEFAULT_LIMIT:
        print(f"... {len(matches) - DEFAULT_LIMIT} more ({len(matches)} total; --all to show every match)")
    return 0


def validate(path: Path = DATA_FILE) -> list[str]:
    """Check docs/findings.jsonl against the required shape (see module
    docstring). Returns a list of human-readable error strings — empty list
    means the file is valid. Never raises for data problems (a missing file
    is reported as one error string) so a caller can print-and-exit."""
    errors: list[str] = []
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return [f"{path}: file not found"]

    seen_ids: set[str] = set()
    n_rows = 0
    for lineno, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        n_rows += 1
        try:
            row = json.loads(line)
        except json.JSONDecodeError as e:
            errors.append(f"line {lineno}: invalid JSON ({e})")
            continue
        if not isinstance(row, dict):
            errors.append(f"line {lineno}: not a JSON object")
            continue

        missing = [k for k in REQUIRED_KEYS if k not in row]
        if missing:
            errors.append(f"line {lineno} ({row.get('id', '?')}): missing keys {missing}")
        if "topics" in row and not isinstance(row["topics"], list):
            errors.append(f"line {lineno} ({row.get('id', '?')}): topics must be a list")
        if "verdict" in row and row["verdict"] not in VERDICTS:
            errors.append(f"line {lineno} ({row.get('id', '?')}): verdict {row['verdict']!r} not in {sorted(VERDICTS)}")

        rid = row.get("id")
        if rid:
            if rid in seen_ids:
                errors.append(f"line {lineno}: duplicate id {rid!r}")
            seen_ids.add(rid)

    if n_rows < 1:
        errors.append(f"{path}: no data rows")
    return errors


if __name__ == "__main__":
    # facts_main's contract is argv = words/flags only (no verb) -- that's
    # what cli.py will pass once "facts" is wired into COMMANDS (it strips
    # the command name before dispatch, same as cockpit.notify's main()).
    # Direct `python3 -m cockpit.findings facts ...` still types the verb, so
    # strip it here for consistency with the eventual `bin/cockpit facts ...`.
    _argv = sys.argv[1:]
    if _argv and _argv[0] == "facts":
        _argv = _argv[1:]
    raise SystemExit(facts_main(_argv))
