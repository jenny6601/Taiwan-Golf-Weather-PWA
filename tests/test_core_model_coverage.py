import json
import tempfile
import unittest
from pathlib import Path

from audit_core_model_coverage import CORE_MODELS, audit_cache, valid_rows


def make_rows(count=13, **overrides):
    base = {
        "temp": 22.0, "feel": 22.0, "mm": 0.0,
        "wind": 3.0, "dir": 180.0, "rh": 60.0, "code": 1,
    }
    base.update(overrides)
    return [{"time": f"{hour:02d}:00", **base} for hour in range(6, 6 + count)]


class CoreModelCoverageTests(unittest.TestCase):
    def build_cache(self, root: Path):
        courses = {"Course A": "courses/a.json", "Course B": "courses/b.json"}
        (root / "courses").mkdir()
        index = {
            "generated_at": "2026-12-02T00:00:00+00:00",
            "model_names": list(CORE_MODELS),
            "courses": courses,
        }
        (root / "index.json").write_text(json.dumps(index), encoding="utf-8")
        return courses

    def test_valid_rows_require_all_seven_core_fields_and_daytime(self):
        rows = make_rows()
        rows[0]["rh"] = None
        rows[1]["time"] = "05:00"
        self.assertEqual(len(valid_rows(rows)), 11)

    def test_audit_reports_model_coverage_per_course_and_date(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            courses = self.build_cache(root)
            for name, rel in courses.items():
                model_rows = {model: make_rows() for model in CORE_MODELS}
                if name == "Course B":
                    model_rows.pop("Canada GEM")
                payload = {"courses": {name: {"dates": {"2026-12-02": {"modelRows": model_rows}}}}}
                (root / rel).write_text(json.dumps(payload), encoding="utf-8")
            report = audit_cache(root)
            day = report["dates"][0]
            self.assertEqual(day["model_coverage"]["Canada GEM"]["courses_with_9h"], 1)
            self.assertEqual(report["summary"]["course_date_records_below_5_of_6"], 0)
            self.assertEqual(day["courses_with_at_least_5_of_6_models"], 2)

    def test_audit_flags_course_date_with_fewer_than_five_models(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            courses = self.build_cache(root)
            for name, rel in courses.items():
                model_rows = {model: make_rows() for model in CORE_MODELS}
                if name == "Course B":
                    model_rows = {CORE_MODELS[0]: make_rows()}
                payload = {"courses": {name: {"dates": {"2026-12-02": {"modelRows": model_rows}}}}}
                (root / rel).write_text(json.dumps(payload), encoding="utf-8")
            report = audit_cache(root)
            self.assertEqual(report["summary"]["course_date_records_below_5_of_6"], 1)
            self.assertEqual(report["summary"]["overall_status"], "DEGRADED")
            self.assertEqual(report["dates"][0]["courses_below_5_of_6"], 1)

    def test_missing_field_is_counted_separately_from_complete_rows(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            courses = self.build_cache(root)
            for name, rel in courses.items():
                model_rows = {model: make_rows() for model in CORE_MODELS}
                if name == "Course A":
                    model_rows[CORE_MODELS[0]] = make_rows(rh=None)
                payload = {"courses": {name: {"dates": {"2026-12-02": {"modelRows": model_rows}}}}}
                (root / rel).write_text(json.dumps(payload), encoding="utf-8")
            report = audit_cache(root)
            coverage = report["dates"][0]["model_coverage"][CORE_MODELS[0]]
            self.assertEqual(coverage["courses_with_9h"], 1)
            self.assertEqual(coverage["field_coverage_courses"]["rh"], 1)


if __name__ == "__main__":
    unittest.main()
