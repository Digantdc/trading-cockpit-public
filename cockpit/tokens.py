"""cockpit/tokens.py — Claude token spend by category, from Claude Code's own
session logs.

WHY. Usage-limit stops have repeatedly interrupted long-running lanes (see
~/.claude/CLAUDE.md's token-efficiency directive). Before that directive can
be shown to be working, someone has to measure "working" — main-session vs
subagent spend, which weeks got expensive, and how much exploration is now
going through the cockpit CLI kit instead of raw file/app.js reads. This
walks every JSONL transcript under this project's Claude Code log directory
and answers exactly that, in one pass per file, without ever loading a whole
file into memory.

USAGE
  python3 -m cockpit.tokens
  python3 -m cockpit.tokens --since 2026-09-01 --top 10
  from cockpit.tokens import main; main(["--since", "2026-09-01"])

LOG LAYOUT (empirical, 2026-09-25 — read a handful of real files to confirm
before trusting this comment over the code):
  ~/.claude/projects/-Users-<you>-Trading-View/<session-uuid>.jsonl
      One line per transcript event. `type` is "assistant" (has `message.id`,
      `message.usage`, `message.content` with tool_use blocks) or "user" (tool
      results as `message.content` tool_result blocks, or the owner's own
      prompt text — never inspected here). `isSidechain` is true wherever a
      line belongs to a Task-tool subagent turn, whether that turn is
      recorded inline in this file (older runs) or...
  ~/.claude/projects/-Users-<you>-Trading-View/<session-uuid>/subagents/agent-*.jsonl
      ...in its own file (newer runs) — same `isSidechain: true`, same
      `sessionId` as the parent, plus an `agentId`. Either way, "main vs
      subagent" is read off `isSidechain`, not the file path, and a
      subagent's usage still rolls up into its parent session's total.
  .../subagents/workflows/wf_*/journal.jsonl
      A workflow engine's own event log (`{"type":"started","key":...}`) —
      no `message`/`usage` at all. iter_records() yields these lines like any
      other; they simply never match the `type == "assistant"` branch below,
      so they cost one skipped dict lookup each and nothing else.

IET ("input-token-equivalent"): input + 1.25x cache-write + 0.1x cache-read +
5x output. The weights track Anthropic's list-price ratios for Sonnet-class
models (cache write ~1.25x base input, cache read ~0.1x, output ~5x), so IET
is one comparable number across turns with very different cache/output
shapes — a cache-heavy exploration turn vs. a big-output write turn.

DEDUPE. Claude Code can write the same assistant message.id more than once
as a turn streams. Usage must be counted once per id, so each file keeps a
small dict of message.id -> latest usage (and the same discipline for
tool_result's tool_use_id, in case that repeats too) and only folds into the
running totals at end-of-file, bounding memory to one file's unique messages
at a time — never the whole 1.2GB corpus.

PRIVACY. This only ever prints tool NAMES, bash command PREFIXES, counts and
sums. It never prints message text, tool_result bodies, or full bash
commands — see _cmd_prefix().
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

from cockpit.settings import ROOT

PROJECTS_DIR = Path.home() / ".claude" / "projects" / re.sub(r"[^A-Za-z0-9]", "-", str(ROOT.parent))  # -Users-<you>-Trading-View

DEFAULT_TOP = 15
CMD_PREFIX_LEN = 60          # PRIVACY: never print a full bash command

# --------------------------------------------------------------------------
# IET
# --------------------------------------------------------------------------
W_CACHE_CREATE = 1.25
W_CACHE_READ = 0.10
W_OUTPUT = 5.0


def iet(usage: dict) -> float:
    """input + 1.25x cache_creation + 0.1x cache_read + 5x output. Missing/
    non-numeric fields count as 0 — a partially-populated usage dict (seen on
    some synthetic/error turns) must not raise."""
    def n(key):
        v = usage.get(key)
        return v if isinstance(v, (int, float)) else 0

    return (n("input_tokens")
            + W_CACHE_CREATE * n("cache_creation_input_tokens")
            + W_CACHE_READ * n("cache_read_input_tokens")
            + W_OUTPUT * n("output_tokens"))


# --------------------------------------------------------------------------
# Tool-result categorisation — a documented heuristic, not a schema. Checked
# in this exact order (first match wins) so that "cockpit CLI" — the one
# category this exists to track adoption of — is never swallowed by the more
# generic "pipeline runs" / "status checks" buckets a bare bin/cockpit call
# would otherwise also match.
# --------------------------------------------------------------------------
CAT_COCKPIT_CLI = "cockpit CLI"
CAT_APP_JS = "app.js navigation"
CAT_DATA_FILE = "data-file inspection"
CAT_WEB_RESEARCH = "web research"
CAT_MCP = "MCP"
CAT_AGENT = "agent launches"
CAT_PIPELINE = "pipeline runs"
CAT_STATUS = "status checks"
CAT_OTHER = "other exploration"

CATEGORY_ORDER = [CAT_COCKPIT_CLI, CAT_APP_JS, CAT_DATA_FILE, CAT_WEB_RESEARCH,
                   CAT_MCP, CAT_AGENT, CAT_PIPELINE, CAT_STATUS, CAT_OTHER]

_COCKPIT_CLI_RE = re.compile(r"bin/cockpit|-m\s+cockpit\b")
_APP_JS_RE = re.compile(r"\bapp\.js\b")
_DATA_FILE_RE = re.compile(r"(?:^|[\s\"'/])(?:web/)?data/")
_PIPELINE_RE = re.compile(r"\brun_\w+\.sh\b|\bpipeline/|\bengine_\w+\.py\b|"
                           r"deploy_public\.sh|\bbuild_\w+\.py\b|\brun_all\.sh\b")
_STATUS_RE = re.compile(r"\bstatus\b|\bbrief\b|launchctl\s+(list|print)|"
                         r"ops_status|qa_checks|\bpmset\b|\bps aux\b|tail\s+-.*log")
_WEB_TOOLS = {"WebFetch", "WebSearch"}
_AGENT_TOOLS = {"Agent", "Task"}


def _bash_command(tool_input) -> str:
    if isinstance(tool_input, dict):
        c = tool_input.get("command")
        if isinstance(c, str):
            return c
    return ""


def _path_text(tool_input) -> str:
    """Every string field on a tool_use input that could carry a path/command,
    joined for a single regex pass. Cheap: these inputs are small (a path, a
    pattern, a command string) — never the tool_result body."""
    if not isinstance(tool_input, dict):
        return ""
    parts = [_bash_command(tool_input)]
    for key in ("file_path", "path", "pattern", "glob", "notebook_path", "url"):
        v = tool_input.get(key)
        if isinstance(v, str):
            parts.append(v)
    return " ".join(parts)


def categorize(name: str, tool_input) -> str:
    name = name or ""
    text = _path_text(tool_input)
    cmd = _bash_command(tool_input)

    if _COCKPIT_CLI_RE.search(cmd):
        return CAT_COCKPIT_CLI
    if _APP_JS_RE.search(text):
        return CAT_APP_JS
    if _DATA_FILE_RE.search(text):
        return CAT_DATA_FILE
    if name in _WEB_TOOLS:
        return CAT_WEB_RESEARCH
    if name.startswith("mcp__"):
        return CAT_MCP
    if name in _AGENT_TOOLS:
        return CAT_AGENT
    if _PIPELINE_RE.search(cmd):
        return CAT_PIPELINE
    if _STATUS_RE.search(cmd):
        return CAT_STATUS
    return CAT_OTHER


def _cmd_prefix(cmd: str, n: int = CMD_PREFIX_LEN) -> str:
    """PRIVACY: a truncated, single-line command prefix — never the full
    command, never tool_result content. Not currently printed by main(), but
    kept as the one sanctioned way to surface a command if a future verbose
    mode needs it."""
    cmd = " ".join(cmd.split())
    return cmd if len(cmd) <= n else cmd[:n] + "..."


# --------------------------------------------------------------------------
# Pure parts — unit-tested on synthetic JSONL, no filesystem walk required.
# --------------------------------------------------------------------------

def iter_records(path: Path):
    """Yield one parsed dict per non-blank line. Parse failures (a workflow
    journal line in a different shape is valid JSON so this is really about a
    truncated final line) are skipped, never raised — this is best-effort
    telemetry, not a strict schema validator."""
    with path.open("r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:
                continue


def iso_week(ts: str) -> str | None:
    """"2026-07-24T13:35:09.104Z" -> "2026-W30" (ISO calendar week). None on
    anything unparsable rather than raising."""
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    y, w, _ = dt.isocalendar()
    return f"{y}-W{w:02d}"


def _zero_bucket() -> dict:
    return {"iet": 0.0, "input": 0, "output": 0, "cache_creation": 0, "cache_read": 0, "n": 0}


class Aggregate:
    """Accumulates the whole report. One instance per run; process_file()
    folds one file's deduped records into it and then forgets them."""

    def __init__(self):
        self.main = _zero_bucket()
        self.subagent = _zero_bucket()
        self.per_session: dict[str, dict] = defaultdict(
            lambda: {"iet": 0.0, "main_iet": 0.0, "subagent_iet": 0.0, "n": 0})
        self.per_week: dict[str, dict] = defaultdict(
            lambda: {"iet": 0.0, "main_iet": 0.0, "subagent_iet": 0.0, "n": 0, "sessions": set()})
        self.tool_categories: Counter = Counter()
        self.files_scanned = 0
        self.lines_seen = 0

    def add_usage(self, usage: dict, is_sidechain: bool, session_id, ts) -> None:
        val = iet(usage)
        bucket = self.subagent if is_sidechain else self.main
        bucket["iet"] += val
        bucket["input"] += usage.get("input_tokens") or 0
        bucket["output"] += usage.get("output_tokens") or 0
        bucket["cache_creation"] += usage.get("cache_creation_input_tokens") or 0
        bucket["cache_read"] += usage.get("cache_read_input_tokens") or 0
        bucket["n"] += 1

        if session_id:
            s = self.per_session[session_id]
            s["iet"] += val
            s["n"] += 1
            s["subagent_iet" if is_sidechain else "main_iet"] += val

        week = iso_week(ts)
        if week:
            w = self.per_week[week]
            w["iet"] += val
            w["n"] += 1
            w["subagent_iet" if is_sidechain else "main_iet"] += val
            if session_id:
                w["sessions"].add(session_id)

    def add_tool_result(self, category: str) -> None:
        self.tool_categories[category] += 1

    def top_sessions(self, n: int) -> list[tuple[str, dict]]:
        return sorted(self.per_session.items(), key=lambda kv: -kv[1]["iet"])[:n]

    def weekly_table(self) -> list[tuple[str, dict]]:
        rows = []
        for week, w in sorted(self.per_week.items()):
            row = dict(w)
            row["n_sessions"] = len(w["sessions"])
            row["avg_iet_per_session"] = (w["iet"] / row["n_sessions"]) if row["n_sessions"] else 0.0
            rows.append((week, row))
        return rows


def process_file(path: Path, since_ts: str | None, agg: Aggregate) -> None:
    """One streaming pass over `path`, folding deduped results into `agg`.
    `since_ts` is an ISO-8601 string compared lexically against each record's
    own `timestamp` — valid because every timestamp in these logs shares the
    same "...Z" UTC format, so string order == chronological order."""
    seen_msg: dict[str, tuple] = {}          # message.id -> (usage, is_sidechain, session_id, ts)
    seen_tool_use: dict[str, tuple] = {}     # tool_use_id -> (name, input)
    seen_tool_result: set[str] = set()

    for rec in iter_records(path):
        agg.lines_seen += 1
        ts = rec.get("timestamp")
        if since_ts and (not ts or ts < since_ts):
            continue
        rtype = rec.get("type")
        msg = rec.get("message")
        if not isinstance(msg, dict):
            continue

        if rtype == "assistant":
            mid = msg.get("id")
            usage = msg.get("usage")
            if mid and isinstance(usage, dict):
                seen_msg[mid] = (usage, bool(rec.get("isSidechain")), rec.get("sessionId"), ts)
            content = msg.get("content")
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "tool_use":
                        tid = block.get("id")
                        if tid:
                            seen_tool_use[tid] = (block.get("name") or "", block.get("input"))
        elif rtype == "user":
            content = msg.get("content")
            if isinstance(content, list):
                for block in content:
                    if isinstance(block, dict) and block.get("type") == "tool_result":
                        tid = block.get("tool_use_id")
                        if tid and tid not in seen_tool_result:
                            seen_tool_result.add(tid)
                            name, tinput = seen_tool_use.get(tid, ("", None))
                            agg.add_tool_result(categorize(name, tinput))

    for usage, is_side, sess, mts in seen_msg.values():
        agg.add_usage(usage, is_side, sess, mts)
    agg.files_scanned += 1


def _file_may_have_since(path: Path, since_dt) -> bool:
    """mtime is always >= every timestamp written inside the file, so if
    mtime is already before `since_dt` nothing in the file can qualify —
    skip opening it at all. Correct, not approximate: a false negative would
    need a line dated after the file's own last write."""
    if since_dt is None:
        return True
    try:
        mtime = datetime.fromtimestamp(path.stat().st_mtime, tz=timezone.utc)
    except OSError:
        return True
    return mtime >= since_dt


def run(projects_dir: Path, since: str | None = None) -> tuple[Aggregate, float]:
    since_ts = f"{since}T00:00:00.000Z" if since else None
    since_dt = None
    if since:
        since_dt = datetime.strptime(since, "%Y-%m-%d").replace(tzinfo=timezone.utc)

    agg = Aggregate()
    t0 = time.monotonic()
    for path in sorted(projects_dir.glob("**/*.jsonl")):
        if not _file_may_have_since(path, since_dt):
            continue
        try:
            process_file(path, since_ts, agg)
        except OSError:
            continue
    elapsed = time.monotonic() - t0
    return agg, elapsed


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _fmt_iet(x: float) -> str:
    return f"{x:,.0f}"


def _line(cells) -> str:
    """cells: [(text, width, align)] -> one row, columns joined by >=2 literal
    spaces regardless of content width. Real IET figures run into the
    hundreds of millions / low billions, which blows past any fixed width
    chosen for readability — right-justifying into that width alone (no
    separator) then reads as one run-on number, so the join is what actually
    guarantees a visible gap, not the width."""
    parts = []
    for text, width, align in cells:
        text = str(text)
        parts.append(text.rjust(width) if align == "r" else text.ljust(width))
    return "  ".join(parts)


def _print_report(agg: Aggregate, elapsed: float, top: int) -> None:
    print(f"scanned {agg.files_scanned} file(s), {agg.lines_seen:,} line(s) in {elapsed:.1f}s")

    print("\ntotals (IET = input + 1.25x cache-write + 0.1x cache-read + 5x output)")
    print(_line([("", 10, "l"), ("messages", 9, "r"), ("IET", 16, "r"), ("input", 16, "r"),
                 ("output", 14, "r"), ("cache_w", 14, "r"), ("cache_r", 16, "r")]))
    for label, b in (("main", agg.main), ("subagent", agg.subagent)):
        print(_line([(label, 10, "l"), (b["n"], 9, "r"), (_fmt_iet(b["iet"]), 16, "r"),
                      (f"{b['input']:,}", 16, "r"), (f"{b['output']:,}", 14, "r"),
                      (f"{b['cache_creation']:,}", 14, "r"), (f"{b['cache_read']:,}", 16, "r")]))
    combined = agg.main["iet"] + agg.subagent["iet"]
    print(_line([("combined", 10, "l"), ("", 9, "r"), (_fmt_iet(combined), 16, "r")]))

    print("\nIET per session by ISO week")
    print(_line([("week", 9, "l"), ("sessions", 9, "r"), ("IET", 16, "r"), ("avg/session", 14, "r")]))
    for week, w in agg.weekly_table():
        print(_line([(week, 9, "l"), (w["n_sessions"], 9, "r"), (_fmt_iet(w["iet"]), 16, "r"),
                      (_fmt_iet(w["avg_iet_per_session"]), 14, "r")]))

    print(f"\ntop {top} session(s) by IET")
    print(_line([("session", 36, "l"), ("IET", 14, "r"), ("main", 14, "r"),
                 ("subagent", 14, "r"), ("msgs", 7, "r")]))
    for sess, s in agg.top_sessions(top):
        print(_line([(sess, 36, "l"), (_fmt_iet(s["iet"]), 14, "r"), (_fmt_iet(s["main_iet"]), 14, "r"),
                      (_fmt_iet(s["subagent_iet"]), 14, "r"), (s["n"], 7, "r")]))

    print("\ntool-result volume by category")
    total_tools = sum(agg.tool_categories.values()) or 1
    for cat in CATEGORY_ORDER:
        n = agg.tool_categories.get(cat, 0)
        print(_line([(cat, 24, "l"), (n, 7, "r"), (f"{100.0 * n / total_tools:5.1f}%", 7, "r")]))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="cockpit tokens",
                                 description="Claude token spend by category from session logs.")
    ap.add_argument("--since", default=None, help="YYYY-MM-DD — only records at/after this date")
    ap.add_argument("--top", type=int, default=DEFAULT_TOP, help=f"sessions shown in the ranking (default {DEFAULT_TOP})")
    a = ap.parse_args(argv)

    if a.since:
        try:
            datetime.strptime(a.since, "%Y-%m-%d")
        except ValueError:
            print(f"tokens: --since must be YYYY-MM-DD, got {a.since!r}", file=sys.stderr)
            return 2

    if not PROJECTS_DIR.is_dir():
        print(f"tokens: no such directory: {PROJECTS_DIR}", file=sys.stderr)
        return 2

    agg, elapsed = run(PROJECTS_DIR, a.since)
    if agg.files_scanned == 0:
        print("tokens: no .jsonl files matched — nothing to report", file=sys.stderr)
        return 2

    _print_report(agg, elapsed, a.top)
    return 0


if __name__ == "__main__":
    sys.exit(main())
