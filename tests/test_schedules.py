"""Payment schedules (pipeline/schedules.py): a 10-Q table opens with a part-year row, so its first row is not 12 months.

Pins the 2026-11-30 bug with the real filings: the part-year row was dropped and every year labelled one early.
    python3 -m pytest -q tests/test_schedules.py
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import schedules as S  # noqa: E402


class RealFilings(unittest.TestCase):
    def test_dell_10q_jul_2026(self):
        p = S.parts("2026-07-31", 5351, [4489, 3651, 3942, 1773, None], 14000, 1)
        self.assertEqual([x["lab"] for x in p], ["rest of FY27", "FY28", "FY29", "FY30", "FY31", "later"])
        self.assertEqual((p[0]["m0"], p[0]["m1"]), (0, 6))          # to the end of January
        self.assertAlmostEqual(S.due(p, 0, 12), 5351 + 4489 / 2)     # was 4,489 (FY28 alone)
        self.assertAlmostEqual(S.due(p, 0, 24), 5351 + 4489 + 3651 / 2)

    def test_52_week_year_end_and_calendar_year(self):
        csco = S.parts("2026-10-24", 2002, [1000, 2500, 1000, 2500, None], 13000, 7)
        self.assertEqual([x["lab"] for x in csco][:2], ["rest of FY27", "FY28"])
        ibm = S.parts("2026-09-30", 359, [6732, 6036, 5614, 5706, None], 30000, 12)
        self.assertEqual([x["lab"] for x in ibm][:2], ["rest of 2026", "2027"])
        self.assertAlmostEqual(S.due(ibm, 0, 12), 359 + 6732 * 9 / 12)

    def test_remainder_used_as_year_one(self):                       # OPTU, CCI: no YearOne tag, the remainder is year one
        p = S.parts("2026-09-30", 111, [None, 2238, 2590, 900, 700], 5000, 12)
        self.assertEqual([x["lab"] for x in p], ["rest of 2026", "2027", "2028", "2029", "2030", "later"])

    def test_fiscal_year_end_on_the_first_days_of_the_next_month(self):
        self.assertTrue(S.is_year_end("2026-02-01", 1))              # a Saturday year end near 31 January
        self.assertEqual(str(S.next_fye("2026-02-01", 1)), "2027-01-31")


class Shifting(unittest.TestCase):
    def setUp(self):
        self.k = S.parts("2025-12-31", None, [1200, 2400, 600, 600, 600], 4000, 12)

    def test_a_december_10k_read_nine_months_later(self):
        self.assertAlmostEqual(S.due(self.k, 0, 12), 1200)
        self.assertAlmostEqual(S.due(self.k, 9, 12), 300 + 1800)     # a quarter of 2026 and nine months of 2027
        self.assertAlmostEqual(S.due(self.k, 9, 24), 300 + 2400 + 450)

    def test_buckets_always_add_back_to_what_is_still_owed(self):
        for shift in (0, 3, 9, 12):
            self.assertAlmostEqual(sum(v for _, v in S.buckets(self.k, shift)), S.remaining(self.k, shift))

    def test_a_window_reaching_the_undated_row_is_unknown_not_zero(self):
        short = S.parts("2026-09-30", None, [100, None, None, None, None], 900, 12)
        self.assertEqual(S.due(short, 0, 12), 100)
        self.assertIsNone(S.due(short, 0, 24))                       # the other 900 has no date

    def test_window_bounds_a_lump_inside_one_row(self):               # Domino's, 10-K Dec-2025 read in Sep-2026
        dpz = S.parts("2025-12-28", None, [6.1, 1324.4, 831.2, 653.0, 505.3], 1522.8, 12)
        lo, even, hi = S.window(dpz, 8, 12)
        self.assertAlmostEqual(lo, 6.1 * 4 / 12)                      # only what is left of 2026 is certain
        self.assertAlmostEqual(hi, 6.1 * 4 / 12 + 1324.4)             # the whole 2027 note may fall inside
        self.assertTrue(lo < even < hi)
        k = S.parts("2025-12-31", None, [100, 200, 0, 0, 0], 0, 12)
        self.assertEqual(S.window(k, 0, 12), (100, 100, 100))         # the window ends on a row boundary: no doubt

    def test_no_later_row_means_nothing_else_is_due(self):
        only = S.parts("2026-09-30", None, [100, None, None, None, None], None, 12)
        self.assertEqual(S.due(only, 0, 24), 100)

    def test_undatable_remainder_is_refused(self):
        self.assertEqual(S.parts("2026-09-30", 50, [10, 20], None, None), [])
        self.assertEqual(S.parts(None, None, [10], None, 12), [])


if __name__ == "__main__":
    unittest.main()
