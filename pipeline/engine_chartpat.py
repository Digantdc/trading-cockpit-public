"""Multi-week chart-pattern scanner — flags, pennants, triangles, cups, doubles.

Nine geometric structures detected over the FULL daily history of every symbol, then
back-tested so the odds shown on the dashboard are this detector's own measured record.

Pipeline
--------
1. ATR zigzag.  Per symbol, an ATR(14)-scaled zigzag (reversal threshold ZZ_K x ATR)
   turns the bar series into an alternating pivot high / pivot low sequence.  Each pivot
   carries the bar the zigzag actually CONFIRMED it on, and that confirmation bar is the
   only moment a detector may start using the pivot — a pivot's presence in the list
   already implies price later reversed ZZ_K x ATR away from it, so reading it any
   earlier reads the future.  See zigzag() for the bias this caught.

2. Detection.  All geometry runs off the pivot sequence plus the raw bars it contains
   (rolling extremes inside a leg), never an O(n^2) per-bar rescan.  Every historical
   instance is stamped at its FORMATION bar - the first bar on which the geometry was
   complete and the trigger had not yet been crossed.

3. Back-test.  From the formation bar, the instance is walked forward up to RES_WIN
   sessions: a close beyond the trigger in the pattern direction = a breakout, a close
   beyond the stop first = a failure, neither = unresolved (counted, excluded from
   brk_rate).  For breakouts, forward outcomes are taken from the BREAKOUT-day close via
   common.fwd_outcomes at 10 / 20 sessions, and tgt_rate asks whether the measured-move
   target was touched before the stop within 40 sessions.

4. Pooling.  pattern x region hierarchical empirical Bayes, exactly like engine_volume:
   the region bucket (>= REGION_MIN resolved events) is shrunk toward the global pattern
   pool, and the symbol's own handful of instances is then shrunk toward that.  A raw
   own-count rate is never shown.

Live rows = the geometry is valid at the last bar with the trigger not yet crossed
("forming"), or the trigger was crossed within the last 5 sessions and the stop has not
been hit since ("breakout").
"""
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common

# ---------------------------------------------------------------- tunables
MIN_BARS = 300           # skip thinner histories
ZZ_K = 1.5               # zigzag reversal threshold, in ATR(14). Tuned DOWN from the 3.0
                         # first tried: a pivot is only usable once the zigzag confirms it,
                         # and a 3-ATR confirmation move inside a 3-ATR-tall triangle is
                         # itself the breakout — the pattern could never be traded from it.

# flags / pennants
POLE_ATR = 4.0           # minimum pole height, ATRs
POLE_MAX_BARS = 15       # pole must be built in <= this many bars
CONS_MIN, CONS_MAX = 4, 15
CONS_RANGE_F = 0.40      # consolidation range <= this share of the pole
CONS_RETR_F = 0.50       # consolidation must retrace < this share of the pole
CONS_SLOPE = 0.05        # close-regression slope allowed WITH the pole, ATR/bar
CONV_EPS = 0.02          # pennant: each boundary must converge by >= this, ATR/bar
CONV_NARROW = 0.60       # pennant: end width <= this share of start width

# triangles
TRI_MIN, TRI_MAX = 15, 60   # window length in bars
TRI_TOUCH = 0.5             # a pivot "touches" a boundary within this many ATRs
TRI_FLAT = 0.05             # |slope| <= this (ATR/bar) counts as flat
TRI_MIN_H, TRI_MAX_H = 1.5, 20.0   # pattern height bounds, ATRs

# cup & handle
CUP_ADV_ATR = 6.0
CUP_ADV_MAX = 150        # bars allowed for the prior advance
CUP_MIN, CUP_MAX = 25, 120         # cup width, bars
CUP_RETR_LO, CUP_RETR_HI = 0.20, 0.60   # cup depth as a share of the advance
CUP_RIM_ATR = 1.0        # right side must return within this many ATRs of the rim
HANDLE_MIN, HANDLE_MAX = 3, 15
HANDLE_DEPTH_F = 0.40    # handle depth <= this share of the cup depth

# doubles
DBL_MATCH_ATR = 1.0      # the two extremes must sit within this many ATRs of each other
DBL_MIN, DBL_MAX = 10, 60          # bars between the two extremes
DBL_MID_ATR = 3.0        # intervening counter-move, ATRs
DBL_BOUNCE_ATR = 1.0     # ATRs of bounce off the 2nd extreme before we call it formed
DBL_SCAN = 90            # bars scanned forward from the neckline pivot

# back-test / pooling
MIN_DIST = 0.30          # at formation the close must still be this far short of the
                         # trigger (ATRs) — otherwise "did it break out?" is a coin flip
                         # taken at zero distance and brk_rate means nothing
RES_WIN = 40             # sessions allowed for a forming instance to resolve
TGT_WIN = 40             # sessions allowed for target-vs-stop after the breakout
REGIME_MIN = 30          # min events before a regime-conditioned rate is shown
REGION_MIN = 30          # min resolved region events before the region pool is trusted
LIVE_BRK_DAYS = 5        # a breakout stays "live" for this many sessions

PATTERNS = ["bull_flag", "bear_flag", "pennant", "asc_triangle", "desc_triangle",
            "sym_triangle", "cup_handle", "double_bottom", "double_top"]
# more specific wins when two live rows describe the same stretch of tape
PRECEDENCE = {"cup_handle": 0, "double_bottom": 1, "double_top": 1,
              "asc_triangle": 2, "desc_triangle": 2, "sym_triangle": 2,
              "pennant": 3, "bull_flag": 4, "bear_flag": 4}


# ---------------------------------------------------------------- geometry helpers

def rnd(x, nd=2):
    """common.rnd, but never hands the UI a negative zero ("-0.0%")."""
    v = common.rnd(x, nd)
    return 0.0 if v == 0 else v


def _fit(xs: np.ndarray, ys: np.ndarray):
    """Least-squares slope/intercept over 2-8 pivot points.

    PURE PYTHON ON PURPOSE — this is the single hottest function in the whole
    nightly. detect_triangles calls it 980,522 times per 250 symbols (two fits x
    five pivot-window sizes x every zigzag confirmation bar), always on arrays of
    TWO TO EIGHT points, and the previous numpy form ran four whole-array
    reductions per call. At that size numpy is pure overhead: ~1-2us of dispatch
    to do ~50ns of arithmetic, which is why the profile showed 6.9M ufunc.reduce
    calls and 2.1M _mean calls inside one engine.

    `.tolist()` once, then plain float loops: measured 880ms -> 88ms on 2,100
    representative fits, a 10x saving, with a worst-case difference of 5.7e-14
    against the numpy version — fourteen decimal places below the ATR-scaled
    tolerances every comparison downstream uses. Pattern output verified
    unchanged after the swap.

    Do NOT "optimise" this back into numpy.
    """
    return _fit_l(xs.tolist() if hasattr(xs, "tolist") else xs,
                  ys.tolist() if hasattr(ys, "tolist") else ys)


def _fit_l(X, Y):
    """_fit over plain Python lists — the form the triangle loop calls directly."""
    n = len(X)
    if n < 2:
        return 0.0, float(Y[0]) if n else 0.0
    sx = sy = 0.0
    for i in range(n):
        sx += X[i]
        sy += Y[i]
    mx = sx / n
    my = sy / n
    den = num = 0.0
    for i in range(n):
        d = X[i] - mx
        den += d * d
        num += d * (Y[i] - my)
    if den <= 0:
        return 0.0, float(my)
    slope = num / den
    return slope, my - slope * mx


def zigzag(high: np.ndarray, low: np.ndarray, atr_a: np.ndarray, k: float = ZZ_K):
    """Alternating pivots: [idx, price, kind, conf] with kind 1 = high, -1 = low.

    `conf` is the bar on which the zigzag actually flipped — i.e. the bar a LIVE zigzag
    would have emitted this pivot on. Every detector uses `conf` as the pivot's knowledge
    time, which is what makes the back-test honest: a pivot's mere presence in this list
    already implies price later reversed ZZ_K x ATR away from it, so any rule that reads
    the pivot before `conf` is reading the future. (Using the 1-ATR "early" bar instead
    leaked exactly that: symmetrical triangles printed an 81% breakout rate off perfectly
    symmetric barriers, because a 3-ATR reversal inside a 3-ATR-tall coil IS a breakout.
    Hence also the modest ZZ_K — the confirmation move has to be small next to the
    patterns being fitted, or confirmation and resolution are the same event.)
    """
    n = len(high)
    piv = []
    hi_i, hi_p = 0, high[0]
    lo_i, lo_p = 0, low[0]
    d = 0
    for i in range(1, n):
        thr = k * atr_a[i]
        if not (thr > 0):
            continue
        h, l = high[i], low[i]
        if d == 1:
            if h >= hi_p:
                hi_i, hi_p = i, h
            elif hi_p - l >= thr:
                piv.append([hi_i, hi_p, 1, i])
                d = -1
                lo_i, lo_p = i, l
        elif d == -1:
            if l <= lo_p:
                lo_i, lo_p = i, l
            elif h - lo_p >= thr:
                piv.append([lo_i, lo_p, -1, i])
                d = 1
                hi_i, hi_p = i, h
        else:
            if h >= hi_p:
                hi_i, hi_p = i, h
            if l <= lo_p:
                lo_i, lo_p = i, l
            if hi_p - l >= thr and hi_i > lo_i:
                piv.append([lo_i, lo_p, -1, i])
                piv.append([hi_i, hi_p, 1, i])
                d = -1
                lo_i, lo_p = i, l
            elif h - lo_p >= thr and lo_i > hi_i:
                piv.append([hi_i, hi_p, 1, i])
                piv.append([lo_i, lo_p, -1, i])
                d = 1
                hi_i, hi_p = i, h
    return piv


def fwd_max(a: np.ndarray, h: int) -> np.ndarray:
    """max of the next h values (a[i+1 .. i+h]); NaN where the window runs off the end."""
    s = pd.Series(a)[::-1].rolling(h, min_periods=h).max()[::-1].shift(-1)
    return s.values


# ---------------------------------------------------------------- detectors
# Every detector returns a list of dicts; each dict is a pattern INSTANCE stamped at its
# formation bar `t` with the geometry known at `t` (trigger / stop / targets / context).

def _cons_geom(kind, arr, h, t, pole_lo, pole_hi, pole_s, atr_v, pole_i0):
    """Flag/pennant consolidation geometry for bars (h, t]; None if it does not qualify."""
    high, low, close, vol = arr["high"], arr["low"], arr["close"], arr["vol"]
    k = t - h
    ch = float(high[h + 1:t + 1].max())
    cl = float(low[h + 1:t + 1].min())
    rng = ch - cl
    if rng <= 0 or rng > CONS_RANGE_F * pole_s:
        return None
    if kind == "bull":
        if ch >= pole_hi:                       # a new high = the flag already fired
            return None
        if pole_hi - cl >= CONS_RETR_F * pole_s:
            return None
    else:
        if cl <= pole_lo:
            return None
        if ch - pole_lo >= CONS_RETR_F * pole_s:
            return None

    xs = np.arange(k, dtype=float)
    sl_c, _ = _fit(xs, close[h + 1:t + 1].astype(float))
    if kind == "bull" and sl_c > CONS_SLOPE * atr_v:
        return None
    if kind == "bear" and sl_c < -CONS_SLOPE * atr_v:
        return None

    # pennant = both boundaries converging, and clearly so
    sl_h, ic_h = _fit(xs, high[h + 1:t + 1].astype(float))
    sl_l, ic_l = _fit(xs, low[h + 1:t + 1].astype(float))
    w0 = ic_h - ic_l
    w1 = (ic_h + sl_h * (k - 1)) - (ic_l + sl_l * (k - 1))
    pennant = (sl_h < -CONV_EPS * atr_v and sl_l > CONV_EPS * atr_v
               and w0 > 0 and w1 < CONV_NARROW * w0)

    if kind == "bull":
        trig, stop = ch, cl
        tgt_mm = trig + pole_s
        tgt_fib = pole_lo + 1.618 * pole_s
        if close[t] > trig - MIN_DIST * atr_v:   # trigger already reached at formation
            return None
    else:
        trig, stop = cl, ch
        tgt_mm = trig - pole_s
        tgt_fib = pole_hi - 1.618 * pole_s
        if close[t] < trig + MIN_DIST * atr_v:
            return None

    pv = vol[pole_i0:h + 1]
    cv = vol[h + 1:t + 1]
    vd = (float(cv.mean()) / float(pv.mean())) if float(pv.mean()) > 0 else None
    pat = "pennant" if pennant else ("bull_flag" if kind == "bull" else "bear_flag")
    return {
        "pattern": pat, "dir": "bull" if kind == "bull" else "bear", "t": t,
        "start_i": pole_i0, "trigger": trig, "stop": stop,
        "target_mm": tgt_mm, "target_fib": tgt_fib,
        "size_atr": pole_s / atr_v, "tightness_atr": rng / atr_v, "vol_dry": vd,
    }


def detect_flags(arr, atr_a, piv, n):
    """Pole = a >= POLE_ATR move OFF A ZIGZAG PIVOT, built in <= POLE_MAX_BARS bars;
    then a 4-15 bar coil. Anchoring the pole's origin on the pivot (rather than any
    rolling extreme) keeps one flag per swing leg instead of a fresh one every few bars."""
    high, low = arr["high"], arr["low"]
    out, live = [], []
    f4h, f4l = arr["f4h"], arr["f4l"]
    rmin, rmax = arr["rmin"], arr["rmax"]

    # only pivots the zigzag had already confirmed by the time the pole topped
    lo_piv = np.array([p[0] for p in piv if p[2] == -1], dtype=int)
    lo_cnf = np.array([p[3] for p in piv if p[2] == -1], dtype=int)
    hi_piv = np.array([p[0] for p in piv if p[2] == 1], dtype=int)
    hi_cnf = np.array([p[3] for p in piv if p[2] == 1], dtype=int)

    for kind in ("bull", "bear"):
        anchors = lo_piv if kind == "bull" else hi_piv
        acnf = lo_cnf if kind == "bull" else hi_cnf
        if not len(anchors):
            continue
        # candidate pole ends: a local extreme the next 4 bars do not exceed, sitting
        # POLE_ATR or more away from the running extreme behind it (cheap pre-filter)
        if kind == "bull":
            cand = np.where((high > f4h) & np.isfinite(rmin) &
                            ((high - rmin) >= POLE_ATR * atr_a))[0]
        else:
            cand = np.where((low < f4l) & np.isfinite(rmax) &
                            ((rmax - low) >= POLE_ATR * atr_a))[0]
        for h in cand:
            h = int(h)
            if h < POLE_MAX_BARS + 20 or h + CONS_MIN > n - 1:
                continue
            a = atr_a[h]
            if not (a > 0):
                continue
            # the pole must start at the last pivot before h, within POLE_MAX_BARS —
            # and the zigzag must already have confirmed that pivot by the time h printed
            j = int(np.searchsorted(anchors, h - 1, side="right")) - 1
            if j < 0:
                continue
            pole_i0 = int(anchors[j])
            if not (2 <= h - pole_i0 <= POLE_MAX_BARS) or acnf[j] > h:
                continue
            if kind == "bull":
                pole_lo, pole_hi = float(low[pole_i0]), float(high[h])
            else:
                pole_hi, pole_lo = float(high[pole_i0]), float(low[h])
            pole_s = pole_hi - pole_lo
            if pole_s < POLE_ATR * a:
                continue

            for k in range(CONS_MIN, CONS_MAX + 1):
                t = h + k
                if t > n - 1:
                    break
                # a bar beyond the pole extreme ends the coil (that IS the breakout)
                if kind == "bull" and high[t] >= pole_hi:
                    break
                if kind == "bear" and low[t] <= pole_lo:
                    break
                g = _cons_geom(kind, arr, h, t, pole_lo, pole_hi, pole_s, a, pole_i0)
                if g is None:
                    continue
                if t == n - 1:
                    live.append(g)
                out.append(g)
                break
    return out, live


def detect_triangles(arr, atr_a, piv, n):
    high, low, close, vol = arr["high"], arr["low"], arr["close"], arr["vol"]
    out, live = [], []
    if len(piv) < 4:
        return out, live
    pidx = np.array([p[0] for p in piv])
    pprc = np.array([p[1] for p in piv], dtype=float)
    pknd = np.array([p[2] for p in piv])
    pcnf = np.array([p[3] for p in piv])
    # converted ONCE per symbol; the kp loop below indexes these instead of
    # slicing numpy arrays thousands of times per symbol
    pidx_l = [float(x) for x in pidx]
    pprc_l = pprc.tolist()
    pknd_l = [int(k) for k in pknd]

    # re-check the coil every time the zigzag confirms a new pivot, plus at the last bar
    eval_bars = sorted({int(c) for c in pcnf if c < n} | {n - 1})

    for t in eval_bars:
        a = atr_a[t]
        if not (a > 0) or t < 80:
            continue
        m = np.where((pcnf <= t) & (pidx >= t - TRI_MAX) & (pidx <= t))[0]
        if len(m) < 4:
            continue

        # Fit the boundaries to the LAST k pivots rather than to everything inside a
        # fixed 60-bar box: a stray pivot at the far end of the box drags the regression
        # and the coil stops classifying. Prefer the richest structure that still fits.
        g = None
        for kp in (8, 7, 6, 5, 4):
            if len(m) < kp:
                continue
            sel = m[-kp:]
            # PURE PYTHON over 4-8 pivots, for the reason spelled out on _fit:
            # every operation here was a numpy call on an array of four to eight
            # floats, and at that size the dispatch costs more than the maths.
            # This block runs for five window sizes on every zigzag confirmation
            # bar of every symbol, which is what made detect_triangles 75% of the
            # whole engine.
            xh = []; yh = []; xl = []; yl = []
            for j in sel:
                if pknd_l[j] == 1:
                    xh.append(pidx_l[j]); yh.append(pprc_l[j])
                else:
                    xl.append(pidx_l[j]); yl.append(pprc_l[j])
            if len(xh) < 2 or len(xl) < 2:
                continue
            # pivots are time-ordered, so min-x is the first and argmax-x the last
            w0 = int(xh[0] if xh[0] < xl[0] else xl[0])
            span = t - w0
            if span < TRI_MIN or span > TRI_MAX:
                continue

            sl_h, ic_h = _fit_l(xh, yh)
            sl_l, ic_l = _fit_l(xl, yl)
            tol = TRI_TOUCH * a
            nth = ntl = 0
            for i in range(len(xh)):
                if abs(yh[i] - (sl_h * xh[i] + ic_h)) <= tol:
                    nth += 1
            for i in range(len(xl)):
                if abs(yl[i] - (sl_l * xl[i] + ic_l)) <= tol:
                    ntl += 1
            if nth < 2 or ntl < 2:
                continue

            up_t, lo_t = sl_h * t + ic_h, sl_l * t + ic_l
            up_0, lo_0 = sl_h * w0 + ic_h, sl_l * w0 + ic_l
            hgt = up_0 - lo_0                   # widest end = the measured move
            if up_t <= lo_t or hgt < TRI_MIN_H * a or hgt > TRI_MAX_H * a:
                continue
            s_h, s_l = sl_h / a, sl_l / a

            if abs(s_h) <= TRI_FLAT and s_l > TRI_FLAT:
                pat, d = "asc_triangle", "bull"
            elif abs(s_l) <= TRI_FLAT and s_h < -TRI_FLAT:
                pat, d = "desc_triangle", "bear"
            elif s_h < -TRI_FLAT and s_l > TRI_FLAT:
                pat = "sym_triangle"
                prior = close[w0] - close[max(0, w0 - 20)]
                d = "bull" if prior > 0 else "bear"
            else:
                continue

            # price must still be inside the coil and the trigger uncrossed
            c = close[t]
            if c > up_t + TRI_TOUCH * a or c < lo_t - TRI_TOUCH * a:
                continue
            rec_hi = yh[-1]          # highest-x high pivot (lists are time-ordered)
            rec_lo = yl[-1]
            if d == "bull":
                trig, stop = float(up_t), float(rec_lo)
                if c > trig - MIN_DIST * a or trig <= stop:
                    continue
                tgt_mm = trig + hgt
                tgt_fib = float(lo_t) + 1.618 * hgt
            else:
                trig, stop = float(lo_t), float(rec_hi)
                if c < trig + MIN_DIST * a or trig >= stop:
                    continue
                tgt_mm = trig - hgt
                tgt_fib = float(up_t) - 1.618 * hgt

            pre = vol[max(0, w0 - 20):w0]
            inw = vol[w0:t + 1]
            vd = (float(inw.mean()) / float(pre.mean())) if len(pre) and float(pre.mean()) > 0 else None
            g = {"pattern": pat, "dir": d, "t": t, "start_i": w0,
                 "trigger": trig, "stop": stop, "target_mm": tgt_mm, "target_fib": tgt_fib,
                 "size_atr": hgt / a, "tightness_atr": (up_t - lo_t) / a, "vol_dry": vd}
            break

        if g is None:
            continue
        if t == n - 1:
            live.append(g)
        out.append(g)
    return out, live


def detect_cup(arr, atr_a, piv, n):
    high, low, close, vol = arr["high"], arr["low"], arr["close"], arr["vol"]
    out, live = [], []
    for j in range(len(piv)):
        if piv[j][2] != 1:                      # left rim = a pivot high
            continue
        a_i, rim = piv[j][0], float(piv[j][1])
        a = atr_a[a_i]
        if not (a > 0) or a_i < 30:
            continue
        # The prior advance is the run up into the rim from the lowest low behind it —
        # NOT the single preceding zigzag leg. A cup's advance is a multi-leg uptrend,
        # and a 6-ATR move inside one leg of a 1.5-ATR zigzag almost never happens.
        w = max(0, a_i - CUP_ADV_MAX)
        p0_i = w + int(np.argmin(low[w:a_i + 1]))
        p0 = float(low[p0_i])
        adv = rim - p0
        if adv < CUP_ADV_ATR * a or a_i - p0_i < 10:
            continue

        # cup floor + right rim, both from RUNNING extremes (causal): walk forward from
        # the rim, tracking the lowest low, and stop at the first bar that climbs back
        # within CUP_RIM_ATR of the rim
        b_i, bot = -1, np.inf
        r = None
        for t in range(a_i + 1, min(n, a_i + CUP_MAX + 1)):
            if low[t] < bot:
                b_i, bot = t, float(low[t])
            if (t - a_i >= CUP_MIN and b_i - a_i >= 8 and t - b_i >= 8
                    and atr_a[t] > 0 and high[t] >= rim - CUP_RIM_ATR * atr_a[t]):
                r = t
                break
        if r is None or b_i < 0:
            continue
        depth = rim - bot
        if depth <= 0 or not (CUP_RETR_LO * adv <= depth <= CUP_RETR_HI * adv):
            continue

        # coarse roundness: the middle third of the cup bottoms below both flanks
        seg = np.array_split(np.arange(a_i, r + 1), 3)
        if len(seg[1]) == 0:
            continue
        m0, m1, m2 = (float(low[s].min()) for s in seg)
        if not (m1 < m0 and m1 < m2):
            continue

        for k in range(HANDLE_MIN, HANDLE_MAX + 1):
            t = r + k
            if t > n - 1:
                break
            ar = atr_a[t]
            if not (ar > 0):
                continue
            hh = float(high[r:t + 1].max())
            hl = float(low[r + 1:t + 1].min())
            if hh > rim + 0.5 * ar:             # already ran away from the rim
                break
            hdep = hh - hl
            if hdep <= 0 or hdep > HANDLE_DEPTH_F * depth:
                continue
            if hl < bot + 0.5 * depth:          # handle must sit in the cup's upper half
                continue
            trig = max(hh, rim)
            if close[t] > trig - MIN_DIST * ar:
                continue
            pv = vol[p0_i:a_i + 1]
            cv = vol[r + 1:t + 1]
            vd = (float(cv.mean()) / float(pv.mean())) if float(pv.mean()) > 0 else None
            g = {"pattern": "cup_handle", "dir": "bull", "t": t, "start_i": a_i,
                 "trigger": float(trig), "stop": float(hl),
                 "target_mm": float(trig + depth), "target_fib": float(p0 + 1.618 * adv),
                 "size_atr": depth / ar, "tightness_atr": hdep / ar, "vol_dry": vd}
            if t == n - 1:
                live.append(g)
            out.append(g)
            break
    return out, live


def detect_doubles(arr, atr_a, piv, n):
    """Causal: the 2nd extreme is the RUNNING extreme of the leg, called once price has
    bounced DBL_BOUNCE_ATR off it — failures where a lower low follows are kept."""
    high, low, close, vol = arr["high"], arr["low"], arr["close"], arr["vol"]
    out, live = [], []

    for j in range(1, len(piv)):
        m_i, m_p, m_k, e = piv[j]          # e = the bar the zigzag confirmed the neckline
        l1_i, l1_p, l1_k, _ = piv[j - 1]
        if l1_k == m_k:
            continue
        bull = (m_k == 1)                       # neckline pivot HIGH -> double bottom
        pat = "double_bottom" if bull else "double_top"
        d = "bull" if bull else "bear"

        b_i = -1
        b_p = np.inf if bull else -np.inf
        fired = -1
        for t in range(m_i + 1, min(n, m_i + DBL_SCAN + 1)):
            if bull and low[t] < b_p:
                b_i, b_p = t, float(low[t])
            elif (not bull) and high[t] > b_p:
                b_i, b_p = t, float(high[t])
            if b_i < 0 or t < e or t - b_i < 2:
                continue
            a = atr_a[t]
            if not (a > 0):
                continue
            # the neckline breaks -> nothing left to form
            if bull and close[t] > m_p:
                break
            if (not bull) and close[t] < m_p:
                break
            bounced = (close[t] >= b_p + DBL_BOUNCE_ATR * a) if bull else \
                      (close[t] <= b_p - DBL_BOUNCE_ATR * a)
            if not bounced or b_i == fired:
                continue
            if not (DBL_MIN <= b_i - l1_i <= DBL_MAX):
                continue
            if abs(b_p - l1_p) > DBL_MATCH_ATR * a:
                continue
            mid = (m_p - max(b_p, l1_p)) if bull else (min(b_p, l1_p) - m_p)
            if mid < DBL_MID_ATR * a:
                continue
            if (bull and close[t] > m_p - MIN_DIST * a) or \
               ((not bull) and close[t] < m_p + MIN_DIST * a):
                continue
            fired = b_i
            ext = min(b_p, l1_p) if bull else max(b_p, l1_p)
            hgt = abs(m_p - ext)
            trig = float(m_p)
            pre = vol[max(0, l1_i - 20):l1_i]
            inw = vol[l1_i:t + 1]
            vd = (float(inw.mean()) / float(pre.mean())) if len(pre) and float(pre.mean()) > 0 else None
            g = {"pattern": pat, "dir": d, "t": t, "start_i": l1_i,
                 "trigger": trig, "stop": float(ext),
                 "target_mm": float(trig + hgt) if bull else float(trig - hgt),
                 "target_fib": float(ext + 1.618 * hgt) if bull else float(ext - 1.618 * hgt),
                 "size_atr": hgt / a, "tightness_atr": abs(b_p - l1_p) / a, "vol_dry": vd}
            if t == n - 1:
                live.append(g)
            out.append(g)
    return out, live


# ---------------------------------------------------------------- back-test

def resolve(g, arr, n):
    """Walk an instance forward from its formation bar. Fills breakout / stop / target."""
    close, high, low = arr["close"], arr["high"], arr["low"]
    t0, trig, stop = g["t"], g["trigger"], g["stop"]
    bull = g["dir"] == "bull"
    end = min(n - 1, t0 + RES_WIN)
    bo = None
    fail_i = None
    for j in range(t0 + 1, end + 1):
        c = close[j]
        if (bull and c > trig) or ((not bull) and c < trig):
            bo = j
            break
        if (bull and c < stop) or ((not bull) and c > stop):
            fail_i = j
            break
    g["bo_i"] = bo
    g["resolved"] = bool(bo is not None or fail_i is not None)
    g["broke"] = bool(bo is not None)
    # the bar the instance stopped being "live" — the next instance of the same pattern
    # on the same name may not open before it
    g["res_i"] = bo if bo is not None else (fail_i if fail_i is not None else end)

    g["tgt"] = None
    if bo is None:
        return g
    tgt, stp = g["target_mm"], stop
    tend = min(n - 1, bo + TGT_WIN)
    hit = None
    for j in range(bo + 1, tend + 1):
        if bull:
            if high[j] >= tgt:
                hit = True
                break
            if low[j] <= stp:
                hit = False
                break
        else:
            if low[j] <= tgt:
                hit = True
                break
            if high[j] >= stp:
                hit = False
                break
    if hit is None:
        # no decision: only counts (as a miss) if the full window actually elapsed
        g["tgt"] = False if bo + TGT_WIN <= n - 1 else None
    else:
        g["tgt"] = hit
    return g


# ---------------------------------------------------------------- pooling

class Pools:
    def __init__(self, inst: pd.DataFrame):
        res = inst[inst["resolved"]]
        self.g_brk = res.groupby("pattern")["broke"].agg(["sum", "count"])
        self.r_brk = res.groupby(["region", "pattern"])["broke"].agg(["sum", "count"])
        self.o_brk = res.groupby(["symbol", "pattern"])["broke"].agg(["sum", "count"])
        self.n_all_g = inst.groupby("pattern").size()
        self.n_all_r = inst.groupby(["region", "pattern"]).size()

        bo = inst[inst["broke"] & inst["up10"].notna()].copy()
        self.bo = bo
        agg = dict(up10_s=("up10", "sum"), up20_s=("up20", "sum"), n=("up10", "size"),
                   exp10=("ret10", "median"), exp20=("ret20", "median"),
                   mfe=("mfe10", "median"), mae=("mae10", "median"))
        self.g_bo = bo.groupby("pattern").agg(**agg)
        self.r_bo = bo.groupby(["region", "pattern"]).agg(**agg)
        self.o_bo = bo.groupby(["symbol", "pattern"])[["up10", "up20"]].agg(["sum", "count"])

        tg = inst[inst["broke"] & inst["tgt"].notna()]
        self.g_tgt = tg.groupby("pattern")["tgt"].agg(["sum", "count"])
        self.r_tgt = tg.groupby(["region", "pattern"])["tgt"].agg(["sum", "count"])
        self.o_tgt = tg.groupby(["symbol", "pattern"])["tgt"].agg(["sum", "count"])

        rg = bo.groupby(["pattern", "regime"]).agg(up10_s=("up10", "sum"), n=("up10", "size"))
        self.regime_bo = rg

    @staticmethod
    def _hier(k_own, n_own, k_reg, n_reg, g_rate, use_region):
        """own -> region -> global empirical-Bayes chain (region excludes the symbol)."""
        if g_rate is None or not np.isfinite(g_rate):
            return None
        prior = g_rate
        if use_region:
            kr, nr = k_reg - k_own, n_reg - n_own
            if nr > 0:
                prior = common.eb_blend(kr, nr, g_rate)
        v = common.eb_blend(k_own, n_own, prior)
        return float(min(100.0, max(0.0, v))) if np.isfinite(v) else None

    def _rate(self, gdf, rdf, odf, pat, region, sym, use_region):
        if pat not in gdf.index:
            return None, 0.0
        gs = gdf.loc[pat]
        g_rate = float(gs["sum"]) / float(gs["count"]) * 100.0 if gs["count"] else None
        k_own = n_own = 0.0
        if (sym, pat) in odf.index:
            k_own = float(odf.loc[(sym, pat), "sum"])
            n_own = float(odf.loc[(sym, pat), "count"])
        k_reg = n_reg = 0.0
        ur = use_region and (region, pat) in rdf.index
        if ur:
            k_reg = float(rdf.loc[(region, pat), "sum"])
            n_reg = float(rdf.loc[(region, pat), "count"])
        return self._hier(k_own, n_own, k_reg, n_reg, g_rate, ur), n_own

    def stats(self, pat, region, sym, cur_regime):
        """All pooled numbers for one live row."""
        n_reg_res = 0
        if (region, pat) in self.r_brk.index:
            n_reg_res = int(self.r_brk.loc[(region, pat), "count"])
        use_region = n_reg_res >= REGION_MIN
        scope = "region" if use_region else "global"

        brk, n_own_brk = self._rate(self.g_brk, self.r_brk, self.o_brk,
                                    pat, region, sym, use_region)
        tgt, _ = self._rate(self.g_tgt, self.r_tgt, self.o_tgt,
                            pat, region, sym, use_region)

        up10 = up20 = exp10 = exp20 = expr = None
        if pat in self.g_bo.index:
            gb = self.g_bo.loc[pat]
            gn = float(gb["n"])
            g_up10 = float(gb["up10_s"]) / gn * 100.0 if gn else None
            g_up20 = float(gb["up20_s"]) / gn * 100.0 if gn else None
            k10 = n10 = k20 = n20 = 0.0
            if (sym, pat) in self.o_bo.index:
                ob = self.o_bo.loc[(sym, pat)]
                k10, n10 = float(ob[("up10", "sum")]), float(ob[("up10", "count")])
                k20, n20 = float(ob[("up20", "sum")]), float(ob[("up20", "count")])
            kr10 = nr10 = kr20 = nr20 = 0.0
            ur = use_region and (region, pat) in self.r_bo.index
            rb = self.r_bo.loc[(region, pat)] if ur else None
            if ur:
                kr10, nr10 = float(rb["up10_s"]), float(rb["n"])
                kr20, nr20 = float(rb["up20_s"]), float(rb["n"])
            up10 = self._hier(k10, n10, kr10, nr10, g_up10, ur)
            up20 = self._hier(k20, n20, kr20, nr20, g_up20, ur)
            # medians are not EB-blendable: take the region's if it is deep enough
            src = rb if (ur and float(rb["n"]) >= REGION_MIN) else gb
            exp10, exp20 = float(src["exp10"]), float(src["exp20"])
            mae = abs(float(src["mae"]))
            expr = float(src["mfe"]) / mae if mae > 1e-9 else None

        up10_reg = None
        if (pat, cur_regime) in self.regime_bo.index:
            rr = self.regime_bo.loc[(pat, cur_regime)]
            if int(rr["n"]) >= REGIME_MIN:
                up10_reg = float(rr["up10_s"]) / float(rr["n"]) * 100.0

        n_pool = 0
        if use_region and (region, pat) in self.n_all_r.index:
            n_pool = int(self.n_all_r.loc[(region, pat)])
        elif pat in self.n_all_g.index:
            n_pool = int(self.n_all_g.loc[pat])

        return {"pool_scope": scope, "n_pool": n_pool, "n_own": int(n_own_brk),
                "brk_rate": brk, "tgt_rate": tgt, "up10": up10, "up20": up20,
                "exp10": exp10, "exp20": exp20, "exp_r10": expr,
                "up10_regime": up10_reg, "regime": cur_regime}


# ---------------------------------------------------------------- scan

def scan():
    t0 = time.time()
    panel = common.load_panel()
    uni = common.load_universe()
    reg_map = uni["region"].where(uni["region"].notna(), None).to_dict()
    meta = common.load_meta()
    as_of = meta["as_of"]
    regime_df = common.build_regime()
    cur_regime = common.regime_on(regime_df, pd.Timestamp(as_of))

    instances = []
    live_raw = []
    total_bars = 0

    for sym, df in panel.items():
        n = len(df)
        if n < MIN_BARS:
            continue
        total_bars += n
        atr_s = common.atr(df)
        atr_a = atr_s.values.astype(float)
        fwd = common.FwdOutcomes(df, (10, 20))   # see common.FwdOutcomes
        arr = {
            "high": df["high"].values.astype(float),
            "low": df["low"].values.astype(float),
            "close": df["close"].values.astype(float),
            "vol": df["volume"].values.astype(float),
        }
        arr["f4h"] = fwd_max(arr["high"], 4)
        arr["f4l"] = -fwd_max(-arr["low"], 4)
        arr["rmin"] = pd.Series(arr["low"]).rolling(POLE_MAX_BARS).min().shift(1).values
        arr["rmax"] = pd.Series(arr["high"]).rolling(POLE_MAX_BARS).max().shift(1).values

        piv = zigzag(arr["high"], arr["low"], atr_a)

        raw, live = [], []
        for fn in (detect_flags, detect_triangles, detect_cup, detect_doubles):
            f, l = fn(arr, atr_a, piv, n)
            raw += f
            live += l

        # one open instance per symbol x pattern at a time: a fresh instance may not
        # start before the previous one of the same pattern resolved
        raw.sort(key=lambda g: g["t"])
        open_until = defaultdict(lambda: -1)
        found = []
        for g in raw:
            resolve(g, arr, n)
            if g["t"] <= open_until[g["pattern"]]:
                continue
            open_until[g["pattern"]] = g["res_i"]
            found.append(g)

        reg_s = regime_df["regime"].reindex(df.index, method="ffill").fillna("neutral").values
        region = reg_map.get(sym) or "—"

        for g in found:
            g["symbol"] = sym
            g["region"] = region
            up10 = up20 = ret10 = ret20 = mfe10 = mae10 = np.nan
            rgm = None
            if g["bo_i"] is not None:
                bi = g["bo_i"]
                rgm = str(reg_s[bi])
                av = atr_a[bi]
                f10 = fwd.at(bi, 10, av)
                f20 = fwd.at(bi, 20, av)
                if f10:
                    up10, ret10 = float(f10["up"]), f10["ret"]
                    mfe10, mae10 = f10["mfe_atr"], f10["mae_atr"]
                if f20:
                    up20, ret20 = float(f20["up"]), f20["ret"]
            instances.append({
                "symbol": sym, "region": region, "pattern": g["pattern"], "dir": g["dir"],
                "t": g["t"], "date": df.index[g["t"]],
                "resolved": g["resolved"], "broke": g["broke"], "tgt": g["tgt"],
                "up10": up10 if np.isfinite(up10) else np.nan,
                "up20": up20 if np.isfinite(up20) else np.nan,
                "ret10": ret10, "ret20": ret20, "mfe10": mfe10, "mae10": mae10,
                "regime": rgm,
                "start_i": g["start_i"], "trigger": g["trigger"], "stop": g["stop"],
                "target_mm": g["target_mm"], "target_fib": g["target_fib"],
                "size_atr": g["size_atr"], "tightness_atr": g["tightness_atr"],
                "vol_dry": g["vol_dry"], "bo_i": g["bo_i"],
            })

        # ---- live rows -------------------------------------------------
        rv = common.rvol(df["volume"], 20).iloc[-1]
        rv = float(rv) if np.isfinite(rv) else None
        last_close = float(arr["close"][-1])
        last_atr = float(atr_a[-1])

        seen = {}
        # breakouts inside the last LIVE_BRK_DAYS sessions, stop still intact
        for g in found:
            bi = g["bo_i"]
            if bi is None or (n - 1) - bi >= LIVE_BRK_DAYS:
                continue
            bull = g["dir"] == "bull"
            post = arr["close"][bi + 1:]
            if len(post) and ((bull and post.min() < g["stop"]) or
                              ((not bull) and post.max() > g["stop"])):
                continue                        # stop already hit after the breakout
            seen[g["pattern"]] = dict(g, status="breakout", ref_i=bi)
        # forming right now (only if that pattern is not already a live breakout)
        for g in live:
            if g["pattern"] in seen:
                continue
            # Dead on arrival: the close is ALREADY at/through the pattern's own stop,
            # i.e. the invalidation level was breached before the trigger was ever
            # reached. The setup is over; listing it as "forming" would invite an entry
            # into a broken pattern. (2026-07-15 audit found 1.25% of instances like
            # this, worst in sym_triangle at 4.08%.)
            c_now = float(arr["close"][n - 1])
            if ((g["dir"] == "bull" and c_now <= g["stop"]) or
                    (g["dir"] == "bear" and c_now >= g["stop"])):
                continue
            seen[g["pattern"]] = dict(g, status="forming", ref_i=n - 1)

        for pat, g in seen.items():
            g.update(symbol=sym, region=region, n=n, close=last_close, atr=last_atr,
                     rvol=rv, start_date=df.index[g["start_i"]])
            live_raw.append(g)

    inst = pd.DataFrame(instances)
    print(f"\ninstances (full history): {len(inst):,}   symbol-bars scanned: {total_bars:,}"
          f"   ({time.time()-t0:.0f}s)")

    # ---- sanity bar -------------------------------------------------------
    print("\n--- detector sanity (per-pattern historical instances) ---")
    print(f"{'pattern':<15}{'n':>8}{'%bars':>8}{'resolved':>10}{'brk%':>8}"
          f"{'breakouts':>11}{'up10%':>8}{'tgt%':>8}")
    for p in PATTERNS:
        s = inst[inst["pattern"] == p]
        if not len(s):
            print(f"{p:<15}{0:>8}")
            continue
        res = s[s["resolved"]]
        bo = s[s["broke"] & s["up10"].notna()]
        tg = s[s["broke"] & s["tgt"].notna()]
        pct = len(s) / total_bars * 100
        flag = "  <-- RETUNE" if (pct > 2.0 or len(s) < 100) else ""
        print(f"{p:<15}{len(s):>8,}{pct:>8.3f}{len(res):>10,}"
              f"{(res['broke'].mean()*100 if len(res) else float('nan')):>8.1f}"
              f"{len(bo):>11,}{(bo['up10'].mean()*100 if len(bo) else float('nan')):>8.1f}"
              f"{(tg['tgt'].mean()*100 if len(tg) else float('nan')):>8.1f}{flag}")

    pools = Pools(inst)

    # ---- live rows --------------------------------------------------------
    rows = []
    by_sym = defaultdict(list)
    for g in live_raw:
        by_sym[g["symbol"]].append(g)

    for sym, gs in by_sym.items():
        # precedence: a more specific pattern wins an overlapping stretch of tape
        gs.sort(key=lambda g: (PRECEDENCE[g["pattern"]], -g["start_i"]))
        kept = []
        for g in gs:
            a0, a1 = g["start_i"], g["ref_i"]
            clash = False
            for k in kept:
                b0, b1 = k["start_i"], k["ref_i"]
                ov = min(a1, b1) - max(a0, b0)
                if ov > 0 and ov > 0.5 * min(a1 - a0 + 1, b1 - b0 + 1):
                    clash = True
                    break
            if not clash:
                kept.append(g)

        df = panel[sym]
        u = uni.loc[sym] if sym in uni.index else None
        avv, avval = common.avg_vol_val(df, 20, sym=sym)
        for g in kept:
            pat, d = g["pattern"], g["dir"]
            bull = d == "bull"
            trig, stop, mm = g["trigger"], g["stop"], g["target_mm"]
            a = g["atr"]
            risk = (trig - stop) if bull else (stop - trig)
            rew = (mm - trig) if bull else (trig - mm)
            rr = (rew / risk) if risk > 1e-9 else None
            if rr is not None and (not np.isfinite(rr) or rr <= 0):
                rr = None
            dist = ((g["close"] - trig) if bull else (trig - g["close"])) / a if a > 0 else None
            st = pools.stats(pat, g["region"], sym, cur_regime)
            rows.append({
                "symbol": sym,
                "name": (u["name"] if u is not None else sym),
                "sector": (u["sector"] if u is not None else None),
                "close": rnd(g["close"], 2),
                "region": (g["region"] if g["region"] != "—" else None),
                "avg_vol20": rnd(avv, 0),
                "avg_val20": rnd(avval, 0),
                "days_to_earnings": common.days_to_earnings(uni, sym, as_of),
                "pattern": pat,
                "dir": d,
                "status": g["status"],
                "start_date": str(g["start_date"])[:10],
                "days_in_pattern": int(g["ref_i"] - g["start_i"]),
                "trigger_price": rnd(trig, 2),
                "stop_price": rnd(stop, 2),
                "target_mm": rnd(mm, 2),
                "target_fib": rnd(g["target_fib"], 2),
                "rr": rnd(rr, 2),
                "dist_trigger_atr": rnd(dist, 2),
                "tightness_atr": rnd(g["tightness_atr"], 2),
                "size_atr": rnd(g["size_atr"], 2),
                "vol_dry": rnd(g["vol_dry"], 2),
                "rvol": rnd(g["rvol"], 2),
                "n_pool": st["n_pool"],
                "n_own": st["n_own"],
                "brk_rate": rnd(st["brk_rate"], 1),
                "up10": rnd(st["up10"], 1),
                "up20": rnd(st["up20"], 1),
                "exp10": rnd(st["exp10"], 1),
                "exp20": rnd(st["exp20"], 1),
                "exp_r10": rnd(st["exp_r10"], 2),
                "tgt_rate": rnd(st["tgt_rate"], 1),
                "up10_regime": rnd(st["up10_regime"], 1),
                "regime": st["regime"],
                "pool_scope": st["pool_scope"],
            })

    method = (
        "Patterns are found on an ATR(14) zigzag: a 1.5-ATR reversal turns the bars into "
        "pivot highs and lows, and every geometric rule runs off that pivot sequence plus "
        "the bars it contains, reading each pivot only from the bar the zigzag confirmed "
        "it on so no rule sees a price it could not have seen live. A flag or pennant "
        "needs a pole of at least 4 ATR built in "
        "15 bars or less, followed by a 4-15 bar coil whose whole range is under 40% of the "
        "pole and which gives back less than half of it (pennant = both coil boundaries "
        "clearly converging, otherwise it is recorded as a flag). Triangles need a 15-60 "
        "bar window with at least two pivot touches within 0.5 ATR of each fitted boundary "
        "(ascending = flat top and rising lows, descending = the mirror, symmetrical = both "
        "converging, taking the direction of the move it interrupts); a cup needs a prior "
        "advance of 6+ ATR, a rounded 20-60% retrace over 25-120 bars back to the rim and a "
        "shallow 3-15 bar handle in the cup's upper half; a double needs two extremes within "
        "1 ATR of each other, 10-60 bars apart, with a 3+ ATR counter-move between them. "
        "Brk% is the measured share of past FORMING instances of the same pattern whose "
        "close crossed the trigger in the pattern direction before it closed beyond the stop, "
        "inside a 40-session resolution window (instances that did neither are counted in N "
        "but excluded from Brk%); Up10/Up20/Exp10/Exp R are measured from the breakout-day "
        "close of those that did break out, and Tgt% is the share of breakouts that touched "
        "the measured-move target before the stop within 40 sessions - the honest full-trade "
        "win rate, and always the lower number. All rates are pooled by pattern x region and "
        "empirical-Bayes blended (M=20) down the chain global -> region (needs 30+ resolved "
        "events, else it falls back to global) -> this stock's own instances, so a name with "
        "three past flags is never shown a raw 3-sample rate. Tight for double tops and "
        "bottoms is how closely the two extremes match rather than a coil width. Target Fib "
        "(the 1.618 extension of the pole / advance / pattern height) is REFERENCE GEOMETRY "
        "ONLY with no odds attached - fibonacci levels measured NO EDGE on this universe in "
        "the 2026-07-10 audit. These are in-sample, survivorship-biased base rates from one "
        "detector's own rules, not investment advice."
    )

    for r in rows:
        for k in ("brk_rate", "up10", "up20", "tgt_rate", "up10_regime"):
            assert r[k] is None or 0 <= r[k] <= 100, (k, r)
        assert r["rr"] is None or r["rr"] > 0, r
        assert r["pool_scope"] in ("region", "global"), r
        assert r["status"] in ("forming", "breakout"), r

    common.write_json(config.WEB_DATA_DIR / "chartpat.json", rows, method, as_of)

    # ---- report -----------------------------------------------------------
    if rows:
        rdf = pd.DataFrame(rows)
        print("\n--- live rows: pattern x status ---")
        print(pd.crosstab(rdf["pattern"], rdf["status"]).to_string())
        print(f"\nsymbols with rows: {rdf['symbol'].nunique()}   "
              f"pool_scope: {dict(rdf['pool_scope'].value_counts())}   regime: {cur_regime}")

    print("\n--- NVDA / AMD historical spot-check ---")
    for s in ("NVDA", "AMD"):
        sub = inst[inst["symbol"] == s].sort_values("t", ascending=False).head(3)
        for _, r in sub.iterrows():
            res = "BROKE OUT" if r["broke"] else ("failed" if r["resolved"] else "unresolved")
            print(f"{s} {str(r['date'])[:10]} {r['pattern']:<14} {r['dir']:<4} "
                  f"trig={r['trigger']:.2f} stop={r['stop']:.2f} mm={r['target_mm']:.2f} "
                  f"size={r['size_atr']:.1f}ATR tight={r['tightness_atr']:.1f}ATR "
                  f"-> {res}"
                  + (f", tgt={'hit' if r['tgt'] else 'miss'}" if r["broke"] and r["tgt"] is not None else ""))
    print(f"\nruntime {time.time()-t0:.0f}s")
    return rows


if __name__ == "__main__":
    scan()
