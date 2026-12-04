"""pipeline/build_landscape.py: the sector landscapes behind Competitor Analysis (web/data/landscapes.json, landscape/*.json).

No network, and nothing here depends on today's prices. The contract tests change one thing in a small ledger and expect
one error. The joins run on made-up rows, so each expected number can be worked out by hand. The real ledger
(state/landscapes/ai-compute.json) is built in memory, to catch a token left unfilled, a dead link or banned wording."""
import contextlib
import copy
import datetime as dt
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import build_compute_econ as CE  # noqa: E402
import build_landscape as BL  # noqa: E402

REAL = ROOT / "state" / "landscapes" / "ai-compute.json"
SRC = "https://example.com/filing"


def fact(v, tag="R", **kw):
    return {"v": v, "tag": tag, "src": SRC, **kw}


def ledger():
    """The smallest complete ledger: three layers, a joined read, a linear read, a private company and an unnamed tenant."""
    return {
        "schema": "landscape-v1", "id": "demo", "label": "Demo", "title": "A demo chain", "as_of": "2026-11-30",
        "verdict": {"head": "h", "text": "t", "tiles": [
            {"v": "{live:off_high_avg:AAA,BBB}", "l": "average fall", "tag": "R"}, {"v": "{live:mcap_sum:AAA,BBB}", "l": "value", "tag": "R"}]},
        "layers": [
            {"id": "cloud", "label": "Clouds", "role": "Rents computers", "pay": "Rent", "risk": "Debt", "sort": {"k": "backlog"},
             "cols": [{"k": "backlog", "lab": "Backlog", "f": "usd_b", "from": "fact"}, {"k": "ev", "lab": "EV", "f": "usd_b", "from": "live"},
                      {"k": "gap", "lab": "Gap", "f": "pct", "from": "read"},
                      {"k": "cover", "lab": "Backlog ÷ EV", "f": "x", "from": "calc", "calc": {"num": "backlog", "den": "ev"}}]},
            {"id": "hall", "label": "Halls", "role": "Builds halls", "pay": "Rent", "risk": "Late",
             "cols": [{"k": "mw", "lab": "MW", "f": "mw", "from": "fact"},
                      {"k": "evmw", "lab": "EV per MW", "f": "usd_m", "from": "calc", "calc": {"num": "ev", "den": "mw", "mul": 1000}}]},
            {"id": "priv", "label": "Private", "role": "Private", "pay": "Rent", "risk": "Funding", "cols": []}],
        "companies": [
            {"id": "AAA", "sym": "AAA", "name": "Alpha", "layer": "cloud", "role": "Rents computers", "rivals": ["BBB"],
             "facts": {"backlog": fact(20.0)}, "read": {"join": "compute"}, "bridge": fact(99.0, "E")},
            {"id": "BBB", "sym": "BBB", "alias": ["BBB.B"], "name": "Beta", "layer": "hall", "role": "Builds halls", "rivals": ["AAA"],
             "facts": {"mw": fact(500), "note": {"v": None, "t": "in build", "tag": "R", "src": SRC}}, "bridge": fact(2.0),
             "carve": {"v": 1.0, "tag": "E", "note": "its other business"},
             "read": {"on": "ev", "alpha": 1.0, "beta": 0.5, "has": fact(4.0, "E", basis="rent")},
             "risks": [{"t": "One tenant", "num": "90%", "tag": "R", "src": SRC}], "watch": [{"d": "2027-01-01", "t": "Opens"}]},
            {"id": "ccc", "name": "Gamma", "layer": "priv", "role": "Private cloud", "value": fact(7.5), "rivals": ["AAA"]}],
        "links": [
            {"from": "AAA", "to": "BBB", "kind": "lease", "bn": 5.0, "label": "Ten-year lease", "tag": "R", "src": SRC},
            {"from_name": "Unnamed AI lab", "to": "BBB", "kind": "lease", "bn": 2.0, "label": "Lease", "tag": "R", "src": SRC},
            {"from": "ccc", "to": "AAA", "kind": "rent", "bn": None, "label": "Size not given", "tag": "P", "src": SRC}],
        "riskmap": {"x": "Rent risk", "y": "Build risk", "quads": ["a", "b", "c", "d"],
                    "pts": [{"id": "AAA", "x": 5, "y": 5}, {"label": "Big clouds", "x": 1, "y": 1}]},
        "conc": [{"id": "BBB", "share": 90, "basis": "one tenant", "tag": "R", "src": SRC}],
        "chain": [{"k": "Hall rent", "join": "Landlord", "layer": "hall", "lo": 1.0, "hi": 1.0, "unit": "$M"}],
        "grids": [{"id": "g", "title": "t", "rows": ["r1"], "cols": ["c1", "c2"], "cells": [[1.0, 2.0]], "f": "usd_m"}],
        "story": {"start": "2026-01-02", "lines": ["AAA", "BBB", "ZZZ"], "skip": ["2026-01-06"],
                  "events": [{"d": "2026-01-05", "t": "Something happened"}]},
        "debates": [{"k": "Will it last?", "lean": 0.4, "bull": "For", "bear": "Against", "read": "Our view", "src": [SRC]}],
        "dates": [{"d": "2027-01", "t": "Results", "ids": ["AAA"], "ok": False}],
        "kills": [], "helps": [], "deals": [], "method": ["How it works"], "sources": [{"t": "A filing", "u": SRC}],
        "report": {"title": "Report", "date": "2026-11-30", "page": "/research/demo/", "pdf": "demo-overview-*.pdf", "xlsx": "demo-overview-*.xlsx"}}


ROT = {"AAA": {"symbol": "AAA", "close": 10.0, "mcap": 6e9, "from_52w_high": -70.0, "r_1m": -5.0, "ytd": 1.234},
       "BBB": {"symbol": "BBB", "close": 50.0, "mcap": 4e9, "from_52w_high": -75.0}}
FUND = {"AAA": {"pe": 12.345, "ev_s": 3.0, "rev_g": 168.0, "mcap": 1e9}, "BBB": {"mcap": 9e9}}
COMP = {"companies": {"AAA": {"delivered_per_mw": 13.3, "delivered_basis": "run-rate ÷ MW (E)",
                              "calc": {"mcap": 5.78, "ev": 10.21, "implied_fleet": 12.84, "implied_plan": 13.75, "gap": -0.03448, "read": "Undemanding"}}},
        "model": {"A": {"tax": 0.21, "wacc": 0.10, "opex": 2.5}, "dep": 6.033,
                  "implied_inputs": {"AAA": {"ev_add_leases": 0, "mw_now": 300, "mw_pipe": 500, "k": 46}}},
        "chain": [{"label": "Landlord", "lo": 1.9, "hi": 2.1}]}
BARS = {"AAA": [("2025-11-20", 90.0), ("2026-01-02", 20.0), ("2026-01-05", 40.0), ("2026-01-06", 999.0), ("2026-11-27", 10.0)],
        "BBB": [("2026-01-02", 100.0), ("2026-11-27", 50.0)], "ZZZ": [("2026-01-02", 5.0)]}
AS_OF = "2026-11-27"


def build(L=None, dl=None):
    with tempfile.TemporaryDirectory() as empty:
        return BL.build_one(L or ledger(), ROT, FUND, COMP, AS_OF, BARS, Path(dl or empty))


def quiet(fn, *a):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        rc = fn(*a)
    return rc, out.getvalue(), err.getvalue()


class Contract(unittest.TestCase):
    def errors(self, change):
        L = ledger()
        change(L)
        return BL.validate(L)[0]

    def test_the_small_ledger_is_valid(self):
        self.assertEqual(BL.validate(ledger()), ([], []))

    def test_each_mistake_is_caught(self):
        co = lambda L, i: L["companies"][i]
        cases = {
            "schema": (lambda L: L.update(schema="landscape-v0"), "schema"),
            "no companies": (lambda L: L.update(companies=[]), "missing companies"),
            "date": (lambda L: L.update(as_of="30 Nov"), "not a date"),
            "layer": (lambda L: co(L, 0).update(layer="nope"), "unknown layer"),
            "repeated id": (lambda L: co(L, 1).update(id="AAA"), "repeated"),
            "unsafe id": (lambda L: co(L, 2).update(id="../x"), "unsafe"),
            "alias used twice": (lambda L: co(L, 0).update(alias=["BBB.B"]), "already used"),
            "unknown rival": (lambda L: co(L, 0).update(rivals=["QQQ"]), "rivals not in this landscape"),
            "own rival": (lambda L: co(L, 0).update(rivals=["AAA"]), "rivals not in this landscape"),
            "figure without a source": (lambda L: co(L, 0)["facts"]["backlog"].pop("src"), "needs a source"),
            "figure as text": (lambda L: co(L, 0)["facts"]["backlog"].update(v="20"), "must be a number"),
            "not-a-number figure": (lambda L: co(L, 0)["facts"]["backlog"].update(v=float("nan")), "must be a number"),
            "tag": (lambda L: co(L, 0)["facts"]["backlog"].update(tag="X"), "is not one of"),
            "script link": (lambda L: co(L, 0)["facts"]["backlog"].update(src="javascript:alert(1)"), "not an http(s) link"),
            "private value on a listed company": (lambda L: co(L, 0).update(value=fact(1.0)), "takes its size from the market"),
            "four risks": (lambda L: co(L, 1).update(risks=co(L, 1)["risks"] * 4), "at most 3"),
            "read without alpha": (lambda L: co(L, 1)["read"].pop("alpha"), "read needs on"),
            "other join": (lambda L: co(L, 0)["read"].update(join="other"), "read.join"),
            "both ends outside": (lambda L: L["links"].append({"from_name": "X", "to_name": "Y", "kind": "rent", "bn": 1.0, "label": "l",
                                                               "tag": "R", "src": SRC}), "at least one of them a company"),
            "one end given twice": (lambda L: L["links"][0].update(from_name="Also"), "never both"),
            "link to itself": (lambda L: L["links"][0].update(to="AAA"), "two different ends"),
            "link kind": (lambda L: L["links"][0].update(kind="gift"), "kind 'gift'"),
            "negative amount": (lambda L: L["links"][0].update(bn=-1), "positive number"),
            "link without a source": (lambda L: L["links"][0].update(src=""), "a tag and a source link"),
            "point off the map": (lambda L: L["riskmap"]["pts"][0].update(x=11), "outside 0"),
            "share over 100": (lambda L: L["conc"][0].update(share=101), "conc: bad row"),
            "lean over 1": (lambda L: L["debates"][0].update(lean=1.2), "lean 0–1"),
            "vague date": (lambda L: L["dates"][0].update(d="early 2027"), "YYYY-MM"),
            "grid shape": (lambda L: L["grids"][0]["cells"].append([1.0]), "cells do not match"),
            "skip is not a date": (lambda L: L["story"].update(skip=["Tuesday"]), "skip must list dates"),
            "column from nowhere": (lambda L: L["layers"][0]["cols"][0].update({"from": "guess"}), "from 'guess'"),
            "unknown live field": (lambda L: L["layers"][0]["cols"][1].update(k="price"), "no such live field"),
            "calc without a divisor": (lambda L: L["layers"][0]["cols"][3].update(calc={"num": "backlog"}), "needs num and den"),
            "sort by a missing column": (lambda L: L["layers"][0].update(sort={"k": "nope"}), "not one of its columns"),
        }
        for name, (change, text) in cases.items():
            with self.subTest(name):
                err = self.errors(change)
                self.assertTrue(any(text in e for e in err), f"{name}: {err}")

    def test_banned_wording_fails_even_when_denied(self):
        for words in ("no price target here", "there is no Upside", "not a fair value"):
            with self.subTest(words):
                self.assertTrue(any("does not use" in e for e in self.errors(lambda L: L["method"].append(words))))

    def test_an_estimate_may_show_its_working_instead_of_a_source(self):
        def change(L):
            L["companies"][0]["facts"]["backlog"] = {"v": 20.0, "tag": "E", "note": "10 + 10"}
        self.assertEqual(self.errors(change), [])

    def test_long_text_is_a_note_not_an_error(self):
        L = ledger()
        L["companies"][0]["role"] = " ".join(["word"] * 30)
        err, warn = BL.validate(L)
        self.assertEqual(err, [])
        self.assertTrue(any("role has 30 words" in w for w in warn))


class Joins(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.core, cls.rep = build()
        cls.by = {c["id"]: c for c in cls.core["companies"]}

    def test_live_fields_come_from_markets_first(self):
        a = self.by["AAA"]["live"]
        self.assertEqual((a["close"], a["mcap"], a["off_high"], a["ytd"], a["pe"]), (10.0, 6.0, -70.0, 1.23, 12.35))
        self.assertIsNone(a["r_3m"])                                   # a field Markets lacks stays empty
        self.assertEqual(BL.live_of("BBB", {}, FUND)["mcap"], 9.0)     # no Markets row: the fundamentals' market cap
        self.assertIsNone(BL.live_of("NONE", ROT, FUND)["mcap"])

    def test_enterprise_value(self):
        self.assertEqual(self.by["AAA"]["live"]["ev"], 10.21)          # the AI compute tab's own EV, not market cap + bridge
        self.assertEqual(self.by["BBB"]["live"]["ev"], 6.0)            # 4 + 2

    def test_map_size(self):
        self.assertEqual(self.by["AAA"]["size"], {"v": 10.21, "kind": "ev", "note": ""})
        self.assertEqual(self.by["BBB"]["size"], {"v": 5.0, "kind": "ev", "note": "its other business"})   # 6 less the carve of 1
        self.assertEqual(self.by["ccc"]["size"]["kind"], "value")
        self.assertEqual(self.by["ccc"]["size"]["v"], 7.5)
        self.assertEqual(BL.size_of({}, {"mcap": 3.0})["kind"], "mcap")
        self.assertIsNone(BL.size_of({"carve": fact(9.0)}, {"ev": 6.0})["v"])      # never below zero
        self.assertIsNone(BL.size_of({}, {})["v"])

    def test_joined_read_keeps_the_ai_compute_gap_to_the_last_digit(self):
        r = self.by["AAA"]["read"]
        self.assertEqual((r["needs"], r["has"], r["gap"], r["word"], r["plan"]), (12.84, 13.3, -0.03448, "Undemanding", 13.75))
        self.assertNotEqual(r["gap"], round(12.84 / 13.3 - 1, 5))      # rounding the rents first would change it
        self.assertTrue(r["est"])

    def test_need_at_the_peak_uses_the_past_year_only(self):
        r = self.by["AAA"]["read"]
        self.assertEqual((r["peak_d"], r["peak_close"]), ("2026-01-06", 999.0))     # the 2025-11-20 close is outside the year
        ev_pk = 10.21 - 5.78 + 5.78 * 999.0 / 10.0
        want = CE.implied_price(ev_pk, COMP["model"]["implied_inputs"]["AAA"], COMP["model"]["A"], 6.033, fleet=True)
        self.assertEqual(r["peak"], round(want, 2))

    def test_peak_window(self):
        bars = [("2025-11-26", 99.0), ("2025-11-27", 50.0), ("2026-11-27", 10.0), ("2026-11-28", 500.0)]
        self.assertEqual(BL.peak_of(bars, dt.date(2026, 11, 27)), ("2025-11-27", 50.0))
        self.assertIsNone(BL.peak_of([], dt.date(2026, 11, 27)))

    def test_linear_read(self):
        r = self.by["BBB"]["read"]
        self.assertEqual((r["needs"], r["has"], r["gap"], r["word"]), (4.0, 4.0, 0.0, "Undemanding"))     # 1 + 0.5 × 6
        self.assertEqual(r["peak"], 6.0)                                # value 6 − 4 + 4 × 100 ÷ 50 = 10, so 1 + 0.5 × 10
        rd = ledger()["companies"][1]["read"]
        for ev, word in ((6.0, "Undemanding"), (8.0, "Fair"), (8.8, "Fair"), (8.9, "Demanding")):
            self.assertEqual(BL.linear_read(rd, {"ev": ev}, None)["word"], word, ev)        # +35% is still Fair
        self.assertIsNone(BL.linear_read(rd, {"ev": None}, None)["gap"])

    def test_cells(self):
        self.assertEqual(self.by["AAA"]["cells"], {"backlog": 20.0, "ev": 10.21, "gap": -0.03448, "cover": 1.959})
        self.assertEqual(self.by["BBB"]["cells"], {"mw": 500, "evmw": 12.0})
        lay = {"cols": [{"k": "x", "from": "calc", "calc": {"num": "a", "den": "b"}}, {"k": "n", "from": "fact"}]}
        self.assertEqual(BL.cells_of({"facts": {"a": fact(1.0), "b": fact(0.0), "n": {"v": None, "t": "in build"}}}, lay, {}, None),
                         {"x": None, "n": "in build"})                  # nothing is divided by zero; text stands in for a number

    def test_outside_parties_stay_out_of_the_company_list(self):
        self.assertNotIn("Unnamed AI lab", json.dumps(self.core["companies"]))
        self.assertEqual(self.core["links"][1]["from_name"], "Unnamed AI lab")

    def test_live_tokens(self):
        self.assertEqual([t["v"] for t in self.core["verdict"]["tiles"]], ["−72%", "$10.0B"])
        self.assertEqual(BL.fill_tokens("{live:mcap_sum:AAA,NOPE}", self.by), "not available")
        self.assertEqual(BL.fill_tokens("{live:ev_sum:ccc}", self.by), "not available")        # private: no EV
        big = {"X": {"live": {"mcap": 1500.0}}}
        self.assertEqual(BL.fill_tokens(["{live:mcap_sum:X}", 3], big), ["$1.50T", 3])

    def test_money_chain_takes_the_ai_compute_figures(self):
        self.assertEqual((self.rep["chain"][0]["lo"], self.rep["chain"][0]["hi"]), (1.9, 2.1))

    def test_story_paths(self):
        p = self.rep["story"]["paths"]
        self.assertEqual(p["AAA"], [["2026-01-02", 100.0], ["2026-01-05", 200.0], ["2026-11-27", 50.0]])     # 6 January is skipped
        self.assertEqual(p["BBB"][0][1], 100.0)
        self.assertNotIn("ZZZ", p)                                      # one point is not a line

    def test_the_bridge_and_read_settings_are_not_published(self):
        self.assertNotIn("bridge", self.by["BBB"])
        self.assertNotIn("alpha", json.dumps(self.core["companies"]))


class Files(unittest.TestCase):
    def test_report_links_use_the_newest_file_and_skip_missing_ones(self):
        with tempfile.TemporaryDirectory() as d:
            for n in ("demo-overview-2026-10.pdf", "demo-overview-2026-11.pdf"):
                Path(d, n).write_bytes(b"%PDF-1.4 /Type /Page /Type /Page /Type /Pages")
            Path(d, "demo-overview-2026-11.xlsx").write_bytes(b"")      # an empty file has no button
            items = build(dl=d)[0]["report"]["items"]
        self.assertEqual([(x["kind"], x["file"], x["href"], x.get("pages")) for x in items],
                         [("pdf", "demo-overview-2026-11.pdf", "downloads/demo-overview-2026-11.pdf", 2)])

    def test_index_lists_aliases(self):
        by = BL.index_of([build()[0]])["by"]
        self.assertEqual(by, {"AAA": [["demo", "AAA"]], "BBB": [["demo", "BBB"]], "BBB.B": [["demo", "BBB"]]})

    def test_closes_survives_a_missing_or_broken_price_file(self):
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d, "ohlcv.parquet")
            bad.write_bytes(b"not parquet")
            _, _, err = quiet(lambda: self.assertEqual(BL.closes({"AAA"}, dt.date(2026, 1, 1), (bad, Path(d, "none"))), {}))
        self.assertIn("unreadable", err)

    def tree(self, d):
        web, led, dl = Path(d, "web"), Path(d, "ledgers"), Path(d, "dl")
        for p in (web, led, dl):
            p.mkdir()
        (web / "rotation.json").write_text(json.dumps({"as_of": AS_OF, "rows": list(ROT.values())}))
        (web / "fundamentals.json").write_text(json.dumps({"rows": FUND}))
        (web / "compute.json").write_text(json.dumps(COMP))
        (led / "demo.json").write_text(json.dumps(ledger()))
        return web, led, ["--web", str(web), "--ledgers", str(led), "--downloads", str(dl)]

    def run_main(self, args):
        keep = BL.closes
        BL.closes = lambda *a, **k: BARS
        try:
            return quiet(BL.main, args)
        finally:
            BL.closes = keep

    def test_build_check_and_bad_ledger(self):
        with tempfile.TemporaryDirectory() as d:
            web, led, args = self.tree(d)
            rc, out, err = self.run_main([*args, "--check"])
            self.assertEqual((rc, (web / "landscapes.json").exists()), (0, False), err)          # --check writes nothing
            rc, out, err = self.run_main(args)
            self.assertEqual(rc, 0, err)
            self.assertIn("AAA -3% Undemanding", out)
            good = (web / "landscape" / "demo.json").read_text()
            idx = json.loads((web / "landscapes.json").read_text())
            self.assertEqual((idx["prices_as_of"], idx["sectors"][0]["n"]), (AS_OF, 3))
            self.assertTrue((web / "landscape" / "demo.report.json").exists())

            # a second sector goes in, then the first ledger breaks: its last good page and its index entries stay
            two = copy.deepcopy(ledger())
            two.update(id="two")
            (led / "two.json").write_text(json.dumps(two))
            bad = ledger()
            bad["companies"][0]["layer"] = "nope"
            (led / "demo.json").write_text(json.dumps(bad))
            rc, out, err = self.run_main(args)
            self.assertEqual(rc, 1)
            self.assertIn("unknown layer", err)
            self.assertEqual((web / "landscape" / "demo.json").read_text(), good)
            self.assertEqual(json.loads((web / "landscapes.json").read_text())["by"]["AAA"], [["demo", "AAA"], ["two", "AAA"]])

            # a ledger saved under the wrong name is refused, and unreadable JSON is an error, not a crash
            (led / "other.json").write_text(json.dumps(ledger()))
            (led / "torn.json").write_text("{")
            rc, _, err = self.run_main(args)
            self.assertEqual(rc, 1)
            self.assertIn("does not match the file name", err)
            self.assertIn("unreadable", err)

    def test_missing_prices_keep_everything(self):
        with tempfile.TemporaryDirectory() as d:
            web, _, args = self.tree(d)
            self.assertEqual(self.run_main(args)[0], 0)
            before = {p.name: p.read_bytes() for p in (web / "landscape").iterdir()}
            (web / "rotation.json").write_text(json.dumps({"as_of": AS_OF, "rows": []}))
            rc, _, err = self.run_main(args)
            self.assertEqual(rc, 1)
            self.assertIn("keeping the last good files", err)
            (web / "rotation.json").unlink()
            self.assertEqual(self.run_main(args)[0], 1)
            self.assertEqual({p.name: p.read_bytes() for p in (web / "landscape").iterdir()}, before)


@unittest.skipUnless(REAL.exists(), "the AI compute ledger is not in this tree")
class RealLedger(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.L = json.loads(REAL.read_text(encoding="utf-8"))
        rows = {c["sym"]: {"close": 10.0, "mcap": 5e9, "from_52w_high": -50.0} for c in cls.L["companies"] if c.get("sym")}
        cls.core, cls.rep = BL.build_one(cls.L, rows, {}, {}, AS_OF, {}, ROOT / "no-such-folder")
        cls.text = json.dumps([cls.core, cls.rep], ensure_ascii=False)

    def test_it_meets_the_contract(self):
        self.assertEqual(BL.validate(self.L)[0], [])
        self.assertEqual(self.L["id"], REAL.stem)

    def test_core_scientific_shows_landlords_not_bitcoin_miners(self):
        c = next(x for x in self.L["companies"] if x["id"] == "CORZ")
        self.assertEqual(c["rivals"], ["APLD", "GLXY", "RIOT", "WULF", "CIFR", "HUT"])
        self.assertNotIn("CRWV", c["rivals"])                           # CoreWeave is its tenant

    def test_no_landlord_lists_its_own_tenant_as_a_rival(self):
        """The mistake in the old profiles (Applied Digital listed CoreWeave). Elsewhere a customer can also be a rival."""
        leases = {(k.get("from"), k.get("to")) for k in self.L["links"] if k["kind"] == "lease"}
        lords = [c for c in self.L["companies"] if c["layer"] == "landlord"]
        self.assertEqual(len(lords), 8)
        for c in lords:
            for r in c.get("rivals") or []:
                with self.subTest(f"{c['id']} / {r}"):
                    self.assertNotIn((r, c["id"]), leases)

    def test_nothing_is_left_unfilled(self):
        self.assertNotIn("{live:", self.text)
        self.assertNotIn("not available", json.dumps(self.core["verdict"]))

    def test_every_link_has_a_source_and_every_source_is_a_link(self):
        self.assertTrue(all(BL.URL_RX.match(k["src"]) for k in self.L["links"]))
        self.assertEqual(sum(1 for k in self.L["links"] if k["kind"] in ("rent", "lease", "supply") and not k.get("bn") and not k["label"]), 0)

    def test_every_bar_says_how_sure_its_figure_is(self):
        m = self.L["market"]
        for where, rows in (("shares", m["shares"]["rows"]), ("capex", m["capex"]["rows"]), ("estimates", m["estimates"]), ("chain", self.L["chain"])):
            for r in rows:
                with self.subTest(f"{where} / {r.get('k') or r.get('firm')}"):
                    self.assertIn(r.get("tag"), BL.TAGS)
                    self.assertTrue(where == "chain" or BL.URL_RX.match(r["src"]))

    def test_nothing_private_or_unlicensed_gets_published(self):
        self.assertNotIn("/Users/", self.text)
        self.assertIsNone(re.search(r"yahoo\.com|yfinance", self.text, re.I))
        self.assertIsNone(BL.BANNED.search(self.text))
        # no bank or broker as the author of a view; banks may still appear as lenders or underwriters
        self.assertIsNone(re.search(r"(analysts? at|according to|says|estimates?) (goldman|morgan stanley|jpmorgan|barclays|jefferies|"
                                    r"bernstein|citi\b|ubs|hsbc|mizuho|evercore|needham|cantor)", self.text, re.I))


if __name__ == "__main__":
    unittest.main()
