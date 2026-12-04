"""build_ipo_history: the US venue retry and the direct-listing size rule (offline)."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import build_ipo_history as b  # noqa: E402


def row(**kw):
    r = dict(cc="US", is_spac=False, name="Acme Robotics Inc.", tv_symbol="AMEX:ACME")
    r.update(kw)
    return r


class TestUsVenueRetry(unittest.TestCase):
    def scan(self, answers):
        calls = []

        def fake(tickers, columns):
            calls.append(sorted(tickers))
            return {t: answers[t] for t in tickers if t in answers}
        return fake, calls

    def test_a_deal_listed_on_another_venue_is_found(self):
        fake, calls = self.scan({"NASDAQ:ACME": {"close": 4.2, "description": "Acme Robotics Inc"}})
        res = {}
        moved = b.retry_us_venues([row()], res, scan=fake, sleep=lambda s: None)
        self.assertEqual(moved, {"AMEX:ACME": "NASDAQ:ACME"})
        self.assertIn("NASDAQ:ACME", res)
        self.assertEqual(calls, [["NASDAQ:ACME", "NYSE:ACME"]])          # the two other venues only

    def test_a_reused_ticker_under_another_name_is_not_taken(self):
        fake, _ = self.scan({"NYSE:ACME": {"close": 30.0, "description": "Zenith Bank Holdings"}})
        self.assertEqual(b.retry_us_venues([row()], {}, scan=fake, sleep=lambda s: None), {})

    def test_known_symbols_spacs_and_other_markets_are_not_retried(self):
        fake, calls = self.scan({})
        rows = [row(tv_symbol="NASDAQ:KNWN"), row(is_spac=True), row(cc="JP", tv_symbol="TSE:1234")]
        self.assertEqual(b.retry_us_venues(rows, {"NASDAQ:KNWN": {}}, scan=fake, sleep=lambda s: None), {})
        self.assertEqual(calls, [])

    def test_name_key_skips_articles(self):
        self.assertEqual(b._name_key("The Real Good Food Company"), "real")
        self.assertEqual(b._name_key(None), "")


class TestDirectListingSize(unittest.TestCase):
    def test_a_direct_listing_has_no_size_even_one_a_merge_carried(self):
        r = dict(cc="US", currency="USD", is_direct=True, deal_size_lc=28.7e9, deal_size_usd=28.7e9, list_date="2021-04-14")
        b.apply_fx([r], fx=None)
        self.assertIsNone(r["deal_size_lc"])
        self.assertIsNone(r["deal_size_usd"])

    def test_an_offering_keeps_its_size(self):
        r = dict(cc="US", currency="USD", deal_size_lc=11.9e9, deal_size_usd=None, list_date="2021-11-10")
        b.apply_fx([r], fx=None)
        self.assertEqual(r["deal_size_usd"], 11.9e9)


class TestSizeGuard(unittest.TestCase):
    def test_a_deal_over_ten_times_the_company_at_its_offer_is_blanked(self):
        # Bansal Wire 2024 as built on 2026-10-17: $22.8 bn raised by a company worth $86.7 m at its offer price
        r = dict(id="in:BANSALWIRE", deal_size_lc=1.9072e12, deal_size_usd=22821847907, mcap_usd=104348698, since_ret=0.204)
        out = b.guard_sizes([r])
        self.assertEqual([(x["id"], x["x"]) for x in out], [("in:BANSALWIRE", 263.3)])
        self.assertIsNone(r["deal_size_lc"])
        self.assertIsNone(r["deal_size_usd"])

    def test_plausible_or_uncheckable_sizes_stay(self):
        ok = dict(id="in:BANSALWIRE", deal_size_lc=7.45e9, deal_size_usd=89e6, mcap_usd=104348698, since_ret=0.204)
        spac = dict(id="us:WTGUU", deal_size_lc=50e6, deal_size_usd=50e6, mcap_usd=20e6, since_ret=0.25)   # 3.1×
        no_cap = dict(id="in:X", deal_size_lc=5e12, deal_size_usd=60e9, mcap_usd=None, since_ret=0.1)
        no_since = dict(id="in:Y", deal_size_lc=5e12, deal_size_usd=60e9, mcap_usd=1e8, since_ret=None)
        self.assertEqual(b.guard_sizes([ok, spac, no_cap, no_since]), [])
        self.assertEqual((ok["deal_size_usd"], no_cap["deal_size_usd"]), (89e6, 60e9))


if __name__ == "__main__":
    unittest.main()
