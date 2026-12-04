"""Locks down pipeline/build_moves.py (Competitor Analysis > Moves, quant layer; brief state/briefs/mv-data.md).

Pins: the 3-stage attribution identity (total = market + sector + industry + own, exactly, also on the rounded
figures), beta recovery and clipping, the sector/industry fallbacks; z and pct on a synthetic series; the base-rate
bucket edges; the lead rule; the leave-one-out composite matching engine_attribution._build_excl; the anchored
valuation maths; --check on a good and a bad dossier (and that unknown extra keys such as sources[].checked pass);
NaN-free JSON; the shard function matching fetch_financials. No network, no repo data needed.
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

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))
import build_moves as bm  # noqa: E402


def _walk(n, sigma, seed):
    rng = np.random.default_rng(seed)
    return rng.normal(0, sigma, n)


def _good_dossier(sym="NVDA"):
    src = [{"id": f"s{i}", "title": f"t{i}", "pub": "Reuters", "date": "2026-11-18",
            "url": f"https://www.reuters.com/a{i}", "tier": "tier1", "checked": "fetched"} for i in range(1, 6)]
    return {
        "sym": sym, "name": "Nvidia", "as_of": "2026-11-19",
        "window": {"label": "1M", "from": "2026-10-20", "to": "2026-11-18", "move_pct": -30.3},
        "direction": "down", "headline": "Fell on AI-capex financing worries.",
        "summary": ["a", "b", "c"],
        "verdict": {"reaction": "overreaction", "reaction_why": "x", "thesis": "intact", "stance": "attractive",
                    "conviction": "medium", "horizon": "6-12 months", "why": ["a", "b", "c"],
                    "trigger": "t", "kill": "k"},
        "drivers": [{"id": f"d{i}", "type": "sector", "level": "sector", "title": "t", "detail": "d",
                     "date": "2026-11-05", "share": s, "impact": "neg", "new_info": False,
                     "durability": "cyclical", "src": ["s1"]} for i, s in ((1, 50), (2, 30), (3, 20))],
        "timeline": [{"d": f"2026-11-0{i}", "event": "e", "kind": "macro", "rx": None, "src": ["s2"]}
                     for i in range(1, 6)],
        "concerns": [{"id": f"c{i}", "concern": "c", "detail": "d", "bull_view": "b", "evidence": "e",
                      "validity": "partly_valid", "priced_in": "partly", "sev": "m", "watch": "w",
                      "by": "2027-Q1", "src": ["s3"]} for i in range(1, 4)],
        "bull": [{"point": "p", "evidence": "e", "src": ["s4"]} for _ in range(3)],
        "bear": [{"point": "p", "evidence": "e", "src": ["s5"]} for _ in range(3)],
        "fundamentals_vs_price": {"price_chg": -30.3, "est_chg": "no material change", "est_chg_pct": -1.0,
                                  "guide_chg": "raised", "read": "r"},
        "flows": {"text": "t", "insider": "none found",
                  "analyst_actions": [{"d": "2026-11-18", "firm": "X", "action": "reiterate", "note": "n",
                                       "src": ["s1"]}]},
        "readacross": [{"sym": "AMD", "name": "AMD", "link": "peer", "effect": "e"}],
        "pm_questions": [{"q": "q", "a": "a", "src": ["s1"]} for _ in range(5)],
        "catalysts": [{"d": "2027-02-24", "event": "e", "why": "w"}, {"d": "2027-Q1", "event": "e", "why": "w"}],
        "sources": src,
    }


class TestAttribution(unittest.TestCase):
    def _series(self, bm_, bs_, bi_, n=400, seed=1):
        rm = _walk(n, 0.01, seed)
        xs = _walk(n, 0.006, seed + 1)
        xi = _walk(n, 0.008, seed + 2)
        eps = _walk(n, 0.004, seed + 3)
        rsec = rm + xs
        rind = rsec + xi
        rs = bm_ * rm + bs_ * xs + bi_ * xi + eps
        lv = lambda r: np.cumprod(np.r_[1.0, 1 + r])          # noqa: E731
        return lv(rs) * 50, lv(rm), lv(rsec), lv(rind)

    def test_identity_and_beta_recovery(self):
        c, lm, ls, li = self._series(1.5, 0.8, 0.5)
        betas, out = bm.attribute(c, lm, ls, li, True, True)
        self.assertAlmostEqual(betas[0], 1.5, delta=0.1)
        self.assertAlmostEqual(betas[1], 0.8, delta=0.15)
        self.assertAlmostEqual(betas[2], 0.5, delta=0.15)
        for w, x in out.items():
            self.assertAlmostEqual(x["tot"], x["mkt"] + x["sec"] + x["ind"] + x["own"], places=12)
            self.assertAlmostEqual(x["tot"], c[-1] / c[-1 - w] - 1, places=12)
            rec = bm.attr_record(x, betas, ("US market", "US Tech", "US Semis"))
            self.assertEqual(round(rec["mkt"] + rec["sec"] + rec["ind"] + rec["own"], 2), rec["tot"])
            self.assertIn(rec["lead"].split(":")[0], ("mkt", "sec", "ind", "own", "mixed"))

    def test_no_sector_no_industry(self):
        c, lm, ls, li = self._series(1.0, 0.8, 0.5)
        betas, out = bm.attribute(c, lm, lm, lm, False, False)
        self.assertIsNone(betas[1])
        self.assertIsNone(betas[2])
        rec = bm.attr_record(out[21], betas, ("US market", "US Tech", "US Semis"))
        self.assertEqual(rec["sec"], 0.0)
        self.assertEqual(rec["ind"], 0.0)
        self.assertIsNone(rec["se"])
        self.assertIsNone(rec["ie"])
        self.assertEqual(round(rec["mkt"] + rec["own"], 2), rec["tot"])

    def test_beta_clipped(self):
        c, lm, ls, li = self._series(9.0, 0.0, 0.0)
        betas, _ = bm.attribute(c, lm, ls, li, True, True)
        self.assertEqual(betas[0], bm.BETA_HI)

    def test_short_history_returns_none(self):
        c, lm, ls, li = self._series(1.0, 0.5, 0.5, n=150)
        self.assertIsNone(bm.attribute(c, lm, ls, li, True, True))

    def test_loo_matches_engine_attribution(self):
        import pandas as pd
        from engine_attribution import _build_excl
        rng = np.random.default_rng(7)
        R = rng.normal(0, 0.02, (60, 9))
        R[rng.random(R.shape) < 0.1] = np.nan
        w = rng.uniform(1, 100, 9)
        ours = bm.loo_cw(R, w)
        ref = _build_excl(pd.DataFrame(R), pd.Series(w)).to_numpy()
        ok = np.isfinite(ours) & np.isfinite(ref)
        self.assertGreater(ok.sum(), 400)
        np.testing.assert_allclose(ours[ok], ref[ok], rtol=1e-9, atol=1e-12)

    def test_loo_ew_needs_five_others(self):
        R = np.array([[0.01, 0.02, 0.03, 0.04, 0.05, 0.06], [0.01, np.nan, np.nan, 0.04, 0.05, 0.06]])
        ex = bm.loo_ew(R)
        self.assertAlmostEqual(ex[0, 0], np.mean([0.02, 0.03, 0.04, 0.05, 0.06]))
        self.assertTrue(np.isnan(ex[1, 0]))          # only 3 others traded that day


class TestSizeAndOdds(unittest.TestCase):
    def test_z_and_pct(self):
        pre = np.tile([0.01, -0.01], 400)            # sigma ~1%/day, 21-day moves ~0
        win = np.full(21, -0.01)
        r = np.r_[pre, win]
        c = 100 * np.cumprod(np.r_[1.0, 1 + r])
        rs = c[1:] / c[:-1] - 1
        s = bm.sigma_before(rs, 21)
        self.assertAlmostEqual(s, 0.01, delta=0.0002)
        tot = c[-1] / c[-22] - 1
        self.assertAlmostEqual(tot, 0.99 ** 21 - 1, places=12)
        z = tot / (s * math.sqrt(21))
        self.assertAlmostEqual(z, -4.15, delta=0.05)
        self.assertEqual(bm.pct_rank(c, 21, tot), 100.0)
        self.assertIsNone(bm.pct_rank(c[-300:], 21, tot))   # < 2 years of history -> null

    def test_bucket_edges(self):
        cases = {-45: 0, -30: 0, -29.99: 1, -20: 1, -19.99: 2, -10: 2, -9.99: 3, 0: 3, 9.99: 3, 10: 4,
                 19.99: 4, 20: 5, 29.99: 5, 30: 6, 80: 6}
        for x, b in cases.items():
            self.assertEqual(bm.bucket_of(x), b, x)
        self.assertIsNone(bm.bucket_of(None))
        self.assertIsNone(bm.bucket_of(float("nan")))

    def test_lead(self):
        self.assertEqual(bm.lead_of({"mkt": -1, "sec": -1, "ind": 0, "own": -5}), "own")
        self.assertEqual(bm.lead_of({"mkt": -3, "sec": 1, "ind": 0, "own": -3}), "mixed:mkt+own")
        self.assertIsNone(bm.lead_of({"mkt": 0, "sec": 0, "ind": 0, "own": 0}))

    def test_refine_est_snaps_to_volume_spike(self):
        dts = np.arange(np.datetime64("2026-08-01"), np.datetime64("2026-12-01"))
        v = np.full(len(dts), 1e6)
        spike = int(np.nonzero(dts == np.datetime64("2026-11-05"))[0][0])
        v[spike] = 5e6
        ev = np.array([np.datetime64("2026-09-30") + bm.REPORT_LAG], dtype="datetime64[D]")
        out, conf = bm.refine_est(ev, dts, v)
        self.assertEqual(str(out[0]), "2026-11-05")
        self.assertTrue(conf[0])
        v[spike] = 1e6
        out, conf = bm.refine_est(ev, dts, v)
        self.assertEqual(str(out[0]), "2026-11-14")
        self.assertFalse(conf[0])


class TestValuation(unittest.TestCase):
    def test_anchored_multiples(self):
        dts = np.arange(np.datetime64("2026-07-01"), np.datetime64("2026-11-19"))
        c = np.linspace(200, 150, len(dts))
        px_of = lambda D: float(c[int(np.searchsorted(dts, D, side="right")) - 1])   # noqa: E731
        fin = {"ends": [np.datetime64("2026-10-31"), np.datetime64("2026-07-31"), np.datetime64("2026-04-30"),
                        np.datetime64("2026-01-31"), np.datetime64("2025-10-31"), np.datetime64("2025-07-31"),
                        np.datetime64("2025-04-30"), np.datetime64("2025-01-31")],
               "eps": [3, 2, 2, 2, 1, 1, 1, 1], "rev": [40, 30, 30, 30, 20, 20, 20, 20],
               "ebitda": [10] * 8, "fcf": [5] * 8, "debt": [0] * 8, "cur": "USD", "lc": "USD"}
        kd = [np.datetime64("2026-11-17"), np.datetime64("2026-08-26"), np.datetime64("2026-05-20"),
              np.datetime64("2026-02-25"), np.datetime64("2025-11-19"), np.datetime64("2025-08-27"),
              np.datetime64("2025-05-28"), np.datetime64("2025-02-26")]
        F = {"pe": 16.0, "fwd_pe": 10.0, "ps": 10.0, "ev_s": 9.0, "fcf_yield": 4.0}
        now, m1 = dts[-1], np.datetime64("2026-10-20")
        res = bm.val_block(F, {}, None, fin, kd, {}, px_of, now, m1, None, now, None, None)
        self.assertAlmostEqual(res["now"]["pe"], 16.0, places=2)
        # pe_m1 = pe_f x (px_m1 / px_f) x (EPS_f / EPS_m1): TTM 9 now vs 7 before the 11-17 report
        exp = 16.0 * px_of(m1) / px_of(now) * 9.0 / 7.0
        self.assertAlmostEqual(res["m1"]["pe"], round(exp, 2), places=2)
        self.assertAlmostEqual(res["m1"]["fpe"], round(10.0 * px_of(m1) / px_of(now), 2), places=2)
        self.assertEqual(res["basis"]["fpe"], "today's forward EPS")
        self.assertAlmostEqual(res["chg"]["pe"], round((res["now"]["pe"] / res["m1"]["pe"] - 1) * 100, 1),
                               places=1)
        # fcf yield and req_g change in percentage points
        self.assertAlmostEqual(res["chg"]["fcf_y"], round(res["now"]["fcf_y"] - res["m1"]["fcf_y"], 2), places=2)
        # no TradingView cap on file -> no market cap row
        self.assertIsNone(res["now"]["mc"])

    def test_market_cap_moves_with_price(self):
        dts = np.arange(np.datetime64("2026-07-01"), np.datetime64("2026-11-19"))
        c = np.linspace(200, 150, len(dts))
        px_of = lambda D: float(c[int(np.searchsorted(dts, D, side="right")) - 1])   # noqa: E731
        now, m1, m3 = dts[-1], np.datetime64("2026-10-20"), np.datetime64("2026-08-20")
        fund_d = np.datetime64("2026-11-10")                 # cap struck on an earlier close than today's
        res = bm.val_block({"mcap": 46e9}, {}, None, None, [], {}, px_of, now, m1, m3, fund_d, None, None)
        for k, D in (("now", now), ("m1", m1), ("m3", m3)):
            self.assertAlmostEqual(res[k]["mc"], float(f"{46e9 * px_of(D) / px_of(fund_d):.4g}"), delta=1)
        self.assertAlmostEqual(res["chg"]["mc"], round((res["now"]["mc"] / res["m1"]["mc"] - 1) * 100, 1),
                               places=1)


class TestResearchCheck(unittest.TestCase):
    def test_good_dossier_passes_with_extra_keys(self):
        errs, warns = bm.validate_dossier(_good_dossier(), {"NVDA"})
        self.assertEqual(errs, [], errs)

    def test_bad_dossier_errors(self):
        d = _good_dossier()
        d["verdict"]["reaction"] = "panic"
        d["drivers"][0]["src"] = ["s99"]
        d["sources"][0]["url"] = "https://x.com/someone/status/1"
        d["verdict"]["thesis"] = "broken"           # attractive + broken thesis breaks verdict discipline
        d["timeline"][0]["d"] = "Nov 5"
        errs, _ = bm.validate_dossier(d, {"NVDA"})
        text = "\n".join(errs)
        for needle in ("verdict.reaction", "unknown source 's99'", "social media", "verdict discipline",
                       "timeline[0].d"):
            self.assertIn(needle, text)

    def test_unknown_symbol(self):
        errs, _ = bm.validate_dossier(_good_dossier("ZZZZ"), {"NVDA"})
        self.assertTrue(any("not on the tape" in e for e in errs))

    def test_check_cli_exit_codes(self):
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            (out / "M01.json").write_text(json.dumps([_good_dossier()]))
            uni = {"NVDA": {"name": "Nvidia", "region": "US"}}
            with mock.patch.object(bm, "MV_OUT", out), mock.patch.object(bm, "load_universe", lambda: uni):
                self.assertEqual(bm.main(["--check"]), 0)
                best, _, nerr, _ = bm.load_research({"NVDA"}, verbose=False)
                self.assertEqual(set(best), {"NVDA"})
                bad = _good_dossier()
                bad["direction"] = "sideways"
                (out / "M02.json").write_text(json.dumps([bad]))
                self.assertEqual(bm.main(["--check"]), 1)
                (out / "M03.json").write_text("{not json")
                self.assertEqual(bm.main(["--check"]), 1)

    def test_backdrop(self):
        b = {"as_of": "2026-11-19", "window": {"from": "2026-08-20", "to": "2026-11-18"}, "headline": "h",
             "regime": "risk_off", "summary": ["a"],
             "themes": [{"id": "t1", "title": "t", "detail": "d", "dir": "neg", "affects": ["LITE"], "src": ["s1"]}],
             "timeline": [{"d": "2026-11-05", "event": "e", "kind": "macro", "mkt_rx": None, "src": ["s1"]}],
             "sub_sectors": [{"name": "n", "why": "w", "names": ["LITE"], "dir": "neg", "src": ["s1"]}],
             "debates": [{"q": "q", "bull": "b", "bear": "b", "watch": "w"}],
             "sources": [{"id": "s1", "title": "t", "pub": "Reuters", "date": "2026-11-18",
                          "url": "https://www.reuters.com/x", "tier": "tier1", "checked": "search_summary"}]}
        errs, _ = bm.validate_backdrop(b)
        self.assertEqual(errs, [])
        b["regime"] = "meltdown"
        b["themes"][0]["src"] = ["s7"]
        errs, _ = bm.validate_backdrop(b)
        self.assertEqual(len(errs), 2, errs)


class TestJsonAndShards(unittest.TestCase):
    def test_nan_free_json(self):
        obj = {"a": float("nan"), "b": np.float64("inf"), "c": [np.float32(1.5), np.int64(3), None],
               "d": {"e": np.nan, "f": 2.0, "g": np.bool_(True)}, "h": np.datetime64("2026-11-18")}
        txt = bm.dumps(obj)
        back = json.loads(txt)
        self.assertNotIn("NaN", txt)
        self.assertNotIn("Infinity", txt)
        self.assertIsNone(back["a"])
        self.assertIsNone(back["b"])
        self.assertEqual(back["c"], [1.5, 3, None])
        self.assertEqual(back["d"], {"e": None, "f": 2, "g": True})
        self.assertEqual(back["h"], "2026-11-18")

    def test_shard_matches_fetch_financials(self):
        try:
            from fetch_financials import shard_of as ff_shard
        except Exception as e:                                   # noqa: BLE001
            self.skipTest(f"fetch_financials not importable here: {e}")
        for s in ("NVDA", "LITE", "7203.T", "0700.HK", "SHEL.L", "000660.KS", "BRK.B"):
            self.assertEqual(bm.shard_of(s), ff_shard(s))

    def test_auto_line(self):
        rec = {"ret": {"1m": -33.0}, "z": {"1m": -2.8}, "pct": {"1m": 96}, "_since": "2021",
               "attr": {"1m": {"tot": -33.0, "mkt": -4.5, "sec": -4.0, "ind": 0.0, "own": -24.5}},
               "earn": {"in": {"1m": False}}}
        line = bm.auto_line(rec)
        self.assertTrue(line.startswith("Fell 33% in a month"), line)
        self.assertIn("1/4", line)
        self.assertIn("2.8σ", line)
        self.assertIn("96%", line)
        self.assertIn("since 2021", line)
        rec["attr"]["1m"] = {"tot": -10.0, "mkt": -15.0, "sec": 0.0, "ind": 0.0, "own": 5.0}
        rec["ret"]["1m"] = -10.0
        self.assertIn("held up better", bm.auto_line(rec))


class TestLanePlan(unittest.TestCase):
    """--due --max-lanes: lanes of <= LANE_SIZE, overflow waits, a stale backdrop takes one slot, grounding files."""

    def _plan(self, n_rows, max_lanes, backdrop):
        rows = [{"sym": f"S{i}", "reason": "no dossier", "own1m": -40 + i, "r1m": -40 + i} for i in range(n_rows)]
        shards = {bm.shard_of(r["sym"]): {} for r in rows}
        for r in rows:
            shards[bm.shard_of(r["sym"])][r["sym"]] = {"sym": r["sym"], "ret": {"1m": r["r1m"]}, "chart": {"px": [1]}}
        idx = {"as_of": "2026-11-18", "spy": {"1m": -5.0}, "groups": [], "board": {"cols": [], "rows": []}}
        with tempfile.TemporaryDirectory() as td, mock.patch.object(bm, "DUE_DIR", Path(td) / "due"), \
                mock.patch.object(bm, "MV_OUT", Path(td) / "out"):
            out = bm.plan_lanes(rows, {"S0": {"sym": "S0"}}, backdrop, idx, shards, bm.d64("2026-11-18"), max_lanes)
            files = sorted(p.name for p in (Path(td) / "due").glob("*.in.json"))
            first = json.loads((Path(td) / "due" / f"{out['lanes'][0]['id']}.in.json").read_text()) if out["lanes"] else {}
        return out, files, first

    def test_split_and_overflow(self):
        out, files, first = self._plan(14, 3, {"as_of": "2026-11-17"})
        self.assertIsNone(out["backdrop"])
        self.assertEqual([len(x["syms"]) for x in out["lanes"]], [4, 4, 4])
        self.assertEqual(len(out["waiting"]), 2)
        self.assertEqual(len(files), 3)
        self.assertNotIn("chart", first["companies"]["S0"]["quant"])      # charts stay out of the grounding file
        self.assertEqual(first["companies"]["S0"]["prev"], {"sym": "S0"})  # refreshes see the old dossier
        self.assertIn(out["lanes"][0]["id"], out["lanes"][0]["prompt"])

    def test_us_first(self):
        rows = [{"sym": f"S{i}", "mkt": "China" if i < 3 else "US", "reason": "no dossier", "own1m": -40 + i,
                 "r1m": -40 + i} for i in range(7)]
        shards = {}
        for r in rows:
            shards.setdefault(bm.shard_of(r["sym"]), {})[r["sym"]] = {"sym": r["sym"]}
        idx = {"as_of": "2026-11-18", "groups": [], "board": {"cols": [], "rows": []}}
        with tempfile.TemporaryDirectory() as td, mock.patch.object(bm, "DUE_DIR", Path(td) / "due"), \
                mock.patch.object(bm, "MV_OUT", Path(td) / "out"):
            out = bm.plan_lanes(rows, {}, {"as_of": "2026-11-18"}, idx, shards, bm.d64("2026-11-18"), 1)
        self.assertEqual(out["lanes"][0]["syms"], ["S3", "S4", "S5", "S6"])     # all US, biggest move first
        self.assertEqual(out["waiting"], ["S0", "S1", "S2"])
        for r in rows:                                                          # focus names beat big caps,
            r["tier"] = 0 if r["sym"] in ("S0", "S6") else 1                    # US first within each tier
        with tempfile.TemporaryDirectory() as td, mock.patch.object(bm, "DUE_DIR", Path(td) / "due"), \
                mock.patch.object(bm, "MV_OUT", Path(td) / "out"):
            out = bm.plan_lanes(rows, {}, {"as_of": "2026-11-18"}, idx, shards, bm.d64("2026-11-18"), 1)
        self.assertEqual(out["lanes"][0]["syms"], ["S6", "S0", "S3", "S4"])

    def test_inflight_plans_are_skipped(self):
        rows = [{"sym": f"S{i}", "mkt": "US", "reason": "no dossier", "own1m": -40 + i, "r1m": -40 + i} for i in range(6)]
        shards = {}
        for r in rows:
            shards.setdefault(bm.shard_of(r["sym"]), {})[r["sym"]] = {"sym": r["sym"]}
        idx = {"as_of": "2026-11-18", "groups": [], "board": {"cols": [], "rows": []}}
        with tempfile.TemporaryDirectory() as td, mock.patch.object(bm, "DUE_DIR", Path(td) / "due"), \
                mock.patch.object(bm, "MV_OUT", Path(td) / "out"):
            (Path(td) / "due").mkdir()
            (Path(td) / "due" / "M20990101-1.in.json").write_text(json.dumps({"companies": {"S0": {}, "S1": {}}}))
            out = bm.plan_lanes(rows, {}, {"as_of": "2026-11-18"}, idx, shards, bm.d64("2026-11-18"), 1)
            self.assertTrue((Path(td) / "due" / "M20990101-1.in.json").exists())   # a running lane's plan survives
        self.assertEqual(out["lanes"][0]["syms"], ["S2", "S3", "S4", "S5"])
        self.assertEqual(out["inflight"], ["S0", "S1"])

    def test_large_caps(self):
        idx = {"board": {"cols": ["sym", "mkt", "mcap_usd"],
                         "rows": [["A", "US", 11e9], ["B", "US", 9e9], ["C", "Japan", 30e9], ["D", "Japan", 20e9]]}}
        self.assertEqual(bm.large_caps(idx), {"A", "C"})

    def test_stale_backdrop_takes_a_slot(self):
        out, files, _ = self._plan(5, 2, {"as_of": "2026-10-20"})
        self.assertIsNotNone(out["backdrop"])
        self.assertEqual(len(out["lanes"]), 1)
        self.assertIn("backdrop.new.json", out["backdrop"]["prompt"])
        out1, _, _ = self._plan(5, 1, {"as_of": "2026-10-20"})            # one lane: companies first
        self.assertIsNone(out1["backdrop"])


if __name__ == "__main__":
    unittest.main()
