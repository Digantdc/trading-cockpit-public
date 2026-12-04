#!/usr/bin/env python3
"""Render a Cockpit tutorial to MP4: headless Chrome frames (CDP) + macOS `say` narration + ffmpeg-static.

    python3 tutorials/render/render.py <id> [--base URL] [--fps 30] [--size 1920x1080] [--voice NAME]
                                       [--resume] [--keep-frames] [--stub] [--check] [--detach] ...

The page <base>?tour=<id>&export=1#<tab> must expose the export contract (README.md):
    Tutor.exportReady() -> Promise (story loaded and routed)
    Tutor.exportInfo()  -> {id, duration, fps_hint, width, height, captions: [{t0, t1, text}]}
    Tutor.exportSeek(t) -> Promise resolved once the frame for t seconds is painted (same t -> same pixels)

Stages, each resumable from work/<id>/progress.json:
  capture   frame n is time (n-1)/fps: exportSeek, then Page.captureScreenshot -> work/<id>/frames/f000001.jpg ...
            Every chunk of frames (default 900 = 30 s) is encoded to work/<id>/seg/s0001.mp4 as soon as it is
            complete (in the background, while the next chunk is captured) and its frames are then deleted,
            so work/ stays far below the 2 GB budget however long the story is.
  narration one `say` clip per caption, fitted to its slot, placed at t0 on a silent track -> narration.m4a
  mux       segments (stream copy) + narration -> tutorials/out/<id>.mp4, captions -> tutorials/out/<id>.srt
Read-only against the site: it only loads pages. A throwaway Chrome profile is used and removed.
"""
from __future__ import annotations

import argparse
import asyncio
import base64
import contextlib
import datetime as dt
import fcntl
import functools
import hashlib
import http.server
import json
import math
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unicodedata
import urllib.parse
import urllib.request

if sys.version_info < (3, 11):
    sys.exit("render.py needs Python 3.11+ (asyncio.TaskGroup); run it with the python3 on your PATH")
try:
    import websockets
except ImportError:  # pragma: no cover
    sys.exit("render.py needs the python 'websockets' package:  python3 -m pip install --user websockets")

HERE = os.path.dirname(os.path.abspath(__file__))              # .../tutorials/render
TUT = os.path.dirname(HERE)                                     # .../tutorials
REPO = os.path.dirname(TUT)                                     # .../sp500-dashboard
OUT_DIR = os.path.join(TUT, "out")
WORK_ROOT = os.path.join(HERE, "work")
CATALOG = os.path.join(TUT, "CATALOG.json")
CHROME = os.environ.get("TUTOR_CHROME", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
DEFAULT_BASE = "http://127.0.0.1:8799/"
STUB_PORT = 8810
STUB_URL = f"http://127.0.0.1:{STUB_PORT}/stub.html"
DEFAULTS = {"fps": 30, "size": "1920x1080", "format": "jpeg", "quality": 92, "chunk": 900, "scheme": "dark",
            "voice": "Samantha", "workers": 1, "draft": False}
# best first; `--voice auto` takes the first one installed (Premium/Enhanced voices are free downloads in
# System Settings > Accessibility > Spoken Content). Plain Samantha is the best of the stock en_US voices.
VOICE_RANK = ("Ava (Premium)", "Zoe (Premium)", "Evan (Premium)", "Nathan (Premium)", "Samantha (Enhanced)",
              "Ava (Enhanced)", "Zoe (Enhanced)", "Allison (Enhanced)", "Susan (Enhanced)", "Tom (Enhanced)",
              "Serena (Premium)", "Daniel (Enhanced)", "Kate (Enhanced)", "Samantha", "Daniel", "Karen", "Moira")
CHECKPOINT_EVERY = 30      # frames between progress.json writes
SPEECH_GAP = 0.12          # seconds of air kept before the next caption starts speaking
MAX_RATE = 240             # `say -r` ceiling (words/min) when a caption must be squeezed into its slot
MAX_TEMPO = 1.25           # then an atempo squeeze on top; past that the overlap is reported, not hidden
LOUDNESS = "I=-16:TP=-1.5:LRA=11"   # spoken-word web target (EBU R128), two-pass linear
PSNR_SAME = 45.0           # dB; two shots at or above this are the same frame (GPU raster noise is ~1 level on a
                           # handful of pixels, ~100 dB; a 1-level shift of EVERY pixel is 48 dB; real drift < 40 dB)
NARRATION_VERSION = 2
TRAILER = {"jpeg": b"\xff\xd9", "png": b"IEND\xaeB`\x82"}
EXT = {"jpeg": "jpg", "png": "png"}
CHROME_FLAGS = [
    "--headless=new", "--remote-debugging-port=0", "--hide-scrollbars", "--mute-audio", "--no-first-run",
    "--no-default-browser-check", "--disable-extensions", "--disable-sync", "--disable-component-update",
    "--use-mock-keychain", "--password-store=basic", "--force-color-profile=srgb", "--disable-lcd-text",
    "--disable-background-timer-throttling", "--disable-backgrounding-occluded-windows",
    "--disable-renderer-backgrounding", "--disable-features=Translate,MediaRouter,OptimizationHints",
]


class FatalError(RuntimeError):
    """A problem a retry cannot fix (no contract, wrong frame size, story changed): stop the run."""


class PageError(RuntimeError):
    """A JavaScript exception thrown by the page."""


# ---------------------------------------------------------------------------------------------- helpers

def log(msg: str) -> None:
    print(f"[{dt.datetime.now():%H:%M:%S}] {msg}", flush=True)


def now_iso() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


def read_json(path, default=None):
    try:
        with open(path, encoding="utf8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def write_json(path, obj) -> None:
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf8") as f:
        json.dump(obj, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, path)


def write_text(path, text) -> None:
    tmp = f"{path}.tmp"
    with open(tmp, "w", encoding="utf8") as f:
        f.write(text)
    os.replace(tmp, path)


def fmt_db(v: float) -> str:
    return "identical" if v >= 999 else f"PSNR {v:.1f} dB"


def hms(secs: float) -> str:
    secs = int(round(max(0.0, secs)))
    h, r = divmod(secs, 3600)
    m, s = divmod(r, 60)
    return f"{h}h{m:02d}m{s:02d}s" if h else (f"{m}m{s:02d}s" if m else f"{s}s")


def dir_bytes(path: str) -> int:
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            with contextlib.suppress(OSError):
                total += os.path.getsize(os.path.join(root, name))
    return total


def fingerprint(obj) -> str:
    return hashlib.sha1(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]


def image_size(data: bytes):
    """(width, height) of a PNG or JPEG held in memory, or None."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    if data[:2] == b"\xff\xd8":
        i = 2
        while i + 9 < len(data):
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xD8, 0x01, 0xFF) or 0xD0 <= marker <= 0xD7:
                i += 1 if marker == 0xFF else 2
                continue
            if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                return int.from_bytes(data[i + 7:i + 9], "big"), int.from_bytes(data[i + 5:i + 7], "big")
            i += 2 + int.from_bytes(data[i + 2:i + 4], "big")
    return None


def frame_ok(path: str, fmt: str) -> bool:
    """A frame file is complete (written whole: right trailer). Frames are renamed into place, so this is a backstop."""
    try:
        if os.path.getsize(path) < 64:
            return False
        with open(path, "rb") as f:
            f.seek(-len(TRAILER[fmt]), os.SEEK_END)
            return f.read() == TRAILER[fmt]
    except OSError:
        return False


def port_open(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _get_json(url: str):
    with urllib.request.urlopen(url, timeout=3) as r:
        return json.load(r)


_FF: str | None = None
_ENCODERS: str | None = None


def ffmpeg() -> str:
    """The ffmpeg-static binary in node_modules (never a system ffmpeg; none is installed on purpose)."""
    global _FF
    if _FF:
        return _FF
    path = None
    with contextlib.suppress(OSError, subprocess.TimeoutExpired):
        r = subprocess.run(["node", "-e", "console.log(require('ffmpeg-static'))"], cwd=HERE,
                           capture_output=True, text=True, timeout=30)
        path = r.stdout.strip() or None
    if not path or not os.path.isfile(path):
        fallback = os.path.join(HERE, "node_modules", "ffmpeg-static", "ffmpeg")
        path = fallback if os.path.isfile(fallback) else None
    if not path:
        raise FatalError("ffmpeg-static is missing:  cd tutorials/render && npm i ffmpeg-static")
    _FF = path
    return path


def has_encoder(name: str) -> bool:
    global _ENCODERS
    if _ENCODERS is None:
        _ENCODERS = subprocess.run([ffmpeg(), "-hide_banner", "-encoders"], capture_output=True, text=True).stdout
    return re.search(rf"^\s*A\S*\s+{re.escape(name)}\s", _ENCODERS, re.M) is not None


async def run(cmd, timeout=None):
    """Run a command; return (returncode, stdout, stderr). Killed if the run is cancelled."""
    proc = await asyncio.create_subprocess_exec(*cmd, stdin=asyncio.subprocess.DEVNULL,
                                                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        out, err = await asyncio.wait_for(proc.communicate(), timeout)
    except BaseException:
        with contextlib.suppress(ProcessLookupError):
            proc.kill()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(proc.wait(), 5)
        raise
    return proc.returncode, out.decode("utf8", "replace"), err.decode("utf8", "replace")


async def stream_stats(path: str, stream: str = "v"):
    """(frames, seconds) of one stream, read by a stream-copy pass (ffmpeg-static ships no ffprobe)."""
    rc, out, _err = await run([ffmpeg(), "-hide_banner", "-nostdin", "-v", "error", "-progress", "pipe:1", "-nostats",
                               "-i", path, "-map", f"0:{stream}:0", "-c", "copy", "-f", "null", "-"])
    frames = re.findall(r"^frame=(\d+)", out, re.M)
    t_us = re.findall(r"^out_time_us=(\d+)", out, re.M)
    return (int(frames[-1]) if frames else 0), (int(t_us[-1]) / 1e6 if t_us and t_us[-1].isdigit() else 0.0)


def container_info(path: str) -> dict:
    txt = subprocess.run([ffmpeg(), "-hide_banner", "-nostdin", "-i", path], capture_output=True, text=True).stderr
    m = re.search(r"Duration: (\d+):(\d+):(\d+(?:\.\d+)?)", txt)
    dur = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3)) if m else 0.0
    streams = [f"{k}: {v.strip()}" for k, v in re.findall(r"Stream #\d+:\d+[^:]*: (Video|Audio|Subtitle): (.*)", txt)]
    return {"duration": dur, "streams": streams}


# ---------------------------------------------------------------------------------------------- speech

_MONEY = {"K": "thousand", "M": "million", "B": "billion", "T": "trillion"}
_SUBS = [
    (re.compile(r"\s*(?:→|⟶|➜|➔|⇒|->)\s*"), ", then "),
    (re.compile(r"\s*(?:←|⟵|<-)\s*"), ", from "),
    (re.compile(r"\s*(?:↔|⇄)\s*"), " versus "),
    (re.compile(r"\bvs\.?(?=\s)", re.I), "versus"),
    (re.compile(r"\s*×\s*"), " times "),
    (re.compile(r"\s*≥\s*"), " at least "),
    (re.compile(r"\s*≤\s*"), " at most "),
    (re.compile(r"[≈~]\s*(?=[\d$€£¥])"), "about "),
    (re.compile(r"\s*&\s*"), " and "),
    (re.compile("−"), "-"),                                   # minus sign, so "−4%" reads "minus 4 percent"
    (re.compile(r"(?<=\d)\s*[–—]\s*(?=\d)"), " to "),             # 2020–2024
    (re.compile(r"\s*[–—·•|]\s*"), ", "),
    (re.compile(r"([$€£¥])\s?(\d+(?:\.\d+)?)\s?([KMBT])\b"), lambda m: f"{m.group(1)}{m.group(2)} {_MONEY[m.group(3)]}"),
    (re.compile(r"(\d(?:[\d.,]*\d)?)x\b"), r"\1 times"),          # 24.1x -> 24.1 times
]


def speech_text(text: str) -> str:
    """Caption -> what `say` should read: arrows and symbols become words, emoji and pictographs are dropped."""
    s = str(text)
    for rx, rep in _SUBS:
        s = rx.sub(rep, s)
    keep = []
    for ch in s:
        o, cat = ord(ch), unicodedata.category(ch)
        if cat in ("So", "Sk", "Cs", "Co", "Cn") or ch in "‍︎️" or 0x2190 <= o <= 0x21FF \
                or 0x2500 <= o <= 0x27BF or 0x2B00 <= o <= 0x2BFF:
            keep.append(" ")
        else:
            keep.append(ch)
    s = re.sub(r"[*_`#\[\]{}<>]", " ", "".join(keep))
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"\s+([,.;:!?])", r"\1", s)
    s = re.sub(r"^[,.;:]\s*", "", s)
    return s


def installed_voices():
    out = subprocess.run(["say", "-v", "?"], capture_output=True, text=True).stdout
    voices = []
    for line in out.splitlines():
        m = re.match(r"^(.+?)\s+([a-z]{2,3}_[A-Z0-9]{2,3})\s+#", line)
        if m:
            voices.append((m.group(1).strip(), m.group(2)))
    return voices


def resolve_voice(name: str) -> str:
    voices = installed_voices()
    names = {n for n, _ in voices}
    if name == "auto":
        for cand in VOICE_RANK:
            if cand in names:
                return cand
        return next((n for n, loc in voices if loc == "en_US"), DEFAULTS["voice"])
    if name not in names:
        raise FatalError(f"voice {name!r} is not installed (see --list-voices)")
    return name


# ---------------------------------------------------------------------------------------------- Chrome / CDP

class CDP:
    """One DevTools websocket: replies are matched to requests by id; events are watched for crashes and errors."""

    def __init__(self, ws, label: str):
        self.ws, self.label, self.n = ws, label, 0
        self.pending: dict[int, asyncio.Future] = {}
        self.dead: BaseException | None = None
        self.page_errors = 0
        self.reader = asyncio.create_task(self._read())

    async def _read(self):
        try:
            async for raw in self.ws:
                msg = json.loads(raw)
                if "id" in msg:
                    fut = self.pending.pop(msg["id"], None)
                    if fut is not None and not fut.done():
                        fut.set_result(msg)
                else:
                    self._event(msg)
        except Exception as e:  # the socket went away under us
            self.dead = e
        finally:
            if self.dead is None:
                self.dead = ConnectionError("DevTools socket closed")
            self._fail_all(self.dead)

    def _fail_all(self, err):
        for fut in self.pending.values():
            if not fut.done():
                fut.set_exception(ConnectionError(f"{self.label}: {err}"))
        self.pending.clear()

    def _event(self, msg):
        method, p = msg.get("method", ""), msg.get("params", {})
        if method == "Inspector.targetCrashed":
            self.dead = ConnectionError("the page's renderer crashed")
            self._fail_all(self.dead)
        elif method == "Runtime.exceptionThrown" or (method == "Runtime.consoleAPICalled" and p.get("type") == "error"):
            self.page_errors += 1
            if self.page_errors <= 5:
                if method == "Runtime.exceptionThrown":
                    d = p.get("exceptionDetails", {})
                    text = (d.get("exception") or {}).get("description") or d.get("text", "")
                else:
                    text = " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", []))
                log(f"{self.label}: page error: {str(text)[:300]}")

    async def call(self, method: str, timeout: float = 60.0, **params):
        if self.dead is not None:
            raise ConnectionError(f"{self.label}: {self.dead}")
        self.n += 1
        mid = self.n
        fut = asyncio.get_running_loop().create_future()
        self.pending[mid] = fut
        try:
            await self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
            msg = await asyncio.wait_for(fut, timeout)
        except asyncio.TimeoutError:
            raise TimeoutError(f"{self.label}: {method} took longer than {timeout:.0f}s") from None
        finally:
            self.pending.pop(mid, None)
        if "error" in msg:
            raise RuntimeError(f"{method}: {msg['error'].get('message', msg['error'])}")
        return msg.get("result", {})

    async def js(self, expr: str, timeout: float = 60.0):
        r = await self.call("Runtime.evaluate", timeout=timeout, expression=expr, awaitPromise=True, returnByValue=True)
        if "exceptionDetails" in r:
            d = r["exceptionDetails"]
            text = (d.get("exception") or {}).get("description") or d.get("text", "")
            raise PageError(f"{self.label}: {str(text)[:400]}")
        return r.get("result", {}).get("value")

    async def close(self):
        self.reader.cancel()
        with contextlib.suppress(Exception):
            await asyncio.wait_for(self.ws.close(), 3)


class Browser:
    """A headless Chrome with one page, sized and themed for capture, on a throwaway profile."""

    CONTRACT = ("!!(window.Tutor && typeof Tutor.exportInfo === 'function' && "
                "typeof Tutor.exportSeek === 'function' && typeof Tutor.exportReady === 'function')")
    # freeze-css (default on): for CSS that still runs on the wall clock. Transitions are switched off; after every
    # seek, each animation the page left RUNNING is pinned: loops get one global phase (currentTime = t), one-shots
    # their end state (the same on every chunk, worker and resume seam). Animations the page pauses and seeks
    # itself (the right way, see stub.html) are never touched.
    FREEZE_CSS = ("(() => { if (document.getElementById('render-freeze')) return 1; const s = document.createElement('style');"
                  " s.id = 'render-freeze'; s.textContent = '*,*::before,*::after{transition:none!important}';"
                  " (document.head || document.documentElement).appendChild(s); return 1; })()")
    FREEZE_SYNC = ("const S = window.__rfSeen || (window.__rfSeen = new WeakMap());"
                   " for (const a of document.getAnimations()) { let loop = S.get(a);"
                   " if (loop === undefined) { if (a.playState !== 'running') continue;"
                   " try { loop = a.effect.getTiming().iterations === Infinity; } catch (e) { loop = false; }"
                   " S.set(a, loop); }"
                   " try { if (loop) { a.pause(); a.currentTime = {ms}; } else { a.finish(); } } catch (e) {} }")

    def __init__(self, tag: str, size, scheme: str, freeze: bool = False):
        self.tag, (self.w, self.h), self.scheme, self.freeze = tag, size, scheme, freeze
        self.proc: subprocess.Popen | None = None
        self.prof: str | None = None
        self.cdp: CDP | None = None

    async def start(self):
        if not os.path.exists(CHROME):
            raise FatalError(f"Google Chrome not found at {CHROME} (set TUTOR_CHROME)")
        self.prof = tempfile.mkdtemp(prefix=f"{self.tag}-")
        self.proc = subprocess.Popen([CHROME, *CHROME_FLAGS, f"--user-data-dir={self.prof}",
                                      f"--window-size={self.w},{self.h}", "about:blank"],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        port, port_file = None, os.path.join(self.prof, "DevToolsActivePort")   # port 0 -> Chrome picks a free one
        for _ in range(300):
            if self.proc.poll() is not None:
                raise RuntimeError(f"Chrome exited at start-up (code {self.proc.returncode})")
            with contextlib.suppress(OSError, ValueError):
                with open(port_file) as f:
                    first = f.readline().strip()
                if first:
                    port = int(first)
                    break
            await asyncio.sleep(0.05)
        if not port:
            raise RuntimeError("Chrome did not open its DevTools port")
        target = None
        for _ in range(100):
            with contextlib.suppress(Exception):
                tabs = await asyncio.to_thread(_get_json, f"http://127.0.0.1:{port}/json/list")
                target = next((t for t in tabs if t.get("type") == "page"), None)
            if target:
                break
            await asyncio.sleep(0.05)
        if not target:
            raise RuntimeError("Chrome has no page target")
        ws = await websockets.connect(target["webSocketDebuggerUrl"], max_size=None, ping_interval=None,
                                      open_timeout=20, close_timeout=2)
        self.cdp = c = CDP(ws, self.tag.split("-")[-1])
        for m in ("Page.enable", "Runtime.enable", "Inspector.enable"):
            await c.call(m)
        await c.call("Emulation.setDeviceMetricsOverride", width=self.w, height=self.h, deviceScaleFactor=1,
                     mobile=False, screenWidth=self.w, screenHeight=self.h)
        features = [{"name": "prefers-reduced-motion", "value": "no-preference"}]
        if self.scheme in ("dark", "light"):
            features.append({"name": "prefers-color-scheme", "value": self.scheme})
        await c.call("Emulation.setEmulatedMedia", media="screen", features=features)
        with contextlib.suppress(RuntimeError):
            await c.call("Emulation.setFocusEmulationEnabled", enabled=True)
        return self

    async def stop(self):
        if self.cdp:
            await self.cdp.close()
            self.cdp = None
        if self.proc and self.proc.poll() is None:
            with contextlib.suppress(OSError):
                self.proc.terminate()         # the browser takes its helper processes down with it
            for _ in range(50):
                if self.proc.poll() is not None:
                    break
                await asyncio.sleep(0.1)
            else:
                with contextlib.suppress(OSError):
                    self.proc.kill()
        if self.prof:
            shutil.rmtree(self.prof, ignore_errors=True)
            self.prof = None

    async def goto(self, url: str, timeout: float = 60.0):
        r = await self.cdp.call("Page.navigate", timeout=timeout, url=url)
        if r.get("errorText"):
            hint = " (is the dashboard server running? bin/cockpit status)" if ":8799" in url else ""
            raise FatalError(f"cannot load {url}: {r['errorText']}{hint}")

    async def skin(self, url: str) -> str:
        """The skin the site paints today (data-skin on <html>; none = classic), read from a quick load."""
        await self.goto(url)
        for _ in range(120):
            with contextlib.suppress(RuntimeError):
                if await self.cdp.js("document.readyState !== 'loading'", timeout=5):
                    break
            await asyncio.sleep(0.25)
        return await self.cdp.js("document.documentElement.getAttribute('data-skin') || 'classic'", timeout=10)

    async def open_story(self, url: str, timeout: float) -> dict:
        """Load the story page, wait for window.Tutor and exportReady(), return exportInfo()."""
        await self.goto(url)
        deadline = time.monotonic() + timeout
        while True:
            with contextlib.suppress(RuntimeError):     # mid-navigation: "execution context was destroyed"
                if await self.cdp.js(self.CONTRACT, timeout=10):
                    break
            if time.monotonic() > deadline:
                raise FatalError(f"no export contract on {url} after {timeout:.0f}s "
                                 "(window.Tutor.exportInfo / exportSeek / exportReady missing)")
            await asyncio.sleep(0.25)
        await self.cdp.js("Promise.resolve(Tutor.exportReady()).then(() => true)",
                          timeout=max(5.0, deadline - time.monotonic()))
        if self.freeze:
            await self.cdp.js(self.FREEZE_CSS, timeout=10)
        return await self.cdp.js("JSON.parse(JSON.stringify(Tutor.exportInfo()))", timeout=20)

    async def seek(self, t: float, timeout: float = 60.0):
        then = ("() => { " + self.FREEZE_SYNC.replace("{ms}", f"{t * 1000:.3f}") + " return 1; }") if self.freeze else "() => 1"
        await self.cdp.js(f"Promise.resolve(Tutor.exportSeek({t:.6f})).then({then})", timeout=timeout)

    async def shot(self, fmt: str, quality: int, timeout: float = 60.0) -> bytes:
        params = {"format": fmt, "fromSurface": True, "captureBeyondViewport": False, "optimizeForSpeed": True}
        if fmt == "jpeg":
            params["quality"] = quality
        r = await self.cdp.call("Page.captureScreenshot", timeout=timeout, **params)
        return base64.b64decode(r["data"])


ORPHAN_RX = re.compile(r"--user-data-dir=\S*/tutor-(?:render|check)-[a-z0-9-]+-")


def sweep_orphans() -> None:
    """Stop headless Chromes orphaned by a killed render (the Chrome binary, parent gone = ppid 1, a tutor-render-
    or tutor-check- profile) and remove stale profile folders. A live render's Chrome has a live parent: untouched."""
    out = subprocess.run(["ps", "-axo", "pid=,ppid=,args="], capture_output=True, text=True).stdout
    killed = []
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) == 3 and parts[1] == "1" and parts[2].startswith(CHROME + " ") and ORPHAN_RX.search(parts[2]):
            with contextlib.suppress(OSError, ValueError):
                os.kill(int(parts[0]), signal.SIGTERM)
                killed.append(parts[0])
    if killed:
        log(f"stopped {len(killed)} orphaned capture Chrome(s) from an earlier killed run: pid {', '.join(killed)}")
        time.sleep(1.0)
        out = subprocess.run(["ps", "-axo", "args="], capture_output=True, text=True).stdout
    tmp = tempfile.gettempdir()
    for name in os.listdir(tmp):
        path = os.path.join(tmp, name)
        if re.match(r"tutor-(render|check)-", name) and path not in out and \
                time.time() - os.path.getmtime(path) > 600:
            shutil.rmtree(path, ignore_errors=True)


class _StubHandler(http.server.SimpleHTTPRequestHandler):
    """Serves stub.html and nothing else (work/ and node_modules/ sit in the same folder)."""

    def do_GET(self):
        if urllib.parse.urlsplit(self.path).path != "/stub.html":
            self.send_error(404)
            return
        super().do_GET()

    def log_message(self, *_args):
        pass


def start_stub_server():
    """Serve stub.html on 127.0.0.1:8810 from a thread of this process for the run (it cannot outlive the run),
    unless something already serves the stub there (e.g. `python3 -m http.server 8810 -d tutorials/render`)."""
    if port_open(STUB_PORT):
        with contextlib.suppress(Exception):
            with urllib.request.urlopen(STUB_URL, timeout=3) as r:
                if b"exportSeek" in r.read():
                    log(f"using the stub already served on :{STUB_PORT}")
                    return None
        raise FatalError(f"port {STUB_PORT} is busy with something that is not the stub")
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", STUB_PORT), functools.partial(_StubHandler, directory=HERE))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, name="stub-server", daemon=True).start()
    log(f"serving stub.html on 127.0.0.1:{STUB_PORT} for this run")
    return srv


def stop_stub_server(srv) -> None:
    if srv is not None:
        srv.shutdown()
        srv.server_close()


def story_url(base: str, rid: str, frag: str, skin: str | None, params) -> str:
    u = urllib.parse.urlsplit(base)
    q = [(k, v) for k, v in urllib.parse.parse_qsl(u.query, keep_blank_values=True) if k not in ("tour", "export", "skin")]
    q += [("tour", rid), ("export", "1")] + ([("skin", skin)] if skin else []) + list(params)
    return urllib.parse.urlunsplit((u.scheme, u.netloc, u.path or "/", urllib.parse.urlencode(q),
                                    frag.lstrip("#") if frag else u.fragment))


def catalog_hash(rid: str) -> str:
    """The tab a story lives on, from tutorials/CATALOG.json ("#rotation (face perf)" -> "#rotation")."""
    for s in (read_json(CATALOG, {}) or {}).get("stories", []):
        if s.get("id") == rid:
            m = re.search(r"#[A-Za-z0-9_/-]+", str(s.get("where", "")))
            return m.group(0) if m else ""
    return ""


def validate_info(info, rid: str, size) -> list[str]:
    """Check exportInfo(); raise on what makes a render impossible, return warnings for the rest."""
    if not isinstance(info, dict):
        raise FatalError(f"Tutor.exportInfo() returned {type(info).__name__}, not an object")
    dur = info.get("duration")
    if not isinstance(dur, (int, float)) or not math.isfinite(dur) or dur <= 0:
        raise FatalError(f"exportInfo().duration must be seconds > 0, got {dur!r}")
    warn = []
    if info.get("id") != rid:
        warn.append(f"exportInfo().id is {info.get('id')!r}, expected {rid!r}")
    if dur > 900:
        warn.append(f"duration {dur:.0f}s is over 15 minutes")
    if (info.get("width"), info.get("height")) != tuple(size) and info.get("width"):
        warn.append(f"page asks for {info.get('width')}x{info.get('height')}, capturing {size[0]}x{size[1]}")
    caps = info.get("captions")
    if not isinstance(caps, list):
        raise FatalError("exportInfo().captions must be a list of {t0, t1, text}")
    prev = -1.0
    for i, c in enumerate(caps):
        ok = isinstance(c, dict) and all(isinstance(c.get(k), (int, float)) for k in ("t0", "t1")) \
            and isinstance(c.get("text"), str)
        if not ok:
            raise FatalError(f"caption {i + 1} is not {{t0, t1, text}}: {str(c)[:120]}")
        if not (0 <= c["t0"] < c["t1"] <= dur + 0.5):
            warn.append(f"caption {i + 1} times {c['t0']}–{c['t1']} are outside 0–{dur}")
        if c["t0"] < prev:
            warn.append(f"caption {i + 1} starts before caption {i} ends")
        if not c["text"].strip():
            warn.append(f"caption {i + 1} has no text")
        prev = c["t1"]
    return warn


# ---------------------------------------------------------------------------------------------- captions

def srt_ts(t: float) -> str:
    ms = int(round(max(0.0, t) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def wrap_caption(text: str, width: int = 42) -> str:
    if len(text) <= width:
        return text
    mid, best = len(text) // 2, None
    for m in re.finditer(r" ", text):
        if best is None or abs(m.start() - mid) < abs(best - mid):
            best = m.start()
    if best is not None and max(best, len(text) - best - 1) <= width + 8:
        return text[:best] + "\n" + text[best + 1:]
    return textwrap.fill(text, width)


def srt_text(captions, duration: float) -> str:
    rows, k = [], 0
    for c in sorted(captions, key=lambda c: float(c["t0"])):
        text = " ".join(str(c.get("text", "")).split())
        if not text:
            continue
        t0 = min(max(0.0, float(c["t0"])), duration)
        t1 = min(max(t0 + 0.2, float(c["t1"])), max(duration, t0 + 0.2))
        k += 1
        rows += [str(k), f"{srt_ts(t0)} --> {srt_ts(t1)}", wrap_caption(text), ""]
    return "\n".join(rows)


# ---------------------------------------------------------------------------------------------- the job

class Job:
    def __init__(self, a):
        self.a = a
        self.rid = a.id
        self.wd = os.path.join(WORK_ROOT, self.rid)
        self.frames = os.path.join(self.wd, "frames")
        self.segdir = os.path.join(self.wd, "seg")
        self.audio = os.path.join(self.wd, "audio")
        self.prog_path = os.path.join(self.wd, "progress.json")
        self.info_path = os.path.join(self.wd, "info.json")
        self.narr_path = os.path.join(self.wd, "narration.m4a")
        self.out_mp4 = os.path.join(OUT_DIR, f"{self.rid}.mp4")
        self.out_srt = os.path.join(OUT_DIR, f"{self.rid}.srt")
        self.prog: dict = {}
        self.browsers: list[Browser] = []
        self.primary: Browser | None = None

    # ---- progress ----
    def save(self, **kw):
        self.prog.update(kw)
        self.prog["updated"] = now_iso()
        write_json(self.prog_path, self.prog)

    def frame_path(self, n: int) -> str:
        return os.path.join(self.frames, f"f{n:06d}.{EXT[self.prog['format']]}")

    def chunks(self):
        S, total = self.prog["chunk"], self.prog["total"]
        return [(c + 1, c * S + 1, min((c + 1) * S, total)) for c in range(math.ceil(total / S))]

    def seg_path(self, k: int) -> str:
        return os.path.join(self.segdir, f"s{k:04d}.mp4")

    def mark(self, n: int, nbytes: int):
        if self.done[n]:
            return
        self.done[n] = 1
        self.n_done += 1
        self.run_frames += 1
        self.run_bytes += nbytes
        while self.next <= self.prog["total"] and self.done[self.next]:
            self.next += 1
        if self.run_frames % CHECKPOINT_EVERY == 0 or self.n_done == self.prog["total"]:
            el = max(1e-6, time.monotonic() - self.t_capture)
            rate = self.run_frames / el
            left = (self.prog["total"] - self.n_done) / rate if rate else 0
            self.save(next_frame=self.next, capture_fps=round(rate, 2))
            log(f"frame {self.n_done}/{self.prog['total']} ({100 * self.n_done / self.prog['total']:.0f}%) · "
                f"{rate:.1f} fps · eta {hms(left)}")

    # ---- setup ----
    def scan(self):
        """Which frames are already done: inside an encoded segment, or a complete frame file on disk."""
        total, fmt = self.prog["total"], self.prog["format"]
        self.done = bytearray(total + 2)
        seg_done = []
        for k, a, b in self.chunks():
            if k in self.prog.get("segments_done", []) and os.path.exists(self.seg_path(k)):
                seg_done.append(k)
                self.done[a:b + 1] = b"\x01" * (b - a + 1)
                if not self.a.keep_frames:      # crash between "segment recorded" and "frames deleted"
                    for n in range(a, b + 1):
                        with contextlib.suppress(FileNotFoundError):
                            os.remove(self.frame_path(n))
        self.prog["segments_done"] = seg_done
        if os.path.isdir(self.frames):
            for name in os.listdir(self.frames):
                m = re.fullmatch(r"f(\d{6})\.(jpg|png)", name)
                path = os.path.join(self.frames, name)
                if name.endswith(".tmp"):
                    os.remove(path)
                elif m and 1 <= int(m.group(1)) <= total and frame_ok(path, fmt):
                    self.done[int(m.group(1))] = 1
        for name in os.listdir(self.segdir) if os.path.isdir(self.segdir) else []:
            if name.endswith(".part"):
                os.remove(os.path.join(self.segdir, name))
        self.n_done = sum(self.done[1:total + 1])
        self.next = 1
        while self.next <= total and self.done[self.next]:
            self.next += 1

    def clear_work(self):
        for d in (self.frames, self.segdir, os.path.join(self.wd, "determinism")):
            shutil.rmtree(d, ignore_errors=True)
        for p in (self.prog_path, self.info_path):
            with contextlib.suppress(FileNotFoundError):
                os.remove(p)

    # ---- capture ----
    async def open_page(self, br: Browser) -> dict:
        info = await br.open_story(self.prog["url"], self.a.load_timeout)
        if self.prog.get("fingerprint") and fingerprint(info) != self.prog["fingerprint"]:
            raise FatalError("the story changed between page loads (exportInfo differs: new data or a new build); "
                             "start again without --resume")
        return info

    @staticmethod
    async def psnr(x: bytes, y: bytes, fmt: str) -> float:
        """PSNR (dB) between two encoded frames; inf when the bytes are equal."""
        if x == y:
            return math.inf
        with tempfile.TemporaryDirectory(prefix="tutor-psnr-") as td:
            pa, pb = os.path.join(td, f"a.{EXT[fmt]}"), os.path.join(td, f"b.{EXT[fmt]}")
            for path, data in ((pa, x), (pb, y)):
                with open(path, "wb") as f:
                    f.write(data)
            _rc, _o, err = await run([ffmpeg(), "-hide_banner", "-nostdin", "-i", pa, "-i", pb,
                                      "-lavfi", "psnr", "-f", "null", "-"])
        m = re.search(r"average:(\S+)", err)
        if not m:
            return 0.0
        return math.inf if m.group(1) == "inf" else float(m.group(1))

    async def determinism(self, br: Browser) -> dict:
        """Same t must give the same pixels: after a wait (nothing moves on the wall clock) and after a detour."""
        fmt, q, fps, total = self.prog["format"], self.prog["quality"], self.prog["fps"], self.prog["total"]
        t = max(0, min(total - 1, int(total * 0.37))) / fps
        await br.seek(0)
        z0 = await br.shot(fmt, q)
        await br.seek(t)
        a = await br.shot(fmt, q)
        await asyncio.sleep(0.6)
        b = await br.shot(fmt, q)               # same t, later wall clock: anything moving on its own shows here
        await br.seek(0)
        z1 = await br.shot(fmt, q)              # back to 0 after visiting t: state that is not undone shows here
        await br.seek(t)
        c = await br.shot(fmt, q)               # t again after a detour: history-dependent drawing shows here
        p = {"wall": await self.psnr(a, b, fmt), "reseek": await self.psnr(a, c, fmt), "back": await self.psnr(z0, z1, fmt)}
        res = {"t": round(t, 3), "wall_clock_stable": p["wall"] >= PSNR_SAME, "reseek_stable": p["reseek"] >= PSNR_SAME,
               "back_seek_stable": p["back"] >= PSNR_SAME,
               **{f"psnr_{k}": round(min(v, 999.0), 1) for k, v in p.items()}}
        pairs = {"wall": (a, b), "reseek": (a, c), "back": (z0, z1)}
        for key, (x, y) in pairs.items():
            if p[key] < PSNR_SAME:
                os.makedirs(os.path.join(self.wd, "determinism"), exist_ok=True)
                for tag, data in ((f"{key}_first", x), (f"{key}_second", y)):
                    with open(os.path.join(self.wd, "determinism", f"{tag}.{EXT[fmt]}"), "wb") as f:
                        f.write(data)
        return res

    @staticmethod
    def describe(res: dict) -> str:
        def one(name, ok_key, db_key, bad):
            return f"{name} {'stable' if res[ok_key] else bad} ({fmt_db(res[db_key])})"
        return ", ".join((one("wall clock", "wall_clock_stable", "psnr_wall", "MOVES"),
                          one("re-seek", "reseek_stable", "psnr_reseek", "DIFFERS"),
                          one("backward seek", "back_seek_stable", "psnr_back", "NOT RESTORED")))

    async def capture_chunk(self, br: Browser, a: int, b: int):
        fmt, q, fps = self.prog["format"], self.prog["quality"], self.prog["fps"]
        W, H = self.prog["size"]
        for n in range(a, b + 1):
            if self.done[n]:
                continue
            await br.seek((n - 1) / fps, timeout=self.a.frame_timeout)
            data = await br.shot(fmt, q, timeout=self.a.frame_timeout)
            if not self.size_checked:
                got = image_size(data)
                if got != (W, H):
                    raise FatalError(f"frame is {got}, expected {W}x{H} (device scale factor must be 1)")
                self.size_checked = True
            path = self.frame_path(n)
            with open(path + ".tmp", "wb") as f:
                f.write(data)
            os.replace(path + ".tmp", path)
            self.mark(n, len(data))
            if self.a.keep_frames and self.run_frames == CHECKPOINT_EVERY:
                self.check_keep_budget()

    def check_keep_budget(self):
        avg = self.run_bytes / max(1, self.run_frames)
        projected = avg * self.prog["total"] * 1.1
        if projected > self.budget:
            raise FatalError(f"--keep-frames would need ~{projected / 1e9:.1f} GB in work/ "
                             f"(budget {self.budget / 1e9:.1f} GB): drop --keep-frames or raise --max-work-gb")

    async def budget_gate(self):
        """Before a new chunk: wait for pending encodes to free frames if work/ would pass the budget."""
        while True:
            avg = self.run_bytes / self.run_frames if self.run_frames else (400e3 if self.prog["format"] == "jpeg" else 3e6)
            need = avg * self.prog["chunk"] * 1.15
            used = dir_bytes(self.wd)
            if used + need <= self.budget or self.a.keep_frames:
                return
            if self.pending_encodes == 0:
                raise FatalError(f"work/{self.rid} holds {used / 1e9:.2f} GB and the next chunk needs "
                                 f"~{need / 1e9:.2f} GB more (budget {self.budget / 1e9:.1f} GB)")
            self.enc_event.clear()
            await self.enc_event.wait()

    async def worker(self, k: int):
        br = self.primary if k == 0 else None
        try:
            while self.chunk_q:
                key, a, b = self.chunk_q.pop(0)
                await self.budget_gate()
                for attempt in range(4):
                    try:
                        if br is None:
                            br = await Browser(f"tutor-render-{self.rid}-w{k + 1}", self.prog["size"],
                                               self.prog["scheme"], self.prog.get("freeze_css", False)).start()
                            self.browsers.append(br)
                            if k == 0:
                                self.primary = br
                            await self.open_page(br)
                        await self.capture_chunk(br, a, b)
                        break
                    except FatalError:
                        raise
                    except (TimeoutError, ConnectionError, RuntimeError, OSError) as e:
                        if attempt == 3:
                            raise RuntimeError(f"worker {k + 1}: frames {a}-{b} failed 4 times; last error: {e}") from e
                        log(f"worker {k + 1}: {e} — restarting Chrome (retry {attempt + 1}/3)")
                        with contextlib.suppress(Exception):
                            await br.stop()
                        br = None
                self.pending_encodes += 1
                await self.enc_q.put((key, a, b))
        finally:
            if k and br is not None:
                await br.stop()

    async def encoder(self):
        fmt, fps = self.prog["format"], self.prog["fps"]
        # Chrome's JPEG is JFIF (BT.601 matrix, full range); video wants BT.709 limited. zscale does it exactly
        # (measured 50 dB vs the source, no colour bias) and 3x faster than accurate swscale.
        vf = ("zscale=matrixin=470bg:rangein=full:matrix=709:range=limited" if fmt == "jpeg"
              else "zscale=matrix=709:range=limited") + ",format=yuv420p"
        if self.prog.get("draft"):     # VideoToolbox: ~10x faster, for review renders only
            video = ["-c:v", "h264_videotoolbox", "-b:v", "12M", "-profile:v", "high", "-pix_fmt", "yuv420p"]
        else:
            video = ["-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p"]
        while True:
            item = await self.enc_q.get()
            if item is None:
                return
            key, a, b = item
            seg, part = self.seg_path(key), f"{self.seg_path(key)}.{os.getpid()}.part"
            t0 = time.monotonic()
            rc, _o, err = await run(["nice", "-n", "10", ffmpeg(), "-hide_banner", "-nostdin", "-v", "error", "-y",
                                     "-framerate", str(fps), "-start_number", str(a),
                                     "-i", os.path.join(self.frames, f"f%06d.{EXT[fmt]}"),
                                     "-frames:v", str(b - a + 1), "-vf", vf, *video,
                                     "-r", str(fps), "-g", str(2 * fps), "-colorspace", "bt709",
                                     "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv",
                                     "-an", "-f", "mp4", part])
            if rc != 0:
                raise RuntimeError(f"segment {key} (frames {a}-{b}) failed to encode: {err.strip()[-800:]}")
            frames, _secs = await stream_stats(part)
            if frames != b - a + 1:
                raise RuntimeError(f"segment {key} has {frames} frames, expected {b - a + 1}")
            os.replace(part, seg)
            self.save(segments_done=sorted(set(self.prog["segments_done"]) | {key}))
            if not self.a.keep_frames:
                for n in range(a, b + 1):
                    with contextlib.suppress(FileNotFoundError):
                        os.remove(self.frame_path(n))
            self.pending_encodes -= 1
            self.enc_event.set()
            log(f"segment {key}/{len(self.chunks())} encoded: frames {a}-{b}, "
                f"{os.path.getsize(seg) / 1e6:.1f} MB in {hms(time.monotonic() - t0)}")

    # ---- narration ----
    async def say(self, text: str, voice: str, rate, path: str) -> float:
        with open(path[:-5] + ".txt", "w", encoding="utf8") as f:
            f.write(text)
        cmd = ["say", "-v", voice, "-o", path, "--data-format=BEF32@22050", "-f", path[:-5] + ".txt"]
        if rate:
            cmd += ["-r", str(rate)]
        rc, _o, err = await run(cmd, timeout=180)
        if rc != 0 or not os.path.exists(path):
            raise RuntimeError(f"say failed for {os.path.basename(path)}: {err.strip()[:300]}")
        rc, out, _e = await run(["afinfo", path], timeout=30)
        m = re.search(r"estimated duration:\s*([\d.]+)", out)
        if not m:
            raise RuntimeError(f"afinfo could not time {path}")
        return float(m.group(1))

    async def narration(self, info: dict, voice: str):
        duration = float(info["duration"])
        caps = sorted((c for c in info["captions"] if str(c.get("text", "")).strip()), key=lambda c: float(c["t0"]))
        fp = fingerprint({"caps": caps, "voice": voice, "duration": duration, "v": NARRATION_VERSION})
        meta_path = os.path.join(self.wd, "narration.json")
        meta = read_json(meta_path, {}) or {}
        if meta.get("fingerprint") == fp and os.path.exists(self.narr_path):
            log("narration: reusing narration.m4a (captions and voice unchanged)")
            return
        os.makedirs(self.audio, exist_ok=True)
        entries = []
        for i, c in enumerate(caps):
            text = speech_text(c["text"])
            if not text:
                continue
            t0 = max(0.0, float(c["t0"]))
            nxt = float(caps[i + 1]["t0"]) if i + 1 < len(caps) else duration
            avail = max(0.4, min(nxt, duration) - t0 - SPEECH_GAP)
            path = os.path.join(self.audio, f"cap_{i + 1:03d}.aiff")
            d = await self.say(text, voice, None, path)
            rate, tempo = None, 1.0
            if d > avail:                     # too long for its slot: speak faster, then squeeze, then report
                d200 = await self.say(text, voice, 200, path)
                rate = min(MAX_RATE, max(200, math.ceil(200 * d200 / avail * 1.03)))
                d = d200 if rate == 200 else await self.say(text, voice, rate, path)
                if d > avail:
                    tempo = min(MAX_TEMPO, d / avail)
            eff = d / tempo
            entries.append({"n": i + 1, "t0": round(t0, 3), "t1": float(c["t1"]), "slot": round(avail, 3),
                            "speech": round(d, 3), "rate": rate, "tempo": round(tempo, 4), "spoken": round(eff, 3),
                            "overlap": round(max(0.0, eff - avail), 3), "text": text, "file": path})
        squeezed = [e for e in entries if e["rate"] or e["tempo"] > 1]
        over = [e for e in entries if e["overlap"] > 0.05]
        for e in squeezed:
            log(f"narration: caption {e['n']} needs {e['speech']:.1f}s in a {e['slot']:.1f}s slot -> "
                f"rate {e['rate'] or 'default'} wpm, tempo {e['tempo']}" + (f", still {e['overlap']}s over" if e["overlap"] > 0.05 else ""))
        await self.mix(entries, duration)
        write_json(meta_path, {"fingerprint": fp, "voice": voice, "duration": duration, "captions": len(entries),
                               "squeezed": len(squeezed), "overlapping": len(over), "loudness": LOUDNESS,
                               "entries": entries})
        log(f"narration: {len(entries)} clips, voice {voice}, {len(squeezed)} sped up, {len(over)} overlapping "
            f"-> {os.path.basename(self.narr_path)}")

    async def mix(self, entries, duration: float):
        def graph(tail):
            parts, labels = [], []
            for j, e in enumerate(entries, start=1):
                chain = f"[{j}:a]aresample=48000" + (f",atempo={e['tempo']:.4f}" if e["tempo"] > 1.0005 else "")
                parts.append(chain + f",adelay={int(round(e['t0'] * 48000))}S:all=1[a{j}]")
                labels.append(f"[a{j}]")
            head = (f"[0:a]{''.join(labels)}amix=inputs={len(entries) + 1}:duration=first:dropout_transition=0:"
                    f"normalize=0," if entries else "[0:a]")
            return ";".join(parts + [f"{head}{tail}[out]"])

        inputs = ["-f", "lavfi", "-t", f"{duration:.3f}", "-i", "anullsrc=r=48000:cl=mono"]
        for e in entries:
            inputs += ["-i", e["file"]]
        ff = ffmpeg()
        norm = "anull"
        if entries:   # pass 1 measures loudness, pass 2 applies it linearly (no pumping)
            rc, _o, err = await run([ff, "-hide_banner", "-nostdin", "-y", *inputs, "-filter_complex",
                                     graph(f"loudnorm={LOUDNESS}:print_format=json"), "-map", "[out]", "-f", "null", "-"])
            m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", err, re.S)
            if rc == 0 and m:
                meas = json.loads(m.group(0))
                if float(meas["input_i"]) > -60:
                    norm = (f"loudnorm={LOUDNESS}:measured_I={meas['input_i']}:measured_TP={meas['input_tp']}:"
                            f"measured_LRA={meas['input_lra']}:measured_thresh={meas['input_thresh']}:"
                            f"offset={meas['target_offset']}:linear=true")
        codec = ["-c:a", "aac_at" if has_encoder("aac_at") else "aac", "-b:a", "160k"]
        part = self.narr_path + ".part"
        rc, _o, err = await run([ff, "-hide_banner", "-nostdin", "-v", "error", "-y", *inputs, "-filter_complex",
                                 graph(f"{norm},aresample=48000,atrim=0:{duration:.3f}"), "-map", "[out]",
                                 "-ac", "2", *codec, "-f", "mp4", part])
        if rc != 0:
            raise RuntimeError(f"narration mix failed: {err.strip()[-800:]}")
        os.replace(part, self.narr_path)

    # ---- mux ----
    async def mux(self, info: dict, with_audio: bool) -> dict:
        keys = [k for k, _a, _b in self.chunks()]
        lst = os.path.join(self.segdir, "list.txt")
        write_text(lst, "".join(f"file 's{k:04d}.mp4'\n" for k in keys))
        os.makedirs(OUT_DIR, exist_ok=True)
        part = self.out_mp4 + ".part"
        cmd = [ffmpeg(), "-hide_banner", "-nostdin", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst]
        if with_audio:
            cmd += ["-i", self.narr_path]
        cmd += ["-map", "0:v:0"] + (["-map", "1:a:0", "-metadata:s:a:0", "language=eng"] if with_audio else [])
        cmd += ["-c", "copy", "-metadata", f"title={info.get('title') or self.rid}", "-movflags", "+faststart",
                "-f", "mp4", part]
        rc, _o, err = await run(cmd)
        if rc != 0:
            raise RuntimeError(f"mux failed: {err.strip()[-800:]}")
        total, fps = self.prog["total"], self.prog["fps"]
        frames, _ = await stream_stats(part, "v")
        if frames != total:
            raise RuntimeError(f"muxed video has {frames} frames, expected {total}")
        _f, a_secs = await stream_stats(part, "a") if with_audio else (0, 0.0)
        os.replace(part, self.out_mp4)
        write_text(self.out_srt, srt_text(info["captions"], float(info["duration"])))
        meta = container_info(self.out_mp4)
        return {"output": self.out_mp4, "srt": self.out_srt, "bytes": os.path.getsize(self.out_mp4),
                "duration": round(meta["duration"], 3), "frames": frames, "video_secs": round(frames / fps, 3),
                "audio_secs": round(a_secs, 3), "streams": meta["streams"]}

    # ---- the run ----
    async def run(self) -> int:
        a = self.a
        os.makedirs(self.wd, exist_ok=True)
        lock = take_lock(self.wd)
        sweep_orphans()
        server = start_stub_server() if a.stub else None
        t_run = time.monotonic()
        self.budget = a.max_work_gb * 1e9
        try:
            old = read_json(self.prog_path) if a.resume else None
            if old and old.get("id") != self.rid:
                old = None
            if old and old.get("phase") == "done" and os.path.exists(self.out_mp4):
                log(f"already rendered: {self.out_mp4} (start without --resume to render again)")
                return 0
            if a.resume and not old:
                log("nothing to resume: starting a fresh render")
            fresh_settings = {
                "fps": a.fps or DEFAULTS["fps"], "size": parse_size(a.size or DEFAULTS["size"]),
                "format": a.format or DEFAULTS["format"], "quality": a.quality or DEFAULTS["quality"],
                "chunk": a.chunk or DEFAULTS["chunk"], "scheme": a.scheme or DEFAULTS["scheme"],
                "voice": None if a.no_voice else resolve_voice(a.voice or DEFAULTS["voice"]),
                "draft": bool(a.draft), "freeze_css": a.freeze_css is not False,
            }
            if old:
                keys = ("fps", "size", "format", "quality", "chunk", "scheme", "voice", "draft", "freeze_css")
                changed = [k for k in keys if getattr(a, k, None) not in (None, False, old.get(k))
                           and not (k == "size" and parse_size(a.size) == tuple(old["size"]))]
                if changed:
                    log(f"--resume keeps the interrupted run's settings; ignoring {', '.join('--' + k for k in changed)}")
                settings = {k: old.get(k) for k in keys}
                settings["size"] = tuple(settings["size"])
                if a.no_voice:
                    settings["voice"] = None
            else:
                settings = fresh_settings
            if old:
                url = old["url"]
            else:
                base = STUB_URL if a.stub else a.base
                frag = a.hash if a.hash is not None else ("" if a.stub else catalog_hash(self.rid))
                skin = None if a.stub or a.skin == "none" else a.skin
                if skin is None and not a.stub and a.skin != "none":
                    probe = await Browser(f"tutor-render-{self.rid}-w0", settings["size"], settings["scheme"]).start()
                    self.browsers.append(probe)
                    skin = await probe.skin(base)
                    await probe.stop()
                    self.browsers.remove(probe)
                    log(f"skin pinned for this render and any resume: {skin}")
                url = story_url(base, self.rid, frag, skin, parse_params(a.param))

            # all segments already encoded (resume after a failed mux): no page load needed
            stored = read_json(self.info_path) if old else None
            primary, info = None, None
            n_seg = math.ceil(old["total"] / old["chunk"]) if old else 0
            if old and stored and all(k in old.get("segments_done", []) and os.path.exists(self.seg_path(k))
                                      for k in range(1, n_seg + 1)):
                info = stored
            else:
                primary = await Browser(f"tutor-render-{self.rid}-w1", settings["size"], settings["scheme"],
                                        settings["freeze_css"]).start()
                self.browsers.append(primary)
                self.primary = primary
                log(f"loading {url}")
                t_load = time.monotonic()
                info = await primary.open_story(url, a.load_timeout)
                log(f"story ready in {time.monotonic() - t_load:.1f}s: duration {info.get('duration')}s, "
                    f"{len(info.get('captions') or [])} captions")
            for w in validate_info(info, self.rid, settings["size"]):
                log(f"contract warning: {w}")
            fp = fingerprint(info)
            total = max(1, math.ceil(float(info["duration"]) * settings["fps"] - 1e-6))
            if old and (old.get("fingerprint") != fp or old.get("total") != total):
                log("the story changed since the interrupted run (new data or a new build): starting over")
                old = None
            if not old:
                self.clear_work()
                self.prog = {"id": self.rid, "next_frame": 1, "total": total, "started": now_iso(), "updated": None,
                             "phase": "capture", **settings, "size": list(settings["size"]), "url": url,
                             "fingerprint": fp, "segments_done": [], "resumed": 0, "pid": os.getpid()}
                write_json(self.info_path, info)
            else:
                self.prog = old
                self.prog.update(phase="capture", pid=os.getpid(), resumed=old.get("resumed", 0) + 1, error=None)
            os.makedirs(self.frames, exist_ok=True)
            os.makedirs(self.segdir, exist_ok=True)
            self.scan()
            self.save(next_frame=self.next)
            if self.n_done:
                log(f"resuming at frame {self.next} of {total} ({self.n_done} done, "
                    f"{len(self.prog['segments_done'])} segment(s) encoded)")
            if primary and not old and not a.no_probe:
                res = await self.determinism(primary)
                self.save(determinism=res)
                verdict = "OK" if res["wall_clock_stable"] and res["reseek_stable"] else "NOT DETERMINISTIC"
                log(f"determinism at t={res['t']}s: {self.describe(res)} -> {verdict}"
                    + ("" if verdict == "OK" and res["back_seek_stable"] else f" (frames saved in {self.wd}/determinism/)"))
                if not (res["wall_clock_stable"] and res["reseek_stable"]):
                    log("hint: something still moves on the wall clock (canvas/rAF loops, Date.now, timers, or CSS"
                        + (" when --no-freeze-css" if not self.prog.get("freeze_css") else "") + "): drive it from t")
                if not res["back_seek_stable"]:
                    log("note: backward seeks do not restore the page; capture only seeks forward from a fresh load "
                        "(chunks, workers and resume included), so the video is unaffected")
                await self.open_page(primary)      # the probe seeked backwards: capture starts from a fresh load

            # capture + encode + narration, concurrently
            self.chunk_q = [ch for ch in self.chunks() if ch[0] not in self.prog["segments_done"]]
            self.enc_q: asyncio.Queue = asyncio.Queue()
            self.enc_event = asyncio.Event()
            self.pending_encodes = 0
            self.run_frames = self.run_bytes = 0
            self.size_checked = False
            self.t_capture = time.monotonic()
            nworkers = max(1, min(a.workers or 1, len(self.chunk_q))) if self.chunk_q else 0
            if self.chunk_q:
                log(f"capturing {total - self.n_done} frames ({self.prog['format']}, {self.prog['size'][0]}x"
                    f"{self.prog['size'][1]} @ {self.prog['fps']} fps) in {len(self.chunk_q)} chunk(s), "
                    f"{nworkers} worker(s)")
            async with asyncio.TaskGroup() as tg:
                if self.prog["voice"]:
                    tg.create_task(self.narration(info, self.prog["voice"]))
                tg.create_task(self.encoder())
                wtasks = [tg.create_task(self.worker(k)) for k in range(nworkers)]

                async def close_encoder():
                    if wtasks:
                        await asyncio.wait(wtasks)
                    self.t_capture_end = time.monotonic()
                    if all(not t.cancelled() and t.exception() is None for t in wtasks):
                        await self.enc_q.put(None)
                tg.create_task(close_encoder())
            cap_secs = getattr(self, "t_capture_end", time.monotonic()) - self.t_capture
            cap_fps = self.run_frames / cap_secs if self.run_frames else 0.0
            enc_wait = time.monotonic() - getattr(self, "t_capture_end", time.monotonic())
            for br in list(self.browsers):
                await br.stop()
            self.browsers.clear()

            self.save(phase="mux", next_frame=total + 1)
            res = await self.mux(info, bool(self.prog["voice"]))
            if not a.keep_frames:
                shutil.rmtree(self.frames, ignore_errors=True)
                shutil.rmtree(self.segdir, ignore_errors=True)
            wall = time.monotonic() - t_run
            self.save(phase="done", result=res, capture_fps=round(cap_fps, 2) if self.run_frames else self.prog.get("capture_fps"),
                      capture_secs=round(cap_secs, 1), wall_secs=round(wall, 1))
            log(f"DONE {res['output']}: {res['bytes'] / 1e6:.1f} MB, {res['duration']:.2f}s "
                f"({res['frames']} frames; audio {res['audio_secs']:.2f}s); captured {self.run_frames} frames at "
                f"{cap_fps:.1f} fps in {hms(cap_secs)}, then {hms(enc_wait)} finishing encodes; wall {hms(wall)}")
            log(f"captions: {res['srt']}")
            return 0
        except BaseException as e:
            leaves = list(_leaves(e))
            first = next((x for x in leaves if not isinstance(x, asyncio.CancelledError)), leaves[0] if leaves else e)
            interrupted = isinstance(first, (asyncio.CancelledError, KeyboardInterrupt))
            if self.prog:
                self.save(phase="interrupted" if interrupted else "failed",
                          error=None if interrupted else f"{type(first).__name__}: {first}",
                          next_frame=getattr(self, "next", self.prog.get("next_frame", 1)))
            if interrupted:
                log(f"interrupted at frame {self.prog.get('next_frame', '?')}: resume with --resume")
                return 130
            log(f"FAILED: {type(first).__name__}: {first}")
            if self.prog:
                log(f"progress kept in {self.prog_path}; fix the cause, then run again with --resume")
            return 2
        finally:
            for br in list(self.browsers):
                with contextlib.suppress(Exception):
                    await br.stop()
            stop_stub_server(server)
            os.close(lock)


def _leaves(e):
    if isinstance(e, BaseExceptionGroup):
        for x in e.exceptions:
            yield from _leaves(x)
    else:
        yield e


def take_lock(wd: str) -> int:
    fd = os.open(os.path.join(wd, ".lock"), os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        other = os.pread(fd, 32, 0).decode(errors="replace").strip() or "?"
        os.close(fd)
        raise FatalError(f"another render of this id is running (pid {other}); see {wd}/progress.json") from None
    os.ftruncate(fd, 0)
    os.pwrite(fd, str(os.getpid()).encode(), 0)
    return fd


def parse_params(items):
    return [tuple((p.split("=", 1) + [""])[:2]) for p in items]


def parse_size(s) -> tuple[int, int]:
    if isinstance(s, (list, tuple)):
        return int(s[0]), int(s[1])
    m = re.fullmatch(r"(\d{2,5})x(\d{2,5})", str(s).strip())
    if not m or int(m.group(1)) % 2 or int(m.group(2)) % 2:
        raise FatalError(f"--size must be WIDTHxHEIGHT with even numbers, got {s!r}")
    return int(m.group(1)), int(m.group(2))


# ---------------------------------------------------------------------------------------------- --check

async def check(a) -> int:
    """Load the page, validate the contract, probe determinism and time the capture loop; writes nothing to out/."""
    size = parse_size(a.size or DEFAULTS["size"])
    fmt, q, fps = a.format or DEFAULTS["format"], a.quality or DEFAULTS["quality"], a.fps or DEFAULTS["fps"]
    server = start_stub_server() if a.stub else None
    base = STUB_URL if a.stub else a.base
    frag = a.hash if a.hash is not None else ("" if a.stub else catalog_hash(a.id))
    skin = None if a.stub or a.skin in (None, "none") else a.skin
    url = story_url(base, a.id, frag, skin, parse_params(a.param))
    br = Browser(f"tutor-check-{a.id}", size, a.scheme or DEFAULTS["scheme"], a.freeze_css is not False)
    try:
        await br.start()
        t = time.monotonic()
        info = await br.open_story(url, a.load_timeout)
        print(f"page      {url}\nready     {time.monotonic() - t:.1f}s   (freeze-css {'on' if br.freeze else 'off'})")
        warns = validate_info(info, a.id, size)
        print(f"contract  OK: id={info.get('id')} duration={info['duration']}s fps_hint={info.get('fps_hint')} "
              f"{info.get('width')}x{info.get('height')} captions={len(info['captions'])}")
        for w in warns:
            print(f"  warning {w}")
        job = Job(a)
        job.prog = {"format": fmt, "quality": q, "fps": fps,
                    "total": max(1, math.ceil(float(info["duration"]) * fps - 1e-6))}
        res = await job.determinism(br)
        print(f"determinism t={res['t']}s: {job.describe(res)}; same frame = PSNR >= {PSNR_SAME:.0f} dB")
        if not (res["wall_clock_stable"] and res["reseek_stable"] and res["back_seek_stable"]):
            print(f"  frames that differ: {job.wd}/determinism/")
        await br.open_story(url, a.load_timeout)    # fresh state for the timing run
        n = min(job.prog["total"], a.bench)
        seek_s = shot_s = 0.0
        nbytes = 0
        t_all = time.monotonic()
        for i in range(n):
            t0 = time.monotonic()
            await br.seek(i / fps)
            t1 = time.monotonic()
            data = await br.shot(fmt, q)
            seek_s += t1 - t0
            shot_s += time.monotonic() - t1
            nbytes += len(data)
        el = time.monotonic() - t_all
        rate = n / el
        print(f"capture   {n} frames {fmt}{f' q{q}' if fmt == 'jpeg' else ''} {size[0]}x{size[1]} in {el:.2f}s -> "
              f"{rate:.1f} fps (seek {1000 * seek_s / n:.0f} ms + shot {1000 * shot_s / n:.0f} ms per frame, "
              f"{nbytes / n / 1e3:.0f} KB/frame)")
        print(f"estimate  whole story: {job.prog['total']} frames -> ~{hms(job.prog['total'] / rate)} of capture")
        return 0
    finally:
        await br.stop()
        stop_stub_server(server)


async def narration_only(a) -> int:
    """Voice timing for story authors: load the page, build narration.m4a + the SRT in work/<id>/, report the fit."""
    size = parse_size(a.size or DEFAULTS["size"])
    server = start_stub_server() if a.stub else None
    base = STUB_URL if a.stub else a.base
    frag = a.hash if a.hash is not None else ("" if a.stub else catalog_hash(a.id))
    br = Browser(f"tutor-check-{a.id}", size, a.scheme or DEFAULTS["scheme"])
    try:
        await br.start()
        info = await br.open_story(story_url(base, a.id, frag, None, parse_params(a.param)), a.load_timeout)
    finally:
        await br.stop()
        stop_stub_server(server)
    validate_info(info, a.id, size)
    job = Job(a)
    os.makedirs(job.wd, exist_ok=True)
    voice = resolve_voice(a.voice or DEFAULTS["voice"])
    with contextlib.suppress(FileNotFoundError):
        os.remove(os.path.join(job.wd, "narration.json"))      # always rebuild: this mode exists to re-time it
    await job.narration(info, voice)
    srt = os.path.join(job.wd, f"{a.id}.srt")
    write_text(srt, srt_text(info["captions"], float(info["duration"])))
    meta = read_json(os.path.join(job.wd, "narration.json"), {})
    print(f"narration {job.narr_path}\nsrt       {srt}\nclips {meta.get('captions')}, voice {voice}: "
          f"{meta.get('squeezed')} sped up to fit, {meta.get('overlapping')} still overlapping the next caption")
    for e in meta.get("entries", []):
        if e["rate"] or e["tempo"] > 1:
            print(f"  caption {e['n']:>2} at {e['t0']:>6.1f}s: speech {e['speech']:.1f}s in a {e['slot']:.1f}s slot "
                  f"(rate {e['rate']} wpm, tempo {e['tempo']}) {e['text'][:70]}")
    return 0


# ---------------------------------------------------------------------------------------------- CLI

EPILOG = f"""\
long renders run detached (owner rule: never babysit a long job turn by turn), from the repo root:
  cd "{REPO}"
  mkdir -p tutorials/render/work/<id> && nohup python3 tutorials/render/render.py <id> --base http://127.0.0.1:8799/ > tutorials/render/work/<id>/render.log 2>&1 &
or let render.py do exactly that:   python3 tutorials/render/render.py <id> --detach
watch it:   cat tutorials/render/work/<id>/progress.json; tail -3 tutorials/render/work/<id>/render.log
resume:     the same command plus --resume (picks up at progress.json next_frame; settings are kept)
output:     tutorials/out/<id>.mp4 + tutorials/out/<id>.srt
try it:     python3 tutorials/render/render.py stub --stub   (serves stub.html on 127.0.0.1:{STUB_PORT} for the run)
check a page against the contract without rendering:   render.py <id> --check
"""


def build_parser():
    p = argparse.ArgumentParser(prog="render.py", description=__doc__.split("\n\n")[0],
                                epilog=EPILOG, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("id", nargs="?", help="story id (kebab-case), e.g. markets; 'stub' with --stub")
    p.add_argument("--base", default=DEFAULT_BASE, help="dashboard URL (default %(default)s)")
    p.add_argument("--fps", type=int, help="frames per second (default 30)")
    p.add_argument("--size", help="viewport WIDTHxHEIGHT at device scale factor 1 (default 1920x1080)")
    p.add_argument("--voice", help="say voice for the narration (default Samantha; 'auto' = best installed)")
    p.add_argument("--resume", action="store_true", help="continue an interrupted render from progress.json")
    p.add_argument("--keep-frames", action="store_true", help="keep frames and segments after the encode")
    p.add_argument("--stub", action="store_true", help=f"render {STUB_URL} (served for the run if needed)")
    p.add_argument("--detach", action="store_true", help="re-launch in the background (nohup-style) and return")
    p.add_argument("--check", action="store_true", help="validate the contract, probe determinism, time capture")
    p.add_argument("--format", choices=("jpeg", "png"), help="frame format (default jpeg)")
    p.add_argument("--quality", type=int, help="JPEG quality (default 92)")
    p.add_argument("--workers", type=int, help="parallel Chrome capture workers, one chunk each (default 1)")
    p.add_argument("--chunk", type=int, help="frames per encoded segment (default 900 = 30 s at 30 fps)")
    p.add_argument("--scheme", choices=("dark", "light", "auto"), help="emulated colour scheme (default dark)")
    p.add_argument("--skin", help="pin a skin id (default: today's skin, pinned for the run; 'none' = do not pin)")
    p.add_argument("--hash", help="URL fragment / tab (default: from tutorials/CATALOG.json)")
    p.add_argument("--param", action="append", default=[], metavar="K=V", help="extra query parameter for the page")
    p.add_argument("--no-voice", action="store_true", help="no narration track")
    p.add_argument("--draft", action="store_true", help="fast review render: VideoToolbox H.264 12 Mb/s, not x264")
    p.add_argument("--freeze-css", action=argparse.BooleanOptionalAction, default=None,
                   help="pin CSS left running on the wall clock to t: no transitions; loops phased by t, one-shots "
                        "finished (default on; --no-freeze-css once the engine drives all motion from t)")
    p.add_argument("--no-probe", action="store_true", help="skip the determinism probe")
    p.add_argument("--max-work-gb", type=float, default=2.0, help="disk budget for work/<id> (default %(default)s)")
    p.add_argument("--load-timeout", type=float, default=180.0, help="seconds to wait for exportReady (default %(default)s)")
    p.add_argument("--frame-timeout", type=float, default=60.0, help="seconds per seek or screenshot (default %(default)s)")
    p.add_argument("--bench", type=int, default=90, help="--check: frames to time (default %(default)s)")
    p.add_argument("--narration-only", action="store_true",
                   help="voice timing: build work/<id>/narration.m4a + SRT from the page's captions, report the fit")
    p.add_argument("--list-voices", action="store_true", help="list installed English voices and exit")
    return p


def detach(a) -> int:
    wd = os.path.join(WORK_ROOT, a.id)
    os.makedirs(wd, exist_ok=True)
    log_path = os.path.join(wd, "render.log")
    argv = [x for x in sys.argv[1:] if x != "--detach"]
    with open(log_path, "ab" if a.resume else "wb") as lf:
        proc = subprocess.Popen([sys.executable, "-u", os.path.abspath(__file__), *argv], cwd=REPO,
                                stdin=subprocess.DEVNULL, stdout=lf, stderr=subprocess.STDOUT, start_new_session=True)
    print(f"detached: pid {proc.pid}\n  log       {log_path}\n  progress  {os.path.join(wd, 'progress.json')}\n"
          f"  output    {os.path.join(OUT_DIR, a.id + '.mp4')}")
    return 0


async def amain(a) -> int:
    loop = asyncio.get_running_loop()
    task = asyncio.current_task()
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):
        with contextlib.suppress(NotImplementedError, RuntimeError):
            loop.add_signal_handler(sig, task.cancel)
    if a.check:
        return await check(a)
    if a.narration_only:
        return await narration_only(a)
    return await Job(a).run()


def main(argv=None) -> int:
    a = build_parser().parse_args(argv)
    if a.list_voices:
        auto = resolve_voice("auto")
        for name, loc in installed_voices():
            if loc.startswith("en"):
                print(f"{name:28s} {loc}{'   <- auto' if name == auto else ''}"
                      f"{'   (ranked)' if name in VOICE_RANK else ''}")
        return 0
    if not a.id:
        build_parser().print_help()
        return 1
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", a.id):
        print(f"story id must be kebab-case (a-z, 0-9, -), got {a.id!r}", file=sys.stderr)
        return 1
    if a.detach:
        return detach(a)
    if not (a.check or a.narration_only) and not sys.stdin.isatty():
        with contextlib.suppress(OSError):   # already a session leader -> fine
            os.setsid()                       # a kill of the launcher's process group must not end a long render
    try:
        return asyncio.run(amain(a))
    except FatalError as e:
        log(f"FAILED: {e}")
        return 2
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
