"""cockpit/query.py -- two lookups over the atlas cockpit/atlas.py builds:
`where <term>` (find where a tab/column/function/data-file/script lives) and
`schema <file>` (a data file's shape without opening it). Both exist so a
Claude session answers "where does X live" / "what's in Y" from a handful of
JSON reads instead of grepping web/app.js or python/jq-ing web/data/*.json.

Each command is split into a pure function (search() / resolve_file_entry()
+ format_schema()) that works on an already-loaded atlas dict, and a thin
*_main(argv) CLI wrapper that ensures freshness, loads the atlas JSON off
disk and prints. The pure functions are what tests exercise directly --
no repo dependency, no file I/O -- per the split cli.py's own modules use
(see cockpit/cli.py: "Each subcommand lives in its own module with a
`main(argv) -> int`"; this module serves two commands, hence two *_main
functions plus a small main(argv) that dispatches between them for
standalone use (`python3 -m cockpit.query where <term>`).

Freshness: both commands rebuild the atlas first (quietly, via
cockpit.atlas.build(verbose=False)) if atlas/ is missing or any of its 4
JSON outputs is older than 24h -- the same rule the task spec gives for
`where`, applied to `schema` too since it reads the same files.json.
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from cockpit.atlas import ATLAS_DIR
from cockpit.atlas import build as atlas_build

REQUIRED_ATLAS_FILES = ("codemap_web.json", "codemap_pipeline.json", "files.json", "jobs.json")
FRESHNESS_SECONDS = 24 * 3600


# --------------------------------------------------------------------------
# loading + freshness
# --------------------------------------------------------------------------

def _load_json(name: str) -> dict:
    p = ATLAS_DIR / name
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


def load_atlas() -> dict:
    """The 4 atlas JSON outputs combined under web/pipeline/files/jobs keys.
    Missing or unparsable files degrade to {} rather than raising -- search()
    tolerates that (see its own docstring)."""
    return {
        "web": _load_json("codemap_web.json"),
        "pipeline": _load_json("codemap_pipeline.json"),
        "files": _load_json("files.json"),
        "jobs": _load_json("jobs.json"),
    }


def load_files_atlas() -> dict:
    return _load_json("files.json")


def atlas_is_fresh() -> bool:
    if not ATLAS_DIR.exists():
        return False
    now = time.time()
    mtimes = []
    for name in REQUIRED_ATLAS_FILES:
        p = ATLAS_DIR / name
        if not p.exists():
            return False
        mtimes.append(p.stat().st_mtime)
    return (now - min(mtimes)) <= FRESHNESS_SECONDS


def _ensure_fresh() -> None:
    if not atlas_is_fresh():
        atlas_build(verbose=False)


# --------------------------------------------------------------------------
# where <term>
# --------------------------------------------------------------------------

def _score(term: str, primary: str, secondary: str = ""):
    """None = no match. Lower = better: 0 exact, 1 prefix, 2 substring of the
    primary (name/id/key), 3 substring only of secondary context (a title,
    docstring first line, or nav label)."""
    t = term.lower()
    p = (primary or "").lower()
    if t == p:
        return 0
    if p.startswith(t):
        return 1
    if t in p:
        return 2
    if secondary and t in secondary.lower():
        return 3
    return None


def search(atlas: dict, term: str) -> list:
    """Case-insensitive substring search over an already-loaded atlas dict
    (see load_atlas()) across tab ids/titles, web js function/const/class
    names, column keys, pipeline module/def/class names (+ docstrings),
    web/data + data/ file names, run_*.sh script names (+ the pipeline
    scripts they invoke) and launchd job labels. Returns
    {kind, name, location, context, score} dicts, BEST MATCH FIRST (score
    asc, then kind, then name) -- callers slice to their own line budget.

    Pure and offline: every `atlas.get(...)` access tolerates a missing or
    partial dict, so a test can hand this a hand-built 2-key fake atlas
    instead of the real repo's.
    """
    hits = []
    web = atlas.get("web") or {}
    pipeline = atlas.get("pipeline") or {}
    files = atlas.get("files") or {}
    jobs = atlas.get("jobs") or {}

    for tab_id, t in (web.get("tabs") or {}).items():
        label = t.get("nav_label") or t.get("title") or ""
        s = _score(term, tab_id, label)
        if s is None:
            continue
        ctx = f"-> {', '.join(t.get('files') or []) or 'no file'}"
        if t.get("prep"):
            ctx += f"; prep={t['prep']}"
        hits.append({"kind": "tab", "name": tab_id,
                      "location": f"web/app.js:{t['start']}-{t['end']}", "context": ctx, "score": s})

    for fname, info in (web.get("files") or {}).items():
        for it in info.get("items") or []:
            s = _score(term, it["name"])
            if s is None:
                continue
            hits.append({"kind": f"js_{it['kind']}", "name": it["name"],
                          "location": f"web/{fname}:{it['start']}-{it['end']}", "context": "", "score": s})

    for key, sites in (web.get("column_index") or {}).items():
        s = _score(term, key)
        if s is None:
            continue
        first = sites[0] if sites else {}
        extra = f" (+{len(sites) - 1} more site(s))" if len(sites) > 1 else ""
        hits.append({"kind": "column", "name": key, "location": f"web/app.js:{first.get('line', '?')}",
                      "context": f"scope={first.get('scope', '?')}{extra}", "score": s})

    for fname, info in (pipeline.get("files") or {}).items():
        doc = info.get("docstring_first_line") or ""
        s = _score(term, fname[:-3] if fname.endswith(".py") else fname, doc)
        if s is not None:
            hits.append({"kind": "py_module", "name": fname,
                          "location": f"pipeline/{fname}:1-{info.get('line_count', '?')}",
                          "context": doc[:70], "score": s})
        for it in info.get("items") or []:
            s = _score(term, it["name"])
            if s is None:
                continue
            hits.append({"kind": f"py_{it['kind']}", "name": it["name"],
                          "location": f"pipeline/{fname}:{it['start']}-{it['end']}", "context": "", "score": s})

    for bucket, prefix in ((files.get("web_data") or {}, "web/data"),
                            (files.get("data_top_level") or {}, "data")):
        for name, entry in bucket.items():
            s = _score(term, name)
            if s is not None:
                bits = [entry.get("format", "?")]
                if entry.get("row_count") is not None:
                    bits.append(f"{entry['row_count']:,} rows")
                if entry.get("as_of"):
                    bits.append(f"as_of={entry['as_of']}")
                hits.append({"kind": "data_file", "name": name, "location": f"{prefix}/{name}",
                              "context": ", ".join(bits), "score": s})
            # also search WITHIN the file's own column/key names (e.g. a
            # valuation.json row field like req_g0) -- not just the filename.
            for col in entry.get("columns") or []:
                col_name = col if isinstance(col, str) else col.get("name", "")
                cs = _score(term, col_name)
                if cs is None:
                    continue
                hits.append({"kind": "data_column", "name": col_name, "location": f"{prefix}/{name}",
                              "context": f"column of {name}", "score": cs})

    for script, calls in (jobs.get("run_scripts") or {}).items():
        s = _score(term, script)
        if s is not None:
            hits.append({"kind": "run_script", "name": script, "location": script,
                          "context": f"{len(calls)} pipeline call(s)", "score": s})
        for call in calls:
            s = _score(term, call)
            if s is None:
                continue
            hits.append({"kind": "run_script_call", "name": call, "location": script,
                          "context": f"invoked by {script}", "score": s})

    for j in jobs.get("launchd") or []:
        s = _score(term, j.get("label") or "", j.get("file") or "")
        if s is None:
            continue
        hits.append({"kind": "launchd_job", "name": j.get("label") or j.get("file") or "?",
                      "location": j.get("file", ""), "context": "", "score": s})

    hits.sort(key=lambda h: (h["score"], h["kind"], h["name"]))
    return hits


def where_main(argv) -> int:
    argv = list(argv)
    term = " ".join(argv).strip()
    if not term:
        print("usage: cockpit where <term>", file=sys.stderr)
        return 2
    _ensure_fresh()
    atlas = load_atlas()
    hits = search(atlas, term)
    if not hits:
        print(f"where: no match for {term!r} (searched tabs, functions, columns, data files, scripts).")
        return 0
    shown = hits[:25]
    for h in shown:
        ctx = f"  ({h['context']})" if h["context"] else ""
        print(f"{h['kind']:<16} {h['name']:<30} {h['location']:<40}{ctx}")
    if len(hits) > len(shown):
        print(f"... {len(hits) - len(shown)} more match(es) not shown -- narrow the term")
    return 0


# --------------------------------------------------------------------------
# schema <file>
# --------------------------------------------------------------------------

def resolve_file_entry(files_atlas: dict, file_ref: str):
    """(category, path_prefix, name, entry) for the file `file_ref` names,
    matched by basename against files.json's web_data then data_top_level
    buckets -- or None if it isn't in the atlas (data/ subfolders and
    anything under a data/ subfolder are out of scope for `schema`; see
    files.json's data_subfolders for the folder-level summary instead)."""
    base = Path(file_ref).name
    for cat, prefix in (("web_data", "web/data"), ("data_top_level", "data")):
        bucket = files_atlas.get(cat) or {}
        if base in bucket:
            return cat, prefix, base, bucket[base]
    return None


def format_schema(cat: str, prefix: str, name: str, entry: dict) -> list:
    """<=30 printable lines: format/size/mtime, shape, rows, columns (+
    dtypes for parquet) or top-level keys for a bespoke file, as_of/method
    if present, writers, readers."""
    lines = [f"{prefix}/{name}",
             f"format={entry.get('format', '?')}  size={entry.get('size_human', '?')}  "
             f"mtime={entry.get('mtime', '?')}"]
    if entry.get("shape"):
        lines.append(f"shape={entry['shape']}")
    if entry.get("row_count") is not None:
        lines.append(f"rows={entry['row_count']:,}")
    if entry.get("as_of"):
        lines.append(f"as_of={entry['as_of']}")
    for k in ("method", "built_at", "fetched_at"):
        if entry.get(k):
            lines.append(f"{k}={str(entry[k])[:100]}")

    cols = entry.get("columns")
    if cols:
        is_parquet = cat == "data_top_level" and entry.get("format") == "parquet"
        col_strs = [f"{c['name']}:{c['dtype']}" for c in cols] if is_parquet else list(cols)
        lines.append(f"columns ({len(col_strs)}):")
        per_line = 5 if is_parquet else 7
        shown_cols = col_strs[:60]
        for i in range(0, len(shown_cols), per_line):
            lines.append("  " + ", ".join(shown_cols[i:i + per_line]))
        if len(col_strs) > len(shown_cols):
            lines.append(f"  ... {len(col_strs) - len(shown_cols)} more")
    elif entry.get("top_keys"):
        lines.append(f"top_keys: {', '.join(entry['top_keys'])}")

    if entry.get("parse_error"):
        lines.append(f"parse_error={entry['parse_error']}")

    lines.append(f"writers: {', '.join(entry.get('writers') or []) or '(none found)'}")
    lines.append(f"readers: {', '.join(entry.get('readers') or []) or '(none found)'}")
    return lines[:30]


def schema_main(argv) -> int:
    argv = list(argv)
    if not argv:
        print("usage: cockpit schema <file>", file=sys.stderr)
        return 2
    file_ref = argv[0]
    _ensure_fresh()
    files_atlas = load_files_atlas()
    found = resolve_file_entry(files_atlas, file_ref)
    if not found:
        print(f"schema: {file_ref!r} not in atlas/files.json (web/data/*.json or top-level data/* only; "
              "run `python3 -m cockpit.atlas build` if it was just added)", file=sys.stderr)
        return 1
    for line in format_schema(*found):
        print(line)
    return 0


# --------------------------------------------------------------------------
# standalone dispatch: python3 -m cockpit.query <where|schema> ...
# --------------------------------------------------------------------------

def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        print("usage: python3 -m cockpit.query <where|schema> <args...>", file=sys.stderr)
        return 2
    cmd, rest = argv[0], argv[1:]
    if cmd == "where":
        return where_main(rest)
    if cmd == "schema":
        return schema_main(rest)
    print(f"cockpit.query: unknown subcommand {cmd!r} (where|schema)", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
