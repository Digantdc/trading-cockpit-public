"""Paths and the .env loader shared by every cockpit module.

.env lives at the repo root, is git-ignored (see .gitignore, B-1) and holds the
secrets scheduled jobs need: NTFY_TOPIC, NTFY_SERVER, CLOUDFLARE_API_TOKEN.
launchd hands jobs an empty environment, so every entry point calls load_env()
instead of relying on a login shell.
"""
from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent          # sp500-dashboard/
STATE_DIR = ROOT / "state"
LOGS_DIR = ROOT / "logs"
DATA_DIR = ROOT / "data"
WEB_DIR = ROOT / "web"
WEB_DATA_DIR = WEB_DIR / "data"
ENV_FILE = ROOT / ".env"


def load_env(path: Path = ENV_FILE, override: bool = False) -> dict:
    """Read KEY=VALUE lines into os.environ. Comments and blank lines are
    skipped; surrounding quotes are stripped. Existing variables win unless
    override=True, so a value exported by the caller is never clobbered.
    Returns the keys found (values are never printed anywhere)."""
    found = {}
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return found
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        value = value.strip().strip('"').strip("'")
        if not key:
            continue
        found[key] = value
        if override or key not in os.environ:
            os.environ[key] = value
    return found
