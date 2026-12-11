#!/usr/bin/env python3
"""Read-only Open-Meteo Ensemble API schema/coverage diagnostic for Jiaoxi."""
from __future__ import annotations

import json
import re
import sys
from datetime import datetime
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")
LAT, LON = 24.8389, 121.7389
MODELS = [
    ("DWD ICON EPS", "icon_seamless", 7),
    ("ECMWF IFS ENS", "ecmwf_ifs025", 15),
    ("NOAA GFS ENS", "gfs_seamless", 10),
]
MEMBER_RE = re.compile(r"^precipitation_member\d+$", re.I)


def fetch(label: str, model: str, forecast_days: int) -> dict:
    params = urlencode({
        "latitude": LAT,
        "longitude": LON,
        "hourly": "precipitation",
        "models": model,
        "timezone": "Asia/Taipei",
        "forecast_days": forecast_days,
        "temporal_resolution": "native",
    })
    url = "https://ensemble-api.open-meteo.com/v1/ensemble?" + params
    req = Request(url, headers={
        "User-Agent": "Taiwan-Golf-Weather-Ensemble-Diagnostic/1.0",
        "Accept": "application/json",
        "Cache-Control": "no-cache",
    })
    with urlopen(req, timeout=45) as response:
        payload = json.loads(response.read().decode("utf-8"))
    hourly = payload.get("hourly") or {}
    times = hourly.get("time") or []
    member_keys = sorted(k for k in hourly if MEMBER_RE.fullmatch(k))
    precipitation_present = "precipitation" in hourly
    today = datetime.now(TZ).date().isoformat()
    now = datetime.now(TZ)
    native_today_times = [
        str(t) for t in times
        if str(t).startswith(today + "T")
        and 6 <= int(str(t)[11:13]) <= 18
    ]
    native_steps_minutes = [
        int((datetime.fromisoformat(native_today_times[i + 1]) -
             datetime.fromisoformat(native_today_times[i])).total_seconds() / 60)
        for i in range(len(native_today_times) - 1)
    ]
    target = [
        (i, t) for i, t in enumerate(times)
        if str(t).startswith(today + "T")
        and 6 <= int(str(t)[11:13]) <= 18
        and (int(str(t)[11:13]) * 60 >= now.hour * 60 + now.minute)
    ]
    per_hour = []
    for i, stamp in target:
        valid = sum(
            i < len(hourly.get(k, []))
            and hourly[k][i] is not None
            and isinstance(hourly[k][i], (int, float))
            for k in member_keys
        )
        values = [
            float(hourly[k][i])
            for k in member_keys
            if i < len(hourly.get(k, []))
            and hourly[k][i] is not None
            and isinstance(hourly[k][i], (int, float))
        ]
        per_hour.append({
            "time": stamp[11:16],
            "valid_member_values": valid,
            "rain_probability_pct": round(
                sum(value > 0.1 for value in values) / len(values) * 100, 1
            ) if values else None,
            "precipitation_member_mean_mm": round(
                sum(values) / len(values), 3
            ) if values else None,
        })
    return {
        "label": label,
        "requested_model_id": model,
        "requested_forecast_days": forecast_days,
        "api_status": "success",
        "timezone": payload.get("timezone"),
        "temporal_resolution_requested": "native",
        "time_count": len(times),
        "native_today_06_18_timestamps": native_today_times,
        "native_step_minutes": native_steps_minutes,
        "hourly_keys": sorted(k for k in hourly if k != "time"),
        "precipitation_control_series_present": precipitation_present,
        "precipitation_member_key_count": len(member_keys),
        "precipitation_member_keys": member_keys,
        "today_local_date": today,
        "today_remaining_06_18_hours": per_hour,
        "target_hour_count": len(target),
        "member_coverage_complete": bool(target) and all(
            row["valid_member_values"] >= 10 for row in per_hour
        ),
        "rain_probability_method": "fraction of valid ensemble members with precipitation > 0.1 mm per native accumulation interval",
    }


def main() -> None:
    report = {
        "diagnostic": "Open-Meteo Ensemble API raw response inspection",
        "captured_at": datetime.now(TZ).isoformat(),
        "course": "礁溪",
        "coordinates": {"latitude": LAT, "longitude": LON},
        "read_only": True,
        "results": [],
    }
    for label, model, forecast_days in MODELS:
        try:
            report["results"].append(fetch(label, model, forecast_days))
        except Exception as exc:
            report["results"].append({
                "label": label,
                "requested_model_id": model,
                "requested_forecast_days": forecast_days,
                "api_status": "failed",
                "error": f"{type(exc).__name__}: {exc}",
            })
    with open("ensemble-api-diagnostic.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not any(x.get("api_status") == "success" for x in report["results"]):
        sys.exit("All ensemble API diagnostic requests failed")


if __name__ == "__main__":
    main()
