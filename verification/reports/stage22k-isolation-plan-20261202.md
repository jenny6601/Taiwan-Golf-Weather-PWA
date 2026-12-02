# Stage 22K — paired archive extraction and rainfall validation

## Safety
This branch is test-only. No production UI, production main, forecast cache, weights, workflows or deployment configuration are changed.

## Existing immutable data
The verification-history branch already stores:
- forecasts/YYYY-MM-DD.json.gz: daily forecast vintages for lead days 1, 3, 5, 7, 10 and 14.
- observations/YYYY-MM-DD.jsonl.gz: CWA course rainfall observations, station quality and observation timestamps.
- verification/metrics/latest.json, verification/weights.json and verification/status.json.

The current archive writer records Visual Crossing rows only for source timestamps 06:00–18:00. It does not preserve 05:00 for the 06:00 valid-hour interval. Therefore existing vintages can produce paired VC comparisons only for 07:00–18:00; 06:00 is explicitly unavailable for the shifted-after version. Do not fabricate that missing hour.

## Paired extraction
Run:
python scripts/stage22k_extract_rainfall_pairs.py --forecasts-dir <forecasts> --observations-dir <observations> --output stage22k-paired-rainfall.csv

The extractor:
- Uses CWA quality-passed stations within 15 km.
- Uses at least five valid 10-minute samples to form an hour; otherwise uses a rolling one-hour observation within 15 minutes of the hour end.
- Builds before and after rows for identical issue date, course, valid date, lead and source.
- Shifts only Visual Crossing one hour forward in the after version.
- Leaves other providers unchanged.
- Adds an unweighted available-source median control. This is a diagnostic, not the production PWA fusion.
- Retains observation method, station code and raw VC source timestamp.

## Scorecard
- Probability Brier and event POD/FAR/CSI at 30%, 50%, 70%.
- Amount all-hour and wet-hour MAE/RMSE/Bias.
- Separate probability-event and amount-event detection scores.
- First rain onset, last rain hour and continuous rainy periods.
- Hourly count and identity of the eight independent sources.

## Important limitations
The immutable forecast archive currently stores source forecasts, not the actual PWA fused output. The median control must never be described as the PWA production fusion. The current archive's VC 05:00 row is absent, so 06:00 cannot be scored after alignment until the archive writer is extended to retain raw 05:00–17:00 VC rows for future vintages.

No claim of improvement is valid until the extracted paired report shows adequate wet-event samples and identical forecast-vintage / observation keys in both versions.
