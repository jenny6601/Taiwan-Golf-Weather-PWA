# Stage 22L — split VC rainfall and weather time axes

## Problem confirmed
The current PWA's Visual Crossing loader shifted the provider timestamp by +1 hour for the entire row. That shifted precipitation amount/probability as well as temperature, apparent temperature, wind, humidity and other weather fields. The canonical archive verifier, however, uses VC raw `time` for rainfall and `weather_time` (+1 hour) for non-rain weather fields.

Stage 22K's paired historical test also found the +1-hour rainfall shift degraded event probability skill on the available sample. The 26 wet course-hour pairs were concentrated in one regional event, so the result is directional rather than a final model ranking.

## Isolated candidate change
- Keep VC `time` as the weather-time key (+1 hour) for temperature/feels-like/wind/humidity.
- Add `rainTime` as the raw VC rainfall-period hour for precipitation amount and probability.
- Include VC raw 05:00–18:00: raw 05:00 contributes weather 06:00 only; raw 06:00–17:00 contributes rainfall at its raw hour and weather at the following hour; raw 18:00 contributes rainfall 18:00 only.
- In `consensusRows`, compute rainfall medians and weighted rainfall from `rainTime` matches, while non-rain weather fields continue using `time`.
- Preserve all other providers' existing same-hour behavior.

## Regression tests
The Node test verifies both provider loader outputs and fusion behavior at 06:00, 07:00 and 18:00. CI also syntax-checks inline JavaScript in `index.html`.

## Safety
This is a test-only branch and draft PR targeting the isolated preview branch. It does not modify main, formal UI layout, published cache, verification weights, or production deployment. Do not merge or deploy until tests and preview acceptance pass.
