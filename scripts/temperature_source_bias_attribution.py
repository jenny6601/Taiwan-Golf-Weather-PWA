#!/usr/bin/env python3
"""Attribute cross-provider temperature disagreement across courses/hours.

Signed deviations are measured against the per-hour eight-source median.
They describe provider positioning, not forecast accuracy; accuracy requires
paired observations from matching forecast vintages.
"""
from __future__ import annotations

import argparse
import json
import statistics
from collections import defaultdict
from pathlib import Path
from typing import Any


def analyze(report: dict[str, Any]) -> dict[str, Any]:
    by_date: dict[str, dict[str, list[float]]] = {}
    overall: dict[str, list[float]] = defaultdict(list)
    extreme_high: dict[str, int] = defaultdict(int)
    extreme_low: dict[str, int] = defaultdict(int)
    complete_hours: dict[str, int] = defaultdict(int)
    partial_hours: dict[str, int] = defaultdict(int)
    course_counts: dict[str, int] = defaultdict(int)

    dates = sorted({date for course_dates in report.get("courses", {}).values() for date in course_dates})
    for date in dates:
        date_values: dict[str, list[float]] = defaultdict(list)
        for course, course_dates in report.get("courses", {}).items():
            detail = course_dates.get(date)
            if not detail:
                continue
            course_counts[date] += 1
            for hour, item in detail.get("hourly", {}).items():
                values = item.get("source_temperatures_c", {})
                if len(values) < 4:
                    continue
                median = statistics.median(float(v) for v in values.values())
                min_source = min(values, key=values.get)
                max_source = max(values, key=values.get)
                if len(values) == 8:
                    for source, raw in values.items():
                        deviation = float(raw) - median
                        date_values[source].append(deviation)
                        overall[source].append(deviation)
                    complete_hours[date] += 1
                    extreme_high[max_source] += 1
                    extreme_low[min_source] += 1
                else:
                    partial_hours[date] += 1

        by_date[date] = date_values

    def summarize(values: list[float]) -> dict[str, Any]:
        if not values:
            return {"samples": 0, "mean_bias_vs_median_c": None,
                    "mean_absolute_deviation_c": None, "median_deviation_c": None,
                    "within_1c_pct": None, "above_median_pct": None}
        return {
            "samples": len(values),
            "mean_bias_vs_median_c": round(statistics.mean(values), 3),
            "mean_absolute_deviation_c": round(statistics.mean(abs(v) for v in values), 3),
            "median_deviation_c": round(statistics.median(values), 3),
            "within_1c_pct": round(100 * sum(abs(v) <= 1 for v in values) / len(values), 1),
            "above_median_pct": round(100 * sum(v > 0 for v in values) / len(values), 1),
        }

    source_names = sorted(overall)
    sources = {}
    for source in source_names:
        date_stats = {
            date: summarize(by_date.get(date, {}).get(source, []))
            for date in sorted(by_date)
        }
        sources[source] = {
            "overall": summarize(overall[source]),
            "by_date": date_stats,
            "most_often_highest_source_count": extreme_high[source],
            "most_often_lowest_source_count": extreme_low[source],
        }

    return {
        "schema_version": 1,
        "analysis": "provider_temperature_position_vs_hourly_eight_source_median",
        "course_count_by_date": dict(course_counts),
        "complete_eight_source_hours_by_date": dict(complete_hours),
        "partial_hours_excluded_from_source_bias": dict(partial_hours),
        "source_statistics": sources,
        "interpretation": (
            "Positive bias means warmer than the hourly eight-source median; "
            "negative means cooler. This is relative disagreement, not accuracy. "
            "No source weights or forecasts are changed."
        ),
        "source_order_note": (
            "The core six models, Visual Crossing and Foreca are compared as "
            "provided by the archived cache snapshots; freshness differs by provider."
        ),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = analyze(json.loads(args.input.read_text(encoding="utf-8")))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    print(json.dumps({
        "status": "ok",
        "sources": {
            name: {
                **stats["overall"],
                "highest_source_count": stats["most_often_highest_source_count"],
                "lowest_source_count": stats["most_often_lowest_source_count"],
            }
            for name, stats in result["source_statistics"].items()
        },
        "by_date": {
            date: {
                name: stats["by_date"].get(date)
                for name, stats in result["source_statistics"].items()
            }
            for date in sorted(result["complete_eight_source_hours_by_date"])
        },
        "complete_eight_source_hours_by_date": result["complete_eight_source_hours_by_date"],
        "output": str(args.output),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
