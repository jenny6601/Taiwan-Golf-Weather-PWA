#!/usr/bin/env python3
"""Split the public nationwide forecast cache into one small JSON file per course."""
from __future__ import annotations
import hashlib
import json
import os
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

CORE_MODELS = (
    "ECMWF IFS", "NOAA GFS", "DWD ICON",
    "JMA GSM", "Canada GEM", "ECMWF AIFS",
)
CORE_VALID_FIELDS = ("temp", "feel", "mm", "wind", "dir", "rh", "code")
MAX_CACHE_AGE_HOURS = 4


def valid_core_rows(rows):
    return [
        row for row in rows
        if isinstance(row, dict)
        and all(row.get(field) is not None for field in CORE_VALID_FIELDS)
    ]


def validate_core_model_coverage(courses, model_names, forecast_date):
    missing_models = [name for name in CORE_MODELS if name not in model_names]
    if missing_models:
        raise SystemExit("Source forecast cache is missing core models: " + ", ".join(missing_models))
    insufficient = []
    for course_name, entry in courses.items():
        rows_by_model = entry.get("dates", {}).get(forecast_date, {}).get("modelRows", {})
        available = [
            model for model in CORE_MODELS
            if len(valid_core_rows(rows_by_model.get(model, []))) >= 9
        ]
        if len(available) < 5:
            insufficient.append(f"{course_name}={len(available)}/6")
    if insufficient:
        raise SystemExit(
            "Refusing to publish incomplete source cache: fewer than 5/6 core models "
            "with at least 9 daytime hourly rows for "
            + ", ".join(insufficient[:12])
            + (f"; and {len(insufficient)-12} more courses" if len(insufficient) > 12 else "")
        )

SOURCE = "https://raw.githubusercontent.com/jenny6601/Taiwan-Golf-Weather/main/data/forecast_cache.json"
SOURCE_FILE = os.environ.get("FORECAST_CACHE_PATH")
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "course-cache")
OUT.mkdir(parents=True, exist_ok=True)

if SOURCE_FILE:
    cache = json.loads(Path(SOURCE_FILE).read_text(encoding="utf-8"))
else:
    req = urllib.request.Request(SOURCE, headers={"User-Agent": "Taiwan-Golf-Weather-PWA-cache-splitter/1.0"})
    with urllib.request.urlopen(req, timeout=90) as response:
        cache = json.load(response)

courses = cache.get("courses")
model_names = cache.get("model_names", [])
if not isinstance(courses, dict) or not courses:
    raise SystemExit("Source forecast cache has no courses.")
generated_at = cache.get("generated_at")
if not generated_at:
    raise SystemExit("Source forecast cache is missing generated_at.")
if len(courses) != 57:
    raise SystemExit(f"Source cache must contain exactly 57 courses; found {len(courses)}.")

try:
    generated_dt = datetime.fromisoformat(str(generated_at).replace("Z", "+00:00"))
except ValueError as exc:
    raise SystemExit(f"Source cache generated_at is invalid: {exc}")
if generated_dt.tzinfo is None:
    raise SystemExit("Source cache generated_at must include a timezone.")
age_hours = (datetime.now(timezone.utc) - generated_dt.astimezone(timezone.utc)).total_seconds() / 3600
if age_hours < -0.083 or age_hours > MAX_CACHE_AGE_HOURS:
    raise SystemExit(
        f"Source forecast cache is stale or future-dated: age={age_hours:.1f}h; "
        f"limit={MAX_CACHE_AGE_HOURS}h; generated_at={generated_at}"
    )
forecast_date = generated_dt.astimezone(ZoneInfo("Asia/Taipei")).date().isoformat()
validate_core_model_coverage(courses, model_names, forecast_date)

course_dir = OUT / "courses"
course_dir.mkdir(parents=True, exist_ok=True)
index = {
    "schema_version": 1,
    "generated_at": generated_at,
    "timezone": cache.get("timezone", "Asia/Taipei"),
    "course_count": len(courses),
    "model_names": model_names,
    "model_count": len(model_names),
    "model_metadata": cache.get("model_metadata", {}),
    "model_generated_at": cache.get("model_generated_at", {}),
    "courses": {},
}
for name, entry in sorted(courses.items(), key=lambda item: item[0]):
    key = hashlib.sha1(name.encode("utf-8")).hexdigest()[:16]
    rel = f"courses/{key}.json"
    payload = {
        "schema_version": cache.get("schema_version", 1),
        "generated_at": generated_at,
        "timezone": cache.get("timezone", "Asia/Taipei"),
        "course_count": 1,
        "model_names": model_names,
        "model_count": len(model_names),
        "model_metadata": cache.get("model_metadata", {}),
        "model_generated_at": cache.get("model_generated_at", {}),
        "courses": {name: entry},
    }
    (OUT / rel).write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    index["courses"][name] = rel

(OUT / "index.json").write_text(json.dumps(index, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
coverage = {
    model: sum(
        1 for entry in courses.values()
        if any(day.get("modelRows", {}).get(model) for day in entry.get("dates", {}).values())
    )
    for model in model_names
}
print(f"Validated and split {len(courses)} courses; models={model_names}; coverage={coverage}; source_age={age_hours:.1f}h; generated_at={generated_at}")
