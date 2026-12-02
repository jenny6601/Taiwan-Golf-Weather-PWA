# Stage 22S — source-level rainfall event skill
Date: 2026-12-02 (Asia/Taipei)

## Execution
- GitHub Actions run: [46912195242](https://github.com/jenny6601/Taiwan-Golf-Weather-PWA/actions/runs/46912195242) — **success**.
- Unit tests: 3/3 passed.
- Immutable observation archive: checked out read-only from `verification-history`.
- Replay window: 60 days ending 2026-12-02.
- Forecast vintages: 5; course/date observation pairs: 456; 24 source/lead groups.
- Leads with paired forecast/observation data: 1, 3 and 5 only.

## Definitions
- Observed/forecast wet hour: precipitation strictly greater than 0.1 mm.
- Course event: consecutive paired wet hours for one course/date.
- Event hit: one-to-one match between observed and forecast episodes with at least one overlapping paired wet hour.
- Rain alignment: Visual Crossing uses row time; other sources use row time minus one hour.
- Probability sensitivity: thresholds 20%, 30%, 40%, 50%, 60%, 70%, 80%. Sources without native probability are not assigned synthetic values.

## Actual event-skill result

| Lead | Source | Paired hours | Observed wet hours | Hit | Miss | False alarm | CSI |
|---:|---|---:|---:|---:|---:|---:|---:|
| 5 | Canada GEM | 171 | 26 | 25 | 1 | 7 | 0.7576 |
| 5 | Visual Crossing | 171 | 26 | 24 | 2 | 6 | 0.7500 |
| 5 | NOAA GFS | 169 | 26 | 22 | 4 | 4 | 0.7333 |
| 5 | JMA GSM | 169 | 26 | 26 | 0 | 12 | 0.6842 |
| 5 | ECMWF IFS | 171 | 26 | 25 | 1 | 21 | 0.5319 |
| 5 | ECMWF AIFS | 171 | 26 | 26 | 0 | 32 | 0.4483 |
| 5 | DWD ICON | 169 | 26 | 13 | 13 | 17 | 0.3023 |
| 5 | Foreca | 114 | 0 | 0 | 0 | 11 | 0.0000* |

`*` Foreca's 114 paired hours do not include any of the 26 observed wet hours; its zero observed-wet count is a coverage limitation, not evidence of zero rain-detection skill.

Lead 1 and lead 3 had zero observed wet hours in the paired sample for all eight sources. Their false alarms are measurable, but POD and wet-event detection skill cannot be estimated.

## Interpretation
The 26 observed wet course-hour pairs at lead 5 belong to one regional rain episode, not 26 independent weather systems. The table is therefore a preliminary event-sample diagnostic, **not a defensible eight-source ranking**. The five forecast vintages are repeated forecast opportunities against the same observed event. Foreca coverage is incomplete.

The results suggest meaningful differences in event detection on this one case: Canada GEM, Visual Crossing and NOAA GFS had the fewest combined misses/false alarms among the sources with wet-sample coverage. This must not be translated into production source weights. Stage 22R has now passed exact reconciliation: 1,140/1,140 course/date/hour keys and rainfall amounts match the canonical verifier with zero mismatches. However, the forecast skill sample still represents only one daytime regional rain event and five forecast vintages; more independent events are required before any source ranking or weight adjustment.

## Safety
Read-only archive checkout; no archive writes, production UI changes, cache changes, weight changes, merge or deployment.
