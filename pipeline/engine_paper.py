"""Paper-trade tracker — 'if I had bought this on my pick date, how did it do?'.

A sibling of engine_ibd. It scores YOUR own simulated LONG entries forward instead
of IBD's emailed calls, using the *same* horizon math so the numbers line up column
for column with the IBD Bases tab:

  entry  -> the close of the first real session ON OR AFTER entry_date (no lookahead)
  W1-W4  -> 5 / 10 / 15 / 20 trading sessions after entry (blank until elapsed)
  alpha  -> the same return minus SPY over the identical window
  alpha_sec -> stricter still: minus the stock's own GICS-sector SPDR ETF
  MFE/MAE, 52w position, distance to 50/200-DMA, ATR% — all as on IBD Bases

Every entry is a long (bullish) paper trade, so this reuses engine_ibd.score_entry
with section='bases'. The ONE thing it overrides is the verdict: a paper trade has
no IBD buy point, so there is no 'triggered'/'no_trigger'/sell-rule notion — the
entry IS the buy. Verdict is simply working / losing (a.k.a. failed for chip reuse)
/ too_early / no_data, judged on the return to date.

Input : data/paper_trades.json   (append-only log; see paper_add.py)
Output: web/data/paper.json       (same row schema as ibd.json, plus a scoreboard)

History reuses what the pipeline already has — the main 1,700-symbol panel
(data/ohlcv.parquet) and the IBKR-sourced IBD store (data/ibd_ohlcv.parquet) — and,
only if the Gateway is up, tops up any pick that is in neither store. No new data
source, no per-request billing.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import config
import engine_ibd as ibd
import ibd_history

OUT = config.WEB_DATA_DIR / "paper.json"
TRADES_JSON = config.DATA_DIR / "paper_trades.json"


def load_trades() -> dict:
    return json.loads(TRADES_JSON.read_text())


def wanted_symbols(src: dict) -> set:
    return {e["symbol"] for e in src["entries"]}


def build_history(syms: set) -> dict:
    """{symbol: positional-date DataFrame} for the paper picks.

    Same two-source strategy as engine_ibd.build_history, but keyed off the paper
    universe: the main panel first (deep, covers the S&P + Nifty + watchlist names),
    then the IBKR IBD store where it is present and deep enough (its ADJUSTED_LAST
    basis has no session holes). A pick in neither store is topped up from IBKR when
    the Gateway is reachable; otherwise it simply scores as no_data.
    """
    frames = {}
    for sym, df in common.load_panel().items():
        if sym in syms:
            frames[sym] = df.reset_index().sort_values("date").reset_index(drop=True)

    extra = ibd_history.load_store()
    if len(extra):
        for sym, g in extra[extra["symbol"].isin(syms)].groupby("symbol"):
            g = g.sort_values("date").reset_index(drop=True)
            # ...but a deeper store that has STOPPED UPDATING must never win.
            # The IBKR store only refreshes when the options/IBD job runs, so it
            # can sit days behind the nightly panel; preferring it then scores
            # every affected name off a stale last close (INTC read 90.20 vs the
            # panel's 98.95 on 2026-08-05, four sessions behind). Depth decides
            # only among sources that are equally current.
            cur = frames.get(sym)
            if cur is None:
                frames[sym] = g
            elif len(g) >= ibd.MIN_BARS and g["date"].iloc[-1] >= cur["date"].iloc[-1]:
                frames[sym] = g

    missing = sorted(syms - set(frames))
    if missing:
        print(f"topping up {len(missing)} pick(s) not in any store: {', '.join(missing)}")
        try:
            store, notes = ibd_history.fetch(symbols=missing)
            for n in notes:
                print("  NOTE:", n)
            if len(store):
                for sym, g in store[store["symbol"].isin(missing)].groupby("symbol"):
                    frames[sym] = g.sort_values("date").reset_index(drop=True)
        except Exception as e:  # noqa: BLE001 — Gateway down just means no_data rows
            print(f"  top-up skipped ({type(e).__name__}: {e}) — those picks score no_data")
    return frames


def paper_sectors(syms: set) -> tuple[dict, dict]:
    """({symbol: GICS sector}, {symbol: industry}) from the authoritative universe.

    Falls back to engine_ibd.IBD_GICS for any non-universe name (ADRs etc.) so the
    sector-relative alpha column still resolves an ETF where possible.
    """
    sectors, industries = {}, {}
    try:
        u = common.load_universe()
        for sym in syms:
            if sym in u.index:
                sec = u.loc[sym, "sector"]
                ind = u.loc[sym, "industry"]
                if isinstance(sec, str):
                    sectors[sym] = sec
                if isinstance(ind, str):
                    industries[sym] = ind
    except Exception as e:  # noqa: BLE001
        print(f"universe sectors unavailable: {e}")
    for sym in syms:
        sectors.setdefault(sym, ibd.IBD_GICS.get(sym))
    return sectors, industries


def paper_verdict(row: dict) -> str:
    """A paper long has no buy point, so re-grade on the return to date alone.

    working  — in the money to date
    failed   — under water to date (reuses the red 'failed' chip; means 'losing')
    too_early — bought at the latest close, nothing has elapsed yet
    no_data  — no price history for the symbol
    """
    if row.get("verdict") == "no_data":
        return "no_data"
    if (row.get("sessions_since") or 0) == 0:
        return "too_early"
    r = row.get("ret_now")
    if r is None:
        return "too_early"
    return "working" if r > 0 else "failed"


# Fields engine_ibd fills that only make sense for an IBD buy-point call. Stripped
# so a paper row never carries a stray trigger/sell-rule value the tab might read.
DROP_FIELDS = ("buy_point", "buy_zone_hi", "alt_entry", "vs_bp_pct", "triggered",
               "in_buy_zone_now", "trigger_date", "days_to_trigger",
               "max_gain_from_bp", "sell_rule_hit", "reclaimed_entry",
               "comp", "rs", "eps_rating", "atr21_pct_ibd", "ad_rating",
               "pattern", "stage", "recovered_50dma", "email_date", "signal_date",
               "signal_close", "entry_slip_pct", "provisional_entry", "subject")


def score(src: dict, info: dict | None = None) -> list:
    syms = wanted_symbols(src)
    hist = build_history(syms)
    spy = ibd.bench_series()
    cal = ibd.reference_calendar(hist)
    if info is not None and len(cal):
        info["session"] = str(cal[-1].date())   # newest session the book was read against
    sectors, industries = paper_sectors(syms)
    sec_close = ibd.sector_benches()

    rows = []
    for e in src["entries"]:
        entry = {**e, "section": "bases", "email_date": e["entry_date"]}
        email = {"action_date": e["entry_date"], "subject": e.get("note")}
        row = ibd.score_entry(entry, email, hist.get(e["symbol"]), spy, cal,
                              sectors, sec_close)
        # re-frame for paper semantics
        row["entry_date_in"] = e["entry_date"]          # the date you asked for
        row["note"] = e.get("note")
        row["target"] = e.get("target")
        row["verdict"] = paper_verdict(row)
        row["sector"] = sectors.get(row["symbol"])
        row["industry"] = industries.get(row["symbol"])
        for k in DROP_FIELDS:
            row.pop(k, None)
        rows.append(row)

    rows.sort(key=lambda r: (r.get("entry_date_in") or "", r["symbol"]), reverse=True)
    return rows


def scoreboard(rows: list) -> dict:
    """Cohort track record: hit rate + median return at each horizon, long-only.

    Simpler than engine_ibd's (no direction flip, no buy-point block) — every paper
    entry is a long, so the stock's own return IS the call's return.
    """
    graded = [r for r in rows if r.get("verdict") != "no_data"]
    blk = {"n_trades": len(rows), "n_graded": len(graded)}
    for key in list(ibd.HORIZONS) + ["now"]:
        field = "ret_now" if key == "now" else f"ret_{key}"
        vals = [r[field] for r in rows if r.get(field) is not None]
        alphas_field = "alpha_now" if key == "now" else f"alpha_{key}"
        alphas = [r[alphas_field] for r in rows if r.get(alphas_field) is not None]
        if not vals:
            blk[key] = {"n": 0}
            continue
        blk[key] = {
            "n": len(vals),
            "hit_rate": common.rnd(100.0 * sum(v > 0 for v in vals) / len(vals), 1),
            "median": common.rnd(float(np.median(vals)), 2),
            "mean": common.rnd(float(np.mean(vals)), 2),
            "best": common.rnd(max(vals), 2), "worst": common.rnd(min(vals), 2),
            "median_alpha": common.rnd(float(np.median(alphas)), 2) if alphas else None,
            "alpha_hit_rate": (common.rnd(100.0 * sum(a > 0 for a in alphas) / len(alphas), 1)
                               if alphas else None),
        }
    blk["verdicts"] = {v: sum(1 for r in rows if r.get("verdict") == v)
                       for v in ("working", "failed", "too_early", "no_data")}
    return blk


METHOD = (
    "Your own simulated long entries, scored forward off real prices — no money moves. "
    "Each trade is anchored on the CLOSE of the first session on or after your pick date "
    "(entry_date), the first price you could actually have paid, so nothing is measured "
    "from a price that had already moved. W1-W4 are the returns 5 / 10 / 15 / 20 trading "
    "sessions after entry; a horizon that has not elapsed is left blank, never zero. Alpha "
    "subtracts SPY over the identical window (the honest test — a rising tape lifts every "
    "long), and Alpha Sec goes one step stricter, subtracting the stock's own GICS-sector "
    "SPDR ETF. MFE / MAE are the best and worst the position ever got from entry; verdict "
    "is simply whether the trade is in the money to date. Same engine and columns as the "
    "IBD Bases tab, anchored on your pick date instead of an IBD email. Add a pick by "
    "appending to data/paper_trades.json (or pipeline/paper_add.py) — entries are never "
    "deleted, so the track record stays honest."
)


def main():
    src = load_trades()
    info = {}
    rows = score(src, info)
    # as_of is the newest session the book was scored against, NOT the newest row
    # last_date: a trade's last_date freezes at its 20-session window end, so once
    # every window had closed (2026-09-28) the file read one more session behind
    # each day while being rebuilt nightly off a current panel. Rows keep their own
    # last_date; this only says how current the prices under them were.
    as_of = max([info.get("session") or ""] + [r.get("last_date") or "" for r in rows])
    missing = sorted({r["symbol"] for r in rows if r.get("verdict") == "no_data"})
    if missing:
        print(f"WARN: no price history for {len(missing)} symbol(s): {', '.join(missing)}")

    common.write_json(OUT, rows, METHOD,
                      as_of or str(pd.Timestamp.today().date()),
                      extra={"scoreboard": scoreboard(rows),
                             "n_trades": len(rows),
                             "missing_history": missing,
                             "curated_at": src.get("curated_at")})


if __name__ == "__main__":
    main()
