#!/usr/bin/env python3
"""Batch eight-source temperature disagreement diagnostics for indexed courses.

Reads three already-downloaded cache snapshots (core, Visual Crossing, Foreca),
matches courses by name/path from their index.json files, and emits a single
JSON report. This is read-only and does not change forecast fusion or UI.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

from temperature_source_disagreement_report import build_report


def _json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def build_batch_report(core_index_path: Path, vc_index_path: Path,
                       foreca_index_path: Path, core_root: Path,
                       vc_root: Path, foreca_root: Path,
                       dates: tuple[str, ...], course_names: tuple[str, ...] | None = None) -> dict[str, Any]:
    indexes = {
        "core": _json(core_index_path),
        "Visual Crossing": _json(vc_index_path),
        "Foreca": _json(foreca_index_path),
    }
    maps = {name: data.get("courses", {}) for name, data in indexes.items()}
    names = sorted(set.intersection(*(set(mapping) for mapping in maps.values())))
    if course_names:
        requested = set(course_names)
        names = [name for name in names if name in requested]

    roots = {"core": core_root, "Visual Crossing": vc_root, "Foreca": foreca_root}
    summaries: dict[str, Any] = {}
    missing: list[dict[str, str]] = []
    for course in names:
        loaded: dict[str, dict[str, Any]] = {}
        failed = False
        for source, mapping in maps.items():
            path = roots[source] / mapping[course]
            if not path.is_file():
                missing.append({"course": course, "source": source, "path": str(path)})
                failed = True
                break
            loaded[source] = _json(path)
        if failed:
            continue
        report = build_report(
            loaded["core"], loaded["Visual Crossing"], loaded["Foreca"],
            course=course, dates=dates,
        )
        for date, detail in report["dates"].items():
            hourly = detail["hourly"]
            valid = [item for item in hourly.values() if item["source_count"] >= 4]
            spreads = [item["spread_c"] for item in valid if item["spread_c"] is not None]
            summaries.setdefault(course, {})[date] = {
                "hours_with_at_least_four_sources": len(valid),
                "hours_with_source_disagreement": sum(
                    item["classification"] == "source_disagreement" for item in valid
                ),
                "hours_with_outlier_excluded": sum(
                    item["classification"] == "outlier_excluded" for item in valid
                ),
                "max_spread_c": round(max(spreads), 2) if spreads else None,
                "mean_spread_c": round(sum(spreads) / len(spreads), 2) if spreads else None,
                "daily_excluded_sources": detail["daily_excluded_sources"],
                "hourly": hourly,
            }

    return {
        "schema_version": 1,
        "report_type": "eight_source_temperature_course_batch",
        "course_count_in_all_three_indexes": len(set.intersection(*(set(mapping) for mapping in maps.values()))),
        "course_count_reported": len(summaries),
        "dates": list(dates),
        "cache_generated_at": {
            name: index.get("generated_at") for name, index in indexes.items()
        },
        "courses": summaries,
        "missing_course_files": missing,
        "limitations": [
            "This report measures forecast-source disagreement, not forecast accuracy.",
            "Cache snapshots may have different generation times; freshness is shown per course report.",
            "Accuracy ranking requires paired forecasts and observed temperatures from matching forecast vintages.",
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--core-index", required=True, type=Path)
    parser.add_argument("--vc-index", required=True, type=Path)
    parser.add_argument("--foreca-index", required=True, type=Path)
    parser.add_argument("--core-root", required=True, type=Path)
    parser.add_argument("--vc-root", required=True, type=Path)
    parser.add_argument("--foreca-root", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--dates", nargs="+", required=True)
    parser.add_argument("--courses", nargs="*")
    args = parser.parse_args()

    report = build_batch_report(
        args.core_index, args.vc_index, args.foreca_index,
        args.core_root, args.vc_root, args.foreca_root,
        tuple(args.dates), tuple(args.courses) if args.courses else None,
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    print(json.dumps({
        "status": "ok",
        "courses_reported": report["course_count_reported"],
        "missing_course_files": len(report["missing_course_files"]),
        "output": str(args.output),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
