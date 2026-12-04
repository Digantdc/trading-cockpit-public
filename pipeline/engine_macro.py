"""Macro dashboard: risk gauges, regime ratios, credit, rates, futures, index
block, commodities/crypto — plus per-country FX+index blocks for Korea, Taiwan,
Japan, Hong Kong and India (mirrors the user's TradingView regime watchlist),
and dedicated India Index / India Sector blocks (Nifty caps ladder, Bank Nifty,
India VIX, Sensex, 12 NSE sector indices) added 2026-07-21.

2026-09-25 (macro-insights gauges fix): every bar is dated on its exchange
trade date (TradingView epoch + 6h), CL / Gold / BTC show the last SETTLED
session only (so they match the Commodities and Crypto faces), VIX3M/VVIX come
from Cboe via TradingView, DJI from DJ:DJI, HYG/LQD sit on one unadjusted TV
basis, and the ^NSEI country row (a duplicate of NSE:NIFTY) is gone.
"""
import asyncio
import json
import os
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common
import ibkr_source
import market_calendar
import tv_source
import tv_ws_history
import futures_roll_free  # roll-free Δ on continuous futures (QA C21, 2026-10-17)

MACRO_PARQUET = config.DATA_DIR / "macro_series.parquet"
OUT = config.WEB_DATA_DIR / "macro.json"

# (yahoo ticker, display symbol, label, class, unit) — unit "%" = pct change, "pts" = point change
INSTRUMENTS = [
    ("ES=F",     "ES",        "S&P 500 futures",        "Futures",    "%"),
    ("NQ=F",     "NQ",        "Nasdaq 100 futures",     "Futures",    "%"),
    ("RTY=F",    "RTY",       "Russell 2000 futures",   "Futures",    "%"),
    ("ZN=F",     "ZN",        "10Y T-Note futures",     "Futures",    "%"),
    ("SPY",      "SPY",       "S&P 500 ETF",            "Index/ETF",  "%"),
    ("QQQ",      "QQQ",       "Nasdaq 100 ETF",         "Index/ETF",  "%"),
    ("SMH",      "SMH",       "Semiconductor ETF",      "Index/ETF",  "%"),
    ("IWM",      "IWM",       "Russell 2000 ETF",       "Index/ETF",  "%"),
    ("^SOX",     "SOX",       "Philly Semi index",      "Index/ETF",  "%"),
    ("^GSPC",    "SPX",       "S&P 500 index",          "Index/ETF",  "%"),
    ("^NDX",     "NDX",       "Nasdaq 100 index",       "Index/ETF",  "%"),
    ("^DJI",     "DJI",       "Dow Jones Ind. Avg",     "Index/ETF",  "%"),
    ("^IXIC",    "IXIC",      "Nasdaq Composite",       "Index/ETF",  "%"),
    ("^RUT",     "RUT",       "Russell 2000 index",     "Index/ETF",  "%"),
    ("^VIX",     "VIX",       "CBOE volatility index",  "Volatility", "pts"),
    ("^VIX3M",   "VIX3M",     "3-month VIX",            "Volatility", "pts"),
    ("^VVIX",    "VVIX",      "Vol of VIX",             "Volatility", "pts"),
    ("^MOVE",    "MOVE",      "Bond-market vol (MOVE)", "Volatility", "pts"),
    ("HYG",      "HYG",       "High-yield credit ETF",  "Credit",     "%"),
    ("LQD",      "LQD",       "IG credit ETF",          "Credit",     "%"),
    ("^IRX",     "US13W",     "US 13-week yield",       "Rates",      "pts"),
    ("2YY=F",    "US02Y",     "US 2Y yield (fut)",      "Rates",      "pts"),
    ("^FVX",     "US05Y",     "US 5Y yield",            "Rates",      "pts"),
    ("^TNX",     "US10Y",     "US 10Y yield",           "Rates",      "pts"),
    ("^TYX",     "US30Y",     "US 30Y yield",           "Rates",      "pts"),
    ("CL=F",     "CL",        "WTI crude",              "Commodity",  "%"),
    ("GC=F",     "GOLD",      "Gold futures",           "Commodity",  "%"),
    ("DX-Y.NYB", "DXY",       "US dollar index",        "Commodity",  "%"),
    ("BTC-USD",  "BTC",       "Bitcoin",                "Crypto",     "%"),
    # India blocks (2026-07-21). Series keys are TV tickers verbatim: their
    # history AND leading edge come from tv_ws_history.py --patch-india-macro
    # (run_all.sh, before this engine) because the scanner API does not serve
    # most NSE sector indices — so these are deliberately NOT in TV_MAP, the
    # stored parquet is their single source.
    ("NSE:NIFTY",           "NIFTY",       "Nifty 50 index",        "India Index",  "%"),
    ("NSE:NIFTYJR",         "NIFTYNXT50",  "Nifty Next 50",         "India Index",  "%"),
    ("NSE:NIFTYMIDCAP150",  "NIFTYMID150", "Nifty Midcap 150",      "India Index",  "%"),
    ("NSE:NIFTYSMLCAP250",  "NIFTYSML250", "Nifty Smallcap 250",    "India Index",  "%"),
    ("NSE:CNX500",          "NIFTY500",    "Nifty 500",             "India Index",  "%"),
    ("NSE:BANKNIFTY",       "BANKNIFTY",   "Nifty Bank index",      "India Index",  "%"),
    ("BSE:SENSEX",          "SENSEX",      "BSE Sensex 30",         "India Index",  "%"),
    ("NSE:INDIAVIX",        "INDIAVIX",    "India VIX",             "India Index",  "pts"),
    ("NSE:CNXIT",           "NIFTYIT",     "Nifty IT",              "India Sector", "%"),
    ("NSE:CNXAUTO",         "NIFTYAUTO",   "Nifty Auto",            "India Sector", "%"),
    ("NSE:CNXPHARMA",       "NIFTYPHARMA", "Nifty Pharma",          "India Sector", "%"),
    ("NSE:CNXFMCG",         "NIFTYFMCG",   "Nifty FMCG",            "India Sector", "%"),
    ("NSE:CNXMETAL",        "NIFTYMETAL",  "Nifty Metal",           "India Sector", "%"),
    ("NSE:CNXENERGY",       "NIFTYENERGY", "Nifty Energy",          "India Sector", "%"),
    ("NSE:CNXREALTY",       "NIFTYREALTY", "Nifty Realty",          "India Sector", "%"),
    ("NSE:CNXPSUBANK",      "PSUBANK",     "Nifty PSU Bank",        "India Sector", "%"),
    ("NSE:NIFTYPVTBANK",    "PVTBANK",     "Nifty Private Bank",    "India Sector", "%"),
    ("NSE:CNXFINANCE",      "FINNIFTY",    "Nifty Financial Svcs",  "India Sector", "%"),
    ("NSE:CNXINFRA",        "NIFTYINFRA",  "Nifty Infrastructure",  "India Sector", "%"),
    ("NSE:CNXMEDIA",        "NIFTYMEDIA",  "Nifty Media",           "India Sector", "%"),
]

# ratios computed from fetched series: (display, label, numerator, denominator)
RATIOS = [
    ("VIX/VIX3M", "Vol term structure (>1 = stress)",   "^VIX", "^VIX3M"),
    ("SOX/NDX",   "Semis vs Nasdaq leadership",         "^SOX", "^NDX"),
    ("HYG/LQD",   "HY vs IG bond ETFs (duration-heavy: moves with rates, not credit spreads)",
     "HYG",  "LQD"),
    ("SMH/SPY",   "Semis vs market",                    "SMH",  "SPY"),
    ("MID150/NIFTY",    "India mid vs large leadership",
     "NSE:NIFTYMIDCAP150", "NSE:NIFTY"),
    ("SML250/NIFTY",    "India smallcap risk appetite",
     "NSE:NIFTYSMLCAP250", "NSE:NIFTY"),
    ("BANKNIFTY/NIFTY", "India banks vs market",
     "NSE:BANKNIFTY",      "NSE:NIFTY"),
]

# per-country blocks: FX crosses (from fx_series.parquet, ccy-per-USD wide) + index
COUNTRIES = [
    ("Korea",     "KRW", "^KS11", "KOSPI"),
    ("Taiwan",    "TWD", "^TWII", "TAIEX"),
    ("Japan",     "JPY", "^N225", "Nikkei 225"),
    ("Hong Kong", "HKD", "^HSI",  "Hang Seng"),
    # India's index row was ^NSEI, a duplicate of the India Index block's
    # NSE:NIFTY row (both the Nifty 50; they disagreed by 0.5 pp on 09-24 because
    # the scanner stamp missed 09-23). One Nifty row now: NSE:NIFTY. The INR
    # crosses stay. build_home.py reads "NIFTY" instead of "NSEI".
    ("India",     "INR", None,    "NIFTY 50"),
]

YIELD_DIV10 = {"^TNX", "^FVX", "^TYX", "^IRX"}
RETIRED = {"^NSEI"}      # series removed from the store (see build_close)

# India-specific leadership ratios: same math as the US regime ratios, but they
# belong in the India band (and get their own section), not the US block.
INDIA_RATIOS = {"MID150/NIFTY", "SML250/NIFTY", "BANKNIFTY/NIFTY"}

# Country-first segmentation. Every class maps to one region BAND; the board is
# written region-by-region so the tab can render a two-tier header (region → class)
# and offer a "filter by country" region control. Regime ratios stay their own
# section, but sit inside the US band (they are all US instruments); their India
# counterparts sit inside the India band.
CLS_REGION = {
    "Futures": "United States", "Index/ETF": "United States",
    "Volatility": "United States", "Credit": "United States",
    "Rates": "United States", "Ratio": "United States",
    "Breadth": "United States",      # two-sided breadth gauge (2026-10-13)
    "Commodity": "Global", "Crypto": "Global",
    "Korea": "Korea", "Taiwan": "Taiwan", "Japan": "Japan",
    "Hong Kong": "Hong Kong",
    "India": "India", "India Index": "India", "India Sector": "India",
    "India Ratio": "India",
}
REGION_ORDER = ["United States", "Global", "Korea", "Taiwan", "Japan",
                "Hong Kong", "India"]
# secondary (within-region) order — a class appears under exactly one region, so a
# single global class order suffices to sort each band internally
CLS_ORDER = ["Futures", "Index/ETF", "Volatility", "Credit", "Rates", "Ratio", "Breadth",
             "Commodity", "Crypto", "Korea", "Taiwan", "Japan", "Hong Kong",
             "India", "India Index", "India Sector", "India Ratio"]

# TradingView scanner tickers (see tv_source.py). VIX3M/VVIX aren't served
# anonymously — the desktop-chart overlay file below covers them when present.
TV_EXTRA_OVERLAY = config.DATA_DIR / "tv_overlay_extra.json"
TV_MAP = {
    "ES=F": "CME_MINI:ES1!", "NQ=F": "CME_MINI:NQ1!", "RTY=F": "CME_MINI:RTY1!",
    "ZN=F": "CBOT:ZN1!",
    "SPY": "AMEX:SPY", "QQQ": "NASDAQ:QQQ", "SMH": "NASDAQ:SMH", "IWM": "AMEX:IWM",
    "^SOX": "NASDAQ:SOX", "^NDX": "NASDAQ:NDX",
    "^GSPC": "SP:SPX", "^DJI": "DJ:DJI",       # TVC:DJI left the scanner 09-22
    "^IXIC": "TVC:IXIC", "^RUT": "TVC:RUT",
    "^VIX": "CBOE:VIX", "^MOVE": "TVC:MOVE",
    "HYG": "AMEX:HYG", "LQD": "AMEX:LQD",
    "^IRX": "TVC:US03MY", "2YY=F": "TVC:US02Y", "^FVX": "TVC:US05Y",
    "^TNX": "TVC:US10Y", "^TYX": "TVC:US30Y",
    "CL=F": "NYMEX:CL1!", "GC=F": "COMEX:GC1!", "DX-Y.NYB": "TVC:DXY",
    "BTC-USD": "INDEX:BTCUSD",
    "^KS11": "KRX:KOSPI", "^TWII": "TWSE:IX0001", "^N225": "TVC:NI225",
    "^HSI": "TVC:HSI",
}

# SETTLED-ONLY rows (2026-09-25). CL, Gold and BTC are also shown on the
# Commodities and Crypto faces, which report the last SETTLED session. The board
# used to stamp a live scanner snapshot on the UTC date instead, so the same
# "Δ1D" read +5.18% here and -0.34% there. These rows now carry TradingView's
# settled daily bars only (same continuous symbols, unadjusted): CME CL1!/GC1!
# on the CME trade date, BTC on the UTC day. No live stamp, no in-progress bar.
SETTLED_ONLY = {"CL=F": ("NYMEX:CL1!", "cme"), "GC=F": ("COMEX:GC1!", "cme"),
                "BTC-USD": ("INDEX:BTCUSD", "utc")}
# classes whose live scanner quote belongs to the CME-style trade date (the
# session that opens ~18:00 ET the evening before)
TRADE_DATE_CLS = {"Futures", "Rates", "Commodity"}
REGIME_DEF_VERSION = "2026-09-25"     # see the regime block in main()

# Chart-link map (display-only, 2026-07-25). Every macro row carries a `tv`
# field so the board's Symbol column deep-links to the instrument's TradingView
# chart (mirrors the FX board). Superset of TV_MAP: VIX3M/VVIX are deliberately
# absent from TV_MAP (the scanner does not serve them — see build_close) but do
# have real chart symbols, and India rows already ARE TV tickers (NSE:/BSE:),
# so they pass through. Ratios link to a TradingView ratio expression
# (num_tv/den_tv); FX rows link to the FX_IDC cross.
TV_LINK_EXTRA = {"^VIX3M": "CBOE:VIX3M", "^VVIX": "CBOE:VVIX"}


def tv_link(tkr):
    """Best TradingView chart symbol for a source ticker, or None."""
    if tkr in TV_MAP:
        return TV_MAP[tkr]
    if tkr in TV_LINK_EXTRA:
        return TV_LINK_EXTRA[tkr]
    if tkr.startswith(("NSE:", "BSE:")):   # India rows already are TV tickers
        return tkr
    return None


# ---- session-true history (2026-09-25) ----------------------------------------
# The 09-25 Home strip showed SPY 1D -0.8% when SPX's own day was -0.02%: the
# store had no 09-23 row (missed run), the board ffilled 09-22 into it, and 1D
# compared 09-24 with a carried-forward 09-22. Diffing the store against
# TradingView's daily bars found three feeders: missed runs (8 US sessions
# absent since July), the UTC stamp date above, and mid-session scanner
# snapshots stamped as closes. Fix: TradingView's daily bars are the
# authoritative layer for the last MACRO_TV_BARS bars of every instrument,
# carried-forward stamps are pruned, and the board computes every change on the
# instrument's OWN trading days — a missing session is a gap, never a copy.
CASH_CLS = {"Index/ETF", "Volatility", "Credit"}     # print only in NY cash hours
US_BOARD_CLS = {"Futures", "Index/ETF", "Volatility", "Credit", "Rates",
                "Commodity", "Crypto"}                # board rows on US sessions
# Listed on the NYSE/Cboe calendar exactly, so a missing NYSE session in their
# series is a hole in OUR data (1D/5D/... across it -> None, not a 2-day move).
# Rates (bond-market holidays), MOVE and futures keep their own calendars.
NYSE_CAL = {"SPY", "QQQ", "SMH", "IWM", "^SOX", "^GSPC", "^NDX", "^DJI", "^IXIC",
            "^RUT", "^VIX", "^VIX3M", "^VVIX", "HYG", "LQD"}
TV_BARS = int(os.environ.get("MACRO_TV_BARS", "30"))   # 0 disables the layer
TV_GAP = float(os.environ.get("MACRO_TV_GAP", "0.5"))  # seconds between sockets
TV_LAST_BAR = {}      # source ticker -> date of TradingView's newest daily bar
# One-time full re-seed (CLI --reseed): these tickers' WHOLE stored history is
# replaced by TradingView's settled bars (no level gate). Used 2026-09-25 to put
# HYG/LQD on one unadjusted basis (rows before 07-01 were Yahoo dividend-
# adjusted, a constant -0.46% / -0.35% vs TV) and to move DJI/CL/GC/BTC onto
# their new symbols' own history.
RESEED = set()


def tv_session_date(epoch):
    """TradingView daily-bar epoch -> the exchange TRADE date. TV stamps a
    daily bar at its session open: 13:30 UTC for NY cash, 00:00-03:45 UTC for
    Asia and the UTC crypto day, but 22:00/23:00 UTC of the PREVIOUS evening for
    CME futures and TVC yields/DXY (their session opens ~18:00 ET). +6h lands
    every one of them on its own trade date, independent of the host timezone
    (tv_ws_history.pull_daily uses the host's local clock, which moved from SGT
    to IST once already)."""
    return (pd.Timestamp(int(epoch), unit="s") + pd.Timedelta(hours=6)).normalize()


def trade_day(now=None):
    """CME-style trade date the live quote belongs to at `now`: the evening
    session that opens 18:00 ET is the NEXT day's; between the Friday 17:00 ET
    close and the Sunday 18:00 ET open the quote is still Friday's."""
    now = pd.Timestamp.now(tz="America/New_York") if now is None else now
    d = (now + pd.Timedelta(hours=6)).tz_localize(None).normalize()
    if d.dayofweek >= 5:
        d -= pd.Timedelta(days=d.dayofweek - 4)
    return d


def live_day(kind, now=None):
    """First NOT-yet-settled session for a settled-only row. CME: a trade date
    settles at the 17:00 ET close, so from then the NEXT one is live (Friday's
    close -> Monday). Crypto: today's UTC day (still printing)."""
    if kind == "cme":
        now = pd.Timestamp.now(tz="America/New_York") if now is None else now
        d = (now + pd.Timedelta(hours=7)).tz_localize(None).normalize()
        while d.dayofweek >= 5:
            d += pd.Timedelta(days=1)
        return d
    return market_calendar.today_utc() if now is None else \
        pd.Timestamp(now).tz_convert("UTC").tz_localize(None).normalize()


def pull_bars(tv_symbols, n_bars):
    """Daily closes from the anonymous TV chart websocket, ONE socket at a time
    (house rule for this shared anonymous endpoint), TV_GAP s apart, stop after
    5 consecutive failures. -> long frame [symbol, date, close], date = trade
    date (tv_session_date). Never raises."""
    rows, fails, consec = [], [], 0
    for sym in tv_symbols:
        bars = {}
        for _attempt in range(2):
            try:
                bars = asyncio.run(asyncio.wait_for(
                    tv_ws_history._ws_pull(sym, n_bars), timeout=25))
            except Exception:  # noqa: BLE001 — symbol_error / socket drop
                bars = {}
            if bars:
                break
            time.sleep(TV_GAP)
        if bars:
            consec = 0
            for ep, v in bars.items():
                rows.append((sym, tv_session_date(ep), float(v[4])))
        else:
            consec += 1
            fails.append(sym)
            if consec >= 5:
                print(f"WARN: tv bars: 5 consecutive failures, stopping ({fails[-5:]})")
                break
        time.sleep(TV_GAP)
    df = pd.DataFrame(rows, columns=["symbol", "date", "close"])
    if fails:
        print(f"WARN: tv bars missing {fails}")
    return df.drop_duplicates(["symbol", "date"], keep="last")


def cash_session_day():
    """The NY session a US cash close served right now belongs to: today (NY)
    while the session is open or just closed, else the last settled session."""
    if market_calendar.us_session_phase() in ("open", "post"):
        return pd.Timestamp.now(tz="America/New_York").tz_localize(None).normalize()
    return market_calendar.last_settled_us_session()


def tv_bar_layer(close, today, live_days=None, caps=None):
    """Overlay TradingView daily bars (chart websocket, same source as
    macro_history) on the close frame. Per instrument:
      * settled bars (dated before the day its live quote is stamped on) OVERWRITE
        the store — they are the exchange's own close on its own trading day;
      * the in-progress bar only fills a hole (the live scanner row is fresher);
      * a stored value on a date TradingView has NO bar for, equal to the
        previous bar's close, is a carried-forward stamp (holiday, pre-open,
        lagged print) and is dropped;
      * CME/ICE futures bars dated on a US holiday (the Sunday-evening session
        start) move to the next session when it has no bar of its own;
      * SETTLED_ONLY rows (CL, Gold, BTC) keep settled bars only and the pulled
        window REPLACES the stored one, so an old live stamp cannot survive.
    A level gate (median ratio over the overlap, 3%) skips an instrument whose
    stored basis differs (legacy x10 yields) rather than splice two bases
    together; RESEED tickers bypass it and are replaced whole. Never raises: a
    failed pull leaves the frame untouched and the board's gap guard carries
    the run."""
    if TV_BARS <= 0:
        return close, "off"
    live_days, caps = live_days or {}, caps or {}
    cls_of = {t: cls for t, _s, _l, cls, _u in INSTRUMENTS}
    want = {t: (SETTLED_ONLY[t][0] if t in SETTLED_ONLY
                else TV_MAP.get(t) or TV_LINK_EXTRA.get(t))
            for t in [t for t, *_ in INSTRUMENTS] + [c[2] for c in COUNTRIES if c[2]]}
    want = {t: v for t, v in want.items() if v}
    try:
        df = pull_bars(sorted(set(want.values())), TV_BARS)
    except Exception as e:  # noqa: BLE001 — socket trouble is a normal night
        print(f"WARN: tv bar layer failed: {type(e).__name__}: {e}")
        return close, "FAILED"
    if df.empty:
        return close, "FAILED (0 rows)"
    bars = df.pivot(index="date", columns="symbol", values="close")
    horizon = max([today, *live_days.values()])
    bars = bars[bars.index <= horizon]
    close = close.reindex(close.index.union(bars.index))
    n_over = n_fill = n_prune = 0
    skipped, got, reseeded = [], 0, []
    for tkr, tvs in want.items():
        if tvs not in bars.columns:
            continue
        b = bars[tvs].dropna()
        b = b[b > 0]
        col = close[tkr] if tkr in close.columns else pd.Series(np.nan, index=close.index)
        if tkr in caps:      # settled cash row: nothing after its last session exists
            b = b[b.index <= caps[tkr]]
            col = col.where(col.index <= caps[tkr])
        if tkr in SETTLED_ONLY:
            b = b[b.index < live_day(SETTLED_ONLY[tkr][1])]
            if b.empty:
                continue
            have = col.dropna()
            ov = have.index.intersection(b.index)
            if (tkr not in RESEED and len(ov) >= 5
                    and abs(float(have[ov].median()) / float(b[ov].median()) - 1) > 0.03):
                skipped.append(tkr)
                continue
            got += 1
            TV_LAST_BAR[tkr] = b.index[-1]
            keep = col.index < b.index[0]       # older than the pulled window
            n_over += int((col.reindex(b.index).notna()
                           & ((col.reindex(b.index) / b - 1).abs() > 1e-9)).sum())
            n_prune += int((col.notna() & ~keep & ~col.index.isin(b.index)).sum())
            new = col.where(keep)
            new.loc[b.index] = b
            close[tkr] = new
            if tkr in RESEED:
                reseeded.append(tkr)
            continue
        if cls_of.get(tkr) in ("Futures", "Commodity"):
            for d in [d for d in b.index if d.dayofweek < 5
                      and not market_calendar.is_us_session(d)]:
                v = b.pop(d)
                nxt = next((x for x in pd.date_range(d + pd.Timedelta(days=1), periods=7)
                            if market_calendar.is_us_session(x)), None)
                if nxt is not None and nxt <= horizon and nxt not in b.index:
                    b.loc[nxt] = v
            b = b.sort_index()
        if b.empty:
            continue
        have = col.dropna()
        ov = have.index.intersection(b.index)
        if (tkr not in RESEED and len(ov) >= 5
                and abs(float(have[ov].median()) / float(b[ov].median()) - 1) > 0.03):
            skipped.append(tkr)
            continue
        got += 1
        TV_LAST_BAR[tkr] = b.index[-1]
        lday = live_days.get(tkr, today)
        cur = col.reindex(b.index)
        settled = b.index < lday
        n_fill += int(cur.isna().sum())
        n_over += int((cur.notna() & settled & ((cur / b - 1).abs() > 1e-9)).sum())
        take = settled | cur.isna().to_numpy()
        col = col.copy()
        if tkr in RESEED:           # whole history onto TV's basis; keep a live stamp
            live = col[(col.index >= lday) & col.notna()]
            col = col.where(col.index < b.index[0])    # older than TV's window: kept
            col.loc[b.index[settled]] = b[settled]
            col.loc[live.index] = live
            take = ~settled & col.reindex(b.index).isna().to_numpy()
            reseeded.append(tkr)
        col.loc[b.index[take]] = b[take]
        # prune carried-forward stamps inside the bar window
        win = col.index[(col.index > b.index[0]) & (col.index <= horizon)
                        & ~col.index.isin(b.index) & col.notna()]
        for d in win:
            prev = float(b[b.index < d].iloc[-1])
            if abs(float(col[d]) / prev - 1) < 1e-6:
                col[d] = np.nan
                n_prune += 1
        close[tkr] = col
    close = close.dropna(how="all")
    state = (f"{got}/{len(want)} ({TV_BARS} bars: {n_over} overwritten, "
             f"{n_fill} filled, {n_prune} stale/carried stamps pruned)"
             f"{f' | basis-gated {skipped}' if skipped else ''}"
             f"{f' | RESEEDED {reseeded}' if reseeded else ''}")
    return close, state


def build_close():
    """Merge: stored parquet ∪ Yahoo (gated) ∪ TradingView live row ∪
    TradingView daily bars (authoritative for the last MACRO_TV_BARS)."""
    tickers = [t for t, *_ in INSTRUMENTS] + [c[2] for c in COUNTRIES if c[2]]

    stored = pd.DataFrame()
    if MACRO_PARQUET.exists():
        long = pd.read_parquet(MACRO_PARQUET)
        stored = long.pivot(index="date", columns="symbol", values="close").sort_index()
        stored.index = pd.to_datetime(stored.index).normalize()

    yf_close = pd.DataFrame()
    if os.environ.get("ALLOW_YF") == "1":   # never-Yahoo policy: emergency only
        try:
            import yfinance as yf           # imported only behind the gate
            raw = yf.download(tickers, period="3y", interval="1d", auto_adjust=True,
                              progress=False, threads=True)
            yf_close = raw["Close"].dropna(how="all")
            yf_close.index = pd.to_datetime(yf_close.index).tz_localize(None).normalize()
        except Exception as e:  # stored + TradingView layers carry the run
            print(f"yahoo macro layer failed: {e}")

    frames = [f for f in (stored, yf_close) if not f.empty]
    assert frames, "no macro history at all: parquet missing and Yahoo failed"
    close = pd.concat(frames).groupby(level=0).last()      # Yahoo wins shared dates

    # Morning-run guard (2026-07-21): outside the US session the scanner still
    # serves YESTERDAY's close for US cash instruments, so stamping it at
    # today's date forges a flat Δ1D row — precisely the overnight move the
    # morning board exists to show. run_india_morning.sh sets
    # MACRO_TV_SKIP_CLASSES="Index/ETF,Volatility,Credit"; futures, rates,
    # commodities and crypto trade ~24h (legitimately today-dated at any hour)
    # and the India blocks come from the websocket patcher, so they stay live.
    skip_cls = {c for c in os.environ.get("MACRO_TV_SKIP_CLASSES", "").split(",") if c}
    cls_of = {t: cls for t, _s, _l, cls, _u in INSTRUMENTS}
    tv_row, tv_missing = tv_source.live_closes(
        {t: TV_MAP[t] for t in tickers
         if t in TV_MAP and t not in SETTLED_ONLY and cls_of.get(t) not in skip_cls},
        "macro")
    today = market_calendar.today_utc()
    # Exchange-traded instruments only get a row on a real session; crypto is
    # 24/7 so it keeps printing. Before this guard the weekend runs forged
    # Sat/Sun closes for ^VIX, ^GSPC, SPY et al (see market_calendar).
    session = market_calendar.is_us_session(today)
    if not session:
        # Asian indexes keep their own calendar: an Asian close on a US holiday
        # is a real session (the US gate lost 30+ KOSPI/Nikkei closes).
        asia = {c[2] for c in COUNTRIES if c[2]} if today.dayofweek < 5 else set()
        keep = {t: v for t, v in tv_row.items()
                if t in market_calendar.ALWAYS_ON or t in asia}
        print(f"market closed ({market_calendar.why_closed(today)}) — "
              f"skipping {len(tv_row) - len(keep)} exchange-traded stamps, "
              f"keeping {sorted(keep)}; history ends "
              f"{market_calendar.last_us_session(today).date()}")
        tv_row = keep
    # Stamp date (2026-09-25). US cash instruments stamp on the NEW YORK session
    # the scanner's close belongs to, not on the UTC date: the 06:15 IST rung is
    # 00:45 UTC, so `today` is already the NEXT day while the scanner still serves
    # last night's close. Stamped at `today`, 09-03's SPX close became "09-04",
    # 09-04's real close was never stored, and every 1D spanned two sessions.
    # Futures, Treasury yields and DXY trade in the CME-style evening session,
    # which belongs to the NEXT trade date from ~18:00 ET: the 06:15 SGT run
    # (18:15 ET) used to stamp the new session's first quotes on the day that
    # had just SETTLED, overwriting its close until the following run.
    cash_day = cash_session_day()
    tday = trade_day()
    live_days = {}
    for tkr, v in tv_row.items():
        c = cls_of.get(tkr)
        d = cash_day if c in CASH_CLS else tday if c in TRADE_DATE_CLS else today
        close.loc[d, tkr] = v
        live_days[tkr] = d

    extra = {}
    if session and TV_EXTRA_OVERLAY.exists():
        blob = json.load(open(TV_EXTRA_OVERLAY))
        if blob.get("date") == str(today.date()):      # ignore stale overlays
            extra = blob.get("closes", {})
            for tkr, v in extra.items():
                close.loc[today, tkr] = float(v)

    for t in ("^VIX3M", "^VVIX"):        # cash indexes with no scanner row
        live_days.setdefault(t, cash_day)
    # Outside NY hours (pre-open / closed) the cash session `cash_day` has
    # SETTLED: its TradingView daily bar is the close and overwrites the scanner
    # stamp, and no later bar is taken. The scanner's "close" for CBOE:VIX at
    # 05:00 ET is the overnight (GTH) print of the NEXT session: stamped on
    # cash_day it replaced 09-24's 15.67 with 15.38 (VIX/VIX3M 0.850 -> 0.835).
    caps = {}
    if market_calendar.us_session_phase() not in ("open", "post"):
        for t in [t for t, *_ in INSTRUMENTS if cls_of.get(t) in CASH_CLS]:
            live_days[t] = cash_day + pd.Timedelta(days=1)
            caps[t] = cash_day
    close, bar_state = tv_bar_layer(close, today, live_days, caps)

    # IBKR fallback, OPT-IN since 2026-09-25 (MACRO_IBKR_FALLBACK=1): VIX3M/VVIX
    # now come from Cboe via TradingView's daily bars (they match Cboe's own
    # CSVs); the Gateway was down in 13 of 14 close runs, which froze both at
    # their 09-01 values for 17 sessions. IBKR answers -1.0 for "no data", so
    # only a positive print is ever stamped (ibkr_source also rejects v <= 0).
    ib_patched = []
    need = [t for t in ("^VIX3M", "^VVIX")
            if t not in close.columns or cash_day not in close.index
            or pd.isna(close.at[cash_day, t])] \
        if session and os.environ.get("MACRO_IBKR_FALLBACK") == "1" else []
    if need:
        vals = ibkr_source.index_closes([(t.lstrip("^"), "CBOE") for t in need])
        for t in need:
            v = vals.get(t.lstrip("^"))
            if v and v > 0:
                close.loc[cash_day, t] = v
                ib_patched.append(t)

    yf_state = (f"{len(yf_close)}d" if len(yf_close)
                else ("off" if os.environ.get("ALLOW_YF") != "1" else "FAILED"))
    print(f"layers: stored {len(stored)}d | yahoo {yf_state} | "
          f"tv live {len(tv_row)}/{len(set(TV_MAP) - set(SETTLED_ONLY))}"
          f"{f' (missing {tv_missing})' if tv_missing else ''}"
          f"{f' | overlay {sorted(extra)}' if extra else ''}"
          f" | tv bars {bar_state}"
          f"{f' | ibkr {ib_patched}' if ib_patched else ''}")

    # never store a non-positive price (IBKR's -1.0 "no data" once sat here as
    # a VIX3M/VVIX close); yields are exempt (a T-bill can print 0.00)
    for c in close.columns:
        if cls_of.get(c) != "Rates":
            bad = close[c] <= 0
            if bad.any():
                print(f"WARN: purged {int(bad.sum())} non-positive {c} rows")
                close.loc[bad, c] = np.nan
    # NYSE/Cboe-listed rows cannot have a close on a day the NYSE was shut: a
    # stamp there is a forged live snapshot (^VIX held 2026-05-25 and 07-03 ones)
    off = ~pd.Series(close.index.map(market_calendar.is_us_session), index=close.index)
    for c in NYSE_CAL & set(close.columns):
        bad = off & close[c].notna()
        if bad.any():
            print(f"note: dropped {int(bad.sum())} {c} bars/stamps on NYSE-closed days")
            close.loc[bad.to_numpy(), c] = np.nan

    # retired series: ^NSEI (the duplicate Nifty row, dropped 2026-09-25; the
    # NSE:NIFTY series carries the index). Left in the store it would freeze on
    # its last scanner stamp and read as a live Nifty to any other consumer.
    close = close.drop(columns=[c for c in RETIRED if c in close.columns])

    close = close.sort_index().tail(800)

    idx = close.index.name or "index"
    long = close.reset_index().melt(id_vars=idx, var_name="symbol",
                                    value_name="close").dropna()
    long.columns = ["date", "symbol", "close"]
    # Row-count floor (2026-09-01): same rewrite pattern that wiped fx_series.
    common.guarded_to_parquet(long, MACRO_PARQUET, index=False)
    return close


def rsi14(s: pd.Series) -> float:
    d = s.diff()
    up = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    rs = up / dn.replace(0, np.nan)
    return float((100 - 100 / (1 + rs)).iloc[-1])


def pct_over(s, n):
    return common.rnd((float(s.iloc[-1]) / float(s.iloc[-1 - n]) - 1) * 100, 2) if len(s) > n else None


def pts_over(s, n):
    return common.rnd(float(s.iloc[-1]) - float(s.iloc[-1 - n]), 2) if len(s) > n else None


def ytd(s, pts=False):
    prior = s[s.index.year < s.index[-1].year]
    if prior.empty:
        return None
    base = float(prior.iloc[-1])
    return common.rnd(float(s.iloc[-1]) - base, 2) if pts else common.rnd((float(s.iloc[-1]) / base - 1) * 100, 2)


# 24/7 rows (BTC): the board's windows are trading-session counts (5D = a week,
# 1M = 21 sessions, 52w = 252). BTC prints every day, so the same spans are
# 7 / 30 / 91 / 365 calendar days (the Crypto face's 1W / 1M / 3M, measured
# from settled UTC-day closes) and its vol annualises over 365 days.
DAILY_STEPS = {1: 1, 5: 7, 21: 30, 63: 91}


def stats_row(s: pd.Series, symbol, label, cls, unit, spark_n=90, spark_sig=6,
              cal=None, expect=None, every_day=False):
    """One board row from an instrument's OWN closes (never ffilled).
    cal: expected-session index (NYSE for NYSE-listed rows) — Δ columns are
    then read on that calendar, so a session missing from our data makes the
    change None instead of silently spanning two sessions.
    expect: date the newest close should carry; older -> stale=True."""
    s = s.dropna()
    if len(s) < 30:
        return None
    last = float(s.iloc[-1])
    chg_fn = pts_over if unit == "pts" else pct_over
    sc = s
    if cal is not None:
        sc = s.reindex(cal[(cal >= s.index[0]) & (cal <= s.index[-1])])
        if sc.empty or sc.index[-1] != s.index[-1]:
            sc = s
    chg = lambda _s, n: chg_fn(sc, DAILY_STEPS[n] if every_day else n)  # noqa: E731
    w52 = s.tail(365 if every_day else 252)
    lo, hi = float(w52.min()), float(w52.max())
    logret = np.log(s / s.shift(1)).replace([np.inf, -np.inf], np.nan).dropna()
    sma50 = float(s.rolling(50).mean().iloc[-1]) if len(s) >= 50 else np.nan
    sma200 = float(s.rolling(200).mean().iloc[-1]) if len(s) >= 200 else np.nan
    w90 = s.tail(90)
    sd90 = float(w90.std(ddof=1))
    trend = ("up" if np.isfinite(sma50) and np.isfinite(sma200) and last > sma50 > sma200
             else "down" if np.isfinite(sma50) and np.isfinite(sma200) and last < sma50 < sma200
             else "flat")
    nd = 4 if abs(last) < 10 else 2
    return {
        "symbol": symbol, "label": label, "cls": cls, "unit": unit,
        "last": common.rnd(last, nd),
        "chg1d": chg(s, 1), "chg5d": chg(s, 5), "chg1m": chg(s, 21), "chg3m": chg(s, 63),
        "ytd": ytd(s, pts=(unit == "pts")),
        "rng52w": common.rnd((last - lo) / (hi - lo) * 100, 1) if hi > lo else None,
        "rv20": common.rnd(float(logret.tail(20).std(ddof=1))
                           * np.sqrt(365 if every_day else 252) * 100, 1)
                if len(logret) >= 20 and cls not in ("Ratio", "India Ratio") else None,
        "vs50d": common.rnd((last / sma50 - 1) * 100, 2) if np.isfinite(sma50) and sma50 != 0 else None,
        "vs200d": common.rnd((last / sma200 - 1) * 100, 2) if np.isfinite(sma200) and sma200 != 0 else None,
        "rsi14": common.rnd(rsi14(s), 1) if len(s) > 30 else None,
        "z90": common.rnd((last - float(w90.mean())) / sd90, 2) if sd90 > 0 else None,
        "trend": trend,
        "spark": [common.rnd(v, nd) for v in s.tail(spark_n)],
        "asof": str(s.index[-1].date()),
        "stale": bool(expect is not None and s.index[-1] < expect),
    }


# ---- Breadth (two-sided) gauge row (2026-10-13, lane C3C4) ------------------------
# Facts registry docs/findings.jsonl `vf_breadth_two_sided_rule` (owner research notes):
# breadth under 30% = oversold (buy side); over 95% WITH extension = euphoria / top
# warning; the 50-60% band is NOT a sell signal. Value = INDEX:S5FI, the % of S&P 500
# members above their 50-day average, read from the LOCAL cross-asset store
# (data/xasset_history.parquet, TradingView daily bars, final only) - this engine
# fetches nothing for it. The note never defines "extension", so it is pinned to this
# board's own "stretched up" convention: the S&P 500's 14-day RSI over 70 (the RSI 14
# column), on the SAME session as the breadth print. A convention, not a fit: S5FI has
# closed above 95 on 9 sessions since 2006, all in one episode (May-Jun 2020).
# Context only - its own board section, NOT one of the six pre-registered risk flags
# (baserates/gauges.py risk_panel) and never in their count.
# ORDER CAVEAT: run_close_refresh.sh runs this engine BEFORE seed_xasset_history.py
# --upsert, so at 06:15 the store still ends one session back and the row is flagged
# stale until that order changes (run_all.sh already upserts first).
XASSET_PARQUET = config.DATA_DIR / "xasset_history.parquet"
FINDINGS_JSONL = config.ROOT / "docs" / "findings.jsonl"
BREADTH_TV, BREADTH_SYM, BREADTH_HIST_SPX = "INDEX:S5FI", "S5FI", "TVC:SPX"
BREADTH_FACT_ID = "vf_breadth_two_sided_rule"
BREADTH_OVERSOLD = 30.0      # S5FI under this = oversold
BREADTH_EUPHORIA = 95.0      # S5FI over this AND extended = euphoria
BREADTH_EXT_RSI = 70.0       # S&P 500 RSI14 over this = extended
BREADTH_FACT_FALLBACK = (
    "Breadth below 50-60% absolute is not a sell signal (it was a buy in Mar-Apr 2026); "
    "a two-sided rule works better: under 30% = oversold, over 95% plus extension = "
    "euphoria top warning.")


def _breadth_fact():
    """(claim, evidence line) from the facts registry; the frozen claim if unreadable."""
    try:
        for line in FINDINGS_JSONL.read_text().splitlines():
            if BREADTH_FACT_ID not in line:
                continue
            f = json.loads(line)
            if f.get("id") == BREADTH_FACT_ID:
                return (f.get("claim") or BREADTH_FACT_FALLBACK,
                        f"facts registry {BREADTH_FACT_ID}: verdict {f.get('verdict')} "
                        f"({f.get('date')}); n={f.get('n')}, {f.get('test')}, "
                        f"{f.get('window')}; source: {f.get('source')}")
    except (OSError, ValueError):
        pass
    return BREADTH_FACT_FALLBACK, f"facts registry {BREADTH_FACT_ID} (not readable this run)"


def breadth_state(v, rsi):
    """(state, plain-English detail) for a breadth value and the S&P 500 RSI14."""
    if v is None:
        return None, "no breadth value"
    if v < BREADTH_OVERSOLD:
        return "oversold", f"{v:.1f}% is under {BREADTH_OVERSOLD:.0f}% — oversold (buy side)"
    if v > BREADTH_EUPHORIA:
        if rsi is not None and rsi > BREADTH_EXT_RSI:
            return "euphoria", (f"{v:.1f}% is over {BREADTH_EUPHORIA:.0f}% with the S&P 500 "
                                f"RSI14 at {rsi:.0f} — euphoria (top warning)")
        why = "unknown" if rsi is None else f"{rsi:.0f}, not over {BREADTH_EXT_RSI:.0f}"
        return "neutral", (f"{v:.1f}% is over {BREADTH_EUPHORIA:.0f}% but the S&P 500 RSI14 is "
                           f"{why} — no extension, so neutral")
    return "neutral", (f"{v:.1f}% is between {BREADTH_OVERSOLD:.0f}% and "
                       f"{BREADTH_EUPHORIA:.0f}% — neutral (a 50-60% reading is not a sell signal)")


def breadth_gauge_row(own, cal, expect):
    """The 'Breadth (two-sided)' board row: the stats_row() shape every other row has,
    plus value/state/thresholds/note. Never raises: on any failure the row is skipped
    and the board ships without it."""
    try:
        import pyarrow.parquet as pq
        xa = pq.read_table(XASSET_PARQUET,
                           columns=["symbol", "session_date", "close", "final"],
                           filters=[("symbol", "in", [BREADTH_TV, BREADTH_HIST_SPX])]
                           ).to_pandas()
        xa = xa[xa["final"].fillna(False).astype(bool)]

        def series(sym):
            x = xa[xa["symbol"] == sym]
            s = pd.Series(x["close"].to_numpy(float),
                          index=pd.DatetimeIndex(pd.to_datetime(x["session_date"])).normalize())
            s = s[~s.index.duplicated(keep="last")].sort_index().dropna()
            return s[np.array([market_calendar.is_us_session(d) for d in s.index], dtype=bool)]

        b = series(BREADTH_TV)
        r = stats_row(b, BREADTH_SYM, "", "Breadth", "pts", cal=cal, expect=expect)
        if not r:
            return None
        day = b.index[-1]
        spx = own("^GSPC")
        spx = spx[spx.index <= day] if spx is not None else None
        rsi = (common.rnd(rsi14(spx), 1)
               if spx is not None and len(spx) > 30 and spx.index[-1] == day else None)
        state, detail = breadth_state(r["last"], rsi)
        claim, evidence = _breadth_fact()
        base = None                    # descriptive base rate on the store's history
        h = series(BREADTH_HIST_SPX)
        if len(h) > 300:
            d = h.diff()
            up = d.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
            dn = (-d.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
            hr = (100 - 100 / (1 + up / dn.replace(0, np.nan))).reindex(b.index)
            eu = b[(b > BREADTH_EUPHORIA) & (hr > BREADTH_EXT_RSI)]
            ov = b[b < BREADTH_OVERSOLD]
            base = {"since": str(b.index[0].date()), "sessions": int(len(b)),
                    "oversold_pct": common.rnd(float((b < BREADTH_OVERSOLD).mean()) * 100, 1),
                    "over95_sessions": int((b > BREADTH_EUPHORIA).sum()),
                    "euphoria_sessions": int(len(eu)),
                    "last_oversold": str(ov.index[-1].date()) if len(ov) else None,
                    "last_euphoria": str(eu.index[-1].date()) if len(eu) else None}
        # transforms that mislead on a bounded % series ("vs 50d +12%" beside "% above
        # 50-day" reads as a breadth number) or mean nothing (log-return vol) are blanked
        r.update(rv20=None, vs50d=None, vs200d=None, rsi14=None, trend=None)
        r.update({
            "label": ("Breadth (two-sided): % of S&P 500 above 50-day — "
                      f"{(state or 'n/a').upper()}"),
            "tv": BREADTH_TV,
            "value": r["last"], "state": state, "state_detail": detail,
            "thresholds": {"oversold_below": BREADTH_OVERSOLD,
                           "euphoria_above": BREADTH_EUPHORIA,
                           "extension": f"S&P 500 RSI14 > {BREADTH_EXT_RSI:.0f} on the same session",
                           "neutral": "everything else, including the 50-60% band (not a sell signal)"},
            "ext_rsi14": rsi, "ext_asof": str(day.date()),
            "note": claim, "evidence": evidence, "fact_id": BREADTH_FACT_ID,
            "base_rate": base, "in_risk_count": False,
            "src": "data/xasset_history.parquet (TradingView INDEX:S5FI daily bars, final only)",
        })
        return r
    except Exception as e:     # noqa: BLE001 - a context row must never sink the board
        print(f"WARN: breadth gauge row skipped: {type(e).__name__}: {e}")
        return None


def main():
    t0 = time.time()
    close = build_close()

    # Board is a session board, read on each instrument's OWN trading days
    # (2026-09-25; was: one union frame cut to US sessions, then ffill(limit=3),
    # which copied the last close into any missing session). US rows keep US
    # sessions only — crypto's weekend prints stay in the parquet but off the
    # board, and a Saturday stamp can never pose as a close. Country and India
    # rows keep their own exchange days, including US holidays they traded on.
    is_sess = pd.Series(close.index.map(market_calendar.is_us_session), index=close.index)
    # the NYSE calendar itself, not the frame's dates — a session no run ever
    # stamped has no row at all and must still count as a hole
    nyse = pd.DatetimeIndex([d for d in pd.bdate_range(close.index[0], close.index[-1])
                             if market_calendar.is_us_session(d)])
    settled = market_calendar.last_settled_us_session()
    cls_of = {t: c for t, _s, _l, c, _u in INSTRUMENTS}

    def own(tkr):
        s = close.get(tkr)
        if s is None:
            return None
        s = s.dropna()
        if cls_of.get(tkr) in US_BOARD_CLS and tkr not in SETTLED_ONLY:
            s = s[is_sess.reindex(s.index).fillna(False).to_numpy()]
        return s

    def expected(tkr):
        """Date this instrument's newest close should carry: TradingView's own
        newest bar when the bar layer answered, else (US non-crypto rows) the
        last settled NY session; unknown for foreign rows without bars."""
        if tkr in TV_LAST_BAR:
            d = TV_LAST_BAR[tkr]
            if tkr in SETTLED_ONLY:          # own calendar (CME trade date / UTC day)
                return d
            if cls_of.get(tkr) in US_BOARD_CLS and not market_calendar.is_us_session(d):
                d = market_calendar.last_us_session(d)
            return d
        if cls_of.get(tkr) in US_BOARD_CLS - {"Crypto"}:
            return settled
        return None

    rows, failed = [], []
    for tkr, sym, label, cls, unit in INSTRUMENTS:
        s = own(tkr)
        if s is None or s.empty:
            failed.append(tkr)
            continue
        if tkr in YIELD_DIV10:
            s = s.where(s.abs() <= 15, s / 10.0)   # legacy Yahoo x10 rows -> %, row-wise
                                                   # (merged series can mix conventions)
        r = stats_row(s, sym, label, cls, unit,
                      cal=nyse if tkr in NYSE_CAL else None, expect=expected(tkr),
                      every_day=(cls == "Crypto"))
        if r:
            r["tv"] = tv_link(tkr)
            # 1!-series rows: a contract switch is not a move (CL1! CLX->CLZ 2026-10-16
            # printed +1.07 vs CLZ's own +2.61) - see pipeline/futures_roll_free.py
            futures_roll_free.adjust_row(r, s)
            rows.append(r)

    for disp, label, num, den in RATIOS:
        a, b = own(num), own(den)
        if a is None or b is None:
            failed.append(disp)
            continue
        cls = "India Ratio" if disp in INDIA_RATIOS else "Ratio"
        exp = [e for e in (expected(num), expected(den)) if e is not None]
        r = stats_row((a / b).dropna(), disp, label, cls, "%", spark_sig=4,
                      cal=nyse if num in NYSE_CAL and den in NYSE_CAL else None,
                      expect=max(exp) if exp else None)
        if r:
            nt, dt = tv_link(num), tv_link(den)
            r["tv"] = f"{nt}/{dt}" if nt and dt else None
            rows.append(r)

    # country blocks: USD/x and SGD/x crosses from the FX store + national index
    fx_path = config.DATA_DIR / "fx_series.parquet"
    fx_wide = None
    if fx_path.exists():
        fxl = pd.read_parquet(fx_path)
        fx_wide = fxl.pivot(index="date", columns="symbol", values="value").sort_index()
    for country, ccy, idx_tkr, idx_label in COUNTRIES:
        if fx_wide is not None and ccy in fx_wide.columns:
            usd_x = fx_wide[ccy]                       # ccy per USD
            r = stats_row(usd_x, f"USD/{ccy}", f"USD vs {country} ({ccy})", country, "%")
            if r:
                r["tv"] = f"FX_IDC:USD{ccy}"
                rows.append(r)
            if "SGD" in fx_wide.columns:
                r = stats_row(fx_wide[ccy] / fx_wide["SGD"], f"SGD/{ccy}",
                              f"SGD vs {country} ({ccy})", country, "%")
                if r:
                    r["tv"] = f"FX_IDC:SGD{ccy}"
                    rows.append(r)
        if idx_tkr is None:                  # India: the NSE:NIFTY row covers it
            continue
        s = own(idx_tkr)
        if s is not None and not s.empty:
            r = stats_row(s, idx_tkr.lstrip("^"), f"{idx_label} index", country, "%",
                          expect=expected(idx_tkr))
            if r:
                r["tv"] = tv_link(idx_tkr)
                rows.append(r)
        else:
            failed.append(idx_tkr)

    # two-sided breadth gauge (2026-10-13): own section, NOT one of the six risk flags
    br = breadth_gauge_row(own, nyse, settled)
    if br:
        rows.append(br)
    else:
        failed.append(BREADTH_TV)

    # regime block
    regime_df = common.build_regime()
    reg = regime_df.iloc[-1]
    by_sym = {r["symbol"]: r for r in rows}
    vix_r = by_sym.get("VIX/VIX3M", {})
    hyg_r = by_sym.get("HYG/LQD", {})
    sox_r = by_sym.get("SOX/NDX", {})
    label = str(reg["regime"])
    note = {
        "risk_on": "SPY above its 200-DMA with VIX subdued — risk-on: breakouts and momentum get their best pooled odds.",
        "neutral": "Mixed signals — trade smaller; the pooled odds for this regime sit between the extremes.",
        "risk_off": "SPY below its 200-DMA with VIX elevated — risk-off: bounce setups dominate, breakout odds degrade.",
    }[label]
    regime = {
        "label": label,
        "spy_above200": bool(reg["spx_above200"]),
        "vix": common.rnd(float(reg["vix"]), 2),
        "vix_3m_ratio": vix_r.get("last"),
        "hyg_lqd_z90": hyg_r.get("z90"),
        "sox_ndx_chg1m": sox_r.get("chg1m"),
        "note": note,
        # Dated definition stamp (2026-09-25): the label rule is unchanged (SPY vs
        # 200-DMA + VIX tercile, common.build_regime) but the strip's inputs are
        # now session-true — VIX/VIX3M read 0.887 (IBKR, frozen 09-01) until this
        # date and 0.850 after. engine_picks records it with every pick.
        "def_version": REGIME_DEF_VERSION,
    }

    method = (
        "One board for the whole tape: US index futures, core ETFs/indexes, volatility complex "
        "(VIX, VIX3M, VVIX, MOVE), HYG/LQD bond ETFs, US treasury yields, commodities, BTC, the "
        "four regime ratios from the TradingView risk watchlist (VIX/VIX3M vol term structure, "
        "SOX/NDX semis leadership, HYG/LQD, SMH/SPY), and per-country blocks (Korea, Taiwan, "
        "Japan, Hong Kong, India): USD & SGD crosses plus the national equity index (India's "
        "is the Nifty 50 row in the India Index block). Yield rows move in POINTS (chg columns "
        "are point changes); everything else in %. Z90 = distance from the 90-day mean in "
        "standard deviations. HYG/LQD is duration-heavy: LQD carries about 8 years of rate "
        "sensitivity against HYG's 3, so the ratio rises when yields jump even if credit "
        "spreads do not move — read it as rates + credit mixed, not as credit appetite. "
        "Not on this board yet (TradingView serves them; they are being added to the risk "
        "read): credit spreads (HY/IG OAS), CBOE put/call, S&P breadth above the 200-day "
        "(S5TH). Breadth (two-sided) row: S5FI, the % of S&P 500 members above their 50-day "
        "average, read from the local cross-asset store (TradingView daily bars); oversold "
        "under 30, euphoria over 95 while the S&P 500's RSI14 is over 70, neutral otherwise "
        "- a 50-60% reading is not a sell signal (facts registry vf_breadth_two_sided_rule, "
        "one regime observation). Context only: it is not one of the six risk flags. "
        "Data: all TradingView. Latest session from the delayed scanner (yields and TVC "
        "indices real-time); every row's last 30 sessions are re-read from TradingView's "
        "settled daily bars each run, dated on the exchange's own trade date. VIX3M and VVIX "
        "are Cboe's indexes via TradingView (CBOE:VIX3M, CBOE:VVIX). CL, Gold and BTC show "
        "the last SETTLED session only (CME trade date; BTC's UTC day), the same bars the "
        "Commodities and Crypto faces use, so their 1D agrees across faces. Continuous-"
        "futures rows (ES, NQ, RTY, ZN, CL, Gold - TradingView 1!) measure every % change "
        "ROLL-FREE: on the day 1! switches contract the base is the new contract's own prior "
        "close (TradingView back-adjusted bars), so a roll never prints as a move - the same "
        "rule the Commodities face uses. Every change is "
        "measured on the instrument's own trading days; a session missing from the data "
        "shows as — (never a two-day move) and a row whose newest close is behind its "
        "exchange is flagged stale; `asof` on every row and `block_asof` per class give the "
        "date of the close shown. Refreshed with the nightly pipeline."
    )
    # segment the board country-first: tag every row with its region band, then
    # write region-by-region (and by class within each) so the tab can render a
    # two-tier header and filter by region/country.
    for r in rows:
        r["region"] = CLS_REGION.get(r["cls"], "Global")
    reg_ix = {c: i for i, c in enumerate(REGION_ORDER)}
    cls_ix = {c: i for i, c in enumerate(CLS_ORDER)}
    rows.sort(key=lambda r: (reg_ix.get(r["region"], 99), cls_ix.get(r["cls"], 99)))
    # Anchor as_of to the last equity session, not the last index date: crypto
    # is 24/7, so close.index[-1] runs ahead into the weekend and the Home
    # "Daily brief · as of" header would advertise a Sunday.
    # (min with the UTC date: a futures stamp on tomorrow's CME trade date must
    # not move the feed date ahead of the calendar)
    as_of = market_calendar.last_us_session(min(close.index[-1],
                                                market_calendar.today_utc()))
    # per-block freshness (2026-09-25): newest and oldest close date per class,
    # and which rows in it are behind their exchange
    block_asof = {}
    for r in rows:
        b = block_asof.setdefault(r["cls"], {"as_of": r["asof"], "oldest": r["asof"],
                                             "n": 0, "stale": []})
        b["as_of"] = max(b["as_of"], r["asof"])
        b["oldest"] = min(b["oldest"], r["asof"])
        b["n"] += 1
        if r.get("stale"):
            b["stale"].append(r["symbol"])
    common.write_json(OUT, rows, method, str(as_of.date()),
                      extra={"regime": regime, "block_asof": block_asof})

    payload = json.load(open(OUT))
    assert len(payload["rows"]) >= 18
    vix = by_sym.get("VIX", {}).get("last")
    assert vix is None or 8 <= vix <= 80
    us10 = by_sym.get("US10Y", {}).get("last")
    assert us10 is None or 1 <= us10 <= 8
    print(f"rows={len(rows)} failed={failed}")
    print("regime:", json.dumps(regime))
    print(f"runtime {time.time()-t0:.0f}s")


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--bars", type=int, default=None,
                    help="TradingView bars to re-read this run (default MACRO_TV_BARS/30); "
                         "a one-time deep re-settle uses ~820 (the store keeps 800 dates)")
    ap.add_argument("--reseed", default="",
                    help="comma list of source tickers whose whole stored history is "
                         "replaced by TradingView bars (needs --bars >= 600)")
    a = ap.parse_args()
    if a.bars is not None:
        TV_BARS = a.bars
    RESEED.update(t for t in a.reseed.split(",") if t)
    if RESEED and TV_BARS < 600:
        sys.exit("--reseed needs --bars >= 600 so the pulled window covers the store")
    main()
