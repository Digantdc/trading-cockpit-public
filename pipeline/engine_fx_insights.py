#!/usr/bin/env python3
"""💱 FX -> your money: insight engine -> data/insights/fx.json (feed contract,
macro_insights/FEED_SCHEMA.md §1).

Reads: data/xasset_history.parquet (final bars only, ~30 symbols via
insights_lib.load), data/fx_series.parquet (HKD and CNY legs only: the deep
store has no FX_IDC:USDHKD / USDCNY yet), web/data/fx.json (as_of cross-check),
the measured rows in data/insights_basetable_fx.json (written by
`python3 pipeline/baserates/fx.py`) and the other faces' basetable parts (for
the cross-face Benjamini-Hochberg q). No network, no IBKR. ~1-2 s. Never raises
out of main(): on any error it writes {status:'failed', error} and exits 0.

Owner: SG-based, SGD/INR base, trades US/India/Asia equities, holds NO FX sleeve,
so every output ends in an equity / currency-translation / risk statement:
  * Verdict: a word only when a VALIDATED term exists (the USD cushion, 2004+ AND
    2016+ vs SGD). The dollar-regime part is a STATE LINE (the strong-dollar
    rule tested NULL).
  * Tables: (1) home-currency translation of 8 markets over 1M/3M/YTD/12M in
    S$ and ₹ (FACT: arithmetic); (2) USD cushion, median across the 21 phases of
    the monthly grid, 2004+ and 2016+ side by side, + hedge cost (3M bills);
    (3) realised-vol range cone with measured hold rates.
  * Chips: each Asian currency's 3-month move vs its own history since 2003.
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

OUT = ROOT / "data" / "insights" / "fx.json"
PART = ROOT / "data" / "insights_basetable_fx.json"
GLOBAL_BT = ROOT / "data" / "insights_basetable.json"
FX_JSON = ROOT / "web" / "data" / "fx.json"
FX_SERIES = ROOT / "data" / "fx_series.parquet"
FACE = "fx"
EX = 100_000  # worked-example position, S$

# (id, label, index symbol, currency) -- the markets he trades that the store verifies
MARKETS = [
    ("us", "US · S&P 500", "TVC:SPX", "USD"),
    ("in", "India · Nifty 50", "NSE:NIFTY", "INR"),
    ("sg", "Singapore · STI", "TVC:STI", "SGD"),
    ("hk", "Hong Kong · Hang Seng", "HSI:HSI", "HKD"),
    ("kr", "Korea · KOSPI", "KRX:KOSPI", "KRW"),
    ("tw", "Taiwan · TAIEX", "TWSE:IX0001", "TWD"),
    ("jp", "Japan · Nikkei 225", "TVC:NI225", "JPY"),
    ("cn", "China · Shanghai Composite", "SSE:000001", "CNY"),
]
STORE_FX = {"SGD", "INR", "JPY", "KRW", "TWD", "CNH", "THB", "IDR", "MYR", "PHP"}   # FX_IDC:USD<ccy> in the store
SERIES_FX = {"HKD", "CNY"}                                                         # from data/fx_series.parquet
CHIP_CCYS = [("SGD", "Singapore dollar"), ("INR", "Indian rupee"), ("JPY", "Japanese yen"), ("KRW", "Korean won"),
             ("TWD", "Taiwan dollar"), ("CNH", "Chinese yuan (offshore CNH)"), ("THB", "Thai baht"),
             ("IDR", "Indonesian rupiah"), ("MYR", "Malaysian ringgit"), ("PHP", "Philippine peso")]
CCY_NAME = dict(CHIP_CCYS, USD="US dollar", HKD="Hong Kong dollar", CNY="Chinese yuan")
CONE = [("SGD", "USD/SGD"), ("INR", "USD/INR"), ("JPY", "USD/JPY"), ("KRW", "USD/KRW"), ("CNH", "USD/CNH (yuan)")]
WINDOWS = [("1m", "1M", 1), ("3m", "3M", 3), ("ytd", "YTD", None), ("12m", "12M", 12)]
RATES = {"US": "TVC:US03MY", "SG": "TVC:SG03MY", "IN": "TVC:IN03MY"}
CHIP_SINCE = "2003-01-01"


def _utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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


CCY_MKT = {"SGD": "Singapore", "INR": "Indian", "JPY": "Japanese", "KRW": "Korean", "TWD": "Taiwan",
           "CNH": "Chinese", "THB": "Thai", "IDR": "Indonesian", "MYR": "Malaysian", "PHP": "Philippine"}


def _mname(label):
    """'India · Nifty 50' -> 'Nifty 50 (India)'."""
    a, _, b = label.partition(" · ")
    return f"{b} ({a})" if b else label


def _slim(o, nd=6):
    """Round floats (fractions keep 6 dp = 0.0001%) and drop per-row q_scope."""
    if isinstance(o, float):
        return round(o, nd) if math.isfinite(o) else None
    if isinstance(o, list):
        return [_slim(x, nd) for x in o]
    if isinstance(o, dict):
        return {k: _slim(v, nd) for k, v in o.items() if k != "q_scope"}
    return o


def _ord(p):
    p = int(round(p))
    suf = "th" if 10 <= p % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(p % 10, "th")
    return f"{p}{suf}"


# ================================================================ evidence
def load_evidence(L, BR, FXR):
    """FX evidence with a q_bh across every basetable part on disk (all faces).
    Prefer the global basetable when it holds all our rows with the current rule
    hashes and is at least as new as our part."""
    part = json.loads(PART.read_text()) if PART.exists() else None
    cur = {r["id"]: BR.hash_rule(r) for r in FXR.RULES}
    glob_bt = BR.read_basetable(GLOBAL_BT) if GLOBAL_BT.exists() else None
    if glob_bt and part:
        gev = BR.evidence_for(FACE, glob_bt)
        if (set(cur) <= set(gev) and all(gev[k].get("rule_hash") == h for k, h in cur.items())
                and str(glob_bt.get("measured_at") or "") >= str(part.get("measured_at") or "")):
            return gev, {"scope": "global basetable", "measured_at": glob_bt.get("measured_at"),
                         "n_tests_bh": glob_bt.get("n_tests_bh"), "part": part}
    if not part:
        return {}, {"scope": "none", "measured_at": None, "n_tests_bh": 0, "part": None}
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


# =================================================================== build
def build(today=None) -> dict:
    import numpy as np
    import pandas as pd
    import insights_lib as L
    import baserates as BR
    from baserates import fx as FXR
    import xasset_store as XS

    today = pd.Timestamp(today or _dt.date.today()).normalize()
    ev, bt = load_evidence(L, BR, FXR)
    reg = XS.registry()

    # ---------------------------------------------------------------- data
    syms = sorted({m[2] for m in MARKETS} | {f"FX_IDC:USD{c}" for c in STORE_FX} | {"TVC:DXY", "AMEX:SPY"}
                  | set(RATES.values()))
    W = L.load(syms, start="2002-06-01", end=str(today.date()))
    S = {s: W[s].dropna() for s in W.columns}
    fxs = pd.read_parquet(FX_SERIES) if FX_SERIES.exists() else pd.DataFrame(columns=["symbol", "date", "value"])
    fxs["date"] = pd.to_datetime(fxs["date"])

    def leg(ccy):
        """Units of `ccy` per 1 USD (session-dated). USD -> None (constant 1)."""
        if ccy == "USD":
            return None
        if ccy in STORE_FX:
            return S.get(f"FX_IDC:USD{ccy}", pd.Series(dtype=float))
        g = fxs[fxs.symbol == ccy].set_index("date")["value"].sort_index()
        return g[g.index <= today].astype(float)

    def at(s, d, limit_days=7):
        """Last print of s on or before d (at most limit_days calendar days stale)."""
        if s is None:
            return 1.0
        x = s[s.index <= d]
        if x.empty or (d - x.index[-1]).days > limit_days:
            return float("nan")
        return float(x.iloc[-1])

    sgd, inr = leg("SGD"), leg("INR")
    fx_asof = sgd.index[-1]

    # ------------------------------------------ table 1: home-currency translation (FACT)
    trows, tinputs = [], {}
    for mid, mlabel, msym, ccy in MARKETS:
        p = S.get(msym)
        if p is None or len(p) < 300:
            continue
        e = p.index[-1]
        row = {"id": mid, "market": mlabel, "index": msym, "ccy": ccy, "as_of": str(e.date())}
        x = leg(ccy)
        for key, lab, months in WINDOWS:
            tgt = pd.Timestamp(e.year - 1, 12, 31) if months is None else e - pd.DateOffset(months=months)
            ps = p[p.index <= tgt]
            if ps.empty:
                continue
            s0 = ps.index[-1]
            loc = float(p.loc[e] / ps.iloc[-1] - 1)
            usd = (1 + loc) * at(x, s0) / at(x, e) - 1
            r_sgd = (1 + usd) * at(sgd, e) / at(sgd, s0) - 1
            r_inr = (1 + usd) * at(inr, e) / at(inr, s0) - 1
            row[f"loc_{key}"], row[f"sgd_{key}"], row[f"inr_{key}"] = _r(loc, 5), _r(r_sgd, 5), _r(r_inr, 5)
            if key == "ytd":
                fxe = (1 + r_sgd) / (1 + loc) - 1
                row["fxeff_ytd"] = _r(fxe, 5)
                row["be_ytd"] = _r(1 / (1 + fxe) - 1, 5)   # local return needed for a flat S$ YTD
                row["ytd_from"] = str(s0.date())
                tinputs[mid] = {"index": msym, "from": str(s0.date()), "to": str(e.date()),
                                "p0": _r(float(ps.iloc[-1]), 4), "p1": _r(float(p.loc[e]), 4),
                                f"usd{ccy.lower()}_0": _r(at(x, s0), 6) if x is not None else 1.0,
                                f"usd{ccy.lower()}_1": _r(at(x, e), 6) if x is not None else 1.0,
                                "usdsgd_0": _r(at(sgd, s0), 6), "usdsgd_1": _r(at(sgd, e), 6),
                                "local": _r(loc, 5), "sgd": _r(r_sgd, 5), "inr": _r(r_inr, 5)}
        trows.append(row)
    trows.sort(key=lambda r: -abs(r.get("fxeff_ytd") or 0))
    tr_by = {r["id"]: r for r in trows}
    ev["fx_fact_translation"] = L.make_fact(
        "fx_fact_translation",
        "Home-currency translation (arithmetic, not a forecast): return in S$ = (1 + local return) x (USD/local at "
        "start / USD/local at end) x (USD/SGD at end / USD/SGD at start) - 1; the same with USD/INR for ₹. Each "
        "market is read at its own last final session; FX legs are the TradingView FX_IDC closes on or before "
        "those dates (HKD and CNY from the session-dated fx_series).",
        (tr_by.get("in") or trows[0]).get("fxeff_ytd"), tinputs)

    # ------------------------------------------------ table 2: USD cushion + hedge cost
    crow = []
    for eid, home, span in (("fx_cushion_sgd", "SGD", "2004+"), ("fx_cushion_sgd_2016", "SGD", "2016+"),
                            ("fx_cushion_inr", "INR", "2004+"), ("fx_cushion_inr_2016", "INR", "2016+")):
        e = ev.get(eid)
        if not e:
            continue
        ph = e.get("phases") or {}
        crow.append({"id": eid, "pair": f"USD/{home}", "span": span,
                     "spy_month": ph.get("median_eq"), "spy_home": ph.get("median_home"),
                     "ratio": ph.get("median_ratio"),
                     "fx_move": ph.get("median_mean"), "base": e.get("base"), "diff_med": ph.get("median_diff"),
                     "hit_med": ph.get("median_hit"),
                     "hit_range": (f"{ph['min_hit'] * 100:.0f}–{ph['max_hit'] * 100:.0f}%"
                                   if ph.get("min_hit") is not None else None),
                     "diff": e.get("diff"), "ci": (f"[{e['ci'][0] * 100:+.2f}, {e['ci'][1] * 100:+.2f}]"
                                                   if e.get("ci") else None),
                     "n_eff": e.get("n_eff"), "n_episodes": e.get("n_episodes"),
                     "halves": L.split_half_note(e.get("split_half"), e.get("diff")),
                     "label": e.get("label"), "evidence_id": eid})
    rate = {k: S.get(v, pd.Series(dtype=float)) for k, v in RATES.items()}
    rl = {k: (float(v.iloc[-1]) if len(v) else None) for k, v in rate.items()}
    ra = {k: (str(v.index[-1].date()) if len(v) else None) for k, v in rate.items()}
    hedge = []
    if all(_fin(rl[k]) for k in ("US", "SG")):
        c = (rl["SG"] - rl["US"]) / 100
        hedge.append({"id": "sgd", "hedge": "US$ assets hedged back to S$", "us3m": rl["US"] / 100, "home3m": rl["SG"] / 100,
                      "carry": _r(c, 5), "per_100k": _r(c * EX, 0),
                      "as_of": min(ra["US"], ra["SG"])})
    if all(_fin(rl[k]) for k in ("US", "IN")):
        c = (rl["IN"] - rl["US"]) / 100
        hedge.append({"id": "inr", "hedge": "US$ assets hedged back to ₹", "us3m": rl["US"] / 100, "home3m": rl["IN"] / 100,
                      "carry": _r(c, 5), "per_100k": _r(c * EX, 0),
                      "as_of": min(ra["US"], ra["IN"])})
    hc_sgd = hedge[0]["carry"] if hedge and hedge[0]["id"] == "sgd" else None
    ev["fx_fact_hedge_cost"] = L.make_fact(
        "fx_fact_hedge_cost",
        "Hedge cost (arithmetic, covered-interest-parity approximation): selling US$ forward for 3 months earns or costs "
        "the home 3-month bill yield minus the US 3-month bill yield, per year (TVC:SG03MY / TVC:IN03MY minus "
        "TVC:US03MY). Negative = hedging costs you that much a year; bank forward spreads come on top.",
        hc_sgd, {"US03MY": rl["US"], "SG03MY": rl["SG"], "IN03MY": rl["IN"], "as_of": ra})

    # ------------------------------------------------ table 3: realised-vol range cone
    cone_rows = []
    for ccy, pair in CONE:
        s = leg(ccy)
        if s is None or len(s) < 30:
            continue
        spot = float(s.iloc[-1])
        rv = float(np.log(s).diff().iloc[-20:].std() * math.sqrt(252))
        s1, s3 = rv * math.sqrt(21 / 252), rv * math.sqrt(63 / 252)
        hold = (ev.get(f"fx_cone_{ccy.lower()}") or {}).get("hold") or {}
        g = lambda k: (hold.get(k) or {}).get("rate")
        nd = 2 if spot > 50 else 4
        cone_rows.append({
            "id": ccy.lower(), "pair": pair, "spot": _r(spot, 4), "rv20": _r(rv, 4),
            "r1m_1s": f"{spot * math.exp(-s1):.{nd}f} – {spot * math.exp(s1):.{nd}f}",
            "r1m_2s": f"{spot * math.exp(-2 * s1):.{nd}f} – {spot * math.exp(2 * s1):.{nd}f}",
            "r3m_2s": f"{spot * math.exp(-2 * s3):.{nd}f} – {spot * math.exp(2 * s3):.{nd}f}",
            "hold1s_1m": g("hold_1s_21"), "hold2s_1m": g("hold_2s_21"), "hold2s_3m": g("hold_2s_63"),
            "miss2s_1m": _r(1 - g("hold_2s_21"), 4) if _fin(g("hold_2s_21")) else None,
            "label": (ev.get(f"fx_cone_{ccy.lower()}") or {}).get("label"),
            "evidence_id": f"fx_cone_{ccy.lower()}", "as_of": str(s.index[-1].date())})

    # --------------------------------------------------------------- chips
    chips, chip_rows = [], {}
    for ccy, name in CHIP_CCYS:
        s = leg(ccy)
        if s is None or len(s) < 400:
            continue
        m3 = (s.shift(63) / s - 1).dropna()        # currency's own 3M move vs USD (+ = currency stronger)
        c = L.chip(f"fx_{ccy.lower()}_3m", f"{ccy} vs USD, 3-month move ({name})", m3, since=CHIP_SINCE)
        chips.append(c)
        chip_rows[ccy] = c
    dxy = S.get("TVC:DXY")
    d21 = float(dxy.iloc[-1] / dxy.iloc[-22] - 1)
    d63s = (dxy / dxy.shift(63) - 1).dropna()
    dchip = L.chip("fx_dxy_3m", "Dollar index (DXY), 3-month move", d63s, since=CHIP_SINCE)
    chips.insert(0, dchip)
    si = (inr / sgd.reindex(inr.index.union(sgd.index)).ffill(limit=3).reindex(inr.index)).dropna()   # INR per SGD
    si3 = (si / si.shift(63) - 1).dropna()
    chips.insert(1, L.chip("fx_sgdinr_3m", "SGD/INR, 3-month move (+ = S$ buys more rupees)", si3, since=CHIP_SINCE))
    rare = None
    for ccy, c in chip_rows.items():
        if c["pctl"] is None:
            continue
        ext = max(c["pctl"], 100 - c["pctl"])
        if rare is None or ext > rare[1]:
            rare = (ccy, ext, c)

    # ---------------------------------------------------------- live states
    spy = S["AMEX:SPY"]
    spy21 = float(spy.iloc[-1] / spy.iloc[-22] - 1)
    cush = ev.get("fx_cushion_sgd") or {}
    thr = cush.get("decile_threshold")
    spy_live = bool(_fin(thr) and spy21 <= thr)

    def E(i):
        return ev.get(i) or {}

    def lab(i):
        return E(i).get("label")

    # --------------------------------------------------------------- verdict
    c_ok = all(lab(i) == "VALIDATED" for i in ("fx_cushion_sgd", "fx_cushion_sgd_2016"))
    ph_s, ph_s16 = E("fx_cushion_sgd").get("phases") or {}, E("fx_cushion_sgd_2016").get("phases") or {}
    ph_i, ph_i16 = E("fx_cushion_inr").get("phases") or {}, E("fx_cushion_inr_2016").get("phases") or {}
    story = max(trows, key=lambda r: abs(r.get("fxeff_ytd") or 0)) if trows else None
    ind = tr_by.get("in")
    story_s = (f"the {_mname(story['market'])} {_pc(story['loc_ytd'])} YTD in local currency is {_pc(story['sgd_ytd'])} in S$ "
               f"(the S$ leg alone: {_pc(story['fxeff_ytd'])}; the two legs compound, they do not add)") if story else "n/a"
    rare_s = ""
    if rare and rare[1] >= 95:
        cc = rare[2]
        rare_s = (f" Rarest move: the {CCY_NAME.get(rare[0], rare[0])} is {_pc(cc['value'])} against the US dollar "
                  f"over 3 months, a {_ord(cc['pctl'])}-percentile 3-month move since {cc['hist_from'][:4]}.")
    text = (f"Dollar index (DXY, the dollar against six major currencies) {_pc(d21)} over 1 month and "
            f"{_pc(dchip['value'])} over 3 months ({_ord(dchip['pctl'])} percentile of 3-month moves since "
            f"{dchip['hist_from'][:4]}; the strong-dollar rule tested no edge for Asian stocks). "
            f"In S$: {story_s}.{rare_s}")
    if c_ok:
        text = (f"In SPY's worst months the US dollar has risen against the S$ (median {_pc(ph_s.get('median_mean'))} "
                f"since 2004, {_pc(ph_s16.get('median_mean'))} since 2016), so an unhedged US book falls less in S$. "
                + text)
    wk = ph_s.get("median_eq")
    whome = ph_s.get("median_home")
    eq = "For your equities: "
    if ind:
        eq += (f"the Nifty's {_pc(ind['loc_ytd'])} YTD in rupees is {_pc(ind['sgd_ytd'])} in S$, so India needs "
               f"about {_pc(ind['be_ytd'])} more local return just to be flat in S$ this year")
    if _fin(wk) and _fin(whome):
        eq += (f"; a S${EX:,.0f} US book that falls {_pc(abs(wk), sign=False)} in US$ in a typical worst-decile month "
               f"falls about {_pc(abs(whome), sign=False)} in S$ (S${abs(whome) * EX:,.0f} rather than S${abs(wk) * EX:,.0f})")
    if _fin(hc_sgd):
        eq += (f"; hedging it back to S$ would {'cost' if hc_sgd < 0 else 'earn'} about {abs(hc_sgd) * 100:.1f}% a year "
               f"(S${abs(hc_sgd) * EX:,.0f} on S${EX:,.0f})")
    eq += "."
    terms = [
        {"id": "fx_cushion_sgd", "name": "USD cushion vs S$ (2004+)", "value": ph_s.get("median_mean"),
         "state": lab("fx_cushion_sgd") or "missing", "input": "AMEX:SPY, FX_IDC:USDSGD"},
        {"id": "fx_cushion_sgd_2016", "name": "USD cushion vs S$ (2016+)", "value": ph_s16.get("median_mean"),
         "state": lab("fx_cushion_sgd_2016") or "missing", "input": "AMEX:SPY, FX_IDC:USDSGD"},
        {"id": "fx_cushion_inr", "name": "USD cushion vs ₹ (2004+)", "value": ph_i.get("median_mean"),
         "state": lab("fx_cushion_inr") or "missing", "input": "AMEX:SPY, FX_IDC:USDINR"},
        {"id": "fx_strong_dollar_asia", "name": "Dollar index 3M change (strong-dollar rule)",
         "value": dchip["value"], "state": ("on" if (dchip["value"] or 0) >= 0.03 else "off") + f" · {lab('fx_strong_dollar_asia')}",
         "input": "TVC:DXY"},
        {"id": "fx_fact_hedge_cost", "name": "Hedge carry, US$ -> S$ (3M bills, per year)", "value": hc_sgd,
         "state": "FACT", "input": "TVC:US03MY, TVC:SG03MY"},
    ]
    verdict = {"label": "USD CUSHION HOLDS" if c_ok else None, "tone": "neutral", "text": text,
               "equity_line": eq, "terms": terms,
               "state": {"dxy_1m": _r(d21, 5), "dxy_3m": dchip["value"], "dxy_3m_pctl": dchip["pctl"],
                         "story_market": story["id"] if story else None, "rare_ccy": rare[0] if rare else None}}

    # ------------------------------------------------------------ findings
    findings = []

    def f_add(fid, title, plain, impl, eid, live, today_s):
        if eid in ev and len(findings) < 5:
            findings.append({"id": fid, "title": title, "plain": plain, "implication": impl, "evidence_id": eid,
                             "live": bool(live), "today": today_s, "label": lab(eid)})

    if E("fx_cushion_sgd"):
        e = E("fx_cushion_sgd")
        f_add("fx_f_cushion", "The dollar rises when US stocks fall",
              f"In SPY's worst 10% of months (a 'month' = 21 trading sessions) since 2004, the US dollar rose a median "
              f"{_pc(ph_s.get('median_mean'))} against the S$ (the median over the 21 possible start days of a monthly "
              f"grid; it rose in {ph_s.get('min_hit', 0) * 100:.0f}–{ph_s.get('max_hit', 0) * 100:.0f}% of those months "
              f"depending on the start day) and {_pc(ph_i.get('median_mean'))} against the rupee. Since 2016 the figures "
              f"are smaller: {_pc(ph_s16.get('median_mean'))} vs S$ and {_pc(ph_i16.get('median_mean'))} vs ₹. "
              f"Worked example: S${EX:,.0f} of US stock in a median worst month (SPY {_pc(wk)}) lost about "
              f"S${abs(whome or 0) * EX:,.0f} in S$, not S${abs(wk or 0) * EX:,.0f}.",
              f"For your equities: a US drawdown has been about {ph_s.get('median_ratio', 0):.2f}× as deep in S$ as in "
              f"US$ ({ph_i.get('median_ratio', 0):.2f}× in ₹), so hedging the US book's dollars removes a cushion "
              + (f"and would {'cost' if hc_sgd < 0 else 'earn'} about {abs(hc_sgd) * 100:.1f}% a year." if _fin(hc_sgd) else "."),
              "fx_cushion_sgd", spy_live,
              f"SPY {_pc(spy21)} over the last 21 sessions (worst-decile line {_pc(thr)}): "
              + ("inside a worst-decile month now." if spy_live else "not a worst-decile month now."))
    if ind:
        parts = [f"{_mname(r['market'])} {_pc(r['loc_ytd'])} → {_pc(r['sgd_ytd'])}"
                 for r in trows[:4] if r.get("loc_ytd") is not None]
        f_add("fx_f_translation", "What currencies did to your markets",
              "Your return in S$ compounds the local index return with the currency's move against the S$ (the "
              f"'currency effect'): (1 + local) × (1 + currency) − 1, so the two do not simply add. Year to date, local → S$: {'; '.join(parts)}. For India: the Nifty's {_pc(ind['loc_ytd'])} "
              f"in rupees is {_pc(ind['sgd_ytd'])} in S$ because S$ buys {_pc(-ind['fxeff_ytd'] / (1 + ind['fxeff_ytd']))} "
              f"more rupees than on {ind['ytd_from']}.",
              f"For your equities: judge every non-S$ holding in S$; the India sleeve needs about "
              f"{_pc(ind['be_ytd'])} of local return this year just to break even in S$.",
              "fx_fact_translation", True, f"YTD as of {ind['as_of']}; largest currency effect: {story_s}.")
    if E("fx_cone_inr"):
        rows_s = ", ".join(f"{r['pair'].split(' ')[0].replace('USD/', '')} {r['hold2s_1m'] * 100:.0f}%"
                           for r in cone_rows if _fin(r.get("hold2s_1m")))
        ri = next((r for r in cone_rows if r["id"] == "inr"), None)
        f_add("fx_f_cone", "Currency ranges have fatter tails than textbook",
              "A realised-vol range takes how much a currency swung over the last 20 sessions (realised volatility, "
              "annualised) and projects a one-month band of ±2σ (two standard deviations). A bell curve says 95% of "
              f"months end inside it. Measured since 2004 the share that did: {rows_s}."
              + (f" Today USD/INR's ±2σ one-month band is {ri['r1m_2s']} (vol {ri['rv20'] * 100:.1f}% a year)." if ri else ""),
              f"For your equities: when you stress an India or Asia position for currency, expect the rupee to leave "
              f"its ±2σ band about 1 month in {1 / max(ri['miss2s_1m'], 1e-9):.0f}, not 1 in 20 (context for sizing, "
              "not a signal)." if ri and _fin(ri.get("miss2s_1m")) else
              "For your equities: treat the band's measured miss rate, not 5%, as the currency tail risk.",
              "fx_cone_inr", True, f"USD/INR {ri['spot']:.2f}, ±1σ 1M {ri['r1m_1s']}" if ri else "")
    if E("fx_strength_rank_tilt"):
        e = E("fx_strength_rank_tilt")
        ranked = sorted(((m, chip_rows.get(c, {}).get("value")) for m, c in FXR.ASIA7.items()
                         if _fin(chip_rows.get(c, {}).get("value"))), key=lambda t: -t[1])
        short = {"KRX:KOSPI": "Korea", "TWSE:IX0001": "Taiwan", "TVC:STI": "Singapore", "NSE:NIFTY": "India",
                 "SET:SET": "Thailand", "IDX:COMPOSITE": "Indonesia", "TVC:NI225": "Japan"}
        f_add("fx_f_rank", "Strong-currency markets did not outperform next",
              "We ranked 7 Asian markets every day since 2004 by how much their currency rose against the US dollar "
              "over 3 months, then compared the 3 strongest-currency markets with the 3 weakest over the next month (in "
              f"US$): {_pc(e.get('diff'), 2)} a month on average (95% range {_pc((e.get('ci') or [None])[0], 2)} to "
              f"{_pc((e.get('ci') or [None, None])[1], 2)}, {e.get('n_eff')} non-overlapping months). No edge.",
              "For your equities: use the currency table to explain past S$ returns, never to choose which market "
              "to add.", "fx_strength_rank_tilt", False,
              ("Strongest currencies now: " + ", ".join(short[m] for m, _ in ranked[:3]) + "; weakest: "
               + ", ".join(short[m] for m, _ in ranked[-3:]) + ".") if len(ranked) >= 6 else "")
    if rare:
        ccy, ext, c = rare
        eid = "fx_krw_strong_kospi" if ccy == "KRW" and (c["value"] or 0) >= 0.05 else "fx_asia_ccy_strong_own"
        e = E(eid)
        live = (c["value"] or 0) >= 0.05
        f_add("fx_f_rare", f"{ccy} 3-month move at {_ord(c['pctl'])} percentile",
              f"The {CCY_NAME.get(ccy, ccy)} is {_pc(c['value'])} against the US dollar over 3 months, "
              f"{'larger' if c['pctl'] >= 50 else 'weaker'} than {c['pctl'] if c['pctl'] >= 50 else 100 - c['pctl']:.0f}% "
              f"of 3-month moves since {c['hist_from'][:4]}. "
              + (f"Past cases of the won rising 5%+ in 3 months: KOSPI then returned {_pc(e.get('mean'))} in US$ over the "
                 f"next 3 months vs {_pc(e.get('base'))} on all days ({e.get('n_eff')} non-overlapping cases, "
                 f"{e.get('n_episodes')} episodes, 95% range of the gap {_pc((e.get('ci') or [None])[0])} to "
                 f"{_pc((e.get('ci') or [None, None])[1])}; label {e.get('label')})."
                 if eid == "fx_krw_strong_kospi" else
                 f"When any of 6 Asian currencies rose 5%+ in 3 months, that market returned {_pc(e.get('mean'))} in US$ over "
                 f"the next 3 months vs {_pc(e.get('base'))} normally (95% range of the gap "
                 f"{_pc((e.get('ci') or [None])[0])} to {_pc((e.get('ci') or [None, None])[1])}; label {e.get('label')})."),
              (f"For your equities: the currency windfall is already in your S$ return on {CCY_MKT.get(ccy, ccy)} stocks; "
               "it is not a reliable reason to add exposure (the follow-through is not validated)." if (c["value"] or 0) > 0
               else f"For your equities: the currency drag is already in your S$ return on {CCY_MKT.get(ccy, ccy)} stocks; "
               "past currency moves did not reliably predict the market (tested, context only)."),
              eid, live, f"{ccy} {_pc(c['value'])} vs USD over 3M as of {c['as_of']}.")

    # ---------------------------------------------------------------- recs
    recs = []
    fid = {f["id"] for f in findings}

    def r_add(text_, fids, applies):
        fids = [f for f in fids if f in fid]
        if fids and len(recs) < 4:
            recs.append({"rank": len(recs) + 1, "text": text_, "finding_ids": fids, "applies_to": applies,
                         "private": False})

    ce = E("fx_cushion_sgd")
    if ce.get("label") == "VALIDATED" and ce.get("material"):
        r_add("Keep the US book unhedged in S$ and ₹ terms: the dollar has cushioned US drawdowns (validated, "
              f"2004+ and 2016+), and hedging to S$ would {'cost' if (hc_sgd or 0) < 0 else 'earn'} about "
              f"{abs(hc_sgd or 0) * 100:.1f}% a year.", ["fx_f_cushion"], ["US equities", "70% value", "25% swing"])
    else:
        r_add("Context only: the dollar has tended to rise when US stocks fall; the measurement is not validated "
              "today, so it does not change the hedge decision on its own.", ["fx_f_cushion"], ["US equities"])
    if ind:
        r_add(f"Set India (and every non-S$) hurdles in S$: the Nifty needs about {_pc(ind['be_ytd'])} local just to be "
              "flat in S$ this year (arithmetic, not a forecast).", ["fx_f_translation"], ["India equities", "70% value"])
    ri = next((r for r in cone_rows if r["id"] == "inr"), None)
    if ri:
        mat = E("fx_cone_inr").get("label") == "VALIDATED" and E("fx_cone_inr").get("material")
        r_add(("Size currency stress" if mat else "Context: when you stress currency risk, size it")
              + f" with the measured band: USD/INR's ±2σ one-month range {ri['r1m_2s']} was breached "
              f"{(ri['miss2s_1m'] or 0) * 100:.0f}% of months since 2004, not 5%.",
              ["fx_f_cone"], ["India equities", "5% options"])
    r_add("Don't pick markets from the currency-strength board: the strongest-currency Asian markets did not beat the "
          "weakest over the next month (tested, no edge).", ["fx_f_rank"], ["Asia equities", "25% swing"])

    # --------------------------------------------------------------- tables
    pcols = []
    for key, labw, _ in WINDOWS:
        pcols += [{"key": f"loc_{key}", "label": f"Local {labw}", "fmt": "pct1",
                   "tip": f"Index return over {labw} in its own currency."},
                  {"key": f"sgd_{key}", "label": f"S$ {labw}", "fmt": "pct1",
                   "tip": f"The same return seen by a S$ holder over {labw} (local return translated at FX_IDC closes)."},
                  {"key": f"inr_{key}", "label": f"₹ {labw}", "fmt": "pct1",
                   "tip": f"The same return seen by a ₹ holder over {labw}."}]
    t_trans = {
        "id": "fx_translation", "title": "What currencies did to your markets (local vs S$ vs ₹)",
        "columns": [{"key": "market", "label": "Market", "fmt": "text", "tip": "Index and the currency it trades in."},
                    {"key": "ccy", "label": "Ccy", "fmt": "text", "tip": "Local currency."}] + pcols + [
                   {"key": "fxeff_ytd", "label": "FX effect YTD (S$)", "fmt": "pct1",
                    "tip": "Currency effect on a S$ holder this year: (1 + S$ return) / (1 + local return) - 1."},
                   {"key": "be_ytd", "label": "Local YTD needed to be flat in S$", "fmt": "pct1",
                    "tip": "The local-currency return that would have given 0% in S$ this year."},
                   {"key": "as_of", "label": "As of", "fmt": "date", "tip": "The market's last final session."}],
        "rows": trows,
        "note": "FACT (arithmetic, not a forecast). Ranked by the size of the currency effect on a S$ holder YTD. "
                "Each market is read at its own last final session; FX legs are TradingView FX_IDC closes on or before "
                "those dates. China uses the Shanghai Composite (CSI 300 is not in the history store yet); HKD and CNY "
                "legs come from the session-dated fx_series.",
        "private": False, "evidence_id": "fx_fact_translation"}
    t_cush = {
        "id": "fx_cushion", "title": "USD cushion: what the dollar did in SPY's worst months",
        "columns": [{"key": "pair", "label": "Pair", "fmt": "text", "tip": "Units of home currency per US$."},
                    {"key": "span", "label": "Sample", "fmt": "text", "tip": "Measured from this year to 2026."},
                    {"key": "spy_month", "label": "SPY worst-decile month", "fmt": "pct1",
                     "tip": "Median SPY 21-session return in its worst 10% of months (median over the 21 grid phases)."},
                    {"key": "spy_home", "label": "Same, in home ccy", "fmt": "pct1",
                     "tip": "The same months measured in S$ or ₹."},
                    {"key": "fx_move", "label": "USD move (median of 21 phases)", "fmt": "pct2",
                     "tip": "Median across the 21 start days of a non-overlapping monthly grid of the average US$ move "
                            "against the home currency in those months."},
                    {"key": "hit_range", "label": "USD rose in", "fmt": "text",
                     "tip": "Share of worst-decile months in which the US$ rose: lowest to highest across the 21 phases."},
                    {"key": "diff", "label": "Gap vs all months", "fmt": "pct2",
                     "tip": "All-days (overlapping) mean US$ move in worst-decile months minus the mean in all months."},
                    {"key": "ci", "label": "95% CI of gap (pp)", "fmt": "text",
                     "tip": "Moving-block bootstrap, block 21 sessions, 2000 draws."},
                    {"key": "n_eff", "label": "n (non-overlapping)", "fmt": "int",
                     "tip": "Non-overlapping 21-session windows inside the worst-decile condition."},
                    {"key": "label", "label": "Label", "fmt": "text", "tip": "Code-assigned evidence label."}],
        "rows": crow,
        "note": "A same-window hedge fact, not a forecast. The quoted 2004+ figure from the design (+0.91% SGD, +2.26% INR "
                "with 90% hit) came from one lucky grid phase; this table reports the median across all 21 phases and "
                "the 2016+ regime next to it (critic item 6).",
        "private": False}
    t_hedge = {
        "id": "fx_hedge_cost", "title": "Hedge cost: what hedging the US book's dollars would earn or cost",
        "columns": [{"key": "hedge", "label": "Hedge", "fmt": "text", "tip": "Selling US$ forward, rolled every 3 months."},
                    {"key": "us3m", "label": "US 3M bill", "fmt": "pct2", "tip": "TVC:US03MY."},
                    {"key": "home3m", "label": "Home 3M bill", "fmt": "pct2", "tip": "TVC:SG03MY or TVC:IN03MY."},
                    {"key": "carry", "label": "Hedge carry / yr", "fmt": "pct2",
                     "tip": "Home 3M yield minus US 3M yield: negative = hedging costs this much a year."},
                    {"key": "per_100k", "label": "Per 100k / yr", "fmt": "int",
                     "tip": "The same in home currency on a 100,000 US-stock position."},
                    {"key": "as_of", "label": "As of", "fmt": "date", "tip": "Older of the two yields."}],
        "rows": hedge,
        "note": "FACT (covered-interest-parity approximation from 3-month government bill yields). Bank forward spreads "
                "come on top; onshore ₹ forwards for a resident may differ from this approximation.",
        "private": False, "evidence_id": "fx_fact_hedge_cost"}
    t_cone = {
        "id": "fx_cone", "title": "Realised-vol range cone with measured hold rates",
        "columns": [{"key": "pair", "label": "Pair", "fmt": "text", "tip": "Units per US$."},
                    {"key": "spot", "label": "Last", "fmt": "num2", "tip": "Last final FX_IDC close."},
                    {"key": "rv20", "label": "Vol 20d", "fmt": "pct1",
                     "tip": "Annualised realised volatility of the last 20 daily log returns."},
                    {"key": "r1m_1s", "label": "±1σ 1M", "fmt": "text", "tip": "spot × exp(±σ), σ = vol × √(21/252)."},
                    {"key": "r1m_2s", "label": "±2σ 1M", "fmt": "text", "tip": "spot × exp(±2σ)."},
                    {"key": "r3m_2s", "label": "±2σ 3M", "fmt": "text", "tip": "σ = vol × √(63/252)."},
                    {"key": "hold1s_1m", "label": "±1σ held", "fmt": "pct1",
                     "tip": "Share of 21-session moves since 2004 that stayed inside ±1σ (normal curve: 68%)."},
                    {"key": "hold2s_1m", "label": "±2σ held 1M", "fmt": "pct1",
                     "tip": "Share of 21-session moves since 2004 inside ±2σ (normal curve: 95.4%)."},
                    {"key": "hold2s_3m", "label": "±2σ held 3M", "fmt": "pct1",
                     "tip": "Share of 63-session moves inside the 3-month ±2σ band."},
                    {"key": "label", "label": "Label", "fmt": "text", "tip": "Code-assigned evidence label (±2σ 1M)."}],
        "rows": cone_rows,
        "note": "A range, not a forecast of direction. Hold rates are over every day since 2004 (overlapping); the "
                "evidence drawer has the non-overlapping rate and its Wilson interval. The yuan uses offshore CNH "
                "(FX_IDC:USDCNH, 2012+): onshore CNY history is not in the store.",
        "private": False}
    tables = [t_trans, t_cush, t_hedge, t_cone]

    # ------------------------------------------------------------ freshness
    fresh = []
    for sym in ["FX_IDC:USDSGD", "FX_IDC:USDINR", "TVC:DXY", "AMEX:SPY"] + [m[2] for m in MARKETS] + list(RATES.values()):
        s = S.get(sym)
        lag = (reg.get(sym) or {}).get("expected_lag_days", 2)
        fresh.append(L.freshness(s.index[-1] if s is not None and len(s) else None, lag, today, input=sym))
    for ccy in sorted(SERIES_FX):
        s = leg(ccy)
        fresh.append(L.freshness(s.index[-1] if len(s) else None, 2, today, input=f"fx_series:{ccy}"))
    bt_age = BR.basetable_age_days(PART, today=None) if PART.exists() else None
    fresh.append({"input": "basetable (fx)", "as_of": (bt.get("measured_at") or "")[:10] or None, "expected_lag": 7,
                  "age": int(bt_age) if bt_age is not None else None,
                  "ok": bool(bt_age is not None and bt_age <= 8)})
    stale = [f["input"] for f in fresh if not f["ok"]]
    fxj_asof = None
    try:
        fxj_asof = json.loads(FX_JSON.read_text()).get("as_of")
    except Exception:
        pass
    if stale:
        verdict["tone"] = "amber"

    # ------------------------------------------------------------ assemble
    cur_hash = {r["id"]: BR.hash_rule(r) for r in FXR.RULES}
    missing = [k for k in cur_hash if k not in ev]
    hash_bad = [k for k, h in cur_hash.items() if k in ev and ev[k].get("rule_hash") != h]
    if missing or hash_bad:
        stale.append("basetable")
    tested_null = sorted(k for k, e in ev.items() if e.get("label") == "NULL")
    block = {
        "face": FACE, "as_of": str(fx_asof.date()), "built_at_utc": _utc_now(), "status": "ok",
        "verdict": verdict, "findings": findings, "recs": recs, "tables": tables, "chips": chips,
        "tested_null": tested_null,
        "unreproduced": [{"claim": "Trend chip is a FADE signal: currencies that strengthened gave back −0.39% over 20 "
                                   "sessions (t = −6.9), 2020-26 liquid pairs",
                          "status": "No script in the estate reproduces it; removed from the copy. A pre-stated "
                                    "replacement test on DXY (fx_trend_fade_dxy) found no edge.",
                          "evidence_id": "fx_trend_fade_dxy"}],
        "evidence": {k: _slim(L.public_evidence(v)) for k, v in sorted(ev.items())},
        "freshness": fresh, "stale": stale,
        "basetable": {"scope": bt.get("scope"), "measured_at": bt.get("measured_at"), "n_tests_bh": bt.get("n_tests_bh"),
                      "hash_mismatch": hash_bad, "missing": missing, "fx_json_as_of": fxj_asof},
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
        size = len(json.dumps(block, separators=(",", ":"), ensure_ascii=False).encode())
        print(f"engine_fx_insights: {block['status']} as_of {block['as_of']} label={block['verdict']['label']!r} "
              f"findings={len(block['findings'])} recs={len(block['recs'])} ev={len(block['evidence'])} "
              f"null={len(block['tested_null'])} stale={block['stale']} {size / 1024:.1f} KB {time.time() - t0:.1f}s"
              + (f" ERR {block.get('error')}" if block.get("error") else ""))
    except Exception as e:  # never raise out of main
        blk = {"face": FACE, "as_of": None, "built_at_utc": _utc_now(), "status": "failed",
               "error": f"{type(e).__name__}: {e}"[:500], "trace": traceback.format_exc()[-1500:],
               "verdict": {"label": None, "tone": "amber", "text": "FX insight engine failed; see error.",
                           "equity_line": "For your equities: no currency reading today (engine failed).", "terms": []},
               "findings": [], "recs": [], "tables": [], "chips": [], "tested_null": [], "evidence": {},
               "freshness": [], "stale": ["engine"]}
        try:
            _atomic(OUT, blk)
        except Exception:
            pass
        print(f"engine_fx_insights: FAILED {blk['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
