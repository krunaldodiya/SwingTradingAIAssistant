#!/usr/bin/env bash
# Separate paper projections. No broker credentials or account creation.
set -eu
umask 077
root=$1
stamp=$2
stage=$3
mode=$4
repo=$5
[[ "$stamp" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || exit 78
case "$stage" in morning|evening) ;; *) exit 78 ;; esac
dir="$root/daily-scan"
[ ! -L "$dir" ] || exit 75
output="$dir/rank-first-simulation-$stage-$stamp.json"
tmp=$(mktemp "$dir/.simulation-$stage-$stamp.XXXXXXXX")
trap 'rm -f -- "$tmp"' EXIT
printf '%s\n' '{"status":"BLOCKED","research_only":true,"account":"ISOLATED_SIMULATION","purchase_count":null,"orders":[]}' > "$tmp"
mv -fT -- "$tmp" "$output"
[ "$mode" = invalidate ] && exit 0
[ "$mode" = project ] || exit 78
tmp=$(mktemp "$dir/.simulation-$stage-$stamp.XXXXXXXX")
PYTHONPATH="$repo:$repo/src" "$repo/.venv/bin/python" -B \
  "$repo/research/rotation_challenger/delivery_session_runner.py" "$root" "$stamp" "$stage" > "$tmp"
[ -s "$tmp" ] || exit 75
mv -fT -- "$tmp" "$output"
