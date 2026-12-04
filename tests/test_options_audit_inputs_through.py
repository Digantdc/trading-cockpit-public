"""Locks down: options_audit.json states BOTH dates (lane dec-options, decision D-005, 2026-10-26).

`as_of` is the last date whose 21-session forward outcome (realized vol over t+1..t+21) is complete,
so it always trails the IV history by ~21 sessions. Decision D-005 read that lag as "the audit is a
month behind its input"; it never was — run_options.sh re-runs the audit after every chain refresh.
The output now carries `inputs_through` (last date of input), `fwd_sessions` and `as_of_note` so the
lag is self-describing. This test runs the real engine on a synthetic IV history + price panel in a
temp dir: no network, no IBKR, no real data files touched.
"""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "pipeline"))

import config  # noqa: E402
import engine_options_audit as A  # noqa: E402


def _synthetic(n_sym=40, n_days=420, seed=3):
    rng = np.random.default_rng(seed)
    days = pd.bdate_range("2025-01-01", periods=n_days)
    px, iv = [], []
    for i in range(n_sym):
        sym = f"S{i:02d}"
        r = rng.normal(0, 0.02, n_days)
        close = 100 * np.exp(np.cumsum(r))
        px.append(pd.DataFrame({"symbol": sym, "date": days, "close": close}))
        iv.append(pd.DataFrame({"symbol": sym, "date": days,
                                "iv": 30 + 5 * rng.standard_normal(n_days).cumsum() / 20 + 10,
                                "hv": 30.0}))
    return pd.concat(px, ignore_index=True), pd.concat(iv, ignore_index=True), days


class AuditStatesInputsThrough(unittest.TestCase):
    def test_output_carries_inputs_through_and_lag(self):
        px, iv, days = _synthetic()
        with tempfile.TemporaryDirectory() as td:
            td = Path(td)
            pq = td / "ohlcv.parquet"
            px.to_parquet(pq, index=False)
            with mock.patch.object(config, "OHLCV_PARQUET", pq), \
                 mock.patch.object(config, "WEB_DATA_DIR", td), \
                 mock.patch.object(A, "load_iv_history", lambda: iv.copy()), \
                 mock.patch.object(A, "BOOT", 120):
                rc = A.main()
            self.assertEqual(rc, 0)
            out = json.loads((td / "options_audit.json").read_text())
        self.assertEqual(out["inputs_through"], str(days[-1].date()))
        self.assertEqual(out["fwd_sessions"], 21)
        self.assertIn("trails inputs_through", out["as_of_note"])
        # as_of = the last date with a complete 21-session forward window
        self.assertEqual(out["as_of"], str(days[-1 - 21].date()))
        self.assertLess(out["as_of"], out["inputs_through"])
        # the pre-existing contract is unchanged
        for k in ("method", "baseline_vol_pnl", "n_symbol_days", "n_symbols", "rows"):
            self.assertIn(k, out)
        self.assertEqual(len(out["rows"]), 8)


if __name__ == "__main__":
    unittest.main()
