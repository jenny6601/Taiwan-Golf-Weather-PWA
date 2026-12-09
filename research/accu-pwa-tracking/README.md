# ACCU vs PWA Daily Forecast Tracking

This research-only branch stores a reproducible, read-only comparison of ACCU and Taiwan Golf Weather PWA forecasts. It does not change the production `main` branch, PWA UI, cache, or forecast engine.

## Scope
- Reference courses/areas: Jiaoxi (ACCU area 316308), Dongfang / Guishan (315130), Meilihua and Linkou / Linkou District (315048), Daxi (315132).
- Valid period: 06:00–18:00 Asia/Taipei.
- Variables: hourly air temperature, hourly precipitation probability, hourly precipitation amount; daily high/low and daily precipitation probability/amount where ACCU exposes only daily values.
- Wind and dew point are excluded from playability comparison.

## Comparison rules
1. Keep each forecast vintage separate. Record retrieval timestamp and the forecast valid date/hour.
2. Compare hourly values only against the same valid hour. Daily POP is not interchangeable with hourly POP.
3. If ACCU only exposes daily summary, label the comparison as daily-directional; do not fabricate hourly values.
4. Missing/null is not zero. Preserve nulls and note unavailable values.
5. ACCU is an external professional forecast reference, not ground truth. CWA observations are the independent verification target.
6. A disagreement between ACCU and PWA is not, by itself, evidence that either is wrong.
7. Record source page URL, timezone, location mapping, retrieval timestamp, and any page/version inconsistency.
8. Do not combine Meilihua and Linkou as independent regional ACCU references; both map to Linkou District. Keep the golf-course records distinct but flag the shared reference area.

## Files
- `daily-summary.csv`: one row per course, forecast valid date, and forecast vintage.
- `hourly-comparison.csv`: one row per course, forecast valid date, forecast vintage, and valid hour.
- `collection-notes.md`: daily capture limitations, missing-data notes, and methodological changes.

## Metrics to calculate after sufficient matched samples
- Temperature: mean bias (PWA − ACCU), MAE, RMSE, and hourly spread.
- Rain: hourly POP difference, rainfall amount difference, wet-hour detection, and daytime accumulated rainfall.
- Verification against CWA: calculate forecast error separately for ACCU and PWA when observation data are available.
- Stratify by course/region, lead time, forecast capture time, and wet/dry cases.

Do not tune PWA from a single day or from ACCU disagreement alone.
