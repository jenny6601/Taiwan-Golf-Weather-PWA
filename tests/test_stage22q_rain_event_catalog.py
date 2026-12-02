import gzip
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from scripts.stage22q_rain_event_catalog import (
    build_course_episodes, cluster_regional_windows, load_hourly_rain,
)


class RainEventCatalogTests(unittest.TestCase):
    def test_consecutive_hours_form_one_course_episode(self):
        hourly = {
            ("Course A", "2026-11-24", 8): {"precip_mm": 0.2},
            ("Course A", "2026-11-24", 9): {"precip_mm": 1.1},
            ("Course A", "2026-11-24", 11): {"precip_mm": 0.3},
            ("Course A", "2026-11-24", 12): {"precip_mm": 0.1},
        }
        episodes = build_course_episodes(hourly)
        self.assertEqual([(e["start_hour"], e["end_hour"]) for e in episodes], [(8, 9), (11, 11)])
        self.assertEqual(episodes[0]["wet_hours"], 2)

    def test_regional_windows_merge_overlapping_course_episodes(self):
        episodes = [
            {"course": "A", "date": "2026-11-24", "start_hour": 8, "end_hour": 9, "rain_mm": 2.0},
            {"course": "B", "date": "2026-11-24", "start_hour": 10, "end_hour": 11, "rain_mm": 1.0},
            {"course": "C", "date": "2026-11-24", "start_hour": 17, "end_hour": 18, "rain_mm": 3.0},
        ]
        windows = cluster_regional_windows(episodes, merge_gap_hours=2)
        self.assertEqual(len(windows), 2)
        self.assertEqual(windows[0]["course_count"], 2)
        self.assertFalse(windows[0].get("regional_windows_are_synoptic_events", False))

    def test_quality_distance_and_schema_filters_are_applied(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "2026-11-24.jsonl.gz"
            rows = []
            for minute in range(0, 60, 10):
                stamp = f"2026-11-24T09:{minute:02d}:00+08:00"
                rows.append({"snapshot_schema_version": 2, "courses": {
                    "1": {"course_name": "Good", "station_code": "A", "station_observed_at": stamp,
                          "quality_status": "passed", "distance_km": 5, "precipitation_10m_mm": 0.2},
                    "2": {"course_name": "Far", "station_code": "B", "station_observed_at": stamp,
                          "quality_status": "passed", "distance_km": 20, "precipitation_10m_mm": 0.2},
                    "3": {"course_name": "Bad", "station_code": "C", "station_observed_at": stamp,
                          "quality_status": "failed", "distance_km": 2, "precipitation_10m_mm": 0.2},
                }})
            with gzip.open(path, "wt", encoding="utf-8") as handle:
                for row in rows:
                    handle.write(json.dumps(row) + "\n")
            hourly = load_hourly_rain(Path(tmp), date(2026, 11, 1))
            self.assertIn(("Good", "2026-11-24", 8), hourly)
            self.assertNotIn(("Far", "2026-11-24", 8), hourly)
            self.assertNotIn(("Bad", "2026-11-24", 8), hourly)
            self.assertAlmostEqual(hourly[("Good", "2026-11-24", 8)]["precip_mm"], 1.2)


if __name__ == "__main__":
    unittest.main()
