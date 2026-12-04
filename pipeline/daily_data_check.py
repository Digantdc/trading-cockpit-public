#!/usr/bin/env python3
"""daily_data_check.py — is every dashboard's data current, locally AND on markets.digantdc.com?

Owner, 2026-10-14: "ensure these daily data update runs are completed with no issues … let me know whenever my
input is needed". `bin/cockpit health` answers a wider question and, under a code hold, reports things that are
expected (live code != local code, the hold itself) next to stale job-log lines, so a daily check built on it
would cry wolf. This one asks only about DATA, strictly:

  cockpit   local run_status at the last settled US session, no feed behind it; live badge record == local
  options   the options family may trail by ONE session in the morning (the night walk stamps the previous
            close); further behind means last night's walk failed — oi / options_strategies need IBKR
  bonds     local as_of == the settled session, live /bonds/ == local, a full universe (>= BONDS_MIN_ROWS) and no
            fallback `warn` from build.py's collapsed-pull guard
  nation    refreshed within 8 days (weekly job), live /nation/ == local
  qa        the publish gate passes
  close log no WARN line from the last close run beyond the known ones below

Exit 0 + one line when all is well; exit 1 + one line per problem. Lines starting "OWNER:" need his action.
--notify also pushes the problems to his phone (bin/cockpit notify). Stdlib + pandas only; ~5 s.
"""
import argparse
import glob
import hashlib
import json
import os
import re
import ssl
import subprocess
import sys
import urllib.request
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent                                   # sp500-dashboard
TV = ROOT.parent                                     # Trading View
SITE = os.environ.get("PUBLIC_SITE_URL", "https://markets.digantdc.com")
sys.path.insert(0, str(HERE))
import market_calendar as mc                         # noqa: E402

OPT_FAMILY = {"options", "oi", "options_wings", "options_picks", "options_strategies",
              "option_lenses", "models"}
IBKR_ONLY = {"oi", "options_strategies"}             # TradingView carries no open interest
KNOWN_WARNS = [r"build_mrm_hub: mrm_hub\.json is [\d.]+ KB \(> 40 KB budget\)"]
NATION_MAX_DAYS = 8
BONDS_MIN_ROWS = 5000                                # ~22k on a full FINRA pull; 60 when TradingView capped it (10-23)


try:                                                 # python.org builds ship no CA bundle (certifi TLS fix)
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:                                    # noqa: BLE001
    CTX = ssl.create_default_context()


def get(url):
    req = urllib.request.Request(url, headers={"Cache-Control": "no-cache", "User-Agent": "daily-data-check"})
    with urllib.request.urlopen(req, timeout=30, context=CTX) as r:
        return r.read()


def live_json(path):
    try:
        return json.loads(get(f"{SITE}/{path}"))
    except Exception as e:                           # noqa: BLE001
        return {"_error": f"{type(e).__name__}: {e}"}


def prev_session(day: str) -> str:
    return mc.last_us_session(pd.Timestamp(day) - pd.Timedelta(days=1)).strftime("%Y-%m-%d")


def behind(status: dict, where: str, problems: list):
    latest = status.get("latest", "")
    allowed = prev_session(latest) if latest else ""
    for k, v in sorted((status.get("dates") or {}).items()):
        if v >= latest:
            continue
        if k in OPT_FAMILY and v >= allowed:
            continue                                 # the night walk stamps the previous close
        if k in IBKR_ONLY:
            problems.append(f"OWNER: {where}: {k} at {v} — needs a completed IBKR options walk; keep IB Gateway "
                            f"logged in through the US session (21:30-04:00 SGT)")
        elif k in OPT_FAMILY:
            problems.append(f"{where}: {k} at {v} (latest {latest}) — last night's options run and the "
                            f"TradingView fallback both missed it; see data/cron_options.log")
        else:
            problems.append(f"{where}: {k} at {v}, latest {latest}")


def close_warns(problems: list):
    log = ROOT / "data" / "cron_close.log"
    try:
        lines = log.read_text(errors="replace").splitlines()
    except OSError:
        problems.append("close: data/cron_close.log unreadable")
        return
    starts = [i for i, l in enumerate(lines) if l.startswith("=== settled-close refresh 20")]
    block = lines[starts[-1]:] if starts else []
    for l in block:
        if l.startswith("WARN") and not any(re.search(p, l) for p in KNOWN_WARNS):
            problems.append(f"close run: {l[:160]}")


def md5(b: bytes) -> str:
    return hashlib.md5(b).hexdigest()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--notify", action="store_true", help="push problems to the phone")
    args = ap.parse_args()
    expected = mc.last_settled_us_session().strftime("%Y-%m-%d")
    problems = []

    # cockpit, local
    local = json.loads((ROOT / "web" / "data" / "run_status.json").read_text())
    if local.get("latest", "") < expected:
        marker = ROOT / "data" / "run_state" / f"close_session_{expected}.done"
        problems.append(f"cockpit local: latest {local.get('latest')} < settled session {expected} "
                        f"({'close marker present' if marker.exists() else 'the close job has not captured it'})")
    behind(local, "cockpit local", problems)
    close_warns(problems)
    try:
        gate = json.loads((ROOT / "web" / "data" / "qa_report.json").read_text())["summary"].get("gate", {})
        if gate.get("blocking_red"):
            problems.append(f"qa: publish gate BLOCKS on {' '.join(gate['blocking_red'])} — the site is not updating")
    except Exception as e:                           # noqa: BLE001
        problems.append(f"qa: qa_report.json unreadable ({type(e).__name__})")

    # cockpit, live
    live = live_json("data/run_status.json")
    if "_error" in live:
        problems.append(f"cockpit live: {SITE} unreachable ({live['_error']})")
    else:
        if live.get("finished") != local.get("finished") or live.get("latest") != local.get("latest"):
            problems.append(f"cockpit live: site record {live.get('latest')} (run {live.get('finished')}) != "
                            f"local {local.get('latest')} (run {local.get('finished')}) — publish did not land")

    # bonds
    try:
        b_local = json.loads((TV / "bonds-dashboard" / "web" / "data" / "run_status.json").read_text())
        if str(b_local.get("as_of", ""))[:10] < expected:
            problems.append(f"bonds local: as_of {b_local.get('as_of')} < {expected} — bonds job (09:30) did not refresh")
        if b_local.get("warn"):
            problems.append(f"bonds local: {b_local['warn']} (since {b_local.get('degraded_since')})")
        if (b_local.get("bonds") or 0) < BONDS_MIN_ROWS:
            problems.append(f"bonds local: only {b_local.get('bonds')} bonds (< {BONDS_MIN_ROWS}) — collapsed pull")
        b_live = live_json("bonds/data/run_status.json")
        if b_live.get("as_of") != b_local.get("as_of"):
            problems.append(f"bonds live: {b_live.get('as_of', b_live.get('_error'))} != local {b_local.get('as_of')}")
    except Exception as e:                           # noqa: BLE001
        problems.append(f"bonds: check failed ({type(e).__name__}: {e})")

    # nation (weekly)
    try:
        files = [p for p in glob.glob(str(TV / "sg-nation-tracker" / "web" / "data" / "*.json"))]
        newest = max(files, key=os.path.getmtime)
        age = (pd.Timestamp.now().timestamp() - os.path.getmtime(newest)) / 86400
        if age > NATION_MAX_DAYS:
            problems.append(f"nation: newest data {age:.0f} days old (weekly job, Sat 10:30)")
        if md5(get(f"{SITE}/nation/data/{os.path.basename(newest)}")) != md5(Path(newest).read_bytes()):
            problems.append(f"nation live: data/{os.path.basename(newest)} differs from local — not published")
    except Exception as e:                           # noqa: BLE001
        problems.append(f"nation: check failed ({type(e).__name__}: {e})")

    if not problems:
        print(f"OK — all dashboards current for the {expected} US close, locally and on {SITE} "
              f"({len(local.get('dates', {}))} cockpit feeds, bonds {b_local.get('as_of')}).")
        return 0
    print(f"PROBLEMS ({len(problems)}) — settled session {expected}:")
    for p in problems:
        print(f"  {p}")
    if args.notify:
        msg = "; ".join(p.replace("OWNER: ", "") for p in problems)[:900]
        subprocess.run([str(ROOT / "bin" / "cockpit"), "notify", "send", "--title", "Cockpit data check",
                        "--msg", msg], check=False)
    return 1


if __name__ == "__main__":
    sys.exit(main())
