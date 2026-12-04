# UI representation assessment — markets.digantdc.com

**2026-09-17** · Assessed against the live site (app.js v407) · Rubric: the dataviz skill's form heuristic, color formula and anti-pattern catalog · Every color finding below was **computed** (OKLab ΔE×100 under Machado-2009 protan/deutan simulation, WCAG contrast), not eyeballed, and confirmed with the skill's own `validate_palette.js`.

## Verdict

The data model and the verdict-first ideas are strong; the **encoding layer undersells them.** One function — the heat fill — carried the dashboard's most important visual signal and was close to invisible for everyone and literally invisible for colorblind readers. That is fixed. Beyond it, the main representation costs are **control density** (Markets and Macro stack 4–8 rows of controls before any data) and **Home saying the same thing three ways** (KPI tiles, a prose brief, and the world board).

## Findings, ranked by what they cost the reader

### Fixed in this pass

| # | Finding | Measured | Fix |
|---|---|---|---|
| 1 | **Heat map invisible to colorblind readers.** Up/down fills were red vs green at similar lightness, composited at 22% opacity. | Separation of the two strongest fills under deuteranopia: **0.9** dark, **0.7** light (target 8). Heat cells carry no +/− sign, so color was the only cue. | Green up / red down **kept**, but separated on lightness (a light green against a deep red), the axis colorblind vision retains. **16.1** dark, **16.9** light — validator PASS. |
| 2 | **Heat map too faint for everyone.** | Strongest cell 1.22:1 against the surface (mark floor 3:1); a z=0.1 step sat 0.8 from it, below a just-noticeable difference of ~2. Small gains, small losses and zero looked identical. | Intensity follows √\|d\| instead of \|d\|; per-theme strength. The weakest step is now perceptible; 45 distinct fill levels render on Markets. |
| 3 | **Heat ignored the theme** — one hard-coded pair composited onto both surfaces. | — | Colors come from `--heat-up/--heat-dn/--heat-dim/--heat-max`, defined separately for light and dark. |
| 4 | **Stronger heat callers would have broken text legibility** once the palette became visible. | At the old callers' strengths, text over the fill fell to **2.3:1** (dark) and **2.5:1** (light). | A per-theme ceiling `--heat-max` (0.52 dark / 0.58 light) at which the weakest cell text is still **4.63:1**. No caller may buy color at the cost of the number. |
| 5 | **The previous tab's board stayed on screen under a new tab's title** while its data loaded (3–4 s for Strategy Board). Read as wrong data, not loading. | Reproduced: Macro → Strategy Board. | The two loading branches now clear the board area, as every other early return already did. |
| 6 | **Two onboarding callouts at once** on Markets, both hanging into the row below and covering its filter chips. | Reproduced. | One callout at a time, in priority order; the next appears after the first is clicked. |

A hypothesis that did **not** survive measurement, recorded so nobody chases it: that the old bright red made losses read louder than equal gains. Measured at 1.03× on dark and 1.09× on light — negligible.

**Finding 1–4 were later REVERTED at the owner's request (2026-09-17).** The CVD-safe palette measured far better (separation 0.9 → 16.1) but the √ curve gave moderate values strong colour, so a constituent table became a wall of pink and green, and the deep red read muddy on white. The original subtle red/green is back, byte for byte, in commit `2cde2e9`. Colourblind safety should be offered as an opt-in toggle with a screenshot, never applied unprompted — the measurement was right and the product judgement was wrong.

### Fixed in the second pass (2026-09-18)

| # | Finding | What shipped | Commit |
|---|---|---|---|
| 7 | Control density | The column-block chips — the largest purely presentational control block, 5 on Markets and 4–9 on the Macro boards — fold into one summary button on **every board of both tabs**. The summary carries what the row said at rest ("13 columns in 4 blocks · 1 put away") and the restore control stays outside the fold, so the one non-default state never goes invisible. Markets 29 → 25 controls, Macro 52 → 49. | `4d665d7` |
| 8 | Home says it three times | Six paragraphs → five labelled one-liners. The first repeated the regime chip and its note **verbatim** from the header; the Stocks and Options paragraphs restated nine figures that were already tiles. Counts are now the tiles' job, names are the brief's. The world board clears the fold. | `8700560` |
| 9 | KPI tiles have no direction | Each tile carries its change since the previous **session**. That baseline had to be built: the existing diff block rotates off the previous *build*, and Home is rebuilt five times a day, so every delta was zero by construction. `build_home` now keeps `data/home_counts_history.json`, 40 sessions deep. Deltas are muted, not green/red — direction is not a verdict. | `8700560` |
| 10 | Column-group band palette | `--seg-brd` sat 2.7 from `--seg-mkt` in light and 4.3 in dark (floor 15). Moved to a steel blue in both themes: clears `--seg-mkt` by ≥10 and every other band by ≥8, label text still ≥4.5:1. `--seg-mkt` is the most-used band, so the move went to the less-used one. | `2db5550` |
| 11 | Right-edge clipping | The premise was wrong and the correction matters: the tables are **not clipped**. `#table-wrap` scrolls and Symbol/Name/Sector/Close are already sticky. What was missing was any *signal* that the table continues — Markets is 2,557px across 29 columns in a 1,440px window. A mask now fades the last 40px while there is more to scroll to. Verified across seven states. | `2db5550` |
| 12 | Model Hub payload at boot | A slim boot file (48KB raw / 8KB gzip) replaces the 1.9MB corpus on every page; watchlists and badges proven identical. | `b128fa7` |

Two things were measured and deliberately **not** changed, recorded so they are not re-proposed:

- **Filtered / Full tape and ⚖ Weighted / ≈ Typical stay unfolded.** They change what every number on the board *means*, and an earlier pass had already found the estimator chip was being read as decoration at equal visual weight and had to be given a solid fill to stop that. Folding it would re-create a bug this file has already fixed. Presentation folds; meaning stays.
- **Macro's ten control rows are two boards stacked**, not a control-count problem. The playbook chips there looked like a stock-scanner leak onto a country board; they are not — Macro carries a full constituent table under the country board and the chips drive it. Likewise Markets' first data row is at **307px**, not the 760px the constituent table sits at: the sector leaderboard *is* data, and `▤ Leaderboard` already hides it.

### Still recommended, not done

| # | Finding | Why it matters | Suggested direction |
|---|---|---|---|
| 13 | **Up/down TEXT still red vs green** (dark ΔE 2.2, light 4.5). | Lower severity than the heat map: every signed value carries a +/− character, which is legal secondary encoding. | Leave, unless a colorblind-safe mode is wanted; the heat tokens above are ready to reuse. |

### What already works — keep it

- **Macro verdict strip** (borrowing rising / inflation heating / debt building / growth accelerating) — verdict-first and ranked.
- **The Strategy Board's restraint** — few controls, one clear freshness chip.
- **Inline bars** for share and weight columns, and **two-line level + delta** cells on Macro.
- **Freshness chips** ("1 session behind", "7 stale").
- **Signs on every delta** — the secondary encoding that keeps the text colors legal.
- **Phone width** — the page does not scroll sideways; wide tables scroll inside their own containers.

## How the heat design was chosen

A search over OKLCH hue, lightness, chroma, maximum opacity and intensity curve, per theme, for designs that simultaneously (1) separate the strongest fills ≥ 8 under protan **and** deutan, (2) keep cell text ≥ 4.5:1 over the strongest fill, (3) make the weakest step perceptible (≥ 3 from the surface), and (4) keep up in the green family and down in the red family. The first unconstrained winner drifted "up" to teal; re-run with up held to hue 140–170, a clearly green design passed with identical separation and better text contrast, so the owner's green-up / red-down convention is preserved exactly.

| Theme | Up | Down | Strength | Ceiling | CVD separation | Weakest text |
|---|---|---|---|---|---|---|
| Dark | `#73c660` | `#9b1e22` | 0.45 | 0.52 | 16.1 | 4.63:1 |
| Light | `#55c975` | `#9b1e22` | 0.55 | 0.58 | 16.9 | 4.63:1 |
