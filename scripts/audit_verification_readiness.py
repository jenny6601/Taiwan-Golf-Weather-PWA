#!/usr/bin/env python3
"""Read-only audit of forecast-vintage and CWA-observation verification readiness."""
from __future__ import annotations

import argparse
import gzip
import json
from collections import Counter
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def read_gzip_json(path: Path) -> dict:
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def read_jsonl_gzip(path: Path) -> list[dict]:
    rows = []
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        for line in stream:
            if line.strip():
                rows.append(json.loads(line))
    return rows


def metric_rows(doc: dict, section: str, variable: str | None, lead: str) -> dict:
    if variable:
        return (
            doc.get(section, {}).get(variable, {}).get("lead_days", {}).get(lead, {})
            or {}
        )
    return doc.get(section, {}).get(lead, {}) or {}


def summarize_scores(rows: dict, minimum_samples: int, minimum_vintages: int) -> dict:
    out = {}
    for source, score in rows.items():
        n = int(score.get("sample_count") or 0)
        vintages = int(score.get("distinct_vintage_count") or 0)
        out[source] = {
            "sample_count": n,
            "distinct_vintage_count": vintages,
            "MAE": score.get("MAE", score.get("MAE_mm")),
            "RMSE": score.get("RMSE", score.get("RMSE_mm")),
            "Bias": score.get("Bias", score.get("Bias_mm")),
            "eligible_for_comparison": (
                n >= minimum_samples and vintages >= minimum_vintages
            ),
        }
    eligible = [
        (source, row["MAE"])
        for source, row in out.items()
        if row["eligible_for_comparison"]
        and isinstance(row["MAE"], (int, float))
    ]
    eligible.sort(key=lambda item: item[1])
    for rank, (source, _mae) in enumerate(eligible, start=1):
        out[source]["rank_by_MAE"] = rank
    return out


def audit(history_dir: Path) -> dict:
    verification_dir = history_dir / "verification"
    status_path = verification_dir / "status.json"
    weights_path = verification_dir / "weights.json"
    metrics_path = verification_dir / "metrics" / "latest.json"
    status = read_json(status_path) if status_path.exists() else {}
    weights = read_json(weights_path) if weights_path.exists() else {}
    metrics = read_json(metrics_path) if metrics_path.exists() else {}

    forecast_files = sorted((history_dir / "forecasts").glob("*.json.gz"))
    vintage_rows = []
    source_vintage_counts: Counter[str] = Counter()
    for path in forecast_files:
        try:
            archive = read_gzip_json(path)
        except Exception as exc:
            vintage_rows.append({"file": path.name, "status": "INVALID", "error": str(exc)})
            continue
        sources = archive.get("sources") or []
        for source in sources:
            source_vintage_counts[source] += 1
        course_count = len(archive.get("courses") or {})
        valid_date_counts = [
            len(course.get("valid_dates") or {})
            for course in (archive.get("courses") or {}).values()
        ]
        vintage_rows.append({
            "issue_date": archive.get("issue_date"),
            "course_count": course_count,
            "hour_alignment_version": archive.get("hour_alignment_version"),
            "lead_days": archive.get("lead_days") or [],
            "sources": sources,
            "minimum_valid_dates_per_course": min(valid_date_counts) if valid_date_counts else 0,
            "maximum_valid_dates_per_course": max(valid_date_counts) if valid_date_counts else 0,
            "status": "PASS" if course_count == 57 and archive.get("hour_alignment_version") == 3 else "DEGRADED",
        })

    observation_files = sorted((history_dir / "observations").glob("*.jsonl.gz"))
    observation_days = []
    total_snapshots = 0
    latest_snapshot_at = None
    for path in observation_files:
        try:
            snapshots = read_jsonl_gzip(path)
        except Exception as exc:
            observation_days.append({"file": path.name, "status": "INVALID", "error": str(exc)})
            continue
        total_snapshots += len(snapshots)
        course_counts = [len(x.get("courses") or {}) for x in snapshots]
        weather_coverage = []
        rain_coverage = []
        for snapshot in snapshots:
            courses = snapshot.get("courses") or {}
            # The production verifier intentionally excludes legacy schema-v1
            # snapshots from hourly weather scoring.
            if int(snapshot.get("snapshot_schema_version") or 1) < 2:
                continue
            weather_coverage.append(sum(
                1 for item in courses.values()
                if item.get("weather_station_code")
                and item.get("temperature_c") is not None
                and item.get("weather_station_quality_status") == "passed"
                and item.get("weather_station_distance_km") is not None
                and float(item["weather_station_distance_km"]) <= 15
            ))
            rain_coverage.append(sum(
                1 for item in courses.values()
                if item.get("station_code")
                and item.get("precipitation_1h_mm") is not None
                and item.get("quality_status") == "passed"
                and item.get("distance_km") is not None
                and float(item["distance_km"]) <= 15
            ))
            stamp = snapshot.get("snapshot_at")
            if stamp and (latest_snapshot_at is None or stamp > latest_snapshot_at):
                latest_snapshot_at = stamp
        observation_days.append({
            "date": path.name.split(".")[0],
            "snapshot_count": len(snapshots),
            "minimum_course_count": min(course_counts) if course_counts else 0,
            "maximum_course_count": max(course_counts) if course_counts else 0,
            "schema_v2_snapshot_count": sum(
                1 for snapshot in snapshots
                if int(snapshot.get("snapshot_schema_version") or 1) >= 2
            ),
            "minimum_quality_weather_courses": min(weather_coverage) if weather_coverage else None,
            "minimum_quality_rainfall_courses": min(rain_coverage) if rain_coverage else None,
            "status": "PASS" if snapshots and min(course_counts) == 57 else "DEGRADED",
        })

    leads = {}
    for lead in map(str, range(1, 17)):
        rain = metric_rows(metrics, "lead_days", None, lead)
        temperature = metric_rows(metrics, "variables", "temperature_c", lead)
        daily_rain = metric_rows(metrics, "daily_variables", "rain_mm", lead)
        leads[lead] = {
            "hourly_rainfall": summarize_scores(rain, 200, 20),
            "hourly_temperature": summarize_scores(temperature, 200, 20),
            "daily_rainfall": summarize_scores(daily_rain, 200, 20),
        }

    reports_dir = verification_dir / "reports"
    report_files = sorted(reports_dir.glob("*.json")) if reports_dir.exists() else []
    latest_report = read_json(report_files[-1]) if report_files else {}

    forecast_dates = [
        row["issue_date"] for row in vintage_rows
        if row.get("issue_date")
    ]
    gaps = []
    if len(forecast_dates) >= 2:
        parsed = sorted(date.fromisoformat(value) for value in forecast_dates)
        for left, right in zip(parsed, parsed[1:]):
            delta = (right - left).days
            if delta > 1:
                gaps.append({
                    "from": left.isoformat(),
                    "to": right.isoformat(),
                    "missing_calendar_days": delta - 1,
                })

    minimum_vintages = int(weights.get("minimum_evaluated_vintages") or 20)
    evaluated_vintages = int(metrics.get("evaluated_vintages") or 0)
    weight_status = weights.get("status", "missing")
    issues = []
    if len(forecast_files) < minimum_vintages:
        issues.append("INSUFFICIENT_FORECAST_VINTAGES")
    if gaps:
        issues.append("MISSING_DAILY_FORECAST_VINTAGES")
    if weight_status != "active":
        issues.append("SOURCE_WEIGHTS_NOT_ACTIVE")
    if not metrics:
        issues.append("VERIFICATION_METRICS_MISSING")
    if not observation_files:
        issues.append("CWA_OBSERVATION_ARCHIVE_MISSING")

    return {
        "schema_version": 1,
        "audit": "forecast_observation_verification_readiness",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "verification_status": status.get("verification_status", weight_status),
        "latest_observation_snapshot_at": latest_snapshot_at or status.get("latest_observation_snapshot_at"),
        "latest_forecast_archive_date": status.get("latest_forecast_archive_date"),
        "forecast_vintage_count": len(forecast_files),
        "forecast_vintages": vintage_rows,
        "forecast_vintage_gaps": gaps,
        "source_vintage_counts": dict(source_vintage_counts),
        "observation_day_count": len(observation_files),
        "observation_snapshot_count": total_snapshots,
        "observation_days": observation_days,
        "evaluated_vintages": evaluated_vintages,
        "latest_verification_report_date": report_files[-1].stem if report_files else None,
        "latest_report_actual_course_hours": latest_report.get("actual_course_hours"),
        "latest_report_actual_weather_course_hours": latest_report.get("actual_weather_course_hours"),
        "minimum_vintages_for_weighting": minimum_vintages,
        "weights_status": weight_status,
        "actual_course_hours": latest_report.get("actual_course_hours"),
        "actual_weather_course_hours": latest_report.get("actual_weather_course_hours"),
        "lead_days": leads,
        "issues": sorted(set(issues)),
        "overall_status": "READY_FOR_COMPARISON" if not issues else "WARMING_UP",
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("history_dir", type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = audit(args.history_dir)
    rendered = json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(json.dumps({
        "overall_status": result["overall_status"],
        "forecast_vintage_count": result["forecast_vintage_count"],
        "observation_day_count": result["observation_day_count"],
        "observation_snapshot_count": result["observation_snapshot_count"],
        "evaluated_vintages": result["evaluated_vintages"],
        "weights_status": result["weights_status"],
        "issues": result["issues"],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
