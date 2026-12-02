import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from verification_history import build_forecast_coverage_summary


class ForecastVintageCoverageTests(unittest.TestCase):
    def make_archive(self):
        courses = {}
        for i in range(57):
            name = f"Course {i:02d}"
            dates = {
                "2026-12-03": {
                    "lead_days": 1,
                    "sources": {
                        "ECMWF IFS": [
                            {"time": f"{hour:02d}:00", "weather_time": f"{hour:02d}:00", "temp_c": 20.0}
                            for hour in range(6, 19)
                        ],
                        "Foreca": [
                            {"time": f"{hour:02d}:00", "weather_time": f"{hour:02d}:00", "temp_c": 21.0}
                            for hour in range(6, 19)
                        ],
                    },
                },
                "2026-12-04": {
                    "lead_days": 2,
                    "sources": {
                        "ECMWF IFS": (
                            [
                                {"time": f"{hour:02d}:00", "weather_time": f"{hour:02d}:00", "temp_c": 20.0}
                                for hour in range(6, 19)
                            ] if i == 0 else []
                        ),
                    },
                },
            }
            courses[name] = {"valid_dates": dates}
        return {
            "issue_date": "2026-12-02",
            "sources": ["ECMWF IFS", "Foreca"],
            "courses": courses,
        }

    def test_complete_partial_and_native_horizon_are_distinguished(self):
        report = build_forecast_coverage_summary(self.make_archive())
        rows = {(r["source"], r["lead_day"]): r for r in report["source_lead"]}
        self.assertEqual(rows[("ECMWF IFS", 1)]["status"], "complete")
        self.assertEqual(rows[("ECMWF IFS", 2)]["status"], "partial")
        self.assertEqual(rows[("ECMWF IFS", 2)]["courses_with_temperature"], 1)
        self.assertEqual(rows[("ECMWF IFS", 3)]["status"], "beyond_available_horizon")
        self.assertEqual(rows[("Foreca", 1)]["status"], "complete")
        self.assertEqual(rows[("Foreca", 2)]["status"], "beyond_available_horizon")

    def test_missing_gap_before_later_available_lead_is_not_horizon_cutoff(self):
        archive = self.make_archive()
        for course in archive["courses"].values():
            course["valid_dates"]["2026-12-04"]["sources"]["ECMWF IFS"] = []
            course["valid_dates"]["2026-12-05"] = {
                "lead_days": 3,
                "sources": {
                    "ECMWF IFS": [
                        {"time": f"{hour:02d}:00", "weather_time": f"{hour:02d}:00", "temp_c": 20.0}
                        for hour in range(6, 19)
                    ]
                },
            }
        report = build_forecast_coverage_summary(archive)
        row = next(r for r in report["source_lead"] if r["source"] == "ECMWF IFS" and r["lead_day"] == 2)
        self.assertEqual(row["status"], "missing_within_available_horizon")


if __name__ == "__main__":
    unittest.main()
