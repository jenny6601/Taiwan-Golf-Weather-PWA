#!/usr/bin/env python3
"""Capture immutable hourly forecast snapshots from Xweather and World Weather Online.

The live verification job is intentionally limited to Jiaoxi golf course.
It stores only remaining hourly 06:00-18:00 Asia/Taipei forecast periods and
never logs secrets or authenticated request URLs.
"""
from __future__ import annotations

import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")
# First live verification is intentionally restricted to Jiaoxi only.
COURSES = {
    "礁溪": "9f35112bceaa34e7",
}
CACHE_BASE = "https://raw.githubusercontent.com/jenny6601/Taiwan-Golf-Weather-PWA/course-cache/courses/"
XW_BASE = "https://data.api.xweather.com/forecasts/"
WWO_URL = "https://api.worldweatheronline.com/premium/v1/weather.ashx"
XW_CLIENT_ID = os.getenv("XWEATHER_CLIENT_ID", "").strip()
XW_CLIENT_SECRET = os.getenv("XWEATHER_CLIENT_SECRET", "").strip()
WWO_API_KEY = os.getenv("WORLD_WEATHER_ONLINE_API_KEY", "").strip()
OUT = Path(sys.argv[2] if len(sys.argv) > 2 else "/tmp/provider-hourly-snapshot.json")


def expected_remaining_hours(target: date, fetched_at: datetime):
    first_hour = 6
    if target == fetched_at.astimezone(TZ).date():
        local_now = fetched_at.astimezone(TZ)
        first_hour = max(6, local_now.hour + (1 if local_now.minute or local_now.second else 0))
    return [f"{hour:02d}:00" for hour in range(first_hour, 19)]


def number(value):
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def get_json(url: str, timeout: int = 45) -> dict:
    request = urllib.request.Request(url, headers={
        "User-Agent": "Taiwan-Golf-Weather-Provider-Snapshot/1.0",
        "Accept": "application/json",
        "Cache-Control": "no-cache",
    })
    last_error = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
                if not isinstance(payload, dict):
                    raise RuntimeError("Provider returned a non-object JSON response")
                return payload
        except urllib.error.HTTPError as exc:
            # Never include the authenticated URL or request headers in logs.
            last_error = RuntimeError(f"HTTP {exc.code}")
            if exc.code not in (408, 425, 429, 500, 502, 503, 504):
                break
        except Exception as exc:
            last_error = RuntimeError(type(exc).__name__ + ": " + str(exc)[:180])
        if attempt < 2:
            time.sleep(2 ** attempt)
    raise RuntimeError(str(last_error or "request failed"))


def load_courses():
    result = {}
    for name, course_id in COURSES.items():
        payload = get_json(CACHE_BASE + course_id + ".json")
        entry = payload.get("courses", {}).get(name)
        if not isinstance(entry, dict):
            raise RuntimeError(f"Course cache entry missing: {name}")
        lat, lon = number(entry.get("lat")), number(entry.get("lon"))
        if lat is None or lon is None:
            raise RuntimeError(f"Course coordinates missing: {name}")
        result[name] = {"course_id": course_id, "latitude": lat, "longitude": lon}
    return result


def xweather_course(name: str, course: dict, target: date, fetched_at: datetime):
    location = f"{course['latitude']:.5f},{course['longitude']:.5f}"
    fields = ",".join([
        "loc", "place", "interval", "profile.tz",
        "periods.dateTimeISO", "periods.tempC", "periods.feelslikeC",
        "periods.pop", "periods.precipMM", "periods.humidity",
        "periods.snowCM", "periods.weatherPrimary", "periods.weather",
    ])
    params = urllib.parse.urlencode({
        "client_id": XW_CLIENT_ID,
        "client_secret": XW_CLIENT_SECRET,
        "filter": "1hr",
        "limit": "48",
        "fields": fields,
    })
    url = XW_BASE + urllib.parse.quote(location, safe=",") + "?" + params
    payload = get_json(url)
    if payload.get("success") is False:
        raise RuntimeError("Xweather API reported unsuccessful response")
    responses = payload.get("response") or []
    if not responses:
        raise RuntimeError("Xweather returned no forecast response")
    doc = responses[0]
    periods = doc.get("periods") or []
    rows = []
    for period in periods:
        raw_time = period.get("dateTimeISO") or period.get("validTime")
        if not raw_time:
            continue
        try:
            valid = datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
            if valid.tzinfo is None:
                valid = valid.replace(tzinfo=TZ)
            local = valid.astimezone(TZ)
        except ValueError:
            continue
        if local.date() != target or not 6 <= local.hour <= 18 or local.minute != 0:
            continue
        if local <= fetched_at:
            continue
        rows.append({
            "valid_time": local.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "lead_minutes": int((local - fetched_at).total_seconds() // 60),
            "temperature_c": number(period.get("tempC")),
            "feels_like_c": number(period.get("feelslikeC")),
            "rain_probability_pct": number(period.get("pop")),
            "precipitation_mm": number(period.get("precipMM")),
            "humidity_pct": number(period.get("humidity")),
            "snow_cm": number(period.get("snowCM")),
            "weather": period.get("weatherPrimary") or period.get("weather"),
        })
    rows.sort(key=lambda row: row["valid_time"])
    return {
        "status": "ok" if len(rows) == len(expected_remaining_hours(target, fetched_at)) else "partial",
        "interval": doc.get("interval"),
        "provider_timezone": (doc.get("profile") or {}).get("tz"),
        "hourly_count": len(rows),
        "expected_hourly_count": len(expected_remaining_hours(target, fetched_at)),
        "hourly": rows,
    }


def wwo_course(name: str, course: dict, target: date, fetched_at: datetime):
    params = urllib.parse.urlencode({
        "key": WWO_API_KEY,
        "q": f"{course['latitude']:.5f},{course['longitude']:.5f}",
        "num_of_days": "1",
        "date": target.isoformat(),
        "tp": "1",
        "format": "json",
        "lang": "zh_tw",
    })
    payload = get_json(WWO_URL + "?" + params)
    data = payload.get("data") or {}
    if data.get("error"):
        raise RuntimeError("WWO API returned an error")
    days = data.get("weather") or []
    day_doc = next((item for item in days if item.get("date") == target.isoformat()), None)
    if not day_doc:
        raise RuntimeError("WWO did not return the requested local date")
    rows = []
    for period in day_doc.get("hourly") or []:
        try:
            hour_value = int(str(period.get("time", "")).strip() or "-1")
        except ValueError:
            continue
        if hour_value == 0:
            hour = 0
        else:
            hour = hour_value // 100
        if not 6 <= hour <= 18 or hour_value % 100 != 0:
            continue
        valid = datetime.combine(target, datetime.min.time(), TZ).replace(hour=hour)
        if valid <= fetched_at:
            continue
        description = period.get("weatherDesc")
        if isinstance(description, list):
            description = (description[0] or {}).get("value") if description else None
        elif isinstance(description, dict):
            description = description.get("value")
        rows.append({
            "valid_time": valid.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "lead_minutes": int((valid - fetched_at).total_seconds() // 60),
            "temperature_c": number(period.get("tempC")),
            "feels_like_c": number(period.get("FeelsLikeC")),
            "rain_probability_pct": number(period.get("chanceofrain")),
            "precipitation_mm": number(period.get("precipMM")),
            "humidity_pct": number(period.get("humidity")),
            "snow_probability_pct": number(period.get("chanceofsnow")),
            "weather": description,
        })
    rows.sort(key=lambda row: row["valid_time"])
    return {
        "status": "ok" if len(rows) == len(expected_remaining_hours(target, fetched_at)) else "partial",
        "interval": "1hr" if len(rows) > 1 else "unknown",
        "provider_timezone": "Asia/Taipei",
        "hourly_count": len(rows),
        "expected_hourly_count": len(expected_remaining_hours(target, fetched_at)),
        "hourly": rows,
    }


def run_provider(provider: str, fetcher, courses: dict, target: date, fetched_at: datetime, expected_count: int, configured: bool):
    result = {"status": "ok", "courses": {}, "errors": []}
    if not configured:
        return {"status": "not_configured", "courses": {}, "errors": [
            f"Required GitHub Actions secret missing for {provider}"
        ]}
    for name, course in courses.items():
        try:
            course_fetched_at = datetime.now(TZ)
            item = fetcher(name, course, target, course_fetched_at)
            item["course_id"] = course["course_id"]
            item["snapshot_at"] = course_fetched_at.isoformat()
            result["courses"][name] = item
            item["expected_hourly_count"] = expected_count
            print(f"{provider} {name}: {item['hourly_count']}/{expected_count} remaining hourly periods ({item['status']})")
        except Exception as exc:
            message = str(exc)[:240]
            result["errors"].append({"course": name, "error": message})
            result["courses"][name] = {
                "status": "error", "course_id": course["course_id"],
                "hourly_count": 0, "expected_hourly_count": expected_count, "hourly": [],
                "error": message,
            }
            print(f"{provider} {name}: ERROR {message}", file=sys.stderr)
    counts = [v.get("hourly_count", 0) for v in result["courses"].values()]
    if len(result["courses"]) != len(courses) or any(c != expected_count for c in counts):
        result["status"] = "partial"
    return result


def main():
    target_raw = os.getenv("TARGET_DATE", "").strip()
    if not target_raw and len(sys.argv) > 1 and sys.argv[1].strip():
        target_raw = sys.argv[1].strip()
    if target_raw:
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", target_raw):
            raise SystemExit("TARGET_DATE must use YYYY-MM-DD.")
        target = date.fromisoformat(target_raw)
    else:
        target = datetime.now(TZ).date()

    fetched_at = datetime.now(TZ)
    courses = load_courses()
    first_hour = 6
    if target == fetched_at.date():
        first_hour = max(6, fetched_at.hour + (1 if fetched_at.minute or fetched_at.second else 0))
    expected_hours = expected_remaining_hours(target, fetched_at)
    report = {
        "schema_version": 1,
        "kind": "provider_hourly_forecast_snapshot",
        "target_date": target.isoformat(),
        "fetched_at": fetched_at.isoformat(),
        "timezone": "Asia/Taipei",
        "scope": "jiaoxi-single-course-live-verification",
        "expected_courses": list(COURSES),
        "expected_hours": expected_hours,
        "sources": {},
    }
    report["sources"]["Xweather"] = run_provider(
        "Xweather", xweather_course, courses, target, fetched_at, len(expected_hours),
        bool(XW_CLIENT_ID and XW_CLIENT_SECRET),
    )
    report["sources"]["WorldWeatherOnline"] = run_provider(
        "WorldWeatherOnline", wwo_course, courses, target, fetched_at, len(expected_hours),
        bool(WWO_API_KEY),
    )

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(report, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    summary = {
        "target_date": report["target_date"],
        "fetched_at": report["fetched_at"],
        "courses": len(courses),
        "sources": {
            name: {
                "status": source["status"],
                "successful_courses": sum(1 for item in source["courses"].values() if item.get("status") == "ok"),
                "hourly_periods": sum(item.get("hourly_count", 0) for item in source["courses"].values()),
                "errors": source["errors"],
            }
            for name, source in report["sources"].items()
        },
        "output": str(OUT),
    }
    print(json.dumps(summary, ensure_ascii=False))
    if any(source["status"] == "not_configured" for source in report["sources"].values()):
        raise SystemExit("One or more provider credentials are missing.")
    if any(source["status"] != "ok" for source in report["sources"].values()):
        raise SystemExit("Snapshot captured with gaps; inspect the artifact before using it for verification.")


if __name__ == "__main__":
    main()
