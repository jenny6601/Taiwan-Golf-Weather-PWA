#!/usr/bin/env python3
"""Read-only, 57-course freshness and schema audit for forecast and CWA sources."""
from __future__ import annotations

import concurrent.futures
import json
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))
from verification_history import (
    CORE_MODEL_SOURCES,
    COURSE_BASE,
    COURSE_INDEX_URL,
    FORECA_BASE,
    FORECA_INDEX_URL,
    LIVE_URL,
    VC_BASE,
    VC_INDEX_URL,
    local_date,
    name_key,
    parse_dt,
)

COURSE_MAX_AGE_HOURS = 4
PROVIDER_MAX_AGE_HOURS = 36
MIN_PROVIDER_COURSES = 50
MIN_CWA_COURSES = 50
MIN_DAY_ROWS = 9
CORE_VALID_FIELDS = ("temp", "feel", "mm", "wind", "dir", "rh", "code")


def fetch_json(url: str, attempts: int = 3) -> dict:
    last_error = None
    for attempt in range(attempts):
        try:
            request = Request(url, headers={
                "User-Agent": "Taiwan-Golf-Weather-Source-Audit/2.0",
                "Accept": "application/json",
                "Cache-Control": "no-cache",
            })
            with urlopen(request, timeout=45) as response:
                return json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            last_error = exc
            if attempt + 1 < attempts:
                time.sleep(2 ** attempt)
    raise RuntimeError(f"Unable to read {url}: {last_error}")


def load_course_cache_index() -> dict:
    local_root = os.environ.get("COURSE_CACHE_DIR")
    if local_root:
        return json.loads((Path(local_root) / "index.json").read_text(encoding="utf-8"))
    return fetch_json(COURSE_INDEX_URL)


def fetch_course_cache_payload(relative_path: str) -> dict:
    local_root = os.environ.get("COURSE_CACHE_DIR")
    if local_root:
        return json.loads((Path(local_root) / relative_path).read_text(encoding="utf-8"))
    return fetch_json(COURSE_BASE + relative_path)


def validate_index_freshness(index: dict, label: str, max_age_hours: float, now=None) -> float:
    generated = parse_dt(index.get("generated_at"))
    if not generated:
        raise RuntimeError(f"{label} index is missing a valid generated_at")
    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    age_hours = (current - generated).total_seconds() / 3600
    if age_hours < -0.083 or age_hours > max_age_hours:
        raise RuntimeError(
            f"{label} index is stale or future-dated: age={age_hours:.1f}h; "
            f"limit={max_age_hours:.1f}h; generated_at={index.get('generated_at')}"
        )
    return age_hours


def course_entry_from_payload(payload: dict, course_name: str) -> dict:
    courses = payload.get("courses") or {}
    if course_name in courses:
        return courses[course_name]
    match = next(
        (entry for name, entry in courses.items() if name_key(name) == name_key(course_name)),
        None,
    )
    if match is None:
        raise RuntimeError(f"Course entry missing: {course_name}")
    return match


def valid_core_rows(rows: list[dict]) -> list[dict]:
    return [
        row for row in rows
        if isinstance(row, dict)
        and all(row.get(field) is not None for field in CORE_VALID_FIELDS)
    ]


def validate_core_course_coverage(course_name: str, entry: dict, forecast_date: str) -> list[str]:
    rows_by_model = (
        (entry.get("dates") or {}).get(forecast_date, {}).get("modelRows") or {}
    )
    available = [
        model for model in CORE_MODEL_SOURCES
        if len(valid_core_rows(rows_by_model.get(model, []))) >= MIN_DAY_ROWS
    ]
    if len(available) < 5:
        raise RuntimeError(
            f"{course_name} on {forecast_date}: only {len(available)}/6 core models "
            f"have at least {MIN_DAY_ROWS} daytime rows"
        )
    required = {"temp", "feel", "mm", "wind", "dir", "rh", "code"}
    for model in available:
        rows = valid_core_rows(rows_by_model[model])
        sample = next((row for row in rows if row.get("time") == "10:00"), None)
        if not sample or any(sample.get(field) is None for field in required):
            raise RuntimeError(
                f"{course_name} / {model}: required 10:00 fields missing "
                f"({', '.join(sorted(required))})"
            )
    return available


def audit_provider_course(
    course_name: str, index: dict, base: str, provider_name: str, forecast_date: str
) -> bool:
    rel = (index.get("courses") or {}).get(course_name)
    if not rel:
        return False
    payload = fetch_json(base + rel)
    entry = course_entry_from_payload(payload, course_name)
    provider = (
        ((entry.get(forecast_date) or {}).get("providers") or {}).get(provider_name) or {}
    )
    if provider.get("status") != "ok":
        return False
    hourly = provider.get("hourly") or []
    usable = []
    for row in hourly:
        stamp = str(row.get("time") or "")
        if stamp[:10] != forecast_date or len(stamp) < 16:
            continue
        hour = int(stamp[11:13])
        # Visual Crossing timestamps its hourly period at the start; the PWA
        # shifts 05:00-17:00 to 06:00-18:00 before joining the hourly pool.
        in_window = 5 <= hour <= 17 if provider_name == "Visual Crossing" else 6 <= hour <= 18
        if in_window and all(
            row.get(field) is not None
            for field in ("temperature_2m", "precipitation", "wind_speed_10m")
        ):
            usable.append(row)
    return len(usable) >= MIN_DAY_ROWS


def audit_provider_coverage(
    label: str, index: dict, base: str, provider_name: str, forecast_date: str
) -> int:
    names = list((index.get("courses") or {}).keys())
    if len(names) != 57:
        raise RuntimeError(f"{label} index must contain 57 courses; found {len(names)}")
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        checks = pool.map(
            lambda name: audit_provider_course(
                name, index, base, provider_name, forecast_date
            ),
            names,
        )
        coverage = sum(bool(value) for value in checks)
    if coverage < MIN_PROVIDER_COURSES:
        raise RuntimeError(
            f"{label} current-date hourly coverage below threshold: "
            f"{coverage}/57; required {MIN_PROVIDER_COURSES}/57"
        )
    return coverage


def main() -> None:
    course_index = load_course_cache_index()
    vc_index = fetch_json(VC_INDEX_URL)
    foreca_index = fetch_json(FORECA_INDEX_URL)
    live = fetch_json(LIVE_URL)

    course_age = validate_index_freshness(
        course_index, "Core forecast cache", COURSE_MAX_AGE_HOURS
    )
    vc_age = validate_index_freshness(
        vc_index, "Visual Crossing", PROVIDER_MAX_AGE_HOURS
    )
    foreca_age = validate_index_freshness(
        foreca_index, "Foreca", PROVIDER_MAX_AGE_HOURS
    )

    course_names = list((course_index.get("courses") or {}).keys())
    live_courses = list((live.get("courses") or {}).values())
    live_names = [item.get("course_name") for item in live_courses if item.get("course_name")]
    normalized_live = {name_key(name) for name in live_names}
    matched_names = [name for name in course_names if name_key(name) in normalized_live]

    if len(course_names) != 57 or len(live_courses) != 57:
        raise SystemExit(
            f"Expected 57 courses; forecast index={len(course_names)}, CWA={len(live_courses)}"
        )
    if len(matched_names) != 57:
        raise SystemExit(f"Course-name mapping incomplete: {len(matched_names)}/57")
    if any(model not in (course_index.get("model_names") or []) for model in CORE_MODEL_SOURCES):
        raise SystemExit("Core forecast index is missing one or more of the six required models")

    forecast_date = local_date(course_index["generated_at"]).isoformat()
    # Provider caches may be generated after today's daytime window has begun or ended.
    # Audit their next full 06:00–18:00 forecast window, not already elapsed hours.
    vc_forecast_date = (local_date(vc_index["generated_at"]) + timedelta(days=1)).isoformat()
    foreca_forecast_date = (local_date(foreca_index["generated_at"]) + timedelta(days=1)).isoformat()
    core_coverage = {model: 0 for model in CORE_MODEL_SOURCES}

    def audit_core_course(course_name: str) -> list[str]:
        rel = course_index["courses"][course_name]
        payload = fetch_course_cache_payload(rel)
        entry = course_entry_from_payload(payload, course_name)
        return validate_core_course_coverage(course_name, entry, forecast_date)

    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futures = {
            pool.submit(audit_core_course, name): name for name in course_names
        }
        for future in concurrent.futures.as_completed(futures):
            name = futures[future]
            try:
                for model in future.result():
                    core_coverage[model] += 1
            except Exception as exc:
                raise SystemExit(f"Core cache audit failed: {name}: {exc}") from exc

    provider_checks = [
        (
            "Visual Crossing",
            audit_provider_coverage(
                "Visual Crossing", vc_index, VC_BASE,
                "Visual Crossing", vc_forecast_date
            ),
        ),
        (
            "Foreca",
            audit_provider_coverage(
                "Foreca", foreca_index, FORECA_BASE,
                "Foreca", foreca_forecast_date
            ),
        ),
    ]

    weather_pass = 0
    for item in live_courses:
        weather = item.get("weather") or {}
        station = weather.get("station") or {}
        if (
            station.get("quality_status") == "passed"
            and isinstance(station.get("distance_km"), (int, float))
            and station["distance_km"] <= 15
            and isinstance(station.get("observation_age_minutes"), (int, float))
            and station["observation_age_minutes"] <= 90
            and isinstance(weather.get("temperature_c"), (int, float))
            and isinstance(weather.get("wind_speed_ms"), (int, float))
        ):
            weather_pass += 1
    if weather_pass < MIN_CWA_COURSES:
        raise SystemExit(
            f"CWA hourly weather observation coverage too low: {weather_pass}/57"
        )

    print("LIVE SOURCE SCHEMA AUDIT: PASS")
    print("Core cache input: " + ("local controlled dry-run artifact" if os.environ.get("COURSE_CACHE_DIR") else "course-cache branch"))
    print(f"Forecast cache freshness: {course_age:.1f}h / {COURSE_MAX_AGE_HOURS}h")
    print(f"Forecast date: {forecast_date}; course mapping: {len(matched_names)}/57")
    print("Core model coverage: " + ", ".join(
        f"{model} {count}/57" for model, count in core_coverage.items()
    ))
    print(f"Visual Crossing freshness: {vc_age:.1f}h / {PROVIDER_MAX_AGE_HOURS}h; audit date: {vc_forecast_date}")
    print(f"Foreca freshness: {foreca_age:.1f}h / {PROVIDER_MAX_AGE_HOURS}h; audit date: {foreca_forecast_date}")
    for label, coverage in provider_checks:
        print(f"{label} current-date hourly coverage: {coverage}/57")
    print(f"CWA quality-passed weather stations within 15 km and 90 min: {weather_pass}/57")
    print(f"CWA source generated_at: {live.get('generated_at')}")


if __name__ == "__main__":
    main()
