"""Offline tests for the schema-v4 metric standard (2026-10-07): the platform engine's perf_std / forward_h /
scorecard / outcome_floor reading, validate_card's new warnings, build_mrm_hub.fwd_h and build_mrm_cards std/score.

No network, no live files: the engine is imported from the model-risk-platform checkout by absolute path under a
private module name (never as `engine_models`, which would be the cockpit SHIM that rewrites live feeds), with a
scratch `--out` on argv so it is in scratch mode, and its price panel is replaced by a synthetic one per test.

Hand computation for the synthetic panel (60 names S00..S59, close_k(d) = 100 * (1 + 0.001 * k * d), SPY
100 * (1 + 0.0005 * d), h = 5, snapshot = session 0):
  ret_h(k) = 0.005 k; S10 has no close at session 5, so its last close at or before it (session 4) is used:
  0.004 * 10 = 0.04. mean = (0.005 * 1770 - 0.01) / 60 = 0.147333 -> 0.1473; spy_h = 0.0025;
  excess = 100 * (0.1473 - 0.0025) = 14.48 pp; hit = 59/60 (k = 0 does not beat SPY) = 0.9833;
  target 0.20: best close within 5 sessions >= +20% <=> 0.005 k >= 0.2 <=> k >= 40 -> 20/60 = 0.3333.
"""
import importlib.util
import json
import math
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))
ENGINE = Path(os.environ.get("MRM_ENGINE", ROOT.parent / "model-risk-platform" / "pipeline" / "engine_models.py"))

import build_mrm_cards as B  # noqa: E402
import build_mrm_hub as H  # noqa: E402

E = V = None
if ENGINE.exists():
    _tmp = tempfile.mkdtemp(prefix="ms_test_")
    _argv = sys.argv
    sys.argv = ["engine_models.py", "--out", os.path.join(_tmp, "feed.json")]   # scratch mode: nothing persisted
    try:
        spec = importlib.util.spec_from_file_location("mrm_platform_engine_under_test", str(ENGINE))
        E = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(E)
        V = sys.modules.get("validate_card")
    finally:
        sys.argv = _argv
        import shutil
        shutil.rmtree(_tmp, ignore_errors=True)       # only the path string matters (scratch mode); nothing is written
need_engine = unittest.skipUnless(E is not None and E.SCRATCH, "model-risk-platform engine not found next to the cockpit")


def panel(n_names=60, n_days=30, hole=("S10", 5)):
    dates = pd.bdate_range("2026-01-05", periods=n_days)
    d = np.arange(n_days, dtype=float)
    wide = pd.DataFrame({f"S{k:02d}": 100 * (1 + 0.001 * k * d) for k in range(n_names)}, index=dates)
    if hole:
        wide.loc[dates[hole[1]], hole[0]] = np.nan
    spy = pd.Series(100 * (1 + 0.0005 * d), index=dates)
    return wide, spy


def picks(n=60, basket=10):
    return [{"symbol": f"S{k:02d}", "rank": n - k, "score": float(k), "basket": k >= n - basket} for k in range(n)]


class EngineCase(unittest.TestCase):
    def setUp(self):
        self.saved = dict(E._px)
        E._px.clear()
        E._px["wide"], E._px["spy"] = panel()

    def tearDown(self):
        E._px.clear()
        E._px.update(self.saved)


@need_engine
class HorizonReadTests(EngineCase):
    def test_matured_vintage_hand_numbers(self):
        t = E.track_picks(picks(), "2026-01-05", 5)
        b, c = E.forward_h(t, 5, 0.20)
        self.assertTrue(b["matured"])
        self.assertEqual(b["matures"], "2026-01-12")               # session 5 = the 6th business day
        self.assertEqual((b["n"], b["mean_ret"], b["spy_ret"], b["excess"]), (60, 0.1473, 0.0025, 14.48))
        self.assertEqual((b["hit"], b["target_hit"]), (0.9833, 0.3333))
        self.assertGreater(b["ic"], 0.99)                          # score = k, return rises with k
        self.assertEqual(c, {"n": 60, "hit": 59, "hit_n": 60, "target": 20})

    def test_basket_selection_and_no_target(self):
        t = E.track_picks(picks(), "2026-01-05", 5)
        b, _ = E.forward_h(t, 5, None, t["basket"])
        self.assertEqual(b["n"], 10)
        self.assertIsNone(b["target_hit"])
        self.assertIsNone(b["ic"])                                 # 10 picks < ic_min_picks (50)

    def test_young_vintage_estimates_maturity_on_the_holiday_calendar(self):
        dates = E._px["wide"].index
        t = E.track_picks(picks(), dates[-3].date().isoformat(), 5)
        b, c = E.forward_h(t, 5, 0.2)
        self.assertFalse(b["matured"])
        self.assertIsNone(b["n"])
        # last panel date Fri 2026-02-13; 3 more sessions skip Presidents Day (Mon 02-16)
        self.assertEqual(b["matures"], "2026-02-19")
        self.assertEqual(c["n"], 0)

    def test_existing_tracking_values_do_not_move(self):
        t0 = E.track_picks(picks(), "2026-01-05")
        t1 = E.track_picks(picks(), "2026-01-05", 5)
        for k in ("slot", "entry", "last_px", "ret", "mfe", "mae", "basket", "n_obs"):
            np.testing.assert_array_equal(t0[k], t1[k])
        self.assertNotIn("fh", t0)

    def test_unpriced_picks(self):
        t = E.track_picks([{"symbol": "NSE:XYZ", "score": 1.0}], "2026-01-05", 5)
        b, c = E.forward_h(t, 5, None)
        self.assertTrue(b["matured"])
        self.assertEqual((b["n"], b["mean_ret"], c["n"]), (0, None, 0))


def row(date, f=None, fwd=None):
    r = {"date": date, "forward": fwd or {"days": 0}}
    r["forward_h"] = f
    return r


def fh(excess, n=10, hit=0.5, target_hit=None, ic=None, h=10, matured=True, matures="2026-01-20"):
    return {"h": h, "matured": matured, "n": n if matured else None, "mean_ret": None, "median_ret": None,
            "spy_ret": None, "excess": excess if matured else None, "hit": hit if matured else None,
            "target_hit": target_hit, "ic": ic, "matures": matures}


def std(cls="ranker", h=10, target=None, raw=None, declared=True):
    return {"class": cls, "class_raw": raw if raw is not None else cls, "h": h, "h_raw": h, "h_declared": declared,
            "benchmark": "SPY", "target_return": target}


def entry(rows, status="ok", **kw):
    m = {"id": "M-900", "outputs_status": status, "outputs_history": rows, "summary": {}, "classification": {"class": "model"},
         "triggers": [], "alerts": [], "validation": {}, "tier": 2, "status_kind": "production", "frequency": {}}
    m.update(kw)
    return m


@need_engine
class PerfStdTests(unittest.TestCase):
    def test_states(self):
        card = {}
        self.assertEqual(E.build_perf_std(card, entry([]), std(cls=None, raw=None), {})["reason"], "perf_class not declared")
        ps = E.build_perf_std(card, entry([]), std(cls=None, raw="Rankr"), {})
        self.assertEqual((ps["state"], ps["reason"]), ("not_measurable", "perf_class 'Rankr' is not in the vocabulary"))
        self.assertEqual(E.build_perf_std(card, entry([row("2026-01-05")]), std(cls="tool"), {})["state"], "n/a")
        ps = E.build_perf_std(card, entry([], status="empty"), std(), {})
        self.assertEqual((ps["state"], ps["reason"], ps["live"]), ("n/a", "publishes no pick list", None))
        s = std(h=None, declared=False)
        self.assertEqual(E.build_perf_std(card, entry([row("2026-01-05")]), s, {})["reason"], "horizon_sessions not declared")
        s = dict(std(h=None), h_raw=None)
        self.assertEqual(E.build_perf_std(card, entry([row("2026-01-05")]), s, {})["reason"], "no forward claim (horizon_sessions null)")
        young = entry([row("2026-01-05", fh(None, matured=False, matures="2026-01-20"))])
        ps = E.build_perf_std(card, young, std(), {})
        self.assertEqual(ps["state"], "early")
        self.assertIn("2026-01-20", ps["reason"])
        self.assertEqual(ps["live"]["vintages_matured"], 0)
        unpriced = entry([row("2026-01-05", fh(None, n=0))])
        self.assertEqual(E.build_perf_std(card, unpriced, std(), {})["state"], "not_measurable")
        ps = E.build_perf_std(card, entry([], status="ok"), std(), {})          # a list, no vintage persisted yet
        self.assertEqual((ps["state"], ps["reason"]), ("early", "no vintage persisted yet"))

    def test_live_aggregates(self):
        rows = [row("2026-01-07", fh(3.0, ic=0.1)), row("2026-01-06", fh(-1.0, ic=0.3)),
                row("2026-01-05", fh(1.0)), row("2026-01-08", fh(None, matured=False, matures="2026-01-22"))]
        counts = {"2026-01-07": {"n": 10, "hit": 7, "hit_n": 10, "target": 2},
                  "2026-01-06": {"n": 10, "hit": 3, "hit_n": 10, "target": 1},
                  "2026-01-05": {"n": 20, "hit": 10, "hit_n": 20, "target": 0}}
        ps = E.build_perf_std({}, entry(rows), std(target=0.1), counts)
        L = ps["live"]
        self.assertEqual(ps["state"], "measured")
        self.assertEqual((L["vintages_total"], L["vintages_matured"], L["n_picks"]), (4, 3, 40))
        self.assertEqual(L["excess_h_mean"], 1.0)
        self.assertEqual(L["excess_h_se"], round(float(np.std([3.0, -1.0, 1.0], ddof=1)) / math.sqrt(3), 2))
        self.assertEqual((L["beat_h"], L["hit_h"], L["target_hit_h"]), (0.6667, 0.5, 0.075))
        self.assertEqual((L["ic_h"], L["ic_n"]), (0.2, 2))
        self.assertEqual((L["basis"], L["vs"], L["next_matures"]), ("close→close", "SPY", "2026-01-22"))

    def test_now_is_the_hub_forward_record(self):
        fw = [{"days": 9, "mean_ret": 0.05, "spy_ret": 0.01}, {"days": 9, "mean_ret": -0.02, "spy_ret": 0.01},
              {"days": 3, "mean_ret": 0.5, "spy_ret": 0.0}]
        m = entry([row(f"2026-01-0{i + 5}", None, f) for i, f in enumerate(fw)])
        self.assertEqual(E.fwd_now(m), {"mean_excess": 0.5, "n": 2, "beat": 1})
        h = H.fwd(m)
        self.assertEqual((h["n"], h["mean_excess"], h["beat"]), (2, 0.5, 1))

    def test_hub_fwd_h_ties_to_live(self):
        rows = [row("2026-01-07", fh(3.333)), row("2026-01-06", fh(-1.111)), row("2026-01-05", fh(None, matured=False))]
        m = entry(rows)
        live = E.build_perf_std({}, m, std(), {})["live"]
        self.assertEqual(H.fwd_h(m), {"n": 2, "mean_excess": live["excess_h_mean"], "beat": 1, "h": 10})
        self.assertEqual(live["vintages_matured"], 2)
        self.assertIsNone(H.fwd_h(entry(rows, status="empty")))
        self.assertIsNone(H.fwd_h(entry([row("2026-01-05", fh(None, matured=False))])))

    def test_declared_basis(self):
        self.assertEqual(E._declared_basis([{"window": "WF 2017-25 · close→open"}]), "close→open")
        self.assertEqual(E._declared_basis([{"window": "Close -> Close"}]), "close→close")
        self.assertIsNone(E._declared_basis([{"window": "WF 2016-25"}, {}]))


@need_engine
class DeclarationTests(unittest.TestCase):
    def test_std_card(self):
        s = E.std_card({"perf_class": " Ranker ", "horizon_sessions": 21, "benchmark": "  SPY  ", "target_return": 0.1})
        self.assertEqual((s["class"], s["h"], s["benchmark"], s["target_return"]), ("ranker", 21, "SPY", 0.1))
        for bad in (True, 0, 21.0, "21", -3):
            self.assertIsNone(E.std_card({"horizon_sessions": bad})["h"], bad)
        self.assertIsNone(E.std_card({"target_return": -1})["target_return"])
        self.assertIsNone(E.std_card({"perf_class": "oracle"})["class"])
        self.assertFalse(E.std_card({})["h_declared"])

    def test_std_rows(self):
        rows = [{"key": "auc", "value": 0.8, "unit": "", "window": "WF", "source": "doc", "measurable": True},
                {"key": "rank_ic", "value": 0.1},                                # not a classifier key: dropped
                {"key": "auc", "value": 0.9},                                    # repeat: dropped
                {"key": "brier", "value": 0.2, "measurable": False, "reason": "r"},
                {"key": "base_rate", "value": None},
                "junk", {"key": "precision_k", "value": float("nan")}, {"key": "n_obs", "value": 10}]
        out = E.std_rows({"development": {"performance": {"standard": rows}}}, "classifier")
        self.assertEqual([r["key"] for r in out], ["auc", "brier", "base_rate", "precision_k", "n_obs"])
        self.assertEqual([list(r) for r in out][0], list(E.STD_ROW_KEYS))
        self.assertEqual((out[1]["value"], out[1]["measurable"]), (None, False))     # measurable false -> null
        self.assertEqual((out[2]["measurable"], out[3]["value"]), (False, None))     # inferred / NaN -> null
        self.assertEqual(E.std_rows({"development": {"performance": {"standard": rows}}}, "tool"), [])
        self.assertEqual(E.std_rows({}, "ranker"), [])

    def test_stamp_with_a_time_is_a_vintage_date(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "outputs.json").write_text(json.dumps(
                {"as_of": "2026-10-06T20:35:05+00:00", "rows": [{"symbol": "AAA", "score": 2}, {"symbol": "BBB", "score": 1}]}))
            out, pk, note = E.build_outputs(d, {"source": "outputs.json", "ranking_column": "score"})
        self.assertIsNone(note)
        self.assertEqual((out["as_of"], out["as_of_ts"]), ("2026-10-06", "2026-10-06T20:35:05+00:00"))
        with tempfile.TemporaryDirectory() as d:
            Path(d, "outputs.json").write_text(json.dumps({"as_of": "2026-10-06", "rows": [{"symbol": "AAA", "score": 2}]}))
            out, _, _ = E.build_outputs(d, {"source": "outputs.json", "ranking_column": "score"})
        self.assertEqual(out["as_of"], "2026-10-06")
        self.assertNotIn("as_of_ts", out)


@need_engine
class ScorecardTests(unittest.TestCase):
    def ps(self, declared, state="measured", cls="ranker", live=None, reason=None):
        return {"class": cls, "h": 10, "benchmark": "SPY", "target_return": None, "declared": declared,
                "live": live, "state": state, "reason": reason}

    def test_primary_secondary_and_headline(self):
        d = [dict(zip(E.STD_ROW_KEYS, (k, v, "", None, None, "WF", "doc", v is not None, None if v is not None else "r")))
             for k, v in (("rank_ic", 0.03), ("excess_h", None), ("hit_h", 0.55), ("n_obs", 100))]
        m = entry([row("2026-01-05")], perf_std=self.ps(d), data_sources=[{"name": "TradingView daily OHLCV (panel)"}, "SEC EDGAR"],
                  summary={"features": ["12-1 momentum", " ", "x" * 60], "method_name": "XGB", "horizon": "21 sessions (weekly)"})
        sc = E.build_scorecard({}, m)
        self.assertEqual(sc["primary"], {k: d[0][k] for k in E.SCORE_ROW_KEYS})
        self.assertEqual([r["key"] for r in sc["secondary"]], ["excess_h", "hit_h"])
        self.assertEqual(sc["headline"], "declared")
        self.assertEqual(sc["inputs"], ["TradingView daily OHLCV", "SEC EDGAR"])
        self.assertEqual(len(sc["features"]), 2)
        self.assertLessEqual(len(sc["features"][1]), 40)
        self.assertEqual((sc["horizon_text"], sc["publishes_list"], sc["freq"]), ("10 sessions", True, "n/a"))
        unmeasured = [dict(d[1])]
        sc = E.build_scorecard({}, entry([row("2026-01-05")], perf_std=self.ps(unmeasured, state="early")))
        self.assertEqual(sc["headline"], "live")

    def test_placeholders(self):
        for ps, why in ((self.ps([], state="not_measurable", cls=None, reason="perf_class not declared"), "perf_class not declared"),
                        (self.ps([], state="n/a", cls="tool"), "tool: no metric"),
                        (self.ps([], state="n/a"), "no metric declared")):
            sc = E.build_scorecard({}, entry([], status="empty", perf_std=ps))
            self.assertEqual(sc["primary"]["reason"], why)
            self.assertIs(sc["primary"]["measurable"], False)
            self.assertIsNone(sc["primary"]["key"])
            self.assertEqual((sc["secondary"], sc["headline"], sc["publishes_list"]), ([], "none", False))


@need_engine
class OutcomeFloorTests(unittest.TestCase):
    def test_v4_reading_prefers_the_basket_and_the_target(self):
        rows = []
        for i, d in enumerate(("2026-01-05", "2026-01-06", "2026-01-07")):
            r = row(d, fh(1.0, n=40, hit=0.5, target_hit=0.1))
            r["forward_basket_h"] = fh(1.0, n=20, hit=0.6, target_hit=0.15 + i / 10)
            rows.append(r)
        rows.append(row("2026-01-08", fh(None, matured=False, matures="2026-01-23")))
        oc = {"hit_rate_floor": 0.2, "matured_cohorts": [{"vintage": "x"}]}
        E._fill_outcome_h(oc, entry(rows), std(target=1.5))
        cs = oc["matured_cohorts"]
        self.assertEqual([c["hit_rate"] for c in cs[:3]], [0.15, 0.25, 0.35])
        self.assertEqual([c["pass"] for c in cs[:3]], [False, True, True])
        self.assertEqual((cs[3]["matured"], oc["next_measurable"], oc["n_vintages"]), (False, "2026-01-23", 4))
        self.assertEqual(oc["measure"]["metric"], "target_hit_h")
        E._fill_outcome_h(oc, entry(rows), std(target=None))
        self.assertEqual(oc["matured_cohorts"][0]["hit_rate"], 0.6)
        self.assertEqual(oc["measure"]["metric"], "hit_h")

    def test_legacy_reading_without_a_horizon(self):
        m = entry([{"date": "2026-01-05", "forward": {"hit150": 0.3, "n": 9}}])
        panel_ = {"outcome": {"hit_rate_floor": 0.2, "matured_cohorts": [{"vintage": "2026-01-05", "matured": True}]}}
        E.fill_outcome(panel_, m, std(h=None))
        c = panel_["outcome"]["matured_cohorts"][0]
        self.assertEqual((c["hit_rate"], c["pass"]), (0.3, True))
        self.assertNotIn("measure", panel_["outcome"])


@unittest.skipUnless(V is not None and hasattr(V, "metric_standard"), "validate_card with schema v4 not found")
class ValidatorTests(unittest.TestCase):
    V4 = ("/perf_class", "/horizon_sessions", "/benchmark", "/target_return", "/summary/features",
          "/development/period", "/development/performance/standard")

    def issues(self, **over):
        c = {"id": "M-900", "name": "x", "category": "c", "status": "research", "owner": "o", "version": "v1",
             "materiality": {"rating": "Low"}, "complexity": {"rating": "Low"},
             "development": {"purpose": "p"}, "validation": {"rating": "FIT", "date": "2026-09-01"}}
        for k, v in over.items():
            if k in ("period", "standard"):
                if k == "period": c["development"]["period"] = v
                else: c["development"]["performance"] = {"standard": v}
            elif k == "features":
                c["summary"] = {"features": v}
            else:
                c[k] = v
        with tempfile.TemporaryDirectory() as d:
            out = V.validate_card(c, d, {})
        return [i for i in out if i["path"].startswith(self.V4)]

    def good_row(self, **kw):
        r = {"key": "rank_ic", "value": 0.02, "unit": "", "ci": [0.01, 0.03], "vs": "base", "window": "WF 2016-25",
             "source": "docs/DEV.md §5", "measurable": True, "reason": None}
        r.update(kw)
        return r

    def test_absent_fields_raise_nothing(self):
        self.assertEqual(self.issues(), [])

    def test_a_clean_declaration_raises_nothing(self):
        got = self.issues(perf_class="ranker", horizon_sessions=21, benchmark="SPY", target_return=0.1,
                          features=["12-1 momentum"], standard=[self.good_row()],
                          period={"train": "2016-01→2022-12", "test": "2023→2025", "oos": "walk-forward yearly",
                                  "as_of": "2026-09-01"})
        self.assertEqual(got, [])

    def test_every_finding_is_a_warning(self):
        got = self.issues(perf_class="oracle", horizon_sessions=21.5, benchmark="", target_return=150,
                          features=["x" * 41, 3, "a", "b", "c", "d"],
                          period={"train": "n/a", "test": "2016", "oos": "", "as_of": "2026-13-01"},
                          standard=[self.good_row(key="auc"), self.good_row(value="0.02"), self.good_row(unit="percent"),
                                    self.good_row(ci=[3, 1]), self.good_row(measurable=False, reason=None),
                                    self.good_row(source=None), {"key": "n_obs", "value": None}, "x"])
        paths = {i["path"] for i in got}
        self.assertTrue(got)
        self.assertEqual({i["severity"] for i in got}, {"warn"})
        for p in ("/perf_class", "/horizon_sessions", "/benchmark", "/target_return", "/summary/features",
                  "/summary/features/0", "/summary/features/1", "/development/period/train", "/development/period/test",
                  "/development/period/oos", "/development/period/as_of", "/development/performance/standard",
                  "/development/performance/standard/1/value", "/development/performance/standard/2/unit",
                  "/development/performance/standard/3/ci", "/development/performance/standard/4/reason",
                  "/development/performance/standard/5/source", "/development/performance/standard/6/measurable",
                  "/development/performance/standard/7"):
            self.assertIn(p, paths, p)

    def test_unknown_key_for_the_class_and_tool_rules(self):
        got = self.issues(perf_class="classifier", standard=[self.good_row()])
        self.assertEqual([i["path"] for i in got], ["/development/performance/standard/0/key"])
        tool = self.issues(perf_class="tool", standard=[], horizon_sessions=20,
                           period={"train": "n/a", "test": "n/a", "oos": "none", "as_of": "2026-09-03"})
        self.assertEqual(tool, [])
        model_na = self.issues(perf_class="pricing", period={"train": "n/a", "test": "not stated", "oos": "none"})
        self.assertEqual([i["path"] for i in model_na], ["/development/period/train"])
        rows_on_tool = self.issues(perf_class="tool", standard=[self.good_row()])
        self.assertEqual([i["path"] for i in rows_on_tool], ["/development/performance/standard"])


class CardsBuilderTests(unittest.TestCase):
    def base(self, **kw):
        m = {"id": "M-011", "name": "x", "outputs_status": "ok", "outputs": {"as_of": "2026-01-05", "recommendations": []},
             "outputs_history": []}
        m.update(kw)
        return m

    def test_keys_and_fallback_shape(self):
        self.assertEqual(B.CARD_KEYS[-2:], ("std", "score"))
        c = B.card(self.base())
        self.assertEqual(list(c["std"]), list(B.STD_KEYS))
        self.assertEqual(list(c["score"]), list(B.SCORE_KEYS))
        self.assertEqual((c["std"]["state"], c["std"]["declared"], c["std"]["live"]), ("not_measurable", [], None))
        self.assertEqual(list(c["score"]["primary"]), list(B.ROW_KEYS))
        self.assertIs(c["score"]["primary"]["measurable"], False)
        self.assertEqual((c["score"]["id"], c["score"]["headline"], c["score"]["features"]), ("M-011", "none", []))

    def test_copy_trims_to_the_contract(self):
        row_ = {"key": "rank_ic", "value": 0.02, "unit": "", "ci": None, "vs": None, "window": "WF", "source": "d",
                "measurable": True, "reason": None}
        live = {"h": 10, "vintages_matured": 2, "excess_h_mean": 1.5, "now": {"mean_excess": 0.5, "n": 2, "beat": 1}}
        ps = {"class": "ranker", "h": 10, "benchmark": "SPY", "target_return": None, "declared": [row_, row_, row_, row_],
              "live": live, "state": "measured", "reason": None, "extra": 1}
        sc = {k: None for k in B.SCORE_KEYS}
        sc.update(id="M-011", primary={k: row_[k] for k in B.ROW_KEYS}, secondary=[row_, row_, row_], live=live,
                  state="measured", features=["a"], extra=2)
        c = B.card(self.base(perf_std=ps, scorecard=sc))
        self.assertNotIn("extra", c["std"])
        self.assertNotIn("extra", c["score"])
        self.assertEqual(len(c["score"]["secondary"]), 2)
        self.assertNotIn("source", c["score"]["secondary"][0])
        cards = {"run_date": "2026-01-06", "entries": {"M-011": c}}
        self.assertEqual(B._check_score(cards)[0], "ok")
        hub = {"entries": {"M-011": {"fwd": {"mean_excess": 0.5, "n": 2, "beat": 1},
                                     "fwd_h": {"n": 2, "mean_excess": 1.5, "beat": 2, "h": 10}}}}
        self.assertEqual(B._check_live(cards, hub)[0], "ok")
        hub["entries"]["M-011"]["fwd_h"]["mean_excess"] = 1.6
        self.assertEqual(B._check_live(cards, hub)[0], "fail")
        del hub["entries"]["M-011"]["fwd_h"]
        st, msg = B._check_live(cards, hub)
        self.assertEqual(st, "ok")
        self.assertIn("predates", msg)
        self.assertEqual(B._check_live(cards, None)[0], "skip")
        c["score"]["primary"]["value"] = 0.03
        self.assertEqual(B._check_score(cards)[0], "fail")

    def test_a_not_measurable_primary_must_not_claim_a_key(self):
        c = B.card(self.base())
        cards = {"entries": {"M-011": c}}
        self.assertEqual(B._check_score(cards)[0], "ok")
        c["score"]["primary"]["key"] = "rank_ic"
        self.assertEqual(B._check_score(cards)[0], "fail")



def mcard(*rows):
    return {"development": {"performance": {"standard": list(rows)}}}


def mrow(key, value, **kw):
    r = {"key": key, "value": value, "unit": "", "ci": None, "vs": None, "window": "WF 2016–25", "source": "docs/DEV.md §7",
         "measurable": value is not None, "reason": None if value is not None else "not recorded"}
    r.update(kw)
    return r


@need_engine
class DerivedRowTests(unittest.TestCase):
    """Metric standard v2 (2026-10-08): gini and bss are derived from a classifier's own declared rows, appended after
    them, never counted against max_rows and never duplicating a key the card declares."""

    def derive(self, *rows, pc="classifier"):
        return E.derived_rows(E.std_rows(mcard(*rows), pc), pc)

    def test_gini_from_auc_with_and_without_ci(self):
        d = self.derive(mrow("auc", 0.722, ci=[0.70, 0.74], vs=0.5))
        self.assertEqual([r["key"] for r in d], ["gini"])
        g = d[0]
        self.assertEqual(list(g), list(E.STD_ROW_KEYS))
        self.assertEqual((g["value"], g["unit"], g["ci"], g["vs"], g["window"]), (0.444, "", [0.4, 0.48], 0, "WF 2016–25"))
        self.assertEqual((g["measurable"], g["reason"]), (True, None))
        self.assertTrue(g["source"].startswith("derived: 2\u00b7AUC \u2212 1"))
        g = self.derive(mrow("auc", 0.7981))[0]                         # M-001: no ci on the auc row
        self.assertEqual((g["value"], g["ci"]), (0.5962, None))
        self.assertEqual(self.derive(mrow("auc", None)), [])            # an auc the record lacks derives nothing

    def test_bss_from_vs_and_from_the_base_rate_row(self):
        d = self.derive(mrow("auc", 0.722), mrow("brier", 0.2004), mrow("base_rate", 62.2, unit="%"))   # M-012
        b = d[1]
        self.assertEqual([r["key"] for r in d], ["gini", "bss"])
        self.assertEqual((b["value"], b["unit"], b["ci"], b["vs"]), (14.8, "%", None, 0))
        self.assertIn("b0 = 0.2351, from the base-rate row", b["source"])
        b = self.derive(mrow("brier", 0.14259, vs=0.1442), mrow("base_rate", 17.47, unit="%"))[0]      # M-020
        self.assertEqual((b["key"], b["value"]), ("bss", 1.1))
        self.assertIn("b0 = 0.1442, from vs", b["source"])
        b = self.derive(mrow("brier", 0.2004, vs="base-rate Brier"), mrow("base_rate", 62.2, unit="%"))[0]
        self.assertEqual(b["value"], 14.8)                               # a text vs falls back to the base-rate row
        self.assertEqual(self.derive(mrow("brier", 0.2004)), [])         # no base-rate Brier anywhere: nothing
        self.assertEqual(self.derive(mrow("brier", None), mrow("base_rate", 62.2, unit="%")), [])

    def test_a_declared_key_is_not_duplicated(self):
        c = mcard(mrow("auc", 0.722), mrow("gini", 0.45), mrow("brier", 0.2, vs=0.25), mrow("bss", 19.0, unit="%"))
        ps = E.build_perf_std(c, entry([]), std(cls="classifier"), {})
        keys = [r["key"] for r in ps["declared"]]
        self.assertEqual(keys, ["auc", "gini", "brier", "bss"])
        self.assertEqual(ps["declared"][1]["value"], 0.45)               # the card's own number, not 2·AUC − 1

    def test_no_derived_rows_for_a_ranker(self):
        self.assertEqual(E.derived_rows([dict(mrow("auc", 0.7), measurable=True)], "ranker"), [])
        c = mcard(mrow("rank_ic", 0.0244), mrow("icir", 0.1783), mrow("n_obs", 486))
        ps = E.build_perf_std(c, entry([]), std(cls="ranker"), {})
        self.assertEqual([r["key"] for r in ps["declared"]], ["rank_ic", "icir", "n_obs"])
        self.assertTrue(all(not str(r["source"]).startswith("derived") for r in ps["declared"]))

    def test_derived_rows_follow_the_cap_and_keep_the_primary(self):
        cap = int(E.metric_standard(E.POLICY)["max_rows"])
        # filler keys put base_rate exactly one past the cap (cap 6: ks, recall_k, f1_k; v3's cap 7 adds lift_k)
        keys = ["auc", "precision_k", "brier"] + ["ks", "recall_k", "f1_k", "lift_k"][:cap - 3] + ["base_rate", "n_obs"]
        vals = {"auc": 0.722, "brier": 0.2004, "base_rate": 62.2, "n_obs": 1000}
        # the brier row carries its own base-rate Brier (vs): base_rate is the row just past the cap, and a
        # derivation reads only the rows the engine kept
        c = mcard(*[mrow(k, vals.get(k, 50.0), unit="%" if k == "base_rate" else "",
                         vs=0.2351 if k == "brier" else None) for k in keys])
        ps = E.build_perf_std(c, entry([]), std(cls="classifier"), {})
        got = [r["key"] for r in ps["declared"]]
        self.assertEqual(got, keys[:cap] + ["gini", "bss"])             # derived rows ride outside max_rows
        c = mcard(*[mrow(k, vals.get(k, 50.0), unit="%" if k == "base_rate" else "") for k in keys])
        self.assertEqual([r["key"] for r in E.build_perf_std(c, entry([]), std(cls="classifier"), {})["declared"]],
                         keys[:cap] + ["gini"])                         # base_rate dropped by the cap: no bss
        m = entry([row("2026-01-05")], perf_std=ps)
        sc = E.build_scorecard({}, m)
        self.assertEqual(sc["primary"]["key"], "auc")                    # primary = the first DECLARED row
        self.assertEqual([r["key"] for r in sc["secondary"]], ["precision_k", "brier"])


@need_engine
class VocabularyV2Tests(unittest.TestCase):
    def test_new_keys_are_in_the_vocabulary(self):
        ms = E.metric_standard(E.POLICY)
        self.assertGreaterEqual(int(ms["version"]), 2)
        out = E.std_rows(mcard(mrow("rank_ic", 0.02), mrow("icir", 0.18), mrow("gini", 0.3), mrow("bogus", 1)), "ranker")
        self.assertEqual([r["key"] for r in out], ["rank_ic", "icir"])   # gini is a classifier key; bogus is nobody's
        out = E.std_rows(mcard(mrow("auc", 0.7), mrow("ks", 31.0, unit="%"), mrow("recall_k", 22.0, unit="%"),
                               mrow("f1_k", 18.0, unit="%"), mrow("icir", 0.2), mrow("bogus", 1)), "classifier")
        self.assertEqual([r["key"] for r in out], ["auc", "ks", "recall_k", "f1_k"])
        for k in ("gini", "ks", "bss", "recall_k", "f1_k", "icir"):
            self.assertTrue(ms["key_labels"].get(k), k)

    def test_validator_accepts_the_new_keys(self):
        vt = ValidatorTests()
        rows = [vt.good_row(), vt.good_row(key="icir", value=0.18, ci=None, vs="9 of 10 years positive")]
        self.assertEqual(vt.issues(perf_class="ranker", standard=rows), [])
        rows = [vt.good_row(key=k, unit="%" if k != "gini" else "") for k in ("auc", "gini", "ks", "bss", "recall_k", "f1_k")]
        self.assertEqual(vt.issues(perf_class="classifier", standard=rows), [])
        got = vt.issues(perf_class="classifier", standard=[vt.good_row(key="icir")])
        self.assertEqual([i["path"] for i in got], ["/development/performance/standard/0/key"])


def vintage(d, symbols, excess=None, h=10):
    """A persisted vintage: picks for `symbols` and, when `excess` is given, a matured forward_h."""
    r = row(d, fh(excess, h=h) if excess is not None else fh(None, matured=False, h=h))
    r["picks"] = [{"symbol": s, "rank": i + 1, "score": float(-i)} for i, s in enumerate(symbols)]
    return r


def weekly(n, start="2026-01-05", step=7):
    """n vintage dates `step` calendar days apart (Mondays when step = 7)."""
    d0 = pd.Timestamp(start)
    return [(d0 + pd.Timedelta(days=step * i)).date().isoformat() for i in range(n)]


@need_engine
class OverlapSeTests(unittest.TestCase):
    """Metric standard v3 (2026-10-08): excess_h_se is Newey-West on the vintage series in date order when lists
    closer than h sessions apart overlap; the naive s.e. is always kept as excess_h_se_naive."""

    X = [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]

    def test_newey_west_on_the_test_vector(self):
        # gamma0 = 2.916667, gamma1 = 1.458333, lrv = gamma0 + 2 * (1 - 1/2) * gamma1 = 4.375, se = sqrt(4.375 / 6)
        self.assertAlmostEqual(E._nw_se(self.X, 1), 0.853913, places=6)
        self.assertAlmostEqual(E._nw_se(self.X, 1) ** 2 * 6, 4.375, places=9)
        self.assertAlmostEqual(E._nw_se(self.X, 0) ** 2 * 6, 2.916667, places=6)
        ds = weekly(6)                                   # weekly lists = 5 sessions apart; h = 10 -> L = 1
        se = E._se_read(list(zip(ds, self.X)), 10)
        self.assertEqual((se["method"], se["lag"]), ("newey-west", 1))
        self.assertAlmostEqual(se["se"], 0.853913, places=6)
        self.assertAlmostEqual(se["naive"], 0.763763, places=6)
        self.assertEqual(se["note"], "Newey–West, 1 lag: lists 5 sessions apart overlap at a 10-session horizon")
        # through perf_std.live, with outputs_history out of date order: the series is re-sorted by date
        order = [2, 0, 5, 1, 4, 3]
        rows = [row(ds[i], fh(self.X[i], h=10)) for i in order]
        L = E.build_perf_std({}, entry(rows), std(h=10), {})["live"]
        self.assertEqual((L["excess_h_se"], L["excess_h_se_naive"], L["se_method"], L["se_lag"]), (0.85, 0.76, "newey-west", 1))
        self.assertEqual(L["excess_h_mean"], 3.5)
        self.assertNotAlmostEqual(E._nw_se([self.X[i] for i in order], 1), 0.853913, places=3)   # order matters

    def test_fallback_to_naive(self):
        naive3 = float(np.std([1.0, 2.0, 4.0], ddof=1)) / math.sqrt(3)
        se = E._se_read(list(zip(weekly(3), [1.0, 2.0, 4.0])), 21)      # L = ceil(21 / 5) - 1 = 4; n = 3 < 7
        self.assertEqual((se["method"], se["lag"]), ("naive", None))
        self.assertAlmostEqual(se["se"], naive3, places=12)
        self.assertEqual(se["se"], se["naive"])
        self.assertTrue(se["note"].startswith("naive: only 3 matured lists, too few for an overlap correction"), se["note"])
        rows = [row(d, fh(x, h=21)) for d, x in zip(weekly(3), [1.0, 2.0, 4.0])]
        L = E.build_perf_std({}, entry(rows), std(h=21), {})["live"]
        self.assertEqual((L["se_method"], L["se_lag"]), ("naive", None))
        self.assertEqual(L["excess_h_se"], L["excess_h_se_naive"])
        self.assertEqual(L["excess_h_se"], round(naive3, 2))
        se = E._se_read(list(zip(weekly(6), self.X)), 5)                # 5 sessions apart, h = 5: no overlap, L = 0
        self.assertEqual((se["method"], se["lag"]), ("naive", None))
        self.assertIn("do not overlap", se["note"])
        se = E._se_read(list(zip(weekly(6), [2.0] * 6)), 10)            # a flat series: lrv = 0 -> naive (0)
        self.assertEqual((se["method"], se["se"]), ("naive", 0.0))
        self.assertIn("non-positive", se["note"])
        alt = [1.0, -1.0] * 3                                           # NW 0.1667 < naive 0.4472: the larger is kept
        self.assertAlmostEqual(E._nw_se(alt, 1), math.sqrt((1 - 5 / 6) / 6), places=9)
        se = E._se_read(list(zip(weekly(6), alt)), 10)
        self.assertEqual((se["method"], se["lag"]), ("naive", None))
        self.assertAlmostEqual(se["se"], math.sqrt(6 / 5) / math.sqrt(6), places=9)
        self.assertIn("came out below the naive one", se["note"])
        se = E._se_read([("2026-01-05", 1.0)], 10)                       # one list: no s.e. at all
        self.assertEqual((se["se"], se["naive"], se["method"]), (None, None, None))
        self.assertEqual(se["note"], "no s.e.: 1 matured list, at least 2 are needed")

    def test_modal_gap_and_sessions(self):
        self.assertEqual(E._modal_gap(["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-12", "2026-01-13"]), 1)
        self.assertEqual(E._modal_gap(["2026-01-05", "2026-01-12", "2026-01-13", "2026-01-20"]), 7)
        self.assertEqual(E._modal_gap(["2026-01-05", "2026-01-12", "2026-01-15"]), 3)  # 7 vs 3, one each: smallest
        self.assertIsNone(E._modal_gap(["2026-01-05"]))
        self.assertEqual([E._sessions(d) for d in (1, 3, 7, 14, 28)], [1, 2, 5, 10, 20])


@need_engine
class TurnoverTests(unittest.TestCase):
    """List turnover (v3): a neutral metric read from consecutive persisted lists."""

    @staticmethod
    def names(a, b):
        return [f"S{k:02d}" for k in range(a, b)]

    def test_weekly_lists_of_ten_with_known_overlap(self):
        ds = weekly(5)
        lists = [self.names(0, 10), self.names(2, 12), self.names(5, 15), self.names(10, 20), self.names(11, 21)]
        # turnover per pair: 2/10, 3/10, 5/10, 1/10 -> median 0.25 -> 25 %
        rows = [vintage(d, s) for d, s in zip(ds, lists)]
        nxt = (pd.Timestamp(ds[-1]) + pd.Timedelta(days=21)).date().isoformat()
        rows.append(vintage(nxt, self.names(40, 50)))                    # a 21-day gap (> 1.5 x 7): excluded
        last = (pd.Timestamp(nxt) + pd.Timedelta(days=1)).date().isoformat()
        rows.append(vintage(last, self.names(60, 70)))                   # a 1-day gap (< 0.5 x 7): excluded
        t = E._turnover(list(reversed(rows)), "ranker")                   # history order does not matter
        self.assertEqual(t, {"turnover": 25, "turnover_n": 4, "turnover_step": 5, "turnover_reason": None, "turnover_k": None})
        bare = [dict(r, picks=[p["symbol"] for p in r["picks"]]) for r in rows]     # the entry's in-memory form
        self.assertEqual(E._turnover(bare, "ranker"), t)
        L = E.build_perf_std({}, entry(rows), std(cls="classifier"), {})["live"]
        self.assertEqual((L["turnover"], L["turnover_n"], L["turnover_step"], L["turnover_reason"]), (25, 4, 5, None))
        self.assertIn("neutral", E.metric_standard(E.POLICY)["live"]["turnover"])

    def test_reasons(self):
        small = [vintage(d, self.names(i, i + 4)) for i, d in enumerate(weekly(5))]
        self.assertEqual(E._turnover(small, "ranker"),
                         {"turnover": None, "turnover_n": 0, "turnover_step": 5, "turnover_reason": "lists under 5 names",
                          "turnover_k": None})

    def test_whole_universe_score_compares_its_top_20(self):
        """Lists over 100 names are a score of the whole universe: only the top 20 by rank are compared."""
        filler = self.names(500, 630)                                      # 130 names shared by every list
        ds = weekly(5)
        rows = [vintage(d, self.names(i, i + 20) + filler) for i, d in enumerate(ds)]   # top 20 shifts by one a week
        t = E._turnover(rows, "ranker")                                    # 1/20 new each week -> 5 %
        self.assertEqual(t, {"turnover": 5, "turnover_n": 4, "turnover_step": 5, "turnover_reason": None, "turnover_k": 20})
        ranked = []                                                        # dict form, top 20 at the END but ranked 1..20
        for i, d in enumerate(ds):
            ps = [{"symbol": f, "rank": 21 + j} for j, f in enumerate(filler)] + \
                 [{"symbol": s, "rank": k + 1} for k, s in enumerate(self.names(i, i + 20))]
            ranked.append(dict(vintage(d, []), picks=ps))
        self.assertEqual(E._turnover(ranked, "ranker"), t)
        two = [vintage(d, self.names(i, i + 10)) for i, d in enumerate(weekly(3))]
        t = E._turnover(two, "ranker")
        self.assertEqual((t["turnover"], t["turnover_n"], t["turnover_reason"]), (None, 2, "fewer than 3 comparable pairs"))
        self.assertEqual(E._turnover([vintage("2026-01-05", self.names(0, 10))], "ranker")["turnover_reason"], "one vintage")
        self.assertEqual(E._turnover([row("2026-01-05", fh(1.0))], "ranker")["turnover_reason"], "no vintage")
        t = E._turnover([vintage(d, self.names(0, 10)) for d in weekly(5)], "forecaster")
        self.assertEqual((t["turnover"], t["turnover_reason"]), (None, "not computed for a forecaster"))
        same = [vintage(d, self.names(0, 10)) for d in weekly(4)]         # an unchanged list: 0 % turnover
        self.assertEqual(E._turnover(same, "ranker")["turnover"], 0)


@need_engine
class LiftRowTests(unittest.TestCase):
    """lift_k (v3) = precision@k / base rate, derived from the precision_k row's vs for any class whose vocabulary
    has both precision_k and lift_k."""

    def lift(self, *rows, pc="classifier"):
        out = [r for r in E.derived_rows(E.std_rows(mcard(*rows), pc), pc) if r["key"] == "lift_k"]
        return out[0] if out else None

    def test_lift_from_a_numeric_vs(self):
        r = self.lift(mrow("auc", 0.7981), mrow("precision_k", 17.94, unit="%", vs=2.43))       # M-001
        self.assertEqual(list(r), list(E.STD_ROW_KEYS))
        self.assertEqual((r["value"], r["unit"], r["ci"], r["vs"], r["window"], r["measurable"]),
                         (7.4, "×", None, 1, "WF 2016–25", True))
        self.assertEqual(r["source"], "derived: precision@k ÷ base rate (base 2.43% from the precision row)")
        self.assertEqual(self.lift(mrow("precision_k", 87.6, unit="%", vs=62.2))["value"], 1.4)  # M-012
        self.assertEqual(self.lift(mrow("precision_k", 30.0, unit="%", vs=10), pc="ranker")["value"], 3.0)

    def test_lift_from_a_base_string(self):
        r = self.lift(mrow("precision_k", 29.23, unit="%", vs="vol-only 29.49%, base 13.46%"))    # M-020
        self.assertEqual(r["value"], 2.2)
        self.assertIn("base 13.46%", r["source"])
        self.assertEqual(self.lift(mrow("precision_k", 29.23, unit="%", vs="Base rate: 13.46 %"))["value"], 2.2)

    def test_no_lift_without_a_base(self):
        self.assertIsNone(self.lift(mrow("precision_k", 17.94, unit="%")))
        self.assertIsNone(self.lift(mrow("precision_k", 17.94, unit="%", vs="12-1 momentum +0.0071")))
        self.assertIsNone(self.lift(mrow("precision_k", 17.94, unit="%", vs=0)))                  # guard b > 0
        self.assertIsNone(self.lift(mrow("precision_k", None, vs=2.43)))                         # not measurable
        self.assertIsNone(self.lift(mrow("precision_k", 17.94, unit="%", vs=2.43), mrow("lift_k", 7.0, unit="×")))
        c = mcard(mrow("precision_k", 17.94, unit="%", vs=2.43), mrow("auc", 0.8))
        keys = [r["key"] for r in E.build_perf_std(c, entry([]), std(cls="classifier"), {})["declared"]]
        self.assertEqual(keys, ["precision_k", "auc", "gini", "lift_k"])   # derived rows after the declared ones


@need_engine
class VocabularyV3Tests(unittest.TestCase):
    def test_spread_h_is_a_ranker_key_only(self):
        ms = E.metric_standard(E.POLICY)
        self.assertGreaterEqual(int(ms["version"]), 3)
        self.assertEqual((ms["key_labels"]["lift_k"], ms["key_labels"]["spread_h"]), ("Lift@k", "Decile spread"))
        self.assertIn("×", ms["units"])
        rk = ms["classes"]["ranker"]["keys"]
        self.assertEqual(rk.index("spread_h"), rk.index("excess_h") + 1)
        self.assertEqual(rk.index("lift_k"), rk.index("precision_k") + 1)
        ck = ms["classes"]["classifier"]["keys"]
        self.assertEqual(ck.index("lift_k"), ck.index("precision_k") + 1)
        self.assertNotIn("spread_h", ck)
        rows = (mrow("rank_ic", 0.0244), mrow("spread_h", 1.0, unit="pp", vs=0))
        self.assertEqual([r["key"] for r in E.std_rows(mcard(*rows), "ranker")], ["rank_ic", "spread_h"])
        self.assertEqual([r["key"] for r in E.std_rows(mcard(mrow("auc", 0.7), rows[1]), "classifier")], ["auc"])
        vt = ValidatorTests()
        ok = [vt.good_row(), vt.good_row(key="spread_h", value=1.0, unit="pp", ci=None, vs=0),
              vt.good_row(key="lift_k", value=3.0, unit="×", ci=None, vs=1)]
        self.assertEqual(vt.issues(perf_class="ranker", standard=ok), [])
        got = vt.issues(perf_class="classifier", standard=[vt.good_row(key="spread_h", unit="pp")])
        self.assertEqual([i["path"] for i in got], ["/development/performance/standard/0/key"])

    def test_m022_card_declares_the_decile_spread(self):
        card_p = ENGINE.parents[2] / "swing-excess-ranker" / "MODEL_CARD.json"
        wf_p = card_p.parent / "results" / "walkforward_m022_v2.json"
        if not (card_p.exists() and wf_p.exists()):
            self.skipTest("swing-excess-ranker checkout not found")
        card = json.loads(card_p.read_text())
        dec = json.loads(wf_p.read_text())["configs"]["xgb_A"]["pooled"]["screen"]["deciles_pct"]
        rows = E.std_rows(card, "ranker")
        self.assertEqual([r["key"] for r in rows],
                         ["rank_ic", "icir", "excess_h", "spread_h", "hit_h", "precision_k", "n_obs"])
        sp = rows[3]
        self.assertEqual((sp["value"], sp["unit"], sp["vs"], sp["window"]), (round(dec[-1] - dec[0], 2), "pp", 0, rows[0]["window"]))

if __name__ == "__main__":
    unittest.main()
