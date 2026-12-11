# Taiwan Golf Weather PWA V33 — rainfall and temperature preview

Date: 2026-12-02

## Scope
- Preview branch only; preserve the existing V32.3 page structure, CSS, labels, chart layout, controls, and course selector.
- Adopt the isolated Stage 22L Visual Crossing split-time implementation: rainfall uses the raw hourly precipitation-period key; temperature/feels-like and other weather fields use the following-hour key.
- Keep rainfall-only availability independent from temperature/wind completeness.
- Prefer the eight-source hourly precipitation-probability median whenever at least three valid source probabilities exist for that hour. The Open-Meteo ensemble probability is a fallback only when fewer than three native source probabilities are available; it must not overwrite a sufficiently covered eight-source result.
- Keep rainfall amount as a separately calculated field using valid hourly precipitation amounts; missing values are not zero-filled.
- Add conservative temperature-source daily outlier handling. A source-hour is flagged only when it differs from the hour median by at least 4°C and a supporting cluster within 2.5°C contains at least max(4, ceil(62.5% of valid sources)). A source is excluded from temperature fusion for that date only if flagged in at least 3 hours and at least 25% of its valid hours. Single-hour outliers and split clusters are retained.
- Historical weights remain subject to the existing evidence gates; this preview does not introduce or tune weights.

## Validation
- Regression tests cover VC raw 05:00–18:00 time mapping, rain/weather key separation, persistent temperature outliers, and isolated one-hour outliers.
- Inline JavaScript syntax check is required in GitHub Actions.
- Live forecast accuracy still requires paired CWA observation evaluation over multiple independent rain events and dates. No claim of proven accuracy improvement is made before that evidence is collected.

## Safety
- No CSS or HTML layout changes.
- No main-branch changes, production cache changes, production deployment, or writes to the immutable verification-history archive.
