"""notify.py — phone push notifications over ntfy (owner's choice, 2026-09-25).

WHY. Until now every alert on this platform was a macOS banner, so a stopped
IB Gateway (down 09-15 → 09-25), an expired Cloudflare login or a blocked
publish went unnoticed for days. This module is the one way anything in the
platform reaches the owner's phone.

USAGE
  python3 -m cockpit.notify test
  python3 -m cockpit.notify send --title "…" --msg "…" [--priority high]
                                 [--tags warning,chart] [--key K --dedupe 360]
                                 [--critical]
  from cockpit.notify import send; send("title", "message", key="gateway-down")

RULES (each one is load-bearing — read before changing)
1. Never raises. A failed push must never break a pipeline run; send() returns
   True/False and logs the attempt to logs/notify.log.
2. NOTIFY=off (env) turns sending off — the message is printed instead.
3. Quiet hours 00:30–07:00 Asia/Singapore: non-critical pushes go out at
   priority "low", which the ntfy app delivers silently. critical=True (Gateway
   down during the US session, a failed publish) always rings.
4. Dedupe: a push with the same `key` inside `dedupe` minutes is skipped
   (state/notify_state.json, git-ignored).
5. Privacy: ntfy.sh topics are readable by anyone who knows the name. The topic
   is random (32 chars, in .env), local paths are scrubbed here, and callers
   must never pass positions or paper-book tickers (alerts.py filters them).
6. UTF-8 safe: publishes with ntfy's JSON API, so titles may carry emoji.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import ssl
import sys
import urllib.error
import urllib.request
from datetime import datetime, time as dtime, timedelta, timezone
from pathlib import Path

try:  # python.org builds ship without system CAs — the platform's certifi fix
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except Exception:  # pragma: no cover - fallback when certifi is absent
    _SSL = ssl.create_default_context()

try:
    from zoneinfo import ZoneInfo
    SGT = ZoneInfo("Asia/Singapore")
except Exception:  # pragma: no cover
    SGT = timezone(timedelta(hours=8))

from cockpit.settings import LOGS_DIR, STATE_DIR, load_env

STATE_FILE = STATE_DIR / "notify_state.json"
LOG_FILE = LOGS_DIR / "notify.log"
QUIET_START, QUIET_END = dtime(0, 30), dtime(7, 0)
PRIORITIES = {"min": 1, "low": 2, "default": 3, "high": 4, "max": 5, "urgent": 5}
_PATH_RE = re.compile(r"/(?:Users|home|private)/[^\s'\"]+")


def _now() -> datetime:
    return datetime.now(SGT)


def in_quiet_hours(now: datetime | None = None) -> bool:
    t = (now or _now()).astimezone(SGT).time()
    return QUIET_START <= t < QUIET_END


def scrub(text: str) -> str:
    """Replace absolute local paths with their last component."""
    return _PATH_RE.sub(lambda m: "…/" + m.group(0).rstrip("/").rsplit("/", 1)[-1], text or "")


def _load_state() -> dict:
    try:
        return json.loads(STATE_FILE.read_text())
    except Exception:
        return {}


def _save_state(state: dict) -> None:
    try:
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        tmp = STATE_FILE.with_suffix(".tmp")
        tmp.write_text(json.dumps(state, indent=1, sort_keys=True))
        tmp.replace(STATE_FILE)
    except Exception as e:  # pragma: no cover
        print(f"notify: could not save state: {e}", file=sys.stderr)


def _log(entry: dict) -> None:
    try:
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        with LOG_FILE.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:  # pragma: no cover
        pass


def build_payload(topic: str, title: str, message: str, priority: str = "default",
                  tags=(), critical: bool = False, now: datetime | None = None) -> dict:
    """The JSON body ntfy expects. Pure function — unit-tested without network."""
    prio = PRIORITIES.get(str(priority).lower(), 3)
    if not critical and in_quiet_hours(now):
        prio = min(prio, PRIORITIES["low"])
    if critical:
        prio = max(prio, PRIORITIES["high"])
    body = {"topic": topic, "title": scrub(title)[:250], "message": scrub(message)[:3500] or "(no detail)",
            "priority": prio}
    tag_list = [t.strip() for t in (tags.split(",") if isinstance(tags, str) else tags) if t and t.strip()]
    if tag_list:
        body["tags"] = tag_list[:5]
    return body


def send(title: str, message: str = "", priority: str = "default", tags=(), key: str | None = None,
         dedupe: int | None = None, critical: bool = False) -> bool:
    """Push one notification. Returns True when ntfy accepted it."""
    load_env()
    stamp = _now().isoformat(timespec="seconds")
    entry = {"ts": stamp, "key": key, "title": scrub(title)[:120], "priority": priority, "critical": critical}

    if os.environ.get("NOTIFY", "").lower() in ("off", "0", "false", "no"):
        print(f"notify (NOTIFY=off): {title} — {message}")
        _log({**entry, "result": "disabled"})
        return False

    state = _load_state()
    if key and dedupe:
        last = state.get(key)
        if last:
            try:
                if _now() - datetime.fromisoformat(last) < timedelta(minutes=dedupe):
                    _log({**entry, "result": "deduped"})
                    return False
            except ValueError:
                pass

    topic = os.environ.get("NTFY_TOPIC", "").strip()
    server = os.environ.get("NTFY_SERVER", "https://ntfy.sh").rstrip("/")
    if not topic:
        print("notify: NTFY_TOPIC is not set in .env — nothing sent", file=sys.stderr)
        _log({**entry, "result": "no-topic"})
        return False

    body = build_payload(topic, title, message, priority, tags, critical)
    req = urllib.request.Request(server + "/", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10, context=_SSL) as resp:
            ok = 200 <= resp.status < 300
            _log({**entry, "result": "sent" if ok else f"http-{resp.status}"})
    except (urllib.error.URLError, OSError, ValueError) as e:
        print(f"notify: push failed: {e}", file=sys.stderr)
        _log({**entry, "result": f"error: {type(e).__name__}"})
        return False

    if ok and key:
        state[key] = stamp
        _save_state(state)
    return ok


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cockpit notify", description="Push a phone notification over ntfy.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("test", help="send a test push")
    s = sub.add_parser("send", help="send a push")
    s.add_argument("--title", required=True)
    s.add_argument("--msg", default="")
    s.add_argument("--priority", default="default", choices=sorted(PRIORITIES))
    s.add_argument("--tags", default="")
    s.add_argument("--key", default=None)
    s.add_argument("--dedupe", type=int, default=None, help="minutes")
    s.add_argument("--critical", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "test":
        ok = send("Cockpit alerts connected ✅",
                  "Test push from markets.digantdc.com's backend. Failures in the nightly runs, "
                  "the IB Gateway and publishing will now reach this phone.",
                  tags="white_check_mark", critical=True)
    else:
        ok = send(a.title, a.msg, a.priority, a.tags, a.key, a.dedupe, a.critical)
    print("sent" if ok else "not sent")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
