"""serve_routes.py — the HTTP surface for `cockpit health`'s web board and the
(future) handbook, layered on top of pipeline/serve_local.py WITHOUT editing
that file (lane B-C scope: serve_local.py is off-limits).

ROUTES (`handle(path, query) -> (status, content_type, body_bytes) | None`;
None means "not one of ours, let the normal static handler take it"):
  GET /health            -> cockpit/templates/health.html (self-contained board)
  GET /api/health        -> state/health.json, recomputed if the cached file
                            is missing or >5 minutes old, or ?refresh=1
  GET /handbook/         -> docs/handbook/index.md
  GET /handbook/<file>   -> docs/handbook/<file> (.md as text/markdown;
                            path-traversal safe; 404 if missing — the
                            handbook itself is a later milestone, M5)

WIRING (never done automatically — pipeline/serve_local.py is not edited by
this lane). Paste this as the FIRST lines of Handler.do_GET, before the
existing `/api/paper` check, in pipeline/serve_local.py:

    from cockpit.serve_routes import serve as _cockpit_serve
    if _cockpit_serve(self):
        return

`serve(handler)` does the http.server-shaped part (status line, headers,
body) around `handle()`, which stays pure stdlib-request-object-free so it
can be unit-tested with plain strings and dicts.
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from cockpit import health
from cockpit.settings import ROOT

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
HEALTH_HTML = TEMPLATES_DIR / "health.html"
HANDBOOK_DIR = ROOT / "docs" / "handbook"
CACHE_MAX_AGE_S = 5 * 60


def _truthy(v) -> bool:
    if isinstance(v, list):
        v = v[0] if v else ""
    return str(v or "").strip().lower() in ("1", "true", "yes")


def _health_json_bytes(refresh: bool) -> bytes:
    """The cached state/health.json if it's fresh enough and not overridden,
    otherwise a synchronous recompute (never --live, never --notify — a page
    view must not fire a phone push or a network call to the public site)."""
    if not refresh and health.HEALTH_FILE.exists():
        age_s = time.time() - health.HEALTH_FILE.stat().st_mtime
        if age_s < CACHE_MAX_AGE_S:
            try:
                return health.HEALTH_FILE.read_bytes()
            except OSError:
                pass
    prev_doc = health.load_prev()
    doc = health.collect(prev=prev_doc, live=False)
    health.write(doc)
    return (json.dumps(doc, indent=2) + "\n").encode("utf-8")


def _safe_handbook_path(rel: str) -> Path | None:
    """None means "outside docs/handbook/ or otherwise unsafe" — never
    serves a path a `../` or an absolute path tried to escape with."""
    rel = (rel or "").lstrip("/") or "index.md"
    try:
        candidate = (HANDBOOK_DIR / rel).resolve()
        candidate.relative_to(HANDBOOK_DIR.resolve())
    except (ValueError, OSError):
        return None
    return candidate


def _serve_file(path: Path | None) -> tuple:
    if path is None:
        return 403, "text/plain; charset=utf-8", b"forbidden"
    try:
        body = path.read_bytes()
    except OSError:
        return 404, "text/plain; charset=utf-8", f"not found: {path.name}".encode("utf-8")
    ctype = "text/markdown; charset=utf-8" if path.suffix.lower() == ".md" else "application/octet-stream"
    return 200, ctype, body


def handle(path: str, query: dict) -> tuple | None:
    """Pure request router: no socket, no handler object. `query` is a
    {key: [values]}-shaped dict, the same shape urllib.parse.parse_qs
    returns (a plain {key: value} dict works too — `_truthy` accepts both)."""
    if path == "/health":
        try:
            body = HEALTH_HTML.read_bytes()
        except OSError:
            return 404, "text/plain; charset=utf-8", b"health.html not found"
        return 200, "text/html; charset=utf-8", body

    if path == "/api/health":
        body = _health_json_bytes(_truthy((query or {}).get("refresh")))
        return 200, "application/json", body

    if path in ("/handbook", "/handbook/"):
        return _serve_file(_safe_handbook_path("index.md"))

    if path.startswith("/handbook/"):
        return _serve_file(_safe_handbook_path(path[len("/handbook/"):]))

    # site usage (2026-10-21): the page and its JSON; numbers come from D1 through cockpit/usage.py (10-minute cache)
    if path in ("/usage", "/usage/"):
        try:
            body = (TEMPLATES_DIR / "usage.html").read_bytes()
        except OSError:
            return 404, "text/plain; charset=utf-8", b"usage.html not found"
        return 200, "text/html; charset=utf-8", body

    if path == "/api/usage-stats":
        from cockpit import usage as _usage
        q = query or {}
        try:
            days = int((q.get("days") or [30])[0])
        except (TypeError, ValueError):
            days = 30
        return 200, "application/json", _usage.stats_json_bytes(_truthy(q.get("refresh")), max(2, min(365, days)))

    return None


def serve(handler) -> bool:
    """Adapter for http.server.BaseHTTPRequestHandler: parses `handler.path`,
    calls handle(), writes the response if handled. `if serve(self): return`
    is the entire integration surface into do_GET."""
    split = urlsplit(handler.path)
    result = handle(split.path, parse_qs(split.query))
    if result is None:
        return False
    status, ctype, body = result
    handler.send_response(status)
    handler.send_header("Content-Type", ctype)
    handler.send_header("Content-Length", str(len(body)))
    if split.path in ("/api/health", "/api/usage-stats"):
        handler.send_header("Cache-Control", "no-cache, must-revalidate")
    handler.end_headers()
    if getattr(handler, "command", "GET") != "HEAD":
        handler.wfile.write(body)
    return True
