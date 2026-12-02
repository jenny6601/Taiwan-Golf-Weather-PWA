# Stage 10 — Forecast capture manifest

Date: 2026-12-02  
Branch: `preview/temperature-coverage-audit-main-20261202`  
Scope: preview-only implementation; no production activation.

## Implemented

The daily forecast archive path now creates a sidecar capture manifest for each newly captured forecast vintage:

`forecasts/manifests/YYYY-MM-DD.json.gz`

The manifest records:

- Taiwan-local capture timestamp and issue date.
- Open-Meteo/course-cache, Visual Crossing, and Foreca cache index generation timestamps and ages.
- Indexed course counts for the three cache families.
- Successfully fetched core course-file count and any failed core course fetches.
- Six model names and model generation timestamps.
- For each source and D1–D16: raw numeric-temperature course count, raw numeric-temperature hour count, raw row count, Open-Meteo `available=true` row count (where applicable), normalized course count, normalized numeric-temperature hour count, and normalization-retention percentage.

For Visual Crossing and Foreca, the manifest records provider `status=ok` row counts separately from the Open-Meteo `available=true` counter; these fields are not treated as equivalent.

The archive JSON itself also receives a compact manifest version/path pointer. The archive command result reports the sidecar path.

## Preservation behavior

- Existing same-day immutable vintages are not rewritten and do not receive a retroactive manifest.
- The sidecar is created only when a new complete 57-course forecast vintage is successfully captured.
- No historical archive branch was modified by this preview implementation.
- No source cache branch is written.
- No forecast weights, UI, main branch, or deployment were changed.

## Validation status

The code changes were tested at PR #21 head commit `a2d363b4502db23f1ef1da0d424b93006c82a9b5`.

- Forecast quality regression run `46854962693`: **success**.
- Daily temperature coverage audit run `46854962720`: **success**.
- Python syntax validation, inline JavaScript syntax validation, eight-source consensus tests, forecast verification regression tests, 60-day archive audit, and live 57-course cache audit all completed successfully.

These checks validate compilation and existing regression/audit paths. They do not execute a real production daily archive capture or prove that a new sidecar manifest has already been written. That first real manifest can only be observed after this preview code is explicitly merged and the next eligible scheduled capture runs.

## Next step

After PR #21 is explicitly approved and merged, the next scheduled daily capture will produce the first real manifest. Compare raw versus normalized per-source/per-lead counts to identify whether D3+ temperatures are absent upstream or lost during normalization. Do not merge or deploy as part of this stage.
