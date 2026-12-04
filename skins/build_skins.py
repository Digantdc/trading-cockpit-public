#!/usr/bin/env python3
"""Skins for the Trading Cockpit — palette source of truth, legibility guard and generator.

    python3 skins/build_skins.py build     # validate, then write web/skins.css + web/skins.js
    python3 skins/build_skins.py check     # validate only; exit 1 on any failed check
    python3 skins/build_skins.py report    # the measured table for every skin x mode

`build` and `check` then hand over to build_sibling_skins.py, which dresses Bonds & Credit and the
Nation Tracker from the same palette — one command keeps all three dashboards in step.

WHAT A SKIN IS. A second axis beside light/dark. Every skin ships BOTH a light and a dark
palette, so the Auto / Light / Dark button keeps working and `data-theme` stays the polarity
every other stylesheet and script keys on. A skin re-tints the ~23 colour tokens that styles.css
already routes its colour through, and decorates the chrome (backdrop, header, nav, borders,
glow, type). It never touches a data file, an engine or a number.

WHAT A SKIN MAY NOT DO — enforced below, not left to taste:
  * polarity      light skins keep light surfaces and dark ink, dark skins the reverse
  * legibility    every text/background pair holds the contrast Classic holds (WCAG ratio)
  * meaning       up stays in the green family, down in the red family, caution in amber, and the
                  accent stays clear of all three
  * heat fill     app.js shades cells with fixed green/red overlays; on every skin's table
                  surface those overlays must stay as visible as they are on Classic

Classic is read from web/styles.css at build time, so it is the baseline and never a stale copy.
"""
import json
import math
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WEB = HERE.parent / "web"

# ───────────────────────── colour maths ─────────────────────────

def hex2rgb(h):
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def rgb2hex(c):
    return "#%02x%02x%02x" % tuple(max(0, min(255, round(v * 255))) for v in c)


def _lin(u):
    return u / 12.92 if u <= 0.04045 else ((u + 0.055) / 1.055) ** 2.4


def _gam(u):
    return 12.92 * u if u <= 0.0031308 else 1.055 * (u ** (1 / 2.4)) - 0.055


def lum(h):
    r, g, b = (_lin(v) for v in hex2rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a, b):
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def mix(a, b, t):
    """a with a share t of b laid over it — what CSS alpha compositing and color-mix(in srgb) do."""
    ra, rb = hex2rgb(a), hex2rgb(b)
    return rgb2hex(tuple(x + (y - x) * t for x, y in zip(ra, rb)))


def oklab(h):
    r, g, b = (_lin(v) for v in hex2rgb(h))
    l = 0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b
    m = 0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b
    s = 0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b
    l_, m_, s_ = (math.copysign(abs(v) ** (1 / 3), v) for v in (l, m, s))
    return (0.2104542553 * l_ + 0.7936177850 * m_ - 0.0040720468 * s_,
            1.9779984951 * l_ - 2.4285922050 * m_ + 0.4505937099 * s_,
            0.0259040371 * l_ + 0.7827717662 * m_ - 0.8086757660 * s_)


def _oklab2lin(L, a, b):
    l_ = L + 0.3963377774 * a + 0.2158037573 * b
    m_ = L - 0.1055613458 * a - 0.0638541728 * b
    s_ = L - 0.0894841775 * a - 1.2914855480 * b
    l, m, s = l_ ** 3, m_ ** 3, s_ ** 3
    return (4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
            -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
            -0.0041960863 * l - 0.7034186147 * m + 1.7076147010 * s)


def oklch(h):
    L, a, b = oklab(h)
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def from_oklch(L, C, H):
    """Back to hex; chroma is reduced until the colour fits sRGB, so hue and lightness are kept."""
    L = max(0.0, min(1.0, L))
    for _ in range(60):
        a, b = C * math.cos(math.radians(H)), C * math.sin(math.radians(H))
        rgb = _oklab2lin(L, a, b)
        if all(-0.0005 <= v <= 1.0005 for v in rgb):
            return rgb2hex(tuple(_gam(max(0.0, min(1.0, v))) for v in rgb))
        C *= 0.96
    return rgb2hex(tuple(_gam(max(0.0, min(1.0, v))) for v in _oklab2lin(L, 0, 0)))


def dE(a, b):
    """OKLab distance x100 — about 2 is a just-noticeable difference."""
    return 100 * math.dist(oklab(a), oklab(b))


def hue_gap(a, b):
    d = abs(a - b) % 360
    return min(d, 360 - d)


def ensure(fg, bg, target, lighter):
    """Walk fg's lightness (hue kept) until it holds `target` against bg. Returns (hex, moved?)."""
    if contrast(fg, bg) >= target:
        return fg, False
    L, C, H = oklch(fg)
    step = 0.004 if lighter else -0.004
    for _ in range(260):
        L += step
        if not 0.0 < L < 1.0:
            break
        cand = from_oklch(L, C, H)
        if contrast(cand, bg) >= target:
            return cand, True
    return from_oklch(max(0.0, min(1.0, L)), C, H), True


def rgba(h, a):
    r, g, b = (round(v * 255) for v in hex2rgb(h))
    return f"rgba({r},{g},{b},{a:g})"


# ───────────────────────── Classic, read from styles.css ─────────────────────────

BASE_TOKENS = ["bg", "panel", "border", "accent", "accent-soft", "text", "muted", "bull", "bull-bg",
               "bear", "bear-bg", "amber", "amber-bg", "blue-chip-bg", "blue-chip", "grey-chip-bg",
               "grey-chip", "thead", "row-border", "hover", "sel-wash", "sel-block", "sel-bar"]
SEG_TOKENS = ["seg-mkt", "seg-ret", "seg-val", "seg-grw", "seg-qua", "seg-brd", "seg-rate", "seg-eco", "seg-crv"]

# The heat fill app.js paints (heatStyle): fixed colours, alpha up to `dim`. Owner-restored
# 2026-09-17 — skins must leave it alone and keep it visible.
HEAT_UP, HEAT_DN, HEAT_DIM = "#1a7f37", "#c62828", 0.22
# the fixed hues the app tints its active face buttons with (styles.css .face-*.active-btn)
FACE_HUES = ("#0e8a7d", "#7048c4", "#0d8f8f", "#6b7c8f", "#9b2c5a")


def read_classic():
    css = (WEB / "styles.css").read_text(encoding="utf8")
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out = {"light": {}, "dark": {}}
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
        sel = " ".join(sel.split())
        mode = "light" if sel == ":root" else "dark" if sel == ':root[data-theme="dark"]' else None
        if not mode:
            continue
        for name, val in re.findall(r"--([a-z0-9-]+)\s*:\s*([^;]+)", body):
            out[mode].setdefault(name, val.strip())
    for mode in out:
        missing = [t for t in BASE_TOKENS + SEG_TOKENS if t not in out[mode]]
        if missing:
            sys.exit(f"build_skins: styles.css no longer defines {missing} for {mode} — update BASE_TOKENS")
    return out


# ───────────────────────── the skins ─────────────────────────
# Seeds only: surfaces, ink, and the five signal colours. Everything else (chip tints, hover,
# header band, selection, borders) is derived the way Classic derives it, then every ink is
# walked to the contrast floor. `glass` is how opaque the nav bar and the panel frame are over
# the backdrop; `fx` lists the strongest backdrop colours that can sit behind that glass.
# `grad` (optional) is the fill for active pills; its stops are checked against the pill ink.

SKINS = [
    dict(
        id="synthwave", name="Synthwave", icon="🌆",
        vibe="Vaporwave by day, Outrun by night",
        light=dict(bg="#f3e6ff", panel="#fffcff", border="#e0c9f4", text="#2b1b4d", muted="#74659a",
                   accent="#b11fd0", accent2="#0aa7c4", bull="#0a8355", bear="#d4245a", amber="#a05a00",
                   info="#3d5ad1", glass=0.74, grad=["#c21fb8", "#7c3aed"],
                   fx=[("#ff7cc8", .60), ("#5cc8ff", .50), ("#ffb45c", .80), ("#b18cff", .50)],
                   vars={"fx-grid": "rgba(177, 31, 208, .22)"}),
        dark=dict(bg="#0c0420", panel="#150b2e", border="#3a2372", text="#efe9ff", muted="#a193cf",
                  accent="#e46bff", accent2="#35e3ff", bull="#3df5a0", bear="#ff5d7a", amber="#ffc857",
                  info="#7cc7ff", glass=0.72, grad=["#ff6bd6", "#b77bff"],
                  fx=[("#ff3d94", .62), ("#35e3ff", .34), ("#ffc23c", .72), ("#a855f7", .46)],
                  vars={"fx-grid": "rgba(255, 92, 214, .55)"}),
    ),
    dict(
        id="matrix", name="Matrix", icon="🟩",
        vibe="Green-bar printout by day, phosphor rain by night",
        light=dict(bg="#e6eedf", panel="#fbfdf8", border="#c3d8ba", text="#11251a", muted="#56705f",
                   accent="#083a20", accent2="#1f8a3f", bull="#0a7d4c", bear="#c62d2d", amber="#946000",
                   info="#1f66b3", glass=0.78,
                   fx=[("#0f4f2a", .10), ("#2e9e4f", .30)], vars={"fx-scan": "transparent"}),
        dark=dict(bg="#020a04", panel="#07130b", border="#1a4f2b", text="#d9f7de", muted="#74a883",
                  accent="#c9ff3d", accent2="#00ff66", bull="#2ee6a0", bear="#ff5a5a", amber="#ffb62e",
                  info="#5ad1ff", glass=0.70,
                  fx=[("#b4ffc8", .45), ("#00ff66", .30)], vars={"fx-scan": "rgba(0, 0, 0, .17)"}),
    ),
    dict(
        id="aurora", name="Aurora", icon="🌌",
        vibe="Opal sky by day, northern lights by night",
        light=dict(bg="#edf2fa", panel="#ffffff", border="#d7e0f0", text="#14213a", muted="#64748f",
                   accent="#4a4fe0", accent2="#14b8a6", bull="#0f7f4b", bear="#cf2f4a", amber="#966000",
                   info="#2563c9", glass=0.70,
                   fx=[("#34e0a1", .46), ("#8f7bff", .42), ("#4cc3ff", .44), ("#ff8ac9", .34)]),
        dark=dict(bg="#050a16", panel="#0c1424", border="#22304c", text="#e8f1ff", muted="#8a9bb8",
                  accent="#6cc4ff", accent2="#4dffb5", bull="#46e08b", bear="#ff6470", amber="#f2c14e",
                  info="#a9b6ff", glass=0.66,
                  fx=[("#2dffa0", .42), ("#8b5cf6", .52), ("#22d3ee", .38), ("#ff5ca8", .26)]),
    ),
    dict(
        id="acid", name="Acid", icon="🍄",
        vibe="Groovy poster by day, blacklight by night",
        props=dict(cast=[dict(glyph="🦋", n=2, path="fly", size=16, dur=50, tint="colour", inner="flap")]),
        light=dict(bg="#ffefd2", panel="#fffdf8", border="#ecd3a8", text="#2d1a0e", muted="#7b6350",
                   accent="#7a2bd6", accent2="#ff6a00", bull="#1a7f37", bear="#c9302c", amber="#965800",
                   info="#2a62c9", glass=0.74, grad=["#8a2be2", "#c2257f"],
                   fx=[("#ff4fa3", .50), ("#ff7a1a", .52), ("#ffd400", .62), ("#19b8a6", .42)]),
        dark=dict(bg="#12050f", panel="#1b0b18", border="#4d2247", text="#fdeeff", muted="#b897ba",
                  accent="#c98aff", accent2="#ff8a00", bull="#4fe38a", bear="#ff6161", amber="#ffd23f",
                  info="#6fb8ff", glass=0.70, grad=["#ff8ad8", "#c98aff", "#ffb35c"],
                  fx=[("#ff2e93", .56), ("#ff8a00", .50), ("#00e5d0", .32), ("#7a2bff", .62)]),
    ),
    dict(
        id="prism", name="Prism", icon="💿",
        vibe="Hologram foil by day, oil slick by night",
        props=dict(cast=[dict(glyph="✨", n=5, path="flicker", size=14, dur=14, tint="colour")]),
        light=dict(bg="#f0f1f8", panel="#ffffff", border="#dadef0", text="#181a2e", muted="#666b85",
                   accent="#5a3df0", accent2="#00a3c7", bull="#0d8050", bear="#d12b4f", amber="#936000",
                   info="#2b62d9", glass=0.68, grad=["#ffb8e0", "#c5ccff", "#aeeeff"], ink="#1b1440",
                   fx=[("#ff8fd2", .60), ("#93a8ff", .60), ("#7fe3ff", .60), ("#ffe27a", .60)],
                   vars={"fx-edge-a": "#ff9ed8", "fx-edge-b": "#6fd3ff", "fx-sheen": "rgba(255, 255, 255, .8)"}),
        dark=dict(bg="#09090f", panel="#111119", border="#2c2c42", text="#ecebff", muted="#9492b0",
                  accent="#a594ff", accent2="#5eead4", bull="#4ade80", bear="#fb6a7d", amber="#f5c451",
                  info="#7db4ff", glass=0.68, grad=["#ff9bd5", "#a594ff", "#7ee8ff"], ink="#12102a",
                  fx=[("#ff5cc8", .36), ("#7c5cff", .42), ("#2ee6d6", .30), ("#ffc857", .22), ("#ffffff", .12)],
                  vars={"fx-edge-a": "rgba(255, 92, 200, .6)", "fx-edge-b": "rgba(46, 230, 214, .55)",
                        "fx-sheen": "rgba(255, 255, 255, .12)"}),
    ),
    dict(
        id="cyberpunk", name="Cyberpunk", icon="⚡",
        vibe="Hazard yellow by day, neon city by night",
        light=dict(bg="#faf5bd", ground="#fcee0a", panel="#ffffff", border="#d9d3a0", text="#0a0a0c", muted="#5f5a2e",
                   accent="#005f87", accent2="#0a0a0c", bull="#0a7a3c", bear="#c81e4a", amber="#875500",
                   info="#4338ca", glass=0.86, tint="#f6f0b0",
                   fx=[("#0a0a0c", .16), ("#ffffff", .60), ("#ff8a00", .40)]),
        dark=dict(bg="#07070c", panel="#0f0f17", border="#2d2d44", text="#f3f3f7", muted="#9a9ab0",
                  accent="#2fc4ff", accent2="#fcee0a", bull="#19f5a1", bear="#ff3d67", amber="#ffb224",
                  info="#b49cff", glass=0.74,
                  fx=[("#fcee0a", .30), ("#ff2a6d", .40), ("#2fc4ff", .40)]),
    ),
    # ── wave 2 (2026-10-02): six more, with the daily rotation in mind — each a different art ──
    dict(
        id="kaleidoscope", name="Kaleidoscope", icon="🔮",
        vibe="Candy pinwheel by day, spinning mandala by night",
        props=dict(cast=[dict(glyph="🦋", n=3, path="fly", size=15, dur=44, tint="colour", inner="flap")]),
        light=dict(bg="#fbeef6", panel="#ffffff", border="#efcfe2", text="#2a1230", muted="#7a5c78",
                   accent="#b81fc9", accent2="#0ea5e9", bull="#0a8050", bear="#d3285a", amber="#9a5b00",
                   info="#3b5fd9", glass=0.76, grad=["#c026d3", "#7c3aed"],
                   fx=[("#ff5fb0", .50), ("#ffd166", .55), ("#6ee7ff", .50), ("#b388ff", .50)]),
        dark=dict(bg="#110818", panel="#1a0f24", border="#43295a", text="#f6ecff", muted="#b39ccb",
                  accent="#f0abfc", accent2="#67e8f9", bull="#4ade80", bear="#ff6b8a", amber="#ffc94a",
                  info="#93c5fd", glass=0.72, grad=["#f472b6", "#c084fc"],
                  fx=[("#ff3fa4", .46), ("#ffb000", .40), ("#22d3ee", .40), ("#a855f7", .52)]),
    ),
    dict(
        id="abyss", name="Abyss", icon="🪼",
        vibe="Tide pool by day, bioluminescent deep by night",
        props=dict(cast=[dict(glyph="🐠", n=3, path="fly", size=15, dur=70, tint="colour", low=True)]),
        light=dict(bg="#e4f4f3", panel="#ffffff", border="#bfe0dc", text="#0f2a2e", muted="#557479",
                   accent="#0a6aa0", accent2="#2dd4bf", bull="#0b7f45", bear="#cf2f45", amber="#946000",
                   info="#2563c9", glass=0.74,
                   fx=[("#5eead4", .42), ("#38bdf8", .38), ("#99f6e4", .70), ("#818cf8", .30)]),
        dark=dict(bg="#02101a", panel="#07192a", border="#184258", text="#e3f6ff", muted="#86a9bd",
                  accent="#3cc8f8", accent2="#34d399", bull="#3ee89a", bear="#ff6b7d", amber="#f5c04b",
                  info="#93b4ff", glass=0.70,
                  fx=[("#22d3ee", .40), ("#2dd4bf", .36), ("#a5f3fc", .60), ("#6366f1", .45)]),
    ),
    dict(
        id="noir", name="Noir", icon="🎬",
        vibe="Newsprint by day, film noir by night",
        light=dict(bg="#efece6", panel="#fbfaf7", border="#d6d1c7", text="#141413", muted="#5f5d58",
                   accent="#1a1a1a", accent2="#8a877f", bull="#0f7a3c", bear="#c22a2a", amber="#8f5a00",
                   info="#2c4f8a", glass=0.82,
                   fx=[("#141413", .12), ("#ffffff", .55), ("#141413", .28)]),
        dark=dict(bg="#0a0a0a", panel="#141414", border="#333331", text="#f2f0eb", muted="#a3a09a",
                  accent="#f2f0eb", accent2="#7a7872", bull="#4cdc8a", bear="#ff6b6b", amber="#f3c45c",
                  info="#9db8ff", glass=0.76,
                  fx=[("#ffffff", .10), ("#ffffff", .20), ("#000000", .62)]),
    ),
    dict(
        id="nebula", name="Nebula", icon="🪐",
        vibe="Observatory dawn by day, deep space by night",
        props=dict(cast=[dict(glyph="🛸", n=1, path="fly", size=16, dur=90, tint="colour")]),
        light=dict(bg="#eceefb", panel="#ffffff", border="#d4d8f2", text="#15162e", muted="#65688a",
                   accent="#5b21b6", accent2="#db2777", bull="#0f7f4b", bear="#d02b55", amber="#946000",
                   info="#2563c9", glass=0.72, grad=["#6d28d9", "#be185d"],
                   fx=[("#c084fc", .48), ("#f9a8d4", .48), ("#67e8f9", .40), ("#fde68a", .45)]),
        dark=dict(bg="#05020f", panel="#0d0920", border="#2a2150", text="#ebe6ff", muted="#9d94c4",
                  accent="#c4b5fd", accent2="#f472b6", bull="#4ade80", bear="#fb7185", amber="#fcd34d",
                  info="#7dd3fc", glass=0.66, grad=["#a78bfa", "#f472b6"],
                  fx=[("#7c3aed", .52), ("#db2777", .38), ("#0ea5e9", .34), ("#f59e0b", .24)]),
    ),
    dict(
        id="hypno", name="Hypno", icon="🌀",
        vibe="Op-art by day, hypnosis by night",
        light=dict(bg="#f4f4f1", panel="#ffffff", border="#d8d8d2", text="#111111", muted="#5b5b57",
                   accent="#1d4ed8", accent2="#111111", bull="#0d7a3e", bear="#c42b2b", amber="#8f5a00",
                   info="#6d28d9", glass=0.82,
                   fx=[("#111111", .13), ("#1d4ed8", .16), ("#ffffff", .70)]),
        dark=dict(bg="#060606", panel="#111113", border="#313136", text="#f4f4f6", muted="#a3a3ab",
                  accent="#8ec5ff", accent2="#ffffff", bull="#4ade80", bear="#ff6b6b", amber="#f5c451",
                  info="#c4b5fd", glass=0.76,
                  fx=[("#ffffff", .13), ("#8ec5ff", .28), ("#000000", .70)]),
    ),
    dict(
        id="lava", name="Lava", icon="🌋",
        vibe="Terracotta and turquoise by day, a lava lamp by night",
        light=dict(bg="#fbe9dc", panel="#fffaf6", border="#ecc9b5", text="#2c1510", muted="#7d5a4c",
                   accent="#0a6ea8", accent2="#ff6a1a", bull="#0e7a3e", bear="#c42f2a", amber="#935600",
                   info="#2b5fd0", glass=0.78,
                   fx=[("#ff5a1f", .42), ("#ffb703", .44), ("#ff2d55", .30), ("#ffffff", .55)]),
        dark=dict(bg="#0c0504", panel="#170b09", border="#4a2419", text="#fff1ea", muted="#c09a8c",
                  accent="#67e8f9", accent2="#ff6a1a", bull="#4ade80", bear="#ff6b5e", amber="#ffbe3d",
                  info="#93c5fd", glass=0.74,
                  fx=[("#ff3d00", .50), ("#ff9800", .42), ("#ff1744", .34), ("#ffd600", .26)]),
    ),
    # ── wave 3 (2026-10-02): six skins after films and anime the owner named. First built under generic names;
    #    the owner then said "dont worry about copyrights" — franchise names and signature motifs, drawn in CSS ──
    dict(
        id="spiderman", name="Spider-Man", short="Spidey", icon="🕷",
        vibe="Friendly-neighbourhood red and blue: webs, halftone, a swing through the city",
        props=dict(glyph="🕷", search="Search the city…", cursor="🕷", tip="Spider-Man — with great power comes great responsibility",
                   nav={"home": "🕸", "msectors": "🗞", "rotation": "🏙", "highlow": "🕷", "gap": "💥", "dd:Options": "📸", "mrm": "🧪"},
                   cast=[dict(glyph="🕷", n=1, path="drop", size=18, dur=22, tint="silhouette")], enter="web"),
        light=dict(bg="#eef2fb", panel="#ffffff", border="#cfd8ef", text="#111a3a", muted="#5e678a",
                   accent="#1e3a8a", accent2="#dc2626", bull="#0f7f4b", bear="#d12b2b", amber="#946000",
                   info="#2563c9", glass=0.78,
                   fx=[("#dc2626", .32), ("#1e3a8a", .22), ("#3b82f6", .32), ("#ffffff", .5)]),
        dark=dict(bg="#060a1a", panel="#0d1328", border="#26315a", text="#eaf0ff", muted="#97a3cc",
                  accent="#93c5fd", accent2="#ff3b3b", bull="#4ade80", bear="#ff6b6b", amber="#f5c451",
                  info="#c4b5fd", glass=0.72,
                  fx=[("#ff3b3b", .42), ("#4f7cff", .36), ("#2563eb", .40), ("#ffffff", .10)]),
    ),
    dict(
        id="batman", name="Batman", short="Batman", icon="🦇",
        vibe="Gotham: the Bat-Signal in the clouds, a skyline below, rain-grey by day",
        props=dict(glyph="🦇", search="Search the Batcomputer…", cursor="🦇", tip="Batman — I am the night",
                   nav={"home": "🦇", "msectors": "🌃", "rotation": "🏙", "highlow": "🔦", "gap": "💥", "dd:Options": "🃏", "mrm": "🖥"},
                   cast=[dict(glyph="🦇", n=3, path="fly", size=15, dur=38, tint="silhouette", inner="flap")], enter="signal"),
        light=dict(bg="#e9ecf0", panel="#fbfcfd", border="#c9d0da", text="#0f172a", muted="#5b6472",
                   accent="#1e293b", accent2="#f5c518", bull="#0f7a3e", bear="#c42b2b", amber="#8f5a00",
                   info="#2b4fd0", glass=0.82,
                   fx=[("#0f172a", .40), ("#f5c518", .30), ("#ffffff", .55), ("#94a3b8", .30)]),
        dark=dict(bg="#070a10", panel="#0f141c", border="#26303f", text="#e9eef5", muted="#98a3b3",
                  accent="#94a3b8", accent2="#f5c518", bull="#4ade80", bear="#ff6b6b", amber="#f5c451",
                  info="#93c5fd", glass=0.78,
                  fx=[("#000000", .75), ("#f5c518", .30), ("#dbe4f0", .16), ("#334155", .50)]),
    ),
    dict(
        id="sololeveling", name="Solo Leveling", short="Arise", icon="👑",
        vibe="Arise: the Shadow Monarch's violet army, the System's blue window",
        props=dict(glyph="👑", search="Search the Gate…", cursor="⚔", tip="Solo Leveling — Arise",
                   nav={"home": "⚔", "msectors": "🌀", "rotation": "💎", "highlow": "🆙", "gap": "🚪", "dd:Options": "🔑", "mrm": "📜"},
                   cast=[dict(glyph="👤", n=4, path="rise", size=18, dur=26, tint="violet")], enter="system"),
        light=dict(bg="#eeeafa", panel="#ffffff", border="#d6cdf0", text="#1a1433", muted="#6a6290",
                   accent="#3730a3", accent2="#7c3aed", bull="#0f7f4b", bear="#d02b55", amber="#946000",
                   info="#2563c9", glass=0.74,
                   fx=[("#7c3aed", .36), ("#4f46e5", .28), ("#a78bfa", .42), ("#2563eb", .28)]),
        dark=dict(bg="#07040f", panel="#100a1d", border="#2f2350", text="#ece6ff", muted="#a497c9",
                  accent="#818cf8", accent2="#a855f7", bull="#4ade80", bear="#fb7185", amber="#fcd34d",
                  info="#7dd3fc", glass=0.70,
                  fx=[("#6d28d9", .52), ("#3b82f6", .38), ("#a855f7", .42), ("#1d4ed8", .34)]),
    ),
    dict(
        id="aot", name="Attack on Titan", short="Titan", icon="🧱",
        vibe="Beyond the Walls: stone, steam, and a red sky over Paradis at night",
        props=dict(glyph="🧱", search="Scout beyond the Walls…", cursor="🗡", tip="Attack on Titan — Shinzou wo sasageyo",
                   nav={"home": "🏰", "msectors": "🗺", "rotation": "⚔", "highlow": "🧱", "gap": "💥", "dd:Options": "🕊", "mrm": "📖"},
                   cast=[dict(glyph="🐎", n=3, path="fly", size=16, dur=46, tint="silhouette", inner="gallop", low=True),
                         dict(glyph="☁", n=2, path="fly", size=22, dur=120, tint="silhouette")], enter="steam"),
        light=dict(bg="#ece6d8", panel="#fbf8f1", border="#cfc4ae", text="#1f1a14", muted="#6b6052",
                   accent="#44403c", accent2="#8b5a2b", bull="#0e7a3e", bear="#c9262c", amber="#875a00",
                   info="#2b5fd0", glass=0.80,
                   fx=[("#1f1a14", .12), ("#ffffff", .60), ("#b91c1c", .22), ("#8b5a2b", .26)]),
        dark=dict(bg="#0e0b09", panel="#19140f", border="#3d3128", text="#f3ece2", muted="#b0a391",
                  accent="#d6d3d1", accent2="#ef4444", bull="#4ade80", bear="#ff6b5e", amber="#ffbe3d",
                  info="#93c5fd", glass=0.76,
                  fx=[("#ffffff", .07), ("#e5e7eb", .16), ("#dc2626", .42), ("#f59e0b", .22)]),
    ),
    dict(
        id="jjk", name="Jujutsu Kaisen", short="JJK", icon="⛩",
        vibe="Domain Expansion: Infinity blue, cursed red, a torii in the Shibuya night",
        props=dict(glyph="⛩", search="Search the cursed…", cursor="👹", tip="Jujutsu Kaisen — Domain Expansion",
                   nav={"home": "⛩", "msectors": "🌀", "rotation": "🏙", "highlow": "👁", "gap": "💥", "dd:Options": "🧿", "mrm": "📿"},
                   cast=[dict(glyph="👹", n=4, path="flicker", size=17, dur=19, tint="silhouette")], enter="ring"),
        light=dict(bg="#e8ecf7", panel="#ffffff", border="#cbd5ea", text="#0f1733", muted="#5d6788",
                   accent="#0c4a6e", accent2="#7c3aed", bull="#0f7f4b", bear="#d02b55", amber="#946000",
                   info="#4338ca", glass=0.76,
                   fx=[("#38bdf8", .42), ("#7c3aed", .32), ("#ef4444", .22), ("#0ea5e9", .30)]),
        dark=dict(bg="#03050e", panel="#0a0f22", border="#1f2a4d", text="#e6ecff", muted="#8f9ac0",
                  accent="#bae6fd", accent2="#a855f7", bull="#4ade80", bear="#fb7185", amber="#fcd34d",
                  info="#c4b5fd", glass=0.70,
                  fx=[("#38bdf8", .52), ("#7c3aed", .48), ("#ef4444", .38), ("#ffffff", .20)]),
    ),
    dict(
        id="demonslayer", name="Demon Slayer", short="Slayer", icon="🌊",
        vibe="Water Breathing: Tanjiro's checker, Nezuko's pink, Rengoku's flame",
        props=dict(glyph="🌊", search="Search the Corps…", cursor="🗡", tip="Demon Slayer — Total Concentration Breathing",
                   nav={"home": "🌊", "msectors": "🔥", "rotation": "🏯", "highlow": "🗡", "gap": "🌙", "dd:Options": "🎋", "mrm": "🌸"},
                   cast=[dict(glyph="🌸", n=6, path="fall", size=14, dur=16, tint="colour")], enter="slash"),
        light=dict(bg="#e9f1ec", panel="#ffffff", border="#c6dccd", text="#10231b", muted="#567066",
                   accent="#86198f", accent2="#0ea5e9", bull="#0b7f45", bear="#cf2f45", amber="#946000",
                   info="#2563c9", glass=0.78,
                   fx=[("#10231b", .20), ("#0ea5e9", .36), ("#f472b6", .38), ("#f97316", .36)]),
        dark=dict(bg="#06100b", panel="#0d1a12", border="#22402f", text="#eaf6ee", muted="#93b3a1",
                  accent="#e879f9", accent2="#38bdf8", bull="#3ee89a", bear="#ff6b7d", amber="#f5c04b",
                  info="#93b4ff", glass=0.72,
                  fx=[("#16a34a", .30), ("#38bdf8", .42), ("#f472b6", .42), ("#f97316", .46)]),
    ),
]

# PROPS (2026-10-02, owner: "make themes more interactive instead of just colors"). A skin may place characters,
# symbols and small interactions around the chrome. Data, not code: every field below is rendered by the same
# plumbing (skins.base.css section 4 + skins.src.js). NOTHING here takes a pixel of layout — badges and the title
# emblem are absolutely positioned pseudo-elements, the cast is a fixed overlay, the rest is placeholder text,
# the favicon, the tab title and the cursor — and nothing sits under the data.
#   glyph   the skin's mark: favicon, tab-title prefix, search-placeholder prefix, title emblem (default: icon)
#   search  the search box placeholder while the skin is on (the glyph is prefixed; default: the app's own text)
#   cursor  a glyph drawn as a silhouette cursor with a white outline (default: none)
#   tip     one line for the skin button's tooltip (default: none)
#   nav     badges beside nav entries: {tab id | "dd:<dropdown name>": glyph}
#   cast    characters on a fixed overlay above the chrome's top band: dict(glyph, n, path, size, dur, tint, inner, low)
#           path: fly (across the band) | fall (petals, full height) | drop (down a thread, back up) | flicker | rise
#           tint: silhouette | violet | colour     inner: flap | gallop     low: fly along the band's floor
#   enter   one-shot effect when the skin is picked: fade (default) | signal | web | system | ring | slash | steam
# LOADING (2026-10-04, owner: "whenever I open any page … it shows loading only. possible to make it theme specific").
# The app's own "Loading…" placeholder (static markup: #table-wrap > .placeholder on the Cockpit, #main > .loading on
# the siblings) is dressed by CSS in the skin's line and mark from the first paint — skins.js puts data-skin-loading on
# the root in <head> and removes it the moment the app's first render replaces the placeholder. Nothing is fetched,
# nothing waits: the page cannot load a millisecond slower. One line per skin; the mark defaults to the glyph.
LOAD = {
    "synthwave": "Rewinding the tape…", "matrix": "Wake up…", "aurora": "Waiting for the lights…", "acid": "Tuning in…",
    "prism": "Refracting…", "cyberpunk": "Jacking in…", "kaleidoscope": "Turning the scope…", "abyss": "Diving…",
    "noir": "Developing the film…", "nebula": "Crossing the void…", "hypno": "Look into the spiral…", "lava": "Warming the lamp…",
    "spiderman": "Thwip…", "batman": "Lighting the signal…", "sololeveling": "[ SYSTEM ] Loading dungeon…",
    "aot": "Scouting beyond the Walls…", "jjk": "DOMAIN EXPANSION", "demonslayer": "Total concentration… breathing",
}
LOAD_MARK = {"matrix": "▮", "sololeveling": "⟦ ARISE ⟧"}

NAV_KEYS = {"home", "msectors", "rotation", "highlow", "gap", "ma", "swing", "candles", "chartpat", "volume", "options",
            "optstrat", "oi", "paper", "picks", "opicks", "ibd_summary", "mrm", "models",
            "dd:Technicals", "dd:Options", "mrm"}
CAST_PATHS = {"fly", "fall", "drop", "flicker", "rise"}
CAST_TINTS = {"silhouette", "violet", "colour"}
ENTERS = {"fade", "signal", "web", "system", "ring", "slash", "steam"}


def validate_props(s):
    """-> list of problems with a skin's props (typos never reach the page)."""
    p, out = s.get("props") or {}, []
    for k in (p.get("nav") or {}):
        if k not in NAV_KEYS:
            out.append(f"nav key {k!r} is not a nav entry")
    for c in p.get("cast") or []:
        if c.get("path") not in CAST_PATHS or c.get("tint", "silhouette") not in CAST_TINTS:
            out.append(f"cast {c.get('glyph')}: path/tint")
        if c.get("inner") not in (None, "flap", "gallop"):
            out.append(f"cast {c.get('glyph')}: inner")
    if p.get("enter", "fade") not in ENTERS:
        out.append(f"enter {p.get('enter')!r}")
    return out


# The daily rotation (skins.js: a visitor who has not pinned a skin sees ROTATION[day % n], the day
# counted at the visitor's local midnight; the same date gives the same skin on all three sites).
# Ordered so neighbouring days differ in mood: no two purples, no two monochromes, in a row.
ROTATION = ["synthwave", "abyss", "noir", "spiderman", "kaleidoscope", "aot", "matrix", "nebula", "batman",
            "cyberpunk", "lava", "jjk", "aurora", "hypno", "sololeveling", "acid", "prism", "demonslayer"]

FLOOR = dict(  # WCAG contrast floors; Classic's own values are printed beside them by `report`
    text_panel=10.0, text_bg=8.5, text_hover=8.5, text_heat=7.0, muted_panel=4.6, muted_thead=4.5,
    muted_glass=4.0, ink=4.6, chip=4.5, on_accent=4.5, seg=4.5,
    muted_soft=dict(light=4.5, dark=4.6),    # Classic: 4.09 light, 4.66 dark
    muted_well=4.5,                          # Classic: 4.33 light
    data=4.5,                                # anything that is data, however small or secondary
)


def derive(mode, s):
    """Seeds -> the full token set, with every ink walked to its contrast floor."""
    dark = mode == "dark"
    P, BG, T = s["panel"], s["bg"], s["text"]
    notes = []
    t = {"bg": BG, "panel": P, "text": T, "border": s["border"]}
    t["row-border"] = mix(P, s["border"], 0.50)
    tint = s.get("tint", BG)
    t["thead"] = s.get("thead") or (mix(P, s["border"], 0.30) if dark else mix(P, tint, 0.62))

    def fix(name, col, bgs, floor):
        for bg in bgs:
            col, moved = ensure(col, bg, floor, lighter=dark)
            if moved:
                notes.append(f"{name} walked to {col} for {floor}:1 on {bg}")
        return col

    chip_base = BG if dark else P
    chip_share = 0.14 if dark else 0.115
    # inks sit on the panel, on the header band, and on --bg, which the app also uses for inset
    # wells (Home tiles) — so they are walked until they hold on all three
    accent = fix("accent", s["accent"], [P, BG, t["thead"]], FLOOR["ink"])
    t["hover"] = mix(P, accent, 0.09 if dark else 0.045)
    t["muted"] = fix("muted", s["muted"], [P], FLOOR["muted_panel"])
    t["muted"] = fix("muted", t["muted"], [t["thead"]], FLOOR["muted_thead"])
    t["muted"] = fix("muted", t["muted"], [BG], FLOOR["muted_well"])
    # the hover / selected-row wash: as much accent as Classic uses, less if the accent is so
    # bright that secondary text on the wash would drop under the floor
    share = 0.20 if dark else 0.11
    while share > 0.04 and (contrast(t["muted"], mix(P, accent, share)) < FLOOR["muted_soft"][mode]
                            or contrast(accent, mix(P, accent, share)) < FLOOR["data"]):
        share -= 0.005
    t["accent-soft"] = mix(P, accent, share)
    for k in ("bull", "bear", "amber"):
        bgk = mix(chip_base, s[k], chip_share)
        t[k] = fix(k, s[k], [P, BG, t["thead"]], FLOOR["ink"])
        t[k] = fix(k, t[k], [bgk], FLOOR["chip"])
        t[k + "-bg"] = bgk
    t["accent"] = accent
    t["blue-chip-bg"] = mix(chip_base, s["info"], 0.16 if dark else 0.12)
    t["blue-chip"] = fix("blue-chip", s["info"], [t["blue-chip-bg"], P], FLOOR["chip"])
    t["grey-chip-bg"] = mix(P, T, 0.06 if dark else 0.10)
    t["muted"] = fix("muted", t["muted"], [t["grey-chip-bg"], t["accent-soft"], t["hover"]], FLOOR["data"])
    t["grey-chip"] = fix("grey-chip", t["muted"] if dark else mix(t["muted"], T, 0.25), [t["grey-chip-bg"]], FLOOR["chip"])
    t["sel-wash"] = rgba(T, 0.09 if dark else 0.075)
    t["sel-block"] = rgba(t["muted"], 0.24 if dark else 0.20)
    t["sel-bar"] = mix(t["muted"], T, 0.6 if dark else 0.4)
    # skin-only tokens
    t["accent-2"] = s["accent2"]
    ink = s.get("ink")
    fills = s.get("grad") or [accent]      # a gradient fill covers the flat accent behind it
    if not ink:
        white_ok = all(contrast("#ffffff", f) >= FLOOR["on_accent"] for f in fills)
        ink = "#ffffff" if white_ok else mix(BG if dark else T, "#000000", 0.35)
    t["on-accent"] = ink                   # ink on an active pill (its gradient, where the skin has one)
    t["on-flat"] = "#ffffff" if contrast("#ffffff", accent) >= FLOOR["on_accent"] else mix(BG if dark else T, "#000000", 0.35)
    t["glass"] = rgba(P, s["glass"])
    t["ground"] = s.get("ground", BG)      # the page itself; --bg doubles as the colour of inset wells
    # always set, even to none: a preview tile inside the page must not inherit the page skin's gradient
    t["accent-grad"] = ("linear-gradient(90deg, " + ", ".join(s["grad"]) + ")") if s.get("grad") else "none"
    # backdrop colours: the art in skins.base.css paints with exactly these, so what the glass
    # check below measures is what is on screen
    for i, (col, a) in enumerate(s["fx"], 1):
        t[f"fx-{i}"] = rgba(col, a)
    for k, v in (s.get("vars") or {}).items():
        t[k] = v
    eff = fx_effective(s)
    t["tile-art"] = f"linear-gradient(125deg, {eff[0]} 0%, {t['ground']} 50%, {eff[min(1, len(eff) - 1)]} 100%)"
    t.update(extra_inks(mode, t))
    return t, notes


def heat_bgs(panel):
    """The two strongest heat fills app.js can lay on the table surface."""
    return mix(panel, HEAT_UP, HEAT_DIM), mix(panel, HEAT_DN, HEAT_DIM)


def extra_inks(mode, t):
    """The inks (and one opacity) web/readable.css paints with — for any look, a skin or Classic.

    ink-2       secondary ink that holds the data floor on EVERY data surface: panel, wells, header
                band, hover wash, both heat fills and a 14% tint of itself (a neutral chip)
    amber-ink   the caution colour, on the panel, on both heat fills and on a 14% tint of itself
    bull-ink    up / down as text on a tint or a heat fill of their own colour (tinted chips, badges)
    bear-ink
    accent-ink  the accent as text on the hover / selected wash
    dim-op      how far a thin-data cell may be faded as a whole (text and fill together) and still
                hold the floor
    """
    dark = mode == "dark"
    P, T = t["panel"], t["text"]
    up, dn = heat_bgs(P)
    F = FLOOR["data"] + 0.12      # walked to a little over the floor: the page has tints this list only approximates
    ink2 = t["muted"]
    for _ in range(3):
        for surf in (P, t["bg"], t["thead"], t["accent-soft"], t["hover"], up, dn, mix(P, ink2, 0.14)):
            ink2 = ensure(ink2, surf, F, lighter=dark)[0]
    amber = t["amber"]
    for _ in range(2):
        for surf in (P, up, dn, mix(P, amber, 0.14)):
            amber = ensure(amber, surf, F, lighter=dark)[0]
    bases = (P, t["bg"], t["thead"])
    accent = t["accent"]
    face_tints = [mix(P, h, 0.16) for h in FACE_HUES] + [t["amber-bg"], t["blue-chip-bg"], t["bull-bg"]]
    for _ in range(2):
        for surf in [P, t["bg"], t["thead"], t["accent-soft"], t["hover"]] + [mix(b, accent, 0.14) for b in bases] + face_tints:
            accent = ensure(accent, surf, F, lighter=dark)[0]
    bull, bear = t["bull"], t["bear"]
    for _ in range(2):
        for surf in [P, up] + [mix(b, bull, 0.14) for b in bases]:
            bull = ensure(bull, surf, F, lighter=dark)[0]
        for surf in [P, dn] + [mix(b, bear, 0.16) for b in bases]:
            bear = ensure(bear, surf, F, lighter=dark)[0]
        for surf in [mix(b, amber, 0.14) for b in bases]:
            amber = ensure(amber, surf, F, lighter=dark)[0]
        for surf in [mix(b, ink2, 0.14) for b in bases]:
            ink2 = ensure(ink2, surf, F, lighter=dark)[0]
    op = 0.45
    while op < 0.995 and not all(contrast(mix(P, T, op), mix(P, b, op)) >= F for b in (P, up, dn, t["thead"], t["accent-soft"])):
        op += 0.01
    return {"ink-2": ink2, "amber-ink": amber, "accent-ink": accent, "bull-ink": bull, "bear-ink": bear, "dim-op": f"{op:.2f}"}


def classic_readable(mode, c):
    """Classic's own tokens with each ink walked only as far as the data floor on the surfaces it is
    used on, plus the readability inks. -> (tokens that change or are new, notes). Surfaces, the
    accent and the heat fill are never touched."""
    dark = mode == "dark"
    t = {k: c[k] for k in BASE_TOKENS if k.startswith("#") or True}
    notes, out = [], {}

    def walk(name, surfaces, floor=FLOOR["data"] + 0.08):
        col = t[name]
        for surf in surfaces:
            col = ensure(col, surf, floor, lighter=dark)[0]
        if col != t[name]:
            notes.append(f"{name} {t[name]} -> {col}")
            out[name] = t[name] = col

    walk("muted", [t["panel"], t["thead"], t["bg"], t["grey-chip-bg"], t["accent-soft"], t["hover"]])
    for k in ("bull", "bear", "amber"):
        walk(k, [t["panel"], t["bg"], t["thead"], t[k + "-bg"]])
    walk("blue-chip", [t["blue-chip-bg"], t["panel"]])
    walk("grey-chip", [t["grey-chip-bg"]])
    for k in SEG_TOKENS:
        col = c[k]
        for surf in (t["thead"], t["bg"], t["panel"]):
            col = ensure(col, surf, FLOOR["seg"], lighter=dark)[0]
        if col != c[k]:
            notes.append(f"{k} {c[k]} -> {col}")
            out[k] = col
    out.update(extra_inks(mode, t))
    # active pills print white on the accent. Where white does not hold the floor on it (Classic dark:
    # 3.68:1) the FILL is walked darker — the accent itself, as text and rule colour, is left alone.
    fill = t["accent"]
    if contrast("#ffffff", fill) < FLOOR["on_accent"] + 0.08:
        L, C, H = oklch(fill)
        while contrast("#ffffff", fill) < FLOOR["on_accent"] + 0.08 and L > 0.2:
            L -= 0.004
            fill = from_oklch(L, C, H)
        notes.append(f"accent-fill {t['accent']} -> {fill}")
    out["accent-fill"] = fill
    return out, notes


def fx_effective(s):
    """Each backdrop colour as it lands on the page ground at its own alpha."""
    return [mix(s.get("ground", s["bg"]), col, a) for col, a in s["fx"]]


def derive_segs(mode, thead, classic, surfaces=()):
    """Classic's nine column-band colours, walked (hue kept) until they hold 4.5:1 on this header."""
    # All nine are always emitted. A skin's light block outranks Classic's dark block (same
    # specificity, later file), so a band left out of the dark block would inherit the LIGHT value.
    out = {}
    for k in SEG_TOKENS:
        col = classic[mode][k]
        for surf in (thead,) + tuple(surfaces):
            col = ensure(col, surf, FLOOR["seg"], lighter=(mode == "dark"))[0]
        out[k] = col
    return out


def heat_stats(panel, text):
    up, dn = mix(panel, HEAT_UP, HEAT_DIM), mix(panel, HEAT_DN, HEAT_DIM)
    return dict(up=dE(panel, up), dn=dE(panel, dn), apart=dE(up, dn),
                text=min(contrast(text, up), contrast(text, dn)))


def validate(skin_id, mode, s, t, classic):
    """-> list of (check, value, floor, ok). Classic is the yardstick for the relative checks."""
    dark = mode == "dark"
    c = classic[mode]
    P = t["panel"]
    rows = []

    def ck(name, val, floor, ok=None):
        rows.append((name, val, floor, (val >= floor) if ok is None else ok))

    yp = lum(P)
    ck("polarity: panel luminance", yp, 0.04 if dark else 0.80, (yp <= 0.04) if dark else (yp >= 0.80))
    ybg = min(lum(t["bg"]), lum(t["ground"])) if not dark else max(lum(t["bg"]), lum(t["ground"]))
    ck("polarity: page luminance", ybg, 0.06 if dark else 0.70, (ybg <= 0.06) if dark else (ybg >= 0.70))
    ck("text on panel", contrast(t["text"], P), FLOOR["text_panel"])
    ck("text on page / wells", min(contrast(t["text"], t["bg"]), contrast(t["text"], t["ground"])), FLOOR["text_bg"])
    ck("muted on wells", contrast(t["muted"], t["bg"]), FLOOR["muted_well"])
    ck("text on row hover", contrast(t["text"], t["accent-soft"]), FLOOR["text_hover"])
    ck("muted on panel", contrast(t["muted"], P), FLOOR["muted_panel"])
    ck("muted on header band", contrast(t["muted"], t["thead"]), FLOOR["muted_thead"])
    ck("muted on row hover", contrast(t["muted"], t["accent-soft"]), FLOOR["muted_soft"][mode])
    for k in ("accent", "bull", "bear", "amber"):
        ck(f"{k} on panel", contrast(t[k], P), FLOOR["ink"])
    for k in ("accent", "bull", "bear", "amber"):
        ck(f"{k} on wells / header band", min(contrast(t[k], t["bg"]), contrast(t[k], t["thead"])), FLOOR["chip"])
    for k in ("bull", "bear", "amber"):
        ck(f"{k} chip", contrast(t[k], t[k + "-bg"]), FLOOR["chip"])
    ck("blue chip", contrast(t["blue-chip"], t["blue-chip-bg"]), FLOOR["chip"])
    ck("grey chip", contrast(t["grey-chip"], t["grey-chip-bg"]), FLOOR["chip"])
    fills = s.get("grad") or [t["accent"]]
    ck("pill ink on its fill", min(contrast(t["on-accent"], f) for f in fills), FLOOR["on_accent"])
    ck("ink on flat accent", contrast(t["on-flat"], t["accent"]), FLOOR["on_accent"])
    # glass: the frame and nav are translucent; take the strongest backdrop colour behind them
    worst = [mix(P, f, 1 - s["glass"]) for f in fx_effective(s)] + [mix(P, t["ground"], 1 - s["glass"])]
    ck("muted on glass (worst backdrop)", min(contrast(t["muted"], w) for w in worst), FLOOR["muted_glass"])
    ck("text on glass (worst backdrop)", min(contrast(t["text"], w) for w in worst), FLOOR["text_hover"])
    # meaning: signal colours stay in their hue families and the accent stays clear of them
    for k, band in (("bull", 28), ("bear", 28), ("amber", 28)):
        gap = hue_gap(oklch(t[k])[2], oklch(c[k])[2])
        rows.append((f"{k} hue within {band}° of Classic", gap, band, gap <= band))
    for k in ("bull", "bear", "amber"):
        ck(f"accent clear of {k} (ΔE)", dE(t["accent"], t[k]), 15.0)
    ck("bull clear of bear (ΔE)", dE(t["bull"], t["bear"]), 0.9 * dE(c["bull"], c["bear"]))
    # heat fill: as visible as on Classic (90% of its distance), and text stays readable on it
    h, hc = heat_stats(P, t["text"]), heat_stats(c["panel"], c["text"])
    ck("heat up-fill visible (ΔE)", h["up"], 0.90 * hc["up"])
    ck("heat down-fill visible (ΔE)", h["dn"], 0.90 * hc["dn"])
    ck("heat up vs down apart (ΔE)", h["apart"], 0.90 * hc["apart"])
    ck("text on full heat", h["text"], FLOOR["text_heat"])
    up, dn = heat_bgs(P)
    ck("secondary ink on every data surface", min(contrast(t["ink-2"], b) for b in (P, t["bg"], t["thead"], t["accent-soft"], t["hover"], up, dn, mix(P, t["ink-2"], 0.14))), FLOOR["data"])
    ck("caution ink on heat", min(contrast(t["amber-ink"], b) for b in (P, up, dn)), FLOOR["data"])
    ck("accent text on hover wash", min(contrast(t["accent-ink"], b) for b in (t["accent-soft"], t["hover"], P)), FLOOR["data"])
    ck("up / down ink on own tint", min(contrast(t["bull-ink"], mix(P, t["bull-ink"], 0.14)), contrast(t["bull-ink"], up),
                                         contrast(t["bear-ink"], mix(P, t["bear-ink"], 0.16)), contrast(t["bear-ink"], dn)), FLOOR["data"])
    op = float(t["dim-op"])
    ck("thin-data cell at its fade", min(contrast(mix(P, t["text"], op), mix(P, b, op)) for b in (P, up, dn)), FLOOR["data"])
    return rows


def build_all(classic):
    built, failures = [], []
    for s in SKINS:
        entry = dict(meta=s, modes={})
        for mode in ("light", "dark"):
            t, notes = derive(mode, s[mode])
            segs = derive_segs(mode, t["thead"], classic, (t["bg"], t["panel"]))
            rows = validate(s["id"], mode, s[mode], t, classic)
            for name, val, floor, ok in rows:
                if not ok:
                    failures.append(f"{s['id']}/{mode}: {name} = {val:.2f} (floor {floor:.2f})")
            entry["modes"][mode] = dict(tokens=t, segs=segs, notes=notes, rows=rows)
        # the light block also matches in dark mode, so every token it sets must be re-set by the dark block
        leak = set(entry["modes"]["light"]["tokens"]) - set(entry["modes"]["dark"]["tokens"])
        if leak:
            failures.append(f"{s['id']}: light-only tokens would leak into dark mode: {sorted(leak)}")
        built.append(entry)
    for s in SKINS:
        for prob in validate_props(s):
            failures.append(f"{s['id']}: props — {prob}")
    ids = [s["id"] for s in SKINS]
    for sid in ids:
        if sid not in LOAD:
            failures.append(f"{sid}: no loading line in LOAD")
    if sorted(ROTATION) != sorted(ids) or len(set(ROTATION)) != len(ROTATION):
        failures.append(f"ROTATION must list every skin exactly once: {sorted(set(ids) ^ set(ROTATION))}")
    return built, failures


def classic_rows(classic, mode):
    c = classic[mode]
    h = heat_stats(c["panel"], c["text"])
    return [("text on panel", contrast(c["text"], c["panel"])), ("muted on panel", contrast(c["muted"], c["panel"])),
            ("muted on header band", contrast(c["muted"], c["thead"])), ("muted on row hover", contrast(c["muted"], c["accent-soft"])),
            ("accent on panel", contrast(c["accent"], c["panel"])), ("muted on wells", contrast(c["muted"], c["bg"])),
            ("text on page / wells", contrast(c["text"], c["bg"])),
            ("accent on wells / header band", min(contrast(c["accent"], c["bg"]), contrast(c["accent"], c["thead"]))),
            ("bull on wells / header band", min(contrast(c["bull"], c["bg"]), contrast(c["bull"], c["thead"]))),
            ("bear on wells / header band", min(contrast(c["bear"], c["bg"]), contrast(c["bear"], c["thead"]))),
            ("amber on wells / header band", min(contrast(c["amber"], c["bg"]), contrast(c["amber"], c["thead"]))),
            ("bull on panel", contrast(c["bull"], c["panel"])), ("bear on panel", contrast(c["bear"], c["panel"])),
            ("amber on panel", contrast(c["amber"], c["panel"])), ("bull chip", contrast(c["bull"], c["bull-bg"])),
            ("bear chip", contrast(c["bear"], c["bear-bg"])), ("amber chip", contrast(c["amber"], c["amber-bg"])),
            ("pill ink on its fill", contrast("#ffffff", c["accent"])), ("heat up-fill visible (ΔE)", h["up"]),
            ("heat down-fill visible (ΔE)", h["dn"]), ("heat up vs down apart (ΔE)", h["apart"]), ("text on full heat", h["text"])]


def report(built, classic):
    for mode in ("light", "dark"):
        base = dict(classic_rows(classic, mode))
        names = [r[0] for r in built[0]["modes"][mode]["rows"]]
        print(f"\n=== {mode.upper()}  (✗ = below floor) ===")
        print(f"{'check':36s} {'floor':>6s} {'classic':>8s} " + " ".join(f"{e['meta']['id'][:9]:>9s}" for e in built))
        for i, name in enumerate(names):
            cells = []
            for e in built:
                _, val, floor, ok = e["modes"][mode]["rows"][i]
                cells.append(f"{val:8.2f}{' ' if ok else '✗'}")
            floor = built[0]["modes"][mode]["rows"][i][2]
            b = f"{base[name]:8.2f}" if name in base else "       –"
            print(f"{name:36s} {floor:6.2f} {b} " + " ".join(cells))
    for e in built:
        for mode in ("light", "dark"):
            for n in e["modes"][mode]["notes"]:
                print(f"note {e['meta']['id']}/{mode}: {n}")


# ───────────────────────── CSS / JS emission ─────────────────────────

def token_block(tokens, segs, indent="  "):
    extra = [k for k in tokens if k not in BASE_TOKENS]
    lines = [f"{indent}--{k}: {tokens[k]};" for k in BASE_TOKENS + extra]
    lines += [f"{indent}--{k}: {v};" for k, v in segs.items()]
    return "\n".join(lines)


def tokens_css(built, classic):
    out = []
    # Classic, for the picker's preview tiles only — the page root never carries data-skin="classic"
    for mode, sel in (("light", '.sk-tile[data-skin="classic"]'),
                      ("dark", '.sk-tile[data-skin="classic"][data-theme="dark"]')):
        body = "\n".join(f"  --{k}: {classic[mode][k]};" for k in BASE_TOKENS)
        body += "\n  --tile-art: none;\n  --accent-grad: none;"      # never the current skin's art on the Classic tile
        out.append(f"{sel} {{\n{body}\n}}")
    for e in built:
        sid = e["meta"]["id"]
        for mode in ("light", "dark"):
            m = e["modes"][mode]
            suffix = '[data-theme="dark"]' if mode == "dark" else ""
            sel = f':root[data-skin="{sid}"]{suffix},\n.sk-tile[data-skin="{sid}"]{suffix}'
            if mode == "light":   # a light tile inside a dark page must not inherit the dark block
                sel += f',\n.sk-tile[data-skin="{sid}"][data-theme="light"]'
            out.append(f"{sel} {{\n{token_block(m['tokens'], m['segs'])}\n}}")
    return "\n".join(out)


def on_accent_css():
    """Every rule that prints white on an accent fill, re-pointed at --on-accent.

    Skins with a bright accent (neon on a dark ground) need dark ink on it. The selectors are read
    from the app's own stylesheets at build time, so a new active-pill rule is picked up by a
    rebuild. :where() keeps each rule's original specificity — a later file wins the tie, and a
    more specific variant in the app's CSS still beats it, exactly as it beats the original.
    """
    rules, seen = [], set()
    sheets = sorted(p for p in WEB.glob("*.css") if p.name not in GENERATED_SHEETS)
    for p in sheets:
        css = re.sub(r"/\*.*?\*/", "", p.read_text(encoding="utf8"), flags=re.S)
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", css):
            solid = re.search(r"(?<![-\w])color:\s*#fff\b", body)
            soft = re.search(r"(?<![-\w])color:\s*rgba\(\s*255\s*,\s*255\s*,\s*255\s*,\s*([\d.]+)\s*\)", body)
            if not (solid or soft):
                continue
            fill = bool(re.search(r"background[^;]*var\(--accent\b", body))
            for one in (x.strip() for x in " ".join(sel.split()).split(",")):
                if not one or one in seen or one.startswith("@"):
                    continue
                seen.add(one)
                decl = "color: var(--on-accent);"   # a count inside an active pill was white at 80%: it is data, it takes the full ink
                if fill:
                    decl += " background-image: var(--accent-grad, none);"
                rules.append(f":where(:root[data-skin]) {one} {{ {decl} }}")
    return "\n".join(rules), len(rules)


def split_selectors(sel):
    """Split a selector list at top-level commas only — :is(a, b) stays one selector."""
    out, depth, cur = [], 0, ""
    for ch in sel:
        depth += ch == "("
        depth -= ch == ")"
        if ch == "," and depth == 0:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    return [x for x in out + [cur.strip()] if x]


def css_rules(css):
    """-> [(selector, body)] for plain style rules, descending one level into @media; other at-rules skipped."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out, i, n = [], 0, len(css)
    while i < n:
        j = css.find("{", i)
        if j < 0:
            break
        sel = " ".join(css[i:j].split())
        depth, k = 1, j + 1
        while k < n and depth:
            depth += css[k] == "{"
            depth -= css[k] == "}"
            k += 1
        body = css[j + 1:k - 1]
        if sel.startswith("@media"):
            out += css_rules(body)
        elif not sel.startswith("@"):
            out.append((sel, body))
        i = k
    return out


GENERATED_SHEETS = ("skins.css", "readable.css")


def app_rules():
    """Every plain rule in the app's own stylesheets: [(selector, body)], one selector per entry."""
    out = []
    for p in sorted(WEB.glob("*.css")):
        if p.name in GENERATED_SHEETS:
            continue
        for sel, body in css_rules(p.read_text(encoding="utf8")):
            for one in split_selectors(sel):
                out.append((one, body))
    return out


def gates_css(classic):
    """Column-group tags (.gate-*) are painted in one fixed set of mid-tones. Each takes the column-band
    ink of the nearest hue, which has a light and a dark value and holds 4.5:1 on the header band."""
    seg_h = {k: oklch(classic["dark"][k]) for k in SEG_TOKENS}
    cols = {}
    for sel, body in app_rules():
        m = re.fullmatch(r"\.(gate-[a-z0-9-]+)", sel)
        c = re.search(r"--gate-c:\s*(#[0-9a-fA-F]{3,6})", body)
        if m and c:
            cols.setdefault(c.group(1).lower(), []).append(m.group(1))
    taken, lines = set(), []
    for col in sorted(cols, key=lambda h: -oklch(h)[1]):      # most saturated first: it has the clearest hue
        L, C, H = oklch(col)
        if C < 0.035:
            tok = "seg-mkt"
        else:
            free = [k for k in SEG_TOKENS if k != "seg-mkt" and k not in taken] or [k for k in SEG_TOKENS if k != "seg-mkt"]
            tok = min(free, key=lambda k: hue_gap(H, seg_h[k][2]))
            taken.add(tok)
        lines.append(", ".join(f".{c}" for c in sorted(cols[col])) + f" {{ --gate-c: var(--{tok}); }}   /* was {col} */")
    return "\n".join(lines), sum(len(v) for v in cols.values())


def tint_chip_css():
    """Chips that paint `color: var(--tc)` on a 13–14% tint of the same colour: point --tc at the ink that
    is checked on such a tint."""
    ink = {"muted": "ink-2", "bull": "bull-ink", "bear": "bear-ink", "amber": "amber-ink", "accent": "accent-ink"}
    lines, seen = [], set()
    for sel, body in app_rules():
        m = re.search(r"--tc:\s*var\(--(muted|bull|bear|amber|accent)\)", body)
        if m and sel not in seen:
            seen.add(sel)
            lines.append(f"{sel} {{ --tc: var(--{ink[m.group(1)]}); }}")
    return "\n".join(lines), len(lines)


def classic_fill_css():
    """Classic only: the active pills (white on an accent fill) take --accent-fill. :where() keeps each
    rule's own specificity, so a more specific variant in the app's CSS still wins, as it always did."""
    lines, seen = [], set()
    for sel, body in app_rules():
        if sel in seen or "::" in sel:
            continue
        if re.search(r"(?<![-\w])color:\s*#fff\b", body) and re.search(r"background[^;]*var\(--accent\b", body):
            seen.add(sel)
            lines.append(f":where(:root:not([data-skin])) {sel} {{ background-color: var(--accent-fill); }}")
    lines.append(":root:not([data-skin]) .dsw a.here { background-color: var(--accent-fill); }   /* its own rule is an inline <style> in the body */")
    return "\n".join(lines), len(lines)


def pill_count_css():
    """Counts inside active pills are white at 80–88%: full white on Classic (skins repoint them at --on-accent)."""
    lines, seen = [], set()
    for sel, body in app_rules():
        if sel not in seen and re.search(r"(?<![-\w])color:\s*rgba\(\s*255\s*,\s*255\s*,\s*255\s*,\s*0?\.\d+\s*\)", body):
            seen.add(sel)
            lines.append(f"{sel} {{ color: #fff; }}")
    return "\n".join(lines), len(lines)


def matrix_clip_css():
    """Text the app cuts off with an ellipsis keeps the proportional face on Matrix: monospace is about a
    fifth wider, and a wider face would hide characters Classic shows."""
    face = 'system-ui, -apple-system, "Segoe UI", Roboto, Helvetica, Arial, sans-serif'
    lines, seen = [], set()
    for sel, body in app_rules():
        if sel not in seen and re.search(r"text-overflow:\s*ellipsis", body) and "::" not in sel:
            seen.add(sel)
            lines.append(f':where(:root[data-skin="matrix"]) {sel} {{ font-family: {face}; letter-spacing: normal; }}')
    return "\n".join(lines), len(lines)


def classic_tokens_css(classic):
    blocks, notes = {}, {}
    for mode in ("light", "dark"):
        blocks[mode], notes[mode] = classic_readable(mode, classic[mode])
    for k in blocks["light"]:             # the light block also matches in dark mode: re-set everything it sets
        if k not in blocks["dark"]:
            blocks["dark"][k] = classic["dark"][k]
    out = []
    for mode, sel in (("light", ":root"), ("dark", ':root[data-theme="dark"]')):
        body = "\n".join(f"  --{k}: {v};" for k, v in blocks[mode].items())
        out.append(f"{sel} {{\n{body}\n}}")
    return "\n".join(out), notes


def cursor_svg(glyph):
    """A glyph as a 28px silhouette cursor with a white outline (an SVG data URI; browsers that cannot show it fall back to auto)."""
    from urllib.parse import quote
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" width="28" height="28" viewBox="0 0 28 28">'
           '<filter id="f" x="-20%" y="-20%" width="140%" height="140%">'
           '<feMorphology in="SourceAlpha" operator="dilate" radius="1.4" result="d"/>'
           '<feFlood flood-color="#ffffff" result="w"/><feComposite in="w" in2="d" operator="in" result="o"/>'
           '<feColorMatrix in="SourceGraphic" type="matrix" values="0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 1 0" result="b"/>'
           '<feMerge><feMergeNode in="o"/><feMergeNode in="b"/></feMerge></filter>'
           f'<text x="14" y="22" font-size="20" text-anchor="middle" filter="url(#f)">{glyph}</text></svg>')
    return "data:image/svg+xml;utf8," + quote(svg, safe="")


def props_css(built):
    """The CSS side of a skin's props: the title emblem (a custom property the shared rule prints), nav badges
    (content only — the shared rule positions them), and the cursor."""
    out = []
    for e in built:
        sid, meta = e["meta"]["id"], e["meta"]
        p = meta.get("props") or {}
        emblem = p.get("title", p.get("glyph") or meta["icon"])
        if emblem and sid != "cyberpunk":        # cyberpunk clips its title to a plate; an emblem outside it would be cut
            out.append(f':root[data-skin="{sid}"] {{ --sk-emblem: "{emblem}"; }}')
        for key, glyph in (p.get("nav") or {}).items():
            sel = f'.nav-dd-btn[data-default="{key[3:]}"]' if key.startswith("dd:") else f'.nav-item[data-tab="{key}"]'
            out.append(f':root[data-skin="{sid}"] {sel}::before {{ content: "{glyph}"; }}')
        if p.get("cursor"):
            out.append(f':root[data-skin="{sid}"] body {{ cursor: url("{cursor_svg(p["cursor"])}") 4 4, auto; }}')
        word = LOAD[sid].replace('"', '\\"')
        mark = LOAD_MARK.get(sid, p.get("glyph") or meta["icon"])
        out.append(f':root[data-skin="{sid}"] {{ --sk-load-word: "{word}"; --sk-load-mark: "{mark}"; }}')
    return "\n".join(out)


def manifest_props(meta):
    """What skins.js needs of a skin's props: the glyph, the placeholder, the tip, the cast, the entrance."""
    p = meta.get("props") or {}
    out = {"glyph": p.get("glyph") or meta["icon"], "enter": p.get("enter", "fade")}
    for k in ("search", "tip", "cast"):
        if p.get(k):
            out[k] = p[k]
    return out


def manifest(built):
    return [dict(id="classic", name="Classic", icon="◻", vibe="The original light and dark")] + [
        dict(id=e["meta"]["id"], name=e["meta"]["name"], icon=e["meta"]["icon"], vibe=e["meta"]["vibe"],
             props=manifest_props(e["meta"]), **({"short": e["meta"]["short"]} if e["meta"].get("short") else {}))
        for e in built]


def render_outputs(built, classic):
    """-> (skins.css text, skins.js text, number of pill-ink rules). Pure: writes nothing."""
    base = (HERE / "skins.base.css").read_text(encoding="utf8")
    oa, n_oa = on_accent_css()
    css = base.replace("/*@TOKENS@*/", tokens_css(built, classic)).replace("/*@ON_ACCENT@*/", oa)
    css = css.replace("/*@MATRIX_CLIP@*/", matrix_clip_css()[0])
    css = css.replace("/*@PROPS@*/", props_css(built))
    if "/*@" in css:
        sys.exit("build_skins: an unreplaced /*@…@*/ placeholder is left in skins.base.css")
    head = ("/* skins.css — GENERATED by skins/build_skins.py from skins/skins.base.css.\n"
            "   Do not edit here: change the source and run `python3 skins/build_skins.py build`. */\n")
    js = (HERE / "skins.src.js").read_text(encoding="utf8")
    js = js.replace("/*@MANIFEST@*/[]", json.dumps(manifest(built), ensure_ascii=False))
    js = js.replace("/*@ROTATION@*/[]", json.dumps(ROTATION))
    if "/*@" in js:
        sys.exit("build_skins: an unreplaced /*@…@*/ placeholder is left in skins.src.js")
    jhead = ("/* skins.js — GENERATED by skins/build_skins.py from skins/skins.src.js.\n"
             "   Do not edit here: change the source and run `python3 skins/build_skins.py build`. */\n")
    return head + css, jhead + js, n_oa


def render_readable(classic):
    """-> (readable.css text, counts). The always-on readability layer: Classic's inks + generated rules."""
    base = (HERE / "readable.base.css").read_text(encoding="utf8")
    tok, notes = classic_tokens_css(classic)
    gates, n_g = gates_css(classic)
    tc, n_t = tint_chip_css()
    pc, n_p = pill_count_css()
    cf, n_f = classic_fill_css()
    css = (base.replace("/*@CLASSIC_TOKENS@*/", tok).replace("/*@GATES@*/", gates)
           .replace("/*@TINT_CHIPS@*/", tc).replace("/*@PILL_COUNTS@*/", pc).replace("/*@CLASSIC_FILL@*/", cf))
    if "/*@" in css:
        sys.exit("build_skins: an unreplaced /*@…@*/ placeholder is left in readable.base.css")
    return css, dict(gates=n_g, tint_chips=n_t, pill_counts=n_p, notes=notes)


def write_outputs(built, classic):
    css, js, n_oa = render_outputs(built, classic)
    (WEB / "skins.css").write_text(css, encoding="utf8")
    (WEB / "skins.js").write_text(js, encoding="utf8")
    rd, counts = render_readable(classic)
    (WEB / "readable.css").write_text(rd, encoding="utf8")
    return n_oa


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "report"
    classic = read_classic()
    built, failures = build_all(classic)
    if cmd == "report":
        report(built, classic)
    if failures:
        print(f"\nbuild_skins: {len(failures)} check(s) below floor:")
        for f in failures:
            print("  ✗ " + f)
        if cmd != "report":
            return 1
    elif cmd != "build":
        print(f"\nbuild_skins: all checks pass — {len(SKINS)} skins x 2 modes")
    if cmd == "build":
        n_oa = write_outputs(built, classic)
        print(f"build_skins: wrote web/skins.css + web/skins.js — {len(SKINS)} skins x 2 modes, "
              f"{n_oa} pill-ink rules, all checks pass")
    # The sibling dashboards (Bonds & Credit, Nation Tracker) wear the same skins, generated from
    # this palette and skins.base.css by build_sibling_skins.py — keep them in step with one command.
    if cmd in ("build", "check") and (HERE / "build_sibling_skins.py").exists():
        import build_sibling_skins as sib
        if all(site["web"].is_dir() for site in sib.SITES.values()):
            return sib.main([sys.argv[0], cmd])
        print("build_skins: sibling dashboards not found beside this repo — skipped")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
