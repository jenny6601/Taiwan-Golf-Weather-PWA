import sys
import unittest
from pathlib import Path

# The implementation lives in scripts/; add that directory for GitHub Actions
# and local unittest discovery, which otherwise starts with tests/ on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from temperature_outlier_filter import filter_hourly_temperatures


class TemperatureOutlierFilterTests(unittest.TestCase):
    def cluster(self, outlier=19.0):
        return {
            "ECMWF IFS": 24.0,
            "NOAA GFS": 24.5,
            "DWD ICON": 25.0,
            "JMA GSM": 24.2,
            "Canada GEM": 25.2,
            "ECMWF AIFS": 24.8,
            "Visual Crossing": 24.4,
            "Foreca": outlier,
        }

    def test_isolated_extreme_source_is_removed_for_that_hour(self):
        report = filter_hourly_temperatures({"09:00": self.cluster()})
        hour = report["hours"]["09:00"]
        self.assertEqual(hour["excluded_sources"], ["Foreca"])
        self.assertEqual(hour["remaining_source_count"], 7)
        self.assertEqual(hour["status"], "outlier_excluded")
        self.assertEqual(report["daily_excluded_sources"], [])

    def test_two_competing_clusters_are_not_arbitrarily_filtered(self):
        values = {
            "A": 19.0, "B": 19.5, "C": 20.0, "D": 20.5,
            "E": 26.0, "F": 26.5, "G": 27.0, "H": 27.5,
        }
        report = filter_hourly_temperatures({"09:00": values})
        hour = report["hours"]["09:00"]
        self.assertEqual(hour["excluded_sources"], [])
        self.assertEqual(hour["status"], "source_disagreement")
        self.assertEqual(hour["remaining_source_count"], 8)

    def test_three_persistent_outlier_hours_exclude_source_for_day(self):
        hourly = {f"{h:02d}:00": self.cluster() for h in range(9, 12)}
        report = filter_hourly_temperatures(hourly)
        self.assertEqual(report["daily_excluded_sources"], ["Foreca"])
        self.assertTrue(report["source_daily_report"]["Foreca"]["excluded_for_entire_day"])
        for hour in report["hours"].values():
            self.assertNotIn("Foreca", hour["final_values"])

    def test_missing_and_non_finite_values_are_ignored(self):
        report = filter_hourly_temperatures({
            "09:00": {"A": 23, "B": None, "C": "NaN", "D": 24}
        })
        self.assertEqual(report["hours"]["09:00"]["remaining_source_count"], 2)
        self.assertEqual(report["hours"]["09:00"]["status"], "insufficient_sources")

    def test_jiaoxi_december_6_split_forecast_is_flagged_not_filtered(self):
        # Actual 2026-12-02 cache snapshot for Jiao Xi, 11:00 local.
        values = {
            "ECMWF AIFS": 22.4,
            "ECMWF IFS": 25.7,
            "NOAA GFS": 26.3,
            "DWD ICON": 24.3,
            "JMA GSM": 23.4,
            "Canada GEM": 25.3,
            "Visual Crossing": 24.9,
            "Foreca": 28.21,
        }
        report = filter_hourly_temperatures({"11:00": values})
        hour = report["hours"]["11:00"]
        self.assertEqual(hour["excluded_sources"], [])
        self.assertEqual(hour["status"], "source_disagreement")
        self.assertEqual(hour["remaining_source_count"], 8)

    def test_jiaoxi_december_4_normal_spread_is_not_filtered(self):
        # Actual 2026-12-02 cache snapshot for Jiao Xi, 13:00 local.
        values = {
            "ECMWF AIFS": 22.3,
            "ECMWF IFS": 24.1,
            "NOAA GFS": 23.4,
            "DWD ICON": 23.1,
            "JMA GSM": 21.7,
            "Canada GEM": 23.5,
            "Visual Crossing": 23.5,
            "Foreca": 24.9,
        }
        report = filter_hourly_temperatures({"13:00": values})
        hour = report["hours"]["13:00"]
        self.assertEqual(hour["excluded_sources"], [])
        self.assertEqual(hour["status"], "normal")

    def test_invalid_threshold_rejected(self):
        with self.assertRaises(ValueError):
            filter_hourly_temperatures({"09:00": self.cluster()}, deviation_c=0)


if __name__ == "__main__":
    unittest.main()
