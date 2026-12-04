#!/usr/bin/env python3
"""◇ Models — every buildable company-valuation model, run on every name.

WHAT THIS IS, AND WHAT IT IS NOT. ◆ Capital is the audited reverse-DCF engine
and stays the single source of truth for WACC, ROIC, the implied exit multiple
and the Hurdle. This file does NOT re-derive any of those. It imports the exact
DCF machinery out of `fetch_valuation` (`forward_ev`, `_fade_path`,
`terminal_value`, `terminal_g`) so a forward DCF run here can never drift from
the reverse solve shown there, and it copies `implied_x` / `req_cagr` /
`hurdle` straight off the tape as reference fields.

What it adds is the COMPARISON surface: eighteen other ways to put a value on a
share, each run on all 10,619 names across 20 markets, each routed to the
business types where VALUATION_MODEL_ASSESSMENT.md (2026-08-23, full-sample US,
8 years) actually measured it working. Every route carries the measured
information coefficient and t-stat that justified it, and every row carries the
evidence tier so the face can render a verdict only where one was earned.

DATA. TradingView's scanner (flat subscription, one POST per market) plus the
two JSON tapes this dashboard already writes — `web/data/valuation.json` and
`web/data/fundamentals.json`. Nothing else. No Yahoo, no per-use-billed feed.

OUTPUT. `web/data/valuation_models.json`, contract in valuation-models/STATE.md.

USAGE
    python3 pipeline/engine_valuation_models.py            # cached pull if < 12h
    python3 pipeline/engine_valuation_models.py --refresh  # force the scanner
    python3 pipeline/engine_valuation_models.py --markets US,India
"""
from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config                                              # noqa: E402
import markets                                             # noqa: E402
# THE WHOLE POINT OF THE IMPORT. These four are the Capital engine's own DCF.
# Re-implementing them here would mean two copies of a fade schedule that agree
# until the first edit; then ◇ Models and ◆ Capital quietly disagree about the
# same company and neither number can be defended.
from fetch_valuation import (CTX, MASK_SECTORS, PROJ_YEARS,      # noqa: E402
                             FADE_CAP, FADE_FLOOR,
                             forward_ev, terminal_g)
from fetch_fundamentals import (_local_per_usd, joins, market_floor_usd,  # noqa: E402
                                norm_us, fresh_cap, CAP_LAG)

OUT = Path(os.environ.get("VALUATION_MODELS_OUT",
                          str(config.WEB_DATA_DIR / "valuation_models.json")))
RAW = config.DATA_DIR / "valuation_models_raw.json"
RAW_MAX_AGE_H = 12
VAL_JSON = config.WEB_DATA_DIR / "valuation.json"
FUND_JSON = config.WEB_DATA_DIR / "fundamentals.json"

MIN_PEER_N = 8           # names needed before a sector x market median is used
HIST_KEEP = 8            # fiscal-history array entries kept in the raw cache
UP_CLIP = (-95.0, 500.0)  # store bound on upside %, so one absurd row cannot
#                          blow up the JSON or a chart axis. Medians unaffected.

# ------------------------------------------------------------------ scanner
# Probed live against the america endpoint on 2026-09-02 with a 5-symbol
# request: every column below was accepted and returned. `ppe_total_net_fq` was
# accepted but came back null on all five, so it is pulled and reported rather
# than trusted. Anything the endpoint rejects at run time is dropped by
# `_probe_cols` and named in the log.
COLS_WANT = [
    "name", "close", "market_cap_basic", "enterprise_value_current",
    # For fetch_fundamentals.fresh_cap(): the share count and the three closes
    # before `close`, which say which close TradingView struck the cap on.
    "total_shares_outstanding", "close[1]", "close[2]", "close[3]",
    "sector", "industry",
    "total_revenue_ttm", "ebitda_ttm", "ebit_ttm", "net_income_ttm",
    "gross_profit_ttm", "gross_profit_fy",
    "earnings_per_share_diluted_ttm", "earnings_per_share_diluted_fy_h",
    "ebitda_fy_h",
    "book_value_per_share_fq", "book_value_per_share_fy",
    "book_tangible_per_share_fq", "book_tangible_per_share_fy",
    "return_on_tang_equity_fy", "return_on_equity", "price_book_fq",
    "dividends_yield_current", "dps_common_stock_prim_issue_fy",
    "dividend_payout_ratio_ttm",
    "total_current_assets_fq", "total_current_assets_fy",
    "total_liabilities_fq", "total_liabilities_fy",
    "total_equity_fq", "total_equity_fy",
    "ppe_total_net_fq",
    "cash_f_operating_activities_ttm", "cash_f_operating_activities_fy",
    "free_cash_flow_ttm", "free_cash_flow_fy",
    "cash_n_short_term_invest_fq", "total_debt", "total_debt_fy",
    "total_shares_outstanding_fundamental",
    "dps_common_stock_prim_issue_fy_h",
]
ARRAY_COLS = {"earnings_per_share_diluted_fy_h", "ebitda_fy_h",
              "dps_common_stock_prim_issue_fy_h"}


def _post(url, body, timeout=90):
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json", "User-Agent": "Mozilla/5.0",
        "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return json.loads(raw)


def _probe_cols(cols):
    """Drop any column the endpoint rejects, and say which.

    The scanner answers an unknown column with a 400 for the WHOLE request, so
    one bad name silently costs every field. Probe the block first; only if it
    fails pay for the per-column bisect."""
    body = json.dumps({
        "columns": cols, "range": [0, 3], "markets": ["america"],
        "filter": [{"left": "market_cap_basic", "operation": "egreater",
                    "right": 5e10}],
    }).encode()
    try:
        _post("https://scanner.tradingview.com/america/scan", body, timeout=60)
        return list(cols), []
    except Exception as e:                                   # noqa: BLE001
        print(f"  probe: block rejected ({type(e).__name__}) — bisecting")
    good, bad = [], []
    for c in cols:
        b = json.dumps({"columns": ["close", c], "range": [0, 2],
                        "markets": ["america"],
                        "filter": [{"left": "market_cap_basic",
                                    "operation": "egreater", "right": 5e10}]}).encode()
        try:
            _post("https://scanner.tradingview.com/america/scan", b, timeout=40)
            good.append(c)
        except Exception as e:                               # noqa: BLE001
            bad.append(f"{c} ({type(e).__name__})")
        time.sleep(0.3)
    return good, bad


def scan(mkey, cols):
    """One POST per market — the same request shape `fetch_valuation.scan` uses,
    down to the per-market cap floor in the LISTING currency (a shared $300M
    literal would mean $2M in Tokyo)."""
    m = markets.MARKETS[mkey]
    filt = [
        {"left": "market_cap_basic", "operation": "egreater",
         "right": market_floor_usd(mkey) * _local_per_usd(mkey)},
        {"left": "type", "operation": "in_range", "right": ["stock", "dr"]},
    ]
    if m["exchanges"]:
        filt.append({"left": "exchange", "operation": "in_range",
                     "right": m["exchanges"]})
    body = json.dumps({
        "columns": cols, "filter": filt, "range": [0, 9000],
        "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
        "markets": [m["scan"]],
    }).encode()
    url = f"https://scanner.tradingview.com/{m['scan']}/scan"
    for attempt in range(4):
        try:
            data = _post(url, body).get("data", [])
            if len(data) < 30:
                raise RuntimeError(f"only {len(data)} rows — throttled")
            return data
        except Exception as e:                               # noqa: BLE001
            if attempt == 3:
                raise
            wait = 15 * (attempt + 1)
            print(f"    {type(e).__name__} ({e}) — retry {attempt + 2}/4 in {wait}s")
            time.sleep(wait)
    return []


def pull(mkeys, refresh=False, tape_as_of=None):
    """Raw scanner rows for every market, cached to data/valuation_models_raw.json.

    Re-runs inside 12 hours skip the network entirely — twenty POSTs for a
    fiscal-year EPS array that changes once a quarter is not a good trade.

    THE SECOND CONDITION IS THE LOAD-BEARING ONE. `close` comes out of this
    cache and every upside on the face is fv/close - 1, so a cache that
    outlives the session it was pulled in would price yesterday's tape against
    today's fair values. The cache is therefore also invalidated whenever
    valuation.json has moved on to a new session, whatever the clock says."""
    if RAW.exists() and not refresh:
        try:
            cached = json.loads(RAW.read_text())
            age = (time.time() - float(cached.get("ts", 0))) / 3600
            if tape_as_of and cached.get("as_of") != tape_as_of:
                print(f"  raw cache is {cached.get('as_of')}, tape is {tape_as_of}"
                      f" — refetching")
            elif "close[1]" not in (cached.get("cols") or []):
                # a cache from before fresh_cap (2026-10-28) cannot move the cap
                print("  raw cache lacks the prior closes — refetching")
            elif age < RAW_MAX_AGE_H and set(mkeys) <= set(cached.get("markets", {})):
                print(f"  raw cache {age:.1f}h old — reusing "
                      f"({sum(len(v['data']) for v in cached['markets'].values())} rows)")
                return cached
        except Exception as e:                               # noqa: BLE001
            print(f"  raw cache unreadable ({e}) — refetching")

    cols, rejected = _probe_cols(COLS_WANT)
    if rejected:
        print(f"  scanner REJECTED {len(rejected)}: {', '.join(rejected)}")
    out = {"ts": time.time(),
           "as_of": tape_as_of or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
           "cols": cols, "rejected": rejected, "markets": {}}
    for i, mkey in enumerate(mkeys):
        print(f"  {mkey}…", end=" ", flush=True)
        try:
            data = scan(mkey, cols)
        except Exception as e:                               # noqa: BLE001
            print(f"FAILED ({type(e).__name__}: {e}) — market skipped")
            out["markets"][mkey] = {"tv": [], "data": []}
            continue
        # Fiscal-history arrays are up to 20 entries; nothing here reads past 7.
        trim = [j for j, c in enumerate(cols) if c in ARRAY_COLS]
        rows = []
        for d in data:
            v = list(d["d"])
            for j in trim:
                if isinstance(v[j], list):
                    v[j] = v[j][:HIST_KEEP]
            rows.append(v)
        out["markets"][mkey] = {"tv": [d["s"] for d in data], "data": rows}
        print(f"{len(rows)} rows")
        if i < len(mkeys) - 1:
            time.sleep(8)                    # stay under the throttle threshold
    RAW.parent.mkdir(parents=True, exist_ok=True)
    RAW.write_text(json.dumps(out))
    return out


# ------------------------------------------------------------------- routes
# TradingView's industry taxonomy, plus the GICS sub-industry strings that
# arrive on index-membership names (universe.csv carries BOTH — see
# sector_overrides.py for why). Anything unmatched falls through to the GICS-11
# sector, and the unmatched INDUSTRY strings inside Financials / Real Estate are
# printed at the end of the run so this table can be extended from evidence.
IND_ROUTE = {}
for _r, _names in {
    "bank": ["Regional Banks", "Major Banks", "Savings Banks", "Banks - Regional",
             "Banks - Diversified", "Diversified Banks"],
    "lender": ["Finance/Rental/Leasing", "Consumer Finance", "Credit Services"],
    "insurer": ["Property/Casualty Insurance", "Multi-Line Insurance",
                "Multi-line Insurance", "Life/Health Insurance",
                "Specialty Insurance", "Insurance Brokers/Services",
                "Insurance - Life", "Property & Casualty Insurance",
                "Insurance Brokers", "Insurance - Property & Casualty",
                "Life & Health Insurance", "Reinsurance"],
    "assetmgr": ["Investment Managers", "Investment Banks/Brokers",
                 "Asset Management & Custody Banks", "Capital Markets",
                 "Asset Management", "Investment Banking & Brokerage",
                 "Financial Exchanges & Data", "Financial Data & Stock Exchanges",
                 "Financial Publishing/Services",
                 "Transaction & Payment Processing Services"],
    "bdc": ["Financial Conglomerates", "Multi-Sector Holdings"],
    "reit": ["Real Estate Investment Trusts", "Multi-Family Residential REITs",
             "Retail REITs", "Telecom Tower REITs", "Health Care REITs",
             "Data Center REITs", "Office REITs", "Self-Storage REITs",
             "Hotel & Resort REITs", "Timber REITs", "REIT - Retail",
             "Other Specialized REITs", "Industrial REITs",
             "Single-Family Residential REITs"],
    "developer": ["Real Estate Development", "Real Estate - Development",
                  "Real Estate Services", "Real Estate - Diversified"],
}.items():
    for _n in _names:
        IND_ROUTE[_n] = _r

SEC_ROUTE = {
    "Utilities": "utility", "Consumer Staples": "staples", "Energy": "energy",
    "Health Care": "health", "Industrials": "industrial",
    "Consumer Discretionary": "consdisc", "Communication Services": "comm",
    "Information Technology": "it", "Materials": "materials",
    "Financials": "assetmgr", "Real Estate": "developer",
}
BIOTECH_IND = {"Biotechnology", "Pharmaceuticals: Major", "Pharmaceuticals: Other",
               "Pharmaceuticals: Generic", "Pharmaceuticals",
               "Drug Manufacturers - Specialty & Generic",
               "Drug Manufacturers - General", "Biotechnology & Pharmaceuticals"}
FIN_ROUTES = {"bank", "bdc", "spac", "insurer", "assetmgr", "lender", "reit"}
# Routes whose ranked model is a two-leg composite (the split test scores the
# "pair" cell for these). Order matters only for the auto-model chip.
PAIRS = {"bank": ("ptbv", "pe_n7"), "utility": ("ddm", "cca_ebitda_n5"),
         "staples": ("ddm", "cca_gp"), "energy": ("ddm", "cca_cfo")}

# (primary, secondary, tertiary, reason, evidence). Every t-stat is lifted from
# VALUATION_MODEL_ASSESSMENT.md §5 / §7 — none of them is a preference.
ROUTES = {
    "bank": (["ptbv", "pe_n7"], [], "Spread lenders: book value is the binding "
             "constraint, so warranted P/TBV and normalised P/E are scored as a pair.",
             {"sector": "Financials / banks", "ic": 0.246, "t": 3.41, "q5q1": 12.5}),
    "bdc": (["pnav"], [], "BDCs and closed-end funds mark their own book — price "
            "to NAV is the only multiple that means anything; almost none have "
            "five years of EPS.",
            {"sector": "Financials / BDCs", "ic": None, "t": None, "q5q1": None}),
    "spac": ([], [], "Blank-cheque shell with no operating business — every model "
             "here would be arithmetic on a trust account.",
             {"sector": "Financials / SPACs", "ic": None, "t": None, "q5q1": None}),
    "insurer": (["cca_cfo"], ["ptbv"], "Underwriting plus float investing: cash "
                "from operations ranks insurers, book only measures 0.037-0.042.",
                {"sector": "Financials / insurance", "ic": 0.129, "t": 3.28, "q5q1": None}),
    "assetmgr": (["cca_pe"], ["dcf_fv"], "Fee businesses with real free cash flow "
                 "— earnings yield ranks them, but only weakly.",
                 {"sector": "Financials / asset managers", "ic": 0.106, "t": 1.11,
                  "q5q1": None}),
    "lender": (["graham"], ["ptbv"], "Spread lenders on hard assets — the Graham "
               "formula on trailing EPS is the strongest financial result after banks.",
               {"sector": "Financials / leasing & consumer finance", "ic": 0.172,
                "t": 2.27, "q5q1": 24.8}),
    "reit": (["rim"], ["ddm"], "P/AFFO is not buildable (FFO is a Nareit non-GAAP "
             "measure no feed serves); what a REIT's book earns against what the "
             "market pays for it does rank.",
             {"sector": "Real Estate", "ic": 0.102, "t": 2.37, "q5q1": None}),
    "developer": (["cca_ebitda"], [], "Developers are operating companies with "
                  "project debt and inventory, not spread lenders — EV/EBITDA "
                  "applies. Not separately measured.",
                  {"sector": "Real Estate / developers", "ic": None, "t": None,
                   "q5q1": None}),
    "utility": (["ddm", "cca_ebitda_n5"], [], "Regulated returns and a dividend that "
                "is the point of owning it; normalised EV/EBITDA carries the rate base.",
                {"sector": "Utilities", "ic": 0.209, "t": 3.29, "q5q1": 14.7}),
    "staples": (["ddm", "cca_gp"], [], "Gross profit is the durable line in a staples "
                "business — the yield + EV/GP pair posts the highest t in the study.",
                {"sector": "Consumer Staples", "ic": 0.183, "t": 3.70, "q5q1": 14.3}),
    "energy": (["ddm", "cca_cfo"], ["dcf_fv"], "Reserve NAV needs 1P/2P data no feed "
               "carries; P/CFO (a DACF proxy) plus the yield is what is available "
               "and it measures better than book.",
               {"sector": "Energy", "ic": 0.174, "t": 1.66, "q5q1": 14.4}),
    "health": (["cca_gp"], ["cca_sales"], "EV/Gross Profit edges EV/Sales; both sit "
               "just inside noise.",
               {"sector": "Health Care", "ic": 0.108, "t": 1.30, "q5q1": None}),
    "biotech_loss": ([], [], "746 company-years, best IC 0.074 at t 1.09 — nothing "
                     "ranks loss-making biotech. P/TBV's +35pp Q5-Q1 on an IC of "
                     "0.028 is a tail effect, so it ships as a below-net-cash FLAG "
                     "and no ranked column.",
                     {"sector": "Health Care / loss-making biotech", "ic": 0.028,
                      "t": 1.09, "q5q1": 35.0}),
    "industrial": (["dcf_fv"], ["cca_gp"], "Keep the reverse DCF as primary; "
                   "mid-cycle P/E was rejected at t 0.13 with Q5-Q1 -17.7pp.",
                   {"sector": "Industrials", "ic": 0.074, "t": 1.61, "q5q1": None}),
    "consdisc": (["dcf_fv"], ["graham"], "Keep the DCF; Graham on TRAILING EPS adds "
                 "a real second read (the normalised version is worse, 0.095).",
                 {"sector": "Consumer Discretionary", "ic": 0.103, "t": 2.32, "q5q1": 7.8}),
    "comm": (["dcf_fv"], ["ddm"], "DDM among payers only — zero-filling non-payers "
             "turns the IC negative (-0.016).",
             {"sector": "Communication Services", "ic": 0.125, "t": 1.95, "q5q1": 23.5}),
    "it": (["dcf_fv"], ["cca_sales", "cca_cfo"], "Nothing clears t 1.7; best pair "
           "0.069 at t 0.90. The honest answer is no measured edge — the multiples "
           "render as context, not as a verdict.",
           {"sector": "Information Technology", "ic": 0.069, "t": 0.90, "q5q1": None}),
    "materials": (["dcf_fv"], ["cca_ebitda_n5"], "Every model tested is inside noise "
                  "(best 0.048 at t 0.71). Context only.",
                  {"sector": "Materials", "ic": 0.048, "t": 0.71, "q5q1": None}),
}


# The one short sentence that goes on the ROW. The long argument stays in
# ROUTES[...][2] and is served once, under `routes`, rather than 10,619 times.
SHORT_WHY = {
    "bank": "Bank: book value binds, so P/TBV and normalised P/E score as a pair.",
    "bdc": "BDC/closed-end: marks its own book, so price to NAV is the model.",
    "spac": "Blank-cheque shell — no operating business to value.",
    "insurer": "Insurer: cash from operations ranks it; book barely measures.",
    "assetmgr": "Fee business: earnings yield, weakly measured.",
    "lender": "Spread lender on hard assets — Graham on trailing EPS.",
    "reit": "REIT: P/AFFO is not buildable; what the book earns does rank.",
    "developer": "Property developer — an operating company, so EV/EBITDA applies.",
    "utility": "Regulated utility: yield + 5y-normalised EV/EBITDA scored as a pair.",
    "staples": "Staples: yield + EV/gross profit scored as a pair.",
    "energy": "Energy: reserve NAV is not buildable; yield + P/CFO scored as a pair.",
    "health": "Health care: EV/gross profit, just inside noise.",
    "biotech_loss": "Loss-making biotech — nothing ranks it; below-net-cash flag only.",
    "industrial": "Industrial: keep the DCF; mid-cycle P/E was measured and rejected.",
    "consdisc": "Consumer discretionary: DCF, with Graham on trailing EPS behind it.",
    "comm": "Communication services: DCF, plus DDM among real payers.",
    "it": "Software/hardware: no model beat the DCF — multiples are context only.",
    "materials": "Materials: every model tested sits inside noise — context only.",
}
CYCLICAL_WHY = ("Cyclical: trailing cash flow is a cycle position, so normalised "
                "5y EV/EBITDA leads instead of the DCF.")

# ============================================================== lenses (v2)
# Every model INVERTED. A fair value answers "what is it worth" with a number
# nobody can argue with and nobody can act on; a LENS answers "what is the
# price already assuming, and what is the business actually delivering" — and
# the gap between the two is the HURDLE, in the same sign convention ◆ Capital
# uses: POSITIVE = the price needs more than is being delivered = Demanding.
LENSES = [
    {"id": "D", "name": "Dividend", "short": "Div",
     "question": "What dividend growth is the price paying for, and what has "
                 "actually been paid?",
     "hurdle": "div_hurdle",
     "cols": ["ddm_g_impl", "dps_g5", "div_hurdle", "g_sust", "div_fund_gap",
              "div_yield", "dps_g_basis"]},
    {"id": "B", "name": "Book", "short": "Book",
     "question": "What return on book does the price assume, and what does the "
                 "book actually earn?",
     "hurdle": "roe_hurdle",
     "cols": ["roe_impl", "roe_act", "rote_impl", "rote_act", "roe_hurdle",
              "pb", "ptbv", "book_basis"]},
    {"id": "C", "name": "Cycle", "short": "Cycle",
     "question": "Where in its cycle is it, and what does the price pay against "
                 "mid-cycle earnings?",
     "hurdle": "norm_prem",
     "cols": ["cycle_pos", "pe_norm", "peer_pe", "norm_prem", "eps_n7",
              "ebitda_n5", "ev_ebitda_n5", "peer_ebitda_n5", "n5_prem",
              "cycle_basis"]},
    {"id": "P", "name": "Peers", "short": "Peers",
     "question": "Does it trade above its peer group, and does its growth earn "
                 "the premium?",
     "hurdle": "mult_prem",
     "cols": ["mult_name", "mult_own", "mult_peer", "mult_prem", "growth_pct",
              "mult_pct", "gvm", "peg_g_impl", "eps_g_fwd", "peg_hurdle"]},
    {"id": "E", "name": "Earnings power", "short": "EPV",
     "question": "How much of the price is today's earnings power, and how much "
                 "is growth that has not happened yet?",
     "hurdle": "growth_share",
     "cols": ["epv_ev", "growth_share"]},
    {"id": "G", "name": "Graham", "short": "Graham",
     "question": "What EPS growth does the Graham formula back out of the price?",
     "hurdle": "graham_hurdle",
     "cols": ["graham_g_impl", "eps_g5", "graham_hurdle", "graham_y"]},
    {"id": "K", "name": "CAP", "short": "CAP",
     "question": "How many years of excess returns is the price paying for?",
     "hurdle": "cap_years",
     "cols": ["cap_years", "cap_state", "roic_spread"]},
    {"id": "F", "name": "Floor", "short": "Floor",
     "question": "How much of the price is already covered by liquid assets?",
     "hurdle": None,
     "cols": ["floor_pct", "below_floor"]},
]
LENS_H = {l["id"]: l["hurdle"] for l in LENSES}
LENS_NAME = {l["id"]: l["name"] for l in LENSES}
# Lenses whose metric is one-SIDED by construction (growth share is 0-100, a
# competitive-advantage period cannot be negative). The spec's verdict rule
# reads "Demanding if H > 0 and h_pct >= 70; Priced low if H < 0 and
# h_pct <= 30" — on a one-sided metric the first test is free and the second
# can never fire, which would make half the tape unable to read cheap. For
# these two the sign test is taken from the percentile instead, which is the
# same thing as centring the metric on its own route x market median.
ONE_SIDED = {"E", "K"}
# The lens's OWN fair-value model — kept as CONTEXT at the end of the band,
# never heat-shaded, never a verdict (owner amendment 2026-09-02).
LENS_FV = {"D": "ddm", "B": "rim", "C": "pe_n7", "E": "epv", "G": "graham",
           "K": "eva", "F": "ncav"}
# (primary, secondary) lens per route — LENS_SPEC.md "Auto lens per route".
ROUTE_LENS = {
    "bank": ("B", "C"), "insurer": ("P", "B"), "assetmgr": ("P", "E"),
    "lender": ("G", "B"), "reit": ("B", "D"), "bdc": ("B", None),
    "developer": ("P", "K"), "utility": ("D", "C"), "staples": ("D", "P"),
    "energy": ("C", "D"), "health": ("P", "E"), "industrial": ("K", "P"),
    "consdisc": ("G", "K"), "comm": ("D", "K"), "it": ("K", "E"),
    "materials": ("C", "K"), "biotech_loss": ("F", None), "spac": ("F", None),
}
# Route multiple RM behind lens P. consdisc/comm/it are listed in the spec as
# "EV/Sales & P/E" — P/E where there are earnings to divide by, EV/Sales where
# there are not, so a loss-maker is not silently dropped out of the lens.
ROUTE_MULT = {
    "bank": "ptbv", "lender": "ptbv", "insurer": "cca_cfo", "assetmgr": "cca_pe",
    "reit": "cca_pb", "bdc": "pnav", "utility": "cca_ebitda",
    "developer": "cca_ebitda", "staples": "cca_gp", "health": "cca_gp",
    "industrial": "cca_gp", "energy": "cca_cfo", "materials": "cca_ebitda",
    "consdisc": "cca_pe", "comm": "cca_pe", "it": "cca_pe",
    "biotech_loss": "cca_sales", "spac": "cca_pb",
}
MULT_LABEL = {"ptbv": "P/TBV", "cca_cfo": "P/CFO", "cca_pe": "P/E",
              "cca_pb": "P/B", "pnav": "P/NAV", "cca_ebitda": "EV/EBITDA",
              "cca_gp": "EV/GP", "cca_sales": "EV/Sales",
              "cca_ebitda_n5": "EV/EBITDA n5"}
LENS_WHY = {
    "bank": "Book value binds a spread lender, so the price is read as the ROTE "
            "it demands on tangible book; normalised P/E is the second look.",
    "insurer": "Underwriting plus float — cash from operations against the peer "
               "group first, warranted book behind it.",
    "assetmgr": "A fee business is priced off earnings against its peers; how "
                "much of that price is growth is the second read.",
    "lender": "Graham on trailing EPS was the strongest financial result after "
              "banks; warranted book is the cross-check.",
    "reit": "What the book earns against what the market pays for it, then the "
            "distribution the price is paying for.",
    "bdc": "A BDC marks its own book — price against that book is the only "
           "reading with content.",
    "developer": "An operating company with inventory and project debt: peers "
                 "first, then how long the price says the spread lasts.",
    "utility": "The dividend is the point of owning it; the cycle read on the "
               "rate base sits behind.",
    "staples": "The dividend leads; gross profit against peers is the second "
               "read, because gross profit is the durable line.",
    "energy": "Trailing cash flow is a cycle position, not a run rate — read the "
              "cycle first, the yield second.",
    "health": "Peers first (EV/gross profit); how much of the price is growth "
              "rather than today's earnings power second.",
    "industrial": "How many years of excess returns the price is paying for, "
                  "then the peer multiple.",
    "consdisc": "Graham backs an EPS growth rate out of the price; the CAP read "
                "says how long the market thinks it lasts.",
    "comm": "The payers are read on the dividend; the CAP read is the "
            "cross-check on the rest.",
    "it": "No fair-value model beat the DCF here, so the price is read as a "
          "competitive-advantage period and a growth share — both are "
          "assumptions, stated.",
    "materials": "Commodity earnings are a cycle position; the CAP read says "
                 "how long the price thinks the spread survives.",
    "biotech_loss": "Nothing ranks loss-making biotech — the only honest read is "
                    "how much of the price is already cash on the balance sheet.",
    "spac": "A blank-cheque shell is its trust account; the floor is the only "
            "number that means anything.",
}
CYC_LENS_WHY = ("Cyclical: trailing earnings are a cycle position, so the cycle "
                "lens leads instead of the route's own.")
HG_LENS_WHY = ("High growth: almost none of this price is today's earnings "
               "power, so the growth share leads and peers sit behind it.")

SPLIT_V2_PATH = Path(__file__).resolve().parent.parent / "valuation-models" \
    / "split_results_v2.json"
SPLIT_V2_GATE = ("chronological split fy2021-24 (train fy2017-20); heat on a "
                 "lens hurdle only where the test half clears t>=2 and BH q0.10")


def load_split_v2(path=SPLIT_V2_PATH):
    """Per-lens evidence tiers from the v2 chronological split, if it has run.

    Written by valuation-models/split_validate_v2.py as
    {results:[{route, lens, metric, ...}]}. A lens's evidence is the cell for
    its OWN hurdle metric on that route — not the best-scoring metric in the
    route, which is the overfit the split exists to prevent. Returns
    ({lens: {route: tier}}, {(lens, route): full record}, header) and three
    empty containers when the file is absent, so the engine ships heat-free
    until the validation lands."""
    try:
        doc = json.loads(Path(path).read_text())
    except Exception:
        return {}, {}, {}
    res = doc.get("results") or []
    tiers, cells = {}, {}
    for c in res:
        ln, r = str(c.get("lens") or ""), str(c.get("route") or "")
        if not ln or not r:
            continue
        want = LENS_H.get(ln)
        cur = cells.get((ln, r))
        better = cur is None or (want and c.get("metric") == want
                                 and cur.get("metric") != want)
        if better:
            cells[(ln, r)] = c
    for (ln, r), c in cells.items():
        t = c.get("tier")
        if not t:
            tt = c.get("t_test", c.get("t"))
            t = "edge" if (tt is not None and abs(float(tt)) >= 2
                           and c.get("bh_pass", True)) else "none"
        tiers.setdefault(ln, {})[r] = t
    return tiers, cells, {k: v for k, v in doc.items() if k != "results"}


def _hist_cagr(col, yrs=5, lo=-50.0, hi=100.0):
    """Compound annual growth out of a NEWEST-FIRST fiscal history array.

    Takes the longest window up to `yrs` (never shorter than three years) whose
    BASE is positive. A company that started paying two years ago has no
    five-year dividend CAGR, and (x/0)**(1/5) is not a growth rate — it is an
    infinity that would then be subtracted from an implied growth rate and
    printed as a hurdle."""
    def one(v):
        if not isinstance(v, list):
            return np.nan
        x = [float(a) if isinstance(a, (int, float)) else np.nan for a in v]
        if not x or not np.isfinite(x[0]) or x[0] <= 0:
            return np.nan
        for k in range(min(yrs, len(x) - 1), 2, -1):
            b = x[k]
            if np.isfinite(b) and b > 0:
                return float(((x[0] / b) ** (1.0 / k) - 1.0) * 100.0)
        return np.nan
    return col.map(one).clip(lo, hi)



def tier_of(t):
    """edge >= 2.2 · weak 1.3-2.2 · none below. The gate is the t-stat, not the
    IC: an IC of 0.25 on 40 names is not a finding.

    THIS IS NOW THE FALLBACK RULE ONLY. It reads the August full-sample t-stats
    above, and a full-sample t-stat is not a gate: the metric set was chosen
    after looking at the same eight years it was scored on. Where
    `valuation-models/split_results.json` exists, the tier comes from
    `load_split()` below instead — the pre-registered chronological split.
    """
    if t is None:
        return "none"
    return "edge" if t >= 2.2 else ("weak" if t >= 1.3 else "none")


# ----------------------------------------------------- chronological split
SPLIT_PATH = Path(__file__).resolve().parent.parent / "valuation-models" \
    / "split_results.json"
SPLIT_GATE = ("chronological split fy2021-24 (train fy2017-20); heat = "
              "test-half t>=2 + BH q0.10")


def load_split(path=SPLIT_PATH):
    """Evidence from the pre-registered chronological split, if it has been run.

    `valuation-models/split_validate.py` freezes the candidate grid, scores every
    route on fy2017-2020 and fy2021-2024 separately, and lets ONLY the test half
    set the tier (t >= 2 and a Benjamini-Hochberg pass at q = 0.10 across the
    whole grid). It writes one record per (route, model, candidate) cell.

    A ROUTE'S EVIDENCE IS THE CELL THE ROUTE ACTUALLY SHIPS — the `primary`
    candidate, or the `pair` where the primary chain holds two models (banks).
    Deliberately NOT the best-scoring cell in the route: picking the winner after
    seeing the test half is the exact overfit the split exists to prevent. Where
    a route's secondary out-measures its primary the fact is recorded in
    SPLIT_VALIDATION.md for a human to decide, not silently promoted here.

    Returns (routes, cells, meta) — {route: evidence}, {(route, model_id):
    evidence} for the model-level heat, and the file's header. Everything empty
    if the file is absent, so an unvalidated checkout keeps the August behaviour.
    """
    try:
        doc = json.loads(Path(path).read_text())
    except Exception:
        return {}, {}, {}
    res = doc.get("results") or []
    if not res:
        return {}, {}, {}

    def ev(c):
        return {"ic": c.get("ic_test"), "t": c.get("t_test"),
                "q5q1": c.get("q5q1_test"), "tier": c.get("tier", "none"),
                "ic_full": c.get("ic_full"), "t_full": c.get("t_full"),
                "ic_train": c.get("ic_train"), "t_train": c.get("t_train"),
                "model": c.get("model_id"), "candidate": c.get("candidate"),
                "cov": c.get("cov"), "n_cy": c.get("n_cy"),
                "n_years_test": c.get("n_test"), "bh_pass": c.get("bh_pass"),
                "why": c.get("why")}

    routes, cells = {}, {}
    for c in res:
        cells[(c["route"], str(c.get("model_id")))] = ev(c)
    for rid, (prim, _sec, _reason, _aug) in ROUTES.items():
        want = "pair" if len(prim) > 1 else "primary"
        cell = next((c for c in res
                     if c["route"] == rid and c["candidate"] == want), None)
        if cell is None:
            continue
        e = ev(cell)
        e["sector"] = (_aug or {}).get("sector")
        e["split"] = f"test fy{doc['split']['test'][0]}-{doc['split']['test'][1]}"
        routes[rid] = e
    return routes, cells, {k: v for k, v in doc.items() if k != "results"}


# ------------------------------------------------------------------ models
_M = lambda i, n, s, a, f, needs, cols: dict(                      # noqa: E731
    id=i, name=n, short=s, approach=a, family=f, needs=needs, columns=cols)
MODELS = [
    _M("dcf_fv", "Forward DCF (own growth)", "DCF", "income", "discounted cash flow",
       ["dcf_rev", "dcf_fcf", "dcf_ebit", "req_cagr", "hurdle", "wacc", "roic_t"],
       ["fv_dcf_fv", "up_dcf_fv"]),
    _M("epv", "Earnings power value", "EPV", "income", "no-growth capitalisation",
       ["dcf_ebit", "wacc", "tax"], ["fv_epv", "up_epv"]),
    _M("ddm", "Gordon dividend discount", "DDM", "income", "dividend",
       ["dps", "coe", "roe", "payout"], ["fv_ddm", "up_ddm", "dps"]),
    _M("rim", "Residual income (book)", "RIM", "income", "residual income",
       ["bvps", "roe", "coe"], ["fv_rim", "up_rim", "bvps"]),
    _M("graham", "Graham formula", "Graham", "income", "rule of thumb",
       ["eps_ttm", "rev_cagr5", "rf"], ["fv_graham", "up_graham", "eps_ttm"]),
    _M("pe_n7", "Normalised P/E (7y EPS)", "P/E norm", "market", "normalised earnings",
       ["eps_fy_h", "peer_pe"], ["fv_pe_n7", "up_pe_n7", "eps_n7"]),
    _M("cca_ebitda", "Peer EV/EBITDA", "EV/EBITDA", "market", "comparable company",
       ["ebitda_ttm", "ev"], ["fv_cca_ebitda", "up_cca_ebitda", "peer_ev_ebitda"]),
    _M("cca_ebitda_n5", "Peer EV/EBITDA (5y norm)", "EV/EBITDA n5", "market",
       "comparable company", ["ebitda_fy_h", "ev"],
       ["fv_cca_ebitda_n5", "up_cca_ebitda_n5", "ebitda_n5", "peer_ebitda_n5"]),
    _M("cca_sales", "Peer EV/Sales", "EV/Sales", "market", "comparable company",
       ["total_revenue_ttm", "ev"], ["fv_cca_sales", "up_cca_sales", "peer_ev_sales"]),
    _M("cca_gp", "Peer EV/Gross profit", "EV/GP", "market", "comparable company",
       ["gross_profit_ttm", "ev"], ["fv_cca_gp", "up_cca_gp", "gp_ttm", "peer_ev_gp"]),
    _M("cca_pe", "Peer P/E", "P/E", "market", "comparable company",
       ["eps_ttm"], ["fv_cca_pe", "up_cca_pe", "peer_pe"]),
    _M("cca_pb", "Peer P/B", "P/B", "market", "comparable company",
       ["bvps"], ["fv_cca_pb", "up_cca_pb", "peer_pb"]),
    _M("cca_cfo", "Peer P/CFO", "P/CFO", "market", "comparable company",
       ["cfo_ttm"], ["fv_cca_cfo", "up_cca_cfo", "cfo_ps", "peer_cfo"]),
    _M("cca_fcf", "Peer P/FCF", "P/FCF", "market", "comparable company",
       ["fcf_ttm"], ["fv_cca_fcf", "up_cca_fcf", "peer_fcf"]),
    _M("peg", "Peer PEG", "PEG", "market", "growth-adjusted multiple",
       ["eps_ttm", "eps_g"], ["fv_peg", "up_peg", "peer_peg"]),
    _M("ptbv", "Warranted P/TBV (ROTE)", "P/TBV", "market", "warranted multiple",
       ["tbvps", "rote", "coe"], ["fv_ptbv", "up_ptbv", "tbvps"]),
    _M("pnav", "Price to NAV", "P/NAV", "asset", "net asset value",
       ["bvps"], ["fv_pnav", "up_pnav"]),
    _M("ncav", "Graham net current asset value", "NCAV", "asset", "liquidation floor",
       ["total_current_assets", "total_liabilities"],
       ["fv_ncav", "up_ncav", "ncav_ps"]),
    _M("eva", "Economic value added (firm RI)", "EVA", "income", "residual income",
       ["roic", "wacc", "invested capital"], ["fv_eva", "up_eva", "ic_u"]),
    _M("rdcf", "Reverse DCF (◆ Capital)", "rDCF", "income", "discounted cash flow",
       ["implied_x", "req_cagr", "hurdle"],
       ["rdcf_x", "rdcf_cagr", "rdcf_hurdle", "rdcf_vdict"]),
]
NOT_BUILDABLE = [
    ("precedent_tx", "Precedent transactions", "market",
     "No M&A deal-multiple feed is available under a flat subscription; TradingView "
     "carries no transaction database and the alternatives bill per query."),
    ("sotp", "Sum of the parts", "special",
     "Needs segment revenue and segment EBIT. The scanner serves neither, and SEC "
     "segment tagging is a custom extension the frames API does not return."),
    ("rnpv_real_options", "Risk-adjusted NPV / real options", "special",
     "Probability of technical and regulatory success by trial phase is a licensed "
     "dataset. Without PTRS the model is a guess with a decimal point."),
    ("vc_method", "Venture capital method", "special",
     "Requires an exit-year forecast and a target IRR — both are inputs, not data. "
     "Nothing to measure and nothing to serve."),
    ("replacement_cost", "Replacement cost / Tobin's q", "asset",
     "Needs gross PP&E at current cost plus an asset-life schedule; "
     "`ppe_total_net_fq` came back null on every probe and net book value is not "
     "replacement cost."),
    ("p_affo", "Price to AFFO", "market",
     "FFO/AFFO are Nareit non-GAAP measures filed in custom XBRL extensions. "
     "Checked all 3,771 scanner fields — not served. The CFO proxy measures "
     "0.034 at t 0.61, i.e. nothing."),
    ("reserve_nav", "Reserve NAV", "asset",
     "1P/2P reserves and reserve-life index come from reserve reports, not from any "
     "feed here. The book-value stand-in scored 0.067 at t 0.87."),
    ("relief_royalty", "Relief from royalty", "special",
     "Needs brand- or patent-level revenue attribution and a market royalty rate. "
     "Neither exists in any feed available to this dashboard."),
]


# ------------------------------------------------------------------- helpers
def _num(s):
    return pd.to_numeric(s, errors="coerce")


def _pct_rank(s):
    """0-100 percentile rank inside a group, NaNs preserved."""
    return s.rank(pct=True) * 100.0


def peer_median(keys, val, ok, minn=MIN_PEER_N, lo=0.05, hi=0.95):
    """Median of a multiple inside a peer pool, with a fallback ladder.

    THE POOL IS route x market FIRST, not sector x market, and that is the one
    place this file departs from the sector-median convention the rest of the
    dashboard uses. GICS Financials holds banks at 12x earnings, asset managers
    at 20x, insurers, BDCs and leasing companies — five businesses whose only
    shared property is regulation. A single Financials median is not a peer
    group for any of them, and separating them is the entire argument of §7 of
    the assessment. Everywhere else route and sector are the same partition
    (Health Care splits off loss-making biotech, Real Estate splits REITs from
    developers), so nothing else moves.

    Ladder: route x market (>= minn) -> route worldwide (>= minn) ->
    sector x market (>= minn) -> sector worldwide (>= 3).

    `ok` masks the names allowed into the POOL — positive denominators only,
    because a peer group whose median is dragged by a loss-making name is not a
    peer group. Winsorised at 5/95 as a matter of policy (it does not move a
    median, but the pool is reused if this ever becomes a mean)."""
    v = val.where(ok & np.isfinite(val))

    def _lookup(by, floor):
        cnt = v.groupby(by, dropna=False).count()
        med = v.groupby(by, dropna=False).apply(
            lambda x: x.dropna().clip(x.quantile(lo), x.quantile(hi)).median()
            if x.notna().sum() >= 3 else np.nan)
        med = med.where(cnt >= floor)
        return by.map(med).astype(float)

    rm = pd.Series(list(zip(keys["route"], keys["market"])), index=v.index)
    sm = pd.Series(list(zip(keys["sector"], keys["market"])), index=v.index)
    out = _lookup(rm, minn)
    out = out.fillna(_lookup(keys["route"], minn))
    out = out.fillna(_lookup(sm, minn))
    return out.fillna(_lookup(keys["sector"], 3))


def _hist_median(col, need):
    """Median of the first `need`+ fiscal entries of a history array."""
    def one(v):
        if not isinstance(v, list):
            return np.nan
        x = [float(a) for a in v if isinstance(a, (int, float))]
        if len(x) < need:
            return np.nan
        return float(np.median(x))
    return col.map(one)


def _up(fv, close):
    """% upside, bounded for storage. A model that says +40,000% is not saying
    anything, and one row like that ruins every axis the face draws."""
    u = (fv / close.where(close > 0) - 1.0) * 100.0
    return u.where(np.isfinite(u)).clip(*UP_CLIP)


# --------------------------------------------------------------------- build
def build(mkeys, refresh=False):
    t0 = time.time()
    print("• loading tapes")
    val = json.loads(VAL_JSON.read_text())
    fun = json.loads(FUND_JSON.read_text())
    vrows, frows = val["rows"], fun["rows"]
    consts = val.get("constants", {})

    import csv
    meta = {}
    with open(config.UNIVERSE_CSV, newline="") as f:
        for r in csv.DictReader(f):
            meta[r["symbol"]] = (r.get("sector") or "", r.get("industry") or "",
                                 r.get("name") or "", r.get("region") or "")

    print("• scanner")
    # valuation.json stamps a full ISO timestamp; only the session date
    # decides whether the scanner cache is still describing the same tape.
    raw = pull(mkeys, refresh=refresh, tape_as_of=str(val.get("as_of"))[:10])
    cols = raw["cols"]
    sym_by_tv, sec_by_sym, reg_by_sym = joins()

    recs, seen = [], set()
    for mkey in mkeys:
        blk = raw["markets"].get(mkey) or {"tv": [], "data": []}
        fx = _local_per_usd(mkey)
        mu = markets.MARKETS[mkey].get("minor_unit", 1.0)
        region = markets.MARKETS[mkey]["region"]
        ci = {c: j for j, c in enumerate(cols)}
        for tv, d in zip(blk["tv"], blk["data"]):
            sym = sym_by_tv.get(tv)
            if sym is None and mkey == "US":
                sym = norm_us(d[ci["name"]])
            if not sym or sym in seen or sym not in sec_by_sym:
                continue
            if reg_by_sym.get(sym) != region:
                continue          # a cross-listed line belongs to one market only
            seen.add(sym)
            rec = {c: d[ci[c]] for c in cols}
            rec["symbol"], rec["market"], rec["fx"], rec["minor_unit"] = sym, mkey, fx, mu
            recs.append(rec)
    if not recs:
        raise SystemExit("no scanner rows joined — refusing to write")

    df = pd.DataFrame(recs).set_index("symbol")
    print(f"  joined {len(df)} names")

    # ---- identity ------------------------------------------------------
    df["sector"] = [meta.get(s, ("", "", "", ""))[0] or sec_by_sym.get(s) for s in df.index]
    uni_ind = pd.Series([meta.get(s, ("", "", "", ""))[1] for s in df.index], index=df.index)
    df["industry"] = df.get("industry", pd.Series(index=df.index, dtype=object))
    df["industry"] = df["industry"].where(df["industry"].astype(bool), uni_ind)
    df["industry"] = df["industry"].fillna(uni_ind).replace("", np.nan).fillna(uni_ind)

    # ---- prices and size, in the LISTING currency ----------------------
    # `close` arrives in pence on the LSE while every per-share fundamental is
    # reported in pounds; normalising once here keeps fv, eps, bvps and dps in
    # one unit, and upside is a ratio so nothing else has to know.
    close = _num(df["close"]) / _num(df["minor_unit"])
    # Cap moved to the served close, per market (fetch_fundamentals.fresh_cap,
    # 2026-10-28): TradingView strikes market_cap_basic and EV on an earlier
    # close for most non-US rows, which put the last day's move into every
    # cap multiple, the share count below and the EV-to-equity bridge.
    mcap_tv = _num(df["market_cap_basic"])
    mcap_l = mcap_tv.copy()
    for mk in df["market"].unique():
        sel = df["market"] == mk
        mcap_l[sel] = fresh_cap(df.loc[sel], mk)[0]
    print("  cap moved to the close: " + ", ".join(
        f"{mk} {CAP_LAG[mk]['rescaled']}" for mk in df["market"].unique() if mk in CAP_LAG))
    ev_l = _num(df["enterprise_value_current"]) + (mcap_l - mcap_tv)
    shares = (mcap_l / close.where(close > 0)).where(mcap_l > 0)
    shares = shares.fillna(_num(df["total_shares_outstanding_fundamental"]))
    fxs = _num(df["fx"])

    def pick(a, b):
        return _num(df[a]).fillna(_num(df[b])) if b in df.columns else _num(df[a])

    rev = _num(df["total_revenue_ttm"])
    ebitda = _num(df["ebitda_ttm"])
    ebit = _num(df["ebit_ttm"])
    ni = _num(df["net_income_ttm"])
    gp = pick("gross_profit_ttm", "gross_profit_fy")
    cfo = pick("cash_f_operating_activities_ttm", "cash_f_operating_activities_fy")
    fcf = pick("free_cash_flow_ttm", "free_cash_flow_fy")
    tca = pick("total_current_assets_fq", "total_current_assets_fy")
    tliab = pick("total_liabilities_fq", "total_liabilities_fy")
    tequity = pick("total_equity_fq", "total_equity_fy")
    debt = pick("total_debt", "total_debt_fy")
    cash = _num(df["cash_n_short_term_invest_fq"])
    bvps = pick("book_value_per_share_fq", "book_value_per_share_fy")
    tbvps = pick("book_tangible_per_share_fq", "book_tangible_per_share_fy")
    eps_ttm = _num(df["earnings_per_share_diluted_ttm"])
    pb_tv = _num(df["price_book_fq"])
    roe = _num(df["return_on_equity"])                        # %
    rote = _num(df["return_on_tang_equity_fy"])               # %
    div_y = _num(df["dividends_yield_current"])               # %
    dps_fy = _num(df["dps_common_stock_prim_issue_fy"])
    payout = _num(df["dividend_payout_ratio_ttm"])            # %

    bvps = bvps.fillna(close / pb_tv.where(pb_tv > 0))
    dps = dps_fy.where(dps_fy > 0).fillna(div_y / 100.0 * close)
    pb = pb_tv.fillna(close / bvps.where(bvps > 0))

    # ---- the two tapes --------------------------------------------------
    def vcol(k, num=True):
        s = pd.Series([(vrows.get(sym) or {}).get(k) for sym in df.index], index=df.index)
        return _num(s) if num else s

    def fcol(k):
        return _num(pd.Series([(frows.get(sym) or {}).get(k) for sym in df.index],
                              index=df.index))

    wacc = vcol("wacc")
    coe = vcol("coe")
    roic = vcol("roic") / 100.0
    roic_t = vcol("roic_t") / 100.0
    gbar = vcol("gbar")
    mcap_u = vcol("mcap_u")
    dcf_rev, dcf_fcf, dcf_ebit = vcol("dcf_rev"), vcol("dcf_fcf"), vcol("dcf_ebit")
    dcf_ev = vcol("dcf_ev")
    dcf_ok = vcol("dcf_ok", num=False).map(bool).astype(bool)
    req_cagr, hurdle = vcol("req_cagr"), vcol("hurdle")
    implied_x = vcol("implied_x")
    rev_vol_hi = vcol("rev_vol_hi", num=False).map(bool).astype(bool)
    rdcf_vdict = vcol("vdict", num=False)
    rev_g = fcol("rev_g").fillna(vcol("dcf_g0"))
    eps_g = fcol("eps_g")

    bar = pd.Series([(consts.get(m) or {}).get("terminal_bar") for m in df["market"]],
                    index=df.index, dtype=float)
    gbar = gbar.fillna(bar)
    rf_m = pd.Series([(consts.get(m) or {}).get("rf") for m in df["market"]],
                     index=df.index, dtype=float)
    tax_m = pd.Series([markets.tax(m) for m in df["market"]], index=df.index, dtype=float)

    # ---- routes ---------------------------------------------------------
    print("• routing")
    is_biopharm = df["industry"].isin(BIOTECH_IND)
    loss = ni < 0
    route = pd.Series([IND_ROUTE.get(i) for i in df["industry"]], index=df.index,
                      dtype=object)
    sec_fb = pd.Series([SEC_ROUTE.get(s) for s in df["sector"]], index=df.index,
                       dtype=object)
    route = route.fillna(sec_fb)
    # A REIT is a REIT whatever its GICS row says; the reverse (a Real Estate
    # name with a tech industry string, e.g. Zillow) falls to `developer`.
    route = route.mask(df["industry"].astype(str).str.contains("REIT", na=False), "reit")
    # SPAC shells sit inside TradingView's Financial Conglomerates bucket. Two
    # independent tells, because a shell with a token consulting fee still has
    # revenue and a real holding company can be named "... Acquisition Corp".
    spac = (route == "bdc") & ((rev.fillna(0) < 1e6 * fxs) |
                               df["name"].astype(str).str.contains(
                                   "Acquisition", case=False, na=False))
    route = route.mask(spac, "spac")
    route = route.mask((route == "health") & is_biopharm & loss, "biotech_loss")
    route = route.fillna("industrial")

    unmapped = sorted({i for i, s, r in zip(df["industry"], df["sector"], route)
                       if s in ("Financials", "Real Estate")
                       and i not in IND_ROUTE and "REIT" not in str(i)})

    # EV-BASED MULTIPLES ARE MASKED THE WAY ◆ Capital MASKS THEM — with one
    # deliberate exception. fetch_valuation keys the mask off the GICS sector
    # {Financials, Real Estate}, which is right for a bank (its enterprise value
    # is not a number) and wrong for a property DEVELOPER, which is an operating
    # company with inventory and project debt and whose route's only model IS
    # EV/EBITDA. So the mask is applied by ROUTE: every financial route plus
    # REITs, but not `developer`. Both EV and EBITDA there come straight from the
    # scanner, so nothing masked in valuation.json is being reached around.
    ev_mask = route.isin(FIN_ROUTES)
    ev_ok = (~ev_mask) & (ev_l > 0)
    pkeys = pd.DataFrame({"route": route, "market": df["market"],
                          "sector": df["sector"]})
    # The deviation from fetch_valuation's mask is small, and it is counted
    # rather than assumed: these are the rows where the two rules disagree.
    dev = int((df["sector"].isin(MASK_SECTORS) != ev_mask).sum())

    # ---- flags ----------------------------------------------------------
    flags = {s: [] for s in df.index}
    for s, on in rev_vol_hi.items():
        if on:
            flags[s].append("cyclical")
    for s, on in (rev_g > 25).fillna(False).items():
        if on:
            flags[s].append("high_growth")
    for s, on in loss.fillna(False).items():
        if on:
            flags[s].append("loss_making")
    for s, on in (div_y > 0).fillna(False).items():
        if on:
            flags[s].append("payer")

    # ================================================================ models
    print("• models")
    fv = {}

    # --- dcf_fv ---------------------------------------------------------
    # THE FORWARD RUN OF ◆ Capital's OWN ENGINE. `forward_ev` is imported, not
    # copied: the fade schedule, the mid-year convention and the reinvestment
    # term in the terminal are the same objects the reverse solve inverts.
    # The growth handed to it is the company's OWN trailing five-year revenue
    # CAGR — the Hurdle base, recovered as req_cagr - hurdle — rather than the
    # rate the price demands. That is the whole difference between this column
    # and the Re-rate column on ◆ Capital.
    # UNITS, AND THE TRAP IN THEM. fetch_valuation's own comment calls dcf_rev /
    # dcf_fcf / dcf_ebit / dcf_ev "$m", and for the US that is what they are.
    # They are built as `raw_scanner_column / 1e6`, and every scanner column
    # outside America arrives in the LISTING currency — so on 17 of 20 markets
    # they are LOCAL-currency millions while `mcap_u` beside them is real USD.
    # Netting the two directly made Samsung's fair value 400x its share price.
    # Everything below is therefore in local-currency millions, with market cap
    # converted INTO those units rather than the flows converted out of them.
    # forward_ev is homogeneous of degree 1 in (revenue, fcf, ebit), so it
    # returns an enterprise value in whatever unit it was fed.
    g_base = (req_cagr - hurdle) / 100.0
    g0 = g_base.where(np.isfinite(g_base)).fillna(rev_g / 100.0)
    g0 = g0.clip(FADE_FLOOR, FADE_CAP).fillna(0.05)
    w = wacc.fillna(0.09)
    gt = terminal_g(w, gbar.fillna(0.04))
    rt = roic_t.fillna(w).clip(lower=w)
    yrs = pd.Series(float(PROJ_YEARS), index=df.index)
    dd = pd.DataFrame({"revenue": dcf_rev, "fcf": dcf_fcf, "ebit": dcf_ebit,
                       "tax": tax_m}, index=df.index)
    have_dcf = dcf_ok & (dcf_rev > 0) & dcf_ebit.notna() & dcf_fcf.notna() \
        & (mcap_u > 0) & dcf_ev.notna()
    ev_fwd = forward_ev(dd.fillna(0.0), g0, w, gt, yrs, rt).where(have_dcf)
    mcap_lm = mcap_u * fxs / 1e6              # USD market cap -> local millions
    net_debt_lm = dcf_ev - mcap_lm
    eq_lm = ev_fwd - net_debt_lm
    fv["dcf_fv"] = (close * eq_lm / mcap_lm.where(mcap_lm > 0)).where(eq_lm > 0)

    # --- epv (Greenwald) -------------------------------------------------
    # EV = NOPAT / WACC. No growth, no fade, no terminal: what the business is
    # worth if it never grows again and earns today's EBIT forever.
    epv_ev = dcf_ebit * (1 - tax_m) / w.where(w > 0)
    eq_epv = epv_ev - net_debt_lm
    fv["epv"] = (close * eq_epv / mcap_lm.where(mcap_lm > 0)).where(
        (dcf_ebit > 0) & (mcap_lm > 0) & (eq_epv > 0))

    # --- ddm / rim shared sustainable growth -----------------------------
    # g = ROE x (1 - payout) is the retention-growth identity, capped at the
    # market's own terminal bar: no company grows faster than its economy
    # forever, and without the cap the Gordon denominator goes to zero and the
    # model prints infinity on exactly the rows a reader would trust most.
    g_sus = (roe / 100.0 * (1 - payout / 100.0)).clip(lower=0.0)
    g_sus = pd.concat([g_sus, gbar], axis=1).min(axis=1).fillna(0.0)
    spread_ok = (coe - g_sus) >= 0.01
    # A TOKEN DIVIDEND IS NOT A DIVIDEND POLICY. The assessment's rule is
    # payers-only (zero-filling non-payers turns the Communication Services DDM
    # IC negative, -0.016), but "pays something" is the wrong reading of it:
    # NVIDIA's 0.13% yield capitalises to a fair value of $0.35 against a $217
    # price — a -95% reading that says nothing about NVIDIA and everything about
    # dividing by a policy decision. Anything under half a point is treated as a
    # non-payer for this model only; the `payer` FLAG still fires on any yield.
    MIN_DDM_YIELD = 0.5
    fv["ddm"] = (dps * (1 + g_sus) / (coe - g_sus)).where(
        spread_ok & (dps > 0) & (div_y >= MIN_DDM_YIELD))

    # --- rim (single stage) ---------------------------------------------
    # fv = B x [1 + (ROE - r) / (r - g)]. Book value plus the capitalised value
    # of the return the business earns ABOVE its cost of equity; a company
    # earning exactly its cost of equity is worth book and nothing more.
    fv["rim"] = (bvps * (1 + (roe / 100.0 - coe) / (coe - g_sus))).where(
        spread_ok & (bvps > 0) & roe.notna())

    # --- graham ----------------------------------------------------------
    # V = EPS x (8.5 + 2g) x 4.4 / Y, the 1974 revision. 8.5 is the no-growth
    # P/E, 4.4 was the AAA corporate yield when Graham wrote it, and Y is
    # today's proxy — the local 10Y sovereign plus 100bp, so the formula travels
    # to Tokyo and Mumbai instead of discounting a rupee flow at a US yield.
    #
    # Y IS FLOORED AT 4.4 AND THAT IS NOT A FUDGE. The 4.4/Y term exists to make
    # the formula HARSHER when money costs more than it did in 1974; run in
    # reverse it licenses a higher multiple the cheaper money gets, without
    # limit. Japan's 10Y at ~1.5% gives Y = 2.5 and a 1.76x uplift, which valued
    # Toyota at 2.8x its share price on nothing but the discount rate. Floored,
    # the adjustment can only ever penalise: 0.55x in India, 0.76x in the US,
    # 1.00x anywhere rates are below Graham's own.
    g_gr = g_base.mul(100).clip(0, 15).fillna(rev_g.clip(0, 15)).fillna(0.0)
    yld = ((rf_m + 0.01) * 100.0).clip(lower=4.4)
    fv["graham"] = (eps_ttm * (8.5 + 2 * g_gr) * 4.4 / yld).where(
        (eps_ttm > 0) & (yld > 0))

    # --- normalised EPS --------------------------------------------------
    eps_h = df.get("earnings_per_share_diluted_fy_h",
                   pd.Series([None] * len(df), index=df.index))
    eps_n7 = _hist_median(eps_h.map(lambda v: v[:7] if isinstance(v, list) else v), 4)
    ebitda_h = df.get("ebitda_fy_h", pd.Series([None] * len(df), index=df.index))
    ebitda_n5 = _hist_median(ebitda_h.map(lambda v: v[:5] if isinstance(v, list) else v), 3)

    # ---------------- peer multiples ------------------------------------
    pe_own = close / eps_ttm.where(eps_ttm > 0)
    peer_pe = peer_median(pkeys, pe_own, (eps_ttm > 0) & (pe_own > 0) & (pe_own < 250))
    peer_pb = peer_median(pkeys, pb, (bvps > 0) & (pb > 0) & (pb < 30))
    x_ebitda = ev_l / ebitda.where(ebitda > 0)
    peer_ev_ebitda = peer_median(pkeys, x_ebitda, ev_ok & (ebitda > 0) & (x_ebitda < 80))
    x_sales = ev_l / rev.where(rev > 0)
    peer_ev_sales = peer_median(pkeys, x_sales, ev_ok & (rev > 0) & (x_sales < 60))
    x_gp = ev_l / gp.where(gp > 0)
    peer_ev_gp = peer_median(pkeys, x_gp, ev_ok & (gp > 0) & (x_gp < 100))
    x_cfo = mcap_l / cfo.where(cfo > 0)
    peer_cfo = peer_median(pkeys, x_cfo, (cfo > 0) & (x_cfo < 100))
    x_fcf = mcap_l / fcf.where(fcf > 0)
    peer_fcf = peer_median(pkeys, x_fcf, (fcf > 0) & (x_fcf < 100))
    x_eb5 = ev_l / ebitda_n5.where(ebitda_n5 > 0)
    peer_eb5 = peer_median(pkeys, x_eb5, ev_ok & (ebitda_n5 > 0) & (x_eb5 < 80))
    # PEG pooled on the SAME clip the row is scored on, so the median is not set
    # by names whose growth rate the model would refuse to use.
    g_peg = eps_g.clip(5, 40)
    peg_own = pe_own / g_peg.where(g_peg > 0)
    peer_peg = peer_median(pkeys, peg_own, (pe_own > 0) & (eps_g.between(5, 40)))

    def ev_to_fv(fair_ev):
        """A fair ENTERPRISE value becomes a fair share price only after the
        lenders are paid: equity = EV - net debt, then divide by shares."""
        eq = fair_ev - (ev_l - mcap_l)
        return (eq / shares.where(shares > 0)).where(ev_ok & (eq > 0))

    fv["cca_ebitda"] = ev_to_fv(peer_ev_ebitda * ebitda.where(ebitda > 0))
    fv["cca_ebitda_n5"] = ev_to_fv(peer_eb5 * ebitda_n5.where(ebitda_n5 > 0))
    fv["cca_sales"] = ev_to_fv(peer_ev_sales * rev.where(rev > 0))
    fv["cca_gp"] = ev_to_fv(peer_ev_gp * gp.where(gp > 0))
    fv["cca_pe"] = (peer_pe * eps_ttm).where(eps_ttm > 0)
    fv["cca_pb"] = (peer_pb * bvps).where(bvps > 0)
    cfo_ps = cfo / shares.where(shares > 0)
    fcf_ps = fcf / shares.where(shares > 0)
    fv["cca_cfo"] = (peer_cfo * cfo_ps).where(cfo_ps > 0)
    fv["cca_fcf"] = (peer_fcf * fcf_ps).where(fcf_ps > 0)
    fv["pe_n7"] = (peer_pe * eps_n7).where(eps_n7 > 0)
    fv["peg"] = (peer_peg * g_peg * eps_ttm).where((eps_ttm > 0) & (g_peg > 0))

    # --- ptbv (warranted, financials only) -------------------------------
    # P/TBV = (ROTE - g) / (COE - g): the multiple of tangible book a bank is
    # WORTH given what it earns on that book. Clipped to [0.3, 4] because the
    # ratio is a hyperbola — one basis point of denominator produces a fair
    # value of thirty times book, which is arithmetic, not analysis.
    g_p = pd.concat([gbar, pd.Series(0.03, index=df.index)], axis=1).min(axis=1)
    warranted = ((rote / 100.0 - g_p) / (coe - g_p)).clip(0.3, 4.0)
    fv["ptbv"] = (tbvps * warranted).where(
        route.isin({"bank", "insurer", "lender", "assetmgr", "bdc"})
        & (tbvps > 0) & rote.notna() & ((coe - g_p) > 0.01))

    # --- pnav / ncav -----------------------------------------------------
    fv["pnav"] = bvps.where((route == "bdc") & (bvps > 0))
    # NET CURRENT ASSET VALUE — a liquidation FLOOR, computed for everyone as
    # context and never entered into the consensus. Masked on the financial
    # routes: a bank has no "current assets" in the working-capital sense, and
    # JPMorgan's total liabilities minus current assets prints -$858 a share,
    # which is a statement about a balance-sheet taxonomy, not about a business.
    # Only a POSITIVE net-net is emitted as a fair value; a negative one carries
    # no information beyond "not a net-net", and writing it on 90% of the tape
    # would cost two fields a row for nothing.
    ncav_ps = ((tca - tliab) / shares.where(shares > 0)).where(~ev_mask)
    fv["ncav"] = ncav_ps.where(np.isfinite(ncav_ps) & (ncav_ps > 0))
    net_cash = cash - debt
    below_ncav = (close < ncav_ps) & (ncav_ps > 0)
    below_net_cash = (mcap_l < net_cash) & (net_cash > 0)

    # --- eva (firm-level residual income) --------------------------------
    # EV = IC + (ROIC - WACC) x IC / (WACC - g). Invested capital plus the
    # perpetuity of the economic profit it throws off. Needs a 2pp spread over
    # terminal growth or the perpetuity is not bounded in any useful sense.
    ic_l = (debt.clip(lower=0) + tequity - cash)
    eva_ok = ev_ok & (ic_l > 0) & roic.notna() & ((w - g_p) >= 0.02)
    eva_ev = ic_l + (roic - w) * ic_l / (w - g_p)
    fv["eva"] = ev_to_fv(eva_ev.where(eva_ok))
    ic_u = ic_l / fxs / 1e6

    up = {k: _up(v, close) for k, v in fv.items()}

    # ================================================================ lenses
    # THE WHOLE OF v2. Each block below inverts one model: it solves the model
    # for the assumption that makes today's PRICE fair, sets that against what
    # the business has actually delivered, and reports the gap. Nothing here
    # produces a buy signal; it produces the sentence "at this price you are
    # underwriting X, and the company is doing Y".
    print("• lenses")
    NA = pd.Series(np.nan, index=df.index)
    fin = route.isin(FIN_ROUTES)
    ev_based_ok = ~fin                       # EV and IC are not numbers for a bank

    # ---- D  Dividend ----------------------------------------------------
    # Gordon inverted EXACTLY, not iterated: P = D0(1+g)/(coe-g) rearranges to
    # g = (coe*P - D0)/(P + D0). Note the implied g is bounded above by coe for
    # any positive dividend, so the "coe - g >= 1pp" guard cannot bind here —
    # the guard belongs to the FORWARD models (fv_ddm, fv_rim) and stays there.
    # A TOKEN DIVIDEND IS NOT A DIVIDEND POLICY: under half a point of yield the
    # lens is dividing by a policy decision, not reading one, so D is blank.
    pays = (div_y >= MIN_DDM_YIELD) & (dps > 0) & (close > 0) & coe.notna()
    ddm_g_impl = (((coe * close - dps) / (close + dps)) * 100.0).where(pays)
    dps_h = df.get("dps_common_stock_prim_issue_fy_h",
                   pd.Series([None] * len(df), index=df.index))
    dps_g5_own = _hist_cagr(dps_h, 5)
    eps_g5 = _hist_cagr(eps_h, 5)
    dps_g_basis = pd.Series(np.where(dps_g5_own.notna(), "dps",
                                     np.where(eps_g5.notna(), "eps", None)),
                            index=df.index, dtype=object)
    dps_g5 = dps_g5_own.fillna(eps_g5).where(pays)
    dps_g_basis = dps_g_basis.where(pays & dps_g5.notna())
    # Retention growth, the identity g = ROE x (1 - payout). Clipped at 60%
    # because a 90%-ROE company retaining everything is not compounding book at
    # 90% for the life of a Gordon perpetuity.
    g_sust = (roe * (1.0 - payout / 100.0)).clip(0.0, 60.0).where(
        roe.notna() & payout.notna())
    div_hurdle = ddm_g_impl - dps_g5
    div_fund_gap = ddm_g_impl - g_sust
    div_yield = div_y

    # ---- B  Book --------------------------------------------------------
    # P/B = (ROE - g)/(coe - g) inverted: ROE_implied = g + P/B x (coe - g).
    # What return on book you have to believe in to pay today's multiple.
    g_b = pd.concat([gbar, pd.Series(0.03, index=df.index)], axis=1).min(axis=1)
    sp_b = coe - g_b
    ok_b = (sp_b >= 0.01) & sp_b.notna()
    roe_impl = ((g_b + pb * sp_b) * 100.0).where(ok_b & (pb > 0) & (bvps > 0))
    roe_act = roe
    ptbv_own = (close / tbvps.where(tbvps > 0))
    rote_impl = ((g_b + ptbv_own * sp_b) * 100.0).where(ok_b & (ptbv_own > 0))
    rote_act = rote
    # Banks, insurers and lenders are read on TANGIBLE book: goodwill from an
    # acquired branch network does not earn a spread.
    use_rote = route.isin({"bank", "insurer", "lender"}) & rote_impl.notna() \
        & rote.notna()
    roe_hurdle = (rote_impl - rote_act).where(use_rote)
    roe_hurdle = roe_hurdle.fillna((roe_impl - roe_act).where(~use_rote))
    book_basis = pd.Series(np.where(use_rote, "rote", "roe"), index=df.index,
                           dtype=object).where(roe_hurdle.notna())

    # ---- C  Cycle -------------------------------------------------------
    pe_norm = close / eps_n7.where(eps_n7 > 0)
    norm_prem_e = ((pe_norm / peer_pe.where(peer_pe > 0)) - 1.0) * 100.0
    cycle_pos_e = eps_ttm / eps_n7.where(eps_n7 > 0)
    ev_ebitda_n5 = x_eb5.where(ev_ok)
    n5_prem = (((ev_ebitda_n5 / peer_eb5.where(peer_eb5 > 0)) - 1.0)
               * 100.0).where(ev_ok)
    cycle_pos_b = (ebitda / ebitda_n5.where(ebitda_n5 > 0)).where(ev_ok)
    # EPS twin where there ARE earnings; the EV twin where there are not. A
    # trough-year loss is exactly when the cycle read matters most, and P/E is
    # undefined there.
    on_eps = (eps_ttm > 0) & norm_prem_e.notna() & cycle_pos_e.notna()
    on_eb = (~on_eps) & n5_prem.notna() & cycle_pos_b.notna()
    cycle_basis = pd.Series(np.where(on_eps, "eps", np.where(on_eb, "ebitda", None)),
                            index=df.index, dtype=object)
    cycle_pos = cycle_pos_e.where(on_eps).fillna(cycle_pos_b.where(on_eb))
    norm_prem = norm_prem_e.where(on_eps).fillna(n5_prem.where(on_eb))
    norm_prem = norm_prem.clip(-95.0, 500.0)

    # ---- P  Peers -------------------------------------------------------
    peer_ptbv = peer_median(pkeys, ptbv_own,
                            (tbvps > 0) & (ptbv_own > 0) & (ptbv_own < 15))
    OWN_M = {"ptbv": ptbv_own, "cca_cfo": x_cfo, "cca_pe": pe_own, "cca_pb": pb,
             "pnav": pb, "cca_ebitda": x_ebitda.where(ev_ok),
             "cca_gp": x_gp.where(ev_ok), "cca_sales": x_sales.where(ev_ok),
             "cca_ebitda_n5": ev_ebitda_n5}
    PEER_M = {"ptbv": peer_ptbv, "cca_cfo": peer_cfo, "cca_pe": peer_pe,
              "cca_pb": peer_pb, "pnav": peer_pb,
              "cca_ebitda": peer_ev_ebitda, "cca_gp": peer_ev_gp,
              "cca_sales": peer_ev_sales, "cca_ebitda_n5": peer_eb5}
    rm = pd.Series([ROUTE_MULT.get(r) for r in route], index=df.index, dtype=object)
    rm = rm.mask(route.isin({"consdisc", "comm", "it"}) & ~(eps_ttm > 0), "cca_sales")
    mult_own, mult_peer = NA.copy(), NA.copy()
    for k in sorted(set(rm.dropna())):
        m = (rm == k).fillna(False)
        mult_own = mult_own.mask(m, OWN_M[k])
        mult_peer = mult_peer.mask(m, PEER_M[k])
    mult_prem = (((mult_own / mult_peer.where(mult_peer > 0)) - 1.0)
                 * 100.0).where(mult_own > 0).clip(-95.0, 500.0)
    mult_name = rm.map(MULT_LABEL).where(mult_prem.notna())
    grp_rm = [route, df["market"]]
    growth_pct = rev_g.groupby(grp_rm, dropna=False).transform(_pct_rank)
    mult_pct = mult_own.groupby(grp_rm, dropna=False).transform(_pct_rank)
    # POSITIVE gvm = it grows faster than its multiple ranks, i.e. the peer
    # group is not yet charging for the growth.
    gvm = growth_pct - mult_pct
    # P/E divided by the peer group's PEG is the growth rate the price implies
    # if this peer group's price-per-point-of-growth is the right one.
    peg_g_impl = (pe_own / peer_peg.where(peer_peg > 0)).clip(0, 100)
    fwd_pe = fcol("fwd_pe")
    pe_f = fcol("pe")
    eps_g_fwd = (((pe_f / fwd_pe.where(fwd_pe > 0)) - 1.0) * 100.0).where(
        (pe_f > 0) & (fwd_pe > 0)).clip(-90.0, 200.0)
    peg_hurdle = peg_g_impl - eps_g_fwd

    # ---- E  Earnings power ----------------------------------------------
    # EPV = NOPAT/WACC: what the enterprise is worth if it never grows again.
    # Its share of today's EV is the part of the price you are NOT paying for
    # growth; one minus it is. Both numerator and denominator are taken from
    # the ◆ Capital tape so the units cannot disagree (dcf_ebit and dcf_ev are
    # both local-currency millions), with the scanner pair as the fallback.
    epv_num = (dcf_ebit * (1.0 - tax_m) / w.where(w > 0))
    epv_ev = (epv_num / dcf_ev.where(dcf_ev > 0)).where(dcf_ebit > 0)
    epv_ev = epv_ev.fillna(((ebit * (1.0 - tax_m) / w.where(w > 0))
                            / ev_l.where(ev_l > 0)).where(ebit > 0))
    epv_ev = epv_ev.where(ev_based_ok)
    growth_share = ((1.0 - epv_ev) * 100.0).clip(0.0, 100.0)

    # ---- G  Graham ------------------------------------------------------
    # V = EPS(8.5 + 2g) x 4.4/Y solved for g. Y is floored at 4.4 for the same
    # reason the forward model floors it: run in reverse the 4.4/Y term would
    # otherwise license an unbounded multiple wherever money is cheap.
    graham_y = yld
    graham_g_impl = ((((close * graham_y) / (4.4 * eps_ttm.where(eps_ttm > 0)))
                      - 8.5) / 2.0).where(eps_ttm > 0).clip(-50.0, 200.0)
    graham_hurdle = graham_g_impl - eps_g5

    # ---- K  CAP (market-implied competitive-advantage period) -----------
    # MVA/EVA answers "how many more years of TODAY's economic profit does the
    # price already contain". EVA <= 0 with a premium to invested capital is not
    # a CAP at all — it is the market underwriting a turnaround — and MVA < 0 is
    # the market saying the capital is worth less inside the business than out.
    wk = wacc
    eva_l = ((roic - wk) * ic_l).where(roic.notna() & wk.notna() & (ic_l > 0))
    mva_l = (ev_l - ic_l).where((ev_l > 0) & (ic_l > 0))
    k_ok = ev_based_ok & eva_l.notna() & mva_l.notna()
    cap_raw = (mva_l / eva_l).where(k_ok & (eva_l > 0) & (mva_l > 0))
    CAP_MAX = 60.0
    cap_years = cap_raw.clip(upper=CAP_MAX)
    cap_state = pd.Series(
        np.where(~k_ok, None,
                 np.where(mva_l < 0, "below_ic",
                          np.where(eva_l <= 0, "turnaround",
                                   np.where(cap_raw >= CAP_MAX, "perpetual",
                                            "years")))),
        index=df.index, dtype=object)
    roic_spread = ((roic - wk) * 100.0).where(k_ok)
    below_ic = (cap_state == "below_ic")

    # ---- F  Floor -------------------------------------------------------
    # A SPAC is its trust account, so it keeps the floor even though it routes
    # into the financial block that masks NCAV for banks.
    floor_ok = ~route.isin(FIN_ROUTES - {"spac"})
    ncav_f = ((tca - tliab) / shares.where(shares > 0)).where(floor_ok)
    net_cash_ps = (net_cash / shares.where(shares > 0)).where(floor_ok)
    # ONE ROUTE-LEVEL ADDITION TO THE SPEC'S max(NCAV, net cash), and the
    # reason is a filing convention, not a preference. A SPAC's trust is booked
    # as "investments held in trust" — a NON-current asset — so both NCAV and
    # net cash read ~0.2% of price on every shell on the tape, which would make
    # the one lens the spac route ships say nothing on all 115 of them. Book
    # value per share IS the trust less deferred underwriting, so it joins the
    # max on this route alone.
    bv_spac = bvps.where((route == "spac") & (bvps > 0))
    floor_ps = pd.concat([ncav_f, net_cash_ps, bv_spac], axis=1).max(axis=1)
    floor_pct = ((floor_ps / close.where(close > 0)) * 100.0).where(
        floor_ps > 0).clip(0.0, 500.0)
    below_floor = (floor_pct >= 100.0).fillna(False)

    LENS_SER = {"D": div_hurdle, "B": roe_hurdle, "C": norm_prem,
                "P": mult_prem, "E": growth_share, "G": graham_hurdle,
                "K": cap_years, "F": None}

    # ================================================= auto lens + percentile
    print("• auto lens")
    hi_growth = pd.Series([("high_growth" in flags[s]) for s in df.index],
                          index=df.index)
    cyc = rev_vol_hi.fillna(False)
    # Fallback order once the route's own two lenses are unbuildable. It is a
    # fallback, not a preference: the route's pair is always tried first, and
    # the row says which lens it ended on.
    FALLBACK = ["P", "C", "B", "K", "E", "G", "D", "F"]
    # TradingView industry strings whose earnings cycle by nature. Owner-named
    # cases: memory makers must read on the Cycle lens even while growing.
    CYCLICAL_INDUSTRIES = {
        "Semiconductors", "Computer Peripherals", "Computer Processing Hardware",
        "Electronic Components", "Electronic Production Equipment",
        "Steel", "Aluminum", "Other Metals/Minerals", "Precious Metals",
        "Chemicals: Major Diversified", "Chemicals: Agricultural",
        "Oil & Gas Production", "Integrated Oil", "Oil Refining/Marketing",
        "Contract Drilling", "Oilfield Services/Equipment", "Coal",
        "Marine Shipping", "Motor Vehicles", "Auto Parts: OEM", "Homebuilding",
        "Trucking", "Airlines", "Forest Products", "Pulp & Paper",
        "Construction Materials", "Industrial Machinery", "Trucks/Construction/Farm Machinery",
    }
    lens_auto, lens_sec, lens_why, h_val = [], [], [], []
    for s in df.index:
        r = route[s]
        p, q = ROUTE_LENS.get(r, ("P", "C"))
        note = LENS_WHY.get(r, "")
        chain = [p] + ([q] if q else [])
        # OVERLAYS. A cyclical read on its own trailing numbers is read at the
        # top of its cycle; a high-growth name read on trailing earnings power
        # is read as if the growth were not the reason anyone owns it.
        ind = str(df["industry"].get(s) or "")
        if ind in CYCLICAL_INDUSTRIES and r not in ("biotech_loss", "spac"):
            # Cyclical BY INDUSTRY beats the high-growth overlay: a memory or
            # metals name growing 80% is growing because it is at the top of
            # its cycle, and the informative read is where its earnings sit
            # against their own mid-cycle, not what share of the price is growth.
            chain = ["C"] + [c for c in chain if c != "C"]
            note = CYC_LENS_WHY + " (cyclical industry)"
        elif bool(hi_growth.get(s)) and r not in ("biotech_loss", "spac"):
            chain = ["E", "P"] + [c for c in chain if c not in ("E", "P")]
            note = HG_LENS_WHY
        elif bool(cyc.get(s)) and r not in ("biotech_loss", "spac"):
            chain = ["C"] + [c for c in chain if c != "C"]
            note = CYC_LENS_WHY
        chain = chain + [c for c in FALLBACK if c not in chain]

        def buildable(L, s=s):
            if L == "F":
                return pd.notna(floor_pct.get(s))
            ser = LENS_SER.get(L)
            return ser is not None and pd.notna(ser.get(s))
        a = next((c for c in chain if buildable(c)), None)
        b = next((c for c in chain if c != a and buildable(c)), None)
        if a is not None and a not in (p, q):
            note = (note or "") + (" Route lens unbuildable here — read on "
                                   f"{LENS_NAME.get(a, a)} instead.")
        lens_auto.append(a)
        lens_sec.append(b)
        lens_why.append(note)
        ser = LENS_SER.get(a) if a else None
        v = ser.get(s) if ser is not None else None
        h_val.append(float(v) if v is not None and pd.notna(v) else None)

    lens_auto = pd.Series(lens_auto, index=df.index, dtype=object)
    lens_sec = pd.Series(lens_sec, index=df.index, dtype=object)
    lens_why = pd.Series(lens_why, index=df.index, dtype=object)
    h_val = pd.Series(h_val, index=df.index, dtype=float)

    # PERCENTILE POOL. Route x market, but keyed on the LENS as well: a route
    # holds a handful of rows that fell through to a different lens, and a
    # percentile that mixes "years of CAP" with "% premium to peers" is not a
    # percentile of anything. Low = the cheap side, always.
    kk = pd.DataFrame({"l": lens_auto, "r": route, "m": df["market"]})
    key_rm = pd.Series(list(zip(kk["l"], kk["r"], kk["m"])), index=df.index)
    key_r = pd.Series(list(zip(kk["l"], kk["r"])), index=df.index)
    # The floor lens has no signed hurdle to rank — it cannot say "expensive",
    # only "well covered" — so it is ranked on MINUS the floor coverage, which
    # keeps the one invariant the column has to hold: low percentile = the
    # cheap side, whatever lens the row ended on.
    rank_src = h_val.where(lens_auto != "F").fillna(
        (-floor_pct).where(lens_auto == "F"))
    p_rm = rank_src.groupby(key_rm, dropna=False).transform(_pct_rank)
    n_rm = rank_src.groupby(key_rm, dropna=False).transform("count")
    p_r = rank_src.groupby(key_r, dropna=False).transform(_pct_rank)
    h_pct = p_rm.where(n_rm >= MIN_PEER_N, p_r)

    # ==================================================== the Read (vdict)
    print("• read")
    tiers_v2, cells_v2, meta_v2 = load_split_v2()

    def _f(x):
        return None if x is None or not pd.notna(x) else float(x)

    vdict, vwhy = [], []
    for s in df.index:
        L = lens_auto.get(s)
        H, hp = _f(h_val.get(s)), _f(h_pct.get(s))
        cp, npm = _f(cycle_pos.get(s)), _f(norm_prem.get(s))
        cs, bf = cap_state.get(s), bool(below_floor.get(s))
        fp = _f(floor_pct.get(s))
        hname = LENS_H.get(L) or ""
        unit = "pp" if hname in ("div_hurdle", "roe_hurdle", "graham_hurdle") \
            else ("yrs" if hname == "cap_years" else "%")
        one = (L in ONE_SIDED)
        dem = H is not None and hp is not None and hp >= 70 and (one or H > 0)
        low = H is not None and hp is not None and hp <= 30 and (one or H < 0)
        # The row's OWN lens speaks first. For F that is the floor, which has no
        # signed hurdle to percentile — everything else follows the spec order.
        if L == "F" and bf:
            v = "Floor"
            w_ = (f"Liquid assets cover {fp:.0f}% of the price — the floor is "
                  "the read; nothing here ranks the business.")
        # ON THE CYCLE LENS the cycle read is the more specific statement and
        # speaks before the generic hurdle read: "Demanding" on a memory name
        # at 8x mid-cycle earnings is true but hides the reason.
        elif L == "C" and cp is not None and npm is not None \
                and cp >= 1.5 and npm > 0:
            v = "Peak earnings"
            w_ = (f"Earnings are {cp:.1f}x their own 7-year mid-cycle and the "
                  f"stock still trades {npm:+.0f}% above peers on mid-cycle "
                  f"earnings (hurdle percentile {hp:.0f}). The price is paying "
                  "peak earnings a mid-cycle multiple or better.")
        elif L == "C" and cp is not None and npm is not None \
                and cp <= 0.7 and npm < 0:
            v = "Trough"
            w_ = (f"Earnings are {cp:.1f}x their own 7-year mid-cycle and the "
                  f"stock trades {npm:+.0f}% below peers on mid-cycle earnings "
                  f"(hurdle percentile {hp:.0f}) — a trough priced as a trough.")
        elif dem:
            v = "Demanding"
            w_ = (f"{LENS_NAME.get(L, L)} lens: hurdle {H:+.1f}{unit}, the "
                  f"{hp:.0f}th percentile of its route — the price is "
                  "underwriting more than the business is delivering.")
        elif low:
            v = "Priced low"
            w_ = (f"{LENS_NAME.get(L, L)} lens: hurdle {H:+.1f}{unit}, the "
                  f"{hp:.0f}th percentile of its route — the price is asking "
                  "for less than the business is delivering.")
        elif cs == "turnaround":
            v = "Turnaround bet"
            rsp = _f(roic_spread.get(s))
            w_ = ("The price is above invested capital while the return is "
                  f"{rsp:+.1f}pp against the cost of capital — the premium is "
                  "underwriting a recovery, not a spread.")
        elif cs == "below_ic":
            v = "Below IC"
            w_ = ("Enterprise value is below invested capital — the market "
                  "prices the capital as worth less inside the business.")
        elif bf:
            v = "Floor"
            w_ = f"Liquid assets cover {fp:.0f}% of the price."
        else:
            v = "In line"
            if H is not None and hp is not None:
                w_ = (f"{LENS_NAME.get(L, L)} lens: hurdle {H:+.1f}{unit}, the "
                      f"{hp:.0f}th percentile of its route — neither side of "
                      "the trade is being asked for much.")
            elif L:
                w_ = (f"{LENS_NAME.get(L, L)} lens builds, but nothing in the "
                      "route places it — read the cross-lens columns.")
            else:
                w_ = "No lens builds on this row — the inputs are not there."
        vdict.append(v)
        vwhy.append(w_)
    vdict = pd.Series(vdict, index=df.index, dtype=object)
    vwhy = pd.Series(vwhy, index=df.index, dtype=object)

    # ================================================================== emit
    print("• writing")
    def R(x, n=2):
        if x is None:
            return None
        try:
            f = float(x)
        except (TypeError, ValueError):
            return None
        return None if not np.isfinite(f) else round(f, n)

    def RP(x):
        f = R(x, 4)
        if f is None:
            return None
        a = abs(f)
        return round(f, 1) if a >= 100 else (round(f, 2) if a >= 10 else round(f, 3))

    # field -> (series, rounding). PCT1 = a percent or a percentage point, one
    # decimal; MULT = a multiple, two; PRICE = a per-share figure.
    PCT1 = {
        "ddm_g_impl": ddm_g_impl, "dps_g5": dps_g5, "div_hurdle": div_hurdle,
        "g_sust": g_sust, "div_fund_gap": div_fund_gap, "div_yield": div_yield,
        "roe_impl": roe_impl, "roe_act": roe_act, "rote_impl": rote_impl,
        "rote_act": rote_act, "roe_hurdle": roe_hurdle,
        "norm_prem": norm_prem, "n5_prem": n5_prem,
        "mult_prem": mult_prem, "growth_pct": growth_pct, "mult_pct": mult_pct,
        "gvm": gvm, "peg_g_impl": peg_g_impl, "eps_g_fwd": eps_g_fwd,
        "peg_hurdle": peg_hurdle, "growth_share": growth_share,
        "graham_g_impl": graham_g_impl, "eps_g5": eps_g5,
        "graham_hurdle": graham_hurdle, "graham_y": graham_y,
        "roic_spread": roic_spread, "floor_pct": floor_pct,
        "h_val": h_val, "h_pct": h_pct,
    }
    MULT = {
        "pb": pb, "ptbv": ptbv_own, "cycle_pos": cycle_pos, "pe_norm": pe_norm,
        "peer_pe": peer_pe, "ev_ebitda_n5": ev_ebitda_n5,
        "peer_ebitda_n5": peer_eb5, "mult_own": mult_own, "mult_peer": mult_peer,
        "epv_ev": epv_ev, "cap_years": cap_years,
    }
    PRICE = {"eps_n7": eps_n7, "close": close}
    TXT = {"dps_g_basis": dps_g_basis, "book_basis": book_basis,
           "cycle_basis": cycle_basis, "mult_name": mult_name,
           "cap_state": cap_state}
    BIGM = {"ebitda_n5": ebitda_n5}          # millions of the listing currency

    rows = {}
    for s in df.index:
        o = {"route": route[s], "route_why": lens_why[s],
             "sector": df["sector"][s], "industry": df["industry"][s],
             "market": df["market"][s]}
        if lens_auto[s]:
            o["lens_auto"] = lens_auto[s]
        if lens_sec[s]:
            o["lens_secondary"] = lens_sec[s]
        for k, ser in PCT1.items():
            v = R(ser.get(s), 1)
            if v is not None:
                o[k] = v
        for k, ser in MULT.items():
            v = R(ser.get(s), 2)
            if v is not None:
                o[k] = v
        for k, ser in PRICE.items():
            v = RP(ser.get(s))
            if v is not None:
                o[k] = v
        for k, ser in BIGM.items():
            x = ser.get(s)
            if pd.notna(x) and np.isfinite(x):
                o[k] = int(round(float(x) / 1e6))
        for k, ser in TXT.items():
            v = ser.get(s)
            if isinstance(v, str) and v:
                o[k] = v
        if bool(below_floor.get(s)):
            o["below_floor"] = True
        # CONTEXT ONLY — one fair value per lens that HAS one, at the end of the
        # band, never shaded and never a verdict (owner amendment).
        mids = set()
        for L, mid in LENS_FV.items():
            if L == "C" and cycle_basis.get(s) == "ebitda":
                mid = "cca_ebitda_n5"
            if L == "B" and book_basis.get(s) == "rote":
                mid = "ptbv"
            mids.add(mid)
        pm = rm.get(s)
        if isinstance(pm, str):
            mids.add(pm)
        for mid in sorted(mids):
            if mid not in fv:
                continue
            a, b = RP(fv[mid].get(s)), R(up[mid].get(s), 1)
            if a is not None:
                o["fv_" + mid] = a
            if b is not None:
                o["up_" + mid] = b
        o["vdict"] = vdict[s]
        o["vdict_why"] = vwhy[s]
        fl = list(flags[s])
        if fl:
            o["flags"] = fl
        rows[s] = o

    # -------------------------------------------------------------- sectors
    sec_block = []
    agg = pd.DataFrame({"market": df["market"], "sector": df["sector"],
                        "route": route, "h": h_val, "cap": cap_years,
                        "gs": growth_share, "cyc": cycle_pos})
    MIN_SECTOR_N = 5
    for (m, sec, r), g in agg.groupby(["market", "sector", "route"], dropna=False):
        if len(g) < MIN_SECTOR_N:
            continue
        sec_block.append({
            "market": m, "sector": sec, "route": r, "n": int(len(g)),
            "cov": R(float(g["h"].notna().mean() * 100), 1),
            "med_hurdle": R(float(g["h"].median()), 1),
            "med_cap_years": R(float(g["cap"].median()), 1),
            "med_growth_share": R(float(g["gs"].median()), 1),
            "med_cycle_pos": R(float(g["cyc"].median()), 2),
        })
    sec_block.sort(key=lambda x: (x["market"], x["sector"], x["route"]))

    # --------------------------------------------------------- lens metadata
    lens_meta = []
    for l in LENSES:
        cov = int(LENS_SER[l["id"]].notna().sum()) if LENS_SER.get(l["id"]) is not None \
            else int(floor_pct.notna().sum())
        lens_meta.append({**l, "evidence": tiers_v2.get(l["id"], {}),
                          "n": cov,
                          "auto_on": sorted([r for r, (p, q) in ROUTE_LENS.items()
                                             if l["id"] in (p, q)])})
    route_meta = {}
    for r, (p, q) in ROUTE_LENS.items():
        route_meta[r] = {"name": r, "lens_primary": p, "lens_secondary": q,
                         "why": LENS_WHY.get(r, ""),
                         "mult": MULT_LABEL.get(ROUTE_MULT.get(r)),
                         "n": int((route == r).sum())}

    out = {
        "as_of": val.get("as_of") or datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "scanner_as_of": raw.get("as_of"),
        "version": 2,
        "n": len(rows),
        "markets": {m: int(v) for m, v in df["market"].value_counts().items()},
        "gate": (SPLIT_V2_GATE if tiers_v2 else "v2 split pending"),
        "gate_detail": ({"split": meta_v2.get("split"),
                         "as_of": meta_v2.get("as_of"),
                         "n_tests": meta_v2.get("n_tests_scored"),
                         "q_fdr": meta_v2.get("q_fdr"),
                         "file": "valuation-models/split_results_v2.json"}
                        if tiers_v2 else None),
        "method": ("Every model is INVERTED: the lens solves it for the "
                   "assumption that makes today's price fair, sets that against "
                   "what the business has delivered, and reports the gap as a "
                   "HURDLE — positive means the price needs more than is being "
                   "delivered. h_pct is that hurdle's percentile inside the "
                   "row's own lens x route x market pool, low = the cheap side. "
                   "Fair values are carried at the end of each band as context "
                   "for the lens's own model and nothing else."),
        "peer_rule": (f"Peer medians are route x market with at least {MIN_PEER_N} "
                      "positive-denominator names, winsorised 5/95, falling back "
                      "to route worldwide, then sector x market, then sector."),
        "rejected_fields": raw.get("rejected", []),
        "unmapped_industries": unmapped,
        "lenses": lens_meta,
        "routes": route_meta,
        "not_buildable": [{"id": i, "name": n, "approach": a, "why_not": w}
                          for i, n, a, w in NOT_BUILDABLE],
        "sectors": sec_block,
        "rows": rows,
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(out, separators=(",", ":")))
    mb = OUT.stat().st_size / 1e6
    print(f"✓ {OUT} — {len(rows)} rows, {mb:.1f} MB, {time.time() - t0:.0f}s")

    # ---------------------------------------------------------- run report
    us = df["market"] == "US"
    print("\nlens coverage (rows with a hurdle)")
    for l in LENSES:
        ser = LENS_SER[l["id"]]
        ser = floor_pct if ser is None else ser
        print(f"  {l['id']} {l['name']:<15} all {int(ser.notna().sum()):>6} "
              f"({ser.notna().mean() * 100:4.1f}%)   "
              f"US {int(ser[us].notna().sum()):>5} ({ser[us].notna().mean() * 100:4.1f}%)")
    print("\nauto lens:", dict(lens_auto.value_counts(dropna=False)))
    print("routes")
    for r, n in route.value_counts().items():
        print(f"  {r:<14} {n:>5}  lens {ROUTE_LENS.get(r, ('?', '?'))}")
    print("\nvdict:", dict(vdict.value_counts()))
    print("vdict by route:")
    ct = pd.crosstab(route, vdict)
    print(ct.to_string())
    if unmapped:
        print(f"\nunmapped financial/RE industries ({len(unmapped)}): "
              f"{', '.join(unmapped[:40])}")
    if raw.get("rejected"):
        print(f"\nscanner rejected: {raw['rejected']}")
    return (out, df, close, route, lens_auto, h_val, h_pct, vdict,
            {"cycle_pos": cycle_pos, "norm_prem": norm_prem,
             "growth_share": growth_share, "cap_years": cap_years,
             "cap_state": cap_state, "rote_impl": rote_impl,
             "rote_act": rote_act, "roe_hurdle": roe_hurdle,
             "ddm_g_impl": ddm_g_impl, "dps_g5": dps_g5,
             "div_hurdle": div_hurdle, "mult_prem": mult_prem,
             "graham_hurdle": graham_hurdle, "floor_pct": floor_pct})



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true",
                    help="force a scanner pull even if the raw cache is fresh")
    ap.add_argument("--markets", default="",
                    help="comma list, e.g. US,India (default: all 20)")
    a = ap.parse_args()
    mk = [m.strip() for m in a.markets.split(",") if m.strip()] or list(markets.MARKETS)
    bad = [m for m in mk if m not in markets.MARKETS]
    if bad:
        raise SystemExit(f"unknown market(s): {bad}")
    build(mk, refresh=a.refresh)


if __name__ == "__main__":
    main()
