#!/usr/bin/env python3
"""Preview-only six-source access check. Never prints API keys."""
from __future__ import annotations
import json, os, sys, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

TZ=ZoneInfo("Asia/Taipei")
COURSES={
 "礁溪":(24.8389,121.7389),
 "東方":(25.0381,121.3614),
 "美麗華":(25.0758,121.3411),
 "林口":(25.0714,121.3719),
 "大溪":(24.8472,121.2811),
}
RAW="https://raw.githubusercontent.com/jenny6601/Taiwan-Golf-Weather-PWA"
HOURS={f"{h:02d}:00" for h in range(6,19)}

def get_json(url, headers=None, timeout=35):
    req=urllib.request.Request(url,headers={"User-Agent":"Taiwan-Golf-Weather-Six-Source-Check/1.0","Accept":"application/json",**(headers or {})})
    try:
        with urllib.request.urlopen(req,timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        # Do not include request URL: provider URLs may contain API keys.
        body=e.read(500).decode("utf-8","replace")
        raise RuntimeError(f"HTTP {e.code}: {body[:240]}") from None

def age_hours(stamp):
    dt=datetime.fromisoformat(str(stamp).replace("Z","+00:00"))
    if dt.tzinfo is None: dt=dt.replace(tzinfo=timezone.utc)
    return (datetime.now(timezone.utc)-dt.astimezone(timezone.utc)).total_seconds()/3600

def cache_source(branch, provider, course_name, date):
    idx=get_json(f"{RAW}/{branch}/index.json")
    age=age_hours(idx["generated_at"])
    if age < -0.1 or age > 36: raise RuntimeError(f"cache stale/future dated ({age:.1f}h)")
    rel=(idx.get("courses") or {}).get(course_name)
    if not rel: raise RuntimeError("course missing from cache index")
    payload=get_json(f"{RAW}/{branch}/{rel}")
    entry=(payload.get("courses") or {}).get(course_name) or {}
    if provider=="PWA":
        rows=((entry.get("dates") or {}).get(date) or {}).get("modelRows") or {}
        model_counts={k:sum(1 for x in v or [] if str(x.get("time",""))[:5] in HOURS and x.get("available") is not False) for k,v in rows.items()}
        active={k:v for k,v in model_counts.items() if v>0}
        if not active: raise RuntimeError(f"no model rows for {date}")
        return {"status":"ok","generated_at":idx["generated_at"],"models":active,"total_hour_rows":sum(active.values())}
    block=(((entry.get(date) or {}).get("providers") or {}).get(provider) or {})
    if block.get("status")!="ok": raise RuntimeError(f"{provider} status is not ok for {date}")
    rows=[]
    for x in block.get("hourly") or []:
        stamp=str(x.get("time") or "")
        if stamp[:10]!=date: continue
        hour=stamp[11:16]
        if hour in HOURS or (provider=="Visual Crossing" and hour=="05:00"):
            rows.append(x)
    if not rows: raise RuntimeError(f"no hourly rows for {date}")
    return {"status":"ok","generated_at":idx["generated_at"],"hourly_rows":len(rows)}

def test_weatherapi(lat,lon,date,key):
    if not key: raise RuntimeError("missing GitHub secret WEATHERAPI_API_KEY")
    q=urllib.parse.urlencode({"key":key,"q":f"{lat},{lon}","days":3,"aqi":"no","alerts":"no"})
    d=get_json("https://api.weatherapi.com/v1/forecast.json?"+q)
    rows=[r for day in d.get("forecast",{}).get("forecastday",[]) if day.get("date")==date for r in day.get("hour",[]) if r.get("time","")[11:16] in HOURS]
    if not rows: raise RuntimeError("API reachable but no 06:00-18:00 hourly rows for target date")
    usable=sum(all(r.get(k) is not None for k in ("temp_c","chance_of_rain","precip_mm")) for r in rows)
    if usable<6: raise RuntimeError(f"only {usable} complete hourly rows")
    return {"status":"ok","hourly_rows":len(rows),"complete_core_rows":usable,
            "temp_avg_c":round(sum(r["temp_c"] for r in rows if r.get("temp_c") is not None)/sum(1 for r in rows if r.get("temp_c") is not None),1),
            "temp_min_c":round(min(r["temp_c"] for r in rows if r.get("temp_c") is not None),1),
            "temp_max_c":round(max(r["temp_c"] for r in rows if r.get("temp_c") is not None),1),
            "rain_probability_avg_pct":round(sum(r["chance_of_rain"] for r in rows if r.get("chance_of_rain") is not None)/sum(1 for r in rows if r.get("chance_of_rain") is not None)),
            "precipitation_sum_mm":round(sum(r.get("precip_mm") or 0 for r in rows),1)}

def test_openweather(lat,lon,date,key):
    if not key: raise RuntimeError("missing GitHub secret OPENWEATHER_API_KEY")
    q=urllib.parse.urlencode({"lat":lat,"lon":lon,"exclude":"current,minutely,daily,alerts","units":"metric","appid":key})
    d=get_json("https://api.openweathermap.org/data/3.0/onecall?"+q)
    rows=[]
    for r in d.get("hourly",[]):
        dt=datetime.fromtimestamp(r["dt"],timezone.utc).astimezone(TZ)
        if dt.date().isoformat()==date and dt.strftime("%H:%M") in HOURS:
            rows.append(r)
    if not rows: raise RuntimeError("API reachable but no 06:00-18:00 hourly rows; verify One Call 3.0 entitlement")
    usable=sum(r.get("temp") is not None and r.get("pop") is not None for r in rows)
    if usable<6: raise RuntimeError(f"only {usable} complete hourly rows")
    return {"status":"ok","hourly_rows":len(rows),"complete_core_rows":usable,
            "temp_avg_c":round(sum(r["temp"] for r in rows)/len(rows),1),
            "temp_min_c":round(min(r["temp"] for r in rows),1),
            "temp_max_c":round(max(r["temp"] for r in rows),1),
            "rain_probability_avg_pct":round(sum(r["pop"]*100 for r in rows)/len(rows)),
            "precipitation_sum_mm":None}

def test_accuweather(lat,lon,date,key):
    if not key: raise RuntimeError("missing GitHub secret ACCUWEATHER_API_KEY")
    q=urllib.parse.urlencode({"apikey":key,"q":f"{lat},{lon}"})
    loc=get_json("https://dataservice.accuweather.com/locations/v1/cities/geoposition/search?"+q)
    loc_key=loc.get("Key")
    if not loc_key: raise RuntimeError("geoposition lookup returned no location key")
    q=urllib.parse.urlencode({"apikey":key,"details":"true","metric":"true"})
    rows=get_json(f"https://dataservice.accuweather.com/forecasts/v1/hourly/12hour/{loc_key}?"+q)
    matching=[]
    for r in rows if isinstance(rows,list) else []:
        stamp=r.get("DateTime")
        if not stamp: continue
        dt=datetime.fromisoformat(stamp.replace("Z","+00:00")).astimezone(TZ)
        if dt.date().isoformat()==date and dt.strftime("%H:%M") in HOURS:
            matching.append(r)
    if not matching: raise RuntimeError("12-hour API returned no target-date daytime rows")
    usable=sum(r.get("Temperature",{}).get("Value") is not None and r.get("PrecipitationProbability") is not None for r in matching)
    if usable<3: raise RuntimeError(f"only {usable} complete hourly rows in 12-hour response")
    return {"status":"ok","hourly_rows":len(matching),"complete_core_rows":usable,"forecast_endpoint":"12hour"}

def main():
    date=os.getenv("TARGET_DATE") or datetime.now(TZ).date().isoformat()
    result={"schema_version":1,"checked_at":datetime.now(TZ).isoformat(),"target_date":date,"course_count":len(COURSES),"sources":{},"courses":{}}
    index_sources={"PWA":("course-cache","PWA"),"Visual Crossing":("visual-crossing-cache","Visual Crossing"),"Foreca":("foreca-cache","Foreca")}
    for source,(branch,provider) in index_sources.items():
        result["sources"][source]={"course_results":{}}
        for name in COURSES:
            try: result["sources"][source]["course_results"][name]=cache_source(branch,provider,name,date)
            except Exception as e: result["sources"][source]["course_results"][name]={"status":"failed","reason":str(e)}
    api_sources={"WeatherAPI":("WEATHERAPI_API_KEY",test_weatherapi),"OpenWeather":("OPENWEATHER_API_KEY",test_openweather),"AccuWeather":("ACCUWEATHER_API_KEY",test_accuweather)}
    for source,(secret,fn) in api_sources.items():
        result["sources"][source]={"course_results":{}}
        key=os.getenv(secret,"").strip()
        for name,(lat,lon) in COURSES.items():
            try: result["sources"][source]["course_results"][name]=fn(lat,lon,date,key)
            except Exception as e: result["sources"][source]["course_results"][name]={"status":"failed","reason":str(e)}
    for source,block in result["sources"].items():
        vals=list(block["course_results"].values())
        result["sources"][source]["success_courses"]=sum(x.get("status")=="ok" for x in vals)
        result["sources"][source]["failed_courses"]=len(vals)-result["sources"][source]["success_courses"]
    result["all_six_sources_ready"]=all(x["success_courses"]==len(COURSES) for x in result["sources"].values())
    out=os.getenv("REPORT_PATH","six-source-access-report.json")
    with open(out,"w",encoding="utf-8") as f: json.dump(result,f,ensure_ascii=False,indent=2)
    for source,block in result["sources"].items():
        print(f"{source}: {block['success_courses']}/{len(COURSES)} courses")
        for course,info in block["course_results"].items():
            if info.get("status")!="ok": print(f"  - {course}: {info.get('reason')}")
    print("ALL_SIX_SOURCES_READY="+str(result["all_six_sources_ready"]).lower())
    if not result["all_six_sources_ready"]: sys.exit(2)

if __name__=="__main__": main()
