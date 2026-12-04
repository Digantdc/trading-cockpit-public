"""IPO history — what kind of listing a row is: ipo · direct · spac · fpo · second_listing · reit_invit.

    kind_of(row, ctx) -> (kind, why)        ctx = KindContext.load() (local files only, no network)

Order (first match wins):
  1 CURATED          a hand-checked decision by row id (CURATED below, with the earlier listing as the reason)
  2 fpo              the name says FPO / follow-on / further public offer ("Vodafone Idea Limited - FPO")
  3 spac             is_spac (ipo_hist_common.is_spac: name, Korean 스팩, the US $10 unit shape)
  4 direct           is_direct (a US direct listing: every share a holder's, no lock-up — Nasdaq's deal overview)
  5 second_listing   a) A+H twin, dated: the row's line has an A-share / H-share twin in web/data/dup_lines.json
                        (`split` + `fallback`, the cockpit's share-class map) that listed ≥ TWIN_LEAD_DAYS before
                        this row — its own row in the IPO history is older, or it has no row since 2021-01-01 at
                        all (both markets' histories are complete since then, so it listed before). Catches China
                        Mobile / CNOOC / China Telecom A-shares, CATL / Midea / Hengrui H-shares, BeOne's STAR line.
                        A twin that listed later makes the LATER row the second listing, never this one.
                     b) Japan: a TSE listing with no issue price and no deal size — listed without a public
                        offering (a company already on Nagoya / Fukuoka / Sapporo, or a new holding company).
  6 reit_invit       is_reit (REIT, InvIT, J-REIT "Investment Corporation", K-REIT 리츠)
  7 ipo              everything else

Deliberately NOT automatic: dup_lines `symbols` (cross-listings) names only the market whose line was kept, not
when it listed — Tuya, Kanzhun, WeRide and Pony listed in New York FIRST and in Hong Kong later, yet the cockpit
keeps their Hong Kong line, so "a dup of another market" would misfile real IPOs. Those rows are decided in
CURATED instead, and candidates() lists every dup_lines cross-listing among IPO rows that CURATED does not decide
(build_ipo_history prints them as one INFO line so a new one gets a decision).
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402

KINDS = ("ipo", "direct", "spac", "fpo", "second_listing", "reit_invit")
TWIN_LEAD_DAYS = 30
DUP_LINES = config.WEB_DATA_DIR / "dup_lines.json"

_FPO_RE = re.compile(r"(?i)(?:^|[\s\-–(])FPO\b|\bfollow[- ]?on (?:public )?offer|\bfurther public offer")

# row id -> (kind, why). Checked by hand 2026-10-20; the reason names the earlier listing.
CURATED: dict[str, tuple[str, str]] = {
    # US ADS / US listings of companies already listed at home
    "us:SKHY": ("second_listing", "KRX-listed since 1996 (000660); US ADS 2026"),
    "us:VALN": ("second_listing", "Euronext Paris since 2013; Nasdaq ADS 2021"),
    "us:EVO": ("second_listing", "Frankfurt-listed since 1999; Nasdaq ADS 2021"),
    "us:ABVX": ("second_listing", "Euronext Paris since 2015; Nasdaq 2023"),
    "us:HSHP": ("second_listing", "Euronext Growth Oslo before its 2023 NYSE listing"),
    "us:ADUR": ("second_listing", "Canadian Securities Exchange-listed before its 2024 Nasdaq uplisting"),
    "us:AAPG": ("second_listing", "HKEX-listed since 2019 (6855); Nasdaq ADS 2025"),
    "us:HDL": ("second_listing", "HKEX-listed since 2022 (9658); Nasdaq 2024"),
    # Hong Kong listings of groups already listed in New York (secondary or dual-primary)
    "hk:02518": ("second_listing", "NYSE-listed since 2013 (ATHM)"),
    "hk:09888": ("second_listing", "Nasdaq-listed since 2005 (BIDU)"),
    "hk:09626": ("second_listing", "Nasdaq-listed since 2018 (BILI)"),
    "hk:09961": ("second_listing", "Nasdaq-listed since 2003 (TCOM)"),
    "hk:00013": ("second_listing", "AIM since 2006 and Nasdaq since 2016 (HCM)"),
    "hk:09868": ("second_listing", "NYSE-listed since 2020 (XPEV)"),
    "hk:02015": ("second_listing", "Nasdaq-listed since 2020 (LI)"),
    "hk:09898": ("second_listing", "Nasdaq-listed since 2014 (WB)"),
    "hk:02390": ("second_listing", "NYSE-listed since March 2021 (ZH)"),
    "hk:02391": ("second_listing", "NYSE-listed since March 2021 (TUYA)"),
    "hk:09896": ("second_listing", "NYSE-listed since 2020 (MNSO)"),
    "hk:03660": ("second_listing", "Nasdaq-listed since 2018 (QFIN)"),
    "hk:02525": ("second_listing", "Nasdaq-listed since 2023 (HSAI)"),
    "hk:02026": ("second_listing", "Nasdaq-listed since 2024 (PONY)"),
    "hk:00800": ("second_listing", "Nasdaq-listed since 2024 (WRD)"),
    # dup_lines cross-listings that ARE first listings (the cockpit keeps the later line)
    "us:TUYA": ("ipo", "first listing; Hong Kong followed in 2022"),
    "us:BZ": ("ipo", "first listing; Hong Kong followed in 2022"),
    "us:ZH": ("ipo", "first listing; Hong Kong followed in 2022"),
    "us:HSAI": ("ipo", "first listing; Hong Kong followed in 2025"),
    "us:WRD": ("ipo", "first listing; Hong Kong followed in 2025"),
    "us:PONY": ("ipo", "first listing; Hong Kong followed in 2025"),
    "us:ARIS": ("ipo", "first listing (dup_lines matches an unrelated Canadian line)"),
    "us:BLCO": ("ipo", "simultaneous NYSE + TSX IPO"),
    "hk:09638": ("ipo", "first listing; Euronext Milan followed in 2023"),
    "hk:02315": ("ipo", "first listing; STAR Market followed in 2025 (688796)"),
    "hk:02245": ("ipo", "first listing; Shenzhen followed in 2026 (001246)"),
}


def _norm_line(sym) -> str | None:
    return str(sym).strip().upper() if sym else None


def line_to_id(line) -> str | None:
    """A cockpit line symbol -> the IPO history id of that listing ('600941.SS' -> 'cn:600941',
    '941.HK' / '0941.HK' -> 'hk:00941', '000333.SZ' -> 'cn:000333')."""
    s = _norm_line(line)
    if not s or "." not in s:
        return None
    code, suf = s.rsplit(".", 1)
    if suf == "HK" and code.isdigit():
        return f"hk:{int(code):05d}"
    if suf in ("SS", "SZ", "BJ") and code.isdigit():
        return f"cn:{code}"
    return None


class KindContext:
    """What the rules need beyond the row: the A+H twin map, the cockpit line of each row, and the list
    date of each IPO history id. All injectable (tests)."""

    def __init__(self, twins=None, line_of=None, list_date_of=None, cross=None, history_since="2021-01-01"):
        self.twins = twins or {}                  # line -> [twin lines]
        self.line_of = line_of or {}              # row id -> cockpit line
        self.list_date_of = list_date_of or {}    # row id -> list date
        self.cross = cross or {}                  # dup_lines `symbols`: line -> kept market
        self.history_since = history_since

    @classmethod
    def load(cls, rows, sym_by_tv=None, dup_path=None):
        """From local files: web/data/dup_lines.json and the TradingView -> cockpit symbol joins."""
        twins, cross = {}, {}
        try:
            d = json.loads(Path(dup_path or DUP_LINES).read_text())
        except (OSError, ValueError):
            d = {}
        for h, v in (d.get("split") or {}).items():
            for a in (v or {}).get("twin") or []:
                twins.setdefault(_norm_line(h), set()).add(_norm_line(a))
                twins.setdefault(_norm_line(a), set()).add(_norm_line(h))
        for f in d.get("fallback") or []:
            if isinstance(f, dict) and f.get("h") and f.get("a"):
                twins.setdefault(_norm_line(f["h"]), set()).add(_norm_line(f["a"]))
                twins.setdefault(_norm_line(f["a"]), set()).add(_norm_line(f["h"]))
        cross = {_norm_line(k): v for k, v in (d.get("symbols") or {}).items()}
        if sym_by_tv is None:
            try:
                import fetch_fundamentals as ff
                sym_by_tv = ff.joins()[0]
            except (Exception, SystemExit):                         # noqa: BLE001 — no joins: only the code-based route
                sym_by_tv = {}
        line_of, list_date_of = {}, {}
        for r in rows:
            rid = r.get("id")
            if not rid:
                continue
            list_date_of[rid.split("@", 1)[0]] = min(r.get("list_date") or "9999",
                                                     list_date_of.get(rid.split("@", 1)[0], "9999"))
            line = sym_by_tv.get(r.get("tv_symbol")) if r.get("tv_symbol") else None
            if not line:
                line = _code_line(r)
            if line:
                line_of[rid] = _norm_line(line)
        return cls({k: sorted(v) for k, v in twins.items()}, line_of, list_date_of, cross)


def _code_line(r) -> str | None:
    """The cockpit line from the row's own code when the joins miss it (HK / CN only)."""
    cc, t = r.get("cc"), str(r.get("ticker") or "")
    if cc == "HK" and t.isdigit():
        return f"{int(t):04d}.HK"
    if cc == "CN" and t.isdigit() and len(t) == 6:
        return f"{t}.{'SS' if t.startswith('6') else 'SZ'}"
    return None


def _days(a, b) -> int:
    import datetime as dt
    return (dt.date.fromisoformat(b) - dt.date.fromisoformat(a)).days


def twin_earlier(row, ctx: KindContext) -> str | None:
    """Why the row is a second listing of an A+H twin that listed first, else None."""
    line = ctx.line_of.get(row.get("id"))
    day = row.get("list_date")
    if not line or not day:
        return None
    for tw in ctx.twins.get(line) or []:
        tid = line_to_id(tw)
        if not tid:
            continue
        tday = ctx.list_date_of.get(tid)
        if tday is None:
            if day >= ctx.history_since:
                return f"twin {tw} listed before {ctx.history_since[:4]} (no IPO row since)"
            continue
        if _days(tday, day) >= TWIN_LEAD_DAYS:
            return f"twin {tw} listed {tday}"
    return None


def kind_of(row, ctx: KindContext | None = None) -> tuple[str, str]:
    rid = row.get("id") or ""
    base = rid.split("@", 1)[0]
    if base in CURATED:
        return CURATED[base]
    name = f"{row.get('name') or ''} | {row.get('name_en') or ''}"
    if _FPO_RE.search(name):
        return "fpo", "name says FPO / follow-on"
    if row.get("is_spac"):
        return "spac", "SPAC"
    if row.get("is_direct"):
        return "direct", "direct listing (no offering)"
    if ctx is not None:
        why = twin_earlier(row, ctx)
        if why:
            return "second_listing", why
    if row.get("cc") == "JP" and row.get("issue_price") in (None, 0) and not row.get("deal_size_usd"):
        return "second_listing", "TSE listing without a public offering"
    if row.get("is_reit"):
        return "reit_invit", "REIT / InvIT"
    return "ipo", ""


def candidates(rows, ctx: KindContext) -> list[str]:
    """IPO rows whose line is a dup_lines cross-listing that CURATED does not decide (for a human)."""
    out = []
    for r in rows:
        rid = (r.get("id") or "").split("@", 1)[0]
        line = ctx.line_of.get(r.get("id"))
        if line and line in ctx.cross and rid not in CURATED and not twin_earlier(r, ctx):
            out.append(f"{rid} ({line}, kept {ctx.cross[line]})")
    return out
