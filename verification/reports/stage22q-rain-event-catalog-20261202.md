# Stage 22Q — observed rainfall event catalog

Date: 2026-12-02 (Asia/Taipei)
Branch: `test/stage22q-rain-event-catalog-20261202`
Status: implementation submitted for isolated review; workflow execution pending.

## Objective

Stop treating every wet course-hour as an independent rain event. Preserve the original hourly observations and create two auditable levels:

1. **Course event episode** — consecutive wet hours at one course on one local date.
2. **Regional event window** — nearby course episodes on the same date whose time windows overlap or are separated by no more than the configured 2-hour gap.

The regional window is an operational deduplication only. It does not identify synoptic systems or claim meteorological independence. Both episode counts are retained so the merge rule can be audited.

## Data-quality rules

The script reads immutable `observations/*.jsonl.gz` snapshots and applies the existing verifier's rain observation gates:

- Snapshot schema version 2 or later.
- Station quality status `passed`.
- Station distance no greater than 15 km.
- Assign each 10-minute accumulation to the hour ending at its observation timestamp.
- Sum at least six valid 10-minute samples for the hour.
- Otherwise, use the nearest valid rolling 1-hour value within 15 minutes of the hour end; never sum it with 10-minute values.
- Wet event threshold is strictly greater than 0.1 mm/hour, matching the verifier's existing event threshold.

## Outputs

The generated JSON records:
- hourly observation count and number of dates with observations;
- course-level episode count and each episode's course, date, start/end hour, wet-hour count and rainfall sum;
- regional-window count, participating courses and contributing course episodes;
- threshold, window and regional merge-gap settings.

## Tests added

- Consecutive wet hours merge into one course episode; dry gaps split episodes.
- Nearby course episodes merge into one regional time window; distant windows remain separate.
- Failed station quality and stations beyond 15 km are excluded.
- Six 10-minute samples sum to an hourly total.

## Current status and restrictions

- Added `scripts/stage22q_rain_event_catalog.py`.
- Added `tests/test_stage22q_rain_event_catalog.py`.
- Added a dedicated GitHub Actions test workflow.
- The new workflow has not yet produced a run for this PR; the commit currently reports no workflow runs or status checks. Do not describe tests as passed until GitHub Actions reports success.
- This PR does not modify the formal PWA, forecast archive, CWA observation archive, forecast fusion, weights, main branch or production deployment.
- No source ranking or rainfall weight changes are authorized by this catalog alone.

## Next acceptance gate

Run the catalog against the complete immutable observation archive and inspect whether the event counts are stable under 1-, 2- and 3-hour regional merge gaps. Then compare the catalog's wet-hour totals with the existing verifier's hourly actual series. Only after reconciliation should the event-window identifiers be attached to forecast-vintage/lead-day pairs for independent event-based skill scoring.
