#!/usr/bin/env python3
"""Read-only 16-day, 57-course coverage audit for the six core models + VC + Foreca."""
from __future__ import annotations

import concurrent.futures
import json
import os
from datetime import datetime, timedelta
from pathlib import Path

from audit_live_sources import (
    course_entry_from_payload,
    fetch_json,
    valid_core_rows,
    validate_index_freshness,
)
from verification_history import (
    CORE_MODEL_SOURCES,
    FORECA_BASE,
    FORECA_INDEX_URL,
    VC_BASE,
    VC_INDEX_URL,
    local_date,
)

MIN_VALID_HOURS = 9
PROVIDER_FIELDS = ("temperature_2m", "precipitation", "wind_speed_10m")


def core_source_count(entry: dict, forecast_date: str) -> int:
    rows_by_model = (
        (entry.get("dates") or {}).get(forecast_date, {}).get("modelRows") or {}
    )
    return sum(
        len(valid_core_rows(rows_by_model.get(model, []))) >= MIN_VALID_HOURS
        for model in CORE_MODEL_SOURCES
    )


def provider_valid_hour_count(entry: dict, provider_name: str, forecast_date: str) -> int:
    provider = (
        ((entry.get(forecast_date) or {}).get("providers") or {}).get(provider_name) or {}
    )
    if provider.get("status") != "ok":
        return 0
    usable = []
    for row in provider.get("hourly") or []:
        stamp = str(row.get("time") or "")
        if stamp[:10] != forecast_date or len(stamp) < 16:
            continue
        hour = int(stamp[11:13])
        in_window = 5 <= hour <= 17 if provider_name == "Visual Crossing" else 6 <= hour <= 18
        if in_window and all(row.get(field) is not None for field in PROVIDER_FIELDS):
            usable.append(row)
    return len(usable)


def fetch_provider_entry(course_name: str, index: dict, base: str) -> dict | None:
    rel = (index.get("courses") or {}).get(course_name)
    if not rel:
        return None
    payload = fetch_json(base + rel)
    return course_entry_from_payload(payload, course_name)


def main() -> None:
    local_root_value = os.environ.get("COURSE_CACHE_DIR")
    if not local_root_value:
        raise SystemExit("COURSE_CACHE_DIR must point to the controlled local course-cache artifact")
    local_root = Path(local_root_value)
    core_index = json.loads((local_root / "index.json").read_text(encoding="utf-8"))
    vc_index = fetch_json(VC_INDEX_URL)
    foreca_index = fetch_json(FORECA_INDEX_URL)
    vc_age = validate_index_freshness(vc_index, "Visual Crossing", 36)
    foreca_age = validate_index_freshness(foreca_index, "Foreca", 36)

    course_names = list((core_index.get("courses") or {}).keys())
    if len(course_names) != 57:
        raise SystemExit(f"Expected 57 core courses; found {len(course_names)}")
    for label, index in (("Visual Crossing", vc_index), ("Foreca", foreca_index)):
        if len(index.get("courses") or {}) != 57:
            raise SystemExit(f"{label} index must contain 57 courses")

    core_entries = {}
    for name, rel in core_index["courses"].items():
        payload = json.loads((local_root / rel).read_text(encoding="utf-8"))
        core_entries[name] = course_entry_from_payload(payload, name)

    provider_entries = {"Visual Crossing": {}, "Foreca": {}}
    requests = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        for provider_name, index, base in (
            ("Visual Crossing", vc_index, VC_BASE),
            ("Foreca", foreca_index, FORECA_BASE),
        ):
            for name in course_names:
                requests.append((
                    provider_name, name,
                    pool.submit(fetch_provider_entry, name, index, base)
                ))
        for provider_name, name, future in requests:
            provider_entries[provider_name][name] = future.result()

    start_date = local_date(core_index["generated_at"])
    dates = [(start_date + timedelta(days=offset)).isoformat() for offset in range(16)]
    print("16-DAY EIGHT-SOURCE HORIZON COVERAGE")
    print(f"Core cache generated_at: {core_index['generated_at']}")
    print(f"VC index age: {vc_age:.1f}h / 36h; Foreca index age: {foreca_age:.1f}h / 36h")
    print("date       core min/med/max   VC   Foreca   total min/med/max   >=5   >=3   <3")
    low_confidence = []
    for date in dates:
        core_values = []
        total_values = []
        vc_count = 0
        foreca_count = 0
        low_courses = []
        for name in course_names:
            core_count = core_source_count(core_entries[name], date)
            vc_hours = provider_valid_hour_count(
                provider_entries["Visual Crossing"].get(name) or {},
                "Visual Crossing", date
            )
            foreca_hours = provider_valid_hour_count(
                provider_entries["Foreca"].get(name) or {},
                "Foreca", date
            )
            vc_available = vc_hours >= MIN_VALID_HOURS
            foreca_available = foreca_hours >= MIN_VALID_HOURS
            vc_count += int(vc_available)
            foreca_count += int(foreca_available)
            total = core_count + int(vc_available) + int(foreca_available)
            core_values.append(core_count)
            total_values.append(total)
            if total < 3:
                low_courses.append(name)
        ordered_core = sorted(core_values)
        ordered_total = sorted(total_values)
        med_core = ordered_core[len(ordered_core) // 2]
        med_total = ordered_total[len(ordered_total) // 2]
        ge5 = sum(value >= 5 for value in total_values)
        ge3 = sum(value >= 3 for value in total_values)
        lt3 = 57 - ge3
        print(
            f"{date}   {min(core_values):>2}/{med_core:>2}/{max(core_values):<2} "
            f"{vc_count:>3}/57 {foreca_count:>3}/57 "
            f"{min(total_values):>2}/{med_total:>2}/{max(total_values):<2} "
            f"{ge5:>3}/57 {ge3:>3}/57 {lt3:>3}/57"
        )
        if low_courses:
            low_confidence.append((date, low_courses))
    if low_confidence:
        print("LOW-CONFIDENCE DATES (<3 valid sources):")
        for date, names in low_confidence:
            print(f"- {date}: {len(names)}/57 courses; examples: {', '.join(names[:5])}")
    else:
        print("No course/date has fewer than 3 valid sources.")
    print("16-day eight-source horizon audit: PASS (coverage reported; low-source dates are warnings)")


if __name__ == "__main__":
    main()
