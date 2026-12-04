"""Locks down: GLOBAL_FUNDAMENTALS_PLAN.md §4 ("Percentile pooling = sector x
market, measured not asserted"). Median P/B *inside Health Care alone* runs
1.61 in Japan against 6.51 in India -- a 4x spread in one sector. Pooling
percentiles globally would "paint every Japanese and Hong Kong name green on
value and every Indian name red -- a country bet wearing the label of stock
selection." Percentiles must therefore pool WITHIN SECTOR x MARKET (the `_p`
suffix) as the primary shade, with a separate, never-blended GLOBAL-sector
percentile (`_g`) for the cross-market question.

REAL FUNCTION UNDER TEST: `pipeline/fetch_fundamentals.pct_ranks(d)`, which
already implements exactly this split (both `_p` and `_g` columns, per field
in `PCT_FIELDS`), gated by `MIN_SECTOR_N=8` / `MIN_GLOBAL_N=30`.

Fixture (hand-built, using the plan's own Health Care / P/B example) --------
  Japan Health Care (8 names, CHEAP cluster):  P/B = 1.0, 1.1, ..., 1.8
  India Health Care (8 names, EXPENSIVE cluster): P/B = 5.0, 5.5, ..., 8.5
  US Health Care filler (20 names, spread 0.9-4.75) -- pads the GLOBAL sector
    pool past MIN_GLOBAL_N=30 (8+8+20=36 total) without colliding with either
    cluster's exact values, so every rank below is tie-free and exact.

pct_ranks() orients pb so 100 = cheapest (higher_better=False -> rank is
computed with ascending=False, so the CHEAPEST name in a pool gets rank N,
i.e. pct=100; the priciest gets rank 1, i.e. pct=1/N).

Hand computation, target = an India name at P/B=6.5 (middle of its home pack):
  WITHIN INDIA (8 names: 5.0,5.5,6.0,6.5,7.0,7.5,8.0,8.5): 6.5 is the 4th
  cheapest / 5th priciest -> descending rank 5 of 8 -> pct = 5/8 = 62.5
  GLOBALLY (36 names, sorted ascending, 6.5 sits at position 32 of 36 with
  exactly 4 names pricier still (7.0,7.5,8.0,8.5) -> descending rank 5 of 36
  -> pct = 5/36 = 13.888... -> rounds to 13.9

  62.5 (looks like a decent, middling value name AT HOME) vs 13.9 (looks like
  one of the most expensive Health Care names on EARTH) -- same company, same
  P/B, same day.

Mirror check, target = the priciest Japan name at P/B=1.8:
  WITHIN JAPAN (8 names, all <= 1.8): priciest of its own pack -> descending
  rank 1 of 8 -> pct = 1/8 = 12.5  (looks like the WORST value name at home)
  GLOBALLY: 24 of the 36 names are >= 1.8 (all 8 India + all 8 Japan
  including itself + 8 of the 20 US names run cheaper, i.e. 12 of the 20 US
  names are >= 1.8) -> descending rank 24 of 36 -> pct = 24/36 = 66.666... ->
  rounds to 66.7  (looks like an ABOVE-AVERAGE value name globally)
  This is the plan's own failure mode in miniature: a global pool paints the
  Japanese name green (66.7) when, against its actual domestic peer set, it
  is the single most expensive name in the room (12.5).
"""
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "pipeline"))

import pandas as pd  # noqa: E402

import fetch_fundamentals as ff  # noqa: E402


def _health_care_fixture():
    japan_pb = [1.0, 1.1, 1.2, 1.3, 1.4, 1.5, 1.6, 1.8]
    india_pb = [5.0, 5.5, 6.0, 6.5, 7.0, 7.5, 8.0, 8.5]
    us_pb = [0.9, 1.15, 1.35, 1.55, 1.75, 1.95, 2.15, 2.35, 2.55, 2.75,
             2.95, 3.15, 3.35, 3.55, 3.75, 3.95, 4.15, 4.35, 4.55, 4.75]
    rows = (
        [{"symbol": f"JP{i}", "market": "Japan", "sector": "Health Care", "pb": v}
         for i, v in enumerate(japan_pb)]
        + [{"symbol": f"IN{i}", "market": "India", "sector": "Health Care", "pb": v}
           for i, v in enumerate(india_pb)]
        + [{"symbol": f"US{i}", "market": "US", "sector": "Health Care", "pb": v}
           for i, v in enumerate(us_pb)]
    )
    return pd.DataFrame(rows)


class PercentilePooling(unittest.TestCase):
    def setUp(self):
        self.fixture = _health_care_fixture()
        self.assertEqual(len(self.fixture), 36)   # >= MIN_GLOBAL_N=30, each
        self.assertEqual(ff.MIN_SECTOR_N, 8)       # market group == MIN_SECTOR_N=8
        self.assertEqual(ff.MIN_GLOBAL_N, 30)

    def test_company_sits_at_a_different_percentile_at_home_than_globally(self):
        """The India P/B=6.5 name: mid-pack (62.5) within its own market x
        sector pool, but bottom-of-the-barrel expensive (13.9) pooled
        globally by sector alone."""
        out = ff.pct_ranks(self.fixture.copy())
        row = out[(out["market"] == "India") & (out["pb"] == 6.5)].iloc[0]

        self.assertAlmostEqual(row["pb_p"], 62.5, places=6)
        self.assertAlmostEqual(row["pb_g"], 13.9, places=6)
        # not just "different" -- a country-sized gap, per the plan's own 4x
        # framing (a >40-point percentile swing on the identical P/B).
        self.assertGreater(row["pb_p"] - row["pb_g"], 40.0)

    def test_global_pool_paints_the_wrong_country_picture_in_both_directions(self):
        """Mirror of the above: the priciest Japan name at home (12.5) reads
        as comfortably-cheap globally (66.7) -- exactly the plan's "paints
        every Japanese name green" concern, reproduced on a fixture built
        from its own numbers."""
        out = ff.pct_ranks(self.fixture.copy())
        row = out[(out["market"] == "Japan") & (out["pb"] == 1.8)].iloc[0]

        self.assertAlmostEqual(row["pb_p"], 12.5, places=6)
        self.assertAlmostEqual(row["pb_g"], 66.7, places=6)
        self.assertGreater(row["pb_g"] - row["pb_p"], 40.0)


if __name__ == "__main__":
    unittest.main()
