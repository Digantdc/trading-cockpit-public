"""usage.py — who used markets.digantdc.com, for how long, and which tabs (2026-10-21).

Write side: web/usage.js (beacon) → POST /api/usage (pipeline/seo_edge/functions/api/usage.js) → D1 "cockpit-usage".
Read side (this module): one `wrangler d1 execute --remote --json` call through wrangler's own login, summarised
into state/usage/usage_stats.json (reused for CACHE_S seconds) and shown at localhost:8799/usage
(cockpit/templates/usage.html via cockpit/serve_routes.py).

    bin/cockpit usage                 text summary (cache if < 10 min old)
    bin/cockpit usage --refresh       force a fresh pull
    bin/cockpit usage --days 14       window for the daily table (default 30)
    bin/cockpit usage --json          print the JSON the page reads

Days are Singapore dates (the beacon's server stamps them in SGT). "People" = distinct random browser ids, so one
person on two browsers counts twice and a cleared localStorage makes a new person. Engaged minutes count only while
the tab is visible and the person touched it within the last minute.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

from cockpit.settings import ROOT

DB_NAME = "cockpit-usage"
STATE_DIR = ROOT / "state" / "usage"
STATS_FILE = STATE_DIR / "usage_stats.json"
CACHE_S = 10 * 60
SGT = dt.timezone(dt.timedelta(hours=8))
WRANGLER_PATHS = ("/opt/homebrew/bin/wrangler", "/usr/local/bin/wrangler")


def _wrangler() -> str | None:
    w = shutil.which("wrangler")
    if w:
        return w
    for p in WRANGLER_PATHS:
        if Path(p).exists():
            return p
    return None


# Suspected bots (2026-12-04). JS-rendering crawlers with a normal Chrome user agent get past the beacon's UA filter:
# the 12-03 crawl logged 799 "people", 716 of them exactly one 5-second tick, no referrer, desktop, each landing on a
# different SEO page. A session counts as a suspected bot when ALL hold: one view or none, at most BOT_MAX_SECS engaged
# seconds, no referrer, desktop, and it started on an SEO page (not the Cockpit at "/"). Raw rows stay in D1; the
# filter is applied at read time only, so the rule can change without losing data. A real person who opens a search
# page and leaves within 10 s is dropped too — that visit carries no engagement either way.
BOT_MAX_SECS = 10
BOT_SIDS = (f"SELECT sid FROM ev GROUP BY sid HAVING SUM(view)<=1 AND SUM(secs)<={BOT_MAX_SECS} "
            "AND MAX(ref)='' AND MAX(device)='desktop' AND MAX(entry) NOT IN ('','/')")
HUMAN_SRC = f"(SELECT * FROM ev WHERE sid NOT IN ({BOT_SIDS}))"
N_STMTS = 11

# Where a session came from (2026-12-04): referrer host, or utm:<tag> when the beacon saw no referrer but a campaign tag.
import re as _re
SOURCE_GROUPS = (
    ("AI assistant", _re.compile(r"chatgpt|openai|perplexity|claude|anthropic|gemini\.google|bard\.google|copilot|"
                                 r"meta\.ai|grok|(^|\.)x\.ai|you\.com|phind|poe\.com|deepseek|mistral|kagi|duck\.ai|"
                                 r"qwen|kimi|doubao|manus")),
    ("Search", _re.compile(r"google\.|bing\.|yahoo\.|duckduckgo|baidu|yandex|ecosia|brave|naver|startpage|qwant")),
    ("Social / chat", _re.compile(r"(^|\.)x\.com|t\.co$|twitter|facebook|linkedin|lnkd|reddit|teams|slack|discord|"
                                  r"telegram|whatsapp|instagram|youtube|threads|bsky|substack")),
)


def source_group(ref: str) -> str:
    r = (ref or "").lower()
    if not r:
        return "Direct / unknown"
    for name, rx in SOURCE_GROUPS:
        if rx.search(r):
            return name
    return "Other sites"


def _sql(days: int, src: str = "ev") -> str:
    """The query set over `src` (the raw table, or HUMAN_SRC for the bot-filtered view)."""
    today = dt.datetime.now(SGT).date()
    d_n = (today - dt.timedelta(days=days - 1)).isoformat()
    d7 = (today - dt.timedelta(days=6)).isoformat()
    T = src
    return "; ".join([
        f"SELECT day, COUNT(DISTINCT uid) people, COUNT(DISTINCT CASE WHEN newu=1 THEN uid END) new_people, "
        f"COUNT(DISTINCT sid) sessions, SUM(view) views, SUM(secs) secs FROM {T} e WHERE day>='{d_n}' GROUP BY day ORDER BY day",
        f"SELECT route, SUM(view) views, COUNT(DISTINCT uid) people, COUNT(DISTINCT sid) sessions, SUM(secs) secs "
        f"FROM {T} e WHERE day>='{d7}' GROUP BY route ORDER BY secs DESC LIMIT 40",
        f"SELECT route, SUM(view) views, COUNT(DISTINCT uid) people, COUNT(DISTINCT sid) sessions, SUM(secs) secs "
        f"FROM {T} e WHERE day>='{d_n}' GROUP BY route ORDER BY secs DESC LIMIT 40",
        f"SELECT entry, COUNT(DISTINCT sid) sessions, COUNT(DISTINCT uid) people FROM {T} e WHERE day>='{d_n}' AND entry<>'' "
        f"GROUP BY entry ORDER BY sessions DESC LIMIT 25",
        f"SELECT ref, COUNT(DISTINCT sid) sessions, COUNT(DISTINCT uid) people, SUM(secs) secs FROM {T} e "
        f"WHERE day>='{d_n}' AND ref<>'' GROUP BY ref ORDER BY sessions DESC LIMIT 200",
        f"SELECT country, COUNT(DISTINCT uid) people, COUNT(DISTINCT sid) sessions, SUM(secs) secs FROM {T} e "
        f"WHERE day>='{d_n}' GROUP BY country ORDER BY people DESC LIMIT 25",
        f"SELECT device, COUNT(DISTINCT uid) people, COUNT(DISTINCT sid) sessions, SUM(secs) secs FROM {T} e "
        f"WHERE day>='{d_n}' GROUP BY device ORDER BY people DESC",
        f"SELECT sid, MIN(day) day, SUM(secs) secs, SUM(view) views FROM {T} e WHERE day>='{d_n}' GROUP BY sid LIMIT 5000",
        f"SELECT uid, COUNT(DISTINCT day) days, MIN(day) first_day, MAX(day) last_day, SUM(secs) secs FROM {T} e "
        f"WHERE day>='{d_n}' GROUP BY uid LIMIT 5000",
        f"SELECT COUNT(*) rows, MIN(day) first_day, MAX(day) last_day, COUNT(DISTINCT uid) people FROM {T} e",
        f"SELECT CASE WHEN e IN ('','/') THEN 'cockpit' ELSE 'search page' END kind, COUNT(*) sessions, "
        f"COUNT(DISTINCT uid) people, SUM(v>=2) multi_tab, SUM(s>=60) stayed_1m, SUM(s) secs FROM "
        f"(SELECT sid, MAX(uid) uid, MAX(entry) e, SUM(view) v, SUM(secs) s FROM {T} x WHERE day>='{d_n}' GROUP BY sid) "
        f"GROUP BY kind ORDER BY sessions DESC",
    ])


def fetch(days: int) -> list[list[dict]]:
    """Run both query sets (bot-filtered first, then all traffic) in one call; one row list per statement."""
    w = _wrangler()
    if not w:
        raise RuntimeError("wrangler not found (brew install wrangler; it must be logged in)")
    env = dict(os.environ)
    env["PATH"] = "/opt/homebrew/bin:/usr/local/bin:" + env.get("PATH", "")
    env.setdefault("HOME", str(Path.home()))
    p = subprocess.run([w, "d1", "execute", DB_NAME, "--remote", "--json", "--command", _sql(days, HUMAN_SRC) + "; " + _sql(days)],
                       capture_output=True, text=True, timeout=120, cwd=str(ROOT), env=env)
    out = p.stdout
    i = out.find("[")
    if p.returncode != 0 or i < 0:
        raise RuntimeError((p.stderr or out).strip()[-400:] or f"wrangler rc={p.returncode}")
    res = json.loads(out[i:])
    return [r.get("results") or [] for r in res]


def _median_min(secs_list) -> float:
    vals = [s for s in secs_list if s is not None]
    return round(statistics.median(vals) / 60, 1) if vals else 0.0


def summarise(parts: list[list[dict]], days: int) -> dict:
    daily, r7, r30, entries, refs, countries, devices, sessions, people, totals, landing = (parts + [[]] * N_STMTS)[:N_STMTS]
    today = dt.datetime.now(SGT).date()
    by_day = {d["day"]: d for d in daily}
    d7 = (today - dt.timedelta(days=6)).isoformat()

    def window(day_from: str | None, day_to: str | None = None) -> dict:
        ss = [s for s in sessions if (not day_from or s["day"] >= day_from) and (not day_to or s["day"] <= day_to)]
        pp = [p for p in people if (not day_from or p["last_day"] >= day_from) and (not day_to or p["first_day"] <= day_to)]
        rows = [d for d in daily if (not day_from or d["day"] >= day_from) and (not day_to or d["day"] <= day_to)]
        n_people = len(pp)
        secs = sum(int(s["secs"] or 0) for s in ss)
        return {
            "people": n_people,
            "new_people": sum(int(d["new_people"] or 0) for d in rows),
            "sessions": len(ss),
            "views": sum(int(d["views"] or 0) for d in rows),
            "minutes": round(secs / 60, 1),
            "min_per_person": round(secs / 60 / n_people, 1) if n_people else 0.0,
            "median_session_min": _median_min([int(s["secs"] or 0) for s in ss]),
        }

    t = today.isoformat()
    y = (today - dt.timedelta(days=1)).isoformat()
    win = {
        "today": window(t, t),
        "yesterday": window(y, y),
        "7d": window(d7),
        f"{days}d": window((today - dt.timedelta(days=days - 1)).isoformat()),
    }
    # people in the window seen on two or more different days
    returners = sum(1 for p in people if int(p["days"] or 0) >= 2)
    for r in (r7, r30):
        for row in r:
            s, n = int(row["secs"] or 0), int(row["sessions"] or 0)
            row["minutes"] = round(s / 60, 1)
            row["min_per_session"] = round(s / 60 / n, 1) if n else 0.0
    for row in daily:
        row["minutes"] = round(int(row["secs"] or 0) / 60, 1)
        row["min_per_person"] = round(int(row["secs"] or 0) / 60 / int(row["people"] or 1), 1)
    for row in countries + devices + landing + refs:
        row["minutes"] = round(int(row["secs"] or 0) / 60, 1)
    # sessions by source group; Direct = every session in the window that carried no referrer or tag
    groups: dict[str, dict] = {}
    for row in refs:
        row["group"] = source_group(row["ref"])
        g = groups.setdefault(row["group"], {"group": row["group"], "sessions": 0, "visitors": 0, "minutes": 0.0, "sites": []})
        g["sessions"] += int(row["sessions"] or 0)
        g["visitors"] += int(row["people"] or 0)
        g["minutes"] = round(g["minutes"] + row["minutes"], 1)
        g["sites"].append(row["ref"])
    n_sess = len(sessions)
    referred = sum(g["sessions"] for g in groups.values())
    groups["Direct / unknown"] = {"group": "Direct / unknown", "sessions": max(0, n_sess - referred), "visitors": None,
                                  "minutes": None, "sites": []}
    order = ["AI assistant", "Search", "Social / chat", "Other sites", "Direct / unknown"]
    sources = [dict(groups[k], sites=", ".join(groups[k]["sites"][:6])) if k in groups else
               {"group": k, "sessions": 0, "visitors": 0, "minutes": 0.0, "sites": ""} for k in order]
    # fill the daily table so quiet days show as zero rows, newest first
    full = []
    for i in range(days):
        d = (today - dt.timedelta(days=i)).isoformat()
        full.append(by_day.get(d) or {"day": d, "people": 0, "new_people": 0, "sessions": 0, "views": 0,
                                       "secs": 0, "minutes": 0.0, "min_per_person": 0.0})
    tot = totals[0] if totals else {}
    yd, wk = win["yesterday"], win["7d"]
    top7 = r7[0]["route"] if r7 else "—"
    dau7 = round(sum(int(d["people"] or 0) for d in daily if d["day"] >= d7 and d["day"] < t) / 6, 1) if daily else 0
    verdict = (f"Yesterday {yd['people']} people ({yd['new_people']} new), median session {yd['median_session_min']} min, "
               f"most time on {top7}. Last 7 days: {wk['people']} people, {dau7} a day on average, "
               f"{returners} of the {days}-day people came back on another day.")
    return {
        "as_of": dt.datetime.now(SGT).strftime("%Y-%m-%d %H:%M SGT"),
        "days": days,
        "verdict": verdict,
        "windows": win,
        "returners": returners,
        "dau7": dau7,
        "daily": full,
        "routes_7d": r7,
        f"routes_{days}d": r30,
        "entries": entries,
        "referrers": refs,
        "countries": countries,
        "devices": devices,
        "landing": landing,
        "sources": sources,
        "totals": {"rows": int(tot.get("rows") or 0), "first_day": tot.get("first_day"), "last_day": tot.get("last_day"),
                   "people_all_time": int(tot.get("people") or 0)},
    }


def combine(parts: list[list[dict]], days: int) -> dict:
    """Humans view at the top level (what the page and verdict lead with), all traffic under "all", bots per day."""
    hum = summarise(parts[:N_STMTS], days)
    allv = summarise(parts[N_STMTS:2 * N_STMTS], days)
    a_by = {d["day"]: d for d in allv["daily"]}
    for d in hum["daily"]:
        a = a_by.get(d["day"]) or {}
        d["all_people"] = int(a.get("people") or 0)
        d["bots"] = max(0, d["all_people"] - int(d["people"] or 0))
    hw, aw = hum["windows"], allv["windows"]
    for k in hw:
        hw[k]["all_people"] = (aw.get(k) or {}).get("people", 0)
        hw[k]["bots"] = max(0, hw[k]["all_people"] - hw[k]["people"])
    yd = hw["yesterday"]
    search = next((r for r in hum["landing"] if r["kind"] == "search page"), None)
    funnel = (f" From search pages: {search['sessions']} sessions, {search['multi_tab']} opened a 2nd tab, "
              f"{search['stayed_1m']} stayed 1 min+." if search else "")
    ai = next((g for g in hum["sources"] if g["group"] == "AI assistant"), {"sessions": 0})
    ai_txt = (f" AI assistants sent {ai['sessions']} sessions in {days} days ({ai.get('sites') or '—'})." if ai["sessions"]
              else f" AI assistants (ChatGPT, Perplexity, Claude, Gemini, Copilot…) sent none in {days} days.")
    hum["verdict"] = (f"Yesterday {yd['people']} likely people ({yd['bots']} suspected bots filtered out of "
                      f"{yd['all_people']}). " + hum["verdict"].split(". ", 1)[1] + funnel + ai_txt)
    hum["view"] = "humans"
    hum["bot_rule"] = (f"one view or none, ≤{BOT_MAX_SECS} s engaged, no referrer, desktop, landed on an SEO page")
    hum["all"] = {k: allv[k] for k in ("verdict", "windows", "daily", "routes_7d", f"routes_{days}d", "entries",
                                        "referrers", "countries", "devices", "landing", "sources", "totals", "returners", "dau7")}
    return hum


def load_cached() -> dict | None:
    try:
        return json.loads(STATS_FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def refresh(days: int = 30, force: bool = False) -> dict:
    """The stats dict: the cached file when it is fresh and the same window, else a new pull (errors keep the cache)."""
    cached = load_cached()
    if cached and not force and cached.get("days") == days:
        try:
            if time.time() - STATS_FILE.stat().st_mtime < CACHE_S:
                return cached
        except OSError:
            pass
    try:
        stats = combine(fetch(days), days)
    except Exception as e:  # wrangler missing, offline, token expired — keep the last good numbers, say why
        stats = dict(cached or {"days": days, "daily": [], "windows": {}, "verdict": ""})
        stats["error"] = f"{type(e).__name__}: {e}"
        stats["as_of"] = stats.get("as_of") or "—"
        return stats
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    tmp = STATS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(stats, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STATS_FILE)
    return stats


def stats_json_bytes(force: bool = False, days: int = 30) -> bytes:
    return json.dumps(refresh(days, force), ensure_ascii=False).encode("utf-8")


def text_summary(s: dict) -> str:
    w = s.get("windows") or {}
    lines = [f"SITE USAGE  markets.digantdc.com  as of {s.get('as_of')}" + (f"  [ERROR {s['error']}]" if s.get("error") else ""),
             s.get("verdict") or "(no data yet)", ""]
    lines.append(f"{'window':<10}{'people':>7}{'bots':>6}{'new':>5}{'sessions':>9}{'views':>7}{'min/person':>11}{'median':>8}")
    for k, v in w.items():
        lines.append(f"{k:<10}{v['people']:>7}{v.get('bots', ''):>6}{v['new_people']:>5}{v['sessions']:>9}{v['views']:>7}"
                     f"{v['min_per_person']:>11}{v['median_session_min']:>8}")
    if s.get("sources"):
        lines.append("")
        lines.append(f"{'source (window)':<18}{'sessions':>9}  sites")
        for g in s["sources"]:
            lines.append(f"{g['group']:<18}{g['sessions']:>9}  {g.get('sites') or ''}")
    if s.get("landing"):
        lines.append("")
        lines.append(f"{'landed on':<14}{'sessions':>9}{'people':>7}{'2+ tabs':>8}{'1 min+':>8}{'minutes':>9}")
        for r in s["landing"]:
            lines.append(f"{r['kind']:<14}{r['sessions']:>9}{r['people']:>7}{r['multi_tab']:>8}{r['stayed_1m']:>8}{r['minutes']:>9}")
    lines.append("")
    lines.append(f"{'tab (7 days)':<22}{'people':>7}{'views':>7}{'minutes':>9}{'min/sess':>9}")
    for r in (s.get("routes_7d") or [])[:12]:
        lines.append(f"{r['route']:<22}{r['people']:>7}{r['views']:>7}{r['minutes']:>9}{r['min_per_session']:>9}")
    lines.append("")
    lines.append("day        people  bots  new  sessions  minutes")
    for d in (s.get("daily") or [])[:10]:
        lines.append(f"{d['day']}  {d['people']:>6}{d.get('bots', ''):>6}{d['new_people']:>5}{d['sessions']:>10}{d['minutes']:>9}")
    lines.append("")
    if s.get("bot_rule"):
        lines.append(f"people = likely humans; suspected bot session = {s['bot_rule']} (all traffic: --json → .all)")
    lines.append("page: http://localhost:8799/usage   (refresh: bin/cockpit usage --refresh)")
    return "\n".join(lines)


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    force = "--refresh" in argv
    as_json = "--json" in argv
    days = 30
    if "--days" in argv:
        try:
            days = max(2, min(365, int(argv[argv.index("--days") + 1])))
        except (IndexError, ValueError):
            print("usage: bin/cockpit usage [--refresh] [--days N] [--json]", file=sys.stderr)
            return 2
    s = refresh(days, force)
    print(json.dumps(s, ensure_ascii=False, indent=1) if as_json else text_summary(s))
    return 1 if s.get("error") else 0


if __name__ == "__main__":
    sys.exit(main())
