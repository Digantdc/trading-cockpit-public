#!/usr/bin/env python3
"""fetch_book.py — the live IBKR book, read-only -> data/book_positions.json (PRIVATE). Lane F2, 2026-10-19.

WHAT IT WRITES
  data/book_positions.json
    {as_of, source:"ibkr", account_hash, n_accounts, base_ccy, account{net_liq, cash, gross_pos, init_margin,
     maint_margin, excess_liq, available_funds, buying_power, cushion}, fx{ccy: base per 1 unit}, cash_by_ccy{ccy: amt},
     positions:[{symbol, local_symbol, sec_type, exchange, primary_exchange, currency, qty, avg_cost, multiplier,
                 market_price, market_value, unrealized_pnl, underlying, cockpit_symbol, candidates,
                 expiry, strike, right}],
     requests, notes}
  data/ is gitignored, never rsynced into web_public/, and not in any backup tarball. This script prints counts only —
  never a symbol, an amount or an account id — because its log lines can travel (run logs, cockpit logs, notices).

REQUEST BUDGET — at most 3 per run, one after another, none of them market data:
  1. positions        ib_async sends reqPositions on every connect (unconditionally); fetchFields=StartupFetchNONE
                      stops the other startup requests (open/completed orders, account updates, sub-accounts, executions)
  2. account summary  reqAccountSummary: NetLiquidation, TotalCashValue, margin, and the per-currency ledger rows
                      (ExchangeRate, CashBalance) for every account on the login
  3. account updates  reqAccountUpdates(one account): IBKR's own marks — marketPrice / marketValue / unrealizedPNL
                      per position. Account data, not a market-data line: no subscription, no snapshot, no fee.
  No reqMktData, no snapshot=True (usage-billed), no greeks, no contract lookups. readonly=True: no order can be sent.
  Option positions are mapped to their underlying from the contract itself (contract.symbol), never by a lookup.

WHEN IT SKIPS (exit 0; the previous file is left exactly as it was)
  * data/run_state/options.lock is held by a live run_options.sh — the options walk owns the request budget
  * 127.0.0.1:4001 is closed (Gateway down), or the API does not finish the handshake inside the hard cap

ACCOUNT ID: never written anywhere. account_hash = HMAC-SHA256(local salt, id)[:12], the salt is data/book_salt
(created once, mode 0600) so the hash cannot be reversed by trying every account number.

Run:  python3 pipeline/fetch_book.py [--dry-run]       (env IBKR_BOOK_CLIENTID, default 17 — 12 options, 13 ibkr_source,
      14 ibd_history, 15 gateway_watch, 16 secdef_probe and 20+i option workers are taken)
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import hashlib
import hmac
import json
import os
import queue
import re
import secrets
import socket
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "book_positions.json"
SALT = ROOT / "data" / "book_salt"
LOCK = ROOT / "data" / "run_state" / "options.lock"
HOST = "127.0.0.1"
PORT = int(os.environ.get("IBKR_BOOK_PORT", "4001"))
CLIENT_ID = int(os.environ.get("IBKR_BOOK_CLIENTID", "17"))
CONNECT_TIMEOUT = 15          # handshake + the startup positions request
REQUEST_TIMEOUT = 20          # ib.RequestTimeout — the library default 0 means "wait forever"
HARD_CAP = 75                 # wall-clock cap on the whole IBKR conversation (daemon thread)
MAX_REQUESTS = 3

SUMMARY_TAGS = {              # IBKR tag -> our key (base currency)
    "NetLiquidation": "net_liq", "TotalCashValue": "cash", "GrossPositionValue": "gross_pos",
    "InitMarginReq": "init_margin", "MaintMarginReq": "maint_margin", "ExcessLiquidity": "excess_liq",
    "AvailableFunds": "available_funds", "BuyingPower": "buying_power", "Cushion": "cushion",
    "EquityWithLoanValue": "equity_with_loan", "SettledCash": "settled_cash",
}

# ---------------------------------------------------------------- IBKR contract -> cockpit symbol
US_VENUES = {"NASDAQ", "NYSE", "ARCA", "AMEX", "BATS", "BYX", "ISLAND", "IEX", "NYSENAT", "PINK", "SMART", "BEX",
             "CBOE", "PSX", "CHX", "DRCTEDGE", "EDGEA", "EDGX", "LTSE", "MEMX", "PEARL", "TPLUS1", "IBKRATS",
             "OTCLNKECN", "NYSEAMERICAN", "NASDAQGS", "NASDAQGM", "NASDAQCM"}
EXCH_SUFFIX = {
    "SEHK": ".HK", "TSEJ": ".T", "TSE.JPN": ".T", "NSE": ".NS", "BSE": ".BO", "KSE": ".KS", "KOSDAQ": ".KQ",
    "TWSE": ".TW", "TPEX": ".TWO", "SGX": ".SI", "ASX": ".AX", "SEHKNTL": ".SS", "SEHKSZSE": ".SZ", "SSE": ".SS",
    "SZSE": ".SZ", "TSE": ".TO", "VENTURE": ".V", "LSE": ".L", "LSEETF": ".L", "IBIS": ".DE", "IBIS2": ".DE",
    "FWB": ".DE", "FWB2": ".DE", "XETRA": ".DE", "SBF": ".PA", "AEB": ".AS", "BVME": ".MI", "BM": ".MC",
    "EBS": ".SW", "SWX": ".SW", "VIRTX": ".SW", "SFB": ".ST", "CPH": ".CO", "OSE": ".OL", "WSE": ".WA",
    "HEX": ".HE", "HMB": ".DE",
}
CCY_SUFFIXES = {
    "USD": [""], "HKD": [".HK"], "JPY": [".T"], "INR": [".NS", ".BO"], "KRW": [".KS", ".KQ"], "TWD": [".TW", ".TWO"],
    "CAD": [".TO", ".V"], "SGD": [".SI"], "AUD": [".AX"], "CNH": [".SS", ".SZ"], "CNY": [".SS", ".SZ"],
    "GBP": [".L"], "GBX": [".L"], "EUR": [".DE", ".PA", ".AS", ".MI", ".MC", ".HE"], "CHF": [".SW"],
    "SEK": [".ST"], "DKK": [".CO"], "NOK": [".OL"], "PLN": [".WA"],
}
DERIV = {"OPT", "FOP", "WAR", "IOPT"}


def _root(sym: str, suffix: str) -> str:
    """The cockpit's spelling of an IBKR root on one market (see rotation.json): Hong Kong pads to 4 digits, Korea and
    China to 6, London keeps IBKR's dots exactly (BP. -> BP..L, BT.A -> BT.A.L), everyone else turns a share-class
    space or dot into a dash (BRK B -> BRK-B, CCL.B -> CCL-B.TO, VOLV B -> VOLV-B.ST)."""
    s = (sym or "").strip().upper()
    if not s:
        return ""
    if suffix == ".HK":
        return f"{int(s):04d}" if s.isdigit() else s
    if suffix in (".KS", ".KQ", ".SS", ".SZ"):
        return s.zfill(6) if s.isdigit() else s
    if suffix == ".L":
        return s.replace(" ", ".")
    return re.sub(r"[ .]+", "-", s)


def cockpit_candidates(symbol: str, sec_type: str = "STK", exchange: str = "", primary_exchange: str = "",
                       currency: str = "", local_symbol: str = "") -> list[str]:
    """Every plausible cockpit symbol for an IBKR contract, most likely first. For an option (OPT/FOP/WAR) the
    contract's own symbol IS the underlying's root, so the same rules map it to the underlying stock. China A-shares
    pick .SS / .SZ by the code's first digit (6 = Shanghai). The builder keeps the first one the boards know."""
    ccy = (currency or "").upper()
    venues = [v.upper() for v in (primary_exchange, exchange) if v]
    suffixes: list[str] = []
    for v in venues:
        if v in EXCH_SUFFIX:
            suffixes.append(EXCH_SUFFIX[v])
        elif v in US_VENUES and ccy in ("USD", ""):
            suffixes.append("")
    suffixes += CCY_SUFFIXES.get(ccy, [""])
    roots = [r for r in dict.fromkeys([symbol or "", local_symbol or ""]) if r]
    if (sec_type or "").upper() in DERIV:
        roots = roots[:1]                     # an option's localSymbol is the OCC code, not a stock root
    out: list[str] = []
    for suf in dict.fromkeys(suffixes):
        for r in roots:
            root = _root(r, suf)
            if not root:
                continue
            if suf in (".SS", ".SZ") and root.isdigit():
                suf_cn = ".SS" if root.startswith("6") else ".SZ"
                cand = root + suf_cn
            else:
                cand = root + suf
            if cand not in out:
                out.append(cand)
    return out


# ---------------------------------------------------------------- pure helpers (tested without a Gateway)
def options_lock_state(lock_dir: Path | None = None) -> tuple[str, int | None]:
    """('free' | 'held' | 'stale', pid). run_options.sh takes its lock with mkdir and writes the pid a moment later,
    so a lock directory WITHOUT a readable pid counts as held (a run that is just starting), never as stale."""
    p = Path(lock_dir or LOCK)
    if not p.is_dir():
        return "free", None
    try:
        pid = int((p / "pid").read_text().strip())
    except (OSError, ValueError):
        return "held", None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return "stale", pid
    except PermissionError:
        return "held", pid
    return "held", pid


def port_open(host: str | None = None, port: int | None = None, timeout: float = 2.0) -> bool:
    """Raw TCP connect, no application data (gateway_watch.probe_socket's probe)."""
    try:
        with contextlib.closing(socket.create_connection((host or HOST, port or PORT), timeout=timeout)):
            return True
    except OSError:
        return False


def load_salt(path: Path | None = None) -> bytes:
    path = path or SALT
    try:
        s = path.read_text().strip()
        if len(s) >= 32:
            return s.encode()
    except OSError:
        pass
    s = secrets.token_hex(16)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(s + "\n")
    return s.encode()


def account_hash(accounts, salt: bytes) -> str | None:
    ids = sorted(a for a in (accounts or []) if a)
    if not ids:
        return None
    return hmac.new(salt, "|".join(ids).encode(), hashlib.sha256).hexdigest()[:12]


def _num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x and abs(x) != float("inf") else None


def _g(o, k, d=None):
    return o.get(k, d) if isinstance(o, dict) else getattr(o, k, d)


def contract_fields(c) -> dict:
    sec = str(_g(c, "secType") or "").upper()
    d = {
        "con_id": int(_g(c, "conId") or 0) or None,
        "symbol": str(_g(c, "symbol") or ""),
        "local_symbol": str(_g(c, "localSymbol") or ""),
        "sec_type": sec,
        "exchange": str(_g(c, "exchange") or ""),
        "primary_exchange": str(_g(c, "primaryExchange") or ""),
        "currency": str(_g(c, "currency") or ""),
        "multiplier": _num(_g(c, "multiplier")) or 1.0,
    }
    if sec in DERIV:
        exp = str(_g(c, "lastTradeDateOrContractMonth") or "")
        d["expiry"] = f"{exp[:4]}-{exp[4:6]}-{exp[6:8]}" if re.fullmatch(r"\d{8}", exp) else (exp or None)
        d["strike"] = _num(_g(c, "strike"))
        d["right"] = (str(_g(c, "right") or "")[:1].upper() or None)
        d["underlying"] = d["symbol"]
    else:
        d["underlying"] = d["symbol"]
    cands = cockpit_candidates(d["symbol"], sec, d["exchange"], d["primary_exchange"], d["currency"],
                               d["local_symbol"])
    d["cockpit_symbol"] = cands[0] if cands else None
    d["candidates"] = cands
    return d


def merge_positions(positions, portfolio) -> list[dict]:
    """positions (reqPositions: account, contract, position, avgCost) + portfolio items (reqAccountUpdates:
    contract, position, marketPrice, marketValue, averageCost, unrealizedPNL, account) -> one dict per
    (account, conId). The portfolio stream also carries rows reqPositions has (same conId); a portfolio row with no
    position row is kept too (IBKR sometimes lists a just-closed line only there). Zero quantities are dropped.
    The account id is used for the join only and never copied into the output."""
    rows: dict = {}
    for p in positions or []:
        c = _g(p, "contract")
        f = contract_fields(c)
        key = (_g(p, "account"), f["con_id"] or (f["symbol"], f.get("expiry"), f.get("strike"), f.get("right")))
        f.update(qty=_num(_g(p, "position")), avg_cost=_num(_g(p, "avgCost")),
                 market_price=None, market_value=None, unrealized_pnl=None)
        rows[key] = f
    for it in portfolio or []:
        c = _g(it, "contract")
        f = contract_fields(c)
        key = (_g(it, "account"), f["con_id"] or (f["symbol"], f.get("expiry"), f.get("strike"), f.get("right")))
        r = rows.get(key)
        if r is None:
            f.update(qty=_num(_g(it, "position")), avg_cost=_num(_g(it, "averageCost")))
            rows[key] = r = f
        r["market_price"] = _num(_g(it, "marketPrice"))
        r["market_value"] = _num(_g(it, "marketValue"))
        r["unrealized_pnl"] = _num(_g(it, "unrealizedPNL"))
        if r.get("avg_cost") is None:
            r["avg_cost"] = _num(_g(it, "averageCost"))
        for k in ("exchange", "primary_exchange"):
            if not r.get(k) and f.get(k):
                r[k] = f[k]
        if f.get("candidates") and r.get("candidates") != f["candidates"] and (f["exchange"] or f["primary_exchange"]):
            # the portfolio stream carries the listing venue more often than reqPositions; re-rank candidates
            r["candidates"] = list(dict.fromkeys(f["candidates"] + (r.get("candidates") or [])))
            r["cockpit_symbol"] = r["candidates"][0]
    out = [r for r in rows.values() if r.get("qty")]
    out.sort(key=lambda r: (r["sec_type"] != "STK", r.get("cockpit_symbol") or "", r.get("expiry") or "",
                            r.get("strike") or 0, r.get("right") or ""))
    return out


def summarize_account(values, accounts=None) -> tuple[dict, str | None, dict, dict]:
    """AccountValue rows (account, tag, value, currency) from the summary and the account-updates stream ->
    (account{key: base-ccy float}, base_ccy, fx{ccy: base per unit}, cash_by_ccy{ccy: amount}).

    The summary's $LEDGER rows arrive under a GROUP name (not the account id) while the updates stream repeats the
    same ledger under the account itself, so a naive per-account sum counts every currency twice (seen live
    2026-10-19: USD cash at 2x). Rows from the login's own accounts are read first; group-level rows only fill a
    tag/currency no account row supplied. Several accounts are summed per tag in their base currency."""
    real = {a for a in (accounts or []) if a}
    rows = list(values or [])
    own = [v for v in rows if not real or _g(v, "account") in real]
    group = [v for v in rows if real and _g(v, "account") not in real]
    acct: dict = {}
    seen: set = set()
    base = None
    fx: dict = {}
    cash: dict = {}
    for pass_no, batch in ((1, own), (2, group)):
        for v in batch:
            tag, cur, acc = str(_g(v, "tag") or ""), str(_g(v, "currency") or ""), _g(v, "account")
            x = _num(_g(v, "value"))
            if x is None:
                continue
            if tag == "ExchangeRate" and cur and cur != "BASE":
                fx.setdefault(cur, x)
            elif tag in ("CashBalance", "TotalCashBalance") and cur and cur != "BASE":
                key = (acc, "cash", cur) if pass_no == 1 else ("*", "cash", cur)
                if key in seen or (pass_no == 2 and any(k[1:] == ("cash", cur) for k in seen)):
                    continue
                seen.add(key)
                cash[cur] = cash.get(cur, 0.0) + x
            elif tag in SUMMARY_TAGS and cur not in ("", "BASE"):
                k = SUMMARY_TAGS[tag]
                key = (acc, k) if pass_no == 1 else ("*", k)
                if key in seen or (pass_no == 2 and any(s[1:] == (k,) for s in seen)):
                    continue               # the summary and the updates stream both send it: count each account once
                seen.add(key)
                if tag == "NetLiquidation":
                    base = base or cur
                acct[k] = (x if k == "cushion" else acct.get(k, 0.0) + x)
    if base and base not in fx:
        fx[base] = 1.0
    return acct, base, fx, {k: round(v, 2) for k, v in cash.items() if abs(v) >= 0.005}


def build_doc(accounts, positions, portfolio, values, salt: bytes, requests: int, now=None, notes=None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    acct, base, fx, cash = summarize_account(values, accounts)
    rows = merge_positions(positions, portfolio)
    for r in rows:
        r.pop("con_id", None)
    return {
        "as_of": now.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": "ibkr",
        "private": True,
        "account_hash": account_hash(accounts, salt),
        "n_accounts": len([a for a in (accounts or []) if a]),
        "base_ccy": base,
        "account": {k: round(v, 4 if k == "cushion" else 2) for k, v in acct.items()},
        "fx": fx,
        "cash_by_ccy": cash,
        "positions": rows,
        "requests": requests,
        "notes": list(notes or []),
        "method": ("Read-only IB Gateway pull: reqPositions + reqAccountSummary + reqAccountUpdates (IBKR's own marks). "
                   "No market-data request, no snapshot, no greeks. avg_cost is IBKR's figure per unit "
                   "(options: per contract, i.e. already x multiplier); market_value is in the position's currency."),
    }


def write_atomic(doc: dict, path: Path | None = None) -> None:
    path = path or OUT
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(doc, f, indent=1, sort_keys=False)
        f.write("\n")
    os.replace(tmp, path)


def summary_line(doc: dict) -> str:
    pos = doc.get("positions") or []
    n_stk = sum(1 for p in pos if p.get("sec_type") == "STK")
    deriv = [p for p in pos if p.get("sec_type") in DERIV]
    unders = {p.get("cockpit_symbol") or p.get("underlying") for p in deriv}
    other = len(pos) - n_stk - len(deriv)
    ccys = {p.get("currency") for p in pos if p.get("currency")}
    marks = sum(1 for p in pos if p.get("market_value") is not None)
    return (f"fetch_book: OK {len(pos)} position(s) ({n_stk} stock, {len(deriv)} option on {len(unders)} underlying"
            f"{'s' if len(unders) != 1 else ''}{f', {other} other' if other else ''}) · {len(ccys)} currenc"
            f"{'ies' if len(ccys) != 1 else 'y'} · IBKR marks on {marks}/{len(pos)} · account summary "
            f"{'yes' if doc.get('account', {}).get('net_liq') is not None else 'NO'} · {doc.get('requests')} IBKR "
            f"request(s), 0 market-data")


def _prev_as_of(path: Path | None = None) -> str:
    try:
        return json.loads((path or OUT).read_text()).get("as_of") or "never"
    except (OSError, ValueError):
        return "never"


# ---------------------------------------------------------------- the IBKR conversation
def fetch_live(ib, host: str | None = None, port: int | None = None, client_id: int | None = None) -> dict:
    """Runs the three requests on an ib_async IB() (or a test double with the same methods). Returns the raw parts;
    `requests` counts every request this function caused, the connect-time reqPositions included."""
    from ib_async.ib import StartupFetchNONE   # local import: tests pass a double and never touch ib_async
    requests = 0
    notes = []
    ib.RequestTimeout = REQUEST_TIMEOUT
    ib.connect(host or HOST, port or PORT, clientId=client_id or CLIENT_ID, timeout=CONNECT_TIMEOUT, readonly=True,
               fetchFields=StartupFetchNONE)
    requests += 1                                   # reqPositions, sent by connect itself
    try:
        accounts = list(ib.managedAccounts() or [])
        positions = list(ib.positions() or [])
        values = []
        try:
            requests += 1                           # request 2 (counted before the call: a timeout still sent it)
            ib.reqAccountSummary()
            # read the wrapper, NOT ib.accountSummary(): that accessor re-sends reqAccountSummary when it is empty
            values += list(getattr(ib.wrapper, "acctSummary", {}).values())
        except Exception as e:                      # noqa: BLE001 — a summary failure must not lose the positions
            notes.append(f"account summary failed: {type(e).__name__}")
        portfolio = []
        main = accounts[0] if accounts else ""
        if main and requests < MAX_REQUESTS:
            try:
                requests += 1                       # request 3
                ib.reqAccountUpdates(main)
                portfolio = list(getattr(ib.wrapper, "portfolio", {}).get(main, {}).values())
                values += [v for v in getattr(ib.wrapper, "accountValues", {}).values()
                           if getattr(v, "account", main) == main]
            except Exception as e:                  # noqa: BLE001
                notes.append(f"account updates failed: {type(e).__name__}")
        if len(accounts) > 1:
            notes.append(f"{len(accounts)} accounts on this login: IBKR marks come from the first only; the others' "
                         "values are estimated by the builder from board closes")
        return {"accounts": accounts, "positions": positions, "portfolio": portfolio, "values": values,
                "requests": requests, "notes": notes}
    finally:
        with contextlib.suppress(Exception):
            ib.disconnect()


def _run_bounded(ib_cls, out: queue.Queue) -> None:
    try:
        out.put(("ok", fetch_live(ib_cls())))
    except Exception as e:                          # noqa: BLE001
        out.put(("error", f"{type(e).__name__}: {str(e)[:160]}"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--dry-run", action="store_true", help="fetch and print the summary line, write nothing")
    args = ap.parse_args(argv)

    state, pid = options_lock_state()
    if state == "held":
        print(f"fetch_book: SKIP — run_options.sh holds data/run_state/options.lock"
              f"{f' (pid {pid})' if pid else ''}; 0 IBKR requests; positions left as of {_prev_as_of()}")
        return 0
    stale_note = [f"options.lock was stale (pid {pid} gone)"] if state == "stale" else []
    if not port_open():
        print(f"fetch_book: gateway down — {HOST}:{PORT} closed; 0 IBKR requests; positions left as of "
              f"{_prev_as_of()}")
        return 0

    # ib_async must be imported in the MAIN thread: its eventkit dependency looks up the event loop at import time
    # and Python 3.13 raises "no current event loop" from any other thread (same trap gateway_watch.py documents).
    try:
        from ib_async import IB
        import ib_async.ib  # noqa: F401 — StartupFetchNONE, imported by fetch_live inside the thread
    except ImportError as e:
        print(f"fetch_book: ib_async not importable ({e}); 0 IBKR requests; positions left as of {_prev_as_of()}")
        return 0
    out: queue.Queue = queue.Queue()
    th = threading.Thread(target=_run_bounded, args=(IB, out), daemon=True)
    th.start()
    th.join(HARD_CAP)
    if th.is_alive():
        print(f"fetch_book: gateway not answering — no reply inside {HARD_CAP}s (port open; wedged or logging in); "
              f"≤{MAX_REQUESTS} IBKR requests; positions left as of {_prev_as_of()}")
        return 0
    kind, payload = out.get()
    if kind != "ok":
        print(f"fetch_book: gateway not answering — {payload}; positions left as of {_prev_as_of()}")
        return 0
    doc = build_doc(payload["accounts"], payload["positions"], payload["portfolio"], payload["values"],
                    load_salt(), payload["requests"], notes=stale_note + payload["notes"])
    if not doc["positions"] and not doc["account"]:
        print(f"fetch_book: empty answer (no positions, no account values) — file not replaced; "
              f"{payload['requests']} IBKR request(s)")
        return 0
    line = summary_line(doc)
    if args.dry_run:
        print(line + " · DRY RUN, nothing written")
        return 0
    write_atomic(doc)
    print(line + " · data/book_positions.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
