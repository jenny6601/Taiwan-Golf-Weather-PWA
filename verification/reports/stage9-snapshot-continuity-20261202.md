# Stage 9 — Snapshot continuity and forecast vintage diagnosis

Date: 2026-12-02  
Scope: read-only diagnosis; preview branch only.

## Executive finding

The historical D1–D2-only temperature archive is **not explained by the current cache horizon**. The live cache audit on 2026-12-02 found numeric daytime temperatures across all 57 course files through multiple later leads (IFS/AIFS D14, GFS D15, ICON D7, GSM D10, GEM D9 with partial D10, VC D13, Foreca D5 with partial D6). Therefore, the archive's D3+ absence is a historical capture-time coverage problem or capture/normalization mismatch, not evidence that these providers universally lack longer forecasts.

The exact historical cause is **not yet proven** because the old immutable forecast vintages do not contain the original per-course cache payloads or full raw cache-index snapshots from their capture times. Existing archived coverage summaries were added only for new vintages by the preview branch and cannot be retrofitted into old immutable vintages without violating the archive rule.

## Code-path findings

1. `archive_forecast_vintage()` creates at most one forecast vintage per Taiwan local date. Once a valid schema-v2/alignment-v3 archive with 57 courses and D1–D16 exists, subsequent runs return `already_archived` (or the legacy equivalent). It does not refresh that day's forecast if the first captured vintage had incomplete lead coverage.
2. Capture is gated to run only from 08:10 Taiwan time onward. The workflow itself is scheduled every ten minutes; the capture gate means the first eligible run depends on when the workflow actually starts and whether the cache publisher has completed.
3. The course cache index is checked for freshness (maximum age four hours) and exactly 57 course entries. Each course cache file is then fetched and normalized into the vintage. The script refuses to write if fewer than 57 course entries complete, so a partial course count should not silently become a valid archived vintage.
4. Open-Meteo rows are retained only when `available` is true and at least one supported weather field is non-null. Numeric temperature coverage is then stored as `temp_c`; source-specific `weather_time` is retained for verification alignment.
5. VC and Foreca indexes are independently freshness-gated. Their absence should remove those provider sources from a vintage, not remove the six Open-Meteo models.
6. The current live cache index and sampled course payload confirm the current structure has 57 courses and numeric 06:00–18:00 values on near-term and longer valid dates. This is a current-state observation only; it does not prove what those payloads contained on earlier vintage issue dates.

## Confirmed vs. unresolved

### Confirmed
- Current live caches contain D3+ temperature values and distinct native horizons.
- Historical archive audits found only D1–D2 numeric temperatures in the older archived vintages, with D3+ empty.
- The capture process is one-vintage-per-local-date and will not replace an already accepted vintage later that day.
- The workflow schedule is ten-minute cadence, but the forecast archive gate starts at 08:10 Taiwan time.
- The latest PR #21 forecast-quality regression CI and daily archive coverage audit both completed successfully.

### Not yet proven
- Whether older cache publisher runs actually emitted D3+ temperatures at the moment the corresponding vintage was captured.
- Whether the historical D3+ loss happened upstream in the publisher/cache, at archive capture time, or during a schema/availability normalization mismatch.
- Whether the scheduled 08:10-or-later run consistently followed the relevant cache publisher completion on each historical day.

## Next diagnostic required

For each future daily vintage, retain a capture manifest containing:
- workflow run ID and actual capture timestamp;
- all three cache-index `generated_at` values and computed ages;
- exact 57-course index count and per-source file-fetch success count;
- per-source D1–D16 numeric temperature course/hour counts **before** row normalization and **after** normalization;
- `available`-true count versus numeric-temperature count;
- per-source `model_generated_at` and valid-date horizon;
- issue date, valid date, lead day, and source-specific hour alignment.

This manifest must be written alongside the new vintage, without changing or rewriting old vintages. It will distinguish upstream missing data from capture/normalization loss on the next capture cycle.

## Safety
- No changes to `main`, the production UI, forecast weights, published cache branches, or the `verification-history` archive.
- No workflow schedule changes, no historical backfill, no merge, and no deployment.
