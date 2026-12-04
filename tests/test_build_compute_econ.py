"""pipeline/build_compute_econ.py — the AI compute sub-tab's data (web/data/compute.json).

No network: every test builds from the real curated ledger (state/compute/ledger.json) and synthetic price rows pinned
to the 2026-11-23 TradingView market caps, so the brief's check values hold whatever today's prices are:
implied fleet/plan CRWV 14.4/14.4 · NBIS 13.5/13.9 · IREN 13.0/13.8 · SPCX 66.5/25.5, floor 14.4; and the Read on the
FLEET-implied price (coordinator 2026-11-24): IREN −2% Undemanding · CRWV +30% Fair · NBIS +73% Demanding ·
SPCX +161% Demanding."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "pipeline"))
import build_compute_econ as bce  # noqa: E402

LEDGER = os.path.join(ROOT, "state", "compute", "ledger.json")
NODE = shutil.which("node")
COMP_FIX = os.path.join(ROOT, "tests", "fixtures", "compute_components")     # 2026-11-27 lane files (memory·silicon·network·power + junk)
COMP_REAL = os.path.join(ROOT, "state", "compute", "components")
MCAP_2026_11_23 = {"CRWV": 26877554387.0, "NBIS": 28645854258.0, "IREN": 6212591631.0, "SPCX": 1811034831582.0,
                   "MSFT": 3657400627519.0, "AMZN": 2761567317953.0, "GOOGL": 3440526751874.0, "GOOG": 3425841218064.0,
                   "ORCL": 343738326321.0, "META": 1527609727000.0, "NVDA": 3977704961319.0}


def _ledger():
    with open(LEDGER, encoding="utf-8") as f:
        return json.load(f)


def _rows():
    rot = {s: {"symbol": s, "close": 100.0, "mcap": m, "r_1m": -5.0, "r_3m": 3.0, "from_52w_high": -20.0, "si_pct": 2.0}
           for s, m in MCAP_2026_11_23.items()}
    fund = {s: {"pe": 20.0, "fwd_pe": 18.0, "peg": 1.1, "ev_s": 6.0, "mcap": m} for s, m in MCAP_2026_11_23.items()}
    return rot, fund


class ImpliedPriceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rot, fund = _rows()
        cls.out = bce.build(_ledger(), rot, fund, "2026-11-23")

    def test_brief_check_values(self):
        want = {"CRWV": (14.4, 14.4), "NBIS": (13.5, 13.9), "IREN": (13.0, 13.8), "SPCX": (66.5, 25.5)}
        for s, (fl, pl) in want.items():
            c = self.out["companies"][s]["calc"]
            self.assertAlmostEqual(round(c["implied_fleet"], 1), fl, msg=s)
            self.assertAlmostEqual(round(c["implied_plan"], 1), pl, msg=s)
        self.assertEqual(self.out["model"]["floor"], 14.4)

    def test_reads_use_the_fleet_price(self):
        want = {"IREN": (-2, "Undemanding"), "CRWV": (30, "Fair"), "NBIS": (73, "Demanding"), "SPCX": (161, "Demanding")}
        for s, (g, r) in want.items():
            c = self.out["companies"][s]["calc"]
            self.assertEqual(round(c["gap"] * 100), g, s)
            self.assertEqual(c["read"], r, s)
            co = self.out["companies"][s]
            self.assertAlmostEqual(c["gap"], c["implied_fleet"] / co["delivered_per_mw"] - 1, places=2)

    def test_read_bands(self):
        self.assertEqual(bce.read_of(-0.0001), "Undemanding")
        self.assertEqual(bce.read_of(0.0), "Undemanding")
        self.assertEqual(bce.read_of(0.0001), "Fair")
        self.assertEqual(bce.read_of(0.35), "Fair")
        self.assertEqual(bce.read_of(0.3501), "Demanding")
        self.assertIsNone(bce.read_of(None))
        self.assertIsNone(bce.read_of(float("nan")))

    def test_market_fields(self):
        c = self.out["companies"]["CRWV"]["calc"]
        self.assertAlmostEqual(c["mcap"], 26.88, places=2)
        self.assertAlmostEqual(c["ev"], 26.88 + 46.87 - 6.47, places=1)      # mcap + debt − cash, leases left out
        self.assertAlmostEqual(c["ev_rr_rev"], c["ev"] / 20.5, places=2)
        self.assertAlmostEqual(c["ev_rr_ebitda"], c["ev"] / (20.5 * 0.62), places=2)
        self.assertAlmostEqual(c["backlog_ev"], 132.5 / c["ev"], places=2)

    def test_dep_and_model(self):
        led = _ledger()
        self.assertAlmostEqual(bce.dep_gb300(led["model"]), 32 / 6 + 14 / 20, places=9)
        self.assertEqual(self.out["rank"], ["IREN", "CRWV", "SPCX", "NBIS"])
        self.assertEqual(self.out["covered"], led["covered"])
        self.assertEqual(self.out["read_rule"]["fair_max"], 0.35)

    def test_marks_from_the_ladder(self):
        m = self.out["marks"]
        self.assertEqual((m["new"]["lo"], m["new"]["hi"]), (20.0, 25.0))
        self.assertEqual(m["short"]["lo"], 40.0)
        self.assertEqual((m["spot"]["lo"], m["spot"]["hi"]), (50.0, 55.0))       # Google and newer (2026-11-30: one row per vintage)
        may = [x for x in self.out["ladder"] if x["label"].startswith("SpaceX–Anthropic")]
        self.assertEqual([(x["lo"], x["hi"]) for x in may], [(30.0, 30.0)])      # $1.25B a month × 12 ÷ ~500 MW, not one site's 300–340 MW

    def test_hyperscalers_and_nvda_carry_live_rows(self):
        for s in ("MSFT", "AMZN", "GOOGL", "ORCL", "META"):
            L = self.out["hyper"][s]["live"]
            self.assertEqual(L["fwd_pe"], 18.0)
            self.assertAlmostEqual(L["mcap_b"], MCAP_2026_11_23[s] / 1e9, places=1)
        self.assertIn("close", self.out["nvda"]["live"])
        self.assertEqual(self.out["alias"], {"GOOG": "GOOGL"})

    def test_no_valuation_language(self):
        blob = json.dumps(self.out).lower()
        for w in ("fair value", "price target", "target price", "upside", "consensus"):
            self.assertNotIn(w, blob.replace("no fair values", ""), w)

    def test_missing_price_row_degrades(self):
        rot, fund = _rows()
        rot.pop("NBIS"); fund.pop("NBIS")
        out = bce.build(_ledger(), rot, fund)
        self.assertEqual(out["companies"]["NBIS"]["calc"], {})
        self.assertEqual(out["companies"]["NBIS"]["live"], {})
        self.assertIn("NBIS", out["rank"])
        json.dumps(out, allow_nan=False)


class ContractsTest(unittest.TestCase):
    """SpaceX's tenant contracts (2026-11-30): every fee dated and sourced, the latest filing drives forward revenue."""

    @classmethod
    def setUpClass(cls):
        rot, fund = _rows()
        cls.led = _ledger()
        cls.out = bce.build(cls.led, rot, fund, "2026-11-23")
        cls.co = cls.out["companies"]["SPCX"]
        cls.t = cls.co["calc"]["contracts"]

    def test_both_figures_are_kept_dated_and_sourced(self):
        ant = next(r for r in self.co["contracts"]["rows"] if r["cust"] == "Anthropic")
        by = {s["d"]: (s["fee"], s["src"]) for s in ant["steps"]}
        self.assertEqual(by["2026-05-20"], (1.25, "SpaceX S-1"))
        self.assertEqual(by["2026-11-18"], (3.1, "Anthropic 424B4"))
        self.assertEqual((ant["ceiling"], ant["locks"]), (120.5, ["2027-01", "2027-03"]))
        for r in self.co["contracts"]["rows"]:
            for s in r["steps"]:
                self.assertRegex(s["d"], r"^2026-\d\d-\d\d$")
                self.assertTrue(s["url"].startswith("https://www.sec.gov/Archives/edgar/data/"), s["url"])
                self.assertEqual(s["tag"], "R")
        listed = {u for _, u in self.co["sources"]}
        self.assertTrue({s["url"] for r in self.co["contracts"]["rows"] for s in r["steps"]} <= listed, "a step's filing is not in Sources")

    def test_the_latest_fee_is_the_forward_one(self):
        a, g = self.t["rows"]
        self.assertEqual((a["cust"], a["fee"], a["annual"], a["quarter"], a["first_annual"]), ("Anthropic", 3.1, 37.2, 9.3, 15.0))
        self.assertEqual((g["cust"], g["annual"]), ("Google", 11.04))
        self.assertEqual((self.t["first"], self.t["now"]), (26.04, 48.24))
        self.assertEqual((round(self.t["first_share"], 2), round(self.t["now_share"], 2)), (0.37, 0.69))
        self.assertAlmostEqual(self.t["now"] + self.t["own"] + self.t["open"], self.t["run_rate"], places=2)
        self.assertAlmostEqual(self.t["first"] + self.t["own"] + self.t["first_open"], self.t["run_rate"], places=2)
        shuffled = json.loads(json.dumps(self.co["contracts"]))           # the date decides, not the order in the file
        for r in shuffled["rows"]:
            r["steps"].reverse()
        inp = self.led["model"]["implied_inputs"]["SPCX"]
        self.assertEqual(bce.contracts_calc(shuffled, self.co, inp, 66.5)["rows"], self.t["rows"])

    def test_exit_windows(self):
        got = [(e["cust"], e["lock"], e["exit_from"], e["exit_to"]) for e in self.t["exits"]]
        self.assertEqual(got, [("Anthropic", "2027-01", "2027-04-01", "2027-05-01"),
                               ("Anthropic", "2027-03", "2027-05-30", "2027-06-29"),
                               ("Google", "2026-12-31", "2027-03-31", "2027-03-31")])
        days = [d.isoformat() for k in ("2027-12", "2028-02", "2026-12-31") for d in bce.lock_days(k)]
        self.assertEqual(days, ["2027-12-01", "2027-12-31", "2028-02-01", "2028-02-29", "2026-12-31", "2026-12-31"])

    def test_locked_in_part_of_the_ceiling(self):
        k = self.t["locked"]
        self.assertEqual((k["cust"], k["lo"], k["hi"], k["ceiling"]), ("Anthropic", 12.4, 21.5, 120.5))
        self.assertLess(k["hi"], 24.0)                                     # under Anthropic's $24.0B of minimums on all short-term contracts

    def test_the_read_on_every_count(self):
        c = self.co["calc"]
        b = {x["k"]: x for x in self.t["bases"]}
        self.assertEqual((b["target"]["per_mw"], b["target"]["read"]), (self.co["delivered_per_mw"], c["read"]))
        self.assertAlmostEqual(b["target"]["gap"], c["gap"], places=3)     # the page's read is the first row, never signed rent added to the target
        self.assertEqual((b["signed"]["per_mw"], b["extra"]["per_mw"], self.t["late_step"]), (20.89, 28.64, 8.76))
        self.assertEqual({x["read"] for x in b.values()}, {"Demanding"})
        self.assertAlmostEqual(self.t["fair_per_mw"] * 1.35, c["implied_fleet"], places=1)

    def test_only_companies_with_contracts_carry_them(self):
        for s in ("CRWV", "NBIS", "IREN"):
            self.assertNotIn("contracts", self.out["companies"][s]["calc"], s)
        self.assertEqual(bce.contracts_calc({"rows": []}, self.co, {"mw_now": 1}, 10.0), {})
        self.assertEqual(bce.contracts_calc(self.co["contracts"], self.co, None, 10.0), {})

    def test_no_price_still_shows_the_contracts(self):
        rot, fund = _rows()
        rot.pop("SPCX"); fund.pop("SPCX")
        out = bce.build(_ledger(), rot, fund)
        calc = out["companies"]["SPCX"]["calc"]
        self.assertEqual(list(calc), ["contracts"])
        self.assertEqual(calc["contracts"]["now"], 48.24)
        self.assertEqual({x["read"] for x in calc["contracts"]["bases"]}, {None})
        self.assertNotIn("fair_per_mw", calc["contracts"])
        json.dumps(out, allow_nan=False)


class MainTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="bce_")
        rot, fund = _rows()
        self.rot = os.path.join(self.tmp, "rotation.json")
        self.fund = os.path.join(self.tmp, "fundamentals.json")
        self.out = os.path.join(self.tmp, "compute.json")
        with open(self.rot, "w") as f:
            json.dump({"as_of": "2026-11-23", "rows": list(rot.values())}, f)
        with open(self.fund, "w") as f:
            json.dump({"as_of": "2026-11-23", "rows": fund}, f)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _main(self, *extra):
        return bce.main(["--ledger", LEDGER, "--rotation", self.rot, "--fundamentals", self.fund, "--out", self.out,
                         "--components", COMP_FIX, *extra])

    def test_writes_readable_file(self):
        self.assertEqual(self._main(), 0)
        with open(self.out, encoding="utf-8") as f:
            d = json.load(f)
        self.assertEqual(d["prices_as_of"], "2026-11-23")
        self.assertEqual(oct(os.stat(self.out).st_mode & 0o777), "0o644")
        self.assertLess(os.path.getsize(self.out), 80_000)
        self.assertEqual(len(d["components_meta"]["lanes"]), 4)                  # broken.json skipped, SCHEMA.md ignored
        self.assertIn("electricity", d["components"])

    def test_check_writes_nothing(self):
        self.assertEqual(self._main("--check"), 0)
        self.assertFalse(os.path.exists(self.out))

    def test_keeps_last_good_on_missing_prices(self):
        with open(self.out, "w") as f:
            f.write('{"last": "good"}')
        os.remove(self.rot)
        self.assertEqual(self._main(), 1)
        with open(self.out) as f:
            self.assertEqual(json.load(f), {"last": "good"})

    def test_keeps_last_good_when_no_neocloud_rows(self):
        with open(self.rot, "w") as f:
            json.dump({"as_of": "2026-11-23", "rows": [{"symbol": "AAPL", "mcap": 1e12}]}, f)
        self.assertEqual(self._main(), 1)
        self.assertFalse(os.path.exists(self.out))

    @unittest.skipUnless(NODE, "node is not installed")
    def test_front_end_renders_this_build(self):
        self.assertEqual(self._main(), 0)
        p = subprocess.run([NODE, os.path.join(ROOT, "tests", "company_compute_render.test.js")], capture_output=True, text=True,
                           timeout=120, env=dict(os.environ, COMPUTE_JSON=self.out))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("PASS", p.stdout)
        p = subprocess.run([NODE, os.path.join(ROOT, "tests", "compute_lab_render.test.js")], capture_output=True, text=True,
                           timeout=120, env=dict(os.environ, COMPUTE_JSON=self.out))               # the lab on the lane fixtures
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)



class DownloadsTest(unittest.TestCase):
    """The `downloads` block (brief state/briefs/compute-downloads-seo.md): files read from web/downloads/ at build time."""

    def setUp(self):
        self.d = tempfile.mkdtemp(prefix="bce_dl_")

    def tearDown(self):
        shutil.rmtree(self.d, ignore_errors=True)

    def _pdf(self, name, pages=12, pad=1270913):
        body = b"%PDF-1.3\n" + b"".join(b"%d 0 obj << /Type /Page >> endobj\n" % i for i in range(pages)) + b"2 0 obj << /Type /Pages /Count 99 >>"
        with open(os.path.join(self.d, name), "wb") as f:
            f.write(body + b"x" * max(0, pad - len(body)))

    def test_both_files(self):
        self._pdf("neocloud-ai-compute-economics-2026-11.pdf")
        with open(os.path.join(self.d, "neocloud-ai-compute-economics-2026-11.xlsx"), "wb") as f:
            f.write(b"PK" + b"y" * 37161)
        dl = bce.downloads_block(self.d)
        self.assertEqual(dl["page"], "/research/ai-compute-economics/")
        pdf, xl = dl["items"]
        self.assertEqual((pdf["kind"], pdf["href"], pdf["pages"], pdf["size"], pdf["bytes"]),
                         ("pdf", "downloads/neocloud-ai-compute-economics-2026-11.pdf", 12, "1.2 MB", 1270913))
        self.assertEqual((xl["kind"], xl["fmt"], xl["note"], xl["size"]), ("xlsx", "Excel", "live formulas", "36 KB"))
        self.assertNotIn("pages", xl)
        self.assertRegex(pdf["modified"], r"^\d{4}-\d{2}-\d{2}$")

    def test_missing_excel_is_left_out(self):
        self._pdf("neocloud-ai-compute-economics-2026-11.pdf")
        self.assertEqual([x["kind"] for x in bce.downloads_block(self.d)["items"]], ["pdf"])

    def test_nothing_there(self):
        self.assertEqual(bce.downloads_block(self.d)["items"], [])
        self.assertEqual(bce.downloads_block(os.path.join(self.d, "absent"))["items"], [])

    def test_newest_edition_wins_and_junk_is_ignored(self):
        self._pdf("neocloud-ai-compute-economics-2026-11.pdf")
        self._pdf("neocloud-ai-compute-economics-2027-02.pdf", pages=14, pad=500)
        for junk in ("~$neocloud-ai-compute-economics-2026-11.xlsx", "neocloud-ai-compute-economics-2026-12.xlsx"):
            open(os.path.join(self.d, junk), "wb").close()                    # Excel lock file; an empty file
        it = bce.downloads_block(self.d)["items"]
        self.assertEqual([x["file"] for x in it], ["neocloud-ai-compute-economics-2027-02.pdf"])
        self.assertEqual(it[0]["pages"], 14)
        self.assertEqual(it[0]["size"], "1 KB")

    def test_pdf_page_fallback_to_page_tree_count(self):
        p = os.path.join(self.d, "x.pdf")
        with open(p, "wb") as f:
            f.write(b"%PDF-1.5 /ObjStm ... 1 0 obj << /Type /Pages /Kids [] /Count 7 >> endobj")
        from pathlib import Path
        self.assertEqual(bce.pdf_pages(Path(p)), 7)
        self.assertIsNone(bce.pdf_pages(Path(self.d) / "absent.pdf"))

    def test_build_carries_the_block(self):
        self._pdf("neocloud-ai-compute-economics-2026-11.pdf")
        rot, fund = _rows()
        out = bce.build(_ledger(), rot, fund, "2026-11-23", self.d)
        self.assertEqual(len(out["downloads"]["items"]), 1)
        json.dumps(out, allow_nan=False)
        self.assertIn("downloads", bce.build(_ledger(), rot, fund))         # default folder: web/downloads/


# ═══════════════ 2026-11-27 Inside a gigawatt: component lanes (brief state/briefs/compute-components.md) ═══════════════
import compute_components as cc  # noqa: E402

FIX_ROT = {"NVDA": 4.0e12, "2330.TW": 1.67e12, "000660.KS": 5.5e11, "005930.KS": 8.1e11, "MU": 7.7e11, "ARM": 1.5e11,
           "WDC": 1.0e11, "300308.SZ": 7.6e10, "ANET": 2.0e11, "GEV": 1.9e11, "ENR.DE": 1.0e11, "6501.T": 1.4e11,
           "SU.PA": 1.4e11, "2317.TW": 9.2e10, "CEG": 1.0e11, "0700.HK": 6e11, "SKHY": 5.4e11}


def _fix_rows():
    rot, fund = _rows()
    for s, m in FIX_ROT.items():
        rot[s] = {"symbol": s, "name": s + " Co", "close": 50.0, "mcap": m, "r_1m": -12.345, "r_3m": 7.0, "from_52w_high": -30.0}
        fund[s] = {"fwd_pe": 21.456, "pe": 30.0}
    return rot, fund


class ComponentsMergeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rot, cls.fund = _fix_rows()
        cls.log = cc.Log(echo=False)
        cls.C, cls.M = cc.merge(cc.load_lanes(COMP_FIX, cls.log), cls.rot, cls.fund, cls.log)
        cls.warn = "\n".join(cls.log.items)

    def test_lanes_and_junk(self):
        self.assertEqual([x["lane"] for x in self.M["lanes"]], ["silicon", "memory", "network", "power"])
        self.assertIn("broken.json unreadable", self.warn)
        self.assertEqual(cc.load_lanes(os.path.join(COMP_FIX, "absent")), [])

    def test_same_id_from_two_lanes_merges(self):
        cpu = self.C["cpu"]
        self.assertEqual(cpu["lanes"], ["silicon", "memory"])
        self.assertEqual([p["id"] for p in cpu["parts"]], ["grace", "lpddr5x_sysmem"])
        self.assertAlmostEqual(cpu["per_gw"]["value_bn"], 0.952 + 1.39, places=3)            # component = sum of parts
        self.assertEqual({s["id"] for s in cpu["sliders"]}, {"grace_price", "lpddr_usd_gb"})
        self.assertEqual({p["sym"] for p in cpu["players"]}, {"ARM", "005930.KS"})
        self.assertEqual(cpu["label"], "CPUs")                                                  # the owning lane's label

    def test_lane_per_gw_mismatch_warns_and_parts_win(self):
        self.assertIn("storage: memory states per_gw $3B but its parts sum to $2.000B", self.warn)
        self.assertAlmostEqual(self.C["storage"]["per_gw"]["value_bn"], 2.0)
        self.assertNotIn("network: network states", self.warn)                                 # 2.0 = 1.144 + 0.428 + 0.428

    def test_stubs_keep_the_total_whole(self):
        for cid in ("nvlink", "servers", "cooling", "building", "land_grid"):
            self.assertTrue(self.C[cid]["stub"], cid)
        self.assertEqual(self.C["nvlink"]["per_gw"]["value_bn"], 2.0)
        self.assertEqual(self.M["missing"], ["nvlink", "servers", "cooling", "building", "land_grid"])
        cap = [c for c in self.C.values() if c["capex"]]
        self.assertAlmostEqual(self.M["total_bn"], sum(c["per_gw"]["value_bn"] for c in cap), places=3)
        self.assertAlmostEqual(sum(c["share"] for c in cap), 1.0, places=3)
        self.assertEqual(self.M["order"][:7], ["gpu", "hbm", "cpu", "nvlink", "servers", "network", "storage"])
        self.assertEqual(self.M["order"][-1], "electricity")

    def test_electricity_is_kept_and_not_capex(self):
        e = self.C["electricity"]
        self.assertFalse(e["capex"])
        self.assertEqual(e["kind"], "opex")
        self.assertEqual(e["per_year"]["value_bn"], 0.79)
        self.assertEqual(e["sliders"][0]["id"], "elec_usd_mwh")
        self.assertEqual(e["sliders"][0]["qty_per_gw"], 9855000)
        self.assertNotIn("electricity", [c for c in self.C if self.C[c]["capex"]])
        self.assertEqual(self.M["gaps"], [{"lane": "power", "text": "Bloom $/kW not disclosed"}])

    def test_tradingview_forms_map_to_cockpit_symbols(self):
        rot = self.rot
        for tv, sym in (("000660.KS", "000660.KS"), ("KRX:000660", "000660.KS"), ("6501.T", "6501.T"), ("TSE:6501", "6501.T"),
                        ("ENR.DE", "ENR.DE"), ("XETR:ENR", "ENR.DE"), ("2317.TW", "2317.TW"), ("TWSE:2317", "2317.TW"),
                        ("SU.PA", "SU.PA"), ("EURONEXT:SU", "SU.PA"), ("300308.SZ", "300308.SZ"), ("SZSE:300308", "300308.SZ"),
                        ("NASDAQ:NVDA", "NVDA"), ("mu", "MU"), ("HKEX:700", "0700.HK"), ("700.HK", "0700.HK")):
            self.assertEqual(cc.cockpit_symbol(tv, rot), (sym, True), tv)
        self.assertEqual(cc.cockpit_symbol("NOTREAL.XX", rot), ("NOTREAL.XX", False))
        self.assertEqual(cc.cockpit_symbol("", rot), ("", False))

    def test_players_enriched_and_deduped(self):
        hbm = {p["sym"]: p for p in self.C["hbm"]["players"]}
        self.assertEqual(set(hbm), {"000660.KS", "MU", "NOTREAL.XX"})                             # KRX:000660 + 000660.KS = one row
        sk = hbm["000660.KS"]
        self.assertTrue(sk["in_universe"])
        self.assertEqual(sk["role"], "HBM leader · HBM4 supplier")
        self.assertEqual(sk["live"], {"close": 50.0, "mcap_b": 550.0, "r_1m": -12.35, "r_3m": 7.0, "from_52w_high": -30.0, "fwd_pe": 21.46})
        self.assertFalse(hbm["NOTREAL.XX"]["in_universe"])
        self.assertNotIn("live", hbm["NOTREAL.XX"])
        self.assertIn("NOTREAL.XX (Not Listed Here) has no cockpit row", self.warn)
        self.assertEqual([p["sym"] for p in self.C["hbm"]["players"]], ["MU", "000660.KS", "NOTREAL.XX"])  # mcap order, unpriced last
        pw = {p["sym"] for p in self.C["power"]["players"]}
        self.assertEqual(pw, {"GEV", "ENR.DE", "6501.T", "SU.PA", "2317.TW"})
        self.assertTrue(all(p["in_universe"] for p in self.C["power"]["players"]))

    def test_price_rows_need_date_and_tag(self):
        items = [p["item"] for p in self.C["gpu"]["prices"]]
        self.assertNotIn("No date row", items)
        self.assertNotIn("No tag row", items)
        self.assertIn("Nvidia gross margin", items)
        self.assertEqual([p["date"] for p in self.C["power"]["prices"]], ["2026-10-22", "2026-04", "2026", "2024-01"])
        for c in self.C.values():
            for p in c["prices"]:
                self.assertTrue(p["date"] and p["tag"] in "RGPAE", p)

    def test_text_guards(self):
        g = self.C["gpu"]
        rack = next(p for p in g["prices"] if p["item"] == "GB300 rack BOM")
        self.assertEqual(rack["note"], "analyst via Tom's Hardware")                               # sell-side firm not named
        street = next(p for p in g["prices"] if p["item"] == "Street price per GPU")
        self.assertEqual(street["src"], "")                                                        # Yahoo link dropped
        self.assertEqual(g["notes"], ["One-line fact."])                                           # valuation wording dropped
        nv = next(p for p in g["players"] if p["sym"] == "NVDA")
        self.assertEqual(nv["role"], "Supplies GB300 racks")
        net = self.C["network"]
        self.assertEqual(next(p for p in net["players"] if p["sym"] == "300308.SZ")["role"], "Supplies 800G/1.6T optics to Nvidia")
        self.assertEqual(next(p for p in net["players"] if p["sym"] == "ANET")["role"], "")
        self.assertEqual(net["prices"][0]["src"], "")                                              # file:// link dropped
        self.assertNotIn("Jefferies", json.dumps(self.C))
        self.assertEqual(next(p for p in g["players"] if p["sym"] == "2330.TW")["share"], "")      # "n/a" blanked
        blob = json.dumps(self.C).lower()
        for w in ("price target", "upside", "consensus", "yahoo", "/users/", "file://"):
            self.assertNotIn(w, blob, w)

    def test_slider_modes(self):
        g = {s["id"]: s for s in self.C["gpu"]["sliders"]}
        self.assertEqual(g["gpu_price"]["mode"], "total")                                          # sets the block; margin = residual
        self.assertEqual(g["cowos_wafer_usd"]["mode"], "price")
        self.assertNotIn("ghost", g)
        self.assertIn("slider ghost points at unknown part", self.warn)
        n = {s["id"]: s for s in self.C["network"]["sliders"]}
        self.assertEqual(n["tx_per_gpu"]["mode"], "qty")
        self.assertEqual(n["tx_per_gpu"]["scales"], ["optics_800g", "optics_1p6t"])
        self.assertNotIn("formula", n["opt800_usd"])
        self.assertEqual(self.C["network"]["extra"]["cpo_alternative"]["usd_saved_bn"], 0.33)
        tr = self.C["hbm"]["trends"][0]
        self.assertEqual([p[0] for p in tr["points"]], ["2024-11", "2025-11", "2026-11"])           # sorted, junk point dropped
        self.assertNotIn("lane", tr)

    def test_ranges(self):
        cpu = self.C["cpu"]["per_gw"]
        self.assertAlmostEqual(cpu["low_bn"], 0.8 * 0.952 / 1.0 + 1.0, places=3)                    # silicon's range rescaled to its parts
        self.assertGreaterEqual(cpu["high_bn"], cpu["value_bn"])
        st = self.C["storage"]["per_gw"]
        self.assertLessEqual(st["low_bn"], st["value_bn"])
        self.assertLessEqual(st["value_bn"], st["high_bn"])

    def test_build_carries_components(self):
        out = bce.build(_ledger(), self.rot, self.fund, "2026-11-23", comp_dir=COMP_FIX)
        self.assertEqual(set(out["components"]), set(self.C))
        self.assertEqual(out["components_meta"]["total_bn"], self.M["total_bn"])
        json.dumps(out, allow_nan=False)
        bare = bce.build(_ledger(), self.rot, self.fund, "2026-11-23")                              # no folder given: empty block
        self.assertEqual((bare["components"], bare["components_meta"]), ({}, {}))

    @unittest.skipUnless(os.path.exists("/usr/bin/python3"), "no system python")
    def test_python39_safe(self):
        for f in ("compute_components.py", "build_compute_econ.py"):
            p = subprocess.run(["/usr/bin/python3", "-m", "py_compile", os.path.join(ROOT, "pipeline", f)], capture_output=True, text=True, timeout=60)
            self.assertEqual(p.returncode, 0, p.stderr)


@unittest.skipUnless(os.path.isdir(COMP_REAL) and any(f.endswith(".json") for f in os.listdir(COMP_REAL)), "no lane files yet")
class RealLanesTest(unittest.TestCase):
    """Whatever research-lane files exist today merge cleanly: blocks = sum of parts, sliders point at parts, dated prices."""

    def test_real_files_merge(self):
        rot, fund = _fix_rows()
        log = cc.Log(echo=False)
        C, M = cc.merge(cc.load_lanes(COMP_REAL, log), rot, fund, log)
        self.assertTrue(M["lanes"])
        for cid, c in C.items():
            pids = {p["id"] for p in c["parts"]}
            if c["capex"] and not c.get("stub"):
                self.assertAlmostEqual(c["per_gw"]["value_bn"], sum(p["value_bn"] for p in c["parts"]), places=2, msg=cid)
                self.assertLessEqual(c["per_gw"]["low_bn"], c["per_gw"]["value_bn"] + 1e-9, cid)
            for s in c["sliders"]:
                self.assertTrue(cid == "electricity" or s["part"] in pids, (cid, s["id"]))
                self.assertLessEqual(s["min"], s["default"])
                self.assertLessEqual(s["default"], s["max"])
            for p in c["prices"]:
                self.assertTrue(p["date"] and p["tag"], (cid, p["item"]))
        self.assertGreater(M["total_bn"], 30)
        self.assertLess(M["total_bn"], 70)
        blob = json.dumps(C).lower()
        for w in ("price target", "fair value", "upside", "yahoo", "/users/"):
            self.assertNotIn(w, blob, w)


if __name__ == "__main__":
    unittest.main()
