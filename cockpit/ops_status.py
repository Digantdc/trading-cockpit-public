"""ops_status.py — `cockpit status` / `brief` / `logs`: one call instead of the
~1,900 log-tail / ps-lsof / IBKR-port-probe / launchctl calls a token audit
found Claude sessions spending on "is it running" questions (2026-09-25).

Strictly read-only:
  * launchctl list, lsof -nP -iTCP:4001 -sTCP:LISTEN, and file reads only.
  * Never starts/stops a job or the Gateway; never speaks the IBKR API (the
    port check is a kernel socket-table read via lsof, not a connection).
  * Never prints an .env VALUE — only which keys exist (see settings.load_env).
  * Every JSON/text read is size-capped (MAX_READ_BYTES) and summarised in
    Python; nothing under web/data/ is ever dumped raw.

Layout: pure helpers first (unit-testable with no filesystem/subprocess —
see tests/test_cockpit_status.py), then thin I/O wrappers, then the three
`*_main(argv) -> int` entry points cli.py will wire up under M2.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import plistlib
import re
import ssl
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:  # python.org builds ship without system CAs — same fix as cockpit/notify.py
    import certifi
    _SSL_CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:  # pragma: no cover - fallback when certifi is absent
    _SSL_CTX = ssl.create_default_context()

try:
    from zoneinfo import ZoneInfo
    SGT = ZoneInfo("Asia/Singapore")
except Exception:  # pragma: no cover - zoneinfo ships with 3.9+, kept defensive
    SGT = timezone(timedelta(hours=8))

from cockpit.settings import ROOT, STATE_DIR, LOGS_DIR, DATA_DIR, WEB_DATA_DIR, load_env

LAUNCH_AGENTS = Path.home() / "Library" / "LaunchAgents"
SIBLINGS = ROOT.parent  # "Trading View" — where the other repos this owns live
MAX_READ_BYTES = 300_000
GATEWAY_PORT = 4001

# --------------------------------------------------------------------------
# Scheduled-group registry. `plist` drives next-fire + last-exit-status via
# launchctl; `logs` is an ordered list of paths/globs, newest match wins.
# `kind` == "run_status" means the authoritative source is run_status.json,
# not the log tail (close/nightly write a structured record; the others do
# not own one — see pipeline/run_status.py's KINDS comment).
# --------------------------------------------------------------------------
GROUPS = {
    "close": {
        "kind": "run_status",
        "status_file": WEB_DATA_DIR / "run_status.json",
        "plist": "com.digant.sp500dashboard.close",
        "logs": [str(DATA_DIR / "cron_close.log")],
    },
    "options": {
        "kind": "log",
        "plist": "com.digant.sp500dashboard.options",
        "logs": [str(DATA_DIR / "cron_options.log")],
    },
    "gap": {
        "kind": "log",
        "plist": "com.digant.sp500dashboard.gap",
        "logs": [str(DATA_DIR / "cron_gap.log")],
    },
    "optionswatch": {
        "kind": "log",
        "daemon": True,  # condition-triggered (RunAtLoad+KeepAlive) — no StartCalendarInterval
        "plist": "com.digant.sp500dashboard.optionswatch",
        "logs": [str(LOGS_DIR / "options_watchdog.log"), str(LOGS_DIR / "options_watchdog.err")],
    },
    "bonds": {
        "kind": "log",
        "plist": "com.digant.bondsdashboard.daily",
        "logs": [str(SIBLINGS / "bonds-dashboard" / "logs" / "launchd_daily.log")],
    },
    "models": {
        "kind": "models",
        "subjobs": [
            ("m022d", "com.digant.m022.daily", str(SIBLINGS / "swing-excess-ranker" / "state" / "daily.log")),
            ("m022g", "com.digant.m022.global", str(SIBLINGS / "swing-excess-ranker" / "state" / "global_daily.log")),
            # swo (com.digant.swingodds.daily, M-021) retired 2026-10-26 by owner decision D-007: job booted
            # out, plist kept in ~/Library/LaunchAgents/retired/, so status no longer expects it
        ],
        "logs": [
            str(SIBLINGS / "swing-excess-ranker" / "state" / "daily.log"),
            str(SIBLINGS / "swing-excess-ranker" / "state" / "global_daily.log"),
        ],
    },
    "backup": {
        "kind": "log",
        "plist": "com.digant.backup.weekly",
        "logs": [str(SIBLINGS / "markets-platform-rebuild-kit" / "logs" / "backup_*.log"),
                 str(SIBLINGS / "markets-platform-rebuild-kit" / "logs" / "launchd.log")],
    },
    # Nation tracker weekly refresh (Sat 10:30, installed 2026-10-06): judged from the
    # status file run_refresh.sh writes, not its log (see _group_nation)
    "nation": {
        "kind": "nation",
        "plist": "com.digant.sgnationtracker.refresh",
        "status_file": SIBLINGS / "sg-nation-tracker" / "logs" / "refresh_last.json",
        "logs": [str(SIBLINGS / "sg-nation-tracker" / "logs" / "launchd_refresh.log")],
    },
}
GROUP_ORDER = ["close", "options", "gap", "optionswatch", "bonds", "nation", "models", "backup"]

SEV_RANK = {"green": 0, "amber": 1, "red": 2}


def _bump(cur, new):
    return new if SEV_RANK.get(new, 1) > SEV_RANK.get(cur, 0) else cur


# ==========================================================================
# Pure helpers — no filesystem, no subprocess. Unit-tested directly.
# ==========================================================================

def next_fire(intervals, now):
    """Next datetime (> now, same tzinfo as now) a launchd StartCalendarInterval
    fires. `intervals` is whatever plistlib hands back for that key: a single
    dict or a list of dicts, each with optional Weekday/Hour/Minute. A missing
    Weekday means "every day"; launchd accepts 0 OR 7 for Sunday (normalised to
    ISO 7 here). Day/Month keys are not used by any job on this platform and
    are ignored. Returns None if there is nothing to schedule from.
    """
    if not intervals:
        return None
    if isinstance(intervals, dict):
        intervals = [intervals]
    best = None
    for day_offset in range(0, 8):  # today .. +7d guarantees one full week
        day = now + timedelta(days=day_offset)
        for iv in intervals:
            wd = iv.get("Weekday")
            if wd is not None:
                norm = 7 if int(wd) == 0 else int(wd)
                if day.isoweekday() != norm:
                    continue
            hour = int(iv.get("Hour", 0))
            minute = int(iv.get("Minute", 0))
            cand = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if cand > now and (best is None or cand < best):
                best = cand
    return best


def summarize_qa(report):
    """{summary + top 3 RED checks} from an already-parsed qa_report.json dict."""
    summary = (report or {}).get("summary") or {}
    checks = (report or {}).get("checks") or []
    top_red = []
    for c in checks:
        if c.get("severity") == "RED":
            top_red.append({"id": c.get("id"), "dataset": c.get("dataset")})
        if len(top_red) >= 3:
            break
    return {
        "red": summary.get("red", 0),
        "amber": summary.get("amber", 0),
        "ok": summary.get("ok", 0),
        "checks_run": summary.get("checks_run", len(checks)),
        "top_red": top_red,
        "as_of": (report or {}).get("as_of"),
    }


def count_stale(dates, latest):
    """(stale_count, oldest, newest) from a {dataset: 'YYYY-MM-DD'} map and the
    session `latest` claims as current. A dataset is stale if its date is
    strictly behind `latest` — the same comparison the header badge uses."""
    if not dates:
        return 0, None, None
    values = sorted(dates.values())
    oldest, newest = values[0], values[-1]
    stale = sum(1 for v in dates.values() if latest and v < latest)
    return stale, oldest, newest


ERR_RE = re.compile(r"ERROR|Traceback|CRITICAL|\bWARN\b|\bFAILED\b|\bABORT\b|GATEWAY DOWN", re.I)


def filter_log_lines(lines, errors_only=False, n=40, cap=60):
    """Trim a list of log lines to what `cockpit logs` should print: either
    only the ones that look like a problem, or the last n — capped at `cap`
    (60) either way, so a bad --n never floods the terminal."""
    out = [ln for ln in lines if ERR_RE.search(ln)] if errors_only else list(lines)
    limit = min(max(int(n), 0), cap)
    return out[-limit:] if limit else []


def parse_launchctl_list(text):
    """{label: {'pid': ..., 'status': ...}} from `launchctl list` stdout."""
    out = {}
    for line in (text or "").splitlines():
        parts = line.split("\t")
        if len(parts) != 3:
            continue
        pid, status, label = (p.strip() for p in parts)
        if pid == "PID" and status == "Status":  # header, if present
            continue
        out[label] = {"pid": pid, "status": status}
    return out


SIGNAL_RE = re.compile(
    r"\bABORT\b|GATEWAY DOWN|Traceback|\bERROR\b|\bWARN\b|\bdone\b|"
    r"Deployment complete|exit \d+|^===.*===\s*$", re.I)


RE_IB_NOTICE = re.compile(r"^Error \d+, reqId -?\d+:")
# the line each run of these jobs starts with (see _group_log)
RUN_HEADER = {"options": re.compile(r"=== options run "),
              "backup": re.compile(r"=== \S+ \S+ backup_cron\b")}


def summarize_tail(lines):
    """(severity, short_note) for a generic cron-style log tail (options, gap,
    optionswatch, bonds, backup) — looks for the platform's own vocabulary
    (ABORT/GATEWAY DOWN/Traceback, WARN/ERROR, done/exit 0) rather than
    trying to be a real log parser. The note prefers the last line that
    actually carries one of those signals over the tail's literal last line,
    which for options is often a trailing '}' from a pretty-printed JSON dump."""
    window = [ln.strip() for ln in lines[-60:] if ln.strip()]
    # IBKR's per-request notices ("Error 162, reqId 210: … HMDS query returned no
    # data") are one symbol's miss, not a job failure — the job's own ABORT/WARN/
    # done lines decide. Until 2026-10-06 they made a healthy options run read RED.
    window = [ln for ln in window if not RE_IB_NOTICE.match(ln)]
    text = "\n".join(window)
    signal_lines = [ln for ln in window if SIGNAL_RE.search(ln)]
    last = (signal_lines[-1] if signal_lines else (window[-1] if window else "(no output)"))[:110]
    if re.search(r"\bABORT\b|gateway down|Traceback \(most recent", text, re.I):
        return "red", last
    if re.search(r"\bERROR\b|exit [1-9]", text, re.I):
        return "red", last
    if re.search(r"\bWARN\b", text, re.I):
        return "amber", last
    if re.search(r"\bdone\b|Deployment complete|exit 0\b|✨", text, re.I):
        return "green", last
    return "amber", last or "no recent marker found"


RE_WATCH_VERDICT = re.compile(r"\bgateway (\w+) during \w+")


def summarize_watchdog_tail(lines):
    """The options watchdog logs one line per event, so its state is the LAST
    Gateway verdict, not any verdict in the window: a 22:03 'gateway DOWN' kept
    the group RED after the 03:02 'gateway OK — firing run_options.sh' (2026-10-06)."""
    for ln in reversed([l.strip() for l in lines if l.strip()]):
        m = RE_WATCH_VERDICT.search(ln)
        if m:
            return ("green" if m.group(1).upper() == "OK" else "red"), ln[:110]
    return summarize_tail(lines)


RE_MONITOR = re.compile(r"monitor(?: global)?[^\n]*?:\s*(GREEN|AMBER|RED)\b", re.I)
RE_END_RC = re.compile(r"end rc=(-?\d+)")


def summarize_model_tail(lines):
    """(severity, short_note) for an M-022 / swing-odds daily.log tail, which
    prints its own `monitor ...: GREEN|AMBER|RED` verdict and `end rc=N`."""
    text = "\n".join(lines)
    mon = list(RE_MONITOR.finditer(text))
    rc = list(RE_END_RC.finditer(text))
    verdict = mon[-1].group(1).upper() if mon else None
    rcval = rc[-1].group(1) if rc else None
    sev = {"GREEN": "green", "AMBER": "amber", "RED": "red"}.get(verdict, "amber")
    if rcval not in (None, "0"):
        sev = "red"
    return sev, f"{verdict or '?'} rc={rcval if rcval is not None else '?'}"


def wrangler_expiry_from_text(text):
    """The ONE field we're allowed to read from wrangler's config — never the
    tokens that sit next to it in that file."""
    m = re.search(r'expiration_time\s*=\s*"([^"]+)"', text or "")
    return m.group(1) if m else None


def parse_platform_state(text):
    """Milestones not DONE + unchecked owner steps + the Next action section
    from PLATFORM_BACKEND_STATE.md's own markdown (table + checklist)."""
    milestones = []
    for line in (text or "").splitlines():
        m = re.match(r"\|\s*(M\d+[^|]*)\|\s*([^|]+)\|", line)
        if not m:
            continue
        mid, status = m.group(1).strip(), m.group(2).strip()
        if not status.upper().startswith("DONE"):
            milestones.append(f"{mid} {status}")
    owner_steps = re.findall(r"^- \[ \] (.+)$", text or "", re.M)
    next_action = ""
    m = re.search(r"##\s*Next action\s*\n(.+)", text or "", re.S)
    if m:
        next_action = re.split(r"\n##\s", m.group(1))[0].strip()
    return {"milestones_open": milestones, "owner_steps_open": owner_steps, "next_action": next_action}


def parse_approvals(text):
    """Pending (non-placeholder) rows from state/APPROVALS.md's 5-column table
    (id, Change, Review on localhost, Switch, Status)."""
    rows = []
    for line in (text or "").splitlines():
        m = re.match(r"\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|\s*([^|]+)\|", line)
        if not m:
            continue
        rid, change, _review, _switch, status = (g.strip() for g in m.groups())
        if rid.lower() in ("id",) or set(rid) <= {"-"}:
            continue
        if rid == "—" or "none yet" in change.lower():
            continue
        rows.append(f"{rid}: {change} [{status}]")
    return rows


# ==========================================================================
# I/O wrappers — every filesystem/subprocess touch lives below this line.
# ==========================================================================

def _safe_read_json(path):
    """(doc, error) — reads and parses JSON, refusing anything over
    MAX_READ_BYTES rather than loading it blindly."""
    p = Path(path)
    try:
        st = p.stat()
    except FileNotFoundError:
        return None, "missing"
    except OSError as e:
        return None, f"error: {e}"
    if st.st_size > MAX_READ_BYTES:
        return None, f"skipped ({st.st_size // 1000}KB > {MAX_READ_BYTES // 1000}KB cap)"
    try:
        with open(p, "r", errors="replace") as fh:
            return json.load(fh), None
    except Exception as e:  # noqa: BLE001 - a bad/partial JSON write must not crash status
        return None, f"error: {e}"


def _safe_read_text(path, max_bytes=MAX_READ_BYTES):
    p = Path(path)
    try:
        if p.stat().st_size > max_bytes:
            return None
        return p.read_text(errors="replace")
    except Exception:
        return None


def read_plist(label):
    try:
        with open(LAUNCH_AGENTS / f"{label}.plist", "rb") as fh:
            return plistlib.load(fh)
    except Exception:
        return None


def _parse_plistbuddy_calendar(text):
    """Turn `PlistBuddy -c 'Print :StartCalendarInterval'` output (its own
    'Array { Dict {...} Dict {...} }' / bare 'Dict {...}' text format, not
    XML) into the same list-of-dicts shape plistlib would have returned."""
    if not text or "Does Not Exist" in text:
        return None
    dicts, current = [], None
    for raw in text.splitlines():
        s = raw.strip()
        if s == "Dict {":
            current = {}
        elif s == "}":
            if current is not None:
                dicts.append(current)
            current = None
        elif "=" in s and current is not None:
            k, _, v = s.partition("=")
            k, v = k.strip(), v.strip()
            try:
                current[k] = int(v)
            except ValueError:
                current[k] = v
    return dicts or None


def _tz_canonical(label):
    """SGT StartCalendarInterval kept by ops/launchd_tz_sync.py, or None."""
    try:
        return json.loads((STATE_DIR / "launchd_tz.json").read_text())["jobs"][label]["canonical"] or None
    except Exception:
        return None


def read_plist_calendar(label):
    """StartCalendarInterval for a launchd label. Tries plistlib first (fast,
    no subprocess); some plists on this Mac carry non-strict-XML (e.g. a
    literal '--' inside an XML comment, which expat rejects but launchd and
    PlistBuddy both tolerate — see close.plist's 2026-09-05 consolidation
    note), so a PlistBuddy fallback keeps next-fire working against the real
    files rather than the files as strict XML says they should be.

    When ops/launchd_tz_sync.py has rendered the plists into a non-SGT local
    zone (Mac travelling), the plist hours are local; the SGT schedule they came
    from is in state/launchd_tz.json, and that is what next_fire (SGT) needs."""
    canon = _tz_canonical(label)
    if canon:
        return canon
    plist = read_plist(label)
    if plist is not None:
        return plist.get("StartCalendarInterval")
    path = LAUNCH_AGENTS / f"{label}.plist"
    try:
        r = subprocess.run(["/usr/libexec/PlistBuddy", "-c", "Print :StartCalendarInterval", str(path)],
                            capture_output=True, text=True, timeout=5)
        return _parse_plistbuddy_calendar(r.stdout)
    except Exception:
        return None


def _launchctl_list_text():
    try:
        r = subprocess.run(["launchctl", "list"], capture_output=True, text=True, timeout=5)
        return r.stdout
    except Exception:
        return ""


def launchctl_snapshot():
    return parse_launchctl_list(_launchctl_list_text())


def port_listening(port=GATEWAY_PORT):
    """True/False/None(unknown) — a kernel socket-table read via lsof, never a
    connection to the process behind the port."""
    try:
        r = subprocess.run(["lsof", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN"],
                            capture_output=True, text=True, timeout=5)
        if r.returncode not in (0, 1):  # 1 == no matching socket, not an error here
            return None
        return bool(r.stdout.strip())
    except Exception:
        return None


def tail_lines(path, n=200):
    """Last n lines via `tail`, so a multi-MB cron log is never read in full."""
    try:
        r = subprocess.run(["tail", "-n", str(n), path], capture_output=True, text=True, timeout=5)
        if r.returncode != 0:
            return []
        return r.stdout.splitlines()
    except Exception:
        return []


def _latest_log_for_group(name):
    cfg = GROUPS.get(name, {})
    candidates = []
    for pattern in cfg.get("logs", []):
        candidates.extend(glob.glob(pattern))
    if not candidates:
        return None
    return max(candidates, key=lambda p: os.path.getmtime(p))


def local_appjs_version():
    text = _safe_read_text(ROOT / "web" / "index.html")
    m = re.search(r"app\.js\?v=(\d+)", text or "")
    return m.group(1) if m else None


def live_appjs_version(timeout=5):
    try:
        req = urllib.request.Request(
            "https://markets.digantdc.com/index.html",
            headers={"User-Agent": "cockpit-status/1.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout, context=_SSL_CTX) as resp:  # noqa: S310 - fixed https URL
            body = resp.read(200_000).decode("utf-8", "replace")
        m = re.search(r"app\.js\?v=(\d+)", body)
        return m.group(1) if m else None
    except Exception as e:  # noqa: BLE001 - --live must degrade, never crash status
        return f"error: {e}"


# ==========================================================================
# Section builders
# ==========================================================================

def _fmt_dt(dt):
    return dt.strftime("%Y-%m-%d %H:%M") if dt else "?"


def _group_close(now):
    doc, err = _safe_read_json(GROUPS["close"]["status_file"])
    if doc:
        state = doc.get("state", "?")
        sev = {"ok": "green", "skipped": "green", "warn": "amber",
               "failed": "red", "running": "amber"}.get(state, "amber")
        note = (f"{state} rc={doc.get('rc')} warn={doc.get('warnings')} "
                f"{(doc.get('started') or '?')[11:16]}->{(doc.get('finished') or '?')[11:16]}")
    else:
        sev, note = "amber", f"run_status.json {err}"
    nf = next_fire(read_plist_calendar(GROUPS["close"]["plist"]), now)
    return sev, note, nf


def _group_log(name, now):
    cfg = GROUPS[name]
    path = _latest_log_for_group(name)
    if not path:
        sev, note = "amber", "no log found"
    elif name == "optionswatch":
        sev, note = summarize_watchdog_tail(tail_lines(path, 60))
    elif name in RUN_HEADER:
        # judge the latest run on its own lines: a short ABORT rung before it
        # (Gateway down at 23:35) kept a healthy 03:02 options run RED, and the
        # 10-04 backup's '=== exit 1' would sit in the monthly log's last 60 lines
        # for weeks after a clean run (2026-10-06). No header -> last 60, as before.
        lines = tail_lines(path, 400)
        starts = [i for i, ln in enumerate(lines) if RUN_HEADER[name].match(ln)]
        sev, note = summarize_tail(lines[starts[-1]:] if starts else lines)
    else:
        sev, note = summarize_tail(tail_lines(path, 60))
    nf = None if cfg.get("daemon") else next_fire(read_plist_calendar(cfg["plist"]), now)
    return sev, note, nf


def _group_models(now):
    parts, sev = [], "green"
    for short, label, logpath in GROUPS["models"]["subjobs"]:
        s, note = summarize_model_tail(tail_lines(logpath, 30)) if os.path.exists(logpath) else ("amber", "no log")
        sev = _bump(sev, s)
        parts.append(f"{short}={note}")
    # next fire = soonest across the sub-schedules
    nf = None
    for _short, label, _log in GROUPS["models"]["subjobs"]:
        cand = next_fire(read_plist_calendar(label), now)
        if cand and (nf is None or cand < nf):
            nf = cand
    return sev, " ".join(parts), nf


def _group_nation(now):
    """Weekly Nation tracker refresh, from logs/refresh_last.json (started, finished,
    ok, and the failed/skipped fetchers per lane). Overdue past 8 days = red."""
    cfg = GROUPS["nation"]
    nf = next_fire(read_plist_calendar(cfg["plist"]), now)
    doc, err = _safe_read_json(cfg["status_file"])
    if not doc:
        return "amber", f"refresh_last.json {err}", nf
    fin = doc.get("finished") or doc.get("started") or "?"
    failed = " ".join(doc.get(k) or "" for k in ("sg_failed", "cn_failed")).split()
    skipped = " ".join(doc.get(k) or "" for k in ("sg_skipped", "cn_skipped")).split()
    note = (f"refresh {'OK' if doc.get('ok') else 'PARTIAL'} {fin} · {len(failed)} failed"
            f" · {len(skipped)} skipped (host blocking)")
    try:
        age_d = (now - datetime.strptime(fin, "%Y-%m-%d %H:%M:%S").replace(tzinfo=now.tzinfo)).days
    except (ValueError, TypeError):
        age_d = None
    if age_d is not None and age_d > 8:
        return "red", f"no refresh in {age_d} days — {note}", nf
    return ("green" if doc.get("ok") else "amber"), note, nf


def group_status(name, now):
    """(severity, note, next_fire_dt) for one scheduled group."""
    if name == "close":
        return _group_close(now)
    if name == "nation":
        return _group_nation(now)
    if name == "models":
        return _group_models(now)
    return _group_log(name, now)


def _qa_section():
    doc, err = _safe_read_json(WEB_DATA_DIR / "qa_report.json")
    if not doc:
        return "amber", f"QA qa_report.json {err}"
    q = summarize_qa(doc)
    sev = "red" if q["red"] else ("amber" if q["amber"] else "green")
    top = " ".join(c["id"] for c in q["top_red"]) or "-"
    gate = (doc.get("summary") or {}).get("gate") or {}
    gate_s = (f" publish_gate={gate['verdict']}"
              + (f"[{' '.join(gate['blocking_red'])}]" if gate.get("blocking_red") else "")
              if gate else "")
    return sev, f"QA red={q['red']} amber={q['amber']} ok={q['ok']} (of {q['checks_run']}) as_of={q['as_of']} top_red=[{top}]{gate_s}"


def _gateway_section(now):
    """Reconciles two signals that can disagree: the live lsof port check
    (authoritative right now, but says nothing about IBKR-level health) and
    gateway_watch.py's cached verdict (a real health probe, but only as
    fresh as its last run — cron_options.log shows it runs pre-market and at
    each options attempt, so a healthy port hours after a DOWN verdict
    usually just means the Gateway was restarted since, not that it's lying)."""
    listening = port_listening()
    doc, _err = _safe_read_json(DATA_DIR / "gateway_status.json")
    verdict = (doc or {}).get("verdict", "UNKNOWN")
    age_txt, stale = "no reading yet", True
    if doc and doc.get("checked_at"):
        try:
            checked = datetime.fromisoformat(doc["checked_at"])
            age_min = int((now - checked).total_seconds() // 60)
            stale = age_min > 15
            age_txt = f"{age_min}m ago" if age_min < 180 else f"{age_min // 60}h{age_min % 60:02d}m ago"
        except Exception:
            pass

    if listening is True:
        if verdict == "OK" and not stale:
            return "green", f"Gateway OK — port listening, confirmed {age_txt}"
        tag = f"cached verdict {verdict} is STALE ({age_txt}) — Gateway likely (re)started since" if stale \
            else f"but last probe {age_txt} said {verdict}"
        return "amber", f"Gateway port LISTENING now, {tag}"
    if listening is False:
        return "red", f"Gateway port NOT listening (last probe {age_txt}: {verdict})"
    return ({"OK": "green", "SECDEF_DEGRADED": "amber"}.get(verdict, "red"),
            f"Gateway port_listening=unknown (lsof failed) — last probe {age_txt}: {verdict}")


def _catchup_section(now):
    """The stranded-feed guardrail (cockpit/catchup.py, launchd every 30 min): its last verdict."""
    path = ROOT / "state" / "catchup.json"
    try:
        doc = json.loads(path.read_text())
    except Exception:  # noqa: BLE001
        return "amber", "catchup      [AMBER] no run recorded — launchd com.digant.cockpit.catchup not installed?"
    try:
        age_min = (now - datetime.fromisoformat(doc["checked"])).total_seconds() / 60
    except Exception:  # noqa: BLE001
        age_min = 9999
    v = doc.get("verdict", "?")
    sev = {"OK": "green", "FIXED": "green", "PENDING": "green", "NEEDS_OWNER": "amber"}.get(v, "red")
    if age_min > 75:
        sev = _bump(sev, "amber")
    stuck = [i for i in doc.get("items", []) if i.get("status") not in ("ok", "pending", "fixed")]
    behind = doc.get("behind") or {}
    note = ("; ".join(i.get("detail", "")[:90] for i in stuck)
            or (f"behind (being handled): {', '.join(behind)}" if behind else "all feeds current")
            + f" · publish: {doc.get('publish') or '?'}")
    return sev, f"catchup      [{sev.upper():5}] {v} {age_min:.0f}m ago — {note}"[:240]


def _freshness_section():
    doc, err = _safe_read_json(GROUPS["close"]["status_file"])
    if not doc:
        return "amber", f"freshness run_status.json {err}"
    stale, oldest, newest = count_stale(doc.get("dates", {}), doc.get("latest"))
    sev = "amber" if stale > 20 else "green"
    return sev, (f"freshness latest={doc.get('latest')} datasets={len(doc.get('dates', {}))} "
                 f"stale={stale} oldest={oldest} newest={newest}")


def _publish_section(now):
    hold = (ROOT / ".deploy-hold").exists()
    wtext = _safe_read_text(Path.home() / "Library" / "Preferences" / ".wrangler" / "config" / "default.toml", max_bytes=20_000)
    expiry = wrangler_expiry_from_text(wtext)
    wrangler_note = "no config"
    if expiry:
        try:
            exp_dt = datetime.fromisoformat(expiry.replace("Z", "+00:00"))
            delta_min = int((exp_dt - now.astimezone(timezone.utc)).total_seconds() // 60)
            wrangler_note = f"valid {delta_min}m" if delta_min >= 0 else f"EXPIRED {-delta_min}m ago"
        except Exception:
            wrangler_note = "unparseable"
    env_keys = load_env()
    cf_present = "CLOUDFLARE_API_TOKEN" in env_keys
    return "green", (f"publish hold={'YES' if hold else 'no'} wrangler={wrangler_note} "
                      f"CLOUDFLARE_API_TOKEN_in_env={'yes' if cf_present else 'no'}")


def _notify_lines(n=3):
    path = LOGS_DIR / "notify.log"
    lines = tail_lines(str(path), n) if path.exists() else []
    out = []
    for ln in lines:
        try:
            d = json.loads(ln)
        except Exception:
            continue
        ts = (d.get("ts") or "?")[11:16]
        out.append(f"  {ts} [{d.get('result')}] {d.get('title')}")
    return out or ["  (no notify.log entries)"]


# ==========================================================================
# Assembled status block, shared by status_main and brief_main
# ==========================================================================

def _build_status(now, live=False):
    lines = []
    overall = "green"

    for name in GROUP_ORDER:
        sev, note, nf = group_status(name, now)
        overall = _bump(overall, sev)
        nf_txt = f"next {_fmt_dt(nf)} SGT" if nf else ("condition-triggered" if GROUPS[name].get("daemon") else "next ?")
        lines.append(f"{name:<12} [{sev.upper():5}] {note}  ({nf_txt})")

    qa_sev, qa_note = _qa_section()
    overall = _bump(overall, qa_sev)
    lines.append(qa_note)

    gw_sev, gw_note = _gateway_section(now)
    overall = _bump(overall, gw_sev)
    lines.append(gw_note)

    fr_sev, fr_note = _freshness_section()
    overall = _bump(overall, fr_sev)
    lines.append(fr_note)

    cu_sev, cu_note = _catchup_section(now)
    overall = _bump(overall, cu_sev)
    lines.append(cu_note)

    pub_sev, pub_note = _publish_section(now)
    overall = _bump(overall, pub_sev)
    lines.append(pub_note)

    lines.append("notify last3:")
    lines.extend(_notify_lines(3))

    if live:
        local_v = local_appjs_version()
        live_v = live_appjs_version()
        match = "MATCH" if (live_v and local_v and str(live_v) == str(local_v)) else "DIFF/unknown"
        lines.append(f"live app.js?v={live_v} vs local ?v={local_v} [{match}]")

    return lines, overall


def status_main(argv=None):
    argv = list(argv if argv is not None else [])
    ap = argparse.ArgumentParser(prog="cockpit status", description="one-screen operational status")
    ap.add_argument("--live", action="store_true", help="also compare live site app.js?v= to local (network)")
    args = ap.parse_args(argv)

    now = datetime.now(SGT)
    lines, overall = _build_status(now, live=args.live)
    print(f"COCKPIT STATUS  {_fmt_dt(now)} SGT  [{overall.upper()}]")
    for line in lines:
        print(line)
    return {"green": 0, "amber": 1, "red": 2}[overall]


def brief_main(argv=None):
    argv = list(argv if argv is not None else [])
    ap = argparse.ArgumentParser(prog="cockpit brief", description="status + open items + next action, <=40 lines")
    ap.parse_args(argv)

    now = datetime.now(SGT)
    lines, overall = _build_status(now, live=False)
    out = [f"COCKPIT BRIEF  {_fmt_dt(now)} SGT  [{overall.upper()}]"]
    out.extend(lines)

    state_text = _safe_read_text(ROOT / "PLATFORM_BACKEND_STATE.md")
    ps = parse_platform_state(state_text)
    approvals_text = _safe_read_text(STATE_DIR / "APPROVALS.md")
    approvals = parse_approvals(approvals_text)

    out.append("")
    out.append("OPEN ITEMS (PLATFORM_BACKEND_STATE.md)")
    out.append("milestones: " + ("; ".join(ps["milestones_open"]) or "none open"))
    out.append("owner steps: " + ("; ".join(ps["owner_steps_open"]) or "none pending"))
    out.append("approvals pending: " + ("; ".join(approvals) if approvals else "none"))

    out.append("")
    out.append("NEXT ACTION")
    out.extend((ps["next_action"] or "(see PLATFORM_BACKEND_STATE.md)").splitlines())

    for line in out[:40]:
        print(line)
    if len(out) > 40:
        print(f"... ({len(out) - 40} more lines truncated — see PLATFORM_BACKEND_STATE.md)")
    return {"green": 0, "amber": 1, "red": 2}[overall]


def logs_main(argv=None):
    argv = list(argv if argv is not None else [])
    ap = argparse.ArgumentParser(prog="cockpit logs", description="tail the log for one scheduled group")
    ap.add_argument("group", choices=GROUP_ORDER)
    ap.add_argument("--errors", action="store_true", help="only ERROR/WARN/Traceback lines")
    ap.add_argument("--n", type=int, default=40, help="lines to show when not --errors (capped at 60)")
    args = ap.parse_args(argv)

    path = _latest_log_for_group(args.group)
    if not path:
        print(f"cockpit logs: no log file found for group '{args.group}'", file=sys.stderr)
        return 1

    # Pull a bounded recent window first (never the whole file — some of these
    # cron logs run 5-17MB), then filter/cap in Python.
    window = tail_lines(path, 2000 if args.errors else max(args.n, 40))
    shown = filter_log_lines(window, errors_only=args.errors, n=args.n, cap=60)
    print(f"# {path} ({len(window)} lines scanned, {len(shown)} shown)")
    for line in shown:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(status_main(sys.argv[1:]))
