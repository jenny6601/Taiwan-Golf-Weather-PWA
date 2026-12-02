# Daily Temperature Coverage Audit — 2026-12-02

## Scope and method
Read-only replay of the `verification-history` branch archives over the last 60 days, using the verifier's quality filters: CWA `quality_status=passed`, station distance <=15 km, observation age <=90 minutes, local hours 06:00–18:00. Daily high/low eligibility remains the existing minimum of 9 distinct matched hours. No production code, UI, cache, or weights were changed.

## Results
- Forecast source/course/date records inspected: **6,099**.
- Records meeting the 9-hour daily-extrema gate: **0**.
- Records below the gate: **6,099**.
- The archive contains five forecast vintage files (2026-11-19, 11-22, 11-26, 11-29, 12-02) and observation files from 2026-11-19 through 12-02.
- The hourly temperature verifier currently has D1/D2 pairs only; the stored temperature report is still `warming_up`.

### Forecast-side temperature coverage in archived vintages
Across the eight sources, archived numeric hourly temperatures appear only for lead D1 and D2 (13 daytime hours per course/date). For archived leads D3, D5, D7 and D10, source rows exist but the archived `temp_c` values are non-numeric/missing. This explains why the historical temperature report has no D3–D16 verification pairs.

This is an **archive/vintage coverage finding**, not proof that the live 16-day forecast currently lacks temperatures. As a cross-check, the current 2026-12-02 `course-cache` file for 礁溪 contains 13/13 numeric daytime temperature rows for the six Open-Meteo models on dates 2026-12-02 through 2026-12-09, with model-specific horizon reductions later in the period. The current cache and old forecast vintages must not be conflated.

### Snapshot timing trace
A follow-up audit extracted the timestamps already retained in each vintage header:
| Issue date | Snapshot time (Taiwan) | Course-cache age at snapshot |
|---|---:|---:|
| 2026-11-19 | 09:30 | 0.42 h |
| 2026-11-22 | 11:19 | 2.79 h |
| 2026-11-26 | 13:32 | 2.59 h |
| 2026-11-29 | 08:23 | 0.20 h |
| 2026-12-02 | 11:27 | 1.52 h |

The source cache was therefore reasonably recent at all five archive captures. This makes a generally stale course-cache an unlikely explanation for the universal D3+ temperature absence. It does **not** establish that every individual provider's underlying data was complete at capture time.

Additional timestamp findings:
- Open-Meteo model generation ages were generally 0.20–2.79 hours; ECMWF AIFS was older in two vintages (15.83 hours on Nov 22, 1.50 hours on Nov 29).
- Visual Crossing cache ages were 0.48, 2.06, 25.38, 21.10 and 17.53 hours respectively. The older VC vintages need separate provider-freshness treatment.
- The forecast archive does not retain a `foreca_generated_at` timestamp. Foreca's historical freshness cannot be reconstructed from these archives; the next archive schema should preserve it.

The raw source rows exist for D3+ (typically 13 daytime rows per course/date), but the stored `temp_c` values are null across all eight sources. Since current cache data and the archive transformation both use the temperature field explicitly, the remaining historical uncertainty is whether those source cache values were already null when the vintage was captured, or whether a historical cache/schema version differed. The old per-course cache snapshots were not retained, so this distinction cannot be proven retrospectively.

### Observation-side coverage and schema history
The observation archive has only 1–20 snapshots per day in the inspected period, not a continuous 10-minute sequence. For 2026-11-29 through 12-02, the qualifying station timestamps resolve to only a few distinct hours per day; within 06:00–18:00, the available course-level observation hours are:
- 2026-11-29: 08:00 and 11:00
- 2026-11-30: 10:00
- 2026-12-01: 10:00
- 2026-12-02: 11:00 and 12:00

The earlier files are not simply an unknown schema that should be adapted blindly. Git history confirms that the initial observation archiver stored **rainfall-only station fields**; the temperature/weather-station fields were not part of those historical records. A later change explicitly added a snapshot schema version and excluded legacy seeded snapshots from verified CWA actuals. The current archiver now stores weather-station code, observation timestamp, distance, quality status, observation age, and temperature as flattened fields. Therefore:
- Legacy rainfall-only records cannot be converted into historical temperature actuals; those values were never archived.
- Do **not** add a compatibility adapter that fabricates or infers missing temperatures.
- Continue using only new snapshots that actually contain the required CWA weather fields and pass the existing quality filters.

### Archive workflow execution audit
The main-branch workflow YAML contains a 10-minute cron schedule (`5,15,25,35,45,55 * * * *`). The workflow is **not completely disabled**: its run history contains successful `schedule` events, including a latest scheduled run at 2026-12-02 03:57 Taiwan time. However, the scheduled executions are sparse rather than every ten minutes; the preceding scheduled run was more than 17 hours earlier. Recent `push` runs also report `observation_archive.status=duplicate` when they read the same upstream CWA snapshot timestamp.

This indicates a **collection-cadence failure**, not proof that the workflow is disabled. GitHub's scheduled events may be delayed or skipped, and a concurrency group can also leave only a single pending run while another is active. The next check should measure actual run start/end times and snapshot timestamps, then decide whether to retain a 10-minute cron or move to a more robust trigger strategy. Do not change repository Actions settings or production workflow behavior without explicit authorization.

## Root-cause assessment
There are two independent data-coverage blockers:

1. **Observed actuals are not sufficiently archived.** The daily-extrema rule needs at least 9 distinct matched hours, but the available qualifying observation archive supplies only 1–2 daytime hours on recent days. Older rainfall-only records cannot supply temperature actuals.
2. **Historical forecast vintages do not retain numeric temperature beyond D2.** D3+ rows are present but have no numeric `temp_c` in the saved vintage files, even though the current course cache has 16-day temperature coverage for the representative course.

Therefore, the zero daily-high/low results are not evidence that all eight forecast sources are inaccurate. The verification pipeline lacks the historical forecast and observation inputs needed to score those leads.

## Recommended next stage
1. Improve the collection cadence and prove that new CWA weather snapshots are archived with distinct timestamps across the day.
2. Verify that each daily forecast vintage stores numeric temperature for all available daytime hours, separately for all eight sources and 57 courses.
3. Add archive completeness checks and alert/report when either observation capture or forecast-vintage coverage is incomplete.
4. Keep fusion weights unchanged until the archive accumulates >=200 valid hourly pairs and >=20 independent forecast vintages per source/lead.

## Safety
Read-only archive diagnosis and report correction only. No changes to `main`, production UI, deployments, source weights, or the `verification-history` archive.
