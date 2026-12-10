# Plan 88: Agent-facing read-only MCP server

Status: implemented bounded specification under Issue #450. Owner and risk owner:
Krunal Dodiya. Risk tier: R3 — new subprocess/network-adjacent transport surface
over existing research commands. Base: current `main` plus the project skills
slice.

## Problem

External AI agents must scan the repository to discover the installed research
commands. The project skills slice (`.opencode/skills/`) fixes discoverability
for OpenCode agents, but MCP-native agents need structured `tools/list` and
`tools/call` access to the same contracts.

## Outcome

A small, dependency-free Python stdio MCP server exposes an allowlist of
read-only research tools. Each tool builds the exact console-script invocation,
runs it with a timeout, bounds the output, and returns the JSON result. The
server never changes a research contract, never derives facts from raw bars,
and never places orders.

The server is **agent-neutral**: any MCP-compatible client (Claude Desktop,
Cursor, or another agent) can connect over stdio. OpenCode project skills are
an optional OpenCode convenience, not a requirement for using the MCP server.

## Scope

### In scope

- Stdio JSON-RPC 2.0 MCP server (`initialize`, `notifications/initialized`,
  `tools/list`, `tools/call`).
- Allowlisted read-only tools:
  - `research_current`
  - `research_run_current`
  - `scan`
  - `swing_analysis`
  - `research_tier`
  - `levels`
  - `portfolio_review`
  - `portfolio_snapshot`
- Argument validation, absolute-path checks, no-symlink checks, subprocess
  timeouts, and output size bounds.
- Unit tests with a fake runner; no live provider calls in tests.
- `mcp-server` console script and an `opencode.jsonc` configuration example.

### Non-goals

- No mutation, order, target, position-sizing, or GTT surface.
- No new provider, credential, or storage behavior.
- No `mcp` SDK dependency; the JSON-RPC handler is implemented locally to avoid
  a new package dependency.
- No raw bar, provider payload, or private-path publication.
- No changes to `swing-analysis-policy@v1`, scan decisions, or research tiers.

## Contract

### MCP methods

- `initialize` → `protocolVersion: "2024-11-05"`, `capabilities: {tools: {}}`,
  `serverInfo`.
- `tools/list` → the allowlisted tools with `name`, `description`, and
  `inputSchema`.
- `tools/call` → `{content: [{type: "text", text: ...}], isError: bool}`.
  Non-zero command exits and validation failures return `isError: true` with a
  sanitized message; stderr is never returned as market data.

### Tool invocation

Every tool builds a fixed argument list from a template. The server never uses
`shell=True`. Storage roots must be absolute, existing, non-symlink directories;
file arguments must be absolute, existing, non-symlink regular files. The
subprocess timeout defaults to 120 seconds (600 for the compact live research
dossier and 2400 for scans, matching the observed live NSE pass). Output larger
than 1 MiB is rejected rather than truncated. The `scan` and
`research_run_current` tools default to `provider: nse-bhavcopy` and include the
explicit `--provider` argument in the built command; `bharatstock` remains an
explicit rollback choice.

### Security and privacy

- Fixed command templates only; no arbitrary command execution.
- Environment is inherited unchanged; no credential injection by the server.
- The owner runs provider-contacting commands with their own Doppler scope.
- Outputs stay within the owner's disclosure scope; V3/V4 private context is
  not authorized for hosted-AI disclosure.

## Acceptance

- `initialize`, `tools/list`, and `tools/call` behave as specified.
- Unknown tools and invalid paths are rejected with `isError: true`.
- A fake runner proves the exact argument list, timeout, and output handling.
- Ruff, focused tests, and the existing test suite pass.
- Documentation (`docs/agent-usage.md`, skills) points to the MCP server and
  its configuration example.
