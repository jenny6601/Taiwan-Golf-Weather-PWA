# Hourly Temperature Verification V1

## Scope

This is a read-only verification layer for the existing Taiwan Golf Weather forecast pipeline.

- Forecast hours: 06:00–18:00 Taiwan time.
- Variables: 2 m air temperature (°C), evaluated separately by source and forecast lead day.
- Sources: ECMWF IFS, NOAA GFS, DWD ICON, JMA GSM, Canada GEM, ECMWF AIFS, Visual Crossing, and Foreca.
- Observation reference: the existing CWA quality-controlled hourly weather archive.
- Reporting metrics: sample count, distinct forecast-vintage count, MAE, RMSE, and Bias.
- This V1 audit does not change the PWA UI, live forecast, source mix, deployment, or any fusion weights.

## Critical pairing rule

A forecast sample must be matched to the observation for the same course, valid date, and local hour. Its lead day must be calculated from the forecast snapshot's issue/archive date, not from the date the verification job happens to run.

Repeated hourly rows from one forecast snapshot are not independent forecast vintages. Report both sample count and distinct vintage count; do not use sample count alone to authorize weights.

## Weight eligibility gates

The audit reads the thresholds already recorded in `verification/weights.json`:

| Scope | Minimum paired samples per source and lead | Minimum distinct forecast vintages |
|---|---:|---:|
| Nationwide | 200 | 20 |
| Individual course | 100 | 10 |

A source/lead pair is eligible for weight review only when both counts pass and MAE, RMSE, and Bias are present. Eligibility is not automatic activation. Any future weighting change requires a separate review and out-of-sample comparison against the current equal-source median.

## Bias convention

Bias is forecast temperature minus observed temperature:

- Positive Bias: forecast tends too warm.
- Negative Bias: forecast tends too cold.
- Near-neutral: between -0.05°C and +0.05°C.

MAE is the primary ranking metric. RMSE penalizes larger misses; Bias identifies systematic warm/cold error.

## Run

From the verification-history branch:

```bash
python verification/temperature_audit.py \
  --metrics verification/metrics/latest.json \
  --weights verification/weights.json \
  --output verification/temperature_audit_latest.json
```

The generated JSON contains all 1–16 day lead buckets, provisional source rankings, per-course status, threshold eligibility, and warnings. Provisional rankings are descriptive only until the vintage gate passes.

## Initial audit (2026-12-02)

- The existing metrics artifact contains five evaluated vintages overall.
- For lead day 1, each of the eight sources has 54 paired samples but only one distinct vintage.
- For lead day 2, each of the eight sources has 56 paired samples but only one distinct vintage.
- No global source/lead pair currently meets the 200-sample and 20-vintage gate.
- No course/source/lead pair currently meets the 100-sample and 10-vintage gate.
- Temperature weights remain unpopulated and must remain inactive during warm-up.

The initial report is saved as `verification/temperature_audit_latest.json`.
