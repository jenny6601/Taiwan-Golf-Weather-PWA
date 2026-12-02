#!/usr/bin/env python3
"""Read-only audit of hourly temperature coverage behind daily high/low verification.

This tool does not alter archived data, scoring, fusion weights, or the PWA.
It reports forecast hours, qualifying CWA observation hours, matched hours,
and whether the existing 9-hour daily-extrema gate can be met.
"""
from __future__ import annotations

import argparse
import gzip
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")
SOURCES = (
    "ECMWF IFS", "NOAA GFS", "DWD ICON", "JMA GSM",
    "Canada GEM", "ECMWF AIFS", "Visual Crossing", "Foreca",
)
MIN_DAILY_HOURS = 9
MAX_STATION_DISTANCE_KM = 15.0
MAX_OBSERVATION_AGE_MIN = 90.0


def parse_dt(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ)
        return dt
    except (TypeError, ValueError):
        return None


def name_key(value):
    return "".join(str(value).split()).casefold()


def read_json_gz(path):
    with gzip.open(path, "rt", encoding="utf-8") as stream:
        return json.load(stream)


def load_actual_weather(observations_dir: Path, cutoff: date):
    """Mirror production quality, distance, age and nearest-station selection."""
    candidates = defaultdict(dict)
    if not observations_dir.exists():
        return {}
    for path in sorted(observations_dir.glob("*.jsonl.gz")):
        try:
            file_day = date.fromisoformat(path.name.split(".")[0])
        except ValueError:
            continue
        if file_day < cutoff:
            continue
        try:
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                snapshots = [json.loads(line) for line in stream if line.strip()]
        except (OSError, json.JSONDecodeError):
            continue
        for snapshot in snapshots:
            if int(snapshot.get("snapshot_schema_version", 1)) < 2:
                continue
            for course_id, item in (snapshot.get("courses") or {}).items():
                stamp = parse_dt(item.get("weather_station_observed_at"))
                station = item.get("weather_station_code")
                distance = item.get("weather_station_distance_km")
                age = item.get("weather_station_observation_age_minutes")
                if not station or not stamp or item.get("weather_station_quality_status") != "passed":
                    continue
                if distance is None or float(distance) > MAX_STATION_DISTANCE_KM:
                    continue
                if age is not None and float(age) > MAX_OBSERVATION_AGE_MIN:
                    continue
                local = stamp.astimezone(TZ)
                if local.date() < cutoff:
                    continue
                course = name_key(item.get("course_name") or course_id)
                key = (course, local.date().isoformat(), local.hour)
                row_key = f"{station}|{stamp.isoformat()}"
                candidates[key][row_key] = {
                    "temperature_c": item.get("temperature_c"),
                    "station_code": str(station),
                    "distance_km": float(distance),
                    "observed_at": stamp.isoformat(),
                }
    actual = {}
    for key, rows in candidates.items():
        actual[key] = min(
            rows.values(),
            key=lambda row: (row["distance_km"], -parse_dt(row["observed_at"]).timestamp()),
        )
    return actual


def audit_observation_archives(observations_dir: Path, cutoff: date):
    """Explain why archived snapshots do or do not yield qualifying hourly actuals."""
    result = {}
    if not observations_dir.exists():
        return result
    for path in sorted(observations_dir.glob("*.jsonl.gz")):
        try:
            file_day = date.fromisoformat(path.name.split(".")[0])
        except ValueError:
            continue
        if file_day < cutoff:
            continue
        stats = {
            "snapshots": 0, "schema_versions": {}, "course_items": 0,
            "quality_passed": 0, "station_present": 0, "timestamp_present": 0,
            "distance_eligible": 0, "age_eligible": 0, "numeric_temperature": 0,
            "distinct_observation_hours": set(), "snapshot_times": set(),
            "sample_course_fields": [], "nested_weather_fields": [],
        }
        try:
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                for line in stream:
                    if not line.strip():
                        continue
                    snapshot = json.loads(line)
                    stats["snapshots"] += 1
                    version = str(snapshot.get("snapshot_schema_version", 1))
                    stats["schema_versions"][version] = stats["schema_versions"].get(version, 0) + 1
                    if snapshot.get("snapshot_at"):
                        stats["snapshot_times"].add(str(snapshot["snapshot_at"]))
                    for course_id, item in (snapshot.get("courses") or {}).items():
                        stats["course_items"] += 1
                        if not stats["sample_course_fields"]:
                            stats["sample_course_fields"] = sorted(item.keys())
                            if isinstance(item.get("weather"), dict):
                                stats["nested_weather_fields"] = sorted(item["weather"].keys())
                        if item.get("weather_station_quality_status") == "passed":
                            stats["quality_passed"] += 1
                        station = item.get("weather_station_code")
                        stamp = parse_dt(item.get("weather_station_observed_at"))
                        if station:
                            stats["station_present"] += 1
                        if stamp:
                            stats["timestamp_present"] += 1
                            stats["distinct_observation_hours"].add(stamp.astimezone(TZ).strftime("%Y-%m-%d %H:00"))
                        distance = item.get("weather_station_distance_km")
                        if distance is not None and float(distance) <= MAX_STATION_DISTANCE_KM:
                            stats["distance_eligible"] += 1
                        age = item.get("weather_station_observation_age_minutes")
                        if age is not None and float(age) <= MAX_OBSERVATION_AGE_MIN:
                            stats["age_eligible"] += 1
                        if isinstance(item.get("temperature_c"), (int, float)):
                            stats["numeric_temperature"] += 1
        except (OSError, json.JSONDecodeError):
            continue
        stats["snapshot_times"] = sorted(stats["snapshot_times"])
        stats["distinct_observation_hours"] = sorted(stats["distinct_observation_hours"])
        result[file_day.isoformat()] = stats
    return result


def audit_observation_archives(observations_dir: Path, cutoff: date):
    """Explain why archived snapshots do or do not yield qualifying hourly actuals."""
    result = {}
    if not observations_dir.exists():
        return result
    for path in sorted(observations_dir.glob("*.jsonl.gz")):
        try:
            file_day = date.fromisoformat(path.name.split(".")[0])
        except ValueError:
            continue
        if file_day < cutoff:
            continue
        stats = {
            "snapshots": 0, "schema_versions": {}, "course_items": 0,
            "quality_passed": 0, "station_present": 0, "timestamp_present": 0,
            "distance_eligible": 0, "age_eligible": 0, "numeric_temperature": 0,
            "distinct_observation_hours": set(), "snapshot_times": set(),
        }
        try:
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                for line in stream:
                    if not line.strip():
                        continue
                    snapshot = json.loads(line)
                    stats["snapshots"] += 1
                    version = str(snapshot.get("snapshot_schema_version", 1))
                    stats["schema_versions"][version] = stats["schema_versions"].get(version, 0) + 1
                    if snapshot.get("snapshot_at"):
                        stats["snapshot_times"].add(str(snapshot["snapshot_at"]))
                    for course_id, item in (snapshot.get("courses") or {}).items():
                        stats["course_items"] += 1
                        if item.get("weather_station_quality_status") == "passed":
                            stats["quality_passed"] += 1
                        station = item.get("weather_station_code")
                        stamp = parse_dt(item.get("weather_station_observed_at"))
                        if station:
                            stats["station_present"] += 1
                        if stamp:
                            stats["timestamp_present"] += 1
                            stats["distinct_observation_hours"].add(stamp.astimezone(TZ).strftime("%Y-%m-%d %H:00"))
                        distance = item.get("weather_station_distance_km")
                        if distance is not None and float(distance) <= MAX_STATION_DISTANCE_KM:
                            stats["distance_eligible"] += 1
                        age = item.get("weather_station_observation_age_minutes")
                        if age is not None and float(age) <= MAX_OBSERVATION_AGE_MIN:
                            stats["age_eligible"] += 1
                        if isinstance(item.get("temperature_c"), (int, float)):
                            stats["numeric_temperature"] += 1
        except (OSError, json.JSONDecodeError):
            continue
        stats["snapshot_times"] = sorted(stats["snapshot_times"])
        stats["distinct_observation_hours"] = sorted(stats["distinct_observation_hours"])
        result[file_day.isoformat()] = stats
    return result


def forecast_hour(row, source):
    value = str(row.get("weather_time") or row.get("time") or "")
    try:
        hour = int(value[:2])
    except (TypeError, ValueError):
        return None
    if source == "Visual Crossing":
        # The archive stores VC's instantaneous weather time one hour after
        # its precipitation-period timestamp.
        if row.get("weather_time"):
            return hour if 6 <= hour <= 18 else None
        return hour + 1 if 5 <= hour <= 17 else None
    return hour if 6 <= hour <= 18 else None


def build_report(history_dir: Path, today=None, days=60, target_courses=None):
    today = today or datetime.now(TZ).date()
    cutoff = today - timedelta(days=days)
    actual = load_actual_weather(history_dir / "observations", cutoff)
    groups = {}
    observation_hours_by_course_date = defaultdict(set)
    for (course_key, valid_date, hour), obs in actual.items():
        if isinstance(obs.get("temperature_c"), (int, float)) and 6 <= hour <= 18:
            observation_hours_by_course_date[(course_key, valid_date)].add(hour)
    forecast_dir = history_dir / "forecasts"
    archive_coverage = defaultdict(lambda: {
        "vintages": set(), "course_dates": set(), "numeric_temperature_hours": 0,
        "course_dates_with_temperature": set(), "expected_course_dates": set(),
    })
    archive_vintage_dates = set()
    archive_metadata = []
    if forecast_dir.exists():
        for path in sorted(forecast_dir.glob("*.json.gz")):
            try:
                archive = read_json_gz(path)
                issue_date = date.fromisoformat(archive.get("issue_date") or path.name.split(".")[0])
            except (OSError, ValueError, json.JSONDecodeError):
                continue
            if issue_date < cutoff:
                continue
            archive_vintage_dates.add(issue_date.isoformat())
            issued_at = parse_dt(archive.get("issued_at"))
            cache_generated_at = parse_dt(archive.get("forecast_cache_generated_at"))
            model_generated = archive.get("model_generated_at") or {}
            model_ages = {}
            for model_name, generated_value in model_generated.items():
                model_stamp = parse_dt(generated_value)
                model_ages[model_name] = {
                    "generated_at": generated_value,
                    "age_hours_at_archive": round((issued_at - model_stamp).total_seconds() / 3600, 2)
                    if issued_at and model_stamp else None,
                }
            archive_metadata.append({
                "issue_date": issue_date.isoformat(),
                "issued_at": archive.get("issued_at"),
                "forecast_cache_generated_at": archive.get("forecast_cache_generated_at"),
                "forecast_cache_age_hours_at_archive": round(
                    (issued_at - cache_generated_at).total_seconds() / 3600, 2
                ) if issued_at and cache_generated_at else None,
                "model_generated_at": model_ages,
                "visual_crossing_generated_at": archive.get("visual_crossing_generated_at"),
                "visual_crossing_age_hours_at_archive": archive.get("visual_crossing_age_hours"),
                "foreca_generated_at": archive.get("foreca_generated_at"),
                "foreca_timestamp_recorded": bool(archive.get("foreca_generated_at")),
                "source_names": archive.get("sources", []),
                "course_count": archive.get("course_count"),
            })
            for course_name, course in (archive.get("courses") or {}).items():
                for valid_date, day in (course.get("valid_dates") or {}).items():
                    lead = int(day.get("lead_days") or 0)
                    if valid_date >= today.isoformat():
                        continue
                    for source in SOURCES:
                        coverage = archive_coverage[(source, lead)]
                        coverage["vintages"].add(issue_date.isoformat())
                        course_date_key = (issue_date.isoformat(), course_name, valid_date)
                        coverage["expected_course_dates"].add(course_date_key)
                        rows = (day.get("sources") or {}).get(source, [])
                        numeric_hours = {
                            forecast_hour(row, source)
                            for row in rows
                            if isinstance(row.get("temp_c"), (int, float))
                        }
                        numeric_hours.discard(None)
                        coverage["numeric_temperature_hours"] += len(numeric_hours)
                        if numeric_hours:
                            coverage["course_dates_with_temperature"].add(course_date_key)
                        coverage["course_dates"].add(course_date_key)
            for course_name, course in (archive.get("courses") or {}).items():
                if target_courses and course_name not in target_courses:
                    continue
                course_key = name_key(course_name)
                for valid_date, day in (course.get("valid_dates") or {}).items():
                    if valid_date >= today.isoformat():
                        continue
                    lead = int(day.get("lead_days") or 0)
                    for source, rows in (day.get("sources") or {}).items():
                        if source not in SOURCES:
                            continue
                        key = (course_name, valid_date, lead, source)
                        group = groups.setdefault(key, {
                            "course_name": course_name,
                            "valid_date": valid_date,
                            "lead_day": lead,
                            "source": source,
                            "forecast_hours": set(),
                            "raw_forecast_rows": 0,
                            "rows_with_numeric_temperature": 0,
                            "observation_hours": set(),
                            "matched_hours": set(),
                            "missing_forecast_hours": set(),
                            "missing_observation_hours": set(),
                            "station_codes": set(),
                        })
                        for row in rows:
                            hour = forecast_hour(row, source)
                            if hour is None:
                                continue
                            group["raw_forecast_rows"] += 1
                            value = row.get("temp_c")
                            if not isinstance(value, (int, float)):
                                continue
                            group["rows_with_numeric_temperature"] += 1
                            group["forecast_hours"].add(hour)
                            obs = actual.get((course_key, valid_date, hour))
                            observed = obs.get("temperature_c") if obs else None
                            if isinstance(observed, (int, float)):
                                group["matched_hours"].add(hour)
                                group["station_codes"].add(obs["station_code"])
                            else:
                                group["missing_observation_hours"].add(hour)
    # Include dates with observed hours but no valid forecast source rows only
    # in the aggregate observation coverage, not as false source failures.
    rows_out = []
    for key in sorted(groups):
        g = groups[key]
        hours = set(range(6, 19))
        forecast = g["forecast_hours"]
        matched = g["matched_hours"]
        rows_out.append({
            "course_name": g["course_name"],
            "valid_date": g["valid_date"],
            "lead_day": g["lead_day"],
            "source": g["source"],
            "raw_forecast_row_count": g["raw_forecast_rows"],
            "forecast_rows_with_numeric_temperature": g["rows_with_numeric_temperature"],
            "forecast_hour_count": len(forecast),
            "observation_available_hour_count": len(observation_hours_by_course_date[(name_key(g["course_name"]), g["valid_date"])]),
            "observation_available_hours": sorted(observation_hours_by_course_date[(name_key(g["course_name"]), g["valid_date"])]),
            "observation_matched_hour_count": len(matched),
            "matched_hours": sorted(matched),
            "missing_forecast_hours": sorted(hours - forecast),
            "missing_observation_hours": sorted(g["missing_observation_hours"]),
            "station_codes": sorted(g["station_codes"]),
            "daily_extrema_gate_met": len(matched) >= MIN_DAILY_HOURS,
            "gate_shortfall_hours": max(0, MIN_DAILY_HOURS - len(matched)),
        })
    by_source = defaultdict(lambda: {"records": 0, "forecast_hours": 0, "matched_hours": 0, "gate_met": 0})
    for row in rows_out:
        s = by_source[row["source"]]
        s["records"] += 1
        s["forecast_hours"] += row["forecast_hour_count"]
        s["matched_hours"] += row["observation_matched_hour_count"]
        s["gate_met"] += int(row["daily_extrema_gate_met"])
    forecast_coverage_rows = []
    for (source, lead), coverage in sorted(archive_coverage.items()):
        expected = len(coverage["expected_course_dates"])
        observed = len(coverage["course_dates_with_temperature"])
        forecast_coverage_rows.append({
            "source": source,
            "lead_day": lead,
            "vintage_count": len(coverage["vintages"]),
            "expected_course_dates": expected,
            "course_dates_with_numeric_temperature": observed,
            "course_date_coverage_pct": round(100 * observed / expected, 1) if expected else None,
            "numeric_temperature_hours": coverage["numeric_temperature_hours"],
            "expected_hours_at_13_per_course_date": expected * 13,
            "hour_coverage_pct": round(100 * coverage["numeric_temperature_hours"] / (expected * 13), 1) if expected else None,
        })
    return {
        "schema_version": 2,
        "generated_at": datetime.now(TZ).isoformat(),
        "scope": "read-only daily temperature coverage audit",
        "history_window_days": days,
        "forecast_hours": "06:00-18:00 Asia/Taipei",
        "daily_extrema_minimum_matched_hours": MIN_DAILY_HOURS,
        "observation_quality_rule": "quality_status=passed; station distance <=15 km; observation age <=90 min",
        "observation_archive_diagnostics": audit_observation_archives(history_dir / "observations", cutoff),
        "forecast_archive_vintage_count": len(archive_vintage_dates),
        "forecast_archive_vintage_dates": sorted(archive_vintage_dates),
        "forecast_archive_vintage_metadata": sorted(archive_metadata, key=lambda row: row["issue_date"]),
        "forecast_archive_coverage_by_source_lead": forecast_coverage_rows,
        "forecast_record_count": len(rows_out),
        "records_meeting_daily_extrema_gate": sum(r["daily_extrema_gate_met"] for r in rows_out),
        "records_below_daily_extrema_gate": sum(not r["daily_extrema_gate_met"] for r in rows_out),
        "by_source": {k: v for k, v in sorted(by_source.items())},
        "records": rows_out,
        "interpretation": "A source/date can enter daily high/low verification only when at least nine distinct valid hours have both a numeric forecast temperature and a qualifying CWA observed temperature.",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history-dir", type=Path, default=Path("history"))
    parser.add_argument("--output", type=Path, default=Path("temperature-coverage-audit.json"))
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--courses", nargs="*", default=None)
    args = parser.parse_args()
    report = build_report(args.history_dir, days=args.days, target_courses=set(args.courses) if args.courses else None)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "forecast_record_count": report["forecast_record_count"],
        "records_meeting_daily_extrema_gate": report["records_meeting_daily_extrema_gate"],
        "records_below_daily_extrema_gate": report["records_below_daily_extrema_gate"],
        "output": str(args.output),
    }, ensure_ascii=False))
    if not report["forecast_record_count"]:
        raise SystemExit("No archived forecast temperature rows found; refusing empty success.")


if __name__ == "__main__":
    main()
