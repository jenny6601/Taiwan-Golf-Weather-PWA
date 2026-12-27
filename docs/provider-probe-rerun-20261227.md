# Isolated WWO / Xweather probe rerun

This documentation-only commit triggers the existing read-only `wwo-xweather-isolated-probe` workflow on the development branch.

- Scope: one pilot course (礁溪), one request per provider.
- Target date: 2027-01-03 (Asia/Taipei).
- Credentials: read from existing GitHub Actions secrets only; never printed or persisted.
- Output: sanitized diagnostic artifact only; production cache and formal branch are not modified.
- Purpose: verify authentication, forecast coverage, timestamp parsing, and available weather fields before designing a 57-course integration.

No production deployment or merge is authorized by this probe.
