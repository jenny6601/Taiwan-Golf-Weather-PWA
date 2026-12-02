#!/usr/bin/env python3
"""Score rainfall skill at regional-event level to avoid treating one storm across many courses as independent events."""
from __future__ import annotations
import argparse,gzip,json,math
from collections import defaultdict
from datetime import date,timedelta
from pathlib import Path

try:
    from scripts.stage22_rain_observations import build_actual_hourly, normalize_course_name
except ModuleNotFoundError:
    from stage22_rain_observations import build_actual_hourly, normalize_course_name

SOURCES=("ECMWF IFS","NOAA GFS","DWD ICON","JMA GSM","Canada GEM","ECMWF AIFS","Visual Crossing","Foreca")
WET=0.1

def read_gz(path):
    with gzip.open(path,"rt",encoding="utf-8") as handle:
        return json.load(handle)

def course_episodes(hours_by_course, threshold=WET):
    episodes=[]
    for course,hours in hours_by_course.items():
        wet=sorted(h for h,value in hours.items() if value>threshold)
        if not wet: continue
        start=previous=wet[0]
        for hour in wet[1:]:
            if hour!=previous+1:
                episodes.append({"course":course,"start":start,"end":previous})
                start=hour
            previous=hour
        episodes.append({"course":course,"start":start,"end":previous})
    return episodes

def cluster_regional(episodes, merge_gap=2):
    by_date=defaultdict(list)
    for episode in episodes:
        by_date[episode["date"]].append(episode)
    windows=[]
    for day,items in sorted(by_date.items()):
        items=sorted(items,key=lambda x:(x["start"],x["end"],x["course"]))
        clusters=[]
        for item in items:
            if not clusters or item["start"]>clusters[-1]["end"]+merge_gap:
                clusters.append({"date":day,"start":item["start"],"end":item["end"],"courses":{item["course"]}})
            else:
                c=clusters[-1];c["start"]=min(c["start"],item["start"]);c["end"]=max(c["end"],item["end"]);c["courses"].add(item["course"])
        for c in clusters:
            windows.append({**c,"courses":sorted(c["courses"])})
    return windows

def interval_gap(a,b):
    if a["end"]<b["start"]: return b["start"]-a["end"]
    if b["end"]<a["start"]: return a["start"]-b["end"]
    return 0

def match_windows(actual,forecast,max_gap=2):
    candidates=[]
    for i,a in enumerate(actual):
        for j,f in enumerate(forecast):
            if a["date"]!=f["date"]: continue
            gap=interval_gap(a,f)
            if gap<=max_gap:
                candidates.append((gap,abs(f["start"]-a["start"]),i,j))
    used_a=set();used_f=set();matches=[]
    for gap,_,i,j in sorted(candidates):
        if i in used_a or j in used_f: continue
        used_a.add(i);used_f.add(j)
        ac=set(actual[i]["courses"]);fc=set(forecast[j]["courses"])
        matches.append({"gap_hours":gap,"start_offset_hours":forecast[j]["start"]-actual[i]["start"],
                        "course_coverage":len(ac&fc)/len(ac) if ac else None,
                        "actual_course_count":len(ac),"forecast_course_count":len(fc)})
    return matches,len(actual)-len(used_a),len(forecast)-len(used_f)

def build_report(history_dir,as_of,window_days=60,merge_gap=2,max_gap=2):
    actual=build_actual_hourly(history_dir/"observations",as_of,window_days)
    cutoff=as_of-timedelta(days=window_days-1)
    grouped={}
    vintage_count=0
    for path in sorted((history_dir/"forecasts").glob("*.json.gz")):
        try:
            archive=read_gz(path);issue=date.fromisoformat(archive["issue_date"])
        except Exception: continue
        if issue<cutoff: continue
        vintage_count+=1
        for course_name,course in (archive.get("courses") or {}).items():
            ck=normalize_course_name(course_name)
            obs=actual.get(ck,{})
            for valid_date,day in (course.get("valid_dates") or {}).items():
                try:
                    valid=date.fromisoformat(valid_date);lead=int(day.get("lead_days"))
                except Exception: continue
                if valid>=as_of or not 1<=lead<=16: continue
                observed={h:float(v["precip_mm"]) for (d,h),v in obs.items() if d==valid_date}
                if not observed: continue
                for source,rows in (day.get("sources") or {}).items():
                    if source not in SOURCES: continue
                    key=(source,lead,valid_date,str(archive.get("issue_date",path.stem)))
                    group=grouped.setdefault(key,{"actual":{},"forecast":{},"paired_hours":0})
                    a_map=group["actual"].setdefault(ck,{})
                    f_map=group["forecast"].setdefault(ck,{})
                    for row in rows or []:
                        try: fh=int(str(row.get("time",""))[:2])
                        except Exception: continue
                        if source=="Visual Crossing":
                            rh=fh if 5<=fh<=17 else None
                        else:
                            rh=fh-1 if 6<=fh<=18 else None
                        if rh is None or rh not in observed: continue
                        mm=row.get("precip_mm")
                        if isinstance(mm,(int,float)) and math.isfinite(mm):
                            a_map[rh]=observed[rh];f_map[rh]=float(mm);group["paired_hours"]+=1
    stats=defaultdict(lambda:{"actual_events":0,"forecast_events":0,"hit":0,"miss":0,"false_alarm":0,
                              "coverage":[],"offsets":[],"paired_hours":0,"course_pairs":0,"vintages":set(),
                              "event_dates":set(),"event_signatures":set(),"valid_dates":set()})
    for (source,lead,valid_date,vintage),g in grouped.items():
        a_eps=course_episodes(g["actual"]);f_eps=course_episodes(g["forecast"])
        a_eps=[{**e,"date":valid_date} for e in a_eps]
        f_eps=[{**e,"date":valid_date} for e in f_eps]
        a_windows=cluster_regional(a_eps,merge_gap)
        f_windows=cluster_regional(f_eps,merge_gap)
        matches,miss,fa=match_windows(a_windows,f_windows,max_gap)
        s=stats[(source,lead)]
        s["actual_events"]+=len(a_windows);s["forecast_events"]+=len(f_windows)
        s["hit"]+=len(matches);s["miss"]+=miss;s["false_alarm"]+=fa
        s["coverage"].extend(m["course_coverage"] for m in matches if m["course_coverage"] is not None)
        s["offsets"].extend(m["start_offset_hours"] for m in matches)
        s["paired_hours"]+=g["paired_hours"];s["course_pairs"]+=len(g["actual"]);s["vintages"].add(vintage);s["valid_dates"].add(valid_date)
        for w in a_windows:
            s["event_dates"].add(valid_date)
            s["event_signatures"].add((valid_date,w["start"],w["end"],tuple(w["courses"])))
    result={}
    for (source,lead),s in sorted(stats.items(),key=lambda x:(x[0][1],x[0][0])):
        den=s["hit"]+s["miss"]+s["false_alarm"]
        result.setdefault(str(lead),{})[source]={
            "paired_hour_count":s["paired_hours"],"course_date_pairs":s["course_pairs"],
            "distinct_forecast_vintages":len(s["vintages"]),"forecast_vintage_dates":sorted(s["vintages"]),"paired_valid_dates":sorted(s["valid_dates"]),
            "independent_observed_regional_windows":len(s["event_signatures"]),
            "observed_wet_event_dates":len(s["event_dates"]),
            "regional_events":{"hit":s["hit"],"miss":s["miss"],"false_alarm":s["false_alarm"],
                "POD":round(s["hit"]/(s["hit"]+s["miss"]),4) if s["hit"]+s["miss"] else None,
                "FAR":round(s["false_alarm"]/(s["hit"]+s["false_alarm"]),4) if s["hit"]+s["false_alarm"] else None,
                "CSI":round(s["hit"]/den,4) if den else None},
            "matched_event_course_coverage_pct":round(100*sum(s["coverage"])/len(s["coverage"]),1) if s["coverage"] else None,
            "matched_event_mean_start_offset_hours":round(sum(s["offsets"])/len(s["offsets"]),2) if s["offsets"] else None}
    return {"schema_version":1,"stage":"22U","as_of":as_of.isoformat(),"window_days":window_days,
            "forecast_vintage_files_seen":vintage_count,"wet_threshold_mm_strictly_greater_than":WET,
            "regional_merge_gap_hours":merge_gap,"regional_match_tolerance_hours":max_gap,
            "regional_event_definition":"same-date course wet episodes clustered when start is within merge_gap_hours of current window end",
            "interpretation_limits":{"regional_windows_are_synoptic_events":False,
              "repeated_forecast_vintages_are_independent_storms":False,
              "source_ranking_or_weight_change_permitted":False},
            "source_lead_metrics":result}

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--history-dir",default="history");ap.add_argument("--as-of",default="2026-12-02")
    ap.add_argument("--window-days",type=int,default=60);ap.add_argument("--merge-gap-hours",type=int,default=2)
    ap.add_argument("--match-tolerance-hours",type=int,default=2);ap.add_argument("--output",default="artifacts/stage22u-regional-event-skill.json")
    a=ap.parse_args()
    if a.window_days<1 or a.merge_gap_hours<0 or a.match_tolerance_hours<0: ap.error("invalid window or gap")
    report=build_report(Path(a.history_dir),date.fromisoformat(a.as_of),a.window_days,a.merge_gap_hours,a.match_tolerance_hours)
    out=Path(a.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({"stage":"22U","lead_groups":len(report["source_lead_metrics"]),
      "source_lead_groups":sum(map(len,report["source_lead_metrics"].values())),"forecast_vintage_files_seen":report["forecast_vintage_files_seen"],
      "output":str(out)},ensure_ascii=False))
if __name__=="__main__":main()
