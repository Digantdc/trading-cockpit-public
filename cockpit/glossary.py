"""glossary.py — plain-English lookup over docs/glossary.toml, so "what is
iv_pctile" or "what does Sum/Sum mean" gets a sourced, worked-example answer
in the terminal instead of a hunt through three different guide docs.

WHY. CAPITAL_TAB_GUIDE.md, REVERSE_DCF_EXPLAINED.md and OPTIONS_METRICS_GUIDE.md
each explain their own tab well, but nothing lets you jump straight to one
term by its code name (or a loose word for it) without knowing which guide it
lives in, or whether it's a column, a rendering convention, or a methodology
label like "no measured edge".

USAGE
  python3 -m cockpit.glossary gloss hurdle          # exact key match
  python3 -m cockpit.glossary gloss "iv rank"        # loose match (spaces ok)
  python3 -m cockpit.glossary gloss --list            # every key + label
  from cockpit.glossary import load, find, validate

DATA. docs/glossary.toml — an array of [[term]] tables, each with:
  key (as in code), label, where, plain, example, formula, source_script,
  caveats. `validate()` checks every entry against this shape (via tomllib);
  run it after any hand-edit of the file.
"""
from __future__ import annotations

import argparse
import sys
import tomllib
from pathlib import Path
from typing import Any

from cockpit.settings import ROOT

DATA_FILE = ROOT / "docs" / "glossary.toml"
REQUIRED_KEYS = ("key", "label", "where", "plain", "example", "formula", "source_script", "caveats")
DEFAULT_LIMIT = 15


def load(path: Path = DATA_FILE) -> list[dict[str, Any]]:
    """Parse docs/glossary.toml and return its list of [[term]] entries.
    Raises tomllib.TOMLDecodeError on malformed TOML, or ValueError if the
    file has no top-level `term` array at all."""
    with path.open("rb") as f:
        data = tomllib.load(f)
    terms = data.get("term")
    if not isinstance(terms, list):
        raise ValueError(f"{path}: no top-level [[term]] array found")
    return terms


def _norm(s: str) -> str:
    return s.strip().lower().replace("-", "_").replace(" ", "_")


def find(query: str, terms: list[dict[str, Any]] | None = None) -> list[dict[str, Any]]:
    """Match a query against every term's key (exact match wins outright) or
    a substring of its normalized key / label. Returns [] for no match, one
    entry for an exact or unambiguous match, or several for a loose query
    that hits more than one term (e.g. "iv")."""
    terms = load() if terms is None else terms
    q = _norm(query)
    if not q:
        return []

    exact = [t for t in terms if _norm(str(t.get("key", ""))) == q]
    if exact:
        return exact

    loose = [
        t for t in terms
        if q in _norm(str(t.get("key", ""))) or q in str(t.get("label", "")).lower()
    ]
    return loose


def _format_full(term: dict[str, Any]) -> str:
    return (
        f"{term.get('key', '?')} -- {term.get('label', '')}\n"
        f"where: {term.get('where', '')}\n"
        f"plain: {term.get('plain', '')}\n"
        f"example: {term.get('example', '')}\n"
        f"formula: {term.get('formula', '')}\n"
        f"source: {term.get('source_script', '')}\n"
        f"caveats: {term.get('caveats', '')}"
    )


def _format_compact(term: dict[str, Any]) -> str:
    return f"{term.get('key', '?'):<20} {term.get('label', '')}"


def gloss_main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    p = argparse.ArgumentParser(prog="cockpit gloss", add_help=True,
                                 description="Look up a Trading Cockpit term (docs/glossary.toml).")
    p.add_argument("term", nargs="*", help="term key or a loose word/phrase for it (quote multi-word queries)")
    p.add_argument("--list", action="store_true", help="list every key + label, no detail")
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return int(e.code or 2)

    try:
        terms = load()
    except (FileNotFoundError, ValueError, tomllib.TOMLDecodeError) as e:
        print(f"gloss: {e}", file=sys.stderr)
        return 1

    if a.list:
        for t in sorted(terms, key=lambda t: str(t.get("key", ""))):
            print(_format_compact(t))
        return 0

    query = " ".join(a.term).strip()
    if not query:
        print("gloss: no term given. Try: gloss <term>  or  gloss --list", file=sys.stderr)
        return 2

    matches = find(query, terms=terms)
    if not matches:
        print(f"gloss: no entry matches '{query}'. Try: gloss --list")
        return 0

    if len(matches) == 1:
        print(_format_full(matches[0]))
        return 0

    # Ambiguous loose query: stay inside the line budget by listing compactly
    # rather than printing every match's full 7-line detail.
    print(f"gloss: '{query}' matches {len(matches)} entries -- be more specific, or pick one:")
    for t in matches[:DEFAULT_LIMIT]:
        print(_format_compact(t))
    if len(matches) > DEFAULT_LIMIT:
        print(f"... {len(matches) - DEFAULT_LIMIT} more")
    return 0


def validate(path: Path = DATA_FILE) -> list[str]:
    """Check docs/glossary.toml against the required shape (see module
    docstring). Returns a list of human-readable error strings — empty list
    means the file is valid. Never raises (a missing file or bad TOML is
    reported as one error string) so a caller can print-and-exit."""
    errors: list[str] = []
    try:
        with path.open("rb") as f:
            data = tomllib.load(f)
    except FileNotFoundError:
        return [f"{path}: file not found"]
    except tomllib.TOMLDecodeError as e:
        return [f"{path}: invalid TOML ({e})"]

    terms = data.get("term")
    if not isinstance(terms, list):
        return [f"{path}: no top-level [[term]] array found"]
    if not terms:
        errors.append(f"{path}: [[term]] array is empty")

    seen_keys: set[str] = set()
    for i, term in enumerate(terms):
        loc = f"term[{i}]"
        if not isinstance(term, dict):
            errors.append(f"{loc}: not a table")
            continue
        loc = f"term[{i}] ({term.get('key', '?')})"

        missing = [k for k in REQUIRED_KEYS if k not in term]
        if missing:
            errors.append(f"{loc}: missing keys {missing}")
        for k in REQUIRED_KEYS:
            if k in term and (not isinstance(term[k], str) or not term[k].strip()):
                errors.append(f"{loc}: '{k}' must be a non-empty string")

        key = term.get("key")
        if isinstance(key, str) and key:
            if key in seen_keys:
                errors.append(f"{loc}: duplicate key {key!r}")
            seen_keys.add(key)

    return errors


if __name__ == "__main__":
    # gloss_main's contract is argv = term words/flags only (no verb) -- same
    # convention as cockpit.findings.facts_main. Direct `python3 -m
    # cockpit.glossary gloss ...` still types the verb, so strip it here.
    _argv = sys.argv[1:]
    if _argv and _argv[0] == "gloss":
        _argv = _argv[1:]
    raise SystemExit(gloss_main(_argv))
