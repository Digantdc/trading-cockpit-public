"""IPO history — builder: checkpoints + live feed + TradingView prices -> web/data/ipo_history.json.

    python3 pipeline/build_ipo_history.py                 # nightly: build, pull ≤ --max-pull new symbols' bars
    python3 pipeline/build_ipo_history.py --bars-only     # detached backfill of the day-1 bars cache, no write
    python3 pipeline/build_ipo_history.py --no-tv         # no TradingView calls: carry the last file's prices
    python3 pipeline/build_ipo_history.py --dry-run       # build and print, write nothing
    python3 pipeline/build_ipo_history.py --check         # validate the written file, exit 1 on a problem

Steps
  1 LOAD   data/ipo_history/<cc>.json checkpoints (ipo_hist_fetch.py writes them), every market present.
  2 JOIN   web/data/ipo.json (the live feed): its listed rows since 2021-01-01 join by id — the live row fills
           the history row's blanks (lead managers, sector, industry, English name, deal size) and a listing
           the history lacks (the newest days, a market whose history module is not written) is added.
           Two rows sharing an id years apart are two companies on a recycled code (dedupe_listings).
  3 FX     deal_size_usd = deal_size_lc at the listing month's average rate from data/fx_series.parquet
           (TradingView FX history), else the live feed's current fx_per_usd, else ipo_common's table.
  4 TV     one scanner pass (close, market_cap_basic, sector, industry, description, time, timezone) in
           chunks of 200: last + last_asof (the bar's exchange-local session day), mcap_usd = TODAY's market
           cap (USD on the global endpoint), trading = the symbol still resolves, sector = TradingView's
           sector mapped to GICS-11 (build_ipo.tv_gics; SPACs stay Financials, a placeholder industry or
           "Miscellaneous" keeps the source's guess), industry when the source gave none, name_en from the
           description when the native name is not Latin text.
  5 BARS   data/ipo_history/tv_bars.json: per TradingView symbol the five daily bars from the listing day
           (tv_ws_history.pull_daily, split-adjusted, ≤4 sockets) — a symbol is pulled once ever; an empty
           reply is retried after RETRY_EMPTY_DAYS. data/ohlcv.parquet is NOT reused for these bars: its
           history is dividend-adjusted (NVDA 2024-06-03 closes 114.80 there vs 115.00 split-only), which
           would bias a day-1 move against the issue price by the dividends paid since.
  6 PRICE  day1_ret / day1_src / since_ret by ipo_hist_common.day1_and_since (the contract's split guard);
           the live feed's own TradingView day-1 capture fills day1 when no bar qualifies.
  6b SIZE  a deal size over 10× the company's value at its offer price (mcap_usd ÷ (1 + since_ret)) is a
           unit error: blanked, listed in stats.size_rejected and printed as a WARN line (guard_sizes).
  6c KIND  kind = ipo · direct · spac · fpo · second_listing · reit_invit (pipeline/ipo_kind.py: curated decisions,
           FPO names, SPAC, direct, A+H twins dated from web/data/dup_lines.json, Japan no-offering listings,
           REIT/InvIT); stats.kinds counts them, stats.kind_candidates lists cross-listings left undecided.
  7 WRITE  columnar envelope (as_of, built_at, since, method, sources, cols, rows, stats), atomic; refuses
           to write fewer than MIN_ROWS rows or under half the previous file's rows; warns over 3 MB.
Fractions everywhere (0.12 = +12%). No fair-value / upside / consensus / rating field.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import sys
import re
import time
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))

import ipo_common as ic  # noqa: E402
import ipo_hist_common as hc  # noqa: E402
import ipo_kind  # noqa: E402

MIN_ROWS = 100
SIZE_TARGET = 3_000_000
TV_CHUNK = 200
TV_GAP_S = 1.0
TV_COLS = ["close", "market_cap_basic", "sector", "industry", "description", "time", "timezone", "type"]
BARS_KEEP = 5
BAR_BATCH = 40
WS_CONCURRENCY = 4                    # TradingView anonymous websocket: never more than 4 sockets
MAX_PULL_DEFAULT = 300
RETRY_EMPTY_DAYS = 14
SAME_SYMBOL_DAYS = 10                 # a cached bar window for another list date is pulled again
PLACEHOLDER_INDUSTRIES = ("Financial Conglomerates", "Miscellaneous")
SGT = ZoneInfo("Asia/Singapore")


def bars_path() -> Path:
    return hc.HIST_DIR / "tv_bars.json"


def _r(v, nd=4):
    if v is None or isinstance(v, bool):
        return v
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f):
        return None
    return round(f, nd)


def _sig(v, n=6):
    if v is None:
        return None
    f = float(v)
    if f == 0 or not math.isfinite(f):
        return None
    return float(f"{f:.{n}g}")


# --------------------------------------------------------------------------- 1 LOAD
def load_checkpoints(markets=hc.MARKETS) -> tuple[list[dict], list[dict]]:
    rows, sources = [], []
    for cc in markets:
        ck = hc.read_checkpoint(cc)
        if not ck:
            continue
        rows.extend(r for r in ck["rows"] if isinstance(r, dict))
        s = dict(ck.get("source") or {})
        s.setdefault("id", f"{cc.lower()}_hist")
        s["_cc"] = cc
        s["asof"] = ck.get("as_of")
        sources.append(s)
    return rows, sources


# --------------------------------------------------------------------------- 2 JOIN
def live_listed(live: dict, since=hc.SINCE, until=None) -> list[dict]:
    """History rows from the live feed's listed rows (list date within the window)."""
    until = until or hc.today()
    out = []
    for r in (live or {}).get("rows") or []:
        if not isinstance(r, dict) or r.get("status") != "listed" or r.get("cc") not in hc.MARKETS:
            continue
        day = ((r.get("dates") or {}).get("list"))
        if not hc.in_window(day, since, until):
            continue
        lst = r.get("listing") or {}
        d1 = lst.get("day1_ret")
        row = hc.new_row(
            id=r["id"], ticker=r.get("ticker"), tv_symbol=r.get("tv_symbol"), name=r.get("name"),
            name_en=r.get("name_en"), market=r.get("market"), cc=r.get("cc"), exchange=r.get("exchange"),
            board=r.get("board"), sector=r.get("sector") or "Other", industry=r.get("industry"), list_date=day,
            currency=r.get("currency"), issue_price=r.get("issue_price"), deal_size_lc=r.get("deal_size_lc"),
            deal_size_usd=r.get("deal_size_usd"), is_spac=bool(r.get("is_spac")), is_reit=bool(r.get("is_reit")),
            lead_managers=[str(x) for x in (r.get("lead_managers") or []) if x],
            _live=True, _live_day1=(float(d1) / 100.0 if isinstance(d1, (int, float)) else None))
        out.append(row)
    return out


def drop_live_twins(hist: list[dict], live_rows: list[dict]) -> list[dict]:
    """A live-only row WITHOUT a TradingView symbol that matches another row of the same market on listing day,
    issue price and deal size (all three present) is the same deal under a second id — the live feed carries
    KIND's kr:kind-20260129000215 beside 38.co.kr's kr:n2316 for ELICE (2026-10-20) — and is dropped."""
    have = {r["id"].split("@", 1)[0] for r in hist}

    def key(r):
        k = (r.get("cc"), r.get("list_date"), r.get("issue_price"), r.get("deal_size_lc"))
        return k if all(v not in (None, "", 0) for v in k) else None

    priced = {}
    for r in list(hist) + list(live_rows):
        if r.get("tv_symbol") and key(r):
            priced.setdefault(key(r), r["id"])
    return [r for r in live_rows if r["id"] in have or r.get("tv_symbol") or not key(r)
            or priced.get(key(r)) in (None, r["id"])]


def join_live(hist: list[dict], live_rows: list[dict]) -> tuple[list[dict], int]:
    """History values win; the live row fills blanks; a live-only listing is added (unless it is a twin)."""
    live_rows = drop_live_twins(hist, live_rows)
    have = {r["id"].split("@", 1)[0] for r in hist}
    added = sum(1 for r in live_rows if r["id"] not in have)
    merged = hc.dedupe_listings(list(live_rows) + list(hist))
    return merged, added


# --------------------------------------------------------------------------- 3 FX
def apply_fx(rows, fx: hc.FxHistory) -> None:
    for r in rows:
        ccy = r.get("currency") or ic.CC_CCY.get(r.get("cc"))
        r["currency"] = ccy
        if r.get("is_direct"):                        # a direct listing raised nothing: no size, even one a merge carried
            r["deal_size_lc"] = r["deal_size_usd"] = None
            continue
        if r.get("deal_size_lc") and ccy:
            if ccy == "USD":
                r["deal_size_usd"] = r["deal_size_lc"]
            else:
                usd = fx.to_usd(r["deal_size_lc"], ccy, r.get("list_date"))
                r["deal_size_usd"] = usd if usd else r.get("deal_size_usd")


# --------------------------------------------------------------------------- 4 TV scanner
def _default_scan(tickers, columns):
    import tv_source
    return tv_source.scan(tickers, columns=columns)


def tv_scan(symbols, scan=None, sleep=time.sleep, notes=None) -> tuple[dict, bool]:
    """({SYMBOL: {col: value}}, answered?) — never raises; a chunk that errors is retried once."""
    scan = scan or _default_scan
    notes = notes if notes is not None else []
    syms = sorted(set(s for s in symbols if s))
    out, answered = {}, False
    for n, i in enumerate(range(0, len(syms), TV_CHUNK)):
        if n:
            sleep(TV_GAP_S)
        chunk = syms[i:i + TV_CHUNK]
        res = None
        for attempt in range(2):
            try:
                res = scan(chunk, TV_COLS)
            except Exception as e:                    # noqa: BLE001 — TradingView is optional
                notes.append(f"scan error {type(e).__name__}: {str(e)[:80]}")
                res = None
            if res:
                break
            sleep(4.0)
        if res:
            answered = True
            for k, v in res.items():
                if isinstance(v, dict):
                    out[str(k).upper()] = v
    return out, answered


US_VENUES = ("NASDAQ", "NYSE", "AMEX")


def _name_key(name) -> str:
    """First significant word of a company name, lower-case ("The Real Good Food Co" -> "real")."""
    for w in re.findall(r"[a-z0-9]+", str(name or "").lower()):
        if w not in ("the", "a", "an") and len(w) > 1:
            return w
    return ""


def retry_us_venues(rows, res: dict, scan=None, sleep=time.sleep, notes=None) -> dict:
    """US symbols the scanner did not know, tried under the other two venues (2026-10-16). Nasdaq's
    calendar prints the PROPOSED exchange; a deal that listed elsewhere, or moved since, otherwise reads
    as delisted. A hit counts only when TradingView's name starts with the same word as the row's (a
    ticker can be reused by another company). Returns {old symbol: new symbol}; res gains the hits."""
    want: dict[str, list] = {}
    for r in rows:
        sym = r.get("tv_symbol")
        if r.get("cc") != "US" or r.get("is_spac") or not sym or sym.upper() in res or ":" not in sym:
            continue
        ex, tk = sym.upper().split(":", 1)
        for v in US_VENUES:
            if v != ex:
                want.setdefault(f"{v}:{tk}", []).append(r)
    if not want:
        return {}
    got, _ = tv_scan(list(want), scan=scan, sleep=sleep, notes=notes)
    moved: dict[str, str] = {}
    for alt, d in got.items():
        for r in want.get(alt, []):
            old = r["tv_symbol"]
            key = _name_key(r.get("name"))
            if old in moved or not key or key not in str(d.get("description") or "").lower():
                continue
            moved[old] = alt
            res[alt] = d
    return moved


def _bar_day(sym, d, now) -> str | None:
    t = d.get("time")
    if isinstance(t, bool) or not isinstance(t, (int, float)) or t <= 0:
        return None
    try:
        z = ZoneInfo(d.get("timezone")) if d.get("timezone") else dt.timezone.utc
    except Exception:                                 # noqa: BLE001
        z = dt.timezone.utc
    return dt.datetime.fromtimestamp(t, z).date().isoformat()


def apply_scan(rows, res: dict, answered: bool, now=None) -> dict:
    import build_ipo as bi                            # tv_gics / latin_name / needs_english (live builder)
    now = now or dt.datetime.now(SGT)
    info = {"priced": 0, "not_found": 0, "sector_from_tv": 0, "named": 0}
    for r in rows:
        sym = r.get("tv_symbol")
        d = res.get(sym.upper()) if sym else None
        if d is None:
            if sym and answered:
                r["trading"] = False
                info["not_found"] += 1
            elif "@" in (r.get("id") or ""):
                r["trading"] = False
            continue
        close = d.get("close")
        r["trading"] = True
        if isinstance(close, (int, float)) and close > 0:
            r["last"] = _sig(close)
            r["last_asof"] = _bar_day(sym, d, now)
            info["priced"] += 1
        cap = d.get("market_cap_basic")
        r["mcap_usd"] = round(float(cap)) if isinstance(cap, (int, float)) and cap > 0 else None
        ind = d.get("industry")
        if ind and not r.get("industry"):
            r["industry"] = str(ind)
        if not r.get("is_spac") and ind not in PLACEHOLDER_INDUSTRIES:
            sec = bi.tv_gics(d.get("sector"), ind)
            if sec != "Other":
                if sec != r.get("sector"):
                    info["sector_from_tv"] += 1
                r["sector"] = sec
        if not r.get("name_en") and bi.needs_english(r.get("name")):
            en = bi.latin_name(d.get("description"))
            if en:
                r["name_en"] = en
                info["named"] += 1
    return info


def carry_previous(rows, prev_rows) -> int:
    """--no-tv / a dead scanner: last file's TradingView fields, by id."""
    by = {r.get("id"): r for r in prev_rows or []}
    n = 0
    for r in rows:
        p = by.get(r["id"])
        if not p:
            continue
        for k in ("last", "last_asof", "mcap_usd", "trading"):
            if r.get(k) is None and p.get(k) is not None:
                r[k] = p[k]
        for k in ("industry", "name_en"):
            if not r.get(k) and p.get(k):
                r[k] = p[k]
        if r.get("sector") in (None, "Other") and p.get("sector") not in (None, "Other"):
            r["sector"] = p["sector"]
        n += 1
    return n


# --------------------------------------------------------------------------- 5 BARS
def load_bars() -> dict:
    d = ic._read_json(bars_path())
    return d if isinstance(d, dict) and isinstance(d.get("symbols"), dict) else {"version": 1, "symbols": {}}


def save_bars(cache) -> None:
    cache["saved_at"] = hc.now_iso()
    ic.atomic_write_json(bars_path(), cache)


def window_bars(df_rows, list_date) -> tuple[list, str | None, int]:
    """(BARS_KEEP bars from 5 calendar days before list_date, first bar's date, bar count) from
    [(date, o, h, l, c), …] ascending."""
    if not df_rows:
        return [], None, 0
    lo = (dt.date.fromisoformat(list_date) - dt.timedelta(days=5)).isoformat() if list_date else ""
    sel = [b for b in df_rows if b[0] >= lo][:BARS_KEEP]
    return [[b[0], _sig(b[1]), _sig(b[2]), _sig(b[3]), _sig(b[4])] for b in sel], df_rows[0][0], len(df_rows)


def needs_pull(entry, list_date, today, retry_empty=False) -> bool:
    if not entry:
        return True
    if entry.get("src") == "empty":
        if retry_empty:
            return True
        try:
            age = (dt.date.fromisoformat(today) - dt.date.fromisoformat(str(entry.get("at"))[:10])).days
        except ValueError:
            return True
        return age >= RETRY_EMPTY_DAYS
    frm = entry.get("from")
    return bool(frm and list_date and hc._days_apart(frm, list_date) > SAME_SYMBOL_DAYS)


def _default_pull(symbols, n_bars):
    import tv_ws_history
    df = tv_ws_history.pull_daily(symbols, n_bars=n_bars, concurrency=WS_CONCURRENCY)
    out: dict[str, list] = {}
    if df is None or df.empty:
        return out
    for sym, g in df.groupby("symbol"):
        out[sym] = [(d.date().isoformat(), o, h, lo, c) for d, o, h, lo, c in
                    zip(g["date"], g["open"], g["high"], g["low"], g["close"])]
    return out


def pull_bars(rows, cache, max_pull=MAX_PULL_DEFAULT, pull=None, retry_empty=False, log=print, today=None) -> dict:
    """Pull the bars cache for trading symbols that lack it, newest listings first, BAR_BATCH at a time,
    saving the cache after every batch (an interruption loses one batch)."""
    pull = pull or _default_pull
    today = today or hc.today()
    syms = cache.setdefault("symbols", {})
    want: dict[str, str] = {}
    for r in rows:
        s, day = r.get("tv_symbol"), r.get("list_date")
        if not s or r.get("trading") is False or not day:
            continue
        if needs_pull(syms.get(s), day, today, retry_empty):
            want[s] = min(want.get(s, day), day) if s in want else day
    order = sorted(want, key=lambda s: want[s], reverse=True)
    if max_pull is not None:
        order = order[:max_pull]
    info = {"wanted": len(want), "pulled": 0, "empty": 0, "batches": 0}
    for i in range(0, len(order), BAR_BATCH):
        batch = order[i:i + BAR_BATCH]
        oldest = min(want[s] for s in batch)
        n_bars = max(60, min(2600, (hc.weekdays_apart(oldest, today) or 0) + 40))
        try:
            got = pull(batch, n_bars)
        except Exception as e:                        # noqa: BLE001 — a dead socket batch is retried next run
            log(f"  WARN bars batch {i // BAR_BATCH + 1} failed: {type(e).__name__}: {e}")
            got = {}
        at = hc.now_iso()
        for s in batch:
            bars = got.get(s)
            if bars:
                win, first, n = window_bars(bars, want[s])
                syms[s] = {"from": want[s], "bars": win, "first": first, "n": n, "at": at, "src": "ws"}
                info["pulled"] += 1
            else:
                prev = syms.get(s) or {}
                syms[s] = {"from": want[s], "bars": [], "at": at, "src": "empty", "tries": int(prev.get("tries", 0)) + 1}
                info["empty"] += 1
        info["batches"] += 1
        save_bars(cache)
        log(f"  bars {min(i + BAR_BATCH, len(order))}/{len(order)} (n_bars {n_bars}) pulled {info['pulled']} "
            f"empty {info['empty']}")
    return info


# --------------------------------------------------------------------------- 6 PRICE
def apply_pricing(rows, cache) -> dict:
    syms = (cache or {}).get("symbols") or {}
    info = {"day1_exchange": 0, "day1_tv": 0, "day1_live": 0, "since": 0, "guard": {}}
    for r in rows:
        src_d1 = r["day1_ret"] if (r.get("day1_src") == "exchange" and r.get("day1_ret") is not None) else None
        e = syms.get(r.get("tv_symbol") or "") or {}
        bars = e.get("bars") if e.get("src") == "ws" else None
        last = r.get("last") if r.get("trading") else None
        res = hc.day1_and_since(r.get("issue_price"), r.get("list_date"), bars, last, src_day1=src_d1)
        r["day1_ret"], r["day1_src"], r["since_ret"] = res["day1_ret"], res["day1_src"], res["since_ret"]
        if r["day1_ret"] is None and r.get("_live_day1") is not None and -0.95 <= r["_live_day1"] <= 20:
            r["day1_ret"], r["day1_src"] = round(r["_live_day1"], 4), "tv"
            info["day1_live"] += 1
        if r["day1_src"] == "exchange":
            info["day1_exchange"] += 1
        elif r["day1_src"] == "tv":
            info["day1_tv"] += 1
        if r["since_ret"] is not None:
            info["since"] += 1
        if res["why"] and r.get("tv_symbol") and r.get("trading"):
            k = res["why"].split(" ")[0] + " " + " ".join(res["why"].split(" ")[1:3])
            info["guard"][k] = info["guard"].get(k, 0) + 1
    return info


# --------------------------------------------------------------------------- 6b SIZE GUARD
SIZE_SANITY_X = 10   # = seo_extra.SIZE_SANITY_X: a listing cannot raise more than the company is worth at its offer


def guard_sizes(rows) -> list[dict]:
    """A deal size over SIZE_SANITY_X × the company's value at its offer price (today's mcap_usd ÷
    (1 + since_ret)) is a unit error at the source (India 2024: "Rs. 7450 million Equity Shares" read as a
    share count gave Bansal Wire $22.8 bn): both sizes are blanked and the row is returned for
    stats.size_rejected. A row without a market cap or a return since offer is not checked."""
    out = []
    for r in rows:
        usd, mcap, since = r.get("deal_size_usd"), r.get("mcap_usd"), r.get("since_ret")
        if not (usd and mcap and mcap > 0 and since is not None and since > -0.999):
            continue
        at_offer = mcap / (1 + since)
        if usd > SIZE_SANITY_X * at_offer:
            out.append({"id": r["id"], "deal_size_usd": round(usd), "value_at_offer_usd": round(at_offer),
                        "x": round(usd / at_offer, 1)})
            r["deal_size_lc"] = r["deal_size_usd"] = None
    return out


# --------------------------------------------------------------------------- 6c KIND
def apply_sec_spacs(rows, path=None) -> int:
    """Mark merged SPACs that Nasdaq renamed (HCAQ = "Hyperfine, Inc.") from data/ipo_history/us_sec_names.json —
    pipeline/ipo_us_sec_names.py reads EDGAR's former names / SIC 6770 for every $10.00 US row (audit D3). Returns
    how many rows it flipped."""
    path = path or (hc.HIST_DIR / "us_sec_names.json")
    d = ic._read_json(path)
    flags = {k for k, v in ((d or {}).get("rows") or {}).items() if isinstance(v, dict) and v.get("spac")}
    n = 0
    for r in rows:
        if r.get("id") in flags and not r.get("is_spac"):
            r["is_spac"] = True
            n += 1
    return n


def apply_kinds(rows, ctx=None) -> tuple[dict, list]:
    """Each row's kind (ipo_kind.kind_of). Returns ({kind: n}, [dup_lines cross-listings CURATED does not
    decide]). Never fails the build: without its local inputs the twin rule is skipped and said so."""
    if ctx is None:
        try:
            ctx = ipo_kind.KindContext.load(rows)
        except Exception as e:                        # noqa: BLE001
            print(f"  WARN kind context unavailable ({type(e).__name__}: {e}) — A+H twin rule skipped", flush=True)
            ctx = False
    counts: dict[str, int] = {}
    for r in rows:
        k = ipo_kind.kind_of(r, ctx or None)[0]
        r["kind"] = k
        counts[k] = counts.get(k, 0) + 1
    return dict(sorted(counts.items())), (ipo_kind.candidates(rows, ctx) if ctx else [])


# --------------------------------------------------------------------------- 7 WRITE
def finalize_row(r) -> dict:
    out = {c: r.get(c) for c in hc.COLS}
    for k in ("issue_price", "last"):
        out[k] = _sig(out[k]) if out[k] else None
    for k in ("deal_size_lc", "deal_size_usd", "mcap_usd"):
        out[k] = round(float(out[k])) if out[k] else None
    for k in ("day1_ret", "since_ret"):
        out[k] = _r(out[k], 4)
    if out["name_en"] == out["name"]:
        out["name_en"] = None
    if out["sector"] not in ic.SECTORS:
        out["sector"] = "Other"
    out["lead_managers"] = [str(x) for x in (out["lead_managers"] or [])]
    return out


METHOD = ("Every IPO listed since 2021-01-01 in the United States, India, Hong Kong, Japan, Taiwan, Korea and China, "
          "one row per listing. Deal terms come from the exchanges and regulators month by month or year by year "
          "(Nasdaq IPO calendar, JPX new listings, HKEX New Listing Reports and the other markets' official lists); "
          "the IPO monitor's live feed fills the newest days. Prices after listing are TradingView's: the latest "
          "close, today's market cap and the daily bar of the listing day. Day-1 move = the listing day's close "
          "against the issue price (or the exchange's own figure); return since offer = (1 + day-1 move) × latest "
          "price ÷ listing-day close − 1, which survives a later split because TradingView's bars are "
          "split-adjusted; when TradingView's first bar does not open within 0.5×–3× of the issue price within "
          "three trading days of the listing date (a split or reverse split since, or a recycled symbol) both are "
          "left blank. Deal sizes in US dollars at the listing month's exchange rate; a size more than ten times "
          "the company's value at its offer price (today's market cap ÷ (1 + return since offer)) is a unit "
          "error at the source and is left blank. SPACs are kept and flagged; kind says what each listing is (ipo, "
          "direct, spac, fpo, second_listing — a company already listed elsewhere — or reit_invit). "
          "Returns are fractions (0.12 = +12%). No ratings, fair values or targets.")


def prepare(rows_ck, live, since=hc.SINCE, today=None) -> tuple[list[dict], int]:
    """Steps 1-2: checkpoint rows + live listed rows, deduped, inside the window, pricing keys cleared,
    and on a recycled TradingView symbol only the newest listing keeps the symbol."""
    today = today or hc.today()
    rows, added = join_live(rows_ck, live_listed(live, since, today))
    rows = [dict(r) for r in rows if hc.in_window(r.get("list_date"), since, today)]
    newest: dict[str, str] = {}
    for r in rows:
        s = r.get("tv_symbol")
        if s and r["list_date"] > newest.get(s, ""):
            newest[s] = r["list_date"]
    for r in rows:
        r["last"] = r["last_asof"] = r["since_ret"] = r["mcap_usd"] = None
        r["trading"] = False if "@" in r["id"] else None
        s = r.get("tv_symbol")
        if s and hc._days_apart(r["list_date"], newest[s]) > hc.SAME_LISTING_DAYS:
            r["tv_symbol"], r["trading"] = None, False
    return rows, added


def build(rows_ck, sources_ck, live, prev, fx, scan_res=None, answered=False, cache=None, since=hc.SINCE,
          now=None, no_tv=False, prepared=None, kind_ctx=None):
    now = now or dt.datetime.now(SGT)
    today = now.date().isoformat()
    rows, added = prepared if prepared is not None else prepare(rows_ck, live, since, today)
    apply_fx(rows, fx)
    tv_info = {}
    if not no_tv and scan_res is not None:
        tv_info = apply_scan(rows, scan_res, answered, now)
    if no_tv or not answered:
        tv_info["carried"] = carry_previous(rows, prev)
    price_info = apply_pricing(rows, cache or {"symbols": {}})
    rejected = guard_sizes(rows)
    n_sec_spac = apply_sec_spacs(rows)
    kinds, kind_cands = apply_kinds(rows, kind_ctx)
    if n_sec_spac:
        print(f"  {n_sec_spac} merged SPACs flagged from EDGAR former names (us_sec_names.json)")
    rows.sort(key=lambda r: (r["list_date"], r["cc"], r["id"]), reverse=True)
    final = [finalize_row(r) for r in rows]
    bad = [(r["id"], p) for r in final for p in [hc.validate_row(r)] if p]
    final = [r for r in final if not hc.validate_row(r)]
    by_cc: dict[str, int] = {}
    for r in final:
        by_cc[r["cc"]] = by_cc.get(r["cc"], 0) + 1
    sources = []
    for s in sources_ck:
        sources.append({"id": s.get("id"), "label": s.get("label"), "url": s.get("url"), "market": s.get("market"),
                        "rows": by_cc.get(s.get("_cc"), 0), "ok": bool(s.get("ok", True)), "asof": s.get("asof")})
    sources.append({"id": "ipo_live", "label": "IPO monitor live feed (listed rows joined by id)", "url": None,
                    "market": "All", "rows": added, "ok": bool(live), "asof": (live or {}).get("as_of")})
    sources.append({"id": "tradingview", "label": "TradingView (latest close, market cap, listing-day bars)",
                    "url": "https://www.tradingview.com/", "market": "All",
                    "rows": sum(1 for r in final if r["last"] is not None), "ok": bool(answered) or no_tv,
                    "asof": today})
    env = {"as_of": today, "built_at": now.isoformat(timespec="seconds"), "since": since, "method": METHOD,
           "sources": sources}
    env.update(hc.columnar(final))
    env["stats"] = {"by_year": hc.stats_by_year(final), "size_rejected": rejected, "kinds": kinds,
                    "kind_candidates": kind_cands}
    info = {"rows": len(final), "invalid": bad[:5], "n_invalid": len(bad), "live_added": added, "tv": tv_info,
            "price": price_info, "fx": dict(fx.used), "size_rejected": rejected, "kinds": kinds,
            "kind_candidates": kind_cands}
    return env, final, info


def check_file(path=None, log=print) -> int:
    path = Path(path or hc.OUT_PATH)
    d = ic._read_json(path)
    if not isinstance(d, dict):
        log(f"FAIL {path}: missing or not JSON")
        return 1
    probs = [k for k in ("as_of", "built_at", "since", "method", "sources", "cols", "rows", "stats") if k not in d]
    if d.get("cols") != hc.COLS:
        probs.append("cols differ from the contract")
    rows = hc.rows_from_columnar(d)
    bad = [(r.get("id"), hc.validate_row(r)) for r in rows]
    bad = [b for b in bad if b[1]]
    ids = [r.get("id") for r in rows]
    if len(ids) != len(set(ids)):
        probs.append(f"{len(ids) - len(set(ids))} duplicate ids")
    if ic.forbidden_keys(d):
        probs.append(f"forbidden keys {ic.forbidden_keys(d)[:3]}")
    size = path.stat().st_size
    log(f"{path.name}: {len(rows)} rows, {size:,} bytes, as_of {d.get('as_of')}")
    hc.print_year_table(rows)
    for r in bad[:5]:
        log(f"  invalid {r[0]}: {r[1]}")
    if size > SIZE_TARGET:
        log(f"  WARN {size:,} bytes is over the {SIZE_TARGET:,} target")
    for p in probs:
        log(f"  FAIL {p}")
    return 1 if (probs or bad) else 0


def coverage(final, log=print):
    by: dict[str, dict] = {}
    for r in final:
        s = by.setdefault(r["cc"], {"n": 0, "day1": 0, "since": 0, "last": 0, "usd": 0})
        s["n"] += 1
        s["day1"] += r["day1_ret"] is not None
        s["since"] += r["since_ret"] is not None
        s["last"] += r["last"] is not None
        s["usd"] += r["deal_size_usd"] is not None
    log("cc       n   day1%  since%  last%  usd%")
    for cc in sorted(by, key=lambda c: hc.MARKETS.index(c) if c in hc.MARKETS else 99):
        s = by[cc]
        pc = lambda k: 100.0 * s[k] / s["n"] if s["n"] else 0.0  # noqa: E731
        log(f"{cc:<4} {s['n']:>5}  {pc('day1'):>5.0f}  {pc('since'):>6.0f}  {pc('last'):>5.0f}  {pc('usd'):>4.0f}")


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-tv", action="store_true")
    ap.add_argument("--bars-only", action="store_true", help="pull every missing bar window, write nothing else")
    ap.add_argument("--max-pull", type=int, default=MAX_PULL_DEFAULT)
    ap.add_argument("--retry-empty", action="store_true")
    ap.add_argument("--since", default=hc.SINCE)
    a = ap.parse_args(argv)
    if a.check:
        return check_file()
    t0 = time.monotonic()
    rows_ck, sources_ck = load_checkpoints()
    live = ic._read_json(hc.LIVE_PATH) or {}
    prev = hc.rows_from_columnar(ic._read_json(hc.OUT_PATH) or {}) if hc.OUT_PATH.exists() else []
    fx = hc.FxHistory()
    print(f"build_ipo_history: {len(rows_ck)} checkpoint rows from {len(sources_ck)} markets "
          f"({', '.join(s['_cc'] for s in sources_ck)}); live feed as_of {live.get('as_of')}", flush=True)
    scan_res, answered, notes = None, False, []
    cache = load_bars()
    if not a.no_tv:
        pre = prepare(rows_ck, live, a.since)[0]
        syms = [r["tv_symbol"] for r in pre if r.get("tv_symbol")]
        scan_res, answered = tv_scan(syms, notes=notes)
        print(f"  TradingView scanner: {len(scan_res)}/{len(set(syms))} symbols resolved"
              f"{'' if answered else ' — NO ANSWER, prices carried'}{'; ' + notes[0] if notes else ''}", flush=True)
        if answered:
            moved = retry_us_venues(pre, scan_res, notes=notes)
            for rr in (rows_ck, pre):
                for r in rr:
                    if r.get("tv_symbol") in moved:
                        r["tv_symbol"] = moved[r["tv_symbol"]]
            print(f"  US venue retry: {len(moved)} symbols found under another exchange", flush=True)
            tmp = [dict(r) for r in pre]
            for r in tmp:
                r["trading"] = bool(r.get("tv_symbol") and r["tv_symbol"].upper() in scan_res)
            info = pull_bars(tmp, cache, max_pull=None if a.bars_only else a.max_pull, retry_empty=a.retry_empty,
                             log=lambda m: print(m, flush=True))
            print(f"  bars: {info}", flush=True)
    if a.bars_only:
        print(f"bars-only done in {time.monotonic() - t0:.0f}s; cache {len(cache['symbols'])} symbols", flush=True)
        return 0
    env, final, info = build(rows_ck, sources_ck, live, prev, fx, scan_res, answered, cache, since=a.since,
                             no_tv=a.no_tv)
    print(f"  {json.dumps({k: v for k, v in info.items() if k not in ('invalid', 'size_rejected')}, default=str)[:900]}")
    for i in info["invalid"]:
        print(f"  invalid {i}")
    for x in info["size_rejected"]:
        print(f"  WARN deal size blanked {x['id']}: ${x['deal_size_usd']:,} is {x['x']}× the company's "
              f"${x['value_at_offer_usd']:,} at its offer price (over {SIZE_SANITY_X}×)")
    if info.get("kind_candidates"):
        print(f"  INFO {len(info['kind_candidates'])} cross-listing(s) for ipo_kind.CURATED: "
              f"{', '.join(info['kind_candidates'][:8])}")
    hc.print_year_table(final)
    coverage(final)
    if a.dry_run:
        print(f"dry run: {len(final)} rows, nothing written")
        return 0
    if len(final) < MIN_ROWS or (prev and len(final) < 0.5 * len(prev)):
        print(f"REFUSED: {len(final)} rows (previous file {len(prev)}) — {hc.OUT_PATH} left as it was")
        return 1
    ic.atomic_write_json(hc.OUT_PATH, env)
    size = hc.OUT_PATH.stat().st_size
    print(f"wrote {hc.OUT_PATH} rows={len(final)} bytes={size:,}{'  WARN over 3 MB' if size > SIZE_TARGET else ''} "
          f"in {time.monotonic() - t0:.0f}s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
