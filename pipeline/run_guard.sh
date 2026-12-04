#!/bin/zsh
# run_guard.sh — shared guards for the launchd wrappers. Source it, don't run it.
#
# WHY (2026-08-12/13). The Mac sleeps with the lid closed. macOS dark-wakes for a
# couple of seconds every so often; launchd notices a missed scheduled job and
# starts it inside that window, before the network stack is up, then the machine
# goes back to sleep. Two real failures came out of that:
#
#   12:04 SGT  fetch_today_tv.py died on its FIRST request with
#              socket.gaierror: nodename nor servname provided  (DNS not up)
#   11:00 SGT  wrangler could not reach dash.cloudflare.com to refresh its OAuth
#              token and reported it as "set a CLOUDFLARE_API_TOKEN", which reads
#              like a credentials problem and is not one
#
# Neither job was broken. They were started too early. These helpers let a wrapper
# wait for the network instead of dying on it, and notify once when a day is lost.

# net_ready <host...> — true when every host answers over TLS. Tests DNS,
# routing and TLS in one go, which is what the jobs actually need; a ping would
# pass on a captive-portal Wi-Fi that resolves nothing.
net_ready() {
  local h
  for h in "$@"; do
    /usr/bin/curl -s --head --max-time 6 "https://$h" >/dev/null 2>&1 || return 1
  done
  return 0
}

# net_wait <max_seconds> <host...> — poll until the network answers. Returns 1 if
# it never does, so the caller can skip cleanly rather than fail loudly.
net_wait() {
  local max=$1; shift
  local waited=0
  net_ready "$@" && return 0
  echo "net_wait: no network yet — waiting up to ${max}s for $*"
  while (( waited < max )); do
    sleep 15
    waited=$((waited + 15))
    if net_ready "$@"; then
      echo "net_wait: network came up after ${waited}s"
      return 0
    fi
  done
  echo "net_wait: still no network after ${waited}s — giving up this attempt"
  return 1
}

# notify_once <key> <title> <message> — one Notification Center banner per key.
# The retry ladder fires up to seven times; a lost day should say so once, not
# seven times. The key is normally <job>_<market>_<date>.
notify_once() {
  local key="$1" title="$2" msg="$3"
  local stamp="${GUARD_STATE:-$DIR/data/run_state}/notified_${key}"
  [[ -f "$stamp" ]] && return 0
  mkdir -p "$(dirname "$stamp")"
  date '+%Y-%m-%d %H:%M:%S' > "$stamp"
  /usr/bin/osascript \
    -e 'on run {t, m}' \
    -e 'display notification m with title t sound name "Basso"' \
    -e 'end run' \
    "$title" "$msg" >/dev/null 2>&1 || true
  # Phone push over ntfy (owner's choice 2026-09-25, cockpit/notify.py). Best
  # effort and backgrounded: it can never block or fail the job. NOTIFY=off mutes it.
  if [[ "${NOTIFY:-on}" != "off" && -x "$DIR/bin/cockpit" ]]; then
    ( "$DIR/bin/cockpit" notify send --title "$title" --msg "$msg" --priority high \
        --tags warning --key "guard_${key}" --dedupe 720 >/dev/null 2>&1 & ) || true
  fi
}

# job_done_today <key> / mark_job_done <key> <note> — the idempotency marker the
# retry rungs read. The long pipelines need this for a second reason: launchd
# will not start a second copy of a label that is already running, but it DOES
# start one the moment the running copy exits if a scheduled slot passed while it
# worked. Without the marker, a 190-minute India run that finished at 15:09 would
# be started all over again by its own 13:00 rung.
job_done_today() { [[ -f "${GUARD_STATE:-$DIR/data/run_state}/${1}_$(date +%F).done" ]]; }

mark_job_done() {
  local dir="${GUARD_STATE:-$DIR/data/run_state}"
  mkdir -p "$dir"
  echo "$(date '+%Y-%m-%d %H:%M:%S') ${2:-done}" > "$dir/${1}_$(date +%F).done"
}

# keep_awake_while_running — hold an idle-sleep assertion for THIS process only,
# released the moment it exits. Deliberately NOT a standing "never sleep" setting:
# it just stops a dark-wake window closing halfway through a job that is already
# running. Only worth using on the SHORT jobs; a 3-hour pipeline holding this open
# would keep the machine awake all afternoon, which is not wanted.
keep_awake_while_running() {
  /usr/bin/caffeinate -i -w $$ &
}
