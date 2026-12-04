"""The debt pack's maturity table keeps the 10-Q's part-year row and names the years by fiscal year (2026-11-30).

    python3 -m pytest -q tests/test_build_debt_ladder.py
"""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import build_debt as D  # noqa: E402


class LadderRec(unittest.TestCase):
    def test_dell_10q(self):
        r = D.ladder_rec("2026-07-31", "10-Q", [4489e6, 3651e6, 3942e6, 1773e6, None, 14e9], 5351e6, 1)
        self.assertEqual(r["y"][0], ["rest of FY27", 5351.0])
        self.assertEqual(r["y"][1], ["FY28", 4489.0])
        self.assertEqual(r["due12"], round(5351 + 4489 / 2, 1))
        self.assertEqual(r["rows"]["rem"], 5351.0)

    def test_a_year_end_table_has_no_part_year_row(self):
        r = D.ladder_rec("2025-12-31", "10-K", [100e6, 200e6, None, None, None, None], None, 12)
        self.assertEqual([x[0] for x in r["y"]], ["2026", "2027"])
        self.assertEqual((r["due12"], r["due24"]), (100.0, 300.0))

    def test_the_part_year_tag_is_fetched(self):
        src = (ROOT / "pipeline" / "build_debt.py").read_text(encoding="utf-8")
        self.assertIn("(FR_USD + (REM,))", src.replace('("USD", FR_USD + (REM,))', "(FR_USD + (REM,))"))


if __name__ == "__main__":
    unittest.main()
