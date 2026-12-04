#!/usr/bin/env python3
"""engine_option_models.py — the Model Lab tab.

Runs the CORE/FIT models from OPTIONS_MODEL_ATLAS.html over the US option chain and
writes web/data/models.json: ONE ROW PER SYMBOL carrying every model's metrics. The tab
shows five FACES over those same rows (Pricer / Smile / Event / Density / Edge), the way
Companies swaps between momentum, Fundamentals and Capital — same rows, same filters,
same sort, different column set.

DATA SOURCES ARE IBKR AND TRADINGVIEW ONLY.
  chain, strikes, quotes, open interest   IBKR  (data/options_raw/*.json)
  spot, OHLC history, earnings date       TradingView (ohlcv.parquet, universe)
  risk-free rate                          TradingView (macro.json -> US13W)
  dividend yield                          TradingView (fundamentals.json -> div_yield)

DISCRETE DIVIDENDS ARE NOW REAL (2026-08-30). TradingView's scanner does carry the
ex-dividend schedule, under names that are not obvious: `dividend_ex_date_recent`
(424 of 607 US option names), `dividend_ex_date_upcoming` (178 — only once the company
has DECLARED it) and `dividends_per_share_fq` (366). Where the next ex-date has not been
declared it is projected one quarter on from the most recent one, and that projection was
measured against the 178 names carrying both: median error 1 day, p90 8 days. `div_basis`
records per row whether the schedule was declared, projected, or unavailable.
"""
from __future__ import annotations
import datetime as dt
import json
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config                      # noqa: E402
import optmodels as om             # noqa: E402

RAW = config.DATA_DIR / "options_raw"
OUT = config.WEB_DATA_DIR / "models.json"
QUARTER_DAYS = 91.31               # average calendar days between earnings reports


# ------------------------------------------------------------------ small helpers
def _r(v, nd=2):
    """Round for JSON, dropping anything non-finite. Nulls stay null."""
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return round(f, nd) if math.isfinite(f) else None


def _load_json(p):
    try:
        return json.loads(Path(p).read_text())
    except (OSError, ValueError):
        return None


def risk_free_rate() -> tuple[float, str]:
    """13-week T-bill from the macro board (TradingView). Falls back to 0 and says so."""
    m = _load_json(config.WEB_DATA_DIR / "macro.json")
    rows = (m or {}).get("rows") or []
    for want in ("US13W", "US02Y"):
        for row in rows:
            if str(row.get("symbol") or row.get("name") or "").upper() == want:
                for key in ("last", "close", "price", "value"):
                    v = row.get(key)
                    if v is not None and math.isfinite(float(v)) and 0 <= float(v) < 25:
                        return float(v) / 100.0, want
    return 0.0, "none (r=0)"


EXDIV_COLS = ["dividend_ex_date_recent", "dividend_ex_date_upcoming",
              "dividends_per_share_fq", "dividends_yield_current"]
QUARTER = 91


def exdiv_schedule(symbols) -> dict:
    """{symbol: {"dates": [date...], "amt": float, "basis": str}} from TradingView.

    THE FIELD NAMES ARE NOT DISCOVERABLE BY PROBING. The scanner accepts unknown columns
    and returns null rather than rejecting them, so `next_dividend_date`,
    `ex_dividend_date` and `upcoming_ex_dividend_date` all "work" and all return nothing.
    Only these four carry data; judge a candidate column by its VALUES, never by whether
    the request succeeded.

    A recent ex-date older than 200 days is dropped rather than projected: that is an
    annual payer or a suspended dividend, and quarterly projection would invent a payment.
    """
    try:
        import tv_source as tv
    except ImportError:
        return {}
    us = [s for s in symbols if "." not in s]
    tickers = [f"{ex}:{s}" for s in us for ex in ("NASDAQ", "NYSE")]
    got = {}
    for i in range(0, len(tickers), 400):
        try:
            got.update(tv.scan(tickers[i:i + 400], columns=EXDIV_COLS, timeout=30))
        except Exception as e:                                    # noqa: BLE001
            print(f"  WARN: ex-div scan batch failed ({type(e).__name__})", flush=True)
    by, today = {}, dt.date.today()
    for t, v in got.items():
        sym = t.split(":")[-1]
        amt = v.get("dividends_per_share_fq")
        rec, up = v.get("dividend_ex_date_recent"), v.get("dividend_ex_date_upcoming")
        if not amt or amt <= 0:
            continue
        anchor, basis = None, None
        if up:
            anchor = dt.datetime.fromtimestamp(up, dt.timezone.utc).date()
            basis = "declared"
        elif rec:
            r_d = dt.datetime.fromtimestamp(rec, dt.timezone.utc).date()
            if (today - r_d).days <= 200:
                anchor, basis = r_d + dt.timedelta(days=QUARTER), "projected"
        if not anchor:
            continue
        while anchor < today:                    # roll a stale anchor forward
            anchor += dt.timedelta(days=QUARTER)
        dates = [anchor + dt.timedelta(days=QUARTER * k) for k in range(5)]
        by[sym] = {"dates": dates, "amt": float(amt), "basis": basis}
    return by


def div_yields() -> dict:
    """Continuous dividend yield per symbol, from the TradingView fundamentals snapshot."""
    f = _load_json(config.WEB_DATA_DIR / "fundamentals.json")
    out = {}
    rows = (f or {}).get("rows") or []
    # fundamentals.json is keyed BY SYMBOL, not a list of rows
    pairs = (rows.items() if isinstance(rows, dict)
             else [(r.get("symbol"), r) for r in rows])
    for s, row in pairs:
        if not isinstance(row, dict):
            continue
        dy = row.get("div_yield")
        if s and dy is not None:
            try:
                y = float(dy)
                if 0 <= y < 40:
                    out[s] = y / 100.0
            except (TypeError, ValueError):
                pass
    return out


def yang_zhang_map(symbols, lookback=60):
    """Yang-Zhang and close-to-close realized vol from the TradingView OHLC parquet.

    YZ uses the open, high and low as well as the close and is several times more
    efficient than close-to-close on the same window — and it prices OVERNIGHT GAPS
    separately instead of folding them into the previous day's move, which is exactly
    where single-stock risk lives.

    SIXTY SESSIONS, NOT TWENTY. On a 20-day window a single gap owns the estimate: CDW
    opened 2026-08-05 at 115.45 against a 154.00 close, and that one bar alone carried
    the 20-day Yang-Zhang number to 115% annualized against 59% close-to-close. Sixty
    sessions keeps the gap in the sample — which is the point of the estimator — without
    letting one print become the whole answer."""
    out = {}
    try:
        df = pd.read_parquet(config.OHLCV_PARQUET,
                             columns=["symbol", "date", "open", "high", "low", "close"])
    except (OSError, ValueError) as e:
        print(f"  WARN: no OHLC parquet ({type(e).__name__}) — YZ vol skipped", flush=True)
        return out
    df = df[df["symbol"].isin(set(symbols))]
    if df.empty:
        return out
    df = df.sort_values(["symbol", "date"])
    need = lookback + 2
    for sym, g in df.groupby("symbol", sort=False):
        g = g.tail(need)
        if len(g) < 8:
            continue
        o, h, l, c = (g[k].astype(float).tolist() for k in ("open", "high", "low", "close"))
        if any(x is None or not math.isfinite(x) or x <= 0 for x in o + h + l + c):
            continue
        out[sym] = {"rv_yz": om.rv_yang_zhang(o, h, l, c), "rv_cc": om.rv_close(c)}
    return out


def events_before(exp_date, earn_date, today):
    """How many earnings reports fall in (today, expiry].

    Only the NEXT earnings date is known, so later ones are assumed to sit on the usual
    quarterly cadence. That assumption only bites on expiries beyond ~3 months, and the
    count is reported so a reader can see when it is doing work."""
    if exp_date is None or earn_date is None:
        return None
    n, d = 0, earn_date
    while d <= exp_date:
        if d > today:
            n += 1
        d = d + dt.timedelta(days=QUARTER_DAYS)
    return n


def _book_side(book, tag, side):
    b = ((book or {}).get(tag) or {})
    return b.get(side) or [], b.get("exp"), b.get("dte")


def _mid(row):
    """Mid price when both sides are live, else nothing. A one-sided market is not a price."""
    b, a = row.get("bid"), row.get("ask")
    if b is not None and a is not None and a >= b > 0:
        return (b + a) / 2.0
    return None


# ------------------------------------------------------------------ per symbol
def build_row(sym, raw, opt, oi_rows, r, q, yz, today, sched=None):
    spot = raw.get("spot") or opt.get("close")
    if not spot or spot <= 0:
        return None
    row = {"symbol": sym, "name": opt.get("name"), "sector": opt.get("sector"),
           "close": _r(spot, 2), "avg_val20": opt.get("avg_val20"),
           "r_free": _r(r * 100, 2), "div_y": _r(q * 100, 2),
           "div_basis": (sched or {}).get("basis") or ("continuous yield" if q else "none"),
           "iv30": opt.get("iv30"), "iv_pctile": opt.get("iv_pctile"),
           "rv20": opt.get("rv20"), "vrp": opt.get("vrp"),
           "emp_earn": opt.get("emp_move_mean"),
           "days_to_earnings": opt.get("days_to_earnings")}

    near_dte, far_dte = raw.get("near_dte"), raw.get("far_dte")
    near_exp, far_exp = raw.get("near_exp"), raw.get("far_exp")
    T_near = (near_dte / 365.0) if near_dte else None
    book = raw.get("book") or {}
    row["book_ok"] = bool(book.get("near", {}).get("calls"))

    # ---------------- FACE 1 — PRICER (Black-Scholes vs Bjerksund-Stensland) --------
    # The American premium is not a curiosity: it is the amount by which a European
    # formula UNDERSTATES what you hold, and it is largest exactly where you trade.
    if T_near and T_near > 0:
        iv = (opt.get("iv30") or 0) / 100.0
        if 0.02 < iv < 4.0:
            F = spot * math.exp((r - q) * T_near)
            # Scan a moneyness ladder rather than reporting the at-the-money strike
            # alone. Early exercise bites where it bites — deep ITM for puts, just under
            # a dividend for calls — and an ATM-only reading prints ~0 and hides it.
            eu_p = om.bs_price(spot, spot, T_near, iv, r, q, False)
            # CALLS use the DISCRETE schedule via Black's approximation where one exists,
            # because a continuous yield mathematically cannot create an early-exercise
            # incentive and prints 0% for every payer. Puts use Bjerksund-Stensland,
            # whose driver is interest and is fully modelled.
            divs = []
            if sched and sched.get("dates") and sched.get("amt"):
                divs = [((d0 - today).days / 365.0, sched["amt"])
                        for d0 in sched["dates"] if 0 < (d0 - today).days / 365.0 <= T_near]
            row["n_div"] = len(divs) or None
            for tag, is_call in (("c", True), ("p", False)):
                best = None
                for mny in (0.80, 0.85, 0.90, 0.95, 1.0, 1.05, 1.10, 1.15, 1.20):
                    K = spot * mny
                    if is_call and divs:
                        eu = om.bs_price(spot - om.pv_dividends(divs, T_near, r), K,
                                         T_near, iv, r, 0.0, True)
                        am = om.black_approx_call(spot, K, T_near, iv, r, divs)
                    else:
                        eu = om.bs_price(spot, K, T_near, iv, r, q, is_call)
                        am = om.american_price(spot, K, T_near, iv, r, q, is_call)
                    if eu and am and eu > 0.05:      # ignore near-worthless legs
                        d = (am / eu - 1) * 100
                        if best is None or d > best[0]:
                            best = (d, mny)
                if best:
                    row[f"am_prem_{tag}"] = _r(best[0], 2)
                    row[f"am_mny_{tag}"] = _r(best[1] * 100, 0)
            g = om.bs_greeks(spot, spot, T_near, iv, r, q, True)
            if g:
                # scaled per $10k of underlying exposure so names of different prices
                # sit on one axis — a raw greek on a $500 stock is not comparable to a $5 one
                sc = 10000.0 / spot
                row["atm_delta"] = _r(g["delta"], 3)
                row["atm_gamma"] = _r(g["gamma"] * spot * sc / 100, 2)
                row["atm_vega"] = _r(g["vega"] * sc, 2)
                row["atm_theta"] = _r(g["theta"] * sc, 2)
                if g["vega"]:
                    # theta earned per unit of vega risk carried — the honest carry ratio
                    row["theta_vega"] = _r(g["theta"] / g["vega"], 3)
            row["fwd"] = _r(F, 2)
            # early-assignment flag: a short call is at risk when the dividend exceeds
            # the remaining time value of the corresponding put
            if q > 0 and eu_p is not None:
                div_amt = spot * q * T_near
                row["exdiv_risk"] = bool(div_amt > eu_p)

    # ---------------- FACE 2 — SMILE (quadratic in log-moneyness) -------------------
    strikes, ivs, wts = [], [], []
    calls, bexp, bdte = _book_side(book, "near", "calls")
    puts, _, _ = _book_side(book, "near", "puts")
    T_b = (bdte / 365.0) if bdte else T_near
    if T_b and T_b > 0:
        F = spot * math.exp((r - q) * T_b)
        for side, is_call in ((calls, True), (puts, False)):
            for c in side:
                k = c.get("k")
                if not k or k <= 0:
                    continue
                # OTM side only: the ITM wing is dominated by intrinsic value, so its
                # implied vol is numerically unstable and adds noise, not information
                if (is_call and k < F) or ((not is_call) and k > F):
                    continue
                px = _mid(c)
                iv = None
                if px:
                    iv = om.implied_vol(px, spot, k, T_b, r, q, is_call, american=True)
                if iv is None and c.get("iv"):
                    iv = float(c["iv"]) / 100.0
                if iv and 0.02 < iv < 4.0:
                    strikes.append(k); ivs.append(iv)
                    wts.append(math.sqrt(max(1.0, float(c.get("oi") or 1))))
        if len(strikes) >= 5:
            fit = om.fit_smile(strikes, ivs, F, T_b, weights=wts)
            if fit:
                row.update({"smile_n": fit["n"], "smile_atm": _r(fit["atm"] * 100, 2),
                            "smile_skew": _r(fit["skew"] * 100, 2),
                            "smile_curv": _r(fit["curv"], 4),
                            "smile_rmse": _r(fit["rmse"] * 100, 2),
                            "smile_exp": bexp})
                # richest / cheapest contract against the name's OWN fitted curve —
                # the only cross-sectionally honest richness measure available here
                best_r = best_c = None
                for k, iv in zip(strikes, ivs):
                    f_iv = om.smile_iv(fit, k, F, T_b)
                    if f_iv is None:
                        continue
                    d = (iv - f_iv) * 100
                    if best_r is None or d > best_r[0]:
                        best_r = (d, k)
                    if best_c is None or d < best_c[0]:
                        best_c = (d, k)
                if best_r:
                    row["rich_vp"], row["rich_k"] = _r(best_r[0], 2), _r(best_r[1], 1)
                if best_c:
                    row["cheap_vp"], row["cheap_k"] = _r(best_c[0], 2), _r(best_c[1], 1)

                # ------- FACE 4 — DENSITY (Breeden-Litzenberger) --------------------
                dens = om.rn_density(fit, spot, F, T_b, r=r)
                if dens:
                    ks, ds = dens
                    mom = om.rn_moments(ks, ds)
                    if mom and mom["mean"] > 0:
                        row.update({"rn_sd": _r(mom["sd"] / spot * 100, 2),
                                    "rn_skew": _r(mom["skew"], 3),
                                    "rn_kurt": _r(mom["exkurt"], 2),
                                    "bl_n": len(ks)})
                        pu = om.rn_prob_beyond(ks, ds, spot * 1.10, above=True)
                        pd_ = om.rn_prob_beyond(ks, ds, spot * 0.90, above=False)
                        row["p_up10"] = _r((pu or 0) * 100, 1)
                        row["p_dn10"] = _r((pd_ or 0) * 100, 1)

    # ---------------- FACE 3 — EVENT (scheduled-date jump) --------------------------
    # Variance is additive, so a dated event adds a fixed lump to every expiry containing
    # it. Because the DATE is known, the identification problem that makes general
    # jump-diffusion useless disappears and this reduces to arithmetic on two vols.
    dte_e = opt.get("days_to_earnings")
    n_iv, f_iv_ = raw.get("near_iv"), raw.get("far_iv")
    if (n_iv and f_iv_ and near_dte and far_dte and dte_e is not None
            and near_dte != far_dte):
        earn = today + dt.timedelta(days=int(dte_e))
        na = events_before(today + dt.timedelta(days=int(near_dte)), earn, today)
        nb = events_before(today + dt.timedelta(days=int(far_dte)), earn, today)
        row["ev_near"], row["ev_far"] = na, nb
        if na is not None and nb is not None and na != nb:
            j = om.earnings_jump(float(n_iv) / 100.0, near_dte / 365.0, na,
                                 float(f_iv_) / 100.0, far_dte / 365.0, nb)
            if j:
                row["earn_iv"] = _r(j["jump"] * 100, 2)
                row["iv_exearn"] = _r(j["sigma_diff"] * 100, 2)
                emp = opt.get("emp_move_mean")
                if emp and j["jump"] > 0:
                    row["event_edge"] = _r(j["jump"] * 100 / float(emp), 2)
                rv = opt.get("rv20")
                if rv:
                    row["vrp_exearn"] = _r(j["sigma_diff"] * 100 - float(rv), 2)
                    # "What share of the premium is the event" only means anything when
                    # there IS a premium. On a negative or near-zero headline VRP the
                    # ratio explodes (one name printed 693%), so it is gated at +2 vol
                    # points rather than shown as a number that cannot be read.
                    hdr = opt.get("vrp")
                    if hdr and float(hdr) > 2.0:
                        share = (float(hdr) - (j["sigma_diff"] * 100 - float(rv))) / float(hdr)
                        row["vrp_ev_share"] = _r(min(max(share * 100, -999), 999), 1)
        else:
            # both expiries carry the same event count -> the split is UNIDENTIFIED.
            # Say so rather than printing a number that cannot be computed.
            row["earn_note"] = "both expiries hold the same event count"

    # ---------------- FACE 5 — EDGE (empirical vs implied) -------------------------
    z = yz.get(sym) or {}
    if z.get("rv_yz"):
        row["rv_yz"] = _r(z["rv_yz"] * 100, 2)
        if z.get("rv_cc"):
            row["rv_cc"] = _r(z["rv_cc"] * 100, 2)
            row["rv_gap"] = _r((z["rv_yz"] - z["rv_cc"]) * 100, 2)
        if opt.get("iv30"):
            row["vrp_yz"] = _r(float(opt["iv30"]) - z["rv_yz"] * 100, 2)

    # empirical vs implied tail probability — the comparison the whole stack exists for
    hist = yz.get(sym, {}).get("hist")
    if hist:
        # The empirical frequency is worth showing on its own — it is the base rate this
        # name actually delivers over the option's horizon, whether or not a risk-neutral
        # number exists to compare it against yet.
        row["emp_up10"], row["emp_dn10"] = hist.get("up10"), hist.get("dn10")
        row["emp_n"] = hist.get("n")
        if row.get("p_up10") is not None and hist.get("up10") is not None:
            row["edge_up10"] = _r(hist["up10"] - row["p_up10"], 1)
        if row.get("p_dn10") is not None and hist.get("dn10") is not None:
            row["edge_dn10"] = _r(hist["dn10"] - row["p_dn10"], 1)
    return row


def empirical_tails(symbols, horizon_days):
    """How often each name ACTUALLY travelled +/-10% over the option's own horizon.

    Matched to each symbol's near-expiry DTE so the empirical number answers the same
    question as the risk-neutral one. Overlapping windows are used deliberately — this is
    a frequency estimate, not a significance test, and no p-value is attached to it."""
    out = {}
    try:
        df = pd.read_parquet(config.OHLCV_PARQUET, columns=["symbol", "date", "close"])
    except (OSError, ValueError):
        return out
    df = df[df["symbol"].isin(set(symbols))].sort_values(["symbol", "date"])
    for sym, g in df.groupby("symbol", sort=False):
        h = horizon_days.get(sym)
        if not h or h < 2:
            continue
        n = max(1, int(round(h * 252 / 365)))          # calendar days -> sessions
        c = g["close"].astype(float).to_numpy()
        if len(c) < n + 60:
            continue
        base, fwd = c[:-n], c[n:]
        with np.errstate(divide="ignore", invalid="ignore"):
            ratio = fwd / base
        ratio = ratio[np.isfinite(ratio)]
        if ratio.size < 40:
            continue
        out[sym] = {"up10": round(float((ratio >= 1.10).mean()) * 100, 1),
                    "dn10": round(float((ratio <= 0.90).mean()) * 100, 1),
                    "n": int(ratio.size)}
    return out


def main():
    if not RAW.exists():
        print(f"ABORT: no raw chain dir at {RAW}", flush=True)
        return 1
    opts = _load_json(config.WEB_DATA_DIR / "options.json") or {}
    opt_by = {r["symbol"]: r for r in opts.get("rows", []) if r.get("symbol")}
    oi = _load_json(config.WEB_DATA_DIR / "oi.json") or {}
    oi_by = {}
    for r in oi.get("rows", []):
        oi_by.setdefault(r.get("symbol"), []).append(r)

    r, r_src = risk_free_rate()
    dy = div_yields()
    print(f"risk-free {r*100:.2f}% from {r_src} | dividend yields for {len(dy)} symbols",
          flush=True)

    files = sorted(RAW.glob("*.json"))
    raws = {}
    for f in files:
        j = _load_json(f)
        if j and j.get("symbol") and not j.get("no_chain"):
            raws[j["symbol"]] = j
    syms = [s for s in raws if s in opt_by]
    print(f"chains {len(raws)} | matched to options.json {len(syms)}", flush=True)
    if not syms:
        print("ABORT: no symbols with both a chain and an options row", flush=True)
        return 1

    sched = exdiv_schedule(syms)
    nd = sum(1 for v in sched.values() if v["basis"] == "declared")
    print(f"ex-dividend schedules {len(sched)} ({nd} declared, {len(sched)-nd} projected)",
          flush=True)
    yz = yang_zhang_map(syms)
    horizons = {s: raws[s].get("near_dte") for s in syms}
    tails = empirical_tails(syms, horizons)
    for s, t in tails.items():
        yz.setdefault(s, {})["hist"] = t
    print(f"realized vol for {len(yz)} | empirical tails for {len(tails)}", flush=True)

    today = dt.date.today()
    as_of = opts.get("as_of") or str(today)
    rows = []
    for s in sorted(syms):
        try:
            row = build_row(s, raws[s], opt_by[s], oi_by.get(s, []),
                            r, dy.get(s, 0.0), yz, today, sched.get(s))
        except Exception as e:                                # noqa: BLE001
            print(f"  {s}: {type(e).__name__} {e}", flush=True)
            continue
        if row:
            rows.append(row)

    filled = {k: sum(1 for x in rows if x.get(k))
              for k in ("am_prem_c", "smile_atm", "earn_iv", "rn_skew", "rv_yz", "n_div")}
    print(f"rows {len(rows)} | populated {filled}", flush=True)

    OUT.write_text(json.dumps({
        "as_of": as_of,
        "r_free_src": r_src,
        "method": (
            "Five models over one row per symbol. PRICER: Bjerksund-Stensland 2002 "
            "American vs Black-Scholes European, real risk-free rate from the "
            "TradingView 13-week bill. CALLS use the REAL discrete ex-dividend "
            "schedule from the TradingView scanner via Black's approximation, because a "
            "continuous yield cannot create an early-exercise incentive and prints 0% for "
            "every payer; where the next ex-date is undeclared it is projected one quarter "
            "on from the most recent, which reproduced the declared date to a median 1 day "
            "across the 178 names carrying both. SMILE: "
            "weighted quadratic in log-moneyness fitted to OTM strikes only, weights "
            "sqrt(open interest), wings held FLAT beyond the observed strikes. DENSITY: "
            "Breeden-Litzenberger second derivative of the fitted call curve, on a "
            "[0.3x, 3.0x] grid because a narrower one truncates the tail and understates "
            "skew. EVENT: scheduled-date jump decomposition across the two expiries, "
            "null unless their earnings counts differ. EDGE: Yang-Zhang realized vol "
            "against close-to-close, and empirical +/-10% frequency at each name's own "
            "near-expiry horizon against the risk-neutral probability. NOTHING HERE HAS "
            "A MEASURED FORWARD BASE RATE — these are better measurements, not proven "
            "edges."),
        "rows": rows,
    }, separators=(",", ":"), allow_nan=False))
    print(f"wrote {OUT} ({OUT.stat().st_size/1024:.0f} KB)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
