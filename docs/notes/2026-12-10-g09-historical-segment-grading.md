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

1. **Page read:** the grader uses the existing completed-session reader, which
   validates the immutable page schema, page identity and scan identity, but
   does not require the current scanner runtime and does not re-admit the
   observation packets. G09 needs the page rows, not current research.
2. **Revision read:** the grader parses the retained revision JSON directly. It
   validates the file-name identity, canonical bytes, request sessions, member
   identity, history rows and OHLCV constraints. It accepts the revision's own
   recorded runtime identity; it does not require the current scanner build.
3. **Provider filter:** the existing provider filter still selects only the
   requested BharatStock or NSE revisions, so historical grading cannot mix
   providers.
4. **Segment report:** `g09_series_report.py` groups pages by the scanner
   runtime identity recorded in each page and reports each segment separately.
   A completed old segment remains reportable after newer scanner versions
   exist.

## Boundary

- Historical mode is **read-only** and G09-specific.
- Current research, scan, eligibility and capture readers keep their strict
  current-runtime admission.
- Forged, non-canonical, mixed-profile or unknown-schema evidence still fails
  closed.
- No historical page or revision is relabelled, rewritten or fabricated.
- Future bars must come from the same provider as the decision page. Scanner
  code changes no longer invalidate old decision pages, but a provider cutover
  changes the future-bar evidence and starts a new provider segment.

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
