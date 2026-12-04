"""Audit of the options tab's strategy tags and IV-rank columns.

WHY THIS EXISTS
---------------
Every other tab in this dashboard carries an audit, and most carry a verdict that
retired something. Candlesticks: 0 of 15 tests survive Benjamini-Hochberg, tab
demoted to context-only. Chart patterns: 0 of 36, pennants inverted. MA stack:
retired. Swing score: downgraded to "organizing heuristic".

The options tab ships four strategy tags — long_premium, sell_premium,
pre_earnings_iv, avoid_illiquid — with thresholds (VRP > 8, RV %ile > 60,
straddle_edge > 1.05) that were asserted and never measured. By this project's own
standard that made it the least-validated tab in the dashboard. It stayed that way
because auditing a vol signal needs an IV time series and there wasn't one; the
daily-snapshot accrual plan had produced 12 irregular files in six weeks.

fetch_iv_history.py removes that excuse: 2 years of daily 30-day IV per underlying.

WHAT IS AND IS NOT TESTABLE
---------------------------
Reconstructible from IV history + the OHLCV panel: iv30, rv20, vrp, rv_pctile,
iv_rank, iv_pctile. So the tags' VOLATILITY conditions can be audited.

NOT reconstructible: exp_move, straddle_edge, atm_spread_pct, oi_total — these need
historical option CHAINS, which nobody stores. So `long_premium` cannot be audited
in full (its straddle_edge > 1.05 leg is unobservable historically) and
`avoid_illiquid` cannot be audited at all. Those limits are stated in the output
rather than papered over.

THE OUTCOME VARIABLE
--------------------
    vol_pnl = iv30(t) - realized_vol(t+1 .. t+21)

In vol points: what a variance seller captures and a buyer pays, before costs. It is
the honest outcome for a vol signal — not stock direction, which is what a
delta-hedged premium trade is specifically NOT betting on. Positive = implied
exceeded subsequent realized = selling won.

A tag has an edge only if its conditional mean vol_pnl beats the UNCONDITIONAL
baseline. That comparison is the whole point: the variance risk premium means the
baseline is already positive, so "sell_premium trades made money" is not evidence of
anything. The tag has to beat simply always selling.

Significance is moving-block bootstrap in 21-day blocks CLUSTERED BY DATE, because
overlapping 21-session forward windows across hundreds of cross-correlated names are
nowhere near independent — the same standard that retired the candle and chartpat
tabs, and the reason their naive i.i.d. versions passed six patterns that were noise.

Run:  python3 pipeline/engine_options_audit.py  ->  web/data/options_audit.json
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import config
from fetch_iv_history import load_iv_history

FWD = 21                # sessions of realized vol the seller is short
RV_WIN = 20             # trailing realized-vol window (matches the engine's rv20)
PCT_WIN = 252           # trailing window for percentile ranks
BLOCK = 21
BOOT = 2000
MIN_ROWS = 5000         # below this the audit reports "insufficient", never a verdict


def build_panel() -> pd.DataFrame:
    """One row per (symbol, date): the tab's vol inputs plus the forward outcome."""
    hist = load_iv_history()
    if hist.empty:
        return pd.DataFrame()
    hist["date"] = pd.to_datetime(hist["date"])
    px = pd.read_parquet(config.OHLCV_PARQUET, columns=["symbol", "date", "close"])
    px = px[px["symbol"].isin(hist["symbol"].unique())]
    px["date"] = pd.to_datetime(px["date"])

    out = []
    for sym, g in px.sort_values("date").groupby("symbol"):
        iv = hist[hist["symbol"] == sym].set_index("date")["iv"].sort_index()
        if len(iv) < 120:
            continue
        c = g.set_index("date")["close"].sort_index()
        lr = np.log(c).diff()
        rv20 = lr.rolling(RV_WIN).std() * np.sqrt(252) * 100
        # realized vol over the NEXT FWD sessions — the seller's actual liability
        fwd_rv = (lr.rolling(FWD).std() * np.sqrt(252) * 100).shift(-FWD)
        rv_pct = rv20.rolling(PCT_WIN).rank(pct=True) * 100
        iv_pct = iv.rolling(PCT_WIN).rank(pct=True) * 100
        iv_rank = (100 * (iv - iv.rolling(PCT_WIN).min())
                   / (iv.rolling(PCT_WIN).max() - iv.rolling(PCT_WIN).min()))
        d = pd.DataFrame({"iv30": iv, "rv20": rv20, "fwd_rv": fwd_rv,
                          "rv_pctile": rv_pct, "iv_pctile": iv_pct,
                          "iv_rank": iv_rank}).dropna()
        if d.empty:
            continue
        d["symbol"] = sym
        out.append(d.reset_index().rename(columns={"index": "date"}))
    if not out:
        return pd.DataFrame()
    p = pd.concat(out, ignore_index=True)
    # the last date of INPUT, as distinct from as_of (the last date whose forward
    # outcome is complete). as_of trails this by FWD sessions by construction —
    # D-005 (2026-10-26) read that lag as staleness, so the output now states both.
    p.attrs["inputs_through"] = str(min(hist["date"].max(), px["date"].max()).date())
    p["vrp"] = p["iv30"] - p["rv20"]
    p["vol_pnl"] = p["iv30"] - p["fwd_rv"]      # + = selling vol won
    return p


def boot_ci(p: pd.DataFrame, mask: pd.Series, seed: int = 11) -> tuple:
    """95% CI on (conditional mean - unconditional mean), blocks drawn over DATES."""
    days = np.sort(p["date"].unique())
    di = {d: i for i, d in enumerate(days)}
    idx = p["date"].map(di).to_numpy()
    vals = p["vol_pnl"].to_numpy()
    sel = mask.to_numpy()
    by_day = {}
    for i, v, s in zip(idx, vals, sel):
        by_day.setdefault(i, []).append((v, s))
    nb = int(np.ceil(len(days) / BLOCK))
    starts = np.arange(0, max(1, len(days) - BLOCK))
    rng = np.random.default_rng(seed)
    diffs = []
    for _ in range(BOOT):
        picks = rng.choice(starts, size=nb, replace=True)
        ii = np.concatenate([np.arange(s, min(s + BLOCK, len(days))) for s in picks])
        v, s = [], []
        for i in ii:
            for a, b in by_day.get(i, ()):
                v.append(a)
                s.append(b)
        if not v:
            continue
        v = np.asarray(v)
        s = np.asarray(s, dtype=bool)
        if s.sum() < 30:
            continue
        diffs.append(v[s].mean() - v.mean())
    if len(diffs) < 100:
        return None, None
    lo, hi = np.percentile(diffs, [2.5, 97.5])
    return round(float(lo), 2), round(float(hi), 2)


def test_rule(p: pd.DataFrame, name: str, mask: pd.Series, note: str,
              side: str = "sell") -> dict:
    """Score a rule IN THE DIRECTION OF THE TRADE IT IMPLIES.

    vol_pnl is the SELLER's P&L, so a buy-side rule is good exactly when vol_pnl
    comes in BELOW baseline — the buyer pays less than usual for the same vol. The
    first version of this function scored every rule as a sell and consequently
    labelled `IV %ile <= 10` INVERTED when it is in fact the strongest BUY signal in
    the table. Direction is a property of the rule, not of the outcome variable.
    """
    base = float(p["vol_pnl"].mean())
    n = int(mask.sum())
    if n < 200:
        return {"rule": name, "n": n, "side": side,
                "verdict": "insufficient", "note": note}
    cond = float(p.loc[mask, "vol_pnl"].mean())
    lo, hi = boot_ci(p, mask)
    sign = 1.0 if side == "sell" else -1.0
    edge = sign * (cond - base)
    # flip and reorder the interval when scoring a buy rule
    ci = (None, None) if lo is None else (
        (lo, hi) if side == "sell" else (-hi, -lo))
    verdict = ("insufficient" if ci[0] is None else
               "EDGE" if ci[0] > 0 else
               "INVERTED" if ci[1] < 0 else
               "no measured edge")
    return {"rule": name, "n": n, "side": side,
            "baseline_vol_pnl": round(base, 2),
            "conditional_vol_pnl": round(cond, 2),
            "edge_vol_pts": round(edge, 2),
            "ci95": [None if ci[0] is None else round(ci[0], 2),
                     None if ci[1] is None else round(ci[1], 2)],
            "verdict": verdict, "note": note}


METHOD = (
    "Audits the options tab's own strategy thresholds against a measured outcome, using "
    "the daily IV history from fetch_iv_history.py. Outcome = vol_pnl = iv30(t) minus the "
    "realized volatility over the NEXT 21 sessions, in vol points: what a variance seller "
    "captures and a buyer pays before costs. That is the honest outcome for a volatility "
    "signal — not stock direction, which a delta-hedged premium trade is specifically not "
    "betting on. Every rule is scored as its conditional mean vol_pnl MINUS the "
    "unconditional baseline, because the variance risk premium makes the baseline already "
    "positive: a rule has to beat always-selling, not merely make money. CIs are "
    "moving-block bootstrap, 21-day blocks, clustered by DATE — overlapping forward "
    "windows across hundreds of correlated names are far from independent, and the naive "
    "i.i.d. version of this test is exactly what passed six candlestick patterns that "
    "later proved to be noise. WHAT CANNOT BE AUDITED: exp_move, straddle_edge, "
    "atm_spread_pct and oi_total need historical option CHAINS, which are not stored by "
    "anyone here — so long_premium is only partly testable (its straddle_edge > 1.05 leg "
    "is unobservable historically) and avoid_illiquid is not testable at all. Those tags "
    "keep their status as untested heuristics."
)


def main():
    p = build_panel()
    if p.empty or len(p) < MIN_ROWS:
        print(f"insufficient IV history ({len(p)} rows) — run fetch_iv_history.py first",
              flush=True)
        return 1
    print(f"audit panel: {len(p):,} symbol-days, {p['symbol'].nunique()} symbols, "
          f"{p['date'].min().date()} -> {p['date'].max().date()} "
          f"(inputs through {p.attrs.get('inputs_through')}; as_of trails by {FWD} sessions)", flush=True)
    print(f"baseline vol_pnl (always sell): {p['vol_pnl'].mean():+.2f} vol pts "
          f"— the variance risk premium, and the bar every rule must clear\n", flush=True)

    tests = [
        test_rule(p, "sell_premium (VRP>8 & RV%ile>60)",
                  (p.vrp > 8) & (p.rv_pctile > 60),
                  "the shipped tag's volatility conditions, both legs"),
        test_rule(p, "  leg: VRP > 8 alone", p.vrp > 8, "is the VRP leg doing the work?"),
        test_rule(p, "  leg: RV %ile > 60 alone", p.rv_pctile > 60,
                  "is the realized-vol-percentile leg doing the work?"),
        test_rule(p, "long_premium vol leg (VRP<2)", p.vrp < 2,
                  "PARTIAL: the straddle_edge>1.05 and trend legs are not reconstructible",
                  side="buy"),
        test_rule(p, "IV %ile <= 10 (cheap vol)", p.iv_pctile <= 10,
                  "the newly-starred column: is buying the cheapest decile of IV good?",
                  side="buy"),
        test_rule(p, "IV %ile >= 90 (rich vol)", p.iv_pctile >= 90,
                  "the sell side of the same column"),
        test_rule(p, "IV rank >= 80", p.iv_rank >= 80, "desk-default sell trigger"),
        test_rule(p, "RV %ile >= 80 (the old proxy)", p.rv_pctile >= 80,
                  "does the REALIZED-vol proxy match what real IV rank says?"),
    ]
    print("edge is scored IN THE DIRECTION OF THE TRADE: for a BUY rule, vol coming in "
          "below\nbaseline is the buyer's gain. + always means the rule beat its "
          "always-on alternative.\n")
    print(f"{'rule':<38} {'side':>5} {'n':>7} {'edge':>7}  {'95% CI':>16}  verdict")
    for t in tests:
        if t["verdict"] == "insufficient":
            print(f"{t['rule']:<38} {t.get('side','?'):>5} {t['n']:>7}       —  "
                  f"{'—':>16}  insufficient")
            continue
        ci = f"[{t['ci95'][0]:+.2f}, {t['ci95'][1]:+.2f}]"
        print(f"{t['rule']:<38} {t['side']:>5} {t['n']:>7} "
              f"{t['edge_vol_pts']:>+7.2f}  {ci:>16}  {t['verdict']}")

    out = {"as_of": str(p["date"].max().date()),
           "inputs_through": p.attrs.get("inputs_through"),
           "fwd_sessions": FWD,
           "as_of_note": (f"as_of is the last date whose {FWD}-session forward outcome is complete; "
                          f"it trails inputs_through by ~{FWD} sessions by construction, not by staleness."),
           "method": METHOD,
           "baseline_vol_pnl": round(float(p["vol_pnl"].mean()), 2),
           "n_symbol_days": int(len(p)), "n_symbols": int(p["symbol"].nunique()),
           "rows": tests}
    dest = config.WEB_DATA_DIR / "options_audit.json"
    dest.write_text(json.dumps(common._clean(out), separators=(",", ":")))
    print(f"\nwrote {dest}", flush=True)
    edges = [t for t in tests if t.get("verdict") == "EDGE"]
    inv = [t for t in tests if t.get("verdict") == "INVERTED"]
    print(f"\n{len(edges)} rule(s) beat always-selling; {len(inv)} inverted; "
          f"{len(tests) - len(edges) - len(inv)} showed no measured edge.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
