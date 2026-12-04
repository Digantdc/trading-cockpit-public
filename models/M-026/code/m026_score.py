"""M-026 scoring: upcoming US earnings reports -> web/data/earnings_moves.json + forward/issued.parquet; scoreboard.

    main()          the `--score` entry: targets -> PIT features (the panel's own per-symbol code path, as-of the last
                    bar) -> saved fit (artifacts/fit_final.joblib) -> JSON + forward log. No fetches. Target < 60 s.
    scoreboard()    matured issues -> forward/scoreboard.json; each event is scored on its LAST issue dated on or before
                    T-1 (the close the forecast is meant for), against the reaction actually printed.

Targets (brief): every US row of web/data/earnings_calendar.json, plus every optionable US name (web/data/options.json)
whose next report is <= 45 calendar days out (the ledger's TV 'expected' row, else universe.csv earnings_date), plus
releases already filed whose reaction session has not printed yet. Non-US calendar rows, names without US daily bars and
reports already priced are listed under `skipped` with the reason.
"""
from __future__ import annotations

import datetime as dt
import json
import math
import time

import numpy as np
import pandas as pd

from m026_common import (CALENDAR, FIT_FINAL, ISSUED, MAX_ABS_RET, MIN_ADV, MIN_PRICE, NYSE_CLOSED as _CLOSED, OPTIONS,
                         OUT_JSON, RESULTS, ROTATION, SCOREBOARD, UNIVERSE, atomic_write_json, atomic_write_parquet,
                         implied_move_brief, jsonable, pinball3)
from m026_panel import (D1, SESSIONS_OK, ledger_events, load_bars, load_iv, load_ledger, load_sessions, load_static,
                        upcoming_frame)

OVERLAYS = FIT_FINAL.parents[1] / "OVERLAYS.json"
CHECKS = FIT_FINAL.parent / "checks.json"
HORIZON_DAYS = 45
SESSION_MAP = {"bmo": "before_open", "amc": "after_close", "dmh": "during_market"}
NYSE_CLOSED = {np.datetime64(x, "D") for x in _CLOSED}
VERSION = "v1"


# ------------------------------------------------------------------ calendar helpers
class Cal:
    """NYSE sessions: the SPY bar dates up to the last bar, weekdays minus NYSE_CLOSED after it."""

    def __init__(self, sess):
        self.sess = np.asarray(sess, dtype="datetime64[D]")
        self.last = self.sess[-1]

    def is_session(self, d):
        d = np.datetime64(d, "D")
        if d <= self.last:
            k = int(np.searchsorted(self.sess, d))
            return k < len(self.sess) and self.sess[k] == d
        return bool(np.is_busday(d)) and d not in NYSE_CLOSED

    def on_or_after(self, d):
        d = np.datetime64(d, "D")
        for _ in range(15):
            if self.is_session(d):
                return d
            d = d + D1
        return d

    def after(self, d):
        return self.on_or_after(np.datetime64(d, "D") + D1)

    def before(self, d):
        d = np.datetime64(d, "D") - D1
        for _ in range(15):
            if self.is_session(d):
                return d
            d = d - D1
        return d

    def reaction(self, report_day, session):
        return self.after(report_day) if session == "after_close" else self.on_or_after(report_day)


def usual_sessions(ev, k=8):
    """{symbol: (modal session of the last k reported releases, its share)} from the ledger's EDGAR acceptance times."""
    g = ev[ev.session.isin(SESSIONS_OK)].sort_values(["symbol", "event_date"]).groupby("symbol").tail(k)
    out = {}
    for s, x in g.groupby("symbol"):
        vc = x.session.value_counts()
        out[s] = (str(vc.index[0]), float(vc.iloc[0]) / len(x))
    return out


def _d(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return None
    try:
        t = pd.Timestamp(x)
    except (ValueError, TypeError):
        return None
    return None if pd.isna(t) else np.datetime64(t.date(), "D")


# ------------------------------------------------------------------ targets
def build_targets(as_of, L, ev, uni, cal_rows, opt_rows, cal, horizon=HORIZON_DAYS):
    """(targets DataFrame, skipped list). One upcoming release per symbol: the earliest whose reaction session is after
    as_of and whose report day is within `horizon` calendar days. Source priority for the date: filed 8-K awaiting
    its reaction > earnings_calendar.json > ledger TV 'expected' row > universe.csv earnings_date."""
    as_of = np.datetime64(pd.Timestamp(as_of).date(), "D")
    end = as_of + np.timedelta64(horizon, "D")
    us = set(uni.loc[uni.region == "US", "symbol"])
    usual = usual_sessions(ev)
    exp = L[(L.status == "expected") & L.primary.astype(bool)].copy()
    exp["event_date"] = pd.to_datetime(exp["event_date"])
    exp_by = {s: g.sort_values("event_date") for s, g in exp.groupby("symbol")}
    est_flag = dict(zip(uni.symbol, uni.get("earn_est", pd.Series(index=uni.index, dtype=object))))
    uni_ed = dict(zip(uni.symbol, uni.earnings_date))
    cands, skipped = {}, []

    def exp_row(sym, day):
        g = exp_by.get(sym)
        if g is None or day is None:
            return None
        dd = (g.event_date.to_numpy().astype("datetime64[D]") - day) / D1
        k = int(np.argmin(np.abs(dd)))
        return g.iloc[k] if abs(dd[k]) <= 7 else None

    def add(sym, day, session, sbasis, share, dbasis, src, fp=None):
        if day is None:
            return "no date"
        if session not in SESSIONS_OK:
            er = exp_row(sym, day)
            if er is not None and er.session in SESSIONS_OK:
                session, sbasis, share = er.session, "ledger_usual", None
            elif sym in usual:
                session, share = usual[sym]
                sbasis = "usual_last8"
            else:
                session, sbasis, share = "after_close", "assumed", None
        if fp is None:
            er = exp_row(sym, day)
            fp = er.fiscal_period if er is not None else None
        r = cal.reaction(day, session)
        if r <= as_of:
            return "reaction already priced"
        if day > end:
            return "beyond horizon"
        old = cands.get(sym)
        if old is not None and old["reaction_date"] <= r:
            return None
        cands[sym] = {"symbol": sym, "event_date": day, "report_date": day, "reaction_date": r, "session": session,
                      "session_basis": sbasis, "session_share": share, "date_basis": dbasis, "src": src,
                      "fiscal_period": fp}
        return None

    # 1. filed releases whose reaction has not printed (actual 8-K times)
    f = ev[((ev.reaction_date.notna()) & (ev.reaction_date > pd.Timestamp(as_of)))
           | (ev.reaction_date.isna() & (ev.event_date >= pd.Timestamp(as_of)))]
    for e in f.itertuples(index=False):
        if e.symbol in us:
            add(e.symbol, _d(e.event_date), e.session if e.session in SESSIONS_OK else None, "filed", None, "filed",
                "ledger_filed", e.fiscal_period)
    # 2. the watchlist calendar
    for r in cal_rows:
        s = r.get("s")
        day = _d(r.get("d"))
        if s not in us:
            skipped.append({"symbol": s, "report_date": str(day) if day is not None else None,
                            "reason": "non-US (M-026 is US-only)"})
            continue
        why = add(s, day, SESSION_MAP.get(r.get("w")), "calendar_usual" if r.get("w") else None, r.get("ws"),
                  r.get("b") or "tv", "calendar")
        if why:
            skipped.append({"symbol": s, "report_date": str(day) if day is not None else None, "reason": why})
    # 3. optionable US names
    for o in opt_rows:
        s = o.get("symbol")
        if s not in us or (s in cands and cands[s]["src"] in ("ledger_filed", "calendar")):
            continue
        g = exp_by.get(s)
        day = None
        dbasis = None
        if g is not None:
            nxt = g[(g.event_date >= pd.Timestamp(as_of)) & (g.event_date <= pd.Timestamp(end))]
            if len(nxt):
                er = nxt.iloc[0]
                day = _d(er.event_date)
                dbasis = "tv_est" if bool(er.estimated) else "tv"
                add(s, day, er.session if er.session in SESSIONS_OK else None,
                    "ledger_usual" if er.session in SESSIONS_OK else None, None, dbasis, "options", er.fiscal_period)
                continue
        day = _d(uni_ed.get(s))
        if day is not None and as_of <= day <= end:
            dbasis = "tv_est" if str(est_flag.get(s)).strip() in ("1", "1.0") else "tv"
            add(s, day, None, None, None, dbasis, "options")
    t = pd.DataFrame(list(cands.values()))
    if len(t):
        for k in ("event_date", "report_date", "reaction_date"):
            t[k] = pd.to_datetime(t[k])
        t = t.sort_values(["reaction_date", "symbol"]).reset_index(drop=True)
    return t, skipped


# ------------------------------------------------------------------ prediction
def _confidence(n_events, sbasis, share, dbasis, in_pop):
    flags = []
    if n_events < 4:
        flags.append("few_events")
    if sbasis == "assumed" or (share is not None and np.isfinite(share) and share < 0.75):
        flags.append("session_uncertain")
    if dbasis in ("tv_est", "ledger"):
        flags.append("date_estimated")
    if not in_pop:
        flags.append("below_population_floor")
    if n_events >= 8 and not flags:
        return "high", flags
    if n_events >= 4 and not ({"session_uncertain", "below_population_floor"} & set(flags)):
        return "medium", flags
    return "low", flags


def active_overlays(today=None, path=None):
    """{id: overlay} for overlays with status=active whose expiry has not passed."""
    path = OVERLAYS if path is None else path
    today = dt.date.today() if today is None else today
    try:
        rows = json.loads(open(path).read()).get("overlays") or []
    except (OSError, ValueError):
        return {}
    out = {}
    for o in rows:
        try:
            alive = o.get("status") == "active" and dt.date.fromisoformat(o["expires"]) >= today
        except (KeyError, ValueError, TypeError):
            alive = False
        if alive:
            out[o["id"]] = o
    return out


def predict_frame(F, bundle, cal, overlays=None):
    """Adds the model columns to the upcoming feature frame F (one row per target)."""
    fit, st = bundle["fit"], bundle["stamp"]
    dec, champ = st["decision"], st["champion"]
    overlays = overlays or {}
    F = F.copy()
    R = F["reaction_date"].to_numpy().astype("datetime64[D]")
    F["dte_t1"] = [float((r - cal.before(r)) / D1) for r in R]
    F["implied_move_report"] = F["B1"]                        # brief formula, days from the IV date to the reaction
    F["B1"] = implied_move_brief(F["iv"].to_numpy(float), F["dte_t1"].to_numpy(float))   # T-1 semantics for models
    A = fit[champ].predict(F)
    F["a_q25"], F["a_q50"], F["a_q75"] = (A[q].to_numpy(float) for q in ("q25", "q50", "q75"))
    B3 = fit["B3"].predict(F)
    F["b3_q50"] = B3["q50"].to_numpy(float)
    F["s1_q50"] = fit["S1"].predict(F)["q50"].to_numpy(float) if "S1" in fit else np.nan
    if dec["move_status"] == "FORECAST" and "OV-1" in overlays:
        F["move_basis"] = f"{champ} (OV-1)"                   # validator overlay: ship the stage-A champion
        for q in ("q25", "q50", "q75"):
            F[f"m_{q}"] = A[q].to_numpy(float)
    elif dec["move_status"] == "FORECAST":
        S = fit["S1"].predict(F)
        ok = np.isfinite(S["q50"].to_numpy(float))
        F["move_basis"] = np.where(ok, "S1", champ)
        for q in ("q25", "q50", "q75"):
            F[f"m_{q}"] = np.where(ok, S[q].to_numpy(float), A[q].to_numpy(float))
    else:
        src = A if dec["move_shipped"] == champ else B3
        F["move_basis"] = dec["move_shipped"]
        for q in ("q25", "q50", "q75"):
            F[f"m_{q}"] = src[q].to_numpy(float)
    F["implied_k"] = fit["B1k"].predict(F)["q50"].to_numpy(float)          # k x B1 at the T-1 day count
    ship = dec["crush_shipped"]
    C = fit[ship].predict(F)
    c50 = C["q50"].to_numpy(float)
    basis = np.full(len(F), ship, dtype=object)
    c25, c75 = C["q25"].to_numpy(float), C["q75"].to_numpy(float)
    for fb in ("K1", "K0"):
        miss = ~np.isfinite(c50)
        if not miss.any():
            break
        Cf = fit[fb].predict(F)
        c25 = np.where(miss, Cf["q25"].to_numpy(float), c25)
        c50 = np.where(miss, Cf["q50"].to_numpy(float), c50)
        c75 = np.where(miss, Cf["q75"].to_numpy(float), c75)
        basis = np.where(miss, fb, basis)
    pc = F["prev_crush_med"].to_numpy(float) if "prev_crush_med" in F else np.full(len(F), np.nan)
    basis = np.where((basis == "K1") & ~np.isfinite(pc), "K0", basis)
    F["crush_q25"], F["crush_q50"], F["crush_q75"], F["crush_basis"] = c25, c50, c75, basis
    # challenger: the crush GBM (beat every crush baseline in 2025-26 but was not the pre-registered candidate)
    F["crush_kg"] = fit["KG"].predict(F)["q50"].to_numpy(float) if "KG" in fit else np.nan
    ok = np.isfinite(F["iv"].to_numpy(float))
    F.loc[~ok, "crush_kg"] = np.nan
    return F


def ratio_basis(res):
    """Denominator of ratio_model_vs_implied: the pre-registered IV benchmark (B1, B1k, B1x) with the lowest IV-era
    out-of-sample MAE on the common sample; B1k when results are unavailable."""
    try:
        ib = res["iv_benchmarks_common_sample"]
        c = {b: ib[b]["MAE"] for b in ("B1", "B1k", "B1x") if b in ib and ib[b].get("MAE") is not None}
        return min(c, key=c.get) if c else "B1k"
    except (KeyError, TypeError):
        return "B1k"


def headline(res, st, checks=None, overlays=None):
    dec = st["decision"]
    try:
        T = {(t["window"], t["model"], t["baseline"], t["metric"]): t for t in res["tests"]}
    except (KeyError, TypeError):
        T = {}
    champ = st["champion"]
    overlays = overlays or {}

    def rel(w, m, b, met="MAE"):
        t = T.get((w, m, b, met))
        return f"{100 * t['rel_improvement']:.1f}%" if t else "n/a"

    def rel_bt(m):
        try:
            t = [x for x in checks["C4_weekend"]["races_vs_B1t"] if x["model"] == m and x["metric"] == "MAE"][0]
            return f"{100 * t['rel_improvement']:.1f}%"
        except (KeyError, TypeError, IndexError):
            return "n/a"
    if dec["move_status"] == "FORECAST":
        m = champ if "OV-1" in overlays else "S1"
        mv = (f"FORECAST, narrowly: the expected move ({m}) has a lower out-of-sample error than every IV30-implied "
              f"benchmark (2025-26 MAE {rel('iv_era_2025+', m, 'B1k')} lower than k x IV30 move, "
              f"{rel('iv_era_2025+', m, 'B1x')} lower than the IV-excess event move, {rel_bt(m)} lower than a "
              f"trading-day IV30 move) and than the name's own 8-event median "
              f"({rel('headline_2024+', champ, 'B2')}) and the sector x size base rate "
              f"({rel('headline_2024+', champ, 'B3')}) in 2024-26. Benchmarks are IV30 proxies, not traded "
              f"straddles (no chain history): read ratio_model_vs_implied as a screen, not as an edge.")
        if "OV-1" in overlays:
            mv += " Shipped number = A3 per validator overlay OV-1 (the registered IV stack S1 adds nothing over it)."
    else:
        mv = (f"DESCRIPTIVE: nothing beats the IV-implied move out of sample (2025-26 MAE, S1 vs k*B1 "
              f"{rel('iv_era_2025+', 'S1', 'B1k')}, vs IV-excess {rel('iv_era_2025+', 'S1', 'B1x')}; BH-adjusted). ")
        if dec["move_shipped"] == champ:
            mv += (f"Bands are conditional base rates from {champ}, which beats the name's 8-event median "
                   f"({rel('headline_2024+', champ, 'B2')} MAE) and the sector x size rate "
                   f"({rel('headline_2024+', champ, 'B3')}) in 2024-26.")
        else:
            mv += "Bands are the sector x size base rate (B3)."
    if dec["crush_status"] == "FORECAST":
        cr = "Crush: KO forecast."
    else:
        kg = rel("iv_era_2025+", "KG", dec["crush_shipped"])
        cr = (f"Crush: {dec['crush_shipped']} (the name's median past IV30 crush, else the pooled median) shipped as "
              f"DESCRIPTIVE because the registered crush model KO did not beat it; the challenger KG did "
              f"({kg} lower MAE) and is shown as crush_ratio_kg until its forward record decides.")
    return mv + " " + cr


def _f(x, nd=2):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, nd) if math.isfinite(x) else None


def score(write=True, as_of=None, log=print):
    import joblib
    t0 = time.time()
    if not FIT_FINAL.exists():
        raise SystemExit(f"no saved fit at {FIT_FINAL}; run: python3 pipeline/model_earnings_move.py validate")
    bundle = joblib.load(FIT_FINAL)
    st = bundle["stamp"]
    res = json.loads(RESULTS.read_text()) if RESULTS.exists() else {}
    checks = json.loads(CHECKS.read_text()) if CHECKS.exists() else {}
    ovl = active_overlays()
    sess, spy_rv = load_sessions()
    cal = Cal(sess)
    as_of = np.datetime64(pd.Timestamp(as_of).date(), "D") if as_of is not None else sess[-1]
    L = load_ledger()
    ev, _ = ledger_events(L)
    uni = pd.read_csv(UNIVERSE, dtype={"symbol": str})
    cj = json.loads(CALENDAR.read_text()) if CALENDAR.exists() else {"rows": []}
    oj = json.loads(OPTIONS.read_text()) if OPTIONS.exists() else {"rows": []}
    targets, skipped = build_targets(as_of, L, ev, uni, cj.get("rows") or [], oj.get("rows") or [], cal)
    sector, mcap = load_static()
    syms = sorted(set(targets.symbol)) if len(targets) else []
    bars = load_bars(syms)
    ivs = load_iv()
    for s in syms:
        if s not in bars:
            r = targets[targets.symbol == s].iloc[0]
            skipped.append({"symbol": s, "report_date": str(r.report_date.date()), "reason": "no US daily bars"})
    F = upcoming_frame(targets[targets.symbol.isin(bars)], pd.Timestamp(as_of), ledger=L, bars=bars, ivs=ivs,
                       sess=sess, spy_rv=spy_rv, sector=sector, mcap=mcap) if len(targets) else pd.DataFrame()
    rows, issued = [], []
    if len(F):
        F = F.merge(targets[["symbol", "session_basis", "session_share", "date_basis", "src"]], on="symbol", how="left")
        F = predict_frame(F, bundle, cal, ovl)
        # past measured releases per name (uncapped; the model itself uses the last 8)
        evk = ev[ev.session.isin(SESSIONS_OK) & ev.reaction_date.notna()]
        cnt = {s: g.event_date.to_numpy() for s, g in evk.groupby("symbol")}
        basis = ratio_basis(res)
        orows = {o.get("symbol"): o for o in (oj.get("rows") or [])}
        try:
            rot = {r.get("symbol"): r.get("si_decile") for r in json.loads(ROTATION.read_text()).get("rows", [])}
        except (OSError, ValueError):
            rot = {}
        names = dict(zip(uni.symbol, uni.name))
        for r in F.itertuples(index=False):
            n_ev = int((cnt.get(r.symbol, np.array([], dtype="datetime64[ns]")) < np.datetime64(r.event_date)).sum())
            in_pop = bool(np.isfinite(r.price) and r.price >= MIN_PRICE and np.isfinite(r.adv63) and r.adv63 >= MIN_ADV)
            conf, flags = _confidence(n_ev, r.session_basis, r.session_share, r.date_basis, in_pop)
            if not np.isfinite(r.iv):
                flags.append("no_iv")
            den = {"B1": r.B1, "B1k": r.implied_k, "B1x": r.B1x}.get(basis)
            if (den is None or not np.isfinite(den)) and basis == "B1x":
                den = r.implied_k                                   # event outside the IV30 window: fall back
            o = orows.get(r.symbol) or {}
            straddle = o.get("exp_move") if o.get("earnings_inside") is True else None
            dtr = int((np.datetime64(r.report_date, "D") - as_of) / D1)
            row = {"symbol": r.symbol, "name": names.get(r.symbol), "sector": r.sector,
                   "report_date": str(pd.Timestamp(r.report_date).date()),
                   "reaction_date": str(pd.Timestamp(r.reaction_date).date()),
                   "session": r.session if r.session_basis != "assumed" else "unknown",
                   "days_to_report": dtr, "exp_move_model_pct": _f(r.m_q50), "band_q25": _f(r.m_q25),
                   "band_q75": _f(r.m_q75), "implied_move_pct": _f(r.implied_move_report),
                   "implied_move_cal_pct": _f(den),
                   "ratio_model_vs_implied": _f(r.m_q50 / den, 3) if den and np.isfinite(den) and den > 0 else None,
                   "implied_event_move_pct": _f(r.B1x), "straddle_move_pct": _f(straddle),
                   "crush_ratio_expected": _f(r.crush_q50, 3), "crush_q25": _f(r.crush_q25, 3),
                   "crush_q75": _f(r.crush_q75, 3), "crush_basis": r.crush_basis,
                   "crush_ratio_kg": _f(r.crush_kg, 3),
                   "iv30": _f(r.iv), "iv_date": str(pd.Timestamp(r.iv_date).date()) if pd.notna(r.iv_date) else None,
                   "base_rate_q50": _f(r.b3_q50), "n_events": n_ev, "n_used": int(r.n_prev),
                   "confidence": conf, "flags": flags, "date_basis": r.date_basis, "move_basis": r.move_basis}
            rows.append(row)
            issued.append({**{k: row[k] for k in ("symbol", "report_date", "reaction_date", "session", "exp_move_model_pct",
                                                   "band_q25", "band_q75", "implied_move_pct", "implied_move_cal_pct",
                                                   "implied_event_move_pct", "crush_ratio_expected", "crush_basis",
                                                   "iv30", "n_events", "confidence", "move_basis", "date_basis")},
                           "as_of": str(as_of), "a_q50": _f(r.a_q50), "b3_q50": _f(r.b3_q50),
                           "crush_kg": _f(r.crush_kg, 4), "implied_k": _f(r.implied_k), "s1_q50": _f(r.s1_q50),
                           "prev_med8": _f(r.prev_med8), "si_decile": rot.get(r.symbol), "ratio_basis": basis,
                           "feature_bar": str(pd.Timestamp(r.tm1).date()), "code_md5": st.get("code_md5"),
                           "fitted_at": st.get("fitted_at")})
    rows.sort(key=lambda x: (x["report_date"], x["symbol"]))
    dec = st["decision"]
    out = {"as_of": str(as_of), "generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "model": "M-026", "version": VERSION, "status": {"move": dec["move_status"], "crush": dec["crush_status"]},
           "headline": headline(res, st, checks, ovl), "overlays": sorted(ovl),
           "method": ("Expected absolute reaction-day move (close T-1 -> close on the first session able to price the "
                      "release) and expected IV30 crush (IV30 on that session / IV30 at T-1) for each upcoming US "
                      "report. exp_move_model_pct = q50 of the shipped move model (" + str(dec["move_shipped"]) +
                      "), band_q25/band_q75 its quartiles; implied_move_pct = sqrt(2/pi) x IV30 x sqrt(days from the "
                      "IV date to the reaction session / 365) (the brief's formula; it is a 1-day diffusion move at "
                      "T-1, NOT a straddle price — chain history is too short to validate a straddle benchmark); "
                      "implied_move_cal_pct = the level-calibrated IV benchmark used for ratio_model_vs_implied "
                      "(basis " + ratio_basis(res) + "); implied_event_move_pct = the event move carried by IV30 over "
                      "its pre-event level (null when the report is outside the 30-day window). Features are as of "
                      "the last close, so rows far from the report move as T-1 approaches; the forward scoreboard "
                      "scores the last issue on or before T-1. Shadow information only."),
           "fields": {"confidence": "high = >=8 past releases, known session, TV date, liquid; medium = >=4 and known "
                                    "session; low = otherwise (see flags)",
                      "crush_basis": "the crush model or baseline that produced crush_ratio_expected (K0 pooled median, "
                                     "K1 the name's median past crush, K2 IV(T-25)/IV(T-1), KO/KG models)",
                      "ratio_model_vs_implied": "exp_move_model_pct / implied_move_cal_pct; < 1 = the model expects a "
                                                "smaller move than the calibrated implied move",
                      "crush_ratio_kg": "challenger crush forecast (gradient boosting, KG): beat every crush baseline "
                                        "out of sample in 2025-26 but was not the pre-registered candidate, so it is "
                                        "shown beside crush_ratio_expected until its forward record decides"},
           "fit": {k: st.get(k) for k in ("fitted_at", "train_through", "champion", "code_md5", "n_rows", "n_iv_rows")},
           "n": len(rows), "rows": rows, "skipped": skipped,
           "runtime_s": round(time.time() - t0, 1)}
    if write:
        atomic_write_json(OUT_JSON, jsonable(out), separators=(",", ":"))
        append_issued(pd.DataFrame(issued), str(as_of))
    log(f"earnings_moves: {len(rows)} rows, {len(skipped)} skipped, as_of {as_of}, {time.time() - t0:.1f}s")
    return out


def append_issued(new, as_of):
    if new.empty:
        return
    if ISSUED.exists():
        old = pd.read_parquet(ISSUED)
        key = set(zip(new.as_of, new.symbol, new.report_date))
        old = old[[k not in key for k in zip(old.as_of, old.symbol, old.report_date)]]
        new = pd.concat([old, new], ignore_index=True)
    atomic_write_parquet(new, ISSUED)


# ------------------------------------------------------------------ forward scoreboard
def scoreboard(write=True, log=print):
    """Score every issued event whose reaction has printed: the actual release is the ledger's primary EDGAR row within
    +-5 days of the issued report date; the forecast scored is the last issue dated on or before T-1."""
    out = {"generated_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "n_issued_events": 0,
           "n_matured": 0, "metrics": None,
           "note": "Not measurable until the first issued event matures (first issue 2026-10-19)."}
    if not ISSUED.exists():
        if write:
            atomic_write_json(SCOREBOARD, out, indent=1)
        return out
    iss = pd.read_parquet(ISSUED)
    iss["report_date"] = pd.to_datetime(iss["report_date"])
    iss["as_of"] = pd.to_datetime(iss["as_of"])
    events = iss.groupby(["symbol", "report_date"]).size().reset_index()[["symbol", "report_date"]]
    out["n_issued_events"] = int(len(events))
    ev, _ = ledger_events(load_ledger())
    ev = ev[ev.session.isin(SESSIONS_OK) & ev.reaction_date.notna()]
    sess, _ = load_sessions()
    cal = Cal(sess)
    bars = load_bars(sorted(set(events.symbol)))
    ivs = load_iv()
    recs = []
    for e in events.itertuples(index=False):
        g = ev[(ev.symbol == e.symbol) & ((ev.event_date - e.report_date).abs() <= pd.Timedelta(days=5))]
        if g.empty or e.symbol not in bars:
            continue
        a = g.iloc[0]
        R = np.datetime64(pd.Timestamp(a.reaction_date).date(), "D")
        if R > sess[-1]:
            continue
        T1 = cal.before(R)
        d, _, c, _ = bars[e.symbol]
        i, j = np.searchsorted(d, R), np.searchsorted(d, T1)
        if i >= len(d) or d[i] != R or j >= len(d) or d[j] != T1:
            continue
        y = abs(c[i] / c[j] - 1) * 100
        if not np.isfinite(y) or y >= MAX_ABS_RET * 100:
            continue
        cand = iss[(iss.symbol == e.symbol) & (iss.report_date == e.report_date) & (iss.as_of <= pd.Timestamp(T1))]
        if cand.empty:
            continue
        f = cand.sort_values("as_of").iloc[-1]
        crush = np.nan
        if e.symbol in ivs:
            ivd, ivv, _ = ivs[e.symbol]
            k1, k0 = np.searchsorted(ivd, R), np.searchsorted(ivd, T1)
            if k1 < len(ivd) and ivd[k1] == R and k0 < len(ivd) and ivd[k0] == T1:
                crush = ivv[k1] / ivv[k0]
        recs.append({"symbol": e.symbol, "reaction_date": str(R), "y_move": y, "y_crush": crush,
                     "q25": f.band_q25, "q50": f.exp_move_model_pct, "q75": f.band_q75,
                     "implied_cal": f.implied_move_cal_pct, "b3": f.b3_q50, "prev_med8": f.prev_med8,
                     "crush_hat": f.crush_ratio_expected, "crush_kg": f.get("crush_kg", np.nan),
                     "a3": f.get("a_q50", np.nan), "issued": str(f.as_of.date()),
                     "lead_sessions": int(np.busday_count(np.datetime64(f.as_of.date(), "D"), R))})
    out["n_matured"] = len(recs)
    if recs:
        m = pd.DataFrame(recs)
        y = m.y_move.to_numpy(float)

        def mae(col):
            p = m[col].to_numpy(float)
            ok = np.isfinite(p)
            return {"n": int(ok.sum()), "MAE": _f(np.mean(np.abs(y[ok] - p[ok])), 3) if ok.any() else None}
        ok = np.isfinite(m[["q25", "q50", "q75"]].to_numpy(float)).all(axis=1)
        cr = m[np.isfinite(m.y_crush) & np.isfinite(m.crush_hat.astype(float))]
        kg = m[np.isfinite(m.y_crush) & np.isfinite(m.crush_kg.astype(float))]
        out["metrics"] = {"model_q50": mae("q50"), "implied_cal": mae("implied_cal"), "base_rate_B3": mae("b3"),
                          "name_median_B2": mae("prev_med8"), "stage_a_A3": mae("a3"),
                          "crush_kg_MAE": _f(np.mean(np.abs(kg.y_crush - kg.crush_kg.astype(float))), 4)
                          if len(kg) else None, "crush_kg_n": int(len(kg)),
                          "pinball3_model": _f(np.mean(pinball3(y[ok], m.q25[ok], m.q50[ok], m.q75[ok])), 3)
                          if ok.any() else None,
                          "cover_q25_q75": _f(np.mean((y[ok] >= m.q25[ok]) & (y[ok] <= m.q75[ok])), 3)
                          if ok.any() else None,
                          "crush_MAE": _f(np.mean(np.abs(cr.y_crush - cr.crush_hat.astype(float))), 4)
                          if len(cr) else None, "crush_n": int(len(cr)),
                          "median_lead_sessions": int(m.lead_sessions.median())}
        out["note"] = "Forward record since 2026-10-19; read only once n_matured >= 200 (about one earnings season)."
        out["events"] = recs[-200:]
    if write:
        atomic_write_json(SCOREBOARD, jsonable(out), indent=1)
    log(f"scoreboard: issued events {out['n_issued_events']}, matured {out['n_matured']}")
    return out


def main():
    score(write=True)
    scoreboard(write=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
