"""Locks down: pipeline/make_watchlists.region_map (2026-10-07).

INCIDENT. watchlists.json's `regions` map came from a hard-coded suffix list
written for the eight-market tape: .DE/.PA/.SW/.MI/.MC/.CO/.OL/.WA/.HE, .AX
and .SS/.SZ all fell through to "US" and .AS/.ST/.L collapsed to "Europe", so
10,274 of 16,654 symbols were tagged US (3,703 are) and the picker nested
CN_Listed, AU_Listed and every continental European index under the United
States; the Model Hub market select and the Companies region tags read the
same map. Measured 2026-10-07.

REAL FUNCTION UNDER TEST: make_watchlists.region_map against a temp
universe.csv (config.UNIVERSE_CSV is not touched). No parquet, no network.

Hand computation --------------------------------------------------------------
  SAP.DE    tagged Germany     -> Germany     (universe.csv wins)
  AAPL      tagged US          -> US
  BESI.AS   tagged Europe      -> Netherlands (legacy bucket -> suffix table)
  SIVE.ST   tagged Europe      -> Sweden
  NA.TO     tagged ""          -> Canada      (blank -> suffix; "NA" is a real
                                              ticker and must never read as NaN)
  C/PN      not in universe    -> US          (unsuffixed -> US)
  0001.HK   not in universe    -> Hong Kong
  6488.TWO  not in universe    -> Taiwan      (.TWO beats .TW: longest suffix)
  VNM.XY    tagged Vietnam     -> Vietnam     (an unknown market tag is kept,
                                              never silently re-tagged US)
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import make_watchlists as mw           # noqa: E402
import markets                         # noqa: E402

UNIVERSE = (
    "symbol,name,sector,industry,earnings_date,lists,region,earn_est\n"
    "SAP.DE,SAP,Information Technology,Software,,,Germany,\n"
    "AAPL,Apple,Information Technology,Hardware,,,US,\n"
    "BESI.AS,BE Semiconductor,Information Technology,Semis,,WL_1,Europe,\n"
    "SIVE.ST,SIVE.ST,Information Technology,Semis,,WL_4,Europe,\n"
    "NA.TO,National Bank,Financials,Banks,,,,\n"
    "VNM.XY,Some Name,Energy,Oil,,,Vietnam,\n"
)
SYMS = ["SAP.DE", "AAPL", "BESI.AS", "SIVE.ST", "NA.TO", "C/PN", "0001.HK",
        "6488.TWO", "VNM.XY"]


class RegionMapTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.csv = Path(self.tmp.name) / "universe.csv"
        self.csv.write_text(UNIVERSE)

    def tearDown(self):
        self.tmp.cleanup()

    def test_universe_tag_wins_blank_legacy_and_absent_fall_back_to_suffix(self):
        regions, fell = mw.region_map(SYMS, universe_csv=self.csv)
        self.assertEqual(regions, {
            "SAP.DE": "Germany", "AAPL": "US",
            "BESI.AS": "Netherlands", "SIVE.ST": "Sweden",
            "NA.TO": "Canada", "C/PN": "US", "0001.HK": "Hong Kong",
            "6488.TWO": "Taiwan", "VNM.XY": "Vietnam",
        })
        # the report names every row the column did not decide, with its tag
        self.assertEqual(fell, {"BESI.AS": "Europe", "SIVE.ST": "Europe",
                                "NA.TO": "", "C/PN": None, "0001.HK": None,
                                "6488.TWO": None})
        self.assertNotIn("Europe", regions.values())

    def test_missing_universe_file_falls_back_for_every_symbol(self):
        regions, fell = mw.region_map(SYMS, universe_csv=self.csv.with_name("nope.csv"))
        self.assertEqual(set(fell), set(SYMS))
        self.assertEqual(regions["SAP.DE"], "Germany")   # suffix table still right
        self.assertEqual(regions["VNM.XY"], "US")        # unknown suffix: the honest default

    def test_region_strings_are_the_market_keys_every_engine_uses(self):
        # the picker and the Model Hub compare these as plain strings, so the
        # value written here must be the exact key markets.MARKETS prices by
        self.assertEqual(len(mw.REGIONS), 22)
        for key, m in markets.MARKETS.items():
            self.assertEqual(key, m["region"])
        self.assertTrue(mw.LEGACY_BUCKETS.isdisjoint(mw.REGIONS))
        self.assertEqual(set(mw.region_map(["ABC.AX", "000001.SZ"],
                                           universe_csv=self.csv)[0].values()),
                         {"Australia", "China"})


if __name__ == "__main__":
    unittest.main()
