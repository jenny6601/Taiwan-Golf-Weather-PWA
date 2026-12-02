# Stage 22U — regional rainfall event skill

Date: 2026-12-02 (Asia/Taipei)

## Objective
Stage 22S/22T currently score course-level wet hours and course episodes. A single regional rain system affecting many courses can therefore create many correlated samples. Stage 22U adds a second, regional-event view so the same storm is not misrepresented as many independent storms.

## Method
- Read the immutable `verification-history` archive only.
- Reconstruct CWA hourly rainfall using the same shared loader already reconciled in Stage 22R.
- Pair source rainfall forecasts to observed course/date/hour keys using the canonical hour alignment: Visual Crossing row hour; other sources row hour minus one.
- Build consecutive wet-hour episodes per course, then cluster same-date course episodes using a 2-hour regional merge gap.
- Match actual and forecast regional windows one-to-one when their time intervals are within 2 hours.
- Report regional event hit/miss/false alarm, POD/FAR/CSI, matched-event course coverage, start-time offset, distinct forecast vintages, and unique observed event windows.

## Interpretation
Regional windows are operational clusters of course observations, not synoptic storm identification. Forecast vintages remain separate forecast opportunities, but repeated forecasts of the same observed regional window do not count as independent storms. The output is diagnostic only; it must not change source ranking, fusion weights, production code, or UI.

## Safety
- Immutable `verification-history` branch checked out read-only.
- No writes to archive, forecast caches, weights, main branch, or production deployment.
- No source ranking or weight changes are authorized.
