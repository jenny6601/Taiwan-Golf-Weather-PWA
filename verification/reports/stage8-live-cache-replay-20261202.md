# Stage 8 — Eight-source live-cache coverage replay (2026-12-02)

## Scope and method

This is a preview-only, non-writing replay of the latest Stage 6 live-cache audit totals through `build_forecast_coverage_summary()`. The source/lead fixture preserves the audited number of numeric daytime temperature hours and courses with data for each source/lead. It does not claim to recreate the original provider hourly rows; it tests the archive summarizer's classification against the measured live-cache coverage totals.

- 57 golf courses
- 13 daytime hours per course (06:00–18:00 Asia/Taipei)
- 741 expected temperature-hour samples per complete source/lead
- 8 forecast sources
- No writes to `verification-history`, `course-cache`, `visual-crossing-cache`, or `foreca-cache`

## Audited live-cache coverage replay

| Source | Complete through | Partial lead | Partial numeric hours | Expected classification after cutoff |
|---|---:|---:|---:|---|
| ECMWF IFS | D14 | — | — | D15–D16 beyond horizon |
| ECMWF AIFS | D14 | — | — | D15–D16 beyond horizon |
| NOAA GFS | D15 | — | — | D16 beyond horizon |
| DWD ICON | D7 | — | — | D8–D16 beyond horizon |
| JMA GSM | D10 | — | — | D11–D16 beyond horizon |
| Canada GEM | D9 | D10 | 171/741 (23.1%) | D11–D16 beyond horizon |
| Visual Crossing | D13 | — | — | D14–D16 beyond horizon |
| Foreca | D5 | D6 | 228/741 (30.8%) | D7–D16 beyond horizon |

## Acceptance result

- Complete leads classified as `complete`.
- GEM D10 and Foreca D6 classified as `partial` with the audited hour counts preserved.
- Leads after each source's final available lead classified as `beyond_available_horizon`.
- No `missing_within_available_horizon` classifications in this measured coverage profile.
- No archive/cache branch writes were performed.

The regression test is `tests/test_stage8_live_cache_replay.py`. It exercises the real archive coverage summarizer with a deterministic fixture derived from Stage 6 aggregate counts.

## Limitations

This validates coverage classification, not forecast accuracy, temperature bias, nor the correctness of the raw source hourly values. The Stage 6 cache audit remains the source for live coverage measurements. A full raw-row replay would require preserving/downloading all per-course source cache payloads as a separate immutable input bundle.

## Safety

Preview branch only. PR remains Draft and unmerged. No main changes, production UI changes, source-weight changes, cache publication, history archive writes, or production deployment.
