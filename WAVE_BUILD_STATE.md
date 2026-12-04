# ROADMAP_2026H2 BUILD — state + resume protocol (started 2026-09-04)

Resume rule: read THIS file only; never replay a transcript. Full plan: `ROADMAP_2026H2.md`.
Lanes write `state/LANE_W<n>_<X>.md` (≤25 lines) and never edit `web/app.js` — the main session is
the sole writer of app.js and of this file.

**Owner mandate (2026-09-04, superseded same day):** "start building everything as per phases
mentioned in .md document. push it on local host only." → all six waves approved.

**SUPERSEDED 2026-09-04 ~15:20 SGT:** owner said "push all changes to markets.digantdc.com" — asked
first whether to publish given that a deploy ships the WHOLE `web/` tree including in-progress Wave 0/1
work, answered "hold", then reversed to push all. `.deploy-hold` was REMOVED and `deploy_public.sh` ran
clean: 104 files / 104 MB, 29 changed, live and verified on the custom domain (styles.css?v=173,
app.js?v=386, `.ctlg` tray CSS and `ctry-segright` both present, noindex intact).

**THE HOLD IS NOW OFF, so the nightly 22:30 run auto-publishes whatever the lanes land next.** Do NOT
recreate `.deploy-hold` on your own initiative — that was done once already on 2026-09-04 under the
old mandate and it is now the wrong default. Only the owner reinstates it.

Standing rules: TV + IBKR data only (no yfinance); no per-use-billed requests; cache-bust `?v=` in
web/index.html on every app.js / home.js / styles.css edit; snapshot app.js to state/snapshots/ and
check mtime before writing (concurrent sessions); long jobs detached with checkpoints.

## Wave 0 — Trust (§4A) · IN PROGRESS
- [x] W0-1 DONE 2026-09-04 [app.js, main] Country board weighting: `_wtAgg` carries rev/rev_prev/ni/ni_prev/ic/ebit
      sector totals; `countryAgg`/`ctryCombine` take a weight-basis map; `cov_pb`; `_roic` prefers
      Sum/Sum so the Capital terminal stops inheriting the bias; 5 false legend strings; weighted-vs-
      median gap column. Spec: COUNTRY_METRICS_AUDIT.md §6 A–F — all six applied.
      A: `_wtAgg` gained `D()` + exports den_op_margin/den_roic/den_rev_g/den_eps_g/den_ev_s. The
      denominators were ALREADY summed to compute V(); they were simply never exported, so the fix is
      an export plus a weight lookup, not new arithmetic. B: `CTRY_WEIGHT_BASIS` map wired into
      `countryAgg` (wk) and into `countryGridHtml` (wOf), so board and grid recombine identically.
      EV/S left CTRY_RATIO_KEYS — its numerator is EV, not cap, so cap-harmonic was never its Sum/Sum;
      arithmetic-on-revenue is exactly ΣEV/Σrev. C: `cov_pb` added and routed through CTRY_RATIO_COV.
      D: `_roic` prefers Sum/Sum V('roic') over the cap-weighted mean, so the DCF terminal, Exit ×,
      Req g, Hurdle, FDep and Burns stop inheriting the bias. E: 5 false "sector medians" strings
      rewritten to be true in both families. F: `typ` aggregate carried through countryAgg + new
      "Typ − Mkt" column on the Fundamentals face.
      SELF-REVIEW FIX (same day): the first cut computed the typical family on ONE mix and subtracted
      it from the market figure on whichever mix was showing, which would have folded the
      sector-composition effect into the very column that exists to exclude it. The typical family is
      now standardized twice — own weights and world company counts — and the gap reads the matching
      pair. Verified the two mixes now differ correctly: India reads 18.8× with a +16.1× gap on its own
      mix (a typical company near 35×, matching the audit's 33.4×) and 21.0× with +20.7× on the world
      mix. Previously both printed the same number, which was the tell.
      VERIFIED: (i) independent Python replication over 10,578 companies — the new estimator equals
      the pooled-companies truth to 0.000000000 across 45 market × metric checks, the old one is
      biased upward in 9/9 markets on op margin, ROIC, rev growth and EV/S; (ii) live in the browser —
      US Op Mgn 21.07 → 17.05 (audit predicted 20.2 → 17.0), Germany Rev G +0.33 → −2.60 (sign flip as
      predicted), Korea EPS G 312.91 → 219.28; (iii) Typ − Mkt renders: India +16.1× on an 18.8×
      market, US −0.6×, Korea +14.5× on 6.1×. Console clean, node --check passes, app.js?v=368.
- [x] W0-2 DONE (verified 2026-09-04, lane A) `norm_sym` NameError killing the SEC family. Root cause:
      fetch_valuation.py:446 `cik_map()` called `norm_sym`, renamed to `norm_us` in the multi-market
      refactor with this one call site missed — it fired BEFORE sec_block() ran, so the whole family
      went dark, and the 403 everyone chased was never the problem. Fix was already applied on disk
      (.bak_2026-09-01_prenormsym holds the broken version); lane A verified rather than re-fixed.
      PROOF on 15 US tickers off the warm cache: AAPL sbc_rev 3.09%, MSFT 4.25% + cod_eff 7.73%,
      META 10.16%, V cod_marg 1.88%; 11/15 sbc_rev and 10/15 cod_eff populate. cod_marg is null by
      design without a detected debt-raise jump. Interest coverage is not built anywhere yet (spec
      6.4 = future work, not a regression).
- [x] W0-3 DONE (verified 2026-09-04, lane B) Daily Picks gates — also already applied on disk
      (engine_picks.py mtime 09-03 18:08). Verified by running the screen read-only: swing gate off
      (use_score_gate=False, edge-lab verdict quoted at the site), oversold_reversal re-floored on
      mean(RS3,RS6) so its max goes 57.5 → ~100 against a 60 bar, require_setup=False resolves the
      score/setup contradiction, all 4 tags now fire. FUNNEL on today's US tape (pool 3,261):
      before 1,383 → 456 → 40 → 23 → 3 final; after 1,383 → 211 → 114 candidates. oversold_reversal
      0/149 → 57/149. Picks per day unchanged by design; they are now chosen from 114, not 3.
      picks_log.json md5-identical before and after (append-only log never touched).
- [x] W0-4 DONE 2026-09-04 [app.js, main] Honesty labels. Most of the SIGNALS_ASSESSMENT relabels had
      already been applied by earlier sessions (MA up10 descriptive + unshaded, swing score_up10/hold10
      honest, Highs&Lows CANDIDATE +6.2pp / CONFIRMED −11.3pp chips live, pennant INVERTED (OOS) chip
      live, gap Read tooltip carries the discovery-sample caveat). What was still outstanding and is
      now done: (a) `score_exp10` was the LAST "Backtested:" claim in app.js — rewritten as in-sample
      and its heat removed; app.js now contains zero occurrences of that word. (b) The Candlesticks
      columns were still heat-shaded despite the tab's own text saying no pattern beats its control —
      up10/up20/exp10/exp20/exp_r10 de-shaded and given the matched-control caveat. (c) NEW
      `picksTop()` renders the Daily Picks scoreboard that engine_picks has computed since day one and
      nothing ever displayed: 71 calls / 22 pick days, per-horizon n, beat-SPY rate, median alpha,
      range, verdict chips, `prov.` under 30 calls, and every rate carries its own two-standard-error
      band — ALL FIVE horizons come out greyed (inside the band), which is exactly the platform's own
      regime finding. (d) NEW `ibdCohortVerdict()` states the IBD shortfall in words instead of
      leaving four negative cells for the reader to notice: bases now read "trailed SPY at EVERY
      horizon — median alpha −0.8% at W1 deepening to −2.7%, 38.3%-40.6% beating the index", with an
      explicit note that 1 of 4 horizons clears two standard errors. Computed from the data, so it
      reverses if the cohort turns. Verified live on all three faces; styles appended; app.js?v=371.
- [x] W0-5 DONE 2026-09-04 (lane C). QA GATE: run_all.sh and run_close_refresh.sh now gate
      deploy_public.sh on qa_checks.py's REAL exit code — a RED skips the publish and warns while the
      script continues, so localhost still gets the fresh data. Lane C found an earlier `--no-fail`
      wiring from the same day that was advisory only and never blocked anything; replaced, and the
      control flow proved with a fake-qa/fake-deploy harness. qa_checks currently returns RED 13
      (options staleness + the SEC dual-class gap), i.e. the gate would correctly hold a publish now.
      RETRY: new `common.fetch_with_retry` (4 attempts, 2s/8s/30s + jitter; retries DNS/timeout/5xx/429,
      fails fast on a real 4xx) wired into fetch_indices.py and gdp.py, jitter added to the existing
      loop in fetch_us_universe.py. Proven with a gaierror-injection test plus one live 5-row scan.
      PENDING (deliberate): the one-time `--accept-baseline` re-seed waits for a clean nightly.
- [x] W0-6 DONE 2026-09-04 (lane D). ROOT CAUSE, not just a cut: `BROAD_LISTS` in
      engine_options_ibkr.py — the set that separates real index membership from whole-tape listings —
      predates the Canada/Singapore (08-23) and Europe (08-30) expansions, so 15 new `*_Listed` keys
      leaked through as if they were index constituents. That is the whole bug.
      4,594 names / 21 markets → 492 (439 US + 53 non-US protected by the watchlist), an 89% cut:
      292 clear a $400M/day floor (`OPT_UNIVERSE_MIN_VAL`, which lands on OPTIONS_ASSESSMENT's own
      "~300 real candidates"), plus 146 watchlist adds (including ADTN, a live position) and 54 with
      proven chain history. India untouched (separate NSE engine).
      COVERAGE CHECK: 100% of the 127 names with confirmed chain history are retained. 62.5% of
      iv_history's 621 names are — expected, because that file carries IBKR's weaker model IV rather
      than proof of a chain, and the near-misses sit just under the floor rather than being junk.
      RUNTIME: the US chain walk drops 620 → 439 names, about 10 minutes of wall clock and 31 minutes
      of serial-equivalent per full attempt. Widen without a code change via `IBKR_OPT_UNIVERSE=wide`
      or `IBKR_OPT_MIN_VAL=<$>`. Verified entirely from local files; no Gateway connection attempted.

## WAVE 0 COMPLETE 2026-09-04 — all six items done, verified, and held to localhost.

## Wave 1 — Foundation · IN PROGRESS
- [x] W1-5 SHAREABLE VIEWS DONE 2026-09-04 [app.js]. The hash carried only a tab, so a filtered board
      could not be bookmarked or sent — benchmark gap #3, and the one every rival sells as a
      saved-screen tier. A view is now `#tab?sector=Japan&val=200000000`: non-default filters plus a
      deliberately chosen sort, defaults omitted so a clean board still gives a clean `#swing`, and
      unknown keys ignored so old links survive a filter rename. New 🔗 Link button copies the current
      view (clipboard API with a select-and-copy fallback for non-secure contexts).
      DELIBERATELY EXCLUDED: the ★ watchlist and ＋ shortlist — both are personal and live in
      localStorage, and putting them in a URL would leak a position list into wherever it is pasted.
      A link restores the VIEW, never the book.
      BUG FOUND AND FIXED IN TESTING: several filters are <select>s whose options are built from the
      tab's own JSON, so at boot the control is empty, syncFilterInputs reads that emptiness back into
      state, and a URL's sector was silently dropped — while free-text search survived, which made the
      bug look like a success. The boot query is now parked in `state.pendingView` and re-applied when
      the data lands, then cleared so it cannot fight the reader's later clicks. Verified: a shared
      link restores state AND the DOM controls, tab round-trips keep the view, a clean tab gives a
      clean hash. (Note: on Markets the "sector" control is repurposed as a region filter — an invalid
      value from an old link degrades to unset rather than erroring, which is the intended behaviour.)
- [x] W1-1 GIT DONE 2026-09-04. `git init` + first commit `f5cb5a0`: 265 files, 4.7MB, code and docs
      only. LOCAL ONLY, no remote configured by design. .gitignore excludes ~1.4GB of generated
      parquet/JSON, the paper book, the three append-only track-record logs, and `pipeline/env.sh`
      (an `env.sh.example` replaces it). TRAP FOUND AND FIXED WHILE WRITING IT: gitignore has no
      trailing-comment syntax, so `pipeline/env.sh   # carries SEC_CONTACT` was read as a literal
      pattern and the real file staged anyway — the leak check caught it; comments now own their
      lines and the check is part of the procedure. The owner's email was also redacted out of
      ASSESSMENT_STATE.md and PUBLIC_DEPLOY.md BEFORE the first commit, so history is remote-safe
      from the start rather than needing the kind of force-push scrub the model repos went through.
      Wave 0's app.js diff is preserved for review at `state/WAVE0_app_js.diff` (20 hunks, +226/−25).
- [x] W1-2 TESTS DONE 2026-09-04 (lane E) — the platform's first automated tests, 62 days in.
      24 tests, 6 files, 0.035s, fully offline (no network, no parquet, no Gateway). pytest is not
      installed on this machine, so they are unittest.TestCase classes — `python3 -m unittest discover
      -s tests -p "test_*.py"` — and pytest would collect them unmodified if it ever is.
      Each file locks down ONE real incident from this repo's history rather than chasing coverage:
      Sum/Sum aggregation, terminal-value reinvestment, the GBX pence and KRW scale traps, sector×
      market percentile pooling, scoreboard scoring, and today's gitignore trailing-comment trap.
      They import the REAL pipeline functions where the logic lives in Python; Sum/Sum is the one
      exception, tested as a pure-Python equivalent because that arithmetic lives in app.js.
      EVERY TEST WAS PROVEN TO BITE: the original defect was reintroduced by monkeypatch (never by
      editing pipeline source), the test confirmed failing, then reverted and confirmed passing.
      The sharpest: feeding the real `scoreboard()` an unelapsed horizon as 0.0 instead of None moved
      n from 2 to 3 and the hit rate from 50.0% to 33.3% — the blank-versus-zero regression that would
      quietly invent a track record. Verified independently by the main session: 24/24 pass.
- [x] W1-4 PAYLOAD — MEASURED, AND THE ROADMAP ITEM WAS PARTLY A GHOST. The "197MB payload" came from
      the SIZE OF THE DIRECTORY; every tab is already lazy-loaded, and Cloudflare serves the published
      site Brotli-compressed (mrm_models.json leaves it at 174KB, not the 791KB it occupies on disk).
      What was real: `serve_local.py` sent everything uncompressed, so every payload measurement taken
      on localhost overstated the true cost ~5x and would have sent the next audit chasing the same
      ghost. Gzip added to the local server (text types only, 1KB floor, never 500s a page — any
      failure falls through to the normal handler). Boot payload 1.69MB → 868KB WITH app.js counted,
      which it was not before; app.js 1.4MB → 460KB on the wire, mrm_models 810KB → 179KB.
      Verified: Home, Markets (416 rows), Picks and IBD all render, console clean.
      STILL OPEN and genuinely worth doing: 1.18MB of Model-Hub JSON (mrm_models + models) is fetched
      at BOOT, on Home, because model picks become virtual watchlists in every tab's picker. A slim
      boot file (ids, names, pick symbols only) with the full corpus left lazy would cut first paint
      by roughly half again. Needs a change in the sibling model-risk-platform generator, so it is
      queued rather than done here.
- [x] W1-3 RUNTIME — INSTRUMENTED, not yet time-boxed, and deliberately so. The 09-03 nightly ran 197
      minutes and failed, and NOTHING in run_all.sh timed anything, so a budget now would be a guess.
      Every one of the 38 pipeline stages is wrapped in a `step` function that appends
      utc/stage/seconds/rc to `data/run_timings.tsv`, flags any stage over STEP_BUDGET (600s default)
      as it happens, and prints the eight slowest stages at the end of the run. The market-calendar
      guard and the QA gate are deliberately NOT wrapped — they are conditionals, not stages.
      NOT DONE ON PURPOSE: killing a slow stage. Several writers here are not atomic, and a
      half-written envelope is worse than a long night. Once a few nights of timings exist the real
      offender can be time-boxed on evidence, which is how everything else on this platform is decided.
      Verified: `zsh -n` clean, and the wrapper tested in isolation — a fast stage logs silently, a slow
      one warns, a failing one returns its code so the caller's `|| echo WARN` still decides, and
      `set -e` stays armed. First real timings arrive with tonight's run.
- [ ] W1-3b partial publish (publish what is fresh, mark the rest stale) — needs the timings first
- [x] W1-6 GATEWAY WATCHDOG DONE 2026-09-04 (lane G built, main session wired). `nc -z` only answered
      "is anything listening", which cannot separate the two failure modes — and they need OPPOSITE
      remedies. DOWN: the process is not running, start it. WEDGED: it IS running, every health probe
      says OK, and contract lookups hang forever with no 1102 recovery; only a FULL owner restart
      clears it, and the engine's old "re-authenticate" advice is simply wrong for it and has sent
      past sessions chasing a fix that does nothing. `pipeline/gateway_watch.py` probes the socket,
      then tries one bounded operation with a hard-kill backstop, and classifies OK / DOWN / WEDGED /
      UNKNOWN with evidence, the right remedy, an exit code and `data/gateway_status.json`.
      Read-only: it never restarts or re-authenticates anything.
      ALL FOUR STATES VERIFIED: DOWN for real against the live refused port; OK/WEDGED/UNKNOWN against
      wire-accurate stub servers; and the hard-kill path isolated by forcing a 3600-second hang, which
      still returned WEDGED in 1.01s. Lane G found and fixed 3 real bugs while testing it.
      WIRED by the main session into run_options.sh, replacing the bare `nc -z`, so a failed rung now
      names the correct remedy in its alert instead of the generic one. Live run today: DOWN, exit 2,
      "Gateway is not running — start IB Gateway".
- [x] W1-8 CIK DUAL-CLASS COLLISION DONE (verified 2026-09-04, lane G). The map was keyed by CIK, so a
      company with several listed tickers kept only ONE — 1,452 of 8,005 CIKs (18.1%). US universe
      resolution 2,965/3,647 (81.3%) → 3,598 (98.7%), 633 tickers flipped, 0 regressions. JPM, GOOGL,
      GOOG and BRK-B were not merely wrong before, they were entirely unresolved; sbc_rev now
      populates for all of them (JPM 1.98%, GOOGL/GOOG 6.19%).
- [ ] W1-7 app.js split — DEFERRED ON PURPOSE, and it is a scheduling decision not a technical one.
      Other sessions edit this same 1.4MB file with no locking; a wholesale split would turn every
      in-flight edit elsewhere into a conflict. Now that git exists the safe path is one tab at a
      time, committed individually, at a moment when nothing else is working in the file.

## Wave 2 — Act
- [x] W2-1 ALERTING BUILT 2026-09-04 (lane F), NOT SWITCHED ON. `pipeline/alerts.py` generalises
      build_home.py's own sets/diff into `entered_since()`, so a rule fires on a CROSSING and never on
      a condition that is merely still true — the difference between an alert and a daily nag.
      7 declarative rules: gap-down reversal on a followed name (the one measured-positive gap band),
      Highs&Lows CANDIDATE snapback and CONFIRMED ATH-low avoid, value buy-ready crossing, 10Y/CPI
      threshold moves, QA freshness (C4) and any other QA red — C4 excluded from the second so one
      root cause cannot double-fire. Liquidity-gated at $50M/day like every tab.
      NOTHING IS TRANSMITTED. Only file / stdout / macos (local osascript) are reachable; telegram,
      ntfy and email are inert stubs containing no networking code and always raise. Verified: the
      real data/alerts_state.json and data/alerts.jsonl were never created.
      Dry run on today's tape, cold start: 68 fired — 42 value buy-ready, 12 CPI moves, 7 QA red,
      6 freshness, 1 snapback (HDFCBANK). Idempotency proven in the scratchpad: a second commit run
      against the same state fired 0.
      OWNER DECISIONS BEFORE IT CAN RUN: pick a channel (ROADMAP §9 item 5); decide where `--commit`
      is called from; and sanity-check the CPI bar — 12 of 20 markets crossed 0.30pp today, which is
      probably too loose for something meant to be worth reading.
- [ ] W2-2 live-book lens — UNBLOCKED 2026-09-04 11:58 SGT: owner restarted the Gateway. The new
      watchdog confirms OK in 0.24s (socket, connect, and a real qualifyContracts(NVDA) returning
      conId 4815747), which also completes its live verification — DOWN and OK are now both proven
      against the real Gateway rather than a stub. Not yet built.

## Wave 4 — Models
- [x] W4-2 REALIZED-VOL FORECASTER (M-019) DONE 2026-09-04 (lane H). Beats the naive trailing-20-day
      RV the platform implicitly assumes today, at all three horizons, on 306 symbols (300 liquid US
      names + 6 indices), walk-forward 2021-2026, date-clustered Diebold-Mariano with Newey-West and
      the Harvey-Leybourne-Newbold small-sample correction, Benjamini-Hochberg across variants:
        5d   EWMA   QLIKE 0.867x naive   p < 1e-15
        21d  HAR-RV QLIKE 0.745x naive   p < 1e-15
        63d  HAR-RV QLIKE 0.635x naive   p = 2.2e-8
      HONEST CAVEAT THE LANE SURFACED RATHER THAN BURIED: MSE flips the ranking at every horizon
      against QLIKE, traced to a handful of erratic names whose vol spikes pin RV at the 300 cap and
      which HAR's log-space mean reversion undershoots harder than EWMA. A tail effect on a few names,
      not a broad flaw — but it is why the card says fit WITH CONDITIONS.
      GARCH(1,1) skipped: `arch` is not installed and hand-rolling an optimiser badly would be worse
      than not having it.
      Outputs: pipeline/model_rv.py, data/rv_forecast.parquet (759,618 rows, 3 models × 306 symbols),
      models/M-019-rv-forecaster/{MODEL_CARD.json, DEVELOPMENT.md, VALIDATION.md}. Card key set
      verified identical to the existing M-002 card, and the MRM registry auto-discovers it by glob
      (`sp500-dashboard/models/*/MODEL_CARD.json`), so no wiring is needed for it to reach Model Hub.
      DELIBERATELY NOT DEPLOYED: status `validated-not-deployed`. Wiring EWMA/HAR into VRP and wing
      pricing is a real upgrade over the naive assumption, but the platform's own rule wants a
      monitoring plan (none exists) and one independent replication first. Owner's call.

## Wave 5 — Breadth (products first, markets later)
- [x] W5-1 CRYPTO + COMMODITIES DONE 2026-09-04 (lane I data, main session UI). Two new faces on the
      Macro tab — 🛢 Commodities and ₿ Crypto — so the tab now carries five.
      COMMODITIES: 11 benchmark futures with the column no retail screen shows, TERM STRUCTURE.
      Crude oil is in backwardation paying +46.8%/yr to hold; natural gas is in contango charging
      −46.9%/yr. That spread IS the point: it is usually the larger half of a held commodity's return,
      and it explains how a sideways chart still bleeds a holder. 2 of 11 in backwardation today.
      CRYPTO: 150 coins deduplicated from 2,270 exchange pairs, cap-weighted composite ($2.72T of a
      $2.77T universe), BTC dominance 58.6%. Framed as a RISK GAUGE, not a trading surface — there is
      no crypto sleeve in the allocation.
      THREE REAL BUGS LANE I FOUND AND FIXED rather than shipped: naive quote-suffix stripping mangled
      41 of the top 250 symbols (BNB → "BN", Tether → "USD", Polkadot → "DO"); the futures scanner's
      `expiration` field is BROKEN, returning the Unix epoch on every dated contract of every root, so
      front-month identification uses open interest instead; and cfd/scan returns two rows named
      SILVER, one real and one unrelated at $114, so the cross-check keys on (exchange, name).
      Cross-checks against TVC spot: gold 1.07%, silver 1.00%, crude 0.15% — all inside the 2% gate.
      UI notes: both faces ship a fixed change ladder from the scanner, so like Gauges they carry no
      horizon selector. The commodities feed nests its curve under `term`, which sorts as an object —
      the two displayed scalars are flattened at load instead. Both wired into the nightly.
      REGISTERED WITH THE QA SUITE as a new `snap` family: both are snapshots of markets that do not
      close the way an equity market does (crypto never shuts, the futures board is a delayed intraday
      read), so neither is held to the session-coherence check against settled closes, but both get the
      envelope contract, null-rate drift and uniqueness — which is where a broken scanner field or a
      mangled dedupe would actually surface. Registering them caught a configuration error of mine
      immediately: the uniqueness check keys on the profile's `sym` field, not the first element of
      `uniq`, so commodities read 10 duplicates on a key of None until `sym="root"` was set. QA is back
      to 13 RED, every one of them the options family waiting on the down Gateway.

- [x] W4-7 SHARED INFERENCE + RETURN ATTRIBUTION DONE 2026-09-04 (lane K).
      `pipeline/inference.py` — the module every scoreboard and base-rate table on this platform should
      have been using. Cluster-robust proportion and mean intervals (clustering on DATE, because the
      forward windows overlap across thousands of names on the same days), the naive interval carried
      alongside with the inflation factor and Kish effective-n, bootstrap median/difference intervals,
      Benjamini-Hochberg, and a `verdict_vs_base` helper answering the question the UI actually asks.
      32/32 doctests, each hand-verified. THE PROOF IS THE COVERAGE SIMULATION (3,000 replications):
      as same-day correlation is injected, naive-interval coverage COLLAPSES from 95% to 43% while the
      clustered interval holds 94-95% throughout — at tau=0.15, clustered 94.6% against naive 59.9%,
      an inflation of 2.32x. That is why the candle audit's six "passing" patterns did not survive.
      FIRST ADOPTION (main session, same day): engine_picks now computes the Daily Picks alpha-hit-rate
      interval through `inference.prop_ci`, clustered on the PICK DATE, and ships it in picks.json;
      app.js renders that instead of the naive binomial band I had written this morning, which assumed
      exactly the independence the data lacks. Nine call sites remain, listed in state/LANE_W4_K.md.
      AND AN HONEST WRINKLE THIS SURFACED: the clustered interval came out NARROWER than the textbook
      one at four of five horizons (W4 inflation 0.508x on FOUR distinct pick dates). That is not a
      finding, it is what a cluster-robust estimator does when it has far too few clusters — the usual
      bar is 30-50 and this scoreboard has 4 to 19. Publishing it would have advertised precision the
      sample cannot support. engine_picks therefore applies a conservative rule: below 30 clusters it
      shows the WIDER of the two intervals and records which basis it used, and the tab's hover says
      so in words. Every band still spans 50%, so the verdict is unchanged — no horizon is
      distinguishable from chance — but now for a defensible reason rather than an accidental one.
      `pipeline/engine_attribution.py` → web/data/attribution.json: market + sector + residual split of
      1M/3M returns for 10,067 of 10,986 names across 20 markets. Circularity avoided TWICE and both
      documented — temporally (one beta per name fitted on 252 sessions ending 63 sessions before the
      attributed window) and compositionally (leave-one-out cap-weighted composites, so no name is ever
      regressed against itself). The identity holds exactly. Residual dominates everywhere: the extreme
      movers are >85% idiosyncratic (1168.HK +1398.6% total, +1405.1% of it residual), which is the
      column the momentum tables could never provide.

## Wave 3 — Point-in-time
- [x] W3-1 DCF FORWARD VALIDATION DONE 2026-09-04 (lane L) — the top-priority item in the whole
      backlog, the one CAPITAL_IMPROVEMENTS_SPEC called the gate on everything else on that face, and
      the question nobody had ever answered: does the reverse-DCF ranking predict forward returns?
      **VERDICT: NOT PROVEN.** Zero of 624 pre-registered cells (8 metrics × 13 groups × 2 horizons ×
      {full, train, test}) clear Benjamini-Hochberg at q=0.10, in the full sample or the decisive
      fy2021-24 test half. Best test-half |t| was 1.52 (Req g); Hurdle and ROIC−WACC came out
      wrong-signed but insignificant.
      THREE THINGS THAT MAKE THIS CREDIBLE RATHER THAN JUST DISCOURAGING:
      (1) the naive trailing-P/E baseline fails IDENTICALLY (t=1.14), so the DCF is not losing to a
          simpler screen — nothing in this family worked;
      (2) a random-number PLACEBO column scored t=1.23, indistinguishable from the real metrics, and
          contributed 6 of the 20 nominally-significant full-sample "hits" before BH zeroed every one
          of them. That is the multiplicity correction visibly earning its keep;
      (3) the look-ahead exposure that does exist (one current beta across 8 years, 2026-vintage
          restated fundamentals) pushes toward FLATTERING the engine, so the null cannot be an
          artefact of hidden pessimism — the truth is at least this null, not less.
      HONEST LIMIT, stated by the lane not extracted from it: this is an UNDERPOWERED null, not proof
      of zero effect. The design has 8 independent annual windows, 4 in the test half, and most DCF
      point estimates are correctly signed with 62-100% hit rates — just far too imprecise to clear a
      corrected bar. Route B, the genuine prospective test on valuation_history.parquet, reads out
      around 2026-11-22 and is the test that can actually settle it.
      ACTION TAKEN (main session): the spec PRE-REGISTERED the decision rule — anything short of a
      significant, correctly-signed test-half result demotes the column to descriptive-only — so all
      six Capital columns (ROIC−WACC, Exit ×, Re-rate, Req g, Hurdle, Perp g) now carry that demotion
      in their tooltips, verified rendering on the constituent table. This is applying a rule the
      owner already agreed to, not a new judgement, and it is reversible in one commit if Route B
      comes back positive. Nothing was deleted: the columns still show what the price is asking for,
      they simply no longer imply a forecast of return.
      Files: pipeline/study_dcf_forward.py (study only, wired into nothing), DCF_FORWARD_VALIDATION.md.

## Waves 3–4 remainder — queued (see ROADMAP_2026H2.md §8)
1 Foundation (git, app.js split, pytest, runtime budget, payload diet, URL state, Gateway watchdog)
2 Act (alerting, live-book lens) · 3 Point-in-time data (PIT panels, time machine, forward validation)
4 Models (crash-odds, RV forecaster, regime, attribution) · 5 Breadth (AU/China A/Saudi, crypto, commodities)

## Note on commit hygiene (2026-09-04)
The main session commits with `git add -A`, so a lane's in-progress files land in whatever commit is
open at that moment — `pipeline/inference.py` was swept into the commit titled "Wave 5: Commodities and
Crypto faces", which does not mention it. Harmless here (one repo, one committer, nothing lost) but the
message no longer describes its own diff. Better practice for the rest of this build: stage explicit
paths, or commit immediately after each lane reports rather than on a timer.

## Regression sweep (main session, 2026-09-04, app.js?v=375)
All 23 tabs painted with no console errors after every Wave 0/1 app.js change: Home 83 rows,
Moving Averages 400, Swing 496, Volume 399, Options 499, Strategy Board 400, Markets 416, Model Hub 29,
IBD 89/71, Picks 76 (scoreboard strip present), Macro/FX/Countries all live. The ★ My Lists tab paints
empty, correctly — the personal watchlist lives in this browser's localStorage and is empty here.

## Localhost refresh (2026-09-04, owner: "IBKR gateway is live … push it on local host")
- Gateway verified OK by pipeline/gateway_watch.py. Options ladder started detached with FORCE_RUN=1
  at 11:59 SGT — the US session is CLOSED (NY 23:59), so this is an out-of-session capture taken to
  give the owner something current to review; tonight's scheduled 21:35 SGT rung runs in-session and
  supersedes it. First run against the new 492-name universe; IV backfill covered 439 symbols.
- `.deploy-hold` STAYS SET. "Push it on local host" means refresh localhost:8799, not publish.
- RESULT: PARTIAL, and it produced an unplanned LIVE TEST OF THE WATCHDOG. The run refreshed
  iv_history (312,967 → 334,064 rows, now current to 2026-09-03) and banked 249 fresh chains into
  data/chain_history/2026-09-04/. Then, mid-run, the Gateway LOST ITS UPLINK — healthy at 11:59
  (watchdog OK, NVDA qualified in 0.04s), wedged by 12:46. The engine aborted and, correctly, kept
  the previous options.json rather than writing a partial one, so the options family stays at 08-31.
  gateway_watch.py then classified the live wedge exactly as designed: "WEDGED … owner must fully
  restart the Gateway — re-auth will not clear a wedge", exit 3, in 3.01s. All four states are now
  proven and THREE of them against the real Gateway rather than a stub.
- FIXED WHILE HERE: `engine_options_ibkr.py` carried the wrong remedy in FOUR abort messages, all
  telling the reader to re-authenticate. That advice is what the platform's own diagnosis says does
  nothing for a wedge, and it cost several sessions of chasing. All four now say to fully restart and
  point at gateway_watch.py. Zero occurrences of the old advice remain.
- OWNER ACTION: a FULL Gateway restart (not re-auth) is needed to finish the options refresh. Tonight's
  21:35 SGT ladder will pick it up on its own once the Gateway is healthy.
- LOCALHOST REBUILT 2026-09-04 ~13:00 SGT: export_model_outputs (4/4 ok) → engine_models → Model Hub
  now carries 31 entries INCLUDING M-019 and M-020, both visible on the tab; build_home rewrote
  home.json (89KB, as_of 2026-09-04). QA re-run: 13 RED / 11 AMBER / 13 OK — every RED still the
  options family, which is expected until the Gateway is restarted. Browser sweep: all 25 tabs paint,
  console clean, both new Macro faces live (commodities 11 rows, crypto 150).

## Overnight 2026-09-04 → 09-05: the instrumentation paid for itself twice

**1. The nightly's cost is ONE STAGE — but NOT for the reason I first assumed.** First instrumented run: `fetch_valuation` took 21,789s of a
22,261s run — **97.9% of the entire nightly**. Every other stage combined is 472 seconds. Not the SEC
frames (the log says "cache hit, 96 calls saved"), not retries (7 in the whole run, ~3 minutes). The
prime suspect WAS yesterday's SEC repair — the theory being that work which used to bail early on the
`norm_sym` NameError now runs on 3,598 resolved tickers instead of 2,965.
**THAT THEORY IS WRONG, and the profiling lane disproved it four ways.** cProfile on the real US frame
with the real post-fix CIK map puts the whole `derive()` step at 4.34s, scaling LINEARLY (5x rows →
5.42s); `cost_of_debt_q`, the exact function the fix feeds, does not even reach the top 25 by cumulative
time. This morning's post-fix run_close_refresh wrote the same 10,621 names / 8.08MB in 249.1s — 87x
faster at identical scale. Nine other runs bracket the incident, before AND after the fix, at 70-307s.
And `pmset -g log` shows no sleep/wake in the stall window, ruling out the laptop dozing.
So it is ONE outlier run, matching this project's own pre-existing 120 / 197 / 485-minute nightlies —
an environmental network stall, not a regression and not a code bottleneck.
**ROOT MECHANISM AND THE FIX (main session):** `urlopen(..., timeout=T)` does NOT bound name
resolution. The timeout governs connect and read on a socket that already exists, while
`socket.getaddrinfo` runs first and can block indefinitely inside the C resolver;
`socket.setdefaulttimeout` does not cover it either. That is how a DNS stall walks past every timeout
the caller believes it set, and it fits the "nodename nor servname provided" errors already in these
logs. New `common.with_deadline(fn, seconds)` runs the call on a daemon thread and abandons it on the
WALL CLOCK, which is the only bound that holds; the stuck thread is abandoned rather than joined,
because a thread wedged in the resolver cannot be interrupted from outside. Applied to
fetch_valuation's TradingView per-market scan (120s) and its SEC frames call (90s), inside the existing
retry ladders so a stall now costs one bounded attempt instead of a night. Tested: fast calls return,
real exceptions propagate unchanged rather than becoming timeouts, a 60s hang is abandoned in 2.0s
against a 2s budget, and a live scan('Singapore') still returns its 253 rows in 0.4s.

**2. The Gateway watchdog worked in production, overnight, unattended.** Eleven in-session rungs fired
between 23:30 and 05:20 SGT — the ladder's scheduling is NOT broken, contrary to the standing
"0/169 successes" note — and every one aborted on the new gate with:
  `GATEWAY WEDGED … owner must fully restart the Gateway — re-auth will not clear a wedge`
The Gateway had wedged at ~12:46 on 09-04 and stayed wedged all night. The gate prevented eleven
futile runs, left the good options.json untouched, wrote the verdict and remedy into the log and the
status JSON, and escalated a Notification Center banner ("N US sessions with no options refresh").
Before yesterday this would have been eleven silent multi-hour timeout harvests with the wrong
remedy printed at the end of each.
CONCLUSION for the "options ladder: 0 successes" problem: the ladder fires correctly. What was
missing was a fast, correct verdict on WHY it could not proceed, and that now exists.

**3. Owner restarted the Gateway 2026-09-05 ~09:45 SGT** — watchdog OK in 0.02s. A forced
out-of-session refresh is running; tonight's 21:30 SGT in-session ladder is the real one.

## The first complete instrumented nightly (2026-09-04 → 09-05)
27 stages, 33,431s = 9.29h. Two stages are 90.6% of it:
    21,789s  65.2%  fetch_valuation   (the DNS stall — now bounded three ways)
     8,497s  25.4%  fetch_world_cap   (STRUCTURAL, and it will recur every night)
     1,295s   3.9%  engine_ma
       445s   1.3%  fetch_fundamentals
       ...     rest under 1% each
Take the stall out and the run is 194 minutes — which is exactly the historical "197m", so the
TYPICAL nightly is ~3.2h and a quarter of it is world cap.
- [x] WORLD CAP GATED TO WEEKLY (main session). It paginates ~50 global pages plus 20 per-market
      calls over 29,955 companies, so the 2.4h is structural, not a blip. What it buys moves
      fractions of a percent — $173.19T on 09-02 against $174.1T on 09-05, +0.5% in three days, which
      is what the script's own comment already claimed. Two columns on one board do not justify 2.4h
      a night at that refresh rate. It now runs when world_cap.json is missing or ≥7 days old
      (WORLD_CAP_MAX_AGE_D), with WORLD_CAP_FORCE=1 to override. A skip leaves yesterday's file in
      place, exactly like the failure path every consumer already tolerates. Gate logic tested both
      ways. EXPECTED EFFECT: the typical nightly drops from ~194 to ~52 minutes, inside the roadmap's
      90-minute target, on six nights in seven.
- [x] STALL GUARDS, three layers now: per CALL (common.with_deadline, this session), per MARKET (300s)
      and per STAGE (1800s) — the latter two written in a parallel session on top of the first and
      committed here. Worst case for that stage falls from unbounded to ~30 minutes.
- NEXT CANDIDATE if more is needed: engine_ma at 1,295s (3.9%).

## Findings
- 2026-09-04 DEPLOY-HOLD INCIDENT, unresolved root cause. Lane C found `.deploy-hold` missing mid-session
  and recreated it. I did NOT knowingly delete it and cannot confirm the cause: `git rm --cached` does
  not touch the working tree, and no `git clean` was run in this session, so lane C's git-init theory
  is plausible but unproven; a concurrent peer session is equally possible. VERIFIED CONSEQUENCE: none.
  markets.digantdc.com still serves app.js?v=366 with ZERO occurrences of any Wave 0 code, no deploy is
  logged in any cron log today, and the wrangler cache is untouched since 08-29. The hold is back in
  place and deploy_public.sh honours it (checked). Treat the hold as losable: re-verify it exists
  before ending any session, and re-check the live version rather than trusting the file.
- 2026-09-04 NEW BUG (lane A, out of W0 scope, spawned as its own task): `cik_map()` keys its dict by
  CIK, so a company with several listed tickers (dual class, preferred) silently keeps only ONE —
  1,452 of 8,005 CIKs (18%) are affected, which is why JPM / GOOGL / BRK-B read 0% on the SEC family
  even after the norm_sym repair. Queue for Wave 1.
- 2026-09-04 Nightly failure (197m) ROOT CAUSE: transient DNS loss mid-run — `socket.gaierror [Errno 8]
  nodename nor servname` hit fetch_us_universe, the World Bank series and 6 Nifty constituent pulls.
  NOT a code bug; the defect is that one blip fails the whole run (no retry). IBKR Gateway was also
  down (ECONNREFUSED :4001 — process not running, distinct from the wedged-Gateway signature), which
  is why the options family is stale since 08-31.
