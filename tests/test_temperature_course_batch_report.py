import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from temperature_course_batch_report import build_batch_report


class TemperatureCourseBatchReportTests(unittest.TestCase):
    def test_batch_joins_course_indexes_and_reports_hourly_spread(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            roots = {name: root / name for name in ("core", "vc", "foreca")}
            for path in roots.values():
                (path / "courses").mkdir(parents=True)
            rel = "courses/course-a.json"
            date = "2026-12-06"
            core_rows = {
                name: [{"time": "11:00", "temp": value}]
                for name, value in {
                    "ECMWF AIFS": 22.4, "ECMWF IFS": 25.7, "NOAA GFS": 26.3,
                    "DWD ICON": 24.3, "JMA GSM": 23.4, "Canada GEM": 25.3,
                }.items()
            }
            fixtures = {
                "core": {
                    "generated_at": "2026-12-02T01:56:00+00:00",
                    "timezone": "Asia/Taipei",
                    "courses": {"Test Course": {"dates": {date: {"modelRows": core_rows}}}},
                },
                "vc": {
                    "generated_at": "2026-12-01T17:55:00+08:00",
                    "courses": {"Test Course": {date: {"providers": {"Visual Crossing": {
                        "hourly": [{"time": f"{date}T11:00", "temperature_2m": 24.9}]
                    }}}}},
                },
                "foreca": {
                    "generated_at": "2026-12-01T09:51:00+08:00",
                    "courses": {"Test Course": {date: {"providers": {"Foreca": {
                        "hourly": [{"time": f"{date}T11:00", "temperature_2m": 28.21}]
                    }}}}},
                },
            }
            for name, data in fixtures.items():
                (roots[name] / rel).write_text(json.dumps(data), encoding="utf-8")
            indexes = {}
            for name in fixtures:
                indexes[name] = root / f"{name}-index.json"
                indexes[name].write_text(json.dumps({
                    "generated_at": fixtures[name]["generated_at"],
                    "courses": {"Test Course": rel},
                }), encoding="utf-8")

            report = build_batch_report(
                indexes["core"], indexes["vc"], indexes["foreca"],
                roots["core"], roots["vc"], roots["foreca"],
                dates=(date,),
            )
            self.assertEqual(report["course_count_reported"], 1)
            item = report["courses"]["Test Course"][date]
            self.assertEqual(item["hours_with_source_disagreement"], 1)
            self.assertEqual(item["hourly"]["11:00"]["source_count"], 8)
            self.assertEqual(item["hourly"]["11:00"]["spread_c"], 5.81)


if __name__ == "__main__":
    unittest.main()
