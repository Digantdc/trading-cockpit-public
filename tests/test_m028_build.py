"""M-028 build: panel construction, evaluation statistics, walk-forward purge and the scoring runner.
Synthetic data only: no network, no live stores, nothing written outside a temp directory."""
import datetime as dt
import json
import math
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

DASH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(DASH / "models" / "M-028" / "code"))
sys.path.insert(0, str(DASH / "pipeline"))
import panel as PN  # noqa: E402
import evaluate as EV  # noqa: E402
import model_country_rr as RR  # noqa: E402


def bser(start, end, values=None, growth=0.0, base=100.0):
    idx = pd.bdate_range(start, end)
    v = base * np.exp(growth * np.arange(len(idx))) if values is None else values
    return pd.Series(v, index=idx, dtype=float)


def synth_S(years=17, end="2012-12-31"):
    """US + Japan (index x constant FX) + Canada (index x FX) + Norway (ETF; OBX is total-return)."""
    start = str(pd.Timestamp(end).year - years) + "-01-03"
    S = {"TVC:SPX": bser(start, end, growth=0.0002),
         "TVC:NI225": bser(start, end, growth=0.0004, base=10000.0),
         "FX_IDC:USDJPY": bser(start, end, values=100.0),
         "TSX:TSX": bser(start, end, growth=-0.0001, base=5000.0),
         "FX_IDC:USDCAD": bser(start, end, values=1.25),
         "OSL:OBX": bser(start, end, growth=0.0003),
         "CBOE:ENOR": bser("2004-01-02", end, growth=0.0003, base=20.0)}
    return S


CAPS = {"US": 50.0, "Japan": 6.0, "Canada": 3.0, "Norway": 0.5}


class TestPrimitives(unittest.TestCase):
    def test_asof_tolerance_and_strict(self):
        s = pd.Series([1.0, 2.0], index=pd.to_datetime(["2020-01-01", "2020-01-10"]))
        d = pd.to_datetime(["2020-01-10", "2020-01-30", "2019-12-31"])
        np.testing.assert_array_equal(PN.asof(s, d, tol_days=14), [2.0, np.nan, np.nan])
        np.testing.assert_array_equal(PN.asof(s, d[:1], tol_days=14, strict=True), [1.0])
        self.assertEqual(PN.asof(s, pd.to_datetime(["2020-01-24"]), tol_days=14)[0], 2.0)

    def test_chain_links_twin_returns(self):
        prim = pd.Series([100.0, 110.0], index=pd.to_datetime(["2020-01-01", "2020-01-02"]))
        twin = pd.Series([50.0, 55.0, 60.5], index=pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-03"]))
        out, n = PN.chain(prim, twin)
        self.assertEqual(n, 1)
        self.assertAlmostEqual(out.iloc[-1], 121.0)
        stale = pd.Series([50.0, 60.0], index=pd.to_datetime(["2019-11-01", "2020-01-03"]))
        out2, n2 = PN.chain(prim, stale)
        self.assertEqual(n2, 0)
        self.assertEqual(len(out2), 2)

    def test_rebalance_dates_drop_incomplete_month(self):
        ses = pd.bdate_range("2020-01-01", "2020-03-17")
        r = PN.rebalance_dates(ses)
        self.assertEqual(list(r), [pd.Timestamp("2020-01-31"), pd.Timestamp("2020-02-28")])
        r2 = PN.rebalance_dates(pd.bdate_range("2020-01-01", "2020-03-31"))
        self.assertEqual(r2[-1], pd.Timestamp("2020-03-31"))

    def test_zscore_winsor_and_missing(self):
        p = pd.DataFrame({"date": [1] * 6, "in_pop": [True] * 5 + [False],
                          "x": [0.0, 0.0, 0.0, 0.0, 100.0, 5.0]})
        p.loc[1, "x"] = np.nan
        z = PN.zscore(p, "x")
        self.assertEqual(z.iloc[1], 0.0)          # missing -> 0
        self.assertTrue(np.isnan(z.iloc[5]))      # outside the population
        self.assertLessEqual(z.max(), PN.WINSOR)


class TestComposites(unittest.TestCase):
    def test_choice_rules(self):
        S = synth_S()
        self.assertEqual(PN.choose_composite("Japan", S)["symbol"], "TVC:NI225")
        nor = PN.choose_composite("Norway", S)
        self.assertEqual((nor["kind"], nor["symbol"]), ("etf", "CBOE:ENOR"))   # OBX is total-return
        S2 = dict(S)
        S2["TVC:NI225"] = S["TVC:NI225"]["2005-01-01":]                          # < 15 y, no ETF on disk
        self.assertEqual(PN.choose_composite("Japan", S2).get("flag"), "short or total-return fallback")
        S2["AMEX:EWJ"] = bser("1996-03-18", "2012-12-31")
        self.assertEqual(PN.choose_composite("Japan", S2)["symbol"], "AMEX:EWJ")

    def test_denmark_alternate_order(self):
        S = {"OMXCOP:OMXC25": bser("2016-12-19", "2026-10-16"), "OMXCOP:OMXCPI": bser("2004-05-11", "2026-10-16"),
             "OMXCOP:OMXC20": bser("2000-03-24", "2026-10-16"), "FX_IDC:USDDKK": bser("1990-01-02", "2026-10-16", values=6.5)}
        self.assertEqual(PN.choose_composite("Denmark", S)["symbol"], "OMXCOP:OMXCPI")

    def test_usd_conversion_orientation(self):
        S = synth_S()
        ch = PN.choose_composite("Canada", S)
        usd, _ = PN.composite_usd(ch, S, live_tail=False)
        self.assertAlmostEqual(usd.iloc[0], S["TSX:TSX"].iloc[0] / 1.25)


class TestPanel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.S = synth_S()
        cls.panel, cls.meta = PN.build_panel(cls.S, caps=CAPS, live_tail=False)

    def test_momentum_and_returns_exact(self):
        g = {"US": 0.0002, "Japan": 0.0004, "Canada": -0.0001}
        row = self.panel[(self.panel.market == "Japan") & (self.panel.date == pd.Timestamp("2010-06-30"))].iloc[0]
        self.assertAlmostEqual(row["mom12_1"], math.exp(g["Japan"] * 231) - 1, places=9)
        self.assertAlmostEqual(row["r63"], math.exp(g["Japan"] * 63) - 1, places=9)

    def test_world_return_and_rank_invariance(self):
        d = self.panel[self.panel.date == pd.Timestamp("2010-06-30")].dropna(subset=["y63"])
        w = d["w_world"] / d["w_world"].sum()
        self.assertAlmostEqual(float((w * d["r63"]).sum()), float(d["rw63"].iloc[0]), places=12)
        self.assertEqual(list(d["y63"].rank()), list(d["r63"].rank()))

    def test_no_target_beyond_data(self):
        last = self.panel["date"].max()
        self.assertTrue(self.panel.loc[self.panel.date == last, "y63"].isna().all())


def synth_eval_panel(n_mk=16, n_months=220, signal=1.0, seed=3):
    rng = np.random.default_rng(seed)
    ses = pd.bdate_range("1999-01-01", "2019-12-31")
    reb = PN.rebalance_dates(ses)[:n_months]
    rows = []
    for d in reb:
        z = rng.standard_normal(n_mk)
        noise = rng.standard_normal(n_mk)
        for i in range(n_mk):
            rows.append({"date": d, "market": f"M{i:02d}", "in_pop": True, "z_mom12_1": z[i], "z_carry": 0.0,
                         "z_real": 0.0, "z_slope": 0.0, "z_tot": 0.0,
                         "y63": signal * z[i] + noise[i], "y126": signal * z[i] + noise[i]})
    return pd.DataFrame(rows), ses


class TestEvaluation(unittest.TestCase):
    def test_spearman_and_turnover(self):
        self.assertAlmostEqual(EV.spearman(np.arange(5.0), np.arange(5.0) ** 3), 1.0)
        self.assertEqual(EV.turnover(["A", "B"], ["A", "C"]), 0.5)
        self.assertTrue(np.isnan(EV.turnover(None, ["A"])))

    def test_nw_reduces_to_iid_se(self):
        x = np.random.default_rng(1).standard_normal(400)
        self.assertAlmostEqual(EV.nw_se(x, 0), x.std(ddof=0) / math.sqrt(len(x)), places=12)
        self.assertGreater(EV.mbb_se(x, 3), 0.0)
        self.assertEqual(EV.mbb_se(x, 3), EV.mbb_se(x, 3))              # seeded

    def test_bh_matches_hand_example(self):
        r = EV.bh({"a": 0.01, "b": 0.04, "c": 0.03, "d": 0.5}, q=0.10)
        self.assertAlmostEqual(r["a"]["q"], 0.04)
        self.assertAlmostEqual(r["c"]["q"], 0.0533333, places=5)   # min(0.03*4/2, 0.04*4/3)
        self.assertAlmostEqual(r["b"]["q"], 0.0533333, places=5)
        self.assertTrue(r["b"]["reject"])
        self.assertFalse(r["d"]["reject"])

    def test_purge_and_embargo(self):
        p, ses = synth_eval_panel()
        sp = EV.session_index(p["date"].unique(), ses)
        ed = EV.eval_dates(p, 63)
        tr = EV.training_dates(ed, 2010, 63, sp, ses)
        last_2009 = ses[ses < pd.Timestamp("2010-01-01")][-1]
        cut = ses.get_loc(last_2009) - EV.EMBARGO
        self.assertTrue(all(sp[d] + 63 <= cut for d in tr))
        nxt = ed[ed > tr[-1]][0]
        self.assertGreater(sp[nxt] + 63, cut)                          # the next date would leak

    def test_ridge_recovers_signal_and_per_date_metrics(self):
        p, ses = synth_eval_panel(signal=2.0)
        sp = EV.session_index(p["date"].unique(), ses)
        fty = EV.first_test_year(p, sp, ses)
        sc, log = EV.walk_forward_v4(p, 63, [fty, fty + 1], sp, ses)
        self.assertGreater(log[0]["beta"]["z_mom12_1"], 0.0)
        p["V4"] = sc
        test = EV.eval_dates(p, 63)
        test = test[test.year.isin([fty, fty + 1])]
        df = EV.per_date(p, "V4", 63, test)
        self.assertGreater(df["ic"].mean(), 0.6)
        self.assertGreater(df["spread"].mean(), 0.0)
        self.assertEqual(int(df["n"].iloc[0]), 16)

    def test_null_signal_gives_no_edge(self):
        p, ses = synth_eval_panel(signal=0.0)
        p["S"] = p["z_mom12_1"]
        df = EV.per_date(p, "S", 63, EV.eval_dates(p, 63))
        s = EV.stat(df["ic"], 63)
        self.assertLess(abs(s["t"]), 3.0)


class TestRunner(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.patches = [mock.patch.object(RR, "WEB_OUT", self.tmp / "web" / "country_rr.json"),
                        mock.patch.object(RR, "SHADOW_OUT", self.tmp / "fwd" / "country_rr_shadow.json"),
                        mock.patch.object(RR, "LEDGER", self.tmp / "fwd" / "ledger.csv"),
                        mock.patch.object(RR, "SUSPENDED", self.tmp / "SUSPENDED"),
                        mock.patch.object(PN, "world_caps", lambda *a, **k: CAPS)]
        for p in self.patches:
            p.start()
        S = synth_S(end="2012-12-31")
        long = pd.concat([pd.DataFrame({"symbol": k, "date": v.index, "close": v.values, "store": "deep"})
                          for k, v in S.items()], ignore_index=True)
        self.long = long

    def tearDown(self):
        for p in self.patches:
            p.stop()

    def _contract(self, rating, display):
        return {"rating": rating, "display": display, "rule": "B1", "horizon": 63, "shadow_rule": "B1",
                "shadow_horizon": 63, "headline": "test", "version": "v1"}

    def test_not_fit_never_writes_web_data(self):
        with mock.patch.object(PN, "load_long", lambda *a, **k: self.long), \
                mock.patch.object(RR, "load_contract", lambda: self._contract("NOT FIT", False)):
            self.assertEqual(RR.score(run_date=dt.date(2013, 1, 2)), 0)
        self.assertFalse(RR.WEB_OUT.exists())
        obj = json.loads(RR.SHADOW_OUT.read_text())
        self.assertEqual(RR.check_payload(obj), [])
        self.assertEqual(obj["as_of"], "2012-12-31")
        self.assertEqual([r["rank"] for r in obj["rows"]], list(range(1, len(obj["rows"]) + 1)))
        self.assertEqual(obj["rows"][0]["market"], "Japan")            # fastest-growing composite
        self.assertTrue(RR.LEDGER.exists())

    def test_fit_with_conditions_writes_web_unless_suspended(self):
        with mock.patch.object(PN, "load_long", lambda *a, **k: self.long), \
                mock.patch.object(RR, "load_contract", lambda: self._contract("FIT WITH CONDITIONS", True)):
            RR.score(run_date=dt.date(2013, 1, 2))
            self.assertTrue(RR.WEB_OUT.exists())
            RR.WEB_OUT.unlink()
            RR.SUSPENDED.write_text("x")
            RR.score(run_date=dt.date(2013, 1, 2))
            self.assertFalse(RR.WEB_OUT.exists())
            self.assertEqual(json.loads(RR.SHADOW_OUT.read_text())["status"], "suspended")

    def test_score_never_raises(self):
        def boom(*a, **k):
            raise OSError("store missing")
        with mock.patch.object(PN, "load_long", boom):
            self.assertEqual(RR.score(run_date=dt.date(2013, 1, 2)), 0)
        self.assertEqual(json.loads(RR.SHADOW_OUT.read_text())["status"], "failed")

    def test_scoreboard_uses_issued_scores(self):
        S = synth_S()
        panel, _ = PN.build_panel(S, caps=CAPS, live_tail=False)
        d = panel[panel.date == pd.Timestamp("2010-06-30")]
        rows = [{"as_of": "2010-06-30", "market": f"X{i}", "B1": float(i)} for i in range(16)]
        L = pd.DataFrame(rows)
        fake = pd.DataFrame({"date": pd.Timestamp("2010-06-30"), "market": [f"X{i}" for i in range(16)],
                             "y63": np.arange(16.0), "y126": -np.arange(16.0)})
        L.to_csv(RR.LEDGER.parent.mkdir(parents=True, exist_ok=True) or RR.LEDGER, index=False)
        sb = RR.scoreboard(pd.concat([d, fake], ignore_index=True), RR.LEDGER)
        self.assertEqual(sb["h63"]["B1"], {"mean_ic": 1.0, "n_dates": 1})
        self.assertEqual(sb["h126"]["B1"]["mean_ic"], -1.0)

    def test_check_flags_bad_payloads(self):
        bad = {"as_of": "x", "horizon": 63, "rule": "B1", "rating": "NOT FIT", "status": "ok", "display": True,
               "rows": [{"market": "A", "rank": 2, "score": 1, "components": [], "etf": None}]}
        errs = RR.check_payload(bad)
        self.assertTrue(any("ranks" in e for e in errs))
        self.assertTrue(any("display=true" in e for e in errs))


if __name__ == "__main__":
    unittest.main()
