#!/usr/bin/env python3
"""launchd_tz_sync — keep every scheduled job on Singapore time, whatever timezone the Mac is in.

Every com.digant.* plist's StartCalendarInterval is written in Singapore time (all docs and run notes use SGT).
launchd reads those hours in the Mac's LOCAL zone, so when the Mac moves to IST (travel + automatic timezone) every
job fires 2h30m late in real time: the pre-market gap board lands after the US open, Daily Picks runs mid-session.

This tool keeps the SGT schedule as the canonical copy (state/launchd_tz.json, labels and times only) and renders it
into the Mac's current zone: it rewrites ONLY the StartCalendarInterval block of each plist (comments and every other
key untouched) and reloads the job with bootout + bootstrap (editing a plist alone is inert: launchd keeps the fire
instants it computed at load). Weekday and day-of-month roll with the shift when it crosses midnight.

  python3 ops/launchd_tz_sync.py            render + reload what changed
  python3 ops/launchd_tz_sync.py --check    say what would change, write nothing
  python3 ops/launchd_tz_sync.py --show     canonical SGT schedule vs installed local schedule, per job

Rules:
  * New plists are written in SGT, always. A plist whose installed schedule differs from the last rendering was
    edited by hand: its schedule is adopted as the new SGT canonical (logged).
  * A job running right now is left for the next pass (bootout would kill it). A job that was not loaded stays
    unloaded (only its file is rewritten).
  * Backups of each plist before its first rewrite of a pass: ~/Library/LaunchAgents/tzsync-backup/<stamp>/
    (outside the repos: plists hold absolute local paths).
  * Calendar times are evaluated by the user's "UserEventAgent (Aqua)", which reads the timezone only when it starts
    (at login). After a zone change while logged in it keeps firing every job on the OLD zone's clock, whatever the
    plists say (proved 2026-11-06). So when it started before /etc/localtime last changed, the pass stops it with
    SIGTERM and launchd respawns it at once on the current zone (`launchctl kickstart` is refused by SIP). Once per
    zone change: the new helper is younger than the change. --check / --show only report it.
Run by com.digant.tzsync every 15 min and whenever /etc/localtime changes (ops/launchd/com.digant.tzsync.plist.template).
"""
import argparse
import json
import os
import pwd
import re
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
STATE = ROOT / "state" / "launchd_tz.json"
LA = Path(pwd.getpwuid(os.getuid()).pw_dir) / "Library" / "LaunchAgents"  # not $HOME: launchd may hand jobs an empty one
BACKUP = LA / "tzsync-backup"
CANON_TZ = "Asia/Singapore"
PREFIX = "com.digant."
SELF = "com.digant.tzsync"
KEY_ORDER = ["Month", "Day", "Weekday", "Hour", "Minute"]
BLOCK = re.compile(r"(<key>StartCalendarInterval</key>)(\s*)(<array>.*?</array>|<dict>.*?</dict>)", re.S)


def log(msg):
    print(f"{datetime.now().strftime('%F %T')} {msg}", flush=True)


def local_tz():
    m = re.search(r"zoneinfo/(.+)$", os.path.realpath("/etc/localtime"))
    return m.group(1) if m else "UTC"


def offset_min(tzname, when):
    return int(when.astimezone(ZoneInfo(tzname)).utcoffset().total_seconds() // 60)


def norm(entries):
    out = []
    for e in entries or []:
        e = {k: int(v) for k, v in e.items()}
        if "Weekday" in e:
            e["Weekday"] %= 7  # launchd: 0 and 7 are both Sunday
        out.append({k: e[k] for k in KEY_ORDER if k in e})
    return out


def read_sci(path):
    r = subprocess.run(["plutil", "-extract", "StartCalendarInterval", "json", "-o", "-", str(path)],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return None
    v = json.loads(r.stdout)
    return norm([v] if isinstance(v, dict) else v)


def shift(entries, delta, warn):
    """Move each calendar entry by delta minutes, rolling Weekday/Day across midnight."""
    out = []
    for e in entries:
        e = dict(e)
        if delta and "Hour" in e and "Minute" in e:
            day, t = divmod(e["Hour"] * 60 + e["Minute"] + delta, 1440)
            e["Hour"], e["Minute"] = divmod(t, 60)
            if day and "Weekday" in e:
                e["Weekday"] = (e["Weekday"] + day) % 7
            if day and "Day" in e:
                nd = e["Day"] + day
                if 1 <= nd <= 28:
                    e["Day"] = nd
                else:  # e.g. the 1st minus a day cannot be written; keep the date, pin the time to its edge
                    e["Hour"], e["Minute"] = (0, 0) if day < 0 else (23, 59)
                    warn(f"Day {e['Day']} cannot roll by {day}; pinned to {e['Hour']:02d}:{e['Minute']:02d}")
        elif delta and "Minute" in e and "Hour" not in e:
            e["Minute"] = (e["Minute"] + delta) % 60
        out.append({k: e[k] for k in KEY_ORDER if k in e})
    return out


def xml_block(entries, ind):
    unit = ind or "\t"
    lines = ["<array>"]
    for e in entries:
        lines.append(f"{ind}{unit}<dict>")
        for k in KEY_ORDER:
            if k in e:
                lines.append(f"{ind}{unit}{unit}<key>{k}</key>")
                lines.append(f"{ind}{unit}{unit}<integer>{e[k]}</integer>")
        lines.append(f"{ind}{unit}</dict>")
    lines.append(f"{ind}</array>")
    return "\n".join(lines)


def launchctl_state(label):
    r = subprocess.run(["launchctl", "list", label], capture_output=True, text=True)
    if r.returncode != 0:
        return False, None
    m = re.search(r'"PID" = (\d+);', r.stdout)
    return True, (int(m.group(1)) if m else None)


def reload(label, path):
    uid = os.getuid()
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{label}"], capture_output=True, text=True)
    err = ""
    for _ in range(20):  # bootout is asynchronous; bootstrap fails with EIO until it settles
        r = subprocess.run(["launchctl", "bootstrap", f"gui/{uid}", str(path)], capture_output=True, text=True)
        if r.returncode == 0:
            return True, ""
        err = (r.stderr or r.stdout).strip()
        time.sleep(0.5)
    return False, err


HELPER = "UserEventAgent (Aqua)"


def calendar_helper():
    """(pid, start epoch) of this user's UserEventAgent (Aqua), or (None, None)."""
    r = subprocess.run(["ps", "-axo", "pid=,uid=,lstart=,command="], capture_output=True, text=True,
                       env={**os.environ, "LC_ALL": "C"})
    for line in r.stdout.splitlines():
        f = line.split(None, 7)  # pid uid Wed Nov 4 18:07:21 2026 command
        if len(f) == 8 and f[1] == str(os.getuid()) and f[7].strip().endswith(HELPER):
            return int(f[0]), time.mktime(time.strptime(" ".join(f[2:7]), "%a %b %d %H:%M:%S %Y"))
    return None, None


def restart_stale_helper(act, say):
    """Restart the calendar helper when it started before /etc/localtime last changed (it still reads the old zone).
    Returns "" (fresh / not found), "stale" (check mode), "restarted" or "failed"."""
    pid, start = calendar_helper()
    changed_at = os.lstat("/etc/localtime").st_mtime
    if pid is None or start >= changed_at:
        return ""
    at = lambda t: datetime.fromtimestamp(t).strftime("%F %T")
    why = f"started {at(start)}, before the zone change at {at(changed_at)}, so it still reads the old zone"
    if not act:
        say(f"calendar helper ({HELPER}, pid {pid}) {why}: would restart it")
        return "stale"
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError as e:
        say(f"calendar helper: ERROR could not stop pid {pid} ({e}); log out/in or reboot")
        return "failed"
    for _ in range(20):  # launchd respawns it (KeepAlive), normally within 2 s
        time.sleep(0.5)
        new, _ = calendar_helper()
        if new and new != pid:
            say(f"calendar helper restarted (pid {pid} -> {new}): it {why}")
            return "restarted"
    say(f"calendar helper: ERROR stopped pid {pid} but no new {HELPER} within 10 s; log out/in or reboot")
    return "failed"


def fmt(entries):
    days = "Sun Mon Tue Wed Thu Fri Sat".split()
    groups = {}
    for e in entries:
        t = f"{e.get('Hour', '*'):02}:{e.get('Minute', 0):02}" if "Hour" in e else f"**:{e.get('Minute', 0):02}"
        d = days[e["Weekday"]] if "Weekday" in e else (f"day{e['Day']}" if "Day" in e else "daily")
        groups.setdefault(t, []).append(d)
    return "  ".join(f"{t} {'/'.join(ds)}" for t, ds in sorted(groups.items()))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="say what would change, write nothing")
    ap.add_argument("--show", action="store_true", help="canonical vs installed schedule per job")
    ap.add_argument("--quiet", action="store_true", help="print only when something changes (for the watcher)")
    a = ap.parse_args(argv)

    now = datetime.now(timezone.utc)
    tz = local_tz()
    delta = offset_min(tz, now) - offset_min(CANON_TZ, now)
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    jobs = state.setdefault("jobs", {})
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    changed = deferred = failed = pending = 0
    notes = []
    say = (lambda m: notes.append(m)) if a.quiet else log

    for path in sorted(LA.glob(f"{PREFIX}*.plist")):
        label = path.stem
        if label == SELF:
            continue
        installed = read_sci(path)
        if not installed:
            continue  # KeepAlive servers and daemons: no calendar
        rec = jobs.get(label)
        if rec is None:
            rec = jobs[label] = {"canonical": installed, "adopted": stamp}
            say(f"{label}: new — schedule adopted as {CANON_TZ}: {fmt(installed)}")
        elif installed != rec.get("rendered", rec["canonical"]):
            rec["canonical"], rec["adopted"] = installed, stamp
            say(f"{label}: edited by hand — adopted as {CANON_TZ}: {fmt(installed)}")
        warns = []
        target = shift(rec["canonical"], delta, warns.append)
        for w in warns:
            say(f"{label}: WARN {w}")
        if a.show:
            print(f"{label:38} SGT {fmt(rec['canonical'])}\n{'':38} {tz.split('/')[-1][:9]:9} {fmt(installed)}"
                  f"{'' if installed == target else '   <- needs sync'}")
        if installed == target:
            rec.update(rendered=installed, rendered_tz=tz, rendered_offset=delta)
            continue
        loaded, pid = launchctl_state(label)
        if a.check or a.show:
            say(f"{label}: would render {fmt(rec['canonical'])} SGT -> {fmt(target)} {tz}"
                f"{' (running now: deferred)' if pid else ''}")
            pending += 1
            continue
        if pid:
            say(f"{label}: running (pid {pid}) — deferred to the next pass")
            deferred += 1
            continue
        text = path.read_text()
        ms = list(BLOCK.finditer(text))
        if len(ms) != 1 or "<!--" in ms[0].group(3):
            say(f"{label}: SKIP — StartCalendarInterval block not found once / holds a comment; fix by hand")
            failed += 1
            continue
        m = ms[0]
        ind = text[text.rfind("\n", 0, m.start()) + 1:m.start()]
        ind = ind if ind.strip() == "" else ""
        new = text[:m.start(3)] + xml_block(target, ind) + text[m.end(3):]
        (BACKUP / stamp).mkdir(parents=True, exist_ok=True)
        if not (BACKUP / stamp / path.name).exists():
            shutil.copy2(path, BACKUP / stamp / path.name)
        tmp = path.with_suffix(".plist.tzsync")
        tmp.write_text(new)
        os.chmod(tmp, path.stat().st_mode)
        lint = subprocess.run(["plutil", "-lint", str(tmp)], capture_output=True, text=True)
        if lint.returncode != 0 or read_sci(tmp) != target:
            tmp.unlink(missing_ok=True)
            say(f"{label}: SKIP — rendered plist failed lint/read-back; file untouched")
            failed += 1
            continue
        os.replace(tmp, path)
        ok, err = reload(label, path) if loaded else (True, "")
        if not ok:
            say(f"{label}: ERROR reload failed ({err}) — file rewritten, job NOT loaded; restore from {BACKUP / stamp}")
            failed += 1
            continue
        rec.update(rendered=target, rendered_tz=tz, rendered_offset=delta, rendered_at=stamp)
        changed += 1
        say(f"{label}: {fmt(rec['canonical'])} SGT -> {fmt(target)} {tz}{'' if loaded else ' (file only; not loaded)'}")

    helper = restart_stale_helper(not (a.check or a.show), say)
    failed += helper == "failed"
    tail = {"stale": " · calendar helper would be restarted", "restarted": " · calendar helper restarted",
            "failed": " · calendar helper restart FAILED"}.get(helper, "")

    if not (a.check or a.show):
        state.update(canonical_tz=CANON_TZ, local_tz=tz, offset_min=delta, last_pass=stamp)
        tmp = STATE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, indent=1, sort_keys=True) + "\n")
        os.replace(tmp, STATE)
    if pending or helper == "stale":
        log(f"check: Mac on {tz} ({delta:+d} min vs {CANON_TZ}) · {pending} job(s) would be re-rendered{tail}")
    elif notes or changed or deferred or failed or helper:
        for n in notes:
            log(n)
        log(f"pass: Mac on {tz} ({delta:+d} min vs {CANON_TZ}) · {changed} reloaded · {deferred} deferred · "
            f"{failed} failed{tail}")
    elif not a.quiet:
        log(f"pass: Mac on {tz} ({delta:+d} min vs {CANON_TZ}) · all jobs already in sync")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
