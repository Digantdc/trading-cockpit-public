"""Session-true daily bars (2026-09-30): pipeline/session_clock.py and the
multi-bar upsert in pipeline/fetch_today_tv.patch_parquet.

INCIDENT. The close run's ~09:00 SGT fetch stored Tokyo/Seoul/Sydney part-days
(10-15% volume) as daily bars and never saw the day before's final bar, and the
UTC-date stamp put every ASX bar a day early (bars dated Sunday 2026-09-27).
Scanner epochs below are the real ones read on 2026-09-30.
"""
import datetime as dt
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import fetch_today_tv as ftv  # noqa: E402
import session_clock as sc    # noqa: E402

UTC = dt.timezone.utc
BHP_OPEN = 1790722800     # ASX:BHP current bar, 2026-09-29 23:00 UTC
MUFG_OPEN = 1790726400    # TSE:8306 current bar, 2026-09-30 00:00 UTC
AAPL_OPEN = 1790688600    # NASDAQ:AAPL, 2026-09-29 13:30 UTC


def utc(*a):
    return dt.datetime(*a, tzinfo=UTC)


class SessionDate(unittest.TestCase):
    def test_asx_bar_is_dated_in_sydney(self):
        self.assertEqual(dt.datetime.fromtimestamp(BHP_OPEN, UTC).date(), dt.date(2026, 9, 29))
        self.assertEqual(sc.session_date(BHP_OPEN, "Australia/Sydney"), dt.date(2026, 9, 30))

    def test_other_markets_unchanged(self):
        self.assertEqual(sc.session_date(MUFG_OPEN, "Asia/Tokyo"), dt.date(2026, 9, 30))
        self.assertEqual(sc.session_date(AAPL_OPEN, "America/New_York"), dt.date(2026, 9, 29))

    def test_missing_zone_falls_back_by_suffix(self):
        self.assertEqual(sc.zone_name(None, "BHP.AX"), "Australia/Sydney")
        self.assertEqual(sc.zone_name("Not/AZone", "7203.T"), "Asia/Tokyo")
        self.assertEqual(sc.zone_name("", "AAPL"), "America/New_York")

    def test_feed_delay(self):
        self.assertEqual(sc.feed_delay_s("streaming"), 0)
        self.assertEqual(sc.feed_delay_s("delayed_streaming_1200"), 1200)
        self.assertEqual(sc.feed_delay_s(None), sc.DEFAULT_DELAY_S)


class BarIsFinal(unittest.TestCase):
    D = dt.date(2026, 9, 30)
    MODE = "delayed_streaming_1200"

    def final(self, now, sess="out_of_session", tz="Asia/Tokyo", day=None):
        return sc.bar_is_final(day or self.D, tz, sess, self.MODE, now=now)

    def test_close_run_at_0901_sgt_holds_tokyo(self):       # the 2026-09-30 fetch
        self.assertFalse(self.final(utc(2026, 9, 30, 1, 1), sess="market"))

    def test_lunch_break_is_not_a_close(self):              # 12:00 JST, between sessions
        self.assertFalse(self.final(utc(2026, 9, 30, 3, 0)))

    def test_bell_rung_but_delayed_feed_not_settled(self):  # 15:45 JST < 15:30+20+15
        self.assertFalse(self.final(utc(2026, 9, 30, 6, 45)))

    def test_settled_after_close_delay_and_cushion(self):   # 16:05 JST
        self.assertTrue(self.final(utc(2026, 9, 30, 7, 5)))

    def test_yesterday_is_final_even_mid_session(self):
        self.assertTrue(self.final(utc(2026, 9, 30, 1, 1), sess="market",
                                   day=dt.date(2026, 9, 29)))

    def test_us_close_at_0615_sgt(self):                    # 18:15 EDT, post-market
        self.assertTrue(sc.bar_is_final(dt.date(2026, 9, 29), "America/New_York",
                                        "post_market", "delayed_streaming_900",
                                        now=utc(2026, 9, 29, 22, 15)))

    def test_market_flag_wins_after_table_close(self):      # e.g. Korea's CSAT late close
        self.assertFalse(self.final(utc(2026, 9, 30, 7, 5), sess="market", tz="Asia/Seoul"))

    def test_future_dated_bar_is_not_final(self):
        self.assertFalse(self.final(utc(2026, 9, 30, 9, 0), day=dt.date(2026, 10, 1)))


def scanner_row(**bars):
    """A scanner row: bars given as k=(epoch, close, volume) for k in b0/b1/b2."""
    d = {"timezone": "Australia/Sydney", "current_session": "market",
         "update_mode": "delayed_streaming_1200"}
    for key, (t, c, v) in bars.items():
        sfx = "" if key == "b0" else f"[{key[1]}]"
        d.update({"time" + sfx: t, "close" + sfx: c, "open" + sfx: c, "high" + sfx: c,
                  "low" + sfx: c, "volume" + sfx: v})
    return d


class FetchBars(unittest.TestCase):
    def test_live_session_held_and_earlier_sessions_dated_locally(self):
        day = 86400
        row = scanner_row(b0=(BHP_OPEN, 61.0, 6e5), b1=(BHP_OPEN - day, 60.6, 5.7e6),
                          b2=(BHP_OPEN - 2 * day, 59.8, 7e6))
        orig = ftv.tv_source.scan
        ftv.tv_source.scan = lambda tickers, columns: {"ASX:BHP": row}
        ftv.time.sleep = lambda s: None
        try:
            bars, _, live = ftv.fetch_bars({"BHP.AX": "ASX:BHP"}, now=utc(2026, 9, 30, 1, 1))
        finally:
            ftv.tv_source.scan = orig
        self.assertEqual(live, {"BHP.AX": "2026-09-30"})
        self.assertEqual([str(b["date"].date()) for b in bars["BHP.AX"]],
                         ["2026-09-28", "2026-09-29"])
        self.assertEqual(bars["BHP.AX"][-1]["volume"], 5.7e6)


D = pd.bdate_range("2026-09-01", periods=12)


def store(sym, closes, dates, vol=1e6):
    return pd.DataFrame({"symbol": sym, "date": dates, "open": closes, "high": closes,
                         "low": closes, "close": closes, "volume": vol})


def bar(day, close, vol=1e6):
    return {"date": day, "open": close, "high": close, "low": close, "close": close,
            "volume": vol}


class PatchChain(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "ohlcv.parquet"

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, *frames):
        pd.concat(frames, ignore_index=True).to_parquet(self.path, index=False)

    def test_reread_replaces_partial_and_fills_missed_session(self):
        # D[9] missed by a late run, D[10] stored as a 14% part-day
        part = store("MUFG", [100.0], D[10:11], vol=1.4e5)
        self.write(store("MUFG", [100.0] * 9, D[:9]), part)
        n, skipped, _, _ = ftv.patch_parquet(self.path, {"MUFG": [bar(D[9], 101.0),
                                                                  bar(D[10], 102.0)]})
        out = pd.read_parquet(self.path).set_index("date")
        self.assertEqual((n, skipped), (2, []))
        self.assertEqual(out.loc[D[9], "close"], 101.0)
        self.assertEqual(out.loc[D[10], "volume"], 1e6)
        self.assertEqual(len(out), 11)

    def test_reference_is_the_close_before_each_bar(self):
        # a re-read D[9] must not be judged against a +30% D[10] already stored
        self.write(store("JUMP", [100.0] * 10, D[:10]), store("JUMP", [130.0], D[10:11]))
        n, skipped, drifts, _ = ftv.patch_parquet(self.path, {"JUMP": [bar(D[9], 100.5),
                                                                       bar(D[10], 130.0)]})
        self.assertEqual(skipped, [])
        self.assertEqual(n, 2)
        self.assertEqual(drifts, [])       # neither bar is new

    def test_trip_holds_the_rest_of_the_chain(self):
        self.write(store("SPLIT", [100.0] * 10, D[:10]))
        n, skipped, _, _ = ftv.patch_parquet(
            self.path, {"SPLIT": [bar(D[10], 50.0), bar(D[11], 51.0)]},
            verify=lambda t, df: {"SPLIT": {"verdict": "rescaled"}})
        self.assertEqual((n, skipped), (0, [("SPLIT", -50.0, "rescaled")]))

    def test_verified_trip_lets_the_chain_through(self):
        self.write(store("GAP", [100.0] * 10, D[:10]))
        n, skipped, _, verified = ftv.patch_parquet(
            self.path, {"GAP": [bar(D[10], 140.0), bar(D[11], 141.0)]},
            verify=lambda t, df: {"GAP": {"verdict": "real_move"}})
        self.assertEqual((n, skipped, verified), (2, [], [("GAP", 40.0)]))


class ResyncDiff(unittest.TestCase):
    """resync_recent_bars.diff_store: the plan core, no network."""

    def setUp(self):
        import resync_recent_bars as rs
        self.rs = rs
        self.days = pd.bdate_range("2026-09-01", periods=10)
        closes = [100.0 + i for i in range(10)]
        self.tv = pd.concat([store(s, closes, self.days) for s in ("OK", "PART", "HOLE", "SHIFT",
                                                                   "SPLIT", "NEW")],
                            ignore_index=True)
        self.closes = closes

    def plan(self, st, first=None, shifted=()):
        first = first or {s: pd.Timestamp("2026-01-01") for s in st["symbol"].unique()}
        rows, skipped, self.kept = self.rs.diff_store(st, self.tv, "2026-09-01",
                                                      pd.Series(first), shifted)
        return rows, skipped

    def test_weekday_store_only_row_kept_unless_market_shifted(self):
        thin = store("OK", self.closes, self.days)
        thin = thin[thin["date"] != self.days[3]]                 # store misses d3
        self.tv = self.tv[~((self.tv["symbol"] == "OK") & (self.tv["date"] == self.days[5]))]
        rows, _ = self.plan(thin)                                 # TV has no d5 (no trades)
        self.assertEqual(rows["action"].tolist(), ["insert"])     # d3 filled, d5 kept
        self.assertEqual(self.kept, {"OK": 1})
        rows, _ = self.plan(thin, shifted={"OK"})
        self.assertEqual(sorted(rows["action"]), ["delete", "insert"])

    def test_actions(self):
        c, d = self.closes, self.days
        part = store("PART", c, d)
        part.loc[5, "volume"] = 1.4e5                           # a 14% part-day
        hole = store("HOLE", c[:4] + c[5:], d[:4].append(d[5:]))   # a missed session
        shift = store("SHIFT", c[1:], d[:-1])                    # every bar a day early
        sunday = store("SHIFT", [c[3]], [pd.Timestamp("2026-09-06")])
        rows, skipped = self.plan(pd.concat([store("OK", c, d), part, hole, shift, sunday],
                                            ignore_index=True))
        self.assertEqual(skipped, {})
        got = rows.groupby(["symbol", "action"]).size().to_dict()
        self.assertEqual(got, {("PART", "replace"): 1, ("HOLE", "insert"): 1,
                               ("SHIFT", "replace"): 9, ("SHIFT", "insert"): 1,
                               ("SHIFT", "delete"): 1})
        self.assertEqual(rows[rows["action"] == "delete"]["date"].iloc[0],
                         pd.Timestamp("2026-09-06"))

    def test_split_is_left_to_bar_repair(self):
        rows, skipped = self.plan(store("SPLIT", [2 * x for x in self.closes], self.days))
        self.assertTrue(rows.empty)
        self.assertTrue(skipped["SPLIT"].startswith("scale_off"))

    def test_never_inserts_before_the_first_bar(self):
        st = store("NEW", self.closes[6:], self.days[6:])
        rows, _ = self.plan(st, first={"NEW": self.days[6]})
        self.assertTrue(rows.empty)


class DropLive(unittest.TestCase):
    def test_drops_the_unfinished_session_only(self):
        h = pd.DataFrame({"symbol": ["TSE:8306"] * 3 + ["NYSE:X"],
                          "date": pd.to_datetime(["2026-09-28", "2026-09-29", "2026-09-30",
                                                  "2026-09-30"]),
                          "close": [1.0, 2.0, 3.0, 4.0]})
        out, n = sc.drop_live(h, {"TSE:8306": dt.date(2026, 9, 30)})
        self.assertEqual(n, 1)
        self.assertEqual(out["close"].tolist(), [1.0, 2.0, 4.0])


if __name__ == "__main__":
    unittest.main()
