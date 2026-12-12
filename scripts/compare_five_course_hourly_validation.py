#!/usr/bin/env python3
"""Build the 19:00 Taiwan daily validation report from immutable hourly snapshots."""
import json, math, sys
from pathlib import Path
from datetime import datetime
from zoneinfo import ZoneInfo

TZ=ZoneInfo("Asia/Taipei")
ROOT=Path(sys.argv[1] if len(sys.argv)>1 else "validation-data/hourly")
OUT=Path(sys.argv[2] if len(sys.argv)>2 else "/tmp/five-course-daily-report.json")
TODAY=datetime.now(TZ).date().isoformat()
COURSES=("礁溪","東方","美麗華","林口","大溪")
SOURCES=("PWA","Foreca","VisualCrossing","WeatherAPI","OpenWeather","AccuWeather")

def num(v):
    return isinstance(v,(int,float)) and not isinstance(v,bool) and math.isfinite(v)

def within_minutes(observed, target, tolerance=10):
    if not observed or not target: return False
    try:
        a=datetime.fromisoformat(str(observed))
        b=datetime.fromisoformat(str(target))
        if a.tzinfo is None: a=a.replace(tzinfo=TZ)
        if b.tzinfo is None: b=b.replace(tzinfo=TZ)
        return abs((a-b).total_seconds()) <= tolerance*60
    except (TypeError,ValueError):
        return False

def metric(pairs):
    rain=[(a,f) for a,f in pairs if num(a) and num(f)]
    return {"paired_hours":len(rain),
        "rainfall_mae_mm":round(sum(abs(a-f) for a,f in rain)/len(rain),3) if rain else None,
        "rainfall_pairs":len(rain)}

def temp_metric(pairs):
    vals=[(a,f) for a,f in pairs if num(a) and num(f)]
    return {"paired_hours":len(vals),
        "temperature_mae_c":round(sum(abs(a-f) for a,f in vals)/len(vals),3) if vals else None}

def probability_metric(pairs):
    vals=[(actual,prob) for actual,prob in pairs if num(actual) and num(prob) and 0<=prob<=100]
    if not vals:
        return {"probability_pairs":0,"rain_probability_brier_score":None,"rain_event_hit_rate_pct":None,
                "rain_event_hits":0,"rain_event_misses":0,"rain_false_alarms":0}
    brier=sum(((prob/100)-(1 if actual>0.1 else 0))**2 for actual,prob in vals)/len(vals)
    hits=sum(1 for actual,prob in vals if actual>0.1 and prob>=50)
    misses=sum(1 for actual,prob in vals if actual>0.1 and prob<50)
    false=sum(1 for actual,prob in vals if actual<=0.1 and prob>=50)
    events=hits+misses
    return {"probability_pairs":len(vals),"rain_probability_brier_score":round(brier,4),
        "rain_event_hit_rate_pct":round(hits/events*100,1) if events else None,
        "rain_event_hits":hits,"rain_event_misses":misses,"rain_false_alarms":false}

def model_rows(pwa, target):
    out={}
    models=(pwa or {}).get("model_rows") or {}
    for model,rows in models.items():
        if not isinstance(rows,list): continue
        for row in rows:
            t=str(row.get("time",""))
            if t[:5]==target[-5:]:
                out[model]={"temperature_c":row.get("temp"),"precipitation_mm":row.get("mm"),
                            "precipitation_probability_pct":row.get("rain")}
    return out

def main():
    folder=ROOT/TODAY
    files=sorted(folder.glob("*.json")) if folder.exists() else []
    snapshots=[]; errors=[]
    for path in files:
        try:
            d=json.loads(path.read_text(encoding="utf-8"))
            if d.get("kind")=="five_course_hourly_validation": snapshots.append(d)
        except Exception as e: errors.append({"file":path.name,"error":str(e)})
    raw_snapshot_count=len(snapshots)
    by_hour={}
    for snap in snapshots:
        hour=snap.get("target_hour")
        if hour:
            old=by_hour.get(hour)
            if old is None or str(snap.get("fetched_at",""))>str(old.get("fetched_at","")):
                by_hour[hour]=snap
    snapshots=[by_hour[k] for k in sorted(by_hour)]
    expected_hours=[f"{TODAY}T{h:02d}:00" for h in range(6,19)]
    missing_hours=[h for h in expected_hours if h not in by_hour]
    report={"schema_version":1,"kind":"five_course_daily_validation_report",
        "report_date":TODAY,"generated_at":datetime.now(TZ).isoformat(timespec="seconds"),
        "timezone":"Asia/Taipei","expected_hourly_runs":13,"raw_snapshot_files":raw_snapshot_count,
        "received_snapshots":len(snapshots),"missing_hours":missing_hours,
        "collection_coverage_pct":round(len(snapshots)/13*100,1),
        "collection_errors":errors,"courses":{}}
    for course in COURSES:
        per_source={s:{"rain_pairs":[],"temp_pairs":[],"probability_pairs":[],"status_counts":{},"hourly_coverage":0} for s in SOURCES if s!="PWA"}
        cwa_hours=set(); cwa_temp_hours=set(); cwa_rain_hours=set(); ten_min_fallback_hours=0
        for snap in snapshots:
            target=snap.get("target_hour","")
            actual=(snap.get("cwa_courses") or {}).get(course) or {}
            weather=actual.get("weather_observation") or {}
            rain=actual.get("hourly_rain_observation") or {}
            obs_t=str(weather.get("observation_time") or "")
            rain_t=str(rain.get("period_end") or "")
            if within_minutes(obs_t,target,10) and num(weather.get("temperature_c")): cwa_temp=weather["temperature_c"]
            else: cwa_temp=None
            cwa_rain=rain.get("past_1hr_mm") if within_minutes(rain_t,target,10) else None
            if cwa_temp is not None: cwa_temp_hours.add(target)
            if num(cwa_rain): cwa_rain_hours.add(target)
            evidence=actual.get("rainfall_evidence") or {}
            if evidence.get("interval_minutes")==10 and num(evidence.get("amount_mm")): ten_min_fallback_hours+=1
            if cwa_temp is not None or num(cwa_rain): cwa_hours.add(target)
            course_data=(snap.get("courses") or {}).get(course) or {}
            for source in ("Foreca","VisualCrossing","WeatherAPI","OpenWeather","AccuWeather"):
                p=(course_data.get("providers") or {}).get(source) or {}
                status=p.get("status","missing")
                per_source[source]["status_counts"][status]=per_source[source]["status_counts"].get(status,0)+1
                rows=p.get("hourly") or []
                match=next((r for r in rows if str(r.get("valid_time",""))[:13]==target[:13]),None)
                if match:
                    per_source[source]["hourly_coverage"]+=1
                    per_source[source]["rain_pairs"].append((cwa_rain,match.get("precipitation_mm")))
                    per_source[source]["temp_pairs"].append((cwa_temp,match.get("temperature_c")))
                    per_source[source]["probability_pairs"].append((cwa_rain,match.get("precipitation_probability_pct")))
            pwa=course_data.get("pwa") or {}
            models=model_rows(pwa,target)
            for model,row in models.items():
                key="PWA:"+model
                if key not in per_source: per_source[key]={"rain_pairs":[],"temp_pairs":[],"probability_pairs":[],"status_counts":{},"hourly_coverage":0}
                per_source[key]["hourly_coverage"]+=1
                per_source[key]["rain_pairs"].append((cwa_rain,row.get("precipitation_mm")))
                per_source[key]["temp_pairs"].append((cwa_temp,row.get("temperature_c")))
                per_source[key]["probability_pairs"].append((cwa_rain,row.get("precipitation_probability_pct")))
        summaries={}
        for source,data in per_source.items():
            summaries[source]={**metric(data["rain_pairs"]),**temp_metric(data["temp_pairs"]),
                **probability_metric(data["probability_pairs"]),
                "hourly_forecast_matches":data["hourly_coverage"],"collection_status":data["status_counts"]}
        latest=(snapshots[-1].get("cwa_courses") or {}).get(course,{}) if snapshots else {}
        def station_brief(value):
            value=value or {}
            return {k:value.get(k) for k in ("station_id","station_name","distance_km","representativeness","observation_time")}
        report["courses"][course]={"cwa_valid_hours":len(cwa_hours),
            "cwa_temperature_valid_hours":len(cwa_temp_hours),"cwa_hourly_rain_valid_hours":len(cwa_rain_hours),
            "ten_minute_fallback_evidence_hours":ten_min_fallback_hours,
            "cwa_station_selection":{"weather":station_brief(latest.get("weather_observation")),
                "hourly_rain":station_brief(latest.get("hourly_rain_observation")),
                "ten_minute_rain":station_brief(latest.get("ten_minute_rain_observation"))},
            "sources":summaries}
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    md=OUT.with_suffix(".md")
    lines=[f"# 五球場逐時天氣驗證｜{TODAY}","",
        f"- 收集快照：{len(snapshots)}/13（{report['collection_coverage_pct']}%）",
        "- 雨量只使用 CWA Past1hr 與來源同一有效小時的逐時降雨量；10 分鐘雨量不換算成逐時值。",
        "- 缺值不補零；未配置的來源保留為未配置，不列入誤差平均。",""]
    for course,data in report["courses"].items():
        stations=data["cwa_station_selection"]
        weather_station=stations["weather"] or {}
        rain_station=stations["hourly_rain"] or {}
        lines += [f"## {course}",f"CWA 可配對觀測小時：{data['cwa_valid_hours']}；氣溫：{data['cwa_temperature_valid_hours']}；逐時雨量：{data['cwa_hourly_rain_valid_hours']}；10 分鐘補充證據：{data['ten_minute_fallback_evidence_hours']}",
            f"氣象站：{weather_station.get('station_name') or 'N/A'}（{weather_station.get('station_id') or 'N/A'}，{weather_station.get('distance_km') if weather_station.get('distance_km') is not None else 'N/A'} km）；雨量站：{rain_station.get('station_name') or 'N/A'}（{rain_station.get('station_id') or 'N/A'}，{rain_station.get('distance_km') if rain_station.get('distance_km') is not None else 'N/A'} km）","",
            "|來源|雨量配對時數|雨量 MAE (mm)|降雨機率 Brier|降雨事件命中率|氣溫配對時數|氣溫 MAE (°C)|逐時匹配|狀態|",
            "|---|---:|---:|---:|---:|---:|---:|---:|---|"]
        for source,m in data["sources"].items():
            status=", ".join(f"{k}:{v}" for k,v in m["collection_status"].items()) or "無資料"
            lines.append(f"|{source}|{m['rainfall_pairs']}|{m['rainfall_mae_mm'] if m['rainfall_mae_mm'] is not None else 'N/A'}|{m['rain_probability_brier_score'] if m['rain_probability_brier_score'] is not None else 'N/A'}|{m['rain_event_hit_rate_pct'] if m['rain_event_hit_rate_pct'] is not None else 'N/A'}%|{m['paired_hours']}|{m['temperature_mae_c'] if m['temperature_mae_c'] is not None else 'N/A'}|{m['hourly_forecast_matches']}|{status}|")
        lines.append("")
    md.write_text("\n".join(lines),encoding="utf-8")
    print(json.dumps({"report_date":TODAY,"snapshots":len(snapshots),"courses":len(report["courses"]),
        "json":str(OUT),"markdown":str(md)},ensure_ascii=False))
    if len(report["courses"])!=5: raise SystemExit("Daily report incomplete.")

if __name__=="__main__": main()
