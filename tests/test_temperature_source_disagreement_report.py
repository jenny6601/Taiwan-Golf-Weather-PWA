import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from temperature_source_disagreement_report import build_report


class TemperatureSourceDisagreementReportTests(unittest.TestCase):
    def test_report_merges_eight_sources_and_preserves_snapshot_age(self):
        date = "2026-12-06"
        core_models = {
            name: [{"time": "11:00", "temp": value}]
            for name, value in {
                "ECMWF AIFS": 22.4, "ECMWF IFS": 25.7, "NOAA GFS": 26.3,
                "DWD ICON": 24.3, "JMA GSM": 23.4, "Canada GEM": 25.3,
            }.items()
        }
        core = {
            "generated_at": "2026-12-02T01:56:00+00:00",
            "timezone": "Asia/Taipei",
            "courses": {"礁溪": {"dates": {date: {"modelRows": core_models}}}},
        }
        vc = {
            "generated_at": "2026-12-01T17:55:00+08:00",
            "courses": {"礁溪": {date: {"providers": {"Visual Crossing": {
                "hourly": [{"time": f"{date}T11:00", "temperature_2m": 24.9}]
            }}}}},
        }
        foreca = {
            "generated_at": "2026-12-01T09:51:00+08:00",
            "courses": {"礁溪": {date: {"providers": {"Foreca": {
                "hourly": [{"time": f"{date}T11:00", "temperature_2m": 28.21}]
            }}}}},
        }

        report = build_report(core, vc, foreca, dates=(date,), hours=("11:00",))
        hour = report["dates"][date]["hourly"]["11:00"]
        self.assertEqual(hour["source_count"], 8)
        self.assertEqual(hour["spread_c"], 5.81)
        self.assertEqual(hour["classification"], "source_disagreement")
        self.assertEqual(hour["excluded_sources"], [])
        self.assertEqual(report["snapshot_freshness"]["Foreca"]["age_hours_vs_newest_snapshot"], 16.08)
        self.assertIn("paired observations", report["interpretation"])


if __name__ == "__main__":
    unittest.main()
