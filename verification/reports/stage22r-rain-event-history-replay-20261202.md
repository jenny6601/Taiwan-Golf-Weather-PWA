# Stage 22R — historical rainfall event replay and reconciliation

Date: 2026-12-02 (Asia/Taipei)
Branch: `test/stage22r-rain-event-history-replay-20261202`
Scope: isolated replay against the immutable `verification-history` branch.

## What this stage executes

The GitHub Actions workflow checks out:
- the Stage 22Q/22R candidate scripts from the PR branch; and
- the `verification-history` branch into a separate `history/` directory.

It then replays the 60-day CWA observation archive through both:
1. the Stage 22Q event catalog's hourly rainfall reconstruction; and
2. the canonical `build_actual_hourly()` function from `scripts/verification_history.py`.

The replay compares exact course/date/hour key coverage and hourly rainfall amounts. It also recomputes course episodes and regional event windows using 1-, 2- and 3-hour merge gaps.

## Acceptance criteria

- Exact key agreement between the catalog and canonical verifier.
- Exact rainfall amount agreement for every common course/date/hour key.
- Event sensitivity outputs for 1/2/3-hour regional merge gaps.
- Full JSON artifact retained for review, including mismatch examples and event windows.

Any mismatch is a finding, not something to silently smooth over. Do not use the event catalog for source skill scoring until reconciliation passes or all differences are explained and corrected.

## Implementation

- `scripts/stage22r_rain_event_history_replay.py`
- `tests/test_stage22r_rain_event_history_replay.py`
- `.github/workflows/stage22r-rain-event-history-replay.yml`

## Current execution status

The workflow is configured to run on the PR and can be manually dispatched with an explicit Taipei-local cutoff date. A successful historical replay artifact is required before reporting actual event counts or declaring reconciliation passed. Until the workflow completes, event counts and hourly reconciliation remain **pending**.

## Safety

- Read-only checkout of the immutable history branch.
- No writes to `verification-history`.
- No changes to forecast source data, scoring weights, production UI, main branch, or deployment.
- No forecast source ranking or accuracy claims are made by this stage.
