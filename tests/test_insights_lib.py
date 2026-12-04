"""Locks down the Macro insight layer's statistics contract (pipeline/insights_lib.py,
pipeline/baserates, pipeline/xasset_store) on synthetic data. No network, no
real store: store tests point xasset_store.STORE at a temp file.

Run: python3 -m pytest -q tests/test_insights_lib.py
"""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import insights_lib as L  # noqa: E402
import xasset_store as XS  # noqa: E402
import baserates as BR  # noqa: E402

FIXTURE = ROOT / "macro_insights" / "fixture_macro_insights.json"


def bdays(n, start="2000-01-03"):
    return pd.bdate_range(start, periods=n)


class TestTransforms(unittest.TestCase):
    def test_fwd_return_starts_next_session(self):
        s = pd.Series([100, 110, 121, 133.1], bdays(4))
        f = L.fwd_return(s, 1)
        self.assertAlmostEqual(f.iloc[0], 0.10)
        self.assertTrue(np.isnan(f.iloc[-1]))
        self.assertAlmostEqual(L.fwd_return(s, 2).iloc[0], 0.21)

    def test_fwd_max_drawdown_and_dip(self):
        s = pd.Series([100, 99, 94, 101, 100, 100], bdays(6))
        dd = L.fwd_max_drawdown(s, 3)
        self.assertAlmostEqual(dd.iloc[0], -0.06)          # min(99,94,101)/100-1
        self.assertAlmostEqual(dd.iloc[2], 100 / 94 - 1)   # window 101,100,100: never below -> positive
        d = L.dip_event(s, 3, 0.05)
        self.assertEqual(d.iloc[0], 1.0)
        self.assertEqual(d.iloc[1], 1.0)                   # 94/99-1 = -5.05%
        self.assertEqual(d.iloc[2], 0.0)
        self.assertTrue(np.isnan(d.iloc[-1]))

    def test_dip_threshold_inclusive(self):
        s = pd.Series([100, 95, 100, 100], bdays(4))
        self.assertEqual(L.dip_event(s, 2, 0.05).iloc[0], 1.0)

    def test_fwd_sum_matches_fwd_return(self):
        s = pd.Series(np.cumprod(1 + np.random.default_rng(1).normal(0, .01, 50)) * 100, bdays(50))
        r = s.pct_change()
        a, b = L.fwd_sum(r, 5), L.fwd_return(s, 5)
        np.testing.assert_allclose(a.dropna().values, b.reindex(a.dropna().index).values, rtol=1e-9)

    def test_roll_free_returns(self):
        idx = bdays(3)
        adj = pd.Series([-5.0, -4.0, -3.0], idx)     # back-adjusted level can go negative
        unadj = pd.Series([50.0, 51.0, 52.0], idx)
        r = L.roll_free_returns(adj, unadj)
        self.assertAlmostEqual(r.iloc[1], 1 / 50)
        self.assertAlmostEqual(r.iloc[2], 1 / 51)

    def test_translate_return_worked_example(self):
        self.assertAlmostEqual(L.translate_return(-0.117, 70.0, 74.99), 0.883 * 70 / 74.99 - 1)
        self.assertAlmostEqual(round(L.translate_return(-0.117, 70.0, 74.99), 3), -0.176)


class TestAlignment(unittest.TestCase):
    def test_btc_friday_maps_to_monday_us_session(self):
        btc = pd.Series([1.0, 2.0, 3.0], pd.to_datetime(["2026-09-18", "2026-09-19", "2026-09-20"]))  # Fri Sat Sun
        us = pd.to_datetime(["2026-09-17", "2026-09-18", "2026-09-21", "2026-09-22"])
        a = L.align_signal(btc, us, mode="next", ffill_limit=0)
        self.assertTrue(np.isnan(a.loc["2026-09-18"]))      # Friday BTC close is NOT usable on Friday
        self.assertEqual(a.loc["2026-09-21"], 3.0)          # latest of Fri/Sat/Sun lands on Monday

    def test_publication_lag(self):
        fred = pd.Series([5.0], pd.to_datetime(["2026-09-21"]))  # Monday
        us = pd.bdate_range("2026-09-21", "2026-09-25")
        a = L.align_signal(fred, us, lag_sessions=1, mode="same", ffill_limit=0)
        self.assertTrue(np.isnan(a.loc["2026-09-21"]))
        self.assertEqual(a.loc["2026-09-22"], 5.0)


class TestCounts(unittest.TestCase):
    def setUp(self):
        idx = bdays(40)
        c = np.zeros(40, bool)
        c[[0, 1, 2, 3, 4, 5, 20, 21, 35]] = True
        self.cond = pd.Series(c, idx)

    def test_episodes(self):
        self.assertEqual(L.episodes(self.cond, 5), 3)   # gaps 15 and 14 > 5
        self.assertEqual(L.episodes(self.cond, 14), 2)  # gap 14 is not > 14

    def test_nonoverlap_windows(self):
        # h=3: picks 0, 3, 20, 35 (1,2 overlap 0; 4,5 overlap 3; 21 overlaps 20)
        self.assertEqual(L.nonoverlap_windows(self.cond, 3), 4)
        self.assertEqual(list(L.nonoverlap_index(self.cond, 3)), list(self.cond.index[[0, 3, 20, 35]]))


class TestIntervalsAndMultiple(unittest.TestCase):
    def test_wilson(self):
        lo, hi = L.wilson(5, 10)
        self.assertAlmostEqual(lo, 0.2366, places=3)
        self.assertAlmostEqual(hi, 0.7634, places=3)

    def test_bh_qvalues(self):
        q = L.bh_qvalues([0.01, 0.04, 0.03, 0.5, np.nan])
        np.testing.assert_allclose(q[:4], [0.04, 0.16 / 3, 0.16 / 3, 0.5], rtol=1e-9)
        self.assertTrue(np.isnan(q[4]))

    def test_bh_monotone_and_capped(self):
        p = np.random.default_rng(0).uniform(size=200)
        q = L.bh_qvalues(p)
        o = np.argsort(p)
        self.assertTrue(np.all(np.diff(q[o]) >= -1e-12))
        self.assertTrue(np.all(q <= 1) and np.all(q >= p - 1e-12))

    def test_materiality(self):
        self.assertTrue(L.materiality(0.025, 0.1))
        self.assertFalse(L.materiality(0.024, 0.1))
        self.assertFalse(L.materiality(None, 0.1))

    def test_rule_hash(self):
        a = {"id": "x", "params": {"thr": 0.05, "h": 21}}
        b = {"params": {"h": 21, "thr": 0.05}, "id": "x"}
        self.assertEqual(L.rule_hash(a), L.rule_hash(b))
        self.assertNotEqual(L.rule_hash(a), L.rule_hash({"id": "x", "params": {"thr": 0.06, "h": 21}}))
        self.assertEqual(len(L.rule_hash(a)), 40)

    def test_freshness(self):
        f = L.freshness("2026-09-24", 2, "2026-09-28", input="X")          # Thu -> Mon = 2 bd
        self.assertEqual((f["age"], f["ok"]), (2, True))
        f = L.freshness("2026-09-21", 2, "2026-09-25", input="X")
        self.assertEqual((f["age"], f["ok"]), (4, False))
        self.assertEqual(L.freshness("2026-09-24", 1, "2026-09-26", calendar="cal")["age"], 2)
        self.assertFalse(L.freshness(None, 2, "2026-09-25")["ok"])

    def test_pct_vs_history(self):
        s = pd.Series(np.arange(1, 101, dtype=float), pd.date_range("2025-01-01", periods=100))
        p = L.pct_vs_history(s)
        self.assertEqual(p["pctl"], 100.0)
        self.assertEqual(L.pct_vs_history(s, value=50)["pctl"], 50.0)
        self.assertEqual(p["hist_from"], "2025-01-01")


def planted(n=5000, effect=0.004, seed=7, h=21, prob=0.12):
    """Daily returns with iid noise; on condition days the NEXT h returns get +effect/h each."""
    rng = np.random.default_rng(seed)
    idx = bdays(n, "1995-01-02")
    run = rng.uniform(size=n) < prob / 10
    cond = pd.Series(run, idx).rolling(10, min_periods=1).max().astype(bool)   # runs of ~10 days
    r = rng.normal(0.0003, 0.01, n)
    bump = np.zeros(n)
    for i in np.flatnonzero(cond.to_numpy()):
        bump[i + 1:i + 1 + h] += effect / h / 10
    px = pd.Series(100 * np.cumprod(1 + r + bump), idx)
    return px, cond


class TestBootstrapAndLabels(unittest.TestCase):
    def test_bootstrap_deterministic_and_detects_effect(self):
        px, cond = planted(effect=0.08)
        y = L.fwd_return(px, 21)
        a = L.block_bootstrap_diff(y, cond, block=21)
        b = L.block_bootstrap_diff(y, cond, block=21)
        self.assertEqual((a["lo"], a["hi"]), (b["lo"], b["hi"]))
        self.assertGreater(a["lo"], 0)

    def test_null_spans_zero(self):
        px, cond = planted(effect=0.0, seed=3)
        ev = L.make_evidence({"id": "t_null", "text": "null"}, L.fwd_return(px, 21), cond, 21)
        self.assertLess(ev["ci"][0], 0)
        self.assertGreater(ev["ci"][1], 0)
        self.assertEqual(ev["label"], "NULL")
        ctx = L.make_evidence({"id": "t_ctx", "text": "ctx"}, L.fwd_return(px, 21), cond, 21, role="context")
        self.assertEqual(ctx["label"], "DESCRIPTIVE")

    def test_make_evidence_keys_and_validated_after_bh(self):
        px, cond = planted(effect=0.08)
        ev = L.make_evidence({"id": "t_eff", "text": "planted"}, L.fwd_return(px, 21), cond, 21, target="fwd21")
        for k in ("rule", "rule_hash", "target", "horizon", "n", "n_eff", "n_episodes", "hit", "median", "mean",
                  "base", "diff", "ci", "ci_level", "method", "split_half", "q_bh", "span", "label", "measured_at",
                  "sigma_target", "material"):
            self.assertIn(k, ev)
        self.assertEqual(ev["label"], "PROVISIONAL")          # q not yet computed
        self.assertIn("BH q not computed", ev["reasons"])
        self.assertGreaterEqual(ev["n_eff"], 20)
        self.assertGreaterEqual(ev["n_episodes"], 10)
        evs = L.apply_bh({"a": ev})
        self.assertEqual(evs["a"]["label"], "VALIDATED", evs["a"]["reasons"])
        self.assertTrue(ev["material"])
        json.dumps(L.public_evidence(ev))                      # serialisable

    def test_post_hoc_caps_at_provisional(self):
        px, cond = planted(effect=0.08)
        ev = L.make_evidence({"id": "t_ph", "text": "x"}, L.fwd_return(px, 21), cond, 21, post_hoc=True)
        self.assertEqual(L.apply_bh({"a": ev})["a"]["label"], "PROVISIONAL")

    def test_gates(self):
        base = {"ci": [0.01, 0.03], "ci90": [0.012, 0.028], "diff": 0.02, "split_half": [0.02, 0.01],
                "n_eff": 25, "n_episodes": 12, "q_bh": 0.05}
        self.assertEqual(L.label(base), "VALIDATED")
        self.assertEqual(L.label(dict(base, n_eff=19)), "PROVISIONAL")
        self.assertEqual(L.label(dict(base, n_episodes=9)), "PROVISIONAL")
        self.assertEqual(L.label(dict(base, q_bh=0.11)), "PROVISIONAL")
        self.assertEqual(L.label(dict(base, split_half=[0.02, -0.001])), "PROVISIONAL")
        self.assertEqual(L.label(dict(base, ci_nonoverlap=[-0.01, 0.04])), "PROVISIONAL")
        self.assertEqual(L.label(dict(base, ci=[-0.001, 0.03])), "PROVISIONAL")  # 90% passes
        self.assertEqual(L.label(dict(base, ci=[-0.01, 0.03], ci90=[-0.005, 0.02])), "NULL")
        self.assertEqual(L.label(dict(base, ci=None)), "DESCRIPTIVE")
        self.assertEqual(L.label({"method": "arithmetic"}), "FACT")
        self.assertEqual(L.label(dict(base, wilson=[0.45, 0.62], wilson_ref=0.5)), "PROVISIONAL")

    def test_split_half(self):
        idx = bdays(200)
        y = pd.Series(np.r_[np.full(100, 1.0), np.full(100, 2.0)], idx)
        c = pd.Series(np.tile([True, False], 100), idx)
        y = y + c.astype(float) * np.r_[np.full(100, 0.5), np.full(100, 0.1)]
        h1, h2 = L.split_half(y, c)
        self.assertAlmostEqual(h1, 0.25)   # cond mean 1.5 vs all-days mean 1.25
        self.assertAlmostEqual(h2, 0.05)
        self.assertIn("second half is weak", L.split_half_note([0.25, 0.04], 0.15))

    def test_vol_matched_strata_removes_vol_effect(self):
        """Dip odds depend only on vol; the condition just marks high-vol days.
        Raw diff is large; the vol-matched diff must be ~0 (the critic's point:
        an ATR stop already captures vol)."""
        rng = np.random.default_rng(11)
        n = 6000
        idx = bdays(n, "1990-01-01")
        vol_bucket = pd.Series(np.repeat(rng.integers(0, 3, n // 60), 60)[:n].astype(float), idx)
        y = pd.Series((rng.uniform(size=n) < (0.1 + 0.15 * vol_bucket.to_numpy())).astype(float), idx)
        cond = pd.Series((vol_bucket.to_numpy() == 2) & (rng.uniform(size=n) < 0.5), idx)
        raw = L.make_evidence({"id": "raw", "text": "raw"}, y, cond, 21, metric="rate_diff")
        vm = L.make_evidence({"id": "vm", "text": "vm"}, y, cond, 21, metric="rate_diff", strata=vol_bucket)
        self.assertGreater(raw["diff"], 0.1)
        self.assertLess(abs(vm["diff"]), 0.03)
        self.assertAlmostEqual(vm["base"], vm["mean"] - vm["diff"], places=5)   # matched base
        self.assertLess(vm["base_raw"], vm["base"])

    def test_sign_odds_wilson(self):
        px, cond = planted(effect=0.08)
        y = (L.fwd_return(px, 21) > 0).astype(float).where(L.fwd_return(px, 21).notna())
        ev = L.make_evidence({"id": "so", "text": "so"}, y, cond, 21, metric="sign_odds", sign_ref=0.5)
        self.assertIn("wilson", ev)
        self.assertLessEqual(ev["wilson"][0], ev["hit"])

    def test_make_fact(self):
        f = L.make_fact("fx_t", "translation", -0.176, {"local_ret": -0.117, "fx_start": 70, "fx_end": 74.99})
        self.assertEqual(f["label"], "FACT")
        self.assertIn("inputs", f)

    def test_chip_text(self):
        ev = {"label": "VALIDATED", "n_eff": 29, "diff": 0.0091, "ci": [0.0045, 0.0136], "split_half": [0.01, 0.008]}
        self.assertEqual(L.evidence_chip_text(ev), "VALIDATED · n 29 · +0.91% [0.45%, 1.36%] · halves ✓")


class TestFeedContract(unittest.TestCase):
    def test_fixture_validates(self):
        feed = json.loads(FIXTURE.read_text())
        self.assertEqual(L.validate_feed(feed), [])

    def test_validator_catches_breaks(self):
        feed = json.loads(FIXTURE.read_text())
        g = feed["faces"]["gauges"]
        g["verdict"]["tone"] = "green"
        g["findings"] = g["findings"] * 3
        g["evidence"]["g_hy_nifty21"]["label"] = "VALIDATED"
        errs = L.validate_feed(feed)
        self.assertTrue(any("tone" in e for e in errs))
        self.assertTrue(any("findings > 5" in e for e in errs))
        self.assertTrue(any("tested_null" in e for e in errs))
        self.assertTrue(any("VALIDATED but CI spans 0" in e for e in errs))

    def test_verdict_word_requires_validated_term(self):
        feed = json.loads(FIXTURE.read_text())
        feed["faces"]["fx"]["verdict"]["label"] = "DOLLAR FIRM"
        self.assertTrue(any("neutral state line" in e for e in L.validate_feed(feed)))

    def test_strip_private(self):
        feed = json.loads(FIXTURE.read_text())
        pub = L.strip_private(feed)
        self.assertEqual(pub["faces"]["fx"]["recs"], [])
        self.assertEqual(len(feed["faces"]["fx"]["recs"]), 1)


class TestBaserates(unittest.TestCase):
    def test_rule_ledger_detects_post_hoc_edit(self):
        with tempfile.TemporaryDirectory() as d:
            led = Path(d) / "ledger.json"
            r = BR.rule("fx_x", "fx", "text", {"thr": 1}, "fwd21", 21)
            self.assertEqual(BR.check_rule(r, led), "new")
            self.assertEqual(BR.check_rule(r, led), "same")
            r2 = BR.rule("fx_x", "fx", "text", {"thr": 2}, "fwd21", 21)
            self.assertEqual(BR.check_rule(r2, led), "changed")
            px, cond = planted(effect=0.08)
            ev = BR.measure_rule(r2, L.fwd_return(px, 21), cond, ledger=led)
            self.assertTrue(ev["post_hoc"])
            self.assertEqual(ev["face"], "fx")

    def test_rule_validation(self):
        with self.assertRaises(ValueError):
            BR.rule("x", "bonds", "t", {}, "y", 21)
        with self.assertRaises(ValueError):
            BR.rule("x", "fx", "t", {}, "y", 21, metric="sharpe")

    def test_assemble_bh_across_faces(self):
        px, cond = planted(effect=0.08)
        pn, cn = planted(effect=0.0, seed=3)
        e1 = L.make_evidence({"id": "a", "text": "a"}, L.fwd_return(px, 21), cond, 21)
        e2 = L.make_evidence({"id": "b", "text": "b"}, L.fwd_return(pn, 21), cn, 21)
        t = BR.assemble({"fx": {"fx_a": e1}, "gauges": {"g_b": e2}})
        self.assertEqual(t["n_tests_bh"], 2)
        self.assertEqual(t["evidence"]["fx_a"]["label"], "VALIDATED")
        self.assertEqual(t["evidence"]["g_b"]["label"], "NULL")
        self.assertEqual(t["evidence"]["g_b"]["face"], "gauges")
        with self.assertRaises(ValueError):
            BR.assemble({"fx": {"dup": e1}, "gauges": {"dup": e2}})
        with tempfile.TemporaryDirectory() as d:
            p = BR.write_basetable(t, Path(d) / "bt.json")
            self.assertEqual(set(BR.evidence_for("fx", BR.read_basetable(p))), {"fx_a"})


class TestStore(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self._store = XS.STORE
        XS.STORE = Path(self.tmp.name) / "xh.parquet"

    def tearDown(self):
        XS.STORE = self._store
        self.tmp.cleanup()

    def _rows(self, sym, dates, closes, src="tv_ws"):
        return pd.DataFrame({"symbol": sym, "session_date": pd.to_datetime(dates), "open": closes, "high": closes,
                             "low": closes, "close": closes, "source": src,
                             "fetched_at_utc": pd.Timestamp("2026-09-25 01:00")})

    def test_upsert_dedupe_and_load(self):
        XS.upsert(self._rows("A:X", ["2026-09-21", "2026-09-22"], [1.0, 2.0]))
        rep = XS.upsert(self._rows("A:X", ["2026-09-22", "2026-09-23"], [2.5, 3.0]))
        self.assertEqual((rep["added"], rep["replaced"], rep["rows"]), (1, 1, 3))
        w = L.load(["A:X"])
        self.assertEqual(list(w["A:X"]), [1.0, 2.5, 3.0])
        self.assertEqual(len(L.load(["A:X"], start="2026-09-22")), 2)

    def test_floor_guard_refuses_shrink(self):
        XS.upsert(self._rows("A:X", pd.bdate_range("2026-01-01", periods=200), np.arange(200.0)))
        small = XS.read().head(100)
        with self.assertRaises(RuntimeError):
            XS.write_store(small)
        self.assertEqual(len(XS.read()), 200)

    def test_session_date_rules(self):
        ts = lambda s: pd.Timestamp(s, tz="UTC").timestamp()
        self.assertEqual(XS.session_date_from_ts(ts("2026-09-24 00:00"), "utc"), pd.Timestamp("2026-09-24"))
        self.assertEqual(XS.session_date_from_ts(ts("2026-09-23 21:00"), "ts+6h"), pd.Timestamp("2026-09-24"))
        self.assertEqual(XS.session_date_from_ts(ts("2026-09-20 21:00"), "ts+6h"), pd.Timestamp("2026-09-21"))  # FX Sun open
        self.assertEqual(XS.session_date_from_ts(ts("2026-09-18 21:00"), "ts+6h"), pd.Timestamp("2026-09-21"))  # CME 24/7 weekend bar
        self.assertEqual(XS.session_date_from_ts(ts("2026-09-24 03:45"), "exchange_local"), pd.Timestamp("2026-09-24"))
        self.assertEqual(XS.session_date_from_ts(ts("2026-09-24 13:30"), "exchange_local"), pd.Timestamp("2026-09-24"))

    def test_adj_rebase(self):
        XS.upsert(self._rows("C:CL1!@adj", ["2026-09-21", "2026-09-22", "2026-09-23"], [10.0, 11.0, 12.0], "tv_ws_backadj"))
        rep = XS.upsert(self._rows("C:CL1!@adj", ["2026-09-21", "2026-09-22", "2026-09-23", "2026-09-24"],
                                   [8.0, 9.0, 10.0, 11.0], "tv_ws_backadj"))
        self.assertTrue(any("rebased" in n for n in rep["notes"]))
        self.assertEqual(list(L.series("C:CL1!@adj")), [8.0, 9.0, 10.0, 11.0])


if __name__ == "__main__":
    unittest.main()
