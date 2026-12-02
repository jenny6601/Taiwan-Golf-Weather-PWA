# Stage 22S — source-level rainfall event skill
Date: 2026-12-02 (Asia/Taipei)

## Objective
Evaluate eight archived forecast sources for observed rainfall event detection, separated by lead day 1–16.

## Definitions
- Observed/forecast wet hour: precipitation strictly greater than 0.1 mm.
- Course event: consecutive paired wet hours for one course/date.
- Event hit: one-to-one match between observed and forecast episodes with at least one overlapping paired wet hour.
- Rain alignment: Visual Crossing uses row time; other sources use row time minus one hour, matching the canonical verifier.
- Probability sensitivity: thresholds 20%, 30%, 40%, 50%, 60%, 70%, 80%. Sources without native probability are not assigned synthetic values.

## Metrics
Hourly and episode hit/miss/false alarm, POD, FAR, CSI, paired sample count and distinct vintage count. Probability threshold tables retain their own sample counts.

## Interpretation
Each vintage is a separate forecast opportunity; the same observed event can be evaluated against multiple vintages. Event scores are course-level overlap scores, not independent synoptic system counts. Paired-hour restriction avoids counting unobserved hours as misses. Low wet-event samples must be flagged. No source ranking or weight adjustment is permitted. Results remain provisional until Stage 22R exact rainfall reconciliation passes.

## Safety
Read-only archive checkout; no archive writes, production UI changes, cache changes, weight changes, merge or deployment.
