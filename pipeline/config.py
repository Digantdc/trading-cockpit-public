"""Shared paths and constants for the S&P 500 dashboard pipeline."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
WEB_DATA_DIR = ROOT / "web" / "data"
OPTIONS_RAW_DIR = DATA_DIR / "options_raw"
OPTIONS_HISTORY_DIR = DATA_DIR / "options_history"

OHLCV_PARQUET = DATA_DIR / "ohlcv.parquet"
BENCHMARKS_PARQUET = DATA_DIR / "benchmarks.parquet"
UNIVERSE_CSV = DATA_DIR / "universe.csv"
META_JSON = DATA_DIR / "meta.json"

HISTORY_YEARS = 10
HORIZONS = (10, 20)          # forward sessions for outcome stats
EB_M = 20                    # empirical-Bayes prior weight (pseudo-observations)
ATR_N = 14
FIB_RATIOS = (23.6, 38.2, 50.0, 61.8, 78.6)

BENCHMARK_SYMBOLS = ["SPY", "QQQ", "^GSPC", "^VIX",
                     "XLB", "XLC", "XLE", "XLF", "XLI", "XLK",
                     "XLP", "XLRE", "XLU", "XLV", "XLY"]

SECTOR_ETF = {
    "Information Technology": "XLK",
    "Health Care": "XLV",
    "Financials": "XLF",
    "Consumer Discretionary": "XLY",
    "Communication Services": "XLC",
    "Industrials": "XLI",
    "Consumer Staples": "XLP",
    "Energy": "XLE",
    "Utilities": "XLU",
    "Real Estate": "XLRE",
    "Materials": "XLB",
}
