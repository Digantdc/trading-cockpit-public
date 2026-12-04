#!/usr/bin/env python3
"""₿ Crypto -> equities insight engine -> data/insights/crypto.json (feed contract,
macro_insights/FEED_SCHEMA.md §1).

Owner: SG-based, SGD/INR base, NO crypto sleeve. The face therefore answers one
question: which stocks does crypto move, by how much, and is a Monday gap coming?

Reads: data/xasset_history.parquet (final bars only, ~30 symbols via pyarrow
filters), the scratch pull data/xasset_probe_import/crypto/extra_symbols.parquet
(symbols the store lacks: BITF), data/ohlcv.parquet (only the owner's US tickers,
pyarrow filter), web/data/{watchlists,picks,options_picks,crypto}.json, and the
measured rows in data/insights_basetable_crypto.json (written weekly by
`python3 pipeline/baserates/crypto.py`) plus the other faces' parts for the
cross-face Benjamini-Hochberg q. No network, no IBKR, no Yahoo. Runs in ~2-3 s.
Never raises out of main(): on any error it writes {status:'failed', error}.

Output rules
  * Verdict: a neutral STATE LINE (label null): crypto state predicts nothing for
    QQQ/IWM (the NULL tests), so no verdict word. Tone turns amber only while the
    weekend-gap monitor is armed and its rule is VALIDATED.
  * Exposure table: 52-week WEEKLY beta vs IBIT (bitcoin sampled at the US close,
    fully synchronous with the stock), vs QQQ, correlations, regime. The BTC UTC
    close is 4 h after the US close; joining it to the NEXT US session (20 h
    offset) attenuates weekly betas 20-25% and flips regimes (MSTR 1.31 -> 1.01,
    BTDR 0.93 -> 0.28), so it is used for timing rules only (lane note has both).
  * Owner rows (watchlists + stock/option picks) with a material BTC beta are a
    separate private:true table and rec.
  * BINANCE:BTCUSDT.P_PREMIUM is never read (units unverified).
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

OUT = ROOT / "data" / "insights" / "crypto.json"
PART = ROOT / "data" / "insights_basetable_crypto.json"
GLOBAL_BT = ROOT / "data" / "insights_basetable.json"
WEB = ROOT / "web" / "data"
FACE = "crypto"
EX = 10_000  # worked-example position size, S$
BASETABLE_MAX_AGE = 10  # days before the base rates count as stale
OWNER_ROWS = 20  # owner table shows the top 20 material names by BTC beta (feed size)

CHIPS = [  # (id, label, kind, symbol, since)
    ("btc_vs_200d", "BTC vs its 200-day average", "vs200", "INDEX:BTCUSD", "2014-01-01"),
    ("btc_d", "BTC dominance, % (TradingView top-125)", "level", "CRYPTOCAP:BTC.D", None),
    ("total3_1m", "TOTAL3 1M change (crypto cap ex BTC and ETH)", "chg30", "CRYPTOCAP:TOTAL3", None),
    ("usdt_d", "USDT dominance, % (Tether share of crypto cap)", "level", "CRYPTOCAP:USDT.D", None),
    ("dvol", "DVOL (BTC 30-day implied vol, 'crypto VIX')", "level", "DERIBIT:DVOL", None),
]
FRESH_INPUTS = [("INDEX:BTCUSD", "cal"), ("CRYPTOCAP:BTC.D", "cal"), ("CRYPTOCAP:TOTAL3", "cal"),
                ("CRYPTOCAP:USDT.D", "cal"), ("DERIBIT:DVOL", "cal"), ("NASDAQ:QQQ", "bd"),
                ("NASDAQ:IBIT", "bd"), ("NASDAQ:COIN", "bd")]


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


def _pc(x, nd=1, sign=False):
    if not _fin(x):
        return "n/a"
    return f"{x * 100:+.{nd}f}%" if sign else f"{x * 100:.{nd}f}%"


def _pt(x, nd=1):
    return "n/a" if not _fin(x) else f"{x * 100:+.{nd}f} pts"


def _ord(p):
    if not _fin(p):
        return "n/a"
    n = int(round(p))
    suf = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suf} percentile"


def _short(s):
    return s.split(":", 1)[-1]


def _ci_txt(ev, pts=True):
    ci = (ev or {}).get("ci")
    if not ci or ci[0] is None:
        return "too few cases for a range"
    f = _pt if pts else (lambda x: f"{x:+.2f}")
    return f"95% range {f(ci[0])} to {f(ci[1])}"


# ================================================================ evidence
def load_evidence(L, BR, C):
    """Crypto evidence with a q_bh across every basetable part on disk (all
    faces). Prefer the global basetable when it holds all our rows with the
    current rule hashes and is at least as new as our part."""
    part = json.loads(PART.read_text()) if PART.exists() else None
    cur = {r["id"]: BR.hash_rule(r) for r in C.RULES}
    glob_bt = BR.read_basetable(GLOBAL_BT) if GLOBAL_BT.exists() else None
    if glob_bt and part:
        gev = BR.evidence_for(FACE, glob_bt)
        if (set(cur) <= set(gev) and all(gev[k].get("rule_hash") == h for k, h in cur.items())
                and str(glob_bt.get("measured_at") or "") >= str(part.get("measured_at") or "")):
            return gev, {"scope": "global basetable", "measured_at": glob_bt.get("measured_at"),
                         "n_tests_bh": glob_bt.get("n_tests_bh")}
    if not part:
        return {}, {"scope": "none", "measured_at": None, "n_tests_bh": 0}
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
                "n_tests_bh": t.get("n_tests_bh")}


def _slim(e: dict) -> dict:
    """Evidence for the feed: contract keys + the few extras the drawer uses."""
    keep = ("rule", "rule_hash", "target", "horizon", "n", "n_eff", "n_episodes", "hit", "median", "mean", "base",
            "diff", "ci", "ci_level", "method", "split_half", "q_bh", "span", "label", "measured_at",
            "sigma_target", "material", "ci90", "ci_nonoverlap", "p_boot", "role", "post_hoc", "reasons",
            "wilson", "wilson_ref", "rule_id", "level_mae_median", "stale")
    return {k: e[k] for k in keep if k in e}


def beta_frame(closes, ibit, qqq, C):
    """Vectorised baserates.crypto.beta_stats for every column of `closes` (same
    semantics: weekly W-FRI last closes, joint dropna, last BETA_WEEKS weeks,
    >= BETA_MIN_WEEKS required). One resample instead of three per name."""
    import numpy as np
    wk = closes.resample("W-FRI").last().pct_change(fill_method=None)
    b = ibit.dropna().resample("W-FRI").last().pct_change(fill_method=None)
    q = qqq.dropna().resample("W-FRI").last().pct_change(fill_method=None)
    out = {}
    for col in wk.columns:
        d = wk[[col]].assign(b=b, q=q).dropna().iloc[-C.BETA_WEEKS:]
        if len(d) < C.BETA_MIN_WEEKS:
            continue
        r, bb, qq = d[col].to_numpy(float), d.b.to_numpy(float), d.q.to_numpy(float)
        vb, vq = bb.var(ddof=1), qq.var(ddof=1)
        if not (vb > 0 and vq > 0):
            continue
        cb, cq = float(np.corrcoef(r, bb)[0, 1]), float(np.corrcoef(r, qq)[0, 1])
        out[col] = {"beta_btc": float(np.cov(r, bb)[0, 1] / vb), "beta_qqq": float(np.cov(r, qq)[0, 1] / vq),
                    "corr_btc": cb, "corr_qqq": cq, "weeks": int(len(d)), "regime": C.regime(cb, cq)}
    return out


# =================================================================== build
def build(today=None) -> dict:
    import numpy as np
    import pandas as pd
    import insights_lib as L
    import baserates as BR
    import baserates.crypto as C
    import xasset_store as XS

    t_sgt = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=8)))
    today = pd.Timestamp(today or t_sgt.date())
    reg = XS.registry()
    ev, ev_meta = load_evidence(L, BR, C)
    E = lambda k: ev.get(k) or {}  # noqa: E731
    lab = lambda k: E(k).get("label")  # noqa: E731

    # ------------------------------------------------------------ inputs
    q = L.series(C.QQQ)
    us = q.index
    as_of = us[-1]
    btc = L.series(C.BTC)                          # UTC daily closes, final bars only
    ibit = L.series(C.IBIT).reindex(us)
    syms = [s for s, _, _ in C.UNIVERSE]
    cl = C.closes_us(syms, us, start="2024-06-01")
    cl = cl.loc[:, cl.notna().any()]
    try:
        live = json.loads((WEB / "crypto.json").read_text())
    except Exception:
        live = {}
    live_btc = next((r.get("price") for r in live.get("rows", []) if r.get("symbol") == "BTC"), None)

    # ------------------------------------------------------------ chips
    chips, cval = [], {}
    for cid, label, kind, sym, since in CHIPS:
        s = L.series(sym)
        if kind == "vs200":
            sma = s.rolling(200, min_periods=200).mean()
            s = (s / sma - 1).dropna()
        elif kind == "chg30":
            s = s.asfreq("D").ffill(limit=3).pct_change(30, fill_method=None).dropna()
        c = L.chip(cid, label, s, since=since)
        chips.append(c)
        cval[cid] = c
    btc_px = float(btc.iloc[-1])
    btc_date = btc.index[-1]
    r30 = float(btc.iloc[-1] / btc.asfreq("D").ffill().iloc[-31] - 1) if len(btc) > 31 else None
    dom = L.series("CRYPTOCAP:BTC.D")
    dom_chg = float(dom.iloc[-1] - dom.asfreq("D").ffill().iloc[-31]) if len(dom) > 31 else None
    vs200 = cval["btc_vs_200d"]["value"]
    dv = cval["dvol"]

    # ------------------------------------------------------------ exposure (IBIT-synchronous weekly betas)
    rank_ev = E("cr_beta_rank_xs")
    band = rank_ev.get("level_mae_median")
    band = 0.35 if not _fin(band) else round(band, 2)
    rows = []
    bf = beta_frame(cl, ibit, q, C)
    for s in cl.columns:
        bs = bf.get(s)
        if bs is None:
            continue
        px = cl[s].dropna()
        r21 = float(px.iloc[-1] / px.iloc[-22] - 1) if len(px) > 22 else None
        gid = f"cr_wknd_open_sign_{_short(s).lower()}"
        g = E(gid)
        gap = (f"{g['mean'] * 100:.0f}% of {g['n']} vs {g['base'] * 100:.0f}% ({g['label']})"
               if g.get("mean") is not None and g.get("base") is not None else "")
        rows.append({"ticker": _short(s), "group": C.UNI[s][0], "regime": bs["regime"],
                     "beta_btc": _r(bs["beta_btc"], 2), "beta_qqq": _r(bs["beta_qqq"], 2),
                     "corr_btc": _r(bs["corr_btc"], 2), "corr_qqq": _r(bs["corr_qqq"], 2),
                     "r21": _r(r21), "if_btc_m10": _r(-0.10 * bs["beta_btc"]), "gap_odds": gap})
    rows.sort(key=lambda r: -(r["beta_btc"] or -9))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    btc_led = [r["ticker"] for r in rows if r["regime"] == "BTC-led"]
    qqq_led = [r["ticker"] for r in rows if r["regime"] == "QQQ-led"]
    mixed = [r["ticker"] for r in rows if r["regime"] == "mixed"]
    top3 = rows[:3]

    # owner names (PRIVATE)
    owner = C.owner_us_tickers(WEB)
    orows, n_owner_material = [], 0
    try:
        oc = C.ohlcv_closes(list(owner), "2024-06-01")
        uni_short = {_short(s) for s in syms}
        obf = beta_frame(oc.reindex(us), ibit, q, C)
        for t in oc.columns:
            bs = obf.get(t)
            if bs is None:
                continue
            if bs["beta_btc"] >= C.OWNER_MATERIAL_BETA and bs["corr_btc"] >= C.OWNER_MATERIAL_CORR:
                px = oc[t].dropna()
                orows.append({"ticker": t, "source": ", ".join(owner.get(t, [])), "regime": bs["regime"],
                              "beta_btc": _r(bs["beta_btc"], 2), "beta_qqq": _r(bs["beta_qqq"], 2),
                              "corr_btc": _r(bs["corr_btc"], 2), "corr_qqq": _r(bs["corr_qqq"], 2),
                              "r21": _r(float(px.iloc[-1] / px.iloc[-22] - 1)) if len(px) > 22 else None,
                              "if_btc_m10": _r(-0.10 * bs["beta_btc"]),
                              "crypto_list": "yes" if t in uni_short else "", "private": True})
        orows.sort(key=lambda r: -r["beta_btc"])
        n_owner_material = len(orows)
        orows = orows[:OWNER_ROWS]
    except Exception as e:  # owner table is optional
        orows = []
        print(f"WARN owner exposure: {type(e).__name__}: {e}")

    # ------------------------------------------------------------ weekend-gap monitor
    b_final = btc
    last_b = b_final.index[-1]
    sun = last_b - pd.Timedelta(days=(last_b.weekday() + 1) % 7)          # latest Sunday <= last final bar
    pre_c = us[us < sun - pd.Timedelta(days=1)]
    pre = pre_c[-1] if len(pre_c) else None
    wk = {"armed": False, "live": False, "provisional": None}
    if pre is not None and pre in b_final.index and sun in b_final.index:
        bw = float(b_final[sun] / b_final[pre] - 1)
        resolved = bool((us > sun).any())
        post = us[us > sun][0] if resolved else None
        wk.update({"friday": str(pre.date()), "sunday": str(sun.date()), "btc_move": _r(bw),
                   "armed": abs(bw) >= C.ARM, "resolved": resolved,
                   "monday": str(post.date()) if post is not None else None})
        wk["live"] = wk["armed"] and not resolved
        if resolved:
            outs = []
            for s in C.GAP_NAMES:
                t = C.weekend_table(s, b_final, start=str((pre - pd.Timedelta(days=10)).date()))
                if not t.empty and post in t.index:
                    gp = float(t.loc[post, "gap"])
                    outs.append({"ticker": _short(s), "gap": _r(gp),
                                 "same_side": bool(np.sign(gp) == np.sign(bw) and gp != 0)})
            wk["outcomes"] = outs
    # weekend in progress (Friday's UTC bar is final, Sunday's is not yet): provisional, from the live snapshot
    nxt_pre = us[-1] if len(us) and us[-1] > sun and us[-1].weekday() == 4 else None
    if nxt_pre is not None and nxt_pre in b_final.index and live_btc:
        wk["provisional"] = {"friday": str(nxt_pre.date()), "btc_move_live": _r(live_btc / float(b_final[nxt_pre]) - 1),
                             "fetched_at_utc": live.get("fetched_at_utc")}
    armed_12m = None
    try:
        t_c = C.weekend_table("NASDAQ:COIN", b_final, start=str((as_of - pd.Timedelta(days=365)).date()))
        armed_12m = int(t_c.armed.sum()) if not t_c.empty else 0
        n_wk_12m = int(len(t_c))
    except Exception:
        n_wk_12m = None
    gap_valid = [_short(s) for s in C.GAP_NAMES if lab(f"cr_wknd_open_sign_{_short(s).lower()}") == "VALIDATED"]
    size_valid = [_short(s) for s in C.GAP_NAMES if lab(f"cr_wknd_gapsize_{_short(s).lower()}") == "VALIDATED"]
    if wk.get("live"):
        wk_line = (f"ARMED: BTC {_pc(wk['btc_move'], 1, True)} from Friday {wk['friday']} to Sunday {wk['sunday']} "
                   f"(UTC closes); Monday's open in COIN, RIOT, MARA, CLSK is expected on bitcoin's side")
    elif wk.get("friday"):
        wk_line = (f"not armed: last weekend BTC moved {_pc(wk.get('btc_move'), 1, True)} (Friday {wk['friday']} to "
                   f"Sunday {wk['sunday']} UTC closes; the trigger is 5%)")
        if wk.get("armed") and wk.get("resolved"):
            wk_line = (f"last weekend was armed (BTC {_pc(wk['btc_move'], 1, True)}); Monday {wk.get('monday')} "
                       f"opened on bitcoin's side in {sum(o['same_side'] for o in wk.get('outcomes', []))} of "
                       f"{len(wk.get('outcomes', []))} names")
    else:
        wk_line = "no complete weekend in the data yet"
    if wk.get("provisional"):
        wk_line += (f"; this weekend so far BTC {_pc(wk['provisional']['btc_move_live'], 1, True)} since Friday's "
                    f"UTC close (live snapshot, provisional)")

    # ------------------------------------------------------------ verdict (state line)
    null_ids = sorted(k for k, e in ev.items() if e.get("label") == "NULL")
    idx_null = [k for k in null_ids if k.endswith(("_qqq", "_iwm")) and "wknd" not in k]
    tone = "amber" if (wk.get("live") and gap_valid) else "neutral"
    text = (f"BTC ${btc_px:,.0f} at the {btc_date.date()} UTC close, {_pc(vs200, 1, True)} vs its 200-day average "
            f"({_ord(cval['btc_vs_200d']['pctl'])} since 2014), {_pc(r30, 1, True)} in 30 days"
            + (f"; live ${live_btc:,.0f} at {live.get('fetched_at_utc', '')[11:16]} UTC" if live_btc else "")
            + f". Dominance {cval['btc_d']['value']:.1f}% (bitcoin's share of TradingView's top-125 coins"
            + (f", {dom_chg:+.1f} pt in 30 days" if _fin(dom_chg) else "") + "). "
            + f"TOTAL3 (crypto excluding BTC and ETH) {_pc(cval['total3_1m']['value'], 1, True)} in 30 days "
            f"({_ord(cval['total3_1m']['pctl'])}). DVOL {dv['value']:.0f} ({_ord(dv['pctl'])} since "
            f"{dv['hist_from'][:4]}). No validated equity-timing signal: {len(idx_null)} pre-registered crypto "
            "tests on QQQ/IWM found no edge.")
    lead = ", ".join(f"{r['ticker']} {r['beta_btc']:.2f}" for r in top3)
    equity_line = (f"For your equities: crypto did not time QQQ or IWM in {len(idx_null)} pre-registered tests (India/Asia "
                   f"indices were not separately tested, so there is no measured case for timing them off crypto either). Your "
                   f"crypto exposure sits in named stocks: {lead} move most per 1% of bitcoin (beta; ±{band:.2f}). "
                   f"Worked example: for a S${EX:,} {top3[0]['ticker']} position, beta implies about "
                   f"S${abs(top3[0]['if_btc_m10']) * EX:,.0f} for a 10% bitcoin week (beta × 10%; illustrative, not a forecast). Weekend gap monitor: {wk_line}.")
    terms = [
        {"id": "cr_beta_rank_xs", "name": "Exposure rank (who moves with BTC)", "value": lead,
         "state": lab("cr_beta_rank_xs"), "input": "NASDAQ:IBIT"},
        {"id": "cr_wknd_open_sign_pool4", "name": "Weekend gap monitor", "value": "armed" if wk.get("live") else "not armed",
         "state": lab("cr_wknd_open_sign_pool4"), "input": "INDEX:BTCUSD"},
        {"id": "cr_below200_qqq", "name": "BTC vs 200-day -> QQQ", "value": _r(vs200),
         "state": lab("cr_below200_qqq"), "input": "INDEX:BTCUSD"},
    ]
    verdict = {"label": None, "tone": tone, "text": text, "equity_line": equity_line, "terms": terms}

    # ------------------------------------------------------------ findings
    findings = []
    if rank_ev:
        ci = rank_ev.get("ci") or [None, None]
        npos = round((rank_ev.get("hit") or 0) * (rank_ev.get("n") or 0))
        findings.append({
            "id": "cr_f_exposure", "title": "Which stocks move with bitcoin",
            "plain": (f"Beta to bitcoin = the stock's average weekly move per 1% weekly move in bitcoin over the last "
                      f"52 weeks (bitcoin read through IBIT, the iShares bitcoin ETF, so both are priced at the US "
                      f"close). Today {lead}; example: a 10% bitcoin drop implies about "
                      f"{_pc(top3[0]['if_btc_m10'], 0, True)} for {top3[0]['ticker']} (beta × −10%; illustrative, not a forecast). The ORDER holds up: at "
                      f"{rank_ev.get('n')} month-ends since 2022 the trailing ranking matched the next month's ranking "
                      f"with a rank correlation (Spearman; 1 = identical order, 0 = unrelated) of "
                      f"{rank_ev['diff']:+.2f} on average (95% range {ci[0]:+.2f} to {ci[1]:+.2f}), positive in "
                      f"{npos} of {rank_ev.get('n')} months. The exact number is loose: next month's beta was "
                      f"typically {band:.2f} away. Regime: BTC-led = moves more with bitcoin than with QQQ "
                      f"(weekly correlation at least 0.10 higher); now BTC-led {', '.join(btc_led) or 'none'}; "
                      f"QQQ-led {', '.join(qqq_led) or 'none'}."),
            "implication": (f"For your equities: size {', '.join(r['ticker'] for r in top3)} as if each dollar were "
                            f"about {min(r['beta_btc'] for r in top3):.1f}-{max(r['beta_btc'] for r in top3):.1f} "
                            f"dollars of bitcoin; owning two of them is one crypto bet, not two ideas. QQQ-led names "
                            f"({', '.join(qqq_led[:4]) or 'none'}) carry tech risk more than crypto risk, so a crypto "
                            f"hedge would not hedge them."),
            "evidence_id": "cr_beta_rank_xs", "live": True,
            "today": f"Top 3 by BTC beta: {lead}"})
    pool = E("cr_wknd_open_sign_pool4")
    if pool:
        per = []
        for s in C.GAP_NAMES + ["NASDAQ:MSTR", C.QQQ]:
            g = E(f"cr_wknd_open_sign_{_short(s).lower()}")
            if g.get("mean") is not None:
                per.append(f"{_short(s)} {g['mean'] * 100:.0f}% of {g['n']} vs {g['base'] * 100:.0f}% ({g['label']})")
        findings.append({
            "id": "cr_f_wknd_sign", "title": "Big bitcoin weekends carry into Monday's open",
            "plain": ("The monitor is armed when bitcoin moves 5% or more between its Friday and Sunday UTC closes "
                      "(20:00 New York time each day), i.e. before the US reopens. The open gap = Monday's opening "
                      "price vs Friday's close. After armed weekends the gap was on bitcoin's side: "
                      + "; ".join(per) + " (the second figure is quiet weekends; QQQ is the control). "
                      f"Pooled over the four names: {pool['mean'] * 100:.0f}% vs {pool['base'] * 100:.0f}% "
                      f"({_ci_txt(pool)}; n {pool['n']} armed weekends). {L.split_half_note(pool.get('split_half'), pool.get('diff'))}"),
            "implication": (f"For your equities: on an armed Monday, expect {', '.join(gap_valid) or 'these names'} to "
                            f"open on bitcoin's side (validated"
                            + (f"; {', '.join(n for n in (_short(s) for s in C.GAP_NAMES) if n not in gap_valid)} "
                               "points the same way but is not validated" if len(gap_valid) < len(C.GAP_NAMES) else "")
                            + "); a pre-open order that bets on a reversal starts against the odds. QQQ and your "
                              "index entries are unaffected."),
            "evidence_id": "cr_wknd_open_sign_pool4", "live": bool(wk.get("live")),
            "today": "Monitor " + wk_line})
    sz = E("cr_wknd_gapsize_mara")
    if sz:
        parts = []
        for s in C.GAP_NAMES:
            g = E(f"cr_wknd_gapsize_{_short(s).lower()}")
            if g.get("mean") is not None:
                parts.append(f"{_short(s)} {g['mean'] * 100:.1f}% vs {g['base'] * 100:.1f}% ({g['label']})")
        coin = E("cr_wknd_gapsize_coin")
        ex_line = (f" Worked example: on a S${EX:,} COIN position the average armed-Monday gap is about "
                   f"S${coin['mean'] * EX:,.0f} vs S${coin['base'] * EX:,.0f} after a quiet weekend."
                   if coin.get("mean") is not None else "")
        findings.append({
            "id": "cr_f_wknd_size", "title": "Armed Mondays open with twice the gap",
            "plain": ("Average absolute open gap (the size of Monday's jump either way) after an armed weekend vs a "
                      "quiet one: " + "; ".join(parts) + f". MARA: {_ci_txt(sz)}, n {sz['n']}." + ex_line),
            "implication": ("For your equities: a stop just below Friday's close can be jumped at the open on an "
                            "armed Monday; if you hold these names, size so a 5-7% opening gap fits your risk budget."),
            "evidence_id": "cr_wknd_gapsize_mara", "live": bool(wk.get("live")),
            "today": "Monitor " + wk_line})
    b2 = E("cr_below200_qqq")
    if b2:
        findings.append({
            "id": "cr_f_no_timing", "title": "Crypto does not time QQQ or IWM",
            "plain": (f"We pre-registered {len(idx_null)} crypto -> index tests and none beat an ordinary day: bitcoin "
                      "below its 200-day average, a 25% crash in 30 days, dominance up 2 points while the crypto market "
                      "falls, stablecoin (USDT) supply up 5% in a month, and MVRV extremes (MVRV = bitcoin's market "
                      "value ÷ the price paid when its coins last moved). Example: with bitcoin below its 200-day, "
                      f"QQQ (Nasdaq-100 ETF) returned {_pc(b2.get('mean'), 1, True)} over the next 3 months vs "
                      f"{_pc(b2.get('base'), 1, True)} on all days ({_ci_txt(b2)} for the difference, "
                      f"n {b2.get('n_eff')} separate 3-month windows)."),
            "implication": ("For your equities: do not time US index entries off crypto moves; India and Asia indices "
                            "were not separately tested, so there is no measured case there either. The 'Tested, no "
                            "edge' list gives n and the range for each test."),
            "evidence_id": "cr_below200_qqq", "live": bool(_fin(vs200) and vs200 < 0),
            "today": f"BTC {_pc(vs200, 1, True)} vs its 200-day average"})
    dd = E("cr_dvol_low_coin_dd")
    if dd:
        findings.append({
            "id": "cr_f_dvol", "title": "Calm crypto options are not safety",
            "plain": (f"DVOL (Deribit's 30-day bitcoin implied volatility, the 'crypto VIX') is {dv['value']:.0f}, the "
                      f"{_ord(dv['pctl'])} since {dv['hist_from'][:4]}. After low-DVOL days (bottom 20% of its "
                      f"history) COIN's deepest close below its starting price over the next 21 sessions averaged "
                      f"{_pc(abs(dd.get('mean') or 0))} vs {_pc(abs(dd.get('base') or 0))} on all days "
                      f"({_ci_txt(dd)} for the difference): not a reliable difference ({dd.get('label')})."),
            "implication": ("For your equities: context only. Low crypto volatility does not mean COIN or the miners "
                            "will swing less; keep ATR-based stops (ATR = average true range, the typical daily move)."),
            "evidence_id": "cr_dvol_low_coin_dd", "live": bool(_fin(dv.get("pctl")) and dv["pctl"] <= 20),
            "today": f"DVOL {dv['value']:.1f} ({_ord(dv['pctl'])})"})
    findings = findings[:5]

    # ------------------------------------------------------------ recs (materiality + label gate)
    def actionable(k):
        return lab(k) == "VALIDATED" and bool(E(k).get("material"))

    recs = []
    if rank_ev:
        pre_txt = "" if actionable("cr_beta_rank_xs") else "Context (not validated): "
        recs.append({"rank": 0, "text": pre_txt + (
            f"Size crypto-linked names by their bitcoin beta rank: {', '.join(r['ticker'] for r in top3)} carry about "
            f"{min(r['beta_btc'] for r in top3):.1f}-{max(r['beta_btc'] for r in top3):.1f}× bitcoin's weekly move "
            f"(±{band:.2f}); treat two of them as one crypto position."),
            "finding_ids": ["cr_f_exposure"], "applies_to": [r["ticker"] for r in top3], "private": False})
    if pool:
        names = gap_valid or [_short(s) for s in C.GAP_NAMES]
        act = bool(gap_valid) and any(actionable(f"cr_wknd_open_sign_{n.lower()}") for n in gap_valid)
        recs.append({"rank": 0, "text": ("" if act else "Context (not validated): ") + (
            f"Monday gap protocol: when the monitor is armed (checked by 08:15 SGT Monday), expect "
            f"{', '.join(names)} to open on bitcoin's side with about twice the usual gap; plan stops and pre-open "
            f"orders for that, and leave index entries alone."),
            "finding_ids": ["cr_f_wknd_sign"] + (["cr_f_wknd_size"] if sz else []),
            "applies_to": names, "private": False})
    if b2:
        recs.append({"rank": 0, "text": (f"Do not use crypto to time QQQ or IWM entries: {len(idx_null)} "
                                         f"pre-registered tests found no edge (Nifty and Asia indices were not "
                                         f"separately tested, so there is no measured case for it there either)."),
                     "finding_ids": ["cr_f_no_timing"], "applies_to": ["US", "India", "Asia", "index"],
                     "private": False})
    if orows and rank_ev:
        top_o = orows[:5]
        recs.append({"rank": 0, "text": (
            "Your names with a material bitcoin link (beta ≥ 0.30 and correlation ≥ 0.30): "
            + ", ".join(f"{r['ticker']} {r['beta_btc']:.2f} ({r['regime']})" for r in top_o)
            + f". Beta implies about {_pc(top_o[0]['if_btc_m10'], 1, True)} for {top_o[0]['ticker']} in a 10% bitcoin down week (illustrative, not a forecast);"
              " count them together when you size crypto exposure."),
            "finding_ids": ["cr_f_exposure"], "applies_to": [r["ticker"] for r in top_o], "private": True})
    recs = recs[:4]
    for i, r in enumerate(recs, 1):
        r["rank"] = i

    # ------------------------------------------------------------ tables
    cols = [
        {"key": "rank", "label": "#", "fmt": "int", "tip": "Rank by bitcoin beta (highest first)"},
        {"key": "ticker", "label": "Name", "fmt": "text", "tip": "Click for the Company view"},
        {"key": "group", "label": "Type", "fmt": "text", "tip": "treasury / exchange / broker / miner / payments / stablecoin"},
        {"key": "regime", "label": "Regime", "fmt": "text",
         "tip": "BTC-led: 52-week weekly correlation with bitcoin at least 0.10 above its correlation with QQQ; QQQ-led: the reverse; mixed: within 0.10"},
        {"key": "beta_btc", "label": "β BTC", "fmt": "num2",
         "tip": f"Average weekly move per 1% bitcoin week, last 52 weeks vs IBIT (bitcoin at the US close). A level is loose: ±{band:.2f} month to month; the ranking is what holds"},
        {"key": "beta_qqq", "label": "β QQQ", "fmt": "num2", "tip": "Same, per 1% QQQ week"},
        {"key": "corr_btc", "label": "corr BTC", "fmt": "num2", "tip": "Weekly correlation with IBIT, 52 weeks"},
        {"key": "corr_qqq", "label": "corr QQQ", "fmt": "num2", "tip": "Weekly correlation with QQQ, 52 weeks"},
        {"key": "r21", "label": "1M", "fmt": "pct1", "tip": "Return over the last 21 US sessions"},
        {"key": "if_btc_m10", "label": "If BTC −10%", "fmt": "pct1",
         "tip": "β BTC × −10%: the typical move for a 10% bitcoin week. Illustrative, not a forecast or a target"},
        {"key": "gap_odds", "label": "Weekend gap odds", "fmt": "text",
         "tip": "Armed weekends (BTC ±5% Friday→Sunday UTC close): share of next opens on bitcoin's side, vs quiet weekends; label from the evidence"},
    ]
    tables = [{"id": "cr_exposure", "title": "Crypto-linked stocks ranked by bitcoin beta",
               "columns": cols, "rows": rows,
               "note": (f"Weekly returns, 52 weeks to {as_of.date()}; bitcoin leg = IBIT (priced at the US close, so "
                        "no time-zone offset). Crypto-era rows only (pre-pivot history excluded). BITF comes from a "
                        "scratch pull until the store carries it."),
               "private": False}]
    if orows:
        ocols = [c for c in cols if c["key"] not in ("rank", "group", "gap_odds")]
        ocols.insert(1, {"key": "source", "label": "Where", "fmt": "text", "tip": "Your watchlist / stock picks / option picks"})
        ocols.append({"key": "crypto_list", "label": "In crypto list", "fmt": "text", "tip": "Also in the public table above"})
        tables.append({"id": "cr_exposure_owner", "title": "Your names with a material bitcoin link",
                       "columns": ocols, "rows": orows,
                       "note": (f"Your watchlists and current picks ({len(owner)} US tickers) screened for β BTC ≥ "
                                f"{C.OWNER_MATERIAL_BETA:.2f} and correlation ≥ {C.OWNER_MATERIAL_CORR:.2f}: "
                                f"{n_owner_material} pass, the top {len(orows)} shown; same method as the table above."),
                       "private": True})

    # ------------------------------------------------------------ freshness
    fresh = []
    summ = XS.summary()
    for sym, cal in FRESH_INPUTS:
        try:
            lf = summ.loc[sym, "last_final"]
        except Exception:
            lf = None
        lag = int(reg.get(sym, {}).get("expected_lag_days", 2))
        fresh.append(L.freshness(lf, lag, today, input=sym, calendar=cal))
    bt_as = (ev_meta.get("measured_at") or "")[:10] or None
    fresh.append(L.freshness(bt_as, BASETABLE_MAX_AGE, today, input="base rates (weekly re-measure)", calendar="cal"))
    if live.get("fetched_at_utc"):
        fresh.append(L.freshness(live["fetched_at_utc"][:10], 1, today, input="web/data/crypto.json (live snapshot)",
                                 calendar="cal"))
    stale = [f["input"] for f in fresh if not f["ok"]]

    block = {
        "face": FACE, "as_of": str(as_of.date()), "built_at_utc": _utc_now(),
        "status": "ok" if not stale else "stale",
        "verdict": verdict, "findings": findings, "recs": recs, "tables": tables, "chips": chips,
        "tested_null": null_ids,
        "evidence": {k: _slim(v) for k, v in sorted(ev.items())},
        "freshness": fresh, "stale": stale,
        "weekend_gap": wk | {"armed_weekends_12m": armed_12m, "weekends_12m": n_wk_12m,
                             "validated_sign": gap_valid, "validated_size": size_valid},
        "evidence_scope": ev_meta,
        "excluded_inputs": list(C.EXCLUDED),
    }
    return block


def _failed_block(err: str, trace: str = "") -> dict:
    return {"face": FACE, "as_of": None, "built_at_utc": _utc_now(), "status": "failed", "error": err[:500],
            "trace": trace[-1500:],
            "verdict": {"label": None, "tone": "amber", "text": "Crypto insight engine failed; see error.",
                        "equity_line": "For your equities: no crypto exposure reading today (engine failed).",
                        "terms": []},
            "findings": [], "recs": [], "tables": [], "chips": [], "tested_null": [], "evidence": {},
            "freshness": [], "stale": ["engine"]}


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
        print(f"engine_crypto_insights: {block['status']} as_of {block['as_of']} tone={block['verdict']['tone']} "
              f"findings={len(block['findings'])} recs={len(block['recs'])} rows={len(block['tables'][0]['rows'])} "
              f"owner_rows={len(block['tables'][1]['rows']) if len(block['tables']) > 1 else 0} "
              f"ev={len(block['evidence'])} null={len(block['tested_null'])} stale={block['stale']} "
              f"{time.time() - t0:.1f}s" + (f" ERR {block.get('error')}" if block.get("error") else ""))
    except Exception as e:  # never raise out of main
        blk = _failed_block(f"{type(e).__name__}: {e}", traceback.format_exc())
        try:
            _atomic(OUT, blk)
        except Exception:
            pass
        print(f"engine_crypto_insights: FAILED {blk['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
