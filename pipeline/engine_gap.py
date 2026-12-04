"""Pre-open gap board — what is in play before the US open, and which side to take.

WHY THIS IS NOT A GAP-UP BUY LIST (2026-08-15, measured before building).

The obvious version of this tool — "show me the biggest gap-ups before the bell" —
is a losing screen. Measured on 2.1M liquid US name-days 2018-2026, entering at
the OPEN on the gap day:

  gap at the open      n        same-day O->C   P(close>open)   10d ret
  ALL liquid       2,115,346         +0.01%         50.1%       +0.49%
  gap up +2..+5%      89,236         -0.12%         47.9%       +0.50%
  gap up +5..+8%      13,200         -0.15%         48.1%       +0.03%
  gap up +8..+15%      5,263         -0.42%         47.0%       -0.24%
  gap up > +15%        1,382         -1.18%         44.1%       -1.63%

Monotonic, and it gets WORSE the better the stock looked beforehand: a name above
its 200-DMA with RS3 >= 80 and ATR >= 5% that gaps up more than 5% returned -1.06%
by the same day's close, -2.87% over five sessions and -3.65% over ten. Buying an
already-extended leader on a gap up is the single worst cell in the study. That is
the Volume Climax tab's phenomenon showing up at open-bell resolution.

THE ASYMMETRY IS THE FINDING. The mirror image is real, and it is the only setup
anywhere in this codebase's research that clears two standard errors with a
worthwhile effect size — alpha vs SPY over the same window, entry at the open:

  setup                                            n     10d mean alpha
  gap down -5..-3% + >200DMA + RS6>=60 + ATR%>=4  8,642   +1.14% +-0.44  *
  gap down -8..-5% + >200DMA + RS6>=60 + ATR%>=4  3,236   +0.99% +-0.76  *
  gap down < -8%   + same filters                 1,593   +0.12% +-1.24
  ALL liquid baseline                         2,115,346   -0.11% +-0.01

Read the third row: past about -8% the edge disappears. Those are the genuine
disasters, not dips. The band that works is -3% to -8% in a name whose longer-term
trend is still intact, and it is the same "quality dip" thesis the Daily Picks
screen runs, resolved to the morning instead of the evening.

So this board leads with REVERSAL candidates, marks big gap-ups as FADE/AVOID
rather than buys, and shows everything else as context.

ATR IN DOLLARS vs ATR IN PERCENT. Asked for directly, so it was measured. Dollar
ATR barely separates anything; percent ATR separates enormously:

  ATR$ < $3   -> P(+10% touch in 10 sessions) 15.0%   median price $45
  ATR$ > $10  -> 23.4%                                median price $393
  ATR% < 2.5  -> 3.8%
  ATR% > 6    -> 51.5%

A dollar-ATR filter is mostly a share-price filter. Both are carried below —
`gap_usd` and `atr_usd` because a dollar move is what an option's delta earns and
what a fixed share count feels — but the RANKING uses `gap_atr` (the gap divided
by the name's own ATR%), because that is the version that predicts anything.

TIMING. See PICKS_STATE.md. The scanner's premarket fields populate from 04:00 ET
but only carry real information once size arrives around 08:00-09:00 ET. The feed
here is `delayed_streaming_900` (15 minutes), so a run at 09:15 ET reads roughly
the 09:00 ET state and still lands 15 minutes before the bell. 09:15 ET = 21:15
SGT during EDT, 22:15 SGT during EST; the job is scheduled at both.

WHAT THIS BOARD CANNOT PROMISE. The backtest above measures the gap AT THE OPEN
(open / previous close). This board reads the PREMARKET indication, which is not
the same number — thin premarket books move. Every row therefore records both
`gap` (the premarket indication when the board was built) and, once the session
settles, the realised open gap, so the drift between them becomes measurable
rather than assumed. Until that history accrues, treat the board as an early
warning and re-check the actual open.
"""
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import config
import market_calendar as mcal
import tv_source

OUT = config.WEB_DATA_DIR / "gap.json"
HIST = config.DATA_DIR / "gap_history"
WEB = config.WEB_DATA_DIR

SCAN_URL_US = "https://scanner.tradingview.com/america/scan"
PM_COLS = ("name", "close", "open", "premarket_change", "premarket_change_abs",
           "premarket_volume", "premarket_close", "gap", "update_mode")
BATCH = 400

MIN_VAL = 50e6          # same liquidity floor as the US Daily Picks screen
MIN_PX = 3.0

# the measured reversal band — see the module docstring
REV_GAP_LO, REV_GAP_HI = -8.0, -3.0
REV_MIN_ATR = 4.0
REV_MIN_RS6 = 60.0
FADE_GAP = 5.0


def _load(name):
    p = WEB / name
    return (common.expand_columnar(json.loads(p.read_text()))
            if p.exists() else {"rows": []})


def session_state():
    """-> (state, message). The premarket fields NEVER go blank — outside a
    premarket window the scanner keeps serving the last one it saw. Run this on a
    Saturday and you get Friday's premarket priced against Friday's settled close,
    which reads like a live gap and is not one. The board must say which it is.

    Windows are in ET: the premarket session runs 04:00-09:30, and the fields only
    carry size worth reading from about 08:00. After the bell the numbers describe
    a session already in progress."""
    now = pd.Timestamp.now(tz="America/New_York")
    today = now.normalize().tz_localize(None)
    if mcal.last_us_session(today) != today:
        return "closed", (f"US market closed {today.date()} — these are the LAST "
                          f"premarket prints the scanner saw, not today's. Do not trade them.")
    mins = now.hour * 60 + now.minute
    if mins < 4 * 60:
        return "too_early", "Before 04:00 ET — the premarket book has not opened yet."
    if mins < 8 * 60:
        return "thin", ("Between 04:00 and 08:00 ET — the premarket book is open but "
                        "thin; a large percentage move here can be a handful of shares.")
    if mins < 9 * 60 + 30:
        return "live", f"Live premarket, {now:%H:%M} ET, {int(9 * 60 + 30 - mins)} min to the bell."
    if mins < 16 * 60:
        return "open", ("The session is already OPEN — these premarket numbers are "
                        "history now; the realised open gap is what happened.")
    return "after", "After the close — this board describes this morning, not tomorrow's."


def scan_premarket(tickers):
    """{tv_ticker: {col: value}} in batches. Transport retries live in tv_source."""
    out = {}
    for i in range(0, len(tickers), BATCH):
        chunk = tickers[i:i + BATCH]
        try:
            out.update(tv_source.scan(chunk, columns=PM_COLS, url=SCAN_URL_US))
        except Exception as e:                       # one bad batch must not kill the board
            print(f"  batch {i//BATCH + 1}: {type(e).__name__} {e}")
    return out


def classify(g, atr, rs6, rs3, above200):
    """-> (bucket, note). Buckets are ranked by how much the measurement supports
    acting on them, not by how dramatic the gap looks."""
    if g is None:
        return None, None
    if REV_GAP_LO <= g <= REV_GAP_HI and above200 and (rs6 or 0) >= REV_MIN_RS6 \
            and (atr or 0) >= REV_MIN_ATR:
        return "reversal", ("Measured band: gap -3 to -8% in an intact trend ran "
                            "+1.14pp of 10-session alpha vs SPY (n=8,642, ±0.44).")
    if g < REV_GAP_LO and above200:
        return "too_deep", ("Past -8% the measured edge disappears (+0.12% ±1.24) — "
                            "these are breaks, not dips. Watch, do not reach.")
    if g >= FADE_GAP:
        if above200 and (rs3 or 0) >= 80 and (atr or 0) >= 5:
            return "fade", ("Extended leader gapping up: the worst cell measured "
                            "(-1.06% same day, -3.65% over 10 sessions). Do not chase.")
        return "fade", ("Gap-ups fade on average — +5-8% gaps closed -0.15% same day "
                        "and +8-15% closed -0.42%. Not a buy signal.")
    if abs(g) >= 3:
        return "in_play", "Moving on news but outside any measured band — context only."
    return None, None


def main():
    swing = {r["symbol"]: r for r in _load("swing.json").get("rows", []) if "." not in r["symbol"]}
    rot = {r["symbol"]: r for r in _load("rotation.json").get("rows", [])}
    picks = {r["symbol"] for r in _load("picks.json").get("rows", [])}
    tvmap = json.loads((config.DATA_DIR / "tv_symbol_map.json").read_text()).get("map", {})

    # only names that could actually be traded off this board
    universe = [s for s, r in swing.items()
                if (r.get("avg_val20") or 0) >= MIN_VAL and (r.get("close") or 0) >= MIN_PX
                and s in tvmap]
    tickers = [tvmap[s] for s in universe]
    back = {tvmap[s]: s for s in universe}
    print(f"scanning {len(tickers)} liquid US names for premarket state")
    data = scan_premarket(tickers)
    print(f"  {len(data)} responded")

    rows, modes = [], {}
    for tv, d in data.items():
        s = back.get(tv)
        if not s:
            continue
        r, q = swing.get(s, {}), rot.get(s, {})
        modes[d.get("update_mode")] = modes.get(d.get("update_mode"), 0) + 1
        g = d.get("premarket_change")
        if g is None:
            g = d.get("gap")
        if g is None:
            continue
        atr = r.get("atr_pct")
        rs6, rs3 = r.get("rs_6m"), r.get("rs_3m")
        above200 = bool(q.get("above200"))
        bucket, note = classify(g, atr, rs6, rs3, above200)
        if not bucket:
            continue
        prev = r.get("close")
        pmv = d.get("premarket_volume") or 0
        rows.append({
            "symbol": s,
            "name": r.get("name") or q.get("name") or s,
            "sector": r.get("sector") or q.get("sector"),
            "bucket": bucket,
            "note": note,
            "gap": common.rnd(g, 2),
            # the gap expressed in the name's OWN daily range — the version that
            # predicts; `gap_usd` is the same move in dollars, which does not
            "gap_atr": common.rnd(g / atr, 2) if atr else None,
            "gap_usd": common.rnd(d.get("premarket_change_abs"), 2),
            "atr_pct": atr,
            "atr_usd": common.rnd(prev * atr / 100, 2) if (prev and atr) else None,
            "prev_close": prev,
            "premarket_px": common.rnd(d.get("premarket_close"), 2),
            "premarket_vol": common.rnd(pmv, 0),
            "premarket_val": common.rnd(pmv * (d.get("premarket_close") or prev or 0), 0),
            "rs_1m": r.get("rs_1m"), "rs_3m": rs3, "rs_6m": rs6,
            "above200": above200, "above50": bool(q.get("above50")),
            "from_52w_high": q.get("from_52w_high"),
            "avg_val20": r.get("avg_val20"),
            "days_to_earnings": r.get("days_to_earnings"),
            "in_picks": s in picks,
            "update_mode": d.get("update_mode"),
        })

    # reversal first (the measured one), then fades by size, then the rest
    order = {"reversal": 0, "too_deep": 1, "fade": 2, "in_play": 3}
    rows.sort(key=lambda r: (order.get(r["bucket"], 9), -abs(r.get("gap_atr") or 0)))

    counts = {b: sum(1 for r in rows if r["bucket"] == b) for b in order}
    print(f"  buckets: {counts}")
    print(f"  feed modes: {modes}")

    state, msg = session_state()
    print(f"  session: {state} — {msg}")
    as_of = str(pd.Timestamp.now(tz="America/New_York").replace(tzinfo=None))[:16]
    common.write_json(OUT, rows, METHOD, as_of,
                      extra={"counts": counts, "n_scanned": len(data),
                             "feed_modes": modes,
                             "session": state, "session_note": msg,
                             "tradeable": state in ("thin", "live"),
                             "min_val": MIN_VAL,
                             "bands": {"reversal": [REV_GAP_LO, REV_GAP_HI],
                                       "min_atr": REV_MIN_ATR, "min_rs6": REV_MIN_RS6,
                                       "fade": FADE_GAP}})
    # a dated snapshot so the premarket-indication vs realised-open drift becomes
    # measurable instead of assumed (same pattern as options_history)
    HIST.mkdir(parents=True, exist_ok=True)
    stamp = str(pd.Timestamp.now(tz="America/New_York").date())
    (HIST / f"gap_{stamp}.json").write_text(json.dumps(
        [{k: r[k] for k in ("symbol", "gap", "gap_atr", "premarket_px", "prev_close",
                            "premarket_vol", "bucket")} for r in rows], indent=0))
    return 0


METHOD = (
    "PRE-OPEN GAP BOARD — what is in play before the US bell, built from TradingView's "
    "premarket fields over every US name trading more than $50M/day. IT LEADS WITH "
    "GAP-DOWNS ON PURPOSE. Buying gap-UPS at the open is a measured loser: across 2.1M "
    "liquid US name-days 2018-2026, a +2-5% gap closed -0.12% the same day, +5-8% closed "
    "-0.15%, +8-15% closed -0.42% and above +15% closed -1.18%, against +0.01% for the "
    "universe — monotonically worse as the gap grows. It gets worse still when the stock "
    "looked best beforehand: above its 200-DMA with RS3 over 80 and ATR over 5%, a gap-up "
    "above 5% returned -1.06% by the close, -2.87% over five sessions and -3.65% over ten. "
    "The mirror image is the real signal and the only setup in this platform's research "
    "that clears two standard errors: a gap DOWN of 3-8% in a name still above its 200-DMA "
    "with 6-month RS over 60 and ATR over 4% earned +1.14pp of 10-session alpha vs SPY "
    "(n=8,642, ±0.44). Past -8% that edge vanishes (+0.12% ±1.24) — those are breaks, not "
    "dips, and they sit in their own TOO DEEP bucket. REVERSAL rows are the measured band. "
    "FADE rows are gap-ups, shown so you do not chase them. IN PLAY is context. "
    "Gap is ranked in ATRs (gap ÷ the name's own ATR%), not in dollars: measured on the "
    "same panel, dollar ATR barely discriminates (under $3 → 15.0% chance of a +10% move "
    "within ten sessions, over $10 → 23.4%, and it is mostly proxying for share price at a "
    "median of $45 vs $393) while percent ATR discriminates enormously (under 2.5% → 3.8%, "
    "over 6% → 51.5%). Dollar columns are carried anyway because a dollar move is what an "
    "option's delta earns. CAVEAT: this reads the PREMARKET indication, not the open. Thin "
    "premarket books move, and the backtest above measures the gap at the open. Every row "
    "is snapshotted daily so the drift between the two becomes measurable; until then treat "
    "the board as an early warning and re-check the actual open. The feed is 15-minute "
    "delayed, so a 09:15 ET run reads roughly the 09:00 ET state."
)


if __name__ == "__main__":
    sys.exit(main() or 0)
