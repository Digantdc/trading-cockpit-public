"""Tests for pipeline/fetch_book.py — no Gateway, no network: a test double stands in for ib_async.IB."""
import io
import json
import os
import stat
import subprocess
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace as NS
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import fetch_book as fb  # noqa: E402


def stk(sym, exch="NASDAQ", ccy="USD", con=1, primary=""):
    return NS(secType="STK", conId=con, symbol=sym, localSymbol=sym, exchange=exch, primaryExchange=primary,
              currency=ccy, multiplier="")


def opt(sym, exp="20261120", strike=200.0, right="C", con=9):
    return NS(secType="OPT", conId=con, symbol=sym, localSymbol=f"{sym}  261120C00200000", exchange="SMART",
              primaryExchange="", currency="USD", multiplier="100", lastTradeDateOrContractMonth=exp,
              strike=strike, right=right)


class Candidates(unittest.TestCase):
    def test_market_spellings(self):
        c = fb.cockpit_candidates
        self.assertEqual(c("BRK B", "STK", "NYSE", "", "USD")[0], "BRK-B")
        self.assertEqual(c("700", "STK", "SEHK", "", "HKD")[0], "0700.HK")
        self.assertEqual(c("BP.", "STK", "LSE", "", "GBP")[0], "BP..L")
        self.assertEqual(c("BT.A", "STK", "LSE", "", "GBP")[0], "BT.A.L")
        self.assertEqual(c("CCL B", "STK", "TSE", "", "CAD")[0], "CCL-B.TO")
        self.assertEqual(c("5930", "STK", "KSE", "", "KRW")[0], "005930.KS")
        self.assertEqual(c("600519", "STK", "SEHKNTL", "", "CNH")[0], "600519.SS")
        self.assertEqual(c("000001", "STK", "SEHKSZSE", "", "CNH")[0], "000001.SZ")
        self.assertEqual(c("VOLV B", "STK", "SFB", "", "SEK")[0], "VOLV-B.ST")
        self.assertEqual(c("7203", "STK", "TSEJ", "", "JPY")[0], "7203.T")

    def test_euro_listing_without_venue_tries_every_euro_suffix(self):
        cands = fb.cockpit_candidates("SAP", "STK", "SMART", "", "EUR")
        for s in ("SAP.DE", "SAP.PA", "SAP.AS"):
            self.assertIn(s, cands)

    def test_option_maps_to_underlying_not_occ_code(self):
        cands = fb.cockpit_candidates("AAPL", "OPT", "SMART", "", "USD", "AAPL  261120C00200000")
        self.assertEqual(cands, ["AAPL"])


class LockAndPort(unittest.TestCase):
    def test_lock_states(self):
        with tempfile.TemporaryDirectory() as d:
            lock = Path(d) / "options.lock"
            self.assertEqual(fb.options_lock_state(lock)[0], "free")
            lock.mkdir()
            self.assertEqual(fb.options_lock_state(lock), ("held", None))      # mkdir done, pid not yet written
            (lock / "pid").write_text(str(os.getpid()))
            self.assertEqual(fb.options_lock_state(lock), ("held", os.getpid()))
            p = subprocess.Popen([sys.executable, "-c", "pass"])
            p.wait()
            (lock / "pid").write_text(str(p.pid))
            self.assertEqual(fb.options_lock_state(lock), ("stale", p.pid))

    def test_main_skips_when_lock_held_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "book_positions.json"
            buf = io.StringIO()
            with mock.patch.object(fb, "OUT", out), \
                 mock.patch.object(fb, "options_lock_state", return_value=("held", 4242)), \
                 mock.patch.object(fb, "port_open", side_effect=AssertionError("must not probe the port")), \
                 redirect_stdout(buf):
                rc = fb.main([])
            self.assertEqual(rc, 0)
            self.assertIn("SKIP", buf.getvalue())
            self.assertIn("0 IBKR requests", buf.getvalue())
            self.assertFalse(out.exists())

    def test_main_gateway_down_exits_zero(self):
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "book_positions.json"
            buf = io.StringIO()
            with mock.patch.object(fb, "OUT", out), \
                 mock.patch.object(fb, "options_lock_state", return_value=("free", None)), \
                 mock.patch.object(fb, "port_open", return_value=False), redirect_stdout(buf):
                rc = fb.main([])
            self.assertEqual(rc, 0)
            self.assertIn("gateway down", buf.getvalue())
            self.assertFalse(out.exists())


class Merge(unittest.TestCase):
    def test_positions_join_portfolio_and_drop_zero(self):
        positions = [NS(account="U1", contract=stk("NVDA", con=1), position=10.0, avgCost=100.0),
                     NS(account="U1", contract=stk("GONE", con=2), position=0.0, avgCost=5.0),
                     NS(account="U1", contract=opt("AAPL", con=9), position=-2.0, avgCost=250.0)]
        portfolio = [NS(account="U1", contract=stk("NVDA", con=1), position=10.0, marketPrice=120.0,
                        marketValue=1200.0, averageCost=100.0, unrealizedPNL=200.0)]
        rows = fb.merge_positions(positions, portfolio)
        self.assertEqual([r["cockpit_symbol"] for r in rows], ["NVDA", "AAPL"])
        nv, ap = rows
        self.assertEqual((nv["qty"], nv["market_value"], nv["unrealized_pnl"]), (10.0, 1200.0, 200.0))
        self.assertEqual((ap["expiry"], ap["strike"], ap["right"], ap["underlying"], ap["multiplier"]),
                         ("2026-11-20", 200.0, "C", "AAPL", 100.0))
        self.assertIsNone(ap["market_value"])
        self.assertNotIn("U1", json.dumps(rows))


class Account(unittest.TestCase):
    def test_group_ledger_rows_do_not_double_count(self):
        # live 2026-10-19: the summary's $LEDGER rows carry a group name, the updates stream repeats them per account
        rows = [NS(account="U1", tag="NetLiquidation", value="1000", currency="SGD"),
                NS(account="U1", tag="TotalCashValue", value="-600", currency="SGD"),
                NS(account="All", tag="CashBalance", value="-469.0", currency="USD"),
                NS(account="All", tag="TotalCashBalance", value="-469.0", currency="USD"),
                NS(account="All", tag="ExchangeRate", value="1.28", currency="USD"),
                NS(account="U1", tag="CashBalance", value="-469.0", currency="USD"),
                NS(account="U1", tag="CashBalance", value="0.5", currency="SGD"),
                NS(account="U1", tag="CashBalance", value="-600", currency="BASE"),
                NS(account="U1", tag="NetLiquidation", value="1000", currency="SGD")]
        acct, base, fx, cash = fb.summarize_account(rows, ["U1"])
        self.assertEqual(base, "SGD")
        self.assertEqual(acct["net_liq"], 1000.0)
        self.assertEqual(acct["cash"], -600.0)
        self.assertEqual(cash, {"USD": -469.0, "SGD": 0.5})
        self.assertEqual(fx, {"USD": 1.28, "SGD": 1.0})

    def test_hash_is_salted_and_never_the_id(self):
        h1 = fb.account_hash(["U1234567"], b"a" * 32)
        h2 = fb.account_hash(["U1234567"], b"b" * 32)
        self.assertEqual(len(h1), 12)
        self.assertNotEqual(h1, h2)
        self.assertNotIn("1234567", h1)
        self.assertIsNone(fb.account_hash([], b"a" * 32))


class FakeIB:
    """ib_async.IB stand-in: records every call; reqMktData / accountSummary() must never be reached."""
    def __init__(self):
        self.calls = []
        self.wrapper = NS(acctSummary={}, portfolio={}, accountValues={})
        self.RequestTimeout = 0

    def connect(self, host, port, clientId, timeout, readonly, fetchFields):
        self.calls.append(("connect", readonly, fetchFields, clientId))

    def managedAccounts(self):
        return ["U9"]

    def positions(self):
        return [NS(account="U9", contract=stk("NVDA", con=1), position=5.0, avgCost=90.0)]

    def reqAccountSummary(self):
        self.calls.append(("reqAccountSummary",))
        self.wrapper.acctSummary = {1: NS(account="U9", tag="NetLiquidation", value="5000", currency="USD")}

    def accountSummary(self, account=""):
        raise AssertionError("accountSummary() re-sends reqAccountSummary when empty — read the wrapper instead")

    def reqAccountUpdates(self, account=""):
        self.calls.append(("reqAccountUpdates", account))
        self.wrapper.portfolio = {"U9": {1: NS(account="U9", contract=stk("NVDA", con=1), position=5.0,
                                                marketPrice=100.0, marketValue=500.0, averageCost=90.0,
                                                unrealizedPNL=50.0)}}
        self.wrapper.accountValues = {1: NS(account="U9", tag="TotalCashValue", value="4500", currency="USD")}

    def reqMktData(self, *a, **k):
        raise AssertionError("no market data, ever")

    def disconnect(self):
        self.calls.append(("disconnect",))


class Live(unittest.TestCase):
    def setUp(self):
        try:
            import ib_async.ib  # noqa: F401
        except ImportError:                                   # keep the test independent of the library
            pkg = types.ModuleType("ib_async")
            sub = types.ModuleType("ib_async.ib")
            sub.StartupFetchNONE = 0
            pkg.ib = sub
            sys.modules.setdefault("ib_async", pkg)
            sys.modules.setdefault("ib_async.ib", sub)

    def test_three_requests_readonly_no_market_data(self):
        ib = FakeIB()
        res = fb.fetch_live(ib, client_id=17)
        self.assertEqual(res["requests"], 3)
        self.assertLessEqual(res["requests"], fb.MAX_REQUESTS)
        kinds = [c[0] for c in ib.calls]
        self.assertEqual(kinds, ["connect", "reqAccountSummary", "reqAccountUpdates", "disconnect"])
        _, readonly, fetch_fields, cid = ib.calls[0]
        self.assertTrue(readonly)
        from ib_async.ib import StartupFetchNONE
        self.assertEqual(fetch_fields, StartupFetchNONE)
        self.assertEqual(cid, 17)
        self.assertGreater(ib.RequestTimeout, 0)            # the library default 0 waits forever
        doc = fb.build_doc(res["accounts"], res["positions"], res["portfolio"], res["values"], b"s" * 32, res["requests"])
        self.assertEqual(doc["account"]["net_liq"], 5000.0)
        self.assertEqual(doc["positions"][0]["market_value"], 500.0)
        self.assertNotIn("U9", json.dumps(doc))

    def test_summary_line_names_no_symbol_and_no_amount(self):
        doc = {"positions": [{"sec_type": "STK", "cockpit_symbol": "ZZTEST", "currency": "USD", "market_value": 123456.78}],
               "account": {"net_liq": 987654.32}, "requests": 3}
        line = fb.summary_line(doc)
        self.assertNotIn("ZZTEST", line)
        self.assertNotIn("123456", line)
        self.assertNotIn("987654", line)

    def test_main_ok_path_writes_private_file_and_dry_run_does_not(self):
        payload = {"accounts": ["U9"], "requests": 3, "notes": [],
                   "positions": [NS(account="U9", contract=stk("NVDA", con=1), position=5.0, avgCost=90.0)],
                   "portfolio": [], "values": [NS(account="U9", tag="NetLiquidation", value="5000", currency="USD")]}
        with tempfile.TemporaryDirectory() as d:
            out = Path(d) / "book_positions.json"
            for argv, expect in ((["--dry-run"], False), ([], True)):
                buf = io.StringIO()
                with mock.patch.object(fb, "OUT", out), mock.patch.object(fb, "SALT", Path(d) / "salt"), \
                     mock.patch.object(fb, "options_lock_state", return_value=("free", None)), \
                     mock.patch.object(fb, "port_open", return_value=True), \
                     mock.patch.object(fb, "_run_bounded", side_effect=lambda cls, q: q.put(("ok", payload))), \
                     redirect_stdout(buf):
                    self.assertEqual(fb.main(argv), 0)
                self.assertEqual(out.exists(), expect, argv)
                self.assertNotIn("NVDA", buf.getvalue())
            doc = json.loads(out.read_text())
            self.assertEqual(stat.S_IMODE(out.stat().st_mode), 0o600)
            self.assertEqual(stat.S_IMODE((Path(d) / "salt").stat().st_mode), 0o600)
            self.assertEqual(doc["requests"], 3)
            self.assertEqual(doc["positions"][0]["cockpit_symbol"], "NVDA")
            self.assertNotIn("U9", out.read_text())

    def test_write_is_private_mode(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.json"
            fb.write_atomic({"a": 1}, p)
            self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
