"""pipeline/mops_tw.py — the MOPS report parser and the season clock, on a synthetic page (no network)."""
import datetime as dt
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "pipeline"))
import mops_tw as m  # noqa: E402

PAGE = """<html><body>
<table><tr><td>Balance Sheet</td></tr>
<tr><td>Code</td><td>Accounting Title</td><td>2026/9/30</td><td>2025/12/31</td><td>2025/9/30</td></tr>
<tr><td></td><td>Assets</td><td></td><td></td><td></td></tr>
<tr><td>1170</td><td>Accounts receivable, net</td><td>98,129</td><td>75,725</td><td>73,573</td></tr>
<tr><td>130X</td><td>Current inventories</td><td>308,423</td><td>136,257</td><td>156,424</td></tr>
<tr><td>1197</td><td>Current finance lease receivables, net</td><td>10</td><td>8</td><td>5</td></tr>
<tr><td>3XXX</td><td>Total equity</td><td>( 1,000 )</td><td>2,000</td><td>3,000</td></tr>
</table>
<table><tr><td>Statement of Comprehensive Income</td></tr>
<tr><td>Code</td><td>Accounting Title</td><td>2026/7/1To9/30</td><td>2025/7/1To9/30</td><td>2026/1/1To9/30</td><td>2025/1/1To9/30</td></tr>
<tr><td>4000</td><td>Total operating revenue</td><td>434,617</td><td>266,824</td><td>989,278</td><td>658,222</td></tr>
</table>
<table><tr><td>Statements of Cash Flows</td></tr>
<tr><td>Code</td><td>Accounting Title</td><td>2026/1/1To9/30</td><td>2025/1/1To9/30</td></tr>
<tr><td>AAAA</td><td>Net cash flows from (used in) operating activities</td><td>( 56,840 )</td><td>( 12,986 )</td></tr>
</table></body></html>""".encode()


class MopsParse(unittest.TestCase):
    def test_parse(self):
        p = m.parse(PAGE)
        self.assertEqual(p["bs"]["dates"], ["2026-09-30", "2025-12-31", "2025-09-30"])
        self.assertEqual(p["bs"]["rows"]["130X"][0], 308423000.0)            # thousands → units
        self.assertEqual(p["bs"]["rows"]["3XXX"][0], -1000000.0)             # (1,000) → negative
        self.assertEqual(p["is"]["dates"], ["2026-09-30", "2025-09-30", "2026-09-30", "2025-09-30"])
        self.assertEqual(p["cf"]["rows"]["AAAA"][1], -12986000.0)
        self.assertEqual(p["lease_recv"], [10000.0, 8000.0, 5000.0])

    def test_no_statements(self):
        self.assertIsNone(m.parse(b"<html><body>no data</body></html>"))

    def test_latest_season(self):
        self.assertEqual(m.latest_season(dt.date(2026, 11, 28)), (2026, 3))
        self.assertEqual(m.latest_season(dt.date(2026, 11, 10)), (2026, 2))
        self.assertEqual(m.latest_season(dt.date(2027, 2, 1)), (2026, 3))
        self.assertEqual(m.latest_season(dt.date(2027, 4, 2)), (2026, 4))

    def test_co_id(self):
        self.assertEqual(m.co_id("6669.TW"), "6669")
        self.assertEqual(m.co_id("7734.TWO"), "7734")


if __name__ == "__main__":
    unittest.main()
