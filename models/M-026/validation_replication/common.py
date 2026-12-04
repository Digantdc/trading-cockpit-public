"""Shared loaders for the independent M-026 replication (written from SPEC.md + the task brief only)."""
import numpy as np, pandas as pd, pyarrow.parquet as pq, pyarrow as pa

ROOT = str(__import__("pathlib").Path(__file__).resolve().parents[3])
OUT = str(__import__("pathlib").Path(__file__).resolve().parent / "out")
PANEL = f"{ROOT}/models/M-026/artifacts/panel.parquet"
FOLDS = f"{ROOT}/models/M-026/artifacts/folds"
RESULTS = f"{ROOT}/models/M-026/artifacts/results.json"
SQ2PI = np.sqrt(2.0 / np.pi)


def load_panel():
    return pd.read_parquet(PANEL)


def spy_dates():
    b = pd.read_parquet(f"{ROOT}/data/benchmarks.parquet", columns=["symbol", "date"])
    d = np.sort(b.loc[b.symbol == "SPY", "date"].values.astype("datetime64[ns]").astype("datetime64[D]").astype(np.int64))
    assert len(d) == len(np.unique(d))
    return d  # int64 day numbers (days since 1970-01-01), ascending


def iv_table():
    """finite iv > 0 rows only -> dict[(symbol)] -> Series(date -> iv); also long frame."""
    iv = pd.read_parquet(f"{ROOT}/data/iv_history.parquet", columns=["symbol", "date", "iv"])
    iv = iv[np.isfinite(iv["iv"]) & (iv["iv"] > 0)].copy()
    iv["dn"] = dn(iv["date"].values)
    return iv


def read_bars(symbols, cols=("symbol", "date", "open", "close", "volume")):
    tb = pq.read_table(f"{ROOT}/data/ohlcv.parquet", columns=list(cols),
                       filters=[("symbol", "in", sorted(set(symbols)))])
    df = tb.to_pandas()
    df["dn"] = dn(df["date"].values)
    df = df.sort_values(["symbol", "dn"], kind="stable").reset_index(drop=True)
    return df


def releases():
    L = pd.read_parquet(f"{ROOT}/data/earnings_ledger.parquet")
    r = L[(L["source"] == "edgar_8k") & (L["status"] == "reported") & (L["primary"] == True)].copy()
    return r


def population_rid(panel):
    pop = panel[panel["in_pop"]].sort_values(["reaction_date", "symbol"], kind="stable").reset_index(drop=True)
    pop.index.name = "rid"
    return pop


def dn(x):
    """any datetime-like array/scalar -> int64 day number (days since 1970-01-01)."""
    a = np.asarray(x, dtype="datetime64[ns]")
    return a.astype("datetime64[D]").astype(np.int64)


def ts(n):
    """int day number -> pandas Timestamp"""
    return pd.Timestamp(np.datetime64(int(n), "D"))
