# G09 historical segment grading

Status: **Implemented — read-only historical grading**
Date: 2026-12-10
Governing Issue: [#332](https://github.com/krunaldodiya/SwingTradingAIAssistant/issues/332)
Affected plan: [`docs/plans/81-g09-decision-opportunity-grading.md`](../plans/81-g09-decision-opportunity-grading.md)

## The problem

The G09 grader re-admitted every decision page and capture revision under the
**current** scanner runtime identity. A scanner code change therefore made all
older diary pages unreadable:

- the page reader re-admitted every observation;
- the capture reader rejected revisions whose recorded runtime identity was not
  the current one or in a short allowlist;
- the series report marked those pages `UNAVAILABLE`.

The diary itself was never lost. The reader was too strict for historical
grading. That is why a month of pages produced only two usable days.

## The permanent fix

Historical G09 grading is now read-only and version-aware:

1. **Page read:** the grader uses the completed-session row reader. It validates
   the immutable envelope shape, canonical bytes, page handle, page schema,
   page identity, scan identity and the row-to-scan binding, but does not
   re-admit the observation packets and does not require the current scanner
   runtime. G09 needs the page rows, not current research.
2. **Revision read:** the grader uses the strict capture reader with an explicit
   `historical=True` read-only admission. It still validates the file-name
   identity, canonical revision bytes, request/member/history shape, provider
   profile, OHLCV constraints and the admitted pointer/correction chain; it
   accepts the revision's own recorded runtime identity. The `historical` flag
   is rejected on every write path.
3. **Provider filter:** the existing provider filter still selects only the
   requested BharatStock or NSE revisions, so historical grading cannot mix
   providers.
4. **Segment report:** `g09_series_report.py` groups pages by the requested
   provider and the scanner runtime identity recorded in each page. A completed
   old segment remains reportable after newer scanner versions exist; a
   provider switch is scoped by the series `--provider` because the closed page
   schema does not carry provider.

## Boundary

- Historical mode is **read-only** and G09-specific.
- Current research, scan, eligibility and capture readers keep their strict
  current-runtime admission.
- Forged, non-canonical, mixed-profile or unknown-schema evidence still fails
  closed.
- No historical page or revision is relabelled, rewritten or fabricated.
- Future bars must come from the same provider as the decision page. Scanner
  code changes no longer invalidate old decision pages. A provider cutover
  changes the future-bar evidence, so the series report scopes segments by the
  requested provider; the page schema itself does not carry provider.

## Evidence on 2026-12-10

- Series report: 36 pages, 3 complete, 2 partial, 31 unavailable.
- Complete segment `df2dc458…`: 3 pages (decision sessions 2026-11-09,
  2026-11-11, 2026-11-12), all graded `COMPLETE`.
- That complete segment has **0 candidate rows**, so the frozen pass shape
  cannot be applied to it.
- Current segment `7fbca4d0…`: 2 partial pages (2026-12-08, 2026-12-09), with
  11 candidate rows, waiting for their ten forward sessions.
- The remaining 31 pages use older page/revision shapes that still fail closed;
  they need a separate compatibility slice if they are to be graded.

## Consequence for development

Scanner code changes no longer reset G09. We can continue the bhavcopy work
without losing old decision pages. The remaining constraint is provider
stability for a segment's future bars: keep the current BharatStock capture
running until the 2026-12-08/09 segment completes, or accept a new NSE segment
with its own ten-session clock.
