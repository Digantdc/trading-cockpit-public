#!/usr/bin/env python3
"""M-028 data inventory and the 15-year panel gate (SPEC.md, G1). No network, read-only.

Stores read (all TradingView-origin, already on disk):
  data/xasset_history.parquet   symbol, session_date, close   deep TV websocket store (Macro insight layer)
  data/macro_history.parquet    symbol, date, close           Macro tab store: indexes + TVC tenors (2,600-bar
                                                              seed, so ~2016 on), ECONOMICS monthly/event series
  data/fx_series.parquet        symbol=CCY, date, value       engine_fx, CCY per USD, since 2019 (pseudo 'FXS:CCY')
  --extra F.parquet ...         symbol, date|session_date, close   e.g. the deep pull in models/M-028/data/
Context only: data/ohlcv.parquet constituent depth per market (via data/universe.csv region), valuation snapshots.

For every market x candidate series: first/last date, bars, largest gap, gaps over the threshold, whether the
first bar is a request cap (TV holds more) or the vendor's first bar, and the usable TARGET span = the longest
stretch, ending at the latest date, where the composite and its USD leg both exist with no hole > 31 days.
Gate (SPEC.md): PASS iff at most 11 of the 22 markets have a usable span < 15 years (ETF proxy allowed).

  python3 models/M-028/code/inventory.py [--extra F ...] [--md OUT.md] [--json OUT.json] [--gate]
  --gate exits 0 on PASS, 3 on STOP.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
DASH = HERE.parents[2]
DATA = DASH / "data"
sys.path.insert(0, str(HERE))
import universe as U  # noqa: E402

MIN_YEARS = 15.0
MAX_SHORT = 11            # "most of 22 markets short" = 12 or more -> STOP
HOLE_DAYS = 31            # a hole longer than this breaks the usable target span
DAILY_GAP = 10            # calendar days; CNY / Golden Week closures reach 9-11, flagged but not fatal
REQUEST_CAPS = (2600, 5000, 6000, 7000, 9000, 12000)   # bar counts the seeders asked for
PROBE_CUT = pd.Timestamp("2026-09-25")                  # probe/seed imports end here


# ------------------------------------------------------------------ loading
def _long(df: pd.DataFrame, store: str) -> pd.DataFrame:
    dcol = "session_date" if "session_date" in df.columns else "date"
    vcol = "close" if "close" in df.columns else "value"
    out = pd.DataFrame({"symbol": df["symbol"].astype(str), "date": pd.to_datetime(df[dcol]).dt.normalize(),
                        "close": pd.to_numeric(df[vcol], errors="coerce")})
    if "source" in df.columns:
        out["source"] = df["source"].astype(str).values
    out = out.dropna(subset=["close"])
    out["store"] = store
    return out


def load_stores(extra=(), data_dir: Path = DATA) -> pd.DataFrame:
    """One long frame [symbol, date, close, store, source?] over every store that exists."""
    frames = []
    p = data_dir / "xasset_history.parquet"
    if p.exists():
        frames.append(_long(pd.read_parquet(p, columns=["symbol", "session_date", "close", "source"]), "xasset"))
    p = data_dir / "macro_history.parquet"
    if p.exists():
        frames.append(_long(pd.read_parquet(p, columns=["symbol", "date", "close"]), "macro"))
    p = data_dir / "fx_series.parquet"
    if p.exists():
        f = pd.read_parquet(p, columns=["symbol", "date", "value"])
        f["symbol"] = "FXS:" + f["symbol"].astype(str)
        frames.append(_long(f, "fx_series"))
    for i, e in enumerate(extra or ()):
        frames.append(_long(pd.read_parquet(e), f"extra{i}:{Path(e).name}"))
    if not frames:
        return pd.DataFrame(columns=["symbol", "date", "close", "store"])
    return pd.concat(frames, ignore_index=True)


# ------------------------------------------------------------------ pure stats
def gap_list(dates, thr_days: int):
    d = pd.DatetimeIndex(sorted(set(pd.to_datetime(dates))))
    if len(d) < 2:
        return []
    days = np.diff(d.values).astype("timedelta64[D]").astype(int)
    idx = np.where(days > thr_days)[0]
    return [(d[i], d[i + 1], int(days[i])) for i in idx]


def contiguous_start(dates, hole_days: int = HOLE_DAYS):
    """Start of the last stretch with no hole longer than hole_days (None if empty)."""
    d = pd.DatetimeIndex(sorted(set(pd.to_datetime(dates))))
    if len(d) == 0:
        return None
    g = gap_list(d, hole_days)
    return g[-1][1] if g else d[0]


def target_span(idx_dates, fx_dates=None, hole_days: int = HOLE_DAYS):
    """(start, end, years) of the usable target panel: composite and USD leg both present, no hole > hole_days
    in either, ending at the earlier of the two last dates. fx_dates None = already USD."""
    if idx_dates is None or len(idx_dates) == 0:
        return None, None, 0.0
    a = pd.DatetimeIndex(sorted(set(pd.to_datetime(idx_dates))))
    s, e = contiguous_start(a, hole_days), a[-1]
    if fx_dates is not None:
        if len(fx_dates) == 0:
            return None, None, 0.0
        b = pd.DatetimeIndex(sorted(set(pd.to_datetime(fx_dates))))
        s, e = max(s, contiguous_start(b, hole_days)), min(e, b[-1])
    if s is None or e is None or e <= s:
        return None, None, 0.0
    return s, e, round((e - s).days / 365.25, 1)


def start_kind(n_until_cut: int, store: str) -> str:
    """'cap' when the bar count matches a seeder request size (TradingView holds older bars), else 'vendor'."""
    if store == "fx_series":
        return "engine_fx window"
    return "cap" if any(abs(n_until_cut - c) <= 25 for c in REQUEST_CAPS) else "vendor"


def series_stats(sub: pd.DataFrame, as_of: pd.Timestamp, periodic: bool) -> dict:
    d = pd.DatetimeIndex(sorted(set(sub["date"])))
    if periodic:
        med = float(np.median(np.diff(d.values).astype("timedelta64[D]").astype(int))) if len(d) > 2 else 30.0
        thr = int(max(62, 2.5 * med))
    else:
        med, thr = 1.0, DAILY_GAP
    gaps = gap_list(d, thr)
    big = max(gaps, key=lambda g: g[2]) if gaps else None
    stores = {}
    for st, g in sub.groupby("store"):
        gd = pd.DatetimeIndex(sorted(set(g["date"])))
        n_cut = int((gd <= PROBE_CUT).sum())
        first_src = None
        if "source" in g.columns and g["source"].notna().any():
            first_src = str(g.sort_values("date")["source"].iloc[0])
        stores[st] = {"first": str(gd[0].date()), "last": str(gd[-1].date()), "n": int(len(gd)),
                      "start": start_kind(n_cut, st), "first_source": first_src}
    deepest = min(stores.items(), key=lambda kv: kv[1]["first"])
    stale_limit = int(max(120, 1.5 * med + 60)) if periodic else 7
    return {"first": str(d[0].date()), "last": str(d[-1].date()), "n": int(len(d)),
            "years": round((d[-1] - d[0]).days / 365.25, 1),
            "gap_threshold_days": thr, "n_gaps": len(gaps),
            "max_gap": None if big is None else {"from": str(big[0].date()), "to": str(big[1].date()), "days": big[2]},
            "gaps": [{"from": str(a.date()), "to": str(b.date()), "days": n} for a, b, n in gaps[:8]],
            "stale": bool((as_of - d[-1]).days > stale_limit), "days_since_last": int((as_of - d[-1]).days),
            "stores": stores, "deepest_store": deepest[0], "start_kind": deepest[1]["start"]}


def pick_deepest(cands, by_sym: dict, as_of, periodic=False):
    """Deepest hole-free stretch wins (ties: preference order). Returns (symbol, stats, dates) or Nones.
    cands = symbols or (symbol, orientation) pairs."""
    best, best_start = None, None
    for c in cands:
        s = c[0] if isinstance(c, (tuple, list)) else c
        sub = by_sym.get(s)
        if sub is None or sub.empty:
            continue
        st = series_stats(sub, as_of, periodic)
        dates = pd.DatetimeIndex(sorted(set(sub["date"])))
        cs = dates[0] if periodic else contiguous_start(dates)
        if best is None or cs < best_start:
            best, best_start = (s, st, dates), cs
    return best if best else (None, None, None)


def pick_composite(cands, by_sym: dict, as_of, fx_dates, usd: bool):
    """Preference order first: the first candidate whose usable span >= MIN_YEARS; else the longest span."""
    scored = []
    for k, s in enumerate(cands):
        sub = by_sym.get(s)
        if sub is None or sub.empty:
            continue
        dates = pd.DatetimeIndex(sorted(set(sub["date"])))
        span = target_span(dates, None if usd else (fx_dates if fx_dates is not None else []))
        scored.append((k, s, series_stats(sub, as_of, False), dates, span))
    if not scored:
        return None, None, None, (None, None, 0.0)
    ok = [t for t in scored if t[4][2] >= MIN_YEARS]
    k, s, st, dates, span = ok[0] if ok else max(scored, key=lambda t: (t[4][2], -t[0]))
    return s, st, dates, span


def gate(rows, min_years: float = MIN_YEARS, max_short: int = MAX_SHORT) -> dict:
    strict = [r["market"] for r in rows if (r["span_years"] or 0) < min_years]
    proxy = [r["market"] for r in rows if max(r["span_years"] or 0, r["etf_years"] or 0) < min_years]
    verdict = "PASS" if len(proxy) <= max_short else "STOP"
    return {"verdict": verdict, "min_years": min_years, "max_short": max_short,
            "n_markets": len(rows), "n_short_strict": len(strict), "n_short_with_etf_proxy": len(proxy),
            "short_strict": strict, "short_with_etf_proxy": proxy}


# ------------------------------------------------------------------ inventory
def build(long: pd.DataFrame, as_of: pd.Timestamp | None = None) -> dict:
    by_sym = {s: g for s, g in long.groupby("symbol")}
    if as_of is None:   # the US composite's newest bar; ECONOMICS carries forecast-dated rows (NLGBP 2026-12-31)
        spx = [by_sym[s]["date"].max() for s in ("TVC:SPX", "SP:SPX") if s in by_sym]
        as_of = max(spx) if spx else pd.Timestamp.today().normalize()
    rows = []
    for m in U.MARKETS:
        r = {"market": m["market"], "ccy": m["ccy"]}
        fsym, fst, fdates = pick_deepest(m["fx"], by_sym, as_of) if m["fx"] else (None, None, None)
        isym, ist, idates, (s, e, y) = pick_composite(m["idx"], by_sym, as_of, fdates, usd=not m["fx"])
        esym, est, edates = pick_deepest([m["etf"]] + m["etf_alt"], by_sym, as_of)
        r.update(idx=isym, idx_stats=ist, idx_total_return=bool(isym in U.TOTAL_RETURN),
                 fx=fsym, fx_stats=fst, etf=esym, etf_stats=est, etf_bridge=m["etf"])
        r.update(span_start=None if s is None else str(s.date()), span_end=None if e is None else str(e.date()),
                 span_years=y)
        es, ee, ey = target_span(edates, None) if edates is not None else (None, None, 0.0)
        r["etf_years"] = ey
        for key, periodic in (("y2", False), ("y10", False), ("y3m", False), ("cpi", True), ("pol", True), ("tot", True)):
            sym, st, _ = pick_deepest(m[key], by_sym, as_of, periodic)
            r[key] = sym
            r[key + "_stats"] = st
        rows.append(r)
    out = {"as_of": str(pd.Timestamp(as_of).date()), "rows": rows, "gate": gate(rows),
           "commodities": {}, "store_overlap": overlap_check(long), "fx_leg_check": fx_leg_check(long)}
    for c in U.COMMODITIES:
        sub = by_sym.get(c)
        if sub is not None and not sub.empty:
            out["commodities"][c] = {k: v for k, v in series_stats(sub, as_of, False).items()
                                     if k in ("first", "last", "n", "n_gaps", "max_gap")}
    return out


def overlap_check(long: pd.DataFrame) -> dict:
    """Same symbol in two stores: median and max |relative difference| of closes on shared dates."""
    res = {}
    syms = long.groupby("symbol")["store"].nunique()
    for s in syms[syms > 1].index:
        g = long[long.symbol == s]
        w = g.pivot_table(index="date", columns="store", values="close", aggfunc="last").dropna()
        if w.shape[1] < 2 or w.empty:
            continue
        a, b = w.iloc[:, 0], w.iloc[:, 1]
        rel = (a / b - 1).abs()
        res[s] = {"stores": list(w.columns[:2]), "n_shared": int(len(w)),
                  "median_rel_diff": float(rel.median()), "max_rel_diff": float(rel.max())}
    return res


def fx_leg_check(long: pd.DataFrame, bad_rel: float = 0.005) -> dict:
    """Every non-FXS FX candidate vs engine_fx's FXS:<CCY> on shared days (orientation-aware).
    Bad day = level ratio off its median by more than bad_rel. ok = flat ratio (p1..p99 spread < 1 %) and
    month-end return correlation >= 0.99 once bad days are dropped; bad days are listed either way, because a
    monthly model reads exactly one bar a month."""
    by_sym = {s: g.drop_duplicates("date", keep="last").set_index("date")["close"].sort_index()
              for s, g in long.groupby("symbol")}
    out = {}
    for m in U.MARKETS:
        ref = next((c for c in m["fx"] if c[0].startswith("FXS:")), None)
        if not ref or ref[0] not in by_sym:
            continue
        r_usd = 1.0 / by_sym[ref[0]]
        for sym, orient in m["fx"]:
            if sym.startswith("FXS:") or sym not in by_sym or sym in out:
                continue
            x = by_sym[sym] if orient == "usd_per_ccy" else 1.0 / by_sym[sym]
            w = pd.concat([x, r_usd], axis=1, join="inner").dropna()
            if len(w) < 250:
                continue
            ratio = w.iloc[:, 0] / w.iloc[:, 1]
            dev = (ratio / ratio.median() - 1).abs()
            bad = dev[dev > bad_rel]
            clean = w[dev <= bad_rel].resample("ME").last().dropna()
            rc = float(np.log(clean).diff().dropna().corr().iloc[0, 1]) if len(clean) > 12 else float("nan")
            spread = float(ratio.quantile(0.99) / ratio.quantile(0.01) - 1)
            out[sym] = {"vs": ref[0], "days": int(len(w)), "ratio_spread_p1_p99": round(spread, 4),
                        "monthly_ret_corr_clean": round(rc, 4), "n_bad_days": int(len(bad)),
                        "bad_days": [{"date": str(d.date()), "dev": round(float(v), 4)} for d, v in bad.head(6).items()],
                        "ok": bool(spread < 0.01 and rc >= 0.99)}
    return out


def constituent_depth(data_dir: Path = DATA) -> dict:
    """Median and 10th-percentile first date of each market's stock panel (survivor-only, context)."""
    try:
        import duckdb
    except Exception:
        return {}
    o, u = data_dir / "ohlcv.parquet", data_dir / "universe.csv"
    if not (o.exists() and u.exists()):
        return {}
    q = f"""with s as (select symbol, min(date) mn from '{o}' group by symbol),
            u as (select symbol, region from read_csv_auto('{u}'))
            select region, count(*), quantile_cont(epoch(mn), 0.1), quantile_cont(epoch(mn), 0.5)
            from s join u using(symbol) group by 1"""
    out = {}
    for reg, n, p10, p50 in duckdb.connect().execute(q).fetchall():
        out[str(reg)] = {"n": int(n), "p10_first": str(pd.Timestamp(p10, unit="s").date()),
                         "median_first": str(pd.Timestamp(p50, unit="s").date())}
    return out


def valuation_depth(data_dir: Path = DATA) -> dict:
    p = data_dir / "valuation_history.parquet"
    if not p.exists():
        return {}
    d = pd.read_parquet(p, columns=["date"])["date"]
    return {"first": str(pd.Timestamp(d.min()).date()), "last": str(pd.Timestamp(d.max()).date()),
            "n_dates": int(d.nunique())}


# ------------------------------------------------------------------ rendering
def _ym(st):
    return "—" if not st else st["first"][:7]


def _short(sym):
    return "—" if not sym else sym.split(":", 1)[-1]


def gap_note(r) -> str:
    """Only what limits use: stale feeds, holes > 31 d in daily legs, missing macro series."""
    notes = []
    for key, lab in (("idx", "idx"), ("fx", "fx"), ("y2", "2Y"), ("y10", "10Y"), ("cpi", "CPI"), ("pol", "pol"), ("tot", "ToT")):
        st = r.get(key + "_stats")
        if not st:
            if key in ("cpi", "pol", "tot", "y2", "y10"):
                notes.append(f"no {lab}")
            continue
        if st["stale"]:
            notes.append(f"{lab} stale since {st['last'][:7]}")
        elif key in ("idx", "fx", "y2", "y10") and st["max_gap"] and st["max_gap"]["days"] > HOLE_DAYS:
            notes.append(f"{lab} hole {st['max_gap']['days']} d from {st['max_gap']['from'][:7]}")
    return "; ".join(notes) if notes else "none"


def render_md(inv: dict) -> str:
    g = inv["gate"]
    L = [f"# M-028 data inventory — data as of {inv['as_of']}, run {pd.Timestamp.today().date()} "
         "(models/M-028/code/inventory.py; disk only, no network)", "",
         f"Gate: **{g['verdict']}** — usable target span < {g['min_years']:.0f} y in {g['n_short_with_etf_proxy']} of "
         f"{g['n_markets']} markets with the on-disk ETF proxy ({g['n_short_strict']} strict); STOP above {g['max_short']}.", "",
         "Span = years where composite and USD leg both exist with no hole > 31 d. 'cap' = first bar is a seeder "
         "request limit (TradingView holds older bars); 'vendor' = TradingView's own first bar. "
         "CPI·pol·ToT = first year of ECONOMICS IRYY · INTR · TOT.", "",
         "| Market | Composite (first, start) | USD leg (first) | Span y | ETF on disk (y) | 2Y | 10Y | CPI·pol·ToT | Gaps / stale |",
         "|---|---|---|---|---|---|---|---|---|"]
    for r in inv["rows"]:
        ist = r["idx_stats"]
        comp = "—" if not ist else f"{_short(r['idx'])}{'†' if r['idx_total_return'] else ''} {ist['first'][:7]} {ist['start_kind']}"
        fx = "USD" if r["market"] == "US" else ("—" if not r["fx_stats"] else f"{_short(r['fx'])} {_ym(r['fx_stats'])}")
        etf = "—" if not r["etf_stats"] else f"{_short(r['etf'])} ({r['etf_years']})"
        cpt = "·".join(("—" if not r[k + "_stats"] else r[k + "_stats"]["first"][:4]) for k in ("cpi", "pol", "tot"))
        L.append(f"| {r['market']} | {comp} | {fx} | {r['span_years']} | {etf} | {_ym(r['y2_stats'])} | "
                 f"{_ym(r['y10_stats'])} | {cpt} | {gap_note(r)} |")
    L += ["", "† total-return index (dividends reinvested); every other composite is a price index.", "",
          "## Daily-series gaps over 10 calendar days (composite, USD leg, 2Y, 10Y)", ""]
    for r in inv["rows"]:
        parts = []
        for key in ("idx", "fx", "y2", "y10"):
            st = r.get(key + "_stats")
            if st and st["n_gaps"]:
                mg = st["max_gap"]
                parts.append(f"{_short(r[key])}: {st['n_gaps']} (max {mg['days']} d {mg['from']}→{mg['to']})")
        L.append(f"- {r['market']}: " + ("; ".join(parts) if parts else "none"))
    L += ["", "## Context stores", ""]
    cd = inv.get("constituents") or {}
    if cd:
        L.append("Constituent panel data/ohlcv.parquet (today's listed names only, survivor-biased), 10th-pct / median first bar: "
                 + "; ".join(f"{k} {v['p10_first'][:7]}/{v['median_first'][:7]}" for k, v in sorted(cd.items())))
    vd = inv.get("valuation") or {}
    if vd:
        L.append(f"Valuation snapshots data/valuation_history.parquet: {vd['first']} → {vd['last']}, {vd['n_dates']} dates — too short to train on.")
    if inv.get("commodities"):
        L.append("Commodity legs (xasset_history): " + "; ".join(f"{_short(k)} {v['first'][:7]}" for k, v in inv["commodities"].items()))
    bad = {k: v for k, v in inv.get("store_overlap", {}).items() if v["max_rel_diff"] > 0.005}
    L.append(f"Same symbol in two stores: {len(inv.get('store_overlap', {}))} checked, "
             f"{len(bad)} with a close differing by > 0.5 % on a shared date"
             + (": " + ", ".join(f"{k} (median {v['median_rel_diff']:.4f}, max {v['max_rel_diff']:.3f})" for k, v in bad.items()) if bad else "") + ".")
    fc = inv.get("fx_leg_check") or {}
    if fc:
        L.append("FX legs vs engine_fx's independent series (shared days since 2019): " + "; ".join(
            f"{_short(k)} {'ok' if v['ok'] else 'CHECK'}"
            + (f" — {v['n_bad_days']} day(s) off > 0.5 %: " + ", ".join(f"{b['date']} ({100 * b['dev']:.1f} %)" for b in v["bad_days"])
               if v["n_bad_days"] else "")
            for k, v in fc.items()) + ".")
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--extra", nargs="*", default=[], help="extra long parquet(s): symbol, date|session_date, close")
    ap.add_argument("--md", default=None)
    ap.add_argument("--json", default=None)
    ap.add_argument("--gate", action="store_true", help="exit 0 PASS / 3 STOP")
    ap.add_argument("--no-context", action="store_true", help="skip constituent and valuation depth")
    a = ap.parse_args(argv)
    inv = build(load_stores(a.extra))
    if not a.no_context:
        inv["constituents"] = constituent_depth()
        inv["valuation"] = valuation_depth()
    md = render_md(inv)
    if a.md:
        Path(a.md).write_text(md)
    if a.json:
        Path(a.json).write_text(json.dumps(inv, indent=1, default=str))
    if not a.md and not a.json:
        print(md)
    g = inv["gate"]
    print(f"M-028 gate: {g['verdict']} — short (<{g['min_years']:.0f}y) {g['n_short_with_etf_proxy']}/{g['n_markets']} "
          f"with ETF proxy, {g['n_short_strict']}/{g['n_markets']} strict: {', '.join(g['short_with_etf_proxy'])}")
    return (0 if g["verdict"] == "PASS" else 3) if a.gate else 0


if __name__ == "__main__":
    sys.exit(main())
