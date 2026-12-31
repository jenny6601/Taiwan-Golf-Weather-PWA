# V33 all-source CWA calibration and forecast engine (development only)

This branch is isolated from `main`. It does not change the production PWA or its scoring weights.

## Source registry
Six numerical model feeds (ECMWF IFS, NOAA GFS, DWD ICON, JMA GSM, Canada GEM, ECMWF AIFS), Visual Crossing, Foreca, WWO, Xweather, WeatherAPI and AccuWeather are recognized. A source contributes only when its timestamp/course/variable row exists and is finite. Not-yet-connected feeds are omitted automatically; no synthetic values are created.

## Forecast fusion
`pwa/forecast-fusion-engine.js` computes temperature, hourly precipitation amount and rain probability independently. It excludes missing values and renormalizes the remaining weights for each variable. Once CWA verification metrics meet the configured minimum sample count, inverse MAE / wet-weighted rainfall error / Brier score determines source weights. Until then, the source receives a neutral prior rather than a fabricated skill score.

CWA observations are never included as forecast inputs. They are used only for retrospective calibration and quality control.

## Verification alignment
- Rainfall: forecast period start must be aligned to the matching CWA accumulated-hour interval; source-specific preceding-hour versus timestamped-period semantics must be honored.
- Temperature: point forecast is matched to the same local valid hour.
- Pair key: course + local valid date + valid hour + forecast vintage + source.
- Missing forecast or observation values are skipped, never filled with zero.
- Report MAE, RMSE, bias, Brier, POD, FAR and CSI; show sample count and distinct forecast vintages.
- Keep lead times separate; do not mix 1-day and 10-day skill.

## Data availability caveat (2026-12-31)
The first WWO/Xweather archive vintages were collected on Dec 30–31 and forecast future valid hours. Those hours have not all matured into retrospective CWA observations yet. Therefore they cannot support a valid accuracy ranking or learned weights today. The engine uses neutral priors until matched CWA pairs mature.

## Acceptance
Do not promote to `main` until each provider has nonzero matched pairs, the timestamp alignment has passed tests, and at least 20 independent forecast vintages are available for source weighting. Production V33 rain/temperature score weights remain unchanged.
