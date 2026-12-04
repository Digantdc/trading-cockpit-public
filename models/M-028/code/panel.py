#!/usr/bin/env python3
"""M-028 panel: USD composites, monthly rebalance calendar, features and targets (SPEC.md; choices in E002).

Read-only, no network. History comes from the deep pull (models/M-028/data/deep_phase*.parquet); the latest bars come
from the live stores (data/xasset_history.parquet final bars, data/macro_history.parquet, data/fx_series.parquet).
On a shared (symbol, date) the live store wins. A leg whose deep series stops before the latest US session is
chain-linked to its live twin (scoring only; the tail length is reported per market).

  python3 models/M-028/code/panel.py [--out models/M-028/artifacts/panel.parquet] [--coverage]

Panel row = (rebalance date t, market): USD composite level, features known at t, targets y63/y126
(USD return minus the back-drifted cap-weighted world return over the next 63/126 US sessions).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
MODEL = HERE.parent
DASH = HERE.parents[2]
DATA = DASH / "data"
WEB = DASH / "web" / "data"
DEEP = tuple(sorted((MODEL / "data").glob("deep_phase*.parquet")))
sys.path.insert(0, str(HERE))
import universe as U  # noqa: E402

HORIZONS = (63, 126)
STALE_PX = 14            # calendar days: latest close at or before the date, else missing
CPI_LAG, TOT_LAG, ECO_FRESH = 45, 75, 120
POL_MAX_AGE = 200
MIN_YEARS, HOLE_DAYS = 15.0, 31
TOT_MAX_SPACING = 92
WINSOR = 3.0
SPX = "TVC:SPX"
CAP_REF = pd.Timestamp("2026-10-16")      # world_cap.json as_of (cap weights are back-drifted from here)

# Composite candidates in preference order (SPEC rule; alternates pulled for the gate, E002).
IDX = dict(U.IDX)
IDX["Germany"] = ["XETR:DAXK", "XETR:DAX"]
IDX["Denmark"] = ["OMXCOP:OMXC25", "OMXCOP:OMXCPI", "OMXCOP:OMXC20"]
IDX["Finland"] = ["OMXHEX:OMXH25", "OMXHEX:OMXHPI"]
TOTAL_RETURN = set(U.TOTAL_RETURN)
EURO = {"Germany", "France", "Netherlands", "Italy", "Spain", "Finland"}
EUR_POL = "ECONOMICS:EUINTR"
US2Y, US_POL = "TVC:US02Y", "ECONOMICS:USINTR"
CPI_SYM = {m["market"]: [c for c in m["cpi"] if c.endswith("IRYY")] for m in U.MARKETS}   # INCPI is a level
# Live twins used only for the tail after a deep-only series ends.
IDX_TWIN = {"XETR:DAXK": "XETR:DAX", "OMXCOP:OMXCPI": "OMXCOP:OMXC25", "OMXCOP:OMXC20": "OMXCOP:OMXC25",
            "OMXHEX:OMXHPI": "OMXHEX:OMXH25"}
ETF_TWIN = {"CBOE:ENOR": "OSL:OBX", "CBOE:EDEN": "OMXCOP:OMXC25", "CBOE:EFNL": "OMXHEX:OMXH25"}
FEATURES = ("mom12_1", "mom6_1", "carry", "real", "slope", "tot")
MKT = {m["market"]: m for m in U.MARKETS}


# ------------------------------------------------------------------ loading
def needed_symbols() -> set:
    s = {SPX, US2Y, US_POL, EUR_POL, "TVC:US10Y"}
    for m in U.MARKETS:
        s |= set(IDX[m["market"]]) | {c[0] for c in m["fx"]} | {m["etf"]} | set(m["etf_alt"])
        s |= set(m["y2"]) | set(m["y10"]) | set(m["cpi"]) | set(m["pol"]) | set(m["tot"])
    s |= set(IDX_TWIN.values()) | set(ETF_TWIN.values())
    s |= {"TVC:DE02Y"}
    return s


def _norm(df: pd.DataFrame, store: str) -> pd.DataFrame:
    dcol = "session_date" if "session_date" in df.columns else "date"
    vcol = "close" if "close" in df.columns else "value"
    out = pd.DataFrame({"symbol": df["symbol"].astype(str).values,
                        "date": pd.to_datetime(df[dcol]).dt.normalize().values,
                        "close": pd.to_numeric(df[vcol], errors="coerce").values})
    out["store"] = store
    return out.dropna(subset=["close"])


def load_long(symbols=None, deep=DEEP, data_dir: Path = DATA) -> pd.DataFrame:
    """Long [symbol, date, close, store]; deep first, live stores after (live wins on a shared symbol-date)."""
    symbols = set(symbols) if symbols is not None else needed_symbols()
    frames = []
    for p in deep:
        d = pd.read_parquet(p)
        frames.append(_norm(d[d["symbol"].isin(symbols)], "deep"))
    p = data_dir / "macro_history.parquet"
    if p.exists():
        d = pd.read_parquet(p, columns=["symbol", "date", "close"])
        frames.append(_norm(d[d["symbol"].isin(symbols)], "macro"))
    p = data_dir / "xasset_history.parquet"
    if p.exists():
        import pyarrow.dataset as ds
        t = ds.dataset(str(p)).to_table(columns=["symbol", "session_date", "close", "final"],
                                         filter=ds.field("symbol").isin(sorted(symbols)))
        d = t.to_pandas()
        d = d[d["final"].fillna(True).astype(bool)]
        frames.append(_norm(d, "xasset"))
    p = data_dir / "fx_series.parquet"
    if p.exists():
        d = pd.read_parquet(p, columns=["symbol", "date", "value"])
        d["symbol"] = "FXS:" + d["symbol"].astype(str)
        frames.append(_norm(d[d["symbol"].isin(symbols)], "fx_series"))
    if not frames:
        return pd.DataFrame(columns=["symbol", "date", "close", "store"])
    out = pd.concat(frames, ignore_index=True)
    return out.drop_duplicates(["symbol", "date"], keep="last").sort_values(["symbol", "date"], ignore_index=True)


def series_map(long: pd.DataFrame) -> dict:
    return {s: g.set_index("date")["close"].astype(float) for s, g in long.groupby("symbol")}


# ------------------------------------------------------------------ primitives
def asof(s: pd.Series | None, dates, tol_days: int | None = STALE_PX, strict: bool = False) -> np.ndarray:
    """Latest value at or before each date (strictly before if strict), NaN if older than tol_days."""
    dates = pd.DatetimeIndex(dates)
    if s is None or len(s) == 0:
        return np.full(len(dates), np.nan)
    s = s[~s.index.duplicated(keep="last")].sort_index()
    idx = s.index.values
    pos = np.searchsorted(idx, dates.values, side="left" if strict else "right") - 1
    ok = pos >= 0
    out = np.full(len(dates), np.nan)
    out[ok] = s.values[pos[ok]]
    if tol_days is not None:
        age = np.full(len(dates), np.inf)
        age[ok] = (dates.values[ok] - idx[pos[ok]]).astype("timedelta64[D]").astype(float)
        out[age > tol_days] = np.nan
    return out


def chain(primary: pd.Series | None, twin: pd.Series | None, tol_days: int = STALE_PX):
    """Extend primary after its last date with twin returns; returns (series, n_tail_bars)."""
    if primary is None or len(primary) == 0 or twin is None or len(twin) == 0:
        return primary, 0
    last = primary.index[-1]
    after = twin[twin.index > last]
    base = twin[twin.index <= last]
    if after.empty or base.empty or (last - base.index[-1]).days > tol_days:
        return primary, 0
    tail = float(primary.iloc[-1]) * after / float(base.iloc[-1])
    return pd.concat([primary, tail]), int(len(after))


def contiguous_start(dates, hole_days: int = HOLE_DAYS):
    d = pd.DatetimeIndex(sorted(set(pd.DatetimeIndex(dates))))
    if len(d) == 0:
        return None
    gaps = np.diff(d.values).astype("timedelta64[D]").astype(int)
    big = np.where(gaps > hole_days)[0]
    return d[big[-1] + 1] if len(big) else d[0]


def span_years(a_dates, b_dates=None) -> float:
    if a_dates is None or len(a_dates) == 0:
        return 0.0
    s, e = contiguous_start(a_dates), pd.DatetimeIndex(a_dates).max()
    if b_dates is not None:
        if len(b_dates) == 0:
            return 0.0
        s, e = max(s, contiguous_start(b_dates)), min(e, pd.DatetimeIndex(b_dates).max())
    return 0.0 if e <= s else (e - s).days / 365.25


def usd_per_ccy(x: pd.Series, orient: str) -> pd.Series:
    return x if orient == "usd_per_ccy" else 1.0 / x


# ------------------------------------------------------------------ composites
def fx_leg(market: str, S: dict, live_tail: bool = True):
    """(symbol, USD-per-unit series, tail bars) from the first FX_IDC pair; tail from engine_fx's FXS series."""
    m = MKT[market]
    if not m["fx"]:
        return None, None, 0
    sym, orient = next(c for c in m["fx"] if c[0].startswith("FX_IDC:"))
    x = S.get(sym)
    if x is None:
        return sym, None, 0
    x = usd_per_ccy(x, orient)
    n = 0
    if live_tail:
        tw = next((c for c in m["fx"] if c[0].startswith("FXS:")), None)
        if tw and tw[0] in S:
            x, n = chain(x, usd_per_ccy(S[tw[0]], tw[1]))
    return sym, x, n


def choose_composite(market: str, S: dict) -> dict:
    """SPEC rule: first local PRICE index with a usable span >= 15 y (index x FX), else the iShares ETF."""
    m = MKT[market]
    fsym, fx, _ = fx_leg(market, S, live_tail=False)
    fx_dates = None if not m["fx"] else (fx.index if fx is not None else pd.DatetimeIndex([]))
    tried = []
    for sym in IDX[market]:
        s = S.get(sym)
        if s is None:
            tried.append((sym, None, "missing"))
            continue
        y = span_years(s.index, fx_dates)
        tried.append((sym, round(y, 1), "total-return" if sym in TOTAL_RETURN else "price"))
        if sym not in TOTAL_RETURN and y >= MIN_YEARS:
            return {"market": market, "kind": "index", "symbol": sym, "fx": fsym, "span_years": round(y, 1),
                    "tried": tried}
    for e in [m["etf"]] + m["etf_alt"]:
        if e in S:
            return {"market": market, "kind": "etf", "symbol": e, "fx": None,
                    "span_years": round(span_years(S[e].index), 1), "tried": tried}
    best = max((t for t in tried if t[1]), key=lambda t: t[1], default=None)
    if best is None:
        return {"market": market, "kind": "none", "symbol": None, "fx": fsym, "span_years": 0.0, "tried": tried}
    return {"market": market, "kind": "index", "symbol": best[0], "fx": fsym, "span_years": best[1],
            "tried": tried, "flag": "short or total-return fallback"}


def composite_usd(choice: dict, S: dict, live_tail: bool = True):
    """USD composite on the composite's own dates, from the start of its last hole-free stretch."""
    mk = choice["market"]
    sym = choice["symbol"]
    if sym is None or sym not in S:
        return None, {"tail_idx": 0, "tail_fx": 0}
    px = S[sym]
    n_idx = n_fx = 0
    if choice["kind"] == "etf":
        if live_tail and sym in ETF_TWIN and ETF_TWIN[sym] in S:
            tw = S[ETF_TWIN[sym]]
            _, fx, _ = fx_leg(mk, S, live_tail=True)
            if fx is not None:
                tw_usd = pd.Series(tw.values * asof(fx, tw.index), index=tw.index).dropna()
                px, n_idx = chain(px, tw_usd)
        start = contiguous_start(px.index)
        return px[px.index >= start], {"tail_idx": n_idx, "tail_fx": 0}
    if live_tail and sym in IDX_TWIN and IDX_TWIN[sym] in S:
        px, n_idx = chain(px, S[IDX_TWIN[sym]])
    if not MKT[mk]["fx"]:
        start = contiguous_start(px.index)
        return px[px.index >= start], {"tail_idx": n_idx, "tail_fx": 0}
    _, fx, n_fx = fx_leg(mk, S, live_tail=live_tail)
    if fx is None:
        return None, {"tail_idx": n_idx, "tail_fx": 0}
    start = max(contiguous_start(px.index), contiguous_start(fx.index))
    usd = pd.Series(px.values * asof(fx, px.index), index=px.index).dropna()
    return usd[usd.index >= start], {"tail_idx": n_idx, "tail_fx": n_fx}


# ------------------------------------------------------------------ calendar
def us_sessions(S: dict) -> pd.DatetimeIndex:
    return pd.DatetimeIndex(sorted(S[SPX].index.unique()))


def rebalance_dates(sessions: pd.DatetimeIndex) -> pd.DatetimeIndex:
    """Last US session of each calendar month; the newest month only if its last weekday has closed."""
    s = pd.Series(sessions, index=sessions)
    me = s.groupby(sessions.to_period("M")).max()
    last = sessions[-1]
    if last < (last + pd.offsets.BMonthEnd(0)).normalize():
        me = me[me.index != last.to_period("M")]
    return pd.DatetimeIndex(me.values)


# ------------------------------------------------------------------ features
def deepest(cands, S):
    best, bs = None, None
    for c in cands:
        if c in S:
            cs = contiguous_start(S[c].index)
            if best is None or cs < bs:
                best, bs = c, cs
    return best


def carry_2y_symbol(market: str, S: dict):
    if market in EURO:
        return "TVC:DE02Y"
    if market == "US":
        return US2Y
    return deepest(MKT[market]["y2"], S)


def eco_asof(s: pd.Series | None, dates, lag: int, fresh: int = ECO_FRESH) -> np.ndarray:
    """ECONOMICS print with reference date <= t - lag days and no older than lag + fresh days."""
    shifted = pd.DatetimeIndex(dates) - pd.Timedelta(days=lag)
    return asof(s, shifted, tol_days=fresh)


def tot_symbol(market: str, S: dict):
    sym = MKT[market]["tot"][0]
    s = S.get(sym)
    if s is None or len(s) < 6:
        return None
    sp = float(np.median(np.diff(s.index.values).astype("timedelta64[D]").astype(int)))
    return sym if sp <= TOT_MAX_SPACING else None


def build_panel(S: dict, choices: dict | None = None, live_tail: bool = True, caps: dict | None = None):
    """Long panel (date, market) with composites, features and targets; plus meta."""
    sessions = us_sessions(S)
    reb = rebalance_dates(sessions)
    pos = {d: i for i, d in enumerate(sessions)}
    ti = np.array([pos[d] for d in reb])
    nS = len(sessions)

    def sess(off):
        k = ti + off
        out = pd.DatetimeIndex([sessions[j] if 0 <= j < nS else pd.NaT for j in k])
        return out

    s_m21, s_m252, s_m126, s_m1 = sess(-21), sess(-252), sess(-126), sess(-1)
    s_h = {h: sess(h) for h in HORIZONS}
    choices = choices or {m: choose_composite(m, S) for m in U.MARKET_NAMES}
    us2 = S.get(US2Y)
    uspol = S.get(US_POL)
    rows, meta = [], {"composites": {}, "series": {}}
    for mk in U.MARKET_NAMES:
        ch = choices[mk]
        P, tails = composite_usd(ch, S, live_tail=live_tail)
        meta["composites"][mk] = {**{k: v for k, v in ch.items() if k != "tried"}, "tried": ch["tried"], **tails,
                                  "first": None if P is None else str(P.index[0].date()),
                                  "last": None if P is None else str(P.index[-1].date())}
        if P is None or P.empty:
            continue

        p_t = _px_nat(P, reb)
        p_21, p_252, p_126 = _px_nat(P, s_m21), _px_nat(P, s_m252), _px_nat(P, s_m126)
        r = {h: _px_nat(P, s_h[h]) / p_t - 1.0 for h in HORIZONS}
        y2sym = carry_2y_symbol(mk, S)
        y10sym = MKT[mk]["y10"][0] if mk != "US" else "TVC:US10Y"
        polsym = EUR_POL if mk in EURO else MKT[mk]["pol"][0]
        cpisym = next((c for c in CPI_SYM[mk] if c in S), None)
        totsym = tot_symbol(mk, S)
        y2 = _px_nat(S.get(y2sym), s_m1)
        us2v = _px_nat(us2, s_m1)
        y10 = _px_nat(S.get(y10sym), s_m1)
        pol = asof(S.get(polsym), reb, tol_days=POL_MAX_AGE, strict=True)
        upol = asof(uspol, reb, tol_days=POL_MAX_AGE, strict=True)
        cpi = eco_asof(S.get(cpisym), reb, CPI_LAG) if cpisym else np.full(len(reb), np.nan)
        if totsym:
            t0 = eco_asof(S[totsym], reb, TOT_LAG)
            t1 = eco_asof(S[totsym], reb - pd.Timedelta(days=182), TOT_LAG)
            tot = np.log(t0) - np.log(t1)
        else:
            tot = np.full(len(reb), np.nan)
        c2 = y2 - us2v
        cp = pol - upol
        carry = np.where(np.isfinite(c2), c2, cp)
        csrc = np.where(np.isfinite(c2), "2y", np.where(np.isfinite(cp), "pol", ""))
        meta["series"][mk] = {"y2": y2sym, "y10": y10sym, "pol": polsym, "cpi": cpisym, "tot": totsym}
        df = pd.DataFrame({
            "date": reb, "market": mk, "P": p_t,
            "mom12_1": p_21 / p_252 - 1.0, "mom6_1": p_21 / p_126 - 1.0,
            "carry": carry, "carry_src": csrc, "real": pol - cpi, "slope": y10 - y2, "tot": tot,
            **{f"r{h}": r[h] for h in HORIZONS},
            "p_ref": float(asof(P, [CAP_REF], tol_days=None)[0]),
        })
        rows.append(df)
    panel = pd.concat(rows, ignore_index=True)
    panel = add_world(panel, caps)
    meta["sessions"] = {"first": str(sessions[0].date()), "last": str(sessions[-1].date()), "n": int(nS)}
    meta["rebalance"] = {"first": str(reb[0].date()), "last": str(reb[-1].date()), "n": int(len(reb))}
    return panel, meta


def _px_nat(s: pd.Series | None, dates: pd.DatetimeIndex) -> np.ndarray:
    out = np.full(len(dates), np.nan)
    if s is None:
        return out
    ok = ~pd.isna(dates)
    if ok.any():
        out[ok] = asof(s, pd.DatetimeIndex(dates[ok]))
    return out


def world_caps(path: Path = WEB / "world_cap.json") -> dict:
    try:
        w = json.loads(path.read_text())
        return {k: float(v.get("cap_usd") or 0.0) for k, v in w.get("by_exchange", {}).items()}
    except Exception:
        return {}


def add_world(panel: pd.DataFrame, caps: dict | None = None) -> pd.DataFrame:
    """Population flag, back-drifted cap weights and y = r - R_W per horizon (R_W over the evaluation set)."""
    caps = world_caps() if caps is None else caps
    panel = panel.copy()
    panel["in_pop"] = np.isfinite(panel["mom12_1"]) & np.isfinite(panel["P"])
    cap = panel["market"].map(caps).astype(float)
    raw = cap * panel["P"] / panel["p_ref"]
    for h in HORIZONS:
        ok = panel["in_pop"] & np.isfinite(panel[f"r{h}"]) & np.isfinite(raw)
        w = raw.where(ok)
        wsum = w.groupby(panel["date"]).transform("sum")
        rw = (w / wsum * panel[f"r{h}"]).groupby(panel["date"]).transform("sum")
        okr = panel["in_pop"] & np.isfinite(panel[f"r{h}"])
        rw_eq = panel[f"r{h}"].where(okr).groupby(panel["date"]).transform("mean")   # no cap data -> equal weight
        rw = rw.where(wsum > 0, rw_eq)
        panel[f"rw{h}"] = rw
        panel[f"y{h}"] = (panel[f"r{h}"] - rw).where(panel["in_pop"] & np.isfinite(panel[f"r{h}"]))
    panel["w_world"] = (raw.where(panel["in_pop"]) /
                        raw.where(panel["in_pop"]).groupby(panel["date"]).transform("sum"))
    return panel


# ------------------------------------------------------------------ cross-sectional transforms
def zscore(panel: pd.DataFrame, col: str, pop_col: str = "in_pop") -> pd.Series:
    """Per-date z over the population, winsorised +-WINSOR, missing -> 0 (population rows only)."""
    x = panel[col].where(panel[pop_col])
    g = x.groupby(panel["date"])
    z = (x - g.transform("mean")) / g.transform("std", ddof=0)
    z = z.clip(-WINSOR, WINSOR)
    return z.where(np.isfinite(z), 0.0).where(panel[pop_col])


def file_sha(p: Path, n: int = 16) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()[:n]


def data_stamp() -> dict:
    out = {}
    for p in list(DEEP) + [DATA / "xasset_history.parquet", DATA / "macro_history.parquet",
                           DATA / "fx_series.parquet", WEB / "world_cap.json"]:
        if p.exists():
            st = p.stat()
            out[str(p.relative_to(DASH))] = {"bytes": st.st_size,
                                             "mtime": pd.Timestamp(st.st_mtime, unit="s").isoformat()[:19],
                                             **({"sha256_16": file_sha(p)} if p.suffix == ".parquet" and "deep" in p.name else {})}
    return out


def coverage(panel: pd.DataFrame) -> pd.DataFrame:
    g = panel.groupby("date")
    return pd.DataFrame({"n_pop": g["in_pop"].sum(),
                         **{f"n_y{h}": g[f"y{h}"].apply(lambda s: int(np.isfinite(s).sum())) for h in HORIZONS},
                         **{f"n_{f}": g[f].apply(lambda s: int(np.isfinite(s).sum())) for f in FEATURES}})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(MODEL / "artifacts" / "panel.parquet"))
    ap.add_argument("--coverage", action="store_true", help="print the per-year cross-section counts")
    a = ap.parse_args(argv)
    S = series_map(load_long())
    panel, meta = build_panel(S)
    meta["data"] = data_stamp()
    meta["code_sha256_16"] = file_sha(Path(__file__))
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    panel.to_parquet(a.out, index=False)
    Path(a.out).with_suffix(".meta.json").write_text(json.dumps(meta, indent=1, default=str))
    print(f"panel {len(panel)} rows, {panel['date'].nunique()} dates -> {a.out}")
    for mk, c in meta["composites"].items():
        print(f"  {mk:12s} {c['kind']:5s} {c['symbol'] or '-':16s} fx={c['fx'] or '-':14s} {c['first']}..{c['last']} "
              f"span={c['span_years']} tails={c['tail_idx']}/{c['tail_fx']}")
    if a.coverage:
        cv = coverage(panel)
        yr = cv.groupby(cv.index.year).median()
        print(yr.to_string())
    return 0


if __name__ == "__main__":
    sys.exit(main())
