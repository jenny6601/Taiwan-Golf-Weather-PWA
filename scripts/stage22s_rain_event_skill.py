#!/usr/bin/env python3
"""Evaluate archived source forecasts against observed CWA rain episodes."""
from __future__ import annotations
import argparse,gzip,json,math
from collections import defaultdict
from datetime import date,datetime,time,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
try:\n    from scripts.stage22_rain_observations import build_actual_hourly, normalize_course_name\nexcept ModuleNotFoundError:\n    from stage22_rain_observations import build_actual_hourly, normalize_course_name
TZ=ZoneInfo("Asia/Taipei")
SOURCES=("ECMWF IFS","NOAA GFS","DWD ICON","JMA GSM","Canada GEM","ECMWF AIFS","Visual Crossing","Foreca")
THRESHOLDS=(20,30,40,50,60,70,80)
def read_gz(p):
 with gzip.open(p,"rt",encoding="utf-8") as f:return json.load(f)
def intervals(hours,threshold):
 wet=sorted(h for h,v in hours.items() if isinstance(v,(int,float)) and math.isfinite(v) and v>threshold)
 if not wet:return []
 out=[];start=prev=wet[0]
 for h in wet[1:]:
  if h!=prev+1:out.append((start,prev));start=h
  prev=h
 out.append((start,prev));return out
def event_counts(actual,predicted):
 candidates=[]
 for i,a in enumerate(actual):
  for j,p in enumerate(predicted):
   if max(a[0],p[0])<=min(a[1],p[1]):
    candidates.append((min(a[1],p[1])-max(a[0],p[0])+1,i,j))
 ua=set();up=set();hits=0
 for _,i,j in sorted(candidates,reverse=True):
  if i not in ua and j not in up:hits+=1;ua.add(i);up.add(j)
 return hits,len(actual)-hits,len(predicted)-hits
def main():
 ap=argparse.ArgumentParser();ap.add_argument("--history-dir",default="history");ap.add_argument("--as-of",default="2026-12-02");ap.add_argument("--window-days",type=int,default=60);ap.add_argument("--output",default="artifacts/stage22s-event-skill.json");args=ap.parse_args()
 root=Path(args.history_dir);asof=date.fromisoformat(args.as_of);cutoff=asof-timedelta(days=args.window_days-1)
 actual=build_actual_hourly(root/"observations",asof,args.window_days)
 stats=defaultdict(lambda:{"hn":0,"hh":0,"hm":0,"hf":0,"aw":0,"pw":0,"an":0,"pn":0,"eh":0,"em":0,"ef":0,"v":set(),"prob":{str(t):{"n":0,"hit":0,"miss":0,"false_alarm":0,"actual_wet":0} for t in THRESHOLDS}})
 vintage_n=0;course_days=0
 for path in sorted((root/"forecasts").glob("*.json.gz")):
  try:archive=read_gz(path);issue=date.fromisoformat(archive["issue_date"])
  except Exception:continue
  if issue<cutoff:continue
  vintage=str(archive.get("issue_date",path.stem));vintage_n+=1
  for cname,course in (archive.get("courses") or {}).items():
   ck=normalize_course_name(cname)
   for vd,day in (course.get("valid_dates") or {}).items():
    try:valid=date.fromisoformat(vd);lead=int(day.get("lead_days"))
    except Exception:continue
    if valid>=asof or not 1<=lead<=16:continue
    obs=actual.get(ck,{})
    ah={h:float(v["precip_mm"]) for (d,h),v in obs.items() if d==vd}
    if not ah:continue
    course_days+=1
    for source,rows in (day.get("sources") or {}).items():
     if source not in SOURCES:continue
     pred={};probs={}
     for row in rows or []:
      try:fh=int(str(row.get("time",""))[:2])
      except Exception:continue
      if source=="Visual Crossing":
       if not 5<=fh<=17:continue
       rh=fh
      else:
       if not 6<=fh<=18:continue
       rh=fh-1
      mm=row.get("precip_mm")
      if isinstance(mm,(int,float)) and math.isfinite(mm):pred[rh]=float(mm)
      pr=row.get("precip_probability_pct")
      if isinstance(pr,(int,float)) and math.isfinite(pr):probs[rh]=max(0,min(100,float(pr)))
     keys=set(ah)&set(pred)
     if not keys:continue
     s=stats[(source,lead)];s["v"].add(vintage);s["hn"]+=len(keys)
     for h in keys:
      wet=ah[h]>0.1;forecast=pred[h]>0.1;s["aw"]+=int(wet);s["pw"]+=int(forecast)
      if wet and forecast:s["hh"]+=1
      elif wet:s["hm"]+=1
      elif forecast:s["hf"]+=1
      if h in probs:
       for t in THRESHOLDS:
        q=s["prob"][str(t)];q["n"]+=1;f=probs[h]>=t
        if wet:q["actual_wet"]+=1
        if wet and f:q["hit"]+=1
        elif wet:q["miss"]+=1
        elif f:q["false_alarm"]+=1
     ae=intervals({h:ah[h] for h in keys},0.1);pe=intervals({h:pred[h] for h in keys},0.1)
     hit,miss,fa=event_counts(ae,pe);s["an"]+=len(ae);s["pn"]+=len(pe);s["eh"]+=hit;s["em"]+=miss;s["ef"]+=fa
 result={}
 for (source,lead),s in sorted(stats.items(),key=lambda x:(x[0][1],x[0][0])):
  hd=s["hh"]+s["hm"]+s["hf"];ed=s["eh"]+s["em"]+s["ef"]
  probs={}
  for t,q in s["prob"].items():
   den=q["hit"]+q["miss"]+q["false_alarm"]
   probs[t]={**q,"POD":round(q["hit"]/(q["hit"]+q["miss"]),4) if q["hit"]+q["miss"] else None,"FAR":round(q["false_alarm"]/(q["hit"]+q["false_alarm"]),4) if q["hit"]+q["false_alarm"] else None,"CSI":round(q["hit"]/den,4) if den else None}
  result.setdefault(str(lead),{})[source]={"paired_hour_count":s["hn"],"distinct_vintage_count":len(s["v"]),
   "hourly":{"hit":s["hh"],"miss":s["hm"],"false_alarm":s["hf"],"actual_wet_hours":s["aw"],"predicted_wet_hours":s["pw"],"POD":round(s["hh"]/(s["hh"]+s["hm"]),4) if s["hh"]+s["hm"] else None,"FAR":round(s["hf"]/(s["hh"]+s["hf"]),4) if s["hh"]+s["hf"] else None,"CSI":round(s["hh"]/hd,4) if hd else None},
   "events":{"actual_event_opportunities":s["an"],"predicted_event_opportunities":s["pn"],"hit":s["eh"],"miss":s["em"],"false_alarm":s["ef"],"POD":round(s["eh"]/(s["eh"]+s["em"]),4) if s["eh"]+s["em"] else None,"FAR":round(s["ef"]/(s["eh"]+s["ef"]),4) if s["eh"]+s["ef"] else None,"CSI":round(s["eh"]/ed,4) if ed else None},"probability_threshold_sensitivity":probs}
 report={"schema_version":1,"stage":"22S","as_of":args.as_of,"window_days":args.window_days,"forecast_vintage_file_count":vintage_n,"course_day_observation_pairs":course_days,"wet_threshold_mm_strictly_greater_than":0.1,"rain_hour_alignment":"Visual Crossing row time; all other sources row time minus one hour","event_definition":"consecutive paired wet hours per course/date; one-to-one event match requires at least one overlapping paired wet hour","source_lead_metrics":result,"guardrails":{"source_ranking_permitted":False,"production_weights_changed":False,"independent_synoptic_event_count_claimed":False,"small_samples_must_be_flagged":True}}
 out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 print(json.dumps({"stage":"22S","forecast_vintages":vintage_n,"course_day_pairs":course_days,"lead_groups":len(result),"source_lead_groups":sum(map(len,result.values())),"output":str(out)},ensure_ascii=False))
if __name__=="__main__":main()
