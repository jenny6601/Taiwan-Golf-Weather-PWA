#!/usr/bin/env python3
"""Read-only WeatherAPI forecast probe for the Jiashie golf course."""
import json, os, sys, urllib.parse, urllib.request
from datetime import date, datetime
from zoneinfo import ZoneInfo

TARGET = date.fromisoformat("2027-01-03")
TZ = ZoneInfo("Asia/Taipei")
lat, lon = 24.8389, 121.7389
key = os.getenv("WEATHERAPI_API_KEY", "").strip()
report = {"provider":"WeatherAPI","course":"礁溪高爾夫球場","target_date":"2027-01-03","timezone":"Asia/Taipei"}
if not key:
    report.update(status="not_configured", error_type="secret_missing")
else:
    params = urllib.parse.urlencode({"key":key,"q":f"{lat},{lon}","days":9,"dt":TARGET.isoformat(),"aqi":"no","alerts":"no","lang":"zh"})
    url = "https://api.weatherapi.com/v1/forecast.json?" + params
    try:
        req = urllib.request.Request(url, headers={"Accept":"application/json","User-Agent":"Taiwan-Golf-Weather-PWA-probe/1.0"})
        with urllib.request.urlopen(req, timeout=25) as res:
            data = json.loads(res.read().decode("utf-8"))
            status = res.status
        days = (data.get("forecast") or {}).get("forecastday") or []
        day = next((x for x in days if x.get("date") == TARGET.isoformat()), None)
        if day is None:
            report.update(status="failed", http_status=status, error_type="target_date_not_returned", forecast_dates=[x.get("date") for x in days])
        else:
            rows=[]
            for h in day.get("hour") or []:
                dt=datetime.fromisoformat(h["time"]).replace(tzinfo=TZ)
                if 6 <= dt.hour <= 18:
                    rows.append({
                        "time":dt.strftime("%H:%M"),
                        "temp_c":h.get("temp_c"),
                        "feels_like_c":h.get("feelslike_c"),
                        "rain_probability_pct":h.get("chance_of_rain"),
                        "precip_mm":h.get("precip_mm"),
                        "humidity_pct":h.get("humidity"),
                        "weather":(h.get("condition") or {}).get("text")
                    })
            fields=("temp_c","feels_like_c","rain_probability_pct","precip_mm","humidity_pct","weather")
            report.update(status="success" if rows else "failed",http_status=status,daylight_hours_expected=13,daylight_hours_returned=len(rows),complete_13_hours=len(rows)==13,field_non_null_counts={f:sum(x.get(f) is not None for x in rows) for f in fields},daily_summary={"min_temp_c":day.get("day",{}).get("mintemp_c"),"max_temp_c":day.get("day",{}).get("maxtemp_c"),"total_precip_mm":day.get("day",{}).get("totalprecip_mm"),"chance_of_rain_pct":day.get("day",{}).get("daily_chance_of_rain")},rows=rows)
    except urllib.error.HTTPError as e:
        report.update(status="failed",http_status=e.code,error_type="http_error")
    except Exception as e:
        report.update(status="failed",error_type=type(e).__name__)
print(json.dumps(report,ensure_ascii=False,indent=2))
out=os.getenv("RUNNER_TEMP")
if out:
    with open(out+"/weatherapi-probe.json","w",encoding="utf-8") as f: json.dump(report,f,ensure_ascii=False,indent=2)
sys.exit(0 if report.get("status")=="success" else 1)
