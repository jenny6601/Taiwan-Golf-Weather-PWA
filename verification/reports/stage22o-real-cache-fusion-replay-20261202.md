# Stage 22O — 57-course real-cache fusion replay

Date: 2026-12-02
Forecast date replayed: 2026-12-04 (Asia/Taipei)

## Method
- Read-only fetch of all 57 six-model `course-cache` course payloads and matching Visual Crossing course payloads.
- Executed the exact candidate `consensusRows()` function extracted from the Stage 22L branch.
- Compared two VC mappings against the same six-model inputs:
  - Baseline: raw VC 05:00–17:00 rows shifted +1h as a whole (13 VC rows).
  - Candidate: raw VC 05:00–18:00, with weather key shifted +1h and rainfall key retained at the raw hour (14 row objects; 13 rainfall slots and 13 weather slots across 06:00–18:00).
- The replay used the current unweighted median control. The verification weights file is in `warming_up` status and its rainfall weights are null; this is not a weighted production-fusion backtest.

## CI
- Stage 22O workflow run: https://github.com/jenny6601/Taiwan-Golf-Weather-PWA/actions/runs/46905522024 — success.
- Stage 22L regression workflow run: https://github.com/jenny6601/Taiwan-Golf-Weather-PWA/actions/runs/46905522022 — success.
- Artifact: `stage22o-real-cache-fusion-replay` (run 46905522024).

## Aggregate result
- 57/57 courses replayed; each had six core model rows and a complete 06:00–18:00 fused output.
- Baseline VC rows: 741 (13 × 57).
- Candidate VC row objects: 798 (14 × 57); split mapping yields 13 weather slots and 13 rainfall slots per course.
- Non-rain fields compared (temperature, feels-like, wind, gust, direction, humidity, cloud, UV, weather code, weather source count): **0 differences**.
- Rain-source count differences: **0**. In the hours where rainfall outputs changed, both versions retained seven rain sources (six models + VC); no source-count change was detected across the replay.
- Rainfall outputs changed in **17 field values across 8 courses** (probability and/or amount). This confirms the split changes rain timing/values where the underlying VC signal affects the median, while preserving non-rain outputs.

## Per-course rainfall differences

| Course | Hour | Baseline probability | Candidate probability | Baseline amount | Candidate amount |
|---|---:|---:|---:|---:|---:|
| 北投國華 | 09:00 | 29% | 16% | 0 mm | 0 mm |
| 大屯 | 09:00 | 29% | 16% | 0 mm | 0 mm |
| 揮皇 | 09:00 | 29% | 16% | 0 mm | 0 mm |
| 濱海 | 07:00 | 27% | 27% | 0.02 mm | 0 mm |
| 濱海 | 08:00 | 24% | 24% | 0 mm | 0.02 mm |
| 濱海 | 09:00 | 29% | 21% | 0 mm | 0 mm |
| 礁溪 | 06:00 | 74% | 74% | 0.1 mm | 0.2 mm |
| 礁溪 | 08:00 | 80% | 80% | 0.2 mm | 0.1 mm |
| 礁溪 | 09:00 | 79% | 16% | 0.1 mm | 0.2 mm |
| 礁溪 | 10:00 | 16% | 16% | 0.2 mm | 0.1 mm |
| 礁溪 | 15:00 | 16% | 0% | 0 mm | 0 mm |
| 翡翠 | 09:00 | 29% | 22% | 0 mm | 0 mm |
| 老淡水 | 09:00 | 29% | 16% | 0 mm | 0 mm |
| 黃金海岸（北海） | 07:00 | 27% | 27% | 0.02 mm | 0 mm |
| 黃金海岸（北海） | 08:00 | 24% | 24% | 0 mm | 0.02 mm |
| 黃金海岸（北海） | 09:00 | 29% | 21% | 0 mm | 0 mm |

The table contains 16 rows because some rows change both probability and amount; the aggregate counter is 17 individual changed output fields.

## Interpretation and limits
1. The test confirms the alignment correction is not a no-op: eight courses have at least one changed rainfall output on a rain-signal date.
2. Non-rain weather outputs are bit-for-bit unchanged in the tested fusion path.
3. Rain-source counts remain seven, so the change is timestamp alignment, not provider inclusion/exclusion.
4. This result does **not** establish that the candidate is more accurate. It is a structural replay against current forecast caches, not an observation-based score. Historical Stage 22K suggested raw-hour VC rainfall alignment was preferable, but that historical sample was small and concentrated in one event.
5. The first replay on 2026-12-02 was a dry-signal control: zero rain-output changes. The accepted signal replay date was changed to 2026-12-04 after checking VC forecast rain signals.

## Decision
- Stage 22O structural replay: **passed**.
- Forecast skill/accuracy acceptance: **pending additional paired observations and wet-event samples**.
- Keep PR #23 as Draft. Do not merge or deploy to production without explicit approval.
