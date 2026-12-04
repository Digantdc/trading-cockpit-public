"""wacc_beta(): 5-year beta, else 1-year, else a relevered peer beta (2026-10-30)."""
import os
import sys
import unittest

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "pipeline"))
import fetch_valuation as fv          # noqa: E402


def frame(rows):
    cols = ["beta5", "beta1", "debt", "mcap", "_peer"]
    return pd.DataFrame(rows, columns=cols)


class WaccBeta(unittest.TestCase):
    def test_chain_and_relevering(self):
        tax = 0.25
        # ten debt-free Telecom peers at 1.0 and ten Energy peers at 2.0
        rows = [[1.0, 1.0, 0.0, 100.0, "Telecom"] for _ in range(10)]
        rows += [[2.0, 2.0, 0.0, 100.0, "Energy"] for _ in range(10)]
        rows += [
            [0.8, 1.4, 0.0, 100.0, "Telecom"],          # 5-year wins
            [np.nan, 1.4, 0.0, 100.0, "Telecom"],       # 1-year next
            [np.nan, np.nan, 50.0, 100.0, "Telecom"],   # peer 1.0 relevered at D/E 0.5
            [np.nan, np.nan, 0.0, 100.0, "Tiny"],       # <8 peers -> whole market
        ]
        beta, src = fv.wacc_beta(frame(rows), tax)
        self.assertAlmostEqual(beta.iloc[20], 0.8)
        self.assertEqual(src.iloc[20], "5y")
        self.assertAlmostEqual(beta.iloc[21], 1.4)
        self.assertEqual(src.iloc[21], "1y")
        self.assertAlmostEqual(beta.iloc[22], 1.0 * (1 + (1 - tax) * 0.5))
        self.assertEqual(src.iloc[22], "peer")
        mkt = float(pd.Series([1.0] * 10 + [2.0] * 10 + [0.8]).median())
        self.assertAlmostEqual(beta.iloc[23], mkt)
        self.assertEqual(src.iloc[23], "peer")

    def test_no_sector_column_uses_market(self):
        rows = [[1.2, 1.2, 0.0, 100.0, None] for _ in range(3)] + \
               [[np.nan, np.nan, 0.0, 100.0, None]]
        d = frame(rows).drop(columns=["_peer"])
        beta, src = fv.wacc_beta(d, 0.2)
        self.assertAlmostEqual(beta.iloc[3], 1.2)
        self.assertEqual(src.iloc[3], "peer")


if __name__ == "__main__":
    unittest.main()
