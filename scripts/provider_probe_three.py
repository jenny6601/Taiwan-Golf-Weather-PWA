#!/usr/bin/env python3
"""Read-only three-provider pilot for the original homepage quick-five courses.

Version: 2026-12-27 pilot revision 2.

Fetches one forecast request per provider/course. Credentials are read only from
environment variables and are never printed or written to artifacts.
"""
from __future__ import annotations
import argparse, json, os, sys, urllib.error, urllib.parse, urllib.request
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")
TIMEOUT = 25
COURSES = ("東方", "礁溪", "美麗華", "林口", "大溪")

def now_taipei():
    return datetime.now(TZ)

def number(value):
    if value is None or value == "":
        return None
    try: return float(value)
    except (TypeError, ValueError): return None

def get_json(url):
    req = urllib.request.Request(url, headers={"Accept":"application/json","User-Agent":"Taiwan-Golf-Weather-PWA/11stream-pilot"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as response:
        return json.loads(response.read().decode("utf-8")), int(response.status)

def safe_error(exc):
    if isinstance(exc, urllib.error.HTTPError):
        code=int(exc.code)
        kind="http_429_rate_or_quota_limit" if code==429 else "http_401_authentication" if code==401 else "http_403_authorization" if code==403 else "http_5xx_provider_error" if code>=500 else f"http_{code}"
        return {"status":"failed","error_type":kind,"http_status":code}
    if isinstance(exc, urllib.error.URLError):
        return {"status":"failed","error_type":"network_or_timeout"}
    if isinstance(exc, json.JSONDecodeError):
        return {"status":"failed","error_type":"invalid_json"}
    return {"status":"failed","error_type":type(exc).__name__}

def coords(index_path, name):
    index=json.loads(index_path.read_text(encoding="utf-8"))
    rel=index.get("courses",{}).get(name)
    if not rel: raise ValueError("course_not_in_cache_index")
    doc=json.loads((index_path.parent/rel).read_text(encoding="utf-8"))
    item=doc.get("courses",{}).get(name,{})
    if not isinstance(item.get("lat"),(int,float)) or not isinstance(item.get("lon"),(int,float)):
        raise ValueError("course_coordinates_missing")
    return float(item["lat"]),float(item["lon"])

def normalize_rows(rows, target):
    by={}
    for r in rows:
        t=str(r.get("time") or "")
        if len(t)>=16 and t[:10]==target:
            hh=int(t[11:13])
            if 6<=hh<=18: by[f"{hh:02d}:00"]={**r,"time":f"{hh:02d}:00"}
    expected=[f"{h:02d}:00" for h in range(6,19)]
    out=[by[t] for t in expected if t in by]
    counts={k:sum(x.get(k) is not None for x in out) for k in ("temp_c","feels_like_c","rain_probability_pct","precip_mm","humidity_pct")}
    return {"status":"success" if out else "failed","error_type":None if out else "no_target_daylight_hours","daylight_hours_returned":len(out),"complete_13_hours":len(out)==13,"field_non_null_counts":counts,"rows":out}

def probe_wwo(key,lat,lon,target):
    days=max(1,min(14,(date.fromisoformat(target)-now_taipei().date()).days+1))
    q=urllib.parse.urlencode({"key":key,"q":f"{lat:.5f},{lon:.5f}","num_of_days":days,"tp":1,"fx":"yes","cc":"no","format":"json"})
    payload,status=get_json("https://api.worldweatheronline.com/premium/v1/weather.ashx?"+q)
    data=payload.get("data") or {}
    if data.get("error"): raise ValueError("provider_api_error")
    rows=[]
    for day in data.get("weather") or []:
        if day.get("date")!=target: continue
        for h in day.get("hourly") or []:
            try: hour=int(str(h.get("time","")).zfill(4))//100
            except (TypeError,ValueError): continue
            if 6<=hour<=18:
                rows.append({"time":f"{target}T{hour:02d}:00:00+08:00","temp_c":number(h.get("tempC")),"feels_like_c":number(h.get("FeelsLikeC")),"rain_probability_pct":number(h.get("chanceofrain")),"precip_mm":number(h.get("precipMM")),"humidity_pct":number(h.get("humidity")),"weather":(h.get("weatherDesc") or [{}])[0].get("value")})
    out=normalize_rows(rows,target);out["http_status"]=status;return out

def probe_xweather(cid,secret,lat,lon,target):
    q=urllib.parse.urlencode({"client_id":cid,"client_secret":secret,"filter":"1hr","from":f"{target}T06:00:00+08:00","to":f"{target}T18:00:00+08:00","limit":25})
    loc=urllib.parse.quote(f"{lat:.5f},{lon:.5f}",safe=",")
    payload,status=get_json(f"https://data.api.xweather.com/forecasts/{loc}?{q}")
    if payload.get("success") is False or payload.get("error"): raise ValueError("provider_api_error")
    response=payload.get("response") or []
    if not response: raise ValueError("empty_response")
    rows=[]
    for h in response[0].get("periods") or []:
        raw=h.get("dateTimeISO") or h.get("validTime") or h.get("timestamp")
        if not raw: continue
        try:
            dt=datetime.fromisoformat(str(raw).replace("Z","+00:00"))
            if dt.tzinfo is None: dt=dt.replace(tzinfo=TZ)
            dt=dt.astimezone(TZ)
        except ValueError: continue
        if dt.date().isoformat()==target and 6<=dt.hour<=18:
            rows.append({"time":dt.isoformat(),"temp_c":number(h.get("tempC")),"feels_like_c":number(h.get("feelslikeC")),"rain_probability_pct":number(h.get("pop")),"precip_mm":number(h.get("precipMM")),"humidity_pct":number(h.get("humidity")),"weather":h.get("weather") or h.get("weatherPrimary")})
    out=normalize_rows(rows,target);out["http_status"]=status;return out

def probe_weatherapi(key,lat,lon,target):
    q=urllib.parse.urlencode({"key":key,"q":f"{lat:.5f},{lon:.5f}","days":14,"aqi":"no","alerts":"no"})
    payload,status=get_json("https://api.weatherapi.com/v1/forecast.json?"+q)
    if payload.get("error"): raise ValueError("provider_api_error")
    rows=[]
    for day in (payload.get("forecast") or {}).get("forecastday") or []:
        if day.get("date")!=target: continue
        for h in day.get("hour") or []:
            rows.append({"time":h.get("time"),"temp_c":number(h.get("temp_c")),"feels_like_c":number(h.get("feelslike_c")),"rain_probability_pct":number(h.get("chance_of_rain")),"precip_mm":number(h.get("precip_mm")),"humidity_pct":number(h.get("humidity")),"weather":(h.get("condition") or {}).get("text")})
    out=normalize_rows(rows,target);out["http_status"]=status;return out

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--index",type=Path,required=True)
    p.add_argument("--target-date",required=True)
    p.add_argument("--output",type=Path,required=True)
    a=p.parse_args()
    target=date.fromisoformat(a.target_date).isoformat()
    days=(date.fromisoformat(target)-now_taipei().date()).days
    report={"checked_at_taipei":now_taipei().isoformat(),"target_date_taipei":target,"timezone":"Asia/Taipei","courses":{},"security":{"credentials_logged":False,"raw_provider_payloads_saved":False,"production_cache_written":False}}
    if days<0 or days>13: raise SystemExit("target_date_outside_14_day_window")
    for name in COURSES:
        entry={"course":name,"providers":{}}
        try: lat,lon=coords(a.index,name)
        except Exception as exc:
            entry["fatal_error"]=safe_error(exc);report["courses"][name]=entry;continue
        config={
            "WWO":(os.getenv("WORLD_WEATHER_ONLINE_API_KEY","").strip(),lambda key:probe_wwo(key,lat,lon,target)),
            "Xweather":((os.getenv("XWEATHER_CLIENT_ID","").strip(),os.getenv("XWEATHER_CLIENT_SECRET","").strip()),lambda keys:probe_xweather(keys[0],keys[1],lat,lon,target)),
            "WeatherAPI":(next((os.getenv(k,"").strip() for k in ("WEATHERAPI_API_KEY","WEATHERAPI_KEY","WEATHER_API_KEY","WEATHERAPI_TOKEN") if os.getenv(k,"").strip()),""),lambda key:probe_weatherapi(key,lat,lon,target)),
        }
        for provider,(credential,fn) in config.items():
            missing=not all(credential) if isinstance(credential,tuple) else not credential
            if missing: entry["providers"][provider]={"status":"not_configured","error_type":"secret_missing"};continue
            try: entry["providers"][provider]=fn(credential)
            except Exception as exc: entry["providers"][provider]=safe_error(exc)
        report["courses"][name]=entry
    a.output.parent.mkdir(parents=True,exist_ok=True)
    a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({"target_date":target,"course_count":len(report["courses"]),"providers":{p:{"success_courses":sum(c.get("providers",{}).get(p,{}).get("status")=="success" for c in report["courses"].values()),"complete_13_hour_courses":sum(c.get("providers",{}).get(p,{}).get("complete_13_hours",False) for c in report["courses"].values())} for p in ("WWO","Xweather","WeatherAPI")},"security":report["security"]},ensure_ascii=False))
    return 0 if all(c.get("providers",{}).get(p,{}).get("status")=="success" for c in report["courses"].values() for p in ("WWO","Xweather","WeatherAPI")) else 1

if __name__=="__main__": sys.exit(main())
