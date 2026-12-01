# Swing research desktop app

Read-only Rust + GPUI browser for retained swing-research artifacts.

- `crates/swing-core` — artifact reader, view model, exports. No GPUI dependency.
- `crates/swing-desktop` — GPUI shell, dashboard, stock dossier, report view.

## Build

```bash
sudo apt-get install -y \
  pkg-config libssl-dev libdbus-1-dev libatspi2.0-dev \
  libxkbcommon-dev libxkbcommon-x11-dev \
  libwayland-dev libx11-dev libx11-xcb-dev libxcb1-dev \
  libfontconfig1-dev libfreetype6-dev

cargo build -p swing-desktop
```

## Run

```bash
DISPLAY=:0 cargo run -p swing-desktop
DISPLAY=:0 cargo run -p swing-desktop -- --symbol INDUSINDBK
```

On WSLg:

```bash
./run-wslg.sh
```

`run-wslg.sh` sets `XDG_RUNTIME_DIR`, `WAYLAND_DISPLAY`, `DISPLAY`, and
`PULSE_SERVER` for the WSLg compositor, then runs the app.

## Test

```bash
cargo fmt --all --check
cargo clippy -p swing-core -p swing-desktop --all-targets -- -D warnings
cargo test -p swing-core
cargo test -p swing-desktop
cargo llvm-cov -p swing-core --fail-under-lines 90 --summary-only
```

The desktop tests use `gpui-kit`'s headless `test-support` harness. They render
the real components and dispatch clicks without opening a window.

## Configuration

| Variable | Default |
|---|---|
| `SWING_DESKTOP_STORAGE_ROOT` | `~/SwingTradingAIAssistantData` |
| `SWING_DESKTOP_EXPORT_DIR` | `~/Documents/SwingResearchExports` |

The app reads retained artifacts only. It makes no provider call and stores no
credential. See `docs/workflows/desktop-app.md` for the boundary and
troubleshooting.
