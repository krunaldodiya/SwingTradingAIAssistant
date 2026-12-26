#!/usr/bin/env bash
# Install (or reinstall) the repository-owned research scheduling units.
#
# The research schedule lives here, owned by this repository:
#   swing-calendar-preopen.timer retains NSE evidence at 08:15 IST
#   swing-premarket.timer      projects the prior completed session at 08:30 IST
#   swing-daily-scan.timer     runs capture + the after-close Nifty 500 research
#                              pass at 16:45 IST (research target 17:30 IST)
#   research-ledger-sync.timer mirrors the private ledger to Google Drive hourly
#   swing-data-backup.timer    daily incremental restic backup of the data root
#
# The separate 20:00 capture head-start unit has been removed; capture is the
# first stage of the 16:45 pass and is not a separate schedule.
#
# Usage:
#   scripts/install_research_schedule.sh            # install and enable all
#   scripts/install_research_schedule.sh --refresh  # atomically update units;
#                                                   # daemon-reload only, no enable/start
#   scripts/install_research_schedule.sh --status   # show current state
#   scripts/install_research_schedule.sh --uninstall
#   scripts/install_research_schedule.sh --check    # required units installed
#
# Environment overrides:
#   SWING_STORAGE_ROOT, SWING_RESEARCH_CONFIG_DIR, SWING_DOPPLER_PROJECT,
#   SWING_DOPPLER_CONFIG, SWING_BACKUP_DOPPLER_CONFIG, SWING_LEDGER_ROOT,
#   SWING_SYNC_LOG_DIR, SWING_RCLONE_BIN, SWING_OWNER_ATTESTATION
set -eu

REPO=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
UNIT_SRC="$REPO/scripts/systemd"
UNIT_DST="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
STORE=${SWING_STORAGE_ROOT:-$HOME/SwingTradingAIAssistantData}
RESEARCH_CONFIG=${SWING_RESEARCH_CONFIG_DIR:-${SWING_DESKTOP_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/swing-research}}
LEDGER=${SWING_LEDGER_ROOT:-$HOME/SwingTradingAIAgentLedgerVault}
LOGDIR=${SWING_SYNC_LOG_DIR:-$HOME/.local/state/rclone}
RCLONE=${SWING_RCLONE_BIN:-$(command -v rclone || true)}
PROJECT=${SWING_DOPPLER_PROJECT:-swing-trading}
CONFIG=${SWING_DOPPLER_CONFIG:-dev}
BACKUP_CONFIG=${SWING_BACKUP_DOPPLER_CONFIG:-dev_backup}
OWNER_ATTESTATION=${SWING_OWNER_ATTESTATION:-${XDG_CACHE_HOME:-$HOME/.cache}/swing-trading-ai-assistant/tmp/private/rotation4-owner-attestation.json}

CALENDAR_SERVICE=swing-calendar-preopen.service
CALENDAR_TIMER=swing-calendar-preopen.timer
PREMARKET_SERVICE=swing-premarket.service
PREMARKET_TIMER=swing-premarket.timer
SCAN_SERVICE=swing-daily-scan.service
SCAN_TIMER=swing-daily-scan.timer
SYNC_SERVICE=research-ledger-sync.service
SYNC_TIMER=research-ledger-sync.timer
BACKUP_SERVICE=swing-data-backup.service
BACKUP_TIMER=swing-data-backup.timer

status() {
  systemctl --user list-timers "$CALENDAR_TIMER" "$PREMARKET_TIMER" "$SCAN_TIMER" "$SYNC_TIMER" "$BACKUP_TIMER" --no-pager 2>/dev/null || true
}

require_rclone() {
  if [ -z "$RCLONE" ] || [ ! -f "$RCLONE" ] || [ ! -x "$RCLONE" ]; then
    echo "install_failed: rclone is not executable; set SWING_RCLONE_BIN" >&2
    exit 3
  fi
  case "$RCLONE" in
    /*) ;;
    *)
      echo "install_failed: rclone path must be absolute: $RCLONE" >&2
      exit 3
      ;;
  esac
  # The path is inserted into a systemd ExecStart and a sed expression. Reject
  # characters that would make the unit ambiguous or the substitution unsafe;
  # the owner can point SWING_RCLONE_BIN at a space-free absolute path instead.
  case "$RCLONE" in
    *[[:space:]]*|*'&'*|*'|'*|*'`'*|*'$'*|*'<'*|*'>'*|*'"'*|*"'"*|*'\'*)
      echo "install_failed: rclone path contains unsupported characters: $RCLONE" >&2
      exit 3
      ;;
  esac
}

require_owner_attestation() {
  case "$OWNER_ATTESTATION" in
    /*) ;;
    *)
      echo "install_failed: owner attestation path must be absolute" >&2
      exit 3
      ;;
  esac
  # Rendered into Environment= by the same sed pass as the unit paths. Require
  # a strict positive allowlist so shell/sed/systemd metacharacters or nested
  # placeholders cannot corrupt the unit.
  case "$OWNER_ATTESTATION" in
    *[!A-Za-z0-9._/-]*)
      echo "install_failed: owner attestation path contains unsupported characters" >&2
      exit 3
      ;;
  esac
  if ! python3 - "$REPO" "$OWNER_ATTESTATION" <<'PY'
import os
import sys

repo = os.path.realpath(sys.argv[1])
resolved = os.path.realpath(sys.argv[2])
if resolved == repo or resolved.startswith(repo + os.sep):
    raise SystemExit(1)
for candidate in (os.path.abspath(sys.argv[2]), os.path.realpath(sys.argv[2])):
    current = candidate
    while True:
        if os.path.lexists(os.path.join(current, ".git")):
            raise SystemExit(1)
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
raise SystemExit(0)
PY
  then
    echo "install_failed: owner attestation path must be outside the Git checkout" >&2
    exit 3
  fi
}

render() {
  sed -e "s|@REPO@|$REPO|g" \
      -e "s|@STORE@|$STORE|g" \
      -e "s|@RESEARCH_CONFIG@|$RESEARCH_CONFIG|g" \
      -e "s|@PROJECT@|$PROJECT|g" \
      -e "s|@CONFIG@|$CONFIG|g" \
      -e "s|@BACKUP_CONFIG@|$BACKUP_CONFIG|g" \
      -e "s|@LEDGER@|$LEDGER|g" \
      -e "s|@LOGDIR@|$LOGDIR|g" \
      -e "s|@RCLONE@|$RCLONE|g" \
      -e "s|@OWNER_ATTESTATION@|$OWNER_ATTESTATION|g" \
      "$1"
}

install_unit() {
  local unit=$1 tmp
  tmp=$(mktemp "$UNIT_DST/.$unit.XXXXXXXX") || {
    echo "install_failed: cannot stage unit $unit" >&2
    return 3
  }
  if ! render "$UNIT_SRC/$unit" > "$tmp" || ! chmod 644 "$tmp" || ! mv -fT -- "$tmp" "$UNIT_DST/$unit"; then
    rm -f -- "$tmp"
    echo "install_failed: cannot install unit $unit" >&2
    return 3
  fi
}

install_all_units() {
  local unit
  for unit in "$CALENDAR_SERVICE" "$CALENDAR_TIMER" "$PREMARKET_SERVICE" \
      "$PREMARKET_TIMER" "$SCAN_SERVICE" "$SCAN_TIMER" "$SYNC_SERVICE" \
      "$SYNC_TIMER" "$BACKUP_SERVICE" "$BACKUP_TIMER"; do
    install_unit "$unit" || return 3
  done
}

verify() {
  local failed=0
  for unit in "$CALENDAR_TIMER" "$PREMARKET_TIMER" "$SCAN_TIMER" "$SYNC_TIMER" "$BACKUP_TIMER"; do
    if systemctl --user is-enabled "$unit" >/dev/null 2>&1; then
      echo "enabled: $unit"
    else
      echo "MISSING: $unit" >&2
      failed=1
    fi
  done
  for unit in "$CALENDAR_SERVICE" "$CALENDAR_TIMER" "$PREMARKET_SERVICE" "$PREMARKET_TIMER" "$SCAN_SERVICE" \
      "$SCAN_TIMER" "$SYNC_SERVICE" "$SYNC_TIMER" "$BACKUP_SERVICE" \
      "$BACKUP_TIMER"; do
    if [ ! -f "$UNIT_DST/$unit" ]; then
      echo "MISSING: $unit" >&2
      failed=1
      continue
    fi
    echo "installed: $unit"
    # A moved checkout or changed storage root leaves the installed unit
    # pointing at an old absolute path. Report it instead of claiming success.
    if ! cmp -s <(render "$UNIT_SRC/$unit") "$UNIT_DST/$unit"; then
      echo "STALE: $unit (installed unit differs from this checkout; re-run scripts/install_research_schedule.sh)" >&2
      failed=1
    fi
  done
  return "$failed"
}

case "${1:-}" in
  --status)
    status
    exit 0
    ;;
  --check)
    require_rclone
    require_owner_attestation
    verify
    exit $?
    ;;
  --refresh)
    require_rclone
    require_owner_attestation
    mkdir -p "$UNIT_DST" "$LOGDIR"
    install_all_units || exit $?
    systemctl --user daemon-reload
    status
    exit 0
    ;;
  --uninstall)
    for unit in "$CALENDAR_TIMER" "$PREMARKET_TIMER" "$SCAN_TIMER" "$SYNC_TIMER" "$BACKUP_TIMER"; do
      systemctl --user disable --now "$unit" 2>/dev/null || true
    done
    rm -f "$UNIT_DST/$CALENDAR_TIMER" "$UNIT_DST/$CALENDAR_SERVICE"
    rm -f "$UNIT_DST/$PREMARKET_TIMER" "$UNIT_DST/$PREMARKET_SERVICE"
    rm -f "$UNIT_DST/$SCAN_TIMER" "$UNIT_DST/$SCAN_SERVICE"
    rm -f "$UNIT_DST/$SYNC_TIMER" "$UNIT_DST/$SYNC_SERVICE"
    rm -f "$UNIT_DST/$BACKUP_TIMER" "$UNIT_DST/$BACKUP_SERVICE"
    systemctl --user daemon-reload
    echo "removed the calendar, pre-market, daily scan, ledger sync and data backup units"
    exit 0
    ;;
  "")
    ;;
  *)
    echo "unknown option: $1" >&2
    exit 2
    ;;
esac

require_rclone
require_owner_attestation
mkdir -p "$UNIT_DST" "$LOGDIR"
"$REPO/scripts/ensure_local_environment.sh" --quiet || {
  echo "install_failed: the checkout-local Python environment could not be prepared" >&2
  exit 3
}
install_all_units || exit $?
systemctl --user daemon-reload
systemctl --user enable --now "$CALENDAR_TIMER"
systemctl --user enable --now "$PREMARKET_TIMER"
systemctl --user enable --now "$SCAN_TIMER"
systemctl --user enable --now "$SYNC_TIMER"
systemctl --user enable --now "$BACKUP_TIMER"
status
