---
name: Swing Portfolio
description: Read-only broker portfolio accounts, records, and review commands
---

# Read-only portfolio commands

Use this skill for live, read-only broker account and record inspection. No
order, position-conversion, or GTT mutation surface exists.

## Source of truth

The full contract is in `../../docs/agent-usage.md` (§3–§4) and the portfolio
plans under `../../docs/plans/`.

## Commands

`ROOT` is the owner's absolute private storage root. `ID` is a registered
account id.

| Task | Command |
|---|---|
| List registered accounts | `portfolio accounts list --storage-root ROOT` |
| Register an account | `portfolio accounts add --storage-root ROOT --broker angel-one --account-id ID --display-name NAME --credential-prefix PREFIX` |
| Verify an account | `portfolio accounts verify --storage-root ROOT --account ID` |
| Review holdings | `portfolio review --storage-root ROOT --account ID --output json` |
| Holdings records | `portfolio holdings --storage-root ROOT --account ID --output json` |
| Position records | `portfolio positions --storage-root ROOT --account ID --output json` |
| Order book | `portfolio orders --storage-root ROOT --account ID --output json` |
| Trade book | `portfolio trades --storage-root ROOT --account ID --output json` |
| GTT rules | `portfolio gtt --storage-root ROOT --account ID --output json` |
| Full snapshot | `portfolio snapshot --storage-root ROOT --account ID --output json` |

## Boundaries

- Read-only: only login and five record endpoints are allowlisted.
- Point-in-time broker snapshots, not stored position history and not
  long-term portfolio advice.
- A section failure is explicit (`UNAVAILABLE`) and does not erase other
  snapshot sections.
- Do not run two live commands against the same account concurrently; some
  brokers invalidate an earlier session on a new login.
- Credentials and account records stay owner-private.
