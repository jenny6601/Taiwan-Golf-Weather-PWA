# Stage 22K — paired archive extraction and rainfall validation

## Safety
This branch is test-only. No production UI, production main, published forecast cache, fusion weights or formal deployment configuration are changed. The PR may generate a preview-build check, which is not a production deployment.

## Canonical archive semantics (source-audited)
The archive writer is `scripts/verification_history.py` on the preview base branch:
- CWA rainfall actuals are grouped by the hour ending at the observation time.
- Rainfall uses at least **6** valid 10-minute observations; otherwise it may use a rolling 1-hour value within 15 minutes of the target hour end.
- Visual Crossing source rows are already retained for raw timestamps **05:00–17:00**.
- For Visual Crossing, `time` is the rainfall-period timestamp and `weather_time` is the following hour for temperature/wind/humidity alignment.
- The canonical rainfall verifier pairs Visual Crossing rainfall using its raw `time` hour (no +1 shift); other model rainfall rows use the preceding-hour convention.

This means the previous assumption that historical archives lacked VC 05:00 was incorrect. The archive already contains those hours. Do not change the collector to add another hour range.

## Paired extraction
Run:
python scripts/stage22k_extract_rainfall_pairs.py --forecasts-dir <forecasts> --observations-dir <observations> --output stage22k-paired-rainfall.csv

The extractor:
- Uses CWA schema version 2+ snapshots, quality-passed rainfall stations within 15 km.
- Matches the canonical 6-sample 10-minute rule and rolling 1-hour fallback.
- Builds the baseline `before` mapping and an experimental `after` mapping that shifts only Visual Crossing rainfall by +1 hour.
- Leaves all other providers unchanged.
- Scores only identical course/date/issue-date/lead/hour/source keys found in both versions.
- Adds an unweighted available-source median control. This is a diagnostic, not the production PWA fusion.

## First historical run — 2026-12-02
GitHub Actions run 46901013990 completed successfully and uploaded the paired CSV/JSON artifact.

- 5 archived forecast vintages existed, but only lead days 1, 3 and 5 overlapped with archived CWA rainfall observations.
- 570 matched course-hour keys per version; 9,780 paired source/control rows; zero unmatched before/after keys.
- There were 26 wet course-hour samples, all concentrated in one regional event: 2026-11-24 at 09:00. These are not 26 independent weather events.
- Foreca coverage was 342/570 valid course-hours (60%). Four additional hours had only five of eight independent providers.
- VC probability Brier score worsened from 0.0471 to 0.0538 under the +1-hour experiment; probability CSI fell from 0.714 to 0.595 and FAR rose from 0.265 to 0.390.
- VC all-hour rainfall amount MAE improved from 0.0549 mm to 0.0480 mm, but wet-hour amount MAE was unchanged at 0.5218 mm. This does not offset the probability/event-detection deterioration.
- The median-control Brier score also moved slightly worse (0.03276 to 0.03333); this is not the PWA production fusion.

## Interpretation
**Do not adopt the +1-hour shift for Visual Crossing rainfall.** The current canonical verifier already treats VC rainfall `time` as the rainfall period, while `weather_time` is used for non-rain weather variables. The paired result supports retaining the existing rainfall-hour mapping for now.

The sample is still too small for a broad model ranking: only one observed wet event and only three lead days are represented. More independent wet-weather vintages are required before any fusion-weight or production decision.

## Next work
1. Keep VC rainfall on the canonical raw-hour mapping; do not promote the experimental shift.
2. Accumulate more independent wet events and forecast vintages.
3. Improve source coverage, especially Foreca, before comparing eight-source fusion.
4. Add actual PWA fused forecast output to the immutable archive in a future isolated change, so the diagnostic median is not mistaken for production fusion.


## Follow-up quality-gate and CI confirmation
The extractor was aligned with the canonical archive verifier: schema version 2+ only and at least six valid 10-minute samples before summing an hour; otherwise it uses the rolling 1-hour fallback. GitHub Actions run 46901850308 passed all seven tests, extraction, scoring and artifact upload. The resulting artifact retained the same matched sample counts and metrics reported above.
