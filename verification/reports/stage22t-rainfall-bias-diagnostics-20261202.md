# Stage 22T — rainfall amount and timing bias diagnostics
Date: 2026-12-02 (Asia/Taipei)

## Execution
- GitHub Actions run: [46912195139](https://github.com/jenny6601/Taiwan-Golf-Weather-PWA/actions/runs/46912195139) — **success**.
- Unit tests: 4/4 passed.
- Replay window: 60 days ending 2026-12-02; immutable `verification-history` observations checked out read-only.
- Forecast vintages: 5; 24 source/lead groups; usable paired leads: 1, 3 and 5.
- Result artifact: `stage22t-rainfall-bias-diagnostics`.

## Metrics
- Paired hours: MAE, RMSE, signed bias (forecast minus observed), over/underforecast counts.
- Observed wet hours (>0.1 mm): wet-hour MAE and signed bias.
- Detection: hit, miss, false alarm, POD, FAR, CSI.
- Course-level event timing: one-to-one episode matching with configurable maximum interval gap (default 6h), start-time offset, early/on-time/late counts and unmatched events.

Rain alignment: Visual Crossing uses row time; other sources use row time minus one hour. Positive amount bias means overforecast; negative means underforecast. Negative timing offset means early; positive means late.

## Lead-5 observed wet-hour diagnostics

| Source | Wet-hour MAE (mm) | Wet-hour bias (mm) | Hit | Miss | False alarm | CSI |
|---|---:|---:|---:|---:|---:|---:|
| Canada GEM | 0.558 | -0.327 | 25 | 1 | 7 | 0.7576 |
| Visual Crossing | 0.522 | -0.330 | 24 | 2 | 6 | 0.7500 |
| NOAA GFS | 0.519 | -0.458 | 22 | 4 | 4 | 0.7333 |
| JMA GSM | 0.473 | -0.019 | 26 | 0 | 12 | 0.6842 |
| ECMWF AIFS | 0.496 | -0.427 | 26 | 0 | 32 | 0.4483 |
| ECMWF IFS | 0.688 | -0.688 | 25 | 1 | 21 | 0.5319 |
| DWD ICON | 0.862 | -0.862 | 13 | 13 | 17 | 0.3023 |
| Foreca | — | — | 0 | 0 | 11 | — |

Foreca had 114 paired hours at lead 5 but none overlapped the observed wet hours; its wet-hour amount metrics and POD are unavailable. Do not interpret that as a measured zero-skill wet forecast.

## Other lead days
Lead 1 and lead 3 had no observed wet hours in the paired sample. All-hour MAE/bias and false alarms can be computed, but wet-hour amount error and event detection probability are not estimable for those leads.

## Important interpretation limits
- The 26 observed wet course-hour pairs at lead 5 trace to one regional rain episode. They are not 26 independent storm events.
- Five forecast vintages provide only a small number of independent forecast opportunities.
- The event start offsets were all zero for the matched lead-5 episodes, but this is a course-level overlap match within paired hours, not proof that the models predicted the true storm onset accurately.
- Amount bias among wet hours was negative for most sources in this single event; JMA GSM was close to neutral. This is a case-specific diagnostic, not a basis for permanent source ranking or weight changes.
- Stage 22R has now passed exact reconciliation: 1,140/1,140 course/date/hour keys and rainfall amounts match the canonical verifier with zero mismatches. The forecast-bias results nevertheless remain provisional because the daytime wet sample is one regional event repeated across five forecast vintages.

## Safety
Read-only history checkout. No changes to production UI, forecast caches, immutable archives, weights, main branch, or deployment.
