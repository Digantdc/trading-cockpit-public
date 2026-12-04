# Cockpit Tutorials — PROJECT_STATE (resume here; keep ≤120 lines)
Owner ask 2026-10-09: short animated story-format tutorials for every dashboard/sub-segment on
markets.digantdc.com, beginner level, trippy animation, company comparisons, inserted where needed,
built in phases with a resume point. Full brief + decisions: tutorials/SPEC.md (read it first, 110 lines).

## Next action
P2: OWNER GATE — he must approve the 68-s Jinwoo cut of Markets first (asked 10-09, 3rd cut). Then: floating ▶ Tour pill for toolbar-less
    screens, then fan out story-writer agents (one per story group, own files only; brief = SPEC §6–7 + INVENTORY.md section +
    tutor_chars.js scene list + the feedback memory), bundle, verify 3–4 scenes per story in the browser, deploy.
P5: pipeline ready; run the first real export once the owner confirms the character style (13 min, detached).

## Status
| Phase | State | Note |
|-------|-------|------|
| P0 spec/state/catalog/inventory | DONE 10-09 | SPEC.md, CATALOG.json, INVENTORY.md (Cockpit, 1,074 lines, DOM-verified) + INVENTORY_SIBLINGS.md (649) |
| P1 engine + flagship `markets` + insertion 1–4 + deploy | DONE 10-09 (5th cut) | tutor.js v11 / tutor.css v9 / tutor_chars.js v6 / tutor_stories.js v5 + tutor_audio live; 67 s, Monarch silhouette + emblems + data scenes (real 6-month closes), Kokoro am_fenrir |
| P2 Markets faces + Company view + Home rail + Library | TODO | needs INVENTORY.md; one agent per story group |
| P3 Home, Macro, Levels, Gaps, Technicals, Options, Model Hub, Tracked | TODO | |
| P4 Bonds & Credit + Nation Tracker | TODO | engine copy + drift test (tip_cards.js precedent) |
| P5 MP4 export pipeline | PIPELINE READY 10-09 | tutorials/render/render.py (README there): stub.mp4 rendered, crash-resume frame-exact, `--check` passes on markets; first real export = `python3 tutorials/render/render.py markets --detach` (~13 min capture at 10.7 fps; `--draft` for review); 9/28 captions need tempo squeeze for Samantha |
| P6 polish (skins sweep, phone, reduced motion, voice) | TODO | |

## How to resume (fresh session, ~3k tokens)
1. `cat tutorials/PROJECT_STATE.md tutorials/CATALOG.json | head -200`; `ls tutorials/stories web/tutor*`.
2. Build + test: `python3 tutorials/build_stories.py && python3 -m pytest tests/test_tutor_stories.py -q`.
3. Verify on localhost: open http://127.0.0.1:8799/#rotation, click `▶ Tour`; or `#rotation&tour=markets`.
4. Deploy (standing rule, memory dashboard-public-deploy): bump `?v=` for tutor.css/js/tutor_stories.js in
   web/index.html, `bash deploy_public.sh --strict`, `bin/cockpit deploy` to verify. Then update this file.
5. Pick the next TODO row in CATALOG.json; write `tutorials/stories/<id>.js` per SPEC §6–7 (agents may
   write different story files in parallel; only the main session edits tutor.js / index.html).

## Build notes from the inventories (read INVENTORY.md §cross-cutting before writing a story)
- `#controls` (and so the ▶ Tour slot) is HIDDEN on Home, Macro ▸ Bonds, the Summary/Evidence/Stocks pages of
  Gauges/FX/Commodities/Crypto, Model Hub, IBD Summary → P2 must add a floating ▶ Tour pill when `#f-guide` is not visible.
- `#qchips` is retired (empty): spotlight `th[data-key=…]` / `.pb-chip` instead. `#watchlist` tab retired; ▦ Scanners not on Markets.
- Default watchlist is time-aware (11:00–19:00 SGT → India names on scan tabs, `#oi` empty): routes should pin
  `?wl=index%3AS%26P_500` where the cast is US. The $50M/day gate hides ~4 of 5 rows; 400 rows render at a time.
- A lit Markets face button toggles back to Performance when clicked again → ghost clicks skip `.active-btn` (engine v6).
- US options data as_of 2026-09-15 (Gateway down): options stories say "the last snapshot", never "today".
- Company Charts default pins for KO are KDP/CCEP, not PEP → a KO-vs-PEP charts story pins PEP via `[data-cmp-find]`.
- A ticker/name click opens the Competitor Analysis; other cells toggle the ＋ shortlist.

## Rules that bite (from CLAUDE.md + memory)
- Never read web/app.js whole; `bin/cockpit where <fn>` then sed slices. Zero app.js edits — hook-in only.
- index.html is shared with peer sessions: anchored splice, assert anchors once, re-check mtime before writing.
- Bump `?v=` on every edit of tutor.css / tutor.js / tutor_stories.js (new file starts at v=1).
- Numbers only via placeholders (SPEC §6); no advice, no fair value; captions ≤22 words; define terms.
- OWNER FEEDBACK 10-09 (2nd round, on the character cut): "too long, no audio, one of the worst I've seen … anime style
  characters … around 1 minute … cinematic … explain the main features (leaderboard, fundamentals, performance), not
  filters … Solo Leveling main character". Now the standard for EVERY story: ≤ ~70 s, narrated audio ON by default
  (tutorials/build_voice.py → web/tutor_audio/<id>.{m4a,json}; the recording is the clock), Sung Jinwoo narrates
  (SPECS.jin in tutor_chars.js; rivals Kai/Rin in the companies' colours), cinematic layer (letterbox, camera push-in,
  speed lines, impact flash, synth score + whoosh/impact SFX), only the 3 main features of a screen. `voice` lines must be
  data-independent (numbers only in on-screen captions) so the recording never goes stale.
- OWNER GATE: Markets only until he approves this cut; then the same recipe for other screens, one at a time.
- STYLE (10-09, "looks like kid drama … audience 20–40 with decent knowledge"): NO cartoon faces. tutor_chars.js v4 =
  motion-graphics cinema: Jinwoo as the Shadow Monarch SILHOUETTE (coat, glowing eyes, smoke, soldiers), companies as
  glowing EMBLEMS, data as the hero (real price paths from tutor_cast.json `closes`, donut gauges, ruled bar scales,
  ranked boards), film subtitles (no bubble avatar), restrained backdrop (bokeh, faint grid, dim skyline). Scene keys
  kept (race/slice/tags/podium) so stories need no rewrite. Captions that quote a chart must use the chart's own
  numbers (`path_6m` = closes[-1]/closes[0]-1, built by build_cast.py), never a differently-based column.
- VOICE (10-09, "use different better voice"): Kokoro neural TTS, offline — `pip install --user kokoro-onnx soundfile`,
  models in tutorials/render/models/ (kokoro-v1.0.onnx 325 MB + voices-v1.0.bin, gitignored; re-download from the
  kokoro-onnx GitHub release model-files-v1.0 on a fresh machine). Default narrator am_fenrir; samples of am_fenrir /
  am_michael / bm_george were sent to him (tutorials/out/voices/). `build_voice.py <id> --voice <name>` re-records.
- PRESENTATION (10-09, "looks average, improve it"): backdrops (gate/arena/vault/market/stage: sky, rays, skyline,
  synthwave grid, motes, crowd, cones), line-art outlines + rim light on the rig, shadow soldiers behind Jinwoo, chapter
  cards + diagonal wipe + HUD + top progress line (engine cinematicChrome), reticle on spotlights, race countdown +
  confetti, blade slash on the margin coin. All deterministic in t.
- OWNER FEEDBACK 10-09: NEVER a text-only video — every step must have animated characters acting out the idea
  (Maya narrates; a mascot per company races / slices / carries bags / cranks the machine). Do not state a character's
  age (“$500” is fine, “15” is not). Plain `say` steps auto-render the `stage` scene (hero + mascots), never bare text.
- New scene types go in web/tutor_chars.js (Tutor.scene(name, {build, update})) — deterministic in t, transforms only.
- Long renders (P5) run detached with file checkpoints; never supervised turn by turn.

## Files (P1)
web/tutor.js (engine) · web/tutor_chars.js (Maya + mascots + scenes: intro meet race slice tags bags pump stage) · web/tutor.css · web/tutor_stories.js (GENERATED by tutorials/build_stories.py)
web/data/tutor_cast.json (GENERATED by tutorials/build_cast.py from tutorials/cast.json)
tutorials/stories/*.js · tests/test_tutor_stories.py · tutorials/INVENTORY.md (+ INVENTORY_SIBLINGS.md)

## Log
- 2026-10-09 P0 started. Decisions: web-native motion engine first, MP4 export later (SPEC §2).
- 2026-10-09 P1 5th cut ("kid drama" → adult cinema): silhouette narrator, emblems, data scenes on real closes; 67 s.
- 2026-10-09 P1 4th cut: Kokoro neural voice (am_fenrir) + presentation layer (backdrops, line art, chapter cards,
  HUD, reticle, slash, confetti). 62 s.
- 2026-10-09 P1 3rd cut: owner rejected the 4.4-min character cut (no audio, too long, basic characters) → anime rig
  (Sung Jinwoo + rivals), 68-s script on Performance/Fundamentals/Leaderboard, narration track + score, cinematic layer.
- 2026-10-09 P1 v4 (character pivot): owner rejected the first cut (“just text in video form … need good animated
  characters”). Added web/tutor_chars.js (SVG rigs: hero + mascots, 7 scenes) and rewrote markets on them (4.4 min).
- 2026-10-09 P1 shipped: engine (759 lines) + flagship markets story (30 steps, 4.8 min) + ▶ Tour button after ⓘ Guide,
  Guide card, first-visit toast, `?tour=markets#rotation` deep link. Published twice (v1, then v2 = instant first paint +
  phone overflow fix). Lessons: the local server caches index.html heuristically — hard-reload with fetch(...,{cache:'reload'})
  before trusting a browser check; captions over 22 words push a flagship past 5 min (autoDur = words/2.85 + 1.25 s).
  Sibling sites (INVENTORY_SIBLINGS.md): deep links must be `?tour=` (their hash routers break on `&tour=`); their cards
  have no ids → P4 needs text-anchored spotlights (`spot: {text: 'h3', match: 'Issuer'}`).
