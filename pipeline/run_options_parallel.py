"""Parallel driver for engine_options_ibkr: run N fetch-only workers over disjoint
symbol slices (shared IBKR line budget), merge their checkpoints, then assemble once.

~3x faster than the single-process engine on the no-OPRA-quote wait bottleneck.
Usage: python3 run_options_parallel.py [N]   (default N=3, BATCH auto = ~75/N lines)
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config

PY = "/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
ENGINE = str(Path(__file__).resolve().parent / "engine_options_ibkr.py")
MAIN_CK = config.DATA_DIR / "options_ibkr_checkpoint.json"
OI_SNAPSHOT = config.DATA_DIR / "oi_snapshot.json"

_nums = [a for a in sys.argv[1:] if a.isdigit()]
_modes = [a[2:] for a in sys.argv[1:] if a in ("--fast", "--full", "--auto")]
N = int(_nums[0]) if _nums else 3
MODE = _modes[0] if _modes else "auto"
# In-flight budget (lowered 2026-10-13, was 75 lines / cap 100). The account takes ~100
# simultaneous API requests across ALL clients, and the old budget spent 99 of them on this
# walk alone — nothing left for gateway_watch.py's probe (3 requests each time the watchdog
# looks) or any other client on the same login. Four sessions running (10-09, 10-12, 10-13
# twice) the Gateway answered one-at-a-time requests cleanly for 30 min (IV history, secdef
# probe 20/20 under 1 s) and then stopped answering contract lookups 5-15 min into this walk.
# UPDATE 2026-10-14: the stalls were the Gateway's 768 MB Java heap, not the request count (at 4096 MB the
# first FULL walk since 09-15 finished at cap 60, 104 min). Back up to 66 lines / cap 90 — near the 75/99
# that walked cleanly 09-01..09-04, with 10 left for the watch probe and any other client on the login:
# 3 workers x (22 md + 7 qualify + 1 probe) = 90; mop-up 53 + 36 + 1.
LINES = int(os.environ.get("IBKR_OPT_LINES", "66"))      # md lines across all workers
CAP = int(os.environ.get("IBKR_OPT_INFLIGHT_CAP", "90"))   # this walk's share of the ~100 the account takes
BATCH = max(15, LINES // N)                    # md lines per worker per batch
# Qualify burst per worker: whatever the cap leaves after every worker's md lines
# and one probe line each, so the account-wide worst case stays <= CAP (owner, 2026-09-16).
QCHUNK = max(4, (CAP - N * BATCH - N) // N)
INFLIGHT = N * (BATCH + QCHUNK + 1)


def good(v):
    return isinstance(v, dict) and not v.get("no_chain") and "error" not in v


def decide_fast(as_of):
    """auto: FULL (IV + OI books) on the FIRST walk of each session, FAST (today's IV, OI
    carried forward) on every later walk of the same session.

    History. Until 2026-10-13 auto went FULL only once the snapshot was older than
    six days, and that rule locked itself in: the snapshot aged out on 09-22, every
    run since was FULL, none finished, so the snapshot never refreshed — the whole options
    family sat at 09-15 for 19 sessions. The cause was the Gateway, not the rule: it ran
    with a 768 MB Java heap, and a FULL walk grows it past 2.5 GB (measured 10-14: 173 MB ->
    2,756 MB in 43 min), so every walk stalled 5-15 min in. At 4096 MB (owner, 10-14) the
    first FULL walk since 09-15 finished: 409 chains, OI snapshot rewritten. With OI books
    now affordable they are fetched every session, so oi.json is as current as the rest of
    the board (a FAST run dates oi.json by the snapshot it carries, which the badge then
    shows as behind). One FULL try per session: if it does not finish, the remaining rungs
    run FAST — a FULL assemble must never run over a checkpoint FAST chains have topped up,
    and FULL never follows FAST because the try marker is written before the first walk.
    """
    if MODE == "fast":
        return True
    tried = config.DATA_DIR / "run_state" / f"options_full_tried_{as_of}"
    if MODE == "full":
        # A forced FULL (the watchdog's OI catch-up, or a hand-run) is this session's FULL
        # try too: mark it, so the auto rungs of the same panel session do not walk FULL a
        # second time after it lands (2026-11-12).
        tried.parent.mkdir(parents=True, exist_ok=True)
        tried.write_text(time.strftime("%Y-%m-%d %H:%M:%S") + " (forced)")
        return False
    if not OI_SNAPSHOT.exists():
        return False
    snap = snapshot_as_of()
    held = snapshot_symbols()
    if snap and snap >= as_of and held < OI_SNAPSHOT_MIN:
        # 2026-11-19: a 0-symbol snapshot dated 11-18 turned every later rung FAST with nothing
        # to carry forward. A thin snapshot does not count as carrying the session.
        print(f"OI snapshot dated {snap} holds only {held} symbols — not trusted", flush=True)
    elif snap and snap >= as_of:
        print(f"OI snapshot already carries {snap} — FAST, a FULL walk would add nothing", flush=True)
        return True
    if tried.exists():
        print(f"a FULL walk was already tried for session {as_of} ({tried.read_text().strip()}) "
              f"— FAST this time, OI carried forward", flush=True)
        return True
    tried.parent.mkdir(parents=True, exist_ok=True)
    tried.write_text(time.strftime("%Y-%m-%d %H:%M:%S"))
    return False


OI_SNAPSHOT_MIN = 100   # same floor engine_options_ibkr.write_oi_snapshot applies


def snapshot_symbols():
    try:
        return len(json.loads(OI_SNAPSHOT.read_text()).get("symbols") or {})
    except Exception:                    # noqa: BLE001
        return 0


def snapshot_as_of():
    try:
        return str(json.loads(OI_SNAPSHOT.read_text()).get("as_of") or "")[:10] or None
    except Exception:                    # noqa: BLE001
        return None


def panel_as_of():
    return json.loads(config.META_JSON.read_text())["as_of"]


# Exit code for "the panel rolled to a new session while the workers walked" — run_options.sh
# re-runs this driver once on it (2026-11-12).
ROLLED_RC = 75


def main():
    as_of = panel_as_of()
    fast = decide_fast(as_of)
    print(f"mode: {'FAST (IV only, OI carried forward)' if fast else 'FULL (IV + OI books)'}"
          f"  [{MODE}]", flush=True)
    base = json.loads(MAIN_CK.read_text()) if MAIN_CK.exists() else {}
    if base.get("as_of") != as_of:      # day rolled over -> stale checkpoint is useless
        print(f"checkpoint as_of {base.get('as_of')} != meta {as_of}; starting fresh",
              flush=True)
        base = {"as_of": as_of, "live_options": None,
                "spots": {}, "ivs": {}, "chains": {}}
    # Checkpoint provenance (2026-11-12). FAST chains carry no OI books, so a FULL walk that
    # resumed a FAST-built checkpoint would skip those names as "done" and then write an OI
    # snapshot from chains that never fetched OI. A FULL walk keeps banked chains only when a
    # FULL walk banked them; anything else ("fast", "mixed", untagged) is dropped first.
    if not fast and base.get("chains") and base.get("mode") != "full":
        print(f"FULL walk over a checkpoint built {base.get('mode') or 'untagged'} — dropping its "
              f"{len(base['chains'])} chains (FAST chains carry no OI books)", flush=True)
        base["chains"] = {}
    if not fast:
        base["mode"] = "full"
    else:
        base["mode"] = "mixed" if (base.get("mode") == "full" and base["chains"]) else "fast"
    us_done = sum(1 for s, v in base["chains"].items() if "." not in s and good(v))
    print(f"seed: {us_done} US good, {len(base.get('spots', {}))} spots cached | "
          f"launching {N} workers, BATCH={BATCH}", flush=True)
    print(f"in-flight budget: {N} workers x ({BATCH} md lines + {QCHUNK} qualify + 1 probe) = "
          f"{INFLIGHT} <= cap {CAP}", flush=True)
    if INFLIGHT > CAP:
        sys.exit(f"ABORT: in-flight budget {INFLIGHT} exceeds cap {CAP} — lower IBKR_OPT_LINES or N")

    logs, procs = [], []
    for i in range(N):
        wf = config.DATA_DIR / f"options_ibkr_worker{i}.json"
        wf.write_text(json.dumps(base))          # seed each worker from main
        env = {**os.environ,
               "IBKR_OPT_WORKERS": str(N), "IBKR_OPT_WORKER": str(i),
               "IBKR_OPT_CLIENTID": str(20 + i),
               "IBKR_OPT_CKPT": wf.name, "IBKR_OPT_BATCH": str(BATCH),
               "IBKR_OPT_QCHUNK": str(QCHUNK),
               "IBKR_OPT_FAST": "1" if fast else "0"}
        log = open(f"/tmp/opt_worker{i}.log", "w")
        logs.append(log.name)
        procs.append(subprocess.Popen([PY, ENGINE], env=env,
                                      stdout=log, stderr=subprocess.STDOUT))
        time.sleep(6)                            # stagger connect/qualify storms
    print(f"workers launched (logs: {logs})", flush=True)

    while any(p.poll() is None for p in procs):
        time.sleep(30)
    codes = [p.returncode for p in procs]
    print(f"workers exited: {codes}", flush=True)

    # Session roll (2026-11-12). The board is dated by the panel, and the close job rolls the
    # panel mid-morning. On 11-12 a FAST walk decided against panel 11-10 at 06:37, the close job
    # rolled it to 11-11 while the workers ran, and the mop-up below then re-walked all 464 names
    # for 11-11 in FAST mode (2.5 h) and stamped 11-11 with OI carried from 11-10: "oi stranded".
    # Stop instead; run_options.sh re-runs this driver, which decides again for the new session.
    now_as_of = panel_as_of()
    if now_as_of != as_of:
        print(f"SESSION ROLLED mid-walk: panel {as_of} -> {now_as_of} while the workers ran — "
              f"exit {ROLLED_RC}, run_options.sh re-runs for {now_as_of}", flush=True)
        for i in range(N):
            (config.DATA_DIR / f"options_ibkr_worker{i}.json").unlink(missing_ok=True)
        return ROLLED_RC

    # merge worker chains into `base` (correct as_of) so the assembly run's
    # load_ckpt keeps them instead of discarding on an as_of mismatch.
    merged = base
    merged["as_of"] = as_of
    added = 0
    for i in range(N):
        wck = json.loads((config.DATA_DIR / f"options_ibkr_worker{i}.json").read_text())
        for s, v in wck["chains"].items():
            if good(v) and not good(merged["chains"].get(s)):
                merged["chains"][s] = v
                added += 1
        merged.setdefault("spots", {}).update(wck.get("spots", {}))
        merged.setdefault("ivs", {}).update(wck.get("ivs", {}))
    MAIN_CK.write_text(json.dumps(merged, separators=(",", ":")))
    us_final = sum(1 for s, v in merged["chains"].items() if "." not in s and good(v))
    print(f"merged: +{added} chains, {us_final} US good total -> assembling", flush=True)

    # final pass in normal mode: main ckpt has everything -> mops up leftovers + assembles.
    # IBKR_OPT_FAST must match the workers so assembly does the OI carry-forward (fast)
    # or writes a fresh OI snapshot (full).
    # The mop-up pass is ONE process, so it may use the whole cap: md lines + qualify
    # burst + 1 probe = CAP (the engine's own defaults also satisfy this).
    F_BATCH = min(75, max(15, (CAP - 1) * 3 // 5))
    F_QCHUNK = max(4, CAP - 1 - F_BATCH)
    print(f"mop-up budget: {F_BATCH} md lines + {F_QCHUNK} qualify + 1 probe = "
          f"{F_BATCH + F_QCHUNK + 1} <= cap {CAP}", flush=True)
    r = subprocess.run([PY, ENGINE],
                       env={**os.environ, "IBKR_OPT_FAST": "1" if fast else "0",
                            "IBKR_OPT_BATCH": str(F_BATCH),
                            "IBKR_OPT_QCHUNK": str(F_QCHUNK)})
    for i in range(N):                           # tidy worker checkpoints
        (config.DATA_DIR / f"options_ibkr_worker{i}.json").unlink(missing_ok=True)
    release_void_full_try(as_of, fast, r.returncode)
    return r.returncode


def release_void_full_try(as_of, fast, rc):
    """A FULL try that banked no chain at all does not count as the session's one try.

    2026-10-15 23:35 SGT: the Gateway was connected but its US farms were not, the FULL walk
    banked 0 chains, and the marker it had written sent every later rung FAST — the 05:30
    rung succeeded and dated oi.json by the 10-13 snapshot it carried ("oi stranded").
    With nothing in the checkpoint there is no FAST-topped checkpoint for a FULL assemble to
    run over, so the next rung may safely try FULL again."""
    if fast or MODE != "auto" or rc == 0:
        return
    ck = json.loads(MAIN_CK.read_text()) if MAIN_CK.exists() else {}
    banked = sum(1 for s, v in ck.get("chains", {}).items() if "." not in s and good(v))
    if ck.get("as_of") == as_of and banked:
        return
    tried = config.DATA_DIR / "run_state" / f"options_full_tried_{as_of}"
    if tried.exists():
        tried.unlink()
        print(f"FULL walk banked 0 chains — try marker for session {as_of} released, "
              f"the next rung tries FULL again", flush=True)


if __name__ == "__main__":
    sys.exit(main())
