"""Sector-rotation / relative-strength scanner.

Top-down bridge between the Macro tab's sector-INDEX heatmap and the stock
scanners: for every company it computes multi-timeframe total returns
(1W/2W/3W/1M/3M/6M/YTD/1Y), then ranks each name against BOTH its own sector
and its own market (region). The goal is a rotation read — which sector the
money is flowing into, and which names inside it are leading vs lagging.

Everything is derived from ohlcv.parquet (already fetched from TradingView /
IBKR); no new network calls. Relative strength is measured against
constituent MEDIANS computed here, so it needs no external benchmark plumbing
and works identically across US / India / Japan / Korea / HK / Taiwan.

Outputs web/data/rotation.json:
  rows[]    one per liquid company, ordered region -> sector -> momentum
  sectors[] one per (region, sector): medians, breadth, adv/dec, leader/laggard
  regions{} per-region median return by timeframe (the market's own baseline)
"""
import json
import sys
import time
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

# tiny regions (Canada/Europe) can have a sector whose 1Y column is all-NaN;
# median over it is a harmless empty slice — keep it out of the cron log.
warnings.filterwarnings("ignore", message="Mean of empty slice")
warnings.filterwarnings("ignore", message="All-NaN slice encountered")

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common
import markets
import share_classes
import line_status

# trading-session windows for each timeframe label
WIN = {"1w": 5, "2w": 10, "3w": 15, "1m": 21, "2m": 42, "3m": 63, "6m": 126, "1y": 252}

# MARKET BETA / R-SQUARED (2026-08-19). Beta alone is not a risk number, and this
# tape proves it: over half the liquid US names above $3bn regress on the S&P with
# an R-squared under 10%, i.e. the market explains under a tenth of their daily
# movement, so the slope is fitted through a shapeless cloud. AngloGold reads
# beta 1.89 on 1Y and 0.84 on 3Y with R-squared 17%/6% — and it ROSE 7.7% in the
# 2025 tariff crash that took the S&P down 18.9%. So beta ships with the two
# things that make it honest: the R-squared that says whether the line means
# anything, and a second window that exposes how unstable the estimate is.
#
# Method choices, each measured on this data rather than assumed:
#   SIMPLE returns, not log — beta is meant to be portfolio-additive (a
#     portfolio's return is the weighted sum of simple returns; logs don't add
#     that way). Empirically the two agree to the third decimal.
#   DAILY, not weekly — weekly moved AU 1.89 -> 2.29 and THC 0.58 -> 0.89 off
#     only 52 observations, roughly 2.2x the standard error. Daily's own bias
#     (non-synchronous trading drags beta down for thin names) is small on the
#     liquid rows this is read on.
#   NO forward-fill — aligning on dates where BOTH have a real close. Filling
#     manufactures zero-return days and drags beta toward zero.
#   NO winsorising — clipping at +/-10% barely moved beta (1.89 -> 1.88) but
#     inflated R-squared (DELL 14.8 -> 21.3) by deleting exactly the
#     idiosyncratic earnings gaps R-squared exists to reveal.
# Regressed on the region's OWN market index, so an Indian name is never scored
# against the S&P; regions with no index here ship null rather than a wrong number.
BETA_WIN = {"1y": 252, "3y": 756}
# A window only ships under its own label when it IS that long — 90% of nominal,
# which absorbs ordinary calendar gaps but refuses to print a 2.2-year regression
# in a column headed 3Y. India's NIFTY history is 549 sessions today, so India
# ships a 1Y beta and no 3Y one; that is the honest outcome, not a gap to paper
# over. A loose floor here is invisible in the output, which is the worst kind of
# wrong: it was set to 400 first and shipped 548-session "3Y" betas.
BETA_MIN = {lbl: int(win * 0.9) for lbl, win in BETA_WIN.items()}
BETA_OUT = ["beta_1y", "r2_1y", "beta_3y", "r2_3y", "beta_se_1y"]


def _ols_beta(sr, mr):
    """(beta, r2_pct, se) of stock returns on market returns. None if too thin.

    se is the textbook standard error of the slope — free once the residual
    variance is known, and the only thing that stops two betas 0.3 apart from
    being read as a real difference when their error bars overlap.
    """
    n = len(sr)
    if n < 30:
        return None, None, None
    vm = float(np.var(mr, ddof=1))
    vs = float(np.var(sr, ddof=1))
    if not (np.isfinite(vm) and vm > 0 and np.isfinite(vs) and vs > 0):
        return None, None, None
    cov = float(np.cov(sr, mr, ddof=1)[0, 1])
    beta = cov / vm
    corr = cov / np.sqrt(vs * vm)
    r2 = float(np.clip(corr * corr, 0.0, 1.0))
    # SSE = SST(1-r2); s2_resid = SSE/(n-2); SE = sqrt(s2_resid / sum((m-mbar)^2))
    s2 = vs * (1.0 - r2) * (n - 1) / (n - 2)
    se = float(np.sqrt(s2 / ((n - 1) * vm)))
    return beta, r2 * 100.0, se


def market_returns():
    """region -> daily simple % returns of that region's market index.

    Loads its OWN copies instead of reusing load_index_closes(). That helper is
    first-wins across macro_series then benchmarks, and macro_series' ^GSPC holds
    549 sessions against benchmarks' 2,543 — so every beta here silently
    regressed a 2-year index and the "3Y" figures all drifted toward their 1Y
    values (DELL 1.89 -> 1.98, MU 2.37 -> 2.49). The leaderboard's index columns
    only ever look back 1Y, so that helper is fine for them and is left alone;
    a 3Y regression needs the LONGEST series available for the ticker.
    """
    src = {}
    for path in (config.DATA_DIR / "macro_series.parquet", config.BENCHMARKS_PARQUET):
        try:
            m = pd.read_parquet(path)
            m["date"] = pd.to_datetime(m["date"])
            for sym, g in m.groupby("symbol"):
                ser = g.set_index("date").sort_index()["close"]
                if sym not in src or len(ser) > len(src[sym]):
                    src[sym] = ser
        except Exception as e:                       # noqa: BLE001
            print(f"WARN: beta benchmark load failed for {path.name} ({e})")
    out = {}
    for reg, ticker in MARKET_INDEX.items():
        ser = src.get(ticker)
        if ser is None or len(ser) < BETA_MIN["1y"]:
            continue
        out[reg] = (ser.astype(float).pct_change() * 100.0).dropna()
        print(f"  beta benchmark {reg}: {ticker} {len(ser)} bars "
              f"from {ser.index[0].date()}")
    return out


def beta_fields(close_s, mret):
    """{beta_1y, r2_1y, beta_3y, r2_3y, beta_se_1y} for one name, or blanks."""
    blank = {"beta_1y": None, "r2_1y": None, "beta_3y": None,
             "r2_3y": None, "beta_se_1y": None}
    if mret is None or close_s is None:
        return blank
    # Slice before differencing — only the longest window is ever needed — but
    # slice GENEROUSLY. Cutting to 3y+5 closes looked right and was wrong: the
    # inner join against the index calendar then dropped enough rows that
    # tail(756) returned FEWER than 756, so the "3Y" beta silently regressed a
    # shorter, more recent window and every value drifted toward its own 1Y
    # figure (DELL 1.89 -> 1.98, MU 2.37 -> 2.49). A short window that still
    # clears BETA_MIN is invisible in the output, which is the worst kind of
    # wrong. 2x the longest window costs nothing and leaves the join room.
    sret = (close_s.astype(float).tail(BETA_WIN["3y"] * 2).pct_change() * 100.0).dropna()
    if len(sret) < BETA_MIN["1y"]:
        return blank
    joined = pd.concat([sret.rename("s"), mret.rename("m")], axis=1,
                       join="inner").dropna()
    out = dict(blank)
    for lbl, win in BETA_WIN.items():
        d = joined.tail(win)
        if len(d) < BETA_MIN[lbl]:
            continue
        beta, r2, se = _ols_beta(d["s"].values, d["m"].values)
        if beta is None:
            continue
        out[f"beta_{lbl}"] = common.rnd(beta)
        out[f"r2_{lbl}"] = common.rnd(r2, 1)
        if lbl == "1y":
            out["beta_se_1y"] = common.rnd(se)
    return out

# Minimum stored bars to appear at all. Was 3M+1 (64), which silently hid every
# recent listing for its entire first quarter -- and the 2026-08-02 US expansion
# made that bite on the two biggest names it added, both brand-new listings:
# SpaceX (NASDAQ:SPCX, ~$1.44tn, 34 bars) and SK hynix's sponsored ADR
# (NASDAQ:SKHY, ~$875bn, 16 bars). At 64 the largest company on the US tape was
# absent from the rotation read until October.
#
# 15 sessions is the real floor: it is the shortest window this tab actually
# prices (the 3W return) and the minimum ATR(14) needs. Below ~3M of history a
# name simply carries null 3M/6M/1Y returns, and therefore a null Mom Score since
# the blend needs all three; pandas' median skips nulls, so these names join the
# 1W/2W/3W sector medians -- where a newly listed megacap genuinely belongs --
# without touching the longer-horizon ones. 52-week range position is
# necessarily degenerate on that little history; it reads as a near-extreme.
MIN_BARS = 15

# NEW LISTINGS (2026-10-30). The 15-session floor still hid every IPO for its
# first three weeks: Jio Platforms (NSE:JPL, ~$137bn, listed 2026-10-28), India's
# second-largest company, was absent from the Markets tab, the company search
# and every page built from this file, along with ~20 other October listings
# (Elice, Zetwerk, ICICI Life, Paras Healthcare ...). A name under MIN_BARS now
# joins when it IS a new listing: first bar within NEW_LISTING_DAYS calendar
# days of the run's as_of, last bar within NEW_LISTING_FRESH (still trading).
# That keeps out the short lines that are not new listings: dead tickers
# (NFEGP, one bar in September), TEMP lines after a corporate action (A1O.DE)
# and gappy lines whose few bars span months (2943.HK, first bar in April).
# Such a row carries only what its history can price: close, 1D, the returns
# whose window fits, traded value, market cap. ATR(14) and the 52-week range
# stay BLANK below MIN_BARS: on two sessions ATR is the listing day's range and
# the "52-week" high/low is only the high/low since listing.
NEW_LISTING_DAYS = 35
NEW_LISTING_FRESH = 7


def is_new_listing(df: pd.DataFrame, as_of: pd.Timestamp) -> bool:
    """A short history that starts recently and is still trading."""
    return ((as_of - df.index[0]).days <= NEW_LISTING_DAYS
            and (as_of - df.index[-1]).days <= NEW_LISTING_FRESH)

# universe.csv carries GICS-11 for US/Japan/Korea/HK/Taiwan but TradingView's
# finer taxonomy for India — collapse India's names onto the same 11 buckets so
# the sector leaderboard compares like-for-like across markets.
SECTOR_CANON = {
    "Finance": "Financials",
    "Producer Manufacturing": "Industrials",
    "Commercial Services": "Industrials",
    "Industrial Services": "Industrials",
    "Transportation": "Industrials",
    "Distribution Services": "Industrials",
    "Process Industries": "Materials",
    "Non-Energy Minerals": "Materials",
    "Health Technology": "Health Care",
    "Health Services": "Health Care",
    "Technology Services": "Information Technology",
    "Electronic Technology": "Information Technology",
    "Consumer Non-Durables": "Consumer Staples",
    "Consumer Durables": "Consumer Discretionary",
    "Consumer Services": "Consumer Discretionary",
    "Retail Trade": "Consumer Discretionary",
    "Energy Minerals": "Energy",
    "Communications": "Communication Services",
    "Miscellaneous": "Other",
}
REGION_CANON = {"US": "United States"}   # align with macro tab / REGION_LABELS
# Australia is slotted after Singapore rather than appended (2026-09-07) so the
# Asia-Pacific block stays contiguous and Europe stays one unbroken run of
# twelve — the table draws its region bands straight off this order, and a
# twenty-first market dropped on the end would put Sydney below Helsinki.
REGION_ORDER = ["India", "United States", "Japan", "Korea", "Hong Kong", "Taiwan",
                "Canada", "Singapore", "Australia", "China", "UK", "Germany", "France",
                "Switzerland", "Netherlands", "Italy", "Spain", "Sweden",
                "Denmark", "Norway", "Poland", "Finland"]
# Markets with a deep enough constituent list to rank sectors within. Canada was
# excluded until 2026-08-02 for the stated reason — it carried two watchlist
# stragglers, and you cannot rank sectors off two companies. fetch_intl_universe
# now brings in the whole TSX/TSXV tape (466 names), so the exclusion is obsolete.
# EUROPE JOINED 2026-08-30: the same scanner pass now covers the UK (376 names),
# Germany (206), France (215) and Switzerland (158), chosen on measured dollar
# turnover rather than index fame — London clears $9.0bn/day, which puts it in
# the India/Canada tier, and the other three run 2-3x Singapore. The rest of
# Europe is deliberately out: Italy, Spain, Sweden and the Nordics all sit at or
# below Singapore's usefulness threshold, and Turkey is excluded despite $4.6bn/day
# because its 31.9% sovereign yield breaks the risk-free sanity band in markets.py.
TRADEABLE_REGIONS = set(REGION_ORDER)

# India carries TradingView's coarse GICS-ish `sector` but a granular `industry`;
# GICS-11 buckets merge things the NSE sector indices keep apart (metals vs cement
# vs chemicals all became "Materials", so the Metal complex vanished). Map India
# by INDUSTRY onto buckets that mirror the NSE sector indices the desk watches.
INDIA_BY_INDUSTRY = {
    # Financials (banks, NBFCs, insurers, brokers, AMCs — incl. GROWW's parent)
    "Finance/Rental/Leasing": "Financials", "Major Banks": "Financials",
    "Regional Banks": "Financials", "Life/Health Insurance": "Financials",
    "Investment Managers": "Financials", "Investment Banks/Brokers": "Financials",
    "Multi-Line Insurance": "Financials", "Financial Conglomerates": "Financials",
    "Specialty Insurance": "Financials", "Investment Trusts/Mutual Funds": "Financials",
    # IT
    "Packaged Software": "IT", "Information Technology Services": "IT",
    "Internet Software/Services": "IT", "Data Processing Services": "IT",
    "Computer Peripherals": "IT", "Semiconductors": "IT",
    # Pharma & Healthcare
    "Pharmaceuticals: Major": "Pharma & Healthcare",
    "Pharmaceuticals: Other": "Pharma & Healthcare",
    "Hospital/Nursing Management": "Pharma & Healthcare",
    "Medical Specialties": "Pharma & Healthcare",
    "Medical/Nursing Services": "Pharma & Healthcare",
    "Biotechnology": "Pharma & Healthcare",
    # Auto & ancillaries
    "Auto Parts: OEM": "Auto & Ancillaries", "Motor Vehicles": "Auto & Ancillaries",
    "Automotive Aftermarket": "Auto & Ancillaries",
    # Metal & Mining (Coal India sits in Nifty Metal too)
    "Steel": "Metal & Mining", "Other Metals/Minerals": "Metal & Mining",
    "Aluminum": "Metal & Mining", "Coal": "Metal & Mining",
    # Oil & Gas
    "Oil Refining/Marketing": "Oil & Gas", "Integrated Oil": "Oil & Gas",
    "Gas Distributors": "Oil & Gas",
    # Power & Utilities
    "Electric Utilities": "Power & Utilities",
    "Alternative Power Generation": "Power & Utilities",
    # FMCG
    "Household/Personal Care": "FMCG", "Beverages: Alcoholic": "FMCG",
    "Beverages: Non-Alcoholic": "FMCG", "Food: Specialty/Candy": "FMCG",
    "Food: Major Diversified": "FMCG", "Tobacco": "FMCG",
    "Consumer Sundries": "FMCG", "Agricultural Commodities/Milling": "FMCG",
    # Chemicals
    "Chemicals: Agricultural": "Chemicals", "Chemicals: Specialty": "Chemicals",
    "Chemicals: Major Diversified": "Chemicals", "Industrial Specialties": "Chemicals",
    "Textiles": "Chemicals",
    # Capital Goods (electricals, machinery, defense, electronics manufacturing)
    "Electrical Products": "Capital Goods", "Industrial Machinery": "Capital Goods",
    "Trucks/Construction/Farm Machinery": "Capital Goods",
    "Metal Fabrication": "Capital Goods", "Miscellaneous Manufacturing": "Capital Goods",
    "Aerospace & Defense": "Capital Goods", "Industrial Conglomerates": "Capital Goods",
    "Building Products": "Capital Goods", "Office Equipment/Supplies": "Capital Goods",
    "Electronic Production Equipment": "Capital Goods",
    "Electronic Equipment/Instruments": "Capital Goods",
    "Electronic Components": "Capital Goods",
    # Construction & Infra
    "Engineering & Construction": "Construction & Infra",
    "Construction Materials": "Construction & Infra",
    # Realty
    "Real Estate Development": "Realty", "Homebuilding": "Realty",
    # Telecom
    "Major Telecommunications": "Telecom", "Wireless Telecommunications": "Telecom",
    "Telecommunications Equipment": "Telecom", "Specialty Telecommunications": "Telecom",
    # Media
    "Movies/Entertainment": "Media", "Broadcasting": "Media",
    "Publishing: Newspapers": "Media", "Cable/Satellite TV": "Media",
    # Consumer & Retail (durables, apparel, hotels, restaurants, distribution)
    "Apparel/Footwear Retail": "Consumer & Retail",
    "Hotels/Resorts/Cruise lines": "Consumer & Retail", "Restaurants": "Consumer & Retail",
    "Specialty Stores": "Consumer & Retail", "Internet Retail": "Consumer & Retail",
    "Apparel/Footwear": "Consumer & Retail", "Other Consumer Services": "Consumer & Retail",
    "Electronics/Appliances": "Consumer & Retail", "Home Furnishings": "Consumer & Retail",
    "Other Consumer Specialties": "Consumer & Retail",
    "Wholesale Distributors": "Consumer & Retail",
    "Electronics Distributors": "Consumer & Retail",
    # Transport & Logistics
    "Air Freight/Couriers": "Transport & Logistics",
    "Other Transportation": "Transport & Logistics", "Marine Shipping": "Transport & Logistics",
    "Railroads": "Transport & Logistics", "Airlines": "Transport & Logistics",
    # Commercial Services
    "Miscellaneous Commercial Services": "Commercial Services",
}


def _dup_lines():
    """(dups, split): lines that are a SECOND listing of a company already on
    this tape, and the A+H class lines with their weights.

    Written by fetch_fundamentals.mark_duplicates() (logoid + a 1% cap window,
    survivor = the line in the company's own domicile) and consumed by the
    browser's dropDupes(). Every aggregate below is a capitalisation or a
    headcount, and counting Alphabet twice — or booking TSMC once in Taipei and
    again as the New York ADR — states something false in exactly those two
    places. The per-row output is deliberately NOT filtered: an ADR is a real,
    tradeable security and belongs in a screen, a watchlist and a return median.

    Measured before this was applied: the United States region read $106.17T
    against a true $89.92T (+18.1%) over 3,604 names against 3,448, and Spain's
    cap-weighted 1M carried the wrong SIGN (-0.23% against +0.25%). Nothing in
    app.js reads these aggregates — it recomputes its own, de-duplicated — but
    build_home.py does, so the whole Home world board and rotation heat matrix
    were drawn from the inflated copy.

    A+H lines (2026-09-17) are not duplicates: both count, each at its class
    weight — see share_classes.py. Missing file -> ({}, {}) with a WARN.
    """
    return share_classes.load_lines()


def _cap_weighted(g, mkt_cap_total=None):
    """Cap-weighted returns and breadth for one sector.

    THE WEIGHT IS THE CAP AT THE START OF THE PERIOD, not today's. Today's cap
    already contains the return being weighted, so weighting by it overstates
    whatever went up — the classic look-ahead in a naive "cap-weighted return".
    cap_begin = cap_now / (1 + r) inverts that exactly, and the result is the
    return an index of these names actually delivered over the window.
    """
    out = {}
    cap = g["mcap"]
    if cap.notna().any():
        out["cap"] = float(cap.sum())
    if "mcap_ff" in g.columns and g["mcap_ff"].notna().any():
        out["cap_ff"] = float(g["mcap_ff"].sum())
    for tf in ("1w", "1m", "3m", "6m", "1y", "ytd"):
        col = "ytd" if tf == "ytd" else f"r_{tf}"
        if col not in g.columns:
            continue
        m = g[col].notna() & cap.notna() & (cap > 0)
        if not m.any():
            continue
        r = g.loc[m, col] / 100.0
        begin = cap[m] / (1 + r).where((1 + r) > 0.02)
        tot = float(begin.sum())
        if not np.isfinite(tot) or tot <= 0:
            continue
        out[f"wt_{tf}"] = common.rnd(float((g.loc[m, col] * begin).sum()) / tot)
    for key, series in (("wt_breadth50", g.get("above50")),
                        ("wt_breadth200", g.get("above200"))):
        if series is None:
            continue
        m = series.notna() & cap.notna() & (cap > 0)
        if not m.any():
            continue
        base = float(cap[m].sum())
        if base <= 0:
            continue
        hit = float(cap[m & (series == True)].sum())    # noqa: E712
        out[key] = common.rnd(100 * hit / base, 0)
    return out


def _fund_fx_map():
    """market key -> local units per USD, from the fundamentals snapshot's fx
    block. The one rate every cap on the platform was converted at; see the
    fx_by_region note in main(). Empty when the file or block is absent."""
    path = config.WEB_DATA_DIR / "fundamentals.json"
    try:
        fx = json.loads(path.read_text()).get("fx") or {}
    except Exception:                                         # noqa: BLE001
        return {}
    out = {}
    for mkey, rec in fx.items():
        try:
            v = float((rec or {}).get("per_usd"))
        except (TypeError, ValueError):
            continue
        if v > 0:
            out[mkey] = v
    return out


def _mcap_map():
    """symbol -> market cap in USD, from the fundamentals snapshot.

    ONE source of truth for size across the whole platform. fetch_fundamentals
    divides each market's local cap by the live FX rate before it writes, so
    Tokyo and New York are already comparable here; re-deriving it from the raw
    scan would reintroduce the yen.
    """
    path = config.WEB_DATA_DIR / "fundamentals.json"
    if not path.exists():
        print("  NOTE: no fundamentals.json — market cap column will be blank")
        return {}
    try:
        rows = json.loads(path.read_text()).get("rows") or {}
    except Exception as e:                                    # noqa: BLE001
        print(f"  NOTE: fundamentals.json unreadable ({type(e).__name__}) — "
              "market cap column will be blank")
        return {}
    # Free float rides along with the cap it belongs to. Without it the
    # momentum face would have to pull the whole 12MB fundamentals payload just
    # to weight a column, or silently fall back to full-cap weights — which is
    # the exact number this change exists to stop showing.
    return {k: (v["mcap"], v.get("mcap_ff"), v.get("float_pct"))
            for k, v in rows.items() if v.get("mcap")}


def sector_of(region, sec_raw, industry):
    """India → NSE-style bucket by industry; other markets → GICS-11 (via canon)."""
    if region == "India":
        b = INDIA_BY_INDUSTRY.get(str(industry).strip())
        if b:
            return b
    return SECTOR_CANON.get(sec_raw, sec_raw)


# cap-weighted sector INDEX per (region, sector) — the counterpart to the
# equal-weight constituent median, so the desk can see when a few megacaps are
# carrying the tape. India = NSE sector indices (macro_series.parquet); US =
# SPDR sector ETFs (benchmarks.parquet). Other markets have no clean sector
# index in-store, so those cells stay blank.
SECTOR_INDEX = {
    ("India", "IT"): "NSE:CNXIT",
    ("India", "Auto & Ancillaries"): "NSE:CNXAUTO",
    ("India", "Pharma & Healthcare"): "NSE:CNXPHARMA",
    ("India", "FMCG"): "NSE:CNXFMCG",
    ("India", "Metal & Mining"): "NSE:CNXMETAL",
    ("India", "Oil & Gas"): "NSE:CNXENERGY",
    ("India", "Realty"): "NSE:CNXREALTY",
    ("India", "Media"): "NSE:CNXMEDIA",
    ("India", "Construction & Infra"): "NSE:CNXINFRA",
    ("India", "Financials"): "NSE:CNXFINANCE",
}
SECTOR_INDEX.update({("United States", gics): etf
                     for gics, etf in config.SECTOR_ETF.items()})
MARKET_INDEX = {"India": "NSE:NIFTY", "United States": "^GSPC"}


def load_index_closes():
    """ticker -> close Series (date-indexed) for every sector/market index."""
    out = {}
    try:
        m = pd.read_parquet(config.DATA_DIR / "macro_series.parquet")
        m["date"] = pd.to_datetime(m["date"])
        for sym, g in m.groupby("symbol"):
            out[sym] = g.set_index("date").sort_index()["close"]
    except Exception as e:
        print(f"WARN: macro_series load failed ({e}) — India index cols blank")
    try:
        b = pd.read_parquet(config.BENCHMARKS_PARQUET)
        b["date"] = pd.to_datetime(b["date"])
        for sym, g in b.groupby("symbol"):
            out.setdefault(sym, g.set_index("date").sort_index()["close"])
    except Exception as e:
        print(f"WARN: benchmarks load failed ({e}) — US index cols blank")
    return out


def index_rets(idx_closes, ticker):
    """{idx_ticker, idx_1w..idx_1y, idx_ytd} for one index ticker, or {} if absent."""
    s = idx_closes.get(ticker)
    if s is None or len(s) < WIN["1m"] + 1:
        return {}
    c = s.values
    df = pd.DataFrame({"close": s.values}, index=s.index)
    out = {"idx_ticker": ticker, "idx_ytd": common.rnd(ytd_ret(df))}
    for lbl, n in WIN.items():
        out[f"idx_{lbl}"] = common.rnd(ret_over(c, n))
    return out

# Leader / laggard of a sector = its best / worst 1-MONTH return among names that
# clear the dashboard's default liquidity gate (app.js DEFAULT_VAL; build_home.LIQ).
# Until 2026-09-17 both were the top / bottom mom_score — a 30/40/30 blend of
# 1M/3M/6M — printed beside the 1-month return, so the number next to the name was
# not the number it was ranked on, and nothing stopped an untradeable name winning:
# Hong Kong Financials' "leader" was Imagi International at -26.8% 1M (its 6M was
# +402%) trading $0.26M a day (sector median +0.4%). Over the 232 sector buckets of
# the 2026-09-16 tape, 62 momentum leaders printed a NEGATIVE 1M and the median one
# traded $3.5M/day. The board re-picks live at the toolbar's gate (secAggRow); this
# copy is the default-gate record. Ties go to the larger cap.
LEADER_LIQ = 50_000_000.0


def leader_laggard(g):
    """(leader, laggard) rows of one sector bucket under LEADER_LIQ, or ({}, {})
    when no name with a 1-month return clears the gate."""
    e = g[(g["avg_val20"] >= LEADER_LIQ) & g["r_1m"].notna()]
    if e.empty:
        return {}, {}
    lead = e.sort_values(["r_1m", "mcap"], ascending=[False, False]).iloc[0]
    lag = e.sort_values(["r_1m", "mcap"], ascending=[True, False]).iloc[0]
    return lead, lag


MOM_BUCKETS = [(80, "leader"), (60, "strong"), (40, "neutral"),
               (20, "weak"), (0, "laggard")]


def ret_over(close: np.ndarray, n: int):
    """% return over the last n sessions (close[-1] / close[-1-n] - 1)."""
    if len(close) <= n:
        return None
    base = close[-1 - n]
    if not np.isfinite(base) or base <= 0:
        return None
    return float(close[-1] / base - 1.0) * 100.0


def vol_ratio(df: pd.DataFrame, back: int = 0):
    """Volume of the bar `back` bars from the end / median of the five before
    it: ~1 for a finished session, 0.1-0.3 for one fetched an hour after the
    open. back=1 judges the previous bar (the 1D fallback below)."""
    v = df["volume"].to_numpy(dtype=float)
    if back:
        v = v[:-back]
    v = v[-6:]
    if len(v) < 6 or not np.isfinite(v[-1]):
        return None
    base = np.nanmedian(v[:-1])
    return float(v[-1] / base) if np.isfinite(base) and base > 0 else None


PARTIAL_VOL = 0.6     # a session's median volume ratio below this = still trading


def one_day_ret(tail, s):
    """% return of the bar dated `s` over the bar before it; None without both."""
    for i in range(len(tail) - 1, 0, -1):
        if tail[i][0] == s:
            b = tail[i - 1][1]
            return (tail[i][1] / b - 1.0) * 100.0 if b > 0 else None
    return None


def pin_1d_sessions(rdf: pd.DataFrame, partial_vol: float = PARTIAL_VOL):
    """One 1D session per market, and each name's return on it.

    `rdf` carries region, `_tail` [(date, close)] for the last 3 bars, `_vr`
    (the last bar's volume ratio) and `_vr2` (the bar before). Returns
    (sessions, r_1d): sessions[region] = {date, partial, vol_pct[, live]} and
    r_1d a list aligned to rdf.index, None where a name has no 1D.
    A market whose most common last-bar date is a part-day (median volume
    ratio < partial_vol over >= 5 names) FALLS BACK to those names' previous
    bar when that one traded a full day, and `live` names the part-day; only
    a market with no complete previous bar stays partial (no 1D)."""
    sessions, r1d = {}, {}
    for reg, g in rdf.groupby("region"):
        last = g["_tail"].map(lambda t: t[-1][0] if len(t) else None).dropna()
        if last.empty:
            sessions[reg] = {"date": None, "partial": True, "vol_pct": None}
            continue
        s = last.mode().iloc[0]
        on_s = g.loc[last[last == s].index]
        vr = pd.to_numeric(on_s["_vr"], errors="coerce").dropna()
        med = float(vr.median()) if len(vr) >= 5 else None
        sess = {"date": s.strftime("%Y-%m-%d"),
                "partial": bool(med is not None and med < partial_vol),
                "vol_pct": None if med is None else int(round(100 * med))}
        if sess["partial"]:
            prev = on_s["_tail"].map(lambda t: t[-2][0] if len(t) >= 2 else None).dropna()
            if not prev.empty:
                s2 = prev.mode().iloc[0]
                vr2 = pd.to_numeric(on_s["_vr2"], errors="coerce").dropna()
                med2 = float(vr2.median()) if len(vr2) >= 5 else None
                if med2 is None or med2 >= partial_vol:
                    sess = {"date": s2.strftime("%Y-%m-%d"), "partial": False,
                            "vol_pct": None if med2 is None else int(round(100 * med2)),
                            "live": s.strftime("%Y-%m-%d")}
                    s = s2
        sessions[reg] = sess
        for idx, t in g["_tail"].items():
            r1d[idx] = None if sess["partial"] else one_day_ret(t, s)
    return sessions, [r1d.get(i) for i in rdf.index]


def ytd_ret(df: pd.DataFrame):
    """% return since the last close of the previous calendar year."""
    close = df["close"]
    yr = df.index[-1].year
    prev = close[close.index.year < yr]
    if prev.empty:
        return None
    base = float(prev.iloc[-1])
    if base <= 0:
        return None
    return float(close.iloc[-1] / base - 1.0) * 100.0


def pctile_within(values: pd.Series) -> pd.Series:
    """0-100 percentile rank of each value within the group (NaN-safe)."""
    return values.rank(pct=True) * 100.0


def bucket(score):
    """Momentum tier for a 0-100 score, cut on the score as the DASHBOARD SHOWS
    it (rounded to the integer), not on the raw float. Cutting the raw value put
    ~2% of the tape one side of a threshold and its printed score on the other —
    a 39.8 bucketed "weak" but rendered "40", which reads as a bug against the
    documented "weak >=20, neutral >=40". The tier moves by at most half a
    percentile point, well inside the noise of a percentile of a return blend."""
    if score is None or not np.isfinite(score):
        return None
    score = round(float(score))
    for thr, name in MOM_BUCKETS:
        if score >= thr:
            return name
    return "laggard"


def scan():
    t0 = time.time()
    panel = common.load_panel()
    uni = common.load_universe()
    meta = common.load_meta()
    as_of = meta["as_of"]

    # loaded up front now (was built after the loop, for the sector aggregates
    # only) because the per-name market beta needs the region index too
    idx_closes = load_index_closes()
    mrets = market_returns()

    rows = []
    as_of_ts = pd.Timestamp(as_of)
    n_new = []
    for sym, df in panel.items():
        if sym not in uni.index or df.empty:
            continue
        young = len(df) < MIN_BARS     # admitted only as a new listing
        if young and not is_new_listing(df, as_of_ts):
            continue
        u = uni.loc[sym]
        sec_raw = u["sector"] if isinstance(u["sector"], str) and u["sector"] else None
        if sec_raw is None or sec_raw == "ETF":     # ETFs aren't companies
            continue
        region = REGION_CANON.get(u.get("region"), u.get("region") or "Other")
        if region not in TRADEABLE_REGIONS:
            continue
        sector = sector_of(region, sec_raw, u.get("industry"))

        close = df["close"].values
        c = float(close[-1])
        atr_pct = (float(common.atr(df).iloc[-1] / c * 100.0)
                   if c > 0 and not young else None)

        # trend context
        sma50 = df["close"].rolling(50).mean().iloc[-1]
        sma200 = df["close"].rolling(200).mean().iloc[-1] if len(df) >= 200 else np.nan
        vs50 = (c / sma50 - 1) * 100 if np.isfinite(sma50) and sma50 > 0 else None
        above50 = bool(c > sma50) if np.isfinite(sma50) else None
        above200 = bool(c > sma200) if np.isfinite(sma200) else None

        # 52-week range position + distance from the high
        win52 = df.tail(WIN["1y"])
        hi52, lo52 = float(win52["high"].max()), float(win52["low"].min())
        rng52 = (c - lo52) / (hi52 - lo52) * 100 if hi52 > lo52 else None
        from_high = (c / hi52 - 1) * 100 if hi52 > 0 else None
        if young:
            hi52 = lo52 = rng52 = from_high = None
            n_new.append(sym)

        avv, avval = common.avg_vol_val(df, sym=sym)

        r = {
            "symbol": sym,
            "name": u["name"] if isinstance(u["name"], str) else sym,
            "sector": sector, "sector_raw": sec_raw, "region": region,
            "close": common.rnd(c),
            "r_1w": common.rnd(ret_over(close, WIN["1w"])),
            "r_2w": common.rnd(ret_over(close, WIN["2w"])),
            "r_3w": common.rnd(ret_over(close, WIN["3w"])),
            "r_1m": common.rnd(ret_over(close, WIN["1m"])),
            # 2M (42 sessions) added 2026-09-24 for the Home rotation heat map; no
            # Markets column reads it yet.
            "r_2m": common.rnd(ret_over(close, WIN["2m"])),
            "r_3m": common.rnd(ret_over(close, WIN["3m"])),
            "r_6m": common.rnd(ret_over(close, WIN["6m"])),
            "r_1y": common.rnd(ret_over(close, WIN["1y"])),
            "ytd": common.rnd(ytd_ret(df)),
            "atr_pct": common.rnd(atr_pct),
            "vs50d": common.rnd(vs50),
            "above50": above50, "above200": above200,
            "rng52w_pos": common.rnd(rng52, 0),
            "from_52w_high": common.rnd(from_high),
            # the range's two ends in the close's currency (intraday high/low over the
            # last 252 sessions — the same definition as ibd.json hi_52w); the company
            # page prints them on its 52-week bar (2026-10-28)
            "hi_52w": common.rnd(hi52), "lo_52w": common.rnd(lo52),
            "avg_vol20": common.rnd(avv, 0), "avg_val20": common.rnd(avval, 0),
            "days_to_earnings": common.days_to_earnings(uni, sym, as_of),
            "earn_est": common.earnings_estimated(uni, sym),
            # scratch for r_1d below, dropped before the write
            "_tail": list(zip(df.index[-3:], close[-3:].astype(float))),
            "_vr": vol_ratio(df),
            "_vr2": vol_ratio(df, back=1),
            # unrounded ADV20 for si_dtc (si_join.py) -- popped before the write
            "_avv": avv,
        }
        r.update(beta_fields(df["close"], mrets.get(region)))
        rows.append(r)

    rdf = pd.DataFrame(rows)
    print(f"companies: {len(rdf)} across {rdf['region'].nunique()} regions "
          f"({time.time()-t0:.0f}s)")
    if n_new:
        print(f"  new listings under {MIN_BARS} sessions admitted: {len(n_new)} "
              f"({', '.join(sorted(n_new)[:12])}{' ...' if len(n_new) > 12 else ''})")

    # ---- 1D: each market's last COMPLETE session (added 2026-09-30) ---------
    # One day is the only window where WHICH day matters more than the
    # arithmetic, so r_1d is pinned to one session per market, not to each
    # name's own last bar -- pin_1d_sessions() holds the rule:
    #  * the session is the market's most common last-bar date; a name with no
    #    bar on it gets no 1D (a frozen series is not a 0% day);
    #  * a session still trading when prices were fetched is not a day. The
    #    close run's fetch can land after the Tokyo/Seoul/Sydney opens: on
    #    2026-09-30 it wrote Japan and Korea bars at 14-15% of normal volume and
    #    Australia's at 10%. session_clock.py now holds such bars out of the
    #    store; should one get through, the market's 1D FALLS BACK to the
    #    previous session (2026-10-01) -- the heat map's "last complete
    #    session" read literally -- and sessions[..].live names the day still
    #    trading. Only a market with no complete previous bar gets NO 1D
    #    (partial=True); a part-day is never printed beside full days;
    #  * a name whose last bar is that part-day, in a market whose session is
    #    otherwise complete (Taiwan that morning: 184 of 767 names), takes its
    #    return from the bar dated on the session instead.
    sessions, r1d = pin_1d_sessions(rdf)
    rdf["r_1d"] = [None if v is None else common.rnd(v) for v in r1d]
    rdf = rdf.drop(columns=["_tail", "_vr", "_vr2"])
    print("  1D sessions: " + ", ".join(
        f"{k} {(v['date'] or '-')[5:]}"
        + (f" PARTIAL({v['vol_pct']}% vol)" if v["partial"] else "")
        + (f" (held: {v['live'][5:]} still trading)" if v.get("live") else "")
        for k, v in sorted(sessions.items())))

    # ---- market cap, in ONE currency ---------------------------------------
    # Sourced from fundamentals.json rather than re-scanned: that file already
    # converts every market's cap at the live FX rate, and having two places
    # compute the same number is how two places come to disagree. Absent file =
    # absent column; the tab renders a dash rather than the run failing.
    _cap = _mcap_map()
    rdf["mcap"] = rdf["symbol"].map(
        lambda s: (_cap.get(s) or (None,))[0]).astype("float64")
    rdf["mcap_ff"] = rdf["symbol"].map(
        lambda s: (_cap.get(s) or (None, None))[1]).astype("float64")
    rdf["float_pct"] = rdf["symbol"].map(
        lambda s: (_cap.get(s) or (None, None, None))[2]).astype("float64")
    # One fallback, stated once: a name the vendor serves no float factor for
    # is weighted at full cap rather than dropped from the denominator.
    rdf["mcap_ff"] = rdf["mcap_ff"].fillna(rdf["mcap"])
    have = rdf["mcap"].notna().sum()
    print(f"  market cap joined for {have}/{len(rdf)} "
          f"({100*have/max(1,len(rdf)):.0f}%)")

    # ---- relative strength: rank each name WITHIN its own region -------------
    for tf in ("1m", "3m", "6m"):
        rdf[f"rs_{tf}"] = rdf.groupby("region")[f"r_{tf}"].transform(pctile_within)
    # momentum score = region-percentile of a blended trend (favor 1-3m for swing)
    blend = 0.30 * rdf["r_1m"] + 0.40 * rdf["r_3m"] + 0.30 * rdf["r_6m"]
    rdf["mom_score"] = blend.groupby(rdf["region"]).transform(pctile_within)
    # acceleration: RS over the last 2 weeks minus RS over the month (+ = relative
    # strength picking up NOW). Was RS 1m − RS 6m until 2026-09-28. Re-tested that
    # day for a 1–2 week swing hold: 22 short/long window pairs (1W/2W/1M against
    # 1M/2M/3M/6M, overlapping and back-to-back), 2016-07 → 2026-09, US at $10M and
    # $50M/day plus 17 other markets, entry next open, discovery ≤2022 / holdout
    # 2023+. NONE forecasts the next 1–2 weeks (all rank ICs within ±0.015, none
    # survives the holdout), and 1m − 6m was negative in all 12 cells (≈ −0.01 IC,
    # top-minus-bottom quintile −0.05 to −0.18% per hold): it is mostly RS 1m in
    # disguise, and 1-month winners mildly reverse. 2W − 1M averages ≈ 0 — the
    # least misleading variant — and matches the holding window. It reshuffles
    # faster (week-to-week rank corr 0.31 vs 0.79); that is the price of a 2-week
    # lens. Study: docs/studies/accel_windows/README.md.
    rs_2w = rdf.groupby("region")["r_2w"].transform(pctile_within)
    rdf["accel"] = rs_2w - rdf["rs_1m"]
    rdf["mom_bucket"] = rdf["mom_score"].map(bucket)

    # ---- relative strength vs the company's own SECTOR (median) --------------
    sec_key = ["region", "sector"]
    for tf in ("1m", "3m"):
        med = rdf.groupby(sec_key)[f"r_{tf}"].transform("median")
        rdf[f"rs_sec_{tf}"] = rdf[f"r_{tf}"] - med
    # vs the whole market (region median)
    for tf in ("1m", "3m"):
        med = rdf.groupby("region")[f"r_{tf}"].transform("median")
        rdf[f"rs_reg_{tf}"] = rdf[f"r_{tf}"] - med

    # round the derived percentile / RS columns
    for col in ("rs_1m", "rs_3m", "rs_6m", "mom_score", "accel",
                "rs_sec_1m", "rs_sec_3m", "rs_reg_1m", "rs_reg_3m"):
        rdf[col] = rdf[col].map(lambda x: common.rnd(x, 1))

    # ---- ordering: region -> sector -> momentum (drives the section bands) ---
    # sector sections are ordered strongest-first by their 1M median return, so
    # the grouped table reads top-down like the leaderboard above it.
    rdf["_reg_ord"] = rdf["region"].map(
        lambda r: REGION_ORDER.index(r) if r in REGION_ORDER else 99)
    sec_med1m = rdf.groupby(sec_key)["r_1m"].median()
    sec_rank = sec_med1m.groupby(level=0).rank(ascending=False, method="first").to_dict()
    rdf["_sec_ord"] = [sec_rank.get((r, s), 99)
                       for r, s in zip(rdf["region"], rdf["sector"])]
    rdf = rdf.sort_values(["_reg_ord", "_sec_ord", "mom_score"],
                          ascending=[True, True, False]).reset_index(drop=True)

    # ---- sector aggregates (customTop leaderboard) --------------------------
    # adf = the AGGREGATION frame: rdf with second listings dropped and A+H
    # lines scaled to their class cap (share_classes.weighted_view). Every
    # capitalisation, headcount, median, breadth share and cap-weighted return
    # below is computed on it; `rdf` itself is emitted row-for-row untouched.
    dups, split = _dup_lines()
    adf = share_classes.weighted_view(rdf, dups, split, cap_cols=("mcap", "mcap_ff"))
    n_split = int(rdf["symbol"].isin(set(split)).sum()) if split else 0
    print(f"  aggregates de-duplicated: {len(rdf) - len(adf)} second listings "
          f"excluded from region and sector totals ({len(adf)} of {len(rdf)} rows); "
          f"{n_split} A+H lines at class cap")
    # 2026-11-11 (line_status.py): universe.csv never drops a row, so lines that STOPPED trading (delisted,
    # merged, moved to a new code, suspended — 157 on the day) sat in 72 of 257 sector groups: the headcount
    # overstated and the 1M median off by up to 5.9 pts in small groups (Norway Utilities). They leave every
    # aggregate. Lines TradingView still trades but whose STORED history froze (the 25% guard refusing a
    # split: 147 on the day, 278A.T leading Japan IT on an August return) keep their cap in the totals (and their
    # last trend flags in breadth) but not their returns, until bar_repair.py --apply restores the history. Rows are emitted untouched.
    try:
        lsr = line_status.build()
    except Exception as e:                                  # noqa: BLE001 — aggregates as before
        print(f"  line_status failed ({e!r}): stopped lines stay in the aggregates")
        lsr = {}
    stopped = {s for s, v in lsr.items() if v["st"] in line_status.NOT_TRADING}
    frozen = {s for s, v in lsr.items() if v["st"] == "feed"}
    n0 = len(adf)
    adf = adf[~adf["symbol"].isin(stopped)].copy()
    fz = adf["symbol"].isin(frozen)
    for col in ("r_1w", "r_2w", "r_1m", "r_3m", "r_6m", "r_1y", "ytd"):
        if col in adf.columns:
            adf.loc[fz, col] = np.nan
    print(f"  aggregates: {n0 - len(adf)} stopped lines excluded, {int(fz.sum())} frozen-history lines "
          f"count by cap only (line_status)")
    sectors = []
    mkt_cap = adf.groupby("region")["mcap"].sum().to_dict()
    mkt_cap_ff = adf.groupby("region")["mcap_ff"].sum().to_dict()
    for (region, sector), g in adf.groupby(sec_key):
        g_valid = g.dropna(subset=["r_1m"])
        n = len(g)
        if n == 0:
            continue
        lead, lag = leader_laggard(g)
        sd = {
            "region": region, "sector": sector, "n": int(n),
            "med_1w": common.rnd(g["r_1w"].median()),
            "med_1m": common.rnd(g["r_1m"].median()),
            "med_3m": common.rnd(g["r_3m"].median()),
            "med_6m": common.rnd(g["r_6m"].median()),
            "med_ytd": common.rnd(g["ytd"].median()),
            "med_1y": common.rnd(g["r_1y"].median()),
            "breadth50": common.rnd((g["above50"] == True).mean() * 100, 0),
            "breadth200": common.rnd((g["above200"] == True).mean() * 100, 0),
            "adv": int((g_valid["r_1m"] > 0).sum()),
            "dec": int((g_valid["r_1m"] < 0).sum()),
            "leader_sym": lead.get("symbol"), "leader_name": lead.get("name"),
            "leader_1m": common.rnd(lead.get("r_1m")),
            "laggard_sym": lag.get("symbol"), "laggard_name": lag.get("name"),
            "laggard_1m": common.rnd(lag.get("r_1m")),
        }
        sd.update(index_rets(idx_closes, SECTOR_INDEX.get((region, sector))))
        sd.update(_cap_weighted(g))
        sectors.append(sd)
    # Share of its own market's covered cap. The denominator is the market,
    # never the world: "IT is 32% of the tape" is a statement about ONE tape.
    # FLOAT-ADJUSTED, matching the company Wt % column: weight answers how much
    # of the market can be owned, and full cap answers a different question.
    for s_ in sectors:
        tot = mkt_cap.get(s_["region"])
        tot_ff = mkt_cap_ff.get(s_["region"]) or tot
        cap_ff = s_.get("cap_ff") or s_.get("cap")
        if tot_ff and cap_ff:
            s_["cap_share"] = common.rnd(100 * cap_ff / tot_ff, 2)
        if tot and s_.get("cap"):
            s_["cap_share_full"] = common.rnd(100 * s_["cap"] / tot, 2)
        for k in ("cap", "cap_ff"):
            if s_.get(k) is not None:
                s_[k] = int(s_[k])

    # RS of the sector vs its region (1m median gap). 1-month since 2026-09-17, the
    # window of the company rows' rs_sec_1m / rs_reg_1m. The web board recomputes it
    # live on the selection (liveSecsRs), so this copy is the file's own record.
    def _reg_med(reg):
        vals = [s["med_1m"] for s in sectors
                if s["region"] == reg and s["med_1m"] is not None]
        return float(np.median(vals)) if vals else None
    reg_med1 = {reg: _reg_med(reg) for reg in {s["region"] for s in sectors}}
    for s in sectors:
        rm = reg_med1.get(s["region"])
        s["rs_region_1m"] = common.rnd(s["med_1m"] - rm) if (
            s["med_1m"] is not None and rm is not None and np.isfinite(rm)) else None
    sectors.sort(key=lambda s: (REGION_ORDER.index(s["region"]) if s["region"] in REGION_ORDER else 99,
                                -(s["med_1m"] if s["med_1m"] is not None else -999)))

    # ---- per-region market baseline ----------------------------------------
    regions = {}
    for reg, g in adf.groupby("region"):
        gv = g.dropna(subset=["r_1m"])
        regions[reg] = {tf: common.rnd(g[f"r_{tf}"].median())
                        for tf in ("1w", "1m", "3m", "6m", "1y")}
        regions[reg]["ytd"] = common.rnd(g["ytd"].median())
        regions[reg]["n"] = int(len(g))
        regions[reg]["breadth50"] = common.rnd((g["above50"] == True).mean() * 100, 0)
        regions[reg]["adv"] = int((gv["r_1m"] > 0).sum())
        regions[reg]["dec"] = int((gv["r_1m"] < 0).sum())
        regions[reg].update(index_rets(idx_closes, MARKET_INDEX.get(reg)))
        regions[reg].update(_cap_weighted(g))

    out = rdf.drop(columns=["_reg_ord", "_sec_ord"]).to_dict("records")
    # 2026-11-12: tag the stopped lines (line_status NOT_TRADING) that the aggregates above exclude, so every
    # consumer that RE-SUMS these rows drops the same ones: app.js dropDupes (every board total is recomputed in
    # the browser) and qa_checks C14/C16. Untagged, the boards kept counting the dead lines and C14-D read RED
    # (regions[].n below a recount of the rows). Only the tagged rows carry the key; the rows stay in the table.
    for row in out:
        if row["symbol"] in stopped:
            row["ls"] = lsr[row["symbol"]]["st"]
    # Absent, not null. Four of the seven regions have no market index here, so
    # every one of their rows would otherwise carry five nulls for nothing —
    # and this has to happen AFTER to_dict, because building the DataFrame
    # re-materialises every key on every row as NaN regardless of what the row
    # dict held. isNil() reads a missing key exactly as it reads a null.
    # earn_est rides along for the same reason: it is true on a few hundred of
    # 16k rows (fetch_today_tv's earnings guard), so the flag is present or absent.
    for rec in out:
        for k in BETA_OUT + ["earn_est"]:
            v = rec.get(k)
            if v is None or (isinstance(v, float) and not np.isfinite(v)):
                rec.pop(k, None)
    # ---- FINRA short interest on the US rows (lane C1, 2026-10-13) ----------
    # si_pct / si_dtc / si_decile / si_date; definitions and the decile rule live
    # in si_join.py (cut points on the US names clearing the tape's default
    # $50M/day gate). Written ABSENT, not null, off the US tape, like the beta
    # block above. Fail-soft: an unreadable short_interest.parquet ships the tape
    # without the four keys -- never a half-join, never a failed run.
    si_deciles = None
    try:
        import si_join
        si_deciles = si_join.attach(out)
        print("  short interest: " + si_join.describe(si_deciles))
    except Exception as e:                                    # noqa: BLE001
        print(f"  WARN short-interest columns skipped: {e}")
    for rec in out:
        rec.pop("_avv", None)
    method = (
        "Every liquid company scored top-down for sector rotation. Returns are "
        "close-to-close total price change over 1D (the market's last COMPLETE "
        "session, one date per market — blank for a market still trading when "
        "prices were fetched and for a name with no bar that day), "
        "1W/2W/3W (5/10/15 sessions), "
        "1M/3M/6M/1Y (21/63/126/252 sessions) and YTD (since last year-end). "
        "RS 1m/3m/6m = the name's return percentile WITHIN its own market (100 = "
        "strongest in the region). Mom Score = region-percentile of a 30/40/30 "
        "blend of the 1M/3M/6M returns; Accel = RS 2W − RS 1M (+ = the last two "
        "weeks stronger than the month, relative strength picking up now; − = "
        "cooling). Accel DESCRIBES, it does not forecast: no short/long window "
        "predicted the next 1–2 weeks in a 2016–2026 test. "
        "RS Sec/RS Mkt = the name's return minus its sector's / its market's "
        "median (percentage points; + = leading). Breadth, adv/dec and the "
        "sector leaderboard on top roll the same numbers up per sector; a sector's "
        "leader / laggard is its best / worst 1M return among names trading at "
        "least $50M/day (the board re-picks at the toolbar's liquidity gate). India's "
        "TradingView sectors are mapped onto GICS-11 so sectors compare across "
        "markets. Beta 1Y/3Y = OLS slope of the name's daily simple returns on "
        "its OWN region's market index (US ^GSPC, India NIFTY; other regions "
        "blank), over 252 and 756 sessions, aligned only on dates where both "
        "have a real close. R2 = the share of the name's daily movement that "
        "index explains — beta is only meaningful when it is high, and on this "
        "tape the MEDIAN R2 is about 9%, with over half the liquid names above "
        "$3bn under 10%. Trust beta when the two windows agree AND R2 > 20%; "
        "treat it as noise otherwise. Beta is an estimate, not a property: the "
        "1Y standard error is typically 0.2-0.3, so two betas 0.3 apart are "
        "usually not distinguishable. Descriptive momentum read, not a forward base rate — pair it "
        "with the Swing / Highs&Lows tabs for the entry. Survivorship-biased to "
        "current constituents; not investment advice."
    )
    # Listing currency per market, twenty small records, so the momentum face
    # can print a cap in the unit its Close is quoted in without pulling the
    # 12MB fundamentals payload. Keyed by REGION here (the rows' own key), not
    # by market key, since that is what the board joins on.
    # The RATE comes from fundamentals.json's own fx block, the same way mcap
    # does above: app.js reads `rotation.json fx[region] || fundamentals.json
    # fx[market]`, so two rates taken hours apart (fetch_fundamentals at 07:57,
    # engine_fx at 08:16 across the Tokyo open on 2026-09-15: JPY 153.5 vs
    # 154.5) made a local-currency cap depend on which tab was opened first —
    # qa_checks C14-E. Falling back to the fx store only when the block is absent.
    _fund_fx = _fund_fx_map()
    fx_by_region = {}
    for mkey, m in markets.MARKETS.items():
        try:
            reg = REGION_CANON.get(m["region"], m["region"])
            per_usd = _fund_fx.get(mkey)
            if per_usd is None:
                per_usd = common.usd_divisor(
                    "X" + next((x for x in m["suffixes"] if x), ""))
            fx_by_region[reg] = {"ccy": m["ccy"], "per_usd": round(per_usd, 4)}
        except Exception:                                     # noqa: BLE001
            continue
    common.write_json(config.WEB_DATA_DIR / "rotation.json", out, method, as_of,
                      extra={"sectors": sectors, "regions": regions,
                             "fx": fx_by_region, "sessions": sessions,
                             **({"si_deciles": si_deciles} if si_deciles else {})})
    print(f"sectors: {len(sectors)}  regions: {list(regions)}")
    print(f"total runtime {time.time()-t0:.0f}s")


if __name__ == "__main__":
    scan()
