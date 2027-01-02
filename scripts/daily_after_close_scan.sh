#!/usr/bin/env bash
# Daily after-close equity scan and retained G09 diary page.
#
# Owned by this repository. The script, its systemd units and its installer all
# live here; diary pages are written under the private evidence store, never to
# an ad-hoc home directory. Install the scheduling timer with
# scripts/install_research_schedule.sh.
#
# It guards weekends, intraday hours, NSE closures, and duplicate same-day pages.
# It runs the provider capture preflight before any scan or research, waits for
# an active capture instead of duplicating it, and lets a complete receipt let
# the scan reuse the captured terminal session. The single timer starts at
# 16:45 IST; the research target is 17:30 IST.
# Environment overrides:
#   SWING_REPO, SWING_STORAGE_ROOT, SWING_LOG_DIR, DOPPLER_BIN
#   SWING_DOPPLER_PROJECT, SWING_DOPPLER_CONFIG (explicit Doppler scope)
#   SWING_DATE_OVERRIDE (YYYY-MM-DD, for tests/dry runs)
#   SWING_DRY_RUN=1 (print the decision, do not scan)
#   SWING_ALLOW_OVERWRITE=1 (allow a second page for the same date)
#   SWING_CAPTURE_COMMAND, SWING_CAPTURE_SERVICE (capture preflight target)
#   SWING_CAPTURE_SERVICE_STATE_COMMAND (ActiveState command for tests)
#   SWING_CAPTURE_SERVICE_STATUS (explicit executable override, exit 0 = busy)
#   SWING_CAPTURE_LEASE_STATE_COMMAND (storage lease probe: FREE or BUSY)
#   SWING_CAPTURE_LEASE_PYTHON (interpreter for the default lease probe)
#   SWING_CAPTURE_PREFLIGHT_BUDGET, SWING_CAPTURE_POLL_SECONDS
#   SWING_CAPTURE_TIMEOUT, SWING_CAPTURE_KILL_AFTER
#   SWING_BSE_IDENTITY=1 (supplemental public BSE reference after the pass)
#   SWING_ROTATION4_REVIEW=1 (scheduled read-only owner-attested Rotation-4 review)
#   SWING_OWNER_ATTESTATION (owner-private owner-attestation path)
#   SWING_ROTATION4_LEDGER (default $STORE/rotation4-readiness/ledger.json)
#   SWING_ROTATION4_ADMIT_RECOVERED_REFERENCE=1 (explicit opt-in)
#   SWING_ROTATION4_RANKING_TIMEOUT, SWING_ROTATION4_REVIEW_TIMEOUT
set -u

REPO=${SWING_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
STORE=${SWING_STORAGE_ROOT:-$HOME/SwingTradingAIAssistantData}
LOG=${SWING_LOG_DIR:-$STORE/daily-scan}
while [ "$LOG" != "/" ] && [ "${LOG%/}" != "$LOG" ]; do LOG=${LOG%/}; done
# Resolve Doppler without assuming a user-local install path. DOPPLER_BIN still
# wins for an explicit override or a test stub.
DOPPLER=${DOPPLER_BIN:-$(command -v doppler || true)}
[ -n "$DOPPLER" ] || DOPPLER=$HOME/.local/bin/doppler
DOPPLER_PROJECT_NAME=${SWING_DOPPLER_PROJECT:-swing-trading}
DOPPLER_CONFIG_NAME=${SWING_DOPPLER_CONFIG:-dev}
STAMP=${SWING_DATE_OVERRIDE:-$(date +%F)}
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
DRY_RUN=${SWING_DRY_RUN:-0}
SCAN_PROVIDER=${SWING_SCAN_PROVIDER:-nse-bhavcopy}
export SWING_SCAN_UNIVERSE=${SWING_SCAN_UNIVERSE:-nifty500}
export SWING_DEFAULT_RESEARCH_PROFILE=${SWING_DEFAULT_RESEARCH_PROFILE:-GATE_RANK_NOVOL_PLUS_RETAIN}
export SWING_COMPARISON_PROFILE=${SWING_COMPARISON_PROFILE:-BASELINE_R4}
RESEARCH_TARGET_IST=${SWING_RESEARCH_TARGET_IST:-17:30}
# Repair a checkout-local environment that was copied or moved. Set to 0 only
# for tests that must not touch the invoking environment.
ENSURE_ENVIRONMENT=${SWING_ENSURE_ENVIRONMENT:-1}

# Provider credentials come from Doppler under an explicit project/config scope,
# so no global Doppler configuration is required or mutated by this repository.
run_with_secrets() {
  "$DOPPLER" run --project "$DOPPLER_PROJECT_NAME" --config "$DOPPLER_CONFIG_NAME" -- "$@"
}

ensure_private_log_directory() {
  python3 - "$LOG" <<'PY'
import os
import stat
import sys

raw = sys.argv[1]
if not raw.startswith("/") or raw.endswith("/") or "//" in raw:
    raise SystemExit(1)
parts = raw.split("/")[1:]
if not parts or any(part in {"", ".", ".."} for part in parts):
    raise SystemExit(1)
current = ""
info = None
for index, part in enumerate(parts):
    current += "/" + part
    try:
        info = os.lstat(current)
    except FileNotFoundError:
        if index == len(parts) - 1:
            try:
                os.mkdir(current, 0o700)
            except OSError:
                raise SystemExit(1)
            info = os.lstat(current)
        else:
            raise SystemExit(1)
    except OSError:
        raise SystemExit(1)
    if stat.S_ISLNK(info.st_mode):
        raise SystemExit(1)
    if index < len(parts) - 1 and not stat.S_ISDIR(info.st_mode):
        raise SystemExit(1)
if (
    info is None
    or not stat.S_ISDIR(info.st_mode)
    or info.st_uid != os.getuid()
    or info.st_mode & 0o022
):
    raise SystemExit(1)
raise SystemExit(0)
PY
}

private_review_paths() {
  python3 - "$@" <<'PY'
import os
import sys

repo = os.path.realpath(sys.argv[1])
for raw in sys.argv[2:]:
    if not raw or not os.path.isabs(raw):
        raise SystemExit(1)
    for candidate in (os.path.abspath(raw), os.path.realpath(raw)):
        if candidate == repo or candidate.startswith(repo + os.sep):
            raise SystemExit(1)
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
}

FRESHNESS_OUT="$LOG/research-default-$STAMP.json"
FRESHNESS_EVIDENCE="$LOG/research-default-evidence-$STAMP.json"
FRESHNESS_STATE="$LOG/freshness-alert-state.json"
FRESHNESS_SCAN_LOG="$LOG/scan-$STAMP.err"

clear_daily_freshness() {
  rm -f -- "$FRESHNESS_OUT" "$FRESHNESS_EVIDENCE"
}

record_daily_freshness_failure() {
  reason=$1
  if [ "$DRY_RUN" = "1" ]; then
    return 0
  fi
  if ! python3 "$REPO/scripts/research_default_freshness.py" failure \
      --view after-close --storage-root "$STORE" --session "$STAMP" \
      --output "$FRESHNESS_OUT" --log-dir "$LOG" --log "$FRESHNESS_SCAN_LOG" \
      --state "$FRESHNESS_STATE" --evidence-output "$FRESHNESS_EVIDENCE" \
      --report "$LOG/report-$STAMP.md" \
      --reason "$reason" >/dev/null; then
    echo "freshness_failure_record_failed" >&2
  fi
  return 0
}

fail_daily() {
  reason=$1
  code=$2
  record_daily_freshness_failure "$reason"
  exit "$code"
}

rotation4_config_error=""
rotation4_private_error=""
rotation4_deferred_reason=""
rotation4_deferred_code=0
rotation4_seal_watchlist_digest=""
rotation4_seal_receipt_digest=""
defer_rotation4_failure() {
  if [ -z "$rotation4_deferred_reason" ]; then
    rotation4_deferred_reason=$1
    rotation4_deferred_code=$2
  fi
  return 0
}

rotation4_review=${SWING_ROTATION4_REVIEW:-0}
rotation4_ledger=${SWING_ROTATION4_LEDGER:-$STORE/rotation4-readiness/ledger.json}
if [ "$rotation4_review" = "1" ]; then
  if ! ensure_private_log_directory; then
    echo "rotation4_review_unavailable: unsafe_log_directory" >&2
    exit 75
  fi
else
  if ! ensure_private_log_directory; then
    echo "daily_log_directory_unsafe" >&2
    exit 75
  fi
fi
SHADOW_LEDGER=${SWING_SHADOW_LEDGER:-$LOG/forward-paper-shadow.jsonl}
CANONICAL_RANKING="$STORE/paper-observations-v1/rank-first-daily/ranked-watchlists/paper-rank-first-$STAMP.json"
for freshness_path in "$LOG" "$FRESHNESS_OUT" "$FRESHNESS_EVIDENCE" \
    "$FRESHNESS_STATE" "$LOG/freshness-alerts.log" \
    "$LOG/skipped.log" "$LOG/scan-$STAMP.json" "$LOG/scan-$STAMP.err" \
    "$LOG/research-default-$STAMP.err" "$LOG/research-default-shadow-$STAMP.json" \
    "$LOG/report-$STAMP.md" "$LOG/report-$STAMP.err" \
    "$LOG/environment-$STAMP.log" \
    "$LOG/universe-refresh-$STAMP.log" "$LOG/universe-refresh-$STAMP.err" \
    "$LOG/capture-preflight-$STAMP.log" "$LOG/capture-$STAMP.json" \
    "$LOG/breadth-$STAMP.json" "$LOG/breadth-$STAMP.err" \
    "$LOG/benchmark-freshness-$STAMP.json" "$LOG/benchmark-freshness-$STAMP.err" \
    "$LOG/paper-tracking-$STAMP.json" "$LOG/paper-tracking-$STAMP.err" \
    "$LOG/analysis-$STAMP.json" "$LOG/analysis-$STAMP.err" \
    "$LOG/lifecycle-$STAMP.json" "$LOG/lifecycle-$STAMP.err" \
    "$LOG/strategy-$STAMP.err" "$LOG/research-$STAMP.json" "$LOG/research-$STAMP.err" \
    "$LOG/staged-paper-$STAMP.json" "$LOG/staged-paper-$STAMP.err" \
    "$LOG/ledger-$STAMP.log" "$LOG/ledger-sync-$STAMP.log" "$LOG/coverage-$STAMP.log" \
    "$LOG/rotation4-ranking-$STAMP.err" "$LOG/rotation4-review-$STAMP.err" \
    "$LOG/rotation4-ranking-$STAMP.json" "$LOG/rotation4-review-$STAMP.json" \
    "$SHADOW_LEDGER" "$SHADOW_LEDGER.lock"; do
  if [ -L "$freshness_path" ]; then
    echo "daily_freshness_unsafe_path" >&2
    exit 75
  fi
done
if ! python3 - "$SHADOW_LEDGER" <<'PY'
import os
import stat
import sys

raw = sys.argv[1]
if not raw.startswith("/") or raw.endswith("/") or "//" in raw:
    raise SystemExit(1)
parts = raw.split("/")[1:]
if not parts or any(part in {"", ".", ".."} for part in parts):
    raise SystemExit(1)
current = ""
for part in parts[:-1]:
    current += "/" + part
    try:
        info = os.lstat(current)
    except FileNotFoundError:
        break
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISDIR(info.st_mode):
        raise SystemExit(1)
for target in (raw, raw + ".lock"):
    try:
        info = os.lstat(target)
    except FileNotFoundError:
        continue
    if stat.S_ISLNK(info.st_mode) or not stat.S_ISREG(info.st_mode):
        raise SystemExit(1)
raise SystemExit(0)
PY
then
  echo "daily_shadow_ledger_unsafe_path" >&2
  exit 75
fi

legacy_paper=${SWING_DAILY_PAPER:-0}
case "$legacy_paper" in
  0 | "") ;;
  *)
    if [ "$rotation4_review" = "1" ] && [ "$DRY_RUN" != "1" ]; then
      rm -f -- "$LOG/rotation4-ranking-$STAMP.json" "$LOG/rotation4-review-$STAMP.json"
      clear_daily_freshness
    fi
    if [ "$rotation4_review" = "1" ] && [ "$DRY_RUN" = "1" ]; then
      echo "legacy_daily_paper_removed: SWING_DAILY_PAPER is retired; use SWING_ROTATION4_REVIEW=1" >&2
    else
      echo "$(date -Is) legacy_daily_paper_removed: SWING_DAILY_PAPER is retired; use SWING_ROTATION4_REVIEW=1" \
        >> "$LOG/scan-$STAMP.err"
      echo "legacy daily paper is retired" >&2
    fi
    fail_daily legacy_daily_paper_removed 78
    ;;
esac

if [ "$rotation4_review" = "1" ]; then
  rotation4_config_error=""
  rotation4_private_error=""
  if [ "$SWING_SCAN_UNIVERSE" != nifty500 ] || [ "$SCAN_PROVIDER" != nse-bhavcopy ]; then
    rotation4_config_error=universe_provider
  elif [ -z "${SWING_OWNER_ATTESTATION:-}" ]; then
    rotation4_private_error=owner_attestation_missing
  elif ! private_review_paths "$REPO" "$SWING_OWNER_ATTESTATION" "$rotation4_ledger"; then
    rotation4_private_error=unsafe_private_path
  fi
  if [ -n "$rotation4_config_error" ]; then
    if [ "$DRY_RUN" = "1" ]; then
      echo "rotation4_review_unavailable: $rotation4_config_error" >&2
      exit 78
    fi
    # A failed attempt must not leave an earlier successful pointer current.
    rm -f -- "$LOG/rotation4-ranking-$STAMP.json" "$LOG/rotation4-review-$STAMP.json"
    clear_daily_freshness
    echo "$(date -Is) rotation4_review_unavailable: $rotation4_config_error" >> "$LOG/scan-$STAMP.err"
    fail_daily rotation4_config_invalid 78
  fi
  if [ -n "$rotation4_private_error" ]; then
    if [ "$DRY_RUN" = "1" ]; then
      echo "rotation4_review_unavailable: $rotation4_private_error" >&2
      exit 78
    fi
    echo "$(date -Is) rotation4_review_unavailable: $rotation4_private_error" >> "$LOG/scan-$STAMP.err"
    defer_rotation4_failure rotation4_config_invalid 78
  fi
  if [ "$DRY_RUN" != "1" ]; then
    rm -f -- "$LOG/rotation4-ranking-$STAMP.json" "$LOG/rotation4-review-$STAMP.json"
    clear_daily_freshness
  fi
else
  case "$SWING_SCAN_UNIVERSE" in
    nifty500 | nifty200) ;;
    *)
      echo "unknown scan universe" >&2
      [ "$DRY_RUN" = "1" ] || clear_daily_freshness
      fail_daily daily_unknown_scan_universe 2
      ;;
  esac
fi

dow=$(date -d "$STAMP" +%u)
hour=$(TZ=Asia/Kolkata date +%-H)
minute=$(TZ=Asia/Kolkata date +%-M)
if [ "$dow" -ge 6 ]; then
  if [ "$DRY_RUN" != "1" ] && [ -n "$rotation4_private_error" ]; then
    fail_daily rotation4_config_invalid 78
  fi
  [ "$DRY_RUN" = "1" ] || clear_daily_freshness
  echo "$(date -Is) skipped: weekend (NSE closed)" >> "$LOG/skipped.log"
  [ "$DRY_RUN" = "1" ] && echo "SKIP weekend"
  exit 0
fi
if [ -z "${SWING_DATE_OVERRIDE:-}" ] && {
  [ "$hour" -lt 16 ] || { [ "$hour" -eq 16 ] && [ "$minute" -lt 45 ]; };
}; then
  if [ "$DRY_RUN" != "1" ] && [ -n "$rotation4_private_error" ]; then
    fail_daily rotation4_config_invalid 78
  fi
  [ "$DRY_RUN" = "1" ] || clear_daily_freshness
  echo "$(date -Is) skipped: before the 16:45 IST after-close window" >> "$LOG/skipped.log"
  [ "$DRY_RUN" = "1" ] && echo "SKIP before-after-close"
  exit 0
fi

holiday=$(python3 "$REPO/scripts/research_default_freshness.py" calendar-status \
  --storage-root "$STORE" --date "$STAMP") || holiday=UNKNOWN
if [ "$holiday" = "CLOSED" ]; then
  if [ "$DRY_RUN" != "1" ] && [ -n "$rotation4_private_error" ]; then
    fail_daily rotation4_config_invalid 78
  fi
  [ "$DRY_RUN" = "1" ] || clear_daily_freshness
  echo "$(date -Is) skipped: NSE closure ($STAMP)" >> "$LOG/skipped.log"
  [ "$DRY_RUN" = "1" ] && echo "SKIP holiday"
  exit 0
fi
if [ "$holiday" != "TRADING" ]; then
  echo "$(date -Is) warning: no schedule coverage for $STAMP; proceeding" >> "$LOG/skipped.log"
fi

PAGE="$LOG/scan-$STAMP.json"
if [ -f "$PAGE" ] && [ "${SWING_ALLOW_OVERWRITE:-0}" != "1" ]; then
  if [ "$rotation4_review" = "1" ] && [ "$DRY_RUN" != "1" ]; then
    if [ -n "$rotation4_private_error" ]; then
      fail_daily rotation4_config_invalid 78
    fi
    clear_daily_freshness
    echo "$(date -Is) rotation4_review_unavailable: duplicate_page_requires_overwrite" \
      >> "$LOG/scan-$STAMP.err"
    fail_daily duplicate_page_requires_overwrite 75
  fi
  echo "$(date -Is) skipped: duplicate page for $STAMP" >> "$LOG/skipped.log"
  [ "$DRY_RUN" = "1" ] && echo "SKIP duplicate"
  exit 0
fi

if [ "$DRY_RUN" = "1" ]; then
  echo "WOULD_SCAN $STAMP"
  exit 0
fi

# A failed or interrupted real retry must not leave an earlier same-date
# research-default output looking current.
clear_daily_freshness

cd "$REPO" || fail_daily daily_environment_failed 1

# A copied or moved .venv keeps absolute shebangs and an editable-install path.
# Verify (and, by default, rebuild) it before any provider work so a relocation
# fails here with a precise record instead of midway through the scan.
if [ "$ENSURE_ENVIRONMENT" != "0" ]; then
  if [ ! -x "$REPO/scripts/ensure_local_environment.sh" ]; then
    echo "$(date -Is) environment_unavailable: $REPO/scripts/ensure_local_environment.sh" \
      >> "$LOG/scan-$STAMP.err"
    fail_daily daily_environment_missing 3
  fi
  if ! "$REPO/scripts/ensure_local_environment.sh" --quiet \
      > "$LOG/environment-$STAMP.log" 2>&1; then
    echo "$(date -Is) environment_unavailable: see $LOG/environment-$STAMP.log" \
      >> "$LOG/scan-$STAMP.err"
    fail_daily daily_environment_failed 3
  fi
fi
if [ ! -x "$DOPPLER" ]; then
  echo "$(date -Is) doppler_unavailable: $DOPPLER" >> "$LOG/scan-$STAMP.err"
  fail_daily daily_doppler_unavailable 2
fi

EXPECTED_NIFTY500_SOURCE=""
if [ "$SWING_SCAN_UNIVERSE" = nifty500 ] && [ "$SCAN_PROVIDER" != nse-bhavcopy ]; then
  echo "$(date -Is) universe_unavailable: Nifty 500 requires NSE Bhavcopy" >> "$LOG/scan-$STAMP.err"
  fail_daily daily_universe_refresh_failed 2
fi
# Bind today's official constituent source before the scan.
if [ "$SCAN_PROVIDER" = "nse-bhavcopy" ]; then
  UNIVERSE_REFRESH=${SWING_UNIVERSE_REFRESH_COMMAND:-$REPO/scripts/refresh_current_nifty200.py}
  if ! PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}" timeout 60 \
      "$REPO/.venv/bin/python" "$UNIVERSE_REFRESH" --storage-root "$STORE" --session "$STAMP" --universe "$SWING_SCAN_UNIVERSE" \
      > "$LOG/universe-refresh-$STAMP.log" 2> "$LOG/universe-refresh-$STAMP.err"; then
    echo "$(date -Is) universe_unavailable: same-session $SWING_SCAN_UNIVERSE evidence missing or changed" >> "$LOG/scan-$STAMP.err"
    fail_daily daily_universe_refresh_failed 3
  fi
fi

if [ "$SWING_SCAN_UNIVERSE" = nifty500 ]; then
  EXPECTED_NIFTY500_SOURCE=$(PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}"     "$REPO/.venv/bin/python" - "$STORE" "$STAMP" "$LOG/universe-refresh-$STAMP.log" <<'PYTHON_SOURCE'
import sys
from datetime import date
from pathlib import Path

from swing_trading_ai_assistant.historical_evaluation.fresh_universe import read_nifty500

root, stamp, refresh_log = sys.argv[1:]
_, value, _ = read_nifty500(Path(root), day=date.fromisoformat(stamp))
if value["same_session_record_sha256"] != Path(refresh_log).read_text().strip():
    raise SystemExit("universe refresh identity differs from current source")
print(value["nifty500_source_sha256"])
PYTHON_SOURCE
  ) || fail_daily daily_universe_refresh_failed 3
  export SWING_EXPECTED_NIFTY500_SOURCE_SHA256="$EXPECTED_NIFTY500_SOURCE"
fi

# Suppose the provider stops answering mid-scan. Without a deadline one stalled
# request consumes the whole pass and systemd eventually kills the unit, leaving
# an empty page and no record. Fail fast, name the stage, and leave no artifact.
SCAN_TIMEOUT_DEFAULT=3600
[ "$SWING_SCAN_UNIVERSE" != nifty500 ] || SCAN_TIMEOUT_DEFAULT=7200
SCAN_TIMEOUT=${SWING_SCAN_TIMEOUT:-$SCAN_TIMEOUT_DEFAULT}
SCAN_ARGS=(--storage-root "$STORE" "--$SWING_SCAN_UNIVERSE" --refresh --retain-decision-evidence --output json --provider "$SCAN_PROVIDER")

# Provider capture preflight, before any scan, research, or analysis. The capture
# has its own failure domain, so a later calendar or research failure cannot
# discard retained provider data. A complete receipt lets the scan reuse the
# captured terminal session. An active capture is waited for, never killed or
# duplicated; a timed-out or failed one is resumed from its checkpoint.
CAPTURE_RECEIPT="$LOG/capture-$STAMP.json"
CAPTURE_COMMAND=${SWING_CAPTURE_COMMAND:-$REPO/scripts/capture_provider_data.sh}
CAPTURE_SERVICE=${SWING_CAPTURE_SERVICE:-}
# The whole pass must fit swing-daily-scan.service TimeoutStartSec=11400:
#   preflight (unit/lease wait + capture retry) 2700 (16:45 -> 17:30)
#   + capture kill-after grace 30
#   + scan 7200 (Nifty 500) or 3600 (legacy Nifty 200)
#   + post-scan analysis/research/ledger reserve 600
#   = up to 10530, leaving 870 seconds of margin.
# The 2026-12-10 200-member NSE scan took about 1920 seconds on a warm cache
# and exceeded 2400 seconds on the first cold run; 3600 covers the cold path.
# The preflight budget is one deadline shared by the unit wait, the storage
# lease wait, and the capture retry loop, so no path can exceed it.
CAPTURE_PREFLIGHT_BUDGET=${SWING_CAPTURE_PREFLIGHT_BUDGET:-2700}
CAPTURE_POLL_SECONDS=${SWING_CAPTURE_POLL_SECONDS:-10}
CAPTURE_TIMEOUT=${SWING_CAPTURE_TIMEOUT:-1200}
CAPTURE_KILL_AFTER=${SWING_CAPTURE_KILL_AFTER:-30}
# Deterministic adjusted plan validation failure from capture_provider_data.sh
# (ADJ_PLAN_INVALID_EXIT). Never retried; fails closed via CAPTURE_INCOMPLETE.
CAPTURE_PLAN_INVALID_EXIT=65
CAPTURE_LOG="$LOG/capture-preflight-$STAMP.log"

capture_receipt_complete() {
  [ -f "$CAPTURE_RECEIPT" ] || return 1
  [ "$(
    python3 - "$CAPTURE_RECEIPT" "$SCAN_PROVIDER" "$STAMP" "$SWING_SCAN_UNIVERSE" "$EXPECTED_NIFTY500_SOURCE" <<'PY'
import json
import sys

try:
    with open(sys.argv[1], encoding="utf-8") as handle:
        value = json.load(handle)
except (OSError, ValueError):
    value = {}
if not isinstance(value, dict):
    value = {}
provider, stamp = sys.argv[2], sys.argv[3]
sessions = value.get("sessions")
sessions = sessions if isinstance(sessions, dict) else {}
adjusted = value.get("adjusted")
adjusted = adjusted if isinstance(adjusted, dict) else {}
adjusted_range = adjusted.get("range")
adjusted_range = adjusted_range if isinstance(adjusted_range, dict) else {}
remaining = value.get("remaining_pending")
if not isinstance(remaining, int):
    remaining = sessions.get("remaining_pending")
try:
    failed = int(value.get("failed") or 0)
except (TypeError, ValueError):
    failed = 1
raw_identity = sessions.get("universe")
adjusted_identity = adjusted.get("universe")
source = sys.argv[5]
source_matches = sys.argv[4] != "nifty500" or (
    bool(source)
    and isinstance(raw_identity, dict)
    and isinstance(adjusted_identity, dict)
    and raw_identity.get("nifty500_source_sha256") == source
    and adjusted_identity.get("nifty500_source_sha256") == source
)
complete = (
    source_matches
    and value.get("status") == "COMPLETE"
    and value.get("universe_name", "nifty200") == sys.argv[4]
    and value.get("provider") == provider
    and sessions.get("status") in {"COMPLETE", "SKIPPED"}
    and sessions.get("latest_session") == stamp
    and adjusted.get("status") in {"COMPLETE", "SKIPPED"}
    and adjusted_range.get("end") == stamp
    and failed == 0
    and remaining == 0
)
print("1" if complete else "0")
PY
  )" = "1" ]
}

capture_service_state() {
  if [ -z "$CAPTURE_SERVICE" ]; then
    echo inactive
    return 0
  fi
  if [ -n "${SWING_CAPTURE_SERVICE_STATE_COMMAND:-}" ]; then
    bash -c "$SWING_CAPTURE_SERVICE_STATE_COMMAND" 2> /dev/null || true
  else
    systemctl --user show -p ActiveState --value "$CAPTURE_SERVICE" 2> /dev/null \
      || true
  fi
}

capture_service_active() {
  if [ -n "${SWING_CAPTURE_SERVICE_STATUS:-}" ]; then
    # An explicit executable path override; never word-split the value.
    "$SWING_CAPTURE_SERVICE_STATUS" > /dev/null 2>&1
    return $?
  fi
  # A unit that is activating, deactivating, or reloading still owns the
  # capture; treating only "active" as busy could launch a duplicate.
  case "$(capture_service_state)" in
    active | activating | deactivating | reloading) return 0 ;;
    *) return 1 ;;
  esac
}

# A manually started capture holds the storage-root lease rather than a unit.
# Probe it without waiting or creating the lock; only an explicit BUSY blocks.
capture_lease_state() {
  if [ -n "${SWING_CAPTURE_LEASE_STATE_COMMAND:-}" ]; then
    bash -c "$SWING_CAPTURE_LEASE_STATE_COMMAND" 2> /dev/null || echo UNKNOWN
    return
  fi
  PYTHONPATH="$REPO/src${PYTHONPATH:+:$PYTHONPATH}" \
    "${SWING_CAPTURE_LEASE_PYTHON:-python3}" - "$STORE" <<'PY'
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

capture_lease_busy() {
  # Only an explicit FREE is proof that no manual capture holds the root. An
  # unknown probe result is treated as busy and must clear within the budget.
  case "$(capture_lease_state)" in
    FREE) return 1 ;;
    *) return 0 ;;
  esac
}

CAPTURE_STATE=INCOMPLETE
CAPTURE_BUSY=""
preflight_deadline=$(( $(date +%s) + CAPTURE_PREFLIGHT_BUDGET ))

# Busy checks come first, even for a complete receipt: an older receipt must
# not let the scan start beside a capture that is still writing the root.
if capture_service_active; then
  echo "$(date -Is) capture preflight: waiting for $CAPTURE_SERVICE" \
    >> "$CAPTURE_LOG"
  while capture_service_active; do
    if [ "$(date +%s)" -ge "$preflight_deadline" ]; then
      break
    fi
    sleep "$CAPTURE_POLL_SECONDS"
  done
fi
if capture_service_active; then
  CAPTURE_BUSY="unit"
  echo "$(date -Is) capture preflight: $CAPTURE_SERVICE still busy after the ${CAPTURE_PREFLIGHT_BUDGET}s preflight budget" \
    >> "$CAPTURE_LOG"
fi

if [ -z "$CAPTURE_BUSY" ]; then
  if capture_lease_busy; then
    echo "$(date -Is) capture preflight: storage-root lease busy; waiting" \
      >> "$CAPTURE_LOG"
    while capture_lease_busy; do
      if [ "$(date +%s)" -ge "$preflight_deadline" ]; then
        break
      fi
      sleep "$CAPTURE_POLL_SECONDS"
    done
  fi
  if capture_lease_busy; then
    CAPTURE_BUSY="lease"
    echo "$(date -Is) capture preflight: storage-root lease still busy after the ${CAPTURE_PREFLIGHT_BUDGET}s preflight budget" \
      >> "$CAPTURE_LOG"
  fi
fi

if [ -z "$CAPTURE_BUSY" ]; then
  first_attempt=1
  while :; do
    if capture_receipt_complete; then
      CAPTURE_STATE=COMPLETE
      echo "$(date -Is) capture preflight: receipt complete; scan reuses it" \
        >> "$CAPTURE_LOG"
      break
    fi
    now=$(date +%s)
    if [ "$first_attempt" -eq 0 ] && [ "$now" -ge "$preflight_deadline" ]; then
      break
    fi
    first_attempt=0
    remaining=$(( preflight_deadline - now ))
    [ "$remaining" -gt 0 ] || remaining=1
    [ "$remaining" -le "$CAPTURE_TIMEOUT" ] || remaining=$CAPTURE_TIMEOUT
    echo "$(date -Is) capture preflight: running $CAPTURE_COMMAND (bounded ${remaining}s)" \
      >> "$CAPTURE_LOG"
    timeout --kill-after="${CAPTURE_KILL_AFTER}s" "$remaining" \
      "$CAPTURE_COMMAND" >> "$CAPTURE_LOG" 2>&1
    preflight_code=$?
    echo "$(date -Is) capture preflight: exit_code=$preflight_code" \
      >> "$CAPTURE_LOG"
    if [ "$preflight_code" -eq "$CAPTURE_PLAN_INVALID_EXIT" ]; then
      echo "$(date -Is) capture preflight: non-retryable plan validation failure (exit $preflight_code); failing closed without retry" \
        >> "$CAPTURE_LOG"
      break
    fi
    if capture_receipt_complete; then
      CAPTURE_STATE=COMPLETE
      echo "$(date -Is) capture preflight: receipt complete after capture" \
        >> "$CAPTURE_LOG"
      break
    fi
    now=$(date +%s)
    if [ "$now" -ge "$preflight_deadline" ]; then
      break
    fi
    remaining=$(( preflight_deadline - now ))
    sleep_for=$CAPTURE_POLL_SECONDS
    [ "$sleep_for" -le "$remaining" ] || sleep_for=$remaining
    [ "$sleep_for" -gt 0 ] || sleep_for=1
    sleep "$sleep_for"
  done
fi

if [ -n "$CAPTURE_BUSY" ] || [ "$CAPTURE_STATE" != "COMPLETE" ]; then
  # Capture and research must not run concurrently, and research must not start
  # from an unpublished or stale stamp. Fail closed rather than scanning with a
  # missing terminal session or a receipt from another provider.
  reason=${CAPTURE_BUSY:-receipt}
  echo "$(date -Is) CAPTURE_INCOMPLETE receipt=$CAPTURE_RECEIPT scan_not_started=$reason" \
    >> "$CAPTURE_LOG"
  echo "$(date -Is) CAPTURE_INCOMPLETE receipt=$CAPTURE_RECEIPT scan_not_started=$reason" \
    >> "$LOG/scan-$STAMP.err"
  fail_daily daily_capture_incomplete 75
fi
SCAN_ARGS+=(--reuse-captured-terminal)
echo "$(date -Is) research_target_ist=$RESEARCH_TARGET_IST provider=$SCAN_PROVIDER" \
  >> "$LOG/scan-$STAMP.err"
timeout "$SCAN_TIMEOUT" "$DOPPLER" run \
  --project "$DOPPLER_PROJECT_NAME" --config "$DOPPLER_CONFIG_NAME" -- \
  "$REPO/.venv/bin/signal-decisions" scan \
  "${SCAN_ARGS[@]}" \
  > "$PAGE" 2> "$LOG/scan-$STAMP.err"
code=$?
if [ "$CAPTURE_STATE" != "COMPLETE" ]; then
  echo "$(date -Is) CAPTURE_INCOMPLETE receipt=$CAPTURE_RECEIPT" \
    >> "$LOG/scan-$STAMP.err"
fi
echo "$(date -Is) exit_code=$code scan_timeout_s=$SCAN_TIMEOUT" >> "$LOG/scan-$STAMP.err"
if [ "$code" -ne 0 ]; then
  # A partial or empty page is not evidence; leaving it invites a later reader to
  # mistake a failed pass for a no-candidate market.
  rm -f "$PAGE"
  if [ "$code" -eq 124 ]; then
    echo "$(date -Is) scan exceeded ${SCAN_TIMEOUT}s; page discarded" >> "$LOG/scan-$STAMP.err"
  fi
  fail_daily "daily_scan_exit_$code" "$code"
fi

# Deterministic post-scan analysis. These stages never change the scan page and
# never make a decision; a failure is logged and does not fail the scan.
ANALYSIS="$LOG/analysis-$STAMP.json"
RESEARCH="$LOG/research-$STAMP.json"
LIFECYCLE="$LOG/lifecycle-$STAMP.json"
BREADTH="$LOG/breadth-$STAMP.json"

# Market breadth trend from retained evidence. This is provider-free and exists
# so a zero-candidate week can be explained: whether member breadth is
# improving, deteriorating, or flat. It is not an index measure and never
# changes a decision.
"$REPO/.venv/bin/python" "$REPO/scripts/breadth_trend_report.py" \
  --storage-root "$STORE" --sessions 20 --output json \
  > "$BREADTH" 2> "$LOG/breadth-$STAMP.err"
echo "$(date -Is) breadth_exit=$?" >> "$LOG/scan-$STAMP.err"

# Benchmark freshness advisory. The scan computes every relative-strength number
# from adjusted_daily, which a separate dataset refresh maintains; a stale store
# makes those numbers describe an earlier market. This stage never fails or
# blocks the pass: it only records the state so the ledger entry can say the
# claim is unavailable instead of restating a stale one.
FRESHNESS="$LOG/benchmark-freshness-$STAMP.json"
EVIDENCE_HANDLE=$(
  python3 - "$PAGE" <<'PY'
import json
import sys

try:
    with open(sys.argv[1]) as handle:
        envelope = json.load(handle)
except (OSError, ValueError):
    envelope = {}
value = envelope.get("decision_evidence_handle")
print(value if isinstance(value, str) and len(value) == 64 else "")
PY
)
freshness_args=(--storage-root "$STORE" --provider "$SCAN_PROVIDER" --output json)
[ -n "$EVIDENCE_HANDLE" ] && freshness_args+=(--evidence-handle "$EVIDENCE_HANDLE")
# Bound the stage: a cold or stalled store must never delay the pass.
timeout 60 "$REPO/.venv/bin/python" "$REPO/scripts/check_benchmark_freshness.py" \
  "${freshness_args[@]}" > "$FRESHNESS" 2> "$LOG/benchmark-freshness-$STAMP.err"
freshness_code=$?
echo "$(date -Is) benchmark_freshness_exit=$freshness_code" >> "$LOG/scan-$STAMP.err"
# An unusable advisory must never reach the writer as a malformed artifact.
[ -s "$FRESHNESS" ] || rm -f "$FRESHNESS"

# Forward paper observation (G11). Registers today's candidates and evaluates
# their recorded stop/target against retained bars. This is measurement, never
# advice, and it must never fail or delay the pass.
"$REPO/.venv/bin/signal-decisions" track --storage-root "$STORE" \
  --provider "$SCAN_PROVIDER" \
  --log-scan "$PAGE" --output json \
  > "$LOG/paper-tracking-$STAMP.json" 2> "$LOG/paper-tracking-$STAMP.err"
echo "$(date -Is) paper_tracking_exit=$?" >> "$LOG/scan-$STAMP.err"
SYMBOLS=$(
  python3 - "$PAGE" <<'PY'
import json
import sys

with open(sys.argv[1]) as handle:
    envelope = json.load(handle)
scan = envelope.get("scan", envelope)
for candidate in scan.get("candidates") or []:
    symbol = candidate.get("symbol")
    if isinstance(symbol, str) and symbol:
        print(symbol)
PY
)

if [ -z "$SYMBOLS" ]; then
  echo "$(date -Is) analysis skipped: no candidates in $STAMP scan" >> "$LOG/scan-$STAMP.err"
  # Same-date artifacts from an earlier pass do not describe this page; leaving
  # them would let the report claim dossiers or a lifecycle that this pass never
  # produced.
  rm -f "$ANALYSIS" "$RESEARCH" "$LIFECYCLE"
else
  run_with_secrets "$REPO/.venv/bin/swing-analysis" \
    --scan-json "$PAGE" --storage-root "$STORE" --provider "$SCAN_PROVIDER" \
    --tier-version v2 --output json \
    > "$ANALYSIS" 2> "$LOG/analysis-$STAMP.err"
  echo "$(date -Is) swing_analysis_exit=$?" >> "$LOG/analysis-$STAMP.err"

  # Read-only per-stock lifecycle projection over the retained artifacts.
  "$REPO/.venv/bin/swing-analysis" --lifecycle \
    --scan-json "$PAGE" --storage-root "$STORE" --provider "$SCAN_PROVIDER" \
    --analysis-json "$ANALYSIS" --output json \
    > "$LIFECYCLE" 2> "$LOG/lifecycle-$STAMP.err"
  echo "$(date -Is) lifecycle_exit=$?" >> "$LOG/lifecycle-$STAMP.err"
fi

# Deterministic pass report. Written after analysis, dossiers and lifecycle so it
# renders this pass, not the previous one. Facts only, never advice, and it must
# never fail the pass.
heat_args=()
if [ -n "${SWING_PORTFOLIO_HEAT_JSON:-}" ]; then
  heat_args+=(--portfolio-heat-json "$SWING_PORTFOLIO_HEAT_JSON")
fi
# Select dossiers from the same closed-bar decision projected next morning.
# The scan and lifecycle remain intact as independently auditable diagnostics.
strategy_digest=unavailable
batch_args=()
if selection=$("$REPO/.venv/bin/python" "$REPO/scripts/pass_report.py" \
    --storage-root "$STORE" --artifacts-dir "$LOG" --date "$STAMP" \
    --provider "$SCAN_PROVIDER" --retain-strategy --output watch "${heat_args[@]}" \
    2> "$LOG/strategy-$STAMP.err") && [[ ${selection%%$'\n'*} =~ ^[a-f0-9]{64}$ ]]; then
  strategy_digest=${selection%%$'\n'*}
  SYMBOLS=""
  if [[ $selection == *$'\n'* ]]; then
    SYMBOLS=${selection#*$'\n'}
  fi
elif [ "$SCAN_PROVIDER" = "nse-bhavcopy" ]; then
  SYMBOLS=""
  echo "strategy unavailable; no strategy dossiers" >> "$LOG/scan-$STAMP.err"
else
  echo "strategy unavailable; legacy dossiers for diagnostics only" >> "$LOG/scan-$STAMP.err"
fi
rm -f "$RESEARCH"
if [ -n "$SYMBOLS" ]; then
  mapfile -t names <<< "$SYMBOLS"
  # The provider contract admits at most ten names per dossier request.
  for ((offset=0; offset<${#names[@]}; offset+=10)); do
    symbol_args=()
    for symbol in "${names[@]:offset:10}"; do
      symbol_args+=(--symbol "$symbol")
    done
    dossier="$RESEARCH"
    if ((offset)); then dossier="$LOG/research-$STAMP-batch-$offset.json"; fi
    if [ -L "$dossier" ]; then
      echo "$(date -Is) dossier path is a symlink" >> "$LOG/research-$STAMP.err"
      fail_daily freshness_failure_unclassified 75
    fi
    run_with_secrets "$REPO/.venv/bin/market-data" research-run-current \
      --contract-version v2 --provider "$SCAN_PROVIDER" "${symbol_args[@]}" \
      --storage-root "$STORE" --output json \
      > "$dossier" 2>> "$LOG/research-$STAMP.err"
    batch_code=$?
    batch_args+=(--dossier-batch "$batch_code" "$dossier")
    echo "$(date -Is) research_exit=$batch_code offset=$offset" >> "$LOG/scan-$STAMP.err"
  done
fi

# Forward paper test books (Plan 94): retained bars only, lease-guarded
# store, never fails the pass.
"$REPO/.venv/bin/market-data" staged-paper-update \
  --storage-root "$STORE" --artifacts-dir "$LOG" --date "$STAMP" \
  --provider "$SCAN_PROVIDER" --output json \
  > "$LOG/staged-paper-$STAMP.json" 2> "$LOG/staged-paper-$STAMP.err"
echo "$(date -Is) staged_paper_exit=$?" >> "$LOG/scan-$STAMP.err"

"$REPO/.venv/bin/python" "$REPO/scripts/pass_report.py" \
  --storage-root "$STORE" --artifacts-dir "$LOG" --date "$STAMP" \
  --provider "$SCAN_PROVIDER" --decision-digest "$strategy_digest" "${heat_args[@]}" \
  > "$LOG/report-$STAMP.md" 2> "$LOG/report-$STAMP.err"
echo "$(date -Is) pass_report_exit=$?" >> "$LOG/scan-$STAMP.err"

# Every real pass must reach the owner's private ledger. This stage is what keeps
# an unattended run from producing evidence with no research record. It skips a
# degenerate page (all members failing one upstream reason) and never overwrites
# an entry that already cites this page's handle.
if [ -n "${SWING_LEDGER_ROOT:-}" ]; then
  ledger_args=(--scan-json "$PAGE" --ledger-root "$SWING_LEDGER_ROOT" \
    --storage-root "$STORE" --provider "$SCAN_PROVIDER" --status unconfirmed)
  [ -f "$ANALYSIS" ] && ledger_args+=(--analysis-json "$ANALYSIS")
  if [ "$strategy_digest" != unavailable ]; then
    ledger_args+=(--strategy-digest "$strategy_digest" "${batch_args[@]}")
  fi
  [ -f "$RESEARCH" ] && ledger_args+=(--research-json "$RESEARCH")
  [ -f "$LIFECYCLE" ] && ledger_args+=(--lifecycle-json "$LIFECYCLE")
  [ -s "$FRESHNESS" ] && ledger_args+=(--freshness-json "$FRESHNESS")
  ledger_args+=(--command "signal-decisions scan --$SWING_SCAN_UNIVERSE --refresh --retain-decision-evidence --provider $SCAN_PROVIDER")
  [ -f "$ANALYSIS" ] && ledger_args+=(--command "swing-analysis --scan-json scan-$STAMP.json --provider $SCAN_PROVIDER --tier-version v2")
  ledger_args+=(--command "pass_report.py --retain-strategy --output watch --provider $SCAN_PROVIDER (decision status: ${strategy_digest:0:8})")
  [ -f "$RESEARCH" ] && ledger_args+=(--command "market-data research-run-current --contract-version v2 --provider $SCAN_PROVIDER")
  "$REPO/.venv/bin/python" "$REPO/scripts/write_scan_ledger_entry.py" \
    "${ledger_args[@]}" > "$LOG/ledger-$STAMP.log" 2>&1
  ledger_code=$?
  echo "$(date -Is) ledger_exit=$ledger_code $(cat "$LOG/ledger-$STAMP.log")" \
    >> "$LOG/scan-$STAMP.err"
  # A real pass that cannot record itself has not satisfied the delivery gate,
  # so the unit must report failure instead of a silent success.
  if [ "$ledger_code" -ne 0 ]; then
    fail_daily "daily_ledger_failed_$ledger_code" "$ledger_code"
  fi

  # Push the new entry off-device immediately. The hourly timer is a fallback for
  # manual writes; it must not be the only path between a pass and its backup.
  RCLONE=${SWING_RCLONE_BIN:-$(command -v rclone || true)}
  LEDGER_REMOTE=${SWING_LEDGER_REMOTE:-gdrive:SwingResearchLedger}
  if [ -n "$RCLONE" ] && [ -f "$RCLONE" ] && [ -x "$RCLONE" ]; then
    "$RCLONE" copy "$SWING_LEDGER_ROOT" "$LEDGER_REMOTE" --update \
      --exclude ".staged-*" \
      --log-file "${SWING_SYNC_LOG_DIR:-$HOME/.local/state/rclone}/research-ledger.log" \
      >> "$LOG/ledger-sync-$STAMP.log" 2>&1
    sync_code=$?
    echo "$(date -Is) ledger_sync_exit=$sync_code" >> "$LOG/scan-$STAMP.err"
    # A ledger that never left the device is still single-copy; report it.
    if [ "$sync_code" -ne 0 ]; then
      fail_daily "daily_ledger_sync_failed_$sync_code" "$sync_code"
    fi

    # A pass with no entry for this session is not delivered. The page's own
    # evidence handle is checked, not the calendar date: a scan can bind an older
    # completed session, and a date filter would then pass vacuously.
    COVERAGE_HANDLE=$(
      python3 -c 'import json, sys
try:
    payload = json.load(open(sys.argv[1]))
except (OSError, ValueError):
    payload = {}
value = payload.get("decision_evidence_handle") if isinstance(payload, dict) else None
print(value if isinstance(value, str) and len(value) == 64 else "")' "$PAGE"
    )
    coverage_args=(--storage-root "$STORE" --ledger-root "$SWING_LEDGER_ROOT" --output table)
    if [ -n "$COVERAGE_HANDLE" ]; then
      coverage_args+=(--handle "$COVERAGE_HANDLE")
    else
      coverage_args+=(--since "$STAMP")
    fi
    "$REPO/.venv/bin/python" "$REPO/scripts/check_ledger_coverage.py" \
      "${coverage_args[@]}" > "$LOG/coverage-$STAMP.log" 2>&1
    coverage_code=$?
    echo "$(date -Is) coverage_exit=$coverage_code" >> "$LOG/scan-$STAMP.err"
    if [ "$coverage_code" -ne 0 ]; then
      echo "$(date -Is) coverage gap for $STAMP; see $LOG/coverage-$STAMP.log" \
        >> "$LOG/scan-$STAMP.err"
      fail_daily "daily_coverage_failed_$coverage_code" "$coverage_code"
    fi
  else
    echo "$(date -Is) ledger sync failed: rclone not executable (SWING_RCLONE_BIN=${RCLONE:-unset})" \
      >> "$LOG/scan-$STAMP.err"
    fail_daily daily_ledger_sync_failed 1
  fi
else
  echo "$(date -Is) ledger failed: SWING_LEDGER_ROOT is not set" >> "$LOG/scan-$STAMP.err"
  fail_daily daily_ledger_failed 1
fi

# Scheduled quantity source: the verified Rotation-4 private ledger review.
# Legacy paper simulation and its BLOCKED/null placeholders are retired.
if [ "$rotation4_review" = "1" ]; then
  rotation4_ranking_timeout=${SWING_ROTATION4_RANKING_TIMEOUT:-300}
  rotation4_review_timeout=${SWING_ROTATION4_REVIEW_TIMEOUT:-300}
  umask 077
  if [ -n "$rotation4_private_error" ]; then
    echo "$(date -Is) rotation4_review_unavailable: $rotation4_private_error" >> "$LOG/scan-$STAMP.err"
  fi

  seal_tmp=$(mktemp "$LOG/.rotation4-ranking-$STAMP.XXXXXXXX") || fail_daily rotation4_ranking_failed 75
  timeout "$rotation4_ranking_timeout" "$REPO/.venv/bin/python" -B \
    "$REPO/scripts/seal_rotation4_ranking.py" \
    --storage-root "$STORE" --session "$STAMP" \
    > "$seal_tmp" 2> "$LOG/rotation4-ranking-$STAMP.err"
  seal_code=$?
  echo "$(date -Is) rotation4_ranking_exit=$seal_code" >> "$LOG/scan-$STAMP.err"
  if [ "$seal_code" -ne 0 ] || [ ! -s "$seal_tmp" ]; then
    rm -f -- "$seal_tmp"
    if [ "$seal_code" -ne 0 ]; then
      fail_daily "rotation4_seal_exit_$seal_code" "$seal_code"
    fi
    fail_daily rotation4_ranking_failed 3
  fi
  if ! seal_meta=$(
      "$REPO/.venv/bin/python" -B "$REPO/scripts/research_default_freshness.py" \
        validate-seal --seal-summary "$seal_tmp" \
        --canonical-ranking "$CANONICAL_RANKING" --session "$STAMP" \
        2>> "$LOG/rotation4-ranking-$STAMP.err"
    ); then
    rm -f -- "$seal_tmp"
    fail_daily rotation4_ranking_failed 3
  fi
  read -r rotation4_seal_watchlist_digest rotation4_seal_receipt_digest <<< "$seal_meta" || {
    rm -f -- "$seal_tmp"
    fail_daily rotation4_ranking_failed 3
  }
  if ! [[ "$rotation4_seal_watchlist_digest" =~ ^[0-9a-f]{64}$ &&
          "$rotation4_seal_receipt_digest" =~ ^[0-9a-f]{64}$ ]]; then
    rm -f -- "$seal_tmp"
    fail_daily rotation4_ranking_failed 3
  fi

  if [ -n "$rotation4_private_error" ]; then
    # Private account evidence is unavailable: keep market ranking independent
    # and skip all private review/check/publication actions.
    rm -f -- "$seal_tmp"
  else
    if ! review_tmp=$(mktemp "$LOG/.rotation4-review-$STAMP.XXXXXXXX"); then
      rm -f -- "$seal_tmp"
      defer_rotation4_failure rotation4_review_failed 75
    else
      review_args=(review --data-root "$STORE" --ledger "$rotation4_ledger" \
        --owner-attestation "$SWING_OWNER_ATTESTATION")
      if [ "${SWING_ROTATION4_ADMIT_RECOVERED_REFERENCE:-0}" = "1" ]; then
        review_args+=(--admit-recovered-reference)
      fi
      run_with_secrets timeout "$rotation4_review_timeout" env \
        PYTHONPATH="$REPO:$REPO/research/rotation_challenger:$REPO/src" \
        "$REPO/.venv/bin/python" -B -m research.rotation_challenger.rotation4_readiness \
        "${review_args[@]}" > "$review_tmp" 2> "$LOG/rotation4-review-$STAMP.err"
      review_code=$?
      echo "$(date -Is) rotation4_review_exit=$review_code" >> "$LOG/scan-$STAMP.err"
      if [ "$review_code" -ne 0 ]; then
        review_error=$(
          python3 - "$review_tmp" <<'PY'
import json
import re
import sys

try:
    with open(sys.argv[1], encoding="utf-8") as handle:
        payload = json.load(handle)
    code = payload.get("error") if isinstance(payload, dict) else None
except (OSError, ValueError):
    code = None
print(code if isinstance(code, str) and re.fullmatch(r"[A-Z0-9_]{1,64}", code) else "")
PY
        )
        [ -n "$review_error" ] && echo "$(date -Is) rotation4_review_error=$review_error" >> "$LOG/scan-$STAMP.err"
        rm -f -- "$seal_tmp" "$review_tmp"
        defer_rotation4_failure "rotation4_review_exit_$review_code" "$review_code"
      fi
    fi
  fi

  if [ -z "$rotation4_deferred_reason" ]; then
    check_out=$(
      "$REPO/.venv/bin/python" -B "$REPO/scripts/check_rotation4_daily_review.py" \
        --summary "$review_tmp" --expected-session "$STAMP" \
        --seal-summary "$seal_tmp" \
        2>> "$LOG/rotation4-review-$STAMP.err"
    )
    check_code=$?
    if [ "$check_code" -ne 0 ]; then
      check_error=$(
        printf '%s' "$check_out" | python3 -c 'import json, re, sys
try:
    payload = json.load(sys.stdin)
    code = payload.get("error") if isinstance(payload, dict) else None
except ValueError:
    code = None
print(code if isinstance(code, str) and re.fullmatch(r"[A-Z0-9_]{1,64}", code) else "UNKNOWN")'
      )
      echo "$(date -Is) rotation4_review_check_exit=$check_code error=$check_error" \
        >> "$LOG/scan-$STAMP.err"
      rm -f -- "$seal_tmp" "$review_tmp"
      defer_rotation4_failure "rotation4_check_rejected_$check_code" "$check_code"
    fi
  fi

  if [ -z "$rotation4_deferred_reason" ]; then
    check_status=$(
      printf '%s' "$check_out" | python3 -c 'import json, sys
try:
    payload = json.load(sys.stdin)
except ValueError:
    payload = {}
print(payload.get("status", "") if isinstance(payload, dict) else "")'
    )
    if [ "$check_status" != "VERIFIED" ]; then
      echo "$(date -Is) rotation4_review_check_rejected: status_not_verified" \
        >> "$LOG/scan-$STAMP.err"
      rm -f -- "$seal_tmp" "$review_tmp"
      defer_rotation4_failure rotation4_status_not_verified 3
    fi
  fi

  if [ -z "$rotation4_deferred_reason" ]; then
    if ! mv -fT -- "$seal_tmp" "$LOG/rotation4-ranking-$STAMP.json"; then
      rm -f -- "$seal_tmp" "$review_tmp"
      echo "$(date -Is) rotation4_ranking_publication_failed" >> "$LOG/scan-$STAMP.err"
      defer_rotation4_failure rotation4_ranking_failed 75
    elif ! mv -fT -- "$review_tmp" "$LOG/rotation4-review-$STAMP.json"; then
      rm -f -- "$LOG/rotation4-ranking-$STAMP.json" "$review_tmp" "$seal_tmp"
      echo "$(date -Is) rotation4_review_publication_failed" >> "$LOG/scan-$STAMP.err"
      defer_rotation4_failure rotation4_review_rejected 75
    else
      echo "$(date -Is) rotation4_review_check_exit=0 status=VERIFIED" \
        >> "$LOG/scan-$STAMP.err"
    fi
  fi
fi

# Issue #644/#667: compute the owner-approved primary research profile alongside
# the frozen BASELINE_R4 comparison only from canonical sealed ranking evidence
# and adjusted_daily. This consumer runs after the Rotation-4 ranking producer
# and records expected vs actual session, per-profile status, and deduplicated
# freshness alerts without substituting another profile or legacy input.
(
  umask 077
  SHADOW_OUT="$LOG/research-default-shadow-$STAMP.json"
  SHADOW_ERR="$LOG/research-default-$STAMP.err"
  missing_inputs=()
  if [ ! -f "$CANONICAL_RANKING" ]; then
    missing_inputs+=(canonical_ranked_watchlist)
  fi
  if [ ! -d "$STORE/adjusted_daily" ]; then
    missing_inputs+=(adjusted_daily)
  fi
  shadow_code=0
  shadow_ran=0
  if [ "${#missing_inputs[@]}" -eq 0 ]; then
    shadow_ran=1
    rm -f -- "$SHADOW_OUT" "$SHADOW_ERR"
    timeout 60 "$REPO/.venv/bin/python" -B \
      "$REPO/research/rotation_challenger/forward_paper_shadow.py" \
      --ledger "$SHADOW_LEDGER" record \
      --session "$STAMP" \
      --daily-scan-dir "$LOG" \
      --adjusted-daily-root "$STORE/adjusted_daily" \
      --ranked-watchlist "$CANONICAL_RANKING" \
      > "$SHADOW_OUT" 2> "$SHADOW_ERR"
    shadow_code=$?
    echo "$(date -Is) research_default_shadow_exit=$shadow_code" >> "$LOG/scan-$STAMP.err"
  else
    echo "$(date -Is) research_default_shadow_skipped=missing_inputs" >> "$LOG/scan-$STAMP.err"
  fi
  helper_args=(
    after-close
    --storage-root "$STORE"
    --log-dir "$LOG"
    --session "$STAMP"
    --output "$FRESHNESS_OUT"
    --report "$LOG/report-$STAMP.md"
    --log "$FRESHNESS_SCAN_LOG"
    --state "$FRESHNESS_STATE"
    --canonical-ranking "$CANONICAL_RANKING"
    --shadow-output "$SHADOW_OUT"
    --shadow-ledger "$SHADOW_LEDGER"
    --evidence-output "$FRESHNESS_EVIDENCE"
    --shadow-exit "$shadow_code"
  )
  [ "$shadow_ran" -eq 1 ] || helper_args+=(--shadow-not-run)
  for input in "${missing_inputs[@]}"; do
    helper_args+=(--missing-input "$input")
  done
  if [ -n "$rotation4_seal_watchlist_digest" ] &&
      [ -n "$rotation4_seal_receipt_digest" ]; then
    helper_args+=(--seal-watchlist-digest "$rotation4_seal_watchlist_digest" \
      --seal-receipt-digest "$rotation4_seal_receipt_digest")
  fi
  python3 "$REPO/scripts/research_default_freshness.py" "${helper_args[@]}"
  freshness_code=$?
  rm -f -- "$SHADOW_OUT"
  if [ "$freshness_code" -ne 0 ]; then
    echo "freshness_error_exit=$freshness_code" >&2
    exit "$freshness_code"
  fi
)
freshness_block_code=$?
if [ "$freshness_block_code" -ne 0 ]; then
  exit "$freshness_block_code"
fi

if [ -n "$rotation4_deferred_reason" ]; then
  exit "$rotation4_deferred_code"
fi

if [ "${SWING_BSE_IDENTITY:-0}" = 1 ]; then
  # Supplemental public reference only. No broker login, account, or new ranking.
  PYTHONPATH="$REPO:$REPO/src" "$REPO/.venv/bin/python" -B \
    "$REPO/research/rotation_challenger/capture_bse_identity.py" "$STORE" "$STAMP" ||
    echo "BSE identity evidence unavailable for $STAMP; broker review must verify separately" >&2
fi
exit 0
