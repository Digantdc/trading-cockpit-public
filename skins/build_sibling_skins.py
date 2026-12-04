#!/usr/bin/env python3
"""Skins for the Cockpit's sibling dashboards — Bonds & Credit and the Nation Tracker.

    python3 skins/build_sibling_skins.py build     # validate, then write <site>/web/skins.css + copy web/skins.js
    python3 skins/build_sibling_skins.py check     # validate + confirm the written files are current; exit 1 on a failure
    python3 skins/build_sibling_skins.py report    # the measured table for every site x skin x mode

WHAT IT DOES. The Cockpit's six skins are mapped onto each sibling's own colour tokens, so one
`dash-skin` choice (localStorage, shared by the three sites on the public domain) re-tints all
three. Nothing is copied by hand and nothing of the Cockpit's is edited:
  * palette   build_skins.SKINS + build_skins.derive(mode, seed)  (imported — the source of truth)
  * Classic   read from the site's own web/styles.css: light = `:root`, dark = `:root[data-theme="dark"]`
  * decor     skins/skins.base.css (plumbing, backdrop layer, keyframes, per-skin character, picker),
              read and transformed with a small brace-matching parser
  * chrome    skins/siblings.base.css (hand-written: glass header/main/footer, brand title, fonts,
              the skin button matched to the site's .themebtn, shapes), transformed the same way
  * picker    web/skins.js copied byte for byte (it is already site-agnostic)

TOKEN MAP (sibling token <- Cockpit palette), per mode:
  * the obvious pairs, DIRECT below: panel2 = thead, line = border, rowline = row-border,
    green = bull, red = bear, blue = blue-chip (the skin's info ink), hover = hover …
  * RELATE: line2, dim, track, grid, zero, hl, tip-bg, mapbg are placed between two skin tokens at
    the share the site's own Classic uses (least-squares fit on the Classic pair, per mode) —
    "the same way Classic relates them". The fit residual is printed by `report`.
  * HUES: violet, orange, deepred, cyan have no Cockpit seed: the site's Classic colour, its
    lightness walked (hue kept) until it holds on the skin's panel and panel2.
  * gate-* (the Bonds column-band tags): walked to 4.5:1 on the header band, like the Cockpit's segs.
  * --is-light is never set: a skin keeps the polarity the Auto / Light / Dark button chose.
Each block also carries the Cockpit-named tokens the shared decor and picker read (--border,
--accent-soft, --ground, --glass, --fx-N, --tile-art …), and a Classic alias block styles the
picker when no skin is on; `check` fails if any of those names is already used by the site.

DARK. The siblings apply dark under :root[data-theme="dark"] AND, in Auto (no attribute), under
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) }. Every rule whose
selector puts [data-theme="dark"] on :root — token blocks and decor alike — gets a twin in that
media query, same specificity, right after it, so it still beats the skin's light block.

CHECKS (modelled on build_skins.validate): polarity; text / muted / dim on panel, panel2, wells,
row hover and the glass chrome (over the ground and over the strongest backdrop colour) — each
floor is the stricter of an absolute one (dim >= 3.0) and what skins/audit.js asks (no worse than
Classic on the same surface by more than 0.25, capped at 4.5:1); every ink on panel and panel2
and on its own chip tint; gate tags on the header band; green / red / amber stay in their hue
families and the accent clear of them; chart hues stay as distinguishable as Classic keeps them.
The same floors drive the walks, so a check can only fail if a walk cannot reach its floor.
"""
import json
import os
import re
import shutil
import sys
from itertools import combinations
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import build_skins as bs  # noqa: E402  (palette, derive, colour maths — never edited from here)

COCKPIT = HERE.parent                      # sp500-dashboard/
ESTATE = COCKPIT.parent                    # Trading View/
SITES = {
    "bonds": dict(name="Bonds & Credit", web=ESTATE / "bonds-dashboard" / "web"),
    "nation": dict(name="Nation Tracker", web=ESTATE / "sg-nation-tracker" / "web"),
}
SKINS_JS = COCKPIT / "web" / "skins.js"
BASE_CSS = HERE / "skins.base.css"
CHROME_CSS = HERE / "siblings.base.css"

# ───────────────────────── a small brace-matching CSS reader ─────────────────────────
# Nodes: ("comment", text) | ("stmt", text) | ("rule", prelude, body) | ("raw", prelude, body)
#        | ("block", prelude, [children]).  "block" = a conditional group (@media, @supports …) whose
# children are parsed; "raw" = any other at-rule with a block (@keyframes …), kept verbatim.
GROUPS = ("@media", "@supports", "@container", "@layer", "@document")


def _skip_string(t, i):
    q, i = t[i], i + 1
    while i < len(t) and t[i] != q:
        i += 2 if t[i] == "\\" else 1
    return i + 1


def _match_brace(t, i):
    """t[i] is '{' — index of its matching '}' (strings and comments honoured)."""
    depth, n = 0, len(t)
    while i < n:
        c = t[i]
        if c in "\"'":
            i = _skip_string(t, i)
            continue
        if t.startswith("/*", i):
            i = t.index("*/", i + 2) + 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise ValueError("unbalanced '{' in CSS")


def css_parse(t):
    nodes, i, n = [], 0, len(t)
    while i < n:
        while i < n and t[i].isspace():
            i += 1
        if i >= n:
            break
        if t.startswith("/*", i):
            j = t.index("*/", i + 2) + 2
            nodes.append(("comment", t[i:j]))
            i = j
            continue
        j = i
        while j < n and t[j] not in "{;}":
            if t[j] in "\"'":
                j = _skip_string(t, j)
                continue
            if t.startswith("/*", j):
                j = t.index("*/", j + 2) + 2
                continue
            j += 1
        if j >= n:
            raise ValueError(f"CSS ends inside a statement: {t[i:i + 60]!r}")
        if t[j] == "}":
            raise ValueError(f"unbalanced '}}' in CSS near {t[max(0, j - 60):j]!r}")
        if t[j] == ";":
            nodes.append(("stmt", t[i:j + 1].strip()))
            i = j + 1
            continue
        k = _match_brace(t, j)
        prelude, body = " ".join(t[i:j].split()), t[j + 1:k]
        low = prelude.lower()
        if low.startswith(GROUPS):
            nodes.append(("block", prelude, css_parse(body)))
        elif low.startswith("@"):
            nodes.append(("raw", prelude, body))
        else:
            nodes.append(("rule", prelude, body))
        i = k + 1
    return nodes


def css_dump(nodes, indent=""):
    out = []
    for nd in nodes:
        if nd[0] in ("comment", "stmt"):
            out.append(indent + nd[1])
        elif nd[0] == "block":
            out.append(f"{indent}{nd[1]} {{\n{css_dump(nd[2], indent + '  ')}\n{indent}}}")
        else:
            out.append(f"{indent}{nd[1]} {{{nd[2]}}}")
    return "\n".join(out)


def split_selectors(prelude):
    """Top-level comma split (commas inside :is() / :where() / :not() stay put)."""
    parts, depth, cur, i = [], 0, "", 0
    while i < len(prelude):
        c = prelude[i]
        if c in "\"'":
            j = _skip_string(prelude, i)
            cur += prelude[i:j]
            i = j
            continue
        if c in "([":
            depth += 1
        elif c in ")]":
            depth -= 1
        if c == "," and depth == 0:
            parts.append(cur.strip())
            cur = ""
        else:
            cur += c
        i += 1
    if cur.strip():
        parts.append(cur.strip())
    return parts


def walk_rules(nodes):
    for nd in nodes:
        if nd[0] == "rule":
            yield nd
        elif nd[0] == "block":
            yield from walk_rules(nd[2])


# ───────────────────────── the dark (and light) twin ─────────────────────────
# :root, then any attribute selectors / pseudo-classes of the same compound, then the theme key.
ROOT_THEME = re.compile(r':root(?:\[[^\]]*\]|:[a-z-]+\((?:[^()]|\([^()]*\))*\)|:[a-z-]+)*?\[data-theme="(dark|light)"\]')
TWIN = {"dark": (':not([data-theme="light"])', "(prefers-color-scheme: dark)"),
        "light": (':not([data-theme="dark"])', "(prefers-color-scheme: light)")}


def twin_selector(sel):
    """-> (mode, twin) when sel puts a theme key on :root, else (None, None)."""
    m = ROOT_THEME.search(sel)
    if not m:
        # anything else that keys on data-theme — html[…], body[…], a descendant — would silently miss its
        # Auto twin, so it stops the build; a preview tile carries its own data-theme and a twin is done
        rest = re.sub(r':not\(\[data-theme="(?:light|dark)"\]\)', "", sel)
        if "[data-theme=" in rest and ".sk-tile" not in rest:
            raise ValueError(f"unrecognised theme form, cannot twin it: {sel}")
        return None, None
    mode = m.group(1)
    key = f'[data-theme="{mode}"]'
    twin = sel[:m.end() - len(key)] + TWIN[mode][0] + sel[m.end():]
    if ROOT_THEME.search(twin):
        raise ValueError(f"two theme keys on :root in one selector: {sel}")
    return mode, twin


def add_twins(nodes):
    """Each rule keyed on :root[data-theme=dark|light] gets a prefers-color-scheme twin right after it."""
    out, n_twins = [], 0
    for nd in nodes:
        if nd[0] == "block":
            kids, k = add_twins(nd[2])
            out.append(("block", nd[1], kids))
            n_twins += k
            continue
        out.append(nd)
        if nd[0] != "rule":
            continue
        by_mode = {}
        for sel in split_selectors(nd[1]):
            mode, twin = twin_selector(sel)
            if mode:
                by_mode.setdefault(mode, []).append(twin)
        for mode, sels in by_mode.items():
            out.append(("block", f"@media {TWIN[mode][1]}", [("rule", ", ".join(sels), nd[2])]))
            n_twins += 1
    return out, n_twins


# ───────────────────────── the site's Classic ─────────────────────────
HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
LIGHT_SEL, DARK_SEL = ":root", ':root[data-theme="dark"]'
MEDIA_DARK_SEL = ':root:not([data-theme="light"])'


def _decls(body):
    return {k: v.strip() for k, v in re.findall(r"--([a-z0-9-]+)\s*:\s*([^;]+)", body)}


def read_site_classic(site):
    """Light :root and dark :root[data-theme="dark"] tokens, last declaration winning (the cascade)."""
    nodes = css_parse((SITES[site]["web"] / "styles.css").read_text(encoding="utf8"))
    out = {"light": {}, "dark": {}, "media_dark": {}}
    for nd in nodes:
        if nd[0] == "rule":
            sel = nd[1]
            if sel == LIGHT_SEL:
                out["light"].update(_decls(nd[2]))
            elif sel == DARK_SEL:
                out["dark"].update(_decls(nd[2]))
        elif nd[0] == "block" and "prefers-color-scheme" in nd[1] and "dark" in nd[1]:
            for kid in walk_rules(nd[2]):
                if kid[1] == MEDIA_DARK_SEL:
                    out["media_dark"].update(_decls(kid[2]))
    return out


def site_files(site):
    """The site's own sources (never the files this generator writes)."""
    web = SITES[site]["web"]
    return [p for p in sorted(web.glob("*")) if p.suffix in (".css", ".js", ".html")
            and not p.name.startswith("skins.") and ".bak" not in p.name]


def used_tokens(site):
    used = set()
    for p in site_files(site):
        used |= set(re.findall(r"var\(\s*--([a-z0-9-]+)", p.read_text(encoding="utf8", errors="replace")))
    return used


def name_clashes(site, names):
    """Cockpit-named tokens this generator adds that the site already DEFINES, or reads WITHOUT a fallback.
    A read with a fallback — var(--border, …) — is fine: while a skin is on the skin's value is the intended one
    (same meaning), and without one the fallback applies. tip_cards.css, shared by the three sites since
    2026-10-02, reads the Cockpit names that way."""
    hits = []
    for p in site_files(site):
        text = re.sub(r"/\*.*?\*/", "", p.read_text(encoding="utf8", errors="replace"), flags=re.S)
        for nm in names:
            defines = re.search(r"--" + re.escape(nm) + r"\s*:", text)
            bare_read = re.search(r"var\(\s*--" + re.escape(nm) + r"\s*\)", text)
            if defines or bare_read:
                hits.append(f"--{nm} {'defined' if defines else 'read without a fallback'} in {p.name}")
    return hits


# ───────────────────────── the token map ─────────────────────────
DIRECT = {"bg": "bg", "panel": "panel", "panel2": "thead", "line": "border", "text": "text", "muted": "muted",
          "accent": "accent", "green": "bull", "red": "bear", "amber": "amber", "blue": "blue-chip",
          "hover": "hover", "rowline": "row-border"}
RELATE = {  # in dependency order
    "line2": ("line", "muted"), "dim": ("muted", "panel"), "track": ("panel", "line"),
    "grid": ("panel", "line"), "zero": ("line2", "muted"), "hl": ("line2", "muted"),
    "tip-bg": ("panel", "bg"), "mapbg": ("bg", "line")}
HUES = ["violet", "orange", "deepred", "cyan"]
PASS = {"is-light", "mono", "sans", "shell"}       # not colours, or polarity: a skin leaves them alone
CORE_INKS = ["accent", "green", "red", "amber", "blue"]
# the share of an ink in its own chip tint (color-mix(in srgb, var(--x) N%, transparent) in the sites' CSS);
# muted: the neutral tags and chips (.tag, .rc, .pill 14-15%, .ag 11%) print muted on a muted tint
TINT = {"accent": .14, "green": .16, "red": .16, "amber": .18, "blue": .16, "violet": .14, "orange": .16,
        "deepred": .22, "cyan": .16, "muted": .15}
# Cockpit-named tokens the shared decor and picker read; set in every skin block
COCKPIT_NAMES = ["border", "accent-soft", "thead", "row-border", "bull", "bear", "accent-2", "on-accent",
                 "on-flat", "glass", "ground", "tile-art", "accent-grad"]
# names the decor's per-skin character blocks set; they must be free on the site too
CHARACTER_NAMES = ["title-grad", "title-fill", "title-glow", "skin-shadow", "skin-table-shadow", "skin-font",
                   "r-box", "r-ctl", "r-pill", "fx-1", "fx-2", "fx-3", "fx-4", "fx-5", "fx-grid", "fx-scan",
                   "fx-edge-a", "fx-edge-b", "fx-sheen"]
CLASSIC_ALIAS = {"border": "var(--line)", "accent-soft": "color-mix(in srgb, var(--accent) 14%, var(--panel))",
                 "sans-site": None}   # None = this site's own Classic value (siblings.base.css keeps it on matrix)
AUDIT_SLACK = 0.25   # skins/audit.js flags text under 4.5:1 that is > 0.3 worse than Classic; we hold 0.25

FLOOR = dict(
    text_panel=10.0, text_panel2=8.5, text_bg=8.5, text_hover=8.5, text_glass=8.5,
    # secondary ink: these sites' Classic holds ~6:1 for it, and with the tertiary ink now at the data
    # floor the two would merge unless the secondary keeps that distance
    muted_panel=5.7, muted_panel2=5.3, muted_bg=5.3, muted_hover=5.0, muted_glass=4.8,
    dim=4.5,            # dim ink on every surface. Was 3.0 (the port's brief); the 2026-09-30 readability
                        # assessment found the dim ink carries data (axis labels, as-of dates), so it holds the data floor
    ink=4.5,            # accent / green / red / amber / blue on panel and panel2
    gate=4.5,           # column-band tags on the header band (build_skins FLOOR["seg"])
    family=28.0,        # green / red / amber hue within 28 deg of the site's Classic
    accent_clear=15.0,  # accent vs green / red / amber (dE), as the Cockpit
    pair_cap=12.0, pair_share=0.8,   # chart hues: dE >= min(12, 0.8 x Classic's dE for that pair)
)


def audit_floor(classic_value, absolute=0.0):
    """The floor skins/audit.js enforces, with a margin: no worse than Classic by more than AUDIT_SLACK,
    never asked above 4.5:1, and never below the check's own absolute floor."""
    return max(absolute, min(FLOOR["ink"], classic_value - AUDIT_SLACK))


def text_floors(c):
    """(ink, surface-name) -> floor for text / muted / dim, from this site's Classic on the same surface."""
    out = {}
    for ink, absf in (("text", {"panel": FLOOR["text_panel"], "panel2": FLOOR["text_panel2"], "bg": FLOOR["text_bg"],
                                 "hover": FLOOR["text_hover"], "ground": FLOOR["text_glass"]}),
                      ("muted", {"panel": FLOOR["muted_panel"], "panel2": FLOOR["muted_panel2"], "bg": FLOOR["muted_bg"],
                                 "hover": FLOOR["muted_hover"], "ground": FLOOR["muted_glass"]}),
                      ("dim", {"panel": FLOOR["dim"], "panel2": FLOOR["dim"], "bg": FLOOR["dim"], "hover": FLOOR["dim"],
                               "ground": FLOOR["dim"]})):
        if ink not in c:
            continue
        for surf, a in absf.items():
            ref = c["bg"] if surf == "ground" else c[surf]   # glass over the ground stands where Classic's page is
            out[(ink, surf)] = audit_floor(bs.contrast(c[ink], ref), a)
    return out


def fit_share(x, a, b):
    """The share t that best places x on the line a -> b (least squares in sRGB, as mix() blends)."""
    xa, aa, ba = bs.hex2rgb(x), bs.hex2rgb(a), bs.hex2rgb(b)
    d = [q - p for p, q in zip(aa, ba)]
    dd = sum(v * v for v in d)
    if dd < 1e-9:
        return 0.0, 0.0
    t = max(0.0, min(1.0, sum((xv - p) * dv for xv, p, dv in zip(xa, aa, d)) / dd))
    return t, bs.dE(bs.mix(a, b, t), x)


def glass_worst(s, t):
    """What the glass chrome can look like: the panel at the skin's glass alpha over each backdrop
    colour at full strength, and over the bare ground (build_skins.validate's worst case)."""
    P = t["panel"]
    return [bs.mix(P, f, 1 - s["glass"]) for f in bs.fx_effective(s)] + [bs.mix(P, t["ground"], 1 - s["glass"])]


def hold(name, col, pairs, dark, notes, tint=None):
    """Walk col's lightness (hue kept, build_skins.ensure) until it holds every (surface, floor) pair and,
    with tint=(panel, share, floor), its own chip tint — color-mix(col share%, transparent) over the panel."""
    for _ in range(8):
        moved_any = False
        for bg, fl in pairs:
            col, moved = bs.ensure(col, bg, fl, lighter=dark)
            if moved:
                moved_any = True
                if notes is not None:
                    notes.append(f"{name} walked to {col} for {fl:.2f}:1 on {bg}")
        if tint:
            P, share, fl = tint
            new, moved = bs.ensure(col, bs.mix(P, col, share), fl, lighter=dark)
            if moved:
                col, moved_any = new, True
                if notes is not None:
                    notes.append(f"{name} walked to {col} for {fl:.2f}:1 on its own tint")
        if not moved_any:
            break
    return col


def separate(name, col, others, floors, rewalk, notes):
    """A secondary hue too close to a core one is turned away from it, 3 deg at a time (lightness and
    chroma kept, contrast re-walked), until every pair holds its floor."""
    if all(bs.dE(col, o) >= floors[k] for k, o in others.items()):
        return col
    L, C, H = bs.oklch(col)
    for step in range(1, 21):
        for sign in (1, -1):
            cand = rewalk(bs.from_oklch(L, C, (H + sign * 3 * step) % 360))
            if all(bs.dE(cand, o) >= floors[k] for k, o in others.items()):
                notes.append(f"{name} turned {sign * 3 * step:+d} deg to {cand} to stay clear of the core hues")
                return cand
    return col


def derive_site(site, mode, s, classic, used):
    """One skin x mode -> (sibling tokens incl. the Cockpit-named ones, notes)."""
    dark = mode == "dark"
    c = classic[mode]
    t, notes = bs.derive(mode, s)
    S = {}
    for k, src in DIRECT.items():
        if k in c:
            S[k] = t[src]
    fits = {}
    for k, (a, b) in RELATE.items():
        if k in c and HEX.match(c[k]):
            share, err = fit_share(c[k], c[a], c[b])
            fits[k] = (a, b, share, err)
            S[k] = bs.mix(S[a], S[b], share)
    # every ink holds on both card surfaces and its own chip tint (derive() already walked the core
    # inks on panel, wells and thead), and on the glass chrome at least what Classic holds on its page
    P, P2 = S["panel"], S["panel2"]
    gw = glass_worst(s, t)
    tint_floor = lambda k: min(FLOOR["ink"], bs.contrast(c[k], bs.mix(c["panel"], c[k], TINT[k])))
    for k in CORE_INKS:
        on_page = min(FLOOR["ink"], bs.contrast(c[k], c["bg"]))
        S[k] = hold(k, S[k], [(P, FLOOR["ink"]), (P2, FLOOR["ink"])] + [(w, on_page) for w in gw], dark, notes,
                    tint=(P, TINT[k], tint_floor(k)))
    if not dark or bs.contrast("#ffffff", S["accent"]) < 4.5:      # the accent may have moved: re-pick its flat ink
        t["on-flat"] = "#ffffff" if bs.contrast("#ffffff", S["accent"]) >= 4.5 else bs.mix(t["bg"] if dark else t["text"], "#000000", 0.35)
    # text, muted and dim hold what skins/audit.js asks on every surface they sit on — the card surfaces,
    # the wells, the row hover and the glass chrome over the ground — and dim/muted/text their absolute
    # floors on the glass over the strongest backdrop colour as well
    tf = text_floors(c)
    over_ground = bs.mix(P, t["ground"], 1 - s["glass"])
    surfaces = {"panel": P, "panel2": P2, "bg": S["bg"], "hover": S["hover"], "ground": over_ground}
    for ink, worst_floor in (("text", FLOOR["text_glass"]), ("muted", FLOOR["muted_glass"]), ("dim", FLOOR["dim"])):
        if ink in S:
            pairs = [(surfaces[k], tf[(ink, k)]) for k in surfaces] + [(w, worst_floor) for w in gw]
            tint = (P, TINT[ink], audit_floor(bs.contrast(c[ink], bs.mix(c["panel"], c[ink], TINT[ink])))) if ink in TINT else None
            S[ink] = hold(ink, S[ink], pairs, dark, notes, tint=tint)
    # With the tertiary ink at the data floor on every surface (the glass over the strongest backdrop
    # included) it can end up beside the secondary ink. Keep the two apart by giving the SECONDARY ink
    # more contrast — never by taking any from the tertiary.
    if "dim" in S and "muted" in S:
        L, C, H = bs.oklch(S["muted"])
        for _ in range(160):
            if bs.dE(S["dim"], S["muted"]) >= 4.3:
                break
            L += 0.004 if dark else -0.004
            S["muted"] = bs.from_oklch(L, C, H)
    # secondary hues: Classic's colour, walked to what Classic itself holds on the same surfaces (max 4.5),
    # then turned away from any core hue it would be confused with
    for k in HUES:
        if k not in c:
            continue
        pairs = [(P, min(FLOOR["ink"], bs.contrast(c[k], c["panel"]))), (P2, min(FLOOR["ink"], bs.contrast(c[k], c["panel2"])))]
        rewalk = lambda col, k=k, pairs=pairs: hold(k, col, pairs, dark, None, tint=(P, TINT[k], tint_floor(k)))
        col = hold(k, c[k], pairs, dark, notes, tint=(P, TINT[k], tint_floor(k)))
        if k in used:
            core = {q: S[q] for q in ("blue", "green", "red", "amber") if q in S and q in used}
            pfl = {q: min(FLOOR["pair_cap"], FLOOR["pair_share"] * bs.dE(c[k], c[q])) for q in core}
            col = separate(k, col, core, pfl, rewalk, notes)
        S[k] = col
    for k in sorted(c):
        if k.startswith("gate-") and HEX.match(c[k]):
            S[k] = bs.ensure(bs.ensure(c[k], S["panel"], FLOOR["gate"] + 0.08, lighter=dark)[0], S["panel2"], FLOOR["gate"] + 0.08, lighter=dark)[0]
    if "shadow" in c:
        S["shadow"] = c["shadow"] if dark else re.sub(
            r"rgba\(\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*([\d.]+)\s*\)",
            lambda m: bs.rgba(S["text"], float(m.group(1))), c["shadow"])
    unmapped = [k for k in c if k not in S and k not in PASS and not k.startswith("gate-")]
    if unmapped:
        raise SystemExit(f"build_sibling_skins: {site} styles.css defines {unmapped} with no mapping — extend the token map")
    # the Cockpit-named tokens for the shared decor and the picker
    ck = {"border": S["line"], "accent-soft": t["accent-soft"], "thead": S["panel2"], "row-border": S["rowline"],
          "bull": S["green"], "bear": S["red"], "accent-2": t["accent-2"], "on-accent": t["on-accent"],
          "on-flat": t["on-flat"], "glass": t["glass"], "ground": t["ground"], "tile-art": t["tile-art"],
          "accent-grad": t.get("accent-grad", "none")}   # "none" keeps a gradient from leaking into a tile
    for key, val in t.items():
        if key.startswith("fx-"):
            ck[key] = val
    return S, ck, notes, fits, gw


def validate_site(mode, s, S, ck, gw, classic, used):
    """-> list of (check, value, floor, ok)."""
    dark = mode == "dark"
    c = classic[mode]
    rows = []

    def row(name, val, floor, ok=None):
        rows.append((name, val, floor, (val >= floor) if ok is None else ok))

    P, P2 = S["panel"], S["panel2"]
    yp = bs.lum(P)
    row("polarity: panel luminance", yp, 0.04 if dark else 0.80, (yp <= 0.04) if dark else (yp >= 0.80))
    yg = max(bs.lum(S["bg"]), bs.lum(ck["ground"])) if dark else min(bs.lum(S["bg"]), bs.lum(ck["ground"]))
    row("polarity: page luminance", yg, 0.06 if dark else 0.70, (yg <= 0.06) if dark else (yg >= 0.70))
    tf = text_floors(c)
    over_ground = bs.mix(P, ck["ground"], 1 - s["glass"])
    surf = {"panel": P, "panel2": P2, "bg": S["bg"], "hover": S["hover"], "ground": over_ground}
    label = {"panel": "panel", "panel2": "panel2", "bg": "wells (bg)", "hover": "row hover", "ground": "glass (over ground)"}
    worst = {"text": FLOOR["text_glass"], "muted": FLOOR["muted_glass"], "dim": FLOOR["dim"]}
    for ink in ("text", "muted", "dim"):
        if ink not in S:
            continue
        for k in surf:
            row(f"{ink} on {label[k]}", bs.contrast(S[ink], surf[k]), tf[(ink, k)])
        row(f"{ink} on glass (worst backdrop)", min(bs.contrast(S[ink], w) for w in gw), worst[ink])
    row("muted on its chip tint", bs.contrast(S["muted"], bs.mix(P, S["muted"], TINT["muted"])),
        audit_floor(bs.contrast(c["muted"], bs.mix(c["panel"], c["muted"], TINT["muted"]))))
    if "dim" in S:
        row("dim below muted (hierarchy, dE)", bs.dE(S["dim"], S["muted"]), 4.0)
    for k in CORE_INKS + HUES:
        if k not in S or k not in used:
            continue
        core = k in CORE_INKS
        f1 = FLOOR["ink"] if core else min(FLOOR["ink"], bs.contrast(c[k], c["panel"]))
        f2 = FLOOR["ink"] if core else min(FLOOR["ink"], bs.contrast(c[k], c["panel2"]))
        row(f"{k} on panel", bs.contrast(S[k], P), f1)
        row(f"{k} on panel2", bs.contrast(S[k], P2), f2)
        tint_s = bs.contrast(S[k], bs.mix(P, S[k], TINT[k]))
        tint_c = bs.contrast(c[k], bs.mix(c["panel"], c[k], TINT[k]))
        row(f"{k} on its chip tint", tint_s, min(FLOOR["ink"], tint_c))
        if core:
            row(f"{k} on glass (worst backdrop)", min(bs.contrast(S[k], w) for w in gw),
                min(FLOOR["ink"], bs.contrast(c[k], c["bg"])))
    for k in sorted(S):
        if k.startswith("gate-") and k in used:
            row(f"{k} on header band", bs.contrast(S[k], P), FLOOR["gate"])
    row("pill ink on its fill", min(bs.contrast(ck["on-accent"], f) for f in (s.get("grad") or [S["accent"]])), 4.5)
    row("ink on flat accent", bs.contrast(ck["on-flat"], S["accent"]), 4.5)
    for k in ("green", "red", "amber"):
        gap = bs.hue_gap(bs.oklch(S[k])[2], bs.oklch(c[k])[2])
        rows.append((f"{k} hue within {FLOOR['family']:.0f}° of Classic", gap, FLOOR["family"], gap <= FLOOR["family"]))
    for k in ("green", "red", "amber"):
        row(f"accent clear of {k} (ΔE)", bs.dE(S["accent"], S[k]), FLOOR["accent_clear"])
    row("green clear of red (ΔE)", bs.dE(S["green"], S["red"]), 0.9 * bs.dE(c["green"], c["red"]))
    series = [k for k in ("blue", "green", "red", "amber", "orange", "violet", "deepred", "cyan") if k in S and k in used]
    for a, b in combinations(series, 2):
        cl = bs.dE(c[a], c[b])
        if cl < 5:          # the same colour by design on Classic
            continue
        row(f"{a} vs {b} apart (ΔE)", bs.dE(S[a], S[b]), min(FLOOR["pair_cap"], FLOOR["pair_share"] * cl))
    return rows


def classic_rows(mode, classic, used):
    """Classic's own value for every check that has one — the yardstick printed beside the floors."""
    c = classic[mode]
    out = {"dim below muted (hierarchy, dE)": bs.dE(c["dim"], c["muted"]),
           "muted on its chip tint": bs.contrast(c["muted"], bs.mix(c["panel"], c["muted"], TINT["muted"])),
           "pill ink on its fill": bs.contrast("#ffffff", c["accent"]),
           "green clear of red (ΔE)": bs.dE(c["green"], c["red"])}
    label = {"panel": "panel", "panel2": "panel2", "bg": "wells (bg)", "hover": "row hover", "ground": "glass (over ground)"}
    for ink in ("text", "muted", "dim"):
        for k, lab in label.items():
            out[f"{ink} on {lab}"] = bs.contrast(c[ink], c["bg"] if k == "ground" else c[k])
    for k in CORE_INKS + HUES:
        if k in c:
            out[f"{k} on panel"] = bs.contrast(c[k], c["panel"])
            out[f"{k} on panel2"] = bs.contrast(c[k], c["panel2"])
            out[f"{k} on its chip tint"] = bs.contrast(c[k], bs.mix(c["panel"], c[k], TINT[k]))
            out[f"{k} on glass (worst backdrop)"] = bs.contrast(c[k], c["bg"])
    for k in ("green", "red", "amber"):
        out[f"accent clear of {k} (ΔE)"] = bs.dE(c["accent"], c[k])
    for k in c:
        if k.startswith("gate-") and HEX.match(c[k]):
            out[f"{k} on header band"] = bs.contrast(c[k], c["panel"])
    ks = [k for k in ("blue", "green", "red", "amber", "orange", "violet", "deepred", "cyan") if k in c]
    for a, b in combinations(ks, 2):
        out[f"{a} vs {b} apart (ΔE)"] = bs.dE(c[a], c[b])
    return out


# ───────────────────────── build ─────────────────────────

def build_all_siblings():
    """-> (built, failures). built[site] = dict(classic, used, skins=[entry…]); nothing is written."""
    built, failures = {}, []
    for site in SITES:
        classic = read_site_classic(site)
        missing = [f"{site}: styles.css defines no --{key} for {mode}" for mode in ("light", "dark")
                   for key in ("bg", "panel", "panel2", "line", "text", "muted", "accent", "green", "red", "amber")
                   if key not in classic[mode]]
        if missing:
            failures += missing
            continue
        drift = {k: (v, classic["dark"].get(k)) for k, v in classic["media_dark"].items() if classic["dark"].get(k) != v}
        if drift:
            failures.append(f"{site}: the prefers-color-scheme dark block and [data-theme=dark] disagree on {sorted(drift)}")
        used = used_tokens(site)
        clash = name_clashes(site, COCKPIT_NAMES + CHARACTER_NAMES + list(CLASSIC_ALIAS))
        if clash:
            failures.append(f"{site}: Cockpit-named tokens already in use there — {clash}")
        entries = []
        for s in bs.SKINS:
            e = dict(meta=s, modes={})
            for mode in ("light", "dark"):
                S, ck, notes, fits, gw = derive_site(site, mode, s[mode], classic, used)
                rows = validate_site(mode, s[mode], S, ck, gw, classic, used)
                for name, val, floor, ok in rows:
                    if not ok:
                        failures.append(f"{site} {s['id']}/{mode}: {name} = {val:.2f} (floor {floor:.2f})")
                e["modes"][mode] = dict(tokens=S, cockpit=ck, notes=notes, fits=fits, rows=rows)
            ld, dd = e["modes"]["light"], e["modes"]["dark"]
            leak = (set(ld["tokens"]) | set(ld["cockpit"])) - (set(dd["tokens"]) | set(dd["cockpit"]))
            if leak:
                failures.append(f"{site} {s['id']}: light-only tokens would leak into dark mode: {sorted(leak)}")
            entries.append(e)
        built[site] = dict(classic=classic, used=used, skins=entries)
    return built, failures


def _block(tokens, cockpit, indent="  "):
    return "\n".join([f"{indent}--{k}: {v};" for k, v in tokens.items()] +
                     [f"{indent}--{k}: {v};" for k, v in cockpit.items()])


def tokens_css(site, b):
    classic = b["classic"]
    alias = {k: (v if v is not None else classic["light"][k.replace("-site", "")]) for k, v in CLASSIC_ALIAS.items()}
    out = ["/* the Cockpit-named tokens the picker reads, aliased to this site's own (Classic only needs these),\n"
           "   and the site's own --sans, which Matrix keeps on the header's top row */",
           ":root {\n" + "\n".join(f"  --{k}: {v};" for k, v in alias.items()) + "\n}"]
    for mode, sel in (("light", '.sk-tile[data-skin="classic"]'),
                      ("dark", '.sk-tile[data-skin="classic"][data-theme="dark"]')):
        c = classic[mode]
        tile = {"bg": c["bg"], "panel": c["panel"], "border": c["line"], "text": c["text"], "muted": c["muted"],
                "accent": c["accent"], "bull": c["green"], "bear": c["red"], "amber": c["amber"],
                "tile-art": "none", "accent-grad": "none"}
        out.append(f"{sel} {{\n" + "\n".join(f"  --{k}: {v};" for k, v in tile.items()) + "\n}")
    for e in b["skins"]:
        sid = e["meta"]["id"]
        for mode in ("light", "dark"):
            m = e["modes"][mode]
            suffix = '[data-theme="dark"]' if mode == "dark" else ""
            sel = f':root[data-skin="{sid}"]{suffix}, .sk-tile[data-skin="{sid}"]{suffix}'
            if mode == "light":   # a light tile inside a dark page must not inherit the dark block
                sel += f', .sk-tile[data-skin="{sid}"][data-theme="light"]'
            out.append(f"{sel} {{\n{_block(m['tokens'], m['cockpit'])}\n}}")
    return "\n".join(out)


def on_accent_css(site, covered):
    """This site's rules that print white on an accent fill, re-pointed at the skin's --on-accent.
    Not :where(): the switcher's rule is an inline <style> that loads after skins.css."""
    web = SITES[site]["web"]
    texts = [(web / "styles.css").read_text(encoding="utf8")]
    texts += re.findall(r"<style[^>]*>(.*?)</style>", (web / "index.html").read_text(encoding="utf8"), flags=re.S)
    rules, seen = [], set()
    for text in texts:
        for _, prelude, body in walk_rules(css_parse(text)):
            if not re.search(r"(?<![-\w])color:\s*(?:#fff\b|#ffffff\b|white\b)", body):
                continue
            if not re.search(r"background[^;]*var\(--accent\b", body):
                continue
            for sel in split_selectors(prelude):
                if sel in seen or sel in covered:
                    continue
                seen.add(sel)
                rules.append(f":root[data-skin] {sel} {{ color: var(--on-accent); background-image: var(--accent-grad, none); }}")
    return "\n".join(rules), len(rules)


def matrix_clip_css(site):
    """Text this site cuts off with an ellipsis keeps the site's own proportional face on Matrix: monospace
    is about a fifth wider, and a wider face would hide characters Classic shows."""
    text = (SITES[site]["web"] / "styles.css").read_text(encoding="utf8")
    rules, seen = [], set()
    for _, prelude, body in walk_rules(css_parse(text)):
        if not re.search(r"text-overflow:\s*ellipsis", body):
            continue
        for sel in split_selectors(prelude):
            if sel in seen or "::" in sel:
                continue
            seen.add(sel)
            rules.append(f':where(:root[data-skin="matrix"]) {sel} {{ font-family: var(--sans-site); letter-spacing: normal; }}')
    return "\n".join(rules) or "/* (this site truncates nothing with an ellipsis) */"


def base_parts():
    """skins.base.css split at its two placeholders: (decor before ON_ACCENT, decor after it)."""
    base = BASE_CSS.read_text(encoding="utf8")
    for ph in ("/*@TOKENS@*/", "/*@ON_ACCENT@*/"):
        if base.count(ph) != 1:
            raise SystemExit(f"build_sibling_skins: {ph} must appear once in skins/skins.base.css (found {base.count(ph)})")
    pre, rest = base.split("/*@TOKENS@*/")
    mid, post = rest.split("/*@ON_ACCENT@*/")
    if any(nd[0] != "comment" for nd in css_parse(pre)):
        raise SystemExit("build_sibling_skins: skins.base.css has rules before /*@TOKENS@*/ — the sibling build would drop them")
    return mid, post


def chrome_for(site):
    text = CHROME_CSS.read_text(encoding="utf8")
    def keep(m):
        return m.group(2) if m.group(1) == site else ""
    text = re.sub(r"/\*@site ([a-z]+)@\*/(.*?)/\*@end@\*/", keep, text, flags=re.S)
    if "/*@" in text:
        raise SystemExit("build_sibling_skins: an unmatched /*@site …@*/ marker is left in skins/siblings.base.css")
    return text


def site_css(site, b):
    mid, post = base_parts()
    clip = matrix_clip_css(site)          # the Cockpit's build fills this placeholder from its own CSS; so does each site
    mid, post = mid.replace("/*@MATRIX_CLIP@*/", clip), post.replace("/*@MATRIX_CLIP@*/", clip)
    props = bs.props_css(bs.build_all(bs.read_classic())[0])   # the Cockpit's generated props lines (emblem var, badges, cursor)
    mid, post = mid.replace("/*@PROPS@*/", props), post.replace("/*@PROPS@*/", props)
    mid_n, n1 = add_twins(css_parse(mid))
    post_n, n2 = add_twins(css_parse(post))
    covered = set()                      # selectors the shared decor already re-inks
    for _, prelude, _ in walk_rules(css_parse(mid + post)):
        covered.update(re.sub(r"^:root\[data-skin\]\s+", "", sel) for sel in split_selectors(prelude))
    oa, n_oa = on_accent_css(site, covered)
    tok_n, n0 = add_twins(css_parse(tokens_css(site, b)))
    chrome_n, n3 = add_twins(css_parse(chrome_for(site)))
    head = (f"/* skins.css — GENERATED for {SITES[site]['name']} by sp500-dashboard/skins/build_sibling_skins.py.\n"
            "   Sources: skins/build_skins.py (palette), skins/skins.base.css (shared decor + picker),\n"
            "   skins/siblings.base.css (this site's chrome), and this site's own styles.css (Classic).\n"
            "   Do not edit here: change a source and run `python3 skins/build_sibling_skins.py build`.\n"
            "   Rules keyed on :root[data-theme=\"dark\"] each carry a prefers-color-scheme twin (Auto mode). */\n")
    parts = [head,
             "/* ───────────── 1. tokens (generated) ───────────── */", css_dump(tok_n),
             "\n/* ───────────── 2. shared decor (skins/skins.base.css) ───────────── */", css_dump(mid_n),
             "/* ink on accent fills — generated from this site's own stylesheets */", oa or "/* (none beyond the shared rules) */",
             css_dump(post_n),
             "\n/* ───────────── 3. this site's chrome (skins/siblings.base.css) ───────────── */", css_dump(chrome_n)]
    css = "\n".join(parts) + "\n"
    if "/*@" in css:
        raise SystemExit("build_sibling_skins: an unreplaced /*@…@*/ placeholder is left in the output")
    css_parse(css)   # the output must itself parse (balanced)
    return css, dict(twins=n0 + n1 + n2 + n3, on_accent=n_oa)


def _atomic_write(path, data):
    tmp = path.with_name(path.name + ".tmp")
    if isinstance(data, bytes):
        tmp.write_bytes(data)
    else:
        tmp.write_text(data, encoding="utf8")
    os.replace(tmp, path)


READABLE_CSS = HERE / "siblings.readable.base.css"
READABLE_FLOOR = 4.58      # the data floor (4.5) with a small margin for tints this list only approximates


def classic_readable_tokens(classic):
    """Classic's tertiary and secondary inks walked to the data floor on this site's own surfaces.
    -> CSS for light, [data-theme=dark] and the prefers-color-scheme twin (Auto carries no attribute)."""
    blocks = {}
    for mode in ("light", "dark"):
        c, dark, out = classic[mode], mode == "dark", {}
        surfaces = [c[k] for k in ("panel", "panel2", "bg", "hover") if k in c]
        cards = [c[k] for k in ("panel", "panel2", "bg") if k in c]
        gates = [k for k in sorted(c) if k.startswith("gate-")]
        for ink, surfs in ([(k, surfaces) for k in ("dim", "muted")] +
                           [(k, cards) for k in ("green", "red", "amber", "blue", "violet", "orange", "deepred", "cyan")] +
                           [(k, [c["panel2"], c["panel"]]) for k in gates]):
            if ink not in c or not HEX.match(c[ink]):
                continue
            col = c[ink]
            for surf in surfs:
                col = bs.ensure(col, surf, READABLE_FLOOR, lighter=dark)[0]
            if col != c[ink]:
                out[ink] = col
        fill = c["accent"]                 # the fill under the white text of the switcher's "you are here" pill
        L, C, H = bs.oklch(fill)
        while bs.contrast("#ffffff", fill) < READABLE_FLOOR and L > 0.2:
            L -= 0.004
            fill = bs.from_oklch(L, C, H)
        out["accent-fill"] = fill
        blocks[mode] = out
    for k in blocks["light"]:          # the light block also matches in dark mode: re-set everything it sets
        if k not in blocks["dark"]:
            blocks["dark"][k] = classic["dark"][k]
    body = lambda m: " ".join(f"--{k}: {v};" for k, v in blocks[m].items())
    return (f":root {{ {body('light')} }}\n"
            f':root[data-theme="dark"] {{ {body("dark")} }}\n'
            f'@media (prefers-color-scheme: dark) {{ :root:not([data-theme="light"]) {{ {body("dark")} }} }}'), blocks


def site_readable_css(site, classic):
    text = READABLE_CSS.read_text(encoding="utf8")
    def keep(m):
        return m.group(2) if m.group(1) == site else ""
    text = re.sub(r"/\*@site ([a-z]+)@\*/(.*?)/\*@end@\*/", keep, text, flags=re.S)
    text = text.replace("/*@CLASSIC_TOKENS@*/", classic_readable_tokens(classic)[0])
    if "/*@" in text:
        raise SystemExit("build_sibling_skins: an unreplaced /*@…@*/ marker is left in skins/siblings.readable.base.css")
    css_parse(text)
    return text


def write_outputs(built):
    out = {}
    js = SKINS_JS.read_bytes()
    for site, b in built.items():
        css, stats = site_css(site, b)
        web = SITES[site]["web"]
        _atomic_write(web / "skins.css", css)
        _atomic_write(web / "skins.js", js)
        _atomic_write(web / "readable.css", site_readable_css(site, b["classic"]))
        out[site] = stats
    return out


def staleness(built):
    """Written files that no longer match what a build would write now."""
    stale = []
    js = SKINS_JS.read_bytes()
    for site, b in built.items():
        web = SITES[site]["web"]
        css, _ = site_css(site, b)
        p = web / "skins.css"
        if not p.exists() or p.read_text(encoding="utf8") != css:
            stale.append(f"{site}: web/skins.css is not current — run build")
        q = web / "skins.js"
        if not q.exists() or q.read_bytes() != js:
            stale.append(f"{site}: web/skins.js differs from sp500-dashboard/web/skins.js — run build")
        r = web / "readable.css"
        if not r.exists() or r.read_text(encoding="utf8") != site_readable_css(site, b["classic"]):
            stale.append(f"{site}: web/readable.css is not current — run build")
    return stale


def hooked(site):
    html = (SITES[site]["web"] / "index.html").read_text(encoding="utf8")
    return bool(re.search(r'href="skins\.css\?v=\d+"', html)) and bool(re.search(r'src="skins\.js\?v=\d+"', html))


def report(built):
    for site, b in built.items():
        for mode in ("light", "dark"):
            base = classic_rows(mode, b["classic"], b["used"])
            entries = b["skins"]
            names = [r[0] for r in entries[0]["modes"][mode]["rows"]]
            print(f"\n=== {SITES[site]['name'].upper()} — {mode.upper()}  (✗ = below floor) ===")
            print(f"{'check':34s} {'floor':>6s} {'classic':>8s} " + " ".join(f"{e['meta']['id'][:9]:>9s}" for e in entries))
            for i, name in enumerate(names):
                cells = []
                for e in entries:
                    _, val, floor, ok = e["modes"][mode]["rows"][i]
                    cells.append(f"{val:8.2f}{' ' if ok else '✗'}")
                floor = entries[0]["modes"][mode]["rows"][i][2]
                cb = f"{base[name]:8.2f}" if name in base else "       –"
                print(f"{name:34s} {floor:6.2f} {cb} " + " ".join(cells))
            fits = entries[0]["modes"][mode]["fits"]
            print("relations fitted on Classic: " + ", ".join(
                f"{k} = {a}→{bb} {sh:.2f} (err ΔE {err:.2f})" for k, (a, bb, sh, err) in fits.items()))
        for e in b["skins"]:
            for mode in ("light", "dark"):
                for n in e["modes"][mode]["notes"]:
                    print(f"note {site} {e['meta']['id']}/{mode}: {n}")


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "report"
    if cmd not in ("build", "check", "report"):
        print(__doc__)
        return 2
    built, failures = build_all_siblings()
    if cmd == "report" and len(built) == len(SITES):
        report(built)
    if cmd == "check" and not failures:
        failures += staleness(built)
    if failures:
        print(f"\nbuild_sibling_skins: {len(failures)} check(s) failed:")
        for f in failures:
            print("  ✗ " + f)
        return 0 if cmd == "report" else 1
    if cmd == "build":
        stats = write_outputs(built)
        for site, st in stats.items():
            print(f"build_sibling_skins: wrote {SITES[site]['web'].relative_to(ESTATE)}/skins.css (+ skins.js) — "
                  f"{len(bs.SKINS)} skins x 2 modes, {st['twins']} dark twins, {st['on_accent']} extra pill-ink rules"
                  + ("" if hooked(site) else "  [index.html not hooked yet]"))
    else:
        n = sum(len(b["skins"]) for b in built.values())
        print(f"\nbuild_sibling_skins: all checks pass — {len(built)} sites, {n // len(built)} skins x 2 modes"
              + (", outputs current" if cmd == "check" else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
