"""ledger.py — the run history for cockpit/runner.py.

WHY. Until now a scheduled job's only trace was its cron log (data/cron_*.log) —
free text, one file per group, overwritten in place by some scripts and appended
by others, with no per-stage timing and no queryable "did group X run in the last
N days" answer. This is a small sqlite file (state/ledger.sqlite, git-ignored like
the rest of state/) with two tables:

  runs(run_id, "group", started, ended, rc, status, trigger)
  stages(run_id, stage_id, started, ended, rc, status, log_path, attempt)

`"group"` is quoted everywhere because GROUP is a SQL reserved word.

USAGE
  from cockpit.ledger import Ledger
  led = Ledger()                              # opens/creates state/ledger.sqlite
  run_id = led.start_run("close", trigger="manual")
  led.start_stage(run_id, "fetch_indices")
  led.end_stage(run_id, "fetch_indices", rc=0, status="ok", log_path="logs/...")
  led.end_run(run_id, rc=0, status="ok")
  led.last_runs("close", n=5)
  led.missed_runs("close", schedule, since=dt, until=dt)   # schedule = pipeline.toml's
                                                            # groups.<name>.schedule list

Never raises on read helpers returning no rows (empty list back); write helpers
propagate sqlite errors, since a silently-lost run record is worse than a crash.
"""
from __future__ import annotations

import sqlite3
import threading
import time
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Iterable

from cockpit.settings import STATE_DIR

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover
    ZoneInfo = None  # type: ignore

DB_PATH = STATE_DIR / "ledger.sqlite"

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id   TEXT PRIMARY KEY,
  "group"  TEXT NOT NULL,
  started  TEXT NOT NULL,
  ended    TEXT,
  rc       INTEGER,
  status   TEXT NOT NULL,
  trigger  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_runs_group ON runs("group", started);

CREATE TABLE IF NOT EXISTS stages (
  run_id    TEXT NOT NULL,
  stage_id  TEXT NOT NULL,
  started   TEXT,
  ended     TEXT,
  rc        INTEGER,
  status    TEXT NOT NULL,
  log_path  TEXT,
  attempt   INTEGER NOT NULL DEFAULT 1,
  PRIMARY KEY (run_id, stage_id, attempt)
);
CREATE INDEX IF NOT EXISTS idx_stages_run ON stages(run_id);
"""


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def new_run_id(group: str) -> str:
    return f"{group}-{int(time.time())}-{uuid.uuid4().hex[:8]}"


class Ledger:
    """Thin wrapper around one sqlite connection, shared across threads.

    runner.py opens ONE Ledger per `cockpit run` invocation in its main
    thread, then calls start_stage/end_stage from ThreadPoolExecutor worker
    threads — one per in-flight stage, per wave. That needs BOTH of:
      (a) check_same_thread=False on connect() — sqlite3's default same-
          thread check would otherwise raise ProgrammingError the first
          time a worker thread touches this connection;
      (b) a Lock around every statement+commit — Python's sqlite3 module
          tracks "is a transaction open" state on the Connection object
          itself, not per-thread, so two threads racing execute()+commit()
          on a bare shared connection can hit "cannot commit - no
          transaction is active" (one thread's commit closes the
          transaction the other thread's execute() just joined). The lock
          makes each logical operation atomic from the ledger's callers'
          point of view; write volume here is tiny (one INSERT/UPDATE per
          stage transition) so serializing it costs nothing that matters."""

    def __init__(self, db_path: Path | str | None = None):
        self.db_path = Path(db_path) if db_path else DB_PATH
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.db_path), timeout=30, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._lock = threading.Lock()
        with self._lock:
            self.conn.executescript(SCHEMA)
            self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "Ledger":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # ---------------------------------------------------------------- runs
    def start_run(self, group: str, trigger: str = "manual", run_id: str | None = None) -> str:
        run_id = run_id or new_run_id(group)
        with self._lock:
            self.conn.execute(
                'INSERT INTO runs (run_id, "group", started, ended, rc, status, trigger) '
                "VALUES (?, ?, ?, NULL, NULL, 'running', ?)",
                (run_id, group, _now_iso(), trigger),
            )
            self.conn.commit()
        return run_id

    def end_run(self, run_id: str, rc: int, status: str) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE runs SET ended = ?, rc = ?, status = ? WHERE run_id = ?",
                (_now_iso(), rc, status, run_id),
            )
            self.conn.commit()

    def last_runs(self, group: str, n: int = 5) -> list[dict]:
        with self._lock:
            cur = self.conn.execute(
                'SELECT * FROM runs WHERE "group" = ? ORDER BY started DESC LIMIT ?',
                (group, n),
            )
            return [dict(r) for r in cur.fetchall()]

    # -------------------------------------------------------------- stages
    def start_stage(self, run_id: str, stage_id: str, attempt: int = 1) -> None:
        with self._lock:
            self.conn.execute(
                "INSERT OR REPLACE INTO stages "
                "(run_id, stage_id, started, ended, rc, status, log_path, attempt) "
                "VALUES (?, ?, ?, NULL, NULL, 'running', NULL, ?)",
                (run_id, stage_id, _now_iso(), attempt),
            )
            self.conn.commit()

    def end_stage(self, run_id: str, stage_id: str, rc: int | None, status: str,
                  log_path: str | None = None, attempt: int = 1) -> None:
        with self._lock:
            self.conn.execute(
                "UPDATE stages SET ended = ?, rc = ?, status = ?, log_path = ? "
                "WHERE run_id = ? AND stage_id = ? AND attempt = ?",
                (_now_iso(), rc, status, log_path, run_id, stage_id, attempt),
            )
            self.conn.commit()

    def stages_for_run(self, run_id: str) -> list[dict]:
        with self._lock:
            cur = self.conn.execute(
                "SELECT * FROM stages WHERE run_id = ? ORDER BY started ASC", (run_id,)
            )
            return [dict(r) for r in cur.fetchall()]

    # ------------------------------------------------------- missed runs
    def missed_runs(self, group: str, schedule: Iterable[dict], since: datetime,
                     until: datetime | None = None, tolerance_minutes: int = 45) -> list[str]:
        """Expected fire times for `group` between since/until (from pipeline.toml's
        groups.<group>.schedule) with no run STARTED within `tolerance_minutes` of
        them. Returns ISO timestamps, ascending. A group with no schedule rungs
        (e.g. a daemon) always returns []."""
        until = until or datetime.now(since.tzinfo or timezone.utc)
        expected = expected_fire_times(schedule, since, until)
        if not expected:
            return []
        with self._lock:
            cur = self.conn.execute(
                'SELECT started FROM runs WHERE "group" = ? AND started >= ? ORDER BY started',
                (group, since.isoformat()),
            )
            rows = cur.fetchall()
        starts = []
        for row in rows:
            try:
                starts.append(datetime.fromisoformat(row["started"]))
            except ValueError:
                continue
        tol = timedelta(minutes=tolerance_minutes)
        missed = []
        for fire in expected:
            if not any(abs((st - fire).total_seconds()) <= tol.total_seconds() for st in starts):
                missed.append(fire.isoformat())
        return missed


def expected_fire_times(schedule: Iterable[dict], since: datetime, until: datetime) -> list[datetime]:
    """Flatten pipeline.toml's [[groups.X.schedule]] rungs into concrete
    datetimes in [since, until]. Pure function — no ledger/db access — so it is
    testable without touching sqlite. `since`/`until` may be naive (assumed to
    already be in each rung's tz) or aware.
    """
    out: list[datetime] = []
    for rung in schedule:
        tzname = rung.get("tz", "Asia/Singapore")
        tz = ZoneInfo(tzname) if ZoneInfo else timezone.utc
        weekdays = set(rung.get("weekdays", []))  # launchd: 0=Sun..6=Sat
        times = rung.get("times", [])
        s = since.astimezone(tz) if since.tzinfo else since.replace(tzinfo=tz)
        u = until.astimezone(tz) if until.tzinfo else until.replace(tzinfo=tz)
        day = s.date()
        while datetime(day.year, day.month, day.day, tzinfo=tz) <= u:
            # Python's Monday=0..Sunday=6; launchd's Sunday=0..Saturday=6.
            launchd_wd = (day.weekday() + 1) % 7
            if launchd_wd in weekdays:
                for t in times:
                    hh, mm = (int(x) for x in t.split(":"))
                    fire = datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz)
                    if s <= fire <= u:
                        out.append(fire)
            day = day + timedelta(days=1)
    out.sort()
    return out


def main(argv=None) -> int:
    import argparse
    import json as _json

    ap = argparse.ArgumentParser(prog="cockpit.ledger", description="inspect state/ledger.sqlite")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p_last = sub.add_parser("last", help="last N runs for a group")
    p_last.add_argument("group")
    p_last.add_argument("n", type=int, nargs="?", default=5)
    p_stages = sub.add_parser("stages", help="stages for a run_id")
    p_stages.add_argument("run_id")
    a = ap.parse_args(argv)

    with Ledger() as led:
        if a.cmd == "last":
            for row in led.last_runs(a.group, a.n):
                print(_json.dumps(row))
        elif a.cmd == "stages":
            for row in led.stages_for_run(a.run_id):
                print(_json.dumps(row))
    return 0


if __name__ == "__main__":
    import sys
    sys.exit(main())
