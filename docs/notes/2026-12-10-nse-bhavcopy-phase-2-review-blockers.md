# Phase 2 review blockers: NSE bhavcopy live cutover

Status: **CORRECTIONS IMPLEMENTED — fresh exact-commit review pending**
Date: 2026-12-10
Original reviewed candidate: `29002f2` (base `a2e1436`)
Current candidate: `cbe887b` on `feat/nse-bhavcopy-live-cutover`
Governing Issue: [#504](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/504)

Two independent read-only reviews were performed on the exact candidate. Both
returned `BLOCKED`. The functional/domain review and the security/privacy/
provenance review overlapped on the capture-identity and readiness findings.

## Blocker status

### 1. Cross-profile capture identity reuse

**Review finding:** a BharatStock-profile request and an NSE-profile request had
the same request identity; `REUSED` returned the first provider's revision
without calling the second client. The configuration/runtime identities were
also BharatStock-labelled for NSE evidence.

**Correction in this branch:**
- `CaptureRequestV2` now carries an explicit `CaptureProfile`.
- The request identity includes a `capture_profile` key for non-BharatStock
  profiles; the BharatStock canonical bytes and historical identities are
  unchanged.
- The configuration identity is profile-scoped for NSE.
- `capture_bharatstock_v2` and `_prepare_capture` bind the request to the active
  client profile before pointer/reuse/correction lookup.
- The retained packet admits the NSE profile only with the NSE configuration
  identity.
- New tests prove that the same request captured under BharatStock and NSE
  produces two distinct identities and two revisions.

**Status:** correction implemented; requires bounded re-review and hosted CI.

### 2. Missing/extra sessions in adjusted-store and reader paths

**Review finding:** the adjusted-store downloader accepts a history that is
missing a middle trading session, and the cohort verifier/freshness check only
inspect the newest session. The reviewer reproduced a two-row dataset spanning
2026-12-07 and 2026-12-09 with 2026-12-08 missing.

**Status:** **CORRECTED.** The NSE downloader and reader paths now require the
exact expected sessions and fail closed on a missing or extra middle session.
The recent 39-day window is exact; the older 420-day window is count-only by the
owner-approved contract and cannot produce a partial recent window.

### 3. Corporate-action 404 treated as “no events”

**Review finding:** a 404/204 from the NSE corporate-action endpoint produced an
empty event set and an adjustment factor of 1, so a missed split/bonus could be
published as raw evidence.

**Correction in this branch:** a corporate-action 404 now raises
`CORPORATE_ACTION_UNAVAILABLE`; 204 remains “no events” and is covered by a
test. The raw corporate-action byte digest is not yet linked into the revision
(non-blocking observation).

**Status:** correction implemented; requires re-review.

### 4. Capture readiness did not gate research

**Review finding:** an incomplete receipt still started the scan and exited
success; the receipt provider was not checked against the scan provider; there
was no retry window.

**Correction in this branch:**
- `capture_receipt_complete` now requires the receipt provider to match
  `SWING_SCAN_PROVIDER`, the raw latest session to equal the stamp, and the
  adjusted range end to equal the stamp.
- The preflight retries until its deadline, then fails closed with exit 75
  (`CAPTURE_INCOMPLETE`) before any scan.
- The default preflight budget is 2,700 s (16:45 → 17:30 IST); the service
  timeout is 6,300 s.
- The 16:45 gate uses `Asia/Kolkata` time, not host-local time.
- The daily runner tests now assert no scan and exit 75 on an incomplete
  receipt.

**Status:** correction implemented; requires re-review.

### 5. Desktop live path still uses retired timings and legacy provider defaults

**Review finding:** `desktop/crates/swing-desktop/src/screens/daily.rs` still
gates Main scan at 20:30 and Post-market at 17:00; `runner.rs` does not forward
the provider variables; `plan_custom` omits `--provider`; `premarket_brief.py`
still reads `provider=bharatstock`.

**Status:** **CORRECTED.** The desktop Main scan and Post-market gates now use
16:45/17:30 IST, the runner forwards the provider variables, custom plans pass
`--provider`, and the retired premarket default is no longer a live path.

### 6. G09 grading remains provider-ambiguous

**Review finding:** `scan_decision_opportunity_grading.py` scans every revision
in the shared capture namespace and picks by coverage/time, with no profile
filter; `grade-decision-evidence` exposes no provider selection.

**Status:** **CORRECTED.** The grader, series report and CLI now bind
`--provider`; revisions are filtered by `provider_source`, and a mixed
BharatStock/NSE revision is rejected. Historical BharatStock remains the default
for historical pages; live NSE pages pass `--provider nse-bhavcopy`.

### 7. V3 runtime identities omit the NSE adapter

**Review finding:** `stock_eligibility_v3`, `signal_decisions_v3` and
`signal_decisions_scan_v3` import/use the NSE adapter but their runtime-source
manifests do not include `nse_capture.py`, `nse_bhavcopy.py` or the neutral
adapter dependencies. A change to the NSE adapter can change eligibility,
decision or scan output without changing the reported V3 runtime identity.

**Status:** **CORRECTED.** `nse_capture.py`, `nse_bhavcopy.py` and the neutral
adapter dependencies are included in the V3 runtime-source manifests.

### 8. V3 CLI readers still default to BharatStock

**Review finding:** `check-eligibility-v3` and `evaluate-v3` expose no
`--provider`; they call the V3 services without provider selection, so they
build `BharatStockClient` for the 420-day history even for an NSE observation.
With no BharatStock credentials the result is UNKNOWN; with credentials it can
produce a different result with no mixed-provider rejection.

**Status:** **CORRECTED.** `check-eligibility-v3` and `evaluate-v3` expose
`--provider` and pass it through to the V3 services.

### 9. V3 NSE history has no exact-session contract

**Review finding:** the V3 live readers construct `NseCaptureClient` without
`sessions`, then accept a 252-row history with an internal 404 gap. This is the
same missing-session fail-closed gap as blocker 2, now in the V3 consumer path.

**Status:** **CORRECTED.** The recent NSE window is validated against the
retained exact schedule; an internal recent-session gap fails closed. The older
count-only window is retained as the documented provider-observable limit.

## Non-blocking observations retained for follow-up

- `NseCaptureClient.history` ignores `expected_sessions`; exact sessions depend
  on the constructor argument.
- NSE capture writer modules are not in the capture runtime identity.
- Injected clients can disagree with the `provider` argument.
- Paper-trade records do not persist provider/price basis.
- NSE source-row fields and raw corporate-action bytes are not linked into the
  revision.
- The retired manual `premarket_brief.py` and scan fallback still default to
  `provider=bharatstock`.
- `sessions_written` for the NSE raw warm counts published sessions, not files
  newly written.
- The installer uses `disable --now || true`; `--check` catches a still-enabled
  retired timer later.

## Delivery rule

Do not merge PR #507 and do not claim the Phase 2 cutover is complete until a
fresh functional review and a fresh security review both return PASS on the
exact final candidate after the live page is regenerated.
