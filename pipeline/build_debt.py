#!/usr/bin/env python3
"""build_debt.py — Company view ▸ Bonds ▸ debt stack: every SEC filer's borrowings, facilities and financing events.

Lane L1 debt-sec, 2026-11-12 (brief state/briefs/debt-sec-build.md, state DEBT_STATE.md). Two layers:

  1. SEC XBRL frames (one call = one concept, one period, EVERY filer): debt totals, current vs long-term, commercial
     paper, converts, secured/unsecured, leases, revolver capacity, cash, weighted-average rate, the 10-K maturity
     ladder, purchase obligations; interest expense (trailing 12 months from quarters + the year) and interest paid.
  2. Per-instrument facts for every company with >= $100M of debt by the frames (or a curated ledger file, or a large
     foreign filer the USD frames miss): the latest 10-Q/10-K/20-F/40-F XBRL instance, read for the facts on
     DebtInstrumentAxis / LongtermDebtTypeAxis / LineOfCreditFacilityAxis / ShortTermDebtTypeAxis / CreditFacilityAxis
     (IFRS: any Borrowing|Debt|Loan|Notes|Facility axis) with RecourseStatusAxis (recourse vs non-recourse),
     VariableRateAxis (base + spread) and SubsequentEventTypeAxis. Instances are parsed and DISCARDED (1-15 MB each);
     only the extracted facts are kept, per accession: data/debt_cache/<cik>/<accession>.json. Member labels come from
     the filing's label linkbase, else from the member name (A20319.75SeniorNotesMember -> "2031 9.75% Senior Notes").
  3. Financing events: every 8-K / 8-K/A of the last 24 months with Item 1.01, 1.02, 2.03 or 2.04; for 2.03/2.04 the
     primary document is read once (excerpt cached in data/debt_cache/<cik>/x8k.json, the document is not kept).
  4. The curated ledger data/debt_ledger/<SYM>.json (validated by debt_ledger_check.check) is merged: facilities are
     matched to XBRL rows by xbrl_member, else by normalised name. XBRL wins for drawn amount and effective rate when
     its period is newer; the ledger wins for structure (recourse, borrower, backing, collateral, lenders).

Output (the UI, web/company_debt.js, reads exactly this): web/data/debt/index.json {"meta", "b": {SYM: bucket}} and
web/data/debt/b<k>.json for k = 0..63, bucket = zlib.crc32(SYM) % 64. Money in MILLIONS of the record's ccy, rates in
PERCENT, spreads and fees in basis points. Null keys are dropped. No fair values anywhere.

Usage:
  python3 pipeline/build_debt.py crawl              # full first crawl (detached: nohup ... > logs/build_debt.log &)
  python3 pipeline/build_debt.py nightly --budget-s 600   # run_close_refresh.sh: new filers since the last run
  python3 pipeline/build_debt.py build [--offline]  # rebuild the pack from the caches (+ frames refresh unless offline)
  python3 pipeline/build_debt.py crawl --only CRWV,ORCL   # process just these, then rebuild the whole pack
Progress/checkpoint: data/debt_cache/_progress.json (resume-safe: every finished company is a cache file).
SEC: one shared limiter at 5 req/s (research lanes fetch at 1.5 req/s beside it; SEC caps an address at 10/s);
an EdgarBlocked (403 twice) stops fetching, and the pack is still written from what is cached.
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import gzip
import io
import json
import re
import sys
import threading
import time
import zlib
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from build_earnings_ledger import (CACHE as EDGAR_CACHE, DAILY_IDX_URL, SUB_URL, Edgar,  # noqa: E402
                                   EdgarBlocked, atomic_write_bytes, atomic_write_json, et_today, load_cik_map,
                                   norm_us, parse_form_index, sub_rel)
from build_backlog import home_aliases, load_universe, tv_fx  # noqa: E402
from debt_ledger_check import check as ledger_check  # noqa: E402
from sec_filing_text import to_text  # noqa: E402
import schedules as SCH  # noqa: E402
from build_earnings_ledger import fye_month  # noqa: E402

DATA = ROOT / "data"
WEB = ROOT / "web" / "data"
CACHE = DATA / "debt_cache"
OUT = WEB / "debt"
LEDGER = DATA / "debt_ledger"
PROGRESS = CACHE / "_progress.json"

RATE = 5.0
WORKERS = 4
NB = 64
GATE_M = 100.0                    # per-instrument pass for companies owing at least this (USD millions, frames)
FOREIGN_MCAP = 1e9                # ... or no USD frames at all and a market value at least this (20-F/40-F filers)
MAX_AGE_D = 470                   # a balance older than ~15 months is not "latest"
EV_DAYS = 731
EV_MAX = 12
EV_ITEMS = {"1.01", "1.02", "2.03", "2.04"}
X_ITEMS = {"2.03", "2.04"}
X_PER_CO = 6                      # 8-K documents read per company per run (newest first)
PERIODIC = ("10-Q", "10-K", "20-F", "40-F", "10-KT", "10-QT")
PARSE_V = 1
SUB_MAX_AGE_CRAWL = 3 * 86400
SUB_MAX_AGE_NIGHTLY = 6 * 86400
FRESH_DAYS = 260
FRESH_MAX_AGE_S = 20 * 3600
BUCKET_MAX = 400 * 1024
PACK_MAX = 12 * 1024 * 1024
INST_MAX = 60                     # rows per company kept in the pack (largest first; utilities file hundreds)
VERDICT_MAX = 220
FRAMES_URL = "https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/{unit}/{period}.json"
ARCH = "https://www.sec.gov/Archives/edgar/data/{cik}/{acc}/"

# ------------------------------------------------------------------ concepts
LADDER = ("LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths",
          "LongTermDebtMaturitiesRepaymentsOfPrincipalInYearTwo",
          "LongTermDebtMaturitiesRepaymentsOfPrincipalInYearThree",
          "LongTermDebtMaturitiesRepaymentsOfPrincipalInYearFour",
          "LongTermDebtMaturitiesRepaymentsOfPrincipalInYearFive",
          "LongTermDebtMaturitiesRepaymentsOfPrincipalAfterYearFive")
# a 10-Q table opens with the rest of the fiscal year; without this row the nearest maturities vanish and every year is
# labelled one early (2026-11-30: 302 of 358 cached 10-Qs carry it). Rules in schedules.py.
REM = "LongTermDebtMaturitiesRepaymentsOfPrincipalRemainderOfFiscalYear"
DEBT_CORE = ("LongTermDebt", "LongTermDebtCurrent", "LongTermDebtNoncurrent", "DebtCurrent", "ShortTermBorrowings",
             "CommercialPaper", "DebtLongtermAndShorttermCombinedAmount", "LongTermDebtAndCapitalLeaseObligations",
             "LongTermDebtAndCapitalLeaseObligationsCurrent", "ConvertibleNotesPayable")
FR_USD = DEBT_CORE + (
    "SecuredDebt", "UnsecuredDebt",
    "OperatingLeaseLiability", "OperatingLeaseLiabilityNoncurrent", "OperatingLeaseLiabilityCurrent",
    "FinanceLeaseLiability", "FinanceLeaseLiabilityNoncurrent", "FinanceLeaseLiabilityCurrent",
    "LineOfCreditFacilityMaximumBorrowingCapacity", "LineOfCreditFacilityRemainingBorrowingCapacity", "LineOfCredit",
    "LettersOfCreditOutstandingAmount", "CashAndCashEquivalentsAtCarryingValue",
    "UnrecordedUnconditionalPurchaseObligationBalanceSheetAmount", "PurchaseObligation") + LADDER
FR_PURE = ("LongtermDebtWeightedAverageInterestRate",)
FR_INT_Q = ("InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt")
FR_INT_A = FR_INT_Q + ("InterestPaidNet",)
# IFRS (20-F) balances, mapped onto the us-gaap names the totals logic reads
IFRS_MAP = {"Borrowings": "DebtLongtermAndShorttermCombinedAmount",
            "NoncurrentPortionOfNoncurrentBorrowings": "LongTermDebtNoncurrent",
            "LongtermBorrowings": "LongTermDebt",
            "CurrentPortionOfLongtermBorrowings": "LongTermDebtCurrent",
            "CurrentPortionOfNoncurrentBorrowings": "LongTermDebtCurrent",
            "ShorttermBorrowings": "ShortTermBorrowings",
            "CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings": "DebtCurrent",
            "CashAndCashEquivalents": "CashAndCashEquivalentsAtCarryingValue",
            "LeaseLiabilities": "OperatingLeaseLiability"}
ND_WANT = set(FR_USD) | set(FR_PURE) | set(FR_INT_A) | set(IFRS_MAP) | {
    "DebtWeightedAverageInterestRate", "LineOfCreditFacilityUnusedCapacityCommitmentFeePercentage",
    "LongTermDebtMaturitiesRepaymentsOfPrincipalRemainderOfFiscalYear", "DocumentPeriodEndDate", "DocumentType"}

T_CARRY = ("DebtInstrumentCarryingAmount", "LongTermDebt", "DebtLongtermAndShorttermCombinedAmount", "LineOfCredit",
           "LongTermLineOfCredit", "LinesOfCreditCurrent", "ShortTermBorrowings", "CommercialPaper",
           "LongTermDebtNoncurrent", "SecuredDebt", "UnsecuredDebt", "SeniorNotes", "ConvertibleNotesPayable",
           "NotesPayable", "LongTermNotesPayable", "LoansPayable", "OtherLongTermDebt", "SecuredLongTermDebt",
           "LongTermDebtAndCapitalLeaseObligations", "OtherBorrowings", "DebtCurrent", "LongTermDebtCurrent",
           "Borrowings", "LongtermBorrowings", "ShorttermBorrowings", "NoncurrentPortionOfNoncurrentBorrowings",
           "BondsIssued", "NotesAndDebenturesIssued")
T_FACE = ("DebtInstrumentFaceAmount",)
T_CAP = ("LineOfCreditFacilityMaximumBorrowingCapacity", "LineOfCreditFacilityCurrentBorrowingCapacity")
T_AVAIL = ("LineOfCreditFacilityRemainingBorrowingCapacity", "DebtInstrumentUnusedBorrowingCapacityAmount")
T_LC = ("LettersOfCreditOutstandingAmount",)
T_STATED = ("DebtInstrumentInterestRateStatedPercentage", "BorrowingsInterestRate")
T_EFF = ("DebtInstrumentInterestRateEffectivePercentage", "LineOfCreditFacilityInterestRateAtPeriodEnd",
         "LongtermDebtWeightedAverageInterestRate", "DebtWeightedAverageInterestRate",
         "ShortTermDebtWeightedAverageInterestRate")
T_SPREAD = ("DebtInstrumentBasisSpreadOnVariableRate1", "DebtInstrumentBasisSpreadOnVariableRate",
            "BorrowingsAdjustmentToInterestRateBasis")
T_FEE = ("LineOfCreditFacilityUnusedCapacityCommitmentFeePercentage", "LineOfCreditFacilityCommitmentFeePercentage")
T_MAT = ("DebtInstrumentMaturityDate", "LineOfCreditFacilityExpirationDate1", "DebtInstrumentMaturityDateRangeEnd",
         "LineOfCreditFacilityExpirationDate", "BorrowingsMaturity")
T_MONEY = set(T_CARRY + T_FACE + T_CAP + T_AVAIL + T_LC)
T_RATE = set(T_STATED + T_EFF + T_SPREAD + T_FEE)
INST_WANT = T_MONEY | T_RATE | set(T_MAT)

DEBT_AXES = ("DebtInstrumentAxis", "LineOfCreditFacilityAxis", "CreditFacilityAxis", "ShortTermDebtTypeAxis",
             "LongtermDebtTypeAxis")
AX_CUSTOM = re.compile(r"Borrowing|Debt|Loan|Notes|Facility", re.I)
AX_DENY = re.compile(r"Securit|Investment|Receivable|Derivative|Hedg|Asset|Equity|Award|Plan", re.I)
AX_OK = {"RecourseStatusAxis", "VariableRateAxis", "SubsequentEventTypeAxis"}
STD_PREFIX = {"us-gaap", "srt", "ifrs-full", "dei", "country", "ecd"}
GENERIC = {"LineOfCreditMember", "SeniorNotesMember", "ConvertibleDebtMember", "ConvertibleNotesPayableMember",
           "SeniorSubordinatedNotesMember", "SubordinatedDebtMember", "NotesPayableToBanksMember", "LoansPayableMember",
           "MediumTermNotesMember", "SecuredDebtMember", "UnsecuredDebtMember", "LongTermDebtMember",
           "ShortTermDebtMember", "DebtMember", "NotesPayableOtherPayablesMember", "BondsMember", "NotesPayableMember",
           "CapitalLeaseObligationsMember", "FinanceLeaseLiabilityMember", "OtherDebtSecuritiesMember",
           "SeniorDebtObligationsMember", "DebenturesMember", "UnsecuredLongTermDebtMember", "SecuredLongTermDebtMember",
           "BankLoanObligationsMember", "OtherLongTermDebtMember", "LongTermDebtTypeDomain", "DebtInstrumentNameDomain",
           "BorrowingsMember", "BondsIssuedMember", "LoansReceivedMember", "BankBorrowingsMember", "NotesIssuedMember"}
SUBCAP = {"FixedRateCommitmentsMember", "FloatingRateCommitmentsMember"}
BASES = [(r"Sofr|SecuredOvernight", "SOFR"), (r"Sonia|SterlingOvernight", "SONIA"), (r"Euribor|EuroInterbank", "EURIBOR"),
         (r"Libor|LondonInterbank", "LIBOR"), (r"Tibor|TokyoInterbank", "TIBOR"), (r"Prime", "Prime"),
         (r"FederalFunds", "Fed funds"), (r"Treasury", "Treasury"), (r"BaseRate|AlternateBase", "Base rate"),
         (r"Cdor|CanadianDealer|Corra", "CORRA/CDOR"), (r"Bbsw|BankBill", "BBSW"), (r"Hibor", "HIBOR")]

TYPE_RULES = [
    (r"\bddtls?\b|delayed[- ]?draw", "ddtl"),
    (r"(?<!non)(?<!non-)(?<!non )(convertible|exchangeable)", "convertible"),
    (r"commercial paper", "commercial_paper"),
    (r"securiti[sz]ation|asset[- ]backed|\babs\b|warehouse|receivables? (purchase|financing|facility)", "abs"),
    (r"term loan|\btl[ab]\b|term facility|term credit", "term_loan"),
    (r"revolv|\brcf\b|line of credit|lines of credit|credit line|letters? of credit", "revolver"),
    (r"bridge", "bridge_loan"),
    (r"\boem\b|vendor financ|supplier financ", "vendor_financing"),
    (r"equipment|aircraft|vessel|railcar|rail car", "equipment_financing"),
    (r"project financ|construction loan", "project_finance"),
    (r"finance lease|capital lease|lease financ|sale[- ]leaseback|failed sale", "lease_financing"),
    (r"secured notes|lien notes|mortgage bonds|first mortgage|secured bonds", "secured_notes"),
    (r"preferred", "preferred"),
    (r"margin loan", "margin_loan"),
    (r"\bdoe\b|department of energy|government loan|chips act|export credit", "government_loan"),
    (r"notes|debentures|bonds|eurobond|\bmtn\b|medium[- ]term", "senior_notes"),
    (r"loan|borrowing|credit agreement|facility|financing", "term_loan"),
]
HINT_TYPE = {"ConvertibleDebtMember": "convertible", "ConvertibleNotesPayableMember": "convertible",
             "SeniorNotesMember": "senior_notes", "RevolvingCreditFacilityMember": "revolver",
             "LineOfCreditMember": "revolver", "CommercialPaperMember": "commercial_paper",
             "SecuredDebtMember": "secured_notes", "MediumTermNotesMember": "senior_notes",
             "LoansPayableMember": "term_loan", "NotesPayableToBanksMember": "term_loan"}
CAT = {"senior_notes": "bonds", "secured_notes": "bonds", "convertible": "converts", "ddtl": "term loans/DDTLs",
       "term_loan": "term loans/DDTLs", "bridge_loan": "term loans/DDTLs", "private_credit": "term loans/DDTLs",
       "government_loan": "government loans", "project_finance": "project finance", "revolver": "revolver",
       "vendor_financing": "vendor financing", "equipment_financing": "vendor financing",
       "lease_financing": "lease financing", "commercial_paper": "commercial paper", "abs": "securitisations"}
CCY_SIGN = {"USD": "$", "EUR": "€", "GBP": "£", "JPY": "¥"}

_print_lock = threading.Lock()


def log(*a):
    with _print_lock:
        print(*a, flush=True)


def today():
    return dt.date.today()


def d(s):
    return dt.date.fromisoformat(str(s)[:10])


def r1(v):
    return None if v is None else round(float(v), 1)


def money_m(v):
    return None if v is None else round(float(v) / 1e6, 1)


def pct(v):
    """XBRL rates are fractions (0.0975); a few filers tag the percent (9.75) — anything above 1 is taken as percent."""
    if v is None:
        return None
    v = float(v)
    return round(v if abs(v) > 1.0 else v * 100.0, 3)


def bp(v):
    if v is None:
        return None
    v = float(v)
    return round(v * 100.0 if abs(v) > 0.25 else v * 1e4, 1)


def bucket(sym):
    return zlib.crc32(str(sym).encode("utf-8")) % NB


def drop_none(o):
    if isinstance(o, dict):
        return {k: drop_none(v) for k, v in o.items() if v is not None and v != {} and v != []}
    if isinstance(o, list):
        return [drop_none(x) for x in o]
    return o


# ------------------------------------------------------------------ frames (layer 1)
def quarter_ends(upto, back_days):
    out = []
    for y in range(upto.year - 3, upto.year + 1):
        for q in (1, 2, 3, 4):
            end = dt.date(y, 3 * q, 30 if q in (2, 3) else 31)
            if end < upto and (upto - end).days <= back_days:
                out.append((f"CY{y}Q{q}", end))
    return out


def frame(ed, tag, unit, period, end, offline=False):
    fresh = (today() - end).days < FRESH_DAYS
    rel = f"frames/{tag}_{unit}_{period}.json"
    js = ed.get_json(FRAMES_URL.format(tag=tag, unit=unit, period=period), rel,
                     FRESH_MAX_AGE_S if (fresh and not offline) else None)
    if js is None and not offline:                       # 404: nobody filed it — remember, refetch only when fresh
        atomic_write_bytes(ed.path(rel), gzip.compress(b'{"data":[]}'))
    return (js or {}).get("data") or []


def fetch_frames(ed, offline=False):
    """{"i": {tag: {cik: {end: (val, accn)}}}, "d": {tag: {cik: {(start, end): val}}}} — instants for ~15 months,
    durations (3- and 12-month) for two years."""
    t0 = time.time()
    up = today()
    qi = quarter_ends(up, MAX_AGE_D)
    qd = quarter_ends(up, 800)
    ys = [(f"CY{y}", dt.date(y, 12, 31)) for y in range(up.year - 2, up.year + 1)]
    F = {"i": defaultdict(dict), "d": defaultdict(dict)}
    for unit, tags in (("USD", FR_USD + (REM,)), ("pure", FR_PURE)):
        for tag in tags:
            for p, e in qi:
                for r in frame(ed, tag, unit, p + "I", e, offline):
                    F["i"][tag].setdefault(int(r["cik"]), {})[r["end"]] = (float(r["val"]), r.get("accn"))
    for tag in FR_INT_A:
        periods = (qd if tag in FR_INT_Q else []) + ys
        for p, e in periods:
            for r in frame(ed, tag, "USD", p, min(e, up), offline):
                if r.get("start"):
                    F["d"][tag].setdefault(int(r["cik"]), {})[(r["start"], r["end"])] = float(r["val"])
    log(f"debt: frames ready in {time.time() - t0:.0f}s · {dict(ed.stats)}")
    return F


def _span(s, e):
    return (d(e) - d(s)).days


def ttm(qrows, arows):
    """(trailing-12-month value, end) from 3-month rows + 12-month rows {(start, end): v}; the fiscal Q4 nobody files
    as a quarter is the year minus its three quarters. Falls back to the latest fiscal year."""
    q = {}
    for (s, e), v in (qrows or {}).items():
        if 80 <= _span(s, e) <= 100:
            q[e] = (s, v)
    ann = {e: (s, v) for (s, e), v in (arows or {}).items() if 350 <= _span(s, e) <= 380}
    for e, (s, v) in ann.items():
        inside = [k for k, (qs, _) in q.items() if d(qs) >= d(s) - dt.timedelta(days=6) and d(k) <= d(e) - dt.timedelta(days=40)]
        if len(inside) == 3 and not any(abs((d(k) - d(e)).days) <= 10 for k in q):
            q[e] = ((max(d(k) for k in inside) + dt.timedelta(days=1)).isoformat(), v - sum(q[k][1] for k in inside))
    latest_a = max(ann, default=None)
    latest_q = max(q, default=None)
    if latest_q and (not latest_a or latest_q > latest_a):
        chain, cur = [latest_q], latest_q
        while len(chain) < 4:
            st = d(q[cur][0])
            prev = next((k for k in q if abs((d(k) - (st - dt.timedelta(days=1))).days) <= 8 and k not in chain), None)
            if prev is None:
                break
            chain.append(prev)
            cur = prev
        if len(chain) == 4:
            return sum(q[k][1] for k in chain), latest_q
    if latest_a:
        return ann[latest_a][1], latest_a
    return None, None


def _at(pts, end, tol=0):
    if not pts:
        return None
    if end in pts:
        return pts[end][0] if isinstance(pts[end], tuple) else pts[end]
    if tol:
        best = None
        for e, v in pts.items():
            g = (d(end) - d(e)).days
            if 0 <= g <= tol and (best is None or g < best[0]):
                best = (g, v[0] if isinstance(v, tuple) else v)
        return best[1] if best else None
    return None


def frames_snapshot(F, cik, upto=None):
    """Latest balance-sheet values for one CIK from the frames, or None. Values in units of USD (rates as fractions)."""
    upto = upto or today()
    lo = (upto - dt.timedelta(days=MAX_AGE_D)).isoformat()
    ends = set()
    for tag in DEBT_CORE:
        ends |= {e for e in (F["i"].get(tag, {}).get(cik) or {}) if e >= lo}
    snap = {"asof": None, "v": {}, "accn": None}
    if ends:
        asof = max(ends)
        snap["asof"] = asof
        for tag in FR_USD + FR_PURE:
            if tag in LADDER:
                continue
            pts = F["i"].get(tag, {}).get(cik)
            tol = 0 if tag in DEBT_CORE else (200 if tag in ("CashAndCashEquivalentsAtCarryingValue",
                                                              "LongtermDebtWeightedAverageInterestRate") else 400)
            v = _at(pts, asof, tol)
            if v is not None:
                snap["v"][tag] = v
        for tag in DEBT_CORE:
            pts = F["i"].get(tag, {}).get(cik) or {}
            if asof in pts and pts[asof][1]:
                snap["accn"] = pts[asof][1]
                break
    else:                                                # no debt tags: leases / cash / revolver alone
        for tag in FR_USD:
            pts = {e: v for e, v in (F["i"].get(tag, {}).get(cik) or {}).items() if e >= lo}
            if pts and tag not in LADDER:
                e = max(pts)
                snap["v"][tag] = pts[e][0]
                snap["asof"] = max(snap["asof"] or e, e)
    lad_ends = set()
    for tag in LADDER:
        lad_ends |= {e for e in (F["i"].get(tag, {}).get(cik) or {}) if e >= lo}
    if lad_ends:
        snap["ladders"] = [(le, [_at(F["i"].get(tag, {}).get(cik), le) for tag in LADDER],
                            _at(F["i"].get(REM, {}).get(cik), le)) for le in sorted(lad_ends, reverse=True)]
        snap["ladder"] = snap["ladders"][0][:2]
    pts = {}
    for tag in ("UnrecordedUnconditionalPurchaseObligationBalanceSheetAmount", "PurchaseObligation"):
        for e, v in (F["i"].get(tag, {}).get(cik) or {}).items():
            if e >= lo and e not in pts:
                pts[e] = v[0]
    if pts:
        snap["cmt"] = (max(pts), pts[max(pts)])
    for key, tags in (("int", FR_INT_Q), ("paid", ("InterestPaidNet",))):
        best = (None, None)
        for tag in tags:
            rows = F["d"].get(tag, {}).get(cik) or {}
            qrows = {k: v for k, v in rows.items() if _span(*k) < 120}
            arows = {k: v for k, v in rows.items() if _span(*k) >= 350}
            v, e = ttm(qrows, arows)
            if v is not None and (best[1] is None or e > best[1] or (e == best[1] and v > best[0])):
                best = (v, e)
        if best[0] is not None and best[1] >= lo:
            snap[key] = best
    if not snap["v"] and "ladder" not in snap:
        return None
    return snap


def one_line(a, b, t=0.01):
    """two tagged amounts that are one balance-sheet line (equal within 1%)"""
    return a is not None and b is not None and max(a, b) > 0 and abs(a - b) <= t * max(a, b)


def lease_totals(v):
    """(operating, finance) lease liabilities: the total tag, else long-term + current (GM and Akamai tag only those),
    None when not tagged"""
    def one(k):
        if v.get(k) is not None:
            return v[k]
        a, b = v.get(k + "Noncurrent"), v.get(k + "Current")
        return None if a is None and b is None else (a or 0) + (b or 0)
    return one("OperatingLeaseLiability"), one("FinanceLeaseLiability")


def totals_from(v, tv=None):
    """Balance-sheet tags (one instant, raw units) -> {debt, cur, lt, cp, lease_cur, src, chk}. Tag use varies by filer:
    the combined total wins, then long-term (noncurrent, else total minus current) + current (DebtCurrent, else current
    long-term + short-term borrowings or commercial paper).

    Overlapping tags are never added. Found 2026-11-30: IBM's and ICE's current debt stood at double, JBS's at $25B for
    $1.4B.
      * a short-term tag equal to the current long-term tag is the SAME line (all 17 such filers: TradingView shows that
        one figure plus leases, to the dollar); equal to current long-term + commercial paper, it already holds both (ADI)
      * a "current" tag equal to long-term + short-term is the total (JBS)

    `tv` = TradingView's {"std", "debt"} at the same date, in the same currency (None: no check; never for banks, whose
    short-term line is mostly repo). It reads where a line sits on the balance sheet, so it settles what a tag's name
    cannot. Its short-term line is current debt + current leases (within 2% at 1,045 of 1,190 filers; a few add every
    lease: DHR, CHTR).
      * the pick does not fit it but a larger tag does: that tag (Parker's DebtCurrent leaves out its paper)
      * it shows the debt, but as long-term: the tag is the total, or misused (CBL, Neogen, Fermi, Syndax)
      * its total equals the long-term tag alone: that tag holds the paper already (Camden, Equity Residential)
      * it shows more: taken when only part of the current line is tagged (Autodesk's 993 of paper leaves out 499 of
        notes due, filed inside its long-term tag), or when its total debt holds the extra too (dealers' floor plans,
        NextEra's bank loans); never otherwise
      * no long-term debt is tagged under any standard name, so the tags make no total: its total, less leases
        (T-Mobile "owed" $6.3B of $86B, Realty Income $1.5B of $33B). Leases stay in (`lease_in`) only where the filing
        tags neither debt nor leases (Caterpillar, agency mortgage REITs)
    It never lowers a sum of separate borrowings: Amazon's $380M sits in accrued expenses, off TradingView's line."""
    g = lambda *ts: next((v[t] for t in ts if v.get(t) is not None), None)  # noqa: E731
    ltd, ltd_c = g("LongTermDebt"), g("LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent")
    ltd_nc = g("LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations")
    stb, cp, dc = g("ShortTermBorrowings"), g("CommercialPaper"), g("DebtCurrent")
    combined = g("DebtLongtermAndShorttermCombinedAmount")
    oc, fc = g("OperatingLeaseLiabilityCurrent"), g("FinanceLeaseLiabilityCurrent")
    op, fin = lease_totals(v)
    leases = op is not None or fin is not None
    op, fin = op or 0, fin or 0
    lease_cur = (oc or 0) + (fc or 0) if oc is not None or fc is not None else None
    part = dc is None and ltd_c is None          # only a short-term tag: long-term debt now due is not in it
    short = stb if stb is not None else cp
    # 1 · the current line from the tags, overlaps taken out
    if dc is not None:
        cur = dc
    elif ltd_c is None and short is None:
        cur = None
    elif stb and ltd and ltd_c and ltd_c > ltd * 1.005 and one_line(ltd_c, ltd + stb):
        cur, ltd_c, ltd_nc = stb, None, ltd
    elif one_line(ltd_c, short):
        cur = stb if stb is not None else ltd_c
    elif stb is not None and ltd_c and cp and one_line(stb, ltd_c + cp):
        cur = stb
    else:
        cur = (ltd_c or 0) + (short or 0)
    # 2 · check it against TradingView
    std, tvd = (tv or {}).get("std"), (tv or {}).get("debt")
    line, moved, src = None, None, "tags"
    if std is not None:
        line = max(std - (lease_cur if lease_cur is not None else SCH.LEASE_CUR * (op + fin)), 0.0)
        forms = [std - x for x in {0, oc or 0, fc or 0, lease_cur or 0, op, op + fin} if std - x >= -1e6] or [std]
        fits = lambda x: any(abs(x - f) <= max(0.02 * max(abs(x), abs(f)), 1e6) for f in forms)  # noqa: E731
        if cur is not None and not fits(cur):
            alts = [x for x in (ltd_c, stb, dc + cp if dc is not None and cp else None, dc + stb if dc is not None and stb else None)
                    if x is not None and x > cur and fits(x)]
            tag = dc if dc is not None else ltd_c
            if alts:
                cur, part = alts[0], False
            elif tag and cur == tag and tag > 5e6 and max(forms) < 0.5 * tag and tvd is not None and tvd >= 0.8 * tag:
                cur, src, moved = line, "TradingView", tag
                if dc is None:
                    ltd_c = None
    # 3 · long-term and total
    lt = ltd_nc if ltd_nc is not None else (ltd - ltd_c if ltd is not None and ltd_c is not None else ltd)
    if moved is not None and ltd_nc is None:     # the long-term tag (or the misused one) is all there is
        lt = max((ltd if ltd is not None else moved) - cur, 0.0)
    if combined is not None:
        debt = combined
    elif lt is not None or cur is not None:
        debt = (lt or 0) + (cur or 0)
        if tvd and part and lt is not None and lt == ltd and ltd_nc is None and src == "tags" \
                and debt > tvd * 1.03 + 25e6 and abs(ltd - tvd) < abs(debt - tvd):
            if std is not None and cur > std * 1.02 + 1e6:
                cur, src = line, "TradingView"   # the paper tag is the size of the programme (Camden)
            debt, lt = ltd, max(ltd - cur, 0.0)  # the long-term tag holds the paper already
    else:
        debt = g("ConvertibleNotesPayable", "SecuredDebt")
    dsrc, tagged = "tags", debt
    # 4 · borrowing the tags miss
    if cur is not None and src == "tags" and line is not None and line > cur * 1.1 + 25e6:
        extra, room = line - cur, (tvd - op - fin - (debt or 0) if tvd is not None else None)
        held = room is not None and room >= 0.5 * extra
        if part or held:
            cur, src = line, "TradingView"
            if held:                             # the tags cover only part of the debt (Brookfield Renewable's parent loans)
                debt, dsrc = (debt or 0) + room, "TradingView"
            lt = max(debt - cur, 0.0) if lt is not None and debt is not None else None
    # 5 · no long-term tag, or a total of nearly nothing: TradingView's total, leases taken out
    if tvd is not None and combined is None and (leases or tagged is None):
        t = tvd - op - fin
        if (lt is None or (debt or 0) < 0.02 * t) and t > (debt or 0) * 1.05 + 25e6:
            debt, dsrc = t, "TradingView"
            lt = max(t - cur, 0.0) if cur is not None else None
    if cp is not None and cur is not None and cp > cur * 1.02 + 1e6:
        cp = None                                # more than all current debt: the size of the programme (NXPI)
    return {"debt": debt, "cur": cur, "lt": lt, "cp": cp, "lease_cur": lease_cur, "src": src if cur is not None else None,
            "dsrc": dsrc if debt is not None else None, "tagged": tagged, "chk": std is not None and cur is not None,
            "tv": tvd - op - fin if tvd is not None and leases else None, "line": line,
            "lease_in": dsrc == "TradingView" and not leases}


FIN = ROOT / "web" / "data" / "fin"


def tv_lines(fin_dir=None):
    """TradingView's debt lines, {sym: {"ccy", "at": [(date, short-term debt, total debt), …]}} in raw currency units: the
    latest quarter and the latest fiscal year (annual filers, 20-F and 40-F, are checked against the year), then the
    earlier quarters' totals (no short-term line), for a filing TradingView has already moved past (Deere)"""
    out = {}
    for p in sorted(Path(fin_dir or FIN).glob("[0-9a-f][0-9a-f].json")):
        try:
            rows = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        for sym, r in rows.items():
            if not isinstance(r, dict):
                continue
            at = []
            for when, box, arr in (("qe", "fq", "q"), ("fye", "fy", "y")):
                x = (r.get("s") or {}).get(box) or {}
                if not r.get(when) or x.get("std") is None:
                    continue
                debt = ((r.get(arr) or {}).get("debt") or [None])[0]
                if debt is None and x.get("ltd") is not None:
                    debt = x["std"] + x["ltd"]
                at.append((r[when], float(x["std"]), debt))
            q0 = SCH.to_date(r.get("qe"))
            for i, v in enumerate(((r.get("q") or {}).get("debt") or [])[:6] if q0 else []):
                if i and v is not None:
                    at.append((SCH.add_months(q0, -3 * i).isoformat(), None, v))
            if at:
                out[sym] = {"ccy": r.get("cur"), "at": at}
    return out


def tv_at(row, asof, ccy):
    """that company's TradingView {"std", "debt"} at the same balance date (±12 days) and in the same currency, or None"""
    a = SCH.to_date(asof)
    if not row or not a or row.get("ccy") != ccy:
        return None
    for when, std, debt in row["at"]:
        q = SCH.to_date(when)
        if q and abs((a - q).days) <= (12 if std is not None else 20):   # a quarter counted back lands within days
            return {"std": std, "debt": debt}
    return None


# ------------------------------------------------------------------ instance (layer 2)
NS_I = "{http://www.xbrl.org/2003/instance}"
NS_DI = "{http://xbrl.org/2006/xbrldi}"
NIL = "{http://www.w3.org/2001/XMLSchema-instance}nil"


def _local(qn):
    return str(qn).split(":")[-1]


def _prefix(qn):
    return str(qn).split(":")[0] if ":" in str(qn) else ""


def is_debt_axis(axis):
    loc = _local(axis)
    if loc in DEBT_AXES:
        return True
    return bool(AX_CUSTOM.search(loc)) and not AX_DENY.search(loc) and loc.endswith("Axis")


def ctx_ok(dims):
    """A context describes one debt instrument (or a recourse/rate slice of one): at least one debt axis and nothing
    else but recourse, variable-rate base and subsequent-event axes."""
    if not dims or not any(is_debt_axis(a) for a in dims):
        return False
    return all(is_debt_axis(a) or _local(a) in AX_OK for a in dims)


def parse_instance(raw):
    """XBRL instance bytes -> {"ccy", "ctx", "f", "nd", "dei"} holding ONLY debt facts (instrument contexts) and the
    non-dimensional balance/interest facts. Streams with iterparse; nothing of the document is kept."""
    ctxs, units, facts = {}, {}, []
    for _, el in ET.iterparse(io.BytesIO(raw), events=("end",)):
        tag = el.tag
        if tag == NS_I + "context":
            dims, typed = {}, False
            for m in el.iter(NS_DI + "explicitMember"):
                dims[m.get("dimension")] = (m.text or "").strip()
            for _m in el.iter(NS_DI + "typedMember"):
                typed = True
            per = el.find(NS_I + "period")
            st = en = None
            if per is not None:
                ins = per.find(NS_I + "instant")
                if ins is not None:
                    en = (ins.text or "").strip()[:10]
                else:
                    a, b = per.find(NS_I + "startDate"), per.find(NS_I + "endDate")
                    st = (a.text or "").strip()[:10] if a is not None else None
                    en = (b.text or "").strip()[:10] if b is not None else None
            ctxs[el.get("id")] = (dims, st, en, typed)
            el.clear()
        elif tag == NS_I + "unit":
            ms = [(m.text or "").strip() for m in el.iter(NS_I + "measure")]
            if el.find(NS_I + "divide") is None and len(ms) == 1:
                m = ms[0]
                units[el.get("id")] = m.split(":")[-1].upper() if m.lower().startswith("iso4217:") else _local(m)
            else:
                units[el.get("id")] = "ratio"
            el.clear()
        elif el.get("contextRef") is not None:
            loc = tag.rsplit("}", 1)[-1]
            if (loc in INST_WANT or loc in ND_WANT or ("NotYetCommenced" in loc and "Lease" in loc)) \
                    and el.get(NIL) != "true":
                facts.append((el.get("contextRef"), loc, (el.text or "").strip(), el.get("unitRef")))
            el.clear()
    out_ctx, out_f, nd, dei, ccy_votes = {}, [], defaultdict(list), {}, Counter()
    for cid, loc, txt, uref in facts:
        c = ctxs.get(cid)
        if not c or c[3] or not c[2]:
            continue
        dims, st, en, _ = c
        unit = units.get(uref) if uref else None
        if loc in ("DocumentPeriodEndDate", "DocumentType"):
            if not dims:
                dei[loc] = txt
            continue
        if loc in T_MAT:
            val = txt[:10] if re.match(r"^\d{4}(-\d{2}(-\d{2})?)?", txt) else None
            if val is None:
                continue
        else:
            try:
                val = float(txt)
            except ValueError:
                continue
        if not dims:
            if loc in ND_WANT or "NotYetCommenced" in loc:
                nd[loc].append([st, en, val, unit])
                if unit and len(unit) == 3 and unit.isupper() and loc in ND_WANT:
                    ccy_votes[unit] += 1
        elif loc in INST_WANT and ctx_ok(dims):
            out_ctx[cid] = {k: v for k, v in dims.items()}
            out_f.append([cid, loc, st, en, val, unit])
    if not ccy_votes:
        for f in out_f:
            if f[5] and len(f[5]) == 3 and f[5].isupper():
                ccy_votes[f[5]] += 1
    ccy = ccy_votes.most_common(1)[0][0] if ccy_votes else "USD"
    return {"ccy": ccy, "ctx": out_ctx, "f": out_f, "nd": dict(nd), "dei": dei}


def parse_labels(raw, wanted=None):
    """Label linkbase bytes -> {"prefix:Local": label}, terse label first, then the standard label minus [Member]."""
    locs, labs, arcs = {}, defaultdict(dict), []
    XL = "{http://www.w3.org/1999/xlink}"
    for _, el in ET.iterparse(io.BytesIO(raw), events=("end",)):
        loc = el.tag.rsplit("}", 1)[-1]
        if loc == "loc":
            href = el.get(XL + "href") or ""
            frag = href.split("#")[-1]
            if "_" in frag:
                p, n = frag.split("_", 1)
                qn = f"{p}:{n}"
                if wanted is None or qn in wanted:
                    locs[el.get(XL + "label")] = qn
            el.clear()
        elif loc == "label":
            role = (el.get(XL + "role") or "").rsplit("/", 1)[-1]
            labs[el.get(XL + "label")][role] = (el.text or "").strip()
            el.clear()
        elif loc == "labelArc":
            arcs.append((el.get(XL + "from"), el.get(XL + "to")))
            el.clear()
    out = {}
    for fr, to in arcs:
        qn = locs.get(fr)
        if not qn or qn in out:
            continue
        r = labs.get(to) or {}
        t = r.get("terseLabel") or re.sub(r"\s*\[(Member|Domain|Axis)\]\s*$", "", r.get("label") or "")
        if t:
            out[qn] = t
    return out


def member_name(qn):
    """Readable name from a member QName: A20319.75SeniorNotesMember -> '2031 9.75% Senior Notes'."""
    s = re.sub(r"(Member|Domain)$", "", _local(qn))
    m = re.match(r"^A?(\d{4})(\d{1,2}\.\d+)(?=[A-Z])(.*)$", s)
    if m:
        s = f"{m.group(1)} {m.group(2)}% {m.group(3)}"
    else:
        s = re.sub(r"^A(?=\d)", "", s)
    s = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", s)
    s = re.sub(r"(?<=[A-Z])(?=[A-Z][a-z])", " ", s)
    s = re.sub(r"(?<=[A-Za-z])(?=\d)", " ", s)
    s = re.sub(r"(?<=\d)(?=[A-Za-z])", " ", s)
    s = re.sub(r"(?<=\d) Percent\b", "%", s)
    s = re.sub(r"(?<=\d)% %", "%", s)
    return re.sub(r"\s+", " ", s).strip()


def guess_type(name, member, hints=(), has_cap=False):
    low = f"{name} {member_name(member)}".lower()
    for rx, t in TYPE_RULES[:-1]:
        if re.search(rx, low):
            return t
    for h in hints:
        if _local(h) in HINT_TYPE:
            return HINT_TYPE[_local(h)]
    if _local(member) in HINT_TYPE:
        return HINT_TYPE[_local(member)]
    if re.search(TYPE_RULES[-1][0], low):
        return "revolver" if has_cap and "term" not in low else "term_loan"
    return "revolver" if has_cap else "other"


def _tier(member):
    if _prefix(member) not in STD_PREFIX:
        return 0
    return 2 if _local(member) in GENERIC else 1


def pick_primary(dims):
    cands = [(a, m) for a, m in dims.items() if is_debt_axis(a)]
    order = {ax: i for i, ax in enumerate(DEBT_AXES)}
    cands.sort(key=lambda am: (_tier(am[1]), order.get(_local(am[0]), 0 if _prefix(am[0]) not in STD_PREFIX else 9)))
    return cands[0] if cands else (None, None)


def base_of(member):
    loc = _local(member)
    for rx, name in BASES:
        if re.search(rx, loc, re.I):
            return name
    return member_name(member)


def slug(s):
    return re.sub(r"-+", "-", re.sub(r"[^a-z0-9]+", "-", str(s).lower())).strip("-")[:48] or "x"


def _choose(facts, tags, period, ccy=None):
    """The value of one field: the latest fact on or before the period end (any later one only when nothing earlier
    exists — subsequent events), tag priority breaking ties. Money facts in the row currency only."""
    pool = [f for f in facts if f["tag"] in tags and (ccy is None or f["unit"] == ccy)]
    if not pool:
        return None
    on = [f for f in pool if f["end"] <= period]
    pool = on or pool
    pri = {t: i for i, t in enumerate(tags)}
    return max(pool, key=lambda f: (f["end"], -pri[f["tag"]], f["start"] is None))


def build_rows(fc, ccy=None):
    """Cached instance facts -> instrument rows (one per member, two when the filer splits recourse / non-recourse)."""
    period = fc.get("period") or max((f[3] for f in fc.get("f") or []), default="9999")
    ccy = ccy or fc.get("ccy") or "USD"
    labels = fc.get("lab") or {}
    groups = defaultdict(lambda: defaultdict(list))
    hints = defaultdict(set)
    secondary = set()
    for cid, tag, st, en, val, unit in fc.get("f") or []:
        dims = fc["ctx"].get(cid) or {}
        ax, prim = pick_primary(dims)
        if not prim:
            continue
        part, vr, sub = None, None, False
        for a, m in dims.items():
            la = _local(a)
            if la == "RecourseStatusAxis":
                part = "non_recourse" if "non" in _local(m).lower() else "recourse"
            elif la == "VariableRateAxis":
                vr = m
            elif la == "SubsequentEventTypeAxis":
                sub = True
            elif is_debt_axis(a) and m != prim:
                hints[prim].add(m)
                secondary.add(m)
        if vr and _local(vr) in SUBCAP:
            continue
        groups[prim][part].append({"tag": tag, "start": st, "end": en, "val": val, "unit": unit, "vr": vr, "sub": sub})
    rows = []
    for prim, parts in groups.items():
        keys = set(parts)
        splits = [p for p in ("recourse", "non_recourse") if p in keys]
        shared = parts.get(None, [])
        if len(splits) <= 1:
            plan = [(splits[0] if splits else None, (parts[splits[0]] if splits else []) + shared, False)]
        else:
            rate_only = [f for f in shared if f["tag"] not in T_MONEY]
            plan = [(p, parts[p] + rate_only, False) for p in splits]
            if any(f["tag"] in T_CARRY for f in shared):
                plan.append((None, shared, True))
        for part, facts, is_total in plan:
            r = _row(prim, part, facts, period, ccy, labels, hints.get(prim, ()), len(splits) > 1)
            if r:
                if is_total or prim in secondary:
                    r["agg"] = 1
                rows.append(r)
    _mark_aggregates(rows)
    seen = Counter()
    for r in rows:
        seen[r["id"]] += 1
        if seen[r["id"]] > 1:
            r["id"] = f"{r['id']}-{seen[r['id']]}"
    rows.sort(key=lambda r: (r.get("agg", 0), -(r.get("carry_m") or 0), -(r.get("cap_m") or r.get("face_m") or 0)))
    return rows


def _row(prim, part, facts, period, ccy, labels, hints, split):
    lo = (d(period) - dt.timedelta(days=400)).isoformat() if period != "9999" else "0000"

    def money(tags):
        f = _choose(facts, tags, period, ccy)
        return f

    carry, face, cap, avail, lc = (money(T_CARRY), money(T_FACE), money(T_CAP), money(T_AVAIL), money(T_LC))
    alt_ccy = None
    if not any((carry, face, cap, avail)):                 # an instrument filed only in its own currency
        others = Counter(f["unit"] for f in facts if f["tag"] in T_MONEY and f["unit"] and f["unit"] != ccy)
        if others:
            alt_ccy = others.most_common(1)[0][0]
            carry, face, cap, avail, lc = (_choose(facts, t, period, alt_ccy) for t in (T_CARRY, T_FACE, T_CAP, T_AVAIL, T_LC))
    amounts = [f for f in (carry, face, cap, avail) if f]
    if not amounts:
        return None
    newest = max(f["end"] for f in amounts)
    if newest < lo and not any(f["sub"] for f in amounts):
        return None                                        # an instrument last seen long before this report
    face_ccy = None
    if face is None and alt_ccy is None:
        fx = [f for f in facts if f["tag"] in T_FACE and f["unit"] and f["unit"] != ccy]
        if fx:
            face = _choose(fx, T_FACE, period)
            face_ccy = face["unit"]
    plain = [f for f in facts if not f["vr"]]
    stated = _choose([f for f in plain if f["tag"] in T_STATED], T_STATED, period)
    eff = _choose([f for f in plain if f["tag"] in T_EFF], T_EFF, period)
    fee = _choose(facts, T_FEE, period)
    spreads = {}
    for f in facts:
        if f["vr"] and _local(f["vr"]) not in SUBCAP and (f["tag"] in T_SPREAD or f["tag"] in T_STATED):
            b = base_of(f["vr"])
            k = 0 if f["tag"] in T_SPREAD else 1
            if b not in spreads or (k, f["end"]) < (spreads[b][0], spreads[b][1]) and k < spreads[b][0] \
                    or (k == spreads[b][0] and f["end"] > spreads[b][1]):
                spreads[b] = (k, f["end"], f["val"])
    if not spreads:
        for f in plain:
            if f["tag"] in T_SPREAD:
                spreads.setdefault("", (0, f["end"], f["val"]))
    base = spread = None
    if spreads:
        order = [n for _, n in BASES]
        b = min(spreads, key=lambda x: order.index(x) if x in order else 50)
        base, spread = (b or None), bp(spreads[b][2])
    mat = None
    for t in T_MAT:
        ms = [f for f in facts if f["tag"] == t and isinstance(f["val"], str)]
        if ms:
            mat = max(ms, key=lambda f: f["end"])["val"]
            break
    name = labels.get(prim) or member_name(prim)
    if not mat:
        yrs = [int(y) for y in re.findall(r"(?:due |matur\w* )?\b(20[2-7]\d)\b", name, re.I)]
        yrs = [y for y in yrs if period == "9999" or y >= d(period).year]
        if yrs:
            mat = str(max(yrs))
    typ = guess_type(name, prim, hints, has_cap=bool(cap or avail))
    rid = slug(name) + (f"-{part.replace('_', '')}" if split and part else "")
    use = carry or face or cap or avail
    row = {"id": rid, "name": name, "member": prim, "type": typ,
           "recourse": part,
           "carry_m": money_m(carry["val"]) if carry else None,
           "face_m": money_m(face["val"]) if face else None,
           "cap_m": money_m(cap["val"]) if cap else None,
           "avail_m": money_m(avail["val"]) if avail else None,
           "lc_m": money_m(lc["val"]) if lc else None,
           "stated_pct": pct(stated["val"]) if stated else None,
           "eff_pct": pct(eff["val"]) if eff else None,
           "base": base, "spread_bp": spread,
           "fee_bp": bp(fee["val"]) if fee else None,
           "maturity": mat,
           "period": use["end"]}
    if split and part:
        row["part"] = "recourse" if part == "recourse" else "nonrecourse"
    if alt_ccy:
        row["ccy"] = alt_ccy
    if face_ccy:
        row["face_ccy"] = face_ccy
    if all(f["sub"] for f in amounts):
        row["sub"] = 1
    return row


def _mark_aggregates(rows):
    """Class totals (a SeniorNotesMember row beside the individual notes) are flagged agg=1 so sums skip them."""
    live = [r for r in rows if not r.get("agg")]
    for r in live:
        if _tier(r["member"]) == 2 and any(o is not r and o["type"] == r["type"] and _tier(o["member"]) < 2
                                          and not o.get("agg") for o in live):
            r["agg"] = 1
    live = [r for r in rows if not r.get("agg")]
    for r in sorted(live, key=lambda x: -(x.get("carry_m") or 0)):
        c = r.get("carry_m") or 0
        if c <= 0 or re.search(r"\d", r["name"]) and _tier(r["member"]) < 2:
            continue
        others = [o for o in live if o is not r and not o.get("agg") and (o.get("carry_m") or 0) > 0
                  and not o.get("ccy")]
        same = [o for o in others if o["type"] == r["type"]]
        for grp in (same, others):
            s = sum(o["carry_m"] for o in grp)
            if len(grp) >= 2 and abs(s - c) <= max(0.02 * c, 1.0):
                r["agg"] = 1
                break


def nd_snapshot(fc):
    """Non-dimensional balance facts at the report's period end, in the record currency -> {tag: value}."""
    period, ccy = fc.get("period"), fc.get("ccy") or "USD"
    out, nyc = {}, None
    for loc, pts in (fc.get("nd") or {}).items():
        key = IFRS_MAP.get(loc, loc)
        for st, en, val, unit in pts:
            if st is not None or en != period or not isinstance(val, (int, float)):
                continue
            if unit not in (ccy, "pure") and not (unit is None and "Rate" in loc):
                continue
            if "NotYetCommenced" in loc:
                nyc = val if nyc is None else max(nyc, val)
            elif key not in out:
                out[key] = val
    if nyc is not None:
        out["_nyc"] = nyc
    return out


def nd_interest(fc):
    """12-month interest expense / paid from the instance (a 10-K / 20-F year), or (None, None)."""
    ccy = fc.get("ccy") or "USD"
    res = {}
    for key, tags in (("int", FR_INT_Q), ("paid", ("InterestPaidNet",))):
        for tag in tags:
            pts = [p for p in (fc.get("nd") or {}).get(tag, []) if p[0] and p[1] == fc.get("period") and p[3] == ccy
                   and 350 <= _span(p[0], p[1]) <= 380]
            if pts:
                res[key] = (pts[0][2], pts[0][1])
                break
    return res


# ------------------------------------------------------------------ 8-K events (layer 3)
ITEM_HEAD = re.compile(r"(?im)^[ \t]*Item[ \t\xa0]*(\d\.\d\d)\b\.?")
ITEM_ANY = re.compile(r"(?i)\bItem[ \t\xa0]*(\d\.\d\d)\b\.?")
TITLES = re.compile(r"(?is)^\W*(Entry into a Material Definitive Agreement|Termination of a Material Definitive "
                    r"Agreement|Creation of a Direct Financial Obligation.*?Registrant|Triggering Events That "
                    r"Accelerate or Increase a Direct Financial Obligation.*?Arrangement)\.?")


def item_sections(text):
    marks = [(m.start(), m.end(), m.group(1)) for m in ITEM_HEAD.finditer(text)] or \
            [(m.start(), m.end(), m.group(1)) for m in ITEM_ANY.finditer(text)]
    secs = {}
    for i, (s, e, code) in enumerate(marks):
        stop = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        body = text[e:stop]
        sig = re.search(r"\bSIGNATURES?\b", body)
        if sig:
            body = body[:sig.start()]
        body = TITLES.sub("", body.strip(" .|\n\t")).strip()
        body = re.sub(r"\s+", " ", body.replace("|", " ")).strip()
        if len(body) > len(secs.get(code, "")):
            secs[code] = body
    return secs


def clip(s, n=400):
    s = s.strip()
    if len(s) <= n:
        return s
    cut = s[:n - 1]
    dot = cut.rfind(". ")
    if dot > n * 0.5:
        return cut[:dot + 1]
    return cut[:cut.rfind(" ")].rstrip(",;:") + "…"


def excerpt(text, items):
    secs = item_sections(text)
    order = [c for c in ("2.03", "2.04") if c in items] + ["1.01"]
    for code in order:
        body = secs.get(code) or ""
        if len(body) < 150 or (len(body) < 450 and re.search(r"incorporated\s+(herein\s+)?by\s+reference", body, re.I)):
            continue
        return clip(body)
    best = max((secs.get(c) or "" for c in order), key=len)
    return clip(best) if best else ""


def recent_filings(sub):
    rec = ((sub or {}).get("filings") or {}).get("recent") or {}
    acc = rec.get("accessionNumber") or []
    n = len(acc)

    def col(k):
        v = rec.get(k)
        return v if isinstance(v, list) and len(v) == n else [None] * n
    cols = {k: col(k) for k in ("form", "filingDate", "reportDate", "primaryDocument", "items", "isXBRL",
                                "isInlineXBRL")}
    return [{"acc": acc[i], "form": (cols["form"][i] or "").strip().upper(), "filed": cols["filingDate"][i],
             "period": cols["reportDate"][i], "doc": cols["primaryDocument"][i], "items": cols["items"][i] or "",
             "xbrl": cols["isXBRL"][i], "ix": cols["isInlineXBRL"][i]} for i in range(n)]


def latest_periodic(filings):
    cands = [f for f in filings if f["form"] in PERIODIC and f.get("xbrl") and f.get("doc") and f.get("period")]
    return max(cands, key=lambda f: (f["filed"] or "", f["period"] or "")) if cands else None


def financing_8ks(filings, upto=None):
    lo = ((upto or today()) - dt.timedelta(days=EV_DAYS)).isoformat()
    out = []
    for f in filings:
        if f["form"] not in ("8-K", "8-K/A") or (f["filed"] or "") < lo:
            continue
        its = {x.strip() for x in str(f["items"]).split(",") if x.strip()}
        if its & EV_ITEMS:
            out.append(f)
    out.sort(key=lambda f: (f["filed"], f["acc"]), reverse=True)
    return out


def doc_url(cik, f):
    return ARCH.format(cik=int(cik), acc=f["acc"].replace("-", "")) + (f.get("doc") or "")


# ------------------------------------------------------------------ fetching
class Crawler:
    def __init__(self, rate=RATE, offline=False, workers=WORKERS):
        self.sub = Edgar(cache_dir=EDGAR_CACHE, rate=rate, offline=offline)   # submissions, shared with E2 ledger
        self.ed = Edgar(cache_dir=CACHE / "edgar", rate=rate, offline=offline)  # frames
        self.ed.limiter = self.sub.limiter                                      # ONE 5 req/s budget for both
        self.offline = offline
        self.workers = workers
        self.stop = threading.Event()
        self.blocked = None
        self.lock = threading.Lock()
        self.prog = {}
        self._last_write = 0.0

    def requests(self):
        return self.sub.stats["requests"] + self.ed.stats["requests"]

    def mb(self):
        return round((self.sub.stats["bytes_gz"] + self.ed.stats["bytes_gz"]) / 1e6, 1)

    def fetch(self, url, kind="text"):
        """Uncached, rate-limited GET (instances, label files and 8-K documents are never stored)."""
        body, _ = self.ed._fetch(url, kind)
        return body

    def progress(self, force=False, **kw):
        with self.lock:
            self.prog.update(kw)
            now = time.time()
            if force or now - self._last_write > 10:
                self.prog["updated"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
                self.prog["requests"] = self.requests()
                self.prog["mb_gz"] = self.mb()
                atomic_write_json(PROGRESS, self.prog, indent=1)
                self._last_write = now


def facts_path(cik, acc):
    return CACHE / str(int(cik)) / f"{acc}.json"


def load_facts(cik, acc=None):
    p = facts_path(cik, acc) if acc else None
    if p is None or not p.exists():
        files = sorted((CACHE / str(int(cik))).glob("*-*-*.json")) if (CACHE / str(int(cik))).exists() else []
        if not files:
            return None
        p = max(files, key=lambda x: x.stat().st_mtime)
    try:
        fc = json.loads(p.read_text())
    except (OSError, ValueError):
        return None
    return fc if fc.get("f") is not None else (fc if fc.get("none") else None)


def fetch_instance(cr, cik, f):
    """Latest periodic filing -> cached facts dict (the instance itself is never written to disk)."""
    base = ARCH.format(cik=int(cik), acc=f["acc"].replace("-", ""))
    doc = f.get("doc") or ""
    names, idx_items = [], None
    if re.search(r"\.html?$", doc, re.I):
        names.append(re.sub(r"\.html?$", "", doc, flags=re.I) + "_htm.xml")
    raw, inst = None, None
    for nm in names:
        raw = cr.fetch(base + nm)
        if raw:
            inst = nm
            break
    if raw is None:
        js = cr.fetch(base + "index.json", "json")
        idx_items = [i.get("name", "") for i in ((json.loads(js) if js else {}).get("directory") or {}).get("item", [])]
        cands = [n for n in idx_items if n.lower().endswith("_htm.xml")] or \
                [n for n in idx_items if n.lower().endswith(".xml") and not re.search(
                    r"(_(cal|def|lab|pre)\.xml$)|FilingSummary|MetaLinks|^R\d+\.xml$", n, re.I)]
        if cands:
            inst = max(cands, key=len) if len(cands) > 1 and any("_htm" in c for c in cands) else cands[0]
            raw = cr.fetch(base + inst)
    if not raw:
        return {"v": PARSE_V, "acc": f["acc"], "none": "no XBRL instance", "period": f.get("period")}
    parsed = parse_instance(raw)
    del raw
    members = {m for dims in parsed["ctx"].values() for m in dims.values()}
    labels = {}
    if members:
        stem = re.sub(r"(_htm)?\.xml$", "", inst, flags=re.I)
        lab = cr.fetch(base + stem + "_lab.xml")
        if lab is None:
            if idx_items is None:
                js = cr.fetch(base + "index.json", "json")
                idx_items = [i.get("name", "") for i in ((json.loads(js) if js else {}).get("directory") or {}).get("item", [])]
            ln = [n for n in idx_items if n.lower().endswith("_lab.xml")]
            lab = cr.fetch(base + ln[0]) if ln else None
        if lab:
            try:
                labels = parse_labels(lab, members)
            except ET.ParseError:
                labels = {}
        del lab
    period = f.get("period") or parsed["dei"].get("DocumentPeriodEndDate")
    return {"v": PARSE_V, "acc": f["acc"], "form": f["form"], "period": period, "filed": f["filed"], "doc": doc,
            "inst": inst, "ccy": parsed["ccy"], "ctx": parsed["ctx"], "f": parsed["f"], "nd": parsed["nd"],
            "lab": labels}


def x8k_path(cik):
    return CACHE / str(int(cik)) / "x8k.json"


def load_x8k(cik):
    try:
        return json.loads(x8k_path(cik).read_text())
    except (OSError, ValueError):
        return {}


def process_cik(cr, cik, want_inst, sub_max_age):
    """One company: submissions (shared cache) -> latest instance facts (if gated in) -> 8-K excerpts."""
    if cr.stop.is_set():
        return "skipped"
    name = f"CIK{int(cik):010d}.json"
    sub = cr.sub.get_json(f"{SUB_URL}/{name}", sub_rel(name), sub_max_age)
    if not sub:
        return "no submissions"
    filings = recent_filings(sub)
    note = []
    if want_inst:
        per = latest_periodic(filings)
        if per and not facts_path(cik, per["acc"]).exists():
            fc = fetch_instance(cr, cik, per)
            for old in (CACHE / str(int(cik))).glob("*-*-*.json") if (CACHE / str(int(cik))).exists() else []:
                if old.name != f"{per['acc']}.json":
                    old.unlink(missing_ok=True)
            atomic_write_json(facts_path(cik, per["acc"]), fc, separators=(",", ":"))
            note.append(f"inst {len(fc.get('f') or [])} facts" if not fc.get("none") else fc["none"])
    evs = financing_8ks(filings)[:EV_MAX]
    xc = load_x8k(cik)
    need = [e for e in evs if X_ITEMS & set(str(e["items"]).split(",")) and e["acc"] not in xc][:X_PER_CO]
    for e in need:
        if cr.stop.is_set():
            break
        raw = cr.fetch(doc_url(cik, e))
        xc[e["acc"]] = excerpt(to_text(raw), set(str(e["items"]).split(","))) if raw else ""
    if need:
        atomic_write_json(x8k_path(cik), xc, separators=(",", ":"), ensure_ascii=False)
        note.append(f"{len(need)} 8-K")
    return ", ".join(note) or "ok"


def run_fetch(cr, jobs, budget_s=None):
    """jobs: [(cik, want_inst, sub_max_age)] in priority order. Returns (done ciks, errors, pending ciks)."""
    t0 = time.time()
    done, errors, pending = [], {}, []
    cr.progress(force=True, phase="fetch", total=len(jobs), done=0, errors=0,
                started=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"))

    def one(job):
        cik, want, age = job
        if cr.stop.is_set():
            return cik, "skipped", None
        if budget_s and time.time() - t0 > budget_s:
            return cik, "budget", None
        try:
            return cik, None, process_cik(cr, cik, want, age)
        except EdgarBlocked as e:
            cr.blocked = str(e)
            cr.stop.set()
            return cik, "blocked", None
        except Exception as e:                           # noqa: BLE001 — one bad filing never stops the crawl
            return cik, f"{type(e).__name__}: {str(e)[:160]}", None

    with ThreadPoolExecutor(max_workers=cr.workers) as ex:
        futs = [ex.submit(one, j) for j in jobs]
        for fu in as_completed(futs):
            cik, err, note = fu.result()
            if err in ("skipped", "budget", "blocked"):
                pending.append(cik)
                continue
            if err:
                errors[cik] = err
            else:
                done.append(cik)
            n = len(done) + len(errors)
            el = time.time() - t0
            eta = (el / n) * (len(jobs) - n) if n else None
            cr.progress(done=n, errors=len(errors), last=f"{cik}: {err or note}",
                        eta_min=round(eta / 60, 1) if eta else None, elapsed_min=round(el / 60, 1))
            if n % 100 == 0:
                log(f"debt: {n}/{len(jobs)} · {cr.requests()} req · {cr.mb()} MB · {el / 60:.1f} min"
                    f" · eta {eta / 60 if eta else 0:.0f} min · errors {len(errors)}")
    cr.progress(force=True, done=len(done) + len(errors), errors=len(errors), pending=len(pending),
                blocked=cr.blocked, error_sample=dict(list(errors.items())[:20]))
    return done, errors, pending


# ------------------------------------------------------------------ ledger (layer 4)
def norm_name(s):
    s = re.sub(r"[^a-z0-9.]+", " ", str(s or "").lower())
    s = re.sub(r"\b(the|facility|facilities|member|agreement|arrangements?|due|of|and)\b", " ", s)
    return re.sub(r"[^a-z0-9]", "", s)


def load_ledger(ledger_dir=LEDGER):
    out, bad = {}, {}
    for p in sorted(Path(ledger_dir).glob("*.json")):
        try:
            doc = json.loads(p.read_text())
        except (OSError, ValueError) as e:
            bad[p.name] = f"JSON: {e}"
            continue
        errs, _ = ledger_check(doc, p.name)
        if errs:
            bad[p.name] = f"{len(errs)} error(s): {errs[0]}"
            continue
        out[doc["sym"]] = doc
    return out, bad


_GROUP = {"ddtl": "loan", "term_loan": "loan", "bridge_loan": "loan", "private_credit": "loan", "government_loan": "loan",
          "margin_loan": "loan", "revolver": "rev", "commercial_paper": "rev", "senior_notes": "bond", "secured_notes": "bond",
          "convertible": "conv", "vendor_financing": "vend", "equipment_financing": "vend", "lease_financing": "vend",
          "abs": "struct", "project_finance": "struct", "jv_financing": "struct"}
_STOP = set("facility facilities financing arrangement arrangements note notes senior loan loans term and the credit "
            "agreement license licence software recourse nonrecourse non due of member".split())


def _tokens(s):
    """distinctive words of a facility name: '2.875% Convertible Senior Notes due 2033' -> {convertible, 2033, 2.875}"""
    s = re.sub(r"([A-Z]+)([A-Z][a-z])", r"\1 \2", str(s or ""))
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", s).lower()
    s = re.sub(r"\bnon[- ]+(?=[a-z])", "non", s)        # "Non-Renesas" is not "Renesas"; "Non-Convertible" not "Convertible"
    return {w for w in re.split(r"[^a-z0-9.]+", s) if len(w) >= 3 and w not in _STOP}


def merge_ledger(doc, rows, ccy="USD"):
    """led = the ledger doc minus lane; each facility matched to XBRL rows gets member / carry_m / period, and its
    drawn amount + effective rate follow the filing when the filing is newer. Rows matched get fid.
    Match order: xbrl_member, then normalised name, then (2026-11-13) the same type group + recourse + a shared
    distinctive word (OEM, 2033, Magnetar) among rows nothing else claimed — the UI used to do this last step alone,
    so the data and the card disagreed. A facility the ledger calls undrawn/announced becomes active when a newer
    filing shows money drawn (CoreWeave's revolver: undrawn at 30 Jun, $1.2B drawn at 30 Sep)."""
    led = {k: copy.deepcopy(v) for k, v in doc.items() if k != "lane"}
    by_member = defaultdict(list)
    for r in rows:
        by_member[_local(r["member"]).lower()].append(r)
    by_name = defaultdict(list)
    for r in rows:
        if not r.get("agg"):
            by_name[norm_name(r["name"])].append(r)
    facs = led.get("facilities") or []
    pending = []
    for fac in facs:
        cands = []
        if fac.get("xbrl_member"):
            cands = by_member.get(_local(fac["xbrl_member"]).lower(), [])
        if not cands:
            cands = [r for r in by_name.get(norm_name(fac.get("name")), []) if not r.get("fid")]
        if not cands:
            pending.append(fac)
            continue
        _link(fac, cands)
    for fac in pending:                                   # token fallback, after every exact match has claimed its rows
        if fac.get("status") in ("repaid", "refinanced", "off_balance"):
            continue
        ft = _tokens(f"{fac.get('name', '')} {fac.get('id', '')}")
        g = _GROUP.get(fac.get("type"), "other")
        best = _best_match(fac, ft, [r for r in rows if not r.get("fid") and not r.get("agg")
                                     and _GROUP.get(r.get("type"), "other") == g
                                     and (not fac.get("recourse") or not r.get("recourse") or fac["recourse"] == r["recourse"])])
        if best is not None:
            _link(fac, [best])
    _convert(facs, ccy)
    return led


def _convert(facs, ccy):
    """a facility drawn in another currency that no filing row replaced (GlobalFoundries' SGD 1.54B EDB loan) gets
    drawn_rec_m in the record's currency at the TradingView FX close on its as-of date, so totals never add SGD to USD"""
    if ccy != "USD":
        return
    for fac in facs:
        c, m = fac.get("ccy"), fac.get("drawn_m")
        if not c or c == ccy or not m or (fac.get("carry_m") is not None and fac.get("period") == fac.get("drawn_asof")):
            continue
        try:
            on = dt.date.fromisoformat(str(fac.get("drawn_asof") or today())[:10].ljust(10, "-")[:7] + "-28") \
                if len(str(fac.get("drawn_asof") or "")) < 10 else dt.date.fromisoformat(str(fac["drawn_asof"])[:10])
        except ValueError:
            on = dt.date.today()
        fx = tv_fx(c, min(on, dt.date.today()))
        if fx and fx[1] > 0:
            fac["drawn_rec_m"] = round(m / fx[1], 1)


def _best_match(fac, ft, cands):
    """score = shared distinctive words, a year or coupon ("2030", "3.25") worth 3; never a row far bigger than the
    facility (1.5x its commitment); a tie goes to the amount nearest the facility's drawn/commit, and a tie that the
    amounts cannot break stays unlinked (a wrong link is worse than none)."""
    ref = fac.get("drawn_m") or fac.get("commit_m")
    scored = []
    for r in cands:
        # never far above the commitment; and at the SAME date never far above what the research says is drawn
        # (Wolfspeed 27 Sep: $635.9M outstanding vs the $1,259.2M issued figure) — a later filing may legitimately
        # show growth (CoreWeave's OEM financing: $4.2B in June, $6.9B in September)
        same = fac.get("drawn_asof") and r.get("period") and str(fac["drawn_asof"])[:10] >= str(r["period"])[:10]
        size = max(fac.get("commit_m") or 0, (fac.get("drawn_m") or 0) if same else 0)
        if size > 0 and (r.get("carry_m") or 0) > 1.5 * size:
            continue
        sh = ft & _tokens(r.get("name"))
        sc = sum(3 if w[0].isdigit() else 1 for w in sh)
        if sc:
            amt = r.get("carry_m") if r.get("carry_m") is not None else r.get("face_m")
            dist = abs(amt - ref) / ref if (ref and amt is not None) else None
            scored.append((sc, dist, r))
    if not scored:
        return None
    top = max(x[0] for x in scored)
    tied = [x for x in scored if x[0] == top]
    if len(tied) == 1:
        return tied[0][2]
    known = sorted((x for x in tied if x[1] is not None), key=lambda x: x[1])
    if len(known) >= 1 and (len(known) == 1 or known[0][1] < known[1][1] - 0.05) and known[0][1] <= 0.25:
        return known[0][2]
    return None


def _link(fac, cands):
    if len(cands) > 1:
        same = [r for r in cands if r.get("recourse") == fac.get("recourse")]
        cands = same[:1] if fac.get("recourse") and same else [r for r in cands if not r.get("agg")] or cands
    carry = None if any(r.get("carry_m") is None for r in cands) else round(sum(r["carry_m"] for r in cands), 1)
    per = max(r["period"] for r in cands)
    fac["member"] = cands[0]["member"]
    if carry is not None:
        fac["carry_m"] = carry
    fac["period"] = per
    # at the same date a filed figure far from the researched one is a different measure (Wolfspeed's $1,259.2M
    # issued vs $635.9M outstanding) — keep the research; a later filing may show growth or paydown
    same_day = fac.get("drawn_asof") and str(per)[:10] == str(fac["drawn_asof"])[:10]
    if carry is not None and same_day and fac.get("drawn_m") and not (fac["drawn_m"] / 1.5 <= carry <= fac["drawn_m"] * 1.5):
        fac.pop("carry_m", None)
        carry = None
    if carry is not None and (not fac.get("drawn_asof") or str(per) > str(fac["drawn_asof"])):
        fac["drawn_m"], fac["drawn_asof"] = carry, per
        effs = [r["eff_pct"] for r in cands if r.get("eff_pct") is not None]
        if len(effs) == 1:
            fac["eff_rate_pct"] = effs[0]
        if carry > 0 and fac.get("status") in ("undrawn", "announced"):
            fac["status"] = "active"
    for r in cands:
        r["fid"] = fac.get("id")


# ------------------------------------------------------------------ records
def fmt_money(m, ccy="USD"):
    if m is None:
        return "n/a"
    sign = CCY_SIGN.get(ccy)
    a = abs(m)
    txt = f"{a / 1e6:.1f}T" if a >= 1e6 else (f"{a / 1000:.1f}B" if a >= 1000 else f"{a:.0f}M")
    return f"{sign}{txt}" if sign else f"{ccy} {txt}"


def verdict(rec):
    ccy = rec.get("ccy") or "USD"
    tot = rec.get("tot") or {}
    inst = [r for r in rec.get("inst") or [] if not r.get("agg") and not r.get("ccy") and not r.get("sub")]
    debt = tot.get("debt_m")
    live = [r for r in inst if (r.get("carry_m") or 0) > 0]
    isum = sum(r["carry_m"] for r in live)
    if debt is None and isum:
        debt = isum
    if not debt:
        lease = (rec.get("lease") or {}).get("op_m")
        led = rec.get("led") or {}
        if led.get("facilities"):
            commit = sum(f.get("commit_m") or 0 for f in led["facilities"])
            return clip(f"{len(led['facilities'])} facilities in the curated ledger"
                        + (f", {fmt_money(commit, ccy)} committed" if commit else "") + ".", VERDICT_MAX)
        if lease:
            return f"No borrowings tagged in the latest filing; {fmt_money(lease, ccy)} of operating leases."
        if rec.get("ev"):
            return f"No borrowings tagged in the latest filing; {len(rec['ev'])} financing 8-K(s) in two years."
        return "No borrowings tagged in the latest filing."
    head = f"Owes {fmt_money(debt, ccy)}"
    if len(live) >= 2 and isum <= 1.3 * debt:
        head += f" across {len(live)} lines"
    parts = []
    if live:
        by = defaultdict(float)
        for r in live:
            by[CAT.get(r["type"], "other")] += r["carry_m"]
        mix = [f"{fmt_money(v, ccy)} {k}" for k, v in sorted(by.items(), key=lambda kv: -kv[1])
               if v >= 0.05 * debt and k != "other"][:3]
        if mix and sum(by.values()) <= 1.3 * debt:          # lines that overlap (subtotals) are not a split
            head += ": " + ", ".join(mix)
    nonrec = tot.get("nonrec_m")
    if nonrec and debt:
        parts.append(f"{100 * nonrec / debt:.0f}% non-recourse")
    cur = tot.get("cur_m")
    if cur is None and rec.get("ladder"):
        cur = rec["ladder"].get("due12")
    if cur is None:
        cur = tot.get("cur_tv_m")
    if cur:
        parts.append(f"{fmt_money(cur, ccy)} due within 12 months")
    rate, approx = tot.get("wavg_pct"), False
    if rate is None:
        w = [(r["carry_m"], r["eff_pct"]) for r in live if r.get("eff_pct") is not None]
        if w and sum(c for c, _ in w) >= 0.5 * debt:
            rate, approx = sum(c * p for c, p in w) / sum(c for c, _ in w), True
    if rate is None and tot.get("int_exp_ttm_m") and debt:
        x = 100 * tot["int_exp_ttm_m"] / debt
        if 0.3 <= x <= 25:
            rate, approx = x, True
    if rate is not None:
        parts.append(f"{'~' if approx else ''}{rate:.1f}% average rate".replace(".0%", "%"))
    if tot.get("cash_m") is not None:
        parts.append(f"{fmt_money(tot['cash_m'], ccy)} cash")
    while parts:
        s = head + "; " + "; ".join(parts) + "."
        if len(s) <= VERDICT_MAX:
            return s
        parts.pop()
    s = head + "."
    if len(s) > VERDICT_MAX and ":" in head:
        s = head.split(":")[0] + "."
    return s[:VERDICT_MAX]


def ladder_rec(asof, form, vals, rem, fye_m):
    """The maturity table as filed, dated row by row (schedules.py), with what falls due in the next 12 and 24 months
    (long-term debt only: commercial paper and bank lines sit in tot.cur_m). None when no row can be dated."""
    m = lambda v: None if v is None else money_m(v)                  # noqa: E731
    rem_m, ys, later = m(rem), [m(v) for v in vals[:5]], m(vals[5])
    ps = SCH.parts(asof, rem_m, ys, later, fye_m)
    if not ps:
        return None
    out = {"asof": asof, "form": form, "fye_m": fye_m, "y": [[p["lab"], r1(p["v"])] for p in ps],
           "rows": {"rem": rem_m, "y": ys, "later": later}}
    for k, n in (("due12", 12), ("due24", 24)):
        v = SCH.due(ps, 0, n)
        if v is not None:
            out[k] = r1(v)
    return out


def make_record(sym, cik, row, snap, fc, filings, xc, led_doc, tv=None):
    """One company's pack record (see the brief's Pack format). tv: TradingView's debt lines (tv_lines)."""
    ccy = "USD"
    src, vals, asof, ladder, rows = {}, {}, None, None, []
    use_inst = bool(fc and not fc.get("none") and fc.get("period"))
    if use_inst:
        ccy = fc.get("ccy") or "USD"
        ndv = nd_snapshot(fc)
        f_asof = snap["asof"] if snap else None
        if ndv and (not f_asof or fc["period"] >= f_asof or ccy != "USD"):
            vals, asof = dict(ndv), fc["period"]
            if snap and f_asof == asof and ccy == "USD":
                for k, v in snap["v"].items():
                    vals.setdefault(k, v)
        elif snap:
            vals, asof = dict(snap["v"]), f_asof
        rows = build_rows(fc, ccy)
        src = {"form": fc.get("form"), "period": fc.get("period"), "filed": fc.get("filed"),
               "url": doc_url(cik, fc) if fc.get("doc") else None}
    elif snap:
        vals, asof = dict(snap["v"]), snap["asof"]
        hit = next((f for f in filings if snap.get("accn") and f["acc"] == snap["accn"]), None)
        if hit:
            src = {"form": hit["form"], "period": hit["period"], "filed": hit["filed"], "url": doc_url(cik, hit)}
        elif snap.get("accn"):
            src = {"period": asof, "url": ARCH.format(cik=int(cik), acc=snap["accn"].replace("-", ""))}
    bank = (row or {}).get("sector") == "Financials"
    T = totals_from(vals, None if bank else tv_at(tv, asof, ccy)) if vals else {}
    debt, cur, lt = T.get("debt"), T.get("cur"), T.get("lt")
    live = [r for r in rows if not r.get("agg") and not r.get("ccy") and not r.get("sub")]
    isum = sum(r.get("carry_m") or 0 for r in live)
    if T.get("dsrc") == "TradingView" and T["tagged"] is None and 0.8 <= isum * 1e6 / T["debt"] <= 1.3:
        debt = T["dsrc"] = None                # the filing's own lines already add up to it (CoreWeave): they are the total
    rec_m = sum(r.get("carry_m") or 0 for r in live if r.get("recourse") == "recourse")
    non_m = sum(r.get("carry_m") or 0 for r in live if r.get("recourse") == "non_recourse")
    conv_rows = sum(r.get("carry_m") or 0 for r in live if r["type"] == "convertible")
    m = lambda k: money_m(vals.get(k))  # noqa: E731
    wavg = vals.get("LongtermDebtWeightedAverageInterestRate", vals.get("DebtWeightedAverageInterestRate"))
    ints = {}
    if snap and ccy == "USD":
        ints = {k: snap[k] for k in ("int", "paid") if snap.get(k)}
    if use_inst:
        for k, v in nd_interest(fc).items():
            if k not in ints or v[1] > ints[k][1]:
                ints[k] = v
    tot = {"debt_m": money_m(debt), "cur_m": money_m(cur), "lt_m": money_m(lt),
           "recourse_m": r1(rec_m) if (rec_m or non_m) else None, "nonrec_m": r1(non_m) if (rec_m or non_m) else None,
           "secured_m": m("SecuredDebt"), "conv_m": m("ConvertibleNotesPayable") or (r1(conv_rows) if conv_rows else None),
           "cp_m": money_m(T.get("cp")), "cur_src": "TradingView" if T.get("src") == "TradingView" else None,
           "debt_src": "TradingView" if T.get("dsrc") == "TradingView" else None,
           "lease_in": 1 if T.get("lease_in") and debt is not None else None,
           # TradingView's total (leases out) when it is well above the filing's tags: shown as a note, not used
           "tv_m": money_m(T["tv"]) if debt is not None and T.get("tv") and T["tv"] > debt * 1.1 + 50e6 else None,
           "chk": 1 if T.get("chk") else None,
           # shown on the card only, when the filing tags neither a current line nor a table: the 360° page must not
           # lower a filing's maturity table with it (CoreWeave)
           "cur_tv_m": money_m(T.get("line")) if cur is None and T.get("dsrc") == "TradingView" else None, "wavg_pct": pct(wavg) if wavg is not None else None,
           "int_exp_ttm_m": money_m(ints["int"][0]) if ints.get("int") else None,
           "int_paid_ttm_m": money_m(ints["paid"][0]) if ints.get("paid") else None,
           "cash_m": m("CashAndCashEquivalentsAtCarryingValue"), "asof": asof}
    # maturity ladder: frames (10-K) or the instance's own, whichever is newer
    fye_m = next((fye_month(str(f["period"])[5:].replace("-", "")) for f in filings or []
                  if str(f.get("form") or "").split("/")[0] in ("10-K", "10-KT", "20-F", "40-F") and f.get("period")), None) or 12
    lad_src = None
    if snap and snap.get("ladders") and ccy == "USD":
        # the newest table whose rows can be dated: a year end, or a quarter with its part-year row tagged
        pick = next((x for x in snap["ladders"] if x[2] is not None or SCH.is_year_end(x[0], fye_m)), None)
        if pick:
            lad_src = (pick[0], pick[1], "10-K" if SCH.is_year_end(pick[0], fye_m) else "10-Q", pick[2])
    if use_inst:
        ndv_l = [vals.get(t) for t in LADDER] if asof == fc["period"] else []
        rem_v = vals.get(REM) if asof == fc["period"] else None
        if any(v is not None for v in ndv_l) and (not lad_src or fc["period"] >= lad_src[0]):
            lad_src = (fc["period"], ndv_l, fc.get("form"), rem_v)
    if lad_src and any(v is not None for v in lad_src[1]):
        ladder = ladder_rec(lad_src[0], lad_src[2], lad_src[1], lad_src[3], fye_m)
    revs = [r for r in rows if r["type"] == "revolver" and not r.get("agg") and not r.get("ccy")]
    s_ = lambda k: r1(sum(r[k] for r in revs if r.get(k) is not None)) if any(r.get(k) is not None for r in revs) else None  # noqa: E731
    liq = {"rev_cap_m": s_("cap_m") if revs else m("LineOfCreditFacilityMaximumBorrowingCapacity"),
           "rev_drawn_m": s_("carry_m") if revs else m("LineOfCredit"),
           "rev_avail_m": s_("avail_m") if revs else m("LineOfCreditFacilityRemainingBorrowingCapacity"),
           "lc_m": s_("lc_m") if revs else m("LettersOfCreditOutstandingAmount"),
           "commit_fee_bp": next((r["fee_bp"] for r in revs if r.get("fee_bp") is not None), None)}
    if revs and liq["rev_cap_m"] is None:
        liq["rev_cap_m"] = m("LineOfCreditFacilityMaximumBorrowingCapacity")
    if revs and liq["lc_m"] is None:
        liq["lc_m"] = m("LettersOfCreditOutstandingAmount")
    op, fin = lease_totals(vals)
    lease = {"op_m": money_m(op), "fin_m": money_m(fin), "cur_m": money_m(T.get("lease_cur")),
             "not_commenced_m": money_m(vals.get("_nyc"))}
    cmt = None
    pv = vals.get("UnrecordedUnconditionalPurchaseObligationBalanceSheetAmount", vals.get("PurchaseObligation"))
    if pv is not None:
        cmt = {"purchase_m": money_m(pv), "asof": asof}
    elif snap and snap.get("cmt") and ccy == "USD":
        cmt = {"purchase_m": money_m(snap["cmt"][1]), "asof": snap["cmt"][0]}
    ev = []
    for f in financing_8ks(filings)[:EV_MAX]:
        ev.append({"d": f["filed"], "form": f["form"], "items": f["items"], "url": doc_url(cik, f),
                   "x": (xc or {}).get(f["acc"]) or None})
    led = merge_ledger(led_doc, rows, ccy) if led_doc else None
    if len(rows) > INST_MAX:
        rows = rows[:INST_MAX]
    rec = {"sym": sym, "name": (row or {}).get("name") or (led_doc or {}).get("name"), "ccy": ccy,
           "cik": int(cik) if cik else None, "src": src or None, "tot": tot, "ladder": ladder,
           "liq": liq if any(v is not None for v in liq.values()) else None,
           "lease": lease if any(v is not None for v in lease.values()) else None,
           "cmt": cmt, "inst": rows, "led": led, "ev": ev}
    rec = drop_none(rec)
    if not (rec.get("tot", {}).get("debt_m") is not None or rec.get("inst") or rec.get("led") or rec.get("ev")
            or rec.get("lease") or rec.get("liq")):
        return None
    rec["verdict"] = verdict(rec)
    return rec


def ledger_only_record(sym, doc):
    led = merge_ledger(doc, [])
    ccys = Counter(f.get("ccy") for f in led.get("facilities") or [] if f.get("ccy"))
    rec = drop_none({"sym": sym, "name": doc.get("name"), "ccy": ccys.most_common(1)[0][0] if ccys else "USD",
                     "led": led, "inst": [], "ev": []})
    rec["verdict"] = verdict(rec)
    return rec


# ------------------------------------------------------------------ pack
def write_pack(recs, meta, out_dir=OUT):
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    buckets = [dict() for _ in range(NB)]
    for sym in sorted(recs):
        buckets[bucket(sym)][sym] = recs[sym]
    sizes = []
    for k, b in enumerate(buckets):
        raw = json.dumps(b, separators=(",", ":"), ensure_ascii=False).encode()
        if len(raw) > BUCKET_MAX:                        # trim the longest instrument lists until it fits
            for sym in sorted(b, key=lambda s: -len(json.dumps(b[s]))):
                r = b[sym]
                if len(r.get("inst") or []) > 25:
                    r["inst"] = r["inst"][:25]
                raw = json.dumps(b, separators=(",", ":"), ensure_ascii=False).encode()
                if len(raw) <= BUCKET_MAX:
                    break
        atomic_write_bytes(out_dir / f"b{k}.json", raw)
        sizes.append(len(raw))
    idx = {"meta": meta, "b": {s: bucket(s) for s in sorted(recs)}}
    raw = json.dumps(idx, separators=(",", ":"), ensure_ascii=False).encode()
    atomic_write_bytes(out_dir / "index.json", raw)
    return sizes, len(raw)


def build_pack(cr, F, cik_of, universe, all_rows, ledger, out_dir=OUT):
    t0 = time.time()
    recs, tv = {}, tv_lines()
    by_cik = defaultdict(list)
    for sym in universe:
        cik = cik_of.get(norm_us(sym))
        if cik:
            by_cik[cik].append(sym)
    for cik, syms in by_cik.items():
        snap = frames_snapshot(F, cik)
        raw = cr.sub.cached(sub_rel(f"CIK{int(cik):010d}.json"))
        filings = recent_filings(json.loads(raw)) if raw else []
        per = latest_periodic(filings)
        fc = load_facts(cik, per["acc"] if per else None)
        xc = load_x8k(cik)
        for sym in syms:
            try:
                r = make_record(sym, cik, universe.get(sym), snap, fc, filings, xc, ledger.get(sym), tv.get(sym))
            except Exception as e:                       # noqa: BLE001 — one odd filing never sinks the pack
                log(f"debt: record {sym} failed: {type(e).__name__}: {e}")
                r = None
            if r:
                recs[sym] = r
    for sym, doc in ledger.items():
        if sym not in recs:
            recs[sym] = ledger_only_record(sym, doc)
    homes = home_aliases(recs, all_rows)
    n_alias = 0
    for home, us_sym in homes.items():
        if home not in recs and us_sym in recs:
            recs[home] = dict(recs[us_sym], sym=home, alias_of=us_sym)
            n_alias += 1
    latest = max((r.get("src", {}).get("period") or "" for r in recs.values()), default=None)
    meta = {"as_of": today().isoformat(), "built": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "n": len(recs), "n_inst": sum(1 for r in recs.values() if r.get("inst")),
            "n_ledger": sum(1 for r in recs.values() if r.get("led")),
            "n_ev": sum(1 for r in recs.values() if r.get("ev")), "n_alias": n_alias, "latest_period": latest,
            "src": "SEC XBRL + 8-K + curated", "units": "millions of ccy; rates %; spreads/fees bp"}
    sizes, isz = write_pack(recs, meta, out_dir)
    log(f"debt: pack {len(recs)} records ({meta['n_inst']} with instruments, {meta['n_ev']} with events, "
        f"{meta['n_ledger']} ledger, {n_alias} home aliases) · {(sum(sizes) + isz) / 1e6:.2f} MB · largest bucket "
        f"{max(sizes) / 1024:.0f} KB · {time.time() - t0:.0f}s → {Path(out_dir).relative_to(ROOT) if str(out_dir).startswith(str(ROOT)) else out_dir}")
    return recs, meta, sizes


def sanity(recs, universe, cik_of, F, cands):
    n_cik = sum(1 for s in universe if cik_of.get(norm_us(s)))
    with_tot = sum(1 for r in recs.values() if (r.get("tot") or {}).get("debt_m") is not None)
    off = []
    for s, r in recs.items():
        live = [x for x in r.get("inst") or [] if not x.get("agg") and not x.get("ccy") and not x.get("sub")]
        isum = sum(x.get("carry_m") or 0 for x in live)
        dm = (r.get("tot") or {}).get("debt_m")
        if dm and dm > 500 and isum and not 0.5 <= isum / dm <= 1.6:
            off.append((s, dm, round(isum, 1)))
    log(f"debt: universe {len(universe)} US lines · {n_cik} with a CIK · {with_tot} with frames/instance totals · "
        f"{len(cands)} gated for instruments · inst-sum vs total outside 0.5-1.6x: {len(off)} (e.g. {off[:6]})")
    big = sorted(((r["tot"]["debt_m"], s) for s, r in recs.items() if (r.get("tot") or {}).get("debt_m")
                  and r.get("ccy") == "USD" and not r.get("alias_of")), reverse=True)[:5]
    log(f"debt: largest debts {big}")
    c = recs.get("CRWV")
    if c:
        log("debt: CRWV " + json.dumps({"verdict": c.get("verdict"), "tot": c.get("tot"), "liq": c.get("liq"),
                                        "n_inst": len(c.get("inst") or []), "n_ev": len(c.get("ev") or []),
                                        "led": bool(c.get("led"))}))
        for x in c.get("inst") or []:
            log(f"   {x.get('id', ''):46s} {x.get('type', ''):18s} {str(x.get('recourse')):13s} carry={x.get('carry_m')}"
                f" cap={x.get('cap_m')} eff={x.get('eff_pct')} stated={x.get('stated_pct')} {x.get('base', '')}"
                f"+{x.get('spread_bp', '')} mat={x.get('maturity')} agg={x.get('agg', 0)}")


# ------------------------------------------------------------------ orchestration
def gate(F, cik_of, universe, ledger):
    """CIKs for the per-instrument pass: >= $100M debt by the frames, a ledger file, or a large filer the USD frames
    do not see (20-F/40-F in another currency, IFRS)."""
    out = set()
    for sym, row in universe.items():
        cik = cik_of.get(norm_us(sym))
        if not cik:
            continue
        snap = frames_snapshot(F, cik)
        debt = totals_from(snap["v"])["debt"] if snap else None
        if (debt or 0) / 1e6 >= GATE_M or sym in ledger:
            out.add(cik)
        elif not snap and (row.get("mcap") or 0) >= FOREIGN_MCAP:
            out.add(cik)
    return out


def changed_ciks(cr, start, end):
    """CIKs that filed a periodic report or an 8-K on days start..end (US/Eastern) by the EDGAR daily form index."""
    forms = set(PERIODIC) | {f + "/A" for f in PERIODIC} | {"8-K", "8-K/A", "6-K"}
    tet = et_today()
    ciks, last_ok, day = set(), None, start
    while day <= end:
        if day.weekday() < 5:
            q = (day.month - 1) // 3 + 1
            fresh = None if day < tet - dt.timedelta(days=3) else 6 * 3600
            raw = cr.sub.get(DAILY_IDX_URL.format(y=day.year, q=q, ymd=day.strftime("%Y%m%d")),
                             f"daily-index/form.{day:%Y%m%d}.idx", fresh, kind="text")
            if raw is not None:
                ciks |= parse_form_index(raw.decode("latin-1"), forms=forms)
            elif day >= tet - dt.timedelta(days=2):
                break
        last_ok = day
        day += dt.timedelta(days=1)
    return ciks, last_ok


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("cmd", nargs="?", default="build", choices=("crawl", "nightly", "build"))
    ap.add_argument("--offline", action="store_true", help="build: caches only, no network")
    ap.add_argument("--budget-s", type=float, default=None, help="stop starting new companies after this many seconds")
    ap.add_argument("--only", default="", help="comma-separated symbols to process (crawl/nightly)")
    ap.add_argument("--workers", type=int, default=WORKERS)
    ap.add_argument("--rate", type=float, default=RATE)
    a = ap.parse_args(argv)
    t0 = time.time()
    offline = a.offline and a.cmd == "build"
    cr = Crawler(rate=min(a.rate, RATE), offline=offline, workers=a.workers)
    try:
        prev = json.loads(PROGRESS.read_text())
    except (OSError, ValueError):
        prev = {}
    cr.prog = {k: prev.get(k) for k in ("idx_last", "pending", "crawl_done") if prev.get(k) is not None}
    cr.prog.update(mode=a.cmd, pid=__import__("os").getpid())
    try:
        cik_of = load_cik_map(cr.sub)
    except EdgarBlocked as e:
        log(f"debt: SEC blocked ({e}) — check SEC_CONTACT")
        return 2
    universe = load_universe()
    all_rows = load_universe(all_regions=True)
    ledger, bad = load_ledger()
    for k, v in bad.items():
        log(f"debt: ledger {k} skipped — {v}")
    try:
        F = fetch_frames(cr.ed, offline)
    except EdgarBlocked as e:
        cr.blocked = str(e)
        log(f"debt: SEC blocked during frames ({e}); building from cache")
        cr.ed.offline = cr.sub.offline = True
        F = fetch_frames(cr.ed, True)
    cands = gate(F, cik_of, universe, ledger)
    ucik = sorted({cik_of[norm_us(s)] for s in universe if cik_of.get(norm_us(s))})
    only = {cik_of.get(norm_us(s.strip())) for s in a.only.split(",") if s.strip()} - {None}
    log(f"debt: {a.cmd} · {len(universe)} US lines · {len(ucik)} CIKs · {len(cands)} gated for instruments · "
        f"{len(ledger)} ledger files")
    rc = 0
    if a.cmd in ("crawl", "nightly") and not cr.blocked:
        if only:
            jobs = [(c, c in cands or True, 0) for c in sorted(only)]
        elif a.cmd == "crawl":
            order = sorted(ucik, key=lambda c: (c not in cands, c))
            jobs = [(c, c in cands, SUB_MAX_AGE_CRAWL) for c in order]
        else:
            tet = et_today()
            last = cr.prog.get("idx_last")
            start = d(last) + dt.timedelta(days=1) if last else tet - dt.timedelta(days=4)
            start = max(start, tet - dt.timedelta(days=10))
            try:
                filed, last_ok = changed_ciks(cr, start, tet - dt.timedelta(days=1))
            except EdgarBlocked:
                raise
            except Exception as e:                       # noqa: BLE001
                log(f"debt: daily index unavailable ({e}); rotation only")
                filed, last_ok = set(), None
            uset = set(ucik)
            sel = {}
            for c in cr.prog.get("pending") or []:
                if c in uset:
                    sel[c] = 3600
            for c in filed & uset:
                sel[c] = 3600
            for c in cands:
                if c not in sel and not (CACHE / str(c)).exists():
                    sel[c] = SUB_MAX_AGE_NIGHTLY
            wk = today().toordinal() % 7
            for c in ucik:
                if c not in sel and c % 7 == wk and (cr.sub.age_s(sub_rel(f"CIK{c:010d}.json")) or 1e9) > SUB_MAX_AGE_NIGHTLY:
                    sel[c] = 0
            jobs = [(c, c in cands, age) for c, age in sorted(sel.items(), key=lambda kv: (kv[1] != 3600, kv[0]))]
            if last_ok:
                cr.prog["idx_last"] = str(last_ok)
            log(f"debt: nightly · {len(filed & uset)} filed since {start} · {len(jobs)} companies selected")
        done, errors, pending = run_fetch(cr, jobs, a.budget_s)
        cr.prog["pending"] = sorted(set(pending)) if a.cmd == "nightly" or pending else []
        if a.cmd == "crawl" and not only and not pending:
            cr.prog["crawl_done"] = today().isoformat()
        log(f"debt: fetched {len(done)} · errors {len(errors)} · pending {len(pending)} · {cr.requests()} requests · "
            f"{cr.mb()} MB gz · {(time.time() - t0) / 60:.1f} min")
        for c, e in list(errors.items())[:12]:
            log(f"   error CIK {c}: {e}")
        if cr.blocked:
            log(f"debt: STOPPED — {cr.blocked}")
            rc = 3
    cr.progress(force=True, phase="pack")
    recs, meta, sizes = build_pack(cr, F, cik_of, universe, all_rows, ledger)
    sanity(recs, universe, cik_of, F, cands)
    cr.progress(force=True, phase="done", finished=dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                records=meta["n"], n_inst=meta["n_inst"], n_ev=meta["n_ev"], runtime_min=round((time.time() - t0) / 60, 1))
    return rc


if __name__ == "__main__":
    sys.exit(main())
