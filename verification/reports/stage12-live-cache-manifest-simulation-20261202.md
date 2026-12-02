# Stage 12 — Live-cache capture manifest simulation

Date: 2026-12-02  
Branch: `preview/temperature-coverage-audit-main-20261202`  
PR: #21 (Draft; preview only)

## Method

The simulator `scripts/simulate_live_capture_manifest.py` imported the exact `archive_forecast_vintage()` implementation and ran the actual cache-fetch, hourly alignment, filtering, and normalization path against the published cache payloads.

- Open-Meteo `course-cache`: 57/57 course files
- Visual Crossing `visual-crossing-cache`: 57/57 course files
- Foreca `foreca-cache`: 57/57 course files
- Core cache index: `2026-12-02T08:51:57.756103Z`
- Replay capture time: 2026-12-02 16:52:57 Taiwan (core index generation + 1 minute)
- Cache ages at replay: Open-Meteo 0.02h, Visual Crossing 22.95h, Foreca 31.02h
- Course file fetch errors: 0

All archive and manifest writes were redirected to a temporary directory and discarded. No history branch, published cache branch, or production file was written.

## Raw versus normalized temperature coverage

Expected full daytime coverage is 57 courses × 13 hours = 741 numeric temperature hours per source/lead.

| Source | Last lead with temperature | Full-coverage leads | Partial lead |
|---|---:|---:|---|
| ECMWF IFS | D14 | D1–D14 | — |
| NOAA GFS | D15 | D1–D15 | — |
| DWD ICON | D7 | D1–D7 | — |
| JMA GSM | D10 | D1–D10 | — |
| Canada GEM | D10 | D1–D9 | D10: 171/741 (23.1%) |
| ECMWF AIFS | D14 | D1–D14 | — |
| Visual Crossing | D13 | D1–D13 | — |
| Foreca | D6 | D1–D5 | D6: 228/741 (30.8%) |

D1–D5 are complete across all eight sources and all 57 courses.

For every lead containing numeric source temperatures, raw numeric daytime hours and normalized numeric daytime hours were identical. No temperature-hour loss was observed in the current normalization path (100% retention of available raw numeric hours). Canada GEM D10 and Foreca D6 are partial native coverage, not normalization loss.

The provider-status counter was also corrected: VC/Foreca provider status is represented by the hourly rows admitted under provider-level `status=ok`; the prior implementation incorrectly looked for a row-level status field. A regression assertion now covers the counter aggregation.

## CI

Both workflows completed successfully on corrected PR head `c02ebe7b414cbf76b675fbef4ad1be4f1623c4bf`:

- Forecast quality regression: run `46855987164`, success.
- Daily temperature coverage audit, including live-cache simulation: run `46855987094`, success.

Artifact: `daily-temperature-coverage-audit` (run 46855987094).

## Conclusions and limitations

1. The current cache-to-archive normalization logic preserves all numeric daytime temperature hours present in the current live cache payloads.
2. The observed native horizon limits and partial leads match the earlier live-cache coverage audit.
3. This does not prove why historical archived vintages had D3+ gaps. The original cache indexes and payloads from those historical capture times were not retained, so the exact past capture-state cause remains unproven.
4. Forecast availability is not forecast accuracy. Accuracy still requires matching immutable forecast vintages to qualifying CWA observations.

## Safety

Preview-only. No merge, deployment, source-weight changes, production UI changes, history-branch writes, cache-branch writes, or workflow schedule changes.
