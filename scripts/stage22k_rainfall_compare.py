#!/usr/bin/env python3
"""Stage 22K isolated rainfall comparison. Read-only CSV in, JSON report out."""
from __future__ import annotations
import argparse, csv, json, math
from collections import defaultdict
from datetime import datetime
from pathlib import Path

HOURS = [f"{h:02d}:00" for h in range(6, 19)]
REQUIRED = {"course", "date", "issue_date", "lead_days", "hour", "version", "source", "probability", "amount_mm", "observed_mm"}

def number(v):
    if v is None or str(v).strip() == "":
        return None
    try:
        x = float(v)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None

def load_rows(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"{path}: missing columns {sorted(missing)}")
        rows = []
        for line, raw in enumerate(reader, 2):
            hour = raw["hour"].strip()
            if hour not in HOURS:
                continue
            p, mm, obs = (number(raw[k]) for k in ("probability", "amount_mm", "observed_mm"))
            if p is not None and not 0 <= p <= 100:
                raise ValueError(f"{path}:{line}: probability must be 0..100")
            if any(x is not None and x < 0 for x in (mm, obs)):
                raise ValueError(f"{path}:{line}: rainfall cannot be negative")
            rows.append({**raw, "hour": hour, "probability": p, "amount_mm": mm, "observed_mm": obs})
        return rows

def event_periods(hours, wet):
    periods, start, last = [], None, None
    for h in hours:
        if wet(h):
            if start is None: start = h
            last = h
        elif start is not None:
            periods.append({"start": start, "end": last})
            start = last = None
    if start is not None:
        periods.append({"start": start, "end": last})
    return periods

def scores(rows, probability_threshold, source_name="FUSED"):
    # One fused forecast row per course/date/hour is required for forecast skill.
    groups = defaultdict(dict)
    for r in rows:
        if r["source"].upper() != source_name.upper():
            continue
        groups[(r["course"], r["date"], r["issue_date"], r["lead_days"])][r["hour"]] = r
    pairs = [r for g in groups.values() for r in g.values()
             if r["observed_mm"] is not None and (r["probability"] is not None or r["amount_mm"] is not None)]
    if not pairs:
        return {"n": 0, "brier": None, "amount_mae_mm": None, "amount_rmse_mm": None,
                "amount_bias_mm": None, "pod": None, "far": None, "csi": None,
                "event_cases": 0, "event_timing": []}
    prob_pairs = [r for r in pairs if r["probability"] is not None]
    brier = sum((r["probability"]/100 - (r["observed_mm"] > .1))**2 for r in prob_pairs)/len(prob_pairs) if prob_pairs else None
    amount_pairs = [r for r in pairs if r["amount_mm"] is not None]
    errors = [r["amount_mm"] - r["observed_mm"] for r in amount_pairs]
    wet_amount_pairs = [r for r in amount_pairs if r["observed_mm"] > .1]
    wet_errors = [r["amount_mm"] - r["observed_mm"] for r in wet_amount_pairs]
    hits = misses = false = 0
    timing = []
    for (course, date, issue_date, lead_days), g in groups.items():
        common = {h:r for h,r in g.items() if r["observed_mm"] is not None}
        obs = {h for h,r in common.items() if r["observed_mm"] > .1}
        pred = {h for h,r in common.items() if r["probability"] is not None and r["probability"] >= probability_threshold}
        hits += len(obs & pred); misses += len(obs - pred); false += len(pred - obs)
        ordered = [h for h in HOURS if h in common]
        op = event_periods(ordered, lambda h: h in obs)
        pp = event_periods(ordered, lambda h: h in pred)
        if op or pp:
            def mins(t): return int(t[:2])*60+int(t[3:])
            timing.append({"course":course,"date":date,"issue_date":issue_date,"lead_days":lead_days,"observed_periods":op,"forecast_periods":pp,
                "first_onset_error_min": (mins(pp[0]["start"])-mins(op[0]["start"])) if op and pp else None,
                "last_end_error_min": (mins(pp[-1]["end"])-mins(op[-1]["end"])) if op and pp else None})
    amount_hits = amount_misses = amount_false = 0
    for (course, date), g in groups.items():
        common = {h:r for h,r in g.items() if r["observed_mm"] is not None}
        obs = {h for h,r in common.items() if r["observed_mm"] > .1}
        pred = {h for h,r in common.items() if r["amount_mm"] is not None and r["amount_mm"] > .1}
        amount_hits += len(obs & pred); amount_misses += len(obs - pred); amount_false += len(pred - obs)
    return {"n":len(pairs), "probability_n":len(prob_pairs), "brier":brier,
        "amount_n":len(amount_pairs),
        "amount_mae_mm":sum(abs(x) for x in errors)/len(errors) if errors else None,
        "amount_rmse_mm":math.sqrt(sum(x*x for x in errors)/len(errors)) if errors else None,
        "amount_bias_mm":sum(errors)/len(errors) if errors else None,
        "wet_amount_n":len(wet_errors),
        "wet_amount_mae_mm":sum(abs(x) for x in wet_errors)/len(wet_errors) if wet_errors else None,
        "wet_amount_rmse_mm":math.sqrt(sum(x*x for x in wet_errors)/len(wet_errors)) if wet_errors else None,
        "wet_amount_bias_mm":sum(wet_errors)/len(wet_errors) if wet_errors else None,
        "probability_event_hits":hits,"probability_event_misses":misses,"probability_event_false_alarms":false,
        "probability_event_pod":hits/(hits+misses) if hits+misses else None,
        "probability_event_far":false/(hits+false) if hits+false else None,
        "probability_event_csi":hits/(hits+misses+false) if hits+misses+false else None,
        "amount_event_hits":amount_hits,"amount_event_misses":amount_misses,"amount_event_false_alarms":amount_false,
        "amount_event_pod":amount_hits/(amount_hits+amount_misses) if amount_hits+amount_misses else None,
        "amount_event_far":amount_false/(amount_hits+amount_false) if amount_hits+amount_false else None,
        "amount_event_csi":amount_hits/(amount_hits+amount_misses+amount_false) if amount_hits+amount_misses+amount_false else None,
        "event_cases":len(timing),"event_timing":timing}

def coverage(rows):
    by_hour = defaultdict(set); by_source = defaultdict(set)
    for r in rows:
        if r["probability"] is not None or r["amount_mm"] is not None:
            by_hour[(r["version"],r["course"],r["date"],r["issue_date"],r["lead_days"],r["hour"])].add(r["source"])
            by_source[(r["version"],r["source"])].add((r["course"],r["date"],r["issue_date"],r["lead_days"],r["hour"]))
    hours = defaultdict(list)
    for (version, course, date, issue_date, lead_days, hour), sources in by_hour.items():
        hours[version].append({"course":course,"date":date,"issue_date":issue_date,"lead_days":lead_days,"hour":hour,"source_count":len(sources),"sources":sorted(sources)})
    return {"hourly_source_coverage":{v:sorted(x,key=lambda z:(z["course"],z["date"],z["issue_date"],int(z["lead_days"]),z["hour"])) for v,x in hours.items()},
            "source_valid_hour_counts":{f"{v}|{s}":len(x) for (v,s),x in sorted(by_source.items())}}

def compare(path, probability_threshold):
    rows = load_rows(path)
    versions = sorted({r["version"] for r in rows})
    report = {"input":str(path),"hours":"06:00–18:00","probability_threshold_pct":probability_threshold,
              "versions":{},"coverage":coverage(rows),"source_scores":{}}
    for version in versions:
        subset=[r for r in rows if r["version"]==version]
        report["versions"][version] = scores(subset, probability_threshold, "FUSED")
        source_names=sorted({r["source"] for r in subset if r["source"].upper() not in {"FUSED","PWA","FUSION"}})
        report["source_scores"][version]={name:scores(subset, probability_threshold, name) for name in source_names}
    report["threshold_sensitivity"] = {str(t): {v: scores([r for r in rows if r["version"]==v], t, "FUSED") for v in versions} for t in (30.0,50.0,70.0)}
    if len(versions) != 2:
        report["warning"] = "Paired before/after comparison requires exactly two version labels in the same CSV."
    return report

def main():
    p=argparse.ArgumentParser()
    p.add_argument("csv")
    p.add_argument("--probability-threshold",type=float,default=50.0)
    p.add_argument("--output",default="stage22k-rainfall-report.json")
    a=p.parse_args()
    result=compare(a.csv,a.probability_threshold)
    Path(a.output).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"output":a.output,"versions":list(result["versions"]),"warning":result.get("warning"),
                      "coverage_versions":list(result["coverage"]["hourly_source_coverage"])},ensure_ascii=False,indent=2))
if __name__=="__main__": main()
