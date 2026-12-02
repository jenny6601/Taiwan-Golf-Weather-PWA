import tempfile
import unittest
from pathlib import Path

from scripts.stage22r_rain_event_history_replay import reconcile, summarize_events


class Stage22RReplayTests(unittest.TestCase):
    def test_reconcile_reports_key_and_amount_differences(self):
        catalog = {
            ("Course A", "2026-11-24", 8): {"precip_mm": 0.2},
            ("Course A", "2026-11-24", 9): {"precip_mm": 0.0},
        }
        class Verifier:
            @staticmethod
            def name_key(value):
                return "".join(str(value).split()).casefold()
        canonical = {
            "coursea": {
                ("2026-11-24", 8): {"precip_mm": 0.2},
                ("2026-11-24", 10): {"precip_mm": 0.4},
            }
        }
        result = reconcile(catalog, canonical, Verifier)
        self.assertEqual(result["common_hour_count"], 1)
        self.assertEqual(result["catalog_only_hour_count"], 1)
        self.assertEqual(result["verifier_only_hour_count"], 1)

    def test_event_sensitivity_keeps_episode_and_regional_counts(self):
        hourly = {
            ("A", "2026-11-24", 8): {"precip_mm": 0.2},
            ("B", "2026-11-24", 10): {"precip_mm": 0.4},
            ("C", "2026-11-24", 17): {"precip_mm": 0.8},
        }
        one_hour = summarize_events(hourly, 1)
        two_hour = summarize_events(hourly, 2)
        self.assertEqual(one_hour["course_episode_count"], 3)
        self.assertEqual(one_hour["regional_window_count"], 3)
        self.assertEqual(two_hour["regional_window_count"], 2)


if __name__ == "__main__":
    unittest.main()
