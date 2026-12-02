import gzip
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from temperature_pair_diagnostics import build_report, build_station_candidates


class TemperaturePairDiagnosticsTests(unittest.TestCase):
    def test_station_candidates_report_distance_and_elevation_without_substitution(self):
        report = build_station_candidates()
        beitou = {row["station_code"]: row for row in report["北投國華"]}
        self.assertEqual(beitou["C0AC40"]["station_minus_course_elevation_m"], 809)
        self.assertEqual(beitou["C0AI40"]["station_minus_course_elevation_m"], -235)
        self.assertEqual(beitou["C0AI40"]["selection_status"], "candidate_only_not_substituted")
        jiaoxi = {row["station_code"]: row for row in report["礁溪"]}
        self.assertEqual(jiaoxi["C0UB00"]["station_minus_course_elevation_m"], 109)
        self.assertEqual(jiaoxi["C0U600"]["station_minus_course_elevation_m"], -260)

    def test_pairs_include_station_attribution_and_error_metrics(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "observations").mkdir()
            (root / "forecasts").mkdir()

            snapshot = {
                "snapshot_schema_version": 2,
                "snapshot_at": "2026-12-02T10:00:00+08:00",
                "courses": {
                    "course-1": {
                        "course_id": "course-1",
                        "course_name": "礁溪",
                        "weather_station_code": "C0AC40",
                        "weather_station_name": "大屯山",
                        "weather_station_observed_at": "2026-12-01T09:20:00+08:00",
                        "weather_station_distance_km": 4.2,
                        "weather_station_quality_status": "passed",
                        "weather_station_observation_age_minutes": 10,
                        "temperature_c": 21.0,
                    }
                },
            }
            with gzip.open(root / "observations" / "2026-12-02.jsonl.gz", "wt", encoding="utf-8") as f:
                f.write(json.dumps(snapshot, ensure_ascii=False) + "\n")

            forecast = {
                "issue_date": "2026-11-30",
                "issued_at": "2026-11-30T06:00:00+08:00",
                "model_generated_at": {"ECMWF IFS": "2026-11-30T04:00:00Z"},
                "courses": {
                    "礁溪": {
                        "course_id": "course-1",
                        "valid_dates": {
                            "2026-12-01": {
                                "lead_days": 1,
                                "sources": {
                                    "ECMWF IFS": [{
                                        "time": "09:00",
                                        "weather_time": "09:00",
                                        "temp_c": 23.5,
                                    }]
                                },
                            }
                        },
                    }
                },
            }
            with gzip.open(root / "forecasts" / "2026-11-30.json.gz", "wt", encoding="utf-8") as f:
                json.dump(forecast, f)

            report = build_report(root, today=date(2026, 12, 2))
            self.assertEqual(report["pair_count"], 1)
            pair = report["pairs"][0]
            self.assertEqual(pair["station_code"], "C0AC40")
            self.assertEqual(pair["station_name"], "大屯山")
            self.assertEqual(pair["station_distance_km"], 4.2)
            self.assertEqual(pair["error_c_forecast_minus_observed"], 2.5)
            self.assertEqual(report["summary"][0]["MAE_C"], 2.5)
            self.assertEqual(pair["course_elevation_m"], 270)
            self.assertEqual(pair["station_elevation_m"], 1079)
            self.assertEqual(pair["station_minus_course_elevation_m"], 809)

    def test_station_beyond_15km_is_excluded(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "observations").mkdir()
            (root / "forecasts").mkdir()
            snapshot = {
                "snapshot_schema_version": 2,
                "courses": {
                    "course-1": {
                        "course_name": "礁溪",
                        "weather_station_code": "FAR",
                        "weather_station_name": "遠站",
                        "weather_station_observed_at": "2026-12-01T09:20:00+08:00",
                        "weather_station_distance_km": 18.0,
                        "weather_station_quality_status": "passed",
                        "temperature_c": 21.0,
                    }
                },
            }
            with gzip.open(root / "observations" / "2026-12-02.jsonl.gz", "wt", encoding="utf-8") as f:
                f.write(json.dumps(snapshot, ensure_ascii=False) + "\n")
            forecast = {
                "issue_date": "2026-11-30",
                "courses": {
                    "礁溪": {
                        "valid_dates": {
                            "2026-12-01": {
                                "lead_days": 1,
                                "sources": {
                                    "ECMWF IFS": [{"time": "09:00", "weather_time": "09:00", "temp_c": 23.5}]
                                },
                            }
                        }
                    }
                },
            }
            with gzip.open(root / "forecasts" / "2026-11-30.json.gz", "wt", encoding="utf-8") as f:
                json.dump(forecast, f)
            report = build_report(root, today=date(2026, 12, 2))
            self.assertEqual(report["pair_count"], 0)


if __name__ == "__main__":
    unittest.main()
