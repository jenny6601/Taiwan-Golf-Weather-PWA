#!/usr/bin/env python3
"""Deterministic, archive-rebuilt ledger of independent observed rainfall events."""
from __future__ import annotations
import argparse, gzip, hashlib, json, math
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path
from scripts.stage22_rain_observations import build_actual_hourly, normalize_course_name
from scripts.stage22u_regional_rain_event_skill import SOURCES, WET, read_gz, course_episodes, cluster_regional, match_windows

def event_id(window):
    raw="|".join([window["date"],str(window["start"]),str(window["end"]),",".join(sorted(window["courses"]))])
    return "rain-"+hashlib.sha256(raw.encode()).hexdigest()[:16]

def build_ledger(history_dir, as_of, window_days=365, merge_gap=2, tolerance=2):
    actual=build_actual_hourly(history_dir/"observations",as_of,window_days)
    cutoff=as_of-timedelta(days=window_days-1)
    # The event catalogue is observation-led: one regional event ID regardless of
    # how many courses or forecast vintages describe it.
    by_day=defaultdict(dict)
    for course,hours in actual.items():
        for (day,hour),row in hours.items():
            if date.fromisoformat(day)<cutoff or date.fromisoformat(day)>=as_of: continue
            by_day[day].setdefault(course,{})[hour]=float(row["precip_mm"])
    catalog={}
    actual_by_day={}
    for day,courses in sorted(by_day.items()):
        eps=[{**e,"date":day} for e in course_episodes(courses,WET)]
        wins=cluster_regional(eps,merge_gap)
        actual_by_day[day]=wins
        for w in wins:
            eid=event_id(w)
            catalog[eid]={"event_id":eid,"date":day,"start_hour":w["start"],"end_hour":w["end"],
                          "course_count":len(w["courses"]),"courses":w["courses"]}
    # For each source/lead/event, retain one forecast vintage only. Earliest issue
    # date is the first-available forecast at that lead, avoiding repeat-vintage votes.
    candidates={}
    for path in sorted((history_dir/"forecasts").glob("*.json.gz")):
        try:
            archive=read_gz(path); issue=date.fromisoformat(archive["issue_date"])
        except Exception: continue
        for cname,course in (archive.get("courses") or {}).items():
            ck=normalize_course_name(cname)
            obs=actual.get(ck,{})
            for day,entry in (course.get("valid_dates") or {}).items():
                try: valid=date.fromisoformat(day); lead=int(entry.get("lead_days"))
                except Exception: continue
                if day not in actual_by_day or not 1<=lead<=16: continue
                for source,rows in (entry.get("sources") or {}).items():
                    if source not in SOURCES: continue
                    k=(source,lead,day)
                    old=candidates.get(k)
                    if old is None or issue<old["issue"]:
                        candidates[k]={"issue":issue,"rows":{}}
                    # Merge rows from all courses belonging to the selected issue vintage.
                    if candidates[k]["issue"]==issue:
                        rhours={}
                        for row in rows or []:
                            try: fh=int(str(row.get("time",""))[:2])
                            except Exception: continue
                            rh=fh if source=="Visual Crossing" and 5<=fh<=17 else (fh-1 if source!="Visual Crossing" and 6<=fh<=18 else None)
                            mm=row.get("precip_mm")
                            if rh is not None and isinstance(mm,(int,float)) and math.isfinite(mm):
                                rhours[rh]=float(mm)
                        candidates[k]["rows"][ck]=rhours
    scores=defaultdict(lambda:{"hit":0,"miss":0,"false_alarm":0,"matched":[],"amount_abs":[],"amount_signed":[],"events_scored":0})
    for (source,lead,day),forecast_courses in candidates.items():
        actual_courses={c:{h:float(v["precip_mm"]) for (d,h),v in vals.items() if d==day}
                        for c,vals in actual.items()}
        # Restrict both sides to course/hour pairs actually available from this source vintage.
        paired_actual={};paired_forecast={}
        for c,fr in forecast_courses["rows"].items():
            ar=actual_courses.get(c,{})
            common=set(ar)&set(fr)
            if common:
                paired_actual[c]={h:ar[h] for h in common}
                paired_forecast[c]={h:fr[h] for h in common}
        aeps=[{**e,"date":day} for e in course_episodes(paired_actual,WET)]
        feps=[{**e,"date":day} for e in course_episodes(paired_forecast,WET)]
        aw=cluster_regional(aeps,merge_gap);fw=cluster_regional(feps,merge_gap)
        matches,miss,fa=match_windows(aw,fw,tolerance)
        s=scores[(source,lead)]
        s["hit"]+=len(matches);s["miss"]+=miss;s["false_alarm"]+=fa
        s["events_scored"]+=len(aw)
        s["matched"].extend(m["course_coverage"] for m in matches if m["course_coverage"] is not None)
        for c,fr in paired_forecast.items():
            for h,fv in fr.items(): s["amount_abs"].append(abs(fv-paired_actual[c][h])); s["amount_signed"].append(fv-paired_actual[c][h])
    metrics={}
    for (source,lead),s in sorted(scores.items(),key=lambda x:(x[0][1],x[0][0])):
        den=s["hit"]+s["miss"]+s["false_alarm"]
        metrics.setdefault(str(lead),{})[source]={
            "independent_observed_events_scored":s["events_scored"],"hit":s["hit"],"miss":s["miss"],"false_alarm":s["false_alarm"],
            "POD":round(s["hit"]/(s["hit"]+s["miss"]),4) if s["hit"]+s["miss"] else None,
            "FAR":round(s["false_alarm"]/(s["hit"]+s["false_alarm"]),4) if s["hit"]+s["false_alarm"] else None,
            "CSI":round(s["hit"]/den,4) if den else None,
            "mean_matched_course_coverage_pct":round(100*sum(s["matched"])/len(s["matched"]),1) if s["matched"] else None,
            "mean_absolute_rainfall_error_mm":round(sum(s["amount_abs"])/len(s["amount_abs"]),3) if s["amount_abs"] else None,\n            "mean_rainfall_bias_mm_forecast_minus_observed":round(sum(s["amount_signed"])/len(s["amount_signed"]),3) if s["amount_signed"] else None}
    return {"schema_version":1,"stage":"22V","as_of":as_of.isoformat(),"window_days":window_days,
      "observed_independent_event_count":len(catalog),"event_catalog":sorted(catalog.values(),key=lambda x:(x["date"],x["start_hour"],x["event_id"])),
      "source_lead_metrics":metrics,
      "deduplication":{"event_identity":"SHA-256 of observed local date, regional start/end hour and sorted affected course set",
        "cross_course_samples_count_as_one_event":True,"forecast_vintages_per_source_lead_event":"earliest issue_date only",
        "rebuild_from_immutable_archive":True},
      "weight_policy":{"status":"LOCKED_NO_CHANGE","minimum_independent_events_before_review":20,
        "minimum_distinct_event_dates_before_review":10,"automatic_weight_changes":False},
      "limitations":["Regional windows are operational observed clusters, not synoptic storm IDs.",
        "Source metrics are diagnostic; no ranking or fusion weight change is authorized."]}

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--history-dir",default="history");p.add_argument("--as-of",default="2026-12-02")
    p.add_argument("--window-days",type=int,default=365);p.add_argument("--output",default="artifacts/stage22v-independent-event-ledger.json")
    a=p.parse_args()
    if a.window_days<1:p.error("window-days must be positive")
    report=build_ledger(Path(a.history_dir),date.fromisoformat(a.as_of),a.window_days)
    out=Path(a.output);out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"stage":"22V","independent_events":report["observed_independent_event_count"],
      "source_lead_groups":sum(len(x) for x in report["source_lead_metrics"].values()),"output":str(out)}))
if __name__=="__main__":main()
