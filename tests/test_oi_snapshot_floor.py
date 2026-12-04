"""A thin OI snapshot is never written and never turns a rung FAST (2026-11-19 max_pain blackout)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import run_options_parallel as rop  # noqa: E402
import engine_options_ibkr as eng  # noqa: E402


def _snap(tmp_path, monkeypatch, as_of, n):
    p = tmp_path / "oi_snapshot.json"
    p.write_text(json.dumps({"as_of": as_of, "symbols": {f"S{i}": {} for i in range(n)}}))
    monkeypatch.setattr(rop, "OI_SNAPSHOT", p)
    monkeypatch.setattr(rop.config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(rop, "MODE", "auto")
    return p


def test_empty_snapshot_for_the_session_walks_full(tmp_path, monkeypatch):
    _snap(tmp_path, monkeypatch, "2026-11-18", 0)
    assert rop.decide_fast("2026-11-18") is False


def test_full_snapshot_for_the_session_stays_fast(tmp_path, monkeypatch):
    _snap(tmp_path, monkeypatch, "2026-11-18", 400)
    assert rop.decide_fast("2026-11-18") is True


def test_thin_snapshot_after_a_full_try_still_goes_fast(tmp_path, monkeypatch):
    _snap(tmp_path, monkeypatch, "2026-11-18", 3)
    (tmp_path / "run_state").mkdir()
    (tmp_path / "run_state" / "options_full_tried_2026-11-18").write_text("x")
    assert rop.decide_fast("2026-11-18") is True


def test_writer_keeps_the_last_good_snapshot(tmp_path, monkeypatch):
    p = tmp_path / "oi_snapshot.json"
    p.write_text(json.dumps({"as_of": "2026-11-12", "symbols": {"A": {}}}))
    monkeypatch.setattr(eng, "OI_SNAPSHOT", p)
    eng.write_oi_snapshot({}, "2026-11-18")
    assert json.loads(p.read_text())["as_of"] == "2026-11-12"
    chains = {f"S{i}": {"oi_total": i} for i in range(eng.OI_SNAPSHOT_MIN)}
    eng.write_oi_snapshot(chains, "2026-11-18")
    d = json.loads(p.read_text())
    assert d["as_of"] == "2026-11-18" and len(d["symbols"]) == eng.OI_SNAPSHOT_MIN
