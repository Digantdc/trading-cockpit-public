#!/usr/bin/env python3
"""mem_sampler — measure how much memory the scheduled jobs use, so job times can be set from facts.

Every 20 s it appends one line to logs/mem_samples.jsonl: free memory %, swap used, which com.digant jobs are
running, total RSS of pipeline processes, and the biggest pipeline processes. Costs one `ps` + one `launchctl list`
per sample.

  python3 ops/mem_sampler.py --hours 26          sample (run detached: nohup ... &)
  python3 ops/mem_sampler.py --report            per running-job window: peak pipeline RSS, lowest free %, max swap
"""
import argparse
import json
import re
import subprocess
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "logs" / "mem_samples.jsonl"
APPS = ("/Applications/", "/System/", "/usr/libexec/", "Claude", "claude-code")
PIPE = re.compile(r"Trading View|pipeline/|code/|engine_|build_|run_[a-z_]+\.sh|deploy_public|wrangler")


def sh(cmd):
    return subprocess.run(cmd, capture_output=True, text=True).stdout


def sample():
    free = re.search(r"(\d+)%", sh(["memory_pressure", "-Q"]))
    swap = re.search(r"used = ([\d.]+)M", sh(["sysctl", "-n", "vm.swapusage"]))
    jobs = sorted(l.split("\t")[2] for l in sh(["launchctl", "list"]).splitlines()
                  if "\tcom.digant." in l and not l.startswith("-") and not l.endswith(".web")
                  and "optionswatch" not in l)
    procs = []
    for l in sh(["ps", "-axm", "-o", "rss=,pid=,command="]).splitlines():
        f = l.split(None, 2)
        if len(f) == 3 and PIPE.search(f[2]) and not any(a in f[2] for a in APPS):
            procs.append((int(f[0]) // 1024, int(f[1]), f[2][-90:]))
    return {"t": datetime.now().strftime("%F %T"), "free": int(free.group(1)) if free else None,
            "swap_mb": float(swap.group(1)) if swap else None, "jobs": jobs,
            "pipe_mb": sum(p[0] for p in procs), "top": procs[:4]}


def report():
    rows = [json.loads(l) for l in OUT.read_text().splitlines() if l.strip()]
    if not rows:
        return print("no samples yet")
    win, cur = [], None
    for r in rows:
        key = " + ".join(j.replace("com.digant.", "") for j in r["jobs"] if j != "com.digant.tzsync") or "(idle)"
        if not cur or cur["key"] != key:
            cur = {"key": key, "start": r["t"], "end": r["t"], "pipe": 0, "free": 100, "swap": 0, "top": ""}
            win.append(cur)
        cur["end"] = r["t"]
        if r["pipe_mb"] >= cur["pipe"]:
            cur["pipe"], cur["top"] = r["pipe_mb"], (r["top"][0][2][-45:] if r["top"] else "")
        cur["free"] = min(cur["free"], r["free"] if r["free"] is not None else 100)
        cur["swap"] = max(cur["swap"], r["swap_mb"] or 0)
    print(f"{len(rows)} samples {rows[0]['t']} -> {rows[-1]['t']}")
    print(f"{'window':23} {'jobs running':44} {'peak pipe GB':>12} {'min free%':>9} {'max swap GB':>11}  biggest process")
    for w in win:
        if w["key"] == "(idle)" and w["pipe"] < 1024:
            continue
        print(f"{w['start'][5:16]}–{w['end'][11:16]}     {w['key'][:44]:44} {w['pipe'] / 1024:12.1f} {w['free']:9d} "
              f"{w['swap'] / 1024:11.1f}  {w['top']}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--hours", type=float, default=26)
    ap.add_argument("--every", type=float, default=20)
    ap.add_argument("--report", action="store_true")
    a = ap.parse_args()
    if a.report:
        return report()
    OUT.parent.mkdir(exist_ok=True)
    end = time.time() + a.hours * 3600
    while time.time() < end:
        try:
            with OUT.open("a") as fh:
                fh.write(json.dumps(sample()) + "\n")
        except Exception as e:  # one bad sample must not end the run
            print(f"{datetime.now():%F %T} sample failed: {e}", flush=True)
        time.sleep(a.every)


if __name__ == "__main__":
    main()
