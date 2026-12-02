# Stage 22K — Isolated rainfall-fusion validation

This branch is a test-only workspace. It does not change `main`, production UI, deployment, forecast weights, or published cache branches.

## Purpose
Compare the same course/date/hour pairs before and after the Visual Crossing rainfall time-alignment correction. The validation target is whether PWA identifies the correct rainy hours and continuous rain periods.

## Input
CSV columns (one row per source and valid hour):
`course,date,hour,version,source,probability,amount_mm,observed_mm`

- `version`: exactly two labels, e.g. `before` and `after`.
- `source`: six Open-Meteo models (IFS, GFS, ICON, JMA, GEM, AIFS), Visual Crossing (VC), Foreca, plus one fused output row labelled `FUSED`.
- `hour`: Taiwan local valid hour, 06:00 through 18:00 inclusive.
- `probability`: percent, 0–100; blank means unavailable.
- `amount_mm`: forecast hourly precipitation in mm; blank means unavailable.
- `observed_mm`: CWA quality-qualified actual rainfall for the same valid hour; blank means unavailable. Never replace missing observations with zero.

VC raw timestamp and mapped valid-hour timestamp must be retained in the upstream extraction/audit dataset; do not shift the Open-Meteo or Foreca hours.

## Run
`python -m unittest tests/test_stage22k_rainfall.py`
`python scripts/stage22k_rainfall_compare.py <paired-input.csv> --output stage22k-report.json`

## Acceptance
1. Same course/date/hour pairs in both versions; compare only paired valid observations.
2. 13-hour coverage table (06:00–18:00) reports the number and identity of available rainfall sources per hour.
3. Probability: Brier score; event detection: POD, FAR, CSI at a declared 50% threshold (sensitivity at 30% and 70% should also be reported).
4. Amount: MAE, RMSE, bias, separately all hours and wet hours in the full acceptance report.
5. Event timing: first onset, last wet hour, and each continuous rainy period, compared with CWA.
6. Report sample counts and missingness. Do not claim improvement when the paired CWA sample is inadequate.

The script currently reports all-hour amount scores and probability/event scores. Wet-hour-only scores and threshold sensitivity are explicit remaining acceptance items before this is considered complete.
