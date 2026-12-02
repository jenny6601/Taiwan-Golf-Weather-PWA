import importlib.util
import unittest
from datetime import datetime, timezone
from pathlib import Path

MODULE_PATH = Path(__file__).parents[1] / "scripts" / "audit_model_freshness.py"
SPEC = importlib.util.spec_from_file_location("audit_model_freshness", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC and SPEC.loader
SPEC.loader.exec_module(MODULE)


class ModelFreshnessTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 2, 1, 0, tzinfo=timezone.utc)
        self.models = {
            model: "2026-12-02T00:30:00+00:00"
            for model in MODULE.CORE_MODELS
        }

    def test_all_models_fresh(self):
        report = MODULE.build_report({
            "generated_at": "2026-12-02T00:45:00+00:00",
            "course_count": 57,
            "model_generated_at": self.models,
        }, now=self.now)
        self.assertTrue(report["summary"]["all_models_fresh"])
        self.assertEqual(report["summary"]["FRESH"], 6)

    def test_one_stale_model_degrades_overall_status(self):
        self.models["ECMWF AIFS"] = "2026-12-01T20:00:00+00:00"
        report = MODULE.build_report({
            "generated_at": "2026-12-02T00:45:00+00:00",
            "model_generated_at": self.models,
        }, now=self.now)
        self.assertFalse(report["summary"]["all_models_fresh"])
        self.assertEqual(report["models"]["ECMWF AIFS"]["status"], "STALE")

    def test_missing_timestamp_is_not_replaced_by_index_timestamp(self):
        del self.models["NOAA GFS"]
        report = MODULE.build_report({
            "generated_at": "2026-12-02T00:45:00+00:00",
            "model_generated_at": self.models,
        }, now=self.now)
        self.assertEqual(report["models"]["NOAA GFS"]["status"], "MISSING")

    def test_naive_timestamp_is_invalid(self):
        self.models["JMA GSM"] = "2026-12-02T00:30:00"
        report = MODULE.build_report({
            "generated_at": "2026-12-02T00:45:00+00:00",
            "model_generated_at": self.models,
        }, now=self.now)
        self.assertEqual(report["models"]["JMA GSM"]["status"], "INVALID")

    def test_future_timestamp_is_invalid(self):
        self.models["DWD ICON"] = "2026-12-02T01:20:00+00:00"
        report = MODULE.build_report({
            "generated_at": "2026-12-02T00:45:00+00:00",
            "model_generated_at": self.models,
        }, now=self.now)
        self.assertEqual(report["models"]["DWD ICON"]["status"], "INVALID")


if __name__ == "__main__":
    unittest.main()
