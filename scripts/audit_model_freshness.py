#!/usr/bin/env python3
"""Read-only per-model freshness diagnostic for a published course-cache index.

The diagnostic never changes cache files. Missing model timestamps are not
silently replaced with the index timestamp: each model is assessed separately.
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CORE_MODELS = (
    "ECMWF IFS",
    "NOAA GFS",
    "DWD ICON",
    "JMA GSM",
    "Canada GEM",
    "ECMWF AIFS",
)
DEFAULT_MAX_AGE_HOURS = 4.0
FUTURE_TOLERANCE_MINUTES = 5.0


def parse_timestamp(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)


def assess_timestamp(
    value: Any,
    now: datetime,
    max_age_hours: float,
) -> dict[str, Any]:
    parsed = parse_timestamp(value)
    if parsed is None:
        return {"status": "INVALID", "generated_at": value, "age_hours": None}

    age_hours = (now - parsed).total_seconds() / 3600
    if age_hours < -(FUTURE_TOLERANCE_MINUTES / 60):
        status = "INVALID"
    elif age_hours > max_age_hours:
        status = "STALE"
    else:
        status = "FRESH"

    return {
        "status": status,
        "generated_at": value,
        "age_hours": round(age_hours, 3),
    }


def build_report(
    index: dict[str, Any],
    now: datetime | None = None,
    max_age_hours: float = DEFAULT_MAX_AGE_HOURS,
) -> dict[str, Any]:
    if max_age_hours <= 0:
        raise ValueError("max_age_hours must be greater than zero")
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)

    overall = assess_timestamp(index.get("generated_at"), current, max_age_hours)
    raw_model_times = index.get("model_generated_at")
    model_times = raw_model_times if isinstance(raw_model_times, dict) else {}

    models: dict[str, dict[str, Any]] = {}
    for model in CORE_MODELS:
        if model not in model_times:
            models[model] = {
                "status": "MISSING",
                "generated_at": None,
                "age_hours": None,
            }
        else:
            models[model] = assess_timestamp(
                model_times[model], current, max_age_hours
            )

    counts = {
        status: sum(item["status"] == status for item in models.values())
        for status in ("FRESH", "STALE", "MISSING", "INVALID")
    }
    all_fresh = overall["status"] == "FRESH" and counts["FRESH"] == len(CORE_MODELS)
    return {
        "schema_version": 1,
        "diagnostic": "per_model_cache_freshness",
        "checked_at": current.isoformat(),
        "timezone": "UTC",
        "threshold_hours": max_age_hours,
        "course_count": index.get("course_count"),
        "index": overall,
        "models": models,
        "summary": {
            **counts,
            "model_count": len(CORE_MODELS),
            "all_models_fresh": all_fresh,
            "overall_status": "FRESH" if all_fresh else "DEGRADED",
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("index", type=Path, help="Path to course-cache/index.json")
    parser.add_argument("--max-age-hours", type=float, default=DEFAULT_MAX_AGE_HOURS)
    parser.add_argument("--output", type=Path, help="Optional JSON report output path")
    args = parser.parse_args()

    try:
        index = json.loads(args.index.read_text(encoding="utf-8"))
        if not isinstance(index, dict):
            raise ValueError("index JSON root must be an object")
        report = build_report(index, max_age_hours=args.max_age_hours)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Freshness diagnostic failed: {exc}", file=sys.stderr)
        return 2

    rendered = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(rendered, encoding="utf-8")
    print(rendered, end="")
    return 0 if report["summary"]["all_models_fresh"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
