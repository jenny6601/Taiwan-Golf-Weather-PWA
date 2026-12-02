import gzip
import json
import tempfile
import unittest
from pathlib import Path

from audit_verification_readiness import audit


class VerificationReadinessTests(unittest.TestCase):
    def write_json(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def write_gzip_json(self, path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8") as stream:
            json.dump(value, stream)

    def write_gzip_jsonl(self, path, rows):
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt", encoding="utf-8") as stream:
            for row in rows:
                stream.write(json.dumps(row) + "\n")

    def test_detects_missing_forecast_vintages_and_warming_up_weights(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for day in ("2026-11-28", "2026-11-30"):
                self.write_gzip_json(root / "forecasts" / f"{day}.json.gz", {
                    "issue_date": day, "hour_alignment_version": 3,
                    "lead_days": list(range(1, 17)), "sources": ["ECMWF IFS"],
                    "courses": {"Course A": {"valid_dates": {"2026-11-29": {}}}},
                })
            self.write_json(root / "verification" / "weights.json", {
                "status": "warming_up", "minimum_evaluated_vintages": 20,
            })
            self.write_json(root / "verification" / "metrics" / "latest.json", {
                "evaluated_vintages": 2, "lead_days": {}, "variables": {}, "daily_variables": {},
            })
            result = audit(root)
            self.assertEqual(result["forecast_vintage_count"], 2)
            self.assertEqual(result["forecast_vintage_gaps"][0]["missing_calendar_days"], 1)
            self.assertIn("INSUFFICIENT_FORECAST_VINTAGES", result["issues"])
            self.assertIn("SOURCE_WEIGHTS_NOT_ACTIVE", result["issues"])
            self.assertEqual(result["overall_status"], "WARMING_UP")

    def test_observation_archive_counts_snapshots_and_station_quality(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_gzip_jsonl(root / "observations" / "2026-12-01.jsonl.gz", [{
                "snapshot_at": "2026-12-01T10:00:00+00:00",
                "snapshot_schema_version": 2,
                "courses": {
                    "1": {
                        "weather_station_code": "A001", "temperature_c": 22,
                        "weather_station_quality_status": "passed",
                        "weather_station_distance_km": 4,
                        "station_code": "A001", "precipitation_1h_mm": 0,
                        "quality_status": "passed", "distance_km": 4,
                    }
                },
            }])
            result = audit(root)
            self.assertEqual(result["observation_snapshot_count"], 1)
            self.assertEqual(result["observation_days"][0]["minimum_quality_weather_courses"], 1)
            self.assertEqual(result["observation_days"][0]["minimum_quality_rainfall_courses"], 1)

    def test_legacy_observation_snapshots_are_not_counted_as_weather_validation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_gzip_jsonl(root / "observations" / "2026-12-01.jsonl.gz", [
                {"snapshot_at": "2026-12-01T09:00:00+00:00", "snapshot_schema_version": 1, "courses": {"1": {"temperature_c": 22}}},
                {"snapshot_at": "2026-12-01T10:00:00+00:00", "snapshot_schema_version": 2, "courses": {"1": {
                    "weather_station_code": "A001", "temperature_c": 22,
                    "weather_station_quality_status": "passed", "weather_station_distance_km": 4,
                    "station_code": "A001", "precipitation_1h_mm": 0,
                    "quality_status": "passed", "distance_km": 4,
                }}},
            ])
            result = audit(root)
            day = result["observation_days"][0]
            self.assertEqual(day["snapshot_count"], 2)
            self.assertEqual(day["schema_v2_snapshot_count"], 1)
            self.assertEqual(day["minimum_quality_weather_courses"], 1)

    def test_latest_report_contributes_actual_hour_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_json(root / "verification" / "reports" / "2026-12-01.json", {
                "actual_course_hours": 1140, "actual_weather_course_hours": 399,
            })
            result = audit(root)
            self.assertEqual(result["actual_course_hours"], 1140)
            self.assertEqual(result["actual_weather_course_hours"], 399)
            self.assertEqual(result["latest_verification_report_date"], "2026-12-01")

    def test_only_ranks_sources_when_sample_and_vintage_gates_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.write_json(root / "verification" / "weights.json", {
                "status": "warming_up", "minimum_evaluated_vintages": 20,
            })
            self.write_json(root / "verification" / "metrics" / "latest.json", {
                "evaluated_vintages": 3,
                "lead_days": {"1": {
                    "ECMWF IFS": {"sample_count": 250, "distinct_vintage_count": 3, "MAE_mm": 0.2},
                    "NOAA GFS": {"sample_count": 250, "distinct_vintage_count": 3, "MAE_mm": 0.1},
                }},
                "variables": {}, "daily_variables": {},
            })
            result = audit(root)
            rain = result["lead_days"]["1"]["hourly_rainfall"]
            self.assertFalse(rain["ECMWF IFS"]["eligible_for_comparison"])
            self.assertNotIn("rank_by_MAE", rain["NOAA GFS"])

    def test_missing_history_returns_explicit_warming_up_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            result = audit(Path(tmp))
            self.assertEqual(result["overall_status"], "WARMING_UP")
            self.assertIn("VERIFICATION_METRICS_MISSING", result["issues"])
            self.assertIn("CWA_OBSERVATION_ARCHIVE_MISSING", result["issues"])


if __name__ == "__main__":
    unittest.main()
