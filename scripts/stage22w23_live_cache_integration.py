#!/usr/bin/env python3
"""Read-only live-cache integration check for Stage 22W-23.

The core forecast freshness gate is relaxed only inside this temporary test
because the currently published core cache may be older than four hours.
No repository branch or persistent verification archive is written.
"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "verification_history.py"
SPEC = importlib.util.spec_from_file_location("verification_history_stage22w23", MODULE_PATH)
verification = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verification)


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="stage22w23-cache-audit-") as temp:
        verification.ROOT = Path(temp)
        # This is a cache coverage / timestamp integration test, not a freshness
        # acceptance test. Preserve the production 36-hour VC/Foreca gates.
        verification.FORECAST_MAX_AGE_HOURS = 72
        now = datetime.now(verification.TZ)
        result = verification.archive_forecast_vintage(now)
        if result.get("status") != "archived":
            raise SystemExit(f"Live cache archive did not complete: {result}")

        archive_path = verification.ROOT / "forecasts" / f"{now.date().isoformat()}.json.gz"
        archive = verification.read_gzip_json(archive_path)
        expected_sources = set(verification.SOURCES)
        actual_sources = set(archive.get("sources", []))
        if actual_sources != expected_sources:
            raise SystemExit(
                f"Expected all eight sources, found {sorted(actual_sources)}"
            )
        if len(archive.get("courses", {})) != 57:
            raise SystemExit("Expected 57 golf courses in the temporary archive")

        model_coverage = archive.get("model_course_coverage", {})
        incomplete_models = {
            name: model_coverage.get(name, 0)
            for name in verification.CORE_MODEL_SOURCES
            if model_coverage.get(name, 0) != 57
        }
        if incomplete_models:
            raise SystemExit(f"Core model course coverage incomplete: {incomplete_models}")
        if archive.get("visual_crossing_course_coverage") != 57:
            raise SystemExit("Visual Crossing course coverage is not 57/57")
        if archive.get("foreca_course_coverage") != 57:
            raise SystemExit("Foreca course coverage is not 57/57")

        for key in ("visual_crossing_generated_at", "foreca_generated_at"):
            if not archive.get(key):
                raise SystemExit(f"Missing independent source issue time: {key}")
        for key in ("visual_crossing_age_hours", "foreca_age_hours"):
            value = archive.get(key)
            if not isinstance(value, (int, float)) or value < -1:
                raise SystemExit(f"Invalid source cache age metadata: {key}={value}")

        print(json.dumps({
            "status": "passed",
            "course_count": len(archive["courses"]),
            "sources": sorted(actual_sources),
            "core_model_course_coverage": model_coverage,
            "visual_crossing_course_coverage": archive["visual_crossing_course_coverage"],
            "foreca_course_coverage": archive["foreca_course_coverage"],
            "visual_crossing_generated_at": archive["visual_crossing_generated_at"],
            "visual_crossing_age_hours": archive["visual_crossing_age_hours"],
            "foreca_generated_at": archive["foreca_generated_at"],
            "foreca_age_hours": archive["foreca_age_hours"],
            "archive_path": "temporary-only",
        }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
