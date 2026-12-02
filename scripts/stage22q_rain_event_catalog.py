#!/usr/bin/env python3
"""Build independent observed-rain event episodes from immutable CWA snapshots.

This is an audit-only companion to verification_history.py. It deliberately
reuses the same station-quality, distance, 10-minute aggregation and rolling
1-hour fallback rules; it never changes forecast weights or production data.
"""
from __future__ import annotations

import argparse
import gzip
import json
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")
MIN_DISTANCE_KM = 15.0
MIN_10M_SAMPLES = 6
WET_THRESHOLD_MM = 0.1


def load_hourly_rain(observations_dir: Path, cutoff: date | None = None):
    """Return {(course, date, hour): observation metadata} using verifier rules."""
    samples = defaultdict(dict)
    for path in sorted(observations_dir.glob("*.jsonl.gz")):
        try:
            file_day = date.fromisoformat(path.name.split(".")[0])
        except ValueError:
            continue
        if cutoff and file_day < cutoff:
            continue
        with gzip.open(path, "rt", encoding="utf-8") as handle:
            for line in handle:
                try:
                    snapshot = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if snapshot.get("snapshot_schema_version", 1) < 2:
                    continue
                for course_id, item in (snapshot.get("courses") or {}).items():
                    course = item.get("course_name") or course_id
                    station = item.get("station_code")
                    stamp_raw = item.get("station_observed_at")
                    if not station or not stamp_raw or item.get("quality_status") != "passed":
                        continue
                    try:
                        stamp = datetime.fromisoformat(str(stamp_raw).replace("Z", "+00:00"))
                        if stamp.tzinfo is None:
                            stamp = stamp.replace(tzinfo=TZ)
                        local = stamp.astimezone(TZ)
                        distance = float(item.get("distance_km"))
                    except (TypeError, ValueError):
                        continue
                    if distance > MIN_DISTANCE_KM:
                        continue
                    hour_end = local
                    hour = (local - timedelta(minutes=1)).hour
                    valid_date = local.date().isoformat()
                    key = (str(course), valid_date, hour, str(station))
                    val10 = item.get("precipitation_10m_mm")
                    val1h = item.get("precipitation_1h_mm")
                    samples[key][local.isoformat()] = {
                        "at": hour_end,
                        "mm10": float(val10) if isinstance(val10, (int, float)) and val10 >= 0 else None,
                        "mm1h": float(val1h) if isinstance(val1h, (int, float)) and val1h >= 0 else None,
                    }

    hourly = {}
    for (course, valid_date, hour, station), values in samples.items():
        ten_minute = [v for v in values.values() if v["mm10"] is not None]
        if len(ten_minute) >= MIN_10M_SAMPLES:
            amount = sum(v["mm10"] for v in ten_minute)
            method = "sum_10min"
            count = len(ten_minute)
        else:
            end = datetime.fromisoformat(valid_date).replace(tzinfo=TZ) + timedelta(hours=hour + 1)
            candidates = [
                v for v in values.values()
                if v["mm1h"] is not None and abs((v["at"] - end).total_seconds()) <= 15 * 60
            ]
            if not candidates:
                continue
            chosen = min(candidates, key=lambda v: abs((v["at"] - end).total_seconds()))
            amount = chosen["mm1h"]
            method = "rolling_1h_fallback"
            count = 1
        key = (course, valid_date, hour)
        # Same course/hour can only be represented once; retain the nearest
        # quality-passed station with the strongest sample count deterministically.
        candidate = {"precip_mm": round(amount, 3), "station_code": station,
                     "sample_count": count, "method": method}
        previous = hourly.get(key)
        if previous is None or (count, station) > (previous["sample_count"], previous["station_code"]):
            hourly[key] = candidate
    return hourly


def build_course_episodes(hourly, threshold=WET_THRESHOLD_MM):
    by_course_day = defaultdict(list)
    for (course, valid_date, hour), obs in hourly.items():
        if obs["precip_mm"] > threshold:
            by_course_day[(course, valid_date)].append((hour, obs["precip_mm"]))
    episodes = []
    for (course, valid_date), wet_hours in sorted(by_course_day.items()):
        wet_hours.sort()
        start = previous = wet_hours[0][0]
        amounts = [wet_hours[0][1]]
        for hour, amount in wet_hours[1:]:
            if hour == previous + 1:
                amounts.append(amount)
            else:
                episodes.append(_episode(course, valid_date, start, previous, amounts))
                start, amounts = hour, [amount]
            previous = hour
        episodes.append(_episode(course, valid_date, start, previous, amounts))
    return episodes


def _episode(course, valid_date, start, end, amounts):
    return {"course": course, "date": valid_date, "start_hour": start,
            "end_hour": end, "wet_hours": len(amounts),
            "rain_mm": round(sum(amounts), 3)}


def cluster_regional_windows(episodes, merge_gap_hours=2):
    """Cluster nearby course episodes on the same date into regional windows.

    This is a practical event-window deduplication, not a claim that distinct
    synoptic weather systems have been identified.
    """
    grouped = defaultdict(list)
    for episode in episodes:
        grouped[episode["date"]].append(episode)
    windows = []
    for valid_date, day_episodes in sorted(grouped.items()):
        day_episodes.sort(key=lambda e: (e["start_hour"], e["end_hour"], e["course"]))
        clusters = []
        for episode in day_episodes:
            if not clusters or episode["start_hour"] > clusters[-1]["end_hour"] + merge_gap_hours:
                clusters.append({"date": valid_date, "start_hour": episode["start_hour"],
                                 "end_hour": episode["end_hour"], "episodes": [episode]})
            else:
                cluster = clusters[-1]
                cluster["end_hour"] = max(cluster["end_hour"], episode["end_hour"])
                cluster["start_hour"] = min(cluster["start_hour"], episode["start_hour"])
                cluster["episodes"].append(episode)
        for cluster in clusters:
            courses = sorted({e["course"] for e in cluster["episodes"]})
            windows.append({
                "date": valid_date, "start_hour": cluster["start_hour"],
                "end_hour": cluster["end_hour"], "course_count": len(courses),
                "courses": courses, "course_episode_count": len(cluster["episodes"]),
                "rain_mm_sum_across_course_episodes": round(
                    sum(e["rain_mm"] for e in cluster["episodes"]), 3),
            })
    return windows


def build_catalog(observations_dir: Path, as_of: date, window_days=60,
                  threshold=WET_THRESHOLD_MM, merge_gap_hours=2):
    cutoff = as_of - timedelta(days=window_days - 1)
    hourly = load_hourly_rain(observations_dir, cutoff)
    episodes = build_course_episodes(hourly, threshold)
    regional = cluster_regional_windows(episodes, merge_gap_hours)
    dates_with_obs = sorted({key[1] for key in hourly})
    return {
        "schema_version": 1,
        "generated_for_date": as_of.isoformat(),
        "window_days": window_days,
        "cutoff_date": cutoff.isoformat(),
        "verification_source": "quality-passed CWA rainfall stations within 15 km",
        "wet_threshold_mm_strictly_greater_than": threshold,
        "hourly_observation_count": len(hourly),
        "dates_with_hourly_observations": len(dates_with_obs),
        "course_event_episode_count": len(episodes),
        "regional_event_window_count": len(regional),
        "regional_merge_gap_hours": merge_gap_hours,
        "regional_windows_are_synoptic_events": False,
        "course_episodes": episodes,
        "regional_event_windows": regional,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--observations-dir", default="history/observations")
    parser.add_argument("--output", default="history/verification/rain-events/latest.json")
    parser.add_argument("--as-of", default=date.today().isoformat())
    parser.add_argument("--window-days", type=int, default=60)
    parser.add_argument("--threshold-mm", type=float, default=WET_THRESHOLD_MM)
    parser.add_argument("--merge-gap-hours", type=int, default=2)
    args = parser.parse_args()
    if args.window_days < 1 or args.merge_gap_hours < 0 or args.threshold_mm < 0:
        parser.error("window-days must be >=1; merge-gap-hours and threshold-mm must be >=0")
    catalog = build_catalog(Path(args.observations_dir), date.fromisoformat(args.as_of),
                            args.window_days, args.threshold_mm, args.merge_gap_hours)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: catalog[k] for k in (
        "generated_for_date", "hourly_observation_count", "dates_with_hourly_observations",
        "course_event_episode_count", "regional_event_window_count")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
