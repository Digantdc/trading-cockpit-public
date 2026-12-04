#!/usr/bin/env python3
"""Write a run-status record + append a run-summary line for one pipeline run.

Called twice per run by run_and_notify.sh / run_india_and_notify.sh:
  --state running  -> mark "in progress" (written the instant the run starts)
  --state auto     -> parse the run log, classify ok/warn/failed, finalize
  --refresh-dates  -> re-read every dataset's as_of into the EXISTING record and
                      exit, leaving the run narrative alone. For the jobs that move
                      files without owning a record (run_options.sh, run_picks.sh,
                      run_gap.sh, a manual assemble): deploy_public.sh calls it
                      before every snapshot, so the live badge's dates always
                      describe the files beside it (added 2026-09-16).

--kind selects WHICH run is being recorded, and the two never share a file:

  nightly (default)  22:30 SGT, run_all.sh        -> web/data/run_status.json
  india              12:00 SGT, run_india_morning -> web/data/run_status_india.json

Keeping them separate preserves the boundary documented atop
run_india_and_notify.sh — the India run must never forge nightly state — while
still letting the header badge show whichever refresh ran most recently
(app.js loadRunStatus reads both and picks the later `finished`).

Kept dependency-free so it runs under the same python3 as the engines. Warning
count deliberately ignores benign IBKR chatter (Error 10091 market-data
permissions, "Unknown contract" LEAPS) — only the pipeline's own `WARN:` guards
and python tracebacks count as issues.
"""
import argparse, glob, json, os, re, sys, time
import datetime as _dt

DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))   # repo root
WEB_DATA = os.path.join(DIR, "web", "data")

# Per-kind wiring. `expected` lists the datasets that kind is responsible for —
# used only to label completeness, so the India run is never marked incomplete
# for skipping the US IBKR options/oi it deliberately leaves to the nightly.
KINDS = {
    "nightly": {
        "status":   os.path.join(WEB_DATA, "run_status.json"),
        "summary":  os.path.join(DIR, "data", "run_summary.log"),
        "label":    "Nightly refresh",
        # US options left the nightly on 2026-08-18 for run_options.sh and its
        # own US-session ladder, so they are no longer this run's to owe. Their
        # staleness is still reported — `dates` below ages every dataset against
        # `latest` regardless of which job built it, which is exactly why that
        # map is a better instrument than this list.
        "expected": ["fx", "macro", "ma", "highlow", "swing", "volume",
                     "candles", "chartpat", "spark"],
    },
    # The 06:15 settled-close refresh rebuilds the same board the nightly does,
    # off SETTLED closes rather than mid-session ones, so it records into the SAME
    # file: whichever of the two ran last is the honest description of that file
    # set's state. Added 2026-08-29 — until then run_close_refresh.sh wrote no
    # status at all, so after it rebuilt thirteen datasets the header badge still
    # showed the previous nightly's dates and over-reported "N stale" against
    # files that had just been made current.
    "close": {
        "status":   os.path.join(WEB_DATA, "run_status.json"),
        "summary":  os.path.join(DIR, "data", "run_summary.log"),
        "label":    "Settled-close refresh",
        # no options of either market: this job touches no IBKR and no chains.
        "expected": ["fx", "macro", "rotation", "ma", "highlow", "swing",
                     "volume", "candles", "chartpat", "spark"],
    },
    "india": {
        "status":   os.path.join(WEB_DATA, "run_status_india.json"),
        "summary":  os.path.join(DIR, "data", "run_summary_india.log"),
        "label":    "India refresh",
        # no US options/oi (nightly-only); adds rotation + the India chains
        "expected": ["fx", "macro", "rotation", "ma", "highlow", "swing",
                     "volume", "candles", "chartpat", "options_india", "spark"],
    },
}

WARN_RE = re.compile(r"(?:^|\s)WARN:|Traceback \(most recent call last\)|CRITICAL")
# Not a warning: the alert engine's per-rule summary names the rule's severity
# even when nothing fired ("[CRITICAL] … (qa_red) — 0 fired").
NOT_WARN_RE = re.compile(r"^\[[A-Z]+\] .* — 0 fired\s*$")
# cron_close.log is appended forever (every run since 2026-08-04), so counting
# the whole file never fell: job.close read warn=76 for a run with 2 real
# advisories. Read from the last run header; a log without one is read whole.
RUN_START_RE = re.compile(r"^=== settled-close refresh \d{4}-\d{2}-\d{2}", re.M)


def iso(epoch):
    return time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(epoch))


def run_text(log_path):
    """This run's part of the log: from the last run header on, or the whole
    file when it has none (a per-run log)."""
    if not log_path or not os.path.exists(log_path):
        return ""
    with open(log_path, "r", errors="replace") as fh:
        text = fh.read()
    starts = [m.start() for m in RUN_START_RE.finditer(text)]
    return text[starts[-1]:] if starts else text


def count_warnings(log_path):
    hits = [ln.strip()[:200] for ln in run_text(log_path).splitlines()
            if WARN_RE.search(ln) and not NOT_WARN_RE.match(ln.strip())]
    return len(hits), hits[:20]


def updated_since(started_epoch):
    """web/data/*.json refreshed at/after the run start (mtime is the truth)."""
    out = []
    for path in glob.glob(os.path.join(WEB_DATA, "*.json")):
        base = os.path.basename(path)
        if base.startswith("run_status"):        # our own records, either kind
            continue
        if os.path.getmtime(path) >= started_epoch - 90:   # 90s slack
            out.append(base[:-5])                           # drop ".json"
    return sorted(out)


# Datasets whose as_of is NOT a settled equity session, and so must never set
# the reference date every other file is aged against (fixed 2026-09-16). Wave 5
# (09-04) added crypto.json and commodities.json, both stamped with the FETCH
# date because crypto never closes and the futures board is an intraday read.
# The settled-close run fires at 06:37 SGT, so from 09-05 on those two said
# "today" while every equity file said yesterday's US close; `latest` followed
# them, every current equity file was aged as one session behind, and the header
# badge read "35 stale" each morning over a tape that was current. home.json and
# qa_report.json are DERIVED builds that take the max of their inputs (qa_report's
# included the two snapshots) and can never legitimately be newer than their
# sources. All four stay in `dates` — a snapshot that stops fetching should still
# show up as behind — they just never raise the bar. app.js mirrors this set as
# SESSION_REF_EXEMPT, because envelopes loaded per tab raise the reference too.
# gap.json is the pre-open board, stamped with the session about to OPEN (09:00
# ET) — a date no settled-close file can hold yet — so from 21:00 SGT it dragged
# every close-dated file one session behind the same way.
# macro_insights.json (2026-09-25, Macro insight layer) is a DERIVED snapshot like
# home: build_macro_insights.py assembles four face blocks whose as_of mixes US
# settled sessions with crypto's UTC day; its as_of is the OLDEST face, so it is
# aged (a stuck face shows as behind) but it never sets the reference.
REF_EXEMPT = {"crypto", "commodities", "home", "qa_report", "gap", "macro_insights"}

# Files with no refresh cadence, left out of `dates` altogether: ageing them
# against the newest session is meaningless, and they sat in the BEHIND list for
# good. options_audit.json stamps the last date whose 21-session outcome could
# be graded — a measurement horizon a month back by design, not a build date.
# attribution.json is an engine output no scheduled job rebuilds (an input to
# engine_valuation_models.py, not a tab); schedule it and remove it from here.
# company_profiles.json is hand-curated reference text (the Business card), stamped
# with the day it was last written; no job rebuilds it, so from 2026-09-28 it sat
# in the BEHIND list one session deeper every day.
# company_guidance.json is agent-written per company after its earnings
# (build_company_guidance.py plan -> researcher agents -> merge); no job rebuilds
# it, so from 2026-10-02 it sat in the BEHIND list like company_profiles did.
NO_CADENCE = {"attribution", "options_audit", "company_profiles", "company_guidance"}


def dormant(doc) -> bool:
    """An event-driven tracker with every window closed has nothing left to move.

    ibd.json scores each forwarded IBD email over a 20-session window, and its
    as_of is the last bar of the newest open window. The emails arrive
    irregularly, so once the last one's window closes the file is current but
    its date cannot advance until a new email lands: on 2026-11-10 the newest
    email was 10-09, all 264 calls were closed (n_open 0), and the badge listed
    ibd as stranded beside two real IBKR outages. Leave such a file out of
    `dates` (like NO_CADENCE) only while nothing is open; the first new email
    opens a window and the file is aged normally again.
    """
    tw = doc.get("tracking_window") if isinstance(doc, dict) else None
    return isinstance(tw, dict) and tw.get("n_open") == 0


def settled_session(now=None) -> str:
    """The newest US session that has SETTLED, by the New York clock — the
    CEILING on the reference date, whatever any file claims.

    REF_EXEMPT above is a list of NAMES, which only ever protects against the
    misstamps already discovered: crypto and commodities (Wave 5), then gap
    (2026-09-16). On 2026-09-17 it happened a third time through a door no name
    list covers — fetch_fundamentals, fetch_valuation and fetch_world_cap were
    stamping `datetime.now(utc)`, and a manual rebuild at 10:32 ET dated them
    "2026-09-17" while the newest settled close was 2026-09-16. Nineteen current
    files were aged one session behind and the badge read "26 stale".

    The stamps are fixed at source (common.settled_session), but the class of
    bug is not: any engine can date a file into the future, and every time it
    has, the whole board read stale. So bound it here instead of adding a fourth
    name. A date past the last settled close is not a session the platform can
    hold, so it never raises the bar — the file keeps its own as_of, is still
    listed, and is still aged; it just cannot drag everything else down with it.

    Stdlib only, deliberately: this module is called from shell on every job and
    must not pull pandas in to answer a calendar question.
    """
    try:
        from zoneinfo import ZoneInfo
        ny = (now or _dt.datetime.now(_dt.timezone.utc)).astimezone(ZoneInfo("America/New_York"))
    except Exception:                                     # noqa: BLE001
        ny = (now or _dt.datetime.now(_dt.timezone.utc)) - _dt.timedelta(hours=5)
    d = ny.date()
    if ny.hour < 16:                       # today's close has not printed yet
        d -= _dt.timedelta(days=1)
    while d.weekday() >= 5:                # Sat/Sun -> Friday
        d -= _dt.timedelta(days=1)
    return d.isoformat()


def dataset_dates():
    """{dataset: as_of} for every web/data/*.json that carries one, plus the
    newest session seen. The frontend needs a REFERENCE date to age a tab
    against: a file's own as_of says when it was built, but only knowing the
    latest session the platform holds turns that into "2 sessions behind".
    Read from the files themselves rather than from this run's log, so a tab
    refreshed out-of-band (run_options_fix.sh) is still reported correctly.

    Dates are taken as the leading 10 chars: most engines write a plain
    YYYY-MM-DD, fundamentals.json writes a full ISO timestamp. Only files that
    carry a settled session raise `latest` (see REF_EXEMPT / NO_CADENCE above).
    """
    dates, latest = {}, ""
    ceiling = settled_session()          # nothing may claim a session past this
    paths = sorted(glob.glob(os.path.join(WEB_DATA, "*.json")))
    paths.append(os.path.join(DIR, "data", "meta.json"))   # the panel's own session
    for path in paths:
        base = os.path.basename(path)[:-5]
        if base.startswith("run_status") or base in NO_CADENCE:
            continue
        try:
            with open(path, "r", errors="replace") as fh:
                doc = json.load(fh)
            # A file whose as_of is a research date but whose market fields are
            # rebuilt every close carries prices_as_of (compute.json, 2026-11-26:
            # as_of = the curated ledger's date, so it read "behind" forever and
            # catchup escalated it as stuck). Age such a file by its prices.
            as_of = doc.get("prices_as_of") or doc.get("as_of")
        except Exception:
            continue
        if dormant(doc):
            continue
        if not isinstance(as_of, str) or len(as_of) < 10:
            continue
        day = as_of[:10]
        if base != "meta":
            dates[base] = day
        # meta only ever RAISES the reference date; it never becomes a tab.
        # Snapshot / derived files are aged but never set the reference.
        if base not in REF_EXEMPT and latest < day <= ceiling:
            latest = day
    return dates, latest


def refresh_dates(status_path):
    """Rewrite only `dates` / `latest` inside an existing record.

    For the jobs that move datasets WITHOUT owning a run record (run_options.sh,
    run_picks.sh, run_gap.sh, a manual assemble). Until 2026-09-16 nothing between
    those jobs and deploy_public.sh re-read the files, so the live badge kept
    listing the options family a session behind files that had just been rebuilt
    and stamped "updated 9h ago" over a site republished at noon. The run
    narrative (state, times, warnings, datasets) is left exactly as written;
    `dates_refreshed` says when the map was last re-read.
    """
    if not os.path.exists(status_path):
        print(f"run_status: no {os.path.basename(status_path)} yet — nothing to refresh")
        return
    with open(status_path, "r", errors="replace") as fh:
        doc = json.load(fh)
    doc["dates"], doc["latest"] = dataset_dates()
    doc["dates_refreshed"] = iso(time.time())
    tmp = status_path + ".tmp"
    with open(tmp, "w") as fh:                 # atomic: a reader never sees a torn record
        json.dump(doc, fh, indent=2)
    os.replace(tmp, status_path)
    print(f"run_status: dates refreshed — newest session {doc['latest']}, "
          f"{len(doc['dates'])} datasets")


def main():
    ap = argparse.ArgumentParser()
    # both are required for a run record; --refresh-dates needs neither
    ap.add_argument("--state", choices=["running", "auto"])
    ap.add_argument("--started-epoch", type=float)
    ap.add_argument("--rc", type=int, default=0)
    ap.add_argument("--log", default="")
    ap.add_argument("--kind", choices=sorted(KINDS), default="nightly")
    # Only for reconstructing a record after the fact from a run's own log —
    # live runs omit it and the finish time is simply "now". Without it a
    # backfill would stamp the badge "just now" and claim data is fresher
    # than it is.
    ap.add_argument("--finished-epoch", type=float, default=None)
    ap.add_argument("--refresh-dates", action="store_true",
                    help="re-read every dataset's as_of into the existing record and exit")
    args = ap.parse_args()

    cfg      = KINDS[args.kind]
    STATUS   = cfg["status"]
    SUMMARY  = cfg["summary"]
    EXPECTED = cfg["expected"]
    LABEL    = cfg["label"]

    if args.refresh_dates:
        refresh_dates(STATUS)
        return
    if args.state is None or args.started_epoch is None:
        ap.error("--state and --started-epoch are required unless --refresh-dates")

    started = args.started_epoch

    if args.state == "running":
        _d, _l = dataset_dates()
        doc = {
            "state": "running", "started": iso(started), "finished": None,
            "duration_min": None, "warnings": 0, "warn_lines": [],
            "datasets": [], "expected": len(EXPECTED), "options_mode": None,
            "dates": _d, "latest": _l,
            "rc": None, "kind": args.kind, "label": LABEL,
            "note": f"{LABEL} in progress…",
        }
        with open(STATUS, "w") as fh:
            json.dump(doc, fh, indent=2)
        print("\U0001F504 %s started %s" % (LABEL, time.strftime("%H:%M", time.localtime(started))))
        return

    # ---- state == auto : finalize ----
    finished = args.finished_epoch if args.finished_epoch else time.time()
    dur_min = max(1, round((finished - started) / 60))
    warns, warn_lines = count_warnings(args.log)
    datasets = updated_since(started)
    data_dates, latest_session = dataset_dates()

    opt_mode = None
    m = re.search(r"mode:\s*(FAST|FULL)", run_text(args.log))
    if m:
        opt_mode = m.group(1)

    # the runner bailed on a closed market — that is a correct outcome, not a
    # failure. Without this the weekend badge reads "0/11 datasets · stale: …".
    # Accept both dash styles: run_all.sh writes an em dash, the India scripts
    # a double hyphen.
    skip_reason = ""
    m = re.search(r"^SKIP: market closed (?:—|--) ([^.]+)", run_text(args.log), re.M)
    if m:
        skip_reason = m.group(1).strip()

    if skip_reason:
        state, icon = "skipped", "🌙"
    elif args.rc != 0:
        state, icon = "failed", "❌"
    elif warns > 0:
        state, icon = "warn", "⚠️"
    else:
        state, icon = "ok", "✅"

    missing = [] if skip_reason else [d for d in EXPECTED if d not in datasets]
    if skip_reason:
        note = f"market closed — {skip_reason}; data left at last session"
    else:
        note = f"{len(datasets)}/{len(EXPECTED)} datasets updated"
        if opt_mode:
            note += f" · options {opt_mode}"
        note += f" · {warns} warning(s)"
        if missing:
            note += f" · stale: {', '.join(missing)}"

    doc = {
        "state": state, "started": iso(started), "finished": iso(finished),
        "duration_min": dur_min, "warnings": warns, "warn_lines": warn_lines,
        "datasets": datasets, "expected": len(EXPECTED), "missing": missing,
        "dates": data_dates, "latest": latest_session,
        "options_mode": opt_mode, "rc": args.rc,
        "kind": args.kind, "label": LABEL, "note": note,
    }
    with open(STATUS, "w") as fh:
        json.dump(doc, fh, indent=2)

    os.makedirs(os.path.dirname(SUMMARY), exist_ok=True)
    with open(SUMMARY, "a") as fh:
        fh.write(f"{iso(finished)}  {state:6}  {dur_min:>3}m  "
                 f"datasets={len(datasets)}/{len(EXPECTED)}  "
                 f"options={opt_mode or '-'}  warns={warns}  rc={args.rc}\n")

    # last stdout line = the macOS banner message
    if skip_reason:
        print(f"{icon} {LABEL} skipped — market closed ({skip_reason})")
    else:
        print(f"{icon} {LABEL} {state} in {dur_min}m · {len(datasets)}/{len(EXPECTED)} datasets "
              f"· options {opt_mode or '-'} · {warns} warn")


if __name__ == "__main__":
    main()
