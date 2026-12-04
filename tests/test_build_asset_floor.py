"""tests/test_build_asset_floor.py — the ▣ Asset floor feed (pipeline/build_asset_floor.py, lane AF 2026-10-01).

No network and no real feeds: every case is a hand-built fixture. Locks down the study's tier rules
(deep-value-lab/docs/FINDINGS_2026-10-01.md §7), the Read vocabulary's precedence, the earnings-yield
and 12-1 momentum arithmetic, the size buckets, the duplicate-line drop, the per-market board counts,
the wire encoding (no sign lost: a tiny profit stays a profit, a dilution stays a dilution) and the
atomic write.

    python3 -m pytest -q tests/test_build_asset_floor.py
    python3 -m unittest tests.test_build_asset_floor -v
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import build_asset_floor as af  # noqa: E402


def fund_row(market="US", mcap=1e9, pb=1.0, pe=10.0, shy=1.0, f_score=3, de=0.5, dup=0.0):
    return {"market": market, "mcap": mcap, "pb": pb, "pe": pe, "shy": shy, "f_score": f_score,
            "de": de, "dup": dup}


def vm_row(ptbv=1.2, floor_pct=40.0, route="industrial", sector="Industrials", industry="Machinery",
           close=10.0):
    return {"ptbv": ptbv, "floor_pct": floor_pct, "route": route, "sector": sector, "industry": industry,
            "close": close}


class RuleTests(unittest.TestCase):
    def test_earnings_yield_only_for_positive_pe(self):
        self.assertAlmostEqual(af.earnings_yield(10), 0.1)
        self.assertIsNone(af.earnings_yield(0))
        self.assertIsNone(af.earnings_yield(-8))
        self.assertIsNone(af.earnings_yield(None))
        self.assertIsNone(af.earnings_yield(float("nan")))
        self.assertIsNone(af.earnings_yield(True))          # a bool is not a P/E

    def test_tier_rules_and_precedence(self):
        # Tier 3: floor >= 100 and any profit — wins even when Tier 2/1 also hold
        self.assertEqual(af.tier_of(100.0, 0.3, 0.2, 0.25), 3)
        self.assertEqual(af.tier_of(150.0, None, None, 0.001), 3)
        # floor >= 100 but a loss: not Tier 3; falls through to the others (which also need ey)
        self.assertEqual(af.tier_of(150.0, 0.3, 0.2, None), 0)
        # Tier 2 boundaries: ptbv strictly under 0.67, ey strictly over 10%
        self.assertEqual(af.tier_of(50.0, 0.66, 0.6, 0.11), 2)
        self.assertEqual(af.tier_of(50.0, 0.67, 0.6, 0.11), 0)
        self.assertEqual(af.tier_of(50.0, 0.5, 0.6, 0.10), 0)
        self.assertEqual(af.tier_of(50.0, -0.4, 0.6, 0.5), 0)     # negative tangible book is no floor
        # Tier 1 boundaries: pb strictly under 0.5, ey at least 20%
        self.assertEqual(af.tier_of(None, None, 0.49, 0.20), 1)
        self.assertEqual(af.tier_of(None, None, 0.50, 0.25), 0)
        self.assertEqual(af.tier_of(None, None, 0.40, 0.199), 0)
        self.assertEqual(af.tier_of(None, None, -0.2, 0.9), 0)
        # Tier 2 beats Tier 1 when both hold
        self.assertEqual(af.tier_of(None, 0.6, 0.45, 0.30), 2)

    def test_read_vocabulary_first_match_wins(self):
        self.assertEqual(af.read_of(100.0, 0.5, 0.4), "floor")
        self.assertEqual(af.read_of(99.9, 0.99, 0.8), "below_tbv")
        self.assertEqual(af.read_of(None, 1.2, 0.9), "below_book")      # book cushion is intangibles
        self.assertEqual(af.read_of(None, None, 0.9), "below_book")     # tangible book unknown
        self.assertEqual(af.read_of(None, 1.0, 1.0), "asset_rich")
        self.assertEqual(af.read_of(None, 1.49, 1.2), "asset_rich")
        self.assertIsNone(af.read_of(None, 1.5, 1.2))
        self.assertIsNone(af.read_of(None, -2.0, -1.0))                 # negative book never "below book"
        self.assertIsNone(af.read_of(None, None, None))

    def test_mom_12_1_is_close_21_over_close_252(self):
        # close 252 ago = 100, 21 ago = 150, today = 120 -> r_1y = +20%, r_1m = -20%, 12-1 = +50%
        self.assertAlmostEqual(af.mom_12_1(20.0, -20.0), 50.0)
        self.assertAlmostEqual(af.mom_12_1(0.0, 0.0), 0.0)
        self.assertIsNone(af.mom_12_1(None, 5.0))
        self.assertIsNone(af.mom_12_1(10.0, -100.0))                    # a zero base is undefined

    def test_size_buckets_edges(self):
        self.assertEqual(af.size_bucket(49.9e6), 0)
        self.assertEqual(af.size_bucket(50e6), 1)
        self.assertEqual(af.size_bucket(299.9e6), 1)
        self.assertEqual(af.size_bucket(300e6), 2)
        self.assertEqual(af.size_bucket(2e9), 3)
        self.assertEqual(af.size_bucket(10e9), 4)
        self.assertIsNone(af.size_bucket(None))
        self.assertIsNone(af.size_bucket(0))

    def test_floor_check_flags_floor_above_book(self):
        self.assertEqual(af.floor_check(235.1, 0.47), 1)                # 2.35x price vs book 2.13x
        self.assertIsNone(af.floor_check(116.1, 0.5))                   # 1.16x vs 2.0x: consistent
        self.assertIsNone(af.floor_check(102.0, 1.02))                  # within the 5% tolerance
        self.assertIsNone(af.floor_check(None, 0.5))
        self.assertIsNone(af.floor_check(150.0, -1.0))


class BuildTests(unittest.TestCase):
    def setUp(self):
        self.fund = {"as_of": "2026-09-30", "rows": {
            "NETNET": fund_row(market="Hong Kong", mcap=200e6, pb=0.4, pe=5.0, shy=2.0),
            "TIER2": fund_row(market="Hong Kong", mcap=3e9, pb=0.6, pe=8.0, shy=-1.5),
            "TIER1": fund_row(market="US", mcap=20e9, pb=0.45, pe=4.0),
            "PLAIN": fund_row(market="US", mcap=40e6, pb=3.0, pe=25.0),
            "LOSS": fund_row(market="US", mcap=1e9, pb=0.3, pe=-4.0),
            "TWIN": fund_row(market="US", mcap=200e6, pb=0.4, pe=5.0, dup=1.0),     # cross-listing line
            "HUGEPE": fund_row(market="Korea", mcap=1e9, pb=0.9, pe=50000.0, shy=-0.001),
        }}
        self.vm = {"as_of": "2026-09-30", "scanner_as_of": "2026-09-30", "rows": {
            "NETNET": vm_row(ptbv=0.45, floor_pct=120.0),
            "TIER2": vm_row(ptbv=0.62, floor_pct=30.0),
            "TIER1": vm_row(ptbv=0.9, floor_pct=None, route="bank", sector="Financials"),
            "PLAIN": vm_row(ptbv=3.5, floor_pct=5.0),
            "LOSS": vm_row(ptbv=0.35, floor_pct=150.0),
            "TWIN": vm_row(ptbv=0.45, floor_pct=120.0),
            "HUGEPE": vm_row(ptbv=1.1, floor_pct=None, route="spac"),
        }}
        self.rot = {"as_of": "2026-09-30", "rows": [
            {"symbol": "NETNET", "region": "Hong Kong", "r_1y": 20.0, "r_1m": -20.0, "close": 9.0},
            {"symbol": "TIER1", "region": "United States", "r_1y": 10.0, "r_1m": 10.0},
        ]}
        self.payload, self.exact = af.build_with_rows(self.fund, self.vm, self.rot, built_at="2026-10-01T00:00:00+08:00")
        self.rows = {r["symbol"]: r for r in af.decode(self.payload)}

    def test_duplicates_dropped_and_counted(self):
        self.assertNotIn("TWIN", self.rows)
        self.assertEqual(self.payload["dropped_dups"], 1)
        self.assertEqual(self.payload["n"], 6)

    def test_rows_carry_tier_read_and_inputs(self):
        r = self.rows["NETNET"]
        self.assertEqual((r["tier"], r["read"]), (3, "floor"))
        self.assertAlmostEqual(r["ey"], 0.2)
        self.assertAlmostEqual(r["mom"], 50.0)
        self.assertEqual(r["mcap"], 200)                                # USD millions on the wire
        self.assertEqual(r["close"], 10.0)                              # valuation_models close wins
        self.assertEqual(r["sector"], "Industrials")
        self.assertEqual(self.rows["TIER2"]["tier"], 2)
        self.assertEqual(self.rows["TIER1"]["tier"], 1)
        self.assertEqual(self.rows["PLAIN"]["tier"], 0)
        self.assertIsNone(self.rows["PLAIN"]["read"])
        self.assertEqual(self.rows["PLAIN"]["size"], 0)
        self.assertEqual(self.rows["LOSS"]["tier"], 0)                  # floor but loss-making
        self.assertEqual(self.rows["LOSS"]["read"], "floor")
        self.assertIsNone(self.rows["LOSS"]["ey"])
        self.assertIsNone(self.rows["TIER2"]["mom"])                    # not on the rotation tape

    def test_rows_sorted_tier_then_earnings_yield(self):
        order = [r["symbol"] for r in af.decode(self.payload)]
        self.assertEqual(order[:3], ["NETNET", "TIER2", "TIER1"])

    def test_wire_keeps_signs(self):
        r = self.rows["HUGEPE"]
        self.assertGreater(r["ey"], 0)                                  # a P/E of 50,000 is still a profit
        self.assertLess(r["shy"], 0)                                    # a tiny dilution is still dilution
        self.assertEqual(r["fbook"], None)                              # spac route but no floor value
        self.assertEqual(af.wire("shy", -0.0), 0)
        self.assertEqual(json.dumps(af.wire("mom", -0.04)), "0")        # no "-0.0" on the wire

    def test_market_board_counts(self):
        mk = {m["market"]: m for m in self.payload["markets"]}
        hk = mk["Hong Kong"]
        self.assertEqual((hk["names"], hk["tier3"], hk["tier2"], hk["tier1"], hk["cands"]), (2, 1, 1, 0, 2))
        self.assertEqual(hk["region"], "Hong Kong")
        us = mk["US"]
        self.assertEqual(us["region"], "United States")
        self.assertEqual((us["names"], us["tier1"], us["below_book"], us["n_pb"]), (3, 1, 2, 3))
        self.assertAlmostEqual(us["pct_below_book"], 66.7)
        self.assertEqual(self.payload["markets"][0]["market"], "Hong Kong")    # most candidates first
        tot = self.payload["totals"]
        self.assertEqual((tot["names"], tot["cands"]), (6, 3))

    def test_self_checks_pass_and_catch_a_bad_tier(self):
        self.assertEqual(af.self_checks(self.payload, self.exact), [])
        bad = json.loads(af.dumps(self.payload))
        ti = bad["cols"].index("tier")
        bad["rows"][-1][ti] = 3                                         # a tier its rule does not support
        self.assertTrue(any("tier 3 without its rule" in f for f in af.self_checks(bad)))

    def test_payload_is_strict_json_with_baserates(self):
        text = af.dumps(self.payload)                                   # allow_nan=False would raise on NaN
        back = json.loads(text)
        self.assertIn("strip", back["baserates"])
        self.assertIn("nothing measured outside the US", back["baserates"]["strip"])
        self.assertEqual([t["tier"] for t in back["tiers"]], [3, 2, 1])
        self.assertEqual(back["size_buckets"][0], "<$50M")


class AtomicWriteTests(unittest.TestCase):
    def test_write_replaces_whole_file_and_leaves_no_temp(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "asset_floor.json"
            out.write_text("old")
            n = af.write_atomic(out, {"schema": 1, "rows": []})
            self.assertEqual(json.loads(out.read_text()), {"schema": 1, "rows": []})
            self.assertEqual(n, out.stat().st_size)
            self.assertEqual([p.name for p in Path(d).iterdir()], ["asset_floor.json"])


if __name__ == "__main__":
    unittest.main()
