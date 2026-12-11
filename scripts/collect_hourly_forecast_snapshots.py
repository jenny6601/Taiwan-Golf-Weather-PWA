#!/usr/bin/env python3
"""Read-only hourly forecast snapshot pilot for five Taiwan golf courses."""
from __future__ import annotations
import json, os
from datetime import datetime
from pathlib import Path
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")
COURSES = {
    "礁溪": {"course_id":"JIAOXI","lat":24.8389,"lon":121.7389},
    "東方": {"course_id":"TWG018","lat":25.0381,"lon":121.3614},
    "美麗華": {"course_id":"TWG006","lat":25.0758,"lon":121.3411},
    "林口": {"course_id":"TWG007","lat":25.0714,"lon":121.3719},
    "大溪": {"course_id":"TWG023","lat":24.8472,"lon":121.2811},
}
BASE="https://raw.githubusercontent.com/jenny6601/Taiwan-Golf-Weather-PWA"
SOURCES={
 "PWA_models":(f"{BASE}/course-cache/index.json",f"{BASE}/course-cache/"),
 "Visual_Crossing":(f"{BASE}/visual-crossing-cache/index.json",f"{BASE}/visual-crossing-cache/"),
 "Foreca":(f"{BASE}/foreca-cache/index.json",f"{BASE}/foreca-cache/"),
}
HOURS={f"{h:02d}:00" for h in range(6,19)}

def get_json(url):
    req=Request(url,headers={"User-Agent":"Taiwan-Golf-Weather-Hourly-Validation/1.0","Accept":"application/json","Cache-Control":"no-cache"})
    with urlopen(req,timeout=40) as r: return json.loads(r.read().decode("utf-8"))

def parse_time(value):
    if not value:return None
    try:
        dt=datetime.fromisoformat(str(value).replace("Z","+00:00"))
        return dt.replace(tzinfo=TZ) if dt.tzinfo is None else dt
    except (TypeError,ValueError):return None

def course_entry(index,base,name):
    rel=(index.get("courses") or {}).get(name)
    if not rel:raise RuntimeError(f"index missing course {name}")
    entry=(get_json(base+rel).get("courses") or {}).get(name)
    if not isinstance(entry,dict):raise RuntimeError(f"payload missing course {name}")
    return entry

def normalize_models(entry,day):
    result={}
    rows=((entry.get("dates") or {}).get(day,{ }).get("modelRows") or {})
    for model,items in rows.items():
        result[model]=[]
        for r in items or []:
            clock=str(r.get("time",""))[:5]
            if clock in HOURS:
                result[model].append({
                  "valid_time_local":f"{day}T{clock}:00+08:00",
                  "temperature_c":r.get("temp"),"feels_like_c":r.get("feel"),
                  "precipitation_probability_pct":r.get("rain"),"precipitation_mm":r.get("mm"),
                  "weather_code":r.get("code"),"available":bool(r.get("available"))})
    return result

def normalize_provider(entry,day,provider):
    block=(((entry.get(day) or {}).get("providers") or {}).get(provider) or {})
    if block.get("status")!="ok":return []
    out=[]
    for r in block.get("hourly") or []:
        dt=parse_time(r.get("time"))
        if not dt or dt.astimezone(TZ).date().isoformat()!=day:continue
        clock=dt.astimezone(TZ).strftime("%H:%M")
        if clock not in HOURS:continue
        out.append({
          "valid_time_local":dt.astimezone(TZ).isoformat(),
          "temperature_c":r.get("temperature_2m"),"feels_like_c":r.get("apparent_temperature"),
          "precipitation_probability_pct":r.get("precipitation_probability"),
          "precipitation_mm":r.get("precipitation"),"weather_code":r.get("weather_code"),
          "conditions":r.get("conditions")})
    return out

def main():
    fetched=datetime.now(TZ); day=fetched.date().isoformat()
    indexes={name:get_json(url) for name,(url,_) in SOURCES.items()}
    meta={}
    for name,index in indexes.items():
        stamp=parse_time(index.get("generated_at"))
        if not stamp:raise RuntimeError(f"{name} index missing generated_at")
        age=(fetched-stamp.astimezone(TZ)).total_seconds()/3600
        limit=4 if name=="PWA_models" else 36
        if age < -1 or age > limit:raise RuntimeError(f"{name} cache stale/future-dated: {age:.2f}h")
        meta[name]={"provider_generated_at":index.get("generated_at"),"age_hours":round(age,2),"course_count":index.get("course_count")}
    snap={"schema_version":1,"snapshot_type":"hourly_forecast_pilot","fetched_at":fetched.isoformat(),
      "target_date":day,"timezone":"Asia/Taipei","requested_hours_local":[f"{h:02d}:00" for h in range(6,19)],
      "source_metadata":meta,
      "api_sources":{
       "AccuWeather":{"status":"not_connected","reason":"API adapter and course location keys not configured"},
       "WeatherAPI":{"status":"not_connected","reason":"API adapter/secret not configured"},
       "OpenWeather":{"status":"not_connected","reason":"One Call 4.0 entitlement and secret not verified"}},
      "courses":{}}
    errors=[]
    for name,course in COURSES.items():
        item={**course,"sources":{}}
        for source,(_,base) in SOURCES.items():
            try:
                entry=course_entry(indexes[source],base,name)
                if source=="PWA_models":item["sources"][source]=normalize_models(entry,day)
                elif source=="Visual_Crossing":item["sources"][source]=normalize_provider(entry,day,"Visual Crossing")
                else:item["sources"][source]=normalize_provider(entry,day,"Foreca")
            except Exception as e:
                item["sources"][source]={"status":"error","message":str(e)}
                errors.append(f"{name}/{source}: {e}")
        snap["courses"][name]=item
        # Require at least 9 of the 13 daylight hours for each source/model.
        for source, data in item["sources"].items():
            if isinstance(data, dict) and "status" in data:
                continue
            if source == "PWA_models":
                for model, rows in data.items():
                    if len(rows) < 9:
                        errors.append(f"{name}/{model}: only {len(rows)}/13 hourly rows")
            elif len(data) < 9:
                errors.append(f"{name}/{source}: only {len(data)}/13 hourly rows")
    out=Path(os.environ.get("SNAPSHOT_OUTPUT","hourly-forecast-snapshot.json"))
    out.write_text(json.dumps(snap,ensure_ascii=False,indent=2),encoding="utf-8")
    counts={}
    for course,item in snap["courses"].items():
        counts[course]={}
        for source,data in item["sources"].items():
            counts[course][source]=(sum(len(v) for v in data.values()) if source=="PWA_models" and isinstance(data,dict) and "status" not in data else len(data) if isinstance(data,list) else 0)
    print(json.dumps({"status":"partial" if errors else "captured","fetched_at":fetched.isoformat(),
      "courses":len(snap["courses"]),"row_counts":counts,"errors":errors,"output":str(out)},ensure_ascii=False))
    if errors:raise RuntimeError("One or more cache/course pairs failed; snapshot artifact retained for diagnosis")

if __name__=="__main__":main()
