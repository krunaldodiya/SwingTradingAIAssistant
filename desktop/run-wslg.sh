#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"

if [ -d /mnt/wslg/runtime-dir ]; then
  export XDG_RUNTIME_DIR=/mnt/wslg/runtime-dir
  export WAYLAND_DISPLAY=wayland-0
  export DISPLAY=:0
  export PULSE_SERVER=/mnt/wslg/PulseServer
fi

exec cargo run -p swing-desktop -- "$@"
