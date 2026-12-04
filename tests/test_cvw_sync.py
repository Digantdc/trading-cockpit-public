"""Bonds and Nation carry byte-identical copies of CVW + S3D (pipeline/sync_cvw.sh). Fails while a copy has drifted:
fix by running `bash pipeline/sync_cvw.sh` (never edit the copies by hand)."""
import hashlib
import os
import subprocess
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FILES = ("chart_views.js", "chart_views.css", "surface3d.js")
SITES = (os.path.join(ROOT, "..", "bonds-dashboard", "web"), os.path.join(ROOT, "..", "sg-nation-tracker", "web"))


def _md5(p):
    with open(p, "rb") as f:
        return hashlib.md5(f.read()).hexdigest()


class TestCvwSync(unittest.TestCase):
    def test_copies_match_source(self):
        checked = 0
        for site in SITES:
            if not os.path.isdir(site):
                continue
            for f in FILES:
                src, dst = os.path.join(ROOT, "web", f), os.path.join(site, f)
                self.assertTrue(os.path.isfile(dst), f"missing copy {dst} — run pipeline/sync_cvw.sh")
                self.assertEqual(_md5(src), _md5(dst), f"{dst} drifted from web/{f} — run pipeline/sync_cvw.sh")
                checked += 1
        if not checked:
            self.skipTest("no sibling sites on this machine")

    def test_check_mode_agrees(self):
        if not any(os.path.isdir(s) for s in SITES):
            self.skipTest("no sibling sites on this machine")
        r = subprocess.run(["bash", os.path.join(ROOT, "pipeline", "sync_cvw.sh"), "--check", "--quiet"],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def test_copies_keep_the_ship_switch(self):
        # the sites gate on the same PUBLIC_ON as the Cockpit: a copy can never be "on" while the source is "off"
        src = open(os.path.join(ROOT, "web", "chart_views.js"), encoding="utf-8").read()
        line = next((ln.strip() for ln in src.splitlines() if ln.strip().startswith("const PUBLIC_ON")), None)
        self.assertIsNotNone(line, "chart_views.js lost its PUBLIC_ON switch")
        for site in SITES:
            p = os.path.join(site, "chart_views.js")
            if os.path.isfile(p):
                self.assertIn(line, open(p, encoding="utf-8").read())


if __name__ == "__main__":
    unittest.main()
