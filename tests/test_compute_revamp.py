"""Static guards for the AI compute revamp (2026-11-28, brief state/briefs/cv-revamp.md, lane compute).

Verdict first: a verdict card + ≤ 8 KPI cards on top, then this company only. GPU prices is one table with inline
range bars (no separate bar chart repeating it); Who pays is one table; the calculator paints only itself. Long text
is one line with an ellipsis that opens on hover/click.
2026-11-28 PM (addendum "one All companies tab", lane boards-compute): Unit economics · GPU prices · Who pays are the
All companies board window.CV_BOARDS {id 'compute', label 'AI compute economics', order 60} with its own small chip
line; the company tab has no chip line and reaches the board through data-cvboard="compute" links. No network, no
browser, no node: the render suites in tests/company_compute_render.test.js and tests/compute_lab_render.test.js (run
by test_company_compute_web.py) check the drawn HTML for every symbol, page and the board contract.

    python3 -m pytest -q tests/test_compute_revamp.py
"""
import os
import re
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def _fn(src, name):
    """The body of a top-level `function name(` up to the next top-level function or const."""
    i = src.index(f"function {name}(")
    m = re.compile(r"\n(?:function |const |/\* -{3,})").search(src, i + 1)
    return src[i:m.start() if m else len(src)]


class ComputeRevampJsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.js = _read("web", "company_compute.js")
        cls.lab = _read("web", "compute_lab.js")

    def test_company_tab_is_this_company_only(self):
        page = _fn(self.js, "aicPageHtml")
        for t in ("aicUnitPage(", "aicGpuPage(", "aicPayPage(", "aic-subnav", "Subnav", "AIC.sub"):
            self.assertNotIn(t, page, f"{t}: the industry-wide pages live on the AI compute economics board")
        self.assertIn('data-aic-page="co"', page)
        self.assertNotIn("AIC.sub ", self.js, "no company-tab sub-page state left")
        self.assertNotIn("data-aic-sub=", self.js, "no company-tab sub-page links left")
        self.assertIn('data-cvboard="compute"', _fn(self.js, "aicNoneHtml"), "an uncovered company still reaches the board")

    def test_board_contract(self):
        reg = self.js[self.js.index("window.CV_BOARDS = window.CV_BOARDS || [];"):]
        for t in ("id: 'compute'", "label: 'AI compute economics'", "order: 60", "render: aicBoardRender", "redraw: aicBoardRedraw"):
            self.assertIn(t, reg, t)
        self.assertIn("b.id === 'compute'", reg, "registered once")
        m = re.search(r"const AIC_BSUBS = (\[.*?\]);", self.js)
        self.assertIsNotNone(m)
        self.assertEqual(re.findall(r"\['(\w+)', '([^']+)'\]", m.group(1)), [("unit", "Unit economics"), ("gpu", "GPU prices"), ("pay", "Who pays")])
        board = _fn(self.js, "aicBoardHtml")
        for t in ("aicUnitPage(", "aicGpuPage(", "aicPayPage(", "aicBoardNavHtml(", "aicKey(S.symbol)"):
            self.assertIn(t, board, t)
        self.assertIn('role="tablist"', _fn(self.js, "aicBoardNavHtml"))
        self.assertIn("cv-chip-sm", _fn(self.js, "aicBoardNavHtml"), "the board's own chip line is the small one")
        self.assertIn("el.innerHTML", _fn(self.js, "aicBoardPaint"), "render paints into the div company.js hands it")
        self.assertIn("labPaint(", _fn(self.js, "aicBoardPaint"), "Unit economics carries the calculator")

    def test_board_links_ask_for_the_calculator(self):
        click = _fn(self.js, "aicClick")
        self.assertIn("[data-cvboard]", click)
        self.assertIn("AIC.bwant", click, "Build 1 GW yourself → asks the board for Unit economics before company.js opens it")
        self.assertIn("AIC.bwant", _fn(self.js, "aicBoardRedraw"), "a board already painted still honours the request")
        self.assertIn("aicKey(sym) ? 'compute' : 'overview'", _fn(self.js, "aicBoardClick"), "a company on the board opens on the relevant tab")

    def test_verdict_card_and_kpis(self):
        for fn in ("aicVerdictHtml", "aicKpisHtml", "aicNeoHead", "aicHypHead", "aicChipHead"):
            self.assertIn(f"function {fn}(", self.js)
        self.assertIn(".slice(0, 8)", _fn(self.js, "aicKpisHtml"), "at most 8 KPI cards")
        page = _fn(self.js, "aicPageHtml")
        self.assertLess(page.index("${head}"), page.index("${page}"), "verdict + KPIs sit above the company page")

    def test_one_line_texts(self):
        one = _fn(self.js, "aicOneLine")
        self.assertIn('data-tip="', one)
        self.assertIn('tabindex="0"', one)
        case = _fn(self.js, "aicCaseHtml")
        self.assertIn("aicOneLine(", case, "bull / bear / watch / kill print one line each")
        self.assertIn("open", _fn(self.js, "aicClick"))

    def test_position_highlighted(self):
        self.assertIn("aicChainMe(key", _fn(self.js, "aicValueChainHtml"))
        self.assertIn("aicLadMe(key", _fn(self.js, "aicLadderHtml"))
        self.assertIn("aic-me", _fn(self.js, "aicLineRows"))

    def test_downloads_on_the_header_line(self):
        self.assertIn("${aicDlHtml(D)}</div>", _fn(self.js, "aicTopHtml"))
        dl = _fn(self.js, "aicDlHtml")
        self.assertIn('data-cvboard="compute" data-aic-bsub="unit" data-aic-jump="lab"', dl, "Build 1 GW yourself → opens the board at the calculator")
        self.assertIn("AI compute economics →", dl)
        self.assertIn("aicDlHtml(D, true)", _fn(self.js, "aicBoardHtml"), "the board line carries the downloads, not the board links")

    def test_gpu_prices_is_one_table(self):
        gpu = _fn(self.lab, "labGpuHtml")
        self.assertNotIn("labWf(", gpu, "GPU prices: no separate range-bar chart beside the table")
        self.assertEqual(gpu.count("labGpuTable("), 1)
        self.assertIn("lab-gb", _fn(self.lab, "labGpuTable"), "inline range bar per GPU")
        self.assertIn("details", _fn(self.lab, "labGpuMini"), "the drill-down copy of the table is folded")

    def test_who_pays_is_one_table(self):
        hyp = _fn(self.lab, "labHyperHtml")
        self.assertNotIn("labWf(", hyp, "Who pays: one table, not two bar charts")
        self.assertEqual(hyp.count("<table"), 1)
        self.assertIn("lab-me", hyp, "the hyperscaler's own row is highlighted")

    def test_calculator_paints_only_itself(self):
        paint = _fn(self.lab, "labPaint")
        self.assertNotIn("labGpuHtml(", paint)
        self.assertNotIn("labHyperHtml(", paint)
        self.assertIn("lab-three", _fn(self.lab, "labOutHtml"), "money chain | capex build-up | cash curve side by side")


class ComputeRevampCssTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.css = re.sub(r"/\*.*?\*/", "", _read("web", "company_compute.css"), flags=re.S)
        cls.lab = re.sub(r"/\*.*?\*/", "", _read("web", "compute_lab.css"), flags=re.S)

    def _rule(self, css, sel):
        m = re.search(re.escape(sel) + r"\s*\{([^}]*)\}", css)
        self.assertIsNotNone(m, sel)
        return m.group(1)

    def test_one_line_rule(self):
        r = self._rule(self.css, ".aic-1l")
        for p in ("white-space: nowrap", "text-overflow: ellipsis", "overflow: hidden"):
            self.assertIn(p, r)
        self.assertIn("white-space: normal", self._rule(self.css, ".aic-1l.open"))

    def test_layout_rules(self):
        self.assertIn("grid-template-columns", self._rule(self.css, ".aic-two"))
        self.assertIn("grid-template-columns", self._rule(self.css, ".aic-verdict"))
        self.assertIn("grid-template-columns", self._rule(self.css, ".aic-kpis"))
        self.assertIn("display: flex", self._rule(self.css, ".aic-subnav"))
        self.assertIn("grid-template-columns", self._rule(self.lab, ".lab-three"))
        for q in ("max-width: 900px", "max-width: 760px", "max-width: 560px"):
            self.assertIn(q, self.css, q)

    def test_board_rules(self):
        self.assertIn("display: flex", self._rule(self.css, ".aic-btop"))
        self.assertIn("margin: 0", self._rule(self.css, ".aic-btop .aic-subnav"))
        self.assertIn("text-align: right", self._rule(self.css, ".aic-board .num"), "board tables right-align numbers like the tab")
        self.assertIn("var(--bear)", self._rule(self.css, ".aic-board td.dn"))

    def test_marker_reads_in_every_skin(self):
        r = self._rule(self.css, ".aic-here")
        self.assertIn("color: var(--text)", r, "ink on the panel colour, not white on the accent")
        self.assertIn("background: var(--panel)", r)


if __name__ == "__main__":
    unittest.main()
