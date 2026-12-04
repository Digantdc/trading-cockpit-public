"""tests/test_earnings_ledger.py — the US earnings-date ledger (pipeline/build_earnings_ledger.py, lane E2).

No network: every SEC response is a hand-built fixture served through a fake opener, and every file lands in a
temp dir. Locks down the 8-K item 2.02 extraction, the UTC -> US/Eastern acceptance time and the session it
implies, the quarter tagging (release / pre-announcement / supplement / mid-quarter 2.02 / quarter not filed
yet), TradingView's fiscal-year naming, the trading-calendar reaction day, the rate limiter, the response cache,
the daily-index parser, the TV-row accumulation, the calendar's paper-book stripping and its 50 KB budget.

    python3 -m pytest -q tests/test_earnings_ledger.py
    python3 -m unittest tests.test_earnings_ledger -v
"""
import datetime as dt
import gzip
import io
import json
import os
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import build_earnings_ledger as el  # noqa: E402

D = dt.date


def filing(acc, form, filed, report=None, accepted=None, items="", ts_mode="utc"):
    return {"accession": acc, "form": form, "filing_date": filed, "report_date": report, "accepted": accepted,
            "items": items, "ts_mode": ts_mode}


class FakeOpener:
    """Serves {url: (status, body)}; counts calls. Body is bytes (served gzip-encoded) or an HTTP status int."""

    def __init__(self, routes):
        self.routes, self.calls = routes, []

    def __call__(self, req):
        url = req.full_url
        self.calls.append(url)
        r = self.routes.get(url, 404)
        if isinstance(r, int):
            raise urllib.error.HTTPError(url, r, "x", {}, io.BytesIO(b""))
        if isinstance(r, tuple):                                     # (status, error body)
            raise urllib.error.HTTPError(url, r[0], "x", {}, io.BytesIO(r[1]))
        body = r if isinstance(r, bytes) else json.dumps(r).encode()
        return gzip.compress(body), "gzip"


class TimeAndSession(unittest.TestCase):
    def test_acceptance_is_utc_converted_to_eastern(self):
        # winter (EST, UTC-5) and summer (EDT, UTC-4)
        self.assertEqual(el.parse_accept("2024-11-20T21:21:07.000Z"), dt.datetime(2024, 11, 20, 16, 21, 7))
        self.assertEqual(el.parse_accept("2026-07-29T20:07:10.000Z"), dt.datetime(2026, 7, 29, 16, 7, 10))
        # an evening filing rolls back a calendar day in ET
        self.assertEqual(el.parse_accept("2026-01-28T00:30:00.000Z"), dt.datetime(2026, 1, 27, 19, 30))
        self.assertIsNone(el.parse_accept(None))
        self.assertIsNone(el.parse_accept("garbage"))

    def test_twice_offset_stamps_are_corrected(self):
        # verified against EDGAR's filing-index "Accepted" line: CAT 2026-08-04 06:31:44 ET, SLDB 2025-02-18 06:55:03
        self.assertEqual(el.parse_accept("2026-08-04T14:31:44.000Z", "double"), dt.datetime(2026, 8, 4, 6, 31, 44))
        self.assertEqual(el.parse_accept("2025-02-18T16:55:03.000Z", "double"), dt.datetime(2025, 2, 18, 6, 55, 3))
        # an after-close stamp offset twice reads past midnight UTC: JHX 2026-08-06 16:32:13 ET
        self.assertEqual(el.parse_accept("2026-08-07T00:32:13.000Z", "double"), dt.datetime(2026, 8, 6, 16, 32, 13))

    def test_timestamp_mode_votes_and_block_fallback(self):
        plain = ["2026-08-04T10:31:44.000Z", "2026-02-04T11:32:57.000Z"]      # 06:31 / 06:32 ET: only UTC fits
        twice = ["2026-08-07T02:30:00.000Z", "2025-11-04T03:15:28.000Z"]      # 22:30 / 22:15 ET: EDGAR closed
        jhx = "2026-08-07T00:32:13.000Z"                                      # 20:32 ET: fits both, no vote
        self.assertEqual(el.ts_evidence(plain), (2, 0))
        self.assertEqual(el.ts_evidence(twice + [jhx]), (0, 2))
        self.assertEqual(el.ts_mode(*el.ts_evidence(plain * 2 + twice[:1])), "utc")   # 4:1
        self.assertIsNone(el.ts_mode(*el.ts_evidence(plain + twice[:1])))              # 2:1 is not a clear vote
        self.assertIsNone(el.ts_mode(0, 0))
        # SEC's own EFFECT notices are stamped 00:15 ET by its systems: they never vote
        self.assertEqual(el.ts_evidence(["2026-05-05T04:15:26.000Z"], ["2026-05-04"], ["EFFECT"]), (0, 0))
        self.assertEqual(el.ts_evidence(["2026-05-05T04:15:26.000Z"], ["2026-05-04"], ["4"]), (0, 1))
        self.assertEqual(el.ts_evidence(["1999-05-05T04:15:26.000Z"], ["1999-05-04"], ["4"]), (0, 0))  # old era
        recent = {"accessionNumber": ["r1", "r2", "r3"], "filingDate": ["2026-08-06", "2025-11-03", "2026-08-06"],
                  "acceptanceDateTime": [jhx] + twice, "form": ["8-K", "4", "4"], "items": ["2.02", "", ""],
                  "reportDate": ["", "", ""]}
        page = {"accessionNumber": ["p1"], "filingDate": ["2020-05-01"], "form": ["10-Q"], "items": [""],
                "acceptanceDateTime": ["2020-05-01T18:00:00.000Z"], "reportDate": ["2020-03-31"]}  # undecided
        fs = {f["accession"]: f for f in el.company_filings({"filings": {"recent": recent}}, [page])}
        self.assertEqual(fs["r1"]["ts_mode"], "double")
        self.assertEqual(fs["p1"]["ts_mode"], "double")                      # CIK majority
        ev = el.earnings_events(list(fs.values()))
        self.assertEqual((ev[0]["accepted_et"], ev[0]["accept_basis"], ev[0]["session"]),
                         (dt.datetime(2026, 8, 6, 16, 32, 13), "double", "after_close"))
        # no evidence either way: a stamp outside 06:00-09:59 is dropped, not guessed
        unk = el.earnings_events([filing("u1", "8-K", "2026-08-06", "2026-08-06", "2026-08-06T18:00:00.000Z",
                                         "2.02", ts_mode=None)])
        self.assertIsNone(unk[0]["accepted_et"])
        self.assertIsNone(unk[0]["session"])

    def test_session_needs_the_release_day(self):
        d = D(2026, 4, 22)
        self.assertEqual(el.classify_session(dt.datetime(2026, 4, 22, 6, 45), d), "before_open")
        self.assertEqual(el.classify_session(dt.datetime(2026, 4, 22, 9, 30), d), "during_market")
        self.assertEqual(el.classify_session(dt.datetime(2026, 4, 22, 16, 0), d), "after_close")
        # accepted the next morning for an evening release: the hour of the release is unknown
        self.assertIsNone(el.classify_session(dt.datetime(2026, 4, 23, 8, 0), d))
        self.assertIsNone(el.classify_session(None, d))

    def test_sessions_calendar_and_reaction_day(self):
        days = [D(2026, 7, 2), D(2026, 7, 6), D(2026, 7, 7)]          # Jul 3 holiday, weekend
        s = el.Sessions(days)
        self.assertEqual(s.after(D(2026, 7, 2)), D(2026, 7, 6))
        self.assertEqual(s.on_or_after(D(2026, 7, 4)), D(2026, 7, 6))
        self.assertEqual(s.before(D(2026, 7, 6)), D(2026, 7, 2))
        self.assertEqual(s.on_or_after(D(2026, 7, 11)), D(2026, 7, 13))  # beyond the bars: weekdays
        amc = {"session": "after_close", "accepted_et": dt.datetime(2026, 7, 2, 16, 5), "event_date": D(2026, 7, 2)}
        bmo = {"session": "before_open", "accepted_et": dt.datetime(2026, 7, 6, 7, 0), "event_date": D(2026, 7, 6)}
        unk = {"session": None, "accepted_et": None, "event_date": D(2026, 7, 4)}
        self.assertEqual(el.reaction_date(amc, s), D(2026, 7, 6))
        self.assertEqual(el.reaction_date(bmo, s), D(2026, 7, 6))
        self.assertIsNone(el.reaction_date(unk, s))                     # release time unknown: no guess
        usual_amc = {"session": "after_close", "event_date": D(2026, 7, 2)}  # TV/expected rows: no acceptance time
        self.assertEqual(el.reaction_date(usual_amc, s), D(2026, 7, 6))


class EventExtraction(unittest.TestCase):
    def test_only_original_8k_with_item_202(self):
        fs = [filing("a1", "8-K", "2026-04-22", "2026-04-22", "2026-04-22T20:06:48.000Z", "2.02,9.01"),
              filing("a2", "8-K", "2026-04-23", "2026-04-23", None, "7.01,9.01"),
              filing("a3", "8-K/A", "2026-04-24", "2026-04-22", None, "2.02"),
              filing("a4", "10-Q", "2026-04-30", "2026-03-31")]
        ev = el.earnings_events(fs)
        self.assertEqual([e["accession"] for e in ev], ["a1"])
        self.assertEqual(ev[0]["session"], "after_close")
        self.assertEqual(ev[0]["event_basis"], "8k_date")

    def test_mis_keyed_date_of_report_falls_back_to_filing_date(self):
        fs = [filing("b1", "8-K", "2025-10-30", "2025-09-30", None, "2.02"),    # period end keyed as event
              filing("b2", "8-K", "2025-07-30", "2025-08-02", None, "2.02"),    # event after filing
              filing("b3", "8-K", "2025-05-01", "2025-04-29", None, "2.02")]    # filed 2 days late: kept
        ev = {e["accession"]: e for e in el.earnings_events(fs)}
        self.assertEqual((ev["b1"]["event_date"], ev["b1"]["event_basis"]), (D(2025, 10, 30), "filing_date"))
        self.assertEqual(ev["b2"]["event_date"], D(2025, 7, 30))
        self.assertEqual((ev["b3"]["event_date"], ev["b3"]["event_basis"]), (D(2025, 4, 29), "8k_date"))

    def test_company_filings_dedupes_across_pages(self):
        recent = {"accessionNumber": ["x1", "x2"], "filingDate": ["2026-01-02", "2026-01-03"],
                  "reportDate": ["", ""], "acceptanceDateTime": ["", ""], "form": ["8-K", "4"], "items": ["2.02", ""]}
        page = {"accessionNumber": ["x2", "x3"], "filingDate": ["2026-01-03", "2025-06-01"],
                "reportDate": ["", ""], "acceptanceDateTime": ["", ""], "form": ["4", "10-Q"], "items": ["", ""]}
        fs = el.company_filings({"filings": {"recent": recent}}, [page])
        self.assertEqual(sorted(f["accession"] for f in fs), ["x1", "x2", "x3"])


class QuarterTagging(unittest.TestCase):
    def setUp(self):
        self.fs = [
            filing("q3", "10-Q", "2025-11-05", "2025-09-30"),
            filing("k4", "10-K", "2026-02-25", "2025-12-31"),
            filing("r3", "8-K", "2025-10-28", "2025-10-28", "2025-10-28T20:05:00.000Z", "2.02,9.01"),
            filing("iday", "8-K", "2025-12-05", "2025-12-05", None, "2.02"),          # investor day, mid-quarter
            filing("pre4", "8-K", "2026-01-08", "2026-01-08", None, "2.02"),          # pre-announcement
            filing("r4", "8-K", "2026-02-10", "2026-02-10", "2026-02-10T11:45:00.000Z", "2.02"),
            filing("sup4", "8-K", "2026-02-11", "2026-02-11", None, "2.02"),          # supplemental, same week
            filing("r1", "8-K", "2026-04-28", "2026-04-28", None, "2.02"),            # 10-Q not filed yet
        ]

    def test_kinds_primary_and_periods(self):
        ev, per, fm = el.company_events({"fiscalYearEnd": "1231", "filings": {"recent": {}}}, [])
        self.assertEqual(ev, [])
        events = el.mark_primary(el.assign_periods(el.earnings_events(self.fs), el.periodic_reports(self.fs), 12))
        got = {e["accession"]: (e["kind"], e["primary"], e["period_end"], e["period_inferred"]) for e in events}
        self.assertEqual(got["r3"], ("quarterly", True, D(2025, 9, 30), False))
        self.assertEqual(got["iday"][:3], ("other", False, D(2025, 9, 30)))
        self.assertEqual(got["pre4"][:2], ("prelim", False))
        self.assertEqual(got["r4"], ("quarterly", True, D(2025, 12, 31), False))
        self.assertEqual(got["sup4"][:2], ("supplemental", False))
        self.assertEqual(got["r1"], ("quarterly", True, D(2026, 3, 31), True))
        self.assertEqual(sum(e["primary"] for e in events), 3)

    def test_early_lone_2_02_in_the_open_quarter_waits_for_the_release(self):
        fs, qe = [], [D(2025, 9, 30), D(2025, 12, 31), D(2026, 3, 31), D(2026, 6, 30)]
        for i, q in enumerate(qe):
            fs.append(filing(f"q{i}", "10-K" if q.month == 12 else "10-Q", str(q + dt.timedelta(days=30)), str(q)))
            d2, d22 = str(q + dt.timedelta(days=2)), str(q + dt.timedelta(days=22))
            fs.append(filing(f"d{i}", "8-K", d2, d2, None, "2.02"))
            fs.append(filing(f"r{i}", "8-K", d22, d22, None, "2.02"))
        fs.append(filing("d_now", "8-K", "2026-10-02", "2026-10-02", None, "2.02"))     # deliveries, Q3 open
        ev = {e["accession"]: e for e in el.mark_primary(el.assign_periods(
            el.earnings_events(fs), el.periodic_reports(fs), 12))}
        self.assertEqual((ev["d_now"]["kind"], ev["d_now"]["primary"]), ("prelim", False))
        self.assertTrue(ev["r3"]["primary"])
        fs.append(filing("r_now", "8-K", "2026-10-22", "2026-10-22", None, "2.02"))     # the release arrives
        ev = {e["accession"]: e for e in el.mark_primary(el.assign_periods(
            el.earnings_events(fs), el.periodic_reports(fs), 12))}
        self.assertEqual((ev["r_now"]["kind"], ev["r_now"]["primary"]), ("quarterly", True))
        self.assertEqual(ev["d_now"]["kind"], "prelim")
        # no pre-announcing habit, but one day after quarter end against a usual 22 days: still a prelim
        plain = [f for f in fs if not f["accession"].startswith("d") or f["accession"] == "d_now"]
        plain = [f for f in plain if f["accession"] != "r_now"]
        ev = {e["accession"]: e for e in el.mark_primary(el.assign_periods(
            el.earnings_events(plain), el.periodic_reports(plain), 12))}
        self.assertEqual((ev["d_now"]["kind"], ev["d_now"]["primary"]), ("prelim", False))
        self.assertTrue(all(ev[f"r{i}"]["primary"] for i in range(4)))

    def test_quarter_ends(self):
        self.assertEqual(el.next_quarter_end(D(2025, 11, 30)), D(2026, 2, 28))
        self.assertEqual(el.next_quarter_end(D(2026, 6, 27)), D(2026, 9, 26))            # 52/53-week filer
        self.assertEqual(el.grid_quarter_end_before(D(2026, 10, 14), 12), D(2026, 9, 30))
        self.assertEqual(el.grid_quarter_end_before(D(2026, 10, 14), 1), D(2026, 7, 31))
        self.assertEqual(el.grid_quarter_end_before(D(2026, 9, 30), 9), D(2026, 6, 30))  # strictly before

    def test_fiscal_labels_follow_tradingview(self):
        self.assertEqual(el.fye_month("0927"), 9)
        self.assertEqual(el.fye_month("0201"), 1)       # a 52/53-week year ending Feb 1 is a January year
        self.assertEqual(el.fye_month("1231"), 12)
        self.assertIsNone(el.fye_month("13xx"))
        self.assertEqual(el.fiscal_label(D(2026, 6, 27), 9), "2026-Q3")     # Apple-style
        self.assertEqual(el.fiscal_label(D(2025, 12, 27), 9), "2026-Q1")
        self.assertEqual(el.fiscal_label(D(2026, 9, 30), 12), "2026-Q3")
        self.assertEqual(el.fiscal_label(D(2026, 7, 31), 1), "2026-Q2")     # Jan-May years take the start year
        self.assertEqual(el.fiscal_label(D(2026, 8, 2), 1), "2026-Q2")      # 52/53-week: nominal July
        self.assertIsNone(el.fiscal_label(D(2026, 8, 31), 12))              # off-grid month
        tvm = el.tv_label_map({"ql": ["Jun-26", "Mar-26"], "qf": ["Q3 FY26", "Q2 FY26"]})
        self.assertEqual(el.fiscal_label(D(2026, 6, 27), 12, tvm), "2026-Q3")   # TV's own label wins
        self.assertEqual(el.fiscal_label(D(2026, 9, 26), 12, tvm), "2026-Q4")   # next after TV's latest

    def test_tv_labels(self):
        self.assertEqual(el.tv_label("Q3 FY26"), "2026-Q3")
        self.assertEqual(el.tv_label("H1 FY2025"), "2025-H1")
        self.assertIsNone(el.tv_label("FY26"))
        self.assertEqual(el.next_label("2026-Q4"), "2027-Q1")
        self.assertIsNone(el.next_label("2026-H1"))

    def test_tv_quarter_does_not_trust_stale_statements_on_report_night(self):
        fr = {"rel": "2026-10-15", "qe": "2026-06-30", "fpc": "2026-Q2", "fye": "2025-12-31", "fym": 12,
              "ql": ["Jun-26"], "qf": ["Q2 FY26"]}
        self.assertEqual(el.tv_quarter(fr, D(2026, 10, 15)), (D(2026, 9, 30), "2026-Q3", True))
        self.assertEqual(el.tv_quarter(fr, D(2026, 7, 30)), (D(2026, 6, 30), "2026-Q2", False))


class Transport(unittest.TestCase):
    def test_rate_limiter_spaces_slots(self):
        clock = [0.0]
        lim = el.RateLimiter(8, clock=lambda: clock[0], sleep=lambda s: clock.__setitem__(0, clock[0] + s))
        slots = [lim.wait() for _ in range(20)]
        gaps = [b - a for a, b in zip(slots, slots[1:])]
        self.assertTrue(all(g >= 0.125 - 1e-9 for g in gaps))
        self.assertLessEqual(sum(1 for t in slots if t < 1.0), 8)

    def test_cache_hit_refetch_404_and_403(self):
        with tempfile.TemporaryDirectory() as tmp:
            url = "https://data.sec.gov/submissions/CIK0000000001.json"
            op = FakeOpener({url: {"cik": 1}, "https://x/forbidden": 403})
            e = el.Edgar(cache_dir=tmp, rate=10, ua="t", opener=op, sleep=lambda s: None)
            self.assertEqual(e.get_json(url, "submissions/CIK0000000001.json"), {"cik": 1})
            self.assertTrue((Path(tmp) / "submissions" / "CIK0000000001.json.gz").exists())
            self.assertEqual(e.get_json(url, "submissions/CIK0000000001.json"), {"cik": 1})
            self.assertEqual(len(op.calls), 1)                                   # second read from cache
            e.get_json(url, "submissions/CIK0000000001.json", max_age_s=0)
            self.assertEqual(len(op.calls), 2)                                   # stale -> refetch
            self.assertIsNone(e.get_json("https://x/missing", "missing.json"))   # 404 -> None, nothing cached
            self.assertFalse((Path(tmp) / "missing.json.gz").exists())
            with self.assertRaises(el.EdgarBlocked):
                e.get_json("https://x/forbidden", "forbidden.json")
            off = el.Edgar(cache_dir=tmp, ua="t", opener=op, offline=True)
            self.assertIsNone(off.get_json("https://x/never", "never.json"))
            self.assertEqual(off.get_json(url, "submissions/CIK0000000001.json", max_age_s=0), {"cik": 1})
            self.assertFalse([p for p in Path(tmp).rglob("*.tmp*")])

    def test_fetch_company_skips_old_pages_and_rechecks_recut_pages(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = el.SUB_URL
            main = {"fiscalYearEnd": "1231", "filings": {"recent": {}, "files": [
                {"name": "CIK0000000002-submissions-001.json", "filingCount": 2, "filingFrom": "2014-06-01",
                 "filingTo": "2020-01-10"},
                {"name": "CIK0000000002-submissions-002.json", "filingCount": 1, "filingFrom": "2001-01-01",
                 "filingTo": "2014-05-31"}]}}
            page1 = {"accessionNumber": ["p1", "p2"], "filingDate": ["2014-06-01", "2020-01-02"]}
            op = FakeOpener({f"{base}/CIK0000000002.json": main,
                             f"{base}/CIK0000000002-submissions-001.json": page1})
            e = el.Edgar(cache_dir=tmp, rate=10, ua="t", opener=op, sleep=lambda s: None)
            m, pages = el.fetch_company(e, 2)
            self.assertEqual(len(pages), 1)
            self.assertNotIn(f"{base}/CIK0000000002-submissions-002.json", op.calls)   # ends before 2015
            el.fetch_company(e, 2)
            self.assertEqual(len(op.calls), 2)                                    # both served from cache now
        listing = {"filingCount": 2, "filingFrom": "2014-06-01", "filingTo": "2020-01-10"}
        self.assertTrue(el._page_matches(page1, listing))
        self.assertFalse(el._page_matches(page1, dict(listing, filingCount=3)))   # SEC re-cut the page
        self.assertFalse(el._page_matches(page1, dict(listing, filingTo="2019-12-01")))

    def test_daily_form_index_parser(self):
        text = ("Description: Daily Index\n\nForm Type   Company Name   CIK   Date Filed  File Name\n"
                "-----------------------------------------------------------------\n"
                "10-Q        ACME CORP                                 1111      20261015    edgar/data/1111/x.txt\n"
                "8-K         BETA INC                                  2222      20261015    edgar/data/2222/y.txt\n"
                "8-K/A       GAMMA INC                                 3333      20261015    edgar/data/3333/z.txt\n"
                "SC 13D      DELTA 8-K HOLDINGS                        4444      20261015    edgar/data/4444/w.txt\n")
        self.assertEqual(el.parse_form_index(text), {2222})

    def test_daily_index_window_is_eastern_and_resumable(self):
        def idx(cik):
            return ("hdr\n-----\n8-K         CO                                        "
                    f"{cik}      20261012    edgar/data/{cik}/a.txt\n").encode()
        url = lambda d: el.DAILY_IDX_URL.format(y=2026, q=4, ymd=d)          # noqa: E731
        s3_missing = (403, b'<?xml version="1.0"?><Error><Code>AccessDenied</Code></Error>')
        op = FakeOpener({url("20261012"): idx(1), url("20261013"): s3_missing,  # SEC answers a holiday this way
                         url("20261014"): idx(2)})                              # Thu: not published yet (404)
        with tempfile.TemporaryDirectory() as tmp:
            e = el.Edgar(cache_dir=tmp, rate=10, ua="t", opener=op, sleep=lambda s: None)
            ciks, last = el.daily_8k_ciks(e, D(2026, 10, 12), D(2026, 10, 15), today_et=D(2026, 10, 16))
        self.assertEqual(ciks, {1, 2})
        self.assertEqual(last, D(2026, 10, 14))      # Tue 404 = holiday; Thu 404 = not published yet -> re-read

    def test_user_agent_reads_contact_without_printing(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "env.sh"
            p.write_text('export OTHER=1\nexport SEC_CONTACT="someone@example.com"\n')
            self.assertEqual(el.sec_ua(env={}, env_sh=p), "sp500-dashboard/1.0 (someone@example.com)")
            self.assertEqual(el.sec_ua(env={"SEC_CONTACT": "a@b.c"}, env_sh=p), "sp500-dashboard/1.0 (a@b.c)")
            self.assertEqual(el.sec_ua(env={}, env_sh=Path(tmp) / "none.sh"), "sp500-dashboard/1.0")


def ledger_frame(rows):
    base = {c: None for c in el.LEDGER_COLS}
    return el.to_frame([dict(base, **r) for r in rows])


class LedgerAndCalendar(unittest.TestCase):
    def test_tv_history_accumulates_unless_edgar_covers_it(self):
        old = ledger_frame([
            {"symbol": "ADR", "report_date": D(2026, 5, 1), "event_date": D(2026, 5, 1), "source": "tv",
             "status": "reported", "primary": True},
            {"symbol": "USCO", "report_date": D(2026, 7, 30), "event_date": D(2026, 7, 30), "source": "tv",
             "status": "reported", "primary": True},
            {"symbol": "USCO", "report_date": D(2026, 11, 2), "event_date": D(2026, 11, 2), "source": "tv",
             "status": "expected", "primary": True}])
        new = ledger_frame([
            {"symbol": "USCO", "cik": 9, "report_date": D(2026, 7, 31), "event_date": D(2026, 7, 30),
             "source": "edgar_8k", "status": "reported", "primary": True},
            {"symbol": "ADR", "report_date": D(2026, 8, 1), "event_date": D(2026, 8, 1), "source": "tv",
             "status": "reported", "primary": True}])
        out = el.merge_tv_history(new, old)
        keys = sorted(zip(out.symbol, out.source, out.status, out.report_date.dt.date))
        self.assertIn(("ADR", "tv", "reported", D(2026, 5, 1)), keys)              # kept: EDGAR never sees it
        self.assertIn(("ADR", "tv", "reported", D(2026, 8, 1)), keys)
        self.assertNotIn(("USCO", "tv", "reported", D(2026, 7, 30)), keys)         # EDGAR covers it now
        self.assertNotIn(("USCO", "tv", "expected", D(2026, 11, 2)), keys)         # expected rows are rebuilt
        again = el.merge_tv_history(out, out)
        self.assertEqual(len(again), len(out))                                     # idempotent

    def test_ledger_next_estimate_keeps_the_company_week(self):
        hist = [D(2025, 4, 24), D(2025, 7, 24), D(2025, 10, 23), D(2026, 1, 29), D(2026, 4, 23), D(2026, 7, 23)]
        self.assertEqual(el.ledger_next_estimate(hist, D(2026, 10, 1)), D(2026, 10, 22))   # Thursday again
        self.assertIsNone(el.ledger_next_estimate([], D(2026, 10, 1)))
        self.assertIsNone(el.ledger_next_estimate([D(2026, 8, 12)], D(2026, 10, 1)))      # no rhythm yet
        self.assertIsNone(el.ledger_next_estimate(hist[:-1], D(2026, 10, 1)))             # a quarter missing
        self.assertEqual(el.usual_session(["after_close"] * 7 + ["before_open"]), ("after_close", 0.88))
        self.assertEqual(el.usual_session(["after_close", "before_open", "during_market", None]), (None, 0.33))

    def test_paper_only_rule_and_calendar_rows(self):
        import pandas as pd
        wl = {"lists": {"0_Cockpit": ["AAA", "BBB"], "Value": ["BBB", "CCC.NS"]}}
        paper = {"rows": [{"symbol": "BBB"}, {"symbol": "SECRET"}, {"symbol": None}]}
        self.assertEqual(el.paper_only_symbols_local(paper, wl), {"SECRET"})
        today = D(2026, 10, 16)
        uni = pd.DataFrame([
            {"symbol": "AAA", "name": "Aaa Inc", "earnings_date": "2026-10-22", "earn_est": None, "region": "US"},
            {"symbol": "BBB", "name": "Bbb Inc", "earnings_date": "2026-11-30", "earn_est": 1.0, "region": "US"},
            {"symbol": "CCC.NS", "name": "Ccc", "earnings_date": "2026-10-30", "earn_est": None, "region": "India"},
            {"symbol": "SECRET", "name": "Private", "earnings_date": "2026-10-20", "earn_est": None, "region": "US"},
            {"symbol": "ZZZ", "name": "Off list", "earnings_date": "2026-10-20", "earn_est": None, "region": "US"}])
        rows = []
        for q, d in ((1, D(2025, 10, 21)), (2, D(2026, 1, 27)), (3, D(2026, 4, 21)), (4, D(2026, 7, 21))):
            rows.append({"symbol": "AAA", "event_date": d, "report_date": d, "source": "edgar_8k",
                         "status": "reported", "primary": True, "session": "after_close"})
        for d in (D(2025, 11, 4), D(2026, 2, 3), D(2026, 5, 5), D(2026, 8, 4)):
            rows.append({"symbol": "BBB", "event_date": d, "report_date": d, "source": "edgar_8k",
                         "status": "reported", "primary": True, "session": "before_open"})
        led = ledger_frame(rows)
        syms = ({"AAA", "BBB", "CCC.NS"} | {"BBB", "SECRET"}) - el.paper_only_symbols_local(paper, wl)
        out, names = el.calendar_rows(led, uni, wl, syms, today)
        got = {r["s"]: r for r in out}
        self.assertEqual(names, ["0_Cockpit", "Value"])
        self.assertNotIn("SECRET", got)
        self.assertNotIn("ZZZ", got)
        self.assertEqual((got["AAA"]["d"], got["AAA"]["b"], got["AAA"]["w"]), ("2026-10-22", "tv", "amc"))
        self.assertNotIn("chk", got["AAA"])                     # TV agrees with the company's own rhythm (2 d)
        self.assertEqual((got["BBB"]["d"], got["BBB"]["b"], got["BBB"]["w"]), ("2026-11-03", "ledger", "bmo"))
        self.assertEqual(got["BBB"]["chk"], 27)                 # TV's +13w guess sits 27 days off the rhythm
        self.assertEqual(got["CCC.NS"]["b"], "tv")
        self.assertNotIn("w", got["CCC.NS"])                    # no EDGAR history, no timing claimed
        self.assertEqual(got["BBB"]["l"], [0, 1])
        for r in out:
            self.assertFalse({"paper", "section", "state"} & set(r))

    def test_calendar_rows_carry_the_sector(self):
        """g = universe.csv's GICS sector (2026-10-19, the bell panel's sector chips); an em dash when unknown."""
        import pandas as pd
        today = D(2026, 10, 16)
        wl = {"lists": {"0_Cockpit": ["AAA", "BBB", "CCC.NS", "DDD"]}}
        uni = pd.DataFrame([
            {"symbol": "AAA", "name": "Aaa", "earnings_date": "2026-10-22", "earn_est": None, "sector": "Information Technology"},
            {"symbol": "BBB", "name": "Bbb", "earnings_date": "2026-10-23", "earn_est": None, "sector": " Health Care "},
            {"symbol": "CCC.NS", "name": "Ccc", "earnings_date": "2026-10-24", "earn_est": None, "sector": float("nan")},
            {"symbol": "DDD", "name": "Ddd", "earnings_date": "2026-10-25", "earn_est": None, "sector": ""}])
        out, _ = el.calendar_rows(ledger_frame([]), uni, wl, {"AAA", "BBB", "CCC.NS", "DDD"}, today)
        got = {r["s"]: r.get("g") for r in out}
        self.assertEqual(got, {"AAA": "Information Technology", "BBB": "Health Care", "CCC.NS": "\u2014", "DDD": "\u2014"})
        no_col = uni.drop(columns=["sector"])                   # an older universe.csv without the column
        out, _ = el.calendar_rows(ledger_frame([]), no_col, wl, {"AAA"}, today)
        self.assertEqual(out[0]["g"], "\u2014")

    def test_calendar_envelope_budget_and_atomic_write(self):
        import pandas as pd
        with tempfile.TemporaryDirectory() as tmp:
            n = 1500
            syms = [f"S{i:04d}" for i in range(n)]
            uni = pd.DataFrame({"symbol": syms, "name": ["A very long company name, Incorporated"] * n,
                                "earnings_date": [str(dt.date.today() + dt.timedelta(days=7))] * n, "earn_est": [None] * n, "region": ["US"] * n})
            wl = {"lists": {f"list_{k}": syms[k::3] for k in range(3)}}
            saved = (el.CALENDAR, el.load_universe, el.load_lists_and_paper, el.LEDGER)
            try:
                el.CALENDAR = Path(tmp) / "earnings_calendar.json"
                el.LEDGER = Path(tmp) / "none.parquet"
                el.load_universe = lambda *a, **k: uni
                el.load_lists_and_paper = lambda: (wl, {"rows": [{"symbol": "S0001"}]}, set())
                env = el.run_calendar(None, ledger=ledger_frame([]))
                blob = el.CALENDAR.read_bytes()
            finally:
                el.CALENDAR, el.load_universe, el.load_lists_and_paper, el.LEDGER = saved
            self.assertLessEqual(len(blob), el.CAL_MAX_BYTES)
            self.assertTrue(env.get("truncated"))
            self.assertEqual(json.loads(blob)["n"], len(json.loads(blob)["rows"]))
            self.assertFalse([p for p in Path(tmp).iterdir() if ".tmp" in p.name])

    def test_paper_only_matches_alerts_module(self):
        try:
            import alerts
        except Exception as e:                                       # noqa: BLE001
            self.skipTest(f"alerts.py not importable here: {e}")
        wl = {"lists": {"A": ["X", "Y"], "B": ["Z"]}}
        paper = {"rows": [{"symbol": "X"}, {"symbol": "P1"}, {"symbol": "P2"}, {}]}
        saved = alerts.bh.load, getattr(alerts, "BOOK_POSITIONS_FILE", None)
        try:
            alerts.bh.load = lambda name, required=False: {"paper.json": paper, "watchlists.json": wl}.get(name)
            # alerts.py also counts the live IBKR book as private since 2026-10-19 (Wave F2, _book_symbols);
            # keep the real book out so this compares the paper + watchlist rule both modules share
            if saved[1] is not None:
                alerts.BOOK_POSITIONS_FILE = "/nonexistent/book_positions.json"
            self.assertEqual(alerts._paper_only_symbols(), el.paper_only_symbols_local(paper, wl))
        finally:
            alerts.bh.load = saved[0]
            if saved[1] is not None:
                alerts.BOOK_POSITIONS_FILE = saved[1]

    def test_event_moves_streams_row_groups_and_measures_the_reaction(self):
        import numpy as np
        import pandas as pd
        import pyarrow as pa
        import pyarrow.parquet as pq
        days = pd.bdate_range("2026-01-02", periods=120)
        frames = []
        for sym, jump_day in (("AAA", 80), ("BBB", None), ("CCC.NS", None)):
            ret = np.where(np.arange(120) % 2 == 0, 0.01, -0.01)
            if jump_day is not None:
                ret[jump_day] = 0.10
            close = 100 * np.cumprod(1 + ret)
            openp = close / (1 + ret) * (1 + ret * 0.8)               # 80% of each move is in the open
            frames.append(pd.DataFrame({"symbol": sym, "date": days, "open": openp, "close": close}))
        bars = pd.concat(frames, ignore_index=True).sort_values(["symbol", "date"])
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ohlcv.parquet"
            pq.write_table(pa.Table.from_pandas(bars, preserve_index=False), path, row_group_size=50)  # AAA straddles
            seen = {s: len(g) for s, g in el.bars_by_symbol({"AAA", "BBB"}, path)}
            self.assertEqual(seen, {"AAA": 120, "BBB": 120})
            led = ledger_frame([{"symbol": "AAA", "cik": 1, "event_date": days[79].date(),
                                 "report_date": days[79].date(),
                                 "reaction_date": days[80].date(), "session": "after_close", "source": "edgar_8k",
                                 "status": "reported", "primary": True}])
            mv = el.event_moves(led, path, start="2026-01-01")
        self.assertEqual(len(mv), 1)
        r = mv.iloc[0]
        self.assertAlmostEqual(r.ret, 0.10, places=9)
        self.assertAlmostEqual(r.gap, 0.08, places=9)
        self.assertAlmostEqual(abs(r.prev), 0.01, places=9)
        self.assertAlmostEqual(r.base, 0.01, places=9)

    def test_parquet_write_is_atomic(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "ledger.parquet"
            df = ledger_frame([{"symbol": "AAA", "cik": 1, "report_date": D(2026, 1, 2), "event_date": D(2026, 1, 2),
                                "source": "edgar_8k", "status": "reported", "primary": True}])
            el.write_parquet_atomic(df, p)
            el.write_parquet_atomic(df, p)
            import pandas as pd
            back = pd.read_parquet(p)
            self.assertEqual(list(back.columns), el.LEDGER_COLS)
            self.assertEqual(str(back.cik.dtype), "Int64")
            self.assertEqual(sorted(os.listdir(tmp)), ["ledger.parquet"])


if __name__ == "__main__":
    unittest.main()
