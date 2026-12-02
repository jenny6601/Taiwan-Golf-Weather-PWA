import gzip
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from temperature_coverage_audit import build_report, load_actual_weather


class TemperatureCoverageAuditTests(unittest.TestCase):
    def write_gzip_json(self, path, value):
        with gzip.open(path, "wt", encoding="utf-8") as stream:
            json.dump(value, stream)

    def test_daily_gate_requires_nine_distinct_matched_hours(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "observations").mkdir()
            (root / "forecasts").mkdir()
            snapshots = []
            for hour in range(6, 15):
                snapshots.append({
                    "snapshot_schema_version": 2,
                    "courses": {
                        "c1": {
                            "course_name": "Test Course",
                            "weather_station_code": "ST01",
                            "weather_station_observed_at": f"2026-12-01T{hour:02d}:10:00+08:00",
                            "weather_station_distance_km": 3.0,
                            "weather_station_quality_status": "passed",
                            "weather_station_observation_age_minutes": 10,
                            "temperature_c": 20.0 + hour / 10,
                        }
                    },
                })
            with gzip.open(root / "observations" / "2026-12-01.jsonl.gz", "wt", encoding="utf-8") as stream:
                for item in snapshots:
                    stream.write(json.dumps(item) + "\n")
            forecast = {
                "issue_date": "2026-11-30",
                "issued_at": "2026-12-01T12:00:00+08:00",
                "forecast_cache_generated_at": "2026-12-01T11:00:00+08:00",
                "model_generated_at": {"ECMWF IFS": "2026-12-01T10:00:00+08:00"},
                "sources": ["ECMWF IFS", "Foreca"],
                "course_count": 1,
                "courses": {
                    "Test Course": {
                        "valid_dates": {
                            "2026-12-01": {
                                "lead_days": 1,
                                "sources": {
                                    "ECMWF IFS": [
                                        {"time": f"{hour:02d}:00", "weather_time": f"{hour:02d}:00", "temp_c": 22.0}
                                        for hour in range(6, 15)
                                    ]
                                },
                            }
                        }
                    }
                },
            }
            self.write_gzip_json(root / "forecasts" / "2026-11-30.json.gz", forecast)
            report = build_report(root, today=date(2026, 12, 2))
            self.assertEqual(report["forecast_record_count"], 1)
            row = report["records"][0]
            self.assertEqual(row["forecast_hour_count"], 9)
            self.assertEqual(row["observation_matched_hour_count"], 9)
            self.assertTrue(row["daily_extrema_gate_met"])
            coverage = report["forecast_archive_coverage_by_source_lead"]
            source_rows = {item["source"]: item for item in coverage if item["lead_day"] == 1}
            self.assertEqual(len(source_rows), 8)
            self.assertEqual(source_rows["ECMWF IFS"]["course_dates_with_numeric_temperature"], 1)
            self.assertEqual(source_rows["ECMWF IFS"]["numeric_temperature_hours"], 9)
            self.assertEqual(source_rows["Foreca"]["course_dates_with_numeric_temperature"], 0)
            metadata = report["forecast_archive_vintage_metadata"][0]
            self.assertEqual(metadata["forecast_cache_age_hours_at_archive"], 1.0)
            self.assertEqual(metadata["model_generated_at"]["ECMWF IFS"]["age_hours_at_archive"], 2.0)
            self.assertFalse(metadata["foreca_timestamp_recorded"])

    def test_legacy_rainfall_only_snapshot_is_not_temperature_actual(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            root.mkdir(exist_ok=True)
            snapshots = [
                {
                    "snapshot_schema_version": 1,
                    "courses": {
                        "c1": {
                            "course_name": "Test Course",
                            "station_code": "ST01",
                            "station_observed_at": "2026-12-01T10:10:00+08:00",
                            "distance_km": 3.0,
                            "quality_status": "passed",
                            "precipitation_10m_mm": 0.0,
                        }
                    },
                },
                {
                    "snapshot_schema_version": 2,
                    "courses": {
                        "c1": {
                            "course_name": "Test Course",
                            "station_code": "ST01",
                            "station_observed_at": "2026-12-01T11:10:00+08:00",
                            "distance_km": 3.0,
                            "quality_status": "passed",
                            "precipitation_10m_mm": 0.0,
                        }
                    },
                },
            ]
            with gzip.open(root / "2026-12-01.jsonl.gz", "wt", encoding="utf-8") as stream:
                for snapshot in snapshots:
                    stream.write(json.dumps(snapshot) + "\\n")
            actual = load_actual_weather(root, date(2026, 12, 1))
            self.assertEqual(actual, {})

    def test_missing_observations_report_shortfall_instead_of_lowering_gate(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "observations").mkdir()
            (root / "forecasts").mkdir()
            snapshot = {
                "snapshot_schema_version": 2,
                "courses": {
                    "c1": {
                        "course_name": "Test Course",
                        "weather_station_code": "ST01",
                        "weather_station_observed_at": "2026-12-01T10:10:00+08:00",
                        "weather_station_distance_km": 3.0,
                        "weather_station_quality_status": "passed",
                        "weather_station_observation_age_minutes": 10,
                        "temperature_c": 21.0,
                    }
                },
            }
            with gzip.open(root / "observations" / "2026-12-01.jsonl.gz", "wt", encoding="utf-8") as stream:
                stream.write(json.dumps(snapshot) + "\n")
            forecast = {
                "issue_date": "2026-11-30",
                "courses": {
                    "Test Course": {
                        "valid_dates": {
                            "2026-12-01": {
                                "lead_days": 1,
                                "sources": {
                                    "ECMWF IFS": [
                                        {"time": f"{hour:02d}:00", "weather_time": f"{hour:02d}:00", "temp_c": 22.0}
                                        for hour in range(6, 19)
                                    ]
                                },
                            }
                        }
                    }
                },
            }
            self.write_gzip_json(root / "forecasts" / "2026-11-30.json.gz", forecast)
            report = build_report(root, today=date(2026, 12, 2))
            row = report["records"][0]
            self.assertEqual(row["forecast_hour_count"], 13)
            self.assertEqual(row["observation_matched_hour_count"], 1)
            self.assertFalse(row["daily_extrema_gate_met"])
            self.assertEqual(row["gate_shortfall_hours"], 8)


if __name__ == "__main__":
    unittest.main()
