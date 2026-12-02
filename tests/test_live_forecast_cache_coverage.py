import unittest
from datetime import date, datetime, timezone, timedelta

from scripts.live_forecast_cache_coverage import summarize_cache


class LiveForecastCacheCoverageTests(unittest.TestCase):
    def make_courses(self, today, kind):
        valid_date = (today + timedelta(days=1)).isoformat()
        names = [f"Course {i:02d}" for i in range(57)]
        payloads = {}
        for name in names:
            if kind == "models":
                payloads[name] = {"courses": {name: {"dates": {valid_date: {"modelRows": {}}}}}}
            else:
                payloads[name] = {"courses": {name: {valid_date: {"providers": {}}}}}
        return names, payloads, valid_date

    def test_open_meteo_counts_numeric_temperature_hours_only(self):
        today = date(2026, 12, 2)
        names, payloads, valid_date = self.make_courses(today, "models")
        payloads[names[0]]["courses"][names[0]]["dates"][valid_date]["modelRows"]["ECMWF IFS"] = [
            {"time": "06:00", "available": True, "temp": 20.0},
            {"time": "07:00", "available": True, "temp": None},
            {"time": "18:00", "available": True, "temp": 22.0},
            {"time": "19:00", "available": True, "temp": 23.0},
        ]
        index = {"courses": {name: f"courses/{i}.json" for i, name in enumerate(names)},
                 "model_names": ["ECMWF IFS"]}
        rows = summarize_cache(index, payloads, "Open-Meteo", today,
                               "2026-12-02T08:00:00+00:00", 4)
        row = rows[0]
        self.assertEqual(row["courses_with_temperature"], 1)
        self.assertEqual(row["numeric_temperature_hours"], 2)
        self.assertEqual(row["expected_temperature_hours"], 57 * 13)

    def test_provider_cache_reports_missing_courses(self):
        today = date(2026, 12, 2)
        names, payloads, valid_date = self.make_courses(today, "provider")
        payloads[names[0]]["courses"][names[0]][valid_date]["providers"]["Foreca"] = {
            "status": "ok",
            "hourly": [
                {"time": f"{hour:02d}:00", "temperature_2m": 21.5}
                for hour in range(6, 19)
            ],
        }
        index = {"courses": {name: f"courses/{i}.json" for i, name in enumerate(names)}}
        rows = summarize_cache(index, payloads, "Foreca", today,
                               "2026-12-02T08:00:00+00:00", 36)
        row = rows[0]
        self.assertEqual(row["courses_with_temperature"], 1)
        self.assertEqual(row["numeric_temperature_hours"], 13)
        self.assertEqual(len(row["missing_courses"]), 56)

    def test_stale_cache_is_flagged_not_hidden(self):
        today = date(2026, 12, 2)
        names, payloads, _ = self.make_courses(today, "models")
        index = {"courses": {name: f"courses/{i}.json" for i, name in enumerate(names)},
                 "model_names": ["ECMWF IFS"]}
        rows = summarize_cache(index, payloads, "Open-Meteo", today,
                               "2026-12-01T00:00:00+00:00", 4)
        self.assertFalse(rows[0]["cache_fresh"])


if __name__ == "__main__":
    unittest.main()
