"""Point-in-time replay of the Daily Picks screen (M-011) — the candidate/pick builder,
factored out of measure_si_veto.py so more than one measurement can use it.
(lane picks-rr, 2026-10-26)

measure_si_veto.py keeps its own inline copy (its D-010 evidence is frozen and was
produced by that copy); this module reproduces its `base` arm exactly — the parity
check lives in measure_picks_rr.py (`parity` block of state/picks_rr_measure.json) and
compares pick counts / W2 alpha / touch rate with state/si_veto_measure.json.

What is rebuilt from bars (US panel, data/ohlcv.parquet, dotless symbols minus ETFs,
delisted names kept):
  * candidates = the screen's STRUCTURAL gates: $50M/day ADV20, >= 300 bars;
    quality_dip ATR% >= 4 + above the 200-DMA + mean(RS1m, RS3m) >= 60;
    momentum ATR% >= 5 + above the 50-DMA + within 8% of the 52-week high + RS1m >= 60.
    RS = cross-sectional percentile of the 21/63-session return over the US panel.
  * picks = 2 quality_dip + 1 momentum per night, one per sector (today's sector map),
    10-session cooldown, momentum excludes the night's quality_dip names.
NOT rebuilt: the earnings gate, the Highs & Lows veto, the score_up10 gate and the
oversold_reversal ranking switch — so the candidate pool is a SUPERSET of the live one.
"""
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config
import market_calendar as mcal

GATE = 50e6
ETFS = {"SPY", "QQQ", "IWM", "DIA", "RSP", "MDY", "VTI", "TLT", "GLD", "SLV", "HYG", "LQD",
        "XLB", "XLC", "XLE", "XLF", "XLI", "XLK", "XLP", "XLRE", "XLU", "XLV", "XLY",
        "SMH", "SOXX", "XBI", "KRE", "KBE", "ARKK", "EEM", "EFA", "FXI", "USO", "UNG"}
N_QD, N_MOM, COOLDOWN = 2, 1, 10


def load_panel(start="2020-09-01", fields=("open", "high", "low", "close", "volume")):
    """{field: date x symbol} for US sessions (NYSE days with >= 500 printed names)."""
    import pyarrow.parquet as pq
    t = pq.read_table(config.OHLCV_PARQUET, columns=["symbol", "date", *fields],
                      filters=[("date", ">=", pd.Timestamp(start))])
    df = t.to_pandas()
    df = df[~df["symbol"].str.contains(".", regex=False)]
    df["date"] = pd.to_datetime(df["date"]).dt.normalize()
    df = df.drop_duplicates(["symbol", "date"], keep="last")
    piv = {c: df.pivot(index="date", columns="symbol", values=c) for c in fields}
    cnt = piv["close"].notna().sum(axis=1)
    idx = piv["close"].index[[mcal.is_us_session(d) and n >= 500 for d, n in cnt.items()]]
    return {c: m.loc[idx] for c, m in piv.items()}


def universe(close: pd.DataFrame) -> list:
    """Dotless names minus ETFs; a name trading in the last 30 sessions must also be a
    US-region row on today's Markets tape. Delisted names stay in (not survivor-only)."""
    try:
        us_tape = {r["symbol"] for r in json.loads(
            (config.WEB_DATA_DIR / "rotation.json").read_text())["rows"]
            if r.get("region") == "United States"}
    except Exception:                       # noqa: BLE001
        us_tape = None
    recent = set(close.columns[close.iloc[-30:].notna().any()])
    return [s for s in close.columns if s not in ETFS
            and (us_tape is None or s not in recent or s in us_tape)]


def sector_map() -> dict:
    try:
        rot = json.loads((config.WEB_DATA_DIR / "rotation.json").read_text())["rows"]
        return {r["symbol"]: r.get("sector") for r in rot}
    except Exception:                       # noqa: BLE001 - a missing map = no sector cap
        return {}


def build(start="2020-09-01") -> dict:
    """Panel + every matrix the gates and the outcome code need."""
    P = load_panel(start)
    keep = universe(P["close"])
    P = {k: m[keep] for k, m in P.items()}
    close, high, low, vol = P["close"], P["high"], P["low"], P["volume"]
    c = close.ffill(limit=5)
    pc = c.shift(1)
    tr = np.maximum(high - low, np.maximum((high - pc).abs(), (low - pc).abs()))
    xr = lambda m: m.rank(axis=1, pct=True) * 100
    rs1, rs3 = xr(c / c.shift(21) - 1), xr(c / c.shift(63) - 1)
    hi52 = high.rolling(252, min_periods=200).max()
    return {
        **P, "c": c, "keep": keep, "sessions": close.index,
        "nbars": close.notna().cumsum(),
        "atr_pct": tr.ewm(alpha=1 / 14, adjust=False).mean() / c * 100,
        "adv_val": (close * vol).rolling(20, min_periods=15).mean(),
        "sma50": c.rolling(50).mean(), "sma200": c.rolling(200).mean(),
        "from_hi": (c / hi52 - 1) * 100,
        "rs1": rs1, "rank_qd": 0.5 * rs1 + 0.5 * rs3,
        # 10-session swing low THROUGH the signal night (a candidate stop level)
        "swing_lo10": low.rolling(10, min_periods=8).min(),
        "sector": sector_map(),
    }


def masks(F: dict, t) -> tuple:
    """(quality_dip mask, momentum mask) over the universe on night t."""
    c, atr = F["c"].loc[t], F["atr_pct"].loc[t]
    base = (F["adv_val"].loc[t] >= GATE) & (F["nbars"].loc[t] >= 300) & c.notna()
    qd = base & (atr >= 4) & (c > F["sma200"].loc[t]) & (F["rank_qd"].loc[t] >= 60)
    mo = (base & (atr >= 5) & (c > F["sma50"].loc[t])
          & (F["from_hi"].loc[t] >= -8) & (F["rs1"].loc[t] >= 60))
    return qd, mo


def replay(F: dict, nights, veto=None):
    """-> (candidates, picks), each a list of (night, track, symbol, rank).
    `veto(t, track, sym) -> bool` drops a name from the PICK walk only (None = live rules)."""
    pos = {d: i for i, d in enumerate(F["sessions"])}
    sector, last = F["sector"], {}
    cands, picks = [], []
    for t in nights:
        qd, mo = masks(F, t)
        taken = set()
        for track, mask, rk, n in (("quality_dip", qd, F["rank_qd"], N_QD),
                                   ("momentum", mo, F["rs1"], N_MOM)):
            row = rk.loc[t]
            order = row[mask].sort_values(ascending=False)
            cands += [(t, track, s, float(r)) for s, r in order.items()]
            seen_sec, got = set(), 0
            for sym, r in order.items():
                if sym in taken:
                    continue
                if veto is not None and veto(t, track, sym):
                    continue
                lp = last.get(sym)
                if lp is not None and pos[t] - pos[lp] < COOLDOWN:
                    continue
                sec = sector.get(sym) or sym
                if sec in seen_sec:
                    continue
                seen_sec.add(sec)
                last[sym] = t
                taken.add(sym)
                picks.append((t, track, sym, float(r)))
                got += 1
                if got >= n:
                    break
    return cands, picks
