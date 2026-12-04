"""Pre-registered base-rate rules + the cross-face basetable (Macro insight layer).

Layout
  pipeline/baserates/__init__.py     this file: rule registry, rule ledger,
                                     basetable I/O, whole-table BH relabel.
  pipeline/baserates/<face>.py       one per face (fx, gauges, commodities,
                                     crypto), owned by that face's agent. Each
                                     defines
                                         RULES   = [rule(...), ...]   (frozen)
                                         def measure(ctx) -> {evidence_id: evidence}
                                     where ctx = {"today": date, "measured_at": iso}
                                     and each evidence comes from
                                     measure_rule(...) / insights_lib.make_evidence.
  pipeline/measure_macro_baserates.py (weekly runner; not built here) calls
                                     run_all() -> data/insights_basetable.json.

Pre-registration
  A rule is the dict built by rule(): id, face, text, params, target, horizon,
  metric, role, registered (date). Its rule_hash = sha1(canonical JSON) via
  insights_lib.rule_hash. The first hash seen for an id is written to the
  ledger (data/insights_rule_ledger.json). If the text/params of an id change
  later, check_rule() reports 'changed' and measure_rule() marks the evidence
  post_hoc=True -> PROVISIONAL at best. A genuinely new idea gets a NEW id
  (and is still post-hoc if its target/metric was picked after looking: pass
  post_hoc=True to rule()).

No network, no IBKR, no writes except the ledger and the basetable (both
atomic, both overridable for tests via the `path=` arguments).
"""
from __future__ import annotations

import datetime as _dt
import importlib
import json
import os
import sys
from pathlib import Path

_PIPE = Path(__file__).resolve().parents[1]
if str(_PIPE) not in sys.path:
    sys.path.insert(0, str(_PIPE))

import insights_lib as L  # noqa: E402

DATA = _PIPE.parent / "data"
LEDGER = DATA / "insights_rule_ledger.json"
BASETABLE = DATA / "insights_basetable.json"
FACES = ("fx", "gauges", "commodities", "crypto")
METRICS = ("mean_diff", "rate_diff", "sign_odds")
ROLES = ("test", "context")
RULE_KEYS = ("id", "face", "text", "params", "target", "horizon", "metric", "role", "registered", "post_hoc")


# ------------------------------------------------------------------ rules
def rule(id: str, face: str, text: str, params: dict, target: str, horizon: int,
         metric: str = "mean_diff", role: str = "test", registered: str | None = None,
         post_hoc: bool = False) -> dict:
    """Build (and validate) a pre-registered rule. `text` is the plain-English
    statement shown in the evidence drawer; `params` every number the rule
    uses (thresholds, lookbacks, lags, universe). Nothing tunable may live
    outside params, or the hash cannot catch a change."""
    if face not in FACES:
        raise ValueError(f"face {face!r} not in {FACES}")
    if metric not in METRICS:
        raise ValueError(f"metric {metric!r} not in {METRICS}")
    if role not in ROLES:
        raise ValueError(f"role {role!r} not in {ROLES}")
    if not id or not text or not isinstance(params, dict) or int(horizon) < 1:
        raise ValueError("rule needs id, text, params dict and horizon >= 1")
    return {"id": id, "face": face, "text": text, "params": params, "target": target,
            "horizon": int(horizon), "metric": metric, "role": role,
            "registered": registered or "2026-09-25", "post_hoc": bool(post_hoc)}


def _hash_body(r: dict) -> dict:
    """What the hash covers: everything but the registration date."""
    return {k: r[k] for k in RULE_KEYS if k in r and k != "registered"}


def hash_rule(r: dict) -> str:
    return L.rule_hash(_hash_body(r))


def _read_json(path: Path, default):
    try:
        return json.loads(Path(path).read_text())
    except Exception:
        return default


def _atomic_json(path: Path, obj) -> None:
    path = Path(path)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(obj, indent=1, sort_keys=True, default=str))
    os.replace(tmp, path)


def check_rule(r: dict, path: Path = LEDGER, record: bool = True) -> str:
    """'new' (first sighting; recorded), 'same' or 'changed' (hash differs from
    the first registration: the evidence becomes post-hoc)."""
    led = _read_json(path, {})
    h = hash_rule(r)
    cur = led.get(r["id"])
    if cur is None:
        if record:
            led[r["id"]] = {"hash": h, "first_seen": _dt.date.today().isoformat(), "face": r.get("face"),
                            "text": r.get("text")}
            _atomic_json(path, led)
        return "new"
    if cur["hash"] == h:
        return "same"
    if record and h not in cur.get("later_hashes", []):
        cur.setdefault("later_hashes", []).append(h)
        _atomic_json(path, led)
    return "changed"


def measure_rule(r: dict, y, cond, ledger: Path = LEDGER, **kw) -> dict:
    """insights_lib.make_evidence for a registered rule, with the rule's own
    horizon/metric/role/target and post_hoc forced on when the ledger says the
    rule changed after first registration. Extra kwargs (ref, strata, start,
    sign_ref, measured_at, block ...) pass through."""
    st = check_rule(r, ledger)
    ev = L.make_evidence(_hash_body(r) | {"text": r["text"]}, y, cond, r["horizon"], target=r.get("target"),
                         metric=r["metric"], role=r["role"], post_hoc=r.get("post_hoc", False) or st == "changed",
                         **kw)
    ev["rule_hash"] = hash_rule(r)
    ev["face"] = r["face"]
    ev["ledger"] = st
    return ev


# -------------------------------------------------------------- basetable
def assemble(evidence_by_face: dict, measured_at: str | None = None) -> dict:
    """Merge {face: {evidence_id: evidence}} into one basetable and apply the
    Benjamini-Hochberg q across EVERY entry of every face (relabels)."""
    allev = {}
    for face, evs in evidence_by_face.items():
        for k, e in (evs or {}).items():
            if k in allev:
                raise ValueError(f"duplicate evidence id {k!r} (ids must be globally unique; prefix with the face)")
            e = dict(e)
            e.setdefault("face", face)
            allev[k] = e
    L.apply_bh(allev)
    n_tests = sum(1 for e in allev.values() if e.get("q_bh") is not None)
    return {"schema": 1, "measured_at": measured_at or _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "n_tests_bh": n_tests, "q_max": L.Q_MAX,
            "evidence": {k: L.public_evidence(v) for k, v in sorted(allev.items())}}


def write_basetable(table: dict, path: Path = BASETABLE) -> Path:
    _atomic_json(path, table)
    return Path(path)


def read_basetable(path: Path = BASETABLE) -> dict:
    return _read_json(path, {"schema": 1, "measured_at": None, "evidence": {}})


def evidence_for(face: str, table: dict | None = None) -> dict:
    """{evidence_id: evidence} of one face from the (current) basetable."""
    t = table if table is not None else read_basetable()
    return {k: v for k, v in t.get("evidence", {}).items() if v.get("face") == face}


def basetable_age_days(path: Path = BASETABLE, today=None) -> float | None:
    t = read_basetable(path).get("measured_at")
    if not t:
        return None
    now = _dt.datetime.now(_dt.timezone.utc) if today is None else _dt.datetime.fromisoformat(str(today)).replace(tzinfo=_dt.timezone.utc)
    return (now - _dt.datetime.fromisoformat(t.replace("Z", "+00:00"))).total_seconds() / 86400


def run_all(faces=FACES, path: Path = BASETABLE, ctx: dict | None = None) -> dict:
    """Import pipeline/baserates/<face>.py for each face that exists, call its
    measure(ctx), BH across everything, write the basetable. A face module that
    fails is reported in table['errors'] and its PREVIOUS evidence is kept
    (flagged stale) so one broken face never empties the others."""
    ctx = dict(ctx or {})
    ctx.setdefault("measured_at", _dt.datetime.now(_dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    ctx.setdefault("today", _dt.date.today())
    prev = read_basetable(path)
    by_face, errors = {}, {}
    for f in faces:
        try:
            mod = importlib.import_module(f"baserates.{f}")
        except ModuleNotFoundError:
            continue
        try:
            by_face[f] = mod.measure(ctx)
        except Exception as e:  # keep last good evidence for this face
            errors[f] = f"{type(e).__name__}: {e}"[:300]
            old = {k: dict(v, stale=True) for k, v in prev.get("evidence", {}).items() if v.get("face") == f}
            by_face[f] = old
            print(f"WARN baserates.{f}: {errors[f]} (kept {len(old)} previous entries)")
    table = assemble(by_face, ctx["measured_at"])
    table["errors"] = errors
    write_basetable(table, path)
    return table
