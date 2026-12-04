# PLATFORM_BACKEND_STATE — gap analysis, token-saving kit, Claude-independent backend

Resume here. Read this file only; lanes report in `state/LANE_P*.md` (≤40 lines each). Never replay a transcript.
Plan (approved 2026-09-25): `~/.claude/plans/1-compare-the-best-gentle-yeti.md` — read a section only when a step needs it.

## Publish rule for this engagement (owner, 2026-09-25)
Localhost first. Nothing from this engagement reaches markets.digantdc.com until the owner says "publish".
Scheduled data publishing continues as before; this engagement never sets `.deploy-hold`.
Site-facing changes wait behind flags defaulting to today's behaviour (or a staging worktree at localhost:8797),
listed in `state/APPROVALS.md`. Token kit + backend infra (no public-site effect) go live on the Mac directly.

## Owner decisions
Step-by-step rebuild · stay on this Mac, hardened · ntfy alerts · handbook in docs/ + localhost page ·
11 unused finance plugins off for this folder only · app.js per-tab split in a quiet window (M8).

## Milestones
| M | Status | Notes |
|---|---|---|
| M0 kickoff | DONE 2026-09-25 | B-1: .env/atlas/state runtime files git-ignored + 2 new tests (6/6 pass); duckdb 1.5.5 + pytest 9.1.1 installed; `.env` holds NTFY_TOPIC (never print it into repo files); `cockpit/notify.py` + `bin/cockpit` live; test push accepted |
| M1 safety net + alarm off Mac + alerts on | MOSTLY DONE 2026-09-25 | ntfy wired into run_guard notify_once (all ladders), options watchdog notify (restarted), gateway_watch state changes; close+gap publish STRICT + push on failure; engine_picks set -e crash fixed; alerts.py ntfy sink (paper-only symbols dropped) wired into close tail, baseline of 84 recorded; `cockpit deploy verify` (live = local, app.js v432). Dead-man Worker code+tests in ops/deadman-worker (deploy waits for CF token). DEFERRED: yfinance import gating (peers editing engine_macro) → M7; size guard + stale-in-sessions → health (M3) |
| M2 token kit | MOSTLY DONE 2026-09-25 | MEMORY.md 20.9K→9.9K; guard hook; 11 plugins off in Trading View/.claude/settings.local.json (verify in a fresh session; fallback skillOverrides); project CLAUDE.md; skill cockpit-platform; 3 agents; CLI where/schema/atlas/status/brief/logs/verify/tokens/tvscan. T2 DONE: docs/findings.jsonl (32) + docs/glossary.toml (41) → `facts`, `gloss` (commit ba70a35) |
| M3 backend core (runner, ledger, warehouse, health, CI, partial publish) | DONE except B4 2026-09-25 | pipeline.toml (13 groups, ${ROOT} placeholders) + runner + ledger (67 tests, dry-run only so far); warehouse q/sym/tables; health + localhost:8799/health + /handbook route (serve_local.py hooked, web server restarted); 35 JSON contracts; CI workflow; commit 5f3926f pushed. OPEN: B4 partial publish (approval item) |
| M4 launchd cutover | TODO | |
| M5 handbook | TODO | |
| M6 report (starts with M1) | DONE 2026-09-25 | docs/ENHANCEMENTS_2026-09.md (578 lines; 15 platforms + 09-01 set; top 5: portfolio/risk lens, attribution, time machine, options history, earnings ledger); Signal Lab unblocked now that the warehouse (B5) exists |
| M7 doctor, shared clients, kit registration, soak | TODO | |
| M8 app.js split (quiet window) | TODO | needs owner to commit/close peers' web WIP first |

## Owner steps
- [x] IB Gateway restarted (2026-09-25)
- [ ] Subscribe to the ntfy topic (value in `.env`, NTFY_TOPIC)
- [ ] Cloudflare API token (Pages:Edit + Workers Scripts:Edit) → `.env` as CLOUDFLARE_API_TOKEN
- [ ] Battery → prevent automatic sleeping on power adapter; `sudo pmset repeat wakeorpoweron MTWRFSU 04:25:00`

## Rules that bite
- 16 peer sessions edit this repo; shared files (run/deploy/build scripts, qa_checks.py, alerts.py, app.js) get
  snapshot + md5 check + anchored edits, main session only. app.js untouched before M8.
- Never commit peers' work: commit own files by path. Never write local paths or the ntfy topic into tracked files.

## Next action (fresh sessions — read only this file + the named lane reports)
1. M4 cutover (one group at a time, gap first): read state/LANE_P3BA.md; install the health plist template
   (ops/launchd/, needs __REPO__ handling in the rebuild kit's install_launchd.sh); point launchd at `bin/cockpit run <group>`
   with fallback to the legacy script; watch 1–3 runs via `bin/cockpit brief`. Apply the run_options.sh exit-code contract
   (lines listed in LANE_P3BA.md) before the options group moves.
2. M5 handbook: docs/handbook/00–11 (plan section "Handbook (D4)"); generated chapters from atlas/ + pipeline.toml +
   docs/glossary.toml; served at localhost:8799/handbook/ (route already live).
3. B4 partial publish behind PARTIAL_PUBLISH (approval item → state/APPROVALS.md).
4. M7: doctor/bootstrap, yfinance import gating, shared clients, rebuild-kit registration (COMPONENTS, ops/launchd).
5. M8 app.js split — only after the owner commits/closes peers' web WIP; baseline `bin/cockpit verify --json` first
   (current findings: home console 404, countries/msectors blank during the Macro rebuild, ibd/company 0 rows).
Owner-facing report: docs/ENHANCEMENTS_2026-09.md. Peer `.deploy-hold` (Macro-insights) is not ours.
