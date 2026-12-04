#!/usr/bin/env python3
"""📊 Risk gauges insight engine -> data/insights/gauges.json (feed contract,
macro_insights/FEED_SCHEMA.md §1).

Reads: data/xasset_history.parquet (final bars only, ~20 symbols via pyarrow
filters), the measured rows in data/insights_basetable_gauges.json (written by
`python3 pipeline/baserates/gauges.py`), other faces' basetable parts (for the
cross-face Benjamini-Hochberg q), and web/data/macro.json (only its as_of, as a
cross-check). No network, no IBKR. Runs in ~1-2 s. Never raises out of main():
on any error it writes {status:'failed', error} and exits 0.

What it says (owner: SG-based, SGD/INR base, 70% value / 25% swing / 5% options):
  * Verdict = the six pre-registered US risk flags (baserates/gauges.py
    risk_panel), bucket 0-1 / 2 / 3+, stated as 21-session >=5% dip odds
    versus a VOL-MATCHED day (same trailing-RV21 tercile), because an ATR stop
    already prices trailing vol. Never a size multiplier.
  * Findings: live bucket, the stressed bucket, HY OAS +0.50, US10Y spike ->
    INR, US10Y spike -> Bank Nifty (whatever the code labels them).
  * Chips: percentile vs own long history (DESCRIPTIVE context).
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

OUT = ROOT / "data" / "insights" / "gauges.json"
PART = ROOT / "data" / "insights_basetable_gauges.json"
GLOBAL_BT = ROOT / "data" / "insights_basetable.json"
MACRO_JSON = ROOT / "web" / "data" / "macro.json"
FACE = "gauges"
EX = 10_000  # worked-example position size, S$
BT_MAX_AGE_DAYS = 10  # weekly basetable; older -> stale (QA C21)

LABEL_WORD = {"breadth": "NARROW", "curve": "VOL CURVE FLAT", "credit": "CREDIT WIDENING",
              "move": "BOND FEAR", "trend": "BELOW TREND", "vix": "VIX HIGH"}
CHIPS = [  # (id, label, symbol or special, since)
    ("vix", "VIX (S&P 500 30-day implied vol)", "CBOE:VIX"),
    ("vix_vix3m", "VIX / VIX3M (vol curve; >1 = inverted)", "ratio:CBOE:VIX/CBOE:VIX3M"),
    ("vvix", "VVIX (volatility of VIX)", "CBOE:VVIX"),
    ("move", "MOVE (Treasury implied vol)", "TVC:MOVE"),
    ("hy_oas", "HY OAS, pt (junk-bond spread)", "FRED:BAMLH0A0HYM2"),
    ("ig_oas", "IG OAS, pt (investment-grade spread)", "FRED:BAMLC0A0CM"),
    ("t10y2y", "10y - 2y Treasury, pt", "FRED:T10Y2Y"),
    ("t10y3m", "10y - 3m Treasury, pt", "FRED:T10Y3M"),
    ("s5th", "S5TH: % of S&P 500 above 200-day", "INDEX:S5TH"),
    ("s5fi", "S5FI: % of S&P 500 above 50-day", "INDEX:S5FI"),
    ("skew", "CBOE SKEW (tail-hedge demand)", "CBOE:SKEW"),
    ("pcce10", "Equity put/call, 10-day avg", "avg10:USI:PCCE"),
]
FRESH_INPUTS = ["INDEX:S5TH", "CBOE:VIX", "CBOE:VIX3M", "TVC:MOVE", "FRED:BAMLH0A0HYM2", "TVC:SPX",
                "NSE:NIFTY", "TVC:US10Y", "FX_IDC:USDINR", "FX_IDC:USDSGD"]
VERDICT_INPUTS = {"INDEX:S5TH", "CBOE:VIX", "CBOE:VIX3M", "TVC:MOVE", "FRED:BAMLH0A0HYM2", "TVC:SPX"}


def _utc_now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _atomic(path: Path, obj) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, default=str, ensure_ascii=False))
    os.replace(tmp, path)


def _pc(x, nd=1):
    return "n/a" if x is None else f"{x * 100:.{nd}f}%"


def _pp(x, nd=1):
    return "n/a" if x is None else f"{x * 100:+.{nd}f} pp"


def _fin(x):
    return x is not None and not (isinstance(x, float) and (math.isnan(x) or math.isinf(x)))


def _r(x, nd=4):
    return round(float(x), nd) if _fin(x) else None


REASON_PLAIN = [  # insights_lib.label reasons -> owner-facing plain English
    ("non-overlapping", "on separate, non-overlapping months alone the 95% range includes zero"),
    ("halves disagree", "the two halves of the history disagree in sign"),
    ("n_eff", "too few separate months"),
    ("episodes", "too few separate episodes"),
    ("BH q", "does not survive the correction for testing many rules at once"),
    ("after seeing", "the target was picked after seeing results"),
    ("90% only", "passes only at 90% confidence, not 95%"),
    ("Wilson", "the hit rate is not clearly different from the reference"),
    ("CI spans 0", "the 95% range includes zero"),
]


def plain_reasons(e) -> str:
    out = []
    for r in e.get("reasons") or []:
        for key, txt in REASON_PLAIN:
            if key in r and txt not in out:
                out.append(txt)
                break
    return "; ".join(out)


# ================================================================ evidence
def load_evidence(L, BR, G):
    """Gauges evidence with a q_bh across every basetable part on disk (all
    faces). Prefer the global basetable when it holds all our rows with the
    current rule hashes and is at least as new as our part."""
    part = json.loads(PART.read_text()) if PART.exists() else None
    cur = {r["id"]: BR.hash_rule(r) for r in G.RULES}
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
    return ev, {"scope": "parts:" + ",".join(faces), "measured_at": part.get("measured_at"),
                "n_tests_bh": t.get("n_tests_bh"), "part": part}


# =================================================================== build
def build(today=None) -> dict:
    import numpy as np
    import pandas as pd
    import insights_lib as L
    import baserates as BR
    import xasset_store as XS
    from baserates import gauges as G

    today = pd.Timestamp(today or _dt.date.today()).normalize()
    reg = XS.registry()
    ev, bt = load_evidence(L, BR, G)
    cur_hash = {r["id"]: BR.hash_rule(r) for r in G.RULES}
    hash_bad = [k for k, h in cur_hash.items() if k in ev and ev[k].get("rule_hash") != h]
    missing = [k for k in cur_hash if k not in ev]
    for k in hash_bad:
        ev[k]["stale"] = True

    d = G._load(start="2004-01-01")
    p = G.risk_panel(d)
    pv = p[p["valid"]]
    if pv.empty:
        raise RuntimeError("risk panel has no valid day")
    t_last = pv.index[-1]
    row = pv.iloc[-1]
    cnt = int(row["count"])
    bucket = G.bucket_of(cnt)
    prev_cnt = int(pv["count"].iloc[-2]) if len(pv) > 1 else None
    on_flags = [f for f in G.FLAG_PARAMS if row[f"on_{f}"] == 1]
    changed = []
    if len(pv) > 1:
        prow = pv.iloc[-2]
        for f in G.FLAG_PARAMS:
            if prow[f"on_{f}"] != row[f"on_{f}"]:
                changed.append((f, "on" if row[f"on_{f}"] == 1 else "off"))
    spx = d["spx"]
    nif = d["nifty"]

    # ---- vol tercile today (same expanding cut points as the strata)
    def tercile(close):
        rv = L.trailing_rv(close, 21)
        tv = L.vol_terciles(rv)
        return (int(tv.dropna().iloc[-1]) if tv.notna().any() else None), _r(rv.dropna().iloc[-1])
    spx_terc, spx_rv = tercile(spx)
    nif_terc, nif_rv = tercile(nif)
    TERC = {0: "bottom third", 1: "middle third", 2: "top third"}
    part = bt.get("part") or {}
    mat = {(r["market"], r["vol_tercile"]): r for r in part.get("vol_matrix", [])}

    # ---- flag ladder + nearest trigger (distance in typical 21-session moves)
    lad, near, near_off = [], None, None
    recent = pv.iloc[-756:]
    for f in G.FLAG_PARAMS:
        v, tr = float(row[f"value_{f}"]), float(row[f"trig_{f}"])
        if f == "trend":
            dist = v / tr - 1.0
            typ = float(spx.pct_change(21).iloc[-756:].std())
            unit_dist = abs(dist) / typ if typ else None
            dist_txt = f"S&P 500 {v:,.0f} is {abs(dist) * 100:.1f}% {'above' if dist >= 0 else 'below'} its 200-day average {tr:,.0f}"
        else:
            dist = tr - v
            ser = recent[f"value_{f}"]
            typ = float(ser.diff(21).std()) if f != "credit" else float(ser.std())
            unit_dist = abs(dist) / typ if typ else None
            side = "below" if v < tr else "above"
            if f == "credit":
                dist_txt = f"HY OAS 21-session change {v:+.2f} pt vs trigger +{tr:.2f} pt ({abs(dist):.2f} pt {side})"
            elif f == "curve":
                dist_txt = f"{v:.3f} vs trigger {tr:.2f} ({abs(dist):.3f}, {abs(dist) / tr * 100:.1f}% {side})"
            else:
                unit = "%" if f == "breadth" else ""
                dist_txt = (f"{v:.1f}{unit} vs trigger {tr:.1f}{unit} ({abs(dist):.1f} "
                            f"{'points' if f != 'breadth' else 'pp'}, {abs(dist) / abs(tr) * 100:.1f}% {side})")
        is_on = bool(row[f"on_{f}"] == 1)
        lad.append({"flag": G.FLAG_NAMES[f], "key": f, "value": _r(v, 3), "trigger": _r(tr, 3), "on": is_on,
                    "distance": dist_txt, "typical_moves": _r(unit_dist, 2),
                    "input": G.FLAG_PARAMS[f]["input"]})
        if unit_dist is not None and (near is None or unit_dist < near[1]):
            near = (f, unit_dist, v, tr, is_on, dist_txt)
        if not is_on and unit_dist is not None and (near_off is None or unit_dist < near_off[1]):
            near_off = (f, unit_dist, v, tr, is_on, dist_txt)
    lad.sort(key=lambda x: (not x["on"], x["typical_moves"] if x["typical_moves"] is not None else 9e9))

    # ---- evidence handles
    def E(i):
        return ev.get(i) or {}
    live_ids = {"spx": f"g_risk{bucket}_spx_dd21_vm", "nifty": f"g_risk{bucket}_nifty_dd21_vm"}
    e_us, e_in = E(live_ids["spx"]), E(live_ids["nifty"])
    e_us_raw, e_in_raw = E(f"g_risk{bucket}_spx_dd21_raw"), E(f"g_risk{bucket}_nifty_dd21_raw")
    other = "3p" if bucket != "3p" else "01"
    e_oth, e_oth_n = E(f"g_risk{other}_spx_dd21_vm"), E(f"g_risk{other}_nifty_dd21_vm")

    # ---- freshness
    fresh = []
    for s in FRESH_INPUTS:
        try:
            ser = L.series(s, start=str((today - pd.Timedelta(days=60)).date()))
            a = ser.index[-1] if len(ser) else None
        except Exception:
            a = None
        lag = int(reg.get(s, {}).get("expected_lag_days", 2))
        fresh.append(L.freshness(a, lag, today, input=s))
    stale = [f["input"] for f in fresh if not f["ok"]]
    verdict_stale = [s for s in stale if s in VERDICT_INPUTS]
    bt_age = None
    if bt.get("measured_at"):
        bt_age = (pd.Timestamp.now(tz="UTC") - pd.Timestamp(bt["measured_at"])).total_seconds() / 86400
    if not ev or (bt_age is not None and bt_age > BT_MAX_AGE_DAYS) or hash_bad:
        stale.append("basetable")

    # ---- verdict
    names = ", ".join(G.FLAG_SHORT[f] for f in on_flags) or "none"
    # Label table from DESIGN_gauges §3(a). The CALM word claims LOWER dip odds than a
    # vol-matched day, so it needs the live calm term VALIDATED; when only the stressed
    # leg is validated, a 0-1 count honestly reads "NO EXTRA RISK" (critic A3).
    calm_ok = E(f"g_risk01_spx_dd21_vm").get("label") == "VALIDATED"
    if cnt <= 1:
        stem = "CALM" if calm_ok else "NO EXTRA RISK"
        word = stem if cnt == 0 else f"{stem}, BUT {LABEL_WORD[on_flags[0]]}"
    elif cnt == 2:
        word = "NORMAL RISK"
    elif cnt <= 4:
        word = "STRESSED"
    else:
        word = "STRESSED (broad)"
    terms = [{"id": live_ids["spx"], "name": f"Risk flags on ({bucket.replace('01', '0-1').replace('3p', '3+')} bucket), SPX",
              "value": cnt, "state": e_us.get("label", "n/a"), "input": ",".join(G.FLAG_PARAMS[f]["input"] for f in on_flags) or "all six"},
             {"id": live_ids["nifty"], "name": "Same bucket, Nifty", "value": cnt, "state": e_in.get("label", "n/a"),
              "input": "NSE:NIFTY"},
             {"id": f"g_risk{other}_spx_dd21_vm", "name": f"{'Stressed (3+)' if other == '3p' else 'Calm (0-1)'} bucket, SPX (reference)",
              "value": {"3p": "3+", "01": "0-1"}[other], "state": e_oth.get("label", "n/a"), "input": "risk count"}]
    e_3p = E("g_risk3p_spx_dd21_vm")
    # A verdict word needs the leg it relies on to be VALIDATED: the live 3+ term for
    # STRESSED; for 0-1 / 2 flags, the stressed test (the claim is "not in the state
    # that validated as riskier"). Otherwise a neutral state line (label None).
    word_ok = (e_us.get("label") == "VALIDATED") if bucket == "3p" else (e_3p.get("label") == "VALIDATED")
    label = (word if word_ok and not verdict_stale else None)
    tone = "amber" if (verdict_stale or bucket == "3p") else "neutral"

    def ci_txt(e):
        ci = e.get("ci") or [None, None]
        return f"95% range {_pp(ci[0])} to {_pp(ci[1])}"

    def odds_sentence(e, market, raw=None, first=True):
        if not e:
            return f"{market}: base rate not measured yet."
        lead = (f"{market}: {_pc(e.get('mean'))} of past days with this flag count were followed by a fall of 5% or "
                f"more within 21 sessions, vs {_pc(e.get('base'))} on a vol-matched day (a day whose past-month "
                f"volatility sat in the same third of history)" if first else
                f"{market}: {_pc(e.get('mean'))} vs {_pc(e.get('base'))} vol-matched")
        return (lead + (f" and {_pc(raw.get('base'))} on all days" if raw and raw.get("base") is not None else "")
                + f" ({_pp(e.get('diff'))}, {ci_txt(e)}; {e.get('label')}"
                + (f": {plain_reasons(e)}" if e.get("label") != "VALIDATED" and plain_reasons(e) else "") + ")")

    cell_us = mat.get(("spx", spx_terc), {})
    ck = bucket
    vol_line_us = ""
    if cell_us:
        vol_line_us = (f" The S&P 500's own volatility (annualised swing over the last 21 sessions) is {spx_rv * 100:.1f}%, "
                       f"in the {TERC[spx_terc]} of its history; in that third, days with this flag count saw such a dip "
                       f"{_pc(cell_us.get('rate_' + ck))} of the time vs {_pc(cell_us.get('all_rate'))} for every day in "
                       f"the same third ({cell_us.get('neff_' + ck)} non-overlapping months). The flags matter most when "
                       f"volatility is already high: in the top third, 3+ flags meant {_pc(mat.get(('spx', 2), {}).get('rate_3p'))} "
                       f"vs {_pc(mat.get(('spx', 2), {}).get('rate_01'))} with 0-1; in the bottom third they added nothing.")
    near_txt = ""
    if near:
        f, ud, v, tr, is_on, dt_ = near
        near_txt = (f" Nearest trigger: {G.FLAG_SHORT[f]} ({'on; switches off' if is_on else 'off; switches on'} at the "
                    f"trigger): {dt_}, about {ud:.1f}x a typical one-month change of that gauge.")
    chg_txt = ""
    if prev_cnt is not None and prev_cnt != cnt:
        chg_txt = f" Count {'up' if cnt > prev_cnt else 'down'} from {prev_cnt} yesterday ({', '.join(f'{G.FLAG_SHORT[a]} {b}' for a, b in changed)})."
    stale_txt = f" VERDICT STALE: {', '.join(verdict_stale)} not updated on time." if verdict_stale else ""
    halves_txt = (" " + L.split_half_note(e_us.get("split_half"), e_us.get("diff")).replace("Split-half:", "S&P split-half:")
                  + " " + L.split_half_note(e_in.get("split_half"), e_in.get("diff")).replace("Split-half:", "Nifty split-half:"))
    text = (f"{cnt} of 6 US risk flags on ({names}), US close {t_last.date()}.{chg_txt} "
            + odds_sentence(e_us, "S&P 500", e_us_raw) + ". "
            + odds_sentence(e_in, "Nifty 50 (from the next Indian session)", e_in_raw, first=False) + "."
            + halves_txt + vol_line_us + near_txt + stale_txt
            + " This forecasts dip risk, not direction: no flag count or flag we tested has predicted 3-month returns (see Tested, no edge).")
    def _mbar(e):  # materiality bar = 0.25 x sigma of the target (STATISTICS CONTRACT)
        s = (e or {}).get("sigma_target")
        return None if s is None else 0.25 * s

    if bucket == "3p":
        eq = (f"For your equities: with 3+ flags, 5% dips inside a month have come more often than your ATR stop "
              f"(ATR = average true range, the typical daily move, which already reflects recent volatility) implies: "
              f"{_pc(e_us.get('mean'))} vs {_pc(e_us.get('base'))} on a vol-matched day. Worked example: on a S${EX:,} "
              f"position a 5% dip is S${EX * 0.05:,.0f}; history met it about 1 time in {1 / max(e_us.get('mean') or 1, 1e-9):.1f} "
              f"months vs 1 in {1 / max(e_us.get('base') or 1, 1e-9):.1f} on a vol-matched day. "
              + (f"Stagger new entries; this is dip odds, not a size multiplier: keep the ATR-based size."
                 if e_us.get("material") else
                 f"The vol-matched gap ({_pp(e_us.get('diff'))}) is below the materiality bar (a quarter of the "
                 f"spread of the yes/no dip outcome, {_pp(_mbar(e_us))}), so treat it as a review trigger (re-check "
                 f"stops and entry timing), not an automatic change; keep the ATR-based size."))
    else:
        eq = (f"For your equities: no extra risk beyond what your ATR stop already shows (ATR = average true range, the "
              f"typical daily move, which already reflects recent volatility). Worked example: on a S${EX:,} US position "
              f"a 5% dip is S${EX * 0.05:,.0f}; after days like today it came within a month {_pc(e_us.get('mean'))} of the "
              f"time vs {_pc(e_us.get('base'))} on a vol-matched day, a gap the evidence does not firmly separate from "
              f"zero. Keep your usual stop and size; do not size up.")

    # ---- findings
    findings = []

    def f_add(fid, title, plain, impl, eid, live, today_s, rank_key):
        if eid in ev and ev[eid].get("label") != "NULL":
            findings.append({"id": fid, "title": title, "plain": plain, "implication": impl, "evidence_id": eid,
                             "live": bool(live), "today": today_s, "_rank": rank_key})

    def lab_rank(e, live):
        return ({"VALIDATED": 0, "PROVISIONAL": 1, "DESCRIPTIVE": 2, "NULL": 3}.get(e.get("label"), 4), 0 if live else 1)

    def why(e):
        pr = plain_reasons(e)
        return f" It is {e.get('label')} because {pr}." if e.get("label") not in ("VALIDATED", None) and pr else ""

    def mat_bar(e):
        s = e.get("sigma_target")
        return None if s is None else 0.25 * s

    bname = {"01": "0-1", "2": "2", "3p": "3+"}[bucket]
    f_add("g_f_live", f"{cnt} of 6 risk flags on today",
          f"The risk count adds one point for each of six warning lights (breadth, vol curve, credit spread, bond "
          f"volatility, S&P trend, VIX level); today {cnt} is on ({names}), so the {bname} bucket applies. "
          f"A vol-matched day is one whose past-month volatility sat in the same third of history. After such days the "
          f"S&P 500 fell 5% or more within 21 sessions {_pc(e_us.get('mean'))} of the time vs {_pc(e_us.get('base'))} "
          f"on a vol-matched day and {_pc(e_us_raw.get('base'))} on all days ({_pp(e_us.get('diff'))} vol-matched, "
          f"{ci_txt(e_us)}); the Nifty {_pc(e_in.get('mean'))} vs "
          f"{_pc(e_in.get('base'))} ({_pp(e_in.get('diff'))}).{why(e_us)} "
          + L.split_half_note(e_in.get("split_half"), e_in.get("diff")).replace("Split-half:", "Nifty split-half:"),
          "For your equities: " + ("size from your ATR stop as usual; the count does not ask for a smaller or larger "
                                   "position today, and it adds nothing beyond what volatility already shows."
                                   if bucket != "3p" else
                                   ("5% dips have come faster than volatility alone implies; stagger new entries and "
                                    "keep the ATR-based size (this is dip odds, not a size multiplier)."
                                    if e_us.get("material") else
                                    f"5% dips have come faster than volatility alone implies, but the vol-matched gap "
                                    f"({_pp(e_us.get('diff'))}) is below the materiality bar ({_pp(_mbar(e_us))}): treat "
                                    f"it as a review trigger, not an automatic change, and keep the ATR-based size "
                                    f"(dip odds, not a size multiplier).")),
          live_ids["spx"], True, f"{cnt} flag(s): {names}", (0, 0))

    top = mat.get(("spx", 2), {})
    top_n = mat.get(("nifty", 2), {})
    f_add("g_f_other", "What 3+ flags have meant" if other == "3p" else "What 0-1 flags have meant",
          f"On days with {'3 or more' if other == '3p' else '0-1'} flags on, the S&P 500 fell 5% or more within 21 "
          f"sessions {_pc(e_oth.get('mean'))} of the time vs {_pc(e_oth.get('base'))} on a vol-matched day "
          f"({_pp(e_oth.get('diff'))}, {ci_txt(e_oth)}, {e_oth.get('n_episodes')} separate episodes; {e_oth.get('label')}); "
          f"the Nifty {_pc(e_oth_n.get('mean'))} vs {_pc(e_oth_n.get('base'))} ({e_oth_n.get('label')}). "
          + L.split_half_note(e_oth_n.get("split_half"), e_oth_n.get("diff")).replace("Split-half:", "Nifty split-half:")
          + (f" The flags add most when volatility is already high: in the top third of S&P volatility, 3+ flags meant "
             f"{_pc(top.get('rate_3p'))} vs {_pc(top.get('rate_01'))} with 0-1 (Nifty {_pc(top_n.get('rate_3p'))} vs "
             f"{_pc(top_n.get('rate_01'))}); in the bottom third they added nothing." if other == "3p" else ""),
          (f"For your equities: at 3+ flags a S${EX:,} position met a S${EX * 0.05:,.0f} (5%) fall within a month "
           f"about 1 time in {1 / max(e_oth.get('mean') or 1, 1e-9):.1f}, vs 1 in "
           f"{1 / max(e_oth.get('base') or 1, 1e-9):.1f} on a vol-matched day. "
           + ("That gap is above the materiality bar, so this is the state that would change behaviour: stagger "
              "entries then, and keep the ATR-based size (no double cut on top of ATR)."
              if e_oth.get("material") else
              f"That gap ({_pp(e_oth.get('diff'))}) is below the materiality bar (a quarter of the spread of the "
              f"yes/no dip outcome, {_pp(_mbar(e_oth))}), so treat 3+ flags as a review trigger (re-check stops and "
              f"entry timing), not an automatic change; keep the ATR-based size."))
          if other == "3p" else "For your equities: context only.",
          f"g_risk{other}_spx_dd21_vm", False,
          (f"needs {3 - cnt} more flag(s)" if other == "3p" else ""), (0, 1))

    oas = d["oas"]
    oas21 = float(oas.iloc[-1] - oas.iloc[-22]) if len(oas) > 22 else None
    e_oas, e_oas_raw = E("g_oas50_spx_dd21_vm"), E("g_oas50_spx_dd21_raw")
    oas_live = (oas21 or 0) >= G.OAS50["threshold"]
    mb = mat_bar(e_oas)
    f_add("g_f_credit", "Junk-bond spread jump raised dip odds",
          f"HY OAS is the extra yield investors demand to hold junk bonds instead of Treasuries (now {oas.iloc[-1]:.2f} pt, "
          f"{'up' if (oas21 or 0) >= 0 else 'down'} {abs(oas21 or 0):.2f} pt over 21 sessions, as of {oas.index[-1].date()}; "
          f"FRED publishes a day late, so the test uses it one day late). When it rose 0.50 pt or more in 21 sessions, the "
          f"S&P 500 fell 5%+ within a month {_pc(e_oas.get('mean'))} of the time vs {_pc(e_oas_raw.get('base'))} on all "
          f"days and {_pc(e_oas.get('base'))} on a vol-matched day ({_pp(e_oas.get('diff'))} vol-matched, {ci_txt(e_oas)}; "
          f"{e_oas.get('n_episodes')} episodes; {e_oas.get('label')}).{why(e_oas)} "
          + L.split_half_note(e_oas.get("split_half"), e_oas.get("diff")),
          f"For your equities: {'LIVE' if oas_live else 'not live'}. If it fires, review leveraged value names first "
          f"(their shares absorb a credit shock). The vol-matched effect ({_pp(e_oas.get('diff'))}) is "
          f"{'above' if e_oas.get('material') else 'below'} the materiality bar (a quarter of the spread of the yes/no "
          f"dip outcome, {_pp(mb)}), so {'it can change an action' if e_oas.get('material') else 'treat it as a review trigger, not an automatic cut'}.",
          "g_oas50_spx_dd21_vm", oas_live, f"HY OAS 21-session change {oas21:+.2f} pt" if oas21 is not None else "",
          lab_rank(e_oas, oas_live))

    # rate spike -> rupee (pre-stated USD/INR; SGD/INR post hoc)
    y10 = d["us10y"]
    spike = G.rate_spike(d)
    last_spike = spike[spike].index.max() if spike.any() else None
    sessions_since = int((y10.index > last_spike).sum()) if last_spike is not None else None
    spike_live = sessions_since is not None and sessions_since < 21
    chg2 = float(y10.iloc[-1] - y10.iloc[-3]) * 100
    e_inr, e_sgd, e_bn = E("g_us10y20_usdinr_21"), E("g_us10y20_sgdinr_21"), E("g_us10y20_banknifty_x21")
    # materiality for the HOLDING (brief): the rupee drag vs the Nifty's own 21-session sigma
    n08 = nif[nif.index >= pd.Timestamp(G.START)]
    sig_nifty = float(L.fwd_return(n08, 21).std())
    fx = pd.concat([d["usdinr"], d["usdsgd"]], axis=1, keys=["inr", "sgd"]).dropna()
    sgdinr = fx.inr / fx.sgd
    for e in (e_inr, e_sgd):
        if e:
            e["sigma_holding"] = _r(sig_nifty)
            e["holding"] = "NSE:NIFTY 21-session return (local), since 2008"
            e["material_for_holding"] = L.materiality(e.get("diff"), sig_nifty)
    drag = e_sgd.get("diff")
    inr_halves = L.split_half_note(e_inr.get("split_half"), e_inr.get("diff"))
    f_add("g_f_rates_inr", "US rate spike, rupee drag follows",
          f"The US 10-year yield moved {chg2:+.0f} bp over the last 2 sessions to {y10.iloc[-1]:.2f}% (bp = basis point, "
          f"0.01 pt)" + (f"; the last 20 bp+ two-session rise ended {last_spike.date()}" if last_spike is not None else "")
          + f". After such rises USD/INR went up {_pc(e_inr.get('mean'), 2)} over the next 21 FX sessions vs "
          f"{_pc(e_inr.get('base'), 2)} on all days ({_pp(e_inr.get('diff'), 2)}, {ci_txt(e_inr)}; {e_inr.get('label')}).{why(e_inr)} "
          f"USD/INR {inr_halves[0].lower() + inr_halves[1:]} For a Singapore-dollar investor, SGD/INR (rupees per S$, now "
          f"{sgdinr.iloc[-1]:.2f}) rose {_pc(e_sgd.get('mean'), 2)} vs {_pc(e_sgd.get('base'), 2)} ({e_sgd.get('label')}: "
          f"target picked after the USD/INR result).",
          f"For your equities: about {(drag or 0) * 100:.2f} pt extra currency drag on S$-held India shares over the "
          f"month, i.e. S${EX * (drag or 0):,.0f} on S${EX:,}. The Nifty moves about {sig_nifty * 100:.1f}% in a typical "
          f"month, so the materiality bar is {sig_nifty * 25:.1f} pt and this drag is "
          f"{'above' if L.materiality(drag, sig_nifty) else 'below'} it: context, not a reason to change the India weight "
          f"in the value sleeve.",
          "g_us10y20_usdinr_21", spike_live,
          f"US10Y {chg2:+.0f} bp in 2 sessions" + (f"; {sessions_since} session(s) since the last spike" if sessions_since is not None else ""),
          lab_rank(e_inr, spike_live))

    bn = e_bn.get("diff") or 0.0
    f_add("g_f_rates_bank", "Bank Nifty lagged after US rate spikes",
          f"Bank Nifty is the index of Indian bank shares. After a 20 bp+ two-session rise in the US 10-year it "
          f"{'trailed' if bn < 0 else 'beat'} the Nifty by {abs(bn) * 100:.1f} pt over the next 21 sessions "
          f"({ci_txt(e_bn)}; {e_bn.get('n_episodes')} episodes; {e_bn.get('label')}).{why(e_bn)} "
          + L.split_half_note(e_bn.get("split_half"), e_bn.get("diff"))
          + " The same test on US financials, regional banks, utilities and REITs showed no edge.",
          ("For your equities: context only until it validates. " if e_bn.get("label") != "VALIDATED" else "For your equities: ")
          + f"If you are adding India banks this month, a {abs(bn) * 100:.1f} pt relative lag is S${EX * abs(bn):,.0f} "
          f"on S${EX:,}.",
          "g_us10y20_banknifty_x21", spike_live, f"spike {'live' if spike_live else 'not live'}", lab_rank(e_bn, spike_live))
    findings.sort(key=lambda x: x["_rank"])
    findings = findings[:5]
    for f in findings:
        f.pop("_rank", None)
    fids = {f["id"] for f in findings}

    # ---- recs (materiality gate: an action changes only on VALIDATED + material)
    recs = []

    def r_add(text, fid, applies):
        if fid in fids and len(recs) < 4:
            recs.append({"rank": len(recs) + 1, "text": text, "finding_ids": [fid], "applies_to": applies, "private": False})
    if bucket == "3p" and e_us.get("label") == "VALIDATED" and e_us.get("material"):
        r_add("Stagger new US and India entries over several sessions: 5%+ dips have come faster than your ATR implies. "
              "Keep the ATR-based size itself (dip odds, not a size multiplier).", "g_f_live", ["US", "India", "swing", "value"])
    else:
        r_add("Keep your usual ATR-based stops and sizes on US and India entries: the risk count shows no extra dip risk "
              "beyond today's volatility. Do not size up either.", "g_f_live", ["US", "India", "swing", "value"])
    if near_off:
        f, ud, v, tr, is_on, dt_ = near_off
        r_add(f"Watch {G.FLAG_SHORT[f]}, the closest flag to switching on: {dt_}. "
              + (f"One more flag makes {cnt + 1}; 3 flags is the stressed bucket ({_pc(e_3p.get('mean'))} dip odds vs "
                 f"{_pc(e_3p.get('base'))} vol-matched)." if cnt < 3 else ""),
              "g_f_other" if "g_f_other" in fids else "g_f_live", ["US", "India"])
    if "g_f_rates_inr" in fids and spike_live:
        r_add(f"India via SGD: allow for about {(drag or 0) * 100:.1f} pt extra rupee drag this month "
              f"(S${EX * (drag or 0):,.0f} per S${EX:,}). It is below the materiality bar, so no change to the India weight.",
              "g_f_rates_inr", ["India", "SGD", "value"])
    if "g_f_credit" in fids:
        r_add(f"Value sleeve: credit is the trigger to watch. The HY OAS 21-session change is {oas21:+.2f} pt; the flag "
              f"fires at +0.30 and the tested alarm at +0.50. Review leveraged names first if it does.",
              "g_f_credit", ["US", "value"])

    # ---- tables
    ladder = {"id": "flag_ladder", "title": "Six risk flags: where each stands",
              "columns": [{"key": "flag", "label": "Flag", "fmt": "text", "tip": "Pre-registered 2026-09-25; one point each"},
                          {"key": "value", "label": "Now", "fmt": "num2", "tip": "Latest US close (HY OAS: 21-session change, lagged one day)"},
                          {"key": "trigger", "label": "Trigger", "fmt": "num2", "tip": "Level that turns the flag on (MOVE/VIX: trailing 3-year 80th percentile; trend: 200-day average)"},
                          {"key": "on", "label": "On?", "fmt": "bool", "tip": "Flag on today"},
                          {"key": "distance", "label": "Distance", "fmt": "text", "tip": "How far the gauge is from flipping"},
                          {"key": "typical_moves", "label": "x typical month", "fmt": "num2", "tip": "Distance divided by the gauge's typical 21-session move over 3 years; smaller = closer to flipping"}],
              "rows": lad, "note": f"As of US close {t_last.date()}. Count {cnt}/6. Thresholds are round numbers fixed before measurement.",
              "private": False}
    mrows = []
    for (mk, tc), r in sorted(mat.items()):
        mrows.append({"market": {"spx": "S&P 500", "nifty": "Nifty 50"}[mk], "vol": TERC[tc],
                      "today": bool((mk == "spx" and tc == spx_terc) or (mk == "nifty" and tc == nif_terc)),
                      "all": _r(r["all_rate"]), "b01": _r(r.get("rate_01")), "b2": _r(r.get("rate_2")),
                      "b3p": _r(r.get("rate_3p")), "n01": r.get("n_01"), "n2": r.get("n_2"), "n3p": r.get("n_3p"),
                      "neff3p": r.get("neff_3p")})
    matrix = {"id": "vol_matrix", "title": "Dip odds by volatility third and flag count (why the verdict is vol-matched)",
              "columns": [{"key": "market", "label": "Index", "fmt": "text", "tip": "Target index"},
                          {"key": "vol", "label": "Recent volatility", "fmt": "text", "tip": "Third of history of the index's trailing 21-session realised volatility (cut points use only past data)"},
                          {"key": "today", "label": "Today", "fmt": "bool", "tip": "Today's volatility third"},
                          {"key": "all", "label": "All days", "fmt": "pct1", "tip": "Share of days followed by a 5%+ fall within 21 sessions"},
                          {"key": "b01", "label": "0-1 flags", "fmt": "pct1", "tip": "Same, when 0-1 flags were on"},
                          {"key": "b2", "label": "2 flags", "fmt": "pct1", "tip": "Same, 2 flags"},
                          {"key": "b3p", "label": "3+ flags", "fmt": "pct1", "tip": "Same, 3 or more flags"},
                          {"key": "n01", "label": "n 0-1", "fmt": "int", "tip": "Days in the cell"},
                          {"key": "n3p", "label": "n 3+", "fmt": "int", "tip": "Days in the cell"},
                          {"key": "neff3p", "label": "months 3+", "fmt": "int", "tip": "Non-overlapping 21-session windows in the 3+ cell"}],
              "rows": mrows,
              "note": "DESCRIPTIVE cells from 2008. Overlapping daily samples; small cells (n under ~100) are noisy. "
                      "The flags add most where volatility is already high; in the bottom third they add nothing.",
              "private": False}

    # ---- chips
    chips = []
    for cid, lab_, sym in CHIPS:
        try:
            if sym.startswith("ratio:"):
                a, b = sym[6:].split("/")
                w = L.load([a, b]).dropna()
                s = w[a] / w[b]
            elif sym.startswith("avg10:"):
                s = L.series(sym[6:]).rolling(10, min_periods=10).mean().dropna()
            else:
                s = L.series(sym)
            if len(s):
                chips.append(L.chip(cid, lab_, s))
        except Exception:
            continue

    tested_null = sorted(k for k, e in ev.items() if e.get("label") == "NULL" and k in cur_hash
                         and G.RULE_BY_ID[k]["role"] == "test")

    try:
        macro_asof = json.loads(MACRO_JSON.read_text()).get("as_of")
    except Exception:
        macro_asof = None

    block = {
        "face": FACE, "as_of": str(t_last.date()), "built_at_utc": _utc_now(),
        "status": "stale" if (verdict_stale or "basetable" in stale) else "ok",
        "verdict": {"label": label, "tone": tone, "text": text, "equity_line": eq, "terms": terms,
                    "bucket": bucket, "count": cnt, "flags_on": on_flags,
                    "nearest_trigger": ({"flag": near[0], "value": _r(near[2], 3), "trigger": _r(near[3], 3),
                                         "typical_moves": _r(near[1], 2), "distance": near[5]} if near else None),
                    "vol_tercile": {"spx": spx_terc, "spx_rv21": spx_rv, "nifty": nif_terc, "nifty_rv21": nif_rv}},
        "findings": findings, "recs": recs, "tables": [ladder, matrix], "chips": chips,
        "tested_null": tested_null,
        "evidence": {k: {kk: vv for kk, vv in L.public_evidence(v).items() if kk not in ("ledger", "face", "stale")}
                     for k, v in sorted(ev.items())},
        "freshness": fresh, "stale": stale,
        "regime_model": _regime_model_entry(),
        "basetable": {"scope": bt.get("scope"), "measured_at": bt.get("measured_at"), "n_tests_bh": bt.get("n_tests_bh"),
                      "age_days": _r(bt_age, 2), "hash_mismatch": hash_bad, "missing": missing, "macro_json_as_of": macro_asof},
    }
    return block


def _regime_model_entry():
    """M-025 regime read (2026-10-19, site assessment Wave E1): P(risk-off within 21 sessions) from
    web/data/regime.json. CONTEXT ONLY — never one of the six flags and never in their count; the
    tile the Macro gauges face draws from this is grey by rule. None when the file is missing;
    a non-ok status is passed through so the UI can stay silent."""
    try:
        r = json.loads((MACRO_JSON.parent / "regime.json").read_text())
    except Exception:
        return None
    if r.get("status") != "ok":
        return {"status": r.get("status") or "missing", "as_of": r.get("as_of")}
    return {"status": "ok", "as_of": r.get("as_of"), "p_riskoff_21d": r.get("p_riskoff_21d"),
            "base_rate": r.get("base_rate"), "state_label": r.get("state_label"),
            "model_version": r.get("model_version"), "target": r.get("target"),
            "calibration_note": r.get("calibration_note"),
            "champion": (r.get("champion") or {}).get("name")}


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
        print(f"engine_gauges_insights: {block['status']} as_of {block['as_of']} label={block['verdict']['label']!r} "
              f"findings={len(block['findings'])} recs={len(block['recs'])} ev={len(block['evidence'])} "
              f"null={len(block['tested_null'])} stale={block['stale']} {time.time() - t0:.1f}s"
              + (f" ERR {block.get('error')}" if block.get("error") else ""))
    except Exception as e:  # never raise out of main
        blk = {"face": FACE, "as_of": None, "built_at_utc": _utc_now(), "status": "failed",
               "error": f"{type(e).__name__}: {e}"[:500], "trace": traceback.format_exc()[-1500:],
               "verdict": {"label": None, "tone": "amber", "text": "Risk gauges insight engine failed; see error.",
                           "equity_line": "For your equities: no risk reading today (engine failed).", "terms": []},
               "findings": [], "recs": [], "tables": [], "chips": [], "tested_null": [], "evidence": {},
               "freshness": [], "stale": ["engine"]}
        try:
            _atomic(OUT, blk)
        except Exception:
            pass
        print(f"engine_gauges_insights: FAILED {blk['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
