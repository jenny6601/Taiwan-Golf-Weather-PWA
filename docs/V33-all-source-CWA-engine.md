# V33 all-source forecast verification and fusion

Development branch only. The production `main` branch and its PWA assets are unchanged.

## Forecast feeds currently integrated
The V33 preview PWA's existing hourly fusion reads 11 active forecast feeds:
1. ECMWF IFS
2. NOAA GFS
3. DWD ICON
4. JMA GSM
5. Canada GEM
6. ECMWF AIFS
7. Visual Crossing
8. Foreca
9. WWO
10. Xweather
11. WeatherAPI

AccuWeather/OpenWeather are not counted as active forecast feeds until a verified hourly cache is actually connected. No placeholder or missing feed is represented as a real forecast.

## CWA verification
`scripts/verification_history.py` now archives WWO, Xweather and WeatherAPI hourly values in the same immutable forecast vintage as the six numerical models, Visual Crossing and Foreca. The existing CWA verification engine then scores all source rows against quality-controlled hourly CWA observations, with:
- rainfall amount: MAE, RMSE, bias, wet-hour MAE, POD, FAR and CSI;
- rainfall probability: Brier score;
- temperature: MAE, RMSE and bias;
- course, lead day, valid hour and forecast vintage kept separate.

Rainfall alignment is explicit: Open-Meteo model rows use preceding-hour semantics; Visual Crossing, WWO, Xweather and WeatherAPI are paired to their timestamped hourly period. Temperature is paired to the same local valid hour. Missing values are excluded, not zero-filled.

## Current evidence status (2026-12-31)
The existing Dec 31 forecast vintage was archived before this integration and is immutable, so it is not silently rewritten. The WWO/Xweather provider archive was collected on Dec 30–31 with forecast valid times that are not yet fully observed by CWA. Consequently, there is no defensible WWO/Xweather accuracy score or learned weight yet. New daily vintages created after this change will include all 11 feeds when the corresponding cache is fresh and available. Completed CWA pairs will accumulate as valid times pass.

## Fusion behaviour
The preview PWA already merges the six model rows with Visual Crossing, Foreca, WWO, Xweather and WeatherAPI. Each variable is fused independently; missing provider variables are omitted and the remaining sources are renormalized. Historical weights are only used after the existing minimum sample/vintage gates pass. Until then, the established robust median/equal-source fallback remains active.

CWA is the retrospective truth set, never a forecast input. No production V33 scoring weights are changed by this branch.
