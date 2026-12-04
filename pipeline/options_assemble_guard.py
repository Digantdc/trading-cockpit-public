"""Floor checks for the ASSEMBLE-ONLY fallback in run_options.sh.

Two questions, both cheap and both answerable without a Gateway or a panel load:

  --chains            how many usable US chains the merged checkpoint holds
  --coverage <file>   how many rows of an options.json carry LIVE-CHAIN iv30

The second one is the honest measure of what the board actually shows, and it is
not the same as "iv30 is not null". iv30 arrives from two places — `iv_src=chain`
is a real per-strike quote book, `iv_src=close` is modelled off the close. On the
2026-09-15 board that split is 211 chain / 144 close of 440 rows, so counting
non-null iv30 would have flattered a thin assemble by ~70%.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config


def usable_us_chains() -> int:
    """US symbols with a good chain in the merged checkpoint.

    Same predicate run_options_parallel.py uses for the `us_final` it prints, so
    the floor is stated in the same units the walk reports its progress in.
    """
    ck_path = config.DATA_DIR / "options_ibkr_checkpoint.json"
    if not ck_path.exists():
        return 0
    try:
        ck = json.loads(ck_path.read_text())
    except Exception:
        return 0
    return sum(1 for s, v in ck.get("chains", {}).items()
               if "." not in s                       # US only: no ".HK"/".NS" suffix
               and isinstance(v, dict)
               and not v.get("no_chain")
               and "error" not in v)


def chain_coverage(path: str) -> int:
    """Rows of an options.json whose iv30 came from a live chain. `tv` counts too
    (2026-10-13): a TradingView board is a real per-strike quote book, so a thin IBKR
    assemble must not replace it just because it carried no `chain` rows."""
    try:
        rows = json.loads(Path(path).read_text()).get("rows", [])
    except Exception:
        return 0
    return sum(1 for r in rows
               if r.get("iv_src") in ("chain", "tv") and r.get("iv30") is not None)


if __name__ == "__main__":
    if "--chains" in sys.argv:
        print(usable_us_chains())
    elif "--coverage" in sys.argv:
        print(chain_coverage(sys.argv[sys.argv.index("--coverage") + 1]))
    else:
        sys.exit("usage: options_assemble_guard.py --chains | --coverage <options.json>")
