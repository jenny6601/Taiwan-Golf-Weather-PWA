#!/usr/bin/env python3
"""Verify archived WWO/Xweather forecasts against quality-controlled CWA observations.

Uses the same CWA observation pairing and quality filters as verification_history.py.
Rainfall is paired to the hourly period beginning at the provider timestamp; temperature
is paired to the point-in-time observation hour. No missing values are filled with zero.
"""
from __future__ import annotations
import argparse, gzip, importlib.util, json, math, sys
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path


class ProbabilityScore:
    def __init__(self):
        self.n = 0
        self.brier_sum = 0.0
        self.wet = 0
        self.vintages = set()

    def add(self, probability, actual, vintage):
        p = max(0.0, min(1.0, float(probability) / 100.0))
        y = 1.0 if float(actual) > 0.1 else 0.0
        self.brier_sum += (p-y) ** 2
        self.n += 1
        self.wet += int(y == 1.0)
        self.vintages.add(str(vintage))

    def result(self):
        return {
            "sample_count": self.n,
            "wet_sample_count": self.wet,
            "distinct_vintage_count": len(self.vintages),
            "Brier_score": round(self.brier_sum/self.n, 4) if self.n else None,
        }


def load_verifier(path: Path, cwa_history: Path):
    old = sys.argv[:]
    sys.argv = [str(path), "auto", str(cwa_history)]
    spec = importlib.util.spec_from_file_location("verification_history_for_provider_audit", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    sys.argv = old
    return module


def read_archive(path: Path):
    with gzip.open(path, "rt", encoding="utf-8") as handle:
        return json.load(handle)


def finite(value):
    return isinstance(value, (int, float)) and math.isfinite(float(value))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--verifier", required=True, type=Path)
    parser.add_argument("--cwa-history", required=True, type=Path)
    parser.add_argument("--provider-history", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()

    verifier = load_verifier(args.verifier, args.cwa_history)
    now = datetime.now(verifier.TZ)
    today = now.date()
    actual_rain = verifier.build_actual_hourly(now)
    actual_weather = verifier.build_actual_weather_hourly(now)

    rain_amount = defaultdict(lambda: defaultdict(verifier.Score))
    rain_probability = defaultdict(lambda: defaultdict(ProbabilityScore))
    temperature = defaultdict(lambda: defaultdict(verifier.ContinuousScore))
    by_course = defaultdict(lambda: defaultdict(lambda: {
        "rain_amount": defaultdict(verifier.Score),
        "rain_probability": defaultdict(ProbabilityScore),
        "temperature": defaultdict(verifier.ContinuousScore),
    }))
    vintage_dates = set()
    available_vintages = set()
    successful_courses = defaultdict(set)
    archived_courses = set()
    valid_dates_seen = set()

    forecast_dir = args.provider_history / "forecasts"
    for path in sorted(forecast_dir.glob("*.json.gz")):
        try:
            archive = read_archive(path)
        except Exception:
            continue
        issue_date_raw = archive.get("issue_date")
        try:
            issue_date = date.fromisoformat(issue_date_raw)
        except Exception:
            continue
        vintage_id = issue_date.isoformat()
        if any((course.get("providers") or {}).get(p, {}).get("status") == "success" for course in (archive.get("courses") or {}).values() for p in ("WWO", "Xweather")):
            available_vintages.add(vintage_id)
        for course_name, course in (archive.get("courses") or {}).items():
            course_key = verifier.name_key(course_name)
            archived_courses.add(course_key)
            for provider in ("WWO", "Xweather"):
                provider_doc = (course.get("providers") or {}).get(provider) or {}
                if provider_doc.get("status") != "success":
                    continue
                successful_courses[provider].add(course_key)
                for valid_date, rows in (provider_doc.get("days") or {}).items():
                    try:
                        valid_day = date.fromisoformat(valid_date)
                    except Exception:
                        continue
                    if valid_day >= today:
                        continue
                    lead = (valid_day - issue_date).days
                    if lead < 1 or lead > 16:
                        continue
                    valid_dates_seen.add(valid_date)
                    vintage_dates.add(vintage_id)
                    for row in rows:
                        try:
                            hour = int(str(row.get("time", ""))[:2])
                        except Exception:
                            continue
                        # WWO precipMM and Xweather precipMM are period amounts;
                        # their hourly timestamp identifies the start of that period.
                        if 6 <= hour <= 17:
                            observed = actual_rain.get(course_key, {}).get((valid_date, hour))
                            forecast_mm = row.get("precip_mm")
                            if observed and finite(forecast_mm) and finite(observed.get("precip_mm")):
                                rain_amount[provider][str(lead)].add(
                                    float(forecast_mm), float(observed["precip_mm"]), None, vintage_id
                                )
                                by_course[provider][course_name]["rain_amount"][str(lead)].add(
                                    float(forecast_mm), float(observed["precip_mm"]), None, vintage_id
                                )
                            probability = row.get("rain_probability_pct")
                            if observed and finite(probability) and finite(observed.get("precip_mm")):
                                rain_probability[provider][str(lead)].add(
                                    probability, observed["precip_mm"], vintage_id
                                )
                                by_course[provider][course_name]["rain_probability"][str(lead)].add(
                                    probability, observed["precip_mm"], vintage_id
                                )

                        # Temperature is an instantaneous value at the valid timestamp.
                        if 6 <= hour <= 18:
                            observed_temp = actual_weather.get(course_key, {}).get((valid_date, hour))
                            forecast_temp = row.get("temp_c")
                            actual_temp = observed_temp.get("temperature_c") if observed_temp else None
                            if finite(forecast_temp) and finite(actual_temp):
                                temperature[provider][str(lead)].add(
                                    forecast_temp, actual_temp, vintage_id
                                )
                                by_course[provider][course_name]["temperature"][str(lead)].add(
                                    forecast_temp, actual_temp, vintage_id
                                )

    report = {
        "generated_at": now.isoformat(),
        "status": "warming_up",
        "scope": "57 Taiwan golf courses",
        "cwa_observation_method": "verification_history.py quality-controlled hourly CWA pairing",
        "rainfall_hour_alignment": {
            "WWO": "timestamped-hour-period; precipMM paired to same hour",
            "Xweather": "timestamped-hour-period; precipMM paired to same hour",
        },
        "temperature_alignment": "point forecast paired to CWA observation in the same local hour",
        "variables": ["rain_amount_mm", "rain_probability_pct", "temperature_c"],
        "not_verifiable_from_CWA": ["feels_like_c"],
        "archived_forecast_vintages": len(available_vintages),
        "completed_forecast_vintages": len(vintage_dates),
        "archived_course_count": len(archived_courses),
        "successful_course_count_by_provider": {p: len(successful_courses[p]) for p in ("WWO", "Xweather")},
        "past_valid_dates": sorted(valid_dates_seen),
        "minimum_vintages_before_weighting": 20,
        "fusion_weights_changed": False,
        "providers": {},
    }
    for provider in ("WWO", "Xweather"):
        leads = {}
        for lead in range(1, 17):
            key = str(lead)
            leads[key] = {
                "rain_amount": rain_amount[provider][key].result(),
                "rain_probability": rain_probability[provider][key].result(),
                "temperature": temperature[provider][key].result(),
            }
        report["providers"][provider] = {
            "lead_days": leads,
            "paired_course_count": sum(
                1 for course in by_course[provider].values()
                if any(score.n for score in course["rain_amount"].values())
                or any(score.n for score in course["temperature"].values())
            ),
        }
    if len(vintage_dates) >= 20:
        report["status"] = "provisional_metrics_ready"
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({
        "generated_at": report["generated_at"],
        "status": report["status"],
        "archived_forecast_vintages": report["archived_forecast_vintages"],
        "completed_forecast_vintages": report["completed_forecast_vintages"],
        "past_valid_dates": report["past_valid_dates"],
        "providers": {
            p: {
                "rain_samples_lead1": report["providers"][p]["lead_days"]["1"]["rain_amount"]["sample_count"],
                "rain_brier_lead1": report["providers"][p]["lead_days"]["1"]["rain_probability"]["Brier_score"],
                "temperature_samples_lead1": report["providers"][p]["lead_days"]["1"]["temperature"]["sample_count"],
            } for p in ("WWO","Xweather")
        },
        "output": str(args.output),
        "fusion_weights_changed": False,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
