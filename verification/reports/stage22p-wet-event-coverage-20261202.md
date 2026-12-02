# Stage 22P — independent wet-event coverage audit

Date: 2026-12-02 (Asia/Taipei)
Base: Stage 22L isolated rainfall/weather-time split branch
Scope: read-only audit of the immutable `verification-history` branch; no production UI, production cache, fusion weights, main branch, or deployment changes.

## Evidence inspected

- `verification/status.json` on `verification-history`:
  - latest observation snapshot: 2026-12-02 12:41:14 +08:00
  - 57/57 courses present; weather and rainfall coverage both 57.
  - latest forecast vintage date: 2026-12-02.
  - verification status remains `warming_up`; no active lead-day weights.
- `verification/metrics/latest.json`:
  - generated 2026-12-02 11:27:37 +08:00.
  - 5 evaluated forecast vintages, below the 20-vintage minimum for any source weighting.
  - hourly forecast/observation pairs exist only for lead days 1, 3 and 5.
  - lead 1: 226–228 source probability/amount samples; 0 observed wet samples.
  - lead 3: 57–171 source samples; 0 observed wet samples.
  - lead 5: 169–171 source samples for six core models and VC; 26 observed wet course-hour pairs. Those 26 pairs were already traced to one regional event (2026-11-24 09:00), so they are not 26 independent rain events.
  - Foreca coverage is incomplete: 171/228 at lead 1, 57/171 at lead 3, and 114/171 at lead 5.
  - JMA GSM and ECMWF AIFS have no native precipitation probability in these metrics; do not score a fabricated probability.
- The 2026-12-02 observation archive file is present and has complete 57-course coverage. Forecast vintage files for 2026-11-29 and 2026-12-02 were directly confirmed present; missing dates queried in this audit were not assumed to exist.

## Coverage table

| Lead day | Core model/VC matched hourly samples | Observed wet samples | Independent wet-event evidence |
|---:|---:|---:|---|
| 1 | 226–228 | 0 | None in current paired sample |
| 3 | 169–171 (Foreca 57) | 0 | None in current paired sample |
| 5 | 169–171 (Foreca 114) | 26 | One regional event only |
| 2, 4, 6–16 | 0 | 0 | No paired sample available yet |

## Findings

1. The current blocker is not simply the total number of rows. It is the lack of independent wet events and the lack of forecast-vintage coverage across lead days.
2. Dry-hour Brier scores alone cannot establish rain-event detection skill. The current sample has no observed wet cases at leads 1 and 3, and only one event at lead 5.
3. A source ranking or source-specific rainfall weight derived from this sample would be unstable and potentially misleading.
4. The existing 20-vintage, 20-global-wet-sample, and 10-course-wet-sample gates should remain closed. Do not lower them just to activate weights.
5. Stage 22L's VC raw-hour rainfall alignment remains a structural candidate only. Stage 22O replay showed changed values, not improved accuracy.

## Stage 22P decision

- Wet-event coverage audit: **completed**.
- Independent wet-event validation: **not yet statistically sufficient**.
- Rainfall source ranking/weight tuning: **blocked**.
- Production merge/deployment: **not authorized and not performed**.

## Next data-collection gate

Continue immutable forecast-vintage capture and ten-minute CWA observation archiving. On each audit, report:
- number of distinct wet event windows (not course-hour rows);
- number of independent wet dates and forecast issue vintages;
- paired samples by lead day and provider;
- provider missingness, especially Foreca;
- Brier/CSI/FAR and rainfall MAE only when the wet-event and vintage coverage is adequate.

Do not change the formal app or its UI during this accumulation period.
