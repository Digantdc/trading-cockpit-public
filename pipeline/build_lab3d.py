#!/usr/bin/env python3
"""build_lab3d.py — data for the localhost "3D lab" (web/lab3d/), a prototype that asks whether a 3D chart
says more than the best 2D chart of the same numbers. Run by hand; NOT part of any run_*.sh. Never published
(build_public.sh excludes web/lab3d/).

    python3 pipeline/build_lab3d.py            # all five files
    python3 pipeline/build_lab3d.py vol curve  # only some (vol, curve, futures, strategies, peers)

Writes web/lab3d/data/:
  vol_surfaces.json   implied-vol surfaces (strike/spot x expiry) + 5-session change, from data/chain_history
  yield_curve_us.json US Treasury curve, weekly since 2016-06, from data/macro_history.parquet
  futures_curves.json commodity futures curves per session, from data/commodity_curves.parquet
  strategies_lite.json ~40 top-ranked tradeable rows of web/data/options_strategies.json
  peers_demo.json     3 peer sets x 6+ metrics from web/data/company_compare.json (Competitor Analysis data)

Rules: measured numbers only — no smoothing across expiries, no extrapolation; nulls stay null.
"""
import glob
import json
import math
import os
import sys

import numpy as np
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "web", "lab3d", "data")
M_GRID = [round(0.70 + 0.05 * i, 2) for i in range(13)]       # 0.70 .. 1.30
HALF = 0.025                                                   # half a grid step in m


def _w(name, obj):
    os.makedirs(OUT, exist_ok=True)
    p = os.path.join(OUT, name)
    tmp = p + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, separators=(",", ":"), allow_nan=False)
    os.replace(tmp, p)
    print(f"  wrote {os.path.relpath(p, ROOT)} ({os.path.getsize(p) / 1024:.0f} KB)")


def _r(v, n=1):
    return None if v is None or not np.isfinite(v) else round(float(v), n)


# ---------------------------------------------------------------- 1. vol surfaces
def _clean_chain(df):
    """OTM quotes per (symbol, expiry): put K<S, call K>S, average put+call at the strike nearest spot."""
    d = df[(df["dte"] >= 3) & (df["iv"] > 0.02) & (df["iv"] < 3.0) & df["spot"].gt(0) & df["strike"].gt(0)].copy()
    d["dte"] = d["dte"].astype(int)
    d["iv_src"] = d["iv_src"].fillna("chain").astype(str)     # older files predate the iv_src column's fill
    out = []
    for (sym, exp), g in d.groupby(["symbol", "expiry"], sort=False):
        S = float(g["spot"].iloc[0])
        ks = np.sort(g["strike"].unique())
        katm = ks[np.argmin(np.abs(ks - S))]
        rows = []
        for k, gk in g.groupby("strike"):
            if k == katm:
                iv = gk["iv"].mean()
                src = "/".join(sorted(set(gk["iv_src"])))
            elif k < S:
                p = gk[gk["right"] == "P"]
                if p.empty:
                    continue
                iv, src = p["iv"].mean(), "/".join(sorted(set(p["iv_src"])))
            else:
                c = gk[gk["right"] == "C"]
                if c.empty:
                    continue
                iv, src = c["iv"].mean(), "/".join(sorted(set(c["iv_src"])))
            rows.append((float(k), float(iv), src))
        if not rows:
            continue
        # Outliers: > 4 MADs from the expiry's median SMILE (a quadratic in log(K/S) when >= 5 quotes, else the
        # plain median), MAD floored at 1.5 IV pts. The brief's literal rule (4 MADs from the median IV) dropped
        # 6.9% of quotes — mostly genuine skew wings, because tightly clustered ATM strikes make the MAD tiny
        # (AAPL 29 DTE lost its 0.72 / 0.86 / 1.15 strikes); this rule drops 2.4%.
        iv = np.array([r[1] for r in rows])
        x = np.log(np.array([r[0] for r in rows]) / S)
        res = iv - np.polyval(np.polyfit(x, iv, 2), x) if len(iv) >= 5 else iv - np.median(iv)
        res = res - np.median(res)
        keep = np.abs(res) <= 4 * max(np.median(np.abs(res)), 0.015)
        rows = [r for r, k in zip(rows, keep) if k]
        if len(rows) < 4:
            continue
        for k, v, src in rows:
            out.append((sym, exp, int(g["dte"].iloc[0]), S, k, v, src))
    return pd.DataFrame(out, columns=["symbol", "expiry", "dte", "spot", "strike", "iv", "src"])


def _interp_row(ms, ivs):
    """IV on M_GRID by linear interpolation in log(m) between quoted strikes only. A node within half a grid
    step outside the quoted range takes the edge quote; further out = None (never extrapolated)."""
    order = np.argsort(ms)
    ms, ivs = np.asarray(ms)[order], np.asarray(ivs)[order]
    lx = np.log(ms)
    lo, hi = ms[0], ms[-1]
    row = []
    for m in M_GRID:
        if m < lo - HALF - 1e-9 or m > hi + HALF + 1e-9:
            row.append(None)
        elif m <= lo:
            row.append(float(ivs[0]))
        elif m >= hi:
            row.append(float(ivs[-1]))
        else:
            row.append(float(np.interp(math.log(m), lx, ivs)))
    return row


def _surfaces(df):
    c = _clean_chain(df)
    c["m"] = c["strike"] / c["spot"]
    res = {}
    for sym, g in c.groupby("symbol"):
        exps = sorted(g["expiry"].unique())
        rows, dtes, pts, srcs = [], [], [], set()
        for e in exps:
            ge = g[g["expiry"] == e]
            rows.append(_interp_row(ge["m"].values, ge["iv"].values * 100))
            dtes.append(int(ge["dte"].iloc[0]))
            for m, v in zip(ge["m"].values, ge["iv"].values):
                if M_GRID[0] - HALF <= m <= M_GRID[-1] + HALF:
                    pts.append([round(float(m), 3), int(ge["dte"].iloc[0]), round(float(v) * 100, 1)])
            for s in ge["src"]:
                srcs.update(s.split("/"))
        res[sym] = dict(spot=float(g["spot"].iloc[0]), expiry=list(exps), dte=dtes, iv=rows, pts=pts,
                        src="mixed" if len(srcs) > 1 else (next(iter(srcs)) if srcs else "chain"),
                        n_quotes=int(len(g)))
    return res


def _at30(dtes, rows, mi):
    """IV at grid column mi interpolated to 30 DTE, linear in sqrt(DTE) between the bracketing expiries that
    have a value there; None if 30 DTE is not bracketed."""
    pairs = [(d, r[mi]) for d, r in zip(dtes, rows) if r[mi] is not None]
    below = [p for p in pairs if p[0] <= 30]
    above = [p for p in pairs if p[0] >= 30]
    if not below or not above:
        return None
    (d0, v0), (d1, v1) = below[-1], above[0]
    if d0 == d1:
        return v0
    t = (math.sqrt(30) - math.sqrt(d0)) / (math.sqrt(d1) - math.sqrt(d0))
    return v0 + (v1 - v0) * t


def build_vol():
    files = sorted(glob.glob(os.path.join(ROOT, "data", "chain_history", "*.parquet")))
    cur_f, prev_f = files[-1], files[-6] if len(files) >= 6 else files[0]
    as_of = os.path.basename(cur_f)[:10]
    prev_as_of = os.path.basename(prev_f)[:10]
    cols = ["symbol", "expiry", "dte", "strike", "right", "iv", "spot", "iv_src"]
    cur = _surfaces(pd.read_parquet(cur_f, columns=cols))
    prev = _surfaces(pd.read_parquet(prev_f, columns=cols))
    i90, i100, i110 = M_GRID.index(0.9), M_GRID.index(1.0), M_GRID.index(1.1)
    names = {}
    for sym in sorted(cur):
        s = cur[sym]
        p = prev.get(sym)
        pmap = dict(zip(p["expiry"], p["iv"])) if p else {}
        chg = []
        for e, row in zip(s["expiry"], s["iv"]):
            pr = pmap.get(e)
            chg.append([_r(a - b) if (pr is not None and a is not None and b is not None) else None
                        for a, b in zip(row, pr or [None] * len(row))])
        atm = _at30(s["dte"], s["iv"], i100)
        p90, c110 = _at30(s["dte"], s["iv"], i90), _at30(s["dte"], s["iv"], i110)
        atm_rows = [(d, r[i100]) for d, r in zip(s["dte"], s["iv"]) if r[i100] is not None]
        term = atm_rows[-1][1] - atm_rows[0][1] if len(atm_rows) >= 2 else None
        names[sym] = {
            "spot": round(s["spot"], 4), "dte": s["dte"], "expiry": s["expiry"],
            "iv": [[_r(v) for v in r] for r in s["iv"]], "chg": chg, "pts": s["pts"], "src": s["src"],
            "read": {"atm30": _r(atm), "put10": _r(p90 - atm) if (p90 is not None and atm is not None) else None,
                     "call10": _r(c110 - atm) if (c110 is not None and atm is not None) else None,
                     "term": _r(term), "n_quotes": s["n_quotes"]},
        }
    _w("vol_surfaces.json", {"as_of": as_of, "prev_as_of": prev_as_of, "m": M_GRID, "names": names})
    nodes = sum(len(n["iv"]) * len(M_GRID) for n in names.values())
    nulls = sum(v is None for n in names.values() for r in n["iv"] for v in r)
    cn = sum(v is None for n in names.values() for r in n["chg"] for v in r)
    q = [n["read"]["n_quotes"] for n in names.values()]
    print(f"  vol: {len(names)} names ({as_of} vs {prev_as_of}); median quotes/name {int(np.median(q)) if q else 0}; "
          f"null IV nodes {nulls / max(1, nodes):.1%}; null change nodes {cn / max(1, nodes):.1%}; "
          f"atm30 present {sum(n['read']['atm30'] is not None for n in names.values())}")


# ---------------------------------------------------------------- 2. US Treasury curve, weekly
def build_curve():
    sys.path.insert(0, os.path.join(ROOT, "pipeline"))
    import yield_guard
    ten = [("01Y", 1), ("02Y", 2), ("03Y", 3), ("05Y", 5), ("10Y", 10), ("20Y", 20), ("30Y", 30)]
    syms = [f"TVC:US{t}" for t, _ in ten]
    d = pd.read_parquet(os.path.join(ROOT, "data", "macro_history.parquet"))
    d = d[d["symbol"].isin(syms)].copy()
    d["date"] = pd.to_datetime(d["date"])
    dropped, steps, cols = [], [], {}
    for s in syms:
        x = d[d["symbol"] == s].set_index("date")["close"].sort_index()
        x = x[~x.index.duplicated(keep="last")].astype(float)
        bad = yield_guard.spikes(x)
        for dt in x.dropna()[bad].index:
            dropped.append({"symbol": s, "date": dt.strftime("%Y-%m-%d"), "close": round(float(x[dt]), 3)})
        x = yield_guard.despike(x)
        st = yield_guard.recent_step(x)
        if st:
            steps.append({"symbol": s, **{k: (str(v) if k == "date" else v) for k, v in st.items()}})
        cols[s] = x[x.index >= "2016-06-01"].resample("W-FRI").last()
    w = pd.DataFrame(cols)
    w = w[w.notna().any(axis=1)]
    y = [[_r(v, 3) for v in row] for row in w[syms].itertuples(index=False)]
    _w("yield_curve_us.json", {
        "as_of": d["date"].max().strftime("%Y-%m-%d"), "tenors": [n for _, n in ten], "labels": [t[1:] if t[0] == "0" else t for t, _ in ten],
        "weeks": [i.strftime("%Y-%m-%d") for i in w.index], "y": y, "dropped": dropped, "steps": steps,
        "note": "Last close of each week (Friday-ended) per tenor from TradingView TVC:US.. series; isolated one-session "
                "spikes >= 1 pt that revert are dropped first (pipeline/yield_guard.py). 20Y starts 2020-05."})
    nn = sum(v is None for r in y for v in r)
    print(f"  curve: {len(y)} weeks x {len(syms)} tenors; null cells {nn}; spikes dropped {len(dropped)}: "
          f"{[(x['symbol'][-3:], x['date'], x['close']) for x in dropped]}; recent steps {steps}")


# ---------------------------------------------------------------- 3. commodity futures curves
FUT_NAMES = {"CL": "WTI crude", "NG": "Natural gas", "GC": "Gold", "SI": "Silver", "HG": "Copper", "ZC": "Corn",
             "ZS": "Soybeans", "ZW": "Wheat", "KC": "Coffee", "SB": "Sugar", "CT": "Cotton"}


def build_futures():
    c = pd.read_parquet(os.path.join(ROOT, "data", "commodity_curves.parquet"))
    c = c[c["settle"].gt(0)].copy()
    roots = {}
    for root, g in c.groupby("root"):
        sess = sorted(g["session_date"].unique())
        per = g.groupby("session_date").size()
        n = int(min(24, per.median()))
        settle, pct, dte, code = [], [], [], []
        for sd in sess:
            gs = g[g["session_date"] == sd].sort_values("expiry").head(n)
            v = gs["settle"].astype(float).tolist()
            v += [None] * (n - len(v))
            f = v[0]
            settle.append([_r(x, 4) for x in v])
            pct.append([_r((x / f - 1) * 100, 2) if (x is not None and f) else None for x in v])
            dte.append(gs["days_to_expiry"].astype(int).tolist() + [None] * (n - len(gs)))
            code.append(gs["contract"].tolist() + [None] * (n - len(gs)))
        roots[root] = {"name": FUT_NAMES.get(root, root), "exchange": g["exchange"].iloc[0], "currency": g["currency"].iloc[0],
                       "sessions": [pd.Timestamp(s).strftime("%Y-%m-%d") for s in sess], "n": n,
                       "settle": settle, "pct": pct, "dte": dte, "contract": code}
    s_all = sorted(c["session_date"].unique())
    _w("futures_curves.json", {"as_of": pd.Timestamp(s_all[-1]).strftime("%Y-%m-%d"),
                                "first": pd.Timestamp(s_all[0]).strftime("%Y-%m-%d"), "n_sessions": len(s_all),
                                "note": "Contract order = 1st, 2nd, ... by expiry on each session (the front rolls). "
                                        "First N contracts per root (N = median strip length, max 24). "
                                        "USX = US cents.", "roots": roots})
    print(f"  futures: {len(roots)} roots, {len(s_all)} sessions ({pd.Timestamp(s_all[0]).date()} .. "
          f"{pd.Timestamp(s_all[-1]).date()}); contracts kept {dict((k, v['n']) for k, v in roots.items())}")


# ---------------------------------------------------------------- 4. option strategies (lite)
def _degenerate(legs):
    """True when two option legs sit on the same (right, strike, expiry) — the strike ladder collapsed on a thin
    chain (seen: iron_condor with both call legs at 7.5; put_butterfly with -2 and +1 at 47.5)."""
    opt = [(l["right"], l["strike"], l["expiry"]) for l in legs if l["right"] in ("C", "P")]
    return len(set(opt)) < len(opt)


def build_strategies():
    d = json.load(open(os.path.join(ROOT, "web", "data", "options_strategies.json")))
    rows = [r for r in d["rows"] if r.get("tradeable") and r.get("legs") and r.get("iv_ref") and r.get("close")]
    rows.sort(key=lambda r: r.get("rank") or 1e9)
    keep, per, n_deg = [], {}, 0
    for r in rows:
        if _degenerate(r["legs"]):
            n_deg += 1
            continue
        if per.get(r["structure"], 0) >= 3 or any(k["symbol"] == r["symbol"] for k in keep):
            continue
        per[r["structure"]] = per.get(r["structure"], 0) + 1
        keep.append({k: r.get(k) for k in ("symbol", "name", "structure", "direction", "expiry", "dte", "close", "iv_ref",
                                           "net_cost", "max_loss", "max_profit", "breakevens", "rank", "legs")})
        if len(keep) >= 40:
            break
    _w("strategies_lite.json", {"as_of": d.get("as_of"), "n_source_tradeable": len(rows), "n_degenerate_skipped": n_deg,
                                "note": "Top-ranked tradeable rows of options_strategies.json, <= 3 per structure, one "
                                        "per symbol; rows whose option legs share a (right, strike, expiry) skipped. "
                                        "qty is per lot; option and stock (right S) legs are x100.",
                                "rows": keep})
    print(f"  strategies: {len(keep)} kept of {len(rows)} tradeable; degenerate skipped {n_deg}; "
          f"structures {sorted(per)}")


# ---------------------------------------------------------------- 5. peer sets (Competitor Analysis data)
PEER_SETS = [
    ("semis", "US-listed semiconductors", "NVDA TSM AVGO MU AMD INTC TXN ARM MRVL KLAC ADI QCOM NXPI MPWR MCHP".split(),
     ["rev_g", "op_margin", "ev_s", "roic", "pe", "gross_margin", "r_1y"]),
    ("banks", "US banks", "JPM BAC WFC C COF USB PNC TFC FITB MTB FCNCA EWBC HBAN RF KEY".split(),
     ["rev_g", "roe", "pb", "pe", "eps_g", "div_yield", "r_1y"]),
    ("software", "US software", "MSFT PLTR ORCL PANW CRWD CRM NOW SNOW ADBE INTU DDOG APP CDNS SNPS".split(),
     ["rev_g", "op_margin", "ev_s", "roic", "fcf_margin", "gross_margin", "r_1y"]),
]
METRIC_LABEL = {"rev_g": "Revenue growth %", "op_margin": "Operating margin %", "ev_s": "EV / Sales", "roic": "ROIC %",
                "pe": "P/E (trailing)", "gross_margin": "Gross margin %", "r_1y": "1-year return %", "roe": "ROE %",
                "pb": "Price / Book", "eps_g": "EPS growth %", "div_yield": "Dividend yield %", "fcf_margin": "FCF margin %"}


def build_peers():
    web = os.path.join(ROOT, "web", "data", "cv")
    ix = json.load(open(os.path.join(web, "index.json")))
    ci = {c: i for i, c in enumerate(ix["cols"])}
    where = {r[ci["symbol"]]: r for r in ix["rows"]}
    cache, sets = {}, []
    for sid, title, syms, mets in PEER_SETS:
        rows = []
        for s in syms:
            r = where.get(s)
            if not r:
                continue
            b = r[ci["b"]]
            if b not in cache:
                cache[b] = json.load(open(os.path.join(web, "b", f"{b}.json")))
            B = cache[b]
            rot, fund = B["rot"].get(s) or {}, B["fund"].get(s) or {}
            vals = {m: _r(fund.get(m) if m in fund else rot.get(m), 2) for m in mets}
            rows.append({"symbol": s, "name": r[ci["name"]], "mcap": r[ci["mcap"]], "v": vals})
        sets.append({"id": sid, "title": title, "metrics": mets, "labels": {m: METRIC_LABEL[m] for m in mets},
                     "rows": rows, "default": mets[:3]})
    as_of = ix.get("as_of")
    _w("peers_demo.json", {"as_of": as_of, "source": "web/data/cv (Competitor Analysis packs: Markets fund + rot rows)",
                           "sets": sets})
    for s in sets:
        miss = sum(v is None for r in s["rows"] for v in r["v"].values())
        print(f"  peers {s['id']}: {len(s['rows'])} names x {len(s['metrics'])} metrics; null cells {miss}")


STEPS = {"vol": build_vol, "curve": build_curve, "futures": build_futures, "strategies": build_strategies,
         "peers": build_peers}

if __name__ == "__main__":
    want = sys.argv[1:] or list(STEPS)
    for k in want:
        print(f"[{k}]")
        STEPS[k]()
