#!/usr/bin/env python3
"""Audit hourly temperature verification metrics without changing forecast weights.

Reads the existing verification-history artifacts:
  verification/metrics/latest.json
  verification/weights.json

The tool is deliberately read-only with respect to forecast inputs and weights.
It emits a compact, machine-readable audit report. It does not activate weights.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

GLOBAL_MIN_SAMPLES = 200
GLOBAL_MIN_VINTAGES = 20
COURSE_MIN_SAMPLES = 100
COURSE_MIN_VINTAGES = 10
LEADS = tuple(str(day) for day in range(1, 17))


def read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as handle:
        value = json.load(handle)
    if not isinstance(value, dict):
        raise ValueError(f"{path} must contain a JSON object")
    return value


def number(value: Any) -> float | None:
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    return result if result == result and abs(result) != float("inf") else None


def summarize_source(name: str, row: dict[str, Any], min_samples: int,
                     min_vintages: int) -> dict[str, Any]:
    samples = int(row.get("sample_count") or 0)
    vintages = int(row.get("distinct_vintage_count") or 0)
    mae, rmse, bias = (number(row.get(key)) for key in ("MAE", "RMSE", "Bias"))
    eligible = (
        samples >= min_samples
        and vintages >= min_vintages
        and mae is not None
        and rmse is not None
        and bias is not None
    )
    return {
        "source": name,
        "sample_count": samples,
        "distinct_vintage_count": vintages,
        "mae_c": mae,
        "rmse_c": rmse,
        "bias_c": bias,
        "bias_interpretation": (
            "warm_bias" if bias is not None and bias > 0.05
            else "cold_bias" if bias is not None and bias < -0.05
            else "near_neutral" if bias is not None
            else "insufficient_data"
        ),
        "weight_eligible": eligible,
    }


def build_report(metrics: dict[str, Any], weights: dict[str, Any]) -> dict[str, Any]:
    variable = (metrics.get("variables") or {}).get("temperature_c") or {}
    weight_variable = (weights.get("variables") or {}).get("temperature_c") or {}
    min_samples = int(weights.get("minimum_global_variable_samples") or GLOBAL_MIN_SAMPLES)
    min_vintages = int(weights.get("minimum_global_variable_vintages") or GLOBAL_MIN_VINTAGES)
    course_min_samples = int(weights.get("minimum_course_variable_samples") or COURSE_MIN_SAMPLES)
    course_min_vintages = int(weights.get("minimum_course_variable_vintages") or COURSE_MIN_VINTAGES)

    lead_report: dict[str, Any] = {}
    for lead in LEADS:
        rows = variable.get("lead_days", {}).get(lead) or {}
        sources = [
            summarize_source(name, row, min_samples, min_vintages)
            for name, row in rows.items()
            if isinstance(row, dict)
        ]
        ranked = sorted(
            (row for row in sources if row["mae_c"] is not None),
            key=lambda row: row["mae_c"],
        )
        eligible = [row["source"] for row in sources if row["weight_eligible"]]
        lead_report[lead] = {
            "source_count": len(sources),
            "sources": sorted(sources, key=lambda row: (
                row["mae_c"] is None, row["mae_c"] if row["mae_c"] is not None else 0
            )),
            "provisional_best_source": ranked[0]["source"] if ranked else None,
            "provisional_best_mae_c": ranked[0]["mae_c"] if ranked else None,
            "eligible_sources": eligible,
            "status": "eligible" if eligible else "warming_up",
        }

    course_input = variable.get("by_course") or {}
    course_report: dict[str, Any] = {}
    eligible_course_source_count = 0
    for course, lead_rows in course_input.items():
        per_lead: dict[str, Any] = {}
        for lead in LEADS:
            rows = (lead_rows or {}).get(lead) or {}
            sources = [
                summarize_source(name, row, course_min_samples, course_min_vintages)
                for name, row in rows.items()
                if isinstance(row, dict)
            ]
            per_lead[lead] = {
                "sources": sources,
                "eligible_sources": [row["source"] for row in sources if row["weight_eligible"]],
            }
            eligible_course_source_count += len(per_lead[lead]["eligible_sources"])
        course_report[course] = per_lead

    # Course-level diagnostics: rank persistent course/source error patterns.
    # These are descriptive only; low per-course sample counts remain provisional.
    course_diagnostics: dict[str, Any] = {
        "course_count": len(course_input),
        "lead_days": {},
        "source_across_courses": {},
        "interpretation": (
            "Course rankings summarize the median MAE across available sources. "
            "They are diagnostic, not a causal attribution or weight recommendation."
        ),
    }
    def median_value(values: list[float]) -> float | None:
        ordered = sorted(values)
        if not ordered:
            return None
        middle = len(ordered) // 2
        return ordered[middle] if len(ordered) % 2 else (ordered[middle - 1] + ordered[middle]) / 2

    for lead in LEADS:
        course_rows = []
        source_course_mae: dict[str, list[float]] = {}
        source_course_bias: dict[str, list[float]] = {}
        for course, lead_rows in course_input.items():
            rows = (lead_rows or {}).get(lead) or {}
            values = [
                summarize_source(name, row, course_min_samples, course_min_vintages)
                for name, row in rows.items()
                if isinstance(row, dict)
            ]
            valid_mae = [row for row in values if row["mae_c"] is not None]
            if not valid_mae:
                continue
            mae_values = [row["mae_c"] for row in valid_mae]
            bias_values = [row["bias_c"] for row in valid_mae if row["bias_c"] is not None]
            worst = max(valid_mae, key=lambda row: row["mae_c"])
            course_rows.append({
                "course": course,
                "source_count": len(valid_mae),
                "median_source_mae_c": round(median_value(mae_values), 3),
                "mean_source_mae_c": round(sum(mae_values) / len(mae_values), 3),
                "worst_source": worst["source"],
                "worst_source_mae_c": round(worst["mae_c"], 3),
                "median_source_bias_c": round(median_value(bias_values), 3) if bias_values else None,
                "minimum_sample_count": min(row["sample_count"] for row in valid_mae),
                "minimum_vintage_count": min(row["distinct_vintage_count"] for row in valid_mae),
                "eligible_source_count": sum(1 for row in valid_mae if row["weight_eligible"]),
                "status": "eligible" if any(row["weight_eligible"] for row in valid_mae) else "provisional",
            })
            for row in valid_mae:
                if row["mae_c"] is not None:
                    source_course_mae.setdefault(row["source"], []).append(row["mae_c"])
                if row["bias_c"] is not None:
                    source_course_bias.setdefault(row["source"], []).append(row["bias_c"])
        course_rows.sort(key=lambda row: row["median_source_mae_c"], reverse=True)
        course_diagnostics["lead_days"][lead] = {
            "course_count_with_data": len(course_rows),
            "provisional_worst_courses": course_rows[:10],
            "provisional_best_courses": list(reversed(course_rows[-10:])),
            "all_courses_ranked": course_rows,
        }
        course_diagnostics["source_across_courses"][lead] = {}
        for source in sorted(set(source_course_mae) | set(source_course_bias)):
            mae_values = source_course_mae.get(source, [])
            bias_values = source_course_bias.get(source, [])
            course_diagnostics["source_across_courses"][lead][source] = {
                "course_count": len(mae_values),
                "median_course_mae_c": round(median_value(mae_values), 3) if mae_values else None,
                "mean_course_mae_c": round(sum(mae_values) / len(mae_values), 3) if mae_values else None,
                "median_course_bias_c": round(median_value(bias_values), 3) if bias_values else None,
                "interpretation": "provisional; course rows may contain only one forecast vintage",
            }

    global_weight_values = [
        value for value in (weight_variable.get("lead_days") or {}).values()
        if isinstance(value, dict) and value
    ]
    course_weight_values = [
        value
        for lead_rows in (weight_variable.get("by_course") or {}).values()
        for value in (lead_rows or {}).values()
        if isinstance(value, dict) and value
    ]
    active_global_weights = any(global_weight_values)
    active_course_weights = any(course_weight_values)

    evaluated_vintages = int(metrics.get("evaluated_vintages") or 0)
    global_eligible_count = sum(
        len(value["eligible_sources"]) for value in lead_report.values()
    )
    warnings = []
    if evaluated_vintages < min_vintages:
        warnings.append(
            f"Only {evaluated_vintages} evaluated vintages; global threshold is {min_vintages}."
        )
    if not global_eligible_count:
        warnings.append("No source/lead pair currently meets both temperature sample and vintage gates.")
    if active_global_weights or active_course_weights:
        warnings.append("Temperature weights are populated; verify gate compliance before using them.")
    if not course_input:
        warnings.append("No per-course temperature verification records are present.")

    return {
        "schema_version": 1,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "verification_source": metrics.get("verification_source"),
        "forecast_hours": metrics.get("forecast_hours", "06:00-18:00"),
        "verification_window_days": metrics.get("verification_window_days"),
        "evaluated_vintages": evaluated_vintages,
        "thresholds": {
            "global": {"minimum_samples_per_source_per_lead": min_samples,
                       "minimum_distinct_vintages": min_vintages},
            "course": {"minimum_samples_per_source_per_lead": course_min_samples,
                       "minimum_distinct_vintages": course_min_vintages},
        },
        "overall_status": "eligible_for_weight_review" if global_eligible_count else "warming_up",
        "global_eligible_source_lead_pairs": global_eligible_count,
        "course_eligible_source_lead_pairs": eligible_course_source_count,
        "temperature_weights": {
            "global_populated": active_global_weights,
            "course_populated": active_course_weights,
            "weighting_status": "review_required" if (active_global_weights or active_course_weights) else "not_active",
        },
        "lead_days": lead_report,
        "by_course": course_report,
        "course_diagnostics": course_diagnostics,
        "warnings": warnings,
        "policy": (
            "Audit only. Do not alter the live forecast, UI, deployment, or temperature weights. "
            "A low MAE ranking is provisional until the sample and independent-vintage gates pass."
        ),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metrics", type=Path, required=True)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    report = build_report(read_json(args.metrics), read_json(args.weights))
    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    else:
        print(rendered, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
