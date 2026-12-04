#!/usr/bin/env python3
"""build_book_lens.py — the live IBKR book joined to every board -> web/data/book.json (PRIVATE). Lane F2, 2026-10-19.

WHAT. data/book_positions.json (pipeline/fetch_book.py) joined, by symbol, onto what the boards already say:
  Markets   rotation.json      region, sector, mcap, returns, mom_score, si_decile, days_to_earnings
            attribution.json   resid_1m / resid_3m ("Own 1M / 3M": the move the market and sector do not explain)
  Capital   valuation_face.json hurdle, req_cagr, vdict, roic_spread (DESCRIPTIVE ONLY — demoted 2026-09-04)
  Options   options.json iv30 / iv_rank / exp_move for every underlying; for OPTION positions the banked per-strike
            chain (data/chain_history/<newest>.parquet) gives delta where that field is on disk. Gamma and vega are
            not stored per contract anywhere, so they stay null — never fetched (options_strategies.json carries greeks
            per MODEL structure, not per held contract, so it is not joined to positions).
  Bonds     bonds_by_symbol.json rating, market-implied rating, spread, distance to junk, 90-day downgrades
  Earnings  earnings_moves.json (M-026, shadow) > earnings_calendar.json > rotation days_to_earnings
Output is verdict-first: one computed sentence, a ranked risk list (biggest first: earnings inside 10 days, SI decile
10, Capital read against the name, concentration, then option expiries and credit), exposure by market / sector /
currency, aggregates, then one row per position.

PRIVACY — the file names the owner's positions, so:
  * The master copy is ALWAYS data/book_lens.json (data/ is gitignored, never rsynced to web_public/, not backed up).
  * web/data/book.json (what the localhost face reads) is written ONLY while both public paths drop it: build_public.sh
    must carry a non-comment line excluding/removing book.json and stage_public_data.sh must list book.json in
    HELD_DATA (the paper.json contract). Until then it is not written, and a stale copy is DELETED (fail closed).
    --preview writes it anyway for a local check; the next normal run removes it again if the strip is still missing.
  * Prints counts only — never a symbol, an amount or an account id.
  * If data/book_positions.json is missing the lens is built from the paper book (web/data/paper.json, equal weight)
    and says so in its verdict ("STAND-IN"); --standin forces that.

Run:  python3 pipeline/build_book_lens.py [--preview] [--standin]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import re
import sys
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    SGT = ZoneInfo("Asia/Singapore")
except Exception:                                        # noqa: BLE001
    SGT = dt.timezone(dt.timedelta(hours=8))

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "web" / "data"
DATA = ROOT / "data"
BOOK_IN = DATA / "book_positions.json"
OUT_WEB = WEB / "book.json"
OUT_PRIVATE = DATA / "book_lens.json"
BUILD_PUBLIC = ROOT / "build_public.sh"
STAGE_PUBLIC = ROOT / "stage_public_data.sh"
CHAIN_DIR = DATA / "chain_history"

EARN_DAYS = 10            # "reports inside 10 days"
EXPIRY_DAYS = 10          # option positions this close to expiry are a risk row
HURDLE_HIGH = 10.0        # pp: the price needs growth >= 10pp above the name's own record
TOP1_HIGH, TOP5_HIGH, EFFN_LOW = 20.0, 60.0, 5.0
CAPITAL_AGAINST = {"demanding": "Demanding", "terminal_bet": "Terminal", "burns_capital": "Burns capital",
                   "credit_warn": "Credit"}
RISK_ORDER = {"earnings": 1, "si10": 2, "capital": 3, "concentration": 4, "leverage": 5, "expiry": 6, "credit": 7}
GROSS_HIGH, CUSHION_LOW = 110.0, 25.0   # % of net liq in positions; excess liquidity as % of net liq
PER_KIND = 4              # rows per risk kind before the rest fold into one "+N more" row (a broad book keeps every kind)
MAX_RISKS = 18
KIND_MORE = {"earnings": f"more names report inside {EARN_DAYS} days", "si10": "more names in SI decile 10",
             "capital": "more names with the Capital read against them",
             "expiry": f"more option lines expire inside {EXPIRY_DAYS} days", "credit": "more issuers under credit stress"}
DERIV = {"OPT", "FOP", "WAR", "IOPT"}
DOW = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
MON = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


# ---------------------------------------------------------------- io
def load_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return None


def write_atomic(doc, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    fd = os.open(str(tmp), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(doc, f, separators=(",", ":"), ensure_ascii=False)
    os.replace(tmp, path)


def public_strip_ready(build_public: Path | None = None, stage: Path | None = None):
    """(ready, missing[]). Ready only when BOTH public paths drop web/data/book.json."""
    build_public = build_public or BUILD_PUBLIC          # module globals read at call time (tests patch them)
    stage = stage or STAGE_PUBLIC
    missing = []
    try:
        bp = Path(build_public).read_text()
    except OSError:
        bp = ""
    ok_bp = any("book.json" in ln and ("--exclude" in ln or re.search(r"(^|[\s;&|(])rm\s", ln))
                for ln in bp.splitlines() if ln.strip() and not ln.lstrip().startswith("#"))
    if not ok_bp:
        missing.append("build_public.sh has no line excluding/removing book.json")
    try:
        st = Path(stage).read_text()
    except OSError:
        st = ""
    m = re.search(r"^\s*HELD_DATA=\(([^)]*)\)", st, re.M)
    ok_st = bool(m and re.search(r"(^|[\s'\"])book\.json($|[\s'\"])", m.group(1)))
    if not ok_st:
        missing.append("stage_public_data.sh HELD_DATA does not list book.json")
    return ok_bp and ok_st, missing


# ---------------------------------------------------------------- small helpers
def num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def rnd(v, k=2):
    x = num(v)
    return None if x is None else round(x, k)


def to_date(s):
    if isinstance(s, dt.date):
        return s
    try:
        return dt.date.fromisoformat(str(s)[:10])
    except (TypeError, ValueError):
        return None


def sg(x, k=0) -> str:
    """Signed number with a true minus sign: sg(-60) -> '−60', sg(4.2, 1) -> '+4.2'."""
    return f"{x:+.{k}f}".replace("-", "\u2212")


def fmt_day(d) -> str:
    d = to_date(d)
    return f"{DOW[d.weekday()]} {d.day} {MON[d.month - 1]}" if d else "—"


def rows_by_symbol(doc, key="symbol", prefer=None):
    """{symbol: row} from a row_list or row_dict envelope. prefer=(field, value) keeps that row when a symbol repeats."""
    if not isinstance(doc, dict):
        return {}
    rows = doc.get("rows")
    if isinstance(rows, dict):
        return {k: v for k, v in rows.items() if isinstance(v, dict)}
    out = {}
    for r in rows or []:
        if not isinstance(r, dict):
            continue
        s = r.get(key)
        if not s:
            continue
        if s not in out or (prefer and r.get(prefer[0]) == prefer[1] and out[s].get(prefer[0]) != prefer[1]):
            out[s] = r
    return out


# ---------------------------------------------------------------- boards
def load_boards(web: Path | None = None) -> dict:
    web = web or WEB
    rot_doc = load_json(web / "rotation.json") or {}
    fx = {"USD": 1.0}
    for v in (rot_doc.get("fx") or {}).values():
        if isinstance(v, dict) and v.get("ccy") and num(v.get("per_usd")):
            fx.setdefault(v["ccy"], float(v["per_usd"]))
    rot = rows_by_symbol(rot_doc)
    region_ccy = {k: v.get("ccy") for k, v in (rot_doc.get("fx") or {}).items() if isinstance(v, dict)}
    return {
        "rot": rot,
        "rot_asof": rot_doc.get("as_of"),
        "fx_per_usd": fx,
        "attr": rows_by_symbol(load_json(web / "attribution.json")),
        "val": rows_by_symbol(load_json(web / "valuation_face.json")),
        "opt": rows_by_symbol(load_json(web / "options.json")),
        "oi": rows_by_symbol(load_json(web / "oi.json"), prefer=("book", "near")),
        "bonds": rows_by_symbol(load_json(web / "bonds_by_symbol.json"), key="t"),
        "earn_moves": rows_by_symbol(load_json(web / "earnings_moves.json")),
        "earn_cal": rows_by_symbol(load_json(web / "earnings_calendar.json"), key="s"),
        "universe": set(rot),
        "region_ccy": region_ccy,
    }


def chain_deltas(option_rows, chain_dir: Path | None = None) -> tuple[dict, str | None]:
    """{(underlying, expiry, strike, right): delta} for held contracts, from the newest banked chain parquet — only
    where its `delta` field is a finite number. Read-only; returns ({}, None) when there is no chain or no pandas."""
    if not option_rows:
        return {}, None
    try:
        files = sorted(Path(chain_dir or CHAIN_DIR).glob("*.parquet"))
    except OSError:
        files = []
    if not files:
        return {}, None
    try:
        import pandas as pd
        want = {r["sym"] for r in option_rows}
        df = pd.read_parquet(files[-1], columns=["symbol", "expiry", "strike", "right", "delta"])
        df = df[df["symbol"].isin(want)]
    except Exception:                                    # noqa: BLE001 — a bad parquet must not cost the lens
        return {}, None
    out = {}
    for s, e, k, r, d in df.itertuples(index=False, name=None):
        if d is not None and d == d:
            out[(s, str(e)[:10], round(float(k), 4), str(r)[:1].upper())] = float(d)
    return out, files[-1].stem


# ---------------------------------------------------------------- positions
def paper_standin(web: Path | None = None) -> dict | None:
    doc = load_json((web or WEB) / "paper.json") or {}
    syms = []
    for r in doc.get("rows") or []:
        s = r.get("symbol")
        if s and s not in syms:
            syms.append(s)
    if not syms:
        return None
    return {
        "as_of": doc.get("as_of"), "source": "paper_standin", "base_ccy": None, "account": {}, "fx": {},
        "cash_by_ccy": {}, "requests": 0,
        "positions": [{"symbol": s, "cockpit_symbol": s, "candidates": [s], "sec_type": "STK", "currency": None,
                       "qty": None, "market_value": 1.0, "standin": True} for s in syms],
        "notes": ["STAND-IN: the paper book's symbols, equal weight — not the IBKR book"],
    }


def resolve(pos, universe):
    for c in (pos.get("candidates") or []) + [pos.get("cockpit_symbol"), pos.get("symbol")]:
        if c and c in universe:
            return c, True
    return (pos.get("cockpit_symbol") or pos.get("symbol") or "?"), False


def to_base(amount, ccy, base, book_fx, board_fx):
    """amount in ccy -> base currency: IBKR's own ExchangeRate rows first, the boards' per-USD table second."""
    a = num(amount)
    if a is None:
        return None
    if not ccy or not base or ccy == base:
        return a
    r = num((book_fx or {}).get(ccy))
    if r:
        return a * r
    pu_c, pu_b = num((board_fx or {}).get(ccy)), num((board_fx or {}).get(base))
    if pu_c and pu_b:
        return a / pu_c * pu_b
    return None


def option_label(sym, p) -> str:
    e = to_date(p.get("expiry"))
    k = num(p.get("strike"))
    ks = (f"{k:g}" if k is not None else "?")
    return f"{sym} {e.day} {MON[e.month - 1]} {str(e.year)[2:]} {ks}{p.get('right') or ''}" if e else f"{sym} {ks}{p.get('right') or ''}"


def next_report(sym, boards, today: dt.date):
    """(date, basis, extra{}) for the next report, or None. earnings_moves (M-026, US) > earnings_calendar (watchlist
    names) > rotation days_to_earnings (every name, counted from the boards' as_of; '~' = estimated)."""
    m = boards["earn_moves"].get(sym)
    if m and to_date(m.get("report_date")):
        d = to_date(m["report_date"])
        rd = to_date(m.get("reaction_date"))
        if d >= today or (rd and rd >= today):
            return d, "M-026 model (shadow)", {"session": m.get("session"), "exp_move": rnd(m.get("exp_move_model_pct"), 1),
                                                "implied": rnd(m.get("implied_move_pct"), 1),
                                                "reaction": m.get("reaction_date")}
    c = boards["earn_cal"].get(sym)
    if c and to_date(c.get("d")) and to_date(c["d"]) >= today:
        return to_date(c["d"]), "calendar (" + str(c.get("b") or "?") + ")", {}
    r = boards["rot"].get(sym) or {}
    base = to_date(boards.get("rot_asof"))
    dte = num(r.get("days_to_earnings"))
    if base and dte is not None:
        d = base + dt.timedelta(days=int(dte))
        if d >= today:
            return d, "tape" + (" ~estimated" if r.get("earn_est") else ""), {}
    return None


def build_rows(book, boards, today):
    base = book.get("base_ccy")
    book_fx = book.get("fx") or {}
    out = []
    for p in book.get("positions") or []:
        sym, matched = resolve(p, boards["universe"])
        sec = (p.get("sec_type") or "STK").upper()
        qty = num(p.get("qty"))
        mult = num(p.get("multiplier")) or 1.0
        ccy = p.get("currency") or boards.get("region_ccy", {}).get((boards["rot"].get(sym) or {}).get("region"))
        mv = num(p.get("market_value"))
        est = False
        if mv is None and qty is not None and sec == "STK":
            close = num((boards["rot"].get(sym) or {}).get("close"))
            if close is not None:
                mv, est = qty * close * mult, True
        mv_base = mv if p.get("standin") else to_base(mv, ccy, base, book_fx, boards["fx_per_usd"])
        cost = (abs(qty) * num(p.get("avg_cost"))) if (qty is not None and num(p.get("avg_cost"))) else None
        upnl = num(p.get("unrealized_pnl"))
        r = boards["rot"].get(sym) or {}
        a = boards["attr"].get(sym) or {}
        v = boards["val"].get(sym) or {}
        o = boards["opt"].get(sym) or {}
        b = boards["bonds"].get(sym)
        row = {
            "sym": sym, "matched": matched, "kind": sec, "label": sym if sec not in DERIV else option_label(sym, p),
            "name": r.get("name") or o.get("name") or p.get("symbol"),
            "side": None if qty is None else ("S" if qty < 0 else "L"), "qty": None if qty is None else abs(qty),
            "ccy": ccy, "mv": rnd(mv_base, 2), "mv_local": rnd(mv, 2), "mv_est": est or None,
            "upnl_pct": rnd(upnl / cost * 100, 1) if (upnl is not None and cost) else None,
            "region": r.get("region"), "sector": r.get("sector"), "mcap": num(r.get("mcap")),
            "r_1m": rnd(r.get("r_1m"), 2), "r_3m": rnd(r.get("r_3m"), 2), "r_1d": rnd(r.get("r_1d"), 2),
            "own_1m": rnd(a.get("resid_1m"), 2), "own_3m": rnd(a.get("resid_3m"), 2),
            "mom": rnd(r.get("mom_score"), 1), "mom_bucket": r.get("mom_bucket"),
            "si_dec": r.get("si_decile"), "si_dtc": rnd(r.get("si_dtc"), 1),
            "hurdle": rnd(v.get("hurdle"), 1), "hurdle_basis": v.get("hurdle_basis"), "req_cagr": rnd(v.get("req_cagr"), 1),
            "vdict": v.get("vdict"), "roic_spread": rnd(v.get("roic_spread"), 1),
            "iv30": rnd(o.get("iv30"), 1), "iv_rank": rnd(o.get("iv_rank"), 0), "exp_move": rnd(o.get("exp_move"), 1),
            "bond": None, "opt": None, "earn_in": None, "earn_date": None, "earn_basis": None, "earn": None,
        }
        if b:
            row["bond"] = {"rating": b.get("official_l"), "implied": b.get("implied_l"), "gap": b.get("gap"),
                           "gs_w": rnd(b.get("gs_w"), 0), "ytw_w": rnd(b.get("ytw_w"), 2), "junk_dist": b.get("junk_dist"),
                           "down_90": b.get("down_90"), "n": b.get("n"), "due_1y": num(b.get("due_1y")),
                           "out": num(b.get("out"))}
        if sec in DERIV:
            e = to_date(p.get("expiry"))
            row["opt"] = {"expiry": p.get("expiry"), "strike": num(p.get("strike")), "right": p.get("right"),
                          "mult": mult, "dte": (e - today).days if e else None, "delta": None}
        nr = next_report(sym, boards, today)
        if nr:
            d, basis, extra = nr
            days = (d - today).days
            if extra.get("reaction") and d < today:
                days = 0
            row.update(earn_in=days, earn_date=d.isoformat(), earn_basis=basis, earn=extra or None)
        out.append(row)
    return out


def apply_weights(rows, book):
    acct = book.get("account") or {}
    nl = num(acct.get("net_liq"))
    gross = sum(abs(r["mv"]) for r in rows if r["mv"] is not None)
    denom = nl if (nl and nl > 0) else (gross or None)
    for r in rows:
        r["w"] = rnd(r["mv"] / denom * 100, 2) if (denom and r["mv"] is not None) else None
    return denom, ("net_liq" if (nl and nl > 0) else "gross")


def names_view(rows):
    """One entry per underlying name: stock + options on it summed (weights), board fields from the first row."""
    names = {}
    for r in rows:
        n = names.setdefault(r["sym"], {"sym": r["sym"], "w": 0.0, "rows": [], "row": r})
        n["w"] += r["w"] or 0.0
        n["rows"].append(r)
        if r["kind"] == "STK":
            n["row"] = r
    return sorted(names.values(), key=lambda n: -abs(n["w"]))


def weighted(names, field, total_abs):
    num_, den = 0.0, 0.0
    for n in names:
        v = num(n["row"].get(field))
        if v is None or not n["w"]:
            continue
        num_ += abs(n["w"]) * v
        den += abs(n["w"])
    return (rnd(num_ / den, 2) if den else None), (rnd(den / total_abs * 100, 0) if total_abs else None)


def exposure(rows, key, extra=None):
    agg = {}
    for r in rows:
        k = r.get(key) or ("Unmatched" if key != "ccy" else "?")
        e = agg.setdefault(k, {"k": k, "w": 0.0, "n": set()})
        e["w"] += r["w"] or 0.0
        e["n"].add(r["sym"])
    for k, w in (extra or {}).items():
        e = agg.setdefault(k, {"k": k, "w": 0.0, "n": set()})
        e["w"] += w
        e["cash"] = round(e.get("cash", 0.0) + w, 2)
    out = [{"k": e["k"], "w": round(e["w"], 2), "n": len(e["n"]), **({"cash": e["cash"]} if "cash" in e else {})}
           for e in agg.values()]
    return sorted(out, key=lambda e: -abs(e["w"]))


def risk_items(rows, names, stats, today, unit="of net liq"):
    items = []
    for n in names:
        r, w = n["row"], n["w"]
        if r.get("earn_in") is not None and 0 <= r["earn_in"] <= EARN_DAYS:
            ex = r.get("earn") or {}
            sess = {"after_close": "after the close", "before_open": "before the open"}.get(ex.get("session"), "")
            detail = (f"in {r['earn_in']} d" if r["earn_in"] else "today") + f" · {w:.1f}% {unit}"
            implied = ex.get("implied") if ex.get("implied") is not None else r.get("exp_move")
            if ex.get("exp_move") is not None:
                detail += f" · model expects ±{ex['exp_move']:.1f}%"
                if ex.get("implied") is not None:
                    detail += f" (options imply ±{ex['implied']:.1f}%)"
            elif r.get("exp_move") is not None:
                detail += f" · options imply ±{r['exp_move']:.1f}% to the near expiry"
            if implied is not None and unit == "of net liq":
                detail += f" · ≈ ±{abs(w) * implied / 100:.1f}% of net liq at the implied move"
            detail += f" · date: {r.get('earn_basis')}"
            big = (ex.get("exp_move") or r.get("exp_move") or 0) >= 8
            move = implied if implied is not None else (ex.get("exp_move") or 5.0)
            items.append({"kind": "earnings", "sym": n["sym"], "w": round(w, 2),
                          "impact": round(abs(w) * move / 100, 3), "days": r["earn_in"],
                          "sev": "red" if (abs(w) >= 10 or big) else "amber",
                          "title": f"{n['sym']} reports {fmt_day(r['earn_date'])}" + (f", {sess}" if sess else ""),
                          "short": f"{n['sym']} reports {fmt_day(r['earn_date'])} ({abs(w):.0f}% {unit})",
                          "detail": detail})
        if r.get("si_dec") == 10:
            items.append({"kind": "si10", "sym": n["sym"], "w": round(w, 2), "sev": "red" if abs(w) >= 10 else "amber",
                          "title": f"{n['sym']} sits in short-interest decile 10",
                          "short": f"{n['sym']} in SI decile 10 ({abs(w):.0f}% {unit})",
                          "detail": (f"{r['si_dtc']:.1f} days to cover · " if r.get("si_dtc") is not None else "")
                          + f"{w:.1f}% {unit} · decile 10 is a measured laggard on the Markets SI study — a sizing "
                            "flag, not a timing signal"})
        vd, h = r.get("vdict"), r.get("hurdle")
        if vd in CAPITAL_AGAINST or (h is not None and h >= HURDLE_HIGH):
            why = []
            if vd in CAPITAL_AGAINST:
                why.append(f"Capital read {CAPITAL_AGAINST[vd]}")
            if h is not None:
                why.append(f"hurdle {sg(h, 1)} pp ({'the price needs growth above' if h > 0 else 'the price accepts growth below'}"
                           f" its {r.get('hurdle_basis') or ''} record)".replace("  ", " "))
            if r.get("req_cagr") is not None:
                why.append(f"Req g {r['req_cagr']:.1f}%")
            items.append({"kind": "capital", "sym": n["sym"], "w": round(w, 2), "sev": "amber",
                          "title": f"{n['sym']}: {why[0]}",
                          "short": f"{n['sym']} {why[0].lower()} ({abs(w):.0f}% {unit})",
                          "detail": " · ".join(why[1:] + [f"{w:.1f}% {unit}",
                                                          "descriptive only (Capital columns tested 2026-09-04, not proven)"])})
        bd = r.get("bond") or {}
        stressed = []
        if (bd.get("down_90") or 0) > 0:
            stressed.append(f"{bd['down_90']} downgrade(s) in 90 days")
        if bd.get("junk_dist") is not None and bd["junk_dist"] <= 1:
            stressed.append("one notch or less from junk" if bd["junk_dist"] >= 0 else "rated junk")
        if (bd.get("gap") or 0) >= 2:
            stressed.append(f"bonds trade {bd['gap']} notches below the agency rating")
        if stressed:
            items.append({"kind": "credit", "sym": n["sym"], "w": round(w, 2), "sev": "amber",
                          "title": f"{n['sym']} credit: {stressed[0]}",
                          "short": f"{n['sym']} credit stress ({abs(w):.0f}% {unit})",
                          "detail": " · ".join(stressed[1:] + [f"rated {bd.get('rating') or '—'} (market-implied "
                                                               f"{bd.get('implied') or '—'})", f"{w:.1f}% {unit}"])})
    for r in rows:
        o = r.get("opt") or {}
        if o.get("dte") is not None and 0 <= o["dte"] <= EXPIRY_DAYS:
            items.append({"kind": "expiry", "sym": r["sym"], "w": r["w"] or 0.0,
                          "sev": "red" if o["dte"] <= 3 else "amber",
                          "title": f"{r['label']} expires {fmt_day(o['expiry'])}",
                          "short": f"{r['label']} expires in {o['dte']} d",
                          "detail": f"in {o['dte']} d · {r['side'] or ''} {r['qty'] or ''} · {(r['w'] or 0):.1f}% {unit}"})
    if names and (stats["top1_w"] >= TOP1_HIGH or stats["top5_pct"] >= TOP5_HIGH or
                  (stats["eff_n"] is not None and stats["eff_n"] < EFFN_LOW)):
        few = stats["n_names"] <= 5
        items.append({"kind": "concentration", "sym": stats["top1_sym"], "w": stats["top1_w"],
                      "sev": "red" if stats["top1_w"] >= 35 else "amber",
                      "title": (f"Concentration: {stats['top1_sym']} alone is {stats['top1_w']:.0f}% {unit}" if few
                                else f"Concentration: top-5 hold {stats['top5_pct']:.0f}% {unit}"),
                      "short": f"{stats['top1_sym']} alone {stats['top1_w']:.0f}% {unit}" + (
                          "" if few else f", top-5 {stats['top5_pct']:.0f}%"),
                      "detail": (f"top-5 {stats['top5_pct']:.0f}% · " if not few else "")
                      + f"effective {stats['eff_n']:.1f} names (1/Σw² over position weights) · "
                        f"{stats['n_names']} name{'s' if stats['n_names'] != 1 else ''} in all"})
    gp, cu = stats.get("gross_pct"), stats.get("excess_liq_pct")
    if (gp is not None and gp > GROSS_HIGH) or (cu is not None and cu < CUSHION_LOW):
        bits = []
        if stats.get("cash_pct") is not None:
            bits.append(f"cash {sg(stats['cash_pct'])}% {unit}")
        if stats.get("margin_pct") is not None:
            bits.append(f"maintenance margin {stats['margin_pct']:.0f}%")
        if cu is not None:
            bits.append(f"excess liquidity {cu:.0f}% {unit} (IBKR liquidates below 0)")
        if gp is not None:
            bits.append(f"a 10% fall across the book ≈ −{gp / 10:.0f}% {unit}")
        items.append({"kind": "leverage", "sym": None, "w": gp or 0.0,
                      "sev": "red" if ((cu is not None and cu < 10) or (gp or 0) > 200) else "amber",
                      "title": f"Leverage: {gp:.0f}% {unit} in positions" if gp is not None
                               else f"Margin cushion {cu:.0f}% {unit}",
                      "short": f"{gp:.0f}% {unit} invested on margin" if gp is not None else f"cushion {cu:.0f}%",
                      "detail": " · ".join(bits)})
    out = []
    for kind in sorted(RISK_ORDER, key=RISK_ORDER.get):
        grp = [it for it in items if it["kind"] == kind]
        # heaviest first inside a kind; for earnings "heaviest" is the book move at the implied size, sooner first on ties
        grp.sort(key=lambda it: (-(it.get("impact") if it.get("impact") is not None else abs(it.get("w") or 0)),
                                 it.get("days", 99)))
        out += grp[:PER_KIND]
        rest = grp[PER_KIND:]
        if rest:
            wsum = sum(abs(it.get("w") or 0) for it in rest)
            syms = [it["sym"] for it in rest if it.get("sym")]
            names = ", ".join(syms[:8]) + ("…" if len(syms) > 8 else "")
            out.append({"kind": kind, "sym": None, "w": round(wsum, 2), "more": len(rest),
                        "sev": "red" if any(it["sev"] == "red" for it in rest) and wsum >= 10 else "amber",
                        "title": f"+{len(rest)} {KIND_MORE.get(kind, 'more')}",
                        "short": f"{len(rest)} {KIND_MORE.get(kind, 'more')}",
                        "detail": f"{wsum:.1f}% {unit} together · {names}"})
    for i, it in enumerate(out, 1):
        it["rank"] = i
        it.pop("impact", None)
        it.pop("days", None)
    return out


def verdict(stats, risks, source, unit="of net liq"):
    n = stats["n_names"]
    if not n:
        return "No open positions in the book.", "green"
    if source == "paper_standin":
        head = f"STAND-IN (paper book, equal weight): {n} names"
    elif stats.get("invested_pct") is not None:
        head = f"{n} name{'s' if n != 1 else ''}, {stats['invested_pct']:.0f}% of net liq invested"
        if stats.get("cash_pct") is not None and stats["cash_pct"] < 0:
            head += f" (on margin: cash {sg(stats['cash_pct'])}%)"
    else:
        head = f"{n} name{'s' if n != 1 else ''}"
    clauses = []
    if stats["n_earn_10d"]:
        clauses.append(f"{stats['n_earn_10d']} report{'s' if stats['n_earn_10d'] != 1 else ''} inside {EARN_DAYS} days "
                       f"({stats['w_earn_10d']:.0f}% {unit})")
    if stats["n_si10"]:
        clauses.append(f"{stats['n_si10']} in SI decile 10")
    if stats["n_capital_against"]:
        clauses.append(f"{stats['n_capital_against']} with the Capital read against them")
    if stats["n_names"] > 5:
        clauses.append(f"top-5 hold {stats['top5_pct']:.0f}%")
    else:
        clauses.append(f"largest {stats['top1_sym']} {stats['top1_w']:.0f}%")
    lead = f"Biggest risk: {risks[0]['short']}" if risks else "No flagged risk"
    tone = "red" if any(r["sev"] == "red" for r in risks) else ("amber" if risks else "green")
    return f"{lead} — {head}; " + ", ".join(clauses) + ".", tone


def build(book, boards, now=None) -> dict:
    now = now or dt.datetime.now(dt.timezone.utc)
    today = now.astimezone(SGT).date()
    source = book.get("source") or "ibkr"
    rows = build_rows(book, boards, today)
    denom, basis = apply_weights(rows, book)
    names = names_view(rows)

    # option deltas: only where the banked chain carries the field
    opt_rows = [r for r in rows if r["opt"]]
    deltas, chain_date = chain_deltas(opt_rows)
    for r in opt_rows:
        o = r["opt"]
        key = (r["sym"], str(o.get("expiry") or "")[:10], round(o["strike"], 4) if o.get("strike") is not None else None,
               (o.get("right") or "")[:1].upper())
        o["delta"] = rnd(deltas.get(key), 3)

    acct = book.get("account") or {}
    nl = num(acct.get("net_liq"))
    total_abs = sum(abs(n["w"]) for n in names) or 0.0
    wsorted = [abs(n["w"]) for n in names]
    top5 = sum(wsorted[:5])
    gross_w = [abs(n["w"]) / total_abs for n in names] if total_abs else []
    eff_n = (1.0 / sum(x * x for x in gross_w)) if gross_w else None
    earn = [n for n in names if n["row"].get("earn_in") is not None and 0 <= n["row"]["earn_in"] <= EARN_DAYS]
    si910 = [n for n in names if (n["row"].get("si_dec") or 0) >= 9]
    si10 = [n for n in names if n["row"].get("si_dec") == 10]
    cap_against = [n for n in names if n["row"].get("vdict") in CAPITAL_AGAINST or
                   (n["row"].get("hurdle") is not None and n["row"]["hurdle"] >= HURDLE_HIGH)]
    w_h, cov_h = weighted(names, "hurdle", total_abs)
    w_rc, cov_rc = weighted(names, "req_cagr", total_abs)
    w_1m, cov_1m = weighted(names, "r_1m", total_abs)
    w_3m, _ = weighted(names, "r_3m", total_abs)
    w_o1, cov_o1 = weighted(names, "own_1m", total_abs)
    w_o3, _ = weighted(names, "own_3m", total_abs)
    stats = {
        "n_positions": len(rows), "n_names": len(names),
        "n_stock": sum(1 for r in rows if r["kind"] == "STK"), "n_option": len(opt_rows),
        "n_other": sum(1 for r in rows if r["kind"] not in DERIV and r["kind"] != "STK"),
        "n_unmatched": sum(1 for r in rows if not r["matched"]),
        "weight_basis": basis, "base_ccy": book.get("base_ccy"), "net_liq": rnd(nl, 2),
        "cash": rnd(acct.get("cash"), 2), "cash_pct": rnd(num(acct.get("cash")) / nl * 100, 1) if (nl and num(acct.get("cash")) is not None) else None,
        "invested_pct": rnd(sum(n["w"] for n in names), 1) if basis == "net_liq" else None,
        "gross_pct": rnd(total_abs, 1) if basis == "net_liq" else None,
        "long_pct": rnd(sum(n["w"] for n in names if n["w"] > 0), 1),
        "short_pct": rnd(-sum(n["w"] for n in names if n["w"] < 0), 1),
        "margin_pct": rnd(num(acct.get("maint_margin")) / nl * 100, 1) if (nl and num(acct.get("maint_margin")) is not None) else None,
        "excess_liq_pct": rnd(num(acct.get("excess_liq")) / nl * 100, 1) if (nl and num(acct.get("excess_liq")) is not None) else None,
        "top1_sym": names[0]["sym"] if names else None, "top1_w": round(abs(names[0]["w"]), 2) if names else 0.0,
        "top5_pct": round(top5, 1), "eff_n": rnd(eff_n, 1),
        "w_hurdle": w_h, "hurdle_cov_pct": cov_h, "w_req_cagr": w_rc, "req_cagr_cov_pct": cov_rc,
        "w_r_1m": w_1m, "w_r_3m": w_3m, "ret_cov_pct": cov_1m, "w_own_1m": w_o1, "w_own_3m": w_o3, "own_cov_pct": cov_o1,
        "n_si_9_10": len(si910), "w_si_9_10": round(sum(abs(n["w"]) for n in si910), 1),
        "n_si10": len(si10), "n_earn_10d": len(earn), "w_earn_10d": round(sum(abs(n["w"]) for n in earn), 1),
        "n_capital_against": len(cap_against),
    }
    unit = "of net liq" if basis == "net_liq" else "of the book"
    risks = risk_items(rows, names, stats, today, unit)
    sentence, tone = verdict(stats, risks, source, unit)

    # currency exposure counts cash too (it is FX exposure as much as a stock is)
    cash_w = {}
    if basis == "net_liq":
        for ccy, amt in (book.get("cash_by_ccy") or {}).items():
            b = to_base(amt, ccy, book.get("base_ccy"), book.get("fx") or {}, boards["fx_per_usd"])
            if b is not None and nl:
                cash_w[ccy] = round(b / nl * 100, 2)
    options = None
    if opt_rows:
        per = {}
        for r in opt_rows:
            o = r["opt"]
            e = per.setdefault(r["sym"], {"sym": r["sym"], "contracts": 0, "with_delta": 0, "delta_shares": 0.0})
            q = (r["qty"] or 0) * (-1 if r["side"] == "S" else 1)
            e["contracts"] += 1
            if o.get("delta") is not None:
                e["with_delta"] += 1
                e["delta_shares"] += q * (o.get("mult") or 100) * o["delta"]
        for e in per.values():
            e["delta_shares"] = round(e["delta_shares"], 1) if e["with_delta"] else None
        n_d = sum(1 for r in opt_rows if r["opt"].get("delta") is not None)
        options = {"n": len(opt_rows), "underlyings": sorted(per.values(), key=lambda e: e["sym"]),
                   "delta_cov": f"{n_d} of {len(opt_rows)}", "chain_date": chain_date, "gamma": None, "vega": None,
                   "note": ("Delta per contract from the banked chain (data/chain_history) where IBKR returned it; gamma "
                            "and vega are not stored per contract on disk, so they are not shown — nothing is fetched.")}

    pos_asof = book.get("as_of")
    age_h = None
    try:
        t = dt.datetime.fromisoformat(str(pos_asof).replace("Z", "+00:00"))
        if t.tzinfo is None:
            t = t.replace(tzinfo=dt.timezone.utc)
        age_h = round((now - t).total_seconds() / 3600, 1)
    except (TypeError, ValueError):
        pass
    notes = list(book.get("notes") or [])
    if source == "ibkr" and age_h is not None and age_h > 36:
        notes.append(f"positions are {age_h / 24:.1f} days old — the Gateway has not been reached since")
    if stats["n_unmatched"]:
        notes.append(f"{stats['n_unmatched']} position(s) not on any board (shown without board fields)")

    for r in rows:
        r.pop("mcap", None)
    rows.sort(key=lambda r: (-(abs(r["w"]) if r["w"] is not None else -1), r["label"]))
    return {
        "as_of": boards.get("rot_asof"), "positions_as_of": pos_asof, "positions_age_h": age_h,
        "built_at": now.strftime("%Y-%m-%dT%H:%M:%SZ"), "source": source, "private": True,
        "verdict": sentence, "tone": tone, "risks": risks[:MAX_RISKS], "n_risks": len(risks),
        "stats": stats,
        "exposure": {"market": exposure(rows, "region"), "sector": exposure(rows, "sector"),
                     "currency": exposure(rows, "ccy", cash_w)},
        "options": options, "rows": rows, "notes": notes,
        "method": ("Live IBKR positions (read-only: positions + account summary + IBKR's own marks, no market data) "
                   "joined by symbol to the boards: Markets (rotation + attribution), Capital (valuation_face — "
                   "descriptive only), Options (options.json; per-contract delta from the banked chain where on disk), "
                   "Bonds (bonds_by_symbol) and earnings (M-026 model > calendar > tape). Weights are % of net "
                   "liquidation in the account's base currency (IBKR exchange rates); the stand-in uses equal weights. "
                   f"Risks rank: earnings inside {EARN_DAYS} days, SI decile 10, Capital read against the name "
                   f"(Demanding / Terminal / Burns capital / Credit, or hurdle ≥ +{HURDLE_HIGH:.0f} pp), concentration "
                   f"(top name ≥ {TOP1_HIGH:.0f}%, top-5 ≥ {TOP5_HIGH:.0f}% or effective names < {EFFN_LOW:.0f}), "
                   f"options inside {EXPIRY_DAYS} days of expiry, then credit stress; heavier weight first inside each."),
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--preview", action="store_true",
                    help="write web/data/book.json even though the public build does not strip it yet (local check)")
    ap.add_argument("--standin", action="store_true", help="build from the paper book even if positions exist")
    args = ap.parse_args(argv)

    book = None if args.standin else load_json(BOOK_IN)
    if not book or not isinstance(book.get("positions"), list):
        book = paper_standin()
        if not book:
            print("build_book_lens: no positions file and no paper book — nothing built")
            return 0
    boards = load_boards()
    if not boards["rot"]:
        print("build_book_lens: rotation.json missing or empty — nothing built (the lens needs the Markets board)")
        return 0
    doc = build(book, boards)
    write_atomic(doc, OUT_PRIVATE)
    ready, missing = public_strip_ready()
    st = doc["stats"]
    line = (f"build_book_lens: {doc['source']} · {st['n_positions']} position(s) / {st['n_names']} name(s) · "
            f"{st['n_unmatched']} unmatched · {doc['n_risks']} risk row(s) · tone {doc['tone']}")
    if ready or args.preview:
        write_atomic(doc, OUT_WEB)
        print(line + f" · web/data/book.json{' (PREVIEW — public build does not strip it yet)' if not ready else ''}")
    else:
        removed = False
        if OUT_WEB.exists():
            OUT_WEB.unlink()
            removed = True
        print(line + " · data/book_lens.json only — web/data/book.json HELD BACK"
              + (" (stale copy removed)" if removed else "") + ": " + "; ".join(missing))
    return 0


if __name__ == "__main__":
    sys.exit(main())
