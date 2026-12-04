"""2026-11-28 "2 of 67 feeds stranded": the guardrail's job matcher, its QA-gate data fix, and the live audit.

- ops/procs.py counts REAL runs of a job script only. `pgrep -f run_close_refresh.sh` matched two Claude tool
  shells looping on `while pgrep -f run_close_refresh.sh`, so catchup read the close job as running for 14 h.
- catchup._gate re-runs GATE_FIXES once per session when the QA gate blocks on a check with a known data fix.
- cockpit/freshness.py: FRESH / HANDLED / STALE from the live site + catchup's dry run.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ops"))
import procs  # noqa: E402
from cockpit import catchup as cu  # noqa: E402
from cockpit import freshness as fr  # noqa: E402

PY = "/Library/Frameworks/Python.framework/Versions/3.13/bin/python3"
SCRIPT = "/Users/x/Trading View/sp500-dashboard/run_close_refresh.sh"


# ------------------------------------------------------------------ ops/procs.py

def test_real_close_runs_match():
    rx = procs._rx("run_close_refresh.sh")
    for line in (f"/bin/zsh {SCRIPT}",
                 f"{PY} /Users/x/Trading View/sp500-dashboard/ops/serial_job.py --name close --max-wait 120 -- /bin/zsh {SCRIPT}",
                 "zsh run_close_refresh.sh", "/bin/bash ./run_close_refresh.sh --dry"):
        assert rx.match(line), line


def test_shells_that_only_mention_the_name_do_not_match():
    rx = procs._rx("run_close_refresh.sh")
    for line in ("/bin/zsh -c source /Users/x/snap.sh && eval 'while pgrep -f \"run_close_refresh.sh\" >/dev/null; "
                 "do sleep 20; done'",
                 "/bin/zsh -c eval 'while pgrep -f \"/bin/zsh .*run_close_refresh.sh\"; do sleep 30; done'",
                 "pgrep -f run_close_refresh.sh", "tail -f data/cron_close.log run_close_refresh.sh",
                 f"/bin/zsh {SCRIPT}.bak", "/bin/zsh /x/old_run_close_refresh.sh", "vim run_close_refresh.sh"):
        assert not rx.match(line), line


def test_etime_parses_every_ps_shape():
    assert procs.etime_min("05:12") == 5.2
    assert procs.etime_min("14:27:10") == 14 * 60 + 27 + 10 / 60
    assert procs.etime_min("1-02:03:04") == 1440 + 123 + 4 / 60


def test_job_procs_reads_ps(monkeypatch):
    out = ("  101 14:27:10 /bin/zsh -c eval 'while pgrep -f run_close_refresh.sh; do sleep 20; done'\n"
           f"  202    10:00 /bin/zsh {SCRIPT}\n")
    monkeypatch.setattr(procs.subprocess, "run", lambda *a, **k: type("R", (), {"stdout": out})())
    assert procs.job_procs("run_close_refresh.sh") == [(202, 10.0)]


# ------------------------------------------------------------------ catchup._gate

def _qa(tmp_path, blocking, verdict):
    web = tmp_path / "web" / "data"
    web.mkdir(parents=True, exist_ok=True)
    (web / "qa_report.json").write_text(json.dumps({
        "summary": {"gate": {"verdict": "BLOCK" if blocking else "PASS", "blocking_red": blocking}},
        "checks": [{"id": c, "severity": "RED", "verdict": verdict} for c in blocking]}))


def _gate_harness(tmp_path, monkeypatch, after_blocking):
    calls, items = [], []
    monkeypatch.setattr(cu, "ROOT", tmp_path)
    monkeypatch.setattr(cu, "heavy_holder", lambda: None)
    monkeypatch.setattr(cu.subprocess, "run", lambda *a, **k: None)

    def serial(name, argv, t):
        calls.append(name)
        if name == "catchup:qa_checks":     # the gate re-run rewrites qa_report.json
            _qa(tmp_path, after_blocking, "10 one-day change(s) span a missing session")
        return 0
    monkeypatch.setattr(cu, "serial", serial)
    item = lambda feed, status, detail, owner="auto": items.append((feed, status, owner))  # noqa: E731
    return calls, items, {"attempts": {}}, {"actions": []}, item


def test_c20_missing_session_is_healed_and_cleared(tmp_path, monkeypatch):
    _qa(tmp_path, ["C20"], "10 one-day change(s) span a missing session, so a 2-day move is shown as 1D")
    calls, items, st, rep, item = _gate_harness(tmp_path, monkeypatch, after_blocking=[])
    assert cu._gate(st, rep, item, act=True, close_running=False, opt_pid=None) is True
    assert calls[:3] == ["catchup:gate_fetch_fx_swing", "catchup:gate_fetch_fx_swing", "catchup:gate_engine_fx"]
    assert calls[-1] == "catchup:qa_checks"
    assert items == [("qa_gate", "fixed", "auto")]
    assert len(st["attempts"]["gatefix:C20"]) == 1


def test_gate_fix_runs_once_per_session_then_escalates_via_publish(tmp_path, monkeypatch):
    _qa(tmp_path, ["C20"], "10 one-day change(s) span a missing session")
    calls, items, st, rep, item = _gate_harness(tmp_path, monkeypatch, after_blocking=["C20"])
    cu._gate(st, rep, item, act=True, close_running=False, opt_pid=None)
    assert items == [("qa_gate", "stuck", "claude")]
    calls.clear(), items.clear()
    assert cu._gate(st, rep, item, act=True, close_running=False, opt_pid=None) is False
    assert calls == [] and items == []


def test_unknown_block_and_running_close_job_are_left_alone(tmp_path, monkeypatch):
    _qa(tmp_path, ["C21"], "Gauges vs Commodities disagree")
    calls, items, st, rep, item = _gate_harness(tmp_path, monkeypatch, after_blocking=[])
    assert cu._gate(st, rep, item, act=True, close_running=False, opt_pid=None) is False
    _qa(tmp_path, ["C20"], "span a missing session")
    assert cu._gate(st, rep, item, act=True, close_running=True, opt_pid=None) is False
    assert calls == [] and items == []


# ------------------------------------------------------------------ cockpit/freshness.py

def _fresh_harness(monkeypatch, dates, latest, gate="PASS", items=(), publish="live = local", behind=None):
    live = {"latest": latest, "dates": dates, "finished": "2026-11-28T08:25:53+0800", "state": "ok"}
    qa = {"summary": {"gate": {"verdict": gate, "blocking_red": [] if gate == "PASS" else ["C20"]}}}
    monkeypatch.setattr(cu, "get_json", lambda url: qa if "qa_report" in url else live)
    monkeypatch.setattr(cu, "settled_session", lambda: "2026-11-27")
    monkeypatch.setattr(cu, "check", lambda act: {"verdict": "OK", "items": list(items), "publish": publish,
                                                  "behind": behind or {}, "bonds": "2026-11-27", "nation_days": 0.4})


def test_all_current_is_fresh(monkeypatch):
    _fresh_harness(monkeypatch, {"rotation": "2026-11-27", "fx": "2026-11-27"}, "2026-11-27")
    rep = fr.audit()
    assert rep["verdict"] == "FRESH" and rep["stranded"] == {}


def test_the_screenshot_case_is_stale(monkeypatch):
    items = [{"feed": "feeds", "status": "pending", "owner": "auto",
              "detail": "2 behind until the close job lands (close job running: pid 1 900 min): compute, macro_insights"}]
    _fresh_harness(monkeypatch, {"rotation": "2026-11-27", "compute": "2026-11-25", "macro_insights": "2026-11-26"},
                   "2026-11-27", gate="BLOCK", items=items,
                   behind={"compute": "2026-11-25", "macro_insights": "2026-11-26"})
    rep = fr.audit()
    assert rep["verdict"] == "STALE"
    assert set(rep["stranded"]) == {"compute", "macro_insights"}
    assert any("QA gate BLOCK" in p for p in rep["problems"])


def test_owned_pending_is_handled(monkeypatch):
    items = [{"feed": "options", "status": "pending", "owner": "auto",
              "detail": "oi 2026-11-26 — the watchdog takes it (Gateway OK)"}]
    _fresh_harness(monkeypatch, {"rotation": "2026-11-27", "oi": "2026-11-26"}, "2026-11-27", items=items,
                   behind={"oi": "2026-11-26"})
    assert fr.audit()["verdict"] == "HANDLED"


def test_holiday_label_reports_the_settled_trade_date(monkeypatch):
    """Thanksgiving: CME's one bar opening Wed 23:00 UTC is filed under Thu 11-26 but settles Fri 11-27."""
    import pandas as pd
    sys.path.insert(0, str(ROOT / "pipeline"))
    import engine_commodities_insights as E
    import market_calendar as mc
    monkeypatch.setattr(mc, "last_settled_us_session", lambda: pd.Timestamp("2026-11-27"))
    assert E._trade_day(pd.Timestamp("2026-11-26")) == pd.Timestamp("2026-11-27")
    assert E._trade_day(pd.Timestamp("2026-11-25")) == pd.Timestamp("2026-11-25")   # a normal session: unchanged
    monkeypatch.setattr(mc, "last_settled_us_session", lambda: pd.Timestamp("2026-11-25"))
    assert E._trade_day(pd.Timestamp("2026-11-26")) == pd.Timestamp("2026-11-26")   # Friday not settled: keep label


def test_unexplained_pending_is_stale(monkeypatch):
    items = [{"feed": "feeds", "status": "pending", "owner": "auto", "detail": "something new is pending"}]
    _fresh_harness(monkeypatch, {"rotation": "2026-11-27", "x": "2026-11-26"}, "2026-11-27", items=items,
                   behind={"x": "2026-11-26"})
    assert fr.audit()["verdict"] == "STALE"
