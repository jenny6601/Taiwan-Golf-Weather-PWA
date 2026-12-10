#!/usr/bin/env python3
"""Isolated five-course WeatherAPI hourly completeness and provider comparison pilot.

Reads course coordinates and PWA/VC/Foreca caches from their existing public
cache branches. WeatherAPI credentials are accepted only from WEATHERAPI_KEY.
No PWA cache, UI, or production files are modified.
"""
from __future__ import annotations
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")
REPO = "https://raw.githubusercontent.com/jenny6601/Taiwan-Golf-Weather-PWA"
COURSES = {
    "礁溪": "9f35112bceaa34e7",
    "東方": "07d249bc77494442",
    "美麗華": "54a4a424eb9351c2",
    "林口": "9194898a8728899b",
    "大溪": "08fb9cffedd9df7d",
}
HOURS = [f"{h:02d}:00" for h in range(6, 19)]
API_KEY = os.getenv("WEATHERAPI_KEY", "").strip()
OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/weatherapi-five-course-hourly.json"


def get_json(url: str, timeout: int = 30) -> dict:
    req = urllib.request.Request(url, headers={
        "User-Agent": "Taiwan-Golf-Weather-PWA-WeatherAPI-Pilot/1.0",
        "Accept": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"http_{exc.code}") from None
    except Exception as exc:
        # Never include exception text: authenticated request URLs must stay private.
        raise RuntimeError(type(exc).__name__) from None


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def load_course(branch: str, course_id: str, name: str) -> tuple[dict, dict]:
    url = f"{REPO}/{branch}/courses/{course_id}.json"
    doc = get_json(url)
    entry = (doc.get("courses") or {}).get(name)
    if not isinstance(entry, dict):
        raise RuntimeError(f"{branch}_course_entry_missing")
    return doc, entry


def weatherapi_hourly(lat: float, lon: float, target_date: str) -> tuple[dict, dict]:
    params = urllib.parse.urlencode({
        "key": API_KEY, "q": f"{lat:.5f},{lon:.5f}", "days": "3",
        "aqi": "no", "alerts": "no",
    })
    doc = get_json("https://api.weatherapi.com/v1/forecast.json?" + params)
    location = doc.get("location") or {}
    days = (doc.get("forecast") or {}).get("forecastday") or []
    day = next((d for d in days if d.get("date") == target_date), None)
    if not day:
        raise RuntimeError("target_date_missing")
    rows = {}
    for row in day.get("hour") or []:
        stamp = row.get("time", "")
        clock = stamp[-5:] if len(stamp) >= 16 else ""
        if clock in HOURS:
            condition = row.get("condition") or {}
            rows[clock] = {
                "temperature_c": number(row.get("temp_c")),
                "precipitation_probability_pct": number(row.get("chance_of_rain")),
                "precipitation_mm": number(row.get("precip_mm")),
                "condition": condition.get("text"),
            }
    meta = {
        "location_name": location.get("name"),
        "timezone": location.get("tz_id"),
        "localtime": location.get("localtime"),
        "last_updated_epoch": (doc.get("current") or {}).get("last_updated_epoch"),
        "forecast_date": target_date,
    }
    return rows, meta


def extract_cache_provider(entry: dict, date: str, provider: str) -> dict:
    day = (entry.get("dates") or {}).get(date) or entry.get(date) or {}
    block = ((day.get("providers") or {}).get(provider) or {})
    if block.get("status") != "ok":
        return {}
    out = {}
    for row in block.get("hourly") or []:
        stamp = row.get("time", "")
        clock = stamp[-5:] if len(stamp) >= 16 else ""
        if clock in HOURS:
            out[clock] = {
                "temperature_c": number(row.get("temperature_2m")),
                "precipitation_probability_pct": number(row.get("precipitation_probability")),
                "precipitation_mm": number(row.get("precipitation")),
                "condition": row.get("conditions"),
            }
    return out


def extract_pwa(entry: dict, date: str) -> dict:
    day = (entry.get("dates") or {}).get(date) or {}
    models = (day.get("modelRows") or {})
    out = {}
    for model, rows in models.items():
        by_hour = {}
        for row in rows or []:
            clock = row.get("time")
            if clock in HOURS and row.get("available"):
                by_hour[clock] = {
                    "temperature_c": number(row.get("temp")),
                    "precipitation_probability_pct": number(row.get("rain")),
                    "precipitation_mm": number(row.get("mm")),
                    "condition_code": row.get("code"),
                }
        out[model] = by_hour
    return out


def coverage(rows: dict) -> dict:
    result = {"hours_present": len(rows), "hours_expected": len(HOURS), "missing_hours": []}
    for field in ("temperature_c", "precipitation_probability_pct", "precipitation_mm"):
        missing = [h for h in HOURS if h not in rows or rows[h].get(field) is None]
        result[field] = {"valid": len(HOURS) - len(missing), "missing": missing}
    result["condition_valid"] = sum(
        1 for h in HOURS if h in rows and (rows[h].get("condition") or rows[h].get("condition_code") is not None)
    )
    result["missing_hours"] = [h for h in HOURS if h not in rows]
    return result


def stats(rows: dict, field: str) -> dict | None:
    vals = [rows[h].get(field) for h in HOURS if h in rows and number(rows[h].get(field)) is not None]
    if not vals:
        return None
    return {
        "count": len(vals),
        "mean": round(sum(vals) / len(vals), 2),
        "min": round(min(vals), 2),
        "max": round(max(vals), 2),
        "sum": round(sum(vals), 2) if field == "precipitation_mm" else None,
    }


def main():
    if not API_KEY:
        raise SystemExit("WEATHERAPI_SECRET_PRESENT=false")
    print("WEATHERAPI_SECRET_PRESENT=true")
    now = datetime.now(TZ)
    target_date = now.date().isoformat()
    report = {
        "schema_version": 1,
        "generated_at": now.isoformat(),
        "timezone": "Asia/Taipei",
        "target_date": target_date,
        "hours": HOURS,
        "course_count_expected": len(COURSES),
        "comparison_scope": "same course, same local date, same 06:00-18:00 hourly timestamps",
        "sources": {
            "PWA": {"branch": "course-cache", "status": "pending"},
            "Visual Crossing": {"branch": "visual-crossing-cache", "status": "pending"},
            "Foreca": {"branch": "foreca-cache", "status": "pending"},
            "AccuWeather": {"status": "not_comparable", "reason": "No verified paired hourly cache in this pilot; retain N/A."},
            "WeatherAPI": {"status": "live_fetch"},
        },
        "courses": {},
        "errors": [],
    }

    for name, course_id in COURSES.items():
        result = {"course_id": course_id, "providers": {}, "hourly": {}}
        try:
            pwa_doc, pwa_entry = load_course("course-cache", course_id, name)
            vc_doc, vc_entry = load_course("visual-crossing-cache", course_id, name)
            fc_doc, fc_entry = load_course("foreca-cache", course_id, name)
            lat, lon = number(pwa_entry.get("lat")), number(pwa_entry.get("lon"))
            if lat is None or lon is None:
                raise RuntimeError("course_coordinates_missing")
            result["coordinates"] = {"latitude": lat, "longitude": lon}
            result["cache_generated_at"] = {
                "PWA": pwa_doc.get("generated_at"),
                "Visual Crossing": vc_doc.get("generated_at"),
                "Foreca": fc_doc.get("generated_at"),
            }

            try:
                wa_rows, wa_meta = weatherapi_hourly(lat, lon, target_date)
                result["providers"]["WeatherAPI"] = {"status": "ok", "metadata": wa_meta, "coverage": coverage(wa_rows), "summary": {
                    "temperature_c": stats(wa_rows, "temperature_c"),
                    "precipitation_probability_pct": stats(wa_rows, "precipitation_probability_pct"),
                    "precipitation_mm": stats(wa_rows, "precipitation_mm"),
                }}
            except Exception as exc:
                wa_rows = {}
                result["providers"]["WeatherAPI"] = {"status": "error", "error": str(exc), "coverage": coverage({})}

            pwa_models = extract_pwa(pwa_entry, target_date)
            pwa_rows = {}
            for model, rows in pwa_models.items():
                result["providers"].setdefault("PWA", {"status": "ok", "models": {}})
                result["providers"]["PWA"]["models"][model] = {
                    "coverage": coverage(rows),
                    "summary": {
                        "temperature_c": stats(rows, "temperature_c"),
                        "precipitation_probability_pct": stats(rows, "precipitation_probability_pct"),
                        "precipitation_mm": stats(rows, "precipitation_mm"),
                    },
                }
                pwa_rows[model] = rows

            vc_rows = extract_cache_provider(vc_entry, target_date, "Visual Crossing")
            fc_rows = extract_cache_provider(fc_entry, target_date, "Foreca")
            for provider, rows in (("Visual Crossing", vc_rows), ("Foreca", fc_rows)):
                result["providers"][provider] = {
                    "status": "ok" if rows else "no_data_for_target_date",
                    "coverage": coverage(rows),
                    "summary": {
                        "temperature_c": stats(rows, "temperature_c"),
                        "precipitation_probability_pct": stats(rows, "precipitation_probability_pct"),
                        "precipitation_mm": stats(rows, "precipitation_mm"),
                    },
                }

            for clock in HOURS:
                result["hourly"][clock] = {
                    "WeatherAPI": wa_rows.get(clock),
                    "Visual Crossing": vc_rows.get(clock),
                    "Foreca": fc_rows.get(clock),
                    "PWA_models": {model: rows.get(clock) for model, rows in pwa_rows.items()},
                    "AccuWeather": None,
                }
            result["course_completeness"] = {
                "WeatherAPI": result["providers"]["WeatherAPI"]["coverage"],
                "Visual Crossing": result["providers"]["Visual Crossing"]["coverage"],
                "Foreca": result["providers"]["Foreca"]["coverage"],
                "PWA_models": {m: v["coverage"] for m, v in result["providers"].get("PWA", {}).get("models", {}).items()},
            }
            report["courses"][name] = result
        except Exception as exc:
            report["errors"].append({"course": name, "error": str(exc)})
            report["courses"][name] = {"course_id": course_id, "status": "error", "error": str(exc)}

    report["sources"]["PWA"]["status"] = "loaded"
    report["sources"]["Visual Crossing"]["status"] = "loaded"
    report["sources"]["Foreca"]["status"] = "loaded"
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)

    # Emit comparable 06:00-18:00 aggregates into the Actions log for quick review.
    print("COMPARISON_SUMMARY_BEGIN")
    for course_name, course_data in report["courses"].items():
        providers = course_data.get("providers", {})
        def emit(label, summary, cov):
            temp = (summary or {}).get("temperature_c") or {}
            pop = (summary or {}).get("precipitation_probability_pct") or {}
            rain = (summary or {}).get("precipitation_mm") or {}
            print(
                f"COMPARISON {course_name} | {label} | "
                f"Tmean={temp.get('mean')}C({temp.get('count',0)}/13) | "
                f"POPmean={pop.get('mean')}%({pop.get('count',0)}/13) | "
                f"RainSum={rain.get('sum')}mm({rain.get('count',0)}/13)"
            )
        wa = providers.get("WeatherAPI", {})
        emit("WeatherAPI", wa.get("summary"), wa.get("coverage"))
        for provider in ("Visual Crossing", "Foreca"):
            item = providers.get(provider, {})
            emit(provider, item.get("summary"), item.get("coverage"))
        for model, item in providers.get("PWA", {}).get("models", {}).items():
            emit("PWA/" + model, item.get("summary"), item.get("coverage"))
    print("COMPARISON_SUMMARY_END")

    wa_ok = sum(1 for c in report["courses"].values()
                if c.get("providers", {}).get("WeatherAPI", {}).get("status") == "ok")
    wa_hours = sum(c.get("providers", {}).get("WeatherAPI", {}).get("coverage", {}).get("hours_present", 0)
                   for c in report["courses"].values())
    wa_expected = len(COURSES) * len(HOURS)
    field_complete_courses = 0
    for course_name, course_data in report["courses"].items():
        cov = course_data.get("providers", {}).get("WeatherAPI", {}).get("coverage", {})
        fields_ok = all(cov.get(field, {}).get("valid", 0) == len(HOURS) for field in (
            "temperature_c", "precipitation_probability_pct", "precipitation_mm"
        )) and cov.get("condition_valid", 0) == len(HOURS)
        if fields_ok:
            field_complete_courses += 1
        print(
            f"COURSE_COVERAGE {course_name}: "
            f"hours={cov.get('hours_present', 0)}/13 "
            f"temp={cov.get('temperature_c', {}).get('valid', 0)}/13 "
            f"rain_probability={cov.get('precipitation_probability_pct', {}).get('valid', 0)}/13 "
            f"rain_mm={cov.get('precipitation_mm', {}).get('valid', 0)}/13 "
            f"condition={cov.get('condition_valid', 0)}/13"
        )
    all_complete = wa_ok == len(COURSES) and wa_hours == wa_expected and field_complete_courses == len(COURSES)
    summary = {
        "result": "PASS" if all_complete else "PARTIAL",
        "target_date": target_date,
        "courses_weatherapi_ok": wa_ok,
        "courses_field_complete": field_complete_courses,
        "courses_expected": len(COURSES),
        "weatherapi_hourly_records": wa_hours,
        "weatherapi_hourly_records_expected": wa_expected,
        "errors": report["errors"],
        "output": OUT,
    }
    print(json.dumps(summary, ensure_ascii=False))
    # Keep the artifact even when partial; fail if any required hourly field is absent.
    if not all_complete:
        raise SystemExit("WeatherAPI five-course hourly field completeness incomplete; inspect artifact.")


if __name__ == "__main__":
    main()
