# Taiwan Golf Weather V33 preview — forecast fusion acceptance

## Scope
- Development preview branch only. The `main` branch and the formal V32.3 PWA are unchanged.
- Preserve the current 57-course database and user interface.
- First target: Jiaoxi Golf Course, 2027-01-03, Taiwan local time.

## Temperature fusion change
The hourly temperature pool now uses a robust consensus:
1. Align all source rows by the same Taiwan-local hour.
2. Ignore null, non-numeric and unavailable rows.
3. Calculate the median and median absolute deviation (MAD).
4. Exclude extreme rows only when they exceed min(3.0 C, max(2.0 C, 1.5 × 1.4826 × MAD)).
5. If at least three eligible historical weights exist, use the weighted mean of retained sources; otherwise use a trimmed mean (drop one low and one high value when at least five sources remain).
6. Preserve raw source count, retained source count, fusion method, raw spread and retained-source temperature spread in each hourly row. External providers with fewer than 9 valid daylight hours are excluded from the fusion so the displayed usable-source count matches actual participation.

This is a stability / disagreement-control improvement, not proof of accuracy. It does not fabricate missing sources or use AccuWeather as ground truth.

## Current source boundary
- Existing production path: six Open-Meteo models, Visual Crossing and Foreca (when fresh and available).
- WWO and Xweather: API availability has previously been tested, but no traceable 57-course historical forecast cache or production integration is established by this change. They must remain excluded until per-course, per-hour cache provenance and freshness checks are implemented.
- CWA observations remain the primary verification truth. CWA township forecasts, where used, must be labelled as forecasts rather than observations.
- AccuWeather remains an independent comparison source, not a truth source.

## 2027-01-03 Jiaoxi acceptance
For each hour 06:00–18:00, retain source-level values and compare only identical valid times. Report:
- PWA fused temperature and each source temperature;
- source count and retained-source range;
- App-minus-provider differences;
- after the date has passed, CWA observed temperature, MAE, RMSE, Bias and ±1.5 C hit rate.

No numeric accuracy claim is allowed until CWA observations are available and paired to the forecast vintage captured before the valid hour.

## Release gates
- No formal deployment, merge, secret change or paid API expansion in this preview step.
- WWO/Xweather are not counted as active PWA sources until verified as participating in the exact hour and variable.
- Do not learn weights from the same holdout rows used to score them.
- If source disagreement remains high, show the spread and lower confidence rather than forcing agreement.

## CWA temperature bias correction (preview)
- The preview reads the existing CWA verification metrics endpoint and applies a conservative source-level temperature bias correction before robust fusion.
- Forecast minus observed bias is subtracted from each source temperature. Global lead-time bias is used by default; course-specific bias is used only when it has at least 100 paired samples and 8 distinct forecast vintages.
- Global eligibility requires at least 300 paired samples and 8 distinct forecast vintages. The correction is shrunk by sample count and vintage count, then capped to ±0.75 C.
- This is a provisional bias correction, separate from the formal inverse-MAE source weights. Formal temperature weights remain governed by the existing 200-pair / 20-vintage gate.
- At the current 2026-12-27 verification snapshot, the 7-day lead has 9 vintages for six eligible sources. The resulting provisional corrections are small and bounded: IFS +0.245 C, GFS +0.345 C, JMA -0.301 C, GEM +0.339 C, AIFS +0.071 C and Visual Crossing +0.177 C. Positive values indicate a warm bias and are subtracted from the forecast. DWD ICON and Foreca do not pass the current sample gate.
- These corrections are not yet an accuracy claim. Continue collecting independent CWA forecast/observation pairs and re-evaluate MAE, RMSE and bias on later vintages.
