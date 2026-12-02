# Daily Temperature Coverage Audit — 2026-12-02

## Scope and method
Read-only replay of the `verification-history` branch archives over the last 60 days, using the same broad quality filters as the verifier: CWA `quality_status=passed`, station distance <=15 km, observation age <=90 minutes, local hours 06:00–18:00. Daily high/low eligibility remains the existing minimum of 9 distinct matched hours. No production code, UI, cache, or weights were changed.

## Results
- Forecast source/course/date records inspected: **6,099**.
- Records meeting the 9-hour daily-extrema gate: **0**.
- Records below the gate: **6,099**.
- The archive contains five forecast vintage files (2026-11-19, 11-22, 11-26, 11-29, 12-02) and observation files from 2026-11-19 through 12-02.
- The hourly temperature verifier currently has D1/D2 pairs only; the stored temperature report is still `warming_up`.

### Forecast-side temperature coverage in archived vintages
Across the eight sources, archived numeric hourly temperatures appear only for lead D1 and D2 (13 daytime hours per course/date). For archived leads D3, D5, D7 and D10, source rows exist but the archived `temp_c` values are non-numeric/missing. This explains why the historical temperature report has no D3–D16 verification pairs.

This is an **archive/vintage coverage finding**, not proof that the live 16-day forecast currently lacks temperatures. As a cross-check, the current 2026-12-02 `course-cache` file for 礁溪 contains 13/13 numeric daytime temperature rows for the six Open-Meteo models on the currently forecast dates through 2026-12-16 (with a few provider horizon exceptions near the end). The current cache and old forecast vintages must not be conflated.

### Observation-side coverage
The observation archive has only 1–20 snapshots per day in the inspected period, not a continuous 10-minute sequence. For 2026-11-29 through 12-02, the qualifying station timestamps resolve to only a few distinct hours per day; within 06:00–18:00, the available course-level observation hours are:
- 2026-11-29: 08:00 and 11:00
- 2026-11-30: 10:00
- 2026-12-01: 10:00
- 2026-12-02: 11:00 and 12:00

Earlier observation files (2026-11-19 through 11-28) contain schema-version-2 snapshots, but the current verifier's expected flattened weather-station fields are not populated/recognized in those archived items: no qualifying station, timestamp, quality, distance, age, or temperature values were found by the current parser. They therefore cannot provide actual-temperature pairs.


### Archive workflow execution audit
The main-branch workflow YAML does contain a 10-minute cron schedule (`5,15,25,35,45,55 * * * *`). However, among the latest 100 repository workflow runs, only four executions were found for `verification-history.yml`; all four were triggered by `push`, with no `schedule` event in that recent run set. The latest run (2026-12-02 12:44 Taiwan time) reported `observation_archive.status=duplicate` and reused an already archived CWA snapshot at 12:41, rather than adding a new observation snapshot.

This is consistent with the sparse observation archive and strongly indicates that the scheduled collector is not currently providing its intended 10-minute capture cadence. It is a workflow execution problem to investigate, not a reason to relax the observation-quality filters.

## Root-cause assessment
There are two independent data-coverage blockers:

1. **Observed actuals are not sufficiently archived.** The daily-extrema rule needs at least 9 distinct matched hours, but the available qualifying observation archive supplies only 1–2 daytime hours on recent days, while older snapshots do not match the verifier's expected field shape.
2. **Historical forecast vintages do not retain numeric temperature beyond D2.** D3+ rows are present but have no numeric `temp_c` in the saved vintage files, even though the current course cache has 16-day temperature coverage for the representative course.

Therefore, the zero daily-high/low results are not evidence that all eight forecast sources are inaccurate. The verification pipeline lacks the historical forecast and observation inputs needed to score those leads.

## Recommended next stage
1. Repair/verify the scheduled archive collection so it captures one complete forecast vintage per day and a full sequence of quality-controlled CWA hourly observations.
2. Add explicit archive-schema compatibility handling for older observation snapshots, but only after confirming their real field layout; do not infer or fabricate missing actuals.
3. Add archive completeness gates: 13 daytime forecast temperatures per course/source/date where the provider supports them, and at least 9 distinct matched actual hours before daily high/low scoring.
4. Keep fusion weights unchanged until the archive accumulates >=200 valid hourly pairs and >=20 independent forecast vintages per source/lead.

## Safety
Read-only analysis only. No changes to `main`, production UI, deployments, source weights, or the `verification-history` archive.
