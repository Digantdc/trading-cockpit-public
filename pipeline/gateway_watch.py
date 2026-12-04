"""gateway_watch.py — tells DOWN apart from WEDGED before the options ladder
wastes a rung on either one.

BACKGROUND. The options family has frozen for two unrelated reasons and
nothing upstream of the engine could tell them apart:

  DOWN    — the Gateway process is not running at all. `nc -z 127.0.0.1 4001`
            (the check run_options.sh already has) catches this correctly and
            cheaply.
  WEDGED  — the process IS running and every existing probe says OK (socket
            connects, reqCurrentTime answers), but a contract-lookup request
            (qualifyContracts / reqContractDetails — the call that walks
            IBKR's secdef farm, not the local Gateway) never comes back. No
            1102 recovery. Only a full owner restart clears it; re-running
            engine_options_ibkr.py's own gate, which prints "Re-authenticate
            IB Gateway and rerun" on this exact failure (see its
            gateway_health_gate(), which sets ib.RequestTimeout=10 around
            reqCurrentTime+qualifyContracts), does nothing — because
            ib.RequestTimeout DEFAULTS TO 0 (no timeout at all) everywhere
            else in that script, and a farm that wedges AFTER that one gate
            passes hangs every later qualifyContracts call forever. That
            message is wrong for this failure mode and has misled past
            sessions into re-authenticating a Gateway that needed a restart.

WHAT THIS SCRIPT DOES, in order, all read-only:
  1. Raw TCP probe on host:port. Nothing listening -> DOWN. Fast (~2s cap).
  2. If something answers, one BOUNDED operation: connect via ib_async on a
     dedicated clientId (with its own timeout= bound), then qualifyContracts()
     on one liquid US stock (NVDA — the same name engine_options_ibkr.py's own
     gate already uses), with ib.RequestTimeout set explicitly (see the
     RequestTimeout=0 trap above — this script never lets that default stand).
     WHICH PHASE fails is what decides WEDGED vs UNKNOWN, matching the actual
     production signature: a failure or timeout DURING connect (the session/
     handshake layer) is UNKNOWN — it does not match "every other probe says
     OK", so calling it a wedge would be a guess. A failure or timeout AFTER a
     successful connect — i.e. specifically at qualifyContracts — is WEDGED:
     that is the exact shape reported in production.
     The whole sequence ALSO runs in a daemon thread joined against an outer
     hard wall-clock cap, comfortably wider than connect+qualify's own budgets
     combined so the cleaner inner timeout is given room to fire first (tested
     2026-09-04: against a stub that never answers past a successful connect,
     ib_async's own asyncio.wait_for-based RequestTimeout DID raise cleanly at
     the configured bound rather than hanging past it — reliable in this
     ib_async version when RequestTimeout is actually set, which is exactly
     the discipline missing elsewhere). The outer cap is the backstop for
     whatever that inner mechanism does not catch — a future regression, an
     event-loop-level stall, anything that does not go through asyncio's own
     cancellation — and is what an abandoned, still-alive thread means.
  2b. FARM STATUS (added 2026-10-01). Before connecting, the probe subscribes
     to ib.errorEvent and keeps every data-farm connection-status message the
     Gateway sends: codes 2103/2104/2108/2119 (market-data farm broken / OK /
     inactive / connecting), 2105/2106/2107 (HMDS historical farm broken / OK
     / inactive) and 2157/2158 (sec-def farm broken / OK). ib_async files the
     whole 2100-2199 range as warnings (logger.info, no exception, nothing on
     the request future), so until now they were never seen. The Gateway
     pushes the current state of every farm to each new API client right
     after the handshake, so the probe idles FARM_WINDOW seconds after connect
     for that burst to land (the handler stays attached for the rest of the
     probe, so later changes are kept too). The farm table goes into the
     evidence and the JSON ("farms", "farm_messages", "us_farms_missing").
     WHY: on 2026-10-01, after a competing login on the same IBKR username
     bumped the session, the Gateway re-established an uplink but came back
     half-dead — hfarm OK, secdefsg OK, apachmds inactive and NO line at all
     for usfarm/usopt/ushmds — while reqSecDefOptParams timed out for 3h+.
     "Wait for it to return" was the wrong remedy: only a true quit + relaunch
     of IB Gateway fixed it. So when the verdict is SECDEF_DOWN and none of
     usfarm/usopt/ushmds was reported, the remedy now says relaunch (the
     verdict names and exit codes are unchanged — run_options.sh and
     options_gateway_watchdog.sh keep parsing the same tokens).
  3. If the contract lookup answered, a SECDEF probe on the same connection
     (added 2026-09-16): reqSecDefOptParams on two control underlyings — AAPL,
     plus one liquid optionable ETF rotated hourly so a TWS-side cache hit
     cannot mask an outage — each under its own RequestTimeout. WHY: on
     2026-09-16 TWS answered qualifyContracts (this script said OK) while
     reqSecDefOptParams hung for every name it had not already cached; the
     options engine read that as a "wedge", aborted every run of the session,
     and a Gateway restart was prescribed for something a restart does not
     fix. Both controls answering -> OK. One hanging -> SECDEF_DEGRADED (safe
     to fire: the engine's own AAPL control probe carries per-symbol hangs).
     Both hanging while the contract lookup worked -> SECDEF_DOWN: chain
     fetches would time out on every uncached name, so the rung should wait
     for the service to return rather than burn its slot. This is NOT the
     wedge signature and the wedge remedy does not apply.
  4. Exactly one of OK / SECDEF_DEGRADED / SECDEF_DOWN / DOWN / WEDGED /
     UNKNOWN is written to data/gateway_status.json with the evidence for the
     call (plus the farm table — see 2b), and printed as one human line
     naming the correct remedy.

NEVER restarts, re-authenticates, or otherwise writes to the Gateway — the
qualifyContracts probe is the same read-only call the engine already makes
mid-run; this just makes ONE of them, early, under a hard deadline.

clientId 15 is reserved for this script (1 = ibkr MCP, 12 = options engine,
13 = ibkr_source, 14 = ibd_history — see those files' own headers).

Run standalone:  python3 pipeline/gateway_watch.py
Exit codes: 0 OK / SECDEF_DEGRADED, 1 UNKNOWN, 2 DOWN, 3 WEDGED, 4 SECDEF_DOWN —
usable directly in a shell `if`, in addition to reading the JSON's "verdict"
field. `--skip-secdef` restores the pre-2026-09-16 three-step probe; `--no-push`
suppresses the phone push on a verdict change (hand runs).
"""
import argparse
import contextlib
import json
import queue
import re
import socket
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import config  # noqa: E402

# Imported HERE, at module load in the MAIN thread, and never again inside
# the probe thread. ib_async's eventkit dependency calls
# asyncio.get_event_loop_policy().get_event_loop() at IMPORT TIME with no
# try/except fallback (unlike ib_async's own util.getLoop()) — Python 3.13
# raises "no current event loop" for that call from any thread but the main
# one, so importing ib_async for the first time from the background probe
# thread crashes before a single Gateway byte is sent. Doing the import once,
# here, sidesteps it entirely: by the time the probe thread runs
# `from ib_async import ...`, the module is already in sys.modules and the
# statement is just a dict lookup, not a re-execution of eventkit's loop
# lookup. Caught narrowly so "ib_async not installed" still degrades to
# UNKNOWN instead of crashing this script outright.
try:
    from ib_async import IB, Stock, StartupFetchNONE
    IB_IMPORT_ERROR = None
except ImportError as _e:                              # noqa: N816
    IB, Stock, StartupFetchNONE = None, None, None
    IB_IMPORT_ERROR = _e

HOST = "127.0.0.1"
PORT = 4001
CLIENT_ID = 15                       # reserved for this script, see module docstring
PROBE_SYMBOL = "NVDA"                # same name engine_options_ibkr.py's gate uses

SOCKET_TIMEOUT = 2.0                 # step 1: is anything listening
CONNECT_TIMEOUT = 3.0                # step 2a: ib_async handshake, its own bound
QUALIFY_TIMEOUT = 3.0                # step 2b: ib.RequestTimeout around qualifyContracts
SECDEF_TIMEOUT = 4.0                 # step 3: ib.RequestTimeout around each reqSecDefOptParams
                                      # (a healthy TWS answers in ~0.3s; the 2026-09-16
                                      # outage never answered at all, 75s+)
FARM_WINDOW = 3.0                    # step 2b: idle after connect so the Gateway's farm
                                      # connection-status burst (2103-2108, 2119, 2157/2158)
                                      # has landed before the contract lookup starts
SECDEF_PRIMARY = "AAPL"              # step 3 control #1 — the same name the engine's
                                      # in-run control probe uses (engine_options_ibkr.py)
SECDEF_ROTATION = ["XLF", "XLE", "XLK", "XLV", "XLU", "XLI", "XLP", "XLY",
                   "XLB", "IWM", "EEM", "GLD", "TLT", "HYG"]
                                      # step 3 control #2 — liquid optionable ETFs outside
                                      # the options universe, rotated hourly: TWS serves
                                      # secdef for names it has cached even while the
                                      # service is dark, so a fixed second control would
                                      # go stale within a session
SKIP_SECDEF = False                  # set by --skip-secdef (main); read by the probe thread
HARD_TIMEOUT = 21.0                  # outer wall-clock cap on the whole bounded op — kept
                                      # comfortably above CONNECT+FARM_WINDOW+QUALIFY+2xSECDEF
                                      # timeouts (17.0s) so the inner, phase-aware timeouts above
                                      # get to fire first in the common case; this is the
                                      # backstop for whatever they do not catch, not the
                                      # primary mechanism (a tight or equal margin was
                                      # tested and races: the outer join() can expire
                                      # within noise of an inner timeout that was about
                                      # to report cleanly on its own)

STATUS_PATH = config.DATA_DIR / "gateway_status.json"

# IBKR data-farm connection-status codes (reqId -1; pushed to every new API
# client right after the handshake and again on every change). The farm is
# named at the tail of the text: "...connection is OK:usfarm.nj" or
# "...inactive but should be available upon demand.ushmds".
FARM_CODES = {
    2103: ("mkt", "broken"), 2104: ("mkt", "ok"), 2108: ("mkt", "inactive"),
    2119: ("mkt", "connecting"),
    2105: ("hmds", "broken"), 2106: ("hmds", "ok"), 2107: ("hmds", "inactive"),
    2157: ("secdef", "broken"), 2158: ("secdef", "ok"),
}
FARM_STATUS_ORDER = ("ok", "inactive", "connecting", "broken")
US_FARM_PREFIXES = ("usfarm", "usopt", "ushmds")   # what US equity options need: US
                                      # market data, US options data, US historical —
                                      # matched as prefixes (usfarm.nj, usfarm.us, ...)

REMEDY = {
    "OK": "none — Gateway is healthy",
    "DOWN": "Gateway is not running — start IB Gateway",
    "WEDGED": "owner must fully restart the Gateway — re-auth will not clear a wedge",
    "UNKNOWN": "could not get a clean answer — treat as not-safe-to-fire, investigate",
    "SECDEF_DEGRADED": ("one secdef control did not answer — TWS's secdef service is flaky; "
                        "expect per-symbol secdef timeouts, which the engine's control probe "
                        "rides through. Safe to fire; nothing to restart"),
    "SECDEF_DOWN": ("TWS's secdef service is not answering while contract lookups still work — "
                    "chain fetches would time out on every uncached name. Wait for it to return "
                    "(it has come back on its own) or restart TWS. NOT a wedge: the wedge remedy "
                    "does not apply"),
}
# Replaces REMEDY["SECDEF_DOWN"] when the Gateway reported no US farm at all
# (us_farms_missing) — the 2026-10-01 signature, which waiting did not fix.
REMEDY_SECDEF_DOWN_NO_US_FARMS = (
    "TWS's secdef service is not answering AND the Gateway reported no US data farm at all "
    "(no usfarm/usopt/ushmds line, only non-US farms) — the half-dead state seen 2026-10-01 "
    "after a competing login bumped the session; it did not come back on its own in 3h+. "
    "Do NOT wait: owner must fully QUIT and relaunch IB Gateway (and keep IBKR Desktop / "
    "the phone app off this username). Not a wedge, but the fix is the same full relaunch")
EXIT_CODE = {"OK": 0, "SECDEF_DEGRADED": 0, "UNKNOWN": 1, "DOWN": 2, "WEDGED": 3,
             "SECDEF_DOWN": 4}


def secdef_controls():
    """[primary, rotating]: AAPL plus one ETF chosen by the current hour."""
    now = datetime.now()
    return [SECDEF_PRIMARY,
            SECDEF_ROTATION[(now.toordinal() * 24 + now.hour) % len(SECDEF_ROTATION)]]


def farm_name(text):
    """The farm named at the tail of a 21xx status message. Dots inside a
    name are kept (usfarm.nj), which is why the inactive form is split on the
    literal "upon demand." rather than on the last dot."""
    m = re.search(r"(?::|upon demand\.)\s*([^\s:]+?)\.?\s*$", text or "")
    if m:
        return m.group(1)
    tail = re.split(r"[:.]", (text or "").strip())[-1].strip()
    return tail or "?"


def summarize_farms(farms, connected, window=FARM_WINDOW):
    """farms: {name: {"kind", "status", "code"}} as kept by the probe's
    errorEvent handler (the last message per farm wins). Returns
    (json_block, us_farms_missing, evidence_lines).

    us_farms_missing is None when connect never completed (the Gateway had no
    chance to report anything), else True when no usfarm/usopt/ushmds line
    arrived — the 2026-10-01 signature when other farms WERE reported; when
    nothing at all was reported the evidence says so, because that is a
    weaker signal (an old or very slow Gateway, or a capture problem)."""
    block = {s: sorted(n for n, f in farms.items() if f["status"] == s)
             for s in FARM_STATUS_ORDER}
    lines = []
    if farms:
        lines.append("farms: " + " ".join(f"{s}={','.join(block[s])}"
                                          for s in FARM_STATUS_ORDER if block[s]))
    us_missing = None
    if connected:
        us = {n: f["status"] for n, f in farms.items() if n.startswith(US_FARM_PREFIXES)}
        us_missing = not us
        if us:
            lines.append("US farms: " + " ".join(f"{n}={s}" for n, s in sorted(us.items())))
        elif farms:
            lines.append("US farms (usfarm/usopt/ushmds): NONE reported — only non-US farms, "
                         "the 2026-10-01 half-dead signature")
        else:
            lines.append(f"US farms (usfarm/usopt/ushmds): NONE reported — no farm status "
                         f"at all within the {window:.0f}s window")
    return block, us_missing, lines


def probe_socket(host, port, timeout=SOCKET_TIMEOUT):
    """(is_listening, evidence_str). Pure TCP connect, no application data."""
    t0 = time.monotonic()
    try:
        with contextlib.closing(socket.create_connection((host, port), timeout=timeout)):
            return True, f"socket connect ok ({time.monotonic() - t0:.2f}s)"
    except OSError as e:
        return False, f"socket connect failed: {type(e).__name__}: {e} ({time.monotonic() - t0:.2f}s)"


def _bounded_probe(host, port, client_id, out):
    """Runs in a background thread. Pushes milestone strings onto `out` (a
    queue.Queue) as it goes, so a caller that gives up and abandons this
    thread still has whatever evidence accumulated before the hang. Pushes
    exactly one final ("result", status, detail) tuple only if it actually
    finishes — that tuple's ABSENCE is what a caller reads as "still hanging".

    `status` on that final tuple is phase-tagged, not just ok/error: WHERE a
    failure happened matters as much as whether one did, because the real
    incidents this script exists to diagnose are specifically about
    qualifyContracts hanging AFTER a clean connect, not about connect itself
    failing. See classify_gateway() for how each status maps to a verdict.
    """
    t0 = time.monotonic()
    if IB_IMPORT_ERROR is not None:
        out.put(("result", "error_connect", f"ib_async not importable: {IB_IMPORT_ERROR}"))
        return

    ib = IB()
    connected = False
    # step 2b: farm connection-status capture. ib_async routes every 21xx
    # message through Wrapper.error -> logger.info -> ib.errorEvent (no
    # exception, no future), so an errorEvent handler attached BEFORE connect
    # is the only place they can be read. The handler runs on this thread's
    # event loop, i.e. inside ib.connect() / ib.sleep() / the request calls.
    farms = {}            # farm name -> {"kind", "status", "code"}; last message per farm wins
    farm_msgs = []        # raw "CODE text" lines in arrival order, deduped
    window_snapshot = None

    def _on_error(reqId, code, text, contract):   # noqa: N803, ARG001 — ib_async's signature
        kind_status = FARM_CODES.get(code)
        if kind_status is None:
            return
        farms[farm_name(text)] = {"kind": kind_status[0], "status": kind_status[1], "code": code}
        line = f"{code} {text}"
        if line not in farm_msgs:
            farm_msgs.append(line)

    ib.errorEvent += _on_error
    try:
        out.put(("milestone", None, f"connecting clientId={client_id}..."))
        # readonly=True: this client will never place/modify an order — the real,
        # API-level version of "read-only", not just a promise in a docstring.
        # fetchFields=StartupFetchNONE: skip ib_async's default post-connect sync
        # of positions/open orders/completed orders/account updates/executions —
        # a watchdog has no use for any of it, it is the opposite of "small", and
        # (measured against the OK stub below, which does not answer those
        # requests) it otherwise eats several seconds of the hard budget on
        # nothing but their own individual timeouts. Note: reqPositions is fired
        # by ib_async unconditionally regardless of these flags (its own code,
        # not configurable) — a real Gateway answers it quickly; only a stub
        # that does not implement it at all pays its timeout in full.
        ib.connect(host, port, clientId=client_id, timeout=CONNECT_TIMEOUT,
                   readonly=True, fetchFields=StartupFetchNONE)
        connected = True
        out.put(("milestone", "connected", f"ib.connect ok ({time.monotonic() - t0:.2f}s)"))

        # step 2b: let the farm-status burst land before asking the contract
        # farm anything. ib.sleep() runs the event loop, so _on_error fires
        # during it. The snapshot is pushed NOW, before any call that can
        # hang, so a WEDGED / SECDEF hang still carries the farm table.
        ib.sleep(FARM_WINDOW)
        window_snapshot = (dict(farms), list(farm_msgs))
        out.put(("milestone", None, f"farm window {FARM_WINDOW:.0f}s: "
                                     f"{len(farms)} farm line(s)"))
        out.put(("farms", window_snapshot, None))

        ib.RequestTimeout = QUALIFY_TIMEOUT   # NOT the library default (0 = forever) —
                                               # see module docstring for why that matters
        probe = Stock(PROBE_SYMBOL, "SMART", "USD")
        t1 = time.monotonic()
        ib.qualifyContracts(probe)
        out.put(("milestone", None, f"qualifyContracts({PROBE_SYMBOL}) returned "
                                     f"({time.monotonic() - t1:.2f}s)"))

        if not probe.conId:
            out.put(("result", "answered_unhealthy",
                     f"{PROBE_SYMBOL} did not resolve (empty conId) after "
                     f"{time.monotonic() - t0:.2f}s — answered but not healthy"))
            return
        out.put(("milestone", "qualified", f"conId={probe.conId}"))
        if SKIP_SECDEF:
            out.put(("result", "ok", f"secdef probe skipped; total {time.monotonic() - t0:.2f}s"))
            return

        # step 3: does the secdef service answer, or only the contract farm?
        # Each control is its own bounded request; an exception here is a
        # per-control outcome, never a probe failure (see module docstring).
        ib.RequestTimeout = SECDEF_TIMEOUT
        outcomes = []
        for sym in secdef_controls():
            t2 = time.monotonic()
            try:
                c = Stock(sym, "SMART", "USD")
                ib.qualifyContracts(c)
                if not c.conId:
                    raise RuntimeError("control did not resolve")
                params = ib.reqSecDefOptParams(sym, "", "STK", c.conId)
                n = sum(1 for x in params if x.exchange == "SMART")
                outcome = "ok" if n else "empty"
                out.put(("milestone", None,
                         f"secdef({sym}) {n} SMART param sets ({time.monotonic() - t2:.2f}s)"))
            except Exception as e:                # noqa: BLE001
                outcome = "timeout" if "Timeout" in type(e).__name__ else "error"
                out.put(("milestone", None,
                         f"secdef({sym}) {outcome}: {type(e).__name__} ({time.monotonic() - t2:.2f}s)"))
            outcomes.append(outcome)
        bad = sum(1 for o in outcomes if o != "ok")
        status = ("ok" if bad == 0 else
                  "secdef_down" if bad == len(outcomes) else "secdef_degraded")
        out.put(("result", status,
                 f"secdef {len(outcomes) - bad}/{len(outcomes)} controls answered; "
                 f"total {time.monotonic() - t0:.2f}s"))
    except Exception as e:                        # noqa: BLE001
        phase = "qualify" if connected else "connect"
        out.put(("result", f"error_{phase}",
                 f"{type(e).__name__}: {e} ({time.monotonic() - t0:.2f}s)"))
    finally:
        final_snapshot = (dict(farms), list(farm_msgs))
        if final_snapshot != window_snapshot:       # late farm changes, or connect never finished
            out.put(("farms", final_snapshot, None))
        with contextlib.suppress(Exception):
            ib.disconnect()


def bounded_probe(host, port, client_id=CLIENT_ID, hard_timeout=HARD_TIMEOUT):
    """Runs _bounded_probe in a daemon thread with a hard wall-clock cap.

    Returns (status, evidence_list, farm_info). farm_info is {"farms":
    {name: {"kind", "status", "code"}}, "messages": [raw lines], "connected":
    bool} — the LAST farm snapshot the probe thread pushed (see
    summarize_farms for how it is read). status is one of:
      "ok"                 — connected and qualifyContracts resolved a conId
      "answered_unhealthy" — connected, qualifyContracts returned, but empty
      "error_connect"      — connect() itself raised (or ib_async missing)
      "error_qualify"      — connect() succeeded, qualifyContracts raised
      "hang_connect"       — still alive at the hard cap, never got past connect
      "hang_qualify"       — still alive at the hard cap, connect had succeeded
      "hang_secdef"        — still alive at the hard cap, qualify had succeeded
                              (the secdef step never returned even past its
                              own RequestTimeout — treated like secdef_down)
      "secdef_degraded"    — connected + qualified; one secdef control hung
      "secdef_down"        — connected + qualified; every secdef control hung
      "error_internal"     — thread died without reporting anything (a bug
                              HERE, not in the Gateway — never conflated with
                              a hang; see classify_gateway)

    "hang_*" is reported ONLY on the authoritative signal for it —
    th.is_alive() still True after hard_timeout — never inferred merely from
    an empty queue, and which phase it hung in is read off the LAST milestone
    seen ("connected" reached, or not) rather than guessed.

    A thread still alive at the deadline is abandoned (daemon=True — it
    cannot outlive this process, which exits within a second or two of
    returning) rather than joined further. That is a deliberate, permanent
    give-up, not a retry: the whole point is bounding the wait, and a second
    wait would just reintroduce the hang this function exists to cap.
    """
    out = queue.Queue()
    th = threading.Thread(target=_bounded_probe, args=(host, port, client_id, out),
                           daemon=True)
    t0 = time.monotonic()
    th.start()
    th.join(hard_timeout)

    evidence = []
    final_status = None
    reached_connect = False
    reached_qualify = False
    farms, farm_msgs = {}, []
    while True:
        try:
            kind, a, b = out.get_nowait()
        except queue.Empty:
            break
        if kind == "milestone":         # ("milestone", None|"connected"|"qualified", text)
            evidence.append(b)
            if a == "connected":
                reached_connect = True
            elif a == "qualified":
                reached_qualify = True
        elif kind == "farms":            # ("farms", (farms_dict, raw_lines), None)
            farms, farm_msgs = a
        else:                            # ("result", status, detail)
            final_status = a
            evidence.append(b)

    if th.is_alive():
        status = ("hang_secdef" if reached_qualify else
                  "hang_qualify" if reached_connect else "hang_connect")
        evidence.append(f"still running after {time.monotonic() - t0:.2f}s hard cap "
                         f"(abandoned — daemon thread, dies with this process)")
    elif final_status is not None:
        status = final_status
    else:
        status = "error_internal"
        evidence.append("probe thread exited without reporting a result — a bug in "
                         "this script, not evidence of a Gateway problem")
    return status, evidence, {"farms": farms, "messages": farm_msgs, "connected": reached_connect}


def classify_gateway(host=HOST, port=PORT, client_id=CLIENT_ID,
                      socket_timeout=SOCKET_TIMEOUT, hard_timeout=HARD_TIMEOUT):
    """The whole read-only sequence. Returns the status dict that gets
    written to disk and summarised on one line — never raises for a Gateway
    that is down, wedged, or merely uncooperative; only a bug in this
    function itself should raise."""
    t0 = time.monotonic()
    listening, sock_evidence = probe_socket(host, port, socket_timeout)
    evidence = [sock_evidence]

    farms_block, farm_msgs, us_farms_missing = None, None, None   # DOWN: never connected
    if not listening:
        verdict = "DOWN"
    else:
        status, probe_evidence, farm_info = bounded_probe(host, port, client_id, hard_timeout)
        evidence += probe_evidence
        farms_block, us_farms_missing, farm_lines = summarize_farms(
            farm_info["farms"], farm_info["connected"])
        farm_msgs = farm_info["messages"]
        evidence += farm_lines
        if status == "ok":
            verdict = "OK"
        elif status == "secdef_degraded":
            verdict = "SECDEF_DEGRADED"
        elif status in ("secdef_down", "hang_secdef"):
            # connect AND the contract lookup succeeded; only reqSecDefOptParams
            # failed to come back — the 2026-09-16 signature, which is not a wedge.
            verdict = "SECDEF_DOWN"
        elif status in ("hang_qualify", "error_qualify"):
            # connect succeeded — "every other probe says OK" — and specifically
            # qualifyContracts is what did not come back cleanly. This is the
            # exact production signature; see the module docstring.
            verdict = "WEDGED"
        else:
            # error_connect / hang_connect / answered_unhealthy / error_internal:
            # something answered the socket but the failure shape does not match
            # "wedge" specifically (either it did not even survive connect, or it
            # answered with something unexpected) — genuinely ambiguous, not a
            # confident wedge diagnosis, so it is not labelled as one.
            verdict = "UNKNOWN"

    remedy = REMEDY[verdict]
    if verdict == "SECDEF_DOWN" and us_farms_missing:
        # same verdict, same exit code, different fix: with no US farm reported
        # the secdef outage is the half-dead uplink of 2026-10-01, which only a
        # full relaunch cleared — "wait for it to return" would be wrong.
        remedy = REMEDY_SECDEF_DOWN_NO_US_FARMS

    return {
        "verdict": verdict,
        "host": host, "port": port,
        "checked_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "elapsed_s": round(time.monotonic() - t0, 2),
        "evidence": evidence,
        "farms": farms_block,                 # {"ok": [..], "inactive": [..], "connecting": [..], "broken": [..]}
        "farm_messages": farm_msgs,           # raw "CODE text" lines as the Gateway sent them
        "us_farms_missing": us_farms_missing, # True = connected, no usfarm/usopt/ushmds line; None = never connected
        "remedy": remedy,
    }


def write_status(result, path=STATUS_PATH):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(result, indent=1) + "\n")


def human_line(result):
    v = result["verdict"]
    tail = f" — {result['remedy']}" if v != "OK" else ""
    return (f"GATEWAY {v} ({result['host']}:{result['port']}, "
            f"{result['elapsed_s']}s): {'; '.join(result['evidence'])}{tail}")


HEALTHY_VERDICTS = {"OK", "SECDEF_DEGRADED"}


def _previous_status(path):
    """The last written status dict, or {} when there is none / it is unreadable."""
    try:
        doc = json.loads(Path(path).read_text())
        return doc if isinstance(doc, dict) else {}
    except Exception:
        return {}


def _previous_verdict(path):
    return _previous_status(path).get("verdict")


def _push_transition(prev, result, prev_doc=None):
    """Phone push (ntfy, cockpit/notify.py) when the verdict changes between
    healthy and not, or between two different unhealthy verdicts (the remedy
    differs: DOWN = start it, WEDGED = full restart). Added 2026-09-25 after the
    Gateway sat DOWN from 09-15 to 09-25 with nobody told. Best effort: a failed
    push never changes this script's exit code."""
    now = result.get("verdict")
    # Same verdict but the remedy just switched to "relaunch" (US farms vanished
    # while SECDEF_DOWN, 2026-10-01): that is a change the owner must hear too.
    remedy_switched = (prev == now == "SECDEF_DOWN" and bool(result.get("us_farms_missing"))
                       and not (prev_doc or {}).get("us_farms_missing"))
    if (prev == now and not remedy_switched) or (prev is None and now in HEALTHY_VERDICTS):
        return
    if prev in HEALTHY_VERDICTS and now in HEALTHY_VERDICTS:
        return
    try:
        root = str(Path(__file__).resolve().parent.parent)
        if root not in sys.path:
            sys.path.insert(0, root)
        from cockpit.notify import send
        if now in HEALTHY_VERDICTS:
            send("IB Gateway is back", f"Gateway {now} (was {prev}). Options can refresh on the next rung.",
                 tags="white_check_mark", key="gateway-recovered")
        else:
            key = f"gateway-{now}" + ("-no-us-farms" if result.get("us_farms_missing") else "")
            send(f"IB Gateway {now}", result.get("remedy") or "see data/gateway_status.json",
                 priority="high", tags="rotating_light", key=key, dedupe=360)
    except Exception as e:  # never let the push break the probe
        print(f"gateway_watch: phone push skipped ({type(e).__name__})", file=sys.stderr)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default=HOST)
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--client-id", type=int, default=CLIENT_ID)
    ap.add_argument("--hard-timeout", type=float, default=HARD_TIMEOUT,
                     help="outer wall-clock cap in seconds on the bounded probe "
                          "(default %(default)s)")
    ap.add_argument("--status-path", default=str(STATUS_PATH),
                     help="where to write the JSON verdict (default %(default)s)")
    ap.add_argument("--skip-secdef", action="store_true",
                     help="stop after the contract lookup (pre-2026-09-16 behaviour)")
    ap.add_argument("--no-push", action="store_true",
                     help="never send the phone push on a verdict change (hand runs, tests)")
    args = ap.parse_args()
    global SKIP_SECDEF
    SKIP_SECDEF = args.skip_secdef

    result = classify_gateway(args.host, args.port, args.client_id,
                               hard_timeout=args.hard_timeout)
    prev_doc = _previous_status(args.status_path)
    write_status(result, Path(args.status_path))
    if not args.no_push:
        _push_transition(prev_doc.get("verdict"), result, prev_doc)
    print(human_line(result))
    sys.exit(EXIT_CODE[result["verdict"]])


if __name__ == "__main__":
    main()
