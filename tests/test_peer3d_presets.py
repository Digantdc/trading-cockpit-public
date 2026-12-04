"""Lane p2-peer3d-presets (2026-10-24): web/peer3d.js — PEER3D_DEFAULTS outcome-first Z order, label thinning and the
readout wording on the Competitor Analysis ▸ Charts panels in 3D. No network; pure functions run in node when it is installed.
Lane p3-best-angle (2026-10-24): the "3D peer map" card was removed (owner: "remove this") — its chip / research cross-check
tests went with it; TestMapRemoved keeps it gone. The best-angle chip and camera policy are tested in test_best_angle.py."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
SRC = (WEB / "peer3d.js").read_text(encoding="utf-8")
CSS = (WEB / "peer3d.css").read_text(encoding="utf-8")


class TestMapRemoved(unittest.TestCase):
    def test_no_map_code_left(self):
        for dead in ("p3m", "MAP_Q", "MAP_PRIMARY", "MAP_TRIED", "mapDraw", "mapRedraw", "hookMap", "cmpDrawAll", "3D peer map card at",
                     "whyHtml", "chipsRow", "bookMultAxis", "MIN_PEERS", "labelLine"):
            self.assertNotIn(dead, SRC.replace('removed the "3D peer map" card', ""), dead)
        self.assertNotIn("map:", SRC.split("window.PEER3D = {")[1])

    def test_no_map_css(self):
        self.assertNotRegex(CSS, r"\.p3m[\w-]*\s*[{,:.]")

    def test_stored_choice_cleared(self):
        self.assertIn("localStorage.removeItem('peer3d.map')", SRC)


class TestWiring(unittest.TestCase):
    def test_gated_and_hook_in(self):
        self.assertIn("if (!(window.CVW && CVW.live && CVW.live())) return;", SRC)
        self.assertNotRegex(SRC, r"\nfunction (cmpDrawAll|cmpScatter|cmpRender|cmpRedraw|cmpPositioning)\b")
        self.assertIn("window.cmpScatter = w;", SRC)
        self.assertNotIn("window.cmpDrawAll", SRC)

    def test_house_wording(self):
        self.assertIn("a gap to the peer trend, not a fair value", SRC)
        self.assertIn("on the peer trend", SRC)
        self.assertIn("the fit is weak", SRC)
        self.assertNotRegex(SRC.lower(), r"upside|undervalued|overvalued")

    def test_index_versions(self):
        html = (WEB / "index.html").read_text(encoding="utf-8")
        self.assertEqual(len(re.findall(r'<script defer src="peer3d\.js\?v=(\d+)"></script>', html)), 1)
        self.assertGreaterEqual(int(re.search(r'peer3d\.js\?v=(\d+)', html).group(1)), 9)
        self.assertGreaterEqual(int(re.search(r'peer3d\.css\?v=(\d+)', html).group(1)), 5)


NODE_HARNESS = r"""
const vm = require('vm'), fs = require('fs');
const src = fs.readFileSync(process.argv[1], 'utf8');
const noop = () => {};
const store = {};
const ctx = { console, Math, JSON, Set, Map, Number, String, Array, Object, isFinite, setTimeout, clearTimeout,
  CVW: { live: () => true, pref: noop, chipsHtml: () => '' },
  localStorage: { getItem: k => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
  document: { readyState: 'complete', addEventListener: noop, querySelector: () => null, documentElement: {} },
  addEventListener: noop, getComputedStyle: () => ({ getPropertyValue: () => '' }) };
ctx.window = ctx;
vm.createContext(ctx);
vm.runInContext(src, ctx);
const P = ctx.PEER3D, T = P._t, out = {};
out.defaults = ctx.PEER3D_DEFAULTS;
const logAx = { key: 'ev_s', short: 'EV/Sales', log: true, fmt: v => v.toFixed(1) + 'x' };
const linAx = { key: 'roe', short: 'ROE', log: false, fmt: v => v.toFixed(1) + '%' };
const ax = [{ short: 'Asset turnover', fmt: v => v.toFixed(2) }, { short: 'ROIC', fmt: v => v.toFixed(1) + '%' }];
const me = { tv: [1.2, 50, 10] };
const pl = (r2, resid, sd) => ({ r2, n: 20, nAll: 21, sd, self: { resid, zhat: Math.log10(10) - resid } });
out.onTrend = T.readout(pl(0.5, 0.02, 0.2), [...ax, logAx], me, 'AAA');
out.above = T.readout(pl(0.3, Math.log10(2), 0.2), [...ax, logAx], me, 'AAA');
out.below = T.readout(pl(0.1, -Math.log10(2), 0.2), [...ax, logAx], me, 'AAA');
out.linBelow = T.readout({ r2: 0.4, n: 9, nAll: 9, sd: 3, self: { resid: -4.2, zhat: 19 } }, [...ax, linAx], { tv: [1, 2, 14.8] }, 'BBB');
out.gap = [T.gapAbs(logAx, Math.log10(2)), T.gapAbs(logAx, -Math.log10(2)), T.gapAbs({ int: true }, 1), T.gapAbs({ int: true }, -2.34)];
out.overlap = [T.overlapping('accel', 'r_3w', 'r_1y'), T.overlapping('r_1w', 'r_1m', 'r_6m'), T.overlapping('asset_turn', 'ret_val', 'ev_s'),
  T.overlapping('r_1m', 'r_6m', 'ev_s'), T.overlapping('atr_pct', 'mcap', 'r_1y')];
const pts = [];
for (let i = 0; i < 21; i++) pts.push({ sym: 'S' + i, x: i, y: (i * 7) % 5, z: i === 13 ? 40 : i === 20 ? 25 : i, tv: [i, (i * 7) % 5, i === 13 ? 40 : i === 20 ? 25 : i], self: i === 4, pin: i === 9 ? 0 : i === 11 ? 1 : -1, label: 'x' });
const pk = T.thinLabels(pts, { a: 0, b: 1, c: 0 });
out.labels = pts.filter(p => p.label).map(p => p.sym).sort();
out.far = pk.far.map(f => f.p.sym);
const tie = pts.map(p => Object.assign({}, p, { tv: [p.tv[0], p.tv[1], Math.min(p.tv[2], 10)] }));
const pk2 = T.thinLabels(tie, null);
out.tie = [pk2.hi, pk2.tieHi, tie.filter(p => p.label).map(p => p.sym).sort()];
const ok = () => true;
out.pickZ = [T.pickZ('k1', '_cv_notch', 'bd_gs_w', ['_cv_inotch', 'nd_ebitda'], ok), T.pickZ('k2', 'rev_g', 'ev_s', ['ev_s', 'op_margin'], ok)];
out.preset = T.preset('bonds', 'b-rating').z.slice(0, 3);
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node not installed")
class TestPureFunctions(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run(["node", "-e", NODE_HARNESS, str(WEB / "peer3d.js")], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise AssertionError(r.stderr)
        cls.o = json.loads(r.stdout)

    def test_defaults_outcome_first(self):
        d = self.o["defaults"]
        for face, out in {"fund": "ev_s", "cap": "asset_turn", "perf": "r_1y", "bonds": "bd_implied_l", "val": "vm_b_mult"}.items():
            self.assertEqual(d[face]["z"][0], out, face)
            for pid, p in d[face]["panels"].items():
                if pid not in ("f-bank", "c-bank"):          # balance-sheet panels keep the book outcome (P/B is f-bank's Y)
                    self.assertEqual(p["z"][0], out, pid)
        self.assertEqual(d["cap"]["panels"]["c-bank"]["z"][0], "asset_turn")
        self.assertEqual(d["fund"]["panels"]["f-bank"]["z"][0], "rev_g")

    def test_readout_wording(self):
        o = self.o
        self.assertIn("on the peer trend", o["onTrend"])
        self.assertNotIn("above the peer plane", o["onTrend"])
        self.assertIn("100% above the peer plane", o["above"])
        self.assertIn("a gap to the peer trend, not a fair value", o["above"])
        self.assertIn("50% below the peer plane", o["below"])            # a halving is 50% below, not 100%
        self.assertIn("the fit is weak", o["below"])                      # R² < 0.2
        self.assertNotIn("the fit is weak", o["above"])
        self.assertIn("4.2 points below the peer plane", o["linBelow"])   # % metrics: a gap in points
        self.assertIn("between 37% below and 58% above it", o["above"])  # sd 0.2 in log10 = ×1.58

    def test_gap_units(self):
        self.assertEqual(self.o["gap"], ["100%", "50%", "1.0 notch", "2.3 notches"])

    def test_overlap_rule(self):
        self.assertEqual(self.o["overlap"], [True, True, False, False, False])

    def test_label_thinning(self):
        # S4 = this company, S9 / S11 = pins, S13 = highest height (40), S0 = lowest, 2 farthest from z = y: S13 and S20
        self.assertEqual(self.o["labels"], sorted(["S4", "S9", "S11", "S13", "S0", "S20"]))
        self.assertEqual(self.o["far"], ["S13", "S20"])
        hi, tie_n, labels = self.o["tie"]
        self.assertIsNone(hi)                                            # 11 tie at the top: nobody is "the highest"
        self.assertEqual(tie_n, 11)
        self.assertEqual(labels, sorted(["S4", "S9", "S11", "S0"]))

    def test_pick_z_skips_second_readings(self):
        self.assertEqual(self.o["pickZ"], ["nd_ebitda", "op_margin"])
        self.assertEqual(self.o["preset"], ["bd_implied_l", "nd_ebitda", "bd_implied_l"])


if __name__ == "__main__":
    unittest.main()
