#!/usr/bin/env python3
"""serial_job — run a scheduled heavy job only when no other heavy job is running.

The Mac has 16 GB and the owner's own apps hold ~9 GB of it. One big job fits (close-job price engines ~7-9 GB, the
M-022 / M-001 builds 4-13 GB); two at once push the Mac into swap and hang the desktop. Every heavy launchd job runs
through this wrapper, which takes ONE shared lock first, so overlapping jobs queue instead of stacking their memory.

  serial_job.py --name close --max-wait 120 -- /bin/zsh run_close_refresh.sh
  serial_job.py --status                      who holds the lock right now

  --max-wait N  minutes to wait for the lock. After that the job runs anyway and logs a WARN: data must still publish,
                and a stuck holder must never stop the morning chain.

The lock is fcntl.flock on data/run_state/heavy_job.lock, held by this wrapper's own file descriptor (not inherited by
the job), so the kernel frees it the moment the wrapper exits, even on a crash or kill -9: it can never go stale.
The job keeps its plist's stdout/stderr, cwd and environment; this wrapper adds a start line and an end line (with free
memory and swap) to the job's own log. Time-critical jobs (options walk, gap board, M-023 shadow) stay outside it.
"""
import argparse
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RUN_STATE = ROOT / "data" / "run_state"
LOCK = RUN_STATE / "heavy_job.lock"
HOLDER = RUN_STATE / "heavy_job.holder.json"
POLL_S = 20


def log(msg):
    print(f"{datetime.now():%F %T} serial_job: {msg}", flush=True)


def mem():
    try:
        free = re.search(r"(\d+)%", subprocess.run(["memory_pressure", "-Q"], capture_output=True, text=True).stdout)
        swap = re.search(r"used = ([\d.]+)M", subprocess.run(["sysctl", "-n", "vm.swapusage"], capture_output=True,
                                                             text=True).stdout)
        return f"free {free.group(1)}% · swap {float(swap.group(1)) / 1024:.1f} GB"
    except Exception:
        return "memory n/a"


def holder():
    try:
        h = json.loads(HOLDER.read_text())
        return f"{h['name']} (pid {h['pid']}, since {h['since'][11:16]})"
    except Exception:
        return "another heavy job"


def try_lock(fd):
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def status():
    RUN_STATE.mkdir(parents=True, exist_ok=True)
    fd = os.open(LOCK, os.O_RDWR | os.O_CREAT, 0o644)
    if try_lock(fd):
        print("heavy-job lock: free")
    else:
        print(f"heavy-job lock: held by {holder()}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--name", help="short job name for the logs")
    ap.add_argument("--max-wait", type=float, default=120, help="minutes to wait for the lock before running anyway")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("cmd", nargs=argparse.REMAINDER, help="-- command and arguments")
    a = ap.parse_args()
    if a.status:
        return status()
    cmd = a.cmd[1:] if a.cmd[:1] == ["--"] else a.cmd
    if not cmd or not a.name:
        ap.error("need --name and a command after --")

    RUN_STATE.mkdir(parents=True, exist_ok=True)
    fd = os.open(LOCK, os.O_RDWR | os.O_CREAT, 0o644)  # non-inheritable: the job and its children never hold it
    t0 = time.time()
    locked = try_lock(fd)
    if not locked:
        log(f"{a.name}: waiting for {holder()} to finish (max {a.max_wait:.0f} min)")
        next_note, deadline = t0 + 600, t0 + a.max_wait * 60
        while not locked and time.time() < deadline:
            time.sleep(max(1.0, min(POLL_S, deadline - time.time())))
            locked = try_lock(fd)
            if not locked and time.time() >= next_note:
                log(f"{a.name}: still waiting for {holder()} ({(time.time() - t0) / 60:.0f} min)")
                next_note += 600
        if not locked:
            log(f"{a.name}: WARN waited {a.max_wait:.0f} min for {holder()}; running anyway")
    waited = (time.time() - t0) / 60
    me = os.getpid()
    if locked:
        HOLDER.write_text(json.dumps({"name": a.name, "pid": me, "since": datetime.now().strftime("%F %T")}))
    log(f"{a.name}: start{f' after waiting {waited:.0f} min' if waited >= 1 else ''}"
        f"{'' if locked else ' WITHOUT the lock'} · {mem()}")

    try:
        child = subprocess.Popen(cmd)
    except OSError as e:
        log(f"{a.name}: ERROR could not start {cmd[0]} ({e})")
        return 127
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGHUP):  # launchd stops the job by signalling this wrapper
        signal.signal(sig, lambda s, f: child.send_signal(s))
    t1 = time.time()
    while True:
        try:
            rc = child.wait()
            break
        except InterruptedError:
            continue
    if locked:
        try:
            if json.loads(HOLDER.read_text()).get("pid") == me:
                HOLDER.unlink()
        except Exception:
            pass
    log(f"{a.name}: end rc={rc} after {(time.time() - t1) / 60:.0f} min · {mem()}")
    return rc if rc >= 0 else 128 - rc


if __name__ == "__main__":
    sys.exit(main())
