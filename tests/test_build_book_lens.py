"""Tests for pipeline/build_book_lens.py and the privacy contract of web/book_lens.{js,css} — synthetic data only."""
import datetime as dt
import io
import json
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import build_book_lens as bl  # noqa: E402

NOW = dt.datetime(2026, 10, 19, 3, 0, tzinfo=dt.timezone.utc)      # Mon 19 Oct 11:00 SGT
STRIP_BP = 'rsync -a \\\n  --exclude \'data/book.json\' \\\n  "$SRC"/ "$OUT"/\nrm -f "$OUT/data/book.json"\n'
STRIP_ST = "HELD_DATA=(alerts_feed.json book.json)\n"


def boards(**over):
    b = {
        "rot": {
            "AAA": {"symbol": "AAA", "name": "Alpha", "region": "United States", "sector": "Information Technology",
                    "close": 100.0, "r_1m": 10.0, "r_3m": 20.0, "mom_score": 80, "si_decile": 3, "days_to_earnings": 30},
            "BBB": {"symbol": "BBB", "name": "Beta", "region": "United States", "sector": "Financials",
                    "close": 50.0, "r_1m": -5.0, "r_3m": 2.0, "si_decile": 10, "si_dtc": 9.1, "days_to_earnings": 40},
            "0700.HK": {"symbol": "0700.HK", "name": "Tencent", "region": "Hong Kong", "sector": "Communication Services",
                        "close": 400.0, "r_1m": 1.0, "r_3m": 3.0, "days_to_earnings": 60},
        },
        "rot_asof": "2026-10-16",
        "fx_per_usd": {"USD": 1.0, "HKD": 7.8, "SGD": 1.28},
        "region_ccy": {"United States": "USD", "Hong Kong": "HKD"},
        "attr": {"AAA": {"resid_1m": 4.0, "resid_3m": 6.0}, "BBB": {"resid_1m": -3.0}},
        "val": {"AAA": {"hurdle": 12.0, "hurdle_basis": "5y", "req_cagr": 25.0, "vdict": None},
                "BBB": {"hurdle": -5.0, "req_cagr": 3.0, "vdict": "priced_low"}},
        "opt": {"AAA": {"iv30": 40.0, "iv_rank": 60, "exp_move": 7.0}},
        "oi": {},
        "bonds": {"BBB": {"official_l": "BBB-", "implied_l": "BB", "gap": 2, "junk_dist": 1, "down_90": 0, "n": 12}},
        "earn_moves": {"AAA": {"report_date": "2026-10-22", "reaction_date": "2026-10-23", "session": "after_close",
                               "exp_move_model_pct": 6.0, "implied_move_pct": 8.0}},
        "earn_cal": {},
    }
    b.update(over)
    b["universe"] = set(b["rot"])
    return b


def book(**over):
    d = {
        "as_of": "2026-10-19T02:55:00Z", "source": "ibkr", "base_ccy": "SGD",
        "account": {"net_liq": 100000.0, "cash": -20000.0, "maint_margin": 40000.0, "excess_liq": 30000.0},
        "fx": {"USD": 1.28, "HKD": 0.164, "SGD": 1.0}, "cash_by_ccy": {"USD": -15625.0},
        "positions": [
            {"symbol": "AAA", "cockpit_symbol": "AAA", "candidates": ["AAA"], "sec_type": "STK", "currency": "USD",
             "qty": 400, "avg_cost": 80.0, "market_value": 40000.0, "unrealized_pnl": 8000.0},
            {"symbol": "BBB", "cockpit_symbol": "BBB", "candidates": ["BBB"], "sec_type": "STK", "currency": "USD",
             "qty": 300, "avg_cost": 60.0, "market_value": 15000.0, "unrealized_pnl": -3000.0},
            {"symbol": "700", "cockpit_symbol": "0700.HK", "candidates": ["0700.HK"], "sec_type": "STK",
             "currency": "HKD", "qty": 100, "avg_cost": 380.0, "market_value": 40000.0, "unrealized_pnl": 2000.0},
        ],
        "notes": [],
    }
    d.update(over)
    return d


class Build(unittest.TestCase):
    def test_weights_fx_and_verdict_first(self):
        doc = bl.build(book(), boards(), now=NOW)
        w = {r["sym"]: r["w"] for r in doc["rows"]}
        self.assertAlmostEqual(w["AAA"], 51.2, places=1)          # 40000 USD x 1.28 / 100000 SGD
        self.assertAlmostEqual(w["BBB"], 19.2, places=1)
        self.assertAlmostEqual(w["0700.HK"], 6.56, places=1)      # 40000 HKD x 0.164
        self.assertTrue(doc["private"])
        self.assertTrue(doc["verdict"].startswith("Biggest risk: AAA reports Thu 22 Oct"))
        self.assertEqual(doc["tone"], "red")
        kinds = [r["kind"] for r in doc["risks"]]
        self.assertEqual(kinds[:4], ["earnings", "si10", "capital", "concentration"])
        self.assertIn("credit", kinds)
        self.assertEqual([r["rank"] for r in doc["risks"]], list(range(1, len(kinds) + 1)))
        earn = doc["risks"][0]
        self.assertIn("in 3 d", earn["detail"])
        self.assertIn("≈ ±4.1% of net liq at the implied move", earn["detail"])
        s = doc["stats"]
        self.assertEqual(s["n_earn_10d"], 1)
        self.assertEqual(s["n_si_9_10"], 1)
        self.assertEqual(s["n_si10"], 1)
        self.assertEqual(s["top1_sym"], "AAA")
        self.assertAlmostEqual(s["cash_pct"], -20.0)
        self.assertEqual(s["n_unmatched"], 0)
        aaa = next(r for r in doc["rows"] if r["sym"] == "AAA")
        self.assertEqual((aaa["own_1m"], aaa["hurdle"], aaa["iv30"], aaa["earn_in"]), (4.0, 12.0, 40.0, 3))
        self.assertAlmostEqual(aaa["upnl_pct"], 25.0)
        self.assertEqual(doc["exposure"]["market"][0]["k"], "United States")
        ccy = {e["k"]: e for e in doc["exposure"]["currency"]}
        self.assertAlmostEqual(ccy["USD"]["cash"], -20.0)

    def test_leverage_row_when_on_margin(self):
        b = book(account={"net_liq": 50000.0, "cash": -45000.0, "maint_margin": 40000.0, "excess_liq": 4000.0})
        doc = bl.build(b, boards(), now=NOW)
        lev = [r for r in doc["risks"] if r["kind"] == "leverage"]
        self.assertEqual(len(lev), 1)
        self.assertEqual(lev[0]["sev"], "red")                    # cushion 8% of net liq
        self.assertIn("on margin", doc["verdict"])

    def test_hurdle_weighting_covers_only_names_with_a_value(self):
        doc = bl.build(book(), boards(), now=NOW)
        s = doc["stats"]
        # AAA 51.2 x 12 + BBB 19.2 x -5 over 70.4 (Tencent has no Capital row)
        self.assertAlmostEqual(s["w_hurdle"], (51.2 * 12 - 19.2 * 5) / 70.4, places=1)
        self.assertEqual(s["hurdle_cov_pct"], 91)

    def test_unmatched_symbol_is_kept_and_noted(self):
        b = book()
        b["positions"].append({"symbol": "ZZZ", "cockpit_symbol": "ZZZ", "candidates": ["ZZZ"], "sec_type": "STK",
                               "currency": "USD", "qty": 1, "market_value": 10.0})
        doc = bl.build(b, boards(), now=NOW)
        self.assertEqual(doc["stats"]["n_unmatched"], 1)
        self.assertTrue(any("not on any board" in n for n in doc["notes"]))

    def test_option_row_maps_to_underlying_and_expiry_risk(self):
        b = book()
        b["positions"].append({"symbol": "AAA", "cockpit_symbol": "AAA", "candidates": ["AAA"], "sec_type": "OPT",
                               "currency": "USD", "qty": -2, "multiplier": 100, "market_value": -500.0,
                               "expiry": "2026-10-23", "strike": 110.0, "right": "C"})
        with mock.patch.object(bl, "chain_deltas", return_value=({("AAA", "2026-10-23", 110.0, "C"): 0.35}, "2026-10-16")):
            doc = bl.build(b, boards(), now=NOW)
        o = next(r for r in doc["rows"] if r["kind"] == "OPT")
        self.assertEqual(o["sym"], "AAA")
        self.assertEqual(o["label"], "AAA 23 Oct 26 110C")
        self.assertEqual(o["opt"]["dte"], 4)
        self.assertEqual(o["opt"]["delta"], 0.35)
        self.assertEqual(doc["options"]["underlyings"][0]["delta_shares"], -70.0)
        self.assertIsNone(doc["options"]["gamma"])
        self.assertIn("expiry", [r["kind"] for r in doc["risks"]])

    def test_broad_book_folds_each_kind_after_four_rows(self):
        rot = {f"N{i}": {"symbol": f"N{i}", "region": "United States", "sector": "Industrials", "close": 10.0,
                         "r_1m": 1.0, "si_decile": 10 if i < 6 else 2, "days_to_earnings": 5} for i in range(12)}
        b = boards(rot=rot, val={}, attr={}, opt={}, bonds={}, earn_moves={})
        bk = book(positions=[{"symbol": s, "cockpit_symbol": s, "candidates": [s], "sec_type": "STK", "currency": "USD",
                              "qty": 10, "market_value": 1000.0 * (i + 1)} for i, s in enumerate(rot)])
        doc = bl.build(bk, b, now=NOW)
        kinds = [r["kind"] for r in doc["risks"]]
        self.assertEqual(kinds.count("earnings"), 5)                      # 4 rows + one "+8 more" row
        self.assertEqual(kinds.count("si10"), 5)                          # 4 rows + "+2 more"
        more = [r for r in doc["risks"] if r.get("more")]
        self.assertEqual(sorted(r["more"] for r in more), [2, 8])
        self.assertIsNone(more[0]["sym"])
        self.assertEqual(doc["risks"][0]["sym"], "N11")                   # heaviest name first inside the kind

    def test_earnings_source_priority(self):
        today = dt.date(2026, 10, 19)
        b = boards(earn_cal={"BBB": {"s": "BBB", "d": "2026-10-25", "b": "tv"}})
        self.assertEqual(bl.next_report("AAA", b, today)[1], "M-026 model (shadow)")
        self.assertEqual(bl.next_report("BBB", b, today)[0], dt.date(2026, 10, 25))
        d, basis, _ = bl.next_report("0700.HK", b, today)               # tape: 16 Oct + 60 d
        self.assertEqual((d, basis), (dt.date(2026, 12, 15), "tape"))

    def test_paper_standin_equal_weight(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "paper.json").write_text(json.dumps({"as_of": "2026-10-16", "rows": [{"symbol": "AAA"}, {"symbol": "BBB"}]}))
            sb = bl.paper_standin(Path(d))
        doc = bl.build(sb, boards(), now=NOW)
        self.assertEqual(doc["source"], "paper_standin")
        self.assertEqual(sorted(r["w"] for r in doc["rows"]), [50.0, 50.0])
        self.assertIn("STAND-IN", doc["verdict"])


class Privacy(unittest.TestCase):
    def test_strip_detection(self):
        with tempfile.TemporaryDirectory() as d:
            bp, st = Path(d) / "build_public.sh", Path(d) / "stage_public_data.sh"
            bp.write_text("# book.json is private\nrsync -a \"$SRC\"/ \"$OUT\"/\n")
            st.write_text("HELD_DATA=(alerts_feed.json)\n")
            ok, missing = bl.public_strip_ready(bp, st)
            self.assertFalse(ok)
            self.assertEqual(len(missing), 2)                           # a comment mentioning book.json is not a strip
            bp.write_text(STRIP_BP)
            st.write_text(STRIP_ST)
            self.assertEqual(bl.public_strip_ready(bp, st), (True, []))

    def _run_main(self, d, strip, argv):
        d = Path(d)
        (d / "web" / "data").mkdir(parents=True)
        (d / "data").mkdir()
        (d / "data" / "book_positions.json").write_text(json.dumps(book()))
        (d / "web" / "data" / "book.json").write_text("{}")             # a stale copy from an earlier preview
        bp, st = d / "build_public.sh", d / "stage_public_data.sh"
        bp.write_text(STRIP_BP if strip else "rsync -a \"$SRC\"/ \"$OUT\"/\n")
        st.write_text(STRIP_ST if strip else "HELD_DATA=(alerts_feed.json)\n")
        buf = io.StringIO()
        with mock.patch.object(bl, "BOOK_IN", d / "data" / "book_positions.json"), \
             mock.patch.object(bl, "OUT_WEB", d / "web" / "data" / "book.json"), \
             mock.patch.object(bl, "OUT_PRIVATE", d / "data" / "book_lens.json"), \
             mock.patch.object(bl, "BUILD_PUBLIC", bp), mock.patch.object(bl, "STAGE_PUBLIC", st), \
             mock.patch.object(bl, "load_boards", return_value=boards()), redirect_stdout(buf):
            rc = bl.main(argv)
        return rc, buf.getvalue(), d

    def test_main_holds_back_web_copy_until_the_public_build_strips_it(self):
        with tempfile.TemporaryDirectory() as d:
            rc, out, root = self._run_main(d, strip=False, argv=[])
            self.assertEqual(rc, 0)
            self.assertFalse((root / "web" / "data" / "book.json").exists())   # fail closed: stale copy removed
            self.assertTrue((root / "data" / "book_lens.json").exists())
            self.assertIn("HELD BACK", out)
            for s in ("AAA", "BBB", "0700", "100000"):
                self.assertNotIn(s, out)                                   # counts only on stdout

    def test_main_writes_web_copy_when_stripped_or_preview(self):
        for strip, argv in ((True, []), (False, ["--preview"])):
            with tempfile.TemporaryDirectory() as d:
                rc, out, root = self._run_main(d, strip=strip, argv=argv)
                doc = json.loads((root / "web" / "data" / "book.json").read_text())
                self.assertTrue(doc["private"])
                self.assertEqual(len(doc["rows"]), 3)

    def test_js_never_runs_off_localhost_and_css_is_tokens_only(self):
        js = (ROOT / "web" / "book_lens.js").read_text()
        guard = js.index("if (!LOCAL) return;")
        self.assertLess(guard, js.index("fetch("))
        self.assertLess(guard, js.index("createElement"))
        css = (ROOT / "web" / "book_lens.css").read_text()
        code = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
        self.assertEqual(re.findall(r"#[0-9a-fA-F]{3,8}\b", code), [])        # colours come from tokens only


if __name__ == "__main__":
    unittest.main()
