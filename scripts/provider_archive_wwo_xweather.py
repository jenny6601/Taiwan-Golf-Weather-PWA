#!/usr/bin/env python3
"""Archive immutable WWO and Xweather hourly forecasts for all 57 Taiwan golf courses.

Secrets are read only from environment variables. URLs, credentials and raw provider
error bodies are never logged or written. Missing values remain null.
"""
from __future__ import annotations
import argparse, concurrent.futures, gzip, json, os, urllib.error, urllib.parse, urllib.request
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Asia/Taipei")
USER_AGENT = "Taiwan-Golf-Weather-WWO-Xweather-Archive/1.0"
WWO_URL = "https://api.worldweatheronline.com/premium/v1/weather.ashx"
XW_FORECAST_URL = "https://data.api.xweather.com/forecasts"
EXPECTED_COURSES = 57
DAY_HOURS = range(6, 19)

def number_or_none(value):
    if value is None or value == "": return None
    try: return float(value)
    except (TypeError, ValueError): return None

def safe_error(exc):
    if isinstance(exc, urllib.error.HTTPError):
        code = int(exc.code)
        kind = ("http_401_authentication" if code == 401 else
                "http_403_authorization_or_namespace" if code == 403 else
                "http_429_rate_or_quota_limit" if code == 429 else
                "http_5xx_provider_error" if code >= 500 else f"http_{code}")
        return {"status":"failed","error_type":kind,"http_status":code}
    if isinstance(exc, urllib.error.URLError): return {"status":"failed","error_type":"network_or_tls_error"}
    if isinstance(exc, TimeoutError): return {"status":"failed","error_type":"timeout"}
    if isinstance(exc, json.JSONDecodeError): return {"status":"failed","error_type":"invalid_json"}
    return {"status":"failed","error_type":type(exc).__name__}

def request_json(url):
    # Never include the URL in exceptions: both providers pass credentials in query parameters.
    req = urllib.request.Request(url, headers={"Accept":"application/json","User-Agent":USER_AGENT})
    with urllib.request.urlopen(req, timeout=35) as response:
        return json.loads(response.read().decode("utf-8")), int(response.status)

def course_rows(index_path):
    index = json.loads(index_path.read_text(encoding="utf-8"))
    courses = index.get("courses", {})
    if len(courses) != EXPECTED_COURSES:
        raise RuntimeError(f"course_index_count_{len(courses)}_expected_{EXPECTED_COURSES}")
    rows = []
    for name, rel in courses.items():
        path = (index_path.parent / rel).resolve()
        if index_path.parent.resolve() not in path.parents:
            raise RuntimeError("course_cache_path_outside_checkout")
        payload = json.loads(path.read_text(encoding="utf-8"))
        record = payload.get("courses", {}).get(name)
        if not isinstance(record, dict):
            record = next((v for k,v in payload.get("courses",{}).items() if k.strip()==name.strip()), {})
        lat, lon = record.get("lat"), record.get("lon")
        if not isinstance(lat,(int,float)) or not isinstance(lon,(int,float)):
            rows.append({"name":name,"status":"invalid_coordinates"})
        else:
            rows.append({"name":name,"lat":float(lat),"lon":float(lon)})
    return rows

def normalize_wwo(payload, http_status):
    data = payload.get("data") or {}
    if data.get("error"):
        return {"status":"failed","error_type":"provider_api_error","http_status":http_status,"days":{}}
    days = {}
    for day in data.get("weather") or []:
        day_date = day.get("date")
        if not day_date: continue
        hourly = {}
        for item in day.get("hourly") or []:
            try: hour = int(str(item.get("time","")).zfill(4)) // 100
            except (TypeError,ValueError): continue
            if hour not in DAY_HOURS: continue
            hourly[f"{hour:02d}:00"] = {
                "time":f"{hour:02d}:00","temp_c":number_or_none(item.get("tempC")),
                "feels_like_c":number_or_none(item.get("FeelsLikeC")),
                "rain_probability_pct":number_or_none(item.get("chanceofrain")),
                "precip_mm":number_or_none(item.get("precipMM")),
                "humidity_pct":number_or_none(item.get("humidity")),
            }
        days[day_date] = [hourly[k] for k in sorted(hourly)]
    return {"status":"success" if days else "failed","error_type":None if days else "empty_forecast","http_status":http_status,"days":days}

def fetch_wwo(api_key, lat, lon):
    params = urllib.parse.urlencode({"key":api_key,"q":f"{lat:.5f},{lon:.5f}","num_of_days":14,"tp":1,"fx":"yes","cc":"no","format":"json"})
    payload, status = request_json(WWO_URL + "?" + params)
    return normalize_wwo(payload,status)

def normalize_xweather(payload, http_status):
    if payload.get("success") is False or payload.get("error"):
        error = payload.get("error")
        code = error.get("code") if isinstance(error,dict) else None
        kind = "provider_api_error"
        if code in (401,403): kind = "provider_auth_or_namespace_error"
        elif code == 429: kind = "provider_rate_or_quota_error"
        return {"status":"failed","error_type":kind,"http_status":http_status,"days":{}}
    response = payload.get("response") or []
    if not response: return {"status":"failed","error_type":"empty_response","http_status":http_status,"days":{}}
    days = {}
    for item in response[0].get("periods") or []:
        raw_time = item.get("dateTimeISO") or item.get("validTime")
        if not raw_time: continue
        try:
            dt = datetime.fromisoformat(str(raw_time).replace("Z","+00:00"))
            if dt.tzinfo is None: dt = dt.replace(tzinfo=TZ)
            dt = dt.astimezone(TZ)
        except ValueError: continue
        if dt.hour not in DAY_HOURS: continue
        day_key = dt.date().isoformat()
        days.setdefault(day_key,{})[dt.strftime("%H:%M")] = {
            "time":dt.strftime("%H:%M"),"temp_c":number_or_none(item.get("tempC")),
            "feels_like_c":number_or_none(item.get("feelslikeC")),
            "rain_probability_pct":number_or_none(item.get("pop")),
            "precip_mm":number_or_none(item.get("precipMM")),
            "humidity_pct":number_or_none(item.get("humidity")),
        }
    normalized = {d:[rows[k] for k in sorted(rows)] for d,rows in days.items()}
    return {"status":"success" if normalized else "failed","error_type":None if normalized else "empty_forecast","http_status":http_status,"days":normalized}

def fetch_xweather(client_id, client_secret, lat, lon, issue_date):
    end_date = issue_date + timedelta(days=14)
    params = urllib.parse.urlencode({
        "client_id":client_id,"client_secret":client_secret,"filter":"1hr",
        "from":f"{issue_date.isoformat()}T00:00:00+08:00",
        "to":f"{end_date.isoformat()}T23:00:00+08:00","limit":400,
    })
    location = urllib.parse.quote(f"{lat:.5f},{lon:.5f}",safe=",")
    payload,status = request_json(f"{XW_FORECAST_URL}/{location}?{params}")
    return normalize_xweather(payload,status)

def fetch_course(course, wwo_key, x_id, x_secret):
    name = course["name"]
    result = {"course":name,"providers":{}}
    if not isinstance(course.get("lat"),(int,float)) or not isinstance(course.get("lon"),(int,float)):
        for p in ("WWO","Xweather"):
            result["providers"][p] = {"status":"failed","error_type":"course_coordinates_missing","days":{}}
        return result
    lat,lon = course["lat"],course["lon"]
    try:
        result["providers"]["WWO"] = fetch_wwo(wwo_key,lat,lon) if wwo_key else {"status":"not_configured","error_type":"secret_missing","days":{}}
    except Exception as exc: result["providers"]["WWO"] = safe_error(exc) | {"days":{}}
    try:
        result["providers"]["Xweather"] = fetch_xweather(x_id,x_secret,lat,lon,datetime.now(TZ).date()) if x_id and x_secret else {"status":"not_configured","error_type":"secret_missing","days":{}}
    except Exception as exc: result["providers"]["Xweather"] = safe_error(exc) | {"days":{}}
    return result

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--course-index",required=True,type=Path)
    parser.add_argument("--output",required=True,type=Path)
    parser.add_argument("--workers",type=int,default=4)
    args=parser.parse_args()
    issue_date=datetime.now(TZ).date()
    if args.output.exists():
        raise SystemExit("Immutable provider forecast vintage already exists; refusing to overwrite it.")
    wwo_key=os.getenv("WORLD_WEATHER_ONLINE_API_KEY","").strip()
    x_id=os.getenv("XWEATHER_CLIENT_ID","").strip()
    x_secret=os.getenv("XWEATHER_CLIENT_SECRET","").strip()
    if not wwo_key or not x_id or not x_secret:
        raise SystemExit("Required provider secrets are not available to this workflow; values were not inspected.")
    courses=course_rows(args.course_index)
    valid_dates=[(issue_date+timedelta(days=i)).isoformat() for i in range(1,17)]
    report={
        "schema_version":1,"issue_date":issue_date.isoformat(),
        "issued_at_taipei":datetime.now(TZ).isoformat(),"timezone":"Asia/Taipei",
        "scope":"Taiwan 57 golf courses","valid_dates":valid_dates,
        "sources":["WWO","Xweather"],"forecast_horizons_days":{"WWO":14,"Xweather":15},
        "rainfall_hour_alignment":{"WWO":"timestamped-hour-period","Xweather":"timestamped-hour-period"},
        "temperature_alignment":"point-in-time local valid hour",
        "course_count_expected":EXPECTED_COURSES,
        "courses":{},"coverage":{},
        "security":{"credential_values_logged":False,"credential_values_archived":False,
                    "raw_provider_payloads_archived":False,"production_cache_written":False},
    }
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1,min(args.workers,6))) as pool:
        futures=[pool.submit(fetch_course,c,wwo_key,x_id,x_secret) for c in courses]
        for future in concurrent.futures.as_completed(futures):
            item=future.result()
            report["courses"][item["course"]]=item
    for provider in ("WWO","Xweather"):
        success=sum(report["courses"][n]["providers"].get(provider,{}).get("status")=="success" for n in report["courses"])
        report["coverage"][provider]={
            "success_courses":success,"failed_courses":EXPECTED_COURSES-success,
            "hourly_rows_by_valid_date":{
                d:sum(len(report["courses"][n]["providers"].get(provider,{}).get("days",{}).get(d,[])) for n in report["courses"])
                for d in valid_dates
            },
        }
    args.output.parent.mkdir(parents=True,exist_ok=True)
    temp=args.output.with_suffix(args.output.suffix+".tmp")
    with gzip.open(temp,"wt",encoding="utf-8",compresslevel=6) as handle:
        json.dump(report,handle,ensure_ascii=False,separators=(",",":"))
    temp.replace(args.output)
    print(json.dumps({"issue_date":report["issue_date"],"course_count":len(report["courses"]),
                      "coverage":report["coverage"],"archive":str(args.output),"security":report["security"]},
                     ensure_ascii=False,indent=2))
    if len(report["courses"])!=EXPECTED_COURSES:
        raise SystemExit("Refusing success: incomplete 57-course forecast archive.")

if __name__=="__main__": main()
