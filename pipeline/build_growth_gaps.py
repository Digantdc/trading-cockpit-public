#!/usr/bin/env python3
"""build_growth_gaps.py — Competitor Analysis ▸ Earnings ▸ Growth quality + Gap board (2026-11-27, state/GAPS_STATE.md).

Question it answers for every US filer: is the reported growth backed by cash, or is it being carried by the balance
sheet — receivables and unbilled revenue piling up faster than sales, inventory built ahead of demand, the company
lending its customers the money to buy (vendor financing), stretched payables / supplier-finance programmes flattering
operating cash, profit that never turns into cash, growth bought with acquisitions (goodwill), deferred revenue
draining, off-balance-sheet purchase commitments and guarantees, a shrinking bad-debt reserve, profit lagging sales,
and a build-out (capex) that operations do not pay for, funded with new debt or leases (2026-11-28).

Sources (free, no billing):
  * SEC XBRL frames (data.sec.gov/api/xbrl/frames) — one call = one concept, one period, EVERY US-GAAP filer. Balance-
    sheet instants for the last 9 calendar quarters. Shares the frames cache with build_backlog.py (data/backlog_cache).
    Needs SEC_CONTACT (the run_*.sh wrappers source env.sh); without it the run is OFFLINE (cache only).
  * TradingView fin shards (web/data/fin/<xx>.json, fetch_financials.py) — quarterly revenue, gross profit, net income,
    free cash flow and capex (16 quarters), matched to the SEC balance-sheet dates by month.

Writes
  web/data/gaps/index.json      board: as_of, test meta, columnar rows (one per company with enough data)
  web/data/gaps/b/<xx>.json     64 buckets (FNV-1a(symbol) & 63) {sym: detail} — quarter series + every test

    python3 pipeline/build_growth_gaps.py [--offline] [--sym DELL]   # --sym prints one company's tests

No fair values, targets or buy/sell language: each test states what the filings show and why it matters.
"""
from __future__ import annotations

import argparse
import calendar
import datetime as dt
import json
import os
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from build_earnings_ledger import Edgar, EdgarBlocked, atomic_write_json, load_cik_map, norm_us  # noqa: E402

ROOT = HERE.parent
WEB = ROOT / "web" / "data"
CACHE = ROOT / "data" / "backlog_cache"            # shared with build_backlog.py: same frame file names
FIN_DIR = WEB / "fin"
OUT = WEB / "gaps"
ROTATION = WEB / "rotation.json"
FRAMES = "https://data.sec.gov/api/xbrl/frames/{tax}/{tag}/{unit}/{period}.json"
N_Q = 9                                            # calendar quarters of balance-sheet instants (latest + YoY + trend)
FRESH_DAYS, FRESH_MAX_AGE_S = 260, 20 * 3600       # recent periods are re-pulled daily (late 10-Qs, 10-K/As)
N_BUCKETS = 64

# key -> us-gaap instant tags (first present wins unless the key is summed below)
INSTANT = {
    "ar": ["AccountsReceivableNetCurrent"],
    "ca": ["ContractWithCustomerAssetNetCurrent"],
    "inv": ["InventoryNet"],
    "frc": ["FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLossCurrent", "NotesAndLoansReceivableNetCurrent"],
    "frn": ["FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLossNoncurrent", "NotesAndLoansReceivableNetNoncurrent"],
    "frt": ["FinancingReceivableExcludingAccruedInterestAfterAllowanceForCreditLoss"],
    "ap": ["AccountsPayableCurrent"],
    "gw": ["Goodwill"],
    "ia": ["IntangibleAssetsNetExcludingGoodwill"],
    "ta": ["Assets"],
    "eq": ["StockholdersEquity"],
    "cl": ["ContractWithCustomerLiability", "ContractWithCustomerLiabilityCurrent"],
    "rpo": ["RevenueRemainingPerformanceObligation"],
    "alw": ["AccountsReceivableAllowanceForCreditLossCurrent", "AllowanceForDoubtfulAccountsReceivableCurrent"],
    "sfp": ["SupplierFinanceProgramObligation", "SupplierFinanceProgramObligationCurrent"],
    "po": ["PurchaseObligation", "UnrecordedUnconditionalPurchaseObligationBalanceSheetAmount"],
    "gua": ["GuaranteeObligationsMaximumExposure"],
    "oll": ["OperatingLeaseLiability"],            # lease liabilities: TradingView's total debt is borrowings only
    "fll": ["FinanceLeaseLiability"],
}
SERIES = ["rev", "cogs", "ni", "ocf", "capex", "debt"] + list(INSTANT)

# test id, label, one-line meaning (the page's "why it matters")
TESTS = [
    ("rec", "Receivables vs sales", "Customers owe more, faster than sales grow: revenue booked before the cash arrives"),
    ("unb", "Unbilled revenue", "Revenue recognised but not yet invoiced (contract assets), growing faster than sales"),
    ("inv", "Inventory vs sales", "Stock piling up faster than sales: built ahead of demand, write-down risk"),
    ("vfin", "Customer financing", "The company lends customers the money to buy (financing receivables / leases)"),
    ("pay", "Payables stretch", "Paying suppliers later (or via supplier-finance programmes) props up operating cash"),
    ("cash", "Cash vs profit", "Profit that does not turn into operating cash over 12 months"),
    ("dref", "Deferred revenue", "Customer prepayments shrinking while sales grow: future revenue pulled forward"),
    ("gw", "Bought growth", "Goodwill jumping: part of the growth was acquired, not organic"),
    ("obs", "Off-balance commitments", "Purchase obligations and guarantees outside the balance sheet, against sales"),
    ("alw", "Bad-debt reserve", "The reserve for unpaid bills shrinking as receivables grow: flatters profit"),
    ("mgn", "Profit lags sales", "Sales up but gross profit not following: growth bought with price or mix"),
    ("capx", "Capex funding", "A build-out costing more than operations generate, paid for with new debt or leases"),
]
TEST_IDS = [t[0] for t in TESTS]
VERDICTS = {"real": "Backed by cash", "watch": "Watch", "stretched": "Stretched", "artificial": "Balance-sheet growth"}
FIN_SECTORS = {"Financials", "Real Estate"}        # lending IS the business (banks, lenders, mortgage REITs): no customer-financing test
SKIP_SECTORS = {"Financials"}                      # banks / insurers / lenders: a sales-led balance-sheet read does not fit — not scored


# ------------------------------------------------------------------ small helpers
def d(s):
    return dt.date.fromisoformat(str(s)[:10])


def fnv1a(s):
    h = 0x811C9DC5
    for ch in s.encode("utf-8"):
        h ^= ch
        h = (h * 0x01000193) & 0xFFFFFFFF
    return h


def bucket_of(sym):
    return f"{fnv1a(sym) & (N_BUCKETS - 1):02x}"


def fin_shard(sym):
    return f"{fnv1a(sym) & 0xff:02x}"


def pct(a, b):
    """growth a over b in %, None when b is missing or not positive"""
    if a is None or b is None or b <= 0:
        return None
    return (a / b - 1) * 100


def rnd(v, n=1):
    return None if v is None else round(v, n)


def quarter_instants(upto, n=N_Q):
    """[(CY2026Q3I, end_date), …] — the last n calendar quarters that have ended, oldest first"""
    out, y, q = [], upto.year, (upto.month - 1) // 3      # the quarter before the current one
    if q == 0:
        y, q = y - 1, 4
    while len(out) < n:
        end = dt.date(y, 3 * q, 30 if q in (2, 3) else 31)
        out.append((f"CY{y}Q{q}I", end))
        q -= 1
        if q == 0:
            y, q = y - 1, 4
    return out[::-1]


# ------------------------------------------------------------------ fetch
def fetch_instants(edgar, offline):
    """{key: {cik: {end_iso: val}}} — per key the first tag a company reports wins, per period"""
    t0 = time.time()
    periods = quarter_instants(dt.date.today())
    out = {k: {} for k in INSTANT}
    for key, tags in INSTANT.items():
        for tag in tags:
            for period, end in periods:
                fresh = (dt.date.today() - end).days < FRESH_DAYS
                rel = f"frames/us-gaap_{tag}_USD_{period}.json"
                js = edgar.get_json(FRAMES.format(tax="us-gaap", tag=tag, unit="USD", period=period), rel,
                                    FRESH_MAX_AGE_S if (fresh and not offline) else None)
                for r in (js or {}).get("data") or []:
                    try:
                        cik, end_s, val = int(r["cik"]), str(r["end"])[:10], float(r["val"])
                    except (KeyError, TypeError, ValueError):
                        continue
                    out[key].setdefault(cik, {}).setdefault(end_s, val)   # first tag in the list wins
    print(f"gaps: frames in {time.time() - t0:.1f}s · {dict(edgar.stats)}", flush=True)
    return out


# ------------------------------------------------------------------ TradingView quarters
def load_fin(syms):
    shards = {}
    out = {}
    for s in syms:
        sh = fin_shard(s)
        if sh not in shards:
            p = FIN_DIR / f"{sh}.json"
            try:
                shards[sh] = json.loads(p.read_text())
            except (OSError, ValueError):
                shards[sh] = {}
        rec = shards[sh].get(s)
        if rec and rec.get("q") and rec.get("ql"):
            out[s] = rec
    return out


MON = {m: i for i, m in enumerate(["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"], 1)}


def tv_quarters(rec):
    """{(year, month): {rev, gp, ni, ocf}} from a fin shard row (arrays newest first, labels 'Oct-26')"""
    q, out = rec["q"], {}
    for i, lab in enumerate(rec["ql"]):
        try:
            mo, yy = lab.split("-")
            ym = (2000 + int(yy), MON[mo])
        except (ValueError, KeyError):
            continue

        def at(k):
            arr = q.get(k) or []
            v = arr[i] if i < len(arr) else None
            return float(v) if isinstance(v, (int, float)) else None
        rev, gp, ni, fcf, capex, debt = at("rev"), at("gp"), at("ni"), at("fcf"), at("capex"), at("debt")
        ocf = fcf + abs(capex) if fcf is not None and capex is not None else None
        out[ym] = {"rev": rev, "cogs": (rev - gp) if rev is not None and gp is not None else None, "ni": ni, "ocf": ocf,
                   "capex": abs(capex) if capex is not None else None, "debt": debt}
    return out


def tv_at(tvq, end):
    """the TV quarter for a balance-sheet date: same month, else the month of end-7d (52/53-week years)"""
    for e in (end, end - dt.timedelta(days=7), end + dt.timedelta(days=7)):
        hit = tvq.get((e.year, e.month))
        if hit:
            return hit
    return None


def ttm(tvq, end, key):
    """sum of the 4 TV quarters ending at `end` (None unless all four exist)"""
    vals = []
    for k in range(4):
        e = end - dt.timedelta(days=91 * k)
        hit = tv_at(tvq, e)
        v = hit.get(key) if hit else None
        if v is None:
            return None
        vals.append(v)
    return sum(vals)


# ------------------------------------------------------------------ one company
def company_series(cik, inst, tvq):
    """quarter ends (oldest first) + aligned series; ends come from the balance-sheet dates SEC holds"""
    ends = set()
    for key in ("ar", "inv", "ta", "gw", "ap"):
        ends.update((inst[key].get(cik) or {}).keys())
    ends = sorted(ends)
    # collapse near-duplicate dates (a filer's 10-K/A restating the same quarter) — keep the latest within 20 days
    keep = []
    for e in ends:
        if keep and (d(e) - d(keep[-1])).days < 20:
            keep[-1] = e
        else:
            keep.append(e)
    ser = {k: [] for k in SERIES}
    for e in keep:
        tv = tv_at(tvq, d(e)) or {}
        for k in ("rev", "cogs", "ni", "ocf", "capex", "debt"):
            ser[k].append(tv.get(k))
        for k in INSTANT:
            ser[k].append((inst[k].get(cik) or {}).get(e))
    # financing receivables: current + non-current when either is tagged, else the total tag
    fr = []
    for i in range(len(keep)):
        c, n, t = ser["frc"][i], ser["frn"][i], ser["frt"][i]
        fr.append((c or 0) + (n or 0) if (c is not None or n is not None) else t)
    ser["fr"] = fr
    return keep, ser


def yoy_idx(ends, i):
    """index of the quarter ~1 year before ends[i] (330–400 days), else None"""
    t = d(ends[i])
    best = None
    for j in range(i):
        gap = (t - d(ends[j])).days
        if 330 <= gap <= 400:
            best = j
    return best


def F(x, spec=".0f"):
    """None-safe number for the one-line notes"""
    return "—" if x is None else format(x, spec)


def st_cash(conv, accr):
    return "r" if conv < 0.5 or (accr is not None and accr >= 10) else "a" if conv < 0.8 else "g"


def st_mgn(g_rev, ggp):
    return "r" if g_rev >= 10 and ggp < 0 else "a" if g_rev >= 10 and ggp < g_rev - 15 else "g"


def st_capx(cover, bor, short, cx):
    if cover is not None and cover < 0.8 and bor is not None and short > 0 and bor >= 0.5 * short:
        return "r"
    if cover is not None and (cover < 1.0 or (cover < 1.3 and bor is not None and bor >= 0.5 * cx)):
        return "a"
    return "g"


def days_of(bal, flow):
    return bal / flow * 91.25 if bal is not None and flow and flow > 0 else None


def run_tests(ends, ser, tvq, sector):
    """{test_id: [status, now, a_year_ago, gap_pp, note]} for the latest quarter; status g/a/r or n (not applicable)"""
    i = len(ends) - 1
    j = yoy_idx(ends, i)
    out = {}
    if i < 0:
        return out, {}
    end = d(ends[i])
    rev, rev0 = ser["rev"][i], ser["rev"][j] if j is not None else None
    g_rev = pct(rev, rev0)
    rev_ttm = ttm(tvq, end, "rev")
    ctx = {"end": ends[i], "yago": ends[j] if j is not None else None, "g_rev": rnd(g_rev), "rev_ttm": rev_ttm}

    def v(k, idx):
        return ser[k][idx] if idx is not None and idx < len(ser[k]) else None

    def put(tid, st, now, then, gap, note):
        out[tid] = [st, rnd(now, 2 if (now is not None and abs(now) < 10) else 1), rnd(then, 2 if (then is not None and abs(then) < 10) else 1), rnd(gap), note]

    # 1 receivables vs sales — DSO on billed + unbilled
    ar, ar0 = v("ar", i), v("ar", j)
    ca, ca0 = v("ca", i), v("ca", j)
    rec = (ar or 0) + (ca or 0) if ar is not None else None
    rec0 = (ar0 or 0) + (ca0 or 0) if ar0 is not None else None
    dso, dso0 = days_of(rec, rev), days_of(rec0, rev0)
    if dso is not None and dso0 is not None and g_rev is not None:
        gap = pct(rec, rec0) - g_rev if pct(rec, rec0) is not None else None
        dd = dso - dso0
        st = "r" if gap is not None and gap >= 30 and dd >= 15 else "a" if gap is not None and gap >= 15 and dd >= 7 else "g"
        put("rec", st, dso, dso0, gap, f"Receivable days {F(dso, '.0f')} vs {F(dso0, '.0f')} a year ago; receivables {F(pct(rec, rec0), '+.0f')}% vs sales {F(g_rev, '+.0f')}%")
    else:
        put("rec", "n", dso, dso0, None, "Receivables or quarterly sales not reported for both periods")

    # 2 unbilled revenue (contract assets)
    if ca is not None and rev and rev > 0 and g_rev is not None and ca0 is not None and ca0 > 0:
        share, share0 = ca / rev * 100, (ca0 / rev0 * 100 if rev0 else None)
        gap = pct(ca, ca0) - g_rev
        st = "r" if gap >= 50 and share >= 10 else "a" if gap >= 25 and share >= 5 else "g"
        put("unb", st, share, share0, gap, f"Unbilled = {F(share, '.0f')}% of quarterly sales (was {F(share0, '.0f')}%); unbilled {F(pct(ca, ca0), '+.0f')}% vs sales {F(g_rev, '+.0f')}%")
    else:
        put("unb", "n", None, None, None, "No contract assets tagged")

    # 3 inventory vs sales — days on cost of sales
    inv, inv0 = v("inv", i), v("inv", j)
    cg, cg0 = v("cogs", i) or rev, v("cogs", j) or rev0
    dio, dio0 = days_of(inv, cg), days_of(inv0, cg0)
    if dio is not None and dio0 is not None and g_rev is not None and inv0 and inv0 > 0:
        gi = pct(inv, inv0)
        gap, dd = gi - g_rev, dio - dio0
        st = "r" if gap >= 40 and dd >= 20 else "a" if gap >= 20 and dd >= 10 else "g"
        put("inv", st, dio, dio0, gap, f"Inventory days {F(dio, '.0f')} vs {F(dio0, '.0f')}; inventory {F(gi, '+.0f')}% vs sales {F(g_rev, '+.0f')}%")
    else:
        put("inv", "n", dio, dio0, None, "No inventory, or not for both periods")

    # 4 customer (vendor) financing
    fr, fr0 = v("fr", i), v("fr", j)
    if sector in FIN_SECTORS:
        put("vfin", "n", None, None, None, "Lender / financial: financing customers is the business")
    elif fr is not None and fr > 0 and rev_ttm and rev_ttm > 0:
        rev_ttm0 = ttm(tvq, d(ends[j]), "rev") if j is not None else None
        share = fr / rev_ttm * 100
        share0 = fr0 / rev_ttm0 * 100 if fr0 is not None and rev_ttm0 else None
        gf = pct(fr, fr0)
        gap = gf - g_rev if gf is not None and g_rev is not None else None
        st = "g"
        if share >= 10 and gap is not None and gap >= 25:
            st = "r"
        elif share >= 15 or (share >= 5 and gap is not None and gap >= 10):
            st = "a"
        grow = f"; lending {gf:+.0f}% vs sales {g_rev:+.0f}%" if gap is not None else ""
        put("vfin", st, share, share0, gap, f"Customer financing = {F(share, '.0f')}% of 12-month sales{grow}")
    else:
        put("vfin", "n", None, None, None, "No financing receivables tagged")

    # 5 payables stretch + supplier finance
    ap, ap0 = v("ap", i), v("ap", j)
    dpo, dpo0 = days_of(ap, cg), days_of(ap0, cg0)
    sfp, sfp0 = v("sfp", i), v("sfp", j)
    if dpo is not None and dpo0 is not None and g_rev is not None and ap0:
        dd, gap = dpo - dpo0, pct(ap, ap0) - g_rev
        sf_up = sfp is not None and sfp > 0 and (sfp0 is None or sfp > sfp0 * 1.2)
        st = "r" if dd >= 30 and gap >= 30 and sf_up else "a" if (dd >= 20 and gap >= 30) or (sf_up and cg and sfp / (cg * 4) >= 0.05) else "g"
        sf = f"; supplier-finance programme ${F(sfp / 1e9, '.1f')}B" if sfp else ""
        put("pay", st, dpo, dpo0, gap, f"Payable days {F(dpo, '.0f')} vs {F(dpo0, '.0f')}{sf}")
    else:
        put("pay", "n", dpo, dpo0, None, "Payables not reported for both periods")

    # 6 cash vs profit (TradingView 12-month operating cash vs net income)
    ni_t, ocf_t = ttm(tvq, end, "ni"), ttm(tvq, end, "ocf")
    ta, ta0 = v("ta", i), v("ta", j)
    if ni_t is not None and ocf_t is not None and ni_t > 0:
        conv = ocf_t / ni_t
        accr = (ni_t - ocf_t) / ((ta + ta0) / 2) * 100 if ta and ta0 else None
        st = st_cash(conv, accr)
        ac = f"; accruals {F(accr, '.0f')}% of assets" if accr is not None else ""
        put("cash", st, conv, None, None, f"12-month operating cash = {F(conv, '.2f')}× net income{ac}")
    elif ni_t is not None and ni_t <= 0:
        put("cash", "n", None, None, None, "Loss-making over 12 months: no profit to convert")
    else:
        put("cash", "n", None, None, None, "Cash flow or net income missing")

    # 7 deferred revenue
    cl, cl0 = v("cl", i), v("cl", j)
    if cl is not None and cl0 and rev_ttm and cl0 / rev_ttm >= 0.03 and g_rev is not None:
        gc = pct(cl, cl0)
        st = "a" if gc <= -10 and g_rev >= 10 else "g"
        put("dref", st, gc, None, gc - g_rev, f"Deferred revenue {F(gc, '+.0f')}% vs sales {F(g_rev, '+.0f')}%")
    else:
        put("dref", "n", None, None, None, "Little or no deferred revenue")

    # 8 bought growth (goodwill)
    gw, gw0, ia = v("gw", i), v("gw", j), v("ia", i)
    if gw is not None and ta:
        share = (gw + (ia or 0)) / ta * 100
        ggw = pct(gw, gw0)
        acq = ggw is not None and ggw >= 25 and rev0 and rev and (gw - gw0) >= 0.2 * max(rev - rev0, 1) * 4
        st = "r" if ggw is not None and ggw >= 50 and share >= 40 else "a" if acq or share >= 60 else "g"
        g_txt = f"; goodwill {F(ggw, '+.0f')}% in a year" if ggw is not None else ""
        put("gw", st, share, None, ggw, f"Goodwill + intangibles = {F(share, '.0f')}% of assets{g_txt}")
    else:
        put("gw", "n", None, None, None, "No goodwill")

    # 9 off-balance commitments (mostly annual: the latest value within 15 months counts)
    def last_within(k, days=460):
        for idx in range(i, -1, -1):
            val = ser[k][idx]
            if val is not None and (end - d(ends[idx])).days <= days:
                return val, idx
        return None, None
    po, pi = last_within("po")
    gua, _ = last_within("gua")
    if (po or gua) and rev_ttm:
        po0 = None
        if pi is not None:
            pj = yoy_idx(ends, pi)
            po0 = ser["po"][pj] if pj is not None else None
        share = ((po or 0) + (gua or 0)) / rev_ttm * 100
        gp_ = pct(po, po0)
        st = "r" if share >= 100 and (gp_ is None or gp_ > 0) else "a" if share >= 50 or (gp_ is not None and gp_ >= 50 and share >= 20) else "g"
        g_txt = f"; purchase commitments {F(gp_, '+.0f')}% in a year" if gp_ is not None else ""
        put("obs", st, share, None, gp_, f"Commitments outside the balance sheet = {F(share, '.0f')}% of 12-month sales{g_txt}")
    else:
        put("obs", "n", None, None, None, "No purchase obligations or guarantees tagged")

    # 10 bad-debt reserve
    al, al0 = v("alw", i), v("alw", j)
    if al is not None and al0 and ar and ar0 and ar0 > 0:
        r1, r0 = al / (ar + al) * 100, al0 / (ar0 + al0) * 100
        gar = pct(ar, ar0)
        st = "a" if r0 > 0 and r1 <= r0 * 0.7 and gar >= 20 else "g"
        put("alw", st, r1, r0, gar, f"Reserve = {F(r1, '.1f')}% of gross receivables (was {F(r0, '.1f')}%); receivables {F(gar, '+.0f')}%")
    else:
        put("alw", "n", None, None, None, "No bad-debt reserve tagged")

    # 11 profit lags sales (TradingView gross profit, latest quarter YoY)
    gpn = (rev - ser["cogs"][i]) if rev is not None and ser["cogs"][i] is not None else None
    gpo = (rev0 - ser["cogs"][j]) if j is not None and rev0 is not None and ser["cogs"][j] is not None else None
    if g_rev is not None and gpn is not None and gpo and gpo > 0 and rev and rev > 0:
        ggp = pct(gpn, gpo)
        m1, m0 = gpn / rev * 100, gpo / rev0 * 100
        st = st_mgn(g_rev, ggp)
        put("mgn", st, m1, m0, ggp - g_rev, f"Gross margin {F(m1, '.1f')}% vs {F(m0, '.1f')}%; gross profit {F(ggp, '+.0f')}% vs sales {F(g_rev, '+.0f')}%")
    else:
        put("mgn", "n", None, None, None, "Gross profit not reported for both periods")

    # 12 capex funding — is the build paid for by operations, or by new debt and leases?
    cx_t, oc_t = ttm(tvq, end, "capex"), ttm(tvq, end, "ocf")
    if cx_t is not None and oc_t is not None and rev_ttm and rev_ttm > 0 and cx_t / rev_ttm >= 0.05:
        cover = oc_t / cx_t if cx_t > 0 else None
        cover0 = None
        if j is not None:
            cx0, oc0 = ttm(tvq, d(ends[j]), "capex"), ttm(tvq, d(ends[j]), "ocf")
            cover0 = oc0 / cx0 if cx0 and oc0 is not None else None
        bor, parts = None, []
        db, db0 = v("debt", i), v("debt", j)
        if db is not None and db0 is not None:
            bor = db - db0
            parts.append("debt")
        ls = (v("oll", i) or 0) + (v("fll", i) or 0) if (v("oll", i) is not None or v("fll", i) is not None) else None
        ls0 = (v("oll", j) or 0) + (v("fll", j) or 0) if (v("oll", j) is not None or v("fll", j) is not None) else None
        if ls is not None and ls0 is not None:
            bor = (bor or 0) + (ls - ls0)
            parts.append("leases")
        short = cx_t - oc_t
        st = st_capx(cover, bor, short, cx_t)
        b_txt = f"; {' + '.join(parts)} {'+' if bor >= 0 else '−'}${F(abs(bor) / 1e9, '.1f')}B in a year" if bor is not None else ""
        put("capx", st, cover, cover0, (bor / cx_t * 100) if bor is not None and cx_t else None,
            f"12-month capex ${F(cx_t / 1e9, '.1f')}B = {F(cx_t / rev_ttm * 100, '.0f')}% of sales; operating cash covers {F(cover, '.2f')}× of it{b_txt}")
    elif cx_t is not None and rev_ttm and rev_ttm > 0:
        put("capx", "n", None, None, None, f"Light capex: {F(cx_t / rev_ttm * 100, '.0f')}% of 12-month sales")
    else:
        put("capx", "n", None, None, None, "Capex or operating cash missing")
    return out, ctx


def verdict(tests):
    st = [tests[t][0] for t in TEST_IDS if t in tests]
    r, a = st.count("r"), st.count("a")
    n_ok = sum(1 for s in st if s != "n")
    if n_ok < 3:
        return "thin", r, a, n_ok
    if r >= 3 or (r >= 2 and tests.get("cash", ["n"])[0] == "r"):
        v = "artificial"
    elif r == 2 or (r == 1 and a >= 2) or a >= 4:
        v = "stretched"
    elif r == 1 or a >= 2:
        v = "watch"
    else:
        v = "real"
    return v, r, a, n_ok


# ------------------------------------------------------------------ Asia (2026-11-28): TradingView statements only
ASIA = {"Korea": "korea", "Taiwan": "taiwan", "Japan": "japan", "Hong Kong": "hongkong"}
TV_COLS = ["receivables_turnover_fq", "receivables_turnover_fy", "invent_turnover_current", "invent_turnover_fy",
           "goodwill_fq", "total_assets_fq"]
TV_CACHE = ROOT / "data" / "gaps_cache"
NO_FILINGS = "Needs the regulator's filings: not in TradingView's statement data"
TV_ONLY_TESTS = ("unb", "vfin", "pay", "dref", "obs", "alw")


def tv_scan_asia(fetch=True):
    """{sym: {col: val}} for the four Asian markets — the anonymous TradingView scanner (free), 400 tickers a call,
    one cached file per market (data/gaps_cache/tv_<slug>.json), re-pulled when older than 20 h"""
    import fetch_financials as ffin                      # noqa: E402 — heavy imports only when Asia runs
    import fetch_fundamentals as ff                      # noqa: E402
    TV_CACHE.mkdir(parents=True, exist_ok=True)
    by_mk, out = ffin.universe_tickers(mkeys=set(ASIA)), {}
    for mk, slug in ASIA.items():
        p = TV_CACHE / f"tv_{slug}.json"
        cached = {}
        if p.exists():
            try:
                cached = json.loads(p.read_text())
            except (OSError, ValueError):
                cached = {}
        if cached and (not fetch or time.time() - p.stat().st_mtime < 20 * 3600):
            out.update(cached)
            continue
        got, pairs = {}, by_mk.get(mk) or []
        for k in range(0, len(pairs), 400):
            chunk = pairs[k:k + 400]
            tv2sym = dict(chunk)
            body = json.dumps({"symbols": {"tickers": [t for t, _ in chunk]}, "columns": TV_COLS}).encode()
            req = urllib.request.Request(f"https://scanner.tradingview.com/{slug}/scan", data=body,
                                         headers={"Content-Type": "application/json", "User-Agent": ff.UA})
            try:
                with urllib.request.urlopen(req, timeout=120, context=ff.CTX) as r:
                    data = json.load(r).get("data") or []
            except Exception as e:                       # noqa: BLE001 — keep the last good file
                print(f"gaps: TradingView scan {slug} failed ({type(e).__name__}) — keeping the cached file", file=sys.stderr)
                got = {}
                break
            for row in data:
                sym = tv2sym.get(row.get("s"))
                if sym:
                    got[sym] = dict(zip(TV_COLS, row.get("d") or []))
            time.sleep(1.0)
        if got:
            atomic_write_json(p, got)
            out.update(got)
        else:
            out.update(cached)
    return out


def _num(x):
    return float(x) if isinstance(x, (int, float)) else None


def _tv_series(rec, k, part):
    """newest-first values of a fin-shard line; ocf = free cash flow + capex, cogs = revenue − gross profit"""
    def arr(key):
        return [_num(x) for x in ((rec.get(part) or {}).get(key) or [])]
    if k == "ocf":
        return [f + abs(c) if f is not None and c is not None else None for f, c in zip(arr("fcf"), arr("capex"))]
    if k == "capex":
        return [abs(x) if x is not None else None for x in arr("capex")]
    if k == "cogs":
        return [r - g if r is not None and g is not None else None for r, g in zip(arr("rev"), arr("gp"))]
    return arr(k)


def _tv_pt(rec, k):
    """(latest period, a year earlier, basis): the quarter vs 4 quarters back, else the fiscal year vs the one before"""
    q = _tv_series(rec, k, "q")
    if len(q) >= 5 and q[0] is not None and q[4] is not None:
        return q[0], q[4], "q"
    y = _tv_series(rec, k, "y")
    if len(y) >= 2 and y[0] is not None and y[1] is not None:
        return y[0], y[1], "y"
    return None, None, None


def _tv_win(rec, k):
    """(12 months now, the 12 months before, basis): four quarters, else the last two fiscal years"""
    q = _tv_series(rec, k, "q")
    if len(q) >= 8 and all(v is not None for v in q[:8]):
        return sum(q[:4]), sum(q[4:8]), "q"
    y = _tv_series(rec, k, "y")
    if len(y) >= 2 and y[0] is not None:
        return y[0], y[1], "y"
    return None, None, None


def _month_end(y, m):
    return dt.date(y, m, calendar.monthrange(y, m)[1]).isoformat()


def tv_periods(rec, basis):
    """period ends oldest → newest (ISO) for the detail series: up to 9 quarters, or up to 6 fiscal years"""
    if basis == "q":
        out = []
        for lab in (rec.get("ql") or [])[:9]:
            try:
                mo, yy = lab.split("-")
                out.append(_month_end(2000 + int(yy), MON[mo]))
            except (ValueError, KeyError):
                out.append(None)
        return out[::-1]
    fym = int(rec.get("fym") or 12)
    return [_month_end(int(y), fym) if isinstance(y, (int, float)) else None for y in (rec.get("yl") or [])[:6]][::-1]


def run_tests_tv(rec, scan, sector):
    """the six tests TradingView's statements support; the rest are 'n' (they need the filings). Same thresholds as US."""
    out, usd = {}, (rec.get("usd") or 1.0)

    def put(tid, st, now, then, gap, note):
        out[tid] = [st, rnd(now, 2 if (now is not None and abs(now) < 10) else 1),
                    rnd(then, 2 if (then is not None and abs(then) < 10) else 1), rnd(gap), note]

    rev, rev0, rb = _tv_pt(rec, "rev")
    g_rev = pct(rev, rev0)
    rev_t, _, _ = _tv_win(rec, "rev")
    since = "at the last annual report"

    # receivables / inventory: TradingView's turnover (12-month sales ÷ receivables, cost ÷ inventory), now vs the last FY
    for tid, a, b, lim, word in (("rec", "receivables_turnover_fq", "receivables_turnover_fy", (20, 10), "Receivable"),
                                 ("inv", "invent_turnover_current", "invent_turnover_fy", (30, 15), "Inventory")):
        t1, t0 = _num(scan.get(a)), _num(scan.get(b))
        if t1 and t0 and t1 > 0 and t0 > 0 and 365 / t1 < 1500 and 365 / t0 < 1500:
            dy, dy0 = 365 / t1, 365 / t0
            dd, rel = dy - dy0, dy / dy0 - 1
            st = "r" if dd >= lim[0] and rel >= 0.3 else "a" if dd >= lim[1] and rel >= 0.15 else "g"
            put(tid, st, dy, dy0, None, f"{word} days {F(dy)} vs {F(dy0)} {since} (TradingView turnover)")
        else:
            put(tid, "n", None, None, None, f"{word} turnover not reported, or too small to matter")

    # cash vs profit (12 months)
    ni_t, _, _ = _tv_win(rec, "ni")
    oc_t, oc_t0, _ = _tv_win(rec, "ocf")
    ta, ta0, _ = _tv_pt(rec, "ta")
    if ni_t is not None and oc_t is not None and ni_t > 0:
        conv = oc_t / ni_t
        accr = (ni_t - oc_t) / ((ta + ta0) / 2) * 100 if ta and ta0 else None
        ac = f"; accruals {F(accr)}% of assets" if accr is not None else ""
        put("cash", st_cash(conv, accr), conv, None, None, f"12-month operating cash = {F(conv, '.2f')}× net income{ac}")
    elif ni_t is not None and ni_t <= 0:
        put("cash", "n", None, None, None, "Loss-making over 12 months: no profit to convert")
    else:
        put("cash", "n", None, None, None, "Cash flow or net income missing")

    # profit lags sales — gross profit on the same basis as sales
    gp, gp0, gb = _tv_pt(rec, "gp")
    if g_rev is not None and gp is not None and gp0 and gp0 > 0 and gb == rb and rev and rev > 0 and rev0:
        ggp = pct(gp, gp0)
        m1, m0 = gp / rev * 100, gp0 / rev0 * 100
        put("mgn", st_mgn(g_rev, ggp), m1, m0, ggp - g_rev,
            f"Gross margin {F(m1, '.1f')}% vs {F(m0, '.1f')}%; gross profit {F(ggp, '+.0f')}% vs sales {F(g_rev, '+.0f')}%")
    else:
        put("mgn", "n", None, None, None, "Gross profit not reported for both periods")

    # capex funding — borrowings only (TradingView total debt); leases are not in the statement data
    cx_t, cx_t0, _ = _tv_win(rec, "capex")
    if cx_t is not None and oc_t is not None and rev_t and rev_t > 0 and cx_t / rev_t >= 0.05:
        cover = oc_t / cx_t if cx_t > 0 else None
        cover0 = oc_t0 / cx_t0 if cx_t0 and oc_t0 is not None else None
        db, db0, _ = _tv_pt(rec, "debt")
        bor = db - db0 if db is not None and db0 is not None else None
        b_txt = f"; debt {'+' if bor >= 0 else '−'}${F(abs(bor) / usd / 1e9, '.1f')}B in a year" if bor is not None else ""
        put("capx", st_capx(cover, bor, cx_t - oc_t, cx_t), cover, cover0, (bor / cx_t * 100) if bor is not None else None,
            f"12-month capex ${F(cx_t / usd / 1e9, '.1f')}B = {F(cx_t / rev_t * 100)}% of sales; operating cash covers {F(cover, '.2f')}× of it{b_txt}")
    elif cx_t is not None and rev_t and rev_t > 0:
        put("capx", "n", None, None, None, f"Light capex: {F(cx_t / rev_t * 100)}% of 12-month sales")
    else:
        put("capx", "n", None, None, None, "Capex or operating cash missing")

    # goodwill: level only (TradingView has no goodwill history)
    gwv, tav = _num(scan.get("goodwill_fq")), _num(scan.get("total_assets_fq"))
    if gwv and tav and gwv > 0 and tav > 0:
        share = gwv / tav * 100
        put("gw", "a" if share >= 60 else "g", share, None, None, f"Goodwill = {F(share)}% of assets (latest quarter; no history in TradingView)")
    else:
        put("gw", "n", None, None, None, "No goodwill reported")
    for tid in TV_ONLY_TESTS:
        put(tid, "n", None, None, None, NO_FILINGS)

    ends = [e for e in tv_periods(rec, rb or "y") if e]
    k = 4 if rb == "q" else 1
    ctx = {"end": ends[-1] if ends else None, "yago": ends[-1 - k] if len(ends) > k else None, "g_rev": rnd(g_rev),
           "rev_ttm": rev_t / usd if rev_t else None, "src": "tv", "basis": rb}
    return out, ctx, ends


def tv_detail_series(rec, basis, n):
    """the page's chart series in US$ millions, oldest → newest, aligned to tv_periods()"""
    usd = rec.get("usd") or 1.0
    q = {}
    for k in ("rev", "cogs", "ni", "ocf", "capex", "debt", "ta"):
        vals = _tv_series(rec, k, "q" if basis == "q" else "y")[:n][::-1]
        q[k] = [None if x is None else round(x / usd / 1e6, 1) for x in vals]
    return q


# ------------------------------------------------------------------ Taiwan filings (2026-11-28): MOPS quarterly reports
TW_BS = {"ar": ("1170", "1180", "1150", "1160"), "ca": ("1140",), "inv": ("130X",), "ap": ("2170", "2180", "2150", "2160"),
         "cl": ("2130", "2527"), "ta": ("1XXX",), "eq": ("3XXX",), "oll": ("2280", "2580")}


def tw_series(rep_, rec):
    """(ends, ser, tvq) in US$ for run_tests(): the report's balance-sheet dates (a year ago · last year end · now),
    balances from the filing, quarterly sales / cost from the filing where it has them, flows and debt from TradingView"""
    usd = rec.get("usd") or 1.0
    bs = rep_.get("bs") or {}
    dates, rows = bs.get("dates") or [], bs.get("rows") or {}
    cols = [(k, dte) for k, dte in enumerate(dates) if dte]
    if len(cols) < 2:
        return None, None, None
    tvq = {ym: {k: (v / usd if isinstance(v, (int, float)) else v) for k, v in q.items()} for ym, q in tv_quarters(rec).items()}
    order = sorted(cols, key=lambda c: c[1])
    ends = [dte for _, dte in order]
    ser = {k: [] for k in SERIES + ["fr"]}
    isr = (rep_.get("is") or {})
    idates, irows = isr.get("dates") or [], isr.get("rows") or {}

    def bal(codes, k):
        vals = [(rows.get(c) or [None] * 9)[k] if k < len(rows.get(c) or []) else None for c in codes]
        vals = [v for v in vals if v is not None]
        return sum(vals) / usd if vals else None
    gw_code = "1805" if any(v is not None for v in rows.get("1805") or []) else "1780"
    lease_recv = rep_.get("lease_recv") or []
    for k, dte in order:
        tv = tv_at(tvq, d(dte)) or {}
        for key in ("rev", "cogs", "ni", "ocf", "capex", "debt"):
            ser[key].append(tv.get(key))
        # the filing's own quarter (income-statement column 0 = this quarter, 1 = the same quarter a year earlier)
        for ci in (0, 1):
            if ci < len(idates) and idates[ci] == dte and ci < 2 and len(idates) >= 4:
                r_, c_ = (irows.get("4000") or [None] * 4)[ci], (irows.get("5000") or [None] * 4)[ci]
                if r_ is not None:
                    ser["rev"][-1] = r_ / usd
                    ser["cogs"][-1] = c_ / usd if c_ is not None else ser["cogs"][-1]
        for key, codes in TW_BS.items():
            ser[key].append(bal(codes, k))
        ser["gw"].append(bal((gw_code,), k))
        ser["ia"].append(None)
        lr = lease_recv[k] if k < len(lease_recv) else None
        ser["fr"].append(lr / usd if lr else None)
        for key in ("frc", "frn", "frt", "rpo", "alw", "sfp", "po", "gua", "fll"):
            ser[key].append(None)
    return ends, ser, tvq


def run_tests_tw(rep_, rec, sector):
    ends, ser, tvq = tw_series(rep_, rec)
    if not ends:
        return None, None, None, None
    tests, ctx = run_tests(ends, ser, tvq, sector)
    for tid in ("obs", "alw"):
        tests[tid] = ["n", None, None, None, "Not on the face of the statements (notes only)"]
    if tests.get("gw") and tests["gw"][0] != "n":
        tests["gw"][4] = tests["gw"][4].replace("Goodwill + intangibles", "Intangibles incl. goodwill").replace("; goodwill", "; intangibles")
    ctx.update({"src": "mops", "season": rep_.get("season")})
    return tests, ctx, ends, ser


# ------------------------------------------------------------------ build
def load_universe(regions=("United States",)):
    rows = json.loads(ROTATION.read_text())
    rows = rows.get("rows", rows) if isinstance(rows, dict) else rows
    return {r["symbol"]: r for r in rows if r.get("symbol") and (r.get("region") or "United States") in regions}


def build(offline=False, only=None):
    if not offline and not os.environ.get("SEC_CONTACT"):
        print("gaps: SEC_CONTACT not set — offline (cache only)", file=sys.stderr)
        offline = True
    edgar = Edgar(cache_dir=CACHE, offline=offline)
    try:
        cik_of = load_cik_map(edgar)
    except (EdgarBlocked, RuntimeError) as e:
        print(f"gaps: no ticker map ({e})", file=sys.stderr)
        return 2
    uni = load_universe()
    inst = fetch_instants(edgar, offline)
    fin = load_fin(list(uni))
    cols = ["s", "n", "sec", "mc", "v", "r", "a", "end", "g_rev"] + TEST_IDS + ["rec_gap", "inv_gap", "vfin_v", "cash_v", "gw_v", "obs_v", "rpo_x", "capx_v", "mkt"]
    rows, buckets, skipped, fin_skip = [], {}, {"no_cik": 0, "no_sec": 0, "no_tv": 0, "thin": 0, "financials": 0}, []
    for sym, u in sorted(uni.items()):
        if only and sym not in only:
            continue
        if (u.get("sector_raw") or u.get("sector")) in SKIP_SECTORS:
            skipped["financials"] += 1
            fin_skip.append(sym)
            continue
        cik = cik_of.get(norm_us(sym))
        if not cik:
            skipped["no_cik"] += 1
            continue
        rec = fin.get(sym)
        if not rec:
            skipped["no_tv"] += 1
            continue
        tvq = tv_quarters(rec)
        ends, ser = company_series(cik, inst, tvq)
        if len(ends) < 2:
            skipped["no_sec"] += 1
            continue
        tests, ctx = run_tests(ends, ser, tvq, u.get("sector_raw") or u.get("sector"))
        v, r, a, n_ok = verdict(tests)
        if v == "thin":
            skipped["thin"] += 1
            continue
        rpo = ser["rpo"][-1]
        rpo_x = rnd(rpo / ctx["rev_ttm"], 2) if rpo and ctx.get("rev_ttm") else None
        t = {k: tests[k] for k in TEST_IDS}
        rows.append([sym, u.get("name"), u.get("sector_raw") or u.get("sector"), rnd((u.get("mcap") or 0) / 1e9, 1), v, r, a,
                     ctx["end"], ctx["g_rev"]] + [t[k][0] for k in TEST_IDS] +
                    [t["rec"][3], t["inv"][3], t["vfin"][1], t["cash"][1], t["gw"][1], t["obs"][1], rpo_x, t["capx"][1], "US"])
        detail = {"cik": cik, "v": v, "r": r, "a": a, "ctx": ctx, "t": t, "e": ends,
                  "q": {k: [None if x is None else round(x / 1e6, 1) for x in ser[k]] for k in
                        ("rev", "cogs", "ni", "ocf", "capex", "debt", "ar", "ca", "inv", "fr", "ap", "gw", "ia", "ta", "cl", "rpo", "sfp", "po", "alw", "oll", "fll")}}
        buckets.setdefault(bucket_of(sym), {})[sym] = detail
    # ---- Korea, Taiwan, Japan, Hong Kong: TradingView statements + turnover (no SEC)
    asia = load_universe(tuple(ASIA))
    if only:
        asia = {s: u for s, u in asia.items() if s in only}
    scan = tv_scan_asia(fetch=not getattr(build, "no_tv", False)) if asia else {}
    fin_a = load_fin(list(asia))
    try:
        import mops_tw as mops                           # noqa: E402 — Taiwan filings cache (pipeline/mops_tw.py)
    except ImportError:
        mops = None
    by_mkt = {}
    for sym, u in sorted(asia.items()):
        mkt = u.get("region")
        if (u.get("sector_raw") or u.get("sector")) in SKIP_SECTORS:
            skipped["financials"] += 1
            fin_skip.append(sym)
            continue
        rec = fin_a.get(sym)
        if not rec:
            skipped["no_tv"] += 1
            continue
        tw = mops.latest_cached(sym) if mkt == "Taiwan" and mops else None
        ser = None
        if tw:
            tests, ctx, ends, ser = run_tests_tw(tw, rec, u.get("sector_raw") or u.get("sector"))
        if not tw or not tests:
            tests, ctx, ends = run_tests_tv(rec, scan.get(sym) or {}, u.get("sector_raw") or u.get("sector"))
            ser = None
        v, r, a, n_ok = verdict(tests)
        if v == "thin" or not ends:
            skipped["thin"] += 1
            continue
        ctx["mkt"] = mkt
        t = {k: tests[k] for k in TEST_IDS}
        rows.append([sym, u.get("name"), u.get("sector_raw") or u.get("sector"), rnd((u.get("mcap") or 0) / 1e9, 1), v, r, a,
                     ctx["end"], ctx["g_rev"]] + [t[k][0] for k in TEST_IDS] +
                    [t["rec"][3], t["inv"][3], t["vfin"][1], t["cash"][1], t["gw"][1], None, None, t["capx"][1], mkt])
        n = len(ends)
        q = ({k: [None if x is None else round(x / 1e6, 1) for x in ser[k]] for k in
              ("rev", "cogs", "ni", "ocf", "capex", "debt", "ar", "ca", "inv", "fr", "ap", "gw", "ia", "ta", "cl", "oll")}
             if ser else tv_detail_series(rec, ctx.get("basis") or "y", n))
        buckets.setdefault(bucket_of(sym), {})[sym] = {"v": v, "r": r, "a": a, "ctx": ctx, "t": t, "e": ends, "q": q}
        if ser:
            by_mkt["Taiwan filings"] = by_mkt.get("Taiwan filings", 0) + 1
        by_mkt[mkt] = by_mkt.get(mkt, 0) + 1
    if only:
        for s in only:
            b = buckets.get(bucket_of(s), {}).get(s)
            print(json.dumps(b, indent=1) if b else f"{s}: no row")
        return 0
    counts = {k: sum(1 for r in rows if r[4] == k) for k in VERDICTS}
    # "offline" tells the page the data is INCOMPLETE (the balance-sheet frames were never pulled), not merely that this
    # run made no requests: a cache-only rebuild after a full pull is complete. Inventory is the canary concept.
    inv_i = cols.index("inv")
    partial = sum(1 for r in rows if r[inv_i] != "n") < 100
    idx = {"as_of": dt.date.today().isoformat(), "n": len(rows), "counts": counts, "skipped": skipped,
           "offline": partial, "fetched": not offline, "buckets": N_BUCKETS, "fin": fin_skip, "verdicts": VERDICTS,
           "tests": [{"id": i, "label": lab, "why": why} for i, lab, why in TESTS],
           "src": "US: SEC XBRL frames (10-Q/10-K balance sheets, us-gaap) + TradingView quarterly statements · "
                  "Taiwan: MOPS quarterly reports (TW-IFRS) + TradingView, 10 of 12 tests · "
                  "Korea, Japan, Hong Kong: TradingView statements and turnover (6 of 12 tests)",
           "markets": dict(by_mkt, US=sum(1 for r in rows if r[-1] == "US")),
           "cols": cols, "rows": rows}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "b").mkdir(exist_ok=True)
    atomic_write_json(OUT / "index.json", idx)
    for b in range(N_BUCKETS):
        atomic_write_json(OUT / "b" / f"{b:02x}.json", buckets.get(f"{b:02x}", {}))
    print(f"gaps: {len(rows)} companies · {counts} · skipped {skipped} · fetched={not offline} · partial={partial}")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--offline", action="store_true", help="cache only, no SEC requests")
    ap.add_argument("--sym", help="comma list: print these companies' detail, write nothing")
    ap.add_argument("--no-tv", action="store_true", help="Asian markets from the cached TradingView scan only")
    a = ap.parse_args()
    build.no_tv = a.no_tv
    return build(a.offline, set(a.sym.split(",")) if a.sym else None)


if __name__ == "__main__":
    sys.exit(main())
