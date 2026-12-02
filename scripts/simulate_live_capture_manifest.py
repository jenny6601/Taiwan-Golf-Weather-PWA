#!/usr/bin/env python3
"""Run the real forecast-vintage normalization against current published caches.

All writes are redirected to a temporary directory. No Git branch, published
cache, or immutable verification-history archive is modified.
"""
from __future__ import annotations

import argparse
import gzip
import json
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from zoneinfo import ZoneInfo

import verification_history as history

TZ = ZoneInfo("Asia/Taipei")


def run_simulation(now=None):
    capture_time_basis = "explicit"
    if now is None:
        # Anchor the replay to the actual core cache-index generation timestamp.
        # This avoids falsely rejecting a valid cache merely because CI started later.
        core_index = history.get_json(history.COURSE_INDEX_URL)
        generated = history.parse_dt(core_index.get("generated_at"))
        if generated is None:
            raise RuntimeError("Core cache index has no valid generated_at timestamp")
        now = generated.astimezone(TZ) + timedelta(minutes=1)
        capture_time_basis = "core_cache_index_generated_at_plus_1_minute"
    with tempfile.TemporaryDirectory(prefix="forecast-manifest-simulation-") as temp:
        history.ROOT = Path(temp)
        result = history.archive_forecast_vintage(now)
        if result.get("status") != "archived":
            return {
                "status": result.get("status"),
                "issue_date": result.get("issue_date"),
                "capture_result": result,
                "manifest": None,
            }
        manifest_path = Path(temp) / result["capture_manifest"]
        with gzip.open(manifest_path, "rt", encoding="utf-8") as stream:
            manifest = json.load(stream)

        source_summary = {}
        for source, leads in manifest["sources"].items():
            source_summary[source] = {}
            for lead, row in leads.items():
                raw = row["raw_numeric_temperature_hours"]
                normalized = row["normalized_numeric_temperature_hours"]
                source_summary[source][lead] = {
                    "valid_date": row["valid_date"],
                    "raw_courses": row["raw_courses_with_numeric_temperature"],
                    "raw_hours": raw,
                    "normalized_courses": row["normalized_courses_with_numeric_temperature"],
                    "normalized_hours": normalized,
                    "hours_lost": max(0, raw - normalized),
                    "retention_pct": row["normalization_retention_pct"],
                    "available_true_rows": row["available_true_rows"],
                    "provider_status_ok_rows": row["provider_status_ok_rows"],
                }
        return {
            "status": "simulated",
            "issue_date": manifest["issue_date"],
            "captured_at": manifest["captured_at"],
            "capture_time_basis": capture_time_basis,
            "cache_indexes": {
                "open_meteo": {
                    "generated_at": manifest["forecast_cache_index_generated_at"],
                    "age_hours": manifest["forecast_cache_age_hours"],
                    "indexed_courses": manifest["indexed_course_count"],
                },
                "visual_crossing": {
                    "generated_at": manifest["visual_crossing_index_generated_at"],
                    "age_hours": manifest["visual_crossing_cache_age_hours"],
                    "indexed_courses": manifest["visual_crossing_indexed_course_count"],
                },
                "foreca": {
                    "generated_at": manifest["foreca_index_generated_at"],
                    "age_hours": manifest["foreca_cache_age_hours"],
                    "indexed_courses": manifest["foreca_indexed_course_count"],
                },
            },
            "course_files_fetched_successfully": manifest["course_files_fetched_successfully"],
            "course_file_fetch_errors": manifest["course_file_fetch_errors"],
            "model_names": manifest["model_names"],
            "source_lead": source_summary,
            "scope": "real current cache payloads passed through the actual archive normalization path; writes confined to temporary directory",
            "interpretation": "Availability and normalization retention only; not forecast accuracy.",
        }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="capture-manifest-live-simulation.json")
    args = parser.parse_args()
    report = run_simulation()
    with open(args.output, "w", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
    compact = {
        "status": report["status"],
        "issue_date": report.get("issue_date"),
        "course_files_fetched_successfully": report.get("course_files_fetched_successfully"),
        "sources": {
            source: {
                "D1_raw_hours": leads.get("1", {}).get("raw_hours"),
                "D1_normalized_hours": leads.get("1", {}).get("normalized_hours"),
                "D16_raw_hours": leads.get("16", {}).get("raw_hours"),
                "D16_normalized_hours": leads.get("16", {}).get("normalized_hours"),
            }
            for source, leads in report.get("source_lead", {}).items()
        },
        "errors": report.get("course_file_fetch_errors", []),
        "output": args.output,
    }
    print(json.dumps(compact, ensure_ascii=False))
    if report["status"] != "simulated" or report.get("course_files_fetched_successfully") != 57:
        raise SystemExit("Live manifest simulation did not complete for all 57 courses.")


if __name__ == "__main__":
    main()
