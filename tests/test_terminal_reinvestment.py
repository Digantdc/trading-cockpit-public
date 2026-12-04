"""Locks down: CAPITAL_METRICS_AUDIT.md §2.1 / §8 -- "the terminal assumes
growth is free." Terminal free cash flow used to be set equal to the final
explicit NOPAT/FCF grown at g, with NO deduction for the reinvestment that
growth actually requires (sustainable growth is an identity: g = reinvestment
rate x ROIC). The audit's own table (§2.1):

    ROIC bucket   median ROIC   terminal cash flow overstated by
    ~12%          ~12%          +50%
    ~8%           ~8%           +100%
    <6%           5.2%          +339%

measured at the file's assumed terminal growth bar (TERMINAL_G_BAR = 4%,
pipeline/fetch_valuation.py:170). Fixing it moved median implied perpetuity
growth +1.8pp, median Req g from 1.6% to 16.4%pts-equivalent, and flipped 281
of 918 negative hurdles positive (CAPITAL_METRICS_AUDIT.md, opening table).

REAL FUNCTION UNDER TEST: `pipeline/fetch_valuation.terminal_value(f, g, wacc,
roic_t)`, current source:

    rr = (g / roic_t).clip(lower=0, upper=MAX_REINVEST)
    return f * (1 + g) * (1 - rr) / (wacc - g)

The `(1 - rr)` factor is "the one line that was missing" per its own
docstring -- this suite exists so it can never go missing again.

Hand computation of the audit's own 100% / 50% rows, f=1, g=4% ---------------
  naive (zero-reinvestment) TV = f*(1+g)/(wacc-g)          -- wacc cancels out
                                  of the OVERSTATEMENT ratio entirely, since
                                  naive/correct = 1/(1-rr) = 1/(1 - g/ROIC)
  ROIC=8%:  rr = 0.04/0.08 = 0.50   -> naive/correct - 1 = 0.50/0.50 = 100.0%
  ROIC=12%: rr = 0.04/0.12 = 0.3333 -> naive/correct - 1 = 0.3333/0.6667 = 50.0%
(independently verified against the live function below, not just by algebra)
"""
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "pipeline"))

import pandas as pd  # noqa: E402

import fetch_valuation as fv  # noqa: E402


def naive_terminal_value(f, g, wacc):
    """The PRE-FIX formula: terminal FCF = f*(1+g), no reinvestment charge.
    Kept here only as the "what it used to do" comparator -- never imported
    from pipeline, because pipeline no longer contains this formula."""
    return f * (1 + g) / (wacc - g)


class TerminalReinvestment(unittest.TestCase):
    def test_reinvestment_haircut_matches_the_audited_overstatement(self):
        """Reproduces CAPITAL_METRICS_AUDIT.md §2.1's own worked figures
        (100% at 8% ROIC, 50% at ~12% ROIC) to the decimal, at the file's
        own g=4% terminal bar."""
        f = pd.Series([1.0, 1.0])
        g = pd.Series([0.04, 0.04])
        wacc = pd.Series([0.10, 0.10])
        roic_t = pd.Series([0.08, 0.12])

        correct = fv.terminal_value(f, g, wacc, roic_t)
        naive = naive_terminal_value(f, g, wacc)
        overstatement_pct = (naive / correct - 1.0) * 100.0

        self.assertAlmostEqual(overstatement_pct.iloc[0], 100.0, places=6)
        self.assertAlmostEqual(overstatement_pct.iloc[1], 50.0, places=6)

    def test_zero_reinvestment_terminal_is_never_smaller(self):
        """"A zero-reinvestment terminal is strictly larger" -- true for ANY
        positive growth rate, regardless of the ROIC/WACC relationship,
        because correct = naive * (1 - rr) and rr > 0 whenever g > 0. Swept
        across a small grid straddling ROIC below, at, and above WACC."""
        wacc = 0.10
        for roic_t_val in (0.06, 0.08, 0.10, 0.12, 0.20):
            for g_val in (0.01, 0.02, 0.03, 0.04, 0.05):
                f = pd.Series([1.0])
                g = pd.Series([g_val])
                w = pd.Series([wacc])
                rt = pd.Series([roic_t_val])
                correct = fv.terminal_value(f, g, w, rt).iloc[0]
                naive = naive_terminal_value(f, g, w).iloc[0]
                with self.subTest(roic_t=roic_t_val, g=g_val):
                    self.assertLess(correct, naive)

    def test_terminal_value_falls_as_growth_rises_when_roic_below_wacc(self):
        """The core economic fix: once the terminal has to fund its own
        growth, growing INTO a business that does not clear its cost of
        capital DESTROYS value -- the opposite of the old formula, where
        more growth always meant a bigger terminal (see the contrasting
        assertion on `naive_terminal_value` below, over the identical grid).

        Tested at ROIC=8% strictly below WACC=10% (the audit's own worst
        bucket is ROIC 5.2%, comfortably in this regime). At ROIC exactly
        equal to WACC the two effects partially cancel (TV reduces to
        f*(1+g)/WACC, which still drifts up slightly through the numerator);
        the strictly-below case is the one that is unambiguous and it is
        also where the audit's real, documented overstatements live."""
        f = pd.Series([1.0] * 6)
        wacc = pd.Series([0.10] * 6)
        roic_t = pd.Series([0.08] * 6)
        g = pd.Series([0.00, 0.02, 0.04, 0.05, 0.06, 0.07])

        correct = fv.terminal_value(f, g, wacc, roic_t)
        naive = naive_terminal_value(f, g, wacc)

        correct_diffs = correct.diff().dropna()
        naive_diffs = naive.diff().dropna()

        self.assertTrue((correct_diffs < 0).all(),
                         f"reinvestment-consistent TV should fall as g rises: {correct.tolist()}")
        self.assertTrue((naive_diffs > 0).all(),
                         f"zero-reinvestment TV should rise as g rises: {naive.tolist()}")


if __name__ == "__main__":
    unittest.main()
