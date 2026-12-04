#!/usr/bin/env python3
"""forward_record.py -- one forward-record scorer for every list-publishing model (lane D1, 2026-10-13).

Each model that publishes a dated list used to be scored by its own script, each with its own entry price, horizon
and benchmark, and every Hub number carried a naive standard error although daily lists held for h sessions
overlap. This module scores all of them with ONE rule and writes web/data/forward_record.json. It reads local
stores only (data/ohlcv.parquet, data/benchmarks.parquet, the local-index stores) and never fetches.

THE RULE (identical for every model)
  vintage    one dated list as published; its date is the model's own stamp (as_of / pick_date)
  list       every persisted pick. A whole-universe screen (more than SCREEN_PICKS names: M-021 persists ~2,200
             screen-passing names a day) is replaced by its core basket, the top-K list the model publishes;
             the screen itself is kept as the `alt` block
  entry      the pick's close on the signal date, on its own market's session calendar (the last session at or
             before the stamp, so a Saturday run enters at Friday's close); the panel's split-adjusted close,
             never a persisted price (a persisted entry does not follow a later split)
  exit       the close h sessions after entry on the same calendar (h = the card's horizon_sessions); the name's
             last close at or before that session when it has no bar that day; no bar after entry -> unpriced
  benchmark  SPY (benchmarks.parquet) for US names; the market's local index for non-US names (macro_history /
             xasset_history; unpriced when none is on disk); `vs_spy` repeats the record against SPY for every
             name over the same two dates (the Hub's convention)
  vintage    mean over its priced picks of (return - benchmark), in pp; beat = that mean > 0
  across     equal weight per matured vintage: mean; naive s.e. = sd / sqrt(n); Newey-West s.e. (Bartlett)
             with L = ceil(h / step) - 1 lags, step = the modal number of sessions between consecutive vintages,
             so L = h - 1 for a daily list; NW needs n >= L + 3 vintages (else null, with the reason)
  matured    every market in the vintage has traded h sessions past its entry session

PARITY. `parity` (and --check) reproduces the Hub's printed numbers under the Hub's OWN rules, read from the
same files, and puts this module's number beside them:
  * engine rule (model-risk-platform/pipeline/engine_models.py perf_std.live): persisted entry_close, whole
    persisted list, SPY for every name, per-vintage mean_ret and spy_ret rounded to 4 dp before the subtraction,
    NW only when n >= L + 3 and only when larger than the naive s.e. -> M-021, M-022, M-023 (and M-011's live block);
  * Picks scoreboard rule (engine_picks.py + engine_ibd.score_entry): the 10-session cooldown dedupe, entry at the
    first close ON OR AFTER the pick date, W1 = 5 sessions on the union calendar of every pick's bars, alpha vs
    SPY (IBD-store SPY extended by benchmarks.parquet), per-pick median and hit rate -> M-011's W1 headline.

    python3 pipeline/forward_record.py               # score, write web/data/forward_record.json (only if changed)
    python3 pipeline/forward_record.py --check       # also print the parity table and the s.e. table
    python3 pipeline/forward_record.py --dry         # score and print, write nothing
    options: --as-of YYYY-MM-DD (cap every price series), --out PATH
"""
import argparse, glob, json, math, os, sys, time
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pyarrow.parquet as pq

HERE = os.path.dirname(os.path.abspath(__file__))
DASH = os.path.dirname(HERE)
DATA = os.path.join(DASH, "data")
WEB = os.path.join(DASH, "web", "data")
PROJECTS = os.environ.get("MRM_PROJECTS_ROOT") or os.path.dirname(DASH)
MRM = os.path.join(PROJECTS, "model-risk-platform")

OUT = os.path.join(WEB, "forward_record.json")
OHLCV = os.path.join(DATA, "ohlcv.parquet")
BENCH = os.path.join(DATA, "benchmarks.parquet")
UNIVERSE = os.path.join(DATA, "universe.csv")
MACRO_HIST = os.path.join(DATA, "macro_history.parquet")
XASSET_HIST = os.path.join(DATA, "xasset_history.parquet")
HISTORY = os.path.join(DATA, "model_outputs.json")          # the engine's persisted vintages (read-only here)
PICKS_LOG = os.path.join(DATA, "picks_log.json")            # M-011 Daily Picks log
IBD_STORE = os.path.join(DATA, "ibd_ohlcv.parquet")         # IBKR store the Picks scoreboard prefers when current
M022_GLOBAL = os.path.join(PROJECTS, "swing-excess-ranker", "results", "global", "picks_log.jsonl")
REGISTRY = os.path.join(MRM, "pipeline", "models_registry.json")
CARDS_FEED = os.path.join(WEB, "mrm_cards.json")            # parity targets (Hub std.live)
PICKS_FEED = os.path.join(WEB, "picks.json")                # parity target (Picks scoreboard)

SCHEMA = 1
SCREEN_PICKS = 500        # = engine_models.TRACK_SCREEN_PICKS: a persisted list longer than this is a screen
FLOOR_PAD_DAYS = 45       # the panel starts this many calendar days before the earliest vintage
ENTRY_PAD = 5             # sessions a missing signal-date close may be carried from
COOLDOWN = 10             # engine_picks.MARKETS[*]["cooldown"]
IBD_MIN_BARS = 300        # engine_ibd.MIN_BARS
LOG_MARKET = {"US": "US", "IN": "India"}                    # picks_log market codes -> universe.csv region
# local index per non-US market, first store that has it wins (all 21 are in macro_history.parquet, 2026-10)
LOCAL_INDEX = {"India": "NSE:NIFTY", "Korea": "KRX:KOSPI", "Japan": "TVC:NI225", "Hong Kong": "HSI:HSI",
               "China": "SSE:000300", "Taiwan": "TWSE:TAIEX", "Singapore": "TVC:STI", "Australia": "ASX:XJO",
               "Canada": "TSX:TSX", "UK": "FTSE:UKX", "Germany": "XETR:DAX", "France": "EURONEXT:PX1",
               "Italy": "INDEX:FTSEMIB", "Spain": "BME:IBC", "Switzerland": "SIX:SMI", "Sweden": "OMXSTO:OMXS30",
               "Norway": "OSL:OBX", "Denmark": "OMXCOP:OMXC25", "Finland": "OMXHEX:OMXH25", "Poland": "GPW:WIG20",
               "Netherlands": "EURONEXT:AEX"}
# what each list-publishing model's Hub/own numbers are, and what the forward record does NOT measure
CAVEAT = {
    "M-005": "underlying close-to-close vs SPY; the model's claim is the option structure's P&L at expiry "
             "(data/options_picks_log.json), which this record does not price",
    "M-007": "a pricing model: the underlying's move vs SPY is not its claim (wing-price error is)",
    "M-008": "descriptive strategy board: the underlying's move vs SPY is not its claim (structure P&L is)",
    "M-023": "declared basis is close->open vs the equal-weight universe; scored here close->close at h = 1 vs SPY",
    "M-024": "declared benchmark is all liquid US names equal-weight; scored here vs SPY",
}
# the brief's per-model keys, present (empty) on a model that cannot be scored yet
EMPTY_RECORD = {"benchmark": None, "n_vintages": 0, "n_vintages_total": 0, "n_picks": 0, "excess_mean_pp": None,
                "se_naive": None, "se_nw": None, "nw_lag": None, "beat_rate": None, "by_vintage": [], "unpriced_n": 0}


# ------------------------------------------------------------------ small helpers
def _load(path):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:                                       # noqa: BLE001 -- a missing source is reported, not fatal
        return None


def _d(v):
    """A date stamp ("2026-10-06", "2026-10-06T20:35:05+00:00", Timestamp) as numpy datetime64[D]."""
    return np.datetime64(str(v)[:10], "D")


def _r(v, nd=2):
    return None if v is None or not np.isfinite(v) else round(float(v), nd) + 0.0


def nw_se(xs, lag):
    """Newey-West (Bartlett) s.e. of the mean of xs (date order) with `lag` lags: gamma_j = (1/n) sum_{t>j}
    (x_t - m)(x_{t-j} - m); lrv = gamma_0 + 2 sum_{j<=lag} (1 - j/(lag+1)) gamma_j; se = sqrt(lrv / n).
    The engine's _nw_se, same arithmetic. None when lrv <= 0."""
    n = len(xs)
    m = sum(xs) / n
    d = [x - m for x in xs]
    gam = lambda j: sum(d[t] * d[t - j] for t in range(j, n)) / n
    lrv = gam(0) + 2 * sum((1 - j / (lag + 1)) * gam(j) for j in range(1, lag + 1))
    return math.sqrt(lrv / n) if lrv > 0 else None


def naive_se(xs):
    return float(np.std(xs, ddof=1)) / math.sqrt(len(xs)) if len(xs) >= 2 else None


def modal(gaps):
    """Most common positive gap; a tie goes to the smallest. None when there is none."""
    g = [x for x in gaps if x > 0]
    if not g:
        return None
    top = max(g.count(x) for x in set(g))
    return min(x for x in set(g) if g.count(x) == top)


_HOL = {}


def us_holidays():
    """NYSE full-day holidays from pandas rules (the engine's _us_holidays): only for maturity estimates."""
    if "h" not in _HOL:
        from pandas.tseries.holiday import (AbstractHolidayCalendar, Holiday, nearest_workday, sunday_to_monday,
                                            USMartinLutherKingJr, USPresidentsDay, GoodFriday, USMemorialDay,
                                            USLaborDay, USThanksgivingDay)

        class _NYSE(AbstractHolidayCalendar):
            rules = [Holiday("NewYear", month=1, day=1, observance=sunday_to_monday), USMartinLutherKingJr,
                     USPresidentsDay, GoodFriday, USMemorialDay,
                     Holiday("Juneteenth", month=6, day=19, start_date="2022-01-01", observance=nearest_workday),
                     Holiday("July4", month=7, day=4, observance=nearest_workday), USLaborDay, USThanksgivingDay,
                     Holiday("Christmas", month=12, day=25, observance=nearest_workday)]
        _HOL["h"] = _NYSE().holidays("2015-01-01", "2040-12-31").values.astype("datetime64[D]")
    return _HOL["h"]


def est_matures(cal, i0, h, market):
    """Date of session i0 + h when the calendar does not reach it yet (business days past its last session)."""
    left = h - (len(cal) - 1 - i0)
    hol = us_holidays() if market in ("US", None) else np.array([], dtype="datetime64[D]")
    return str(np.busday_offset(cal[-1], left, roll="forward", holidays=hol))


# ------------------------------------------------------------------ prices
class Bars:
    """Closes on a dates x symbols grid (universe.csv names), one session calendar per market (the dates on which
    any of its names closed -- the engine's rule), SPY and the local indices, all capped at `cap`.
    `raw` keeps every (symbol, date, close) row (all parquet names) for the Picks-scoreboard replica."""

    def __init__(self, long, region, spy, local=None, raw=None):
        long = long.dropna(subset=["close"])
        long = long[long["symbol"].isin(set(region))]
        d = long["date"].to_numpy().astype("datetime64[D]")
        self.dates, di = np.unique(d, return_inverse=True)
        codes, syms = pd.factorize(long["symbol"], sort=False)
        self.syms = np.asarray(syms, dtype=object)
        self.col = {s: i for i, s in enumerate(self.syms)}
        self.W = np.full((len(self.dates), len(self.syms)), np.nan)
        self.W[di, codes] = long["close"].to_numpy(dtype=float)
        self.region = {s: r for s, r in region.items() if isinstance(r, str) and r}
        regs = np.array([self.region.get(s) for s in self.syms], dtype=object)
        ok = ~np.isnan(self.W)
        self.cal = {}
        for m in sorted({r for r in regs if r is not None}):
            self.cal[m] = self.dates[ok[:, np.flatnonzero(regs == m)].any(axis=1)]
        self.cal[None] = self.dates
        self.row = {d: i for i, d in enumerate(self.dates)}
        spy = spy.dropna().sort_index()
        self.spy = (spy.index.values.astype("datetime64[D]"), spy.to_numpy(dtype=float))
        self.local = {m: (s.dropna().sort_index().index.values.astype("datetime64[D]"),
                          s.dropna().sort_index().to_numpy(dtype=float)) for m, s in (local or {}).items()}
        self.local_sym = {}
        self.raw = raw if raw is not None else long
        self.asof = str(self.cal.get("US", self.dates)[-1]) if len(self.dates) else None

    @classmethod
    def load(cls, floor, cap=None):
        uni = pd.read_csv(UNIVERSE, usecols=["symbol", "region"], dtype=str).dropna(subset=["symbol"])
        uni = uni.drop_duplicates("symbol")
        filt = [("date", ">=", pd.Timestamp(floor))] + ([("date", "<=", pd.Timestamp(cap))] if cap else [])
        raw = pq.read_table(OHLCV, columns=["symbol", "date", "close"], filters=filt).to_pandas()
        b = pd.read_parquet(BENCH, columns=["symbol", "date", "close"])
        spy = b[b.symbol == "SPY"].set_index("date")["close"]
        if cap:
            spy = spy[spy.index <= pd.Timestamp(cap)]
        local, local_sym = load_local_indices(cap)
        bars = cls(raw, dict(zip(uni.symbol, uni.region)), spy, local, raw=raw)
        bars.local_sym = local_sym
        return bars

    def bench(self, market, d0, d1, which="home"):
        """Benchmark return between two session dates: SPY (US names, or which='spy'), else the market's local
        index; None when the series has no close at or before either date."""
        if which == "spy" or market == "US":
            ser = self.spy
        else:
            ser = self.local.get(market)
            if ser is None:
                return None
        i0 = np.searchsorted(ser[0], d0, side="right") - 1
        i1 = np.searchsorted(ser[0], d1, side="right") - 1
        if i0 < 0 or i1 < 0:
            return None
        return float(ser[1][i1] / ser[1][i0] - 1)


def load_local_indices(cap=None):
    """{market: close Series} from macro_history.parquet, then xasset_history.parquet (final bars) for any gap."""
    out, used = {}, {}
    try:
        mh = pd.read_parquet(MACRO_HIST, columns=["date", "symbol", "close"])
        mh = mh[mh.symbol.isin(set(LOCAL_INDEX.values()))]
    except Exception:                                       # noqa: BLE001
        mh = pd.DataFrame(columns=["date", "symbol", "close"])
    xh = None
    for m, s in LOCAL_INDEX.items():
        ser = mh[mh.symbol == s].set_index("date")["close"]
        src = "macro_history.parquet"
        if not len(ser):
            if xh is None:
                try:
                    xh = pd.read_parquet(XASSET_HIST, columns=["symbol", "session_date", "close", "final"])
                    xh = xh[xh.symbol.isin(set(LOCAL_INDEX.values())) & xh.final.astype(bool)]
                except Exception:                           # noqa: BLE001
                    xh = pd.DataFrame(columns=["symbol", "session_date", "close", "final"])
            ser = xh[xh.symbol == s].set_index("session_date")["close"]
            src = "xasset_history.parquet"
        if len(ser):
            ser.index = pd.to_datetime(ser.index)
            ser = ser[~ser.index.duplicated(keep="last")].sort_index()
            if cap:
                ser = ser[ser.index <= pd.Timestamp(cap)]
            out[m], used[m] = ser, f"{s} ({src})"
    return out, used


# ------------------------------------------------------------------ the forward record's own rule
def score_vintage(bars, stamp, picks, h, which="home"):
    """One vintage under THE RULE. -> {date, matured, matures, rows, unpriced}; rows only when matured.
    which = "home" (SPY for US names, local index otherwise) or "spy" (SPY for every name)."""
    d = _d(stamp)
    rows, unpriced, pend, placed = [], [], [], 0
    staged = []
    for p in picks:
        sym = p["symbol"]
        m = p.get("market") or bars.region.get(sym)
        c = bars.col.get(sym)
        if c is None or m not in bars.cal:
            unpriced.append((sym, "no bars in the panel"))
            continue
        cal = bars.cal[m]
        i0 = int(np.searchsorted(cal, d, side="right")) - 1
        if i0 < 0:
            unpriced.append((sym, "stamp predates the panel"))
            continue
        placed += 1
        if i0 + h >= len(cal):
            pend.append(est_matures(cal, i0, h, m))
            continue
        staged.append((sym, m, c, cal, i0))
    if pend or not placed:
        return {"date": str(d), "matured": False if pend else None, "matures": min(pend) if pend else None,
                "rows": [], "unpriced": unpriced}
    for sym, m, c, cal, i0 in staged:
        lo = max(0, i0 - ENTRY_PAD)
        px = bars.W[[bars.row[x] for x in cal[lo:i0 + h + 1]], c]
        e = i0 - lo                                            # position of the entry session in px
        pre = np.flatnonzero(np.isfinite(px[:e + 1]))
        post = np.flatnonzero(np.isfinite(px[e + 1:]))
        if not len(pre):
            unpriced.append((sym, "no close at the signal date"))
            continue
        if not len(post):
            unpriced.append((sym, "no close after entry"))
            continue
        entry, k = px[pre[-1]], e + 1 + post[-1]
        ret = float(px[k] / entry - 1)
        d0, d1 = cal[i0], cal[i0 + h]
        b = bars.bench(m, d0, d1, which)
        if b is None:
            unpriced.append((sym, f"no benchmark for {m}"))
            continue
        rows.append({"symbol": sym, "market": m, "ret": ret, "bench": b, "x": ret - b,
                     "stale_exit": bool(k != len(px) - 1)})
    return {"date": str(d), "matured": True, "matures": None, "rows": rows, "unpriced": unpriced}


def vintage_line(v):
    """by_vintage row: {date, n, excess_pp, beat} (+ hit, unpriced)."""
    xs = [r["x"] for r in v["rows"]]
    x = 100 * float(np.mean(xs))
    return {"date": v["date"], "n": len(xs), "excess_pp": _r(x), "beat": bool(x > 0),
            "hit": _r(float(np.mean([r["x"] > 0 for r in v["rows"]])), 4), "unpriced": len(v["unpriced"]),
            "_x": x}


def summarize(scored, h, cal=None):
    """Across-vintage record from score_vintage() results (any order). `cal` = the calendar used to measure the
    spacing between vintages (sessions), for the Newey-West lag."""
    mat = sorted([v for v in scored if v["matured"] and v["rows"]], key=lambda v: v["date"])
    pending = [v for v in scored if v["matured"] is False]
    lines = [vintage_line(v) for v in mat]
    xs = [ln["_x"] for ln in lines]
    n = len(xs)
    unp = sum(len(v["unpriced"]) for v in scored if v["matured"] is not False)   # all-unpriced lists count too
    n_p = sum(ln["n"] for ln in lines)
    out = {"horizon": h, "n_vintages": n, "n_vintages_total": len(scored), "n_pending": len(pending),
           "n_picks": n_p, "unpriced_n": unp,
           "coverage": _r(n_p / (n_p + unp), 4) if (n_p + unp) else None,
           "first_vintage": lines[0]["date"] if lines else None, "last_vintage": lines[-1]["date"] if lines else None,
           "next_matures": min((v["matures"] for v in pending if v["matures"]), default=None),
           "excess_mean_pp": _r(float(np.mean(xs))) if n else None,
           "median_vintage_pp": _r(float(np.median(xs))) if n else None,
           "se_naive": None, "se_nw": None, "nw_lag": None, "se_note": None,
           "t_naive": None, "t_nw": None, "n_indep": None,
           "beat_rate": _r(sum(x > 0 for x in xs) / n, 4) if n else None,
           "pick_hit_rate": _r(sum(r["x"] > 0 for v in mat for r in v["rows"]) / n_p, 4) if n_p else None,
           "stale_exit_n": sum(r["stale_exit"] for v in mat for r in v["rows"]),
           "by_vintage": [{k: ln[k] for k in ("date", "n", "excess_pp", "beat", "hit", "unpriced")} for ln in lines]}
    if not n:
        out["se_note"] = "no matured vintage yet"
        return out
    se = naive_se(xs)
    pos = [int(np.searchsorted(cal, _d(ln["date"]), side="right")) - 1 for ln in lines] if cal is not None else None
    step = (modal([b - a for a, b in zip(pos, pos[1:])]) if pos else None) or 1
    L = max(0, math.ceil(h / step) - 1)
    out["nw_lag"] = L
    if pos:
        out["n_indep"] = _r((pos[-1] + h - pos[0]) / h, 1)
    if se is None:
        out["se_note"] = "one matured vintage: no s.e."
        return out
    out["se_naive"] = _r(se)
    out["t_naive"] = _r(out["excess_mean_pp"] / se) if se else None
    if L == 0:
        out["se_nw"], out["se_note"] = _r(se), (f"lists {step} session{'s' if step > 1 else ''} apart do not "
                                                 f"overlap at h={h}: NW = naive")
    elif n < L + 3:
        out["se_note"] = f"NW needs {L + 3} matured vintages for {L} lags (have {n}); naive only"
    else:
        nw = nw_se(xs, L)
        if nw is None:
            out["se_note"] = "NW long-run variance came out non-positive"
        else:
            out["se_nw"] = _r(nw)
            out["se_note"] = (f"NW {L} lags (lists {step} session{'s' if step > 1 else ''} apart, h={h})"
                              + ("; NW below naive: small-sample noise, the larger is the safer read" if nw < se else ""))
    if out["se_nw"]:
        out["t_nw"] = _r(out["excess_mean_pp"] / out["se_nw"])
    return out


# ------------------------------------------------------------------ vintage sources
def load_cards():
    """{id: card} for every registered card (explicit models[] + include globs), as the engine reads them."""
    reg = _load(REGISTRY) or {}
    root = os.environ.get("MRM_PROJECTS_ROOT") or os.path.normpath(os.path.join(MRM, reg.get("root") or ".."))
    out = {}
    for e in reg.get("models") or []:
        c = _load(os.path.join(root, e.get("path", ""), e.get("card", "MODEL_CARD.json")))
        if isinstance(c, dict) and c.get("id"):
            out[c["id"]] = c
    for pat in reg.get("include") or []:
        for p in sorted(glob.glob(os.path.join(root, pat))):
            c = _load(p)
            if isinstance(c, dict) and c.get("id") and c["id"] not in out:
                out[c["id"]] = c
    return out


def horizon_of(card):
    h = (card or {}).get("horizon_sessions")
    return int(h) if isinstance(h, (int, float)) and not isinstance(h, bool) and h >= 1 and float(h).is_integer() else None


def engine_vintages(hist, mid):
    """[(date, picks)] from data/model_outputs.json, picks as persisted (symbol, rank, basket, market?, entry_close?)."""
    rows = [r for r in (hist.get(mid) or []) if isinstance(r, dict) and r.get("date")]
    return [(str(r["date"])[:10], [p if isinstance(p, dict) else {"symbol": p} for p in (r.get("picks") or [])])
            for r in rows]


def headline_list(picks):
    """THE RULE's list: every pick, or the core basket when the persisted list is a whole-universe screen."""
    if len(picks) > SCREEN_PICKS:
        b = [p for p in picks if p.get("basket")]
        if b:
            return b, True
    return picks, False


def market_sessions(raw, test, asof=None):
    """engine_picks.market_sessions: a log market's session dates in the panel's last 200 days."""
    mx = raw["date"].max()
    rec = raw[raw["date"] >= mx - pd.Timedelta(days=200)]
    hit = rec[[bool(test(s)) for s in rec["symbol"]]]
    return pd.DatetimeIndex(sorted(pd.to_datetime(hit["date"]).dt.normalize().unique()))


def dedupe_cooldown(entries, sessions, cooldown=COOLDOWN):
    """engine_picks.dedupe: first pick wins, a repeat inside `cooldown` sessions of the KEPT pick is folded
    into it. sessions = {log market: DatetimeIndex}. -> (shown, superseded)."""
    shown, gone, last = [], [], {}
    for e in sorted(entries, key=lambda x: (x["pick_date"], x.get("rank") or 0)):
        m = e.get("market", "US")
        key = (m, e["symbol"])
        d = pd.Timestamp(e["pick_date"])
        if key in last:
            idx = sessions.get(m, pd.DatetimeIndex([]))
            prior = last[key]
            if len(idx):
                age = int(((idx > prior) & (idx <= d)).sum()) + (1 if d > prior and d > idx[-1] else 0)
            else:
                age = max(len(pd.bdate_range(prior, d)) - 1, 0)
            if age < cooldown:
                gone.append(e)
                continue
        last[key] = d
        shown.append(e)
    return shown, gone


def picks_log_entries(bars, log):
    """M-011: the Daily Picks log, cooldown-deduped exactly as the Picks tab shows it."""
    entries = list((log or {}).get("entries") or [])
    sess = {"US": market_sessions(bars.raw, lambda s: "." not in s),
            "IN": market_sessions(bars.raw, lambda s: s.endswith(".NS"))}
    return dedupe_cooldown(entries, sess)


def picks_log_vintages(shown):
    by = {}
    for e in shown:
        by.setdefault(e["pick_date"], []).append({"symbol": e["symbol"], "rank": e.get("rank"), "track": e.get("track"),
                                                  "market": LOG_MARKET.get(e.get("market", "US"), e.get("market"))})
    return sorted(by.items())


def m022_global_vintages(path=M022_GLOBAL):
    """{bloc: [(as_of, picks)]}: M-022's non-US shadow lists, one per (bloc, as_of) as first published, blocs
    with status LIST only (the 2026-09-17 09:21 pre-release line, status COVERED, was superseded at 10:01)."""
    out, seen = {}, set()
    try:
        lines = [json.loads(x) for x in open(path) if x.strip()]
    except Exception:                                       # noqa: BLE001
        return {}
    for ln in lines:
        for bloc, v in (ln.get("blocs") or {}).items():
            if not isinstance(v, dict) or v.get("status") != "LIST" or not v.get("picks") or not v.get("as_of"):
                continue
            key = (bloc, v["as_of"])
            if key in seen:
                continue
            seen.add(key)
            out.setdefault(bloc, []).append((v["as_of"], [{"symbol": s, "market": bloc} for s in v["picks"]]))
    return {b: sorted(vs) for b, vs in out.items()}


# ------------------------------------------------------------------ parity: the engine's rule (perf_std.live)
def engine_forward_h(bars, stamp, picks, h):
    """engine_models.track_picks(..., h) + forward_h(): persisted entry_close (else the first close since the
    snapshot session), the last close at or before session h, SPY over the market's two dates, mean_ret and
    spy_ret rounded to 4 dp before excess = round(100 * (mean_ret - spy_ret), 2)."""
    start = _d(stamp)
    groups = {}
    for k, p in enumerate(picks):
        s = p["symbol"]
        if s not in bars.col:
            continue
        m = p.get("market") if isinstance(p.get("market"), str) and p.get("market") else bars.region.get(s)
        if m not in bars.cal:
            m = bars.region.get(s)
        groups.setdefault(m if m in bars.cal else None, []).append(k)
    if not groups:
        groups = {None: []}
    slots, rets, spys, fh_mat, fh_matures = [], [], [], [], []
    for m, ks in groups.items():
        idx = bars.cal[m]
        if not len(idx) or start > idx[-1]:
            continue
        i0 = int(np.searchsorted(idx, start, side="right")) - 1
        if i0 < 0:
            continue
        rws = [bars.row[x] for x in idx[i0:]]
        cols = [bars.col[picks[k]["symbol"]] for k in ks]
        A = bars.W[np.ix_(rws, cols)] if cols else np.empty((len(rws), 0))
        ok = ~np.isnan(A)
        has = ok.any(axis=0)
        ks = [k for k, f in zip(ks, has) if f]
        A, ok = A[:, has], ok[:, has]
        j = np.arange(A.shape[1])
        first_px = A[ok.argmax(axis=0), j] if A.shape[1] else np.array([])
        ec = [picks[k].get("entry_close") for k in ks]
        entry = np.array([float(e or f) for e, f in zip(ec, first_px)], dtype=float)
        if A.shape[0] <= h:
            fh_mat.append(False)
            fh_matures.append(est_matures(idx, i0, h, m))
            continue
        W, okW = A[:h + 1], ok[:h + 1]
        has2 = okW.any(axis=0)
        px = W[h - okW[::-1].argmax(axis=0), j] if A.shape[1] else np.array([])
        with np.errstate(invalid="ignore", divide="ignore"):
            ret = np.where(has2, px / entry - 1, np.nan)
        d0, dh = idx[i0], idx[i0 + h]
        s0 = np.searchsorted(bars.spy[0], d0, side="right") - 1
        s1 = np.searchsorted(bars.spy[0], dh, side="right") - 1
        spy_h = float(bars.spy[1][s1] / bars.spy[1][s0] - 1) if s0 >= 0 and s1 >= 0 else np.nan
        fh_mat.append(True)
        fh_matures.append(str(dh))
        slots += ks
        rets += list(ret)
        spys += [spy_h] * len(ks)
    b = {"matured": False, "n": None, "mean_ret": None, "spy_ret": None, "excess": None, "hit": None,
         "matures": max(fh_matures) if fh_matures else None}
    if not fh_mat or not all(fh_mat):
        return b
    order = np.argsort(np.array(slots, dtype=int), kind="stable")
    r = np.array(rets, dtype=float)[order]
    sp = np.array(spys, dtype=float)[order]
    ok = np.isfinite(r)
    b["matured"], b["n"] = True, int(ok.sum())
    sp_ok = sp[ok][np.isfinite(sp[ok])] if b["n"] else sp[np.isfinite(sp)]
    spy_h = float(sp_ok.mean()) if len(sp_ok) else None
    if spy_h is not None:
        b["spy_ret"] = round(spy_h, 4)
    if not b["n"]:
        return b
    rr = r[ok]
    b["mean_ret"] = round(float(rr.mean()), 4)
    if spy_h is not None:
        b["excess"] = round(100 * (b["mean_ret"] - b["spy_ret"]), 2) + 0.0
        b["hit"] = round(int((rr > sp[ok]).sum()) / b["n"], 4)
    return b


def engine_live(vints, bars, h):
    """engine_models.live_read() over [(date, picks)]: the Hub's std.live excess_h block."""
    fhs = [(dt, engine_forward_h(bars, dt, picks, h)) for dt, picks in vints]
    fhs.sort(key=lambda t: t[0], reverse=True)               # outputs_history order (newest first)
    xs, xd, mat, unpriced = [], [], 0, 0
    for dt, f in fhs:
        if not f["matured"]:
            continue
        if not f["n"]:
            unpriced += 1
            continue
        mat += 1
        if isinstance(f["excess"], (int, float)):
            xs.append(f["excess"])
            xd.append((dt, f["excess"]))
    se = engine_se(xd, h)
    return {"vintages_total": len(fhs), "vintages_matured": mat,
            "excess_h_mean": round(sum(xs) / len(xs), 2) + 0.0 if xs else None,
            "excess_h_se": _r(se["se"]), "excess_h_se_naive": _r(se["naive"]), "se_method": se["method"],
            "se_lag": se["lag"], "beat_h": round(sum(1 for x in xs if x > 0) / len(xs), 4) if xs else None,
            "by_vintage": {dt: f for dt, f in fhs}}


def engine_se(pairs, h):
    """engine_models._se_read: naive; NW with L = ceil(h / step) - 1 (step = round(modal calendar gap x 5/7))
    only when n >= L + 3 and only when NW >= naive."""
    pairs = sorted(pairs, key=lambda p: str(p[0]))
    xs, n = [x for _, x in pairs], len(pairs)
    naive = naive_se(xs)
    out = {"se": naive, "naive": naive, "method": "naive" if naive is not None else None, "lag": None}
    if naive is None:
        return out
    ds = [_d(dt) for dt, _ in pairs]
    gap = modal([int((b - a) / np.timedelta64(1, "D")) for a, b in zip(ds, ds[1:])])
    step = max(1, int(round(gap * 5 / 7))) if gap else 1
    L = max(0, math.ceil(h / step) - 1)
    if L and n >= L + 3:
        nw = nw_se(xs, L)
        if nw is not None and nw >= naive:
            out.update(se=nw, method="newey-west", lag=L)
    return out


# ------------------------------------------------------------------ parity: the Picks scoreboard's rule (M-011 W1)
def ibd_frames(bars, syms):
    """engine_paper.build_history: each symbol's own panel bars, replaced by the IBKR store's when that holds at
    least 300 bars and is at least as current. -> ({symbol: (dates, closes)}, store SPY or None)."""
    raw = bars.raw[bars.raw["symbol"].isin(syms)].sort_values(["symbol", "date"])
    frames = {s: (g["date"].to_numpy().astype("datetime64[D]"), g["close"].to_numpy(dtype=float))
              for s, g in raw.groupby("symbol")}
    store_spy = None
    try:
        st = pd.read_parquet(IBD_STORE, columns=["symbol", "date", "close"])
        st["date"] = pd.to_datetime(st["date"])
        cap = pd.Timestamp(bars.asof) if bars.asof else None
        if cap is not None:
            st = st[st["date"] <= cap]
        for s, g in st[st["symbol"].isin(set(syms) | {"SPY"})].groupby("symbol"):
            g = g.sort_values("date")
            dd, cc = g["date"].to_numpy().astype("datetime64[D]"), g["close"].to_numpy(dtype=float)
            if s == "SPY":
                store_spy = (dd, cc) if len(g) >= IBD_MIN_BARS else None
                continue
            cur = frames.get(s)
            if cur is None or (len(g) >= IBD_MIN_BARS and dd[-1] >= cur[0][-1]):
                frames[s] = (dd, cc)
    except Exception:                                       # noqa: BLE001 -- no store: panel bars only
        pass
    return frames, store_spy


def scoreboard_alpha(shown, bars, n_sessions=5):
    """engine_ibd.score_entry's W-horizon alpha for every shown pick: entry = the first close on/after the pick
    date, target = the n-th session after entry on the union calendar of every pick's bars, the name's close as-of
    the target, alpha = return - SPY return over (entry date, target), rounded to 2 dp. -> [alpha or None]."""
    syms = sorted({e["symbol"] for e in shown})
    frames, store_spy = ibd_frames(bars, syms)
    if store_spy is not None:                                # bench_series(): store SPY + benchmarks tail
        tail = bars.spy[0] > store_spy[0][-1]
        spy = (np.concatenate([store_spy[0], bars.spy[0][tail]]), np.concatenate([store_spy[1], bars.spy[1][tail]]))
    else:
        spy = bars.spy
    cal = np.unique(np.concatenate([f[0] for f in frames.values()])) if frames else np.array([], dtype="datetime64[D]")
    out = []
    for e in shown:
        f = frames.get(e["symbol"])
        if f is None or not len(f[0]):
            out.append(None)
            continue
        dates, close = f
        i_entry = int(np.searchsorted(dates, _d(e.get("entry_date") or e["pick_date"]), side="left"))
        if i_entry >= len(dates):
            out.append(None)                                  # provisional entry: no horizon has elapsed
            continue
        c = int(np.searchsorted(cal, dates[i_entry], side="left")) + n_sessions
        if c >= len(cal) or cal[c] > dates[-1]:
            out.append(None)
            continue
        j = int(np.searchsorted(dates, cal[c], side="right")) - 1
        if j <= i_entry:
            out.append(None)
            continue
        se = int(np.searchsorted(spy[0], dates[i_entry], side="right")) - 1
        sj = int(np.searchsorted(spy[0], cal[c], side="right")) - 1
        if se < 0 or sj < 0:
            out.append(None)
            continue
        r = (close[j] / close[i_entry] - 1.0) * 100.0
        out.append(round(r - (spy[1][sj] / spy[1][se] - 1.0) * 100.0, 2))
    return out


def scoreboard_block(alphas, n_calls):
    a = [x for x in alphas if x is not None]
    if not a:
        return {"n_calls": n_calls, "n": 0}
    return {"n_calls": n_calls, "n": len(a), "alpha_hit_rate": round(100.0 * sum(x > 0 for x in a) / len(a), 1),
            "median_alpha": round(float(np.median(a)), 2)}


def pick_stats(scored):
    """Per-pick view of score_vintage() results (matured): n, hit rate (%), median excess (pp)."""
    xs = [100 * r["x"] for v in scored if v["matured"] for r in v["rows"]]
    if not xs:
        return {"n": 0}
    return {"n": len(xs), "hit_rate": round(100.0 * sum(x > 0 for x in xs) / len(xs), 1),
            "median_pp": round(float(np.median(xs)), 2), "mean_pp": round(float(np.mean(xs)), 2)}


# ------------------------------------------------------------------ assemble
def primary_cal(bars, vints):
    mk = {p.get("market") or bars.region.get(p["symbol"]) for _, ps in vints for p in ps}
    return bars.cal["US"] if "US" in mk or not mk else bars.cal.get(sorted(x for x in mk if x)[0], bars.cal[None])


def record(bars, vints, h, which="home"):
    scored = [score_vintage(bars, dt, ps, h, which) for dt, ps in vints]
    return summarize(scored, h, primary_cal(bars, vints)), scored


def bench_label(bars, vints):
    """SPY, or 'SPY (US) · NSE:NIFTY (India)', or a count when the list spans many markets."""
    mk = sorted({p.get("market") or bars.region.get(p["symbol"]) or "?" for _, ps in vints for p in ps})
    if mk == ["US"]:
        return "SPY"
    other = [m for m in mk if m != "US"]
    has = [m for m in other if bars.local_sym.get(m)]
    none = [m for m in other if not bars.local_sym.get(m)]
    parts = ["SPY (US)"] if "US" in mk else []
    if len(other) > 3:
        parts.append(f"local index ({len(has)} other markets)")
    else:
        parts += [f"{bars.local_sym[m].split(' ')[0]} ({m})" for m in has]
    if none:
        parts.append(f"no local index on disk for {', '.join(none)} (unpriced)")
    return " · ".join(parts)


def read_targets():
    """Parity targets as the Hub prints them today: mrm_cards.json std.live and picks.json scoreboard.w1."""
    cards = (_load(CARDS_FEED) or {}).get("entries") or {}
    live = {i: ((e.get("std") or {}).get("live") or {}) for i, e in cards.items() if isinstance(e, dict)}
    sb = ((_load(PICKS_FEED) or {}).get("scoreboard") or {})
    return live, sb, (_load(CARDS_FEED) or {}).get("as_of")


def build(bars, hist, cards, picks_log, m022g):
    models, parity = {}, []
    live_t, sb_t, cards_asof = read_targets()
    ids = sorted(set(hist) | ({"M-011"} if picks_log else set()))
    for mid in ids:
        card = cards.get(mid) or {}
        h = horizon_of(card)
        ev = engine_vintages(hist, mid)
        if mid == "M-011" and picks_log:
            shown, gone = picks_log_entries(bars, picks_log)
            vints, src = picks_log_vintages(shown), f"data/picks_log.json ({len(shown)} calls after the {COOLDOWN}-session cooldown, {len(gone)} folded repeats)"
        else:
            shown, gone, src = None, None, "data/model_outputs.json (the engine's persisted vintages)"
            vints = [(dt, headline_list(ps)[0]) for dt, ps in ev]
        if not h or not vints:
            models[mid] = dict(EMPTY_RECORD, name=card.get("name"), horizon=h, source=src, state="not_measurable",
                               reason="card declares no horizon_sessions" if not h else "no vintage persisted")
            continue
        is_screen = any(headline_list(ps)[1] for _, ps in ev) and mid != "M-011"
        rec, scored = record(bars, vints, h, "home")
        rec.update(name=card.get("name"), benchmark=bench_label(bars, vints), source=src,
                   list_basis=("core basket: the top-K list the model publishes (the persisted list is a "
                               f"{max(len(ps) for _, ps in ev):,}-name screen)" if is_screen else "every published pick"),
                   rule="close->close from the signal date's close, h sessions on the pick's market calendar")
        rec["state"] = "measured" if rec["n_vintages"] else "early"
        if mid in CAVEAT:
            rec["caveat"] = CAVEAT[mid]
        if shown is not None:          # picks entered after the fact (picks_log `backfilled`): kept, but counted
            rec["backfilled_n"] = sum(1 for e in shown if e.get("backfilled"))
        if rec["benchmark"] != "SPY":
            rs, _ = record(bars, vints, h, "spy")
            rec["vs_spy"] = {k: rs[k] for k in ("n_vintages", "n_picks", "excess_mean_pp", "se_naive", "se_nw",
                                                "beat_rate", "pick_hit_rate")}
        if is_screen:          # the screen the Hub scores today, under THE RULE, for comparison
            rs, _ = record(bars, [(dt, ps) for dt, ps in ev], h, "home")
            rec["alt"] = dict({k: rs[k] for k in ("n_vintages", "n_picks", "excess_mean_pp", "se_naive", "se_nw",
                                                   "nw_lag", "beat_rate")}, label="whole persisted screen")
        segs = {}
        if mid == "M-011":
            for lab, mk in (("US", "US"), ("India", "India")):
                sub = [(dt, [p for p in ps if p["market"] == mk]) for dt, ps in vints]
                sub = [(dt, ps) for dt, ps in sub if ps]
                if sub:
                    s, _ = record(bars, sub, h, "home")
                    segs[lab] = dict(s, benchmark=bench_label(bars, sub))
        if mid == "M-022":
            for bloc, vs in sorted(m022g.items()):
                s, _ = record(bars, vs, h, "home")
                segs[f"{bloc} (shadow)"] = dict(s, benchmark=bench_label(bars, vs),
                                               source="swing-excess-ranker/results/global/picks_log.jsonl")
        if segs:
            rec["segments"] = segs
        # ---- parity with what the Hub prints today
        par = []
        t = live_t.get(mid) or {}
        if ev and t:
            el = engine_live(ev, bars, h)
            par.append({"target": "Hub std.live excess_h (engine rule)", "source": "web/data/mrm_cards.json",
                        "printed": {"excess_pp": t.get("excess_h_mean"), "matured": t.get("vintages_matured"),
                                    "total": t.get("vintages_total"), "se": t.get("excess_h_se"),
                                    "se_naive": t.get("excess_h_se_naive"), "se_method": t.get("se_method")},
                        "reproduced": {"excess_pp": el["excess_h_mean"], "matured": el["vintages_matured"],
                                       "total": el["vintages_total"], "se": el["excess_h_se"],
                                       "se_naive": el["excess_h_se_naive"], "se_method": el["se_method"]},
                        "match": (el["excess_h_mean"] == t.get("excess_h_mean")
                                  and el["vintages_matured"] == t.get("vintages_matured")
                                  and el["vintages_total"] == t.get("vintages_total")),
                        "ours": {"excess_pp": rec["excess_mean_pp"], "matured": rec["n_vintages"],
                                 "total": rec["n_vintages_total"], "se_naive": rec["se_naive"], "se_nw": rec["se_nw"]}})
        if mid == "M-011" and shown is not None:
            w1 = sb_t.get("w1") or {}
            al = scoreboard_alpha(shown, bars, 5)
            blk = scoreboard_block(al, len(shown))
            par.append({"target": "Picks scoreboard W1 (engine_picks rule)", "source": "web/data/picks.json",
                        "printed": {"n_calls": sb_t.get("n_picks"), "n": w1.get("n"),
                                    "alpha_hit_rate": w1.get("alpha_hit_rate"), "median_alpha": w1.get("median_alpha")},
                        "reproduced": blk,
                        "match": (blk.get("n_calls") == sb_t.get("n_picks") and blk.get("n") == w1.get("n")
                                  and blk.get("alpha_hit_rate") == w1.get("alpha_hit_rate")
                                  and blk.get("median_alpha") == w1.get("median_alpha")),
                        "bridge": m011_bridge(bars, vints, h)})
        if par:
            rec["parity"] = par
        models[mid] = rec
    return {"schema": SCHEMA, "as_of": bars.asof, "cards_as_of": cards_asof,
            "rule": ("vintage = one dated list as published; entry = the signal date's close on the pick's market "
                     "calendar; exit = h sessions later (h = card horizon_sessions); excess vs SPY (US) or the local "
                     "index (non-US); per-vintage mean excess; across vintages equal weight, naive s.e. and "
                     "Newey-West s.e. with L = ceil(h/step) - 1 lags (h - 1 for daily lists), NW when n >= L + 3"),
            "local_index": bars.local_sym, "models": models}


def m011_bridge(bars, vints, h):
    """M-011: the Picks W1 headline walked to this record one rule at a time (per-pick hit % / median pp)."""
    steps = []
    for lab, hh, which in (("own market calendar, signal-date close, 5 sessions, vs SPY", 5, "spy"),
                           (f"same at the card's horizon, {h} sessions, vs SPY", h, "spy"),
                           (f"{h} sessions, India picks vs NIFTY (the card's benchmark)", h, "home")):
        scored = [score_vintage(bars, dt, ps, hh, which) for dt, ps in vints]
        steps.append(dict(pick_stats(scored), step=lab))
    return steps


# ------------------------------------------------------------------ io + cli
def write_atomic(path, obj):
    """Write only when the content (built_at aside) changed; temp file + rename. -> True when written."""
    old = _load(path)
    if isinstance(old, dict):
        a = {k: v for k, v in old.items() if k != "built_at"}
        if json.dumps(a, sort_keys=True) == json.dumps(obj, sort_keys=True):
            return False
    obj = dict(obj, built_at=datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"))
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(obj, f, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    os.replace(tmp, path)
    return True


def _fmt(v, nd=2, signed=True):
    if v is None:
        return "-"
    if isinstance(v, float):
        return f"{v:+.{nd}f}" if signed else f"{v:.{nd}f}"
    return str(v)


def print_check(doc):
    p = print
    p(f"\nPARITY  (Hub as printed -> reproduced under the Hub's own rule -> this record's rule)   panel as_of {doc['as_of']}")
    for mid, m in doc["models"].items():
        for t in m.get("parity") or []:
            pr, rp = t["printed"], t["reproduced"]
            ok = "MATCH" if t["match"] else "DIFF"
            if "excess_pp" in pr:
                p(f"  {mid} {t['target']}: printed {_fmt(pr['excess_pp'])}pp ({pr['matured']}/{pr['total']} vintages, "
                  f"se {pr['se']} {pr['se_method']}) | reproduced {_fmt(rp['excess_pp'])}pp ({rp['matured']}/{rp['total']}, "
                  f"se {rp['se']} {rp['se_method']}) {ok} | this record {_fmt(t['ours']['excess_pp'])}pp "
                  f"({t['ours']['matured']}/{t['ours']['total']})")
            else:
                p(f"  {mid} {t['target']}: printed beat-SPY {pr['alpha_hit_rate']}% median α {pr['median_alpha']} "
                  f"(n {pr['n']} of {pr['n_calls']} calls) | reproduced {rp.get('alpha_hit_rate')}% "
                  f"{rp.get('median_alpha')} (n {rp.get('n')} of {rp.get('n_calls')}) {ok}")
                for s in t.get("bridge") or []:
                    p(f"      -> {s['step']}: hit {s.get('hit_rate')}%, median {s.get('median_pp')}pp (n {s.get('n')})")
                p(f"      -> this record: per-vintage mean {_fmt(m['excess_mean_pp'])}pp, beat {m['beat_rate']} "
                  f"over {m['n_vintages']} vintages")
    p("\nSTANDARD ERRORS  (mean excess, naive vs Newey-West, lag = ceil(h/step) - 1)")
    p(f"  {'model':16s} {'h':>3s} {'vint':>5s} {'picks':>6s} {'mean pp':>8s} {'naive':>6s} {'NW':>6s} {'lag':>4s} "
      f"{'beat':>5s} {'indep':>6s}  note")
    rows = []
    for mid, m in doc["models"].items():
        if m.get("state") == "not_measurable":
            p(f"  {mid:16s} {'-':>3s}  {m.get('reason')}")
            continue
        rows.append((mid, m))
        for lab, s in (m.get("segments") or {}).items():
            rows.append((f"  {lab}", s))
        if m.get("alt"):
            rows.append((f"  {m['alt']['label'][:14]}", dict(m["alt"], horizon=m["horizon"], n_indep=None, se_note="")))
    for mid, m in rows:
        p(f"  {mid:16s} {m.get('horizon', ''):>3} {m['n_vintages']:>5} {m['n_picks']:>6} {_fmt(m['excess_mean_pp']):>8s} "
          f"{_fmt(m['se_naive'], 2, False):>6s} {_fmt(m['se_nw'], 2, False):>6s} {_fmt(m.get('nw_lag')):>4s} "
          f"{_fmt(m['beat_rate'], 2, False):>5s} {_fmt(m.get('n_indep'), 1, False):>6s}  {m.get('se_note') or ''}")


def compute(as_of=None):
    """Load every source (local files only) and score. -> the forward_record document, or None when
    data/model_outputs.json is missing or holds no vintage. as_of caps every price series."""
    hist = _load(HISTORY)
    if not isinstance(hist, dict):
        return None
    picks_log = _load(PICKS_LOG)
    m022g = m022_global_vintages()
    stamps = [str(r.get("date"))[:10] for rows in hist.values() if isinstance(rows, list) for r in rows
              if isinstance(r, dict) and r.get("date")]
    stamps += [e["pick_date"] for e in (picks_log or {}).get("entries") or []]
    stamps += [dt for vs in m022g.values() for dt, _ in vs]
    if not stamps:
        return None
    floor = pd.Timestamp(min(stamps)) - pd.Timedelta(days=FLOOR_PAD_DAYS)
    bars = Bars.load(floor, as_of)
    return build(bars, {k: v for k, v in hist.items() if isinstance(v, list)}, load_cards(), picks_log, m022g)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--as-of", dest="as_of")
    ap.add_argument("--out", default=OUT)
    a = ap.parse_args(argv)
    t0 = time.time()
    doc = compute(a.as_of)
    if doc is None:
        print(f"forward_record: {HISTORY} missing, unreadable or empty -- nothing written")
        return 2
    if a.check:
        print_check(doc)
    wrote = False if a.dry else write_atomic(a.out, doc)
    print(f"forward_record: {len(doc['models'])} models, panel as_of {doc['as_of']}, "
          f"{'written to ' + a.out if wrote else 'unchanged' if not a.dry else 'dry run (nothing written)'} "
          f"in {time.time() - t0:.1f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
