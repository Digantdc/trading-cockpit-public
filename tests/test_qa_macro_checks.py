"""Tests for pipeline/qa_macro_checks.py (C19-C23) and the qa_checks.py C3
changes that shipped with it (hole-tolerant change columns, targeted re-seed).

Offline: every input is synthetic and lives in a temp root; nothing reads the
live tape or the network.  python3 -m pytest -q tests/test_qa_macro_checks.py
"""
import datetime as dt
import json
import os
import sys
import tempfile
import unittest

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "pipeline"))

import qa_checks as qc          # noqa: E402
import qa_macro_checks as mq    # noqa: E402

TODAY = dt.date(2026, 9, 25)    # a Friday


class Rep:
    def __init__(self):
        self.checks = []

    def add(self, cid, sev, dataset, market, measured, threshold, verdict):
        self.checks.append(dict(id=cid, severity=sev, dataset=dataset, market=market,
                                measured=measured, threshold=threshold, verdict=verdict))

    def ok_summary(self, cid, n, what):
        if n:
            self.add(cid, "OK", "(summary)", None, n, "-", what)

    def sev(self, cid, needle=""):
        order = {"OK": 0, "AMBER": 1, "RED": 2}
        hits = [c["severity"] for c in self.checks
                if c["id"] == cid and c["severity"] != "OK" and needle in c["verdict"]]
        return max(hits, key=order.get) if hits else "OK"


def weekdays(end, n):
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= dt.timedelta(days=1)
    return out[::-1]


class Root:
    """A throwaway project root: web/data, data, pipeline/xasset_symbols.json."""

    def __init__(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = self.td.name
        for d in ("web/data", "data", "pipeline"):
            os.makedirs(os.path.join(self.root, d), exist_ok=True)
        self.registry({})

    def close(self):
        self.td.cleanup()

    def web(self, name, obj):
        with open(os.path.join(self.root, "web", "data", name), "w") as fh:
            json.dump(obj, fh)

    def data(self, name, obj):
        p = os.path.join(self.root, "data", name)
        if isinstance(obj, pd.DataFrame):
            obj.to_parquet(p, index=False)
        else:
            with open(p, "w") as fh:
                json.dump(obj, fh)

    def registry(self, symbols):
        with open(os.path.join(self.root, "pipeline", "xasset_symbols.json"), "w") as fh:
            json.dump({"symbols": symbols}, fh)

    def xasset(self, series):
        """series: {symbol: [(date, close), ...]} -> data/xasset_history.parquet"""
        rows = [dict(symbol=s, session_date=pd.Timestamp(d), close=float(c), final=True)
                for s, pts in series.items() for d, c in pts]
        self.data("xasset_history.parquet", pd.DataFrame(rows))

    def ctx(self, burn_in=False, today=TODAY):
        return mq.Ctx(root=self.root, today=today, burn_in=burn_in)


def fx_row(pair, last=1.3, chg=0.1, last_date="2026-09-24", **kw):
    r = dict(pair=pair, last=last, chg1d=chg, region="APAC", last_date=last_date,
             atr_pct=0.4, atr_as_of=last_date, carry=1.0, carry_as_of=last_date,
             spark=[last] * 30)
    r.update(kw)
    return r


def fx_series(codes, end=dt.date(2026, 9, 24), drop=()):
    rows = [dict(symbol=c, date=pd.Timestamp(d), value=1.0)
            for c in codes for d in weekdays(end, 40) if d not in drop]
    return pd.DataFrame(rows)


class TestBurnIn(unittest.TestCase):
    def test_red_is_amber_through_the_date_and_red_after(self):
        self.assertEqual(mq.MI_BURN_IN_UNTIL, dt.date(2026, 10, 9))
        for day, want in ((dt.date(2026, 10, 9), "AMBER"), (dt.date(2026, 10, 10), "RED")):
            rep = Rep()
            ctx = mq.Ctx(root=tempfile.gettempdir(), today=day)
            ctx.add(rep, "C21", "RED", "x", None, 1, "-", "verdict")
            self.assertEqual(rep.checks[0]["severity"], want)
            self.assertEqual("burn-in" in rep.checks[0]["verdict"], want == "AMBER")
            self.assertEqual(ctx.native[("C21", "RED")], 1)

    def test_amber_is_never_promoted(self):
        rep = Rep()
        mq.Ctx(root=tempfile.gettempdir(), today=dt.date(2027, 1, 1)).add(
            rep, "C19", "AMBER", "x", None, 1, "-", "v")
        self.assertEqual(rep.checks[0]["severity"], "AMBER")


class TestC19Freshness(unittest.TestCase):
    def setUp(self):
        self.r = Root()

    def tearDown(self):
        self.r.close()

    def test_fresh_fx_board_is_clean_and_old_rows_flag(self):
        self.r.web("fx.json", {"as_of": "2026-09-24", "rows": [fx_row("USD/SGD")]})
        self.r.data("fx_series.parquet", fx_series(["SGD"]))
        rep = Rep()
        mq.c19_freshness(rep, self.r.ctx())
        fx_rows = [c for c in rep.checks if c["dataset"] in ("fx.json", "fx_series.parquet")]
        self.assertTrue(all(c["severity"] == "OK" for c in fx_rows), fx_rows)

        self.r.web("fx.json", {"as_of": "2026-09-24",
                               "rows": [fx_row("USD/SGD", last_date="2026-09-16")]})
        rep = Rep()
        mq.c19_freshness(rep, self.r.ctx())
        self.assertEqual(rep.sev("C19", "FX board rows"), "RED")     # 7 bd > 2 x 2

    def test_undated_and_old_swing_inputs(self):
        self.r.web("fx.json", {"as_of": "2026-09-24", "rows": [
            fx_row("USD/SGD", atr_as_of=None),
            fx_row("USD/JPY", carry_as_of="2026-09-15"),        # 8 bd old
            fx_row("USD/INR", atr_pct=None, atr_as_of=None)]})  # blank by design: fine
        self.r.data("fx_series.parquet", fx_series(["SGD", "JPY", "INR"]))
        rep = Rep()
        mq.c19_freshness(rep, self.r.ctx())
        self.assertEqual(rep.sev("C19", "no as_of stamp"), "RED")
        self.assertIn("USD/SGD atr_pct", next(c["verdict"] for c in rep.checks
                                              if "no as_of stamp" in c["verdict"]))
        self.assertNotIn("USD/INR", next(c["verdict"] for c in rep.checks
                                         if "no as_of stamp" in c["verdict"]))
        self.assertEqual(rep.sev("C19", "ATR/carry inputs older"), "AMBER")

    def test_fx_store_holes(self):
        self.r.web("fx.json", {"as_of": "2026-09-24", "rows": [fx_row("USD/KRW")]})
        self.r.data("fx_series.parquet",
                    fx_series(["KRW"], drop={dt.date(2026, 9, 10), dt.date(2026, 9, 21)}))
        rep = Rep()
        mq.c19_freshness(rep, self.r.ctx())
        self.assertEqual(rep.sev("C19", "miss weekday sessions"), "AMBER")

    def test_xasset_age_vs_registry_lag_and_utc_calendar(self):
        self.r.registry({
            "CBOE:VIX": dict(kind="vol_index", session_rule="exchange_local",
                             expected_lag_days=2, active=True),
            "INDEX:BTCUSD": dict(kind="crypto", session_rule="utc",
                                 expected_lag_days=2, active=True),
            "OLD:DEAD": dict(kind="etf", session_rule="exchange_local",
                             expected_lag_days=2, active=False)})
        vix = [(d, 15.0) for d in weekdays(dt.date(2026, 9, 18), 60)]     # 5 bd old
        btc = [(dt.date(2026, 9, 24) - dt.timedelta(days=i), 80000.0) for i in range(80)]
        self.r.xasset({"CBOE:VIX": vix, "INDEX:BTCUSD": btc,
                       "OLD:DEAD": [(dt.date(2025, 1, 2), 1.0)]})
        rep = Rep()
        mq.c19_freshness(rep, self.r.ctx())
        v = next(c["verdict"] for c in rep.checks
                 if c["dataset"] == "xasset_history.parquet" and "older than" in c["verdict"])
        self.assertIn("CBOE:VIX", v)
        self.assertNotIn("BTCUSD", v)                 # 1 calendar day: fresh
        self.assertNotIn("OLD:DEAD", v)               # inactive: never judged

    def test_insight_freshness_is_re_aged_today(self):
        self.r.web("macro_insights.json", {"built_at_utc": "2026-09-24T10:00:00Z", "faces": {
            "fx": {"status": "ok", "stale": [], "freshness": [
                {"input": "FX_IDC:USDSGD", "as_of": "2026-09-10", "expected_lag": 2,
                 "age": 1, "ok": True}]}}})
        rep = Rep()
        mq.c19_freshness(rep, self.r.ctx())
        self.assertIn("fx:FX_IDC:USDSGD",
                      next(c["verdict"] for c in rep.checks
                           if c["dataset"] == "macro_insights.json" and c["severity"] != "OK"))


class TestC20ValueSanity(unittest.TestCase):
    def setUp(self):
        self.r = Root()

    def tearDown(self):
        self.r.close()

    def test_sentinel_price_is_red_but_a_zero_yield_is_not(self):
        self.r.web("macro.json", {"as_of": "2026-09-24", "rows": [
            dict(symbol="VVIX", tv="CBOE:VVIX", cls="Volatility", unit="pts", last=-1.0,
                 chg1d=None, asof="2026-09-24"),
            dict(symbol="JP02Y", tv="TVC:JP02Y", cls="Rates", unit="pts", last=0.05,
                 chg1d=None, asof="2026-09-24")]})
        rep = Rep()
        mq.c20_value_sanity(rep, self.r.ctx())
        v = next(c["verdict"] for c in rep.checks if c["severity"] == "RED")
        self.assertIn("VVIX", v)
        self.assertNotIn("JP02Y", v)

    def test_eight_sigma_uses_trailing_sigma_without_today(self):
        rng = np.random.default_rng(1)
        spark = list(100 * np.cumprod(1 + rng.normal(0, 0.005, 40)))
        spark.append(spark[-1] * 1.10)                       # +10% on ~0.5% daily vol
        self.r.web("fx.json", {"as_of": "2026-09-24",
                               "rows": [fx_row("USD/SGD", last=spark[-1], chg=10.0, spark=spark)]})
        rep = Rep()
        mq.c20_value_sanity(rep, self.r.ctx())
        self.assertEqual(rep.sev("C20", "standard deviations"), "AMBER")
        z = mq._spark_sigma_z(spark, 10.0, False)
        self.assertGreater(abs(z), 8)

    def test_d1d_across_a_missing_session_is_red(self):
        self.r.web("fx.json", {"as_of": "2026-09-24", "rows": [
            fx_row("USD/KRW", chg=0.75), fx_row("USD/SGD", chg=None)]})
        self.r.data("fx_series.parquet",
                    fx_series(["KRW", "SGD"], drop={dt.date(2026, 9, 23)}))
        rep = Rep()
        mq.c20_value_sanity(rep, self.r.ctx())
        v = next(c["verdict"] for c in rep.checks if "span a missing session" in c["verdict"])
        self.assertIn("USD/KRW", v)
        self.assertNotIn("USD/SGD", v)                       # blank change: correct

    def test_commodity_row_must_be_its_own_curve_front(self):
        good = dict(root="GC", contract="GCZ2026", price=4298.0, chg_1d=-0.47,
                    session_date="2026-09-24",
                    term={"front": {"contract": "GCZ2026", "close": 4298.0,
                                    "session_date": "2026-09-24"},
                          "cmp": {"contract": "GCG2027", "close": 4334.0},
                          "basis_pct": 0.838, "roll_yield_annualized_pct": -5.3,
                          "roll_flag": None})
        bad = json.loads(json.dumps(good))
        bad.update(root="NG", contract="NGV2026", price=3.168)
        bad["term"]["front"].update(contract="NGX2026", close=3.37)
        bad["term"]["cmp"]["close"] = 3.57
        bad["term"]["basis_pct"] = 5.935
        self.r.web("commodities.json", {"as_of": "2026-09-25", "rows": [good, bad]})
        rep = Rep()
        mq.c20_value_sanity(rep, self.r.ctx())
        v = next(c["verdict"] for c in rep.checks if "mix contracts" in c["verdict"])
        self.assertIn("NG row NGV2026 vs front NGX2026", v)
        self.assertNotIn("GC ", v)

    def test_curve_impossibility_co_flags_c17(self):
        dates = pd.bdate_range(end="2026-09-25", periods=400)
        two = np.full(len(dates), 1.66)
        two[-2:] = 4.50                                        # the TW02Y re-point
        df = pd.concat([
            pd.DataFrame({"date": dates, "symbol": "TVC:TW02Y", "close": two}),
            pd.DataFrame({"date": dates, "symbol": "TVC:TW05Y", "close": 1.84}),
            pd.DataFrame({"date": dates, "symbol": "TVC:US02Y", "close": 4.8}),
            pd.DataFrame({"date": dates, "symbol": "TVC:US05Y", "close": 4.9})])
        self.r.data("macro_history.parquet", df)
        rep = Rep()
        mq.c20_value_sanity(rep, self.r.ctx())
        v = next(c["verdict"] for c in rep.checks if "curve says" in c["verdict"])
        self.assertIn("TVC:TW02Y", v)
        self.assertNotIn("TVC:US02Y", v)
        self.assertIn("C17 step", v)

    def test_adjusted_level_shown_as_price(self):
        self.r.registry({"NYMEX:CL1!@adj": dict(kind="future_adj", adj_of="NYMEX:CL1!",
                                                 session_rule="ts+6h", expected_lag_days=2)})
        d = dt.date(2026, 9, 24)
        self.r.xasset({"NYMEX:CL1!": [(d, 94.61)], "NYMEX:CL1!@adj": [(d, 91.0)]})
        self.r.web("commodities.json", {"as_of": "2026-09-25", "rows": [dict(
            root="CL", delta_symbol="NYMEX:CL1!", price=91.0, session_date="2026-09-24")]})
        rep = Rep()
        mq.c20_value_sanity(rep, self.r.ctx())
        self.assertEqual(rep.sev("C20", "back-ADJUSTED"), "RED")


class TestC21CrossFace(unittest.TestCase):
    def setUp(self):
        self.r = Root()

    def tearDown(self):
        self.r.close()

    def test_same_session_disagreement_and_duplicates(self):
        self.r.web("macro.json", {"as_of": "2026-09-24", "rows": [
            dict(symbol="CL", tv="NYMEX:CL1!", unit="%", last=94.61, chg1d=5.18,
                 asof="2026-09-24", cls="Commodity", region="Global"),
            dict(symbol="GOLD", tv="COMEX:GC1!", unit="%", last=4298.0, chg1d=-0.47,
                 asof="2026-09-24", cls="Commodity", region="Global"),
            dict(symbol="NSEI", tv="NSE:NIFTY", unit="%", last=23056.55, chg1d=-1.14,
                 asof="2026-09-24", region="India"),
            dict(symbol="NIFTY", tv="NSE:NIFTY", unit="%", last=23063.1, chg1d=-1.64,
                 asof="2026-09-24", region="India")]})
        self.r.web("commodities.json", {"as_of": "2026-09-25", "session_date": "2026-09-24",
                                        "rows": [
            dict(root="CL", delta_symbol="NYMEX:CL1!", price=94.61, chg_1d=2.66,
                 session_date="2026-09-24"),
            dict(root="GC", delta_symbol="COMEX:GC1!", price=4298.0, chg_1d=-0.47,
                 session_date="2026-09-24")]})
        rep = Rep()
        mq.c21_cross_face(rep, self.r.ctx())
        v = next(c["verdict"] for c in rep.checks if "two Macro faces" in c["verdict"])
        self.assertIn("CL d1D", v)
        self.assertNotIn("GOLD d1D", v)
        self.assertEqual(rep.sev("C21", "two Macro faces"), "RED")    # 2.52pp > 0.25
        self.assertEqual(rep.sev("C21", "appear twice"), "RED")

    def test_btc_windows_that_differ_are_not_compared_with_each_other(self):
        self.r.web("macro.json", {"as_of": "2026-09-24", "rows": [
            dict(symbol="BTC", tv="INDEX:BTCUSD", unit="%", last=84375.87, chg1d=-0.01,
                 asof="2026-09-24", cls="Crypto", region="Global")]})
        self.r.web("crypto.json", {"as_of": "2026-09-25", "chg_1d_window_hours": 5.1,
                                   "rows": [dict(symbol="BTC", chg_1d=-0.22)]})
        self.r.xasset({"INDEX:BTCUSD": [(dt.date(2026, 9, 23), 84384.3),
                                        (dt.date(2026, 9, 24), 84375.87)]})
        rep = Rep()
        mq.c21_cross_face(rep, self.r.ctx())
        self.assertEqual(rep.sev("C21"), "OK")
        self.assertIn("in-progress UTC day", rep.checks[-1]["verdict"])      # the OK summary


def ev(label="NULL", **kw):
    e = dict(rule="r", rule_hash="h" * 40, label=label, n_eff=60, n_episodes=40,
             q_bh=0.01, ci=[0.1, 0.3], diff=0.2, split_half=[0.15, 0.25],
             ci_nonoverlap=[0.05, 0.35], method="moving-block bootstrap")
    e.update(kw)
    return e


class TestC22InsightIntegrity(unittest.TestCase):
    def setUp(self):
        self.r = Root()

    def tearDown(self):
        self.r.close()

    def write(self, feed_ev, base_ev, verdict_label=None, terms=(), measured="2026-09-25"):
        self.r.data("insights_basetable.json", {"measured_at": f"{measured}T10:00:00Z",
                                                "evidence": base_ev})
        self.r.web("macro_insights.json", {"built_at_utc": "2026-09-25T10:00:00Z", "faces": {
            "fx": {"status": "ok", "evidence": feed_ev, "stale": [], "freshness": [],
                   "tested_null": [k for k, e in feed_ev.items() if e["label"] == "NULL"],
                   "findings": [], "verdict": {"label": verdict_label,
                                               "terms": [{"id": t, "input": "x"} for t in terms]}}}})

    def test_clean_feed_passes(self):
        e = {"fx_a": ev("VALIDATED"), "fx_b": ev("NULL", ci=[-0.1, 0.1])}
        self.write(e, e, verdict_label="USD CUSHION HOLDS", terms=["fx_a"])
        rep = Rep()
        mq.c22_insight_integrity(rep, self.r.ctx())
        self.assertEqual(rep.sev("C22"), "OK", rep.checks)

    def test_label_drift_gate_breach_and_unbacked_verdict_word(self):
        base = {"fx_a": ev("NULL", ci=[-0.1, 0.1]), "fx_c": ev("VALIDATED", n_eff=5)}
        feed = {"fx_a": ev("VALIDATED", ci=[-0.1, 0.1]), "fx_c": ev("VALIDATED", n_eff=5)}
        self.write(feed, base, verdict_label="BIG CALL", terms=["fx_a"])
        rep = Rep()
        mq.c22_insight_integrity(rep, self.r.ctx())
        self.assertEqual(rep.sev("C22", "not the basetable"), "RED")
        g = next(c["verdict"] for c in rep.checks if "house gate" in c["verdict"])
        self.assertIn("basetable:fx_c (n_eff 5 < 20)", g)
        self.assertIn("fx:fx_a", g)                                   # CI spans 0
        self.assertEqual(rep.sev("C22", "verdict word"), "RED")

    def test_gate_rules(self):
        self.assertEqual(mq.validated_gate(ev("VALIDATED")), [])
        self.assertTrue(mq.validated_gate(ev(split_half=[0.1, -0.05])))
        self.assertTrue(mq.validated_gate(ev(q_bh=0.2)))
        self.assertTrue(mq.validated_gate(ev(n_episodes=9)))
        self.assertTrue(mq.validated_gate(ev(ci_nonoverlap=[-0.01, 0.3])))
        self.assertTrue(mq.validated_gate(ev(wilson=[0.4, 0.6], wilson_ref=0.5)))

    def test_old_basetable(self):
        e = {"fx_a": ev("VALIDATED")}
        self.write(e, e, measured="2026-09-10")
        rep = Rep()
        mq.c22_insight_integrity(rep, self.r.ctx())
        self.assertEqual(rep.sev("C22", "base-rate table"), "AMBER")   # 15 days


class TestC23Sizes(unittest.TestCase):
    def test_budget_cap_and_backup_exclusion(self):
        r = Root()
        try:
            r.web("macro_insights.json", {"x": "y" * 400})
            with open(os.path.join(r.root, "web", "data", "big.bin"), "wb") as fh:
                fh.write(b"0" * 3000)
            with open(os.path.join(r.root, "web", "data", "old.json.bak_2026"), "wb") as fh:
                fh.write(b"0" * 9000)
            rep = Rep()
            mq.c23_sizes(rep, r.ctx(), cap=2000, warn=1500, feed_max=100)
            self.assertEqual(rep.sev("C23", "budget"), "AMBER")
            v = next(c["verdict"] for c in rep.checks if "Pages" in c["verdict"])
            self.assertIn("big.bin", v)
            self.assertNotIn("old.json", v)
            self.assertEqual(rep.sev("C23", "fails the WHOLE deploy"), "RED")
        finally:
            r.close()


class TestRunAllIsolation(unittest.TestCase):
    def test_garbage_inputs_never_raise(self):
        r = Root()
        try:
            with open(os.path.join(r.root, "web", "data", "fx.json"), "w") as fh:
                fh.write("{not json")
            rep = Rep()
            mq.run_all(rep, today=TODAY, burn_in=True, root=r.root)
            self.assertTrue({"C19", "C20", "C22"} <= {c["id"] for c in rep.checks})
            self.assertFalse(any(c["severity"] == "RED" for c in rep.checks))
            self.assertFalse(any(c["dataset"] == "(check crashed)" for c in rep.checks),
                             [c for c in rep.checks if c["dataset"] == "(check crashed)"])
        finally:
            r.close()


class TestC3HoleColumns(unittest.TestCase):
    def profile(self, rows):
        with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
            json.dump({"as_of": "2026-09-24", "board": {}, "rows": rows}, fh)
        try:
            return qc.build_profile("fx.json", qc.F["fx.json"], path=fh.name)
        finally:
            os.unlink(fh.name)

    def rows(self, n_blank_chg, n_blank_rv=0):
        out = []
        for i in range(30):
            out.append(dict(pair=f"USD/X{i:02d}", region="APAC", last=1.0,
                            chg1d=None if i < n_blank_chg else 0.1,
                            rv20=None if i < n_blank_rv else 5.0, z90=0.1))
        return out

    def baseline(self):
        p = self.profile(self.rows(0))
        slot = p.markets["APAC"]
        nulls = {c: round(1.0 - slot["nonnull"].get(c, 0) / slot["n"], 4) for c in p.columns}
        return {"files": {"fx.json": {"markets": {"APAC": {"n_rows": 30, "nulls": nulls,
                                                           "provisional": {}}}}}}

    def run_c3(self, rows):
        rep = qc.Report()
        qc.c3_null_regression(rep, {"fx.json": self.profile(rows)}, self.baseline(),
                              only_file="fx.json")
        return [c for c in rep.checks if c["severity"] != "OK"]

    def test_hole_blanked_change_is_tolerated_below_the_cap(self):
        self.assertEqual(self.run_c3(self.rows(4)), [])          # 13% null chg1d

    def test_feed_loss_still_fires(self):
        bad = self.run_c3(self.rows(20))                          # 67% null chg1d
        self.assertTrue(bad and bad[0]["severity"] == "RED", bad)

    def test_other_columns_still_watched(self):
        bad = self.run_c3(self.rows(0, n_blank_rv=4))             # rv20 13% null
        self.assertTrue(bad and "rv20" in bad[0]["verdict"], bad)


class TestReseed(unittest.TestCase):
    def test_reseed_touches_only_named_files_and_logs_a_revision(self):
        with tempfile.TemporaryDirectory() as td:
            base_path = os.path.join(td, "qa_baseline.json")
            with open(base_path, "w") as fh:
                json.dump({"files": {"ma.json": {"markets": {"US": {"n_rows": 5}}},
                                     "fx.json": {"markets": {"APAC": {"n_rows": 26}}}},
                           "revisions": [{"date": "2026-09-15", "file": "x"}]}, fh)
            fxp = os.path.join(td, "fx.json")
            with open(fxp, "w") as fh:
                json.dump({"as_of": "2026-09-24", "board": {},
                           "rows": [dict(pair="USD/SGD", region="APAC", last=1.0, chg1d=None)]}, fh)
            prof = {"fx.json": qc.build_profile("fx.json", qc.F["fx.json"], path=fxp)}
            old = qc.BASELINE_PATH
            qc.BASELINE_PATH = base_path
            try:
                done = qc.reseed_files(prof, ["fx.json", "gdp.json"], "test")
            finally:
                qc.BASELINE_PATH = old
            b = json.load(open(base_path))
            self.assertEqual(len(done), 1)
            self.assertEqual(b["files"]["ma.json"], {"markets": {"US": {"n_rows": 5}}})
            self.assertEqual(b["files"]["fx.json"]["markets"]["APAC"]["n_rows"], 1)
            self.assertEqual(b["files"]["fx.json"]["markets"]["APAC"]["nulls"]["chg1d"], 1.0)
            self.assertEqual(len(b["revisions"]), 2)
            self.assertEqual(b["revisions"][-1]["n_rows"]["APAC"], [26, 1])


if __name__ == "__main__":
    unittest.main()
