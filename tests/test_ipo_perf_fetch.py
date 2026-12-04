"""pipeline/ipo_px_fetch.py — the IPO bar store (no network: a fake puller stands in for the websocket).

REAL FUNCTIONS UNDER TEST: encode_series / decode_series (day gaps, 6 significant figures, both closes), cut_from
(an older company on a recycled symbol is dropped), merge_tail (append, revise the last bar, a split since the
stored pull forces a full pull, no overlap forces a full pull), wanted_symbols / plan (full vs tail jobs, retry
ages, --only, --max, priority order), apply_result (ok / no_tv / empty / tail merge / resplit), run() (checkpoint
written every CHECKPOINT_EVERY results and at the end; an interrupted run resumes where it stopped; benchmarks
stored with a fallback symbol), scheduled_running / ancestors (the yield probe skips this process's own parent),
take_lock (a live holder blocks a second run).
"""
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_px_fetch as px  # noqa: E402


def _bars(days, raw, factor=1.0, opens=None):
    """{"none": {d: (o, c)}, "splits": {d: (o, c)}} with adjusted = raw × factor."""
    opens = opens or raw
    return {"none": {d: (o, c) for d, o, c in zip(days, opens, raw)},
            "splits": {d: (o * factor, c * factor) for d, o, c in zip(days, opens, raw)}}


DAYS = ["2024-03-01", "2024-03-04", "2024-03-05", "2024-03-06", "2024-03-07"]


class Store(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.old = (px.PX_DIR, px.HIST_JSON)
        px.set_px_dir(self.tmp, Path(self.tmp) / "hist.json")

    def tearDown(self):
        px.PX_DIR, px.HIST_JSON = self.old
        shutil.rmtree(self.tmp, ignore_errors=True)


class TestEncoding(unittest.TestCase):
    def test_round_trip_keeps_dates_both_closes_and_first_open(self):
        bars = {"2024-03-01": (10.0, 11.123456789, 1.1123456789), "2024-03-04": (None, 12.0, 1.2),
                "2024-03-08": (None, 13.0, 1.3)}
        rec = px.encode_series(bars, "NASDAQ:X", {"tz": "America/New_York"})
        self.assertEqual(rec["d0"], "2024-03-01")
        self.assertEqual(rec["dd"], [3, 4])
        self.assertEqual(rec["c"][0], 11.1235)                     # 6 significant figures
        d, c, a, o1 = px.decode_series(rec)
        self.assertEqual(d, ["2024-03-01", "2024-03-04", "2024-03-08"])
        self.assertEqual(c, [11.1235, 12.0, 13.0])
        self.assertEqual(a, [1.11235, 1.2, 1.3])
        self.assertEqual(o1, 10.0)

    def test_bench_record_without_adjusted_closes_decodes_raw_twice(self):
        rec = px.encode_series({"2024-03-01": (1.0, 100.0), "2024-03-04": (None, 101.0)}, "SP:SPX")
        self.assertNotIn("a", rec)
        d, c, a, _ = px.decode_series(rec)
        self.assertEqual(c, a)

    def test_empty_series(self):
        rec = px.encode_series({}, "X:Y")
        self.assertEqual(px.decode_series(rec), ([], [], [], None))

    def test_cut_from_drops_pre_listing_bars_and_a_recycled_symbols_older_company(self):
        bars = {"2019-05-01": (1, 1, 1), "2024-02-28": (55, 55, 55), "2024-03-01": (3, 3, 3)}   # 2-28: placeholder
        self.assertEqual(sorted(px.cut_from(bars, "2024-03-01")), ["2024-03-01"])


class TestMergeTail(unittest.TestCase):
    STORED = {"2024-03-01": (10, 20.0, 2.0), "2024-03-04": (None, 21.0, 2.1)}

    def test_append_and_revise_the_last_bar(self):
        tail = {"2024-03-04": (None, 21.5, 2.15), "2024-03-05": (None, 22.0, 2.2)}
        merged, why = px.merge_tail(self.STORED, tail)
        self.assertEqual(why, "ok")
        self.assertEqual(merged["2024-03-04"][1], 21.5)
        self.assertEqual(merged["2024-03-05"][2], 2.2)
        self.assertEqual(merged["2024-03-01"][0], 10)               # first open kept

    def test_a_split_since_the_stored_pull_forces_a_full_pull(self):
        tail = {"2024-03-04": (None, 21.0, 1.05), "2024-03-05": (None, 22.0, 1.1)}   # ratio 0.1 -> 0.05
        merged, why = px.merge_tail(self.STORED, tail)
        self.assertIsNone(merged)
        self.assertIn("split", why)

    def test_no_overlap_forces_a_full_pull(self):
        merged, why = px.merge_tail(self.STORED, {"2024-04-01": (None, 30.0, 3.0)})
        self.assertIsNone(merged)
        self.assertEqual(why, "no overlap")


class TestPlan(unittest.TestCase):
    ROWS = [{"id": "us:A", "tv_symbol": "NASDAQ:A", "list_date": "2024-01-10", "cc": "US", "trading": True},
            {"id": "in:B", "tv_symbol": "NSE:B", "list_date": "2025-06-01", "cc": "IN", "trading": True},
            {"id": "us:C", "tv_symbol": "NASDAQ:C", "list_date": "2023-01-01", "cc": "US", "trading": False},
            {"id": "us:D", "tv_symbol": None, "list_date": "2023-01-01", "cc": "US"}]

    def test_wanted_skips_untraded_and_symbol_less_rows_and_honours_only(self):
        self.assertEqual(sorted(px.wanted_symbols(self.ROWS)), ["NASDAQ:A", "NSE:B"])
        self.assertEqual(sorted(px.wanted_symbols(self.ROWS, only=["in"])), ["NSE:B"])

    def test_full_jobs_newest_listing_first(self):
        jobs = px.plan(px.wanted_symbols(self.ROWS), {"symbols": {}}, today="2026-10-20")
        self.assertEqual([j["sym"] for j in jobs], ["NSE:B", "NASDAQ:A"])
        self.assertTrue(all(j["kind"] == "full" for j in jobs))
        self.assertGreater(jobs[1]["n_bars"], jobs[0]["n_bars"])

    def test_recent_mode_tails_ok_symbols_and_retries_errors(self):
        idx = {"symbols": {"NASDAQ:A": {"st": "ok", "from": "2024-01-10", "last": "2026-10-10",
                                        "at": "2026-10-10T07:00:00+08:00"},
                           "NSE:B": {"st": "error", "from": "2025-06-01", "at": "2026-10-19T07:00:00+08:00"}}}
        jobs = px.plan(px.wanted_symbols(self.ROWS), idx, mode="recent", recent=5, today="2026-10-20")
        kinds = {j["sym"]: j["kind"] for j in jobs}
        self.assertEqual(kinds, {"NSE:B": "full", "NASDAQ:A": "tail"})
        tail = next(j for j in jobs if j["kind"] == "tail")
        self.assertEqual(tail["n_bars"], 7 + px.TAIL_PAD)            # 7 weekdays since the stored last bar

    def test_no_tv_is_retried_only_after_retry_days(self):
        w = px.wanted_symbols(self.ROWS[:1])
        fresh = {"symbols": {"NASDAQ:A": {"st": "no_tv", "from": "2024-01-10", "at": "2026-10-15T00:00:00"}}}
        stale = {"symbols": {"NASDAQ:A": {"st": "no_tv", "from": "2024-01-10", "at": "2026-09-01T00:00:00"}}}
        self.assertEqual(px.plan(w, fresh, today="2026-10-20"), [])
        self.assertEqual(len(px.plan(w, stale, today="2026-10-20")), 1)

    def test_a_moved_listing_date_is_pulled_again(self):
        w = px.wanted_symbols(self.ROWS[:1])
        idx = {"symbols": {"NASDAQ:A": {"st": "ok", "from": "2021-05-01", "at": "2026-10-19T00:00:00"}}}
        self.assertEqual(len(px.plan(w, idx, today="2026-10-20")), 1)

    def test_a_split_sized_scanner_jump_is_pulled_in_full(self):
        rows = [dict(self.ROWS[0], last=5.0, last_asof="2026-10-19")]
        idx = {"symbols": {"NASDAQ:A": {"st": "ok", "from": "2024-01-10", "last": "2026-10-10", "lc": 50.0,
                                        "at": "2026-10-10T07:00:00+08:00"}}}
        jobs = px.plan(px.wanted_symbols(rows), idx, mode="recent", recent=5, today="2026-10-20")
        self.assertEqual(jobs[0]["kind"], "full")
        rows[0]["last"] = 55.0                                         # a normal move: tail
        jobs = px.plan(px.wanted_symbols(rows), idx, mode="recent", recent=5, today="2026-10-20")
        self.assertEqual(jobs[0]["kind"], "tail")

    def test_a_series_stored_with_pre_listing_bars_is_pulled_again(self):
        w = px.wanted_symbols(self.ROWS[:1])
        idx = {"symbols": {"NASDAQ:A": {"st": "ok", "from": "2024-01-10", "first": "2024-01-05",
                                        "at": "2026-10-19T00:00:00"}}}
        self.assertEqual(px.plan(w, idx, today="2026-10-20")[0]["kind"], "full")
        idx["symbols"]["NASDAQ:A"]["first"] = "2024-01-10"
        self.assertEqual(px.plan(w, idx, today="2026-10-20"), [])

    def test_max_limits_jobs(self):
        self.assertEqual(len(px.plan(px.wanted_symbols(self.ROWS), {"symbols": {}}, max_n=1, today="2026-10-20")), 1)


class TestApplyAndRun(Store):
    def _rows(self, n=5):
        return [{"id": f"us:S{i}", "tv_symbol": f"NASDAQ:S{i}", "list_date": "2024-03-01", "cc": "US",
                 "trading": True} for i in range(n)]

    def test_apply_ok_writes_the_series_and_index_entry(self):
        idx = {"symbols": {}}
        job = {"sym": "NASDAQ:S0", "kind": "full", "from": "2024-03-01", "cc": "US"}
        st = px.apply_result(job, dict(st="ok", tz="America/New_York", ccy="USD",
                                       bars=_bars(DAYS, [10, 11, 12, 13, 14], 0.5)), idx)
        self.assertEqual(st, "ok")
        e = idx["symbols"]["NASDAQ:S0"]
        self.assertEqual((e["first"], e["last"], e["n"]), ("2024-03-01", "2024-03-07", 5))
        d, c, a, o1 = px.decode_series(px.read_series("NASDAQ:S0"))
        self.assertEqual(c[0], 10.0)
        self.assertEqual(a[0], 5.0)

    def test_apply_errors_count_tries(self):
        idx = {"symbols": {}}
        job = {"sym": "X:Y", "kind": "full", "from": "2024-03-01", "cc": "US"}
        px.apply_result(job, {"st": "no_tv", "err": "resolve error"}, idx)
        px.apply_result(job, {"st": "no_tv", "err": "resolve error"}, idx)
        self.assertEqual(idx["symbols"]["X:Y"]["tries"], 2)
        self.assertEqual(idx["symbols"]["X:Y"]["st"], "no_tv")

    def test_tail_merges_and_a_split_marks_resplit(self):
        idx = {"symbols": {}}
        full = {"sym": "NASDAQ:S0", "kind": "full", "from": "2024-03-01", "cc": "US"}
        px.apply_result(full, dict(st="ok", tz="America/New_York", bars=_bars(DAYS[:3], [10, 11, 12], 1.0)), idx)
        tail = dict(full, kind="tail")
        st = px.apply_result(tail, dict(st="ok", bars=_bars(DAYS[2:], [12, 13, 14], 1.0)), idx)
        self.assertEqual(st, "ok")
        self.assertEqual(idx["symbols"]["NASDAQ:S0"]["n"], 5)
        st = px.apply_result(tail, dict(st="ok", bars=_bars(DAYS[3:], [13, 14], 0.5)), idx)   # 2:1 split since
        self.assertEqual(st, "resplit")
        self.assertEqual(idx["symbols"]["NASDAQ:S0"]["st"], "resplit")

    def test_a_tail_socket_error_keeps_the_stored_series(self):
        idx = {"symbols": {}}
        full = {"sym": "NASDAQ:S0", "kind": "full", "from": "2024-03-01", "cc": "US"}
        px.apply_result(full, dict(st="ok", bars=_bars(DAYS, [10, 11, 12, 13, 14])), idx)
        px.apply_result(dict(full, kind="tail"), {"st": "error", "err": "timeout"}, idx)
        self.assertEqual(idx["symbols"]["NASDAQ:S0"]["st"], "ok")

    def _fake_pull(self, fail_after=None, calls=None):
        def pull(jobs, sockets, on_result, deadline, adjs_of):
            for i, j in enumerate(jobs):
                if calls is not None:
                    calls.append(j["sym"])
                if fail_after is not None and i >= fail_after:
                    raise KeyboardInterrupt("killed")
                if j.get("kind") == "bench":
                    if j["sym"] == "NSE:CNX500":
                        on_result(j, {"st": "no_tv", "err": "resolve error"})
                    else:
                        on_result(j, dict(st="ok", bars={"splits": {d: (100.0, 100.0 + k)
                                                                    for k, d in enumerate(DAYS)}}))
                    continue
                on_result(j, dict(st="ok", tz="America/New_York", bars=_bars(DAYS, [10, 11, 12, 13, 14])))
        return pull

    def test_run_checkpoints_and_resumes_after_an_interruption(self):
        rows = self._rows(5)
        old = px.CHECKPOINT_EVERY
        px.CHECKPOINT_EVERY = 2
        try:
            with self.assertRaises(KeyboardInterrupt):
                px.run(rows, pull=self._fake_pull(fail_after=3), bench=False, log=lambda m: None,
                       today="2026-10-20")
            saved = px.load_index()["symbols"]
            self.assertEqual(len(saved), 2)                          # checkpoint after the 2nd result
            calls = []
            info = px.run(rows, pull=self._fake_pull(calls=calls), bench=False, log=lambda m: None,
                          today="2026-10-20")
        finally:
            px.CHECKPOINT_EVERY = old
        self.assertEqual(info["jobs"], 3)                            # only the symbols not saved yet
        self.assertEqual(len(calls), 3)
        self.assertEqual(len(px.load_index()["symbols"]), 5)

    def test_bench_falls_back_to_the_next_symbol(self):
        info = px.run([], pull=self._fake_pull(), bench=True, log=lambda m: None, today="2026-10-20")
        self.assertEqual(info["bench_IN"], "ok")
        b = px.load_index()["bench"]["IN"]
        self.assertEqual(b["symbol"], "NSE:NIFTY")
        self.assertIn("NSE:NIFTY", b["label"])
        self.assertEqual(px.load_index()["bench"]["US"]["symbol"], "SP:SPX")
        self.assertIsNotNone(px.read_bench("US"))

    def test_lock_blocks_a_second_live_holder(self):
        ok, _ = px.take_lock()
        self.assertTrue(ok)
        px.release_lock()
        Path(px.lock_path()).write_text('{"pid": 1, "started": "x"}')   # pid 1 is always alive
        ok, why = px.take_lock()
        self.assertFalse(ok)
        self.assertIn("pid 1", why)


class TestYieldProbe(unittest.TestCase):
    def test_ancestors_walk_the_ppid_chain(self):
        ps = "  10 1\n  20 10\n  30 20\n  40 1\n"
        self.assertEqual(px.ancestors(30, ps), {30, 20, 10, 1})

    def test_own_parent_is_not_a_reason_to_pause(self):
        pg = "20 /bin/bash ./run_close_refresh.sh\n55 /bin/bash ./run_gap.sh\n"
        self.assertEqual(px.scheduled_running(pg, anc={30, 20, 10, 1}), ["55 /bin/bash ./run_gap.sh"])
        self.assertEqual(px.scheduled_running("", anc={1}), [])

    def test_other_ws_jobs_from_ps_text(self):
        ps = f"{os.getpid()} python3 pipeline/ipo_px_fetch.py\n77 python3 pipeline/tv_ws_history.py --x\n"
        self.assertEqual(len(px.other_ws_jobs(ps)), 1)


if __name__ == "__main__":
    unittest.main()
