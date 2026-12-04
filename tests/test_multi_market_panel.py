"""Offline tests for the every-market price panel (engine schema v4.1, 2026-10-07): each market is tracked on its own
session calendar, SPY stays the benchmark, and ew_universe_ret is each pick's own market's equal-weight universe.

Synthetic panel: two markets on one union index of 12 weekdays from Mon 2026-01-05.
  US names U0..U3 close every day except session 5 (Mon 01-12, a US holiday on which the other market trades);
  XX names X0..X3 close every day except session 2 (Wed 01-07, its own holiday).
  close(name k, session d) = 100 * (1 + rate_k * d) with rate = 0.01 * (k + 1) for US and 0.02 * (k + 1) for XX,
  so a return is read off the session numbers: U1 from session 0 to session 11 = 0.02 * 11 = 0.22.
  SPY = 100 * (1 + 0.005 * d) on every weekday.
The engine is imported exactly as tests/test_metric_standard.py imports it (scratch mode, private module name)."""
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
ENGINE = Path(os.environ.get("MRM_ENGINE", ROOT.parent / "model-risk-platform" / "pipeline" / "engine_models.py"))

E = None
if ENGINE.exists():
    _tmp = tempfile.mkdtemp(prefix="mm_test_")
    _argv = sys.argv
    sys.argv = ["engine_models.py", "--out", os.path.join(_tmp, "feed.json")]   # scratch mode: nothing persisted
    try:
        spec = importlib.util.spec_from_file_location("mrm_platform_engine_under_test_mm", str(ENGINE))
        E = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(E)
    finally:
        sys.argv = _argv
        import shutil
        shutil.rmtree(_tmp, ignore_errors=True)
need_engine = unittest.skipUnless(E is not None and E.SCRATCH, "model-risk-platform engine not found next to the cockpit")

DATES = pd.bdate_range("2026-01-05", periods=12)
US_HOLIDAY, XX_HOLIDAY = 5, 2


def panel():
    d = np.arange(len(DATES), dtype=float)
    cols = {}
    for k in range(4):
        cols[f"U{k}"] = 100 * (1 + 0.01 * (k + 1) * d)
        cols[f"X{k}"] = 100 * (1 + 0.02 * (k + 1) * d)
    wide = pd.DataFrame(cols, index=DATES)
    wide.iloc[US_HOLIDAY, [wide.columns.get_loc(f"U{k}") for k in range(4)]] = np.nan
    wide.iloc[XX_HOLIDAY, [wide.columns.get_loc(f"X{k}") for k in range(4)]] = np.nan
    spy = pd.Series(100 * (1 + 0.005 * d), index=DATES)
    market = {f"U{k}": "US" for k in range(4)} | {f"X{k}": "XX" for k in range(4)}
    return wide, spy, market


@need_engine
class MultiMarketCase(unittest.TestCase):
    def setUp(self):
        self.saved = dict(E._px)
        E._px.clear()
        E._px["wide"], E._px["spy"], E._px["market"] = panel()

    def tearDown(self):
        E._px.clear()
        E._px.update(self.saved)

    def test_each_market_has_its_own_calendar(self):
        cal, cols = E.markets()
        self.assertEqual(len(cal["US"]), 11)
        self.assertEqual(len(cal["XX"]), 11)
        self.assertNotIn(DATES[US_HOLIDAY], cal["US"])
        self.assertNotIn(DATES[XX_HOLIDAY], cal["XX"])
        self.assertEqual(list(cal[None]), list(DATES))                 # the whole index for unknown symbols
        self.assertEqual(sorted(E._px["wide"].columns[cols["US"]]), ["U0", "U1", "U2", "U3"])

    def test_horizon_counts_the_picks_own_market_sessions(self):
        # h = 5 from session 0: US session 5 is calendar session 6 (the holiday is skipped), XX session 5 is session 6
        # too (its holiday was session 2) — both read at 01-13, but the US pick's window has no row for 01-12.
        picks = [{"symbol": "U1", "score": 1.0}, {"symbol": "X1", "score": 2.0}]
        t = E.track_picks(picks, "2026-01-05", 5)
        b, c = E.forward_h(t, 5, None)
        self.assertTrue(b["matured"])
        self.assertEqual(b["matures"], "2026-01-13")
        self.assertEqual(b["n"], 2)
        # U1 = 0.02 * 6 = 0.12, X1 = 0.04 * 6 = 0.24; SPY over the same two dates = 0.005 * 6 = 0.03
        self.assertEqual(b["mean_ret"], 0.18)
        self.assertEqual(b["spy_ret"], 0.03)
        self.assertEqual(b["excess"], 15.0)
        self.assertEqual(b["hit"], 1.0)
        # a US-only list reads exactly as the old US-only panel would: 5 US sessions after 01-05 end on 01-13 as well,
        # and the same pick on the whole-index calendar would have ended a session earlier (01-12)
        t_us = E.track_picks([{"symbol": "U1"}], "2026-01-05", 5)
        self.assertEqual(t_us["fh"]["matures"], "2026-01-13")
        E._px.pop("market"); E._px.pop("cal_for", None)
        t_union = E.track_picks([{"symbol": "U1"}], "2026-01-05", 5)
        self.assertEqual(t_union["fh"]["matures"], "2026-01-12")

    def test_young_vintage_matures_on_the_latest_market(self):
        picks = [{"symbol": "U0"}, {"symbol": "X0"}]
        t = E.track_picks(picks, DATES[-2].date().isoformat(), 5)
        self.assertFalse(t["fh"]["matured"])
        # both markets have one session after the snapshot; 4 more weekdays from Tue 01-20 land on Mon 01-26 (no
        # holiday in the way for either calendar: the NYSE list has none that week, XX counts weekdays)
        self.assertEqual(t["fh"]["matures"], "2026-01-26")

    def test_forward_perf_prices_each_market_on_its_own_sessions(self):
        picks = ["U0", "U1", "X0", "X1", "NSE:NOPE"]
        f = E.forward_perf(picks, "2026-01-05")
        # U0 0.11, U1 0.22, X0 0.22, X1 0.44 from session 0 to session 11
        self.assertEqual(f["n"], 4)
        self.assertEqual(f["mean_ret"], round((0.11 + 0.22 + 0.22 + 0.44) / 4, 4))
        self.assertEqual(f["spy_ret"], round(0.005 * 11, 4))
        self.assertEqual(f["days"], 15)
        # equal-weight universe per market: US mean rate 0.025 * 11 = 0.275, XX 0.05 * 11 = 0.55; pick-weighted 2:2
        self.assertEqual(f["markets"], {"US": {"n": 2, "ew_universe_ret": 0.275}, "XX": {"n": 2, "ew_universe_ret": 0.55}})
        self.assertEqual(f["ew_universe_ret"], round((0.275 + 0.55) / 2, 4))
        self.assertEqual(sorted(s for s, _ in f["best"]), ["U1", "X0", "X1"])
        # a US-only list: the single-market key and the blended value agree
        g = E.forward_perf(["U0", "U1"], "2026-01-05")
        self.assertEqual((g["n"], g["ew_universe_ret"], list(g["markets"])), (2, 0.275, ["US"]))

    def test_market_closed_since_the_snapshot_is_not_priced_yet(self):
        wide = E._px["wide"]
        wide.iloc[-2:, [wide.columns.get_loc(f"X{k}") for k in range(4)]] = np.nan     # XX shut for the last two sessions
        E._px.pop("cal_for", None)
        snap = DATES[-2].date().isoformat()
        f = E.forward_perf(["U0", "X0"], snap)
        self.assertEqual((f["n"], list(f["markets"])), (1, ["US"]))
        t = E.track_picks([{"symbol": "U0"}, {"symbol": "X0"}], snap)
        self.assertEqual(t["slot"].tolist(), [0])
        self.assertEqual([r["market"] for r in E.tracking_rows(t)], ["US"])
        # its snapshot close is the last close the model saw, and the pick's own `market` field wins over the map
        ec = E.snapshot_closes([{"symbol": "X0", "market": "XX"}, {"symbol": "U0"}, {"symbol": "ZZZ"}], snap)
        self.assertEqual(ec, [round(float(wide["X0"].iloc[-3]), 4), round(float(wide["U0"].iloc[-2]), 4), False])

    def test_tracking_rows_carry_the_market_and_its_dates(self):
        t = E.track_picks([{"symbol": "X1", "basket": True}, {"symbol": "U1"}], "2026-01-05")
        rows = {r["symbol"]: r for r in E.tracking_rows(t)}
        self.assertEqual((rows["X1"]["market"], rows["U1"]["market"]), ("XX", "US"))
        self.assertEqual((rows["X1"]["entry_date"], rows["X1"]["last_date"]), ("2026-01-05", "2026-01-20"))
        self.assertEqual((rows["U1"]["sessions_since"], rows["X1"]["sessions_since"]), (10, 10))
        self.assertEqual(rows["U1"]["days_since"], 15)
        self.assertEqual(rows["X1"]["ret_now"], 0.44)
        self.assertEqual(t["basket"].tolist(), [True, False])


if __name__ == "__main__":
    unittest.main()
