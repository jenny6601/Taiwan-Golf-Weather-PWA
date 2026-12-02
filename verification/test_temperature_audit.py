import unittest

from temperature_audit import build_report


class TemperatureAuditTests(unittest.TestCase):
    def base_metrics(self):
        return {
            "verification_source": "CWA",
            "forecast_hours": "06:00-18:00",
            "verification_window_days": 60,
            "evaluated_vintages": 5,
            "variables": {
                "temperature_c": {
                    "lead_days": {
                        "1": {
                            "DWD ICON": {
                                "sample_count": 54,
                                "distinct_vintage_count": 1,
                                "MAE": 0.944,
                                "RMSE": 1.34,
                                "Bias": 0.033,
                            }
                        }
                    },
                    "by_course": {},
                }
            },
        }

    def base_weights(self):
        return {
            "minimum_global_variable_samples": 200,
            "minimum_global_variable_vintages": 20,
            "minimum_course_variable_samples": 100,
            "minimum_course_variable_vintages": 10,
            "variables": {
                "temperature_c": {
                    "lead_days": {"1": None},
                    "by_course": {},
                }
            },
        }

    def test_one_vintage_is_not_weight_eligible(self):
        report = build_report(self.base_metrics(), self.base_weights())
        self.assertEqual(report["overall_status"], "warming_up")
        self.assertEqual(report["global_eligible_source_lead_pairs"], 0)
        self.assertFalse(report["lead_days"]["1"]["sources"][0]["weight_eligible"])

    def test_thresholds_must_both_pass(self):
        metrics = self.base_metrics()
        metrics["variables"]["temperature_c"]["lead_days"]["1"]["DWD ICON"].update(
            sample_count=200, distinct_vintage_count=20
        )
        report = build_report(metrics, self.base_weights())
        self.assertEqual(report["global_eligible_source_lead_pairs"], 1)
        self.assertEqual(report["overall_status"], "eligible_for_weight_review")

    def test_course_diagnostics_rank_provisional_course_errors(self):
        metrics = self.base_metrics()
        metrics["variables"]["temperature_c"]["by_course"] = {
            "Course A": {"1": {
                "DWD ICON": {"sample_count": 1, "distinct_vintage_count": 1, "MAE": 1.0, "RMSE": 1.0, "Bias": -1.0},
                "Foreca": {"sample_count": 1, "distinct_vintage_count": 1, "MAE": 4.0, "RMSE": 4.0, "Bias": 4.0},
            }},
            "Course B": {"1": {
                "DWD ICON": {"sample_count": 1, "distinct_vintage_count": 1, "MAE": 0.5, "RMSE": 0.5, "Bias": 0.5},
                "Foreca": {"sample_count": 1, "distinct_vintage_count": 1, "MAE": 1.5, "RMSE": 1.5, "Bias": -1.5},
            }},
        }
        report = build_report(metrics, self.base_weights())
        diagnostics = report["course_diagnostics"]
        self.assertEqual(diagnostics["course_count"], 2)
        worst = diagnostics["lead_days"]["1"]["provisional_worst_courses"][0]
        self.assertEqual(worst["course"], "Course A")
        self.assertEqual(worst["worst_source"], "Foreca")
        self.assertEqual(worst["status"], "provisional")
        self.assertEqual(diagnostics["source_across_courses"]["1"]["Foreca"]["course_count"], 2)
        self.assertEqual(diagnostics["source_across_courses"]["2"], {})

    def test_populated_weights_are_flagged_for_review(self):
        weights = self.base_weights()
        weights["variables"]["temperature_c"]["lead_days"]["1"] = {"DWD ICON": 1.0}
        report = build_report(self.base_metrics(), weights)
        self.assertEqual(report["temperature_weights"]["weighting_status"], "review_required")
        self.assertTrue(any("weights are populated" in item for item in report["warnings"]))


if __name__ == "__main__":
    unittest.main()
