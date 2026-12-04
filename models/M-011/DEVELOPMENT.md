# M-011 — Daily Picks: Two-Track Screen — Development Document

Model ID: M-011 · Version: v1 · Owner: Digant · Date: 2026-09-03 · Tier: 2 (Medium × Medium)
Status: production · Code: `pipeline/engine_picks.py` · Data: `web/data/picks.json` (rolling)

## 1. Purpose and intended use
Daily, tracked longlist of long candidates in two tracks — `quality_dip` (mean-reversion
pullback) and `momentum` (trend-continuation near the 52w high) — for human-reviewed
entries in the 25% momentum/swing sleeve. Each pick's rationale is frozen at pick time
(21:00 SGT US / 10:45 SGT India); the Track view scores it forward off real prices, so the
"why" and the "how it did" are allowed to diverge on purpose. Out of scope: sizing, exits,
and any claim that a pick is a directional forecast (see §7 Limitations).

## 2. Business need and materiality
An unaided ~12-name/week list lands 0.29 top-10 hits/week (≈2.4x luck) per the 2026-08-15
audit of the first 9 live pick dates — 140 top-20 winners that week, zero reached the
screen's ranking stage. Materiality **Medium**: feeds one tactical slice of the 25% sleeve,
every pick is human-reviewed, nothing is auto-sized or auto-executed, positions reverse in
days.

## 3. Data, exclusions, horizon
- **TradingView scanner + local panel** (`data/ohlcv.parquet`, ~1,700 names: S&P 500 +
  Nifty + Digant's own watchlists, not the 10k+-name scanner universe Fundamentals/Capital
  use) — RS 1m/3m/6m, ATR%, BBW percentile, volume accumulation, 200/50-DMA, 52w distance.
- **M-012 Highs & Lows** (`highlow.json`) — veto for `quality_dip` only; no active level
  passes by default.
- **`engine_ibd.score_entry`** (shared with IBD/Paper) — forward W1-W4/alpha/MFE-MAE,
  entry = first close on/after the pick, no lookahead.
- Shared filters: liquidity floor, earnings >14 sessions out, one name/sector, 10-session
  cooldown across both tracks (dropping sector cap+cooldown only moves hits 0.29→0.35/wk —
  tested, left alone). Horizon = 10 sessions: 5 is a 2-sigma ask; 7-10 trade target-hit vs
  stop-out probability roughly evenly (PICKS_GAP_ANALYSIS.md §4).

## 4. Methodology and alternatives considered
`quality_dip`: best `score_up10` bucket in-market, ATR%≥4, above the 200-DMA, H&L up10 not
below its matched pool rate; ranked on mean(RS1m,RS3m) — or mean(RS3m,RS6m) for
`oversold_reversal`, whose low defining 1m RS made the old floor unsatisfiable. `momentum`:
within 8% of the 52w high, above the 50-DMA, ATR%≥5; ranked on 1m RS percentile alone — no
score gate, no H&L veto (both test a directional up-rate, the other track's thesis, not
this one's). Alternatives were measured: the 2026-08-15 audit back-tested the shipped
screen plus 7 variants (drop setup tag, high-ATR momentum, near-52w-high, high-ATR+RS1,
random control) over 97 weeks; the best (near-52w-high+ATR≥5%) reaches 1.73 top-10
hits/week and is what `momentum` is built from.

## 5. In-sample evidence and overfitting
The headline lift (1.95 vs 0.24 top-50 hits/week; 38-47% vs 13-18% touch rate) comes from
the SAME 2018-2026 replay used to pick the shipped thresholds — in-sample, not an
out-of-sample or live check. Live history since the 2026-08-15 rebuild is a few weeks.

## 6. Performance
| metric | value | vs |
|---|---|---|
| Top-50 hits/week (replay of shipped rules) | 1.95 | 0.24 pre-rebuild screen |
| Top-10 hits/week, best of 8 tested designs | 1.70-1.73 | 0.29 current-screen expectation |
| +10% touch rate, 10 sessions | 38-47% | 13-18% unconditional base rate |
| SPY alpha, current screen, 2024-08→2026-08 | −0.11%±0.53%/trade | ≈ zero |

No design tested, across 4 independent 2-year blocks 2018-2026, clears 2 standard errors of
SPY alpha either way. The actionable edge is reach (right-tail touch frequency), not
direction — not a defect to paper over, the honest finding.

## 7. Assumptions and limitations
Assumptions: (1) 10-session hold is correct — measured, §3; (2) US-fit thresholds transfer
to India and future regimes — untested for India; (3) sector cap/cooldown cost little hit
rate — tested. Limitations: not a directional edge (§6); headline lift is in-sample (§5);
hard ceiling — ~12-15 distinct names/week of ~1,500+ liquid names makes "3-4 of a specific
top-10" a ~30% precision demand against a 0.67% base rate, so top-20 (2.4-2.5/wk) is the
realistic KPI, not top-10; 10.7% of top-20 historical winners had no 200-DMA (recent
listings) and were unreachable, no confirmed substitute has shipped; the pick itself is
categorical (no calibration claim); the v1.3 Reward/Risk odds shown beside it are measured base
rates per track x ATR quintile, scored out of sample (Brier skill +6.5% / +4.6% vs a flat rate).

## 8. Implementation, monitoring, governance
`engine_picks.py`: **PICK** runs the screen and appends today's picks (frozen snapshot) to
`data/picks_log.json`; **SCORE** re-scores every logged pick off real prices into
`picks.json` via `engine_ibd.score_entry` (shared with `engine_paper.py`, so columns line
up across tabs). One call runs both; `--dry` previews, `--score` re-scores only; exit 4
(`RC_STALE`) is the one retry signal. Monitoring: tier-2 default (monthly PSI + outcome
loop); no dedicated layer beyond the tab's own forward scoreboard is confirmed running
(VALIDATION.md C1). Retrain is on re-audit, not calendar — no fitted coefficients exist;
last re-audit 2026-08-15, targeted semi-annual. Solo owner/developer; `PICKS_STATE.md` is a
maintained resume file recording what was fixed and what NOT to re-tune.

**Change log** — 2026-08-15: two-track rebuild. Fixed `oversold_reversal`'s unsatisfiable
`min_rs` floor and the setup-tag/score-gate contradiction (tag requirement dropped); added
an ATR floor; shipped `quality_dip` + new `momentum` track.

2026-10-26 — **v1.1, decision D-010** (owner-approved): FINRA days-to-cover decile-10 veto
added as a **shadow variant**, not a live change. `engine_picks.VARIANTS["si_veto"]` runs two
paired arms on every settled US night, on the live night's own files: `base` (the live rules)
and `si_veto` (the same + drop `si_decile == 10`, both tracks), each with its own log and
cooldown (`data/picks_variant_log.json` → `web/data/picks_variants.json`). A night is keyed by
the settled bar and dated for the next US session (entry = its close, as live). The live
tracks carry `use_si_veto: False`; the frozen snapshot now also records `si_decile`/`si_dtc`/
`si_date`. Evidence (`pipeline/measure_si_veto.py` → `state/si_veto_measure.json`, PIT replay
2021-09→2026-10, 1,282 nights): inside the candidate pools decile-10 quality_dip names ran
−0.62pp W2 alpha vs the rest of the night (t −3.4) and touched +10% 3.5pp less often (t −5.2);
momentum decile-10 names touched 8.5pp less often (t −4.3), alpha n.s. At the pick level the
veto arm beat base by only +0.08pp/night (t 0.44) — 5.9% of picks are decile 10 — so the
pre-registered 60-session rule (card C4) is a harm test, not a discovery test. Per-track
alternatives measured and not adopted: quality_dip-only +0.08pp/night (t 0.62), momentum-only
−0.03pp (t −0.25); the both-track arm is kept because the reach evidence covers both tracks.
Found while wiring it (card C5): the live US list has logged 4 of 34 US sessions since the
2026-09-05 close-job move — `freshness()` reads the post-close run as intraday.

2026-10-26 — **v1.2, live US dating fix** (owner OK, closes card C5): `market_today("US")` now dates a
run made after the bell (16:00 ET + the 60-minute settle grace) for the NEXT US session, rolling a
weekend or holiday forward — the date the D-010 shadow arms already use. The 06:15 / 08:15 SGT close
job (18:15 / 20:15 ET) had been dating its list for the session that had just settled, so `freshness()`
wanted the session before it, saw the settled bar as live and stopped with RC_LATE. Screen rules,
cooldown, entry rule, pre-open runs and India are unchanged. Check: a simulated 2026-10-24 08:39 SGT
run on the real panel passes freshness and picks KOD, BRZE (quality_dip, 57 candidates) and SLN
(momentum, 4) — identical to the shadow base arm. Tests: `tests/test_picks_market_today.py`.

2026-10-26 — **v1.3, Reward/Risk fields (display only)** (lane picks-rr; owner asked for an IBKR-style
R/R "to show how much I'm risking", and whether it works). Selection is unchanged: a dry run of the old
and new engine prints the same lists, and the live and shadow arms share one snapshot. Every picks.json
row now carries `stop_rule`, `risk_pct`, `stop_px`, `target_pct`, `target_px`, `rr`, the measured
`p_target_first` / `p_stop_first` / `exp_r` of its track x ATR-quintile bucket (US only), and its own
realized `first_hit` / `r_realized` over the 10 sessions after entry; new picks freeze the block at pick
time, past rows are backfilled from pick-time ATR and close (`rr_basis`). File-level `extra.rr_meta`
holds the rule, the basis, the verdict, the lead metric and the live observed-vs-predicted tally.
Measurement (`pipeline/measure_picks_rr.py` → `state/picks_rr_measure.json`, calibration
`models/M-011/rr_calibration.json`; pre-registered as EXP-RR-01 in `experiments.log`): the PIT replay
(builder factored into `pipeline/picks_replay.py`, reproduces the D-010 base arm exactly) traded with
18 rules — stops 1/1.5/2/2.5/3 x ATR and the 10-session swing low, targets +10%, 2R, 3R; first touch
from the entry close over 10 sessions, both-in-one-session = stop, stop filled at min(stop, open).
Findings: (1) every rule's mean R is within noise of zero in sample (2021-09→2024-06) and out of
sample (2024-07→2026-10); the 1.5xATR / +10% rule runs −0.03R / −0.03R on quality_dip (1,321 / 1,152
picks) and −0.12R / +0.04R on momentum (259 / 487). (2) Naive R/R = 10 / risk% is inverse volatility:
a higher R/R hits the target first less often (rank IC −0.22 / −0.25 out of sample) by about as much
as it pays more, and expected R is flat across R/R quintiles (top minus bottom, out-of-sample
candidates z = 1.08 / 0.65) — **not informative**. (3) P(target first) rises with ATR (quality_dip
25→55%, momentum 30→59%) and holds out of sample, so `rr_meta.lead = p_target_first`, shown beside
`risk_pct`; `exp_r` stays as the honest ≈0 check. Rule: incumbent 1.5xATR / +10% kept on both tracks.
The in-sample best for momentum (swing low / 2R, z 2.53) cleared the pre-registered z ≥ 2 bar but not
the multiple-testing bar for 17 alternatives (z ≥ 2.75), which the pre-registration had omitted; out of
sample it was −0.02R vs the incumbent. Deviation logged in `experiments.log`. New card condition C6
(live odds vs prediction; recalibrate at ≥100 resolved US picks per track with a gap >15pp, after any
gate change, or every 6 months). Tests: `tests/test_picks_rr.py` (25).
