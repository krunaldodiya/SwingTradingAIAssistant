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

legacy_paper=${SWING_DAILY_PAPER:-0}
case "$legacy_paper" in
  0 | "") ;;
  *)
    echo "legacy_daily_paper_removed: SWING_DAILY_PAPER is retired" >&2
    exit 78
    ;;
esac

if [ "${SWING_DRY_RUN:-0}" = "1" ]; then
  echo "WOULD_PROJECT $STAMP"
  exit 0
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

# Issue #644: surface the latest *computed* forward-paper research-default
# ranking (NOVOL25_RETAIN vs BASELINE_R4) separately from the legacy
# premarket-brief (swing-growth-v3) watch without touching live/broker/GTT/order state.
(
  umask 077
  python3 - "$STORE/daily-scan" "$STORE/daily-scan/premarket/research-default-$STAMP.json" \
    "$LOG" "$STAMP" <<'PY'
import json
import sys
from datetime import date
from pathlib import Path

scan_dir = Path(sys.argv[1])
out_path = Path(sys.argv[2])
log_path = Path(sys.argv[3])
stamp = sys.argv[4]
target_date = date.fromisoformat(stamp)

latest_computed = None
latest_source = None
latest_session = None
for candidate in sorted(scan_dir.glob("research-default-*.json")):
    try:
        data = json.loads(candidate.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        continue
    if not (
        isinstance(data, dict)
        and data.get("status") == "COMPUTED"
        and isinstance(data.get("profiles"), dict)
    ):
        continue
    decision_session = data.get("decision_session")
    if not isinstance(decision_session, str):
        continue
    try:
        decision_date = date.fromisoformat(decision_session)
    except ValueError:
        continue
    if decision_date >= target_date:
        continue
    if latest_session is None or (decision_date, candidate.name) > (
        latest_session,
        latest_source or "",
    ):
        latest_computed = data
        latest_source = candidate.name
        latest_session = decision_date

if latest_computed is not None:
    payload = {
        **latest_computed,
        "for_session": stamp,
        "source_artifact": latest_source,
        "legacy_brief_profile": "swing-growth-v3",
    }
else:
    payload = {
        "schema": "research-default-profile@v1",
        "status": "NOT_COMPUTED",
        "reason": "no_computed_research_default_found",
        "for_session": stamp,
        "decision_session": None,
        "source_artifact": None,
        "default_research_profile": "GATE_RANK_NOVOL_PLUS_RETAIN",
        "default_research_profile_alias": "NOVOL25_RETAIN",
        "comparison_profile": "BASELINE_R4",
        "profile_order": ["GATE_RANK_NOVOL_PLUS_RETAIN", "BASELINE_R4"],
        "legacy_brief_profile": "swing-growth-v3",
        "research_only": True,
        "promotion": "owner_approved_research_default_2026_12_29",
        "historical_max_dd_25bps_pct": 26.07,
        "historical_max_dd_25bps_excess_pp": 1.07,
        "historical_max_dd_ceiling_pct": 25.0,
        "no_auto_execution": True,
        "breadth_policy": "DISPLAY_ONLY_NO_EXPOSURE_CAP",
        "breadth_parity": "EXACT_DISCREPANCY_DOCUMENTED",
        "entry_sha256": None,
        "profiles": None,
    }

out_path.write_text(
    json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
)
with log_path.open("a", encoding="utf-8") as fh:
    fh.write(json.dumps(payload, sort_keys=True, separators=(",", ":")) + "\n")
PY
)

case "$code" in
  0) ;;
  # A closed day is a successful decision, not a unit failure. The artifact
  # already records SKIPPED_NON_TRADING_DAY.
  4) exit 0 ;;
  *) exit "$code" ;;
esac

exit 0
