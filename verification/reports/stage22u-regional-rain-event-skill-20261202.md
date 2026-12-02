# Stage 22U — regional rainfall event skill

Date: 2026-12-02 (Asia/Taipei)

## Execution
- GitHub Actions run: [46914123727](https://github.com/jenny6601/Taiwan-Golf-Weather-PWA/actions/runs/46914123727) — **success**.
- Unit tests: 3/3 passed.
- Replay: 60-day window, five forecast vintage files, 24 source/lead groups.
- Immutable `verification-history` archive checked out read-only.
- Artifact: `stage22u-regional-event-skill`.

## Objective and method
Stage 22S/22T score course-level wet hours and course episodes. A single regional rain system affecting many courses can therefore create many correlated samples. Stage 22U adds a regional-event view so one storm is not misrepresented as many independent storms.

- Reconstruct CWA hourly rainfall using the Stage 22R-reconciled observation loader.
- Pair source rainfall forecasts to observed course/date/hour keys: Visual Crossing row hour; other sources row hour minus one.
- Build consecutive wet-hour episodes per course, then cluster same-date course episodes using a 2-hour regional merge gap.
- Match actual and forecast regional windows one-to-one when their time intervals are within 2 hours.
- Report regional hit/miss/false alarm, POD/FAR/CSI, matched-event course coverage, start-time offset, forecast vintages and unique observed regional windows.

## Lead-5 regional event result

| Source | Regional hit | Miss | False alarm | Regional CSI | Course coverage |
|---|---:|---:|---:|---:|---:|
| Canada GEM | 1 | 0 | 1 | 0.5000 | 96.2% |
| DWD ICON | 1 | 0 | 0 | 1.0000 | 50.0% |
| ECMWF AIFS | 1 | 0 | 1 | 0.5000 | 100.0% |
| ECMWF IFS | 1 | 0 | 1 | 0.5000 | 96.2% |
| Foreca | 0 | 0 | 1 | — | — |
| JMA GSM | 1 | 0 | 2 | 0.3333 | 100.0% |
| NOAA GFS | 1 | 0 | 0 | 1.0000 | 84.6% |
| Visual Crossing | 1 | 0 | 1 | 0.5000 | 92.3% |

There was **one independent observed regional event window** in the lead-5 paired sample, on 2026-11-24. It affected 26 courses at approximately 09:00. The regional match was found in two forecast vintages for the seven sources with wet-event coverage; Foreca had no paired wet event and only one paired vintage in this lead group.

Lead 1 and lead 3 had no observed regional wet-event windows in the paired sample. False-alarm windows were present, but POD cannot be estimated without observed events.

## What this adds beyond course-level scoring
The binary regional-event score alone would make DWD ICON and NOAA GFS look perfect (CSI 1.0), but their spatial coverage differs materially: 50.0% for DWD and 84.6% for GFS. Conversely, JMA GSM covered all observed event courses but generated two additional regional false-alarm windows. Course coverage and false alarms must therefore be reviewed alongside regional hit/miss.

## Interpretation limits
- The regional window is an operational cluster of course observations, not synoptic storm identification.
- The current lead-5 result is one independent observed regional event, repeated across forecast vintages. It is insufficient for a stable source ranking or weight adjustment.
- All matched event start offsets were zero in this single case; this is not proof of generally accurate storm timing.
- Foreca's lack of a matched observed wet event reflects incomplete overlap/coverage, not a measured zero wet-event skill.
- No source ranking, fusion weight, production code or UI changes are authorized by this report.

## Safety
- Immutable `verification-history` branch checked out read-only.
- No writes to archive, forecast caches, weights, main branch, or production deployment.
