"""release_void_full_try: a FULL walk that banked nothing must not use up the session's one FULL try."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "pipeline"))
import run_options_parallel as rop  # noqa: E402

GOOD = {"spot": 100.0, "expiries": ["2026-11-20"]}


def _setup(tmp_path, monkeypatch, chains, as_of="2026-10-15"):
    monkeypatch.setattr(rop.config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(rop, "MAIN_CK", tmp_path / "options_ibkr_checkpoint.json")
    monkeypatch.setattr(rop, "MODE", "auto")
    rop.MAIN_CK.write_text(json.dumps({"as_of": as_of, "chains": chains}))
    tried = tmp_path / "run_state" / "options_full_tried_2026-10-15"
    tried.parent.mkdir()
    tried.write_text("2026-10-15 23:36:01")
    return tried


def test_zero_banked_releases_marker(tmp_path, monkeypatch):
    tried = _setup(tmp_path, monkeypatch, {"NVDA": {"no_chain": True}, "0700.HK": GOOD})
    rop.release_void_full_try("2026-10-15", fast=False, rc=1)
    assert not tried.exists()


def test_banked_chains_keep_marker(tmp_path, monkeypatch):
    tried = _setup(tmp_path, monkeypatch, {"NVDA": GOOD})
    rop.release_void_full_try("2026-10-15", fast=False, rc=1)
    assert tried.exists()


def test_success_fast_or_forced_mode_keep_marker(tmp_path, monkeypatch):
    tried = _setup(tmp_path, monkeypatch, {})
    rop.release_void_full_try("2026-10-15", fast=False, rc=0)
    rop.release_void_full_try("2026-10-15", fast=True, rc=1)
    monkeypatch.setattr(rop, "MODE", "full")
    rop.release_void_full_try("2026-10-15", fast=False, rc=1)
    assert tried.exists()


def test_stale_checkpoint_counts_as_nothing_banked(tmp_path, monkeypatch):
    tried = _setup(tmp_path, monkeypatch, {"NVDA": GOOD}, as_of="2026-10-14")
    rop.release_void_full_try("2026-10-15", fast=False, rc=1)
    assert not tried.exists()
