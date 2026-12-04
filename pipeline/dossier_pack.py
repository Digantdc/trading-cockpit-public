#!/usr/bin/env python3
"""dossier_pack.py — one compact research pack per company for a 360° lane (DOSSIER_SPEC.md §4).

Researchers have no shell, and the lane input JSON is 100–230 KB per lane, so this writes state/dossier/pack/<SYM>.md:
  1. the lane input re-rendered as short lines (auto layer + research on file per lens, sources on file);
  2. exact filing facts from SEC XBRL companyfacts (data.sec.gov, read in memory): P&L, cash flow, balance sheet, debt
     maturities, leases, purchase commitments, RPO, buyback authority — the notes past lanes could not reach;
  3. direct links to the latest 10-K/10-Q/20-F/6-K, results 8-Ks, proxy and material 8-Ks, plus any whole filing already
     saved by sec_filing_text.py under data/sec_text/<SYM>/ (grep those instead of fetching).
Non-US listings without a CIK get parts 1 only. Requests carry a generic client name, no contact details.

    python3 pipeline/build_dossier.py plan --syms A,B,C --lane D10
    python3 pipeline/dossier_pack.py D10
"""
from __future__ import annotations

import datetime as dt
import gzip
import json
import re
import ssl
import sys
import time
import urllib.request
from pathlib import Path

import certifi

ROOT = Path(__file__).resolve().parent.parent
LANE_IN, PACK = ROOT / "state/dossier/in", ROOT / "state/dossier/pack"
TICKERS, SEC_TEXT = ROOT / "data/edgar_cache/company_tickers.json.gz", ROOT / "data/sec_text"
UA = "research-client/1.0"
CTX = ssl.create_default_context(cafile=certifi.where())
CIK_ALIAS = {"000660.KS": 2120882}                       # home lines whose company also files with the SEC (US ADS)
WRAP = 1700                                              # the Read tool cuts lines at 2,000 characters

US = (r"CostOfRevenue|CostOfGoodsAndServicesSold|GrossProfit|ResearchAndDevelopmentExpense|"
      r"SellingGeneralAndAdministrativeExpense|OperatingIncomeLoss|NetIncomeLoss|ProfitLoss|EarningsPerShareDiluted|"
      r"WeightedAverageNumberOfDilutedSharesOutstanding|EffectiveIncomeTaxRateContinuingOperations|InterestExpense|"
      r"InterestExpenseNonoperating|InterestExpenseDebt|OtherNonoperatingIncomeExpense|EquitySecuritiesFvNiGainLoss|"
      r"GainLossOnInvestments|RestructuringCharges|AmortizationOfIntangibleAssets")
GROUPS = [
    ("P&L", rf"^(Revenues|RevenueFromContractWithCustomerExcludingAssessedTax|{US})$"),
    ("Cash flow", r"^(NetCashProvidedByUsedInOperatingActivities|PaymentsToAcquirePropertyPlantAndEquipment|"
     r"PaymentsToAcquireProductiveAssets|Depreciation.*(Net|Amortization|Depletion.*)?|ShareBasedCompensation|"
     r"PaymentsForRepurchaseOfCommonStock|PaymentsOfDividends|PaymentsOfDividendsCommonStock|"
     r"PaymentsToAcquireBusinessesNetOfCashAcquired|ProceedsFromIssuanceOf(LongTermDebt|Debt|CommonStock)|"
     r"ProceedsFromConvertibleNotesPayable|RepaymentsOf(LongTermDebt|Debt)|FinanceLeasePrincipalPayments|"
     r"InterestPaid(Net|Capitalized)?|InterestCostsCapitalized|IncomeTaxesPaidNet|"
     r"IncreaseDecreaseIn(Inventories|AccountsReceivable|ContractWithCustomerLiability))$"),
    ("Balance sheet", r"^(CashAndCashEquivalentsAtCarryingValue|CashCashEquivalentsAndShortTermInvestments|"
     r"ShortTermInvestments|MarketableSecurities(Current|Noncurrent)|LongTermInvestments|"
     r"EquitySecuritiesWithoutReadilyDeterminableFairValueAmount|AccountsReceivableNetCurrent|Inventory(Net|"
     r"RawMaterialsNetOfReserves|WorkInProcessNetOfReserves|FinishedGoodsNetOfReserves)|AccountsPayableCurrent|Goodwill|"
     r"IntangibleAssetsNetExcludingGoodwill|PropertyPlantAndEquipmentNet|ConstructionInProgressGross|Assets|"
     r"StockholdersEquity|ContractWithCustomerLiability(Current|Noncurrent)?|Customer(Advances|Deposits)Current|"
     r"ContractWithCustomerAssetNetCurrent|CapitalExpendituresIncurredButNotYetPaid|StandardProductWarrantyAccrual)$"),
    ("Debt & leases", r"^(LongTermDebt(Noncurrent|Current)?|DebtCurrent|CommercialPaper|ShortTermBorrowings|"
     r"DebtInstrumentCarryingAmount|ConvertibleNotesPayable.*|LongTermDebtMaturitiesRepaymentsOfPrincipal.*|"
     r"LineOfCreditFacility(Maximum|Current|Remaining)BorrowingCapacity|LongTermLineOfCredit|"
     r"(Operating|Finance)LeaseLiability(PaymentsDue)?|(Operating|Finance)LeaseWeightedAverage.*|"
     r"Lessee.*NotYetCommenced.*|LesseeOperatingLeaseLiabilityPaymentsDue|LettersOfCreditOutstandingAmount|"
     r"GuaranteeObligationsMaximumExposure|VariableInterestEntity.*Maximum.*)$"),
    ("Commitments & backlog", r"^(RevenueRemainingPerformanceObligation(Percentage)?|"
     r"UnrecordedUnconditionalPurchaseObligation.*|PurchaseObligation.*|PurchaseCommitment.*|"
     r"LongTermPurchaseCommitmentAmount|ContractualObligation.*|OtherCommitment.*|SupplyCommitment.*|"
     r"StockRepurchaseProgram(RemainingAuthorizedRepurchaseAmount1?|AuthorizedAmount1)|"
     r"LossContingency(AccrualAtCarryingValue|EstimateOfPossibleLoss|RangeOfPossibleLoss.*)|UnrecognizedTaxBenefits)$"),
]
IFRS = r"^(Revenue|GrossProfit|ProfitLoss(FromOperatingActivities)?|CashFlowsFromUsedInOperatingActivities|" \
       r"PurchaseOfPropertyPlantAndEquipment.*|Inventories|CashAndCashEquivalents|Borrowings.*|ContractLiabilities.*|" \
       r"TransactionPriceAllocatedToRemainingPerformanceObligations|ContractualCapitalCommitments|" \
       r"ContractualCommitmentsForAcquisitionOfPropertyPlantAndEquipment)$"


def get(url):
    r = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(r, timeout=60, context=CTX) as f:
        b = f.read()
        if f.headers.get("Content-Encoding") == "gzip":
            b = gzip.decompress(b)
    time.sleep(0.6)
    return json.loads(b)


def cik_map():
    try:
        d = json.loads(gzip.decompress(TICKERS.read_bytes()))
    except OSError:
        return {}
    d = d.get("data", d) if isinstance(d, dict) and "data" in d else d
    rows = d.values() if isinstance(d, dict) else d
    return {str(r["ticker"]).upper(): int(r["cik_str"]) for r in rows if isinstance(r, dict) and r.get("ticker")}


def band(d):
    return ("" if d == 0 else "Q" if 80 <= d <= 100 else "6M" if 170 <= d <= 190 else "9M" if 260 <= d <= 285
            else "FY" if 350 <= d <= 380 else f"{d}d")


def facts(cik):
    f = get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik:010d}.json")["facts"]
    out = []
    for grp, pat in GROUPS + [("IFRS", IFRS)]:
        rx, rows = re.compile(pat), []
        for tax, tags in f.items():
            if tax == "dei" or (grp == "IFRS") != (tax == "ifrs-full"):
                continue
            for tag, k in tags.items():
                if not rx.match(tag):
                    continue
                for unit, xs in k["units"].items():
                    by = {}
                    for x in xs:
                        if x["end"] < "2025-03-01":
                            continue
                        n = (dt.date.fromisoformat(x["end"]) - dt.date.fromisoformat(x["start"])).days if x.get("start") else 0
                        if (x["end"], n) not in by or x["filed"] > by[(x["end"], n)]["filed"]:
                            by[(x["end"], n)] = x
                    if not by or max(by)[0] < "2025-09-01":
                        continue
                    pick, seen = [], {}
                    for (end, n), x in sorted(by.items(), key=lambda kv: (kv[0][0], -kv[0][1]), reverse=True):
                        b = band(n)
                        if seen.get(b, 0) < (3 if b in ("", "Q") else 2):
                            seen[b] = seen.get(b, 0) + 1
                            v = x["val"]
                            t = (f"{v / 1e6:,.0f}" if re.fullmatch(r"[A-Z]{3}", unit) and abs(v) >= 1e6
                                 else f"{v / 1e6:,.1f}M sh" if unit == "shares" else f"{v:g}")
                            pick.append(f"{end}{' ' + b if b else ''} {t}")
                    rows.append(f"{tag}{'' if unit in ('USD', 'shares', 'pure') else f' [{unit}]'}: {' | '.join(pick[:8])}")
        if rows:
            out += [f"\n### {grp} (money in millions; Q / 6M / 9M / FY = the period length ending on that date)"] + sorted(rows)
    return out


def filings(cik):
    sub = get(f"https://data.sec.gov/submissions/CIK{cik:010d}.json")
    rec = sub["filings"]["recent"]
    rows = [dict(zip(("form", "acc", "fd", "doc", "items", "rd"), t)) for t in
            zip(*(rec[k] for k in ("form", "accessionNumber", "filingDate", "primaryDocument", "items", "reportDate")))]
    since = (dt.date.today() - dt.timedelta(days=183)).isoformat()
    want = []
    for form, n in (("10-Q", 1), ("10-K", 1), ("20-F", 1), ("424B4", 1), ("DEF 14A", 1), ("6-K", 8)):
        want += [r for r in rows if r["form"] == form][:n]
    want += [r for r in rows if r["form"].startswith("8-K") and "2.02" in (r["items"] or "")][:2]
    mat = {"1.01", "1.02", "2.01", "2.03", "2.04", "2.05", "2.06", "3.03", "4.01", "4.02", "5.01", "5.02", "7.01", "8.01"}
    want += [r for r in rows if r["form"].startswith("8-K") and r["fd"] >= since and r not in want
             and mat & set((r["items"] or "").split(","))][:12]
    out = ["\n### Filing links, newest first",
           "(in the same folder, FilingSummary.xml lists the statements and notes; R2.htm, R4.htm … hold one each — a "
           "small page per note: commitments, leases, debt, concentration, segments)"]
    for r in sorted(want, key=lambda r: r["fd"], reverse=True):
        out.append(f"- {r['fd']} {r['form']}{' (period ' + r['rd'] + ')' if r['rd'] else ''}"
                   f"{' items ' + r['items'] if r['items'] else ''}: "
                   f"https://www.sec.gov/Archives/edgar/data/{cik}/{r['acc'].replace('-', '')}/{r['doc']}")
    yr = (dt.date.today() - dt.timedelta(days=365)).isoformat()
    out.append(f"- Form 4 filings since {yr}: {sum(1 for r in rows if r['form'] in ('4', '4/A') and r['fd'] >= yr)} "
               "(a count only; direction not read)")
    return out


def clean(o):
    if isinstance(o, dict):
        return {k: clean(v) for k, v in o.items() if v not in (None, [], {}, "")}
    return [clean(v) for v in o] if isinstance(o, list) else o


def jl(o):
    return json.dumps(clean(o), ensure_ascii=False, separators=(",", ":"))


def wrap(t, pad="  "):
    return [t[i:i + WRAP] if i == 0 else pad + t[i:i + WRAP] for i in range(0, len(t), WRAP)] or [""]


def render(sym, c):
    o = [f"# {sym} · {c['name']} · {c['market']} · archetype {c['archetype']} · status {c['status']} · "
         f"last report {c['last_report']}", f"verdict today: {c['verdict']}",
         f"L02 KPIs to fill: {'; '.join(c['arch_kpis'])}", f"L10 drivers: {c['arch_drivers']}",
         f"L07 look for: {c['arch_look_for']}", "",
         "## 1. On file per lens (auto = platform data in USD millions; file = research already merged; `_m` = its module)"]
    for k, L in c["lenses"].items():
        o.append(f"\n### {k} [{L['st']}] {L.get('research_src') or 'auto only'} {L.get('research_as_of') or ''}".rstrip())
        o += wrap(f"read: {L.get('read')}")
        if L.get("why"):
            o += wrap(f"why: {L['why']}")
        if L.get("auto"):
            o += wrap("auto: " + jl(L["auto"]))
        for f, v in (L.get("research_on_file") or {}).items():
            if v in (None, [], {}, ""):
                continue
            if isinstance(v, list):
                o.append(f"file.{f}:")
                for x in v:
                    o += wrap("- " + jl(x), "  ")
            else:
                o += wrap(f"file.{f}: {jl(v)}")
    src = c.get("sources_on_file") or []
    if src:
        o.append("\n### Sources on file (reuse a URL by copying it into your own sources list)")
        o += [f"- {s.get('id')} | {s.get('d') or '?'} | {(s.get('t') or '')[:90]} | {s.get('u') or ''}"[:WRAP] for s in src]
    return o


def main(argv=None):
    a = argv if argv is not None else sys.argv[1:]
    if not a:
        print(__doc__)
        return 2
    lane = json.loads((LANE_IN / f"{a[0]}.json").read_text())
    PACK.mkdir(parents=True, exist_ok=True)
    ciks = cik_map()
    for sym, c in lane["companies"].items():
        o, cik, note = render(sym, c), CIK_ALIAS.get(sym) or (None if "." in sym else ciks.get(sym.upper())), ""
        o.append("\n## 2. Exact filing facts (SEC XBRL, non-dimensional: no segment, customer or geography splits here)")
        if cik:
            try:
                o += filings(cik) + facts(cik)
            except Exception as e:                       # noqa: BLE001 — the pack still holds part 1
                note = f" · SEC facts failed: {e!r}"[:120]
                o.append(f"(not available: {type(e).__name__})")
        else:
            o.append("(no SEC registration found for this listing: use the company's IR site and its local filings)")
        local = sorted(p for p in (SEC_TEXT / sym).glob("*.txt")
                       if re.search(r"_(10-Q|10-K|20-F|40-F)_", p.name)) if (SEC_TEXT / sym).is_dir() else []
        if local:
            o.append("\n### Whole filings saved here as text (Grep them for exact notes; do not read them whole)")
            o += [f"- {p.relative_to(ROOT)} ({p.stat().st_size // 1000} KB)" for p in local]
        p = PACK / f"{sym}.md"
        p.write_text("\n".join(o) + "\n", encoding="utf-8")
        print(f"pack: {sym} -> {p.relative_to(ROOT)} ({p.stat().st_size // 1000} KB){note}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
