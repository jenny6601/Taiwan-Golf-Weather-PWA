# Stage 22R — historical rainfall event replay and reconciliation

Date: 2026-12-02 (Asia/Taipei)
Branch: `test/stage22r-rain-event-history-replay-20261202`
Scope: isolated replay against immutable `verification-history`.

## Actual execution

- GitHub Actions run: [46913119523](https://github.com/jenny6601/Taiwan-Golf-Weather-PWA/actions/runs/46913119523) — **success** (including 2/2 reconciliation unit tests).
- Replay window: 60 days ending 2026-12-02.
- Observation archive files read: 14.
- Canonical verifier source: `scripts/verification_history.py` from main commit `aa42ada829d8e7109d31d24528843da6f453a3fc`, checked out separately and read-only.
- Full JSON artifact: `stage22r-rain-event-history-replay`.

The immutable history branch contains the observation data but not the verifier source. The workflow now pins and checks out the canonical verifier code separately; it does not modify either branch.

## Exact rainfall reconciliation

| Check | Result |
|---|---:|
| Catalog hourly keys | 1,140 |
| Canonical verifier hourly keys | 1,140 |
| Common keys | 1,140 |
| Catalog-only keys | 0 |
| Verifier-only keys | 0 |
| Rainfall amount mismatches | 0 |
| Wet hours in catalog | 27 |
| Wet hours in verifier | 27 |

**PASS** **Hourly keys and rainfall amounts match exactly across all 1,140 course/date/hour records.**

## Observed event windows

The archive contains 27 wet course-hour episodes on two dates:
- **2026-11-24 09:00:** 26 courses recorded a wet hour, forming one regional observation window.
- **2026-11-28 01:00:** one course (花蓮) recorded one wet hour.

Regional event-window count remained 2 under 1-, 2- and 3-hour merge-gap settings. The regional windows are practical observation clusters, not verified synoptic weather systems.

## Interpretation and limits

1. Stage 22Q's rainfall reconstruction now passes exact key and amount reconciliation against the canonical verifier.
2. The 26-course 2026-11-24 daytime rain event is the only observed wet episode inside the golf-hour analysis window that drives the current Stage 22S/22T lead-5 sample.
3. The isolated 2026-11-28 01:00 Hualien observation is outside the daytime forecast pairing window and does not increase the current daytime event-skill sample.
4. Exact observation reconstruction does **not** establish forecast accuracy. The event-skill results remain limited by one daytime regional event and five forecast vintages.

## Safety

- Immutable history branch checked out read-only.
- Canonical verifier code pinned to an exact commit and checked out read-only.
- No writes to `verification-history`.
- No changes to forecast source data, scoring weights, production UI, main branch, or deployment.
- No source ranking or weight changes are authorized by this reconciliation.
