"""cockpit/atlas.py -- builds the platform "atlas": a generated, queryable
index of this repo so a Claude session can look a thing up instead of
grepping web/app.js (1.6MB) or shelling out ls/grep/python probes against
pipeline/ and web/data/*.json. A token audit found ~3,700 grep/sed probes into
app.js, ~7,400 ls/grep/sed explorations of pipeline/ and docs, and ~4,700
python/jq one-liners to learn data-file schemas across recent sessions --
this exists to make all three near-zero-cost.

`python3 -m cockpit.atlas build` (also the default with no args) regenerates
everything under ATLAS_DIR (repo_root/atlas/, git-ignored -- see .gitignore's
"cockpit runtime state" block) in well under 60s with no network calls.
Every extractor here is regex/heuristic-based, not a real JS/Python parser --
that is a deliberate trade: fast, dependency-free and regenerable beats
perfectly correct for an index whose job is "point a session at the right
50 lines", not "be a source of truth". Heuristics are documented inline
where they matter.

Outputs (all under atlas/):
  codemap_web.json       -- top-level function/const/class ranges for the 6
                             web/*.js files that matter, the TABS registry
                             (tab id -> data file(s), title, prep fn, line
                             range) and a column-key index (C('key', ...)
                             call sites).
  codemap_pipeline.json  -- module docstring first line, line count and every
                             top-level def/class range for every pipeline/*.py.
  files.json             -- schema summary (format, size, rows, columns,
                             as_of, writers, readers) for every web/data/*.json
                             and top-level data/* file + data/ subfolder.
  jobs.json               -- parsed com.digant.*.plist launchd jobs plus the
                             ordered list of pipeline scripts each run_*.sh
                             invokes.
  ATLAS.md                -- <=300-line human/Claude-readable digest of all
                             of the above: tabs -> files -> writers; jobs ->
                             scripts; biggest files; where to look for what.
  CODEMAP.md              -- the web + pipeline codemaps rendered as Markdown
                             sections (this is "the section in CODEMAP.md"
                             the spec for points 1/2 asks for; codemap_web.json
                             / codemap_pipeline.json are the machine-readable
                             twins of the same data).

Every JSON file carries `generated_at` (local ISO timestamp) and `git_head`
(short sha) at its top level so a session can tell how fresh it is at a
glance -- `cockpit/query.py` uses that (well, the files.json mtime -- see
its module docstring) to decide whether to rebuild before answering.
"""
from __future__ import annotations

import json
import plistlib
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

from cockpit.settings import ROOT, DATA_DIR, WEB_DIR, WEB_DATA_DIR

ATLAS_DIR = ROOT / "atlas"

# The 6 front-end files the spec calls out as worth mapping. Order matters
# only for output stability.
WEB_JS_FILES = ["app.js", "home.js", "company.js", "company_charts.js",
                 "briefing.js", "bf_tabs.js"]

# Generic renderers app.js runs for EVERY TABS-driven tab -- tabCfg (=
# TABS[tab]) drives their behaviour, so there is no per-tab render function
# to discover; a tab's own hook (if any) is its `prep:` entry instead. See
# extract_tabs() and the "shared_render_pipeline" key in the built JSON.
SHARED_RENDER_PIPELINE = [
    "loadTab", "render", "renderControls", "renderChips", "renderGuide",
    "renderBriefing", "renderChart", "renderTable", "renderTabChrome",
]


# --------------------------------------------------------------------------
# shared helpers
# --------------------------------------------------------------------------

def _git_head_short() -> str:
    try:
        r = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--short", "HEAD"],
                            capture_output=True, text=True, timeout=5)
        sha = r.stdout.strip()
        return sha if r.returncode == 0 and sha else "unknown"
    except Exception:
        return "unknown"


def _generated_at() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _meta() -> dict:
    return {"generated_at": _generated_at(), "git_head": _git_head_short()}


def _fmt_bytes(n) -> str:
    n = float(n)
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024:
            return f"{n:.0f}{unit}" if unit == "B" else f"{n:.1f}{unit}"
        n /= 1024
    return f"{n:.1f}TB"


def _read_text(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def _split_lines(text: str) -> list:
    """text.split("\\n") with the trailing phantom entry a final newline
    produces stripped off, so len(lines) matches what an editor calls the
    last line number instead of overcounting by one (every file in this repo
    ends with a trailing newline, which would otherwise push every LAST
    top-level item's `end` one line past real EOF)."""
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


# --------------------------------------------------------------------------
# 1. web/*.js codemap: top-level function/const/class ranges
# --------------------------------------------------------------------------

_FUNC_RE = re.compile(r'^(?P<indent>[ \t]*)function\s+(?P<name>[A-Za-z_$][\w$]*)\s*\(')
_CONST_RE = re.compile(r'^(?P<indent>[ \t]*)const\s+(?P<name>[A-Za-z_$][\w$]*)\s*=')
_CLASS_RE = re.compile(r'^(?P<indent>[ \t]*)class\s+(?P<name>[A-Za-z_$][\w$]*)\b')
_ARROW_HINT_RE = re.compile(r'=>|^\s*function\b|^\s*async\b')


def extract_js_top_level(text: str) -> list:
    """Top-level function/const/class items with 1-based start/end line
    ranges (end = line before the next top-level item; EOF for the last).

    HEURISTIC: "top-level" = the SHALLOWEST indent at which `function name(`,
    `const name =` or `class Name` appear anywhere in the file. This is exact
    for the 4 files written as classic top-level scripts (app.js, home.js,
    company.js, briefing.js -- indent 0) and for the 2 wrapped in a single
    `(function(){ ... })();` IIFE (company_charts.js, bf_tabs.js -- indent 2,
    detected automatically, not hardcoded). It can misfire on a file whose
    true top level mixes indents in an unusual way; none of the 6 target
    files do. `const` items also carry `callable` (True when the RHS looks
    like an arrow function / `function` expression on its opening line) --
    kept as a hint, not a filter, so plain data consts (TABS, US_ONLY_TABS,
    ...) still show up for `where`.
    """
    lines = _split_lines(text)
    n = len(lines)
    matches = []  # [lineno, indent_len, kind, name, callable]
    for i, line in enumerate(lines, start=1):
        m = _FUNC_RE.match(line)
        if m:
            matches.append([i, len(m.group("indent").expandtabs()), "function", m.group("name"), True])
            continue
        m = _CLASS_RE.match(line)
        if m:
            matches.append([i, len(m.group("indent").expandtabs()), "class", m.group("name"), True])
            continue
        m = _CONST_RE.match(line)
        if m:
            rhs = line[m.end():]
            matches.append([i, len(m.group("indent").expandtabs()), "const", m.group("name"),
                             bool(_ARROW_HINT_RE.search(rhs))])
    if not matches:
        return []
    base = min(mm[1] for mm in matches)
    top = sorted((mm for mm in matches if mm[1] == base), key=lambda mm: mm[0])
    items = []
    for idx, (lineno, _indent, kind, name, callable_) in enumerate(top):
        end = (top[idx + 1][0] - 1) if idx + 1 < len(top) else n
        items.append({"kind": kind, "name": name, "start": lineno, "end": end, "callable": callable_})
    return items


# --------------------------------------------------------------------------
# 2. TABS registry (app.js only) + nav labels (web/index.html)
# --------------------------------------------------------------------------

_TAB_KEY_RE = re.compile(r"^  ([A-Za-z_$][\w$]*): \{$")
_TAB_ASSIGN_RE = re.compile(r"^TABS\.([A-Za-z_$][\w$]*)\s*=\s*\{$")
_FILE_KEY_RE = re.compile(r"\b(?:file|extraFile):\s*'([^']+)'")
_TITLE_RE = re.compile(r"\btitle:\s*'((?:[^'\\]|\\.)*)'")
_PREP_RE = re.compile(r"\bprep:\s*([A-Za-z_$][\w$]*)")
_COLKEY_RE = re.compile(r"C\(\s*'([A-Za-z_][\w]*)'")
_NAV_RE = re.compile(r'data-tab="([a-zA-Z_][\w]*)"[^>]*>([^<]*)<')


def extract_tabs(app_js_text: str) -> dict:
    """The tab registry: `const TABS = { home: {...}, ma: {...}, ... };`
    (discovered, not hardcoded to a line number) plus the 3 tabs bolted on
    afterwards as `TABS.name = {...};` statements (watchlist, mbonds, mrm --
    kept out of the literal because they need helpers defined later in the
    file). For each tab: its line range, `file`/`extraFile` value(s), `title`,
    a `prep:` hook if it has one (the closest thing to a per-tab render
    function -- see SHARED_RENDER_PIPELINE for the generic one every tab
    shares), and the column keys it defines via the shared `C('key', ...)`
    column factory.
    """
    lines = _split_lines(app_js_text)
    n = len(lines)

    start = next((i for i, l in enumerate(lines, 1) if l.rstrip() == "const TABS = {"), None)
    raw = []  # dicts with name/start/end/source
    if start:
        literal_end = n
        for i in range(start, n):
            if lines[i].rstrip() == "};":
                literal_end = i + 1
                break
        siblings = [(i + 1, m.group(1)) for i, l in enumerate(lines[start:literal_end - 1], start=start)
                    if (m := _TAB_KEY_RE.match(l))]
        for idx, (lineno, name) in enumerate(siblings):
            end = siblings[idx + 1][0] - 1 if idx + 1 < len(siblings) else literal_end - 1
            raw.append({"name": name, "start": lineno, "end": end, "source": "literal"})

    for i, l in enumerate(lines, start=1):
        m = _TAB_ASSIGN_RE.match(l)
        if not m:
            continue
        end_i = n
        for j in range(i, n):
            if lines[j].rstrip() == "};":
                end_i = j + 1
                break
        raw.append({"name": m.group(1), "start": i, "end": end_i, "source": "assignment"})

    tabs = {}
    for item in raw:
        block = "\n".join(lines[item["start"] - 1:item["end"]])
        files = sorted({m.group(1) for m in _FILE_KEY_RE.finditer(block)})
        title_m = _TITLE_RE.search(block)
        prep_m = _PREP_RE.search(block)
        col_keys = sorted({m.group(1) for m in _COLKEY_RE.finditer(block)})
        tabs[item["name"]] = {
            "start": item["start"], "end": item["end"], "source": item["source"],
            "title": title_m.group(1) if title_m else None,
            "files": files,
            "prep": prep_m.group(1) if prep_m else None,
            "column_keys": col_keys,
        }
    return tabs


def extract_nav_labels(index_html_text: str) -> dict:
    """tab id -> its nav button's visible label, from web/index.html
    `data-tab="id"` buttons. First occurrence wins (a couple of ids -- e.g.
    ibd_* -- share a submenu whose parent has no data-tab of its own)."""
    out = {}
    for m in _NAV_RE.finditer(index_html_text):
        tab_id, label = m.group(1), m.group(2).strip()
        if label and tab_id not in out:
            out[tab_id] = label
    return out


def build_column_index(app_js_text: str, js_items: list, tabs: dict) -> dict:
    """column key -> every `C('key', ...)` call site in app.js, tagged with
    its enclosing scope: the TABS tab it falls inside if any (checked first,
    since tab blocks nest inside the single top-level `TABS` const), else the
    enclosing top-level function/const (e.g. `identityCols`, `oddsCols`,
    `RVOL_COL` -- helpers spread into several tabs' `columns:` arrays), else
    "top-level". This IS a clear, reliable pattern (580 call sites, one
    factory function) -- see ATLAS.md for the one thing it does not resolve
    (spread-in helper keys are attributed to the helper, not to every tab
    that spreads it; cross-reference tabs[*].column_keys for that -- it
    already unions in anything textually inside the tab's own block, which
    covers direct C() calls but not keys pulled in only via ...spread()).
    """
    lines = _split_lines(app_js_text)
    tab_ranges = sorted(((v["start"], v["end"], k) for k, v in tabs.items()), key=lambda t: t[0])
    item_ranges = sorted(((it["start"], it["end"], it["name"]) for it in js_items), key=lambda t: t[0])

    def scope_for(lineno: int) -> str:
        for s, e, name in tab_ranges:
            if s <= lineno <= e:
                return f"tab:{name}"
        for s, e, name in item_ranges:
            if s <= lineno <= e:
                return name
        return "top-level"

    index: dict = {}
    for i, line in enumerate(lines, start=1):
        for m in _COLKEY_RE.finditer(line):
            index.setdefault(m.group(1), []).append({"line": i, "scope": scope_for(i)})
    return index


def build_codemap_web(verbose: bool) -> dict:
    files_out = {}
    all_items_by_file = {}
    for fname in WEB_JS_FILES:
        path = WEB_DIR / fname
        if not path.exists():
            files_out[fname] = {"error": "missing"}
            continue
        text = _read_text(path)
        items = extract_js_top_level(text)
        all_items_by_file[fname] = (text, items)
        files_out[fname] = {
            "path": f"web/{fname}",
            "size_bytes": path.stat().st_size,
            "line_count": len(_split_lines(text)),
            "top_level_indent": None,  # filled in below, once per file
            "item_count": len(items),
            "items": items,
        }
    # top_level_indent is informative context, not load-bearing; compute it
    # properly (indent actually used) instead of the placeholder above.
    for fname, (text, items) in all_items_by_file.items():
        # re-derive the base indent the same way extract_js_top_level did
        base = 0
        for line in text.split("\n"):
            m = _FUNC_RE.match(line) or _CONST_RE.match(line) or _CLASS_RE.match(line)
            if m:
                base = len(m.group("indent").expandtabs())
                break
        files_out[fname]["top_level_indent"] = base

    app_text, app_items = all_items_by_file.get("app.js", ("", []))
    tabs = extract_tabs(app_text) if app_text else {}
    index_html = WEB_DIR / "index.html"
    nav_labels = extract_nav_labels(_read_text(index_html)) if index_html.exists() else {}
    for tab_id, nav_label in nav_labels.items():
        if tab_id in tabs:
            tabs[tab_id]["nav_label"] = nav_label
    column_index = build_column_index(app_text, app_items, tabs) if app_text else {}

    out = dict(_meta())
    out["files"] = files_out
    out["tabs"] = tabs
    out["tabs_note"] = (
        "TABS is declared only in app.js (const TABS = {...}; plus "
        "TABS.watchlist/.mbonds/.mrm = {...}; assignments bolted on after "
        "helpers they need are defined). home.js (renderHome2) and "
        "company.js/company_charts.js (Company View, boot-captured via "
        "CV_BOOT) render independently and do not use the TABS registry -- "
        "confirmed: grep found zero TABS references and zero C('key', ...) "
        "column-factory calls outside app.js."
    )
    out["shared_render_pipeline"] = SHARED_RENDER_PIPELINE
    out["shared_render_pipeline_note"] = (
        "Every TABS-driven tab is rendered by this SAME generic sequence "
        "(tabCfg = TABS[tab] drives what differs) -- there is no per-tab "
        "render function to look up. A tab's own hook, if it has one, is "
        "its `prep:` entry (see tabs[*].prep, e.g. ma -> computeMaStack). "
        "One known special case NOT captured structurally: loadTab() "
        "hand-reshapes commodities.json rows (`if (tab === 'commodities')`) "
        "before the shared pipeline sees them -- grep loadTab in app.js if "
        "a commodities question needs that line."
    )
    out["column_index"] = column_index
    out["column_index_note"] = (
        f"{len(column_index)} distinct column keys from {sum(len(v) for v in column_index.values())} "
        "C('key', label, tooltip, opts) call sites in app.js (the only file using this factory). "
        "Each entry's scope is the enclosing TABS tab (tab:<id>) or top-level helper function/const "
        "(e.g. identityCols, oddsCols, RVOL_COL) the call sits inside."
    )
    if verbose:
        print(f"  codemap_web: {len(files_out)} js files, {len(tabs)} tabs, {len(column_index)} column keys")
    return out


# --------------------------------------------------------------------------
# 3. pipeline/*.py codemap
# --------------------------------------------------------------------------

_PY_DEF_RE = re.compile(r'^(?:async\s+def|def)\s+([A-Za-z_]\w*)\s*\(')
_PY_CLASS_RE = re.compile(r'^class\s+([A-Za-z_]\w*)\b')
_PY_DOCSTRING_RE = re.compile(r'''^[ \t]*(?:[rRbBuU]{0,2})("""|\'\'\')''')


def extract_py_module(text: str) -> tuple:
    """(docstring_first_line, line_count, items). Top level in Python is
    unambiguous (indent 0), so this is exact, unlike the JS heuristic."""
    lines = _split_lines(text)
    n = len(lines)

    doc_first = None
    j = 1 if lines and lines[0].startswith("#!") else 0
    while j < n and lines[j].strip() == "":
        j += 1
    if j < n:
        m = _PY_DOCSTRING_RE.match(lines[j])
        if m:
            quote = m.group(1)
            rest = lines[j][m.end() - len(quote):]
            body = rest[len(quote):]
            end = body.find(quote)
            doc_first = (body[:end] if end != -1 else body).strip()

    matches = []
    for i, line in enumerate(lines, start=1):
        m = _PY_DEF_RE.match(line)
        if m:
            matches.append((i, "def", m.group(1)))
            continue
        m = _PY_CLASS_RE.match(line)
        if m:
            matches.append((i, "class", m.group(1)))
    matches.sort(key=lambda t: t[0])
    items = []
    for idx, (lineno, kind, name) in enumerate(matches):
        end = matches[idx + 1][0] - 1 if idx + 1 < len(matches) else n
        items.append({"kind": kind, "name": name, "start": lineno, "end": end})
    return doc_first, n, items


def build_codemap_pipeline(verbose: bool) -> dict:
    files_out = {}
    pipeline_dir = ROOT / "pipeline"
    py_files = sorted(p for p in pipeline_dir.glob("*.py") if ".bak" not in p.name)
    for path in py_files:
        try:
            text = _read_text(path)
        except Exception as e:
            files_out[path.name] = {"error": str(e)}
            continue
        doc_first, line_count, items = extract_py_module(text)
        files_out[path.name] = {
            "path": f"pipeline/{path.name}",
            "docstring_first_line": doc_first,
            "line_count": line_count,
            "item_count": len(items),
            "items": items,
        }
    out = dict(_meta())
    out["files"] = files_out
    if verbose:
        print(f"  codemap_pipeline: {len(files_out)} python files")
    return out


# --------------------------------------------------------------------------
# 4. files.json: web/data/*.json + top-level data/* + data/ subfolders
# --------------------------------------------------------------------------

_ENVELOPE_SCALAR_KEYS = ("as_of", "method", "generated_at", "built_at", "fetched_at")


def _json_summary(path: Path) -> dict:
    try:
        with path.open("r", encoding="utf-8") as f:
            obj = json.load(f)
    except Exception as e:
        return {"parse_error": str(e)}
    if isinstance(obj, list):
        return {"top_level_type": "list", "row_count": len(obj)}
    if not isinstance(obj, dict):
        return {"top_level_type": type(obj).__name__}

    out = {"top_keys": list(obj.keys())}
    rows, cols = obj.get("rows"), obj.get("cols")
    if isinstance(cols, list) and isinstance(rows, list):
        out["shape"] = "columnar"          # on-disk write_json(columnar=True) form
        out["columns"] = cols
        out["row_count"] = len(rows)
    elif isinstance(rows, list):
        out["shape"] = "row_list"
        out["row_count"] = len(rows)
        keys = set()
        for r in rows:
            if isinstance(r, dict):
                keys.update(r.keys())
        out["columns"] = sorted(keys)
    elif isinstance(rows, dict):
        out["shape"] = "row_dict_by_symbol"   # e.g. fundamentals.json, valuation.json
        out["row_count"] = len(rows)
        keys = set()
        for v in rows.values():
            if isinstance(v, dict):
                keys.update(v.keys())
        out["columns"] = sorted(keys)
    else:
        out["shape"] = "bespoke"   # no rows/cols envelope -- e.g. home.json, world_cap.json

    for k in _ENVELOPE_SCALAR_KEYS:
        v = obj.get(k)
        if isinstance(v, (str, int, float)):
            out[k] = v
    return out


def _parquet_summary(path: Path) -> dict:
    """Metadata only -- pyarrow reads the footer, never the row groups, so
    this is safe (and near-instant) even on the 700+MB ohlcv.parquet."""
    try:
        import pyarrow.parquet as pq
        pf = pq.ParquetFile(str(path))
        return {
            "shape": "parquet",
            "row_count": pf.metadata.num_rows,
            "columns": [{"name": f.name, "dtype": str(f.type)} for f in pf.schema_arrow],
        }
    except Exception as e:
        return {"parse_error": str(e)}


def _file_entry(path: Path, mention_texts: dict) -> dict:
    st = path.stat()
    fmt = path.suffix.lstrip(".").lower() or "none"
    entry = {
        "size_bytes": st.st_size,
        "size_human": _fmt_bytes(st.st_size),
        "mtime": datetime.fromtimestamp(st.st_mtime).astimezone().isoformat(timespec="seconds"),
        "format": fmt,
    }
    if fmt == "json":
        entry.update(_json_summary(path))
    elif fmt == "parquet":
        entry.update(_parquet_summary(path))
    name = path.name
    entry["writers"] = sorted(n for n, text in mention_texts["pipeline"].items() if name in text)
    entry["readers"] = sorted(
        set(n for n, text in mention_texts["web"].items() if name in text) |
        set(entry["writers"])   # spec: readers = web/*.js AND pipeline/*.py mentioning it
    )
    return entry


def _mention_texts() -> dict:
    """Read every pipeline/*.py and web/*.js ONCE so writer/reader lookups
    for ~80 data files are substring checks against in-memory text instead
    of ~80 x 94 fresh file reads."""
    pipeline_texts = {}
    for p in (ROOT / "pipeline").glob("*.py"):
        if ".bak" in p.name:
            continue
        try:
            pipeline_texts[p.name] = _read_text(p)
        except Exception:
            pass
    web_texts = {}
    for p in WEB_DIR.glob("*.js"):
        try:
            web_texts[p.name] = _read_text(p)
        except Exception:
            pass
    return {"pipeline": pipeline_texts, "web": web_texts}


def build_files_atlas(verbose: bool) -> dict:
    t0 = time.time()
    mentions = _mention_texts()

    web_data = {}
    for p in sorted(WEB_DATA_DIR.glob("*.json")):
        if ".bak" in p.name:
            continue
        web_data[p.name] = _file_entry(p, mentions)

    data_top_level = {}
    subfolders = {}
    if DATA_DIR.exists():
        for p in sorted(DATA_DIR.iterdir()):
            if p.name.startswith(".") or ".bak" in p.name:
                continue
            if p.is_dir():
                files = [f for f in p.rglob("*") if f.is_file()]
                total = sum(f.stat().st_size for f in files)
                latest = max((f.stat().st_mtime for f in files), default=p.stat().st_mtime)
                subfolders[p.name] = {
                    "file_count": len(files),
                    "total_bytes": total,
                    "total_size_human": _fmt_bytes(total),
                    "latest_mtime": datetime.fromtimestamp(latest).astimezone().isoformat(timespec="seconds"),
                }
            elif p.is_file():
                data_top_level[p.name] = _file_entry(p, mentions)

    out = dict(_meta())
    out["web_data"] = web_data
    out["data_top_level"] = data_top_level
    out["data_subfolders"] = subfolders
    out["note"] = (
        "web_data = every web/data/*.json (skip *.bak*). data_top_level = files directly "
        "under data/ (skip dotfiles and *.bak*; *.parquet read via pyarrow footer metadata "
        "only, never loaded -- see ohlcv.parquet, 700+MB). data_subfolders = data/*/ "
        "summarized (file_count/size/latest mtime), not recursed into per-file. writers = "
        "pipeline/*.py whose source mentions the filename; readers = that set UNION "
        "web/*.js mentioning it (a pipeline script mentioning a filename can be either "
        "-- grep the writers list's script for `write_json`/`to_parquet` near the mention "
        "to disambiguate a specific case)."
    )
    if verbose:
        print(f"  files.json: {len(web_data)} web/data json, {len(data_top_level)} data/ top-level, "
              f"{len(subfolders)} data/ subfolders  ({time.time() - t0:.1f}s)")
    return out


# --------------------------------------------------------------------------
# 5. jobs.json: launchd plists + run_*.sh pipeline-script sequences
# --------------------------------------------------------------------------

_PLIST_LABEL_RE = re.compile(r"<key>Label</key>\s*<string>([^<]+)</string>")
_PLIST_PA_BLOCK_RE = re.compile(r"<key>ProgramArguments</key>\s*<array>(.*?)</array>", re.S)
_PLIST_STRING_RE = re.compile(r"<string>([^<]*)</string>")


def _parse_plist(path: Path) -> dict:
    label = program_arguments = start_calendar_interval = keep_alive = None
    error = None
    try:
        with path.open("rb") as f:
            d = plistlib.load(f)
        label = d.get("Label")
        program_arguments = d.get("ProgramArguments")
        start_calendar_interval = d.get("StartCalendarInterval")
        keep_alive = d.get("KeepAlive")
    except Exception as e:
        error = str(e)
        # Best-effort regex fallback so one malformed plist (seen in the
        # wild: `--market=IN` inside an XML *comment*, and `--` is illegal
        # inside an XML comment body, which breaks the whole document) still
        # yields a usable Label/ProgramArguments instead of an empty record.
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
            m = _PLIST_LABEL_RE.search(text)
            label = m.group(1) if m else None
            pa_m = _PLIST_PA_BLOCK_RE.search(text)
            if pa_m:
                program_arguments = _PLIST_STRING_RE.findall(pa_m.group(1))
        except Exception:
            pass
    return {
        "file": path.name,
        "label": label,
        "program_arguments": program_arguments,
        "start_calendar_interval": start_calendar_interval,
        "keep_alive": keep_alive,
        "parse_error": error,
    }


_PIPELINE_CALL_RE = re.compile(r'pipeline/([A-Za-z0-9_]+\.py)')


def build_jobs_atlas(verbose: bool) -> dict:
    launchd = []
    agents_dir = Path.home() / "Library" / "LaunchAgents"
    for p in sorted(agents_dir.glob("com.digant.*.plist")):
        launchd.append(_parse_plist(p))

    run_scripts = {}
    for p in sorted(ROOT.glob("run_*.sh")):
        try:
            text = _read_text(p)
        except Exception:
            continue
        run_scripts[p.name] = [m.group(1) for m in _PIPELINE_CALL_RE.finditer(text)]

    out = dict(_meta())
    out["launchd"] = launchd
    out["run_scripts"] = run_scripts
    out["note"] = (
        "launchd = every ~/Library/LaunchAgents/com.digant.*.plist (label, ProgramArguments, "
        "StartCalendarInterval, KeepAlive); a parse_error means plistlib rejected the XML "
        "(regex fallback still fills label/program_arguments where possible) -- see "
        "com.digant.sp500dashboard.close.plist: its comment block contains literal '--' "
        "inside an XML comment (`--market=IN`), which is invalid XML; not fixed here, "
        "out of this lane's scope (no edits outside cockpit/ + tests/). run_scripts = "
        "each repo-root run_*.sh's `pipeline/*.py` mentions in file order (duplicates kept "
        "-- a script can invoke the same engine twice)."
    )
    if verbose:
        n_err = sum(1 for j in launchd if j["parse_error"])
        print(f"  jobs.json: {len(launchd)} launchd jobs ({n_err} parse errors), {len(run_scripts)} run_*.sh scripts")
    return out


# --------------------------------------------------------------------------
# ATLAS.md + CODEMAP.md digests
# --------------------------------------------------------------------------

def _render_codemap_md(web_atlas: dict, pipeline_atlas: dict) -> str:
    lines = ["# CODEMAP", "", f"_generated_at={web_atlas['generated_at']} git_head={web_atlas['git_head']}_", ""]
    lines.append("## web/*.js")
    lines.append("")
    for fname, info in web_atlas["files"].items():
        if "error" in info:
            lines.append(f"### {fname} -- {info['error']}")
            continue
        lines.append(f"### {fname} ({info['line_count']} lines, {_fmt_bytes(info['size_bytes'])}, "
                      f"top-level indent={info['top_level_indent']})")
        for it in info["items"]:
            tag = it["kind"] + ("*" if it["kind"] == "const" and not it["callable"] else "")
            lines.append(f"- `{tag}` **{it['name']}** L{it['start']}-{it['end']}")
        lines.append("")
    lines.append("(`const*` = plain data const, not an arrow/function const.)")
    lines.append("")
    lines.append("## TABS registry (app.js)")
    lines.append("")
    for tab_id, t in web_atlas["tabs"].items():
        files_s = ", ".join(t["files"]) or "(none -- see tabs_note)"
        prep_s = f" prep={t['prep']}" if t["prep"] else ""
        lines.append(f"- **{tab_id}** ({t.get('nav_label') or t['title'] or ''}) -> {files_s}"
                      f" L{t['start']}-{t['end']}{prep_s}")
    lines.append("")
    lines.append("## pipeline/*.py")
    lines.append("")
    for fname, info in pipeline_atlas["files"].items():
        if "error" in info:
            lines.append(f"### {fname} -- {info['error']}")
            continue
        doc = info["docstring_first_line"] or "(no docstring)"
        lines.append(f"### {fname} ({info['line_count']} lines) -- {doc}")
        for it in info["items"]:
            lines.append(f"- `{it['kind']}` **{it['name']}** L{it['start']}-{it['end']}")
        lines.append("")
    return "\n".join(lines)


def _render_atlas_md(web_atlas: dict, pipeline_atlas: dict, files_atlas: dict, jobs_atlas: dict) -> str:
    L = []
    L.append("# ATLAS -- start here")
    L.append("")
    L.append(f"_generated_at={web_atlas['generated_at']} git_head={web_atlas['git_head']}_ "
              "-- regenerate: `python3 -m cockpit.atlas build` (<60s, no network). "
              "Look things up with `cockpit where <term>` / `cockpit schema <file>` "
              "instead of grepping app.js or web/data/*.json directly.")
    L.append("")

    L.append("## Tabs -> data file(s) -> writer script(s)")
    L.append("")
    L.append("| tab id | nav label | file(s) | writer script(s) |")
    L.append("|---|---|---|---|")
    for tab_id, t in web_atlas["tabs"].items():
        fs = t["files"]
        writers = sorted({w for f in fs for w in files_atlas["web_data"].get(f, {}).get("writers", [])})
        L.append(f"| {tab_id} | {t.get('nav_label') or t['title'] or ''} | {', '.join(fs) or '-'} "
                  f"| {', '.join(writers) or '-'} |")
    L.append("")
    L.append("Home (`home` tab) has no TABS file -- see `web/app.js` `renderHome()` (built from "
              "`web/data/home.json`, itself built by `pipeline/build_home.py`). Company View "
              "(`web/company.js` + `web/company_charts.js`) and the Bonds/Model-Hub extra tabs "
              "(`watchlist`, `mbonds`, `mrm` -- bolted on via `TABS.x = {...}`) are separate "
              "subsystems; see codemap_web.json's `tabs_note`.")
    L.append("")

    L.append("## Jobs -> scripts they run (in order)")
    L.append("")
    for label_file, scripts in jobs_atlas["run_scripts"].items():
        if not scripts:
            continue
        L.append(f"- **{label_file}**: " + " -> ".join(scripts))
    L.append("")
    L.append("launchd jobs (label, schedule source): " +
              "; ".join(f"{j['label'] or j['file']}" + (" [PARSE ERROR]" if j["parse_error"] else "")
                        for j in jobs_atlas["launchd"]))
    L.append("")

    L.append("## Biggest files")
    L.append("")
    all_files = [(f"web/data/{n}", e) for n, e in files_atlas["web_data"].items()]
    all_files += [(f"data/{n}", e) for n, e in files_atlas["data_top_level"].items()]
    all_files.sort(key=lambda t: -t[1].get("size_bytes", 0))
    for name, e in all_files[:15]:
        rows = e.get("row_count")
        L.append(f"- `{name}` -- {e.get('size_human', '?')}" + (f", {rows:,} rows" if rows else ""))
    L.append("")

    L.append("## Where to look for what")
    L.append("")
    L.append("- **A tab's columns / rendering**: `atlas/codemap_web.json` -> `tabs.<id>` for its "
              "file(s)/line range/prep hook, `column_index` for where a specific column key is "
              "defined (`C('key', ...)` call sites in app.js). Rendering itself is generic -- see "
              "`shared_render_pipeline` -- not per-tab.")
    L.append("- **A pipeline script's functions**: `atlas/codemap_pipeline.json` -> `files.<name>.items`.")
    L.append("- **A data file's schema**: `cockpit schema <file>` (or `atlas/files.json` directly) "
              "-- format, rows, columns, as_of, writers, readers.")
    L.append("- **What runs when**: `atlas/jobs.json` -- launchd schedule + each run_*.sh's script order.")
    L.append("- **Anything else**: `cockpit where <term>` searches tab ids/titles, function/const/class "
              "names, column keys, data file names and script names in one shot.")
    L.append("")

    L.append("## Gaps / known limits")
    L.append("")
    L.append("- JS top-level extraction is indent-heuristic, not a real parser (see "
              "`extract_js_top_level` docstring in `cockpit/atlas.py`).")
    L.append("- `column_index` scopes a `C()` call to the tab or helper function it TEXTUALLY sits "
              "inside; a key only reachable via `...someHelper()` spread is filed under the helper, "
              "not under every tab that spreads it in (cross-check `tabs.<id>.column_keys`, which "
              "already covers direct calls).")
    n_plist_err = sum(1 for j in jobs_atlas["launchd"] if j["parse_error"])
    if n_plist_err:
        L.append(f"- {n_plist_err} launchd plist(s) failed strict XML parsing (regex fallback used); "
                  "see `jobs.json`'s `note`.")
    L.append("- writers/readers in `files.json` are filename-mention greps, not a read/write call-site "
              "check -- a pipeline script mentioning a filename may only read it.")
    L.append("")
    return "\n".join(L)


# --------------------------------------------------------------------------
# orchestration
# --------------------------------------------------------------------------

def build(verbose: bool = True) -> dict:
    t0 = time.time()
    ATLAS_DIR.mkdir(parents=True, exist_ok=True)

    if verbose:
        print(f"building atlas -> {ATLAS_DIR} ...")

    web_atlas = build_codemap_web(verbose)
    pipeline_atlas = build_codemap_pipeline(verbose)
    files_atlas = build_files_atlas(verbose)
    jobs_atlas = build_jobs_atlas(verbose)

    (ATLAS_DIR / "codemap_web.json").write_text(json.dumps(web_atlas, indent=None, default=str))
    (ATLAS_DIR / "codemap_pipeline.json").write_text(json.dumps(pipeline_atlas, indent=None, default=str))
    (ATLAS_DIR / "files.json").write_text(json.dumps(files_atlas, indent=None, default=str))
    (ATLAS_DIR / "jobs.json").write_text(json.dumps(jobs_atlas, indent=None, default=str))

    codemap_md = _render_codemap_md(web_atlas, pipeline_atlas)
    atlas_md = _render_atlas_md(web_atlas, pipeline_atlas, files_atlas, jobs_atlas)
    (ATLAS_DIR / "CODEMAP.md").write_text(codemap_md + "\n")
    (ATLAS_DIR / "ATLAS.md").write_text(atlas_md + "\n")

    dt = time.time() - t0
    if verbose:
        n_lines = atlas_md.count("\n") + 1
        print(f"done in {dt:.1f}s -- ATLAS.md is {n_lines} lines (limit 300)")
    return {
        "elapsed_s": dt,
        "outputs": ["codemap_web.json", "codemap_pipeline.json", "files.json", "jobs.json",
                    "ATLAS.md", "CODEMAP.md"],
        "web_atlas": web_atlas, "pipeline_atlas": pipeline_atlas,
        "files_atlas": files_atlas, "jobs_atlas": jobs_atlas,
    }


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    cmd = argv[0] if argv else "build"
    if cmd != "build":
        print(f"cockpit.atlas: unknown subcommand {cmd!r} (only 'build' exists)", file=sys.stderr)
        return 2
    build(verbose=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
