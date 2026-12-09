# Collection notes

## Initial status
- Tracking schema initialized on a research-only branch.
- No historical matched ACCU/PWA hourly rows have been backfilled yet.
- The previously discussed 2026-12-09 ACCU pages exposed daily summaries inconsistently; those values are not inserted as matched hourly data.
- Daxi daily precipitation-probability page variants disagreed. Preserve each captured page/vintage separately once timestamped.

## Daily entry format
- Record a row only when the source and forecast-valid date are identifiable.
- For ACCU hourly unavailable, leave hourly fields blank and set `pairing_status` to `daily-only` or `unavailable`.
- Never infer hourly values from a daily POP or daily precipitation total.
