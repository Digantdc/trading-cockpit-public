# SKINS_STATE — skins (themes beside light/dark) for markets.digantdc.com

Resume file. Started 2026-09-30. **LIVE on markets.digantdc.com since 2026-09-30 ~22:30 SGT** (owner: "publish skins"),
on all three dashboards. Not committed.

## What it is
Owner ask: "trippy themes" that work in light and dark. A second axis: `<html data-skin="…">` re-tints the app's colour
tokens and dresses the chrome; `data-theme` (Auto/Light/Dark button) is untouched, so every skin has a light and a dark
side. Classic = no attribute = the app exactly as before. No data, engine, app.js or styles.css edits.
Skins: synthwave, matrix (mono type, rain canvas, scan lines), aurora, acid, prism, cyberpunk; since 2026-10-02 also
kaleidoscope, abyss, noir, nebula, hypno, lava (wave 2) and spiderman, batman, sololeveling, aot, jjk, demonslayer (wave 3,
films and anime, CSS-drawn motifs) — 18 in all, and a Daily rotation that is the default (see Wave 2 below).

## Wave 2 — six more skins + the daily rotation (2026-10-02, owner: "check if more trippy designs and skins can be
## added … setup a routine to change skins daily … compatible across light and dark … all data easily readable")
Skins now 12 (+ Classic): kaleidoscope (rotating conic mandalas), abyss (caustics, rising bubbles, bioluminescent glow),
noir (halftone, vignette, a spotlight sweep, film grain at night, serif title), nebula (a spiral galaxy turning once in
four minutes, Hubble-palette clouds, breathing stars), hypno (concentric rings that breathe, a turning spiral, a
checkerboard floor in perspective), lava (terracotta + turquoise by day, a lava lamp by night). Seeds in `SKINS`, art
in `skins.base.css` under "character", sibling brand/shape rules in `siblings.base.css`; nothing else changed.
- **Daily rotation = the picker, not a job.** `ROTATION` in `build_skins.py` (12 ids, ordered so neighbouring days differ
  in mood; the build refuses a list that is not every skin exactly once) is emitted into `skins.js`. A browser with no
  saved choice gets `DEFAULT = 'daily'` → `ROTATION[days % 12]`, days counted at the visitor's LOCAL midnight (so one
  date = one skin for everyone, on all three sites). "🗓 Daily" is the first card in the picker (wears today's skin, names
  tomorrow's); the header button reads "🗓 <today's skin>". Pinning a skin — or Classic, which is now saved by name — stops
  the rotation in that browser; `?skin=daily` previews it. A tab left open rolls over at midnight (timer + visibility/
  focus re-check). To make the rotation opt-in instead: `DEFAULT = 'classic'` in `skins.src.js`, build, bump, deploy.
  No server, cron, launchd or deploy is involved — the date decides. 2026-10-02 = Matrix, 10-03 = Nebula.
- Generator checks: all 24 variants pass (two cyan accents were moved bluer to stay ΔE ≥ 15 from the up-green; Nebula's
  stars went into the CSS like Aurora's instead of the `fx` list, which the glass check reads as a backdrop).
- `readability_sweep.py` and `header_sweep.py` now take the skin list from `build_skins.SKINS` (were six hardcoded ids).
- Tests: `tests/test_skins.py` 26 (rotation is a permutation and is in skins.js; no choice / unknown / 'daily' → today's
  skin; 'classic' pinned → nothing; `?skin=daily` not saved), `tests/test_sibling_skins.py` 8 (counts from the generator).
- Cache-busters: Cockpit `skins.css?v=5`, `skins.js?v=4`; siblings `skins.css?v=7`, `skins.js?v=4`.
- Sweeps (headless Chrome, all 26 looks = Classic + 12 skins x light/dark), after the fixes below:
  - header_sweep: 0 rows added on all three sites, every skin, 281 widths. (First run: Noir's serif and Hypno's 900
    weight on the siblings' `.brand` cost the Nation Tracker a row at 434–446 / 884 / 1406px — the widths where its
    header fits exactly — so the siblings keep their own brand type for those two; the Cockpit title still changes.)
  - readability_sweep: Cockpit 62 views — 0 under 3:1 in every look; below 4.5: skins dark 0, skins light 3–9, Classic
    39 light / 81 dark (the accent-on-hover UI states listed above, left on purpose). Bonds 8 views and Nation 21 views —
    0 and 0 in every look. Newly cut off: 0 everywhere.
  - LESSON: the first run reported the six new looks as all-zero — the in-page auditors (`readability.js`, `audit.js`,
    `sibling_checks.js`) carried their own hardcoded six-skin lists, so "0 hard" meant "not measured". They now read
    the skin ids from the page's own skins.css (`skinsInPage()`, `window.__SKINS` overrides; the sweep injects the
    generator's list). A column that reads 0 where Classic reads thousands is a look that was not audited.
- Readability found on the way (Company Financials tab, `web/company_fin.css`, built after the readable layer; it failed on
  Classic too): values inside chart bars were white at 95% on a 78%-opacity accent bar (1.8:1 on a dark skin with a light
  accent); growth sub-rows carry the app's own heat fill INLINE at up to 32% alpha (stronger than the 22% the layer's
  inks are checked on) under 11px muted data; the projection heading in amber at 85%; the outflow figure in a fixed
  orange. Fixed in `readable.base.css` section 8b, ink only: both label kinds print the text ink with a 3px panel-colour
  halo (`paint-order: stroke`; `readability.js` now treats such a halo as the label's background, and the ink test
  whitelists the stroke properties); heat-filled growth cells print the text ink like every other heat cell (the fill is
  untouched); the rest take `--ink-2` / `--amber-ink`. Cockpit `readable.css?v=2`.
- Performance note: new art animates transforms only on statically blurred layers (the pattern Aurora set); Lava's blobs
  were first written with an animated border-radius, which repaints a blurred layer every frame — changed before shipping.
- Not committed (not asked).

## Wave 4 — props: characters, symbols and interactions (2026-10-02, owner: "all new skins looks basic, use
## different characters, symbols, colors at different places … make themes more interactive instead of just colors.
## treat this a starting point and find best way to implement it")
Refined brief: a skin should feel like its world, not just a palette — a themed glyph in the search box before typing,
emblems beside the nav names and the title, a themed favicon / tab title / cursor, characters moving in the chrome,
a one-shot entrance when a skin is picked, hover micro-animations; never under the data, never a header row, inks
untouched, Motion switch and reduced-motion respected, light and dark, declared per skin as data.
Built as a PROPS LAYER: `props=dict(...)` on a skin seed in `build_skins.py` (fields documented there: glyph, search,
cursor, tip, nav, cast, enter) → generated per-skin CSS at `/*@PROPS@*/` (title emblem var, nav badges as
`::before` content, an SVG-silhouette cursor on body) + shared plumbing in `skins.base.css` section 4 (badge
geometry + hover pop, emblem bob, cast overlay `#skin-cast` with five paths — fly / fall / drop / flicker / rise — and
flap / gallop inner animations, entrance keyframes per effect) + runtime in `skins.src.js` (placeholders with a
MutationObserver re-apply, favicon link, tab title, cast build, `data-skin-enter` for 1.8s on a pick / rollover).
The siblings get the cursor and the cast/placeholder/favicon/title through the same JS; nav/title selectors match
nothing there. The readability auditor skips `#skin-cast`. Tests: props validated against NAV_KEYS / CAST_PATHS /
ENTERS (the build refuses a typo), per-skin badge rules carry `content` only.
The six franchise skins have full props (Bat-Signal pop + bats flying with flapping wings + Batcomputer search + 🦇
cursor…; "⟦ ARISE ⟧" + shadow soldiers rising; "DOMAIN EXPANSION" + cursed spirits flickering + ring; a katana slash +
petals falling; horses galloping + steam; a spider dropping on a thread + web spread). The trippy twelve get the cheap
set (glyph everywhere, fade-in) and a cast where it fits (butterflies, sparkles, fish, a UFO).
Not one pixel of layout: the header sweep stays valid; the lesson about the long names holds (`short` labels).
Guard change: `build_sibling_skins.name_clashes` now flags a site's own DEFINITION or an unguarded read of a Cockpit
token name, not a read with a fallback — `tip_cards.css` (another lane, 17:59 the same day) reads them with fallbacks.
Cache-busters: Cockpit `skins.css?v=8`, `skins.js?v=7`; siblings `skins.css?v=10`, `skins.js?v=7`.
- Sweeps (all 38 looks): header_sweep 0 rows added on all three sites, every skin, 281 widths (badges and emblem
  are out of flow, as designed). readability_sweep: Cockpit 62 views — 0 under 3:1 in every look; below 4.5: skins
  dark 0, skins light 3–5, Classic 37 light / 81 dark (unchanged UI states). Bonds 8 and Nation 21 views — 0 and 0.
  Gate PASS → published 2026-10-02 18:20 SGT (with the hover-cards lane's tip_cards files, which were already live);
  `cockpit deploy verify` OK; live manifest carries props.
- Verified by hand on the Cockpit (Batman, dark): 6 nav badges, the title emblem, "🦇 Search the Batcomputer…",
  favicon + tab title, 3 bats in the cast overlay (z 9991), the silhouette cursor, the tooltip line; the Technicals
  dropdown still opens; picking Solo Leveling sets data-skin-enter, prints "⟦ ARISE ⟧" and rebuilds the cast.
- Badge pass (owner, same evening: "can icons be more relevant to the theme … there is heart in solo leveling"): every
  badge must be a symbol FROM the world, never filler. Solo Leveling: Gate 🚪 (Pre-open Gaps), level-up 🆙 (Levels), mana
  crystal 💎 (Markets), dungeon key 🔑 (Options), quest log 📜 (Model Hub). Batman: Batcomputer 🖥. Spider-Man: Peter's
  camera 📸. JJK: curse ward 🧿. Demon Slayer: demon moon 🌙, wisteria 🌸. Cockpit `skins.css?v=9`, siblings `v=11`.
- Sweep hygiene (23:29–23:36): a header sweep failed on EVERY look, Classic included (+36px at 434/458/482px, button
  "apart" at 326–482px) while the hover-cards lane was writing guide_cards.* / tip_cards.js / index.html into web/
  (23:33–23:35); a fresh load at 458px showed nothing and the re-run at 23:36 passed. LESSON: a sweep that fails on
  Classic+button too is measuring someone else's half-written files — check web/ mtimes against the sweep window and
  re-run before chasing it. Deploy held until that lane says guide_cards is ready (a full deploy carries web/ whole).
- Themed loading (2026-10-04, owner: "it shows loading only. possible to make it theme specific … if it'll increase
  loading time then it's not worth it"): CSS on the app's OWN loading elements, so load time cannot change. (1) The boot
  placeholder (#table-wrap > .placeholder on the Cockpit, #main > .loading on the siblings) wears the skin's mark + line
  (`LOAD` / `LOAD_MARK` in build_skins.py → `--sk-load-mark/-word`) while `data-skin-loading` is on the root: skins.js
  sets it in <head> before the first paint and clears it the moment the first render replaces the placeholder (a
  MutationObserver on its parent; 20s safety). (2) Section loaders — .cv-wait (company view), .mi-wait, .h6-wait — get
  the pulsing mark above/before their own text, which stays because it says what is loading. Per-skin effects: JJK's
  expanding "DOMAIN EXPANSION" ring, Solo Leveling's System window, the spider's swing, the Bat-Signal's glow, Matrix's
  blinking cursor. Motion off / reduced-motion: static. Cockpit `skins.css?v=10`, `skins.js?v=8`; siblings `v=12`/`v=8`.
- Ideas not built (next if wanted): a per-skin sound-free "idle" moment (the Bat-Signal flashing when the data is
  stale), themed empty-state lines, themed loading glyph, a Props on/off switch beside Motion, a cursor trail.

## Wave 3 — six skins from films and anime (2026-10-02, owner: "possible to add movies and anime skin like Spiderman,
## batman, Solo leveling, Attack on titan, Jujutsu Kaisen, Demon slayer?" → then "dont worry about copyrights. just build
## the skins from the named movies and anime")
18 skins now. First shipped under generic names (webslinger, vigil, monarch, titan, domain, breath); on the owner's word
renamed to the franchises with their signature motifs added — everything is still CSS drawn, no images:
- spiderman 🕷 "Spider-Man" (header: Spidey): red/blue, two webs (spokes + rings) in opposite corners, halftone, comic title.
- batman 🦇 "Batman": Gotham — a searchlight sweeping the clouds carrying the Bat-Signal (`.fx2 b`: a disc of the beam's
  light with a bat silhouette clip-path cut from it), two skyline bands; rain-grey by day.
- sololeveling 👑 "Solo Leveling" (header: Arise): violet shadow mist rising, the System's blue line and a glowing
  bordered System window (`.fx2 b`) with a title bar and text lines.
- aot 🧱 "Attack on Titan" (header: Titan): parchment/stone, the Wall (running-bond mortar lines) fading upward, steam,
  a red sky at night.
- jjk ⛩ "Jujutsu Kaisen" (header: JJK): indigo void, a ring of cursed-blue arcs turning around a violet core, a red
  crescent, a torii gate low on the left (`.fx2 b`, gradients).
- demonslayer 🌊 "Demon Slayer" (header: Slayer): Tanjiro's checker band, Water-Breathing seigaiha waves, Rengoku's
  flame glow, Nezuko's pink blossom glow.
Mechanics: every skin's fx2 layer has an empty `<b>` child (skins.js makes it for Synthwave's grid floor) — the extra
motifs use it, so no change to the mount code. A `short` field in the seed is what the HEADER BUTTON prints (the picker
card shows the full name): "🗓 Attack on Titan" would have widened the button, and the header sweep cannot see label
width (it measures with the button on its initial label). Accents stay clear of the signal colours: a franchise's
signature red or yellow is ART ONLY (the generator refuses a red accent as "not clear of bear", yellow as "not clear of
amber"); Demon Slayer's pink moved to fuchsia for the same reason (pink-700 was ΔE 5.7 from the down-red). Attack on
Titan's light red/amber nudged apart for the siblings' chart-hue check (12.0 floor). No sibling brand rules (the Nation
header lesson), no radius changes. ROTATION is 18 ids; `DEFAULT = 'daily'` unchanged.
Cache-busters: Cockpit `skins.css?v=7`, `skins.js?v=6`; siblings `skins.css?v=9`, `skins.js?v=6`.
- Sweeps (generic-name build, same palettes and art minus the three motifs; all 38 looks): header_sweep 0 rows added on
  all three sites, every skin, 281 widths. readability_sweep: Cockpit 62 views — 0 under 3:1 in every look; below 4.5:
  new skins dark 0, light 3–5 (Classic 40 light / 81 dark, the UI states left on purpose). Bonds 8 views and Nation 21
  views — 0 and 0 in every look. Re-run after the rename + motifs (readability, all three sites): identical — Cockpit
  0 under 3:1 everywhere, new skins dark 0 / light 3–5 below 4.5; Bonds and Nation 0 and 0. Gate PASS → published
  2026-10-02 17:45 SGT (owner: "publish it when the sweeps pass"); `cockpit deploy verify` OK; Batman's beam shortened to
  90vh first so the Bat-Signal is inside the viewport (it was at the top of a 130vmax beam, off-screen).

## Wave 2 — six more skins + the daily rotation (2026-10-02, owner: "check if more trippy designs and skins can be
## added … setup a routine to change skins daily … compatible across light and dark … all data easily readable")
Skins now 12 (+ Classic): kaleidoscope (rotating conic mandalas), abyss (caustics, rising bubbles, bioluminescent glow),
noir (halftone, vignette, a spotlight sweep, film grain at night, serif title), nebula (a spiral galaxy turning once in
four minutes, Hubble-palette clouds, breathing stars), hypno (concentric rings that breathe, a turning spiral, a
checkerboard floor in perspective), lava (terracotta + turquoise by day, a lava lamp by night). Seeds in `SKINS`, art
in `skins.base.css` under "character", sibling brand/shape rules in `siblings.base.css`; nothing else changed.
- **Daily rotation = the picker, not a job.** `ROTATION` in `build_skins.py` (12 ids, ordered so neighbouring days differ
  in mood; the build refuses a list that is not every skin exactly once) is emitted into `skins.js`. A browser with no
  saved choice gets `DEFAULT = 'daily'` → `ROTATION[days % 12]`, days counted at the visitor's LOCAL midnight (so one
  date = one skin for everyone, on all three sites). "🗓 Daily" is the first card in the picker (wears today's skin, names
  tomorrow's); the header button reads "🗓 <today's skin>". Pinning a skin — or Classic, which is now saved by name — stops
  the rotation in that browser; `?skin=daily` previews it. A tab left open rolls over at midnight (timer + visibility/
  focus re-check). To make the rotation opt-in instead: `DEFAULT = 'classic'` in `skins.src.js`, build, bump, deploy.
  No server, cron, launchd or deploy is involved — the date decides. 2026-10-02 = Matrix, 10-03 = Nebula.
- Generator checks: all 24 variants pass (two cyan accents were moved bluer to stay ΔE ≥ 15 from the up-green; Nebula's
  stars went into the CSS like Aurora's instead of the `fx` list, which the glass check reads as a backdrop).
- `readability_sweep.py` and `header_sweep.py` now take the skin list from `build_skins.SKINS` (were six hardcoded ids).
- Tests: `tests/test_skins.py` 26 (rotation is a permutation and is in skins.js; no choice / unknown / 'daily' → today's
  skin; 'classic' pinned → nothing; `?skin=daily` not saved), `tests/test_sibling_skins.py` 8 (counts from the generator).
- Cache-busters: Cockpit `skins.css?v=5`, `skins.js?v=4`; siblings `skins.css?v=7`, `skins.js?v=4`.
- Sweeps (headless Chrome, all 26 looks = Classic + 12 skins x light/dark), after the fixes below:
  - header_sweep: 0 rows added on all three sites, every skin, 281 widths. (First run: Noir's serif and Hypno's 900
    weight on the siblings' `.brand` cost the Nation Tracker a row at 434–446 / 884 / 1406px — the widths where its
    header fits exactly — so the siblings keep their own brand type for those two; the Cockpit title still changes.)
  - readability_sweep: Cockpit 62 views — 0 under 3:1 in every look; below 4.5: skins dark 0, skins light 3–9, Classic
    39 light / 81 dark (the accent-on-hover UI states listed above, left on purpose). Bonds 8 views and Nation 21 views —
    0 and 0 in every look. Newly cut off: 0 everywhere.
  - LESSON: the first run reported the six new looks as all-zero — the in-page auditors (`readability.js`, `audit.js`,
    `sibling_checks.js`) carried their own hardcoded six-skin lists, so "0 hard" meant "not measured". They now read
    the skin ids from the page's own skins.css (`skinsInPage()`, `window.__SKINS` overrides; the sweep injects the
    generator's list). A column that reads 0 where Classic reads thousands is a look that was not audited.
- Readability found on the way (Company Financials tab, `web/company_fin.css`, built after the readable layer; it failed on
  Classic too): values inside chart bars were white at 95% on a 78%-opacity accent bar (1.8:1 on a dark skin with a light
  accent); growth sub-rows carry the app's own heat fill INLINE at up to 32% alpha (stronger than the 22% the layer's
  inks are checked on) under 11px muted data; the projection heading in amber at 85%; the outflow figure in a fixed
  orange. Fixed in `readable.base.css` section 8b, ink only: both label kinds print the text ink with a 3px panel-colour
  halo (`paint-order: stroke`; `readability.js` now treats such a halo as the label's background, and the ink test
  whitelists the stroke properties); heat-filled growth cells print the text ink like every other heat cell (the fill is
  untouched); the rest take `--ink-2` / `--amber-ink`. Cockpit `readable.css?v=2`.
- Performance note: new art animates transforms only on statically blurred layers (the pattern Aurora set); Lava's blobs
  were first written with an animated border-radius, which repaints a blurred layer every frame — changed before shipping.
- Not committed (not asked).

## Wave 3 — six skins after films and anime (2026-10-02, owner: "possible to add movies and anime skin like Spiderman,
## batman, Solo leveling, Attack on titan, Jujutsu Kaisen, Demon slayer?")
18 skins now. IP line: franchise names, logos and character art are trademarks / copyrighted work and the site is a
public showcase, so each is an ORIGINAL CSS composition of the palette and motif under a generic name — no
franchise name anywhere in the UI (the mapping lives only here):
- webslinger 🕸 (Spider-Man): red/blue, two CSS webs (spokes + rings) in opposite corners, halftone ground, comic title.
- vigil 🦇 (Batman): slate and a yellow searchlight sweeping the clouds (a plain beam, no bat shape), skyline silhouettes.
- monarch 👑 (Solo Leveling): violet shadow mist rising, an electric-blue "system" line and glow along the top.
- titan 🧱 (Attack on Titan): parchment / stone; a running-bond wall fading upward, steam, a red horizon at night.
- domain ⛩ (Jujutsu Kaisen): indigo void, a ring of thin cursed-blue arcs turning, a violet core, a red crescent.
- breath 🌊 (Demon Slayer): ichimatsu checker band, seigaiha wave band (both traditional patterns), flame + blossom glows.
Accents chosen clear of the signal colours: red (Spider-Man, Jujutsu) and yellow (Batman) are art-only — a red accent
cannot pass "accent clear of bear", a yellow one "accent clear of amber"; Breath's blossom pink moved to fuchsia for
the same reason (pink-700 was ΔE 5.7 from the down-red). Titan's light red/amber nudged apart for the siblings' chart-hue
check (12.0 floor). No sibling brand rules (the Nation header lesson), no radius changes.
ROTATION is now 18 ids; `DEFAULT = 'daily'` unchanged. Cache-busters: Cockpit `skins.css?v=6`, `skins.js?v=5`; siblings
`skins.css?v=8`, `skins.js?v=5`.
- Sweeps (all 38 looks = Classic + 18 skins x light/dark): header_sweep 0 rows added on all three sites, every skin,
  281 widths. readability_sweep: Cockpit 62 views — 0 under 3:1 in every look; below 4.5: new skins dark 0, light 3–5
  (Classic 40 light / 81 dark, the UI states left on purpose). Bonds 8 views and Nation 21 views — 0 and 0 in every look.
  Newly cut off: 0 everywhere. Published 2026-10-02 (owner: "publish it when the sweeps pass").

## Files
- `skins/build_skins.py` — source of truth: seeds (6 skins x 2 modes), derivation, checks, generator.
  `python3 skins/build_skins.py build | check | report`
- `skins/skins.base.css`, `skins/skins.src.js` — hand-written sources (decor + picker CSS; picker / before-paint JS)
- `web/skins.css`, `web/skins.js` — GENERATED, never edit
- `web/index.html` — hook before `</head>` (`skins.css?v=3`, `skins.js?v=3`); snapshots in `state/snapshots/`
- `tests/test_skins.py` — 23 tests (checks pass, outputs current, Classic untouched, table surfaces opaque, heat-fill
  constants match app.js, pill ink covers every white-on-accent rule, gate behaviour under node)
- `skins/shots.py` (headless Chrome driver), `skins/audit.js` (in-page contrast audit vs Classic),
  `skins/readability.js` + `skins/readability_sweep.py` (ABSOLUTE audit, every look, every view),
  `skins/header_sweep.py` (does the skin button ever cost a header row, 320–2000px) — QA tools
- `skins/readable.base.css` → `web/readable.css`; `skins/siblings.readable.base.css` → siblings' `readable.css`
- memory note `skins-engagement`

## Sibling dashboards (Bonds & Credit :8802, Nation Tracker :8800)
- `skins/build_sibling_skins.py` + `skins/siblings.base.css` map the same palette onto the siblings' token names, twin
  every dark rule for their attribute-less Auto mode, and write `<site>/web/skins.css` + a byte-identical `skins.js`.
  `python3 skins/build_skins.py build` runs it too — one command for all three sites. `tests/test_sibling_skins.py` (8).
- Hooks: both `index.html` (`skins.css?v=5`, `skins.js?v=3`, `data-anchor="#themeBtn"`); Nation `app.js` listens for
  `dash-skin-change` to redraw charts and maps. Bonds charts recolour through CSS variables, no edit needed.
- Skin button is icon-only there (their header row has ~40px spare). Same `dash-skin` key, so on the public domain the
  choice follows across the switcher (same origin); locally the three ports are separate origins.
- Lane report: `state/LANE_skins-siblings.md`.

## The switch
`LIVE = true` in `skins/skins.src.js` (flipped 2026-09-30 on the owner's word). **Rollback:** set it to `false` →
`python3 skins/build_skins.py build` → bump `skins.js?v=` in the three index.html files → `bash deploy_public.sh --strict`.
With LIVE false the script returns before touching the page on any public host and the CSS matches nothing;
`?skins=on` then opts one browser in (`?skins=off` out). `?skin=<id>` shows a skin for one visit without saving.
After any change to a skins source: `build` → bump the changed file's `?v=` in all three index.html → deploy.

## The header rule (learned on the live site, 2026-09-30)
The skin button must never cost a header row, on any site, at any width. First publish broke it twice: on the Nation
Tracker the button missed fitting by under a pixel at 1440px (+27px header, Classic included), and on the Cockpit the
labelled button added a row on large phones. Fixed the same way everywhere: the button travels with the theme button
(the theme button reserves its width, a negative margin cancels it), one badge/box per row may shorten rather than let
the pair wrap, skins change title geometry only above 700px, accent edges are inset shadows not borders.
`skins/header_sweep.py` measures it: 0 rows added on all three sites, Classic + 6 skins, 281 widths each.

## Readability layer (2026-10-01, owner: "assess if all data is readable across all skins and modes, do the updates")
Measured first: `skins/readability.js` takes every text element (HTML and SVG), the ink with its opacity chain against the
background actually painted behind it (alpha layers, gradients, the shape under an SVG label, wash shadows), in all 14
looks; floors 4.5:1 (3:1 large text). `python3 skins/readability_sweep.py cockpit|bonds|nation` runs every view.
- **Found:** no look passed, Classic included. Cockpit, 61 views: ~870–1,020 element instances per look under 3:1 in
  light, ~200–430 in dark. Not the palettes — habits on top of them: data dimmed with opacity (weak/mid betas .34/.62,
  thin cells .42–.45, FY/expiry superscripts .55–.62), column tags in one fixed mid-tone set, secondary/caution text on
  heat cells, chart axis labels in a 3:1 "dim" grey, Home ticker links with no colour rule (browser blue, 1.8:1 on
  dark). Matrix's monospace cut off 813 names Classic shows whole. Siblings: tertiary `--dim` ink ~3:1, rating/status
  chips (hue on a tint of itself, B-band 2.8:1), counts in heat cells under 2:1.
- **Fixed with one always-on stylesheet per site:** `web/readable.css` (Cockpit, generated by `build_skins.py` from
  `skins/readable.base.css`) and `<site>/web/readable.css` (siblings, from `skins/siblings.readable.base.css`). Ink
  only — colour, fill, opacity, wash shadows; never size, layout or the heat fill (tests enforce it). Classic's inks are
  walked a few steps to the floor (light muted #6b7684→#616c79, bull/amber by 1–2 steps; dark unchanged) plus new
  checked inks (`--ink-2`, `--amber-ink`, `--bull-ink`, `--bear-ink`, `--accent-ink`, `--accent-fill`, `--dim-op`).
  Thin cells keep their faded fill (a panel wash over the fill, under the text) and get a readable number. Matrix keeps
  the proportional face for anything the app truncates (generated from the app's own ellipsis rules).
- **After (final sweeps, all 14 looks):** Cockpit 61 views — 0 under 3:1 everywhere; below 4.5: skins 0 (synthwave light
  2), Classic 29 light / 83 dark. Bonds 8 views and Nation 21 views — 0 and 0 in every look. Matrix newly cut off: 0.
  Header sweep re-run before publishing: 0 rows added on all three sites.
- **Left on Classic on purpose (UI states, all ≥3.8:1):** accent text on the hover/selected wash (4.28 light / 3.90
  dark — chips like "Filtered", "Weighted"), accent on the dark header band (4.45), the strongest Home heat cell in dark
  (4.40, the app's own heat). Fixing the first means moving Classic's accent; not done unasked.
- **Undo:** remove the `readable.css` link from the site's index.html (one line per site) and deploy.
- Live since 2026-10-01 00:27 SGT (`readable.css?v=1`, `skins.css?v=4` Cockpit / `v=6` siblings).

## Add or change a skin
Edit the seeds in `SKINS` (surfaces, ink, accent, bull/bear/amber, `fx` backdrop colours with alpha, `glass`), add its
art under "character" in `skins.base.css`, run `build`. The build refuses to write if a check fails; `report` prints
the table beside Classic. Rules that must hold: table surface flat and opaque; up green / down red / caution amber;
the dark block re-sets every token the light block sets (the generator enforces it).

## Verified (Cockpit)
- Generator checks pass for all 12 variants; heat fill at least as visible as on Classic.
- In-page audit of every text element, each skin x mode vs Classic: 0 regressions on home, rotation, macro, macro/fx,
  macro/gauges, highlow, gap, ma, swing, candles, chartpat, volume, options, optstrat, oi, paper, picks, ibd_summary,
  mrm (home, M-001, outputs, policy), company view, Briefing views, Guide panel.
- Layout unchanged vs Classic (header, toolbar, row heights, table widths; Matrix ~2% narrower, nav on one row).
- Picker: persistence, reload before paint, `?skin=`, Motion switch (rain stops), hover preview and restore, outside
  click / Esc, Classic restore, 390px-wide phone layout. Skin switch 100–220 ms on the heaviest tab (app render 450 ms).

- Siblings: generator checks pass; audit 0 regressions on Bonds (9 views) and Nation (8 views, incl. both maps);
  Classic pixel-identical on 34 views; main session re-shot all 12 variants on both sites.
- Live site after publish: files md5-match local (`cockpit deploy verify` OK); picker present on all three sites; a skin
  chosen on the Cockpit follows to /bonds/ and /nation/ and Classic clears it everywhere; audit on the live Markets tab
  0 regressions; header heights equal the original at 1440/1280/430/412/390px on all three.

## Open
1. Not checked: Safari / Firefox (built and verified in Chrome only).
2. Not committed (not asked) — new/edited files in three repos: sp500-dashboard (skins/, web/skins.*, web/index.html,
   tests/test_*skins.py, state/), bonds-dashboard (web/skins.*, web/index.html), sg-nation-tracker (web/skins.*,
   web/index.html, web/app.js).

## Notes
- `--bg` doubles as the colour of inset wells (Home tiles); `--ground` is the page itself (Cyberpunk light: yellow page,
  pale wells).
- The audit freezes CSS transitions while measuring; a colour read mid-transition is neither skin's.
- Pane screenshots fail when the session is not on screen — use `skins/shots.py`.

## 2026-11-21 — header row fixed again (infographics follow-up)
header_sweep cockpit had rows added at 320 + 572–596px (every look) and 704–734px (cyberpunk/matrix/hypno): the run
badge ("✓ current · 20h ago", ~130px) had become narrower than its 150px flex basis, so it lent nothing, and #views-btn
(added since) carries a 6px lead. skins.base.css: phone block ≤760px (title geometry ≥761px), badge basis 96px,
`#skin-btn + #views-btn{margin-left:0}`. Re-sweep: 0 rows added, 281 widths × 19 looks; Bonds/Nation sweeps clean.
skins.src.js now carries the SEO-page tabTitle guard (it had been hand-edited into web/skins.js only; a build reverted it).
