#!/usr/bin/env python3
"""fetch_commodities.py -> web/data/commodities.json -- futures board + term structure,
plus the compounding curve archive data/commodity_curves.parquet.

Wave 5 built this from the anonymous TradingView `futures/scan` endpoint. The
2026-09-25 macro-insights rework (macro_insights/AUDIT_commodities.md D1-D7,
GAP_ANALYSIS.md root cause R5, critic item 10) changed WHERE every number comes
from; the feed keeps every field app.js / qa_checks read.

11 roots: GC, SI, HG (metals), CL, NG (energy), ZC, ZS, ZW, KC, SB, CT (agriculture).

ROOT COLLISIONS (confirmed live 2026-09-04): SI/ZC/ZS/NG also name unrelated
MOEX/LME products, so every scanner query filters `exchange` AND `name`
together; ROOTS pins each code to its ONE real exchange.

WHAT EACH NUMBER IS NOW (2026-09-25)
  1. ONE CONTRACT PER ROW. The row's contract is the dated month with the
     highest open interest (the liquid front). price, open_interest, the curve
     and the Δ columns all describe THAT contract. Before, price/Δ/OI came from
     TradingView's `1!` (which rolls at EXPIRY) while the curve came from the
     max-OI month (which rolls at the OI crossover) -- during every roll window
     a row mixed two contracts (NG showed NGV's price beside NGX's curve).
  2. SETTLED, NOT LIVE. The 06:15 SGT run is ~18:15-18:36 ET, after the CME
     Globex reopen (18:00 ET), so the scanner's `close` on metals/energy was ~36
     minutes of the NEXT session (NG shown -3.91% on a +9.06% day). Prices now
     come from the TradingView chart websocket DAILY bar of the last COMPLETE
     session (settlement-as-close). Bar date = (bar ts UTC + 6h) normalised --
     CME/NYMEX bars start 18:00 ET the evening before (22:00 UTC + 6h lands on
     the session date), CBOT bars at 00:00 UTC, ICE at 07:30 UTC. A session is
     complete once the exchange clock is past that symbol's own session end
     (from `symbol_resolved`, e.g. 1800-1700 America/New_York) + 10 min (all 11 settle well before their session end).
  3. ROLL-FREE DELTAS. Δ1D/1W/1M/3M/6M/YTD are compounded from
         r_t = adj.diff() / unadj.shift()
     (on a roll day the base is the NEW contract's prior close,
     adj.shift() - (adj - unadj); see roll_free_changes)
     on the continuous series whose current contract IS the row's contract
     (`delta_symbol`, e.g. NYMEX:NG2! while NG1! is still the expiring NGV).
     adj = TradingView back-adjusted (backadjustment=default), unadj = raw.
     NEVER pct_change on the adjusted level: back-adjustment is additive, so
     old adjusted levels go negative (ICEEUR:BRN1! reaches -55; critic item 10)
     and a % change on them is meaningless. The scanner's Perf.* on `1!` were
     unadjusted, so every roll printed as a fake move (CL Δ1W -15.0% vs -10.7%).
  4. REAL EXPIRIES. The scanner's `expiration` is a YYYYMMDD integer
     (20260928), not Unix seconds -- the Wave-5 note that it was "stuck at
     1970-08-23" came from reading 20,260,928 as epoch seconds. It is parsed as
     a date: days_to_expiry, expired months dropped, day-count annualisation.
  5. LIQUID COMPARISON MONTH. Curve legs after the front must carry open
     interest >= max(1,000, 3% of the front's). Gold/silver used to compare Dec
     with the serial Jan month (GCF2027: OI 576, volume 4) and flipped between
     contango and backwardation on stale quotes.
  6. SEASONAL ROOTS (NG, grains; HO/RB if added) compare the front with the
     SAME month a year later (NGX2026 vs NGX2027): a Nov->Dec gas spread is the
     winter premium, not a carry, and x12 turned it into "-111%/yr". Others
     compare front with the next liquid month.
  7. ROLL / YR = (front / cmp - 1) x 365 / days between expiries x 100, then
     capped at +/-ROLL_CAP_PCT with `roll_flag` = "capped"; a gap under 45 days
     is flagged "short_gap" (annualising a one-month spread magnifies it).
     `basis_pct` (the raw, un-annualised gap) is the honest number.

ARCHIVE. data/commodity_curves.parquet, one row per root x contract x session:
the whole live curve (every unexpired dated month with OI > 0) -- settle,
open_interest, volume_at_fetch, expiry. Upserted on (root, contract, session_date), so a
re-run of the same session replaces rather than duplicates; the file only grows.
Settles for months not pulled over the websocket are derived from the scanner:
`close` when the scanner is still on the settled session, `close - change_abs`
when it has rolled into the next one (decided per root by matching the front's
scanner quote against its websocket settle). open_interest is as served at
fetch time (exchange-reported, usually the prior session's figure); volume_at_fetch
is the scanner's volume at fetch time, which may already be the NEXT session's.

UNITS. Metals/energy USD; CBOT ags and ICE softs quote in USX (US cents) per the
scanner's own `currency`; passed through, never rescaled.

CROSS-CHECK. 3 prices (gold, silver, WTI) vs a second TradingView source
(TVC:GOLD, TVC:SILVER, FX:USOIL), compared on the SAME session's daily bar.
Gold/silver refs are SPOT and the row is a future, so a small carry gap is
expected. `within_gate` is computed against a 2% gate, and consumers must read
it rather than assume it.

TradingView budget per run: one websocket at a time, <= WS_MAX_SYMBOLS distinct
symbols, 0.6 s between sockets, stop after 5 consecutive errors (legs then fall
back to scanner-derived settles, flagged in close_src).
"""
import argparse
import asyncio
import datetime as dt
import json
import re
import ssl
import sys
import time
import urllib.request
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import common

try:
    import certifi
    CTX = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    CTX = ssl.create_default_context()

try:
    from zoneinfo import ZoneInfo
except Exception:                                   # noqa: BLE001
    ZoneInfo = None

UA = "Mozilla/5.0"
OUT_JSON = config.WEB_DATA_DIR / "commodities.json"
CURVES_PARQUET = config.DATA_DIR / "commodity_curves.parquet"

# code -> (exchange, group, label, unit). unit is the published contract spec.
ROOTS = {
    "GC": ("COMEX", "metals",      "Gold",         "USD/troy oz"),
    "SI": ("COMEX", "metals",      "Silver",       "USD/troy oz"),
    "HG": ("COMEX", "metals",      "Copper",       "USD/lb"),
    "CL": ("NYMEX", "energy",      "Crude Oil WTI", "USD/bbl"),
    "NG": ("NYMEX", "energy",      "Natural Gas",  "USD/MMBtu"),
    "ZC": ("CBOT",  "agriculture", "Corn",         "cents/bu"),
    "ZS": ("CBOT",  "agriculture", "Soybeans",     "cents/bu"),
    "ZW": ("CBOT",  "agriculture", "Wheat (SRW)",  "cents/bu"),
    "KC": ("ICEUS", "agriculture", "Coffee C",     "cents/lb"),
    "SB": ("ICEUS", "agriculture", "Sugar No. 11", "cents/lb"),
    "CT": ("ICEUS", "agriculture", "Cotton No. 2", "cents/lb"),
}
# Roots whose adjacent-month spread is a SEASON, not a carry: compare 12 months apart.
SEASONAL_ROOTS = {"NG", "HO", "RB", "ZC", "ZS", "ZW"}

MONTH_LETTERS = "FGHJKMNQUVXZ"    # CME/ICE standard: Jan..Dec
DATED_RE = {root: re.compile(rf"^{root}([{MONTH_LETTERS}])(\d{{4}})$") for root in ROOTS}

CONT_COLS = ["name", "exchange", "description", "close", "change", "open_interest",
             "volume", "currency"]
DATED_COLS = ["name", "exchange", "description", "close", "change_abs", "open_interest",
              "volume", "expiration", "currency"]
DATED_RANGE = (0, 500)
MIN_CONT_ROWS = 8

OI_FLOOR_ABS = 1000          # a curve leg needs at least this open interest ...
OI_FLOOR_FRAC = 0.03         # ... and at least 3% of the front's
SEASONAL_MIN_OI = 500        # the 12-month-apart leg is thinner by nature
ROLL_CAP_PCT = 50.0          # |roll/yr| above this prints as the cap, flagged
SHORT_GAP_DAYS = 45          # annualising a spread shorter than this magnifies it
FLAT_BAND_PCT = 0.10         # |basis| under this = flat

WS_MAX_SYMBOLS = 80
WS_SLEEP = 0.6
WS_MAX_CONSEC_ERR = 5
CONT_BARS = 320              # > 6M and > YTD in sessions
DATED_BARS = 12
SETTLE_BUFFER_MIN = 10


class ThrottledScan(RuntimeError):
    """Anonymous scanner throttle replies HTTP 200 with an EMPTY data array."""


def _is_transient(exc):
    return common._transient_fetch_error(exc) or isinstance(exc, ThrottledScan)


def scan(market, columns, filters, rng, sort_by=None, sort_order="desc",
         min_rows=0, label=""):
    def _once():
        body = {"columns": columns, "filter": filters, "range": list(rng)}
        if sort_by:
            body["sort"] = {"sortBy": sort_by, "sortOrder": sort_order}
        req = urllib.request.Request(
            f"https://scanner.tradingview.com/{market}/scan", data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json", "User-Agent": UA})
        with urllib.request.urlopen(req, timeout=45, context=CTX) as r:
            payload = json.load(r)
        data = payload.get("data", [])
        if len(data) < min_rows:
            raise ThrottledScan(
                f"{market}/scan: {len(data)} rows (expected >= {min_rows}) -- "
                "looks throttled, not a real empty result")
        return data
    data = common.fetch_with_retry(_once, label=label or f"{market} scan",
                                    is_transient=_is_transient)
    return [dict(zip(columns, d["d"]), tv=d["s"]) for d in data]


# ------------------------------------------------------------------ websocket
class WSBudget:
    """One chart websocket at a time, a hard cap on distinct symbols, a pause
    between sockets, and a stop after WS_MAX_CONSEC_ERR consecutive failures."""

    def __init__(self, max_symbols=WS_MAX_SYMBOLS):
        self.max_symbols = max_symbols
        self.symbols = set()
        self.consec_err = 0
        self.dead = False
        self.pulls = 0
        self.errors = []

    def pull(self, symbol, n_bars, backadj=False):
        """-> dict(bars=DataFrame[date,open,high,low,close,volume], info=dict)
        or None. Nothing raises."""
        if self.dead:
            return None
        if symbol not in self.symbols and len(self.symbols) >= self.max_symbols:
            return None
        self.symbols.add(symbol)
        for attempt in range(2):
            if self.pulls:
                time.sleep(WS_SLEEP)
            self.pulls += 1
            try:
                bars, info = asyncio.run(asyncio.wait_for(
                    _ws_pull(symbol, n_bars, backadj), timeout=40))
            except Exception as e:                          # noqa: BLE001
                bars, info = {}, {"error": f"{type(e).__name__}: {e}"}
            if bars:
                self.consec_err = 0
                return {"bars": _bars_frame(bars), "info": info}
            self.consec_err += 1
            self.errors.append(f"{symbol}{' adj' if backadj else ''}: "
                               f"{info.get('error', 'no bars')}")
            if self.consec_err >= WS_MAX_CONSEC_ERR:
                self.dead = True
                print(f"  WARN: websocket stopped after {WS_MAX_CONSEC_ERR} consecutive "
                      "errors -- remaining legs fall back to scanner-derived settles")
                return None
            if "symbol_error" in str(info.get("error", "")):
                return None                                # no point retrying
        return None


async def _ws_pull(symbol, n_bars, backadj):
    """One anonymous chart session -> ({ts: [ts,o,h,l,c,v]}, symbol_info).
    Protocol as pipeline/tv_ws_history._ws_pull, plus backadjustment and an
    explicit settlement-as-close (the TradingView default, pinned)."""
    import websockets
    import tv_ws_history as T
    out, info = {}, {}
    spec = {"adjustment": "splits", "settlement-as-close": True, "symbol": symbol}
    if backadj:
        spec["backadjustment"] = "default"
    async with websockets.connect(T.WS, ssl=T.CTX, origin="https://www.tradingview.com",
                                   max_size=2**24) as ws:
        cs = T._rid("cs_")
        await ws.send(T._enc("set_auth_token", ["unauthorized_user_token"]))
        await ws.send(T._enc("chart_create_session", [cs, ""]))
        await ws.send(T._enc("resolve_symbol", [cs, "sds_sym_1",
                                                "=" + json.dumps(spec, separators=(",", ":"))]))
        await ws.send(T._enc("create_series", [cs, "sds_1", "s1", "sds_sym_1", "1D", n_bars, ""]))
        buf = ""
        try:
            while True:
                msg = await asyncio.wait_for(ws.recv(), timeout=12)
                buf += msg if isinstance(msg, str) else msg.decode()
                for h in re.findall(r"~m~\d+~m~(~h~\d+)", buf):
                    await ws.send(f"~m~{len(h)}~m~{h}")
                for m in re.findall(r"~m~\d+~m~(\{.*?\})(?=~m~|$)", buf):
                    try:
                        d = json.loads(m)
                    except Exception:
                        continue
                    kind = d.get("m")
                    if kind == "symbol_resolved":
                        p = d["p"][2] if len(d.get("p", [])) > 2 else {}
                        info = {k: p.get(k) for k in ("session", "timezone", "expiration",
                                                       "pro_name")}
                    elif kind in ("timescale_update", "du"):
                        for bar in d["p"][1].get("sds_1", {}).get("s", []):
                            out[bar["v"][0]] = bar["v"]
                    elif kind == "symbol_error":
                        return {}, {"error": f"symbol_error {d.get('p')}"}
                    elif kind == "series_completed":
                        return out, info
                buf = buf[-10000:]
        except asyncio.TimeoutError:
            return out, info


def _bars_frame(bars):
    rows = []
    for ts, v in bars.items():
        rows.append({"ts": int(ts),
                     "date": (pd.Timestamp(int(ts), unit="s") + pd.Timedelta(hours=6)).normalize(),
                     "open": v[1], "high": v[2], "low": v[3], "close": v[4],
                     "volume": v[5] if len(v) > 5 else None})
    df = pd.DataFrame(rows).sort_values("ts").drop_duplicates("date", keep="last")
    return df.set_index("date")


def _session_end(info):
    """-> (end time, tz) from symbol_resolved session '1800-1700' (last segment
    of multi-period strings such as ICE's dated DST variants)."""
    sess = (info or {}).get("session") or "1800-1700"
    seg = sess.split("/")[-1].split("#")[0].split(",")[-1]
    m = re.match(r"^\d{4}-(\d{2})(\d{2})", seg)
    end = dt.time(int(m.group(1)), int(m.group(2))) if m else dt.time(17, 0)
    tz = (info or {}).get("timezone") or "America/New_York"
    return end, tz


def complete_bars(pulled, now_utc):
    """Drop the in-progress bar. Returns (settled bars, had_incomplete_bar)."""
    df = pulled["bars"]
    end, tzname = _session_end(pulled.get("info"))
    try:
        tz = ZoneInfo(tzname)
    except Exception:                                  # noqa: BLE001
        tz = ZoneInfo("America/New_York") if ZoneInfo else dt.timezone(dt.timedelta(hours=-4))
    now_local = now_utc.astimezone(tz)

    def done(d):
        close_at = dt.datetime.combine(d.date(), end, tzinfo=tz) + dt.timedelta(minutes=SETTLE_BUFFER_MIN)
        return now_local >= close_at
    mask = [done(d) for d in df.index]
    return df[mask], (not all(mask))


# ------------------------------------------------------------------ scanner
def fetch_continuous():
    """ROOT1! rows (the scanner serves no 2!; build_row confirms the mapping on the websocket)."""
    names = [root + s for root in ROOTS for s in ("1!", "2!")]
    rows = scan("futures", CONT_COLS,
                [{"left": "name", "operation": "in_range", "right": names}],
                (0, 80), min_rows=MIN_CONT_ROWS, label="futures continuous")
    by_root = {}
    for r in rows:
        root, k = r["name"][:-2], r["name"][-2]
        cfg = ROOTS.get(root)
        if cfg and r["exchange"] == cfg[0]:
            by_root.setdefault(root, {})[int(k)] = r
    return by_root


def parse_expiry(v):
    """YYYYMMDD integer -> date (it is NOT Unix seconds)."""
    try:
        s = str(int(v))
        if len(s) == 8:
            return dt.date(int(s[:4]), int(s[4:6]), int(s[6:]))
    except Exception:                                  # noqa: BLE001
        pass
    return None


def fetch_dated(root, exchange, today):
    rows = scan("futures", DATED_COLS,
                [{"left": "exchange", "operation": "equal", "right": exchange},
                 {"left": "name", "operation": "match", "right": root}],
                DATED_RANGE, sort_by="open_interest", label=f"futures {root} dated")
    dated = []
    for r in rows:
        m = DATED_RE[root].match(r.get("name") or "")
        if not m:
            continue
        r["expiry"] = parse_expiry(r.get("expiration"))
        if r["expiry"] is not None and r["expiry"] < today:
            continue                                   # expired, still listed
        r["ym"] = (int(m.group(2)), MONTH_LETTERS.index(m.group(1)) + 1)
        dated.append(r)
    dated.sort(key=lambda r: (r["expiry"] or dt.date(r["ym"][0], r["ym"][1], 28), r["ym"]))
    return dated


def _oi(r):
    return (r or {}).get("open_interest") or 0


def pick_legs(root, dated):
    """-> front, [next1, next2] (liquid chronological), cmp (the comparison leg),
    spread_kind."""
    if not dated:
        return None, [], None, None
    front = max(dated, key=_oi)
    floor = max(OI_FLOOR_ABS, OI_FLOOR_FRAC * _oi(front))
    later = [r for r in dated if r["ym"] > front["ym"]]
    nexts = [r for r in later if _oi(r) >= floor][:2]
    cmp_leg, kind = (nexts[0] if nexts else None), "front-next"
    if root in SEASONAL_ROOTS:
        want = (front["ym"][0] + 1, front["ym"][1])
        same = [r for r in later if r["ym"] == want and _oi(r) >= SEASONAL_MIN_OI]
        if same:
            cmp_leg, kind = same[0], "12-month"
        else:
            # nearest-to-a-year month with enough OI (11-13 months after the front)
            fm = front["ym"][0] * 12 + front["ym"][1]
            near = [r for r in later if 11 <= (r["ym"][0] * 12 + r["ym"][1] - fm) <= 13
                    and _oi(r) >= SEASONAL_MIN_OI]
            if near:
                cmp_leg, kind = max(near, key=_oi), "12-month"
            else:
                kind = "front-next (12-month leg illiquid)"
    return front, nexts, cmp_leg, kind


# ------------------------------------------------------------------ deltas
def roll_free_changes(adj, unadj, d_end):
    """Compounded same-contract % changes from r = adj.diff()/unadj.shift().

    Roll-day refinement: the denominator is adj.shift() - (adj - unadj), i.e. the
    prior close of the contract HELD on day t. On a non-roll day the offset
    (adj - unadj) is unchanged, so this IS unadj.shift(); on a roll day it is the
    new contract's prior close instead of the expiring one's (measured CL1! 1W
    to 2026-09-24: -2.641% with unadj.shift, -2.695% refined = CLX2026's own
    -2.695%). Falls back to unadj.shift() if the refined base is not positive."""
    j = pd.concat([adj["close"], unadj["close"]], axis=1, keys=["adj", "un"]).dropna()
    j = j[j.index <= d_end]
    if len(j) < 2 or j.index[-1] != d_end:
        return None, None
    base = j["adj"].shift() - (j["adj"] - j["un"])
    base = base.where(base > 0, j["un"].shift())
    r = (j["adj"].diff() / base).dropna()
    big = r[r.abs() > 0.5]

    def since(base_date):
        base = j.index[j.index <= base_date]
        if not len(base):
            return None
        sub = r[r.index > base[-1]]
        return common.rnd(100 * ((1 + sub).prod() - 1), 2) if len(sub) else 0.0
    out = {
        "chg_1d": common.rnd(100 * r.iloc[-1], 2),
        "chg_1w": since(d_end - pd.Timedelta(days=7)),
        "chg_1m": since(d_end - pd.DateOffset(months=1)),
        "chg_3m": since(d_end - pd.DateOffset(months=3)),
        "chg_6m": since(d_end - pd.DateOffset(months=6)),
        "chg_ytd": since(pd.Timestamp(d_end.year - 1, 12, 31)),
    }
    note = (f"{len(big)} daily return(s) beyond +/-50% in the window" if len(big) else None)
    return out, note


# ------------------------------------------------------------------ rows
def _close_on(pulled_settled, d):
    if pulled_settled is None or d not in pulled_settled.index:
        return None
    return float(pulled_settled.loc[d, "close"])


def scanner_settle(r, rolled):
    c = r.get("close")
    if c is None:
        return None
    if rolled:
        ca = r.get("change_abs")
        return None if ca is None else c - ca
    return c


def leg_dict(r, settle, src, d, today):
    if not r:
        return None
    exp = r.get("expiry")
    return {"contract": r["name"], "year": r["ym"][0], "month": r["ym"][1],
            "expiry": exp.isoformat() if exp else None,
            "days_to_expiry": (exp - today).days if exp else None,
            "close": common.rnd(settle, 4), "close_src": src,
            "session_date": d.date().isoformat() if d is not None else None,
            "open_interest": r.get("open_interest"), "volume": r.get("volume")}


def spread(front_close, front_r, cmp_close, cmp_r):
    if front_close in (None, 0) or cmp_close in (None, 0):
        return None
    basis = 100 * (cmp_close / front_close - 1)
    fe, ce = front_r.get("expiry"), cmp_r.get("expiry")
    days = (ce - fe).days if (fe and ce) else 30 * (
        (cmp_r["ym"][0] * 12 + cmp_r["ym"][1]) - (front_r["ym"][0] * 12 + front_r["ym"][1]))
    raw = 100 * (front_close / cmp_close - 1) * (365.0 / days) if days > 0 else None
    flag = None
    shown = raw
    if raw is not None and abs(raw) > ROLL_CAP_PCT:
        shown, flag = (ROLL_CAP_PCT if raw > 0 else -ROLL_CAP_PCT), "capped"
    elif days < SHORT_GAP_DAYS:
        flag = "short_gap"
    state = ("flat" if abs(basis) < FLAT_BAND_PCT
             else ("contango" if cmp_close > front_close else "backwardation"))
    return {"basis_pct": common.rnd(basis, 3), "days_apart": days,
            "roll_yield_raw_pct": common.rnd(raw, 2),
            "roll_yield_annualized_pct": common.rnd(shown, 2),
            "roll_flag": flag, "state": state}


def build_row(root, ws, now_utc, today, archive):
    exchange, group, label, unit = ROOTS[root]
    row = {"root": root, "label": label, "group": group, "exchange": exchange, "unit": unit}
    conts = CONT_BY_ROOT.get(root) or {}
    dated = fetch_dated(root, exchange, today)
    front, nexts, cmp_r, kind = pick_legs(root, dated)
    if front is None:
        row["error"] = f"no dated contracts resolved for {root} on {exchange} -- left blank"
        print(f"  WARN: {root}: {row['error']}")
        return row
    row["currency"] = front.get("currency") or (conts.get(1) or {}).get("currency")

    # front: the settled session
    p = ws.pull(f"{exchange}:{front['name']}", DATED_BARS)
    fset, rolled_ws = (complete_bars(p, now_utc) if p else (None, None))
    if fset is None or fset.empty:
        row["error"] = (f"front {front['name']}: no settled websocket bar -- price left "
                        "blank rather than showing a live next-session print")
        print(f"  WARN: {root}: {row['error']}")
        return row
    d = fset.index[-1]
    f_close = float(fset["close"].iloc[-1])
    # is the scanner quote on the settled session or already the next one?
    sc, sca = front.get("close"), front.get("change_abs")
    if sc is not None and abs(sc - f_close) <= 1e-9 * max(1, abs(f_close)):
        scanner_rolled = False
    elif sc is not None and sca is not None and abs((sc - sca) - f_close) <= 1e-6 * max(1, abs(f_close)):
        scanner_rolled = True
    else:
        scanner_rolled = bool(rolled_ws)
        print(f"  WARN: {root}: scanner quote for {front['name']} ({sc}, chg {sca}) matches "
              f"neither the settle ({f_close}) nor settle+change -- assuming "
              f"{'next session' if scanner_rolled else 'settled session'} for the archive")

    # legs: websocket settle on the same session, scanner fallback
    closes, srcs = {front["name"]: f_close}, {front["name"]: "ws_settle"}
    for r in [cmp_r] + nexts:
        if not r or r["name"] in closes:
            continue
        lp = ws.pull(f"{exchange}:{r['name']}", DATED_BARS)
        ls = complete_bars(lp, now_utc)[0] if lp else None
        c = _close_on(ls, d)
        if c is not None:
            closes[r["name"]], srcs[r["name"]] = c, "ws_settle"
            ss = scanner_settle(r, scanner_rolled)
            if ss is not None and abs(ss - c) > 1e-6 * max(1, abs(c)):
                VERIFY["scanner_mismatch"].append(f"{r['name']}: scanner-derived {ss} vs ws {c}")
            else:
                VERIFY["scanner_match"] += 1
        else:
            closes[r["name"]] = scanner_settle(r, scanner_rolled)
            srcs[r["name"]] = "scanner_settle" if not scanner_rolled else "scanner_close_minus_change"

    # which continuous symbol holds the front contract today? The scanner serves
    # only 1!, so: 1! first when its quote IS the front's (close, OI, volume all
    # equal), otherwise 2! first; 3! as a last resort. Each candidate is then
    # confirmed on the websocket: its settled close on `d` must equal the front's.
    c1 = conts.get(1) or {}
    one_is_front = all(c1.get(f) is not None and c1.get(f) == front.get(f)
                       for f in ("close", "open_interest", "volume"))
    order = [1, 2, 3] if one_is_front else [2, 1, 3]
    chg, delta_symbol, dnote = None, None, None
    for k in order:
        sym = f"{exchange}:{root}{k}!"
        up = ws.pull(sym, CONT_BARS)
        if not up:
            continue
        us, _ = complete_bars(up, now_utc)
        uc = _close_on(us, d)
        if uc is None or abs(uc - f_close) > 1e-6 * max(1, abs(f_close)):
            dnote = f"{sym} on {d.date()} closed {uc}, not the front {front['name']} ({f_close})"
            continue
        ap = ws.pull(sym, CONT_BARS, backadj=True)
        if not ap:
            continue
        adj, _ = complete_bars(ap, now_utc)
        chg, bignote = roll_free_changes(adj, us, d)
        if chg is not None:
            delta_symbol, dnote = sym, bignote
            break
    if chg is None:
        # No continuous series holds this front: TradingView serves 1! and 2! only (NG3! is
        # an invalid symbol), and on 2026-10-14 NG's max-OI front became NGF2027, the third
        # month, so the Δ columns went blank. A dated contract never rolls, so its own
        # settled bars ARE the roll-free series (adj = unadj -> r = close.diff()/close.shift()).
        sym = f"{exchange}:{front['name']}"
        up = ws.pull(sym, CONT_BARS)
        us = complete_bars(up, now_utc)[0] if up else None
        uc = _close_on(us, d)
        if uc is not None and abs(uc - f_close) <= 1e-6 * max(1, abs(f_close)):
            chg, bignote = roll_free_changes(us, us, d)
            if chg is not None:
                delta_symbol = sym
                dnote = bignote or f"Δ from {front['name']}'s own bars (no continuous series holds it)"
    if chg is None:
        chg = {k: None for k in ("chg_1d", "chg_1w", "chg_1m", "chg_3m", "chg_6m", "chg_ytd")}
        print(f"  WARN: {root}: no continuous series matched {front['name']} -- Δ left blank ({dnote})")

    row.update({"price": common.rnd(f_close, 4), **chg,
                "open_interest": front.get("open_interest"),
                "contract": front["name"],
                "session_date": d.date().isoformat(),
                "delta_symbol": delta_symbol,
                "price_src": "ws_settle"})
    if dnote:
        row["delta_note"] = dnote

    term = {"front": leg_dict(front, f_close, "ws_settle", d, today)}
    for i in (1, 2):
        r = nexts[i - 1] if len(nexts) >= i else None
        term[f"next{i}"] = leg_dict(r, closes.get(r["name"]) if r else None,
                                    srcs.get(r["name"]) if r else None, d, today)
    if cmp_r is not None:
        term["cmp"] = leg_dict(cmp_r, closes.get(cmp_r["name"]), srcs.get(cmp_r["name"]), d, today)
        term["spread_kind"] = kind
        sp = spread(f_close, front, closes.get(cmp_r["name"]), cmp_r)
        if sp:
            term.update(sp)
    else:
        term["spread_kind"] = kind
        term["note"] = (f"no later month with open interest >= the liquidity floor -- roll "
                        f"fields left null for {root}, not guessed")
        print(f"  WARN: {root}: {term['note']}")
    if nexts and cmp_r is not None and nexts[0]["name"] != cmp_r["name"]:
        n1 = closes.get(nexts[0]["name"])
        term["basis_next1_pct"] = common.rnd(100 * (n1 / f_close - 1), 3) if n1 else None
    row["term"] = term

    # archive: the whole live curve for this session
    fetched = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    for r in dated:
        if _oi(r) <= 0:
            continue
        if r["name"] in closes and srcs.get(r["name"]) == "ws_settle":
            px, src = closes[r["name"]], "ws_settle"
        else:
            px = scanner_settle(r, scanner_rolled)
            src = "scanner_close_minus_change" if scanner_rolled else "scanner_settle"
        archive.append({
            "session_date": d.normalize(), "root": root, "exchange": exchange,
            "contract": r["name"], "year": r["ym"][0], "month": r["ym"][1],
            "expiry": pd.Timestamp(r["expiry"]) if r.get("expiry") else pd.NaT,
            "days_to_expiry": (r["expiry"] - d.date()).days if r.get("expiry") else None,
            "settle": px, "open_interest": r.get("open_interest"), "volume_at_fetch": r.get("volume"),
            "price_src": src, "is_front": r["name"] == front["name"],
            "is_cmp": bool(cmp_r) and r["name"] == cmp_r["name"],
            "currency": r.get("currency"), "fetched_at_utc": fetched})
    return row


def cross_check(rows_by_root, ws, now_utc):
    """Same-session comparison against a second TradingView source."""
    pairs = [("GC", "TVC:GOLD", "spot"), ("SI", "TVC:SILVER", "spot"),
             ("CL", "FX:USOIL", "WTI CFD")]
    out = []
    for root, ref_sym, kind in pairs:
        row = rows_by_root.get(root) or {}
        a, sd = row.get("price"), row.get("session_date")
        b = None
        p = ws.pull(ref_sym, DATED_BARS)
        if p and sd:
            s, _ = complete_bars(p, now_utc)
            b = _close_on(s, pd.Timestamp(sd))
        if a is None or b is None:
            out.append({"root": root, "ref_symbol": ref_sym, "error": "not resolved"})
            continue
        div = common.rnd(100 * (a - b) / b, 3) if b else None
        out.append({"root": root, "ref_symbol": ref_sym,
                    "our_price": common.rnd(a, 4), "ref_price": common.rnd(b, 4),
                    "divergence_pct": div, "gate_pct": 2.0,
                    "within_gate": (abs(div) <= 2.0) if div is not None else None,
                    "session_date": sd,
                    "note": f"{row.get('contract')} settle vs {ref_sym} ({kind}) close, "
                            f"same session {sd}"})
    return out


def guarded_write_json(path, rows, method, as_of, extra=None, min_rows=1, floor=0.5):
    """Never regress a good file (same instinct as common.guarded_to_parquet)."""
    path = Path(path)
    existing_n = None
    if path.exists():
        try:
            existing_n = len(json.loads(path.read_text()).get("rows", []))
        except Exception:
            existing_n = None
    n = len(rows)
    if n < min_rows or (existing_n and n < floor * existing_n):
        qpath = path.with_name(path.stem + ".quarantine.json")
        qpath.write_text(json.dumps(
            {"as_of": str(as_of)[:10], "method": method, "rows": rows}, default=str))
        msg = (f"WARN: REFUSING to overwrite {path.name}: new frame has {n} rows "
               f"(existing {existing_n}, floor {floor:.0%}, min_rows {min_rows}) "
               f"-- wrote {qpath.name} instead. The store is unchanged.")
        print(msg)
        raise RuntimeError(msg)
    common.write_json(path, rows, method, as_of, extra=extra)


def append_archive(recs):
    """Upsert (root, contract, session_date) into the compounding curve archive."""
    if not recs:
        return 0, 0
    new = pd.DataFrame(recs)
    if CURVES_PARQUET.exists():
        old = pd.read_parquet(CURVES_PARQUET)
        key_new = set(zip(new.root, new.contract, new.session_date))
        keep = [k not in key_new for k in zip(old.root, old.contract, old.session_date)]
        df = pd.concat([old[keep], new], ignore_index=True)
    else:
        old, df = None, new
    df = df.sort_values(["session_date", "root", "year", "month"]).reset_index(drop=True)
    # an upsert never shrinks the store: a 99% floor catches a truncated read
    common.guarded_to_parquet(df, CURVES_PARQUET, floor=0.99, index=False)
    return len(new), len(df)


METHOD = (
    "TradingView only (anonymous scanner futures/scan + anonymous chart websocket). One row per "
    "commodity ROOT; every number on a row describes ONE contract: the dated month with the "
    "highest open interest (`contract`). price = that contract's SETTLED daily close for the last "
    "complete session (`session_date`; websocket bar, settlement-as-close; bar date = UTC ts + 6h; "
    "a session counts once the exchange clock is past its own session end + 10 min), never a live "
    "next-session print. open_interest = that contract's. chg_1d/1w/1m/3m/6m/ytd are roll-free: "
    "compounded r = adj.diff()/unadj.shift() (on a roll day the base is the new contract's prior close) on `delta_symbol`, the continuous series (1! or 2!) "
    "whose current contract IS the row's contract, adj = TradingView back-adjusted; never a % change "
    "of a back-adjusted level (those go negative). Expiries are the scanner's YYYYMMDD `expiration`. "
    "term.front/next1/next2 are the front and the next two months with open interest >= max(1,000, "
    "3% of the front's); term.cmp is the comparison month: the next liquid month, or for seasonal "
    "roots (NG and grains) the SAME month a year later. basis_pct = cmp/front - 1 (raw, positive = "
    "contango). roll_yield_annualized_pct = (front/cmp - 1) x 365/days between expiries, capped at "
    "+/-50 (roll_flag 'capped'; 'short_gap' when the months are < 45 days apart; the uncapped value "
    "is roll_yield_raw_pct). Units: metals/energy USD, CBOT ags and ICE softs US cents (currency "
    "USX), passed through unscaled. cross_check compares gold, silver and WTI with TVC:GOLD, "
    "TVC:SILVER and FX:USOIL on the same session (spot vs future for the metals, so a small carry gap "
    "is expected); read within_gate, do not assume it. as_of is the fetch date; session_date is the "
    "session the numbers describe. The whole curve is archived daily in data/commodity_curves.parquet."
)

CONT_BY_ROOT = {}
VERIFY = {"scanner_match": 0, "scanner_mismatch": []}


def main():
    global CONT_BY_ROOT
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    t0 = time.time()
    now_utc = dt.datetime.now(dt.timezone.utc)
    today = now_utc.astimezone(ZoneInfo("America/New_York")).date() if ZoneInfo else now_utc.date()

    print("scanning futures continuous contracts (1!) for 11 roots...")
    CONT_BY_ROOT = fetch_continuous()
    print(f"  resolved {len(CONT_BY_ROOT)}/11 roots: {sorted(CONT_BY_ROOT)}")

    ws = WSBudget()
    rows, archive = [], []
    for root in ROOTS:
        print(f"resolving {root} ({ROOTS[root][2]}, {ROOTS[root][0]})...")
        try:
            rows.append(build_row(root, ws, now_utc, today, archive))
        except Exception as e:                           # noqa: BLE001
            print(f"  WARN: {root}: {type(e).__name__}: {e} -- row left blank")
            exchange, group, label, unit = ROOTS[root]
            rows.append({"root": root, "label": label, "group": group, "exchange": exchange,
                         "unit": unit, "error": f"{type(e).__name__}: {e}"})
    xchk = cross_check({r["root"]: r for r in rows}, ws, now_utc)

    as_of = dt.date.today().isoformat()
    sessions = sorted({r["session_date"] for r in rows if r.get("session_date")})
    print(f"\nas_of={as_of} session_date(s)={sessions} websocket symbols={len(ws.symbols)} "
          f"sockets={ws.pulls}")
    print(f"{'root':4s} {'contract':9s} {'price':>9s} {'1d':>7s} {'1w':>7s} {'1m':>7s} {'ytd':>7s} "
          f"{'oi':>9s} | {'cmp':9s} {'kind':10s} {'basis%':>7s} {'roll/yr':>8s} {'flag':9s} state  Δsym")
    for r in rows:
        t = r.get("term") or {}
        print(f"{r['root']:4s} {r.get('contract','-')!s:9s} {r.get('price','-')!s:>9s} "
              f"{r.get('chg_1d','-')!s:>7s} {r.get('chg_1w','-')!s:>7s} {r.get('chg_1m','-')!s:>7s} "
              f"{r.get('chg_ytd','-')!s:>7s} {r.get('open_interest','-')!s:>9s} | "
              f"{(t.get('cmp') or {}).get('contract','-')!s:9s} {str(t.get('spread_kind','-'))[:10]:10s} "
              f"{t.get('basis_pct','-')!s:>7s} {t.get('roll_yield_annualized_pct','-')!s:>8s} "
              f"{t.get('roll_flag') or '-':9s} {t.get('state','-')}  {r.get('delta_symbol')}")
    print("\ncross-check (same session):")
    for c in xchk:
        print(f"  {c}")
    print(f"scanner-derived settles vs websocket settles on pulled legs: "
          f"{VERIFY['scanner_match']} match, {len(VERIFY['scanner_mismatch'])} mismatch "
          f"{VERIFY['scanner_mismatch'][:5]}")
    if ws.errors:
        print(f"websocket errors ({len(ws.errors)}): {ws.errors[:6]}")

    if a.dry_run:
        print(f"dry run -- nothing written ({len(archive)} archive rows prepared)")
        return

    extra = {"cross_check": xchk, "groups": ["metals", "energy", "agriculture"],
             "session_date": sessions[-1] if sessions else None,
             "session_dates": sessions}
    guarded_write_json(OUT_JSON, rows, METHOD, as_of, extra=extra, min_rows=8)
    try:
        n_new, n_tot = append_archive(archive)
        print(f"archive {CURVES_PARQUET.name}: upserted {n_new} rows, {n_tot} total")
    except Exception as e:                               # noqa: BLE001
        print(f"WARN: curve archive not written: {type(e).__name__}: {e}")
    print(f"runtime {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
