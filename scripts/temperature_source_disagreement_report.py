#!/usr/bin/env python3
"""Build an auditable hourly temperature disagreement report from cache snapshots.

The report is diagnostic only: it preserves each provider's raw temperatures
and cache generation time, and does not alter forecast fusion or production UI.
"""
from __future__ import annotations

import argparse
import json
import statistics
from datetime import datetime
from pathlib import Path
from typing import Any

from temperature_outlier_filter import filter_hourly_temperatures

DEFAULT_DATES = ("2026-12-04", "2026-12-06")
DEFAULT_HOURS = tuple(f"{hour:02d}:00" for hour in range(9, 16))


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _core_rows(data: dict[str, Any], course: str, date: str) -> dict[str, dict[str, float]]:
    rows = data.get("courses", {}).get(course, {}).get("dates", {}).get(date, {}).get("modelRows", {})
    result: dict[str, dict[str, float]] = {}
    for source, source_rows in rows.items():
        for row in source_rows:
            time = row.get("time")
            value = row.get("temp")
            if time and value is not None:
                result.setdefault(time, {})[source] = value
    return result


def _provider_rows(data: dict[str, Any], course: str, date: str, provider: str) -> dict[str, dict[str, float]]:
    rows = data.get("courses", {}).get(course, {}).get(date, {}).get("providers", {}).get(provider, {}).get("hourly", [])
    result: dict[str, dict[str, float]] = {}
    for row in rows:
        timestamp = str(row.get("time", ""))
        if "T" not in timestamp:
            continue
        day, time = timestamp.split("T", 1)
        if day != date:
            continue
        value = row.get("temperature_2m")
        if value is not None:
            result.setdefault(time[:5], {})[provider] = value
    return result


def build_report(core: dict[str, Any], vc: dict[str, Any], foreca: dict[str, Any],
                 course: str = "礁溪", dates: tuple[str, ...] = DEFAULT_DATES,
                 hours: tuple[str, ...] = DEFAULT_HOURS) -> dict[str, Any]:
    snapshots = {
        "core_models": core.get("generated_at"),
        "Visual Crossing": vc.get("generated_at"),
        "Foreca": foreca.get("generated_at"),
    }
    parsed = {
        name: datetime.fromisoformat(value.replace("Z", "+00:00"))
        for name, value in snapshots.items() if value
    }
    newest = max(parsed.values()) if parsed else None
    freshness = {
        name: {
            "generated_at": value,
            "age_hours_vs_newest_snapshot": round((newest - parsed[name]).total_seconds() / 3600, 2)
            if newest and name in parsed else None,
        }
        for name, value in snapshots.items()
    }

    date_reports = {}
    for date in dates:
        combined: dict[str, dict[str, float]] = {}
        for source_map in (
            _core_rows(core, course, date),
            _provider_rows(vc, course, date, "Visual Crossing"),
            _provider_rows(foreca, course, date, "Foreca"),
        ):
            for hour, values in source_map.items():
                combined.setdefault(hour, {}).update(values)

        selected = {hour: combined.get(hour, {}) for hour in hours}
        filtered = filter_hourly_temperatures(selected)
        hourly_report = {}
        for hour, values in selected.items():
            numbers = [float(value) for value in values.values()]
            hourly_report[hour] = {
                "source_count": len(numbers),
                "source_temperatures_c": values,
                "minimum_c": round(min(numbers), 2) if numbers else None,
                "maximum_c": round(max(numbers), 2) if numbers else None,
                "spread_c": round(max(numbers) - min(numbers), 2) if numbers else None,
                "median_c": round(statistics.median(numbers), 2) if numbers else None,
                "classification": filtered["hours"][hour]["status"],
                "excluded_sources": filtered["hours"][hour]["excluded_sources"],
                "filtered_mean_c": filtered["hours"][hour]["filtered_mean_c"],
                "filtered_median_c": filtered["hours"][hour]["filtered_median_c"],
            }
        date_reports[date] = {
            "hourly": hourly_report,
            "daily_excluded_sources": filtered["daily_excluded_sources"],
            "source_daily_report": filtered["source_daily_report"],
        }

    return {
        "schema_version": 1,
        "report_type": "eight_source_temperature_disagreement",
        "course": course,
        "timezone": core.get("timezone", "Asia/Taipei"),
        "snapshot_freshness": freshness,
        "thresholds": {
            "source_disagreement_spread_c": 4.0,
            "isolated_outlier_deviation_c": 4.0,
            "consensus_radius_c": 2.5,
        },
        "dates": date_reports,
        "interpretation": (
            "Forecast disagreement is not forecast error. Different snapshot ages "
            "are reported explicitly; accuracy ranking requires paired observations."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core", required=True, type=Path)
    parser.add_argument("--vc", required=True, type=Path)
    parser.add_argument("--foreca", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--course", default="礁溪")
    parser.add_argument("--dates", nargs="+", default=list(DEFAULT_DATES))
    args = parser.parse_args()

    report = build_report(_read(args.core), _read(args.vc), _read(args.foreca),
                          course=args.course, dates=tuple(args.dates))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    summary = {
        date: {
            hour: item["spread_c"]
            for hour, item in detail["hourly"].items()
        }
        for date, detail in report["dates"].items()
    }
    print(json.dumps({"status": "ok", "course": args.course,
                      "snapshot_freshness": report["snapshot_freshness"],
                      "hourly_spread_c": summary, "output": str(args.output)},
                     ensure_ascii=False))


if __name__ == "__main__":
    main()
