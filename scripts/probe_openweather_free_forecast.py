#!/usr/bin/env python3
"""Read-only-provider probe for OpenWeather's free 5-day / 3-hour forecast API.
No production files or fusion code are touched. API credentials are never logged.
"""
import json, os, sys, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta

COURSES = {
    "礁溪": {"lat": 24.8389, "lon": 121.7389},
    "東方": {"lat": 25.0381, "lon": 121.3614},
    "美麗華": {"lat": 25.0758, "lon": 121.3411},
    "林口": {"lat": 25.0714, "lon": 121.3719},
    "大溪": {"lat": 24.8472, "lon": 121.2811},
}

def request_forecast(name, point, key):
    params = urllib.parse.urlencode({
        "lat": point["lat"], "lon": point["lon"],
        "appid": key, "units": "metric"
    })
    url = "https://api.openweathermap.org/data/2.5/forecast?" + params
    req = urllib.request.Request(url, headers={
        "User-Agent": "Taiwan-Golf-Weather-Free-API-Probe/1.0",
        "Accept": "application/json"
    })
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        # Do not expose the authenticated URL or query string.
        raise RuntimeError("HTTP_" + str(exc.code)) from None
    except urllib.error.URLError as exc:
        raise RuntimeError("NETWORK_ERROR_" + type(exc.reason).__name__) from None

    city = data.get("city") or {}
    offset = city.get("timezone") if isinstance(city.get("timezone"), (int, float)) else 0
    rows = []
    for item in data.get("list", []):
        dt = item.get("dt")
        if not isinstance(dt, (int, float)):
            continue
        local = datetime.fromtimestamp(dt + offset, timezone.utc).strftime("%Y-%m-%dT%H:%M")
        main = item.get("main") or {}
        rain = item.get("rain") or {}
        weather = (item.get("weather") or [{}])[0]
        rows.append({
            "valid_time_local": local,
            "temperature_c": main.get("temp"),
            "feels_like_c": main.get("feels_like"),
            "humidity_pct": main.get("humidity"),
            "precipitation_3h_mm": rain.get("3h"),
            "precipitation_probability_pct": (
                round(item["pop"] * 100, 1)
                if isinstance(item.get("pop"), (int, float)) else None
            ),
            "condition": weather.get("description"),
        })
    return {
        "status": "success",
        "city_name": city.get("name"),
        "timezone_offset_seconds": offset,
        "returned_periods": len(rows),
        "first_valid_time": rows[0]["valid_time_local"] if rows else None,
        "last_valid_time": rows[-1]["valid_time_local"] if rows else None,
        "rows": rows,
    }

def main():
    key = (os.getenv("OPENWEATHER_API", "") or os.getenv("OPENWEATHER_API_KEY", "")).strip()
    if not key:
        raise SystemExit("OPENWEATHER_API secret is missing; no request was made.")
    results = {}
    for name, point in COURSES.items():
        try:
            results[name] = request_forecast(name, point, key)
        except Exception as exc:
            results[name] = {"status": "error", "error": str(exc)}
        print(json.dumps({
            "course": name,
            "status": results[name]["status"],
            "periods": results[name].get("returned_periods", 0),
            "error": results[name].get("error")
        }, ensure_ascii=False))
    summary = {
        "schema_version": 1,
        "provider": "OpenWeather 5-day / 3-hour Forecast API",
        "endpoint": "/data/2.5/forecast",
        "retrieved_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "scope": "Taiwan five-course validation pilot",
        "note": "3-hour precipitation amounts are not hourly totals and are not interpolated.",
        "course_count": len(COURSES),
        "success_count": sum(x["status"] == "success" for x in results.values()),
        "results": results,
    }
    os.makedirs("validation-data/openweather-free-probe", exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = "validation-data/openweather-free-probe/" + stamp + ".json"
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    with open("validation-data/openweather-free-probe/latest.json", "w", encoding="utf-8") as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print("FINAL " + json.dumps({
        "success_count": summary["success_count"],
        "course_count": summary["course_count"],
        "snapshot": path
    }, ensure_ascii=False))
    if summary["success_count"] == 0:
        raise SystemExit(1)

if __name__ == "__main__":
    main()
