# Stage 22T — rainfall amount and timing bias diagnostics
Date: 2026-12-02 (Asia/Taipei)

## Purpose
For each of eight forecast sources and each lead day (1–16), diagnose rainfall amount bias and whether predicted rain episodes start early or late.

## Metrics
- Paired hours: MAE, RMSE, signed bias (forecast minus observed), over/underforecast counts.
- Observed wet hours (>0.1 mm): wet-hour MAE and signed bias.
- Detection: hit, miss, false alarm, POD, FAR, CSI.
- Course-level event timing: one-to-one episode matching with configurable maximum interval gap (default 6h), start-time offset, early/on-time/late counts and unmatched events.

Rain alignment follows the canonical verifier: Visual Crossing uses row time; other sources use row time minus one hour. Positive amount bias means overforecast; negative means underforecast. Negative timing offset means early; positive means late.

## Interpretation safeguards
Only course/date/hour pairs with both observation and source forecast are paired. Event timing is course-level and not synoptic storm tracking. Low wet-event counts must be flagged. No source ranking or weight changes are permitted based on this report alone. Stage 22R exact rainfall reconciliation remains a prerequisite for accepted conclusions.

## Safety
Read-only history checkout. No changes to production UI, forecast caches, immutable archives, weights, main branch, or deployment.
