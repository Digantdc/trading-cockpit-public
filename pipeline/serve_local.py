"""serve_local.py — the LOCAL dashboard server (drop-in for `python3 -m http.server`).

Why this exists
---------------
The Paper Trades tab used to keep the book in the browser (localStorage 'dash-paper').
That made it private, but it also made it fragile and weak:

  * localStorage is per-ORIGIN, so localhost:8799 and markets.digantdc.com held two
    different books and neither could see the other;
  * clearing site data wiped the track record with no backup;
  * the browser can only score from spark.json (closes only), so alpha vs SPY,
    alpha vs sector, MFE/MAE and Range could never be filled in.

The pipeline already had the good scorer — pipeline/engine_paper.py, still wired into
run_all.sh — it just had an empty input file. So the book moves back to
data/paper_trades.json (durable, diffable, backed up with the rest of the repo) and
this server gives the browser a way to WRITE to it, which a static file server cannot.

Privacy
-------
Binds 127.0.0.1 ONLY, exactly like the http.server it replaces. Nothing is exposed off
the machine and there is no auth because there is no remote reachability to protect.
The public Cloudflare build never receives the book at all — build_public.sh replaces
web/data/paper.json with an empty one on the way out.

API (all JSON, all loopback):
  GET  /api/paper           -> {ok, entries, removed, scoring}
  POST /api/paper/add       -> {symbol, entry_date?, note?}   (or {entries:[...]} bulk)
  POST /api/paper/remove    -> {symbol, entry_date}
  POST /api/paper/rescore   -> re-run the scorer now
  GET  /api/decisions                -> {ok, writable, items}     (owner decision log, 2026-10-26)
  POST /api/decisions/decide         -> {id, verdict: approve|reject|option, option?, note?}
  POST /api/decisions/reopen         -> {id}                      (undo, while the action has not started)

A write appends to data/paper_trades.json and then kicks engine_paper.py in a
background thread, so web/data/paper.json catches up a few seconds later without the
click having to block on a parquet load. Anything not under /api/ falls through to the
normal static handler.

Usage:  python3 pipeline/serve_local.py [port]        (default 8799)

Runs under launchd as com.digant.sp500dashboard.web — that plist was pointed here
(from `python3 -m http.server 8799 -d web`) on 2026-08-05 and lives outside this repo
at ~/Library/LaunchAgents/. If the dashboard ever serves but the Paper tab silently
falls back to a browser-local book, check that plist first: a static server answers
every page fine and only 404s /api/paper.
"""
import json
import subprocess
import sys
import threading
from datetime import datetime, timezone
from functools import partial
import gzip as _gzip
import os
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
TRADES_JSON = ROOT / "data" / "paper_trades.json"
ENGINE = ROOT / "pipeline" / "engine_paper.py"

# One writer at a time: two fast ⊕ clicks must not interleave a read-modify-write and
# lose an entry.
_LOCK = threading.Lock()
# Set while a rescore subprocess is in flight, so the tab can show "scoring…" instead
# of pretending the new row is already fully graded.
_SCORING = threading.Event()


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def load_book() -> dict:
    """The paper book, tolerant of a missing or hand-edited file."""
    try:
        book = json.loads(TRADES_JSON.read_text())
    except (OSError, ValueError):
        book = {}
    book.setdefault("entries", [])
    book.setdefault("removed", [])
    return book


def save_book(book: dict) -> None:
    book["curated_at"] = _today()
    TRADES_JSON.write_text(json.dumps(book, indent=2) + "\n")


def rescore_async() -> None:
    """Re-run engine_paper.py off the request thread.

    The scorer loads the main parquet panel, which takes long enough that blocking the
    ⊕ click on it would feel broken. The browser gets an immediate answer, shows the
    row client-scored in the meantime, and picks up the full alpha/MFE/MAE numbers on
    its next poll.
    """
    def run():
        try:
            subprocess.run([sys.executable, str(ENGINE)], cwd=str(ROOT),
                           capture_output=True, timeout=900)
        except Exception:
            pass          # a failed rescore leaves the previous paper.json in place
        finally:
            _SCORING.clear()
    # Set the flag HERE, not inside run(): the thread may not be scheduled before the
    # browser's first poll lands, and a poll that saw scoring=false would decide the
    # rescore had already finished and never re-fetch the graded rows.
    _SCORING.set()
    threading.Thread(target=run, daemon=True).start()


# ---- owner decision log (2026-10-26) ------------------------------------------
# The Model Hub's Decisions page shows Approve / Reject / choose-an-option buttons when
# GET /api/decisions answers (this server only; the public site stays read-only). The
# log lives in model-risk-platform/pipeline/decisions.json and is written only by its
# decisions_store module (file lock + atomic replace + history); decisions_sync.py then
# patches the feed and rebuilds mrm_hub.json (~0.2 s), so the page can re-read it at once.
MRP_PIPELINE = Path(os.environ.get("MRM_PIPELINE", ROOT.parent / "model-risk-platform" / "pipeline"))
_DEC_LOCK = threading.Lock()


def _dec_store():
    if str(MRP_PIPELINE) not in sys.path:
        sys.path.insert(0, str(MRP_PIPELINE))
    import decisions_store
    return decisions_store


def _dec_sync() -> bool:
    r = subprocess.run([sys.executable, str(ROOT / "pipeline" / "decisions_sync.py")], cwd=str(ROOT),
                       capture_output=True, text=True, timeout=120)
    return r.returncode == 0


def decisions_write(route: str, payload: dict) -> dict:
    st = _dec_store()
    did = str(payload.get("id") or "")
    with _DEC_LOCK:
        try:
            if route == "decide":
                opt = payload.get("option")
                item = st.decide(did, payload.get("verdict"), int(opt) if opt not in (None, "") else None,
                                 payload.get("note") or "", via="hub")
            elif route == "reopen":
                item = st.reopen(did, via="hub")
            else:
                return {"ok": False, "error": "no such endpoint"}
        except st.DecisionError as exc:
            return {"ok": False, "error": str(exc)}
        synced = _dec_sync()
    return {"ok": True, "item": item, "synced": synced}


def add_entries(payload: dict) -> dict:
    """Append one entry, or many (bulk import from a browser's old localStorage book).

    Duplicate symbol+date pairs are skipped rather than stacked: the ⊕ control is
    deliberately not a toggle, but re-importing the same browser book twice should not
    double every trade.
    """
    incoming = payload.get("entries")
    if not isinstance(incoming, list):
        incoming = [payload]

    with _LOCK:
        book = load_book()
        have = {(e.get("symbol"), e.get("entry_date")) for e in book["entries"]}
        added = []
        for raw in incoming:
            sym = str(raw.get("symbol") or "").upper().strip()
            if not sym:
                continue
            date = str(raw.get("entry_date") or _today())[:10]
            if (sym, date) in have:
                continue
            have.add((sym, date))
            entry = {"symbol": sym, "entry_date": date,
                     "note": str(raw.get("note") or "").strip(), "added": _today()}
            book["entries"].append(entry)
            added.append(entry)
        if added:
            save_book(book)

    if added:
        rescore_async()
    return {"ok": True, "added": added, "n_added": len(added),
            "n_trades": len(load_book()["entries"])}


def remove_entry(payload: dict) -> dict:
    """Drop an entry from the live book but keep it in `removed`.

    A paper track record you can quietly delete losers from is worthless, so nothing is
    ever actually destroyed — removal only takes the row off the tab.
    """
    sym = str(payload.get("symbol") or "").upper().strip()
    date = str(payload.get("entry_date") or "")[:10]
    with _LOCK:
        book = load_book()
        keep, gone = [], []
        for e in book["entries"]:
            if e.get("symbol") == sym and (not date or e.get("entry_date") == date) and not gone:
                gone.append({**e, "removed_at": _today()})
            else:
                keep.append(e)
        if gone:
            book["entries"] = keep
            book["removed"].extend(gone)
            save_book(book)
    if gone:
        rescore_async()
    return {"ok": True, "removed": gone, "n_trades": len(load_book()["entries"])}


class Handler(SimpleHTTPRequestHandler):
    """Static server for web/, plus the loopback paper-book API."""

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        # the book changes under the tab; never let a proxy or the browser pin it
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _local_request(self) -> bool:
        """Host and (when sent) Origin name this machine — blocks DNS rebinding and cross-site posts."""
        def local(h):
            h = (h or "").split("://")[-1].split("/")[0].rsplit(":", 1)[0].strip("[]").lower()
            return h in ("127.0.0.1", "localhost", "::1")
        origin = self.headers.get("Origin")
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            return False
        return local(self.headers.get("Host")) and (origin is None or local(origin))

    def _body(self) -> dict:
        try:
            n = int(self.headers.get("Content-Length") or 0)
            return json.loads(self.rfile.read(n) or "{}")
        except (ValueError, TypeError):
            return {}

    # ---- gzip, so localhost measures what production actually ships --------
    # Cloudflare serves the published site Brotli-compressed: mrm_models.json
    # leaves it at 174KB, not the 791KB it occupies on disk. This server sent it
    # raw, so every payload measurement taken on localhost overstated the real
    # cost by roughly 5x — which is how "197MB of JSON" became a roadmap item
    # when the tabs were already lazy-loaded and the wire cost was fine. Gzip
    # here is not an optimisation for its own sake: it makes local review agree
    # with what a visitor actually downloads, so the next audit measures the
    # real thing. Text types only, and only above a floor where compressing is
    # cheaper than not bothering.
    _ZIP_EXT = {".json": "application/json", ".js": "application/javascript",
                ".css": "text/css", ".html": "text/html; charset=utf-8",
                ".svg": "image/svg+xml", ".csv": "text/csv", ".md": "text/markdown"}
    _ZIP_MIN = 1024

    def _try_gzip(self) -> bool:
        """Serve a static text file gzipped. False = let the normal handler run."""
        if "gzip" not in (self.headers.get("Accept-Encoding") or "").lower():
            return False
        path = self.translate_path(self.path)
        if os.path.isdir(path):
            return False
        ext = os.path.splitext(path)[1].lower()
        ctype = self._ZIP_EXT.get(ext)
        if not ctype:
            return False
        try:
            with open(path, "rb") as fh:
                raw = fh.read()
        except OSError:
            return False                      # missing/unreadable: 404 the normal way
        if len(raw) < self._ZIP_MIN:
            return False                      # header overhead exceeds the saving
        body = _gzip.compress(raw, 6)
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Encoding", "gzip")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Vary", "Accept-Encoding")
        # the nightly rewrites web/data/*.json under a live tab — never cache those
        if self.path.startswith("/data/"):
            self.send_header("Cache-Control", "no-cache, must-revalidate")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)
        return True

    def do_GET(self):
        # Local-only operator pages (2026-09-25, PLATFORM_BACKEND_STATE B3/D4):
        # /health, /api/health and /handbook/ are served from cockpit/ and docs/,
        # never from web/, so the public build cannot ship them.
        try:
            if str(ROOT) not in sys.path:
                sys.path.insert(0, str(ROOT))
            from cockpit.serve_routes import serve as _cockpit_serve
            if _cockpit_serve(self):
                return
        except Exception:                      # an operator page must never 500 the site
            pass
        if self.path.split("?")[0] == "/api/decisions":
            if not self._local_request():
                return self._json({"ok": False, "error": "loopback only"}, code=403)
            try:
                items = (_dec_store().load() or {}).get("items") or []
                return self._json({"ok": True, "writable": True, "items": items})
            except Exception as exc:                   # the hub falls back to read-only
                return self._json({"ok": False, "error": str(exc)}, code=500)
        if self.path.split("?")[0] == "/api/paper":
            book = load_book()
            return self._json({"ok": True, "entries": book["entries"],
                               "removed": book["removed"],
                               "scoring": _SCORING.is_set()})
        try:
            if self._try_gzip():
                return
        except Exception:                      # compression must never 500 a page
            pass
        return super().do_GET()

    def do_POST(self):
        route = self.path.split("?")[0]
        try:
            if route == "/api/paper/add":
                return self._json(add_entries(self._body()))
            if route == "/api/paper/remove":
                return self._json(remove_entry(self._body()))
            if route == "/api/paper/rescore":
                rescore_async()
                return self._json({"ok": True, "scoring": True})
            if route.startswith("/api/decisions/"):
                # a page on another site must not be able to decide for the owner: JSON only
                # (forces a CORS preflight this server never answers) and a loopback Host/Origin
                if not self._local_request() or "application/json" not in (self.headers.get("Content-Type") or ""):
                    return self._json({"ok": False, "error": "loopback JSON only"}, code=403)
                res = decisions_write(route.rsplit("/", 1)[-1], self._body())
                return self._json(res, code=200 if res.get("ok") else 400)
        except Exception as exc:                       # never take the server down
            return self._json({"ok": False, "error": str(exc)}, code=500)
        self._json({"ok": False, "error": "no such endpoint"}, code=404)

    def end_headers(self):
        # web/data/*.json is rewritten by the nightly pipeline under a live tab
        if self.path.startswith("/data/"):
            self.send_header("Cache-Control", "no-cache, must-revalidate")
        super().end_headers()

    def log_message(self, fmt, *args):
        # the launchd log is for errors and pipeline output, not a hit-by-hit access log
        if "/api/" in (self.path or ""):
            super().log_message(fmt, *args)


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8799
    handler = partial(Handler, directory=str(WEB_DIR))
    srv = ThreadingHTTPServer(("127.0.0.1", port), handler)
    print(f"serve_local: http://127.0.0.1:{port}  (web/ + paper book API, loopback only)",
          flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
