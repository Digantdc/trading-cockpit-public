#!/usr/bin/env python3
"""🛢 Commodities -> your equities: insight engine -> data/insights/commodities.json
(feed contract, macro_insights/FEED_SCHEMA.md §1).

Reads: data/xasset_history.parquet (final bars only, ~20 symbols via pyarrow
filters, from 2019), the measured rows in data/insights_basetable_commodities.json
(written weekly by `python3 pipeline/baserates/commodities.py`), the other faces'
basetable parts (for the cross-face Benjamini-Hochberg q), web/data/commodities.json
(settled session date, cross-check) and data/ohlcv.parquet (only the ~45 tickers
of the transmission tables, last ~70 days). No network, no IBKR. ~1-2 s.
Never raises out of main(): on any error it writes {status:'failed', error}.

What it says (owner: SG-based, SGD/INR base, holds NO commodity sleeve):
  * No VALIDATED forecasting term exists on this face (oil-month and OVX rules
    are PROVISIONAL at best, curve/carry/momentum/COT/Cu-Au/oil->rupee NULL), so
    the verdict is a neutral STATE LINE (label null): facts + percentiles.
  * Transmission: measured same-week betas (after the market) of equities to
    Brent / copper / gold -> "what this month's commodity move maps to" vs the
    stock's actual after-market move. Co-movement, not a forecast; the gap is
    DESCRIPTIVE (its reversion is unmeasured). Owner rows are private:true.
  * OVX (oil implied vol) dip odds, tested raw AND against a vol-matched day.
"""
from __future__ import annotations

import datetime as _dt
import glob
import json
import math
import os
import sys
import time
import traceback
from pathlib import Path

PIPE = Path(__file__).resolve().parent
ROOT = PIPE.parent
if str(PIPE) not in sys.path:
    sys.path.insert(0, str(PIPE))

OUT = ROOT / "data" / "insights" / "commodities.json"
PART = ROOT / "data" / "insights_basetable_commodities.json"
GLOBAL_BT = ROOT / "data" / "insights_basetable.json"
FEED = ROOT / "web" / "data" / "commodities.json"
OHLCV = ROOT / "data" / "ohlcv.parquet"
FACE = "commodities"
EX = 10_000  # worked-example position size, S$
DRV_NAME = {"BRN": "Brent", "HG": "Copper", "GC": "Gold", "CL": "WTI crude"}
MKT_NAME = {"AMEX:SPY": "S&P 500 (SPY)", "NSE:NIFTY": "Nifty", "TVC:KOSPI": "KOSPI", "TVC:HSI": "Hang Seng",
            "TVC:NI225": "Nikkei", "TWSE:TAIEX": "Taiex", "TVC:STI": "STI"}
FRESH_INPUTS = ["NYMEX:CL1!", "ICEEUR:BRN1!", "COMEX:HG1!", "COMEX:GC1!", "NYMEX:NG1!", "CBOE:OVX", "CBOE:GVZ",
                "AMEX:XLE", "AMEX:SPY", "NSE:NIFTY", "FX_IDC:USDINR"]


def _utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _trade_day(label):
    """The trade date the face's last NYMEX bar settled on, for the block's reported as_of.

    The cross-asset store files an evening-open futures bar under its open + 6 h. When that day is a US exchange
    holiday, CME has no trade date for it: the Globex session runs on into the next US session and TradingView
    prints ONE bar. On 2026-11-28 the bar that opened 2026-11-25 23:00 UTC, filed under Thanksgiving (Thu 11-26),
    carried Friday 11-27's settlement. Reporting the holiday label left this face, and so macro_insights (dated by
    its oldest face), "stranded" at 11-26 until the next week's close. Only the reported date moves (the series
    and every window stay on the store's labels), only for a holiday label, and only once that next session has
    settled. Every past holiday keeps the store's convention."""
    import pandas as pd
    try:
        import market_calendar as mc
        d = pd.Timestamp(label).normalize()
        if d.weekday() >= 5 or mc.is_us_session(d):
            return label
        n = d + pd.Timedelta(days=1)
        while not mc.is_us_session(n):
            n += pd.Timedelta(days=1)
        return n if n <= pd.Timestamp(mc.last_settled_us_session()).normalize() else label
    except Exception:                       # noqa: BLE001 — the label is never worse than before
        return label


def _atomic(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=str, ensure_ascii=False))
    os.replace(tmp, path)


def _fin(x):
    return x is not None and not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))


def _r(x, nd=4):
    return round(float(x), nd) if _fin(x) else None


def _pc(x, nd=1, sign=True):
    if not _fin(x):
        return "n/a"
    return f"{x * 100:+.{nd}f}%" if sign else f"{x * 100:.{nd}f}%"


def _pp(x, nd=1):
    return "n/a" if not _fin(x) else f"{x * 100:+.{nd}f} pp"


def _ord(p):
    if not _fin(p):
        return "n/a"
    n = int(round(p))
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf}"


def _ci_txt(ci, scale=100.0, nd=1, unit=""):
    if not ci or ci[0] is None:
        return "n/a"
    return f"[{ci[0] * scale:+.{nd}f}, {ci[1] * scale:+.{nd}f}]{unit}"


# ================================================================ evidence
def load_evidence(BR, CM):
    """Commodities evidence with a q_bh across every basetable part on disk (all
    faces). Prefer the global basetable when it holds all our rows with the
    current rule hashes and is at least as new as our part."""
    part = json.loads(PART.read_text()) if PART.exists() else None
    cur = {r["id"]: BR.hash_rule(r) for r in CM.RULES}
    glob_bt = BR.read_basetable(GLOBAL_BT) if GLOBAL_BT.exists() else None
    if glob_bt and part:
        gev = BR.evidence_for(FACE, glob_bt)
        if (set(cur) <= set(gev) and all(gev[k].get("rule_hash") == h for k, h in cur.items())
                and str(glob_bt.get("measured_at") or "") >= str(part.get("measured_at") or "")):
            return gev, {"scope": "global basetable", "measured_at": glob_bt.get("measured_at"),
                         "n_tests_bh": glob_bt.get("n_tests_bh"), "part": part}
    if not part:
        raise RuntimeError("no basetable part: run python3 pipeline/baserates/commodities.py")
    by_face, faces = {}, []
    for f in sorted(glob.glob(str(ROOT / "data" / "insights_basetable_*.json"))):
        try:
            p = json.loads(Path(f).read_text())
            face = p.get("face") or Path(f).stem.replace("insights_basetable_", "")
            if face in BR.FACES and p.get("evidence"):
                by_face[face] = p["evidence"]
                faces.append(face)
        except Exception:
            continue
    t = BR.assemble(by_face, part.get("measured_at"))
    ev = BR.evidence_for(FACE, t)
    for e in ev.values():
        e["q_scope"] = "BH across basetable parts: " + ",".join(faces)
    return ev, {"scope": "parts:" + ",".join(faces), "measured_at": part.get("measured_at"),
                "n_tests_bh": t.get("n_tests_bh"), "part": part}


# ================================================================== data
def _last_pctl(s, window):
    """Percentile (0-100) of the latest value within its trailing `window`
    observations (inclusive): the same number rolling_pctl gives for today."""
    s = s.dropna()
    if len(s) < 2:
        return None
    w = s.iloc[-window:]
    return round(float((w <= w.iloc[-1]).mean() * 100.0), 1)


def _move_1m(s, start, end, log=True):
    """Move from the last value on/before `start` to the last value on/before
    `end` (each series on its own calendar). start = the session 21 WTI
    sessions before as_of, so every row spans the same dates as the driver."""
    import numpy as np
    s = s.dropna()
    s = s[s.index <= end]
    a = s[s.index <= start]
    if s.empty or a.empty or a.iloc[-1] <= 0 or s.iloc[-1] <= 0:
        return None
    r = float(np.log(s.iloc[-1] / a.iloc[-1]))
    return r if log else math.expm1(r)


def _ohlcv(tickers, start):
    import pandas as pd
    import pyarrow.parquet as pq
    tickers = sorted(set(tickers))
    if not tickers:
        return pd.DataFrame()
    t = pq.read_table(OHLCV, columns=["symbol", "date", "close"],
                      filters=[("symbol", "in", tickers), ("date", ">=", pd.Timestamp(start))]).to_pandas()
    if t.empty:
        return pd.DataFrame()
    t["date"] = pd.to_datetime(t["date"]).dt.normalize()
    return t.pivot_table(index="date", columns="symbol", values="close", aggfunc="last").sort_index()


# =================================================================== build
def build(today=None) -> dict:
    import numpy as np
    import pandas as pd
    import insights_lib as L
    import baserates as BR
    import xasset_store as XS
    from baserates import commodities as CM

    now = pd.Timestamp(today or _dt.date.today()).normalize()
    reg = XS.registry()
    ev, bt = load_evidence(BR, CM)
    part = bt["part"] or {}
    cur_hash = {r["id"]: BR.hash_rule(r) for r in CM.RULES}
    hash_bad = [k for k, h in cur_hash.items() if k in ev and ev[k].get("rule_hash") != h]
    missing = [k for k in cur_hash if k not in ev]
    for k in hash_bad:
        ev[k]["stale"] = True
    q_scope = next((e.get("q_scope") for e in ev.values() if e.get("q_scope")), bt["scope"])
    for e in ev.values():  # feed budget: drop per-row bookkeeping the drawer does not show
        e.pop("q_scope", None)
        e.pop("ledger", None)

    # ---- inputs (store, own calendars, final bars only)
    roots = ["CL", "BRN", "NG", "HG", "GC"]
    syms = [s for r in roots for s in CM.FUT[r]] + ["CBOE:OVX", "CBOE:GVZ", "AMEX:XLE", "AMEX:SPY", "NSE:NIFTY",
                                                 "NSE:CNXENERGY", "NSE:CNXMETAL", "AMEX:GDX", "FX_IDC:USDINR",
                                                 "TVC:KOSPI", "TVC:HSI", "TVC:NI225", "TWSE:TAIEX", "TVC:STI"]
    w = L.load(syms, start="2019-01-01")
    lv = {s: w[s].dropna() for s in syms if s in w.columns}
    idx = {}
    for r in roots:
        u, a = CM.FUT[r]
        idx[r] = CM.rf_index(CM.roll_free(lv[a], lv[u]))
    as_of = lv["NYMEX:CL1!"].index[-1]
    end = as_of

    # ---- today's readings
    cal = idx["CL"].dropna().index  # one calendar (NYMEX) so every 1M figure spans the same dates
    idxc = {r: idx[r].reindex(cal, method="ffill") for r in roots}
    m21 = {r: (idxc[r] / idxc[r].shift(21) - 1) for r in roots}  # roll-free 21-session move
    oil = {"move": _r(m21["CL"].dropna().iloc[-1], 6), "pctl5y": _last_pctl(m21["CL"], 1260)}
    brent_1m = _r(m21["BRN"].dropna().iloc[-1], 6)
    p_oil = CM.RULE["cm_oilm_nsenergy"]["params"]
    oil_on = _fin(oil["pctl5y"]) and oil["pctl5y"] >= p_oil["thr_pctl"]
    p_ovx = CM.RULE["cm_ovx_xle"]["params"]
    ovx = lv["CBOE:OVX"]
    ovx_v, ovx_p = _r(ovx.iloc[-1], 2), _last_pctl(ovx, p_ovx["pctl_window"])
    ovx_on = _fin(ovx_p) and ovx_p >= p_ovx["thr_pctl"]
    gvz = lv["CBOE:GVZ"]
    gvz_v, gvz_p = _r(gvz.iloc[-1], 2), _last_pctl(gvz, 756)
    moves = {r: {"move": _r(m21[r].dropna().iloc[-1], 6), "pctl5y": _last_pctl(m21[r], 1260)} for r in roots}
    cl_px = _r(lv["NYMEX:CL1!"].iloc[-1], 2)
    band_1m = _r(ovx_v / 100 / math.sqrt(12), 4) if _fin(ovx_v) else None

    # feed cross-check (settled session of the board below)
    feed_note, feed_sd = None, None
    try:
        feed = json.loads(FEED.read_text())
        feed_sd = feed.get("session_date")
        clr = next((x for x in feed.get("rows", []) if x.get("root") == "CL"), None)
        if clr and _fin(clr.get("price")) and _fin(cl_px) and abs(clr["price"] / cl_px - 1) > 0.02:
            feed_note = f"board CL {clr['price']} vs store {cl_px} ({clr.get('session_date')})"
    except Exception as e:  # the board feed is a cross-check only
        feed_note = f"commodities.json unreadable: {type(e).__name__}"

    # ---- transmission rows (baskets public, owner private)
    tx = part.get("transmission") or {}
    owner = tx.get("owner") or []
    px = _ohlcv([m for k in ("OMC", "UPSTREAM", "PAINTS", "FCX") for m in CM.BASKETS[k][0]]
                + [r["ticker"] for r in owner], end - pd.Timedelta(days=75))
    for k in ("OMC", "UPSTREAM", "PAINTS", "FCX"):
        lv["B:" + k] = CM.basket_level(px, CM.BASKETS[k][0]) if not px.empty else pd.Series(dtype=float)
    start = idx["CL"].dropna().index[-22]  # 21 WTI sessions back: the same window as the state line
    drv_move = {k: _move_1m(idxc[k], start, end) for k in ("BRN", "HG", "GC")}

    def tx_row(t, s, r, label, lab_ev, private):
        y = _move_1m(s, start, end)
        m = _move_1m(lv[r["market"]], start, end) if r.get("market") in lv else None
        d = drv_move.get(r["driver"])
        if not (_fin(y) and _fin(m) and _fin(d)):
            return None
        implied = r["beta"] * d
        actual = y - r.get("beta_m", 0.0) * m
        return {"exposure": label, "driver": DRV_NAME[r["driver"]],
                "vs": MKT_NAME.get(r["market"], r["market"]), "beta": _r(r["beta"], 2),
                "ci": f"[{r['ci'][0]:+.2f}, {r['ci'][1]:+.2f}]",
                "halves": (f"{r['h1']:+.2f} / {r['h2']:+.2f}" if _fin(r.get("h1")) else "n/a"),
                "driver_1m": _r(math.expm1(d), 6), "implied": _r(math.expm1(implied)),
                "actual": _r(math.expm1(actual)), "gap": _r(math.expm1(actual) - math.expm1(implied)),
                "label": lab_ev, "private": private, "_abs": abs(implied)}

    basket_rows = []
    for r in tx.get("baskets") or []:
        e = ev.get(r["evidence_id"], {})
        if not r.get("stable"):
            continue
        rr = dict(r, h1=(e.get("split_half") or [None, None])[0], h2=(e.get("split_half") or [None, None])[1])
        row = tx_row(r["ticker"], lv.get(r["ticker"], pd.Series(dtype=float)), rr, r["label"],
                     e.get("label", "n/a") + (" (weight)" if e.get("label") else ""), False)
        if row:
            row["evidence_id"] = r["evidence_id"]
            row["material"] = bool(r.get("material"))
            basket_rows.append(row)
    basket_rows.sort(key=lambda x: -x["_abs"])
    owner_rows = []
    for r in owner:
        if r["ticker"] not in px.columns:
            continue
        row = tx_row(r["ticker"], px[r["ticker"]], r, r["ticker"], "screen pass", True)
        if row:
            row["lists"] = ", ".join(r.get("sources") or [])[:60]
            owner_rows.append(row)
    owner_rows.sort(key=lambda x: -x["_abs"])
    n_owner_kept = len(owner_rows)
    owner_rows = owner_rows[:15]  # feed budget: the 15 largest read-throughs today
    for x in basket_rows + owner_rows:
        x.pop("_abs", None)

    # ---- evidence shortcuts
    def E(k):
        return ev.get(k) or {}

    def lab(k):
        return E(k).get("label", "n/a")

    xle, xle_vm = E("cm_ovx_xle"), E("cm_ovx_xle_vm")
    omc, nif, nif_vm = E("cm_ovx_omc"), E("cm_ovx_nifty"), E("cm_ovx_nifty_vm")
    band = E("cm_ovx_band")
    oilm = E("cm_oilm_nsenergy")
    inr_tx, inr_m = E("cm_tx_brn_usdinr"), E("cm_oilm_usdinr")
    gdx = E("cm_tx_gc_gdx")
    by_id = {x["evidence_id"]: x for x in basket_rows}

    # ---- verdict: neutral STATE LINE (no VALIDATED forecasting term on this face)
    validated_terms = [k for k in ("cm_oilm_nsenergy", "cm_ovx_xle") if lab(k) == "VALIDATED"]
    oil_txt = (f"Oil (WTI, roll-free) {_pc(oil['move'])} in a month ({_ord(oil['pctl5y'])} pct of 5y), "
               f"Brent {_pc(brent_1m)}")
    vol_txt = f"oil implied vol OVX {ovx_v:.1f} at its {_ord(ovx_p)} pct of 3y"
    met_txt = (f"gold {_pc(moves['GC']['move'])} ({_ord(moves['GC']['pctl5y'])} pct), "
               f"copper {_pc(moves['HG']['move'])} ({_ord(moves['HG']['pctl5y'])} pct)")
    state_line = (f"{oil_txt}; {vol_txt}; {met_txt}. "
                  + ("No validated equity signal from these moves themselves." if not validated_terms else ""))
    tone = "amber" if (ovx_on or oil_on or hash_bad or missing) else "neutral"
    # equity line with a worked number: the largest stable read-through in his markets
    xr = by_id.get("cm_tx_brn_xle")
    top2 = [x for x in basket_rows if x.get("material")][:2]
    if top2:
        a = top2[0]
        amt = EX * a["implied"]
        parts = [f"{x['exposure'].split(' (')[0]} {_pp(x['implied'])} vs the {x['vs'].split(' (')[0]} "
                 f"({x['driver']} {_pc(x['driver_1m'])})" for x in top2]
        eq_line = (f"For your equities: at measured same-week weights this month's commodity moves map to "
                   f"{' and '.join(parts)}: co-movement, not a forecast. On a S${EX:,.0f} "
                   f"{a['exposure'].split(' (')[0]} position {_pp(a['implied'])} is about "
                   f"{'-' if amt < 0 else '+'}S${abs(amt):,.0f}. The rupee translation of your India book is not "
                   f"measurably tied to oil.")
    else:
        eq_line = "For your equities: no transmission weights available today (basetable rows missing)."
    terms = [
        {"id": "cm_oilm_nsenergy", "name": "Oil 1-month move (WTI, roll-free), pct of 5y",
         "value": oil["pctl5y"], "state": "big-oil-month rule ON" if oil_on else "off", "input": "NYMEX:CL1!@adj"},
        {"id": "cm_ovx_xle", "name": "OVX (oil implied vol), pct of 3y", "value": ovx_p,
         "state": "high (>= 80th)" if ovx_on else "normal", "input": "CBOE:OVX"},
    ]
    verdict = {"label": None, "tone": tone, "text": state_line, "equity_line": eq_line, "terms": terms}

    # ---- findings (<= 5), live ones first
    F = []
    ovx_today = f"OVX {ovx_v:.1f}, {_ord(ovx_p)} pct of 3y ({'high' if ovx_on else 'below the 80th'})"
    F.append({"id": "cm_f_ovx_risk", "title": ("Oil vol high: dips likelier, mostly priced" if ovx_on
                                                else "Oil vol normal: no oil-vol dip flag"),
              "plain": (f"OVX is CBOE's index of the volatility oil options are pricing for the next month; today it is "
                        f"{ovx_v:.1f}, the {_ord(ovx_p)} percentile of 3 years. On days it sat at or above its 80th "
                        f"percentile, XLE (US energy ETF) fell 7% or more below that day's close within a month "
                        f"{_pc(xle.get('mean'), 0, False)} of the time vs {_pc(xle.get('base'), 0, False)} on all days "
                        f"(OMCs {_pc(omc.get('mean'), 0, False)} vs {_pc(omc.get('base'), 0, False)}, Nifty "
                        f"{_pc(nif.get('mean'), 0, False)} vs {_pc(nif.get('base'), 0, False)}; both legs are "
                        f"weaker, labelled {omc.get('label')} / {nif.get('label')}: a 90% interval only or a failed "
                        f"multiple-testing check). "
                        + L.split_half_note(xle.get("split_half"), xle.get("diff"), fmt=lambda x: f"{x * 100:+.1f} pp")
                        + f" Against a day with the "
                        f"same recent realised volatility (vol-matched), the XLE gap shrinks to "
                        f"{_pp(xle_vm.get('diff'))}, CI {_ci_txt(xle_vm.get('ci'))} pp, i.e. not distinguishable from 0."),
              "implication": ("For your equities: expect wider swings in energy producers and Indian fuel retailers "
                              "while OVX is high, but an ATR-based stop already sizes for that recent volatility; no "
                              "extra size cut is supported by the data. Worked: a 7% dip on a S$10,000 XLE position is "
                              "S$700."),
              "evidence_id": "cm_ovx_xle", "live": bool(ovx_on), "today": ovx_today})
    if xr:
        rows_txt = "; ".join(f"{x['exposure'].split(' (')[0]} {_pp(x['implied'])} implied vs {_pp(x['actual'])} actual"
                             for x in basket_rows[:3])
        F.append({"id": "cm_f_transmission", "title": "What this month's commodity moves map to",
                  "plain": (f"Beta after market = the extra % a stock moves per 1% commodity move in the same week, beyond "
                            f"what its own market explains (measured weekly, 2010/2016 to now, and re-measured over the "
                            f"last 3 years). Brent {_pc(drv_move['BRN'] and math.expm1(drv_move['BRN']))}, copper "
                            f"{_pc(drv_move['HG'] and math.expm1(drv_move['HG']))}, gold "
                            f"{_pc(drv_move['GC'] and math.expm1(drv_move['GC']))} over the month give: {rows_txt}."),
                  "implication": ("For your equities: part of an energy, paint, OMC, metal or miner stock's month is the "
                                  "commodity, not the company; judge the after-market remainder. The implied-vs-actual "
                                  "gap is descriptive: whether it closes later has not been measured."),
                  "evidence_id": basket_rows[0]["evidence_id"], "live": True,
                  "today": f"XLE implied {_pp(xr['implied'])}, actual {_pp(xr['actual'])} vs SPY"})
    F.append({"id": "cm_f_rupee", "title": "Oil does not move the rupee",
              "plain": (f"A common belief is that oil up means a weaker rupee (India imports most of its oil). In our "
                        f"weekly data since 2010 the beta of USD/INR to Brent is {(inr_tx.get('diff') or 0):+.3f} "
                        f"(95% CI {_ci_txt(inr_tx.get('ci'), 1, 3)}): a 10% Brent week goes with about "
                        f"{(inr_tx.get('diff') or 0) * 10:+.2f}% on USD/INR, indistinguishable from zero. After oil's "
                        f"biggest months USD/INR rose {_pc(inr_m.get('mean'))} over the next quarter vs "
                        f"{_pc(inr_m.get('base'))} on all days (CI of the gap {_ci_txt(inr_m.get('ci'))} pp)."),
              "implication": (f"For your equities: an oil spike is not a reason to hedge the INR translation of your "
                              f"India book or to trim it on currency grounds; on S${EX:,.0f} of Nifty exposure the measured "
                              f"oil-driven FX effect rounds to S$0."),
              "evidence_id": "cm_tx_brn_usdinr", "live": True,
              "today": f"Brent {_pc(brent_1m)} in a month"})
    F.append({"id": "cm_f_oil_month", "title": "Big oil month: NSE Energy tilt, unconfirmed",
              "plain": (f"Rule: WTI's 21-session roll-free move at or above its trailing-5-year 80th percentile "
                        f"(today {_ord(oil['pctl5y'])}: {'ON' if oil_on else 'off'}). After such months NSE Energy beat "
                        f"the Nifty by {_pp(oilm.get('diff'))} over the next quarter (n {oilm.get('n_eff')} "
                        f"non-overlapping quarters, {oilm.get('n_episodes')} episodes), 95% CI "
                        f"{_ci_txt(oilm.get('ci'))} pp; it clears only a 90% interval, so it is a tilt, not a signal."),
              "implication": ("For your equities: no change to India energy weights on this alone; it is context for an "
                              "existing Reliance/ONGC-type position, not a reason to add."),
              "evidence_id": "cm_oilm_nsenergy", "live": bool(oil_on),
              "today": f"WTI {_pc(oil['move'])} in 21 sessions, {_ord(oil['pctl5y'])} pct of 5y"})
    if gdx:
        gr = by_id.get("cm_tx_gc_gdx")
        F.append({"id": "cm_f_miners", "title": "Gold miners are a leveraged gold bet",
                  "plain": (f"GDX (gold-miners ETF) moves {gdx.get('diff', 0):.2f}% per 1% gold move beyond the S&P 500 "
                            f"(95% CI {_ci_txt(gdx.get('ci'), 1, 2)}, halves "
                            f"{(gdx.get('split_half') or [0, 0])[0]:.2f} / {(gdx.get('split_half') or [0, 0])[1]:.2f})."
                            + (f" Gold's {_pc(gr['driver_1m'])} month maps to {_pp(gr['implied'])}; GDX actually did "
                               f"{_pp(gr['actual'])} after the market." if gr else "")),
                  "implication": (f"For your equities: a S${EX:,.0f} gold-miner position carries roughly "
                                  f"S${EX * gdx.get('diff', 0):,.0f} of gold exposure on top of its equity risk."),
                  "evidence_id": "cm_tx_gc_gdx", "live": True,
                  "today": f"gold {_pc(moves['GC']['move'])} in a month"})
    F.append({"id": "cm_f_band", "title": "Oil options usually overprice the move",
              "plain": (f"OVX/sqrt(12) is the 1-month one-standard-deviation range oil options imply (today "
                        f"+/-{_pc(band_1m, 1, False)}, about +/-${(cl_px or 0) * (band_1m or 0):.1f} on WTI). WTI stayed "
                        f"inside it {_pc(band.get('mean'), 1, False)} of the time vs the 68.3% a fair price implies "
                        f"(n {band.get('n')}, {band.get('n_eff')} non-overlapping months; the non-overlapping check "
                        f"alone spans the fair rate)."),
              "implication": ("For your equities: when you read an oil-driven range for energy names, the options-implied "
                              "move is usually an upper-end estimate, not the typical outcome."),
              "evidence_id": "cm_ovx_band", "live": True, "today": f"band +/-{_pc(band_1m, 1, False)}"})
    order = ["cm_f_ovx_risk", "cm_f_transmission", "cm_f_rupee", "cm_f_oil_month", "cm_f_miners", "cm_f_band"]
    live_first = sorted(F, key=lambda f: (not f["live"], order.index(f["id"])))
    findings = live_first[:5]
    fids = {f["id"] for f in findings}

    # ---- recs (<= 4). None of this face's FORECAST rules is VALIDATED+material,
    # so every rec is worded as context; only the exposure weights are VALIDATED.
    recs = []
    if owner_rows and "cm_f_transmission" in fids:
        top = owner_rows[:5]
        recs.append({"rank": 1, "text": ("Of your names, these carry a material, stable commodity beta: "
                                         + ", ".join(f"{x['exposure']} ({x['driver']} {x['beta']:+.2f})" for x in top)
                                         + ". Read their month net of the commodity (table) before adding or trimming."),
                     "finding_ids": ["cm_f_transmission"], "applies_to": [x["exposure"] for x in top], "private": True})
    if "cm_f_ovx_risk" in fids:
        recs.append({"rank": len(recs) + 1, "text": (
            "Oil vol is " + ("high" if ovx_on else "normal") + ": keep ATR-based stops on energy and Indian fuel names; "
            "the data do not support a further size cut beyond what recent volatility already sets (context, "
            "not a measured edge)."), "finding_ids": ["cm_f_ovx_risk"], "applies_to": ["XLE", "BPCL", "IOC", "HINDPETRO"],
            "private": False})
    if "cm_f_rupee" in fids:
        recs.append({"rank": len(recs) + 1, "text": ("Do not add an INR hedge or trim India because oil spiked; the "
                                                     "measured oil-to-rupee link is nil (tested, no edge)."),
                     "finding_ids": ["cm_f_rupee"], "applies_to": ["NIFTY", "USDINR"], "private": False})
    if "cm_f_miners" in fids:
        recs.append({"rank": len(recs) + 1, "text": ("Count a gold-miner position as about "
                                                     f"{gdx.get('diff', 0):.1f}x its value in gold exposure when "
                                                     "checking how much gold risk the book carries."),
                     "finding_ids": ["cm_f_miners"], "applies_to": ["GDX", "NEM"], "private": False})
    recs = recs[:4]

    # ---- tables
    tx_cols = [
        {"key": "exposure", "label": "Exposure", "fmt": "text", "tip": "Stock, basket or ETF"},
        {"key": "driver", "label": "Driver", "fmt": "text", "tip": "Commodity whose weekly move it tracks"},
        {"key": "beta", "label": "β after mkt", "fmt": "num2",
         "tip": "Extra % move per 1% driver move in the same week, beyond its own market (trailing 3 years)"},
        {"key": "ci", "label": "95% CI", "fmt": "text", "tip": "Block-bootstrap interval of the 3-year beta"},
        {"key": "halves", "label": "Halves", "fmt": "text",
         "tip": "Beta in the first / second half of the full history; same sign = stable"},
        {"key": "driver_1m", "label": "Driver 1M", "fmt": "pct1", "tip": "Driver's roll-free move over the last month"},
        {"key": "implied", "label": "Implied", "fmt": "pct1", "tip": "β × driver move: what the month maps to"},
        {"key": "actual", "label": "Actual after mkt", "fmt": "pct1",
         "tip": "Stock's 1-month move minus its market-beta share of the market's move"},
        {"key": "gap", "label": "Gap", "fmt": "pct1",
         "tip": "Actual minus implied. DESCRIPTIVE: whether a gap closes later is unmeasured"},
        {"key": "label", "label": "Label", "fmt": "text", "tip": "Evidence label of the full-history weight"},
    ]
    tables = [
        {"id": "cm_transmission", "title": "What this month's commodity moves map to (evidence baskets)",
         "columns": tx_cols, "rows": basket_rows, "private": False,
         "note": ("Same-week co-movement, not a forecast. Rows shown only when the 3-year and full-history betas share "
                  "a sign. Implied/gap are DESCRIPTIVE. Baskets are today's members (survivorship).")},
        {"id": "cm_transmission_owner", "title": "Your names with a material commodity beta",
         "columns": tx_cols[:9] + [{"key": "lists", "label": "Lists", "fmt": "text",
                                    "tip": "Your watchlists / current picks holding it"}],
         "rows": owner_rows, "private": True,
         "note": ((tx.get("owner_screen") or {}).get("rule", "") + f". Screened {(tx.get('owner_screen') or {}).get('tests')}"
                  f" ticker-driver pairs; {n_owner_kept} tickers pass, the {len(owner_rows)} largest read-throughs "
                  "today are shown.")},
    ]
    dip_rows = []
    for k, name, vm in [("cm_ovx_xle", "XLE (US energy)", "cm_ovx_xle_vm"), ("cm_ovx_omc", "OMCs (BPCL, IOC, HPCL)", None),
                        ("cm_ovx_nifty", "Nifty", "cm_ovx_nifty_vm"), ("cm_ovx_spy", "SPY", None),
                        ("cm_ovx_nsenergy", "NSE Energy", None)]:
        e = E(k)
        if not e:
            continue
        v = E(vm) if vm else {}
        dip_rows.append({"target": name, "odds_high": _r(e.get("mean")), "odds_all": _r(e.get("base")),
                         "diff": _r(e.get("diff")), "ci": _ci_txt(e.get("ci"), unit=" pp"),
                         "vm_diff": _r(v.get("diff")) if v else None,
                         "vm_ci": _ci_txt(v.get("ci"), unit=" pp") if v else "n/a",
                         "n_eff": e.get("n_eff"), "episodes": e.get("n_episodes"), "label": e.get("label"),
                         "evidence_id": k})
    tables.append({"id": "cm_ovx_dip_odds", "title": "OVX high (>= 80th pct of 3y): odds of a >= 7% dip within a month",
                   "columns": [
                       {"key": "target", "label": "Target", "fmt": "text", "tip": ""},
                       {"key": "odds_high", "label": "OVX high", "fmt": "pct1",
                        "tip": "Share of OVX-high days followed by a >= 7% close-to-close dip within 21 sessions"},
                       {"key": "odds_all", "label": "All days", "fmt": "pct1", "tip": "Same, every day"},
                       {"key": "diff", "label": "Diff", "fmt": "pct1", "tip": "OVX high minus all days"},
                       {"key": "ci", "label": "95% CI", "fmt": "text", "tip": "Block bootstrap, block 21"},
                       {"key": "vm_diff", "label": "vs vol-matched", "fmt": "pct1",
                        "tip": "Diff vs days in the same tercile of the target's own trailing 21-day volatility"},
                       {"key": "vm_ci", "label": "95% CI (matched)", "fmt": "text", "tip": ""},
                       {"key": "episodes", "label": "Episodes", "fmt": "int", "tip": "Separate OVX-high spells"},
                       {"key": "label", "label": "Label", "fmt": "text", "tip": "Code-assigned"}],
                   "rows": dip_rows, "private": False,
                   "note": ("Signal moved to the next session (OVX closes after the equity close). Stated as dip odds, "
                            "never a size multiplier; the vol-matched column is the test that matters for an "
                            "ATR-sized book. Calibration: WTI stayed inside the OVX 1-sigma month band "
                            f"{_pc(band.get('mean'), 1, False)} of the time vs 68.3% fair ({band.get('label')}): oil "
                            "options usually price a bigger move than oil makes.")})

    # ---- chips
    since3 = as_of - pd.DateOffset(years=3)
    since5 = as_of - pd.DateOffset(years=5)
    chips = [L.chip("ovx", "OVX (oil implied vol), pct of 3y", ovx, since=since3, nd=2),
             L.chip("gvz", "GVZ (gold implied vol), pct of 3y", gvz, since=since3, nd=2)]
    for r, lab_ in [("CL", "WTI 1M move (roll-free), pct of 5y"), ("BRN", "Brent 1M move, pct of 5y"),
                    ("NG", "Nat gas 1M move, pct of 5y"), ("HG", "Copper 1M move, pct of 5y"),
                    ("GC", "Gold 1M move, pct of 5y")]:
        chips.append(L.chip(f"{r.lower()}_1m", lab_, m21[r], since=since5))

    # ---- freshness
    fresh = []
    for s in FRESH_INPUTS:
        ser = lv.get(s)
        a = ser.index[-1] if ser is not None and len(ser) else None
        fresh.append(L.freshness(a, (reg.get(s) or {}).get("expected_lag_days", 2), now, input=s))
    if not px.empty:
        fresh.append(L.freshness(px.index[-1], 2, now, input="data/ohlcv.parquet"))
    age = BR.basetable_age_days(PART, now) if part.get("measured_at") else None
    fresh.append({"input": "basetable (weekly re-measure)", "as_of": str(part.get("measured_at", ""))[:10] or None,
                  "expected_lag": 8, "age": None if age is None else int(age), "ok": bool(age is not None and age <= 8)})
    if feed_sd:
        fresh.append(L.freshness(feed_sd, 2, now, input="web/data/commodities.json"))
    stale = [f["input"] for f in fresh if not f["ok"]] + [f"rule_hash:{k}" for k in hash_bad] + \
            [f"missing:{k}" for k in missing]

    tested_null = [k for k in ("cm_curve_xle", "cm_xs_carry", "cm_xs_mom", "cm_cot_gold_gdx", "cm_tx_brn_usdinr",
                               "cm_oilm_usdinr", "cm_oilq_usdinr", "cm_cuau_us10y", "cm_cuau_xlb", "cm_oilm_omc",
                               "cm_oilm_xle") if lab(k) == "NULL"]
    block = {
        "face": FACE, "as_of": str(_trade_day(as_of).date()), "built_at_utc": _utc_now(), "status": "ok",
        "verdict": verdict, "findings": findings, "recs": recs, "tables": tables, "chips": chips,
        "tested_null": tested_null, "evidence": ev, "freshness": fresh, "stale": stale,
        "today": {"oil_1m": oil["move"], "oil_pctl5y": oil["pctl5y"], "oil_month_on": bool(oil_on),
                  "brent_1m": brent_1m, "ovx": ovx_v, "ovx_pctl3y": ovx_p, "ovx_high": bool(ovx_on),
                  "gvz": gvz_v, "gvz_pctl3y": gvz_p, "moves_1m": moves, "ovx_band_1m": band_1m, "wti": cl_px,
                  "session_date_board": feed_sd, "cross_check": feed_note},
        "basetable": {"scope": q_scope, "measured_at": bt["measured_at"], "n_tests_bh": bt["n_tests_bh"]},
    }
    return block


def main(argv=None) -> int:
    t0 = time.time()
    try:
        import insights_lib as L
        block = build()
        errs = L.validate_face_block(block, FACE)
        if errs:
            block["status"] = "failed"
            block["error"] = "contract: " + "; ".join(errs)[:800]
        _atomic(OUT, block)
        print(f"engine_commodities_insights: {block['status']} as_of {block['as_of']} "
              f"findings={len(block['findings'])} recs={len(block['recs'])} ev={len(block['evidence'])} "
              f"null={len(block['tested_null'])} stale={block['stale']} {time.time() - t0:.1f}s"
              + (f" ERR {block.get('error')}" if block.get("error") else ""))
    except Exception as e:  # never raise out of main
        blk = {"face": FACE, "as_of": None, "built_at_utc": _utc_now(), "status": "failed",
               "error": f"{type(e).__name__}: {e}"[:500], "trace": traceback.format_exc()[-1500:],
               "verdict": {"label": None, "tone": "amber", "text": "Commodities insight engine failed; see error.",
                           "equity_line": "For your equities: no commodity read-through today (engine failed).",
                           "terms": []},
               "findings": [], "recs": [], "tables": [], "chips": [], "tested_null": [], "evidence": {},
               "freshness": [], "stale": ["engine"]}
        try:
            _atomic(OUT, blk)
        except Exception:
            pass
        print(f"engine_commodities_insights: FAILED {blk['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
