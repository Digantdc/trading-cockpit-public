#!/usr/bin/env python3
"""build_commitments.py — what every US filer has promised, and what has been promised to it, from SEC XBRL.

Feeds the 360° Commitments lens (L07, build_dossier.py): year-by-year lease payments, purchase obligations, rent and
lease receivable, bank time deposits, plus single amounts (guarantees, clean-up, buyback authority, claims, deposits,
customers' prepayments…). One SEC "frames" call returns one tag for EVERY filer at one quarter end.

Tags come from a census of 105 cached filers (2026-11-30), not from memory: filers use PurchaseObligationDueInSecondYear
and …BalanceOnFirstAnniversary, for example, not the names one would guess.

Rules
  * Rows are stored exactly as filed (total, rest of the fiscal year, year 1–5, later). build_dossier dates them with
    schedules.py: a 10-Q's first row is only the rest of the fiscal year.
  * A schedule is kept only when its rows add up to the filed total (1%, or $1M); otherwise the total alone is kept.
    With no total, the rows are used only when they run to "thereafter".
  * Each night's data is checked against the companyfacts cache (an independent copy of the same filings). Fewer than
    97% equal, with at least 50 compared, and nothing is written: yesterday's file stays.
  * The SEC contact is read ONLY from the environment (the run_*.sh wrappers export it). This file never opens env.sh;
    without the contact it runs from the cache.

Output: data/commitments.json {"as_of", "built", "offline", "check", "n", "co": {SYM: {family: record}}}
  schedule family: {"v": total, "end": date, "tag": tag, "s": {"end", "rem", "y": [5], "later"}} (USD millions)
  amount family:   {"v", "end", "tag"}

    python3 pipeline/build_commitments.py               # nightly: fetch (with a contact), build, check, write
    python3 pipeline/build_commitments.py --offline     # from the caches only
    python3 pipeline/build_commitments.py --sym DELL,O  # print these companies, write nothing
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import gzip
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from build_backlog import load_universe  # noqa: E402
from build_earnings_ledger import Edgar, EdgarBlocked, atomic_write_json, load_cik_map, norm_us  # noqa: E402

CACHE = ROOT / "data" / "backlog_cache"                 # frames are shared with build_backlog / build_growth_gaps
FACTS = ROOT / "data" / "edgar_cache" / "companyfacts"
OUT = ROOT / "data" / "commitments.json"
FRAMES = "https://data.sec.gov/api/xbrl/frames/us-gaap/{tag}/USD/{period}.json"
N_Q = 6                                                 # quarter ends: a yearly 10-K table plus filing lag
MAX_AGE_D = 470                                         # a fact older than this is not used
FRESH_DAYS, FRESH_MAX_AGE_S = 200, 3 * 86400            # recent quarters are pulled again every third day
RATE, BUDGET_S = 5.0, 300.0
SUM_TOL, SUM_TOL_M = 0.01, 1.0
CHECK_MIN, CHECK_SHARE = 50, 0.97


def _ys(prefix, names):
    return [[prefix + n] for n in names]


def lease(prefix):
    """an ASC 842 payment table: fiscal-year tags, or the rolling-year tags a few filers use instead"""
    return {
        "fiscal": {"rem": [prefix + "RemainderOfFiscalYear"],
                   "y": _ys(prefix + "Due", ["NextTwelveMonths", "YearTwo", "YearThree", "YearFour", "YearFive"]),
                   "later": [prefix + "DueAfterYearFive"]},
        "rolling": {"rem": [],
                    "y": [[prefix + "DueNextRollingTwelveMonths", prefix + "DueInNextRollingTwelveMonths"],
                          [prefix + "DueInRollingYearTwo"], [prefix + "DueInRollingYearThree"],
                          [prefix + "DueInRollingYearFour"], [prefix + "DueInRollingYearFive"]],
                    "later": [prefix + "DueAfterRollingYearFive"]},
        "total": [prefix + "Due"]}


def by_year(total, rem, y, later):
    return {"fiscal": {"rem": rem, "y": [[t] for t in y], "later": later}, "rolling": None, "total": total}


RECEIVE = ["NextTwelveMonths", "TwoYears", "ThreeYears", "FourYears", "FiveYears"]
OP_IN = "LessorOperatingLeasePaymentsToBeReceived"
ST_IN = "SalesTypeAndDirectFinancingLeasesLeaseReceivablePaymentsToBeReceived"
UPO = "UnrecordedUnconditionalPurchaseObligation"

SCHED = {
    "oplease": lease("LesseeOperatingLeaseLiabilityPayments"),
    "finlease": lease("FinanceLeaseLiabilityPayments"),
    # three ways filers tag purchase commitments; a company's largest one is used, never the sum (they can overlap)
    "purchase_upo": by_year([UPO + "BalanceSheetAmount"], [UPO + "DueInRemainderOfFiscalYear"],
                            [UPO + "BalanceOn" + n + "Anniversary" for n in ("First", "Second", "Third", "Fourth", "Fifth")],
                            [UPO + "DueAfterFiveYears"]),
    "purchase_po": by_year(["PurchaseObligation"], ["PurchaseObligationFutureMinimumPaymentsRemainderOfFiscalYear"],
                           ["PurchaseObligationDueIn" + n for n in ("NextTwelveMonths", "SecondYear", "ThirdYear", "FourthYear",
                                                                    "FifthYear")], ["PurchaseObligationDueAfterFifthYear"]),
    "other_commit": by_year(["OtherCommitment"], ["OtherCommitmentFutureMinimumPaymentsRemainderOfFiscalYear"],
                            ["OtherCommitmentDueIn" + n for n in ("NextTwelveMonths", "SecondYear", "ThirdYear", "FourthYear",
                                                                  "FifthYear")], ["OtherCommitmentDueAfterFifthYear"]),
    "contract": by_year(["ContractualObligation"], ["ContractualObligationFutureMinimumPaymentsDueRemainderOfFiscalYear"],
                        ["ContractualObligationDueIn" + n for n in ("NextTwelveMonths", "SecondYear", "ThirdYear", "FourthYear",
                                                                    "FifthYear")], ["ContractualObligationDueAfterFifthYear"]),
    "rent_in": by_year([OP_IN], [OP_IN + "RemainderOfFiscalYear"], [OP_IN + n for n in RECEIVE], [OP_IN + "Thereafter"]),
    "lease_in": by_year([ST_IN], [ST_IN + "RemainderOfFiscalYear"], [ST_IN + n for n in RECEIVE], [ST_IN + "Thereafter"]),
    "time_deposits": by_year([], ["TimeDepositMaturitiesRemainderOfFiscalYear"],
                             ["TimeDepositMaturitiesYear" + n for n in ("One", "Two", "Three", "Four", "Five")],
                             ["TimeDepositMaturitiesAfterYearFive"]),
}
AMOUNT = {                                              # first tag present wins
    "purchase_min": ["PurchaseCommitmentRemainingMinimumAmountCommitted"],
    "buyback": ["StockRepurchaseProgramRemainingAuthorizedRepurchaseAmount",
                "StockRepurchaseProgramRemainingAuthorizedRepurchaseAmount1"],
    "guarantee": ["GuaranteeObligationsMaximumExposure"],
    "letters": ["LettersOfCreditOutstandingAmount"],
    "cleanup": ["AssetRetirementObligation"],
    "earnout": ["BusinessCombinationContingentConsiderationLiability"],
    "claims": ["LiabilityForClaimsAndClaimsAdjustmentExpense"],
    "policy": ["LiabilityForFuturePolicyBenefits"],
    "deposits": ["Deposits"],
    "loans": ["FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLoss",
              "LoansAndLeasesReceivableNetReportedAmount"],
    "unused_credit": ["UnusedCommitmentsToExtendCredit"],
    "pension_next": ["DefinedBenefitPlanExpectedFutureEmployerContributionsNextFiscalYear"],
    "prepaid": ["ContractWithCustomerLiability"],
    "prepaid_cur": ["ContractWithCustomerLiabilityCurrent"],
}


def sched_tags(fam):
    out = list(fam["total"])
    for v in (fam["fiscal"], fam["rolling"]):
        if v:
            out += list(v["rem"]) + [t for alt in v["y"] for t in alt] + list(v["later"])
    return out


ALL_TAGS = list(dict.fromkeys([t for f in SCHED.values() for t in sched_tags(f)] + [t for ts in AMOUNT.values() for t in ts]))


# ------------------------------------------------------------------ sources
def quarter_instants(today, n=N_Q):
    out, y, q = [], today.year, (today.month - 1) // 3
    if q == 0:
        y, q = y - 1, 4
    for _ in range(n):
        out.append((f"CY{y}Q{q}I", dt.date(y, 3 * q, 30 if q in (2, 3) else 31)))
        q -= 1
        if q == 0:
            y, q = y - 1, 4
    return out


def _put(F, tag, cik, end, val):
    if isinstance(val, (int, float)) and not isinstance(val, bool) and val >= 0:
        F.setdefault(tag, {}).setdefault(int(cik), {})[str(end)[:10]] = float(val)


def fetch(edgar, offline, budget_s=BUDGET_S, tags=None, today=None):
    """{tag: {cik: {end: USD}}} from the frames API or its cache. Stops asking the SEC after budget_s (the next night
    carries on); what is cached is always used. Returns (data, tags not reached)."""
    today, t0, F, late = today or dt.date.today(), time.time(), {}, []
    for tag in tags or ALL_TAGS:
        over = not offline and time.time() - t0 > budget_s
        if over:
            late.append(tag)
        for period, end in quarter_instants(today):
            rel = f"frames/us-gaap_{tag}_USD_{period}.json"
            if offline or over:
                raw = edgar.cached(rel, None)
                js = json.loads(raw) if raw else None
            else:
                fresh = (today - end).days < FRESH_DAYS
                js = edgar.get_json(FRAMES.format(tag=tag, period=period), rel, FRESH_MAX_AGE_S if fresh else None)
                if js is None:                          # nobody filed it: remember that, ask again when it ages out
                    from build_earnings_ledger import atomic_write_bytes
                    atomic_write_bytes(edgar.path(rel), gzip.compress(b'{"data":[]}'))
            for r in (js or {}).get("data") or []:
                try:
                    _put(F, tag, r["cik"], r["end"], r["val"])
                except (KeyError, TypeError, ValueError):
                    continue
    return F, late


def from_facts(folder=FACTS, tags=None, today=None):
    """the same shape from cached companyfacts files (the latest filing of each fact wins): the independent check"""
    today = today or dt.date.today()
    lo, want, F, ciks = (today - dt.timedelta(days=MAX_AGE_D)).isoformat(), set(tags or ALL_TAGS), {}, set()
    for p in sorted(glob.glob(str(Path(folder) / "CIK*.json.gz"))):
        try:
            j = json.loads(gzip.decompress(Path(p).read_bytes()))
            cik = int(j["cik"])
        except (OSError, EOFError, ValueError, KeyError, TypeError):
            continue
        ciks.add(cik)
        for tag, body in ((j.get("facts") or {}).get("us-gaap") or {}).items():
            if tag not in want:
                continue
            best = {}
            for x in (body.get("units") or {}).get("USD") or []:
                if x.get("start") or str(x.get("end") or "") < lo:
                    continue
                k = x["end"]
                if k not in best or str(x.get("filed") or "") >= best[k][0]:
                    best[k] = (str(x.get("filed") or ""), x.get("val"))
            for end, (_, v) in best.items():
                _put(F, tag, cik, end, v)
    return F, ciks


def verify(frames, facts, ciks):
    """share of facts equal in both sources (same company, tag and date, 0.5%), over the cached companies"""
    n = eq = 0
    miss = []
    for tag, co in facts.items():
        for cik in ciks & set(co):
            for end, v in co[cik].items():
                w = (frames.get(tag) or {}).get(cik, {}).get(end)
                if w is None:
                    continue                            # frames keep one date per quarter: an absence is not an error
                n += 1
                if abs(v - w) <= max(0.005 * abs(v), 1.0):
                    eq += 1
                elif len(miss) < 8:
                    miss.append([cik, tag, end, v, w])
    return {"n": n, "equal": eq, "share": round(eq / n, 4) if n else None, "miss": miss}


# ------------------------------------------------------------------ one company
def _first(F, tags, cik, end):
    return next((F[t][cik][end] for t in tags if end in F.get(t, {}).get(cik, {})), None)


def rows_at(F, v, cik, end):
    return {"rem": _first(F, v["rem"], cik, end), "y": [_first(F, alt, cik, end) for alt in v["y"]],
            "later": _first(F, v["later"], cik, end)}


def adds_up(rows, total):
    s = (rows["rem"] or 0.0) + sum(x or 0.0 for x in rows["y"]) + (rows["later"] or 0.0)
    return abs(s - total) <= max(SUM_TOL * total, SUM_TOL_M * 1e6), s


def _m(x):
    return None if x is None else round(x / 1e6, 3)


def schedule(F, fam, cik, today):
    """newest total and newest schedule whose rows add up (see the module rules); (record, why-not) or (None, None)"""
    lo = (today - dt.timedelta(days=MAX_AGE_D)).isoformat()
    ends = sorted({e for t in sched_tags(fam) for e in F.get(t, {}).get(cik, {}) if e >= lo}, reverse=True)
    if not ends:
        return None, None
    tot_end = next((e for e in ends if _first(F, fam["total"], cik, e) is not None), None)
    total = _first(F, fam["total"], cik, tot_end) if tot_end else None
    why = None
    for e in ends:
        t = _first(F, fam["total"], cik, e)
        variants = [rows_at(F, v, cik, e) for v in (fam["fiscal"], fam["rolling"]) if v]
        variants.sort(key=lambda r: -sum(x is not None for x in r["y"]))
        for r in variants:
            n = sum(x is not None for x in r["y"])
            if n < 2 and not (n == 1 and r["later"] is not None):
                continue
            if t is not None:
                ok, s = adds_up(r, t)
                if not ok:
                    why = why or f"the rows filed for {e} add up to {s / 1e6:,.0f}M, the total is {t / 1e6:,.0f}M"
                    continue
            elif r["later"] is None:
                why = why or f"no total, and the rows filed for {e} stop before 'thereafter'"
                continue
            else:
                t = adds_up(r, 0.0)[1]
            rec = {"v": _m(total if total is not None else t), "end": tot_end or e,
                   "s": {"end": e, "rem": _m(r["rem"]), "y": [_m(x) for x in r["y"]], "later": _m(r["later"])}}
            return rec, None
    if total is None:
        return None, why
    return {"v": _m(total), "end": tot_end}, why


def amount(F, tags, cik, today):
    lo = (today - dt.timedelta(days=MAX_AGE_D)).isoformat()
    best = None
    for i, t in enumerate(tags):
        for e, v in F.get(t, {}).get(cik, {}).items():
            if e >= lo and (best is None or (e, -i) > best[0]):
                best = ((e, -i), v, t)
    return None if best is None else {"v": _m(best[1]), "end": best[0][0], "tag": best[2]}


def company(F, cik, today, why=None):
    rec = {}
    for k, fam in SCHED.items():
        r, w = schedule(F, fam, cik, today)
        if r and r["v"]:
            rec[k] = r
        if w and why is not None:
            why.append((k, w))
    for k, tags in AMOUNT.items():
        a = amount(F, tags, cik, today)
        if a and a["v"]:
            rec[k] = a
    return rec


# ------------------------------------------------------------------ build
def build(offline=False, budget_s=BUDGET_S, only=None, out=OUT, log=print):
    contact = os.environ.get("SEC_CONTACT", "").strip()          # from the environment only; env.sh is never opened here
    if not contact and not offline:
        log("commitments: SEC_CONTACT is not set, so this run uses the cache only")
        offline = True
    edgar = Edgar(cache_dir=CACHE, rate=RATE, offline=offline,
                  ua=f"sp500-dashboard/1.0 ({contact})" if contact and not offline else "sp500-dashboard/1.0 (cache only)")
    today, t0 = dt.date.today(), time.time()
    try:
        cik_of = load_cik_map(edgar)
        frames, late = fetch(edgar, offline, budget_s, today=today)
    except (EdgarBlocked, RuntimeError) as e:
        log(f"commitments: SEC unavailable ({e}); from the cache")
        edgar.offline = True
        try:
            cik_of = load_cik_map(edgar)
        except RuntimeError as e2:
            log(f"commitments: no ticker map ({e2}); nothing written")
            return 2
        frames, late = fetch(edgar, True, today=today)
    facts, ciks = from_facts(today=today)
    chk = verify(frames, facts, ciks)
    n_frames = sum(1 for t in frames if t not in ("ContractWithCustomerLiability", "ContractWithCustomerLiabilityCurrent"))
    log(f"commitments: {len(frames)} tags in {time.time() - t0:.0f}s · {dict(edgar.stats)} · cross-check {chk['equal']}/"
        f"{chk['n']} equal" + (f" · {len(late)} tags left for the next run" if late else ""))
    if chk["n"] >= CHECK_MIN and chk["share"] < CHECK_SHARE:
        log(f"commitments: CHECK FAILED ({chk['share']:.1%} equal, {CHECK_SHARE:.0%} needed): keeping the last file; "
            f"e.g. {chk['miss'][:3]}")
        return 3
    merged = {t: {c: dict(v) for c, v in co.items()} for t, co in frames.items()}
    for tag, co in facts.items():                                # cached companyfacts also fill filers the frames miss
        for cik, pts in co.items():
            for end, v in pts.items():
                merged.setdefault(tag, {}).setdefault(cik, {}).setdefault(end, v)
    co, fails, counts = {}, {}, {}
    for sym in load_universe():
        if only and sym not in only:
            continue
        cik = cik_of.get(norm_us(sym))
        if not cik:
            continue
        why = []
        rec = company(merged, cik, today, why)
        if rec:
            co[sym] = rec
        for k in rec:
            counts[k] = counts.get(k, 0) + 1
            if "s" in rec[k]:
                counts[k + ".s"] = counts.get(k + ".s", 0) + 1
        for k, w in why:
            fails[k] = fails.get(k, 0) + 1
        if only:
            print(sym, json.dumps(rec, indent=1), "\n  not used:", why)
    log(f"commitments: {len(co)} companies · " + " · ".join(f"{k} {v}" for k, v in sorted(counts.items(), key=lambda x: -x[1])))
    log(f"commitments: schedules not used (rows do not add up, or no end): {fails}")
    if only:
        return 0
    prev = {}
    try:
        prev = json.loads(Path(out).read_text())
    except (OSError, ValueError):
        pass
    if prev.get("n_tags", 0) > n_frames * 1.25 and n_frames < 20:
        log("commitments: far fewer tags than last time; keeping the last file")
        return 3
    atomic_write_json(Path(out), {"as_of": today.isoformat(), "built": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                                  "offline": offline, "n": len(co), "n_tags": n_frames, "late": late, "check": chk,
                                  "counts": counts, "not_used": fails, "unit": "USD millions", "co": co},
                      separators=(",", ":"))
    log(f"commitments: wrote {out} ({Path(out).stat().st_size / 1e6:.1f} MB)")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--offline", action="store_true", help="caches only, no SEC requests")
    ap.add_argument("--budget-s", type=float, default=BUDGET_S, help="stop asking the SEC after this many seconds")
    ap.add_argument("--sym", default="", help="comma list: print these companies, write nothing")
    a = ap.parse_args(argv)
    only = {s.strip() for s in a.sym.split(",") if s.strip()} or None
    return build(a.offline, a.budget_s, only)


if __name__ == "__main__":
    sys.exit(main())
