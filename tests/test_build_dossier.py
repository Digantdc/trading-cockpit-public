"""tests/test_build_dossier.py — the 360° dossier builder's arithmetic and guards (DOSSIER_SPEC.md, 2026-11-30).

Offline, stdlib only, no platform files read: every case is a hand-built fixture.

    python3 -m unittest discover -s tests -p "test_build_dossier.py" -v    (or: python3 -m pytest -q tests/test_build_dossier.py)

What each test locks down
  bucket hash        the dossier bucket id IS the fin shard id (fnv1a32 & 0xff): the page reuses one function; known
                     shard ids from web/data/fin (DELL d2, 2330.TW 2c) pin it, and nb=64 masks the same hash
  needed path        the reverse-DCF requirement replicated from fetch_valuation (fade g0 -> gt over 7 years) compounds
                     to the same CAGR Capital prints, and the end-2027 read sits between path years 1 and 2
  funding test       capex is counted once (OCF is the source, capex a use) and an operating burn becomes a use
  undrawn            only live credit lines count as borrowing capacity (not notes, converts or leases not commenced)
  place              where the price's requirement sits among reference paths / cases
  check              a lane record with valuation words, unsourced numbers or a non-2027 case date fails --check
  grade              a lens whose every metric is structurally absent is N with the reason, never A
  combine            parts of one whole (segments, geography) and bridges (waterfall, flow) come from ONE module with its
                     own notes; every other list joins, highest priority first
  twins              a lane written for one line (TSM) covers the company's other lines (2330.TW)
"""
import datetime as dt
import json
from collections import Counter
import os
import sys
import types
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "pipeline"))
import build_dossier as B  # noqa: E402


class FakeS:
    def __init__(self, consts=None, val_as_of="2026-11-27"):
        self.consts = consts or {}
        self.val_as_of = val_as_of
        self.fx = {"USD": 1.0, "TWD": 33.16}

    def fx_of(self, ccy):
        return self.fx.get(ccy)


class FakeCo:
    """just enough of build_dossier.Co for funding_test"""

    def __init__(self, ocf, capex, debt=None, guid=None):
        self._ocf, self._capex = ocf, capex
        self.S = FakeS()
        self.debt, self.guid, self.ccy, self.sym = debt or {}, guid or {}, "USD", "X"

    def ocf(self):
        return self._ocf, "TTM Sep-26"

    def flow(self, k):
        return (self._capex, "TTM Sep-26") if k == "capex" else (None, None)


class BucketHash(unittest.TestCase):
    def test_bucket_is_the_fin_shard_id(self):
        self.assertEqual(B.bucket_of("DELL", 256), "bd2")
        self.assertEqual(B.bucket_of("2330.TW", 256), "b2c")

    def test_smaller_bucket_count_masks_the_same_hash(self):
        for sym in ("DELL", "2330.TW", "NVDA", "7203.T"):
            self.assertEqual(int(B.bucket_of(sym, 64)[1:], 16), B.fnv1a(sym) & 63)


class NeededPath(unittest.TestCase):
    def setUp(self):
        self.c = types.SimpleNamespace(
            val={"req_g0": 30.0, "wacc": 0.10, "dcf_rev": 1000.0, "dcf_fcf": 100.0, "dcf_ebit": 200.0, "market": "US"},
            S=FakeS({"US": {"terminal_bar": 0.04, "tax": 0.21}}), today=dt.date(2026, 11, 27), fx=1.0)

    def test_path_compounds_to_capitals_cagr(self):
        n = B.needed_path(self.c)
        g0, gt, m = 0.30, 0.04, 1.0
        for yr in range(1, 8):
            m *= 1 + g0 + (gt - g0) * yr / 7
        self.assertAlmostEqual(n["cagr_chk"], round((m ** (1 / 7) - 1) * 100, 2), places=2)
        self.assertEqual(n["gt"], 4.0)

    def test_end_2027_sits_between_path_years_one_and_two(self):
        n = B.needed_path(self.c)
        y1 = 1000 * (1 + 0.30 + (0.04 - 0.30) / 7)
        y2 = y1 * (1 + 0.30 + (0.04 - 0.30) * 2 / 7)
        self.assertGreater(n["rev_2027"], y1)
        self.assertLess(n["rev_2027"], y2)
        self.assertAlmostEqual(n["h_yrs"], 1.09, places=2)

    def test_thin_wacc_spread_floors_terminal_growth(self):
        self.c.val["wacc"] = 0.045                        # wacc - bar < 1pp: terminal g = wacc - 1pp
        self.assertEqual(B.needed_path(self.c)["gt"], 3.5)


class FundingTest(unittest.TestCase):
    def test_capex_is_counted_once(self):
        f = B.funding_test(FakeCo(ocf=50.0, capex=30.0), {"cash": 100.0, "due24": 40.0}, {"by": []})
        self.assertEqual(f["src_total"], 200.0)           # cash 100 + 2 × OCF 50
        self.assertEqual(f["use_total"], 100.0)           # maturities 40 + 2 × capex 30
        self.assertEqual(f["cover_x"], 2.0)
        self.assertEqual(f["gap"], 0)

    def test_operating_burn_is_a_use(self):
        f = B.funding_test(FakeCo(ocf=-20.0, capex=10.0), {"cash": 50.0, "due24": 0.0}, {"by": []})
        self.assertNotIn("ocf2", f)
        self.assertEqual(f["burn2"], 40.0)
        self.assertEqual(f["use_total"], 60.0)
        self.assertEqual(f["gap"], 10.0)

    def test_untimed_purchase_obligations_are_shown_not_counted(self):
        f = B.funding_test(FakeCo(ocf=50.0, capex=30.0), {"cash": 100.0, "due24": 40.0},
                           {"by": [{"kind": "purchase", "amt": 999.0}]})
        self.assertEqual(f["po_untimed"], 999.0)
        self.assertEqual(f["use_total"], 100.0)


class MaturityCo(FakeCo):
    """FakeCo plus the balance lines and bonds that maturities() reads"""

    def __init__(self, debt=None, bal=None, bd=None, sym="X"):
        super().__init__(ocf=0.0, capex=0.0, debt=debt)
        self._bal, self.bd, self.sym = bal or {}, bd or {}, sym

    def bal(self, k):
        return self._bal.get(k)


def table(asof, rem, ys, later, fye_m, form="10-Q"):
    return {"asof": asof, "form": form, "fye_m": fye_m, "rows": {"rem": rem, "y": ys, "later": later}}


class Maturities(unittest.TestCase):
    """2026-11-30: near-term maturities were understated at 352 US companies (the part-year row was dropped, commercial
    paper and bank lines were ignored, December tables were read as if dated today, bonds stood for all debt)"""

    def test_dell_part_year_row_and_current_debt(self):
        d = {"ccy": "USD", "tot": {"debt_m": 34466.0, "cur_m": 8481.0, "asof": "2026-07-31"}, "lease": {"op_m": 805.0},
             "ladder": table("2026-07-31", 5351.0, [4489.0, 3651.0, 3942.0, 1773.0, None], 14000.0, 1)}
        m = B.maturities(MaturityCo(d, {"debt": 37700.0}))
        self.assertEqual(m["d12"], 8481.0)                           # between 5,351 and 9,840: current debt dates it
        self.assertAlmostEqual(m["d24"], 5351 + 4489 + 3651 / 2)     # and is not added to the second year again
        self.assertIsNone(m["extra"])                                # nothing sits outside the table
        self.assertAlmostEqual(m["rows"][0][1], 8481.0, places=0)    # the wall's first bar is the 12-month figure
        self.assertAlmostEqual(m["rows"][0][1] + m["rows"][1][1], m["d24"], places=0)

    def test_dominos_one_2027_note_is_not_extra_debt(self):
        d = {"ccy": "USD", "tot": {"debt_m": 4850.0, "cur_m": 1326.8, "asof": "2026-09-06"},
             "ladder": table("2025-12-28", None, [6.1, 1324.4, 831.2, 653.0, 505.3], 1522.8, 12, "10-K")}
        m = B.maturities(MaturityCo(d, {"debt": 5100.0}))
        self.assertAlmostEqual(m["d12"], 1326.4, places=0)
        self.assertIsNone(m["extra"])
        self.assertAlmostEqual(m["d24"], 6.1 * 4 / 12 + 1324.4 + 831.2 * 8 / 12, places=0)   # 1,881, not 2,322

    def test_commercial_paper_is_added_and_named(self):
        d = {"ccy": "USD", "tot": {"debt_m": 99000.0, "cur_m": 12549.0, "cp_m": 3716.0, "asof": "2026-09-30"},
             "ladder": table("2025-12-31", None, [3499.0, 10343.0, 10588.0, 9916.0, 7270.0], 50000.0, 12, "10-K")}
        m = B.maturities(MaturityCo(d, {"debt": 99000.0}))
        self.assertAlmostEqual(m["d12"], 12549.0)
        self.assertAlmostEqual(m["extra"], 3716.0)
        self.assertIn("commercial paper outside the table", m["basis"])
        # the filing also lists $4,258M of "other short-term debt" with no tag we pull; TradingView's line has it
        m = B.maturities(MaturityCo(d, {"debt": 113932.0, "std": 16807.0}))
        self.assertAlmostEqual(m["d12"], 16807.0)
        self.assertAlmostEqual(m["extra"], 3716.0 + 4258.0)

    def test_a_table_listing_more_than_is_owed_today_is_dropped(self):      # Teradata repaid its term loan in 2026
        t = table("2025-12-31", None, [25.0, 431.0, None, None, None], None, 12, "10-K")
        d = {"ccy": "USD", "tot": {"debt_m": 0.0, "cur_m": 0.0, "asof": "2026-09-30", "chk": 1}, "lease": {"fin_m": 95.0, "cur_m": 48.0}, "ladder": t}
        m = B.maturities(MaturityCo(d, {"debt": 96.0, "std": 48.0}))
        self.assertEqual((m["d12"], sum(v for _, v in m["rows"])), (0.0, 1.0))      # only 1 of 96 is not leases
        d = {"ccy": "USD", "tot": {"debt_m": 200.0, "cur_m": 20.0, "asof": "2026-09-30"}, "ladder": t}
        m = B.maturities(MaturityCo(d, {"debt": 200.0}))
        self.assertIn("repaid since its Dec-25 maturity table", m["basis"])
        self.assertEqual((m["d12"], m["hi24"]), (20.0, 200.0))

    def test_tradingview_may_raise_the_filings_table_but_never_lower_it(self):
        d = {"ccy": "USD", "tot": {"debt_m": 47500.0, "asof": "2026-09-30"},            # CoreWeave: no current-debt tag
             "ladder": table("2026-09-30", 2000.0, [11000.0, 7000.0, 5000.0, 4000.0, 1000.0], 0.0, 12)}
        even = 2000 + 11000 * 9 / 12
        self.assertAlmostEqual(B.maturities(MaturityCo(d, {"debt": 47500.0, "std": 6700.0}))["d12"], even)
        self.assertAlmostEqual(B.maturities(MaturityCo(d, {"debt": 47500.0, "std": 11000.0}))["d12"], 11000.0)

    def test_small_differences_and_bad_negative_lines_are_ignored(self):
        d = {"ccy": "USD", "tot": {"debt_m": 900.0, "cur_m": 100.0, "asof": "2026-09-30"}, "lease": {"op_m": 40.0}}
        self.assertEqual(B.maturities(MaturityCo(d, {"debt": 940.0, "std": 115.0}))["d12"], 100.0)
        self.assertEqual(B.maturities(MaturityCo(None, {"debt": 9597.0, "std": -4.7}))["d12"], 0.0)   # EFN.TO

    def test_an_older_tradingview_quarter_never_overrides_the_filing(self):
        d = {"ccy": "USD", "tot": {"debt_m": 900.0, "cur_m": 100.0, "asof": "2026-09-30"}}
        c = MaturityCo(d, {"debt": 900.0, "std": 800.0}); c.qe = dt.date(2026, 6, 30)
        self.assertEqual(B.maturities(c)["d12"], 100.0)
        c.qe = dt.date(2026, 9, 30)
        self.assertEqual(B.maturities(c)["d12"], 800.0)

    def test_more_current_debt_than_the_table_can_hold_is_outside_it(self):
        d = {"ccy": "USD", "tot": {"debt_m": 29799.0, "cur_m": 10425.0, "asof": "2026-10-24"},
             "ladder": table("2026-10-24", 2002.0, [1000.0, 2500.0, 1000.0, 2500.0, None], None, 7)}
        m = B.maturities(MaturityCo(d, {"debt": 31462.0}))            # Cisco: the table allows at most 3,002
        self.assertEqual(m["d12"], 10425.0)
        self.assertAlmostEqual(m["extra"], 10425.0 - 2252.0)

    def test_without_room_in_the_total_it_is_debt_the_table_lists_later(self):      # Stride: one $420M convertible
        d = {"ccy": "USD", "tot": {"debt_m": 418.4, "cur_m": 418.4, "asof": "2026-09-30", "chk": 1},
             "lease": {"op_m": 200.6, "cur_m": 87.8}, "ladder": table("2026-09-30", None, [0.0, 0.0, 420.0, None, None], None, 6)}
        m = B.maturities(MaturityCo(d, {"debt": 619.0, "std": 506.3}))
        self.assertEqual((m["d12"], m["extra"]), (418.4, None))
        self.assertEqual([round(v) for _, v in m["rows"]], [418, 0, 0, 0])
        self.assertIn("$418M it lists later is now due within a year", m["basis"])

    def test_a_convertible_already_counted_as_current_is_not_due_twice(self):       # Ligand, Cheesecake Factory, MACOM
        bd = {"due_5": [0.0, 0.0, 0.0, 460.0, 700.0], "out": 1160e6}
        d = {"ccy": "USD", "tot": {"debt_m": 1128.2, "cur_m": 448.3, "asof": "2026-09-30", "chk": 1}, "lease": {"op_m": 5.4, "cur_m": 4.6}}
        m = B.maturities(MaturityCo(d, {"debt": 1154.2, "std": 452.9}, bd))
        self.assertEqual([round(v) for _, v in m["rows"]][:5], [448, 0, 0, 0, 700])
        self.assertLessEqual(sum(v for _, v in m["rows"]), m["debt"] + 1)

    def test_bond_face_value_never_exceeds_the_debt_owed(self):
        m = B.maturities(MaturityCo(None, {"debt": 328.0, "std": 0.7}, {"due_5": [0.0, 0.0, 350.0, 0.0, 0.0], "out": 350e6}))   # Karoon
        self.assertAlmostEqual(sum(v for _, v in m["rows"]), 328.0, delta=1)

    def test_pull_forward_takes_the_matching_row_then_the_nearest(self):
        self.assertEqual(B.pull_forward([["≤12 m", 0.0], ["1–2 y", 50.0], ["2–3 y", 420.0]], 418.0)[1:], [["1–2 y", 50.0], ["2–3 y", 0.0]])
        self.assertEqual(B.pull_forward([["≤12 m", 0.0], ["1–2 y", 50.0], ["2–3 y", 420.0]], 100.0)[1:], [["1–2 y", 0.0], ["2–3 y", 370.0]])

    def test_a_line_the_pack_has_checked_is_not_raised_again(self):                 # Danaher's TradingView line holds every lease
        d = {"ccy": "USD", "tot": {"debt_m": 26482.0, "cur_m": 2094.0, "asof": "2026-10-02", "chk": 1}, "lease": {"op_m": 1300.0, "cur_m": 199.0}}
        self.assertEqual(B.maturities(MaturityCo(d, {"debt": 27782.0, "std": 3394.0}))["d12"], 2094.0)

    def test_a_newer_tradingview_quarter_is_the_balance_sheet(self):
        d = {"ccy": "USD", "tot": {"debt_m": 1458.0, "cur_m": 1458.0, "asof": "2025-12-31"}, "lease": {"op_m": 498.0}}
        c = MaturityCo(d, {"debt": 498.0, "std": 69.0}); c.qe = dt.date(2026, 9, 30)       # Spotify repaid its notes in March
        m = B.maturities(c)
        self.assertEqual((m["d12"], m["debt"]), (0.0, 0.0))
        self.assertIn("Sep-26 balance sheet (TradingView)", m["basis"])
        # TJX: $1,000M repaid in September, after the filing; the table rolls on to October
        d = {"ccy": "USD", "tot": {"debt_m": 2871.0, "cur_m": 1000.0, "asof": "2026-08-01"}, "lease": {"op_m": 10620.0, "cur_m": 1714.0},
             "ladder": table("2026-01-31", None, [1000.0, 500.0, 0.0, 0.0, 500.0], 900.0, 1, "10-K")}
        c = MaturityCo(d, {"debt": 13417.0, "std": 1734.0}); c.qe = dt.date(2026, 10, 31)
        m = B.maturities(c)
        self.assertAlmostEqual(m["d12"], 20.0)
        self.assertIn("counted from Oct-26", m["basis"])

    def test_the_lease_part_of_tradingviews_line_comes_from_the_filings_year_end(self):   # Petrobras: 23% of its leases
        d = {"ccy": "USD", "tot": {"debt_m": 26441.0, "cur_m": 2186.0, "asof": "2025-12-31"}, "lease": {"op_m": 43352.0}}
        c = MaturityCo(d, {"debt": 70074.0, "std": 11378.0}); c.qe = dt.date(2026, 9, 30)
        c.s_fy, c.fye, c.usd = {"std": 12273.0}, dt.date(2025, 12, 31), lambda v: v
        self.assertAlmostEqual(B.maturities(c)["d12"], 11378.0 - (12273.0 - 2186.0))
        c.s_fy = {}                                                                 # no year-end line: the usual share
        self.assertAlmostEqual(B.maturities(c)["d12"], 11378.0 - B.SCH.LEASE_CUR * 43352.0)

    def test_a_december_table_is_moved_on_to_the_balance_date(self):
        d = {"ccy": "USD", "tot": {"debt_m": 9400.0, "cur_m": 1500.0, "asof": "2026-09-30"},
             "ladder": table("2025-12-31", None, [1200.0, 2400.0, 600.0, 600.0, 600.0], 4000.0, 12, "10-K")}
        m = B.maturities(MaturityCo(d, {"debt": 9400.0}))
        self.assertAlmostEqual(m["d12"], 1500.0)                     # current debt sits between 300 and 2,700: it dates the year
        self.assertAlmostEqual(m["d24"], 3150.0)
        self.assertIn("counted from Sep-26", m["basis"])
        del d["tot"]["cur_m"]
        m = B.maturities(MaturityCo(d, {"debt": 9400.0}))
        self.assertAlmostEqual(m["d12"], 2100.0)                     # no current-debt line: the rows are spread evenly

    def test_a_stale_table_is_not_used(self):
        d = {"ccy": "USD", "tot": {"debt_m": 900.0, "cur_m": 50.0, "asof": "2026-09-30"},
             "ladder": table("2024-12-31", None, [1.0, 1.0, 1.0, 1.0, 1.0], 1.0, 12, "10-K")}
        m = B.maturities(MaturityCo(d, {"debt": 900.0}))
        self.assertIsNone(m["d24"])
        self.assertEqual((m["d12"], m["lo24"], m["hi24"]), (50.0, 50.0, 900.0))

    def test_leases_alone_are_not_borrowings_but_untagged_debt_still_counts(self):
        only = B.maturities(MaturityCo({"ccy": "USD", "tot": {}, "lease": {"op_m": 100.0}}, {"debt": 100.0, "std": 20.0}))
        self.assertEqual((only["d12"], only["d24"]), (0.0, 0.0))
        cat = B.maturities(MaturityCo({"ccy": "USD", "tot": {}, "lease": {"op_m": 500.0}}, {"debt": 41000.0, "std": 12000.0}))
        self.assertIsNone(cat["d24"])                                # "no borrowings tagged" is not "no borrowings"
        self.assertEqual(cat["hi24"], 40500.0)

    def test_bonds_stand_for_debt_only_when_they_are_most_of_it(self):
        bd = {"due_5": [10.0, 20.0, 30.0, 0.0, 0.0], "out": 90e6}
        m = B.maturities(MaturityCo(None, {"debt": 100.0, "std": 25.0}, bd))
        self.assertEqual((m["d12"], m["d24"]), (25.0, 45.0))         # 90% of debt: bond dates, short-term line if larger
        half = B.maturities(MaturityCo(None, {"debt": 400.0, "std": 25.0}, bd))
        self.assertIsNone(half["d24"])                               # 22% of debt: bank loans are not dated
        self.assertEqual((half["lo24"], half["hi24"]), (45.0, 400.0))
        odd = B.maturities(MaturityCo(None, {"debt": 50.0, "std": 5.0}, bd))
        self.assertEqual(odd["lo24"], 5.0)                           # bonds above total debt do not reconcile: ignored


class FundingKinds(unittest.TestCase):
    def test_plans_funded_but_debt_must_be_rolled(self):
        f = B.funding_test(FakeCo(ocf=50.0, capex=30.0), {"cash": 20.0, "due24": 100.0}, {"by": []})
        self.assertEqual((f["kind"], f["gap"], f["ops_x"]), ("refi", 40.0, 2.0))

    def test_short_before_any_debt_falls_due(self):
        f = B.funding_test(FakeCo(ocf=20.0, capex=100.0), {"cash": 10.0, "due24": 0.0}, {"by": []})
        self.assertEqual((f["kind"], f["ops_x"]), ("short", 0.25))

    def test_covered_even_if_every_borrowing_fell_due(self):
        f = B.funding_test(FakeCo(ocf=50.0, capex=10.0), {"cash": 100.0, "due24_lo": 10.0, "due24_hi": 150.0}, {"by": []})
        self.assertEqual((f["mat_basis"], f["kind"], f["mat24"]), ("worst", "funded", 150.0))
        self.assertGreaterEqual(f["cover_x"], 1)

    def test_unknown_dates_give_a_range_not_a_verdict(self):
        f = B.funding_test(FakeCo(ocf=50.0, capex=10.0), {"cash": 10.0, "due24_lo": 10.0, "due24_hi": 300.0}, {"by": []})
        self.assertEqual((f["mat_basis"], f["kind"]), ("range", "range"))
        self.assertNotIn("cover_x", f)
        self.assertLess(f["cover_lo"], 1)
        self.assertGreater(f["cover_hi"], 1)

    def test_known_minimum_alone_needs_refinancing(self):
        f = B.funding_test(FakeCo(ocf=20.0, capex=10.0), {"cash": 10.0, "due24_lo": 80.0, "due24_hi": 300.0}, {"by": []})
        self.assertEqual((f["mat_basis"], f["kind"], f["mat24"]), ("floor", "refi", 80.0))

    def test_undrawn_credit_is_the_filings_own_tag_never_capacity_minus_drawn(self):
        cap = {"ccy": "USD", "liq": {"rev_cap_m": 20000.0, "rev_drawn_m": 0.0}}        # IBM tags its facilities twice
        f = B.funding_test(FakeCo(ocf=5.0, capex=5.0, debt=cap), {"cash": 10.0, "due24": 10.0}, {"by": []})
        self.assertNotIn("undrawn", f)
        tag = {"ccy": "USD", "liq": {"rev_avail_m": 40.0}}
        f = B.funding_test(FakeCo(ocf=5.0, capex=5.0, debt=tag), {"cash": 10.0, "due24": 10.0}, {"by": []})
        self.assertEqual((f["undrawn"], f["und_src"], f["src_total"]), (40.0, "filing", 60.0))

    def test_customer_finance_arms_and_utilities_carry_a_note(self):
        c = FakeCo(ocf=50.0, capex=30.0); c.sym = "GM"
        self.assertEqual(B.funding_test(c, {"cash": 20.0, "due24": 100.0}, {"by": []})["note"], "captive")
        c = FakeCo(ocf=50.0, capex=30.0); c.sym = "AN"
        self.assertEqual(B.funding_test(c, {"cash": 20.0, "due24": 100.0}, {"by": []})["note"], "floorplan")
        u = FakeCo(ocf=20.0, capex=100.0); u.arch = "power_utility"
        self.assertEqual(B.funding_test(u, {"cash": 10.0, "due24": 0.0}, {"by": []})["note"], "power_utility")


class CommitCo(MaturityCo):
    """a company as L07 sees it"""

    def __init__(self, cm=None, bal=None, debt=None, industry=None, mkt="United States", fin=False, rpo=None, sym="X"):
        super().__init__(debt, bal or {"ta": 1000.0, "debt": 100.0, "std": 10.0}, None, sym)
        self.cm, self.mkt, self.is_fin, self.arch = cm or {}, mkt, fin, "general"
        self.vm, self.qe, self.fye = {"industry": industry}, dt.date(2026, 9, 30), dt.date(2025, 12, 31)
        self.rot = {}
        self.S.backlog_alias, self.S.gaps, self.S.commit_drop, self.S.twins = {}, {}, Counter(), {}
        self.S.backlog = {sym: {"k": rpo}} if rpo else {}

    def pick(self, attr):
        return {}

    def flow(self, k):
        return (500.0, "TTM") if k == "rev" else (None, None)


def sched(v, end, rem, y, later):
    return {"v": v, "end": end, "s": {"end": end, "rem": rem, "y": y, "later": later}}


class Commitments(unittest.TestCase):
    def test_both_sides_dated_and_added_up(self):
        cm = {"oplease": sched(60.0, "2025-12-31", None, [20.0, 10.0, 10.0, 10.0, 5.0], 5.0),
              "rent_in": sched(40.0, "2025-12-31", None, [20.0, 20.0, None, None, None], 0.0)}
        a = B.L07(CommitCo(cm))["auto"]
        self.assertEqual((a["t_by"], a["t_to"]), (160.0, 40.0))          # 100 of debt and 60 of leases; 40 of rent
        self.assertEqual(sum((x[1] or 0) for x in a["wall"]), 160.0)      # the wall adds back to what it owes
        self.assertEqual(sum((x[2] or 0) for x in a["wall"]), 40.0)

    def test_contingent_optional_and_planned_items_are_shown_but_never_added(self):
        cm = {k: {"v": 50.0, "end": "2026-09-30"} for k in ("guarantee", "letters", "buyback", "contract")}
        a = B.L07(CommitCo(cm))["auto"]
        self.assertEqual(a["t_by"], 100.0)                                # the debt alone
        self.assertEqual({x["kind"]: x["cls"] for x in a["by"] if x.get("cls")},
                         {"guarantee": "cont", "letters": "cont", "buyback": "opt", "contract": "part"})

    def test_overlapping_purchase_tags_use_the_largest_never_the_sum(self):
        cm = {"purchase_upo": {"v": 70.0, "end": "2025-12-31"}, "purchase_po": {"v": 90.0, "end": "2025-12-31"},
              "purchase_min": {"v": 20.0, "end": "2025-12-31"}}
        a = B.L07(CommitCo(cm))["auto"]
        self.assertEqual([x["amt"] for x in a["by"] if x["kind"] == "purchase"], [90.0])

    def test_an_impossible_amount_is_refused(self):
        c = CommitCo({"purchase_po": {"v": 90000.0, "end": "2025-12-31"}})     # 90× the company's assets: a unit error
        self.assertNotIn("purchase", [x["kind"] for x in B.L07(c)["auto"]["by"]])
        self.assertEqual(c.S.commit_drop["purchase"], 1)

    def test_lease_payments_below_the_balance_sheet_liability_are_refused(self):
        debt = {"ccy": "USD", "tot": {"debt_m": 100.0, "asof": "2026-09-30"}, "lease": {"op_m": 80.0}}
        a = B.L07(CommitCo({"oplease": {"v": 30.0, "end": "2025-12-31"}}, debt=debt))["auto"]
        self.assertEqual([(x["label"], x["amt"]) for x in a["by"] if x["kind"] == "lease"],
                         [("Lease liabilities on the balance sheet", 80.0)])

    def test_customer_prepayments_stand_in_only_when_there_is_no_backlog(self):
        pre = {"prepaid": {"v": 25.0, "end": "2026-09-30"}}
        self.assertEqual([x["kind"] for x in B.L07(CommitCo(pre))["auto"]["to"]], ["prepaid"])
        withrpo = B.L07(CommitCo(pre, rpo={"rpo": 300.0, "crpo_pct": 0.4, "end": "2026-09-30"}))["auto"]
        self.assertEqual([x["kind"] for x in withrpo["to"]], ["rpo"])     # backlog already includes the prepayments

    def test_no_backlog_is_an_answer_only_where_sales_are_on_the_spot(self):
        self.assertEqual(B.L07(CommitCo(industry="Restaurants"))["st"], "A")
        for ind in ("Oil & Gas Pipelines", "Marine Shipping", "Contract Drilling", "Regional Banks", None):
            self.assertEqual(B.L07(CommitCo(industry=ind))["st"], "P", ind)

    def test_a_non_us_company_shows_its_debt_and_says_why_the_rest_is_missing(self):
        r = B.L07(CommitCo(mkt="Japan"))
        self.assertEqual((r["st"], [x["kind"] for x in r["auto"]["by"]]), ("P", ["debt"]))
        self.assertIn("US filers only", r["why"])

    def test_a_wall_never_adds_up_to_more_than_the_debt(self):
        self.assertEqual(B.trim_rows([["≤12 m", 50.0], ["1–2 y", 30.0], ["5 y+", 40.0]], 100.0),
                         [["≤12 m", 50.0], ["1–2 y", 30.0], ["5 y+", 20.0]])


class FakeResearch:
    def __init__(self):
        self.rows = {}

    def src(self, prefix, sources):
        return {"1": "l1"}

    def add(self, lid, mod, as_of, res, weak=False):
        self.rows.setdefault(lid, []).append(res)


class LedgerDirections(unittest.TestCase):
    """2026-11-30: Meta read "10 contracts owed to it ($643B)"; they were Meta's own purchases"""

    def backlog(self, side, ct=None):
        bc = {"side": side, "total_bn": 628.3, "measure_note": "m", "sources": [{"id": "1"}], "as_of": "2026-06-30",
              "customers": [{"name": "CoreWeave", "bn": 35.2}, {"name": "Other / undisclosed", "bn": 535.8}],
              "support": [{"party": "AMD", "kind": "other", "what": "supplier gave Meta a warrant for up to 160M AMD shares"},
                          {"party": "Blue Owl", "kind": "lease guarantee", "what": "Meta guarantees the JV's residual value"}]}
        c = types.SimpleNamespace(pick=lambda a: bc if a == "backlog_cur" else {}, ct=ct or {})
        R = FakeResearch()
        B.m_backlog(R, c)
        return R.rows["L07"][0]

    def test_a_buyers_suppliers_and_guarantees_are_owed_by_it_its_warrant_is_owed_to_it(self):
        r = self.backlog("buyer")
        self.assertEqual({x["counterparty"]: x["dir"] for x in r["ledger"]},
                         {"CoreWeave": "by", "Other / undisclosed": "by", "AMD": "to", "Blue Owl": "by"})
        self.assertIsNone(r["total_usd"])                             # not a backlog total

    def test_a_sellers_customers_are_owed_to_it(self):
        self.assertEqual({x["dir"] for x in self.backlog("seller")["ledger"]}, {"to"})

    def test_an_older_undisclosed_remainder_gives_way_to_the_filing(self):
        names = [x["counterparty"] for x in self.backlog("buyer", {"items": [1]})["ledger"]]
        self.assertNotIn("Other / undisclosed", names)

    def test_a_researched_side_replaces_older_contracts_on_that_side_only(self):
        lane = {"_m": "lane:D04", "dir": "to", "kind": "other", "amount_usd": 179200}
        old = {"_m": "backlog", "dir": "to", "kind": "contract", "amount_usd": 179200}
        buy = {"_m": "backlog", "dir": "by", "kind": "contract", "amount_usd": 5}
        na = {"_m": "edd", "dir": "na", "kind": "contract"}
        self.assertEqual(B.prune_ledger([lane, old, buy, na]), [lane, buy, na])     # Broadcom: 179.2B once, not 358B
        by = {"_m": "lane:D01", "dir": "by", "kind": "lease"}
        self.assertEqual(B.prune_ledger([by, old]), [by, old])                       # Oracle: the lane leaves "to" to the ledger
        self.assertEqual(B.prune_ledger([lane, by, na]), [lane, by])                 # both sides researched: no loose ends

    def test_money_already_spent_is_not_a_commitment(self):
        today = dt.date(2026, 11, 30)
        for spent in ("2025 capex", "2025 capex (actual)", "FY26 capex (to Jun-26)", "FY25 (to Jun-25)", "FY26 capex (to May-26)"):
            self.assertTrue(B.already_spent(spent, today), spent)
        for plan in ("2026 guide", "2026 capex (guide → Q3 pace)", "FY27E (to Jun-27)", "2027 (our range)", "FY27 guide (gross)",
                     "Need for ~17 GW (2026–27)"):
            self.assertFalse(B.already_spent(plan, today), plan)


class FilingText(unittest.TestCase):
    """amounts filers state only in words (pipeline/commitments_text.json)"""

    def co(self, items, cm=None, period="2026-09-30"):
        c = CommitCo(cm, bal={"ta": 400000.0, "debt": 86000.0, "std": 100.0})
        c.ct = {"form": "10-Q", "period": period, "items": items}
        return c

    def by(self, c):
        return {x["kind"]: (x["amt"], x.get("cls")) for x in B.L07(c)["auto"]["by"]}

    def test_the_filing_replaces_a_tag_that_holds_a_different_amount(self):      # Meta tags its leases as purchases
        got = self.by(self.co([{"kind": "purchase", "v": 454520}, {"kind": "lease_nc", "v": 355730}],
                              {"purchase_upo": {"v": 355730.0, "end": "2026-09-30"}}))
        self.assertEqual((got["purchase"], got["lease_nc"]), ((454520, None), (355730, None)))

    def test_an_old_quarterly_figure_is_shown_but_not_added(self):
        c = self.co([{"kind": "purchase", "v": 900.0}], period="2026-03-31")
        self.assertEqual(self.by(c)["purchase"], (900.0, "old"))
        self.assertEqual(B.L07(c)["auto"]["t_by"], 86000)
        c = self.co([{"kind": "purchase", "v": 900.0}], period="2025-12-31")     # a fiscal year end: good until the next 10-K
        self.assertEqual(self.by(c)["purchase"], (900.0, None))

    def test_a_backlog_stated_in_words_beats_an_older_ledger(self):               # Amazon: 578B in the 10-Q, 496B on file
        c = self.co([{"kind": "rpo", "v": 578000, "where": "Note 1"}])
        c.pick = lambda k: {"total_bn": 496, "as_of": "2026-06-30"} if k == "backlog_cur" else {}
        r = {x["kind"]: x for x in B.L07(c)["auto"]["to"]}["rpo"]
        self.assertEqual((r["amt"], r["as_of"], r.get("cls")), (578000, "2026-09-30", None))

    def test_figures_newer_reports_have_replaced_are_never_added(self):           # either side, any source
        c = self.co([])
        for end, old in (("2026-06-30", False), ("2026-03-31", True), ("2025-12-31", False), ("2024-12-31", True)):
            self.assertEqual(B.outdated(c, end), old, end)                        # latest balance sheet: 30 Sep 2026
        c.cm = {"rent_in": {"v": 90.0, "end": "2024-12-31"}, "cleanup": {"v": 40.0, "end": "2026-03-31"}}
        a = B.L07(c)["auto"]
        self.assertEqual({x["kind"]: x.get("cls") for x in a["to"] + a["by"] if x["kind"] in ("rent_in", "cleanup")},
                         {"rent_in": "old", "cleanup": "old"})
        self.assertIsNone(a.get("t_to"))

    def test_a_company_that_reported_a_backlog_never_reads_no_backlog(self):      # Petrobras: 87.7B at Dec-2024
        ind = next(iter(B.NO_BACKLOG))
        spot = B.L07(CommitCo(industry=ind))
        self.assertEqual((spot["st"], spot["why"]), ("A", B.NO_BACKLOG[ind]))
        old = B.L07(CommitCo(industry=ind, rpo={"rpo": 87.67, "end": "2024-12-31"}))
        self.assertEqual(old["st"], "P")
        self.assertIn("only an older figure is on file (Dec-24)", old["why"])
        self.assertNotIn("to", old.get("na") or {})

    def test_an_item_can_carry_its_own_yearly_filing(self):                       # Microsoft's 10-K table beside its 10-Q
        c = self.co([{"kind": "lease_nc", "v": 10.0}, {"kind": "purchase", "v": 30.0, "period": "2025-12-31", "form": "10-K"}])
        src = {x["kind"]: x["src"] for x in B.L07(c)["auto"]["by"]}
        self.assertIn("10-Q Sep-26", src["lease_nc"])
        self.assertIn("10-K Dec-25", src["purchase"])

    def test_every_recorded_schedule_adds_up_and_names_its_filing(self):
        d = json.loads((Path(B.HERE) / "commitments_text.json").read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(d["co"]), 17)
        for s, e in d["co"].items():
            self.assertRegex(e["acc"], r"^\d{10}-\d{2}-\d{6}$", s)
            for it in e["items"]:
                self.assertTrue(it["where"] and it["kind"] in ("purchase", "lease_nc", "capex", "other", "rpo"), (s, it))
                rows = [it.get("rem")] + (it.get("y") or []) + [it.get("later")]
                if any(x is not None for x in rows):
                    self.assertLessEqual(abs(sum(x or 0 for x in rows) - it["v"]), 1, (s, it["kind"]))

    @unittest.skipUnless((Path(B.ROOT) / "data" / "sec_text").is_dir(), "no saved filing text on this machine")
    def test_every_recorded_amount_is_printed_in_its_filing(self):
        d = json.loads((Path(B.HERE) / "commitments_text.json").read_text(encoding="utf-8"))
        for s, e in d["co"].items():
            for it in e["items"]:
                acc = it.get("acc") or e["acc"]
                hits = list((Path(B.ROOT) / "data" / "sec_text" / s).glob(f"*{acc}*.txt"))
                if not hits:
                    continue
                t = " ".join(hits[0].read_text(encoding="utf-8", errors="ignore").split())
                for k, v in [("v", it["v"]), ("rem", it.get("rem")), ("later", it.get("later"))] + [("y", x) for x in it.get("y") or []]:
                    if v is None or k in (it.get("derived") or []):
                        continue
                    b = v / 1000
                    ways = {f"{v:,.0f}", f"{v:,.1f}", f"{b:,.1f}", f"{b:,.2f}", f"{b:,.0f} billion", f"{v:,.0f} million"}
                    self.assertTrue(any(w in t for w in ways), (s, it["kind"], k, v))


class Undrawn(unittest.TestCase):
    def test_only_live_credit_lines_count(self):
        S = FakeS()
        self.assertEqual(B.undrawn_of({"type": "revolver", "status": "active", "commit_m": 100, "drawn_m": 20}, S), 80)
        self.assertEqual(B.undrawn_of({"type": "revolver", "status": "undrawn", "commit_m": 50}, S), 50)
        self.assertIsNone(B.undrawn_of({"type": "lease_financing", "status": "off_balance", "commit_m": 288000}, S))
        self.assertIsNone(B.undrawn_of({"type": "senior_notes", "status": "active", "commit_m": 500, "drawn_m": 89}, S))
        self.assertIsNone(B.undrawn_of({"type": "ddtl", "status": "repaid", "commit_m": 500, "drawn_m": 0}, S))
        self.assertAlmostEqual(B.undrawn_of({"type": "revolver", "status": "active", "commit_m": 3316, "drawn_m": 0,
                                             "ccy": "TWD"}, S), 100.0)


class Place(unittest.TestCase):
    P = {"flat": 100.0, "trend": 200.0, "street": 300.0}

    def test_labels(self):
        self.assertEqual(B.place(105, self.P)[0], "≈ flat")
        self.assertEqual(B.place(150, self.P)[0], "between flat and trend")
        self.assertTrue(B.place(50, self.P)[0].startswith("below flat"))
        self.assertEqual(B.place(400, self.P)[0], "above street")
        self.assertEqual(B.place(None, self.P), (None, None))


class LaneCheck(unittest.TestCase):
    GOOD = {"as_of": "2026-11-30", "archetype": "hardware_systems",
            "lenses": {"L02": {"read": "AI server backlog $18.4B.",
                               "kpis": [{"k": "AI server backlog", "v": 18.4, "unit": "$B", "tag": "R", "src": "s1"}]},
                       "L10": {"read": "Price needs about the base case.",
                               "cases": {k: {"rev_2027": v, "fcf_2027": v / 10, "src": "s1"}
                                         for k, v in (("bear", 150), ("base", 200), ("bull", 250))}}},
            "verify": [{"claim": "x", "verdict": "confirmed", "src": "s1"}],
            "sources": [{"id": "s1", "title": "10-Q", "url": "https://www.sec.gov/x", "date": "2026-11-25"}]}

    def test_clean_record_passes(self):
        self.assertEqual(B.check_company("DELL", self.GOOD)[0], [])

    def test_banned_words_unsourced_numbers_and_case_dates_fail(self):
        bad = {"as_of": "2026-11-30",
               "lenses": {"L02": {"read": "Big upside if margins hold.", "kpis": [{"k": "x", "v": 3.0, "tag": "E"}]},
                          "L10": {"read": "ok", "cases": {"bear": {"rev_2026": 1, "src": "s1"}}}},
               "verify": [{"claim": "x", "verdict": "maybe"}],
               "sources": [{"id": "s1", "title": "t", "url": "u"}]}
        errs = " | ".join(B.check_company("ORCL", bad)[0])
        for needle in ("banned valuation wording", "without src", "needs the arithmetic", "end-2027",
                       "has no date", "verdict must be"):
            self.assertIn(needle, errs)

    def test_banned_regex_has_no_false_positives(self):
        for t in ("fair value", "price target", "PT of 300", "undervalued", "upside"):
            self.assertTrue(B.BANNED.search(t), t)
        for t in ("output", "optics", "uptime", "updated targets for capex"):
            self.assertFalse(B.BANNED.search(t), t)


class Combine(unittest.TestCase):
    LANE = (-100, "lane:D01", "2026-11-30", {
        "waterfall": [{"step": "Revenue", "v": 100, "unit": "$ per $100 of sales"}, {"step": "Net loss", "v": -19}],
        "segments": [{"name": "AI cloud", "rev_pct": 100}], "kpis": [{"k": "payback", "v": 5.5}]}, False)
    LEDGER = (5, "compute", "2026-11-29", {
        "waterfall": [{"step": "Revenue", "v": 3661, "unit": "$M"}], "waterfall_period": "Sep-26 qtr",
        "waterfall_note": "$M chain", "segments": [{"name": "Cloud", "rev": 2575}], "seg_note": "quarter",
        "kpis": [{"k": "$/GPU-hr", "v": 2.1}], "lab_note": "kept"}, False)

    def test_whole_lists_come_from_one_module_with_its_notes(self):
        res, mods, own = B.combine([self.LANE, self.LEDGER])
        self.assertEqual([x["v"] for x in res["waterfall"]], [100, -19])
        self.assertEqual({x["_m"] for x in res["waterfall"] + res["segments"]}, {"lane:D01"})
        for k in ("waterfall_period", "waterfall_note", "seg_note"):
            self.assertNotIn(k, res)                      # they describe the ledger's list, not the lane's
        self.assertEqual((len(res["kpis"]), res["lab_note"], mods), (2, "kept", ["lane:D01", "compute"]))
        self.assertEqual((own["kpis"], own["waterfall"]), (["lane:D01", "compute"], ["lane:D01", "lane:D01"]))

    def test_a_lower_module_fills_a_whole_the_higher_one_lacks(self):
        res = B.combine([(-100, "lane:D01", "2026-11-30", {"kpis": [{"k": "a", "v": 1}]}, False), self.LEDGER])[0]
        self.assertEqual((res["waterfall"][0]["v"], res["waterfall_period"]), (3661, "Sep-26 qtr"))


class Repeats(unittest.TestCase):
    """2026-11-30: one look-alike rule had dropped about 1,000 real items at more than 200 companies"""

    @staticmethod
    def rows(mod, *xs):
        return [dict(x, _m=mod) for x in xs]

    def test_rows_of_one_researched_list_are_never_look_alikes(self):                  # Alphabet lost $711B, Dell its PCs
        a = self.rows("lane:D03", {"what": "Purchase commitments due within 12 months", "amount_usd": 213400},
                      {"what": "Purchase commitments due later", "amount_usd": 711000})
        b = self.rows("plab", {"what": "Purchase commitments due later than 12 months", "amount_usd": 711000})
        self.assertEqual(B.dedupe_items(a + b), a)                                    # another module's rewording still goes
        segs = self.rows("lane:D01", {"name": "Commercial PCs (CSG)"}, {"name": "Consumer PCs (CSG)"})
        self.assertEqual(B.dedupe_items(segs), segs)

    def test_different_notes_targets_and_measures_all_stay(self):
        for mod, xs in (("debt", ["9.000% Senior Notes due 2031", "9.750% Senior Notes due 2031", "DDTL 1.0 Facility", "DDTL 2.0 Facility"]),
                        ("guidance", ["Diluted EPS (non-GAAP) (Q3 FY2027)", "Diluted EPS (GAAP) (Q3 FY2027)"])):
            rows = self.rows(mod, *({"name": x} for x in xs))
            self.assertEqual(B.dedupe_items(rows), rows)
        edd = self.rows("edd", {"what": "Gross margin up 5 points, 2025 to 2030", "date": "2030-10"},
                        {"what": "Operating margin up 10 points, 2025 to 2030", "date": "2030-10"})
        self.assertEqual(B.dedupe_items(edd), edd)
        same_name = self.rows("backlog", {"counterparty": "Other / undisclosed", "amount_usd": 10.0, "note": "cloud"},
                              {"counterparty": "Other / undisclosed", "amount_usd": 29.0, "note": "supply"})
        self.assertEqual(B.dedupe_items(same_name), same_name)

    def test_a_module_that_joins_its_own_lists_still_repeats_an_event(self):           # Product Lab's roadmap and watch items
        a, b = self.rows("plab", {"what": "Blaine 2 liquid-cooling plant starts production", "date": "2027-H1"},
                         {"what": "Blaine 2 begins liquid-cooling production", "date": "2027-H1"})
        self.assertEqual(B.dedupe_items([a, b]), [a])
        c, d = self.rows("plab", {"what": "Investor Day", "date": "2026-11-10", "why": "x"}, {"what": "Investor Day", "date": "2026-11-10"})
        self.assertEqual(B.dedupe_items([c, d]), [c])

    def test_product_lines_are_compared_by_name(self):                                 # only "growing" was compared
        lines = [["HBM3E and HBM4 (12-high stacks)", "growing", "ramp"], ["Data-center SSDs on G9 NAND", "growing", "ramp"]]
        self.assertEqual(B.dedupe_items(lines, ["plab", "plab"]), lines)
        self.assertEqual(B.dedupe_items(lines), lines)
        dated = [["2027-02", "Q4 results and the 2027 capex guide"], ["2027-02-03", "Q4 results and 2027 capex guide"]]
        self.assertEqual(B.dedupe_items(dated, ["plab", "edd"]), dated[:1])

    def test_loans_need_the_same_figures_across_modules(self):
        a = self.rows("lane:D01", {"name": "9.0% Senior Notes due 2031"})
        b = self.rows("debt", {"name": "9.000% Senior Notes due 2031"}, {"name": "9.750% Senior Notes due 2031"})
        self.assertEqual(B.dedupe_items(a + b, figures=True), a + b[1:])

    def test_one_loan_listed_by_both_the_lane_and_the_ledger_shows_once(self):
        lane = self.rows("lane:D03", {"name": "Older senior notes (issued 2009–2024), face value", "size": 41269, "drawn": 41269},
                         {"name": "Revolving credit lines, undrawn", "size": 10000, "drawn": 0})
        led = self.rows("debt", {"name": "Senior unsecured notes (USD and EUR)", "size": None, "drawn": 41269},
                        {"name": "Revolving credit facilities ($4.0B and $6.0B)", "size": 10000, "drawn": 0.0, "undrawn": 10000},
                        {"name": "Second revolving credit line", "size": 10000, "drawn": 0.0},
                        {"name": "Signed leases not yet commenced", "size": None, "drawn": 130500})
        out = B.same_loans(lane + led)
        self.assertEqual([f["name"] for f in out], [lane[0]["name"], lane[1]["name"], led[2]["name"], led[3]["name"]])
        self.assertEqual(out[1]["undrawn"], 10000)                                    # each researched row takes one match


class TwinLanes(unittest.TestCase):
    def test_a_lane_for_one_line_covers_its_twin(self):
        S = types.SimpleNamespace(lanes={"TSM": [("2026-11-30", "D05", {"as_of": "2026-11-30", "lenses": {
            "L09": {"read": "Price needs more."}}, "sources": [{"id": "s1", "url": "u", "date": "2026-10"}]})]},
            twins={"2330.TW": ["TSM"]})
        S.pick = types.MethodType(B.Inputs.pick, S)
        c = types.SimpleNamespace(sym="2330.TW", S=S, from_={})
        R, top = B.Research(c), {}
        B.m_lanes(R, c, top)
        self.assertEqual((R.by["L09"][0][1], R.by["L09"][0][3]["read_lane"]), ("lane:D05", "Price needs more."))
        self.assertEqual((c.from_, top), ({"lane": "TSM"}, {}))


class Grade(unittest.TestCase):
    def test_all_structurally_absent_is_N_with_reason(self):
        self.assertEqual(B.grade([], ["si"], {"si": "US only"}), ("N", "US only"))

    def test_partial_and_complete(self):
        self.assertEqual(B.grade(["a"], ["a", "b"], {}), ("P", "missing: b"))
        self.assertEqual(B.grade(["a"], ["a", "b"], {"b": "n/a"}), ("A", None))


if __name__ == "__main__":
    unittest.main()
