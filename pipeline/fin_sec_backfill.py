#!/usr/bin/env python3
"""fin_sec_backfill.py — SEC XBRL statement history for US names TradingView no longer serves (2026-11-11).

What it does
  Competitor Analysis ▸ Financials reads one record per company from web/data/fin/<2 hex>.json, written nightly by
  fetch_financials.py from TradingView's scanner. Companies TradingView dropped (takeovers and delistings since July:
  EA, WBD, QRVO, KVUE, AVB, EQR, WBS, ROKU, LBRDA, SKYT …) or has no statements for yet (new listings) show
  "No statement history". For US filers this script rebuilds the same record from SEC company facts
  (data.sec.gov/api/xbrl/companyfacts) and writes

    data/fin_sec.json   {as_of, built, n, rows {sym: record}, skipped {sym: reason}, ciks {sym: cik},
                         notes {sym: "registrant renamed: …"}, source}

  fetch_financials.py merges these rows, after its TradingView pass and carry-forward, for universe names that still
  have no record. TradingView always wins: a fresh TradingView record or one carrying "kept" is never a target.

Why SEC
  Free, no auth, no billing, and the registrant's own numbers. Only the US (10-K/10-Q filers, plus 20-F filers that
  tag in ifrs-full, annual only) — the other regulators publish HTML/PDF.

Targets
  US universe names (region US, not ETFs) that are absent from the shards (fetch_financials lists those it knows
  about in web/data/fin/_none.json: gone / new / none) or carry an earlier SEC row (src == "sec", refreshed).
  Records with "kept" or "via" are TradingView's and are skipped. CIKs come from SEC company_tickers.json, then
  archive/valmodel-study/ticker_cik.json, then growth-model's sec_facts_wide.parquet, then HAND below; every CIK is
  checked against the universe name (current SEC name, else formerNames — renamed registrants are listed in
  `notes`) because tickers get reused (TRT, BRR, IMC, ALDF); a mismatch is rejected and reported.

Record (fetch_financials' schema; amounts in the reporting currency `cur`, integers via fetch_financials.num)
  cur, lc, usd, sector, fy, fye, fym, qe, fpc, rel (last periodic filing date), form (its form), src = "sec",
  sh, ql / qf / yl, q {rev gp ebitda ni eps fcf capex ta debt} 16 quarters, y {… + dps epsb} 6 years,
  t {rev gp ebitda ni eps fcf capex} 8 TTM points (sums of 4 quarters), s {fq fy ttm} latest-period scalars.
  Conventions matched to TradingView (checked against live records): period ends snap to the nominal month end
  (52/53-week years), FY label = the calendar year holding most of the fiscal year (Jan–May year ends take the
  year they began, June goes to the year it ends), capex POSITIVE, fcf = operating cash flow − capex, ebitda =
  operating income + D&A, debt = all borrowings + operating and finance lease liabilities (banks add repos,
  fed funds purchased and consolidated-VIE beneficial interests), bank revenue = interest income + non-interest
  income, rd and dividends paid negative, roe/roa = TTM net income over the average of now and a year ago.
  Quarters: 3-month facts first, else YTD differences (cash-flow lines are YTD in 10-Qs), Q4 = FY − 9M YTD or
  FY − (Q1+Q2+Q3); for the same period the latest filing (the restated value) wins.

  Splits: per-share and share figures filed before a split are rescaled (split events read from restated
  comparatives, as deep-value-lab does). YTD differences pair the two figures filed closest together, so a restated
  year never meets an unrestated nine months. Q4 EPS (no 3-month fact) = Q4 net income to common / Q4 diluted
  shares (4 x the year's weighted average less Q1–Q3). 20-F/40-F rows carry no per-share lines (per ordinary
  share, while TradingView's are per ADR) and no quarters (6-Ks are not tagged).

Known differences vs TradingView (--compare, 2026-11-11: AAPL MSFT JPM NVDA O WMT + 40 random US names; share of
aligned points within 1%, quarterly / annual: rev 92/87, ni 94/87, eps 90/91 (or within a cent), fcf 79/76,
capex 93/83, ta 92/81, debt 82/74; quarter labels 100%, year labels 93% — 20-F filers lag a year)
  - Net income is the GAAP NetIncomeLoss line; TradingView sometimes shows income to common (LAZ) or continuing
    operations (CLW 2024). Restated years (disposals) show the restated figure; TradingView often keeps the original.
  - Banks / insurers / brokers: TradingView normalises cash flow (JPM, FG, MELI fcf differ); bank revenue
    (interest + non-interest income) lands within ~1% (JPM) to ~5% (BAC). TradingView's annual balance sheets
    sometimes differ from the 10-K itself (CBRL, MTZ, CNC, TTI); its quarters match.
  - Capex adds capitalised software (PaymentsToDevelopSoftware) and fcf = ocf − that capex; TradingView's fcf
    subtracts PP&E only for such filers (PAY). REIT capex excludes property acquisitions.
  - Debt: revolvers and term loans tagged only with dimensions are invisible in companyfacts (O, BWIN read low);
    otherwise balance-sheet lines + leases match TradingView to the dollar (MSFT, JPM, WMT, LITE, TMP).
  - EBITDA adds back D&A only; TradingView also adds back some unusual charges (NVDA FY23, MSFT, WMT older years).

Usage
  fin_sec_backfill.py                       # default targets -> data/fin_sec.json
  fin_sec_backfill.py --list                # print the targets and exit
  fin_sec_backfill.py --only EA,SKYT --out /tmp/fin_sec.json
  fin_sec_backfill.py --compare AAPL,MSFT,JPM,NVDA,O,WMT   # match rates vs the live TradingView records
  fin_sec_backfill.py --patch               # also write rows into web/data/fin shards (absent / src=sec only)
  fin_sec_backfill.py --fin-dir DIR         # read targets from (and --patch into) another shard directory
  fin_sec_backfill.py --offline             # SEC cache only, no network
"""
import argparse
import csv
import datetime as dt
import hashlib
import json
import re
import sys
import time
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import build_earnings_ledger as bel      # noqa: E402  (Edgar, load_cik_map, nominal_month, tv_label, atomic writes)
import fetch_financials as ffin          # noqa: E402  (shard_of, q_labels, num, usd_rate, NQ/NY/NT, SCAL_*)

DATA = ROOT / "data"
UNIVERSE = DATA / "universe.csv"
FIN_DIR = ROOT / "web" / "data" / "fin"
OUT = DATA / "fin_sec.json"
ARCHIVE_CIK = ROOT / "archive" / "valmodel-study" / "ticker_cik.json"
GM_FACTS = ROOT.parent / "growth-model" / "data" / "sec_facts_wide.parquet"
FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{:010d}.json"
SUBS_URL = "https://data.sec.gov/submissions/CIK{:010d}.json"
MAX_AGE_S = 7 * 86400
NQ, NY, NT = ffin.NQ, ffin.NY, ffin.NT

# names missing from every CIK source (cik, expected name); each one is still checked against SEC's name
HAND = {
    "EA": (712515, "Electronic Arts"),
    "SKYT": (1819974, "SkyWater Technology"),
    "AXIA": (1439124, "AXIA Energia"),
    "EQR": (906107, "Equity Residential"),         # the archive maps EQR to its operating partnership
    "TRT": (None, "Trio-Tech International"),     # universe carries only the ticker as its name
}
# names with no EDGAR registrant, and why (reported instead of "no CIK in any source")
NO_SEC = {"ASBH": "no EDGAR registrant — American Savings Bank, N.A. reports to its bank regulator, not the SEC"}

PERIODIC = {"10-K", "10-Q", "10-KT", "10-QT", "20-F", "40-F"}
REGISTRATION = {"S-1", "S-4", "S-11", "F-1", "F-4", "10-12B", "10-12G"}   # new listings: fill gaps only

# concept -> (kind, tags); kind: flow (YTD differencing), ps (per share), avg (3-month facts only), inst (balance)
GAAP = {
    "rev": ("flow", ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
                     "RevenueFromContractWithCustomerIncludingAssessedTax", "RealEstateRevenueNet",
                     "OperatingLeasesIncomeStatementLeaseRevenue", "OperatingLeaseLeaseIncome",
                     "InterestAndDividendIncomeOperating"]),          # REITs: lease income; mortgage REITs: interest
    "int_inc": ("flow", ["InterestAndDividendIncomeOperating", "InterestIncomeOperating", "InterestAndFeeIncomeLoansAndLeases"]),
    "nonint": ("flow", ["NoninterestIncome"]),
    "gp": ("flow", ["GrossProfit"]),
    "cogs": ("flow", ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold", "CostOfServices",
                      "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization"]),
    "oi": ("flow", ["OperatingIncomeLoss"]),
    "da": ("flow", ["DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet",
                    "DepreciationAndAmortization", "CostDepreciationAmortizationAndDepletion"]),
    "dep": ("flow", ["Depreciation", "DepreciationNonproduction"]),
    "amort": ("flow", ["AmortizationOfIntangibleAssets", "FiniteLivedIntangibleAssetsAmortizationExpense"]),
    "ni": ("flow", ["NetIncomeLoss", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss"]),
    "pretax": ("flow", ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"]),
    "rd": ("flow", ["ResearchAndDevelopmentExpense", "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost"]),
    "ocf": ("flow", ["NetCashProvidedByUsedInOperatingActivities", "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations"]),
    "icf": ("flow", ["NetCashProvidedByUsedInInvestingActivities", "NetCashProvidedByUsedInInvestingActivitiesContinuingOperations"]),
    "fincf": ("flow", ["NetCashProvidedByUsedInFinancingActivities", "NetCashProvidedByUsedInFinancingActivitiesContinuingOperations"]),
    "capex": ("flow", ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets",
                       "PaymentsForCapitalImprovements", "PaymentsToAcquireOtherPropertyPlantAndEquipment",
                       "PaymentsToDevelopRealEstateAssets"]),
    "capsw": ("flow", ["PaymentsToDevelopSoftware", "PaymentsForSoftware"]),
    "div": ("flow", ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends", "PaymentsOfOrdinaryDividends"]),
    "buyback": ("flow", ["PaymentsForRepurchaseOfCommonStock"]),
    "issue": ("flow", ["ProceedsFromIssuanceOfCommonStock"]),
    "eps": ("ps", ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"]),
    "epsb": ("ps", ["EarningsPerShareBasic", "EarningsPerShareBasicAndDiluted"]),
    "dps": ("ps", ["CommonStockDividendsPerShareCashPaid", "CommonStockDividendsPerShareDeclared"]),
    "shd": ("avg", ["WeightedAverageNumberOfDilutedSharesOutstanding"]),
    "eps3": ("ps3", ["EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted", "EarningsPerShareBasic"]),
    "ni_c": ("flow", ["NetIncomeLossAvailableToCommonStockholdersDiluted", "NetIncomeLossAvailableToCommonStockholdersBasic",
                      "NetIncomeLoss"]),
    "ta": ("inst", ["Assets"]),
    "ca": ("inst", ["AssetsCurrent"]),
    "cl": ("inst", ["LiabilitiesCurrent"]),
    "tl": ("inst", ["Liabilities"]),
    "tle": ("inst", ["LiabilitiesAndStockholdersEquity"]),
    "eq": ("inst", ["StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "StockholdersEquity"]),
    "eqp": ("inst", ["StockholdersEquity"]),
    "gw": ("inst", ["Goodwill"]),
    "cashe": ("inst", ["CashAndCashEquivalentsAtCarryingValue", "Cash",
                       "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"]),
    "cashsti": ("inst", ["CashCashEquivalentsAndShortTermInvestments"]),
    "sti": ("inst", ["ShortTermInvestments", "MarketableSecuritiesCurrent", "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
                     "DebtSecuritiesCurrent"]),
}
# debt pieces (instants), see debt_parts()
DEBT_TAGS = {
    "ltd_tot": ["LongTermDebt"],
    "ltd_tot_fl": ["LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities", "DebtAndCapitalLeaseObligations"],
    "debt_all": ["DebtLongtermAndShorttermCombinedAmount"],
    "ltd_cur": ["LongTermDebtCurrent"],
    "ltd_cur_fl": ["LongTermDebtAndCapitalLeaseObligationsCurrent"],
    "debt_cur": ["DebtCurrent"],
    "ltd_nc": ["LongTermDebtNoncurrent"],
    "ltd_nc_fl": ["LongTermDebtAndCapitalLeaseObligations"],
    "stb": ["ShortTermBorrowings", "CommercialPaper", "OtherShortTermBorrowings"],
    "repo": ["FederalFundsPurchasedAndSecuritiesSoldUnderAgreementsToRepurchase"],
    "ffp": ["FederalFundsPurchased"],
    "ssr": ["SecuritiesSoldUnderAgreementsToRepurchase"],
    "fhlb": ["AdvancesFromFederalHomeLoanBanks"],
    "vie": ["BeneficialInterest"],
    "ol": ["OperatingLeaseLiability"], "ol_cur": ["OperatingLeaseLiabilityCurrent"], "ol_nc": ["OperatingLeaseLiabilityNoncurrent"],
    "fl": ["FinanceLeaseLiability", "CapitalLeaseObligations"],
    "fl_cur": ["FinanceLeaseLiabilityCurrent", "CapitalLeaseObligationsCurrent"],
    "fl_nc": ["FinanceLeaseLiabilityNoncurrent", "CapitalLeaseObligationsNoncurrent"],
    "other_bor": ["OtherBorrowings"],
    # small filers without the main tags: (total, current, noncurrent) per instrument family
    "conv": ["ConvertibleNotesPayable", "ConvertibleDebt"],
    "conv_cur": ["ConvertibleNotesPayableCurrent", "ConvertibleDebtCurrent"],
    "conv_nc": ["ConvertibleDebtNoncurrent", "ConvertibleLongTermNotesPayable"],
    "notes": ["NotesPayable", "SeniorNotes", "UnsecuredDebt"],
    "notes_cur": ["NotesPayableCurrent", "NotesPayableToBankCurrent"],
    "notes_nc": ["LongTermNotesPayable", "NotesPayableToBankNoncurrent", "SeniorLongTermNotes"],
    "loans": ["LoansPayable"],
    "loans_cur": ["LoansPayableCurrent", "LinesOfCreditCurrent"],
    "loans_nc": ["LongTermLoansPayable", "LongTermLineOfCredit"],
    "loc": ["LineOfCredit"],
    "secured": ["SecuredDebt"],
    "secured_cur": ["SecuredDebtCurrent"],
    "secured_nc": ["SecuredLongTermDebt"],
    "other_nc": ["OtherLongTermDebtNoncurrent"],
    "dica": ["DebtInstrumentCarryingAmount"],
}
IFRS = {
    "rev": ("flow", ["Revenue", "RevenueFromContractsWithCustomers", "RevenueFromSaleOfGoods"]),
    "gp": ("flow", ["GrossProfit"]),
    "oi": ("flow", ["ProfitLossFromOperatingActivities"]),
    "da": ("flow", ["DepreciationAndAmortisationExpense", "AdjustmentsForDepreciationAndAmortisationExpense"]),
    "ni": ("flow", ["ProfitLossAttributableToOwnersOfParent", "ProfitLoss"]),
    "pretax": ("flow", ["ProfitLossBeforeTax"]),
    "rd": ("flow", ["ResearchAndDevelopmentExpense"]),
    "ocf": ("flow", ["CashFlowsFromUsedInOperatingActivities"]),
    "icf": ("flow", ["CashFlowsFromUsedInInvestingActivities"]),
    "fincf": ("flow", ["CashFlowsFromUsedInFinancingActivities"]),
    "capex": ("flow", ["PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
                       "PurchaseOfPropertyPlantAndEquipment"]),
    "div": ("flow", ["DividendsPaidClassifiedAsFinancingActivities", "DividendsPaid"]),
    "eps": ("ps", ["DilutedEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare", "BasicEarningsLossPerShare"]),
    "epsb": ("ps", ["BasicEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare"]),
    "ta": ("inst", ["Assets"]),
    "ca": ("inst", ["CurrentAssets"]),
    "cl": ("inst", ["CurrentLiabilities"]),
    "tl": ("inst", ["Liabilities"]),
    "eq": ("inst", ["Equity", "EquityAttributableToOwnersOfParent"]),
    "eqp": ("inst", ["EquityAttributableToOwnersOfParent", "Equity"]),
    "gw": ("inst", ["Goodwill"]),
    "cashe": ("inst", ["CashAndCashEquivalents"]),
}
IFRS_DEBT = {"bor": ["Borrowings"], "bor_cur": ["CurrentBorrowings", "ShorttermBorrowings",
                                                "CurrentPortionOfLongtermBorrowings"],
             "bor_nc": ["NoncurrentBorrowings", "LongtermBorrowings"],
             "lease_cur": ["CurrentLeaseLiabilities"], "lease_nc": ["NoncurrentLeaseLiabilities"]}


# ------------------------------------------------------------------ small helpers
def _date(s):
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def nkey(d):
    """(year, month) of the nominal month end — 2026-09-26 and 2026-10-03 are both September quarters."""
    return bel.nominal_month(d)


def kshift(k, months):
    y, m = k[0], k[1] - months
    while m <= 0:
        y, m = y - 1, m + 12
    while m > 12:
        y, m = y + 1, m - 12
    return (y, m)


def kend(k):
    return bel._month_end(k[0], k[1])


def epoch(d):
    return int(dt.datetime(d.year, d.month, d.day, tzinfo=dt.timezone.utc).timestamp())


def tv_fy_label(k):
    """TradingView's fiscal-year label for a year ending in nominal month k (Jan–May: the year it began)."""
    return k[0] - 1 if k[1] <= 5 else k[0]


def form_rank(form):
    base = str(form or "").split("/")[0].strip()
    return 2 if base in PERIODIC else (1 if base in REGISTRATION else 0)


# ------------------------------------------------------------------ names
STOP = {"inc", "incorporated", "corp", "corporation", "co", "company", "companies", "ltd", "limited", "plc", "sa",
        "nv", "ag", "se", "the", "class", "sponsored", "adr", "ads", "lp", "llc", "na", "holdings", "holding",
        "group", "and", "of", "common", "stock", "shares", "ordinary", "de", "fi", "new", "spac", "partners"}
ROMAN = re.compile(r"^(?:[ivx]{2,6}|\d{1,2})$")
# words too common to identify a company on their own ("Equity Residential" is not "Vivmark Residential")
GENERIC = {"american", "america", "national", "international", "global", "united", "first", "general", "capital",
           "financial", "finance", "bancorp", "bancshares", "bank", "savings", "trust", "investment", "investments",
           "acquisition", "residential", "properties", "realty", "energy", "resources", "technology", "technologies",
           "systems", "solutions", "services", "industries", "therapeutics", "pharmaceuticals", "biosciences",
           "communications", "health", "healthcare", "medical", "enterprises", "brands", "international", "us", "usa"}


def name_tokens(s):
    s = str(s or "").lower().replace("&", " and ")
    s = re.sub(r"\d+(?:[.,]\d+)?\s*%.*$", " ", s)        # "9.375 % Bonds 2025-…" -> the issuer
    s = re.sub(r"\(.*?\)", " ", s)                        # "(AXICY, AXIAY)"
    s = re.sub(r"/[a-z]{2,4}/?\s*$", " ", s)              # "INC/TX", "/FI"
    s = re.sub(r"\b([a-z])\.(?=[a-z]\.)", r"\1", s)       # "s.a." -> "sa."
    s = s.replace(".", "")
    toks = re.findall(r"[a-z0-9]+", s)
    return [t for t in toks if t not in STOP and (len(t) > 1 or t.isdigit())]


def _tok_eq(a, b):
    return a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)))


def names_match(a, b):
    """Loose company-name match: same roman numerals / small numbers, and at least half the shorter name's
    tokens shared (prefixes count — universe names are cut at 31 characters)."""
    ta, tb = name_tokens(a), name_tokens(b)
    if not ta or not tb:
        return False
    if {t for t in ta if ROMAN.match(t)} != {t for t in tb if ROMAN.match(t)}:
        return False
    ja, jb = "".join(ta), "".join(tb)
    if ja == jb or (min(len(ja), len(jb)) >= 6 and (ja.startswith(jb) or jb.startswith(ja))):
        return True
    wa = [t for t in ta if not ROMAN.match(t)]
    wb = [t for t in tb if not ROMAN.match(t)]
    if not wa or not wb:
        return False
    hits = [t for t in wa if any(_tok_eq(t, u) for u in wb)]
    return any(t not in GENERIC for t in hits) and len(hits) / min(len(wa), len(wb)) >= 0.5


# ------------------------------------------------------------------ targets
def load_universe(path=UNIVERSE):
    with open(path, newline="") as f:
        return {r["symbol"]: r for r in csv.DictReader(f)}


def load_shards(fin_dir=FIN_DIR):
    out = {}
    for p in sorted(Path(fin_dir).glob("[0-9a-f][0-9a-f].json")):
        try:
            d = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        out.update(d if isinstance(d, dict) else {})
    return out


def load_none(fin_dir=FIN_DIR):
    """{sym: stub} from web/data/fin/_none.json — fetch_financials' list of names with no TradingView statements."""
    try:
        d = json.loads((Path(fin_dir) / "_none.json").read_text())
    except (OSError, ValueError):
        return {}
    rows = d.get("rows") if isinstance(d, dict) else None
    return rows if isinstance(rows, dict) else {}


def replaceable(entry):
    """A shard entry SEC may fill: absent, an earlier SEC row (or a legacy {"none": …} stub). TradingView always
    wins — fresh records, carried-forward ones ("kept") and ones joined through another listing ("via")."""
    if entry is None:
        return True
    if not isinstance(entry, dict) or "kept" in entry or "via" in entry:
        return False
    return entry.get("src") == "sec" or "none" in entry


def is_us_equity(sym, row):
    if str(row.get("region")) != "US" or "." in sym:
        return False
    return str(row.get("sector") or "").upper() != "ETF"


def default_targets(universe, shards, none_rows=None):
    """US equities absent from the shards, listed in _none.json, or carrying an earlier SEC row."""
    return sorted(s for s, r in universe.items() if is_us_equity(s, r) and replaceable(shards.get(s)))


# ------------------------------------------------------------------ CIK resolution
class Resolver:
    def __init__(self, edgar, universe, log=print):
        self.edgar, self.universe, self.log = edgar, universe, log
        self.tickers = self._tickers()
        self.archive = self._archive()
        self._gm = None
        self.subs_cache = {}

    def _tickers(self):
        try:
            bel.load_cik_map(self.edgar)                     # refreshes the cached company_tickers.json (7 days)
            raw = json.loads(self.edgar.cached("company_tickers.json") or b"{}")
        except Exception as e:                               # noqa: BLE001
            self.log(f"  company_tickers.json unavailable: {type(e).__name__}: {e}")
            return {}
        return {bel.norm_us(v.get("ticker")): (int(v["cik_str"]), v.get("title")) for v in raw.values() if v.get("ticker")}

    def _archive(self):
        try:
            return {k: int(v) for k, v in json.loads(ARCHIVE_CIK.read_text()).items() if str(v).isdigit()}
        except (OSError, ValueError):
            return {}

    def gm_ciks(self, syms):
        """{sym: {cik}} from growth-model's facts parquet — two columns, filtered by symbol."""
        if self._gm is None:
            self._gm = {}
            try:
                import pyarrow.dataset as ds
                tb = ds.dataset(str(GM_FACTS)).to_table(columns=["symbol", "cik"],
                                                         filter=ds.field("symbol").isin(sorted(syms)))
                for s, c in zip(tb.column("symbol").to_pylist(), tb.column("cik").to_pylist()):
                    if c is not None:
                        self._gm.setdefault(s, set()).add(int(c))
            except Exception as e:                           # noqa: BLE001
                self.log(f"  growth-model facts parquet unavailable: {type(e).__name__}: {e}")
        return self._gm

    def submissions(self, cik):
        if cik not in self.subs_cache:
            self.subs_cache[cik] = self.edgar.get_json(SUBS_URL.format(cik), bel.sub_rel(f"CIK{cik:010d}.json"),
                                                       MAX_AGE_S) or {}
        return self.subs_cache[cik]

    def expected_name(self, sym):
        row = self.universe.get(sym) or {}
        name = str(row.get("name") or "").strip()
        if (not name or name.upper() == sym.upper()) and sym in HAND:
            name = HAND[sym][1]
        return name

    def candidates(self, sym, gm):
        out = []
        if sym in self.tickers:
            out.append((self.tickers[sym][0], "sec_tickers"))
        if sym in self.archive:
            out.append((self.archive[sym], "archive"))
        for c in sorted(gm.get(sym, ())):
            out.append((c, "growth_model"))
        if sym in HAND and HAND[sym][0]:
            out.append((HAND[sym][0], "hand"))
        seen, uniq = set(), []
        for c, how in out:
            if c not in seen:
                seen.add(c)
                uniq.append((c, how))
        return uniq

    def resolve(self, sym, gm):
        """(cik, sec_name, how, notes) — cik None when nothing matched; notes list the rejected candidates."""
        want = self.expected_name(sym)
        notes = []
        if sym in NO_SEC:
            return None, None, None, [NO_SEC[sym]]
        if not want or want.upper() == sym.upper():
            return None, None, None, ["universe has no company name to verify against"]
        for cik, how in self.candidates(sym, gm):
            title = self.tickers.get(sym, (None, None))[1] if how == "sec_tickers" else None
            if title and names_match(want, title):
                return cik, title, how, notes
            sub = self.submissions(cik)
            names = [sub.get("name")] + [f.get("name") for f in (sub.get("formerNames") or [])]
            names = [n for n in names if n]
            hit = next((n for n in names if names_match(want, n)), None)
            if hit:
                return cik, sub.get("name") or hit, how + ("" if hit == sub.get("name") else "+former"), notes
            notes.append(f"CIK {cik} ({how}) is '{sub.get('name') or title or '?'}', not '{want}'")
        return None, None, None, notes or ["no CIK in any source"]


# ------------------------------------------------------------------ facts -> series
class Facts:
    """One company's companyfacts, de-duplicated: per (start, end) the latest periodic filing wins."""

    def __init__(self, cf, tax):
        self.cf, self.tax = cf, tax
        self.node = (cf.get("facts") or {}).get(tax) or {}
        self.cur = self._currency()
        self.foreign = self.last_filing()[1] in ("20-F", "40-F", "20-F/A", "40-F/A")

    def _currency(self):
        counts = defaultdict(int)
        for tag in ("Revenues", "Revenue", "NetIncomeLoss", "ProfitLoss", "Assets",
                    "RevenueFromContractWithCustomerExcludingAssessedTax"):
            for u, xs in ((self.node.get(tag) or {}).get("units") or {}).items():
                if re.fullmatch(r"[A-Z]{3}", u):
                    counts[u] += len(xs)
        return max(counts, key=counts.get) if counts else "USD"

    def unit_for(self, kind):
        if kind in ("ps", "ps3"):
            return f"{self.cur}/shares"
        if kind == "avg":
            return "shares"
        return self.cur

    def raw(self, tag, kind):
        xs = ((self.node.get(tag) or {}).get("units") or {}).get(self.unit_for(kind)) or []
        return [x for x in xs if form_rank(x.get("form")) > 0 and x.get("val") is not None]

    def versions(self, tag, kind):
        """{(start, end): [(filed, value), …] oldest first} — every filing of the period at its best form rank,
        per-share and share figures restated to today's share units."""
        out = defaultdict(list)
        for x in self.raw(tag, kind):
            s, e = _date(x.get("start")), _date(x.get("end"))
            if not (s and e) or e < s:
                continue
            v, filed = float(x["val"]), x.get("filed") or ""
            if kind in ("ps", "ps3", "avg") and self.splits:   # a value filed before a split is in old share units
                f = self.split_factor(filed)
                v = v * f if kind == "avg" else v / f
            out[(s, e)].append((form_rank(x.get("form")), filed, v))
        res = {}
        for k, xs in out.items():
            top = max(r for r, _, _ in xs)
            res[k] = sorted((f, v) for r, f, v in xs if r == top)
        return res

    def durations(self, tag, kind):
        """{(start, end): value} — the latest filing (the restated figure) per period."""
        return {k: vs[-1][1] for k, vs in self.versions(tag, kind).items()}

    @property
    def splits(self):
        if not hasattr(self, "_splits"):
            self._splits = split_events(self)
        return self._splits

    def split_factor(self, filed):
        f = 1.0
        for when, r in self.splits:
            if when > filed:
                f *= r
        return f

    def instants(self, tag, kind="inst"):
        best = {}
        for x in self.raw(tag, kind):
            if x.get("start"):
                continue
            e = _date(x.get("end"))
            if not e:
                continue
            k = nkey(e)
            rk = (e, form_rank(x.get("form")), x.get("filed") or "")
            if k not in best or rk > best[k][0]:
                best[k] = (rk, float(x["val"]))
        return {k: v for k, (_, v) in best.items()}

    def last_filing(self):
        """(filed, form) of the newest periodic filing seen in any fact."""
        best = ("", None)
        for tag in self.node.values():
            for xs in (tag.get("units") or {}).values():
                for x in xs:
                    if form_rank(x.get("form")) == 2 and (x.get("filed") or "") > best[0]:
                        best = (x["filed"], x["form"])
        return best


SPLIT_STEPS = [1.5] + list(range(2, 101))
SPLIT_RATIOS = SPLIT_STEPS + [1.0 / r for r in SPLIT_STEPS]


def snap_split(r, tol=0.04):
    if not r or r <= 0:
        return None
    best = min(SPLIT_RATIOS, key=lambda s: abs(r / s - 1))
    return best if abs(r / best - 1) <= tol else None


def split_events(F):
    """[(first filing date in new units, ratio)] from restated comparatives: a split rescales every earlier
    per-share and share-count figure by the same ratio in the next filing (deep-value-lab's rule). Two or more
    restated facts in one filing make an event; the same ratio echoing within 400 days is the same split."""
    votes, share_votes = defaultdict(set), defaultdict(int)
    groups = ((t, "ps", False) for t in ("EarningsPerShareDiluted", "EarningsPerShareBasic", "BasicEarningsLossPerShare",
                                         "DilutedEarningsLossPerShare")), \
        ((t, "avg", True) for t in ("WeightedAverageNumberOfDilutedSharesOutstanding",
                                    "WeightedAverageNumberOfSharesOutstandingBasic"))
    for grp in groups:
        for tag, kind, inverse in grp:
            per = defaultdict(list)
            for x in F.raw(tag, kind):
                per[(x.get("start"), x.get("end"))].append((x.get("filed") or "", float(x["val"])))
            for period, pts in per.items():
                pts.sort()
                for (f0, a), (f1, b) in zip(pts, pts[1:]):
                    if f1 <= f0 or a == 0 or b == 0 or (a > 0) != (b > 0):
                        continue
                    if not inverse and min(abs(a), abs(b)) < 0.10:   # 2-decimal EPS is too coarse for a ratio
                        continue
                    r = snap_split(b / a if inverse else a / b)
                    if r and r != 1:
                        votes[(f1, r)].add((tag, period))
                        share_votes[(f1, r)] += inverse
    # share counts must move too: an EPS-only restatement (an accounting change) is not a split
    events = sorted((f, r) for (f, r), v in votes.items() if len(v) >= 2 and share_votes[(f, r)])
    out = []
    for f, r in events:
        if out and out[-1][1] == r and (_date(f) - _date(out[-1][0])).days <= 400:
            continue
        out.append((f, r))
    return out


def _closest_pair(cur, prev):
    """The two YTD figures filed closest together (the same vintage), the newer pair on ties — a restated full
    year minus an unrestated nine months is a number nobody reported (CLW, KN after disposals)."""
    best = None
    for fc, vc in cur:
        for fp, vp in prev:
            gap = abs(((_date(fc) or dt.date.min) - (_date(fp) or dt.date.min)).days)
            key = (gap, -(_date(fc) or dt.date.min).toordinal())
            if best is None or key < best[0]:
                best = (key, vc - vp)
    return best[1]


def flow_series(dur, kind, vers=None):
    """({nominal month: quarter value}, {nominal month: fiscal-year value}) for one tag; `vers` (period ->
    [(filed, value)]) lets YTD differences pair figures of the same vintage."""
    direct, ann, chains = {}, {}, defaultdict(list)
    for (s, e), v in dur.items():
        days = (e - s).days
        if 80 <= days <= 100:
            direct[nkey(e)] = v
        elif 340 <= days <= 380:
            ann[nkey(e)] = v
        chains[s].append((e, v))
    if kind in ("avg", "ps3"):                          # weighted shares, as-reported quarterly EPS: no differencing
        return direct, ann
    q = {}
    for s, pts in chains.items():                       # YTD chains from one fiscal-year start
        pts.sort()
        prev_e, prev_v = s - dt.timedelta(days=1), 0.0
        for e, v in pts:
            gap = (e - prev_e).days
            if 80 <= gap <= 100:
                if vers and prev_e >= s and (s, prev_e) in vers and (s, e) in vers:
                    q.setdefault(nkey(e), _closest_pair(vers[(s, e)], vers[(s, prev_e)]))
                else:
                    q.setdefault(nkey(e), v - prev_v)
            prev_e, prev_v = e, v
    q.update(direct)                                    # as-reported quarters beat differences
    for (s, e), v in dur.items():                       # Q4 = FY − (Q1+Q2+Q3) when no 9M YTD was tagged
        if 340 <= (e - s).days <= 380:
            k = nkey(e)
            prior = [kshift(k, 3), kshift(k, 6), kshift(k, 9)]
            if k not in q and all(p in q for p in prior):
                q[k] = v - sum(q[p] for p in prior)
    return q, ann


def combine(parts):
    """Merge per-tag maps: the tag reaching the newest period leads (ties: list order), the rest fill holes."""
    parts = [p for p in parts if any(p)]
    if not parts:
        return tuple({} for _ in range(2))
    latest = [max(k for m in p for k in m) for p in parts]
    lead = max(range(len(parts)), key=lambda i: (latest[i], -i))
    order = [parts[lead]] + [p for i, p in enumerate(parts) if i != lead]
    out = tuple({} for _ in range(len(parts[0])))
    for p in order:
        for o, m in zip(out, p):
            for k, v in m.items():
                o.setdefault(k, v)
    return out


def concept(F, kind, tags):
    if kind == "inst":
        return combine([(F.instants(t),) for t in tags])[0] if tags else {}
    out = []
    for t in tags:
        vers = F.versions(t, kind)
        out.append(flow_series({k: vs[-1][1] for k, vs in vers.items()}, kind, vers))
    return combine(out)


def first_inst(F, tags):
    return combine([(F.instants(t),) for t in tags])[0]


def _sum(*vals):
    vals = [v for v in vals if v is not None]
    return sum(vals) if vals else None


def lease(g, name):
    """(total, current part) of a lease liability from its total / current / noncurrent tags."""
    tot = g[name] if g[name] is not None else _sum(g[name + "_cur"], g[name + "_nc"])
    cur = g[name + "_cur"]
    if cur is None and tot is not None and g[name + "_nc"] is not None:
        cur = tot - g[name + "_nc"]
    return tot, cur


def debt_parts(F, keys):
    """{k: (total debt, short-term part)} — borrowings + leases, as TradingView totals them. The balance-sheet lines
    (current + noncurrent) beat a single total tag (filers also use LongTermDebt for one instrument), and an amount
    tagged twice under two names (LITE, WABC) counts once."""
    I = {name: first_inst(F, tags) for name, tags in DEBT_TAGS.items()}
    liab = first_inst(F, ["Liabilities"])
    out = {}

    def fam(g, name):
        return g[name] if g.get(name) is not None else _sum(g.get(name + "_cur"), g.get(name + "_nc"))

    for k in keys:
        g = {name: m.get(k) for name, m in I.items()}
        incl_fl = incl_stb = False
        cur = g["ltd_cur"]
        if cur is None and g["ltd_cur_fl"] is not None:
            cur, incl_fl = g["ltd_cur_fl"], True
        if cur is None and g["debt_cur"] is not None:      # DebtCurrent already holds short-term borrowings
            cur, incl_stb = g["debt_cur"], True
        nc = g["ltd_nc"]
        if nc is None and g["ltd_nc_fl"] is not None:
            nc, incl_fl = g["ltd_nc_fl"], True
        if cur is not None and nc is not None:
            total = cur + nc
        elif g["ltd_tot"] is not None:
            total = g["ltd_tot"]
        elif g["ltd_tot_fl"] is not None:
            total, incl_fl = g["ltd_tot_fl"], True
        elif g["debt_all"] is not None:                    # filers use it for long-term debt incl. current (WMT)
            total = g["debt_all"]
        elif cur is not None or nc is not None:
            total = (cur or 0) + (nc or 0)
        else:                                              # small filers: notes, loans, convertibles, revolvers
            total = _sum(*(fam(g, f) for f in ("conv", "notes", "loans", "secured")), g["loc"], g["other_nc"])
            if total is None:
                total = g["dica"]
            cur = _sum(g["conv_cur"], g["notes_cur"], g["loans_cur"], g["secured_cur"])
        parts = [total] if total is not None else []
        seen = [v for v in (total, cur, nc) if v is not None]

        def add(v):                                        # same number under a second tag: once only
            if v is None or any(abs(v - p) <= 0.005 * max(abs(p), 1.0) for p in seen):
                return None
            parts.append(v)
            seen.append(v)
            return v

        stb = None if incl_stb else add(g["stb"])
        repo = add(g["repo"] if g["repo"] is not None else _sum(g["ffp"], g["ssr"]))
        add(g["other_bor"])
        add(g["fhlb"])
        add(g["vie"])
        ol, ol_cur = lease(g, "ol")
        fl, fl_cur = lease(g, "fl") if not incl_fl else (None, None)
        debt = _sum(*parts, ol, fl)
        std = _sum(cur, stb, repo, ol_cur, fl_cur)
        cap = liab.get(k)
        if debt is not None and cap and debt > cap * 1.001:   # repos already inside the total (mortgage REITs)
            debt, std = _sum(total, ol, fl), _sum(cur, ol_cur, fl_cur)
            if debt is not None and debt > cap * 1.001:
                debt = None
        if debt is None:
            continue
        out[k] = (debt, std)
    return out


def ifrs_debt(F, keys):
    I = {name: first_inst(F, tags) for name, tags in IFRS_DEBT.items()}
    out = {}
    for k in keys:
        g = {name: m.get(k) for name, m in I.items()}
        bor = g["bor"] if g["bor"] is not None else _sum(g["bor_cur"], g["bor_nc"])
        debt = _sum(bor, g["lease_cur"], g["lease_nc"])
        if debt is not None:
            out[k] = (debt, _sum(g["bor_cur"], g["lease_cur"]))
    return out


def is_bank(F, row):
    ind = f"{row.get('industry', '')} {row.get('sector', '')}".lower()
    has = lambda t: bool(F.node.get(t))                 # noqa: E731
    return (has("Deposits") or "bank" in ind) and has("NoninterestIncome") and \
        any(has(t) for t in GAAP["int_inc"][1])


# ------------------------------------------------------------------ the record
def build_record(sym, cf, row, usd_rate=None):
    """(record, None) or (None, reason) from one companyfacts payload, in fetch_financials' schema."""
    facts = cf.get("facts") or {}
    # the taxonomy with the newest statements (a filer that moved from US GAAP to IFRS keeps old us-gaap facts)
    newest = {tax: latest_end(facts.get(tax) or {}, tags) for tax, tags in
              (("us-gaap", ("NetIncomeLoss", "Assets", "Revenues", "ProfitLoss",
                            "RevenueFromContractWithCustomerExcludingAssessedTax")),
               ("ifrs-full", ("ProfitLoss", "Revenue", "Assets")))}
    if not any(newest.values()):
        return None, "no usable facts (no us-gaap or ifrs-full statements)"
    if newest["us-gaap"] >= newest["ifrs-full"]:
        F, cmap = Facts(cf, "us-gaap"), GAAP
    else:
        F, cmap = Facts(cf, "ifrs-full"), IFRS
    ifrs = F.tax == "ifrs-full"

    C = {k: concept(F, kind, tags) for k, (kind, tags) in cmap.items()}
    Q = {k: v[0] for k, v in C.items() if cmap[k][0] != "inst"}
    Y = {k: v[1] for k, v in C.items() if cmap[k][0] != "inst"}
    B = {k: v for k, v in C.items() if cmap[k][0] == "inst"}
    if ifrs:                                            # 20-F filers: annual figures only
        Q = {k: {} for k in Q}

    bank = not ifrs and is_bank(F, row)
    if bank:                                            # TradingView's bank revenue: interest + non-interest income
        for P in (Q, Y):
            ks = set(P["int_inc"]) & set(P["nonint"])
            P["rev"] = {k: P["int_inc"][k] + P["nonint"][k] for k in ks} or P["rev"]
    for key, (kind, _) in cmap.items():                 # Q4 across tags: FY under one tag, quarters under another
        if kind in ("flow", "ps") and Q.get(key):
            for k, v in Y.get(key, {}).items():
                prior = [kshift(k, 3), kshift(k, 6), kshift(k, 9)]
                if k not in Q[key] and all(p in Q[key] for p in prior):
                    Q[key][k] = v - sum(Q[key][p] for p in prior)
    # a quarter without its own EPS fact (Q4 above all): NI to common / that quarter's diluted shares, the quarter's
    # shares being 4 x the year's weighted average less the other three quarters (TradingView divides, too)
    for k in [k for k in Q.get("eps", {}) if k not in Q.get("eps3", {})]:
        ni, ysh, qsh = Q.get("ni_c", {}).get(k), Y.get("shd", {}).get(k), Q.get("shd", {})
        sh = qsh.get(k)
        if sh is None and ysh:
            prior = [qsh.get(kshift(k, 3 * i)) for i in (1, 2, 3)]
            sh = 4 * ysh - sum(prior) if all(prior) else ysh
            if not 0.5 * ysh <= sh <= 1.5 * ysh:
                sh = ysh
        if ni is not None and sh:
            Q["eps"][k] = ni / sh
    if ifrs or F.foreign:                               # per ordinary share, not per ADR: TradingView's is per ADR
        for P in (Q, Y):
            for key in ("eps", "epsb", "dps"):
                P[key] = {}
    last_cf = max(list(Q.get("ocf", {})) + list(Y.get("ocf", {})), default=None)
    capex_recent = bool(last_cf) and any(k >= kshift(last_cf, 60) for k in list(Q["capex"]) + list(Y["capex"]))
    for P in (Q, Y):                                    # derived lines, period by period
        if not P.get("gp") and P.get("cogs"):
            P["gp"] = {k: P["rev"][k] - P["cogs"][k] for k in set(P["rev"]) & set(P["cogs"])}
        da = dict(P.get("da", {}))
        for k, v in P.get("dep", {}).items():           # no D&A line: depreciation + intangibles amortisation (MSFT)
            da.setdefault(k, v + (P.get("amort", {}).get(k) or 0))
        P["ebitda"] = {k: P["oi"][k] + da[k] for k in set(P["oi"]) & set(da)}
        sw = P.get("capsw", {})                         # capitalised software is capex too
        P["capex"] = {k: abs(v) + abs(sw.get(k) or 0) for k, v in P["capex"].items()}
        if capex_recent:
            P["fcf"] = {k: P["ocf"][k] - P["capex"][k] for k in set(P["ocf"]) & set(P["capex"])}
        else:                                           # no capex line in five years (JPM): fcf = operating cash flow
            P["fcf"] = dict(P["ocf"])
        P["bb"] = {k: (P.get("issue", {}).get(k) or 0) - (P.get("buyback", {}).get(k) or 0)
                   for k in set(P.get("issue", {})) | set(P.get("buyback", {}))}
        P["rd"] = {k: -abs(v) or 0.0 for k, v in P.get("rd", {}).items()}
        P["div"] = {k: -abs(v) or 0.0 for k, v in P.get("div", {}).items()}
        if bank:                                        # TradingView carries no gross profit or EBITDA for banks
            P["gp"], P["ebitda"] = {}, {}

    inst_keys = set().union(*[set(m) for m in B.values()]) if B else set()
    dp = ifrs_debt(F, inst_keys) if ifrs else debt_parts(F, inst_keys)
    B["debt"] = {k: v[0] for k, v in dp.items()}
    B["std"] = {k: v[1] for k, v in dp.items() if v[1] is not None}
    B["ltd"] = {k: B["debt"][k] - B["std"].get(k, 0) for k in B["debt"]}
    if not ifrs:
        cash = dict(B.get("cashsti", {}))
        for k, v in B.get("cashe", {}).items():
            cash.setdefault(k, v + (B.get("sti", {}).get(k) or 0))
        B["cash"] = cash
        if not B.get("tl") and B.get("tle"):
            B["tl"] = {k: B["tle"][k] - B["eq"][k] for k in set(B["tle"]) & set(B.get("eq", {}))}
    else:
        B["cash"] = dict(B.get("cashe", {}))

    has_hist = any(Q.get(k) or Y.get(k) for k in ("rev", "ni"))
    if not has_hist:
        return None, "no usable facts (no revenue or net income history)"

    # fiscal calendar: the latest fiscal-year end, else the grid implied by the latest quarters
    ykeys = sorted(set(Y.get("rev", {})) | set(Y.get("ni", {})), reverse=True)
    qkeys = sorted(set(Q.get("rev", {})) | set(Q.get("ni", {})), reverse=True)
    qe_k = qkeys[0] if qkeys else None
    fye_k = ykeys[0] if ykeys else None
    if fye_k is None and qe_k:                          # no 10-K yet: the last fiscal-year end before the quarter
        fp_fym = fiscal_month_from_fp(F)
        if fp_fym:
            fye_k = qe_k
            while fye_k[1] != fp_fym:
                fye_k = kshift(fye_k, 1)
    fy = tv_fy_label(fye_k) if fye_k else None

    # arrays on the quarter / year grids
    qgrid = [kshift(qe_k, 3 * i) for i in range(NQ)] if qe_k else []
    ygrid = [kshift(fye_k, 12 * i) for i in range(NY)] if fye_k else []

    def series(src, grid, key):
        vals = [src.get(k) for k in grid]
        return ffin.arr(vals, len(grid), key) if any(v is not None for v in vals) else None

    q, y, t = {}, {}, {}
    for key in ("rev", "gp", "ebitda", "ni", "eps", "fcf", "capex"):
        q[key] = series(Q.get(key, {}), qgrid, key)
        y[key] = series(Y.get(key, {}), ygrid, key)
    for key in ("ta", "debt"):
        q[key] = series(B.get(key, {}), qgrid, key)
        y[key] = series(B.get(key, {}), ygrid, key)
    y["dps"] = series(Y.get("dps", {}), ygrid, "dps")
    y["epsb"] = series(Y.get("epsb", {}), ygrid, "epsb")
    for key in ("rev", "gp", "ebitda", "ni", "eps", "fcf", "capex"):
        pts = [ttm(Q.get(key, {}), kshift(qe_k, 3 * i)) for i in range(NT)] if qe_k else []
        t[key] = ffin.arr(pts, NT, key) if any(v is not None for v in pts) else None
    q = {k: v for k, v in q.items() if v}
    y = {k: v for k, v in y.items() if v}
    t = {k: v for k, v in t.items() if v}
    if not (q or y):
        return None, "no usable facts (nothing on the fiscal grid)"
    if not any(k in q or k in y for k in ("rev", "ni")):
        return None, "no usable facts (no revenue or net income history)"

    ql, qf = ffin.q_labels(epoch(kend(qe_k)), epoch(kend(fye_k)) if fye_k else None, fy) if q and qe_k else ([], [])
    yl = [fy - i for i in range(max((len(v) for v in y.values()), default=0))] if fy is not None else []
    s = scalars(Q, Y, B, qe_k if q else None, fye_k)
    for blk, hist in (("fq", q), ("fy", y), ("ttm", t)):  # the arrays' first element already carries these
        for k in list(s[blk]):
            if k in hist and hist[k] and hist[k][0] is not None:
                del s[blk][k]
    filed, form = F.last_filing()
    cur = F.cur
    rate = 1.0 if cur == "USD" else (usd_rate(sym, cur, "USD") if usd_rate else None)
    sector = str(row.get("sector") or "") or None
    rec = {
        "cur": cur, "lc": "USD", "usd": rate, "sector": "Finance" if sector == "Financials" else sector,
        "fy": fy, "fye": kend(fye_k).isoformat() if fye_k else None, "fym": fye_k[1] if fye_k else None,
        "qe": kend(qe_k).isoformat() if (qe_k and q) else None,
        "fpc": bel.tv_label(qf[0]) if qf and qf[0] else None, "rel": filed or None,
        "sh": ffin.num(latest_val(F.cf, "dei", "EntityCommonStockSharesOutstanding", "shares")),
        "ql": ql, "qf": qf, "yl": yl, "q": q, "y": y, "t": t, "s": s, "src": "sec", "form": form,
    }
    return {k: v for k, v in rec.items() if v not in (None, {}, [])}, None


def ttm(m, k):
    ks = [k, kshift(k, 3), kshift(k, 6), kshift(k, 9)]
    return sum(m[x] for x in ks) if all(m.get(x) is not None for x in ks) else None


def latest_val(cf, tax, tag, unit):
    xs = (((cf.get("facts") or {}).get(tax) or {}).get(tag) or {}).get("units", {}).get(unit) or []
    xs = [x for x in xs if x.get("end") and x.get("val") is not None]
    return max(xs, key=lambda x: (x["end"], x.get("filed") or ""))["val"] if xs else None


def latest_end(node, tags):
    ends = [x.get("end") or "" for t in tags for xs in ((node.get(t) or {}).get("units") or {}).values() for x in xs
            if form_rank(x.get("form")) > 0]
    return max(ends, default="")


def fiscal_month_from_fp(F):
    """FYE month from the newest 10-Q's fiscal period (fp Q1/Q2/Q3) and its period end (the latest end among its
    facts — comparatives end earlier), for filers with no 10-K yet."""
    filings = {}
    for tag in ("NetIncomeLoss", "Assets", "ProfitLoss", "LiabilitiesAndStockholdersEquity"):
        for xs in ((F.node.get(tag) or {}).get("units") or {}).values():
            for x in xs:
                if x.get("fp") in ("Q1", "Q2", "Q3") and str(x.get("form", "")).startswith("10-Q") and x.get("end"):
                    f = filings.setdefault(x.get("accn"), [x.get("filed") or "", x["fp"], x["end"]])
                    f[2] = max(f[2], x["end"])
    if not filings:
        return None
    filed, fp, end = max(filings.values())
    return kshift(nkey(_date(end)), 3 * int(fp[1]))[1]


def scalars(Q, Y, B, qe_k, fye_k):
    """s {fq, fy, ttm} — the latest-period lines fetch_financials keeps, TradingView's definitions."""
    num = ffin.scal
    fq, fy, tt = {}, {}, {}

    def ratio(a, b, mult=1.0):
        return a / b * mult if a is not None and b not in (None, 0) else None

    def avg(m, k):
        a, b = m.get(k), m.get(kshift(k, 12))
        return (a + b) / 2 if a is not None and b is not None else a

    EQ = dict(B.get("eq", {}))                          # roe and debt/equity use the parent's equity
    EQ.update(B.get("eqp", {}))
    if qe_k:
        g = lambda name: Q.get(name, {}).get(qe_k)          # noqa: E731
        b = lambda name: B.get(name, {}).get(qe_k)          # noqa: E731
        ttm_ni, ttm_ebitda = ttm(Q.get("ni", {}), qe_k), ttm(Q.get("ebitda", {}), qe_k)
        nd = b("debt") - b("cash") if b("debt") is not None and b("cash") is not None else None
        fq = {"rev": g("rev"), "gp": g("gp"), "oi": g("oi"), "ebitda": g("ebitda"), "ni": g("ni"), "eps": g("eps"),
              "epsb": g("epsb"), "rd": g("rd"), "shd": g("shd"), "cash": b("cash"), "cashe": b("cashe"),
              "ca": b("ca"), "ta": b("ta"), "gw": b("gw"), "cl": b("cl"), "std": b("std"), "ltd": b("ltd"),
              "debt": b("debt"), "nd": nd, "tl": b("tl"), "eq": b("eq"), "ocf": g("ocf"), "icf": g("icf"),
              "fincf": g("fincf"), "capex": g("capex"), "fcf": g("fcf"), "div": g("div"), "dps": g("dps"),
              "roe": ratio(ttm_ni, avg(EQ, qe_k), 100), "roa": ratio(ttm_ni, avg(B.get("ta", {}), qe_k), 100),
              "cr": ratio(b("ca"), b("cl")), "de": ratio(b("debt"), EQ.get(qe_k)), "nde": ratio(nd, ttm_ebitda)}
        T = {name: ttm(Q.get(name, {}), qe_k) for name in ("rev", "gp", "oi", "ebitda", "ni", "eps", "ocf", "capex",
                                                             "fcf", "bb", "dps", "icf", "fincf", "div", "pretax", "rd")}
        tt = {"rev": T["rev"], "gp": T["gp"], "oi": T["oi"], "ebit": T["oi"], "ebitda": T["ebitda"], "ni": T["ni"],
              "eps": T["eps"], "ocf": T["ocf"], "capex": T["capex"], "fcf": T["fcf"], "bb": T["bb"], "dps": T["dps"],
              "gm": ratio(T["gp"], T["rev"], 100), "icf": T["icf"], "fincf": T["fincf"], "div": T["div"],
              "ptm": ratio(T["pretax"], T["rev"], 100), "rd": T["rd"]}
    if fye_k:
        g = lambda name: Y.get(name, {}).get(fye_k)         # noqa: E731
        b = lambda name: B.get(name, {}).get(fye_k)         # noqa: E731
        nd = b("debt") - b("cash") if b("debt") is not None and b("cash") is not None else None
        fy = {"rev": g("rev"), "gp": g("gp"), "oi": g("oi"), "ebitda": g("ebitda"), "ni": g("ni"), "eps": g("eps"),
              "epsb": g("epsb"), "rd": g("rd"), "cash": b("cash"), "ca": b("ca"), "ta": b("ta"), "cl": b("cl"),
              "std": b("std"), "ltd": b("ltd"), "debt": b("debt"), "nd": nd, "tl": b("tl"), "eq": b("eq"),
              "ocf": g("ocf"), "icf": g("icf"), "fincf": g("fincf"), "capex": g("capex"), "fcf": g("fcf"),
              "div": g("div"), "dps": g("dps"), "gm": ratio(g("gp"), g("rev"), 100),
              "roe": ratio(g("ni"), avg(EQ, fye_k), 100), "cr": ratio(b("ca"), b("cl")),
              "de": ratio(b("debt"), EQ.get(fye_k)), "nde": ratio(nd, g("ebitda"))}
    out = {}
    for blk, kv in (("fq", fq), ("fy", fy), ("ttm", tt)):
        out[blk] = {k: num(v, k) for k, v in kv.items() if num(v, k) is not None}
    return out


# ------------------------------------------------------------------ fetch + build
def company_facts(edgar, cik):
    return edgar.get_json(FACTS_URL.format(cik), f"companyfacts/CIK{cik:010d}.json", MAX_AGE_S)


def build(symbols, universe, edgar, log=print, usd_rate=ffin.usd_rate):
    res = Resolver(edgar, universe, log)
    gm = res.gm_ciks([s for s in symbols if s not in res.tickers or s in HAND] or symbols)
    rows, skipped, ciks, notes = {}, {}, {}, {}
    for sym in symbols:
        row = universe.get(sym) or {}
        cik, sec_name, how, rejected = res.resolve(sym, gm)
        if not cik:
            skipped[sym] = "CIK unresolved: " + "; ".join(rejected)
            log(f"  {sym:6} SKIP  {skipped[sym]}")
            continue
        cf = company_facts(edgar, cik)
        if not cf:
            skipped[sym] = f"no companyfacts for CIK {cik}"
            log(f"  {sym:6} SKIP  {skipped[sym]}")
            continue
        ent = cf.get("entityName") or ""
        if ent and not names_match(res.expected_name(sym), ent) and not names_match(sec_name or "", ent):
            sub = res.submissions(cik)                  # companyfacts can carry a co-registrant's name (BAC)
            if not names_match(res.expected_name(sym), sub.get("name") or "") and not names_match(sec_name or "", sub.get("name") or ""):
                skipped[sym] = f"name mismatch: companyfacts '{ent}' vs '{res.expected_name(sym)}'"
                log(f"  {sym:6} SKIP  {skipped[sym]}")
                continue
        try:
            rec, why = build_record(sym, cf, row, usd_rate)
        except Exception as e:                           # noqa: BLE001
            rec, why = None, f"build error {type(e).__name__}: {e}"
        if rec is None:
            skipped[sym] = why
            log(f"  {sym:6} SKIP  CIK {cik} {cf.get('entityName')}: {why}")
            continue
        rows[sym], ciks[sym] = rec, cik
        if how.endswith("+former"):                     # same registrant, renamed since (often re-tickered)
            sub = res.submissions(cik)
            notes[sym] = (f"registrant renamed: SEC now '{sub.get('name') or sec_name}'"
                          + (f" ({', '.join(sub.get('tickers') or [])})" if sub.get("tickers") else ""))
        nq = len((rec.get("q") or {}).get("rev") or (rec.get("q") or {}).get("ni") or [])
        ny = len((rec.get("y") or {}).get("rev") or (rec.get("y") or {}).get("ni") or [])
        log(f"  {sym:6} ok    CIK {cik:<8} {how:18} {str(cf.get('entityName'))[:34]:34} q {nq:2} y {ny}  "
            f"qe {rec.get('qe')} rel {rec.get('rel')} {rec.get('form')}")
    return rows, skipped, ciks, notes


# ------------------------------------------------------------------ output
def write_out(path, rows, skipped, ciks, notes=None):
    body = {"as_of": dt.date.today().isoformat(),
            "built": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
            "n": len(rows), "source": "SEC XBRL companyfacts (data.sec.gov)",
            "rows": dict(sorted(rows.items())), "skipped": dict(sorted(skipped.items())),
            "ciks": dict(sorted(ciks.items())), "notes": dict(sorted((notes or {}).items()))}
    bel.atomic_write_json(path, body, separators=(",", ":"), ensure_ascii=False)
    return body


def patch_shards(rows, fin_dir=FIN_DIR, log=print):
    """Write rows into the live shards in place — only over absent / none / src=sec entries; atomic per file,
    and a shard that changed while we worked is left alone (reported)."""
    by_shard = defaultdict(dict)
    for sym, rec in rows.items():
        by_shard[ffin.shard_of(sym)][sym] = rec
    n = 0
    for key, recs in sorted(by_shard.items()):
        p = Path(fin_dir) / f"{key}.json"
        raw = p.read_bytes() if p.exists() else b"{}"
        md5 = hashlib.md5(raw).hexdigest()
        d = json.loads(raw or b"{}")
        put = {s: r for s, r in recs.items() if replaceable(d.get(s))}
        if not put:
            continue
        d.update(put)
        body = json.dumps(dict(sorted(d.items())), separators=(",", ":"), ensure_ascii=False, sort_keys=True)
        now = p.read_bytes() if p.exists() else b"{}"
        if hashlib.md5(now).hexdigest() != md5:
            log(f"  shard {key}: changed underneath us — skipped")
            continue
        bel.atomic_write_bytes(p, body.encode())
        n += len(put)
    return n


# ------------------------------------------------------------------ validation vs TradingView
CMP_FIELDS = ("rev", "ni", "eps", "fcf", "capex", "ta", "debt")


def compare(rows, shards, tol=0.01):
    """{field: [matches, compared]} for q and y arrays aligned on labels, plus label agreement."""
    stats = defaultdict(lambda: [0, 0])
    detail = {}
    for sym, sec in rows.items():
        tv = shards.get(sym)
        if not tv or tv.get("src") == "sec":
            continue
        per = defaultdict(lambda: [0, 0])
        for per_key, lab_key in (("q", "ql"), ("y", "yl")):
            tl, sl = tv.get(lab_key) or [], sec.get(lab_key) or []
            n = min(len(tl), len(sl))
            stats[f"{lab_key} labels"][0] += sum(1 for i in range(n) if tl[i] == sl[i])
            stats[f"{lab_key} labels"][1] += n
            if per_key == "q":
                tf, sf = tv.get("qf") or [], sec.get("qf") or []
                m = min(len(tf), len(sf))
                stats["qf labels"][0] += sum(1 for i in range(m) if tf[i] == sf[i])
                stats["qf labels"][1] += m
            spos = {lab: i for i, lab in enumerate(sl)}
            for f in CMP_FIELDS:
                ta, sa = (tv.get(per_key) or {}).get(f) or [], (sec.get(per_key) or {}).get(f) or []
                for i, lab in enumerate(tl[:len(ta)]):
                    j = spos.get(lab)
                    a = ta[i]
                    b = sa[j] if j is not None and j < len(sa) else None
                    if a is None or b is None:
                        continue
                    ok = abs(a - b) <= tol * max(abs(a), 1e-9) or (abs(a) < 1e-9 and abs(b) < 1e-9) or \
                        (f == "eps" and abs(a - b) <= 0.011)
                    for st in (stats[f"{per_key}.{f}"], per[f"{per_key}.{f}"]):
                        st[0] += ok
                        st[1] += 1
        detail[sym] = dict(per)
    return dict(stats), detail


# ------------------------------------------------------------------ main
def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--only", help="comma-separated symbols (skips the target rule)")
    ap.add_argument("--list", action="store_true", help="print the default targets and exit")
    ap.add_argument("--compare", help="comma-separated live TradingView names to build and score against the shards")
    ap.add_argument("--out", help=f"output JSON (default {OUT.relative_to(ROOT)}; --compare writes nothing unless given)")
    ap.add_argument("--fin-dir", default=str(FIN_DIR), help="shard directory read for targets / written by --patch")
    ap.add_argument("--patch", action="store_true", help="also write rows into the shards (absent / none / src=sec)")
    ap.add_argument("--offline", action="store_true", help="SEC cache only")
    a = ap.parse_args(argv)

    t0 = time.time()
    universe = load_universe()
    shards = load_shards(a.fin_dir)
    none_rows = load_none(a.fin_dir)
    if a.compare:
        symbols = [s.strip() for s in a.compare.split(",") if s.strip()]
    elif a.only:
        symbols = [s.strip() for s in a.only.split(",") if s.strip()]
    else:
        symbols = default_targets(universe, shards, none_rows)
    if a.list:
        for s in symbols:
            e = shards.get(s)
            state = ("sec row" if e is not None else
                     f"none:{none_rows[s].get('none')}" if s in none_rows else "absent")
            print(f"{s:7} {state:9} {universe.get(s, {}).get('name', '')}")
        print(f"{len(symbols)} targets")
        return 0

    edgar = bel.Edgar(offline=a.offline)
    print(f"fin_sec_backfill: {len(symbols)} symbols", flush=True)
    rows, skipped, ciks, notes = build(symbols, universe, edgar)

    if a.compare:
        stats, detail = compare(rows, shards)
        print("\nmatch within 1% (eps: or 1 cent) vs TradingView, aligned on labels")
        for k in sorted(stats):
            ok, n = stats[k]
            print(f"  {k:14} {ok:4}/{n:<4} {100 * ok / n if n else 0:5.1f}%")
        for sym, per in detail.items():
            bad = {k: f"{v[0]}/{v[1]}" for k, v in sorted(per.items()) if v[1] and v[0] < v[1]}
            print(f"  {sym:6} misses: {bad or '-'}")
        if a.out:
            write_out(Path(a.out), rows, skipped, ciks, notes)
    else:
        out = Path(a.out) if a.out else OUT
        write_out(out, rows, skipped, ciks, notes)
        print(f"wrote {out}: {len(rows)} rows, {len(skipped)} skipped")
        if a.patch:
            n = patch_shards(rows, a.fin_dir)
            print(f"patched {n} shard entries in {a.fin_dir}")
    st = edgar.stats
    print(f"done in {time.time() - t0:.0f}s — SEC requests {st.get('requests', 0)}, cache hits {st.get('cache_hits', 0)}, "
          f"{st.get('bytes_gz', 0) // 1024} KB fetched", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
