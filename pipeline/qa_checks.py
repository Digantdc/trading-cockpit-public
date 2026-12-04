#!/usr/bin/env python3
"""qa_checks.py — read-only data-consistency suite for the dashboard tape.

Twenty-five checks (C1-C25), each keyed to a real historical failure of this
pipeline (options tabs 17 days behind a green banner, the 27-row FX wipe, the
GBX pence trap, the SEC-family blackout, IBD's unflagged negative alpha, the
A+H share classes counted twice or dropped outright, Taiwan's re-pointed 10Y
read as a +150bp month, ...). C19-C23 (Macro insight layer + the corrected
fx/macro/commodities/crypto feeds, 2026-09-25; planned as C18-C22 before the
stale-series C18 landed) live in qa_macro_checks.py, also an allowed leaf
import, and are AMBER-only through qa_macro_checks.MI_BURN_IN_UNTIL
(2026-10-09); after that date a native RED reads RED. C24 (whole-market
session holes and weekend-dated bars in ohlcv.parquet, judged against
build_session_calendar.py's TradingView calendar, 2026-09-30) lives in
qa_session_calendar.py, AMBER unless a confirmed hole is in a region's last
3 sessions. C25 (strategy-board rows whose legs are not the structure they
are named -- two legs on one contract, a butterfly body outside its wings,
2026-10-23) lives in qa_option_legs.py, RED for a tradeable row, advisory.

Contract:
  * READ-ONLY over web/data/*.json, data/*.parquet, web/data/run_status*.json.
    Never imports engine modules; pipeline/market_calendar.py, share_classes.py,
    float_overrides.py, yield_guard.py, qa_stale_series.py and
    qa_session_calendar.py (+ its stdlib-only session_clock.py) and
    qa_option_legs.py are the allowed
    leaf imports (trading-day math; the one A+H weighting path every total on
    the tape shares; the float-null allowlist; the sovereign bad-print rule;
    C18's per-symbol staleness; C24's whole-market holes vs TV's calendar;
    C25's strategy leg layout).
  * Writes web/data/qa_report.json + a compact stdout table.
  * Exit code 1 if any RED, unless --no-fail. With --publish-gate (what
    run_close_refresh.sh / run_all.sh deploy on since 2026-10-01) only a
    RED outside PUBLISH_ADVISORY exits 1; the report's summary.gate says
    which ids blocked and which were advisory.
  * Baseline data/qa_baseline.json: seeded once with --accept-baseline,
    NEVER auto-updated afterwards. Aspirational entries (columns known to be
    mid-repair at seed time) carry provisional=true and stay RED until the
    repair actually lands.
  * --self-test replays C3/C9/C11/C16 against data/qa_fixtures/ (the archived
    broken files) and asserts all four go RED. Acceptance gate.

Usage:
  python3 pipeline/qa_checks.py                  # full run
  python3 pipeline/qa_checks.py --accept-baseline  # seed baseline (once)
  python3 pipeline/qa_checks.py --self-test        # fixture gate
  python3 pipeline/qa_checks.py --no-fail          # report but exit 0
  python3 pipeline/qa_checks.py --reseed-files fx.json,macro.json
                                                   # re-seed C3 for named files only
"""
import argparse
import datetime as dt
import json
import os
import sys
from collections import Counter, defaultdict

import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, "web", "data")
DATA = os.path.join(ROOT, "data")
FIXTURES = os.path.join(DATA, "qa_fixtures")
BASELINE_PATH = os.path.join(DATA, "qa_baseline.json")
REPORT_PATH = os.path.join(WEB, "qa_report.json")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    from market_calendar import is_us_session          # leaf module, allowed
except Exception:                                      # pragma: no cover
    def is_us_session(ts):
        return pd.Timestamp(ts).dayofweek < 5

import share_classes                                    # leaf module, allowed
from float_overrides import FLOAT_OVERRIDES              # leaf module, allowed
import yield_guard                                      # leaf module, allowed
from qa_stale_series import c18_stale_series           # leaf module, allowed
try:                                                    # C19-C23, QA-owned leaf module
    import qa_macro_checks
    _QA_MACRO_ERR = None
except Exception as _e:                                 # noqa: BLE001  pragma: no cover
    qa_macro_checks = None
    _QA_MACRO_ERR = f"{type(_e).__name__}: {_e}"
try:                                                    # C24, QA-owned leaf module
    from qa_session_calendar import c24_session_calendar
    _QA_CAL_ERR = None
except Exception as _e:                                 # noqa: BLE001  pragma: no cover
    c24_session_calendar = None
    _QA_CAL_ERR = f"{type(_e).__name__}: {_e}"
try:                                                    # C25, QA-owned leaf module
    from qa_option_legs import c25_option_legs
    _QA_LEGS_ERR = None
except Exception as _e:                                 # noqa: BLE001  pragma: no cover
    c25_option_legs = None
    _QA_LEGS_ERR = f"{type(_e).__name__}: {_e}"

# ---------------------------------------------------------------- constants

# COLUMNAR ENVELOPES (2026-09-07). common.write_json(columnar=True) writes
# {"cols":[...], "rows":[[...]]} for the files big enough to need it (volume.json,
# ma.json). This suite reads those files to count and null-rate them, and without
# expanding first C2 read them as "parsed but carries zero rows" — a RED on two
# perfectly good files, which is worse than a silent pass because it BLINDS a real
# guard: C2 exists to catch a genuinely empty engine write. Expanded here at every
# envelope load site so every downstream check sees the shape it always saw.
def _expand(payload):
    try:
        import common
        return common.expand_columnar(payload)
    except Exception:                                      # noqa: BLE001
        return payload


SUFFIX2MKT = {
    "": "US", "NS": "India", "T": "Japan", "KS": "Korea", "HK": "Hong Kong",
    "TW": "Taiwan", "TWO": "Taiwan", "TO": "Canada", "V": "Canada",
    "SI": "Singapore", "L": "UK", "DE": "Germany", "PA": "France",
    "SW": "Switzerland", "AS": "Netherlands", "MI": "Italy", "MC": "Spain",
    "ST": "Sweden", "CO": "Denmark", "OL": "Norway", "WA": "Poland",
    "HE": "Finland", "AX": "Australia",
    "SS": "China", "SZ": "China",
}
MKT_ALIAS = {"United States": "US"}

GICS11 = {
    "Energy", "Materials", "Industrials", "Consumer Discretionary",
    "Consumer Staples", "Health Care", "Financials", "Information Technology",
    "Communication Services", "Utilities", "Real Estate",
}

SEC_FAMILY = ["cod_marg", "cod_spread", "debt_raised_pct", "sbc_rev",
              "fcf_sbc_yield"]
FX_REPAIR_COLS = ["rv20", "z90", "chg1d", "chg5d", "chg1m", "chg3m", "chg6m"]

# C3 watches COVERAGE (a feed going dark). These columns are STATE: their null
# share moves with the calendar or the tape by design, so a frozen baseline
# turns them into a clock. days_to_earnings blanks out between reporting
# seasons (TV publishes the next date only once a company announces it —
# India 7%->21% null on 2026-09-15 with the scanner itself at 19%);
# testing_start is "currently testing an MA", near_ma "a level within reach
# of one"; term_slope is published only when the far (~75 DTE) ATM actually
# trades (engine_options_india.py:420) — 0% null on 2026-08-31 with Oct as
# the far month, 59% on 2026-09-14 once NSE's thin Nov series became it.
# Their absence is a reading, not a gap, so they sit out the drift loop. A
# feed loss on the same file still shows on its other columns.
C3_STATE_COLS = {"days_to_earnings", "testing_start", "near_ma", "term_slope"}
# BOOLEAN FLAGS ARE STATE TOO (2026-10-06). fetch_valuation writes a flag only
# when it is TRUE and omits it otherwise, so a flag's "null share" is simply the
# share of rows NOT flagged: a reading of the tape, not a coverage figure.
# rev_vol_hi marks the top third of revenue volatility POOLED across markets, so
# its per-market share moves whenever any market's mix does (Netherlands 71% ->
# 82% "null" on 2026-10-02, RED, with every input populated). The models these
# flags annotate are still watched on their real columns (dcf_*, implied_x,
# req_g0, cod_eff, wacc...).
C3_FLAG_COLS = {"beta_dis", "rev_vol_hi", "dcf_ok", "lowconf", "cod_pending",
                "credit_flag", "g_unbounded", "g0_thin", "cod_timing"}
C3_STATE_COLS = C3_STATE_COLS | C3_FLAG_COLS

# HOLE-BLANKED CHANGES (2026-09-25, Macro insights P0-2). The four Macro feeds
# now blank a change ACROSS A MISSING SESSION (with a row `flag`) instead of
# showing a 2-day move under a 1D label, and blank ATR/carry when their inputs
# are > 5 sessions old. One vendor hole in one currency therefore blanks every
# pair that uses it — a 5-10pp null swing in a 21-row region that is a reading,
# not a feed loss. C19 (session coverage + age) and C20 (d1D across a missing
# session) watch the holes themselves now, so C3 keeps these columns only for
# what it exists to catch: a feed going dark (null share >= C3_HOLE_CAP).
C3_HOLE_CAP = 0.50
FX_HOLE_COLS = ("chg1d", "chg5d", "chg1m", "chg3m", "chg6m", "ytd",
                "atr_pct", "move_atr", "carry", "carry_20d")
MACRO_HOLE_COLS = ("chg1d", "chg5d", "chg1m", "chg3m", "ytd")
SNAP_HOLE_COLS = ("chg_1d", "chg_1w", "chg_1m", "chg_3m", "chg_6m", "chg_ytd")

# File registry. rows: list | dict | none | spark; mkt: field name, "suffix",
# or a fixed market string prefixed "="; uniq: dedup key tuple, "__row__"
# (whole-row identity), or None; c3: participates in null-rate baseline
# (tracker files are excluded — their null pattern is cohort-mechanical and
# C10 audits them directly).
F = {
    "rotation.json":      dict(fam="core", cad="daily", rows="list", mkt="region",
                               uniq=("symbol",), c3=True,
                               req_cols=["symbol", "region", "sector", "close",
                                         "mcap", "r_1m", "rs_3m", "mom_score"]),
    "fundamentals.json":  dict(fam="core", cad="daily", rows="dict", mkt="market",
                               uniq=None, c3=True, req_top=["sectors", "markets"],
                               req_cols=["market", "mcap", "pe", "roe"]),
    "valuation.json":     dict(fam="core", cad="daily", rows="dict", mkt="market",
                               uniq=None, c3=True, req_top=["sectors"],
                               req_cols=["market", "wacc", "mcap_u"]),
    "ma.json":            dict(fam="core", cad="daily", rows="list", mkt="suffix",
                               uniq=("symbol", "ma_type", "ma"), c3=True,
                               req_cols=["symbol", "ma_type", "ma", "close",
                                         "pos", "side"]),
    "swing.json":         dict(fam="core", cad="daily", rows="list", mkt="suffix",
                               uniq=("symbol",), c3=True,
                               req_cols=["symbol", "close", "score", "setup",
                                         "sector"]),
    "highlow.json":       dict(fam="core", cad="daily", rows="list", mkt="suffix",
                               uniq=("symbol", "level_type"), c3=True,
                               req_cols=["symbol", "level_type", "level_price",
                                         "close"]),
    "candles.json":       dict(fam="core", cad="daily", rows="list", mkt="region",
                               uniq=("symbol", "pattern", "days_ago"), c3=True,
                               req_cols=["symbol", "pattern", "dir", "close",
                                         "region"]),
    "chartpat.json":      dict(fam="core", cad="daily", rows="list", mkt="region",
                               uniq=("symbol", "pattern", "start_date"), c3=True,
                               req_cols=["symbol", "pattern", "status",
                                         "trigger_price", "region"]),
    "volume.json":        dict(fam="core", cad="daily", rows="list", mkt="region",
                               uniq=("symbol", "event_date", "bar_type"), c3=True,
                               req_cols=["symbol", "bar_type", "event_date",
                                         "close", "region"]),
    # c3=False (2026-09-15): a ~45-row pre-open snapshot whose premarket_px /
    # gap_usd coverage is a function of the MINUTE it was built (21 of 45 rows
    # had no print at 09:00 ET; the 08-31 baseline was read closer to the
    # bell). Cohort-mechanical like the trackers; C2/C5/C6 still cover it.
    "gap.json":           dict(fam="core", cad="daily", rows="list", mkt="=US",
                               uniq=("symbol",), c3=False,
                               req_cols=["symbol", "gap", "prev_close", "bucket"]),
    "picks.json":         dict(fam="core", cad="daily", rows="list", mkt="region",
                               uniq=("symbol", "pick_date"), c3=False,
                               req_top=["scoreboard"],
                               req_cols=["symbol", "pick_date", "ret_now"]),
    # Return attribution (2026-10-12): joined onto the Markets tab as Own 1M/3M; nightly behind engine_rotation.
    "attribution.json":   dict(fam="core", cad="daily", rows="list", mkt="market",
                               uniq=("symbol", "market"), c3=False,
                               req_cols=["symbol", "market", "resid_1m", "resid_3m", "beta_mkt"]),
    "paper.json":         dict(fam="core", cad="daily", rows="list", mkt="=US",
                               uniq=("symbol", "entry_date"), c3=False,
                               req_top=["scoreboard"],
                               req_cols=["symbol", "entry_date", "ret_now",
                                         "verdict"]),
    "ibd.json":           dict(fam="core", cad="event", rows="list", mkt="=US",
                               uniq=("symbol", "email_date"), c3=False,
                               req_top=["scoreboard"],
                               req_cols=["symbol", "email_date", "section",
                                         "ret_now"]),
    "fx.json":            dict(fam="core", cad="daily", rows="list", mkt="region",
                               sym="pair", uniq=("pair",), c3=True,
                               c3_hole=FX_HOLE_COLS,
                               req_top=["board"],
                               req_cols=["pair", "last", "rv20", "z90", "chg1d"]),
    "macro.json":         dict(fam="core", cad="daily", rows="list", mkt="region",
                               uniq=("region", "symbol"), c3=True,
                               c3_hole=MACRO_HOLE_COLS,
                               req_cols=["symbol", "label", "last", "region"]),
    # Wave 5 (2026-09-04). Both are SNAPSHOTS of markets that do not close the
    # way an equity market does — crypto never shuts and the futures board is a
    # delayed intraday read — so neither is held to the session-coherence check
    # that compares a file against the day's settled closes. They still get the
    # envelope contract, the null-rate drift watch and uniqueness, which is
    # where a broken scanner field or a mangled dedupe would actually show up.
    "commodities.json":   dict(fam="snap", cad="daily", rows="list", mkt="none",
                               sym="root", uniq=("root",), c3=True,
                               c3_hole=SNAP_HOLE_COLS,
                               req_cols=["root", "label", "group", "price",
                                         "open_interest"]),
    "crypto.json":        dict(fam="snap", cad="daily", rows="list", mkt="none",
                               sym="symbol", uniq=("symbol",), c3=True,
                               c3_hole=SNAP_HOLE_COLS,
                               req_top=["composite", "btc_dominance_pct"],
                               req_cols=["coin", "symbol", "price", "cap_usd",
                                         "rank"]),
    "options.json":       dict(fam="opt", cad="daily", rows="list", mkt="suffix",
                               uniq=("symbol",), c3=True,
                               req_cols=["symbol", "iv30", "iv_src", "rv20",
                                         "straddle_edge"]),
    "options_india.json": dict(fam="india", cad="daily", rows="list", mkt="=India",
                               uniq=("symbol",), c3=True,
                               req_cols=["symbol", "iv30", "rv20"]),
    "options_wings.json": dict(fam="opt", cad="daily", rows="list", mkt="=US",
                               uniq=("symbol",), c3=True,
                               req_cols=["symbol", "wing_edge", "verdict"]),
    "options_strategies.json": dict(fam="opt", cad="daily", rows="list", mkt="=US",
                               uniq=("symbol", "structure", "expiry"), c3=True,
                               req_cols=["symbol", "structure", "ev_on_risk",
                                         "dte"]),
    "oi.json":            dict(fam="opt", cad="daily", rows="list", mkt="=US",
                               uniq="__row__", c3=True,
                               req_cols=["symbol", "book", "oi_total",
                                         "max_pain"]),
    "models.json":        dict(fam="opt", cad="daily", rows="list", mkt="suffix",
                               uniq=("symbol",), c3=True,
                               req_cols=["symbol", "rv20", "iv30"]),
    "options_picks.json": dict(fam="opt", cad="daily", rows="list", mkt="=US",
                               uniq=("symbol", "exp_date"), c3=False,
                               req_top=["scoreboard"],
                               req_cols=["symbol", "strategy", "verdict"]),
    "country_macro.json": dict(fam="core", cad="weekly", rows="none",
                               req_top=["markets"]),
    "gdp.json":           dict(fam="core", cad="weekly", rows="none",
                               req_top=["markets"]),
    "watchlists.json":    dict(fam="core", cad="daily", rows="none",
                               req_top=["lists", "regions"]),
    "spark.json":         dict(fam="core", cad="daily", rows="spark",
                               req_top=["dates", "series"]),
}

# C1 family membership (as_of coherence). Weekly/event files are policed by
# C4's cadence tiers instead, so a fresh tape isn't flagged for gdp lag.
C1_CORE = ["rotation.json", "fundamentals.json", "valuation.json", "ma.json",
           "swing.json", "highlow.json", "candles.json", "chartpat.json",
           "volume.json", "gap.json", "picks.json", "paper.json", "spark.json",
           "attribution.json"]
C1_OPT = ["options.json", "oi.json", "models.json", "options_wings.json",
          "options_strategies.json", "options_picks.json", "options_india.json"]

# Range-only percentile columns per file (0-100 by construction).
# NOTE: rotation's rs_reg_* / rs_sec_* are RELATIVE RETURNS in percent
# (r_1m minus the region/sector return, range roughly -100..+4000), NOT
# percentiles — only rs_1m/rs_3m/rs_6m are 0-100 ranks. Verified 2026-09-01.
PCTL_NAMED = {
    "rotation.json": ["rs_1m", "rs_3m", "rs_6m"],
    "swing.json": ["bbw_pctile"],
    "options.json": ["iv_pctile", "rv_pctile", "iv_rank"],
    "options_india.json": ["rv_pctile"],
    "models.json": ["iv_pctile"],
}

SEV_ORD = {"OK": 0, "AMBER": 1, "RED": 2}


# ------------------------------------------------------------------ helpers

def market_of(symbol):
    suf = symbol.rsplit(".", 1)[1] if "." in str(symbol) else ""
    return SUFFIX2MKT.get(suf, "?")


def canon_mkt(m):
    return MKT_ALIAS.get(m, m) if m is not None else "?"


def parse_date(s):
    """Date part of an as_of string ('2026-08-31' or full ISO timestamp)."""
    if not s:
        return None
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except ValueError:
        return None


def tdays_between(a, b):
    """US trading days in (a, b]; 0 if b <= a. Weekday+NYSE-holiday logic —
    an acceptable proxy for all markets at the 1-2 day tolerances used here."""
    if a is None or b is None or b <= a:
        return 0
    n, d = 0, a
    for _ in range(400):
        d += dt.timedelta(days=1)
        if is_us_session(pd.Timestamp(d)):
            n += 1
        if d >= b:
            break
    return n


def num(x):
    return x if isinstance(x, (int, float)) and not isinstance(x, bool) else None


def pct(part, whole):
    return 100.0 * part / whole if whole else 0.0


# ------------------------------------------------------------------ profiles

class Profile:
    """Everything one pass over a file yields; raw rows are dropped after."""

    def __init__(self, name):
        self.name = name
        self.exists = False
        self.error = None
        self.as_of = None
        self.as_of_date = None
        self.top_keys = []
        self.n_rows = 0
        self.columns = set()
        self.markets = {}          # mkt -> {"n": int, "nonnull": Counter}
        self.dup_count = 0
        self.dup_examples = []
        self.extras = {}

    def null_rate(self, mkt, col):
        m = self.markets.get(mkt)
        if not m or not m["n"]:
            return None
        return 1.0 - m["nonnull"].get(col, 0) / m["n"]


def iter_rows(cfg, data):
    """Yield (symbol, row) pairs regardless of list/dict rows shape."""
    rows = data.get("rows")
    if cfg["rows"] == "dict" and isinstance(rows, dict):
        for s, r in rows.items():
            if isinstance(r, dict):
                yield s, r
    elif isinstance(rows, list):
        symf = cfg.get("sym", "symbol")
        for r in rows:
            if isinstance(r, dict):
                yield r.get(symf), r


def row_market(cfg, sym, row):
    m = cfg.get("mkt")
    if m is None:
        return "?"
    if m == "suffix":
        return market_of(sym)
    if m.startswith("="):
        return m[1:]
    return canon_mkt(row.get(m))


def build_profile(name, cfg, path=None):
    p = Profile(name)
    path = path or os.path.join(WEB, name)
    if not os.path.exists(path):
        return p
    p.exists = True
    try:
        with open(path) as fh:
            data = _expand(json.load(fh))
    except Exception as e:                                 # corrupt file
        p.error = f"{type(e).__name__}: {e}"
        return p
    if not isinstance(data, dict):
        p.error = "top level is not an object"
        return p
    p.top_keys = list(data.keys())
    p.as_of = data.get("as_of")
    p.as_of_date = parse_date(p.as_of)

    # FOLD THE `meta` TABLE BEFORE PROFILING ANYTHING (2026-09-03). common.write_json
    # can lift symbol-constant columns out of every row into a `meta` table keyed by
    # symbol; app.js's loadTab() and build_home's liq_rows() both fold it back, so the
    # front end sees the identical row shape. This profiler did not, so it read every
    # hoisted column as 100% null and fired C2 "lost required keys" + C3 null-rate
    # regressions on a file that lost nothing. volume.json had been RED on exactly
    # this since IT was hoisted (columns ['close','region']); ma.json joined it when
    # its nine symbol-constant columns moved. Folding here — the single load choke
    # point — clears both and keeps every downstream check honest for any future file.
    meta = data.get("meta")
    if isinstance(meta, dict) and isinstance(data.get("rows"), list):
        data["rows"] = [dict(meta.get(r.get("symbol"), {}), **r)
                        if isinstance(r, dict) else r for r in data["rows"]]

    if cfg["rows"] == "spark":
        series = data.get("series")
        if isinstance(series, dict):
            p.n_rows = len(series)
            per = Counter(market_of(s) for s in series)
            p.markets = {m: {"n": n, "nonnull": Counter()}
                         for m, n in per.items()}
        return p
    if cfg["rows"] == "none":
        return p

    seen, dup = set(), 0
    uniq = cfg.get("uniq")
    for sym, r in iter_rows(cfg, data):
        p.n_rows += 1
        mkt = row_market(cfg, sym, r)
        slot = p.markets.setdefault(mkt, {"n": 0, "nonnull": Counter()})
        slot["n"] += 1
        for k, v in r.items():
            if v is not None:
                slot["nonnull"][k] += 1
        if p.n_rows <= 500:
            p.columns.update(r.keys())
        if uniq:
            key = (json.dumps(r, sort_keys=True, default=str) if uniq == "__row__"
                   else tuple([sym] + [r.get(k) for k in uniq[1:]]))
            if key in seen:
                dup += 1
                if len(p.dup_examples) < 5:
                    p.dup_examples.append(str(sym))
            else:
                seen.add(key)
    p.dup_count = dup

    extract = EXTRACTORS.get(name)
    if extract:
        p.extras = extract(cfg, data)
    return p


# per-file small retained state (never the raw rows of the big files)

def _x_rotation(cfg, data):
    sec, close_uk, secmap = {}, {}, {}
    for sym, r in iter_rows(cfg, data):
        secmap[sym] = r.get("sector")
        if r.get("region") == "UK" and num(r.get("close")):
            close_uk[sym] = r["close"]
    for m in ("region",):
        pass
    return {"sector_map": secmap, "uk_close": close_uk}


def _x_symbols(cfg, data):
    return {"symbols": set(s for s, _ in iter_rows(cfg, data))}


def _x_fundamentals(cfg, data):
    mcaps = defaultdict(list)
    syms = set()
    for sym, r in iter_rows(cfg, data):
        syms.add(sym)
        v = num(r.get("mcap"))
        if v:
            mcaps[canon_mkt(r.get("market"))].append(v)
    return {"symbols": syms, "mcap_by_mkt": dict(mcaps)}


def _x_valuation(cfg, data):
    syms, mcaps = set(), defaultdict(list)
    wacc_bad = ix_bad = path_bad = path_n = rh_mix = rh_n = 0
    vd_null, vd_n = Counter(), Counter()
    for sym, r in iter_rows(cfg, data):
        syms.add(sym)
        mkt = canon_mkt(r.get("market"))
        v = num(r.get("mcap_u"))
        if v:
            mcaps[mkt].append(v)
        w = num(r.get("wacc"))
        if w is not None and not (0.05 - 1e-9 <= w <= 0.20 + 1e-9):
            wacc_bad += 1
        ix = num(r.get("implied_x"))
        if ix is not None and ix <= 0:
            ix_bad += 1
        # Path identity: req_cagr is the CAGR of a fade schedule from intercept
        # req_g0 (percent) to terminal gbar (fraction), so it must lie BETWEEN
        # the two endpoints. A plain sign comparison is WRONG by construction —
        # a negative intercept fading up to +4.1% legitimately compounds
        # positive (JNJ req_g0 -0.22 -> req_cagr +2.21 is correct arithmetic).
        rc, r0, gb = num(r.get("req_cagr")), num(r.get("req_g0")), \
            num(r.get("gbar"))
        if rc is not None and r0 is not None and gb is not None:
            path_n += 1
            lo, hi = min(r0, 100 * gb), max(r0, 100 * gb)
            if not (lo - 0.15 <= rc <= hi + 0.15):
                path_bad += 1
        h = num(r.get("hurdle"))
        if rc is not None and h is not None:
            rh_n += 1
            if (rc > 0) != (h > 0):
                rh_mix += 1
        vd_n[mkt] += 1
        if r.get("vdict") is None:
            vd_null[mkt] += 1
    return {"symbols": syms, "mcap_by_mkt": dict(mcaps),
            "wacc_bad": wacc_bad, "ix_bad": ix_bad,
            "path_bad": path_bad, "path_n": path_n,
            "rh_mix": rh_mix, "rh_n": rh_n,
            "vdict_null": dict(vd_null), "vdict_n": dict(vd_n)}


def _x_options(cfg, data):
    """IV-provenance mix measured over US rows that HAVE an IV. The file spans
    the whole optionable gate incl. Europe/SG since 2026-08-31, where rows are
    legitimately empty — counting them would dilute the mix into noise."""
    us_seq = []                       # (symbol, has_chain_or_close) in file order
    n_iv = n_cc = 0
    dte = 0
    for sym, r in iter_rows(cfg, data):
        src = r.get("iv_src")
        us = "." not in str(sym)
        if us and r.get("iv30") is not None:
            n_iv += 1
            if src in ("chain", "close", "tv"):   # tv = TradingView chain (fallback, 2026-10-13)
                n_cc += 1
        if r.get("near_dte") is not None:
            dte += 1
        if us:
            us_seq.append((str(sym), src in ("chain", "close")))
    return {"n_iv": n_iv, "n_cc": n_cc, "n_dte": dte, "us_seq": us_seq}


def _x_scoreboard_keep():
    return ["symbol", "section", "sessions_since", "expired", "verdict",
            "pnl_if_expiry_now", "ret_w1", "ret_w2", "ret_w3", "ret_w4",
            "ret_now", "ret_pct"]


def _x_scoreboard(cfg, data):
    keep = _x_scoreboard_keep()
    rows = [{k: r.get(k) for k in keep if k in r}
            for _, r in iter_rows(cfg, data)]
    return {"scoreboard": data.get("scoreboard"), "srows": rows}


def _x_fx(cfg, data):
    return {"pairs": [r.get("pair") for _, r in iter_rows(cfg, data)]}


EXTRACTORS = {
    "rotation.json": _x_rotation,
    "fundamentals.json": _x_fundamentals,
    "valuation.json": _x_valuation,
    "options.json": _x_options,
    "picks.json": _x_scoreboard,
    "paper.json": _x_scoreboard,
    "ibd.json": _x_scoreboard,
    "options_picks.json": _x_scoreboard,
    "fx.json": _x_fx,
}


# ---------------------------------------------------------- percentile scan

def pctl_scan(name, cfg, sector_map, path=None):
    """Second cheap pass for C7 on the two fundamentals-style files: range
    violations, per-market decile concentration, monotonicity samples.

    Monotonicity is tested WITHIN (US, sector) groups: both `_p` (sector x
    market rank) and `_g` (sector-global rank) are exact rank transforms
    inside one sector, so restricted to US rows of a single sector each must
    be near-perfectly monotone vs its base column. A pooled-US test mixes
    sectors and legitimately reads rho 0.6-0.8 — that was a false alarm.
    Sector comes from the rotation.json join (the rows don't export it)."""
    path = path or os.path.join(WEB, name)
    if not os.path.exists(path):
        return None
    try:
        with open(path) as fh:
            data = _expand(json.load(fh))
    except Exception:
        return None
    cols = set()
    rows_iter = list(iter_rows(cfg, data))
    for _, r in rows_iter[:500]:
        cols.update(r.keys())
    pairs = [(c[:-2], c) for c in sorted(cols)
             if (c.endswith("_p") or c.endswith("_g")) and c[:-2] in cols]
    out = {"range_bad": 0, "range_n": 0, "range_cols": Counter(),
           "deciles": defaultdict(Counter),
           "mono": defaultdict(lambda: defaultdict(list)),   # pc -> sector -> [(b,v)]
           "mkt_n": Counter(), "pairs": pairs}
    for sym, r in rows_iter:
        mkt = row_market(cfg, sym, r)
        out["mkt_n"][mkt] += 1
        sec = sector_map.get(sym) if mkt == "US" else None
        for base, pc in pairs:
            v = num(r.get(pc))
            if v is None:
                continue
            out["range_n"] += 1
            if not (-1e-9 <= v <= 100 + 1e-9):
                out["range_bad"] += 1
                out["range_cols"][pc] += 1
                continue
            out["deciles"][(mkt, pc)][min(9, int(v // 10))] += 1
            b = num(r.get(base))
            if sec and b is not None and len(out["mono"][pc][sec]) < 300:
                out["mono"][pc][sec].append((b, v))
    return out


def named_range_scan(profiles):
    """Range-only [0,100] audit of the PCTL_NAMED columns using a fresh cheap
    pass (values aren't retained in profiles)."""
    bad = Counter()
    total = 0
    for name, cols in PCTL_NAMED.items():
        cfg = F[name]
        path = os.path.join(WEB, name)
        if not os.path.exists(path):
            continue
        try:
            with open(path) as fh:
                data = _expand(json.load(fh))
        except Exception:
            continue
        for _, r in iter_rows(cfg, data):
            for c in cols:
                v = num(r.get(c))
                if v is None:
                    continue
                total += 1
                if not (-1e-9 <= v <= 100 + 1e-9):
                    bad[f"{name}:{c}"] += 1
    return bad, total


# ------------------------------------------------------------------ checks

# ------------------------------------------------------------ publish gate
# Which REDs keep a build off the public site (2026-10-01). Until then ANY RED
# blocked deploy_public.sh, and the options family going stale on 2026-09-15
# (IB Gateway down -- an owner action, not a pipeline fault) turned that into
# a silent freeze: every close run from 09-23 to 10-01 logged "publish
# BLOCKED", the site sat at its last hand-publish, and the Home heat map kept
# showing a day that was long complete on localhost as "open".
# The rule now: a RED blocks the publish only when it means the NEW tape
# carries WRONG values -- a broken file (C2), duplicate rows (C5), a unit trap
# (C6), a percentile or DCF identity break (C7/C8), a scoreboard that
# disagrees with its rows (C10), an FX wipe (C11), a misfiled sector axis
# (C12), a cross-tab identity break (C14), a double-counted share class (C16),
# a bad sovereign print (C17), a macro value outside its sane range (C20-C22)
# or a file over the Pages size cap (C23). Staleness, thin coverage and
# null-rate drift (the ids below) stay RED in the report, the badge and the
# alerts, but do not hold fresh equity data back: the public copy is never
# better off un-published, and a stale family is already stale on the site
# either way (C4's banner is the protection there, not the gate). A new check
# id blocks by default; add it here only when its RED cannot mean wrong values.
PUBLISH_ADVISORY = {"C1", "C3", "C4", "C9", "C13", "C15", "C18", "C19", "C24", "C25"}


def publish_gate(checks):
    """Split the RED ids into blocking and advisory; verdict BLOCK or PASS."""
    reds = {c["id"] for c in checks if c["severity"] == "RED"}
    key = lambda i: int(i[1:]) if i[1:].isdigit() else 999
    blocking = sorted(reds - PUBLISH_ADVISORY, key=key)
    advisory = sorted(reds & PUBLISH_ADVISORY, key=key)
    return {"verdict": "BLOCK" if blocking else "PASS",
            "blocking_red": blocking, "advisory_red": advisory}


class Report:
    def __init__(self):
        self.checks = []

    def add(self, cid, sev, dataset, market, measured, threshold, verdict):
        self.checks.append(dict(id=cid, severity=sev, dataset=dataset,
                                market=market, measured=measured,
                                threshold=threshold, verdict=verdict))

    def ok_summary(self, cid, n_clean, what):
        if n_clean:
            self.add(cid, "OK", "(summary)", None, n_clean, "-",
                     f"{n_clean} {what} passed with no issue.")


def c1_as_of_coherence(rep, profiles):
    """C1 — every market's covering datasets stamp the same (±1 td) session.
    Historical catch: options tabs at 08-15 while the core tape was 08-30."""
    for label, members in (("core", C1_CORE), ("options", C1_OPT)):
        cover = defaultdict(list)        # mkt -> [(file, date)]
        for fn in members:
            p = profiles.get(fn)
            if not p or not p.exists or p.error or p.as_of_date is None:
                continue
            for mkt, slot in p.markets.items():
                if mkt != "?" and slot["n"] >= 10:
                    cover[mkt].append((fn, p.as_of_date))
        n_ok = 0
        for mkt in sorted(cover):
            entries = cover[mkt]
            if len(entries) < 2:
                n_ok += 1
                continue
            lo = min(e[1] for e in entries)
            hi = max(e[1] for e in entries)
            spread = tdays_between(lo, hi)
            if spread <= 1:
                n_ok += 1
                continue
            sev = "AMBER" if spread == 2 else "RED"
            oldest = sorted(entries, key=lambda e: e[1])[:3]
            rep.add("C1", sev, f"{label}-family", mkt, spread, "<=1 trading day",
                    f"{label} datasets covering {mkt} span {spread} trading days "
                    f"({lo} to {hi}); laggards: "
                    + ", ".join(f"{f}@{d}" for f, d in oldest) + ".")
        rep.ok_summary("C1", n_ok, f"{label}-family market coherence checks")


def c2_envelope(rep, profiles):
    """C2 — envelope contract: as_of + rows + a conservative identity-column
    subset per file, so a silent rename fails loudly and additions pass."""
    n_ok = 0
    for name, cfg in F.items():
        p = profiles[name]
        if not p.exists:
            rep.add("C2", "RED", name, None, "missing", "file present",
                    f"{name} is missing from web/data entirely.")
            continue
        if p.error:
            rep.add("C2", "RED", name, None, "unparseable", "valid JSON",
                    f"{name} failed to parse: {p.error}.")
            continue
        missing_top = [k for k in ["as_of"] + cfg.get("req_top", [])
                       if k not in p.top_keys]
        if cfg["rows"] not in ("none",) and "rows" not in p.top_keys \
                and cfg["rows"] != "spark":
            missing_top.append("rows")
        missing_cols = [c for c in cfg.get("req_cols", [])
                        if p.columns and c not in p.columns]
        if missing_top or missing_cols:
            rep.add("C2", "RED", name, None,
                    f"missing {len(missing_top) + len(missing_cols)}",
                    "all required keys",
                    f"{name} lost required keys: top-level {missing_top}, "
                    f"columns {missing_cols}.")
        elif cfg["rows"] in ("list", "dict") and p.n_rows == 0:
            rep.add("C2", "RED", name, None, 0, ">0 rows",
                    f"{name} parsed but carries zero rows.")
        else:
            n_ok += 1
    rep.ok_summary("C2", n_ok, "file envelopes")


def load_baseline():
    if not os.path.exists(BASELINE_PATH):
        return None
    with open(BASELINE_PATH) as fh:
        return json.load(fh)


def seed_baseline(profiles):
    """Seed data/qa_baseline.json from the current tape, EXCEPT the columns
    known to be mid-repair at seed time (2026-09-01): those get aspirational
    rates with provisional=true so they stay flagged until actually fixed."""
    files = {}
    for name, cfg in F.items():
        if not cfg.get("c3"):
            continue
        p = profiles[name]
        if not p.exists or p.error:
            continue
        mkts = {}
        for mkt, slot in p.markets.items():
            nulls = {c: round(1.0 - slot["nonnull"].get(c, 0) / slot["n"], 4)
                     for c in sorted(p.columns)} if slot["n"] else {}
            mkts[mkt] = {"n_rows": slot["n"], "nulls": nulls, "provisional": {}}
        files[name] = {"as_of": p.as_of, "markets": mkts}

    # Aspirational overrides — the repair lanes were in flight when seeded.
    note_fx = ("aspirational 2%: FX repair in flight at seed time; "
               "intended steady-state is 0-5% nulls")
    if "fx.json" in files:
        for mkt, slot in files["fx.json"]["markets"].items():
            for c in FX_REPAIR_COLS:
                slot["nulls"][c] = 0.02
                slot["provisional"][c] = note_fx
    note_sec = ("aspirational 40%: SEC XBRL blocked since 08-24, columns "
                "absent at seed time; intended coverage ~60% of US rows")
    vus = files.get("valuation.json", {}).get("markets", {}).get("US")
    if vus is not None:
        for c in SEC_FAMILY:
            vus["nulls"][c] = 0.40
            vus["provisional"][c] = note_sec

    out = {
        "created_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "note": ("Null-rate + row-count baseline for qa_checks.py C3. Seeded "
                 "2026-09-01 mid-Phase-0; NEVER auto-updated. provisional "
                 "entries are aspirational (repairs in flight at seed time)."),
        "files": files,
    }
    with open(BASELINE_PATH, "w") as fh:
        json.dump(out, fh, indent=1)
    return out


def reseed_files(profiles, names, reason):
    """Re-seed the C3 baseline for the named files ONLY (2026-09-25).

    The baseline is never auto-updated; this is the explicit, logged way to
    move a file's entry after a deliberate change to its shape (the Macro
    insight fixes: fx.json rebuilt session-dated with hole-blanked changes and
    new last_date/atr_as_of/carry_as_of/flag fields, macro.json 71 -> 70 rows
    with asof/stale, commodities.json one contract per row, crypto.json's R6
    composite — the last two were never in the baseline at all). Every other
    file's entry is left byte-for-byte as it was; each re-seed appends a
    `revisions` record (old -> new row counts and the reason). Atomic write."""
    base = load_baseline() or {"files": {}}
    today = dt.date.today().isoformat()
    done = []
    for name in names:
        cfg, p = F.get(name), profiles.get(name)
        if not cfg or not cfg.get("c3") or not p or not p.exists or p.error:
            print(f"reseed: skip {name} (not a C3 file, missing or unreadable)")
            continue
        mkts = {}
        for mkt, slot in p.markets.items():
            nulls = {c: round(1.0 - slot["nonnull"].get(c, 0) / slot["n"], 4)
                     for c in sorted(p.columns)} if slot["n"] else {}
            mkts[mkt] = {"n_rows": slot["n"], "nulls": nulls, "provisional": {}}
        old = (base["files"].get(name) or {}).get("markets", {})
        base["files"][name] = {"as_of": p.as_of, "markets": mkts, "reseeded": today}
        base.setdefault("revisions", []).append({
            "date": today, "file": name, "market": "*", "action": "reseed",
            "n_rows": {m: [(old.get(m) or {}).get("n_rows"), s["n_rows"]]
                       for m, s in sorted(mkts.items())},
            "reason": reason})
        done.append(f"{name} ({p.n_rows} rows, {len(mkts)} markets)")
    tmp = BASELINE_PATH + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(base, fh, indent=1)
    os.replace(tmp, BASELINE_PATH)
    return done


def c3_null_regression(rep, profiles, baseline, only_file=None):
    """C3 — null-rate drift vs the frozen baseline. Rise >10pp RED, >5pp
    AMBER. Historical catch: SEC family to 0% coverage; fx rv20 to 100% null."""
    if baseline is None:
        rep.add("C3", "AMBER", "(baseline)", None, "absent",
                "data/qa_baseline.json", "No baseline yet - run once with "
                "--accept-baseline to seed it; drift cannot be measured.")
        return
    n_ok = 0
    results = []
    for name, bfile in baseline.get("files", {}).items():
        if only_file and name != only_file:
            continue
        if not F.get(name, {}).get("c3", True):
            continue                      # registry retired it since the seed
        p = profiles.get(name)
        if not p or not p.exists or p.error:
            continue                      # C2 already reddens missing files
        worst = "OK"
        offenders = []
        shrunk = []
        shrunk_red = False
        for mkt, bslot in bfile["markets"].items():
            if bslot["n_rows"] < 20:
                continue
            cur = p.markets.get(mkt)
            n_cur = cur["n"] if cur else 0
            if n_cur < 0.5 * bslot["n_rows"]:
                # includes n_cur == 0: a market vanishing entirely must not
                # slip through quieter than a partial shrink
                shrunk.append(f"{mkt} {bslot['n_rows']}->{n_cur}")
                if n_cur < 0.25 * bslot["n_rows"]:
                    shrunk_red = True
            if not cur or n_cur < 20:
                continue
            prov = bslot.get("provisional", {})
            hole_cols = F.get(name, {}).get("c3_hole", ())
            for col, brate in bslot["nulls"].items():
                if col in C3_STATE_COLS:
                    continue
                # Derived columns follow their base: `_p` (sector x market
                # percentile) and `_g` (global percentile) are pure functions
                # of the base column plus the pool rule (MIN_SECTOR_N), so a
                # feed loss already fires on the base while a pool falling
                # under the floor (Italy pe_p 27%->38% on 2026-09-15, pe
                # itself unchanged) is not a coverage event. Watching them
                # too only triple-counts each offender.
                if (col.endswith(("_p", "_g")) and col[:-2] in bslot["nulls"]):
                    continue
                crate = 1.0 - cur["nonnull"].get(col, 0) / n_cur
                if col in hole_cols and crate < C3_HOLE_CAP:
                    continue                  # hole-blanked change; C19/C20 own it
                rise = crate - brate
                if rise > 0.05:
                    sev = "RED" if rise > 0.10 else "AMBER"
                    if SEV_ORD[sev] > SEV_ORD[worst]:
                        worst = sev
                    offenders.append((rise, col, mkt, crate, brate,
                                      col in prov))
        if shrunk_red and SEV_ORD[worst] < SEV_ORD["RED"]:
            worst = "RED"
        elif shrunk and worst == "OK":
            worst = "AMBER"
        if worst == "OK" and not shrunk:
            n_ok += 1
            continue
        offenders.sort(reverse=True)
        tops = "; ".join(
            f"{c}@{m} {b:.0%}->{cr:.0%}" + (" [provisional baseline]" if pv else "")
            for _, c, m, cr, b, pv in offenders[:4])
        msg = f"{name}: {len(offenders)} column-market null-rate regressions"
        if tops:
            msg += f" - worst: {tops}"
        if shrunk:
            msg += f"; row-count collapse: {', '.join(shrunk[:3])}"
        results.append((worst, name, len(offenders), msg))
    for sev, name, n_off, msg in results:
        rep.add("C3", sev, name, None, n_off, "<=5pp rise", msg + ".")
    rep.ok_summary("C3", n_ok, "datasets with no null-rate drift")


def read_run_status():
    out = {}
    for fn in ("run_status.json", "run_status_india.json"):
        path = os.path.join(WEB, fn)
        if os.path.exists(path):
            try:
                with open(path) as fh:
                    out[fn] = _expand(json.load(fh))
            except Exception:
                pass
    return out


def c4_staleness(rep, profiles, statuses):
    """C4 — dataset as_of vs the run banner. Historical catch: 'green run,
    stale tape' during the Gateway wedge (banner green, options 17 days old)."""
    us = statuses.get("run_status.json", {})
    ind = statuses.get("run_status_india.json", {})
    ref_core = parse_date(us.get("latest")) or parse_date(ind.get("latest"))
    ref_ind = parse_date(ind.get("latest")) or ref_core
    n_ok = 0
    for name, cfg in F.items():
        p = profiles[name]
        if not p.exists or p.error or p.as_of_date is None:
            continue
        fam = cfg["fam"]
        ref = ref_ind if fam == "india" else ref_core
        if ref is None:
            continue
        lag = tdays_between(p.as_of_date, ref)
        cad = cfg["cad"]
        if cad == "daily":
            sev = "OK" if lag <= 1 else ("AMBER" if lag == 2 else "RED")
        elif cad == "event":
            sev = "OK" if lag <= 5 else ("AMBER" if lag <= 10 else "RED")
        else:                                            # weekly
            sev = "OK" if lag <= 7 else ("AMBER" if lag <= 15 else "RED")
        # banner cross-check: run_status claims a fresher date than the file
        claimed = parse_date((us if fam != "india" else ind)
                             .get("dates", {}).get(name.replace(".json", "")))
        if claimed and p.as_of_date and claimed > p.as_of_date and sev == "OK":
            sev = "RED"
            rep.add("C4", sev, name, None, str(p.as_of_date),
                    f"claimed {claimed}",
                    f"{name} file is stamped {p.as_of_date} but the run banner "
                    f"claims {claimed} - the banner is ahead of the tape.")
            continue
        if sev == "OK":
            n_ok += 1
        else:
            state = (ind if fam == "india" else us).get("state")
            rep.add("C4", sev, name, None, f"{lag} td behind",
                    "<=1 td (daily)" if cad == "daily" else f"cadence {cad}",
                    f"{name} is {lag} trading days behind the {fam}-family run "
                    f"reference {ref} (as_of {p.as_of_date}, run state "
                    f"'{state}').")
    rep.ok_summary("C4", n_ok, "datasets fresh vs run_status")


def c5_dupes_drift(rep, profiles):
    """C5 — key uniqueness per file + valuation/fundamentals symbol drift."""
    n_ok = 0
    for name, cfg in F.items():
        p = profiles[name]
        if not p.exists or p.error or not cfg.get("uniq") or p.n_rows == 0:
            continue
        rate = pct(p.dup_count, p.n_rows)
        if p.dup_count == 0:
            n_ok += 1
        else:
            sev = "RED" if rate > 1.0 else "AMBER"
            rep.add("C5", sev, name, None, p.dup_count, "0 duplicates",
                    f"{name} carries {p.dup_count} duplicate rows "
                    f"({rate:.2f}%) on key {cfg['uniq']}; e.g. "
                    f"{', '.join(p.dup_examples[:3])}.")
    vs = profiles["valuation.json"].extras.get("symbols", set())
    fs = profiles["fundamentals.json"].extras.get("symbols", set())
    if vs and fs:
        a, b = len(vs - fs), len(fs - vs)
        worst = max(pct(a, len(vs)), pct(b, len(fs)))
        sev = "OK" if worst <= 5.0 else "AMBER"
        if sev == "OK":
            n_ok += 1
        else:
            rep.add("C5", sev, "valuation/fundamentals", None,
                    f"{worst:.1f}%", "<=5% symmetric difference",
                    f"valuation minus fundamentals = {a} symbols, reverse = "
                    f"{b} - the two faces are drifting apart.")
    rep.ok_summary("C5", n_ok, "uniqueness/drift checks")


def c6_unit_traps(rep, profiles, ohlcv_path=None):
    """C6 — unit traps. UK GBX pence ~100x check vs ohlcv.parquet; median
    market-cap scale band per market (KRW/JPY local-currency blowups)."""
    ohlcv_path = ohlcv_path or os.path.join(DATA, "ohlcv.parquet")
    uk = profiles["rotation.json"].extras.get("uk_close", {})
    n_ok = 0
    if uk and os.path.exists(ohlcv_path):
        sample = sorted(uk)[:100]
        try:
            df = pd.read_parquet(ohlcv_path, columns=["symbol", "date", "close"],
                                 filters=[("symbol", "in", sample)])
            last = (df.sort_values("date").groupby("symbol").tail(1)
                    .set_index("symbol")["close"])
            cutoff = df["date"].max() - pd.Timedelta(days=15)
            fresh_syms = set(df.sort_values("date").groupby("symbol")
                             .tail(1).query("date >= @cutoff")["symbol"])
            ratios = {s: uk[s] / last[s] for s in sample
                      if s in last.index and s in fresh_syms and last[s]}
            bad = [s for s, r in ratios.items()
                   if 40 <= r <= 250 or (r > 0 and 1 / 250 <= r <= 1 / 40)]
            if bad:
                rep.add("C6", "RED", "rotation vs ohlcv (UK)", "UK", len(bad),
                        "0 ~100x mismatches",
                        f"{len(bad)} of {len(ratios)} sampled UK closes differ "
                        f"~100x between rotation.json and ohlcv.parquet - the "
                        f"GBX pence trap; e.g. {', '.join(bad[:4])}.")
            else:
                n_ok += 1
        except Exception as e:
            rep.add("C6", "AMBER", "ohlcv.parquet", "UK", "unreadable", "-",
                    f"Pence cross-check skipped - ohlcv.parquet read failed "
                    f"({type(e).__name__}).")
    elif uk:
        rep.add("C6", "AMBER", "ohlcv.parquet", "UK", "missing", "-",
                "Pence cross-check skipped - data/ohlcv.parquet not found.")
    for src, key in (("fundamentals.json", "mcap_by_mkt"),
                     ("valuation.json", "mcap_by_mkt")):
        by = profiles[src].extras.get(key, {})
        for mkt, vals in sorted(by.items()):
            if len(vals) < 30:
                continue
            med = sorted(vals)[len(vals) // 2]
            if 1e8 <= med <= 1e11:
                n_ok += 1
            else:
                rep.add("C6", "RED", src, mkt, f"{med:.2e}",
                        "median mcap in [1e8, 1e11] USD",
                        f"{src} {mkt} median market cap {med:.2e} sits outside "
                        f"the plausible USD band - a local-currency scale slip "
                        f"(KRW/JPY-style).")
    rep.ok_summary("C6", n_ok, "unit-scale checks")


def c7_percentiles(rep, profiles):
    """C7 — percentile columns in [0,100], roughly uniform per market, and
    monotone against their source column within (US, sector) groups."""
    n_ok = 0
    range_bad_total = 0
    smap = profiles["rotation.json"].extras.get("sector_map", {})
    for name in ("fundamentals.json", "valuation.json"):
        scan = pctl_scan(name, F[name], smap)
        if scan is None:
            continue
        if scan["range_bad"]:
            range_bad_total += scan["range_bad"]
            frac = pct(scan["range_bad"], scan["range_n"])
            sev = "RED" if frac > 0.1 else "AMBER"
            worst = ", ".join(f"{c} x{n}" for c, n
                              in scan["range_cols"].most_common(3))
            rep.add("C7", sev, name, None, scan["range_bad"], "0 out of [0,100]",
                    f"{name}: {scan['range_bad']} percentile values fall "
                    f"outside [0,100] ({worst}).")
        else:
            n_ok += 1
        conc = []
        for (mkt, col), dec in scan["deciles"].items():
            tot = sum(dec.values())
            if scan["mkt_n"][mkt] >= 200 and tot >= 100:
                top = max(dec.values())
                if top / tot > 0.60:
                    conc.append(f"{col}@{mkt} {top / tot:.0%}")
        if conc:
            rep.add("C7", "AMBER", name, None, len(conc),
                    "<=60% of values in one decile",
                    f"{name}: degenerate percentile distributions - "
                    f"{'; '.join(conc[:4])}.")
        else:
            n_ok += 1
        weak = []
        for col, by_sec in scan["mono"].items():
            worst = None
            for sec, pairs in by_sec.items():
                if len(pairs) < 30:
                    continue
                s = pd.DataFrame(pairs, columns=["b", "p"])
                rho = s["b"].corr(s["p"], method="spearman")
                if rho is not None and pd.notna(rho) and abs(rho) < 0.95 \
                        and (worst is None or abs(rho) < abs(worst[1])):
                    worst = (sec, rho)
            if worst:
                weak.append(f"{col}@{worst[0]} rho={worst[1]:.2f}")
        if weak:
            rep.add("C7", "AMBER", name, "US", len(weak),
                    "|spearman| >= 0.95 within sector",
                    f"{name}: percentile columns not monotone vs their source "
                    f"within a (US, sector) group, where the rank transform "
                    f"should be exact - {'; '.join(weak[:4])}.")
        else:
            n_ok += 1
    bad, total = named_range_scan(profiles)
    if bad:
        rep.add("C7", "AMBER", "(named percentile cols)", None,
                sum(bad.values()), "0 out of [0,100]",
                "Range violations in named percentile columns: "
                + "; ".join(f"{k} x{v}" for k, v in bad.most_common(4)) + ".")
    else:
        n_ok += 1
    rep.ok_summary("C7", n_ok, "percentile sanity groups")


def c8_dcf_identities(rep, profiles):
    """C8 — DCF hard identities on valuation.json: wacc inside its documented
    clip, implied_x positive, and the fade-path identity req_g0 <= req_cagr
    <= gbar (or reversed) — the CAGR of a monotone fade schedule must lie
    between its intercept and its terminal rate. Sign agreement between
    req_g0 and req_cagr is NOT an identity (a negative intercept fading up
    to a positive terminal compounds positive by construction). The
    req_cagr-vs-hurdle sign mix is recorded as information only."""
    x = profiles["valuation.json"].extras
    if not x:
        return
    viol = x["wacc_bad"] + x["ix_bad"] + x["path_bad"]
    frac = pct(viol, profiles["valuation.json"].n_rows or 1)
    sev = "OK" if viol == 0 else ("AMBER" if frac <= 0.5 else "RED")
    rh = pct(x["rh_mix"], x["rh_n"]) if x["rh_n"] else 0.0
    rep.add("C8", sev, "valuation.json", None, viol, "0 identity violations",
            f"wacc outside [0.05,0.20]: {x['wacc_bad']}; implied_x <= 0: "
            f"{x['ix_bad']}; req_cagr outside its [req_g0, 100*gbar] fade "
            f"band: {x['path_bad']} of {x['path_n']} triples. Info: req_cagr "
            f"vs hurdle signs differ on {rh:.0f}% of rows (by construction, "
            f"not counted).")


def c9_iv_src(rep, profiles, fixture_profile=None):
    """C9 — options.json IV provenance, measured over US rows that HAVE an
    IV (the file spans the whole optionable gate incl. Europe/SG since
    2026-08-31, and those rows are legitimately empty — counting them would
    turn a healthy capture into a fake RED). RED only when the capture is
    effectively dead (<15% real chain/close marks, vs 9.7% in the archived
    2026-08-14 wedge tape); 15-50% reads AMBER (degraded / mid-recovery).
    Alphabet-clustered no_chain runs (the flap artifact: CDNS/CI/CL/CHTR/CCL
    all falsely no_chain) are only meaningful when overall coverage is high —
    at partial coverage every alphabet has runs, so the sub-check gates on
    a >=40% mix."""
    p = fixture_profile or profiles["options.json"]
    x = p.extras
    if not x:
        rep.add("C9", "AMBER", "options.json", "US", "no data", "-",
                "options.json unreadable or empty - IV mix unmeasurable.")
        return "AMBER"
    frac = pct(x["n_cc"], x["n_iv"]) if x["n_iv"] else 0.0
    sev = "OK" if frac >= 50 else ("AMBER" if frac >= 15 else "RED")
    rep.add("C9", sev, "options.json", "US", f"{frac:.1f}%",
            ">=50% chain+close of US IV rows (RED <15%)",
            f"{x['n_cc']} of {x['n_iv']} US rows with IV carry chain/close "
            f"provenance ({frac:.1f}%); expiry coverage (near_dte) on "
            f"{x['n_dte']} rows; non-US rows excluded (legitimately empty "
            f"across the wider optionable gate). Model/none IV dominates "
            f"when the chain capture is broken.")
    if frac >= 40:
        runs = []
        seq = x.get("us_seq", [])
        i = 0
        while i < len(seq):
            j = i
            letter = seq[i][0][:1]
            while (j < len(seq) and seq[j][0][:1] == letter
                   and not seq[j][1]):
                j += 1
            if j - i >= 8:
                runs.append(f"{letter}: {seq[i][0]}..{seq[j-1][0]} x{j-i}")
            i = max(j, i + 1)
        if runs:
            rep.add("C9", "AMBER", "options.json", "US", len(runs),
                    "no >=8-symbol no_chain alphabet runs",
                    f"{len(runs)} alphabetically clustered no_chain blocks "
                    f"(historical flap artifact): {'; '.join(runs[:3])}.")
    return sev


def _hits(vals, direction=1):
    n = len(vals)
    if not n:
        return 0, None
    wins = sum(1 for v in vals if (v > 0 if direction > 0 else v < 0))
    return n, round(100.0 * wins / n, 1)


def _score_cells(rep, dataset, label, sb, rows, direction=+1,
                 sections=None):
    """Compare one scoreboard block against its own rows. direction: +1 win
    means ret>0; -1 means ret<0 (breakdowns); 0 means per-row by section."""
    floors, red = [], []
    for w in ("w1", "w2", "w3", "w4", "now"):
        cell = sb.get(w)
        if not isinstance(cell, dict):
            continue
        col = f"ret_{w}" if w != "now" else "ret_now"
        min_s = cell.get("min_sessions", 0) if w == "now" else 0
        sel = [r for r in rows
               if num(r.get(col)) is not None
               and (w != "now" or (r.get("sessions_since") or 0) >= min_s)]
        if direction == 0:
            vals = [(num(r[col]), -1 if r.get("section") == "breakdowns" else 1)
                    for r in sel]
            n = len(vals)
            wins = sum(1 for v, d in vals if (v > 0 if d > 0 else v < 0))
            hit = round(100.0 * wins / n, 1) if n else None
        else:
            n, hit = _hits([num(r[col]) for r in sel], direction)
        sb_n, sb_hit = cell.get("n"), cell.get("hit_rate")
        if sb_n is not None and sb_n != n:
            red.append(f"{label}{w}: n {sb_n} shown vs {n} recomputed")
        elif (sb_hit is not None and hit is not None
              and abs(sb_hit - hit) > 1.05):
            red.append(f"{label}{w}: hit {sb_hit} shown vs {hit} recomputed")
        if sb_n is not None and 0 < sb_n < 30:
            floors.append(f"{label}{w} n={sb_n}")
    alphas = [sb.get(w, {}).get("median_alpha") for w in ("w1", "w2", "w3")
              if isinstance(sb.get(w), dict)]
    alphas = [a for a in alphas if num(a) is not None]
    neg = len(alphas) == 3 and all(a < 0 for a in alphas)
    return red, floors, neg


def c10_scoreboards(rep, profiles):
    """C10 — recompute the four trackers' scoreboards from their own rows.
    Historical: IBD's negative alpha shipped unflagged; options_picks n=0."""
    n_ok = 0
    for name in ("picks.json", "paper.json", "ibd.json", "options_picks.json"):
        p = profiles[name]
        x = p.extras
        sb, rows = x.get("scoreboard"), x.get("srows", [])
        if not isinstance(sb, dict):
            rep.add("C10", "RED", name, None, "absent", "scoreboard present",
                    f"{name} has no scoreboard block to audit.")
            continue
        red, floors, negs = [], [], []
        if name == "ibd.json":
            for sec, direction in (("bases", 1), ("breakdowns", -1), ("all", 0)):
                blk = sb.get(sec)
                if not isinstance(blk, dict):
                    continue
                sel = rows if sec == "all" else [r for r in rows
                                                 if r.get("section") == sec]
                r_, f_, n_ = _score_cells(rep, name, f"{sec}.", blk, sel,
                                          direction)
                red += r_
                floors += f_
                if n_:
                    negs.append(sec)
        elif name == "options_picks.json":
            # The engine grades by VERDICT (working/failed once
            # sessions_since >= 3), NOT by expiry — engine_options_picks
            # scoreboard(): done = verdict in (working, failed). Recomputing
            # against `expired` was a false RED (all 12 open rows carry
            # expired=false while 6 are verdict-graded).
            graded = [r for r in rows
                      if r.get("verdict") in ("working", "failed")]
            sb_n, sb_nt = sb.get("n"), sb.get("n_total")
            if sb_n is not None and sb_n != len(graded):
                red.append(f"n {sb_n} shown vs {len(graded)} "
                           f"verdict-graded rows")
            if sb_nt is not None and sb_nt != len(rows):
                red.append(f"n_total {sb_nt} shown vs {len(rows)} rows")
            pnl = [num(r.get("pnl_if_expiry_now")) for r in graded]
            pnl = [v for v in pnl if v is not None]
            sb_hit = num(sb.get("hit_rate"))
            if pnl and sb_hit is not None:
                hit = round(100.0 * sum(1 for v in pnl if v > 0) / len(pnl), 1)
                if abs(sb_hit - hit) > 1.05:
                    red.append(f"hit {sb_hit} shown vs {hit} recomputed "
                               f"from pnl_if_expiry_now")
            if sb_n is not None and 0 <= sb_n < 30:
                floors.append(f"n={sb_n}")
        else:
            r_, f_, n_ = _score_cells(rep, name, "", sb, rows, +1)
            red += r_
            floors += f_
            if n_:
                negs.append("scoreboard")
        clean = True
        if red:
            clean = False
            rep.add("C10", "RED", name, None, len(red), "recompute within 1pp",
                    f"{name} scoreboard disagrees with its own rows: "
                    f"{'; '.join(red[:3])}.")
        if floors:
            clean = False
            rep.add("C10", "AMBER", name, None, len(floors), "n >= 30 per cell",
                    f"{name}: inference floor - cells shown with n<30 "
                    f"({'; '.join(floors[:5])}); treat those hit-rates as "
                    f"anecdotes, not statistics.")
        if negs:
            clean = False
            rep.add("C10", "AMBER", name, None, ",".join(negs),
                    "W1..W3 median alpha not all negative",
                    f"{name}: negative-alpha streak - W1-W3 median alpha all "
                    f"below zero on {', '.join(negs)}; the strategy is "
                    f"currently subtracting value vs SPY.")
        if clean:
            n_ok += 1
    rep.ok_summary("C10", n_ok, "scoreboards consistent with their rows")


def c11_fx_depth(rep, profiles, parquet_path=None):
    """C11 — fx_series.parquet depth. z90 needs 250+ sessions per currency.
    Historical catch: the parquet wiped to 27 rows on 2026-07-19."""
    parquet_path = parquet_path or os.path.join(DATA, "fx_series.parquet")
    pairs = profiles["fx.json"].extras.get("pairs") or []
    legs = sorted({c for pr in pairs if pr for c in str(pr).split("/")})
    if not os.path.exists(parquet_path):
        rep.add("C11", "RED", "fx_series.parquet", None, "missing",
                ">=20,000 rows", "data/fx_series.parquet is missing.")
        return "RED"
    try:
        df = pd.read_parquet(parquet_path, columns=["symbol", "date"])
    except Exception as e:
        rep.add("C11", "RED", "fx_series.parquet", None, "unreadable",
                ">=20,000 rows", f"fx_series.parquet unreadable: "
                f"{type(e).__name__}.")
        return "RED"
    total = len(df)
    counts = df["symbol"].value_counts()
    thin = [f"{c} ({int(counts.get(c, 0))})" for c in legs
            if c != "USD" and counts.get(c, 0) < 250]
    if counts.get("USD", 0) == 0 and "USD" in legs:
        # some seeds store USD implicitly; only flag if entirely absent AND
        # other legs are also thin
        pass
    if total < 20000 or thin:
        rep.add("C11", "RED", "fx_series.parquet", None, total,
                ">=20,000 rows; >=250/currency",
                f"fx_series.parquet holds {total} rows"
                + (f"; currencies under the 250-session z90 floor: "
                   f"{', '.join(thin[:6])}" if thin else "")
                + " - the FX history is too shallow for z-scores.")
        return "RED"
    rep.add("C11", "OK", "fx_series.parquet", None, total,
            ">=20,000 rows; >=250/currency",
            f"{total} rows across {counts.size} currencies; all "
            f"{len(legs)} fx.json legs hold 250+ sessions.")
    return "OK"


def c12_sector_axis(rep, profiles):
    """C12 — GICS-11 sector coverage. rotation carries the axis; fundamentals
    and valuation inherit it by symbol join in the app."""
    smap = profiles["rotation.json"].extras.get("sector_map", {})
    p = profiles["rotation.json"]
    n_ok = 0
    per = defaultdict(lambda: [0, 0, 0])          # mkt -> [n, null, nongics]
    for sym, sec in smap.items():
        mkt = market_of(sym)
        per[mkt][0] += 1
        if not sec:
            per[mkt][1] += 1
        elif sec not in GICS11:
            per[mkt][2] += 1
    for mkt, (n, nulls, non) in sorted(per.items()):
        if mkt == "?" or n < 30:
            continue
        if pct(nulls, n) > 5:
            rep.add("C12", "RED", "rotation.json", mkt, nulls, "<=5% blank",
                    f"{nulls} of {n} {mkt} rows have no sector at all.")
        elif pct(non, n) > 5:
            rep.add("C12", "AMBER", "rotation.json", mkt, non,
                    "GICS-11 taxonomy",
                    f"{non} of {n} {mkt} rows carry a non-GICS-11 sector "
                    f"string - they fall off every sector board that groups "
                    f"by the 11 GICS names.")
        else:
            n_ok += 1
    for other in ("fundamentals.json", "valuation.json"):
        syms = profiles[other].extras.get("symbols", set())
        if not syms:
            continue
        missing = sum(1 for s in syms
                      if not smap.get(s) or smap.get(s) not in GICS11)
        frac = pct(missing, len(syms))
        if frac > 10:
            rep.add("C12", "AMBER", other, None, missing, "<=10% without "
                    "GICS-11 via rotation join",
                    f"{missing} of {len(syms)} {other} symbols resolve to no "
                    f"valid GICS-11 sector through the rotation join.")
        else:
            n_ok += 1
    rep.ok_summary("C12", n_ok, "sector-axis market checks")


def c13_verdict_coverage(rep, profiles):
    """C13 — informational: % null vdict per market on valuation.json."""
    x = profiles["valuation.json"].extras
    vn, vt = x.get("vdict_null", {}), x.get("vdict_n", {})
    total_n = sum(vt.values())
    total_null = sum(vn.values())
    worst = sorted(((pct(vn.get(m, 0), n), m) for m, n in vt.items()
                    if n >= 30), reverse=True)[:3]
    rep.add("C13", "OK", "valuation.json", None,
            f"{pct(total_null, total_n):.0f}% null",
            "informational",
            f"vdict is null on {total_null} of {total_n} rows "
            f"({pct(total_null, total_n):.0f}%); thinnest markets: "
            + ", ".join(f"{m} {f:.0f}%" for f, m in worst) + ".")


def _region_cap_counts(rows, dmap, split):
    """(live, wcap_of) — the browser-style per-market (n, cap) tally shared by
    C14 and C16, and the symbol -> w_cap lookup behind it.

    `live[market] = [n, cap]` drops every `dmap` (fungible duplicate) symbol
    and scales the rest by `share_classes.weights()`: an A+H line's cap is its
    class share of the company (`split[sym].w_cap`), everything else weight
    1.0 — including every symbol when `split` is empty, so this reproduces the
    plain de-duplicated sum a tape with no A+H split ever had. This is the same
    frame share_classes.weighted_view() builds for every other total on the
    tape; kept as a lookup dict here (rather than calling weighted_view
    directly) so the existing per-row loops in C14 and C16 only need one new
    multiply, not a restructure.
    """
    syms = [r.get("symbol") for r in rows]
    wcap, _ = share_classes.weights(pd.DataFrame({"symbol": syms}), split)
    wcap_of = dict(zip(syms, wcap))
    live = {}
    for r, sym in zip(rows, syms):
        if sym in dmap or r.get("ls"):
            continue                                # exactly what dropDupes does (dups + stopped lines)
        mkt = canon_mkt(r.get("region") or "United States")
        cap = (num(r.get("mcap")) or 0.0) * wcap_of.get(sym, 1.0)
        a = live.setdefault(mkt, [0, 0.0])
        a[0] += 1
        a[1] += cap
    return live, wcap_of


def c14_cross_tab_totals(rep, profiles):
    """C14 — the same country, the same size, on both tabs.

    Keyed to 2026-09-04: ② Markets showed the US at $105.18T over 3,602 names
    while ① Macro showed $88.91T over 3,446, because the cross-listing flags in
    dup_lines.json were applied at the Countries board alone and every sector
    board summed Alphabet's two share classes and the New York ADRs of TSMC, SK
    hynix, ASML, Tencent, HSBC and Novartis on top of their home lines. Both
    boards recompute their aggregates in the BROWSER out of rotation.json, so
    neither one is protected by the de-duplication the pipeline does on its own
    sector rows — which is exactly why it went unnoticed for so long: every JSON
    file involved was individually right.

    Two identities, both computed the way the front end computes them:

      A. rotation.json de-duplicated, summed per market, must land within 2% of
         fundamentals.json market_totals — the pipeline's own de-duplicated
         answer to the same question. A board that has stopped de-duplicating
         diverges by the whole cross-listed stack (15.5% on the US), so 2%
         separates a real regression from the coverage gap that legitimately
         exists between the two universes.
      B. country_macro.json's nominal GDP must be the same number gdp.json
         carries, because the Countries face divides market cap by one and the
         Gauges face prints the other. Taiwan shipped a 2021 ECONOMICS print,
         $774.7bn, against a 2025 DGBAS $855bn — 9.4% apart on two faces of one
         tab. Levels only: the change ladder stays on the vendor's history by
         design and is not compared here.

      C. home.json's world board must carry the SAME market size as A — cap,
         company count and cap-weighted 1M. Added 2026-09-04, keyed to the ⓪
         Home tab reading India at $5.1T while ② Markets read $4.94T: Home was
         headlining world_cap's `by_exchange` figure, everything quoted on that
         exchange above $50M (3,101 India lines), under the same "$X T" label
         the other two faces use for the covered tape (1,063 lines). Three
         faces, three definitions, one label. A and C together mean the size of
         a country is now one number on this platform or the suite goes RED.
      D. rotation.json's OWN precomputed `regions[m].cap`/`.n` must equal the
         de-duplicated recompute of its own rows. This is the upstream of C: the
         engine used to aggregate the raw tape, so the United States region read
         $106.17T against a true $89.92T (+18.1%) and Spain's cap-weighted 1M
         carried the wrong SIGN. app.js never read those fields — it recomputes
         — which is exactly why it survived: the only consumer was build_home.py.
    """
    def load(name):
        try:
            with open(os.path.join(WEB, name)) as fh:
                return _expand(json.load(fh))
        except Exception:                          # noqa: BLE001
            return None

    rot, fund = load("rotation.json"), load("fundamentals.json")
    dups = load("dup_lines.json")
    n_ok = 0
    live, dmap, split, wcap_of = {}, {}, {}, {}   # filled by A; C, D and C16 read them

    # ---- A. de-duplicated cap per market, browser-style vs pipeline ---------
    # Same weights every total on the tape now uses (share_classes.weights):
    # drop fungible duplicates (`symbols`), then scale an A+H line's cap by its
    # class share (`split[sym].w_cap`) instead of counting it whole. A tape
    # with no `split` key (pre-rebuild, or this fixture) maps every symbol to
    # weight 1.0, so this recompute reproduces the old plain de-duplicated sum
    # exactly until the split ships.
    if not rot or not fund or not dups:
        rep.add("C14", "AMBER", "rotation/fundamentals/dup_lines", None,
                "missing", "all three present",
                "One of rotation.json, fundamentals.json or dup_lines.json did "
                "not load; the cross-tab cap identity was not tested.")
    else:
        dmap = dups.get("symbols") or {}
        split = dups.get("split") or {}
        if not dmap:
            rep.add("C14", "RED", "dup_lines.json", None, 0, ">0 duplicate lines",
                    "dup_lines.json is empty, so every board on both tabs is "
                    "summing cross-listings into its cap totals.")
        live, wcap_of = _region_cap_counts(rot.get("rows") or [], dmap, split)
        totals = fund.get("market_totals") or {}
        off = []
        for mkt, ref in totals.items():
            have = live.get(canon_mkt(mkt))
            want = num(ref.get("cap"))
            if not have or not want or not have[1]:
                continue
            gap = 100.0 * (have[1] - want) / want
            if abs(gap) > 2.0:
                off.append(f"{mkt} {have[1]/1e12:.2f}T vs {want/1e12:.2f}T "
                           f"({gap:+.1f}%)")
            else:
                n_ok += 1
        if off:
            rep.add("C14", "RED", "rotation vs fundamentals", None, len(off),
                    "<=2% per market",
                    f"{len(off)} market(s) whose de-duplicated rotation cap "
                    f"disagrees with the pipeline's market_totals by more than "
                    f"2% — the boards and the engine are not counting the same "
                    f"companies: " + "; ".join(off[:5]) + ".")

    # ---- B. one GDP per country across both faces of the Macro tab ---------
    cm, gd = load("country_macro.json"), load("gdp.json")
    if not cm or not gd:
        rep.add("C14", "AMBER", "country_macro/gdp", None, "missing",
                "both present",
                "country_macro.json or gdp.json did not load; the GDP "
                "denominator identity was not tested.")
    else:
        gmk = gd.get("markets") or {}
        bad = []
        for mkt, r in (cm.get("markets") or {}).items():
            a, b = num(r.get("gdp_usd")), num((gmk.get(mkt) or {}).get("gdp_usd"))
            if not a or not b:
                continue
            gap = 100.0 * (a - b) / b
            if abs(gap) > 1.0:
                bad.append(f"{mkt} {a/1e12:.3f}tn vs {b/1e12:.3f}tn "
                           f"({gap:+.1f}%, print {str(r.get('gdp_usd_asof'))[:4]})")
            else:
                n_ok += 1
        if bad:
            rep.add("C14", "RED", "country_macro vs gdp.json", None, len(bad),
                    "<=1% per market",
                    f"{len(bad)} market(s) carry a different nominal GDP on the "
                    f"Gauges face than the Countries face divides market cap by: "
                    + "; ".join(bad[:5]) + ".")
    # ---- C. Home's world board is the same tape as A ----------------------
    # ---- D. rotation's own region precompute is that tape too -------------
    home, rot2 = load("home.json"), rot
    if not rot2 or not live:
        rep.add("C14", "AMBER", "home.json/rotation", None, "missing", "present",
                "rotation.json or dup_lines.json did not load; the Home-tab and "
                "region-precompute size identities were not tested.")
    else:
        # `live` is built in A above: symbol de-duplicated, per market.
        # Recompute the cap-weighted 1M the way engine_rotation does it —
        # begin-of-window FULL cap, cap/(1+r) — so a basis change is caught too.
        wr = {}
        for r in rot2.get("rows") or []:
            sym = r.get("symbol")
            if sym in dmap or r.get("ls"):          # stopped lines leave the aggregates too
                continue
            mkt = canon_mkt(r.get("region") or "United States")
            v, c = num(r.get("r_1m")), num(r.get("mcap"))
            if v is None or not c or c <= 0:
                continue
            c *= wcap_of.get(sym, 1.0)          # class share, same as A's live[]
            g = 1 + v / 100.0
            if g <= 0.02:
                continue
            a = wr.setdefault(mkt, [0.0, 0.0])
            a[0] += v * (c / g)
            a[1] += c / g
        ROT_OF = {"US": "United States"}
        bad_c, bad_d = [], []
        for m in (home or {}).get("markets") or []:
            mkt = canon_mkt(ROT_OF.get(m.get("id"), m.get("id")))
            have = live.get(mkt)
            if not have:
                continue
            hc, hn = num(m.get("cap_usd")), m.get("n")
            if hc and have[1] and abs(hc - have[1]) / have[1] > 0.005:
                bad_c.append(f"{m.get('id')} cap {hc/1e12:.2f}T vs {have[1]/1e12:.2f}T")
            elif hn and hn != have[0]:
                bad_c.append(f"{m.get('id')} n {hn} vs {have[0]}")
            else:
                n_ok += 1
            w = wr.get(mkt)
            hm = num((m.get("r") or {}).get("m1"))
            # home.json stores the return at ONE decimal, so half a display
            # digit (0.05) is rounding, not disagreement. 0.075 leaves that
            # alone and still catches what this is for: a basis change, which
            # moved these cells by 2-6pp when the heat matrix was on today's
            # free float instead of begin-of-window full cap.
            if w and w[1] and hm is not None and abs(hm - w[0] / w[1]) > 0.075:
                bad_c.append(f"{m.get('id')} 1M {hm:+.2f}% vs {w[0]/w[1]:+.2f}%")
        if bad_c:
            rep.add("C14", "RED", "home.json vs rotation", None, len(bad_c),
                    "cap<=0.5%, n and 1M exact",
                    f"{len(bad_c)} market(s) where the Home world board states a "
                    f"different size or return than the same country's row on "
                    f"Markets and Macro: " + "; ".join(bad_c[:5]) + ".")
        for mkt, ref in (rot2.get("regions") or {}).items():
            have = live.get(canon_mkt(mkt))
            if not have:
                continue
            rc, rn = num(ref.get("cap")), ref.get("n")
            if rc and have[1] and abs(rc - have[1]) / have[1] > 0.005:
                bad_d.append(f"{mkt} cap {rc/1e12:.2f}T vs {have[1]/1e12:.2f}T "
                             f"({100*(rc-have[1])/have[1]:+.1f}%)")
            elif rn and rn != have[0]:
                bad_d.append(f"{mkt} n {rn} vs {have[0]}")
            else:
                n_ok += 1
        if bad_d:
            rep.add("C14", "RED", "rotation.json regions", None, len(bad_d),
                    "<=0.5% vs its own de-duplicated rows",
                    f"{len(bad_d)} region aggregate(s) in rotation.json do not "
                    f"match a de-duplicated sum of that file's own rows — the "
                    f"engine has stopped dropping cross-listings, and everything "
                    f"build_home.py draws from it is inflated: "
                    + "; ".join(bad_d[:5]) + ".")

    # ---- E. one FX rate per currency across the envelopes that carry one ----
    # app.js reads `rotation.json fx[region] || fundamentals.json fx[market]`,
    # so whichever envelope is in memory decides the rate — and the two are
    # written by different steps of the nightly. Measured 2026-09-04 before
    # both were rebuilt in one pass: JPY 155.812 against 157.229, 0.91% apart,
    # which moves every local-currency market cap on a Japanese name by ~1%
    # depending only on whether the user had visited Markets first. Nothing is
    # wrong with either number in isolation; they are simply hours apart, which
    # is precisely the failure C14 exists to catch.
    if rot and fund:
        rfx, ffx = rot.get("fx") or {}, fund.get("fx") or {}
        off = []
        for mkt, a in rfx.items():
            b = ffx.get(mkt) or ffx.get("US" if mkt == "United States" else mkt)
            pa = num((a or {}).get("per_usd"))
            pb = num((b or {}).get("per_usd"))
            if not pa or not pb:
                continue
            gap = 100.0 * (pa - pb) / pb
            if abs(gap) > 0.25:
                off.append(f"{mkt} {(a or {}).get('ccy')} {pa:g} vs {pb:g} "
                           f"({gap:+.2f}%)")
            else:
                n_ok += 1
        if off:
            rep.add("C14", "AMBER", "rotation vs fundamentals fx", None,
                    len(off), "<=0.25% per currency",
                    f"{len(off)} currency rate(s) differ between the two "
                    f"envelopes app.js falls back across, so a local-currency "
                    f"figure changes with which tab was opened first: "
                    + "; ".join(off[:5]) + ".")

    rep.ok_summary("C14", n_ok, "cross-tab identity checks")


# ---------------------------------------------------------------- reporting

def c15_session_coverage(rep, path=None):
    """C15 — per-session bar coverage (2026-09-06). Reads the report that
    pipeline/coverage_check.py writes right after fetch_today_tv in the close
    run: any trailing session under 90% of its trailing-20 median is AMBER here
    (the run itself already shouted; this puts it on the QA table). Never RED —
    a thin session is repaired by a targeted websocket backfill, not by
    withholding a publish. Historical catch: 2026-07-16, 2,973 of ~3,575 US
    names and no benchmarks row at all, unnoticed for seven weeks."""
    path = path or os.path.join(DATA, "run_state", "coverage_report.json")
    if not os.path.exists(path):
        rep.add("C15", "OK", "ohlcv.parquet", None, "no report", "informational",
                "coverage_check.py has not run yet — no coverage_report.json to read.")
        return
    try:
        with open(path) as fh:
            r = json.load(fh)
    except Exception as e:
        rep.add("C15", "AMBER", "ohlcv.parquet", None, "unreadable", "-",
                f"coverage_report.json unreadable: {e}")
        return
    floor, lb = r.get("floor", 0.9), r.get("lookback", 20)
    n_clean = 0
    for label, st in r.get("stores", {}).items():
        ds = os.path.basename(st.get("path") or label)
        if st.get("error"):
            rep.add("C15", "AMBER", ds, None, "unreadable", "-",
                    f"coverage_check could not read the store: {st['error']}")
            continue
        thin = st.get("thin") or []
        if not thin:
            n_clean += 1
            continue
        worst = min(thin, key=lambda t: t.get("ratio", 0))
        rep.add("C15", "AMBER", ds, None, f"{len(thin)} thin",
                f">= {floor:.0%} of trailing-{lb} median",
                f"{len(thin)} thin session(s) in the trailing {r.get('sessions_checked')} "
                f"(to {r.get('end_session')}): worst {worst['session']} at {worst['count']} "
                f"symbols, {worst.get('ratio', 0):.0%} of its baseline. Backfill via "
                f"tv_ws_history.pull_daily; see coverage_report.json.")
    rep.ok_summary("C15", n_clean, "bar stores with full per-session coverage")


def c17_sovereign_bad_prints(rep, parquet_path=None, macro_path=None):
    """C17 — vendor bad prints in the sovereign yield history (2026-09-25).

    RED, one row per symbol, for every TVC:{ISO}{tenor} whose despiked series
    carries a >=100bp one-session step inside the last yield_guard.WINDOW
    sessions: a sovereign yield does not move that far in a session outside a
    crisis, and a step that does not revert is the vendor re-pointing the
    symbol. Historical catch: TVC:TW10Y 1.92% -> 3.34% and TVC:TW02Y 1.66% ->
    4.50% on 2026-09-24, which Home read as 'Taiwan 2.78% +150bp' and 21/22
    markets with a higher 10Y. The verdict says whether country_macro.json is
    withholding the tenor's changes (its <key>_suspect) or still shipping them.

    AMBER for a one-bar spike that reverted inside the window (TVC:NL02Y 9.35%
    between 3.22% and 3.24% on 2026-09-11): despike() drops it before any change
    is taken, so nothing leaks, but the feed printed it and it is named here."""
    parquet_path = parquet_path or os.path.join(DATA, "macro_history.parquet")
    macro_path = macro_path or os.path.join(WEB, "country_macro.json")
    if not os.path.exists(parquet_path):
        rep.add("C17", "AMBER", "macro_history.parquet", None, "missing", "-",
                "data/macro_history.parquet is missing; sovereign bad prints not checked.")
        return
    try:
        df = pd.read_parquet(parquet_path, columns=["symbol", "date", "close"])
    except Exception as e:
        rep.add("C17", "AMBER", "macro_history.parquet", None, "unreadable", "-",
                f"macro_history.parquet unreadable: {type(e).__name__}.")
        return
    rows = {}
    try:
        with open(macro_path) as fh:
            rows = {r.get("iso"): r for r in (json.load(fh).get("markets") or {}).values()}
    except Exception:
        pass
    df = df[df["symbol"].map(yield_guard.is_tenor)].dropna(subset=["close"])
    df["date"] = pd.to_datetime(df["date"])
    thr, win = yield_guard.STEP, yield_guard.WINDOW
    n_ok, spiked = 0, []
    for sym, g in df.sort_values("date").groupby("symbol"):
        s = g.set_index("date")["close"]
        mask = yield_guard.spikes(s)
        recent = mask.iloc[-win:]
        for d in recent[recent].index:
            i = s.index.get_loc(d)
            spiked.append(f"{sym} {d.date().isoformat()} {s.iloc[i]:.2f}% "
                          f"(between {s.iloc[i - 1]:.2f}% and {s.iloc[i + 1]:.2f}%)")
        step = yield_guard.recent_step(s[~mask])
        if not step:
            n_ok += not recent.any()
            continue
        iso, tenor = sym[4:-3], sym[-3:]
        row = rows.get(iso) or {}
        key = f"c_{tenor}"
        live_chg = [h for h, v in (row.get(f"{key}_chg") or {}).items() if v is not None]
        if row.get(f"{key}_suspect") and not live_chg:
            guard = f"country_macro.json withholds its changes ({key}_suspect)."
        elif row:
            guard = (f"country_macro.json is STILL SHIPPING its changes ({', '.join(live_chg[:4])}) "
                     "— re-run fetch_country_macro.py.")
        else:
            guard = "no country_macro.json row carries this ISO."
        rep.add("C17", "RED", "macro_history.parquet", iso, f"{step['bp']:+d}bp",
                f"< {thr * 100:.0f}bp per session (last {win})",
                f"{sym} jumped {step['before']:.2f}% -> {step['after']:.2f}% on {step['date']} "
                f"({step['bp']:+d}bp in one session) and has not reverted — a vendor "
                f"re-point, not a market move. {guard}")
    if spiked:
        rep.add("C17", "AMBER", "macro_history.parquet", None, f"{len(spiked)} spike(s)",
                f"< {thr * 100:.0f}bp from both neighbours",
                "One-bar sovereign spike(s) that reverted — dropped by despike() before any "
                "change is taken, so nothing leaks; the feed printed them: " + "; ".join(spiked[:8]))
    rep.ok_summary("C17", n_ok, "sovereign yield series with no >=100bp one-session move")


# A+H's own domicile does not always match where the line trades (China
# Mobile's A-share is domiciled in Hong Kong), and three markets spell their
# domicile differently than their market key. Everywhere else domicile ==
# market key. Same table fetch_world_cap.py keeps as DOM_NAME, inverted.
DOM_TO_MKT = {"United States": "US", "United Kingdom": "UK", "South Korea": "Korea"}


def c16_share_class_twins(rep, profiles=None, rotation_path=None,
                          dup_lines_path=None, identity_path=None):
    """C16 — A+H share-class integrity (2026-09-17): the audit share_classes.py
    itself asks for. Independent of C14 — reads dup_lines.json and the new
    data/identity_lines.json (the per-line desc/dom/logoid/shs/mcap
    fetch_fundamentals keeps for exactly this purpose) and re-derives, from
    scratch and offline, which A+H pairs SHOULD be linked and whether the ones
    that are link up cleanly. Keyed to the measurement that motivated the
    split: 21 A+H pairs whose Hong Kong line never matched its China twin
    (counted twice, $366B) and ONEOK's Milan line (MIL:1OKE, 4.7% of Italy), a
    foreign secondary listing of NYSE:OKE never flagged a duplicate because
    both carry an empty TradingView logoid — the same failure, company-wide
    instead of share-class-wide.

    Findings:
      RED   unlinked A+H pair        a Hong Kong 'Class H' line and a China
                                      line, same normalised name and domicile,
                                      neither in dup_lines.json's `symbols` nor
                                      `split`: both count the company whole,
                                      so it is double-counted across markets.
      RED   undeduplicated foreign
            secondary                 a line whose domicile maps to a
                                      DIFFERENT covered market that holds a
                                      same-name line within 5% of its cap,
                                      neither flagged a duplicate. Hong
                                      Kong/China pairs are excluded — that is
                                      the unlinked-pair rule's job, and they
                                      are genuine separate share classes to be
                                      SPLIT, not fungible dups to be dropped.
      RED   undeduplicated home-
            market line               a counted line whose same-market twin
                                      (same group key, same name, caps
                                      within 1%) is counted too, or was kept
                                      in favour of a line in ANOTHER market.
      RED   split weights broken     a `split` pair whose w_lvl does not sum
                                      to 1, whose w_cap is not positive, or
                                      whose class caps do not sum back to the
                                      home line's own cap within 2% (the
                                      pipeline scales class caps to company
                                      cap, so this should be ~exact).
      AMBER null float               a kept line >=1% of its region's
                                      de-duplicated cap with a null float_pct
                                      and no float_overrides.FLOAT_OVERRIDES
                                      entry: engine_rotation fills it to 100%,
                                      overstating investable float for a
                                      state-controlled or closely held name.
      AMBER fallback (informational) how many A+H pairs the pipeline found
                                      but could not split, and why; these
                                      count whole, at home, under the
                                      pre-split rule.

    Missing data/identity_lines.json (true before the first post-split
    rebuild) is not a failure — AMBER, and the whole audit sits out, exactly
    like C14's own missing-envelope branches. Offline, no network calls.
    """
    rotation_path = rotation_path or os.path.join(WEB, "rotation.json")
    dup_lines_path = dup_lines_path or os.path.join(WEB, "dup_lines.json")
    identity_path = identity_path or os.path.join(DATA, "identity_lines.json")

    def load(path):
        try:
            with open(path) as fh:
                return json.load(fh)
        except Exception:                                  # noqa: BLE001
            return None

    identity = load(identity_path)
    if not identity or not identity.get("rows"):
        rep.add("C16", "AMBER", "identity_lines.json", None, "missing",
                "present",
                "identity_lines.json is missing — the A+H twin/foreign-"
                "secondary audit was skipped. Written by fetch_fundamentals; "
                "expected at data/identity_lines.json from the next rebuild.")
        return

    rot, dup_lines = load(rotation_path), load(dup_lines_path)
    if not rot or not dup_lines:
        rep.add("C16", "AMBER", "rotation.json/dup_lines.json", None,
                "missing", "both present",
                "rotation.json or dup_lines.json did not load; the A+H twin "
                "audit was not tested.")
        return

    cols = identity.get("cols") or ["market", "dom", "logoid", "desc", "shs", "mcap"]
    lines = {sym: dict(zip(cols, vals))
             for sym, vals in (identity.get("rows") or {}).items()
             if isinstance(vals, (list, tuple)) and len(vals) == len(cols)}

    dmap = dup_lines.get("symbols") or {}
    split = dup_lines.get("split") or {}
    fallback = dup_lines.get("fallback") or []
    n_ok = 0

    # ---- RED: unlinked A+H pair ----------------------------------------
    by_name_cn = {}
    for sym, row in lines.items():
        if row.get("market") == share_classes.CN:
            by_name_cn.setdefault((share_classes.norm_name(row.get("desc")),
                                   row.get("dom")), []).append(sym)
    unlinked = []
    for sym, row in lines.items():
        if row.get("market") != share_classes.HK or sym in dmap or sym in split:
            continue
        nm = share_classes.norm_name(row.get("desc"))
        h_marked = share_classes.is_h_line(row.get("desc"))
        lg = row.get("logoid") or ""
        for c in by_name_cn.get((nm, row.get("dom")), []):
            if c in dmap or c in split:
                continue
            # Same rule as share_classes.link_share_classes: a 'Class H'
            # marker OR a shared logoid (Sanhua 2050.HK carries no marker).
            if not (h_marked or (lg and lg == (lines[c].get("logoid") or ""))):
                continue
            unlinked.append((sym, c, num(row.get("mcap")) or 0.0))
    if unlinked:
        hk_total = sum(m for _, _, m in unlinked)
        ex = "; ".join(f"{h}/{c}" for h, c, _ in unlinked[:8])
        more = f" (+{len(unlinked) - 8} more)" if len(unlinked) > 8 else ""
        rep.add("C16", "RED", "A+H unlinked pairs", None, len(unlinked),
                "0 unlinked A+H pairs",
                f"{len(unlinked)} Hong Kong H-share line(s) share a "
                f"normalised name and domicile with a China A-share line and "
                f"neither is in dup_lines.json's symbols or split map, so "
                f"both count the company whole (${hk_total / 1e9:.1f}B of "
                f"Hong Kong-line cap double-counted): " + ex + more + ".")
    else:
        n_ok += 1

    # ---- RED: undeduplicated foreign secondary -------------------------
    by_name_mkt = {}
    for sym, row in lines.items():
        by_name_mkt.setdefault((share_classes.norm_name(row.get("desc")),
                                row.get("market")), []).append(sym)
    AH_PAIR = {share_classes.HK, share_classes.CN}
    foreign, seen = [], set()
    for sym, row in lines.items():
        if sym in dmap:
            continue
        mkt = row.get("market")
        home_mkt = DOM_TO_MKT.get(row.get("dom"), row.get("dom"))
        if home_mkt == mkt or {home_mkt, mkt} == AH_PAIR:
            continue                    # A+H is the unlinked-pair rule's job
        cap = num(row.get("mcap"))
        if not cap or cap <= 0:
            continue
        nm = share_classes.norm_name(row.get("desc"))
        shs = num(row.get("shs"))
        for other in by_name_mkt.get((nm, home_mkt), []):
            if other == sym or other in dmap:
                continue
            ocap = num(lines[other].get("mcap"))
            if not ocap or ocap <= 0:
                continue
            # Caps within 5% OR the SAME TradingView share count. The cap half
            # of this test was blind to the failure it exists to catch: on
            # 2026-09-17 twenty US/Canada pairs sat 5-9% apart mid-session,
            # because TradingView refreshes a US line's cap intraday and a
            # Toronto line's only after the close, and C16 passed every one of
            # them while the tape double-counted ~$40B. A share count does not
            # move with the clock — see fetch_fundamentals.DUP_SANITY.
            oshs = num(lines[other].get("shs"))
            same_shs = bool(shs and oshs and shs == oshs)
            if not same_shs and abs(cap - ocap) / ocap > 0.05:
                continue
            key = tuple(sorted((sym, other)))
            if key in seen:
                continue
            seen.add(key)
            foreign.append((sym, mkt, other, lines[other].get("market")))
    if foreign:
        ex = "; ".join(f"{a} ({ma}) / {b} ({mb})" for a, ma, b, mb in foreign[:8])
        more = f" (+{len(foreign) - 8} more)" if len(foreign) > 8 else ""
        rep.add("C16", "RED", "foreign secondary listings", None, len(foreign),
                "0 undeduplicated foreign secondaries",
                f"{len(foreign)} line(s) are a foreign secondary listing of a "
                f"company already counted whole in its home market (same "
                f"normalised name, caps within 5%), un-flagged in "
                f"dup_lines.json symbols: " + ex + more + ".")
    else:
        n_ok += 1

    # ---- RED: undeduplicated home-market line --------------------------
    # The test above only looks at a line listed OUTSIDE its domicile, so a
    # line at home that carries the company's whole cap and was left out of
    # its group counted twice where nothing looked. Replayed 2026-10-24 on
    # the 10-23 tape with every US cap 6% higher: TECK-A.TO (Teck's thin A
    # class, priced at the company's cap, 0% from TECK-B.TO) and QSP-UN.TO
    # (Restaurant Brands' exchangeable LP units, 0.3% from QSR.TO) both
    # stayed in Canada's total because the US line anchored the group.
    # Same group key, name test and 1% window as fetch_fundamentals' own
    # same-market test: a counted line is the company twice when its twin
    # is counted too, or was dropped in favour of a line in ANOTHER market.
    def group_key(row):
        lg = row.get("logoid") or ""
        if lg:
            return lg
        nm = share_classes.norm_name(row.get("desc"))
        return f"name:{nm}|{row.get('dom')}" if nm else ""

    by_key_mkt = {}
    for sym, row in lines.items():
        k = group_key(row)
        if k and sym not in split and (num(row.get("mcap")) or 0) > 0:
            by_key_mkt.setdefault((k, row.get("market")), []).append(sym)
    twins, seen = [], set()
    for (_, mkt), syms in by_key_mkt.items():
        for a in syms:
            if a in dmap:
                continue
            acap = num(lines[a].get("mcap"))
            for b in syms:
                # b kept in this market may be kept AS a; a kept market we
                # cannot read (True) is not evidence either way.
                if b == a or (b in dmap and (dmap[b] == mkt
                                             or not isinstance(dmap[b], str))):
                    continue
                bcap = num(lines[b].get("mcap"))
                if (abs(acap - bcap) / bcap > 0.01
                        or not share_classes.same_company_name(
                            lines[a].get("desc"), lines[b].get("desc"))):
                    continue
                key = tuple(sorted((a, b)))
                if key not in seen:
                    seen.add(key)
                    twins.append((a, b, mkt, acap))
    if twins:
        ex = "; ".join(f"{a} / {b} ({m})" for a, b, m, _ in twins[:8])
        more = f" (+{len(twins) - 8} more)" if len(twins) > 8 else ""
        rep.add("C16", "RED", "home-market duplicate lines", None, len(twins),
                "0 undeduplicated home-market lines",
                f"{len(twins)} counted line(s) are the same company as another "
                f"line in the same market (same TradingView group, same name, "
                f"caps within 1%) that is counted too or was kept in another "
                f"market, so the company counts twice "
                f"(${sum(c for *_, c in twins) / 1e9:.1f}B): " + ex + more + ".")
    else:
        n_ok += 1

    # ---- RED: split weights broken --------------------------------------
    bad_split, seen_pairs = [], set()
    for sym, info in split.items():
        twin = info.get("twin")
        if isinstance(twin, (list, tuple)):
            twin = twin[0] if twin else None
        if not twin or twin not in split:
            continue
        key = tuple(sorted((sym, twin)))
        if key in seen_pairs:
            continue
        seen_pairs.add(key)
        peer = split[twin]
        w_lvl_sum = (num(info.get("w_lvl")) or 0.0) + (num(peer.get("w_lvl")) or 0.0)
        w_caps = [num(info.get("w_cap")), num(peer.get("w_cap"))]
        reasons = []
        if abs(w_lvl_sum - 1.0) > 0.001:
            reasons.append(f"Σw_lvl={w_lvl_sum:.4f}")
        if any(wc is not None and wc <= 0 for wc in w_caps):
            reasons.append("w_cap<=0")
        home_mkt = info.get("home")
        home_sym = sym if (lines.get(sym) or {}).get("market") == home_mkt else twin
        home_cap = num((lines.get(home_sym) or {}).get("mcap"))
        class_sum = None
        for s in (sym, twin):
            c, wc = num((lines.get(s) or {}).get("mcap")), num(split[s].get("w_cap"))
            if c is not None and wc is not None:
                class_sum = (class_sum or 0.0) + c * wc
        if class_sum is not None and home_cap:
            gap = abs(class_sum - home_cap) / home_cap
            if gap > 0.02:
                reasons.append(f"Σclass_cap {gap:+.1%} vs home")
        if reasons:
            bad_split.append((sym, twin, reasons))
    if bad_split:
        ex = "; ".join(f"{a}/{b} [{', '.join(r)}]" for a, b, r in bad_split[:8])
        rep.add("C16", "RED", "split weights", None, len(bad_split),
                "Σw_lvl=1±0.001, w_cap>0, Σclass_cap=home±2%",
                f"{len(bad_split)} A+H split pair(s) have broken class "
                f"weights, so a total scaled by w_cap/w_lvl is wrong for that "
                f"company: " + ex + ".")
    else:
        n_ok += 1

    # ---- AMBER: null float on a line that matters ------------------------
    live, wcap_of = _region_cap_counts(rot.get("rows") or [], dmap, split)
    null_float = []
    for r in rot.get("rows") or []:
        sym = r.get("symbol")
        if sym in dmap or sym in FLOAT_OVERRIDES or r.get("float_pct") is not None:
            continue
        mkt = canon_mkt(r.get("region") or "United States")
        region_cap = (live.get(mkt) or [0, 0.0])[1]
        cap = (num(r.get("mcap")) or 0.0) * wcap_of.get(sym, 1.0)
        if region_cap and cap / region_cap >= 0.01:
            null_float.append((sym, mkt, 100.0 * cap / region_cap))
    if null_float:
        null_float.sort(key=lambda t: -t[2])
        ex = "; ".join(f"{s} {mkt} {sh:.1f}% of region cap"
                       for s, mkt, sh in null_float[:8])
        more = f" (+{len(null_float) - 8} more)" if len(null_float) > 8 else ""
        rep.add("C16", "AMBER", "float_pct coverage", None, len(null_float),
                "0 kept lines >=1% of region cap with null float and no override",
                f"{len(null_float)} line(s) are >=1% of their region's "
                f"de-duplicated cap with a null float_pct and no "
                f"float_overrides.FLOAT_OVERRIDES entry — engine_rotation "
                f"fills these to 100% float: " + ex + more + ".")
    else:
        n_ok += 1

    # ---- AMBER: fallback count, informational -----------------------------
    why_counts = Counter(f.get("why") for f in fallback)
    reasons = ", ".join(f"{why} x{n}" for why, n in why_counts.most_common()) or "none"
    rep.add("C16", "AMBER", "share-class fallbacks", None, len(fallback),
            "informational",
            f"{len(fallback)} A+H pair(s) fell back to the pre-split rule "
            f"(counted whole, at home) because their share data could not "
            f"carry a class split: {reasons}.")

    # ---- AMBER: splits resting on SCALED share counts, informational ------
    # link_share_classes scales class caps to the home line's company cap.
    # Where TradingView's per-class counts summed far from it (a stale count
    # after a placement or bonus issue, unlisted domestic shares) the split is
    # an estimate — BoCom's 2025 A-share placement is missing from its A count,
    # so its H piece reads high. Named here so the estimate is visible.
    try:
        with open(os.path.join(ROOT, "data", "share_class_report.json")) as fh:
            _scr = json.load(fh)
    except Exception:                                        # noqa: BLE001
        _scr = {}
    _scaled = sorted((s for s in (_scr.get("split") or [])
                      if s.get("ratio") is not None and abs(s["ratio"] - 1) > 0.10),
                     key=lambda s: -(s.get("h_cap") or 0))
    if _scaled:
        ex = "; ".join(f"{s['h']}/{s['a']} {s['ratio']:.2f}x" for s in _scaled[:8])
        more = f" (+{len(_scaled) - 8} more)" if len(_scaled) > 8 else ""
        rep.add("C16", "AMBER", "share-class scaled splits", None, len(_scaled),
                "informational",
                f"{len(_scaled)} A+H split(s) rest on share counts that summed to "
                f"more than 10% away from company cap before scaling, so their "
                f"Hong Kong/China division is an estimate: " + ex + more + ".")

    rep.ok_summary("C16", n_ok, "A+H share-class integrity checks")


def print_table(checks, summary):
    w = {"id": 4, "sev": 6, "ds": 26, "mkt": 12, "meas": 16}
    line = (f"{'ID':<{w['id']}} {'SEV':<{w['sev']}} {'DATASET':<{w['ds']}} "
            f"{'MARKET':<{w['mkt']}} {'MEASURED':<{w['meas']}} VERDICT")
    print(line)
    print("-" * min(len(line) + 60, 140))
    order = {"RED": 0, "AMBER": 1, "OK": 2}
    for c in sorted(checks, key=lambda c: (order[c["severity"]],
                                           c["id"], str(c["dataset"]))):
        v = c["verdict"]
        if len(v) > 84:
            v = v[:81] + "..."
        print(f"{c['id']:<{w['id']}} {c['severity']:<{w['sev']}} "
              f"{str(c['dataset'])[:w['ds']]:<{w['ds']}} "
              f"{str(c['market'] or '-')[:w['mkt']]:<{w['mkt']}} "
              f"{str(c['measured'])[:w['meas']]:<{w['meas']}} {v}")
    print("-" * 60)
    print(f"RED {summary['red']}  AMBER {summary['amber']}  OK {summary['ok']}"
          f"  (checks_run {summary['checks_run']})")
    g = summary.get("gate") or {}
    if g:
        print(f"publish gate: {g['verdict']}"
              + (f"  blocking RED {' '.join(g['blocking_red'])}"
                 if g["blocking_red"] else "")
              + (f"  advisory RED {' '.join(g['advisory_red'])} (do not block)"
                 if g["advisory_red"] else ""))


def build_report(profiles, checks):
    # The report's own as_of is the newest SESSION it describes. The two snapshot
    # feeds (fam "snap": crypto, commodities) carry their FETCH date, a day ahead
    # of the settled close after the 06:37 SGT run, and until 2026-09-16 pushed
    # this stamp — and through it the header badge's reference date — one
    # session past the tape.
    dates = [p.as_of_date for name, p in profiles.items()
             if p.as_of_date is not None
             and F.get(name, {}).get("fam") != "snap"]
    summary = Counter(c["severity"] for c in checks)
    out = {
        "as_of": max(dates).isoformat() if dates else None,
        "generated_at": dt.datetime.now().astimezone()
                          .isoformat(timespec="seconds"),
        "summary": {"red": summary.get("RED", 0),
                    "amber": summary.get("AMBER", 0),
                    "ok": summary.get("OK", 0),
                    "checks_run": len(checks),
                    "gate": publish_gate(checks)},
        "checks": checks,
    }
    return out


# ---------------------------------------------------------------- self-test

def self_test(profiles, baseline):
    """Replay C3/C9/C11/C16 against the archived broken files; all must go RED."""
    if baseline is None:
        print("SELF-TEST: FAIL - no baseline; run --accept-baseline first.")
        return False
    results = {}

    # C3 vs fx_broken fixture (rv20/z90/chg* 100% null)
    fx_fix = os.path.join(FIXTURES, "fx_broken_2026-08-31.json")
    prof = dict(profiles)
    prof["fx.json"] = build_profile("fx.json", F["fx.json"], path=fx_fix)
    rep = Report()
    c3_null_regression(rep, prof, baseline, only_file="fx.json")
    results["C3/fx_broken"] = any(c["severity"] == "RED" for c in rep.checks)

    # C9 vs options_stale fixture (chain+close 9.7% of IV rows)
    op_fix = os.path.join(FIXTURES, "options_stale_2026-08-14.json")
    fp = build_profile("options.json", F["options.json"], path=op_fix)
    rep9 = Report()
    sev = c9_iv_src(rep9, profiles, fixture_profile=fp)
    results["C9/options_stale"] = sev == "RED"

    # C11 vs the 27-row wiped parquet
    rep11 = Report()
    sev11 = c11_fx_depth(rep11, profiles,
                         parquet_path=os.path.join(
                             FIXTURES, "fx_series_wiped_27row.parquet"))
    results["C11/fx_wiped"] = sev11 == "RED"

    # C16 vs the pre-share-class-fix tape (21 unlinked A+H pairs, ONEOK's
    # Milan line never de-duplicated against NYSE:OKE)
    sc_fix = os.path.join(FIXTURES, "shareclass_prefix_2026-09-16")
    rep16 = Report()
    c16_share_class_twins(
        rep16, None,
        rotation_path=os.path.join(sc_fix, "rotation.json"),
        dup_lines_path=os.path.join(sc_fix, "dup_lines.json"),
        identity_path=os.path.join(sc_fix, "identity_lines.json"))
    unlinked = next((c for c in rep16.checks
                     if c["dataset"] == "A+H unlinked pairs"), None)
    names_oneok = any("1OKE.MI" in c["verdict"] for c in rep16.checks)
    results["C16/shareclass_twins"] = bool(
        unlinked and unlinked["severity"] == "RED"
        and unlinked["measured"] >= 19 and names_oneok)
    if unlinked:
        print(f"  C16 detail: {unlinked['measured']} unlinked A+H pairs "
              f"(expected >=19); ONEOK Milan line named: {names_oneok}")

    # C19-C22 vs the pre-fix Macro feeds (data/qa_fixtures/macro_prefix_2026-09-25)
    # and a tampered insight feed, burn-in OFF (each must read RED natively);
    # then burn-in ON must emit no RED at all.
    if qa_macro_checks is not None:
        results.update(qa_macro_checks.self_test())
    else:
        results[f"C19-C23/import ({_QA_MACRO_ERR})"] = False

    ok = all(results.values())
    for k, v in results.items():
        print(f"SELF-TEST {k}: {'RED as expected - PASS' if v else 'FAIL'}")
    print(f"SELF-TEST overall: {'PASS' if ok else 'FAIL'}")
    return ok


# --------------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--accept-baseline", action="store_true",
                    help="seed data/qa_baseline.json from the current tape "
                         "(explicit only; the baseline never auto-updates)")
    ap.add_argument("--no-fail", action="store_true",
                    help="exit 0 even when RED checks exist")
    ap.add_argument("--publish-gate", action="store_true",
                    help="exit 1 only when a RED is outside PUBLISH_ADVISORY "
                         "(the deploy rule); advisory REDs exit 0")
    ap.add_argument("--self-test", action="store_true",
                    help="run the fixture acceptance gate and exit")
    ap.add_argument("--reseed-files", default="",
                    help="comma list of files whose C3 baseline entry is re-seeded "
                         "from the current tape (logged in baseline revisions)")
    ap.add_argument("--reason", default="",
                    help="why, for --reseed-files (stored in the revision record)")
    args = ap.parse_args(argv)

    profiles = {}
    for name, cfg in F.items():
        profiles[name] = build_profile(name, cfg)

    baseline = load_baseline()
    if args.accept_baseline:
        baseline = seed_baseline(profiles)
        print(f"baseline seeded -> {BASELINE_PATH} "
              f"({len(baseline['files'])} files; provisional: fx "
              f"rv/chg/z90 @2%, valuation US SEC family @40%)")

    if args.reseed_files:
        names = [n.strip() for n in args.reseed_files.split(",") if n.strip()]
        done = reseed_files(profiles, names, args.reason or "explicit --reseed-files")
        print(f"baseline re-seeded -> {BASELINE_PATH}: " + "; ".join(done))
        baseline = load_baseline()

    if args.self_test:
        return 0 if self_test(profiles, baseline) else 2

    rep = Report()
    statuses = read_run_status()
    c1_as_of_coherence(rep, profiles)
    c2_envelope(rep, profiles)
    c3_null_regression(rep, profiles, baseline)
    c4_staleness(rep, profiles, statuses)
    c5_dupes_drift(rep, profiles)
    c6_unit_traps(rep, profiles)
    c7_percentiles(rep, profiles)
    c8_dcf_identities(rep, profiles)
    c9_iv_src(rep, profiles)
    c10_scoreboards(rep, profiles)
    c11_fx_depth(rep, profiles)
    c12_sector_axis(rep, profiles)
    c13_verdict_coverage(rep, profiles)
    c14_cross_tab_totals(rep, profiles)
    c15_session_coverage(rep)
    c16_share_class_twins(rep, profiles)
    c17_sovereign_bad_prints(rep)
    c18_stale_series(rep)
    if qa_macro_checks is not None:
        qa_macro_checks.run_all(rep)      # C19-C23, AMBER-only through 2026-10-09
    else:
        rep.add("C19", "AMBER", "qa_macro_checks.py", None, "import failed", "-",
                f"C19-C23 did not run: {_QA_MACRO_ERR}.")
    if c24_session_calendar is not None:
        c24_session_calendar(rep)         # whole-market holes vs TV's calendar
    else:
        rep.add("C24", "AMBER", "qa_session_calendar.py", None, "import failed", "-",
                f"C24 did not run: {_QA_CAL_ERR}.")
    if c25_option_legs is not None:
        c25_option_legs(rep)              # strategy rows whose legs are not the named structure
    else:
        rep.add("C25", "AMBER", "qa_option_legs.py", None, "import failed", "-",
                f"C25 did not run: {_QA_LEGS_ERR}.")

    report = build_report(profiles, rep.checks)
    with open(REPORT_PATH, "w") as fh:
        json.dump(report, fh, indent=1)
    print_table(rep.checks, report["summary"])
    print(f"report -> {REPORT_PATH}")

    if args.publish_gate:
        return 1 if report["summary"]["gate"]["blocking_red"] else 0
    if report["summary"]["red"] and not args.no_fail:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
