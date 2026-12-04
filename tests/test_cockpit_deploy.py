"""Locks down cockpit/deploy.py — verifies the public site against local
web/, and gates publishing on explicit owner approval. No network: every
test that would otherwise fetch a URL patches cockpit.deploy._fetch (or the
underlying urllib call). No subprocess: deploy_public.sh is never executed —
_run_deploy_public_sh / subprocess.run is always mocked, per the engagement
rule that this lane never publishes anything.

REAL FUNCTIONS UNDER TEST: extract_versions, md5_bytes, format_table, verify
(network mocked), cmd_bump (never writes), cmd_run's approval gate and its
notify-on-failure wiring (subprocess + notify.send mocked), main() dispatch.
"""
import hashlib
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cockpit import deploy  # noqa: E402

FAKE_INDEX = """<!doctype html>
<html><head>
<link rel="stylesheet" href="styles.css?v=194">
<link rel="stylesheet" href="company.css?v=9">
</head><body>
<script src="home.js?v=21"></script>
<script src="app.js?v=432"></script>
</body></html>
"""


class ExtractVersionsTests(unittest.TestCase):
    """?v= parsing — pure function, no I/O."""

    def test_parses_href_and_src_refs_in_order(self):
        versions = deploy.extract_versions(FAKE_INDEX)
        self.assertEqual(
            versions,
            {"styles.css": "194", "company.css": "9", "home.js": "21", "app.js": "432"},
        )
        self.assertEqual(list(versions.keys()), ["styles.css", "company.css", "home.js", "app.js"])

    def test_ignores_refs_without_a_version(self):
        html = '<script src="plain.js"></script><link href="x.css?nope=1">'
        self.assertEqual(deploy.extract_versions(html), {})

    def test_empty_and_none_input(self):
        self.assertEqual(deploy.extract_versions(""), {})
        self.assertEqual(deploy.extract_versions(None), {})

    def test_first_occurrence_wins_on_duplicate_asset(self):
        html = '<script src="app.js?v=1"></script><script src="app.js?v=2"></script>'
        self.assertEqual(deploy.extract_versions(html), {"app.js": "1"})


class Md5BytesTests(unittest.TestCase):

    def test_matches_hashlib_reference(self):
        data = b"the quick brown fox"
        self.assertEqual(deploy.md5_bytes(data), hashlib.md5(data).hexdigest())

    def test_differs_for_different_content(self):
        self.assertNotEqual(deploy.md5_bytes(b"a"), deploy.md5_bytes(b"b"))


class NormalizeBaseTests(unittest.TestCase):

    def test_strips_trailing_slash(self):
        self.assertEqual(deploy._normalize_base("https://x.example.com/"), "https://x.example.com")

    def test_strips_index_html_suffix(self):
        self.assertEqual(deploy._normalize_base("https://x.example.com/index.html"), "https://x.example.com")

    def test_bare_origin_is_unchanged(self):
        self.assertEqual(deploy._normalize_base("https://x.example.com"), "https://x.example.com")


class _TempWebRoot:
    """A throwaway web/ directory with an index.html + matching app.js/styles.css,
    so verify()'s local-side reads have something real to compare against."""

    def __enter__(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        (self.root / "index.html").write_text(FAKE_INDEX, encoding="utf-8")
        (self.root / "app.js").write_text("console.log('app');\n", encoding="utf-8")
        (self.root / "styles.css").write_text("body{color:#000}\n", encoding="utf-8")
        return self.root

    def __exit__(self, *exc):
        self._tmp.cleanup()


class VerifyTests(unittest.TestCase):

    def setUp(self):
        # Never actually sleep in a test, no matter what delay is passed.
        sleep_patch = mock.patch.object(deploy.time, "sleep", lambda *_a, **_k: None)
        sleep_patch.start()
        self.addCleanup(sleep_patch.stop)

    def test_all_match_returns_0(self):
        with _TempWebRoot() as root:
            app_bytes = (root / "app.js").read_bytes()
            css_bytes = (root / "styles.css").read_bytes()

            def fake_fetch(url, timeout=15):
                if url.endswith("/index.html"):
                    return FAKE_INDEX.encode("utf-8")
                if "app.js" in url:
                    return app_bytes
                if "styles.css" in url:
                    return css_bytes
                raise AssertionError(f"unexpected fetch: {url}")

            with mock.patch.object(deploy, "_fetch", fake_fetch):
                rc, rows = deploy.verify(url="https://live.example.com", root=root)

        self.assertEqual(rc, 0)
        by_asset = {r["asset"]: r for r in rows}
        self.assertEqual(by_asset["app.js"]["live_v"], "432")
        self.assertTrue(by_asset["app.js"]["md5_match"])
        self.assertTrue(by_asset["styles.css"]["md5_match"])
        # non-js/css-tracked assets in this fixture (home.js, company.css) are
        # version-compared but md5 is only meaningfully checked when the file
        # exists locally; both are absent here so md5_match stays None (n/a).
        self.assertIsNone(by_asset["company.css"]["md5_match"])

    def test_version_mismatch_returns_1_after_retries(self):
        stale_html = FAKE_INDEX.replace("app.js?v=432", "app.js?v=431")
        calls = []

        def fake_fetch(url, timeout=15):
            calls.append(url)
            if url.endswith("/index.html"):
                return stale_html.encode("utf-8")
            return b"whatever"

        with _TempWebRoot() as root:
            with mock.patch.object(deploy, "_fetch", fake_fetch):
                rc, rows = deploy.verify(url="https://live.example.com", retries=3, delay=0, root=root)

        self.assertEqual(rc, 1)
        by_asset = {r["asset"]: r for r in rows}
        self.assertEqual(by_asset["app.js"]["live_v"], "431")
        self.assertEqual(by_asset["app.js"]["local_v"], "432")
        # index.html was fetched on every retry (CDN-flap tolerance).
        index_fetches = [u for u in calls if u.endswith("/index.html")]
        self.assertEqual(len(index_fetches), 3)

    def test_md5_mismatch_returns_1(self):
        def fake_fetch(url, timeout=15):
            if url.endswith("/index.html"):
                return FAKE_INDEX.encode("utf-8")
            if "app.js" in url:
                return b"a stale, different build\n"
            return b""

        with _TempWebRoot() as root:
            with mock.patch.object(deploy, "_fetch", fake_fetch):
                rc, rows = deploy.verify(url="https://live.example.com", retries=1, root=root)

        self.assertEqual(rc, 1)
        by_asset = {r["asset"]: r for r in rows}
        self.assertFalse(by_asset["app.js"]["md5_match"])

    def test_recovers_on_a_later_retry(self):
        app_bytes = b"console.log('app');\n"
        attempts = {"n": 0}

        def fake_fetch(url, timeout=15):
            if url.endswith("/index.html"):
                attempts["n"] += 1
                if attempts["n"] < 2:
                    raise TimeoutError("edge not warm yet")
                return FAKE_INDEX.encode("utf-8")
            if "app.js" in url:
                return app_bytes
            if "styles.css" in url:
                return b"body{color:#000}\n"
            return b""

        with _TempWebRoot() as root:
            (root / "app.js").write_bytes(app_bytes)
            with mock.patch.object(deploy, "_fetch", fake_fetch):
                rc, rows = deploy.verify(url="https://live.example.com", retries=3, delay=0, root=root)

        self.assertEqual(rc, 0)
        self.assertEqual(attempts["n"], 2)

    def test_total_fetch_failure_returns_1_with_no_live_v(self):
        with _TempWebRoot() as root:
            with mock.patch.object(deploy, "_fetch", side_effect=OSError("network down")):
                rc, rows = deploy.verify(url="https://live.example.com", retries=2, delay=0, root=root)

        self.assertEqual(rc, 1)
        self.assertTrue(all(r["live_v"] is None and r["md5_match"] is None for r in rows))

    def test_url_override_is_normalized_and_used_as_base(self):
        seen = []

        def fake_fetch(url, timeout=15):
            seen.append(url)
            return FAKE_INDEX.encode("utf-8") if url.endswith("/index.html") else b""

        with _TempWebRoot() as root:
            with mock.patch.object(deploy, "_fetch", fake_fetch):
                deploy.verify(url="https://preview-hash.digantdc-markets.pages.dev/index.html",
                               retries=1, root=root)

        self.assertIn("https://preview-hash.digantdc-markets.pages.dev/index.html", seen)
        self.assertFalse(any("index.html/index.html" in u for u in seen))

    def test_default_base_is_the_live_domain(self):
        seen = []

        def fake_fetch(url, timeout=15):
            seen.append(url)
            return FAKE_INDEX.encode("utf-8") if url.endswith("/index.html") else b""

        with _TempWebRoot() as root:
            with mock.patch.object(deploy, "_fetch", fake_fetch):
                deploy.verify(retries=1, root=root)

        self.assertTrue(any(u.startswith(deploy.DEFAULT_LIVE_BASE) for u in seen))


class FormatTableTests(unittest.TestCase):

    def test_empty_rows(self):
        self.assertIn("no ?v=", deploy.format_table([]))

    def test_flags_version_and_md5_mismatch(self):
        rows = [
            {"asset": "app.js", "local_v": "432", "live_v": "431", "md5_match": False},
            {"asset": "styles.css", "local_v": "194", "live_v": "194", "md5_match": True},
        ]
        table = deploy.format_table(rows)
        self.assertIn("app.js", table)
        self.assertIn("*v mismatch", table)
        self.assertIn("MISMATCH", table)
        self.assertIn("ok", table)


class BumpTests(unittest.TestCase):

    def test_dry_run_never_edits_index_html(self):
        with _TempWebRoot() as root:
            before = (root / "index.html").read_text(encoding="utf-8")
            with mock.patch.object(deploy, "WEB_DIR", root):
                rc = deploy.cmd_bump(mock.Mock(dry_run=True))
            after = (root / "index.html").read_text(encoding="utf-8")
        self.assertEqual(rc, 0)
        self.assertEqual(before, after)

    def test_prints_next_versions_without_writing(self):
        with _TempWebRoot() as root:
            with mock.patch.object(deploy, "WEB_DIR", root):
                with mock.patch("builtins.print") as m_print:
                    deploy.cmd_bump(mock.Mock(dry_run=True))
        printed = "\n".join(str(c.args[0]) for c in m_print.call_args_list)
        self.assertIn("app.js", printed)
        self.assertIn("432 -> 433", printed)


class RunApprovalTests(unittest.TestCase):
    """`run` must refuse to touch deploy_public.sh without explicit approval,
    and must never call the real subprocess in tests either way."""

    def test_refuses_without_approval_flag_via_main(self):
        with mock.patch.object(deploy, "subprocess") as m_subproc:
            rc = deploy.main(["run"])
        self.assertNotEqual(rc, 0)
        m_subproc.run.assert_not_called()

    def test_cmd_run_refuses_without_approval(self):
        with mock.patch.object(deploy, "_run_deploy_public_sh") as m_deploy, \
             mock.patch.object(deploy.notify, "send") as m_send:
            rc = deploy.cmd_run(mock.Mock(approved=False, url=None))
        self.assertNotEqual(rc, 0)
        m_deploy.assert_not_called()
        m_send.assert_not_called()

    def test_subprocess_call_is_mocked_and_uses_publish_strict(self):
        """Exercises _run_deploy_public_sh itself (the isolated subprocess
        boundary) with subprocess.run mocked — deploy_public.sh is never
        actually executed."""
        fake_proc = mock.Mock(returncode=0)
        with mock.patch.object(deploy.subprocess, "run", return_value=fake_proc) as m_run:
            rc = deploy._run_deploy_public_sh()
        self.assertEqual(rc, 0)
        m_run.assert_called_once()
        _args, kwargs = m_run.call_args
        self.assertEqual(kwargs["env"]["PUBLISH_STRICT"], "1")
        self.assertEqual(kwargs["cwd"], str(deploy.ROOT))

    def test_approved_run_notifies_on_deploy_failure(self):
        with mock.patch.object(deploy, "_run_deploy_public_sh", return_value=3) as m_deploy, \
             mock.patch.object(deploy, "verify", return_value=(0, [])) as m_verify, \
             mock.patch.object(deploy.notify, "send") as m_send:
            rc = deploy.cmd_run(mock.Mock(approved=True, url=None))

        self.assertEqual(rc, 3)
        m_deploy.assert_called_once()
        m_verify.assert_called_once()
        m_send.assert_called_once()
        _args, kwargs = m_send.call_args
        self.assertTrue(kwargs.get("critical"))
        self.assertEqual(kwargs.get("key"), "publish-failed")
        self.assertEqual(kwargs.get("dedupe"), 180)

    def test_approved_run_notifies_on_verify_failure_even_if_deploy_ok(self):
        with mock.patch.object(deploy, "_run_deploy_public_sh", return_value=0), \
             mock.patch.object(deploy, "verify", return_value=(1, [])), \
             mock.patch.object(deploy.notify, "send") as m_send:
            rc = deploy.cmd_run(mock.Mock(approved=True, url=None))

        self.assertEqual(rc, 1)
        m_send.assert_called_once()

    def test_approved_run_success_does_not_notify(self):
        with mock.patch.object(deploy, "_run_deploy_public_sh", return_value=0), \
             mock.patch.object(deploy, "verify", return_value=(0, [])), \
             mock.patch.object(deploy.notify, "send") as m_send:
            rc = deploy.cmd_run(mock.Mock(approved=True, url=None))

        self.assertEqual(rc, 0)
        m_send.assert_not_called()


class MainDispatchTests(unittest.TestCase):

    def test_verify_is_the_default_command(self):
        with mock.patch.object(deploy, "verify", return_value=(0, [])) as m_verify:
            rc = deploy.main([])
        self.assertEqual(rc, 0)
        m_verify.assert_called_once()

    def test_explicit_verify_subcommand(self):
        with mock.patch.object(deploy, "verify", return_value=(1, [])) as m_verify:
            rc = deploy.main(["verify"])
        self.assertEqual(rc, 1)
        m_verify.assert_called_once()

    def test_url_flag_passed_through_to_verify(self):
        with mock.patch.object(deploy, "verify", return_value=(0, [])) as m_verify:
            deploy.main(["verify", "--url", "https://preview.example.com"])
        _args, kwargs = m_verify.call_args
        self.assertEqual(kwargs.get("url"), "https://preview.example.com")

    def test_bump_dispatch(self):
        with mock.patch.object(deploy, "cmd_bump", return_value=0) as m_bump:
            rc = deploy.main(["bump", "--dry-run"])
        self.assertEqual(rc, 0)
        m_bump.assert_called_once()


if __name__ == "__main__":
    unittest.main()
