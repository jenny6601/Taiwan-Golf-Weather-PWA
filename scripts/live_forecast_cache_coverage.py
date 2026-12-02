#!/usr/bin/env python3
"""Read-only live cache coverage audit for all 57 Taiwan golf courses.

Fetches the published course-cache, visual-crossing-cache and foreca-cache
branches. It never writes to those branches or changes forecast data.
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")
ROOT = "https://raw.githubusercontent.com/jenny6601/Taiwan-Golf-Weather-PWA"
CONFIG = {
    "Open-Meteo": {
        "branch": "course-cache", "max_age_hours": 4,
        "index": "index.json", "kind": "models",
    },
    "Visual Crossing": {
        "branch": "visual-crossing-cache", "max_age_hours": 36,
        "index": "index.json", "kind": "provider",
    },
    "Foreca": {
        "branch": "foreca-cache", "max_age_hours": 36,
        "index": "index.json", "kind": "provider",
    },
}
HOURS = set(range(6, 19))


def parse_dt(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ)
        return dt.astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def fetch_json(url, timeout=45):
    request = urllib.request.Request(url, headers={
        "User-Agent": "Taiwan-Golf-Weather-Live-Cache-Audit/1.0",
        "Accept": "application/json",
        "Cache-Control": "no-cache",
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def numeric(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def hour_of(value):
    try:
        hour = int(str(value)[11:13]) if "T" in str(value) else int(str(value)[:2])
        return hour if hour in HOURS else None
    except (TypeError, ValueError):
        return None


def summarize_cache(index, course_payloads, source_name, today, generated_at, max_age_hours):
    course_map = index.get("courses") or {}
    if len(course_map) != 57:
        raise ValueError(f"{source_name}: expected 57 courses in index, got {len(course_map)}")
    if source_name == "Open-Meteo":
        sources = list(index.get("model_names") or [])
    else:
        sources = [source_name]

    age_hours = None
    stamp = parse_dt(generated_at)
    if stamp:
        age_hours = round((datetime.now(timezone.utc) - stamp).total_seconds() / 3600, 2)
    fresh = age_hours is not None and -1 <= age_hours <= max_age_hours

    rows = []
    for source in sources:
        for lead in range(1, 17):
            valid_date = (today + timedelta(days=lead)).isoformat()
            course_count = 0
            numeric_hours = 0
            missing_courses = []
            missing_hours = []
            for course_name, payload in course_payloads.items():
                if not isinstance(payload, dict):
                    missing_courses.append(course_name)
                    continue
                if source_name == "Open-Meteo":
                    entry = (payload.get("courses") or {}).get(course_name, {})
                    day = (entry.get("dates") or {}).get(valid_date, {})
                    raw_rows = (day.get("modelRows") or {}).get(source, [])
                    found = {
                        hour_of(row.get("time"))
                        for row in raw_rows
                        if row.get("available") and numeric(row.get("temp"))
                    }
                else:
                    entry = (payload.get("courses") or {}).get(course_name, {})
                    day = entry.get(valid_date, {})
                    provider = (day.get("providers") or {}).get(source, {})
                    raw_rows = provider.get("hourly", []) if provider.get("status") == "ok" else []
                    temp_field = "temperature_2m"
                    found = {
                        hour_of(row.get("time"))
                        for row in raw_rows
                        if numeric(row.get(temp_field))
                    }
                found.discard(None)
                course_count += int(bool(found))
                numeric_hours += len(found)
                for hour in sorted(HOURS - found):
                    if len(missing_hours) < 30:
                        missing_hours.append({"course": course_name, "hour": f"{hour:02d}:00"})
                if not found and len(missing_courses) < 57:
                    missing_courses.append(course_name)
            expected = 57 * len(HOURS)
            rows.append({
                "source": source,
                "lead_day": lead,
                "valid_date": valid_date,
                "courses_with_temperature": course_count,
                "expected_courses": 57,
                "numeric_temperature_hours": numeric_hours,
                "expected_temperature_hours": expected,
                "hour_coverage_pct": round(100 * numeric_hours / expected, 1),
                "course_coverage_pct": round(100 * course_count / 57, 1),
                "missing_courses": missing_courses,
                "missing_course_hours_sample": missing_hours,
                "cache_generated_at": generated_at,
                "cache_age_hours": age_hours,
                "cache_fresh": fresh,
            })
    return rows


def audit_live_caches(today=None, fetcher=fetch_json):
    today = today or datetime.now(TZ).date()
    results = {}
    errors = []
    for source_name, cfg in CONFIG.items():
        base = f"{ROOT}/{cfg['branch']}"
        try:
            index = fetcher(f"{base}/index.json")
            generated_at = index.get("generated_at")
            entries = index.get("courses") or {}
            payloads = {}
            def load_one(item):
                course_name, relative = item
                return course_name, fetcher(f"{base}/{relative}")
            with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
                futures = [pool.submit(load_one, item) for item in entries.items()]
                for future in concurrent.futures.as_completed(futures):
                    try:
                        name, payload = future.result()
                        payloads[name] = payload
                    except Exception as exc:
                        errors.append(f"{source_name}: {exc}")
            # A failed course fetch is represented as missing rather than silently omitted.
            for name in entries:
                payloads.setdefault(name, None)
            results[source_name] = {
                "branch": cfg["branch"],
                "generated_at": generated_at,
                "course_index_count": len(entries),
                "course_files_loaded": sum(value is not None for value in payloads.values()),
                "cache_age_limit_hours": cfg["max_age_hours"],
                "coverage": summarize_cache(
                    index, payloads, source_name, today, generated_at, cfg["max_age_hours"]
                ),
            }
        except Exception as exc:
            errors.append(f"{source_name} index: {exc}")
            results[source_name] = {"branch": cfg["branch"], "error": str(exc), "coverage": []}
    return {
        "schema_version": 1,
        "generated_at": datetime.now(TZ).isoformat(),
        "today_taiwan": today.isoformat(),
        "forecast_hours": "06:00-18:00 Asia/Taipei",
        "scope": "read-only current live-cache coverage for 57 golf courses",
        "sources": results,
        "errors": errors,
        "interpretation": "This is current cache availability, not forecast accuracy. Accuracy requires matching archived forecast vintages to qualifying CWA observations.",
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="live-forecast-cache-coverage.json")
    args = parser.parse_args()
    report = audit_live_caches()
    with open(args.output, "w", encoding="utf-8") as stream:
        json.dump(report, stream, ensure_ascii=False, indent=2)
    summary = {}
    for source, item in report["sources"].items():
        rows = item.get("coverage", [])
        summary[source] = {
            "cache_generated_at": item.get("generated_at"),
            "course_files_loaded": item.get("course_files_loaded"),
            "D1_courses": next((r["courses_with_temperature"] for r in rows if r["lead_day"] == 1), 0),
            "D16_courses": next((r["courses_with_temperature"] for r in rows if r["lead_day"] == 16), 0),
        }
    print(json.dumps({"output": args.output, "summary": summary, "errors": report["errors"]}, ensure_ascii=False))
    if report["errors"]:
        raise SystemExit(f"Live cache audit had {len(report['errors'])} fetch/validation errors; see report.")


if __name__ == "__main__":
    main()
