# Stage 11 — Capture manifest regression tests

Date: 2026-12-02  
Scope: preview branch only; synthetic test data only.

## Implementation

Extracted `build_capture_manifest_source_summary()` as a pure aggregation function. The daily capture path now calls this helper to generate per-source/per-lead raw-versus-normalized coverage. This keeps production capture behavior unchanged while making the diagnostic arithmetic independently testable.

Added `tests/test_capture_manifest_summary.py` with five cases:

1. Complete raw and normalized coverage returns 100% retention.
2. Partial normalization loss is quantified (13 raw hours, 7 normalized hours, 53.8%).
3. Numeric raw temperatures remain visible when `available=false`, while normalized coverage is zero.
4. A fully absent source returns zero coverage and a null retention percentage, without division by zero.
5. Duplicate normalized hour rows are de-duplicated and do not inflate hourly coverage.

## CI results

Both workflows ran against PR #21 head `bae25bdca612a4140a2705dab85db9479ab1e469` and completed successfully:

- Forecast quality regression tests: run `46855386276`, success. Python compilation, JavaScript syntax, eight-source consensus tests, and full Python unittest discovery all passed.
- Daily temperature coverage audit: run `46855386280`, success. Synthetic regression tests, 60-day archived coverage audit, and live 57-course cache coverage audit all passed.

## Interpretation

The manifest summary calculation is regression-tested. These tests use controlled synthetic fixtures and do not prove the historical D3+ archive root cause. That requires a real capture manifest from a future daily vintage.

## Safety

- All changes remain in Draft PR #21 preview branch.
- No main branch, production UI, source weights, published cache branches, or immutable history files changed.
- No merge, deployment, historical backfill, or workflow schedule change.
