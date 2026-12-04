# Scheduled-run consolidation plan

**Written 2026-09-04. Analysis only — no scripts or plists were changed by this pass.**

Goal: collapse ~51 launchd firings/day into 1–3 daily runs, minimising both the number of
firings and total wall-clock, without silently losing anything that is actually load-bearing.

---

## 1. Verdict up front

**Recommendation: 3 firings per day.** 04:30 SGT (US options chain), 06:15 SGT (one merged
full rebuild + both Daily Picks + QA + publish), 21:00 SGT (one pre-open gap read).

The hypothesis in the brief is **confirmed for five of the seven jobs and false for one**:

| Job | Rungs/day | Rungs that do real work | Ladder is… |
|---|---|---|---|
| close | 7 | **1** | pure retry ladder — collapsible |
| picks (US) | 7 | **1** | pure retry ladder — collapsible |
| picksin (IN) | 7 | **1** | pure retry ladder — collapsible |
| india | 7 | **1** | pure retry ladder — collapsible |
| options | 10 | **0–1** | pure retry ladder — collapsible *if TWS proves reliable* |
| plist (main) | 1 | 1 | not a ladder; its 22:30 slot is now a habit |
| **gap** | **12** | **12** | **NOT a ladder — every rung is real work. Cannot collapse for free.** |

So 33 of 51 firings are ~1.2-second no-ops (measured below). They cost almost nothing in
wall-clock — **the real prize is not the firing count, it is that three separate jobs run the
same engine list three times a day.**

**The single biggest simplification: `run_close_refresh.sh`, `run_all.sh` and
`run_india_morning.sh` are nested supersets of one another. Merging them into one 06:15 SGT
run removes ~90 minutes/day of duplicated work and removes the intraday-stamping problem that
two of the three jobs exist to repair.**

---

## 2. BLOCKER — read this before touching any plist

**launchd is currently firing every job 2 h 30 m later than its plist says.**

- `/etc/localtime` → `Asia/Singapore`, **changed 2026-09-03 10:08** (the machine was on IST
  before that; see the IST/SGT note at `run_close_refresh.sh:45-59`).
- `com.digant.sp500dashboard.gap.plist` schedules 17:30–20:15. Observed fires:
  - `data/cron_gap.log:3455` — `=== 2026-09-02 20:15:00 IST run_gap start ===`
  - `data/cron_gap.log:3623` — `=== 2026-09-04 20:00:01 +08 run_gap start ===`
  - 17:30 IST **is** 20:00 SGT. Same absolute instant, different label. launchd kept the
    IST-derived fire times after the timezone change.
- Same for every other job: US picks plist says 21:00, fired `2026-09-03 23:30:05 +08`
  (`data/cron_picks.log:1457`). India picks plist says 10:45, fired `13:15:04 +08`
  (`data/cron_picks.log:1501`). Close plist says 06:15, fired `08:52 +08`
  (`data/cron_close.log:10312`). The 22:30 nightly finished 09:56 after 485 min
  (`data/run_summary.log`), i.e. it started ~01:51 SGT.

**Consequences that matter:**

1. Every plist edit is inert until each agent is `launchctl bootout` + `bootstrap`-ed.
2. The schedule is in an **unstable** state: the next reboot or reload will silently jump
   everything 2 h 30 m *earlier*. The gap board would then run 17:30–20:15 SGT = **05:30–08:15
   ET**, which `engine_gap.session_state()` (`pipeline/engine_gap.py:119-124`) classifies as
   `too_early`/`thin` — the premarket book has no size before ~08:00 ET. The gap board would
   quietly become worthless without erroring.
3. `com.digant.sp500dashboard.gap.plist` was authored on 2026-08-31 in **IST wall-clock**
   (its own script header, `run_gap.sh:2` and `:9-17`, says the intended window is
   "20:00–22:45 SGT"). Its numbers are wrong for a SGT machine and must be rewritten, not
   just reloaded.

> **Every step of this plan assumes a full bootout/bootstrap of all agents as step 0.**

---

## 3. Per-job anatomy — is a later rung real work?

### 3.1 close — `run_close_refresh.sh` (7 rungs, 06:15→09:15)

Idempotent. Session-keyed marker, checked before anything else:

```
run_close_refresh.sh:66   SESSION=$("$PY" .../market_calendar.py --last-settled-us)
run_close_refresh.sh:67   MARKER="$DIR/data/run_state/close_session_${SESSION}.done"
run_close_refresh.sh:71-75  if [[ "$FORCE_RUN" != "1" && -f "$MARKER" ]]; then ... exit 0
run_close_refresh.sh:155  echo "... completed for the $SESSION US close" > "$MARKER"
```

Observed: `data/cron_close.log:11742-11746` — three consecutive
`SKIP: US close for 2026-09-03 is already captured`. Rungs that fire *while* the run is still
going are suppressed by launchd's one-copy-per-label rule, so on a normal day exactly one
rung works and the remaining 3–6 exit in ~1.2 s.

**Notably, this script has ZERO fatal steps** — every stage is `|| echo "WARN: ..."`. It cannot
be killed by one bad engine. (Contrast `run_all.sh`, §3.6.)

### 3.2 picks US + picks IN — `run_picks.sh` (7 + 7 rungs)

Idempotent via a market-timezone-dated marker:

```
run_picks.sh:49-50   PICK_DATE=$(TZ="$MKT_TZ" date +%F);  MARKER=".../picks_${MARKET}_${PICK_DATE}.done"
run_picks.sh:91-94   if [[ -f "$MARKER" ]]; then echo "already resolved: ..."; exit 0; fi
```

Observed, 2026-09-02 US: one working rung then six no-ops —
`data/cron_picks.log:1398` (work, 21:00:03→21:00:19) then `:1414,:1417,:1420,:1423,:1426,:1429`
all `already resolved`. India 2026-09-04 identical: `:1501` works (13:15:04→13:15:17), then
`:1524,:1526,:1528,:1530,:1532,:1534` all no-ops.

**One caveat that must be preserved.** The options kickstart sits *above* the marker check on
purpose (`run_picks.sh:54-87`), so it fires on **every** rung, done or not. If picks is
collapsed to a single fire, that kickstart path disappears and the options job loses 7 of its
current 16 attempts/session. That is fine under the new plan (options gets its own dedicated
slot) but the coupling must be removed deliberately, not by accident.

### 3.3 india — `run_india_and_notify.sh` (7 rungs, 12:00→15:00)

Idempotent via the shared date-keyed marker:

```
run_india_and_notify.sh:45-48  if [[ "$FORCE_RUN" != "1" ]] && job_done_today india; then ... exit 0
run_india_and_notify.sh:91     mark_job_done india "India refresh completed (${NWARN} warn)"
pipeline/run_guard.sh:70       job_done_today() { [[ -f ".../${1}_$(date +%F).done" ]]; }
```

`pipeline/run_guard.sh:64-69` states the second reason for the marker explicitly: launchd will
start a fresh copy the instant a long run exits if a slot passed meanwhile, so without it "a
190-minute India run that finished at 15:09 would be started all over again by its own 13:00
rung."

### 3.4 options — `run_options.sh` (10 rungs)

Three independent fast paths:

```
run_options.sh:46-55   SESSION=$(TZ=America/New_York date +%F); marker fast-path, exit 0
run_options.sh:65-78   PHASE gate: pre/closed -> exit 0 in ~1.1s
run_options.sh:88-101  atomic mkdir lock (guards hand-runs colliding with a ladder rung)
run_options.sh:175-186 Gateway gate — on failure exit 1 with NO marker, so the ladder retries
```

Observed 2026-09-03 (`data/cron_options.log:24147-24178`): **10 rungs, 0 successes** — seven
`ABORT: IB Gateway :4001 not reachable` and three `SKIP: US market closed`. The last successful
options run was 2026-09-01 00:35 IST (`data/cron_options.log:16519`, marker written 00:49:25 →
**~14 min in FAST mode**). `data/run_state/` holds exactly **one** `options_US_*.done` file
(2026-08-31). The options family has been stale for four sessions.

This is the job where the ladder was genuinely earning its keep — but it was earning it against
a broken Gateway, and it still lost. The ladder never recovered a session that the Gateway
itself did not recover first.

### 3.5 gap — `run_gap.sh` (12 rungs) — **the exception**

```
run_gap.sh:4-7   "this board has no 'resolved for the day' state: the premarket book keeps
                  moving, so a 20:00 read and a 21:15 read are different information and both
                  are wanted. The job is therefore a repeating refresh, not a one-shot."
```

Verified: **no marker, no `job_done_today`, no lock anywhere in the file.** Every rung runs
`engine_gap.py` and re-publishes. Measured rung cost 15–27 s
(`data/cron_gap.log:3623/3648` = 26 s; `:3724/3788` = 15 s). Twelve rungs ≈ **4–5 min/day total**.

**This one is not a retry ladder and cannot be collapsed without losing product.**

### 3.6 plist (main) — `run_and_notify.sh` → `run_all.sh` (1 rung, 22:30)

Not a ladder. No marker, no lock, one fire. But it is the **fragile** one: `run_all.sh:6` is
`set -e` and seven stages are unguarded, so any one of them kills the whole run —

```
run_all.sh:85   step fetch_today_tv ...
run_all.sh:106  step make_watchlists ...
run_all.sh:113  step engine_ma ...
run_all.sh:114  step engine_highlow ...
run_all.sh:116  step engine_swing ...
run_all.sh:117  step engine_volume ...
run_all.sh:148  step make_spark ...
```

`data/run_summary.log` 2026-09-03: `failed 197m ... rc=1`. `run_india_morning.sh` has the same
seven fatal stages (`:32,:34,:40,:41,:42,:43,:53`).

---

## 4. Real timing constraints vs habits

| Job | Constraint claimed | Is it real? |
|---|---|---|
| close 06:15 | "the one moment every market has a settled close and none is mid-session" (`run_close_refresh.sh:7-19`) | **REAL.** US closes 04:00 SGT (EDT) / 05:00 (EST); Tokyo & Seoul reopen 08:00 SGT. Window ≈ 06:00–07:45 SGT year-round. Only the *fetch* stages need to land inside it; the engines read local files. |
| options | needs the US session **or** ≤120 min post-close | **REAL but wide.** `pipeline/market_calendar.py:77` `US_POST_CLOSE_GRACE_MIN = 120`; phase logic `:80-114`. Valid window = 09:30–18:00 ET = **21:30 SGT → 06:00 SGT (EDT)**. `com.digant.sp500dashboard.options.plist` states post-close rungs are real refreshes because "what the chain reads is OI books and 30-day IV — settled quantities". |
| gap | needs 08:00–09:30 ET premarket with size | **REAL and narrow.** `pipeline/engine_gap.py:119-126`: `too_early` <04:00 ET, `thin` 04:00–08:00, `live` 08:00–09:30, `open` after. 90-minute window that moves an hour with US DST. |
| picks | inputs must be settled, not intraday | **REAL as an ORDERING constraint, not a clock.** `pipeline/engine_picks.py:72-73` (`RC_STALE=4` retry / `RC_LATE=5` stop), `:404-434`. Must run *after* the settled-close refresh and *before* any intraday fetch overwrites the bars. That window is 07:15 SGT → 21:30 SGT — **14 hours**. |
| picks 21:00 / 10:45 | "90 min / 1 h before the open" | **HABIT (a reasonable one).** Purely lead-time preference; §5 gives the owner *more* lead time, not less. |
| india 12:00 | "15 min after the NSE open… also repairs yesterday's US bars" (`run_india_morning.sh:5-9`) | **MOSTLY HABIT NOW.** The US-repair half is fully redundant with the 06:15 close run. The India-intraday half is real only if the owner wants an intraday India board. |
| india options | "off live 09:30 IST chains" (`run_india_morning.sh:46-48`) | **CONTRADICTED BY THE ENGINE.** `pipeline/engine_options_india.py:22` and `:102`: "Data is 15-min-delayed entitlement (NSE_DLY); **pulled after the 15:30 IST close so quotes are settled EOD**." The job runs it 6 hours too early. |
| main 22:30 | "US IBKR options must be read IN-SESSION" (`com.digant.sp500dashboard.plist` comment; `run_close_refresh.sh:29-30`) | **DEAD REASON.** US options left the nightly on 2026-08-18 — `run_all.sh:132-146`: "US OPTIONS ARE NO LONGER PART OF THE NIGHTLY… `--skip-options` is now a no-op." Nothing left in `run_all.sh` needs the US session. |

**The 22:30 slot is not merely unnecessary — it is actively harmful.** It stamps US bars
mid-session, which is exactly the damage `run_close_refresh.sh:22-25` and
`run_india_morning.sh:6-9` describe themselves as existing to repair.

---

## 5. Measured runtimes

From `data/run_summary.log`, `data/run_summary_india.log`, marker mtimes and log timestamps.

| Job | Real-work runtime (observed) | No-op rung |
|---|---|---|
| close | **52 / 58 / 59 / 61 min** (09-02, 09-03, 09-04, 09-01) | ~1.2 s |
| main nightly | **35–46 min typical**; 64, 72, 75, 101 min; **197 min (failed 09-03)**, 358, 485, 649 min outliers | n/a (1 fire) |
| india | **34–49 min typical**; 66, 118 min; **649 min on 08-18** | ~1.2 s |
| options | **~14 min FAST** (09-01 00:35:04→00:49:25). FULL-mode runs are materially longer — no clean recent sample; `run_options_parallel.py:21` forces FULL every 6 days | ~1.1 s |
| picks | **16 s** (`cron_picks.log:1398→1413`), **35 s** (`:1457→1488`), **13 s** India (`:1501→1523`) | ~1.2 s |
| gap | **15–27 s per rung**, ×12 ≈ 4–5 min/day | n/a — no no-ops |

No-op cost measured directly: `market_calendar.py --last-settled-us` = **1.19 s real**;
`--us-phase` = **1.09 s** (Python + pandas import dominates). So the 33 no-op firings cost
≈ 40 s of CPU per day in total. **Firing count is not the problem. Duplication is.**

**Today's total real wall-clock ≈ close 59 + india 46 + nightly 46 + options ~15 + picks ~1 +
gap ~5 ≈ 170–215 min/day.**

`data/run_timings.tsv` (the per-stage instrumentation added at `run_all.sh:25-50` today) **does
not exist yet** — the nightly has not run since it was added. After one nightly it will name the
slowest stage precisely; until then no per-stage number in this document is better than a
bracket.

---

## 6. Data dependencies

**6.1 The three big jobs are nested supersets.** Stage-by-stage:

- `run_india_morning.sh` ⊂ `run_close_refresh.sh` ⊂ `run_all.sh`
- `run_close_refresh.sh` is `run_all.sh` minus exactly ten stages: `fetch_world_cap`,
  `macro_history`, `fetch_country_macro`, `fetch_commodities`, `fetch_crypto`,
  `fetch_short_interest`, `ibd_history`, `export_model_outputs`, `engine_models`, `engine_paper`
  (verified by grepping each stage name across all six runners).
- `run_india_morning.sh` is that subset again, minus the universe/fundamentals/valuation block,
  **plus** one unique stage: `engine_options_india` (`run_india_morning.sh:50-52`).

**None of those ten extra stages needs the US session**: World Bank / world-cap pages, TV
ECONOMICS prints, 24 h crypto, ~23 h commodity futures, twice-monthly FINRA data that self-skips,
IBKR daily bars (better *after* the close), and three local-file engines.

**6.2 `build_home.py` is a pure aggregator and must run last.** `pipeline/build_home.py:199-222`
loads 25 JSON files — `rotation.json`, `picks.json`, `options.json`, `options_picks.json`,
`options_strategies.json`, `options_india.json`, `gap.json`, `ibd.json`, `paper.json`, … — and
**only `rotation.json` is `required=True`** (`:199`). Everything else degrades to a stale card.
That is why `build_home` is already called at the tail of four different runners
(`run_all.sh:150`, `run_close_refresh.sh:133`, `run_picks.sh:128`, `run_options.sh:234`).

**6.3 QA gates the publish, and options staleness trips it.** `run_all.sh:170-179` and
`run_close_refresh.sh:143-150`: a RED `qa_checks.py` blocks `deploy_public.sh`.
`pipeline/qa_checks.py:792-793` — C4 is "dataset as_of vs the run banner… Historical catch:
'green run, stale tape' during the Gateway wedge (banner green, options 17 days old)". C9
(`:1013-1052`) checks options IV provenance. **So the options chain must be refreshed BEFORE the
run that publishes, or the publish is blocked.** Today's ordering gets this backwards.

**6.4 Picks ordering.** `engine_picks` needs settled bars and refuses intraday ones
(`pipeline/engine_picks.py:414-434`). Its only hard requirement is: after the settled-close
fetch, before the next intraday fetch. Running it inline at the tail of the settled-close
rebuild removes the STALE/LATE race entirely.

---

## 7. Proposed schedule — 3 firings/day

All times SGT. Verified against both US DST regimes (EDT: ET = SGT − 12; EST: ET = SGT − 13).

### RUN 1 — 04:30, Tue–Sat — **US options chain**

- Script: `run_options.sh` unchanged.
- Absorbs: all 10 `options.plist` rungs **and** the 7 kickstarts from `run_picks.sh:80-87`.
- Clock check: 04:30 SGT = **16:30 EDT → `post`** / **15:30 EST → `open`**. Valid in both
  regimes (`market_calendar.py:80-114`, grace = 120 min). Under EST it is even in-session.
- Also the furthest point in the day from the **15:00 SGT TWS auto-restart** — ~13.5 h of
  settled uptime before it runs.
- Lands ~1 h 45 m before Run 2, so the fresh chain feeds Run 2's `build_home` + `qa_checks` +
  publish. **This fixes today's inverted ordering** (§6.3).

### RUN 2 — 06:15, Tue–Sat — **one merged full rebuild + both picks + QA + publish**

- Absorbs: `close.plist` (7), `plist`/main 22:30 (1), `picks.plist` (7), `picksin.plist` (7),
  `india.plist` (7) — **29 firings → 1**.
- Base it on **`run_close_refresh.sh`, not `run_all.sh`**, for two concrete reasons:
  1. Its guard is session-keyed on the New York clock (`:66-75`), which is the fix that made
     the Saturday rung work at all (`:45-59`). `run_all.sh:19` uses `--check` ("is any market
     open today"), which returns false on a Saturday and would **re-introduce the exact bug**
     of leaving Friday's US close unrepaired all weekend.
  2. It has zero fatal steps; `run_all.sh` has seven (§3.6).
- Then append, each as `|| echo "WARN: …"`: the ten `run_all.sh`-only stages, then
  `engine_options_india`, then `engine_picks --market=US`, `engine_picks --market=IN`, then
  `build_home`, `qa_checks`, `deploy_public.sh`.
- Clock check: 06:15 SGT is > 1 h after the US close in both regimes and ~1 h 45 m before Tokyo
  and Seoul reopen at 08:00 SGT. Only the first ~15 min (the fetch block) must sit inside that
  window; the engines afterwards read local files.
- Expected runtime: **70–90 min** (union of a 59-min close run and the 10 extra stages), so it
  is done by ~07:45.

### RUN 3 — 21:00, Mon–Fri — **pre-open gap board, one read**

- Script: `run_gap.sh` unchanged.
- Clock check: 21:00 SGT = **09:00 EDT** (live premarket, 30 min to the bell) / **08:00 EST**
  (live, 90 min to the bell). `engine_gap.session_state()` returns `live` in **both** regimes —
  this is the only single fixed time that does.
- Cost: ~20 s.

**Result: 51 firings → 3. Wall-clock ~170–215 min/day → ~90–110 min/day.**

---

## 8. What is LOST — honestly

1. **The gap board becomes a snapshot, not a film.** Twelve reads over 2 h 45 m become one.
   `run_gap.sh:4-7` is explicit that consecutive reads are *different information*. You lose the
   ability to see the premarket book build and to catch a gap that only opens up at 09:20 ET.
   *This is the one genuine product loss in the plan.* Two rungs (20:15 + 21:15) buy most of it
   back for one extra firing.
2. **US options mids go post-close for half the year.** Under EDT, 04:30 SGT is 16:30 ET. OI and
   30-day IV are settled quantities and are unaffected (that is the platform's own position —
   `options.plist` "WHY POST-CLOSE RUNGS COUNT"). But anything derived from bid/ask **mids** —
   wing edge, straddle edge, the Strategy Board — is read off a closed book with wider spreads.
   Under EST it is in-session and this does not apply. Mitigation if it matters: add one
   in-session rung at 23:35 SGT (4 firings total).
3. **The India tab stops moving intraday.** It becomes a settled-close board refreshed at 06:15
   instead of a 09:30-IST intraday one. Given a 70% value / 25% multi-day-swing allocation this
   is probably immaterial — **but it is an owner decision, not a technical call.** Note that
   India *options* actually get **better**: `engine_options_india.py:22,102` wants data pulled
   after the 15:30 IST close, which the 06:15 SGT run satisfies and the current 12:00 SGT run
   does not.
4. **Retry capacity goes to zero.** Today a dark-wake failure at 06:15 is silently repaired by
   the 06:45 rung. After consolidation a failed run is a lost day. This is acceptable *only*
   because `pmset -c sleep 0` removes the cause the ladders were built for
   (`pipeline/run_guard.sh:3-16` names dark-wake as the sole origin of every ladder). See §10
   for the cheap insurance.

### What is GAINED, which the brief did not ask about but the owner should know

- **Both Daily Picks lists land at ~07:30 SGT instead of 21:00 / 10:45 SGT** — 13 h more lead
  time on the US list, 3 h more on the India list.
- **The publish stops being blocked by stale options** (§6.3).
- **US bars are never stamped mid-session**, so nothing needs repairing the next morning.
- **One run means one status record**, instead of three jobs writing three different
  `run_status*.json` files that the header badge has to reconcile.

---

## 9. What CANNOT be consolidated

1. **The gap board's *time*.** 08:00–09:30 ET is a hard 90-minute window that moves an hour with
   US DST. It cannot be merged into Run 1 or Run 2 at any price — those are 7–9 hours away from
   it. 21:00 SGT is the only fixed time that is `live` in both regimes; anything earlier is
   `thin` in EST, anything later is `open` in EDT.
2. **The options chain's *venue*.** It needs TWS on 127.0.0.1:4001 and an open-or-just-closed US
   book. It cannot ride the 06:15 run under EDT (06:15 SGT = 18:15 ET = `closed`,
   `market_calendar.py:113`). It needs its own slot ≤ 06:00 SGT.
3. **The 06:15 settled-close window itself.** ~06:00–07:45 SGT is the only daily instant with
   every tracked market closed and none mid-session (`run_close_refresh.sh:7-19`). This is
   arithmetic, not preference.
4. **Options reliability, until proven.** The ladder's collapse is contingent on TWS. Right now
   `data/run_state/` holds one `options_US_*.done` (2026-08-31) and 2026-09-03 burned 10 rungs
   for zero successes. **Do not collapse options to one rung until TWS has held for ~10 sessions.**
   Interim: 3 rungs (04:30, 05:00, 05:30) — two of them cost 1.1 s each.

---

## 10. Cheap insurance (optional, +2 firings, +2.4 s/day)

If losing a day to one bad fetch is unacceptable, add **one backstop rung** to Runs 1 and 2:

- Run 1: 04:30 **and 05:30** — second rung exits at `run_options.sh:52-55` in 1.1 s if done.
- Run 2: 06:15 **and 08:15** — second rung exits at `run_close_refresh.sh:71-75` in 1.2 s if done.

That is **5 firings but still 3 runs**, and it restores full self-healing. Given the measured
no-op cost this is close to free and I would take it for the first month.

---

## 11. Exact changes required

**Step 0 (mandatory, before anything else) — resync launchd:**

```
for j in close gap india options picks picksin ""; do
  launchctl bootout gui/$(id -u)/com.digant.sp500dashboard${j:+.$j} 2>/dev/null
done
```
then edit the plists, then `launchctl bootstrap gui/$(id -u) <plist>` each. Without this the new
times will not take effect and the 2 h 30 m offset persists (§2).

**Plists to DELETE (unload + remove):**
- `~/Library/LaunchAgents/com.digant.sp500dashboard.plist` (main 22:30 — reason dead,
  `run_all.sh:132-146`)
- `~/Library/LaunchAgents/com.digant.sp500dashboard.india.plist`
- `~/Library/LaunchAgents/com.digant.sp500dashboard.picks.plist`
- `~/Library/LaunchAgents/com.digant.sp500dashboard.picksin.plist`

**Plists to EDIT:**
- `com.digant.sp500dashboard.options.plist` — replace the 10-entry
  `StartCalendarInterval` array with one `<dict><key>Hour</key><integer>4</integer><key>Minute</key><integer>30</integer></dict>`
  (or three: 04:30 / 05:00 / 05:30 during the TWS bed-in). Rewrite the ladder comment.
- `com.digant.sp500dashboard.close.plist` — replace the 7-entry array with one entry at
  `Hour 6 / Minute 15` (plus optional backstop `Hour 8 / Minute 15`). Rewrite the header comment
  to say it now runs the merged pipeline, not just the close refresh.
- `com.digant.sp500dashboard.gap.plist` — replace all 60 entries with 5 (one per weekday) at
  `Hour 21 / Minute 0`. **Note these numbers are currently IST-authored and wrong for a SGT
  machine** (§2); do not simply thin the existing list.

**Plists to LEAVE ALONE:**
- `com.digant.sp500dashboard.web.plist` — `KeepAlive` local server on :8799, not a scheduled run.

**Script changes (serialise through the main session — `run_close_refresh.sh` is the only file
that needs real editing):**

1. `run_close_refresh.sh` — after `engine_ibd` (`:130`) and before `make_spark` (`:131`), append
   the ten `run_all.sh`-only stages, each `|| echo "WARN: … failed"`, in `run_all.sh` order:
   `fetch_world_cap` (after `fetch_fundamentals`, per `run_all.sh:75-80` it reads that file's FX
   block), `macro_history --append`, `fetch_country_macro`, `fetch_commodities`, `fetch_crypto`,
   `fetch_short_interest`, `ibd_history` (before `engine_ibd`), `export_model_outputs`,
   `engine_models`, `engine_paper`.
2. `run_close_refresh.sh` — add `engine_options_india` (lifted from `run_india_morning.sh:50-52`),
   soft-warned.
3. `run_close_refresh.sh` — before `build_home` (`:133`), add
   `engine_picks --market=US` then `engine_picks --market=IN`, each soft-warned, preserving
   `run_picks.sh`'s rc handling (`:114-125`) for the notify banners.
4. `run_close_refresh.sh` — at the top, add a bounded wait on
   `data/run_state/options.lock` (max ~45 min) so a long Run 1 cannot leave `qa_checks` reading a
   half-refreshed options family. `run_options.sh:88-101` already creates that lock atomically.
5. `run_picks.sh` — delete the `launchctl kickstart` block (`:80-87`); options now has its own
   slot and the kickstart would fire a redundant rung. Keep the script itself: it stays valuable
   as a hand-run tool.
6. `run_and_notify.sh` / `run_all.sh` / `run_india_and_notify.sh` / `run_india_morning.sh` —
   **keep on disk, remove from launchd.** All four stay independently callable for manual
   backfills; deleting them would remove the only way to hand-run the full pipeline.

**Also worth doing while in there (not required):** guard the seven fatal stages in `run_all.sh`
(`:85,:106,:113,:114,:116,:117,:148`) with `|| echo WARN` so a hand-run of the full pipeline
cannot die at stage 12 of 37 the way 2026-09-03 did.

---

## 12. Rollout order and risks

**Order:** (1) bootout everything; (2) fix the gap plist and reload it alone — verify one `live`
read in `data/cron_gap.log` tomorrow; (3) edit `run_close_refresh.sh` and hand-run it with
`FORCE_RUN=1`, verify runtime and that both picks lists populate; (4) only then delete the four
plists and thin the close plist; (5) thin the options plist last, after TWS has held ~10 sessions.

**Top 3 risks**

1. **The launchd timezone desync (§2).** Every change is inert until a full bootout/bootstrap,
   and the current state will jump 2 h 30 m earlier on the next reboot on its own. Highest
   probability, highest blast radius, and it is invisible — nothing errors, the jobs just run at
   the wrong hour. Verify after reload by reading actual fire timestamps out of the logs, never
   by trusting the plist.
2. **Merging into one run creates one point of failure.** Today three overlapping jobs mean a
   broken engine still gets fixed by one of the other two. After the merge, `qa_checks` RED or a
   fatal stage means the whole board is a day stale. Mitigated by basing the merged run on
   `run_close_refresh.sh` (zero fatal steps) and by the §10 backstop rung — **but do not skip
   both mitigations.**
3. **Options is not yet proven on TWS.** The health probe returning OK in 0.11 s is the same
   signal that was green throughout the wedge (`run_options.sh:157-165` documents exactly this
   trap). One session of green is not evidence. Keep 3 options rungs until
   `data/run_state/options_US_*.done` shows ~10 consecutive sessions, then drop to one.

**Two smaller risks worth naming:** (a) the merged 06:15 run must finish its *fetch* block before
08:00 SGT or it starts stamping live Asian bars as daily closes — at 70–90 min total and ~15 min
of fetches this has ~45 min of headroom, but it should be watched via `data/run_timings.tsv` once
that file exists; (b) `deploy_public.sh` publishes on every run and the wrangler OAuth token
expires silently (exit 0) — with one run/day instead of five, a silent publish failure now costs
a full day of public staleness instead of hours.

---

## 13. IMPLEMENTED 2026-09-05

Backup of every touched file: `backup_consolidation_20260905_103112/`.

**Result: 51 firings/day → 6, across 3 logical runs.**

| Run | Times (SGT) | Firings | Absorbed |
|---|---|---|---|
| Options | 23:35 Mon–Fri · 04:30 + 05:30 Tue–Sat | 3 | 10 ladder rungs + 7 picks kickstarts |
| Merged rebuild | 06:15 + 08:15 backstop, all 7 days | 2 | close 7 + nightly 1 + picks 7 + picksin 7 + india 7 = **29** |
| Gap | 21:00 Mon–Fri | 1 | 12 |

**Two deliberate departures from §7:**

1. **Added a 23:35 SGT in-session options rung.** §7's single 04:30 slot is 16:30 EDT —
   post-close for half the year. OI and 30-day IV are settled and unaffected, but wing edge,
   straddle edge, IV rank and the Strategy Board all read bid/ask **mids**, which are wide on a
   closed book. 23:35 = 11:35 EDT / 10:35 EST, in session in both regimes. 04:30 stays: it gets
   settled OI and lands ~1h45m before the rebuild so the publish carries a fresh chain.
2. **Took the §10 backstop rungs** (05:30 options, 08:15 close). Consolidation takes retry
   capacity to zero; each backstop exits in ~1.2s when the primary already wrote its marker.

**Scripts changed** (`run_close_refresh.sh` 157 → 212 lines):
- Absorbed the ten `run_all.sh`-only stages in `run_all.sh` order, each `|| echo WARN`:
  `fetch_world_cap` (after fundamentals, per its FX-block dependency), `macro_history --append`,
  `fetch_country_macro`, `fetch_commodities`, `fetch_crypto`, `fetch_short_interest` (before
  `engine_swing`), `ibd_history` (before `engine_ibd`), `export_model_outputs`, `engine_models`,
  `engine_paper`.
- Absorbed `engine_options_india` (from `run_india_morning.sh:50-52`) and both
  `engine_picks --market=US|IN` (before `build_home`), keeping the rc=4 notify banners.
- Added a bounded 45-min wait on `data/run_state/options.lock` so the rebuild cannot read a
  half-written chain. **Exercised for real during implementation** — a live `run_options.sh`
  (pid 70400) held the lock and the wait engaged correctly.
- `run_picks.sh`: the `launchctl kickstart` block is retired (comment kept explaining why).

**Verification performed:** `zsh -n` clean on both scripts; all 41 referenced pipeline stages
exist and `py_compile` clean; a full control-flow dry run with every stage stubbed exits 0 in
the correct order and reaches `mark_job_done`; launchd's own `launchctl print` confirms the new
calendar intervals (not merely the plist text).

**NOT done, deliberately:** no `FORCE_RUN=1` hand-run. Implementation finished 10:40 SGT with
Tokyo open and India about to open; this script's header (:7-19) is explicit that ~06:00–07:45
SGT is the only window with every tracked market closed, and a run now would stamp live Asian
bars as daily closes. **First real run is the scheduled 06:15.**

**Verify tomorrow from the LOG, never the plist** (§12 risk 1): the fire timestamps in
`data/cron_close.log` must read ~06:15 +08. Also confirm both picks lists populate and that the
fetch block finishes before 08:00 SGT.
