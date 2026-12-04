#!/usr/bin/env python3
"""alerts.py — the platform's alerting engine (Wave 2, W2-1, built 2026-09-04).

WHY THIS EXISTS. COMPETITIVE_BENCHMARK.md found 9 of 10 benchmarked products
ship alerting; this platform shipped none. This is the engine, not the
switch — see the HARD SAFETY CONTRACT below before wiring it into anything.

======================================================================
HARD SAFETY CONTRACT — read this before changing sinks or CLI defaults
======================================================================
1. ONE channel may leave the machine: `ntfy`, chosen by the owner on
   2026-09-25 (ROADMAP_2026H2.md §9 decision 5; PLATFORM_BACKEND_STATE.md B1).
   It posts through cockpit/notify.py to the topic held in the git-ignored
   .env. Telegram and email stay INERT stubs that always raise; no other
   network-capable code exists in this file. See "EXTERNAL SINKS".
2. CLI sinks: `file` (local JSONL append, the default), `stdout` (local
   process output), `macos` (a local Notification Center banner via
   `osascript`) and `ntfy` (one grouped phone push per run; it writes the
   full local `file` record first). See "SINKS" below.
3. PRIVACY (ntfy): alerts about a paper-book-only symbol (in paper.json but
   on no dashboard watchlist) are dropped from the push — the paper book
   never leaves the Mac — and a push carries rule, symbol and evidence only,
   never position sizes or P&L.
4. --dry-run is the default. Nothing is written or delivered unless the
   caller passes --commit. The rule set can be added to freely (item 6
   below) without touching this contract.
5. Wired into run_close_refresh.sh's tail as `--commit --sink ntfy`
   (owner-approved 2026-09-25). Every other caller stays opt-in.

======================================================================
THE CROSSING ENGINE — generalises build_home.py's own diff
======================================================================
pipeline/build_home.py already computes a `sets` + `diff` block every build
(see its "---------- diff vs the previous build ----------" section):
`sset()` snapshots today's membership of a handful of shortlists, `delta()`
compares that snapshot to the one carried inside the previous home.json, and
returns what entered/left. That pattern is generalised here into
`entered_since()` (below) and applied to every rule family instead of six
hard-coded keys, with the snapshot persisted independently in
data/alerts_state.json (home.json rotates itself out on every build, which
is fine for a diff chip but not for a durable "have I already alerted on
this" ledger).

THE RULE: an alert fires only on a CROSSING — a member key absent from the
rule's last persisted snapshot and present now. A condition that is still
true on every run never re-fires; that is the entire point (a daily
re-alert on an unchanged condition is how alerting becomes noise people
ignore). Each rule chooses its own key GRAIN:
  * "daily"  — the key includes the source envelope's as_of/print date
               (gap, highs&lows, macro prints). These conditions are
               recomputed from scratch every session, so a genuinely NEW
               day's occurrence must re-key even if yesterday's was never
               cleared from state by an intervening run.
  * "state"  — the key is the bare member id, no date (buy-ready list
               membership, a QA check's pass/fail, a dataset's fresh/stale
               flag). These are multi-day designations; the whole point is
               to fire once on ENTRY and stay silent for as long as the
               designation holds.
See the RULES table's `grain` field for which each rule uses, and the
per-rule evaluator for the exact key.

TRANSITIONS (rules 8-13, lane F1b, 2026-10-16). Some rules compare today's
READING with the previous one (a short-interest decile, a reverse-DCF read, a
breadth state, a list membership), not just today's membership. They keep one
baseline key per subject that carries the reading itself ('SYM|decile|
si_date', 'SYM|side|verdict|pending|hurdle|as_of', ...), so the persisted set
above doubles as per-name memory and nothing else is stored. Two engine hooks
serve them: evaluate() puts the loaded state on ctx['_state'] (read-only;
prev_keys() / prev_fields() read it), and a member flagged silent=True is
persisted but never fired. Silent covers first sight of a name (nothing to
compare with, so a new rule's first run only seeds its baseline), an
unchanged reading, a reading held until a new session or FINRA settlement,
and a baseline carried through a night its source was missing (a gap never
reads as a crossing).

======================================================================
STATE — data/alerts_state.json
======================================================================
{"version": 1, "updated_at": "<iso>", "rules": {"<rule_id>": {"set": [...
persisted member keys as of the last --commit run...], "checked_at": "<iso>"}}}
Written ONLY on --commit (never in --dry-run, so a preview run can never
consume a real crossing). Rewritten atomically (tmp + os.replace, matching
every other engine in this pipeline). Running twice in a row with unchanged
source data and the same state file fires zero new alerts the second time —
that is the idempotency the deliverable asks to be proven, not a side effect.

======================================================================
RULES — see the RULES table directly below the imports. Grounded in
ROADMAP_2026H2.md §5 (the validated-edge ledger) and SIGNALS_ASSESSMENT.md:
  1. gap_reversal_watchlist       — the one measured-positive gap band
                                     (+1.14pp/10d vs SPY, discovery sample)
                                     on a name you follow or hold.
  2. highlow_snapback_candidate   — edge-lab CANDIDATE snapback (+6.2pp,
                                     p=0.018, pre-registered but NOT yet
                                     validated OOS — kept low severity).
  3. highlow_ath_low_confirmed    — edge-lab CONFIRMED NEGATIVE (-11.3pp,
                                     p<0.001, BH-survives) — the platform's
                                     single cleanest re-tested result.
  4. value_buy_ready_cross        — a name enters Value_Core_BuyReady on
                                     the Capital face (ROIC-WACC + hurdle).
  5. macro_threshold_move         — a market's 10Y yield or CPI YoY moves
                                     beyond threshold since its last print.
  6. freshness_stale              — a dataset falls stale beyond its own
                                     cadence tier (qa_checks.py C4, reused
                                     verbatim rather than re-derived).
  7. qa_red                       — any OTHER qa_checks.py RED (C4 has its
                                     own rule above so nothing double-fires
                                     on the same root cause).
  8. si_decile_10_enter           — a followed name entered short-interest
                                     decile 10 at a NEW FINRA settlement
                                     (D10-D1 -1.19pp / 21 sessions, t -11.2).
  9. si_decile_10_exit            — the mirror: it left decile 10 (info).
 10. hurdle_cross                 — Req g crossed the name's own trailing
                                     revenue CAGR (Hurdle sign, 1pp band) or
                                     the Capital verdict changed (held two
                                     readings). Descriptive, never a forecast.
 11. earnings_within_5            — a followed name reports within 5 sessions
                                     (once per report; estimated dates say so).
 12. breadth_state_flip           — the Risk gauges Breadth (two-sided) row
                                     changed state (held two readings).
 13. watchlist_tier_cross         — a name joined or left WL_15 / WL_16 (a
                                     plain WL_15 arrival stays rule 4's).
Add a rule by writing one ev_*(ctx) function and one RULES row. Nothing in
"THE ENGINE" below needs to change (rules 8-13 use its two TRANSITIONS hooks).

======================================================================
CLI
======================================================================
  python3 pipeline/alerts.py                        # dry run, all rules
  python3 pipeline/alerts.py --rules gap_reversal_watchlist,qa_red
  python3 pipeline/alerts.py --since 2026-08-25      # filter by evidence date
  python3 pipeline/alerts.py --commit --sink file    # persist + deliver
  python3 pipeline/alerts.py --list-rules
  python3 pipeline/alerts.py --state /tmp/x.json --out /tmp/x.jsonl  # test paths
"""
import argparse
import json
import os
import re
import subprocess
import sys
import datetime as dt

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import build_home as bh          # noqa: E402 — reuse MARKET/SUFFIX lookups, LEVEL_LABEL, num(), load()

STATE_DEFAULT = os.path.join(ROOT, 'data', 'alerts_state.json')
JSONL_DEFAULT = os.path.join(ROOT, 'data', 'alerts.jsonl')
LIQ = 50_000_000.0               # same $50M/day gate as every tab (build_home.LIQ)
SEVERITIES = ('critical', 'warning', 'info')

# Small, tunable, declarative — not buried in the engine. bp/pp are already
# the units qa's own country_macro.json series_meta reports (chg_unit).
MACRO_MOVE_RULES = [
    dict(field='c_10Y', chg_field='c_10Y_chg', asof_field='c_10Y_asof',
         unit='bp', threshold=15.0, label='10Y yield'),
    dict(field='cpi_yy', chg_field='cpi_yy_chg', asof_field='cpi_yy_asof',
         unit='pp', threshold=0.30, label='CPI YoY'),
]

# ============================================================================
# THE RULE TABLE — add a rule by writing one ev_*(ctx) function further down
# and one row here (id must match a key in EVALUATORS, wired after the
# functions are defined). Nothing under "THE ENGINE" needs to change.
# ============================================================================
RULES = [
    dict(id='gap_reversal_watchlist', grain='daily', severity='warning',
         label='Gap-down reversal band on a followed/starred name',
         note="gap.json bucket=='reversal' intersected with the watchlist+paper-book union; "
              "the one gap band with a measured (discovery-sample, OOS-pending) positive edge."),
    dict(id='highlow_snapback_candidate', grain='daily', severity='info',
         label='Highs & Lows snapback CANDIDATE (a low tested from below)',
         note="edge-lab pre-registered CANDIDATE, +6.2pp p=0.018 — positive but explicitly not a "
              "validated edge yet (null in the true 2000-15 pre-sample); kept low severity on purpose."),
    dict(id='highlow_ath_low_confirmed', grain='daily', severity='warning',
         label='Highs & Lows CONFIRMED avoid/short filter (an all-time low tested from above)',
         note="edge-lab CONFIRMED NEGATIVE, -11.3pp p<0.001, survives Benjamini-Hochberg — the "
              "platform's single cleanest re-tested result. A stay-out flag, never a buy signal."),
    dict(id='value_buy_ready_cross', grain='state', severity='info',
         label='Value name crosses into buy-ready on the Capital face',
         note="watchlists.json Value_Core_BuyReady membership; STATE grain (bare symbol key, no "
              "date) since buy-ready is a multi-day designation, not a daily event."),
    dict(id='macro_threshold_move', grain='daily', severity='warning',
         label="A market's 10Y yield or CPI YoY moved beyond threshold",
         note="country_macro.json per-market '1D' change vs MACRO_MOVE_RULES thresholds above "
              "(15bp yield, 0.30pp CPI). CPI's chg_kind is 'prior_print' so it sits flat between "
              "releases and only crosses when a new print actually lands."),
    dict(id='freshness_stale', grain='state', severity='warning',
         label='A dataset falls stale beyond its own expected cadence',
         note="qa_checks.py C4 RED rows only (dataset as_of vs the run banner, already cadence-"
              "tiered daily/event/weekly there) — reused verbatim rather than re-deriving trading-"
              "day math a second time."),
    dict(id='qa_red', grain='state', severity='critical',
         label='A qa_checks.py check is newly RED (any check other than C4)',
         note="qa_report.json severity=='RED' and id!='C4' (C4 has its own rule above so the two "
              "never double-fire on the same root cause). RED is qa_checks' own top severity tier."),
    # ---- rules 8-13 (lane F1b, 2026-10-16): TRANSITION rules — see "TRANSITIONS" above. Labels stay
    # <= 24 chars so the in-app feed's rule chip (export_alerts.short_for) shows them whole.
    dict(id='si_decile_10_enter', grain='state', severity='warning',
         label='Entered SI decile 10',
         note="rotation.json si_decile (US, FINRA days-to-cover decile, 10 = most days to cover) on a "
              "followed/starred name: 10 at the newest settlement, below 10 at the previous one. Fires "
              "only when si_date ADVANCED - between settlements the decile drifts with the daily ADV20. "
              "Measured: D10-D1 = -1.19pp of 21-session alpha vs SPY, t -11.16, 2021-26 (facts "
              "si_dtc_decile_underperformance; SHORT_INTEREST_ASSESSMENT.md)."),
    dict(id='si_decile_10_exit', grain='state', severity='info',
         label='Left SI decile 10',
         note="The mirror of si_decile_10_enter: decile 10 at the previous settlement, below 10 at the "
              "newest (si_date advanced). Same baseline shape, kept separately per rule."),
    dict(id='hurdle_cross', grain='state', severity='info',
         label='Reverse-DCF read changed',
         note="valuation.json (Markets > Capital) on a followed name, session to session: Hurdle (Req g "
              "minus the name's own trailing revenue CAGR) changed sign beyond a 1pp band, or the verdict "
              "(vdict) changed and held two readings. DESCRIPTIVE: the Capital columns failed their "
              "forward test (2026-09-04), so this says what the price asks, never what comes next."),
    dict(id='earnings_within_5', grain='state', severity='info',
         label='Earnings in ≤5 sessions',
         note="rotation.json days_to_earnings (CALENDAR days from the tape's as_of) gives the report "
              "date; fires once per report when it is 1-5 weekday sessions out. 'est.' marks earn_est, "
              "the last-report + 13 weeks stand-in for a date TradingView skipped."),
    dict(id='breadth_state_flip', grain='state', severity='warning',
         label='Breadth gauge flipped',
         note="macro.json Risk gauges row cls 'Breadth' / S5FI: its state (oversold / neutral / euphoria, "
              "as engine_macro.breadth_state() sets it) changed and held two readings. Facts registry "
              "vf_breadth_two_sided_rule."),
    dict(id='watchlist_tier_cross', grain='state', severity='info',
         label='WL_15/16 tier crossing',
         note="watchlists.json Value_Core_BuyReady (WL_15) / Value_Watch_CrashList (WL_16): a name joined "
              "or left either list. A plain WL_15 arrival is value_buy_ready_cross's alert and stays "
              "silent here; a WL_16 -> WL_15 promotion fires in both (the crossing vs the arrival)."),
]


# ---------------------------------------------------------------- generic helpers

def now_iso():
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds')


def f1(v, signed=False, d=1):
    """None-safe numeric format for evidence strings — never let a missing
    field raise inside an f-string."""
    if not isinstance(v, (int, float)) or isinstance(v, bool):
        return 'n/a'
    return f'{v:+.{d}f}' if signed else f'{v:.{d}f}'


def load_json(path):
    try:
        with open(path) as f:
            return json.load(f)
    except Exception:
        return None


def save_json_atomic(path, obj):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(obj, f, indent=1, sort_keys=True)
    os.replace(tmp, path)


def load_state(path):
    s = load_json(path)
    if not isinstance(s, dict) or 'rules' not in s:
        return {'version': 1, 'rules': {}}
    return s


def save_state(path, state):
    state['updated_at'] = now_iso()
    save_json_atomic(path, state)


def entered_since(rule_id, members, state):
    """The generalised form of build_home.py's `delta()` — see the module
    docstring's "THE CROSSING ENGINE" section. `members` is TODAY's full
    {key: item} for one rule; diff it against the keys persisted for this
    rule_id on the last --commit and return only what is newly present.
    Read-only over `state` — the caller decides whether to persist
    `members`'s keys as the next baseline (skipped entirely in --dry-run)."""
    prev = set((state.get('rules', {}).get(rule_id) or {}).get('set') or [])
    cur = set(members.keys())
    return sorted(cur - prev)


def market_of(ctx, sym):
    m = ctx['mkt_of'].get(sym)
    if m:
        return m
    for suf, mk in bh.SUFFIX_MKT.items():
        if sym.endswith(suf):
            return mk
    return 'US'


# ---------------------------------------------------------------- transition helpers (rules 8-13)
# See "TRANSITIONS" in the module docstring. These read the baseline evaluate()
# puts on ctx['_state'] and never write it; a member an evaluator flags
# silent=True is persisted as baseline but never fired.

EVIDENCE_MAX = 240                 # rules 8-13 keep evidence within the feed's own cap (export_alerts.py)


def prev_keys(ctx, rule_id):
    """This rule's member keys as of its last --commit ([] before the first)."""
    st = ctx.get('_state') or {}
    return list(((st.get('rules') or {}).get(rule_id) or {}).get('set') or [])


def prev_fields(ctx, rule_id, n):
    """{subject: [f1..fn]} from baseline keys shaped 'subject|f1|...|fn'. A key of any other
    shape (an event key, an older format) is ignored, so it reads as first sight."""
    out = {}
    for k in prev_keys(ctx, rule_id):
        parts = str(k).split('|')
        if len(parts) == n + 1 and parts[0]:
            out[parts[0]] = parts[1:]
    return out


def held(subject, fields):
    """(key, item) re-persisting a subject's previous baseline key unchanged, silently."""
    return '|'.join([subject] + list(fields)), {'silent': True}


def rot_row(ctx, sym):
    """rotation.json row for a symbol (index built once per context)."""
    rot = ctx.get('rot') or {}
    cache = ctx.get('_rot_by_sym')
    if cache is None or cache[0] is not rot:
        cache = ctx['_rot_by_sym'] = (rot, {r.get('symbol'): r for r in rot.get('rows') or []
                                            if isinstance(r, dict) and r.get('symbol')})
    return cache[1].get(sym)


def dnum(v):
    """bh.num() that also refuses booleans (a JSON true is not a measurement)."""
    return None if isinstance(v, bool) else bh.num(v)


def fit(text, limit=EVIDENCE_MAX):
    """Whitespace-collapsed evidence of at most `limit` chars: the last full sentence that fits,
    else a word-boundary cut plus an ellipsis. Rules 8-13 are written to fit; this is the guard."""
    s = ' '.join(str(text).split())
    if len(s) <= limit:
        return s
    cut = s.rfind('. ', 0, limit)
    if cut >= 80:
        return s[:cut + 1]
    cut = s.rfind(' ', 0, limit - 1)
    return s[:cut if cut >= 80 else limit - 1].rstrip(' ,;:-(') + '…'


# ---------------------------------------------------------------- context (load once)

def build_context():
    rot = bh.load('rotation.json', required=True)
    gap = bh.load('gap.json')
    hl = bh.load('highlow.json')
    val = bh.load('valuation.json')
    wl = bh.load('watchlists.json')
    paper = bh.load('paper.json')
    cm = bh.load('country_macro.json')
    qa = bh.load('qa_report.json')
    mac = bh.load('macro.json')        # Risk gauges board (breadth_state_flip)

    liq_of, mkt_of = {}, {}
    for r in rot.get('rows') or []:
        s = r.get('symbol')
        if not s:
            continue
        liq_of[s] = bh.num(r.get('avg_val20'))
        mkt_of[s] = bh.MKT_OF_ROT.get(r.get('region'), r.get('region'))

    def liquid(row):
        v = bh.num(row.get('avg_val20'))
        if v is None:
            v = liq_of.get(row.get('symbol'))
        return v is None or v >= LIQ

    # "followed" = union of every dashboard watchlist (the synced TradingView
    # WL_00-16 lists incl. the value sleeve) and every currently-open paper
    # position (this app's own definition of "starred" — see app.js:550-577,
    # the star IS the paper-trade action, not a separate flag).
    followed = set()
    for lst in ((wl or {}).get('lists') or {}).values():
        followed.update(lst)
    for r in (paper or {}).get('rows') or []:
        if r.get('symbol'):
            followed.add(r['symbol'])

    return dict(rot=rot, gap=gap, highlow=hl, valuation=val, watchlists=wl, paper=paper,
                country_macro=cm, qa_report=qa, liquid=liquid, mkt_of=mkt_of, followed=followed,
                macro=mac)


# ---------------------------------------------------------------- rule evaluators
# Each returns {member_key: item_dict}. item_dict should carry an 'as_of'
# (used by --since) and an 'evidence' one-liner naming the actual number.

def ev_gap_reversal_watchlist(ctx):
    gap = ctx['gap']
    out = {}
    if not gap:
        return out
    as_of = gap.get('as_of')
    for r in gap.get('rows') or []:
        if r.get('bucket') != 'reversal':
            continue
        sym = r.get('symbol')
        if not sym or sym not in ctx['followed']:
            continue
        out[f'{sym}|{as_of}'] = {
            'symbol': sym, 'name': r.get('name'), 'market': 'US', 'as_of': as_of,
            'evidence': (
                f"{sym} gapped {f1(r.get('gap'), True)}% ({f1(r.get('gap_atr'))} ATR) into the REVERSAL "
                f"band on a followed/starred name, {'above' if r.get('above200') else 'below'} its 200-DMA "
                f"with 6m RS {f1(r.get('rs_6m'), d=0)} — the platform's one measured-positive gap band "
                f"(+1.14pp of 10-session alpha vs SPY, n=8,642, ±0.44, 2018-26 discovery sample; OOS "
                f"re-test pending in edge-lab — a strong candidate, not yet a validated edge)."
            ),
        }
    return out


def ev_highlow_snapback_candidate(ctx):
    hl = ctx['highlow']
    out = {}
    if not hl:
        return out
    as_of = hl.get('as_of')
    for r in hl.get('rows') or []:
        lt = str(r.get('level_type') or '')
        if not lt.endswith('_low') or r.get('approach') != 'below':
            continue
        sym = r.get('symbol')
        if not sym or sym not in ctx['followed'] or not ctx['liquid'](r):
            continue
        out[f'{sym}|{lt}|{as_of}'] = {
            'symbol': sym, 'name': r.get('name'), 'market': market_of(ctx, sym), 'as_of': as_of,
            'level_type': lt,
            'evidence': (
                f"{sym} — its {bh.LEVEL_LABEL.get(lt, lt)} approached from BELOW (a snapback setup) on a "
                f"followed/starred name. edge-lab CANDIDATE: pooled +6.2pp vs matched controls over 10 "
                f"sessions (2021-26 window, p=0.018, pre-registered) — but the true pre-sample 2000-15 era "
                f"is null (+1.5pp, p=0.43) and the test window overlaps its own discovery data. Worth a "
                f"look; do not size a position off this number."
            ),
        }
    return out


def ev_highlow_ath_low_confirmed(ctx):
    hl = ctx['highlow']
    out = {}
    if not hl:
        return out
    as_of = hl.get('as_of')
    for r in hl.get('rows') or []:
        if r.get('level_type') != 'ath_low' or r.get('approach') != 'above':
            continue
        sym = r.get('symbol')
        if not sym or sym not in ctx['followed'] or not ctx['liquid'](r):
            continue
        out[f'{sym}|ath_low|{as_of}'] = {
            'symbol': sym, 'name': r.get('name'), 'market': market_of(ctx, sym), 'as_of': as_of,
            'evidence': (
                f"{sym} is sliding toward an ALL-TIME LOW from ABOVE on a followed/starred name — "
                f"edge-lab CONFIRMED NEGATIVE: -11.3pp out of sample (p<0.001, survives Benjamini-"
                f"Hochberg) — the platform's single cleanest re-tested result. A reason to stay out or "
                f"tighten risk, never an entry signal."
            ),
        }
    return out


def ev_value_buy_ready_cross(ctx):
    wl = ctx['watchlists']
    out = {}
    lst = ((wl or {}).get('lists') or {}).get('Value_Core_BuyReady') or []
    vrows = (ctx['valuation'] or {}).get('rows') or {}
    as_of = (wl or {}).get('as_of')
    for sym in lst:
        v = vrows.get(sym) or {}
        hurdle, spread = v.get('hurdle'), v.get('roic_spread')
        out[sym] = {
            'symbol': sym, 'market': v.get('market') or market_of(ctx, sym), 'as_of': as_of,
            'hurdle': hurdle, 'roic_spread': spread,
            'evidence': (
                f"{sym} entered Value_Core_BuyReady on the Capital face — ROIC-WACC {f1(spread, True, 0)}pp "
                f"({'earns' if isinstance(spread, (int, float)) and spread > 0 else 'below'} its cost of "
                f"capital), hurdle {f1(hurdle, True, 0)}pp (reverse-DCF growth the price already assumes; "
                f"negative = the price already accepts a slowdown)."
            ),
        }
    return out


def ev_macro_threshold_move(ctx):
    cm = ctx['country_macro']
    out = {}
    if not cm:
        return out
    for mid, m in (cm.get('markets') or {}).items():
        for spec in MACRO_MOVE_RULES:
            chg = (m.get(spec['chg_field']) or {}).get('1D')
            asof = m.get(spec['asof_field'])
            if not isinstance(chg, (int, float)) or asof is None or abs(chg) < spec['threshold']:
                continue
            level = m.get(spec['field'])
            out[f"{mid}|{spec['field']}|{asof}"] = {
                'market': mid, 'metric': spec['label'], 'level': level, 'chg_1d': chg, 'as_of': asof,
                'evidence': (
                    f"{mid} {spec['label']} moved {chg:+.2f}{spec['unit']} vs its prior print/session "
                    f"(now {f1(level, d=2)}) — beyond the {spec['threshold']:g}{spec['unit']} alert threshold."
                ),
            }
    return out


def ev_freshness_stale(ctx):
    qa = ctx['qa_report']
    out = {}
    if not qa:
        return out
    for c in qa.get('checks') or []:
        if c.get('id') != 'C4' or c.get('severity') != 'RED':
            continue
        ds, mkt = c.get('dataset'), c.get('market')
        out[f"{ds}|{mkt or '-'}"] = {
            'dataset': ds, 'market': mkt, 'as_of': qa.get('as_of'),
            'evidence': f'{ds} is stale beyond its expected cadence — {c.get("verdict")}',
        }
    return out


def ev_qa_red(ctx):
    qa = ctx['qa_report']
    out = {}
    if not qa:
        return out
    for c in qa.get('checks') or []:
        if c.get('severity') != 'RED' or c.get('id') == 'C4' or c.get('dataset') == '(summary)':
            continue
        cid, ds, mkt = c.get('id'), c.get('dataset'), c.get('market')
        out[f"{cid}|{ds}|{mkt or '-'}"] = {
            'check_id': cid, 'dataset': ds, 'market': mkt, 'as_of': qa.get('as_of'),
            'evidence': f'qa_checks {cid} RED on {ds}' + (f' ({mkt})' if mkt else '') + f' — {c.get("verdict")}',
        }
    return out


# ---------------------------------------------------------------- transition rules (8-13, lane F1b)
# Each evaluator below compares today's reading with its own last baseline
# (see "TRANSITIONS" in the module docstring) and returns every subject it
# tracks: the ones that crossed carry 'evidence', the rest are silent=True.

SI_TOP = 10                        # rotation.json si_decile: 1..10, 10 = most days to cover (si_join.py)
HURDLE_BAND = 1.0                  # pp of hysteresis around Hurdle = 0 (ev_hurdle_cross)
EARN_SESSIONS = 5                  # "reports within 5 sessions"
EARN_SAME_EVENT_DAYS = 10          # a report date that moves by <= 10 calendar days is the same report
BREADTH_STATES = ('oversold', 'neutral', 'euphoria')   # engine_macro.breadth_state()
TIER_LISTS = (('WL_15', 'Value_Core_BuyReady', 'buy-ready'),
              ('WL_16', 'Value_Watch_CrashList', 'crash list'))
VDICT_LABEL = {'demanding': 'Demanding', 'terminal_bet': 'Terminal', 'priced_low': 'Priced low',
               'burns_capital': 'Burns capital', 'credit_warn': 'Credit', 'none': 'no flag'}


def _fnum(s):
    try:
        return float(s)
    except (TypeError, ValueError):
        return None


def _si_decile(v):
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return v if isinstance(v, int) and not isinstance(v, bool) and 1 <= v <= SI_TOP else None


def _si_rule(ctx, rule_id, want):
    """Shared body of si_decile_10_enter (want='enter') and si_decile_10_exit (want='exit').
    Baseline 'SYM|decile|si_date' per followed name with a FINRA reading (US only). si_dtc divides
    by a DAILY ADV20, so the decile drifts between settlements: a reading is frozen at the first
    sighting of its settlement and a crossing counts only when si_date ADVANCED."""
    rot = ctx.get('rot') or {}
    as_of = rot.get('as_of')
    cuts = (rot.get('si_deciles') or {}).get('cuts') or []
    cut10 = dnum(cuts[-1]) if len(cuts) == SI_TOP - 1 else None
    prev = prev_fields(ctx, rule_id, 2)
    out = {}
    for sym in sorted(ctx['followed']):
        p = prev.get(sym)
        r = rot_row(ctx, sym) or {}
        dec, day = _si_decile(r.get('si_decile')), r.get('si_date')
        if dec is None or not isinstance(day, str) or not day or (p and p[1] >= day):
            if p:                          # no reading tonight, or the same settlement: hold the last one
                k, it = held(sym, p)
                out[k] = it
            continue
        pdec = _si_decile(int(p[0])) if p and p[0].isdigit() else None
        item = {'symbol': sym, 'name': r.get('name'), 'market': market_of(ctx, sym), 'as_of': as_of,
                'si_date': day, 'si_decile': dec, 'si_dtc': r.get('si_dtc'), 'si_pct': r.get('si_pct')}
        short_pct = f", {f1(dnum(r.get('si_pct')))}% of shares short" if dnum(r.get('si_pct')) is not None else ''
        if want == 'enter' and pdec is not None and pdec != SI_TOP and dec == SI_TOP:
            item.update(prev_decile=pdec, prev_si_date=p[1], evidence=fit(
                f"{sym} entered short-interest decile 10 at the {day} FINRA settlement (decile {pdec} at "
                f"{p[1]}): {f1(r.get('si_dtc'))} days to cover{short_pct}. "
                f"Measured 2021-26: decile 10 trailed decile 1 by 1.19pp of 21-session alpha vs SPY, t -11.2."))
        elif want == 'exit' and pdec == SI_TOP and dec != SI_TOP:
            item.update(event='exit', prev_decile=pdec, prev_si_date=p[1], evidence=fit(
                f"{sym} left short-interest decile 10 at the {day} FINRA settlement: decile {dec} now, "
                f"{f1(r.get('si_dtc'))} days to cover (decile 10 starts above {f1(cut10)}){short_pct}; "
                f"it was decile 10 at {p[1]}."))
        else:
            item['silent'] = True
        out[f'{sym}|{dec}|{day}'] = item
    return out


def ev_si_decile_10_enter(ctx):
    return _si_rule(ctx, 'si_decile_10_enter', 'enter')


def ev_si_decile_10_exit(ctx):
    return _si_rule(ctx, 'si_decile_10_exit', 'exit')


def ev_hurdle_cross(ctx):
    """A followed name's reverse-DCF read crossed a line between sessions (valuation.json, the
    Capital face). Two lines, one alert per name per session:
      * Req g vs the name's own trailing revenue CAGR, i.e. Hurdle (= Req g minus that CAGR)
        changing sign: + = the price needs growth to ACCELERATE, - = it already accepts a
        slowdown. 1pp hysteresis: measured on the followed names 2026-08-22..10-15, plain sign
        flips 122 in 41 sessions, 57 with the band (0-2 a session outside the engine's build days).
      * the Capital verdict (vdict) changing, once the new verdict has held two readings: on the
        proxy implied_g vs the market's terminal bar, 13 of 52 crossings in 37 sessions reversed
        the next session.
    Baseline 'SYM|side|verdict|pending verdict|hurdle|as_of'; one reading per valuation as_of."""
    rid = 'hurdle_cross'
    val = ctx.get('valuation') or {}
    rows = val.get('rows') if isinstance(val.get('rows'), dict) else {}
    as_of = val.get('as_of')
    prev = prev_fields(ctx, rid, 5)
    out = {}
    for sym in sorted(ctx['followed']):
        p = prev.get(sym)
        v = rows.get(sym) or {}
        h, rq, vd = dnum(v.get('hurdle')), dnum(v.get('req_cagr')), v.get('vdict')
        vd = vd if isinstance(vd, str) and vd else None
        if not isinstance(as_of, str) or (h is None and vd is None) or (p and p[4] >= as_of):
            if p:                          # no read tonight, or this session already read: hold it
                k, it = held(sym, p)
                out[k] = it
            continue
        vd = vd or 'none'
        pside = p[0] if p else ''
        if h is None:
            side = pside or 'na'
        elif h > HURDLE_BAND:
            side = 'acc'
        elif h < -HURDLE_BAND:
            side = 'slow'
        else:                              # inside the band: keep the side it was on
            side = pside if pside in ('acc', 'slow') else ('acc' if h > 0 else 'slow')
        crossed = pside in ('acc', 'slow') and side in ('acc', 'slow') and side != pside
        vconf, vpend, vchange = (p[1], p[2], None) if p else (vd, '', None)
        if p:
            if vd == vconf:
                vpend = ''
            elif vd == vpend:
                vchange, vconf, vpend = (vconf, vd), vd, ''
            else:
                vpend = vd
        trail = rq - h if rq is not None and h is not None else None
        ph = _fnum(p[3]) if p else None
        r = rot_row(ctx, sym) or {}
        item = {'symbol': sym, 'name': r.get('name'), 'market': v.get('market') or market_of(ctx, sym),
                'as_of': as_of, 'req_cagr': rq, 'hurdle': h, 'trailing_cagr': trail,
                'hurdle_basis': v.get('hurdle_basis'), 'vdict': vd}
        if crossed or vchange:
            basis = v.get('hurdle_basis') or '5y'
            parts = []
            if crossed:
                parts.append(f"Req g {f1(rq)}% crossed {'above' if side == 'acc' else 'below'} its trailing "
                             f"{basis} revenue CAGR {f1(trail)}% (Hurdle {f1(h, True)}pp, was "
                             f"{f1(ph, True) + 'pp' if ph is not None else 'n/a'} on {p[4]})")
            else:
                parts.append(f"Req g {f1(rq)}% vs trailing {basis} revenue CAGR {f1(trail)}% "
                             f"(Hurdle {f1(h, True)}pp)")
            if vchange:
                parts.append(f"Capital read {VDICT_LABEL.get(vchange[0], vchange[0])} -> "
                             f"{VDICT_LABEL.get(vchange[1], vchange[1])}, held since {p[4]}")
            tail = ''
            if crossed:
                tail = (' - the price now needs growth to accelerate' if side == 'acc'
                        else ' - the price now accepts a slowdown')
            item.update(event='cross', prev_hurdle=ph, prev_as_of=p[4],
                        evidence=fit(f"{sym} on {as_of}: " + '; '.join(parts) + tail
                                     + '. Descriptive, not a forecast.'))
        else:
            item['silent'] = True
        out[f"{sym}|{side}|{vconf}|{vpend}|{'' if h is None else f'{h:+.1f}'}|{as_of}"] = item
    return out


def sessions_between(a, b):
    """Weekday sessions after day `a` up to and including day `b` (exchange holidays are not
    subtracted, so a holiday week reads one session long)."""
    n, d = 0, a
    while d < b:
        d += dt.timedelta(days=1)
        if d.weekday() < 5:
            n += 1
    return n


def ev_earnings_within_5(ctx):
    """A followed name reports within 5 sessions. rotation.json days_to_earnings counts CALENDAR
    days from the tape's as_of (common.days_to_earnings), so the report date is as_of + that and
    the session count is the weekdays in between. One alert per report: key 'SYM|report date';
    a date that moves by <= 10 days (an estimate replaced, a reschedule) re-keys silently, and an
    alerted report stays in the baseline until its day has passed."""
    rid = 'earnings_within_5'
    rot = ctx.get('rot') or {}
    prev = prev_fields(ctx, rid, 1)
    try:
        as_of = dt.date.fromisoformat(str(rot.get('as_of'))[:10])
    except ValueError:
        return dict(held(s, p) for s, p in prev.items())
    out = {}
    for sym in sorted(ctx['followed']):
        p = prev.get(sym)
        try:
            pdate = dt.date.fromisoformat(p[0]) if p else None
        except ValueError:
            pdate = None
        r = rot_row(ctx, sym) or {}
        dte = dnum(r.get('days_to_earnings'))
        edate = as_of + dt.timedelta(days=int(dte)) if dte is not None and 0 <= dte <= 14 else None
        n = sessions_between(as_of, edate) if edate else 0
        if not 1 <= n <= EARN_SESSIONS:
            if pdate and pdate > as_of:    # an alerted report still ahead (date pushed out, data gap): hold it
                k, it = held(sym, p)
                out[k] = it
            continue
        est = bool(r.get('earn_est'))
        item = {'symbol': sym, 'name': r.get('name'), 'market': market_of(ctx, sym),
                'as_of': as_of.isoformat(), 'report_date': edate.isoformat(), 'sessions': n,
                'estimated': est}
        if pdate and pdate != edate and abs((edate - pdate).days) <= EARN_SAME_EVENT_DAYS:
            item['silent'] = True          # the same report with a moved date: already alerted
        else:
            item['evidence'] = fit(
                f"{sym} reports {edate.strftime('%a')} {edate.isoformat()}"
                f"{' (est.: last report + 13 weeks)' if est else ''}, {n} session{'' if n == 1 else 's'} "
                f"after the {as_of.isoformat()} close. Typical day: ATR {f1(r.get('atr_pct'))}% of price; "
                f"1M {f1(r.get('r_1m'), True)}%.")
        out[f'{sym}|{edate.isoformat()}'] = item
    return out


def ev_breadth_state_flip(ctx):
    """The Risk gauges' Breadth (two-sided) row (macro.json cls 'Breadth', symbol S5FI) changed
    state. engine_macro.breadth_state() decides the state; this rule only watches it. A flip
    fires once the new state has held two readings: measured on 5,002 S5FI sessions (2006-26),
    230 raw flips (11.6 a year) become 126 (6.4 a year), the rest reversed the next session.
    Baseline 'S5FI|state|pending state|value|asof'; one reading per row asof."""
    rid = 'breadth_state_flip'
    p = prev_fields(ctx, rid, 4).get('S5FI')
    row = next((r for r in (ctx.get('macro') or {}).get('rows') or []
                if isinstance(r, dict) and r.get('cls') == 'Breadth' and r.get('symbol') == 'S5FI'), None) or {}
    st, day, val = row.get('state'), row.get('asof'), dnum(row.get('value'))
    if st not in BREADTH_STATES or not isinstance(day, str) or not day or val is None or (p and p[3] >= day):
        return dict([held('S5FI', p)]) if p else {}
    conf, pend, flip = (p[0], p[1], None) if p else (st, '', None)
    if p:
        if st == conf:
            pend = ''
        elif st == pend:
            flip, conf, pend = (conf, st), st, ''
        else:
            pend = st
    item = {'market': 'US', 'metric': 'Breadth (S5FI)', 'as_of': day, 'state': st, 'value': val,
            'fact_id': row.get('fact_id')}
    if flip:
        th = row.get('thresholds') or {}
        ext = re.search(r'>\s*(\d+(?:\.\d+)?)', str(th.get('extension') or ''))
        fact = str(row.get('evidence') or '')
        verdict, n_obs = re.search(r'verdict (\w+)', fact), re.search(r'\bn=(\d+)', fact)
        item.update(event='flip', prev_state=flip[0], evidence=fit(
            f"S5FI breadth (% of S&P 500 above 50-day) flipped {flip[0]} -> {flip[1]}: {val:.1f}% on "
            f"{day}, {flip[1]} since {p[3]}. Bands: oversold under {f1(dnum(th.get('oversold_below')), d=0)}%, "
            f"euphoria over {f1(dnum(th.get('euphoria_above')), d=0)}% with S&P RSI14 over "
            f"{ext.group(1) if ext else '?'}. Fact {row.get('fact_id') or 'n/a'}: "
            f"{verdict.group(1) if verdict else 'n/a'}, n={n_obs.group(1) if n_obs else '?'}."))
    else:
        item['silent'] = True
    return {f'S5FI|{conf}|{pend}|{val:.2f}|{day}': item}


def ev_watchlist_tier_cross(ctx):
    """A name joined or left WL_15 (Value_Core_BuyReady: quality passed, price already
    undemanding) or WL_16 (Value_Watch_CrashList: same quality, price still demanding) since the
    last run. value_buy_ready_cross already fires a plain arrival in WL_15, so that one move stays
    silent here; every other move fires once, one alert per name per run: a WL_16 -> WL_15
    promotion (THE tier crossing the value sleeve waits for; it also shows as an arrival under
    value_buy_ready_cross), a WL_15 -> WL_16 demotion, a WL_16 arrival, a departure from either.
    Baseline: one silent 'SYM|WL_15' / 'SYM|WL_16' key per membership plus the run's event keys
    'SYM|from>to|as_of'. A list missing or empty tonight holds its last membership instead of
    reading as mass departures; the first run only seeds."""
    rid = 'watchlist_tier_cross'
    wl = ctx.get('watchlists') or {}
    lists = wl.get('lists') or {}
    as_of = wl.get('as_of')
    tags = [t for t, _, _ in TIER_LISTS]
    word = {t: w for t, _, w in TIER_LISTS}
    prev = {t: set() for t in tags}
    for k in prev_keys(ctx, rid):
        parts = str(k).split('|')
        if len(parts) == 2 and parts[1] in prev:
            prev[parts[1]].add(parts[0])
    cur = {}
    for tag, name, _ in TIER_LISTS:
        lst = {s for s in (lists.get(name) or []) if isinstance(s, str) and s}
        cur[tag] = lst or set(prev[tag])
    out = {f'{s}|{t}': {'silent': True} for t in tags for s in sorted(cur[t])}
    if not any(prev.values()):
        return out
    vrows = (ctx.get('valuation') or {}).get('rows') or {}
    for sym in sorted(set().union(*cur.values(), *prev.values())):
        was = [t for t in tags if sym in prev[t]]
        now = [t for t in tags if sym in cur[t]]
        if was == now or (not was and now == ['WL_15']):
            continue                       # unchanged, or a plain WL_15 arrival (value_buy_ready_cross)
        why = ''
        if was == ['WL_16'] and now == ['WL_15']:
            what, said = 'promote', 'crossed from WL_16 (crash list) into WL_15 (buy-ready)'
            why = ' - the tier crossing the value sleeve waits for'
        elif was == ['WL_15'] and now == ['WL_16']:
            what, said = 'demote', 'dropped from WL_15 (buy-ready) to WL_16 (crash list)'
        elif not was:
            what, said = 'enter', f"joined {' and '.join(now)} ({' / '.join(word[t] for t in now)})"
        elif not now:
            what, said = 'exit', (f"left {' and '.join(was)} ({' / '.join(word[t] for t in was)}) and is "
                                  f"on neither value list")
        else:
            what, said = 'move', f"moved {'+'.join(was)} -> {'+'.join(now)} on the value lists"
        v = vrows.get(sym) or {}
        vd = v.get('vdict') if isinstance(v.get('vdict'), str) and v.get('vdict') else 'none'
        r = rot_row(ctx, sym) or {}
        out[f"{sym}|{'+'.join(was) or 'off'}>{'+'.join(now) or 'off'}|{as_of}"] = {
            'symbol': sym, 'name': r.get('name'), 'market': v.get('market') or market_of(ctx, sym),
            'as_of': as_of, 'event': what, 'from_lists': was, 'to_lists': now,
            'evidence': fit(
                f"{sym} {said} on {as_of}{why}: ROIC-WACC {f1(dnum(v.get('roic_spread')), True, 0)}pp, Hurdle "
                f"{f1(dnum(v.get('hurdle')), True, 0)}pp, Capital read {VDICT_LABEL.get(vd, vd)}."),
        }
    return out


EVALUATORS = {
    'gap_reversal_watchlist': ev_gap_reversal_watchlist,
    'highlow_snapback_candidate': ev_highlow_snapback_candidate,
    'highlow_ath_low_confirmed': ev_highlow_ath_low_confirmed,
    'value_buy_ready_cross': ev_value_buy_ready_cross,
    'macro_threshold_move': ev_macro_threshold_move,
    'freshness_stale': ev_freshness_stale,
    'qa_red': ev_qa_red,
    'si_decile_10_enter': ev_si_decile_10_enter,
    'si_decile_10_exit': ev_si_decile_10_exit,
    'hurdle_cross': ev_hurdle_cross,
    'earnings_within_5': ev_earnings_within_5,
    'breadth_state_flip': ev_breadth_state_flip,
    'watchlist_tier_cross': ev_watchlist_tier_cross,
}
assert set(EVALUATORS) == {r['id'] for r in RULES}, 'RULES and EVALUATORS drifted apart'


# ============================================================================
# THE ENGINE — this part does not change when a rule is added.
# ============================================================================

def make_alert(rule, key, item):
    alert = {'uid': f"{rule['id']}::{key}", 'rule': rule['id'], 'label': rule['label'],
              'severity': rule['severity'], 'event': 'enter', 'fired_at': now_iso()}
    alert.update(item)
    return alert


def evaluate(ctx, state, rule_ids=None, since=None):
    """Run every selected rule, diff each against `state`, and return
    (alerts, new_sets). `new_sets` is ALWAYS the full unfiltered membership
    per rule — even under --since — so a --since preview run can never
    corrupt the persisted baseline; --since only trims which entered-events
    are reported/delivered THIS run, never what gets remembered as seen."""
    alerts, new_sets = [], {}
    ctx['_state'] = state          # read-only baseline for the TRANSITIONS rules (8-13)
    for rule in RULES:
        if rule_ids is not None and rule['id'] not in rule_ids:
            continue
        try:
            members = EVALUATORS[rule['id']](ctx) or {}
        except Exception as e:  # noqa
            print(f"alerts: rule '{rule['id']}' raised {e.__class__.__name__}: {e} — skipped", file=sys.stderr)
            continue
        new_sets[rule['id']] = sorted(members.keys())
        for key in entered_since(rule['id'], members, state):
            item = members[key]
            if item.get('silent'):     # baseline only, never fired (see TRANSITIONS)
                continue
            if since and item.get('as_of') and str(item['as_of']) < since:
                continue
            alerts.append(make_alert(rule, key, item))
    return alerts, new_sets


def print_report(alerts, rules_run, args):
    by_rule = {}
    for a in alerts:
        by_rule.setdefault(a['rule'], []).append(a)
    mode = 'DRY RUN' if not args.commit or args.dry_run else f'COMMIT → --sink {args.sink}'
    print(f"alerts [{mode}]: {len(alerts)} new alert(s) across {len(by_rule)} of {len(rules_run)} rule(s) run"
          + (f' (since {args.since})' if args.since else ''))
    # Most urgent first (critical, warning, info) rather than declaration order,
    # so a critical qa_red is never buried under a screenful of info-grade rows.
    for rule in sorted(RULES, key=lambda r: SEVERITIES.index(r['severity'])):
        if rule['id'] not in rules_run:
            continue
        items = by_rule.get(rule['id'], [])
        print(f"\n[{rule['severity'].upper():8s}] {rule['label']}  ({rule['id']}) — {len(items)} fired")
        for a in items:
            tag = a.get('symbol') or a.get('market') or a.get('dataset') or '?'
            print(f"    {tag:14s} {a['evidence']}")


# ---------------------------------------------------------------- SINKS
# Reachable from --sink: file (default), stdout, macos. All three are
# strictly local — see the HARD SAFETY CONTRACT at the top of this file.

def send_file(alerts, path):
    """DEFAULT sink. Append each alert as one JSON line to a local JSONL log
    (default data/alerts.jsonl, gitignored like every other engine output).
    Pure local filesystem append — nothing leaves the machine."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, 'a') as f:
        for a in alerts:
            f.write(json.dumps(a, separators=(',', ':')) + '\n')
    print(f'alerts: appended {len(alerts)} alert(s) to {path}')


def send_stdout(alerts, path=None):
    """Print each alert as one JSON line to stdout — for piping into a
    cron.log alongside every other engine's output. Nothing leaves the
    machine; this is local process output, not a network call."""
    for a in alerts:
        print(json.dumps(a, separators=(',', ':')))


def send_macos(alerts, path=None):
    """macOS Notification Center via `osascript -e 'display notification'`
    (a subprocess call to a local OS binary — no socket ever opens). Raises
    a clear error on non-Darwin hosts rather than silently doing nothing."""
    if sys.platform != 'darwin':
        raise RuntimeError(f"macos sink requires macOS (osascript) — this host reports '{sys.platform}'.")

    def esc(s):
        return str(s).replace('\\', '\\\\').replace('"', '\\"')

    for a in alerts:
        title, body = esc(a.get('label', a['rule']))[:120], esc(a.get('evidence', ''))[:250]
        subprocess.run(['osascript', '-e', f'display notification "{body}" with title "{title}"'],
                        check=True, capture_output=True)
    print(f'alerts: sent {len(alerts)} macOS notification(s) locally (Notification Center)')


# ---------------------------------------------------------------- EXTERNAL SINKS
# INERT STUBS — not reachable from --sink (its argparse choices are only
# file/stdout/macos). Defined here only so a future session has a named
# place to implement each transport AFTER the owner picks a channel
# (ROADMAP_2026H2.md §9, decision 5). Deliberately contain no networking
# code of any kind — see the HARD SAFETY CONTRACT, point 3. Calling one
# directly always raises: once for missing env config, and again — with a
# different, explicit "not implemented" message — even if config exists.

def _inert(channel, required_env, howto):
    def _send(alerts, path=None):
        missing = [v for v in required_env if not os.environ.get(v)]
        if missing:
            raise RuntimeError(
                f"{channel} sink is not configured — owner has not selected a channel "
                f"(ROADMAP_2026H2.md §9 decision 5). Missing env var(s): {', '.join(missing)}.")
        raise RuntimeError(
            f"{channel} sink is an INERT STUB by design (pipeline/alerts.py, Wave 2 W2-1) — env "
            f"config was found, but the transport body is deliberately NOT implemented in this "
            f"build, and this task's hard constraint is that nothing may be sent anywhere. "
            f"Implement send_{channel}() only after the owner explicitly picks a channel; {howto}")
    return _send


send_telegram = _inert('telegram', ['TELEGRAM_BOT_TOKEN', 'TELEGRAM_CHAT_ID'],
                        'a real implementation POSTs to api.telegram.org/bot<token>/sendMessage.')
BOOK_POSITIONS_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'data', 'book_positions.json')


def _book_symbols():
    """Underlyings held in the live IBKR book (data/book_positions.json, private, 0600) — 2026-10-19, Wave F2.
    They join the paper-only contract: a held name on no dashboard list never leaves the Mac in a push or a
    public feed. Empty when the file is absent or unreadable; a bad file must never widen what is published."""
    try:
        if not os.path.exists(BOOK_POSITIONS_FILE):
            return set()
        book = json.load(open(BOOK_POSITIONS_FILE))
        out = set()
        for r in (book.get('positions') or []):
            sym = r.get('underlying') or r.get('symbol')
            if sym:
                out.add(sym)
        return out
    except Exception:                 # noqa: BLE001
        return set()


def _paper_only_symbols():
    """Symbols in the paper book that are on no dashboard watchlist. The ntfy
    sink drops alerts about these so the paper book never leaves the Mac."""
    try:
        paper = bh.load('paper.json') or {}
        wl = bh.load('watchlists.json') or {}
    except Exception:
        return set()
    on_lists = set()
    for lst in (wl.get('lists') or {}).values():
        on_lists.update(lst)
    private = {r['symbol'] for r in (paper.get('rows') or []) if r.get('symbol')} | _book_symbols()
    return private - on_lists


def send_ntfy(alerts, path=None):
    """Phone push over ntfy (owner's choice 2026-09-25). Writes the full local
    record first (file sink), then ONE grouped push per run, most severe first,
    with paper-book-only symbols removed (HARD SAFETY CONTRACT point 3)."""
    send_file(alerts, path or JSONL_DEFAULT)
    private = _paper_only_symbols()
    public = [a for a in alerts if a.get('symbol') not in private]
    dropped = len(alerts) - len(public)
    if not public:
        print(f'alerts: ntfy — nothing public to push ({dropped} private alert(s) kept local)')
        return
    public.sort(key=lambda a: SEVERITIES.index(a.get('severity', 'info')) if a.get('severity') in SEVERITIES else 9)
    lines = []
    for a in public[:12]:
        tag = a.get('symbol') or a.get('market') or a.get('dataset') or '?'
        lines.append(f"[{a.get('severity', 'info')[:4].upper()}] {tag}: {str(a.get('evidence', ''))[:140]}")
    if len(public) > 12:
        lines.append(f"+{len(public) - 12} more — data/alerts.jsonl")
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    if root not in sys.path:
        sys.path.insert(0, root)
    from cockpit.notify import send
    crit = any(a.get('severity') == 'critical' for a in public)
    ok = send(f"Cockpit: {len(public)} new alert(s)", "\n".join(lines),
              priority='high' if crit else 'default', tags='bell')
    print(f"alerts: ntfy push {'sent' if ok else 'NOT sent'} ({len(public)} alert(s); {dropped} private kept local)")
send_email = _inert('email', ['ALERT_SMTP_HOST', 'ALERT_EMAIL_TO'],
                     'a real implementation would use smtplib against ALERT_SMTP_HOST.')

SINKS = {'file': send_file, 'stdout': send_stdout, 'macos': send_macos,
         'telegram': send_telegram, 'ntfy': send_ntfy, 'email': send_email}  # telegram/email: INERT, see EXTERNAL SINKS


def deliver(alerts, sink_name, out_path):
    if not alerts:
        print('alerts: nothing new to deliver.')
        return
    if sink_name == 'file':
        send_file(alerts, out_path or JSONL_DEFAULT)
    else:
        SINKS[sink_name](alerts, None)


# ---------------------------------------------------------------- CLI

def parse_args():
    ap = argparse.ArgumentParser(
        description='Alerting engine: evaluate the RULES table for crossings since the last --commit.')
    ap.add_argument('--dry-run', action='store_true',
                     help='Evaluate and print only. This is the default even without the flag — see --commit.')
    ap.add_argument('--commit', action='store_true',
                     help='Actually persist state and deliver via --sink. Nothing is sent without this.')
    ap.add_argument('--since', default=None, metavar='DATE',
                     help="Only report entered-alerts whose own evidence date is >= DATE (YYYY-MM-DD). "
                          "Filters TODAY's snapshot only — there is no point-in-time history store yet "
                          "(Wave 3), so this cannot replay days that already came and went.")
    ap.add_argument('--rules', default=None, metavar='a,b,c',
                     help='Comma-separated rule ids to run (default: all). See --list-rules.')
    ap.add_argument('--sink', default='file', choices=['file', 'stdout', 'macos', 'ntfy'],
                     help='Delivery channel used when --commit is passed (default: file).')
    ap.add_argument('--state', default=None, metavar='PATH', help=f'Override the state file (default: {STATE_DEFAULT}).')
    ap.add_argument('--out', default=None, metavar='PATH', help=f'Override the file-sink JSONL path (default: {JSONL_DEFAULT}).')
    ap.add_argument('--list-rules', action='store_true', help='Print the rule table and exit — no data is loaded.')
    return ap.parse_args()


def main():
    args = parse_args()
    if args.list_rules:
        for r in RULES:
            print(f"{r['id']:28s} [{r['severity']:8s}] grain={r['grain']:6s} {r['label']}")
        return

    if args.since:
        try:
            dt.date.fromisoformat(args.since)
        except ValueError:
            print(f"alerts: --since must be YYYY-MM-DD, got '{args.since}'", file=sys.stderr)
            sys.exit(2)

    rule_ids = None
    if args.rules:
        rule_ids = {x.strip() for x in args.rules.split(',') if x.strip()}
        unknown = rule_ids - {r['id'] for r in RULES}
        if unknown:
            print(f"alerts: unknown rule id(s): {', '.join(sorted(unknown))} — see --list-rules", file=sys.stderr)
            sys.exit(2)

    state_path = args.state or STATE_DEFAULT
    state = load_state(state_path)
    ctx = build_context()
    alerts, new_sets = evaluate(ctx, state, rule_ids, args.since)

    rules_run = rule_ids or {r['id'] for r in RULES}
    print_report(alerts, rules_run, args)

    dry_run = args.dry_run or not args.commit
    if dry_run:
        print(f"\n[DRY RUN — nothing written, nothing sent. Pass --commit --sink {{file,stdout,macos,ntfy}} to persist state and deliver.]")
        return

    for rid, keys in new_sets.items():
        state.setdefault('rules', {})[rid] = {'set': keys, 'checked_at': now_iso()}
    save_state(state_path, state)
    deliver(alerts, args.sink, args.out)


if __name__ == '__main__':
    main()
