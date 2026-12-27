#!/usr/bin/env python3
"""Build a public, sanitized 14-day cache for the homepage's five quick courses.

Exactly one request per provider per course per run. Secrets and raw payloads
are never written to logs or cache files.
"""
from __future__ import annotations
import hashlib, json, os, urllib.error, urllib.parse, urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TZ=ZoneInfo("Asia/Taipei")

PROVIDERS=("WWO","Xweather","WeatherAPI")
TIMEOUT=30

def now(): return datetime.now(TZ)
def num(v):
    if v is None or v=="": return None
    try: return float(v)
    except (TypeError,ValueError): return None
def get_json(url):
    req=urllib.request.Request(url,headers={"Accept":"application/json","User-Agent":"Taiwan-Golf-Weather-PWA/11stream-cache"})
    with urllib.request.urlopen(req,timeout=TIMEOUT) as r: return json.loads(r.read().decode("utf-8")),int(r.status)
def safe_error(exc):
    if isinstance(exc,urllib.error.HTTPError):
        code=int(exc.code)
        kind="http_429_rate_or_quota_limit" if code==429 else "http_401_authentication" if code==401 else "http_403_authorization" if code==403 else "http_5xx_provider_error" if code>=500 else f"http_{code}"
        return {"status":"failed","error_type":kind,"http_status":code}
    if isinstance(exc,urllib.error.URLError): return {"status":"failed","error_type":"network_or_timeout"}
    if isinstance(exc,json.JSONDecodeError): return {"status":"failed","error_type":"invalid_json"}
    return {"status":"failed","error_type":type(exc).__name__}
def get_coords(index_path,name,index=None):
    index=index or json.loads(index_path.read_text(encoding="utf-8"))
    rel=index.get("courses",{}).get(name)
    if not rel: raise ValueError("course_not_found")
    doc=json.loads((index_path.parent/rel).read_text(encoding="utf-8"))
    c=doc.get("courses",{}).get(name,{})
    if not isinstance(c.get("lat"),(int,float)) or not isinstance(c.get("lon"),(int,float)): raise ValueError("coordinates_missing")
    return float(c["lat"]),float(c["lon"])
def row(day,hour,temp,feel,prob,mm,wind=None,gust=None,dir=None,rh=None,cloud=None,uv=None,weather=None):
    return {"time":f"{day}T{hour:02d}:00:00+08:00","temperature_2m":num(temp),"apparent_temperature":num(feel),"precipitation_probability":num(prob),"precipitation":num(mm),"wind_speed_10m":num(wind),"wind_gusts_10m":num(gust),"wind_direction_10m":num(dir),"relative_humidity_2m":num(rh),"cloud_cover":num(cloud),"uv_index":num(uv),"conditions":weather}
def wwo(key,lat,lon,start):
    q=urllib.parse.urlencode({"key":key,"q":f"{lat:.5f},{lon:.5f}","num_of_days":14,"tp":1,"fx":"yes","cc":"no","format":"json"})
    payload,status=get_json("https://api.worldweatheronline.com/premium/v1/weather.ashx?"+q)
    data=payload.get("data") or {}
    if data.get("error"): raise ValueError("provider_api_error")
    out={}
    for day in data.get("weather") or []:
        d=day.get("date")
        if not d: continue
        rows=[]
        for h in day.get("hourly") or []:
            try: hour=int(str(h.get("time","")).zfill(4))//100
            except (TypeError,ValueError): continue
            if 6<=hour<=18:
                desc=(h.get("weatherDesc") or [{}])[0].get("value")
                rows.append(row(d,hour,h.get("tempC"),h.get("FeelsLikeC"),h.get("chanceofrain"),h.get("precipMM"),h.get("windspeedKmph"),h.get("windgustKmph"),h.get("winddirDegree"),h.get("humidity"),h.get("cloudcover"),h.get("uvIndex"),desc))
        if rows: out[d]=rows
    return out,status
def xweather(cid,secret,lat,lon,start):
    end=start+timedelta(days=13)
    q=urllib.parse.urlencode({"client_id":cid,"client_secret":secret,"filter":"1hr","from":f"{start.isoformat()}T00:00:00+08:00","to":f"{end.isoformat()}T23:00:00+08:00","limit":400})
    loc=urllib.parse.quote(f"{lat:.5f},{lon:.5f}",safe=",")
    payload,status=get_json(f"https://data.api.xweather.com/forecasts/{loc}?{q}")
    if payload.get("success") is False or payload.get("error"): raise ValueError("provider_api_error")
    response=payload.get("response") or []
    if not response: raise ValueError("empty_response")
    out={}
    for h in response[0].get("periods") or []:
        raw=h.get("dateTimeISO") or h.get("validTime") or h.get("timestamp")
        if not raw: continue
        try:
            dt=datetime.fromisoformat(str(raw).replace("Z","+00:00"))
            if dt.tzinfo is None: dt=dt.replace(tzinfo=TZ)
            dt=dt.astimezone(TZ)
        except ValueError: continue
        if start<=dt.date()<=start+timedelta(days=13) and 6<=dt.hour<=18:
            out.setdefault(dt.date().isoformat(),[]).append(row(dt.date().isoformat(),dt.hour,h.get("tempC"),h.get("feelslikeC"),h.get("pop"),h.get("precipMM"),h.get("windSpeedKPH"),h.get("windGustKPH"),h.get("windDirDEG"),h.get("humidity"),h.get("sky"),h.get("uvi"),h.get("weather") or h.get("weatherPrimary")))
    return out,status
def weatherapi(key,lat,lon,start):
    q=urllib.parse.urlencode({"key":key,"q":f"{lat:.5f},{lon:.5f}","days":14,"aqi":"no","alerts":"no"})
    payload,status=get_json("https://api.weatherapi.com/v1/forecast.json?"+q)
    if payload.get("error"): raise ValueError("provider_api_error")
    out={}
    for day in (payload.get("forecast") or {}).get("forecastday") or []:
        d=day.get("date")
        if not d: continue
        rows=[]
        for h in day.get("hour") or []:
            try: hour=int(str(h.get("time",""))[11:13])
            except (TypeError,ValueError): continue
            if 6<=hour<=18:
                rows.append(row(d,hour,h.get("temp_c"),h.get("feelslike_c"),h.get("chance_of_rain"),h.get("precip_mm"),h.get("wind_kph"),h.get("gust_kph"),h.get("wind_degree"),h.get("humidity"),h.get("cloud"),h.get("uv"),(h.get("condition") or {}).get("text")))
        if rows: out[d]=rows
    return out,status
def main():
    import argparse
    p=argparse.ArgumentParser()
    p.add_argument("--index",type=Path,required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    start=now().date()
    course_index=json.loads(a.index.read_text(encoding="utf-8"))
    course_names=sorted(course_index.get("courses",{}))
    if len(course_names)!=57: raise SystemExit(f"Expected 57 courses, found {len(course_names)}")
    creds={"WWO":os.getenv("WORLD_WEATHER_ONLINE_API_KEY","").strip(),"Xweather":(os.getenv("XWEATHER_CLIENT_ID","").strip(),os.getenv("XWEATHER_CLIENT_SECRET","").strip()),"WeatherAPI":next((os.getenv(k,"").strip() for k in ("WEATHERAPI_API_KEY","WEATHERAPI_KEY","WEATHER_API_KEY","WEATHERAPI_TOKEN") if os.getenv(k,"").strip()),"") }
    out={"schema_version":1,"provider":"WWO + Xweather + WeatherAPI","generated_at":now().isoformat(),"timezone":"Asia/Taipei","forecast_horizon":"up to 14 days","scope":"all-57-courses","course_count":57,"courses":{}}
    stats={p:{"success_courses":0,"hourly_rows":0,"dates":0} for p in PROVIDERS}
    for position,name in enumerate(course_names,1):
        lat,lon=get_coords(a.index,name,course_index)
        print(f"Processing course {position}/57",flush=True)
        course_dates={}
        for provider in PROVIDERS:
            credential=creds[provider]
            if (isinstance(credential,tuple) and not all(credential)) or (not isinstance(credential,tuple) and not credential):
                continue
            try:
                if provider=="WWO": days,status=wwo(credential,lat,lon,start)
                elif provider=="Xweather": days,status=xweather(credential[0],credential[1],lat,lon,start)
                else: days,status=weatherapi(credential,lat,lon,start)
                stats[provider]["success_courses"]+=1
                stats[provider]["dates"]+=len(days)
                stats[provider]["hourly_rows"]+=sum(len(v) for v in days.values())
                for d,rows in days.items():
                    course_dates.setdefault(d,{"providers":{}})["providers"][provider]={"status":"ok","hourly":rows}
            except Exception as exc:
                err=safe_error(exc)
                print(f"{name} {provider}: {err.get('error_type')} {err.get('http_status','')}")
        key=hashlib.sha1(name.encode("utf-8")).hexdigest()[:16]
        rel=f"courses/{key}.json"
        payload={"schema_version":1,"provider":out["provider"],"generated_at":out["generated_at"],"timezone":"Asia/Taipei","latitude":lat,"longitude":lon,"courses":{name:course_dates}}
        (a.output/rel).parent.mkdir(parents=True,exist_ok=True)
        (a.output/rel).write_text(json.dumps(payload,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
        out["courses"][name]=rel
    out["provider_summary"]=stats
    a.output.mkdir(parents=True,exist_ok=True)
    (a.output/"index.json").write_text(json.dumps(out,ensure_ascii=False,separators=(",",":")),encoding="utf-8")
    print(json.dumps({"generated_at":out["generated_at"],"course_count":57,"provider_summary":stats,"credentials_logged":False,"raw_payloads_saved":False},ensure_ascii=False))
if __name__=="__main__": main()
