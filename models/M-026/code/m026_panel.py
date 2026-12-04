"""M-026 point-in-time event panel: earnings ledger x US daily bars x IBKR IV30 history -> one row per release.

    build_panel()            -> DataFrame; writes artifacts/panel.parquet + artifacts/panel_meta.json (filter waterfall,
                                snapshot ids). ~1-2 min, ~1 GB peak.
    upcoming_frame(...)      -> features for the NEXT release of each requested symbol through the SAME per-symbol code
                                path (symbol_rows), with the feature date = the as-of bar instead of T-1.

Point-in-time rules (SPEC.md): every feature of an event is computed from bars/IV dated <= T-1 (the NYSE session before
the reaction session R) and from earlier events of the same name only. Targets use C(R), C(T-1), IV30(R), IV30(T-1).
History features (trailing moves, crushes) use every earlier event with a computable move, including events that fall
outside the modelling population (a name that traded under $5 still has a history); population filters apply after.
Known look-aheads, stated on the card: sector is today's universe.csv label; size uses today's market cap scaled by
the price ratio C(T-1)/C(last) (today's share count); the universe is today's survivors.
"""
from __future__ import annotations

import datetime as dt
import json
import time

import numpy as np
import pandas as pd

from m026_common import (BENCH, FUNDAMENTALS, HIST_K, HIST_MIN_B2, IV_PCT_MIN, IV_PCT_WIN, IV_PRE_LAG, IVH, LEDGER,
                         MAX_ABS_RET, MIN_ADV, MIN_PRICE, NYSE_CLOSED, OHLCV, PANEL, PANEL_META, START, UNIVERSE,
                         atomic_write_json, atomic_write_parquet, code_md5, implied_move_brief, implied_move_excess,
                         md5_file, size_bucket)

SESSIONS_OK = ("before_open", "during_market", "after_close")
D1 = np.timedelta64(1, "D")
_CLOSED = np.array(NYSE_CLOSED, dtype="datetime64[D]")


def session_pos(sess, day):
    """Position of session `day` in the NYSE calendar `sess`, extended past its last date by weekdays minus
    NYSE_CLOSED (so an upcoming reaction session gets the same index arithmetic as a historical one)."""
    if day <= sess[-1]:
        return int(np.searchsorted(sess, day))
    return len(sess) - 1 + int(np.busday_count(sess[-1] + D1, day + D1, holidays=_CLOSED))


def prev_session(sess, day):
    """The NYSE session before `day` (calendar beyond the store: weekdays minus NYSE_CLOSED)."""
    if day <= sess[-1] + D1:
        k = int(np.searchsorted(sess, day)) - 1
        return sess[k] if k >= 0 else None
    return np.busday_offset(day, -1, roll="forward", holidays=_CLOSED)


# ------------------------------------------------------------------ loaders
def load_sessions(path=BENCH):
    """NYSE sessions (SPY bar dates) and SPY's 21-session realised vol (annualised, vol points) on each."""
    b = pd.read_parquet(path, columns=["symbol", "date", "close"])
    spy = b[b.symbol == "SPY"].sort_values("date")
    d = spy["date"].to_numpy().astype("datetime64[D]")
    c = spy["close"].to_numpy(float)
    lr = np.full(len(c), np.nan)
    lr[1:] = np.log(c[1:] / c[:-1])
    rv = pd.Series(lr).rolling(21, min_periods=21).std(ddof=1).to_numpy() * np.sqrt(252) * 100
    return d, rv


def load_ledger(path=LEDGER):
    return pd.read_parquet(path)


def ledger_events(L):
    """(all primary EDGAR releases per symbol, the waterfall dict). Every primary reported EDGAR release is kept: those
    with an unknown session still matter for days_since_last and for masking event days out of the normal-day vol."""
    wf = {"ledger_rows": int(len(L))}
    p = L[(L.source == "edgar_8k") & (L.status == "reported") & L.primary].copy()
    wf["primary_edgar_reported"] = int(len(p))
    p["event_date"] = pd.to_datetime(p["event_date"])
    p["reaction_date"] = pd.to_datetime(p["reaction_date"])
    p = p.sort_values(["symbol", "event_date"]).drop_duplicates(["symbol", "event_date"])
    wf["after_dedupe_symbol_event_date"] = int(len(p))
    known = p.session.isin(SESSIONS_OK) & p.reaction_date.notna()
    wf["session_known"] = int(known.sum())
    wf["session_known_from_start"] = int((known & (p.reaction_date >= pd.Timestamp(START))).sum())
    return p, wf


def load_bars(symbols, path=OHLCV):
    """{symbol: (dates[D], open, close, volume)} for `symbols`, read with a pyarrow filter (US subset only)."""
    import pyarrow.parquet as pq
    t = pq.read_table(path, columns=["symbol", "date", "open", "close", "volume"],
                      filters=[("symbol", "in", sorted(set(symbols)))])
    df = t.to_pandas()
    df = df.sort_values(["symbol", "date"], kind="mergesort").drop_duplicates(["symbol", "date"], keep="last")
    sym = df["symbol"].to_numpy()
    d = df["date"].to_numpy().astype("datetime64[D]")
    o, c, v = (df[k].to_numpy(float) for k in ("open", "close", "volume"))
    out = {}
    if len(sym) == 0:
        return out
    starts = np.r_[0, np.nonzero(sym[1:] != sym[:-1])[0] + 1]
    ends = np.r_[starts[1:], len(sym)]
    for a, b in zip(starts, ends):
        out[sym[a]] = (d[a:b], o[a:b], c[a:b], v[a:b])
    return out


def load_iv(path=IVH):
    """{symbol: (dates[D], iv, hv)} from IBKR's daily 30-day model IV history (vol points)."""
    iv = pd.read_parquet(path)
    iv = iv[np.isfinite(iv["iv"]) & (iv["iv"] > 0)].sort_values(["symbol", "date"])
    out = {}
    for s, g in iv.groupby("symbol", sort=False):
        out[s] = (g["date"].to_numpy().astype("datetime64[D]"), g["iv"].to_numpy(float), g["hv"].to_numpy(float))
    return out


def load_static(universe=UNIVERSE, fundamentals=FUNDAMENTALS):
    """(sector by symbol, today's market cap by symbol) — US rows."""
    u = pd.read_csv(universe, dtype={"symbol": str})
    u = u[u.region == "US"]
    sector = dict(zip(u.symbol, u.sector.fillna("?")))
    try:
        rows = json.loads(open(fundamentals).read()).get("rows") or {}
        mcap = {s: r.get("mcap") for s, r in rows.items() if isinstance(r, dict)}
    except (OSError, ValueError, AttributeError):
        mcap = {}
    return sector, mcap


# ------------------------------------------------------------------ per-symbol PIT features
def _at(dates, vals, day):
    """Value on exactly `day`, else NaN."""
    if dates is None or len(dates) == 0:
        return np.nan
    k = np.searchsorted(dates, day)
    return float(vals[k]) if k < len(dates) and dates[k] == day else np.nan


def _at_or_before(dates, vals, day, tol_days=5):
    """(value, date) of the last observation <= `day` within `tol_days` calendar days, else (NaN, None). Scoring only:
    the live IV can lag the bar store by a session; validation rows always use the exact-date `_at`."""
    if dates is None or len(dates) == 0:
        return np.nan, None
    k = int(np.searchsorted(dates, day, side="right")) - 1
    if k >= 0 and (day - dates[k]) / D1 <= tol_days and np.isfinite(vals[k]):
        return float(vals[k]), dates[k]
    return np.nan, None


def _iv_pre(ivd, ivv, sess, r_pos, k_max):
    """IV30 on the session IV_PRE_LAG before R, else the nearest available within +-2 sessions. r_pos = R's (possibly
    virtual, beyond the calendar) position in `sess`; only sessions at positions <= k_max (the feature bar) are used."""
    if ivd is None:
        return np.nan
    for off in (0, 1, -1, 2, -2):
        k = r_pos - IV_PRE_LAG + off
        if 0 <= k <= k_max and k < len(sess):
            x = _at(ivd, ivv, sess[k])
            if np.isfinite(x):
                return x
    return np.nan


def _iv_pctile(ivd, ivv, day, x):
    """Share of the previous <= IV_PCT_WIN observations strictly before `day` that are below x."""
    if not np.isfinite(x) or ivd is None:
        return np.nan
    k = np.searchsorted(ivd, day)
    w = ivv[max(0, k - IV_PCT_WIN):k]
    w = w[np.isfinite(w)]
    return float(np.mean(w < x)) if len(w) >= IV_PCT_MIN else np.nan


def history_stats(moves, mults, crushes, base_now):
    """Trailing-history features from strictly earlier events (lists in time order)."""
    m = np.asarray(moves[-HIST_K:], float)
    out = {"n_prev": int(len(m)), "prev_med8": np.nan, "prev_disp8": np.nan, "prev_last": np.nan,
           "prev_scaled8": np.nan, "b2_q25": np.nan, "b2_q50": np.nan, "b2_q75": np.nan,
           "prev_crush_med": np.nan, "n_prev_crush": 0}
    if len(m):
        out["prev_med8"] = float(np.median(m))
        out["prev_last"] = float(m[-1])
        if len(m) >= 3:
            out["prev_disp8"] = float(np.std(np.log(m + 0.1), ddof=1))
        if len(m) >= HIST_MIN_B2:
            out["b2_q25"], out["b2_q50"], out["b2_q75"] = (float(x) for x in np.quantile(m, [0.25, 0.5, 0.75]))
    x = np.asarray(mults[-HIST_K:], float)
    if len(x) and np.isfinite(base_now):
        out["prev_scaled8"] = float(np.median(x) * base_now)
    k = np.asarray(crushes[-HIST_K:], float)
    out["n_prev_crush"] = int(len(k))
    if len(k) >= 2:
        out["prev_crush_med"] = float(np.median(k))
    return out


def symbol_rows(sym, bars, evs, sess, spy_rv, iv=None, sector="?", mcap_today=None, upcoming=None):
    """All panel rows for one symbol (+ one upcoming row when `upcoming` is given).

    bars: (dates[D], open, close, volume) sorted; evs: this symbol's primary releases (DataFrame, any order) with
    event_date, session, reaction_date, fiscal_period, report_date; sess: NYSE session dates[D]; spy_rv aligned to sess;
    iv: (dates[D], iv, hv) or None; upcoming: dict(event_date, reaction_date, session, report_date, fiscal_period,
    as_of) -> an extra row with features at the last bar <= as_of and no targets.
    """
    d, o, c, v = bars
    n = len(d)
    ivd, ivv, hvv = iv if iv is not None else (None, None, None)
    ret = np.full(n, np.nan)
    if n > 1:
        ret[1:] = c[1:] / c[:-1] - 1
    absret = np.abs(ret) * 100
    # normal-day sample: drop +-1 bar around every known event day (both candidates when the session is unknown)
    evs = evs.sort_values("event_date")
    cand = []
    for ed, rd in zip(evs["event_date"].to_numpy().astype("datetime64[D]"),
                      evs["reaction_date"].to_numpy().astype("datetime64[D]")):
        if not np.isnat(rd):
            cand.append(rd)
        else:
            cand.extend([ed, ed + D1])
    mask = np.zeros(n, bool)
    if cand and n:
        pos = np.searchsorted(d, np.asarray(cand, dtype="datetime64[D]"))
        for p in pos:
            mask[max(0, p - 1):min(n, p + 2)] = True
    if upcoming is not None and n and upcoming.get("reaction_date") is not None \
            and not pd.isna(upcoming["reaction_date"]):
        # the upcoming release's own reaction session is masked exactly as a panel row's own is (T-1, R, R+1);
        # beyond the bars only the last bar can be its T-1
        urd = np.datetime64(pd.Timestamp(upcoming["reaction_date"]).date(), "D")
        p = int(np.searchsorted(d, urd))
        if p < n:
            mask[max(0, p - 1):min(n, p + 2)] = True
        elif prev_session(sess, urd) == d[-1]:
            mask[n - 1] = True
    quiet = absret.copy()
    quiet[mask] = np.nan
    dv = c * v
    c_last = c[-1] if n else np.nan
    moves, mults, crushes = [], [], []
    rows = []
    prev_ed = None
    seen_r = set()
    items = list(evs.itertuples(index=False))
    if upcoming is not None:
        items.append(None)
    for e in items:
        is_up = e is None
        if is_up:
            ed = np.datetime64(pd.Timestamp(upcoming["event_date"]).date(), "D")
            rd = upcoming.get("reaction_date")
            rd = np.datetime64(pd.Timestamp(rd).date(), "D") if rd is not None and not pd.isna(rd) else None
            session = upcoming.get("session")
            fp = upcoming.get("fiscal_period")
            rep = upcoming.get("report_date")
            as_of = np.datetime64(pd.Timestamp(upcoming["as_of"]).date(), "D")
        else:
            ed = np.datetime64(pd.Timestamp(e.event_date).date(), "D")
            rd = None if pd.isna(e.reaction_date) else np.datetime64(pd.Timestamp(e.reaction_date).date(), "D")
            session, fp, rep = e.session, e.fiscal_period, e.report_date
        days_since = float((ed - prev_ed) / D1) if prev_ed is not None else np.nan
        if not is_up:
            prev_ed = ed
        if (not is_up) and (rd is None or session not in SESSIONS_OK or rd in seen_r):
            continue                                   # no move to measure; still advanced prev_ed above
        row = {"symbol": sym, "event_date": ed, "reaction_date": rd, "session": session, "fiscal_period": fp,
               "report_date": rep, "sector": sector, "days_since_last": days_since,
               "is_q4": bool(isinstance(fp, str) and fp.endswith("Q4")), "upcoming": is_up}
        # ---- locate T-1 (feature bar j) and R (target bar i)
        i = j = None
        if is_up:
            jj = np.searchsorted(d, as_of, side="right") - 1
            j = int(jj) if jj >= 0 else None
            tm1 = d[j] if j is not None else None
            row["tm1"] = tm1
            row["feature_lag_sessions"] = None
            if rd is not None:
                sp = int(np.searchsorted(sess, rd))
                row["dte"] = float(max((rd - (tm1 if tm1 is not None else as_of)) / D1, 1.0))
            else:
                sp = None
                row["dte"] = np.nan
        else:
            seen_r.add(rd)
            sp = int(np.searchsorted(sess, rd))
            if sp == 0 or sp >= len(sess) or sess[sp] != rd:
                continue                               # reaction date not an NYSE session in the calendar
            tm1 = sess[sp - 1]
            ii = np.searchsorted(d, rd)
            if ii >= n or d[ii] != rd or ii == 0 or d[ii - 1] != tm1:
                continue                               # no bar on R or on T-1
            i, j = int(ii), int(ii - 1)
            row["tm1"] = tm1
            row["dte"] = float((rd - tm1) / D1)
        if j is None:
            continue
        # ---- features at bar j (all data <= T-1)
        w = quiet[max(0, j - 62):j + 1]
        w = w[np.isfinite(w)]
        base = float(np.median(w)) if len(w) >= 40 else np.nan
        dvw = dv[max(0, j - 62):j + 1]
        dvw = dvw[np.isfinite(dvw)]
        adv = float(np.median(dvw)) if len(dvw) >= 40 else np.nan
        row.update({"price": float(c[j]), "adv63": adv, "base_vol": base,
                    "pre21": float(c[j] / c[j - 21] - 1) if j >= 21 and c[j - 21] > 0 else np.nan})
        row["abs_pre21"] = abs(row["pre21"]) if np.isfinite(row["pre21"]) else np.nan
        mc = None
        try:
            mc = float(mcap_today) * float(c[j]) / float(c_last) if mcap_today and c_last > 0 else None
        except (TypeError, ValueError):
            mc = None
        row["mcap_pit"] = mc if mc and np.isfinite(mc) and mc > 0 else np.nan
        row["size"] = size_bucket(row["mcap_pit"]) or "?"
        row["log_mcap_pit"] = float(np.log(row["mcap_pit"])) if np.isfinite(row["mcap_pit"]) else np.nan
        row["log_adv63"] = float(np.log(adv)) if np.isfinite(adv) and adv > 0 else np.nan
        k = np.searchsorted(sess, d[j])
        row["mkt_rv21"] = float(spy_rv[k]) if k < len(sess) and sess[k] == d[j] else np.nan
        row.update(history_stats(moves, mults, crushes, base))
        # ---- IV block (IV era only)
        iv_t1 = _at(ivd, ivv, d[j])
        row["iv_date"] = d[j] if np.isfinite(iv_t1) else None
        if is_up and not np.isfinite(iv_t1):
            iv_t1, row["iv_date"] = _at_or_before(ivd, ivv, d[j])
        row["iv"] = iv_t1
        row["hv"] = _at(ivd, hvv, row["iv_date"]) if hvv is not None and row["iv_date"] is not None else np.nan
        row["iv_pctile"] = _iv_pctile(ivd, ivv, d[j], iv_t1)
        k_feat = int(np.searchsorted(sess, d[j]))         # the feature bar's session position
        if is_up:
            r_pos = session_pos(sess, rd) if rd is not None else None
            row["feature_lag_sessions"] = (r_pos - 1 - k_feat) if r_pos is not None else None
        else:
            r_pos = sp
        row["iv_pre"] = _iv_pre(ivd, ivv, sess, r_pos, k_feat) if r_pos is not None else np.nan
        row["iv_hv"] = iv_t1 / row["hv"] if np.isfinite(iv_t1) and np.isfinite(row["hv"]) and row["hv"] > 0 else np.nan
        row["iv_runup"] = iv_t1 / row["iv_pre"] if np.isfinite(iv_t1) and np.isfinite(row["iv_pre"]) and \
            row["iv_pre"] > 0 else np.nan
        if is_up:
            p1 = prev_session(sess, rd) if rd is not None else None
            dte_t1 = float(max((rd - p1) / D1, 1.0)) if p1 is not None else 1.0
        else:
            dte_t1 = row["dte"]
        in_window = (not is_up) or (rd is not None and (rd - d[j]) / D1 <= 30)   # event inside IV30's 30-day window
        row["B1"] = float(implied_move_brief(iv_t1, row["dte"])) if np.isfinite(iv_t1) else np.nan
        row["B1x"] = float(implied_move_excess(iv_t1, row["iv_pre"], dte_t1)) \
            if np.isfinite(iv_t1) and np.isfinite(row["iv_pre"]) and in_window else np.nan
        # ---- targets
        if not is_up:
            r = c[i] / c[j] - 1
            row["ret"] = float(r)
            row["y_move"] = float(abs(r) * 100)
            row["gap"] = float(o[i] / c[j] - 1) if np.isfinite(o[i]) and c[j] > 0 else np.nan
            row["vol_R"] = float(v[i])
            iv_r = _at(ivd, ivv, rd)
            row["iv_R"] = iv_r
            row["y_crush"] = iv_r / iv_t1 if np.isfinite(iv_r) and np.isfinite(iv_t1) and iv_t1 > 0 else np.nan
            # push into history only when the move is a usable measurement
            if np.isfinite(r) and abs(r) < MAX_ABS_RET and v[i] > 0:
                moves.append(row["y_move"])
                if np.isfinite(base) and base > 0:
                    mults.append(row["y_move"] / base)
                if np.isfinite(row["y_crush"]):
                    crushes.append(row["y_crush"])
        rows.append(row)
    return rows


# ------------------------------------------------------------------ panel
def population_mask(df):
    """SPEC population filters at T-1 (applied after history features were computed)."""
    return ((df["ret"].abs() < MAX_ABS_RET) & (df["vol_R"] > 0) & (df["price"] >= MIN_PRICE)
            & (df["adv63"] >= MIN_ADV) & (df["reaction_date"] >= np.datetime64(START)))


def build_panel(write=True, symbols=None, log=print):
    t0 = time.time()
    L = load_ledger()
    ev, wf = ledger_events(L)
    if symbols is not None:
        ev = ev[ev.symbol.isin(set(symbols))]
    sess, spy_rv = load_sessions()
    sector, mcap = load_static()
    syms = sorted(ev.symbol.unique())
    bars = load_bars(syms)
    ivs = load_iv()
    log(f"loaded: {len(ev)} releases, {len(syms)} symbols, bars for {len(bars)}, iv for {len(ivs)} "
        f"({time.time() - t0:.1f}s)")
    rows = []
    for s, g in ev.groupby("symbol", sort=True):
        if s not in bars:
            continue
        rows.extend(symbol_rows(s, bars[s], g, sess, spy_rv, ivs.get(s), sector.get(s, "?"), mcap.get(s)))
    df = pd.DataFrame(rows)
    for k in ("event_date", "reaction_date", "tm1", "iv_date"):
        df[k] = pd.to_datetime(df[k])
    wf["symbols_with_bars"] = int(sum(1 for s in syms if s in bars))
    wf["measurable_rows (bars on R and T-1, NYSE session)"] = int(len(df))
    m1 = df["ret"].abs() < MAX_ABS_RET
    m2 = m1 & (df["vol_R"] > 0)
    m3 = m2 & (df["reaction_date"] >= pd.Timestamp(START))
    m4 = m3 & (df["price"] >= MIN_PRICE)
    m5 = m4 & (df["adv63"] >= MIN_ADV)
    wf.update({"abs_ret_lt_1.5": int(m1.sum()), "volume_on_R_gt_0": int(m2.sum()), "R_from_2016-10-03": int(m3.sum()),
               "price_ge_5": int(m4.sum()), "adv63_ge_2M (= population)": int(m5.sum())})
    df["in_pop"] = m5.to_numpy()
    df["has_iv"] = np.isfinite(df["iv"]) & np.isfinite(df["iv_R"])
    pop = df[df.in_pop]
    meta = {"built_at": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "runtime_s": round(time.time() - t0, 1), "waterfall": wf,
            "population": {"rows": int(len(pop)), "symbols": int(pop.symbol.nunique()),
                           "span": [str(pop.reaction_date.min().date()), str(pop.reaction_date.max().date())],
                           "with_iv_target": int(pop.has_iv.sum()),
                           "with_B1x": int(np.isfinite(pop.B1x).sum()),
                           "by_year": {int(k): int(v) for k, v in pop.reaction_date.dt.year.value_counts().sort_index().items()}},
            "snapshot": {"ledger_md5": md5_file(LEDGER), "ledger_rows": int(len(L)),
                         "bars_last_date": str(max(b[0][-1] for b in bars.values())) if bars else None,
                         "iv_last_date": str(max(x[0][-1] for x in ivs.values())) if ivs else None,
                         "universe_md5": md5_file(UNIVERSE), "code_md5": code_md5()}}
    if write:
        atomic_write_parquet(df, PANEL)
        atomic_write_json(PANEL_META, meta, indent=1, default=str)
    log(json.dumps(meta, indent=1, default=str))
    return df, meta


def upcoming_frame(targets, as_of, ledger=None, bars=None, ivs=None, sess=None, spy_rv=None, sector=None, mcap=None):
    """Feature rows for upcoming releases. targets: DataFrame with symbol, event_date (expected report day),
    reaction_date (expected), session, report_date, fiscal_period. Same per-symbol code path as the panel."""
    L = load_ledger() if ledger is None else ledger
    ev, _ = ledger_events(L)
    syms = sorted(set(targets.symbol))
    if sess is None or spy_rv is None:
        sess, spy_rv = load_sessions()
    if sector is None or mcap is None:
        sector, mcap = load_static()
    bars = load_bars(syms) if bars is None else bars
    ivs = load_iv() if ivs is None else ivs
    hist = {s: g for s, g in ev[ev.symbol.isin(syms)].groupby("symbol")}
    empty = ev.iloc[0:0]
    out = []
    for t in targets.itertuples(index=False):
        s = t.symbol
        if s not in bars:
            continue
        g = hist.get(s, empty)
        g = g[g.event_date < pd.Timestamp(t.event_date)]
        up = {"event_date": t.event_date, "reaction_date": t.reaction_date, "session": t.session,
              "report_date": t.report_date, "fiscal_period": getattr(t, "fiscal_period", None), "as_of": as_of}
        rows = symbol_rows(s, bars[s], g, sess, spy_rv, ivs.get(s), sector.get(s, "?"), mcap.get(s), upcoming=up)
        out.extend(r for r in rows if r.get("upcoming"))
    df = pd.DataFrame(out)
    if len(df):
        for k in ("event_date", "reaction_date", "tm1", "iv_date"):
            df[k] = pd.to_datetime(df[k])
    return df


if __name__ == "__main__":
    build_panel()
