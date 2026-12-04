#!/usr/bin/env python3
"""data_manifest.py — write DATA_MANIFEST.md: what lives under data/ and web/data/.

Neither folder is in git (.gitignore): the market panels are TradingView/IBKR data
and together run to ~2GB. The manifest is what a replicator reads instead — one
row per file, so they know what the pipeline needs, what it produces, how big it
is, how fresh it was when the manifest was written, and which script to run.

Rules
  * Every top-level file in data/ and web/data/ gets its own row.
  * Every sub-folder (options_raw/, chain_history/, run_state/, mrm_docs/ ...) is ONE
    row with its file count, total size, summed parquet rows and newest date.
  * rows   parquet: footer metadata (no data read). JSON: length of the main
           collection ("rows", "entries", ... else the largest top-level list),
           "N keys" for a symbol-keyed object, else "object". CSV/TSV: data lines.
  * as_of  JSON: its own as_of-style field. parquet: max of the date column taken
           from row-group statistics. Folders: newest YYYY-MM-DD in a file name,
           else the newest modification date (marked "mtime").
  * produced by  static scan of pipeline/*.py (AST) and the run scripts: a script
           produces a file when it calls a writer (to_parquet, write_json, write_text,
           json.dump, to_csv, open(..., "w"), os.replace ...; in shell a redirect,
           touch, mv or cp) whose target names the file — the literal name, a
           variable bound to it, or another module's constant (config.X). Failing
           that, a "-> file" line in a script's docstring. Producers that live
           outside this repo are named explicitly.
  * Logs, *.bak* copies, backup folders, lock/state markers and stray shell
    scripts are counted in a footer, not listed: the pipeline does not need them.
  * The owner's personal files (paper book, pick logs, forwarded e-mails — the
    "never commit" block of .gitignore) are listed by name and size only.

Read-only over data/ and web/data/. Usage: python3 pipeline/data_manifest.py
"""
from __future__ import annotations

import ast
import datetime as dt
import json
import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCAN_DIRS = ("data", "web/data")
OUT = ROOT / "DATA_MANIFEST.md"

# The "never commit" block of .gitignore, plus the scored paper book that
# build_public.sh blanks before publishing: shown by name and size only.
PERSONAL = {
    "data/paper_trades.json", "data/picks_log.json",
    "data/options_picks_log.json", "data/ibd_emails.json",
    "web/data/paper.json",
}

# Producers that live outside pipeline/ (or outside this repo).
EXTERNAL_PRODUCERS = {
    "web/data/mrm_models.json": "model-risk-platform engine (run via engine_models.py)",
    "web/data/mrm_docs/": "model-risk-platform engine (run via engine_models.py)",
    "web/data/bonds_by_symbol.json": "bonds-credit-dashboard repo (pipeline/build.py)",
    "data/ibd_emails.json": "appended by hand from forwarded e-mails",
    "data/paper_trades.json": "paper_add.py / paper_import.py / serve_local.py (Paper tab)",
    "data/model_outputs.json": "model-risk-platform engine (run via engine_models.py)",
    "data/model_tracking/": "model-risk-platform engine (run via engine_models.py)",
}

# Short descriptions for stores that carry no "method" text of their own.
DESCRIBE = {
    "data/ohlcv.parquet": "Daily OHLCV bars for the whole multi-market universe — the panel every engine reads",
    "data/benchmarks.parquet": "Daily bars for the benchmark indices and ETFs",
    "data/universe.csv": "The symbol universe: one row per listed line with market, sector and liquidity fields",
    "data/meta.json": "Panel metadata: symbol count, date range, failed symbols",
    "data/iv_history.parquet": "Daily implied-vol history per optionable US name (IBKR)",
    "data/short_interest.parquet": "FINRA consolidated short interest",
    "data/fx_pairs_ohlc.parquet": "FX swing-block store: daily OHLC per currency pair",
    "data/fx_yields.parquet": "FX swing-block store: short-rate / yield series per currency",
    "data/fx_series.parquet": "Daily FX history store behind the FX board",
    "data/macro_series.parquet": "Daily history store behind the Macro board",
    "data/macro_history.parquet": "History store behind the Macro tab's change columns (ECONOMICS + sovereign curves)",
    "data/tv_symbol_map.json": "Symbol -> TradingView ticker resolution cache",
    "data/run_timings.tsv": "Per-stage timings of every nightly run",
    "data/model_outputs.json": "Model Hub vintage history: every scoring date's published picks and entry prices. Irreplaceable: not re-derivable, restore from the rebuild kit's data pack",
    "data/model_tracking/": "Per-pick forward tracking per model (moved out of the Model Hub feed 2026-09-25; not published)",
    "web/data/spark.json": "Last 126 closes per symbol for the row sparklines",
    "web/data/watchlists.json": "Watchlist / index / region filter map for the front end",
    "web/data/mrm_models.json": "Model Hub feed: every model and tool card, scored (full)",
    "web/data/mrm_boot.json": "Slim Model Hub file loaded at page boot",
    "web/data/run_status.json": "Last nightly run: state, duration, warnings, per-dataset dates",
    "web/data/run_status_india.json": "Last India run: state, duration, warnings, per-dataset dates",
    "web/data/qa_report.json": "Result of the qa_checks.py consistency suite",
    "web/data/mrm_docs/": "Development and validation write-ups per model, served to the Model Hub",
    "data/options_raw/": "Per-symbol raw option-chain pulls",
    "data/chain_history/": "Banked per-strike option chains, one parquet (or folder) per session",
    "data/surface_chains/": "Surface-grade US option chains (TradingView, every strike on 6-8 expiries; chain_history columns + src, oi_date), one parquet per session",
    "web/data/vol_surfaces.json": "Implied-vol surfaces per US name (strike/spot x expiry, 5-session change, 30-day reads) from data/surface_chains",
    "web/data/odesk/": "Options Desk (#odesk): index.json = one row per focus name (verdict, score, reasons, best structure) + one <SYM>.json per name (expiries, chain, surface, IV history, vol cone, gamma, structures) — build_options_desk.py",
    "data/run_state/": "Run gates: per-session done markers, notification markers, coverage report",
    "data/gap_history/": "Daily snapshots of the pre-open gap board",
    "data/options_history/": "Daily snapshots of the US options board",
    "data/options_history_india/": "Daily snapshots of the India options board",
    "data/india_options_chains/": "Per-symbol NSE option chains",
    "data/_cache/": "Model working cache (crash-odds fits)",
    "data/model_artifacts/": "Fitted model files and calibration (crash-odds model)",
    "data/qa_fixtures/": "Frozen bad inputs the QA suite replays",
}

LOG_SUFFIXES = {".log", ".err", ".out"}
MARKER_SUFFIXES = {".lock", ".state"}
BACKUP_DIR = re.compile(r"^(backup|optbackup)[_-]")
DATE_RE = re.compile(r"(20\d\d-\d\d-\d\d)")
ROW_KEYS = ("rows", "entries", "models", "symbols", "map", "series", "data", "checks", "markets")
ASOF_KEYS = ("as_of", "asof", "run_date", "generated_at", "built_at", "built", "updated",
             "dates_refreshed", "created_at", "curated_at", "checked_at", "finished", "ts")
DATE_COLS = {"date", "datetime", "timestamp", "ts", "session", "as_of", "asof", "day", "time"}



# ---------------------------------------------------------------- inventory
def classify(rel: str, p: Path) -> str | None:
    """None = a data row; otherwise the footer bucket it is counted in."""
    parts = Path(rel).parts
    if any(BACKUP_DIR.match(x) for x in parts[:-1]) or ".bak" in p.name:
        return "backups"
    if p.suffix in LOG_SUFFIXES:
        return "logs"
    if p.suffix in MARKER_SUFFIXES:
        return "markers"
    if p.suffix == ".sh":
        return "scripts"
    return None


def inventory():
    files, groups, footer = [], defaultdict(list), defaultdict(lambda: [0, 0])
    for base in SCAN_DIRS:
        b = ROOT / base
        if not b.is_dir():
            continue
        for p in sorted(b.rglob("*")):
            if not p.is_file() or any(x.startswith(".") for x in p.relative_to(b).parts):
                continue
            rel = p.relative_to(ROOT).as_posix()
            bucket = classify(rel, p)
            if bucket:
                footer[bucket][0] += 1
                footer[bucket][1] += p.stat().st_size
                continue
            sub = p.relative_to(b).parts
            if len(sub) == 1:
                files.append(rel)
            else:
                groups[f"{base}/{sub[0]}/"].append(p)
    return files, dict(groups), dict(footer)


# ---------------------------------------------------------------- per-file facts
def human(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} GB"


def _to_date(v) -> str | None:
    if v is None:
        return None
    if isinstance(v, (dt.datetime, dt.date)):
        return v.isoformat()[:10]
    if isinstance(v, (int, float)):
        # epoch seconds / ms / us / ns — pick the unit that lands in a sane range
        for div in (1, 1e3, 1e6, 1e9):
            try:
                d = dt.datetime.fromtimestamp(v / div, dt.timezone.utc)
            except (OverflowError, OSError, ValueError):
                continue
            if 1990 <= d.year <= 2100:
                return d.date().isoformat()
        return None
    s = str(v)
    m = DATE_RE.search(s)
    return m.group(1) if m else None


def parquet_facts(p: Path):
    import pyarrow.parquet as pq
    pf = pq.ParquetFile(p)
    md = pf.metadata
    rows = md.num_rows
    schema = pf.schema_arrow
    idx = None
    for i, field in enumerate(schema):
        t = str(field.type)
        if field.name.lower() in DATE_COLS or t.startswith(("timestamp", "date32", "date64")):
            idx = i
            break
    as_of = None
    if idx is not None:
        best = None
        for rg in range(md.num_row_groups):
            try:
                col = md.row_group(rg).column(idx)
                st = col.statistics
            except Exception:  # noqa: BLE001 — stats are optional in the format
                continue
            if st is None or not st.has_min_max:
                continue
            d = _to_date(st.max)
            if d and (best is None or d > best):
                best = d
        as_of = best
    if as_of and as_of > dt.date.today().isoformat():
        as_of += " (period end)"                 # e.g. annual ECONOMICS prints dated 12-31
    return rows, as_of


def json_facts(p: Path):
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception as e:  # noqa: BLE001
        return f"unreadable ({type(e).__name__})", None, None
    if isinstance(d, list):
        return f"{len(d):,}", None, None
    if not isinstance(d, dict):
        return "scalar", None, None
    rows = None
    for k in ROW_KEYS:
        v = d.get(k)
        if isinstance(v, (list, dict)) and len(v) > 0:
            rows = f"{len(v):,} ({k})"
            break
    if rows is None:
        rows = f"{len(d):,} keys" if len(d) >= 50 else f"object ({len(d)} keys)"
    as_of = None
    for k in ASOF_KEYS:
        if k in d and not isinstance(d[k], (list, dict)):
            as_of = _to_date(d[k])
            if as_of:
                break
    desc = None
    for k in ("method", "_doc", "note"):
        if isinstance(d.get(k), str) and d[k].strip():
            desc = d[k].strip()
            break
    return rows, as_of, desc


def text_rows(p: Path, header: bool) -> str:
    with p.open("rb") as h:
        n = sum(1 for line in h if line.strip())
    return f"{max(n - (1 if header else 0), 0):,}"


def file_facts(rel: str):
    p = ROOT / rel
    size = p.stat().st_size
    rows, as_of, desc = "—", None, None
    try:
        if p.suffix == ".parquet":
            r, as_of = parquet_facts(p)
            rows = f"{r:,}"
        elif p.suffix == ".json":
            rows, as_of, desc = json_facts(p)
        elif p.suffix in (".csv", ".tsv"):
            rows = text_rows(p, header=True)
        elif p.suffix == ".jsonl":
            rows = text_rows(p, header=False)
    except Exception as e:  # noqa: BLE001 — one odd file must not sink the manifest
        rows = f"unreadable ({type(e).__name__})"
    return size, rows, as_of, desc


def group_facts(files: list[Path]):
    size = sum(f.stat().st_size for f in files)
    prow = 0
    has_parquet = False
    for f in files:
        if f.suffix == ".parquet":
            try:
                import pyarrow.parquet as pq
                prow += pq.ParquetFile(f).metadata.num_rows
                has_parquet = True
            except Exception:  # noqa: BLE001
                pass
    dates = [m.group(1) for f in files for m in [DATE_RE.search(f.as_posix())] if m]
    if dates:
        as_of = max(dates)
    else:
        newest = max(f.stat().st_mtime for f in files)
        as_of = "mtime " + dt.datetime.fromtimestamp(newest).date().isoformat()
    kinds = defaultdict(int)
    for f in files:
        kinds[f.suffix or "no-ext"] += 1
    mix = ", ".join(f"{n} {k}" for k, n in sorted(kinds.items(), key=lambda x: -x[1]))
    rows = f"{prow:,} (parquet)" if has_parquet else "—"
    return size, rows, as_of, mix


# ---------------------------------------------------------------- producers
# A Python script PRODUCES a file when it calls a writer whose target mentions the
# file: the literal name, a variable assigned from it (module constant, or a local
# inside the same function), or another module's constant (config.OHLCV_PARQUET,
# engine_fx.FX_PAIRS_OHLC, or a from-import of one). Reader calls nested inside a
# writer call (json.dumps(load(...))) are blanked first so a read is not a write.
# writer name -> where its TARGET sits (the payload is never searched, so a board
# that merely quotes a source file's name in its output is not its producer)
RECEIVER_TARGET = {"write_text", "write_bytes", "mkdir", "touch"}
ARG0_TARGET = {"to_parquet", "to_csv", "to_json", "write_json", "guarded_write_json",
               "save_json_atomic", "savez", "savez_compressed"}
ARG1_TARGET = {"guarded_to_parquet", "dump", "copy", "copy2", "copyfile", "move"}
PATH_KWARGS = {"path", "path_or_buf", "dst", "dest", "out", "fname", "file", "filename",
               "target", "out_path", "outfile"}
PATH_BUILDERS = {"Path", "PurePath", "join", "str", "with_suffix", "with_name", "joinpath",
                 "resolve", "absolute", "expanduser", "get", "getenv", "fspath"}
DOC_PRODUCES = (r"(?:->|→|\b(?:[Oo]utputs?|[Ww]rites?|[Ee]mits?|[Rr]ebuilds?|[Mm]aintains?)\b)"
                r"[^\n]{0,80}?")
# shell: the TARGET of a redirect / tee / touch / mkdir / mv / cp
SH_TARGET = re.compile(
    r"(?:>>?|\btee(?:\s+-a)?\s+|\btouch\s+|\bmkdir(?:\s+-p)?\s+)\s*\"?([^\"\s;|&)]+)"
    r"|\b(?:mv|cp)(?:\s+-\w+)*\s+\S+\s+\"?([^\"\s;|&)]+)")
SH_ASSIGN = re.compile(r"^\s*(?:export\s+|local\s+)?([A-Za-z_][A-Za-z0-9_]*)=(.+)$")


def needle_re(name: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z0-9_.\-])" + re.escape(name) + r"(?![A-Za-z0-9_\-])")


def word(name: str) -> re.Pattern:
    return re.compile(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])")


def _call_name(call: ast.Call) -> str:
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _pathlike(n) -> bool:
    """Could this expression be a file path (as opposed to data read from one)?"""
    if isinstance(n, ast.Constant):
        return isinstance(n.value, str)
    if isinstance(n, (ast.JoinedStr, ast.Name, ast.Attribute)):
        return True
    if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Div, ast.Add)):
        return _pathlike(n.left) and _pathlike(n.right)
    if isinstance(n, ast.IfExp):
        return _pathlike(n.body) or _pathlike(n.orelse)
    if isinstance(n, ast.Call):
        return _call_name(n) in PATH_BUILDERS
    return False


def _write_targets(call: ast.Call) -> list:
    """The target expression(s) of a writer call; [] when the call writes nothing."""
    name, f, a = _call_name(call), call.func, call.args
    recv = f.value if isinstance(f, ast.Attribute) else None
    kw = [k.value for k in call.keywords if k.arg in PATH_KWARGS]
    is_os = isinstance(recv, ast.Name) and recv.id in ("os", "shutil")
    if name == "open":
        path_open = recv is not None and not (isinstance(recv, ast.Name)
                                              and recv.id in ("io", "gzip", "codecs", "os"))
        mode = (a[0] if path_open and a else a[1] if len(a) > 1 else
                next((k.value for k in call.keywords if k.arg == "mode"), None))
        if not (isinstance(mode, ast.Constant) and isinstance(mode.value, str)
                and any(c in mode.value for c in "wax+")):
            return []
        return [recv] if path_open else a[:1] + kw
    if name in RECEIVER_TARGET:
        return ([recv] if recv is not None else []) + kw
    if name in ("replace", "rename"):                # os.replace(src, dst) / Path.replace(dst)
        return (a[1:2] if is_os else a[:1]) + kw
    if name in ARG1_TARGET:
        return a[1:2] + kw
    if name in ARG0_TARGET:
        return a[:1] + kw
    if name.startswith(("save_", "_save", "write", "_write")):
        return [x for x in list(a) + kw if _pathlike(x)]   # own helpers: any path-like arg
    return []


def _assigned(node) -> list[str]:
    if isinstance(node, ast.Assign):
        return [t.id for t in node.targets if isinstance(t, ast.Name)]
    if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.value:
        return [node.target.id]
    return []


class PyScript:
    """One pipeline module, parsed once: its assignments and writer calls per scope."""

    def __init__(self, path: Path):
        self.name = path.stem
        self.text = path.read_text(encoding="utf-8", errors="replace")
        self._lines = self.text.encode("utf-8").split(b"\n")
        tree = ast.parse(self.text)
        self.doc = ast.get_docstring(tree) or ""
        self.imports = {}                            # local name -> "module.NAME"
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom) and n.module and n.level == 0:
                for a in n.names:
                    self.imports[a.asname or a.name] = f"{n.module}.{a.name}"
        mod_nodes = list(self._module_nodes(tree))
        self.mod_assigns = self._assigns(mod_nodes)
        # scopes: (assignments visible only inside, writer-call targets, calls made)
        self.scopes = [([], self._targets(mod_nodes), self._calls(mod_nodes))]
        # helpers that write to one of their own parameters: name -> [(index, param, default)]
        self.param_writers: dict[str, list[tuple[int, str, str]]] = {}
        for f in ast.walk(tree):
            if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)):
                nodes = list(ast.walk(f))
                targets = self._targets(nodes)
                self.scopes.append((self._assigns(nodes), targets, self._calls(nodes)))
                args = f.args.posonlyargs + f.args.args
                defaults = [None] * (len(args) - len(f.args.defaults)) + list(f.args.defaults)
                for i, (arg, d) in enumerate(zip(args, defaults)):
                    if any(word(arg.arg).search(t) for t in targets):
                        self.param_writers.setdefault(f.name, []).append(
                            (i, arg.arg, self.seg(d) if d is not None else ""))

    def seg(self, node) -> str:
        l0, l1 = node.lineno - 1, node.end_lineno - 1
        c0, c1 = node.col_offset, node.end_col_offset
        if l0 == l1:
            b = self._lines[l0][c0:c1]
        else:
            b = b"\n".join([self._lines[l0][c0:]] + self._lines[l0 + 1:l1] + [self._lines[l1][:c1]])
        return b.decode("utf-8", "replace")

    @staticmethod
    def _module_nodes(tree):
        stack = list(tree.body)
        while stack:
            n = stack.pop()
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            yield n
            stack.extend(ast.iter_child_nodes(n))

    def _assigns(self, nodes) -> list[tuple[list[str], str]]:
        return [(names, self.seg(n.value)) for n in nodes for names in [_assigned(n)]
                if names and _pathlike(n.value)]

    def _targets(self, nodes) -> list[str]:
        return [self.seg(t) for n in nodes if isinstance(n, ast.Call)
                for t in _write_targets(n)]

    def _calls(self, nodes) -> list[tuple[str, list[str], dict[str, str]]]:
        return [(_call_name(n), [self.seg(a) for a in n.args],
                 {k.arg: self.seg(k.value) for k in n.keywords if k.arg})
                for n in nodes if isinstance(n, ast.Call)]

    @staticmethod
    def refs(assigns, seeds: list[re.Pattern]) -> set[str]:
        """Fixpoint: names bound to something that already matches a seed."""
        found: set[str] = set()
        pats = list(seeds)
        changed = True
        while changed:
            changed = False
            for names, rhs in assigns:
                if any(p.search(rhs) for p in pats):
                    for nm in names:
                        if nm not in found:
                            found.add(nm)
                            pats.append(word(nm))
                            changed = True
        return found

    def writes(self, seeds: list[re.Pattern]) -> bool:
        for fname, params in self.param_writers.items():     # def save(x, path=OUT)
            if any(p.search(d) for _, _, d in params if d for p in seeds):
                return True
        for assigns, targets, calls in self.scopes:
            pats = seeds + [word(r) for r in self.refs(assigns, seeds)]
            if any(p.search(t) for t in targets for p in pats):
                return True
            for callee, args, kws in calls:              # patch_parquet(OHLCV, bars)
                for i, pname, _ in self.param_writers.get(callee, ()):
                    val = args[i] if i < len(args) else kws.get(pname, "")
                    if val and any(p.search(val) for p in pats):
                        return True
        return False


def build_producers(names: dict[str, str]) -> dict[str, list[str]]:
    """names: manifest key -> needle (basename for files, folder name for groups)."""
    pys = [PyScript(p) for p in sorted((ROOT / "pipeline").glob("*.py"))
           if p.name != Path(__file__).name]
    shells = sorted(ROOT.glob("*.sh")) + sorted((ROOT / "pipeline").glob("*.sh"))
    shell_code = {sh: [ln.split("#", 1)[0] for ln in
                       sh.read_text(encoding="utf-8", errors="replace").splitlines()]
                  for sh in shells}
    out = defaultdict(list)
    for key, needle_name in names.items():
        needle = needle_re(needle_name)
        # module constants holding the file, visible elsewhere as mod.NAME / from-imports
        consts: dict[str, set[str]] = {s.name: set() for s in pys}

        def imported(s: PyScript) -> list[re.Pattern]:
            got = []
            for local, full in s.imports.items():
                mod, _, nm = full.partition(".")
                if nm in consts.get(mod, ()):
                    got.append(word(local))
            return got

        for _ in range(3):                           # chains: a.X = b.Y = "file"
            known = {c for cs in consts.values() for c in cs}
            qualified = [word(f"{m}.{c}") for m, cs in consts.items() for c in cs]
            for s in pys:
                if needle_name not in s.text and not any(c in s.text for c in known):
                    continue
                consts[s.name] |= s.refs(s.mod_assigns, [needle] + qualified + imported(s))
        known = {c for cs in consts.values() for c in cs}
        qualified = [word(f"{m}.{c}") for m, cs in consts.items() for c in cs]
        hits = []
        for s in pys:
            if needle_name not in s.text and not any(c in s.text for c in known):
                continue
            seeds = [needle] + qualified + imported(s) + [word(c) for c in consts[s.name]]
            if s.writes(seeds):
                hits.append(f"{s.name}.py")
        for sh, code in shell_code.items():
            refs = {m.group(1) for m in map(SH_ASSIGN.match, code)
                    if m and needle.search(m.group(2))}
            pats = [needle] + [word(r) for r in refs]
            if any(any(p.search(m.group(1) or m.group(2) or "") for p in pats)
                   for ln in code for m in SH_TARGET.finditer(ln)):
                rel = sh.relative_to(ROOT).as_posix()
                hits.append(rel[len("pipeline/"):] if rel.startswith("pipeline/") else rel)
        if not hits:                                 # fall back to "-> file" in a docstring
            doc_rx = re.compile(DOC_PRODUCES + re.escape(needle_name))
            hits = [f"{s.name}.py" for s in pys if doc_rx.search(s.doc)]
        out[key] = hits
    return out


# ---------------------------------------------------------------- render
def first_sentence(text: str, limit: int = 110) -> str:
    t = " ".join(text.split())
    m = re.search(r"(.+?[.;])(\s|$)", t)
    t = m.group(1) if m and len(m.group(1)) >= 20 else t
    if len(t) > limit:
        t = t[: limit - 1].rstrip() + "…"
    return t.replace("|", "/")


def main() -> None:
    files, groups, footer = inventory()
    names = {rel: Path(rel).name for rel in files}
    names.update({g: Path(g.rstrip("/")).name for g in groups})
    producers = build_producers(names)

    def prod(key: str) -> str:
        if key in EXTERNAL_PRODUCERS:
            return EXTERNAL_PRODUCERS[key]
        got = producers.get(key)
        return ", ".join(got) if got else "—"

    rows_out = []
    total = 0
    for rel in files:
        size, rows, as_of, desc = file_facts(rel)
        total += size
        if rel in PERSONAL:
            rows, as_of, desc = "private", None, "Owner's own record — name and size only"
        what = DESCRIBE.get(rel) or (first_sentence(desc) if desc else "")
        rows_out.append((rel, human(size), rows, as_of or "", prod(rel), what))
    for g, fl in sorted(groups.items()):
        size, rows, as_of, mix = group_facts(fl)
        total += size
        what = DESCRIBE.get(g, "")
        label = f"{g} ({len(fl):,} files: {mix})"
        rows_out.append((label, human(size), rows, as_of, prod(g), what))

    today = dt.date.today().isoformat()
    lines = [
        "# DATA_MANIFEST — what lives under data/ and web/data/",
        "",
        f"Generated {today} by `python3 pipeline/data_manifest.py` (read-only; rerun after a pipeline run).",
        "",
        "Neither folder is in git: the market data comes from TradingView and IBKR, and the",
        f"data files below total {human(total)} (logs and backups are counted at the bottom).",
        "A replicator rebuilds it by running the pipeline (see README.md, \"Replicate\").",
        "",
        "- **rows** — parquet: footer row count; JSON: length of the main collection",
        "  (key in brackets), `N keys` for a symbol-keyed object, else `object`; CSV/TSV: data lines.",
        "- **as_of** — the file's own as_of field; parquet: newest value of its date column;",
        "  folders: newest date in a file name (or the newest modification date).",
        "- **produced by** — scripts in `pipeline/` (or the named run script) that write the",
        "  file, found by a static scan of the code; `—` means nothing in this repo writes it",
        "  (a hand-made fixture or a legacy file).",
        "- **what it is** — the file's own `method` text where it carries one.",
        "",
        "| path | size | rows | as_of | produced by | what it is |",
        "|---|---:|---:|---|---|---|",
    ]
    for r in sorted(rows_out, key=lambda x: (not x[0].startswith("data/"), x[0])):
        lines.append("| " + " | ".join(str(c).replace("|", "/") for c in r) + " |")
    lines += [
        "",
        "## Not listed (not needed to run the pipeline)",
        "",
        "| kind | files | size |",
        "|---|---:|---:|",
    ]
    labels = {"logs": "run logs (*.log, *.err, *.out)",
              "backups": "backup copies (*.bak*, backup_*/ and optbackup_*/ folders)",
              "markers": "lock and one-off state files (*.lock, *.state)",
              "scripts": "one-off shell scripts left in data/"}
    for k in ("logs", "backups", "markers", "scripts"):
        if k in footer:
            n, sz = footer[k]
            lines.append(f"| {labels[k]} | {n:,} | {human(sz)} |")
    lines.append("")
    OUT.write_text("\n".join(lines), encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}: {len(files)} files + {len(groups)} folders "
          f"({human(total)}); footer {sum(v[0] for v in footer.values())} files")


if __name__ == "__main__":
    main()
