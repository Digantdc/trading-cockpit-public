"""Locks down: pipeline/forward_record.py (lane D1) -- one forward-record scorer for every list-publishing model.

REAL FUNCTIONS UNDER TEST: nw_se, naive_se, modal, score_vintage, summarize, headline_list, dedupe_cooldown,
engine_forward_h, engine_se, write_atomic, build (synthetic panel, feeds patched to absent files) and, when the
local stores are present and the Hub was built on the same panel, the live parity with web/data/mrm_cards.json.
No network: synthetic frames, temp dirs, local files only.

Hand computation ------------------------------------------------------------------------------------------
  panel  30 business days from Mon 2026-01-05 (D0..D29); AAA = 100 + i, BBB = 200 + 2i (no bar on D5),
         CCC.NS (India) = 50 + i, DDD.KS (Korea, no local index); SPY = 400 + 2i, NIFTY = 1000 + 10i
  AAA, stamp D2, h 3   entry 102, exit D5 105        ret 3/102 = 2.9412%   SPY 6/404 = 1.4851%   x = 1.4560pp
  Saturday 01-10       entry Fri D4 = 104, exit D7 = 107
  BBB, stamp D2, h 3   no D5 bar: exit = D4 close 208, ret 4/204, stale_exit
  CCC.NS vs NIFTY      3/52 - 30/1020 = 5.7692% - 2.9412% = 2.8281pp ; vs SPY 5.7692% - 1.4851%
  NW of [1,2,3,4], 1 lag: m 2.5, g0 1.25, g1 0.3125, lrv 1.25 + 2 x 0.5 x 0.3125 = 1.5625, se = sqrt(1.5625/4) = 0.625
  naive of [1,2,3,4]: sd(ddof 1) 1.290994 / 2 = 0.645497
  stamp D28, h 3: two sessions short of the panel (ends Fri 02-13); Mon 02-16 is Presidents Day -> matures 02-18
"""
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import forward_record as fr  # noqa: E402

D = pd.bdate_range("2026-01-05", periods=30)
DS = [str(d.date()) for d in D]


def make_bars():
    rows = []
    for i, d in enumerate(D):
        rows.append(("AAA", d, 100.0 + i))
        if i != 5:
            rows.append(("BBB", d, 200.0 + 2 * i))
        rows.append(("CCC.NS", d, 50.0 + i))
        rows.append(("DDD.KS", d, 10.0 + i))
    long = pd.DataFrame(rows, columns=["symbol", "date", "close"])
    region = {"AAA": "US", "BBB": "US", "CCC.NS": "India", "DDD.KS": "Korea"}
    spy = pd.Series([400.0 + 2 * i for i in range(len(D))], index=D)
    nifty = pd.Series([1000.0 + 10 * i for i in range(len(D))], index=D)
    b = fr.Bars(long, region, spy, {"India": nifty})
    b.local_sym = {"India": "NSE:NIFTY (synthetic)"}
    return b


def scored(xs_pp, dates):
    """score_vintage()-shaped matured vintages, one pick each, x in pp."""
    return [{"date": d, "matured": True, "matures": None, "unpriced": [],
             "rows": [{"symbol": "AAA", "market": "US", "ret": x / 100, "bench": 0.0, "x": x / 100,
                       "stale_exit": False}]} for x, d in zip(xs_pp, dates)]


class StatsTest(unittest.TestCase):
    def test_nw_hand_value(self):
        self.assertAlmostEqual(fr.nw_se([1, 2, 3, 4], 1), 0.625, places=12)

    def test_nw_lag0_is_population_sd(self):
        xs = [0.3, -1.2, 2.5, 0.7, -0.4]
        self.assertAlmostEqual(fr.nw_se(xs, 0), float(np.std(xs, ddof=0)) / math.sqrt(len(xs)), places=12)

    def test_nw_matches_vectorised_bartlett(self):
        rng = np.random.default_rng(7)
        xs = list(np.cumsum(rng.normal(size=40)) * 0.1)
        L, n = 9, len(xs)
        d = np.asarray(xs) - np.mean(xs)
        g = [float(d[j:] @ d[:n - j]) / n for j in range(L + 1)]
        lrv = g[0] + 2 * sum((1 - j / (L + 1)) * g[j] for j in range(1, L + 1))
        self.assertAlmostEqual(fr.nw_se(xs, L), math.sqrt(lrv / n), places=12)

    def test_nw_nonpositive_lrv_is_none(self):
        self.assertIsNone(fr.nw_se([1.0, 1.0, 1.0], 1))

    def test_naive(self):
        self.assertAlmostEqual(fr.naive_se([1, 2, 3, 4]), 0.6454972243679028, places=12)
        self.assertIsNone(fr.naive_se([1.0]))

    def test_modal(self):
        self.assertEqual(fr.modal([1, 1, 2, 2, 3]), 1)
        self.assertEqual(fr.modal([5, 5, 1]), 5)
        self.assertIsNone(fr.modal([0, -1]))


class ScoreVintageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = make_bars()

    def row(self, v, sym):
        return next(r for r in v["rows"] if r["symbol"] == sym)

    def test_us_pick_close_to_close_vs_spy(self):
        v = fr.score_vintage(self.b, DS[2], [{"symbol": "AAA"}], 3)
        self.assertTrue(v["matured"])
        r = self.row(v, "AAA")
        self.assertAlmostEqual(r["ret"], 105 / 102 - 1, places=12)
        self.assertAlmostEqual(r["bench"], 410 / 404 - 1, places=12)
        self.assertAlmostEqual(100 * r["x"], 1.4560, places=3)
        self.assertFalse(r["stale_exit"])

    def test_weekend_stamp_enters_at_friday_close(self):
        v = fr.score_vintage(self.b, "2026-01-10", [{"symbol": "AAA"}], 3)
        self.assertAlmostEqual(self.row(v, "AAA")["ret"], 107 / 104 - 1, places=12)

    def test_missing_exit_bar_uses_last_close_and_flags_it(self):
        v = fr.score_vintage(self.b, DS[2], [{"symbol": "BBB"}], 3)
        r = self.row(v, "BBB")
        self.assertAlmostEqual(r["ret"], 208 / 204 - 1, places=12)
        self.assertTrue(r["stale_exit"])

    def test_non_us_pick_uses_local_index_or_spy(self):
        home = self.row(fr.score_vintage(self.b, DS[2], [{"symbol": "CCC.NS"}], 3), "CCC.NS")
        self.assertAlmostEqual(100 * home["x"], 100 * (3 / 52 - 30 / 1020), places=10)
        spy = self.row(fr.score_vintage(self.b, DS[2], [{"symbol": "CCC.NS"}], 3, "spy"), "CCC.NS")
        self.assertAlmostEqual(spy["x"], 3 / 52 - 6 / 404, places=12)

    def test_market_without_local_index_is_unpriced(self):
        v = fr.score_vintage(self.b, DS[2], [{"symbol": "AAA"}, {"symbol": "DDD.KS"}, {"symbol": "ZZZ"}], 3)
        self.assertEqual([r["symbol"] for r in v["rows"]], ["AAA"])
        why = dict(v["unpriced"])
        self.assertEqual(why["DDD.KS"], "no benchmark for Korea")
        self.assertEqual(why["ZZZ"], "no bars in the panel")

    def test_young_vintage_is_pending_with_holiday_aware_estimate(self):
        v = fr.score_vintage(self.b, DS[28], [{"symbol": "AAA"}], 3)
        self.assertIs(v["matured"], False)
        self.assertEqual(v["rows"], [])
        self.assertEqual(v["matures"], "2026-02-18")


class SummarizeTest(unittest.TestCase):
    cal = D.values.astype("datetime64[D]")

    def test_daily_lists_need_l_plus_3_for_nw(self):
        s = fr.summarize(scored([1, 2, 3, 4], DS[:4]), 3, self.cal)
        self.assertEqual(s["nw_lag"], 2)
        self.assertIsNone(s["se_nw"])
        self.assertIn("NW needs 5 matured vintages for 2 lags (have 4)", s["se_note"])
        self.assertEqual(s["se_naive"], round(fr.naive_se([1, 2, 3, 4]), 2))

    def test_daily_lists_nw_with_h_minus_1_lags(self):
        xs = [1.0, 2.5, 2.0, 3.5, 3.0, 4.5, 4.0]
        s = fr.summarize(scored(xs, DS[:7]), 3, self.cal)
        self.assertEqual(s["nw_lag"], 2)
        self.assertEqual(s["se_nw"], round(fr.nw_se(xs, 2), 2))
        self.assertEqual(s["excess_mean_pp"], round(float(np.mean(xs)), 2))
        self.assertEqual((s["n_vintages"], s["n_picks"], s["beat_rate"]), (7, 7, 1.0))
        self.assertEqual((s["first_vintage"], s["last_vintage"]), (DS[0], DS[6]))
        self.assertEqual(s["n_indep"], round((6 + 3 - 0) / 3, 1))
        self.assertEqual([v["date"] for v in s["by_vintage"]], DS[:7])

    def test_non_overlapping_lists_nw_equals_naive(self):
        s = fr.summarize(scored([1, -2, 3, 0.5], [DS[0], DS[3], DS[6], DS[9]]), 3, self.cal)
        self.assertEqual(s["nw_lag"], 0)
        self.assertEqual(s["se_nw"], s["se_naive"])
        self.assertIn("lists 3 sessions apart do not overlap", s["se_note"])

    def test_weekly_lists_lag(self):
        s = fr.summarize(scored([1, 2, 3], [DS[0], DS[5], DS[10]]), 21, self.cal)
        self.assertEqual(s["nw_lag"], math.ceil(21 / 5) - 1)

    def test_pending_and_empty(self):
        pend = {"date": DS[29], "matured": False, "matures": "2026-02-18", "rows": [], "unpriced": []}
        s = fr.summarize([pend], 3, self.cal)
        self.assertEqual((s["n_vintages"], s["n_pending"], s["next_matures"]), (0, 1, "2026-02-18"))
        self.assertEqual(s["se_note"], "no matured vintage yet")


class ListRulesTest(unittest.TestCase):
    def test_screen_becomes_core_basket(self):
        ps = [{"symbol": f"S{i}", "basket": i < 10} for i in range(600)]
        core, is_screen = fr.headline_list(ps)
        self.assertTrue(is_screen)
        self.assertEqual(len(core), 10)
        self.assertEqual(fr.headline_list(ps[:20]), (ps[:20], False))

    def test_cooldown_folds_repeats_within_10_sessions(self):
        sess = {"US": pd.DatetimeIndex(D)}
        e = lambda s, i: {"symbol": s, "pick_date": DS[i], "market": "US", "rank": 1}
        shown, gone = fr.dedupe_cooldown([e("AAA", 0), e("AAA", 3), e("BBB", 3), e("AAA", 12)], sess)
        self.assertEqual([(x["symbol"], x["pick_date"]) for x in shown], [("AAA", DS[0]), ("BBB", DS[3]), ("AAA", DS[12])])
        self.assertEqual([(x["symbol"], x["pick_date"]) for x in gone], [("AAA", DS[3])])


class EngineRuleTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.b = make_bars()

    def test_persisted_entry_close_and_4dp_rounding(self):
        f = fr.engine_forward_h(self.b, DS[2], [{"symbol": "AAA", "entry_close": 51.0}], 3)
        self.assertTrue(f["matured"])
        self.assertEqual(f["mean_ret"], round(105 / 51 - 1, 4))
        self.assertEqual(f["spy_ret"], round(410 / 404 - 1, 4))
        self.assertEqual(f["excess"], round(100 * (f["mean_ret"] - f["spy_ret"]), 2))
        g = fr.engine_forward_h(self.b, DS[2], [{"symbol": "AAA"}], 3)
        self.assertEqual(g["mean_ret"], round(105 / 102 - 1, 4))

    def test_engine_se_keeps_nw_only_when_larger(self):
        days = [str(d.date()) for d in pd.date_range("2026-01-05", periods=12)]
        alt = [(d, 1.0 if i % 2 == 0 else -1.0) for i, d in enumerate(days)]
        self.assertEqual(fr.engine_se(alt, 3)["method"], "naive")
        trend = [(d, float(i)) for i, d in enumerate(days)]
        out = fr.engine_se(trend, 3)
        self.assertEqual((out["method"], out["lag"]), ("newey-west", 2))
        self.assertGreater(out["se"], out["naive"])


class OutputTest(unittest.TestCase):
    def test_write_atomic_is_idempotent(self):
        with tempfile.TemporaryDirectory() as td:
            p = os.path.join(td, "forward_record.json")
            self.assertTrue(fr.write_atomic(p, {"as_of": "2026-01-30", "models": {}}))
            self.assertIn("built_at", json.load(open(p)))
            self.assertFalse(fr.write_atomic(p, {"as_of": "2026-01-30", "models": {}}))
            self.assertTrue(fr.write_atomic(p, {"as_of": "2026-02-02", "models": {}}))
            self.assertEqual(os.listdir(td), ["forward_record.json"])

    def test_build_schema_on_synthetic_inputs(self):
        b = make_bars()
        hist = {"M-900": [{"date": DS[i], "picks": [{"symbol": "AAA"}, {"symbol": "BBB"}, {"symbol": "CCC.NS"}]}
                          for i in range(0, 20)],
                "M-901": [{"date": DS[0], "picks": [{"symbol": "AAA"}]}]}
        cards = {"M-900": {"name": "synthetic", "horizon_sessions": 3}, "M-901": {"name": "no horizon"}}
        with tempfile.TemporaryDirectory() as td, \
                mock.patch.object(fr, "CARDS_FEED", os.path.join(td, "none.json")), \
                mock.patch.object(fr, "PICKS_FEED", os.path.join(td, "none.json")):
            doc = fr.build(b, hist, cards, None, {})
        need = ("horizon", "benchmark", "n_vintages", "n_picks", "excess_mean_pp", "se_naive", "se_nw", "beat_rate",
                "by_vintage", "unpriced_n")
        for mid in ("M-900", "M-901"):
            self.assertTrue(all(k in doc["models"][mid] for k in need), mid)
        m = doc["models"]["M-900"]
        self.assertEqual((m["horizon"], m["n_vintages"], m["n_vintages_total"], m["n_picks"]), (3, 20, 20, 60))
        self.assertEqual(m["nw_lag"], 2)
        self.assertIsNotNone(m["se_nw"])
        self.assertIn("NSE:NIFTY", m["benchmark"])
        self.assertIn("vs_spy", m)
        self.assertEqual(set(m["by_vintage"][0]) >= {"date", "n", "excess_pp", "beat"}, True)
        self.assertEqual(doc["models"]["M-901"]["state"], "not_measurable")
        json.dumps(doc, allow_nan=False)


@unittest.skipUnless(all(os.path.exists(p) for p in (fr.HISTORY, fr.OHLCV, fr.BENCH, fr.CARDS_FEED, fr.UNIVERSE)),
                     "local stores not present")
class LiveParityTest(unittest.TestCase):
    """The Hub's std.live, reproduced under the engine's own rule from the same files (local reads only).
    Skipped while the Hub was built on a different panel (the close run between fetch and engine_models)."""

    def test_engine_rule_reproduces_hub(self):
        doc = fr.compute()
        if doc is None or doc.get("cards_as_of") != doc.get("as_of"):
            self.skipTest("Hub cards and price panel are on different dates")
        rows = [t for m in doc["models"].values() for t in m.get("parity") or [] if "excess_pp" in t["printed"]]
        self.assertGreaterEqual(len(rows), 4)
        bad = [(t["printed"], t["reproduced"]) for t in rows if not t["match"]]
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
