#!/usr/bin/env python3
"""Twelve-source hourly forecast fusion and source-cache normalization.

The six numerical models come from Taiwan-Golf-Weather/data/forecast_cache.json.
Visual Crossing and Foreca are read from their dedicated cache branches.
The remaining provider rows can be supplied as normalized provider payloads by
the collection workflow. CWA observations are intentionally verification-only.
"""
from __future__ import annotations
from collections import defaultdict
from datetime import datetime
from typing import Any
import json

MODEL_SOURCES = ("ECMWF IFS", "NOAA GFS", "DWD ICON", "JMA GSM", "Canada GEM", "ECMWF AIFS")
PROVIDER_SOURCES = ("Visual Crossing", "Foreca", "WeatherAPI", "OpenWeather", "Xweather", "World Weather Online")
SOURCES = MODEL_SOURCES + PROVIDER_SOURCES
FIELDS = ("rain", "mm", "temp", "feel", "rh")


def number(v: Any) -> float | None:
    if v is None or v == "" or isinstance(v, bool):
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if n == n and abs(n) != float("inf") else None


def normalize_row(row: dict, source: str) -> dict:
    """Map provider/model field aliases to the common schema; never synthesize data."""
    aliases = {
        "rain": ("rain", "precipitation_probability", "precipitationProbability", "chance_of_rain", "chanceofrain", "pop"),
        "mm": ("mm", "precipitation", "precip_mm", "precipMM", "precip", "rain_mm"),
        "temp": ("temp", "temperature_2m", "temp_c", "tempC", "temperature"),
        "feel": ("feel", "apparent_temperature", "feelslike_c", "feelsLike", "feels_like"),
        "rh": ("rh", "relative_humidity_2m", "humidity", "humidity_percent"),
    }
    out = {"time": str(row.get("time") or row.get("datetime") or row.get("dateTimeISO") or "")[11:16]}
    for field, keys in aliases.items():
        value = next((row.get(k) for k in keys if row.get(k) is not None), None)
        if field == "rain" and source == "OpenWeather" and row.get("pop") is not None:
            value = row.get("pop")
        if field == "temp" and value is None:
            value = (row.get("main") or {}).get("temp")
        if field == "feel" and value is None:
            value = (row.get("main") or {}).get("feels_like")
        if field == "rh" and value is None:
            value = (row.get("main") or {}).get("humidity")
        if field == "mm" and value is None:
            value = (row.get("rain") or {}).get("3h")
        out[field] = number(value)
    # OpenWeather's pop is a probability fraction; convert only that known field.
    if source == "OpenWeather" and out["rain"] is not None and "pop" in row:
        out["rain"] *= 100
    # Some provider payloads use local HHMM for time.
    if len(out["time"]) != 5 and row.get("time") is not None:
        raw = str(row["time"]).zfill(4)
        if raw.isdigit():
            out["time"] = raw[:2] + ":" + raw[2:]
    return out


def normalize_model_rows(rows: dict) -> dict:
    result = {}
    for source in MODEL_SOURCES:
        result[source] = [normalize_row(r, source) for r in (rows.get(source) or [])
                          if r.get("available", True)]
    return result


def normalize_provider_day(doc: dict, course: str, day: str, source: str) -> list[dict]:
    entry = (doc.get("courses") or {}).get(course, {})
    block = (((entry.get(day) or {}).get("providers") or {}).get(source) or {})
    if block.get("status") not in ("ok", "success"):
        return []
    return [normalize_row(r, source) for r in (block.get("hourly") or [])]


def weighted_median(values: list[tuple[float, float]]) -> float | None:
    values = sorted((v, w) for v, w in values if w > 0)
    if not values:
        return None
    half, total = sum(w for _, w in values) / 2, 0.0
    for value, weight in values:
        total += weight
        if total >= half:
            return value
    return values[-1][0]


def fuse_hourly(source_rows: dict[str, list[dict]], weights: dict[str, float] | None = None,
                minimum_sources: int = 3) -> list[dict]:
    weights = weights or {}
    by_time: dict[str, dict[str, dict]] = defaultdict(dict)
    for source in SOURCES:
        for row in source_rows.get(source, []) or []:
            time = str(row.get("time", ""))[:5]
            if len(time) == 5:
                by_time[time][source] = row
    result = []
    for time in sorted(by_time):
        available = {s: r for s, r in by_time[time].items()
                     if any(number(r.get(f)) is not None for f in FIELDS)}
        vals, counts = {}, {}
        for field in FIELDS:
            pairs = [(number(row.get(field)), float(weights.get(src, 1.0)))
                     for src, row in available.items()
                     if number(row.get(field)) is not None and float(weights.get(src, 1.0)) > 0]
            vals[field] = weighted_median(pairs)
            counts[field] = len(pairs)
        count = len(available)
        result.append({"time": time, **vals, "source_count": count,
                       "source_names": list(available), "field_source_counts": counts,
                       "confidence": "資料不足" if count < minimum_sources else
                                     "高" if count >= 9 else "中" if count >= 6 else "初步",
                       "weighting": "calibrated" if weights else "equal_initial"})
    return result


def build_course_day(model_day: dict, course: str, day: str,
                     provider_docs: dict[str, dict] | None = None,
                     extra_provider_rows: dict[str, list[dict]] | None = None,
                     weights: dict[str, float] | None = None) -> dict:
    source_rows = normalize_model_rows(model_day.get("modelRows") or {})
    provider_docs = provider_docs or {}
    extra_provider_rows = extra_provider_rows or {}
    for source in ("Visual Crossing", "Foreca"):
        if source in provider_docs:
            source_rows[source] = normalize_provider_day(provider_docs[source], course, day, source)
    for source in ("WeatherAPI", "OpenWeather", "Xweather", "World Weather Online"):
        source_rows[source] = [normalize_row(r, source) for r in extra_provider_rows.get(source, [])]
    hourly = fuse_hourly(source_rows, weights)
    used = sorted({s for row in hourly for s in row["source_names"]})
    return {"course": course, "date": day, "hourly": hourly,
            "source_status": {s: {"rows": len(source_rows.get(s, [])),
                                  "available": bool(source_rows.get(s))}
                              for s in SOURCES},
            "sources_used": used, "source_count_max": max((r["source_count"] for r in hourly), default=0),
            "weighting": "calibrated" if weights else "equal_initial",
            "cwa_role": "verification_only"}


def main():
    import argparse
    p = argparse.ArgumentParser()
    p.add_argument("--models", required=True)
    p.add_argument("--course", required=True)
    p.add_argument("--date", required=True)
    p.add_argument("--vc")
    p.add_argument("--foreca")
    p.add_argument("--extra-provider-json")
    p.add_argument("--output", required=True)
    a = p.parse_args()
    with open(a.models, encoding="utf-8") as f: models = json.load(f)
    model_day = ((models.get("courses") or {}).get(a.course, {}).get("dates") or {}).get(a.date, {})
    docs = {}
    for source, path in (("Visual Crossing", a.vc), ("Foreca", a.foreca)):
        if path:
            with open(path, encoding="utf-8") as f: docs[source] = json.load(f)
    extra = {}
    if a.extra_provider_json:
        with open(a.extra_provider_json, encoding="utf-8") as f: extra = json.load(f)
    result = build_course_day(model_day, a.course, a.date, docs, extra)
    result["generated_at"] = datetime.now().astimezone().isoformat()
    with open(a.output, "w", encoding="utf-8") as f: json.dump(result, f, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
