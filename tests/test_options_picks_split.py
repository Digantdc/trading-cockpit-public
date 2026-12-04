"""engine_options_picks.score_forward after a share split (2026-12-01, SNDK 8:1).

bar_repair.py moves the price store to a post-split basis and records the factor in
run_state/split_events.json. A logged option pick keeps the prices it was made at, so scoring
must restate it first. Before this rule, SNDK's 2026-10-20 condor would have read -93%.
"""
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "pipeline"))
import engine_options_picks as E  # noqa: E402

PICK = {"symbol": "SNDK", "as_of": "2026-10-20", "close": 1365.38, "exp_date": "2026-11-13",
        "strategy": "iron_condor", "net": -42.5, "max_profit": 4250.0, "max_loss": -12250.0,
        "width": 110.0, "gamma_peak_strike": 1400.0, "breakevens": [1177.5, 1627.5],
        "thesis": "SELL 1220P / BUY 1110P / SELL 1585C / BUY 1750C",
        "legs": [{"side": "SELL", "right": "P", "strike": 1220.0, "qty": 1, "px": 44.2},
                 {"side": "BUY", "right": "P", "strike": 1110.0, "qty": 1, "px": 22.3},
                 {"side": "SELL", "right": "C", "strike": 1585.0, "qty": 1, "px": 36.65},
                 {"side": "BUY", "right": "C", "strike": 1750.0, "qty": 1, "px": 16.05}]}
EVENT = {"SNDK": [{"detected": "2026-12-01", "factor": 8.0, "last_bar_before": "2026-11-19"}]}
PRE = [1300.0, 1200.0, 1150.0, 885.01, 755.16]          # sessions after the pick, pre-split dollars


@pytest.fixture
def splits(monkeypatch):
    def use(ev):
        monkeypatch.setattr(E, "_splits", {"ev": ev})
    return use


def panel(closes):
    idx = pd.to_datetime(["2026-10-21", "2026-10-28", "2026-11-05", "2026-11-13", "2026-11-19"])
    return {"SNDK": pd.DataFrame({"close": closes}, index=idx)}


def score(pick, closes):
    return E.score_forward([pick], panel(closes), "2026-11-30")[0]


def test_split_gives_the_same_result_as_the_unsplit_series(splits):
    splits({})
    before = score(PICK, PRE)                            # everything in pre-split dollars
    splits(EVENT)
    after = score(PICK, [x / 8 for x in PRE])            # the repaired, post-split store
    for f in ("ret_pct", "mfe_pct", "mae_pct"):
        assert after[f] == pytest.approx(before[f], abs=0.02)
    for f in ("pnl_if_expiry_now", "pnl_pct_of_risk", "verdict", "net", "max_profit", "max_loss"):
        assert after[f] == before[f]
    assert after["ret_pct"] > -50                        # not the false -93%


def test_restated_prices_strikes_and_contracts(splits):
    splits(EVENT)
    r = score(PICK, [x / 8 for x in PRE])
    assert r["close"] == pytest.approx(170.6725)
    assert r["close_now"] == pytest.approx(755.16 / 8, abs=0.01)
    assert [l["strike"] for l in r["legs"]] == [152.5, 138.75, 198.125, 218.75]
    assert [l["qty"] for l in r["legs"]] == [8, 8, 8, 8]
    assert r["breakevens"] == [147.1875, 203.4375]
    assert r["split_factor"] == 8.0 and "pre-split" in r["thesis"]
    net = sum((1 if l["side"] == "BUY" else -1) * l["qty"] * l["px"] for l in r["legs"])
    assert net == pytest.approx(PICK["net"], abs=0.01)


def test_log_entry_is_not_modified(splits):
    splits(EVENT)
    e = {**PICK, "legs": [dict(l) for l in PICK["legs"]]}
    E.score_forward([e], panel([x / 8 for x in PRE]), "2026-11-30")
    assert e == PICK


def test_pick_made_after_the_split_is_left_alone(splits):
    splits(EVENT)
    assert E.split_scale("SNDK", "2026-11-19") == 8.0
    assert E.split_scale("SNDK", "2026-11-20") == 1.0
    assert E.split_scale("MU", "2026-10-20") == 1.0


def test_name_without_a_split_scores_exactly_as_before(splits):
    splits({})
    r = score(PICK, PRE)
    assert r["close"] == 1365.38 and "split_factor" not in r and r["thesis"] == PICK["thesis"]
