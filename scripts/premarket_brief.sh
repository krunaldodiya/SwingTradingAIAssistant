#!/usr/bin/env bash
# Projection-only pre-market runner owned by this repository.
#
# The timer fires at 08:30 IST on weekdays. The CLI decides whether the day is
# a trading day from the retained NSE calendar and writes an explicit
# SKIPPED_NON_TRADING_DAY or BLOCKED record when it cannot project.
#
# Environment overrides:
#   SWING_REPO, SWING_STORAGE_ROOT, SWING_DESKTOP_CONFIG_DIR,
#   SWING_DATE_OVERRIDE (YYYY-MM-DD, for tests/dry runs), SWING_DRY_RUN=1
set -u

REPO=${SWING_REPO:-$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)}
STORE=${SWING_STORAGE_ROOT:-$HOME/SwingTradingAIAssistantData}
CONFIG=${SWING_DESKTOP_CONFIG_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/swing-research}
STAMP=${SWING_DATE_OVERRIDE:-$(TZ=Asia/Kolkata date +%F)}
umask 077
WATCHLIST="$CONFIG/watchlist.json"
MARKET_DATA="$REPO/.venv/bin/market-data"
LOG="$STORE/daily-scan/desktop/premarket.log"

if [ "${SWING_DRY_RUN:-0}" = "1" ]; then
  echo "WOULD_PROJECT $STAMP"
  exit 0
fi
if [ ! -x "$MARKET_DATA" ]; then
  echo "premarket_unavailable: $MARKET_DATA" >&2
  exit 78
fi

mkdir -p "$STORE/daily-scan/desktop"
if [ -L "$STORE/daily-scan/desktop" ]; then
  echo "premarket_unavailable: desktop directory is a symlink" >&2
  exit 75
fi
chmod 700 "$STORE/daily-scan/desktop"
ARGS=(premarket-brief --storage-root "$STORE" --for-session "$STAMP" --output json)
if [ -f "$WATCHLIST" ]; then
  ARGS+=(--watchlist-file "$WATCHLIST")
fi

"$MARKET_DATA" "${ARGS[@]}" >> "$LOG" 2>&1
code=$?
case "$code" in
  0) exit 0 ;;
  # A closed day is a successful decision, not a unit failure. The artifact
  # already records SKIPPED_NON_TRADING_DAY.
  4) exit 0 ;;
  *) exit "$code" ;;
esac
