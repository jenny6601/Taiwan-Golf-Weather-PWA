# WWO / Xweather pilot validation — 2026-12-27

## Execution
- Workflow: `WWO and Xweather isolated API probe`
- Run ID: `52121953268`
- Commit: `7c62c0024b4491570a75f2f68146dcd4e854cebb`
- Result: workflow and all steps succeeded.
- Target: 礁溪, 2027-01-03, Asia/Taipei.
- Providers were called once each; sanitized artifact only. No production cache write.

## Provider completeness
| Provider | HTTP | 06:00–18:00 rows | Temperature | Rain probability | Precipitation |
|---|---:|---:|---:|---:|---:|
| WWO | 200 | 13/13 | 13/13 | 13/13 | 13/13 |
| Xweather | 200 | 13/13 | 13/13 | 13/13 | 13/13 |
| WeatherAPI control | 200 | 13/13 | 13/13 | 13/13 | 13/13 |

## 09:00–15:00 temperature comparison
| Source | Mean °C | Range °C |
|---|---:|---:|
| WWO | 13.71 | 13.0–15.0 |
| Xweather | 11.14 | 10.0–12.1 |
| WeatherAPI | 13.73 | 12.6–14.6 |

The six-model cache snapshot generated at 2026-12-27 18:31 Taiwan time gives these 09:00–15:00 mean temperatures:
- ECMWF IFS: 14.36°C
- NOAA GFS: 12.47°C
- DWD ICON: 10.01°C
- JMA GSM: 11.99°C
- Canada GEM: 10.09°C
- ECMWF AIFS: 10.71°C

## Interpretation and integration gate
1. WWO and Xweather both pass the single-course API reachability and 13-hour field-completeness probe.
2. WWO is close to WeatherAPI and IFS/GFS on this one forecast vintage.
3. Xweather is materially cooler (about 2.6°C below WWO/WeatherAPI mean); it must remain an independent candidate and must not be given equal weight by default.
4. This is a forecast-vs-forecast comparison, not an accuracy validation: 2027-01-03 is a future valid date at probe time, so there is no CWA observation for this target yet.
5. Do not add either provider to the live PWA fusion or 57-course cache yet. Next step is a controlled multi-course, same-vintage pilot, then compare with quality-controlled CWA observations as valid dates pass.

## Safety
No credentials, raw provider payloads, or secrets are included. Formal main and production cache were not changed.
