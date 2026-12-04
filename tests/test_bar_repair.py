"""Locks down: pipeline/bar_repair.py and the guard-trip check in
pipeline/fetch_today_tv.patch_parquet (2026-09-25).

INCIDENT. fetch_today_tv's 25% guard compared each night's bar with the LAST
stored close, so one trip froze the reference: a stock that held a >25% move
or split was skipped every night after. By 2026-09-25, 82 US names were more
than a week stale -- TEAM (+35% on 08-07, TV close 192.61 vs stored 110.17),
MNST and APH (2:1 splits: stored 91.43 / 160.08 vs TV 42.67 / 83.08) -- and
series that drifted back inside the band resumed with holes (MRVI, ANF). The
cached TV map also went silent on listing moves (AMEX:TRT -> NASDAQ:TRT) and
renames (NYSE:EQR now serves NYSE:VMRK).

REAL FUNCTIONS UNDER TEST: bar_repair.overlap, .classify, .missing_rows,
.region_sessions, .find_candidates, .verify_trips, .build_plan, .apply_plan,
and fetch_today_tv.patch_parquet. Network calls (pull/resolve/probe) are
injected fakes; parquet writes go to a temp dir. No network.

Hand computation ------------------------------------------------------------
  Store 100, 101, ..., TV identical     -> ratio 1.000, no bad    -> consistent
  Store 2x TV on every common date       -> ratio 2.000            -> rescaled
  PURR: 9 dates at ratio 1, last 7.045/9.39 = 0.750 -> 1 bad print
        (|0.750/1 - 1| > TOL_PRINT 0.5%), 1 <= MAX_BAD 3 -> consistent; the
        fill replaces that bar with TV's
  8309.T: 9 dates at 4.000, last 3.9193 (2% off) -> rescaled, 1 bad print
  Ratios 1, 1.11, 1, 0.91, 1, 1.05, 1, 0.95, 1, 0.83 -> 5 bad > 3 -> mismatch
  Two common dates                       -> n = 2 < MIN_COMMON 3  -> mismatch
  TEAM-like trip: store ends D9 at 110.17, TV has D9 = 110.17 and D10 = 149.07
    (+35.3%, over the 25% guard) and nothing in between -> real_move, written.
  Same, but TV also has D10 and the bar is D11  -> behind, gap 1, skipped.
  MNST-like trip: store D9 91.43, TV D9 45.715 (x2) -> rescaled, skipped.
"""
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import bar_repair as br                # noqa: E402
import fetch_today_tv as ftv           # noqa: E402

D = pd.bdate_range("2026-07-01", periods=40)


def series(vals, dates=None):
    return pd.Series(vals, index=pd.DatetimeIndex(dates if dates is not None else D[:len(vals)]),
                     dtype=float)


def tv_frame(ticker, closes, dates):
    """Long frame shaped like tv_ws_history.pull_daily's output."""
    c = np.asarray(closes, dtype=float)
    return pd.DataFrame({"symbol": ticker, "date": pd.DatetimeIndex(dates), "open": c,
                         "high": c, "low": c, "close": c, "volume": 1000.0})


def store_frame(sym, closes, dates):
    c = np.asarray(closes, dtype=float)
    return pd.DataFrame({"symbol": sym, "date": pd.DatetimeIndex(dates), "open": c,
                         "high": c, "low": c, "close": c, "volume": 500.0})


def fake_pull(frames):
    """pull(tickers, n_bars=..) returning the given frames for known tickers."""
    def pull(tickers, n_bars=None, concurrency=None, gap=None, **_):
        parts = [frames[t] for t in tickers if t in frames]
        return (pd.concat(parts, ignore_index=True) if parts
                else pd.DataFrame(columns=br.COLS))
    return pull


class Classify(unittest.TestCase):
    def test_identical_is_consistent(self):
        s = series(np.arange(100, 110))
        self.assertEqual(br.classify(s, s.copy())[0], "consistent")

    def test_constant_multiple_is_rescaled(self):
        s = series(np.arange(100, 110))
        kind, ratio, n, bad = br.classify(s, s / 2)
        self.assertEqual((kind, round(ratio, 6), n, bad), ("rescaled", 2.0, 10, []))

    def test_partial_last_bar_is_a_bad_print(self):
        # PURR 2026-08-19: stored 7.045 (a partial print), TV's final 9.39
        s = series([6.8] * 9 + [7.045])
        tv = series([6.8] * 9 + [9.39])
        kind, ratio, n, bad = br.classify(s, tv)
        self.assertEqual((kind, ratio, bad), ("consistent", 1.0, [D[9]]))

    def test_split_with_a_bad_last_print(self):
        # 8309.T: store = 4 x TV through 07-28, the 07-29 bar partial (3.9193)
        tv = series([1700.0] * 10)
        s = tv * 4
        s.iloc[-1] = 1710.5 * 3.9193
        kind, ratio, _, bad = br.classify(s, tv)
        self.assertEqual((kind, ratio, len(bad)), ("rescaled", 4.0, 1))

    def test_varying_ratio_is_mismatch(self):
        s = series([100.0] * 10)
        tv = series([100, 90, 100, 110, 100, 95, 100, 105, 100, 120])   # 5 dates off
        self.assertEqual(br.classify(s, tv)[0], "mismatch")

    def test_too_few_common_dates(self):
        s = series([1.0, 2.0])
        self.assertEqual(br.classify(s, s.copy())[0], "mismatch")

    def test_no_history(self):
        self.assertEqual(br.classify(series([1.0] * 5), None)[0], "no_history")

    def test_upto_uses_dates_before_the_gap(self):
        # store ends D9; TV matches through D9 then jumps (a real move) --
        # the comparison must stop at D9, not see the jump as a mismatch
        s = series(np.arange(100, 110))
        tv = series(list(np.arange(100, 110)) + [200.0], D[:11])
        self.assertEqual(br.classify(s, tv, upto=D[9])[0], "consistent")


class MissingRows(unittest.TestCase):
    def test_fills_only_absent_dates_from_first_bar_on(self):
        store = D[3:10].delete(2)                 # D3..D9 without D5
        tv = pd.DataFrame({"close": np.arange(12.0)}, index=D[:12])
        got = br.missing_rows(store, tv)
        # D0..D2 predate the store (no backward extension); D5, D10, D11 missing
        self.assertEqual(list(got.index), [D[5], D[10], D[11]])


class Candidates(unittest.TestCase):
    def setUp(self):
        rows = []
        for i in range(30):                        # 30 US names, full tape
            rows.append(pd.DataFrame({"symbol": f"S{i:02d}", "date": D[:20]}))
        rows.append(pd.DataFrame({"symbol": "STALE", "date": D[:17]}))        # 3 behind
        rows.append(pd.DataFrame({"symbol": "HOLE", "date": D[:20].delete([12, 13])}))
        rows.append(pd.DataFrame({"symbol": "NEWIPO", "date": D[15:20]}))     # listed D15
        self.bars = pd.concat(rows, ignore_index=True)

    def test_stale_and_holes(self):
        sess = br.region_sessions(self.bars, lambda s: "US")
        self.assertEqual(len(sess["US"]), 20)
        c = br.find_candidates(self.bars, lambda s: "US", sess)
        self.assertEqual(set(c), {"STALE", "HOLE"})
        self.assertEqual(c["STALE"]["behind"], 3)
        self.assertEqual(c["HOLE"]["holes"], [str(D[12].date()), str(D[13].date())])

    def test_small_region_skipped(self):
        sess = br.region_sessions(self.bars, lambda s: "Tiny" if s == "STALE" else "US")
        self.assertNotIn("Tiny", sess)            # under 20 names: no calendar


class VerifyTrips(unittest.TestCase):
    def setUp(self):
        closes = list(np.linspace(100, 110.17, 10))
        self.store = store_frame("TEAM", closes, D[:10])
        self.tv_hist = closes + [149.07]             # D10: +35.3%

    def verify(self, tv_closes, tv_dates, bar_date, bar_close, sym="TEAM", store=None):
        pull = fake_pull({"NASDAQ:" + sym: tv_frame("NASDAQ:" + sym, tv_closes, tv_dates)})
        trips = {sym: {"date": bar_date, "close": bar_close}}
        return br.verify_trips(trips, self.store if store is None else store,
                               {sym: "NASDAQ:" + sym}, pull=pull)[sym]

    def test_real_move_with_no_gap(self):
        r = self.verify(self.tv_hist, D[:11], D[10], 149.07)
        self.assertEqual((r["verdict"], r["gap"]), ("real_move", 0))

    def test_gap_is_behind(self):
        r = self.verify(self.tv_hist + [150.0], D[:12], D[11], 150.0)
        self.assertEqual((r["verdict"], r["gap"]), ("behind", 1))
        self.assertEqual(list(r["rows"].index), [D[10]])

    def test_split_is_rescaled(self):
        store = store_frame("MNST", [91.43] * 10, D[:10])
        r = self.verify([45.715] * 10 + [42.67], D[:11], D[10], 42.67, sym="MNST", store=store)
        self.assertEqual(r["verdict"], "rescaled")
        self.assertAlmostEqual(r["ratio"], 2.0, places=6)

    def test_bar_disagreeing_with_history(self):
        r = self.verify(self.tv_hist, D[:11], D[10], 170.0)     # 14% off TV's D10
        self.assertEqual(r["verdict"], "bar_mismatch")

    def test_final_bar_replaces_same_day_partial(self):
        # a mid-session run stored D9 at 7.0; tonight's final D9 is 9.39 (+34%
        # vs the partial, a guard trip) -- judged against D0..D8, it replaces it
        base = list(np.linspace(6.5, 7.2, 9))
        store = store_frame("PURR", base + [7.0], D[:10])
        r = self.verify(base + [9.39], D[:10], D[9], 9.39, sym="PURR", store=store)
        self.assertEqual((r["verdict"], r["gap"]), ("real_move", 0))

    def test_partial_stored_bar_is_not_built_on(self):
        tv = list(self.tv_hist)
        tv[9] = 140.0                         # TV's final D9; the store kept 110.17
        r = self.verify(tv, D[:11], D[10], 149.07)
        self.assertEqual((r["verdict"], r["bad_prints"]), ("bad_print", [str(D[9].date())]))


class PatchParquetGuard(unittest.TestCase):
    """fetch_today_tv.patch_parquet: a verified trip is written, others held."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "ohlcv.parquet"
        df = pd.concat([store_frame(s, [100.0] * 10, D[:10]) for s in ("CALM", "JUMP", "SPLIT")],
                       ignore_index=True)
        df.to_parquet(self.path, index=False)
        self.bars = {s: {"date": D[10], "open": c, "high": c, "low": c, "close": c,
                         "volume": 1.0}
                     for s, c in (("CALM", 101.0), ("JUMP", 140.0), ("SPLIT", 50.0))}

    def tearDown(self):
        self.tmp.cleanup()

    def test_verified_trip_written_other_held(self):
        verdicts = {"JUMP": {"verdict": "real_move"}, "SPLIT": {"verdict": "rescaled"}}
        n, skipped, _, verified = ftv.patch_parquet(self.path, self.bars,
                                                    verify=lambda t, df: verdicts)
        self.assertEqual(n, 2)
        self.assertEqual(verified, [("JUMP", 40.0)])
        self.assertEqual(skipped, [("SPLIT", -50.0, "rescaled")])
        out = pd.read_parquet(self.path)
        self.assertEqual(sorted(out[out["date"] == D[10]]["symbol"]), ["CALM", "JUMP"])

    def test_failed_verification_keeps_old_behaviour(self):
        def boom(trips, df):
            raise ConnectionError("socket down")
        n, skipped, _, verified = ftv.patch_parquet(self.path, self.bars, verify=boom)
        self.assertEqual((n, verified), (1, []))
        self.assertEqual([v for *_, v in skipped], ["unverified", "unverified"])


class BuildPlan(unittest.TestCase):
    def cands(self, *syms, behind=5):
        return {s: {"region": "US", "last": str(D[9].date()), "behind": behind, "holes": []}
                for s in syms}

    def test_fill_split_move_rename_delist(self):
        base = list(np.arange(100.0, 110.0))
        store = pd.concat([
            store_frame("TEAM", base, D[:10]),
            store_frame("MNST", base, D[:10]),
            store_frame("TRT", base, D[:10]),
            store_frame("EQR", base, D[:10]),
            store_frame("EA", base, D[:10]),
        ], ignore_index=True)
        tv_by_sym = {"TEAM": "NASDAQ:TEAM", "MNST": "NASDAQ:MNST", "TRT": "AMEX:TRT",
                     "EQR": "NYSE:EQR", "EA": "NASDAQ:EA"}
        frames = {
            "NASDAQ:TEAM": tv_frame("NASDAQ:TEAM", base + [140.0, 141.0], D[:12]),
            "NASDAQ:MNST": tv_frame("NASDAQ:MNST", [c / 2 for c in base] + [55.0], D[:11]),
            "NASDAQ:TRT": tv_frame("NASDAQ:TRT", base + [111.0], D[:11]),
            # the websocket follows the rename: EQR's own ticker serves VMRK bars
            "NYSE:EQR": tv_frame("NYSE:EQR", base + [111.0], D[:11]),
            "NYSE:VMRK": tv_frame("NYSE:VMRK", base + [111.0], D[:11]),
        }
        resolve = lambda ts: {"NYSE:EQR": {"pro_name": "NYSE:VMRK", "description": "Vivmark"},
                              "NASDAQ:EA": {"error": "invalid symbol"}}
        probe = lambda syms: {"TRT": "NASDAQ:TRT"} if "TRT" in syms else {}
        counts = pd.Series({"VMRK": 1})
        plan = br.build_plan(self.cands("TEAM", "MNST", "TRT", "EQR", "EA"), store, tv_by_sym,
                             pull=fake_pull(frames), resolve=resolve, probe=probe,
                             scanner_missing={"TRT", "EQR", "EA"}, counts=counts)
        got = {s: (p["action"], p["class"]) for s, p in plan.items()}
        self.assertEqual(got, {
            "TEAM": ("fill", "consistent"),
            "MNST": ("reseed", "rescaled"),
            "TRT": ("remap", "consistent"),
            "EQR": ("none", "renamed"),       # never filled with the successor's bars
            "EA": ("none", "delisted"),
            "VMRK": ("reseed", "successor"),
        })
        self.assertEqual(list(plan["TEAM"]["rows"].index), [D[10], D[11]])
        self.assertEqual(plan["TRT"]["tv"], "NASDAQ:TRT")
        self.assertEqual(len(plan["MNST"]["history"]), 11)
        self.assertEqual(plan["EQR"]["successor"], "VMRK")

    def test_non_us_successor_named_as_the_store_names_it(self):
        # NSE:ICICIPRULI became NSE:ICICILIFE (2026-10); the store calls the new
        # line ICICILIFE.NS, so the bare ticker ICICILIFE never matched it
        base = list(np.arange(100.0, 110.0))
        store = store_frame("ICICIPRULI.NS", base, D[:10])
        tv_by_sym = {"ICICIPRULI.NS": "NSE:ICICIPRULI"}
        frames = {"NSE:ICICIPRULI": tv_frame("NSE:ICICIPRULI", base + [111.0], D[:11]),
                  "NSE:ICICILIFE": tv_frame("NSE:ICICILIFE", base + [111.0], D[:11])}
        resolve = lambda ts: {"NSE:ICICIPRULI": {"pro_name": "NSE:ICICILIFE",
                                                 "description": "ICICI Life"}}
        plan = br.build_plan(self.cands("ICICIPRULI.NS"), store, tv_by_sym,
                             pull=fake_pull(frames), resolve=resolve, probe=lambda s: {},
                             scanner_missing={"ICICIPRULI.NS"},
                             counts=pd.Series({"ICICILIFE.NS": 2}),
                             sym_by_tv={"NSE:ICICILIFE": "ICICILIFE.NS"})
        self.assertEqual(plan["ICICIPRULI.NS"]["successor"], "ICICILIFE.NS")
        self.assertEqual(plan["ICICILIFE.NS"]["action"], "reseed")
        self.assertNotIn("ICICILIFE", plan)

    def test_fill_replaces_bad_prints(self):
        base = list(np.arange(100.0, 110.0))
        store = store_frame("PURR", base[:9] + [7.0], D[:10])        # partial last bar
        tv = tv_frame("NASDAQ:PURR", base + [111.0, 112.0], D[:12])
        plan = br.build_plan(self.cands("PURR", behind=2), store, {"PURR": "NASDAQ:PURR"},
                             pull=fake_pull({"NASDAQ:PURR": tv}), resolve=lambda t: {},
                             probe=lambda s: {})
        p = plan["PURR"]
        self.assertEqual((p["action"], p["n_fix"]), ("fill", 1))
        self.assertEqual(list(p["rows"].index), [D[9], D[10], D[11]])
        self.assertEqual(p["rows"].loc[D[9], "close"], 109.0)

    def test_shallow_tv_history_keeps_older_store_rows_rescaled(self):
        base = list(np.arange(100.0, 120.0))
        store = store_frame("APH", base, D[:20])
        tv = tv_frame("NYSE:APH", [c / 2 for c in base[5:]] + [60.0], D[5:21])  # starts D5
        plan = br.build_plan(self.cands("APH"), store, {"APH": "NYSE:APH"},
                             pull=fake_pull({"NYSE:APH": tv}), resolve=lambda t: {},
                             probe=lambda s: {})
        h = plan["APH"]["history"]
        self.assertEqual(len(h), 21)                     # D0..D4 kept + 16 from TV
        self.assertAlmostEqual(h.loc[D[0], "close"], 50.0)   # 100 / 2
        self.assertAlmostEqual(h.loc[D[0], "volume"], 1000.0)  # 500 x 2


class ApplyPlan(unittest.TestCase):
    def test_fill_and_reseed_atomically_with_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            path = tmp / "ohlcv.parquet"
            store = pd.concat([store_frame("TEAM", [100.0] * 5, D[:5]),
                               store_frame("MNST", [90.0] * 5, D[:5]),
                               store_frame("KEEP", [10.0] * 5, D[:5])], ignore_index=True)
            store.to_parquet(path, index=False)
            fill = pd.DataFrame({"open": 140.0, "high": 140.0, "low": 140.0, "close": 140.0,
                                 "volume": 1.0}, index=pd.DatetimeIndex([D[5]], name="date"))
            hist = pd.DataFrame({"open": 45.0, "high": 45.0, "low": 45.0, "close": 45.0,
                                 "volume": 2.0}, index=pd.DatetimeIndex(D[:6], name="date"))
            plan = {"TEAM": {"action": "fill", "class": "consistent", "rows": fill},
                    "MNST": {"action": "reseed", "class": "rescaled", "ratio": 2.0,
                             "last": str(D[4].date()), "history": hist}}
            with mock.patch.object(br, "SPLITS_PATH", tmp / "split_events.json"):
                rep = br.apply_plan(plan, path, br._fingerprint(path))
                ev = json.loads((tmp / "split_events.json").read_text())
            out = pd.read_parquet(path)
            self.assertEqual(rep["written"], 7)
            self.assertEqual(len(out), 5 + 6 + 6)          # KEEP 5, MNST 6, TEAM 5+1
            self.assertEqual(out[out.symbol == "MNST"]["close"].unique().tolist(), [45.0])
            self.assertEqual(ev["MNST"][0]["factor"], 2.0)
            self.assertTrue(Path(rep["snapshot"]).exists())
            self.assertEqual(len(pd.read_parquet(rep["snapshot"])), 15)   # untouched copy
            self.assertEqual([p.name for p in tmp.glob("*.tmp-*")], [])

    def test_refuses_when_store_changed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ohlcv.parquet"
            store_frame("A", [1.0] * 3, D[:3]).to_parquet(path, index=False)
            fp = br._fingerprint(path)
            store_frame("A", [1.0] * 4, D[:4]).to_parquet(path, index=False)
            os.utime(path, (fp["mtime"] + 5, fp["mtime"] + 5))
            with self.assertRaises(RuntimeError):
                br.apply_plan({}, path, fp)

    def test_prune_keeps_newest_two_dated_backups(self):
        # 2026-12-04: 8 un-pruned store backups had grown to 5.3 GB.
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            store = tmp / "ohlcv.parquet"
            store.write_bytes(b"x")
            names = ["ohlcv.parquet.bak_2026-10-30_prebarrepair",       # oldest -> deleted
                     "ohlcv.parquet.bak_2026-11-11_prebarrepair",       # same day, earlier -> deleted
                     "ohlcv.parquet.bak_2026-11-11_preconcordbio",      # same day, later -> kept
                     "ohlcv.parquet.bak_2026-12-01_prebarrepair",       # newest -> kept
                     "ohlcv.parquet.bak_unreadable",                    # not date-stamped -> stays
                     "tv_symbol_map.json.bak_2026-01-01_prebarrepair"]  # another file -> stays
            for i, n in enumerate(names):
                (tmp / n).write_bytes(b"x")
                os.utime(tmp / n, (1_000_000 + i, 1_000_000 + i))
            gone = br.prune_snapshots(store, keep=2)
            self.assertEqual(sorted(p.name for p in gone), names[:2])
            self.assertEqual(sorted(p.name for p in tmp.iterdir()),
                             sorted(["ohlcv.parquet"] + names[2:]))

    def test_apply_prunes_old_snapshots_after_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            path = tmp / "ohlcv.parquet"
            store_frame("A", [1.0] * 3, D[:3]).to_parquet(path, index=False)
            for i, d in enumerate(["2026-10-30", "2026-11-11", "2026-11-22"]):
                old = tmp / f"ohlcv.parquet.bak_{d}_prebarrepair"
                old.write_bytes(b"x")
                os.utime(old, (1_000_000 + i, 1_000_000 + i))
            fill = pd.DataFrame({"open": 2.0, "high": 2.0, "low": 2.0, "close": 2.0,
                                 "volume": 1.0}, index=pd.DatetimeIndex([D[3]], name="date"))
            plan = {"A": {"action": "fill", "class": "consistent", "rows": fill}}
            with mock.patch.object(br, "SPLITS_PATH", tmp / "split_events.json"):
                rep = br.apply_plan(plan, path, br._fingerprint(path))
            left = sorted(p.name for p in tmp.glob("ohlcv.parquet.bak_*"))
            self.assertEqual(len(left), 2)                  # today's clone + newest old one
            self.assertIn(Path(rep["snapshot"]).name, left)
            self.assertIn("ohlcv.parquet.bak_2026-11-22_prebarrepair", left)
            self.assertEqual(sorted(rep["pruned"]), ["ohlcv.parquet.bak_2026-10-30_prebarrepair",
                                                     "ohlcv.parquet.bak_2026-11-11_prebarrepair"])
            self.assertEqual(len(pd.read_parquet(path)), 4)


if __name__ == "__main__":
    unittest.main()
