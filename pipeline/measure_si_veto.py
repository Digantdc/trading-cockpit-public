"""D-010 evidence: how often would a short-interest decile-10 veto bite on M-011 Daily
Picks, and what did the names it would have removed go on to do?  (lane dec-picks,
2026-10-26)

The validated finding (facts registry si_dtc_decile_underperformance) was measured on
the WHOLE US tape: days-to-cover decile 10 lagged decile 1 by 1.19 pp of 21-session
alpha vs SPY, t -11.2. D-010's own recommendation names the gap: it has not been
measured on THIS screen's candidates. This script measures it, point in time, and is
the prior the 60-session forward test (engine_picks VARIANTS["si_veto"]) is read
against. It never touches the live screen, its log or any web/data file.

    python3 pipeline/measure_si_veto.py fetch [--since 2021-06-01]   # FINRA history cache
    python3 pipeline/measure_si_veto.py measure                      # -> state/si_veto_measure.json

FETCH: FINRA consolidated short interest (free, unauthenticated, no per-use billing;
the same endpoint fetch_short_interest.py uses), one parquet per settlement date in
data/si_history/, restartable (a settlement already on disk is skipped). Sequential,
one request at a time.

MEASURE, point in time on the US panel (data/ohlcv.parquet):
  * a settlement is VISIBLE on screen night t only from settle + 9 business days
    (FINRA disseminates ~7-8 business days after settlement; same lag the finding used);
  * si_dtc = short shares / ADV20 shares at t; decile cut points = 10th..90th
    percentiles over names with ADV20 value >= $50M/day (si_join.py's rule, bins (lo, hi]);
  * candidates = the screen's STRUCTURAL gates rebuilt from bars: $50M/day, >= 300 bars,
    quality_dip ATR% >= 4 + above the 200-DMA + mean(RS1m, RS3m) >= 60; momentum ATR% >= 5
    + above the 50-DMA + within 8% of the 52-week high + RS1m >= 60. RS = cross-sectional
    percentile of 21/63-session return over the US panel.
    NOT rebuilt (documented, not hidden): the earnings gate, the Highs & Lows veto and the
    oversold_reversal ranking switch — so this pool is a SUPERSET of the live one;
  * picks = 2 quality_dip + 1 momentum per night, one per sector (today's sector map),
    10-session cooldown per arm, momentum excludes the night's quality_dip names —
    the live rules — run twice: arm `base` and arm `si_veto` (decile-10 removed);
  * outcome = entry at the close of the session after t (the live entry rule), exit 10
    sessions later (W2, the screen's horizon); alpha = stock minus SPY over the same
    window; touch = high >= +10% of entry within those 10 sessions (the track's KPI).
"""
import json
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import market_calendar as mcal

ROOT = Path(__file__).resolve().parent.parent
CACHE = config.DATA_DIR / "si_history"
OUT = ROOT / "state" / "si_veto_measure.json"
LAG_BDAYS = 9
GATE = 50e6
H = 10                     # W2 horizon, sessions
ETFS = {"SPY", "QQQ", "IWM", "DIA", "RSP", "MDY", "VTI", "TLT", "GLD", "SLV", "HYG", "LQD",
        "XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY",
        "SMH", "SOXX", "XBI", "KRE", "KBE", "ARKK", "EEM", "EFA", "FXI", "USO", "UNG"}


# ------------------------------------------------------------------ fetch

def settlement_dates(since: str, until: str | None = None) -> list[str]:
    """FINRA settles mid-month (the 15th, or the session before it) and on the
    last session of the month. Computed on the NYSE calendar, probed on fetch."""
    start = pd.Timestamp(since)
    end = pd.Timestamp(until) if until else pd.Timestamp.today()
    out = []
    for m in pd.period_range(start, end, freq="M"):
        mid = mcal.last_us_session(pd.Timestamp(m.year, m.month, 15))
        eom = mcal.last_us_session(m.end_time.normalize())
        out += [d for d in (mid, eom) if start <= d <= end]
    return [d.strftime("%Y-%m-%d") for d in out]


def fetch(since="2021-06-01"):
    import fetch_short_interest as fsi       # network module; imported only here
    CACHE.mkdir(parents=True, exist_ok=True)
    dates = settlement_dates(since)
    print(f"{len(dates)} candidate settlements {dates[0]} .. {dates[-1]}", flush=True)
    for d in dates:
        p = CACHE / f"settle_{d}.parquet"
        if p.exists():
            continue
        got = None
        for probe in [d] + [str((pd.Timestamp(d) + pd.Timedelta(days=k)).date())
                            for k in (-1, -2, 1, -3)]:
            if (CACHE / f"settle_{probe}.parquet").exists():
                got = "have"
                break
            t0 = time.time()
            si = fsi.fetch_settlement(probe)
            if not si.empty:
                si = si[["symbol", "si"]].copy()
                si["settle"] = probe
                si.to_parquet(CACHE / f"settle_{probe}.parquet", index=False)
                print(f"  {probe}: {len(si):,} rows ({time.time() - t0:.0f}s)", flush=True)
                got = probe
                break
        if got is None:
            print(f"  {d}: no settlement found (not yet published?)", flush=True)
    print("fetch done", flush=True)


# ------------------------------------------------------------------ panel

def load_panel(start="2020-09-01"):
    import pyarrow.parquet as pq
    t = pq.read_table(config.OHLCV_PARQUET,
                      columns=["symbol", "date", "high", "low", "close", "volume"],
                      filters=[("date", ">=", pd.Timestamp(start))])
    df = t.to_pandas()
    df = df[~df["symbol"].str.contains(".", regex=False)]
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    df = df.drop_duplicates(["symbol", "date"], keep="last")
    piv = {c: df.pivot(index="date", columns="symbol", values=c) for c in
           ("high", "low", "close", "volume")}
    # US sessions only: NYSE days on which the US names actually printed
    cnt = piv["close"].notna().sum(axis=1)
    idx = piv["close"].index[[mcal.is_us_session(d) and n >= 500 for d, n in cnt.items()]]
    return {c: m.loc[idx] for c, m in piv.items()}


def si_history():
    files = sorted(CACHE.glob("settle_*.parquet"))
    if not files:
        raise SystemExit("no FINRA history cached — run `measure_si_veto.py fetch` first")
    return pd.concat([pd.read_parquet(f) for f in files], ignore_index=True)


def visible_settlement(sessions: pd.DatetimeIndex, settles: list[str]) -> pd.Series:
    """night -> the newest settlement published by that night (settle + 9 bdays)."""
    bd = pd.offsets.CustomBusinessDay(holidays=sorted(mcal._holidays()))
    pub = {s: pd.Timestamp(s) + LAG_BDAYS * bd for s in settles}
    out = {}
    for t in sessions:
        ok = [s for s in settles if pub[s] <= t]
        out[t] = max(ok) if ok else None
    return pd.Series(out)


# ------------------------------------------------------------------ measure

def _decile_rows(si_dtc: pd.Series, val: pd.Series) -> pd.Series:
    pool = si_dtc[(val >= GATE) & si_dtc.notna()]
    if len(pool) < 100:
        return pd.Series(np.nan, index=si_dtc.index)
    cuts = np.quantile(pool.round(1).values, np.arange(1, 10) / 10.0)
    d = np.searchsorted(cuts, si_dtc.round(1).values, side="left") + 1.0
    return pd.Series(np.where(si_dtc.notna(), d, np.nan), index=si_dtc.index)


def _tstat_clustered(x: pd.Series, by: pd.Series) -> tuple[float, float, int]:
    """mean and a date-clustered t (cluster means, then t across clusters)."""
    g = pd.DataFrame({"x": x.values, "g": by.values}).dropna()
    if g.empty:
        return float("nan"), float("nan"), 0
    cm = g.groupby("g")["x"].mean()
    if len(cm) < 3:
        return float(g["x"].mean()), float("nan"), len(cm)
    return float(g["x"].mean()), float(cm.mean() / (cm.std(ddof=1) / np.sqrt(len(cm)))), len(cm)


def measure():
    t0 = time.time()
    P = load_panel()
    close, high, low, vol = P["close"], P["high"], P["low"], P["volume"]
    # universe: the panel's dotless names minus ETFs; a name trading in the last
    # 30 sessions must also be a US-region row on today's Markets tape (drops the
    # ETFs/odd lines the tape does not carry) — delisted names stay in, so the
    # replay is not survivor-only
    try:
        us_tape = {r["symbol"] for r in json.loads(
            (config.WEB_DATA_DIR / "rotation.json").read_text())["rows"]
            if r.get("region") == "United States"}
    except Exception:                       # noqa: BLE001
        us_tape = None
    recent = set(close.columns[close.iloc[-30:].notna().any()])
    keep = [s for s in close.columns if s not in ETFS
            and (us_tape is None or s not in recent or s in us_tape)]
    import common
    spy = common.load_benchmarks()["SPY"]["close"]
    spy.index = pd.to_datetime(spy.index).normalize()
    spy = spy.reindex(close.index).ffill(limit=2)
    close, high, low, vol = (m[keep] for m in (close, high, low, vol))
    sessions = close.index
    print(f"panel: {close.shape[1]} US names x {len(sessions)} sessions "
          f"({sessions[0].date()}..{sessions[-1].date()}) {time.time() - t0:.0f}s", flush=True)

    c = close.ffill(limit=5)
    nbars = close.notna().cumsum()
    pc = c.shift(1)
    tr = np.maximum(high - low, np.maximum((high - pc).abs(), (low - pc).abs()))
    atr_pct = tr.ewm(alpha=1 / 14, adjust=False).mean() / c * 100
    adv_sh = vol.rolling(20, min_periods=15).mean()
    adv_val = (close * vol).rolling(20, min_periods=15).mean()
    sma50, sma200 = c.rolling(50).mean(), c.rolling(200).mean()
    hi52 = high.rolling(252, min_periods=200).max()
    from_hi = (c / hi52 - 1) * 100
    xr = lambda m: m.rank(axis=1, pct=True) * 100
    rs1, rs3 = xr(c / c.shift(21) - 1), xr(c / c.shift(63) - 1)
    rank_qd = 0.5 * rs1 + 0.5 * rs3
    # outcomes: entry = close of the NEXT session, exit H sessions after entry
    ent = c.shift(-1)
    ext = c.shift(-1 - H)
    ret = (ext / ent - 1) * 100
    spy_ret = ((spy.shift(-1 - H) / spy.shift(-1)) - 1) * 100
    alpha = ret.sub(spy_ret, axis=0)
    fwd_hi = high[::-1].rolling(H, min_periods=H).max()[::-1].shift(-2)   # sessions t+2..t+H+1
    touch = (fwd_hi / ent - 1) * 100 >= 10.0

    si = si_history()
    settles = sorted(si["settle"].unique())
    vis = visible_settlement(sessions, settles)
    si_by = {s: g.set_index("symbol")["si"] for s, g in si.groupby("settle")}
    first = vis.dropna().index.min()
    nights = sessions[(sessions >= first) & (sessions >= sessions[260])]
    print(f"FINRA: {len(settles)} settlements {settles[0]}..{settles[-1]}; "
          f"nights {nights[0].date()}..{nights[-1].date()} ({len(nights)})", flush=True)

    try:
        rot = json.loads((config.WEB_DATA_DIR / "rotation.json").read_text())["rows"]
        sector = {r["symbol"]: r.get("sector") for r in rot}
    except Exception:                       # noqa: BLE001 - a missing map = no sector cap
        sector = {}

    # the LIVE log's US picks (as scored: cooldown-folded), each read at its own night
    import engine_picks as ep
    live_shown, _ = ep.dedupe([e for e in ep.load_log().get("entries", [])
                               if e.get("market", "US") == "US"])
    for e in live_shown:                    # entries logged before data_as_of existed:
        if not e.get("data_as_of"):         # the session before the pick date
            e["data_as_of"] = str(mcal.last_us_session(
                pd.Timestamp(e["pick_date"]) - pd.Timedelta(days=1)).date())
            e["_as_of_inferred"] = True
    live_nights = {pd.Timestamp(e["data_as_of"]) for e in live_shown}
    live_dec = {}

    cand_rows = []
    # arm -> the tracks its veto applies to. `si_veto` = the shipped shadow arm;
    # `si_veto_qd` and `si_veto_mom` are the per-track alternatives, measured so the
    # choice of where the gate sits is evidenced rather than assumed.
    VETO_ON = {"base": set(), "si_veto": {"quality_dip", "momentum"},
               "si_veto_qd": {"quality_dip"}, "si_veto_mom": {"momentum"}}
    arms = {a: {"last": {}, "picks": []} for a in VETO_ON}
    pos = {d: i for i, d in enumerate(sessions)}
    for t in nights:
        s = vis.get(t)
        if s is None:
            continue
        si_t = si_by[s].reindex(keep)
        dtc = si_t / adv_sh.loc[t]
        dec = _decile_rows(dtc, adv_val.loc[t])
        if t in live_nights:
            live_dec[t] = dec
        base = (adv_val.loc[t] >= GATE) & (nbars.loc[t] >= 300) & c.loc[t].notna()
        qd = base & (atr_pct.loc[t] >= 4) & (c.loc[t] > sma200.loc[t]) & (rank_qd.loc[t] >= 60)
        mo = (base & (atr_pct.loc[t] >= 5) & (c.loc[t] > sma50.loc[t])
              & (from_hi.loc[t] >= -8) & (rs1.loc[t] >= 60))
        for track, mask, rk in (("quality_dip", qd, rank_qd), ("momentum", mo, rs1)):
            syms = mask[mask].index
            for sym in syms:
                cand_rows.append((t, track, sym, float(rk.at[t, sym]),
                                  dec.get(sym, np.nan), alpha.at[t, sym], ret.at[t, sym],
                                  bool(touch.at[t, sym]) if pd.notna(fwd_hi.at[t, sym]) else None))
        # ---- pick replay, both arms, the live rules
        for arm, st in arms.items():
            taken = set()
            for track, mask, rk, n in (("quality_dip", qd, rank_qd, 2), ("momentum", mo, rs1, 1)):
                order = rk.loc[t][mask].sort_values(ascending=False)
                seen_sec, got = set(), 0
                for sym, r in order.items():
                    if sym in taken:
                        continue
                    if track in VETO_ON[arm] and dec.get(sym) == 10:
                        continue
                    lp = st["last"].get(sym)
                    if lp is not None and pos[t] - pos[lp] < 10:
                        continue
                    sec = sector.get(sym) or sym
                    if sec in seen_sec:
                        continue
                    seen_sec.add(sec)
                    st["last"][sym] = t
                    taken.add(sym)
                    st["picks"].append((t, track, sym, dec.get(sym, np.nan), alpha.at[t, sym],
                                        ret.at[t, sym],
                                        bool(touch.at[t, sym]) if pd.notna(fwd_hi.at[t, sym]) else None))
                    got += 1
                    if got >= n:
                        break
    print(f"replay done {time.time() - t0:.0f}s", flush=True)

    C = pd.DataFrame(cand_rows, columns=["night", "track", "symbol", "rank", "decile",
                                         "alpha", "ret", "touch"])
    res = {"generated": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
           "window": [str(nights[0].date()), str(nights[-1].date())],
           "n_nights": int(len(nights)), "n_settlements": len(settles),
           "settlements": [settles[0], settles[-1]],
           "panel_names": int(close.shape[1]),
           "method": __doc__.split("MEASURE,")[1].strip(),
           "candidates": {}, "picks": {}}
    for track, g in C.groupby("track"):
        has = g[g["decile"].notna()]
        d10 = has[has["decile"] == 10]
        rest = has[has["decile"] < 10]
        settled = has[has["alpha"].notna()]
        m10, t10, k10 = _tstat_clustered(settled[settled.decile == 10]["alpha"],
                                         settled[settled.decile == 10]["night"])
        mr, tr_, kr = _tstat_clustered(settled[settled.decile < 10]["alpha"],
                                       settled[settled.decile < 10]["night"])
        # paired by night: D10 mean alpha minus the rest's, nights with both
        sn = settled.assign(is10=settled.decile == 10).groupby(["night", "is10"])["alpha"].mean().unstack()
        sn = sn.dropna()
        diff = (sn[True] - sn[False]) if len(sn) else pd.Series(dtype=float)
        tdiff = (float(diff.mean() / (diff.std(ddof=1) / np.sqrt(len(diff))))
                 if len(diff) > 2 else float("nan"))
        by_year = {}
        for y, gy in settled.groupby(settled["night"].dt.year):
            a10 = gy[gy.decile == 10]["alpha"]
            ar = gy[gy.decile < 10]["alpha"]
            by_year[str(y)] = {"n10": int(len(a10)), "alpha10": _r(a10.mean()),
                               "n_rest": int(len(ar)), "alpha_rest": _r(ar.mean())}
        res["candidates"][track] = {
            "candidate_nights": int(len(g)),
            "with_decile": int(len(has)),
            "decile10": int(len(d10)),
            "decile10_pct": _r(100 * len(d10) / max(len(has), 1)),
            "nights_with_any_d10": int(d10["night"].nunique()),
            "w2_alpha_d10": _r(m10), "t_d10": _r(t10), "n_d10_settled": int((settled.decile == 10).sum()),
            "w2_alpha_rest": _r(mr), "t_rest": _r(tr_),
            "paired_night_diff": _r(diff.mean()) if len(diff) else None,
            "paired_t": _r(tdiff), "paired_nights": int(len(diff)),
            "touch10_d10": _r(100 * settled[settled.decile == 10]["touch"].dropna().mean()),
            **_touch_paired(settled),
            "touch10_rest": _r(100 * settled[settled.decile < 10]["touch"].dropna().mean()),
            "by_year": by_year,
        }
    for arm, st in arms.items():
        Pk = pd.DataFrame(st["picks"], columns=["night", "track", "symbol", "decile",
                                                "alpha", "ret", "touch"])
        st["df"] = Pk
        out = {}
        for track, g in list(Pk.groupby("track")) + [("all", Pk)]:
            sg = g[g["alpha"].notna()]
            m, tt, k = _tstat_clustered(sg["alpha"], sg["night"])
            out[track] = {"n": int(len(g)), "n_settled": int(len(sg)), "w2_alpha": _r(m), "t": _r(tt),
                          "alpha_hit": _r(100 * (sg["alpha"] > 0).mean()),
                          "touch10": _r(100 * sg["touch"].dropna().mean()),
                          "d10_share": _r(100 * (g["decile"] == 10).mean())}
        res["picks"][arm] = out
    # paired comparison of each veto arm against base, by night
    def paired(B, V):
        kb = set(zip(B.night, B.symbol))
        kv = set(zip(V.night, V.symbol))
        only_b = B[[k not in kv for k in zip(B.night, B.symbol)]]
        only_v = V[[k not in kb for k in zip(V.night, V.symbol)]]
        nb = B[B.alpha.notna()].groupby("night")["alpha"].mean()
        nv = V[V.alpha.notna()].groupby("night")["alpha"].mean()
        j = pd.concat([nb, nv], axis=1, keys=["b", "v"]).dropna()
        dd = j["v"] - j["b"]
        per = len(only_v) / max(len(j), 1)
        sd = pd.concat([only_b["alpha"], only_v["alpha"]]).std()
        return {
            "nights_compared": int(len(j)),
            "nights_differ": int((dd.abs() > 1e-9).sum()),
            "base_only_picks": int(len(only_b)), "veto_only_picks": int(len(only_v)),
            "base_only_w2_alpha": _r(only_b["alpha"].mean()),
            "veto_only_w2_alpha": _r(only_v["alpha"].mean()),
            "base_only_touch10": _r(100 * only_b["touch"].dropna().mean()),
            "veto_only_touch10": _r(100 * only_v["touch"].dropna().mean()),
            "mean_night_diff_veto_minus_base": _r(dd.mean()),
            "t_night_diff": _r(dd.mean() / (dd.std(ddof=1) / np.sqrt(len(dd)))) if len(dd) > 2 else None,
            "picks_per_night_differ": _r(per, 3),
            # power of the 60-session forward read: expected non-shared picks per arm
            # and the standard error of (veto-only minus base-only) mean W2 alpha
            "nonshared_sd_w2_alpha": _r(sd),
            "expected_nonshared_per_arm_60s": _r(60 * per, 1),
            "expected_se_diff_60s": _r(sd * np.sqrt(2.0 / max(60 * per, 1))),
            "night_diff_sd": _r(dd.std(ddof=1)),
            "se_night_diff_60s": _r(dd.std(ddof=1) / np.sqrt(60)),
            "touch10_base_arm": _r(100 * B["touch"].dropna().mean()),
            "touch10_veto_arm": _r(100 * V["touch"].dropna().mean()),
            "by_year": {str(y): {"base_only_n": int((only_b.night.dt.year == y).sum()),
                                 "base_only_w2_alpha": _r(only_b[only_b.night.dt.year == y]["alpha"].mean()),
                                 "veto_only_n": int((only_v.night.dt.year == y).sum()),
                                 "veto_only_w2_alpha": _r(only_v[only_v.night.dt.year == y]["alpha"].mean()),
                                 "night_diff": _r(dd[dd.index.year == y].mean())}
                        for y in sorted(set(B.night.dt.year))},
        }
    res["paired"] = {a: paired(arms["base"]["df"], arms[a]["df"]) for a in VETO_ON if a != "base"}
    # live log: how many of the picks actually shown would the veto have removed?
    lv = []
    for e in live_shown:
        t = pd.Timestamp(e["data_as_of"]) if e.get("data_as_of") else None
        d = live_dec.get(t)
        lv.append({"track": e.get("track", "quality_dip"), "symbol": e["symbol"],
                   "night": str(t.date()) if t is not None else None,
                   "decile": (None if d is None or pd.isna(d.get(e["symbol"], np.nan))
                              else int(d.get(e["symbol"])))})
    LV = pd.DataFrame(lv)
    res["live_log"] = {
        "basis": "picks_log.json US entries after the cooldown fold (as scored on the tab), "
                 "decile rebuilt point in time at each entry's data_as_of",
        "n": int(len(LV)), "n_with_decile": int(LV["decile"].notna().sum()) if len(LV) else 0,
        "first": min((x["night"] for x in lv if x["night"]), default=None),
        "last": max((x["night"] for x in lv if x["night"]), default=None),
        "by_track": {t: {"n": int(len(g)), "with_decile": int(g["decile"].notna().sum()),
                         "decile10": int((g["decile"] == 10).sum()),
                         "symbols_d10": [f"{r.symbol} {r.night}" for r in g[g["decile"] == 10].itertuples()]}
                     for t, g in LV.groupby("track")} if len(LV) else {},
    }
    OUT.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps({k: res[k] for k in ("window", "n_nights", "candidates", "picks", "paired", "live_log")},
                     indent=1, default=str))
    print(f"wrote {OUT} ({time.time() - t0:.0f}s)")
    return res


def _touch_paired(settled: pd.DataFrame) -> dict:
    """D10 minus the rest in +10%-touch rate, paired by night (pp, t across nights)."""
    g = settled[settled["touch"].notna()].assign(is10=lambda d: d.decile == 10,
                                                 tch=lambda d: d.touch.astype(float))
    sn = g.groupby(["night", "is10"])["tch"].mean().unstack().dropna()
    if len(sn) < 3 or True not in sn or False not in sn:
        return {"touch10_paired_diff": None, "touch10_paired_t": None}
    d = 100 * (sn[True] - sn[False])
    return {"touch10_paired_diff": _r(d.mean()),
            "touch10_paired_t": _r(d.mean() / (d.std(ddof=1) / np.sqrt(len(d))))}


def _r(x, nd=2):
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return round(f, nd) if np.isfinite(f) else None


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] not in ("fetch", "measure"):
        print(__doc__)
        sys.exit(2)
    if a[0] == "fetch":
        since = next((x.split("=", 1)[1] for x in a if x.startswith("--since=")), "2021-06-01")
        fetch(since)
    else:
        measure()
