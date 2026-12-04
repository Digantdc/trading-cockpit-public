"""build_country_lens.py — the Home "Today" strip, one market at a time.

WHY THIS FILE EXISTS. The Today strip on Home is sixteen cross-asset gauges read
from a US seat: SPY, VIX, the Treasury curve, credit, the dollar, oil, gold, and
five Asian index levels. It says nothing about the economy under any of those
markets, and nothing at all about Canada, Europe or Australia. The owner's ask
(2026-09-25): pick a country and have the strip explain THAT market — US, India,
Taiwan, Hong Kong, Korea and Japan on buttons, the rest behind a dropdown.

WHAT A COUNTRY LENS HOLDS. Two bands of tiles, the same tile the Global strip
uses (level, two changes, a spark, a range pin), plus a row of readout chips:
  market  — the benchmark index, its volatility (the implied index where one
            trades — VIX, India VIX, VHSI, VSTOXX, VXFXI — else 20-day realised),
            the currency against the dollar, the 2Y and 10Y sovereign yields and
            the 10Y−2Y slope. Daily bars: 1D and 1M changes, 52-week range.
  economy — the latest print of growth, prices, policy, labour, activity,
            sentiment, external and fiscal series. Periodic: the change vs the
            prior print and vs 12 months earlier, the last ~24 prints as the
            spark, the pin at the print's place in its own 10-year range.
  readout — seven templated chips (trend, vol, currency, 10Y, inflation,
            growth, policy room), each a rule on the tile fields with its
            sentence as the hover tip. There is deliberately NO aggregate
            score: the chips are descriptive reads, never summed.

ONE NUMBER, EVERY TAB. Every economy tile's level, as-of and changes are copied
from web/data/country_macro.json — the Macro tab's own row — never recomputed,
so the Home tile and the Macro › Countries cell cannot disagree
(cross-tab-alignment rule). The history store only supplies the spark and the
range pin, rescaled onto the shipped level where the fetcher converts units.

DATA. TradingView only: data/macro_history.parquet (sovereign tenors, ECONOMICS
series and — since this file — the benchmark/vol indices in LENS, refreshed
nightly by macro_history --append) plus web/data/fx.json for the currency
(the dollar cross and the Singapore-dollar cross).
Pure read, ~1s: run by build_home.py so every rebuild ladder refreshes it.
Output web/data/country_lens.json is fetched lazily, on the first country click.
"""
import json
import math
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import yield_guard

OUT = config.WEB_DATA_DIR / "country_lens.json"

VSTOXX = ("EUREX:FVS1!", "VSTOXX", "VSTOXX front-month future — euro-area implied vol")
# market -> (benchmark index, display code, label, implied-vol (symbol, code, label) or None).
# Every symbol probed on the TradingView chart socket 2026-09-25. No implied-vol
# index is served for Japan, Korea, Taiwan, Canada, Singapore, UK, Switzerland,
# the Nordics, Poland or Australia — those markets show 20-day realised vol.
LENS = {
    "US":          ("SP:SPX",         "SPX",    "S&P 500",           ("CBOE:VIX", "VIX", "CBOE VIX — S&P 500 30-day implied vol")),
    "India":       ("NSE:NIFTY",      "NIFTY",  "Nifty 50",          ("NSE:INDIAVIX", "INDIAVIX", "India VIX — Nifty 30-day implied vol")),
    "Japan":       ("TVC:NI225",      "N225",   "Nikkei 225",        None),
    "Korea":       ("KRX:KOSPI",      "KOSPI",  "KOSPI",             None),
    "Hong Kong":   ("HSI:HSI",        "HSI",    "Hang Seng",         ("HSI:VHSI", "VHSI", "HSI Volatility Index — Hang Seng 30-day implied vol")),
    "Taiwan":      ("TWSE:TAIEX",     "TAIEX",  "TAIEX",             None),
    "Canada":      ("TSX:TSX",        "TSX",    "S&P/TSX Composite", None),
    "Singapore":   ("TVC:STI",        "STI",    "Straits Times",     None),
    "UK":          ("FTSE:UKX",       "UKX",    "FTSE 100",          None),
    "Germany":     ("XETR:DAX",       "DAX",    "DAX 40",            VSTOXX),
    "France":      ("EURONEXT:PX1",   "CAC",    "CAC 40",            VSTOXX),
    "Switzerland": ("SIX:SMI",        "SMI",    "Swiss Market Index", None),
    "Netherlands": ("EURONEXT:AEX",   "AEX",    "AEX 25",            VSTOXX),
    "Italy":       ("INDEX:FTSEMIB",  "MIB",    "FTSE MIB",          VSTOXX),
    "Spain":       ("BME:IBC",        "IBEX",   "IBEX 35",           VSTOXX),
    "Sweden":      ("OMXSTO:OMXS30",  "OMXS30", "OMX Stockholm 30",  None),
    "Denmark":     ("OMXCOP:OMXC25",  "OMXC25", "OMX Copenhagen 25", None),
    "Norway":      ("OSL:OBX",        "OBX",    "Oslo OBX",          None),
    "Poland":      ("GPW:WIG20",      "WIG20",  "WIG20",             None),
    "Finland":     ("OMXHEX:OMXH25",  "OMXH25", "OMX Helsinki 25",   VSTOXX),
    "Australia":   ("ASX:XJO",        "XJO",    "S&P/ASX 200",       None),
    "China":       ("SSE:000300",     "CSI300", "CSI 300",           ("CBOE:VXFXI", "VXFXI", "CBOE China ETF (FXI) implied vol — the closest listed China vol index")),
}
# US extras: the Nasdaq 100 beside the S&P, and the dollar index as its "currency".
US_EXTRA = [("NASDAQ:NDX", "NDX", "Nasdaq 100")]
DXY = "TVC:DXY"
# The owner's home currency: every lens carries its cross beside the dollar one
# (2026-10-12). fx.json already ships the whole SGD board (SGD/xxx = xxx per SGD).
HOME_CCY = "SGD"

# Economy tiles, in reading order: (country_macro key, short code, band).
ECON_TILES = [
    ("gdp_yy",        "GDP",     "Growth"),
    ("ip_yy",         "IP",      "Growth"),
    ("retail_yy",     "Retail",  "Growth"),
    ("cpi_yy",        "CPI",     "Prices & policy"),
    ("core_cpi_yy",   "Core",    "Prices & policy"),
    ("policy",        "Policy",  "Prices & policy"),
    ("real_policy",   "Real pol", "Prices & policy"),
    ("unemp",         "Unemp",   "Labour & sentiment"),
    ("cons_conf",     "Cons",    "Labour & sentiment"),
    ("bus_conf",      "Biz",     "Labour & sentiment"),
    ("ca_gdp",        "CA/GDP",  "External & fiscal"),
    ("bot_usd_bn",    "Trade",   "External & fiscal"),
    ("fx_reserves",   "Reserves", "External & fiscal"),
    ("govt_debt_gdp", "Debt",    "External & fiscal"),
    ("budget_gdp",    "Budget",  "External & fiscal"),
]
SPARK_N = 40            # sessions on a daily spark (matches the Global gauges)
PRINTS_N = 24           # prints on a periodic spark
RANGE_YEARS = 10        # a print's range pin is against its own 10 years


def lens_symbols():
    """Every daily symbol the lens needs from the history store."""
    out = []
    for idx, _c, _l, vol in LENS.values():
        out.append(idx)
        if vol:
            out.append(vol[0])
    out += [s for s, *_ in US_EXTRA] + [DXY]
    return list(dict.fromkeys(out))


# ---------------------------------------------------------------- helpers
def _r(v, nd=2):
    if v is None:
        return None
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if (math.isnan(v) or math.isinf(v)) else round(v, nd)


def _sig(v, n=5):
    """Round to n significant figures — sparks need shape, not precision."""
    if v is None or not np.isfinite(v) or v == 0:
        return 0 if v == 0 else None
    return float(f"{v:.{n}g}")


def _spark(s, n):
    return [_sig(float(x)) for x in s.iloc[-n:].tolist()]


def _pos(v, lo, hi):
    if v is None or lo is None or hi is None or hi <= lo:
        return None
    return _r(100.0 * (v - lo) / (hi - lo), 0)


def _pct_rank(v, s):
    """Percentile of v inside s (0-100)."""
    s = s.dropna()
    if v is None or s.empty:
        return None
    return _r(100.0 * (s < v).mean(), 0)


def despike(s, thr=yield_guard.STEP):
    """Drop isolated one-session spikes (TVC:NL02Y printed 9.35% between 3.22%
    and 3.24% on 2026-09-11). The rule lives in yield_guard so the Macro tab
    and the QA gate (C17) apply the identical one."""
    return yield_guard.despike(s, thr)


def daily_tile(s, sym, code, label, kind, tip=""):
    """A daily tile from a close series. kind: 'index' (% changes), 'vol'
    (point changes), 'yield' (basis-point changes), 'fx' (% changes)."""
    if s is None:
        return None
    s = despike(s) if kind == "yield" else s.dropna()
    if len(s) < 30:
        return None
    last = float(s.iloc[-1])

    def chg(n):
        if len(s) <= n:
            return None
        p = float(s.iloc[-1 - n])
        if kind == "yield":
            return _r((last - p) * 100.0, 0)
        if kind == "vol":
            return _r(last - p, 2)
        return _r(100.0 * (last / p - 1.0), 1) if p else None

    w = s.iloc[-252:]
    ytd = s[s.index >= pd.Timestamp(year=s.index[-1].year, month=1, day=1)]
    base = s[s.index < pd.Timestamp(year=s.index[-1].year, month=1, day=1)]
    t = {
        "symbol": code, "label": label, "tv": sym, "kind": kind,
        "unit": {"yield": "bp", "vol": "pts"}.get(kind, "%"),
        "last": _r(last, 3 if kind == "yield" else 2),
        "chg1d": chg(1), "chg5d": chg(5), "chg1m": chg(21), "chg3m": chg(63),
        "rng52w": _pos(last, float(w.min()), float(w.max())),
        "asof": s.index[-1].date().isoformat(),
        "spark": _spark(s, SPARK_N),
    }
    if len(base) and kind in ("index", "fx"):
        t["ytd"] = _r(100.0 * (last / float(base.iloc[-1]) - 1.0), 1)
    elif len(base) and kind in ("yield",):
        t["ytd"] = _r((last - float(base.iloc[-1])) * 100.0, 0)
    if kind == "index" and len(s) >= 200:
        t["vs200"] = _r(100.0 * (last / float(s.iloc[-200:].mean()) - 1.0), 1)
        t["vs50"] = _r(100.0 * (last / float(s.iloc[-50:].mean()) - 1.0), 1)
    if kind == "vol":
        t["pct1y"] = _pct_rank(last, w)
    if kind == "yield":
        # A sovereign yield does not move 100bp in a session outside a crisis; a
        # step that size is the vendor re-pointing the symbol (TVC:TW02Y went
        # 1.66% → 4.50% overnight on 2026-09-24). Flag it — never silently show
        # a +300bp month as a market move.
        step = yield_guard.recent_step(s)
        if step:
            t["suspect"] = yield_guard.note(step)
    if tip:
        t["tip"] = tip
    return t


def fx_tile(r, pair, label, asof):
    """A currency tile from an fx.json row — the FX tab's own level and changes."""
    if not (r and r.get("spark")):
        return None
    return {"symbol": pair, "label": label, "tv": "FX:" + pair.replace("/", ""),
            "kind": "fx", "unit": "%", "last": r.get("last"), "chg1d": r.get("chg1d"),
            "chg5d": r.get("chg5d"), "chg1m": r.get("chg1m"), "chg3m": r.get("chg3m"),
            "ytd": r.get("ytd"), "rng52w": r.get("rng52w"), "asof": asof,
            "spark": [_sig(x) for x in r["spark"][-SPARK_N:]]}


def realised_vol(s):
    """20-session realised vol, annualised, in vol points."""
    r = np.log(s.dropna()).diff()
    return (r.rolling(20).std() * math.sqrt(252) * 100.0).dropna()


# ---------------------------------------------------------------- economy
def econ_history(store, fcm, key, iso, row):
    """The print series behind a country_macro column, on the shipped scale,
    or None. Used ONLY for the spark and the range pin."""
    spec = fcm.SERIES.get(key)
    if key == "real_policy":
        p, c = store.get(f"ECONOMICS:{iso}INTR"), store.get(f"ECONOMICS:{iso}IRYY")
        if p is None or c is None:
            return None
        p = p.resample("ME").last().ffill()
        c = c.resample("ME").last()
        return (p.reindex(c.index).ffill() - c).dropna()
    if key == "bot_usd_bn":
        h = store.get(f"ECONOMICS:{iso}BOT")
    elif spec:
        h = store.get(f"ECONOMICS:{iso}{spec['suffix']}")
        if h is not None and spec.get("derived_from_history"):
            h = fcm._z_series(h) if key in ("cons_conf", "bus_conf") else fcm._yoy_series(h)
    else:
        return None
    if h is None or len(h) < 2:
        return None
    h = h.dropna()
    lvl = row.get(key)
    # Rescale onto the shipped level where the fetcher converts units (trade
    # balance: local ccy → USD bn at today's rate). Only when the newest print is
    # the shipped one and the ratio is a clean conversion, never a sign flip.
    if key == "bot_usd_bn" and lvl not in (None, 0) and float(h.iloc[-1]) != 0:
        f = lvl / float(h.iloc[-1])
        h = h * f if f > 0 else None
    return h


def econ_tile(key, code, band, row, meta, hist):
    lvl = row.get(key)
    if lvl is None:
        return None
    m = meta.get(key, {})
    chg = row.get(f"{key}_chg") or {}
    unit = m.get("unit")
    scale, suffix, label = 1.0, "", m.get("label", key)
    if key == "fx_reserves":                          # dollars → $bn
        scale, unit, label = 1e-9, "$bn", "FX reserves ($bn)"
    t = {
        "symbol": code, "key": key, "label": label, "band": band, "kind": "print",
        "unit": unit, "cadence": m.get("cadence"), "good": m.get("good_direction"),
        "last": _r(lvl * scale, 2), "asof": row.get(f"{key}_asof"),
        # 1M on a periodic series IS the prior-print comparison (macro_history)
        "chg_prior": _r((chg.get("1M") * scale) if chg.get("1M") is not None else None, 2),
        "chg12m": _r((chg.get("12M") * scale) if chg.get("12M") is not None else None, 2),
        "verified": bool(m.get("verified")),
    }
    # A %-change series on the Macro tab (fx_reserves): the tile shows the move in
    # the level's own unit ($bn) — the same change, re-expressed — and keeps the
    # Macro tab's percent for the tip.
    if m.get("chg_unit") == "%":
        L = lvl * scale
        for hz, k in (("1M", "chg_prior"), ("12M", "chg12m")):
            p = chg.get(hz)
            t[k] = _r(L - L / (1.0 + p / 100.0), 1) if p is not None and p > -100 else None
            t[k + "_pct"] = _r(p, 2)
    if hist is not None and len(hist) >= 2:
        h = hist * scale
        t["spark"] = _spark(h, PRINTS_N)
        cut = h.index[-1] - pd.DateOffset(years=RANGE_YEARS)
        w = h[h.index >= cut]
        t["rng"] = _pos(float(h.iloc[-1]), float(w.min()), float(w.max()))
        t["rng_from"] = w.index[0].date().isoformat()
        if key == "gdp_yy":
            w5 = h[h.index >= h.index[-1] - pd.DateOffset(years=5)]
            t["med5y"] = _r(float(w5.median()), 1)
        if key == "cpi_yy" and len(h) >= 4:
            t["prior3"] = _r(float(h.iloc[-4]), 2)
    return t


# ---------------------------------------------------------------- readout
def chip(key, label, tone, value, tip):
    return {"key": key, "label": label, "tone": tone, "value": value, "tip": tip}


def readout(name, idx, vol, fx, y10, slope, e, fx_home=None):
    out = []
    if idx and idx.get("vs200") is not None:
        a, b = idx["vs200"], idx.get("vs50")
        state = "above" if a > 0 else "below"
        out.append(chip("trend", "Trend", "pos" if a > 0 else "neg",
                        f"{a:+.1f}% vs 200d",
                        f"{idx['label']} is {abs(a):.1f}% {state} its 200-day average"
                        + (f" and {abs(b):.1f}% {'above' if b > 0 else 'below'} its 50-day" if b is not None else "")
                        + f"; 1M {idx.get('chg1m') or 0:+.1f}%, YTD {idx.get('ytd') or 0:+.1f}%."))
    if vol and vol.get("pct1y") is not None:
        p = vol["pct1y"]
        word, tone = (("calm", "pos") if p < 35 else ("elevated", "neg") if p > 70 else ("normal", "neu"))
        out.append(chip("vol", "Vol", tone, f"{word} · {vol['last']:.1f}",
                        f"{vol['label']} at {vol['last']:.1f}, the {p:.0f}th percentile of its past year — {word}."))
    if fx and fx.get("chg3m") is not None:
        c = fx["chg3m"]
        if fx.get("symbol") == "DXY":
            out.append(chip("fx", "Dollar", "neu", f"DXY {c:+.1f}% 3M",
                            f"The dollar index moved {c:+.1f}% over three months (1M {fx.get('chg1m') or 0:+.1f}%)."))
        else:
            ccy = fx["symbol"].split("/")[-1]
            # USD/xxx up = the local currency weakened
            word = "weaker" if c > 0 else "stronger"
            tone = "neg" if c > 1.0 else "pos" if c < -1.0 else "neu"
            out.append(chip("fx", ccy, tone, f"{-c:+.1f}% vs USD 3M",
                            f"The {ccy} is {abs(c):.1f}% {word} against the dollar over three months "
                            f"({fx['symbol']} {c:+.1f}%). A weakening currency erodes a dollar investor's return."))
    if fx_home and fx_home.get("chg3m") is not None:
        # the same read from the owner's side: the market's currency against the SGD
        base, ccy = fx_home["symbol"].split("/")
        own = ccy if base == HOME_CCY else base           # US lens ships USD/SGD
        c = fx_home["chg3m"] if base == HOME_CCY else -fx_home["chg3m"]   # >0 = the market's currency weakened
        word = "weaker" if c > 0 else "stronger"
        tone = "neg" if c > 1.0 else "pos" if c < -1.0 else "neu"
        out.append(chip("fx_home", f"{own}/{HOME_CCY}", tone, f"{-c:+.1f}% vs {HOME_CCY} 3M",
                        f"The {own} is {abs(c):.1f}% {word} against the Singapore dollar over three months "
                        f"({fx_home['symbol']} {fx_home['chg3m']:+.1f}%). A weakening currency erodes a "
                        f"Singapore-dollar investor's return."))
    if y10 and y10.get("chg3m") is not None and not y10.get("suspect"):
        c = y10["chg3m"]
        word, tone = (("easing", "pos") if c <= -15 else ("tightening", "neg") if c >= 15 else ("flat", "neu"))
        sl = (f"; 10Y−2Y slope {slope['last'] * 100:+.0f}bp"
              if slope and slope.get("last") is not None and not slope.get("suspect") else "")
        out.append(chip("rates", "10Y", tone, f"{c:+.0f}bp 3M · {word}",
                        f"The 10-year yield is {y10['last']:.2f}%, {c:+.0f}bp over three months "
                        f"(1M {y10.get('chg1m') or 0:+.0f}bp){sl}. Falling long yields ease financial conditions."))
    cpi = e.get("cpi_yy")
    if cpi and cpi.get("chg12m") is not None:
        c = cpi["chg12m"]
        tone = "neg" if c > 0.5 else "pos" if c < -0.5 else "neu"
        word = "rising" if c > 0.5 else "cooling" if c < -0.5 else "steady"
        out.append(chip("infl", "CPI", tone, f"{cpi['last']:.1f}% · {word}",
                        f"Headline CPI {cpi['last']:.1f}% YoY ({cpi.get('asof') or '?'}), "
                        f"{c:+.1f}pp over 12 months; prior print change {cpi.get('chg_prior') or 0:+.2f}pp."))
    gdp = e.get("gdp_yy")
    if gdp and gdp.get("med5y") is not None:
        d = gdp["last"] - gdp["med5y"]
        tone = "pos" if d > 0.5 else "neg" if d < -0.5 else "neu"
        word = "above trend" if d > 0.5 else "below trend" if d < -0.5 else "at trend"
        out.append(chip("growth", "GDP", tone, f"{gdp['last']:.1f}% · {word}",
                        f"Real GDP {gdp['last']:.1f}% YoY ({gdp.get('asof') or '?'}) against a 5-year median of "
                        f"{gdp['med5y']:.1f}% — {word}."))
    rp, pol = e.get("real_policy"), e.get("policy")
    if rp and pol and cpi:
        r_, c12 = rp["last"], cpi.get("chg12m")
        r_ = 0.0 if abs(r_) < 0.05 else r_           # no "−0.0pp"
        if r_ >= 1.5 and c12 is not None and c12 <= 0:
            word, tone = "room to cut", "pos"
        elif r_ < 0 and c12 is not None and c12 > 0:
            word, tone = "behind inflation", "neg"
        elif r_ >= 1.5:
            word, tone = "restrictive", "neu"
        elif r_ < 0:
            word, tone = "accommodative", "neu"
        else:
            word, tone = "near neutral", "neu"
        out.append(chip("policy", "Policy", tone, f"real {r_:+.1f}pp · {word}",
                        f"Policy rate {pol['last']:.2f}% less CPI {cpi['last']:.1f}% = a real policy rate of "
                        f"{r_:+.1f}pp" + (f"; CPI {c12:+.1f}pp over 12 months" if c12 is not None else "")
                        + f" — {word}."))
    return out


def headline(idx):
    """A descriptive trend state for the pill — the index against its 50- and
    200-day averages. Not a regime model and not a score."""
    if not idx or idx.get("vs200") is None:
        return None
    a, b = idx["vs200"], idx.get("vs50") or 0
    if a > 0 and b > 0:
        return {"label": "uptrend", "tone": "pos"}
    if a < 0 and b < 0:
        return {"label": "downtrend", "tone": "neg"}
    return {"label": "mixed trend", "tone": "neu"}


# ---------------------------------------------------------------- build
def build():
    t0 = time.time()
    import fetch_country_macro as fcm
    import macro_history as mh
    store = mh.load_store()
    cm = json.loads((config.WEB_DATA_DIR / "country_macro.json").read_text())
    meta, rows = cm.get("series_meta", {}), cm.get("markets", {})
    try:
        fxd = json.loads((config.WEB_DATA_DIR / "fx.json").read_text())
        fx_rows, fx_asof = {r["pair"]: r for r in fxd["rows"]}, fxd.get("as_of")
    except Exception:
        fx_rows, fx_asof = {}, None

    out = {}
    for m, (isym, icode, ilab, vol) in LENS.items():
        row = rows.get(m) or {}
        iso, ccy = fcm.ISO[m]
        market, notes = [], []
        idx = daily_tile(store[isym], isym, icode, ilab, "index") if isym in store else None
        if idx:
            market.append(idx)
        else:
            notes.append(f"{isym} not in the history store")
        if m == "US":
            for s, c, l in US_EXTRA:
                if s in store:
                    t = daily_tile(store[s], s, c, l, "index")
                    if t:
                        market.append(t)
        v = None
        if vol and vol[0] in store:
            v = daily_tile(store[vol[0]], vol[0], vol[1], vol[2].split(" — ")[0], "vol", tip=vol[2])
        if v is None and isym in store:
            rv = realised_vol(store[isym])
            v = daily_tile(rv, isym, "RV20", f"{ilab} 20d realised vol", "vol",
                           tip=f"No implied-vol index trades for {m}: 20-session realised vol of the {ilab}, annualised.")
        if v:
            market.append(v)
        # currency: the dollar cross and, beside it, the Singapore-dollar cross
        fx = fx_home = None
        if m == "US":
            if DXY in store:
                fx = daily_tile(store[DXY], DXY, "DXY", "US dollar index", "fx")
            fx_home = fx_tile(fx_rows.get(f"USD/{HOME_CCY}"), f"USD/{HOME_CCY}",
                              f"{HOME_CCY} per dollar (up = {HOME_CCY} weaker)", fx_asof)
        else:
            fx = fx_tile(fx_rows.get(f"USD/{ccy}"), f"USD/{ccy}", f"{ccy} per dollar (up = {ccy} weaker)", fx_asof)
            if ccy != HOME_CCY:
                fx_home = fx_tile(fx_rows.get(f"{HOME_CCY}/{ccy}"), f"{HOME_CCY}/{ccy}",
                                  f"{ccy} per Singapore dollar (up = {ccy} weaker)", fx_asof)
        market += [t for t in (fx, fx_home) if t]
        # sovereign curve: the shortest of 2Y/1Y/3Y, the 10Y, and the slope
        short = next((t for t in ("02Y", "01Y", "03Y") if f"TVC:{iso}{t}" in store), None)
        ys = yl = slope = None
        if short:
            ys = daily_tile(store[f"TVC:{iso}{short}"], f"TVC:{iso}{short}", f"{iso}{short}",
                            f"{m} {short.lstrip('0')} yield", "yield")
        if f"TVC:{iso}10Y" in store:
            yl = daily_tile(store[f"TVC:{iso}10Y"], f"TVC:{iso}10Y", f"{iso}10Y", f"{m} 10Y yield", "yield")
        if ys and yl:
            a, b = despike(store[f"TVC:{iso}10Y"]), despike(store[f"TVC:{iso}{short}"])
            sl = (a - b.reindex(a.index)).dropna()
            slope = daily_tile(sl, f"TVC:{iso}10Y−{short}", f"10−{short[1]}", f"{m} 10Y − {short.lstrip('0')} slope",
                               "yield", tip="Positive = a normal upward-sloping curve; below zero = inverted.")
            leg = ys.get("suspect") or yl.get("suspect")
            if slope is not None and leg and not slope.get("suspect"):
                slope["suspect"] = "a leg of the slope has a " + leg
        # ONE NUMBER, EVERY TAB: the yield levels are the Macro tab's (a live scanner
        # print); the store's closes still drive the changes, spark and range pin,
        # exactly as they drive the Macro tab's Δ columns.
        for t, key in ((ys, f"c_{short}"), (yl, "c_10Y"), (slope, "slope_10_2" if short == "02Y" else None)):
            if t and key and row.get(key) is not None:
                t["last"] = _r(row[key], 3)
                t["asof"] = row.get(f"{key}_asof") or t["asof"]
            # the Macro row also judges the LIVE print against the store, which
            # this tile (built off stored closes) cannot see
            if t and key and row.get(f"{key}_suspect") and not t.get("suspect"):
                t["suspect"] = row[f"{key}_suspect"]
        market += [t for t in (ys, yl, slope) if t]

        econ, e = [], {}
        for key, code, band in ECON_TILES:
            h = econ_history(store, fcm, key, iso, row)
            t = econ_tile(key, code, band, row, meta, h)
            if t:
                econ.append(t)
                e[key] = t
        out[m] = {
            "name": m, "iso": iso, "ccy": ccy,
            "head": headline(idx),
            "readout": readout(m, idx, v, fx, yl, slope, e, fx_home),
            "market": market, "economy": econ,
        }
        if notes:
            out[m]["notes"] = notes

    doc = {
        "as_of": max((t.get("asof") or "") for mk in out.values() for t in mk["market"]) or None,
        "built_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
        "country_macro_as_of": cm.get("as_of"),
        "method": ("Daily tiles: TradingView closes from data/macro_history.parquet (benchmark index, "
                   "implied-vol index or 20-session realised vol, sovereign 2Y/10Y and slope) and fx.json "
                   "(USD cross and SGD cross). Economy tiles: level, as-of and changes copied from country_macro.json "
                   "(the Macro tab's row); the spark is the last 24 prints and the pin the print's place in "
                   "its own 10-year range. Readout chips are templated rules on those fields — descriptive, "
                   "never summed into a score."),
        "markets": out,
    }
    tmp = OUT.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(doc, separators=(",", ":"), allow_nan=False))
    os.replace(tmp, OUT)
    n = sum(len(v["market"]) + len(v["economy"]) for v in out.values())
    print(f"country_lens: {len(out)} markets, {n} tiles, {OUT.stat().st_size / 1024:.0f} KB, {time.time() - t0:.1f}s")


if __name__ == "__main__":
    build()
