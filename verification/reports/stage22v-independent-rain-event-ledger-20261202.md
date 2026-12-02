# Stage 22V — independent rainfall event ledger

## Objective
Build a deterministic long-term ledger from the immutable observation/forecast archive. The ledger is rebuilt on every run, so newly archived observations add events without mutating or double-appending prior records.

## Event identity and de-duplication
- Actual CWA hourly rainfall defines observed wet episodes (>0.1 mm/hour).
- Consecutive wet hours are collapsed per course.
- Same-date course episodes are clustered into regional windows with a 2-hour merge gap.
- A stable event ID is derived from local date, regional window bounds and sorted affected course set.
- A regional event affecting many courses counts once in the independent-event catalogue.
- One-to-one event matching prevents multiple forecast windows from claiming the same observed event.
- For a source/lead/event, only the earliest issue-date vintage is scored; later vintages do not create extra independent-event votes.

## Metrics
Per source and forecast lead: event hit, miss, false alarm, POD, FAR, CSI, matched-event course coverage, and mean absolute rainfall amount error.

## Weight governance
Weights remain locked. Review is permitted only after at least 20 independent observed events across at least 10 distinct event dates. These are minimum review gates, not automatic weight-change triggers. Any future weight proposal must also show stable performance across dates and regions and be tested offline before adoption.

## Persistence model
No mutable state is written to the verification-history branch. Each run deterministically rebuilds the cumulative ledger from the immutable archive and publishes a downloadable workflow artifact. This avoids state drift and duplicate appends.

## Safety
Diagnostic/preview only. No production UI, caches, fusion weights, main branch, verification-history branch or deployment changes.
