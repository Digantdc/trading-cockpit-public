"""pipeline/build_ipo_perf.py — IPO aftermarket + valuation analytics (no network, small fixtures).

REAL FUNCTIONS UNDER TEST: split_factor / first_index / price_metrics (offer × f on today's basis after a 10:1
split, a 1:10 consolidation and a 1:1 bonus issue; day 1 from the unadjusted close; horizons by session count;
peak / drawdown / days above; a late first bar keeps since but drops day 1 and horizons; an offer the first
price does not resemble blanks the offer-based numbers), bench_ret / wealth_rel (index from its last close
before the listing day; the wealth relative), valuation (US exact share count, approx elsewhere at the listing
month's FX, P/S at IPO from the last fiscal year ended BEFORE listing, P/S now from TTM, revenue ×), is_inst,
rule_applies / rule_events / lockup_fields (India anchors from allotment, China's SZSE offline tier by deal
size, same-day events merged, confidence carried, Nasdaq's exact dates win), cohort_stats (n, sums over the
paired set, shares above / below / doubled, path quantiles with the index median), basket_series (enter at the
first close, equal weight, rebased 100), window_state / windows (percentile states with reasons),
dumps_compact (exponent form, plain JSON), check_file (contract keys, short rows, enums, size cap).
"""
import datetime as dt
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import build_ipo_perf as b  # noqa: E402


def wd(start, n):
    """n weekday dates from start (inclusive when a weekday)."""
    d, out = dt.date.fromisoformat(start), []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d.isoformat())
        d += dt.timedelta(days=1)
    return out


def ser(start, raw, factor=1.0, o1=None):
    days = wd(start, len(raw))
    return b.Series(days, list(raw), [c * factor for c in raw], o1 if o1 is not None else raw[0])


def row(**kw):
    r = dict(id="us:X", cc="US", board="global select", exchange="NASDAQ", list_date="2024-01-02",
             issue_price=20.0, deal_size_usd=100e6, deal_size_lc=100e6, currency="USD", mcap_usd=None, last=None,
             sector="Information Technology")
    r.update(kw)
    return r


class TestSplitAndReturns(unittest.TestCase):
    def test_split_factor_values_and_noise(self):
        self.assertAlmostEqual(b.split_factor(1208.88, 120.888), 0.1)          # NVDA 10:1
        self.assertEqual(b.split_factor(100.0, 100.2), 1.0)                     # rounding noise -> 1
        self.assertAlmostEqual(b.split_factor(5.0, 50.0), 10.0)                 # 1:10 consolidation
        self.assertIsNone(b.split_factor(0, 1))

    def test_ten_for_one_split_since_listing(self):
        # offer 20, first close 25 (unadjusted); a 10:1 split later: adjusted first close 2.5, last adjusted 3.0
        s = ser("2024-01-02", [25.0] + [30.0] * 300, factor=0.1, o1=24.0)
        m = b.price_metrics(row(), s, None)
        self.assertAlmostEqual(m["split_f"], 0.1)
        self.assertAlmostEqual(m["d1"], 0.25)
        self.assertAlmostEqual(m["since"], 3.0 / (20.0 * 0.1) - 1)            # +50%, not last / offer − 1
        self.assertAlmostEqual(m["a_since"], 0.2)
        self.assertAlmostEqual(m["r1w"], 0.5)
        self.assertAlmostEqual(m["r1y"], 0.5)
        self.assertNotIn("r18m", m)                                            # 301 sessions < 378

    def test_reverse_split_and_bonus_issue(self):
        rs = ser("2024-01-02", [10.0, 8.0, 2.0], factor=10.0)                  # 1:10 consolidation since
        m = b.price_metrics(row(issue_price=10.0), rs, None)
        self.assertAlmostEqual(m["split_f"], 10.0)
        self.assertAlmostEqual(m["since"], 20.0 / 100.0 - 1)                   # −80%
        bonus = ser("2024-01-02", [120.0, 130.0], factor=0.5)                  # 1:1 bonus since (India)
        m = b.price_metrics(row(issue_price=100.0), bonus, None)
        self.assertAlmostEqual(m["since"], 65.0 / 50.0 - 1)                    # +30%

    def test_peak_drawdown_days_above(self):
        s = ser("2024-01-02", [22.0, 30.0, 18.0, 15.0])
        m = b.price_metrics(row(), s, None)
        self.assertAlmostEqual(m["peak_ret"], 0.5)
        self.assertEqual(m["peak_date"], s.dates[1])
        self.assertAlmostEqual(m["dd_peak"], 15.0 / 30.0 - 1)
        self.assertAlmostEqual(m["days_above"], 0.5)

    def test_first_bar_a_month_late_is_a_recycled_ticker(self):
        s = ser("2021-03-01", [25.0, 26.0])                     # 58 days after a 2021-01-02 listing (Cue Health style)
        m = b.price_metrics(row(list_date="2021-01-02"), s, None)
        self.assertTrue(m.get("_reused"))
        for k in ("since", "d1", "a_since", "dd_peak", "split_f"):
            self.assertNotIn(k, m)

    def test_second_listing_is_valued_at_todays_share_count(self):
        # SK hynix-style ADS: Nasdaq's count 7.29bn vs 4.86bn implied → implied, so Δ value follows the price
        r = row(issue_price=100.0, mcap_usd=4.666e11, last=96.0, deal_size_usd=26.5e9, list_date="2026-07-10",
                kind="second_listing")
        v = b.valuation(r, 1.0, {"shares_out": 7.289e9, "shares_offered": 0.265e9}, 1.0, 1.0, None, today="2026-10-20")
        self.assertEqual((v["val_src"], v.get("val_note")), ("approx", "second_listing"))
        self.assertAlmostEqual(v["val_ipo_usd"], 100.0 * 4.666e11 / 96.0)

    def test_late_first_bar_keeps_since_drops_day1(self):
        s = ser("2024-02-01", [25.0, 26.0])
        m = b.price_metrics(row(list_date="2024-01-02"), s, None)
        self.assertIn("since", m)
        self.assertNotIn("d1", m)
        self.assertEqual(m["_r"], {})

    def test_offer_unlike_the_first_price_blanks_offer_based_numbers(self):
        s = ser("2024-01-02", [2500.0, 2600.0])                                # offer 20 vs 2500 = 125x
        m = b.price_metrics(row(), s, None)
        self.assertNotIn("since", m)
        self.assertNotIn("d1", m)
        self.assertIn("a_since", m)                                            # first-close based survives
        self.assertIn("_why", m)

    def test_scanner_close_extends_stale_bars_unless_split_sized(self):
        s = ser("2024-01-02", [25.0, 30.0])
        m = b.price_metrics(row(last=36.0, last_asof="2024-02-01"), s, None)
        self.assertAlmostEqual(m["since"], 0.8)                                 # 36 / 20 − 1
        self.assertEqual(m["px_last"], "2024-02-01")
        self.assertEqual(m["peak_date"], "2024-02-01")
        m = b.price_metrics(row(last=3.0, last_asof="2024-02-01"), s, None)     # 10:1-sized jump: keep bars
        self.assertAlmostEqual(m["since"], 0.5)

    def test_first_index_is_the_first_bar_on_or_after_listing(self):
        s = ser("2023-12-29", [1.0, 2.0, 3.0])                                # 29 Dec, 1 Jan, 2 Jan
        self.assertEqual(b.first_index(s, "2024-01-02"), (2, False))
        self.assertEqual(b.first_index(ser("2024-01-05", [1.0]), "2024-01-02"), (0, False))   # 3 trading days: ok
        self.assertEqual(b.first_index(ser("2024-01-08", [1.0]), "2024-01-02")[1], True)      # 4: late
        self.assertEqual(b.first_index(ser("2023-12-20", [1.0]), "2024-01-02"), (None, False))

    def test_placeholder_bar_at_the_offer_before_listing_is_ignored(self):
        # NSE:RUNWALENTR: a bar at the offer (305) on 2026-10-01, the listing on 2026-10-05 closes at 301.45
        days = ["2026-10-01", "2026-10-05", "2026-10-06", "2026-10-07"]
        s = b.Series(days, [305.0, 301.45, 290.0, 299.0], [305.0, 301.45, 290.0, 299.0], 305.0)
        m = b.price_metrics(row(id="in:RUNWALENTR", cc="IN", list_date="2026-10-05", issue_price=305.0), s, None)
        self.assertAlmostEqual(m["d1"], 301.45 / 305.0 - 1)
        self.assertAlmostEqual(m["days_above"], 0.0)                           # the placeholder is not a session
        self.assertEqual(m["peak_date"], "2026-10-05")
        self.assertAlmostEqual(m["r1w"] if "r1w" in m else 0.0, 0.0)


class TestIndex(unittest.TestCase):
    def test_bench_from_the_close_before_listing_and_wealth_relative(self):
        bench = ser("2023-12-28", [100.0, 101.0, 102.0, 110.0])               # 28, 29 Dec, 1, 2 Jan
        self.assertAlmostEqual(b.bench_ret(bench, "2024-01-02", "2024-01-02"), 110.0 / 102.0 - 1)
        self.assertAlmostEqual(b.wealth_rel(0.5, 0.25), 0.2)
        self.assertIsNone(b.wealth_rel(None, 0.1))

    def test_price_metrics_vs_index(self):
        bench = ser("2023-12-29", [100.0] + [100.0 + k for k in range(1, 300)])
        s = ser("2024-01-02", [25.0] + [30.0] * 299)
        m = b.price_metrics(row(), s, bench)
        self.assertAlmostEqual(m["b_since"], bench.raw[-1] / bench.raw[1] - 1)    # 1 Jan = last close before
        self.assertAlmostEqual(m["x_since"], (1 + m["since"]) / (1 + m["b_since"]) - 1)
        self.assertAlmostEqual(m["x1y"], (1 + m["r1y"]) / (1 + m["_b"]["1y"]) - 1)

    def test_bench_key(self):
        self.assertEqual(b.bench_key(row(cc="KR", board="kosdaq")), "KOSDAQ")
        self.assertEqual(b.bench_key(row(cc="KR", board="kospi")), "KR")
        self.assertEqual(b.bench_key(row(cc="CN", board="star")), "STAR")
        self.assertEqual(b.bench_key(row(cc="CN", board="main")), "CN")


class TestValuation(unittest.TestCase):
    FIN = {"cur": "USD", "usd": 1.0, "fy": 2025, "fye": "2025-12-31", "yl": [2025, 2024, 2023, 2022],
           "y": {"rev": [400.0, 300.0, 200.0, 100.0]}, "t": {"rev": [450.0]}}

    def test_us_exact_value_and_ps(self):
        r = row(list_date="2024-03-01", issue_price=20.0, mcap_usd=6000.0, last=30.0, deal_size_usd=500.0)
        v = b.valuation(r, 1.0, {"shares_out": 180.0}, 1.0, 1.0, self.FIN)   # implied 200 shares: within 1.5x
        self.assertEqual(v["val_src"], "exact")
        self.assertEqual(v["val_ipo_usd"], 3600.0)
        self.assertEqual(v["val_chg"], 2400.0)
        self.assertEqual(v["fy_ipo"], 2023)                                    # FY2024 ends after 2024-03-01:
        self.assertAlmostEqual(v["ps_ipo"], 3600.0 / 200.0)                    # FY2023 is the last one before listing
        self.assertAlmostEqual(v["ps_now"], 6000.0 / 450.0)
        self.assertAlmostEqual(v["rev_x"], 450.0 / 200.0)
        self.assertAlmostEqual(v["_share_x"], (6000.0 / 30.0) / 180.0)

    def test_nasdaq_count_that_is_the_offering_is_not_exact(self):
        r = row(list_date="2024-03-01", issue_price=40.0, mcap_usd=20e9, last=40.0, deal_size_usd=868e6)
        v = b.valuation(r, 1.0, {"shares_out": 21.7e6, "shares_offered": 21.7e6}, 1.0, 1.0, None)  # Toast-style
        self.assertEqual(v["val_src"], "approx")
        self.assertTrue(v["_exact_rejected"])
        v = b.valuation(r, 1.0, {"shares_out": 500e6, "shares_offered": 21.7e6}, 1.0, 1.0, None)
        self.assertEqual((v["val_src"], v["val_ipo_usd"]), ("exact", 40.0 * 500e6))

    def test_impossible_value_at_ipo_is_dropped(self):
        # EJH-style: offer $4, f 5000 after reverse splits, a diluted share count -> $1.8 quadrillion
        r = row(issue_price=4.0, mcap_usd=9e6, last=0.1, deal_size_usd=8e6)
        v = b.valuation(r, 5000.0, None, 1.0, 1.0, None)
        self.assertNotIn("val_ipo_usd", v)
        self.assertIn("_val_rejected", v)
        v = b.valuation(row(issue_price=10.0, mcap_usd=2e9, last=10.0, deal_size_usd=4e9), 1.0, None, 1.0, 1.0,
                        None)                                                # value below the deal itself
        self.assertNotIn("val_ipo_usd", v)

    def test_approx_value_uses_the_split_factor_and_listing_fx(self):
        # India: offer 100 INR, f 0.5 (1:1 bonus), today 200 INR, mcap $1.2bn at 95 INR/$, 80 INR/$ at listing
        r = row(id="in:Y", cc="IN", board="main", currency="INR", issue_price=100.0, mcap_usd=1.2e9, last=200.0)
        v = b.valuation(r, 0.5, None, 80.0, 95.0, None)
        shares_now = 1.2e9 * 95.0 / 200.0
        self.assertEqual(v["val_src"], "approx")
        self.assertAlmostEqual(v["val_ipo_usd"], 100.0 * 0.5 * shares_now / 80.0)

    def test_non_positive_revenue_is_never_a_base(self):
        fin = dict(self.FIN, y={"rev": [400.0, 300.0, -5.0, 100.0]})
        v = b.valuation(row(list_date="2024-03-01", mcap_usd=6000.0, last=30.0, deal_size_usd=500.0), 1.0,
                        {"shares_out": 180.0}, 1.0, 1.0, fin)
        self.assertNotIn("ps_ipo", v)
        self.assertNotIn("rev_x", v)

    def test_fiscal_year_end_from_label(self):
        rec = {"fye": "2026-03-31", "fy": 2025}                                # ARM-style: FY2025 ends Mar-2026
        self.assertEqual(b.fy_end(rec, 2023), "2024-03-31")

    def test_institutional_scope(self):
        self.assertTrue(b.is_inst(row(), "ipo", None))
        self.assertFalse(b.is_inst(row(deal_size_usd=10e6), "ipo", None))
        self.assertFalse(b.is_inst(row(), "spac", None))
        self.assertTrue(b.is_inst(row(), "second_listing", None))             # A+H listings stay in (scope 10-20)
        self.assertFalse(b.is_inst(row(), "fpo", None))
        self.assertFalse(b.is_inst(row(deal_size_usd=None), "direct", 5e9))   # a direct listing raised nothing
        self.assertFalse(b.is_inst(row(cc="IN", board="sme"), "ipo", None))
        self.assertTrue(b.is_inst(row(deal_size_usd=None), "ipo", 5e9))       # no deal size: value test
        self.assertFalse(b.is_inst(row(deal_size_usd=None), "ipo", 50e6))

    def test_multiclass_nasdaq_count_falls_back_to_the_implied_value(self):
        # SpaceX-style: Nasdaq one class 7.38bn shares × $135 = $996bn; today's count at the offer = $1.83tn
        r = row(issue_price=135.0, mcap_usd=2.01e12, last=148.0, deal_size_usd=75e9)
        v = b.valuation(r, 1.0, {"shares_out": 7.38e9, "shares_offered": 0.55e9}, 1.0, 1.0, None)
        self.assertEqual(v["val_src"], "approx")
        self.assertAlmostEqual(v["val_ipo_usd"], 135.0 * 2.01e12 / 148.0)
        self.assertGreater(v["_multiclass"], 1.5)
        self.assertNotIn("_share_x", v)
        ok = b.valuation(row(issue_price=20.0, mcap_usd=6.6e9, last=30.0, deal_size_usd=500e6), 1.0,
                         {"shares_out": 200e6, "shares_offered": 25e6}, 1.0, 1.0, None)   # implied 1.1x: agree
        self.assertEqual((ok["val_src"], ok["val_ipo_usd"]), ("exact", 4e9))

    def test_multiclass_fallback_only_for_young_ipos(self):
        # SpaceX listed 4 months ago: the 1.84x gap is a missing share class -> implied value, val_note multiclass
        r = row(issue_price=135.0, mcap_usd=2.01e12, last=148.0, deal_size_usd=75e9, list_date="2026-06-12")
        v = b.valuation(r, 1.0, {"shares_out": 7.38e9, "shares_offered": 0.55e9}, 1.0, 1.0, None, today="2026-10-20")
        self.assertEqual((v["val_src"], v.get("val_note")), ("approx", "multiclass"))
        # Rivian-style, listed 5 years ago: 1.7x more shares today is dilution as likely as a class -> Nasdaq stands
        old = row(issue_price=78.0, mcap_usd=17.9e9, last=12.5, deal_size_usd=11.9e9, list_date="2021-11-10")
        v = b.valuation(old, 1.0, {"shares_out": 0.86e9, "shares_offered": 0.153e9}, 1.0, 1.0, None,
                        today="2026-10-20")
        self.assertEqual((v["val_src"], v.get("val_note")), ("exact", "shares_up"))
        self.assertAlmostEqual(v["val_ipo_usd"], 78.0 * 0.86e9)
        self.assertNotIn("_share_x", v)                       # ambiguous rows stay out of the dilution leg
        ejh = b.valuation(row(issue_price=4.0, mcap_usd=9e6, last=0.1, deal_size_usd=8e6), 5000.0,
                          {"shares_out": 37.5e6, "shares_offered": 2e6}, 1.0, 1.0, None)  # implied absurd
        self.assertEqual((ejh["val_src"], ejh["val_ipo_usd"]), ("exact", 150e6))
        vor = b.valuation(row(issue_price=18.0, mcap_usd=2.4e9, last=2.0, deal_size_usd=203e6), 1.0,
                          {"shares_out": 35.6e6, "shares_offered": 11.3e6}, 1.0, 1.0, None)  # 33x = dilution
        self.assertEqual(vor["val_src"], "exact")


RULES = [
    {"market": "India", "board": "Main Board and SME", "holder_class": "anchor_50pct_first", "period_days": 30,
     "from": "allotment", "share_pct": 50, "effective_from": "2022-04-01", "confidence": "high"},
    {"market": "India", "board": "Main Board and SME", "holder_class": "anchor_50pct_second", "period_days": 90,
     "from": "allotment", "share_pct": 50, "effective_from": "2022-04-01", "confidence": "high"},
    {"market": "India", "board": "Main Board", "holder_class": "non_promoter_pre_ipo_6m", "period_months": 6,
     "from": "allotment", "confidence": "high"},
    {"market": "India", "board": "Main Board", "holder_class": "promoter_excess_6m", "period_months": 6,
     "from": "allotment", "confidence": "medium"},
    {"market": "China", "board": "SZSE (ChiNext, Main); SSE not opened", "holder_class":
        "offline_lockup_issue_lt_cny1bn", "period_months": 6, "from": "listing", "share_pct": 10,
     "effective_from": "2026-04-24", "confidence": "high"},
    {"market": "China", "board": "SZSE (ChiNext, Main); SSE not opened", "holder_class":
        "offline_lockup_issue_cny1bn_to_10bn", "period_months": 6, "from": "listing", "share_pct": 40,
     "effective_from": "2026-04-24", "confidence": "high"},
    {"market": "Hong Kong", "board": "Main Board", "holder_class": "cornerstone_6m", "period_months": 6,
     "from": "listing", "confidence": "high"},
    {"market": "United States", "board": None, "holder_class": "underwriter_lockup_180d", "period_days": 180,
     "from": "prospectus_date", "confidence": "high"},
]


class TestLockups(unittest.TestCase):
    RIDX = b._rule_index(RULES)

    def test_india_anchors_from_allotment_two_sessions_before_listing(self):
        r = row(id="in:A", cc="IN", board="main", list_date="2026-10-23")   # Fri; allotment Wed 21st
        ev = b.rule_events(r, self.RIDX)
        self.assertEqual(ev[0]["date"], "2026-11-20")                       # 21 Oct + 30 days
        self.assertEqual(ev[1]["date"], "2027-01-19")                       # + 90 days
        self.assertEqual(ev[2]["event"], "Pre-IPO 6m + Promoter excess 6m")  # same day: merged
        self.assertEqual(ev[2]["conf"], "high")                              # the best confidence kept
        sme = b.rule_events(row(id="in:S", cc="IN", board="sme", list_date="2026-10-23"), self.RIDX)
        self.assertEqual(len(sme), 2)                                        # anchors only (Main-only rules skip)

    def test_india_anchor_rule_not_before_its_effective_date(self):
        ev = b.rule_events(row(id="in:O", cc="IN", board="main", list_date="2021-06-01"), self.RIDX)
        self.assertEqual([e["holder_class"] for e in ev], ["non_promoter_pre_ipo_6m"])

    def test_china_offline_tier_by_deal_size_szse_only(self):
        small = b.rule_events(row(id="cn:1", cc="CN", exchange="SZSE", board="chinext", list_date="2026-05-06",
                                  deal_size_lc=5e8), self.RIDX)
        big = b.rule_events(row(id="cn:2", cc="CN", exchange="SZSE", board="main", list_date="2026-05-06",
                                deal_size_lc=3e9), self.RIDX)
        sse = b.rule_events(row(id="cn:3", cc="CN", exchange="SSE", board="star", list_date="2026-05-06",
                                deal_size_lc=3e9), self.RIDX)
        self.assertEqual(small[0]["event"], "Offline 6m (10%)")
        self.assertEqual(big[0]["event"], "Offline 6m (40%)")
        self.assertEqual(sse, [])

    def test_us_nasdaq_dates_win_and_quiet_as_printed(self):
        ov = {"lockup_end": "2026-12-01", "lockup_days": 180, "quiet_end": "2026-07-11", "shares_offered": 100.0,
              "holder_shares": 25.0}
        f, ev = b.lockup_fields(row(list_date="2026-06-01"), ov, self.RIDX, "2026-10-20")
        self.assertEqual((f["lockup"], f["lockup_src"], f["lockup_ev"]), ("2026-12-01", "exact", "Lock-up 180d"))
        self.assertIsNone(f["lockup_conf"])
        self.assertEqual(f["quiet"], "2026-07-11")
        self.assertAlmostEqual(f["sec_pct"], 0.25)
        f2, _ = b.lockup_fields(row(list_date="2026-06-01"), None, self.RIDX, "2026-10-20")
        self.assertEqual((f2["lockup_src"], f2["lockup_conf"]), ("rule", "high"))

    def test_past_lockups_show_the_main_event(self):
        f, _ = b.lockup_fields(row(id="hk:1", cc="HK", board="main", list_date="2023-01-10"), None, self.RIDX,
                               "2026-10-20")
        self.assertEqual((f["lockup"], f["lockup_ev"]), ("2023-07-10", "Cornerstone 6m"))


def member(i, cc="US", year="2024", **kw):
    m = {"id": f"x:{i}", "cc": cc, "inst": True, "kind": "ipo", "list_date": f"{year}-03-0{1 + i % 5}",
         "sector": "Energy", "deal_size_usd": 100.0, "_r": {}, "_b": {}}
    m.update(kw)
    return m


class TestCohorts(unittest.TestCase):
    def test_stats_and_path(self):
        mem = [member(0, since=-0.5, d1=0.1, val_ipo_usd=10.0, val_now_usd=5.0, left_usd=10.0,
                      _r={"0": 0.1, "1y": -0.5}, _b={"0": 0.0, "1y": 0.1}),
               member(1, since=1.5, d1=0.3, val_ipo_usd=20.0, val_now_usd=50.0, left_usd=30.0,
                      _r={"0": 0.3, "1y": 1.5}, _b={"0": 0.01, "1y": 0.2}),
               member(2, since=0.2, d1=None, val_ipo_usd=30.0, val_now_usd=None, _r={}, _b={})]
        st = b.cohort_stats(mem)
        self.assertEqual(st["n"], 3)
        self.assertEqual(st["raised_usd"], 300.0)
        self.assertEqual((st["val_ipo_usd"], st["val_now_usd"], st["n_val"]), (30.0, 55.0, 2))   # paired set only
        self.assertAlmostEqual(st["pct_above"], 2 / 3)
        self.assertAlmostEqual(st["pct_broken"], 1 / 3)
        self.assertAlmostEqual(st["pct_double"], 1 / 3)
        self.assertAlmostEqual(st["med_d1"], 0.2)
        self.assertEqual(st["left_usd"], 40.0)
        p25, p50, p75, bp50, n = st["path"]["1y"]
        self.assertEqual(n, 2)
        self.assertAlmostEqual(p50, 0.5)
        self.assertAlmostEqual(bp50, 0.15)

    def test_cohort_keys_include_all_l12m_and_sector_arrays(self):
        rows = [member(i, year="2025") for i in range(b.SECTOR_MIN_N)] + [member(9, cc="IN", year="2026", inst=False)]
        coh, sec = b.cohorts(rows, "2026-10-20")
        self.assertIn("ALL|ALL|all", coh)
        self.assertIn("US|2025|inst", coh)
        self.assertIn("IN|L12M|all", coh)
        self.assertNotIn("IN|L12M|inst", coh)
        self.assertEqual(sec["US|2025|inst|Energy"][0], b.SECTOR_MIN_N)       # SECTOR_COLS[0] = n
        self.assertNotIn("IN|2026|all|Energy", sec)                           # under SECTOR_MIN_N: not a cohort


class TestBasketAndWindow(unittest.TestCase):
    def test_basket_enters_at_first_close_and_rebases(self):
        bench = ser("2024-01-01", [100.0 + k * 0.1 for k in range(60)])
        s1 = ser("2024-01-02", [10.0] * 4 + [11.0] * 30)
        m = member(0, list_date="2024-01-02", _i0=0)
        bk = b.basket_series([m], {"x:0": s1}, bench, "2024-01-01", "2024-02-16")
        self.assertEqual(bk["ipo"][0], 100.0)
        self.assertAlmostEqual(bk["ipo"][-1], 110.0)
        self.assertEqual(bk["index"][0], 100.0)
        self.assertEqual(len(bk["dates"]), len(bk["ipo"]))

    def test_window_state_bands(self):
        self.assertEqual(b.window_state(0.9, 5), "Hot")
        self.assertEqual(b.window_state(0.5, 5), "Open")
        self.assertEqual(b.window_state(0.3, 5), "Selective")
        self.assertEqual(b.window_state(0.1, 5), "Shut")
        self.assertEqual(b.window_state(0.9, 0), "Shut")
        self.assertIsNone(b.window_state(None, 5))
        self.assertEqual(b.window_state(0.1, 17, pace_pct=0.42), "Selective")   # deals still pricing: not Shut
        self.assertEqual(b.window_state(0.1, 2, pace_pct=0.1), "Shut")
        self.assertEqual(b.window_state(0.8, 5, pace_pct=0.3), "Open")          # Hot needs issuance

    def test_windows_rank_today_against_three_years(self):
        today = "2026-10-20"
        rows = []
        for k in range(36):                                                   # one listing a month for 3 years
            d = (dt.date(2023, 11, 15) + dt.timedelta(days=30 * k)).isoformat()
            rows.append(member(k, list_date=d, d1=0.05))
        for k in range(6):                                                    # a burst in the last 90 days
            d = (dt.date(2026, 8, 1) + dt.timedelta(days=10 * k)).isoformat()
            rows.append(member(100 + k, list_date=d, d1=0.4))
        w = b.windows(rows, {}, {}, today)["US"]
        self.assertEqual(w["state"], "Hot")
        self.assertGreater(w["pace_x"], 2)
        self.assertTrue(w["reasons"][0].startswith(("pace", "median day-1")))


class TestWriteAndCheck(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_compact_numbers_are_plain_json(self):
        s = b.dumps_compact({"rows": [["us:X", 1444000000, -0.534, 123456]]})
        self.assertIn("1.444e9", s)
        self.assertEqual(json.loads(s)["rows"][0][1], 1444000000)

    def test_sig_never_returns_nan_or_inf(self):
        self.assertIsNone(b.sig(float("nan")))
        self.assertIsNone(b.sig(float("inf")))
        self.assertEqual(b.sig(0.123456), 0.1235)
        self.assertEqual(b.sig(123456789), 123500000)

    def _env(self, rows):
        return {"as_of": "2026-10-20", "built_at": "x", "method": "m", "cols": list(b.COLS), "rows": rows,
                "derived": b.DERIVED, "bench": {},
                "bench_rule": b.BENCH_RULE, "cohorts": {}, "cohorts_sector": {"cols": [], "data": {}},
                "basket": {}, "window": {"US": {"state": "Open"}}, "supply": [], "stats": {}}

    def test_check_accepts_short_rows_and_flags_bad_enums_and_ids(self):
        hist = self.tmp / "h.json"
        hist.write_text(json.dumps({"cols": ["id"], "rows": [["us:X"], ["us:Y"]]}))
        out = self.tmp / "p.json"
        b.write_env(out, self._env([["us:X", "ipo", True, "ok", 0.1], ["us:Y", "ipo", False]]))
        self.assertEqual(b.check_file(out, hist, log=lambda m: None), 0)
        b.write_env(out, self._env([["us:X", "weird", True], ["us:Z", "ipo", True]]))
        msgs = []
        self.assertEqual(b.check_file(out, hist, log=msgs.append), 1)
        self.assertTrue(any("bad kind" in m for m in msgs))
        self.assertTrue(any("not in ipo_history" in m for m in msgs))

    def test_drop_col_keeps_rows_aligned_and_check_accepts_the_record(self):
        hist = self.tmp / "h.json"
        hist.write_text(json.dumps({"cols": ["id"], "rows": [["us:X"]]}))
        cells = [None] * len(b.COLS)
        cells[0], cells[1], cells[2], cells[3] = "us:X", "ipo", 1, "ok"
        cells[b.COLS.index("peak_date")] = "2024-01-02"
        cells[b.COLS.index("ps_ipo")] = 5.5
        env = self._env([b._trim(list(cells))])
        b.drop_col(env, "peak_date")
        self.assertNotIn("peak_date", env["cols"])
        self.assertEqual(env["rows"][0][env["cols"].index("ps_ipo")], 5.5)
        env["stats"] = {"dropped_cols": ["peak_date"]}
        out = self.tmp / "p.json"
        b.write_env(out, env)
        self.assertEqual(b.check_file(out, hist, log=lambda m: None), 0)

    def test_check_flags_too_many_significant_figures(self):
        hist = self.tmp / "h.json"
        hist.write_text(json.dumps({"cols": ["id"], "rows": [["us:X"]]}))
        out = self.tmp / "p.json"
        b.write_env(out, self._env([["us:X", "ipo", True, "ok", 0.123456]]))
        msgs = []
        self.assertEqual(b.check_file(out, hist, log=msgs.append), 1)
        self.assertTrue(any("significant" in m for m in msgs))


if __name__ == "__main__":
    unittest.main()
