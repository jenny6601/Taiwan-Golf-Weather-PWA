#!/usr/bin/env python3
"""Hourly, immutable validation snapshots for the five Taiwan golf pilot courses.

Secrets are read only from environment variables and are never printed.
Only true hourly provider values are retained; no interpolation or zero filling.
"""
from __future__ import annotations
import json, math, os, sys, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")
COURSES = {
    "礁溪": {"id":"9f35112bceaa34e7", "lat":24.8389, "lon":121.7389, "cwa_station_id":"C0UB00"},
    "東方": {"id":"07d249bc77494442", "lat":25.0381, "lon":121.3614, "cwa_station_id":"C0C680"},
    "美麗華": {"id":"54a4a424eb9351c2", "lat":25.0758, "lon":121.3411, "cwa_station_id":"C0C690"},
    "林口": {"id":"9194898a8728899b", "lat":25.0714, "lon":121.3719, "cwa_station_id":"C0AH50"},
    "大溪": {"id":"08fb9cffedd9df7d", "lat":24.8472, "lon":121.2811, "cwa_station_id":"C0C630"},
}
RAW = "https://raw.githubusercontent.com/jenny6601/Taiwan-Golf-Weather-PWA/course-cache/courses/"
CWA_BASE = "https://opendata.cwa.gov.tw/api/v1/rest/datastore/"
KEYS = {
    "CWA": os.getenv("CWA_API_KEY","").strip(),
    "Foreca": os.getenv("FORECA_API_KEY","").strip(),
    "VisualCrossing": os.getenv("VISUAL_CROSSING_API_KEY","").strip(),
    "WeatherAPI": os.getenv("WEATHERAPI_KEY","").strip(),
    "OpenWeather": (os.getenv("OPENWEATHER_API","") or os.getenv("OPENWEATHER_API_KEY","")).strip(),
    "AccuWeather": os.getenv("ACCUWEATHER_API_KEY","").strip(),
}

def now_taipei():
    return datetime.now(TZ).replace(microsecond=0)

def schedule_timing_metadata(fetched, event_name):
    """Describe whether a run plausibly belongs to the minute-10 hourly schedule."""
    minute=fetched.minute
    delay=max(0,minute-10)
    is_schedule=event_name=="schedule"
    status=("scheduled_near_target" if is_schedule and 0 <= delay <= 25
            else "scheduled_late_or_unverified" if is_schedule
            else "manual_or_unknown")
    return {"trigger_event":event_name or "unknown",
            "execution_minute":minute,
            "schedule_delay_estimate_minutes":delay,
            "schedule_timing_status":status}

def number(v):
    if isinstance(v, bool) or v is None: return None
    try:
        n=float(v)
        return n if math.isfinite(n) else None
    except (TypeError, ValueError): return None

def request_json(url, headers=None, timeout=45):
    req=urllib.request.Request(url, headers={
        "User-Agent":"Taiwan-Golf-Weather-Validation/2.0",
        "Accept":"application/json",
        **(headers or {})
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        # Never include the authenticated URL or query string in diagnostics.
        raise RuntimeError(f"HTTP_{e.code}") from None
    except urllib.error.URLError as e:
        raise RuntimeError(f"NETWORK_ERROR: {type(e.reason).__name__}") from None

def cwa_doc(dataset):
    if not KEYS["CWA"]: raise RuntimeError("CWA_API_KEY missing")
    q=urllib.parse.urlencode({"Authorization":KEYS["CWA"],"format":"JSON"})
    d=request_json(CWA_BASE+dataset+"?"+q, timeout=60)
    if str(d.get("success","")).lower()!="true":
        raise RuntimeError("CWA_API_UNSUCCESSFUL")
    stations=d.get("records",{}).get("Station",[])
    return stations if isinstance(stations,list) else []

def station_coordinates(s):
    geo=s.get("GeoInfo") or {}
    coords=geo.get("Coordinates") or []
    if isinstance(coords,dict): coords=[coords]
    coords=sorted(coords,key=lambda c: 0 if "WGS84" in str((c or {}).get("CoordinateName","")).upper() else 1)
    for c in coords:
        if not isinstance(c,dict): continue
        lat=number(c.get("StationLatitude")); lon=number(c.get("StationLongitude"))
        if lat is not None and lon is not None: return lat,lon
    lat=number(geo.get("StationLatitude")); lon=number(geo.get("StationLongitude"))
    return (lat,lon) if lat is not None and lon is not None else (None,None)

def distance_km(lat1,lon1,lat2,lon2):
    r=6371.0088
    p1,p2=math.radians(lat1),math.radians(lat2)
    dp=math.radians(lat2-lat1); dl=math.radians(lon2-lon1)
    a=math.sin(dp/2)**2+math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*r*math.asin(math.sqrt(a))

def exact_station(stations, course):
    """Select the explicitly configured CWA station; never silently substitute another station."""
    station_id=course.get("cwa_station_id")
    for s in stations:
        if isinstance(s,dict) and str(s.get("StationId","")).strip()==station_id:
            lat,lon=station_coordinates(s)
            if lat is None:
                return {"station_id":station_id,"station_name":s.get("StationName"),
                        "distance_km":None,"latitude":None,"longitude":None,"record":s}
            return {"station_id":station_id,"station_name":s.get("StationName"),
                    "distance_km":round(distance_km(course["lat"],course["lon"],lat,lon),2),
                    "latitude":lat,"longitude":lon,"record":s}
    return None

def nearest_station(stations, course):
    ranked=[]
    for s in stations:
        if not isinstance(s,dict): continue
        lat,lon=station_coordinates(s)
        if lat is None: continue
        ranked.append((distance_km(course["lat"],course["lon"],lat,lon),s,lat,lon))
    if not ranked: return None
    ranked.sort(key=lambda x:x[0])
    dist,s,lat,lon=ranked[0]
    return {"station_id":s.get("StationId"),"station_name":s.get("StationName"),
            "distance_km":round(dist,2),"latitude":lat,"longitude":lon,"record":s}

def obs_time(s):
    o=s.get("ObsTime") or {}
    return o.get("DateTime") if isinstance(o,dict) else str(o)

def clean_value(v):
    if isinstance(v,dict):
        for k in ("Precipitation","AirTemperature","WindSpeed","WindDirection","Now","Past10Min","Past1hr"):
            if k in v:
                z=clean_value(v[k])
                if z is not None:return z
        for z in v.values():
            z=clean_value(z)
            if z is not None:return z
        return None
    n=number(v)
    if n is None or n in (-99,-999,-9999,9999,99999): return None
    return n

def cwa_snapshot():
    datasets={}
    for dataset,required in (("O-A0001-001",True),("O-A0002-001",True),("O-A0003-001",False)):
        try:
            datasets[dataset]={"status":"ok","stations":cwa_doc(dataset)}
        except Exception as e:
            datasets[dataset]={"status":"error","error":str(e),"stations":[]}
    weather_stations=datasets["O-A0001-001"]["stations"]
    hourly_rain_stations=datasets["O-A0002-001"]["stations"]
    ten_min_stations=datasets["O-A0003-001"]["stations"]
    result={}
    for name,c in COURSES.items():
        w=exact_station(weather_stations,c)
        h=nearest_station(hourly_rain_stations,c)
        m=nearest_station(ten_min_stations,c)
        weather=None
        if w:
            rec=w.pop("record"); e=rec.get("WeatherElement") or {}
            gust=e.get("GustInfo") or {}
            weather={**w,"representativeness":"high" if w["distance_km"]<=5 else "moderate" if w["distance_km"]<=10 else "low",
                "observation_time":obs_time(rec),
                "temperature_c":clean_value(e.get("AirTemperature")),
                "humidity_pct":clean_value(e.get("RelativeHumidity")),
                "weather":e.get("Weather"),"wind_speed_ms":clean_value(e.get("WindSpeed")),
                "wind_direction_deg":clean_value(e.get("WindDirection")),
                "peak_gust_ms":clean_value(gust.get("PeakGustSpeed") if isinstance(gust,dict) else None)}
        hourly=None
        if h:
            rec=h.pop("record"); e=rec.get("RainfallElement") or {}
            end=obs_time(rec)
            try: start=(datetime.fromisoformat(end).astimezone(TZ)-timedelta(hours=1)).isoformat(timespec="minutes")
            except Exception: start=None
            hourly={**h,"representativeness":"high" if h["distance_km"]<=5 else "moderate" if h["distance_km"]<=10 else "low",
                "observation_time":end,
                "past_1hr_mm":clean_value(e.get("Past1hr")),
                "now_mm":clean_value(e.get("Now")),
                "past_10min_mm":clean_value(e.get("Past10Min")),
                "period_start":start,"period_end":end}
        tenmin=None
        if m:
            rec=m.pop("record"); e=rec.get("RainfallElement") or {}
            tenmin={**m,"representativeness":"high" if m["distance_km"]<=5 else "moderate" if m["distance_km"]<=10 else "low",
                "observation_time":obs_time(rec),
                "past_10min_mm":clean_value(e.get("Past10Min")),
                "now_mm":clean_value(e.get("Now"))}
        course_ok=bool(weather and number(weather.get("temperature_c")) is not None
                        and hourly and number(hourly.get("past_1hr_mm")) is not None)
        hourly_amount=(hourly or {}).get("past_1hr_mm")
        ten_min_amount=(tenmin or {}).get("past_10min_mm")
        if number(hourly_amount) is not None:
            rain_evidence={"source":"O-A0002-001 Past1hr","amount_mm":hourly_amount,"interval_minutes":60,"is_hourly_amount":True}
        elif number(ten_min_amount) is not None:
            rain_evidence={"source":"O-A0003-001 Past10Min","amount_mm":ten_min_amount,"interval_minutes":10,"is_hourly_amount":False,
                           "note":"Short-interval fallback evidence only; never treated as an hourly rainfall total."}
        else:
            rain_evidence={"source":"none","amount_mm":None,"interval_minutes":None,"is_hourly_amount":False}
        result[name]={"status":"ok" if course_ok else "partial",
                      "configured_weather_station_id":c.get("cwa_station_id"),
                      "weather_station_match":bool(weather and weather.get("station_id")==c.get("cwa_station_id")),
                      "weather_observation":weather,"hourly_rain_observation":hourly,
                      "ten_minute_rain_observation":tenmin,"rainfall_evidence":rain_evidence,
                      "rainfall_rule":"Past1hr is the only hourly amount; 10-minute data is fallback evidence only and is never summed or interpolated."}
    required_ok=all(datasets[x]["status"]=="ok" for x in ("O-A0001-001","O-A0002-001"))
    all_courses_ok=all(result[n]["status"]=="ok" for n in COURSES)
    return {"status":"ok" if required_ok and all_courses_ok else "partial","datasets":{k:{"status":v["status"],"station_count":len(v["stations"]),"error":v.get("error")} for k,v in datasets.items()},"courses":result}

def rows_foreca(lat,lon):
    if not KEYS["Foreca"]: raise RuntimeError("secret_missing")
    q=urllib.parse.urlencode({"periods":169,"tz":"Asia/Taipei","tempunit":"C","windunit":"KMH","dataset":"full","rounding":0})
    loc=f"{lon:.5f},{lat:.5f}"
    d=request_json("https://weatherapi.foreca.net/api/v1/forecast/hourly/"+loc+"?"+q,
                   {"Authorization":"Bearer "+KEYS["Foreca"]})
    out=[]
    for x in d.get("forecast",[]):
        t=str(x.get("time",""))[:16]
        if not t: continue
        out.append({"valid_time":t,"temperature_c":number(x.get("temperature")),
            "precipitation_mm":number(x.get("precipitation",x.get("precipitationAmount",x.get("precip")))),
            "precipitation_probability_pct":number(x.get("precipitationProbability",x.get("precipProbability"))),
            "humidity_pct":number(x.get("relHumidity",x.get("humidity"))),
            "condition":x.get("symbolPhrase",x.get("symbol"))})
    return out

def rows_vc(lat,lon):
    if not KEYS["VisualCrossing"]: raise RuntimeError("secret_missing")
    params={"unitGroup":"metric","include":"hours","elements":"datetime,temp,feelslike,humidity,precip,precipprob,conditions,icon","contentType":"json","key":KEYS["VisualCrossing"]}
    loc=f"{lat:.5f},{lon:.5f}"
    url="https://weather.visualcrossing.com/VisualCrossingWebServices/rest/services/timeline/"+urllib.parse.quote(loc,safe=",")+"/next7days?"+urllib.parse.urlencode(params)
    d=request_json(url)
    out=[]
    for day in d.get("days",[]):
        for x in day.get("hours",[]):
            if x.get("datetime"):
                out.append({"valid_time":day.get("datetime","")+"T"+str(x["datetime"])[:5],
                    "temperature_c":number(x.get("temp")),"feels_like_c":number(x.get("feelslike")),
                    "precipitation_mm":number(x.get("precip")),
                    "precipitation_probability_pct":number(x.get("precipprob")),
                    "humidity_pct":number(x.get("humidity")),"condition":x.get("conditions"),"icon":x.get("icon")})
    return out

def rows_weatherapi(lat,lon):
    if not KEYS["WeatherAPI"]: raise RuntimeError("secret_missing")
    params=urllib.parse.urlencode({"key":KEYS["WeatherAPI"],"q":f"{lat:.5f},{lon:.5f}","days":7,"aqi":"no","alerts":"no"})
    d=request_json("https://api.weatherapi.com/v1/forecast.json?"+params)
    out=[]
    for day in d.get("forecast",{}).get("forecastday",[]):
        for x in day.get("hour",[]):
            out.append({"valid_time":x.get("time"),"temperature_c":number(x.get("temp_c")),
                "feels_like_c":number(x.get("feelslike_c")),"precipitation_mm":number(x.get("precip_mm")),
                "precipitation_probability_pct":number(x.get("chance_of_rain")),
                "humidity_pct":number(x.get("humidity")),"condition":(x.get("condition") or {}).get("text")})
    return out

def rows_openweather(lat,lon):
    if not KEYS["OpenWeather"]: raise RuntimeError("secret_missing")
    params=urllib.parse.urlencode({"lat":lat,"lon":lon,"units":"metric","appid":KEYS["OpenWeather"]})
    d=request_json("https://api.openweathermap.org/data/3.0/onecall?"+params)
    out=[]
    for x in d.get("hourly",[]):
        dt=x.get("dt")
        if not isinstance(dt,(int,float)): continue
        valid=datetime.fromtimestamp(dt,TZ).strftime("%Y-%m-%dT%H:%M")
        rain=x.get("rain") or {}
        out.append({"valid_time":valid,"temperature_c":number(x.get("temp")),
            "feels_like_c":number(x.get("feels_like")),"precipitation_mm":number(rain.get("1h")),
            "precipitation_probability_pct":number(x.get("pop"))*100 if number(x.get("pop")) is not None else None,
            "humidity_pct":number(x.get("humidity")),"condition":((x.get("weather") or [{}])[0]).get("description")})
    return out

def pwa_snapshot(course):
    url=RAW+course["id"]+".json"
    d=request_json(url,timeout=30)
    entry=d.get("courses",{}).get(next((n for n,v in COURSES.items() if v["id"]==course["id"]),""),{})
    date=now_taipei().date().isoformat()
    day=entry.get("dates",{}).get(date,{})
    return {"cache_generated_at":d.get("generated_at"),"model_rows":day.get("modelRows",{})}

PROVIDERS={"Foreca":rows_foreca,"VisualCrossing":rows_vc,"WeatherAPI":rows_weatherapi,"OpenWeather":rows_openweather}

def main():
    mode=sys.argv[1] if len(sys.argv)>1 else "hourly"
    out=sys.argv[2] if len(sys.argv)>2 else "/tmp/five-course-hourly.json"
    if mode!="hourly": raise SystemExit("Usage: collect_five_course_validation.py hourly OUTPUT")
    fetched=now_taipei()
    cwa_status="ok"
    cwa_dataset_status={}
    try:
        cwa_result=cwa_snapshot()
        cwa_status=cwa_result["status"]
        cwa_dataset_status=cwa_result["datasets"]
        cwa=cwa_result["courses"]
        cwa_error=None if cwa_status=="ok" else "One or more required CWA datasets unavailable."
    except Exception as e:
        cwa_status="error"; cwa_error=str(e); cwa={}
    payload={"schema_version":1,"kind":"five_course_hourly_validation",
        "fetched_at":fetched.isoformat(),"timezone":"Asia/Taipei",
        "target_hour":fetched.strftime("%Y-%m-%dT%H:00"),
        "target_hour_basis":"execution-hour estimate; scheduled workflow runs at minute 10; late runs must be flagged, not treated as proof of on-time collection",
        **schedule_timing_metadata(fetched,os.getenv("GITHUB_EVENT_NAME","unknown")),
        "course_count_expected":5,"cwa_status":cwa_status,"cwa_dataset_status":cwa_dataset_status,
        "cwa_error":cwa_error,
        "cwa_courses":cwa,"courses":{},"provider_key_status":{}}
    for provider in ("Foreca","VisualCrossing","WeatherAPI","OpenWeather","AccuWeather"):
        payload["provider_key_status"][provider]="configured" if KEYS.get(provider) else "not_configured"
    for name,course in COURSES.items():
        item={"course_id":course["id"],"latitude":course["lat"],"longitude":course["lon"],
              "pwa":None,"providers":{}}
        try: item["pwa"]=pwa_snapshot(course)
        except Exception as e: item["pwa"]={"status":"error","error":str(e)}
        for provider,fn in PROVIDERS.items():
            try:
                rows=fn(course["lat"],course["lon"])
                item["providers"][provider]={"status":"ok" if rows else "empty","hourly":rows,
                    "hourly_count":len(rows),"fetched_at":fetched.isoformat()}
            except Exception as e:
                item["providers"][provider]={"status":"not_configured" if str(e)=="secret_missing" else "error",
                    "error":str(e),"hourly":[],"hourly_count":0}
        item["providers"]["AccuWeather"]={"status":"not_configured" if not KEYS["AccuWeather"] else "not_implemented",
            "error":"No AccuWeather hourly API key is configured; no daily summary is substituted for hourly data.",
            "hourly":[],"hourly_count":0}
        payload["courses"][name]=item
    with open(out,"w",encoding="utf-8") as f: json.dump(payload,f,ensure_ascii=False,separators=(",",":"))
    summary={"kind":payload["kind"],"fetched_at":payload["fetched_at"],"courses":len(payload["courses"]),
        "cwa_status":cwa_status,"provider_status":payload["provider_key_status"],"output":out}
    print(json.dumps(summary,ensure_ascii=False))
    if len(payload["courses"])!=5 or cwa_status!="ok":
        raise SystemExit("Snapshot incomplete: refusing to report success.")

if __name__=="__main__": main()
