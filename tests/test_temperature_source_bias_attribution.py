import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from temperature_source_bias_attribution import analyze


class TemperatureSourceBiasAttributionTests(unittest.TestCase):
    def test_signed_bias_is_calculated_against_hourly_median(self):
        values = {
            "A": 20.0, "B": 21.0, "C": 22.0, "D": 23.0,
            "E": 24.0, "F": 25.0, "G": 26.0, "H": 27.0,
        }
        report = {
            "courses": {
                "Test Course": {
                    "2026-12-04": {
                        "hourly": {
                            "09:00": {
                                "source_temperatures_c": values,
                                "source_count": 8,
                            }
                        }
                    }
                }
            }
        }
        result = analyze(report)
        stats = result["source_statistics"]
        self.assertEqual(stats["A"]["overall"]["mean_bias_vs_median_c"], -3.5)
        self.assertEqual(stats["H"]["overall"]["mean_bias_vs_median_c"], 3.5)
        self.assertEqual(stats["D"]["overall"]["mean_bias_vs_median_c"], -0.5)
        self.assertEqual(result["complete_eight_source_hours_by_date"]["2026-12-04"], 1)
        self.assertEqual(stats["H"]["most_often_highest_source_count"], 1)
        self.assertEqual(stats["A"]["most_often_lowest_source_count"], 1)

    def test_partial_source_hours_are_excluded_from_bias_ranking(self):
        report = {
            "courses": {
                "Course": {
                    "2026-12-06": {
                        "hourly": {
                            "09:00": {
                                "source_temperatures_c": {"A": 20, "B": 22, "C": 23, "D": 24},
                                "source_count": 4,
                            }
                        }
                    }
                }
            }
        }
        result = analyze(report)
        self.assertEqual(result["partial_hours_excluded_from_source_bias"]["2026-12-06"], 1)
        self.assertEqual(result["source_statistics"], {})


if __name__ == "__main__":
    unittest.main()
