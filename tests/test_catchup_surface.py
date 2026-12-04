"""cockpit/catchup.py _surface: vol_surfaces alone behind re-runs run_options.sh's surface step (2026-11-19)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cockpit import catchup as cu  # noqa: E402


def _harness(monkeypatch, rc_chain, new_day):
    calls, items = [], []
    rcs = iter(rc_chain)
    monkeypatch.setattr(cu, "heavy_holder", lambda: None)
    monkeypatch.setattr(cu, "serial", lambda name, argv, t: (calls.append(name), next(rcs))[1])
    monkeypatch.setattr(cu.subprocess, "run", lambda *a, **k: None)
    monkeypatch.setattr(cu.rs, "dataset_dates", lambda: ({"vol_surfaces": new_day}, new_day))
    st, rep = {"attempts": {}}, {"actions": []}
    item = lambda feed, status, detail, owner="auto": items.append((feed, status))  # noqa: E731
    return calls, items, st, rep, item


def test_settled_quotes_fix_the_feed(monkeypatch):
    calls, items, st, rep, item = _harness(monkeypatch, [0, 0], "2026-11-18")
    cu._surface("vol_surfaces 2026-11-12", st, rep, item, act=True)
    assert calls == ["catchup:surface_chains", "catchup:build_vol_surfaces"]
    assert items == [("vol_surfaces", "fixed")]
    assert len(st["attempts"]["surface_step"]) == 1


def test_unsettled_quotes_wait_without_spending_a_try(monkeypatch):
    calls, items, st, rep, item = _harness(monkeypatch, [2], "2026-11-12")
    cu._surface("vol_surfaces 2026-11-12", st, rep, item, act=True)
    assert calls == ["catchup:surface_chains"]
    assert items == [("vol_surfaces", "pending")]
    assert "surface_step" not in st["attempts"]


def test_two_failed_tries_escalate(monkeypatch):
    calls, items, st, rep, item = _harness(monkeypatch, [], "2026-11-12")
    st["attempts"]["surface_step"] = ["a", "b"]
    cu._surface("vol_surfaces 2026-11-12", st, rep, item, act=True)
    assert calls == [] and items == [("vol_surfaces", "stuck")]


def test_dry_run_reports_due(monkeypatch):
    calls, items, st, rep, item = _harness(monkeypatch, [], "2026-11-12")
    cu._surface("vol_surfaces 2026-11-12", st, rep, item, act=False)
    assert calls == [] and items == [("vol_surfaces", "due")]
