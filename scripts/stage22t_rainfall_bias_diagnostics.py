#!/usr/bin/env python3
"""Diagnose amount and timing biases in archived rainfall forecasts."""
from __future__ import annotations
import argparse,gzip,json,math
from collections import defaultdict
from datetime import date,datetime,time,timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
try:\n    from scripts.stage22_rain_observations import build_actual_hourly, normalize_course_name\nexcept ModuleNotFoundError:\n    from stage22_rain_observations import build_actual_hourly, normalize_course_name
TZ=ZoneInfo("Asia/Taipei"); SOURCES=("ECMWF IFS","NOAA GFS","DWD ICON","JMA GSM","Canada GEM","ECMWF AIFS","Visual Crossing","Foreca"); WET=0.1
def read_gz(p):
 with gzip.open(p,"rt",encoding="utf-8") as f:return json.load(f)
def episodes(values):
 wet=sorted(h for h,v in values.items() if v>WET)
 if not wet:return []
 out=[];start=prev=wet[0]
 for h in wet[1:]:
  if h!=prev+1:out.append((start,prev));start=h
  prev=h
 out.append((start,prev));return out
def event_gap(a,b):
 if a[1]<b[0]:return b[0]-a[1]
 if b[1]<a[0]:return a[0]-b[1]
 return 0
def match_timing(actual,forecast,max_gap=6):
 candidates=[]
 for i,a in enumerate(actual):
  for j,f in enumerate(forecast):
   gap=event_gap(a,f)
   if gap<=max_gap:candidates.append((gap,abs(f[0]-a[0]),i,j,f[0]-a[0]))
 ua=set();uf=set();offsets=[]
 for _,__,i,j,offset in sorted(candidates):
  if i not in ua and j not in uf:ua.add(i);uf.add(j);offsets.append(offset)
 return offsets,len(actual)-len(ua),len(forecast)-len(uf)
def main():
 ap=argparse.ArgumentParser();ap.add_argument("--history-dir",default="history");ap.add_argument("--as-of",default="2026-12-02");ap.add_argument("--window-days",type=int,default=60);ap.add_argument("--event-match-gap-hours",type=int,default=6);ap.add_argument("--output",default="artifacts/stage22t-rainfall-bias.json");args=ap.parse_args()
 root=Path(args.history_dir);asof=date.fromisoformat(args.as_of);cutoff=asof-timedelta(days=args.window_days-1)
 actual=build_actual_hourly(root/"observations",asof,args.window_days)
 stats=defaultdict(lambda:{"n":0,"err":0.0,"abs":0.0,"sq":0.0,"over":0,"under":0,"wn":0,"werr":0.0,"wabs":0.0,"wover":0,"wunder":0,"hit":0,"miss":0,"fa":0,"an":0,"fn":0,"eh":0,"em":0,"ef":0,"offsets":[],"v":set(),"cd":0})
 vintages=0
 for path in sorted((root/"forecasts").glob("*.json.gz")):
  try:archive=read_gz(path);issue=date.fromisoformat(archive["issue_date"])
  except Exception:continue
  if issue<cutoff:continue
  vintage=str(archive.get("issue_date",path.stem));vintages+=1
  for cname,course in (archive.get("courses") or {}).items():
   ck=normalize_course_name(cname)
   for vd,day in (course.get("valid_dates") or {}).items():
    try:valid=date.fromisoformat(vd);lead=int(day.get("lead_days"))
    except Exception:continue
    if valid>=asof or not 1<=lead<=16:continue
    obs=actual.get(ck,{})
    ah={h:float(v["precip_mm"]) for (d,h),v in obs.items() if d==vd}
    if not ah:continue
    for source,rows in (day.get("sources") or {}).items():
     if source not in SOURCES:continue
     forecast={}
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
      if isinstance(mm,(int,float)) and math.isfinite(mm):forecast[rh]=float(mm)
     keys=set(ah)&set(forecast)
     if not keys:continue
     s=stats[(source,lead)];s["v"].add(vintage);s["cd"]+=1
     a_pair={h:ah[h] for h in keys};f_pair={h:forecast[h] for h in keys}
     for h in keys:
      a=a_pair[h];f=f_pair[h];e=f-a;s["n"]+=1;s["err"]+=e;s["abs"]+=abs(e);s["sq"]+=e*e;s["over"]+=int(e>0.05);s["under"]+=int(e< -0.05)
      aw=a>WET;fw=f>WET
      if aw and fw:s["hit"]+=1
      elif aw:s["miss"]+=1
      elif fw:s["fa"]+=1
      if aw:s["wn"]+=1;s["werr"]+=e;s["wabs"]+=abs(e);s["wover"]+=int(e>0.05);s["wunder"]+=int(e< -0.05)
     ae=episodes(a_pair);fe=episodes(f_pair);offsets,miss,fa=match_timing(ae,fe,args.event_match_gap_hours)
     s["an"]+=len(ae);s["fn"]+=len(fe);s["eh"]+=len(offsets);s["em"]+=miss;s["ef"]+=fa;s["offsets"].extend(offsets)
 result={}
 for (source,lead),s in sorted(stats.items(),key=lambda x:(x[0][1],x[0][0])):
  n=s["n"];wn=s["wn"];o=s["offsets"];den=s["hit"]+s["miss"]+s["fa"]
  result.setdefault(str(lead),{})[source]={"paired_hour_count":n,"course_day_pairs":s["cd"],"distinct_vintage_count":len(s["v"]),
   "all_hours":{"MAE_mm":round(s["abs"]/n,3) if n else None,"RMSE_mm":round(math.sqrt(s["sq"]/n),3) if n else None,"Bias_forecast_minus_actual_mm":round(s["err"]/n,3) if n else None,"overforecast_hour_count":s["over"],"underforecast_hour_count":s["under"]},
   "observed_wet_hours":{"count":wn,"MAE_mm":round(s["wabs"]/wn,3) if wn else None,"Bias_forecast_minus_actual_mm":round(s["werr"]/wn,3) if wn else None,"overforecast_count":s["wover"],"underforecast_count":s["wunder"]},
   "wet_detection":{"hit":s["hit"],"miss":s["miss"],"false_alarm":s["fa"],"POD":round(s["hit"]/(s["hit"]+s["miss"]),4) if s["hit"]+s["miss"] else None,"FAR":round(s["fa"]/(s["hit"]+s["fa"]),4) if s["hit"]+s["fa"] else None,"CSI":round(s["hit"]/den,4) if den else None},
   "event_timing":{"actual_event_opportunities":s["an"],"forecast_event_opportunities":s["fn"],"matched_events_within_gap":len(o),"unmatched_actual_events":s["em"],"unmatched_forecast_events":s["ef"],"mean_start_offset_hours":round(sum(o)/len(o),2) if o else None,"median_start_offset_hours":sorted(o)[len(o)//2] if o else None,"early_count":sum(x<0 for x in o),"on_time_count":sum(x==0 for x in o),"late_count":sum(x>0 for x in o),"matching_tolerance_hours":args.event_match_gap_hours}}
 report={"schema_version":1,"stage":"22T","as_of":args.as_of,"window_days":args.window_days,"forecast_vintage_file_count":vintages,"wet_threshold_mm_strictly_greater_than":WET,"hour_alignment":"Visual Crossing row hour; other sources row hour minus one","bias_sign":"positive = overforecast; negative = underforecast","event_timing_sign":"negative = early; positive = late","source_lead_diagnostics":result,"guardrails":{"no_source_ranking":True,"no_weight_changes":True,"no_production_changes":True,"small_wet_samples_must_be_flagged":True}}
 out=Path(args.output);out.parent.mkdir(parents=True,exist_ok=True);out.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
 print(json.dumps({"stage":"22T","forecast_vintages":vintages,"source_lead_groups":sum(map(len,result.values())),"output":str(out)},ensure_ascii=False))
if __name__=="__main__":main()
