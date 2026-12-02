# Live forecast cache coverage audit — 2026-12-02

## Scope and method

Read-only inspection of the published `course-cache`, `visual-crossing-cache`, and `foreca-cache` branches for all 57 golf courses. Counts require a numeric temperature at each local hour from 06:00 through 18:00 (13 hours/day). This measures cache availability, not forecast accuracy.

Audit generated: 2026-12-02 17:16:58 Asia/Taipei.

## Cache freshness at audit time

| Source group | Cache generated | Age | Existing freshness limit | Result |
|---|---:|---:|---:|---|
| Six Open-Meteo models | 2026-12-02 16:51:57 Taiwan | 0.42 h | 4 h | Fresh |
| Visual Crossing | 2026-12-01 17:55:55 Taiwan | 23.35 h | 36 h | Within limit |
| Foreca | 2026-12-01 09:51:58 Taiwan | 31.42 h | 36 h | Within limit |

All three indexes listed 57 courses, and all 171 per-course cache files (57 per source group) were fetched successfully. No fetch errors.

## Current full-day temperature coverage

A full-coverage day means 57/57 courses × 13/13 daytime hours.

| Source | Last fully covered lead | Partial lead after that | Notes |
|---|---:|---|---|
| ECMWF IFS | D14 | None | D15–D16 absent |
| NOAA GFS | D15 | None | D16 absent |
| DWD ICON | D7 | None | D8 onward absent |
| JMA GSM | D10 | None | D11 onward absent |
| Canada GEM | D9 | D10: 13/57 courses (171/741 hours) | D11 onward absent |
| ECMWF AIFS | D14 | None | D15–D16 absent |
| Visual Crossing | D13 | None | D14–D16 absent |
| Foreca | D5 | D6: 13/57 courses (228/741 hours) | D7 onward absent |

## Interpretation

1. **The live cache is not globally limited to D1–D2.** At this audit time, Open-Meteo, Visual Crossing, and Foreca all provide full 13-hour temperature coverage for all 57 courses over at least the first five lead days.
2. **The eight sources have different native forecast horizons.** The current data show clear source-specific cutoffs: DWD ICON D7, GEM D9, JMA GSM D10, Foreca D5, Visual Crossing D13, ECMWF IFS/AIFS D14, and NOAA GFS D15.
3. **The historical archive gap is a separate issue.** The 60-day archive audit found historical forecast vintages with numeric temperatures concentrated in D1–D2. The current live cache proves that broader lead coverage is available now, but it cannot reconstruct the missing values in old immutable vintages.
4. **No evidence supports changing model weights.** This audit measures availability only; it does not compare forecasts against CWA actual observations.

## Next engineering action

Keep the production archiver and all production branches unchanged. In the preview branch, add a pre-archive completeness gate/report that records per-source, per-course, per-lead numeric temperature coverage at the moment a vintage is captured. Preserve partial data with explicit coverage metadata rather than silently treating an empty source/day as a valid complete forecast. Do not block the entire 57-course vintage merely because a model's native horizon ends earlier; classify expected horizon limits separately from unexpected missing data.

## Safety

Read-only audit only. No production UI, forecast code, source weights, cache branch, archive branch, or deployment was modified.
