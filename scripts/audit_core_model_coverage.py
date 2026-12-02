#!/usr/bin/env python3
"""Read-only coverage audit for six core forecast models across the published course cache."""
from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
from typing import Any

CORE_MODELS = (
    "ECMWF IFS", "NOAA GFS", "DWD ICON",
    "JMA GSM", "Canada GEM", "ECMWF AIFS",
)
CORE_FIELDS = ("temp", "feel", "mm", "wind", "dir", "rh", "code")
DAY_HOURS = {f"{hour:02d}:00" for hour in range(6, 19)}
MIN_VALID_HOURS = 9


def valid_rows(rows: Any) -> list[dict]:
    if not isinstance(rows, list):
        return []
    return [
        row for row in rows
        if isinstance(row, dict)
        and row.get("time") in DAY_HOURS
        and all(
            row.get(field) is not None
            and isinstance(row.get(field), (int, float))
            and not isinstance(row.get(field), bool)
            for field in CORE_FIELDS
        )
    ]


def field_rows(rows: Any, field: str) -> int:
    if not isinstance(rows, list):
        return 0
    return sum(
        1 for row in rows
        if isinstance(row, dict)
        and row.get("time") in DAY_HOURS
        and isinstance(row.get(field), (int, float))
        and not isinstance(row.get(field), bool)
    )


def audit_cache(cache_dir: Path, as_of_date: str | None = None) -> dict:
    index_path = cache_dir / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    courses = index.get("courses")
    if not isinstance(courses, dict) or not courses:
        raise ValueError("course-cache index has no courses")
    declared = index.get("model_names") or []
    missing_models = [name for name in CORE_MODELS if name not in declared]
    if missing_models:
        raise ValueError("index missing core models: " + ", ".join(missing_models))

    course_payloads: dict[str, dict] = {}
    for course_name, relative in courses.items():
        if not isinstance(relative, str) or not relative:
            raise ValueError(f"invalid cache path for course: {course_name}")
        path = cache_dir / relative
        payload = json.loads(path.read_text(encoding="utf-8"))
        entries = payload.get("courses") or {}
        entry = entries.get(course_name)
        if entry is None:
            raise ValueError(f"course payload missing entry: {course_name}")
        course_payloads[course_name] = entry

    all_dates = sorted({
        date
        for entry in course_payloads.values()
        for date in (entry.get("dates") or {})
    })
    generated_at = index.get("generated_at")
    if not isinstance(generated_at, str):
        raise ValueError("course-cache index is missing generated_at")
    try:
        generated_dt = datetime.fromisoformat(generated_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("course-cache generated_at is invalid") from exc
    if generated_dt.tzinfo is None:
        raise ValueError("course-cache generated_at must include a timezone")
    zone_name = index.get("timezone") or "Asia/Taipei"
    try:
        zone = ZoneInfo(zone_name)
    except Exception as exc:
        raise ValueError(f"invalid cache timezone: {zone_name}") from exc
    effective_date = as_of_date or generated_dt.astimezone(zone).date().isoformat()
    try:
        cutoff = datetime.fromisoformat(effective_date).date()
    except ValueError as exc:
        raise ValueError("as_of_date must use YYYY-MM-DD") from exc
    forecast_dates = [date for date in all_dates if datetime.fromisoformat(date).date() >= cutoff]
    excluded_past_dates = len(all_dates) - len(forecast_dates)
    all_dates = forecast_dates
    date_reports = []
    exceptions = []
    for date in all_dates:
        per_model = {
            model: {"courses_with_9h": 0, "valid_rows_total": 0, "field_coverage": {}}
            for model in CORE_MODELS
        }
        source_distribution = {str(n): 0 for n in range(7)}
        course_count = 0
        for course_name, entry in course_payloads.items():
            day = (entry.get("dates") or {}).get(date)
            if not isinstance(day, dict):
                continue
            course_count += 1
            model_rows = day.get("modelRows") or {}
            available_count = 0
            model_row_counts = {}
            for model in CORE_MODELS:
                rows = model_rows.get(model, [])
                valid = valid_rows(rows)
                count = len(valid)
                model_row_counts[model] = count
                per_model[model]["valid_rows_total"] += count
                if count >= MIN_VALID_HOURS:
                    per_model[model]["courses_with_9h"] += 1
                    available_count += 1
                per_model[model]["field_coverage"] = {
                    field: per_model[model]["field_coverage"].get(field, 0)
                    + (1 if field_rows(rows, field) >= MIN_VALID_HOURS else 0)
                    for field in CORE_FIELDS
                }
            source_distribution[str(available_count)] += 1
            if available_count < 5:
                exceptions.append({
                    "date": date,
                    "course": course_name,
                    "available_models": available_count,
                    "valid_rows_by_model": model_row_counts,
                })
        date_reports.append({
            "date": date,
            "course_count": course_count,
            "model_coverage": {
                model: {
                    "courses_with_9h": values["courses_with_9h"],
                    "valid_rows_total": values["valid_rows_total"],
                    "mean_valid_rows_per_course": round(
                        values["valid_rows_total"] / course_count, 2
                    ) if course_count else 0,
                    "field_coverage_courses": values["field_coverage"],
                }
                for model, values in per_model.items()
            },
            "course_source_distribution": source_distribution,
            "courses_with_at_least_5_of_6_models": sum(count for n, count in source_distribution.items() if int(n) >= 5),
            "courses_below_5_of_6": sum(
                count for n, count in source_distribution.items() if int(n) < 5
            ),
        })

    return {
        "schema_version": 1,
        "diagnostic": "six_core_model_course_date_coverage",
        "generated_at": generated_at,
        "as_of_date": effective_date,
        "historical_dates_excluded": excluded_past_dates,
        "course_count": len(course_payloads),
        "model_names": list(CORE_MODELS),
        "daytime_window": "06:00-18:00",
        "minimum_valid_hours_per_model_course_date": MIN_VALID_HOURS,
        "required_core_fields": list(CORE_FIELDS),
        "date_count": len(all_dates),
        "dates": date_reports,
        "exceptions_below_5_of_6": exceptions,
        "summary": {
            "course_date_records": sum(item["course_count"] for item in date_reports),
            "course_date_records_below_5_of_6": len(exceptions),
            "overall_status": "DEGRADED" if exceptions else "PASS",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("cache_dir", type=Path, help="Directory containing index.json and courses/")
    parser.add_argument("--output", type=Path, help="Optional JSON report path")
    parser.add_argument("--as-of-date", help="Override local forecast start date (YYYY-MM-DD)")
    args = parser.parse_args()
    try:
        report = audit_cache(args.cache_dir, as_of_date=args.as_of_date)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Core model coverage audit failed: {exc}", file=sys.stderr)
        return 2
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(json.dumps(report["summary"], ensure_ascii=False, indent=2))
    for item in report["dates"]:
        coverage = ", ".join(
            f"{name} {data['courses_with_9h']}/{item['course_count']}"
            for name, data in item["model_coverage"].items()
        )
        print(
            f"{item['date']} | courses={item['course_count']} | "
            f">=5/6={item['courses_with_at_least_5_of_6_models']} | "
            f"<5/6={item['courses_below_5_of_6']} | {coverage}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
