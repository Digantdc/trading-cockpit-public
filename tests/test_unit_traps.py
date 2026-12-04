"""Locks down: qa_checks.py C6 ("unit traps") and pipeline/common.py's own
documented incidents in the same block:

  * GBX PENCE TRAP -- the London Stock Exchange quotes PRICE in pence while
    market cap is reported in pounds. `common.price_divisor()` (for anything
    derived from `close`) applies a x100 minor-unit correction that
    `common.usd_divisor()` (for market caps, already in the major unit)
    deliberately does not. Getting this backwards was measured (common.py:180)
    to overstate London's dollar volume by EXACTLY 100x: $654bn/day against a
    true $9.0bn.

  * KRW/JPY SCALE -- before FX conversion was applied at all, the $10M
    liquidity gate was ~96x too lenient for India and ~1,480x too lenient for
    Korea (common.py:156-157) because native close x volume was treated as a
    dollar value with no conversion. This suite checks the conversion lands at
    the right ORDER OF MAGNITUDE, not 1000x (or 1,000,000x) off in either
    direction.

REAL FUNCTIONS UNDER TEST: `pipeline/common.usd_divisor`, `.price_divisor`,
and the `_VAL_CCY` / `_MINOR_UNIT` tables they read. `_FX_LATEST` (the
process-local rate cache) is set directly in each test so nothing here touches
network or the fx_series.parquet file -- offline and deterministic.

Hand computation (GBX) -----------------------------------------------------
  Rate fixture: GBP 0.79 per USD (1 GBP = 1/0.79 = 1.265822... USD).
  price_divisor("*.L") = usd_divisor * 100 = 79.0
  A UK quote of 5000 pence (= GBP 50.00) in USD:
      5000 / 79.0 = 63.291139... USD   (= 50.00 GBP * 1.265822 USD/GBP, matches)
  The historical bug (using usd_divisor instead of price_divisor on a PRICE):
      5000 / 0.79 = 6329.11... USD  =  exactly 100x the correct figure.

Hand computation (KRW) ------------------------------------------------------
  Rate fixture: KRW 1350 per USD.
  A market cap of KRW 1,350,000,000,000 (1.35 trillion) in USD:
      1,350,000,000,000 / 1350 = 1,000,000,000  ==  exactly USD 1.00bn
  (round numbers chosen by construction so the result is exact, not approx).
"""
import sys
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "pipeline"))

import common  # noqa: E402


class UnitTraps(unittest.TestCase):
    def setUp(self):
        # Never touch data/fx_series.parquet or the network: seed the
        # process-local rate cache directly, and restore it afterwards so
        # test order/isolation never depends on which test ran first.
        self._saved_fx_latest = common._FX_LATEST
        common._FX_LATEST = {"GBP": 0.79, "KRW": 1350.0, "JPY": 148.0}

    def tearDown(self):
        common._FX_LATEST = self._saved_fx_latest

    def test_currency_suffix_mapping_covers_the_gbx_and_krw_jpy_listings(self):
        """The suffix table is the first place this trap can reappear: if
        ".L" stops mapping to GBP, or ".KS"/".KQ"/".T" stop mapping to
        KRW/KRW/JPY, every downstream conversion silently falls back to
        usd_divisor's ccy=None branch (a bare 1.0 -- treating pence/won/yen
        as if they were dollars)."""
        self.assertEqual(common._VAL_CCY[".L"], "GBP")
        self.assertEqual(common._VAL_CCY[".KS"], "KRW")
        self.assertEqual(common._VAL_CCY[".KQ"], "KRW")
        self.assertEqual(common._VAL_CCY[".T"], "JPY")
        # the pence correction must be scoped to LSE only
        self.assertEqual(common._MINOR_UNIT, {".L": 100.0})

    def test_gbx_pence_price_conversion_is_correct(self):
        """price_divisor() must include the x100 pence factor on top of the
        plain GBP rate, and a real pence price must convert to the correct
        USD figure through it."""
        self.assertAlmostEqual(common.usd_divisor("AZN.L"), 0.79, places=9)
        self.assertAlmostEqual(common.price_divisor("AZN.L"), 79.0, places=9)

        pence_price = 5000.0
        usd_price = pence_price / common.price_divisor("AZN.L")
        self.assertAlmostEqual(usd_price, 63.291139, places=5)

    def test_usd_divisor_excludes_the_pence_factor_for_market_cap(self):
        """Market cap already arrives in POUNDS, not pence, so usd_divisor
        (used for cap / EV / revenue -- anything NOT derived from `close`)
        must NOT apply the x100 minor-unit correction. This is the other
        half of the trap: the two functions must disagree by exactly 100x on
        an LSE symbol, or one of them is wrong."""
        ratio = common.price_divisor("VOD.L") / common.usd_divisor("VOD.L")
        self.assertAlmostEqual(ratio, 100.0, places=9)

    def test_using_the_wrong_divisor_on_a_price_reproduces_the_100x_bug(self):
        """Direct reproduction of the measured incident (common.py:180-181):
        applying usd_divisor (no pence correction) to a quantity derived from
        `close` overstates the USD figure by exactly 100x -- this is the
        "getting this backwards" failure mode, characterised precisely so a
        regression is unambiguous rather than "off by some amount"."""
        pence_price = 5000.0
        correct_usd = pence_price / common.price_divisor("AZN.L")
        wrong_usd = pence_price / common.usd_divisor("AZN.L")   # the bug
        self.assertAlmostEqual(wrong_usd / correct_usd, 100.0, places=6)

    def test_krw_market_cap_is_not_1000x_wrong(self):
        """A large-round-number KRW market cap must convert to the exact
        expected USD figure, and explicitly NOT land 1000x (or 1e6x) off in
        either direction -- the shape of a units/scale mistake between won
        and "won in thousands", or a stray factor from an earlier per-mille
        liquidity-gate style bug (common.py:156-157)."""
        krw_cap = 1_350_000_000_000.0   # KRW 1.35 trillion
        usd_cap = krw_cap / common.usd_divisor("005930.KS")
        self.assertAlmostEqual(usd_cap, 1_000_000_000.0, places=2)

        # explicitly rule out the two ways this has historically gone wrong
        self.assertNotAlmostEqual(usd_cap, 1_000_000.0, places=0)          # 1000x too small
        self.assertNotAlmostEqual(usd_cap, 1_000_000_000_000.0, places=0)  # 1000x too large

    def test_symbol_with_no_suffix_is_treated_as_already_usd(self):
        """Sanity baseline: a plain US ticker has no currency suffix, so both
        divisors must be 1.0 -- confirms the whole apparatus is opt-in per
        suffix, not a blanket correction that could mis-fire on US names."""
        self.assertEqual(common.usd_divisor("AAPL"), 1.0)
        self.assertEqual(common.price_divisor("AAPL"), 1.0)


if __name__ == "__main__":
    unittest.main()
