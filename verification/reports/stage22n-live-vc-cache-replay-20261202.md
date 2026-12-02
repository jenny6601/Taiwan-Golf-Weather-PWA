# Stage 22N — 57-course Visual Crossing live-cache replay audit

Date: 2026-12-02 (Asia/Taipei)

## Scope
Read-only audit of the currently published `visual-crossing-cache` branch. No cache files, production code, UI, weights, or deployments were modified. The candidate implementation remains isolated on `test/stage22l-vc-rain-weather-time-split-20261202`.

## Cache inventory
- Index scope: `all-57-courses`; `course_count=57`.
- Index generation timestamp: `2026-12-01T17:55:55.280395+08:00`.
- Every one of the 57 indexed course files was fetched and parsed successfully.
- Every course contains 15 forecast dates (2026-12-01 through 2026-12-15), 360 hourly rows per course (5,130 course-date-hour rows total).
- The detailed 05:00–18:00 boundary-hour replay below was performed for 2026-12-02 across all 57 courses; coverage on other dates was not separately tested.

## Actual 2026-12-02 replay window
For each course, raw VC hours 05:00–18:00 were checked against the candidate mapping:

| Raw VC hour | Candidate weather key | Candidate rainfall key |
|---|---:|---:|
| 05:00 | 06:00 | excluded |
| 06:00 | 07:00 | 06:00 |
| 07:00–17:00 | raw hour + 1 | raw hour |
| 18:00 | excluded | 18:00 |

Results across all 57 courses:
- Raw rows in the source window: 14/14 per course.
- Weather rows (raw 05:00–17:00): 13/13 per course.
- Rainfall rows (raw 06:00–18:00): 13/13 per course.
- Numeric temperature and apparent-temperature fields: 13/13 weather rows per course.
- Numeric precipitation amount and precipitation-probability fields: 13/13 rainfall rows per course.
- Missing course files, missing boundary hours, or missing required numeric fields in this checked window: 0.

Aggregate:
- 798 raw source rows (57 × 14).
- 741 candidate weather rows (57 × 13).
- 741 candidate rainfall rows (57 × 13).

## Interpretation
The live VC cache has the exact boundary-hour coverage needed by Stage 22L. The split-key mapping preserves a complete 06:00–18:00 weather window and a separate complete 06:00–18:00 rainfall window for all 57 courses. It avoids using raw 05:00 rainfall as 06:00 rainfall and retains raw 18:00 rainfall without inventing an 19:00 weather slot.

This validates live-cache availability and timestamp mapping for Visual Crossing. It does **not** establish forecast accuracy, compare the candidate fusion against all seven other sources, or prove end-to-end browser rendering across all 57 courses. Those remain separate acceptance checks.

## Acceptance status
- [x] 57/57 VC course cache files readable.
- [x] 15-day archive coverage per course.
- [x] Raw 05:00 and 18:00 boundary hours present.
- [x] 06:00–18:00 candidate weather mapping complete.
- [x] 06:00–18:00 candidate rainfall mapping complete.
- [ ] Browser-level preview verification for all 57 courses.
- [ ] Multi-provider fused-output comparison and production acceptance.

No merge or production deployment performed.
