# Making the nightly cheaper — measured 2026-09-07

Owner ask: "find efficient way to complete daily runs, fyi: fundamentals won't be
updated daily as they don't change. only change is performance."

## The starting point was aimed at the wrong 12%

The proposal was right in principle — cache what does not change — but measurement
put the cost somewhere else entirely. Baseline, `--skip-options`, 11,349 symbols:

| stage | sec | share |
|---|---:|---:|
| engine_ma | 1,087 | 30.2% |
| engine_chartpat | 1,017 | 28.3% |
| fetch_valuation | 252 | 7.0% |
| engine_highlow | 239 | 6.6% |
| engine_valuation_models | 190 | 5.3% |
| fetch_fundamentals | 189 | 5.3% |
| everything else | 625 | 17.3% |
| **total** | **3,599** | **60.0 min** |

**`fetch_fundamentals` + `fetch_valuation` = 7.3 min, 12% of the run.** Skipping
them entirely caps the saving at 12%, and it would break something:

1. **They are not purely fundamental.** One scanner call returns the statement
   data (changes on earnings) AND the price-derived columns — P/E, P/B, EV/S, FCF
   yield, WACC, implied growth, hurdle. Those move EVERY DAY because price moves.
   Freezing the fetch freezes the Capital tab's hurdle columns, which is exactly
   the "only change is performance" that should stay live.
2. **The cost is compute, not network.** A fundamentals scan is ~1.8s per market
   (measured: Australia 1.6s/401 rows, UK 2.0s/1,727, Japan 1.8s/1,418), so 22
   markets is ~40s of network inside a 441s stage. Caching the fetch would not
   touch the ~400s of percentile and DCF computation.

## Where the time actually was

**Four engines — engine_ma, engine_chartpat, engine_volume, engine_candles — were
38 of the 60 minutes (64%).** Profiling the engine_ma inner loop showed the signal
maths (MAs, bands, masks) extrapolates to **1.9 min** for the whole universe
against the stage's actual **18.1 min**. The other 16 minutes were in
`common.fwd_outcomes`, called once per event per horizon over ten years of history
every night — and slow not for its arithmetic but because each call slices a
DataFrame and calls `.iloc[-1]`, `.max()` and `.min()` on it: five pandas objects
built to produce three floats.

## Fix 1 — `common.FwdOutcomes` (vectorised forward outcomes)

The forward window has the same shape for every event, so the three reductions are
precomputed once per symbol per horizon as numpy arrays and each event becomes
three array lookups.

- Micro-benchmark: 331 events x 2 horizons, **46.4ms -> 2.3ms (20x)**
- **engine_ma: 1,087s -> 344s**, and that was on MORE symbols (11,849 vs 11,349
  as China seeded). Per symbol: 95.8ms -> 29.0ms, **3.3x**.

**Verification — this changes no output:**
- Parity sweep: **12,526 comparisons across 150 symbols spanning all history —
  0 None-disagreements, 0 value mismatches, worst absolute difference 0.0.**
- Output diff, old vs new ma.json over the 53,335 shared (symbol, MA) rows:
  `pos`, `streak_d`, `ma_price`, `dist_atr`, `slope_20d`, `testing_d`, `side`,
  `active`, `tests_own`, `close` — **0 mismatches on all ten**. `tests_own` is
  derived from the events table the change touches, which is the load-bearing one.
  The pool columns (`n_tests`, `hold10`, `up10`) did move, correctly: China's
  partially-seeded symbols had joined the base-rate pools by then.

Precedent worth noting: `engine_candles` already carried a hand-vectorised twin
with a parity check — which is why it ran 46s while engine_ma ran 1,087s. The
pattern was the codebase's own; it had just never been generalised.

## Fix 2 — the price engines run in parallel

The six price engines read the same panel and each writes ONE file of its own;
none reads another's output (verified), so sequential execution was serialising
six independent CPU-bound jobs on an 8-core machine.

`run_all.sh` now runs them 3-at-a-time. **The cap of 3 is a MEMORY budget, not a
core count**: each engine holds the whole panel — measured 1.3 GB at 11,849
symbols, ~1.9 GB with China — against 16 GB shared with the OS and browser. Three
is ~5.7 GB; four is ~7.6 GB and starts evicting the page cache the parquet reads
depend on. Longest job first so the block does not end on a straggler.
`PARALLEL_ENGINES=0` restores the sequential path; `ENGINE_JOBS` tunes the cap.

## Fix 3 — payload: columnar envelopes

Unrelated to runtime but blocking the China deploy. A row array repeats every key
name once per row; `volume.json` spent about half its 20.5 MiB writing the same 26
strings 46,893 times, and **a single file over Cloudflare Pages' 25 MiB limit
fails the ENTIRE deploy**, leaving the last snapshot live.

`common.write_json(columnar=True)` emits `{cols:[...], rows:[[...]]}`.

| file | before | after | with China |
|---|---:|---:|---:|
| volume.json | 20.50 MiB | **8.72** | ~12.0 |
| ma.json | 13.0 MiB | **8.41** | ~11.6 |

Round-trip verified lossless. **It needed a Python side too** — `build_home.py`,
`alerts.py` and `engine_gap.py` read these files server-side, so flipping the flag
without `common.expand_columnar()` would have left the browser correct and
silently blanked whatever Home computed from them. Both tabs verified rendering in
the browser with `meta` folding intact.

## Measured result (full run with China, 16,337 symbols)

| | before | after |
|---|---:|---:|
| universe | 11,349 symbols, 21 markets | **16,337 symbols, 22 markets** (+44%) |
| engine block | 38 min sequential | **45.8 min wall-clock on a 44% bigger universe** |
| — if run sequentially today | 5,943s = **99.0 min** | — |
| — actual parallel wall-clock | — | 2,748s = **45.8 min** (2.2x) |
| engine_ma (vectorised, sequential) | 1,087s | **344s** (3.3x per symbol) |
| volume.json | 20.50 MiB | **13.5 MiB WITH China** (~31 MiB unfixed — over the limit) |
| ma.json | 13.0 MiB | 11.9 MiB with China |
| largest web/data file | — | valuation_models.json 20.2 MiB — **none over 25 MiB** |

Per-engine, this run (3 concurrent, so each is slower than it would be alone —
that trade is the point):

| engine | sec |
|---|---:|
| **engine_chartpat** | **2,747** |
| engine_ma | 1,256 |
| engine_highlow | 942 |
| engine_swing | 417 |
| engine_volume | 386 |
| engine_candles | 194 |

## Fix 4 — engine_chartpat (2026-09-08), and the memory bug it exposed

Profiling put **75% of the engine in `detect_triangles`**, which called `_fit`
**980,522 times per 250 symbols** — two fits x five pivot-window sizes x every
zigzag confirmation bar — always on arrays of **two to eight points**. At that
size numpy is pure overhead: ~1-2us of dispatch for ~50ns of arithmetic, which is
why one engine showed 6.9M `ufunc.reduce` calls.

`_fit` and the triangle inner loop (touch masks, argmax, min) were rewritten in
plain Python over lists, with the pivot arrays converted once per symbol. Because
zigzag pivots are time-ordered, `xs.min()` and `argmax` collapse to first/last.

| | before | after |
|---|---:|---:|
| chartpat, alone, clean machine | 1,017s @ 11,349 symbols | **512.7s @ 16,337** |
| per symbol | 89.6 ms | **31.4 ms (2.85x)** |
| chartpat, inside the parallel block | 2,747s | **668s (4.1x)** |
| output | 4,351 rows | **4,351 rows, every field identical** |

Verified twice — standalone and again after the parallel block — against the
pre-change `chartpat.json`. The 5.7e-14 float drift between the numpy and
pure-Python fits flipped no boundary comparison.

### The ENGINE_JOBS cap was wrong, and so was my first correction of it

Timing chartpat alone exposed it. Measured properly, stage by stage, at 16,338
symbols / 34.4M bars:

| stage | live | peak |
|---|---:|---:|
| source frame read | 5.25 GB | 5.25 GB |
| + 16,338 output frames (both alive) | 4.26 GB | **7.32 GB** |
| source freed = steady state | **4.53 GB** | 7.32 GB |
| useful data inside those frames | 1.65 GB | — |

Two errors, and the second is the more instructive:

1. The cap of 3 was sized off a **1.3 GB** figure — which was a `ps` SNAPSHOT
   taken 56 seconds into a run, i.e. **mid-load, not a peak**. Sampling a number
   is not measuring a maximum.
2. My first correction said **9.3 GB**, which came from `/usr/bin/time -l`'s
   **"peak memory footprint"** — a macOS-only counter that includes pages the OS
   compressed, and which reads 9.6-9.8 GB for this call. The comparable
   high-water mark is **7.32 GB**. Same operation, three defensible numbers
   (4.53 live / 7.32 peak RSS / 9.7 footprint); quoting the wrong one overstated
   the problem by 30%.

The conclusion survives both corrections: **3 x 7.32 = 22 GB if the load spikes
coincide**, which does not fit in 16 GB, while **3 x 4.53 = 13.6 GB of steady
state does**. The spike is seconds; the compute is minutes.

A leaner loader was tried and **rejected on measurement**: sort-once + slice on
run boundaries, source freed before the dict is built, came in at 8.2 GB against
9.3 on the same metric — 12%, because the cost is the 16,338 pandas objects
(1.65 GB of data carried in 4.53 GB of frames), not the intermediate.

Fix: `load_panel()` takes a **cross-process flock around the load only** —
engines take turns loading, then compute in parallel. Verified: two processes
starting together serialise ~11s apart. That is what makes a cap of 3
legitimate; without it the honest cap would be 1.

## Result after all four fixes

| | before | after |
|---|---:|---:|
| universe | 11,349 symbols, 21 markets | **16,337 symbols, 22 markets** (+44%) |
| engine block, sequential sum | — | 2,243s (37.4 min) |
| engine block, parallel wall | 38 min | **828s = 13.8 min (2.71x)** |
| post-fetch run (`--skip-fetch`) | 2,929s (48.8 min) | **931s (15.5 min) — 3.1x** |
| full nightly (est. with ~20 min fetches) | 60 min @ 11,349 | **~36 min @ 16,337** |
| QA | RED 13 | **RED 13 — unchanged** |

Per-engine in the block: chartpat 668s, ma 662s, highlow 455s, swing 211s,
volume 162s, candles 84s. **The block is now balanced** — chartpat and ma finish
within 6s of each other and the longest job is 668s against an 828s block, so the
packing tail is short. Chartpat is no longer the critical path in any meaningful
sense.

## Fix 5 — the panel representation (2026-09-08). Correct, but it did NOT pay off

`load_panel()` returned 16,338 separate pandas frames to carry 1.65 GB of numbers
in ~4.5 GB of process memory. It now holds the tape ONCE as six flat numpy arrays
plus per-symbol boundaries, and `panel[sym]` slices a frame out on demand
(`common.Panel`). Slices are views; the arrays are marked read-only so an
accidental write raises rather than silently corrupting every symbol — checked
first that no engine writes into a panel frame. A small LRU serves the engines
that re-read the same symbol.

**Verified equivalent:** 16,338 symbols compared against the old representation —
**0 mismatches**, identical iteration order, identical dtypes, and `[]` / `.get()`
/ `in` / `len()` / `.items()` behave as the dict did across all 17 callers.

**Two wrong turns, both caught by measuring:**

1. The first version was **worse than what it replaced** (7.68 GB vs 4.53).
   `np.ascontiguousarray` did not copy: pandas consolidates the five float columns
   into one `(5, N)` block, so each column is already a contiguous ROW of it, and
   the "extracted" arrays were views pinning the entire source frame — 34.4M-entry
   object column of symbol strings included. `np.array(copy=True)` is the fix.
2. An array-only build (extract, drop the frame, `np.lexsort`) cut the build peak
   8.03 -> 5.57 GB but **tripled the build** (5.8s -> 15.8s) and left more
   resident. With the load flock serialising the spike, three engines land at the
   same worst moment either way (12.6 vs 12.1 GB), so it was **reverted**.

**The honest result: no wall-clock gain.**

| | before | after |
|---|---:|---:|
| engine block | 828s | **833s** (noise) |
| post-fetch run | 931s | **921s** |
| swap in use | 1,902 MB | 1,728 MB |
| engine outputs | — | unchanged* |

*Three files showed a diff in `avg_val20` alone. Cause found and it is NOT the
panel: `engine_fx` fetched a new 2026-09-08 rate between the runs, and the deltas
match the FX moves to three figures — JPY 156.224->153.175 predicts +2.0% and
1375.T moved +2.0%; TWD predicts +0.72% and 6664.TWO moved +0.72%; CNY predicts
+0.012% and 002090.SZ moved +0.012%. `ma.json` and `volume.json` looked identical
only because they lift that column into `meta`.

**Why it did not help:** memory had already stopped being the constraint. The
block is now bounded by its LONGEST SINGLE ENGINE — engine_ma at 753s inside an
833s block — so freeing memory (which would only buy more concurrency) can save
at most the 80s of packing tail. Kept anyway: it is verified correct, costs
nothing, halves the structural footprint and leaves headroom as the universe
grows. But it is a headroom change, not a speed one, and should not be described
as the latter.

## Fix 6 — engine_ma (2026-09-08)

Profiling put **40% of the engine in pandas `.iloc` scalar access** — 29.8s of 75s
on a 1,200-symbol sample, across **2.6M calls**. The cause is a line pattern that
reads each value TWICE:

```python
"slope_20d": float(slope.iloc[i]) if np.isfinite(slope.iloc[i]) else None,
```

Two pandas lookups per field, two fields, per event, at roughly 10us each where an
array index costs ~50ns. `.to_numpy()` once per (symbol, MA) makes each a direct
index. Second fix: the snapshot loop runs once per (symbol x MA) — five times per
company — and four of those repeated the same `uni.loc[]` lookup, 20-bar volume
average, last close and earnings-date diff. ~65,000 redundant panel reads,
now memoised by symbol.

| | before | after |
|---|---:|---:|
| engine_ma, in block | 753s | **542s (-28%)** |
| engine block | 833s | **757s (-9%)** |
| post-fetch run | 921s | **854s** |
| ma.json | 77,875 rows | **77,875 rows, every field identical** |

## THE RECURRING ROOT CAUSE

Four separate fixes, one cause: **pandas/numpy convenience calls inside hot loops
on tiny data.** `fwd_outcomes` (five pandas objects for three floats),
`_fit` (four numpy reductions on 2-8 points), `detect_triangles` (masks on 4-8
element arrays), `engine_ma` (2.6M `.iloc` scalar reads). In every case the
library's per-call dispatch — 1-10us — dwarfed the arithmetic it performed.

**Check array sizes before reaching for pandas or numpy.** Under ~50 elements,
plain Python or a raw array index wins by one to two orders of magnitude. Every
one of these was found by profiling and none by reading the code.

Remaining `.iloc`/`.loc` counts, as candidates rather than confirmed problems —
they only matter if they sit inside a per-event loop, which is what profiling
decides: chartpat 14 (673s), highlow 27 (455s), swing 23 (215s), volume 18
(150s), candles 12 (87s), rotation 10 (41s).

## Where the nightly's time is NOW

The engine block is **no longer the dominant cost**. Post-fetch is 854s (14 min)
against roughly 20 minutes of fetch stages — fetch_valuation 446s,
fetch_fundamentals 207s, engine_valuation_models 198s, fetch_today_tv 155s. **The
next meaningful work is the fetch half, not more engine tuning.** Within the block,
chartpat (673s of 757s) is the only job that still shapes the total.

## Fix 7 — the fetch stages (2026-09-08): 38% of one stage was sleeping

Profiling `fetch_valuation` put **168s of its 443s inside `time.sleep`** — 21
calls of 8s, one per market. That pause guards a REAL hazard the code documents
well: TradingView answers a throttled caller with a fast HTTP 200 and an empty
data array, never an error, so a throttled run looks like a healthy scan of an
empty market. The comment called it "a floor no run beats."

**But it spaced the wrong thing.** The rule is a minimum interval between SCANNER
CALLS, and the per-market work between two calls already averaged ~12.5s — the
run earned the gap doing real work and then waited another 8s on top. Changed
from a fixed pause to a **spacing floor**: sleep only the remainder, if any. It
can never sleep less than the >=8s rule requires.

| | before | after |
|---|---:|---:|
| fetch_valuation | 443s | **244s (-45%)** |
| fetch_fundamentals | 207s | **178s (-14%)** |
| combined | 650s | **422s (-35%)** |

**Verified it did not trip the throttle** — which matters, because the failure is
SILENT (fewer rows, not an error). Zero throttle warnings; valuation identical at
15,977 rows across 22 markets with no market changed at all; fundamentals within
one row on two markets (Taiwan 735->734, Sweden 229->228), which is live-scan
churn, not the hundreds a throttle drops.

**Still on the table in this stage:** the same profile shows **1.76M pandas
`Series.__init__` calls and 108s in `_arith_method`** — per-row pandas arithmetic
in the DCF, the identical anti-pattern to the four engine fixes. Untouched: the
sleep fix was bigger and far lower-risk, and one change at a time is what has kept
every step verifiable.

## Where the nightly stands now

| | start of 2026-09-07 | now |
|---|---:|---:|
| universe | 11,349 symbols, 21 markets | **16,337 symbols, 22 markets** |
| engine block | 38 min | **12.6 min** |
| fetch stages (2 largest) | 10.8 min | **7.0 min** |
| full nightly | ~60 min | **~28 min** |

## What is still on the table

The block took 2,748s and chartpat alone took 2,747s. Every other engine finishes
inside its shadow, so **the block cannot go below chartpat's own runtime** no
matter how many cores are thrown at it. Raising ENGINE_JOBS buys nothing now;
the next real win has to come from chartpat itself (the event cache below, or the
pattern search).

## Fix 5 — the panel representation (2026-09-08). Correct, but it did NOT pay off

`load_panel()` returned 16,338 separate pandas frames to carry 1.65 GB of numbers
in ~4.5 GB of process memory. It now holds the tape ONCE as six flat numpy arrays
plus per-symbol boundaries, and `panel[sym]` slices a frame out on demand
(`common.Panel`). Slices are views; the arrays are marked read-only so an
accidental write raises rather than silently corrupting every symbol — checked
first that no engine writes into a panel frame. A small LRU serves the engines
that re-read the same symbol.

**Verified equivalent:** 16,338 symbols compared against the old representation —
**0 mismatches**, identical iteration order, identical dtypes, and `[]` / `.get()`
/ `in` / `len()` / `.items()` behave as the dict did across all 17 callers.

**Two wrong turns, both caught by measuring:**

1. The first version was **worse than what it replaced** (7.68 GB vs 4.53).
   `np.ascontiguousarray` did not copy: pandas consolidates the five float columns
   into one `(5, N)` block, so each column is already a contiguous ROW of it, and
   the "extracted" arrays were views pinning the entire source frame — 34.4M-entry
   object column of symbol strings included. `np.array(copy=True)` is the fix.
2. An array-only build (extract, drop the frame, `np.lexsort`) cut the build peak
   8.03 -> 5.57 GB but **tripled the build** (5.8s -> 15.8s) and left more
   resident. With the load flock serialising the spike, three engines land at the
   same worst moment either way (12.6 vs 12.1 GB), so it was **reverted**.

**The honest result: no wall-clock gain.**

| | before | after |
|---|---:|---:|
| engine block | 828s | **833s** (noise) |
| post-fetch run | 931s | **921s** |
| swap in use | 1,902 MB | 1,728 MB |
| engine outputs | — | unchanged* |

*Three files showed a diff in `avg_val20` alone. Cause found and it is NOT the
panel: `engine_fx` fetched a new 2026-09-08 rate between the runs, and the deltas
match the FX moves to three figures — JPY 156.224->153.175 predicts +2.0% and
1375.T moved +2.0%; TWD predicts +0.72% and 6664.TWO moved +0.72%; CNY predicts
+0.012% and 002090.SZ moved +0.012%. `ma.json` and `volume.json` looked identical
only because they lift that column into `meta`.

**Why it did not help:** memory had already stopped being the constraint. The
block is now bounded by its LONGEST SINGLE ENGINE — engine_ma at 753s inside an
833s block — so freeing memory (which would only buy more concurrency) can save
at most the 80s of packing tail. Kept anyway: it is verified correct, costs
nothing, halves the structural footprint and leaves headroom as the universe
grows. But it is a headroom change, not a speed one, and should not be described
as the latter.

## Fix 6 — engine_ma (2026-09-08)

Profiling put **40% of the engine in pandas `.iloc` scalar access** — 29.8s of 75s
on a 1,200-symbol sample, across **2.6M calls**. The cause is a line pattern that
reads each value TWICE:

```python
"slope_20d": float(slope.iloc[i]) if np.isfinite(slope.iloc[i]) else None,
```

Two pandas lookups per field, two fields, per event, at roughly 10us each where an
array index costs ~50ns. `.to_numpy()` once per (symbol, MA) makes each a direct
index. Second fix: the snapshot loop runs once per (symbol x MA) — five times per
company — and four of those repeated the same `uni.loc[]` lookup, 20-bar volume
average, last close and earnings-date diff. ~65,000 redundant panel reads,
now memoised by symbol.

| | before | after |
|---|---:|---:|
| engine_ma, in block | 753s | **542s (-28%)** |
| engine block | 833s | **757s (-9%)** |
| post-fetch run | 921s | **854s** |
| ma.json | 77,875 rows | **77,875 rows, every field identical** |

## THE RECURRING ROOT CAUSE

Four separate fixes, one cause: **pandas/numpy convenience calls inside hot loops
on tiny data.** `fwd_outcomes` (five pandas objects for three floats),
`_fit` (four numpy reductions on 2-8 points), `detect_triangles` (masks on 4-8
element arrays), `engine_ma` (2.6M `.iloc` scalar reads). In every case the
library's per-call dispatch — 1-10us — dwarfed the arithmetic it performed.

**Check array sizes before reaching for pandas or numpy.** Under ~50 elements,
plain Python or a raw array index wins by one to two orders of magnitude. Every
one of these was found by profiling and none by reading the code.

Remaining `.iloc`/`.loc` counts, as candidates rather than confirmed problems —
they only matter if they sit inside a per-event loop, which is what profiling
decides: chartpat 14 (673s), highlow 27 (455s), swing 23 (215s), volume 18
(150s), candles 12 (87s), rotation 10 (41s).

## Where the nightly's time is NOW

The engine block is **no longer the dominant cost**. Post-fetch is 854s (14 min)
against roughly 20 minutes of fetch stages — fetch_valuation 446s,
fetch_fundamentals 207s, engine_valuation_models 198s, fetch_today_tv 155s. **The
next meaningful work is the fetch half, not more engine tuning.** Within the block,
chartpat (673s of 757s) is the only job that still shapes the total.

## Fix 7 — the fetch stages (2026-09-08): 38% of one stage was sleeping

Profiling `fetch_valuation` put **168s of its 443s inside `time.sleep`** — 21
calls of 8s, one per market. That pause guards a REAL hazard the code documents
well: TradingView answers a throttled caller with a fast HTTP 200 and an empty
data array, never an error, so a throttled run looks like a healthy scan of an
empty market. The comment called it "a floor no run beats."

**But it spaced the wrong thing.** The rule is a minimum interval between SCANNER
CALLS, and the per-market work between two calls already averaged ~12.5s — the
run earned the gap doing real work and then waited another 8s on top. Changed
from a fixed pause to a **spacing floor**: sleep only the remainder, if any. It
can never sleep less than the >=8s rule requires.

| | before | after |
|---|---:|---:|
| fetch_valuation | 443s | **244s (-45%)** |
| fetch_fundamentals | 207s | **178s (-14%)** |
| combined | 650s | **422s (-35%)** |

**Verified it did not trip the throttle** — which matters, because the failure is
SILENT (fewer rows, not an error). Zero throttle warnings; valuation identical at
15,977 rows across 22 markets with no market changed at all; fundamentals within
one row on two markets (Taiwan 735->734, Sweden 229->228), which is live-scan
churn, not the hundreds a throttle drops.

**Still on the table in this stage:** the same profile shows **1.76M pandas
`Series.__init__` calls and 108s in `_arith_method`** — per-row pandas arithmetic
in the DCF, the identical anti-pattern to the four engine fixes. Untouched: the
sleep fix was bigger and far lower-risk, and one change at a time is what has kept
every step verifiable.

## Where the nightly stands now

| | start of 2026-09-07 | now |
|---|---:|---:|
| universe | 11,349 symbols, 21 markets | **16,337 symbols, 22 markets** |
| engine block | 38 min | **12.6 min** |
| fetch stages (2 largest) | 10.8 min | **7.0 min** |
| full nightly | ~60 min | **~28 min** |

## What is still on the table

- **engine_ma is now the critical path** at 753s of an 833s block — the last
  meaningful single-engine target. Nothing else in the block matters until it
  comes down.
- **Immutable event cache.** Only events in the last `max(HORIZONS)=20` of ~2,136
  bars can still change, so ~99% of the event table is recomputed nightly for an
  identical answer. Caching it keyed on a per-symbol price fingerprint (to
  invalidate on splits and backfills) would cut the remaining engine time again.
  Not done: it is stateful, needs an invalidation story, and the vectorisation
  already took the sting out.
- **Fundamentals cadence, done properly.** Not "skip it", but split the statement
  half (earnings-driven, cacheable) from the price half (daily). Worth ~5 min.
- `rotation.json`, `swing.json` can take `columnar=True` for headroom whenever
  they approach the limit.
