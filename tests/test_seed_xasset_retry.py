"""Offline tests for the cross-asset upsert's throttle handling
(pipeline/seed_xasset_history.py, 2026-11-08).

The incident: on the 11-06 and 11-07 close runs TradingView banned the IP
("banned by ip") while the job's own ETF chain held four chart sockets. Every
--until-done child got 0 rows after 5 ConnectionClosedOK errors on the same head
symbols, the old fixed 6 x 60 s loop gave up inside ~13 minutes, and
regime.json + macro_insights.json stayed a session behind until a hand rerun.

Locked down here: the ban frame is read as a ban (and stops the run at once),
throttled runs back off 120/240/480 s within the budget, a recovered run resets
the gap, failed symbols rotate behind the rest, bad-symbol runs end the loop
instead of backing off, and --late-retry only acts when the loop gave up and
returns rc 10 when rows land. No network: the socket, child runs and sleep are
stubbed and the state file lives in a temp dir."""
import asyncio
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import seed_xasset_history as S  # noqa: E402
import xasset_store as XS  # noqa: E402

BAN_CLOSE = "ConnectionClosedOK: received 1000 (OK); then sent 1000 (OK)"   # the 11-06 / 11-07 log text
REG = {s: {"kind": "etf", "active": True} for s in ("A", "B", "C", "D", "E", "F", "G")}


class _Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._saved = (XS.STATE, XS.registry, XS.backup_once, S._closed_open_bars)
        XS.STATE = Path(self.tmp.name) / "xasset_seed_state.json"
        XS.registry = lambda reload=False: REG
        XS.backup_once = lambda: None
        S._closed_open_bars = lambda now: set()
        self.now = S._now_utc()

    def tearDown(self):
        XS.STATE, XS.registry, XS.backup_once, S._closed_open_bars = self._saved
        self.tmp.cleanup()

    def ts(self, hours_ago):
        return str(self.now - pd.Timedelta(hours=hours_ago))

    def write_state(self, symbols, runs=(), until_done=None):
        st = {"symbols": symbols, "runs": list(runs), "probe_check": {}}
        if until_done:
            st["until_done"] = until_done
        S.save_state(st)

    def add_run(self, ok, err, throttle, rows=0, stopped=None, clear=()):
        """What a child run leaves behind: a run record, and last_ok for symbols it pulled."""
        st = S.load_state()
        for s in clear:
            st["symbols"].setdefault(s, {}).update(last_ok_utc=str(S._now_utc()), err=None)
        st["runs"].append({"mode": "upsert", "start_utc": str(S._now_utc()), "ok": ok, "err": err,
                           "throttle": throttle, "rows": rows, "stopped": stopped})
        S.save_state(st)


class ThrottleClassification(unittest.TestCase):
    def test_ban_texts_are_throttle_bad_symbols_are_not(self):
        self.assertTrue(S.is_throttle(BAN_CLOSE))
        self.assertTrue(S.is_throttle("protocol_error ['banned by ip']"))
        self.assertTrue(S.is_throttle("gaierror: [Errno 8] nodename nor servname provided, or not known"))
        self.assertFalse(S.is_throttle("symbol_error ['cs_x', 'sds_sym_1', 'invalid symbol']"))
        self.assertFalse(S.is_throttle("timeout"))
        self.assertFalse(S.is_throttle(None))

    def test_run_throttled(self):
        self.assertTrue(S.run_throttled({"ok": 0, "err": 5, "throttle": 5, "stopped": "5 consecutive errors"}))
        self.assertTrue(S.run_throttled({"ok": 0, "err": 1, "throttle": 1, "stopped": "TradingView ban at A"}))
        self.assertFalse(S.run_throttled({"ok": 0, "err": 5, "throttle": 0}))     # bad symbols
        self.assertFalse(S.run_throttled({"ok": 3, "err": 5, "throttle": 5}))     # partly through
        self.assertFalse(S.run_throttled(None))


class RawPullReadsTheBanFrame(unittest.TestCase):
    def test_protocol_error_frame_becomes_the_error(self):
        frame = json.dumps({"m": "protocol_error", "p": ["banned by ip"]})

        class WS:
            def __init__(self):
                self.sent = 0

            async def __aenter__(self):
                return self

            async def __aexit__(self, *a):
                return False

            async def send(self, m):
                self.sent += 1

            async def recv(self):
                if getattr(self, "_done", False):
                    raise ConnectionError("closed")   # the bare close the old code reported
                self._done = True
                return f"~m~{len(frame)}~m~{frame}"

        fake_ws = types.ModuleType("websockets")
        fake_ws.connect = lambda *a, **k: WS()
        fake_tv = types.SimpleNamespace(WS="wss://x", CTX=None, _rid=lambda p: p + "1",
                                        _enc=lambda m, p: json.dumps({"m": m, "p": p}))
        saved_mod, saved_t = sys.modules.get("websockets"), S._T
        sys.modules["websockets"], S._T = fake_ws, fake_tv
        try:
            bars, err = asyncio.run(S._raw_pull("AMEX:EWA", 20))
        finally:
            S._T = saved_t
            if saved_mod is None:
                sys.modules.pop("websockets", None)
            else:
                sys.modules["websockets"] = saved_mod
        self.assertEqual(bars, {})
        self.assertIn("banned by ip", err)
        self.assertTrue(err.startswith("protocol_error"))


class BanStopsTheRunAtOnce(_Base):
    def test_first_ban_stops_the_run(self):
        self.write_state({})
        calls = []

        async def fake_pull(sym, n, backadj=False, stall=15.0):
            calls.append(sym)
            return {}, "protocol_error ['banned by ip']"

        saved = S._raw_pull
        S._raw_pull = fake_pull
        try:
            run = S.pull_symbols(["A", "B", "C", "D", "E", "F"], 20, S.load_state(), "upsert")
        finally:
            S._raw_pull = saved
        self.assertEqual(calls, ["A"])
        self.assertEqual((run["ok"], run["err"], run["throttle"]), (0, 1, 1))
        self.assertTrue(run["stopped"].startswith("TradingView ban"))
        self.assertTrue(S.run_throttled(run))


class DueRotation(_Base):
    def test_failed_symbols_go_behind_and_take_turns(self):
        self.write_state({
            # never ok, failed 1 h ago; ok 48 h ago then failed 3 h ago; failed 10 min ago
            "A": {"err": BAN_CLOSE, "last_err_utc": self.ts(1)},
            "B": {"last_ok_utc": self.ts(48), "err": BAN_CLOSE, "last_err_utc": self.ts(3)},
            "C": {"last_ok_utc": self.ts(48), "err": BAN_CLOSE, "last_err_utc": self.ts(0.2)},
            "D": {"last_ok_utc": self.ts(20), "err": None},
            "E": {"last_ok_utc": self.ts(30), "err": None},
            "F": {"last_ok_utc": self.ts(2), "err": None},     # not due (< 12 h)
            "G": {},                                            # never pulled: first
        })
        self.assertEqual(S._due(S.load_state()), ["G", "E", "D", "B", "A", "C"])


class UntilDoneBackOff(_Base):
    def banned_state(self):
        self.write_state({s: {"last_ok_utc": self.ts(30)} for s in REG})

    def test_ban_backs_off_120_240_480_within_budget(self):
        self.banned_state()
        gaps = []
        first = {"ok": 0, "err": 5, "throttle": 5, "stopped": "5 consecutive errors at A"}
        rec = S.until_done(20, 80, first, wait_budget=900, sleep=gaps.append,
                           run_child=lambda b, l: self.add_run(0, 5, 5, stopped="5 consecutive errors"))
        self.assertEqual(gaps, [120, 240, 480])
        self.assertEqual(rec["outcome"], "throttled")
        self.assertEqual(rec["children"], 3)
        self.assertLessEqual(rec["waited_s"], 900)
        self.assertEqual(S.load_state()["until_done"]["outcome"], "throttled")

    def test_recovery_resets_the_gap(self):
        self.banned_state()
        gaps, script = [], [
            lambda: self.add_run(0, 5, 5, stopped="5 consecutive errors"),   # still banned
            lambda: self.add_run(4, 0, 0, rows=80, clear=["A", "B", "C", "D"]),  # ban lifted
            lambda: self.add_run(3, 0, 0, rows=60, clear=["E", "F", "G"]),   # rest
        ]
        first = {"ok": 0, "err": 5, "throttle": 5, "stopped": "5 consecutive errors at A"}
        rec = S.until_done(20, 80, first, sleep=gaps.append, run_child=lambda b, l: script.pop(0)())
        self.assertEqual(gaps, [120, 240, 60])
        self.assertEqual(rec["outcome"], "done")
        self.assertEqual(rec["left"], 0)

    def test_bad_symbols_end_the_loop_without_back_off(self):
        self.banned_state()
        gaps = []
        first = {"ok": 0, "err": 5, "throttle": 0, "stopped": "5 consecutive errors at A"}
        rec = S.until_done(20, 80, first, sleep=gaps.append,
                           run_child=lambda b, l: self.add_run(0, 5, 0, stopped="5 consecutive errors"))
        self.assertEqual(gaps, [60])            # one rotated retry, then stop
        self.assertEqual(rec["outcome"], "stuck")

    def test_nothing_due_is_done_at_once(self):
        self.write_state({s: {"last_ok_utc": self.ts(1)} for s in REG})
        gaps = []
        rec = S.until_done(20, 80, None, sleep=gaps.append, run_child=lambda b, l: self.fail("no child"))
        self.assertEqual((gaps, rec["outcome"]), ([], "done"))


class LateRetry(_Base):
    def pull_ok(self, syms, bars, st, label):
        self.pulled = (list(syms), label)
        self.add_run(len(syms), 0, 0, rows=20 * len(syms), clear=syms)
        return {"ok": len(syms), "err": 0, "rows": 20 * len(syms), "stopped": None}

    def test_no_record_or_done_does_nothing(self):
        for ud in (None, {"outcome": "done", "at_utc": self.ts(0.5)}, {"outcome": "stuck", "at_utc": self.ts(0.5)}):
            self.write_state({s: {"last_ok_utc": self.ts(30)} for s in REG}, until_done=ud)
            rc = S.late_retry(20, 80, sleep=lambda g: self.fail("slept"), run_child=lambda b, l: self.fail("child"),
                              pull=lambda *a: self.fail("pulled"))
            self.assertEqual(rc, 0)

    def test_after_a_throttled_loop_it_pulls_and_returns_rc10(self):
        self.write_state({s: {"last_ok_utc": self.ts(30)} for s in REG},
                         until_done={"outcome": "throttled", "at_utc": self.ts(0.4), "left": 7})
        rc = S.late_retry(20, 80, sleep=lambda g: self.fail("slept"), run_child=lambda b, l: self.fail("child"),
                          pull=self.pull_ok)
        self.assertEqual(rc, S.LATE_ROWS_RC)
        self.assertEqual(self.pulled[1], "upsert-late")
        self.assertEqual(sorted(self.pulled[0]), sorted(REG))
        self.assertEqual(S.load_state()["until_done"]["outcome"], "done")

    def test_still_banned_returns_0(self):
        self.write_state({s: {"last_ok_utc": self.ts(30)} for s in REG},
                         until_done={"outcome": "throttled", "at_utc": self.ts(0.4), "left": 7})

        def pull_banned(syms, bars, st, label):
            self.add_run(0, 1, 1, stopped="TradingView ban at A")
            return {"ok": 0, "err": 1, "throttle": 1, "rows": 0, "stopped": "TradingView ban at A"}

        gaps = []
        rc = S.late_retry(20, 80, wait_budget=600, sleep=gaps.append,
                          run_child=lambda b, l: self.add_run(0, 1, 1, stopped="TradingView ban at A"),
                          pull=pull_banned)
        self.assertEqual(rc, 0)
        self.assertEqual(gaps, [120, 240])     # 480 more would pass the 600 s budget
        self.assertEqual(S.load_state()["until_done"]["outcome"], "throttled")


if __name__ == "__main__":
    unittest.main()
