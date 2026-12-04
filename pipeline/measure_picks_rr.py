"""Does a Reward/Risk ratio on M-011 Daily Picks carry information — and which stop /
target rule should the tab show?  (lane picks-rr, 2026-10-26; pre-registered in
models/M-011/experiments.log EXP-RR-01 before the first run)

    python3 pipeline/measure_picks_rr.py measure
        -> state/picks_rr_measure.json        (every number, both populations, all rules)
        -> models/M-011/rr_calibration.json   (chosen rule per track + ATR-bucket table +
                                              rr_meta; engine_picks.py reads it)

POPULATIONS: the point-in-time replay of the screen (pipeline/picks_replay.py, the
builder factored out of measure_si_veto.py): every structural CANDIDATE, and the replayed
PICKS (2 quality_dip + 1 momentum a night, sector cap, 10-session cooldown). US panel,
nights 2021-09-15 .. last settled. Per track.

TRADE (pipeline/picks_rr.py): entry = close of the session after the signal night; the
next 10 sessions' bars; stop/target as % of entry from the signal night's ATR14%;
first touch wins, a session touching both = STOP, stop filled at min(stop, open),
neither -> exit at the 10th close; R = (exit - entry) / (entry - stop).

GRID: stops k x ATR (k = 1, 1.5, 2, 2.5, 3) and SWING10 (10-session low through the
signal night, risk floored at 0.5 x ATR) x targets +10%, 2R, 3R = 18 rules.

SPLIT: rule chosen on IN-SAMPLE nights 2021-09-15 .. 2024-06-28 only (per track, highest
mean R on replay picks; replaces the incumbent 1.5xATR / +10% only when the paired
per-pick difference, 10-session-block clusters, clears z >= max(2.0 pre-registered, 2.75 =
one-sided Bonferroni for 17 alternatives — added after the first run, see experiments.log)).
OUT-OF-SAMPLE 2024-07-01 .. end
is reported, never used to choose. The ATR% quintile edges and the in-sample calibration
table are fit in-sample and scored out of sample (Brier vs the track's constant rate);
the production table the engine shows is refit on all nights.

CIs: date-clustered (night) via inference.mean_ci; a 10-session-block clustering is
reported beside it because consecutive nights' 10-session windows overlap.
"""
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import inference
import picks_replay as pr
import picks_rr as prr

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "state" / "picks_rr_measure.json"
SI_MEASURE = ROOT / "state" / "si_veto_measure.json"
FIRST_NIGHT = pd.Timestamp("2021-09-15")
IS_END = pd.Timestamp("2024-06-28")
OOS_START = pd.Timestamp("2024-07-01")
H = prr.H
STOPS = [{"stop": "atr", "k": k} for k in (1.0, 1.5, 2.0, 2.5, 3.0)] + [{"stop": "swing10"}]
TARGETS = [{"target": "pct", "pct": 10.0}, {"target": "R", "m": 2.0}, {"target": "R", "m": 3.0}]
RULES = [{**s, **t} for s in STOPS for t in TARGETS]
INCUMBENT = {"stop": "atr", "k": 1.5, "target": "pct", "pct": 10.0}
Z_ADOPT = 2.0              # the pre-registered bar (EXP-RR-01)
N_ALT = len(RULES) - 1     # alternatives tested against the incumbent, per track
# One-sided Bonferroni bar for N_ALT comparisons at 5%: Phi^-1(1 - 0.05 / N_ALT). The
# pre-registration omitted it; added after the first run (deviation logged in
# experiments.log) — it is a property of the grid, not of any result.
Z_BONF = round(float(inference._norm_ppf(1 - 0.05 / N_ALT)), 2)
TRACKS = ("quality_dip", "momentum")


def rid(rule: dict) -> str:
    s = "swing10" if rule["stop"] == "swing10" else f"atr{rule['k']:g}"
    t = f"t{rule['pct']:g}pct" if rule["target"] == "pct" else f"t{rule['m']:g}R"
    return f"{s}_{t}"


def _r(x, nd=3):
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return round(f, nd) if np.isfinite(f) else None


# ------------------------------------------------------------------ outcomes

def trade_frame(F: dict, rows: list, pop: str) -> pd.DataFrame:
    """One row per (night, track, symbol) with entry, the 10-session window and the
    outcome of every rule in RULES."""
    sess = F["sessions"]
    T = len(sess)
    pos = {d: i for i, d in enumerate(sess)}
    col = {s: j for j, s in enumerate(F["c"].columns)}
    I = np.array([pos[r[0]] for r in rows])
    J = np.array([col[r[2]] for r in rows])
    c = F["c"].to_numpy()
    O, Hh, L = (F[k].to_numpy() for k in ("open", "high", "low"))
    atr = F["atr_pct"].to_numpy()[I, J]
    swing = F["swing_lo10"].to_numpy()[I, J]
    ent_i = I + 1
    entry = np.where(ent_i < T, c[np.clip(ent_i, 0, T - 1), J], np.nan)
    widx = I[:, None] + np.arange(2, 2 + H)[None, :]
    ok = widx < T
    wi = np.clip(widx, 0, T - 1)
    Jw = J[:, None]
    gather = lambda M: np.where(ok, M[wi, Jw], np.nan)
    Ow, Hw, Lw, Cw = gather(O), gather(Hh), gather(L), gather(c)
    df = pd.DataFrame({"night": [r[0] for r in rows], "track": [r[1] for r in rows],
                       "symbol": [r[2] for r in rows], "rank": [r[3] for r in rows],
                       "atr": atr, "entry": entry, "swing_lo": swing,
                       "block": I // 10, "pop": pop})
    cols = {"ret10": (Cw[:, -1] / entry - 1) * 100}
    with np.errstate(invalid="ignore", divide="ignore"):
        for rule in RULES:
            k = rid(rule)
            risk, tgt = prr.risk_target_pct(rule, atr, entry, swing)
            res = prr.first_touch(entry, risk, tgt, Ow, Hw, Lw, Cw)
            cols[f"{k}__code"] = np.where(res["resolved"], res["code"], np.nan)
            cols[f"{k}__r"] = res["r"]
            cols[f"{k}__ret"] = np.where(res["resolved"], (res["exit_px"] / entry - 1) * 100, np.nan)
            cols[f"{k}__rr"] = tgt / risk
            cols[f"{k}__risk"] = risk
            cols[f"{k}__day"] = np.where(res["code"] != prr.NEITHER, res["day"] + 1, H)
    df = pd.concat([df, pd.DataFrame(cols, index=df.index)], axis=1)
    df = df[np.isfinite(df["entry"]) & np.isfinite(df["atr"])].reset_index(drop=True)
    return df


def summarize(d: pd.DataFrame, k: str) -> dict:
    s = d[np.isfinite(d[f"{k}__r"])]
    if s.empty:
        return {"n": 0}
    code = s[f"{k}__code"]
    r = s[f"{k}__r"].to_numpy()
    ci_n = inference.mean_ci(r, s["night"].dt.strftime("%Y-%m-%d").to_numpy(), floor=30)
    ci_b = inference.mean_ci(r, s["block"].to_numpy(), floor=30)
    rr = s[f"{k}__rr"].to_numpy()
    return {
        "n": int(len(s)), "nights": int(s["night"].nunique()),
        "p_target": _r(100 * (code == prr.TARGET).mean(), 1),
        "p_stop": _r(100 * (code == prr.STOP).mean(), 1),
        "p_neither": _r(100 * (code == prr.NEITHER).mean(), 1),
        "mean_r": _r(r.mean()), "median_r": _r(np.median(r)),
        "ci95": [_r(ci_n["lo"]), _r(ci_n["hi"])],
        "ci95_block10": [_r(ci_b["lo"]), _r(ci_b["hi"])],
        "se_block10": _r(ci_b["se"], 4),
        "mean_ret_pct": _r(s[f"{k}__ret"].mean(), 2),
        "mean_risk_pct": _r(s[f"{k}__risk"].mean(), 2),
        "median_rr": _r(np.median(rr), 2),
        "breakeven_p_target": _r(100 * prr.breakeven_p(rr).mean(), 1),
        "median_days": _r(s[f"{k}__day"].median(), 1),
    }


def spearman(a, b) -> float:
    a = pd.Series(np.asarray(a, dtype=float))
    b = pd.Series(np.asarray(b, dtype=float))
    m = a.notna() & b.notna()
    if m.sum() < 10:
        return float("nan")
    ra, rb = a[m].rank().to_numpy(), b[m].rank().to_numpy()
    if ra.std() == 0 or rb.std() == 0:
        return float("nan")
    return float(np.corrcoef(ra, rb)[0, 1])


def informativeness(d: pd.DataFrame, k: str) -> dict:
    """Is naive R/R (target% / risk%) predictive?  Only defined where it varies (+10%)."""
    s = d[np.isfinite(d[f"{k}__r"])].copy()
    if s.empty:
        return {"n": 0}
    s["rr"] = s[f"{k}__rr"]
    s["hitT"] = (s[f"{k}__code"] == prr.TARGET).astype(float)
    out = {"n": int(len(s)),
           "ic_rr_vs_R": _r(spearman(s["rr"], s[f"{k}__r"])),
           "ic_rr_vs_ret_pct": _r(spearman(s["rr"], s[f"{k}__ret"])),
           "ic_rr_vs_ret10_pct": _r(spearman(s["rr"], s["ret10"])),
           "ic_rr_vs_target_first": _r(spearman(s["rr"], s["hitT"]))}
    # per-night cross-sectional IC (nights with >= 8 names), clustered in 10-session blocks
    ics = []
    for t, g in s.groupby("night"):
        if len(g) >= 8:
            ics.append((t, g["block"].iloc[0], spearman(g["rr"], g[f"{k}__r"])))
    if len(ics) >= 30:
        v = np.array([x[2] for x in ics])
        ok = np.isfinite(v)
        ci = inference.mean_ci(v[ok], np.array([x[1] for x in ics])[ok], floor=30)
        out["xs_ic_rr_vs_R"] = {"mean": _r(ci["v"]), "ci95_block10": [_r(ci["lo"]), _r(ci["hi"])],
                                "nights": int(ok.sum())}
    q = pd.qcut(s["rr"].rank(method="first"), 5, labels=False)
    tab = []
    for b, g in s.groupby(q):
        rr_ = g["rr"].to_numpy()
        tab.append({"q": int(b) + 1, "n": int(len(g)),
                    "rr_range": [_r(rr_.min(), 2), _r(rr_.max(), 2)],
                    "atr_range": [_r(g["atr"].min(), 2), _r(g["atr"].max(), 2)],
                    "p_target": _r(100 * g["hitT"].mean(), 1),
                    "breakeven_p_target": _r(100 * prr.breakeven_p(rr_).mean(), 1),
                    "p_stop": _r(100 * (g[f"{k}__code"] == prr.STOP).mean(), 1),
                    "mean_r": _r(g[f"{k}__r"].mean()),
                    "mean_ret_pct": _r(g[f"{k}__ret"].mean(), 2)})
    out["by_rr_quintile"] = tab
    # the expectancy test: mean R of the top R/R quintile minus the bottom one, with
    # 10-session-block clustered s.e. (cross-quintile covariance ignored: conservative)
    q1, q5 = s[q == 0], s[q == 4]
    c1 = inference.mean_ci(q1[f"{k}__r"].to_numpy(), q1["block"].to_numpy(), floor=30)
    c5 = inference.mean_ci(q5[f"{k}__r"].to_numpy(), q5["block"].to_numpy(), floor=30)
    if c1["se"] and c5["se"]:
        se = float(np.hypot(c1["se"], c5["se"]))
        out["q5_minus_q1_mean_r"] = {"diff": _r(c5["v"] - c1["v"]), "se": _r(se, 4),
                                     "z": _r((c5["v"] - c1["v"]) / se, 2)}
    return out


def paired_vs(d: pd.DataFrame, k: str, k0: str) -> dict:
    s = d[np.isfinite(d[f"{k}__r"]) & np.isfinite(d[f"{k0}__r"])]
    if len(s) < 30:
        return {"n": int(len(s))}
    diff = (s[f"{k}__r"] - s[f"{k0}__r"]).to_numpy()
    ci = inference.mean_ci(diff, s["block"].to_numpy(), floor=30)
    z = ci["v"] / ci["se"] if ci["se"] else float("nan")
    return {"n": int(len(s)), "diff_mean_r": _r(ci["v"]), "se_block10": _r(ci["se"], 4),
            "z": _r(z, 2), "ci95_block10": [_r(ci["lo"]), _r(ci["hi"])]}


# ------------------------------------------------------------------ calibration

def atr_edges(d: pd.DataFrame) -> list:
    return [float(x) for x in np.quantile(d["atr"].to_numpy(), [0.2, 0.4, 0.6, 0.8])]


def bucket_table(d: pd.DataFrame, k: str, edges: list) -> list:
    s = d[np.isfinite(d[f"{k}__r"])]
    b = np.searchsorted(np.asarray(edges), s["atr"].to_numpy(), side="right")
    out = []
    lo = [None] + [round(e, 2) for e in edges]
    hi = [round(e, 2) for e in edges] + [None]
    for i in range(len(edges) + 1):
        g = s[b == i]
        row = {"bucket": i + 1, "atr_lo": lo[i], "atr_hi": hi[i], "n": int(len(g))}
        if len(g):
            code = g[f"{k}__code"]
            r = g[f"{k}__r"].to_numpy()
            ci = inference.mean_ci(r, g["block"].to_numpy(), floor=30)
            rr = g[f"{k}__rr"].to_numpy()
            row.update({"p_target_first": _r(100 * (code == prr.TARGET).mean(), 1),
                        "p_stop_first": _r(100 * (code == prr.STOP).mean(), 1),
                        "p_neither": _r(100 * (code == prr.NEITHER).mean(), 1),
                        "exp_r": _r(r.mean()), "exp_r_ci95": [_r(ci["lo"]), _r(ci["hi"])],
                        "median_r": _r(np.median(r)),
                        "median_rr": _r(np.median(rr), 2),
                        "breakeven_p_target": _r(100 * prr.breakeven_p(rr).mean(), 1),
                        "mean_ret_pct": _r(g[f"{k}__ret"].mean(), 2)})
        out.append(row)
    return out


def brier_oos(train: pd.DataFrame, test: pd.DataFrame, k: str, edges: list) -> dict:
    """In-sample bucket rates scored on out-of-sample outcomes, vs the constant rate."""
    tr = train[np.isfinite(train[f"{k}__r"])]
    te = test[np.isfinite(test[f"{k}__r"])]
    if tr.empty or te.empty:
        return {"n": 0}
    bt = np.searchsorted(np.asarray(edges), tr["atr"].to_numpy(), side="right")
    be = np.searchsorted(np.asarray(edges), te["atr"].to_numpy(), side="right")
    yt = (tr[f"{k}__code"] == prr.TARGET).to_numpy(float)
    ye = (te[f"{k}__code"] == prr.TARGET).to_numpy(float)
    rate = {i: yt[bt == i].mean() if (bt == i).any() else yt.mean() for i in range(5)}
    p = np.array([rate[i] for i in be])
    p0 = np.full_like(ye, yt.mean())
    b1, b0 = float(np.mean((p - ye) ** 2)), float(np.mean((p0 - ye) ** 2))
    er_t = {i: tr[f"{k}__r"].to_numpy()[bt == i].mean() for i in range(5) if (bt == i).any()}
    gaps = []
    for i in range(5):
        m = be == i
        if m.any():
            gaps.append({"bucket": i + 1, "n_oos": int(m.sum()),
                         "p_target_is": _r(100 * rate[i], 1), "p_target_oos": _r(100 * ye[m].mean(), 1),
                         "exp_r_is": _r(er_t.get(i)), "exp_r_oos": _r(te[f"{k}__r"].to_numpy()[m].mean())})
    return {"n": int(len(te)), "brier_bucket": _r(b1, 4), "brier_constant": _r(b0, 4),
            "skill_vs_constant_pct": _r(100 * (1 - b1 / b0), 2) if b0 > 0 else None,
            "ic_atr_vs_target_first_oos": _r(spearman(te["atr"], ye)),
            "ic_atr_vs_R_oos": _r(spearman(te["atr"], te[f"{k}__r"])),
            "by_bucket": gaps}


# ------------------------------------------------------------------ live check

def live_check(F: dict, k_by_track: dict, rule_by_track: dict, calib: dict) -> dict:
    """The live log's US picks (cooldown-folded), re-traded on the panel with the chosen
    rule, beside the replay picks' out-of-sample numbers."""
    import engine_picks as ep
    import market_calendar as mcal
    shown, _ = ep.dedupe([e for e in ep.load_log().get("entries", [])
                          if e.get("market", "US") == "US"])
    rows = []
    sess = set(F["sessions"])
    for e in shown:
        t = e.get("data_as_of")
        t = (pd.Timestamp(t) if t else
             mcal.last_us_session(pd.Timestamp(e["pick_date"]) - pd.Timedelta(days=1)))
        if t not in sess or e["symbol"] not in F["c"].columns:
            continue
        rows.append((t, e.get("track") or "quality_dip", e["symbol"], float(e.get("rs_rank") or 0)))
    if not rows:
        return {"n": 0}
    d = trade_frame(F, rows, "live")
    out = {"n_logged_us": len(shown), "n_on_panel": int(len(d))}
    for tr in TRACKS:
        g = d[d["track"] == tr]
        k = k_by_track[tr]
        s = g[np.isfinite(g[f"{k}__r"])]
        # observed vs what the production table predicts for these same names
        edges = calib[tr]["edges_all"]
        tab = {b["bucket"]: b for b in calib[tr]["picks_all"]}
        bk = np.searchsorted(np.asarray(edges), s["atr"].to_numpy(), side="right") + 1
        pred_t = [tab[b].get("p_target_first") for b in bk]
        pred_r = [tab[b].get("exp_r") for b in bk]
        out[tr] = {"rule": prr.rule_label(rule_by_track[tr]), **summarize(g, k),
                   "open": int((~np.isfinite(g[f"{k}__r"])).sum()),
                   "p_target_pred_mean": _r(np.mean(pred_t), 1) if pred_t else None,
                   "exp_r_pred_mean": _r(np.mean(pred_r)) if pred_r else None}
    return out


# ------------------------------------------------------------------ parity

def parity(picks: pd.DataFrame, F: dict, raw: list) -> dict:
    """picks_replay must reproduce measure_si_veto's base arm (counts, W2 alpha, touch)."""
    try:
        ref = json.loads(SI_MEASURE.read_text())
    except Exception:                       # noqa: BLE001
        return {"checked": False, "why": "no state/si_veto_measure.json"}
    win = ref.get("window") or []
    p = picks[picks["night"] <= pd.Timestamp(win[1])] if len(win) == 2 else picks
    import common
    spy = common.load_benchmarks()["SPY"]["close"]
    spy.index = pd.to_datetime(spy.index).normalize()
    spy = spy.reindex(F["sessions"]).ffill(limit=2)
    pos = {d: i for i, d in enumerate(F["sessions"])}
    sv = spy.to_numpy()
    T = len(sv)
    I = np.array([pos[t] for t in p["night"]])
    spy_ret = np.where(I + 1 + H < T, (sv[np.clip(I + 1 + H, 0, T - 1)] / sv[np.clip(I + 1, 0, T - 1)] - 1) * 100,
                       np.nan)
    hiw = []
    alpha = p["ret10"].to_numpy() - spy_ret
    out = {"checked": True, "si_window": win}
    Hh = F["high"].to_numpy()
    col = {s: j for j, s in enumerate(F["c"].columns)}
    for k, (t, s, e) in enumerate(zip(I, p["symbol"], p["entry"])):
        j = col[s]
        w = Hh[t + 2:t + 2 + H, j] if t + 1 + H < T else np.array([])
        hiw.append(bool(np.nanmax(w) / e - 1 >= 0.10) if len(w) == H and np.isfinite(w).sum() == H else None)
    p = p.assign(alpha=alpha, touch=hiw)
    for tr in TRACKS:
        g = p[p["track"] == tr]
        # n counts the raw replay (the SI replay's `n` includes the last night, whose
        # entry bar has not printed; this frame drops those rows)
        n_raw = sum(1 for x in raw if x[1] == tr and (len(win) != 2 or x[0] <= pd.Timestamp(win[1])))
        mine = {"n": n_raw, "n_with_entry": int(len(g)), "w2_alpha": _r(g["alpha"].mean(), 2),
                "touch10": _r(100 * pd.Series([x for x in g["touch"] if x is not None]).mean(), 2)}
        theirs = {kk: (ref.get("picks", {}).get("base", {}).get(tr, {}) or {}).get(kk)
                  for kk in ("n", "w2_alpha", "touch10")}
        out[tr] = {"picks_replay": mine, "si_veto_base": theirs,
                   "n_match": mine["n"] == theirs.get("n")}
    return out


# ------------------------------------------------------------------ main

def measure():
    t0 = time.time()
    F = pr.build()
    sess = F["sessions"]
    nights = sess[(sess >= FIRST_NIGHT) & (sess >= sess[260])]
    print(f"panel {len(F['keep'])} names x {len(sess)} sessions; nights {nights[0].date()}.."
          f"{nights[-1].date()} ({len(nights)}) {time.time() - t0:.0f}s", flush=True)
    cands, picks = pr.replay(F, nights)
    print(f"replay: {len(cands)} candidate-nights, {len(picks)} picks {time.time() - t0:.0f}s", flush=True)
    C = trade_frame(F, cands, "candidates")
    P = trade_frame(F, picks, "picks")
    print(f"outcomes done {time.time() - t0:.0f}s", flush=True)
    split = lambda d, w: (d[d["night"] <= IS_END] if w == "is" else
                          d[d["night"] >= OOS_START] if w == "oos" else d)

    res = {"generated": pd.Timestamp.now().strftime("%Y-%m-%d %H:%M"),
           "preregistered": "models/M-011/experiments.log EXP-RR-01",
           "window": [str(nights[0].date()), str(nights[-1].date())],
           "in_sample": [str(nights[0].date()), str(IS_END.date())],
           "out_of_sample": [str(OOS_START.date()), str(nights[-1].date())],
           "n_nights": int(len(nights)), "panel_names": len(F["keep"]),
           "method": __doc__.split("POPULATIONS:")[1].strip(),
           "rules": {rid(r): prr.rule_label(r) for r in RULES},
           "incumbent": rid(INCUMBENT)}

    # 1. every rule x population x track x split
    grid = {}
    for pop, D in (("candidates", C), ("picks", P)):
        grid[pop] = {}
        for tr in TRACKS:
            Dt = D[D["track"] == tr]
            grid[pop][tr] = {w: {rid(r): summarize(split(Dt, w), rid(r)) for r in RULES}
                             for w in ("is", "oos", "all")}
    res["grid"] = grid

    # 4. selection, in sample only, on picks
    sel, rule_by_track, k_by_track = {}, {}, {}
    k0 = rid(INCUMBENT)
    for tr in TRACKS:
        Pis = split(P[P["track"] == tr], "is")
        Poos = split(P[P["track"] == tr], "oos")
        means = {rid(r): grid["picks"][tr]["is"][rid(r)].get("mean_r") for r in RULES}
        best = max((k for k in means if means[k] is not None), key=lambda k: means[k])
        pv = paired_vs(Pis, best, k0)
        adopt_prereg = best != k0 and (pv.get("z") or 0) >= Z_ADOPT
        adopt = best != k0 and (pv.get("z") or 0) >= max(Z_ADOPT, Z_BONF)
        chosen = best if adopt else k0
        rule = next(r for r in RULES if rid(r) == chosen)
        rule_by_track[tr], k_by_track[tr] = rule, chosen
        sel[tr] = {"best_in_sample": best, "best_is_mean_r": means[best],
                   "incumbent_is_mean_r": means[k0],
                   "paired_best_vs_incumbent_is": pv,
                   "paired_best_vs_incumbent_oos": paired_vs(Poos, best, k0),
                   "adopted": chosen, "adopted_label": prr.rule_label(rule),
                   "adopted_under_prereg_bar": best if adopt_prereg else k0,
                   "z_bars": {"prereg": Z_ADOPT, "bonferroni": Z_BONF, "n_alternatives": N_ALT},
                   "why": (f"in-sample best {best} beat the incumbent by z={pv.get('z')} "
                           f"(>= {max(Z_ADOPT, Z_BONF)})" if adopt else
                           (f"in-sample best {best} vs incumbent z={pv.get('z')} < "
                            f"{max(Z_ADOPT, Z_BONF)} (the bar for {N_ALT} alternatives): incumbent kept"
                            + (f"; it clears the pre-registered {Z_ADOPT} but not the multiple-testing "
                               f"bar, and out of sample it is {paired_vs(Poos, best, k0).get('diff_mean_r')}R "
                               f"vs the incumbent" if adopt_prereg else ""))
                           if best != k0 else "incumbent was the in-sample best"),
                   "is": grid["picks"][tr]["is"][chosen], "oos": grid["picks"][tr]["oos"][chosen],
                   "oos_rank_of_chosen": sorted(
                       (k for k in grid["picks"][tr]["oos"] if grid["picks"][tr]["oos"][k].get("mean_r") is not None),
                       key=lambda k: -grid["picks"][tr]["oos"][k]["mean_r"]).index(chosen) + 1,
                   "is_ranking": sorted(means, key=lambda k: -(means[k] if means[k] is not None else -9))}
    res["selection"] = sel

    # 2. informativeness of naive R/R (targets fixed at +10% so rr varies)
    inf = {}
    for pop, D in (("candidates", C), ("picks", P)):
        inf[pop] = {}
        for tr in TRACKS:
            Dt = D[D["track"] == tr]
            inf[pop][tr] = {}
            for w in ("is", "oos"):
                inf[pop][tr][w] = {rid(r): informativeness(split(Dt, w), rid(r))
                                   for r in RULES if r["target"] == "pct"}
    res["rr_informativeness"] = inf

    # 3. calibration by ATR quintile x track, chosen rule
    cal_out = {}
    for tr in TRACKS:
        k = k_by_track[tr]
        Pt = P[P["track"] == tr]
        Ct = C[C["track"] == tr]
        edges_is = atr_edges(split(Pt, "is"))
        edges_all = atr_edges(Pt)
        cal_out[tr] = {"rule": k, "edges_is": [round(e, 3) for e in edges_is],
                       "picks_is": bucket_table(split(Pt, "is"), k, edges_is),
                       "picks_oos_by_is_edges": bucket_table(split(Pt, "oos"), k, edges_is),
                       "oos_check": brier_oos(split(Pt, "is"), split(Pt, "oos"), k, edges_is),
                       "candidates_is": bucket_table(split(Ct, "is"), k, edges_is),
                       "candidates_oos": bucket_table(split(Ct, "oos"), k, edges_is),
                       "edges_all": [round(e, 3) for e in edges_all],
                       "picks_all": bucket_table(Pt, k, edges_all),
                       "by_year": {str(y): summarize(g, k) for y, g in Pt.groupby(Pt["night"].dt.year)}}
    res["calibration"] = cal_out

    # consistency: live log, and parity with the SI replay
    try:
        res["live_log"] = live_check(F, k_by_track, rule_by_track, cal_out)
    except Exception as exc:                 # noqa: BLE001
        res["live_log"] = {"error": repr(exc)}
    try:
        res["parity"] = parity(P, F, picks)
    except Exception as exc:                 # noqa: BLE001
        res["parity"] = {"checked": False, "error": repr(exc)}

    res["verdict"] = verdict(res, k_by_track)
    OUT.write_text(json.dumps(res, indent=1, default=str))
    write_calibration(res, rule_by_track, k_by_track)
    print(json.dumps({"selection": {t: {k: v for k, v in s.items() if k in
                                         ("best_in_sample", "adopted", "why", "is", "oos")}
                                     for t, s in sel.items()},
                      "verdict": res["verdict"], "parity": res["parity"],
                      "live_log": res["live_log"]}, indent=1, default=str))
    print(f"wrote {OUT} and {prr.CAL_PATH} ({time.time() - t0:.0f}s)")
    return res


def verdict(res: dict, k_by_track: dict) -> dict:
    """Computed from the numbers, not written after reading them.
    R/R (target fixed at +10%, so R/R = 10 / risk%) is INFORMATIVE about expectancy only if
    the top R/R quintile's mean R beats the bottom one's at z >= 2 on the candidates both
    in and out of sample, and the picks' out-of-sample spread has the same sign."""
    k0 = rid(INCUMBENT)
    inf, sel, cal = res["rr_informativeness"], res["selection"], res["calibration"]
    v = {"tracks": {}}
    for tr in TRACKS:
        g = lambda pop, w: inf[pop][tr][w][k0]
        zc_is = (g("candidates", "is").get("q5_minus_q1_mean_r") or {}).get("z")
        zc_oos = (g("candidates", "oos").get("q5_minus_q1_mean_r") or {}).get("z")
        dp_oos = (g("picks", "oos").get("q5_minus_q1_mean_r") or {}).get("diff")
        informative = bool((zc_is or 0) >= 2 and (zc_oos or 0) >= 2 and (dp_oos or 0) > 0)
        ch = sel[tr]
        ci_is, ci_oos = ch["is"].get("ci95_block10") or [None, None], ch["oos"].get("ci95_block10") or [None, None]
        zero_in = lambda c: c[0] is not None and c[0] <= 0 <= c[1]
        v["tracks"][tr] = {
            "rr_informative": informative,
            "ic_rr_vs_target_first": {"picks_oos": g("picks", "oos").get("ic_rr_vs_target_first"),
                                      "candidates_oos": g("candidates", "oos").get("ic_rr_vs_target_first")},
            "ic_rr_vs_R": {"picks_oos": g("picks", "oos").get("ic_rr_vs_R"),
                           "candidates_oos": g("candidates", "oos").get("ic_rr_vs_R")},
            "q5_minus_q1_mean_r": {"candidates_is": g("candidates", "is").get("q5_minus_q1_mean_r"),
                                   "candidates_oos": g("candidates", "oos").get("q5_minus_q1_mean_r"),
                                   "picks_oos": g("picks", "oos").get("q5_minus_q1_mean_r")},
            "chosen_rule_mean_r_is": ch["is"].get("mean_r"), "chosen_rule_mean_r_oos": ch["oos"].get("mean_r"),
            "chosen_rule_zero_in_ci": bool(zero_in(ci_is) and zero_in(ci_oos)),
            "p_target_first_oos_brier_skill_pct": cal[tr]["oos_check"].get("skill_vs_constant_pct"),
        }
    T = v["tracks"]
    any_inf = any(t["rr_informative"] for t in T.values())
    no_edge = all(t["chosen_rule_zero_in_ci"] for t in T.values())
    all_rules_zero = all(
        (x.get("ci95_block10") or [1, 1])[0] <= 0 <= (x.get("ci95_block10") or [-1, -1])[1]
        for pop in ("picks",) for tr in TRACKS for w in ("is", "oos")
        for x in res["grid"][pop][tr][w].values() if x.get("n"))
    qd, mo = T["quality_dip"], T["momentum"]
    v["rr_informative"] = any_inf
    v["no_rule_has_edge"] = bool(all_rules_zero)
    v["text"] = (
        ("R/R is NOT informative" if not any_inf else "R/R carries some information")
        + f": with a +10% target, R/R = 10 / (1.5 x ATR%) is inverse volatility. A higher R/R hits "
        f"its target first less often (rank IC of R/R vs target-first, out of sample: quality_dip "
        f"{qd['ic_rr_vs_target_first']['picks_oos']}, momentum {mo['ic_rr_vs_target_first']['picks_oos']} on picks) "
        f"by about as much as it pays more, so expected R is flat across R/R quintiles (top minus bottom "
        f"quintile, candidates out of sample: quality_dip z={(qd['q5_minus_q1_mean_r']['candidates_oos'] or {}).get('z')}, "
        f"momentum z={(mo['q5_minus_q1_mean_r']['candidates_oos'] or {}).get('z')}; in sample "
        f"{(qd['q5_minus_q1_mean_r']['candidates_is'] or {}).get('z')} / {(mo['q5_minus_q1_mean_r']['candidates_is'] or {}).get('z')}). "
        + ("Every one of the 18 stop/target rules has mean R within noise of zero in both periods" if all_rules_zero
           else "The chosen rule's mean R is within noise of zero" if no_edge else
           "Some rule shows a mean R away from zero")
        + " — the screen finds +10% movers, not a positive-expectancy bet.")
    # what should lead: the measured odds, when they are calibrated out of sample
    skill = {tr: T[tr]["p_target_first_oos_brier_skill_pct"] for tr in TRACKS}
    v["lead"] = "p_target_first" if not any_inf else "exp_r"
    v["lead_why"] = (
        "Show what is risked (risk_pct / stop_px) beside the measured odds of the target before the stop "
        f"(p_target_first; out-of-sample Brier skill vs a flat rate: quality_dip {skill['quality_dip']}%, "
        f"momentum {skill['momentum']}%). R/R alone reads as an edge it does not have; exp_r is the honest "
        "check but sits at about 0R in every bucket, so it belongs beside the odds, not instead of them."
        if not any_inf else "R/R tracked expectancy; lead with the measured expected R.")
    return v


def write_calibration(res: dict, rule_by_track: dict, k_by_track: dict) -> None:
    """models/M-011/rr_calibration.json — what engine_picks reads."""
    tracks = {}
    for tr in TRACKS:
        c = res["calibration"][tr]
        tracks[tr] = {"rule": rule_by_track[tr], "rule_id": k_by_track[tr],
                      "stop_rule": prr.stop_label(rule_by_track[tr]),
                      "rule_label": prr.rule_label(rule_by_track[tr]),
                      "edges": c["edges_all"], "buckets": c["picks_all"],
                      "edges_is": c["edges_is"], "buckets_is": c["picks_is"],
                      "oos_check": c["oos_check"]}
    cal = {"_doc": "M-011 Reward/Risk calibration — written by pipeline/measure_picks_rr.py, read by "
                   "engine_picks.py (picks_rr.bucket_for). Buckets = ATR% quintiles of the replayed picks "
                   "per track (production table = all nights; *_is = in-sample fit). Rates in %.",
           "generated": res["generated"], "markets": ["US"],
           "window": res["window"], "in_sample": res["in_sample"], "out_of_sample": res["out_of_sample"],
           "horizon_sessions": H, "tracks": tracks}
    cal["meta"] = rr_meta(res, k_by_track)
    prr.CAL_PATH.write_text(json.dumps(cal, indent=1, default=str))


def rr_meta(res: dict, k_by_track: dict) -> dict:
    sel, inf, calib = res["selection"], res["rr_informativeness"], res["calibration"]
    k0 = rid(INCUMBENT)
    meta = {
        "rule": {tr: sel[tr]["adopted_label"] for tr in TRACKS},
        "why": {tr: sel[tr]["why"] for tr in TRACKS},
        "windows": {"in_sample": res["in_sample"], "out_of_sample": res["out_of_sample"]},
        "n": {tr: {"picks_is": sel[tr]["is"].get("n"), "picks_oos": sel[tr]["oos"].get("n"),
                   "candidates_all": res["grid"]["candidates"][tr]["all"][k_by_track[tr]].get("n")}
              for tr in TRACKS},
        "expectancy_r": {tr: {"in_sample": sel[tr]["is"].get("mean_r"),
                              "in_sample_ci95": sel[tr]["is"].get("ci95_block10"),
                              "out_of_sample": sel[tr]["oos"].get("mean_r"),
                              "out_of_sample_ci95": sel[tr]["oos"].get("ci95_block10"),
                              "p_target_oos": sel[tr]["oos"].get("p_target"),
                              "p_stop_oos": sel[tr]["oos"].get("p_stop")} for tr in TRACKS},
        "rank_ic_rr_vs_R": {tr: {"picks_oos": inf["picks"][tr]["oos"][k0].get("ic_rr_vs_R"),
                                 "candidates_oos": inf["candidates"][tr]["oos"][k0].get("ic_rr_vs_R"),
                                 "candidates_oos_xs": (inf["candidates"][tr]["oos"][k0].get("xs_ic_rr_vs_R") or {}).get("mean")}
                            for tr in TRACKS},
        "calibration": {tr: {"edges": calib[tr]["edges_all"],
                             "buckets": [{kk: b.get(kk) for kk in ("bucket", "atr_lo", "atr_hi", "n",
                                                                   "p_target_first", "p_stop_first",
                                                                   "exp_r", "median_rr")}
                                         for b in calib[tr]["picks_all"]],
                             "oos_brier_skill_pct": calib[tr]["oos_check"].get("skill_vs_constant_pct")}
                        for tr in TRACKS},
        "verdict": res["verdict"]["text"],
        "lead": res["verdict"]["lead"],
        "lead_why": res["verdict"]["lead_why"],
        "rr_informative": res["verdict"]["rr_informative"],
        "no_rule_has_edge": res["verdict"]["no_rule_has_edge"],
        "selection": {tr: {"best_in_sample": sel[tr]["best_in_sample"],
                           "paired_vs_incumbent_is": sel[tr]["paired_best_vs_incumbent_is"],
                           "paired_vs_incumbent_oos": sel[tr]["paired_best_vs_incumbent_oos"],
                           "adopted_under_prereg_bar": sel[tr]["adopted_under_prereg_bar"],
                           "z_bars": sel[tr]["z_bars"]} for tr in TRACKS},
        "target_pct": 10.0,
        "trade": ("entry = close of the session after the signal night; stop/target as % of entry from the "
                  "signal night's ATR14%; first touch over the next 10 sessions, a session touching both = "
                  "stop, stop filled at min(stop, open); neither -> 10th close; R = (exit - entry) / (entry - stop)"),
        "population": ("PIT replay of the screen's structural gates (earnings gate, H&L veto and score gate not "
                       "rebuilt), replayed picks 2 quality_dip + 1 momentum a night, US only"),
        "source": "state/picks_rr_measure.json (pipeline/measure_picks_rr.py)",
    }
    return meta


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] != "measure":
        print(__doc__)
        sys.exit(2)
    measure()
