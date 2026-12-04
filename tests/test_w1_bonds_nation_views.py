"""Lane w1-bonds-nation (2026-10-24): secondary chart views on Bonds & Credit (web/bond_views.js: Treasury curve through
time #5, government curves #4, rating x maturity #9) and the Nation Tracker (web/nation_views.js: #8 #10 #11 #23).
Checks the page wiring (tags, hooks, the weekly Treasury feed) and runs both modules' pure logic under node when node is
installed (skipped otherwise). No network."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BONDS = ROOT.parent / "bonds-dashboard" / "web"
NATION = ROOT.parent / "sg-nation-tracker" / "web"
NODE = shutil.which("node")

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const [file, host, liveKind] = process.argv.slice(1);
const live = liveKind === 'count' ? () => 0 : liveKind === 'true' ? () => true : () => false;
const ctx = { window: { CVW: { mount() { return {}; }, live, PUBLIC_ON: false } }, location: { hostname: host }, console, fetch: () => Promise.reject(new Error('no network')) };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(file, 'utf8'), ctx);
const W = ctx.window, out = {};
if (W.BondViews) {
  const B = W.BondViews;
  out.gate = B.gate();
  const lab = { 700: 'A', 690: 'A-', 670: 'BBB', 640: 'BB', 610: 'B' };
  const one = B._calModel({ cal: { all: { 680: { median: 40 } } }, buckets: ['1-3y', '3-7y'], codes: [700, 680], spLabel: k => lab[k] });
  out.oneCell = one;
  const cal = {}; const B4 = ['1-3y', '3-7y', '7-15y'];
  B4.forEach((b, j) => { cal[b] = {}; [700, 670, 640, 610].forEach((k, i) => { cal[b][String(k)] = { median: [30, 60, 150, 300][i] * (1 + 0.2 * j), n: 5 }; }); });
  const M = B._calModel({ cal, buckets: B4, codes: [750, 700, 690, 670, 640, 610, 580], spLabel: k => lab[k] });
  out.cal = { rows: M.codes.length, x: M.grid.x, bp00: M.gridBp.z[0][0], bp32: M.gridBp.z[3][2], log00: M.grid.z[0][0],
    ticks: M.zTicks.map(t => Math.round(Math.pow(10, t))), flat: M.flat };
  // 300 weeks: normal curve, then an inverted stretch (2Y above 10Y) in weeks 150-199
  const weeks = [], y = [];
  for (let i = 0; i < 300; i++) {
    const d = new Date(Date.UTC(2018, 0, 5) + i * 7 * 864e5);
    weeks.push(d.toISOString().slice(0, 10));
    const inv = i >= 150 && i < 200 ? 1.0 : 0;
    y.push([1 + inv, 1.2 + inv, 1.4, 1.6, 2.0, null, 2.4]);
  }
  const H = B._prepHist({ tenors: [1, 2, 3, 5, 10, 20, 30], weeks, y });
  out.hist = { n: H.n, names: H.chosen.map(c => c.name), worst: H.worst, ws: Math.round(H.ws), run: H.run && [H.run.a, H.run.b], nowSlope: Math.round(H.slope(H.n - 1)) };
}
if (W.NationViews) {
  const N = W.NationViews;
  out.gate = N.gate();
  const yrs = Array.from({ length: 10 }, (_, i) => String(2015 + i));
  const ser = (n, f) => Array.from({ length: n }, (_, i) => ({ name: 'S' + i, values: yrs.map((_, k) => f(i, k)) }));
  const K = (d, tab) => N._kindOf(d, { tab, country: 'sg' });
  out.kinds = {
    peers: K({ type: 'line', title: 'GDP', labels: yrs, series: ser(11, (i, k) => i + k) }, 'peers'),
    decile: K({ type: 'line', title: 'Household income by decile', labels: yrs, series: ser(10, (i, k) => 1000 * (i + 1)) }, 'income'),
    coe: K({ type: 'line', title: 'COE quota premium by category', labels: yrs, series: ser(5, (i, k) => 1000 * (i + 1)) }, 'transport'),
    three: K({ type: 'line', title: 'x', labels: yrs, series: ser(3, (i, k) => i) }, 'pnl'),
    four: K({ type: 'line', title: 'x', labels: yrs, series: ser(4, (i, k) => i) }, 'pnl'),
    stack: K({ type: 'bar', title: 'x', labels: yrs, series: ser(3, (i, k) => i + 1) }, 'pnl'),
    stackFY: K({ type: 'bar', title: 'x', labels: yrs.map(v => 'FY' + v), series: ser(3, (i, k) => i + 1) }, 'pnl'),
    stack2: K({ type: 'bar', title: 'x', labels: yrs, series: ser(2, (i, k) => i + 1) }, 'pnl'),
    grouped: K({ type: 'bar', stacked: false, title: 'x', labels: yrs, series: ser(3, (i, k) => i + 1) }, 'pnl'),
    categorical: K({ type: 'bar', title: 'x', labels: ['MINDEF', 'MOE', 'MOH', 'MFA'], series: ser(3, (i, k) => i + 1) }, 'ministries'),
  };
  const fmt = v => String(v);
  const months = []; for (let y0 = 2005; y0 < 2010; y0++) for (let m = 1; m <= 12; m++) months.push(`${y0}-${String(m).padStart(2, '0')}`);
  const Mm = N._model({ type: 'line', title: 'm', labels: months, series: [{ name: 'a', values: months.map((_, i) => i) }, { name: 'b', values: months.map(() => 2) }] }, { fmt }, 'multi');
  out.monthly = { x: Mm.grid.x, a2005: Mm.R[0].z[0], n2005: Mm.R[0].n[0] };
  const Ml = N._model({ type: 'line', title: 'crime', labels: yrs, series: ser(4, (i, k) => Math.pow(10, i) * (1 + k / 10)) }, { fmt }, 'multi');
  out.logc = { logc: Ml.logc, heatZ: Ml.hgrid.z[2][0], plainZ: Ml.grid.z[2][0] };
  out.skipMixed = N._model({ type: 'line', title: 'rates', labels: yrs, series: ser(4, (i, k) => (i === 0 ? 0 : Math.pow(10, i))) }, { fmt }, 'multi');
  const Mp = N._model({ type: 'line', title: 'p', labels: yrs, series: [{ name: 'Singapore', values: yrs.map(() => 2) }, { name: 'B', values: yrs.map(() => 3) }, { name: 'C', values: yrs.map(() => 1) }] }, { fmt, selfName: 'Singapore' }, 'peers');
  out.peers = { order: Mp.R.map(r => r.name), self: Mp.self, label: Mp.grid.yFmt(Mp.self) };
  const Mi = N._model({ type: 'line', title: 'Health inflation by component', unit: '% YoY', labels: yrs, series: ser(4, (i, k) => (k % 2 ? 3 : -3)) }, { fmt }, 'grid');
  out.inflationDiverging = Mi.diverging;
}
console.log(JSON.stringify(out));
"""


def run_node(path, host, live_kind):
    r = subprocess.run([NODE, "-e", HARNESS, str(path), host, live_kind], capture_output=True, text=True, timeout=30)
    if r.returncode:
        raise AssertionError(r.stderr)
    return json.loads(r.stdout.strip().splitlines()[-1])


class TestWiring(unittest.TestCase):
    def _page(self, web, mod):
        if not web.is_dir():
            self.skipTest(f"no site at {web}")
        html = (web / "index.html").read_text(encoding="utf-8")
        for f in ("chart_views.css", f"{mod}.css"):
            self.assertEqual(len(re.findall(r'<link rel="stylesheet" href="%s\?v=\d+">' % re.escape(f), html)), 1, f)
        pos = {}
        for f in ("chart_views.js", "surface3d.js", f"{mod}.js"):
            m = re.findall(r'<script src="%s\?v=\d+"></script>' % re.escape(f), html)
            self.assertEqual(len(m), 1, f)
            pos[f] = html.index(m[0])
        app = html.index('<script type="module" src="app.js')
        self.assertTrue(pos["chart_views.js"] < pos["surface3d.js"] < pos[f"{mod}.js"] < app, "CVW, S3D, module, then app.js")

    def test_bonds_page(self):
        self._page(BONDS, "bond_views")
        js = (BONDS / "app.js").read_text(encoding="utf-8")
        self.assertEqual(js.count("window.BondViews?.cal?.("), 1)
        self.assertEqual(js.count("window.BondViews?.curveTab?.("), 1)
        # the primary is still drawn by app.js when the module declines
        self.assertIn("tsyDraw($(\"#tsybox\"))", js)
        self.assertIn("box.innerHTML = calHTML", js)

    def test_nation_page(self):
        self._page(NATION, "nation_views")
        js = (NATION / "app.js").read_text(encoding="utf-8")
        self.assertEqual(js.count("window.NationViews?.block("), 1)

    def test_treasury_feed(self):
        p = BONDS / "data" / "curve_hist.json"
        if not p.is_file():
            self.skipTest("curve_hist.json not built")
        j = json.loads(p.read_text())
        self.assertEqual(j["tenors"], [1, 2, 3, 5, 10, 20, 30])
        self.assertGreaterEqual(len(j["weeks"]), 400)
        self.assertEqual(len(j["weeks"]), len(j["y"]))
        self.assertEqual(j["weeks"], sorted(j["weeks"]))
        for row in j["y"]:
            self.assertEqual(len(row), 7)
            for v in row:
                self.assertTrue(v is None or -1 < v < 25, v)


@unittest.skipUnless(NODE, "node not installed")
class TestBondViewsLogic(unittest.TestCase):
    F = BONDS / "bond_views.js"

    def setUp(self):
        if not self.F.is_file():
            self.skipTest("no bond_views.js")

    def test_ship_switch(self):
        # chart_views.js currently exposes the renderer count under `live` (a number): fall back to PUBLIC_ON / localhost
        self.assertFalse(run_node(self.F, "markets.digantdc.com", "count")["gate"])
        self.assertTrue(run_node(self.F, "localhost", "count")["gate"])
        # a real boolean switch wins either way
        self.assertFalse(run_node(self.F, "localhost", "false")["gate"])
        self.assertTrue(run_node(self.F, "markets.digantdc.com", "true")["gate"])

    def test_rating_model(self):
        o = run_node(self.F, "localhost", "count")
        self.assertIsNone(o["oneCell"], "one bucket / one notch (a short FINRA pull) leaves the table alone")
        c = o["cal"]
        self.assertEqual(c["rows"], 4)                                # notches without data are dropped
        self.assertEqual(c["x"], [2, 5, 11])                          # bucket mid-points
        self.assertAlmostEqual(c["bp00"], 30, places=6)               # Curves read plain bp
        self.assertAlmostEqual(c["bp32"], 300 * 1.4, places=6)
        self.assertAlmostEqual(c["log00"], 1.4771, places=3)          # Heat / 3D read log10(bp)
        self.assertEqual(c["ticks"], [50, 100, 200])                  # round bp ticks inside 30-420 bp (±0.05 decade)
        self.assertEqual(c["flat"], [0, 1, 2, 3])                     # rows A, BBB, BB, B are all letter grades

    def test_treasury_history(self):
        h = run_node(self.F, "localhost", "count")["hist"]
        self.assertEqual(h["n"], 300)
        self.assertIn("now", h["names"])
        self.assertTrue(any("most inverted" in n for n in h["names"]))
        self.assertTrue(150 <= h["worst"] < 200)
        self.assertEqual(h["ws"], -20)                                 # 10Y 2.0 − 2Y 2.2: inverted by 20 bp
        self.assertEqual(h["run"], [150, 199])
        self.assertEqual(h["nowSlope"], 80)
        self.assertFalse(any(re.fullmatch(r"\d+Y ago", n) for n in h["names"]), "dates never read like maturities")


@unittest.skipUnless(NODE, "node not installed")
class TestNationViewsLogic(unittest.TestCase):
    F = NATION / "nation_views.js"

    def setUp(self):
        if not self.F.is_file():
            self.skipTest("no nation_views.js")

    def test_ship_switch(self):
        self.assertFalse(run_node(self.F, "markets.digantdc.com", "count")["gate"])
        self.assertTrue(run_node(self.F, "127.0.0.1", "count")["gate"])

    def test_kinds(self):
        k = run_node(self.F, "localhost", "count")["kinds"]
        self.assertEqual(k, {"peers": "peers", "decile": "grid3d", "coe": "grid", "three": None, "four": "multi",
                             "stack": "stack", "stackFY": "stack", "stack2": None, "grouped": None, "categorical": None})

    def test_models(self):
        o = run_node(self.F, "localhost", "count")
        self.assertEqual(o["monthly"]["x"], [2005, 2006, 2007, 2008, 2009])   # 60 months → calendar years
        self.assertAlmostEqual(o["monthly"]["a2005"], 5.5)                    # mean of 0..11
        self.assertEqual(o["monthly"]["n2005"], 12)
        self.assertTrue(o["logc"]["logc"])                                     # rows 1 … 1000: log colour
        self.assertAlmostEqual(o["logc"]["heatZ"], 2.0)
        self.assertAlmostEqual(o["logc"]["plainZ"], 100.0)
        self.assertIsNone(o["skipMixed"])                                      # >25× apart with zeros: no heat map
        self.assertEqual(o["peers"]["order"], ["B", "Singapore", "C"])         # ranked by the latest year
        self.assertEqual(o["peers"]["self"], 1)
        self.assertTrue(o["peers"]["label"].startswith("▸ 2 Singapore"))
        self.assertFalse(o["inflationDiverging"])                              # price rises never green / red


if __name__ == "__main__":
    unittest.main()
