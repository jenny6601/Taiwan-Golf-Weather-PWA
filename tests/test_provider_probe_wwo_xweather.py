import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "provider_probe_wwo_xweather.py"
SPEC = importlib.util.spec_from_file_location("provider_probe", SCRIPT)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)


class ProviderProbeTests(unittest.TestCase):
    def test_null_values_are_not_zero_filled(self):
        self.assertIsNone(MODULE.number_or_none(None))
        self.assertIsNone(MODULE.number_or_none(""))
        self.assertEqual(MODULE.number_or_none("0"), 0.0)

    def test_wwo_description_parser(self):
        self.assertEqual(MODULE.first_desc([{"value": "Light rain"}]), "Light rain")
        self.assertIsNone(MODULE.first_desc([]))
        self.assertEqual(MODULE.first_desc("Cloudy"), "Cloudy")

    def test_thirteen_hour_coverage_requires_all_hours(self):
        full = [{"time": f"{hour:02d}:00", "temp_c": None} for hour in range(6, 19)]
        result = MODULE.summarize_provider("test", 200, full, "2026-12-25")
        self.assertEqual(result["daylight_hours_returned"], 13)
        self.assertTrue(result["complete_13_hours"])
        self.assertEqual(result["field_non_null_counts"]["temp_c"], 0)

    def test_partial_coverage_is_not_filled(self):
        partial = [{"time": f"{hour:02d}:00", "temp_c": 20} for hour in range(6, 18)]
        result = MODULE.summarize_provider("test", 200, partial, "2026-12-25")
        self.assertEqual(result["daylight_hours_returned"], 12)
        self.assertFalse(result["complete_13_hours"])

    def test_duplicate_hours_are_deduplicated_without_fabrication(self):
        rows = [
            {"time": "06:00", "temp_c": 18},
            {"time": "06:00", "temp_c": 19},
        ]
        result = MODULE.summarize_provider("test", 200, rows, "2026-12-25")
        self.assertEqual(result["daylight_hours_returned"], 1)
        self.assertEqual(len(result["rows"]), 1)


if __name__ == "__main__":
    unittest.main()
