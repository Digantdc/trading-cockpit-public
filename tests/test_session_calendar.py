"""Locks down: pipeline/qa_session_calendar.py (QA check C24) and
pipeline/build_session_calendar.py, its TradingView reference calendar (2026-09-30).

INCIDENT. data/ohlcv.parquet held 1,028 Sunday-dated ASX rows (UTC dating) and
whole-market holes -- Asia-wide 09-10/09-21/09-23, Japan and Korea 09-29 -- for
weeks, and no gate fired: coverage_check / C15 and C18 derive each region's
session calendar from the store, so a session missing for a whole market is
not a session there. Replayed on the pre-fix store (as of the 09-30 09:00 SGT
fetch) C24 reads Japan/Korea 09-29 RED and the 1,028 Sunday rows AMBER.

REAL FUNCTIONS UNDER TEST: qa_session_calendar.assess / c24_session_calendar
(temp parquet, universe.csv, calendar and fetch report) and
build_session_calendar.pick_refs / sessions_from_bars / live_cut / merge /
build (fake feed). No network.

Hand computation ------------------------------------------------------------
  Japan: 30 names on the 40 weekdays 08-03..09-25; both references trade all
  40; fetch at 09-28 09:00 SGT, so every one is due; the last 30 are judged.
  All 30 names missing 09-25 (the newest due session) -> 0/30 < 15 -> RED.
  Missing 09-01 (12th of the 30 judged, not in the last 3) -> AMBER.
  14 of 30 on 09-01 -> hole (14 < 0.5 x 30); 15 of 30 -> not a hole.
  Neither reference trades 09-14 and no name has a bar -> holiday, no row.
  Fetch at 09-25 14:00 JST: 09-25 closes 15:30 (+20m delay +15m) -> not due,
  so its missing bars are no hole yet.
  Reference B lacks 09-24 but trades 09-25 (so its span covers 09-24): a hole
  on 09-24 is recent but unconfirmed -> AMBER, "only TSE:A".
  30 old names + 40 listed on 09-21: on 09-14 of = 30 (have 30) -> no hole;
  a whole-universe denominator would read 30/70 < 0.5.
  Australia: 25 names with bars dated Sunday 09-20 -> AMBER "25 weekend rows";
  Once a reference trades Sunday 09-20 (a special session, like NSE's budget
  Sunday) the same 25 rows pass.
  BHP's current bar opens 2026-09-29 23:00 UTC = 09:00 AEST 09-30 -> "2026-09-30".
"""
import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import build_session_calendar as bsc   # noqa: E402
import qa_session_calendar as qc       # noqa: E402

D = pd.bdate_range("2026-08-03", periods=40)            # 08-03 .. 09-25, weekdays
SGT = dt.timezone(dt.timedelta(hours=8))
AFTER = dt.datetime(2026, 9, 28, 9, 0, tzinfo=SGT)       # fetch after every D session
BHP_OPEN = 1790722800                                   # ASX:BHP, 2026-09-29 23:00 UTC


def day(s):
    return pd.Timestamp(s)


def tape(names, dates, region_of, region, drop=None, keep=None, extra=()):
    """Long symbol/date frame: every name on every date, except `drop` dates
    ({date: n kept names, None = all dropped}); `extra` rows appended."""
    rows = []
    for d in dates:
        k = len(names) if d not in (drop or {}) else (drop[d] or 0)
        rows += [(s, d) for s in names[:k]]
    for s in names:
        region_of[s] = region
    rows += list(extra)
    return pd.DataFrame(rows, columns=["symbol", "date"])


def ref(tv, sessions, tz="Asia/Tokyo"):
    return {"symbol": tv, "tv": tv, "tz": tz, "pulled_at": "2026-09-28T09:05:00+08:00",
            "sessions": [d.date().isoformat() for d in sessions]}


def calendar(regions, at="2026-09-28T09:05:00+08:00"):
    return {"generated_at": at, "regions": {r: {"names": 30, "refs": refs}
                                            for r, refs in regions.items()}}


JP = [f"J{i:02d}.T" for i in range(30)]
AU = [f"A{i:02d}.AX" for i in range(25)]


class AssessTest(unittest.TestCase):
    def run_jp(self, drop=None, refs=None, horizon=AFTER, names=JP, extra=()):
        reg = {}
        bars = tape(names, D, reg, "Japan", drop=drop, extra=extra)
        cal = calendar({"Japan": refs or [ref("TSE:A", D), ref("TSE:B", D)]})
        return qc.assess(bars, reg, cal, horizon)["Japan"]

    def test_recent_whole_market_hole_is_confirmed(self):
        r = self.run_jp(drop={D[-1]: None})
        self.assertEqual(len(r["due"]), 30)
        (h,) = r["holes"]
        self.assertEqual((h[0], h[1], h[2]), (D[-1], 0, 30))
        self.assertTrue(h[4] and h[5])                  # recent, both refs traded

    def test_older_hole_is_not_recent(self):
        (h,) = self.run_jp(drop={day("2026-09-01"): None})["holes"]
        self.assertFalse(h[4])

    def test_half_threshold(self):
        self.assertEqual(len(self.run_jp(drop={day("2026-09-01"): 14})["holes"]), 1)
        self.assertEqual(self.run_jp(drop={day("2026-09-01"): 15})["holes"], [])

    def test_holiday_is_not_a_hole(self):
        hol = day("2026-09-14")
        sess = [d for d in D if d != hol]
        r = self.run_jp(drop={hol: None}, refs=[ref("TSE:A", sess), ref("TSE:B", sess)])
        self.assertEqual(r["holes"], [])
        self.assertNotIn(hol, r["due"])

    def test_session_after_the_last_fetch_is_not_due(self):
        before_close = dt.datetime(2026, 9, 25, 14, 0, tzinfo=dt.timezone(dt.timedelta(hours=9)))
        r = self.run_jp(drop={D[-1]: None}, horizon=before_close)
        self.assertEqual(r["holes"], [])
        self.assertEqual(r["due"][-1], D[-2])

    def test_refs_disagree_is_unconfirmed(self):
        gap = D[-2]
        r = self.run_jp(drop={gap: None},
                        refs=[ref("TSE:A", D), ref("TSE:B", [d for d in D if d != gap])])
        (h,) = r["holes"]
        self.assertTrue(h[4])
        self.assertFalse(h[5])
        self.assertEqual(h[3], ["TSE:A"])

    def test_new_listings_do_not_dilute_older_sessions(self):
        new = [f"N{i:02d}.T" for i in range(40)]
        r = self.run_jp(names=JP + new,
                        drop={d: 30 for d in D if d < day("2026-09-21")})
        self.assertEqual(r["holes"], [])


class C24Test(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def run_c24(self, bars, reg, cal, fetched=AFTER):
        p = self.dir
        bars.assign(date=pd.to_datetime(bars["date"])).to_parquet(p / "ohlcv.parquet")
        pd.DataFrame({"symbol": list(reg), "region": list(reg.values())}).to_csv(
            p / "universe.csv", index=False)
        if cal is not None:
            (p / "cal.json").write_text(json.dumps(cal))
        (p / "fetch.json").write_text(json.dumps({"generated_at": fetched.isoformat()}))
        rep = qc._Report()
        qc.c24_session_calendar(rep, ohlcv_path=p / "ohlcv.parquet",
                                universe_path=p / "universe.csv", calendar_path=p / "cal.json",
                                fetch_report_path=p / "fetch.json", today="2026-09-30")
        return rep.checks

    def jp_au(self, jp_drop=None, au_extra=()):
        reg = {}
        bars = pd.concat([tape(JP, D, reg, "Japan", drop=jp_drop),
                          tape(AU, D, reg, "Australia", extra=au_extra)])
        cal = calendar({"Japan": [ref("TSE:A", D), ref("TSE:B", D)],
                        "Australia": [ref("ASX:A", D, "Australia/Sydney"),
                                      ref("ASX:B", D, "Australia/Sydney")]})
        return bars, reg, cal

    def test_recent_hole_red_older_amber_and_clean_summary(self):
        rows = self.run_c24(*self.jp_au(jp_drop={D[-1]: None}))
        (jp,) = [c for c in rows if c["market"] == "Japan"]
        self.assertEqual((jp["severity"], jp["measured"]), ("RED", "1 hole(s)"))
        self.assertIn("2026-09-25 Fri (0/30, recent)", jp["verdict"])
        ok = [c for c in rows if c["severity"] == "OK"]
        self.assertEqual(ok[0]["measured"], 1)            # Australia clean
        rows = self.run_c24(*self.jp_au(jp_drop={day("2026-09-01"): None}))
        self.assertEqual([c["severity"] for c in rows if c["market"] == "Japan"], ["AMBER"])

    def test_sunday_rows_amber_unless_a_reference_traded(self):
        sun = day("2026-09-20")
        bars, reg, cal = self.jp_au(au_extra=[(s, sun) for s in AU])
        (au,) = [c for c in self.run_c24(bars, reg, cal) if c["market"] == "Australia"]
        self.assertEqual((au["severity"], au["market"], au["measured"]),
                         ("AMBER", "Australia", "25 weekend rows"))
        self.assertIn("2026-09-20 Sun (25)", au["verdict"])
        cal["regions"]["Australia"]["refs"][0]["sessions"].append("2026-09-20")
        self.assertEqual([c for c in self.run_c24(bars, reg, cal) if c["market"]], [])

    def test_missing_calendar_still_judges_weekends(self):
        bars, reg, _ = self.jp_au(au_extra=[(s, day("2026-09-20")) for s in AU])
        rows = self.run_c24(bars, reg, None)
        self.assertEqual({(c["dataset"], c["measured"]) for c in rows},
                         {("session_calendar.json", "missing"), ("ohlcv.parquet", "25 weekend rows")})
        self.assertTrue(all(c["severity"] == "AMBER" for c in rows))

    def test_region_without_reference_and_stale_calendar(self):
        bars, reg, cal = self.jp_au()
        del cal["regions"]["Australia"]
        rows = self.run_c24(bars, reg, cal, fetched=AFTER + dt.timedelta(days=2))
        self.assertEqual(sorted(c["measured"] for c in rows if c["severity"] == "AMBER"),
                         ["1 region(s)", "48h behind"])
        self.assertIn("Australia", next(c["verdict"] for c in rows
                                        if c["measured"] == "1 region(s)"))


class BuilderTest(unittest.TestCase):
    NOW = dt.datetime(2026, 9, 30, 1, 0, tzinfo=dt.UTC)      # 11:00 AEST: ASX trading

    def test_sessions_dated_in_exchange_timezone(self):
        self.assertEqual(bsc.sessions_from_bars([BHP_OPEN], "Australia/Sydney"),
                         ["2026-09-30"])                  # the UTC date would be 09-29
        self.assertEqual(bsc.sessions_from_bars([BHP_OPEN - 86400, BHP_OPEN],
                                                "Australia/Sydney", cut=dt.date(2026, 9, 30)),
                         ["2026-09-29"])

    def test_live_cut(self):
        row = {"time": BHP_OPEN, "current_session": "market", "update_mode": "delayed_streaming_1200"}
        self.assertEqual(bsc.live_cut(row, "Australia/Sydney", self.NOW), dt.date(2026, 9, 30))
        later = dt.datetime(2026, 9, 30, 8, 0, tzinfo=dt.UTC)   # 18:00 AEST
        done = dict(row, current_session="out_of_session")
        self.assertIsNone(bsc.live_cut(done, "Australia/Sydney", later))
        self.assertEqual(bsc.live_cut({}, "Australia/Sydney", later), dt.date(2026, 9, 30))

    def test_pick_refs_most_traded_seasoned_names(self):
        rows, reg = [], {}
        for i in range(25):
            s = f"S{i:02d}.T"
            reg[s] = "Japan"
            rows += [(s, d, 100.0, 1000 * (i + 1)) for d in D]
        reg["IPO.T"] = "Japan"                              # huge turnover, 3 bars
        rows += [("IPO.T", d, 100.0, 10 ** 9) for d in D[-3:]]
        for i in range(5):                                  # region under MIN_NAMES
            reg[f"E{i}.PA"] = "Europe"
            rows += [(f"E{i}.PA", d, 10.0, 10.0) for d in D]
        bars = pd.DataFrame(rows, columns=["symbol", "date", "close", "volume"])
        self.assertEqual(bsc.pick_refs(bars, reg), {"Japan": ["S24.T", "S23.T", "S22.T", "S21.T"]})

    def test_build_uses_a_spare_and_keeps_old_refs_when_the_feed_fails(self):
        rows, reg = [], {}
        for i in range(25):
            s = f"S{i:02d}.T"
            reg[s] = "Japan"
            rows += [(s, d, 100.0, 1000 * (i + 1)) for d in D]
        bars = pd.DataFrame(rows, columns=["symbol", "date", "close", "volume"])
        tv = {s: "TSE:" + s[:3] for s in reg}
        epochs = {int(pd.Timestamp(d.date().isoformat() + " 00:00", tz="UTC").timestamp()): []
                  for d in D}                               # 09:00 JST opens
        scan = lambda t: {x: {"time": max(epochs), "timezone": "Asia/Tokyo",   # noqa: E731
                              "current_session": "out_of_session", "update_mode": "streaming"}
                          for x in t}
        pull = lambda t, n: {x: ({} if x == "TSE:S24" else epochs) for x in t}  # noqa: E731
        cal, failed = bsc.build(bars, reg, tv, pull=pull, scan=scan, now=self.NOW)
        refs = cal["regions"]["Japan"]["refs"]
        self.assertEqual([r["tv"] for r in refs], ["TSE:S23", "TSE:S22"])  # S22 = spare
        self.assertEqual(failed, ["TSE:S24"])
        self.assertEqual((refs[0]["sessions"][0], refs[0]["sessions"][-1], len(refs[0]["sessions"])),
                         ("2026-08-03", "2026-09-25", 40))
        dead = lambda t, n: {}                                                  # noqa: E731
        again, _ = bsc.build(bars, reg, tv, old=cal, pull=dead, scan=scan, now=self.NOW)
        self.assertEqual(again["regions"]["Japan"]["refs"], refs)


if __name__ == "__main__":
    unittest.main()
