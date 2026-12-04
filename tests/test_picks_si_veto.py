"""Locks down: D-010 — M-011 Daily Picks short-interest decile-10 veto, run as SHADOW arms
(pipeline/engine_picks.py VARIANTS / run_variants / score helpers). Lane dec-picks, 2026-10-26.

What must hold:
  * the LIVE tracks never veto on short interest (use_si_veto False) and a live run_screen call
    with no spec/recent is identical to one handed TRACKS[track] explicitly;
  * the veto drops exactly the decile-10 names, never a decile-9 or a missing decile, and the
    freed slot goes to the next candidate; ctx["si_d10"] lists the bite on BOTH arms;
  * a shadow night is the last SETTLED US session, dated for the next US session (weekend and
    Thanksgiving roll), skipped when the bar is intraday or behind;
  * run_variants logs both arms into ITS OWN log, never picks_log.json, once per night;
  * dedupe keeps the two arms' same-night copies of one name apart (live entries unchanged);
  * touch10 and the paired board read the numbers the pre-registered rule needs.
Synthetic rows, temp files, mocks — no network, no parquet read.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
import engine_picks as ep  # noqa: E402


def _swing(sym, rs, sector, atr=6.0):
    return {"symbol": sym, "score_up10": 50.0, "hold10": 40.0, "avg_val20": 80e6,
            "atr_pct": atr, "setup": "pullback_buy", "rs_1m": rs, "rs_3m": rs, "rs_6m": rs,
            "days_to_earnings": 40, "close": 50.0, "sector": sector, "market": "US"}


def _rot(sym, sector, decile, near_high=True):
    q = {"symbol": sym, "sector": sector, "above200": True, "above50": True,
         "from_52w_high": -3.0 if near_high else -30.0, "name": sym}
    if decile is not None:
        q.update({"si_decile": decile, "si_dtc": float(decile), "si_date": "2026-09-30"})
    return q


# AAA (D10) outranks BBB (D9) in Tech; CCC (no decile) and DDD (D3) sit in other sectors.
SWING = [_swing("AAA", 99, "Tech"), _swing("BBB", 95, "Tech"), _swing("CCC", 90, "Energy"),
         _swing("DDD", 85, "Health"), _swing("EEE", 80, "Health")]
ROT = [_rot("AAA", "Tech", 10), _rot("BBB", "Tech", 9), _rot("CCC", "Energy", None),
       _rot("DDD", "Health", 3), _rot("EEE", "Health", 10)]
FILES = {"swing.json": {"rows": SWING}, "rotation.json": {"rows": ROT},
         "highlow.json": {"rows": []}, "macro.json": {"regime": {"label": "neutral", "vix": 15}}}


def fake_load(name):
    return FILES.get(name, {"rows": []})


class TestLiveUntouched(unittest.TestCase):
    def test_live_tracks_have_veto_off(self):
        for t, spec in ep.TRACKS.items():
            self.assertIs(spec.get("use_si_veto"), False, t)

    def test_variant_definition(self):
        v = ep.VARIANTS["si_veto"]
        self.assertEqual(v["arms"], {"base": {}, "si_veto": {"use_si_veto": True}})
        self.assertEqual(tuple(v["markets"]), ("US",))
        self.assertEqual(v["target_sessions"], 60)
        self.assertIn("NOT MEASURABLE", v["rule"])
        self.assertNotEqual(ep.VARIANT_LOG, ep.LOG)

    @mock.patch.object(ep, "_load", side_effect=fake_load)
    def test_live_call_equals_explicit_spec(self, _):
        pd_ = pd.Timestamp("2026-10-27")
        for track in ep.TRACKS:
            a, ca = ep.run_screen("US", pick_date=pd_, track=track, recent={})
            b, cb = ep.run_screen("US", pick_date=pd_, track=track, recent={},
                                  spec=ep.TRACKS[track])
            self.assertEqual([p["symbol"] for p in a], [p["symbol"] for p in b])
            self.assertFalse(ca["si_veto"])


class TestVeto(unittest.TestCase):
    @mock.patch.object(ep, "_load", side_effect=fake_load)
    def test_veto_drops_decile10_only(self, _):
        pd_ = pd.Timestamp("2026-10-27")
        live, cl = ep.run_screen("US", n=3, pick_date=pd_, track="quality_dip", recent={})
        veto, cv = ep.run_screen("US", n=3, pick_date=pd_, track="quality_dip", recent={},
                                 spec={**ep.TRACKS["quality_dip"], "use_si_veto": True})
        # live: AAA wins Tech, CCC Energy, DDD Health
        self.assertEqual([p["symbol"] for p in live], ["AAA", "CCC", "DDD"])
        # veto: AAA (D10) gone -> Tech slot falls to BBB (D9); CCC (no decile) kept
        self.assertEqual([p["symbol"] for p in veto], ["BBB", "CCC", "DDD"])
        self.assertEqual(sorted(cl["si_d10"]), ["AAA", "EEE"])     # the bite, both arms
        self.assertEqual(sorted(cv["si_d10"]), ["AAA", "EEE"])
        self.assertEqual(cl["n_cand"], 5)
        self.assertEqual(cv["n_cand"], 3)
        self.assertTrue(cv["si_veto"])
        # the frozen snapshot carries the reading the screen saw
        self.assertEqual(live[0]["si_decile"], 10)
        self.assertIsNone(live[1]["si_decile"])

    @mock.patch.object(ep, "_load", side_effect=fake_load)
    def test_recent_override_drives_cooldown(self, _):
        pd_ = pd.Timestamp("2026-10-27")
        idx = pd.bdate_range("2026-10-01", "2026-10-26")
        with mock.patch.dict(ep._SESSIONS, {"US": idx}):
            picks, ctx = ep.run_screen("US", n=3, pick_date=pd_, track="quality_dip",
                                       recent={"AAA": pd.Timestamp("2026-10-23")})
        self.assertNotIn("AAA", [p["symbol"] for p in picks])
        self.assertTrue(any(b.startswith("AAA(") for b in ctx["barred"]))


class TestShadowNight(unittest.TestCase):
    def _night(self, bar, settled, market="US"):
        with mock.patch.object(ep, "last_bar_date", return_value=pd.Timestamp(bar)), \
             mock.patch.object(ep.mcal, "last_settled_us_session",
                               return_value=pd.Timestamp(settled)):
            return ep.shadow_night(market)

    def test_settled_bar_is_dated_next_session(self):
        self.assertEqual(self._night("2026-10-26", "2026-10-26"),
                         (pd.Timestamp("2026-10-26"), pd.Timestamp("2026-10-27")))

    def test_friday_rolls_to_monday(self):
        self.assertEqual(self._night("2026-10-23", "2026-10-23")[1], pd.Timestamp("2026-10-26"))

    def test_thanksgiving_rolls_past_the_holiday(self):
        # 2026-11-26 is Thanksgiving: the Wednesday bar is dated Friday 11-27
        self.assertEqual(self._night("2026-11-25", "2026-11-25")[1], pd.Timestamp("2026-11-27"))

    def test_intraday_or_behind_is_skipped(self):
        bar, why = self._night("2026-10-27", "2026-10-26")
        self.assertIsNone(bar)
        self.assertIn("intraday", why)
        bar, why = self._night("2026-10-23", "2026-10-26")
        self.assertIsNone(bar)
        self.assertIn("not landed", why)

    def test_non_us_market_never_shadows(self):
        self.assertIsNone(self._night("2026-10-23", "2026-10-23", market="IN")[0])


class TestRunVariants(unittest.TestCase):
    def test_logs_both_arms_once_into_its_own_log(self):
        with tempfile.TemporaryDirectory() as td:
            vlog, live = Path(td) / "variant.json", Path(td) / "live.json"
            with mock.patch.object(ep, "_load", side_effect=fake_load), \
                 mock.patch.object(ep, "VARIANT_LOG", vlog), \
                 mock.patch.object(ep, "LOG", live), \
                 mock.patch.object(ep, "last_bar_date", return_value=pd.Timestamp("2026-10-26")), \
                 mock.patch.object(ep.mcal, "last_settled_us_session",
                                   return_value=pd.Timestamp("2026-10-26")):
                n1 = ep.run_variants("US")
                n2 = ep.run_variants("US")              # 08:15 rung / hand re-run
                n_in = ep.run_variants("IN")
            self.assertFalse(live.exists(), "the shadow must never write the live log")
            self.assertGreater(n1, 0)
            self.assertEqual(n2, 0)
            self.assertEqual(n_in, 0)
            log = json.loads(vlog.read_text())
            arms = {e["arm"] for e in log["entries"]}
            self.assertEqual(arms, {"base", "si_veto"})
            self.assertEqual(len(log["nights"]), 1)
            night = log["nights"][0]
            self.assertEqual((night["data_as_of"], night["pick_date"]), ("2026-10-26", "2026-10-27"))
            base_qd = night["arms"]["base"]["quality_dip"]
            veto_qd = night["arms"]["si_veto"]["quality_dip"]
            self.assertIn("AAA", base_qd["picks"])
            self.assertNotIn("AAA", veto_qd["picks"])
            self.assertIn("AAA", veto_qd["si_d10"])
            # coverage: 4 of the 5 would-be candidates carry a decile on either arm
            self.assertEqual((base_qd["n_si"], veto_qd["n_si"]), (4, 4))
            self.assertIn("si_settle", night)
            for e in log["entries"]:
                self.assertEqual((e["variant"], e["market"], e["entry_date"]),
                                 ("si_veto", "US", "2026-10-27"))
                if e["arm"] == "si_veto":
                    self.assertIn("not decile 10", e["rationale"])
                    self.assertNotEqual(e.get("si_decile"), 10)

    def test_empty_night_is_recorded_once(self):
        quiet = {**FILES, "swing.json": {"rows": [_swing("AAA", 99, "Tech", atr=1.0)]}}
        with tempfile.TemporaryDirectory() as td:
            vlog = Path(td) / "variant.json"
            with mock.patch.object(ep, "_load", side_effect=lambda n: quiet.get(n, {"rows": []})), \
                 mock.patch.object(ep, "VARIANT_LOG", vlog), \
                 mock.patch.object(ep, "last_bar_date", return_value=pd.Timestamp("2026-10-26")), \
                 mock.patch.object(ep.mcal, "last_settled_us_session",
                                   return_value=pd.Timestamp("2026-10-26")):
                self.assertEqual(ep.run_variants("US"), 0)
                log = json.loads(vlog.read_text())
                self.assertEqual((len(log["entries"]), len(log["nights"])), (0, 1))
                ep.run_variants("US")
                self.assertEqual(len(json.loads(vlog.read_text())["nights"]), 1)

    def test_before_since_logs_nothing(self):
        with tempfile.TemporaryDirectory() as td:
            vlog = Path(td) / "variant.json"
            with mock.patch.object(ep, "_load", side_effect=fake_load), \
                 mock.patch.object(ep, "VARIANT_LOG", vlog), \
                 mock.patch.object(ep, "last_bar_date", return_value=pd.Timestamp("2026-10-21")), \
                 mock.patch.object(ep.mcal, "last_settled_us_session",
                                   return_value=pd.Timestamp("2026-10-21")):
                self.assertEqual(ep.run_variants("US"), 0)
            self.assertFalse(vlog.exists())


class TestDedupePerArm(unittest.TestCase):
    def test_arms_kept_apart_live_still_folds(self):
        idx = pd.bdate_range("2026-10-01", "2026-10-30")
        ents = [{"symbol": "AAA", "pick_date": "2026-10-27", "market": "US", "arm": "base", "rank": 1},
                {"symbol": "AAA", "pick_date": "2026-10-27", "market": "US", "arm": "si_veto", "rank": 1},
                {"symbol": "ZZZ", "pick_date": "2026-10-26", "market": "US", "rank": 1},
                {"symbol": "ZZZ", "pick_date": "2026-10-27", "market": "US", "rank": 1}]
        with mock.patch.dict(ep._SESSIONS, {"US": idx}):
            shown, gone = ep.dedupe(ents)
        self.assertEqual(len([e for e in shown if e["symbol"] == "AAA"]), 2)
        self.assertEqual([(e["symbol"], e["pick_date"]) for e in gone], [("ZZZ", "2026-10-27")])


class TestBoard(unittest.TestCase):
    def test_touch10(self):
        d = pd.bdate_range("2026-10-26", periods=12)
        hist = {"AAA": pd.DataFrame({"date": d, "high": [100.0] + [101.0] * 9 + [110.0, 120.0],
                                     "close": 100.0}),
                "BBB": pd.DataFrame({"date": d, "high": [100.0] + [109.9] * 11, "close": 100.0}),
                "CCC": pd.DataFrame({"date": d[:5], "high": 130.0, "close": 100.0})}
        rows = [{"symbol": s, "entry_close": 100.0, "entry_date": "2026-10-26"}
                for s in ("AAA", "BBB", "CCC")]
        ep._touch10(rows, hist)
        # AAA: the 10 sessions after the entry bar end on d[10] = 110.0 -> touch
        self.assertEqual([r["touch10"] for r in rows], [True, False, None])

    def test_paired_board(self):
        def row(arm, d, s, a, t="quality_dip", touch=None):
            return {"arm": arm, "pick_date": d, "symbol": s, "alpha_w2": a, "call_w2": a,
                    "track": t, "touch10": touch, "verdict": "working"}
        rows = [row("base", "2026-10-27", "AAA", -4.0, touch=False),
                row("si_veto", "2026-10-27", "BBB", 2.0, touch=True),
                row("base", "2026-10-27", "CCC", 1.0), row("si_veto", "2026-10-27", "CCC", 1.0),
                row("base", "2026-10-28", "DDD", 3.0), row("si_veto", "2026-10-28", "DDD", 3.0),
                row("base", "2026-10-29", "EEE", -1.0), row("si_veto", "2026-10-29", "EEE", -1.0)]
        nights = [{"arms": {"base": {"quality_dip": {"n_cand": 50, "si_d10": ["AAA"]},
                                     "momentum": {"n_cand": 5, "si_d10": []}}}}] * 3
        b = ep.variant_board(rows, nights, ep.VARIANTS["si_veto"])
        p = b["paired"]
        self.assertEqual(p["nights_settled_w2"], 3)
        self.assertEqual(p["nights_differ"], 1)
        # night 1: veto mean (2+1)/2 = 1.5, base (-4+1)/2 = -1.5 -> +3; others 0 -> mean 1.0
        self.assertAlmostEqual(p["mean_w2_alpha_diff"], 1.0)
        self.assertEqual(p["base_only"]["n"], 1)
        self.assertEqual(p["base_only"]["mean_w2_alpha"], -4.0)
        self.assertEqual(p["si_veto_only"]["touch10_rate"], 100.0)
        self.assertEqual(b["bite"], {"nights": 3, "candidates": 165, "decile10": 3,
                                     "decile10_pct": 1.8})


class TestRuleCheck(unittest.TestCase):
    """The pre-registered 60-session rule, applied mechanically."""
    V = ep.VARIANTS["si_veto"]
    SESS = [str(d.date()) for d in pd.bdate_range("2026-10-23", periods=60)]

    def board(self, ns=20, diff=0.1, tb=45.0, tv=44.0, mism=0):
        return {"paired": {"mean_w2_alpha_diff": diff, "base_only": {"n": ns},
                           "si_veto_only": {"n": ns}},
                "arms": {"base": {"touch10_rate": tb}, "si_veto": {"touch10_rate": tv}},
                "parity_vs_live": {"mismatches": [{}] * mism}}

    def rows(self, settled=True):
        return [{"data_as_of": d, "alpha_w2": 0.0 if settled else None} for d in self.SESS]

    def test_running_then_due(self):
        self.assertTrue(ep.rule_check([], self.SESS[:10], self.board(), self.V)["verdict"]
                        .startswith("running — 10 of 60"))
        self.assertTrue(ep.rule_check(self.rows(False), self.SESS, self.board(), self.V)["verdict"]
                        .startswith("due"))

    def test_outcomes(self):
        r = self.rows()
        self.assertTrue(ep.rule_check(r, self.SESS, self.board(ns=14), self.V)["verdict"]
                        .startswith("NOT MEASURABLE"))
        self.assertTrue(ep.rule_check(r, self.SESS, self.board(), self.V)["verdict"]
                        .startswith("rule met"))
        self.assertTrue(ep.rule_check(r, self.SESS, self.board(diff=-1.7), self.V)["verdict"]
                        .startswith("rule failed"))
        self.assertTrue(ep.rule_check(r, self.SESS, self.board(tv=39.9), self.V)["verdict"]
                        .startswith("rule failed"))
        self.assertTrue(ep.rule_check(r, self.SESS, self.board(mism=1), self.V)["verdict"]
                        .startswith("parity broken"))


class TestMeasureHelpers(unittest.TestCase):
    """pipeline/measure_si_veto.py — the point-in-time pieces of the evidence replay."""

    def setUp(self):
        import measure_si_veto as msv
        self.msv = msv

    def test_settlement_dates_on_nyse_calendar(self):
        # 2026-08-15 is a Saturday -> Fri 08-14; 2026-10-31 is a Saturday -> Fri 10-30
        d = self.msv.settlement_dates("2026-08-01", "2026-10-31")
        self.assertEqual(d, ["2026-08-14", "2026-08-31", "2026-09-15", "2026-09-30",
                             "2026-10-15", "2026-10-30"])

    def test_publication_lag_nine_business_days(self):
        sess = pd.DatetimeIndex(["2026-10-12", "2026-10-13", "2026-10-14"])
        vis = self.msv.visible_settlement(sess, ["2026-09-15", "2026-09-30"])
        # 09-30 + 9 NYSE business days = 10-13 (Columbus Day is a trading day)
        self.assertEqual(list(vis.values), ["2026-09-15", "2026-09-30", "2026-09-30"])

    def test_decile_rule_matches_si_join(self):
        import si_join
        dtc = pd.Series([i / 10 for i in range(1, 201)] + [99.0, None],
                        index=[f"S{i}" for i in range(202)])
        val = pd.Series([60e6] * 200 + [10e6, 60e6], index=dtc.index)   # S200 under the gate
        got = self.msv._decile_rows(dtc, val)
        cuts = si_join.decile_cuts([round(x, 1) for x in dtc.iloc[:200]])
        for i in (0, 19, 20, 100, 199, 200):
            self.assertEqual(got.iloc[i], si_join.decile_of(round(dtc.iloc[i], 1), cuts), i)
        self.assertEqual(got.iloc[200], 10)            # placed against the gated cuts
        self.assertTrue(pd.isna(got.iloc[201]))


if __name__ == "__main__":
    unittest.main()
