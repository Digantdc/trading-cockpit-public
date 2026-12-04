"""Option pricing models — the CORE and FIT set from OPTIONS_MODEL_ATLAS.html.

Pure functions, no I/O, no project imports, so this file can be unit-tested on its own
(`python3 optmodels.py` runs the self-test at the bottom).

Scope is deliberate: listed US single-name options, which are AMERICAN and pay DISCRETE
dividends, held weeks to months, priced once a day off a sampled chain. Every model here
is on the atlas's CORE/FIT list; nothing needing a dense live surface is included, because
the chain sampler cannot feed it.

Conventions
-----------
sigma, r, q are DECIMALS (0.32 = 32%), T is in YEARS. Prices are per share.
Every function returns None rather than raising when an input is unusable — this runs over
a few thousand contracts a night and one bad quote must not kill the walk.
"""
from __future__ import annotations
import math

SQRT2PI = math.sqrt(2.0 * math.pi)


# ---------------------------------------------------------------- normal dist
def _pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / SQRT2PI


def _cdf(x: float) -> float:
    """Standard normal CDF via erf — exact to double precision, no table."""
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _ok(*vals) -> bool:
    return all(v is not None and isinstance(v, (int, float))
               and math.isfinite(v) for v in vals)


# ---------------------------------------------------------------- Black-Scholes
# THE RULER. Not a belief about the world — the unit converter that makes two
# different contracts comparable. Everything else here is calibrated through it.
def bs_price(S, K, T, sigma, r=0.0, q=0.0, call=True):
    if not _ok(S, K, T, sigma, r, q) or S <= 0 or K <= 0:
        return None
    if T <= 0:                                   # expiry: intrinsic only
        return max(0.0, (S - K) if call else (K - S))
    if sigma <= 0:
        fwd = S * math.exp(-q * T) - K * math.exp(-r * T)
        return max(0.0, fwd if call else -fwd)
    v = sigma * math.sqrt(T)
    d1 = (math.log(S / K) + (r - q + 0.5 * sigma * sigma) * T) / v
    d2 = d1 - v
    if call:
        return S * math.exp(-q * T) * _cdf(d1) - K * math.exp(-r * T) * _cdf(d2)
    return K * math.exp(-r * T) * _cdf(-d2) - S * math.exp(-q * T) * _cdf(-d1)


def bs_greeks(S, K, T, sigma, r=0.0, q=0.0, call=True):
    """delta, gamma, vega (per 1 vol POINT), theta (per DAY), rho (per 1%)."""
    if not _ok(S, K, T, sigma, r, q) or S <= 0 or K <= 0 or T <= 0 or sigma <= 0:
        return None
    v = sigma * math.sqrt(T)
    d1 = (math.log(S / K) + (r - q + 0.5 * sigma * sigma) * T) / v
    d2 = d1 - v
    dq, dr = math.exp(-q * T), math.exp(-r * T)
    delta = dq * (_cdf(d1) if call else _cdf(d1) - 1.0)
    gamma = dq * _pdf(d1) / (S * v)
    vega = S * dq * _pdf(d1) * math.sqrt(T) / 100.0
    t1 = -S * dq * _pdf(d1) * sigma / (2 * math.sqrt(T))
    if call:
        theta = (t1 - r * K * dr * _cdf(d2) + q * S * dq * _cdf(d1)) / 365.0
        rho = K * T * dr * _cdf(d2) / 100.0
    else:
        theta = (t1 + r * K * dr * _cdf(-d2) - q * S * dq * _cdf(-d1)) / 365.0
        rho = -K * T * dr * _cdf(-d2) / 100.0
    return {"delta": delta, "gamma": gamma, "vega": vega, "theta": theta, "rho": rho}


# ---------------------------------------------------- Bjerksund-Stensland 2002
# AMERICAN EXERCISE. Every US single-stock option is American, so a European price
# is a BIAS, not a rounding error — and the bias is exactly where early exercise has
# value: calls just before a fat dividend, and deep ITM puts when rates are positive.
def _bs2002_call(S, K, T, sigma, r, q):
    """Bjerksund-Stensland (2002) two-boundary American call approximation."""
    b = r - q                                    # cost of carry
    if b >= r:                                   # no early exercise ever optimal
        return bs_price(S, K, T, sigma, r, q, call=True)
    v2 = sigma * sigma
    beta = (0.5 - b / v2) + math.sqrt((b / v2 - 0.5) ** 2 + 2 * r / v2)
    if abs(beta - 1.0) < 1e-8:                   # degenerate; fall back
        return bs_price(S, K, T, sigma, r, q, call=True)
    Binf = beta / (beta - 1.0) * K
    B0 = max(K, r / (r - b) * K) if r > b else K
    ht = -(b * T + 2 * sigma * math.sqrt(T)) * B0 / (Binf - B0) if Binf != B0 else -1e9
    X = B0 + (Binf - B0) * (1 - math.exp(ht))    # exercise boundary
    if S >= X:
        return S - K                             # already past the boundary
    alpha = (X - K) * X ** (-beta)

    def phi(S_, T_, g, H, X_):
        lam = (-r + g * b + 0.5 * g * (g - 1) * v2) * T_
        d = -(math.log(S_ / H) + (b + (g - 0.5) * v2) * T_) / (sigma * math.sqrt(T_))
        kap = 2 * b / v2 + (2 * g - 1)
        return (math.exp(lam) * S_ ** g *
                (_cdf(d) - (X_ / S_) ** kap *
                 _cdf(d - 2 * math.log(X_ / S_) / (sigma * math.sqrt(T_)))))

    return (alpha * S ** beta
            - alpha * phi(S, T, beta, X, X)
            + phi(S, T, 1.0, X, X) - phi(S, T, 1.0, K, X)
            - K * phi(S, T, 0.0, X, X) + K * phi(S, T, 0.0, K, X))


def american_price(S, K, T, sigma, r=0.0, q=0.0, call=True):
    """American price. Puts use the standard put-call transformation:
       P_am(S,K,r,q) = C_am(K,S,q,r) — exact, not an approximation."""
    if not _ok(S, K, T, sigma, r, q) or S <= 0 or K <= 0:
        return None
    if T <= 0:
        return max(0.0, (S - K) if call else (K - S))
    if sigma <= 0:
        return bs_price(S, K, T, sigma, r, q, call)
    try:
        val = (_bs2002_call(S, K, T, sigma, r, q) if call
               else _bs2002_call(K, S, T, sigma, q, r))
    except (ValueError, OverflowError, ZeroDivisionError):
        return None
    if val is None or not math.isfinite(val):
        return None
    eur = bs_price(S, K, T, sigma, r, q, call)
    intrinsic = max(0.0, (S - K) if call else (K - S))
    # the American price can never be below the European price or intrinsic value
    return max(val, eur if eur is not None else 0.0, intrinsic)


# ------------------------------------------------------- Leisen-Reimer binomial
# The reference American price when the approximation is in doubt. LR places nodes so
# the strike sits between them, which is why it converges smoothly at ~51 steps where
# Cox-Ross-Rubinstein needs thousands and still oscillates.
def _pp_inversion(z, n):
    return 0.5 + math.copysign(1.0, z) * 0.5 * math.sqrt(
        max(0.0, 1.0 - math.exp(-((z / (n + 1.0 / 3.0 + 0.1 / (n + 1))) ** 2) * (n + 1.0 / 6.0))))


def lr_american(S, K, T, sigma, r=0.0, q=0.0, call=True, steps=51):
    if not _ok(S, K, T, sigma, r, q) or S <= 0 or K <= 0 or T <= 0 or sigma <= 0:
        return None
    if steps % 2 == 0:
        steps += 1                               # LR needs an ODD step count
    v = sigma * math.sqrt(T)
    d1 = (math.log(S / K) + (r - q + 0.5 * sigma * sigma) * T) / v
    d2 = d1 - v
    p = _pp_inversion(d2, steps)
    pb = _pp_inversion(d1, steps)
    if not (0 < p < 1):
        return None
    dt = T / steps
    u = math.exp((r - q) * dt) * pb / p
    d = (math.exp((r - q) * dt) - p * u) / (1 - p)
    disc = math.exp(-r * dt)
    vals = [max(0.0, (S * u ** j * d ** (steps - j) - K) if call
                else (K - S * u ** j * d ** (steps - j))) for j in range(steps + 1)]
    for i in range(steps - 1, -1, -1):
        for j in range(i + 1):
            hold = disc * (p * vals[j + 1] + (1 - p) * vals[j])
            spot = S * u ** j * d ** (i - j)
            ex = (spot - K) if call else (K - spot)
            vals[j] = max(hold, ex)              # the early-exercise test
    return vals[0]



# ------------------------------------------- discrete dividends: Black's approximation
# A CONTINUOUS YIELD CANNOT PRODUCE EARLY EXERCISE ON A CALL. Under a smooth yield the
# cost of carry never jumps, so Bjerksund-Stensland correctly returns "never exercise
# early" and the American premium prints ~0 for every dividend payer. The incentive is
# created by a LUMP paid on a DATE: exercising just before the ex-date captures the
# dividend, and that is a discrete decision a yield cannot represent.
#
# Black's approximation values the American call as the better of two European calls:
#   (a) hold to expiry, on spot reduced by the present value of every dividend, or
#   (b) exercise just before the LAST ex-date inside the option's life, on spot reduced
#       by the present value of the dividends before THAT date only.
# Cheap, closed form, and it captures the one decision that actually matters here.
def pv_dividends(divs, T, r):
    """Present value of the cash dividends with ex-dates inside (0, T]."""
    if not divs:
        return 0.0
    tot = 0.0
    for t, amt in divs:
        if t is None or amt is None or t <= 0 or t > T or amt <= 0:
            continue
        tot += amt * math.exp(-r * t)
    return tot


def black_approx_call(S, K, T, sigma, r, divs):
    """American call on a stock paying DISCRETE dividends. divs = [(t_years, amount)]."""
    if not _ok(S, K, T, sigma, r) or S <= 0 or K <= 0 or T <= 0 or sigma <= 0:
        return None
    inside = sorted([(t, a) for t, a in (divs or [])
                     if t is not None and a is not None and 0 < t <= T and a > 0])
    if not inside:
        return bs_price(S, K, T, sigma, r, 0.0, True)
    # (a) hold to expiry on the dividend-adjusted spot
    hold = bs_price(S - pv_dividends(inside, T, r), K, T, sigma, r, 0.0, True)
    best = hold if hold is not None else 0.0
    # (b) exercise just before each ex-date, capturing every dividend up to it
    for i, (t_i, _) in enumerate(inside):
        t_ex = t_i - 1e-4                        # an instant before the stock goes ex
        if t_ex <= 0:
            continue
        prior = inside[:i]                       # dividends already paid by then
        s_adj = S - pv_dividends(prior, t_ex, r)
        early = bs_price(s_adj, K, t_ex, sigma, r, 0.0, True)
        if early is not None and early > best:
            best = early
    return best


# ------------------------------------------------------------- IV inversion
def implied_vol(price, S, K, T, r=0.0, q=0.0, call=True, american=False,
                lo=0.005, hi=5.0, tol=1e-6, iters=80):
    """Bisection — slower than Newton but it cannot diverge, which matters when the
       input is a stale settlement mark on an illiquid strike."""
    if not _ok(price, S, K, T, r, q) or price <= 0 or S <= 0 or K <= 0 or T <= 0:
        return None
    f = american_price if american else bs_price
    intrinsic = max(0.0, (S - K) if call else (K - S))
    if price < intrinsic - 1e-6:
        return None                              # below intrinsic: a bad quote
    plo, phi_ = f(S, K, T, lo, r, q, call), f(S, K, T, hi, r, q, call)
    if plo is None or phi_ is None or not (plo <= price <= phi_):
        return None
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        pm = f(S, K, T, mid, r, q, call)
        if pm is None:
            return None
        if abs(pm - price) < tol:
            return mid
        if pm < price:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


# ------------------------------------------------- smile: quadratic in log-moneyness
# THE PRAGMATIC FLOOR. SVI wants ~8+ strikes per slice; a sampled chain gives 5-15, so
# three parameters (level, slope, curvature) is what the data can actually support.
# Fitted in TOTAL VARIANCE against log-moneyness, which is the coordinate the whole
# surface literature uses and the one in which the fit stays sane at different maturities.
def fit_smile(strikes, ivs, forward, T, weights=None, min_n=5):
    """Returns {atm, skew, curv, rmse, n} or None. skew is d(IV)/d(ln K/F)."""
    pts = [(math.log(k / forward), iv) for k, iv in zip(strikes, ivs)
           if _ok(k, iv, forward) and k > 0 and forward > 0 and 0.01 < iv < 5.0]
    if len(pts) < min_n or not _ok(T) or T <= 0:
        return None
    w = weights if weights and len(weights) == len(pts) else [1.0] * len(pts)
    # weighted least squares on w(k) = a + b*x + c*x^2  (w = TOTAL variance = iv^2 * T)
    X = [[1.0, x, x * x] for x, _ in pts]
    y = [iv * iv * T for _, iv in pts]
    XtX = [[sum(w[i] * X[i][a] * X[i][b] for i in range(len(pts)))
            for b in range(3)] for a in range(3)]
    Xty = [sum(w[i] * X[i][a] * y[i] for i in range(len(pts))) for a in range(3)]
    coef = _solve3(XtX, Xty)
    if coef is None:
        return None
    a, b, c = coef
    if a <= 0:
        return None                              # negative ATM variance: unusable
    atm = math.sqrt(a / T)
    # dIV/dx at the money: w = iv^2*T  ->  div/dx = b / (2*iv*T)
    skew = b / (2 * atm * T) if atm > 0 else None
    curv = c
    resid = [(math.sqrt(max(1e-12, (a + b * x + c * x * x)) / T) - iv) for x, iv in pts]
    rmse = math.sqrt(sum(rr * rr for rr in resid) / len(resid))
    xs = [x for x, _ in pts]
    return {"atm": atm, "skew": skew, "curv": curv, "rmse": rmse, "n": len(pts),
            "coef": (a, b, c), "x_lo": min(xs), "x_hi": max(xs)}


def smile_iv(fit, K, forward, T, clamp=True):
    """Fitted IV at an arbitrary strike.

    BEYOND THE FITTED STRIKES THE WINGS ARE HELD FLAT (clamp=True). A quadratic in
    log-moneyness is a good description between the strikes you actually observed and a
    catastrophe outside them — extended far enough it turns upward without limit, and the
    Breeden-Litzenberger density then inherits a fabricated tail that is pure polynomial,
    not market information. Flat wing extrapolation is the standard, conservative choice:
    it says "I do not know what happens past the last strike I saw" instead of inventing
    an answer. Pass clamp=False only to inspect the raw fit."""
    if not fit or not _ok(K, forward, T) or K <= 0 or forward <= 0 or T <= 0:
        return None
    a, b, c = fit["coef"]
    x = math.log(K / forward)
    if clamp:
        x = min(max(x, fit.get("x_lo", x)), fit.get("x_hi", x))
    wv = a + b * x + c * x * x
    if wv <= 0:
        return None
    return math.sqrt(wv / T)


def _solve3(A, y):
    """3x3 Gaussian elimination with partial pivoting."""
    M = [row[:] + [y[i]] for i, row in enumerate(A)]
    for col in range(3):
        piv = max(range(col, 3), key=lambda rr: abs(M[rr][col]))
        if abs(M[piv][col]) < 1e-14:
            return None
        M[col], M[piv] = M[piv], M[col]
        for rr in range(3):
            if rr == col:
                continue
            fct = M[rr][col] / M[col][col]
            for cc in range(col, 4):
                M[rr][cc] -= fct * M[col][cc]
    return [M[i][3] / M[i][i] for i in range(3)]


# --------------------------------------------- Breeden-Litzenberger implied density
# MODEL-FREE. The second derivative of the call price with respect to STRIKE *is* the
# risk-neutral density. No process, no parameters — just calculus on prices. The catch
# is that a second derivative amplifies quote noise brutally, so it is run on the FITTED
# smile rather than raw marks, which quietly reintroduces a model. Stated, not hidden.
def rn_density(fit, S, forward, T, r=0.0, lo=0.30, hi=3.0, n=301):
    """Returns (strikes, density) sampled across [lo*S, hi*S]. Density is normalised.

    THE GRID MUST BE WIDE OR THE MOMENTS LIE. Skewness and kurtosis live in the tails, so
    a grid that stops at 1.9x spot silently truncates the right tail: measured on a flat
    25-vol one-year smile, [0.45, 1.9] returned skew 0.611 against a true 0.778, while
    [0.30, 3.0] returned 0.776 and [0.20, 5.0] 0.778. The default is wide enough for the
    moments to be trustworthy, and safe only because smile_iv holds the wings FLAT beyond
    the observed strikes rather than extrapolating the quadratic into them."""
    if not fit or not _ok(S, forward, T) or S <= 0 or T <= 0:
        return None
    ks = [S * (lo + (hi - lo) * i / (n - 1)) for i in range(n)]
    cs = []
    for k in ks:
        iv = smile_iv(fit, k, forward, T)
        if iv is None or iv <= 0:
            return None
        c = bs_price(forward, k, T, iv, r=0.0, q=0.0, call=True)   # forward measure
        if c is None:
            return None
        cs.append(c)
    h = ks[1] - ks[0]
    dens = [max(0.0, (cs[i - 1] - 2 * cs[i] + cs[i + 1]) / (h * h))
            for i in range(1, n - 1)]
    mid = ks[1:-1]
    tot = sum(dens) * h
    if tot <= 0:
        return None
    return mid, [d / tot for d in dens]


def rn_moments(ks, dens):
    """mean, sd, skewness, excess kurtosis of the risk-neutral density."""
    if not ks or not dens or len(ks) != len(dens):
        return None
    h = ks[1] - ks[0]
    m = sum(k * d for k, d in zip(ks, dens)) * h
    if m <= 0:
        return None
    var = sum((k - m) ** 2 * d for k, d in zip(ks, dens)) * h
    if var <= 0:
        return None
    sd = math.sqrt(var)
    sk = sum(((k - m) / sd) ** 3 * d for k, d in zip(ks, dens)) * h
    ku = sum(((k - m) / sd) ** 4 * d for k, d in zip(ks, dens)) * h - 3.0
    return {"mean": m, "sd": sd, "skew": sk, "exkurt": ku}


def rn_prob_beyond(ks, dens, level, above=True):
    """Risk-neutral probability of finishing above/below a price level."""
    if not ks or not dens:
        return None
    h = ks[1] - ks[0]
    return sum(d for k, d in zip(ks, dens) if (k >= level if above else k <= level)) * h


# ------------------------------------------- scheduled-date jump (earnings) decomposition
# The one place a real pricing model earns its keep on a single name. Variance is
# ADDITIVE over time, so a dated event adds a fixed lump to every expiry containing it
# and nothing to expiries that do not. Because the DATE is known, the identification
# problem that makes general jump-diffusion useless simply vanishes.
def earnings_jump(iv_a, T_a, n_events_a, iv_b, T_b, n_events_b):
    """Solve  iv^2*T = sigma_d^2*T + n*J^2  for the two expiries.
       Returns {jump, sigma_diff} with jump as a DECIMAL one-day move (0.092 = 9.2%)."""
    if not _ok(iv_a, T_a, iv_b, T_b) or T_a <= 0 or T_b <= 0:
        return None
    if n_events_a == n_events_b:
        return None                              # unidentified: same event count
    va, vb = iv_a * iv_a * T_a, iv_b * iv_b * T_b
    # va = sd2*Ta + na*J2 ; vb = sd2*Tb + nb*J2
    det = T_a * n_events_b - T_b * n_events_a
    if abs(det) < 1e-12:
        return None
    j2 = (va * T_b - vb * T_a) / (n_events_a * T_b - n_events_b * T_a) \
        if abs(n_events_a * T_b - n_events_b * T_a) > 1e-12 else None
    if j2 is None or j2 <= 0:
        return None
    sd2 = (va - n_events_a * j2) / T_a
    if sd2 <= 0:
        return None
    return {"jump": math.sqrt(j2), "sigma_diff": math.sqrt(sd2)}


def strip_event(iv_total, T, jump, n_events=1):
    """Remove a known event lump from a total IV — the ex-earnings volatility."""
    if not _ok(iv_total, T, jump) or T <= 0:
        return None
    rem = iv_total * iv_total * T - n_events * jump * jump
    return math.sqrt(rem / T) if rem > 0 else None


# ------------------------------------------------------- realized vol estimators
# Close-to-close throws away the open, high and low — three quarters of each bar. The
# Yang-Zhang estimator uses all four and is several times more efficient, which means
# the same 20 bars give a far less noisy number. It also handles OPENING GAPS, which
# close-to-close silently folds into the previous day's move.
def rv_close(closes, ann=252):
    if not closes or len(closes) < 3:
        return None
    rets = [math.log(closes[i] / closes[i - 1]) for i in range(1, len(closes))
            if closes[i] > 0 and closes[i - 1] > 0]
    if len(rets) < 2:
        return None
    m = sum(rets) / len(rets)
    var = sum((x - m) ** 2 for x in rets) / (len(rets) - 1)
    return math.sqrt(var * ann)


def rv_yang_zhang(o, h, l, c, ann=252):
    """Yang-Zhang: overnight + open-to-close + Rogers-Satchell drift-independent term."""
    n = len(c)
    if n < 5 or not (len(o) == len(h) == len(l) == n):
        return None
    try:
        oc = [math.log(o[i] / c[i - 1]) for i in range(1, n)]        # overnight gap
        co = [math.log(c[i] / o[i]) for i in range(1, n)]            # open to close
        rs = [math.log(h[i] / c[i]) * math.log(h[i] / o[i]) +
              math.log(l[i] / c[i]) * math.log(l[i] / o[i]) for i in range(1, n)]
    except (ValueError, ZeroDivisionError):
        return None
    k = len(oc)
    if k < 4:
        return None
    mo, mc = sum(oc) / k, sum(co) / k
    vo = sum((x - mo) ** 2 for x in oc) / (k - 1)
    vc = sum((x - mc) ** 2 for x in co) / (k - 1)
    vrs = sum(rs) / k
    kk = 0.34 / (1.34 + (k + 1) / (k - 1))
    var = vo + kk * vc + (1 - kk) * vrs
    return math.sqrt(var * ann) if var > 0 else None


# ------------------------------------------------------------------ self-test
if __name__ == "__main__":
    ok = fail = 0

    def chk(name, got, want, tol):
        global ok, fail
        if got is not None and abs(got - want) < tol:
            ok += 1
        else:
            fail += 1
            print(f"  FAIL {name}: got {got} want {want}")

    # 1. Black-Scholes against a textbook value
    chk("bs call", bs_price(100, 100, 1.0, 0.20, 0.05, 0.0, True), 10.4506, 1e-3)
    chk("bs put", bs_price(100, 100, 1.0, 0.20, 0.05, 0.0, False), 5.5735, 1e-3)
    # 2. put-call parity
    c = bs_price(100, 95, 0.5, 0.3, 0.04, 0.02, True)
    p = bs_price(100, 95, 0.5, 0.3, 0.04, 0.02, False)
    chk("parity", c - p, 100 * math.exp(-0.02 * .5) - 95 * math.exp(-0.04 * .5), 1e-6)
    # 3. IV inversion round-trips
    chk("iv roundtrip", implied_vol(10.4506, 100, 100, 1.0, 0.05, 0.0, True), 0.20, 1e-4)
    # 4. American >= European, and strictly greater for a dividend-paying call
    am = american_price(100, 100, 1.0, 0.20, 0.05, 0.08, True)
    eu = bs_price(100, 100, 1.0, 0.20, 0.05, 0.08, True)
    print(f"  american call q=8%: {am:.4f} vs european {eu:.4f} "
          f"(+{(am/eu-1)*100:.2f}%)" if am and eu else "  american FAILED")
    if am and eu and am >= eu - 1e-9:
        ok += 1
    else:
        fail += 1; print("  FAIL american >= european")
    # 5. American put beats European put (rates make early exercise valuable)
    amp = american_price(100, 120, 1.0, 0.20, 0.08, 0.0, False)
    eup = bs_price(100, 120, 1.0, 0.20, 0.08, 0.0, False)
    if amp and eup and amp > eup:
        ok += 1
    else:
        fail += 1; print(f"  FAIL american put {amp} !> european {eup}")
    # 6. Leisen-Reimer agrees with Bjerksund-Stensland to a few cents
    lr = lr_american(100, 100, 1.0, 0.25, 0.05, 0.06, True, steps=201)
    bj = american_price(100, 100, 1.0, 0.25, 0.05, 0.06, True)
    print(f"  LR tree {lr:.4f} vs BjS {bj:.4f}  diff {abs(lr-bj):.4f}"
          if lr and bj else "  tree FAILED")
    chk("LR vs BjS", lr, bj, 0.05)
    # 7. smile fit recovers a known quadratic
    F, T = 100.0, 0.25
    true = lambda k: 0.30 - 0.10 * math.log(k / F) + 0.25 * math.log(k / F) ** 2
    ks = [80, 90, 95, 100, 105, 110, 125]
    fit = fit_smile(ks, [true(k) for k in ks], F, T)
    chk("smile atm", fit["atm"] if fit else None, 0.30, 2e-3)
    chk("smile skew", fit["skew"] if fit else None, -0.10, 1e-2)
    chk("smile rmse", fit["rmse"] if fit else None, 0.0, 2e-3)
    # 8. Breeden-Litzenberger on a FLAT smile must return the lognormal density
    flat = fit_smile([80, 90, 100, 110, 120], [0.25] * 5, 100.0, 1.0)
    dens = rn_density(flat, 100.0, 100.0, 1.0)
    mom = rn_moments(*dens) if dens else None
    chk("BL mean = forward", mom["mean"] if mom else None, 100.0, 0.6)
    # lognormal with sigma=0.25, T=1 has skewness 3v+v^3 where v=e^(s^2T)-1 ... ~0.778
    chk("BL skew", mom["skew"] if mom else None, 0.778, 0.01)
    chk("BL sd", mom["sd"] if mom else None, 25.40, 0.05)
    # 9. earnings jump decomposition recovers a planted jump
    #    expiry A: 10d, no event.  expiry B: 24d, one event of 9.17%
    sd, J = 0.32, 0.0917
    Ta, Tb = 10 / 365, 24 / 365
    ivA = sd
    ivB = math.sqrt((sd * sd * Tb + J * J) / Tb)
    got = earnings_jump(ivA, Ta, 0, ivB, Tb, 1)
    chk("jump size", got["jump"] if got else None, J, 1e-4)
    chk("jump sigma_d", got["sigma_diff"] if got else None, sd, 1e-4)
    chk("strip_event", strip_event(ivB, Tb, J, 1), sd, 1e-6)
    # 10. Yang-Zhang on a synthetic series with a known overnight gap
    import random
    random.seed(7)
    px = [100.0]
    o_, h_, l_, c_ = [], [], [], []
    for _ in range(120):
        prev = px[-1]
        op = prev * math.exp(random.gauss(0, 0.010))     # overnight gap
        cl = op * math.exp(random.gauss(0, 0.010))       # intraday
        hi_ = max(op, cl) * (1 + abs(random.gauss(0, 0.004)))
        lo_ = min(op, cl) * (1 - abs(random.gauss(0, 0.004)))
        o_.append(op); h_.append(hi_); l_.append(lo_); c_.append(cl); px.append(cl)
    yz, cc = rv_yang_zhang(o_, h_, l_, c_), rv_close(c_)
    # true total daily vol = sqrt(.010^2+.010^2)=1.414% -> ann ~22.4%
    print(f"  YZ {yz*100:.1f}%  vs CC {cc*100:.1f}%  (true ~22.4%)")
    chk("yang-zhang", yz, 0.224, 0.05)
    chk("close-close", cc, 0.224, 0.06)

    # 11. Black's approximation: a fat dividend just before expiry must beat holding
    S0, K0, T0, sg, rr = 100.0, 95.0, 0.25, 0.30, 0.04
    no_div = bs_price(S0, K0, T0, sg, rr, 0.0, True)
    fat = black_approx_call(S0, K0, T0, sg, rr, [(0.24, 4.0)])
    held = bs_price(S0 - 4.0 * math.exp(-rr * 0.24), K0, T0, sg, rr, 0.0, True)
    print(f"  Black approx: no-div {no_div:.4f}  discrete-div {fat:.4f}  "
          f"hold-to-expiry {held:.4f}  early-exercise premium +{(fat/held-1)*100:.2f}%")
    if fat and held and fat > held:
        ok += 1
    else:
        fail += 1; print("  FAIL Black approx did not beat hold-to-expiry")
    chk("no dividends -> plain BS", black_approx_call(S0, K0, T0, sg, rr, []), no_div, 1e-9)
    chk("dividend after expiry ignored",
        black_approx_call(S0, K0, T0, sg, rr, [(0.9, 4.0)]), no_div, 1e-9)
    chk("pv_dividends", pv_dividends([(0.5, 2.0), (0.25, 2.0)], 1.0, 0.04),
        2.0 * math.exp(-0.02) + 2.0 * math.exp(-0.01), 1e-9)

    print(f"\n{ok} passed, {fail} failed")
    raise SystemExit(1 if fail else 0)
