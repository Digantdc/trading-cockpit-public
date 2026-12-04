"""cockpit freshness — is markets.digantdc.com showing the latest data? Checks the LIVE site, as the owner sees it.

WHY (owner, 2026-11-28, sending a "2 of 67 feeds stranded" screenshot): "Build one agent to 1) check if all
data is updated to latest on https://markets.digantdc.com 2) ensure there are no feeds stranded 3) do a
scheduled run daily". This is that agent's first look (the cockpit-freshness agent,
.claude/agents/cockpit-freshness.md, run by the scheduled task cockpit-catchup). It reads what the public
pages read, not the local files, so a local "all fine" can never hide a stale public page:

  data through   live run_status `latest` vs the last settled US session (due once the close job has had
                 its window: US close + CLOSE_GRACE_H, ~10:00 SGT)
  stranded       live feeds whose as_of < min(latest, session): the Home card's "N of M feeds stranded"
  QA gate        live qa_report summary.gate (a BLOCK stops every publish, so it is never "fresh")
  guardrail      cockpit catchup's dry run: publish lag (bonds and nation included) and, for each feed
                 that is behind, whether a job owns it on a clock (close job running, options walk, IB
                 Gateway push sent, session-gated pull, gap job) or nobody does

Verdict  FRESH    all current, nothing to do (exit 0)
         HANDLED  something is behind, and every item has an owner and a clock: no action now (exit 0)
         STALE    anything else (exit 1): the agent acts, starting with `bin/cockpit catchup --act`

Usage:  bin/cockpit freshness [--json] [--quiet]
Cost: ~5-10 s; four small HTTPS GETs plus catchup's dry run. No writes, no Gateway, no LLM.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import time

from cockpit import catchup as cu

# A pending guardrail item is HANDLED only with one of these reasons: each has its own clock (and its
# own owner push where the owner must act). Anything else pending is STALE, so "pending" can never
# again hide a strand all day (2026-11-28: phantom close job, 14 h).
OWNED = ("close job running", "options walk in progress", "the watchdog takes it", "source answers only",
         "built by run_gap.sh", "not due until", "quotes not settled", "another deploy is running",
         "publishes at its end", "close job for")


def _day(s) -> str:
    try:
        return dt.date.fromisoformat(str(s)[:10]).strftime("%a %d %b")
    except ValueError:
        return str(s) or "?"


def audit() -> dict:
    now = cu.now_sgt()
    session = cu.settled_session()
    t = int(time.time())
    live = cu.get_json(f"{cu.SITE}/data/run_status.json?t={t}")
    qa = cu.get_json(f"{cu.SITE}/data/qa_report.json?t={t}")
    rep = {"checked": now.isoformat(timespec="seconds"), "site": cu.SITE, "session": session,
           "problems": [], "handled": [], "verdict": "FRESH"}
    if "_error" in live:
        rep["problems"].append(f"site unreachable: {live['_error']}")
        rep["verdict"] = "STALE"
        return rep

    latest = str(live.get("latest") or "")[:10]
    dates = {k: str(v)[:10] for k, v in (live.get("dates") or {}).items() if isinstance(v, str)}
    bar = min(latest, session) if session else latest
    stranded = {k: v for k, v in sorted(dates.items()) if v < bar}
    due = cu.settle_time_sgt(session) + dt.timedelta(hours=cu.CLOSE_GRACE_H)
    expected = session if now >= due else cu.prev_weekday(session)
    rep.update(latest=latest, expected=expected, n_feeds=len(dates), stranded=stranded,
               last_run=live.get("finished"), run_state=live.get("state"))
    if latest < expected:
        rep["problems"].append(f"live data through {latest} but {expected} is due (close window ended "
                               f"{due:%a %H:%M} SGT)")
    gate = (qa.get("summary") or {}).get("gate") if "_error" not in qa else None
    rep["gate"] = (gate or {}).get("verdict") or ("?" if "_error" in qa else "none")
    if gate and gate.get("verdict") != "PASS":
        rep["problems"].append(f"live QA gate {gate.get('verdict')} on {', '.join(gate.get('blocking_red') or ['?'])}"
                               f" — every publish is blocked until that data is fixed")

    g = cu.check(act=False)                 # dry run: reads only
    rep.update(guardrail=g["verdict"], publish=g.get("publish"), bonds=g.get("bonds"),
               nation_days=g.get("nation_days"))
    for i in g["items"]:
        if i["status"] in ("ok", "fixed"):
            continue
        line = f"{i['feed']}: {i['detail']}"
        if i["status"] == "pending" and any(o in i["detail"] for o in OWNED):
            rep["handled"].append(line)
        elif i["status"] == "owner":
            rep["handled"].append(f"[owner, pushed] {line}")
        else:
            rep["problems"].append(f"[{i['status']}] {line}")
    covered = " ".join(i["detail"] for i in g["items"])
    # A running close job ends with a full data publish, so a feed that is current locally but stranded
    # live ships with it (2026-12-03: four valuation/world_cap feeds read as PROBLEMS mid-run).
    close_running = any(i["feed"] == "close" and i["status"] == "pending" and "running" in i["detail"]
                        for i in g["items"])
    for feed, day in stranded.items():      # stranded live but no guardrail item names it
        if feed not in covered and feed not in (g.get("behind") or {}):
            if close_running:
                rep["handled"].append(f"{feed}: stranded live at {day}, current locally — ships with the "
                                      f"running close job's publish")
                continue
            rep["problems"].append(f"{feed} stranded on the live site at {day}, yet current locally and no "
                                   f"publish is pending")
    if rep["problems"]:
        rep["verdict"] = "STALE"
    elif stranded or rep["handled"] or str(g.get("publish") or "").split(" (")[0] != "live = local":
        rep["verdict"] = "HANDLED"
    return rep


def line(rep: dict) -> str:
    if "latest" not in rep:
        return f"{rep['verdict']} {rep['site']} — " + "; ".join(rep["problems"])
    st = rep["stranded"]
    head = (f"{rep['verdict']} {rep['site'].replace('https://', '')} — data through {_day(rep['latest'])}"
            f" · {len(st)} of {rep['n_feeds']} stranded" + (f" ({', '.join(f'{k} {v}' for k, v in st.items())})" if st else "")
            + f" · QA gate {rep['gate']} · bonds {rep.get('bonds') or '?'} · nation {rep.get('nation_days', '?')} d"
            + f" · publish: {rep.get('publish') or '?'}")
    if rep["problems"]:
        head += " || PROBLEMS: " + " | ".join(rep["problems"])
    if rep["handled"]:
        head += " || handled: " + " | ".join(rep["handled"])
    return head


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cockpit freshness", description=__doc__.split("\n")[0])
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--quiet", action="store_true", help="one line (the scheduled agent's gate)")
    a = ap.parse_args(list(argv or []))
    rep = audit()
    if a.json:
        print(json.dumps(rep, indent=1, default=str))
    elif a.quiet:
        print(f"{rep['checked'][:16].replace('T', ' ')} {line(rep)}")
    else:
        print(f"FRESHNESS {rep['checked'][:16].replace('T', ' ')} SGT  [{rep['verdict']}]  {rep['site']}")
        if "latest" in rep:
            print(f"data through  {_day(rep['latest'])} (due: {_day(rep['expected'])}; settled US session {rep['session']})")
            st = rep["stranded"]
            print(f"stranded      {len(st)} of {rep['n_feeds']}" + ("".join(f"\n  {_day(v)}  {k}" for k, v in st.items())))
            print(f"QA gate       {rep['gate']}")
            print(f"last run      {rep.get('last_run')} ({rep.get('run_state')})")
            print(f"live vs local {rep.get('publish')}")
            print(f"bonds {rep.get('bonds') or '?'} · nation {rep.get('nation_days', '?')} days old · guardrail {rep.get('guardrail')}")
        for p in rep["problems"]:
            print(f"  PROBLEM  {p}")
        for h in rep["handled"]:
            print(f"  handled  {h}")
    return 1 if rep["verdict"] == "STALE" else 0
