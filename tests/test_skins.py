"""Skins (skins/build_skins.py -> web/skins.css + web/skins.js).

A skin changes the look of the whole cockpit, so these tests lock down the four things a
look-and-feel layer must never cost: legibility, the meaning of green/red/amber, the heat fill,
and the Classic look itself. Offline; the gate tests run skins.js under node against a fake DOM
and skip when node is not installed.
"""
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "skins"))
import build_skins as bs  # noqa: E402

PICKER_PREFIXES = ("#skin-", ".sk-", ".page-header #skin-btn")
# The two Classic elements the picker is allowed to touch, under 701px only, so that the skin button
# never costs a header row on a phone (see skins.base.css): the theme button reserves room for it,
# and the status badge may shorten to an ellipsis.
PICKER_SUPPORT = {".page-header .run-badge", ".page-header #theme-btn"}


def split_selectors(sel):
    """Split a selector list at top-level commas only — :is(a, b) stays one selector."""
    out, depth, cur = [], 0, ""
    for ch in sel:
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    return [s for s in out + [cur.strip()] if s]


def css_rules(css):
    """-> [(selector, body)] for plain style rules, descending one level into @media; @keyframes skipped."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out, i, n = [], 0, len(css)
    while i < n:
        j = css.find("{", i)
        if j < 0:
            break
        sel = " ".join(css[i:j].split())
        depth, k = 1, j + 1
        while k < n and depth:
            depth += css[k] == "{"
            depth -= css[k] == "}"
            k += 1
        body = css[j + 1:k - 1]
        if sel.startswith("@media"):
            out += css_rules(body)
        elif not sel.startswith("@"):
            out.append((sel, body))
        i = k
    return out


class PaletteChecks(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.classic = bs.read_classic()
        cls.built, cls.failures = bs.build_all(cls.classic)

    def test_every_legibility_and_meaning_check_passes(self):
        self.assertEqual(self.failures, [], "run `python3 skins/build_skins.py report` for the table")

    def test_contrast_maths(self):
        self.assertAlmostEqual(bs.contrast("#000000", "#ffffff"), 21.0, places=2)
        self.assertAlmostEqual(bs.contrast("#777777", "#777777"), 1.0, places=6)
        self.assertEqual(bs.mix("#000000", "#ffffff", 0.5), "#808080")
        L, C, _ = bs.oklch("#ffffff")
        self.assertAlmostEqual(L, 1.0, places=3)
        self.assertLess(C, 0.001)

    def test_every_skin_keeps_its_polarity(self):
        for e in self.built:
            self.assertGreater(bs.lum(e["modes"]["light"]["tokens"]["panel"]), 0.8, e["meta"]["id"])
            self.assertLess(bs.lum(e["modes"]["dark"]["tokens"]["panel"]), 0.04, e["meta"]["id"])

    def test_up_is_green_down_is_red_in_every_skin(self):
        for e in self.built:
            for mode, m in e["modes"].items():
                t = m["tokens"]
                where = f"{e['meta']['id']}/{mode}"
                self.assertTrue(115 <= bs.oklch(t["bull"])[2] <= 180, f"{where}: bull is not green")
                hb = bs.oklch(t["bear"])[2]
                self.assertTrue(hb <= 55 or hb >= 350, f"{where}: bear is not red")

    def test_rotation_lists_every_skin_exactly_once(self):
        ids = [x["id"] for x in bs.SKINS]
        self.assertEqual(sorted(bs.ROTATION), sorted(ids))
        self.assertEqual(len(set(bs.ROTATION)), len(bs.ROTATION))
        js = (ROOT / "web" / "skins.js").read_text(encoding="utf8")
        self.assertIn("var ROTATION = " + json.dumps(bs.ROTATION) + ";", js)

    def test_props_are_valid_and_in_the_manifest(self):
        for s in bs.SKINS:
            self.assertEqual(bs.validate_props(s), [], s["id"])
        js = (ROOT / "web" / "skins.js").read_text(encoding="utf8")
        self.assertIn('"id": "batman"', js)
        self.assertIn('"glyph": "🦇"', js)
        self.assertIn('"enter": "signal"', js)

    def test_props_css_never_takes_layout(self):
        """Per-skin badge rules carry content only; the emblem is a custom property; the cursor is on body."""
        css = (ROOT / "web" / "skins.css").read_text(encoding="utf8")
        for sel, body in css_rules(css):
            if "::before" in sel and ("nav-item[data-tab" in sel or "nav-dd-btn[data-default" in sel):
                props = {d.split(":", 1)[0].strip() for d in body.split(";") if d.strip()}
                self.assertEqual(props, {"content"}, sel)

    def test_heat_fill_constants_match_app_js(self):
        """The generator measures heat visibility with the colours app.js paints. If heatStyle
        changes, this fails so the two are changed together."""
        js = (ROOT / "web" / "app.js").read_text(encoding="utf8")
        m = re.search(r"function heatStyle\(v, mid, span, dim = ([\d.]+)\).*?const col = d >= 0 \? '([\d,]+)' : '([\d,]+)'", js, re.S)
        self.assertIsNotNone(m, "heatStyle not found in app.js")
        rgb = lambda s: "#%02x%02x%02x" % tuple(int(x) for x in s.split(","))
        self.assertEqual(float(m.group(1)), bs.HEAT_DIM)
        self.assertEqual(rgb(m.group(2)), bs.HEAT_UP)
        self.assertEqual(rgb(m.group(3)), bs.HEAT_DN)


class GeneratedFiles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.classic = bs.read_classic()
        cls.built, _ = bs.build_all(cls.classic)
        cls.css, cls.js, _ = bs.render_outputs(cls.built, cls.classic)
        cls.rules = css_rules(cls.css)

    def test_web_files_are_current(self):
        """web/skins.css, web/skins.js and web/readable.css are generated: a stale copy means someone
        edited a source (or the app's CSS gained a rule the generators scan for) without
        `python3 skins/build_skins.py build`."""
        self.assertEqual((ROOT / "web" / "skins.css").read_text(encoding="utf8"), self.css)
        self.assertEqual((ROOT / "web" / "skins.js").read_text(encoding="utf8"), self.js)
        self.assertEqual((ROOT / "web" / "readable.css").read_text(encoding="utf8"), bs.render_readable(self.classic)[0])

    def test_classic_is_untouched(self):
        """Every rule is inert until <html> carries data-skin — except the picker's own styling."""
        for sel, _ in self.rules:
            for one in split_selectors(sel):
                ok = "[data-skin" in one or one.startswith(PICKER_PREFIXES) or one in PICKER_SUPPORT
                self.assertTrue(ok, f"rule applies without a skin: {one!r}")

    def test_dark_block_resets_every_token_the_light_block_sets(self):
        """A skin's light block also matches in dark mode; a token it sets and the dark block does
        not would leak the light value into dark."""
        for e in self.built:
            sid = e["meta"]["id"]
            light = dark = None
            for sel, body in self.rules:
                names = set(re.findall(r"--([a-z0-9-]+)\s*:", body))
                if sel.startswith(f':root[data-skin="{sid}"][data-theme="dark"],') and "panel" in names:
                    dark = names
                elif sel.startswith(f':root[data-skin="{sid}"],') and "panel" in names:
                    light = names
            self.assertIsNotNone(light, sid)
            self.assertIsNotNone(dark, sid)
            self.assertEqual(light - dark, set(), f"{sid}: light-only tokens")

    def test_table_surfaces_stay_opaque(self):
        """No skin may paint or thin the table surface: heat fill is read against it."""
        for sel, body in self.rules:
            if re.search(r"table\.scanner|table\.rot-lead|\btd\b|\bth\b", sel):
                self.assertNotRegex(body, r"(?<![-\w])background", f"skin paints a table cell: {sel}")
            if ".table-wrap" in sel:
                self.assertNotRegex(body, r"(?<![-\w])(background|opacity)\s*:", f"skin changes the table surface: {sel}")

    def test_pill_ink_covers_every_white_on_accent_rule(self):
        """Each `color:#fff` rule in the app's stylesheets has a generated --on-accent twin."""
        want = set()
        for p in sorted((ROOT / "web").glob("*.css")):
            if p.name == "skins.css":
                continue
            for sel, body in css_rules(p.read_text(encoding="utf8")):
                if re.search(r"(?<![-\w])color:\s*(#fff\b|rgba\(\s*255\s*,\s*255\s*,\s*255)", body):
                    want |= set(split_selectors(sel))
        have = {sel.replace(":where(:root[data-skin]) ", "", 1) for sel, body in self.rules
                if sel.startswith(":where(:root[data-skin]) ") and "--on-accent" in body}
        self.assertEqual(want - have, set())


class Readable(unittest.TestCase):
    """web/readable.css — the always-on layer that makes every data label legible, Classic included."""

    INK_ONLY = {"color", "fill", "opacity", "background", "background-color", "box-shadow",
                "stroke", "stroke-width", "stroke-linejoin", "paint-order"}   # an SVG label's halo is ink too

    @classmethod
    def setUpClass(cls):
        cls.classic = bs.read_classic()
        cls.css, cls.counts = bs.render_readable(cls.classic)
        cls.rules = css_rules(cls.css)

    def test_it_changes_ink_never_layout(self):
        """Colour, fill, opacity and custom properties only — never size, weight, spacing or position."""
        for sel, body in self.rules:
            for decl in (d.strip() for d in body.split(";") if d.strip()):
                prop = decl.split(":", 1)[0].strip()
                self.assertTrue(prop.startswith("--") or prop in self.INK_ONLY, f"{sel}: {prop} is not an ink property")

    def test_it_never_repaints_a_heat_cell(self):
        """The heat fill is app.js's inline background; no rule here may set a background on a table cell."""
        for sel, body in self.rules:
            if re.search(r"\btd\b|\bth\b", sel):
                self.assertNotRegex(body, r"(?<![-\w])background(-color)?\s*:", f"repaints a cell: {sel}")

    def test_classic_inks_hold_the_floor(self):
        """Every ink Classic gets from this file is checked on every surface it can land on."""
        for mode in ("light", "dark"):
            c = dict(self.classic[mode])
            out, _ = bs.classic_readable(mode, self.classic[mode])
            c.update({k: v for k, v in out.items() if k in c})
            P = c["panel"]
            up, dn = bs.heat_bgs(P)
            floor = bs.FLOOR["data"]
            for surf in (P, c["bg"], c["thead"], c["accent-soft"], c["hover"], up, dn):
                self.assertGreaterEqual(bs.contrast(out["ink-2"], surf), floor, f"{mode}: ink-2 on {surf}")
            for surf in (P, c["thead"], c["bg"], c["grey-chip-bg"]):
                self.assertGreaterEqual(bs.contrast(c["muted"], surf), floor, f"{mode}: muted on {surf}")
            for surf in (P, up, dn):
                self.assertGreaterEqual(bs.contrast(out["amber-ink"], surf), floor, f"{mode}: amber-ink on {surf}")
            self.assertGreaterEqual(bs.contrast("#ffffff", out["accent-fill"]), bs.FLOOR["on_accent"], f"{mode}: white on the pill fill")
            for k in bs.SEG_TOKENS:
                col = out.get(k, self.classic[mode][k])
                self.assertGreaterEqual(bs.contrast(col, c["thead"]), bs.FLOOR["seg"], f"{mode}: {k} on the header band")
            op = float(out["dim-op"])
            self.assertGreaterEqual(bs.contrast(bs.mix(P, c["text"], op), bs.mix(P, up, op)), floor, f"{mode}: dimmed row")

    def test_classic_surfaces_accent_and_heat_are_untouched(self):
        """It may walk an ink a few steps. It may not move a surface, the accent or a signal hue."""
        for mode in ("light", "dark"):
            out, _ = bs.classic_readable(mode, self.classic[mode])
            for k in ("bg", "panel", "border", "thead", "row-border", "hover", "accent", "accent-soft", "text",
                      "bull-bg", "bear-bg", "amber-bg", "blue-chip-bg", "grey-chip-bg"):
                self.assertNotIn(k, out, f"{mode}: {k} must not change")
            for k in ("muted", "bull", "bear", "amber"):
                if k in out:
                    self.assertLess(bs.dE(out[k], self.classic[mode][k]), 6.0, f"{mode}: {k} moved too far")
                    self.assertLess(bs.hue_gap(bs.oklch(out[k])[2], bs.oklch(self.classic[mode][k])[2]), 8, f"{mode}: {k} changed hue")

    def test_dark_block_resets_every_token_the_light_block_sets(self):
        blocks = {}
        for sel, body in self.rules:
            if sel in (":root", ':root[data-theme="dark"]'):
                blocks.setdefault(sel, set()).update(re.findall(r"--([a-z0-9-]+)\s*:", body))
        self.assertEqual(blocks[":root"] - blocks[':root[data-theme="dark"]'], set())

    def test_every_gate_class_is_mapped(self):
        """Each .gate-* colour class in the app's CSS gets a column-band ink."""
        want = {m for sel, body in bs.app_rules() for m in re.findall(r"^\.(gate-[a-z0-9-]+)$", sel) if "--gate-c" in body and "#" in body}
        have = set(re.findall(r"\.(gate-[a-z0-9-]+)[,\s]", self.css))
        self.assertEqual(want - have, set())


@unittest.skipUnless(shutil.which("node"), "node not installed")
class Gate(unittest.TestCase):
    """The LIVE switch in skins.js. With it off the feature is localhost-only: on any other host the
    script must return before touching the page. Each test forces the flag, so the suite holds
    whichever way the owner currently has it."""

    HARNESS = r"""
const fs = require('fs');
const [file, host, search, storageJson, live] = process.argv.slice(1);
let src = fs.readFileSync(file, 'utf8');
const flag = /var LIVE = (true|false);/;
if (!flag.test(src)) { console.error('LIVE flag not found'); process.exit(2); }
src = src.replace(flag, 'var LIVE = ' + (live === '1') + ';');   // the tests pin the flag; the file's own value is the owner's call
const storage = JSON.parse(storageJson), attrs = {}, listeners = [];
const root = { dataset: {}, setAttribute: (k, v) => { attrs[k] = v; }, removeAttribute: k => { delete attrs[k]; }, getAttribute: k => (k in attrs ? attrs[k] : null) };
const ls = { getItem: k => (k in storage ? storage[k] : null), setItem: (k, v) => { storage[k] = String(v); }, removeItem: k => { delete storage[k]; } };
const document = { documentElement: root, currentScript: { dataset: { modeKey: 'dash-theme-mode' } }, readyState: 'loading',
  addEventListener: e => listeners.push(e), getElementById: () => null, querySelector: () => null };
const window = { matchMedia: () => ({ matches: false, addEventListener() {} }) };
new Function('window', 'document', 'location', 'localStorage', 'URLSearchParams', src)(window, document, { hostname: host, search }, ls, URLSearchParams);
console.log(JSON.stringify({ attrs, theme: root.dataset.theme || null, listeners, storage }));
"""

    def run_js(self, host, search="", storage=None, live=False):
        out = subprocess.run(["node", "-e", self.HARNESS, str(ROOT / "web" / "skins.js"), host, search,
                              json.dumps(storage or {}), "1" if live else "0"],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(out.returncode, 0, out.stderr)
        return json.loads(out.stdout)

    def test_public_host_is_inert_even_with_a_saved_skin(self):
        r = self.run_js("markets.digantdc.com", storage={"dash-skin": "matrix"})
        self.assertEqual(r["attrs"], {})
        self.assertIsNone(r["theme"])
        self.assertEqual(r["listeners"], [])

    def test_localhost_applies_the_saved_skin_before_paint(self):
        r = self.run_js("127.0.0.1", storage={"dash-skin": "matrix", "dash-theme-mode": "dark"})
        self.assertEqual(r["attrs"].get("data-skin"), "matrix")
        self.assertEqual(r["theme"], "dark")
        self.assertIn("DOMContentLoaded", r["listeners"])

    @staticmethod
    def today(offset=0):
        """The daily rotation's pick, computed the way skins.js computes it (local date -> days since epoch)."""
        import datetime
        days = (datetime.date.today() - datetime.date(1970, 1, 1)).days + offset
        return bs.ROTATION[days % len(bs.ROTATION)]

    def test_classic_pinned_sets_nothing(self):
        r = self.run_js("localhost", storage={"dash-skin": "classic"})
        self.assertNotIn("data-skin", r["attrs"])

    def test_no_choice_or_unknown_choice_gets_the_daily_skin(self):
        for saved in (None, "nope", "", "daily"):
            r = self.run_js("localhost", storage={} if saved is None else {"dash-skin": saved})
            self.assertEqual(r["attrs"].get("data-skin"), self.today(), saved)
        self.assertNotIn("dash-skin", self.run_js("localhost")["storage"])   # nothing is saved before a click

    def test_loading_attribute_is_set_before_paint_for_a_skin_only(self):
        self.assertIn("data-skin-loading", self.run_js("localhost", storage={"dash-skin": "jjk"})["attrs"])
        self.assertNotIn("data-skin-loading", self.run_js("localhost", storage={"dash-skin": "classic"})["attrs"])
        css = (ROOT / "web" / "skins.css").read_text(encoding="utf8")
        for s in bs.SKINS:
            self.assertIn(f':root[data-skin="{s["id"]}"] {{ --sk-load-word: "', css, s["id"])

    def test_query_skin_daily_is_shown_but_not_saved(self):
        r = self.run_js("localhost", "?skin=daily", {"dash-skin": "matrix"})
        self.assertEqual(r["attrs"].get("data-skin"), self.today())
        self.assertEqual(r["storage"]["dash-skin"], "matrix")

    def test_query_skin_is_shown_but_not_saved(self):
        r = self.run_js("localhost", "?skin=aurora", {"dash-skin": "matrix"})
        self.assertEqual(r["attrs"].get("data-skin"), "aurora")
        self.assertEqual(r["storage"]["dash-skin"], "matrix")

    def test_opt_in_and_out_on_the_public_host(self):
        r = self.run_js("markets.digantdc.com", "?skins=on", {"dash-skin": "prism"})
        self.assertEqual(r["storage"].get("dash-skins-preview"), "1")
        self.assertEqual(r["attrs"].get("data-skin"), "prism")
        r = self.run_js("markets.digantdc.com", "?skins=off", {"dash-skin": "prism", "dash-skins-preview": "1"})
        self.assertNotIn("dash-skins-preview", r["storage"])
        self.assertEqual(r["attrs"], {})

    def test_live_flag_switches_the_public_host_on(self):
        r = self.run_js("markets.digantdc.com", storage={"dash-skin": "acid"}, live=True)
        self.assertEqual(r["attrs"].get("data-skin"), "acid")

    def test_motion_preference_is_restored(self):
        r = self.run_js("localhost", storage={"dash-skin": "aurora", "dash-skin-motion": "off"})
        self.assertEqual(r["attrs"].get("data-skin-motion"), "off")


if __name__ == "__main__":
    unittest.main()
