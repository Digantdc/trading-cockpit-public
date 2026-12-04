"""pipeline/seo_landscape.py — the sector report pages (/research/<slug>/), the "Where it fits" block on existing
/stock/<slug>/ pages, the downloads, and the hooks into seo_pages.py / seo_extra.py (brief
state/briefs/sector-landscape.md, "Search pages").

No network, and no dependence on tonight's prices: the tests use two made-up data sets in the builder's output shape (one
like the AI compute sector, one about cocoa, to prove that nothing is AI-specific). RealDataTest also checks the live
data files when they are there, against their own numbers rather than fixed ones."""
import copy
import html
import json
import math
import os
import re
import sys
import tempfile
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import seo_landscape as SL  # noqa: E402

PDF, XLSX = "neocloud-sector-overview-2026-11.pdf", "neocloud-sector-overview-2026-11.xlsx"
PAGE, COCOA_PAGE = "/research/neocloud-sector-overview/", "/research/cocoa-trade/"
SITE = "https://markets.digantdc.com"
SEC = "https://www.sec.gov/Archives/"
LIVE = dict.fromkeys(("close", "mcap", "ev", "off_high", "r_1m", "r_3m", "ytd", "pe", "fwd_pe", "ev_s", "rev_g"))
HOSTILE = "<img src=x onerror=\"alert(1)\">'\"&<!--<script>alert(2)</script>"
ITEMS = [{"kind": "pdf", "href": "downloads/" + PDF, "file": PDF, "label": "Report", "fmt": "PDF", "bytes": 1, "size": "9 KB", "pages": 3},
         {"kind": "xlsx", "href": "downloads/" + XLSX, "file": XLSX, "label": "Workbook", "fmt": "Excel", "bytes": 1, "size": "9 KB"}]


def _read(*parts):
    with open(os.path.join(ROOT, *parts), encoding="utf-8") as f:
        return f.read()


def F(v=None, tag="R", src=SEC + "a.htm", **kw):
    return dict({"v": v, "tag": tag, "src": src}, **kw)


def col(k, lab, f, frm, **kw):
    return dict({"k": k, "lab": lab, "f": f, "from": frm, "tip": f"What {lab} means"}, **kw)


def co(cid, name, layer, sym=None, **kw):
    base = {"id": cid, "sym": sym, "alias": [], "name": name, "layer": layer, "role": f"What {name} does", "facts": {}, "rivals": [],
            "risks": [], "watch": [], "kill": "", "value": None, "carve": None, "go": None, "note": None, "live": dict(LIVE),
            "size": {"v": None, "kind": None, "note": ""}, "cells": {}, "read": None}
    return dict(base, **kw)


def _ai():
    """(core, report) shaped like build_landscape.py's output for the AI compute sector: every block, every tag, and a
    figure missing in each way a figure can be missing."""
    core = {
        "schema": "landscape-v1", "id": "ai-compute", "label": "AI compute", "title": "Neoclouds and the AI compute chain",
        "as_of": "2026-11-30", "prices_as_of": "2026-11-27", "built": "2026-11-30T07:19:15+00:00",
        "verdict": {"head": "Orders grew, but money got expensive", "text": "Two labs signed most of the contract value named here.",
                    "tiles": [{"v": "−73%", "l": "average fall from 52-week highs", "tag": "R"},
                              {"v": "$1.38T", "l": "signed by two labs", "tag": "E"}]},
        "reads": {"title": "What each price needs, against what the company delivers", "unit": "$M per MW-year", "needs": "Price needs now",
                  "has": "Delivers", "floor": {"v": 14.4, "lab": "cost floor"}, "note": "SpaceX is judged on its planned fleet."},
        "layers": [
            {"id": "neocloud", "label": "Listed neoclouds", "role": "Rent out GPU clusters", "pay": "$20–25M per MW-year", "risk": "Debt cost",
             "cols": [col("ev", "EV", "usd_b", "live", bar=True), col("backlog", "Backlog", "usd_b", "fact", bar=True),
                      col("backlog_ev", "Backlog ÷ EV", "x", "calc", calc={"num": "backlog", "den": "ev"}),
                      col("ev_rr", "EV ÷ run-rate", "x", "calc", calc={"num": "ev", "den": "runrate"}),
                      col("needs", "Price needs", "usd_m", "read"), col("has", "Delivers", "usd_m", "read"),
                      col("gap", "Gap", "pct", "read"), col("power", "Power, GW", "txt", "fact"),
                      col("top_share", "Biggest buyers", "pct", "fact"), col("off_high", "From 52w high", "pct", "live")],
             "sort": {"k": "gap", "dir": "asc"}},
            {"id": "private", "label": "Private neoclouds", "role": "The same business, funded privately", "pay": "Same rents", "risk": "Funding",
             "cols": [col("last_value", "Last value", "usd_b", "fact", bar=True), col("live", "Live power, MW", "mw", "fact")],
             "sort": {"k": "last_value", "dir": "desc"}},
            {"id": "hyper", "label": "Big clouds", "role": "Rent capacity and compete for it", "pay": "Resale", "risk": "Spending ahead of demand",
             "cols": [col("mcap", "Mkt cap", "usd_b", "live", bar=True), col("capex", "2026 capex", "usd_b", "fact", bar=True),
                      col("fwd_pe", "Fwd P/E", "x", "live")], "sort": {"k": "mcap", "dir": "desc"}},
            {"id": "lab", "label": "AI labs", "role": "Turn compute into products", "pay": "Usage fees", "risk": "Commitments far above revenue",
             "cols": [col("commit", "Signed compute", "usd_b", "fact", bar=True)], "sort": {"k": "commit", "dir": "desc"}}],
        "companies": [
            co("CRWV", "CoreWeave", "neocloud", "CRWV", rivals=["SPCX", "nscale", "GOOGL"], kill="A major customer delays.",
               facts={"backlog": F(132.5, basis="revenue backlog", period="30-Sep-2026"), "runrate": F(20.5, "G", SEC + "g.htm", basis="midpoint", unit="$B"),
                      "power": F(None, "R", t="1.7 live · 4.6 contracted"), "top_share": F(54)},
               risks=[{"t": "Two unnamed customers are over half of revenue", "num": "30% + 24% of Q3", "tag": "R", "src": SEC + "risk.htm"},
                      {"t": "Interest exceeds profit", "num": "$846M against $207M", "tag": "P", "src": "https://press.example.com/a"}],
               watch=[{"d": "2027-03-04", "t": "Q4 results (projected)"}],
               live=dict(LIVE, close=44.15, mcap=24.553, ev=64.95, off_high=-68.07), size={"v": 64.95, "kind": "ev", "note": ""},
               cells={"ev": 64.95, "backlog": 132.5, "backlog_ev": 2.04, "ev_rr": 3.168, "needs": 14.26, "has": 11.1, "gap": 0.28441,
                      "power": "1.7 live · 4.6 contracted", "top_share": 54, "off_high": -68.07},
               read={"needs": 14.26, "has": 11.1, "gap": 0.28441, "word": "Fair", "plan": 14.29, "basis": "ARR $20.5B ÷ 1.85 GW", "est": False,
                     "peak": 17.83, "peak_close": 137.98, "peak_d": "2026-05-06"}),
            co("SPCX", "SpaceX (AI compute)", "neocloud", "SPCX", rivals=["CRWV"],
               carve=F(500, "E", "", note="Our estimate of Starlink and launch"),
               facts={"backlog": F(63.0, "P", "https://press.example.com/call"), "runrate": F(100.0, "G"), "top_share": F(34.5)},
               live=dict(LIVE, close=133.59, mcap=1814.294, ev=1763.27, off_high=-40.8),
               size={"v": 1263.27, "kind": "ev", "note": "Our estimate of Starlink and launch, taken off"},
               cells={"ev": 1763.27, "backlog": 63.0, "backlog_ev": 0.036, "ev_rr": 17.633, "needs": 66.68, "has": 25.5, "gap": 1.61496,
                      "power": None, "top_share": 34.5, "off_high": -40.8},
               read={"needs": 66.68, "has": 25.5, "gap": 1.61496, "word": "Demanding", "plan": 25.5, "basis": "about $70B ÷ 2.75 GW", "est": True,
                     "peak": 109.32, "peak_close": 201.8, "peak_d": "2026-06-16"}),
            co("IREN", "IREN", "neocloud", "IREN", live=dict(LIVE, mcap=9.1, off_high=-71.4), size={"v": 9.1, "kind": "mcap", "note": ""},
               cells={"ev": None, "backlog": None, "gap": -0.03448, "needs": 12.84, "has": 13.3, "off_high": -71.4},
               read={"needs": 12.84, "has": 13.3, "gap": -0.03448, "word": "Undemanding", "plan": None, "basis": None, "est": False,
                     "peak": None, "peak_close": None, "peak_d": None}),
            co("nscale", "Nscale", "private", rivals=["CRWV", "crux"], note="IPO filed, not priced",
               facts={"last_value": F(14.6, basis="company-stated"), "live": F(None, "R", t="not disclosed"), "signed_total": F(105.8, unit="$B"), "sites": F(3, unit="sites")},
               value=F(14.6, basis="company-stated"), size={"v": 14.6, "kind": "value", "note": ""},
               risks=[{"t": "Almost all contract value depends on delivery", "num": "$6.4B active", "tag": "E", "src": SEC + "n.htm"}],
               cells={"last_value": 14.6, "live": "not disclosed"}),
            co("crusoe", "Crusoe", "private", facts={"last_value": F(30.9, "P", "https://press.example.com/c"), "live": F(1000, "P", t="~1,000")},
               value=F(30.9, "P", "https://press.example.com/c"), size={"v": 30.9, "kind": "value", "note": ""},
               cells={"last_value": 30.9, "live": 1000}),
            co("crux", "Crux AI", "private", facts={"last_value": F(None), "live": F(None)}, cells={"last_value": None, "live": None}),
            co("GOOGL", "Alphabet", "hyper", "GOOGL", alias=["GOOG"], rivals=["CRWV"], facts={"capex": F(200, "G", SEC + "goog.htm")},
               live=dict(LIVE, mcap=3350.0, fwd_pe=19.2), size={"v": 3350.0, "kind": "mcap", "note": ""},
               cells={"mcap": 3350.0, "capex": 200, "fwd_pe": 19.2}),
            co("WYFI", "WhiteFiber", "hyper", "WYFI", cells={"mcap": None, "capex": None, "fwd_pe": None}),
            co("openai", "OpenAI", "lab", facts={"commit": F(710.4, "E", note="named contracts only")}, value=F(1250, "P", "https://press.example.com/o"),
               size={"v": 1250.0, "kind": "value", "note": ""}, cells={"commit": 710.4}),
            co("ANT", "Anthropic", "lab", "ANT", facts={"commit": F(900.9)}, live=dict(LIVE, mcap=1228.127),
               size={"v": 1228.127, "kind": "mcap", "note": ""}, cells={"commit": 900.9})],
        "links": [
            {"from": "openai", "to": "GOOGL", "kind": "rent", "bn": 300.0, "label": "Reported deal", "term": "5 yr", "tag": "P", "src": "https://press.example.com/300"},
            {"from": "ANT", "to": "SPCX", "kind": "rent", "bn": 120.5, "label": "Up to this into 2029", "tag": "R", "src": SEC + "ant.htm"},
            {"from": "ANT", "to": "GOOGL", "kind": "supply", "bn": 161.2, "label": "Five-year chip leases", "tag": "R", "src": SEC + "ant.htm"},
            {"from": "openai", "to": "CRWV", "kind": "rent", "bn": 22.4, "label": "Three orders", "tag": "R", "src": SEC + "crwv.htm"},
            {"from": "CRWV", "to": "IREN", "kind": "lease", "bn": 14.0, "label": "Our estimate of base rent", "tag": "E", "src": SEC + "e.htm", "mw": 530},
            {"from_name": "Unnamed AI lab", "to": "IREN", "kind": "lease", "bn": 37.1, "label": "Corsicana", "tag": "R", "src": SEC + "riot.htm", "mw": 1101},
            {"from_name": "Unnamed AI lab", "to": "nscale", "kind": "lease", "bn": 5.2, "label": "Another site", "tag": "G", "src": SEC + "cifr.htm"},
            {"from": "GOOGL", "to": "CRWV", "kind": "lease", "bn": None, "label": "Price not stated", "tag": "R", "src": SEC + "u.htm"},
            {"from": "GOOGL", "to": "crux", "kind": "backstop", "bn": 10.0, "label": "May guarantee up to this", "tag": "R", "src": SEC + "b.htm"},
            {"from": "GOOGL", "to": "ANT", "kind": "investment", "bn": None, "label": "Shares", "tag": "P", "src": "https://press.example.com/inv"}],
        "riskmap": {"x": "Renewal risk", "y": "Funding risk", "quads": ["Building with borrowed money", "Both: the most fragile", "Own cash, long contracts",
                                                                       "Funded, but tied to AI demand"],
                    "pts": [{"id": "CRWV", "x": 4.6, "y": 8.6, "why": "bonds near 15%"}, {"label": "Other big clouds", "x": 2.4, "y": 0.9, "why": "large cash flows"}],
                    "note": "Our judgement from the facts shown here."},
        "conc": [{"id": "SPCX", "share": 34.5, "basis": "'Customer B' share of Q3 revenue", "tag": "R", "src": SEC + "c1.htm", "note": ""},
                 {"id": "nscale", "share": 84, "basis": "two buyers at their maximums", "tag": "E", "src": SEC + "c2.htm", "note": "(43.8 + 44.6) ÷ 105.8"}],
        "report": {"title": "Neocloud sector overview", "date": "2026-11-30", "page": PAGE, "items": copy.deepcopy(ITEMS)}}
    report = {
        "schema": "landscape-v1", "id": "ai-compute", "as_of": "2026-11-30", "prices_as_of": "2026-11-27",
        "chain": [{"k": "Electricity", "lo": 0.77, "hi": 0.77, "unit": "$M per MW-year", "note": "1.25 MW from the grid", "layer": None},
                  {"k": "GPU rent, 2026 deals", "lo": 20.0, "hi": 25.0, "unit": "$M per MW-year", "note": "Stated on calls", "layer": "neocloud"}],
        "grids": [{"id": "debt", "title": "Pre-tax profit per MW", "rows": ["$9.7M deal", "$22M deal"], "cols": ["4%", "7.9%"],
                   "cells": [[-0.1, None], [12.2, 0]], "f": "usd_m", "note": "Our model (E)"}],
        "market": {"tiles": [{"v": ">$25B", "l": "revenue in 2025", "tag": "R", "src": "https://research.example.com/a"}],
                   "estimates": [{"firm": "Synergy", "yr": "2031", "v": 400, "scope": "All revenue", "tag": "R", "src": "https://research.example.com/b"}],
                   "ref": {"v": 25, "lab": "2025: more than $25B"},
                   "shares": {"title": "Cloud services by seller", "rows": [{"k": "Amazon", "v": 26}, {"k": "Everyone else", "v": 74}]},
                   "capex": {"title": "2026 spending plans, $B", "rows": [{"k": "Alphabet", "v": 200, "id": "GOOGL"}, {"k": "CoreWeave", "v": 38, "id": "CRWV"}]},
                   "gaps": [{"k": "Revenue", "lo": "$53B in 2030", "hi": "near $400B in 2031"}], "segments": [{"k": "By job", "t": "No reliable split"}],
                   "note": "Spending plans mix guidance with our estimates."},
        "story": {"title": "Two shocks: dearer money and new competition", "start": "2026-01-02", "lines": ["CRWV", "SPCX", "QQQ"],
                  "skip": ["2026-07-06", "2026-07-07"],
                  "events": [{"d": "2026-06-12", "t": "SpaceX starts trading", "src": "https://press.example.com/e1"}, {"d": "2026-11-12", "t": "A results day"}],
                  "causes": [{"num": "~15%", "head": "Debt became expensive", "l": "yield on CoreWeave's bonds", "src": "https://press.example.com/d", "t": "Loans stayed open."}],
                  "held": {"head": "Orders kept growing", "t": "Backlog rose 27%."},
                  "paths": {"CRWV": [["2026-01-02", 100.0], ["2026-06-12", 150.2], ["2026-11-27", 55.7]],
                            "SPCX": [["2026-01-02", 100.0], ["2026-11-27", 80.0]], "QQQ": [["2026-01-02", 100.0], ["2026-11-27", 106.4]]}},
        "debates": [{"k": "How long do GPUs last?", "lean": 0.4, "bull": "Rents recovered.", "bear": "Five years at Nebius.", "read": "It matters less now.",
                     "src": ["https://research.example.com/g", "javascript:alert(1)"]}],
        "dates": [{"d": "2026-11-01", "t": "An old event", "why": "done", "ids": [], "ok": True},
                  {"d": "2026-12-08", "t": "SpaceX share unlock", "why": "Reports differ", "ids": ["SPCX"], "ok": False, "src": "https://press.example.com/u"},
                  {"d": "2027-01-26", "to": "2027-02-04", "t": "Big cloud results", "why": "Projected", "ids": ["GOOGL"], "ok": False},
                  {"d": "2027-01", "t": "Texas Legislature", "why": "", "ids": ["IREN"], "ok": True}],
        "kills": [{"t": "Big clouds cut their spending plans", "num": "26 Jan–4 Feb"}], "helps": [{"t": "Loans stay available"}],
        "deals": [{"d": "2026-09-17", "t": "Crusoe: first close", "v": "$30.9B value", "unit": "", "status": "Part of a round", "tag": "P", "src": "https://press.example.com/z"}],
        "method": ["Gap = price needs ÷ delivers − 1.", "Cost floor: $14.4M per MW-year."],
        "sources": [{"t": "CoreWeave 10-Q", "u": SEC + "10q.htm"}, {"t": "Bad", "u": "ftp://example.com/x"}]}
    return core, report


def _cocoa():
    """A sector with other words, units, symbols and layers, a read worked out from market value, and several blocks missing.
    It shares one company (GOOGL, a made-up owner) with the first sector."""
    core = {
        "schema": "landscape-v1", "id": "cocoa", "label": "Cocoa", "title": "The cocoa trade", "as_of": "2026-12-01", "prices_as_of": "2026-11-27",
        "reads": {"title": "Sales each price needs", "unit": "$B a year", "needs": "Needs", "has": "Sells", "floor": None, "note": ""},
        "layers": [{"id": "grinder", "label": "Grinders", "role": "Turn beans into butter", "pay": "A fee per tonne", "risk": "Bean prices",
                    "cols": [col("mcap", "Mkt cap", "usd_b", "live", bar=True), col("needs", "Needs", "usd_b", "read"), col("gap", "Gap", "pct", "read"),
                             col("kt", "Beans, thousand tonnes", "int", "fact", bar=True), col("open", "Opened", "date", "fact")],
                    "sort": {"k": "kt", "dir": "desc"}},
                   {"id": "maker", "label": "Chocolate makers", "role": "Make chocolate", "pay": "Shelf prices", "risk": "Demand", "cols": [], "sort": None}],
        "companies": [co("BARN.SW", "Barry", "grinder", "BARN.SW", facts={"kt": F(1234567), "open": F(None, t="2019-05")}, rivals=["olam"],
                         live=dict(LIVE, mcap=6.2, off_high=-4.0), size={"v": 6.2, "kind": "mcap", "note": ""},
                         cells={"mcap": 6.2, "needs": 9.0, "gap": 0.125, "kt": 1234567, "open": "2019-05"},
                         read={"needs": 9.0, "has": 8.0, "gap": 0.125, "word": "Fair", "plan": None, "basis": "last year's sales", "est": False,
                               "peak": None, "peak_close": None, "peak_d": None}),
                      co("olam", "Olam", "grinder", facts={"kt": F(900, "E", note="900 = 3 × 300")}, rivals=["BARN.SW"], cells={"kt": 900}),
                      co("GOOGL", "Alphabet", "maker", "GOOGL", risks=[{"t": "One buyer", "num": "60%", "tag": "G", "src": SEC + "k.htm"}])],
        "links": [{"from": "olam", "to": "BARN.SW", "kind": "supply", "bn": 1.5, "label": "Beans", "tag": "R", "src": SEC + "q.htm"}],
        "report": {"title": "The cocoa trade", "date": "2026-12-01", "page": COCOA_PAGE, "items": []}}
    return core, {"story": {"title": "A short crop", "start": "2026-01-02", "lines": ["BARN.SW"], "events": [],
                            "causes": [{"num": "+40%", "head": "Beans cost more", "l": "since January", "t": ""}],
                            "paths": {"BARN.SW": [["2026-01-02", 100], ["2026-11-27", 131]]}}}


def data(*sectors):
    by = {}
    for C, _ in sectors:
        for c in C["companies"]:
            for s in [c.get("sym"), *(c.get("alias") or [])]:
                if s:
                    by.setdefault(s, []).append([C["id"], c["id"]])
    return {"by": by, "sectors": list(sectors)}


def downloads(d, pdf=True, xlsx=True):
    d = Path(d)
    d.mkdir(parents=True, exist_ok=True)
    if pdf:
        (d / PDF).write_bytes(b"%PDF-1.3\n" + b"".join(b"%d 0 obj << /Type /Page >> endobj\n" % i for i in range(3, 18)) + b"x" * 300000)
    if xlsx:
        (d / XLSX).write_bytes(b"PK\x03\x04" + b"y" * 40000)
    return d


def ld(doc):
    return json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', doc, re.S).group(1))["@graph"]


def section(doc, sid):
    """The HTML of one section of the page, from its heading to the next one."""
    i = doc.index(f'<h2 id="lsr-{sid}"')
    j = doc.find("<h2 ", i + 5)
    return doc[i:j if j > 0 else len(doc)]


class _Links(HTMLParser):
    def __init__(self, doc):
        super().__init__()
        self.hrefs, self.tags, self.handlers = [], set(), []
        self.feed(doc)

    def handle_starttag(self, tag, attrs):
        self.tags.add(tag + (":ld" if tag == "script" and dict(attrs).get("type") == "application/ld+json" else ""))
        self.handlers += [k for k, _ in attrs if k.startswith("on")]
        self.hrefs += [v or "" for k, v in attrs if k in ("href", "src", "xlink:href")]


class _Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dl = downloads(Path(cls.tmp.name) / "downloads")
        cls.empty = Path(cls.tmp.name) / "no-files"
        cls.empty.mkdir()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def build(self, *sectors, dl=None, pages=None, D=None):
        return SL.pages(D, pages, data(*(sectors or (_ai(),))), dl or self.dl)

    def clean(self, pages_, dl=None):
        self.assertEqual(SL.check(pages_, dl_dir=dl or self.dl), [])


class PageTest(_Base):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.P = SL.pages(None, None, data(_ai()), cls.dl)
        cls.doc = cls.P[PAGE]
        cls.txt = SL.visible(cls.doc)
        cls.S = SL.Sector(*_ai(), dl_dir=cls.dl)

    def test_one_page_per_sector_and_nothing_else(self):
        self.assertEqual(list(self.P), [PAGE])
        self.assertEqual(sorted(SL.pages(None, None, data(_ai(), _cocoa()), self.dl)), sorted([PAGE, COCOA_PAGE]))

    def test_checks_pass(self):
        self.clean(self.P)

    def test_head_rules_and_app_route(self):
        title = html.unescape(re.search(r"<title>(.*?)</title>", self.doc).group(1))
        desc = html.unescape(re.search(r'<meta name="description" content="([^"]*)"', self.doc).group(1))
        self.assertEqual(title, "Neocloud sector overview: 10 companies, who pays whom")
        self.assertTrue(50 <= len(desc) <= 160 and "CoreWeave" in desc and "4 layers" in desc, desc)
        self.assertIn(f'<link rel="canonical" href="{SITE}{PAGE}">', self.doc)
        self.assertIn('<meta name="app-route" content="#company=CRWV&amp;sec=market&amp;board=sectors&amp;lsid=ai-compute">', self.doc)
        self.assertIn('href="/#company=CRWV&amp;sec=market&amp;board=sectors&amp;lsid=ai-compute"', self.doc)
        self.assertNotRegex(self.doc, r"<script(?![^>]*application/ld\+json)")
        self.assertLess(len(self.doc.encode("utf-8")), 300 * 1024)

    def test_every_block_is_there_and_the_nav_links_to_it(self):
        for sid in ("map", "layers", "money", "depend", "chain", "needs", "market", "story", "debates", "risk", "dates", "kills", "deals",
                    "companies", "faq", "method", "downloads"):
            self.assertIn(f'<h2 id="lsr-{sid}">', self.doc, sid)
            self.assertIn(f'<a href="#lsr-{sid}">', self.doc, sid)

    def test_verdict_and_tiles_carry_both_dates(self):
        self.assertIn("Orders grew, but money got expensive. Two labs signed", self.txt)
        self.assertIn("Research checked 30 Nov 2026; share prices, market values and everything worked out from them use the 27 Nov 2026 close.", self.txt)
        self.assertIn('<b>−73%<span class="lsr-r">R</span></b>', self.doc)
        self.assertIn('<b><i class="lsr-q">$1.38T</i><span class="lsr-e">E</span></b>', self.doc)

    def test_each_layer_says_what_it_does_how_it_is_paid_and_its_risk(self):
        sec = html.unescape(section(self.doc, "layers"))
        for lay in _ai()[0]["layers"]:
            for k in ("label", "role", "pay", "risk"):
                self.assertIn(lay[k], sec)
            for c in lay["cols"]:
                self.assertIn(c["lab"], sec)
                self.assertIn(c["tip"], sec)
        self.assertIn("Sorted by Gap, smallest first. EV and From 52w high: 27 Nov 2026 close. Worked out here: Backlog ÷ EV and EV ÷ run-rate.", sec)
        names = re.findall(r'<td class="l"><a href="[^"]+">([^<]+)</a>', section(self.doc, "layers"))
        self.assertEqual(names[:3], ["IREN", "CoreWeave", "SpaceX (AI compute)"])                # by gap
        self.assertEqual(names[3:6], ["Crusoe", "Nscale", "Crux AI"])                              # by value, unknown last

    def test_every_company_is_a_link(self):
        for c in _ai()[0]["companies"]:
            want = f'/stock/{c["sym"].lower()}/' if c["sym"] else "#lsr-co-" + c["id"]
            self.assertIn(f'<a href="{want}">{html.escape(c["name"])}</a>', self.doc, c["id"])
            self.assertIn(f'id="lsr-co-{c["id"].lower()}"', self.doc)
            if c["sym"]:
                self.assertIn(f'href="/#company={c["sym"]}&amp;sec=landscape"', self.doc)

    def test_links_follow_the_pages_that_exist(self):
        doc = self.build(pages={"CRWV", "GOOG"})[PAGE]
        self.assertIn('<a href="/stock/crwv/">CoreWeave</a>', doc)
        self.assertIn('<a href="/stock/goog/">Alphabet</a>', doc)                                  # the alias has the page
        self.assertNotIn("/stock/googl/", doc)
        self.assertIn('<a href="#lsr-co-iren">IREN</a>', doc)                                      # listed, but no page
        self.assertNotIn("/stock/iren/", doc)
        D = mock.Mock(by={"GOOGL": {"slug": "googl-us"}}, kept_of={"WYFI": "GOOGL"})
        doc = self.build(pages={"GOOGL"}, D=D)[PAGE]
        self.assertIn('<a href="/stock/googl-us/">WhiteFiber</a>', doc)                            # a duplicate line → the kept one

    def test_gaps_print_as_the_app_prints_them(self):
        sec = SL.visible(section(self.doc, "needs"))
        for t in ("+161% Demanding", "+28% Fair", "−3% Undemanding", "+161% Demanding about $70B"):
            self.assertIn(t, sec)
        self.assertNotIn("162%", self.txt)
        self.assertLess(sec.index("−3% Undemanding"), sec.index("+28% Fair"))                      # smallest gap first
        self.assertLess(sec.index("+28% Fair"), sec.index("+161% Demanding"))
        self.assertIn("at or below 0% is Undemanding, up to +35% Fair, above that Demanding", sec)
        self.assertIn("cost floor $14.4M E", sec)                                                  # the floor is ours, so it says so

    # ── the pictures ──
    def bar(self, sec, name):
        """(text at the right, [(class, width %)]) of one bar row."""
        row = sec[sec.index(f">{html.escape(name)}</text>"):]
        row = re.split(r"</svg>|<a href|<text x=\"0%\"", row, maxsplit=1)[0] if not row.startswith(f">{html.escape(name)}</text></a>") \
            else re.split(r"</svg>|<a href|<text x=\"0%\"", row[len(name):], maxsplit=1)[0]
        return (html.unescape(re.search(r'text-anchor="end">([^<]*)</text>', row).group(1)),
                [(c, float(w)) for w, c in re.findall(r'<rect [^>]*width="([\d.]+)%"[^>]*class="(\w)"', row)])

    def test_map_bars_use_one_log_scale(self):
        sec = section(self.doc, "map")
        self.assertIn("each gridline is 10 times the one before it", sec)
        lo, hi = 0, 4                                                                              # $1B … $10T around $9.1B–$3.35T
        for name, v, text, cls in (("CoreWeave", 64.95, "$65.0B EV", "f"), ("SpaceX (AI compute)", 1263.27, "$1.26T EV E", "o"),
                                   ("Nscale", 14.6, "$14.6B round", "f"), ("Crusoe", 30.9, "$30.9B round P", "o"),
                                   ("Alphabet", 3350, "$3.35T cap", "f"), ("OpenAI", 1250, "$1.25T round P", "o")):
            right, bars = self.bar(sec, name)
            self.assertEqual((right, [c for c, _ in bars]), (text, [cls]), name)                   # press and estimates are hollow
            self.assertAlmostEqual(bars[0][1], 100 * (math.log10(v) - lo) / (hi - lo), delta=0.02, msg=name)
        self.assertEqual(self.bar(sec, "Crux AI"), ("size not known", []))                     # unknown: no bar, never a zero
        self.assertIn("Our estimate of Starlink and launch, taken off.", sec)

    def test_pictures_are_fluid_svg_with_real_text(self):
        svgs = self.doc.split('<svg class="lsr-svg" ')[1:]
        self.assertGreaterEqual(len(svgs), 10)
        for v in svgs:
            tag, rest = v.split(">", 1)
            self.assertNotIn("viewBox", tag)                                                       # no scaling: text stays readable on a phone
            self.assertIn('width="100%"', tag)
            self.assertIn("aria-label=", tag)
            self.assertIn("<text ", rest.split("<figcaption", 1)[0])
        self.assertEqual(self.doc.count("<title"), 1)                                              # seo_extra's checker reads an svg <title> as the page's
        for fig in ("map", "money", "needs", "story", "risk"):
            self.assertIn(f'id="lsr-fig-{fig}"', self.doc)
        ids = re.findall(r'\sid="([^"]+)"', re.search(r"<main.*</main>", self.doc, re.S).group(0))
        self.assertEqual(len(ids), len(set(ids)))
        self.assertTrue(all(i.startswith("lsr-") for i in ids), ids)

    def test_money_map_and_shares_match_the_links(self):
        cons = [k for k in _ai()[0]["links"] if k["kind"] in ("rent", "lease", "supply") and k["bn"]]
        tot = sum(k["bn"] for k in cons)
        own = {p: sum(k["bn"] for k in cons if k.get("from") == p) for p in ("openai", "ANT")}
        P = self.S.payers()
        self.assertAlmostEqual(P["total"], tot)
        self.assertAlmostEqual(tot, 660.4)
        self.assertEqual([p["name"] for p in P["lead"]], ["OpenAI", "Anthropic"])                  # 49%, so the second is needed for half
        self.assertAlmostEqual(P["lead"][0]["share"], own["openai"] / tot)
        self.assertAlmostEqual(P["lead_share"], (own["openai"] + own["ANT"]) / tot)
        sec = SL.visible(section(self.doc, "money"))
        self.assertIn("OpenAI $322.4B (49%) and Anthropic $281.7B (43%) are the largest payers: 91% of $660.4B in 7 contracts with a stated "
                      "amount (our sum): $346.4B is reported or guided, $300B press and $14B our estimate. Another 1 contract does not disclose an amount.", sec)
        self.assertIn("this is not the size of the market", sec)
        fig = section(self.doc, "money").split("</figure>")[0]
        self.assertEqual(fig.count('<path class="fw '), 7)
        self.assertEqual(fig.count(' so" d='), 2)                                                  # the press and the estimated contract
        self.assertIn("$300B P +", SL.visible(fig))
        right, bars = self.bar(section(self.doc, "money").split("</figure>")[1], "OpenAI")
        self.assertEqual((right, [c for c, _ in bars]), ("$322.4B · 49% P", ["f", "o"]))           # firm part solid, press part hollow
        self.assertAlmostEqual(bars[0][1], 100 * 22.4 / 322.4, delta=0.1)

    def test_unnamed_parties_are_plain_labels_and_never_merged(self):
        rows = [p for p in self.S.payers()["rows"] if p["name"] == "Unnamed AI lab"]
        self.assertEqual([p["bn"] for p in rows], [37.1, 5.2])
        self.assertNotIn(">Unnamed AI lab</a>", self.doc)
        self.assertNotIn(">Unnamed AI lab</text></a>", self.doc)
        self.assertIn("Unnamed AI lab → IREN", html.unescape(self.doc))

    def test_support_is_kept_out_of_the_contract_total(self):
        sup = section(self.doc, "money").split("<h3>Guarantees and stakes</h3>")[1]
        self.assertIn("Who supports", sup)
        self.assertRegex(sup, r'\$10B<a class="lsr-r" href="https://www\.sec\.gov/Archives/b\.htm" rel="noopener">R</a>')
        self.assertIn('<span class="note">not disclosed</span><a class="lsr-p" href="https://press.example.com/inv"', sup)
        self.assertIn("never added to them", sup)
        self.assertIn(">Guarantee<", sup)
        self.assertIn(">Stake<", sup)

    def test_story_chart_numbers_the_events(self):
        sec = section(self.doc, "story")
        txt = SL.visible(sec).strip()
        self.assertTrue(txt.startswith("Why the shares fell Two shocks: dearer money and new competition."))
        self.assertEqual(len(re.findall(r'<path class="ln ', sec)), 3)
        self.assertEqual(len(re.findall(r'<path class="ln c0 d1"', sec)), 1)                       # QQQ is not a company here
        self.assertEqual(re.findall(r'class="bn">(\d)</text>', sec), ["1", "2"])
        for t in ("CoreWeave 56", "SpaceX (AI compute) 80", "QQQ 106", "12 Jun 2026: SpaceX starts trading press.example.com",
                  "2 sessions with stored closes known to be wrong are left out", "Debt became expensive ~15% yield on CoreWeave's bonds",
                  "What held up: Orders kept growing"):
            self.assertIn(t, txt)

    def test_risk_map_debates_and_chain(self):
        risk = section(self.doc, "risk")
        self.assertIn("<li><a href=\"/stock/crwv/\">CoreWeave</a>: bonds near 15%</li><li>Other big clouds: large cash flows</li>", risk)
        self.assertEqual(len(re.findall(r'<circle [^>]*class="dh"', risk)), 2)
        for t in ("Our judgement from the facts shown here", "Renewal risk →", "↑ Funding risk"):
            self.assertIn(t, html.unescape(risk))
        deb = SL.visible(section(self.doc, "debates"))
        for t in ("0.40 · leans bull", "Bull case: Rents recovered.", "Bear case: Five years at Nebius.", "Our read: It matters less now.",
                  "It is not a probability"):
            self.assertIn(t, deb)
        self.assertNotIn("javascript:", self.doc)
        ch = SL.visible(section(self.doc, "chain"))
        for t in ("What each step earns ($M per MW-year)", "$0.8M", "$20–25M", "−$0.1M n/a", "$12.2M $0", "GPU rent, 2026 deals: Stated on calls."):
            self.assertIn(t, ch)

    # ── tags, sources, unknowns ──
    def test_every_stated_figure_keeps_its_tag_and_source(self):
        doc = self.doc
        C = _ai()[0]
        for c in C["companies"]:
            for k, f in c["facts"].items():
                if f.get("v") is not None or (f.get("t") and f["t"] != "not disclosed"):
                    self.assertRegex(doc, rf'class="lsr-{f["tag"].lower()}"[^>]* href="{re.escape(f["src"])}"|href="{re.escape(f["src"])}"', f"{c['id']}.{k}")
            for r in c["risks"]:
                self.assertIn(f'</b><a class="lsr-{r["tag"].lower()}" href="{r["src"]}" rel="noopener">{r["tag"]}</a>', doc)
        for k in C["links"]:
            self.assertIn(f'href="{k["src"]}" rel="noopener">{k["tag"]}</a>', doc)
        self.assertIn('title="Reported: revenue backlog · 30-Sep-2026"', doc)

    def test_press_and_estimates_never_look_reported(self):
        lay = section(self.doc, "layers")
        for t in ('<i class="lsr-q">$63B</i><a class="lsr-p"', '<i class="lsr-q">$30.9B</i><a class="lsr-p"', '<i class="lsr-q">$710.4B</i><a class="lsr-e"',
                  '<i class="lsr-q">$25.5M</i><span class="lsr-e"', '<i class="lsr-q">~1,000</i><a class="lsr-p"'):
            self.assertIn(t, lay)
        for t in ('$132.5B<a class="lsr-r"', '$200B<a class="lsr-g"', "$13.3M</td>", "$11.1M</td>"):
            self.assertIn(t, lay)
        for tag in ("P", "E"):                                                                     # no bare tag after an upright value
            self.assertNotRegex(self.doc, rf'(?<!</i>)(?<!>)<(?:a|span) class="lsr-{tag.lower()}"[^>]*>{tag}</(?:a|span)>(?! (?:press|estimate):)(?=</td>)')

    def test_a_ratio_is_as_firm_as_its_weakest_input(self):
        lay = section(self.doc, "layers")
        self.assertRegex(lay, r"<td>2\.0×</td>")                                                   # reported ÷ a price: no tag needed
        self.assertRegex(lay, r'<td>3\.2×<span class="lsr-g"[^>]*>G</span></td>')                  # a guided run-rate
        self.assertRegex(lay, r'<td><i class="lsr-q">0\.04×</i><span class="lsr-p"[^>]*>P</span></td>')    # a press backlog

    def test_unknown_is_never_zero_or_blank(self):
        lay = SL.visible(section(self.doc, "layers"))
        iren = lay[lay.index("IREN What IREN does"):lay.index("CoreWeave CRWV")]                    # no "IREN IREN": its name is its ticker
        self.assertIn("What IREN does n/a not disclosed n/a n/a $12.8M $13.3M −3% not disclosed not disclosed −71.4%", iren)
        self.assertIn("What Crux AI does not disclosed not disclosed", lay)
        self.assertNotRegex(lay, r"\$0\b")
        self.assertEqual(section(self.doc, "layers").count("<td></td>"), 0)

    def test_who_depends_on_one_buyer(self):
        sec = SL.visible(section(self.doc, "depend"))
        self.assertLess(sec.index("Nscale"), sec.index("SpaceX"))                                  # largest share first
        for t in ("84% E", "34.5%", "two buyers at their maximums", "(43.8 + 44.6) ÷ 105.8"):
            self.assertIn(t, sec)
        self.assertIn("Most dependent on one buyer: Nscale 84% (our estimate) and SpaceX (AI compute) 34.5%.", self.txt)

    def test_market_bars_say_when_a_figure_has_no_tag(self):
        sec = section(self.doc, "market")
        self.assertEqual(self.bar(sec, "Alphabet"), ("$200B G", [("f", 100.0)]))                   # the company's own capex fact, same number
        right, bars = self.bar(sec, "CoreWeave")
        self.assertEqual((right, [c for c, _ in bars]), ("$38B", ["o"]))                           # no tag: hollow
        self.assertEqual([c for c, _ in self.bar(sec, "Synergy · 2031")[1]], ["o"])                # a forecast, whatever its tag
        for t in ("2025: more than $25B", "has no tag of its own in the data", "near $400B in 2031", "By job: No reliable split."):
            self.assertIn(t, SL.visible(sec))

    def test_dates_kills_and_deals(self):
        sec = SL.visible(section(self.doc, "dates"))
        for t in ("1 Nov 2026 An old event Passed", "8 Dec 2026 SpaceX share unlock Not confirmed", "26 Jan – 4 Feb 2027 Big cloud results Not confirmed",
                  "Jan 2027 Texas Legislature Confirmed"):
            self.assertIn(t, sec)
        self.assertIn("Next date: 8 Dec 2026, SpaceX share unlock (not confirmed).", self.txt)
        self.assertIn("Big clouds cut their spending plans 26 Jan–4 Feb", SL.visible(section(self.doc, "kills")))
        self.assertIn('<i class="lsr-q">$30.9B value</i><a class="lsr-p" href="https://press.example.com/z"', section(self.doc, "deals"))

    def test_each_company_entry_is_complete(self):
        i = self.doc.index('id="lsr-co-crwv"')
        txt = SL.visible(self.doc[i - 30:self.doc.index("</details>", i)])
        for t in ("CoreWeave CRWV · Listed neoclouds", "Competes with: SpaceX (AI compute) , Nscale , Alphabet", "over half of revenue: 30% + 24% of Q3 R",
                  "Is paid by: OpenAI ($22.4B R ); Alphabet (amount not disclosed)", "Pays: IREN ( $14B E )", "4 Mar 2027: Q4 results (projected)",
                  "Kill-switch: A major customer delays.", "Backlog: $132.5B R (revenue backlog · 30-Sep-2026)", "Used in EV ÷ run-rate: $20.5B G (midpoint)",
                  "CoreWeave: company page", "Landscape in the cockpit"):
            self.assertIn(t, txt)
        ns = SL.visible(self.doc[self.doc.index('id="lsr-co-nscale"') - 30:])
        for t in ("Signed total: $105.8B R", "Sites: 3 sites R", "Live power, MW: not disclosed"):
            self.assertIn(t, ns)

    # ── FAQ and structured data ──
    def test_faq_matches_the_page_and_the_data(self):
        faq = next(x for x in ld(self.doc) if x["@type"] == "FAQPage")["mainEntity"]
        self.assertTrue(6 <= len(faq) <= 10, len(faq))
        sec = section(self.doc, "faq")
        for q in faq:                                                                              # the same words on the page
            self.assertIn(f"<dt>{html.escape(q['name'])}</dt><dd>{html.escape(q['acceptedAnswer']['text'])}</dd>", sec)
        A = {q["name"]: q["acceptedAnswer"]["text"] for q in faq}
        C, R = _ai()
        who = A["Which companies are in the AI compute landscape?"]
        self.assertTrue(who.startswith("10 companies in 4 layers. Listed neoclouds: CoreWeave, SpaceX (AI compute) and IREN."))
        self.assertTrue(all(c["name"] in who for c in C["companies"]))
        self.assertIn("Listed neoclouds: Rent out GPU clusters. Paid: $20–25M per MW-year.", A["How does each layer of AI compute make money?"])
        money = A["Who signs most of the contract value in AI compute?"]
        self.assertTrue(money.startswith("OpenAI $322.4B (49%) and Anthropic $281.7B (43%): 91% of $660.4B in 7 contracts"))
        need = A["What do AI compute share prices need, against what the companies deliver?"]
        self.assertIn("In $M per MW-year, at the 27 Nov 2026 close: IREN needs $12.8M, delivers $13.3M, gap −3% (Undemanding); CoreWeave needs "
                      "$14.3M, delivers $11.1M, gap +28% (Fair); SpaceX (AI compute) needs $66.7M, delivers $25.5M (our estimate), gap +161% "
                      "(Demanding). The needs and gaps are our calculation, not forecasts or targets. The cost floor is $14.4M (our estimate).", need)
        self.assertEqual(A["Which AI compute companies depend most on one buyer?"],
                         "Nscale: 84% (our estimate), two buyers at their maximums. SpaceX (AI compute): 34.5%, 'Customer B' share of Q3 revenue. "
                         "Each company measures this differently.")
        self.assertIn("Debt became expensive (~15%, yield on CoreWeave's bonds)", A["Why have AI compute shares fallen?"])
        self.assertIn("Big clouds cut their spending plans (26 Jan–4 Feb)", A["What would change the picture for AI compute?"])
        nxt = A["Which AI compute dates come next?"]
        self.assertTrue(nxt.startswith("8 Dec 2026: SpaceX share unlock (not confirmed); 26 Jan – 4 Feb 2027: Big cloud results (not confirmed)"))
        self.assertNotIn("An old event", nxt)
        body = self.doc[:self.doc.index('id="lsr-faq"')]
        for fig in set(re.findall(r"[$+−]\d[\d,.]*\d?(?:[BMT%])", " ".join(A.values()))):          # no figure lives only in the FAQ
            self.assertIn(fig, SL.visible(body), fig)

    def test_structured_data(self):
        g = ld(self.doc)
        self.assertEqual([x["@type"] for x in g], ["BreadcrumbList", "Article", "DigitalDocument", "Dataset", "FAQPage"])
        art, doc, ds = g[1], g[2], g[3]
        self.assertEqual((art["datePublished"], art["dateModified"], art["url"]), ("2026-11-30", "2026-11-30", SITE + PAGE))
        self.assertEqual(len(art["about"]), 10)
        self.assertIn({"@type": "Corporation", "name": "CoreWeave", "tickerSymbol": "CRWV"}, art["about"])
        self.assertIn({"@type": "Organization", "name": "Nscale"}, art["about"])
        self.assertEqual(doc["url"], SITE + "/downloads/" + PDF)
        self.assertEqual(art["associatedMedia"]["contentUrl"], doc["url"])
        self.assertRegex(doc["dateModified"], r"^\d{4}-\d\d-\d\d$")
        self.assertTrue(50 <= len(ds["description"]) <= 5000)
        self.assertEqual(ds["distribution"][0]["contentUrl"], SITE + "/downloads/" + XLSX)
        self.assertIn("Backlog ÷ EV", ds["variableMeasured"])
        self.assertEqual(g[0]["itemListElement"][-1]["item"], SITE + PAGE)

    def test_wording(self):
        for pat in (r"price target", r"fair value", r"\bupside\b", r"consensus", r"undervalued|overvalued", r"top pick", r"#1\b", r"\bbest\b", r"yahoo",
                    r"/Users/"):
            self.assertIsNone(re.search(pat, self.txt, re.I), pat)
        self.assertIsNone(re.search(r"\b(?:buy|buys|sell|sells)\b", self.txt, re.I))                # this data has neither verb, so the page adds none
        self.assertIn("Not investment advice.", self.txt)

    def test_output_is_the_same_on_every_run(self):
        import subprocess
        code = ("import sys,hashlib;sys.path[:0]=[%r,%r];import test_seo_landscape as t;"
                "print(hashlib.md5(t.SL.pages(None,None,t.data(t._ai()),'/nonexistent')[t.PAGE].encode()).hexdigest())"
                % (os.path.join(ROOT, "pipeline"), os.path.join(ROOT, "tests")))
        got = {subprocess.run([sys.executable, "-c", code], env=dict(os.environ, PYTHONHASHSEED=s), capture_output=True, text=True,
                              check=True).stdout for s in ("1", "2", "3")}
        self.assertEqual(len(got), 1)                                                              # else every build rewrites the page and pings IndexNow


class NumbersTest(unittest.TestCase):
    def test_gap_rounds_once_like_the_app(self):
        for g, want in ((1.61496, "+161%"), (0.28441, "+28%"), (-0.03448, "−3%"), (0.68834, "+69%"), (0.004, "0%"), (-0.004, "0%"), (0, "0%"),
                        (0.125, "+13%"), (-0.125, "−13%"), (0.355, "+36%"), (None, ""), (float("nan"), ""), ("1", "")):
            self.assertEqual(SL.gap_txt(g), want, g)                                               # 12.5 → 13 (toFixed); Python's round gives 12

    def test_money_and_ratios(self):
        for v, want in ((1263.27, "$1.26T"), (3660, "$3.66T"), (1000, "$1T"), (999.96, "$1T"), (132.5, "$132.5B"), (64.95, "$65.0B"), (300, "$300B"),
                        (5.84, "$5.84B"), (9.7, "$9.7B"), (0.704, "$704M"), (0.87, "$870M"), (0.9996, "$1.0B"), (0.0004, "$0.4M"), (0, "$0"),
                        (-0.059, "−$59M"), (None, "")):
            self.assertEqual(SL.usd_b(v), want, v)
        for v, want in ((3660.0, "$3.66T"), (8.67, "$8.7B"), (0.856, "$856.0M"), (None, "")):          # market values, as on Markets
            self.assertEqual(SL.cap(v), want, v)
        for v, want in ((14.26, "$14.3M"), (40.0, "$40M"), (-0.1, "−$0.1M"), (0, "$0"), (0.77, "$0.8M")):
            self.assertEqual(SL.usd_m(v), want, v)
        self.assertEqual((SL.times(0.036), SL.times(3.168), SL.times(17.633)), ("0.04×", "3.2×", "17.6×"))
        self.assertEqual((SL.pct(34.5), SL.pct(84), SL.pct(0), SL.pct(78.6, 0)), ("34.5%", "84%", "0%", "79%"))
        self.assertEqual((SL.show("mw", 1120), SL.show("int", 1234567), SL.show("date", "2027-01-05"), SL.show("pct", 48)),
                         ("1,120 MW", "1,234,567", "5 Jan 2027", "48%"))
        for f, v, k, want in (("pct", -68.07, "off_high", "−68.1%"), ("pct", 129.56, "rev_g", "+129.6%"), ("pct", 1087.8, "rev_g", ">999%"),
                              ("pct", -1200, "rev_g", "<−999%"), ("x", 0.954, "fwd_pe", "1.0×"), ("usd_b", 8.67, "mcap", "$8.7B"), ("usd_b", 8.67, "ev", "$8.67B")):
            self.assertEqual(SL.show(f, v, k), want, (f, v, k))                                    # live columns print as on Markets
        for u, v, want in (("$M per MW-year", 14.26, "$14.3M"), ("$B a year", 9, "$9B"), ("$ per GB", 3.5, "$3.50"), ("$ per GB", 250.4, "$250"), ("$ per GB", 40, "$40"),
                           ("$T", 1.2, "$1.2T"), ("$K per unit", 35, "$35K"), ("% of sales", 12.5, "12.5%"), ("x", 2.5, "2.5×"), ("GW", 1234.5, "1,234.5"), (None, 7, "7")):
            self.assertEqual(SL.unit_fmt(u)(v), want, (u, v))
        self.assertEqual((SL.in_unit(20.5, "$B"), SL.in_unit(84, "%"), SL.in_unit(1120, "MW"), SL.in_unit(3, ""), SL.in_unit(None, "MW")),
                         ("$20.5B", "84%", "1,120 MW", "3", ""))
        self.assertEqual(SL.show("usd_b", "700 gross"), "700 gross")                               # words in a number column pass through

    def test_dates(self):
        for a, b, want in (("2026-12-08", "", "8 Dec 2026"), ("2027-01", "", "Jan 2027"), ("2028", "", "2028"), ("2027-01-26", "2027-02-04", "26 Jan – 4 Feb 2027"),
                           ("2027-03-14", "2027-03-18", "14–18 Mar 2027"), ("2026-12-30", "2027-01-02", "30 Dec 2026 – 2 Jan 2027"), ("2027-01", "2027-03", "Jan 2027 – Mar 2027"), ("soon", "", "soon"),
                           ("2027-13", "", "2027-13"), ("2027-02-30", "", "2027-02-30"), (None, None, "")):
            self.assertEqual(SL.day(a, b), want, (a, b))

    def test_text_and_links_are_cleaned(self):
        for x in (None, True, float("nan"), float("inf"), "None", "nan", "undefined", " null ", [], {}, ["x"]):
            self.assertEqual(SL.T(x), "", x)
        self.assertEqual((SL.T(" a\n\tb\x00 "), SL.T(5), SL.T(2.5)), ("a b", "5", "2.5"))
        for bad in ("javascript:alert(1)", "data:text/html,x", "//evil.example", "/stock/x/", "ftp://a.example/x", "https://a.example/\"onclick=1", "https://a b", "",
                    "https://finance.yahoo.com/quote/X", "http://YAHOO.com/x", None, 5, ["https://a.example"]):
            self.assertEqual(SL.url(bad), "", bad)
        for ok in ("https://a.example/x?b=1&c=2", "http://a.example", "https://a.example/yahoo-story"):
            self.assertEqual(SL.url(ok), ok)
        self.assertEqual(SL.chip("R", "https://a.example/x?b=1&c=2"), '<a class="lsr-r" href="https://a.example/x?b=1&amp;c=2" rel="noopener">R</a>')
        self.assertEqual((SL.chip("X", ""), SL.chip("", "javascript:1")), ("", ""))


class DownloadsTest(_Base):
    def test_filled_items_show_everywhere(self):
        doc = self.build()[PAGE]
        self.assertEqual(doc.count(f'href="/downloads/{PDF}"'), 2)                                 # under the title and in the downloads section
        self.assertEqual(doc.count(f'href="/downloads/{XLSX}"'), 2)
        self.assertIn("Report (PDF, 15 pages, ", doc)                                              # read from the file, not from the core's 3 pages
        self.assertIn("Workbook (Excel, 39 KB)", doc)
        self.clean({PAGE: doc})

    def test_no_items_means_no_links_and_no_document_data(self):
        C, R = _ai()
        C["report"]["items"] = []
        P = self.build((C, R))
        doc = P[PAGE]
        self.assertNotIn("/downloads/", doc)
        self.assertNotIn("lsr-downloads", doc)
        g = ld(doc)
        self.assertEqual([x["@type"] for x in g], ["BreadcrumbList", "Article", "Dataset", "FAQPage"])
        self.assertNotIn("associatedMedia", g[1])
        self.assertNotIn("distribution", g[2])
        self.clean(P, self.empty)
        d = data((C, R))
        with mock.patch.object(SL, "DL_DIR", self.empty):
            self.assertNotIn("/downloads/", SL.reports_html("", d) + SL.llms_entry(d, lambda p: True))

    def test_listed_files_that_are_gone_are_left_out(self):
        P = self.build(dl=self.empty)
        self.assertNotIn("/downloads/", P[PAGE])
        self.assertNotIn("DigitalDocument", P[PAGE])
        self.clean(P, self.empty)
        one = downloads(Path(self.tmp.name) / "pdf-only", xlsx=False)
        P = self.build(dl=one)
        self.assertIn(PDF, P[PAGE])
        self.assertNotIn(XLSX, P[PAGE])
        self.assertNotIn("distribution", next(x for x in ld(P[PAGE]) if x["@type"] == "Dataset"))
        self.clean(P, one)

    def test_unsafe_or_empty_files_are_ignored(self):
        d = downloads(Path(self.tmp.name) / "odd", xlsx=False)
        (d / "empty.xlsx").write_bytes(b"")
        (d / "run.exe").write_bytes(b"x")
        (Path(self.tmp.name) / "secret.pdf").write_bytes(b"x")
        items = [{"href": h} for h in ("downloads/../secret.pdf", "https://evil.example/a.pdf", "/downloads/" + PDF, "downloads/run.exe", "downloads/empty.xlsx",
                                       "downloads/" + PDF, "downloads/" + PDF, None, 5)]
        self.assertEqual([it["file"] for it in SL.items_of({"report": {"items": items}}, d)], [PDF])
        for core in ({}, {"report": None}, {"report": {"items": "x"}}, None):
            self.assertEqual(SL.items_of(core, d), [])

    def test_sitemap_lastmod_and_indexnow_once(self):
        import seo_pages
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / "site"
            downloads(out / "downloads")
            (out / "downloads" / "neocloud-sector-overview-2026-10.pdf").write_bytes(b"old edition")     # not in the core: not listed
            os.utime(out / "downloads" / PDF, (1795000000, 1795000000))
            changed, state, d = Path(t) / "changed.txt", Path(t) / "seo" / "files.json", data(_ai())
            with mock.patch.object(SL, "DL_STATE", state), mock.patch.object(seo_pages, "CHANGED", changed):
                files = SL.sitemap_files(out, True, d)
                self.assertEqual([p for p, _ in files], ["/downloads/" + PDF, "/downloads/" + XLSX])
                self.assertEqual(dict(files)["/downloads/" + PDF], "2026-11-18")
                self.assertEqual(changed.read_text().splitlines(), [SITE + "/downloads/" + PDF, SITE + "/downloads/" + XLSX])
                SL.sitemap_files(out, True, d)                                                     # unchanged: not queued again
                self.assertEqual(len(changed.read_text().splitlines()), 2)
                (out / "downloads" / XLSX).write_bytes(b"PK new edition")
                SL.sitemap_files(out, True, d)
                self.assertEqual(changed.read_text().splitlines()[2:], [SITE + "/downloads/" + XLSX])
            with mock.patch.object(SL, "DL_STATE", Path(t) / "never.json"):
                SL.sitemap_files(out, None, d)                                                     # not web_public: queues nothing
                self.assertFalse((Path(t) / "never.json").exists())
            self.assertEqual(SL.sitemap_files(Path(t) / "no-such-site", True, d), [])
            self.assertEqual(SL.sitemap_files(out, True, {"by": {}, "sectors": []}), [])


class HostileTest(_Base):
    """Every string a ledger can hold is replaced by markup, and every link by one that must not survive."""
    KEEP = {"id", "layer", "kind", "k", "f", "from", "to", "tag", "dir", "schema", "page", "as_of", "prices_as_of", "d", "date", "start", "num", "den", "href",
            "file", "sym", "alias", "rivals", "ids", "lines", "skip", "paths", "word"}

    def poison(self, x, key=""):
        if isinstance(x, dict):
            return {k: self.poison(v, k) if k not in self.KEEP or (k in ("k", "num") and "lab" not in x and "den" not in x) else v for k, v in x.items()}
        if isinstance(x, list):
            return [self.poison(v, key) for v in x]
        if isinstance(x, str) and key in ("src", "u"):
            return "javascript:alert(3)"
        return HOSTILE if isinstance(x, str) and x else x

    def test_hostile_text_is_escaped_everywhere(self):
        C, R = self.poison(_ai()[0]), self.poison(_ai()[1])
        for c in C["companies"]:
            c["id"] = c["id"]
        P = self.build((C, R))
        doc = P[PAGE]
        self.assertGreater(doc.count("&lt;img src=x onerror=&quot;"), 100)
        p = _Links(doc)
        self.assertEqual(p.handlers, [])
        self.assertNotIn("img", p.tags)
        self.assertEqual({t for t in p.tags if t.startswith("script")}, {"script:ld"})
        self.assertNotIn("javascript:", doc)
        for h in p.hrefs:
            self.assertRegex(h, r"^(?:https://|/(?!/)|#lsr-)", h)
        probs = [x for x in SL.check(P, dl_dir=self.dl)]
        self.assertEqual(probs, [])

    def test_json_ld_cannot_break_out_of_its_script(self):
        C, R = _ai()
        C["companies"][0]["name"] = HOSTILE
        doc = self.build((C, R))[PAGE]
        raw = re.search(r'<script type="application/ld\+json">(.*?)</script>', doc, re.S).group(1)
        self.assertNotIn("<", raw)
        self.assertIn(HOSTILE, [x["name"] for x in json.loads(raw)["@graph"][1]["about"]])         # and it is still the same name
        self.assertEqual(doc.count("<main"), 1)

    def test_hostile_blocks_for_stock_pages_hub_and_llms(self):
        C, R = self.poison(_ai()[0]), self.poison(_ai()[1])
        d = data((C, R))
        _, card = SL.company_bits({"sym": "CRWV", "short": HOSTILE}, None, None, d)
        out = card + SL.reports_html("", d)
        self.assertEqual((_Links(out).handlers, "img" in _Links(out).tags, "javascript:" in out), ([], False, False))
        self.assertEqual(SL.llms_entry(d, lambda p: True).count("\n- ["), 0)                       # one entry, no injected list items

    def test_wrong_types_never_break_the_build(self):
        for junk in (None, float("nan"), float("inf"), "None", "undefined", True, [], {}, 0, -5, ["x"], {"a": 1}):
            C, R = _ai()
            for block in (C, R):
                for k in list(block):
                    if k in ("id", "companies", "layers", "report"):
                        continue
                    b2 = dict(block, **{k: junk})
                    P = self.build((b2, R) if block is C else (C, b2))
                    self.assertEqual([x for x in SL.check(P, dl_dir=self.dl)], [], f"{k}={junk!r}")


class MissingTest(_Base):
    def test_each_block_can_be_missing(self):
        for k in [k for k in _ai()[0] if k not in ("id", "companies", "report")]:
            C, R = _ai()
            C.pop(k)
            self.clean(self.build((C, R)))
        for k in [k for k in _ai()[1]]:
            C, R = _ai()
            R.pop(k)
            self.clean(self.build((C, R)))
        for k in ("companies", "facts", "live", "cells", "read", "risks", "watch", "rivals", "size", "role", "alias", "note", "kill", "value"):
            C, R = _ai()
            for c in C["companies"]:
                c.pop(k, None)
            self.clean(self.build((C, R)))

    def test_a_core_without_its_report_file_still_has_a_page(self):
        P = self.build((_ai()[0], {}))
        doc = P[PAGE]
        for sid in ("map", "layers", "money", "depend", "needs", "risk", "companies", "faq"):
            self.assertIn(f'<h2 id="lsr-{sid}">', doc)
        for sid in ("market", "story", "debates", "dates", "kills", "deals", "chain"):
            self.assertNotIn(f"lsr-{sid}", doc.split("</style>")[1])                               # no heading and no dead nav link
        self.clean(P)

    def test_every_number_missing(self):
        def wipe(x, key=""):
            if isinstance(x, dict):
                return {k: wipe(v, k) for k, v in x.items()}
            if isinstance(x, list):
                return [wipe(v, key) for v in x]
            return None if isinstance(x, (int, float)) and not isinstance(x, bool) else x
        P = self.build((wipe(_ai()[0]), wipe(_ai()[1])))
        self.clean(P)
        txt = SL.visible(P[PAGE])
        self.assertIsNone(re.search(r"\b(?:None|nan|NaN|undefined|null|inf)\b", txt))
        self.assertIn("size not known", txt)
        self.assertNotRegex(txt, r"\$0\b")

    def test_words_left_by_a_broken_export_do_not_print(self):
        C, R = _ai()
        C["companies"][0].update(role="None", note="nan", kill="undefined")
        C["companies"][0]["facts"]["backlog"].update(v=float("nan"), basis="None")
        C["companies"][0]["risks"][0]["num"] = None
        C["links"][0]["term"] = "undefined"
        self.clean(self.build((C, R)))

    def test_no_page_without_a_usable_address_or_data(self):
        for page in (None, "", "/stock/crwv/", "/research/", "/research/../x/", "research/x/", "/research/X Y/", "https://evil.example/", "/research/ai-compute-economics/"):
            C, R = _ai()
            C["report"]["page"] = page
            self.assertEqual(self.build((C, R)), {}, page)
        self.assertEqual(SL.pages(None, None, {"by": {}, "sectors": []}), {})
        C, R = _cocoa()
        C["report"]["page"] = PAGE                                                                 # two sectors, one address: the first keeps it
        P = self.build(_ai(), (C, R))
        self.assertEqual(list(P), [PAGE])
        self.assertIn("Neoclouds and the AI compute chain", P[PAGE])

    def test_load_reads_the_index_and_survives_bad_files(self):
        with tempfile.TemporaryDirectory() as t:
            web = Path(t)
            self.assertEqual(SL.load(web), {"by": {}, "sectors": []})
            (web / "landscape").mkdir()
            C, R = _ai()
            C["report"].pop("page")
            (web / "landscape" / "ai-compute.json").write_text(json.dumps(C))
            (web / "landscape" / "ai-compute.report.json").write_text("{broken")
            (web / "landscape" / "bad.json").write_text("[]")
            idx = {"sectors": [{"id": "../secret"}, {"id": "bad"}, {"id": "gone"}, "x", {"id": "ai-compute", "page": PAGE}], "by": {"CRWV": [["ai-compute", "CRWV"]]}}
            (web / "landscapes.json").write_text(json.dumps(idx))
            SL._CACHE.clear()
            try:
                d = SL.load(web)
            finally:
                SL._CACHE.clear()
            self.assertEqual([c["id"] for c, _ in d["sectors"]], ["ai-compute"])
            self.assertEqual(d["sectors"][0][1], {})
            self.assertEqual(list(SL.pages(None, None, d, self.dl)), [PAGE])                       # the index's address stands in


class SecondSectorTest(_Base):
    """Cocoa: other words, units, symbols and layers. Nothing about AI may leak into it, and nothing may be missing from it."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        import seo_compute
        with mock.patch.object(seo_compute, "compute", lambda path=None: {}):
            cls.alone = SL.pages(None, None, data(_cocoa()), cls.dl)
        cls.both = SL.pages(None, None, data(_ai(), _cocoa()), cls.dl)
        cls.doc = cls.alone[COCOA_PAGE]
        cls.txt = SL.visible(cls.doc)

    def test_checks_pass(self):
        self.clean(self.alone)
        self.clean(self.both)

    def test_nothing_is_ai_specific(self):
        for w in ("neocloud", "gpu", "megawatt", "mw", "tenant", "landlord", "hyperscaler", "data cent", "cloud", "compute", "ai", "openai", "anthropic",
                  "nvidia", "coreweave", "spacex", "chips?"):
            self.assertIsNone(re.search(rf"\b{w}(?:re|er)?s?\b", self.txt, re.I), w)
            self.assertIsNone(re.search(rf"\b{w}s?\b", json.dumps(ld(self.doc)), re.I), w)
        src = _read("pipeline", "seo_landscape.py").split('"""', 2)[2]                             # and no id, layer or unit is written into the code
        for w in ("neocloud", "CRWV", "CoreWeave", "OpenAI", "Anthropic", "SpaceX", "SPCX", "landlord", "hyper\"", "GPU", "per MW", "ai-compute\""):
            self.assertNotIn(w, src, w)

    def test_its_own_words_units_and_formats(self):
        for t in ("The cocoa trade: who pays whom, and where the risk sits", "3 companies in 2 layers", "Turn beans into butter", "A fee per tonne",
                  "1,234,567", "May 2019", "Sales each price needs", "Needs against sells ($B a year)", "+13% Fair", "$9B", "$8B",
                  "Sorted by Beans, thousand tonnes, largest first.", "Olam $1.5B (100%) is the largest payer", "Why the shares rose",
                  "What lifted them", "Why have Cocoa shares risen?", "Beans cost more (+40%, since January)"):
            self.assertIn(t, self.txt)
        self.assertNotIn("+12%", self.txt)                                                         # 12.5% rounds as the app rounds it
        self.assertIn('<meta name="app-route" content="#company=BARN.SW&amp;sec=market&amp;board=sectors&amp;lsid=cocoa">', self.doc)
        self.assertIn('<a href="/stock/barn-sw/">Barry</a>', self.doc)
        for sid in ("market", "debates", "risk", "dates", "deals", "downloads", "depend"):
            self.assertNotIn(f"lsr-{sid}\"", self.doc.split("</style>")[1], sid)

    def test_the_story_is_named_by_what_happened(self):
        for off, last, want, ask in ((-54, 80, "Why the shares fell", "shares fallen?"), (-4, 131, "Why the shares rose", "shares risen?"),
                                     (-4, 97, "What moved the shares", "What has moved Cocoa shares?"), (None, None, "What moved the shares", "What has moved")):
            C, R = _cocoa()
            C["companies"][0]["live"]["off_high"] = off
            R["story"]["paths"]["BARN.SW"][1][1] = last
            txt = SL.visible(self.build((C, R))[COCOA_PAGE])
            self.assertIn(want, txt)
            self.assertIn(ask, txt)

    def test_chain_steps_in_two_units_get_two_pictures(self):
        C, R = _ai()
        R["chain"].append({"k": "Shipping", "lo": 3, "hi": None, "unit": "$ per tonne"})
        sec = section(self.build((C, R))[PAGE], "chain")
        self.assertEqual(sec.count("What each step earns ("), 2)
        self.assertIn("cost floor $14.4M E", sec.split("($ per tonne)")[0])                        # the floor is drawn only where its unit fits
        self.assertNotIn("cost floor", sec.split("($ per tonne)")[1].split("</figure>")[0])
        self.assertIn('text-anchor="end">$3</text>', sec)

    def test_the_two_reports_link_to_each_other(self):
        self.assertIn(f'<a href="{COCOA_PAGE}">The cocoa trade</a>', self.both[PAGE])
        self.assertIn(f'<a href="{PAGE}">Neoclouds and the AI compute chain</a>', self.both[COCOA_PAGE])

    def test_a_company_in_two_sectors_gets_both_in_one_block(self):
        btn, card = SL.company_bits({"sym": "GOOGL", "short": "Alphabet"}, None, None, data(_ai(), _cocoa()))
        self.assertEqual(card.count("<section"), 1)
        self.assertEqual(card.count("<h3>AI compute</h3>") + card.count("<h3>Cocoa</h3>"), 2)
        self.assertIn("Where Alphabet fits</h2>", card)
        self.assertTrue(f'href="{PAGE}"' in card and f'href="{COCOA_PAGE}"' in card)
        self.assertIn("One buyer: <b>60%</b> <span class=\"note\">(company guidance", card)
        self.assertEqual(btn.count("<a "), 1)

    def test_hub_and_llms_list_both(self):
        d = data(_ai(), _cocoa())
        with mock.patch.object(SL, "DL_DIR", self.dl):
            hub, llms = SL.reports_html("", d), SL.llms_entry(d, lambda p: True)
        self.assertEqual(hub.count("<li>"), 2)
        self.assertEqual(llms.count("- ["), 2)
        self.assertEqual(hub.count("/downloads/"), 2)                                              # only the first sector has files


class StockBlockTest(_Base):
    def bits(self, sym, pages=None, D=None, d=None, **kw):
        return SL.company_bits(dict({"sym": sym, "short": sym}, **kw), D, pages, d or data(_ai()))

    def test_block_content(self):
        btn, card = self.bits("CRWV", {"CRWV", "SPCX"}, short="CoreWeave")
        self.assertEqual(btn, '<a class="btn" href="/#company=CRWV&amp;sec=landscape">Landscape</a>')
        txt = SL.visible(card)
        for t in ("Where CoreWeave fits: AI compute", "Listed neoclouds What CoreWeave does.", "How this layer makes money: Rent out GPU clusters. Paid: "
                  "$20–25M per MW-year.", "Biggest risk: Two unnamed customers are over half of revenue: 30% + 24% of Q3 (reported · sec.gov )",
                  "Neocloud sector overview: all 10 companies", "Landscape in the cockpit"):
            self.assertIn(t, txt)
        self.assertIn('<li><a href="/stock/spcx/">SpaceX (AI compute)</a></li>', card)
        self.assertIn(f'<li><a href="{PAGE}#lsr-co-nscale">Nscale</a></li>', card)                 # private: its entry on the report page
        self.assertIn(f'<li><a href="{PAGE}#lsr-co-googl">Alphabet</a></li>', card)                # listed, but without a page
        self.assertIn(f'<a class="btn pri" href="{PAGE}">', card)
        self.assertIn('id="lsr-fit"', card)
        self.assertLess(len(card), 2500)                                                           # compact
        self.assertNotIn('class="lsr-', card.replace('class="lsr-src"', ""))                       # only classes the stock pages already style

    def test_tags_are_spelled_out(self):
        C, R = _ai()
        for tag, word in (("P", "(press · "), ("E", "(our estimate · "), ("G", "(company guidance · "), ("R", "(reported · ")):
            C["companies"][0]["risks"][0]["tag"] = tag
            self.assertIn(word, self.bits("CRWV", d=data((C, R)))[1])

    def test_aliases_and_duplicate_lines(self):
        for sym in ("GOOGL", "GOOG"):
            btn, card = self.bits(sym)
            self.assertIn("Big clouds", card)
            self.assertIn(f"#company={sym}&amp;sec=landscape", btn)                                # both are in the index, so both open the tab
        D = mock.Mock(by={}, kept_of={"CRWV": "CRWV.F"})                                           # the page belongs to the kept line of a covered duplicate
        btn, card = self.bits("CRWV.F", None, D)
        self.assertIn("Listed neoclouds", card)
        self.assertIn("#company=CRWV&amp;sec=landscape", btn)

    def test_falls_back_to_the_layer_risk(self):
        card = self.bits("ANT")[1]
        self.assertIn("<b>Main risk for this layer:</b> Commitments far above revenue.", card)
        self.assertNotIn("Biggest risk", card)
        self.assertNotIn("Competes with", card)

    def test_companies_outside_every_landscape_get_nothing(self):
        for S in ({"sym": "AAPL"}, {"sym": None}, {}, None):
            self.assertEqual(SL.company_bits(S, None, None, data(_ai())), ("", ""))
        self.assertEqual(SL.company_bits({"sym": "CRWV"}, None, None, {"by": {}, "sectors": []}), ("", ""))
        stale = data(_ai())
        stale["by"]["OLD"] = [["ai-compute", "gone"], ["no-sector", "x"], "junk", ["a"]]           # an index ahead of its core
        self.assertEqual(SL.company_bits({"sym": "OLD"}, None, None, stale), ("", ""))


class OnlyRealPagesTest(_Base):
    """A block, hub entry or llms entry is written only for a sector whose page exists."""

    def everything(self, d):
        with mock.patch.object(SL, "DL_DIR", self.dl):
            return SL.company_bits({"sym": "CRWV", "short": "CoreWeave"}, None, None, d)[1] + SL.reports_html("", d) + SL.llms_entry(d, lambda p: True)

    def test_no_links_to_a_sector_without_a_usable_address(self):
        for page in (None, "/research/../x/", "/research/ai-compute-economics/"):
            C, R = _ai()
            C["report"]["page"] = page
            self.assertEqual(self.everything(data((C, R))), "", page)

    def test_no_links_to_a_sector_whose_page_does_not_build(self):
        real = SL.map_html

        def boom(S):
            if S.id == "ai-compute":
                raise RuntimeError("bad data")
            return real(S)
        d = data(_ai(), _cocoa())
        with mock.patch.object(SL, "map_html", boom):
            P = SL.pages(None, None, d, self.dl)                                                   # the other sector still gets its page
            self.assertEqual(list(P), [COCOA_PAGE])
            self.assertNotIn(PAGE, P[COCOA_PAGE] + self.everything(d) + SL.company_bits({"sym": "GOOGL"}, None, None, d)[1])
            self.assertIn(COCOA_PAGE, SL.reports_html("", d))

    def test_a_missing_core_warns_once_not_once_per_company_page(self):
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "landscapes.json").write_text(json.dumps({"sectors": [{"id": "gone"}], "by": {"CRWV": [["gone", "CRWV"]]}}))
            SL._CACHE.clear()
            buf = io.StringIO()
            try:
                with mock.patch.object(SL, "WEB", Path(t)), contextlib.redirect_stdout(buf):
                    for _ in range(5):
                        self.assertEqual(SL.company_bits({"sym": "CRWV"}), ("", ""))
            finally:
                SL._CACHE.clear()
            self.assertEqual(buf.getvalue().count("WARN"), 1)


class ChecksTest(_Base):
    def probs(self, old, new):
        doc = self.build()[PAGE]
        self.assertIn(old, doc)
        return " | ".join(SL.check({PAGE: doc.replace(old, new, 1)}, dl_dir=self.dl))

    def test_check_catches_what_matters(self):
        mark = '<ul class="facts"'
        for bad, want in (("<p>A strong buy</p>", "banned wording"), ("<p>our price target is</p>", "banned wording"), ("<p>time to buy the shares</p>", "banned wording"),
                          ("<p>None</p>", "'None' in the text"), ("<p>nan</p>", "'nan' in the text"), ("<p>undefined</p>", "'undefined' in the text"),
                          ('<a href="javascript:alert(1)">x</a>', "bad or broken link"), ('<a href="//evil.example/">x</a>', "bad or broken link"),
                          ('<a href="#lsr-nowhere">x</a>', "bad or broken link"), ('<a href="/research/nope/">x</a>', "bad or broken link"),
                          ('<a href="/downloads/gone.pdf">x</a>', "bad or broken link"), ('<a href="https://finance.yahoo.com/q">x</a>', "bad or broken link"),
                          ('<p id="lsr-map">x</p>', "duplicate ids"), ('<p id="home">x</p>', "unprefixed ids"), ("<script>1</script>", "script or an event handler"),
                          ('<p onclick="x()">x</p>', "script or an event handler"), ("<p>", "unbalanced")):
            self.assertIn(want, self.probs(mark, bad + mark), bad)
        self.assertIn("FAQ text is not on the page", self.probs("<dt>Who signs most", "<dt>Who pays most"))
        self.assertEqual(self.probs(mark, "<p>It has promised to buy chips and can sell up to 35M shares. No price targets.</p>" + mark), "")   # plain verbs

    def test_links_to_stock_pages_must_exist_when_the_set_is_known(self):
        P = self.build()
        self.assertEqual(SL.check(P, {f"/stock/{s}/" for s in ("crwv", "spcx", "iren", "googl", "wyfi", "ant")}, self.dl), [])
        self.assertTrue(any("/stock/ant/" in x for x in SL.check(P, {"/stock/crwv/"}, self.dl)))


class HooksTest(_Base):
    def test_hooks_are_in_place_once(self):
        sp = _read("pipeline", "seo_pages.py")
        for t in ('("seo_landscape", lambda m: m.pages(D, pages))', "ls_btn, ls_card = landscape_bits(D, S, pages)", "seo_landscape.company_bits(S, D, pages)",
                  "seo_landscape.sitemap_files(out)", "+ ai_btn + ls_btn", "body.append(ls_card)", 'for mod in ("seo_compute", "seo_landscape"):', "{llms_reports()}"):
            self.assertEqual(sp.count(t), 1, t)
        self.assertEqual(_read("pipeline", "seo_extra.py").count("seo_landscape.reports_html(block)"), 1)

    def test_hub_block_joins_the_existing_list(self):
        import seo_compute
        import seo_extra
        base = '<h2 id="reports">Reports</h2><ul class="facts"><li>first</li></ul>'
        with mock.patch.object(SL, "load", lambda web=None: data(_ai())), mock.patch.object(SL, "DL_DIR", self.dl), \
                mock.patch.object(seo_compute, "reports_html", lambda C=None: base):
            out = seo_extra.reports_html()
            self.assertEqual((out.count('id="reports"'), out.count("<ul"), out.count("<li>")), (1, 1, 2))
            self.assertIn(f'<a href="{PAGE}"><b>Neocloud sector overview: Neoclouds and the AI compute chain</b></a>', out)
            self.assertIn(f'href="/downloads/{PDF}"', out)
            self.assertIn("30 Nov 2026", out)
        with mock.patch.object(SL, "load", lambda web=None: data(_ai())), mock.patch.object(seo_compute, "reports_html", lambda C=None: ""):
            self.assertTrue(seo_extra.reports_html().startswith('<h2 id="reports">Reports</h2><ul class="facts"><li>'))
        with mock.patch.object(SL, "load", lambda web=None: {"by": {}, "sectors": []}), mock.patch.object(seo_compute, "reports_html", lambda C=None: base):
            self.assertEqual(seo_extra.reports_html(), base)
        with mock.patch.object(SL, "reports_html", side_effect=RuntimeError), mock.patch.object(seo_compute, "reports_html", lambda C=None: base):
            self.assertEqual(seo_extra.reports_html(), base)                                       # never fatal

    def test_stock_page_hook_is_never_fatal(self):
        import seo_pages as SP
        with mock.patch.object(SL, "load", lambda web=None: data(_ai())):
            self.assertIn("Where CoreWeave fits", SP.landscape_bits(None, {"sym": "CRWV", "short": "CoreWeave"}, {"CRWV"})[1])
            self.assertEqual(SP.landscape_bits(None, {"sym": "AAPL"}, set()), ("", ""))
        with mock.patch.object(SL, "company_bits", side_effect=RuntimeError):
            self.assertEqual(SP.landscape_bits(None, {"sym": "CRWV"}, set()), ("", ""))

    def test_llms_waits_for_the_page_and_lists_its_files(self):
        import seo_pages as SP
        d = data(_ai())
        with tempfile.TemporaryDirectory() as t, mock.patch.object(SP, "SEO_DIR", Path(t)), mock.patch.object(SL, "DL_DIR", self.dl):
            self.assertEqual(SL.llms_entry(d), "")                                                 # not built yet: no dead link in llms.txt
            (Path(t) / PAGE.strip("/")).mkdir(parents=True)
            (Path(t) / PAGE.strip("/") / "index.html").write_text("x")
            e = SL.llms_entry(d)
        self.assertTrue(e.startswith(f"- [Neocloud sector overview]({SITE}{PAGE}): ") and e.endswith("\n"))
        self.assertIn(f"PDF: {SITE}/downloads/{PDF} · Excel: {SITE}/downloads/{XLSX}", e)
        self.assertTrue(all(len(x) <= 120 or "/downloads/" in x for x in e.splitlines()))
        self.assertTrue(all(x.startswith("  ") for x in e.splitlines()[1:]))

    def _stub(self, SP, t, **extra):
        """seo_pages pointed at a scratch folder, with every other page family empty."""
        import seo_compute
        import seo_extra
        import seo_macro
        import seo_usecases
        co_ = {s: {"sym": s, "slug": s.lower(), "dup": s == "GOOG", "short": s, "bl": None} for s in ("CRWV", "IREN", "GOOGL", "GOOG", "SPCX")}
        D = mock.Mock(by=co_, kept_of={"GOOG": "GOOGL"}, as_of="2026-11-27", rows=[])
        chosen = [co_[s] for s in ("CRWV", "IREN", "GOOGL")]
        t = Path(t)
        ps = [mock.patch.object(SP, k, v) for k, v in {
            "SEO_DIR": t / "site", "STATE": t / "state", "MANIFEST": t / "state" / "manifest.json", "CHANGED": t / "state" / "changed.txt", "Data": lambda: D,
            "page_set": lambda D, extra_budget=0: (chosen, chosen), "pick_peers": lambda D, S: None, "market_pages": lambda D, p: {},
            "company_page": lambda D, S, P, pages, m: f"<html>{S['sym']}{SP.landscape_bits(D, S, pages)[1]}</html>", **extra}.items()]
        ps += [mock.patch.object(seo_extra, "pages", lambda p=None: {}), mock.patch.object(seo_usecases, "pages", lambda D, p: {}),
               mock.patch.object(seo_macro, "pages", lambda p: {}), mock.patch.object(seo_compute, "pages", lambda D, p: {}),
               mock.patch.object(seo_extra, "research_pages", lambda p=None: {"/research/": "<html>hub</html>", "/research/model/": "<html>model</html>"}),
               mock.patch.object(SL, "load", lambda web=None: data(_ai())), mock.patch.object(SL, "DL_DIR", self.dl)]
        for p in ps:
            p.start()
            self.addCleanup(p.stop)
        (t / "state").mkdir(exist_ok=True)
        return t

    @staticmethod
    def files(root):
        return sorted("/" + str(p.relative_to(root)) for p in root.rglob("*") if p.is_file())

    def test_weekly_build_writes_one_page_and_the_sweep_never_deletes_it(self):
        import seo_pages as SP
        with tempfile.TemporaryDirectory() as t:
            t = self._stub(SP, t)
            changed = SP.build(out_dir=t / "site")
            page = t / "site" / PAGE.strip("/") / "index.html"
            self.assertEqual([f for f in self.files(t / "site") if not f.startswith("/assets/")],
                             ["/research/neocloud-sector-overview/index.html", "/stock/crwv/index.html", "/stock/googl/index.html", "/stock/iren/index.html"])
            self.assertIn(PAGE, changed)
            self.assertIn("Where CRWV fits: AI compute", (t / "site" / "stock" / "crwv" / "index.html").read_text())
            man = json.loads((t / "state" / "manifest.json").read_text())
            first = man["pages"][PAGE]
            man["pages"]["/stock/gone/"] = ["h", "2026-11-01"]
            (t / "state" / "manifest.json").write_text(json.dumps(man))
            (t / "site" / "stock" / "gone").mkdir()
            (t / "site" / "stock" / "gone" / "index.html").write_text("x")
            before = page.read_bytes()
            with mock.patch.object(SL, "pages", side_effect=RuntimeError("bad data")):             # the family fails: last week's page stays
                SP.build(out_dir=t / "site")
            self.assertEqual(page.read_bytes(), before)
            self.assertFalse((t / "site" / "stock" / "gone").exists())                             # while the sweep does its work
            self.assertEqual(json.loads((t / "state" / "manifest.json").read_text())["pages"][PAGE], first)
            self.assertNotIn(PAGE, SP.build(out_dir=t / "site"))                                   # unchanged: not rewritten, so not pinged

    def test_build_command_adds_one_file_and_creates_no_company_page(self):
        import seo_pages as SP
        with tempfile.TemporaryDirectory() as t:
            t = self._stub(SP, t)
            site = t / "site"
            for rel in ("stock/crwv", "stock/googl", "research"):                                  # IREN is in today's set but has no page yet
                (site / rel).mkdir(parents=True)
                (site / rel / "index.html").write_text("old")
            (site / "assets").mkdir()
            (site / "assets" / SL.K.css_name()).write_text("css")
            (t / "state" / "manifest.json").write_text(json.dumps({"built": "keep", "pages": {"/stock/crwv/": ["h", "d"], "/markets/": ["h", "d"]}}))
            before = self.files(site)
            docs = SL.build_family()
            self.assertEqual(sorted(set(self.files(site)) - set(before)), ["/research/neocloud-sector-overview/index.html"])
            self.assertEqual(sorted(docs), ["/research/", PAGE, "/stock/crwv/", "/stock/googl/"])
            self.assertIn("Where CRWV fits", (site / "stock" / "crwv" / "index.html").read_text())
            self.assertEqual((site / "research" / "index.html").read_text(), "<html>hub</html>")
            man = json.loads((t / "state" / "manifest.json").read_text())
            self.assertEqual((man["built"], man["pages"]["/markets/"]), ("keep", ["h", "d"]))      # the rest of the manifest is untouched
            self.assertEqual(sorted(man["pages"]), ["/markets/", "/research/", PAGE, "/stock/crwv/", "/stock/googl/"])
            queued = (t / "state" / "changed.txt").read_text().split()
            self.assertEqual(sorted(queued), sorted(SITE + p for p in docs))
            SL.build_family()
            self.assertEqual((t / "state" / "changed.txt").read_text().split(), queued)            # nothing changed: nothing queued
            SL.build_family(t / "scratch")                                                         # --out: no manifest, no queue
            self.assertTrue((t / "scratch" / "stock" / "iren" / "index.html").exists())
            self.assertEqual((t / "state" / "changed.txt").read_text().split(), queued)

    def test_publish_puts_the_files_in_one_sitemap_and_the_report_in_llms(self):
        import seo_pages as SP
        with tempfile.TemporaryDirectory() as t:
            (Path(t) / "live").write_text("")
            t = self._stub(SP, t, LIVE=Path(t) / "live", EDGE_SRC=Path(t) / "no-edge", switch_on=lambda: True, due=lambda: (False, "test"))
            SP.build(out_dir=t / "site")
            out = t / "public"
            downloads(out / "downloads")
            econ = "neocloud-ai-compute-economics-2026-11.pdf"
            (out / "downloads" / econ).write_bytes(b"%PDF other report")
            SP.publish(out)
            xml = (out / "sitemaps" / "files-1.xml").read_text()
            self.assertEqual(sorted(re.findall(r"/downloads/([^<]+)</loc>", xml)), sorted([econ, PDF, XLSX]))     # both families, once each
            self.assertEqual(len(re.findall(r"<lastmod>\d{4}-\d\d-\d\d</lastmod>", xml)), 3)
            self.assertIn(f"<loc>{SITE}{PAGE}</loc>", (out / "sitemaps" / "hubs-1.xml").read_text())
            self.assertIn(f"({SITE}{PAGE})", (out / "llms.txt").read_text())
            self.assertTrue((out / PAGE.strip("/") / "index.html").exists())
            self.assertNotIn("/downloads/", (t / "state" / "changed.txt").read_text())             # only web_public queues its files

    def test_preview_refuses_the_live_folders(self):
        with mock.patch.object(SL, "load", lambda web=None: data(_ai())):
            for live in ("seo_site", "web_public", "web"):
                self.assertEqual(SL.main(["x", "preview", os.path.join(ROOT, live)]), 2)


@unittest.skipUnless((SL.WEB / "landscapes.json").exists(), "no landscape data built here")
class RealDataTest(unittest.TestCase):
    """The live files, checked against their own numbers (prices change every night)."""

    @classmethod
    def setUpClass(cls):
        SL._CACHE.clear()
        cls.d = SL.load()
        cls.P = SL.pages(None, None, cls.d)

    def test_one_clean_page_per_sector(self):
        self.assertEqual(sorted(self.P), sorted(C["report"]["page"] for C, _ in self.d["sectors"]))
        self.assertEqual(SL.check(self.P), [])

    def test_the_page_carries_the_data(self):
        for C, R in self.d["sectors"]:
            doc = self.P[C["report"]["page"]]
            txt = SL.visible(doc)
            for lay in C["layers"]:
                for k in ("label", "role", "pay", "risk"):
                    self.assertIn(re.sub(r"\s+", " ", lay[k]), txt)
            for c in C["companies"]:
                self.assertIn(html.escape(c["name"]) + "</a>", doc)
                self.assertTrue(all(html.escape(r["t"]) in doc for r in c["risks"]))
                g = (c.get("read") or {}).get("gap")
                if SL.fin(g):
                    self.assertIn(f"{SL.gap_txt(g)} {c['read']['word']}", txt)
            for k in C["links"]:
                self.assertIn(html.escape(k["src"]), doc)
                self.assertIn(html.escape(k["label"]), doc)
            for block, key in (("debates", "bear"), ("dates", "t"), ("kills", "t"), ("deals", "t"), ("helps", "t")):
                for r in R.get(block) or []:
                    self.assertIn(html.escape(r[key]), doc, block)
            for s in R.get("sources") or []:
                self.assertIn(f'href="{html.escape(s["u"])}"', doc)
            for s in R.get("method") or []:
                self.assertIn(html.escape(s), doc)

    def test_every_covered_symbol_gets_a_block(self):
        for sym in self.d["by"]:
            btn, card = SL.company_bits({"sym": sym, "short": sym}, None, None, self.d)
            self.assertTrue(btn and card, sym)
            self.assertRegex(card, r"Biggest risk:|Main risk for this layer:", sym)
            self.assertIsNone(SL.JUNK.search(SL.visible(card)), sym)
            self.assertIsNone(SL.BANNED.search(SL.visible(card)), sym)


if __name__ == "__main__":
    unittest.main()
