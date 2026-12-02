#!/usr/bin/env python3
"""Conservative eight-source temperature outlier filter.

This module is an offline/preview utility. It does not fetch forecasts, alter
source weights, or change the PWA UI. Inputs are hourly maps:
  { "09:00": {"ECMWF IFS": 24.0, ...}, ... }
"""
from __future__ import annotations

import argparse
import json
import math
import statistics
from pathlib import Path
from typing import Any

DEFAULT_DEVIATION_C = 4.0
DEFAULT_CONSENSUS_RADIUS_C = 2.5
MIN_REMAINING_SOURCES = 4
MIN_DAILY_OUTLIER_HOURS = 3
DAILY_OUTLIER_FRACTION = 0.25


def _valid_values(values: dict[str, Any]) -> dict[str, float]:
    result: dict[str, float] = {}
    for source, raw in values.items():
        try:
            value = float(raw)
        except (TypeError, ValueError):
            continue
        if math.isfinite(value):
            result[str(source)] = value
    return result


def _hour_result(values: dict[str, float], deviation_c: float,
                 consensus_radius_c: float) -> dict[str, Any]:
    if not values:
        return {"status": "insufficient_data", "median_c": None,
                "excluded_sources": [], "values": {}, "spread_c": None}
    ordered = list(values.values())
    median = statistics.median(ordered)
    spread = max(ordered) - min(ordered) if len(ordered) > 1 else 0.0
    consensus_min = max(4, math.ceil(len(values) * 0.625))
    excluded: list[str] = []
    exclusion_reasons: dict[str, Any] = {}
    for source, value in values.items():
        deviation = abs(value - median)
        if deviation < deviation_c:
            continue
        supporting = sum(
            1 for other_source, other_value in values.items()
            if other_source != source and abs(other_value - median) <= consensus_radius_c
        )
        remaining = len(values) - 1
        if supporting >= consensus_min and remaining >= MIN_REMAINING_SOURCES:
            excluded.append(source)
            exclusion_reasons[source] = {
                "source_temperature_c": round(value, 2),
                "hourly_median_c": round(median, 2),
                "absolute_deviation_c": round(deviation, 2),
                "supporting_sources_within_consensus_radius": supporting,
                "consensus_required": consensus_min,
                "remaining_sources_after_exclusion": remaining,
            }

    kept = {source: value for source, value in values.items() if source not in excluded}
    status = "outlier_excluded" if excluded else (
        "source_disagreement" if spread >= deviation_c else "normal"
    )
    return {
        "status": status,
        "median_c": round(median, 2),
        "spread_c": round(spread, 2),
        "excluded_sources": sorted(excluded),
        "exclusion_reasons": exclusion_reasons,
        "values": kept,
        "raw_values": values,
        "consensus_required": consensus_min,
    }


def filter_hourly_temperatures(
    hourly: dict[str, dict[str, Any]],
    deviation_c: float = DEFAULT_DEVIATION_C,
    consensus_radius_c: float = DEFAULT_CONSENSUS_RADIUS_C,
) -> dict[str, Any]:
    """Filter isolated hourly outliers and sustained source/day anomalies."""
    if deviation_c <= 0 or consensus_radius_c < 0:
        raise ValueError("Temperature thresholds must be positive/non-negative")

    normalized = {
        str(hour): _valid_values(sources if isinstance(sources, dict) else {})
        for hour, sources in hourly.items()
    }
    per_hour = {
        hour: _hour_result(values, deviation_c, consensus_radius_c)
        for hour, values in normalized.items()
    }

    flagged_by_source: dict[str, list[str]] = {}
    valid_hours_by_source: dict[str, int] = {}
    for hour, values in normalized.items():
        for source in values:
            valid_hours_by_source[source] = valid_hours_by_source.get(source, 0) + 1
        for source in per_hour[hour]["excluded_sources"]:
            flagged_by_source.setdefault(source, []).append(hour)

    daily_excluded: list[str] = []
    daily_source_report: dict[str, Any] = {}
    for source, valid_count in valid_hours_by_source.items():
        flagged_hours = flagged_by_source.get(source, [])
        required = max(
            MIN_DAILY_OUTLIER_HOURS,
            math.ceil(valid_count * DAILY_OUTLIER_FRACTION),
        )
        exclude_day = len(flagged_hours) >= required
        daily_source_report[source] = {
            "valid_hours": valid_count,
            "outlier_hours": len(flagged_hours),
            "required_outlier_hours_for_daily_exclusion": required,
            "outlier_hour_labels": sorted(flagged_hours),
            "excluded_for_entire_day": exclude_day,
        }
        if exclude_day:
            daily_excluded.append(source)

    final_hours: dict[str, dict[str, float]] = {}
    for hour, result in per_hour.items():
        hour_excluded = set(result["excluded_sources"]) | set(daily_excluded)
        final_hours[hour] = {
            source: value for source, value in normalized[hour].items()
            if source not in hour_excluded
        }
        values = list(final_hours[hour].values())
        result["daily_excluded_sources"] = sorted(daily_excluded)
        result["final_values"] = final_hours[hour]
        result["filtered_mean_c"] = round(statistics.mean(values), 2) if values else None
        result["filtered_median_c"] = round(statistics.median(values), 2) if values else None
        result["remaining_source_count"] = len(values)
        if len(values) < MIN_REMAINING_SOURCES:
            result["status"] = "insufficient_sources"

    return {
        "schema_version": 1,
        "method": "median_deviation_with_consensus_and_daily_persistence",
        "thresholds": {
            "single_hour_deviation_c": deviation_c,
            "consensus_radius_c": consensus_radius_c,
            "minimum_remaining_sources": MIN_REMAINING_SOURCES,
            "daily_outlier_fraction": DAILY_OUTLIER_FRACTION,
            "minimum_daily_outlier_hours": MIN_DAILY_OUTLIER_HOURS,
        },
        "daily_excluded_sources": sorted(daily_excluded),
        "source_daily_report": daily_source_report,
        "hours": per_hour,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    data = json.loads(args.input.read_text(encoding="utf-8"))
    hourly = data.get("hours", data)
    report = filter_hourly_temperatures(hourly)
    report["input_label"] = data.get("label") if isinstance(data, dict) else None
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps({
        "status": "ok",
        "hours": len(report["hours"]),
        "daily_excluded_sources": report["daily_excluded_sources"],
        "output": str(args.output),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
