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
                  "weather_code":r.get("code"),"wind_speed_kmh":r.get("wind"),"wind_gust_kmh":r.get("gust"),"wind_direction_deg":r.get("dir"),"relative_humidity_pct":r.get("rh"),"cloud_cover_pct":r.get("cloud"),"uv_index":r.get("uv"),"available":any(numeric(r.get(k)) for k in ("temp","feel","wind","gust","dir","rh","cloud","uv","code")),"rain_available":numeric(r.get("mm")) or numeric(r.get("rain"))})
    return result

def normalize_provider(entry,day,provider):
    block=(((entry.get(day) or {}).get("providers") or {}).get(provider) or {})
    if block.get("status")!="ok":return []
    out=[]
    for r in block.get("hourly") or []:
        dt=parse_time(r.get("time"))
        if not dt or dt.astimezone(TZ).date().isoformat()!=day:continue
        clock=dt.astimezone(TZ).strftime("%H:%M")
        if clock not in HOURS and not (provider=="Visual Crossing" and clock=="05:00"):continue
        out.append({
          "valid_time_local":dt.astimezone(TZ).isoformat(),
          "temperature_c":r.get("temperature_2m"),"feels_like_c":r.get("apparent_temperature"),
          "precipitation_probability_pct":r.get("precipitation_probability"),
          "precipitation_mm":r.get("precipitation"),"weather_code":r.get("weather_code"),
          "wind_speed_kmh":r.get("wind_speed_10m"),"wind_gust_kmh":r.get("wind_gusts_10m"),
          "wind_direction_deg":r.get("wind_direction_10m"),"relative_humidity_pct":r.get("relative_humidity_2m"),
          "cloud_cover_pct":r.get("cloud_cover"),"uv_index":r.get("uv_index"),
          "conditions":r.get("conditions")})
    return out


def median(values):
    vals=sorted(float(v) for v in values if isinstance(v,(int,float)) and not isinstance(v,bool))
    if not vals:return None
    n=len(vals);return vals[n//2] if n%2 else (vals[n//2-1]+vals[n//2])/2

def numeric(v):
    return isinstance(v,(int,float)) and not isinstance(v,bool)

def daily_temperature_outlier_sources(source_rows, names, weather_times):
    """Exact port of dailyTemperatureOutlierSources() in the browser."""
    flags={}
    valid_counts={}
    for name in names:
        rows=[r for r in source_rows.get(name,[]) if r.get("time") in HOURS
              and r.get("available") is not False and numeric(r.get("temp"))]
        valid_counts[name]=len(rows)
    for clock in weather_times:
        valid=[]
        for name in names:
            row=next((x for x in source_rows.get(name,[]) if x.get("time")==clock),None)
            if row and row.get("available") is not False and numeric(row.get("temp")):
                valid.append((name,row))
        if len(valid)<4: continue
        center=median([row["temp"] for _,row in valid])
        support=sum(abs(float(row["temp"])-center)<=2.5 for _,row in valid)
        required=max(4, int(__import__("math").ceil(len(valid)*0.625)))
        if support<required: continue
        for name,row in valid:
            if abs(float(row["temp"])-center)>=4:
                flags[name]=flags.get(name,0)+1
    excluded=set()
    for name,count in flags.items():
        valid=valid_counts.get(name,0)
        if count>=3 and valid>0 and count/valid>=0.25:
            excluded.add(name)
    return excluded

def fetch_ensemble_rain_probabilities(lat,lon,day):
    """Use ICON native hourly probabilities; preserve ECMWF/GFS native 3-hour intervals separately."""
    from concurrent.futures import ThreadPoolExecutor, as_completed
    from urllib.parse import urlencode
    models=[
        ("DWD ICON EPS","icon_seamless",7),
        ("ECMWF IFS ENS","ecmwf_ifs025",15),
        ("NOAA GFS ENS","gfs_seamless",10),
    ]
    def one(label,model,forecast_days):
        query=urlencode({"latitude":lat,"longitude":lon,"hourly":"precipitation",
                         "models":model,"timezone":"Asia/Taipei","forecast_days":forecast_days,
                         "temporal_resolution":"native"})
        data=get_json("https://ensemble-api.open-meteo.com/v1/ensemble?"+query)
        h=data.get("hourly") or {}; times=h.get("time") or []
        keys=[k for k in h if __import__("re").fullmatch(r"precipitation_member\\d+",k,__import__("re").I)]
        if len(keys)<10: raise RuntimeError(label+" ensemble members insufficient")
        hourly_rows={}; interval_rows=[]; native_steps=set()
        for i in range(1,len(times)):
            stamp,previous=times[i],times[i-1]
            if not stamp.startswith(day+"T"): continue
            clock=stamp[11:16]
            if clock not in HOURS: continue
            current_dt=datetime.fromisoformat(stamp)
            previous_dt=datetime.fromisoformat(previous)
            minutes=int((current_dt-previous_dt).total_seconds()/60)
            if minutes<=0: continue
            native_steps.add(minutes)
            vals=[float(h[k][i]) for k in keys if i<len(h[k]) and numeric(h[k][i])]
            if not vals: continue
            prob=sum(v>0.1 for v in vals)/len(vals)*100
            record={"probability_pct":round(prob,1),"valid_members":len(vals),
                    "interval_minutes":minutes,"interval_start_local":previous[11:16],
                    "interval_end_local":clock,"mean_precipitation_mm":round(sum(vals)/len(vals),3)}
            if minutes==60:
                hourly_rows[clock]=record
            else:
                interval_rows.append({"model":label,**record})
        return {"name":label,"model":model,"forecast_days":forecast_days,"member_count":len(keys),
                "hourly_rows":hourly_rows,"interval_rows":interval_rows,
                "native_interval_minutes":sorted(native_steps)}
    systems=[]
    failures=[]
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures=[pool.submit(one,label,model,forecast_days) for label,model,forecast_days in models]
        for future in as_completed(futures):
            try: systems.append(future.result())
            except Exception as exc: failures.append(str(exc))
    icon=next((s for s in systems if s["model"]=="icon_seamless"),None)
    out=dict(icon["hourly_rows"]) if icon else {}
    interval_rows=[row for system in systems for row in system["interval_rows"]]
    expected=set(HOURS)
    missing=expected-set(out)
    fallback_used=False
    if missing:
        query=urlencode({"latitude":lat,"longitude":lon,"hourly":"precipitation_probability",
                         "timezone":"Asia/Taipei","forecast_days":16})
        data=get_json("https://api.open-meteo.com/v1/forecast?"+query)
        h=data.get("hourly") or {}
        for i,stamp in enumerate(h.get("time") or []):
            clock=stamp[11:16]
            vals=h.get("precipitation_probability") or []
            if stamp.startswith(day+"T") and clock in missing and i<len(vals) and numeric(vals[i]):
                out[clock]={"probability_pct":float(vals[i]),"valid_members":None,
                            "interval_minutes":60,"interval_start_local":None,
                            "interval_end_local":clock,"mean_precipitation_mm":None,
                            "fallback_source":"Open-Meteo Best Match"}
                fallback_used=True
    meta={
        "source":"icon_native_hourly_with_best_match_gaps" if fallback_used else "icon_native_hourly",
        "hourly_probability_model":"DWD ICON EPS native 60-minute intervals only",
        "three_hour_models_not_mixed_into_hourly_probability":True,
        "successful_systems":[{"name":s["name"],"model":s["model"],"forecast_days":s["forecast_days"],
            "member_count":s["member_count"],"hourly_rows":len(s["hourly_rows"]),
            "interval_rows":len(s["interval_rows"]),
            "native_interval_minutes":s["native_interval_minutes"]} for s in systems],
        "native_interval_rows":interval_rows,
        "model_request_failures":failures,
        "best_match_gap_fill_used":fallback_used,
        "hourly_coverage":len(out)
    }
    if not out: raise RuntimeError("No valid native hourly ensemble or Best Match rain probabilities")
    return {clock:row["probability_pct"] for clock,row in out.items()},meta

def build_pwa_composite(item,day,ensemble_data=None):
    """Port browser consensusRows(), current weights and ensemble fallback."""
    sources={}
    for model,rows in (item["sources"].get("PWA_models") or {}).items():
        sources[model]=[]
        for r in rows:
            clock=r["valid_time_local"][11:16]
            sources[model].append({"time":clock,"rainTime":clock,"temp":r["temperature_c"],
                "feel":r["feels_like_c"],"rain":r["precipitation_probability_pct"],
                "mm":r["precipitation_mm"],"available":r["available"],
                "rainAvailable":numeric(r["precipitation_probability_pct"]) or numeric(r["precipitation_mm"]),
                "code":r["weather_code"]})
    for provider in ("Visual_Crossing","Foreca"):
        label="Visual Crossing" if provider=="Visual_Crossing" else "Foreca"
        for r in item["sources"].get(provider) or []:
            clock=r["valid_time_local"][11:16]
            is_vc=provider=="Visual_Crossing"
            h=int(clock[:2])
            sources.setdefault(label,[]).append({
                "time":(f"{h+1:02d}:00" if h<=17 else None) if is_vc else clock,
                "rainTime":clock if (not is_vc or 6<=h<=18) else None,
                "temp":r["temperature_c"],"feel":r["feels_like_c"],
                "rain":r["precipitation_probability_pct"],"mm":r["precipitation_mm"],
                "available":any(numeric(r.get(k)) for k in ("temperature_c","feels_like_c","wind_speed_kmh","wind_gust_kmh","wind_direction_deg","relative_humidity_pct","cloud_cover_pct","uv_index")),
                "rainAvailable":numeric(r["precipitation_probability_pct"]) or numeric(r["precipitation_mm"]),
                "code":r["weather_code"]})
    names=list(sources)
    weather_times=sorted({r.get("time") for rows in sources.values() for r in rows if r.get("time") in HOURS})
    excluded=daily_temperature_outlier_sources(sources,names,weather_times)
    times=sorted({t for rows in sources.values() for r in rows for t in (r.get("time"),r.get("rainTime")) if t and t in HOURS})
    rain_fallback_needed=any(
        sum(numeric(r.get("rain")) for rows in sources.values() for r in rows
            if (r.get("rainTime") if "rainTime" in r else r.get("time"))==clock
            and r.get("rainAvailable",r.get("available") is not False))<3
        for clock in times)
    ensemble_rows,ensemble_meta=ensemble_data or ({},{"source":"not_requested","successful_systems":0,"systems":[]})
    if rain_fallback_needed and ensemble_data is None:
        try: ensemble_rows,ensemble_meta=fetch_ensemble_rain_probabilities(item["lat"],item["lon"],day)
        except Exception as e: ensemble_meta={"source":"unavailable","error":str(e),"successful_systems":0,"systems":[]}
    out=[]
    for clock in times:
        weather=[r for rows in sources.values() for r in rows if r.get("time")==clock and r.get("available")]
        temperature_weather=[r for name,rows in sources.items() for r in rows
                             if name not in excluded and r.get("time")==clock and r.get("available") and numeric(r.get("temp"))]
        rainrows=[r for rows in sources.values() for r in rows if r.get("rainTime")==clock and r.get("rainAvailable")]
        prob_count=sum(numeric(r.get("rain")) for r in rainrows)
        amount_count=sum(numeric(r.get("mm")) for r in rainrows)
        source_probability=median([r.get("rain") for r in rainrows])
        ensemble_used=False
        if prob_count<3 and clock in ensemble_rows:
            source_probability=ensemble_rows[clock]
            ensemble_used=True
        codes=[r["code"] for r in weather if numeric(r.get("code"))]
        counts={}; [counts.__setitem__(v,counts.get(v,0)+1) for v in codes]; code=max(counts,key=counts.get) if codes else None
        out.append({"valid_time_local":f"{day}T{clock}:00+08:00",
            "temperature_c":median([r.get("temp") for r in temperature_weather]),
            "feels_like_c":median([r.get("feel") for r in temperature_weather]),
            "precipitation_probability_pct":source_probability,
            "precipitation_mm":median([r.get("mm") for r in rainrows]),
            "weather_code":code,"weather_source_count":len(weather),
            "rain_probability_source_count":prob_count,"rain_amount_source_count":amount_count,
            "rain_probability_method":"historical_weighted" if False else ("ensemble_fallback" if ensemble_used else ("source_median" if prob_count>=3 else "source_median_insufficient")),
            "rain_probability_ensemble_used":ensemble_used,
            "rain_amount_method":"source_median" if amount_count>=3 else "available_source_median",
            "temperature_excluded_sources":sorted(excluded),
            "weighting_status":"unweighted_median_current_warmup"})
    item["ensemble_fallback_metadata"]=ensemble_meta
    item["temperature_excluded_sources_for_day"]=sorted(excluded)
    return out

def main():
    fetched=datetime.now(TZ); day=fetched.date().isoformat()
    indexes={name:get_json(url) for name,(url,_) in SOURCES.items()}
    meta={}
    errors=[]
    warnings=[]
    for name,index in indexes.items():
        stamp=parse_time(index.get("generated_at"))
        if not stamp:raise RuntimeError(f"{name} index missing generated_at")
        age=(fetched-stamp.astimezone(TZ)).total_seconds()/3600
        limit=4 if name=="PWA_models" else 12
        freshness="fresh"
        if age < -1:
            freshness="future_dated"
            warnings.append(f"{name} cache timestamp is {age:.2f}h in the future; retained but flagged")
        elif age > limit:
            freshness="stale"
            warnings.append(f"{name} cache stale: {age:.2f}h (limit {limit}h); retained but excluded from any claim of current accuracy")
        meta[name]={"provider_generated_at":index.get("generated_at"),"age_hours":round(age,2),
          "freshness_status":freshness,"freshness_limit_hours":limit,
          "course_count":index.get("course_count"),
          "nominal_interval_hours":3 if name=="Foreca" else 1,
          "coverage_policy":"native timestamps only; no interpolation"}
    snap={"schema_version":1,"snapshot_type":"hourly_forecast_pilot","fetched_at":fetched.isoformat(),
      "target_date":day,"timezone":"Asia/Taipei","requested_hours_local":[f"{h:02d}:00" for h in range(6,19)],
      "source_metadata":meta,
      "api_sources":{
       "AccuWeather":{"status":"not_connected","reason":"API adapter and course location keys not configured"},
       "WeatherAPI":{"status":"not_connected","reason":"API adapter/secret not configured"},
       "OpenWeather":{"status":"not_connected","reason":"One Call 4.0 entitlement and secret not verified"}},
      "courses":{}}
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
        try:
            ensemble_rows,ensemble_meta=fetch_ensemble_rain_probabilities(item["lat"],item["lon"],day)
            item["native_ensemble_diagnostic"]={
                **ensemble_meta,
                "hourly_probability_rows":[{"time":clock,"probability_pct":value}
                    for clock,value in sorted(ensemble_rows.items())]
            }
        except Exception as e:
            ensemble_rows={}
            ensemble_meta={"source":"unavailable","error":str(e),"successful_systems":[],"native_interval_rows":[]}
            item["native_ensemble_diagnostic"]=ensemble_meta
            warnings.append(f"{name}/native ensemble: {e}")
        item["pwa_composite_candidate_from_published_cache"]=build_pwa_composite(item,day,(ensemble_rows,ensemble_meta))
        item["pwa_composite_candidate_status"]={
            "method":"approximation of consensusRows using published cache inputs only",
            "is_exact_browser_display_value":False,
            "limitations":[
                "Historical rain/variable weighting is currently inactive (weights are null); future activation must be mirrored before this candidate can represent the display",
                "Uses published cache inputs; browser may use live API rows when cache is stale or unavailable",
                "The collector runs outside the browser and cannot prove byte-for-byte identity with the rendered page"
            ],
            "temperature_outlier_filter":"ported from browser dailyTemperatureOutlierSources",
            "rain_probability_fallback":"ICON native hourly members only; ECMWF/GFS native 3-hour intervals retained separately; Best Match fills missing hourly timestamps",
            "note":"Diagnostic candidate only; not the exact rendered PWA value. Includes current unweighted warm-up logic, temperature source exclusion, VC rain-period alignment and native-resolution-safe rain-probability fallback."
        }
        snap["courses"][name]=item
        # Require at least 9 of the 13 daylight hours for each source/model.
        for source, data in item["sources"].items():
            if isinstance(data, dict) and "status" in data:
                continue
            if source == "PWA_models":
                for model, rows in data.items():
                    if len(rows) < 9:
                        errors.append(f"{name}/{model}: only {len(rows)}/13 hourly rows")
            else:
                minimum_rows=4 if source=="Foreca" else 9
                if len(data)<minimum_rows:
                    errors.append(f"{name}/{source}: only {len(data)} native rows (minimum {minimum_rows})")
                elif len(data)<9:
                    warnings.append(f"{name}/{source}: {len(data)}/13 native timestamps; retained without interpolation")
    out=Path(os.environ.get("SNAPSHOT_OUTPUT","hourly-forecast-snapshot.json"))
    out.write_text(json.dumps(snap,ensure_ascii=False,indent=2),encoding="utf-8")
    counts={}
    for course,item in snap["courses"].items():
        counts[course]={}
        for source,data in item["sources"].items():
            counts[course][source]=(sum(len(v) for v in data.values()) if source=="PWA_models" and isinstance(data,dict) and "status" not in data else len(data) if isinstance(data,list) else 0)
    print(json.dumps({"status":"partial" if errors else "captured","fetched_at":fetched.isoformat(),
      "courses":len(snap["courses"]),"row_counts":counts,"errors":errors,"warnings":warnings,"output":str(out)},ensure_ascii=False))
    if errors:raise RuntimeError("One or more cache/course pairs failed; snapshot artifact retained for diagnosis")

if __name__=="__main__":main()
