#!/usr/bin/env python3
"""Replay the Stage 22Q rain-event catalog against the canonical verifier.

The PR workflow also runs the focused reconciliation unit tests before replay.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

try:
    from scripts.stage22q_rain_event_catalog import (
        build_course_episodes, cluster_regional_windows, load_hourly_rain,
    )
except ModuleNotFoundError:
    from stage22q_rain_event_catalog import (
        build_course_episodes, cluster_regional_windows, load_hourly_rain,
    )

TZ = ZoneInfo("Asia/Taipei")


def canonical_actual(history_dir: Path, as_of: date, canonical_dir: Path):
    # The immutable history branch stores data only. Load the verifier source
    # from the pinned, read-only canonical code checkout.
    sys.argv = ["verification_history.py", "verify", str(history_dir)]
    sys.path.insert(0, str(canonical_dir.resolve()))
    import scripts.verification_history as verifier
    verifier.ROOT = history_dir
    now = datetime.combine(as_of, time(23, 59), tzinfo=TZ)
    return verifier, verifier.build_actual_hourly(now)


def normalize(value: str) -> str:
    import unicodedata
    return "".join(unicodedata.normalize("NFC", str(value)).split()).casefold()


def reconcile(catalog_hourly, verifier_hourly, verifier):
    left = {}
    for (course, day, hour), obs in catalog_hourly.items():
        key = (verifier.name_key(course), day, hour)
        left[key] = obs["precip_mm"]
    right = {}
    for course, hours in verifier_hourly.items():
        for (day, hour), obs in hours.items():
            right[(course, day, hour)] = obs["precip_mm"]

    left_keys, right_keys = set(left), set(right)
    common = left_keys & right_keys
    amount_mismatches = [
        {"course_key": key[0], "date": key[1], "hour": key[2],
         "catalog_mm": round(left[key], 3), "verifier_mm": round(right[key], 3)}
        for key in sorted(common) if abs(left[key] - right[key]) > 1e-6
    ]
    return {
        "catalog_hour_count": len(left),
        "verifier_hour_count": len(right),
        "common_hour_count": len(common),
        "catalog_only_hour_count": len(left_keys - right_keys),
        "verifier_only_hour_count": len(right_keys - left_keys),
        "amount_mismatch_count": len(amount_mismatches),
        "wet_hour_count_catalog": sum(v > 0.1 for v in left.values()),
        "wet_hour_count_verifier": sum(v > 0.1 for v in right.values()),
        "amount_mismatch_examples": amount_mismatches[:100],
        "catalog_only_examples": [
            {"course_key": k[0], "date": k[1], "hour": k[2]}
            for k in sorted(left_keys - right_keys)[:50]
        ],
        "verifier_only_examples": [
            {"course_key": k[0], "date": k[1], "hour": k[2]}
            for k in sorted(right_keys - left_keys)[:50]
        ],
    }


def summarize_events(hourly, merge_gap):
    episodes = build_course_episodes(hourly)
    regional = cluster_regional_windows(episodes, merge_gap_hours=merge_gap)
    wet_dates = sorted({e["date"] for e in episodes})
    return {
        "regional_merge_gap_hours": merge_gap,
        "course_episode_count": len(episodes),
        "regional_window_count": len(regional),
        "wet_dates_count": len(wet_dates),
        "wet_dates": wet_dates,
        "course_count_with_wet_episodes": len({e["course"] for e in episodes}),
        "regional_windows": regional,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history-dir", default="history")
    parser.add_argument("--canonical-dir", default="canonical")
    parser.add_argument("--as-of", default="2026-12-02")
    parser.add_argument("--window-days", type=int, default=60)
    parser.add_argument("--output", default="artifacts/stage22r-replay.json")
    args = parser.parse_args()
    as_of = date.fromisoformat(args.as_of)
    history_dir = Path(args.history_dir)

    catalog_hourly = load_hourly_rain(
        history_dir / "observations", as_of - timedelta(days=args.window_days - 1)
    )
    verifier, verifier_hourly = canonical_actual(history_dir, as_of, Path(args.canonical_dir))
    report = {
        "schema_version": 1,
        "stage": "22R",
        "as_of": as_of.isoformat(),
        "window_days": args.window_days,
        "observation_files": len(list((history_dir / "observations").glob("*.jsonl.gz"))),
        "catalog_vs_canonical_verifier": reconcile(catalog_hourly, verifier_hourly, verifier),
        "event_sensitivity": {
            str(gap): summarize_events(catalog_hourly, gap)
            for gap in (1, 2, 3)
        },
        "interpretation": {
            "regional_windows_are_synoptic_events": False,
            "source_skill_scored": False,
            "forecast_vintages_joined": False,
            "production_weights_changed": False,
        },
    }
    report["acceptance"] = {
        "hourly_keys_exact_match": (
            report["catalog_vs_canonical_verifier"]["catalog_only_hour_count"] == 0
            and report["catalog_vs_canonical_verifier"]["verifier_only_hour_count"] == 0
        ),
        "hourly_amounts_exact_match": (
            report["catalog_vs_canonical_verifier"]["amount_mismatch_count"] == 0
        ),
    }
    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "as_of": report["as_of"],
        "observation_files": report["observation_files"],
        "catalog_vs_canonical_verifier": {
            k: v for k, v in report["catalog_vs_canonical_verifier"].items()
            if not k.endswith("_examples")
        },
        "event_sensitivity": {
            gap: {k: v for k, v in values.items() if k != "regional_windows"}
            for gap, values in report["event_sensitivity"].items()
        },
        "acceptance": report["acceptance"],
        "output": str(out),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
