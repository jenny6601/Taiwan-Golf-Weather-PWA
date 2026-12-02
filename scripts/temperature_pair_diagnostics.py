#!/usr/bin/env python3
"""Read-only per-pair temperature diagnostics with CWA station attribution.

Reads the immutable forecast/observation archives on verification-history and
writes a standalone JSON report. It does not change forecast fusion or weights.
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")
MIN_STATION_DISTANCE_KM = 15.0
MAX_OBSERVATION_AGE_MIN = 90.0
SOURCES = (
    "ECMWF IFS", "NOAA GFS", "DWD ICON", "JMA GSM",
    "Canada GEM", "ECMWF AIFS", "Visual Crossing", "Foreca",
)

# Publicly documented elevations. Unknown values remain null.
COURSE_METADATA = {
    "北投國華": {"elevation_m": 270, "elevation_source": "https://tickets.golface.com.tw/home/courseInfo/fpAC3cywRa"},
    "礁溪": {"elevation_m": 270, "elevation_source": "https://www.tad.gov.tw/m1.aspx?gid=60&sNo=0030361"},
    "翡翠": {"elevation_m": None, "elevation_source": None},
}
STATION_METADATA = {
    "C0AC40": {"elevation_m": 1079, "name": "大屯山", "elevation_source": "https://opendata.cwa.gov.tw/dataset/climate/C-B0074-002"},
    "C0UB00": {"elevation_m": 379, "name": "淡江大學蘭陽校園", "elevation_source": "CWA station inventory"},
    "C0B040": {"elevation_m": 15, "name": "大武崙", "elevation_source": "https://opendata.cwa.gov.tw/dataset/climate/C-B0074-002"},
}

# Candidate stations are geometry/elevation comparisons only. They are not
# selected as substitutes until their hourly observations are independently paired.
STATION_CANDIDATES = {
    "北投國華": [
        ("C0AC40", "大屯山", 25.175675, 121.522408, 1079),
        ("C0AI40", "石牌", 25.115597, 121.513139, 35),
        ("466930", "竹子湖", 25.162078, 121.544547, 607.1),
        ("466910", "鞍部", 25.182586, 121.529731, 837.6),
        ("466900", "淡水", 25.164889, 121.448906, 19),
    ],
    "礁溪": [
        ("C0UB00", "淡江大學蘭陽校園", 24.823239, 121.730383, 379),
        ("C0U600", "礁溪", 24.817539, 121.765608, 10),
    ],
    "翡翠": [
        ("C0B040", "大武崙", 25.166676, 121.706993, 15),
    ],
}


def haversine_km(lat1, lon1, lat2, lon2):
    from math import asin, cos, radians, sin, sqrt
    p1, p2 = radians(lat1), radians(lat2)
    dp, dl = radians(lat2 - lat1), radians(lon2 - lon1)
    a = sin(dp / 2) ** 2 + cos(p1) * cos(p2) * sin(dl / 2) ** 2
    return 6371.0 * 2 * asin(sqrt(a))


def build_station_candidates(pair_rows=None):
    pair_rows = pair_rows or []
    current = {
        course: {row["station_code"] for row in pair_rows if row["course_name"] == course}
        for course in STATION_CANDIDATES
    }
    out = {}
    for course_name, candidates in STATION_CANDIDATES.items():
        course = COURSE_METADATA.get(course_name, {})
        # Coordinates are from the PWA's verified course catalogue.
        course_coords = {
            "北投國華": (25.1486, 121.5031),
            "礁溪": (24.8389, 121.7389),
            "翡翠": (25.1786, 121.6819),
        }.get(course_name)
        rows = []
        for code, name, lat, lon, elevation in candidates:
            distance = haversine_km(course_coords[0], course_coords[1], lat, lon)
            course_elevation = course.get("elevation_m")
            rows.append({
                "station_code": code,
                "station_name": name,
                "station_elevation_m": elevation,
                "distance_from_course_km": round(distance, 2),
                "station_minus_course_elevation_m": (
                    round(elevation - course_elevation, 1)
                    if isinstance(course_elevation, (int, float)) else None
                ),
                "is_currently_used": code in current.get(course_name, set()),
                "selection_status": (
                    "currently_used" if code in current.get(course_name, set())
                    else "candidate_only_not_substituted"
                ),
            })
        out[course_name] = sorted(rows, key=lambda row: (abs(row["station_minus_course_elevation_m"]) if row["station_minus_course_elevation_m"] is not None else 1e9, row["distance_from_course_km"]))
    return out


def parse_dt(value):
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=TZ)
        return dt
    except (TypeError, ValueError):
        return None


def name_key(value):
    return "".join(str(value).split()).casefold()


def load_actual_weather(observations_dir: Path, cutoff: date):
    """Mirror the production CWA quality/distance/hour selection, retaining station names."""
    candidates = defaultdict(dict)
    for path in sorted(observations_dir.glob("*.jsonl.gz")):
        try:
            import gzip
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                snapshots = [json.loads(line) for line in stream if line.strip()]
        except (OSError, json.JSONDecodeError):
            continue
        for snapshot in snapshots:
            if int(snapshot.get("snapshot_schema_version", 1)) < 2:
                continue
            for course_id, item in (snapshot.get("courses") or {}).items():
                stamp = parse_dt(item.get("weather_station_observed_at"))
                station = item.get("weather_station_code")
                distance = item.get("weather_station_distance_km")
                age = item.get("weather_station_observation_age_minutes")
                if not station or not stamp or item.get("weather_station_quality_status") != "passed":
                    continue
                if distance is None or float(distance) > MIN_STATION_DISTANCE_KM:
                    continue
                if age is not None and float(age) > MAX_OBSERVATION_AGE_MIN:
                    continue
                local = stamp.astimezone(TZ)
                if local.date() < cutoff:
                    continue
                course = name_key(item.get("course_name") or course_id)
                key = (course, local.date().isoformat(), local.hour)
                row = {
                    "station_code": str(station),
                    "station_name": item.get("weather_station_name"),
                    "distance_km": float(distance),
                    "observed_at": stamp.isoformat(),
                    "observation_age_minutes": float(age) if age is not None else None,
                    "temperature_c": item.get("temperature_c"),
                }
                candidates[key][f"{station}|{stamp.isoformat()}"] = row

    actual = {}
    for key, rows in candidates.items():
        actual[key] = min(
            rows.values(),
            key=lambda row: (row["distance_km"], -parse_dt(row["observed_at"]).timestamp()),
        )
    return actual


def summarize(rows):
    errors = [r["forecast_temperature_c"] - r["observed_temperature_c"] for r in rows]
    stations = defaultdict(int)
    for row in rows:
        label = f'{row.get("station_code")} {row.get("station_name") or ""}'.strip()
        stations[label] += 1
    distances = [r["station_distance_km"] for r in rows if r.get("station_distance_km") is not None]
    return {
        "sample_count": len(rows),
        "distinct_vintages": len({r["forecast_issue_date"] for r in rows}),
        "MAE_C": round(sum(abs(x) for x in errors) / len(errors), 3),
        "RMSE_C": round(math.sqrt(sum(x*x for x in errors) / len(errors)), 3),
        "Bias_C_forecast_minus_observed": round(sum(errors) / len(errors), 3),
        "median_station_distance_km": round(median(distances), 2) if distances else None,
        "max_station_distance_km": round(max(distances), 2) if distances else None,
        "station_distribution": dict(sorted(stations.items(), key=lambda x: -x[1])),
    }


def build_report(history_dir: Path, target_courses=None, today=None):
    today = today or datetime.now(TZ).date()
    cutoff = today - timedelta(days=60)
    actual = load_actual_weather(history_dir / "observations", cutoff)
    pair_rows = []
    forecast_dir = history_dir / "forecasts"
    for path in sorted(forecast_dir.glob("*.json.gz")):
        try:
            import gzip
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                archive = json.load(stream)
        except (OSError, json.JSONDecodeError):
            continue
        issue_date = archive.get("issue_date") or path.name.split(".")[0]
        if date.fromisoformat(issue_date) < cutoff:
            continue
        for course_name, course in (archive.get("courses") or {}).items():
            if target_courses and course_name not in target_courses:
                continue
            course_id = course.get("course_id")
            course_key = name_key(course_name)
            for valid_date, day in (course.get("valid_dates") or {}).items():
                if valid_date >= today.isoformat():
                    continue
                lead = str(day.get("lead_days"))
                for source, hours in (day.get("sources") or {}).items():
                    if source not in SOURCES:
                        continue
                    for row in hours:
                        weather_time = str(row.get("weather_time") or row.get("time") or "")
                        try:
                            hour = int(weather_time[:2])
                        except (TypeError, ValueError):
                            continue
                        if not 6 <= hour <= 18:
                            continue
                        obs = actual.get((course_key, valid_date, hour))
                        forecast_temp = row.get("temp_c")
                        observed_temp = obs.get("temperature_c") if obs else None
                        if not obs or not isinstance(forecast_temp, (int, float)) or not isinstance(observed_temp, (int, float)):
                            continue
                        model_generated = archive.get("model_generated_at") or {}
                        source_vintage = model_generated.get(source)
                        if source == "Visual Crossing":
                            source_vintage = archive.get("visual_crossing_generated_at")
                        elif source == "Foreca":
                            source_vintage = archive.get("foreca_generated_at")
                        course_meta = COURSE_METADATA.get(course_name, {})
                        station_meta = STATION_METADATA.get(obs["station_code"], {})
                        course_elevation = course_meta.get("elevation_m")
                        station_elevation = station_meta.get("elevation_m")
                        pair_rows.append({
                            "course_id": course_id,
                            "course_name": course_name,
                            "forecast_source": source,
                            "lead_day": int(lead),
                            "valid_datetime_local": f"{valid_date}T{hour:02d}:00:00+08:00",
                            "forecast_issue_date": issue_date,
                            "forecast_issued_at": archive.get("issued_at"),
                            "source_vintage_at": source_vintage,
                            "forecast_temperature_c": float(forecast_temp),
                            "observed_temperature_c": float(observed_temp),
                            "error_c_forecast_minus_observed": round(float(forecast_temp) - float(observed_temp), 3),
                            "station_code": obs["station_code"],
                            "station_name": obs["station_name"],
                            "station_distance_km": obs["distance_km"],
                            "station_observed_at": obs["observed_at"],
                            "station_observation_age_minutes": obs["observation_age_minutes"],
                            "course_elevation_m": course_elevation,
                            "course_elevation_source": course_meta.get("elevation_source"),
                            "station_elevation_m": station_elevation,
                            "station_elevation_source": station_meta.get("elevation_source"),
                            "station_minus_course_elevation_m": (
                                station_elevation - course_elevation
                                if isinstance(station_elevation, (int, float))
                                and isinstance(course_elevation, (int, float)) else None
                            ),
                        })

    grouped = defaultdict(list)
    for row in pair_rows:
        grouped[(row["course_name"], row["lead_day"], row["forecast_source"])].append(row)
    summaries = []
    for (course, lead, source), rows in sorted(grouped.items()):
        summaries.append({
            "course_name": course,
            "lead_day": lead,
            "forecast_source": source,
            **summarize(rows),
        })
    return {
        "schema_version": 1,
        "generated_at": datetime.now(TZ).isoformat(),
        "scope": "read-only hourly temperature pair diagnostics",
        "forecast_hours": "06:00-18:00 Asia/Taipei",
        "station_quality_rule": "quality_status=passed; station distance <=15 km; observation age <=90 min",
        "pair_count": len(pair_rows),
        "courses_covered": len({r["course_name"] for r in pair_rows}),
        "sources_covered": sorted({r["forecast_source"] for r in pair_rows}),
        "limitations": [
            "Course elevations are populated only where a public course source was found; unknown values remain null.",
            "Visual Crossing and Foreca source-specific vintage timestamps are null when not recorded in the archive.",
            "Rows are paired by course, local valid date and hour using the nearest qualifying CWA weather station, matching the production verifier's selection rule.",
            "The archived snapshots currently provide only a 10:00 local temperature pair for each course/date in this selected sample; this is not a full 06:00-18:00 hourly verification series.",
        ],
        "observed_pair_hours_by_course": {
            course: sorted({r["valid_datetime_local"][11:16] for r in pair_rows if r["course_name"] == course})
            for course in sorted({r["course_name"] for r in pair_rows})
        },
        "station_candidate_comparison": build_station_candidates(pair_rows),
        "summary": summaries,
        "pairs": pair_rows,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history-dir", type=Path, default=Path("history"))
    parser.add_argument("--output", type=Path, default=Path("temperature-pair-diagnostics.json"))
    parser.add_argument("--courses", nargs="*", default=None)
    args = parser.parse_args()
    report = build_report(args.history_dir, set(args.courses) if args.courses else None)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "pair_count": report["pair_count"],
        "courses_covered": report["courses_covered"],
        "sources_covered": report["sources_covered"],
        "output": str(args.output),
    }, ensure_ascii=False))
    if not report["pair_count"]:
        raise SystemExit("No eligible temperature pairs found; refusing empty success.")


if __name__ == "__main__":
    main()
