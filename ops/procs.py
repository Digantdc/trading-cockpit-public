"""procs — is a job script really running? (stdlib only; shared by cockpit/catchup.py and the options watchdog)

`pgrep -f run_close_refresh.sh` matches every process whose command line merely MENTIONS the name. On
2026-11-28 two Claude tool shells were left looping on

    /bin/zsh -c '... while pgrep -f "run_close_refresh.sh" >/dev/null; do sleep 20; done ...'

Each loop matched itself (and the other), so it could never end. For 14 hours the catch-up guardrail
read the close job as still running: it kept compute and macro_insights "pending until the close job
lands" and never re-ran them, and the owner saw "2 of 67 feeds stranded" on the live site.

A job counts as running only when one of these processes exists:
  * a shell whose FIRST operand is the script:          /bin/zsh /path/run_close_refresh.sh
  * the ops/serial_job.py wrapper queued to run it:      python3 .../serial_job.py --name close -- /bin/zsh /path/run_close_refresh.sh
A `zsh -c '<anything>'` wrapper never counts: its first operand is the -c flag, not the script.

Usage:
  python3 ops/procs.py run_close_refresh.sh     prints "pid minutes" per real run; exit 0 if any
"""
from __future__ import annotations

import os
import re
import subprocess
import sys


def _rx(script: str) -> re.Pattern:
    name = re.escape(script)
    shell = r"(?:\S*/)?(?:zsh|bash|sh)\s+(?!-)(?:.*/)?" + name + r"(?:\s|$)"
    wrapped = r"(?:\S*/)?[Pp]ython[\d.]*\s+.*serial_job\.py\s.*\s--\s+" + shell
    return re.compile(r"^(?:" + shell + "|" + wrapped + ")")


def etime_min(s: str) -> float:
    """ps etime "[[dd-]hh:]mm:ss" -> minutes."""
    days, _, rest = s.strip().rpartition("-")
    parts = [int(p) for p in rest.split(":")]
    while len(parts) < 3:
        parts.insert(0, 0)
    h, m, sec = parts
    return (int(days or 0) * 1440) + h * 60 + m + sec / 60


def job_procs(script: str) -> list[tuple[int, float]]:
    """[(pid, minutes running)] for every process actually running the job script `script`."""
    rx = _rx(script)
    out = subprocess.run(["ps", "-axo", "pid=,etime=,args="], capture_output=True, text=True).stdout
    me, found = os.getpid(), []
    for line in out.splitlines():
        parts = line.strip().split(None, 2)
        if len(parts) < 3 or not parts[0].isdigit() or int(parts[0]) == me:
            continue
        if rx.match(parts[2]):
            try:
                found.append((int(parts[0]), round(etime_min(parts[1]), 1)))
            except ValueError:
                found.append((int(parts[0]), 0.0))
    return found


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__.strip().splitlines()[-1])
        sys.exit(2)
    procs = job_procs(sys.argv[1])
    for pid, mins in procs:
        print(pid, mins)
    sys.exit(0 if procs else 1)
