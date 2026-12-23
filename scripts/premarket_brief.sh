#!/usr/bin/env bash
# Projection-only pre-market runner owned by this repository.
#
# The timer fires at 08:30 IST on weekdays. The CLI decides whether the day is
# a trading day from the retained NSE calendar and writes an explicit
# SKIPPED_NON_TRADING_DAY or BLOCKED record when it cannot project.
#
# Environment overrides:
#   SWING_REPO, SWING_STORAGE_ROOT, SWING_RESEARCH_CONFIG_DIR,
#   SWING_DATE_OVERRIDE (YYYY-MM-DD, for tests/dry runs), SWING_DRY_RUN=1,
#   SWING_ENSURE_ENVIRONMENT=0 (skip the local environment/source preflight)
#   SWING_PREMARKET_LEASE_WAIT_SECONDS, SWING_PREMARKET_LEASE_POLL_SECONDS
#   SWING_PREMARKET_LEASE_STATE_COMMAND (lease probe: FREE or BUSY)
#   SWING_PREMARKET_LEASE_PYTHON (interpreter for the default lease probe)
#   SWING_DAILY_PAPER=1 (project the sealed daily ranking once the brief succeeds)
#   SWING_DAILY_PAPER=watchlist (research ranking only, never manages custody)
set -u
export SWING_SCAN_UNIVERSE=${SWING_SCAN_UNIVERSE:-nifty500}

REPO=${SWING_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
STORE=${SWING_STORAGE_ROOT:-$HOME/SwingTradingAIAssistantData}
CONFIG=${SWING_RESEARCH_CONFIG_DIR:-${SWING_DESKTOP_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/swing-research}}
STAMP=${SWING_DATE_OVERRIDE:-$(TZ=Asia/Kolkata date +%F)}
ENSURE_ENVIRONMENT=${SWING_ENSURE_ENVIRONMENT:-1}
umask 077
WATCHLIST="$CONFIG/watchlist.json"
MARKET_DATA="$REPO/.venv/bin/market-data"
LOG="$STORE/daily-scan/premarket/premarket.log"
LEASE_WAIT_SECONDS=${SWING_PREMARKET_LEASE_WAIT_SECONDS:-1800}
LEASE_POLL_SECONDS=${SWING_PREMARKET_LEASE_POLL_SECONDS:-30}
case "$LEASE_WAIT_SECONDS" in
  '' | *[!0-9]*) LEASE_WAIT_SECONDS=1800 ;;
esac
case "$LEASE_POLL_SECONDS" in
  '' | *[!0-9]*) LEASE_POLL_SECONDS=30 ;;
esac

if [ "${SWING_DRY_RUN:-0}" = "1" ]; then
  echo "WOULD_PROJECT $STAMP"
  exit 0
fi
paper_mode=${SWING_DAILY_PAPER:-0}
# Invalidate only the replaceable daily projection before a real retry.
# The primary job can fail before it ever reaches the paper worker.
if [ "$paper_mode" = watchlist ] || [ "$paper_mode" = 1 ]; then
  [[ "$STAMP" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || exit 78
  projection="$STORE/daily-scan/rank-first-morning-$STAMP.json"
  if [ -e "$STORE/daily-scan/rank-first-simulation-morning-$STAMP.json" ]; then
    bash "$REPO/scripts/daily_delivery_simulation.sh" "$STORE" "$STAMP" morning invalidate "$REPO" || exit 75
  fi
  if [ -e "$projection" ] || [ -L "$projection" ]; then
    [ ! -L "$STORE/daily-scan" ] || exit 75
    (
      umask 077
      blocked=$(mktemp "$STORE/daily-scan/.morning-$STAMP.XXXXXXXX") || exit 75
      trap 'rm -f -- "$blocked"' EXIT
      printf '%s\n' '{"status":"BLOCKED","research_only":true,"confirmed_paper_limits":[]}' > "$blocked" || exit 75
      mv -fT -- "$blocked" "$projection" || exit 75
    ) || exit 75
  fi
fi

# The pre-market projection is read-only, but it still imports reviewed source.
# Repair a moved environment and the safe source-permission regression before
# the CLI is invoked, so a checkout issue is named here instead of surfacing as
# a missing or unusable command.
if [ "$ENSURE_ENVIRONMENT" != "0" ]; then
  if [ ! -x "$REPO/scripts/ensure_local_environment.sh" ]; then
    echo "premarket_unavailable: local environment could not be prepared" >&2
    exit 78
  fi
  if ! "$REPO/scripts/ensure_local_environment.sh" --quiet; then
    echo "premarket_unavailable: local environment could not be prepared" >&2
    exit 78
  fi
fi
if [ ! -x "$MARKET_DATA" ]; then
  echo "premarket_unavailable: $MARKET_DATA" >&2
  exit 78
fi

mkdir -p "$STORE/daily-scan/premarket"
if [ -L "$STORE/daily-scan/premarket" ]; then
  echo "premarket_unavailable: premarket directory is a symlink" >&2
  exit 75
fi
chmod 700 "$STORE/daily-scan/premarket"

# A manual or scheduled scan can hold the storage-root lease at 08:30. The
# projection is read-only, so wait for the lease instead of losing the brief to
# a one-shot collision. The wait is bounded and logged; after the budget the CLI
# still runs once so the retained record names STORAGE_LEASE_BUSY explicitly.
lease_state() {
  if [ -n "${SWING_PREMARKET_LEASE_STATE_COMMAND:-}" ]; then
    bash -c "$SWING_PREMARKET_LEASE_STATE_COMMAND" 2> /dev/null || echo UNKNOWN
    return
  fi
  PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}" \
    "${SWING_PREMARKET_LEASE_PYTHON:-python3}" - "$STORE" <<'PY'
import os
import sys
from pathlib import Path

try:
    from swing_trading_ai_assistant.market_data.storage_root_lease import (
        LeaseOutcome,
        StorageRootLease,
    )
except Exception:  # noqa: BLE001 - an unavailable probe is not proof of a holder
    print("UNKNOWN")
    raise SystemExit(0)

root = Path(sys.argv[1])
try:
    if not os.path.lexists(root / ".ingestion.lock"):
        print("FREE")
    else:
        identity = StorageRootLease.admit_existing_private_identity(root)
        if identity is None:
            print("BUSY")
        else:
            result = StorageRootLease.try_acquire_existing_identity(root, identity)
            if result.outcome is LeaseOutcome.ACQUIRED and result.lease is not None:
                result.lease.close()
                print("FREE")
            else:
                print("BUSY")
except Exception:  # noqa: BLE001 - fail closed for a held or unsafe root
    print("BUSY")
PY
}

lease_busy() {
  # Only an explicit FREE proves that no capture holds the root.
  case "$(lease_state)" in
    FREE) return 1 ;;
    *) return 0 ;;
  esac
}

if lease_busy; then
  echo "$(date -Is) premarket: storage-root lease busy; waiting up to ${LEASE_WAIT_SECONDS}s" \
    >> "$LOG"
  lease_deadline=$(( $(date +%s) + LEASE_WAIT_SECONDS ))
  while lease_busy; do
    now=$(date +%s)
    if [ "$now" -ge "$lease_deadline" ]; then
      break
    fi
    sleep_for=$LEASE_POLL_SECONDS
    remaining=$(( lease_deadline - now ))
    [ "$sleep_for" -le "$remaining" ] || sleep_for=$remaining
    [ "$sleep_for" -gt 0 ] || sleep_for=1
    sleep "$sleep_for"
  done
  if lease_busy; then
    echo "$(date -Is) premarket: storage-root lease still busy after ${LEASE_WAIT_SECONDS}s; invoking brief for an explicit BLOCKED record" \
      >> "$LOG"
  else
    echo "$(date -Is) premarket: storage-root lease free; invoking brief" \
      >> "$LOG"
  fi
fi

ARGS=(premarket-brief --storage-root "$STORE" --for-session "$STAMP" --output json)
if [ -f "$WATCHLIST" ]; then
  ARGS+=(--watchlist-file "$WATCHLIST")
fi
if [ -n "${SWING_PORTFOLIO_HEAT_JSON:-}" ]; then
  ARGS+=(--portfolio-heat-json "$SWING_PORTFOLIO_HEAT_JSON")
fi

SWING_REQUIRE_STRATEGY=1 "$MARKET_DATA" "${ARGS[@]}" >> "$LOG" 2>&1
code=$?
case "$code" in
  0) ;;
  # A closed day is a successful decision, not a unit failure. The artifact
  # already records SKIPPED_NON_TRADING_DAY.
  4) exit 0 ;;
  *) exit "$code" ;;
esac

# Use only retained pre-open evidence. Missing custody cannot start a new account.
if [ "$paper_mode" = 1 ] || [ "$paper_mode" = watchlist ]; then
  [ "$SWING_SCAN_UNIVERSE" = nifty500 ] || exit 78
  command_name=--paper-morning
  seed="$STORE/paper-observations-v1/rank-first-daily/inception.json"
  if [ -e "$seed" ] || [ -L "$seed" ]; then
    if [ "$paper_mode" = watchlist ]; then
      echo "daily watchlist cannot project an active account" >&2
      exit 78
    fi
    command_name=--paper-confirm-no-orders
  elif [ "$paper_mode" = watchlist ] && [ ! -d "$(dirname "$seed")/ranked-watchlists" ]; then
    echo "daily watchlist unavailable for $STAMP: no prospective evening record yet" >> "$LOG"
    exit 0
  fi
  report=$(mktemp "$STORE/daily-scan/.morning-$STAMP.XXXXXXXX") || exit 75
  trap 'rm -f -- "$report"' EXIT
  PYTHONPATH="$REPO:$REPO/src" "$REPO/.venv/bin/python" -B \
    "$REPO/research/rotation_challenger/portfolio_research.py" \
    "$command_name" "$STORE" "$STAMP" > "$report" 2>> "$LOG"
  code=$?
  # A failed retry must not leave the old projection looking current.
  # The sealed research receipts remain independent and immutable.
  if [ "$code" -ne 0 ] || [ ! -s "$report" ]; then
    printf '%s\n' '{"status":"BLOCKED","research_only":true,"confirmed_paper_limits":[]}' > "$report" || exit 75
    mv -fT -- "$report" "$STORE/daily-scan/rank-first-morning-$STAMP.json" || exit 75
    echo "daily paper unavailable for $STAMP" >&2
    [ "$code" -ne 0 ] || exit 75
    exit "$code"
  fi
  mv -fT -- "$report" "$STORE/daily-scan/rank-first-morning-$STAMP.json" || exit 75
  if [ "$paper_mode" = watchlist ] && [ -d "$STORE/rank-first-delivery-simulation-v1" ]; then
    bash "$REPO/scripts/daily_delivery_simulation.sh" "$STORE" "$STAMP" morning project "$REPO" || exit 75
  fi
fi
exit 0
