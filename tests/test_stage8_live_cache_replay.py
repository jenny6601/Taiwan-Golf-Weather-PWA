import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from verification_history import build_forecast_coverage_summary


ISSUE_DATE = "2026-12-02"
COURSE_COUNT = 57
HOURS = list(range(6, 19))
EXPECTED = {
    "ECMWF IFS": (14, {}),
    "ECMWF AIFS": (14, {}),
    "NOAA GFS": (15, {}),
    "DWD ICON": (7, {}),
    "JMA GSM": (10, {}),
    "Canada GEM": (9, {10: 171}),
    "Visual Crossing": (13, {}),
    "Foreca": (5, {6: 228}),
}


def distribute_hours(total_hours, courses_with_data):
    """Build a deterministic fixture preserving audited course/hour totals."""
    allocations = [0] * COURSE_COUNT
    for index in range(courses_with_data):
        allocations[index] = 1
    remaining = total_hours - courses_with_data
    index = 0
    while remaining > 0:
        if allocations[index] < len(HOURS):
            allocations[index] += 1
            remaining -= 1
        index = (index + 1) % courses_with_data
    return allocations


def make_archive_from_audit_counts():
    courses = {f"Course {i:02d}": {"valid_dates": {}} for i in range(COURSE_COUNT)}
    for source, (complete_lead, partial) in EXPECTED.items():
        for lead in range(1, 17):
            if lead <= complete_lead:
                total, course_count = COURSE_COUNT * len(HOURS), COURSE_COUNT
            elif lead in partial:
                total, course_count = partial[lead], COURSE_COUNT
            else:
                continue
            allocations = distribute_hours(total, course_count)
            valid_date = (date.fromisoformat(ISSUE_DATE) + timedelta(days=lead)).isoformat()
            for index, (course_name, course) in enumerate(courses.items()):
                count = allocations[index]
                rows = [
                    {
                        "time": f"{hour:02d}:00",
                        "weather_time": f"{hour:02d}:00",
                        "temp_c": 20.0,
                    }
                    for hour in HOURS[:count]
                ]
                day = course["valid_dates"].setdefault(valid_date, {"lead_days": lead, "sources": {}})
                day["sources"][source] = rows
    return {
        "issue_date": ISSUE_DATE,
        "sources": list(EXPECTED),
        "courses": courses,
    }


class Stage8LiveCacheReplayTests(unittest.TestCase):
    def test_audited_eight_source_horizons_replay_without_false_gap_flags(self):
        archive = make_archive_from_audit_counts()
        report = build_forecast_coverage_summary(archive)
        rows = {(row["source"], row["lead_day"]): row for row in report["source_lead"]}

        for source, (complete_lead, partial) in EXPECTED.items():
            self.assertEqual(report["source_max_lead_with_temperature"][source],
                             max([complete_lead, *partial.keys()]))
            for lead in range(1, 17):
                row = rows[(source, lead)]
                if lead <= complete_lead:
                    self.assertEqual(row["status"], "complete", (source, lead))
                    self.assertEqual(row["numeric_temperature_hours"], 741)
                elif lead in partial:
                    self.assertEqual(row["status"], "partial", (source, lead))
                    self.assertEqual(row["numeric_temperature_hours"], partial[lead])
                else:
                    self.assertEqual(row["status"], "beyond_available_horizon", (source, lead))

        self.assertFalse([
            row for row in report["source_lead"]
            if row["status"] == "missing_within_available_horizon"
        ])


if __name__ == "__main__":
    unittest.main()
