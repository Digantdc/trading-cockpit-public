"""cockpit command-line dispatcher.

Each subcommand lives in its own module with a `main(argv) -> int`. Modules are
imported lazily so a broken one never takes the others down. Commands marked
with a milestone are planned in PLATFORM_BACKEND_STATE.md and not built yet.
"""
from __future__ import annotations

import importlib
import sys

# name -> (module path or None, one-line help, milestone when not built yet)
COMMANDS = {
    "notify":  ("cockpit.notify", "push a phone notification over ntfy (test | send)", None),
    "brief":   ("cockpit.ops_status:brief_main", "≤40-line briefing: health, open items, next action", None),
    "status":  ("cockpit.ops_status:status_main", "one screen: last runs, QA, freshness, Gateway, publish (--live)", None),
    "where":   ("cockpit.query:where_main", "where a column/tab/file/function lives (file:line)", None),
    "schema":  ("cockpit.query:schema_main", "schema of a data file (keys, types, rows, writers, readers)", None),
    "atlas":   ("cockpit.atlas:main", "rebuild the platform index (atlas/*.json, ATLAS.md, CODEMAP.md)", None),
    "sym":     ("cockpit.warehouse:sym_main", "one symbol across every Markets face", None),
    "q":       ("cockpit.warehouse:q_main", "SQL over the DuckDB warehouse (prints ≤50 rows; --csv)", None),
    "tables":  ("cockpit.warehouse:tables_main", "warehouse views/tables with row counts", None),
    "warehouse": ("cockpit.warehouse:main", "warehouse refresh | q | sym | tables", None),
    "facts":   ("cockpit.findings:facts_main", "what has been measured on a topic (--verdict validated)", None),
    "gloss":   ("cockpit.glossary:gloss_main", "plain-English definition + worked example of a column/term", None),
    "logs":    ("cockpit.ops_status:logs_main", "last run's errors for a job group (--errors, --n)", None),
    "verify":  ("cockpit.verify:main", "headless render of every tab: rows, console errors, load time", None),
    "tokens":  ("cockpit.tokens:main", "Claude token spend by category from session logs (--since)", None),
    "tvscan":  ("cockpit.tvscan:main", "TradingView scanner presets with a per-session cache", None),
    "run":     ("cockpit.runner:main", "pipeline.toml groups: list | show G | run G [--dry-run] | parity close", None),
    "deploy":  ("cockpit.deploy", "verify the live site vs local (publish needs owner approval)", None),
    "health":  ("cockpit.health:health_main", "health checks (--notify, --digest, --live, --json)", None),
    "contracts": ("cockpit.contracts:contracts_main", "JSON data contracts: build | check", None),
    "decisions": ("cockpit.decisions:main", "owner decision log: list | show | decide ID approve|reject|option N | action ID STATE", None),
    "usage":   ("cockpit.usage:main", "site usage: people, minutes, tabs (localhost:8799/usage; --refresh --days N --json)", None),
    "doctor":  (None, "check the machine, secrets, schedules and drift", "M7"),
    "catchup": ("cockpit.catchup", "find stranded feeds and fix them (--act; launchd every 30 min; --verdict)", None),
    "freshness": ("cockpit.freshness", "is the LIVE site current? data through, stranded feeds, QA gate, live vs local -> FRESH/HANDLED/STALE", None),
    "launchd": (None, "render/install/rollback scheduled jobs", "M4"),
}


def _help() -> int:
    print("cockpit — operate the Trading Cockpit. Usage: bin/cockpit <command> [args]\n")
    for name, (mod, text, ms) in COMMANDS.items():
        tag = "" if mod else f"  [planned {ms}]"
        print(f"  {name:<8} {text}{tag}")
    return 0


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("help", "-h", "--help"):
        return _help()
    name, rest = argv[0], argv[1:]
    if name not in COMMANDS:
        print(f"cockpit: unknown command '{name}'. Try: bin/cockpit help", file=sys.stderr)
        return 2
    mod, _, ms = COMMANDS[name]
    if mod is None:
        print(f"cockpit {name}: planned for {ms}, not built yet (see PLATFORM_BACKEND_STATE.md)")
        return 3
    modname, _, func = mod.partition(":")
    return int(getattr(importlib.import_module(modname), func or "main")(rest) or 0)
