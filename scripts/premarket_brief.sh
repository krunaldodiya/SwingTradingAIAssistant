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
set -u
export SWING_SCAN_UNIVERSE=${SWING_SCAN_UNIVERSE:-nifty500}
export SWING_DEFAULT_RESEARCH_PROFILE=${SWING_DEFAULT_RESEARCH_PROFILE:-GATE_RANK_NOVOL_PLUS_RETAIN}
export SWING_COMPARISON_PROFILE=${SWING_COMPARISON_PROFILE:-BASELINE_R4}

REPO=${SWING_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
STORE=${SWING_STORAGE_ROOT:-$HOME/SwingTradingAIAssistantData}
CONFIG=${SWING_RESEARCH_CONFIG_DIR:-${SWING_DESKTOP_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/swing-research}}
STAMP=${SWING_DATE_OVERRIDE:-$(TZ=Asia/Kolkata date +%F)}
ENSURE_ENVIRONMENT=${SWING_ENSURE_ENVIRONMENT:-1}
if ! [[ "$STAMP" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]]; then
  echo "invalid SWING_DATE_OVERRIDE" >&2
  exit 78
fi
CANONICAL_STAMP=$(date -d "$STAMP" +%F 2>/dev/null) || {
  echo "invalid SWING_DATE_OVERRIDE" >&2
  exit 78
}
if [ "$CANONICAL_STAMP" != "$STAMP" ]; then
  echo "invalid SWING_DATE_OVERRIDE" >&2
  exit 78
fi
umask 077
WATCHLIST="$CONFIG/watchlist.json"
MARKET_DATA="$REPO/.venv/bin/market-data"
LOG="$STORE/daily-scan/premarket/premarket.log"
FRESHNESS_OUT="$STORE/daily-scan/premarket/research-default-$STAMP.json"
FRESHNESS_STATE="$STORE/daily-scan/premarket/freshness-alert-state.json"
LEASE_WAIT_SECONDS=${SWING_PREMARKET_LEASE_WAIT_SECONDS:-1800}
LEASE_POLL_SECONDS=${SWING_PREMARKET_LEASE_POLL_SECONDS:-30}
case "$LEASE_WAIT_SECONDS" in
  '' | *[!0-9]*) LEASE_WAIT_SECONDS=1800 ;;
esac
case "$LEASE_POLL_SECONDS" in
  '' | *[!0-9]*) LEASE_POLL_SECONDS=30 ;;
esac

record_premarket_failure() {
  reason=$1
  if [ "${SWING_DRY_RUN:-0}" = "1" ]; then
    return 0
  fi
  if ! python3 "$REPO/scripts/research_default_freshness.py" failure \
      --view morning --storage-root "$STORE" --session "$STAMP" \
      --output "$FRESHNESS_OUT" --log "$LOG" --state "$FRESHNESS_STATE" \
      --reason "$reason" >/dev/null; then
    echo "freshness_failure_record_failed" >&2
  fi
  return 0
}

fail_premarket() {
  reason=$1
  code=$2
  record_premarket_failure "$reason"
  exit "$code"
}

legacy_paper=${SWING_DAILY_PAPER:-0}
case "$legacy_paper" in
  0 | "") ;;
  *)
    echo "legacy_daily_paper_removed: SWING_DAILY_PAPER is retired" >&2
    fail_premarket legacy_daily_paper_removed 78
    ;;
esac

if [ "${SWING_DRY_RUN:-0}" = "1" ]; then
  echo "WOULD_PROJECT $STAMP"
  exit 0
fi

# A failed retry must not leave an earlier same-date research-default output
# looking current. Dry runs preserve all retained artifacts.
if [ ! -L "$STORE/daily-scan" ] && [ ! -L "$STORE/daily-scan/premarket" ]; then
  rm -f -- "$FRESHNESS_OUT"
fi

# The pre-market projection is read-only, but it still imports reviewed source.
# Repair a moved environment and the safe source-permission regression before
# the CLI is invoked, so a checkout issue is named here instead of surfacing as
# a missing or unusable command.
if [ "$ENSURE_ENVIRONMENT" != "0" ]; then
  if [ ! -x "$REPO/scripts/ensure_local_environment.sh" ]; then
    echo "premarket_unavailable: local environment could not be prepared" >&2
    fail_premarket premarket_environment_missing 78
  fi
  if ! "$REPO/scripts/ensure_local_environment.sh" --quiet; then
    echo "premarket_unavailable: local environment could not be prepared" >&2
    fail_premarket premarket_environment_failed 78
  fi
fi
if [ ! -x "$MARKET_DATA" ]; then
  echo "premarket_unavailable: $MARKET_DATA" >&2
  fail_premarket premarket_cli_missing 78
fi

if [ -L "$STORE/daily-scan" ] || [ -L "$STORE/daily-scan/premarket" ]; then
  echo "premarket_unavailable: premarket directory is a symlink" >&2
  exit 75
fi
mkdir -p "$STORE/daily-scan/premarket"
if [ -L "$STORE/daily-scan/premarket" ]; then
  echo "premarket_unavailable: premarket directory is a symlink" >&2
  exit 75
fi
chmod 700 "$STORE/daily-scan/premarket"
for freshness_path in "$LOG" "$FRESHNESS_OUT" "$FRESHNESS_STATE" \
    "$STORE/daily-scan/premarket/freshness-alerts.log" \
    "$STORE/daily-scan/premarket/premarket-$STAMP.json"; do
  if [ -L "$freshness_path" ]; then
    echo "premarket_unavailable: freshness path is a symlink" >&2
    exit 75
  fi
done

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

# Issue #644/#667: surface the research-default ranking with explicit expected
# vs actual completed-session freshness and per-profile status. Missing or
# stale evidence is marked historical-only/unavailable and never replaced by a
# different profile, session, or legacy artifact.
(
  umask 077
  python3 "$REPO/scripts/research_default_freshness.py" morning \
    --storage-root "$STORE" \
    --for-session "$STAMP" \
    --output "$FRESHNESS_OUT" \
    --log "$LOG" \
    --state "$FRESHNESS_STATE" \
    --brief "$STORE/daily-scan/premarket/premarket-$STAMP.json" \
    --cli-exit "$code"
)
freshness_code=$?
if [ "$freshness_code" -ne 0 ]; then
  echo "freshness_error_exit=$freshness_code" >&2
fi

case "$code" in
  0) [ "$freshness_code" -eq 0 ] || exit "$freshness_code" ;;
  # A closed day is a successful decision, not a unit failure. The artifact
  # already records SKIPPED_NON_TRADING_DAY.
  4) [ "$freshness_code" -eq 0 ] || exit "$freshness_code" ;;
  *) exit "$code" ;;
esac

exit 0
