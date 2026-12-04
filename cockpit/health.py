"""health.py — `cockpit health`: turns the platform's own signals into a short
list of GREEN/AMBER/RED checks and, on request, a phone push — so a stopped
Gateway, a stuck deploy-hold or a filling web/data/*.json is caught by the
machine, not by the owner opening a dashboard tab (lane B-C, 2026-09-25).

WHY THIS EXISTS. `cockpit brief`/`status` (ops_status.py) are built for a
Claude session to read: prose lines, no persisted history, no severity
contract a script could act on. This module adds the missing piece — a
`collect() -> {generated_at, overall, checks: [{id, level, summary}, ...]}`
document, written to state/health.json every run (the previous run rotates to
state/health.prev.json), so:
  * `--notify` can push ONE grouped message for checks that got WORSE since
    the last run (never a steady-state RED repeated every 30 minutes), and
  * cockpit/serve_routes.py can feed a `/health` board without recomputing
    from scratch on every page load.

REUSE, not reimplementation. Every check that ops_status.py already computes
correctly is called through, not copied: `next_fire`/`group_status` (job vs
cadence), `summarize_qa` (QA counts), `_gateway_section` (the port-vs-cached-
verdict reconciliation), `wrangler_expiry_from_text` (the one wrangler field
this platform is allowed to read), and `_safe_read_json`/`_safe_read_text`
(size-capped, never-raises file reads). The handful of underscore-prefixed
names are pulled in deliberately — ops_status.py is one of the four modules
this lane was told to reuse, and "gateway reconciliation" has no public
equivalent — rather than re-deriving the same logic a second time. What is
genuinely NEW here is severity: ops_status's own `_publish_section` always
returns "green" (it's a report, not an alarm); this module is the one that
decides a stale `.deploy-hold` or an expired wrangler login is worth flagging.

FRESHNESS, in US TRADING SESSIONS. `sessions_behind(latest, today)` counts
NYSE sessions strictly between the close job's `latest` date and today,
against a hardcoded 2026-2027 holiday list (the brief's own scope — extend
NYS_HOLIDAYS when the exchange publishes 2028's schedule; dates past 2027
simply lose holiday-awareness and fall back to Mon-Fri). A weekend `today`
always reports GREEN regardless of the count — Saturday/Sunday are not
sessions, so "behind" never fires purely because the job hasn't run yet
that morning. RED only when more than one full session has been missed.

USAGE
  python3 -m cockpit.health                 # one-screen board, exit 0/1/2
  python3 -m cockpit.health --json          # the full health.json document
  python3 -m cockpit.health --digest        # <=12 lines, verdict first
  python3 -m cockpit.health --notify        # push iff something got WORSE
  python3 -m cockpit.health --live          # + cockpit.deploy.verify(retries=1)
  from cockpit.health import collect; collect()["overall"]

RULES (each one is load-bearing — read before changing)
1. Read-only except for state/health.json + state/health.prev.json (and the
   dedupe bookkeeping notify.send already owns). Never starts/stops a job,
   the Gateway, or a deploy. `--live` only ever GETs the public site.
2. Never raises: every check is wrapped by its own I/O so one missing file
   degrades that one check to AMBER, never crashes the run (same contract
   ops_status.py already holds itself to).
3. Never prints a secret VALUE — only whether CLOUDFLARE_API_TOKEN exists as
   an env KEY (settings.load_env's own contract).
4. `--notify` is worse-only and deduped: a check that stayed RED across two
   runs pushes nothing; one that went GREEN->RED does, at most once per 12h
   per the set of checks that worsened (notify.send's own `key`+`dedupe`).
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from cockpit import notify
from cockpit import ops_status as ops
from cockpit.settings import ROOT, STATE_DIR, LOGS_DIR, WEB_DATA_DIR, load_env

HEALTH_FILE = STATE_DIR / "health.json"
HEALTH_PREV_FILE = STATE_DIR / "health.prev.json"
WRANGLER_TOML = Path.home() / "Library" / "Preferences" / ".wrangler" / "config" / "default.toml"

LEVEL_RANK = {"GREEN": 0, "AMBER": 1, "RED": 2}

# NYSE 2026-2027 holiday schedule (the exchange's own "observed" rule: a
# Saturday holiday moves to the preceding Friday, a Sunday holiday to the
# following Monday). Scoped to what the brief asks for; is_trading_session()
# degrades gracefully (Mon-Fri only) past 2027 rather than raising.
NYSE_HOLIDAYS = frozenset({
    # 2026
    date(2026, 1, 1), date(2026, 1, 19), date(2026, 2, 16), date(2026, 4, 3),
    date(2026, 5, 25), date(2026, 6, 19), date(2026, 7, 3), date(2026, 9, 7),
    date(2026, 11, 26), date(2026, 12, 25),
    # 2027
    date(2027, 1, 1), date(2027, 1, 18), date(2027, 2, 15), date(2027, 3, 26),
    date(2027, 5, 31), date(2027, 6, 18), date(2027, 7, 5), date(2027, 9, 6),
    date(2027, 11, 25), date(2027, 12, 24),
})


def _bump(cur: str, new: str) -> str:
    return new if LEVEL_RANK[new] > LEVEL_RANK[cur] else cur


# ==========================================================================
# Pure helpers — no filesystem, no subprocess. Unit-tested directly.
# ==========================================================================

def is_trading_session(d: date) -> bool:
    """Mon-Fri and not an NYSE holiday. `d` past 2027 is weekday-only."""
    return d.weekday() < 5 and d not in NYSE_HOLIDAYS


def sessions_behind(latest: date, today: date) -> int:
    """NYSE sessions strictly between `latest` (exclusive) and `today`
    (exclusive) — i.e. sessions that should already have posted but haven't.
    Right after a healthy morning close run, `latest` == today's previous
    session and this is 0; checked before that run it is 1 (not yet late);
    only a genuinely stuck pipeline reaches 2+."""
    if latest >= today:
        return 0
    n = 0
    d = latest + timedelta(days=1)
    while d < today:
        if is_trading_session(d):
            n += 1
        d += timedelta(days=1)
    return n


def freshness_level(latest: date | None, today: date) -> tuple[str, int | None]:
    """(level, sessions_behind). Weekends never alert, regardless of count —
    Saturday/Sunday are not sessions, so nothing is expected to have moved."""
    if latest is None:
        return "AMBER", None
    if today.weekday() >= 5:
        return "GREEN", sessions_behind(latest, today)
    behind = sessions_behind(latest, today)
    if behind == 0:
        return "GREEN", behind
    if behind == 1:
        return "AMBER", behind
    return "RED", behind


def hold_level(exists: bool, age_hours: float) -> str:
    if not exists:
        return "GREEN"
    return "RED" if age_hours > 24 else "AMBER"


def size_level(mib: float) -> str:
    if mib >= 24.5:
        return "RED"
    if mib >= 22.0:
        return "AMBER"
    return "GREEN"


def disk_level(free_gb: float) -> str:
    if free_gb < 5:
        return "RED"
    if free_gb < 15:
        return "AMBER"
    return "GREEN"


def wrangler_level(delta_min: float | None) -> str:
    """delta_min is minutes until expiry (negative = already expired), or
    None when the field could not be read at all. No RED here — the brief
    gives this check no RED threshold, and an expired interactive OAuth
    login is a known, already-tracked, non-urgent condition (M2)."""
    if delta_min is not None and delta_min >= 0:
        return "GREEN"
    return "AMBER"


def qa_red_ids(qa_checks: list) -> set:
    return {c.get("id") for c in (qa_checks or []) if c.get("severity") == "RED" and c.get("id")}


def notify_failures(lines: list, now: datetime, window_hours: int = 24) -> list:
    """Parsed notify.log JSON lines (as text) -> short strings for the ones
    that actually failed (not 'disabled'/'deduped', which are deliberate)
    within the trailing window. Pure over an already-tailed line list."""
    cutoff = now.astimezone(timezone.utc) - timedelta(hours=window_hours)
    out = []
    for ln in lines:
        try:
            d = json.loads(ln)
        except Exception:
            continue
        result = str(d.get("result", ""))
        if not (result.startswith("error") or result.startswith("http-") or result == "no-topic"):
            continue
        ts_dt = None
        try:
            ts_dt = datetime.fromisoformat(d.get("ts"))
        except Exception:
            pass
        if ts_dt is None or ts_dt.astimezone(timezone.utc) >= cutoff:
            out.append(f"{(d.get('ts') or '?')[11:16]} {result}")
    return out


def worse_transitions(prev_checks: list, cur_checks: list) -> list:
    """Checks whose level RANKS HIGHER now than last run. A check id absent
    from `prev_checks` is treated as having been GREEN (so a brand-new check
    that starts RED still counts as worse — never silently swallowed)."""
    prev_levels = {c.get("id"): c.get("level", "GREEN") for c in (prev_checks or [])}
    out = []
    for c in cur_checks:
        old = prev_levels.get(c["id"], "GREEN")
        if LEVEL_RANK.get(c["level"], 0) > LEVEL_RANK.get(old, 0):
            out.append(c)
    return out


def digest_lines(doc: dict, max_lines: int = 12) -> list:
    """<=max_lines: verdict first, then every non-GREEN check, or a single
    'all else green' line when there is nothing else to say."""
    lines = [f"COCKPIT HEALTH  {doc.get('generated_at', '?')}  [{doc.get('overall', '?')}]"]
    non_green = [c for c in doc.get("checks", []) if c.get("level") != "GREEN"]
    if not non_green:
        lines.append("all else green")
    else:
        for c in non_green:
            lines.append(f"{c['level']:<5} {c['id']}: {c['summary']}")
    return lines[:max_lines]


# ==========================================================================
# I/O wrappers — one per check. Each degrades to AMBER on its own, never
# raises out of collect().
# ==========================================================================

def check_jobs(now: datetime) -> list:
    out = []
    for name in ops.GROUP_ORDER:
        try:
            sev, note, nf = ops.group_status(name, now)
        except Exception as e:  # noqa: BLE001 - one broken group must not sink collect()
            out.append({"id": f"job.{name}", "level": "AMBER", "summary": f"status error: {e}"})
            continue
        if nf:
            nf_txt = f"next {ops._fmt_dt(nf)} SGT"
        else:
            nf_txt = "condition-triggered" if ops.GROUPS[name].get("daemon") else "next ?"
        out.append({"id": f"job.{name}", "level": sev.upper(), "summary": f"{note}  ({nf_txt})"})
    return out


def check_qa(prev_red_ids: set) -> tuple:
    doc, err = ops._safe_read_json(WEB_DATA_DIR / "qa_report.json")
    if not doc:
        return {"id": "qa", "level": "AMBER", "summary": f"qa_report.json {err}"}, set()
    q = ops.summarize_qa(doc)
    red_ids = qa_red_ids(doc.get("checks"))
    level = "RED" if q["red"] else ("AMBER" if q["amber"] else "GREEN")
    summary = f"QA red={q['red']} amber={q['amber']} ok={q['ok']} (of {q['checks_run']}) as_of={q['as_of']}"
    gate = (doc.get("summary") or {}).get("gate") or {}
    if gate:
        summary += f" publish_gate={gate['verdict']}"
        if gate.get("blocking_red"):
            summary += f"[{' '.join(gate['blocking_red'])}]"
    new_red = sorted(red_ids - prev_red_ids)
    if new_red:
        summary += f" — NEW red: {','.join(new_red[:6])}"
    return {"id": "qa", "level": level, "summary": summary}, red_ids


def check_gateway(now: datetime) -> dict:
    sev, note = ops._gateway_section(now)
    return {"id": "gateway", "level": sev.upper(), "summary": note}


def check_freshness(now: datetime) -> dict:
    doc, err = ops._safe_read_json(ops.GROUPS["close"]["status_file"])
    if not doc:
        return {"id": "freshness", "level": "AMBER", "summary": f"run_status.json {err}"}
    latest_str = doc.get("latest")
    latest = None
    if latest_str:
        try:
            latest = datetime.strptime(str(latest_str)[:10], "%Y-%m-%d").date()
        except ValueError:
            latest = None
    level, behind = freshness_level(latest, now.date())
    if latest is None:
        return {"id": "freshness", "level": level, "summary": "no usable 'latest' date in run_status.json"}
    if now.date().weekday() >= 5:
        return {"id": "freshness", "level": level, "summary": f"weekend — latest={latest} ({behind} session(s) behind, not alerted)"}
    return {"id": "freshness", "level": level, "summary": f"latest={latest} — {behind} US trading session(s) behind"}


def check_deploy_hold(path: Path = ROOT / ".deploy-hold", now: datetime | None = None) -> dict:
    if not path.exists():
        return {"id": "deploy_hold", "level": "GREEN", "summary": "no .deploy-hold"}
    ref = (now or datetime.now(timezone.utc)).astimezone(timezone.utc).timestamp()
    age_h = max(0.0, (ref - path.stat().st_mtime) / 3600)
    return {"id": "deploy_hold", "level": hold_level(True, age_h), "summary": f".deploy-hold present, {age_h:.1f}h old"}


def check_publish_credentials(now: datetime) -> dict:
    wtext = ops._safe_read_text(WRANGLER_TOML, max_bytes=20_000)
    expiry = ops.wrangler_expiry_from_text(wtext)
    cf_present = "CLOUDFLARE_API_TOKEN" in load_env()
    delta_min = None
    note = "no wrangler config found"
    if expiry:
        try:
            exp_dt = datetime.fromisoformat(expiry.replace("Z", "+00:00"))
            delta_min = (exp_dt - now.astimezone(timezone.utc)).total_seconds() / 60
            note = f"valid {delta_min:.0f}m" if delta_min >= 0 else f"EXPIRED {-delta_min:.0f}m ago"
        except Exception:
            delta_min, note = None, "expiration_time unparseable"
    level = wrangler_level(delta_min)
    return {"id": "publish_credentials", "level": level,
            "summary": f"wrangler={note} CLOUDFLARE_API_TOKEN_in_env={'yes' if cf_present else 'no'}"}


def check_data_size(data_dir: Path = WEB_DATA_DIR) -> dict:
    biggest_path, biggest_mib = None, 0.0
    for p in data_dir.glob("**/*.json"):
        try:
            mib = p.stat().st_size / (1024 * 1024)
        except OSError:
            continue
        if mib > biggest_mib:
            biggest_path, biggest_mib = p, mib
    if biggest_path is None:
        return {"id": "data_size", "level": "AMBER", "summary": f"no *.json under {data_dir}"}
    try:
        rel = biggest_path.relative_to(ROOT)
    except ValueError:
        rel = biggest_path
    return {"id": "data_size", "level": size_level(biggest_mib),
            "summary": f"largest {rel} = {biggest_mib:.1f} MiB (AMBER>=22, RED>=24.5, Pages rejects >25)"}


def check_disk_free(path: Path = ROOT) -> dict:
    _total, _used, free = shutil.disk_usage(path)
    free_gb = free / (1024 ** 3)
    return {"id": "disk_free", "level": disk_level(free_gb), "summary": f"{free_gb:.1f} GB free"}


def check_notify_log(now: datetime) -> dict:
    path = LOGS_DIR / "notify.log"
    if not path.exists():
        return {"id": "notify_log", "level": "GREEN", "summary": "no notify.log yet"}
    fails = notify_failures(ops.tail_lines(str(path), 50), now)
    if not fails:
        return {"id": "notify_log", "level": "GREEN", "summary": "no push failures in the last 24h"}
    return {"id": "notify_log", "level": "AMBER",
            "summary": f"{len(fails)} push failure(s) in 24h: " + "; ".join(fails[:3])}


def check_deploy_verify() -> dict:
    from cockpit import deploy as deploy_mod
    try:
        rc, rows = deploy_mod.verify(retries=1)
    except Exception as e:  # noqa: BLE001 - --live must degrade, never crash the run
        return {"id": "deploy_verify", "level": "AMBER", "summary": f"verify error: {e}"}
    if rc == 0:
        return {"id": "deploy_verify", "level": "GREEN", "summary": f"live matches local ({len(rows)} asset(s))"}
    bad = [r["asset"] for r in rows if r.get("live_v") != r.get("local_v") or r.get("md5_match") is False]
    return {"id": "deploy_verify", "level": "RED", "summary": f"live MISMATCH: {', '.join(bad[:5]) or 'see rows'}"}


# ==========================================================================
# Assembly, persistence, notify, CLI
# ==========================================================================

def load_prev() -> dict:
    doc, _err = ops._safe_read_json(HEALTH_FILE)
    return doc or {}


def collect(prev: dict | None = None, live: bool = False, now: datetime | None = None) -> dict:
    """One run's worth of checks. `prev` is the last run's health.json
    (pass {} for a clean first run); read once by the caller so both the QA
    new-red diff and the notify worse-only diff see the same snapshot."""
    prev = prev or {}
    now = now or datetime.now(ops.SGT)
    prev_red_ids = set(prev.get("qa_red_ids") or [])

    checks = check_jobs(now)
    qa_check, red_ids = check_qa(prev_red_ids)
    checks.append(qa_check)
    checks.append(check_gateway(now))
    checks.append(check_freshness(now))
    checks.append(check_deploy_hold(now=now))
    checks.append(check_publish_credentials(now))
    checks.append(check_data_size())
    checks.append(check_disk_free())
    checks.append(check_notify_log(now))
    if live:
        checks.append(check_deploy_verify())

    overall = "GREEN"
    for c in checks:
        overall = _bump(overall, c["level"])

    return {
        "generated_at": now.isoformat(timespec="seconds"),
        "overall": overall,
        "checks": checks,
        "qa_red_ids": sorted(red_ids),
    }


def write(doc: dict) -> None:
    """Atomic write of state/health.json; the file it replaces (if any)
    rotates to state/health.prev.json first, so the NEXT run's `load_prev()`
    sees this run, not itself."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    if HEALTH_FILE.exists():
        try:
            HEALTH_PREV_FILE.write_text(HEALTH_FILE.read_text(encoding="utf-8"), encoding="utf-8")
        except OSError:
            pass
    tmp = HEALTH_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    tmp.replace(HEALTH_FILE)


_DEDUPE_MIN = 12 * 60


def notify_worse(cur_doc: dict, prev_doc: dict) -> bool:
    """Push ONE grouped message iff something got worse since `prev_doc`.
    Never raises (notify.send's own contract); returns whether it pushed."""
    worse = worse_transitions(prev_doc.get("checks"), cur_doc["checks"])
    if not worse:
        return False
    title = f"Cockpit health: {cur_doc['overall']}"
    msg = "\n".join(f"{c['level']} {c['id']}: {c['summary']}" for c in worse)
    critical = any(c["level"] == "RED" for c in worse)
    key = "health:" + ",".join(sorted(c["id"] for c in worse))
    return notify.send(title, msg, key=key, dedupe=_DEDUPE_MIN, critical=critical,
                        tags="rotating_light" if critical else "warning")


def health_main(argv=None) -> int:
    argv = list(argv if argv is not None else [])
    ap = argparse.ArgumentParser(prog="cockpit health", description="platform self-check: GREEN/AMBER/RED per area")
    ap.add_argument("--json", action="store_true", help="print the full health.json document")
    ap.add_argument("--live", action="store_true", help="also run cockpit.deploy.verify(retries=1) (network)")
    ap.add_argument("--notify", action="store_true", help="push a phone alert iff something got worse")
    ap.add_argument("--digest", action="store_true", help="<=12 lines: verdict + non-GREEN checks")
    args = ap.parse_args(argv)

    prev_doc = load_prev()
    doc = collect(prev=prev_doc, live=args.live)
    write(doc)

    if args.notify:
        notify_worse(doc, prev_doc)

    if args.digest:
        for line in digest_lines(doc):
            print(line)
    elif args.json:
        print(json.dumps(doc, indent=2))
    else:
        print(f"COCKPIT HEALTH  {doc['generated_at']}  [{doc['overall']}]")
        for c in doc["checks"]:
            print(f"{c['level']:<5} {c['id']:<22} {c['summary']}")

    return {"GREEN": 0, "AMBER": 1, "RED": 2}[doc["overall"]]


if __name__ == "__main__":
    sys.exit(health_main(sys.argv[1:]))
