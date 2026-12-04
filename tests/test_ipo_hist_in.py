"""pipeline/ipo_hist_in.py on saved NSE / BSE replies (tests/fixtures/ipo_history/in_*.json). No network.

Fixtures (real replies of 2026-10-16):
  in_nse_past_issues.json   21 of the 1,477 rows of /api/public-past-issues: EQ / BE mainboard, SME (Emerge),
                            RR / IV (REIT / InvIT), the N0 / DEBT bond rows that REPLACED the IPO row of NTPC Green
                            and Northern Arc, an unlisted '-' row (HD Fire) and a 2019 row (Prince Pipes)
  in_bse_all_2021.json      BSE tracker, 2021, main board (RailTel, Kalyan, Nureca)
  in_bse_main_2024.json     BSE tracker, 2024, main board (Platinum, Mamata + the two NSE-overwritten IPOs)
  in_bse_sme_2024.json      BSE tracker, 2024, SME (3 BSE-only SME issues + one row without a quote URL)
  in_bse_tracker_2021.json  the year totals (unused by the module; kept for the record)
  in_nse_detail_<SYM>.json  /api/ipo-detail for 10 issues (issue size text, lead managers, industry)
Anything not recorded (a detail for RailTel, a BSE reply for 2022) is a 404 or an empty table in the fake.
"""
import copy
import email.message
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))

import ipo_common as ic          # noqa: E402
import ipo_hist_common as hc     # noqa: E402
import ipo_hist_in as m          # noqa: E402

ic.FX_LIVE = False
FIX = Path(__file__).resolve().parent / "fixtures" / "ipo_history"
EMPTY_TABLE = b'{"Table": []}'


def _raw(name):
    return (FIX / name).read_bytes()


PAST = json.loads(_raw("in_nse_past_issues.json"))
BSE_FILES = (("in_bse_all_2021.json", "main"), ("in_bse_main_2024.json", "main"), ("in_bse_sme_2024.json", "sme"))
BSE_PAYLOADS = [(json.loads(_raw(f)), board) for f, board in BSE_FILES]
DETAIL_RAW = {p.stem.rsplit("_", 1)[-1]: p.read_bytes() for p in sorted(FIX.glob("in_nse_detail_*.json"))}


class FakeResp:
    def __init__(self, body, status=200):
        self._b, self.status = body, status
        self.headers = email.message.Message()

    def read(self):
        return self._b

    def getcode(self):
        return self.status

    def info(self):
        return self.headers

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def fake_http(routes):
    calls = []

    def urlopen(req, timeout=None, context=None):
        calls.append(req.full_url)
        for sub, body in routes:
            if sub in req.full_url:
                return FakeResp(body)
        raise urllib.error.HTTPError(req.full_url, 404, "nf", email.message.Message(), None)
    return ic.Http(min_gap_s=0, retries=0, urlopen=urlopen, sleep=lambda s: None), calls


def problems(row):
    """ipo_hist_common.validate_row as ipo_hist_fetch.clean_rows applies it: rows go through hc.new_row first,
    which adds the contract keys the module's own COLS lacks (is_direct, added for the US lane)."""
    return hc.validate_row(hc.new_row(**{k: v for k, v in row.items() if k in hc.COLS}))


def routes(past=True, bse=True):
    r = [("all-upcoming-issues-ipo", b"<html></html>")]              # the Akamai cookie handshake page
    if past:
        r.append(("public-past-issues", _raw("in_nse_past_issues.json")))
    if bse:
        r += [("Fromdt=2021&company=&flag=1", _raw("in_bse_all_2021.json")),
              ("Fromdt=2021&company=&flag=2", EMPTY_TABLE),
              ("Fromdt=2022", EMPTY_TABLE), ("Fromdt=2023", EMPTY_TABLE),
              ("Fromdt=2024&company=&flag=1", _raw("in_bse_main_2024.json")),
              ("Fromdt=2024&company=&flag=2", _raw("in_bse_sme_2024.json"))]
    r += [(f"symbol={sym}&", body) for sym, body in DETAIL_RAW.items()]
    return r


def lists(since="2021-01-01", until="2026-10-16", bse_payloads=None):
    """(nse, bse, htm) as fetch() builds them: past issues + BSE-recovered rows, three BSE replies."""
    nse = m.parse_past(PAST, since, until)
    bse = []
    for payload, board in (bse_payloads or BSE_PAYLOADS):
        bse += m.parse_bse(payload, board)
    nse += m.recover_from_bse(nse, bse, m.htm_symbols(PAST))
    return nse, bse


def details_for(nse):
    out = {}
    for n in nse:
        raw = DETAIL_RAW.get(n["symbol"])
        if raw:
            out[f"{n['symbol']}|{n['type']}"] = m.detail_facts(json.loads(raw), n["issue_price"])
    return out


def assemble(since="2021-01-01", until="2026-10-16", uni=None, bse_payloads=None, stats=None):
    nse, bse = lists(bse_payloads=bse_payloads)
    return m.assemble(nse, bse, details_for(nse), since, until, uni={} if uni is None else uni, stats=stats)


class TestParsePast(unittest.TestCase):
    def setUp(self):
        self.stats = {}
        self.nse = m.parse_past(PAST, "2021-01-01", "2026-10-16", self.stats)
        self.by = {n["symbol"]: n for n in self.nse}

    def test_equity_rows_only_in_the_window(self):
        self.assertEqual(len(self.nse), 15)
        for bond in ("SMCG04", "IIFL30", "727NGEL36", "904NACL28"):      # DEBT / N0 series
            self.assertNotIn(bond, self.by)
        self.assertNotIn("PRINCEPIPE", self.by)                          # listed 2019-12-30
        self.assertNotIn("HDFIRE", self.by)                              # listingDate '-': not listed yet
        self.assertEqual(self.stats.get("nse_unlisted"), 1)

    def test_older_rows_come_back_with_an_older_window(self):
        rows = m.parse_past(PAST, "2019-01-01", "2020-12-31")
        self.assertEqual([r["symbol"] for r in rows], ["PRINCEPIPE"])

    def test_board_mapping_by_security_type(self):
        want = {"ORIENTCABL": ("EQ", "main"), "GKSL": ("EQ", "main"), "MAMATA": ("BE", "main"),
                "NURECA": ("BE", "main"), "NXST": ("RR", "main"), "BIRET": ("RR", "main"),
                "BHINVIT": ("IV", "main"), "DHARARAIL": ("SME", "sme"), "MOXSH": ("SME", "sme"),
                "SIDDHIKA": ("SME", "sme")}
        for sym, (typ, board) in want.items():
            self.assertEqual((self.by[sym]["type"], self.by[sym]["board"]), (typ, board), sym)

    def test_issue_price_and_date(self):
        r = self.by["ORIENTCABL"]                                        # issuePrice '   272'
        self.assertEqual((r["issue_price"], r["list_date"]), (272.0, "2026-10-05"))
        self.assertEqual(self.by["MAMATA"]["list_date"], "2024-12-27")   # DD-MON-YYYY -> ISO

    def test_window_bounds_are_inclusive(self):
        rows = m.parse_past(PAST, "2024-03-05", "2024-12-27")
        self.assertEqual({r["symbol"] for r in rows}, {"PLATIND", "BHINVIT", "MAMATA"})
        rows = m.parse_past(PAST, "2024-03-06", "2024-12-26")
        self.assertEqual({r["symbol"] for r in rows}, {"BHINVIT"})

    def test_duplicate_symbol_counted_once(self):
        doubled = {"data": PAST + [dict(PAST[1])]}                      # DHARARAIL twice
        stats = {}
        rows = m.parse_past(doubled, "2021-01-01", "2026-10-16", stats)
        self.assertEqual(len(rows), 15)
        self.assertEqual(stats["nse_duplicates"], 1)

    def test_htm_symbols_include_the_bond_rows(self):
        htm = m.htm_symbols(PAST)
        self.assertIn("NTPCGREEN", htm)                                  # IPO row replaced by an N0 bond row
        self.assertIn("NORTHARC", htm)
        self.assertIn("MAMATA", htm)


class TestParseBse(unittest.TestCase):
    def setUp(self):
        self.bse = []
        for payload, board in BSE_PAYLOADS:
            self.bse += m.parse_bse(payload, board)
        self.by = {b["scrip_id"]: b for b in self.bse if b["scrip_id"]}

    def test_rows_and_scrip_ids_from_the_quote_url(self):
        self.assertEqual(len(self.bse), 11)
        self.assertEqual(len(self.by), 10)
        r = self.by["PLATIND"]
        self.assertEqual((r["scrip_code"], r["board"], r["list_date"]), ("544134", "main", "2024-03-05"))
        self.assertEqual((r["issue_price"], r["close1"]), (171.0, 220.9))
        self.assertEqual(self.by["GPSL"]["scrip_code"], "544108")        # SME: id is not the company's initials

    def test_boards_follow_the_flag(self):
        self.assertEqual({b["board"] for b in self.bse if b["scrip_id"] in ("RAILTEL", "MAMATA")}, {"main"})
        self.assertEqual({self.by[s]["board"] for s in ("GPSL", "KIZI", "RAL")}, {"sme"})

    def test_row_without_a_quote_url_or_close(self):
        r = next(b for b in self.bse if b["name"].startswith("TRAFIKSOL"))
        self.assertIsNone(r["scrip_id"])
        self.assertIsNone(r["scrip_code"])
        self.assertIsNone(r["close1"])
        self.assertEqual(r["issue_price"], 70.0)

    def test_recover_ipo_rows_overwritten_by_a_bond_issue(self):
        nse = m.parse_past(PAST, "2021-01-01", "2026-10-16")
        extra = m.recover_from_bse(nse, self.bse, m.htm_symbols(PAST))
        self.assertEqual(sorted(e["symbol"] for e in extra), ["NORTHARC", "NTPCGREEN"])
        e = next(e for e in extra if e["symbol"] == "NTPCGREEN")
        self.assertEqual((e["type"], e["board"], e["issue_price"], e["list_date"]), ("EQ", "main", 108.0, "2024-11-27"))
        self.assertTrue(e["recovered"])

    def test_nothing_recovered_for_sme_or_for_a_symbol_nse_already_has(self):
        nse = m.parse_past(PAST, "2021-01-01", "2026-10-16")
        have = {e["symbol"] for e in m.recover_from_bse(nse, self.bse, m.htm_symbols(PAST))}
        self.assertFalse(have & {"MAMATA", "PLATIND", "RAILTEL", "GPSL", "KIZI", "RAL"})
        self.assertEqual(m.recover_from_bse(nse, self.bse, set()), [])    # not an htmSym: not recovered


class TestAssemble(unittest.TestCase):
    def setUp(self):
        self.stats = {}
        self.rows = assemble(stats=self.stats)
        self.by = {r["ticker"]: r for r in self.rows}

    def test_contract_every_row_validates(self):
        self.assertEqual(len(self.rows), 20)                             # 15 NSE + 2 recovered + 3 BSE-only SME
        self.assertEqual(len({r["id"] for r in self.rows}), 20)
        for r in self.rows:
            self.assertEqual(tuple(r), m.COLS)
            self.assertTrue(set(r) <= set(hc.COLS))                      # every key is a contract column
            self.assertEqual(problems(r), [], r["id"])
            self.assertEqual(r["id"], "in:" + r["ticker"])
            self.assertEqual((r["market"], r["cc"], r["currency"]), ("India", "IN", "INR"))
            self.assertFalse(r["is_spac"])
            for k in ("last", "last_asof", "since_ret", "trading", "deal_size_usd", "mcap_usd", "name_en"):
                self.assertIsNone(r[k], k)
        days = [(r["list_date"], r["id"]) for r in self.rows]
        self.assertEqual(days, sorted(days))                             # oldest first

    def test_one_row_fully_checked_mamata(self):
        r = self.by["MAMATA"]
        self.assertEqual(r["id"], "in:MAMATA")
        self.assertEqual(r["tv_symbol"], "NSE:MAMATA")
        self.assertEqual(r["name"], "Mamata Machinery Limited")          # NSE's spelling, not BSE's capitals
        self.assertEqual((r["exchange"], r["board"]), ("NSE", "main"))
        self.assertEqual(r["list_date"], "2024-12-27")
        self.assertEqual(r["issue_price"], 243.0)
        self.assertEqual(r["sector"], "Industrials")                     # NSE industry 'Industrial Products'
        self.assertEqual(r["industry"], "Industrial Products")
        self.assertEqual(r["lead_managers"], ["Beeline Capital Advisors Private Limited"])
        self.assertAlmostEqual(r["deal_size_lc"], 7382340 * 243.0, places=0)   # OFS of 7,382,340 shares
        self.assertEqual(r["day1_ret"], 1.5924)                          # 629.95 / 243 - 1, a fraction not 159.24
        self.assertEqual(r["day1_src"], "exchange")
        self.assertFalse(r["is_reit"])

    def test_day1_is_a_fraction_from_bses_first_day_close(self):
        self.assertEqual(self.by["PLATIND"]["day1_ret"], 0.2918)         # 220.9 / 171 - 1
        self.assertEqual(self.by["RAILTEL"]["day1_ret"], 0.2915)
        self.assertEqual(self.by["KALYANKJIL"]["day1_ret"], -0.1345)     # a listing-day loss stays negative
        self.assertEqual(self.by["NURECA"]["day1_ret"], 0.6666)
        n = 0
        for r in self.rows:
            if r["day1_ret"] is not None:
                n += 1
                self.assertEqual(r["day1_src"], "exchange", r["id"])
                self.assertLess(abs(r["day1_ret"]), 20)                  # never a percent
            else:
                self.assertIsNone(r["day1_src"], r["id"])
        self.assertEqual(n, 10)                                          # the 7 NSE-BSE joins + 3 BSE-only SME rows
        for sym in ("GKSL", "ORIENTCABL", "DHARARAIL", "MOXSH", "SIDDHIKA", "BARBEQUE", "BIRET"):
            self.assertIsNone(self.by[sym]["day1_ret"], sym)             # NSE-only: the builder reads TradingView

    def test_nse_bse_join_by_scrip_id(self):
        self.assertEqual(self.stats["nse_bse_joined"], 7)                # RailTel Kalyan Nureca Platinum Mamata + 2 recovered
        for sym in ("RAILTEL", "KALYANKJIL", "NURECA", "PLATIND", "MAMATA", "NORTHARC", "NTPCGREEN"):
            self.assertEqual(self.by[sym]["exchange"], "NSE", sym)       # joined: one row, the NSE one
            self.assertEqual(self.by[sym]["tv_symbol"], "NSE:" + sym)
            self.assertIsNotNone(self.by[sym]["day1_ret"], sym)
        self.assertEqual(sum(1 for r in self.rows if r["ticker"] == "PLATIND"), 1)

    def test_recovered_ipo_comes_back_as_an_nse_row(self):
        r = self.by["NTPCGREEN"]                                         # NSE kept only its N0 bond row
        self.assertEqual((r["exchange"], r["board"], r["issue_price"]), ("NSE", "main", 108.0))
        self.assertEqual(r["day1_ret"], 0.1306)                          # 122.1 / 108 - 1
        self.assertEqual(r["sector"], "Utilities")                       # from the name: no detail was recorded

    def test_join_by_normalised_name_when_the_symbols_differ(self):
        payloads = copy.deepcopy(BSE_PAYLOADS)
        row = next(x for x in payloads[1][0]["Table"] if x["CompanyName"].startswith("Platinum"))
        row["IMAGE"] = row["IMAGE"].replace("/platind/", "/platinumind/")  # BSE id no longer equals the NSE symbol
        row["CompanyName"] = "PLATINUM INDUSTRIES LTD."
        stats = {}
        rows = {r["ticker"]: r for r in assemble(bse_payloads=payloads, stats=stats)}
        self.assertEqual(rows["PLATIND"]["day1_ret"], 0.2918)            # joined on the name
        self.assertNotIn("PLATINUMIND", rows)                            # and not added a second time
        self.assertNotIn("bse_id_clash", stats)
        self.assertEqual(stats["nse_bse_joined"], 7)

    def test_join_refuses_listing_dates_more_than_five_days_apart(self):
        payloads = copy.deepcopy(BSE_PAYLOADS)
        row = next(x for x in payloads[1][0]["Table"] if x["CompanyName"].startswith("Platinum"))
        row["ListedOn"] = "2024-03-15T00:00:00"                          # 10 days after the NSE listing
        stats = {}
        rows = assemble(bse_payloads=payloads, stats=stats)
        plat = [r for r in rows if r["ticker"] == "PLATIND"]
        self.assertEqual(len(plat), 1)                                   # never a duplicate id
        self.assertIsNone(plat[0]["day1_ret"])                           # the unrelated BSE row is not used
        self.assertEqual(stats["bse_id_clash"], 1)
        self.assertEqual(stats["nse_bse_joined"], 6)

    def test_bse_only_sme_rows(self):
        self.assertEqual(self.stats["bse_only_sme"], 3)
        self.assertNotIn("bse_only_main", self.stats)
        r = self.by["GPSL"]
        self.assertEqual(r["id"], "in:GPSL")
        self.assertEqual(r["tv_symbol"], "BSE:GPSL")
        self.assertEqual((r["exchange"], r["board"]), ("BSE", "sme"))
        self.assertEqual(r["name"], "Gabriel Pet Straps Limited")
        self.assertEqual((r["list_date"], r["issue_price"]), ("2024-02-07", 101.0))
        self.assertEqual((r["day1_ret"], r["day1_src"]), (0.1955, "exchange"))   # 120.75 / 101 - 1
        self.assertIsNone(r["deal_size_lc"])                             # the BSE list carries no issue size
        self.assertEqual(r["lead_managers"], [])
        for sym in ("KIZI", "RAL"):
            self.assertEqual((self.by[sym]["exchange"], self.by[sym]["board"]), ("BSE", "sme"))
            self.assertEqual(self.by[sym]["tv_symbol"], "BSE:" + sym)

    def test_bse_row_without_a_scrip_id_is_dropped(self):
        self.assertEqual(self.stats["bse_no_scrip"], 1)                  # TRAFIKSOL: no quote URL
        self.assertFalse([r for r in self.rows if "TRAFIKSOL" in r["name"].upper()])

    def test_board_mapping_main_and_sme(self):
        for sym in ("ORIENTCABL", "GKSL", "MAMATA", "NURECA", "NXST", "BIRET", "BHINVIT", "INNOVACAP"):
            self.assertEqual(self.by[sym]["board"], "main", sym)         # EQ / BE / RR / IV
        for sym in ("DHARARAIL", "MOXSH", "SIDDHIKA"):
            self.assertEqual((self.by[sym]["exchange"], self.by[sym]["board"]), ("NSE", "sme"), sym)

    def test_reit_and_invit_units(self):
        self.assertEqual({r["ticker"] for r in self.rows if r["is_reit"]}, {"NXST", "BIRET", "BHINVIT"})
        self.assertEqual(self.by["NXST"]["sector"], "Real Estate")
        self.assertEqual(self.by["BIRET"]["sector"], "Real Estate")

    def test_deal_size_from_the_issue_size_text(self):
        self.assertAlmostEqual(self.by["INNOVACAP"]["deal_size_lc"], 3200e6 + 5580357 * 448, places=0)
        self.assertAlmostEqual(self.by["ORIENTCABL"]["deal_size_lc"], 3200e6 + 2320e6, places=0)
        self.assertAlmostEqual(self.by["BHINVIT"]["deal_size_lc"], 25000e6, places=0)
        self.assertAlmostEqual(self.by["NXST"]["deal_size_lc"], 32000e6, places=0)
        self.assertAlmostEqual(self.by["GKSL"]["deal_size_lc"], 22000000 * 114, places=0)       # brackets removed
        self.assertAlmostEqual(self.by["DHARARAIL"]["deal_size_lc"], 3984000 * 126, places=0)
        self.assertAlmostEqual(self.by["MOXSH"]["deal_size_lc"], 680800 * 153, places=0)
        self.assertAlmostEqual(self.by["BARBEQUE"]["deal_size_lc"], 1800e6 + 5457470 * 500, places=0)
        self.assertAlmostEqual(self.by["SIDDHIKA"]["deal_size_lc"], 824000 * 57, places=0)       # demand-graph shares
        self.assertIsNone(self.by["RAILTEL"]["deal_size_lc"])            # no detail recorded: unknown, not guessed

    def test_deal_from_text_legs(self):
        self.assertEqual(m.deal_from_text("Initial Public offer aggregating upto Rs. 25,000 million", 100), 25000e6)
        self.assertEqual(m.deal_from_text("Fresh Issue of Rs. 100 crore and Offer for Sale of 1,000,000 Equity Shares", 50),
                         100e7 + 1000000 * 50)
        self.assertIsNone(m.deal_from_text(None, 100))
        self.assertIsNone(m.deal_from_text("Fresh Issue of Rs. 100 crore and Offer for Sale of [.] Equity Shares", 50))

    def test_rupee_amount_followed_by_equity_shares_is_not_a_share_count(self):
        # NSE's wording for 4 issues (built 2026-10-17 at $8-63 bn each): "Rs. X million Equity Shares" = worth Rs. X million
        self.assertEqual(m.deal_from_text("Initial Public Offer of Fresh Issue of up to Rs. 7450 million Equity Shares "
                                          "( including Anchor Allocation 87,30,468 Equity Shares)", 256), 7450e6)
        self.assertEqual(m.deal_from_text("Initial Public Offer of Fresh Issue of up to Rs. 8500 million Equity Shares and "
                                          "offer for sale of up to 2500 million Equity Shares and Anchor Allocation of "
                                          "68,74,999 Equity Shares", 480), 11000e6)          # the OFS leg drops the "Rs."
        self.assertEqual(m.deal_from_text("Initial Public Offer of Fresh Issue of up to Rs. 4000 million Equity Shares and "
                                          "offer for sale of up to 54,00,000 Equity Shares (Including Anchor Allocation "
                                          "85,96,743 Equity Shares)", 172), 4000e6 + 5400000 * 172)
        self.assertEqual(m.deal_from_text("Initial Public Offering comprising of Fresh Issue of upto Rs. 5,310 Lakhs Equity "
                                          "Shares and Offer for Sale up to Rs. 700 Lakhs (Including Market Maker portion "
                                          "of 3,55,200 Equity Shares)", 89), 5310e5 + 700e5)
        # no rupee amount anywhere in the text: "N million equity shares" is still a count
        self.assertEqual(m.deal_from_text("Offer for Sale of 1.5 million Equity Shares", 100), 1.5e6 * 100)

    def test_resize_rows_reparses_saved_sizes_from_the_detail_cache(self):
        items = {"BANSALWIRE|EQ": {"ok": True, "size_text": "Fresh Issue of up to Rs. 7450 million Equity Shares",
                                   "deal_size_lc": 1907200000000.0},
                 "OLDSYM|EQ": {"ok": False, "tries": 3}}
        rows = [dict(id="in:BANSALWIRE", ticker="BANSALWIRE", exchange="NSE", board="main", issue_price=256.0,
                     deal_size_lc=1907200000000.0, deal_size_usd=22.8e9),
                dict(id="in:OLDSYM", ticker="OLDSYM", exchange="NSE", board="main", issue_price=10.0, deal_size_lc=5e8),
                dict(id="in:BSEONLY", ticker="BSEONLY", exchange="BSE", board="sme", issue_price=10.0, deal_size_lc=None)]
        self.assertEqual(m.resize_rows(rows, items), [("in:BANSALWIRE", 1907200000000.0, 7450e6)])
        self.assertEqual((rows[0]["deal_size_lc"], rows[0]["deal_size_usd"]), (7450e6, None))
        self.assertEqual(rows[1]["deal_size_lc"], 5e8)                # no usable detail: the saved size stays
        self.assertEqual(m.resize_rows(rows, items), [])               # a second pass changes nothing

    def test_sector_from_universe_then_nse_industry_then_name(self):
        rows = {r["ticker"]: r for r in assemble(uni={"INNOVACAP": {"name": None, "sector": "Materials", "industry": "X"}})}
        self.assertEqual(rows["INNOVACAP"]["sector"], "Materials")       # the Cockpit universe wins
        self.assertEqual(rows["INNOVACAP"]["industry"], "Pharmaceuticals")   # but NSE's industry is kept
        self.assertEqual(self.by["INNOVACAP"]["sector"], "Health Care")  # else NSE industry 'Pharmaceuticals'
        self.assertEqual(self.by["ORIENTCABL"]["sector"], "Information Technology")   # 'Telecom - Equipment'
        self.assertEqual(self.by["GKSL"]["sector"], "Health Care")       # 'Hospital'
        self.assertEqual(self.by["RAILTEL"]["sector"], "Industrials")    # else the company name
        for r in self.rows:
            self.assertIn(r["sector"], ic.SECTORS)

    def test_restaurant_chain_is_not_health_care(self):
        self.assertEqual(self.by["BARBEQUE"]["sector"], "Consumer Discretionary")

    def test_date_window_filter(self):
        rows = assemble(since="2024-01-01", until="2024-12-31")
        self.assertEqual({r["ticker"] for r in rows},
                         {"GPSL", "PLATIND", "BHINVIT", "KIZI", "RAL", "NORTHARC", "NTPCGREEN", "MAMATA"})
        self.assertTrue(all("2024-01-01" <= r["list_date"] <= "2024-12-31" for r in rows))
        rows = assemble(since="2024-03-06", until="2024-12-26")          # inside the BSE-only SME dates too
        self.assertEqual({r["ticker"] for r in rows}, {"BHINVIT", "KIZI", "RAL", "NORTHARC", "NTPCGREEN"})

    def test_unknown_column_rejected(self):
        with self.assertRaises(TypeError):
            m.new_hist_row(fair_value=1)


class TestDetailQueue(unittest.TestCase):
    def test_main_board_newest_first_then_sme_and_skips_what_is_cached(self):
        nse = m.parse_past(PAST, "2021-01-01", "2026-10-16")
        q = m.detail_queue(nse, {"items": {}})
        boards = [n["board"] for n in q]
        self.assertEqual(boards, sorted(boards, key=lambda b: b != "main"))     # main first
        main = [n["list_date"] for n in q if n["board"] == "main"]
        sme = [n["list_date"] for n in q if n["board"] == "sme"]
        self.assertEqual(main, sorted(main, reverse=True))
        self.assertEqual(sme, sorted(sme, reverse=True))
        self.assertEqual(q[0]["symbol"], "ORIENTCABL")
        cache = {"items": {"ORIENTCABL|EQ": {"ok": True},
                           "GKSL|EQ": {"ok": False, "tries": m.DETAIL_MAX_TRIES},      # given up
                           "MAMATA|BE": {"ok": False, "tries": 1}}}                    # tried once: asked again
        syms = [n["symbol"] for n in m.detail_queue(nse, cache)]
        self.assertNotIn("ORIENTCABL", syms)
        self.assertNotIn("GKSL", syms)
        self.assertIn("MAMATA", syms)


class TestFetch(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(m, "_UNIVERSE", {})                        # not data/universe.csv
        p.start()
        self.addCleanup(p.stop)
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.cache = Path(d.name) / "in_nse_detail.json"                 # never data/ipo_history/cache

    def go(self, since="2021-01-01", until="2024-12-31", budget=400, rts=None):
        http, calls = fake_http(rts if rts is not None else routes())
        rows = m.fetch(since, until, budget=budget, http=http, cache_path=self.cache)
        return rows, http, calls

    def test_full_walk_2021_to_2024(self):
        rows, http, calls = self.go()
        self.assertEqual(len(rows), 17)                                  # the 20 of the fixtures minus 2025/26 listings
        self.assertEqual(sorted(r["ticker"] for r in rows if r["exchange"] == "BSE"), ["GPSL", "KIZI", "RAL"])
        for r in rows:
            self.assertEqual(problems(r), [], r["id"])
        self.assertIn("all-upcoming-issues-ipo", calls[0])               # the cookie handshake comes first
        self.assertIn("public-past-issues", calls[1])
        bse = [c for c in calls if "MoreCompanyN" in c]
        self.assertEqual(len(bse), 8)                                    # 4 years x (main, SME)
        for year in (2021, 2022, 2023, 2024):
            for flag in (1, 2):
                self.assertTrue(any(f"Fromdt={year}&company=&flag={flag}&type=2" in c for c in bse), (year, flag))
        self.assertTrue(m.LAST_RUN["complete"])
        self.assertEqual(m.LAST_RUN["bse_calls"], 8)
        self.assertEqual(m.LAST_RUN["rows"], 17)
        self.assertEqual(m.LAST_RUN["requests"], http.n_requests)
        self.assertEqual(m.LAST_RUN["stats"]["recovered_from_bse"], 2)
        by = {r["ticker"]: r for r in rows}
        self.assertEqual(by["MAMATA"]["day1_ret"], 1.5924)
        self.assertEqual(by["MAMATA"]["lead_managers"], ["Beeline Capital Advisors Private Limited"])

    def test_window_limits_the_bse_years_asked(self):
        rows, http, calls = self.go(since="2024-01-01")
        bse = [c for c in calls if "MoreCompanyN" in c]
        self.assertEqual(len(bse), 2)
        self.assertTrue(all("Fromdt=2024" in c for c in bse))
        self.assertTrue(all("2024-01-01" <= r["list_date"] <= "2024-12-31" for r in rows))
        self.assertEqual(len(rows), 8)

    def test_budget_is_honoured_and_the_reserve_kept(self):
        rows, http, calls = self.go(budget=16)
        self.assertEqual(len(calls), http.n_requests)
        self.assertLessEqual(http.n_requests, 16 - m.LIST_RESERVE)       # 10 list calls + 2 details, 4 held back
        self.assertEqual(m.LAST_RUN["details_fetched"] + m.LAST_RUN["details_failed"], 2)
        self.assertEqual(len(rows), 17)                                  # the lists alone give every row
        self.assertEqual(m.LAST_RUN["details_missing"], 13)              # 14 NSE rows - the one detail that loaded

    def test_budget_below_the_list_calls_returns_partial_rows_and_says_so(self):
        rows, http, calls = self.go(budget=5)
        self.assertEqual(len(calls), 5)
        self.assertEqual(http.n_requests, 5)
        self.assertFalse(m.LAST_RUN["complete"])
        self.assertTrue(any("budget" in n for n in m.LAST_RUN["notes"]))
        self.assertEqual(m.LAST_RUN["details_fetched"] + m.LAST_RUN["details_failed"], 0)
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(problems(r), [], r["id"])

    def test_detail_walk_is_main_board_newest_first_then_sme(self):
        rows, http, calls = self.go(since="2021-01-01", until="2026-10-16")
        det = [c.split("symbol=")[1].split("&")[0] for c in calls if "ipo-detail" in c]
        self.assertEqual(det[:4], ["ORIENTCABL", "GKSL", "MAMATA", "NTPCGREEN"])
        self.assertEqual(det[-3:], ["DHARARAIL", "MOXSH", "SIDDHIKA"])
        self.assertEqual(len(det), 17)
        by = {r["ticker"]: r for r in rows}
        self.assertEqual(by["ORIENTCABL"]["list_date"], "2026-10-05")
        self.assertEqual(by["DHARARAIL"]["board"], "sme")

    def test_detail_cache_asks_again_only_for_what_is_missing(self):
        rows1, _, calls1 = self.go()
        self.assertEqual(m.LAST_RUN["details_fetched"], 7)               # 7 of the 14 details are recorded
        self.assertEqual(m.LAST_RUN["details_failed"], 7)
        saved = json.loads(self.cache.read_text("utf-8"))["items"]
        self.assertEqual(sum(1 for v in saved.values() if v.get("ok")), 7)
        self.assertEqual(saved["RAILTEL|EQ"]["tries"], 1)
        rows2, _, calls2 = self.go()                                     # same cache file
        det2 = [c for c in calls2 if "ipo-detail" in c]
        self.assertEqual(len(det2), 7)                                   # only the failed ones
        self.assertFalse([c for c in det2 if "MAMATA" in c or "INNOVACAP" in c])
        self.assertEqual({r["id"]: r["deal_size_lc"] for r in rows2}, {r["id"]: r["deal_size_lc"] for r in rows1})
        self.go()                                                        # third failure: tries == 3
        rows4, _, calls4 = self.go()
        self.assertFalse([c for c in calls4 if "ipo-detail" in c])       # given up on
        self.assertEqual(len(calls4), 10)
        self.assertEqual(rows4[-1]["id"], rows1[-1]["id"])

    def test_nse_down_still_gives_the_bse_rows_and_flags_the_run(self):
        rows, http, calls = self.go(rts=routes(past=False))
        self.assertFalse(m.LAST_RUN["complete"])
        self.assertEqual(len(rows), 10)                                  # every BSE row with a scrip id, 2021-2024
        self.assertTrue(all(r["exchange"] == "BSE" for r in rows))
        self.assertFalse([c for c in calls if "ipo-detail" in c])

    def test_neither_source_answering_raises(self):
        with self.assertRaises(ic.IpoFetchError):
            self.go(rts=[("all-upcoming-issues-ipo", b"<html></html>")])


if __name__ == "__main__":
    unittest.main()
