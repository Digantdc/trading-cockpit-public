"""runner.py — reads pipeline.toml and runs a scheduled group.

STRANGLER PATTERN (plan step B2). This never replaces a legacy run_*.sh /
pipeline/*.py script. It launches the SAME argv pipeline.toml declares, adding:
ledger rows (cockpit/ledger.py), per-stage logs, a timeout the legacy scripts
never had, resource caps (one real IB Gateway, a memory-bound CPU pool, a
network pool), a qa-gate primitive, and one ntfy push per failed/blocked run.

USAGE
  python3 -m cockpit.runner run <group> [--dry-run] [--only ID] [--from ID]
                                          [--max-parallel N] [--trigger TEXT]
  python3 -m cockpit.runner list
  python3 -m cockpit.runner show <group>
  python3 -m cockpit.runner parity close

EXIT CODES (the `run` subcommand; distinct from run_options.sh's OWN proposed
contract, which is a separate, not-yet-applied change — see state/LANE_P3BA.md)
  0 ok              every stage ok, or cleanly skipped by a gate
  1 failed-continue  one or more stages failed/stale, none of them on_fail=stop
  2 stopped          an on_fail=stop stage failed; its dependents were skipped
  3 config error     bad pipeline.toml, unknown group, a cycle, a daemon group,
                     or an unresolvable gate reference

SAFETY. `--dry-run` never opens the ledger, never acquires a resource lock,
never spawns caffeinate, never calls notify, and never calls subprocess — it
computes the exact same wave/resource/gate plan a real run would use and only
prints it. Every code path that touches a real process is reached exclusively
through `_run_subprocess`, one seam, so tests mock exactly that.
"""
from __future__ import annotations

import argparse
import contextlib
import fcntl
import os
import re
import subprocess
import sys
import threading
import time
import tomllib
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from datetime import date as _date
from pathlib import Path

from cockpit import notify
from cockpit.ledger import Ledger
from cockpit.settings import DATA_DIR, LOGS_DIR, ROOT

PIPELINE_TOML = ROOT / "pipeline.toml"

# The legacy shell lock (run_options.sh:88-101, a directory made with `mkdir`,
# holding a `pid` file, removed on EXIT/INT/TERM) and the runner's OWN
# cross-process advisory lock for the same critical section. The two
# mechanisms are independent (mkdir vs fcntl) — see pipeline.toml's
# [resources] comment for exactly what this does and does not guarantee today.
IBKR_LOCK_DIR = DATA_DIR / "run_state" / "options.lock"
IBKR_LOCK_FILE = DATA_DIR / "run_state" / "options.lock.fcntl"

VALID_RESOURCES_BUILTIN = {"null"}
VALID_GATES = {"qa", "null"}
VALID_ON_FAIL = {"stop", "continue", "mark-stale"}

RUN_OK, RUN_FAILED_CONTINUE, RUN_STOPPED, RUN_CONFIG_ERROR = 0, 1, 2, 3


class PipelineConfigError(Exception):
    """Bad pipeline.toml, an unknown group, a cycle, or an unresolvable gate."""


class ResourceBusy(Exception):
    """The ibkr resource is held elsewhere (legacy lock or another cockpit run)."""


# --------------------------------------------------------------------- model
@dataclass
class Stage:
    id: str
    cmd: list[str]
    timeout_s: int = 0
    resource: str = "null"
    gate: str = "null"
    on_fail: str = "continue"
    needs: list[str] = field(default_factory=list)
    retries: int = 0
    env: dict[str, str] = field(default_factory=dict)
    notes: str = ""


@dataclass
class Group:
    name: str
    cwd: str
    enabled: bool = True
    daemon: bool = False
    description: str = ""
    legacy_log: str | None = None
    schedule: list[dict] = field(default_factory=list)
    stages: list[Stage] = field(default_factory=list)

    def stage_map(self) -> dict[str, Stage]:
        return {s.id: s for s in self.stages}


# ------------------------------------------------------------------- loading
def _expand(obj, root: Path):
    """Replace ${ROOT} (the repo holding pipeline.toml), ${PARENT} (its parent
    folder, where the sibling repos live) and ${HOME} in every string, so the
    committed map carries no machine-specific absolute paths."""
    if isinstance(obj, str):
        return (obj.replace("${ROOT}", str(root)).replace("${PARENT}", str(root.parent))
                   .replace("${HOME}", os.path.expanduser("~")))
    if isinstance(obj, list):
        return [_expand(v, root) for v in obj]
    if isinstance(obj, dict):
        return {k: _expand(v, root) for k, v in obj.items()}
    return obj


def load_pipeline(path: Path | None = None) -> dict:
    path = path or PIPELINE_TOML
    try:
        with open(path, "rb") as fh:
            return _expand(tomllib.load(fh), Path(path).resolve().parent)
    except FileNotFoundError as e:
        raise PipelineConfigError(f"pipeline config not found: {path}") from e
    except tomllib.TOMLDecodeError as e:
        raise PipelineConfigError(f"pipeline config is not valid TOML ({path}): {e}") from e


def _parse_group(name: str, raw: dict) -> Group:
    stages = [
        Stage(
            id=st["id"],
            cmd=list(st["cmd"]),
            timeout_s=int(st.get("timeout_s", 0)),
            resource=st.get("resource", "null"),
            gate=st.get("gate", "null"),
            on_fail=st.get("on_fail", "continue"),
            needs=list(st.get("needs", [])),
            retries=int(st.get("retries", 0)),
            env=dict(st.get("env", {})),
            notes=st.get("notes", ""),
        )
        for st in raw.get("stages", [])
    ]
    return Group(
        name=name,
        cwd=raw.get("cwd", str(ROOT)),
        enabled=bool(raw.get("enabled", True)),
        daemon=bool(raw.get("daemon", False)),
        description=raw.get("description", ""),
        legacy_log=raw.get("legacy_log"),
        schedule=list(raw.get("schedule", [])),
        stages=stages,
    )


def get_group(cfg: dict, name: str) -> Group:
    groups = cfg.get("groups", {})
    if name not in groups:
        raise PipelineConfigError(f"unknown group {name!r}. Known: {', '.join(sorted(groups))}")
    return _parse_group(name, groups[name])


def validate_group(group: Group, known_resources: set[str]) -> list[str]:
    """Structural checks only (no filesystem/network probing) — cheap enough
    to run before every `cockpit run`. Returns a list of error strings."""
    errors: list[str] = []
    ids = [s.id for s in group.stages]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        errors.append(f"{group.name}: duplicate stage ids {sorted(dupes)}")
    idset = set(ids)
    for st in group.stages:
        if st.resource not in known_resources:
            errors.append(f"{group.name}/{st.id}: unknown resource {st.resource!r}")
        if st.gate not in VALID_GATES:
            errors.append(f"{group.name}/{st.id}: bad gate {st.gate!r}")
        if st.gate == "qa" and "qa_checks" not in idset:
            errors.append(f"{group.name}/{st.id}: gate=qa but no stage id 'qa_checks' in this group")
        if st.on_fail not in VALID_ON_FAIL:
            errors.append(f"{group.name}/{st.id}: bad on_fail {st.on_fail!r}")
        if not st.cmd:
            errors.append(f"{group.name}/{st.id}: empty cmd")
        for n in st.needs:
            if n not in idset:
                errors.append(f"{group.name}/{st.id}: needs unknown id {n!r}")
    if not errors:
        try:
            topo_waves(group.stages)
        except PipelineConfigError as e:
            errors.append(str(e))
    return errors


# ------------------------------------------------------------- topo / waves
def topo_waves(stages: list[Stage]) -> list[list[str]]:
    """Kahn layering: wave 0 = stages with no needs, wave k = stages whose
    needs are all satisfied by waves < k. Raises PipelineConfigError on a
    cycle. A stage waits for its WHOLE previous wave, not just its direct
    deps — simpler to reason about and test than per-stage-ready scheduling,
    and what `--dry-run` prints."""
    remaining = {s.id: set(s.needs) for s in stages}
    waves: list[list[str]] = []
    done: set[str] = set()
    while remaining:
        ready = sorted(sid for sid, needs in remaining.items() if needs <= done)
        if not ready:
            stuck = sorted(remaining)
            raise PipelineConfigError(f"cycle (or missing dependency) among: {stuck}")
        for sid in ready:
            del remaining[sid]
        done.update(ready)
        waves.append(ready)
    return waves


def _dependents_map(stages: list[Stage]) -> dict[str, list[str]]:
    dependents: dict[str, list[str]] = {s.id: [] for s in stages}
    for s in stages:
        for n in s.needs:
            dependents.setdefault(n, []).append(s.id)
    return dependents


# ------------------------------------------------------------------ locking
def _legacy_ibkr_holder_pid() -> int | None:
    """PID holding run_options.sh's mkdir-lock, or None if free/stale."""
    pid_file = IBKR_LOCK_DIR / "pid"
    try:
        pid = int(pid_file.read_text().strip())
    except (FileNotFoundError, ValueError):
        return None
    try:
        os.kill(pid, 0)
    except OSError:
        return None
    return pid


@contextlib.contextmanager
def ibkr_lock(lock_file: Path | None = None):
    """Cross-process advisory lock for the ibkr resource. Blocks (LOCK_EX)
    once the legacy lock is confirmed free — never used by `--dry-run` or by
    any unit test that does not explicitly want real file locking."""
    lock_file = lock_file or IBKR_LOCK_FILE
    holder = _legacy_ibkr_holder_pid()
    if holder is not None:
        raise ResourceBusy(f"legacy options.lock is held by pid {holder}")
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    fh = open(lock_file, "w")
    try:
        fcntl.flock(fh, fcntl.LOCK_EX)
        yield
    finally:
        try:
            fcntl.flock(fh, fcntl.LOCK_UN)
        finally:
            fh.close()


class ResourcePool:
    """In-process concurrency caps, one threading.Semaphore per named
    resource (ibkr is forced to 1 regardless of pipeline.toml — that number
    is a physical fact, not a tunable). "null" is unbounded."""

    def __init__(self, caps: dict[str, int]):
        caps = dict(caps)
        caps["ibkr"] = 1
        self._sems = {name: threading.Semaphore(max(1, n)) for name, n in caps.items()}

    @contextlib.contextmanager
    def acquire(self, resource: str, dry_run: bool = False):
        if resource == "null" or dry_run:
            yield
            return
        sem = self._sems.get(resource)
        if sem is None:  # unknown resource already rejected by validate_group
            yield
            return
        sem.acquire()
        try:
            if resource == "ibkr":
                with ibkr_lock():
                    yield
            else:
                yield
        finally:
            sem.release()


# ------------------------------------------------------------- execution
def _run_subprocess(cmd: list[str], cwd: str, timeout_s: int, env: dict[str, str],
                     log_fh) -> subprocess.CompletedProcess:
    """The ONLY call site that spawns a real process. Tests mock this name
    directly (`mock.patch("cockpit.runner._run_subprocess")`); `--dry-run`
    never reaches it."""
    full_env = {**os.environ, **env}
    return subprocess.run(
        cmd, cwd=cwd, env=full_env, timeout=(timeout_s or None),
        stdout=log_fh, stderr=subprocess.STDOUT,
    )


def _caffeinate_start():
    if sys.platform != "darwin":
        return None
    try:
        return subprocess.Popen(["caffeinate", "-i", "-w", str(os.getpid())],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except (FileNotFoundError, OSError):
        return None


def _caffeinate_stop(handle) -> None:
    if handle is None:
        return
    with contextlib.suppress(Exception):
        handle.terminate()


def _stage_log_path(group: str, run_date: str, stage_id: str) -> Path:
    return LOGS_DIR / "runs" / run_date / group / f"{stage_id}.log"


def _execute_stage(stage: Stage, group: Group, run_id: str, run_date: str,
                    ledger: Ledger, pool: ResourcePool) -> str:
    """Runs one stage for real (with retries), records it in the ledger,
    returns its final status: "ok" | "failed" | "stale"."""
    log_path = _stage_log_path(group.name, run_date, stage.id)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    attempts = max(1, stage.retries + 1)
    rc, ok = None, False
    for attempt in range(1, attempts + 1):
        ledger.start_stage(run_id, stage.id, attempt=attempt)
        try:
            with pool.acquire(stage.resource):
                with open(log_path, "a") as log_fh:
                    log_fh.write(f"\n=== attempt {attempt}/{attempts} — {stage.id} ===\n")
                    log_fh.flush()
                    proc = _run_subprocess(stage.cmd, group.cwd, stage.timeout_s, stage.env, log_fh)
                rc = proc.returncode
                ok = rc == 0
        except subprocess.TimeoutExpired:
            rc, ok = -1, False
        except ResourceBusy as e:
            rc, ok = -2, False
            with contextlib.suppress(Exception):
                log_path.write_text(f"resource busy: {e}\n")
        final = "ok" if ok else ("stale" if stage.on_fail == "mark-stale" else "failed")
        ledger.end_stage(run_id, stage.id, rc=rc, status=final, log_path=str(log_path), attempt=attempt)
        if ok:
            return final
    return final


# --------------------------------------------------------------- dry run
def plan_group(group: Group, only: str | None = None, from_stage: str | None = None
               ) -> tuple[list[list[str]], set[str]]:
    """Returns (waves, stage_ids_in_scope). Shared by --dry-run and the real
    runner so both agree on what "in scope" means for --only/--from."""
    stage_ids = {s.id for s in group.stages}
    if only:
        if only not in stage_ids:
            raise PipelineConfigError(f"{group.name}: --only {only!r} is not a known stage id")
        scope = {only}
    elif from_stage:
        if from_stage not in stage_ids:
            raise PipelineConfigError(f"{group.name}: --from {from_stage!r} is not a known stage id")
        dependents = _dependents_map(group.stages)
        scope, frontier = {from_stage}, [from_stage]
        while frontier:
            cur = frontier.pop()
            for d in dependents.get(cur, []):
                if d not in scope:
                    scope.add(d)
                    frontier.append(d)
    else:
        scope = stage_ids
    waves = topo_waves(group.stages)
    waves = [[sid for sid in wave if sid in scope] for wave in waves]
    waves = [w for w in waves if w]
    return waves, scope


def print_dry_run(group: Group, only: str | None = None, from_stage: str | None = None) -> None:
    waves, scope = plan_group(group, only=only, from_stage=from_stage)
    smap = group.stage_map()
    print(f"DRY RUN: group={group.name} ({len(scope)} of {len(group.stages)} stages in scope, "
          f"{len(waves)} waves) — nothing executed")
    if group.daemon:
        print("  NOTE: this is a daemon group (launchd KeepAlive) — 'run' would refuse for real.")
    for i, wave in enumerate(waves):
        parts = []
        for sid in wave:
            st = smap[sid]
            tag = f"{sid}[{st.resource}"
            if st.gate != "null":
                tag += f",gate={st.gate}"
            if st.on_fail != "continue":
                tag += f",on_fail={st.on_fail}"
            tag += "]"
            parts.append(tag)
        print(f"  wave {i}: " + "  ".join(parts))


# --------------------------------------------------------------- real run
def run_group(cfg: dict, group_name: str, dry_run: bool = False, only: str | None = None,
              from_stage: str | None = None, max_parallel: int = 3,
              trigger: str = "manual") -> int:
    group = get_group(cfg, group_name)
    resources_cfg = cfg.get("resources", {})
    known_resources = set(resources_cfg) | VALID_RESOURCES_BUILTIN
    errors = validate_group(group, known_resources)
    if errors:
        for e in errors:
            print(f"CONFIG ERROR: {e}", file=sys.stderr)
        return RUN_CONFIG_ERROR

    if not group.enabled:
        print(f"{group_name}: disabled (enabled=false in pipeline.toml) — not running")
        return RUN_CONFIG_ERROR

    if dry_run:
        print_dry_run(group, only=only, from_stage=from_stage)
        return RUN_OK

    if group.daemon:
        print(f"{group_name}: this is a daemon group (launchd KeepAlive), not a batch job — "
              f"nothing to run on demand. See its own launchd label / {group.stages[0].cmd if group.stages else ''}",
              file=sys.stderr)
        return RUN_CONFIG_ERROR

    waves, scope = plan_group(group, only=only, from_stage=from_stage)
    smap = group.stage_map()
    pool = ResourcePool({k: int(v) for k, v in resources_cfg.items()})
    status: dict[str, str] = {}
    run_date = _date.today().isoformat()

    caff = _caffeinate_start()
    any_gate_blocked = False
    with Ledger() as ledger:
        run_id = ledger.start_run(group_name, trigger=trigger)
        try:
            for wave in waves:
                # Gate + stop-propagation check happens BEFORE dispatch so a
                # skipped stage never touches the thread pool at all.
                to_run = []
                for sid in wave:
                    st = smap[sid]
                    blocked = any(
                        status.get(n) == "skipped"
                        or (status.get(n) == "failed" and smap[n].on_fail == "stop")
                        for n in st.needs
                    )
                    if blocked:
                        status[sid] = "skipped"
                        continue
                    if st.gate == "qa" and status.get("qa_checks") != "ok":
                        status[sid] = "skipped"
                        any_gate_blocked = True
                        continue
                    to_run.append(sid)

                if not to_run:
                    continue
                with ThreadPoolExecutor(max_workers=max(1, max_parallel)) as ex:
                    futs = {
                        ex.submit(_execute_stage, smap[sid], group, run_id, run_date, ledger, pool): sid
                        for sid in to_run
                    }
                    for fut in as_completed(futs):
                        sid = futs[fut]
                        status[sid] = fut.result()

                # Propagate stop-failures that just happened to every stage
                # not yet decided, so later waves see them as pre-skipped.
                dependents = _dependents_map(group.stages)
                newly_stopped = [sid for sid in to_run
                                  if status.get(sid) == "failed" and smap[sid].on_fail == "stop"]
                frontier = list(newly_stopped)
                while frontier:
                    cur = frontier.pop()
                    for d in dependents.get(cur, []):
                        if status.get(d) not in ("ok", "failed", "stale", "skipped"):
                            status[d] = "skipped"
                            frontier.append(d)

            failed = [sid for sid, s in status.items() if s == "failed"]
            stale = [sid for sid, s in status.items() if s == "stale"]
            skipped = [sid for sid, s in status.items() if s == "skipped"]
            stopped = any(smap[sid].on_fail == "stop" for sid in failed)
            if stopped:
                exit_code = RUN_STOPPED
            elif failed or stale:
                exit_code = RUN_FAILED_CONTINUE
            else:
                exit_code = RUN_OK
            ledger.end_run(run_id, rc=exit_code,
                            status={0: "ok", 1: "failed", 2: "stopped"}[exit_code])
        finally:
            _caffeinate_stop(caff)

    if exit_code != RUN_OK or any_gate_blocked:
        today = _date.today().isoformat()
        msg = f"rc={exit_code} failed={failed} stale={stale} skipped={skipped}"
        with contextlib.suppress(Exception):
            notify.send(
                title=f"cockpit run {group_name} — problem",
                message=msg,
                key=f"run-{group_name}-{today}",
                dedupe=720,
                critical=(exit_code == RUN_STOPPED),
            )
    return exit_code


# ---------------------------------------------------------------- parity
_SUFFIX_RE = re.compile(r"_(1|2|us|in|session)$")


def _search_stem(stage_id: str) -> str:
    return _SUFFIX_RE.sub("", stage_id)


_SPECIAL_PATTERNS = {
    "qa_checks": re.compile(r"RED\s+\d+\s+AMBER\s+\d+\s+OK\s+\d+|qa_report\.json"),
    "publish": re.compile(r"deploy_public\.sh|PUBLISH_STRICT|QA gate RED|publish (failed|BLOCKED|step errored)"),
}


def parity_close(cfg: dict) -> int:
    """Compares [groups.close_decomposed]'s declared stage order against
    whatever evidence the real close log (groups.close.legacy_log) contains.
    Best-effort BY NECESSITY: run_close_refresh.sh's steps are almost all
    `cmd || echo WARN ...` — a step that SUCCEEDS prints nothing, so a fully
    clean night leaves evidence for only a few of the ~46 stages. This is a
    real limitation of the legacy log, not of this scan; see state/LANE_P3BA.md."""
    close = get_group(cfg, "close")
    decomposed = get_group(cfg, "close_decomposed")
    if not close.legacy_log:
        print("parity close: groups.close has no legacy_log configured", file=sys.stderr)
        return RUN_CONFIG_ERROR
    log_path = Path(close.legacy_log)
    if not log_path.exists():
        print(f"parity close: log not found: {log_path}", file=sys.stderr)
        return RUN_CONFIG_ERROR

    lines = log_path.read_text(errors="replace").splitlines()
    # The trailer "=== settled-close refresh done ===" ALSO starts with this
    # prefix, and it is the chronologically LAST match in the file — so a
    # naive startswith() picks the trailer (the tiny SKIP/summary epilogue
    # after the run already finished), not the last run's own start marker,
    # leaving `tail` with none of the real body to scan. Excluding the
    # trailer's own spelling keeps `start_idxs[-1]` pointing at the last real
    # "capturing the ... close" header instead.
    start_idxs = [i for i, ln in enumerate(lines)
                  if ln.startswith("=== settled-close refresh")
                  and not ln.startswith("=== settled-close refresh done")]
    tail = lines[start_idxs[-1]:] if start_idxs else lines

    declared_order = [s.id for s in decomposed.stages]
    first_hit: dict[str, int] = {}
    for sid in declared_order:
        pat = _SPECIAL_PATTERNS.get(sid) or re.compile(r"\b" + re.escape(_search_stem(sid)) + r"\b")
        for i, ln in enumerate(tail):
            if pat.search(ln):
                first_hit[sid] = i
                break

    found_order = [sid for sid, _ in sorted(first_hit.items(), key=lambda kv: kv[1])]
    expected_subseq = [sid for sid in declared_order if sid in first_hit]

    print(f"parity close: log={log_path}  most-recent-run lines={len(tail)}")
    print(f"  {len(first_hit)}/{len(declared_order)} stages left recognizable evidence in the log "
          f"(the rest is silent-on-success by legacy design — see notes above)")
    if found_order == expected_subseq:
        print("  ORDER OK for the stages that left evidence (no relative-order differences found)")
        rc = RUN_OK
    else:
        print("  ORDER DIFFERENCES:")
        print(f"    declared (projected): {expected_subseq}")
        print(f"    observed in log:      {found_order}")
        rc = RUN_FAILED_CONTINUE
    missing = [sid for sid in declared_order if sid not in first_hit]
    if missing:
        print(f"  no evidence found for: {missing}")
    return rc


# ------------------------------------------------------------------- CLI
def cmd_list(cfg: dict) -> int:
    for name, raw in sorted(cfg.get("groups", {}).items()):
        g = _parse_group(name, raw)
        flags = []
        if not g.enabled:
            flags.append("disabled")
        if g.daemon:
            flags.append("daemon")
        flag_s = f" [{', '.join(flags)}]" if flags else ""
        print(f"{name:<18}{flag_s}  {g.description}")
        for rung in g.schedule:
            times = ",".join(rung.get("times", []))
            print(f"{'':<18}   schedule: weekdays={rung.get('weekdays')} times={times} "
                  f"tz={rung.get('tz','Asia/Singapore')}"
                  + (f"  ({rung['note']})" if rung.get("note") else ""))
    return RUN_OK


def cmd_show(cfg: dict, group_name: str) -> int:
    group = get_group(cfg, group_name)
    print(f"group: {group.name}   cwd: {group.cwd}")
    print(f"description: {group.description}")
    if group.daemon:
        print("daemon: true (not runnable via `cockpit run`)")
    if not group.enabled:
        print("enabled: false")
    waves = topo_waves(group.stages)
    smap = group.stage_map()
    print(f"{len(group.stages)} stages, {len(waves)} waves:")
    for i, wave in enumerate(waves):
        for sid in wave:
            st = smap[sid]
            print(f"  wave {i:<2} {sid:<26} resource={st.resource:<5} gate={st.gate:<5} "
                  f"on_fail={st.on_fail:<11} needs={st.needs}")
    return RUN_OK


def cmd_parity(cfg: dict, group_name: str) -> int:
    if group_name != "close":
        print("parity is only implemented for 'close' in this lane — see state/LANE_P3BA.md",
              file=sys.stderr)
        return RUN_CONFIG_ERROR
    return parity_close(cfg)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="cockpit run", description="run/inspect a pipeline.toml group")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_run = sub.add_parser("run", help="run a group")
    p_run.add_argument("group")
    p_run.add_argument("--dry-run", action="store_true")
    p_run.add_argument("--only", default=None)
    p_run.add_argument("--from", dest="from_stage", default=None)
    p_run.add_argument("--max-parallel", type=int, default=3)
    p_run.add_argument("--trigger", default="manual")

    sub.add_parser("list", help="list every group")

    p_show = sub.add_parser("show", help="show a group's stages/needs/waves")
    p_show.add_argument("group")

    p_parity = sub.add_parser("parity", help="compare a decomposed group vs its real log")
    p_parity.add_argument("group")

    a = ap.parse_args(argv)
    try:
        cfg = load_pipeline()
    except PipelineConfigError as e:
        print(f"CONFIG ERROR: {e}", file=sys.stderr)
        return RUN_CONFIG_ERROR

    try:
        if a.cmd == "run":
            return run_group(cfg, a.group, dry_run=a.dry_run, only=a.only,
                              from_stage=a.from_stage, max_parallel=a.max_parallel,
                              trigger=a.trigger)
        if a.cmd == "list":
            return cmd_list(cfg)
        if a.cmd == "show":
            return cmd_show(cfg, a.group)
        if a.cmd == "parity":
            return cmd_parity(cfg, a.group)
    except PipelineConfigError as e:
        print(f"CONFIG ERROR: {e}", file=sys.stderr)
        return RUN_CONFIG_ERROR
    return RUN_CONFIG_ERROR


if __name__ == "__main__":
    sys.exit(main())
