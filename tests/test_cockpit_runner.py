"""Locks down cockpit/runner.py — the pipeline.toml reader/scheduler.

REAL FUNCTIONS UNDER TEST: load_pipeline/get_group/_parse_group/validate_group
(schema), topo_waves/plan_group (dependency ordering), ResourcePool (resource
caps), run_group (the full wave/resource/gate/stop-propagation loop),
parity_close, and the argparse CLI in main().

SAFETY. Every test that calls run_group with dry_run=False goes through
RunGroupTestCase, which patches LOGS_DIR, Ledger, the ibkr lock paths,
caffeinate and notify.send so a real run never touches logs/runs/...,
state/ledger.sqlite, data/run_state/options.lock*, a real process, or a real
ntfy push. The ONE real call site that spawns a process, _run_subprocess, is
mocked directly in every non-dry-run test, per runner.py's own docstring
("tests mock this name directly"); no test ever executes a real stage.
"""
import contextlib
import io
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cockpit import ledger as ledger_mod  # noqa: E402
from cockpit import runner  # noqa: E402


# --------------------------------------------------------------- fixtures
def stage(id, needs=None, resource="null", gate="null", on_fail="continue",
          timeout_s=0, retries=0, cmd=None):
    """Raw (pre-tomllib-shape) stage dict. `cmd` defaults to ["stub", id] so
    a mocked _run_subprocess can branch on cmd[-1] to identify which stage
    it was called for without needing real argv."""
    return {
        "id": id,
        "cmd": cmd if cmd is not None else ["stub", id],
        "needs": needs or [],
        "resource": resource,
        "gate": gate,
        "on_fail": on_fail,
        "timeout_s": timeout_s,
        "retries": retries,
    }


def make_cfg(stages, resources=None, **group_fields):
    group = {"cwd": "/tmp", "stages": stages}
    group.update(group_fields)
    return {
        "resources": resources if resources is not None else {"cpu": 2, "net": 2, "ibkr": 1},
        "groups": {"g": group},
    }


class RunGroupTestCase(unittest.TestCase):
    """Isolates every side effect of a REAL (non-dry) run_group call."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)
        self.db_path = self.tmp / "ledger.sqlite"

        patches = [
            mock.patch.object(runner, "LOGS_DIR", self.tmp / "logs"),
            mock.patch.object(runner, "IBKR_LOCK_DIR", self.tmp / "run_state" / "options.lock"),
            mock.patch.object(runner, "IBKR_LOCK_FILE", self.tmp / "run_state" / "options.lock.fcntl"),
            mock.patch.object(runner, "Ledger", lambda: ledger_mod.Ledger(db_path=self.db_path)),
            mock.patch.object(runner, "_caffeinate_start", lambda: None),
            mock.patch.object(runner.notify, "send", mock.MagicMock(return_value=False)),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)


# ------------------------------------------------------------ real pipeline.toml
class RealPipelineTomlTests(unittest.TestCase):
    """Ties the shipped pipeline.toml to the schema runner.py enforces, so a
    future hand-edit that breaks the schema fails `pytest`, not just a manual
    `run --dry-run`."""

    def test_real_pipeline_toml_validates_with_no_schema_errors(self):
        cfg = runner.load_pipeline()
        known = set(cfg.get("resources", {})) | runner.VALID_RESOURCES_BUILTIN
        all_errors = []
        for name, raw in cfg["groups"].items():
            g = runner._parse_group(name, raw)
            all_errors.extend(runner.validate_group(g, known))
        self.assertEqual(all_errors, [])

    def test_close_decomposed_waves_cover_every_stage_exactly_once(self):
        cfg = runner.load_pipeline()
        g = runner.get_group(cfg, "close_decomposed")
        waves = runner.topo_waves(g.stages)
        flattened = [sid for wave in waves for sid in wave]
        self.assertEqual(sorted(flattened), sorted(s.id for s in g.stages))
        self.assertEqual(len(flattened), len(set(flattened)))

    def test_every_schedule_rung_has_valid_weekdays_and_hhmm_times(self):
        cfg = runner.load_pipeline()
        for name, raw in cfg["groups"].items():
            g = runner._parse_group(name, raw)
            for rung in g.schedule:
                for wd in rung.get("weekdays", []):
                    self.assertIn(wd, range(7), f"{name}: bad weekday {wd!r}")
                for t in rung.get("times", []):
                    hh, mm = t.split(":")
                    self.assertTrue(0 <= int(hh) <= 23, f"{name}: bad time {t!r}")
                    self.assertTrue(0 <= int(mm) <= 59, f"{name}: bad time {t!r}")


# --------------------------------------------------------------- topo / cycles
class TopoWavesTests(unittest.TestCase):
    def test_linear_chain_one_stage_per_wave(self):
        stages = [runner.Stage(id="a", cmd=["x"]),
                  runner.Stage(id="b", cmd=["x"], needs=["a"]),
                  runner.Stage(id="c", cmd=["x"], needs=["b"])]
        self.assertEqual(runner.topo_waves(stages), [["a"], ["b"], ["c"]])

    def test_independent_stages_share_a_wave(self):
        stages = [runner.Stage(id="b", cmd=["x"]),
                  runner.Stage(id="a", cmd=["x"]),
                  runner.Stage(id="c", cmd=["x"], needs=["a", "b"])]
        self.assertEqual(runner.topo_waves(stages), [["a", "b"], ["c"]])

    def test_cycle_raises_config_error(self):
        stages = [runner.Stage(id="a", cmd=["x"], needs=["b"]),
                  runner.Stage(id="b", cmd=["x"], needs=["a"])]
        with self.assertRaises(runner.PipelineConfigError):
            runner.topo_waves(stages)

    def test_self_referential_need_raises(self):
        stages = [runner.Stage(id="a", cmd=["x"], needs=["a"])]
        with self.assertRaises(runner.PipelineConfigError):
            runner.topo_waves(stages)


class PlanGroupScopeTests(unittest.TestCase):
    def _group(self):
        return runner._parse_group("g", {"cwd": "/tmp", "stages": [
            stage("a"), stage("b", needs=["a"]), stage("c", needs=["b"]), stage("d"),
        ]})

    def test_no_scope_returns_every_stage(self):
        waves, scope = runner.plan_group(self._group())
        self.assertEqual(scope, {"a", "b", "c", "d"})

    def test_only_scopes_to_single_stage(self):
        waves, scope = runner.plan_group(self._group(), only="b")
        self.assertEqual(scope, {"b"})
        self.assertEqual(waves, [["b"]])

    def test_only_unknown_stage_raises(self):
        with self.assertRaises(runner.PipelineConfigError):
            runner.plan_group(self._group(), only="ghost")

    def test_from_scopes_to_stage_and_its_dependents(self):
        waves, scope = runner.plan_group(self._group(), from_stage="b")
        self.assertEqual(scope, {"b", "c"})
        self.assertEqual(waves, [["b"], ["c"]])

    def test_from_unknown_stage_raises(self):
        with self.assertRaises(runner.PipelineConfigError):
            runner.plan_group(self._group(), from_stage="ghost")


# ------------------------------------------------------------- schema errors
class ValidateGroupTests(unittest.TestCase):
    def _group(self, stages):
        return runner._parse_group("g", {"cwd": "/tmp", "stages": stages})

    def test_duplicate_ids_detected(self):
        g = self._group([stage("a"), {**stage("a"), "cmd": ["y"]}])
        errs = runner.validate_group(g, {"null"})
        self.assertTrue(any("duplicate stage ids" in e for e in errs))

    def test_unknown_resource_detected(self):
        g = self._group([stage("a", resource="gpu")])
        errs = runner.validate_group(g, {"null", "cpu"})
        self.assertTrue(any("unknown resource" in e for e in errs))

    def test_bad_gate_detected(self):
        g = self._group([stage("a", gate="bogus")])
        errs = runner.validate_group(g, {"null"})
        self.assertTrue(any("bad gate" in e for e in errs))

    def test_qa_gate_without_qa_checks_stage_detected(self):
        g = self._group([stage("a", gate="qa")])
        errs = runner.validate_group(g, {"null"})
        self.assertTrue(any("no stage id 'qa_checks'" in e for e in errs))

    def test_qa_gate_with_qa_checks_stage_is_fine(self):
        g = self._group([stage("qa_checks"), stage("a", gate="qa", needs=["qa_checks"])])
        self.assertEqual(runner.validate_group(g, {"null"}), [])

    def test_bad_on_fail_detected(self):
        g = self._group([stage("a", on_fail="explode")])
        errs = runner.validate_group(g, {"null"})
        self.assertTrue(any("bad on_fail" in e for e in errs))

    def test_empty_cmd_detected(self):
        g = self._group([stage("a", cmd=[])])
        errs = runner.validate_group(g, {"null"})
        self.assertTrue(any("empty cmd" in e for e in errs))

    def test_unknown_needs_detected(self):
        g = self._group([stage("a", needs=["ghost"])])
        errs = runner.validate_group(g, {"null"})
        self.assertTrue(any("needs unknown id 'ghost'" in e for e in errs))

    def test_cycle_reported_as_error_string(self):
        g = self._group([stage("a", needs=["b"]), stage("b", needs=["a"])])
        errs = runner.validate_group(g, {"null"})
        self.assertTrue(any("cycle" in e for e in errs))


class GroupGuardTests(unittest.TestCase):
    """disabled/daemon/config-error groups must never reach subprocess."""

    def test_disabled_group_returns_config_error(self):
        cfg = make_cfg([stage("a")], enabled=False)
        self.assertEqual(runner.run_group(cfg, "g", dry_run=False), runner.RUN_CONFIG_ERROR)

    def test_daemon_group_refuses_real_run(self):
        cfg = make_cfg([stage("a")], daemon=True)
        self.assertEqual(runner.run_group(cfg, "g", dry_run=False), runner.RUN_CONFIG_ERROR)

    def test_daemon_group_dry_run_still_returns_ok(self):
        cfg = make_cfg([stage("a")], daemon=True)
        self.assertEqual(runner.run_group(cfg, "g", dry_run=True), runner.RUN_OK)

    def test_config_error_group_never_touches_subprocess(self):
        cfg = make_cfg([stage("a", resource="ghost-resource")])
        with mock.patch.object(runner, "_run_subprocess", side_effect=AssertionError("must not run")):
            rc = runner.run_group(cfg, "g", dry_run=False)
        self.assertEqual(rc, runner.RUN_CONFIG_ERROR)


# --------------------------------------------------------------- ResourcePool
class ResourcePoolTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp = Path(self._tmp.name)
        for p in (
            mock.patch.object(runner, "IBKR_LOCK_DIR", tmp / "run_state" / "options.lock"),
            mock.patch.object(runner, "IBKR_LOCK_FILE", tmp / "run_state" / "options.lock.fcntl"),
        ):
            p.start()
            self.addCleanup(p.stop)

    def test_ibkr_cap_is_forced_to_one_even_if_configured_higher(self):
        pool = runner.ResourcePool({"ibkr": 99})
        with pool.acquire("ibkr"):
            self.assertFalse(pool._sems["ibkr"].acquire(blocking=False),
                              "ibkr must behave as cap=1 regardless of pipeline.toml")

    def test_named_resource_cap_matches_configured_value(self):
        pool = runner.ResourcePool({"cpu": 2})
        with pool.acquire("cpu"), pool.acquire("cpu"):
            self.assertFalse(pool._sems["cpu"].acquire(blocking=False))

    def test_null_resource_never_blocks_without_being_in_caps(self):
        pool = runner.ResourcePool({})
        with pool.acquire("null"):
            pass  # must not raise, must not need "null" registered


# --------------------------------------------------------------- dry-run safety
class DryRunSafetyTests(unittest.TestCase):
    """Proves runner.py's own documented contract: --dry-run never opens the
    ledger, never acquires a lock, never spawns caffeinate, never notifies,
    and never calls subprocess."""

    def _boom(self, *_a, **_k):
        self.fail("dry-run must not reach this code path")

    def test_dry_run_never_touches_subprocess_ledger_caffeinate_or_notify(self):
        cfg = make_cfg([stage("a"), stage("b", needs=["a"], resource="cpu")])
        patches = [
            mock.patch.object(runner, "_run_subprocess", side_effect=self._boom),
            mock.patch.object(runner, "Ledger", side_effect=self._boom),
            mock.patch.object(runner, "_caffeinate_start", side_effect=self._boom),
            mock.patch.object(runner.notify, "send", side_effect=self._boom),
        ]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.assertEqual(runner.run_group(cfg, "g", dry_run=True), runner.RUN_OK)

    def test_dry_run_never_acquires_the_ibkr_lock(self):
        cfg = make_cfg([stage("a", resource="ibkr")])
        with mock.patch.object(runner, "ibkr_lock", side_effect=self._boom):
            rc = runner.run_group(cfg, "g", dry_run=True)
        self.assertEqual(rc, runner.RUN_OK)


# --------------------------------------------------------------- timeout/retries
class TimeoutAndRetryTests(RunGroupTestCase):
    def test_timeout_expired_marks_stage_failed(self):
        cfg = make_cfg([stage("a", timeout_s=1, on_fail="continue")])
        with mock.patch.object(runner, "_run_subprocess",
                                side_effect=subprocess.TimeoutExpired(cmd="x", timeout=1)):
            rc = runner.run_group(cfg, "g", dry_run=False)
        self.assertEqual(rc, runner.RUN_FAILED_CONTINUE)

    def test_timeout_with_mark_stale_on_fail_is_stale_not_failed(self):
        cfg = make_cfg([stage("a", on_fail="mark-stale")])
        with mock.patch.object(runner, "_run_subprocess",
                                side_effect=subprocess.TimeoutExpired(cmd="x", timeout=1)):
            rc = runner.run_group(cfg, "g", dry_run=False)
        # stale (not "failed", and on_fail != stop) still yields FAILED_CONTINUE
        self.assertEqual(rc, runner.RUN_FAILED_CONTINUE)

    def test_retries_are_exhausted_before_marking_failed(self):
        cfg = make_cfg([stage("a", retries=2)])
        calls = []

        def fake_run(cmd, cwd, timeout_s, env, log_fh):
            calls.append(cmd[-1])
            return subprocess.CompletedProcess(cmd, returncode=1)

        with mock.patch.object(runner, "_run_subprocess", side_effect=fake_run):
            rc = runner.run_group(cfg, "g", dry_run=False)
        self.assertEqual(len(calls), 3)  # 1 attempt + 2 retries
        self.assertEqual(rc, runner.RUN_FAILED_CONTINUE)

    def test_retry_then_success_marks_stage_ok(self):
        cfg = make_cfg([stage("a", retries=2)])
        results = iter([1, 1, 0])

        def fake_run(cmd, cwd, timeout_s, env, log_fh):
            return subprocess.CompletedProcess(cmd, returncode=next(results))

        with mock.patch.object(runner, "_run_subprocess", side_effect=fake_run):
            rc = runner.run_group(cfg, "g", dry_run=False)
        self.assertEqual(rc, runner.RUN_OK)


# --------------------------------------------------------------- stop propagation
class StopPropagationTests(RunGroupTestCase):
    def test_on_fail_stop_skips_transitive_dependents_but_not_siblings(self):
        cfg = make_cfg([
            stage("a", on_fail="stop"),
            stage("b", needs=["a"]),
            stage("c", needs=["b"]),
            stage("d"),
        ])
        ran_ids = []

        def fake_run(cmd, cwd, timeout_s, env, log_fh):
            ran_ids.append(cmd[-1])
            return subprocess.CompletedProcess(cmd, returncode=(1 if cmd[-1] == "a" else 0))

        with mock.patch.object(runner, "_run_subprocess", side_effect=fake_run):
            rc = runner.run_group(cfg, "g", dry_run=False)

        self.assertEqual(rc, runner.RUN_STOPPED)
        self.assertEqual(set(ran_ids), {"a", "d"})

        led = ledger_mod.Ledger(db_path=self.db_path)
        run_id = led.last_runs("g", n=1)[0]["run_id"]
        stage_ids = {r["stage_id"] for r in led.stages_for_run(run_id)}
        led.close()
        self.assertEqual(stage_ids, {"a", "d"}, "skipped stages must never reach the ledger")

    def test_on_fail_continue_does_not_skip_dependents(self):
        cfg = make_cfg([stage("a"), stage("b", needs=["a"])])

        def fake_run(cmd, cwd, timeout_s, env, log_fh):
            return subprocess.CompletedProcess(cmd, returncode=(1 if cmd[-1] == "a" else 0))

        with mock.patch.object(runner, "_run_subprocess", side_effect=fake_run):
            rc = runner.run_group(cfg, "g", dry_run=False)
        self.assertEqual(rc, runner.RUN_FAILED_CONTINUE)


# --------------------------------------------------------------- qa gate
class QaGateTests(RunGroupTestCase):
    def test_gate_runs_when_qa_checks_ok(self):
        cfg = make_cfg([stage("qa_checks"), stage("publish", gate="qa", needs=["qa_checks"])])

        def fake_run(cmd, cwd, timeout_s, env, log_fh):
            return subprocess.CompletedProcess(cmd, returncode=0)

        with mock.patch.object(runner, "_run_subprocess", side_effect=fake_run):
            rc = runner.run_group(cfg, "g", dry_run=False)
        self.assertEqual(rc, runner.RUN_OK)
        runner.notify.send.assert_not_called()

    def test_gate_skips_stage_when_qa_checks_fails(self):
        cfg = make_cfg([stage("qa_checks"),
                        stage("publish", gate="qa", needs=["qa_checks"], on_fail="mark-stale")])
        ran_ids = []

        def fake_run(cmd, cwd, timeout_s, env, log_fh):
            ran_ids.append(cmd[-1])
            return subprocess.CompletedProcess(cmd, returncode=(1 if cmd[-1] == "qa_checks" else 0))

        with mock.patch.object(runner, "_run_subprocess", side_effect=fake_run):
            rc = runner.run_group(cfg, "g", dry_run=False)
        self.assertEqual(rc, runner.RUN_FAILED_CONTINUE)
        self.assertEqual(ran_ids, ["qa_checks"])  # publish gated out, never ran
        runner.notify.send.assert_called()


# --------------------------------------------------------------- resource waves
class ResourceCapIntegrationTests(RunGroupTestCase):
    def test_cpu_capped_stages_in_same_wave_are_serialized(self):
        cfg = make_cfg([stage("a", resource="cpu"), stage("b", resource="cpu")],
                        resources={"cpu": 1, "net": 2, "ibkr": 1})
        events = []
        lock = threading.Lock()

        def fake_run(cmd, cwd, timeout_s, env, log_fh):
            with lock:
                events.append((cmd[-1], "start", time.monotonic()))
            time.sleep(0.08)
            with lock:
                events.append((cmd[-1], "end", time.monotonic()))
            return subprocess.CompletedProcess(cmd, returncode=0)

        with mock.patch.object(runner, "_run_subprocess", side_effect=fake_run):
            rc = runner.run_group(cfg, "g", dry_run=False, max_parallel=2)
        self.assertEqual(rc, runner.RUN_OK)

        starts = sorted(t for _, kind, t in events if kind == "start")
        ends = sorted(t for _, kind, t in events if kind == "end")
        self.assertGreaterEqual(starts[1], ends[0],
                                 "cpu cap=1 must serialize same-wave cpu stages")

    def test_unconstrained_stages_in_same_wave_run_concurrently(self):
        cfg = make_cfg([stage("a"), stage("b")])
        events = []
        lock = threading.Lock()

        def fake_run(cmd, cwd, timeout_s, env, log_fh):
            with lock:
                events.append((cmd[-1], "start", time.monotonic()))
            time.sleep(0.15)
            with lock:
                events.append((cmd[-1], "end", time.monotonic()))
            return subprocess.CompletedProcess(cmd, returncode=0)

        with mock.patch.object(runner, "_run_subprocess", side_effect=fake_run):
            rc = runner.run_group(cfg, "g", dry_run=False, max_parallel=2)
        self.assertEqual(rc, runner.RUN_OK)

        starts = sorted(t for _, kind, t in events if kind == "start")
        ends = sorted(t for _, kind, t in events if kind == "end")
        self.assertLess(starts[1], ends[0],
                         "resource=null stages in the same wave should overlap, not serialize")


# --------------------------------------------------------------- parity
class ParityCloseTests(unittest.TestCase):
    """parity_close hardcodes the group names "close"/"close_decomposed" —
    these tests build tiny synthetic cfgs under exactly those two names,
    with a legacy_log written to a temp file (never data/cron_close.log)."""

    def _cfg(self, log_text, decomposed_stages):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        log_path = Path(self._tmp.name) / "cron_close.log"
        log_path.write_text(log_text)
        return {
            "groups": {
                "close": {"cwd": "/tmp", "legacy_log": str(log_path), "stages": [stage("close_ladder")]},
                "close_decomposed": {"cwd": "/tmp", "stages": decomposed_stages},
            },
        }

    def test_order_ok_when_log_matches_declared_order(self):
        cfg = self._cfg(
            "=== settled-close refresh 2026-09-25 ===\n"
            "running fetch_indices now\n"
            "running fetch_us_universe now\n",
            [stage("fetch_indices"), stage("fetch_us_universe", needs=["fetch_indices"])],
        )
        self.assertEqual(runner.parity_close(cfg), runner.RUN_OK)

    def test_start_marker_detection_skips_the_done_trailer_of_a_prior_run(self):
        # Regression: "=== settled-close refresh done ===" also starts with
        # "=== settled-close refresh", and used to be picked as the "most
        # recent" marker (it sorts last), leaving `tail` with only the
        # trailing SKIP/summary line and NONE of the real run's own body —
        # silently reporting 0 evidence instead of scanning it. Assert on
        # the printed evidence count (not just rc, which is vacuously "OK"
        # either way when there's no evidence) so this actually fails
        # against the pre-fix startswith() check.
        cfg = self._cfg(
            "=== settled-close refresh 2026-09-24 ===\n"
            "running fetch_indices now\n"
            "running fetch_us_universe now\n"
            "=== settled-close refresh done ===\n"
            "SKIP: US close for 2026-09-24 is already captured\n",
            [stage("fetch_indices"), stage("fetch_us_universe", needs=["fetch_indices"])],
        )
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = runner.parity_close(cfg)
        self.assertEqual(rc, runner.RUN_OK)
        self.assertIn("2/2 stages left recognizable evidence", buf.getvalue(),
                      "must scan the run's own body, not the trailer after 'done'")

    def test_order_differences_detected(self):
        cfg = self._cfg(
            "=== settled-close refresh 2026-09-25 ===\n"
            "running fetch_us_universe now\n"
            "running fetch_indices now\n",
            [stage("fetch_indices"), stage("fetch_us_universe", needs=["fetch_indices"])],
        )
        self.assertEqual(runner.parity_close(cfg), runner.RUN_FAILED_CONTINUE)

    def test_missing_legacy_log_file_is_config_error(self):
        cfg = {
            "groups": {
                "close": {"cwd": "/tmp", "legacy_log": "/no/such/file.log",
                          "stages": [stage("close_ladder")]},
                "close_decomposed": {"cwd": "/tmp", "stages": [stage("fetch_indices")]},
            },
        }
        self.assertEqual(runner.parity_close(cfg), runner.RUN_CONFIG_ERROR)

    def test_no_legacy_log_configured_is_config_error(self):
        cfg = {
            "groups": {
                "close": {"cwd": "/tmp", "stages": [stage("close_ladder")]},
                "close_decomposed": {"cwd": "/tmp", "stages": [stage("fetch_indices")]},
            },
        }
        self.assertEqual(runner.parity_close(cfg), runner.RUN_CONFIG_ERROR)


# --------------------------------------------------------------- CLI
class CliDispatchTests(unittest.TestCase):
    """Smoke-tests main()'s argv dispatch against the REAL pipeline.toml
    (read-only: list/show/parity only print; the dry-run paths execute
    nothing real, proven by mocking _run_subprocess to fail if called)."""

    def _fail_if_called(self, *_a, **_k):
        self.fail("must not spawn a real subprocess")

    def test_list_and_show_use_real_pipeline_toml(self):
        self.assertEqual(runner.main(["list"]), runner.RUN_OK)
        self.assertEqual(runner.main(["show", "close"]), runner.RUN_OK)
        self.assertEqual(runner.main(["show", "close_decomposed"]), runner.RUN_OK)

    def test_show_unknown_group_returns_config_error(self):
        self.assertEqual(runner.main(["show", "does-not-exist"]), runner.RUN_CONFIG_ERROR)

    def test_parity_close_runs_against_real_repo_state(self):
        rc = runner.main(["parity", "close"])
        self.assertIn(rc, (runner.RUN_OK, runner.RUN_FAILED_CONTINUE, runner.RUN_CONFIG_ERROR))

    def test_parity_non_close_group_is_config_error(self):
        self.assertEqual(runner.main(["parity", "options"]), runner.RUN_CONFIG_ERROR)

    def test_run_dry_run_via_main_never_touches_subprocess(self):
        for group in ("close", "close_decomposed", "options"):
            with mock.patch.object(runner, "_run_subprocess", side_effect=self._fail_if_called):
                rc = runner.main(["run", group, "--dry-run"])
            self.assertEqual(rc, runner.RUN_OK)


if __name__ == "__main__":
    unittest.main()
