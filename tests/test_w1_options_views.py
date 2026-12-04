"""Lane w1-options (2026-10-24): secondary views on the Strategy Board cards (os_views.js + the shared OPTPNL
Black-Scholes P&L-grid helper), every table tab's Scatter view (scatter3d.js), Competitor Analysis rel. performance and
backlog (peer_views.js) and IPO History (ipo_views.js). Checks the wiring and runs OPTPNL's maths under node when node
is installed (skipped otherwise). No network."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
FILES = ["os_views.js", "scatter3d.js", "peer_views.js", "ipo_views.js"]
NODE = shutil.which("node")

HARNESS = r"""
const fs = require('fs'), vm = require('vm');
const ctx = { window: {}, console };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], 'utf8'), ctx);
const P = ctx.window.OPTPNL, out = {};
const S = 100, K = 100, T = 30 / 365, v = 0.3, r = 0.04;
const c = P.bs(S, K, T, v, r, 'C'), p = P.bs(S, K, T, v, r, 'P');
out.parity = c - p - (S - K * Math.exp(-r * T));
out.ivRoundTrip = P.impliedVol(S, 110, T, 'C', P.bs(S, 110, T, 0.42, r, 'C')) - 0.42;
out.ivBelowIntrinsic = P.impliedVol(S, 80, T, 'C', 19.0);
const N = P.netLegs([{ right: 'C', strike: 15, dte: 29, qty: 1, price: 1.2 }, { right: 'C', strike: 15, dte: 29, qty: -1, price: 1.1 },
  { right: 'P', strike: 14, dte: 29, qty: -1, price: 0.8 }]);
out.netLegs = N.legs.length; out.cash = N.cash;
// a short straddle at its own mids: worth $0 today at spot, earns the credit at expiry at spot, loses on both wings
const row = { close: 50, dte: 57, legs: [{ right: 'C', strike: 50, dte: 57, qty: -1, price: 2.9, iv: 40 }, { right: 'P', strike: 50, dte: 57, qty: -1, price: 2.94, iv: 40 }] };
const M = P.model(row);
out.today = M.val(50, 0); out.expiry = M.val(50, M.T); out.T = M.T;
out.wingLow = M.val(35, M.T); out.wingHigh = M.val(65, M.T);
const G = P.grid(M, 11, 6), E = P.grid(M, 11, 6, { elapsed: true });
out.gridShape = [G.x.length, G.y.length, G.z.length, G.z[0].length]; out.firstLeft = G.y[0]; out.lastLeft = G.y[G.y.length - 1];
out.elapsed = [E.y[0], E.y[E.y.length - 1]];
// calendar: the horizon is the SHORTEST leg; the long leg keeps time value there
const cal = P.model({ close: 100, legs: [{ right: 'C', strike: 100, dte: 20, qty: -1, price: 2.5 }, { right: 'C', strike: 100, dte: 50, qty: 1, price: 4.2 }] });
out.calT = cal.T; out.calAtExpiry = cal.val(100, cal.T);
out.calLastT = P.model({ close: 100, legs: cal.r.legs }, { horizon: 'last' }).T;
// what-if vol: +5 points makes the short straddle lose money today at spot
out.dvToday = P.model(row, { dv: 5 }).val(50, 0);
console.log(JSON.stringify(out));
"""


class TestW1OptionsWiring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.html = (WEB / "index.html").read_text(encoding="utf-8")

    def test_tags_once_each(self):
        for f in FILES:
            self.assertEqual(len(re.findall(r'<script defer src="%s\?v=\d+"></script>' % re.escape(f), self.html)), 1, f)

    def test_load_order(self):
        pos = lambda f: self.html.index('src="%s' % f)
        for dep in ["company_charts.js", "company_compare.js", "company_cmp_backlog.js", "chart_views.js", "surface3d.js", "app.js", "bf_tabs.js"]:
            self.assertLess(pos(dep), pos("peer_views.js"), dep)
            self.assertLess(pos(dep), pos("os_views.js"), dep)
        self.assertLess(pos("ipo_hist.js"), pos("ipo_views.js"))
        self.assertLess(pos("chart_views.js"), pos("ipo_views.js"))

    def test_gated_on_ship_switch(self):
        for f in FILES:
            src = (WEB / f).read_text(encoding="utf-8")
            self.assertIn("C.live()", src, f)
            self.assertRegex(src, r"if \(!shipOn\(\)\) return;", f)

    def test_optpnl_defined_before_gate(self):
        src = (WEB / "os_views.js").read_text(encoding="utf-8")
        self.assertLess(src.index("window.OPTPNL = window.OPTPNL ||"), src.index("if (!shipOn()) return;"))

    def test_no_edits_to_owned_files(self):
        # hook-ins wrap globals; they never redefine the owners' functions as declarations
        for f in FILES:
            src = (WEB / f).read_text(encoding="utf-8")
            for name in ["renderChart", "cmpLine", "bcPaint", "drawRelPerf", "osPayoffSvg", "pageHistory"]:
                self.assertNotRegex(src, r"\bfunction %s\s*\(" % name, (f, name))

    def test_no_fair_value_language(self):
        for f in FILES:
            src = (WEB / f).read_text(encoding="utf-8").lower()
            for bad in ["upside", "undervalued", "overvalued", "price target"]:
                self.assertNotIn(bad, src, (f, bad))

    @unittest.skipUnless(NODE, "node not installed")
    def test_syntax(self):
        for f in FILES:
            r = subprocess.run([NODE, "--check", str(WEB / f)], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, f + ": " + r.stderr[-400:])


@unittest.skipUnless(NODE, "node not installed")
class TestOptPnl(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        r = subprocess.run([NODE, "-e", HARNESS, str(WEB / "os_views.js")], capture_output=True, text=True, timeout=60)
        if r.returncode:
            raise AssertionError(r.stderr[-800:])
        cls.o = json.loads(r.stdout.strip().splitlines()[-1])

    def test_put_call_parity(self):
        self.assertAlmostEqual(self.o["parity"], 0.0, places=3)   # the 5-term normal CDF is good to ~1e-7

    def test_implied_vol_round_trip(self):
        self.assertAlmostEqual(self.o["ivRoundTrip"], 0.0, places=4)
        self.assertIsNone(self.o["ivBelowIntrinsic"])

    def test_net_legs_cancel(self):
        self.assertEqual(self.o["netLegs"], 1)                    # the +1/−1 C15 pair cancels
        self.assertAlmostEqual(self.o["cash"], 1.2 - 1.1 - 0.8, places=9)

    def test_short_straddle_shape(self):
        o = self.o
        self.assertAlmostEqual(o["today"], 0.0, delta=0.5)         # repriced at its own mids
        self.assertAlmostEqual(o["expiry"], 100 * (2.9 + 2.94), delta=0.01)
        self.assertLess(o["wingLow"], 0)
        self.assertLess(o["wingHigh"], 0)
        self.assertEqual(o["T"], 57)

    def test_grid(self):
        self.assertEqual(self.o["gridShape"][0], 11)
        self.assertEqual(self.o["gridShape"][2], self.o["gridShape"][1])
        self.assertEqual(self.o["firstLeft"], 57)
        self.assertEqual(self.o["lastLeft"], 0)
        self.assertEqual(self.o["elapsed"], [0, 57])

    def test_calendar_horizon_is_shortest_leg(self):
        self.assertEqual(self.o["calT"], 20)
        self.assertGreater(self.o["calAtExpiry"], 0)               # the long 50-day call keeps its time value
        self.assertEqual(self.o["calLastT"], 50)                   # horizon 'last' (the Options Desk's reading)

    def test_vol_shift(self):
        self.assertLess(self.o["dvToday"], -20)                    # short vega: five vol points cost money at once


if __name__ == "__main__":
    unittest.main()
