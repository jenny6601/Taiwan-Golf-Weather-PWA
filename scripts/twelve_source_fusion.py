#!/usr/bin/env python3
"""Twelve-source hourly forecast fusion. Inputs are normalized provider/model rows.

All sources receive equal initial weight. Missing values are excluded per field;
precipitation probability and amount are never converted into one another.
"""
from __future__ import annotations
from collections import defaultdict
from typing import Any

MODEL_SOURCES = ("ECMWF IFS", "NOAA GFS", "DWD ICON", "JMA GSM", "Canada GEM", "ECMWF AIFS")
PROVIDER_SOURCES = ("Visual Crossing", "Foreca", "WeatherAPI", "OpenWeather", "Xweather", "World Weather Online")
SOURCES = MODEL_SOURCES + PROVIDER_SOURCES
FIELDS = ("rain", "mm", "temp", "feel", "rh")


def _number(value: Any) -> float | None:
    if value is None or value == "" or isinstance(value, bool):
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    return n if n == n and abs(n) != float("inf") else None


def _weighted_median(values: list[tuple[float, float]]) -> float | None:
    values = [(v, w) for v, w in values if w > 0]
    if not values:
        return None
    values.sort(key=lambda x: x[0])
    halfway = sum(w for _, w in values) / 2
    cumulative = 0.0
    for value, weight in values:
        cumulative += weight
        if cumulative >= halfway:
            return value
    return values[-1][0]


def fuse_hourly(source_rows: dict[str, list[dict]], weights: dict[str, float] | None = None,
                minimum_sources: int = 3) -> list[dict]:
    """Fuse normalized rows shaped as {source: [{time, rain, mm, temp, feel, rh}]}."""
    weights = weights or {}
    by_time: dict[str, dict[str, dict]] = defaultdict(dict)
    for source in SOURCES:
        for row in source_rows.get(source, []) or []:
            time = str(row.get("time", ""))[:5]
            if not time:
                continue
            by_time[time][source] = row

    result = []
    for time in sorted(by_time):
        available = {s: r for s, r in by_time[time].items()
                     if any(_number(r.get(f)) is not None for f in FIELDS)}
        field_values = {}
        field_counts = {}
        for field in FIELDS:
            values = [(_number(row.get(field)), float(weights.get(source, 1.0)))
                      for source, row in available.items()
                      if _number(row.get(field)) is not None and float(weights.get(source, 1.0)) > 0]
            field_values[field] = _weighted_median(values)
            field_counts[field] = len(values)
        source_count = len(available)
        result.append({
            "time": time,
            **field_values,
            "source_count": source_count,
            "source_names": list(available),
            "field_source_counts": field_counts,
            "confidence": "資料不足" if source_count < minimum_sources else
                          "高" if source_count >= 9 else "中" if source_count >= 6 else "初步",
            "weighting": "calibrated" if weights else "equal_initial",
        })
    return result


def fuse_course_day(source_rows: dict[str, list[dict]], weights: dict[str, float] | None = None) -> dict:
    hourly = fuse_hourly(source_rows, weights)
    return {
        "hourly": hourly,
        "source_count_max": max((r["source_count"] for r in hourly), default=0),
        "hours": len(hourly),
        "sources_used": sorted({s for r in hourly for s in r["source_names"]}),
        "weighting": "calibrated" if weights else "equal_initial",
        "cwa_role": "verification_only",
    }
