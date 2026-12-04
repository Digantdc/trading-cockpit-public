"""Patch options.json with everything derivable WITHOUT a chain walk.

The chain-dependent fields (skew_25d, call_wing, gamma/GEX, OI) need the option
frames and can only come from a full options run. But iv30's model-IV fallback,
the whole IV-rank family, emp_move_mean and the corrected straddle_edge are all
derivable from data already on disk — so a stale chain snapshot need not mean a
stale tab. Stamps iv_patch_as_of so the mixed vintage is explicit.
"""
import datetime as dt, json, sys
from pathlib import Path
import numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent))
import common, config
from engine_options import emp_move_mean_pct, strategy_tag
from fetch_iv_history import iv_stats_by_symbol

def main():
    p = config.WEB_DATA_DIR / "options.json"
    env = json.loads(p.read_text())
    rows, as_of = env["rows"], dt.date.fromisoformat(env["as_of"])
    ivh = iv_stats_by_symbol()
    long = pd.read_parquet(config.OHLCV_PARQUET, columns=["symbol", "date", "close"])
    syms = {r["symbol"] for r in rows}
    closes = {s: g.sort_values("date")["close"]
              for s, g in long[long["symbol"].isin(syms)].groupby("symbol")}
    n_iv = n_edge = 0
    for r in rows:
        s = r["symbol"]
        st = ivh.get(s)
        if st:
            r.update(st)
            if r.get("iv30") is None:
                r["iv30"], r["iv_src"] = st["iv30_hist"], "model"
                n_iv += 1
                if r.get("rv20") is not None:
                    r["vrp"] = common.rnd(r["iv30"] - r["rv20"])
            elif r.get("iv_src") is None:
                r["iv_src"] = "chain"
        if r.get("near_dte") and s in closes:
            sess = max(int(np.busday_count(
                as_of, as_of + dt.timedelta(days=int(r["near_dte"])))), 1)
            m = emp_move_mean_pct(closes[s], sess)
            if np.isfinite(m):
                r["emp_move_mean"] = common.rnd(m)
                if r.get("exp_move"):
                    r["straddle_edge"] = common.rnd(m / r["exp_move"])
                    n_edge += 1
        r["strategy"] = strategy_tag({**r, "_trend_up": False})
    env["iv_patch_as_of"] = dt.date.today().isoformat()
    env["method"] += (
        f" PATCHED {env['iv_patch_as_of']}: iv_rank/iv_pctile/iv_chg_5d joined from "
        f"data/iv_history.parquet, iv30 back-filled from IBKR model IV where the chain "
        f"failed, emp_move_mean added and straddle_edge recomputed on it. MIXED VINTAGE — "
        f"chain-derived fields (exp_move, skew, OI, gamma) still date from {env['as_of']}; "
        f"IV-history fields are current. Chain-only columns stay null until a full options "
        f"run.")
    p.write_text(json.dumps(common._clean(env), separators=(",", ":")))
    got = sum(1 for r in rows if r.get("iv30") is not None)
    print(f"patched {len(rows)} rows: iv30 now {got} (+{n_iv} from model IV), "
          f"iv_rank on {sum(1 for r in rows if r.get('iv_rank') is not None)}, "
          f"straddle_edge recomputed on {n_edge}")
    import collections
    print(collections.Counter(r["strategy"] for r in rows))
    return 0

if __name__ == "__main__":
    sys.exit(main())
