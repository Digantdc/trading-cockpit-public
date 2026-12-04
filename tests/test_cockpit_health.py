"""Unit tests for cockpit/health.py and cockpit/serve_routes.py (lane B-C).

No network, no real state/health.json: every I/O-touching test isolates its
own temp dir via mock.patch.object (same pattern as test_cockpit_notify.py).
The pure helpers (is_trading_session, sessions_behind, freshness_level,
hold_level, size_level, worse_transitions, digest_lines) need no isolation at
all and are exercised directly, table-driven where the spec is a threshold.

serve_routes tests never call health.collect() for real (that shells out via
ops_status — subprocess/file reads appropriate for a live board, not a unit
test): _health_json_bytes is exercised with health.collect/write/load_prev
mocked out, matching serve_routes.py's own "pure, stdlib-request-object-free"
design.
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cockpit import health  # noqa: E402
from cockpit import serve_routes  # noqa: E402


# ==========================================================================
# Session staleness — is_trading_session / sessions_behind / freshness_level
# ==========================================================================
class TradingSessionTests(unittest.TestCase):
    def test_ordinary_weekday_is_a_session(self):
        self.assertTrue(health.is_trading_session(date(2026, 9, 24)))  # Thursday

    def test_saturday_and_sunday_are_not_sessions(self):
        self.assertFalse(health.is_trading_session(date(2026, 9, 26)))  # Saturday
        self.assertFalse(health.is_trading_session(date(2026, 9, 27)))  # Sunday

    def test_nyse_holiday_is_not_a_session(self):
        self.assertFalse(health.is_trading_session(date(2026, 9, 7)))  # Labor Day 2026
        self.assertFalse(health.is_trading_session(date(2027, 1, 1)))  # New Year 2027

    def test_day_after_holiday_is_a_session(self):
        self.assertTrue(health.is_trading_session(date(2026, 9, 8)))

    def test_far_future_past_holiday_table_falls_back_to_weekday_only(self):
        # 2030 has no entry in NYSE_HOLIDAYS at all -- must not raise, must not
        # treat every day as a holiday; only weekends are excluded.
        self.assertTrue(health.is_trading_session(date(2030, 1, 2)))   # Wednesday
        self.assertFalse(health.is_trading_session(date(2030, 1, 5)))  # Saturday


class SessionsBehindTests(unittest.TestCase):
    def test_latest_is_today_or_later_is_zero(self):
        today = date(2026, 9, 25)
        self.assertEqual(health.sessions_behind(today, today), 0)
        self.assertEqual(health.sessions_behind(today + timedelta(days=1), today), 0)

    def test_day_after_a_healthy_close_run_is_zero_not_one(self):
        # latest == today's previous session (the normal, just-ran-this-morning
        # state) -- 0 sessions are strictly between Thu 09-24 and Fri 09-25.
        self.assertEqual(health.sessions_behind(date(2026, 9, 24), date(2026, 9, 25)), 0)

    def test_one_session_gap_with_no_weekend_between(self):
        # Wed 09-23 (latest) -> Fri 09-25 (today): Thu 09-24 is the one
        # session strictly between them.
        self.assertEqual(health.sessions_behind(date(2026, 9, 23), date(2026, 9, 25)), 1)

    def test_weekend_between_does_not_count_as_a_session(self):
        # Fri 09-25 (latest) -> Mon 09-28 (today): Sat/Sun aren't sessions.
        self.assertEqual(health.sessions_behind(date(2026, 9, 25), date(2026, 9, 28)), 0)

    def test_holiday_between_does_not_count(self):
        # Fri 09-04 (latest) -> Tue 09-08 (today): Mon 09-07 is Labor Day.
        self.assertEqual(health.sessions_behind(date(2026, 9, 4), date(2026, 9, 8)), 0)

    def test_genuinely_stuck_pipeline_counts_multiple_sessions(self):
        # Mon 09-21 (latest) -> Fri 09-25 (today): Tue/Wed/Thu all count = 3.
        self.assertEqual(health.sessions_behind(date(2026, 9, 21), date(2026, 9, 25)), 3)


class FreshnessLevelTests(unittest.TestCase):
    def test_no_usable_latest_date_is_amber(self):
        level, behind = health.freshness_level(None, date(2026, 9, 25))
        self.assertEqual(level, "AMBER")
        self.assertIsNone(behind)

    def test_weekend_today_is_always_green_even_if_behind(self):
        # latest is Mon 09-21; today is Sat 09-26 -- 3 sessions would normally
        # be RED, but a weekend "today" never alerts.
        level, behind = health.freshness_level(date(2026, 9, 21), date(2026, 9, 26))
        self.assertEqual(level, "GREEN")
        self.assertGreaterEqual(behind, 2)

    def test_weekday_zero_behind_is_green(self):
        level, _ = health.freshness_level(date(2026, 9, 24), date(2026, 9, 25))
        self.assertEqual(level, "GREEN")

    def test_weekday_one_behind_is_amber_not_red(self):
        level, behind = health.freshness_level(date(2026, 9, 23), date(2026, 9, 25))
        self.assertEqual(level, "AMBER")
        self.assertEqual(behind, 1)

    def test_weekday_two_or_more_behind_is_red(self):
        level, behind = health.freshness_level(date(2026, 9, 21), date(2026, 9, 25))
        self.assertEqual(level, "RED")
        self.assertEqual(behind, 3)


# ==========================================================================
# .deploy-hold age
# ==========================================================================
class HoldLevelTests(unittest.TestCase):
    def test_no_file_is_green(self):
        self.assertEqual(health.hold_level(False, 999), "GREEN")

    def test_present_under_24h_is_amber(self):
        self.assertEqual(health.hold_level(True, 0.0), "AMBER")
        self.assertEqual(health.hold_level(True, 23.9), "AMBER")

    def test_present_over_24h_is_red(self):
        self.assertEqual(health.hold_level(True, 24.1), "RED")

    def test_exactly_24h_boundary_is_still_amber(self):
        self.assertEqual(health.hold_level(True, 24.0), "AMBER")


class CheckDeployHoldTests(unittest.TestCase):
    """End-to-end through the real file-stat wrapper, on a temp file."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / ".deploy-hold"

    def test_missing_file_is_green(self):
        c = health.check_deploy_hold(path=self.path)
        self.assertEqual(c["level"], "GREEN")

    def test_fresh_file_is_amber(self):
        self.path.write_text("x")
        now = datetime.now(timezone.utc)
        c = health.check_deploy_hold(path=self.path, now=now)
        self.assertEqual(c["level"], "AMBER")

    def test_stale_file_is_red(self):
        self.path.write_text("x")
        old_ts = (datetime.now(timezone.utc) - timedelta(hours=30)).timestamp()
        os.utime(self.path, (old_ts, old_ts))
        c = health.check_deploy_hold(path=self.path, now=datetime.now(timezone.utc))
        self.assertEqual(c["level"], "RED")
        self.assertIn("h old", c["summary"])


# ==========================================================================
# Size / disk / wrangler thresholds -- cheap, pure, boundary-exact
# ==========================================================================
class ThresholdTests(unittest.TestCase):
    def test_size_level_boundaries(self):
        self.assertEqual(health.size_level(21.9), "GREEN")
        self.assertEqual(health.size_level(22.0), "AMBER")
        self.assertEqual(health.size_level(24.4), "AMBER")
        self.assertEqual(health.size_level(24.5), "RED")

    def test_disk_level_boundaries(self):
        self.assertEqual(health.disk_level(15.0), "GREEN")
        self.assertEqual(health.disk_level(14.9), "AMBER")
        self.assertEqual(health.disk_level(5.0), "AMBER")
        self.assertEqual(health.disk_level(4.9), "RED")

    def test_wrangler_level_has_no_red(self):
        self.assertEqual(health.wrangler_level(None), "AMBER")
        self.assertEqual(health.wrangler_level(-5.0), "AMBER")
        self.assertEqual(health.wrangler_level(0.0), "GREEN")
        self.assertEqual(health.wrangler_level(999.0), "GREEN")


# ==========================================================================
# worse_transitions -- the whole point of --notify
# ==========================================================================
class WorseTransitionsTests(unittest.TestCase):
    def test_no_prior_run_treats_missing_ids_as_green_baseline(self):
        cur = [{"id": "qa", "level": "RED", "summary": "x"}]
        out = health.worse_transitions(None, cur)
        self.assertEqual(out, cur)

    def test_brand_new_red_check_counts_as_worse(self):
        prev = [{"id": "a", "level": "GREEN"}]
        cur = [{"id": "a", "level": "GREEN", "summary": "x"},
               {"id": "b", "level": "RED", "summary": "new"}]
        out = health.worse_transitions(prev, cur)
        self.assertEqual([c["id"] for c in out], ["b"])

    def test_green_to_amber_is_worse(self):
        prev = [{"id": "a", "level": "GREEN"}]
        cur = [{"id": "a", "level": "AMBER", "summary": "x"}]
        out = health.worse_transitions(prev, cur)
        self.assertEqual(len(out), 1)

    def test_steady_red_is_not_worse(self):
        prev = [{"id": "a", "level": "RED"}]
        cur = [{"id": "a", "level": "RED", "summary": "still bad"}]
        self.assertEqual(health.worse_transitions(prev, cur), [])

    def test_improvement_is_not_worse(self):
        prev = [{"id": "a", "level": "RED"}]
        cur = [{"id": "a", "level": "AMBER", "summary": "better"}]
        self.assertEqual(health.worse_transitions(prev, cur), [])

    def test_mixed_batch_returns_only_the_worsened_ones(self):
        prev = [{"id": "a", "level": "RED"}, {"id": "b", "level": "GREEN"}, {"id": "c", "level": "AMBER"}]
        cur = [
            {"id": "a", "level": "AMBER", "summary": "improved"},
            {"id": "b", "level": "RED", "summary": "worsened"},
            {"id": "c", "level": "AMBER", "summary": "unchanged"},
        ]
        out = health.worse_transitions(prev, cur)
        self.assertEqual([c["id"] for c in out], ["b"])


class NotifyWorseTests(unittest.TestCase):
    """notify_worse's own glue: calls notify.send iff worse, never otherwise."""

    def test_nothing_worse_never_calls_send(self):
        prev_doc = {"checks": [{"id": "a", "level": "RED"}]}
        cur_doc = {"overall": "RED", "checks": [{"id": "a", "level": "RED", "summary": "still bad"}]}
        with mock.patch("cockpit.health.notify.send") as m_send:
            pushed = health.notify_worse(cur_doc, prev_doc)
        self.assertFalse(pushed)
        m_send.assert_not_called()

    def test_worse_calls_send_with_grouped_key_and_critical_on_red(self):
        prev_doc = {"checks": [{"id": "a", "level": "GREEN"}, {"id": "b", "level": "GREEN"}]}
        cur_doc = {"overall": "RED", "checks": [
            {"id": "a", "level": "RED", "summary": "broke"},
            {"id": "b", "level": "GREEN", "summary": "fine"},
        ]}
        with mock.patch("cockpit.health.notify.send", return_value=True) as m_send:
            pushed = health.notify_worse(cur_doc, prev_doc)
        self.assertTrue(pushed)
        m_send.assert_called_once()
        _args, kwargs = m_send.call_args
        self.assertEqual(kwargs["key"], "health:a")
        self.assertTrue(kwargs["critical"])
        self.assertEqual(kwargs["dedupe"], health._DEDUPE_MIN)


# ==========================================================================
# digest_lines -- <=12 lines, verdict first
# ==========================================================================
class DigestLinesTests(unittest.TestCase):
    def test_all_green_is_two_lines(self):
        doc = {"generated_at": "t", "overall": "GREEN",
                "checks": [{"id": "a", "level": "GREEN", "summary": "ok"}]}
        lines = health.digest_lines(doc)
        self.assertEqual(len(lines), 2)
        self.assertIn("GREEN", lines[0])
        self.assertEqual(lines[1], "all else green")

    def test_verdict_line_is_always_first(self):
        doc = {"generated_at": "2026-09-25T00:00:00", "overall": "RED", "checks": []}
        lines = health.digest_lines(doc)
        self.assertTrue(lines[0].startswith("COCKPIT HEALTH"))
        self.assertIn("RED", lines[0])

    def test_capped_at_max_lines_even_with_many_non_green_checks(self):
        checks = [{"id": f"c{i}", "level": "AMBER", "summary": "x"} for i in range(30)]
        doc = {"generated_at": "t", "overall": "AMBER", "checks": checks}
        lines = health.digest_lines(doc, max_lines=12)
        self.assertEqual(len(lines), 12)

    def test_green_checks_are_omitted_from_the_body(self):
        checks = [{"id": "g", "level": "GREEN", "summary": "fine"},
                  {"id": "r", "level": "RED", "summary": "bad"}]
        doc = {"generated_at": "t", "overall": "RED", "checks": checks}
        lines = health.digest_lines(doc)
        body = "\n".join(lines)
        self.assertIn("r:", body)
        self.assertNotIn("g:", body)


# ==========================================================================
# serve_routes.py -- pure router; health.collect/write/load_prev are mocked
# so these never touch the real state/health.json or shell out via ops_status.
# ==========================================================================
class ServeRoutesHealthPageTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.tmp = Path(self._tmp.name)

    def test_health_route_serves_the_template_bytes(self):
        html = self.tmp / "health.html"
        html.write_text("<html>hi</html>", encoding="utf-8")
        with mock.patch.object(serve_routes, "HEALTH_HTML", html):
            status, ctype, body = serve_routes.handle("/health", {})
        self.assertEqual(status, 200)
        self.assertEqual(ctype, "text/html; charset=utf-8")
        self.assertIn(b"hi", body)

    def test_health_route_missing_template_is_404_not_a_crash(self):
        with mock.patch.object(serve_routes, "HEALTH_HTML", self.tmp / "nope.html"):
            status, _ctype, _body = serve_routes.handle("/health", {})
        self.assertEqual(status, 404)

    def test_unrelated_path_returns_none(self):
        self.assertIsNone(serve_routes.handle("/api/paper", {}))
        self.assertIsNone(serve_routes.handle("/", {}))


class ServeRoutesApiHealthTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.health_file = Path(self._tmp.name) / "health.json"
        self._patches = [mock.patch.object(health, "HEALTH_FILE", self.health_file)]
        for p in self._patches:
            p.start()
            self.addCleanup(p.stop)

    def test_fresh_cache_is_served_without_recomputing(self):
        cached = {"generated_at": "cached", "overall": "GREEN", "checks": []}
        self.health_file.write_text(json.dumps(cached))
        with mock.patch.object(health, "collect") as m_collect:
            status, ctype, body = serve_routes.handle("/api/health", {})
        m_collect.assert_not_called()
        self.assertEqual(status, 200)
        self.assertEqual(ctype, "application/json")
        self.assertEqual(json.loads(body), cached)

    def test_stale_cache_triggers_recompute(self):
        cached = {"generated_at": "old", "overall": "GREEN", "checks": []}
        self.health_file.write_text(json.dumps(cached))
        old_ts = (datetime.now(timezone.utc) - timedelta(minutes=10)).timestamp()
        os.utime(self.health_file, (old_ts, old_ts))
        fresh = {"generated_at": "new", "overall": "RED", "checks": []}
        with mock.patch.object(health, "load_prev", return_value={}), \
             mock.patch.object(health, "collect", return_value=fresh) as m_collect, \
             mock.patch.object(health, "write") as m_write:
            status, _ctype, body = serve_routes.handle("/api/health", {})
        m_collect.assert_called_once()
        m_write.assert_called_once_with(fresh)
        self.assertEqual(json.loads(body)["overall"], "RED")

    def test_refresh_query_param_forces_recompute_even_when_fresh(self):
        cached = {"generated_at": "cached", "overall": "GREEN", "checks": []}
        self.health_file.write_text(json.dumps(cached))  # mtime is "now" -- would be fresh
        fresh = {"generated_at": "new", "overall": "AMBER", "checks": []}
        with mock.patch.object(health, "load_prev", return_value={}), \
             mock.patch.object(health, "collect", return_value=fresh) as m_collect, \
             mock.patch.object(health, "write"):
            status, _ctype, body = serve_routes.handle("/api/health", {"refresh": ["1"]})
        m_collect.assert_called_once()
        self.assertEqual(json.loads(body)["overall"], "AMBER")

    def test_live_is_never_passed_through_from_a_page_view(self):
        fresh = {"generated_at": "new", "overall": "GREEN", "checks": []}
        with mock.patch.object(health, "load_prev", return_value={}), \
             mock.patch.object(health, "collect", return_value=fresh) as m_collect, \
             mock.patch.object(health, "write"):
            serve_routes.handle("/api/health", {"refresh": ["1"]})
        _args, kwargs = m_collect.call_args
        self.assertFalse(kwargs.get("live", False), "a page view must never trigger --live network checks")


class ServeRoutesHandbookTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.handbook_dir = Path(self._tmp.name)
        self.handbook_dir.mkdir(exist_ok=True)
        p = mock.patch.object(serve_routes, "HANDBOOK_DIR", self.handbook_dir)
        p.start()
        self.addCleanup(p.stop)

    def test_index_is_served_at_bare_handbook_path(self):
        (self.handbook_dir / "index.md").write_text("# Handbook home")
        status, ctype, body = serve_routes.handle("/handbook", {})
        self.assertEqual(status, 200)
        self.assertEqual(ctype, "text/markdown; charset=utf-8")
        self.assertIn(b"Handbook home", body)

    def test_index_is_served_with_trailing_slash(self):
        (self.handbook_dir / "index.md").write_text("home")
        status, _ctype, body = serve_routes.handle("/handbook/", {})
        self.assertEqual(status, 200)
        self.assertIn(b"home", body)

    def test_named_file_is_served(self):
        (self.handbook_dir / "ops.md").write_text("ops content")
        status, _ctype, body = serve_routes.handle("/handbook/ops.md", {})
        self.assertEqual(status, 200)
        self.assertIn(b"ops content", body)

    def test_missing_file_is_404(self):
        status, _ctype, _body = serve_routes.handle("/handbook/nope.md", {})
        self.assertEqual(status, 404)

    def test_dotdot_traversal_is_blocked(self):
        # A file that genuinely exists one level above the handbook dir --
        # if traversal worked this would leak it.
        secret = self.handbook_dir.parent / "secret.txt"
        secret.write_text("do not serve me")
        self.addCleanup(secret.unlink)
        status, _ctype, body = serve_routes.handle("/handbook/../secret.txt", {})
        self.assertEqual(status, 403)
        self.assertNotIn(b"do not serve me", body)

    def test_absolute_path_escape_is_blocked(self):
        status, _ctype, _body = serve_routes.handle("/handbook//etc/passwd", {})
        self.assertIn(status, (403, 404))  # never 200

    def test_encoded_traversal_style_paths_never_escape(self):
        for rel in ("../../etc/passwd", "..%2f..%2fetc/passwd", "....//....//etc/passwd"):
            path = "/handbook/" + rel
            status, _ctype, body = serve_routes.handle(path, {})
            self.assertNotEqual(status, 200, f"{path!r} must not resolve to 200")


if __name__ == "__main__":
    unittest.main()
