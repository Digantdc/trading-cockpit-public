"""Lane p3-best-angle (2026-10-24, owner: "one default view, so I don't have to move it"): every 3D chart opens at its own
best angle, "↺ Best angle" is one click away, and a reader's rotation is kept only for the SAME chart.

  * engine (web/surface3d.js) in node with a tiny DOM stub: 'best' is the default, never costs more than the standard
    −38° / 26°, obeys the reader rules (X left to right within 40° of horizontal, Y at least 30° off vertical), supplied
    o.bestView wins, o.autoView false keeps 'iso', a camera sitting at the best angle still reports 'best';
  * CVW (web/chart_views.js) in node: grid signatures, the camera policy inside CVW.surface, the shared chip html;
  * peer3d.js in node: the per-chart camera memory and the measured best-angle sentence;
  * CVW.mount + the real engine in headless Chrome (file://, no server, no network) when Chrome is installed: the chip
    shows / marks / turns back, a hand rotation survives a re-mount of the same grid only;
  * wiring: scatter3d.js, os_views.js, peer3d.js use the chip and the policy; ?v= bumped; Bonds / Nation copies synced.
"""
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
NODE = shutil.which("node")
CHROME = next((p for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", shutil.which("google-chrome") or "",
                           shutil.which("chromium") or "") if p and Path(p).exists()), None)


def run_node(js, *args):
    r = subprocess.run([NODE, "-e", js, *map(str, args)], capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise AssertionError(r.stderr[-3000:])
    return json.loads(r.stdout)


DOM_STUB = r"""
const vm = require('vm'), fs = require('fs');
function el(tag) {
  const e = { tagName: String(tag).toUpperCase(), className: '', style: {}, dataset: {}, children: [], innerHTML: '', textContent: '',
    clientWidth: 800, offsetLeft: 0, offsetTop: 0, offsetWidth: 120, width: 0, height: 0,
    classList: { _s: new Set(), add(c) { this._s.add(c); }, remove(c) { this._s.delete(c); }, toggle(c, on) { if (on === undefined ? !this._s.has(c) : on) this._s.add(c); else this._s.delete(c); }, contains(c) { return this._s.has(c); } },
    appendChild(c) { this.children.push(c); return c; }, append(...c) { this.children.push(...c); }, addEventListener() {}, removeEventListener() {},
    querySelectorAll() { return []; }, querySelector() { return null; }, closest() { return null; }, setPointerCapture() {},
    getBoundingClientRect() { return { left: 0, top: 0, width: 800, height: 340 }; },
    getContext() { return CTX; } };
  return e;
}
const CTX = new Proxy({ measureText: t => ({ width: String(t).length * 6 }) }, {
  get(t, k) { if (k in t) return t[k]; return () => {}; }, set(t, k, v) { t[k] = v; return true; } });
const ctx = { console, Math, JSON, Set, Map, Number, String, Array, Object, Symbol, Proxy, isFinite, isNaN, setTimeout, clearTimeout, performance,
  devicePixelRatio: 1, location: { hostname: '127.0.0.1' },
  document: { createElement: el, getElementById: () => null, head: el('head'), body: el('body'), documentElement: el('html'), readyState: 'complete',
    addEventListener() {}, querySelector: () => null, querySelectorAll: () => [] },
  getComputedStyle: () => ({ getPropertyValue: () => '' }), addEventListener() {},
  requestAnimationFrame: cb => setTimeout(() => cb(performance.now()), 0),
  MutationObserver: class { observe() {} disconnect() {} }, ResizeObserver: class { observe() {} disconnect() {} } };
ctx.window = ctx; ctx.localStorage = { _s: {}, getItem(k) { return k in this._s ? this._s[k] : null; }, setItem(k, v) { this._s[k] = String(v); }, removeItem(k) { delete this._s[k]; } };
vm.createContext(ctx);
const load = f => vm.runInContext(fs.readFileSync(f, 'utf8'), ctx);
"""

ENGINE = DOM_STUB + r"""
load(process.argv[1]);
const S3D = ctx.S3D, out = {}, D = Math.PI / 180;
let seed = 7; const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
const pts = []; for (let i = 0; i < 40; i++) { const x = rnd() * 10, y = rnd() * 5; pts.push({ x, y, z: 2 * x - y + rnd() * 6, label: 'P' + i, self: i === 3 }); }
const info = (h, fov) => { const b = h.best(); return { cur: h.current(), az: b.az, el: b.el, cost: b.cost, std: b.std, ms: b.ms, parts: b.parts, stdParts: b.stdParts, fov }; };
out.scatter = info(S3D.scatter(ctx.document.createElement('div'), { pts, plane: true, fov: 0 }), 0);
out.scatterP = info(S3D.scatter(ctx.document.createElement('div'), { pts, plane: true, fov: 40 }), 40);
out.supplied = info(S3D.scatter(ctx.document.createElement('div'), { pts, bestView: { az: -20, el: 40 } }));
out.locked = S3D.scatter(ctx.document.createElement('div'), { pts, autoView: false }).current();
const b0 = out.scatterP;
out.camAtBest = S3D.scatter(ctx.document.createElement('div'), { pts, plane: true, fov: 40, camera: { az: b0.az, el: b0.el, zoom: 1.4 } }).current();
out.camElse = S3D.scatter(ctx.document.createElement('div'), { pts, plane: true, fov: 40, camera: { az: b0.az + 20, el: b0.el, zoom: 1 } }).current();
const xs = [], ys = [], z = []; for (let i = 0; i < 12; i++) xs.push(0.7 + i * 0.05); for (let j = 0; j < 8; j++) ys.push(7 + j * 40);
for (let j = 0; j < 8; j++) z.push(xs.map((x, i) => 20 + 30 * (x - 1) * (x - 1) + 8 / Math.sqrt(1 + j)));
out.surface = info(S3D.surface(ctx.document.createElement('div'), { x: xs, y: ys, z, yScale: 'sqrt' }), 0);
const views = []; S3D.scatter(ctx.document.createElement('div'), { pts, onView: c => views.push(c) }); out.onView = views;
const ov = S3D.scatter(ctx.document.createElement('div'), { pts }).overlap('iso'); out.overlapSelf = typeof ov.self;
process.stdout.write(JSON.stringify(out));
"""

CVW_JS = DOM_STUB + r"""
load(process.argv[1]);
const C = ctx.CVW, calls = [], out = {};
ctx.S3D = { surface: (el, o) => { calls.push(o); return { current: () => 'best', camera: () => ({ az: -38, el: 26, zoom: 1 }), view() {}, destroy() {} }; } };
const G = { x: [1, 2, 3], y: [10, 20], z: [[1, 2, 3], [4, 5, 6]], xLabel: 'strike', yLabel: 'days', zLabel: 'IV' };
const G2 = Object.assign({}, G, { z: [[1, 2, 3], [4, 5, 7]] }), G3 = Object.assign({}, G, { zLabel: 'IV change' });
const s1 = C._gridSig(G); out.sig = [s1 === C._gridSig(JSON.parse(JSON.stringify(G))), s1 !== C._gridSig(G2), s1 !== C._gridSig(G3)];
const cam = { az: -60, el: 35, zoom: 1, sig: s1 };
const mk = () => ctx.document.createElement('div');
C.surface(mk(), G, { camera: { bySig: { [s1]: cam } } }); out.bagHit = calls.pop().camera;
C.surface(mk(), G2, { camera: { bySig: { [s1]: cam } } }); out.bagMiss = calls.pop().camera === undefined;
C.surface(mk(), G2, { camera: cam }); out.sigMiss = calls.pop().camera === undefined;
C.surface(mk(), G, { camera: { az: 5, el: 30 } }); out.legacy = calls.pop().camera;
const box = mk(), host = mk(); let hits = 0; box._cvwView = () => { hits++; }; host.closest = () => box;
const h = C.surface(host, G, {}); out.registered = box._cvwS3D === h && h.cvwSig === s1; const o = calls.pop(); o.onView('best'); out.viewHits = hits;
out.chip = C.bestChipHtml(true, 'data-x="1"'); out.chipOff = C.bestChipHtml(false);
process.stdout.write(JSON.stringify(out));
"""

PEER_JS = DOM_STUB + r"""
ctx.CVW = { live: () => true, pref: () => null, chipsHtml: () => '<span class="cvw-bar"></span>', bestChipHtml: (on, a) => '<button ' + a + '>↺ Best angle</button>' };
load(process.argv[1]);
const T = ctx.PEER3D._t, out = {};
const hand = { camera: () => ({ az: 20, el: 40, zoom: 1 }), current: () => null };
const best = { camera: () => ({ az: -40, el: 25, zoom: 1 }), current: () => 'best' };
T.camSave({ key: 'p:f-quality', sig: 'META|a|b|c', h: hand });
out.same = T.camFor('p:f-quality', 'META|a|b|c'); out.otherCo = T.camFor('p:f-quality', 'AAPL|a|b|c') === undefined;
out.otherAxis = T.camFor('p:f-quality', 'META|a|b|z') === undefined;
T.camSave({ key: 'p:f-quality', sig: 'META|a|b|c', h: best }); out.forgotAtBest = T.camFor('p:f-quality', 'META|a|b|c') === undefined;
const H = (bestPct, stdPct, b) => ({ p3dMeta: { self: 'META' }, misread: v => ({ pct: v === 'iso' ? stdPct : bestPct }), best: () => b });
out.gain = T.bestLine(H(0.09, 0.17, { az: 40, el: 35, parts: {}, stdParts: {} }), { pct: 0.09 });
out.same0 = T.bestLine(H(0.17, 0.17, { az: -38, el: 26, parts: {}, stdParts: {} }), { pct: 0.17 });
out.why = T.bestLine(H(0.10, 0.09, { az: -30, el: 25, parts: { hidden: 0, self: false, edge: 0 }, stdParts: { hidden: 2, self: true, edge: 0.04 } }), { pct: 0.10 });
process.stdout.write(JSON.stringify(out));
"""


@unittest.skipUnless(NODE, "node not installed")
class TestEngine(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.o = run_node(ENGINE, WEB / "surface3d.js")

    def test_best_is_the_default_and_never_worse(self):
        for k in ("scatter", "scatterP", "surface"):
            r = self.o[k]
            self.assertEqual(r["cur"], "best", k)
            self.assertLessEqual(r["cost"], r["std"] + 1e-12, k)
            self.assertIsInstance(r["ms"], int, k)
            self.assertIn("mis", r["parts"], k)
            self.assertIn("mis", r["stdParts"], k)

    def test_reader_rules(self):
        import math
        for k in ("scatter", "surface"):        # orthographic (fov 0): the engine's edge rule is exact on the centre line
            r = self.o[k]
            a, e = math.radians(r["az"]), math.radians(r["el"])
            self.assertGreater(math.cos(a), 0, k + ": X runs left to right")
            self.assertLessEqual(abs(math.sin(a)) * math.sin(e), math.tan(math.radians(40)) * math.cos(a) + 1e-9, k + ": X within 40°")
            self.assertGreaterEqual(abs(math.sin(a)), math.tan(math.radians(30)) * math.cos(a) * math.sin(e) - 1e-9, k + ": Y off vertical")
        s = self.o["surface"]
        self.assertTrue(15 <= abs(s["az"]) <= 75 or (s["az"], s["el"]) == (-38, 26))
        self.assertTrue(20 <= s["el"] <= 50 or (s["az"], s["el"]) == (-38, 26))

    def test_supplied_best_and_locked(self):
        self.assertEqual((self.o["supplied"]["az"], self.o["supplied"]["el"]), (-20, 40))
        self.assertIsNone(self.o["supplied"]["cost"])
        self.assertEqual(self.o["supplied"]["cur"], "best")
        self.assertEqual(self.o["locked"], "iso")

    def test_camera_at_best_still_reads_best(self):
        self.assertEqual(self.o["camAtBest"], "best")         # e.g. only zoomed: the chip stays on
        self.assertIsNone(self.o["camElse"])                   # a hand angle: the chip is off

    def test_on_view_and_overlap_self(self):
        self.assertEqual(self.o["onView"][0], "best")
        self.assertEqual(self.o["overlapSelf"], "boolean")


@unittest.skipUnless(NODE, "node not installed")
class TestCvwPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.o = run_node(CVW_JS, WEB / "chart_views.js")

    def test_grid_signature(self):
        self.assertEqual(self.o["sig"], [True, True, True])   # same grid same sig; new values / a new label → new chart

    def test_camera_only_for_the_same_grid(self):
        self.assertEqual((self.o["bagHit"]["az"], self.o["bagHit"]["el"]), (-60, 35))
        self.assertTrue(self.o["bagMiss"])
        self.assertTrue(self.o["sigMiss"])
        self.assertEqual(self.o["legacy"], {"az": 5, "el": 30})

    def test_surface_registers_with_its_mount_box(self):
        self.assertTrue(self.o["registered"])
        self.assertGreaterEqual(self.o["viewHits"], 2)         # once on mount, once per view change

    def test_chip_html(self):
        c = self.o["chip"]
        for want in ("cvw-chip cvw-best on", 'data-x="1"', 'aria-pressed="true"', 'aria-label="Best angle"', "↺ Best",
                     '<span class="cvw-best-l"> angle</span>', "title="):   # phones hide " angle" (chart_views.css)
            self.assertIn(want, c)
        self.assertIn("data-cvw-best", self.o["chipOff"])
        self.assertIn('aria-pressed="false"', self.o["chipOff"])


@unittest.skipUnless(NODE, "node not installed")
class TestPeer3dPolicy(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.o = run_node(PEER_JS, WEB / "peer3d.js")

    def test_rotation_kept_for_the_same_chart_only(self):
        self.assertEqual(self.o["same"], {"az": 20, "el": 40, "zoom": 1})
        self.assertTrue(self.o["otherCo"])
        self.assertTrue(self.o["otherAxis"])
        self.assertTrue(self.o["forgotAtBest"])

    def test_best_line_words(self):
        self.assertIn("Best angle (picked for this chart): <b>9%</b> of peer pairs read the wrong way round", self.o["gain"])
        self.assertIn("<b>17%</b> at the standard angle", self.o["gain"])
        self.assertIn("the standard angle is already the best", self.o["same0"])
        w = self.o["why"]
        self.assertIn("9% at the standard angle, which hides META behind a peer and hides 2 dots behind others and shows the peer plane almost edge-on", w)


BROWSER_PAGE = r"""<!doctype html><meta charset="utf-8"><body style="width:700px">
<div id="m" style="width:640px"></div><pre id="out">pending</pre>
<script src="__WEB__/surface3d.js"></script><script src="__WEB__/chart_views.js"></script>
<script>
(async () => {
  const w = ms => new Promise(r => setTimeout(r, ms)), out = {};
  try {
    const mk = (z) => ({ x: [0.8, 0.9, 1, 1.1, 1.2], y: [7, 30, 90, 180], z, xLabel: 'strike', yLabel: 'days', zLabel: 'IV' });
    const Z1 = [[40, 33, 30, 31, 34], [36, 31, 29, 29.5, 31], [33, 30, 28.5, 28.8, 30], [31, 29, 28, 28.2, 29]];
    const Z2 = Z1.map(r => r.map(v => v + 3));
    const el = document.getElementById('m');
    let M = CVW.gridViews(el, { id: 't.best', grid: mk(Z1), primary: 'curves' });
    const chip = () => el.querySelector('[data-cvw-best]'), h3 = () => el.querySelector('.cvw-view[data-k="3d"]')._cvwS3D;
    out.hiddenIn2d = chip().hidden;
    M.set('3d'); await w(50);
    out.shownIn3d = !chip().hidden; out.onAtBest = chip().classList.contains('on'); out.cur0 = h3().current();
    h3().view({ az: 10, el: 40 }, false); out.offAfterTurn = !chip().classList.contains('on');
    chip().click(); await w(450); out.backOn = chip().classList.contains('on') && h3().current() === 'best';
    h3().view({ az: -60, el: 35 }, false);
    M = CVW.gridViews(el, { id: 't.best', grid: mk(Z1), primary: 'curves' }); M.set('3d'); await w(50);
    const c = h3().camera(); out.sameGridKeeps = Math.round(c.az) === -60 && Math.round(c.el) === 35 && h3().current() === null;
    M = CVW.gridViews(el, { id: 't.best', grid: mk(Z2), primary: 'curves' }); M.set('3d'); await w(50);
    out.newGridBest = h3().current() === 'best';
    M = CVW.gridViews(el, { id: 't.best', grid: mk(Z1), primary: 'curves' }); M.set('3d'); await w(50);
    out.backToFirstKeeps = h3().current() === null;          // its own remembered angle, not the other grid's
    h3().view('best', false);
    M = CVW.gridViews(el, { id: 't.best', grid: mk(Z1), primary: 'curves' }); M.set('3d'); await w(50);
    out.bestForgotten = h3().current() === 'best';
    out.row = el.querySelector('.cvw-row').textContent;
  } catch (e) { out.error = String(e && e.stack || e); }
  document.getElementById('out').textContent = JSON.stringify(out);
})();
</script>"""


@unittest.skipUnless(CHROME, "Chrome not installed")
class TestMountInBrowser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = Path(tempfile.mkdtemp(prefix="p3best-"))
        page = tmp / "t.html"
        page.write_text(BROWSER_PAGE.replace("__WEB__", WEB.as_uri()), encoding="utf-8")
        r = subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--no-first-run", f"--user-data-dir={tmp / 'prof'}",
                            "--allow-file-access-from-files", "--virtual-time-budget=8000", "--dump-dom", page.as_uri()],
                           capture_output=True, text=True, timeout=120)
        m = re.search(r'<pre id="out">(.*?)</pre>', r.stdout, re.S)
        shutil.rmtree(tmp, ignore_errors=True)
        if not m:
            raise AssertionError("no output from Chrome: " + r.stderr[-800:])
        import html
        cls.o = json.loads(html.unescape(m.group(1)))

    def test_no_error(self):
        self.assertNotIn("error", self.o, self.o.get("error"))

    def test_chip(self):
        self.assertTrue(self.o["hiddenIn2d"])
        self.assertTrue(self.o["shownIn3d"])
        self.assertTrue(self.o["onAtBest"])
        self.assertEqual(self.o["cur0"], "best")
        self.assertTrue(self.o["offAfterTurn"])
        self.assertTrue(self.o["backOn"])
        self.assertIn("↺ Best angle", self.o["row"])

    def test_camera_policy(self):
        self.assertTrue(self.o["sameGridKeeps"])
        self.assertTrue(self.o["newGridBest"])
        self.assertTrue(self.o["backToFirstKeeps"])
        self.assertTrue(self.o["bestForgotten"])


class TestWiring(unittest.TestCase):
    def read(self, f):
        return (WEB / f).read_text(encoding="utf-8")

    def test_peer3d(self):
        s = self.read("peer3d.js")
        self.assertIn("if (!(window.CVW && CVW.live && CVW.live())) return;", s)
        self.assertIn("CVW.bestChipHtml", s)
        self.assertIn("data-p3d-best", s)
        self.assertIn("mountS3D(box, key, [S.symbol, ...A.map(a => a.key)].join('|')", s)   # sig = company + X / Y / height
        self.assertIn("misread('iso')", s)

    def test_scatter3d(self):
        s = self.read("scatter3d.js")
        self.assertIn("data-sc3-best", s)
        self.assertIn("const sig = [tab, sel.x, sel.y, zk].join('|');", s)
        self.assertNotIn("ST.cam[ST.tab] = ST.h.camera()", s)               # the old carry-everything memory

    def test_os_views_domain_angle(self):
        s = self.read("os_views.js")
        self.assertIn("bestView: bv", s)
        self.assertNotIn("H.view(best.c", s)

    def test_cvw_mount_policy(self):
        s = self.read("chart_views.js")
        self.assertIn("bySig", s)
        self.assertIn("s3.current() !== 'best'", s)
        self.assertIn("bestChipHtml(false)", s)

    def test_index_versions(self):
        html = self.read("index.html")
        want = {"surface3d.js": 8, "chart_views.js": 5, "chart_views.css": 3, "peer3d.js": 9, "peer3d.css": 5, "os_views.js": 5, "scatter3d.js": 7}
        for f, v in want.items():
            m = re.search(re.escape(f) + r"\?v=(\d+)", html)
            self.assertIsNotNone(m, f)
            self.assertGreaterEqual(int(m.group(1)), v, f)

    def test_copies_synced(self):
        for site in ("bonds-dashboard", "sg-nation-tracker"):
            for f in ("chart_views.js", "surface3d.js"):
                dst = ROOT.parent / site / "web" / f
                if dst.exists():
                    self.assertEqual(dst.read_bytes(), (WEB / f).read_bytes(), f"{site}/{f} — run pipeline/sync_cvw.sh")


if __name__ == "__main__":
    unittest.main()
