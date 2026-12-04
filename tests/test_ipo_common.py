"""Locks down pipeline/ipo_common.py — the shared contract every IPO source lane builds on
(spec: state/briefs/ipo-monitor.md §5 ROW, §7 "ipo_common.py API").

REAL FUNCTIONS UNDER TEST: money/num/rng/date/dates_in/pct/chg_pct/currency_of, size_bucket,
derive_status/status_from_dates/next_event, new_row/validate_row, gics/is_spac_sic/is_spac_name,
tv_symbol/norm_exchange, flag, fx_per_usd/to_usd (table path only), Http (fake urlopen: gap,
retry, status carried, cache, encoding, gzip, budget), write/read_snapshot, append/read_history,
atomic_write_json. No network: FX_LIVE is forced off and urlopen is injected.

Sample strings are the ones the lane reports saw on the live sources (Nasdaq "$212,430,545",
InvestorGain "₹852.18 Cr", NSE "Rs.275 to Rs.289", JPX "1,416.2(OA219.9)" and
"Nov. 10, 2026 (Oct. 06, 2026)", AAStocks "HK$3,919.13", TWSE ROC "1150525", 38.co.kr
"70,400~90,500" / "983.98:1", NYSE epoch-ms 1791417600000 and its -62135596800000 sentinel).
"""
import datetime as dt
import gzip
import io
import json
import shutil
import sys
import tempfile
import unittest
import urllib.error
import email.message
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic  # noqa: E402

ic.FX_LIVE = False       # never hit TradingView from the tests


# --------------------------------------------------------------------------- parsers
class TestMoneyNum(unittest.TestCase):
    def test_spec_examples(self):
        cases = {
            "$212,430,545": 212430545.0,
            "₹852.18 Cr": 8521800000.0,
            "Rs.275 to Rs.289": 275.0,          # first amount of a range (rng() for bands)
            "1,416.2(OA219.9)": 1416.2,
            "HK$3,919.13": 3919.13,
        }
        for s, want in cases.items():
            self.assertEqual(ic.money(s), want, s)

    def test_indian_units_and_symbols(self):
        self.assertEqual(ic.money("Rs. 2,00,000"), 200000.0)          # Indian comma grouping
        self.assertEqual(ic.money("12 Lakh"), 1200000.0)
        self.assertEqual(ic.money("₹10507 Cr"), 1.0507e11)
        self.assertEqual(ic.money("(₹10507 Cr)"), 1.0507e11)          # parenthesised note, not negative
        self.assertEqual(ic.money("Rs 10,507 crore"), 1.0507e11)
        self.assertEqual(ic.money("₹14.9k"), 14900.0)

    def test_other_currencies_and_scales(self):
        self.assertEqual(ic.money("JPY 1,536"), 1536.0)
        self.assertEqual(ic.money("USD 45,000,000"), 45e6)
        self.assertEqual(ic.money("$45,000,000"), 45e6)
        self.assertEqual(ic.money("$26.5B"), 26.5e9)
        self.assertEqual(ic.money("1,416.2k (OA 219.9k)"), 1416200.0)   # JPX thousands of shares
        self.assertEqual(ic.money("201,091 백만"), 201091e6)             # KIND 공모금액 (백만원)
        self.assertEqual(ic.money("5.6万"), 56000.0)
        self.assertEqual(ic.money("NT$60.00"), 60.0)
        self.assertEqual(ic.money("€12.5 mn"), 12.5e6)

    def test_num_signs_percent_ratios(self):
        self.assertEqual(ic.num("+8.39%"), 8.39)
        self.assertEqual(ic.num("−32.5%"), -32.5)                        # unicode minus
        self.assertEqual(ic.num("-5.25%"), -5.25)
        self.assertEqual(ic.num("983.98:1"), 983.98)                     # 38.co.kr competition ratio
        self.assertEqual(ic.num("408:1"), 408.0)
        self.assertEqual(ic.num("2.5x"), 2.5)
        self.assertEqual(ic.num("13.31%"), 13.31)
        self.assertEqual(ic.num("3,750,000"), 3750000.0)
        self.assertEqual(ic.num("(1,234)"), -1234.0)
        self.assertEqual(ic.num(12), 12.0)
        self.assertEqual(ic.num(3.5), 3.5)

    def test_num_nulls(self):
        for s in (None, "", "—", "-", "N/A", "TBA", "tbd", "n.a.", float("nan"), True, "abc"):
            self.assertIsNone(ic.num(s), repr(s))
            self.assertIsNone(ic.money(s), repr(s))

    def test_rng(self):
        self.assertEqual(ic.rng("17.00-19.00"), (17.0, 19.0))
        self.assertEqual(ic.rng("₹258 - ₹271"), (258.0, 271.0))
        self.assertEqual(ic.rng("Rs.258 to Rs.271"), (258.0, 271.0))
        self.assertEqual(ic.rng("Rs. 258 to Rs. 272"), (258.0, 272.0))
        self.assertEqual(ic.rng("70,400~90,500"), (70400.0, 90500.0))
        self.assertEqual(ic.rng("35.3–38.8"), (35.3, 38.8))                 # en dash
        self.assertEqual(ic.rng("HK$35.3 - HK$38.8"), (35.3, 38.8))
        self.assertEqual(ic.rng("12.00"), (12.0, 12.0))
        self.assertEqual(ic.rng(14.0), (14.0, 14.0))
        self.assertEqual(ic.rng(["258", "271"]), (258.0, 271.0))
        self.assertEqual(ic.rng("10,000 - 15,000 Cr"), (1e11, 1.5e11))    # shared trailing scale
        self.assertEqual(ic.rng("TBA"), (None, None))
        self.assertEqual(ic.rng(None), (None, None))
        self.assertEqual(ic.rng(""), (None, None))

    def test_pct_and_chg_pct(self):
        self.assertEqual(ic.pct(85, 289), 29.41)                 # GMP ₹85 on a ₹289 band top
        self.assertEqual(ic.chg_pct(171, 167), 2.4)              # listed ₹171 vs issue ₹167
        self.assertEqual(ic.chg_pct("1,536", "1,200"), 28.0)
        self.assertIsNone(ic.pct(None, 5))
        self.assertIsNone(ic.pct(5, 0))
        self.assertIsNone(ic.chg_pct(5, None))

    def test_currency_of(self):
        self.assertEqual(ic.currency_of("HK$3,919.13"), "HKD")
        self.assertEqual(ic.currency_of("₹852.18 Cr"), "INR")
        self.assertEqual(ic.currency_of("Rs.275 to Rs.289"), "INR")
        self.assertEqual(ic.currency_of("$212,430,545"), "USD")
        self.assertEqual(ic.currency_of("1,536 JPY"), "JPY")
        self.assertEqual(ic.currency_of("70,400원"), "KRW")
        self.assertEqual(ic.currency_of("NT$60"), "TWD")
        self.assertIsNone(ic.currency_of("3,750,000"))
        self.assertIsNone(ic.currency_of(None))


class TestDates(unittest.TestCase):
    def test_spec_formats(self):
        self.assertEqual(ic.date("16-Oct-2026"), "2026-10-16")
        self.assertEqual(ic.date("25-SEP-2026"), "2026-09-25")
        self.assertEqual(ic.date("10/16/2026"), "2026-10-16")              # Nasdaq M/D/YYYY
        self.assertEqual(ic.date("17/10/2025"), "2025-10-17")              # HKEX dd/mm/yyyy, auto
        self.assertEqual(ic.date("Nov. 10, 2026 (Oct. 06, 2026)"), "2026-11-10")
        self.assertEqual(ic.dates_in("Nov. 10, 2026 (Oct. 06, 2026)"), ["2026-11-10", "2026-10-06"])
        self.assertEqual(ic.date("1150525"), "2026-05-25")                 # TWSE ROC yyymmdd
        self.assertEqual(ic.date(1150525), "2026-05-25")
        self.assertEqual(ic.date("115/05/25"), "2026-05-25")
        self.assertEqual(ic.date(1791417600000), "2026-10-08")             # NYSE price_dt epoch ms
        self.assertEqual(ic.date("1791417600000"), "2026-10-08")
        self.assertEqual(ic.date(1760313600), "2025-10-13")                # epoch seconds
        self.assertIsNone(ic.date(-62135596800000))                         # NYSE "no date" sentinel
        self.assertIsNone(ic.date("-62135596800000"))

    def test_iso_and_cjk(self):
        self.assertEqual(ic.date("2026-10-13"), "2026-10-13")
        self.assertEqual(ic.date("2026-10-13T00:00:00"), "2026-10-13")
        self.assertEqual(ic.date("2026/10/12"), "2026-10-12")               # AAStocks
        self.assertEqual(ic.date("2026.09.23"), "2026-09-23")               # 38.co.kr
        self.assertEqual(ic.date("20261016"), "2026-10-16")
        self.assertEqual(ic.date(20261016), "2026-10-16")
        self.assertEqual(ic.date("2026年11月10日"), "2026-11-10")
        self.assertEqual(ic.dates_in("2026-10-01 ~ 2026-10-08"), ["2026-10-01", "2026-10-08"])

    def test_text_wrapped_and_objects(self):
        self.assertEqual(ic.date("Updated as on 29-Sep-2026 19:00:00"), "2026-09-29")   # NSE activeCat
        self.assertEqual(ic.date("Mon, 12 Oct 2026 19:00:00 GMT"), "2026-10-12")
        self.assertEqual(ic.date("Oct 17, 2025"), "2025-10-17")                      # HKEX postingDate
        self.assertEqual(ic.date("October 16, 2026"), "2026-10-16")
        self.assertEqual(ic.date("16 Oct 2026"), "2026-10-16")
        self.assertEqual(ic.date("w/k of 10/13/2026"), "2026-10-13")                 # NYSE expected_dt_report
        self.assertEqual(ic.date("Week of 19 Oct 2026"), "2026-10-19")
        self.assertEqual(ic.date(dt.date(2026, 10, 13)), "2026-10-13")
        self.assertEqual(ic.date(dt.datetime(2026, 10, 13, 9, 30)), "2026-10-13")

    def test_dayfirst_flag_and_invalid(self):
        self.assertEqual(ic.date("05/06/2026"), "2026-05-06")
        self.assertEqual(ic.date("05/06/2026", dayfirst=True), "2026-06-05")
        for s in ("13/13/2026", "2026-02-30", "", None, "TBA", "—", "lot 55 · min ₹14.9k", "99/99/9999"):
            self.assertIsNone(ic.date(s), repr(s))


# --------------------------------------------------------------------------- rows
class TestRowHelpers(unittest.TestCase):
    def test_size_bucket(self):
        cases = {None: None, 0: None, -5: None, "abc": None, float("nan"): None,
                 10e6: "micro", 49.99e6: "micro", 50e6: "small", 249e6: "small", 250e6: "mid",
                 999e6: "mid", 1e9: "large", 4.9e9: "large", 5e9: "mega", 26.5e9: "mega"}
        for v, want in cases.items():
            self.assertEqual(ic.size_bucket(v), want, repr(v))
        self.assertEqual([b for b, _ in ic.SIZE_BUCKETS], ["micro", "small", "mid", "large", "mega"])

    def test_new_row_has_every_contract_key(self):
        r = ic.new_row()
        self.assertEqual(set(r), set(ic.ROW_KEYS))
        self.assertEqual(len(ic.ROW_KEYS), 41)          # the 40 v1 keys + name_en (v1.1)
        self.assertIsNone(r["name_en"])
        self.assertEqual(ic.ROW_KEYS.index("name_en"), ic.ROW_KEYS.index("name") + 1)
        self.assertEqual(set(r["dates"]), set(ic.DATE_KEYS))
        self.assertEqual(r["urls"], {"official": None, "tracker": None})
        self.assertEqual(r["lead_managers"], [])
        self.assertIs(r["shares_incl_shoe"], False)
        self.assertEqual(r["sector"], "Other")
        self.assertEqual(r["date_precision"], "tbd")
        self.assertTrue(r["updated"] and r["updated"][:4].isdigit())
        for bad in ("fair_value", "upside", "consensus", "rating"):
            self.assertNotIn(bad, r)

    def test_new_row_merges_and_rejects_typos(self):
        r = ic.new_row(id="in:X", name="X", dates={"open": "2026-10-13"}, urls={"official": "u"})
        self.assertEqual(r["dates"]["open"], "2026-10-13")
        self.assertIsNone(r["dates"]["list"])
        self.assertEqual(r["urls"], {"official": "u", "tracker": None})
        with self.assertRaises(TypeError):
            ic.new_row(tickr="X")
        with self.assertRaises(TypeError):
            ic.new_row(dates={"listing": "2026-10-13"})
        # fresh containers per call (no shared mutable defaults)
        a, b = ic.new_row(), ic.new_row()
        a["lead_managers"].append("x")
        self.assertEqual(b["lead_managers"], [])

    def test_validate_row(self):
        ok = ic.new_row(id="us:CTY", name="City Co", market="United States", status="open")
        self.assertEqual(ic.validate_row(ok), [])
        bad = ic.new_row(id="x", name="y", status="Expected", sector="Tech", market="Mars",
                         dates={"open": "13-Oct-2026"}, size_bucket="huge")
        bad["rating"] = "BUY"
        probs = " | ".join(ic.validate_row(bad))
        for frag in ("status", "sector", "market", "dates.open", "size_bucket", "forbidden field rating"):
            self.assertIn(frag, probs)
        self.assertIn("missing keys", ic.validate_row({"id": 1})[0])

    def test_name_en_is_an_optional_string(self):
        """v1.1: the English display name. A non-empty string or null; a row saved before the key
        existed (a snapshot row kept by stale_rows) is still valid without it."""
        row = ic.new_row(id="tw:7812", name="稜研科技*-創", name_en="TMYTEK", market="Taiwan", cc="TW",
                         status="listed")
        self.assertEqual(ic.validate_row(row), [])
        self.assertEqual(ic.validate_row(dict(row, name_en=None)), [])
        old = {k: v for k, v in row.items() if k != "name_en"}
        self.assertEqual(ic.validate_row(old), [])                       # optional: absent is fine
        self.assertEqual(ic.OPTIONAL_ROW_KEYS, ("name_en",))
        for bad in ("", "   ", 7, ["TMYTEK"], {"en": "x"}):
            probs = ic.validate_row(dict(row, name_en=bad))
            self.assertTrue(any(p.startswith("name_en=") for p in probs), repr(bad))
        # every other key is still required
        self.assertIn("missing keys ['ticker']", ic.validate_row({k: v for k, v in row.items() if k != "ticker"}))

    def test_derive_status_from_dates(self):
        T = "2026-10-13"

        def st(status=None, **dates):
            return ic.derive_status(ic.new_row(status=status, dates=dates), T)

        self.assertEqual(st(open="2026-10-13", close="2026-10-15"), "open")
        self.assertEqual(st(open="2026-10-10", close="2026-10-13"), "open")      # close day still open
        self.assertEqual(st(open="2026-10-08", close="2026-10-10"), "closed")
        self.assertEqual(st(open="2026-10-08", close="2026-10-10", allot="2026-10-13"), "allotted")
        self.assertEqual(st(close="2026-10-10", allot="2026-10-11", list="2026-10-13"), "listed")
        self.assertEqual(st(list="2026-09-01"), "listed")
        self.assertEqual(st(priced="2026-10-12"), "allotted")                    # US priced, trades next day
        self.assertEqual(st(open="2026-10-20", close="2026-10-22"), "approved")  # terms set, upcoming
        self.assertEqual(st(approved="2026-10-01"), "approved")
        self.assertEqual(st(filed="2026-09-01"), "filed")
        self.assertEqual(st(), "filed")                                          # nothing known: pipeline

    def test_derive_status_keeps_terminal_and_never_regresses(self):
        T = "2026-10-13"
        r = ic.new_row(status="listed")
        self.assertEqual(ic.derive_status(r, T), "listed")                        # a listed row stays listed
        r = ic.new_row(status="withdrawn", dates={"list": "2026-10-01"})
        self.assertEqual(ic.derive_status(r, T), "withdrawn")
        r = ic.new_row(status="postponed", dates={"open": "2026-10-01"})
        self.assertEqual(ic.derive_status(r, T), "postponed")
        r = ic.new_row(status="open", dates={"open": "2026-10-06", "close": "2026-10-08"})
        self.assertEqual(ic.derive_status(r, T), "closed")                        # stale tracker status advanced
        self.assertEqual(r["status"], "closed")                                   # written back
        r = ic.new_row(status="closed", dates={"open": "2026-10-13"})
        self.assertEqual(ic.derive_status(r, T), "closed")                        # dates never regress
        r = ic.new_row(status="allotted", dates={"list": "2026-10-20"})
        self.assertEqual(ic.derive_status(r, dt.date(2026, 10, 13)), "allotted")  # date object today

    def test_next_event(self):
        r = ic.new_row(dates={"open": "2026-10-13", "close": "2026-10-15", "allot": "2026-10-16",
                              "list": "2026-10-20"})
        self.assertEqual(ic.next_event(r, "2026-10-13"), {"what": "open", "date": "2026-10-13"})
        self.assertEqual(ic.next_event(r, "2026-10-14"), {"what": "close", "date": "2026-10-15"})
        self.assertEqual(ic.next_event(r, "2026-10-17"), {"what": "list", "date": "2026-10-20"})
        self.assertIsNone(ic.next_event(r, "2026-10-21"))
        r2 = ic.new_row(dates={"priced": "2026-10-16"})
        self.assertEqual(ic.next_event(r2, "2026-10-13"), {"what": "price", "date": "2026-10-16"})


# --------------------------------------------------------------------------- classification
class TestNegatedIpoQuestion(unittest.TestCase):
    """A market that pays when the IPO does NOT happen: the pre-IPO source leaves it out and build_ipo
    drops any that still arrives — both ask this one function."""

    def test_wording(self):
        for q in ("Will Anthropic not IPO by December 31, 2027?", "No IPO by December 31, 2027",
                  "OpenAI will never IPO", "Stripe won't IPO in 2026", "Stripe won\u2019t IPO in 2026",
                  "Will Discord not have an IPO by June?", "Will Stripe remain private through 2026?",
                  "Will Databricks still be private on Jan 1?", "Will Stripe fail to IPO in 2026?",
                  "Anthropic does not confirm an IPO before Jan 1, 2027?", "Will Shein not go public in 2026?",
                  "Will X IPO not happen before 2027?", "Not IPO by Dec 31"):
            self.assertTrue(ic.negated_ipo_question(q), q)
        for q in ("Will Anthropic IPO by November 15, 2026?", "Anthropic confirms an IPO before Nov 1, 2026?",
                  "Will Anthropic's IPO valuation be between $1.75T and $2.00T?",
                  "Will SpaceX have the highest IPO Market Cap 2026?", "Will OpenAI's IPO valuation be less than $1T?",
                  "Will Stripe IPO if not acquired first?", "Notion IPO by June?", "", None, 0):
            self.assertFalse(ic.negated_ipo_question(q), repr(q))
        self.assertTrue(ic.negated_ipo_question("December 31", "No IPO by December 31"))     # any of the texts
        self.assertFalse(ic.negated_ipo_question())


class TestClassification(unittest.TestCase):
    def test_tv_symbol_spec_examples(self):
        cases = [
            (("NASDAQ", "CTY"), "NASDAQ:CTY"), (("NASDAQ Global Select", "CTY"), "NASDAQ:CTY"),
            (("NYSE", "TRXB"), "NYSE:TRXB"), (("NYSE American", "TRT"), "AMEX:TRT"),
            (("NYSE Arca", "XYZ"), "AMEX:XYZ"), (("AMEX", "trt"), "AMEX:TRT"),
            (("NSE", "FUSIONCX"), "NSE:FUSIONCX"), (("NSE", "FUSIONCX-SM"), "NSE:FUSIONCX"),
            (("BSE", "FUSIONCX"), "BSE:FUSIONCX"),
            (("HKEX", "02636"), "HKEX:2636"), (("SEHK", "00700"), "HKEX:700"), ((None, "02636.HK"), "HKEX:2636"),
            (("TSE", "660A"), "TSE:660A"), ((None, "6600.T"), "TSE:6600"),
            (("TWSE", "7812"), "TWSE:7812"), (("TPEX", "7812"), "TPEX:7812"), ((None, "7812.TWO"), "TPEX:7812"),
            (("KRX", "005930"), "KRX:005930"), (("KOSDAQ", "5930"), "KRX:005930"), ((None, "005930.KS"), "KRX:005930"),
            (("SSE", "688981"), "SSE:688981"), ((None, "600000.SH"), "SSE:600000"),
            (("SZSE", "301660"), "SZSE:301660"), ((None, "001381.SZ"), "SZSE:001381"),
            (("LSE", "MTR"), "LSE:MTR"), (("ASX", "OWL"), "ASX:OWL"), ((None, "RELIANCE.NS"), "NSE:RELIANCE"),
        ]
        for (ex, code), want in cases:
            self.assertEqual(ic.tv_symbol(ex, code), want, (ex, code))

    def test_tv_symbol_unknowns(self):
        for ex, code in ((None, "CTY"), ("XYZ", "ABC"), ("HKEX", "ABC"), ("NASDAQ", ""),
                         ("NASDAQ", None), ("NASDAQ", "TBA"), ("NASDAQ", "-"), ("TSE", "ABCDE")):
            self.assertIsNone(ic.tv_symbol(ex, code), (ex, code))
        self.assertEqual(ic.norm_exchange("NASDAQ Capital Market"), "NASDAQ")
        self.assertEqual(ic.norm_exchange("nyse mkt"), "AMEX")
        self.assertIsNone(ic.norm_exchange(None))

    def test_gics_keywords(self):
        cases = {
            "Pharmaceuticals": "Health Care", "TRex Bio, Inc.": "Health Care",
            "Banks": "Financials", "Alpha Acquisition Corp II": "Financials",
            "Software & Services": "Information Technology", "Semiconductors": "Information Technology",
            "Knowledge Realty Trust REIT": "Real Estate",
            "Real Estate Investment Trust": "Real Estate",            # not Financials despite 'investment'
            "Hotels & Restaurants": "Consumer Discretionary", "Zhejiang Taotao Vehicles": "Consumer Discretionary",
            "Food & Beverages": "Consumer Staples", "Oil & Gas Exploration": "Energy",
            "Solar power producer": "Utilities", "Steel": "Materials", "Logistics": "Industrials",
            "Telecommunications": "Communication Services", "Transsion Holdings": "Other", "": "Other",
        }
        for text, want in cases.items():
            self.assertEqual(ic.gics(text=text), want, text)
        self.assertEqual(ic.gics(), "Other")
        # "IT" and "LED" are sector words only in capitals: the pronoun and the verb are not
        self.assertEqual(ic.gics(text="ABC IT Solutions Ltd"), "Information Technology")
        self.assertEqual(ic.gics(text="Bright LED Lighting"), "Information Technology")
        self.assertEqual(ic.gics(text="Our story: it is led by its founders."), "Other")
        self.assertEqual(ic.gics(text=["Fusion CX", "BPO services"]), "Other")

    def test_gics_sic_and_spac(self):
        cases = {6770: "Financials", 6798: "Real Estate", 3674: "Information Technology",
                 7372: "Information Technology", 2836: "Health Care", 8731: "Health Care",
                 4911: "Utilities", 4953: "Industrials", 1311: "Energy", 5812: "Consumer Discretionary",
                 2080: "Consumer Staples", 3711: "Consumer Discretionary", 4813: "Communication Services",
                 2821: "Materials", 6022: "Financials", "3674": "Information Technology"}
        for sic, want in cases.items():
            self.assertEqual(ic.gics(sic=sic), want, sic)
        self.assertEqual(ic.gics(sic=9995), "Other")
        self.assertEqual(ic.gics(sic="n/a", text="Banks"), "Financials")       # bad SIC falls to keywords
        self.assertTrue(ic.is_spac_sic(6770))
        self.assertTrue(ic.is_spac_sic("6770"))
        self.assertFalse(ic.is_spac_sic(6798))
        self.assertFalse(ic.is_spac_sic(None))
        self.assertTrue(ic.is_spac_name("Alpha Acquisition Corp II"))
        self.assertTrue(ic.is_spac_name("Beta Acquisition Co."))
        self.assertFalse(ic.is_spac_name("Transsion Holdings"))
        self.assertTrue(ic.is_reit_name("Knowledge Realty Trust REIT"))
        self.assertFalse(ic.is_reit_name("Fusion CX"))

    def test_gics_nyse_bucket_precedence(self):
        self.assertEqual(ic.gics(nyse_bucket="Technology"), "Information Technology")
        self.assertEqual(ic.gics(nyse_bucket="Healthcare", sic=7372), "Health Care")       # bucket beats SIC
        self.assertEqual(ic.gics(nyse_bucket="Consumer Goods"), "Consumer Staples")
        self.assertEqual(ic.gics(nyse_bucket="Consumer Goods", text="Beverages Inc"), "Consumer Staples")
        self.assertEqual(ic.gics(nyse_bucket="Consumer Goods", text="Apparel Group"), "Consumer Discretionary")
        self.assertEqual(ic.gics(nyse_bucket="Basic Materials"), "Materials")
        self.assertEqual(ic.gics(nyse_bucket="Nonsense", text="Banks"), "Financials")      # unknown bucket ignored
        self.assertEqual(ic.gics(nyse_bucket="Nonsense"), "Other")

    def test_flag_and_regions(self):
        self.assertEqual(ic.flag("IN"), "\U0001F1EE\U0001F1F3")
        self.assertEqual(ic.flag("UK"), "\U0001F1EC\U0001F1E7")
        self.assertEqual(ic.flag("us"), "\U0001F1FA\U0001F1F8")
        self.assertEqual(ic.flag(""), "")
        self.assertEqual(ic.flag("USA"), "")
        self.assertEqual(len(ic.MARKET_CC), 22)
        self.assertEqual(ic.cc_of("Korea"), "KR")
        self.assertEqual(ic.market_of("GB"), "UK")
        self.assertEqual(ic.market_of("hk"), "Hong Kong")
        self.assertEqual(ic.CC_CCY["TW"], "TWD")
        self.assertEqual(ic.EXCH_CC["TPEX"], "TW")


# --------------------------------------------------------------------------- FX (table path only)
class TestFx(unittest.TestCase):
    def setUp(self):
        ic.FX_LIVE = False
        ic.reset_fx_cache()

    def test_table_fallback_and_note(self):
        self.assertEqual(ic.fx_per_usd("INR"), 95.0)       # table re-set 2026-10-13 (was 84: 12% stale)
        self.assertEqual(ic.fx_per_usd("inr"), 95.0)
        self.assertEqual(ic.fx_per_usd("HKD"), 7.8)
        self.assertEqual(ic.fx_per_usd("KRW"), 1340.0)
        self.assertEqual((ic.FX_FALLBACK["JPY"], ic.FX_FALLBACK["CNY"]), (158.0, 6.7))
        self.assertEqual(ic.FX_FALLBACK_ASOF, "2026-10-13")
        self.assertEqual(ic.fx_per_usd("USD"), 1.0)
        self.assertEqual(ic.fx_per_usd(None), 1.0)
        self.assertEqual(ic.fx_per_usd("GBX"), 78.0)
        self.assertEqual(ic.FX_USED["INR"], "table")
        self.assertIn("table fallback", ic.FX_NOTE)
        self.assertIn("INR 95", ic.FX_NOTE)
        self.assertNotIn("live", ic.FX_NOTE)
        self.assertEqual(set(ic.FX_FALLBACK), {"USD", "INR", "HKD", "JPY", "TWD", "KRW", "CNY", "GBP",
                                               "EUR", "AUD", "SGD"})

    def test_unknown_currency_and_to_usd(self):
        self.assertIsNone(ic.fx_per_usd("XXX"))
        self.assertEqual(ic.FX_USED["XXX"], "missing")
        self.assertIn("missing: XXX", ic.FX_NOTE)
        self.assertEqual(ic.to_usd(950, "INR"), 10.0)
        self.assertEqual(ic.to_usd("₹9,500", "INR"), 100.0)
        self.assertAlmostEqual(ic.to_usd(3919.13, "HKD"), 502.45256, places=4)
        self.assertEqual(ic.to_usd(5, "USD"), 5.0)
        self.assertIsNone(ic.to_usd(None, "INR"))
        self.assertIsNone(ic.to_usd(5, "XXX"))

    def test_live_result_of_one_is_not_trusted(self):
        # common._live_fx returns 1.0 (with a warning) when TradingView has no cross: that must
        # never become the rate for a non-USD currency.
        orig = ic._LIVE_FX_FN
        try:
            ic._LIVE_FX_FN = lambda c: 1.0
            ic.FX_LIVE = True
            self.assertEqual(ic.fx_per_usd("JPY"), ic.FX_FALLBACK["JPY"])
            self.assertEqual(ic.FX_USED["JPY"], "table")
            ic.reset_fx_cache()
            ic._LIVE_FX_FN = lambda c: 95.76
            self.assertEqual(ic.fx_per_usd("INR"), 95.76)
            self.assertEqual(ic.FX_USED["INR"], "live")
            self.assertIn("live (TradingView FX_IDC): INR 95.76", ic.FX_NOTE)
            ic.reset_fx_cache()

            def boom(c):
                raise OSError("no network")
            ic._LIVE_FX_FN = boom
            self.assertEqual(ic.fx_per_usd("HKD"), 7.8)                  # transport error -> table
        finally:
            ic._LIVE_FX_FN = orig
            ic.FX_LIVE = False
            ic.reset_fx_cache()


# --------------------------------------------------------------------------- Http (fake transport)
class _FakeReply:
    def __init__(self, status=200, body=b"", headers=None):
        self.status = status
        self._body = body
        self.headers = email.message.Message()
        for k, v in (headers or {"Content-Type": "text/html; charset=utf-8"}).items():
            self.headers[k] = v

    def read(self):
        return self._body

    def getcode(self):
        return self.status

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def _http_error(code, body=b"", headers=None):
    h = email.message.Message()
    for k, v in (headers or {"Content-Type": "text/plain"}).items():
        h[k] = v
    return urllib.error.HTTPError("http://x", code, "err", h, io.BytesIO(body))


class _FakeTransport:
    """Queue of outcomes: a _FakeReply is returned, an Exception instance is raised."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = []

    def __call__(self, req, timeout=None, context=None):
        self.calls.append((req, timeout))
        out = self.outcomes.pop(0) if self.outcomes else _FakeReply()
        if isinstance(out, Exception):
            raise out
        return out


class TestHttp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ipo_common_http_")
        self.orig_dir = ic.IPO_DIR
        ic.set_data_dir(self.tmp)
        self.sleeps = []

    def tearDown(self):
        ic.set_data_dir(self.orig_dir)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _http(self, *outcomes, **kw):
        tr = _FakeTransport(*outcomes)
        h = ic.Http(sleep=self.sleeps.append, urlopen=tr, **kw)
        return h, tr

    def test_get_defaults_ua_params_and_status(self):
        h, tr = self._http(_FakeReply(200, b"<html>hi</html>"))
        r = h.get("https://api.nasdaq.com/api/ipo/calendar", params={"date": "2026-10"})
        self.assertEqual(r.status, 200)
        self.assertTrue(r.ok)
        self.assertEqual(r.text, "<html>hi</html>")
        self.assertFalse(r.from_cache)
        req, timeout = tr.calls[0]
        self.assertEqual(req.full_url, "https://api.nasdaq.com/api/ipo/calendar?date=2026-10")
        self.assertEqual(req.get_header("User-agent"), ic.UA_BROWSER)
        self.assertEqual(timeout, 25)
        self.assertEqual(h.n_requests, 1)
        self.assertEqual(self.sleeps, [])

    def test_sec_ua_override_is_case_insensitive(self):
        h, tr = self._http()
        h.get("https://www.sec.gov/Archives/edgar/daily-index/form.20261013.idx",
              headers={"user-agent": ic.UA_SEC})
        req = tr.calls[0][0]
        self.assertEqual(req.get_header("User-agent"), ic.UA_SEC)
        self.assertIn("TradingCockpit/1.0", ic.UA_SEC)
        self.assertTrue(ic.UA_BROWSER.startswith("Mozilla/5.0"))

    def test_per_host_gap(self):
        h, tr = self._http(min_gap_s=1.5)
        h.get("https://www.38.co.kr/html/fund/index.htm?o=k")
        h.get("https://www.38.co.kr/html/fund/index.htm?o=r1")   # same host -> wait ~1.5 s
        h.get("https://www.jpx.co.jp/english/listing/stocks/new/index.html")  # new host -> no wait
        self.assertEqual(len(self.sleeps), 1)
        self.assertGreater(self.sleeps[0], 1.3)
        self.assertLessEqual(self.sleeps[0], 1.5)
        self.assertEqual(h.n_requests, 3)

    def test_http_error_status_is_carried_not_raised(self):
        h, _ = self._http(_http_error(404, b"not found"))
        r = h.get("https://example.test/missing")
        self.assertEqual(r.status, 404)
        self.assertFalse(r.ok)
        self.assertEqual(r.text, "not found")
        self.assertEqual(h.n_requests, 1)
        h2, _ = self._http(_http_error(403, b"blocked"))
        self.assertEqual(h2.get("https://example.test/akamai").status, 403)

    def test_5xx_retried_once_then_carried(self):
        h, _ = self._http(_http_error(503, b"busy"), _FakeReply(200, b"ok"))
        r = h.get("https://example.test/flaky")
        self.assertEqual((r.status, r.text), (200, "ok"))
        self.assertEqual(h.n_requests, 2)
        self.assertEqual(self.sleeps, [2.0])                     # the retry backoff, no host gap yet
        h2, _ = self._http(_http_error(500), _http_error(502, b"still down"))
        r2 = h2.get("https://example.test/down")
        self.assertEqual(r2.status, 502)                         # second 5xx is carried, never raised
        self.assertEqual(h2.n_requests, 2)

    def test_transport_failure_raises_only_after_retry(self):
        h, _ = self._http(urllib.error.URLError("dns"), _FakeReply(200, b"ok"))
        self.assertEqual(h.get("https://example.test/a").status, 200)
        self.assertEqual(h.n_requests, 2)
        h2, _ = self._http(TimeoutError("t/o"), urllib.error.URLError("reset"))
        with self.assertRaises(ic.IpoFetchError):
            h2.get("https://example.test/b")
        self.assertEqual(h2.n_requests, 2)
        self.assertTrue(any(rec.get("error") for rec in h2.log))

    def test_budget_guard(self):
        h, _ = self._http(max_requests=1)
        h.get("https://example.test/one")
        with self.assertRaises(ic.IpoFetchError):
            h.get("https://example.test/two")
        self.assertEqual(h.n_requests, 1)

    def test_post_json_and_post_form(self):
        h, tr = self._http(_FakeReply(200, b'{"ok":true}', {"Content-Type": "application/json"}))
        r = h.post_json("https://api.hyperliquid.xyz/info", {"type": "perpDexs"})
        self.assertEqual(r.json(), {"ok": True})
        req = tr.calls[0][0]
        self.assertEqual(req.get_method(), "POST")
        self.assertEqual(json.loads(req.data), {"type": "perpDexs"})
        self.assertEqual(req.get_header("Content-type"), "application/json")
        h2, tr2 = self._http()
        h2.post_form("https://kind.krx.co.kr/listinvstg/pubofrprogcom.do",
                     {"method": "searchPubofrProgComSub", "pageIndex": 1})
        req2 = tr2.calls[0][0]
        self.assertEqual(req2.data, b"method=searchPubofrProgComSub&pageIndex=1")
        self.assertEqual(req2.get_header("Content-type"), "application/x-www-form-urlencoded")

    def test_encoding_euc_kr_explicit_header_and_meta(self):
        body = "엘리스그룹 70,400~90,500".encode("euc-kr")
        h, _ = self._http(_FakeReply(200, body, {"Content-Type": "text/html"}))
        self.assertEqual(h.get("https://www.38.co.kr/x", encoding="euc-kr").text, "엘리스그룹 70,400~90,500")
        h2, _ = self._http(_FakeReply(200, body, {"Content-Type": "text/html; charset=euc-kr"}))
        self.assertEqual(h2.get("https://www.38.co.kr/y").text, "엘리스그룹 70,400~90,500")
        meta_body = b'<html><head><meta charset="euc-kr"></head>' + body
        h3, _ = self._http(_FakeReply(200, meta_body, {"Content-Type": "text/html"}))
        self.assertIn("엘리스그룹", h3.get("https://www.38.co.kr/z").text)
        h4, _ = self._http(_FakeReply(200, b"\xff\xfe junk", {"Content-Type": "text/html"}))
        self.assertIsInstance(h4.get("https://example.test/bin").text, str)   # never raises on bytes

    def test_gzip_body_and_bom_json(self):
        gz = gzip.compress(b'\xef\xbb\xbf{"genDate":"1760292000000","app":[]}')
        h, _ = self._http(_FakeReply(200, gz, {"Content-Type": "application/json",
                                               "Content-Encoding": "gzip"}))
        r = h.get("https://www1.hkexnews.hk/ncms/json/eds/appactive_app_sehk_e.json")
        self.assertEqual(r.json()["genDate"], "1760292000000")
        self.assertEqual(ic.date(r.json()["genDate"]), "2025-10-12")
        h2, _ = self._http(_FakeReply(200, b"<html>", {"Content-Type": "text/html"}))
        r2 = h2.get("https://example.test/notjson")
        self.assertEqual(r2.json(default=None), None)
        with self.assertRaises(ValueError):
            r2.json()

    def test_raw_cache_ttl_and_offline(self):
        h, tr = self._http(_FakeReply(200, b'{"a":1}', {"Content-Type": "application/json"}))
        cache = ("nasdaq", "calendar-2026-10", "json")
        r1 = h.get("https://api.nasdaq.com/api/ipo/calendar?date=2026-10", cache=cache, ttl_h=12)
        self.assertFalse(r1.from_cache)
        day = dt.date.today().strftime("%Y%m%d")
        p = Path(self.tmp) / "raw" / "nasdaq" / day / "calendar-2026-10.json"
        self.assertTrue(p.exists())
        self.assertTrue(p.with_name(p.name + ".meta.json").exists())
        self.assertEqual(json.loads(p.read_text()), {"a": 1})
        r2 = h.get("https://api.nasdaq.com/api/ipo/calendar?date=2026-10", cache=cache, ttl_h=12)
        self.assertTrue(r2.from_cache)
        self.assertEqual(r2.json(), {"a": 1})
        self.assertEqual(r2.status, 200)
        self.assertEqual(h.n_requests, 1)                         # served from disk
        # ttl_h=None -> always re-fetch but still archive
        h.get("https://api.nasdaq.com/api/ipo/calendar?date=2026-10", cache=cache)
        self.assertEqual(h.n_requests, 2)
        # offline: newest archived copy, no network; miss -> IpoFetchError
        off = ic.Http(offline=True, sleep=self.sleeps.append, urlopen=_FakeTransport())
        self.assertTrue(off.get("https://api.nasdaq.com/x", cache=cache).from_cache)
        with self.assertRaises(ic.IpoFetchError):
            off.get("https://api.nasdaq.com/x", cache=("nasdaq", "other", "json"))
        self.assertEqual(off.n_requests, 0)
        # error replies are never cached
        h5, _ = self._http(_http_error(500), _http_error(500))
        h5.get("https://example.test/e", cache=("t", "e", "html"), ttl_h=1)
        self.assertFalse((Path(self.tmp) / "raw" / "t" / day / "e.html").exists())


# --------------------------------------------------------------------------- storage
class TestStorage(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="ipo_common_store_")
        self.orig_dir = ic.IPO_DIR
        ic.set_data_dir(self.tmp)

    def tearDown(self):
        ic.set_data_dir(self.orig_dir)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_atomic_write_json(self):
        p = Path(self.tmp) / "sub" / "x.json"
        ic.atomic_write_json(p, {"b": 1, "d": dt.date(2026, 10, 13), "s": {"z", "a"}})
        self.assertEqual(json.loads(p.read_text()), {"b": 1, "d": "2026-10-13", "s": ["a", "z"]})
        self.assertEqual([q.name for q in p.parent.iterdir()], ["x.json"])     # no tmp left behind
        with self.assertRaises(ValueError):                                    # NaN refused ...
            ic.atomic_write_json(p, {"v": float("nan")})
        self.assertEqual(json.loads(p.read_text())["b"], 1)                     # ... old file intact
        self.assertEqual([q.name for q in p.parent.iterdir()], ["x.json"])
        with self.assertRaises(TypeError):
            ic.atomic_write_json(p, {"v": object()})

    def test_snapshot_round_trip(self):
        rows = [ic.new_row(id="in:A", name="A", status="open"), ic.new_row(id="in:B", name="B", status="closed")]
        path = ic.write_snapshot("nse", rows, "ok")
        self.assertEqual(path, Path(self.tmp) / "nse.json")
        snap = ic.read_snapshot("nse")
        self.assertEqual(snap["status"], "ok")
        self.assertIsNone(snap["error"])
        self.assertEqual(snap["n"], 2)
        self.assertEqual([r["id"] for r in snap["rows"]], ["in:A", "in:B"])
        self.assertEqual(snap["rows"][0], rows[0])
        self.assertLess(snap["age_days"], 0.01)
        self.assertIsNone(ic.read_snapshot("never_written"))

    def test_stale_snapshot_rejected(self):
        ic.write_snapshot("jpx", [ic.new_row(id="jp:660A", name="R")], "ok")
        p = Path(self.tmp) / "jpx.json"
        obj = json.loads(p.read_text())
        obj["fetched_at"] = (dt.datetime.now().astimezone() - dt.timedelta(days=5)).isoformat(timespec="seconds")
        p.write_text(json.dumps(obj))
        self.assertIsNone(ic.read_snapshot("jpx"))                        # default 3 d
        self.assertIsNone(ic.read_snapshot("jpx", max_age_days=4))
        got = ic.read_snapshot("jpx", max_age_days=None)
        self.assertEqual(len(got["rows"]), 1)
        self.assertAlmostEqual(got["age_days"], 5.0, places=2)
        self.assertEqual(len(ic.read_snapshot("jpx", max_age_days=6)["rows"]), 1)
        obj.pop("fetched_at")
        p.write_text(json.dumps(obj))
        self.assertIsNone(ic.read_snapshot("jpx"))                        # undated = untrusted
        p.write_text("{not json")
        self.assertIsNone(ic.read_snapshot("jpx", max_age_days=None))

    def test_failed_write_keeps_previous_rows(self):
        ic.write_snapshot("nse", [ic.new_row(id="in:A", name="A")], "ok")
        first = json.loads((Path(self.tmp) / "nse.json").read_text())
        ic.write_snapshot("nse", [], "failed", error="Akamai 403")
        snap = ic.read_snapshot("nse")
        self.assertEqual(snap["status"], "failed")
        self.assertEqual(snap["error"], "Akamai 403")
        self.assertEqual(len(snap["rows"]), 1)                            # rows survived
        self.assertEqual(snap["fetched_at"], first["fetched_at"])         # aged from the real fetch
        self.assertTrue(snap["failed_at"])
        ic.write_snapshot("nse", [ic.new_row(id="in:C", name="C")], "ok")
        self.assertEqual([r["id"] for r in ic.read_snapshot("nse")["rows"]], ["in:C"])
        ic.write_snapshot("fresh", [], "failed", error="first run")       # nothing to keep
        self.assertEqual(ic.read_snapshot("fresh")["rows"], [])

    def test_history_append_and_read(self):
        ic.append_history("investorgain", {"FUSIONCX": 85}, day="2026-10-11")
        ic.append_history("investorgain", {"FUSIONCX": 90}, day="2026-10-12")
        ic.append_history("investorgain", {"FUSIONCX": 92}, day="2026-10-12")   # same day replaces
        self.assertTrue((Path(self.tmp) / "history" / "investorgain" / "20261012.json").exists())
        hist = ic.read_history("investorgain")
        self.assertEqual(hist, [("2026-10-11", {"FUSIONCX": 85}), ("2026-10-12", {"FUSIONCX": 92})])
        self.assertEqual(ic.read_history("investorgain", days=1), [("2026-10-12", {"FUSIONCX": 92})])
        self.assertEqual(ic.read_history("nothing"), [])


# --------------------------------------------------------------------------- review hardening (2026-10-13)
class TestScaleWords(unittest.TestCase):
    """Units the first table missed: 百万 was read as 1 (JPY 1,234百万 -> 1,234), 조 / 만 / 兆 / MM too."""

    def test_cjk_and_hangul_scales(self):
        self.assertEqual(ic.num("1,234百万"), 1_234_000_000.0)          # 百万 = 1e6, not a bare number
        self.assertEqual(ic.money("1,234 百万円"), 1_234_000_000.0)
        self.assertEqual(ic.num("5,000百萬"), 5_000_000_000.0)
        self.assertEqual(ic.num("3千万"), 30_000_000.0)                 # 千万 before 千
        self.assertEqual(ic.num("3천만"), 30_000_000.0)
        self.assertEqual(ic.num("3천"), 3_000.0)
        self.assertEqual(ic.num("5만"), 50_000.0)
        self.assertEqual(ic.num("1.5兆"), 1.5e12)
        self.assertEqual(ic.num("2조"), 2e12)
        self.assertEqual(ic.num("41,235백만원"), 41_235_000_000.0)      # unchanged: Korea's 백만원 column
        self.assertEqual(ic.num("2,423.95万"), 24_239_500.0)            # unchanged: Eastmoney 万股
        self.assertEqual(ic.num("5.2亿元"), 520_000_000.0)

    def test_compound_cjk_amounts_are_summed(self):
        self.assertEqual(ic.num("3億5,000万円"), 350_000_000.0)
        self.assertEqual(ic.num("1조 2,000억"), 1.2e12)
        self.assertEqual(ic.num("12 億 3,456 万"), 1_234_560_000.0)
        self.assertEqual(ic.num("1万2千"), 12_000.0)
        self.assertEqual(ic.num("1億 20,000万"), 100_000_000.0)         # 20,000万 is not below 億: a new amount
        self.assertEqual(ic.num("3億 5"), 300_000_000.0)                # a bare number never joins
        self.assertEqual(ic.rng("17,000~18,500"), (17000.0, 18500.0))   # ranges untouched

    def test_latin_mm_and_spec_strings_unchanged(self):
        self.assertEqual(ic.money("$150MM"), 150_000_000.0)
        self.assertEqual(ic.num("1.2 MM"), 1_200_000.0)
        self.assertEqual(ic.money("₹852.18 Cr"), 8_521_800_000.0)       # Cr = 1e7
        self.assertEqual(ic.money("12 Lakh"), 1_200_000.0)
        self.assertEqual(ic.num("15 thous. shares"), 15_000.0)
        self.assertEqual(ic.money("1,416.2(OA219.9)"), 1416.2)
        self.assertEqual(ic.money("Rs.275 to Rs.289"), 275.0)           # "to" is not a trillion


class TestDateEdges(unittest.TestCase):
    def test_month_name_spacing(self):
        self.assertEqual(ic.date("Oct.17, 2025"), "2025-10-17")
        self.assertEqual(ic.date("October 17,2025"), "2025-10-17")
        self.assertEqual(ic.date("Jun.5,2026"), "2026-06-05")
        self.assertEqual(ic.date("Tue Oct 13 2026"), "2026-10-13")
        self.assertEqual(ic.dates_in("Nov. 10, 2026 (Oct. 06, 2026)"), ["2026-11-10", "2026-10-06"])

    def test_words_that_only_start_like_a_month_are_not_dates(self):
        for s in ("Deco 5, 2026", "Junk 5, 2026", "Mart 5, 2026", "16 Octopus 2026", "Mayor 5, 2026"):
            self.assertIsNone(ic.date(s), s)
        self.assertEqual(ic.date("7 Sept 2026"), "2026-09-07")
        self.assertEqual(ic.date("16 Octob 2026"), "2026-10-16")        # a prefix of the full name is fine
        self.assertEqual(ic.date("25-SEP-2026"), "2026-09-25")

    def test_no_day_is_invented(self):
        for s in ("Mar 2027", "Q4 2026", "15-Oct", "12-Oct 23:37", "16-Oct-26", "3.5 Mar 2026", "31/02/2026",
                  "2026-13-45", "TBA"):
            self.assertIsNone(ic.date(s), s)                            # year-less / month-only / impossible
        self.assertIsNone(ic._as_day("2026-13-45"))                     # shaped like a day, not a day
        self.assertEqual(ic._as_day("2026-10-16T00:00:00+08:00"), "2026-10-16")

    def test_roc_with_cjk_separators(self):
        self.assertEqual(ic.date("115年10月16日"), "2026-10-16")
        self.assertEqual(ic.date("民國115年5月25日"), "2026-05-25")
        self.assertEqual(ic.date("2026年11月10日"), "2026-11-10")        # the western form still wins its own shape

    def test_status_around_today_ignores_impossible_dates(self):
        r = ic.new_row(dates={"list": "2026-13-45"})
        self.assertEqual(ic.derive_status(r, "2026-12-31"), "filed")    # was "listed": '2026-13-45' <= '2026-12-31'


class TestTvSymbolEdges(unittest.TestCase):
    def test_hkex_leading_zeros_and_empty_codes(self):
        self.assertEqual(ic.tv_symbol("HKEX", "02636"), "HKEX:2636")
        self.assertEqual(ic.tv_symbol("HKEX", "00700"), "HKEX:700")
        self.assertEqual(ic.tv_symbol(None, "02636.HK"), "HKEX:2636")
        self.assertIsNone(ic.tv_symbol("HKEX", "00000"))                # was "HKEX:0"
        self.assertIsNone(ic.tv_symbol("HKEX", "0"))

    def test_tse_alphanumeric_codes(self):
        self.assertEqual(ic.tv_symbol("TSE", "660A"), "TSE:660A")
        self.assertEqual(ic.tv_symbol("JPX", "285a"), "TSE:285A")
        self.assertIsNone(ic.tv_symbol("TSE", "A660"))                  # a letter never leads
        self.assertIsNone(ic.tv_symbol("TSE", "66000"))

    def test_nse_symbols_use_underscores_on_tradingview(self):
        self.assertEqual(ic.tv_symbol("NSE", "M&M"), "NSE:M_M")
        self.assertEqual(ic.tv_symbol("NSE", "BAJAJ-AUTO"), "NSE:BAJAJ_AUTO")
        self.assertEqual(ic.tv_symbol("NSE", "J&KBANK-EQ"), "NSE:J_KBANK")     # series suffix first
        self.assertEqual(ic.tv_symbol("NSE", "LOANFRONT-SM"), "NSE:LOANFRONT")

    def test_yahoo_suffix_never_overrides_a_given_exchange(self):
        self.assertEqual(ic.tv_symbol("NYSE", "X.T"), "NYSE:X.T")       # was "NYSE:X": a Tokyo suffix on a US ticker
        self.assertEqual(ic.tv_symbol("NASDAQ", "ABC.L"), "NASDAQ:ABC.L")
        self.assertEqual(ic.tv_symbol("NYSE", "HYAC.U"), "NYSE:HYAC.U")
        self.assertEqual(ic.tv_symbol("TSE", "660A.T"), "TSE:660A")     # same venue: stripped
        self.assertEqual(ic.tv_symbol("TPEX", "6990.TWO"), "TPEX:6990")
        self.assertEqual(ic.tv_symbol("TWSE", "6990.TWO"), "TWSE:6990")  # same country: the given exchange stands
        self.assertEqual(ic.tv_symbol(None, "001381.SZ"), "SZSE:001381")


class TestValidateRowStrict(unittest.TestCase):
    def good(self, **kw):
        base = dict(id="in:HDFIRE", name="HD Fire Protect", ticker="HDFIRE", tv_symbol="NSE:HDFIRE", market="India",
                    cc="IN", exchange="NSE", board="main", currency="INR", status="open", price_lo=258.0,
                    price_hi=271.0, shares_offered=26_284_500, lot_size=55, sources=["nse"],
                    dates={"open": "2026-10-13", "close": "2026-10-15"})
        base.update(kw)
        return ic.new_row(**base)

    def problems(self, **kw):
        return " | ".join(ic.validate_row(self.good(**kw)))

    def test_a_real_row_passes(self):
        self.assertEqual(ic.validate_row(self.good()), [])

    def test_types_are_checked_not_just_presence(self):
        self.assertIn("price_hi=True not numeric", self.problems(price_hi=True))          # a bool is not a price
        self.assertIn("issue_price=nan not numeric", self.problems(issue_price=float("nan")))
        self.assertIn("deal_size_usd=inf not numeric", self.problems(deal_size_usd=float("inf")))
        self.assertIn("price_lo='258' not numeric", self.problems(price_lo="258"))
        self.assertIn("issue_price=0 not positive", self.problems(issue_price=0))
        self.assertIn("deal_size_lc=-1 not positive", self.problems(deal_size_lc=-1))
        self.assertIn("price_lo 271.0 above price_hi 258.0", self.problems(price_lo=271.0, price_hi=258.0))
        self.assertIn("fresh_pct=140 outside 0-100", self.problems(fresh_pct=140))
        self.assertIn("shares_offered=1000.0 not int", self.problems(shares_offered=1000.0))
        self.assertIn("lot_size=True not int", self.problems(lot_size=True))
        self.assertIn("lot_size=0 not positive", self.problems(lot_size=0))
        self.assertIn("ticker=660 not a non-empty string", self.problems(ticker=660))
        self.assertIn("sources holds a non-string", self.problems(sources=["nse", None]))
        self.assertIn("lead_managers holds a non-string", self.problems(lead_managers=[{"name": "GS"}]))
        self.assertIn("urls holds a non-string", self.problems(urls={"official": 5}))
        self.assertIn("name not a string", self.problems(name=123))

    def test_shapes_and_enums(self):
        self.assertIn("not 'cc:code'", self.problems(id="HDFIRE"))
        self.assertIn("not 'cc:code'", self.problems(id="in:HD FIRE"))                    # no spaces in a key
        self.assertIn("does not start with cc 'IN'", self.problems(id="us:HDFIRE"))
        self.assertIn("cc 'US' is not market 'India'", self.problems(id="us:HDFIRE", cc="US"))
        self.assertIn("cc 'in' not a 2-letter code", self.problems(cc="in"))
        self.assertIn("currency 'Rs' not an ISO code", self.problems(currency="Rs"))
        self.assertIn("board 'bse'", self.problems(board="bse"))
        self.assertIn("tv_symbol 'HDFIRE' not EXCH:CODE", self.problems(tv_symbol="HDFIRE"))
        self.assertIn("dates.open='2026-02-30' not YYYY-MM-DD", self.problems(dates={"open": "2026-02-30"}))
        self.assertEqual(ic.validate_row(self.good(board="kospi", market="Korea", cc="KR", id="kr:n1",
                                                    currency="KRW", tv_symbol=None, exchange="KRX")), [])
        self.assertEqual(ic.validate_row(self.good(market="UK", cc="UK", id="uk:MTR", currency="GBP",
                                                    tv_symbol="LSE:MTR", exchange="LSE")), [])

    def test_forbidden_keys_at_any_depth_and_in_camel_case(self):
        r = self.good(gmp={"value": 85.0, "fairValue": 400})
        self.assertIn("forbidden field gmp.fairValue", " | ".join(ic.validate_row(r)))
        r = self.good(listing={"last": 10.0, "upsidePct": 12})
        self.assertIn("forbidden field listing.upsidePct", " | ".join(ic.validate_row(r)))
        r = self.good(demand={"notes": [{"analyst_rating": "buy"}]})
        self.assertIn("forbidden field demand.notes.analyst_rating", " | ".join(ic.validate_row(r)))
        for k in ("fair_value", "FairValue", "upside", "consensus_px", "priceTarget", "target", "ratings"):
            self.assertTrue(ic.is_forbidden_key(k), k)
        for k in ("operating_note", "est_list_price", "lottery_rate_pct", "narrative", "integrated", "targeted"):
            self.assertFalse(ic.is_forbidden_key(k), k)

    def test_bookkeeping_key_of_a_kept_row_is_allowed(self):
        r = self.good()
        r[ic.SEEN_KEY] = "2026-10-12T06:15:00+08:00"
        self.assertEqual(ic.validate_row(r), [])
        r["_cik"] = "1"
        self.assertIn("unknown keys ['_cik']", ic.validate_row(r)[0])

    def test_size_bucket_ignores_bools(self):
        self.assertIsNone(ic.size_bucket(True))
        self.assertEqual(ic.size_bucket(49.99e6), "micro")
        self.assertEqual(ic.size_bucket(50e6), "small")


class TestHttpPoliteness(unittest.TestCase):
    """Budget and breaker: a retry is a request, and a host that says no is left alone."""
    setUp, tearDown, _http = TestHttp.setUp, TestHttp.tearDown, TestHttp._http

    def test_retry_is_never_sent_past_the_budget(self):
        h, tr = self._http(_http_error(503, b"busy"), _FakeReply(200, b"ok"), max_requests=1)
        r = h.get("https://example.test/flaky")
        self.assertEqual((r.status, h.n_requests, len(tr.calls)), (503, 1, 1))     # carried, not retried
        self.assertEqual(self.sleeps, [])
        h2, tr2 = self._http(TimeoutError("t/o"), _FakeReply(200, b"ok"), max_requests=1)
        with self.assertRaises(ic.IpoFetchError):
            h2.get("https://example.test/slow")
        self.assertEqual((h2.n_requests, len(tr2.calls)), (1, 1))
        h3, _ = self._http(_http_error(503), _FakeReply(200, b"ok"), max_requests=2)
        self.assertEqual(h3.get("https://example.test/flaky").status, 200)         # room for the retry: taken
        self.assertEqual(h3.n_requests, 2)

    def test_429_stops_every_later_call_to_that_host(self):
        h, tr = self._http(_http_error(429, b"slow down"), _FakeReply(200, b"other"))
        self.assertEqual(h.get("https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker=A").status, 429)
        with self.assertRaises(ic.IpoFetchError) as cm:
            h.get("https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker=B")
        self.assertIn("left alone", str(cm.exception))
        self.assertNotIn("request budget", str(cm.exception))                      # not a budget refusal
        self.assertEqual((h.n_requests, len(tr.calls)), (1, 1))                    # nothing was sent
        self.assertEqual(h.get("https://gamma-api.polymarket.com/events").text, "other")   # other hosts go on
        self.assertIn("429", h.hosts_down["api.elections.kalshi.com"])

    def test_two_dead_requests_in_a_row_open_the_breaker(self):
        dead = [urllib.error.URLError("refused")] * 4
        h, tr = self._http(*dead)
        for path in ("a", "b"):
            with self.assertRaises(ic.IpoFetchError):
                h.get(f"https://www.38.co.kr/{path}")
        self.assertEqual(len(tr.calls), 4)                                         # 2 requests x (try + retry)
        with self.assertRaises(ic.IpoFetchError):
            h.get("https://www.38.co.kr/c")
        self.assertEqual(len(tr.calls), 4)                                         # the third never left
        self.assertIn("www.38.co.kr", h.hosts_down)

    def test_a_good_reply_resets_the_count_and_5xx_counts_too(self):
        h, tr = self._http(urllib.error.URLError("x"), urllib.error.URLError("x"), _FakeReply(200, b"ok"),
                           urllib.error.URLError("x"), urllib.error.URLError("x"), _FakeReply(200, b"ok"))
        with self.assertRaises(ic.IpoFetchError):
            h.get("https://example.test/1")
        self.assertTrue(h.get("https://example.test/2").ok)
        with self.assertRaises(ic.IpoFetchError):
            h.get("https://example.test/3")
        self.assertTrue(h.get("https://example.test/4").ok)                        # never two in a row: still open
        self.assertEqual(h.hosts_down, {})
        h2, tr2 = self._http(*[_http_error(503)] * 4)
        self.assertEqual(h2.get("https://example.test/a").status, 503)
        self.assertEqual(h2.get("https://example.test/b").status, 503)
        with self.assertRaises(ic.IpoFetchError):
            h2.get("https://example.test/c")
        self.assertEqual(len(tr2.calls), 4)
        h3, _ = self._http(_http_error(403), _http_error(404), _http_error(403))   # 4xx is an answer, not a failure
        for p in "abc":
            h3.get(f"https://www.sec.gov/{p}")
        self.assertEqual(h3.hosts_down, {})

    def test_raw_copies_are_served_while_a_host_is_down(self):
        h, tr = self._http(_FakeReply(200, b"copy"), _http_error(429))
        h.get("https://example.test/page", cache=("src", "page", "html"))
        self.assertEqual(h.get("https://example.test/other").status, 429)
        r = h.get("https://example.test/page", cache=("src", "page", "html"), ttl_h=6)
        self.assertEqual((r.text, r.from_cache, len(tr.calls)), ("copy", True, 2))


class TestStaleRows(unittest.TestCase):
    def test_keeps_rows_three_days_from_the_fetch_that_saw_them(self):
        now = dt.datetime(2026, 10, 14, 6, 15, tzinfo=dt.timezone(dt.timedelta(hours=8)))
        prev = {"fetched_at": "2026-10-13T06:15:00+08:00",
                "rows": [{"id": "us:A", "sources": ["nasdaq"]}, {"id": "us:B", "sources": ["nyse"]},
                         {"id": "us:C", "sources": ["nasdaq"], ic.SEEN_KEY: "2026-10-10T06:15:00+08:00"},
                         {"id": "us:D", "sources": ["nasdaq"], ic.SEEN_KEY: "2026-10-12T06:15:00+08:00"},
                         "junk", {"sources": ["nasdaq"]}]}
        got = ic.stale_rows(prev, {"us:B"}, lambda r: "nasdaq" in r["sources"], now=now)
        self.assertEqual([(r["id"], r[ic.SEEN_KEY][:10]) for r in got],
                         [("us:A", "2026-10-13"), ("us:D", "2026-10-12")])          # C is 4 days old: gone
        self.assertNotIn(ic.SEEN_KEY, prev["rows"][0])                             # copies, never the snapshot's rows
        self.assertEqual(ic.stale_rows(None, set()), [])
        self.assertEqual(ic.stale_rows({"rows": [{"id": "x"}]}, set(), now=now), [])   # undated snapshot: nothing
        self.assertAlmostEqual(ic.stamp_age_days("2026-10-13T06:15:00+08:00", now), 1.0)
        self.assertIsNone(ic.stamp_age_days("yesterday", now))


if __name__ == "__main__":
    unittest.main()
