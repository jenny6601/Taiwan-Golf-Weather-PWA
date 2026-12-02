#!/usr/bin/env python3
"""Build paired Stage 22K rows from immutable forecast/CWA archives.

VC before uses its stored timestamp as-is. VC after shifts its hourly
accumulation timestamp forward by one valid hour. Other sources are unchanged.
This is an offline analysis tool and never writes production data.
"""
from __future__ import annotations
import argparse,csv,gzip,json
from collections import defaultdict
from datetime import datetime,timedelta
from pathlib import Path
from statistics import median
from zoneinfo import ZoneInfo
TZ=ZoneInfo("Asia/Taipei")
HOURS=range(6,19)
def read_json(path):
 with gzip.open(path,"rt",encoding="utf-8") as f:return json.load(f)
def read_jsonl(path):
 with gzip.open(path,"rt",encoding="utf-8") as f:
  for line in f:
   if line.strip():
    try:yield json.loads(line)
    except json.JSONDecodeError:continue
def parse_dt(v):
 if not v:return None
 try:
  d=datetime.fromisoformat(str(v).replace("Z","+00:00"))
  return d.replace(tzinfo=TZ) if d.tzinfo is None else d.astimezone(TZ)
 except Exception:return None
def build_actual(obs_dir):
 samples=defaultdict(lambda:defaultdict(dict))
 for path in sorted(Path(obs_dir).glob("*.jsonl.gz")):
  for snap in read_jsonl(path):
   if int(snap.get("snapshot_schema_version",1))<2:continue
   for cid,item in (snap.get("courses") or {}).items():
    if item.get("quality_status")!="passed":continue
    station=item.get("station_code");distance=item.get("distance_km")
    if not station or distance is None or float(distance)>15:continue
    stamp=parse_dt(item.get("station_observed_at"))
    if not stamp:continue
    hour=(stamp-timedelta(minutes=1)).hour
    key=(stamp.date().isoformat(),hour,str(station))
    samples[str(cid)][key][stamp.isoformat()]={"at":stamp,"mm10":item.get("precipitation_10m_mm"),"mm1h":item.get("precipitation_1h_mm")}
 actual=defaultdict(dict)
 for cid,groups in samples.items():
  by_hour=defaultdict(list)
  for (day,hour,station),vals in groups.items():
   ten=[v for v in vals.values() if isinstance(v["mm10"],(int,float)) and v["mm10"]>=0]
   if len(ten)>=6:
    by_hour[(day,hour)].append((sum(v["mm10"] for v in ten),len(ten),station,"sum_10min"));continue
   end=datetime.fromisoformat(day).replace(tzinfo=TZ)+timedelta(hours=hour+1)
   one=[v for v in vals.values() if isinstance(v["mm1h"],(int,float)) and v["mm1h"]>=0 and abs((v["at"]-end).total_seconds())<=900]
   if one:
    chosen=min(one,key=lambda v:abs((v["at"]-end).total_seconds()))
    by_hour[(day,hour)].append((chosen["mm1h"],1,station,"rolling_1h_fallback"))
  for key,candidates in by_hour.items():
   chosen=sorted(candidates,key=lambda x:(x[3]!="sum_10min",-x[1]))[0]
   actual[cid][key]={"observed_mm":chosen[0],"observation_samples":chosen[1],"station_code":chosen[2],"observation_method":chosen[3]}
 return actual
def mapped_hour(source,raw_hour,version):
 return raw_hour+(1 if source.casefold()=="visual crossing" and version=="after" else 0)
def extract(forecast_dir,obs_dir,output):
 actual=build_actual(obs_dir);rows=[]
 forecast_files=sorted(Path(forecast_dir).glob("*.json.gz"))
 for path in forecast_files:
  archive=read_json(path);issue=archive.get("issue_date") or path.name.split(".")[0]
  for course_name,course in (archive.get("courses") or {}).items():
   cid=str(course.get("course_id") or "")
   if not cid:continue
   for valid_date,day in (course.get("valid_dates") or {}).items():
    lead=str(day.get("lead_days",""))
    for source,hour_rows in (day.get("sources") or {}).items():
     for item in hour_rows or []:
      raw=str(item.get("time") or "")
      try:raw_hour=int(raw[:2])
      except Exception:continue
      if source.casefold()=="visual crossing":
       if raw_hour<5 or raw_hour>17:continue
      elif raw_hour not in HOURS:continue
      for version in ("before","after"):
       valid_hour=mapped_hour(source,raw_hour,version)
       if valid_hour not in HOURS:continue
       obs=actual.get(cid,{}).get((valid_date,valid_hour))
       if obs is None:continue
       rows.append({"course":course_name,"course_id":cid,"date":valid_date,"issue_date":issue,"lead_days":lead,
        "hour":f"{valid_hour:02d}:00","version":version,"source":source,
        "probability":item.get("precip_probability_pct"),"amount_mm":item.get("precip_mm"),
        "observed_mm":obs["observed_mm"],"observation_samples":obs["observation_samples"],
        "station_code":obs["station_code"],"observation_method":obs["observation_method"],"raw_source_time":raw})
 by_key=defaultdict(list)
 for r in rows:by_key[tuple(r[k] for k in ("course","course_id","date","issue_date","lead_days","hour","version"))].append(r)
 for key,group in by_key.items():
  probs=[float(x["probability"]) for x in group if isinstance(x["probability"],(int,float))]
  amounts=[float(x["amount_mm"]) for x in group if isinstance(x["amount_mm"],(int,float))]
  if not probs and not amounts:continue
  first=group[0]
  rows.append({**{k:first[k] for k in ("course","course_id","date","issue_date","lead_days","hour","version")},
   "source":"AVAILABLE_SOURCE_MEDIAN_CONTROL","probability":median(probs) if probs else None,
   "amount_mm":median(amounts) if amounts else None,"observed_mm":first["observed_mm"],
   "observation_samples":first["observation_samples"],"station_code":first["station_code"],
   "observation_method":first["observation_method"],"source_count":len(group)})
 fields=["course","course_id","date","issue_date","lead_days","hour","version","source","probability","amount_mm",
  "observed_mm","observation_samples","station_code","observation_method","raw_source_time","source_count"]
 with open(output,"w",newline="",encoding="utf-8") as f:
  w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
 print(json.dumps({"output":str(output),"rows":len(rows),"forecast_vintages":len(forecast_files),
  "courses":len({r["course_id"] for r in rows}),"dates":len({r["date"] for r in rows}),
  "versions":sorted({r["version"] for r in rows}),"sources":sorted({r["source"] for r in rows})},ensure_ascii=False,indent=2))
if __name__=="__main__":
 p=argparse.ArgumentParser();p.add_argument("--forecasts-dir",required=True);p.add_argument("--observations-dir",required=True);p.add_argument("--output",default="stage22k-paired-rainfall.csv")
 a=p.parse_args();extract(a.forecasts_dir,a.observations_dir,a.output)
