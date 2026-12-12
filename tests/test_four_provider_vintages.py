import importlib.util
import unittest
from pathlib import Path
from unittest.mock import patch
from datetime import datetime
from zoneinfo import ZoneInfo

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "collect_five_course_validation.py"
spec = importlib.util.spec_from_file_location("collector", MODULE_PATH)
collector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(collector)

class ForecastVintageTests(unittest.TestCase):
    def setUp(self):
        self.keys = patch.dict(collector.KEYS, {
            "Foreca": "test", "VisualCrossing": "test",
            "WeatherAPI": "test", "OpenWeather": "test"
        })
        self.keys.start()
        self.addCleanup(self.keys.stop)

    def assert_raw_row(self, rows):
        self.assertEqual(len(rows), 1)
        self.assertIn("raw_payload", rows[0])
        self.assertIsInstance(rows[0]["raw_payload"], dict)
        annotated = collector.annotate_vintage_rows(rows)
        self.assertEqual(annotated[0]["target_datetime"], annotated[0]["valid_time"])
        self.assertEqual(annotated[0]["target_date"], annotated[0]["valid_time"][:10])
        # Never fabricate provider issue time from retrieval time.
        self.assertIsNone(annotated[0]["issued_at"])

    def test_foreca_raw_payload_and_target_time(self):
        payload = {"time": "2026-12-13T09:00:00+08:00", "temperature": 21}
        with patch.object(collector, "request_json", return_value={"forecast": [payload]}):
            self.assert_raw_row(collector.rows_foreca(24.8, 121.7))

    def test_visual_crossing_raw_payload_and_target_time(self):
        payload = {"datetime": "09:00:00", "temp": 21}
        with patch.object(collector, "request_json", return_value={
            "days": [{"datetime": "2026-12-13", "hours": [payload]}]
        }):
            self.assert_raw_row(collector.rows_vc(24.8, 121.7))

    def test_weatherapi_raw_payload_and_target_time(self):
        payload = {"time": "2026-12-13 09:00", "temp_c": 21}
        with patch.object(collector, "request_json", return_value={
            "forecast": {"forecastday": [{"hour": [payload]}]}
        }):
            self.assert_raw_row(collector.rows_weatherapi(24.8, 121.7))

    def test_openweather_raw_payload_and_target_time(self):
        dt = int(datetime(2026, 12, 13, 1, tzinfo=ZoneInfo("UTC")).timestamp())
        payload = {"dt": dt, "temp": 21, "rain": {"1h": 0.2}}
        with patch.object(collector, "request_json", return_value={"hourly": [payload]}):
            self.assert_raw_row(collector.rows_openweather(24.8, 121.7))

if __name__ == "__main__":
    unittest.main()
