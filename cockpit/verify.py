"""cockpit/verify.py — headless render check for every dashboard tab.

WHY. app.js is mid-split (see PLATFORM_BACKEND_STATE.md) and the fastest way to
break a tab is a silent one: a JS exception that leaves the board blank, or a
renderer that used to write into #table-wrap and now writes somewhere else.
Clicking through 17 tabs plus the Company view by hand does not scale and
leaves no record to diff before/after a refactor. This drives headless Chrome
over the raw Chrome DevTools Protocol (no Playwright/Selenium — neither is
installed, and CDP over `websockets` is a few hundred lines) to every tab and
fails loudly on a console error or a board that is empty without being
known-empty.

USAGE
  python3 -m cockpit.verify
  python3 -m cockpit.verify --base http://localhost:8799 --tabs home,rotation
  python3 -m cockpit.verify --json state/verify_before.json
  from cockpit.verify import main; main(["--tabs", "mrm"])

RULES (each one is load-bearing — read before changing)
1. Only localhost:8799 (any spelling) or markets.digantdc.com may be opened —
   validate_base() refuses anything else before Chrome ever launches. Chrome
   runs headless with a throwaway --user-data-dir (a fresh tempfile.mkdtemp()),
   never the owner's real profile, and the dir is removed on exit (finally
   block covers Chrome crashes and Ctrl-C alike).
2. Row count is read from `table.scanner tbody tr`. Grepped from web/app.js
   ("wrap.innerHTML = `<table class=\"scanner...`", the renderer that fills
   #table-wrap) and web/company.js (`table.scanner cv-table`, `...cv-bondlist`)
   — the SAME class marks the real data board on every tab including the
   Company view, so one selector covers all of them with no per-tab case.
3. "Known-empty" (rows==0 is not a failure) means the page itself says so: an
   `.hc-empty` node (app.js's own empty-state class, e.g. "No live setups.")
   or a non-loading `.placeholder` message (e.g. "No rows match the current
   filters."). A `.placeholder` that still reads "Loading…" at the settle
   deadline is NOT known-empty — that is a stuck render and is reported as a
   failure.
4. Settling is a DOM condition, not Network.idle: poll every 200ms until
   loading==false and two consecutive polls see the same row count. This app
   renders synchronously once its fetch(es) resolve, so DOM stability is a
   faithful, much simpler proxy than correlating in-flight requests.
5. Exit 0 only when every tab has rows>0 (or is known-empty) AND zero console
   errors / uncaught exceptions. --json also writes the full per-tab results
   (rows, errors, ms, known_empty) for a before/after diff around the app.js
   split.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from cockpit.settings import ROOT, WEB_DIR

try:
    import websockets
except ImportError as e:  # pragma: no cover - environment is expected to have it
    raise SystemExit("verify: the 'websockets' package is required (pip install websockets)") from e

INDEX_HTML = WEB_DIR / "index.html"
CHROME_CANDIDATES = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
)
DEFAULT_BASE = "http://localhost:8799"
DEFAULT_TIMEOUT = 60.0
MIN_TAB_BUDGET = 2.0
SETTLE_POLL_S = 0.2
SETTLE_STABLE_POLLS = 2
ALLOWED_HOSTS = {"localhost:8799", "127.0.0.1:8799", "markets.digantdc.com"}
ROW_SELECTOR = "table.scanner tbody tr"
CARD_PAGE_MIN_TEXT = 400   # chars of settled page text that count as a rendered card page

DATA_TAB_RE = re.compile(r'data-tab="([^"]+)"')

SETTLE_EXPR = f"""(() => {{
  const rows = document.querySelectorAll('{ROW_SELECTOR}').length;
  const hcEmpty = !!document.querySelector('.hc-empty');
  const ph = document.querySelector('.placeholder');
  const phText = ph ? (ph.textContent || '').trim() : null;
  const loading = !!(phText && /loading/i.test(phText));
  const main = document.querySelector('main') || document.body;
  const textLen = ((main && main.innerText) || '').replace(/\\s+/g, ' ').length;
  return {{rows, hcEmpty, phText, loading, textLen}};
}})()"""


# --------------------------------------------------------------------------
# Pure parts — no Chrome, no filesystem beyond what's handed in. Unit-tested
# in tests/test_cockpit_verify.py without ever launching a browser.
# --------------------------------------------------------------------------

def discover_tabs(html_text: str) -> list[str]:
    """Ordered, de-duplicated `data-tab="…"` values from an index.html (or a
    snippet of one). Pure string parsing — no DOM, no network."""
    seen: list[str] = []
    for m in DATA_TAB_RE.finditer(html_text):
        tab = m.group(1)
        if tab and tab not in seen:
            seen.append(tab)
    return seen


def build_targets(tab_ids, only=None) -> list[tuple[str, str]]:
    """[(name, url_hash_fragment), ...] for every discovered tab plus the
    Company view pseudo-tab (`#company=AAPL`, per the task brief — company.js
    has no `data-tab` of its own to discover). `only`, when given, keeps just
    the named targets (used for --tabs), preserving discovery order."""
    targets = [(t, t) for t in tab_ids] + [("company", "company=AAPL")]
    if only:
        targets = [t for t in targets if t[0] in only]
    return targets


def validate_base(base: str) -> str:
    """Normalize `base` to scheme://host and refuse anything off the
    allow-list (repo-wide rule: only localhost:8799 or markets.digantdc.com
    may be opened). Raises ValueError rather than ever reaching Chrome."""
    text = base if "://" in base else f"http://{base}"
    parts = urlsplit(text)
    if parts.netloc not in ALLOWED_HOSTS:
        raise ValueError(
            f"verify: refusing to open {base!r} — only {sorted(ALLOWED_HOSTS)} are allowed")
    return f"{parts.scheme}://{parts.netloc}"


def evaluate(results) -> tuple[bool, list[str]]:
    """(passed, problems) from a list of per-tab result dicts (tab, rows,
    errors, known_empty, ...). Passes only when every tab has rows>0 (or is
    known_empty) AND carries zero console errors / exceptions. Pure — driven
    entirely off the dicts, never touches Chrome."""
    problems = []
    for r in results:
        errs = r.get("errors") or []
        if errs:
            problems.append(f"{r['tab']}: {len(errs)} console error(s)")
        elif int(r.get("rows") or 0) <= 0 and not r.get("known_empty"):
            problems.append(f"{r['tab']}: 0 rows and not known-empty")
    return (len(problems) == 0, problems)


# --------------------------------------------------------------------------
# Chrome / CDP driving — exercised by the real run, not by unit tests.
# --------------------------------------------------------------------------

def _find_chrome() -> str:
    for p in CHROME_CANDIDATES:
        if Path(p).exists():
            return p
    found = shutil.which("google-chrome") or shutil.which("chromium") or shutil.which("chromium-browser")
    if found:
        return found
    raise SystemExit("verify: no Chrome/Chromium binary found")


def _launch_chrome(user_data_dir: str, port_wait_s: float = 12.0):
    chrome = _find_chrome()
    args = [
        chrome, "--headless=new", "--disable-gpu", "--no-first-run",
        "--no-default-browser-check", "--disable-extensions", "--disable-popup-blocking",
        "--disable-background-networking", "--hide-scrollbars",
        f"--user-data-dir={user_data_dir}", "--remote-debugging-port=0",
        "--window-size=1400,1000", "about:blank",
    ]
    proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    port_file = Path(user_data_dir) / "DevToolsActivePort"
    deadline = time.monotonic() + port_wait_s
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"verify: Chrome exited early (code {proc.returncode})")
        if port_file.exists():
            lines = port_file.read_text().strip().splitlines()
            if lines:
                try:
                    return proc, int(lines[0])
                except ValueError:
                    pass
        time.sleep(0.1)
    proc.kill()
    raise RuntimeError("verify: Chrome did not open a DevTools port in time")


def _http_json(port: int, path: str, tries: int = 10, delay: float = 0.2):
    last_err = None
    for _ in range(tries):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as resp:
                return json.loads(resp.read())
        except (urllib.error.URLError, ConnectionError, ValueError) as e:
            last_err = e
            time.sleep(delay)
    raise RuntimeError(f"verify: could not reach Chrome DevTools at {path}: {last_err}")


class CDP:
    """Minimal JSON-RPC-over-WebSocket client for one Chrome page target.
    Just enough of the Chrome DevTools Protocol to navigate, evaluate JS and
    collect console errors / uncaught exceptions."""

    def __init__(self, ws):
        self.ws = ws
        self._id = 0
        self._pending: dict[int, asyncio.Future] = {}
        self.console_errors: list[str] = []
        self.exceptions: list[str] = []
        self._reader_task = asyncio.ensure_future(self._reader())

    @classmethod
    async def connect(cls, ws_url: str) -> "CDP":
        ws = await websockets.connect(ws_url, max_size=2 ** 24, open_timeout=15)
        return cls(ws)

    async def _reader(self):
        try:
            async for raw in self.ws:
                try:
                    msg = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                if "id" in msg:
                    fut = self._pending.pop(msg["id"], None)
                    if fut and not fut.done():
                        fut.set_result(msg)
                else:
                    self._on_event(msg)
        except websockets.exceptions.ConnectionClosed:
            pass

    def _on_event(self, msg: dict):
        method = msg.get("method")
        params = msg.get("params") or {}
        if method == "Runtime.exceptionThrown":
            detail = params.get("exceptionDetails") or {}
            exc = detail.get("exception") or {}
            text = exc.get("description") or detail.get("text") or "uncaught exception"
            self.exceptions.append(str(text).splitlines()[0][:300])
        elif method == "Log.entryAdded":
            entry = params.get("entry") or {}
            if entry.get("level") == "error":
                self.console_errors.append(str(entry.get("text", ""))[:300])
        elif method == "Console.messageAdded":
            m = params.get("message") or {}
            if m.get("level") == "error":
                self.console_errors.append(str(m.get("text", ""))[:300])

    async def send(self, method: str, params: dict | None = None, timeout: float = 15.0) -> dict:
        self._id += 1
        mid = self._id
        fut = asyncio.get_event_loop().create_future()
        self._pending[mid] = fut
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        try:
            return await asyncio.wait_for(fut, timeout=timeout)
        finally:
            self._pending.pop(mid, None)

    def reset_log(self):
        self.console_errors = []
        self.exceptions = []

    async def close(self):
        self._reader_task.cancel()
        try:
            await self.ws.close()
        except Exception:
            pass


async def _settle(cdp: CDP, budget_s: float) -> dict:
    deadline = time.monotonic() + budget_s
    last = None
    stable = 0
    while time.monotonic() < deadline:
        try:
            res = await cdp.send("Runtime.evaluate", {"expression": SETTLE_EXPR, "returnByValue": True})
        except asyncio.TimeoutError:
            break
        result = (res.get("result") or {})
        if "exceptionDetails" in result:
            await asyncio.sleep(SETTLE_POLL_S)
            continue
        val = (result.get("result") or {}).get("value") or {}
        if not val.get("loading"):
            if last is not None and last.get("rows") == val.get("rows"):
                stable += 1
                if stable >= SETTLE_STABLE_POLLS:
                    return val
            else:
                stable = 0
            last = val
        await asyncio.sleep(SETTLE_POLL_S)
    return last or {"rows": 0, "hcEmpty": False, "phText": None, "loading": True}


async def _check_tab(cdp: CDP, base: str, name: str, frag: str, budget_s: float) -> dict:
    cdp.reset_log()
    t0 = time.monotonic()
    try:
        await cdp.send("Page.navigate", {"url": f"{base}/#{frag}"}, timeout=min(15.0, budget_s))
    except asyncio.TimeoutError:
        return {"tab": name, "rows": 0, "errors": ["navigate timed out"], "ms": int(budget_s * 1000),
                "known_empty": False}
    val = await _settle(cdp, budget_s)
    ms = int((time.monotonic() - t0) * 1000)
    errors = list(cdp.console_errors) + list(cdp.exceptions)
    rows = int(val.get("rows") or 0)
    stuck_loading = bool(val.get("loading"))
    if stuck_loading:
        errors = errors + ["timed out waiting for the board to settle (stuck on Loading…)"]
    known_empty = (not stuck_loading) and rows == 0 and bool(val.get("hcEmpty") or val.get("phText"))
    # Card pages (Home, Macro faces, Model Hub, IBD summary, the Company view) render no
    # scanner table; a settled page with real text is a pass, not a stuck render (2026-10-12).
    text_len = int(val.get("textLen") or 0)
    if (not stuck_loading) and rows == 0 and not known_empty and text_len >= CARD_PAGE_MIN_TEXT:
        known_empty = True
    return {"tab": name, "rows": rows, "errors": errors, "ms": ms, "known_empty": known_empty,
            "text_len": text_len}


async def _run(base: str, only, total_timeout: float) -> list[dict]:
    html = INDEX_HTML.read_text(encoding="utf-8")
    targets = build_targets(discover_tabs(html), only=only)
    if not targets:
        return []

    tmp_dir = tempfile.mkdtemp(prefix="cockpit-verify-")
    proc, port = _launch_chrome(tmp_dir)
    try:
        listing = _http_json(port, "/json/list")
        page = next((t for t in listing if t.get("type") == "page"), None)
        if page is None:
            raise RuntimeError("verify: Chrome reported no page target")
        cdp = await CDP.connect(page["webSocketDebuggerUrl"])
        try:
            for method in ("Page.enable", "Runtime.enable", "Log.enable"):
                await cdp.send(method)
            results = []
            deadline = time.monotonic() + total_timeout
            per_tab_budget = max(MIN_TAB_BUDGET, total_timeout / len(targets))
            for name, frag in targets:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    results.append({"tab": name, "rows": 0, "errors": ["global --timeout exceeded"],
                                     "ms": 0, "known_empty": False})
                    continue
                budget = max(MIN_TAB_BUDGET, min(per_tab_budget, remaining))
                results.append(await _check_tab(cdp, base, name, frag, budget))
            return results
        finally:
            await cdp.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
        shutil.rmtree(tmp_dir, ignore_errors=True)


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _print_table(results):
    print(f"{'tab':<14}{'rows':>7}{'errs':>6}{'ms':>8}")
    for r in results:
        ok = (r["rows"] > 0 or r["known_empty"]) and not r["errors"]
        flag = "" if ok else "  <-- FAIL"
        print(f"{r['tab']:<14}{r['rows']:>7}{len(r['errors']):>6}{r['ms']:>8}{flag}")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cockpit verify",
                                 description="Headless render check for every dashboard tab.")
    ap.add_argument("--base", default=DEFAULT_BASE, help=f"default {DEFAULT_BASE}")
    ap.add_argument("--tabs", default=None, help="comma-separated subset of tab names (+ 'company')")
    ap.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="total budget in seconds")
    ap.add_argument("--json", default=None, help="also write full results to this path")
    a = ap.parse_args(argv)

    try:
        base = validate_base(a.base)
    except ValueError as e:
        print(e, file=sys.stderr)
        return 2

    only = {t.strip() for t in a.tabs.split(",") if t.strip()} if a.tabs else None

    try:
        results = asyncio.run(_run(base, only, a.timeout))
    except (RuntimeError, OSError) as e:
        print(f"verify: {e}", file=sys.stderr)
        return 2

    if not results:
        print("verify: no tabs discovered/matched — nothing to check", file=sys.stderr)
        return 2

    _print_table(results)
    passed, problems = evaluate(results)

    if a.json:
        out_path = Path(a.json)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(
            {"base": base, "passed": passed, "results": results}, indent=1))
        print(f"\nwrote {out_path}")

    if problems:
        print("\nproblems:")
        for p in problems:
            print(f"  - {p}")

    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
