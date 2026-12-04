"""Fundamentals + valuation snapshot for EVERY market the dashboard tracks.

The multi-market successor to fetch_us_fundamentals.py (which is now a thin
shim so existing imports and cron lines keep working). One TradingView scanner
call PER MARKET — flat-sub, no per-use billing — over US, India, Japan, Korea,
Hong Kong, Taiwan, Canada and Singapore.

WHY THIS IS NOT JUST A LOOP OVER fetch_us_fundamentals. Four things break at the
border, and each was measured on the live tape (2026-08-23) rather than assumed:

  1. QUARTERLY FIELDS ARE EMPTY IN INDIA. SEBI does not require a quarterly
     balance sheet, so TradingView's `_fq` columns are 7-12% populated for
     Indian issuers and `free_cash_flow_ttm` is 1.3%. The ANNUAL twins are
     99.5-99.9%. Japan's FCF is 27.6% TTM against 100% FY; Hong Kong's 69% vs
     99%. So every balance-sheet and cash-flow field is requested in BOTH
     bases, TTM preferred, FY as fallback, and the row records which it used
     (`bs_basis`, `cf_basis`) rather than blending two bases silently.
     The income statement is TTM-fresh everywhere and is NOT faked up from FY.

  2. THE TAX RATE IS NOT 21% OUTSIDE THE US. NOPAT = EBIT x (1 - t) sits under
     every ROIC on the tab. At a flat 21% Japanese ROIC is overstated by ~12%
     relative to its true 30.6% burden and Hong Kong's understated. Per-market
     statutory rates now come from markets.py.

  3. PERCENTILES CANNOT POOL ACROSS MARKETS. Median P/B *inside Health Care*:
     Japan 1.61, Canada 1.17, US 3.89, India 6.51 — a 4x spread in one sector.
     A global pool would paint every Japanese name green on value and every
     Indian name red, which is a country bet wearing the label of stock
     selection. Percentiles are cut WITHIN SECTOR x MARKET (suffix `_p`).
     A second, separately-labelled GLOBAL sector percentile (`_g`) ships
     alongside so the cross-market question stays answerable — never blended.

  4. MARKET CAP ARRIVES IN THE LISTING CURRENCY. A shared $300M floor would
     mean $2M in Tokyo and $210k in Seoul, so the floor is converted per market
     through common.usd_divisor() and `mcap` is emitted in USD everywhere.

HONEST COVERAGE LIMITS OUTSIDE THE US, measured at the $300M floor:
  * Earnings-surprise (the one durable anomaly here) is 6-33% populated outside
    the US against 80%. The Surprise column is largely a US column and the tab
    says so.
  * Analyst target / rating: 18-38% outside the US against 80%.
  * India and Japan balance-sheet and cash-flow figures are ANNUAL, fiscal year
    ending March — so ~5 months stale in August, ~11 by the following March.
  * Employees is 13% in Taiwan, so revenue/employee is thin there.

Still a SNAPSHOT, exactly as the US version was: the scanner serves current
values only, so nothing here can be backtested. TTM-vs-last-FY deltas are the
only time dimension one call exposes.

Outputs web/data/fundamentals.json — same shape as before, rows keyed by the
universe symbol (NVDA, RELIANCE.NS, 7203.T), so the front-end merge is
unchanged. `sectors` is now a list of per-MARKET sector aggregates.
"""
import json
import re
import ssl
import sys
import time
import urllib.request
import warnings
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

warnings.filterwarnings("ignore", message="All-NaN slice encountered")
warnings.filterwarnings("ignore", message="Mean of empty slice")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common
import float_overrides
import gdp as gdp_mod
import markets
import share_classes
from share_classes import line_name_tokens, norm_name, same_company_name

try:                                        # macOS python.org builds ship no CA
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except Exception:                           # noqa: BLE001
    CTX = ssl.create_default_context()

UA = "Mozilla/5.0"
US_SCAN = config.DATA_DIR / "us_scan.json"
TV_MAP = config.DATA_DIR / "tv_symbol_map.json"
OUT = config.WEB_DATA_DIR / "fundamentals.json"

MIN_MCAP = 300e6                            # USD, converted per market
MIN_SECTOR_N = 8                            # below this a percentile is noise
MIN_GLOBAL_N = 30                           # global pool needs more, not less
MIN_KEEP_FRAC = 0.5                         # refuse to overwrite a good file
MAX_FAILED_SHARE = 0.02                     # ...or one missing failed markets this big

# TradingView throttles anonymous callers by returning HTTP 200 with an EMPTY
# data array and nulls in fundamental columns — never an error status. Per
# market, not global: the US returns ~5k rows and Korea ~570, so one shared
# floor would either miss a throttled US or reject a healthy Korea. Mirrors
# fetch_intl_universe.MIN_ROWS_MARKET.
MIN_SCAN_ROWS = {"US": 2500, "India": 500, "Japan": 800, "Korea": 250,
                 "Hong Kong": 400, "Taiwan": 300, "Canada": 300,
                 "Singapore": 80,
                 # Europe, 2026-08-30 — ~60% of each market's OBSERVED scan size.
                 # These are not optional: the fallback floor is 100, and the
                 # Netherlands legitimately scans 77 rows (Amsterdam is 63 names
                 # above the size floor), so it was retried four times and then
                 # skipped as "throttled" on its first run. A small market is not
                 # a throttled one, and the guard has to be able to tell them apart.
                 "UK": 900, "Germany": 600, "France": 130, "Switzerland": 200,
                 # Italy 600 -> 80 (2026-10-17): the MIL-only scan answers 132 rows,
                 # totalCount 132 (126 primaries), every run since 10-16 -- TradingView
                 # stopped listing the ~1,000 foreign re-listings it used to file under
                 # MIL (1,117 scanned -> 129 joined on 09-07). A complete reply, not a
                 # throttle: the 600 floor skipped Italy whole (C3 130 -> 0 rows).
                 "Netherlands": 45, "Italy": 80, "Spain": 75, "Sweden": 220,
                 "Denmark": 55, "Norway": 100, "Poland": 80, "Finland": 60,
                 # Australia (2026-09-07): this scan MEASURED 401 rows above
                 # the floor (350 primary + 51 not, 372 stock + 29 dr) — set off
                 # the scan's own size, not the universe's 344, because this
                 # layer keeps non-primary lines and depositary receipts that
                 # fetch_intl_universe drops.
                 "Australia": 240,
                 # China measured 5,140 rows on this scan 2026-09-07
                 # (stock+dr, no is_primary filter); ~60% of that.
                 "China": 3000}

# --- columns --------------------------------------------------------------
# Every name was probed against the live endpoint. TradingView silently returns
# null for a column it does not know, so a wrong spelling looks exactly like an
# unpopulated market — which is why the fallbacks below are measured, not
# guessed. The field CATALOGUE is identical on every market endpoint (3,771
# fields, byte-identical US vs India via /metainfo); only POPULATION differs.
COLS_BASE = [
    "name", "close", "market_cap_basic", "currency", "exchange",
    # The three closes before `close`, so fresh_cap() can tell which close
    # TradingView struck market_cap_basic on (it is often not the latest).
    "close[1]", "close[2]", "close[3]",
    "float_shares_percent_current",
    # IDENTITY, for cross-listing de-duplication. `logoid` is TradingView's
    # per-company key and is identical on every line of one company — the SIX
    # and the OTC ADR line of Nestle both carry "nestle" — which `is_primary`
    # is NOT: it reads False on Nestle, Roche and Novartis on their own home
    # exchange, so it cannot be used for this. `country` is the company's
    # DOMICILE rather than the venue, which is what decides where the cap
    # belongs. See mark_duplicates().
    "logoid", "country",
    # ...and the two that split an A+H company by share class (share_classes.py):
    # the name that pairs an H line with its A line when the logoid does not,
    # and the per-line share count that sizes each class. Both 100% populated
    # on every market endpoint (probed 2026-09-17).
    # `total_shares_outstanding` carries a second job since 2026-09-18: two
    # ordinary lines of one company report the SAME count, which is the one
    # identity test mark_duplicates() has that does not move with the clock.
    "description", "total_shares_outstanding",
    # WHICH LINE, once a merge is decided. `type` separates an ordinary line
    # from a depositary receipt and `subtype` marks a preferred line — a
    # company should not be represented in a total by its ADR, its preferred
    # or (Polestar, until 2026-09-18) its WARRANT line. `is_primary` names the
    # main listing and settles the only question left when one share class
    # trades on two venues. None of the three may be used to FIND duplicates:
    # is_primary reads False on Nestle and Roche at home (see `logoid` above),
    # and type/subtype say nothing about which company a line belongs to.
    # All three 100% populated on every market endpoint (probed 2026-09-18).
    "is_primary", "type", "subtype",
    # valuation
    "price_earnings_ttm", "price_sales_current",
    "enterprise_value_to_revenue_ttm", "enterprise_value_current",
    "earnings_per_share_forecast_next_fy", "fiscal_period_end_fy",
    "eps_estimate_ntm",      # next-twelve-months consensus EPS (FWD_NTM_MARKETS)
    # growth (income statement — TTM works in every market)
    "total_revenue_yoy_growth_ttm", "total_revenue_yoy_growth_fy",
    "earnings_per_share_diluted_yoy_growth_ttm", "net_income_yoy_growth_ttm",
    # margins (income statement)
    "gross_margin_ttm", "operating_margin_ttm", "operating_margin_fy",
    # absolutes (income statement)
    "ebit_ttm", "ebitda_ttm", "net_income_ttm", "total_revenue_ttm",
    # shareholder return
    "dividends_yield_current", "buyback_yield", "dividend_payout_ratio_ttm",
    # catalyst / sentiment — US-dense, sparse elsewhere (stated in `method`)
    "eps_surprise_percent_fq", "revenue_surprise_percent_fq",
    "recommendation_mark", "recommendation_total",
    "price_target_average", "price_target_high", "price_target_low",
    # context
    "beta_1_year", "research_and_dev_ratio_ttm", "number_of_employees_fy",
]

# (canonical, preferred TTM/FQ column, FY fallback column). The FY twin is what
# rescues India entirely and Japan/Hong Kong's cash-flow half.
FALLBACK = [
    # balance sheet
    ("total_assets",     "total_assets",         "total_assets_fy"),
    ("total_equity",     "total_equity_fq",      "total_equity_fy"),
    ("total_debt",       "total_debt",           "total_debt_fy"),
    ("net_debt",         "net_debt_fq",          "net_debt_fy"),
    ("current_ratio",    "current_ratio_fq",     "current_ratio_fy"),
    ("de",               "debt_to_equity_fq",    "debt_to_equity_fy"),
    ("pb",               "price_book_fq",        "price_book_ratio"),
    # cash flow
    ("fcf",              "free_cash_flow_ttm",   "free_cash_flow_fy"),
    ("fcf_margin",       "free_cash_flow_margin_ttm", "free_cash_flow_margin_fy"),
    ("fcf_g",            "free_cash_flow_yoy_growth_ttm",
                         "free_cash_flow_yoy_growth_fy"),
    # income-statement growth. Added 2026-09-01: these three had NO fallback
    # while fcf_g above did, and the gap fell almost entirely on RECENT IPOs —
    # a company listed inside the last four quarters has no prior-year TTM for
    # TradingView to difference, so every _ttm growth column comes back null
    # while the _fy twin is populated. 744 of 10,087 shipped rows carried no
    # rev_g; 21 of India's 23 had an FY figure sitting unused, and they are the
    # fastest growers on that tape (Ather +62.8%, Lenskart +35.4%, Meesho
    # +34.5%, Sai Life +27.4%). A blank there does not read as "newly listed",
    # it reads as "no growth", and it also voided g_score, rule40 and garp for
    # the whole cohort.
    # THE FY BASIS IS NOT INTERCHANGEABLE WITH TTM, so two things deliberately
    # do NOT consume the fallback: `rev_accel` (TTM-minus-FY would collapse to
    # a fake 0.0) and `rev_prev_u`/`ni_prev_u` (the sector Sum/Sum aggregates,
    # whose numerator is TTM revenue — a mixed basis there would silently move
    # a whole sector's weighted growth). Both re-read the strict _ttm column.
    ("rev_g",            "total_revenue_yoy_growth_ttm",
                         "total_revenue_yoy_growth_fy"),
    ("eps_g",            "earnings_per_share_diluted_yoy_growth_ttm",
                         "earnings_per_share_diluted_yoy_growth_fy"),
    ("ni_g",             "net_income_yoy_growth_ttm",
                         "net_income_yoy_growth_fy"),
    # returns — vendor field, used only as a fallback for the computed ROIC
    ("roe",              "return_on_equity",     "return_on_equity_fy"),
]
# debt growth has no FY twin under any spelling probed; it simply goes null
# where the quarterly balance sheet is absent rather than being invented.
COLS_EXTRA = ["total_debt_yoy_growth_fq"]
# Diluted EPS by fiscal year, NEWEST FIRST ([0] = earnings_per_share_diluted_fy,
# split-adjusted: NVDA's FY22 reads 0.17). The growth leg of PEG (2026-11-21).
# The scanner serves it as a LIST; scan() turns it into two scalars at once.
EPS_FY_H = "earnings_per_share_diluted_fy_h"
COLS_EXTRA += [EPS_FY_H]
PEG_G_CAP = 50.0     # %/yr; see build()

# THE INCOME STATEMENT, FY WHEN TTM IS ABSENT (2026-10-06). TradingView nulls
# EVERY _ttm income-statement column at once on a company whose newest period
# it has indexed but not populated. Measured on the live tape 2026-10-06 on the
# semi-annual reporters: fiscal_period_end_fh reads 2026-06-30 while
# total_revenue_fh is null, and total_revenue_ttm, net_income_ttm, ebit_ttm,
# price_earnings_ttm, operating_margin_ttm and dividend_payout_ratio_ttm all
# come back null together, while every FY2025 twin is populated (BME:YATO,
# GGC, MCM; EURONEXT:EXA, TFI; Stellantis on all three venues; LSE:CAN, GKP).
# The 2026-10-02 close lost P/S, P/E, margins and payout on 16 Spanish names
# that had them on 09-17 (Spain 3% -> 20% null), plus ~40 more across France,
# Taiwan, the US, Italy and the UK — with the last reported full year sitting
# unused in the same reply.
# The switch is PER ROW and PER STATEMENT, never per field: a row takes its
# income statement from the FY columns only when its TTM statement is ABSENT
# (revenue AND net income both null) and a fresh FY one exists. A per-field
# fillna would be wrong twice: TradingView nulls price_earnings_ttm for a
# LOSS-MAKER, so filling it from a profitable FY would print a P/E for a company
# currently losing money; and TTM revenue under an FY EBIT is a margin from two
# different years. Recorded per row as is_basis = "FY" (absent otherwise), the
# income-statement twin of bs_basis / cf_basis. Same exclusions as FALLBACK:
# rev_accel and opm_delta (TTM minus FY would read a fabricated 0.0) and
# rev_prev_u / ni_prev_u (strict TTM growth) never see the FY figures.
IS_FY = [
    # canonical       TTM column                      FY twin
    ("rev",          "total_revenue_ttm",            "total_revenue_fy"),
    ("ni",           "net_income_ttm",               "net_income_fy"),
    # ebit_ttm equals oper_income_ttm to the unit (AAPL, KO, MSFT, CAT, ITX,
    # IBE probed 2026-10-06); `ebit_fy` is unpopulated under that spelling.
    ("ebit",         "ebit_ttm",                     "oper_income_fy"),
    ("ebitda",       "ebitda_ttm",                   "ebitda_fy"),
    ("gross_margin", "gross_margin_ttm",             "gross_margin_fy"),
    ("op_margin",    "operating_margin_ttm",         "operating_margin_fy"),
    ("payout",       "dividend_payout_ratio_ttm",    "dividend_payout_ratio_fy"),
    ("rnd",          "research_and_dev_ratio_ttm",   "research_and_dev_ratio_fy"),
]
# FY end + 12 months + a 3-month filing window. Past that the next FY is
# overdue, and the old one is history rather than a stand-in for "trailing".
IS_FY_MAX_AGE_D = 456
_IS_FY_KEYS = ["total_revenue_ttm", "net_income_ttm", "total_revenue_fy",
               "net_income_fy", "fiscal_period_end_fy"]


def income_statement_cols(canons=None):
    """Scanner columns income_statement() reads, for a caller's COLS."""
    pairs = [p for p in IS_FY if canons is None or p[0] in canons]
    return list(dict.fromkeys(_IS_FY_KEYS + [c for _, t, f in pairs for c in (t, f)]))


def income_statement(n, canons=None):
    """(is_fy, {canonical: Series}) — the IS_FY switch, shared with
    fetch_valuation so the two faces cannot disagree on one company's basis.
    `n` maps a scanner column name to a numeric Series."""
    fy_end = pd.to_datetime(n("fiscal_period_end_fy"), unit="s", errors="coerce")
    fresh = fy_end >= (pd.Timestamp(datetime.now(timezone.utc).date())
                       - pd.Timedelta(days=IS_FY_MAX_AGE_D))
    is_fy = (n("total_revenue_ttm").isna() & n("net_income_ttm").isna()
             & (n("total_revenue_fy").notna() | n("net_income_fy").notna())
             & fresh)
    return is_fy, {c: n(t).mask(is_fy, n(f)) for c, t, f in IS_FY
                   if canons is None or c in canons}

# dict.fromkeys is an order-preserving dedupe: a column may legitimately appear
# in BOTH COLS_BASE (something reads it directly) and FALLBACK (something else
# reads it through the TTM/FY pair). Sending it twice makes the scanner reply
# with duplicate columns, and a DataFrame with duplicate labels raises on the
# first `df[col]` — so this is a correctness guard, not tidiness.
COLS = list(dict.fromkeys(COLS_BASE + COLS_EXTRA + sorted(
    {c for _, a, b in FALLBACK for c in (a, b)}) + income_statement_cols()
    + ["earnings_per_share_diluted_fy"]))

# Which canonical fields decide each basis flag.
BS_KEYS = ["total_assets", "total_equity", "total_debt", "net_debt"]
CF_KEYS = ["fcf"]

MIN_IC_ASSETS = 0.05        # invested capital under 5% of assets -> no denominator
MAX_ROIC = 200.0            # beyond this the ratio is arithmetic, not information


def roic_net(mcap, ev, debt, equity, ebit, assets, tax):
    """NOPAT / invested capital, net of cash. Percent.

    Unchanged from the US version except that `tax` is now REQUIRED and comes
    from markets.py — a flat 21% is a US answer, and this ratio is the input to
    the reverse DCF's terminal value, so the error compounds.

    NET OF CASH is the substantive choice: invested capital is what is at work
    IN THE BUSINESS, and a treasury portfolio is not. Two guards, because any
    ratio explodes as its denominator approaches zero — a floor on the capital
    base (removes small-denominator artefacts) and a cap on the result (nobody
    can read the difference between 400% and 2,000%, and leaving them in
    flattens the percentile scale for every other name in the sector).
    """
    cash = (mcap + debt.clip(lower=0) - ev).clip(lower=0)
    ic = debt.clip(lower=0) + equity - cash
    thin = ~(ic > MIN_IC_ASSETS * assets.where(assets > 0))
    r = 100 * (ebit * (1 - tax)) / ic.where(ic > 0)
    return r.where(~thin & (r.abs() <= MAX_ROIC))


# EV-based multiples, gross/FCF margin and EBITDA leverage are structurally
# meaningless where borrowing IS the business model. Nulled, not displayed.
# THIS NOW FIRES FOR INDIA TOO: India was the only region still carrying
# TradingView's raw taxonomy ("Finance"), so the mask could never match and
# every Indian bank rendered EV/Sales and ROIC as if it were an operating
# company. fix_india_sectors.py put universe.csv on GICS-11.
MASK_SECTORS = {"Financials", "Real Estate"}
MASKED_FIELDS = ["ev_s", "ebit_ev", "fcf_yield", "gross_margin", "fcf_margin",
                 "nd_ebitda", "fcf_conv", "rule40", "roic"]
# The LEVELS behind the weighted sector aggregates have to be masked on exactly
# the same rule, or a bank's enterprise value would re-enter the sector total
# through the back door and reinstate the number the ratio mask just removed.
MASKED_LEVELS = ["ev_u", "ebitda_u", "netdebt_u", "fcf_u", "ic_u", "nopat_u"]

PCT_FIELDS = {
    "fwd_pe": False, "pe": False, "peg": False, "ps": False, "pb": False, "ev_s": False,
    "fcf_yield": True, "ebit_ev": True,
    "rev_g": True, "eps_g": True, "rev_accel": True, "opm_delta": True,
    "gross_margin": True, "op_margin": True, "fcf_margin": True,
    "roic": True, "roe": True, "fcf_conv": True,
    "de": False, "nd_ebitda": False, "current_ratio": True,
    "surprise": True, "upside": True, "shy": True, "rule40": True,
}


def market_floor_usd(mkey):
    """USD cap floor for a market — the SAME floor its universe was built at.

    fetch_intl_universe.MARKETS may override the shared MIN_MCAP per market
    (Singapore is USD 150M, because the whole SGX tape is 538 names and a 300M
    floor leaves 167). Scanning this layer at 300M while the universe was built
    at 150M does not just shrink a pool — it puts every name between the two
    floors on the Rotation tab with EMPTY fundamentals and EMPTY capital
    columns, silently. Measured 2026-08-24: 48 of Singapore's 198 names, all of
    them between USD 150M and USD 300M, were in rotation.json and absent from
    both fundamentals.json and valuation.json. One source of truth instead of
    two constants that agree until someone changes one.
    """
    try:
        from fetch_intl_universe import MARKETS as _UNI
    except Exception:                        # noqa: BLE001 keep the layer standalone
        return MIN_MCAP
    return _UNI.get(mkey, {}).get("min_mcap_usd", MIN_MCAP)


def scan(mkey):
    """One scanner call for one market. Returns a DataFrame, or raises."""
    m = markets.MARKETS[mkey]
    floor = market_floor_usd(mkey) * _local_per_usd(mkey)
    filt = [
        {"left": "market_cap_basic", "operation": "egreater", "right": floor},
        {"left": "type", "operation": "in_range", "right": ["stock", "dr"]},
    ]
    if m["exchanges"]:
        filt.append({"left": "exchange", "operation": "in_range",
                     "right": m["exchanges"]})
    body = json.dumps({
        "columns": COLS, "filter": filt, "range": [0, 9000],
        "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"},
        "markets": [m["scan"]],
    }).encode()
    url = f"https://scanner.tradingview.com/{m['scan']}/scan"
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/json", "User-Agent": UA})
    need = MIN_SCAN_ROWS.get(mkey, 100)
    data = []
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=90, context=CTX) as r:
                payload = json.load(r)
            data = payload.get("data", [])
            # A throttled response is a successful HTTP 200 carrying nothing, so
            # it must be raised into the retry path or it sails straight through.
            if len(data) < need:
                raise RuntimeError(
                    f"only {len(data)} rows (expected >{need}) — throttled")
            break
        except Exception as e:                       # noqa: BLE001
            if attempt == 3:
                raise
            wait = 15 * (attempt + 1)                # a throttle outlasts 3s
            print(f"    {mkey}: {type(e).__name__} ({e}) — retry "
                  f"{attempt + 2}/4 in {wait}s")
            time.sleep(wait)
    df = pd.DataFrame([d["d"] for d in data], columns=COLS)
    df["tv"] = [d["s"] for d in data]
    # A list cell would break every hash, dedupe and groupby downstream, so the
    # FY EPS history never leaves this function: latest FY and three FYs back.
    _h = df.pop(EPS_FY_H)
    _at = lambda a, i: (a[i] if isinstance(a, list) and len(a) > i else None)  # noqa: E731
    df["_eps_fy0"] = [_at(a, 0) for a in _h]
    df["_eps_fy3"] = [_at(a, 3) for a in _h]
    return df


_DIV_CACHE = {}


def _local_per_usd(mkey):
    """Listing-currency units per USD for a market (1.0 for the US)."""
    if mkey not in _DIV_CACHE:
        suf = next((s for s in markets.MARKETS[mkey]["suffixes"] if s), "")
        _DIV_CACHE[mkey] = common.usd_divisor("X" + suf) if suf else 1.0
    return _DIV_CACHE[mkey]


def norm_us(s):
    """TradingView writes multi-class US tickers with a dot (BRK.B); the
    universe writes them with a dash (BRK-B). US ONLY — applying this to
    'RELIANCE.NS' would produce 'RELIANCE-NS' and drop every Indian name."""
    return str(s or "").replace(".", "-").upper()


def joins():
    """(tv -> universe symbol, universe symbol -> sector, symbol -> region).

    Joining on the dashboard's OWN taxonomy rather than re-deriving one is
    deliberate: it guarantees this tab's sector bands are the SAME bands the
    rotation table groups by. Display, masking and percentile pool must all
    read one source, and that source is whatever the rotation tab shows.

    US comes from us_scan.json (exact TV ticker per name); every other market
    from tv_symbol_map.json, which covers 100% of the non-US universe.
    """
    sym_by_tv, sec_by_sym, reg_by_sym = {}, {}, {}

    if US_SCAN.exists():
        for sym, v in json.loads(US_SCAN.read_text()).items():
            if v.get("tv"):
                sym_by_tv[v["tv"]] = sym
    if TV_MAP.exists():
        for sym, tv in (json.loads(TV_MAP.read_text()).get("map") or {}).items():
            if tv:
                sym_by_tv.setdefault(tv, sym)

    if config.UNIVERSE_CSV.exists():
        import csv
        with open(config.UNIVERSE_CSV, newline="") as f:
            for row in csv.DictReader(f):
                sym, sec = row.get("symbol"), row.get("sector")
                if not sym or not sec:
                    continue
                sec_by_sym[sym] = sec
                reg_by_sym[sym] = row.get("region") or "US"
    if not sec_by_sym:
        raise SystemExit("no universe.csv — run fetch_us_universe.py first")
    return sym_by_tv, sec_by_sym, reg_by_sym


# --- FRESH CAP (2026-10-28) ---------------------------------------------------
# TradingView strikes `market_cap_basic` on an EARLIER close than the `close` it
# serves in the same row. Measured on the 06:18 SGT run of 2026-10-28, over the
# names that moved more than 3% on the last session (so the two closes cannot be
# confused): cap / shares sat on the PREVIOUS close for 96% of China, 90% of Hong
# Kong and 100% of India, against 9% of the US. Mid-session it is two closes
# back (China at 11:18 SGT matched close[2]). SIMO showed $6.41B, its 10-26
# close of 189.18 x 33.9M shares, beside its 10-27 close of 204.17: $6.92B.
# The error is the stock's last move, so a 15% day showed a cap 15% off, and it
# fed every size, weight, P/S, FCF yield and peer band on the site.
#
# THE FIX scales the cap by the move since the close it was struck on:
# cap x close / close[k]. k is read per row where cap / total_shares_outstanding
# lands on one of close .. close[3] within CAP_TOL; where it lands on none (the
# share count is a different base from the cap's), the market's usual k is used.
# `market_cap_calc` (close x total_shares_outstanding) is NOT the fix: on recent
# A-share listings and H-share companies that count is the TRADABLE shares only,
# so it halves Sigmastar, Linktel, Yandong and Biren. The cap's own share base
# is the whole company, and it stays.
# P/E and P/B are already struck on the served close (close / EPS reproduces
# price_earnings_ttm exactly) and need nothing. EV is the same stale cap plus net
# debt and minorities (EV - cap = net_debt exactly on SIMO, MXL, Biren), so it
# moves by the same amount as the cap.
CAP_TOL = 0.003         # cap / shares within 0.3% of a close = struck on it
CAP_LAGS = 3            # close[1] .. close[3] are fetched (see COLS_BASE)
CAP_MODE_MIN = 20       # rows a market needs read cleanly before its usual k is trusted
CAP_MODE_SHARE = 0.6    # ...and the share of them that must agree on one k
CAP_MODE_PRIOR = 0.015  # a row keeps the usual k while its close is within 1.5%
CAP_MAX_MOVE = 3.0      # a rescale beyond 3x (a split between the closes) is refused
CAP_LAG = {}            # market -> what fresh_cap() did, shipped as env["cap_lag"]

# FORWARD P/E BASIS, PER MARKET (2026-10-30). In these markets Fwd P/E is close
# / consensus EPS for the NEXT TWELVE MONTHS (`eps_estimate_ntm`: the next four
# quarters still to be reported, the figure TradingView's own
# `price_earnings_fwd` divides by); everywhere else it stays close / next-FY
# EPS. Next-FY EPS is the next fiscal year TO BE REPORTED, so down one column
# its horizon ran from a year already closed (AAPL in October) to eleven
# months out (MU), and late in a year it is mostly booked quarters, one-offs
# included: GOOGL's FY2026 EPS of 19.91 carried three reported quarters with
# large investment gains against 13.79 for the next twelve months (14.3x
# against 20.6x). Twelve months is one horizon for every company and rolls a
# quarter at a time instead of jumping at a year-end.
# TradingView serves the twelve-month figure for most names in only a few
# markets. Measured 2026-10-30 on the JOINED universe, as the share of names
# with a positive next-FY EPS that also carry one: US 97%, Australia 91%,
# Canada 87%, Taiwan 81%; Norway 76%, Sweden 60%, Denmark 57%, Finland 56%,
# UK 43%, Korea 38%, Germany 35%, Spain 31%, France / Italy / Netherlands 29%,
# Switzerland / Hong Kong 28%, Singapore 26%, India 24%, Japan 22%, China 13%,
# Poland 8%. (A scan of each market's biggest LINES reads the UK at 97% and
# Germany at 94% — those are foreign companies' secondary lines, which the
# universe join drops.) Mixing the bases inside one market biases its
# within-sector percentiles — the twelve-month names, mostly the large caps,
# read 6-8% cheaper for the extra half-year of growth they carry — so a
# market moves only once 80% of its names have the figure; inside a moved
# market a name without one keeps next-FY EPS and is left unflagged, which the
# tab tags with its fiscal year. Rows on twelve months carry fwd_basis = "12M"
# (absent = next FY, the pre-2026-10-31 meaning). The two figures are on one
# accounting basis: where a fiscal year has just begun they agree (77 of 78 US
# names within 10%; MU 5.32 vs 5.34). Each run logs every market's coverage,
# with a WARN if a listed market falls below 70%.
FWD_NTM_MARKETS = frozenset({"US", "Australia", "Canada", "Taiwan"})
FWD_NTM_COV = {}        # market -> twelve-month coverage over joined names, env["fwd_ntm_cov"]


def fresh_cap(df, mkey):
    """market_cap_basic moved to the served close, in listing currency.

    Returns (cap, factor). Also records a per-market summary in CAP_LAG."""
    n = lambda c: (pd.to_numeric(df[c], errors="coerce")  # noqa: E731
                   if c in df.columns else pd.Series(np.nan, index=df.index))
    minor = markets.MARKETS[mkey].get("minor_unit", 1.0)
    cap = n("market_cap_basic")
    shs = n("total_shares_outstanding")
    # Major units per share on both sides: the LSE quotes `close` in pence but
    # its cap in pounds.
    px = (cap / shs.where(shs > 0)).to_numpy(float)
    closes = np.column_stack([
        (n("close" if k == 0 else f"close[{k}]") / minor).to_numpy(float)
        for k in range(CAP_LAGS + 1)])
    closes[~(closes > 0)] = np.nan
    with np.errstate(invalid="ignore", divide="ignore"):
        err = np.abs(np.log(px[:, None] / closes))
    err = np.where(np.isnan(err), np.inf, err)
    order = np.sort(err, axis=1)
    best = np.argmin(err, axis=1)
    clean = order[:, 0] < CAP_TOL
    # The market's usual k comes only from rows where ONE close fits: when two
    # closes sit within the tolerance the price did not move and says nothing.
    sure = clean & (order[:, 1] >= CAP_TOL)
    ks, cnt = np.unique(best[sure], return_counts=True)
    mode = 0
    if cnt.sum() >= CAP_MODE_MIN and cnt.max() / cnt.sum() >= CAP_MODE_SHARE:
        mode = int(ks[np.argmax(cnt)])
    # A row overrides its market's usual k only when that close is clearly wrong
    # for it. Share counts sit up to ~1-2% off the cap's own base on A-shares, so
    # a 0.3% fit to another close is often a coincidence: Yangjie (300373) fit
    # today's price on 2026-10-28 only because it had climbed back to its 10-26
    # level, while its cap sat on the 10-26 close like the rest of China.
    near_mode = err[np.arange(len(best)), mode] < CAP_MODE_PRIOR
    k = np.where(clean & ~near_mode, best, mode)
    struck = closes[np.arange(len(k)), k]
    with np.errstate(invalid="ignore", divide="ignore"):
        factor = closes[:, 0] / struck
    ok = np.isfinite(factor) & (factor >= 1 / CAP_MAX_MOVE) & (factor <= CAP_MAX_MOVE)
    refused = int((np.isfinite(factor) & ~ok).sum())
    factor = np.where(ok, factor, 1.0)
    moved = np.abs(factor - 1) > 1e-9
    adj = np.abs(factor[moved] - 1) * 100
    CAP_LAG[mkey] = {
        "usual_k": mode, "read": int(clean.sum()), "rows": int(len(k)),
        "rescaled": int(moved.sum()),
        "median_adj_pct": round(float(np.median(adj)), 2) if adj.size else 0.0,
        "max_adj_pct": round(float(adj.max()), 1) if adj.size else 0.0,
        "refused": refused,
    }
    factor = pd.Series(factor, index=df.index)
    return cap * factor, factor


def derive(df, mkey):
    """Everything TradingView does not serve, computed from what it does."""
    n = lambda c: pd.to_numeric(df[c], errors="coerce")   # noqa: E731

    # --- TTM preferred, FY fallback, basis recorded ----------------------
    v, from_fy = {}, {}
    for canon, ttm_col, fy_col in FALLBACK:
        a, b = n(ttm_col), n(fy_col)
        v[canon] = a.fillna(b)
        from_fy[canon] = a.isna() & b.notna()

    fx = _local_per_usd(mkey)
    # MINOR-UNIT NORMALISATION. The London Stock Exchange quotes in PENCE while
    # reporting per-share fundamentals (consensus EPS, book value) in POUNDS, so
    # `close / fwd_eps` came out exactly 100x too high — AstraZeneca read a
    # forward P/E of 1,590 against a true 15.9. Normalising close here fixes
    # every field derived from it in one place; TradingView's own served ratios
    # (pe, pb, ev_s, fcf_yield) are internally consistent and untouched.
    close = n("close") / markets.MARKETS[mkey].get("minor_unit", 1.0)
    # Cap and EV moved to the served close (fresh_cap above): TradingView strikes
    # both on an earlier close for most non-US rows. EV moves by the cap's change.
    mcap_tv = n("market_cap_basic")
    mcap_loc, _cap_factor = fresh_cap(df, mkey)
    ev_tv = n("enterprise_value_current")
    ev_loc = ev_tv + (mcap_loc - mcap_tv)
    # Income statement: TTM, or the WHOLE last FY where the TTM statement is
    # absent (IS_FY above). The strict TTM levels stay for the growth aggregates.
    is_fy, inc = income_statement(n)
    ebit, ebitda = inc["ebit"], inc["ebitda"]
    ni, rev = inc["ni"], inc["rev"]
    ni_ttm, rev_ttm = n("net_income_ttm"), n("total_revenue_ttm")
    fcf = v["fcf"]

    out = pd.DataFrame(index=df.index)
    out["close"] = close
    # Carried untouched for mark_duplicates(), which can only run once every
    # market is in one frame — a cross-listing is by definition invisible to
    # the market that holds one half of it.
    out["logoid"] = df["logoid"] if "logoid" in df.columns else None
    out["dom"] = df["country"] if "country" in df.columns else None
    # Identity for the empty-logoid fallback key and the A+H class split. Not
    # shipped per row (ROW_FIELDS); they reach disk only in identity_lines.json.
    out["desc"] = df["description"] if "description" in df.columns else None
    out["shs"] = (n("total_shares_outstanding")
                  if "total_shares_outstanding" in df.columns else np.nan)
    # Line type / primary flag, for the survivor chain in mark_duplicates().
    out["typ"] = df["type"] if "type" in df.columns else None
    out["sub"] = df["subtype"] if "subtype" in df.columns else None
    out["prim"] = df["is_primary"] if "is_primary" in df.columns else None
    # ONE CURRENCY FOR SIZE. Ratios below are currency-neutral and need no
    # conversion; absolute levels do, or the $300M floor means $2M in Tokyo.
    out["mcap"] = mcap_loc / fx
    # TradingView's own cap, unmoved, for mark_duplicates() only (not shipped).
    # Its cap windows are an IDENTITY test: TV copies ONE company cap onto every
    # line of it, so two lines match. fresh_cap() can only move a line whose own
    # closes reveal the strike, and a foreign line's cannot (SKHY trades in New
    # York, its cap sits on Seoul's close), so the moved caps drift apart: in the
    # 2026-10-28 test 16 cross-listings came apart, SK Hynix's $697B among them.
    out["mcap_id"] = mcap_tv / fx

    # FREE FLOAT, and why it is not a refinement. Full cap answers "how big is
    # this business"; it is the WRONG denominator for "what share of this
    # market can actually be bought", which is what a weight column is for and
    # what every index provider float-adjusts to get. Outside the US the gap is
    # not a rounding error: on the India tape LIC is 10% float against HDFC
    # Bank's 100%, so a full-cap weight ranked LIC (1.24%) ABOVE Infosys
    # (1.08%) when its real Nifty 500 weight is a twentieth of Infosys'. Same
    # distortion, smaller, on the Korean chaebol and the Hong Kong SOEs.
    # Carried as a FACTOR rather than replacing mcap, because the two numbers
    # answer different questions and the board now shows both.
    flt = n("float_shares_percent_current").clip(lower=0, upper=100)
    out["float_pct"] = flt
    out["mcap_ff"] = mcap_loc * flt / 100 / fx

    # --- valuation ------------------------------------------------------
    # Forward P/E: close / consensus EPS for the NEXT TWELVE MONTHS in
    # FWD_NTM_MARKETS (fwd_basis "12M"), close / next-FY EPS elsewhere and for
    # a name there with no twelve-month figure (see FWD_NTM_MARKETS). Each
    # reproduces TradingView's own ratio (price_earnings_fwd; the non-GAAP
    # next-FY P/E). It is the primary multiple because trailing P/E is far
    # thinner — a trailing-P/E screen silently deletes the loss-making-today,
    # profitable-on-consensus growth cohort. A negative twelve-month figure is
    # a forecast loss and stays blank: it never falls back to a positive FY.
    eps_fy = n("earnings_per_share_forecast_next_fy")
    eps_ntm = (n("eps_estimate_ntm") if "eps_estimate_ntm" in df.columns
               else pd.Series(np.nan, index=df.index))
    use_ntm = eps_ntm.notna() & (mkey in FWD_NTM_MARKETS)
    fwd_eps = eps_ntm.where(use_ntm, eps_fy)
    out["fwd_pe"] = np.where(fwd_eps > 0, close / fwd_eps, np.nan)
    out["fwd_basis"] = pd.Series(np.where(use_ntm & (fwd_eps > 0), "12M", None),
                                 index=df.index, dtype=object)
    # Coverage inputs: measured on the JOINED rows in build(), dropped there.
    out["_ntm_has"] = eps_ntm.notna() & (eps_fy > 0)
    out["_fy_pos"] = eps_fy > 0
    # FY-basis rows: close / diluted FY EPS, TradingView's own P/E definition
    # on the FY twin. A loss year stays null, exactly as price_earnings_ttm does.
    _eps_fy = n("earnings_per_share_diluted_fy")
    out["pe"] = n("price_earnings_ttm").mask(
        is_fy, (close / _eps_fy).where(_eps_fy > 0))
    # P/S is COMPUTED, not served. TradingView's `price_sales_current` is a
    # PER-LINE ratio — that line's close over company-wide revenue per share —
    # so it breaks the identity the Capital tab rebuilds every sector on
    # (revenue = cap / P/S). One company gets two answers the moment it has two
    # share classes (GOOG 9.31 against GOOGL 9.39 on one $4.2T cap), and on a
    # preferred line it collapses outright: RY.PR.S reads 0.52 against RY's
    # 5.48 on the same C$394bn cap. The universe join drops all but 6 of the
    # 1,026 preferred lines on the tape, but the dual-class split survives
    # into the shipped rows everywhere. It also carries a
    # staler revenue vintage than the TTM figure sitting beside it — across the
    # 593 US names over $20bn the median ratio to cap/TTM-revenue is 1.0014,
    # yet only 22% land within +/-1% and MRVL reads 23.54 against a true 20.07.
    # CURRENCY-SAFE: EV/revenue reproduces TV's own enterprise_value_to_revenue
    # _ttm to 1.0000 in all 20 markets, so cap and revenue are always quoted in
    # the same currency — and market_cap_basic is untouched by the LSE pence
    # quirk that `close` has to be normalised for above.
    out["ps"] = np.where(rev > 0, mcap_loc / rev, np.nan)
    # WHICH fiscal year next-FY EPS is (the Fwd P/E basis outside
    # FWD_NTM_MARKETS and for names there with no twelve-month figure; the
    # tab tags those cells with it). Measured on the tape rather than
    # assumed: on the names whose FY has just closed — where TTM equals FY
    # exactly, so there is no ambiguity left to argue about — the field moves
    # ONE year (MSFT +17.7% revenue, CSCO +15.4%, PG +1.9%, NKE -1.6%). It is
    # the next fiscal year TO BE REPORTED, which for a mid-year company is the
    # year already running: half of NVDA's is banked, five sixths of AVGO's.
    # That matters because the horizon is NOT constant down the column — it
    # spans -2 to +11 months to FY end across this universe — so two names at
    # 23x and 32x are not necessarily quoted over the same period, and a
    # sell-side preview quoting FY2 lands about 30% lower on the same company.
    # Shipped as YYYYMM of the FY END so the tab can label every cell.
    fy_end = pd.to_datetime(n("fiscal_period_end_fy"), unit="s", errors="coerce")
    fy1 = fy_end + pd.DateOffset(years=1)
    # 0.9% of rows derive an FY1 that has already ended — TradingView has not
    # rolled the annual figure over yet. The consensus cannot refer to a closed
    # year, so those roll forward one more.
    stale = fy1.notna() & (fy1 < pd.Timestamp(datetime.now(timezone.utc).date()))
    fy1 = fy1.mask(stale, fy1 + pd.DateOffset(years=1))
    out["fy1"] = fy1.dt.year * 100 + fy1.dt.month
    out["pb"] = v["pb"]
    # The served EV/revenue is struck on TradingView's stale EV, so it moves
    # with the EV correction above (only where both EVs are positive).
    _ev_fix = (ev_loc / ev_tv).where((ev_tv > 0) & (ev_loc > 0), 1.0)
    out["ev_s"] = (n("enterprise_value_to_revenue_ttm") * _ev_fix).mask(
        is_fy, ev_loc / rev.where(rev > 0))
    # Yield forms, not multiple forms, on purpose: a yield stays monotone
    # through zero and ranks negatives sensibly, where P/E flips to +inf.
    out["fcf_yield"] = 100 * fcf / mcap_loc
    out["ebit_ev"] = 100 * ebit / ev_loc.where(ev_loc > 0)

    # --- growth & trend --------------------------------------------------
    out["rev_g"] = v["rev_g"]
    out["eps_g"] = v["eps_g"]
    # 3-YEAR EPS GROWTH (2026-11-21), the growth leg of PEG: annualised diluted
    # EPS growth from three fiscal years back to the latest, (FY0 / FY-3)^(1/3) - 1.
    # Only where BOTH ends are positive (a growth rate out of a loss year is not a
    # number). Diluted, as reported, so it sits on the same basis as trailing P/E
    # and PEG never divides a GAAP multiple by adjusted-EPS growth. Three years,
    # not TTM: measured 2026-11-21, P/E / TTM EPS growth put 24% of valid PEGs
    # under 0.2 (MU 0.01 off an +879% rebound); the 3-year rate puts 9% there and
    # centres the tape on 1.17. Not five years: FY-5 is the 2020 trough for most.
    _e0, _e3 = n("_eps_fy0"), n("_eps_fy3")
    out["eps_g3"] = (((_e0 / _e3) ** (1 / 3) - 1) * 100).where((_e0 > 0) & (_e3 > 0))
    out["ni_g"] = v["ni_g"]
    out["fcf_g"] = v["fcf_g"]
    # TTM vs last full FY — the ONLY time dimension a snapshot call exposes,
    # and the fundamental twin of the rotation tab's `accel` column.
    # STRICT _ttm on the left, NOT out["rev_g"]: on a row rescued by the FY
    # fallback the two sides would be the same number and accel would ship a
    # fabricated 0.0 — "growth exactly flat against last year" — for every
    # recent IPO. Absent is the honest answer there.
    rev_g_ttm = n("total_revenue_yoy_growth_ttm")
    out["rev_accel"] = rev_g_ttm - n("total_revenue_yoy_growth_fy")
    out["opm_delta"] = n("operating_margin_ttm") - n("operating_margin_fy")

    # --- margins & returns -----------------------------------------------
    out["gross_margin"] = inc["gross_margin"]
    out["op_margin"] = inc["op_margin"]
    out["fcf_margin"] = v["fcf_margin"]
    out["roic"] = roic_net(mcap_loc, ev_loc, v["total_debt"], v["total_equity"],
                           ebit, v["total_assets"], markets.tax(mkey))
    out["roe"] = v["roe"]
    # The accrual check, and the most under-used column here. Earnings that are
    # not cash-backed (<1 persistently) are the classic quality tell. Guarded to
    # NI>0 because a negative denominator makes the ratio meaningless, not bad.
    out["fcf_conv"] = np.where(ni > 0, fcf / ni, np.nan)

    # --- balance sheet ---------------------------------------------------
    out["de"] = v["de"]
    out["current_ratio"] = v["current_ratio"]
    out["nd_ebitda"] = np.where(ebitda > 0, v["net_debt"] / ebitda, np.nan)
    out["debt_g"] = n("total_debt_yoy_growth_fq")

    # --- shareholder return ----------------------------------------------
    # buyback_yield is US-dense and thin elsewhere, so outside the US `shy`
    # is usually the dividend alone. Stated rather than back-filled from a
    # differently-signed ratio field.
    out["div_yield"] = n("dividends_yield_current")
    out["shy"] = (n("dividends_yield_current").fillna(0)
                  + n("buyback_yield").fillna(0))
    out["payout"] = inc["payout"]

    # --- catalyst / sentiment --------------------------------------------
    eps_s, rev_s = n("eps_surprise_percent_fq"), n("revenue_surprise_percent_fq")
    out["eps_surp"], out["rev_surp"] = eps_s, rev_s
    # Post-earnings-announcement drift is the one genuinely durable anomaly in
    # this file. A beat on BOTH lines is the clean version of the signal.
    out["surprise"] = eps_s.fillna(0) + rev_s.fillna(0)
    out.loc[eps_s.isna() & rev_s.isna(), "surprise"] = np.nan
    out["beat_both"] = ((eps_s > 0) & (rev_s > 0)).astype(float)
    out.loc[eps_s.isna() | rev_s.isna(), "beat_both"] = np.nan

    tgt = n("price_target_average")
    out["upside"] = 100 * (tgt / close - 1)
    lo, hi = n("price_target_low"), n("price_target_high")
    out["tgt_disp"] = 100 * (hi - lo) / tgt.where(tgt > 0)
    out["rating"] = n("recommendation_mark")
    out["n_analysts"] = n("recommendation_total")

    # --- composites -------------------------------------------------------
    out["rule40"] = out["rev_g"] + out["fcf_margin"]
    out["beta"] = n("beta_1_year")
    out["rnd"] = inc["rnd"]
    emp = n("number_of_employees_fy")
    out["rev_emp"] = (rev / fx) / emp.where(emp > 0)

    # --- LEVELS, one currency, for the weighted sector aggregates ---------
    # A sector's P/E is not the average of its members' P/Es. That estimator is
    # dragged upward without limit by whichever name has the smallest E, which
    # is why every index provider computes an AGGREGATE instead: rebuild the
    # sector as one synthetic company, sum the caps, sum the earnings, divide
    # once. (Algebraically that is the cap-weighted HARMONIC mean of the P/Es.)
    # An aggregate needs LEVELS, not ratios, so the levels are carried here in
    # USD. None of these ship per row — they exist only to be summed in
    # sector_rows() — but they must be masked for banks and REITs on the same
    # rule the ratios are, which is why they are listed in MASKED_LEVELS.
    usd = lambda c: c / fx                                        # noqa: E731
    out["mcap_u"] = usd(mcap_loc)
    out["ev_u"] = usd(ev_loc.where(ev_loc > 0))
    out["rev_u"] = usd(rev)
    out["ebit_u"] = usd(ebit)
    out["ebitda_u"] = usd(ebitda)
    out["ni_u"] = usd(ni)
    out["fcf_u"] = usd(fcf)
    out["equity_u"] = usd(v["total_equity"].where(v["total_equity"] > 0))
    out["netdebt_u"] = usd(v["net_debt"])
    out["book_u"] = usd(mcap_loc / v["pb"].where(v["pb"] > 0))
    shares = mcap_loc / close.where(close > 0)
    out["fwd_earn_u"] = usd(shares * fwd_eps.where(fwd_eps > 0))
    # Prior-period LEVELS backed out of the growth rates the scanner serves.
    # This is the only route a snapshot has to an aggregate growth rate: with
    # rev and rev/(1+g) summed separately, Sum(rev)/Sum(rev_prev) - 1 is the
    # revenue growth of the sector as one company. Guarded above -95% because
    # the reconstruction blows up as the divisor approaches zero.
    # STRICT _ttm growth on purpose — see the FALLBACK note. `rev` and `ni`
    # above are TTM levels, so dividing them by an FY growth rate would back
    # out a prior period that never existed, and that hybrid then lands in the
    # sector's weighted growth where it cannot be seen or unpicked. A recent
    # IPO simply sits out the aggregate and is reported missing by cov_rev_g,
    # exactly as it does today.
    out["rev_prev_u"] = (usd(rev_ttm) / (1 + rev_g_ttm / 100)).where(rev_g_ttm > -95)
    _ni_g_ttm = n("net_income_yoy_growth_ttm")
    out["ni_prev_u"] = (usd(ni_ttm) / (1 + _ni_g_ttm / 100)).where(_ni_g_ttm > -95)
    # NOPAT and invested capital, so a sector's Return is Sum NOPAT / Sum IC
    # rather than the mean of ratios whose denominators differ by 1000x.
    _cash = (mcap_loc + v["total_debt"].clip(lower=0) - ev_loc).clip(lower=0)
    _ic = v["total_debt"].clip(lower=0) + v["total_equity"] - _cash
    _thin = ~(_ic > MIN_IC_ASSETS * v["total_assets"].where(v["total_assets"] > 0))
    out["ic_u"] = usd(_ic.where((_ic > 0) & ~_thin))
    out["nopat_u"] = usd(ebit * (1 - markets.tax(mkey))).where(out["ic_u"].notna())

    # --- provenance -------------------------------------------------------
    # Which basis each half of the row actually used. India is entirely FY on
    # both; Japan and Hong Kong are FY on cash flow only. Displayed as a badge
    # rather than blended away, because a March fiscal year-end read in August
    # is a different number from a TTM one and the reader should know which.
    out["bs_basis"] = np.where(
        pd.concat([from_fy[k] for k in BS_KEYS], axis=1).any(axis=1), "FY", "Q")
    out["cf_basis"] = np.where(
        pd.concat([from_fy[k] for k in CF_KEYS], axis=1).any(axis=1), "FY", "TTM")
    # Income statement from the last FY (IS_FY); absent = TTM.
    out["is_basis"] = pd.Series(np.where(is_fy, "FY", None), index=df.index,
                                dtype=object)
    return out


# Domicile string -> our market key, for the lines where TradingView's country
# name and our market name differ. Everything else matches on the name itself.
DOM_TO_MKT = {"United States": "US", "United Kingdom": "UK", "South Korea": "Korea"}
# How far apart two lines' market caps may sit and still be the same company.
# TradingView reports the COMPANY's capitalisation on every line of it, so two
# listings of one company agree almost exactly — TSMC reads $1,968B in Taipei
# and $1,964B in New York, 0.2% apart — while a logoid shared by a conglomerate
# covers genuinely different businesses.
#
# This window must stay TIGHT, and the reason is worth recording because the
# obvious reasoning is wrong. The measured double-count keeps rising as the
# window opens (0.5%: $17.3T, 1%: $18.1T, 2%: $18.5T, 10%: $20.7T) and that
# looks like a curve flattening onto a true value. It is not. Past ~1% the new
# "duplicates" are false: at 10% the seed sweeps Adani Enterprises ($41.6B),
# Adani Power ($40.4B) and Adani Ports ($39.7B) into one company, and does the
# same to Samsung Life, Samsung Heavy and Samsung E&A. Those are three and
# three separate companies. At 1% every one of the 182 merges is a real dual
# share class (GOOG/GOOGL, BRK-A/BRK-B, TECK-A/TECK-B, Swire A/B) or a real
# cross-listing (TSMC, ASML, Tencent, HSBC on three exchanges), and no group
# company is touched — checked by hand over the whole list.
DUP_TOL = 0.01
# ...but 1% was too tight for a CROSS-LISTING, and that is a different problem
# from a dual share class (2026-09-04). Two lines of one company in two
# DIFFERENT markets are quoted in two currencies off two exchanges that close
# at different hours, so the same company reads 1-5% apart: Royal Bank of
# Canada $294B in New York against $289B in Toronto (1.6%), AstraZeneca 1.7%,
# Toyota 1.9%, Deutsche Bank 2.5%, Barrick 3.3%, Franco-Nevada 3.5%. Every one
# of those sailed through the 1% window and was booked twice — $4.2T of it,
# ~120 lines, almost all the NYSE lines of Canadian and Japanese majors, and it
# is why the United States row measured 105% of everything its own exchanges
# quote, an impossible number the Coverage column was quietly clamping to 100%.
#
# The window can open for cross-market pairs ONLY because a second condition
# does the work the tight window was doing: the two lines must share a
# DOMICILE. That is what separates a cross-listing from a group company —
# Siemens Ltd (India) and Siemens AG (Germany) share a logoid and are different
# companies, as are Pfizer Ltd (India) and Pfizer Inc, and Novartis India; all
# are domiciled apart and none is merged. Adani and Samsung are untouched by
# construction, being same-market pairs still judged at 1%.
#
# Measured at 5%: 120 additional lines, $4.2T, and every one hand-checked as a
# real cross-listing. Opening further to 10% or 25% adds nine more lines and
# $0.07T — the curve is flat past 5%, which is the elbow. Independent
# confirmation that 5% is right rather than merely bigger: US coverage against
# world_cap's `by_exchange` denominator, built by a completely separate
# `is_primary` code path, falls from an impossible 105% to 101%, and Canada
# from 102% to 99%.
#
# KNOWN COST, one line: Molson Coors. TradingView files the NYSE line (TAP) as
# domiciled "United States" and the Toronto lines (TPX-A/TPX-B) as "Canada", so
# the domicile guard refuses the merge and $7.6B is counted twice. That is the
# price of not merging Siemens India into Siemens AG, and it is worth paying.
DUP_TOL_XLIST = 0.05
# ...and BOTH windows were still a test of the clock dressed up as a test of
# identity (2026-09-18). TradingView refreshes `market_cap_basic` on a US line
# through the session but on a Toronto line only after the close, so a fetch
# run while New York was open on 2026-09-17 — silver and gold miners up ~6% —
# read Coeur Mining at $20.79B in New York against $19.53B in Toronto, 6.0%
# apart, and the 5% window refused to merge them. Twenty US/Canada pairs broke
# the same way that afternoon (CDE, EQX, AG, SVM, AYA, SKE, EXK/EDR, MDA,
# USAS, VZLA, SCZM, NEWP, THM, TRX, TSAT, WRN, ASM, ELVA, HSLV, NFGC), ~$40B
# of double-counted cap; the settled close run missed ten OTHERS (OVV 6.3%,
# TFII 5.5%, BUR against its London line 7.5%, TORM against Copenhagen 6.2%,
# BTE, VET, GFR, BGSI, QNC, NFGC), because venues that close at different
# hours drift too. This is not a window that needs widening: measured over the
# 460 lines that sit in such a pair, a ONE-DAY move exceeds 5% on 9.9% of
# line-days and 10% on 1.7%, so a 10% window would still be wrong one day in
# sixty per name, and each widening costs safety at the other end.
#
# The identity test that does not move with the clock is TradingView's own
# per-line share count. Two ordinary lines of one company carry the SAME
# `total_shares_outstanding` — Coeur reads 1,027,930,000 on both sides of the
# border — because TV copies the company's count onto every ordinary line,
# while an ADR line carries the ADR-equivalent count (TSM 5.19bn against
# 25.93bn in Taipei) and two different companies never agree to the share. On
# the 2026-09-17 tape, of every pair that shares a grouping key, exactly ONE
# with an identical count was not two lines of one company by the old rule's
# reckoning — STMicroelectronics' NYSE ADR against its Paris line, which is
# the same company. The case that comes closest to a false positive is a 1:1
# demerger, where the spun-off company starts with the parent's share count:
# Tata Motors vs Tata Motors Passenger Vehicles, SKF India vs SKF India
# (Industrial), Aditya Birla Fashion vs Aditya Birla Lifestyle all read
# 0.9969-0.99997 of the parent's count — near, never equal — and 29-47% apart
# on cap. Exact equality, a name test, and the domicile guard keep them apart.
#
# DUP_SANITY is therefore a DATA guard and not an identity test: with the
# share count matching exactly, a gap this wide means one of the two caps is
# wrong, and the merge is skipped rather than made quietly. At 25% the
# residual exposure is 0.086% of line-days, against 9.9% at the old 5%.
DUP_SANITY = 0.25
# Market order, as the last tie-break in the survivor chain, so two lines that
# are equal on every fact still get the same answer on every run.
MKT_ORDER = {m: i for i, m in enumerate(markets.MARKETS)}
AH_MARKETS = {share_classes.HK, share_classes.CN}

# A line's description carries its share TYPE after the company name, and the
# tail has to come off before two names can be compared: "STMicroelectronics
# NV Sponsored ADR RegS" is the same company as "STMicroelectronics NV".
_DR_TAIL = re.compile(
    r"(?i)\s\b(sponsored|unsponsored|adrs?|ads|gdrs?|american\s+depositary|"
    r"depositary|deposit\s+shs)\b.*$")
_LEAD_THE = re.compile(r"(?i)^\s*the\s+")
# Only read when TradingView served no `type`/`subtype` for the line (see
# mark_duplicates.secondary): loose enough to catch "Bond-Type Cumulative Pfd
# Registered Shs" and "Preferred Class 1", never consulted on a line that has
# a real type, so a company actually named Preferred Bank is not caught by it.
_PREF_DESC = re.compile(r"(?i)\b(pfd|preferred|warrants?|wts?)\b")
# Where a PREFERRED line's description stops naming the issuer and starts
# naming the security (2026-11-21): "Alphabet Inc. | Depository Shs Repr 1/20th
# Conv Pfd", "Charter Communications, Inc. | Cum Red Pfd Shs Series A". Cut
# only on a preferred line, never on an ordinary one ("Red Rock Resorts").
_PREF_HEAD_CUT = re.compile(
    r"(?i)\s+(?:\b(?:depositary|depository|deposit|pfd|preferred|pref|prf|conv|"
    r"convertible|cum|cumulative|non[-\s]?cum|perp|perpetual|bond[-\s]type|"
    r"vorz\w*|partizip\w*)\b|\d[\d.,]*\s*%).*$")
# A preferred priced off its OWN TERMS — a coupon, a par, a call — rather than
# off the company's profits. See par_preferreds().
_PREF_TERMS = re.compile(
    r"(?i)(?:\d\s*%|\bnon[-\s]?cum|\bcum(?:ulative)?\b|\bperp(?:etual)?\b|\bflt\b|"
    r"\bfloating\b|\bbond[-\s]type\b|\bred(?:eemable)?\b|\brepr\s+1/\d|"
    r"\bconv(?:ertible)?\b)")


def _pref_head(desc):
    """A preferred line's description cut back to the issuer's name."""
    return _PREF_HEAD_CUT.sub("", str(desc or ""))


def pref_name_same(a, sub_a, b, sub_b):
    """Same-market name test for a PREFERRED line against another line of its
    issuer (2026-11-21). same_company_name() needs a two-word shared prefix
    unless the names are identical, and a preferred's description runs on
    past the issuer: GOOGM "Alphabet Inc. Depository Shs Repr 1/20th Conv Pfd"
    keeps 'depository', 'conv' and '20th' after the share words go, so it
    never matched GOOGL "Alphabet Inc. Class A" and Alphabet was booked twice
    in the US total ($3.43T). Here the preferred side is cut back to the
    issuer (_pref_head) and the two must then be the SAME name, token for
    token — stricter than the prefix rule, because this path is the looser
    one. The cap / share-count tests in mark_duplicates still decide the merge."""
    if "preferred" not in (sub_a, sub_b):
        return False
    ta = line_name_tokens(_pref_head(a) if sub_a == "preferred" else a)
    tb = line_name_tokens(_pref_head(b) if sub_b == "preferred" else b)
    return bool(ta) and ta == tb


def _line_name(desc):
    """Description without the depositary-receipt tail or a leading 'The'."""
    return _LEAD_THE.sub("", _DR_TAIL.sub("", str(desc or "")))


def xlist_name_ok(a, b):
    """Can two lines in DIFFERENT markets be one company, by name?

    A shared logoid is not proof of a shared company, and across markets the
    domicile guard alone let two through — found 2026-09-18 by replaying the
    rule on a mid-session and a settled tape of the same day. TradingView
    files Brookfield Renewable Holdings (BEPC) and Brookfield Infrastructure
    Corporation (BIPC) under one logoid, "brookfield", both domiciled "United
    States", $4.46B against $4.40B: 1.5% apart, inside the window, so Canada
    lost BIPC's $4.4B into a company it is not part of. LG Display's NYSE ADR
    sat 3.9% from LG H&H under the logoid "lg-display" and was booked against
    the wrong LG company. Both are blocked by the same normalised-name test
    the same-market window already uses.
    """
    return same_company_name(_line_name(a), _line_name(b), cross_market=True)


def xlist_name_same(a, b):
    """The same name, token for token — the stricter test, required on the
    identical-share-count path where no cap window is doing any of the work.
    A 1:1 demerger cannot ride a two-word name prefix into a merge."""
    ta, tb = line_name_tokens(_line_name(a)), line_name_tokens(_line_name(b))
    return bool(ta) and ta == tb


# Per-line PRICE ratios: each divides THIS line's close by a company-wide
# per-share figure, so on a par-priced preferred line each is meaningless.
# book_u is cap / pb, so it inherits the bad P/B.
PAR_PREF_BLANK = ("pe", "fwd_pe", "fwd_basis", "pb", "book_u", "upside",
                  "div_yield", "shy")
PAR_PREF_BAND = (0.4, 2.5)    # P/E vs the ordinary line it merged into


def par_preferreds(d):
    """Boolean Series: PREFERRED lines priced off their own terms (2026-11-21).

    TradingView values a preferred line on the COMPANY's per-common-share
    figures: Alphabet's convertible-preferred depositary share GOOGM ($40.47)
    over Alphabet's diluted EPS ($19.15) printed a P/E of 2.11 against GOOGL's
    14.2 (PEG 0.06), Arch Capital's $25-par ACGLO / ACGLN read 1.4x / 1.2x
    against ACGL's 8.8, Charter's CHTRP 2.2x and Zions' ZIONP 2.0x. A
    PARTICIPATING preference share is priced like the common and keeps its
    ratios: Schindler SCHP 30.0x vs SCHN 29.6x, Lindt LISP 25.8x vs LISN
    26.5x, ITO EN 25935.T at 0.55x its common, the German Vorzugsaktien.

    Two tests, either one flags (only lines TradingView types `preferred`):
      TERMS    the description names fixed-income terms — a coupon, cumulative
               or non-cumulative, perpetual, floating, bond-type, redeemable,
               convertible, or "Repr 1/40th" of a preferred (_PREF_TERMS);
      PRICE    its P/E sits outside PAR_PREF_BAND of the ordinary line it was
               merged into (measured 2026-11-21: par lines 0.13-0.16x and JAL's
               bond-type 2.84x; participating lines 0.55-1.01x).
    Run after mark_duplicates(), which names the ordinary line (dup_sym)."""
    sub = (d["sub"] if "sub" in d.columns else pd.Series("", index=d.index)
           ).fillna("").astype(str)
    is_pref = sub == "preferred"
    if not is_pref.any():
        return is_pref
    desc = (d["desc"] if "desc" in d.columns else pd.Series("", index=d.index)
            ).fillna("").astype(str)
    terms = desc.str.contains(_PREF_TERMS)
    pe = pd.to_numeric(d["pe"], errors="coerce")
    pe_of = dict(zip(d["symbol"], pe))
    sub_of = dict(zip(d["symbol"], sub))
    mkt_of = dict(zip(d["symbol"], d["market"]))
    lo, hi = PAR_PREF_BAND
    ratio = []
    for p, k, m in zip(pe, d["dup_sym"] if "dup_sym" in d.columns
                       else [None] * len(d), d["market"]):
        q = pe_of.get(k) if k else None
        ok = (q is not None and q == q and q > 0 and p == p
              and mkt_of.get(k) == m and sub_of.get(k) != "preferred")
        ratio.append(p / q if ok else np.nan)
    ratio = pd.Series(ratio, index=d.index)
    return is_pref & (terms | (ratio < lo) | (ratio > hi))


def mark_duplicates(d):
    """Flag every line that is the SAME COMPANY as another line already counted.

    A company cross-listed in two of our markets is counted twice in every cap
    total on the platform, and a dual share class is counted twice inside one
    market. Measured on the 2026-09-02 tape that is $18.1T, 11.1% of a $163.8T
    board — and it is not spread evenly: nearly all of it is the US, whose row
    runs ~17% high because the NYSE and NASDAQ ADR lines of TSMC, ASML, Tencent,
    HSBC, Novartis, SAP, MUFG, AstraZeneca, Shell and Alibaba are each booked
    once at home and once again in America, on top of GOOG + GOOGL ($4.08T) and
    BRK-A + BRK-B ($0.97T) both carrying the whole company. Every other market
    is under 5%. Left alone it puts US Cap/GDP at 340% against a true 283%.

    Grouping is by TradingView's `logoid`, so that lines of one company merge
    while genuinely different companies sharing a brand — the Samsung and SK
    groups, Santander's separately listed Chilean and Brazilian arms, Novartis
    India — stay apart. Inside a group a pair is merged on ONE of two tests:

      CAP WINDOW    1% inside one market (a dual share class, quoted off one
                    book at one moment) or 5% across markets, which also
                    requires a shared domicile and a matching name. See
                    DUP_TOL / DUP_TOL_XLIST / xlist_name_ok.
      SHARE COUNT   an identical TradingView share count, with a matching
                    name, whatever the caps say — because the cap gap between
                    two lines of one company is the clock, not the company.
                    See DUP_SANITY.

    The SURVIVING line is the one listed in the company's own domicile, so
    TSMC's cap lands in Taiwan and not in the US; where no line is on home soil
    (an ADR whose home market we do not cover) an ordinary line beats a
    depositary receipt or a preferred, the class carrying the most capital
    beats a thin voting class, and TradingView's `is_primary` settles the rest.

    A line joins a group when either test links it to ANY line already in the
    group, and the scan repeats until nothing more joins, so which line
    happened to anchor the group no longer changes the answer (Teck,
    2026-10-24 — see the loop).

    Nothing is deleted. The duplicate rows stay in the per-symbol output because
    a US investor really can buy the TSM ADR and should be able to screen it;
    they are excluded only from the cap SUMS, which is the only place where
    counting one company twice states something false.
    """
    d["dup"] = False
    d["dup_of"] = None
    # The KEPT line's symbol on every flagged line — share_classes pairs an A+H
    # company through it, and it names the survivor for a hand check.
    d["dup_sym"] = None
    if "logoid" not in d.columns:
        return d
    key = d["logoid"].fillna("").astype(str)
    # A PREFERRED line TradingView filed with no logoid (2026-11-21) takes the
    # logoid of the one same-market line carrying its issuer's exact name:
    # Charter's CHTRP ("Charter Communications, Inc. Cum Red Pfd Shs Series A",
    # logoid None) sat in a name group of its own and never met CHTR, so
    # Charter's $24B was booked twice. Two candidate logoids = no borrowing.
    if "desc" in d.columns and "sub" in d.columns:
        _orph = (key == "") & (d["sub"].fillna("").astype(str) == "preferred")
        if _orph.any():
            _by = {}
            for i in d.index[key != ""]:
                t = tuple(line_name_tokens(d.at[i, "desc"]))
                if t:
                    _by.setdefault((d.at[i, "market"], t), set()).add(key[i])
            for i in d.index[_orph]:
                c = _by.get((d.at[i, "market"],
                             tuple(line_name_tokens(_pref_head(d.at[i, "desc"])))))
                if c and len(c) == 1:
                    key[i] = next(iter(c))
    # EMPTY-LOGOID FALLBACK (2026-09-17). An empty logoid used to skip the row
    # outright, so a company TradingView gives no logo was never de-duplicated:
    # ONEOK's Milan line 1OKE.MI (4.7% of Italy) sat beside NYSE:OKE, both
    # logoid '', both "ONEOK, Inc.", both domiciled in the United States. Such
    # rows group on normalised name + domicile instead; windows and survivor
    # rule are unchanged, so a name coincidence still has to agree on cap.
    if "desc" in d.columns:
        nm = d["desc"].map(norm_name)
        dom_s = (d["dom"] if "dom" in d.columns else pd.Series(None, index=d.index)).map(str)
        fb = (key == "") & (nm != "")
        key = key.where(~fb, "name:" + nm + "|" + dom_s)
    # TradingView's unmoved cap where carried (derive's mcap_id): one company
    # reads one cap on every line of it, which the moved caps no longer do.
    cap = pd.to_numeric(d["mcap_id"] if "mcap_id" in d.columns else d["mcap"],
                        errors="coerce")
    # The cap moved to each line's own close, as a SECOND estimate for
    # cross-market pairs only (2026-11-06). The unmoved cap fails when a big
    # move lands between two venues' strikes: TradingView strikes Toronto's cap
    # a session late, so on the 11-05 tape Lithium Americas read 6% apart
    # (LAC vs LAC.TO, moved caps 1.1%) and International Tower Hill 44% apart
    # after a -31% day (THM vs ITH.TO, identical share count, moved caps 0.7%).
    # The moved cap fails the other way (SK Hynix, above). Either one agreeing
    # is enough; domicile and name guards still gate every merge.
    cap_mv = (pd.to_numeric(d["mcap"], errors="coerce")
              if "mcap_id" in d.columns and "mcap" in d.columns else None)
    sym = d["symbol"] if "symbol" in d.columns else pd.Series(None, index=d.index)
    blank = pd.Series("", index=d.index, dtype="object")
    shs = (pd.to_numeric(d["shs"], errors="coerce") if "shs" in d.columns
           else pd.Series(np.nan, index=d.index))
    desc = d["desc"] if "desc" in d.columns else blank
    typ = d["typ"] if "typ" in d.columns else blank
    sub = d["sub"] if "sub" in d.columns else blank
    prim = (d["prim"].fillna(False).astype(bool) if "prim" in d.columns
            else pd.Series(False, index=d.index))
    # Class capital in USD, for the survivor chain: this line's own shares at
    # this line's own close, converted at the run's one FX snapshot. It is the
    # same quantity share_classes.py splits an A+H company by.
    ccap = (shs * pd.to_numeric(d["close"], errors="coerce")
            / d["market"].map(lambda m: _local_per_usd(m) or 1.0)
            if "close" in d.columns else pd.Series(np.nan, index=d.index))

    def txt(s, k):
        """'' for a missing / NaN cell — `str(nan)` is "nan", which is truthy
        and silently made every fallback below look like a served value."""
        v = s.get(k)
        return "" if v is None or (isinstance(v, float) and v != v) else str(v)

    def secondary(k):
        """A depositary receipt, a preferred line or (same thing for this
        purpose) a warrant line: never the face of the company in a total."""
        t, s = txt(typ, k), txt(sub, k)
        if t or s:
            return t == "dr" or s == "preferred"
        # No type columns — an older identity tape being replayed, or a market
        # that served none. Read the share type off the description instead,
        # because WITHOUT this the chain falls through to market order and the
        # US line of every ADR pair with no home listing survives: measured at
        # $816B moved onto the US row, most of it the Hong Kong lines of the
        # Chinese ADRs, and US coverage back over 100% of its own exchanges.
        return bool(_DR_TAIL.search(txt(desc, k)) or _PREF_DESC.search(txt(desc, k)))

    def num(s, k):
        v = s.get(k)
        return float(v) if v is not None and v == v else 0.0

    def link(r, j):
        """Is line j the same company as line r, already in the group? "cap"
        when a cap window says so, "shares" when only the identical share
        count does, None when neither. A cross-market pair inside the window
        that the name guard turns away is noted in `refused`."""
        gap = abs(cap[j] - cap[r]) / cap[r]
        # THE CLOCK-FREE TEST: one company copies one share count onto
        # every ordinary line of itself. Exact equality only.
        one_share = num(shs, r) > 0 and shs.get(r) == shs.get(j)
        mr, mj = d.at[r, "market"], d.at[j, "market"]
        same_dom = (d.at[r, "dom"] and d.at[j, "dom"]
                    and d.at[r, "dom"] == d.at[j, "dom"])
        if mr == mj:
            # One market: a dual share class, or a preferred line
            # carrying the company's own capitalisation. The name must
            # allow it either way — a shared group logoid plus a cap
            # coincidence is not a share class (Adani Enterprises vs
            # Adani Ports, 0.5% apart on 2026-09-17).
            if not (same_company_name(txt(desc, r), txt(desc, j))
                    or pref_name_same(txt(desc, r), txt(sub, r),
                                      txt(desc, j), txt(sub, j))):
                return None
            # Either cap estimate may link a same-market pair too (2026-11-13):
            # Restaurant Brands' exchangeable LP units QSP-UN.TO carry the
            # whole company cap but read 2.3% from QSR.TO on the unmoved cap
            # (TV strikes the two lines at different times) and 0.7% on the
            # moved cap, so Canada booked RBI twice (QA C16 RED). The name
            # guard above still keeps Adani/Samsung group companies apart.
            if cap_mv is not None:
                a, b = cap_mv.get(r), cap_mv.get(j)
                if a and b and a == a and b == b:
                    g2 = abs(b - a) / a
                    if not (gap <= g2):
                        gap = g2
            if gap <= DUP_TOL:
                return "cap"
            # A preferred line quotes its OWN price but carries the
            # COMPANY's cap, refreshed after the close: Arch Capital's
            # ACGLO/ACGLN read 1.03% from ACGL mid-session on
            # 2026-09-17 and 0.07% once settled, so the 1% window held
            # only while the common sat still. Same share count on
            # both lines is what says it is the same company.
            if (one_share and gap <= DUP_SANITY
                    and (txt(sub, r) == "preferred"
                         or txt(sub, j) == "preferred")):
                return "shares"
            return None
        if {mr, mj} <= AH_MARKETS:
            # Hong Kong <-> China is A+H territory: share_classes.py
            # owns these lines and SPLITS them by class rather than
            # dropping one. Left exactly as it was — the name guard
            # below would break the split, because TradingView's
            # English names for the two lines diverge often enough
            # ("GigaDevice" vs "Giga Device", measured) to unpair them.
            return "cap" if gap <= DUP_TOL_XLIST and same_dom else None
        # Two markets: a cross-listing. Domicile separates it from
        # a group company (Siemens India vs Siemens AG), the name
        # test separates it from a SIBLING of one group in two
        # markets (Brookfield Infrastructure vs Brookfield
        # Renewable), and then either test may merge it.
        if not same_dom:
            return None
        if cap_mv is not None:
            a, b = cap_mv.get(r), cap_mv.get(j)
            if a and b and a == a and b == b:
                g2 = abs(b - a) / a
                if not (gap <= g2):          # also takes g2 when gap is NaN
                    gap = g2
        if gap <= DUP_TOL_XLIST:
            if xlist_name_ok(txt(desc, r), txt(desc, j)):
                return "cap"
            refused.setdefault((r, j), gap)
            return None
        if (one_share and gap <= DUP_SANITY
                and xlist_name_same(txt(desc, r), txt(desc, j))):
            return "shares"
        return None

    by_name, by_shares, refused, grp_of = [], [], {}, {}
    for lg, idx in d.groupby(key).groups.items():
        if not lg or len(idx) < 2:
            continue
        order = sorted(idx, key=lambda i: -(cap.get(i) or 0))
        taken = set()
        for i in order:
            if i in taken or not (cap.get(i) or 0) > 0:
                continue
            # A line joins if it is the same company as ANY line already in
            # the group, the anchor first, and the scan repeats until nothing
            # more joins. Tested against the anchor alone, Teck failed both
            # ways round. On the 2026-10-22 tape its thin A class anchored,
            # and NYSE:TECK (6.1% below Toronto after the close) was never
            # put to TECK-B.TO, whose share count it shares (QA C16 RED; the
            # 10-23 patch let only the share test reach past the anchor).
            # Replayed with NYSE 6.1% ABOVE Toronto, NYSE anchors, takes B on
            # the shared count, and TECK-A.TO, which carries the company's
            # whole cap, 0% from B but 5.8% from the anchor, was counted a
            # second time in Canada, where no foreign-secondary test looks.
            grp, why, grew = [i], {}, True
            while grew:
                grew = False
                for j in order:
                    if j in taken or j in grp or not (cap.get(j) or 0) > 0:
                        continue
                    how = next((h for h in (link(r, j) for r in grp) if h), None)
                    if how is None:
                        continue
                    if how == "shares":
                        why[j] = "shares"
                    grp.append(j)
                    grew = True
            if len(grp) < 2:
                continue
            taken.update(grp)
            grp_of.update((k, i) for k in grp)
            home = [k for k in grp
                    if d.at[k, "dom"] and
                    DOM_TO_MKT.get(d.at[k, "dom"], d.at[k, "dom"]) == d.at[k, "market"]]
            cands = home or grp
            # WHICH LINE SURVIVES, and why it is no longer "the largest one".
            # The largest line is a coin toss whenever two lines carry the same
            # company's cap: between a mid-session and a settled tape of
            # 2026-09-17, twelve pairs swapped survivor, moving Brookfield
            # Infrastructure ($23B) between the US and Canada, Ferrovial ($39B)
            # between the US and Spain and Yum China ($14B) between the US and
            # Hong Kong. It also let a WARRANT line (PSNYW) and a preferred
            # line (ACGLO) be the face of their company, and kept
            # Transcontinental's 8.3%-float B class over its 89%-float A.
            # Every step below is a fact that does not move intraday:
            counts = [num(shs, k) for k in cands]
            one_class = all(c > 0 for c in counts) and len(set(counts)) == 1
            keep = min(cands, key=lambda k: (
                # 1. an ordinary line before a receipt, preferred or warrant
                1 if secondary(k) else 0,
                # 2. the class carrying the most capital — Teck B (98.5% of
                #    the capital, 96.9% float) over Teck A (1.5%, 20.2%).
                #    Skipped when the share counts are IDENTICAL: the lines are
                #    then one class in two places and this would be the clock.
                0.0 if one_class else -num(ccap, k),
                # 3. TradingView's main listing, which is the only question
                #    left for one class on two venues (Ferrovial to Madrid,
                #    Hafnia to Oslo, Brookfield Infrastructure to NYSE)
                0 if prim.get(k) else 1,
                # 4. ...and a total order, so the answer is never undefined
                #    (Stellantis: Paris and Milan are both flagged primary)
                MKT_ORDER.get(d.at[k, "market"], 99), str(sym.get(k) or "")))
            for k in grp:
                if k != keep:
                    d.at[k, "dup"] = True
                    d.at[k, "dup_of"] = d.at[keep, "market"]
                    d.at[k, "dup_sym"] = sym.get(keep)
                    if str(lg).startswith("name:"):
                        by_name.append((k, keep))
                    if (why.get(keep) if k == i else why.get(k)) == "shares":
                        by_shares.append((k, keep))
    # A refusal stands only where the pair did not end up one company
    # through another line of its group.
    blocked = [(r, j, g) for (r, j), g in refused.items()
               if grp_of.get(r) is None or grp_of.get(r) != grp_of.get(j)]
    n_dup = int(d["dup"].sum())
    lost = float(cap[d["dup"]].sum() or 0)
    print(f"  de-duplicated {n_dup} cross-listed / dual-class lines "
          f"(${lost / 1e12:.2f}T of double-counted cap removed from totals)")

    def show(k, keep, note):
        print(f"    {sym.get(k)} ({d.at[k, 'market']}, ${(cap.get(k) or 0) / 1e9:.1f}B)"
              f" -> kept {sym.get(keep)} ({d.at[keep, 'market']}, "
              f"${(cap.get(keep) or 0) / 1e9:.1f}B) · {txt(desc, k)[:50]}"
              f" · {d.at[k, 'dom']}{note}")

    # Every merge the two identity paths made and every pair the name guard
    # refused is printed: the house rule is that each one is read by eye.
    print(f"  empty-logoid name key added {len(by_name)} merge(s)")
    for k, keep in by_name:
        show(k, keep, "")
    print(f"  identical share count added {len(by_shares)} merge(s) the "
          f"{DUP_TOL_XLIST:.0%} / {DUP_TOL:.0%} cap windows missed")
    for k, keep in by_shares:
        gap = abs((cap.get(k) or 0) - (cap.get(keep) or 0)) / max(cap.get(k) or 1,
                                                                 cap.get(keep) or 1)
        show(k, keep, f" · caps {gap * 100:.1f}% apart")
    if blocked:
        print(f"  name guard refused {len(blocked)} cross-market pair(s) "
              f"inside the {DUP_TOL_XLIST:.0%} window")
        for i, j, gap in blocked:
            print(f"    {sym.get(i)} ({d.at[i, 'market']}) vs {sym.get(j)} "
                  f"({d.at[j, 'market']}) · {gap * 100:.1f}% apart · "
                  f"{txt(desc, i)[:34]} | {txt(desc, j)[:34]}")
    return d


def mask_by_sector(d):
    """Null the fields that are structurally invalid for banks / REITs."""
    bad = d["sector"].isin(MASK_SECTORS)
    for f in MASKED_FIELDS + MASKED_LEVELS:
        if f in d.columns:
            d.loc[bad, f] = np.nan
    return d


def pct_ranks(d):
    """Percentiles, 0-100, oriented so 100 = MOST ATTRACTIVE.

    TWO POOLS, deliberately never blended:
      `_p`  within SECTOR x MARKET — the primary shade. Median P/B inside
            Health Care runs 1.61 in Japan against 6.51 in India, so a single
            global pool would rank a country, not a company.
      `_g`  within SECTOR globally — the honest answer to "cheap against its
            worldwide peers", shown only where the reader asks for it.

    Pools below the minimum populated count get no percentile at all; the raw
    value still shows. Ranking three names and printing "100" is a made-up
    number.
    """
    for f, higher_better in PCT_FIELDS.items():
        if f not in d.columns:
            continue
        loc = pd.Series(np.nan, index=d.index)
        for _, idx in d.groupby(["market", "sector"]).groups.items():
            s = d.loc[idx, f]
            if s.notna().sum() < MIN_SECTOR_N:
                continue
            loc.loc[idx] = s.rank(pct=True, ascending=higher_better) * 100
        d[f + "_p"] = loc.round(1)

        glo = pd.Series(np.nan, index=d.index)
        for _, idx in d.groupby("sector").groups.items():
            s = d.loc[idx, f]
            if s.notna().sum() < MIN_GLOBAL_N:
                continue
            glo.loc[idx] = s.rank(pct=True, ascending=higher_better) * 100
        d[f + "_g"] = glo.round(1)
    return d


def composites(d):
    """Blended 0-100 scores. Each needs >=2 live inputs or it stays null — a
    'quality score' built from one populated field is a coin flip wearing a
    number. Built off the SECTOR x MARKET percentiles, so a composite compares
    a name with its domestic peers."""
    def blend(fields, min_n=2):
        cols = [f + "_p" for f in fields if f + "_p" in d.columns]
        if not cols:
            return pd.Series(np.nan, index=d.index)
        sub = d[cols]
        out = sub.mean(axis=1, skipna=True)
        # Rounded to WHOLE points on purpose: these are averages of integer
        # percentiles, so decimals are false precision — and two rows that both
        # DISPLAY "98" sorting as though they were not tied looks broken.
        return out.where(sub.notna().sum(axis=1) >= min_n).round(0)

    # ROIC for operating companies, ROE where ROIC was masked (banks/REITs) —
    # the analyst-standard substitute. Percentiles are within-pool anyway, so
    # the two are never compared to each other.
    d["ret_p"] = d["roic_p"].fillna(d["roe_p"])
    d["ret_basis"] = np.where(d["roic"].notna(), "ROIC",
                              np.where(d["roe"].notna(), "ROE", None))

    d["q_score"] = blend(["ret", "fcf_conv", "op_margin", "de"])
    d["v_score"] = blend(["fcf_yield", "ebit_ev", "fwd_pe", "ev_s", "pb"])
    d["g_score"] = blend(["rev_g", "eps_g", "rev_accel", "opm_delta"])
    # Greenblatt, stated explicitly: quality x cheapness, nothing else in it.
    d["qv_score"] = blend(["ret", "ebit_ev"], min_n=2)
    # What PEG was trying to be, without the ratio pathology.
    d["garp"] = (d["g_score"] + d["v_score"] - 100).round(0)
    d["f_score"] = f_score(d)
    return d


def f_score(d):
    """0-6 quality checklist, six of Piotroski's nine tests that ARE
    reproducible from one scanner call. Null unless >=4 could be evaluated, so
    a name with no data cannot score 0 and read as junk."""
    tests = [
        d["fcf_yield"].notna() & (d["fcf_yield"] > 0),        # cash generative
        d["roic"].fillna(d["roe"]).gt(0),                     # returns positive
        d["fcf_conv"].gt(1),                                  # earnings cash-backed
        d["opm_delta"].gt(0),                                 # margin expanding
        d["debt_g"].lt(0),                                    # deleveraging
        d["rev_accel"].gt(0),                                 # growth accelerating
    ]
    have = [
        d["fcf_yield"].notna(), d["roic"].notna() | d["roe"].notna(),
        d["fcf_conv"].notna(), d["opm_delta"].notna(),
        d["debt_g"].notna(), d["rev_accel"].notna(),
    ]
    score = sum(t.fillna(False).astype(int) for t in tests)
    n_have = sum(h.astype(int) for h in have)
    return score.where(n_have >= 4)


# HOW EACH SUMMED COLUMN SCALES on an A+H class line (share_classes.weighted_view):
# caps by w_cap (the class's share of company cap), levels by w_lvl (its share of
# company shares), EV as class cap + that share of net debt. Every column
# sector_rows() and market_totals() sum sits on one of these lists; `n` is a count.
#
# book_u and fwd_earn_u ride with the CAPS: derive() builds both as cap / the
# line's own multiple (mcap/pb, mcap/fwd_pe), and P/B and forward P/E are priced
# off each line's own close, so `x * w_cap` is exactly class cap / class multiple.
# Scaled by w_lvl they would carry the other class's price (ICBC's H piece read
# ~20% too much forward earnings).
AGG_CAP_COLS = ("mcap", "mcap_u", "mcap_ff", "book_u", "fwd_earn_u")
AGG_LVL_COLS = ("rev_u", "ebit_u", "ebitda_u", "ni_u", "fcf_u", "equity_u",
                "netdebt_u", "rev_prev_u", "ni_prev_u", "ic_u", "nopat_u")
AGG_EV_COLS = ("ev_u",)

# fill_from_twin() classes for a split line's missing fields (see build()).
# Levels are company-wide and copied; book_u / fwd_earn_u are NOT levels here
# (see above) and are re-derived from the filled multiple instead.
TWIN_LVL_COLS = AGG_LVL_COLS
TWIN_RATE_COLS = ("rev_g", "eps_g", "eps_g3", "ni_g", "fcf_g", "rev_accel", "opm_delta",
                  "gross_margin", "op_margin", "fcf_margin", "roic", "roe",
                  "fcf_conv", "de", "current_ratio", "nd_ebitda", "debt_g",
                  "payout", "rule40", "rnd", "rev_emp", "fy1")
TWIN_DERIVED = {
    # the same definitions derive() uses, on USD levels
    "ps": lambda g: (g["mcap_u"] / g["rev_u"]).where(g["rev_u"] > 0),
    "ev_s": lambda g: (g["ev_u"] / g["rev_u"]).where(g["rev_u"] > 0),
    "fcf_yield": lambda g: 100 * g["fcf_u"] / g["mcap_u"],
    "ebit_ev": lambda g: 100 * g["ebit_u"] / g["ev_u"].where(g["ev_u"] > 0),
    "book_u": lambda g: g["mcap_u"] / g["pb"].where(g["pb"] > 0),
    "fwd_earn_u": lambda g: g["mcap_u"] / g["fwd_pe"].where(g["fwd_pe"] > 0),
}


def _ffcol(g):
    """Free-float cap column where the vendor served it, full cap where not."""
    return ("mcap_ff" if "mcap_ff" in g.columns and g["mcap_ff"].notna().any()
            else "mcap_u")


def _wsum(g, col):
    """Sum of a level column over the rows that carry it, or None."""
    if col not in g.columns:
        return None
    v = g[col]
    return float(v.sum()) if v.notna().any() else None


# THE OUTLIER GUARD on Sum/Sum multiples, and why it points DOWNWARD.
#
# An arithmetic mean of P/Es is dragged up by an expensive name. Sum/Sum has the
# mirror-image weakness and it is the less obvious of the two: a company's
# earnings land in the whole sector's denominator, so a name whose earnings are
# temporarily overstated — a demerger gain, an asset sale, a tax writeback —
# drags the aggregate DOWN, hard, and looks like value while doing it. A company
# contributes earnings in proportion to (sector multiple / its own multiple), so
# one trading at a tenth of its sector's multiple counts ten times its weight.
#
# Measured over 8,116 company-in-sector observations, that ratio has a median of
# 1.0, a 90th percentile of 2.1 and a 99th of 5.6 — and then a tail that is not
# valuation at all: Tata Motors Passenger Vehicles at a P/E of 1.5 on net income
# up 274% year over year (its demerger), Country Garden at 0.4 mid-restructuring,
# UTime at 0.03. Left alone, India's Industrials cell and its whole market P/E
# were being set by that tail.
#
# The floor sits at the 99.5th percentile. It WINSORIZES rather than excludes —
# the company keeps its capitalisation in the numerator and only its earnings
# contribution is bounded — because dropping it would silently shrink the sector
# too. Effect on the 2026-09-02 tape: India +0.74 turns, every other market
# under +0.11, and the answer is stable from K=4 to K=10, so nothing here is
# balanced on the constant.
#
# NOTE: web/app.js::_wtAgg is the parallel implementation of this same estimator
# for the boards that recombine in the browser. The two must move together.
WINSOR_K = 8.0


def _winsor_den(num_s, den_s):
    """Bound each row's denominator so no company can contribute more than
    WINSOR_K times its capitalisation share of the aggregate's denominator.

    Equivalent to flooring the company's own multiple at (median multiple / K),
    which is the form that makes the guard obviously scale-free: it asks only
    "how far below its peers is this multiple", never "is this number large".
    """
    ratio = num_s / den_s
    ratio = ratio[np.isfinite(ratio) & (ratio > 0)]
    if len(ratio) < 5:
        return den_s
    med = float(ratio.median())
    if not np.isfinite(med) or med <= 0:
        return den_s
    floor = med / WINSOR_K
    # den at the floor multiple = num / floor; take the smaller of the two.
    return np.minimum(den_s, num_s / floor)


# GROWTH IS A DIFFERENT PROBLEM FROM VALUATION, and the obvious fix does not work.
#
# Sum/Sum growth — this year's total over last year's — has the same shape as a
# Sum/Sum multiple, so the natural move is to winsorize the growth ratio the way
# WINSOR_K bounds a multiple. Measured, that fails, and the failure is
# instructive enough to record so nobody re-attempts it:
#
#   Vonovia grew earnings 920% and SK hynix 461%. One is an artefact of a
#   writedown base, the other is the memory cycle actually turning. They are a
#   factor of two apart in a statistic that runs to 82,000%, so NO ratio
#   threshold separates them. Capping at 10x moved Germany Real Estate from
#   +149% to +148% and Canada Communication Services from +345% to +339% —
#   nothing — while the cap tight enough to bite (5x) also cut Korea IT from
#   +391% to +364%, destroying a real earnings recovery to cosmetically improve
#   an artefact. Leave-one-out confirmed the diagnosis: the largest single
#   influence on any cell was INPEX, whose own growth is -1.1%. It is the cell's
#   ANCHOR, not an outlier. The instability is concentration, not extreme ratios.
#
# So the aggregate is left alone — it is not wrong, it is correctly reporting
# something genuinely volatile — and what ships instead is a MARKER saying when
# a cell's growth is a base effect. `base_eff_*` is the share of the cell's
# CURRENT level contributed by companies whose prior period was under a tenth of
# it: earnings that grew from nearly nothing, where the ratio is arithmetic
# rather than growth. Across 164 cells its median is 0% and its 90th percentile
# 3.3%, and at a 20% line it flags 7 cells — catching Germany Real Estate (63%),
# Sweden Financials (57%) and Canada Communication Services (46%) while leaving
# Korea IT (0%) and Korea Materials (1%) untouched. The number stays honest and
# the reader is told which kind of number it is.
#
# RATIO_CAP below is only a guard against arithmetic nonsense — a prior base of
# essentially zero producing a five-figure percentage. At 20x it changes no cell
# on the current tape by as much as a point; it exists so that a future divide-
# by-almost-nothing cannot put an absurd number on the board.
RATIO_CAP = 20.0
BASE_EFF_RATIO = 10.0            # "prior was under a tenth of current"
BASE_EFF_FLAG = 20.0             # % of current level, above which the cell is marked


def _base_effect(cur_s, prev_s):
    """% of the current level coming from companies growing off a ~zero base."""
    m = cur_s.notna() & prev_s.notna() & (cur_s > 0) & (prev_s > 0)
    if not m.any():
        return None
    tot = float(cur_s[m].sum())
    if not np.isfinite(tot) or tot <= 0:
        return None
    hot = m & (cur_s > prev_s * BASE_EFF_RATIO)
    return round(100 * float(cur_s[hot].sum()) / tot, 1)


def _agg(g, num, den, scale=1.0, den_positive=True, cap_total=None, winsor=False,
         ratio_cap=None):
    """The index-style aggregate Sum(num) / Sum(den), plus its cap coverage.

    Only rows carrying BOTH levels are summed — mixing a numerator from one set
    of companies with a denominator from another is not an aggregate of
    anything. `den_positive` restricts to a positive denominator, which is
    required for every earnings multiple: a loss-making name would otherwise
    cancel a profitable one and the sector's P/E would be an artefact of how
    the two happened to net. The coverage figure returned alongside is the
    share of the sector's market cap the surviving rows carry, so a reader can
    see when an aggregate is speaking for half a sector.
    """
    if num not in g.columns or den not in g.columns:
        return None, None
    m = g[num].notna() & g[den].notna()
    if den_positive:
        m &= g[den] > 0
    if not m.any():
        return None, None
    den_s = g.loc[m, den]
    if winsor:
        den_s = _winsor_den(g.loc[m, num], den_s)
    if ratio_cap:
        # ratio = num/den, so bounding it to [1/R, R] bounds den to [num/R, num*R].
        n_s = g.loc[m, num]
        den_s = np.minimum(np.maximum(den_s, n_s / ratio_cap), n_s * ratio_cap)
    d_ = float(den_s.sum())
    if not np.isfinite(d_) or d_ == 0:
        return None, None
    val = scale * float(g.loc[m, num].sum()) / d_
    if not np.isfinite(val):
        return None, None
    cov = None
    if cap_total:
        cov = round(100 * float(g.loc[m, "mcap_u"].fillna(0).sum()) / cap_total, 0)
    return round(val, 2), cov


def _wmean(g, col, cap_total=None):
    """Cap-weighted arithmetic mean. Correct for RATES (a return, a yield, an
    upside) — wrong for multiples, which take the aggregate form above."""
    if col not in g.columns:
        return None, None
    m = g[col].notna() & g["mcap_u"].notna()
    if not m.any():
        return None, None
    w = g.loc[m, "mcap_u"]
    tot = float(w.sum())
    if tot <= 0:
        return None, None
    val = float((g.loc[m, col] * w).sum()) / tot
    cov = round(100 * tot / cap_total, 0) if cap_total else None
    return (round(val, 2) if np.isfinite(val) else None), cov


def _wshare(g, test, have, cap_total=None):
    """Cap-weighted BREADTH: the share of sector cap passing a test, out of the
    cap that could be tested at all. The weighted twin of a pass-rate count."""
    m = have & g["mcap_u"].notna()
    if not m.any():
        return None
    base = float(g.loc[m, "mcap_u"].sum())
    if base <= 0:
        return None
    hit = float(g.loc[m & test, "mcap_u"].sum())
    return round(100 * hit / base, 1)


def sector_rows(d, gdp_by_market=None):
    """Per MARKET x sector aggregate — the leaderboard's fundamentals face.

    Ships THREE families side by side, and the board picks one:

      med_*   MEDIAN, equal weight. What the TYPICAL company in the sector
              looks like. Immune to a megacap, and the right answer when the
              question is "what am I likely to find if I open a name here".

      wt_*    WEIGHTED, index convention. What the sector looks like AS ONE
              COMPANY: multiples are Sum(cap)/Sum(earnings), growth is
              Sum(rev)/Sum(rev_prior)-1, margins are Sum(EBIT)/Sum(revenue),
              return is Sum(NOPAT)/Sum(invested capital), breadth is
              cap-weighted. This is the tradeable number — it is what an index
              fund holding the sector actually owns — and it is emphatically
              NOT a cap-weighted average of the members' ratios, which is
              biased upward by whichever name has the smallest denominator.

      cov_*   the share of the sector's market cap each weighted cell was
              actually built from, so a thin aggregate can be faded rather
              than believed.

    Plus size: `cap` (sector market cap, USD), `cap_share` (% of the market's
    covered cap), `rev` (sector revenue, USD), and against nominal GDP,
    `cap_gdp` and `rev_gdp`. And `top`, the five largest constituents with
    their weight — which is what makes a strange sector number diagnosable
    instead of merely surprising.
    """
    gdp_by_market = gdp_by_market or {}
    # market totals first: cap_share needs a denominator that is the MARKET,
    # not the sector, and it has to be the same denominator every row uses.
    mkt_cap = d.groupby("market")["mcap_u"].sum().to_dict()
    # ...and the same denominator float-adjusted, which is the one Wt % uses.
    mkt_cap_ff = (d.groupby("market")["mcap_ff"].sum().to_dict()
                  if "mcap_ff" in d.columns else {})

    out = []
    for (mkt, sec), g in d.groupby(["market", "sector"]):
        if not sec:
            continue
        med = lambda c: (None if g[c].notna().sum() < 3      # noqa: E731
                         else round(float(g[c].median()), 2))
        share = lambda m: (None if m.notna().sum() < 3       # noqa: E731
                           else round(100 * float(m.mean(skipna=True)), 1))
        cap = _wsum(g, "mcap_u") or 0.0
        cap_ff = _wsum(g, "mcap_ff") or cap
        rev = _wsum(g, "rev_u")
        gdp = (gdp_by_market.get(mkt) or {}).get("gdp_usd")
        mtot = mkt_cap.get(mkt) or 0.0
        mtot_ff = mkt_cap_ff.get(mkt) or mtot
        is_fin = sec in MASK_SECTORS

        # --- weighted (index) forms ---------------------------------------
        wt_fwd_pe, cov_fwd_pe = _agg(g, "mcap_u", "fwd_earn_u", cap_total=cap, winsor=True)
        wt_pe, cov_pe = _agg(g, "mcap_u", "ni_u", cap_total=cap, winsor=True)
        wt_pb, _ = _agg(g, "mcap_u", "book_u", cap_total=cap, winsor=True)
        wt_ev_s, cov_ev_s = _agg(g, "ev_u", "rev_u", cap_total=cap, winsor=True)
        wt_ev_ebitda, _ = _agg(g, "ev_u", "ebitda_u", cap_total=cap, winsor=True)
        wt_fcf_yield, cov_fcf = _agg(g, "fcf_u", "mcap_u", scale=100,
                                     cap_total=cap)
        wt_rev_g, cov_rev_g = _agg(g, "rev_u", "rev_prev_u", scale=100,
                                   cap_total=cap, ratio_cap=RATIO_CAP)
        wt_eps_g, cov_eps_g = _agg(g, "ni_u", "ni_prev_u", scale=100,
                                   cap_total=cap, ratio_cap=RATIO_CAP)
        # Not a correction to the two numbers above — a label for them. See the
        # RATIO_CAP block: a growth aggregate built mostly out of companies
        # coming off a near-zero base is a base effect, and the board says so
        # rather than quietly averaging it away.
        base_eff_rev = _base_effect(g["rev_u"], g["rev_prev_u"]) \
            if "rev_prev_u" in g.columns else None
        base_eff_eps = _base_effect(g["ni_u"], g["ni_prev_u"]) \
            if "ni_prev_u" in g.columns else None
        wt_op_margin, cov_opm = _agg(g, "ebit_u", "rev_u", scale=100,
                                     den_positive=True, cap_total=cap)
        wt_nd_ebitda, _ = _agg(g, "netdebt_u", "ebitda_u", cap_total=cap)
        if is_fin:
            wt_return, cov_ret = _agg(g, "ni_u", "equity_u", scale=100,
                                      cap_total=cap)
        else:
            wt_return, cov_ret = _agg(g, "nopat_u", "ic_u", scale=100,
                                      cap_total=cap)
        wt_upside, _ = _wmean(g, "upside", cap)
        wt_shy, _ = _wmean(g, "shy", cap)
        # Sum/Sum forms return a RATIO; growth wants it as a percentage change.
        if wt_rev_g is not None:
            wt_rev_g = round(wt_rev_g - 100, 2)
        if wt_eps_g is not None:
            wt_eps_g = round(wt_eps_g - 100, 2)

        # --- five largest constituents, with weight ------------------------
        # Ranked and weighted on FREE FLOAT, matching the Wt % beside them: a
        # sector whose top name is 90% government-held is not carried by that
        # name in any sense a holder can act on.
        top = []
        gg = g.sort_values(_ffcol(g), ascending=False)
        for _, r in gg.head(5).iterrows():
            mc = r.get(_ffcol(g))
            if not np.isfinite(mc or np.nan):
                continue
            top.append([
                r["symbol"],
                round(100 * float(mc) / cap_ff, 1) if cap_ff else None,
                None if not np.isfinite(r.get("fwd_pe") or np.nan) else round(float(r["fwd_pe"]), 1),
                None if not np.isfinite(r.get("rev_g") or np.nan) else round(float(r["rev_g"]), 1),
            ])

        out.append({
            "market": mkt, "sector": sec, "n": int(len(g)),
            # --- size -----------------------------------------------------
            "cap": int(cap) if cap else None,
            "cap_ff": int(cap_ff) if cap_ff else None,
            # WEIGHT IS FLOAT-ADJUSTED, size is not. `cap` is what the sector is
            # worth; `cap_share` is how much of the market you can own of it.
            "cap_share": round(100 * cap_ff / mtot_ff, 2) if mtot_ff else None,
            "cap_share_full": round(100 * cap / mtot, 2) if mtot else None,
            "rev": int(rev) if rev else None,
            "cap_gdp": round(100 * cap / gdp, 1) if (gdp and cap) else None,
            "rev_gdp": round(100 * rev / gdp, 1) if (gdp and rev) else None,
            "top": top,
            # --- medians (unchanged; the "typical company" face) ----------
            "med_fwd_pe": med("fwd_pe"), "med_pe": med("pe"),
            "med_ev_s": med("ev_s"), "med_pb": med("pb"),
            "med_fcf_yield": med("fcf_yield"), "med_rev_g": med("rev_g"),
            "med_eps_g": med("eps_g"), "med_op_margin": med("op_margin"),
            "med_roic": med("roic") if g["roic"].notna().sum() >= 3 else med("roe"),
            "med_nd_ebitda": med("nd_ebitda"), "med_shy": med("shy"),
            "med_upside": med("upside"),
            "pct_margin_exp": share(g["opm_delta"] > 0),
            "pct_rev_accel": share(g["rev_accel"] > 0),
            "pct_beat_both": share(g["beat_both"] > 0),
            "pct_profitable": share(g["pe"].notna()),
            # --- weighted (index) face ------------------------------------
            "wt_fwd_pe": wt_fwd_pe, "wt_pe": wt_pe, "wt_pb": wt_pb,
            "wt_ev_s": wt_ev_s, "wt_ev_ebitda": wt_ev_ebitda,
            "base_eff_rev": base_eff_rev, "base_eff_eps": base_eff_eps,
            "wt_fcf_yield": wt_fcf_yield, "wt_rev_g": wt_rev_g,
            "wt_eps_g": wt_eps_g, "wt_op_margin": wt_op_margin,
            "wt_roic": wt_return, "wt_nd_ebitda": wt_nd_ebitda,
            "wt_upside": wt_upside, "wt_shy": wt_shy,
            "wt_margin_exp": _wshare(g, g["opm_delta"] > 0,
                                     g["opm_delta"].notna(), cap),
            "wt_rev_accel": _wshare(g, g["rev_accel"] > 0,
                                    g["rev_accel"].notna(), cap),
            "wt_beat_both": _wshare(g, g["beat_both"] > 0,
                                    g["beat_both"].notna(), cap),
            "wt_profitable": _wshare(g, g["pe"].notna(),
                                     pd.Series(True, index=g.index), cap),
            # --- coverage of each weighted cell, in % of sector cap --------
            "cov_fwd_pe": cov_fwd_pe, "cov_pe": cov_pe, "cov_ev_s": cov_ev_s,
            "cov_fcf_yield": cov_fcf, "cov_rev_g": cov_rev_g,
            "cov_eps_g": cov_eps_g, "cov_op_margin": cov_opm,
            "cov_roic": cov_ret,
        })
    out.sort(key=lambda r: (r["market"], -(r["cap"] or 0)))
    return out


def market_totals(d, gdp_by_market=None):
    """One row per market: covered cap, covered revenue, and both against GDP.

    The denominator for every share on the boards. Stated as COVERED cap — the
    universe is index membership plus a size floor, not the whole exchange —
    so `cap_gdp` here is a Buffett indicator over what this platform tracks,
    not the official one.
    """
    gdp_by_market = gdp_by_market or {}
    out = {}
    for mkt, g in d.groupby("market"):
        cap = _wsum(g, "mcap_u") or 0.0
        cap_ff = _wsum(g, "mcap_ff") or cap
        rev = _wsum(g, "rev_u") or 0.0
        rec = {"n": int(len(g)), "cap": int(cap), "cap_ff": int(cap_ff),
               "rev": int(rev)}
        if cap:
            rec["float_pct"] = round(100 * cap_ff / cap, 1)
        gm = gdp_by_market.get(mkt) or {}
        if gm.get("gdp_usd"):
            rec["gdp"] = int(gm["gdp_usd"])
            rec["gdp_year"] = gm.get("year")
            rec["gdp_src"] = gm.get("source")
            rec["cap_gdp"] = round(100 * cap / gm["gdp_usd"], 1)
            rec["rev_gdp"] = round(100 * rev / gm["gdp_usd"], 1)
            for k in ("va_agri", "va_ind", "va_manuf", "va_serv"):
                if gm.get(k) is not None:
                    rec[k] = round(gm[k], 1)
        out[mkt] = rec
    return out


# Fields shipped per row. Kept explicit (not "everything in the frame") so a
# stray intermediate column cannot leak into the tab.
ROW_FIELDS = [
    "fwd_pe", "pe", "peg", "ps", "pb", "ev_s", "fcf_yield", "ebit_ev",
    "rev_g", "eps_g", "eps_g3", "ni_g", "fcf_g", "rev_accel", "opm_delta",
    "gross_margin", "op_margin", "fcf_margin", "roic", "roe", "fcf_conv",
    "de", "current_ratio", "nd_ebitda", "debt_g",
    "div_yield", "shy", "payout",
    "eps_surp", "rev_surp", "surprise", "upside", "tgt_disp", "rating",
    "n_analysts", "rule40", "beta", "rnd", "rev_emp", "mcap",
    "mcap_ff", "float_pct",
    "q_score", "v_score", "g_score", "qv_score", "garp", "f_score",
    "ret_basis", "bs_basis", "cf_basis", "is_basis", "fwd_basis", "market", "fy1",
    # Emitted so the tabs can respect the same rule the aggregates do: a row
    # with `dup` set is a second listing of a company already counted in the
    # market named by `dup_of`, and must not enter any cap total.
    "dup", "dup_of",
]
PCT_OUT = ([f + "_p" for f in PCT_FIELDS] + ["ret_p"]
           + [f + "_g" for f in PCT_FIELDS])


def _int_or_none(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return int(round(v)) if np.isfinite(v) else None


def _str_or_none(v):
    if v is None or (isinstance(v, float) and not np.isfinite(v)):
        return None
    s = str(v)
    return s if s else None


def _float_or_none(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return round(v, 6) if np.isfinite(v) else None


def _json_num(v):
    """json.dumps default= for numpy scalars in the share-class report."""
    if isinstance(v, (np.integer,)):
        return int(v)
    if isinstance(v, (np.floating,)):
        return float(v) if np.isfinite(v) else None
    if isinstance(v, np.bool_):
        return bool(v)
    return str(v)


def build(only=None):
    t0 = time.time()
    sym_by_tv, sec_by_sym, reg_by_sym = joins()
    want = [m for m in markets.MARKETS if not only or m in only]

    frames, stats = [], {}
    _last_scan_t = 0.0
    for i, mkey in enumerate(want):
        print(f"  {mkey}…", end=" ", flush=True)
        try:
            _last_scan_t = time.time()   # spacing is measured call-to-call
            raw = scan(mkey)
        except Exception as e:                       # noqa: BLE001
            print(f"FAILED ({type(e).__name__}: {e}) — market skipped")
            stats[mkey] = 0
            continue
        d = derive(raw, mkey)

        syms = []
        for tv, nm in zip(raw["tv"], raw["name"]):
            s = sym_by_tv.get(tv)
            if s is None and mkey == "US":
                s = norm_us(nm)
            syms.append(s)
        d["symbol"] = syms
        d["sector"] = [sec_by_sym.get(s) for s in syms]
        d["market"] = mkey
        d = d[d["symbol"].notna() & d["sector"].notna()].copy()
        # Only keep rows the universe actually files under THIS market, so a
        # cross-listed line (NVDA on NEO, an HK H-share) cannot land twice.
        d = d[[reg_by_sym.get(s) == markets.MARKETS[mkey]["region"]
               for s in d["symbol"]]]
        d = d[d["sector"] != "ETF"]
        d = d.drop_duplicates(subset="symbol", keep="first")
        stats[mkey] = len(d)
        _fy_n = int(d["_fy_pos"].sum())
        FWD_NTM_COV[mkey] = round(int(d["_ntm_has"].sum()) / _fy_n, 3) if _fy_n else None
        d = d.drop(columns=["_ntm_has", "_fy_pos"])
        cl = CAP_LAG.get(mkey) or {}
        print(f"{len(raw)} scanned -> {len(d)} joined · cap struck "
              f"close[{cl.get('usual_k', 0)}] usually, {cl.get('rescaled', 0)} "
              f"rescaled (median {cl.get('median_adj_pct', 0)}%)")
        frames.append(d)
        # Spacing floor between SCANNER CALLS, not a pause added to the work —
        # same change as fetch_valuation (2026-09-08), where an unconditional
        # sleep(8) per market was 38% of the stage. The per-market work already
        # exceeds the gap most of the time; this charges only the remainder and
        # can never sleep less than the >=8s rule requires.
        if i < len(want) - 1:
            _gap = 8.0 - (time.time() - _last_scan_t)
            if _gap > 0:
                time.sleep(_gap)

    if FWD_NTM_COV:
        print("  fwd P/E twelve-month coverage (names with next-FY EPS that also carry it; "
              "* = on that basis): " + ", ".join(
                  f"{m} {round(100 * v)}%{'*' if m in FWD_NTM_MARKETS else ''}"
                  for m, v in FWD_NTM_COV.items() if v is not None))
        for m, v in FWD_NTM_COV.items():
            if v is None:
                continue
            if m in FWD_NTM_MARKETS and v < 0.70:
                print(f"  WARN: fwd P/E basis — {m} is on twelve months but only "
                      f"{round(100 * v)}% of its names carry the figure; review FWD_NTM_MARKETS")
            elif m not in FWD_NTM_MARKETS and v >= 0.85:
                print(f"  NOTE: fwd P/E basis — {m} has {round(100 * v)}% twelve-month "
                      "coverage; it could join FWD_NTM_MARKETS")
    if not frames:
        raise SystemExit("every market failed — refusing to write")
    d = pd.concat(frames, ignore_index=True)

    # FLOAT OVERRIDES fill a NULL float only (float_overrides.py says when a
    # row earns one); mcap_ff is recomputed for those rows and no others.
    _ov = pd.Series([float_overrides.float_for(s, None) if na else None
                     for s, na in zip(d["symbol"], d["float_pct"].isna())],
                    index=d.index, dtype="float64").clip(lower=0, upper=100)
    _ov = _ov[_ov.notna()]
    if len(_ov):
        d.loc[_ov.index, "float_pct"] = _ov
        d.loc[_ov.index, "mcap_ff"] = d.loc[_ov.index, "mcap"] * _ov / 100
        print(f"  float overrides applied: {', '.join(d.loc[_ov.index, 'symbol'])}")

    # Nominal GDP per market, for the Cap/GDP and Rev/GDP columns. Cached by
    # gdp.py; an empty cache simply leaves those two columns blank rather than
    # failing the run, because they are context and the tape is the product.
    _gdp_env = gdp_mod.load()
    _gdp = (_gdp_env or {}).get("markets") or {}
    if not _gdp:
        print("  NOTE: no data/gdp.json — Cap/GDP and Rev/GDP will be blank "
              "(run pipeline/gdp.py)")

    # Cross-listings can only be seen once every market is in one frame.
    d = mark_duplicates(d)
    # Captured BEFORE the split can move flags: right here an empty-logoid line
    # can only be flagged through the name key.
    name_key_merges = [
        {"sym": r.symbol, "market": r.market, "kept": r.dup_sym, "kept_market": r.dup_of,
         "desc": _str_or_none(r.desc), "dom": _str_or_none(r.dom),
         "mcap": _int_or_none(r.mcap)}
        for r in d.loc[d["dup"] & (d["logoid"].fillna("") == ""),
                       ["symbol", "market", "dup_sym", "dup_of", "desc", "dom", "mcap"]
                       ].itertuples(index=False)]
    # A+H companies are two non-fungible classes, not a cross-listing: split
    # each into its Hong Kong and China lines (share_classes.py). Clears their
    # dup flags and sets w_cap / w_lvl, which every total below runs through.
    d, share_report = share_classes.link_share_classes(
        d, _local_per_usd, dom_to_mkt=DOM_TO_MKT)
    # ...and each class piece needs its own levels: a split line missing a
    # company-level field takes it from its twin (never over a served value).
    # Before masking and percentiles, so both see the filled row.
    _dy_na = d["div_yield"].isna()
    _rev_na = d["rev_u"].isna()                 # for the twin's is_basis below
    _fpe_na = d["fwd_pe"].isna()                # for the twin's fwd_basis below
    d, twin_fills = share_classes.fill_from_twin(
        d, _local_per_usd, lvl_cols=TWIN_LVL_COLS,
        ev_cols=(("ev_u", "mcap_u", 1.0, True),),
        price_cols=("pe", "fwd_pe", "pb"), inv_price_cols=("div_yield",),
        rate_cols=TWIN_RATE_COLS, derived=TWIN_DERIVED)
    _dy = _dy_na & d["div_yield"].notna()       # shy = dividend + buyback yield
    if _dy.any():
        d.loc[_dy, "shy"] = d.loc[_dy, "shy"].fillna(0) + d.loc[_dy, "div_yield"]
        twin_fills["shy"] = int(_dy.sum())
    # A revenue line filled from the twin IS the twin's income statement, so
    # it carries the twin's basis (IS_FY), not the blank this line scanned with.
    _got = _rev_na & d["rev_u"].notna() & d["is_basis"].isna()
    if _got.any() and "split_twin" in d.columns:
        _isb = dict(zip(d["symbol"], d["is_basis"]))
        d.loc[_got, "is_basis"] = [_isb.get(t) for t in d.loc[_got, "split_twin"]]
    # Likewise a forward P/E priced off the twin's EPS carries the twin's basis.
    _gotf = _fpe_na & d["fwd_pe"].notna() & d["fwd_basis"].isna()
    if _gotf.any() and "split_twin" in d.columns:
        _fb = dict(zip(d["symbol"], d["fwd_basis"]))
        d.loc[_gotf, "fwd_basis"] = [_fb.get(t) for t in d.loc[_gotf, "split_twin"]]
    share_report["twin_fills"] = twin_fills
    print("  twin fills: " + (", ".join(f"{k} {v}" for k, v in sorted(twin_fills.items()))
                              or "none needed"))
    # Par-priced preferred lines lose their per-line price ratios (see
    # par_preferreds) — before PEG, masking and percentiles, so none of them
    # ranks a preferred's P/E of 2 as the cheapest in its sector.
    _pp = par_preferreds(d)
    if _pp.any():
        d.loc[_pp, [c for c in PAR_PREF_BLANK if c in d.columns]] = np.nan
        print(f"  par-priced preferred lines: {int(_pp.sum())} lose P/E, Fwd P/E, "
              f"P/B, yield and upside: " + ", ".join(sorted(d.loc[_pp, "symbol"])))
    # PEG (2026-11-21): trailing P/E / 3-year diluted EPS growth (%/yr). Here,
    # after the twin fill, so a split line prices its own P/E on its twin's
    # history. Null where either leg is not positive: shrinking EPS has no PEG.
    # Growth capped at PEG_G_CAP %/yr: measured 2026-11-21, the 15% of valid rows
    # growing faster (a rebound off a tiny base: NVDA 0.17 -> 4.90, +204%/yr) took
    # 92% of the 200 cheapest PEGs uncapped, printing 0.00-0.08. The web cell marks
    # a capped row and shows the uncapped ratio on hover.
    d["peg"] = (d["pe"] / d["eps_g3"].clip(upper=PEG_G_CAP)).where(
        (d["pe"] > 0) & (d["eps_g3"] > 0))
    d = mask_by_sector(d)
    d = pct_ranks(d)
    d = composites(d)

    rows = {}
    fields = [f for f in ROW_FIELDS if f in d.columns] + \
             [f for f in PCT_OUT if f in d.columns]
    int_fields = (set(PCT_OUT) | {"f_score", "n_analysts", "q_score",
                                  "v_score", "g_score", "qv_score", "garp",
                                  "fy1"})
    for rec in d[["symbol"] + fields].to_dict("records"):
        sym = rec.pop("symbol")
        clean = {}
        for k, val in rec.items():
            if val is None or (isinstance(val, float) and not np.isfinite(val)):
                continue
            if isinstance(val, str):
                clean[k] = val
            elif isinstance(val, (np.floating, float, np.integer, int)):
                if k in int_fields:
                    clean[k] = int(round(float(val)))
                elif k in ("mcap", "mcap_ff"):
                    clean[k] = int(val)
                else:
                    clean[k] = round(float(val), 2)
        rows[sym] = clean

    # THE ONE AGGREGATION FRAME: fungible duplicates dropped, A+H lines scaled
    # to their class. Built once; both total builders read it.
    agg = share_classes.weighted_view(
        d, cap_cols=AGG_CAP_COLS, lvl_cols=AGG_LVL_COLS,
        ev_cols=AGG_EV_COLS, ev_cap_col="mcap_u")

    env = {
        # SETTLED SESSION, not the fetch wall clock (fixed 2026-09-18). This
        # stamp is what the platform ages every other file against, so a
        # rebuild outside the nightly window used to date it a day AHEAD of
        # the close it describes and read 19 current files as stale. The
        # wall clock is kept as `fetched_at` — it was never the session.
        "as_of": common.settled_session(),
        "fetched_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "markets": {m: stats.get(m, 0) for m in want},
        "region": "All markets",
        "method": (
            "One TradingView scanner call per market — US, India, Japan, Korea, "
            "Hong Kong, Taiwan, Canada, Singapore — over every primary line and "
            f"ADR above ${MIN_MCAP / 1e6:.0f}M (converted at the live FX rate, so "
            "the floor is the same REAL size everywhere), joined to the rotation "
            "universe's own GICS-11 buckets. Every metric carries a WITHIN "
            "SECTOR x MARKET percentile (suffix _p) oriented so 100 = most "
            "attractive — valuation and leverage are inverted, so the cheapest "
            "name in its sector and market scores 100 — plus a separate GLOBAL "
            "within-sector percentile (suffix _g). The two are never blended: "
            "median P/B inside Health Care is 1.61 in Japan against 6.51 in "
            "India, so one pooled rank would sort countries rather than "
            f"companies. Pools with fewer than {MIN_SECTOR_N} populated names "
            f"(or {MIN_GLOBAL_N} globally) get no percentile. EV multiples, "
            "gross/FCF margin and net-debt/EBITDA are NULLED for Financials and "
            "Real Estate (debt is the business there) and ROE stands in for "
            "ROIC. ROIC is computed net of cash at each market's STATUTORY tax "
            "rate — 21% US, 25.2% India, 30.6% Japan, 16.5% Hong Kong — never a "
            "flat US rate. Forward P/E is close / consensus EPS for the NEXT "
            "TWELVE MONTHS (the next four quarters still to be reported) in the "
            "markets where TradingView carries that figure for most names — "
            f"{', '.join(sorted(FWD_NTM_MARKETS))} — so every company there is "
            "quoted over one horizon whatever its fiscal year (fwd_basis=12M). "
            "Elsewhere, and for a name there with no twelve-month figure, it is "
            "close / consensus EPS for the NEXT FISCAL YEAR TO BE REPORTED, so "
            "for a mid-year company much of it is already history. "
            "P/S is likewise computed, as market cap / TTM revenue, because "
            "TradingView's price_sales_current is a PER-LINE ratio that hands "
            "one company two answers when it has two share classes. BASIS: the income "
            "statement is TTM, except where TradingView serves no TTM statement "
            "at all (a semi-annual reporter whose new half-year is indexed but "
            "not yet populated, or a recent listing) — there the WHOLE statement "
            "is the last full FISCAL YEAR, flagged is_basis=FY; balance-sheet and "
            "cash-flow figures "
            "fall back to the last full FISCAL YEAR where the quarterly filing "
            "does not exist — all of India (SEBI requires no quarterly balance "
            "sheet: the _fq fields are 7-12% populated against 99%+ annual) and "
            "the cash-flow half of Japan and Hong Kong. Each row carries "
            "bs_basis and cf_basis saying which it used. Analyst targets and "
            "earnings surprise are 80% populated in the US but only 6-38% "
            "elsewhere, so those columns are largely a US read. SNAPSHOT ONLY: "
            "no point-in-time history sits behind this, so nothing here can be "
            "backtested; TTM-vs-last-FY deltas are the only time dimension one "
            "call exposes. MARKET CAP is TradingView's, moved to the close shown: "
            "TradingView strikes it on an earlier close for most non-US rows, so "
            "it is scaled by the price move since that close (and EV by the same "
            "amount); cap_lag says how many rows moved in each market."
        ),
        "n": len(rows),
        # AGGREGATES RUN ON THE DE-DUPLICATED FRAME. The per-symbol `rows`
        # above keep every line — the TSM ADR is a real, buyable US listing and
        # belongs in a US screen — but a cap total that counts one company
        # twice is simply wrong, so the sums see each company once. A+H lines
        # are kept in both markets at their class values (weighted_view).
        "sectors": sector_rows(agg, _gdp),
        "market_totals": market_totals(agg, _gdp),
        "gdp_as_of": (_gdp_env or {}).get("as_of"),
        # LISTING CURRENCY PER MARKET, 16 numbers rather than a field on every
        # row. Size ships in USD so the column sorts across the whole tape, but
        # on a non-USD board that number cannot be reconciled with the Close
        # beside it — nobody carries "TCS is $88.9B" and "TCS is Rs2,342" in
        # the same head. With the rate here the board can print the local cap
        # too, at a cost of 16 floats instead of 9,757 extra fields.
        "fx": {m: {"ccy": markets.MARKETS[m]["ccy"],
                   "per_usd": round(_local_per_usd(m), 4)}
               for m in want if stats.get(m)},
        # What fresh_cap() did per market: the usual close the cap was struck
        # on (usual_k, 1 = the previous close), rows read cleanly, rows moved,
        # and the size of the move. Over the SCANNED rows, before the join.
        "cap_lag": {m: CAP_LAG[m] for m in want if m in CAP_LAG},
        # Forward P/E basis per market (FWD_NTM_MARKETS) and the twelve-month
        # coverage each market measured this run over its joined names.
        "fwd_ntm_markets": sorted(FWD_NTM_MARKETS),
        "fwd_ntm_cov": {m: FWD_NTM_COV[m] for m in want if m in FWD_NTM_COV},
        "rows": rows,
    }

    # Last line of defence: never let a degraded run replace a good file.
    if OUT.exists():
        try:
            _prev = json.loads(OUT.read_text())
            prev_n = int(_prev.get("n", 0))
            prev_m = {k: int(v or 0) for k, v in (_prev.get("markets") or {}).items()}
        except Exception:                            # noqa: BLE001
            prev_n, prev_m = 0, {}
        if prev_n and len(rows) < prev_n * MIN_KEEP_FRAC:
            raise SystemExit(
                f"ABORT: {len(rows)} names is under {MIN_KEEP_FRAC:.0%} of the "
                f"{prev_n} in the existing {OUT.name} — refusing to overwrite "
                "good data with a degraded scan.")
        # A market that FAILED is not a market that shrank. On 2026-10-30 a DNS
        # outage failed China, Australia and nine European markets mid-run; the
        # 9,411 names left were 60% of 15,622, so the floor above let a file with
        # no China (and no A+H split) through. Yesterday's whole file is the
        # better answer than today's minus whole markets.
        lost = {m: prev_m[m] for m, k in stats.items() if not k and prev_m.get(m)}
        if prev_n and sum(lost.values()) > prev_n * MAX_FAILED_SHARE:
            raise SystemExit(
                f"ABORT: {len(lost)} market(s) failed ({', '.join(lost)}), "
                f"{sum(lost.values())} of the {prev_n} names in the existing "
                f"{OUT.name} — keeping it rather than writing a file without them.")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(env, separators=(",", ":")))

    # THE DUPLICATE LIST AS ITS OWN FILE, and why it cannot just be a field.
    # The country board does not read the sector aggregates computed above — it
    # recomputes them in the browser from the rotation rows, so a de-duplication
    # applied only here reached the sector tabs and left the board's own market
    # cap column counting Alphabet twice. The tab needs the flag on every face,
    # including the momentum face that never loads this 13MB envelope, so the
    # 200-odd flagged symbols ship as ~10KB of their own next to gdp.json.
    dup_out = OUT.parent / "dup_lines.json"
    dup_map = {s: (r.get("dup_of") or True)
               for s, r in rows.items() if r.get("dup")}
    # A+H class weights ride in the same file (share_classes.py): every face
    # already loads it, and web/app.js scaleSplit() mirrors weighted_view().
    split = {}
    if "w_cap" in d.columns:
        for r in d.loc[d["w_cap"].notna(),
                       ["symbol", "w_cap", "w_lvl", "split_twin", "split_home"]
                       ].itertuples(index=False):
            split[r.symbol] = {"w_cap": round(float(r.w_cap), 6),
                               "w_lvl": round(float(r.w_lvl), 6),
                               "twin": [r.split_twin], "home": r.split_home}
    dup_out.write_text(json.dumps({
        "as_of": env.get("as_of"),
        "method": ("Lines that are a second listing of a company already counted "
                   "elsewhere on the tape — a cross-listing or a dual share "
                   "class. The value is the market whose line was KEPT. These "
                   "symbols are real, tradeable securities and belong in a "
                   "screen; they must not enter any capitalisation total. "
                   "A+H share-class lines are NOT in `symbols`: both lines of a "
                   "split company count, at their class weights under `split`."),
        "n": len(dup_map), "symbols": dup_map,
        "split_method": ("A+H companies are split by share class — H-shares "
                         "count in Hong Kong, A-shares in China (Hang Seng / CSI "
                         "convention); w_cap scales mcap and mcap_ff to the "
                         "class, w_lvl (class shares ÷ company shares) scales "
                         "revenue, earnings and debt"),
        "n_split": len(split), "split": split,
        "fallback": [{"h": f["h"], "a": f["a"], "why": f["why"]}
                     for f in share_report.get("fallback", [])],
    }, separators=(",", ":")))
    print(f"  wrote {dup_out.name} — {len(dup_map)} duplicate lines, "
          f"{len(split)} A+H class lines")

    # HAND-CHECK AND QA FILES, both in data/ (not shipped). The share-class
    # report carries h_cap / a_cap / ratio per split plus every merge the
    # empty-logoid name key made; identity_lines is the per-line identity
    # qa_checks C16 re-derives the dedupe and the split from, offline.
    as_of = env.get("as_of")
    split_syms = set(split)
    for nk in name_key_merges:
        nk["split"] = nk["sym"] in split_syms   # an A+H pair the split then took over
    rep = dict(share_report, as_of=as_of, name_key_merges=name_key_merges)
    (config.DATA_DIR / "share_class_report.json").write_text(
        json.dumps(rep, separators=(",", ":"), default=_json_num))
    # `close`, `prim`, `typ` and `sub` ride along from 2026-09-18 so the whole
    # of mark_duplicates() can be REPLAYED from this file — every rule change
    # is now judged by replaying it on a mid-session tape and a settled one and
    # reading the merges it moves, which needs the survivor inputs too.
    # `mcap_id` (2026-10-28) is the unmoved TradingView cap mark_duplicates()
    # matches on; `mcap` is the cap moved to the served close.
    ident_cols = ["market", "dom", "logoid", "desc", "shs", "mcap",
                  "close", "prim", "typ", "sub", "mcap_id"]
    ident = {}
    for r in d[["symbol"] + ident_cols].itertuples(index=False):
        ident[r.symbol] = [r.market, _str_or_none(r.dom), _str_or_none(r.logoid),
                           _str_or_none(r.desc), _int_or_none(r.shs), _int_or_none(r.mcap),
                           _float_or_none(r.close), bool(r.prim),
                           _str_or_none(r.typ), _str_or_none(r.sub),
                           _int_or_none(r.mcap_id)]
    (config.DATA_DIR / "identity_lines.json").write_text(json.dumps(
        {"as_of": as_of, "cols": ident_cols, "rows": ident}, separators=(",", ":")))
    print(f"  wrote share_class_report.json ({len(share_report.get('split', []))} "
          f"split, {len(share_report.get('fallback', []))} fallback, "
          f"{len(rep['name_key_merges'])} name-key merges) and "
          f"identity_lines.json ({len(ident)} lines)")
    mb = OUT.stat().st_size / 1e6
    cov = lambda f: 100 * sum(1 for r in rows.values() if f in r) / max(1, len(rows))  # noqa: E731
    print(f"  wrote {OUT.name} — {len(rows)} names across "
          f"{sum(1 for v in stats.values() if v)} markets, "
          f"{len(env['sectors'])} sector rows, {mb:.2f}MB in {time.time() - t0:.1f}s")
    print(f"  coverage: fwd P/E {cov('fwd_pe'):.0f}% · FCF yield {cov('fcf_yield'):.0f}% "
          f"· ROIC/ROE {cov('ret_p'):.0f}% · Q {cov('q_score'):.0f}%")
    return env


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--markets", help="comma-separated subset, e.g. US,India")
    a = ap.parse_args()
    only = [s.strip() for s in a.markets.split(",")] if a.markets else None
    print("fundamentals: scanning", ", ".join(only or markets.MARKETS))
    build(only)


if __name__ == "__main__":
    main()
