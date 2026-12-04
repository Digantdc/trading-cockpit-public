"""Pre-registered base-rate rules for the 📊 Risk gauges face (Macro tab).

Registered 2026-09-25, BEFORE this module's first run. Ported from the Phase-1
lane scripts (data/xasset_probe_import/gauges/measure.py, measure2.py,
baserates.py) with the critic's fixes (GAP_ANALYSIS.md "Critic review"):
  * HY OAS lagged one business day for FRED publication (A4).
  * 95% moving-block bootstrap, block = horizon (A4), BH across the basetable (A9).
  * n_eff = non-overlapping forward windows + episode floor (A1).
  * The risk verdict is tested INCREMENTALLY: the effect is the difference to a
    day in the same trailing-RV21 tercile (vol-matched), because an ATR stop
    already sizes from trailing vol (A3). Raw (all-days) versions are context.
  * US10Y spike -> USD/INR is the pre-stated target; SGD/INR was chosen after
    seeing results, so it is registered post_hoc (PROVISIONAL at best).
  * Breadth-only (S5TH < 50 with no other flag) was found after looking: post_hoc.

The flag definitions live HERE ONCE (risk_panel) and are imported by
engine_gauges_insights.py, so the live verdict can never drift from the rule
that was measured.

measure(ctx) -> {evidence_id: evidence} (raw p_boot; BH is applied by the
assembler across all faces). measure_part(ctx) also writes
data/insights_basetable_gauges.json with the descriptive vol x flags matrix.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

_PIPE = Path(__file__).resolve().parents[1]
if str(_PIPE) not in sys.path:
    sys.path.insert(0, str(_PIPE))

import insights_lib as L  # noqa: E402
from baserates import rule, measure_rule, LEDGER  # noqa: E402

FACE = "gauges"
REG = "2026-09-25"
START = "2008-01-02"          # VIX3M starts 2007-12; pre-registered sample start
H = 21                        # one month of sessions
DIP = 0.05                    # >= 5% close-to-close dip inside the window
PART = _PIPE.parent / "data" / "insights_basetable_gauges.json"

SYM = {
    "spx": "TVC:SPX", "s5th": "INDEX:S5TH", "vix": "CBOE:VIX", "vix3m": "CBOE:VIX3M",
    "move": "TVC:MOVE", "oas": "FRED:BAMLH0A0HYM2", "nifty": "NSE:NIFTY",
    "us10y": "TVC:US10Y", "usdinr": "FX_IDC:USDINR", "usdsgd": "FX_IDC:USDSGD",
    "pcce": "USI:PCCE", "banknifty": "NSE:BANKNIFTY",
    "xlf": "AMEX:XLF", "kre": "AMEX:KRE", "xlu": "AMEX:XLU", "xlre": "AMEX:XLRE",
}

# ------------------------------------------------------------ flag params
FLAG_PARAMS = {
    "breadth": {"input": "INDEX:S5TH", "op": "<", "threshold": 50.0},
    "curve": {"input": "CBOE:VIX/CBOE:VIX3M", "op": ">=", "threshold": 0.95},
    "credit": {"input": "FRED:BAMLH0A0HYM2", "op": "21-session change >=", "threshold": 0.30,
               "publish_lag_bd": 1},
    "move": {"input": "TVC:MOVE", "op": ">= trailing quantile", "q": 0.80, "window": 756, "min_periods": 252},
    "trend": {"input": "TVC:SPX", "op": "< SMA", "sma": 200},
    "vix": {"input": "CBOE:VIX", "op": ">= trailing quantile", "q": 0.80, "window": 756, "min_periods": 252},
}
FLAG_NAMES = {
    "breadth": "Breadth: under half the S&P 500 above its 200-day average (S5TH < 50)",
    "curve": "Vol curve flat: VIX/VIX3M >= 0.95",
    "credit": "Credit widening: HY spread up >= 0.30 pt in 21 sessions",
    "move": "Bond fear: MOVE at or above its 3-year 80th percentile",
    "trend": "Trend: S&P 500 below its 200-day average",
    "vix": "Equity fear: VIX at or above its 3-year 80th percentile",
}
FLAG_SHORT = {"breadth": "breadth", "curve": "vol curve", "credit": "credit", "move": "MOVE",
              "trend": "trend", "vix": "VIX"}
BUCKETS = {"01": (0, 1), "2": (2, 2), "3p": (3, 6)}
VOL_STRATA = {"what": "tercile of trailing 21-session realised vol of the TARGET index",
              "cutpoints": "expanding 1/3 and 2/3 quantiles, min 252 sessions (no look-ahead)"}
COMMON = {"start": START, "flags": FLAG_PARAMS, "count": "sum of the six flags; all six inputs required"}


# =============================================================== data
def _load(start="1990-01-01") -> dict:
    w = L.load(list(SYM.values()), start=start)
    return {k: w[v].dropna() for k, v in SYM.items() if v in w.columns}


def risk_panel(d: dict | None = None) -> pd.DataFrame:
    """The six flags on the SPX calendar (US close t). Columns: value_<f>,
    trig_<f>, on_<f> (float 0/1, NaN if the input is missing), count, valid.
    OAS is lagged one business day (FRED publishes the next morning)."""
    d = d or _load()
    spx = d["spx"]
    idx = spx.index
    same = (lambda s, lag=0: L.align_signal(s, idx, lag, mode="same"))
    s5th = same(d["s5th"])
    vv = pd.concat([d["vix"], d["vix3m"]], axis=1, keys=["v", "v3"]).dropna()
    vr = same(vv.v / vv.v3)
    fp = FLAG_PARAMS
    mv, vx = d["move"], d["vix"]
    move_trig = mv.rolling(fp["move"]["window"], min_periods=fp["move"]["min_periods"]).quantile(fp["move"]["q"])
    vix_trig = vx.rolling(fp["vix"]["window"], min_periods=fp["vix"]["min_periods"]).quantile(fp["vix"]["q"])
    oas = d["oas"]
    oas21 = same(oas - oas.shift(H), fp["credit"]["publish_lag_bd"])
    oas_lvl = same(oas, fp["credit"]["publish_lag_bd"])
    ma = spx.rolling(fp["trend"]["sma"], min_periods=fp["trend"]["sma"]).mean()
    p = pd.DataFrame(index=idx)
    p["value_breadth"], p["trig_breadth"] = s5th, fp["breadth"]["threshold"]
    p["value_curve"], p["trig_curve"] = vr, fp["curve"]["threshold"]
    p["value_credit"], p["trig_credit"] = oas21, fp["credit"]["threshold"]
    p["oas_level"] = oas_lvl
    p["value_move"], p["trig_move"] = same(mv), same(move_trig)
    p["value_trend"], p["trig_trend"] = spx, ma
    p["value_vix"], p["trig_vix"] = same(vx), same(vix_trig)
    on = {
        "breadth": p.value_breadth < p.trig_breadth,
        "curve": p.value_curve >= p.trig_curve,
        "credit": p.value_credit >= p.trig_credit,
        "move": p.value_move >= p.trig_move,
        "trend": p.value_trend < p.trig_trend,
        "vix": p.value_vix >= p.trig_vix,
    }
    valid = pd.Series(True, idx)
    for f, s in on.items():
        ok = p[f"value_{f}"].notna() & p[f"trig_{f}"].notna()
        p[f"on_{f}"] = s.astype(float).where(ok)
        valid &= ok
    p["valid"] = valid
    p["count"] = sum(p[f"on_{f}"].fillna(0) for f in FLAG_PARAMS).where(valid)
    return p


def bucket_of(count) -> str | None:
    if count is None or (isinstance(count, float) and np.isnan(count)):
        return None
    for k, (a, b) in BUCKETS.items():
        if a <= count <= b:
            return k
    return None


def _cond_bucket(cnt: pd.Series, key: str) -> pd.Series:
    a, b = BUCKETS[key]
    return ((cnt >= a) & (cnt <= b)).where(cnt.notna())


def targets(d: dict) -> dict:
    """Forward targets + vol strata per target market."""
    spx, nif = d["spx"], d["nifty"]
    return {
        "spx": {"close": spx, "dd": L.dip_event(spx, H, DIP), "strata": L.vol_terciles(L.trailing_rv(spx, 21)),
                "r21": L.fwd_return(spx, 21), "r63": L.fwd_return(spx, 63)},
        "nifty": {"close": nif, "dd": L.dip_event(nif, H, DIP), "strata": L.vol_terciles(L.trailing_rv(nif, 21))},
    }


def rate_spike(d: dict) -> pd.Series:
    y = d["us10y"]
    return (y - y.shift(RATE["lookback"])) >= RATE["bp"] / 100.0


RATE = {"input": "TVC:US10Y", "lookback": 2, "bp": 20}


# ================================================================ rules
def _dd_rule(key, market, vm):
    lab = {"01": "0-1", "2": "exactly 2", "3p": "3 or more"}[key]
    tgt = {"spx": "TVC:SPX", "nifty": "NSE:NIFTY"}[market]
    when = ("the next NSE session after the US close" if market == "nifty" else "the US close")
    base = ("a day in the same trailing-21-session volatility tercile of the target (vol-matched)" if vm
            else "all days")
    return rule(
        f"g_risk{key}_{market}_dd21_{'vm' if vm else 'raw'}", FACE,
        f"{lab} of the six US risk flags on at {when} -> {tgt} closes >= 5% below that day's close at least once "
        f"in the next 21 sessions; compared with {base}.",
        dict(COMMON, bucket=list(BUCKETS[key]), market=tgt, dip=DIP,
             map="next NSE session (mode next)" if market == "nifty" else "same US session",
             strata=VOL_STRATA if vm else None),
        f"{tgt} dip>=5% within 21 sessions", H, metric="rate_diff", role="test" if vm else "context",
        registered=REG)


RULES = []
for _m in ("spx", "nifty"):
    for _k in BUCKETS:
        RULES.append(_dd_rule(_k, _m, True))
        RULES.append(_dd_rule(_k, _m, False))

OAS50 = {"input": "FRED:BAMLH0A0HYM2", "change_sessions": 21, "threshold": 0.50, "publish_lag_bd": 1}
RULES += [
    rule("g_oas50_spx_dd21_vm", FACE,
         "HY OAS (the extra yield junk bonds pay over Treasuries) up >= 0.50 pt over 21 sessions, known one business "
         "day later -> TVC:SPX dip >= 5% within 21 sessions, vs a vol-matched day.",
         dict(OAS50, start=START, dip=DIP, strata=VOL_STRATA), "TVC:SPX dip>=5% within 21 sessions", H,
         metric="rate_diff", role="test", registered=REG),
    rule("g_oas50_spx_dd21_raw", FACE,
         "HY OAS up >= 0.50 pt over 21 sessions (lag 1 bd) -> TVC:SPX dip >= 5% within 21 sessions, vs all days.",
         dict(OAS50, start=START, dip=DIP), "TVC:SPX dip>=5% within 21 sessions", H,
         metric="rate_diff", role="context", registered=REG),
    rule("g_us10y20_usdinr_21", FACE,
         "US 10-year yield up >= 20 bp over 2 sessions -> USD/INR % change over the next 21 FX sessions, starting "
         "the first FX session after the US close, vs all days.",
         dict(RATE, start=START, target="FX_IDC:USDINR", map="next FX session"), "USD/INR 21-session % change", 21,
         metric="mean_diff", role="test", registered=REG),
    rule("g_us10y20_sgdinr_21", FACE,
         "US 10-year yield up >= 20 bp over 2 sessions -> SGD/INR (INR per SGD = USDINR/USDSGD) % change over the "
         "next 21 FX sessions, vs all days. Target chosen after the USD/INR result was seen.",
         dict(RATE, start=START, target="FX_IDC:USDINR/FX_IDC:USDSGD", map="next FX session"),
         "SGD/INR 21-session % change", 21, metric="mean_diff", role="test", registered=REG, post_hoc=True),
    rule("g_breadthonly_spx_dd21_vm", FACE,
         "S5TH < 50 and it is the ONLY one of the six flags on -> TVC:SPX dip >= 5% within 21 sessions, vs a "
         "vol-matched day. Found after looking at the Phase-1 output.",
         dict(COMMON, cond="on_breadth == 1 and count == 1", dip=DIP, strata=VOL_STRATA),
         "TVC:SPX dip>=5% within 21 sessions", H, metric="rate_diff", role="test", registered=REG, post_hoc=True),
]

# --- pre-stated tests expected to show no edge (GAP §6 'Tested, no edge') -----------------
NULL_RULES = [
    ("g_vr1_spx_r21", "VIX/VIX3M > 1.0 (vol curve inverted) -> TVC:SPX 21-session return, vs all days.",
     {"input": "CBOE:VIX/CBOE:VIX3M", "op": ">", "threshold": 1.0}, "r21", 21),
    ("g_vr1_spx_r63", "VIX/VIX3M > 1.0 -> TVC:SPX 63-session return, vs all days.",
     {"input": "CBOE:VIX/CBOE:VIX3M", "op": ">", "threshold": 1.0}, "r63", 63),
    ("g_pcce75_spx_r21", "CBOE equity put/call ratio, 10-day average > 0.75 -> TVC:SPX 21-session return, vs all days.",
     {"input": "USI:PCCE", "avg": 10, "op": ">", "threshold": 0.75}, "r21", 21),
    ("g_pcce75_spx_r63", "CBOE equity put/call ratio, 10-day average > 0.75 -> TVC:SPX 63-session return.",
     {"input": "USI:PCCE", "avg": 10, "op": ">", "threshold": 0.75}, "r63", 63),
    ("g_s5th50_spx_r63", "S5TH < 50 -> TVC:SPX 63-session return, vs all days.",
     FLAG_PARAMS["breadth"], "r63", 63),
    ("g_oas50_spx_r63", "HY OAS up >= 0.50 pt over 21 sessions (lag 1 bd) -> TVC:SPX 63-session return.",
     OAS50, "r63", 63),
    ("g_risk01_spx_r63", "0-1 of the six risk flags on -> TVC:SPX 63-session return, vs all days.",
     dict(COMMON, bucket=[0, 1]), "r63", 63),
    ("g_risk3p_spx_r63", "3+ of the six risk flags on -> TVC:SPX 63-session return, vs all days.",
     dict(COMMON, bucket=[3, 6]), "r63", 63),
]
SECTOR_NULL = [("xlf", "AMEX:XLF", "spx"), ("kre", "AMEX:KRE", "spx"), ("xlu", "AMEX:XLU", "spx"),
               ("xlre", "AMEX:XLRE", "spx"), ("banknifty", "NSE:BANKNIFTY", "nifty")]
for _id, _txt, _p, _t, _h in NULL_RULES:
    RULES.append(rule(_id, FACE, _txt, dict(_p, start=START), f"TVC:SPX {_h}-session return", _h,
                      metric="mean_diff", role="test", registered=REG))
for _k, _sym, _bench in SECTOR_NULL:
    _b = "TVC:SPX" if _bench == "spx" else "NSE:NIFTY"
    RULES.append(rule(f"g_us10y20_{_k}_x21", FACE,
                      f"US 10-year yield up >= 20 bp over 2 sessions -> {_sym} return minus {_b} return over the next "
                      f"21 sessions, starting the next session after the yield close, vs all days.",
                      dict(RATE, start=START, target=_sym, bench=_b, map="next session"),
                      f"{_sym} minus {_b}, 21 sessions", 21, metric="mean_diff", role="test", registered=REG))

RULE_BY_ID = {r["id"]: r for r in RULES}


# ============================================================== measure
def _matrix(p: pd.DataFrame, T: dict, d: dict) -> list:
    """Descriptive vol-tercile x flag-bucket dip-odds matrix (SPX and Nifty)."""
    rows = []
    for market in ("spx", "nifty"):
        t = T[market]
        if market == "spx":
            cnt = p["count"]
        else:
            cnt = L.align_signal(p["count"].dropna(), t["close"].index, 0, mode="next")
        df = pd.DataFrame({"dd": t["dd"], "s": t["strata"], "c": cnt.reindex(t["dd"].index)})
        df = df[(df.index >= pd.Timestamp(START)) & df.dd.notna() & df.s.notna() & df.c.notna()]
        for s in (0, 1, 2):
            base = df[df.s == s]
            row = {"market": market, "vol_tercile": int(s), "all_rate": float(base.dd.mean()), "all_n": int(len(base))}
            for key in BUCKETS:
                a, b = BUCKETS[key]
                m = (base.c >= a) & (base.c <= b)
                sub = base[m]
                cond = pd.Series(False, df.index)
                cond.loc[sub.index] = True
                row[f"rate_{key}"] = float(sub.dd.mean()) if len(sub) else None
                row[f"n_{key}"] = int(len(sub))
                row[f"neff_{key}"] = L.nonoverlap_windows(cond, H)
            rows.append(row)
    return rows


def measure(ctx: dict | None = None, return_part: bool = False):
    ctx = dict(ctx or {})
    mat = ctx.get("measured_at") or _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    ledger = Path(ctx.get("ledger") or LEDGER)
    d = _load()
    p = risk_panel(d)
    T = targets(d)
    ev = {}

    def m(rid, y, cond, **kw):
        r = RULE_BY_ID[rid]
        ev[rid] = L.public_evidence(measure_rule(r, y, cond.astype(float).fillna(0).astype(bool)
                                                 .where(cond.notna(), False), ledger=ledger,
                                                 start=START, measured_at=mat, **kw))

    # -- risk buckets
    cnt_us = p["count"]
    for market in ("spx", "nifty"):
        t = T[market]
        cnt = cnt_us if market == "spx" else L.align_signal(cnt_us.dropna(), t["close"].index, 0, mode="next")
        cnt = cnt.reindex(t["dd"].index)
        for key in BUCKETS:
            cond = _cond_bucket(cnt, key)
            valid_ref = cnt.notna()
            m(f"g_risk{key}_{market}_dd21_vm", t["dd"].where(valid_ref), cond, strata=t["strata"])
            m(f"g_risk{key}_{market}_dd21_raw", t["dd"].where(valid_ref), cond)

    spx_t = T["spx"]
    # -- credit
    oas = d["oas"]
    oas_on = L.align_signal((oas - oas.shift(OAS50["change_sessions"])) >= OAS50["threshold"],
                            spx_t["dd"].index, OAS50["publish_lag_bd"], mode="same")
    m("g_oas50_spx_dd21_vm", spx_t["dd"], oas_on, strata=spx_t["strata"])
    m("g_oas50_spx_dd21_raw", spx_t["dd"], oas_on)
    m("g_oas50_spx_r63", spx_t["r63"], oas_on)

    # -- breadth only (post hoc)
    bo = ((p["on_breadth"] == 1) & (p["count"] == 1)).where(p["valid"])
    m("g_breadthonly_spx_dd21_vm", spx_t["dd"].where(p["valid"]), bo, strata=spx_t["strata"])

    # -- rate spike -> INR
    spike = rate_spike(d)
    fx = pd.concat([d["usdinr"], d["usdsgd"]], axis=1, keys=["inr", "sgd"]).dropna()
    sgdinr = fx.inr / fx.sgd
    usdinr = d["usdinr"]
    m("g_us10y20_usdinr_21", L.fwd_return(usdinr, 21), L.align_signal(spike, usdinr.index, 0, mode="next"))
    m("g_us10y20_sgdinr_21", L.fwd_return(sgdinr, 21), L.align_signal(spike, sgdinr.index, 0, mode="next"))

    # -- sector excess after a rate spike (pre-stated, expected null)
    for k, _sym, bench in SECTOR_NULL:
        b = d[bench]
        e = d[k]
        j = pd.concat([e, b], axis=1, keys=["e", "b"]).dropna()
        y = L.fwd_return(j.e, 21) - L.fwd_return(j.b, 21)
        m(f"g_us10y20_{k}_x21", y, L.align_signal(spike, j.index, 0, mode="next"))

    # -- direction nulls
    vr = p["value_curve"]
    m("g_vr1_spx_r21", spx_t["r21"], vr > 1.0)
    m("g_vr1_spx_r63", spx_t["r63"], vr > 1.0)
    pc = L.align_signal(d["pcce"].rolling(10, min_periods=10).mean(), spx_t["close"].index, 0, mode="same")
    m("g_pcce75_spx_r21", spx_t["r21"], (pc > 0.75).where(pc.notna()))
    m("g_pcce75_spx_r63", spx_t["r63"], (pc > 0.75).where(pc.notna()))
    m("g_s5th50_spx_r63", spx_t["r63"], (p["value_breadth"] < 50).where(p["value_breadth"].notna()))
    m("g_risk01_spx_r63", spx_t["r63"].where(p["valid"]), _cond_bucket(p["count"], "01"))
    m("g_risk3p_spx_r63", spx_t["r63"].where(p["valid"]), _cond_bucket(p["count"], "3p"))

    for k, e in ev.items():
        e["face"] = FACE
        e["rule_id"] = k
    if return_part:
        return ev, {"vol_matrix": _matrix(p, T, d)}
    return ev


def measure_part(ctx: dict | None = None, path: Path = PART) -> dict:
    """Measure and write this face's basetable part (raw p_boot, no BH)."""
    ctx = dict(ctx or {})
    ctx.setdefault("measured_at", _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    ev, extra = measure(ctx, return_part=True)
    part = {"schema": 1, "face": FACE, "measured_at": ctx["measured_at"], "sample_start": START,
            "rule_hashes": {k: v["rule_hash"] for k, v in ev.items()},
            "note": "raw p_boot per row; q_bh/labels here are PRE-BH (the assembler applies BH across all faces)",
            "evidence": ev, **extra}
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(part, indent=1, sort_keys=True, default=str))
    os.replace(tmp, path)
    return part


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", default=None, help="rule-ledger path (tests/dev: a scratch file)")
    ap.add_argument("--out", default=str(PART))
    a = ap.parse_args()
    part = measure_part({"ledger": a.ledger}, Path(a.out))
    for k, e in sorted(part["evidence"].items()):
        ci = e.get("ci")
        print(f"{k:28s} n={e['n']:5d} neff={e['n_eff']:4d} ep={e['n_episodes']:3d} mean={e['mean']} "
              f"base={e['base']} diff={e['diff']} ci={ci} halves={e['split_half']} p={e['p_boot']} {e['label']}")
