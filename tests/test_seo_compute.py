"""pipeline/seo_compute.py — the crawlable AI compute pages (/research/ai-compute-economics/, /stock/<slug>/ai-compute/),
the downloads hosting, and the hooks into seo_pages.py / seo_extra.py (brief state/briefs/compute-downloads-seo.md).

No network: compute data is built from the real curated ledger with synthetic price rows pinned to the 2026-11-23
market caps (as tests/test_build_compute_econ.py does); downloads come from a temporary folder with a fake PDF and
Excel file, so the tests hold whether or not web/downloads/ has the real files."""
import html
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
sys.path.insert(0, os.path.join(ROOT, "tests"))
import build_compute_econ as bce  # noqa: E402
import seo_compute as SC  # noqa: E402
from test_build_compute_econ import _ledger, _rows  # noqa: E402

PDF = "neocloud-ai-compute-economics-2026-11.pdf"
XLSX = "neocloud-ai-compute-economics-2026-11.xlsx"
COVERED = ["CRWV", "NBIS", "IREN", "SPCX", "MSFT", "AMZN", "GOOGL", "ORCL", "META", "NVDA"]


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def _fake_downloads(d, pdf=True, xlsx=True):
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    if pdf:
        body = b"%PDF-1.3\n" + b"".join(b"%d 0 obj << /Type /Page /Parent 2 0 R >> endobj\n" % i for i in range(3, 15))
        body += b"2 0 obj << /Type /Pages /Count 12 >> endobj\n/Title (Who gets paid for a gigawatt\\077 Test)\n" + b"x" * 300000
        (d / PDF).write_bytes(body)
    if xlsx:
        (d / XLSX).write_bytes(b"PK\x03\x04" + b"y" * 40000)
    return d


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rot, fund = _rows()
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dl = _fake_downloads(Path(cls.tmp.name) / "downloads")
        cls.C = bce.build(_ledger(), rot, fund, "2026-11-23", cls.dl)
        cls.items = cls.C["downloads"]["items"]

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def build(self, items=None):
        with mock.patch.object(SC, "downloads", lambda dl_dir=None: list(self.items if items is None else items)), \
             mock.patch.object(SC, "pdf_title", lambda p: SC.DOC_TITLE):
            return SC.pages(None, None, self.C)


class PagesTest(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        with mock.patch.object(SC, "downloads", lambda dl_dir=None: list(cls.items)), \
             mock.patch.object(SC, "pdf_title", lambda p: SC.DOC_TITLE):
            cls.P = SC.pages(None, None, cls.C)

    def test_family_is_report_plus_every_covered_name(self):
        want = {SC.REPORT} | {f"/stock/{s.lower()}/ai-compute/" for s in COVERED}
        self.assertEqual(set(self.P), want)

    def test_checks_pass(self):
        self.assertEqual(SC.check(self.P, dl_dir=self.dl), [])

    def test_head_rules(self):
        for path, doc in self.P.items():
            title = html.unescape(re.search(r"<title>(.*?)</title>", doc).group(1))
            desc = html.unescape(re.search(r'<meta name="description" content="([^"]*)"', doc).group(1))
            self.assertLessEqual(len(title), 60, path)
            self.assertLessEqual(len(desc), 160, path)
            self.assertIn(f'<link rel="canonical" href="https://markets.digantdc.com{path}">', doc)
            self.assertNotRegex(doc, r"<script(?![^>]*application/ld\+json)", path)
            self.assertLess(len(doc.encode("utf-8")), 300 * 1024, path)

    def test_app_routes(self):
        self.assertIn('<meta name="app-route" content="#company=IREN&amp;sec=compute">', self.P[SC.REPORT])
        for s in COVERED:
            self.assertIn(f'<meta name="app-route" content="#company={s}&amp;sec=compute">', self.P[f"/stock/{s.lower()}/ai-compute/"])

    def _ld(self, doc):
        blk = re.search(r'<script type="application/ld\+json">(.*?)</script>', doc, re.S).group(1)
        return json.loads(blk.replace("<\\/", "</"))["@graph"]

    def test_report_jsonld(self):
        g = self._ld(self.P[SC.REPORT])
        types = [x["@type"] for x in g]
        for t in ("BreadcrumbList", "Article", "FAQPage", "DigitalDocument", "Dataset"):
            self.assertIn(t, types)
        faq = next(x for x in g if x["@type"] == "FAQPage")["mainEntity"]
        self.assertTrue(5 <= len(faq) <= 10, len(faq))   # +2 GPU-price questions (2026-11-26)
        qs = " ".join(q["name"] for q in faq).lower()
        for w in ("gpus fit in 1 mw", "1 mw and 1 gw", "per mw per year", "coreweave earn per mw", "hyperscalers rent",
                  "$500b–1t", "share prices imply"):
            self.assertIn(w, qs)
        doc = next(x for x in g if x["@type"] == "DigitalDocument")
        self.assertEqual(doc["url"], "https://markets.digantdc.com/downloads/" + PDF)
        self.assertEqual(doc["encodingFormat"], "application/pdf")
        ds = next(x for x in g if x["@type"] == "Dataset")
        self.assertGreaterEqual(len(ds["description"]), 50)
        self.assertEqual(ds["distribution"][0]["contentUrl"], "https://markets.digantdc.com/downloads/" + XLSX)
        art = next(x for x in g if x["@type"] == "Article")
        self.assertEqual(art["associatedMedia"]["contentUrl"], doc["url"])

    def test_report_sections_and_live_numbers(self):
        doc = self.P[SC.REPORT]
        for sid in ("downloads", "money-chain", "gpus-per-mw", "price-ladder", "per-gw-year", "companies", "implied",
                    "hyperscalers", "left-out", "faq", "method"):
            self.assertIn(f'id="{sid}"', doc)
        for s in ("IREN asks $13.0M", "CoreWeave asks $14.4M", "Nebius asks $13.5M", "SpaceX asks $66.5M"):
            self.assertIn(s, doc)
        self.assertIn("(−2%, Undemanding)", doc)
        self.assertIn("Not investment advice", doc)

    def test_report_charts_inline_with_unique_ids(self):
        doc = self.P[SC.REPORT]
        self.assertEqual(len(re.findall(r'<svg[^>]*id="rc-', doc)), 3)
        ids = re.findall(r'\bid="([^"]+)"', doc)
        dup = sorted({i for i in ids if ids.count(i) > 1})
        self.assertEqual(dup, [], f"duplicate ids on the report page: {dup[:5]}")
        for ref in set(re.findall(r'(?:xlink:)?href="#(rc-[^"]+)"', doc)) | set(re.findall(r"url\(#(rc-[^)]+)\)", doc)):
            self.assertIn(f'id="{ref}"', doc)

    def test_download_links(self):
        for path, doc in self.P.items():
            self.assertIn(f'href="/downloads/{PDF}"', doc, path)
            self.assertIn(f'href="/downloads/{XLSX}"', doc, path)
            self.assertIn("Report (PDF, 12 pages,", doc, path)
            self.assertIn("Model (Excel, live formulas,", doc, path)
        for s in COVERED:
            self.assertIn(f'href="{SC.REPORT}"', self.P[f"/stock/{s.lower()}/ai-compute/"])

    def test_company_pages_carry_their_blocks(self):
        crwv = self.P["/stock/crwv/ai-compute/"]
        for t in ('id="read"', 'id="money-chain"', 'id="case"', 'id="watch"', 'id="group"', 'class="cv-tiles"', 'tr class="subj"'):
            self.assertIn(t, crwv)
        self.assertIn("$14.4M", crwv)
        self.assertIn('id="hyperscalers"', self.P["/stock/msft/ai-compute/"])
        self.assertIn('id="gpus-per-mw"', self.P["/stock/nvda/ai-compute/"])

    def test_no_local_paths_or_valuation_words(self):
        for path, doc in self.P.items():
            self.assertNotIn("/Users/", doc, path)
            self.assertNotIn("neocloud-economics/", doc, path)
            low = re.sub(r'<footer class="site">.*?</footer>', "", doc, flags=re.S).lower()
            for w in ("price target", "target price", "upside", "consensus"):
                self.assertNotIn(w, low, f"{path}: {w}")

    # 2026-11-30 SpaceX's tenant contracts: both dated fees, the exit windows, the read on every count; never the old wording
    def test_spacex_contracts_are_dated_sourced_and_current(self):
        doc = html.unescape(self.P["/stock/spcx/ai-compute/"])
        for t in ('id="tenants"', "SpaceX S-1</a></td><td", "20 May 2026", "$1.25B", "10 August 2026", "$2.37B", "Anthropic 424B4</a>", "18 November 2026",
                  "$3.1B", "$120.5B", "5 June 2026", "$0.92B", "1 April 2027 to 1 May 2027", "30 May 2027 to 29 June 2027", "31 March 2027",
                  "covers 69% of the $70B a year", "against 37% on the first filings", "about $12–22B of the $120.5B", "it is Demanding on every count below",
                  "How much does Anthropic pay SpaceX for AI compute?", "Can Anthropic cancel its SpaceX compute contract?"):
            self.assertIn(t, doc, t)
        self.assertIn("https://www.sec.gov/Archives/edgar/data/2130357/000162828026074944/anthropicpbc-424b4.htm", doc)
        for s in COVERED:
            if s != "SPCX":
                self.assertNotIn('id="tenants"', self.P[f"/stock/{s.lower()}/ai-compute/"], s)
        rep = html.unescape(self.P[SC.REPORT])
        for t in ("Anthropic about $3.1B a month from December 2026, up from $1.25B in May 2026; Google $0.92B a month", "$30–55B per GW-year",
                  "Anthropic's contracts run into 2029 (up to $120.5B in all), but after lock-ins to January 2027 and March 2027",
                  "its May 2026 deal with Anthropic works out at about $30M"):
            self.assertIn(t, rep, t)
        for path, d in self.P.items():
            for old in ("$44–55", "300–340 MW", "Anthropic $1.25B a month, Google", "Anthropic contract runs to 2029"):
                self.assertNotIn(old, html.unescape(d), f"{path}: {old}")
        self.assertEqual(SC.updated_of(self.C), "2026-11-30")            # the contracts' check date moves the page's date

    def test_pages_build_without_a_contracts_block(self):
        C = json.loads(json.dumps(self.C))
        C["companies"]["SPCX"].pop("contracts")
        C["companies"]["SPCX"]["calc"].pop("contracts")
        with mock.patch.object(SC, "downloads", lambda dl_dir=None: []):
            P = SC.pages(None, None, C)
        self.assertEqual(len(P), len(self.P))
        self.assertNotIn('id="tenants"', P["/stock/spcx/ai-compute/"])
        self.assertNotIn("()", P[SC.REPORT])
        self.assertEqual((SC.tenant_fees(C), SC.tenant_exit_text(C), SC.tenants_faq(C, "SPCX")), ("", "", []))


class MissingFilesTest(_Base):
    def test_missing_excel_drops_link_and_dataset(self):
        P = self.build([it for it in self.items if it["kind"] == "pdf"])
        doc = P[SC.REPORT]
        self.assertNotIn(XLSX, doc)
        self.assertNotIn('"Dataset"', doc)
        self.assertIn(PDF, doc)
        self.assertEqual(SC.check(P, dl_dir=self.dl), [])

    def test_no_files_still_builds(self):
        P = self.build([])
        self.assertIn(SC.REPORT, P)
        self.assertNotIn("/downloads/", P[SC.REPORT])
        self.assertNotIn('"DigitalDocument"', P[SC.REPORT])
        self.assertIn(f'href="{SC.REPORT}"', P["/stock/crwv/ai-compute/"])
        self.assertEqual(SC.check(P, dl_dir=self.dl), [])

    def test_check_flags_a_missing_download(self):
        with tempfile.TemporaryDirectory() as empty:
            probs = SC.check(self.build(), dl_dir=empty)
        self.assertTrue(any("missing file" in p for p in probs))

    def test_empty_compute_gives_no_pages(self):
        self.assertEqual(SC.pages(None, None, {}), {})

    def test_company_pages_only_for_names_with_a_stock_page(self):
        with mock.patch.object(SC, "downloads", lambda dl_dir=None: []):
            P = SC.pages(None, {"CRWV", "MSFT"}, self.C)
        self.assertEqual(set(P), {SC.REPORT, "/stock/crwv/ai-compute/", "/stock/msft/ai-compute/"})
        self.assertNotIn('href="/stock/iren/ai-compute/"', P[SC.REPORT])


class ComponentsSectionTest(_Base):
    """2026-11-27 "Inside a gigawatt: what each part costs" on /research/ai-compute-economics/ (brief
    state/briefs/compute-components.md), built from the lane fixtures in tests/fixtures/compute_components/."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from test_build_compute_econ import COMP_FIX, _fix_rows
        rot, fund = _fix_rows()
        cls.CC = bce.build(_ledger(), rot, fund, "2026-11-23", cls.dl, COMP_FIX)
        with mock.patch.object(SC, "downloads", lambda dl_dir=None: list(cls.items)), \
             mock.patch.object(SC, "pdf_title", lambda p: SC.DOC_TITLE):
            cls.P = SC.pages(None, None, cls.CC)
        doc = cls.P[SC.REPORT]
        i = doc.index('id="inside-gw"')
        cls.sec = doc[i:doc.index("<h2", i + 10)]

    def test_checks_pass(self):
        self.assertEqual(SC.check(self.P, dl_dir=self.dl), [])

    def test_component_table(self):
        txt = html.unescape(re.sub(r"<[^>]+>", " ", self.sec))
        tot = self.CC["components_meta"]["total_bn"]
        self.assertIn("Inside a gigawatt: what each part costs", txt)
        self.assertIn("$%.1fB" % tot, txt)
        self.assertIn("GPU silicon", txt)
        self.assertIn("$15.0B", txt)
        self.assertRegex(txt, r"\$10\.0B–\$20\.0B")                                     # research range
        self.assertIn("(base split)", txt)                                               # blocks no lane covers yet
        self.assertIn("Electricity is an operating cost, not capex", txt)
        rows = re.findall(r"<tr><td class=\"l\">", self.sec.split("<h3>")[0])
        self.assertEqual(len(rows), 12)                                                  # 11 blocks + total

    def test_key_prices_dated_tagged_sourced(self):
        kp = self.sec.split("<h3>Key unit prices</h3>")[1].split("<h3>")[0]
        self.assertIn("Nvidia gross margin", kp)
        self.assertIn("2026-11-17", kp)
        self.assertIn('href="https://investor.nvidia.com/x" rel="noopener"', kp)
        self.assertLessEqual(kp.count("Power equipment"), 3)                            # 2–3 per block
        self.assertNotIn("Old item", kp)                                                 # the 4th, estimate-tagged price is left out
        self.assertNotIn("No date row", kp)

    def test_players_table(self):
        pl = self.sec.split("<h3>Listed companies in each block</h3>")[1]
        for t in ("SK hynix", "000660.KS", "Siemens Energy", "ENR.DE", "6501.T", "SU.PA", "2317.TW", "300308.SZ"):
            self.assertIn(t, pl, t)
        self.assertIn('<a href="/stock/', pl)
        self.assertIn("Supplies GB300 racks", pl)

    def test_no_banned_forms(self):
        txt = html.unescape(re.sub(r"<[^>]+>", " ", self.sec))
        self.assertIsNone(re.search(r"\$\s?\d[\d,.]*\s?k\b", txt), "$NNk form")
        self.assertIsNone(re.search(r"\b(buy|buys|sell|sells)\b", txt, re.I), "buy/sell wording")
        for w in ("price target", "upside", "consensus", "yahoo", "jefferies", "morgan stanley"):
            self.assertNotIn(w, txt.lower(), w)
        self.assertEqual(SC._no_k("$45k-50k · $1,300k · $ 600 k"), "$45,000-50k · $1,300,000 · $600,000")

    def test_no_section_without_lane_data(self):
        self.assertNotIn('id="inside-gw"', self.build()[SC.REPORT])                      # _Base data has no components
        self.assertEqual(SC.components_section({"components": {}}), "")
        stub_only = {"components": {"gpu": {"id": "gpu", "capex": True, "stub": True, "per_gw": {"value_bn": 15}}}}
        self.assertEqual(SC.components_section(stub_only), "")


class HooksTest(_Base):
    def test_company_bits(self):
        btn, card = SC.company_bits({"sym": "CRWV", "slug": "crwv", "short": "CoreWeave"}, self.C)
        self.assertIn('href="/stock/crwv/ai-compute/"', btn)
        self.assertIn('id="ai-compute"', card)
        self.assertIn("Fair", card)
        self.assertEqual(SC.company_bits({"sym": "AAPL", "slug": "aapl"}, self.C), ("", ""))
        self.assertEqual(SC.company_bits({"sym": "CRWV", "slug": "crwv"}, {}), ("", ""))

    def test_reports_block_and_llms_entry(self):
        with mock.patch.object(SC, "downloads", lambda dl_dir=None: list(self.items)):
            r = SC.reports_html(self.C)
            l = SC.llms_entry(self.C)
        self.assertIn('id="reports"', r)
        self.assertIn(f'href="{SC.REPORT}"', r)
        self.assertIn("/downloads/" + PDF, r)
        self.assertIn("https://markets.digantdc.com/research/ai-compute-economics/", l)
        self.assertIn("https://markets.digantdc.com/downloads/" + PDF, l)
        self.assertIn("https://markets.digantdc.com/downloads/" + XLSX, l)
        self.assertTrue(l.startswith("- [") and l.endswith("\n"))
        self.assertEqual(SC.llms_entry({}), "")

    def test_sitemap_files_lastmod_and_indexnow_once(self):
        import seo_pages
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "site"
            _fake_downloads(out / "downloads")
            (out / "downloads" / "~$lock.xlsx").write_bytes(b"x")
            os.utime(out / "downloads" / PDF, (1795000000, 1795000000))
            changed, state = Path(t) / "changed.txt", Path(t) / "files.json"
            with mock.patch.object(SC, "DL_STATE", state), mock.patch.object(seo_pages, "CHANGED", changed):
                files = SC.sitemap_files(out, note_changes=True)
                self.assertEqual(dict(files)["/downloads/" + PDF], "2026-11-18")
                self.assertEqual(sorted(dict(files)), ["/downloads/" + PDF, "/downloads/" + XLSX])
                self.assertEqual(len(changed.read_text().splitlines()), 2)
                SC.sitemap_files(out, note_changes=True)                       # unchanged files: not queued again
                self.assertEqual(len(changed.read_text().splitlines()), 2)
                (out / "downloads" / XLSX).write_bytes(b"PK new edition")
                SC.sitemap_files(out, note_changes=True)
                self.assertEqual(changed.read_text().splitlines()[-1], "https://markets.digantdc.com/downloads/" + XLSX)
            with mock.patch.object(SC, "DL_STATE", Path(t) / "never.json"):
                SC.sitemap_files(out)                                           # not web_public: notes nothing
                self.assertFalse((Path(t) / "never.json").exists())
        self.assertEqual(SC.sitemap_files(Path(tempfile.gettempdir()) / "no-such-site-xyz"), [])

    def test_pdf_title_decodes_octal_escapes(self):
        self.assertEqual(SC.pdf_title(self.dl / PDF), "Who gets paid for a gigawatt? Test")
        self.assertEqual(SC.pdf_title(Path("/nonexistent.pdf")), SC.DOC_TITLE)

    def test_seo_pages_hooks_once(self):
        sp = _read("pipeline", "seo_pages.py")
        self.assertEqual(sp.count('("seo_compute", lambda m: m.pages(D, pages))'), 1)
        self.assertEqual(sp.count("ai_btn, ai_card = compute_bits(S)"), 1)
        self.assertEqual(sp.count("seo_compute.sitemap_files(out)"), 1)
        self.assertEqual(sp.count("{llms_reports()}"), 1)
        self.assertIn("| fam_stock", sp)                    # family /stock/ pages survive the stale-page sweep
        sx = _read("pipeline", "seo_extra.py")
        self.assertEqual(sx.count("body = [facts_html(facts), reports_html(),"), 1)

    def test_charts_committed_and_clean(self):
        for f, _, _ in SC.CHART_PICK:
            svg = (Path(SC.CHARTS) / f).read_text(encoding="utf-8")
            self.assertTrue(svg.startswith("<svg"))
            self.assertIn('role="img"', svg)
            self.assertNotIn("<metadata", svg)
            pre = "rc-" + f.split(".")[0].replace("_", "-")
            self.assertTrue(all(i.startswith(pre) for i in re.findall(r'\bid="([^"]+)"', svg)), f)
            self.assertNotIn("<script", svg)


class HostingTest(unittest.TestCase):
    """web/downloads/ reaches the public build at stable URLs, outside the edge function and every noindex rule."""

    def test_rsync_does_not_exclude_downloads(self):
        sh = _read("build_public.sh")
        excl = re.findall(r"--exclude '([^']+)'", sh.split("# belt-and-suspenders")[0])
        self.assertTrue(excl)
        for pat in excl:
            self.assertNotIn("download", pat)
            self.assertNotIn(pat, ("*.pdf", "*.xlsx", "*/", "*"))
        self.assertIn('"$SRC"/ "$OUT"/', sh)

    def test_not_routed_through_the_edge_function(self):
        import seo_pages
        for p in seo_pages.EDGE_ROUTES["include"]:
            self.assertFalse(p == "/*" or p.startswith("/downloads"), p)

    def test_not_hashed_or_noindexed(self):
        stamp = _read("pipeline", "stamp_public.py")
        self.assertIn('d = site / "data"', stamp)            # content-addressing touches data/ (and ?v= code refs) only
        self.assertNotIn("downloads", stamp)
        import seo_public
        rules = re.findall(r"^(/\S*)\n\s+X-Robots-Tag: noindex", seo_public.HEADERS_SEO, re.M)
        self.assertTrue(rules)
        self.assertFalse(any(r.startswith("/downloads") or r == "/*" for r in rules), rules)
        self.assertNotIn("downloads", _read("pipeline", "public_assets", "_headers"))

    def test_real_files_fit_the_cap(self):
        d = Path(ROOT) / "web" / "downloads"
        for p in d.glob("*") if d.is_dir() else []:
            self.assertLess(p.stat().st_size, 20 * 1024 * 1024, p.name)


if __name__ == "__main__":
    unittest.main()
