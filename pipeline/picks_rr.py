"""Reward/Risk for M-011 Daily Picks — the shared trade arithmetic (lane picks-rr, 2026-10-26).

One implementation, two callers: pipeline/measure_picks_rr.py (the replay that measures
it) and pipeline/engine_picks.py (the fields on every picks.json row). Display only — it
never changes which names are picked.

THE TRADE: entry = the scored entry close (close of the session after the signal night).
Stop and target are % distances off the entry, fixed at pick time from the signal night's
ATR14%. Over the next H = 10 sessions (the screen's horizon) the FIRST level touched wins:
  * a session whose low <= stop AND high >= target counts as STOP (daily bars cannot say
    which came first; conservative);
  * a stop is filled at min(stop, that session's open) — a gap through the stop costs the
    gap; a target is filled at the target (no credit for a gap above it);
  * neither inside 10 sessions -> exit at the 10th session's close.
R = (exit - entry) / (entry - stop): +rr on a target, about -1 on a stop (worse after a gap).

CALIBRATION: models/M-011/rr_calibration.json (written by measure_picks_rr.py) holds the
chosen rule per track and, per track x ATR% quintile, the measured P(target first),
P(stop first) and mean R. bucket_for() reads it.
"""
import json
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
CAL_PATH = ROOT / "models" / "M-011" / "rr_calibration.json"
H = 10
SWING_FLOOR_ATR = 0.5          # SWING10 risk is never tighter than 0.5 x ATR

TARGET, STOP, NEITHER = 1, -1, 0
CODE_NAME = {TARGET: "target", STOP: "stop", NEITHER: "neither"}


# ------------------------------------------------------------------ rules

def rule_label(rule: dict) -> str:
    s = rule["stop"]
    stop = "swing low (10s)" if s == "swing10" else f"{rule['k']:g}×ATR"
    tgt = f"+{rule['pct']:g}%" if rule["target"] == "pct" else f"{rule['m']:g}R"
    return f"{stop} · {tgt}"


def stop_label(rule: dict) -> str:
    return "swing low (10s)" if rule["stop"] == "swing10" else f"{rule['k']:g}×ATR"


def risk_target_pct(rule: dict, atr_pct, entry=None, swing_lo=None):
    """-> (risk_pct, target_pct) as % of the entry, or (None, None) when not computable.
    risk = k x ATR% (or the distance to the 10-session swing low, floored at 0.5 x ATR)."""
    atr = np.asarray(atr_pct, dtype=float)
    if rule["stop"] == "swing10":
        e = np.asarray(entry, dtype=float)
        sl = np.asarray(swing_lo, dtype=float)
        risk = np.maximum((e - sl) / e * 100.0, SWING_FLOOR_ATR * atr)
    else:
        risk = rule["k"] * atr
    tgt = (np.full_like(risk, float(rule["pct"])) if rule["target"] == "pct"
           else rule["m"] * risk)
    if np.ndim(risk) == 0:
        r, t = float(risk), float(tgt)
        if not (np.isfinite(r) and r > 0 and np.isfinite(t)):
            return None, None
        return r, t
    return risk, tgt


# ------------------------------------------------------------------ first touch

def first_touch(entry, risk_pct, target_pct, opens, highs, lows, closes):
    """Vectorised first-touch over N trades.

    entry, risk_pct, target_pct: (N,);  opens/highs/lows/closes: (N, H) — the H sessions
    AFTER the entry bar, NaN where no bar printed (yet).
    -> dict(code (N,) TARGET/STOP/NEITHER, day (N,) 0-based session of the touch or -1,
            exit_px (N,), r (N,), n_bars (N,) printed sessions, resolved (N,) bool).
    `resolved` = a level was touched, or all H sessions printed (NEITHER exits at the
    last close). An unresolved trade is OPEN: code NEITHER, r NaN."""
    entry = np.asarray(entry, dtype=float)
    risk = np.asarray(risk_pct, dtype=float) / 100.0
    tgt = np.asarray(target_pct, dtype=float) / 100.0
    O, Hh, L, C = (np.asarray(x, dtype=float).reshape(len(entry), -1)
                   for x in (opens, highs, lows, closes))
    stop_px = entry * (1.0 - risk)
    tgt_px = entry * (1.0 + tgt)
    with np.errstate(invalid="ignore"):
        hit_s = L <= stop_px[:, None] * (1 + 1e-12)
        hit_t = Hh >= tgt_px[:, None] * (1 - 1e-12)
    hit_s &= np.isfinite(L)
    hit_t &= np.isfinite(Hh)
    any_hit = hit_s | hit_t
    n = len(entry)
    has = any_hit.any(axis=1)
    day = np.where(has, any_hit.argmax(axis=1), -1)
    rows = np.arange(n)
    dd = np.clip(day, 0, None)
    stop_first = has & hit_s[rows, dd]                      # same-day both -> STOP
    code = np.where(has, np.where(stop_first, STOP, TARGET), NEITHER)
    o_d = O[rows, dd]
    stop_fill = np.where(np.isfinite(o_d), np.minimum(stop_px, o_d), stop_px)
    n_bars = np.isfinite(C).sum(axis=1)
    full = n_bars >= C.shape[1]
    last_close = C[:, -1] if C.shape[1] else np.full(n, np.nan)
    exit_px = np.where(code == STOP, stop_fill,
                       np.where(code == TARGET, tgt_px, np.where(full, last_close, np.nan)))
    resolved = has | full
    with np.errstate(invalid="ignore", divide="ignore"):
        r = (exit_px - entry) / (entry - stop_px)
    r = np.where(resolved, r, np.nan)
    return {"code": code, "day": day, "exit_px": exit_px, "r": r,
            "n_bars": n_bars, "resolved": resolved,
            "stop_px": stop_px, "target_px": tgt_px}


def breakeven_p(rr):
    """Driftless break-even win rate for a +rr / -1 bet: 1 / (1 + rr)."""
    rr = np.asarray(rr, dtype=float)
    return 1.0 / (1.0 + rr)


# ------------------------------------------------------------------ calibration

_CAL = {"loaded": False, "cal": None}


def load_calibration(path: Path = CAL_PATH, refresh: bool = False):
    if refresh or not _CAL["loaded"]:
        try:
            _CAL["cal"] = json.loads(Path(path).read_text())
        except Exception:                       # noqa: BLE001 - missing = no measured fields
            _CAL["cal"] = None
        _CAL["loaded"] = True
    return _CAL["cal"]


def bucket_for(cal: dict, track: str, atr_pct, market: str = "US"):
    """The calibration bucket for this track x ATR%, or None (no table, other market,
    unknown track, missing ATR). Buckets are quintiles of ATR% on the in-sample picks;
    the outer buckets are open-ended."""
    if not cal or market not in cal.get("markets", ["US"]) or atr_pct is None:
        return None
    t = (cal.get("tracks") or {}).get(track)
    if not t:
        return None
    try:
        a = float(atr_pct)
    except (TypeError, ValueError):
        return None
    if not np.isfinite(a):
        return None
    edges = t["edges"]                       # 4 inner cut points for 5 buckets
    i = int(np.searchsorted(np.asarray(edges, dtype=float), a, side="right"))
    return t["buckets"][i]
