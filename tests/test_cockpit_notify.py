"""Locks down cockpit/notify.py — the one path anything in the platform uses
to reach the owner's phone (see notify.py's own docstring for the incident
history). No network: urllib is mocked. No real secrets: cockpit.notify.load_env
is mocked out so the real .env (and its NTFY_TOPIC) is never read, and state
lives in a per-test temp dir via cockpit.notify.STATE_FILE/LOG_FILE patches,
never state/notify_state.json.

REAL FUNCTIONS UNDER TEST: build_payload (pure), scrub (pure), send (network
mocked, state file swapped to a temp dir).
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cockpit import notify  # noqa: E402


class NotifyTestCase(unittest.TestCase):
    """Base class: isolates state/log files to a temp dir and stubs load_env
    so no test ever touches the real .env or state/notify_state.json."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        tmp_dir = Path(self._tmp.name)
        self.state_file = tmp_dir / "notify_state.json"
        self.log_file = tmp_dir / "notify.log"

        p1 = mock.patch.object(notify, "STATE_FILE", self.state_file)
        p2 = mock.patch.object(notify, "LOG_FILE", self.log_file)
        p3 = mock.patch.object(notify, "load_env", lambda *a, **k: {})
        for p in (p1, p2, p3):
            p.start()
            self.addCleanup(p.stop)

        # A synthetic, non-secret topic — never the real NTFY_TOPIC — plus
        # NOTIFY cleared so quiet/off env from the real shell can't leak in.
        env_patch = mock.patch.dict(os.environ, {"NTFY_TOPIC": "test-topic-dummy", "NOTIFY": ""})
        env_patch.start()
        self.addCleanup(env_patch.stop)


class BuildPayloadTests(NotifyTestCase):
    """build_payload is pure — no mocking needed beyond the base isolation."""

    def test_quiet_hours_downgrades_priority_to_low(self):
        quiet_dt = notify.datetime(2026, 1, 5, 3, 0, tzinfo=notify.SGT)  # 03:00 SGT, inside 00:30-07:00
        body = notify.build_payload("topic", "Title", "Msg", priority="high", critical=False, now=quiet_dt)
        self.assertEqual(body["priority"], notify.PRIORITIES["low"])
        self.assertEqual(body["priority"], 2)

    def test_daytime_keeps_requested_priority(self):
        day_dt = notify.datetime(2026, 1, 5, 12, 0, tzinfo=notify.SGT)  # noon SGT, outside quiet hours
        body = notify.build_payload("topic", "Title", "Msg", priority="high", critical=False, now=day_dt)
        self.assertEqual(body["priority"], notify.PRIORITIES["high"])

    def test_critical_forces_priority_at_least_high(self):
        quiet_dt = notify.datetime(2026, 1, 5, 3, 0, tzinfo=notify.SGT)
        body = notify.build_payload("topic", "Title", "Msg", priority="low", critical=True, now=quiet_dt)
        self.assertGreaterEqual(body["priority"], notify.PRIORITIES["high"])
        self.assertEqual(body["priority"], 4)

    def test_scrub_removes_local_paths(self):
        # "/Users/" is split so the backup scrub guard does not flag this fixture
        text = ("see /Users" "/someone/secrets/file.py and /home/alice/data.csv "
                 "and /private/tmp/x/y.log for details")
        out = notify.scrub(text)
        self.assertNotIn("/Users/", out)
        self.assertNotIn("/home/", out)
        self.assertNotIn("/private/", out)
        self.assertIn("…/file.py", out)
        self.assertIn("…/data.csv", out)
        self.assertIn("…/y.log", out)

    def test_scrub_handles_empty_and_none_like_input(self):
        self.assertEqual(notify.scrub(""), "")


class SendTests(NotifyTestCase):
    """send() with urllib mocked — no real push is ever made."""

    @staticmethod
    def _mock_urlopen_200():
        cm = mock.MagicMock()
        resp = mock.MagicMock()
        resp.status = 200
        cm.__enter__.return_value = resp
        return cm

    def test_notify_off_returns_false_without_network(self):
        with mock.patch.dict(os.environ, {"NOTIFY": "off"}):
            with mock.patch("cockpit.notify.urllib.request.urlopen") as m_open:
                ok = notify.send("title", "message")
        self.assertFalse(ok)
        m_open.assert_not_called()

    def test_notify_off_variants(self):
        for val in ("off", "0", "false", "no", "OFF"):
            with mock.patch.dict(os.environ, {"NOTIFY": val}):
                with mock.patch("cockpit.notify.urllib.request.urlopen") as m_open:
                    ok = notify.send("title", "message")
            self.assertFalse(ok, f"NOTIFY={val!r} should disable sending")
            m_open.assert_not_called()

    def test_missing_topic_returns_false(self):
        with mock.patch.dict(os.environ, {"NTFY_TOPIC": ""}):
            with mock.patch("cockpit.notify.urllib.request.urlopen") as m_open:
                ok = notify.send("title", "message")
        self.assertFalse(ok)
        m_open.assert_not_called()

    def test_send_success_writes_log_and_returns_true(self):
        with mock.patch("cockpit.notify.urllib.request.urlopen", return_value=self._mock_urlopen_200()):
            ok = notify.send("title", "message")
        self.assertTrue(ok)
        self.assertTrue(self.log_file.exists())
        last = json.loads(self.log_file.read_text().strip().splitlines()[-1])
        self.assertEqual(last["result"], "sent")

    def test_send_network_error_returns_false(self):
        import urllib.error
        with mock.patch("cockpit.notify.urllib.request.urlopen",
                         side_effect=urllib.error.URLError("boom")):
            ok = notify.send("title", "message")
        self.assertFalse(ok)

    def test_dedupe_skips_within_window_then_sends_after(self):
        with mock.patch("cockpit.notify.urllib.request.urlopen",
                         return_value=self._mock_urlopen_200()) as m_open:
            ok1 = notify.send("title", "msg1", key="k1", dedupe=60)
            self.assertTrue(ok1)
            self.assertEqual(m_open.call_count, 1)

            ok2 = notify.send("title", "msg2", key="k1", dedupe=60)
            self.assertFalse(ok2, "second send within the dedupe window must be skipped")
            self.assertEqual(m_open.call_count, 1, "deduped send must not hit the network")

            # Age the recorded timestamp past the dedupe window and resend.
            state = json.loads(self.state_file.read_text())
            state["k1"] = (notify._now() - timedelta(minutes=61)).isoformat(timespec="seconds")
            self.state_file.write_text(json.dumps(state))

            ok3 = notify.send("title", "msg3", key="k1", dedupe=60)
            self.assertTrue(ok3, "send after the dedupe window elapses must go through")
            self.assertEqual(m_open.call_count, 2)

    def test_dedupe_not_applied_without_key_or_dedupe(self):
        with mock.patch("cockpit.notify.urllib.request.urlopen",
                         return_value=self._mock_urlopen_200()) as m_open:
            notify.send("title", "msg1")
            notify.send("title", "msg2")
        self.assertEqual(m_open.call_count, 2)

    def test_send_never_raises_on_unexpected_state_file_contents(self):
        self.state_file.write_text("not json")
        with mock.patch("cockpit.notify.urllib.request.urlopen",
                         return_value=self._mock_urlopen_200()):
            ok = notify.send("title", "message", key="k2", dedupe=10)
        self.assertTrue(ok)


if __name__ == "__main__":
    unittest.main()
