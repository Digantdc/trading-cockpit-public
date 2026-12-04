"""tests/test_gateway_watch_farms.py — locks down the farm-status evidence that
pipeline/gateway_watch.py added on 2026-10-01 (its module docstring, step 2b).

Incident: a competing login on the same IBKR username bumped the session and
the Gateway came back half-dead — hfarm OK, secdefsg OK, apachmds inactive and
NO usfarm/usopt/ushmds line at all — while reqSecDefOptParams timed out for
3h+. The probe said SECDEF_DOWN with the remedy "wait for it to return"; only
a full quit + relaunch fixed it. These tests pin the farm-name parser, the farm
table and us_farms_missing flag, the remedy switch (verdict names and exit
codes unchanged), the one-line summary's leading "GATEWAY <VERDICT>" token that
run_options.sh and options_gateway_watchdog.sh rely on, the queue plumbing that
carries the farm snapshot out of the probe thread, and the one-off phone push
when the remedy switches. Fully offline: probe_socket / the probe thread are
stubbed, no Gateway is touched.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "pipeline"))

import gateway_watch as gw  # noqa: E402

# The exact three farms the Gateway reported on 2026-10-01 — and nothing from the US.
HALF_DEAD = {
    "hfarm": {"kind": "mkt", "status": "ok", "code": 2104},
    "secdefsg": {"kind": "secdef", "status": "ok", "code": 2158},
    "apachmds": {"kind": "hmds", "status": "inactive", "code": 2107},
}
HEALTHY = dict(HALF_DEAD, **{
    "usfarm.nj": {"kind": "mkt", "status": "ok", "code": 2104},
    "ushmds": {"kind": "hmds", "status": "inactive", "code": 2107},
})


def _stub_probe(status, farms, connected=True, messages=()):
    def fake(*_a, **_k):
        return status, ["stub probe"], {"farms": farms, "messages": list(messages),
                                        "connected": connected}
    return fake


class FarmNameTests(unittest.TestCase):
    def test_tail_after_colon_and_after_upon_demand(self):
        cases = {
            "Market data farm connection is OK:usfarm.nj": "usfarm.nj",
            "Market data farm connection is OK:usfarm": "usfarm",
            "Market data farm connection is OK:hfarm": "hfarm",
            "Market data farm connection is broken:usopt": "usopt",
            "HMDS data farm connection is OK:ushmds": "ushmds",
            "HMDS data farm connection is inactive but should be available upon demand.apachmds": "apachmds",
            "HMDS data farm connection is inactive but should be available upon demand.ushmds": "ushmds",
            "Market data farm connection is inactive but should be available upon demand.usfarm.nj": "usfarm.nj",
            "Sec-def data farm connection is OK:secdefsg": "secdefsg",
            "Sec-def data farm connection is broken:secdefnj": "secdefnj",
        }
        for text, want in cases.items():
            with self.subTest(text=text):
                self.assertEqual(gw.farm_name(text), want)

    def test_codes_cover_every_farm_kind_and_state(self):
        self.assertEqual(set(gw.FARM_CODES), {2103, 2104, 2105, 2106, 2107, 2108, 2119, 2157, 2158})
        self.assertEqual({k for k, _ in gw.FARM_CODES.values()}, {"mkt", "hmds", "secdef"})
        self.assertTrue({s for _, s in gw.FARM_CODES.values()} <= set(gw.FARM_STATUS_ORDER))


class SummarizeFarmsTests(unittest.TestCase):
    def test_half_dead_signature_flags_missing_us_farms(self):
        block, missing, lines = gw.summarize_farms(HALF_DEAD, connected=True)
        self.assertEqual(block, {"ok": ["hfarm", "secdefsg"], "inactive": ["apachmds"],
                                 "connecting": [], "broken": []})
        self.assertIs(missing, True)
        self.assertEqual(lines[0], "farms: ok=hfarm,secdefsg inactive=apachmds")
        self.assertIn("NONE reported", lines[1])
        self.assertIn("only non-US farms", lines[1])

    def test_us_farms_present_clears_the_flag(self):
        _block, missing, lines = gw.summarize_farms(HEALTHY, connected=True)
        self.assertIs(missing, False)
        self.assertEqual(lines[1], "US farms: usfarm.nj=ok ushmds=inactive")

    def test_never_connected_is_not_a_verdict_on_us_farms(self):
        self.assertEqual(gw.summarize_farms({}, connected=False),
                         ({"ok": [], "inactive": [], "connecting": [], "broken": []}, None, []))

    def test_connected_but_silent_gateway_says_so(self):
        _block, missing, lines = gw.summarize_farms({}, connected=True)
        self.assertIs(missing, True)
        self.assertEqual(len(lines), 1)
        self.assertIn("no farm status at all", lines[0])


class ClassifyTests(unittest.TestCase):
    def setUp(self):
        self.sock_ok = mock.patch.object(gw, "probe_socket", return_value=(True, "socket connect ok"))
        self.sock_ok.start()
        self.addCleanup(self.sock_ok.stop)

    def test_secdef_down_without_us_farms_switches_remedy_only(self):
        with mock.patch.object(gw, "bounded_probe",
                               _stub_probe("secdef_down", HALF_DEAD,
                                           messages=["2104 Market data farm connection is OK:hfarm"])):
            r = gw.classify_gateway()
        self.assertEqual(r["verdict"], "SECDEF_DOWN")            # verdict name unchanged
        self.assertEqual(gw.EXIT_CODE[r["verdict"]], 4)         # exit code unchanged
        self.assertEqual(r["remedy"], gw.REMEDY_SECDEF_DOWN_NO_US_FARMS)
        self.assertIn("QUIT and relaunch", r["remedy"])
        self.assertIs(r["us_farms_missing"], True)
        self.assertEqual(r["farms"]["inactive"], ["apachmds"])
        self.assertEqual(r["farm_messages"], ["2104 Market data farm connection is OK:hfarm"])
        line = gw.human_line(r)
        self.assertTrue(line.startswith("GATEWAY SECDEF_DOWN ("), line)   # the parsed token
        self.assertIn("US farms (usfarm/usopt/ushmds): NONE reported", line)

    def test_secdef_down_with_us_farms_keeps_wait_remedy(self):
        with mock.patch.object(gw, "bounded_probe", _stub_probe("secdef_down", HEALTHY)):
            r = gw.classify_gateway()
        self.assertEqual(r["verdict"], "SECDEF_DOWN")
        self.assertEqual(r["remedy"], gw.REMEDY["SECDEF_DOWN"])
        self.assertIs(r["us_farms_missing"], False)

    def test_other_verdicts_never_take_the_relaunch_remedy(self):
        for status, verdict in (("ok", "OK"), ("secdef_degraded", "SECDEF_DEGRADED"),
                                ("hang_qualify", "WEDGED"), ("error_connect", "UNKNOWN")):
            with self.subTest(status=status), \
                    mock.patch.object(gw, "bounded_probe", _stub_probe(status, HALF_DEAD)):
                r = gw.classify_gateway()
            self.assertEqual(r["verdict"], verdict)
            self.assertEqual(r["remedy"], gw.REMEDY[verdict])
            self.assertIs(r["us_farms_missing"], True)           # still reported as evidence

    def test_down_has_null_farm_fields(self):
        with mock.patch.object(gw, "probe_socket", return_value=(False, "socket connect failed")):
            r = gw.classify_gateway()
        self.assertEqual(r["verdict"], "DOWN")
        self.assertIsNone(r["farms"])
        self.assertIsNone(r["farm_messages"])
        self.assertIsNone(r["us_farms_missing"])
        self.assertEqual(r["remedy"], gw.REMEDY["DOWN"])

    def test_verdict_table_and_exit_codes_unchanged(self):
        self.assertEqual(gw.EXIT_CODE, {"OK": 0, "SECDEF_DEGRADED": 0, "UNKNOWN": 1,
                                        "DOWN": 2, "WEDGED": 3, "SECDEF_DOWN": 4})
        self.assertEqual(set(gw.REMEDY), set(gw.EXIT_CODE))

    def test_hard_cap_keeps_its_margin_over_the_inner_budgets(self):
        inner = gw.CONNECT_TIMEOUT + gw.FARM_WINDOW + gw.QUALIFY_TIMEOUT + 2 * gw.SECDEF_TIMEOUT
        self.assertGreaterEqual(gw.HARD_TIMEOUT - inner, 3.0,
                                "a tight margin races the inner timeouts (module docstring)")


class ProbePlumbingTests(unittest.TestCase):
    def test_bounded_probe_returns_the_last_farm_snapshot(self):
        def fake_thread_body(host, port, client_id, out):
            out.put(("milestone", None, "connecting..."))
            out.put(("milestone", "connected", "ib.connect ok"))
            out.put(("farms", ({"hfarm": HALF_DEAD["hfarm"]}, ["2104 ...:hfarm"]), None))
            out.put(("milestone", "qualified", "conId=1"))
            out.put(("farms", (HALF_DEAD, ["2104 ...:hfarm", "2158 ...:secdefsg"]), None))
            out.put(("result", "secdef_down", "secdef 0/2 controls answered"))
        with mock.patch.object(gw, "_bounded_probe", fake_thread_body):
            status, evidence, info = gw.bounded_probe("h", 1, client_id=99, hard_timeout=2.0)
        self.assertEqual(status, "secdef_down")
        self.assertEqual(info["farms"], HALF_DEAD)
        self.assertEqual(info["messages"], ["2104 ...:hfarm", "2158 ...:secdefsg"])
        self.assertIs(info["connected"], True)
        self.assertNotIn(None, evidence)                          # farm items add no evidence text


class PushTests(unittest.TestCase):
    RESULT = {"verdict": "SECDEF_DOWN", "us_farms_missing": True, "remedy": "relaunch"}

    def test_remedy_switch_pushes_once_under_its_own_key(self):
        with mock.patch("cockpit.notify.send") as send:
            gw._push_transition("SECDEF_DOWN", self.RESULT, prev_doc={"verdict": "SECDEF_DOWN"})
        send.assert_called_once()
        self.assertEqual(send.call_args.kwargs["key"], "gateway-SECDEF_DOWN-no-us-farms")
        self.assertEqual(send.call_args.args[1], "relaunch")

    def test_no_repeat_push_once_the_flag_is_on_record(self):
        with mock.patch("cockpit.notify.send") as send:
            gw._push_transition("SECDEF_DOWN", self.RESULT,
                                prev_doc={"verdict": "SECDEF_DOWN", "us_farms_missing": True})
        send.assert_not_called()

    def test_same_verdict_without_the_flag_stays_quiet(self):
        with mock.patch("cockpit.notify.send") as send:
            gw._push_transition("SECDEF_DOWN", dict(self.RESULT, us_farms_missing=False),
                                prev_doc={"verdict": "SECDEF_DOWN"})
        send.assert_not_called()


if __name__ == "__main__":
    unittest.main()
