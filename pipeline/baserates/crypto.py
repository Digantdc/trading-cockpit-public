"""Crypto face: pre-registered base-rate rules + shared data helpers (Macro insight layer).

Owner reading: he holds NO crypto. Every rule here ends in an equity statement:
  (a) crypto -> index timing (QQQ / IWM): pre-stated TESTS, expected NULL (the Phase-1 lane
      ran ~80 of these and found nothing; we re-measure the ones GAP_ANALYSIS §6 names);
  (b) weekend gap: a big BTC weekend move -> the Monday OPEN of the crypto-linked equities;
  (c) exposure rank: does the trailing BTC-beta ranking of the crypto-linked names hold
      over the next month (within-date cross-sectional Spearman on NON-overlapping month-ends,
      pre-registered here because the pooled-level metric failed in Phase 1 - critic A5);
  (d) context rows (DESCRIPTIVE when their CI spans 0): ETF-outflow decile, BTC < 200-day
      -> crypto-equity basket, low DVOL -> COIN drawdown.

Timing (FEED_SCHEMA "timing rules"):
  * A BTC daily bar dated D closes 00:00 UTC D+1 (20:00 ET D), after the US close ->
    signals join the NEXT US session (align_signal mode='next'); forward targets then run
    t+1..t+h from that session's close (one more session of conservatism).
  * GLASSNODE / COINMETRICS series lag by the registry's publish_lag_sessions (2).
  * Betas are CONTEMPORANEOUS co-movement, not a timing signal: the BTC leg is sampled at the
    US close (mode='same': the UTC bar dated D, 4 h after the US close). Mapping it to the next
    session (a 20 h offset) attenuates weekly betas 20-25% and flips regimes (measured
    2026-09-25: BTDR 0.93 -> 0.28, MSTR corr 0.79 -> 0.62; the IBIT-synchronous beta matches
    mode='same' within 0.03). The next-session variant is reported in the lane note only.
  * BINANCE:BTCUSDT.P_PREMIUM (and the ETH twin) are excluded everywhere: units unverified.

Nothing here touches the network, IBKR or Yahoo. measure(ctx) -> {evidence_id: evidence}.
`python3 pipeline/baserates/crypto.py` measures and writes data/insights_basetable_crypto.json
(pre-BH labels + raw p_boot, for the cross-face BH in baserates.assemble).
"""
from __future__ import annotations

import datetime as _dt
import json
import math
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_PIPE = Path(__file__).resolve().parents[1]
if str(_PIPE) not in sys.path:
    sys.path.insert(0, str(_PIPE))

import insights_lib as L  # noqa: E402
import baserates as BR  # noqa: E402

FACE = "crypto"
DATA = _PIPE.parent / "data"
PART = DATA / "insights_basetable_crypto.json"

BTC = "INDEX:BTCUSD"
QQQ = "NASDAQ:QQQ"
IWM = "AMEX:IWM"
IBIT = "NASDAQ:IBIT"
EXCLUDED = ("BINANCE:BTCUSDT.P_PREMIUM", "BINANCE:ETHUSDT.P_PREMIUM")  # units unverified (critic B11)

# Crypto-linked equities: (symbol, group, crypto-era start). Before the start date the ticker
# was a different business (SPAC shell / pre-pivot company) and is never used.
UNIVERSE = [
    ("NASDAQ:MSTR", "treasury", "2020-09-01"),   # bitcoin treasury from Aug 2020
    ("NASDAQ:COIN", "exchange", "2021-04-14"),
    ("NASDAQ:HOOD", "broker", "2021-07-29"),
    ("NYSE:CRCL", "stablecoin", "2025-06-05"),
    ("NASDAQ:GLXY", "exchange", "2025-05-16"),   # Nasdaq listing; earlier TV rows are another issuer
    ("NYSE:XYZ", "payments", "2018-01-01"),      # Block: partial link (Cash App bitcoin)
    ("NASDAQ:RIOT", "miner", "2018-01-01"),      # pivot to mining Oct 2017
    ("NASDAQ:MARA", "miner", "2018-01-01"),
    ("NASDAQ:CLSK", "miner", "2021-01-01"),      # mining from Dec 2020
    ("NASDAQ:CIFR", "miner", "2021-08-30"),      # SPAC merger closed Aug 2021
    ("NASDAQ:IREN", "miner", "2021-11-17"),
    ("NASDAQ:CORZ", "miner", "2024-01-24"),      # post-bankruptcy relisting
    ("NASDAQ:APLD", "miner", "2022-04-13"),      # Nasdaq uplisting after the pivot
    ("NASDAQ:HUT", "miner", "2021-06-15"),       # Nasdaq listing of Hut 8
    ("NASDAQ:WULF", "miner", "2021-12-13"),      # TeraWulf merger (ticker was IKONICS)
    ("NASDAQ:BTDR", "miner", "2023-04-14"),      # SPAC merger closed Apr 2023
    ("NASDAQ:BTBT", "miner", "2020-09-01"),
    ("NASDAQ:BITF", "miner", "2021-07-01"),      # not in the store yet (registry request)
]
UNI = {s: (g, st) for s, g, st in UNIVERSE}
GAP_NAMES = ["NASDAQ:COIN", "NASDAQ:RIOT", "NASDAQ:MARA", "NASDAQ:CLSK"]
GAP_CONTROLS = ["NASDAQ:MSTR", "NASDAQ:HOOD", "NASDAQ:IREN", QQQ]
GAP_START = {QQQ: "2016-01-01"}
ARM = 0.05                    # |BTC Friday UTC close -> last UTC close before Monday's open| >= 5%
BASKET = ["NASDAQ:COIN", "NASDAQ:MARA", "NASDAQ:RIOT", "NASDAQ:CLSK", "NASDAQ:MSTR"]

# Exposure-table parameters (pre-registered with the rank rule; the table uses the same numbers)
BETA_WEEKS = 52
BETA_MIN_WEEKS = 40
REGIME_BAND = 0.10            # |corr BTC - corr QQQ| < 0.10 -> "mixed" (weekly corr s.e. ~0.12 at 52 obs)
OWNER_MATERIAL_BETA = 0.30    # an owner name is listed when beta >= 0.30 AND corr >= 0.30
OWNER_MATERIAL_CORR = 0.30


def short(sym: str) -> str:
    return sym.split(":", 1)[-1]


# =============================================================== data helpers
def us_calendar(start=None) -> pd.DatetimeIndex:
    return L.series(QQQ, start=start).index


def btc_daily(start=None, final_only: bool = True) -> pd.Series:
    return L.series(BTC, start=start, final_only=final_only)


def utc_daily(sym: str, start=None) -> pd.Series:
    """A 24/7 series on a complete daily calendar (gaps <= 3 days filled)."""
    s = L.series(sym, start=start)
    if s.empty:
        return s
    return s.asfreq("D").ffill(limit=3)


# Symbols not yet in data/xasset_history.parquet (registry request pending) are read from this scratch
# pull (TV websocket, anonymous, one socket) until the store carries them.
EXTRA = DATA / "xasset_probe_import" / "crypto" / "extra_symbols.parquet"


def _extra(symbols, start=None, field: str = "close") -> pd.DataFrame:
    try:
        x = pd.read_parquet(EXTRA, columns=["symbol", "date", field])
    except Exception:
        return pd.DataFrame()
    x = x[x.symbol.isin(list(symbols))]
    if start is not None:
        x = x[x.date >= pd.Timestamp(start)]
    if x.empty:
        return pd.DataFrame()
    return x.pivot_table(index="date", columns="symbol", values=field, aggfunc="last").sort_index()


def closes_us(symbols, us_idx: pd.DatetimeIndex, start=None, field: str = "close") -> pd.DataFrame:
    """Store closes of US-listed names on the US calendar, each clipped to its crypto-era start
    (store first; the scratch EXTRA pull only for symbols the store lacks)."""
    w = L.load(list(symbols), start=start, field=field)
    miss = [x for x in symbols if x not in w.columns or w[x].notna().sum() == 0]
    if miss:
        ex = _extra(miss, start, field)
        if not ex.empty:
            w = pd.concat([w.drop(columns=[c for c in ex.columns if c in w.columns]), ex], axis=1)
    w = w.reindex(us_idx)
    for s in w.columns:
        st = UNI.get(s, (None, None))[1]
        if st:
            w.loc[w.index < pd.Timestamp(st), s] = np.nan
    return w


def btc_on_us(us_idx: pd.DatetimeIndex, btc: pd.Series | None = None, mode: str = "same") -> pd.Series:
    b = btc_daily() if btc is None else btc
    return L.align_signal(b, us_idx, mode=mode, ffill_limit=3)


def weekly_returns(s: pd.Series) -> pd.Series:
    w = s.dropna().resample("W-FRI").last()
    return w.pct_change(fill_method=None)


def beta_stats(stock: pd.Series, btc_us: pd.Series, qqq: pd.Series, end=None,
               weeks: int = BETA_WEEKS, min_weeks: int = BETA_MIN_WEEKS) -> dict | None:
    """Trailing weekly beta/corr of a stock vs BTC (sampled at the US close) and vs QQQ,
    using only data up to `end` (the last week may be partial and ends at `end`)."""
    if end is not None:
        stock, btc_us, qqq = stock.loc[:end], btc_us.loc[:end], qqq.loc[:end]
    d = pd.DataFrame({"r": weekly_returns(stock), "b": weekly_returns(btc_us), "q": weekly_returns(qqq)})
    d = d.dropna().iloc[-weeks:]
    if len(d) < min_weeks:
        return None
    vb, vq = d.b.var(), d.q.var()
    if not (vb > 0 and vq > 0):
        return None
    bb = float(np.cov(d.r, d.b)[0, 1] / vb)
    bq = float(np.cov(d.r, d.q)[0, 1] / vq)
    cb, cq = float(d.r.corr(d.b)), float(d.r.corr(d.q))
    return {"beta_btc": bb, "beta_qqq": bq, "corr_btc": cb, "corr_qqq": cq, "weeks": int(len(d)),
            "regime": regime(cb, cq)}


def regime(cb: float, cq: float, band: float = REGIME_BAND) -> str:
    if cb - cq >= band:
        return "BTC-led"
    if cq - cb >= band:
        return "QQQ-led"
    return "mixed"


def weekend_table(sym: str, btc: pd.Series, start=None) -> pd.DataFrame:
    """One row per weekend for a US-listed name, indexed by the first US session after it.
    bw  = BTC close of the UTC bar dated the last pre-weekend session (20:00 ET that day)
          -> close of the last UTC bar before the post-weekend session (00:00 UTC that day,
          20:00 ET the evening before); gap = open / previous close - 1; mc = close / previous close - 1."""
    px = L.load_long([sym], start=start, columns=("open", "close"))
    if px.empty:
        return pd.DataFrame(columns=["prev", "bw", "gap", "mc", "armed"])
    px = px.sort_values("session_date").drop_duplicates("session_date", keep="last").set_index("session_date")
    st = UNI.get(sym, (None, GAP_START.get(sym)))[1] or GAP_START.get(sym)
    rows = []
    idx = px.index
    for i in range(1, len(idx)):
        prev, cur = idx[i - 1], idx[i]
        if (cur - prev).days < 3:
            continue
        # must span a Saturday
        if not any((prev + pd.Timedelta(days=k)).weekday() == 5 for k in range(1, (cur - prev).days)):
            continue
        if st and cur < pd.Timestamp(st):
            continue
        b0, b1 = btc.get(prev), btc.get(cur - pd.Timedelta(days=1))
        pc, op, cl = px["close"].iloc[i - 1], px["open"].iloc[i], px["close"].iloc[i]
        if b0 is None or b1 is None or not (np.isfinite(b0) and np.isfinite(b1) and pc > 0 and op > 0):
            continue
        rows.append({"session": cur, "prev": prev, "bw": b1 / b0 - 1, "gap": op / pc - 1, "mc": cl / pc - 1})
    t = pd.DataFrame(rows)
    if t.empty:
        return pd.DataFrame(columns=["prev", "bw", "gap", "mc", "armed"])
    t = t.set_index("session")
    t["armed"] = t.bw.abs() >= ARM
    return t


def same_sign(a: pd.Series, b: pd.Series) -> pd.Series:
    return ((np.sign(a) == np.sign(b)) & (np.sign(a) != 0)).astype(float)


def owner_us_tickers(web_data: Path | None = None) -> dict:
    """{ticker: [sources]} for the owner's US-listed names: watchlists + stock picks + option picks.
    PRIVATE (the engine marks every derived row private:true)."""
    wd = web_data or (_PIPE.parent / "web" / "data")
    out: dict = {}

    def add(t, src):
        if not t or not isinstance(t, str):
            return
        t = t.strip().upper()
        if "." in t or ":" in t or t[:1].isdigit() or not t.replace("-", "").isalnum():
            return
        out.setdefault(t, [])
        if src not in out[t]:
            out[t].append(src)

    try:
        w = json.loads((wd / "watchlists.json").read_text())
        for k, v in (w.get("lists") or {}).items():
            for t in v:
                add(t, "watchlist")
    except Exception:
        pass
    for f, src in (("picks.json", "stock picks"), ("options_picks.json", "option picks")):
        try:
            for r in json.loads((wd / f).read_text()).get("rows", []):
                add(r.get("symbol"), src)
        except Exception:
            pass
    return out


def ohlcv_closes(tickers, start) -> pd.DataFrame:
    """Close prices of plain tickers from data/ohlcv.parquet (pyarrow filter; never the whole file)."""
    import pyarrow.dataset as ds
    p = DATA / "ohlcv.parquet"
    if not p.exists() or not tickers:
        return pd.DataFrame()
    t = ds.dataset(p).to_table(columns=["symbol", "date", "close"],
                               filter=(ds.field("symbol").isin(list(tickers)))
                               & (ds.field("date") >= pd.Timestamp(start))).to_pandas()
    if t.empty:
        return pd.DataFrame()
    return t.pivot_table(index="date", columns="symbol", values="close", aggfunc="last").sort_index()


# ================================================================== rules
_R = BR.rule
RULES = []


def _add(r):
    RULES.append(r)
    return r


# (a) crypto -> index timing: pre-stated TESTS (expected NULL)
R_CRASH_QQQ = _add(_R("cr_crash25_qqq", FACE,
    "BTC down 25% or more over 30 days (UTC closes) -> QQQ return over the next 21 US sessions vs all days since 2014.",
    {"signal": BTC, "lookback_days": 30, "thr": -0.25, "align": "next US session", "start_sig": "2014-01-01"},
    "NASDAQ:QQQ fwd 21-session return", 21))
R_CRASH_IWM = _add(_R("cr_crash25_iwm", FACE,
    "BTC down 25% or more over 30 days (UTC closes) -> IWM return over the next 21 US sessions vs all days since 2014.",
    {"signal": BTC, "lookback_days": 30, "thr": -0.25, "align": "next US session", "start_sig": "2014-01-01"},
    "AMEX:IWM fwd 21-session return", 21))
R_DOM_QQQ = _add(_R("cr_domup_totdn_qqq", FACE,
    "BTC dominance up 2 points or more over 30 days while total crypto cap is down -> QQQ next 21 sessions vs all days.",
    {"dominance": "CRYPTOCAP:BTC.D", "total": "CRYPTOCAP:TOTAL", "lookback_days": 30, "dom_pts": 2.0,
     "total_ret_lt": 0.0, "align": "next US session"},
    "NASDAQ:QQQ fwd 21-session return", 21))
R_DOM_IWM = _add(_R("cr_domup_totdn_iwm", FACE,
    "BTC dominance up 2 points or more over 30 days while total crypto cap is down -> IWM next 21 sessions vs all days.",
    {"dominance": "CRYPTOCAP:BTC.D", "total": "CRYPTOCAP:TOTAL", "lookback_days": 30, "dom_pts": 2.0,
     "total_ret_lt": 0.0, "align": "next US session"},
    "AMEX:IWM fwd 21-session return", 21))
R_USDT_QQQ = _add(_R("cr_usdt5_qqq", FACE,
    "USDT market cap (stablecoin supply) up 5% or more over 30 days -> QQQ next 21 sessions vs all days in the same era (USDT history only).",
    {"signal": "CRYPTOCAP:USDT", "lookback_days": 30, "thr": 0.05, "align": "next US session",
     "base": "same era (signal history only)"},
    "NASDAQ:QQQ fwd 21-session return", 21))
R_MVRV_LO = _add(_R("cr_mvrv_lt1_qqq", FACE,
    "BTC MVRV (market cap / realized cap) below 1.0 -> QQQ next 63 sessions vs all days since 2014.",
    {"num": "CRYPTOCAP:BTC", "den": "COINMETRICS:BTC_MARKETCAPREAL", "thr_lt": 1.0, "publish_lag_sessions": 2,
     "align": "next US session"},
    "NASDAQ:QQQ fwd 63-session return", 63))
R_MVRV_HI = _add(_R("cr_mvrv_gt3_qqq", FACE,
    "BTC MVRV above 3.0 (historically euphoric) -> QQQ next 63 sessions vs all days since 2014.",
    {"num": "CRYPTOCAP:BTC", "den": "COINMETRICS:BTC_MARKETCAPREAL", "thr_gt": 3.0, "publish_lag_sessions": 2,
     "align": "next US session"},
    "NASDAQ:QQQ fwd 63-session return", 63))
R_B200_QQQ = _add(_R("cr_below200_qqq", FACE,
    "BTC below its 200-day average (UTC closes) -> QQQ next 63 sessions vs all days since 2014.",
    {"signal": BTC, "sma_days": 200, "align": "next US session", "start_sig": "2014-01-01"},
    "NASDAQ:QQQ fwd 63-session return", 63))
R_B200_IWM = _add(_R("cr_below200_iwm", FACE,
    "BTC below its 200-day average (UTC closes) -> IWM next 63 sessions vs all days since 2014.",
    {"signal": BTC, "sma_days": 200, "align": "next US session", "start_sig": "2014-01-01"},
    "AMEX:IWM fwd 63-session return", 63))

# (d) context rows
R_B200_BASKET = _add(_R("cr_below200_basket", FACE,
    "BTC below its 200-day average -> equal-weight crypto-equity basket (COIN, MARA, RIOT, CLSK, MSTR) next 63 sessions vs all days since 2021-05.",
    {"signal": BTC, "sma_days": 200, "basket": BASKET, "align": "next US session", "start": "2021-05-01"},
    "EW crypto-equity basket fwd 63-session return", 63, role="context"))
R_ETF_COIN = _add(_R("cr_etf_outflow_coin", FACE,
    "Weekly US spot-BTC-ETF net flow (Glassnode, Sat-Fri sum) in the bottom 10% of its expanding history (26+ weeks) -> COIN next 20 sessions vs all days.",
    {"signal": "GLASSNODE:BTC_TOTAL_USSPOTETFFLOWSUSD", "week": "W-FRI sum", "pctl_le": 10, "min_weeks": 26,
     "publish_lag_sessions": 2, "align": "next US session"},
    "NASDAQ:COIN fwd 20-session return", 20, role="context"))
R_DVOL_COIN = _add(_R("cr_dvol_low_coin_dd", FACE,
    "DVOL (Deribit 30-day BTC implied vol) in the bottom 20% of its expanding history (250+ days) -> COIN worst close-to-close drawdown over the next 21 sessions vs all days.",
    {"signal": "DERIBIT:DVOL", "pctl_le": 20, "min_obs": 250, "align": "next US session"},
    "NASDAQ:COIN fwd 21-session max drawdown", 21, role="context"))

# (b) weekend gap
_WK_TXT = ("BTC moves 5% or more between the pre-weekend UTC close (20:00 ET Friday) and the last UTC close before "
           "the next US open (20:00 ET Sunday) -> {name} opens the next session on the SAME side as BTC more often "
           "than after a quiet weekend (and more than 50% of the time).")
R_WK_SIGN = {}
for s in GAP_NAMES + GAP_CONTROLS:
    nm = short(s).lower()
    R_WK_SIGN[s] = _add(_R(f"cr_wknd_open_sign_{nm}", FACE, _WK_TXT.format(name=short(s)),
                           {"btc": BTC, "arm_abs_move": ARM, "target": s, "ref": "quiet weekends (|move| < 5%)",
                            "sign_ref": 0.5, "start": UNI.get(s, (None, GAP_START.get(s)))[1] or GAP_START.get(s),
                            "control": s in GAP_CONTROLS},
                           f"{s} next-session open gap same sign as BTC weekend move", 1, metric="sign_odds"))
R_WK_SIZE = {}
for s in GAP_NAMES:
    nm = short(s).lower()
    R_WK_SIZE[s] = _add(_R(f"cr_wknd_gapsize_{nm}", FACE,
                           f"Same 5% BTC weekend trigger -> {short(s)}'s absolute open gap (|open / Friday close - 1|) is larger than after a quiet weekend.",
                           {"btc": BTC, "arm_abs_move": ARM, "target": s, "ref": "quiet weekends (|move| < 5%)",
                            "start": UNI[s][1]},
                           f"{s} |next-session open gap|", 1))
R_WK_POOL = _add(_R("cr_wknd_open_sign_pool4", FACE,
    "Same 5% BTC weekend trigger -> share of COIN, RIOT, MARA, CLSK (those listed at the time) opening on BTC's side, vs quiet weekends.",
    {"btc": BTC, "arm_abs_move": ARM, "names": GAP_NAMES, "ref": "quiet weekends (|move| < 5%)", "start": "2018-01-01"},
    "share of the four names whose next-session open gap has BTC's sign", 1))

# (c) exposure rank
R_RANK = _add(_R("cr_beta_rank_xs", FACE,
    "At each month-end since 2022, rank the crypto-linked names by trailing 52-week weekly BTC beta; the within-date "
    "Spearman correlation with their realized BTC beta over the NEXT calendar month (daily returns, the sessions after "
    "the month-end up to and including the next month-end, so windows never overlap) is positive on average and "
    "positive on more than half of the dates (Wilson), with >= 6 names per date.",
    {"universe": [s for s, _, _ in UNIVERSE], "trail_weeks": BETA_WEEKS, "min_trail_weeks": BETA_MIN_WEEKS,
     "fwd_window": "next calendar month (t+1 .. next month-end)", "min_fwd_obs": 15, "min_names": 6,
     "dates": "last US session of each month from 2022-01", "stat": "mean rho > 0 and share(rho > 0) Wilson > 0.5",
     "btc_leg": "UTC bar dated the US session (sampled 4 h after the US close)", "block_dates": 3,
     "n_episodes": "each non-overlapping month is its own episode (the statistic is not a condition)"},
    "cross-sectional Spearman(trailing beta, next-21-session beta)", 21))


# ============================================================= measurement
def _cond_us(sig_bool: pd.Series, us_idx, lag: int = 0) -> pd.Series:
    a = L.align_signal(sig_bool.astype(float), us_idx, lag_sessions=lag, mode="next", ffill_limit=0)
    return a == 1.0


def _first_valid(s: pd.Series):
    s = s.dropna()
    return None if s.empty else s.index[0]


def rank_series(us_idx, closes: pd.DataFrame, btc_us: pd.Series, qqq: pd.Series,
                start="2022-01-01", min_fwd=15, min_names=6) -> pd.DataFrame:
    """Month-end cross-sections: rho (Spearman trailing vs next-calendar-month beta), n names,
    and mae (median |next-month beta - trailing beta|, the precision of the beta as a LEVEL)."""
    us = pd.DatetimeIndex(us_idx)
    s = pd.Series(us, index=us)
    s = s[s.index >= pd.Timestamp(start)]
    me = s.groupby([s.index.year, s.index.month]).max().values
    dr = closes.pct_change(fill_method=None)
    bd = btc_us.pct_change(fill_method=None)
    out = []
    me = pd.DatetimeIndex(me)
    for j, t in enumerate(me[:-1]):
        i, i2 = us.get_loc(t), us.get_loc(me[j + 1])
        if me[j + 1] == us[-1]:
            continue  # the next month may not be finished yet (conservative: wait for the next run)
        fw = us[i + 1:i2 + 1]
        tb, fb = {}, {}
        for sym in closes.columns:
            st = UNI.get(sym, (None, None))[1]
            if st and pd.Timestamp(st) > t - pd.Timedelta(weeks=BETA_WEEKS):
                continue
            bs = beta_stats(closes[sym], btc_us, qqq, end=t)
            if bs is None:
                continue
            d = pd.DataFrame({"r": dr[sym].reindex(fw), "b": bd.reindex(fw)}).dropna()
            if len(d) < min_fwd or not d.b.var() > 0:
                continue
            tb[sym] = bs["beta_btc"]
            fb[sym] = float(np.cov(d.r, d.b)[0, 1] / d.b.var())
        if len(tb) >= min_names:
            a = pd.Series(tb)
            b = pd.Series(fb)[a.index]
            out.append({"date": t, "rho": float(a.rank().corr(b.rank())), "n": len(a),
                        "mae": float((b - a).abs().median())})
    return pd.DataFrame(out).set_index("date") if out else pd.DataFrame(columns=["rho", "n"])


def mean_evidence(r: dict, y: pd.Series, block: int = 3, measured_at: str | None = None) -> dict:
    """Evidence for 'mean of y > 0' on NON-overlapping dates (circular block bootstrap of the
    mean, block `block` dates; Wilson on the share of dates with y > 0 vs 50%)."""
    st = BR.check_rule(r)
    y = y.dropna().sort_index()
    v = y.to_numpy(float)
    n = len(v)
    rng = np.random.default_rng(L.SEED)
    d = np.full(L.N_BOOT, np.nan)
    if n >= 5:
        nb = n // block + 1
        ar = np.arange(block)
        for i in range(L.N_BOOT):
            idx = ((rng.integers(0, n, nb)[:, None] + ar).ravel()[:n]) % n
            d[i] = v[idx].mean()
    d = d[~np.isnan(d)]
    ok = d.size >= 50
    ci = [L._f(x) for x in np.quantile(d, [0.025, 0.975])] if ok else None
    ci90 = [L._f(x) for x in np.quantile(d, [0.05, 0.95])] if ok else None
    p = L._f(max(min(1.0, 2 * min((d <= 0).mean(), (d >= 0).mean())), 1.0 / d.size)) if ok else None
    ci_no = L.iid_bootstrap_diff(v, np.zeros(max(n, 1))) if n >= 5 else (None, None)
    mid = n // 2
    h = [L._f(v[:mid].mean()) if mid >= 3 else None, L._f(v[mid:].mean()) if n - mid >= 3 else None]
    k = float((v > 0).sum())
    w = L.wilson(k, n) if n else (None, None)
    sig = L._f(v.std(ddof=1)) if n > 1 else None
    mean = L._f(v.mean()) if n else None
    ev = {
        "rule": r["text"], "rule_id": r["id"], "rule_hash": BR.hash_rule(r), "target": r["target"],
        "horizon": int(r["horizon"]), "n": int(n), "n_eff": int(n), "n_episodes": int(n),
        "hit": L._f((v > 0).mean()) if n else None, "median": L._f(np.median(v)) if n else None,
        "mean": mean, "base": 0.0, "base_raw": 0.0, "diff": mean, "ci": ci, "ci_level": L.CI_LEVEL,
        "ci90": ci90, "ci_nonoverlap": list(ci_no) if ci_no[0] is not None else None,
        "method": (f"mean over non-overlapping month-end dates; circular block bootstrap of the mean (block {block} dates, "
                   f"{L.N_BOOT} draws, seed {L.SEED}); n_eff = n_episodes = dates (each month is its own window)"),
        "metric": "mean_diff", "p_boot": p, "split_half": h, "q_bh": None,
        "span": [str(y.index.min().date()), str(y.index.max().date())] if n else None,
        "sigma_target": sig, "material": L.materiality(mean, sig), "role": r["role"],
        "post_hoc": bool(r.get("post_hoc")) or st == "changed",
        "measured_at": measured_at or _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "wilson": [L._f(w[0]), L._f(w[1])] if n else None, "wilson_ref": 0.5,
        "face": FACE, "ledger": st,
    }
    ev["label"], ev["reasons"] = L.label(ev, None, with_reasons=True)
    return ev


def measure(ctx: dict | None = None) -> dict:
    ctx = dict(ctx or {})
    ma = ctx.get("measured_at") or _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out = {}

    def put(r, y, cond, **kw):
        ev = BR.measure_rule(r, y, cond, measured_at=ma, **kw)
        out[r["id"]] = L.public_evidence(ev)

    q = L.series(QQQ)
    iwm = L.series(IWM)
    us = q.index
    btc = utc_daily(BTC)
    y21q, y63q = L.fwd_return(q, 21), L.fwd_return(q, 63)
    iwm_us = iwm.reindex(us)
    y21i, y63i = L.fwd_return(iwm_us, 21), L.fwd_return(iwm_us, 63)

    # (a) timing tests
    r30 = btc.pct_change(30, fill_method=None)
    crash = _cond_us(r30 <= -0.25, us)
    st = max(_first_valid(r30), pd.Timestamp("2014-01-01"))
    put(R_CRASH_QQQ, y21q, crash, start=st)
    put(R_CRASH_IWM, y21i, crash, start=st)

    dom = utc_daily("CRYPTOCAP:BTC.D")
    tot = utc_daily("CRYPTOCAP:TOTAL")
    dsig = ((dom - dom.shift(30)) >= 2.0) & (tot.pct_change(30, fill_method=None) < 0)
    dsig = dsig[(dom - dom.shift(30)).notna() & tot.pct_change(30, fill_method=None).notna()]
    dc = _cond_us(dsig, us)
    st = _first_valid(dsig)
    put(R_DOM_QQQ, y21q, dc, start=st)
    put(R_DOM_IWM, y21i, dc, start=st)

    usdt = utc_daily("CRYPTOCAP:USDT")
    ug = usdt.pct_change(30, fill_method=None)
    put(R_USDT_QQQ, y21q, _cond_us((ug >= 0.05)[ug.notna()], us), start=_first_valid(ug))

    mcap = utc_daily("CRYPTOCAP:BTC")
    rc = utc_daily("COINMETRICS:BTC_MARKETCAPREAL")
    mvrv = (mcap / rc).dropna()
    st = _first_valid(mvrv)
    put(R_MVRV_LO, y63q, _cond_us(mvrv < 1.0, us, lag=2), start=st)
    put(R_MVRV_HI, y63q, _cond_us(mvrv > 3.0, us, lag=2), start=st)

    sma = btc.rolling(200, min_periods=200).mean()
    below = (btc < sma)[sma.notna()]
    bc = _cond_us(below, us)
    st = max(_first_valid(sma), pd.Timestamp("2014-01-01"))
    put(R_B200_QQQ, y63q, bc, start=st)
    put(R_B200_IWM, y63i, bc, start=st)

    # (d) context
    cl = closes_us(BASKET, us, start="2021-01-01")
    br = cl.pct_change(fill_method=None).loc["2021-05-01":]
    basket = (1 + br.mean(axis=1, skipna=True).fillna(0)).cumprod()
    put(R_B200_BASKET, L.fwd_return(basket, 63), bc, start="2021-05-01")

    coin = closes_us(["NASDAQ:COIN"], us)["NASDAQ:COIN"].dropna()
    flows = L.series("GLASSNODE:BTC_TOTAL_USSPOTETFFLOWSUSD")
    wk = flows.resample("W-FRI").sum(min_count=1).dropna()
    wp = wk.expanding(min_periods=26).apply(lambda x: (x <= x[-1]).mean() * 100.0, raw=True)
    etf = _cond_us((wp <= 10)[wp.notna()], coin.index, lag=2)
    put(R_ETF_COIN, L.fwd_return(coin, 20), etf, start=_first_valid(wp))

    dv = L.series("DERIBIT:DVOL")
    dp = L.rolling_pctl(dv, window=None, min_periods=250)
    dc2 = _cond_us((dp <= 20)[dp.notna()], coin.index)
    put(R_DVOL_COIN, L.fwd_max_drawdown(coin, 21), dc2, start=_first_valid(dp))

    # (b) weekend gap
    btc_raw = btc_daily()
    tabs = {s: weekend_table(s, btc_raw) for s in GAP_NAMES + GAP_CONTROLS}
    for s, t in tabs.items():
        if t.empty:
            continue
        y = same_sign(t.gap, t.bw)
        put(R_WK_SIGN[s], y, t.armed, ref=~t.armed, block=1, sign_ref=0.5)
        if s in R_WK_SIZE:
            put(R_WK_SIZE[s], t.gap.abs(), t.armed, ref=~t.armed, block=1)
    pool = pd.concat({s: same_sign(tabs[s].gap, tabs[s].bw) for s in GAP_NAMES if not tabs[s].empty}, axis=1)
    arm = pd.concat({s: tabs[s].armed for s in GAP_NAMES if not tabs[s].empty}, axis=1).any(axis=1)
    yp = pool.mean(axis=1).loc["2018-01-01":]
    put(R_WK_POOL, yp, arm.reindex(yp.index), ref=~arm.reindex(yp.index).astype(bool), block=1)

    # (c) exposure rank
    syms = [s for s, _, _ in UNIVERSE]
    cl = closes_us(syms, us, start="2019-01-01")
    cl = cl.loc[:, cl.notna().any()]
    bu = btc_on_us(us, btc_raw, mode="same")
    rs = rank_series(us, cl, bu, q)
    ev = mean_evidence(R_RANK, rs["rho"] if not rs.empty else pd.Series(dtype=float), block=3, measured_at=ma)
    ev["names_per_date"] = [int(rs["n"].min()), int(rs["n"].max())] if not rs.empty else None
    # context (not part of the test): how precise is a beta as a LEVEL? median |next-month - trailing|
    ev["level_mae_median"] = L._f(rs["mae"].median()) if not rs.empty else None
    out[R_RANK["id"]] = ev
    return out


def write_part(evs: dict, path: Path = PART, measured_at: str | None = None) -> Path:
    part = {"schema": 1, "face": FACE,
            "measured_at": measured_at or _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "note": "Pre-BH labels (q_bh null) with raw p_boot; baserates.assemble applies BH across every face.",
            "rules": {r["id"]: {"text": r["text"], "params": r["params"], "hash": BR.hash_rule(r)} for r in RULES},
            "evidence": {k: L.public_evidence(v) for k, v in sorted(evs.items())}}
    tmp = Path(path).with_name(Path(path).name + ".tmp")
    tmp.write_text(json.dumps(part, indent=1, sort_keys=True, default=str))
    os.replace(tmp, path)
    return Path(path)


def main() -> int:
    ma = _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    evs = measure({"measured_at": ma})
    write_part(evs, measured_at=ma)
    for k, e in sorted(evs.items()):
        ci = e.get("ci")
        print(f"{k:28s} {e['label']:12s} n={e['n']} n_eff={e['n_eff']} ep={e['n_episodes']} diff={e['diff']} "
              f"ci={ci} halves={e['split_half']} p={e.get('p_boot')}")
    print(f"wrote {PART} ({len(evs)} rows)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
