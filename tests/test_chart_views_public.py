"""Lane p2-core (2026-10-23): the public secondary-views stack — web/surface3d.js, web/chart_views.js/.css,
web/peer3d.js/.css, web/vol_surface.js/.css — is wired into web/index.html, ships in the public build, and the
localhost-only 3D lab loader is gone. No network; node is used for a syntax check when it is installed."""
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
NEW_JS = ["surface3d.js", "chart_views.js", "peer3d.js", "vol_surface.js"]
NEW_CSS = ["chart_views.css", "peer3d.css", "vol_surface.css"]


class TestChartViewsPublic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (WEB / "index.html").read_text(encoding="utf-8")

    def test_files_exist(self):
        for f in NEW_JS + NEW_CSS:
            self.assertTrue((WEB / f).is_file(), f)

    def test_engine_has_one_source(self):
        self.assertFalse((WEB / "lab3d" / "surface3d.js").exists(), "engine must live only at web/surface3d.js")
        lab = (WEB / "lab3d" / "index.html").read_text(encoding="utf-8")
        self.assertIn('src="../surface3d.js', lab)
        self.assertIn('src="../chart_views.js', lab)

    def test_index_tags_once_and_in_order(self):
        for f in NEW_JS:
            self.assertEqual(len(re.findall(r'<script defer src="%s\?v=\d+"></script>' % re.escape(f), self.html)), 1, f)
        for f in NEW_CSS:
            self.assertEqual(len(re.findall(r'<link rel="stylesheet" href="%s\?v=\d+">' % re.escape(f), self.html)), 1, f)
        pos = [self.html.index('src="%s' % f) for f in ["company.js"] + NEW_JS]
        self.assertEqual(pos, sorted(pos), "engine → CVW → peer3d → vol_surface, all after company.js")

    def test_lab_loader_removed(self):
        self.assertNotIn("lab3d/cv3d.js", self.html)
        self.assertNotIn("lab3d/surface3d.js", self.html)
        self.assertNotIn("document.write('<link rel=\"stylesheet\" href=\"lab3d/", self.html)

    def test_public_build_ships_new_files_not_lab(self):
        sh = (ROOT / "build_public.sh").read_text(encoding="utf-8")
        excludes = re.findall(r"--exclude '([^']+)'", sh)
        self.assertIn("lab3d/", excludes)
        for f in NEW_JS + NEW_CSS:
            self.assertFalse(any(f == e or f.startswith(e.rstrip("*")) and e.endswith("*") for e in excludes), f)

    def test_api_documented_in_header(self):
        head = (WEB / "chart_views.js").read_text(encoding="utf-8").split("(function", 1)[0]
        for sig in ["CVW.mount(el, {id, views:[{key, label, draw(box, ctx)", "CVW.curves(el, grid, {by:'row'|'col'",
                    "CVW.heat(el, grid, {})", "CVW.surface(el, grid, {})", "CVW.gridViews(el, {id, grid, primary:'curves'|'heat'|'3d'",
                    "CVW.pref(id)", "CVW.chipsHtml("]:
            self.assertIn(sig, head)
        self.assertIn("PEER3D_DEFAULTS", (WEB / "peer3d.js").read_text(encoding="utf-8"))

    def test_no_shared_globals_edited(self):
        # hook-in modules: they wrap company_compare.js globals, never redefine them as function declarations
        for f in ["peer3d.js", "vol_surface.js"]:
            src = (WEB / f).read_text(encoding="utf-8")
            self.assertNotRegex(src, r"\nfunction (cmpScatter|cmpRender|cmpRedraw|cmpPositioning)\b")

    def test_no_localhost_assumption_in_public_js(self):
        vol = (WEB / "vol_surface.js").read_text(encoding="utf-8")
        # the lab fallback is only ever tried on localhost
        self.assertRegex(vol, r"if \(/\^\(127\\\.0\\\.0\\\.1\|localhost\)\$/\.test\(location\.hostname\)\) URLS\.push\('lab3d/data/vol_surfaces\.json'\)")

    @unittest.skipUnless(shutil.which("node"), "node not installed")
    def test_js_syntax(self):
        for f in NEW_JS + ["lab3d/cvw_demo.js"]:
            r = subprocess.run(["node", "--check", str(WEB / f)], capture_output=True, text=True)
            self.assertEqual(r.returncode, 0, f + ": " + r.stderr)


if __name__ == "__main__":
    unittest.main()
