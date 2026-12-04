"""Reward/Risk arithmetic for M-011 Daily Picks (lane picks-rr). Synthetic paths, no network."""
import sys
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import picks_rr as prr  # noqa: E402

NAN = np.nan


def path(highs, lows, opens=None, closes=None, h=10):
    """One trade's H-session window padded with NaN (unprinted sessions)."""
    n = len(highs)
    pad = lambda xs: np.array(list(xs) + [NAN] * (h - n), dtype=float)[None, :]
    opens = opens if opens is not None else [(a + b) / 2 for a, b in zip(highs, lows)]
    closes = closes if closes is not None else [(a + b) / 2 for a, b in zip(highs, lows)]
    return pad(opens), pad(highs), pad(lows), pad(closes)


def one(entry, risk, tgt, **kw):
    O, H, L, C = path(**kw)
    res = prr.first_touch(np.array([entry]), np.array([risk]), np.array([tgt]), O, H, L, C)
    return {k: (v[0] if hasattr(v, "__len__") else v) for k, v in res.items()}


class FirstTouch(unittest.TestCase):
    # entry 100, stop 95 (5%), target 110 (10%) -> rr 2
    def test_target_first(self):
        r = one(100, 5, 10, highs=[101, 104, 111, 90], lows=[99, 100, 103, 80])
        self.assertEqual(r["code"], prr.TARGET)
        self.assertEqual(r["day"], 2)
        self.assertAlmostEqual(r["r"], 2.0)
        self.assertTrue(r["resolved"])            # resolved before 10 sessions printed

    def test_stop_first(self):
        r = one(100, 5, 10, highs=[101, 102, 120], lows=[97, 94, 100],
                opens=[100, 99, 105])
        self.assertEqual(r["code"], prr.STOP)
        self.assertEqual(r["day"], 1)
        self.assertAlmostEqual(r["r"], -1.0)

    def test_same_day_both_counts_as_stop(self):
        r = one(100, 5, 10, highs=[101, 112], lows=[99, 94], opens=[100, 100])
        self.assertEqual(r["code"], prr.STOP)
        self.assertAlmostEqual(r["r"], -1.0)

    def test_gap_through_stop_fills_at_open(self):
        r = one(100, 5, 10, highs=[101, 92], lows=[99, 88], opens=[100, 90])
        self.assertEqual(r["code"], prr.STOP)
        self.assertAlmostEqual(r["exit_px"], 90.0)
        self.assertAlmostEqual(r["r"], -2.0)      # (90 - 100) / (100 - 95)

    def test_gap_above_target_fills_at_target(self):
        r = one(100, 5, 10, highs=[101, 125], lows=[99, 118], opens=[100, 120])
        self.assertEqual(r["code"], prr.TARGET)
        self.assertAlmostEqual(r["exit_px"], 110.0)

    def test_touch_exactly_at_level(self):
        r = one(100, 5, 10, highs=[110.0], lows=[99])
        self.assertEqual(r["code"], prr.TARGET)
        r = one(100, 5, 10, highs=[101], lows=[95.0])
        self.assertEqual(r["code"], prr.STOP)

    def test_neither_exits_at_tenth_close(self):
        highs = [102] * 10
        lows = [97] * 10
        closes = [100] * 9 + [103]
        r = one(100, 5, 10, highs=highs, lows=lows, closes=closes)
        self.assertEqual(r["code"], prr.NEITHER)
        self.assertTrue(r["resolved"])
        self.assertAlmostEqual(r["exit_px"], 103.0)
        self.assertAlmostEqual(r["r"], 0.6)       # 3 / 5

    def test_open_when_window_incomplete(self):
        r = one(100, 5, 10, highs=[102] * 4, lows=[97] * 4)
        self.assertEqual(r["code"], prr.NEITHER)
        self.assertFalse(r["resolved"])
        self.assertTrue(np.isnan(r["r"]))
        self.assertEqual(r["n_bars"], 4)

    def test_missing_bar_is_no_touch(self):
        r = one(100, 5, 10, highs=[NAN, 111], lows=[NAN, 100], opens=[NAN, 105])
        self.assertEqual(r["code"], prr.TARGET)
        self.assertEqual(r["day"], 1)

    def test_vectorised_matches_rowwise(self):
        rng = np.random.default_rng(7)
        n, h = 200, 10
        entry = rng.uniform(20, 200, n)
        steps = rng.normal(0, 0.03, (n, h)).cumsum(axis=1)
        C = entry[:, None] * np.exp(steps)
        Hh = C * (1 + rng.uniform(0, 0.03, (n, h)))
        L = C * (1 - rng.uniform(0, 0.03, (n, h)))
        O = (Hh + L) / 2
        risk = rng.uniform(3, 12, n)
        tgt = np.full(n, 10.0)
        v = prr.first_touch(entry, risk, tgt, O, Hh, L, C)
        for i in range(0, n, 17):
            s = prr.first_touch(entry[i:i + 1], risk[i:i + 1], tgt[i:i + 1],
                                O[i:i + 1], Hh[i:i + 1], L[i:i + 1], C[i:i + 1])
            self.assertEqual(v["code"][i], s["code"][0])
            self.assertTrue(np.isclose(v["r"][i], s["r"][0], equal_nan=True))


class Rules(unittest.TestCase):
    def test_atr_rule_and_rr(self):
        risk, tgt = prr.risk_target_pct({"stop": "atr", "k": 2.0, "target": "pct", "pct": 10.0}, 5.0)
        self.assertAlmostEqual(risk, 10.0)
        self.assertAlmostEqual(tgt, 10.0)
        risk, tgt = prr.risk_target_pct({"stop": "atr", "k": 1.5, "target": "R", "m": 2.0}, 4.0)
        self.assertAlmostEqual(risk, 6.0)
        self.assertAlmostEqual(tgt, 12.0)

    def test_swing_rule_floor(self):
        rule = {"stop": "swing10", "target": "pct", "pct": 10.0}
        risk, _ = prr.risk_target_pct(rule, 4.0, entry=100.0, swing_lo=92.0)
        self.assertAlmostEqual(risk, 8.0)
        risk, _ = prr.risk_target_pct(rule, 4.0, entry=100.0, swing_lo=101.0)   # entry below swing low
        self.assertAlmostEqual(risk, 2.0)                                         # 0.5 x ATR floor

    def test_missing_atr(self):
        self.assertEqual(prr.risk_target_pct({"stop": "atr", "k": 2.0, "target": "pct", "pct": 10.0},
                                             float("nan")), (None, None))

    def test_labels(self):
        self.assertEqual(prr.rule_label({"stop": "atr", "k": 2.0, "target": "pct", "pct": 10.0}), "2×ATR · +10%")
        self.assertEqual(prr.stop_label({"stop": "atr", "k": 1.5}), "1.5×ATR")

    def test_breakeven(self):
        self.assertAlmostEqual(float(prr.breakeven_p(2.0)), 1 / 3)


class Buckets(unittest.TestCase):
    CAL = {"markets": ["US"], "tracks": {"quality_dip": {
        "edges": [4.5, 5.0, 5.8, 7.0],
        "buckets": [{"bucket": i + 1, "p_target_first": 10.0 * (i + 1)} for i in range(5)]}}}

    def test_lookup(self):
        b = lambda a: prr.bucket_for(self.CAL, "quality_dip", a)["bucket"]
        self.assertEqual(b(4.0), 1)
        self.assertEqual(b(4.5), 2)               # an edge belongs to the bucket above
        self.assertEqual(b(5.5), 3)
        self.assertEqual(b(6.9), 4)
        self.assertEqual(b(30.0), 5)

    def test_no_bucket(self):
        self.assertIsNone(prr.bucket_for(self.CAL, "momentum", 5.0))
        self.assertIsNone(prr.bucket_for(self.CAL, "quality_dip", None))
        self.assertIsNone(prr.bucket_for(self.CAL, "quality_dip", 5.0, market="IN"))
        self.assertIsNone(prr.bucket_for(None, "quality_dip", 5.0))


CAL = {"generated": "2026-10-26 15:00", "markets": ["US"], "tracks": {
    "quality_dip": {"rule": {"stop": "atr", "k": 1.5, "target": "pct", "pct": 10.0},
                    "edges": [4.5, 5.4, 6.7, 8.9],
                    "buckets": [{"bucket": i + 1, "p_target_first": 20.0 + 8 * i,
                                 "p_stop_first": 46.0 - 2 * i, "exp_r": -0.01 * i} for i in range(5)]}}}


def frame(dates, highs, lows, closes, opens=None):
    return pd.DataFrame({"date": pd.to_datetime(dates), "open": opens or closes,
                         "high": highs, "low": lows, "close": closes, "volume": 1e6})


class EngineFields(unittest.TestCase):
    """engine_picks._rr_annotate / _rr_at_pick on synthetic rows (display-only fields)."""

    @classmethod
    def setUpClass(cls):
        import engine_picks as ep
        cls.ep = ep

    def _row(self, **kw):
        e = {"symbol": "XYZ", "track": "quality_dip", "market": "US", "atr_pct_at_pick": 5.0,
             "close_at_pick": 100.0, "data_as_of": "2026-01-02", "entry_date": "2026-01-05"}
        e.update(kw)
        row = {**e, "entry_close": 100.0, "provisional_entry": False}
        return row, e

    def test_pick_time_block(self):
        blk = self.ep._rr_at_pick("quality_dip", "US", 5.0, 100.0, cal=CAL)
        self.assertEqual(blk["stop_rule"], "1.5×ATR")
        self.assertAlmostEqual(blk["risk_pct"], 7.5)
        self.assertAlmostEqual(blk["target_pct"], 10.0)
        self.assertAlmostEqual(blk["rr"], 1.33)
        self.assertAlmostEqual(blk["stop_px"], 92.5)
        self.assertAlmostEqual(blk["target_px"], 110.0)
        self.assertEqual(blk["rr_bucket"], 2)                       # 4.5 <= 5.0 < 5.4
        self.assertEqual(blk["p_target_first"], 28.0)
        self.assertEqual(blk["rr_cal"], "2026-10-26 15:00")

    def test_india_has_no_measured_odds(self):
        blk = self.ep._rr_at_pick("quality_dip", "IN", 5.0, 100.0, cal=CAL)
        self.assertAlmostEqual(blk["risk_pct"], 7.5)
        self.assertIsNone(blk["p_target_first"])
        self.assertIsNone(blk["exp_r"])

    def test_missing_atr_gives_nothing(self):
        self.assertEqual(self.ep._rr_at_pick("quality_dip", "US", None, 100.0, cal=CAL), {})

    def test_backfilled_target_hit(self):
        row, e = self._row()
        df = frame(["2026-01-02", "2026-01-05", "2026-01-06", "2026-01-07"],
                   [100, 101, 104, 111], [99, 99, 97, 103], [100, 100, 103, 108])
        self.ep._rr_annotate(row, e, df, cal=CAL)
        self.assertEqual(row["rr_basis"], "backfilled")
        self.assertEqual(row["rr_levels_from"], "entry_close")
        self.assertEqual(row["first_hit"], "target")
        self.assertAlmostEqual(row["r_realized"], 1.333, places=3)
        self.assertEqual(row["rr_hit_day"], 2)
        self.assertAlmostEqual(row["stop_px"], 92.5)

    def test_open_until_window_allows(self):
        row, e = self._row()
        df = frame(["2026-01-02", "2026-01-05", "2026-01-06"], [100, 101, 103], [99, 99, 97],
                   [100, 100, 102])
        self.ep._rr_annotate(row, e, df, cal=CAL)
        self.assertEqual(row["first_hit"], "open")
        self.assertIsNone(row["r_realized"])

    def test_provisional_entry_anchors_on_pick_close(self):
        row, e = self._row()
        row["provisional_entry"] = True
        self.ep._rr_annotate(row, e, None, cal=CAL)
        self.assertEqual(row["rr_levels_from"], "pick_close")
        self.assertEqual(row["first_hit"], "open")
        self.assertAlmostEqual(row["target_px"], 110.0)

    def test_frozen_block_wins_over_table(self):
        row, e = self._row(risk_pct=6.0, target_pct=10.0, rr=1.67, stop_rule="1.2×ATR",
                           p_target_first=99.0, p_stop_first=1.0, exp_r=0.5, rr_bucket=3)
        row.update({k: e[k] for k in ("risk_pct", "target_pct", "rr", "stop_rule")})
        df = frame(["2026-01-02", "2026-01-05", "2026-01-06"], [100, 101, 101], [99, 99, 93.5],
                   [100, 100, 95], opens=[100, 100, 99])
        self.ep._rr_annotate(row, e, df, cal=CAL)
        self.assertEqual(row["rr_basis"], "frozen")
        self.assertEqual(row["p_target_first"], 99.0)
        self.assertEqual(row["first_hit"], "stop")                 # 94.0 stop, low 93.5
        self.assertAlmostEqual(row["r_realized"], -1.0)

    def test_meta_live_tally(self):
        rows = [{"market": "US", "track": "quality_dip", "first_hit": "target", "r_realized": 1.3,
                 "p_target_first": 30.0},
                {"market": "US", "track": "quality_dip", "first_hit": "stop", "r_realized": -1.0,
                 "p_target_first": 40.0},
                {"market": "US", "track": "quality_dip", "first_hit": "open", "r_realized": None}]
        m = self.ep._rr_meta(rows)["live"]["US/quality_dip"]
        self.assertEqual((m["n"], m["resolved"], m["open"]), (3, 2, 1))
        self.assertEqual(m["p_target_obs"], 50.0)
        self.assertEqual(m["p_target_pred"], 35.0)
        self.assertAlmostEqual(m["mean_r"], 0.15)


if __name__ == "__main__":
    unittest.main()
