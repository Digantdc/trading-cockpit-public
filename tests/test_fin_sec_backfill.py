"""Locks down: pipeline/fin_sec_backfill.py (2026-11-11) — SEC company facts rebuilt as Financials-tab records.

Pins, on synthetic companyfacts (no network): targets (absent / src=sec in, TradingView / kept / via / ETFs out);
the loose name check (prefixes, bond suffixes, roman numerals, renamed registrants via formerNames, a reused
ticker rejected); quarter building (3-month facts, YTD differences for cash flow, Q4 = FY − Q1..Q3, the
same-vintage pairing of YTD figures); split rescaling from restated comparatives (and no split from an EPS-only
restatement); the record's TradingView conventions (June year end -> fy = the end year, Sep quarter "Q1 FY27",
Jan year end -> the year it began, capex positive, fcf = ocf − capex, ebitda = oi + D&A, debt = borrowings +
leases, an amount tagged twice counted once, TTM sums, scalar ratios); the 20-F path (annual only, no per-share);
and --patch writing only over absent / SEC entries.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "pipeline"))

import fin_sec_backfill as fsb  # noqa: E402


def F(start, end, val, filed, form="10-Q", fp="Q1", accn=None):
    x = {"end": end, "val": val, "filed": filed, "form": form, "fp": fp, "accn": accn or f"a-{filed}"}
    if start:
        x["start"] = start
    return x


def payload(gaap, name="TEST CO", dei=None, tax="us-gaap"):
    facts = {tax: {}}
    for tag, (unit, xs) in gaap.items():
        facts[tax][tag] = {"units": {unit: xs}}
    if dei:
        facts["dei"] = dei
    return {"entityName": name, "facts": facts}


def june_company():
    """FY ends June 30; FY26 = Jul-25..Jun-26, then Q1 FY27 (Sep-26). Quarterly income lines as 3-month facts,
    cash flow as YTD, a 2:1 split visible in the Sep-26 10-Q's restated comparatives."""
    K, Q1, Q2, Q3, N = "2026-07-29", "2025-10-28", "2026-01-28", "2026-04-28", "2026-10-28"
    rev = [F("2025-07-01", "2025-09-30", 100e6, Q1), F("2025-10-01", "2025-12-31", 110e6, Q2, fp="Q2"),
           F("2026-01-01", "2026-03-31", 120e6, Q3, fp="Q3"), F("2025-07-01", "2026-06-30", 470e6, K, "10-K", "FY"),
           F("2026-07-01", "2026-09-30", 150e6, N), F("2025-07-01", "2025-09-30", 100e6, N)]
    ocf = [F("2025-07-01", "2025-09-30", 30e6, Q1), F("2025-07-01", "2025-12-31", 70e6, Q2, fp="Q2"),
           F("2025-07-01", "2026-03-31", 100e6, Q3, fp="Q3"), F("2025-07-01", "2026-06-30", 150e6, K, "10-K", "FY"),
           F("2026-07-01", "2026-09-30", 40e6, N)]
    capex = [F("2025-07-01", "2025-09-30", 5e6, Q1), F("2025-07-01", "2025-12-31", 11e6, Q2, fp="Q2"),
             F("2025-07-01", "2026-03-31", 18e6, Q3, fp="Q3"), F("2025-07-01", "2026-06-30", 26e6, K, "10-K", "FY"),
             F("2026-07-01", "2026-09-30", 9e6, N)]
    da = [F(s, e, v * 1e6, f) for s, e, v, f in (("2025-07-01", "2025-09-30", 2, Q1), ("2025-07-01", "2025-12-31", 4, Q2),
                                                ("2025-07-01", "2026-03-31", 6, Q3), ("2026-07-01", "2026-09-30", 3, N))] + \
        [F("2025-07-01", "2026-06-30", 8e6, K, "10-K", "FY")]
    oi = [F("2025-07-01", "2025-09-30", 20e6, Q1), F("2025-10-01", "2025-12-31", 22e6, Q2),
          F("2026-01-01", "2026-03-31", 24e6, Q3), F("2025-07-01", "2026-06-30", 96e6, K, "10-K", "FY"),
          F("2026-07-01", "2026-09-30", 30e6, N)]
    ni = [F("2025-07-01", "2025-09-30", 10e6, Q1), F("2025-10-01", "2025-12-31", 11e6, Q2),
          F("2026-01-01", "2026-03-31", 12e6, Q3), F("2025-07-01", "2026-06-30", 48e6, K, "10-K", "FY"),
          F("2026-07-01", "2026-09-30", 16e6, N)]
    # pre-split share units until the Sep-26 10-Q (2:1): EPS halves, shares double in its comparatives
    eps = [F("2025-07-01", "2025-09-30", 1.00, Q1), F("2025-10-01", "2025-12-31", 1.10, Q2),
           F("2026-01-01", "2026-03-31", 1.20, Q3), F("2025-07-01", "2026-06-30", 4.80, K, "10-K", "FY"),
           F("2026-07-01", "2026-09-30", 0.80, N), F("2025-07-01", "2025-09-30", 0.50, N)]
    shd = [F("2025-07-01", "2025-09-30", 10e6, Q1), F("2025-10-01", "2025-12-31", 10e6, Q2),
           F("2026-01-01", "2026-03-31", 10e6, Q3), F("2025-07-01", "2026-06-30", 10e6, K, "10-K", "FY"),
           F("2026-07-01", "2026-09-30", 20e6, N), F("2025-07-01", "2025-09-30", 20e6, N)]
    assets = [F(None, e, v * 1e6, f) for e, v, f in (("2025-06-30", 900, K), ("2025-09-30", 1000, Q1),
                                                     ("2025-12-31", 1010, Q2), ("2026-03-31", 1020, Q3),
                                                     ("2026-06-30", 1030, K), ("2026-09-30", 1040, N))]
    eq = [F(None, e, v * 1e6, f) for e, v, f in (("2025-09-30", 500, Q1), ("2026-06-30", 520, K), ("2026-09-30", 540, N))]
    ltd = [F(None, "2026-09-30", 200e6, N), F(None, "2026-06-30", 190e6, K)]
    ltd_cur = [F(None, "2026-09-30", 20e6, N)]
    ltd_nc = [F(None, "2026-09-30", 180e6, N)]
    stb_dup = [F(None, "2026-09-30", 20e6, N)]            # the current portion tagged again (counted once)
    ol = [F(None, "2026-09-30", 30e6, N), F(None, "2026-06-30", 28e6, K)]
    gaap = {"Revenues": ("USD", rev), "NetCashProvidedByUsedInOperatingActivities": ("USD", ocf),
            "PaymentsToAcquirePropertyPlantAndEquipment": ("USD", capex),
            "DepreciationDepletionAndAmortization": ("USD", da), "OperatingIncomeLoss": ("USD", oi),
            "NetIncomeLoss": ("USD", ni), "EarningsPerShareDiluted": ("USD/shares", eps),
            "WeightedAverageNumberOfDilutedSharesOutstanding": ("shares", shd), "Assets": ("USD", assets),
            "StockholdersEquity": ("USD", eq), "LongTermDebt": ("USD", ltd), "LongTermDebtCurrent": ("USD", ltd_cur),
            "LongTermDebtNoncurrent": ("USD", ltd_nc), "ShortTermBorrowings": ("USD", stb_dup),
            "OperatingLeaseLiability": ("USD", ol)}
    return payload(gaap, "JUNE CO")


class Targets(unittest.TestCase):
    def test_replaceable(self):
        self.assertTrue(fsb.replaceable(None))
        self.assertTrue(fsb.replaceable({"src": "sec", "q": {}}))
        self.assertTrue(fsb.replaceable({"none": "gone"}))
        self.assertFalse(fsb.replaceable({"cur": "USD", "q": {}}))           # a fresh TradingView record
        self.assertFalse(fsb.replaceable({"cur": "USD", "kept": "2026-11-01"}))
        self.assertFalse(fsb.replaceable({"cur": "USD", "via": "EA.MX"}))
        self.assertFalse(fsb.replaceable({"src": "sec", "kept": "2026-11-01"}))

    def test_default_targets(self):
        uni = {"EA": {"region": "US", "sector": "Communication Services"}, "AAPL": {"region": "US", "sector": "IT"},
               "QQQ": {"region": "US", "sector": "ETF"}, "7203.T": {"region": "Japan", "sector": "Autos"},
               "OLD": {"region": "US", "sector": "IT"}, "KEPT": {"region": "US", "sector": "IT"}}
        shards = {"AAPL": {"cur": "USD"}, "OLD": {"src": "sec"}, "KEPT": {"kept": "x"}}
        self.assertEqual(fsb.default_targets(uni, shards, {"EA": {"none": "gone"}}), ["EA", "OLD"])

    def test_load_none(self):
        with tempfile.TemporaryDirectory() as d:
            Path(d, "_none.json").write_text(json.dumps({"as_of": "2026-11-11", "rows": {"EA": {"none": "gone"}}}))
            self.assertEqual(fsb.load_none(d), {"EA": {"none": "gone"}})
            self.assertEqual(fsb.load_none(Path(d) / "missing"), {})


class Names(unittest.TestCase):
    def test_matches(self):
        ok = [("Electronic Arts", "ELECTRONIC ARTS INC."), ("Texas Capital Bancshares, Inc.", "TEXAS CAPITAL BANCSHARES INC/TX"),
              ("Two Harbors Investment Corp. 9.375 % Bonds 2025-15.08.30", "TWO HARBORS INVESTMENT CORP."),
              ("AXIA Energia SA Sponsored ADR", "AXIA Energia S.A. (AXICY, AXIAY)"), ("Roku, Inc. Class A", "ROKU, INC"),
              ("VistaShares Artificial Intellig", "VistaShares Artificial Intelligence ETF"),
              ("Churchill Capital Corp. XIII Class A", "Churchill Capital Corp XIII"),
              ("Bed Bath & Beyond, Inc.", "BED BATH & BEYOND, INC.")]
        for a, b in ok:
            self.assertTrue(fsb.names_match(a, b), (a, b))

    def test_rejects(self):
        bad = [("Aldel Financial II, Inc. Class A", "Aldel Financial Inc."),       # the SPAC before, same ticker
               ("Churchill Capital Corp. XI Class A", "Churchill Capital Corp XIII"),
               ("Equity Residential", "ERP OPERATING LTD PARTNERSHIP"), ("IMC Rare Earths Ltd", "Immunocore Holdings"),
               ("Equity Residential", "VIVMARK RESIDENTIAL"), ("American Savings Bank N.A.", "AMERICAN TRUST & SAVINGS BANK"),
               ("TRT", "")]
        for a, b in bad:
            self.assertFalse(fsb.names_match(a, b), (a, b))


class StubEdgar:
    def __init__(self, tickers, subs):
        self.tickers, self.subs, self.stats = tickers, subs, {}

    def get_json(self, url, rel, max_age_s=None):
        if rel == "company_tickers.json":
            return self.tickers
        for cik, sub in self.subs.items():
            if f"CIK{cik:010d}" in url:
                return sub
        return None

    def cached(self, rel, max_age_s=None):
        return json.dumps(self.tickers).encode() if rel == "company_tickers.json" else None


class Resolve(unittest.TestCase):
    def setUp(self):
        self._gm, self._arch = fsb.GM_FACTS, fsb.ARCHIVE_CIK
        self.tmp = tempfile.TemporaryDirectory()
        fsb.GM_FACTS = Path(self.tmp.name) / "none.parquet"
        fsb.ARCHIVE_CIK = Path(self.tmp.name) / "ticker_cik.json"
        fsb.ARCHIVE_CIK.write_text(json.dumps({"ALDF": "111"}))

    def tearDown(self):
        fsb.GM_FACTS, fsb.ARCHIVE_CIK = self._gm, self._arch
        self.tmp.cleanup()

    def test_resolve(self):
        tickers = {"0": {"ticker": "TRT", "cik_str": 732026, "title": "TRIO-TECH INTERNATIONAL"},
                   "1": {"ticker": "MSGS", "cik_str": 1636519, "title": "MSG Knickerbockers Corp."}}
        subs = {1636519: {"name": "MSG Knickerbockers Corp.", "tickers": ["MSGK"],
                          "formerNames": [{"name": "Madison Square Garden Sports Corp."}]},
                111: {"name": "Aldel Financial Inc.", "formerNames": []}}
        uni = {"TRT": {"name": "TRT"}, "MSGS": {"name": "Madison Square Garden Sports Corp. Class A"},
               "ALDF": {"name": "Aldel Financial II, Inc. Class A"}, "ASBH": {"name": "American Savings Bank N.A."}}
        res = fsb.Resolver(StubEdgar(tickers, subs), uni, log=lambda *a: None)
        gm = res.gm_ciks(list(uni))
        self.assertEqual(res.resolve("TRT", gm)[:3], (732026, "TRIO-TECH INTERNATIONAL", "sec_tickers"))
        cik, name, how, _ = res.resolve("MSGS", gm)
        self.assertEqual((cik, how), (1636519, "sec_tickers+former"))
        cik, _, _, notes = res.resolve("ALDF", gm)
        self.assertIsNone(cik)
        self.assertIn("Aldel Financial Inc.", notes[0])
        self.assertIsNone(res.resolve("ASBH", gm)[0])


class Series(unittest.TestCase):
    def test_flow_series(self):
        d = fsb._date
        dur = {(d("2026-01-01"), d("2026-03-31")): 10.0, (d("2026-01-01"), d("2026-06-30")): 25.0,
               (d("2026-01-01"), d("2026-09-30")): 45.0, (d("2026-01-01"), d("2026-12-31")): 70.0}
        q, y = fsb.flow_series(dur, "flow")
        self.assertEqual(q, {(2026, 3): 10.0, (2026, 6): 15.0, (2026, 9): 20.0, (2026, 12): 25.0})
        self.assertEqual(y, {(2026, 12): 70.0})
        qa, _ = fsb.flow_series(dur, "avg")                # weighted shares: no differencing
        self.assertEqual(qa, {(2026, 3): 10.0})

    def test_same_vintage_pairing(self):
        d = fsb._date
        s, e9, e12 = d("2022-01-01"), d("2022-09-30"), d("2022-12-31")
        dur = {(s, e9): 900.0, (s, e12): 700.0}            # FY restated after a disposal; 9M never restated
        vers = {(s, e9): [("2022-11-01", 900.0)], (s, e12): [("2023-02-20", 1200.0), ("2025-02-20", 700.0)]}
        q, _ = fsb.flow_series(dur, "flow", vers)
        self.assertEqual(q[(2022, 12)], 300.0)             # 1200 − 900, not 700 − 900

    def test_nominal_month(self):
        self.assertEqual(fsb.nkey(fsb._date("2026-09-26")), (2026, 9))
        self.assertEqual(fsb.nkey(fsb._date("2026-02-01")), (2026, 1))
        self.assertEqual(fsb.tv_fy_label((2026, 1)), 2025)
        self.assertEqual(fsb.tv_fy_label((2026, 6)), 2026)
        self.assertEqual(fsb.tv_fy_label((2026, 3)), 2025)


class Record(unittest.TestCase):
    def setUp(self):
        self.cf = june_company()
        self.rec, why = fsb.build_record("JUNE", self.cf, {"sector": "Information Technology"})
        self.assertIsNone(why)

    def test_calendar_and_labels(self):
        r = self.rec
        self.assertEqual((r["fy"], r["fye"], r["fym"], r["qe"]), (2026, "2026-06-30", 6, "2026-09-30"))
        self.assertEqual(r["ql"][:3], ["Sep-26", "Jun-26", "Mar-26"])
        self.assertEqual(r["qf"][:3], ["Q1 FY27", "Q4 FY26", "Q3 FY26"])
        self.assertEqual(r["fpc"], "2027-Q1")
        self.assertEqual(r["yl"][0], 2026)
        self.assertEqual((r["src"], r["form"], r["rel"], r["cur"], r["usd"]), ("sec", "10-Q", "2026-10-28", "USD", 1.0))

    def test_quarters(self):
        q = self.rec["q"]
        self.assertEqual(q["rev"][:5], [150_000_000, 140_000_000, 120_000_000, 110_000_000, 100_000_000])
        self.assertEqual(q["capex"][:5], [9_000_000, 8_000_000, 7_000_000, 6_000_000, 5_000_000])     # positive
        self.assertEqual(q["fcf"][:5], [31_000_000, 42_000_000, 23_000_000, 34_000_000, 25_000_000])  # ocf − capex
        self.assertEqual(q["ebitda"][:2], [33_000_000, 32_000_000])   # oi + D&A; Q4 = (96 − 66) + (8 − 6)
        self.assertEqual(q["ta"][:2], [1_040_000_000, 1_030_000_000])

    def test_split_and_q4_eps(self):
        q = self.rec["q"]
        # 2:1 split seen in the Sep-26 10-Q: Dec-25 / Mar-26 EPS (filed before) halve; Q4 = NI / Q4 shares
        self.assertEqual(q["eps"][0], 0.8)
        self.assertEqual(q["eps"][2], 0.6)
        self.assertEqual(q["eps"][3], 0.55)
        self.assertEqual(q["eps"][4], 0.5)
        self.assertAlmostEqual(q["eps"][1], 15e6 / 20e6, places=4)

    def test_debt(self):
        # 20 current + 180 noncurrent + 30 operating leases; the duplicate 20 under ShortTermBorrowings counts once
        self.assertEqual(self.rec["q"]["debt"][0], 230_000_000)

    def test_debt_capped_by_liabilities(self):
        gaap = {"LongTermDebt": ("USD", [F(None, "2026-03-31", 8286e6, "2026-04-29")]),
                "SecuritiesSoldUnderAgreementsToRepurchase": ("USD", [F(None, "2026-03-31", 7245e6, "2026-04-29")]),
                "Liabilities": ("USD", [F(None, "2026-03-31", 8802e6, "2026-04-29")])}
        out = fsb.debt_parts(fsb.Facts(payload(gaap), "us-gaap"), [(2026, 3)])
        self.assertEqual(out[(2026, 3)][0], 8286e6)       # repos already inside the total (mortgage REIT)

    def test_ttm_and_scalars(self):
        r = self.rec
        self.assertEqual(r["t"]["rev"][0], 150e6 + 140e6 + 120e6 + 110e6)
        self.assertEqual(r["y"]["rev"][0], 470_000_000)
        fq = r["s"]["fq"]
        self.assertEqual(fq["oi"], 30_000_000)
        self.assertAlmostEqual(fq["roe"], (16 + 11 + 12 + 15) * 1e6 / ((540 + 500) / 2 * 1e6) * 100, places=3)
        self.assertNotIn("rev", fq)                        # the arrays' first element carries it

    def test_no_split_from_eps_only_restatement(self):
        cf = june_company()
        del cf["facts"]["us-gaap"]["WeightedAverageNumberOfDilutedSharesOutstanding"]
        F = fsb.Facts(cf, "us-gaap")
        self.assertEqual(F.splits, [])

    def test_january_year_end(self):
        gaap = {"Revenues": ("USD", [F("2025-02-02", "2026-02-01", 400.0e6, "2026-03-20", "10-K", "FY"),
                                     F("2026-02-02", "2026-05-03", 110.0e6, "2026-06-01"),
                                     F("2025-02-02", "2025-05-04", 90.0e6, "2026-06-01")]),
                "NetIncomeLoss": ("USD", [F("2025-02-02", "2026-02-01", 40.0e6, "2026-03-20", "10-K", "FY")])}
        rec, why = fsb.build_record("JAN", payload(gaap), {})
        self.assertIsNone(why)
        self.assertEqual((rec["fy"], rec["fye"], rec["qe"], rec["qf"][0]), (2025, "2026-01-31", "2026-04-30", "Q1 FY26"))

    def test_shell_without_history(self):
        gaap = {"Assets": ("USD", [F(None, "2026-06-30", 1e6, "2026-08-01")])}
        rec, why = fsb.build_record("SPAC", payload(gaap), {})
        self.assertIsNone(rec)
        self.assertIn("no usable facts", why)

    def test_ifrs_annual_only(self):
        ifrs = {"Revenue": ("BRL", [F("2024-01-01", "2024-12-31", 40e9, "2025-04-17", "20-F", "FY"),
                                    F("2023-01-01", "2023-12-31", 37e9, "2025-04-17", "20-F", "FY")]),
                "ProfitLoss": ("BRL", [F("2024-01-01", "2024-12-31", 10e9, "2025-04-17", "20-F", "FY")]),
                "BasicEarningsLossPerShare": ("BRL/shares", [F("2024-01-01", "2024-12-31", 4.5, "2025-04-17", "20-F", "FY")]),
                "Assets": ("BRL", [F(None, "2024-12-31", 290e9, "2025-04-17", "20-F", "FY")])}
        rec, why = fsb.build_record("AXIA", payload(ifrs, tax="ifrs-full"), {}, usd_rate=lambda *a: 5.5)
        self.assertIsNone(why)
        self.assertEqual((rec["cur"], rec["usd"], rec["fy"], rec["form"]), ("BRL", 5.5, 2024, "20-F"))
        self.assertNotIn("q", rec)
        self.assertEqual(rec["y"]["rev"], [40_000_000_000, 37_000_000_000])
        self.assertNotIn("eps", rec["y"])                  # per ordinary share, not per ADR


class Patch(unittest.TestCase):
    def test_patch_only_over_absent_or_sec(self):
        import fetch_financials as ffin
        with tempfile.TemporaryDirectory() as d:
            key, tv_sym = ffin.shard_of("AAA"), "AAA"
            Path(d, f"{key}.json").write_text(json.dumps({tv_sym: {"cur": "USD", "q": {"rev": [1]}}}))
            rows = {tv_sym: {"src": "sec", "q": {"rev": [2]}}, "ZZZ": {"src": "sec", "q": {"rev": [3]}}}
            n = fsb.patch_shards(rows, d, log=lambda *a: None)
            got = json.loads(Path(d, f"{key}.json").read_text())
            self.assertEqual(got[tv_sym]["q"]["rev"], [1])              # TradingView record untouched
            z = json.loads(Path(d, f"{ffin.shard_of('ZZZ')}.json").read_text())
            self.assertEqual(z["ZZZ"]["q"]["rev"], [3])
            self.assertEqual(n, 1)


if __name__ == "__main__":
    unittest.main()
