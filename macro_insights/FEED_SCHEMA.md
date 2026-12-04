# Macro insight feed: schema 1 (contract for the four face engines, the assembler and the renderer)

Source of truth for the checks: `insights_lib.validate_face_block(block, face)` and
`insights_lib.validate_feed(feed)`. Example that passes both: `macro_insights/fixture_macro_insights.json`
(illustrative numbers only, not measurements). Tests: `tests/test_insights_lib.py::TestFeedContract`.

Notation: `str?` = string or null; `num` = finite JSON number; `date` = `"YYYY-MM-DD"`;
`iso` = `"YYYY-MM-DDTHH:MM:SSZ"` (UTC). Fractions are stored as fractions (0.117 = 11.7%); the renderer scales.

## 1. Staged face block: `data/insights/<face>.json` (one per face, written by `engine_<face>_insights.py`)

| key | type | rule |
|---|---|---|
| `face` | `"fx" \| "gauges" \| "commodities" \| "crypto"` | must match the file name |
| `as_of` | date | latest FINAL session the block reads (target-market calendar) |
| `built_at_utc` | iso | engine run time |
| `status` | `"ok" \| "stale" \| "failed"` | the assembler sets `stale` when it keeps a last good block |
| `verdict` | object (below) | |
| `findings` | list, **≤ 5** | |
| `recs` | list, **≤ 4** | |
| `tables` | list | shortlist / translation / exposure / flag ladder |
| `chips` | list | |
| `tested_null` | list of evidence ids | each must be a `NULL` evidence entry |
| `evidence` | `{id: evidence}` | ids globally unique across faces (prefix with the face: `fx_`, `g_`, `cm_`, `cr_`) |
| `freshness` | list | one row per input series |
| `stale` | list of input ids | inputs whose freshness row has `ok:false` |

**verdict** `{label: str?, tone: "neutral"|"amber", text: str, equity_line: str, terms: [term]}`
- `label` is a verdict word ("CALM, BUT NARROW") **only if at least one `terms[].id` points at a VALIDATED
  evidence entry**. Otherwise `label: null` and `text` is a neutral STATE LINE (facts + percentiles, no verdict word).
- `tone` is never green/red; amber = a PROVISIONAL or stale caveat worth the eye. Values keep the subtle red/green palette.
- `equity_line` starts "For your equities:" and ends in an equity / market / currency-translation / risk statement,
  with a worked number (e.g. "a 5% dip on a $10,000 position is $500").
- Gauges: sizing is stated as dip odds vs a vol-matched day (trailing RV21 tercile), never as a size multiplier.
- term `{id: evidence id, name: str, value: num|str, state: str, input: str}`.

**finding** `{id: str, title: str, plain: str, implication: str, evidence_id: str, live: bool, today: str}`
- `plain` defines every jargon term inline; `evidence_id` must exist in `evidence`; `live` = the condition holds today.

**rec** `{rank: int, text: str, finding_ids: [finding id], applies_to: [str], private: bool}`
- A rec may change an action only when its evidence is VALIDATED and `material: true`; otherwise word it as context.

**table** `{id: str, title: str, columns: [{key, label, fmt, tip}], rows: [object], note: str, private: bool}`
- `fmt` in `text | int | num1 | num2 | pct1 | pct2 | bp | bool | date` (renderer formatter keys). No fair-value,
  upside or consensus-target columns. Rows may carry `private: true` individually.

**chip** `{id, label, value: num?, pctl: num? (0-100, share of own history <= value), hist_from: date?, hi1y: num?, lo1y: num?}`
(+ optional `as_of`, `changed`). Built by `insights_lib.chip()`.

**freshness row** `{input: str, as_of: date?, expected_lag: int, age: int?, ok: bool}` from `insights_lib.freshness()`
(business days; calendar days for 24/7 crypto series; `expected_lag` from the registry's `expected_lag_days`).

**evidence** (from `insights_lib.make_evidence` / `baserates.measure_rule`; FACT from `make_fact`). Required keys:

| key | type | meaning |
|---|---|---|
| `rule` | str | the pre-registered rule text |
| `rule_hash` | str (40 hex) | sha1 of the rule's canonical JSON |
| `target` | str? | e.g. "SP:SPX dip>=5% in 21 sessions" |
| `horizon` | int? | sessions; forward window is t+1..t+h on the target calendar |
| `n` | int? | condition days with a complete forward window |
| `n_eff` | int? | NON-overlapping forward windows inside the condition |
| `n_episodes` | int? | runs of the condition separated by > horizon |
| `hit` | num? | share of condition days with y > 0 (for 0/1 events: the event rate) |
| `median`, `mean` | num? | of y on condition days |
| `base` | num? | reference mean; with vol-matched strata it is the MATCHED base (`mean - diff`); `base_raw` = all days |
| `diff` | num? | effect = conditional - base |
| `ci` | `[num, num]` or null | 95% circular moving-block bootstrap of diff (block = horizon, 2000 draws, seed 20260925) |
| `ci_level` | 95 or null | |
| `method` | str | "arithmetic" for FACT |
| `split_half` | `[num?, num?]` or null | effect in the first / second half of the sample by date |
| `q_bh` | num? | Benjamini-Hochberg q across the WHOLE basetable (all faces) |
| `span` | `[date, date]` or null | |
| `label` | `VALIDATED \| PROVISIONAL \| DESCRIPTIVE \| NULL \| FACT` | code-assigned by `insights_lib.label` |
| `measured_at` | iso | |
| `sigma_target` | num? | std of the target over the same horizon (base sample) |
| `material` | bool? | abs(diff) >= 0.25 x sigma_target |

Optional keys the drawer may show: `rule_id`, `face`, `metric` (`mean_diff|rate_diff|sign_odds`), `role` (`test|context`),
`ci90`, `ci_nonoverlap`, `p_boot`, `post_hoc`, `reasons` (why not VALIDATED), `wilson`, `wilson_ref`, `base_raw`,
`ledger` (`new|same|changed`), `stale`, and for FACT `inputs` (required).

### Label rule (code-assigned; never by hand)
- **VALIDATED**: 95% CI excludes 0; both halves have the sign of diff; n_eff ≥ 20 and n_episodes ≥ 10; q_bh ≤ 0.10;
  the CI on non-overlapping windows alone also excludes 0; not post-hoc; sign-odds rules: Wilson interval excludes the reference rate.
- **PROVISIONAL**: 95% CI excludes 0 but another VALIDATED test fails, or only the 90% CI excludes 0, or post-hoc target/metric
  (including any rule whose hash changed after first registration in `data/insights_rule_ledger.json`).
- **NULL**: a pre-stated test (`role:"test"`) whose 90% CI spans 0 → listed in `tested_null` with n and CI.
- **DESCRIPTIVE**: context (`role:"context"`) whose CI spans 0, or too few condition days to bootstrap.
- **FACT**: arithmetic (currency translation etc.); carries `inputs`, no CI.

### Timing rules the engines must apply before make_evidence
- Forward targets start the session AFTER the signal is observable: `insights_lib.align_signal(sig, target_index,
  lag_sessions, mode="next")`. FRED/OAS/report series lag by the registry's `publish_lag_sessions`
  (FRED daily 1); BTC's UTC close → next US session; FX / US closes → next Asia session.
- Gauges risk verdict: test incrementally with `strata=vol_terciles(trailing_rv(close, 21))`.

## 2. Assembled feed: `web/data/macro_insights.json` (≤ 150 KB, built by `build_macro_insights.py`)

```
{ schema: 1, built_at_utc: iso,
  backdrop: [{face, label: str?, tone: "neutral"|"amber", line: str}],   // one per face; never summed across faces
  faces: {fx: block, gauges: block, commodities: block, crypto: block},  // blocks as in §1
  changed: {<face>: [{what, from, to, since: date}]} }
```
- If a face engine fails, keep its last good block with `status:"stale"`; one failure never blanks the others.
- Public build: `insights_lib.strip_private(feed)` removes every object with `private: true`
  (watchlist / holdings / picks derived rows, tables, recs). Evidence `_draws` never reach the feed (`public_evidence`).

## 3. What the page renderer keys on (2026-09-30, `web/macro_insights.js` + `web/macro_pages.js`)

Since 2026-09-30 each face is a set of pages (Summary / board / stocks / Evidence). The Evidence page paints any
block that follows §1. The Summary and stocks pages add figures that read specific ids; a missing id drops that
card and nothing else, so renaming one silently removes a picture rather than breaking a page.

| Face | Reads | For |
|---|---|---|
| all | `backdrop[].line` (falls back to the first clause of `verdict.text`), `verdict.label / tone / equity_line` | the call and the "For your equities" line |
| all | `chips[]` | tiles and level rows. A label containing the lower-case word `move` or `change`, or `vs its`, prints as a signed % (the value is a fraction); anything else prints as a level. The first `(...)` is the definition (tooltip), a trailing `, pct of Ny` the percentile basis, a trailing `, %` / `, pt` the unit |
| all | `recs[].text` split at the first `: ` / `; ` into topic · action · detail | "Do next". Optional `recs[].action`, `.detail`, `.topic` win over the split when an engine supplies them |
| all | `findings[].title / today / implication`, `evidence[id].diff / ci / label / n_eff / split_half` | finding cards and the effect bar (tick = 0, band = 95% range, dot = estimate) |
| gauges | table `flag_ladder` (`flag` = "Name: rule", `key`, `value`, `trigger`, `on`, `distance`, `typical_moves`, `input`), `verdict.count`, `verdict.nearest_trigger.flag`, `verdict.terms[].id` → `rate_diff` evidence (`mean`, `base`, `base_raw`) | flag tiles, the n/6 dots, dip-odds bars |
| fx | tables `fx_translation` (row ids; `loc_ytd`, `sgd_ytd`, `fxeff_ytd`, `be_ytd`; rows ranked by currency effect), `fx_cushion` (ids `fx_cushion_sgd`, `fx_cushion_inr`), `fx_hedge_cost` (ids `sgd`, `inr`) | the translation card and three tiles |
| commodities | tables `cm_transmission`, `cm_transmission_owner` (`exposure`, `vs`, `driver`, `driver_1m`, `beta`, `ci`, `halves`, `implied`, `actual`, `gap`, `label`, `lists`), `cm_ovx_dip_odds` | implied-vs-actual bars, the stocks page |
| crypto | tables `cr_exposure`, `cr_exposure_owner` (`ticker`, `group`/`source`, `regime`, `beta_btc`, `if_btc_m10`, `r21`), block key `weekend_gap` (`armed`, `btc_move`, `friday`, `sunday`, `monday`, `outcomes[]`, `armed_weekends_12m`, `weekends_12m`, `validated_sign`, `validated_size`); the trigger is read from the weekend finding's `today` text ("the trigger is N%") | exposure bars, the weekend-gap monitor |

Board pages read the face's own file, not this feed: `fx.json` (`board.matrix`, `rows[].spark`), `macro.json`
(`rows[].spark` for the flag tiles), `commodities.json` (`rows[].term`, `cross_check`), `crypto.json`
(`composite`, `breadth`, `dominance`). Render test: `node tests/macro_pages_render.test.js`.
