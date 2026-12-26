#!/usr/bin/env python3
"""Low-cost, read-only WWO and Xweather API probe for one pilot course.

Credentials are read only from GitHub Actions environment variables and are
never printed, serialized, or included in error messages. The script makes
exactly one forecast request per configured provider.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")
TIMEOUT_SECONDS = 25
TARGET_COURSE = "礁溪"


def now_taipei() -> datetime:
    return datetime.now(TZ)


def safe_error(exc: Exception) -> dict:
    if isinstance(exc, urllib.error.HTTPError):
        code = int(exc.code)
        if code == 401:
            kind = "http_401_authentication"
        elif code == 403:
            kind = "http_403_authorization_or_namespace"
        elif code == 429:
            kind = "http_429_rate_or_quota_limit"
        elif code >= 500:
            kind = "http_5xx_provider_error"
        else:
            kind = f"http_{code}"
        return {"status": "failed", "error_type": kind, "http_status": code}
    if isinstance(exc, TimeoutError) or isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, TimeoutError):
        return {"status": "failed", "error_type": "timeout"}
    if isinstance(exc, urllib.error.URLError):
        return {"status": "failed", "error_type": "network_or_tls_error"}
    if isinstance(exc, json.JSONDecodeError):
        return {"status": "failed", "error_type": "invalid_json"}
    return {"status": "failed", "error_type": type(exc).__name__}


def get_json(url: str) -> tuple[dict, int]:
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json", "User-Agent": "Taiwan-Golf-Weather-PWA-provider-probe/1.0"},
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as response:
        status = int(response.status)
        payload = json.loads(response.read().decode("utf-8"))
    return payload, status


def non_null_counts(rows: list[dict]) -> dict:
    fields = ("temp_c", "feels_like_c", "rain_probability_pct", "precip_mm", "humidity_pct", "weather")
    return {field: sum(row.get(field) is not None for row in rows) for field in fields}


def course_coordinates(index_path: Path, course_name: str) -> tuple[float, float]:
    index = json.loads(index_path.read_text(encoding="utf-8"))
    rel = index.get("courses", {}).get(course_name)
    if not rel:
        raise ValueError("pilot_course_not_in_cache_index")
    course_path = index_path.parent / rel
    course = json.loads(course_path.read_text(encoding="utf-8"))
    record = course.get("courses", {}).get(course_name, {})
    lat, lon = record.get("lat"), record.get("lon")
    if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
        raise ValueError("pilot_course_coordinates_missing")
    return float(lat), float(lon)


def wwo_probe(api_key: str, lat: float, lon: float, target: date) -> dict:
    params = urllib.parse.urlencode({
        "key": api_key,
        "q": f"{lat:.5f},{lon:.5f}",
        "num_of_days": max(1, min(14, (target - now_taipei().date()).days + 1)),
        "tp": 1,
        "fx": "yes",
        "cc": "no",
        "format": "json",
    })
    url = "https://api.worldweatheronline.com/premium/v1/weather.ashx?" + params
    payload, http_status = get_json(url)
    data = payload.get("data") or {}
    if data.get("error"):
        # Do not include provider error text; it may echo request details.
        return {"status": "failed", "error_type": "provider_api_error", "http_status": http_status}
    rows = []
    for day in data.get("weather") or []:
        if day.get("date") != target.isoformat():
            continue
        for item in day.get("hourly") or []:
            try:
                hour = int(str(item.get("time", "")).zfill(4)) // 100
            except (TypeError, ValueError):
                continue
            if 6 <= hour <= 18:
                rows.append({
                    "time": f"{hour:02d}:00",
                    "temp_c": number_or_none(item.get("tempC")),
                    "feels_like_c": number_or_none(item.get("FeelsLikeC")),
                    "rain_probability_pct": number_or_none(item.get("chanceofrain")),
                    "precip_mm": number_or_none(item.get("precipMM")),
                    "humidity_pct": number_or_none(item.get("humidity")),
                    "weather": first_desc(item.get("weatherDesc")),
                })
    return summarize_provider("WWO", http_status, rows, target.isoformat())


def xweather_probe(client_id: str, client_secret: str, lat: float, lon: float, target: date) -> dict:
    params = urllib.parse.urlencode({
        "client_id": client_id,
        "client_secret": client_secret,
        "filter": "1hr",
        "from": f"{target.isoformat()}T06:00:00+08:00",
        "to": f"{target.isoformat()}T18:00:00+08:00",
        "plimit": 25,
        "pskip": 0,
        "limit": 1,
    })
    location = urllib.parse.quote(f"{lat:.5f},{lon:.5f}", safe=",")
    url = f"https://data.api.xweather.com/forecasts/{location}?{params}"
    payload, http_status = get_json(url)
    if payload.get("success") is False or payload.get("error"):
        err = payload.get("error")
        code = err.get("code") if isinstance(err, dict) else None
        kind = "provider_api_error"
        if code in (401, 403):
            kind = "provider_auth_or_namespace_error"
        elif code == 429:
            kind = "provider_rate_or_quota_error"
        return {"status": "failed", "error_type": kind, "http_status": http_status}
    response = payload.get("response") or []
    if not response:
        return {"status": "failed", "error_type": "empty_response", "http_status": http_status}
    periods = response[0].get("periods") or []
    # Safe diagnostics: expose only timestamp field types/examples and period bounds,
    # never the provider payload or credentials.
    time_samples = []
    for item in periods[:3] + periods[-3:]:
        time_samples.append({
            "dateTimeISO": str(item.get("dateTimeISO"))[:40] if item.get("dateTimeISO") is not None else None,
            "dateTimeISO_type": type(item.get("dateTimeISO")).__name__ if item.get("dateTimeISO") is not None else None,
            "validTime": str(item.get("validTime"))[:40] if item.get("validTime") is not None else None,
            "validTime_type": type(item.get("validTime")).__name__ if item.get("validTime") is not None else None,
            "timestamp_type": type(item.get("timestamp")).__name__ if item.get("timestamp") is not None else None,
        })
    rows = []
    for item in periods:
        raw_time = item.get("dateTimeISO") or item.get("validTime") or item.get("timestamp")
        if not raw_time:
            continue
        try:
            dt = datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=TZ)
            dt = dt.astimezone(TZ)
        except ValueError:
            continue
        if dt.date() == target and 6 <= dt.hour <= 18:
            rows.append({
                "time": dt.strftime("%H:%M"),
                "temp_c": number_or_none(item.get("tempC")),
                "feels_like_c": number_or_none(item.get("feelslikeC")),
                "rain_probability_pct": number_or_none(item.get("pop")),
                "precip_mm": number_or_none(item.get("precipMM")),
                "humidity_pct": number_or_none(item.get("humidity")),
                "weather": item.get("weather") or item.get("weatherPrimary"),
            })
    result = summarize_provider("Xweather", http_status, rows, target.isoformat())
    result["period_count"] = len(periods)
    result["response_count"] = len(response)
    result["response_interval"] = response[0].get("interval")
    result["response_timezone"] = (response[0].get("loc") or {}).get("timezone")
    result["period_first_time"] = str(periods[0].get("dateTimeISO") or periods[0].get("validTime"))[:40] if periods else None
    result["period_last_time"] = str(periods[-1].get("dateTimeISO") or periods[-1].get("validTime"))[:40] if periods else None
    result["period_time_samples"] = time_samples
    return result


def number_or_none(value):
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def first_desc(value):
    if isinstance(value, list) and value:
        item = value[0]
        if isinstance(item, dict):
            return item.get("value")
    if isinstance(value, str):
        return value
    return None


def summarize_provider(name: str, http_status: int, rows: list[dict], target_date: str) -> dict:
    # Keep one row per local valid hour; never fill missing hours or NULL values.
    by_time = {row["time"]: row for row in rows}
    rows = [by_time[key] for key in sorted(by_time)]
    expected = [f"{hour:02d}:00" for hour in range(6, 19)]
    covered = sum(hour in by_time for hour in expected)
    counts = non_null_counts(rows)
    return {
        "status": "success" if http_status == 200 and covered > 0 else "failed",
        "error_type": None if covered > 0 else "no_target_daylight_hours",
        "http_status": http_status,
        "target_date_taipei": target_date,
        "daylight_hours_expected": 13,
        "daylight_hours_returned": covered,
        "complete_13_hours": covered == 13,
        "field_non_null_counts": counts,
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--index", required=True, type=Path)
    parser.add_argument("--course", default=TARGET_COURSE)
    parser.add_argument("--target-date", type=date.fromisoformat, required=True, help="Forecast valid date in Asia/Taipei, YYYY-MM-DD")
    parser.add_argument("--output", default="wwo-xweather-probe.json", type=Path)
    args = parser.parse_args()

    report = {
        "probe_type": "single_course_single_request_per_provider",
        "checked_at_taipei": now_taipei().isoformat(),
        "course": args.course,
        "timezone": "Asia/Taipei",
        "target_date_taipei": args.target_date.isoformat(),
        "providers": {},
        "security": {
            "credential_values_logged": False,
            "raw_provider_payloads_saved": False,
            "production_cache_written": False,
        },
    }
    target = args.target_date
    days_ahead = (target - now_taipei().date()).days
    if days_ahead < 0 or days_ahead > 13:
        report["fatal_error"] = {"status": "failed", "error_type": "target_date_outside_supported_14_day_window"}
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2
    try:
        lat, lon = course_coordinates(args.index, args.course)
        report["coordinates"] = {"lat": lat, "lon": lon}
    except Exception as exc:
        report["fatal_error"] = safe_error(exc)
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 2

    wwo_key = os.getenv("WORLD_WEATHER_ONLINE_API_KEY", "").strip()
    if not wwo_key:
        report["providers"]["WWO"] = {"status": "not_configured", "error_type": "secret_missing"}
    else:
        try:
            report["providers"]["WWO"] = wwo_probe(wwo_key, lat, lon, target)
        except Exception as exc:
            report["providers"]["WWO"] = safe_error(exc)

    x_id = os.getenv("XWEATHER_CLIENT_ID", "").strip()
    x_secret = os.getenv("XWEATHER_CLIENT_SECRET", "").strip()
    if not x_id or not x_secret:
        report["providers"]["Xweather"] = {"status": "not_configured", "error_type": "secret_missing"}
    else:
        try:
            report["providers"]["Xweather"] = xweather_probe(x_id, x_secret, lat, lon, target)
        except Exception as exc:
            report["providers"]["Xweather"] = safe_error(exc)

    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    statuses = [report["providers"][p]["status"] for p in ("WWO", "Xweather")]
    return 0 if all(s == "success" for s in statuses) else 1


if __name__ == "__main__":
    sys.exit(main())
