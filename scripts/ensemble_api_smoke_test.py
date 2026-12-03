#!/usr/bin/env python3
"""Live smoke test for the three ensemble precipitation APIs used by the PWA."""
from __future__ import annotations
import json
import urllib.parse
import urllib.request

COURSES = {
    "礁溪": (24.8389, 121.7389),
    "台北": (25.0489, 121.2825),
}
MODELS = {
    "ECMWF IFS ENS": "ecmwf_ifs025_ensemble",
    "NOAA GFS ENS": "ncep_gefs_seamless",
    "DWD ICON EPS": "icon_seamless_eps",
}

def fetch(lat: float, lon: float, model: str) -> dict:
    params = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon, "hourly": "precipitation",
        "models": model, "timezone": "Asia/Taipei", "forecast_days": 3,
    })
    url = "https://ensemble-api.open-meteo.com/v1/ensemble?" + params
    request = urllib.request.Request(url, headers={"User-Agent": "Taiwan-Golf-Weather-PWA-ensemble-smoke/1.0"})
    with urllib.request.urlopen(request, timeout=25) as response:
        if response.status != 200:
            raise RuntimeError(f"HTTP {response.status}")
        return json.loads(response.read().decode("utf-8"))

def main() -> None:
    checks = 0
    for course, (lat, lon) in COURSES.items():
        for label, model in MODELS.items():
            payload = fetch(lat, lon, model)
            hourly = payload.get("hourly") or {}
            times = hourly.get("time") or []
            members = [key for key in hourly if key.lower().startswith("precipitation_member")]
            if not times:
                raise SystemExit(f"FAIL {course} / {label}: hourly.time missing")
            if len(members) < 10:
                raise SystemExit(f"FAIL {course} / {label}: only {len(members)} precipitation members; expected >=10")
            usable = sum(
                1 for key in members
                for value in hourly.get(key, [])
                if value is not None
            )
            if usable == 0:
                raise SystemExit(f"FAIL {course} / {label}: all member precipitation values are null")
            print(f"PASS {course} | {label} | {len(times)} hourly timestamps | {len(members)} members")
            checks += 1
    print(f"ENSEMBLE API SMOKE TEST: PASS ({checks}/{len(COURSES)*len(MODELS)} course-model checks)")

if __name__ == "__main__":
    main()
