"""Debt totals from SEC tags, checked against TradingView (2026-11-30). Every case is a real filer's numbers ($M).

What was live before: IBM's and ICE's current debt at double, JBS's at $25B for $1.4B, Ford "No borrowings tagged" for
$162B, T-Mobile "Owes $6.3B" for $86B.

    python3 -m pytest -q tests/test_build_debt_totals.py
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import build_debt as D  # noqa: E402

M = 1e6
LTD, NC, LC = "LongTermDebt", "LongTermDebtNoncurrent", "LongTermDebtCurrent"
LC2, STB, CP, DC = "LongTermDebtAndCapitalLeaseObligationsCurrent", "ShortTermBorrowings", "CommercialPaper", "DebtCurrent"
OC, FC, OP, FIN = ("OperatingLeaseLiabilityCurrent", "FinanceLeaseLiabilityCurrent", "OperatingLeaseLiability",
                   "FinanceLeaseLiability")


def run(tags, std=None, debt=None):
    r = D.totals_from({k: v * M for k, v in tags.items()}, None if std is None and debt is None else
                      {"std": None if std is None else std * M, "debt": None if debt is None else debt * M})
    return {k: (round(v / M, 1) if isinstance(v, float) else v) for k, v in r.items()}


class OverlappingTags(unittest.TestCase):
    """needs no TradingView line"""

    def test_one_balance_sheet_line_under_two_tags_counts_once(self):
        ibm = run({STB: 7013.0, LC2: 7009.0, NC: 56804.0})
        self.assertEqual((ibm["cur"], ibm["debt"]), (7013.0, 63817.0))                # was 14,022 and 70,826
        ice = run({LC: 2959.0, STB: 2959.0, NC: 20345.0, "DebtLongtermAndShorttermCombinedAmount": 23304.0})
        self.assertEqual((ice["cur"], ice["debt"]), (2959.0, 23304.0))
        gww = run({LC: 227.0, NC: 2458.0, LTD: 2685.0, CP: 225.0})                   # current maturities are its paper
        self.assertEqual((gww["cur"], gww["debt"]), (227.0, 2685.0))

    def test_a_short_term_line_that_already_holds_paper_and_notes(self):
        adi = run({LC: 1343.0, CP: 340.0, STB: 1681.0, NC: 9744.0})
        self.assertEqual((adi["cur"], adi["debt"]), (1681.0, 11425.0))

    def test_a_current_tag_that_is_the_total(self):
        jbs = run({STB: 1421.4, LTD: 22187.0, LC: 23608.4})
        self.assertEqual((jbs["cur"], jbs["lt"], jbs["debt"]), (1421.4, 22187.0, 23608.4))

    def test_different_lines_are_still_added(self):                                   # 101 of 104 such filers tie out
        hd = run({LC: 3945.0, CP: 5609.0, NC: 42929.0})
        self.assertEqual((hd["cur"], hd["debt"], hd["cp"]), (9554.0, 52483.0, 5609.0))

    def test_paper_above_all_current_debt_is_the_programme_size(self):
        self.assertIsNone(run({DC: 999.0, CP: 2000.0, NC: 9979.0})["cp"])             # NXP
        self.assertEqual(run({DC: 707.0, CP: 702.0, NC: 2100.0})["cp"], 702.0)        # ITT

    def test_nothing_tagged(self):
        r = run({})
        self.assertEqual((r["debt"], r["cur"], r["lt"], r["src"], r["chk"]), (None, None, None, None, False))


class CheckedAgainstTradingView(unittest.TestCase):
    def test_a_larger_tag_that_fits_wins(self):                                       # Parker: DebtCurrent leaves out its paper
        ph = run({DC: 1906.0, LC2: 4744.0, CP: 2800.0, NC: 12734.0, OC: 49.0, FC: 6.0, OP: 213.0, FIN: 92.0}, 4744.0, 17478.0)
        self.assertEqual((ph["cur"], ph["debt"], ph["cp"], ph["src"]), (4744.0, 17478.0, 2800.0, "tags"))

    def test_a_misused_current_tag_is_long_term_debt(self):
        cbl = run({LC: 1981.9, LTD: 2025.5}, 202.6, 2025.5)
        self.assertEqual((cbl["cur"], cbl["debt"], cbl["lt"], cbl["src"]), (202.6, 2025.5, 1822.9, "TradingView"))
        neog = run({LC2: 780.0, NC: 774.2, OC: 5.0, OP: 19.0}, 0.0, 774.2)            # 780 is its total principal
        self.assertEqual((neog["cur"], neog["debt"]), (0.0, 774.2))
        frmi = run({DC: 958.4, LTD: 958.4, OP: 58.0}, 0.6, 1016.0)
        self.assertEqual(frmi["debt"], 958.4)                                         # was 1,917
        sndx = run({DC: 344.1, LC: 350.0, OP: 2.0}, 1.0, 590.0)
        self.assertEqual((sndx["cur"] < 1.1, sndx["debt"]), (True, 344.1))

    def test_names_that_say_short_term_are_kept(self):
        self.assertEqual(run({CP: 474.6}, 1.0, 6408.0)["cur"], 474.6)                 # HASI's green paper
        amzn = run({LC: 6827.0, STB: 380.0, NC: 60000.0, OC: 14093.0, FC: 1866.0, OP: 90000.0, FIN: 4000.0}, 22786.0, 165000.0)
        self.assertEqual(amzn["cur"], 7207.0)                                         # $380M sits in accrued expenses

    def test_tradingview_lines_that_count_every_lease_still_fit(self):                # Danaher: 3,394 − all 1,300 = 2,094
        dhr = run({DC: 2094.0, NC: 24388.0, OC: 199.0, OP: 1300.0}, 3394.0, 27782.0)
        self.assertEqual((dhr["cur"], dhr["debt"]), (2094.0, 26482.0))

    def test_a_part_tagged_current_line_takes_tradingviews(self):
        adsk = run({STB: 993.0, LTD: 3476.0, OC: 53.0, OP: 251.0}, 1545.0, 4703.0)    # 499 of notes due sit in the 3,476
        self.assertEqual((adsk["cur"], adsk["debt"], adsk["lt"]), (1492.0, 4469.0, 2977.0))
        psa = run({CP: 200.0, LTD: 11992.0}, 850.0, 12192.0)
        self.assertEqual((psa["cur"], psa["debt"], psa["lt"]), (850.0, 12192.0, 11342.0))

    def test_borrowing_the_tags_miss_needs_room_in_the_total(self):
        tags = {LC: 297.6, NC: 2069.6, OC: 116.0, OP: 2510.0}
        pag = run(tags, 4675.6, 9139.2)                                               # floor plans: 4,262 in both lines
        self.assertEqual((pag["cur"], pag["debt"], pag["src"], pag["dsrc"]), (4559.6, 6629.2, "TradingView", "TradingView"))
        no_room = run(tags, 4675.6, 4877.2)
        self.assertEqual((no_room["cur"], no_room["debt"]), (297.6, 2367.2))

    def test_a_long_term_tag_that_already_holds_the_paper(self):
        vmrk = run({CP: 1021.3, LTD: 17002.0}, 1828.3, 16396.0)                       # 13,941 + 2,039 + 1,021 = 17,001
        self.assertEqual((vmrk["cur"], vmrk["debt"]), (1828.3, 17002.0))
        cpt = run({CP: 600.0, LTD: 4228.3, OP: 25.0}, 500.0, 4253.0)                  # 600 is the programme's size
        self.assertEqual((cpt["debt"], cpt["cp"]), (4228.3, None))
        self.assertAlmostEqual(cpt["cur"], 500.0, delta=6)

    def test_no_long_term_tag_means_the_tags_make_no_total(self):
        tmus = run({DC: 6343.0, OC: 4000.0, FC: 802.0, OP: 30185.0, FIN: 2270.0}, 11145.0, 118040.0)
        self.assertEqual((tmus["cur"], tmus["debt"], tmus["dsrc"]), (6343.0, 85585.0, "TradingView"))
        ford = run({OC: 600.0, FC: 87.0, OP: 2402.0, FIN: 890.0}, 53864.0, 165433.0)
        self.assertEqual((ford["cur"], ford["debt"], ford["line"], ford["tagged"]), (None, 162141.0, 53177.0, None))
        gm = run({OC: 266.0, "OperatingLeaseLiabilityNoncurrent": 1035.0}, 43468.0, 128743.0)   # leases in two parts
        self.assertEqual((gm["debt"], gm["lease_in"], gm["line"]), (127442.0, False, 43202.0))
        cat = run({}, 13035.0, 45201.0)                                               # tags neither debt nor leases
        self.assertEqual((cat["debt"], cat["lease_in"]), (45201.0, True))
        self.assertEqual(run({STB: 10.0}, 10.0, 900.0)["debt"], 10.0)                 # some debt tagged, no leases: 900 may be leases

    def test_a_total_without_a_short_term_line_still_completes_it(self):              # Deere, matched to an earlier quarter
        de = run({CP: 17115.0, OP: 344.0, FIN: 112.0}, None, 64180.0)
        self.assertEqual((de["cur"], de["debt"], de["chk"]), (17115.0, 63724.0, False))


class Lines(unittest.TestCase):
    ROW = {"qe": "2026-10-31", "fye": "2025-12-31", "cur": "USD", "q": {"debt": [15.0, 14.0, 13.0]}, "y": {"debt": [12.0]},
           "s": {"fq": {"std": 5.0, "ltd": 10.0}, "fy": {"std": 4.0, "ltd": 8.0}}}

    def test_the_line_for_the_filings_own_date_is_used(self):
        with tempfile.TemporaryDirectory() as d:
            (Path(d) / "0a.json").write_text(json.dumps({"X": self.ROW, "Y": {"qe": "2026-09-30"}}))
            (Path(d) / "_none.json").write_text("{}")
            rows = D.tv_lines(d)
        self.assertEqual(set(rows), {"X"})
        at = lambda asof, ccy="USD": D.tv_at(rows["X"], asof, ccy)                    # noqa: E731
        self.assertEqual(at("2026-10-25"), {"std": 5.0, "debt": 15.0})
        self.assertEqual(at("2025-12-31"), {"std": 4.0, "debt": 12.0})                # annual filers: the year-end line
        self.assertEqual(at("2026-08-02"), {"std": None, "debt": 14.0})               # an earlier quarter: its total only
        self.assertIsNone(at("2026-10-25", "CAD"))
        self.assertIsNone(at("2026-06-15"))
        self.assertIsNone(D.tv_at(None, "2026-10-25", "USD"))

    def test_banks_are_never_checked(self):                                           # their short-term line is mostly repo
        tv = {"ccy": "USD", "at": [("2026-09-30", 774731 * M, 1272556 * M)]}
        snap = {"asof": "2026-09-30", "v": {STB: 71339 * M, LTD: 400000 * M, OP: 9437 * M}, "accn": None}
        bank = D.make_record("JPM", 1, {"name": "JPM", "sector": "Financials"}, snap, None, [], None, None, tv)
        self.assertEqual((bank["tot"]["cur_m"], bank["tot"].get("cur_src"), bank["tot"].get("chk")), (71339.0, None, None))
        other = D.make_record("X", 1, {"name": "X", "sector": "Retail Trade"}, snap, None, [], None, None, tv)
        self.assertEqual(other["tot"]["chk"], 1)


class Verdict(unittest.TestCase):
    def test_overlapping_lines_are_not_drawn_as_a_split(self):                        # Realty Income: 56 lines add to $55B
        rec = {"ccy": "USD", "tot": {"debt_m": 32852.8}, "inst": [{"type": "senior_notes", "carry_m": 30000.0},
                                                                  {"type": "senior_notes", "carry_m": 21700.0}]}
        self.assertTrue(D.verdict(rec).startswith("Owes $32.9B"))
        self.assertNotIn("bonds", D.verdict(rec))

    def test_the_card_names_what_is_due_when_only_tradingview_has_it(self):
        v = D.verdict({"ccy": "USD", "tot": {"debt_m": 162141.0, "cur_tv_m": 53177.0, "cash_m": 22300.0}})
        self.assertIn("$53.2B due within 12 months", v)


if __name__ == "__main__":
    unittest.main()
