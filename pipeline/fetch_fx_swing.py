"""Builder for the FX swing-block stores: fx_pairs_ohlc.parquet + fx_yields.parquet.

These two files feed engine_fx's swing columns (atr_pct / move_atr from real
cross OHLC bars; carry falls back to fx_yields for the curves
data/macro_history.parquet does not carry: MX, BR, TH, MY, ID, PH, VN, NZ).
They were seeded 2026-07-29 and then never refreshed on a schedule, so ATR and
carry sat frozen on 2026-09-01 values while the page showed them as current
(AUDIT_fx H3). engine_fx now blanks either block once its inputs are more than
5 sessions old, so this script has to run every close.

Pair universe is derived from engine_fx.ROW_PAIRS (a currency added there is
picked up automatically); the direction TradingView actually quotes is resolved
with ONE scanner call. Bars come over the anonymous chart websocket ONE socket
at a time (engine_fx.ws_pull_sequential: 0.6 s spacing, stops after 5
consecutive failures). Each run UPSERTS the trailing --bars SETTLED bars under
their session date (the in-progress bar is never written), so a missed night
heals on the next. --reseed rewrites the whole store instead. Both paths write
through common.guarded_to_parquet (row-count floor).

At most 80 websocket symbols per invocation (house rule): the pairs block is
77 symbols and the yields block ~23, so they run as two invocations.

TradingView-only (FX_IDC crosses, TVC government yields).

CLI:  python3 pipeline/fetch_fx_swing.py --block pairs  [--bars 20] [--reseed]
      python3 pipeline/fetch_fx_swing.py --block yields [--bars 20] [--reseed]
"""
import argparse
import sys
import time
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import common
import engine_fx
import tv_source

FX_PAIRS_OHLC = engine_fx.FX_PAIRS_OHLC
FX_YIELDS = engine_fx.FX_YIELDS
YIELD_CC = engine_fx.YIELD_CC
TENOR_LADDER = engine_fx.TENOR_LADDER
MAX_WS_SYMBOLS = 80


def resolve_symbols():
    """One scanner call probing every candidate: each row pair in both
    directions, each currency's yield-tenor ladder. Returns
    (pair_syms: [FX_IDC sym], yield_syms: {TVC sym: [(ccy, tenor)]}, missing)."""
    pair_cands = []
    for b, q in engine_fx.ROW_PAIRS:
        pair_cands += [f"FX_IDC:{b}{q}", f"FX_IDC:{q}{b}"]
    yld_cands = [f"TVC:{cc}{t}" for cc in dict.fromkeys(YIELD_CC.values())
                 for t in TENOR_LADDER]
    known = set(tv_source.scan(list(dict.fromkeys(pair_cands + yld_cands)),
                               columns=["close"]))

    pair_syms, missing = set(), []
    for b, q in engine_fx.ROW_PAIRS:
        primary, recip = f"FX_IDC:{b}{q}", f"FX_IDC:{q}{b}"
        if primary in known:
            pair_syms.add(primary)
        elif recip in known:          # ATR% is inversion-invariant; engine_fx
            pair_syms.add(recip)      # falls back to the reciprocal's bars
        else:
            missing.append(f"{b}/{q}")

    yield_syms = {}
    for ccy, cc in YIELD_CC.items():
        for t in TENOR_LADDER:
            sym = f"TVC:{cc}{t}"
            if sym in known:
                yield_syms[sym] = yield_syms.get(sym, []) + [(ccy, t)]
                break
        else:
            missing.append(f"{ccy} yield (no {cc}* tenor on TV)")
    return sorted(pair_syms), yield_syms, missing


def upsert(path, new, keys, reseed, drop_after=None):
    """Replace matching `keys` rows in the store with `new`, keep the rest.
    `drop_after` purges stored rows dated after it (in-progress bars an older
    version of this script wrote before the settled filter existed)."""
    if reseed or not Path(path).exists():
        out = new
    else:
        old = pd.read_parquet(path)
        old["date"] = pd.to_datetime(old["date"])
        k_old = pd.MultiIndex.from_frame(old[keys])
        k_new = pd.MultiIndex.from_frame(new[keys])
        out = pd.concat([old[~k_old.isin(k_new)], new], ignore_index=True)
    if drop_after is not None:
        out = out[pd.to_datetime(out["date"]) <= pd.Timestamp(drop_after)]
    out = out.sort_values(keys).reset_index(drop=True)
    common.guarded_to_parquet(out, path, index=False)
    return out


def run_pairs(bars, reseed):
    pair_syms, _, missing = resolve_symbols()
    pmiss = [m for m in missing if "yield" not in m]
    print(f"resolved {len(pair_syms)} pair symbols for {len(engine_fx.ROW_PAIRS)} row pairs"
          f"{f' | not on TV: {pmiss}' if pmiss else ''}")
    assert len(pair_syms) <= MAX_WS_SYMBOLS, f"{len(pair_syms)} > {MAX_WS_SYMBOLS} symbols"
    df, failed = engine_fx.ws_pull_sequential(pair_syms, bars)
    if failed:
        print(f"WARN pulls failed (store keeps their old bars): {failed}")
    got = set(df["symbol"]) if not df.empty else set()
    assert len(got) >= 0.9 * len(pair_syms), \
        f"only {len(got)}/{len(pair_syms)} pair pulls succeeded — refusing write"
    df = df[df["settled"]].assign(volume=0.0)
    df = df[["symbol", "date", "open", "high", "low", "close", "volume"]]
    out = upsert(FX_PAIRS_OHLC, df, ["symbol", "date"], reseed)
    print(f"wrote {FX_PAIRS_OHLC.name}: {len(out):,} rows ({len(df):,} upserted), "
          f"{out['symbol'].nunique()} symbols, last session {out['date'].max().date()}")


def run_yields(bars, reseed):
    _, yield_syms, missing = resolve_symbols()
    ymiss = [m for m in missing if "yield" in m]
    print(f"resolved {len(yield_syms)} yield symbols for {len(YIELD_CC) + 1} currencies "
          f"(PKR blank by design){f' | {ymiss}' if ymiss else ''}")
    raw, failed = engine_fx.ws_pull_sequential(sorted(yield_syms), bars)
    if failed:
        print(f"WARN yield pulls failed: {failed}")
    if not raw.empty:                     # the in-progress bar is never written
        raw = raw[raw["settled"]]
    frames = []
    for sym, ccy_tenors in yield_syms.items():
        g = raw[raw["symbol"] == sym] if not raw.empty else raw
        if g.empty:
            continue
        for ccy, tenor in ccy_tenors:      # CN02Y expands to both CNY and CNH
            frames.append(pd.DataFrame({
                "date": g["date"].values, "yld": g["close"].values,
                "ccy": ccy, "tenor": tenor}))
    assert frames, "no yield bars at all — refusing write"
    ydf = pd.concat(frames, ignore_index=True)
    assert ydf["ccy"].nunique() >= 0.9 * len(YIELD_CC), \
        f"only {ydf['ccy'].nunique()}/{len(YIELD_CC)} currencies — refusing write"
    out = upsert(FX_YIELDS, ydf[["date", "yld", "ccy", "tenor"]], ["ccy", "date"], reseed,
                 drop_after=engine_fx.last_settled_session())
    print(f"wrote {FX_YIELDS.name}: {len(out):,} rows ({len(ydf):,} upserted), "
          f"{out['ccy'].nunique()} currencies, last {out['date'].max().date()}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--block", choices=["pairs", "yields"], required=True)
    ap.add_argument("--bars", type=int, default=20)
    ap.add_argument("--reseed", action="store_true",
                    help="rewrite the whole store from the pulled bars")
    args = ap.parse_args()
    t0 = time.time()
    (run_pairs if args.block == "pairs" else run_yields)(args.bars, args.reseed)
    print(f"runtime {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
