import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from verification_history import build_capture_manifest_source_summary


class CaptureManifestSummaryTests(unittest.TestCase):
    ISSUE_DATE = "2026-12-02"
    VALID_DATE = "2026-12-03"
    HOURS = [f"{hour:02d}:00" for hour in range(6, 19)]

    def make_raw(self, available=True, include_temperature=True):
        return {
            "Course A": {
                self.VALID_DATE: {
                    "ECMWF IFS": {
                        "raw_rows": 13,
                        "raw_numeric_temperature_hours": 13 if include_temperature else 0,
                        "available_true_rows": 13 if available else 0,
                        "provider_status_ok_rows": 13,
                    }
                }
            }
        }

    def make_normalized(self, count=13):
        return {
            "Course A": {
                "valid_dates": {
                    self.VALID_DATE: {
                        "sources": {
                            "ECMWF IFS": [
                                {"time": hour, "weather_time": hour, "temp_c": 20.0}
                                for hour in self.HOURS[:count]
                            ]
                        }
                    }
                }
            }
        }

    def summary(self, raw, normalized, sources=None):
        return build_capture_manifest_source_summary(
            self.ISSUE_DATE, sources or ["ECMWF IFS"], raw, normalized
        )["ECMWF IFS"]["1"]

    def test_complete_raw_and_normalized_coverage(self):
        row = self.summary(self.make_raw(), self.make_normalized())
        self.assertEqual(row["raw_courses_with_numeric_temperature"], 1)
        self.assertEqual(row["raw_numeric_temperature_hours"], 13)
        self.assertEqual(row["normalized_courses_with_numeric_temperature"], 1)
        self.assertEqual(row["normalized_numeric_temperature_hours"], 13)
        self.assertEqual(row["normalization_retention_pct"], 100.0)
        self.assertEqual(row["provider_status_ok_rows"], 13)

    def test_partial_normalization_loss_is_quantified(self):
        row = self.summary(self.make_raw(), self.make_normalized(7))
        self.assertEqual(row["raw_numeric_temperature_hours"], 13)
        self.assertEqual(row["normalized_numeric_temperature_hours"], 7)
        self.assertEqual(row["normalization_retention_pct"], 53.8)

    def test_raw_numeric_values_are_visible_even_when_available_is_false(self):
        row = self.summary(self.make_raw(available=False), self.make_normalized(0))
        self.assertEqual(row["raw_numeric_temperature_hours"], 13)
        self.assertEqual(row["available_true_rows"], 0)
        self.assertEqual(row["normalized_numeric_temperature_hours"], 0)
        self.assertEqual(row["normalization_retention_pct"], 0.0)

    def test_source_absence_is_reported_without_division_by_zero(self):
        row = self.summary({}, {}, sources=["ECMWF IFS"])
        self.assertEqual(row["raw_numeric_temperature_hours"], 0)
        self.assertEqual(row["normalized_numeric_temperature_hours"], 0)
        self.assertIsNone(row["normalization_retention_pct"])

    def test_duplicate_hour_rows_do_not_inflate_normalized_hour_count(self):
        normalized = self.make_normalized()
        rows = normalized["Course A"]["valid_dates"][self.VALID_DATE]["sources"]["ECMWF IFS"]
        rows.append(dict(rows[0]))
        row = self.summary(self.make_raw(), normalized)
        self.assertEqual(row["normalized_numeric_temperature_hours"], 13)
        self.assertEqual(row["normalization_retention_pct"], 100.0)


if __name__ == "__main__":
    unittest.main()
