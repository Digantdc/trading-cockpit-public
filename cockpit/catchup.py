"""cockpit catchup — find stranded feeds and fix them, so nobody has to send a screenshot.

WHY (owner, 2026-11-12): "This dashboard and few others always get stranded. Then I've to share the
screenshot here to rectify it ... put adequate guardrails in place to update all dashboards regularly.
The goal is to automate this task ... Ensure it's efficient process as well."

The Home "Platform current" card (web/run_pop.js) calls a feed STRANDED when its file's as_of trails
`latest` in run_status.json. Every strand so far had a known fix that a session ran by hand after a
screenshot. This runs that loop on a timer, cheapest layer first, and asks for help only when no
known fix applies:

  options family    options_gateway_watchdog.sh (a launchd daemon) owns the IBKR walk, including the
                    OI catch-up added 2026-11-12. Here: is the daemon alive (restart it), and is the
                    IB Gateway the blocker (one phone push to the owner per session).
  any other feed    re-run the file's writer with the EXACT call line from the job scripts
                    (run_close_refresh.sh first), through ops/serial_job.py so it never stacks on
                    another heavy job; once per feed per session; then build_home + run_status dates.
  close job absent  re-run run_close_refresh.sh once, when neither rung (06:15 / 08:15) has landed it.
  QA gate block     a blocking check with a known DATA fix (GATE_FIXES, e.g. C20 FX holes left by
                    TradingView socket drops) -> re-pull, rebuild, re-run qa_checks; once per session.
  publish           the live run_status.json older than the local files -> deploy_public.sh --data-only
                    (code ships with the sessions that change it); never while the QA gate blocks or
                    another deploy runs.
  anything else     state/catchup.json says needs_claude. The cockpit-freshness agent
                    (.claude/agents/cockpit-freshness.md; scheduled task cockpit-catchup, daily 11:15 and
                    20:15 SGT) audits the LIVE site with `bin/cockpit freshness`, stops at once when it is
                    FRESH, and otherwise fixes the cause and teaches this file the fix. If nobody picks
                    it up within a day, the owner gets one push.
"Is the close job running?" comes from ops/procs.py (real runs only). `pgrep -f` matched shells that
merely mentioned the script name and held two feeds "pending" for 14 h on 2026-11-28.

Usage:
  bin/cockpit catchup             check only: what is behind and what --act would do (exit 0 clean, 1 not)
  bin/cockpit catchup --act       check and fix — launchd com.digant.cockpit.catchup, every 30 minutes
  bin/cockpit catchup --verdict   one line from the last --act run (state/catchup.json)
  --json                          the report as JSON
Cost when everything is current: about a second, two small HTTPS GETs, no Gateway contact, no LLM.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import shlex
import signal
import ssl
import subprocess
import sys
import time
import tomllib
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]                 # sp500-dashboard
TV = ROOT.parent                                           # Trading View
PIPE = ROOT / "pipeline"
sys.path.insert(0, str(PIPE))
sys.path.insert(0, str(ROOT / "ops"))
import run_status as rs                                    # noqa: E402  (stdlib-only by design)
from procs import job_procs                                # noqa: E402  (real job runs, not mentions)

PY = "/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
SGT, NY = ZoneInfo("Asia/Singapore"), ZoneInfo("America/New_York")
STATE = ROOT / "state" / "catchup.json"
LOG = ROOT / "logs" / "catchup.log"
STEP_LOG = ROOT / "logs" / "catchup_steps.log"
RUN_STATE = ROOT / "data" / "run_state"
LOCK = RUN_STATE / "catchup.lock"
SITE = os.environ.get("PUBLIC_SITE_URL", "https://markets.digantdc.com")
WATCH_LABEL = "com.digant.sp500dashboard.optionswatch"

# Built by run_options.sh off the IBKR walk; the watchdog daemon owns them.
OPT_FAMILY = {"options", "oi", "options_wings", "options_picks", "options_strategies",
              "option_lenses", "models", "vol_surfaces"}
# Built by their own jobs on their own clocks; a lag there is reported, never re-run from here.
OWN_JOB = {"gap": "run_gap.sh (21:00 SGT Mon-Fri, needs IB Gateway)",
           "intraday_model": "the M-030 shadow job (intraday-trade-ranker run_shadow.sh, launchd 06:00 Tue-Sat)"}
# A TradingView IP ban aborts the job's 2,363-symbol pull (2026-12-03): re-running it from here would
# only extend the ban, so while the marker is under 30 h old the lag is the ban's, retaken by the next run.
BAN_MARKERS = {"intraday_model": ROOT.parent / "intraday-trade-ranker" / "state" / "PULL_BANNED"}
# Where writers are looked up, in order. run_options.sh / run_gap.sh are deliberately absent (above).
JOB_SCRIPTS = ("run_close_refresh.sh", "run_all.sh", "run_picks.sh", "run_india_morning.sh")
# Known multi-step repairs. regime + macro_insights read data/xasset_history.parquet: when the close
# job's upsert died on TradingView socket drops (11-06, 11-07) re-running the model alone re-read the
# same stale bars (stranded-feeds-recovery).
CHAINS = {
    "regime": ["seed_xasset_history.py", "engine_macro.py", "model_regime.py"],
    "macro_insights": ["seed_xasset_history.py", "engine_macro.py", "model_regime.py",
                       "build_macro_insights.py"],
}
# Feeds whose source only answers inside a market session. Since 2026-11-22 TradingView blanks
# NSE option bid/ask outside 09:15-15:30 IST, so the 06:00 SGT close-run pull of options_india
# builds 0 rows. Re-run them only inside the window (SGT hh:mm, Mon-Fri), near the close so the
# quotes are as settled as a live pull gets; an attempt made outside the window does not count.
SESSION_GATED = {"options_india": ("17:15", "17:58", "NSE session")}
# QA-gate blocks with a known DATA fix: the gate exists for wrong values, and these are holes a re-pull
# fills. {check id: (text in its RED verdict, steps)}; once per session; then qa_checks re-runs.
# C20(c) "span a missing session": engine_fx heals the trailing 20 settled FX bars over the TradingView
# websocket every close run; on 2026-11-28 the sockets dropped (ConnectionClosedOK) and every currency
# missed its 11-26 print, so 1D moves spanned two sessions and the gate blocked publishing all day.
GATE_FIXES = {
    "C20": ("span a missing session", [
        ["fetch_fx_swing.py", "--block", "yields", "--bars", "20"],
        ["fetch_fx_swing.py", "--block", "pairs", "--bars", "20"],
        ["engine_fx.py"],
        ["engine_macro.py"],
        ["build_macro_insights.py"],
    ]),
}
TAIL = ["build_home.py"]                    # Home summarises every face: rebuilt after any repair
STEP_TIMEOUT_MIN = 45
CLOSE_TIMEOUT_MIN = 150
CLOSE_STUCK_MIN = 300                       # serial_job may queue 120 min + a 150-min run; older = wedged
DEPLOY_TIMEOUT_MIN = 40
PUBLISH_MAX, PUBLISH_GAP_MIN = 3, 45        # per session, from here
OPT_GRACE_H = 6                             # after the close lands, the watchdog's window for options
CLOSE_GRACE_H = 5                           # after the US close, both close rungs should have landed
BONDS_DUE_SGT = 11                          # bonds job 09:30 SGT Tue-Sat
NATION_MAX_DAYS = 8
CLAUDE_STALE_H = 20                         # needs_claude older than this -> one push to the owner

try:                                        # python.org builds ship no CA bundle (certifi TLS fix)
    import certifi
    _SSL = ssl.create_default_context(cafile=certifi.where())
except Exception:                           # noqa: BLE001
    _SSL = ssl.create_default_context()

ENV = {**os.environ, "HOME": os.environ.get("HOME") or str(Path.home()),
       "PATH": "/opt/homebrew/bin:/usr/local/bin:" + os.environ.get("PATH", "/usr/bin:/bin:/usr/sbin:/sbin")}


# ------------------------------------------------------------------ small helpers

def now_sgt() -> dt.datetime:
    return dt.datetime.now(SGT)


def jread(path: Path, default=None):
    try:
        return json.loads(path.read_text())
    except Exception:                       # noqa: BLE001
        return default


def asof(doc) -> str:
    return str((doc or {}).get("as_of") or "")[:10]


def get_json(url: str):
    req = urllib.request.Request(url, headers={"Cache-Control": "no-cache", "User-Agent": "cockpit-catchup"})
    try:
        with urllib.request.urlopen(req, timeout=20, context=_SSL) as r:
            return json.loads(r.read())
    except Exception as e:                  # noqa: BLE001
        return {"_error": f"{type(e).__name__}: {e}"[:160]}


def get_bytes(url: str) -> bytes | None:
    req = urllib.request.Request(url, headers={"Cache-Control": "no-cache", "User-Agent": "cockpit-catchup"})
    try:
        with urllib.request.urlopen(req, timeout=20, context=_SSL) as r:
            return r.read()
    except Exception:                       # noqa: BLE001
        return None


def pid_alive(pid) -> bool:
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:                       # noqa: BLE001
        return False


def running(script: str) -> bool:
    """A real run of the job script (ops/procs.py) — never `pgrep -f`, which also matched shells that
    only mention the name and kept compute + macro_insights 'pending' for 14 h on 2026-11-28."""
    return bool(job_procs(script))


def options_walk_pid():
    pid = (RUN_STATE / "options.lock" / "pid")
    try:
        p = pid.read_text().strip()
        return p if pid_alive(p) else None
    except OSError:
        return None


def heavy_holder() -> str | None:
    out = subprocess.run([PY, str(ROOT / "ops" / "serial_job.py"), "--status"], capture_output=True,
                         text=True).stdout.strip()
    return None if out.endswith("free") else out.replace("heavy-job lock: held by ", "")


def launchd_pid(label: str):
    out = subprocess.run(["launchctl", "list"], capture_output=True, text=True).stdout
    for line in out.splitlines():
        parts = line.split("\t")
        if len(parts) == 3 and parts[2] == label:
            return None if parts[0] == "-" else parts[0]
    return "absent"


def gateway_listening() -> bool:
    # lsof only reads the socket table: no connection to the Gateway, nothing counts against the
    # 100-request cap and nothing lands in its API log.
    out = subprocess.run(["lsof", "-nP", "-iTCP:4001", "-sTCP:LISTEN"], capture_output=True, text=True).stdout
    return "LISTEN" in out


def settled_session() -> str:
    try:
        import market_calendar as mc        # pandas; knows US holidays
        return mc.last_settled_us_session().strftime("%Y-%m-%d")
    except Exception:                       # noqa: BLE001
        return rs.settled_session()


def settle_time_sgt(session: str) -> dt.datetime:
    d = dt.date.fromisoformat(session)
    return dt.datetime(d.year, d.month, d.day, 16, 0, tzinfo=NY).astimezone(SGT)


# ------------------------------------------------------------------ writer lookup

CALL_RE = re.compile(r'"\$PY"\s+"?(?:\$DIR/)?pipeline/(\w+\.py)"?((?:[ \t]+[^\s|;&#<>]+)*)')


def call_lines() -> dict:
    """{script: (job, line_no, args)} — the first call of each pipeline script in the job scripts,
    args exactly as scheduled. Calls whose arguments use shell variables are skipped (not safe to
    replay out of context)."""
    found = {}
    for job in JOB_SCRIPTS:
        p = ROOT / job
        if not p.exists():
            continue
        for n, line in enumerate(p.read_text(errors="replace").splitlines(), 1):
            if line.lstrip().startswith("#"):
                continue
            for m in CALL_RE.finditer(line):
                script, args = m.group(1), m.group(2).strip()
                if "$" in args or "`" in args:
                    continue
                try:
                    argv = shlex.split(args)
                except ValueError:          # a quote that closes on a later line: not replayable
                    continue
                found.setdefault(script, (job, n, argv))
    try:                                    # fallback: pipeline.toml's per-script close ladder
        groups = tomllib.loads((ROOT / "pipeline.toml").read_text()).get("groups", {})
        for st in groups.get("close_decomposed", {}).get("stages", []):
            cmd = [c.replace("${ROOT}", str(ROOT)) for c in st.get("cmd", [])]
            for i, tok in enumerate(cmd):
                m = re.search(r"pipeline/(\w+\.py)$", tok)
                if m and m.group(1) not in found and not any("$" in c for c in cmd[i + 1:]):
                    found[m.group(1)] = ("pipeline.toml", 10_000, cmd[i + 1:])
    except Exception:                       # noqa: BLE001
        pass
    return found


# Writers whose name does not carry the feed, verified by hand 2026-11-12 (the atlas "writers" list
# also names scripts that only READ a file: it offered alerts.py --commit --sink ntfy, a phone push,
# for qa_report). A feed in neither this map nor the name rule escalates instead of guessing.
WRITERS = {
    "alerts_feed": "export_alerts.py", "dup_lines": "fetch_fundamentals.py", "qa_report": "qa_checks.py",
    "earnings_calendar": "build_earnings_ledger.py", "country_lens": "build_home.py",
    "fundamentals_face": "build_face_shards.py", "valuation_face": "build_face_shards.py",
    "valuation_scan": "build_face_shards.py", "countries_board": "build_macro_grid.py",
    "model_monitor": "monitor_psi.py", "picks_variants": "engine_picks.py", "ipo_perf_sector": "build_ipo_perf.py",
    "book": "build_book_lens.py", "rv_forecast": "model_rv.py",
    # engine_models.py is the Model Hub shim: it runs build_mrm_* and forward_record in order
    "mrm_models": "engine_models.py", "mrm_hub": "engine_models.py", "mrm_boot": "engine_models.py",
    "mrm_cards": "engine_models.py", "forward_record": "engine_models.py",
    # 2026-11-28: compute.json (dated by prices_as_of = rotation.json's as_of) had no writer here
    "compute": "build_compute_econ.py",
    "landscapes": "build_landscape.py",       # 2026-11-30: the sector landscapes index, dated by prices_as_of
}


def plan_for(feed: str, calls: dict, atlas: dict):
    """Ordered [script, ...] that rebuilds `feed`, or None when no writer is known for sure."""
    if feed in CHAINS:
        steps = [s for s in CHAINS[feed] if s in calls]
        return steps or None
    if feed in WRITERS:
        return [WRITERS[feed]] if WRITERS[feed] in calls else None
    # name rule: the stem IS the feed after its verb (engine_ma -> ma, never engine_macro -> ma)
    writers = (atlas.get(f"{feed}.json") or {}).get("writers") or []
    for w in writers:
        stem = w[:-3]
        if w in calls and (stem == feed or stem.split("_", 1)[-1] == feed):
            return [w]
    return None


# ------------------------------------------------------------------ state

def load_state(session: str) -> dict:
    st = jread(STATE, {}) or {}
    if st.get("session") != session:        # attempts are budgeted per session
        st = {"session": session, "attempts": {}, "needs_claude_since": st.get("needs_claude_since")}
    st.setdefault("attempts", {})
    return st


def tries(st: dict, key: str) -> list:
    return st["attempts"].get(key, [])


def note_try(st: dict, key: str):
    st["attempts"].setdefault(key, []).append(now_sgt().isoformat(timespec="seconds"))


def log_line(text: str):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    with LOG.open("a") as fh:
        fh.write(f"{now_sgt():%Y-%m-%d %H:%M} {text}\n")


def notify(title: str, msg: str, key: str, dedupe_min: int = 720):
    try:
        from cockpit import notify as nt
        nt.send(title, msg, key=key, dedupe=dedupe_min, tags=("hammer_and_wrench",))
    except Exception as e:                  # noqa: BLE001
        log_line(f"notify failed: {type(e).__name__}: {e}")


# ------------------------------------------------------------------ runners

def run_cmd(cmd: list, name: str, timeout_min: int) -> int:
    """Run in its own process group with output appended to logs/catchup_steps.log; on timeout
    the whole group gets SIGTERM (serial_job forwards it), then SIGKILL."""
    STEP_LOG.parent.mkdir(parents=True, exist_ok=True)
    with STEP_LOG.open("a") as fh:
        fh.write(f"\n=== {now_sgt():%Y-%m-%d %H:%M:%S} {name}: {' '.join(cmd)}\n")
        fh.flush()
        p = subprocess.Popen(cmd, cwd=ROOT, env=ENV, stdout=fh, stderr=subprocess.STDOUT, start_new_session=True)
        try:
            rc = p.wait(timeout=timeout_min * 60)
        except subprocess.TimeoutExpired:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(p.pid, sig)
                except ProcessLookupError:
                    break
                time.sleep(20)
            rc = 124
        fh.write(f"=== {now_sgt():%H:%M:%S} {name}: rc={rc}\n")
    return rc


def serial(name: str, argv: list, timeout_min: int) -> int:
    return run_cmd([PY, str(ROOT / "ops" / "serial_job.py"), "--name", name, "--max-wait", "30", "--", *argv],
                   name, timeout_min)


# ------------------------------------------------------------------ the check

def check(act: bool) -> dict:
    t0 = time.time()
    now = now_sgt()
    session = settled_session()
    st = load_state(session)
    rep = {"checked": now.isoformat(timespec="seconds"), "session": session, "behind": {},
           "items": [], "actions": [], "publish": None, "verdict": "OK"}

    def item(feed, status, detail, owner="auto"):
        rep["items"].append({"feed": feed, "status": status, "detail": detail, "owner": owner})

    dates, latest = rs.dataset_dates()
    close_marker = RUN_STATE / f"close_session_{session}.done"
    close_procs = job_procs("run_close_refresh.sh")          # real runs only (ops/procs.py)
    close_running = any(m < CLOSE_STUCK_MIN for _, m in close_procs)
    close_done = close_marker.exists()
    opt_pid = options_walk_pid()
    wedged = [f"pid {p} {m / 60:.1f} h" for p, m in close_procs if m >= CLOSE_STUCK_MIN]
    if wedged:                              # never let one hung run hold every feed "pending" all day
        item("close", "stuck", f"run_close_refresh.sh running far longer than any close run ({', '.join(wedged)}) "
             f"— wedged? Not counted as running; see data/cron_close.log", "claude")

    # ---- 1. the close job itself
    if not close_done:
        due = settle_time_sgt(session) + dt.timedelta(hours=CLOSE_GRACE_H)
        if close_running:
            item("close", "pending", f"close job for {session} running")
        elif now < due:
            item("close", "pending", f"close job for {session} not due until ~{due:%H:%M} SGT")
        elif latest >= session:
            item("close", "pending", f"panel carries {session}; close marker absent (job ended early?)")
        elif tries(st, "close"):
            item("close", "stuck", f"re-ran run_close_refresh.sh at {tries(st, 'close')[-1][11:16]}; "
                 f"{session} still missing — see data/cron_close.log", "claude")
        elif act and not heavy_holder():
            note_try(st, "close")
            rc = serial("catchup:close", ["/bin/zsh", str(ROOT / "run_close_refresh.sh")], CLOSE_TIMEOUT_MIN)
            rep["actions"].append(f"ran run_close_refresh.sh rc={rc}")
            dates, latest = rs.dataset_dates()
            close_done = close_marker.exists()
            item("close", "fixed" if close_done else "stuck",
                 f"close job re-run rc={rc}", "auto" if close_done else "claude")
        else:
            item("close", "due", f"no close run for {session} by {due:%H:%M} SGT — --act re-runs it"
                 + (f" (waiting for {heavy_holder()})" if act else ""))

    # ---- 2. stranded feeds (the Home card's rule: file as_of < latest)
    # A US holiday (e.g. Thanksgiving) lets non-US feeds stamp a day the US never traded; US-session
    # feeds then sit at the settled session and are NOT stranded. Measure against min(latest, session).
    def bar(lt):
        return min(lt, session) if session else lt
    behind = {k: v for k, v in sorted(dates.items()) if v < bar(latest)}
    rep["behind"] = behind
    ready = close_done and not close_running   # before the close lands, a day-old file is expected
    if behind and not ready:
        why = (f"close job running: {', '.join(f'pid {p} {m:.0f} min' for p, m in close_procs)}"
               if close_running else f"no close marker for {session} yet")
        item("feeds", "pending", f"{len(behind)} behind until the close job lands ({why}): {', '.join(behind)}")
    elif behind:
        opt = {k: v for k, v in behind.items() if k in OPT_FAMILY}
        gen = {k: v for k, v in behind.items() if k not in OPT_FAMILY}
        if opt:
            _options(opt, st, rep, item, act, close_marker, opt_pid)
        if gen:
            _generic(gen, st, rep, item, act, bar(latest))
            dates, latest = rs.dataset_dates()
            rep["behind"] = {k: v for k, v in sorted(dates.items()) if v < bar(latest)}

    # ---- 3. bonds + nation (their own jobs; problems escalate, publish is shared)
    _siblings(rep, item, session, now)

    # ---- 4. a QA-gate block with a known data fix (GATE_FIXES), before the publish it would stop
    if _gate(st, rep, item, act, close_running, opt_pid):
        dates, latest = rs.dataset_dates()

    # ---- 5. publish: is the live site behind the local files?
    _publish(st, rep, item, act, dates, latest, close_running, opt_pid)

    # ---- verdict, escalation, state
    owners = {i["owner"] for i in rep["items"] if i["status"] not in ("ok", "pending", "fixed")}
    if "claude" in owners:
        rep["verdict"] = "NEEDS_CLAUDE"
    elif "owner" in owners:
        rep["verdict"] = "NEEDS_OWNER"
    elif any(i["status"] in ("due", "acting") for i in rep["items"]) or rep["behind"]:
        rep["verdict"] = "PENDING"
    elif rep["actions"]:
        rep["verdict"] = "FIXED"
    if act:
        _escalate(st, rep, now)
    rep["needs_claude_since"] = st.get("needs_claude_since")
    rep["attempts"] = st["attempts"]
    rep["took_s"] = round(time.time() - t0, 1)
    if act:
        prev = jread(STATE, {}) or {}
        STATE.write_text(json.dumps(rep, indent=1))
        sig = (rep["verdict"], tuple(sorted(rep["behind"])), tuple(i["detail"] for i in rep["items"]))
        psig = (prev.get("verdict"), tuple(sorted(prev.get("behind") or {})),
                tuple(i.get("detail") for i in prev.get("items") or []))
        if sig != psig or rep["actions"]:
            log_line(f"{rep['verdict']} {session} behind={','.join(rep['behind']) or '-'} "
                     f"actions={'; '.join(rep['actions']) or '-'} :: "
                     + " | ".join(f"{i['feed']}:{i['status']}" for i in rep["items"]))
    return rep


def _options(opt, st, rep, item, act, close_marker, opt_pid):
    names = ", ".join(f"{k} {v}" for k, v in opt.items())
    wpid = launchd_pid(WATCH_LABEL)
    if wpid == "absent":
        item("options", "stuck", f"{names} — watchdog daemon {WATCH_LABEL} is not loaded", "claude")
        return
    if wpid is None:
        if act:
            subprocess.run(["launchctl", "kickstart", f"gui/{os.getuid()}/{WATCH_LABEL}"], capture_output=True)
            rep["actions"].append("restarted the options watchdog daemon")
        else:
            item("options", "due", f"{names} — watchdog daemon not running; --act restarts it")
    if opt_pid:
        item("options", "pending", f"{names} — options walk in progress (pid {opt_pid})")
        return
    if set(opt) == {"vol_surfaces"}:
        _surface(names, st, rep, item, act)
        return
    gw = jread(ROOT / "data" / "gateway_status.json", {}) or {}
    verdict, remedy = gw.get("verdict"), gw.get("remedy") or ""
    if not gateway_listening():
        item("options", "owner", f"{names} — IB Gateway is not running on 127.0.0.1:4001. Start it and log in; "
             f"the watchdog walks within 15 min", "owner")
        return
    if verdict == "WEDGED":
        item("options", "owner", f"{names} — IB Gateway WEDGED: {remedy or 'full restart needed'}", "owner")
        return
    ny_day = dt.datetime.now(NY).strftime("%Y-%m-%d")
    spent = (RUN_STATE / f"watchdog_spent_{ny_day}.said").exists()
    age_h = (time.time() - close_marker.stat().st_mtime) / 3600 if close_marker.exists() else 0
    if spent or age_h > OPT_GRACE_H:
        item("options", "stuck", f"{names} — {'watchdog spent its 3 walks' if spent else f'{age_h:.0f} h after the close'}; "
             f"Gateway {verdict or '?'} — see logs/options_watchdog.log + data/cron_options.log", "claude")
    else:
        item("options", "pending", f"{names} — the watchdog takes it (Gateway {verdict or 'listening'})")


def _surface(names, st, rep, item, act):
    """vol_surfaces alone behind = the board is current, so the watchdog never walks again this session.
    run_options.sh's surface_step banks SETTLED quotes only: the 11-18 catch-up walk ran mid-session
    (23:47 SGT), wrote the done marker, the 04:30/05:30 rungs exited on it and the surface stayed a week
    behind. Re-run that step here (TradingView only, no Gateway load). rc 2 = quotes not settled yet:
    cheap (exits before the pull) and not counted against the 2 tries per session."""
    key = "surface_step"
    if not act:
        item("vol_surfaces", "due", f"{names} — --act re-runs the surface step (TradingView, no Gateway)")
        return
    if len(tries(st, key)) >= 2:
        item("vol_surfaces", "stuck", f"{names} — surface step failed twice this session "
             f"(logs/catchup_steps.log)", "claude")
        return
    holder = heavy_holder()
    if holder:
        item("vol_surfaces", "due", f"{names} — waiting for {holder} before the surface step")
        return
    rc = serial("catchup:surface_chains", [PY, str(PIPE / "engine_surface_chains.py")], STEP_TIMEOUT_MIN)
    if rc == 2:
        rep["actions"].append("engine_surface_chains.py rc=2 (quotes not settled)")
        item("vol_surfaces", "pending", f"{names} — option quotes not settled yet; the next tick retries")
        return
    note_try(st, key)
    rc2 = serial("catchup:build_vol_surfaces", [PY, str(PIPE / "build_vol_surfaces.py")], STEP_TIMEOUT_MIN)
    rep["actions"].append(f"engine_surface_chains.py rc={rc}; build_vol_surfaces.py rc={rc2}")
    subprocess.run([PY, str(PIPE / "run_status.py"), "--refresh-dates"], cwd=ROOT, env=ENV, capture_output=True)
    dates, _ = rs.dataset_dates()
    day = names.split()[-1]
    now_day = dates.get("vol_surfaces", day)
    if now_day > day:
        item("vol_surfaces", "fixed", f"vol_surfaces {day} -> {now_day} via the surface step")
    else:
        item("vol_surfaces", "stuck", f"vol_surfaces still {now_day} after the surface step "
             f"(rc {rc}/{rc2}, logs/catchup_steps.log)", "claude")


def prev_weekday(day: str) -> str:
    d = dt.date.fromisoformat(day) - dt.timedelta(days=1)
    while d.weekday() >= 5:
        d -= dt.timedelta(days=1)
    return d.isoformat()


def _generic(gen, st, rep, item, act, latest):
    calls = call_lines()
    atlas = (jread(ROOT / "atlas" / "files.json", {}) or {}).get("web_data", {})
    todo = []
    for feed, day in gen.items():
        if feed in OWN_JOB:                 # one session behind = its job has not run yet today
            two = day < prev_weekday(latest)
            ban = BAN_MARKERS.get(feed)
            if ban and ban.exists() and time.time() - ban.stat().st_mtime < 30 * 3600:
                item(feed, "pending", f"{feed} {day} — built by {OWN_JOB[feed]}; its TradingView pull hit an IP "
                     f"ban ({ban.read_text()[:16]}) — the next scheduled run retakes it, never re-run from here")
                continue
            item(feed, "stuck" if two else "pending",
                 f"{feed} {day} — built by {OWN_JOB[feed]}" + (" — 2+ sessions behind" if two else ""),
                 "claude" if two else "auto")
            continue
        steps = plan_for(feed, calls, atlas)
        key = f"rerun:{feed}"
        if feed in SESSION_GATED and steps:
            lo, hi, label = SESSION_GATED[feed]
            t = now_sgt()
            if t.weekday() >= 5 or not (lo <= t.strftime("%H:%M") <= hi):
                item(feed, "pending", f"{feed} {day} — source answers only in the {label}; "
                     f"re-run due {lo}-{hi} SGT on the next weekday window")
                continue
            key = f"rerun:{feed}:{t.date().isoformat()}:{lo}"
        if not steps:
            item(feed, "stuck", f"{feed} {day} — no scheduled writer found (atlas writers "
                 f"{(atlas.get(feed + '.json') or {}).get('writers') or []})", "claude")
        elif tries(st, key):
            item(feed, "stuck", f"{feed} {day} — re-ran {'+'.join(steps)} at {tries(st, key)[-1][11:16]}, "
                 f"still behind (logs/catchup_steps.log)", "claude")
        else:
            todo.append((feed, day, steps))
    if not todo:
        return
    if not act:
        for feed, day, steps in todo:
            item(feed, "due", f"{feed} {day} — --act re-runs {' -> '.join(steps)}")
        return
    holder = heavy_holder()
    if holder:
        for feed, day, steps in todo:
            item(feed, "due", f"{feed} {day} — waiting for {holder} before re-running {'+'.join(steps)}")
        return
    order = []                              # pipeline order, each script once
    for _, _, steps in todo:
        for s in steps:
            if s not in order:
                order.append(s)
    order.sort(key=lambda s: (JOB_SCRIPTS.index(calls[s][0]) if calls[s][0] in JOB_SCRIPTS else 99, calls[s][1]))
    for feed, _, _ in todo:
        note_try(st, f"rerun:{feed}")
    for s in order + [t for t in TAIL if t not in order and t in calls]:
        job, _, args = calls[s]
        rc = serial(f"catchup:{s[:-3]}", [PY, str(PIPE / s), *args], STEP_TIMEOUT_MIN)
        rep["actions"].append(f"{s}{' ' + ' '.join(args) if args else ''} rc={rc}")
    subprocess.run([PY, str(PIPE / "run_status.py"), "--refresh-dates"], cwd=ROOT, env=ENV, capture_output=True)
    dates, _ = rs.dataset_dates()
    for feed, day, steps in todo:
        now_day = dates.get(feed, day)
        if now_day > day:
            item(feed, "fixed", f"{feed} {day} -> {now_day} via {'+'.join(steps)}")
        else:
            item(feed, "stuck", f"{feed} still {now_day} after {'+'.join(steps)} (logs/catchup_steps.log)", "claude")


def _siblings(rep, item, session, now):
    bonds = jread(TV / "bonds-dashboard" / "web" / "data" / "run_status.json", {}) or {}
    b_asof = str(bonds.get("as_of") or "")[:10]
    due = now.weekday() in (1, 2, 3, 4, 5) and now.hour >= BONDS_DUE_SGT
    # 2026-12-03: bonds as_of = the FINRA-via-IBKR price date; finra_ibkr_job.sh (02:40 SGT, 3 retries) refuses
    # while the options walk holds options.lock. That lag follows the options walk (the watchdog's), not the 09:30 job.
    fn = (jread(TV / "bonds-dashboard" / "state" / "finra_ibkr" / "last_run.json", {}) or {}).get("nightly") or {}
    if b_asof and b_asof < session and due and fn.get("result") == "refused" and "options" in str(fn.get("why", "")):
        item("bonds", "pending", f"bonds as_of {b_asof} < {session} — the FINRA IBKR price pull was refused "
             f"({str(fn.get('at', ''))[:16]}: {str(fn.get('why', ''))[:70]}); it retakes at 02:40 SGT once the "
             f"options walk frees IBKR (never re-run the bonds build midday)")
    elif b_asof and b_asof < session and due:
        item("bonds", "stuck", f"bonds as_of {b_asof} < {session} after {BONDS_DUE_SGT}:00 SGT — the 09:30 job did not "
             f"refresh (never re-run its build midday: it overwrites the 09:30 raw)", "claude")
    elif bonds.get("warn"):
        item("bonds", "ok", f"bonds degraded: {str(bonds['warn'])[:120]}")
    rep["bonds"] = b_asof
    try:
        files = list((TV / "sg-nation-tracker" / "web" / "data").glob("*.json"))
        newest = max(files, key=lambda p: p.stat().st_mtime)
        age = (time.time() - newest.stat().st_mtime) / 86400
        rep["nation_days"] = round(age, 1)
        rep["_nation_newest"] = str(newest)
        if age > NATION_MAX_DAYS:
            item("nation", "stuck", f"nation data {age:.0f} days old (weekly job Sat 10:30 SGT)", "claude")
    except Exception:                       # noqa: BLE001
        pass


def _gate(st, rep, item, act, close_running, opt_pid) -> bool:
    """When the QA publish gate blocks on a check with a known data fix (GATE_FIXES): re-run its steps
    once per session, then build_home + qa_checks --publish-gate. True when anything ran."""
    qa = jread(ROOT / "web" / "data" / "qa_report.json", {}) or {}
    blocking = (((qa.get("summary") or {}).get("gate") or {}).get("blocking_red")) or []
    if not blocking or close_running or opt_pid:
        return False                        # nothing blocks, or the running job re-runs the gate itself
    reds: dict = {}
    for c in qa.get("checks") or []:
        if c.get("severity") == "RED":
            reds.setdefault(c.get("id"), []).append(str(c.get("verdict") or ""))
    ran = False
    for cid in blocking:
        if cid not in GATE_FIXES or not any(GATE_FIXES[cid][0] in v for v in reds.get(cid, [])):
            continue                        # no known fix: _publish reports the block for Claude
        steps, key = GATE_FIXES[cid][1], f"gatefix:{cid}"
        names = " -> ".join(s[0] for s in steps)
        if tries(st, key):
            continue                        # tried this session; _publish escalates the block
        if not act:
            item("qa_gate", "due", f"{cid} blocks publishing ({GATE_FIXES[cid][0]}) — --act re-runs {names}, "
                 f"then qa_checks")
            continue
        holder = heavy_holder()
        if holder:
            item("qa_gate", "due", f"{cid} fix waits for {holder}")
            continue
        note_try(st, key)
        ran, rcs = True, []
        for s in steps + [["build_home.py"]]:
            rc = serial(f"catchup:gate_{s[0][:-3]}", [PY, str(PIPE / s[0]), *s[1:]], STEP_TIMEOUT_MIN)
            rcs.append(f"{' '.join(s)} rc={rc}")
        qrc = serial("catchup:qa_checks", [PY, str(PIPE / "qa_checks.py"), "--publish-gate"], STEP_TIMEOUT_MIN)
        subprocess.run([PY, str(PIPE / "run_status.py"), "--refresh-dates"], cwd=ROOT, env=ENV, capture_output=True)
        rep["actions"].append(f"gate fix {cid}: " + "; ".join(rcs) + f"; qa_checks --publish-gate rc={qrc}")
        after = (((jread(ROOT / "web" / "data" / "qa_report.json", {}) or {}).get("summary") or {})
                 .get("gate") or {}).get("blocking_red") or []
        still = cid in after
        item("qa_gate", "stuck" if still else "fixed",
             f"{cid} {'still blocks publishing' if still else 'cleared'} after {names} (logs/catchup_steps.log)",
             "claude" if still else "auto")
    return ran


def _publish(st, rep, item, act, dates, latest, close_running, opt_pid):
    live = get_json(f"{SITE}/data/run_status.json?t={int(time.time())}")
    if "_error" in live:
        rep["publish"] = f"live unreachable ({live['_error']})"
        item("publish", "pending", rep["publish"])
        return
    ldates = live.get("dates") or {}
    ahead = sorted(k for k, v in dates.items() if v > str(ldates.get(k, "")))
    reasons = []
    if latest > str(live.get("latest", "")):
        reasons.append(f"site latest {live.get('latest')} < local {latest}")
    if ahead:
        reasons.append(f"{len(ahead)} feed(s) newer locally: {', '.join(ahead[:8])}")
    b_live = get_json(f"{SITE}/bonds/data/run_status.json?t={int(time.time())}")
    if rep.get("bonds") and "_error" not in b_live and str(b_live.get("as_of", ""))[:10] < rep["bonds"]:
        reasons.append(f"bonds live {str(b_live.get('as_of'))[:10]} < local {rep['bonds']}")
    nn = rep.pop("_nation_newest", None)
    if nn:
        live_b = get_bytes(f"{SITE}/nation/data/{Path(nn).name}?t={int(time.time())}")
        if live_b is not None and hashlib.md5(live_b).digest() != hashlib.md5(Path(nn).read_bytes()).digest():
            reasons.append(f"nation {Path(nn).name} differs from live")
    if not reasons:
        rep["publish"] = "live = local"
        return
    rep["publish"] = "; ".join(reasons)
    if close_running or opt_pid:
        item("publish", "pending", f"{rep['publish']} — the running {'close' if close_running else 'options'} job publishes at its end")
        return
    busy = job_procs("deploy_public.sh") + job_procs("build_public.sh")
    if busy:                                # no lock in deploy_public.sh: overlapping runs broke the site 11-21
        item("publish", "pending", f"{rep['publish']} — another deploy is running (pid {busy[0][0]}); next tick re-checks")
        return
    gate = ((jread(ROOT / "web" / "data" / "qa_report.json", {}) or {}).get("summary") or {}).get("gate") or {}
    if gate.get("blocking_red"):
        item("publish", "stuck", f"{rep['publish']} — QA gate BLOCKS on {' '.join(gate['blocking_red'])} "
             f"(a wrong-value check: fix the data, never widen PUBLISH_ADVISORY)", "claude")
        return
    past = tries(st, "publish")
    if len(past) >= PUBLISH_MAX:
        item("publish", "stuck", f"{rep['publish']} — {len(past)} publishes from here this session did not land "
             f"(logs/catchup_steps.log)", "claude")
        return
    if past and (now_sgt() - dt.datetime.fromisoformat(past[-1])).total_seconds() < PUBLISH_GAP_MIN * 60:
        item("publish", "due", f"{rep['publish']} — last publish {past[-1][11:16]}, next try after {PUBLISH_GAP_MIN} min")
        return
    if not act:
        item("publish", "due", f"{rep['publish']} — --act runs deploy_public.sh")
        return
    note_try(st, "publish")
    # DATA ONLY (2026-11-28): repairs here change data, never code, and a full build would ship whatever
    # half-finished JS/CSS a peer session has on disk (the 11-28 Financials tiles). Code ships with the
    # sessions that change it and with the close job's own publish.
    rc = run_cmd(["/bin/bash", str(ROOT / "deploy_public.sh"), "--strict", "--data-only"], "catchup:deploy",
                 DEPLOY_TIMEOUT_MIN)
    rep["actions"].append(f"deploy_public.sh --strict --data-only rc={rc}")
    time.sleep(5)
    live2 = get_json(f"{SITE}/data/run_status.json?t={int(time.time())}")
    landed = "_error" not in live2 and str(live2.get("latest", "")) >= latest and not [
        k for k, v in dates.items() if v > str((live2.get("dates") or {}).get(k, ""))]
    item("publish", "fixed" if landed else "due",
         f"deploy rc={rc}, live {'now matches local' if landed else 'still behind — retried next run'}")
    if landed:
        rep["publish"] = "live = local (published from here)"


def _escalate(st, rep, now):
    need = [i for i in rep["items"] if i["owner"] == "claude" and i["status"] == "stuck"]
    if need:
        st["needs_claude_since"] = st.get("needs_claude_since") or now.isoformat(timespec="seconds")
        age_h = (now - dt.datetime.fromisoformat(st["needs_claude_since"])).total_seconds() / 3600
        if age_h >= CLAUDE_STALE_H:
            notify("Cockpit catch-up needs a Claude session",
                   f"{len(need)} issue(s) unresolved for {age_h:.0f} h: " + "; ".join(i["detail"] for i in need)[:600],
                   key=f"catchup_claude_{rep['session']}", dedupe_min=1440)
    else:
        st["needs_claude_since"] = None
    ny_day = dt.datetime.now(NY).strftime("%Y-%m-%d")
    watchdog_said = any(RUN_STATE.glob(f"watchdog_gw_*_{ny_day}.said"))
    for i in rep["items"]:
        if i["owner"] == "owner" and i["status"] == "owner":
            if i["feed"] == "options" and watchdog_said:
                continue                    # the watchdog already pushed this Gateway state today
            notify("Cockpit: your action needed", i["detail"][:600],
                   key=f"catchup_owner_{i['feed']}_{rep['session']}", dedupe_min=720)


# ------------------------------------------------------------------ CLI

def verdict_line(rep: dict) -> str:
    stuck = [i for i in rep.get("items", []) if i["status"] not in ("ok", "pending", "fixed")]
    age = ""
    try:
        age = f" ({(now_sgt() - dt.datetime.fromisoformat(rep['checked'])).total_seconds() / 60:.0f} min ago)"
    except Exception:                       # noqa: BLE001
        pass
    head = f"{rep.get('verdict', '?')} session {rep.get('session')} checked {str(rep.get('checked', ''))[11:16]}{age}"
    if not stuck:
        b = rep.get("behind") or {}
        return head + (f" — behind (handled): {', '.join(b)}" if b else " — all feeds current") + \
            f"; publish: {rep.get('publish') or '?'}"
    return head + " — " + " | ".join(f"[{i['owner']}] {i['detail']}" for i in stuck)


def print_report(rep: dict):
    print(f"CATCHUP {rep['checked'][:16].replace('T', ' ')} SGT  session {rep['session']}  [{rep['verdict']}]"
          f"  ({rep['took_s']} s)")
    b = rep["behind"]
    print(f"behind ({len(b)}): " + (", ".join(f"{k} {v}" for k, v in b.items()) or "none"))
    for i in rep["items"]:
        print(f"  {i['feed']:<10} {i['status']:<8} {i['detail']}" + (f"  -> {i['owner']}" if i["owner"] != "auto" else ""))
    print(f"publish: {rep.get('publish')}")
    print(f"bonds {rep.get('bonds') or '?'} · nation {rep.get('nation_days', '?')} days old")
    print("actions: " + ("; ".join(rep["actions"]) or "none"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cockpit catchup", description=__doc__.split("\n")[0])
    ap.add_argument("--act", action="store_true", help="run the remedies (the launchd job uses this)")
    ap.add_argument("--verdict", action="store_true", help="one line from the last --act run")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--quiet", action="store_true", help="print one verdict line (the launchd job)")
    a = ap.parse_args(list(argv or []))
    if a.verdict:
        rep = jread(STATE)
        if not rep:
            print("no catch-up run recorded yet (state/catchup.json)")
            return 1
        print(verdict_line(rep))
        return 0 if rep.get("verdict") in ("OK", "FIXED", "PENDING") else 1
    if a.act:
        RUN_STATE.mkdir(parents=True, exist_ok=True)
        fd = os.open(LOCK, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("catchup: another --act run holds the lock — exiting")
            return 0
    rep = check(a.act)
    if a.json:
        print(json.dumps(rep, indent=1))
    elif a.quiet:
        print(f"{now_sgt():%Y-%m-%d %H:%M} {verdict_line(rep)}")
    else:
        print_report(rep)
    if a.act:                               # launchd: a pending verdict is normal, not a job failure
        return 0
    return 0 if rep["verdict"] in ("OK", "FIXED") else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
