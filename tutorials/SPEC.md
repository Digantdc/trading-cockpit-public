# Cockpit Tutorials — the refined brief (v1, 2026-10-09)

## 1. What the owner asked for (verbatim intent, tightened)
Short, animated, story-format tutorials for every dashboard and sub-segment on markets.digantdc.com
(Trading Cockpit, Bonds & Credit, Nation Tracker). Each one teaches a beginner (a 15-year-old with no
finance background) three things in 1.5–4 minutes: what this screen measures, how to use it, how to
read it. The flagship is Markets: a company comparison told as a story — look at Performance first,
then Fundamentals, then Capital, then Compare. Trippy, fun, high-quality animation. Comparisons of
real companies in every story. Videos sit where a user needs them. Built in phases with a resume
point, because the catalogue is ~50 videos.

## 2. The refinements (decisions the brief left open)
1. **Format: web-native motion first, MP4 second.** The tutorials are rendered live inside the
   dashboard by a small motion engine (`web/tutor.js`), not as hosted video files. Reasons:
   (a) the public site is Cloudflare Pages with a 25 MiB per-file cap and no video hosting;
   (b) a scripted animation can SPOTLIGHT the real buttons and tables the user is looking at, so a
   tutorial never goes stale when the layout or the numbers change; (c) it is crisp at any size,
   follows the active skin and light/dark, and weighs ~60 KB for all stories instead of ~500 MB.
   Real MP4 files come from the same storyboards through a headless-Chrome frame capture
   (Phase 5), for YouTube / sharing — those files are NOT published to Pages.
2. **Numbers are never hard-coded.** Every figure in a story is a placeholder resolved at play
   time from the dashboard's own data (rotation.json rows already in memory, plus a tiny
   `web/data/tutor_cast.json` for the fundamentals/valuation fields of the cast). The story
   written today is still true next month.
3. **Story grammar.** A named character with a motive asks one question → the dashboard answers it
   in three moves → a verdict the viewer could reach alone. One idea per step, ≤22 words per
   caption, every term defined the first time it appears (plain English, then the word).
   Never advice, never a promise of returns: "what the screen measures", not "what to buy".
4. **Captions always on, voice optional.** Autoplay with sound is hostile; captions are the
   narration. A 🔊 toggle speaks the captions with the browser's built-in voice (free, offline).
   MP4 exports get a voice track from macOS `say`.
5. **Trippy, but readable.** Chapter backgrounds are animated gradient/particle "vibes" drawn in
   the site's own colour tokens (so all 18 skins and both themes carry through); text sits on a
   plate that passes 4.5:1; only transforms and opacity animate (60 fps, no layout thrash);
   `prefers-reduced-motion` gets still gradients.
6. **Interactive where it teaches.** "Try it" steps pause the story until the viewer clicks the real
   control (with Skip). Quiz steps check one idea. Both auto-advance in export mode.
7. **"Claude motion"**: no plugin or skill of that name exists in this account's catalogue, so the
   motion system is built here from scratch (zero external libraries, zero app.js edits).

## 3. Where the videos live (insertion points)
| # | Place | Behaviour | Phase |
|---|-------|-----------|-------|
| 1 | Toolbar: `▶ Tour` button right after `ⓘ Guide` (`.ctl-views`) | Plays the story for the current tab/face; a caret lists this tab's sub-segment stories | 1 |
| 2 | ⓘ Guide panel | A "▶ Watch the tour" card at the top of the folded Guide | 1 |
| 3 | First visit to a tab | One quiet toast "New here? ▶ 2-min tour" (localStorage `tutor-seen`), never auto-plays | 1 |
| 4 | Deep link | `#rotation&tour=markets` / `?tour=markets` opens the tab and plays; shareable | 1 |
| 5 | Company view header | `▶ How to compare` beside Overview · Financials · Charts · Peers · Bonds | 2 |
| 6 | Home | "Learn the Cockpit" rail: every story as a card with a progress tick | 2 |
| 7 | Bonds & Credit, Nation Tracker | Same engine (byte-identical copy, drift test, like tip_cards.js) | 4 |
| 8 | Library page | `#tour` with no id → the full catalogue, grouped by dashboard, with watched ticks | 2 |

## 4. Phases (each ends with: tests green · localhost verified in the browser · deploy · state file updated)
- **P0** this spec, PROJECT_STATE.md, CATALOG.json, inventory lanes (agents) — DONE when the files exist.
- **P1** engine (`web/tutor.js`, `web/tutor.css`), story bundle build, cast data, flagship `markets`
  story (Performance → Fundamentals → Capital → Compare), insertion points 1–4, test, deploy.
- **P2** Markets sub-segments (performance, fundamentals, capital, valuation, bonds face, scanners,
  leaderboard, briefing) + Company view (overview, financials, charts, compare, bonds) + Home rail + Library.
- **P3** Home, Macro (7 faces), Levels, Pre-open Gaps, Technicals (5), Options (3), Model Hub, Tracked (3), Watchlist.
- **P4** Bonds & Credit (6) and Nation Tracker (8 arcs) on the sibling sites.
- **P5** MP4 export: `tutorials/render/` (headless Chrome via CDP + ffmpeg-static + `say`) → `tutorials/out/*.mp4`.
- **P6** Polish pass: readability sweep across skins, phone width, reduced motion, voice timing, quiz coverage.

## 5. Files
- Runtime (hook-in, zero app.js edits): `web/tutor.css`, `web/tutor.js`, `web/tutor_stories.js` (GENERATED),
  `web/data/tutor_cast.json` (GENERATED). `web/index.html`: one css link + two script tags after guide_cards.js.
- Authoring: `tutorials/stories/<id>.js` (one story per file — agents may write these in parallel),
  `tutorials/cast.json` (who is in the stories), `tutorials/build_stories.py` (bundle + validate),
  `tutorials/build_cast.py` (cast data), `tutorials/INVENTORY.md` (what every screen means — the writers' source).
- Tests: `tests/test_tutor_stories.py`. Resume: `tutorials/PROJECT_STATE.md`. Catalogue: `tutorials/CATALOG.json`.

## 6. Storyboard schema v1 (what a story file contains)
```js
Tutor.register({
  id: 'markets',                                  // kebab, unique → deep link #tour=markets
  title: 'Markets: compare two companies in three moves',
  tagline: 'Performance → Fundamentals → Capital → Compare',
  where: { tab: 'rotation', face: 'perf' },       // the engine routes here before chapter 1 (face optional)
  minutes: 3, level: 'beginner', group: 'cockpit',// group: cockpit | company | macro | bonds | nation
  cast: { A: { pick: ['KO'],  label: 'Coca-Cola', emoji: '🥤' },   // first symbol found in the data wins
          B: { pick: ['PEP'], label: 'Pepsi',     emoji: '🥫' } },
  chapters: [ { id: 'hook', title: 'The question', steps: [ /* steps */ ] } ],
});
```
Every step may carry `say` (the caption; spoken when voice is on), `dur` seconds (default: from the
word count), `bg` (vibe: nebula · aurora · synth · lava · matrix · calm). Step types:
| step | meaning |
|------|---------|
| `{ say }` | caption only on the vibe background (kinetic text) |
| `{ title, sub }` | chapter title card |
| `{ spot: '#sel' or ['#a','#b'], say, click: true?, place: 'below'? }` | spotlight a REAL element with a callout; ghost click at mid-step |
| `{ route: '#rotation' or { tab, face } }` | move the real UI (the engine waits for the target to exist) |
| `{ versus: ['A','B'], fields: ['r_1y','r_1m'], say }` | two cards face off; counters; the better value gets the mark |
| `{ bars: { of: ['A','B'] or { top: 8, field, region, sector }, field, label }, say }` | animated bars from live rows |
| `{ fact: { big: '{A:r_1y}', label }, say }` | one giant number counting up |
| `{ steps: ['one','two','three'], say }` | a recipe list that ticks as the caption runs |
| `{ try: { do: 'Click ▦ Fundamentals', target: '#f-face-fund' } }` | pause until the viewer clicks it (Skip available; export auto-performs) |
| `{ quiz: { q, options: [...], answer: 1, why } }` | one question, pauses for the answer |
| `{ end: { recap: ['...'], next: 'markets-fundamentals' } }` | end card: recap, next story, ↩ back to where you were |
Placeholders inside `say`/`label`: `{A}` label · `{A.name}` · `{A.sym}` · `{A:r_1y}` formatted value ·
`{A:f.gross_margin}` fundamentals field · `{A:v.roic}` valuation field · `{A>B:r_1y}` the better one's
label · `{A<B:f.fwd_pe}` the lower one's label. Field prefixes: none = rotation.json column;
`f.` = fundamentals.json; `v.` = valuation.json. Formatting is by field name (pct · x · money · plain).

## 7. Writing rules for story authors (humans and agents)
- Reader = 15 years old, no finance background. Plain words first, the term second, in brackets.
- One idea per step, ≤22 words a caption, 10–18 steps for a sub-segment (90–150 s), 25–35 for a flagship.
- Use the real controls: spotlight ids from INVENTORY.md; never invent an id (the bundle test checks them).
- Numbers only through placeholders; comparisons through `versus`/`bars`; always say what the number measures.
- Every story ends with a 3-line recap and the next story. No advice, no fair value, no "buy".
