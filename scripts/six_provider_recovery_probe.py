#!/usr/bin/env python3
import json, os, urllib.parse, urllib.request, urllib.error
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
TZ=ZoneInfo("Asia/Taipei")
COURSES={}
def load_courses():
 url="https://raw.githubusercontent.com/jenny6601/Taiwan-Golf-Weather/main/data/forecast_cache.json"
 d=get_json(url)
 courses={}
 for name,item in d.get("courses",{}).items():
  lat=item.get("lat");lon=item.get("lon")
  if lat is not None and lon is not None:courses[name]=(float(lat),float(lon))
 if len(courses)!=57:raise RuntimeError(f"expected 57 course coordinates, found {len(courses)}")
 return courses
DAY=(datetime.now(TZ).date()+timedelta(days=1)).isoformat()
HOURS={f"{h:02d}:00" for h in range(9,16)}
def get_json(url):
 req=urllib.request.Request(url,headers={"User-Agent":"Taiwan-Golf-Weather-recovery-probe/1.0","Accept":"application/json"})
 try:
  with urllib.request.urlopen(req,timeout=30) as r:return json.loads(r.read().decode())
 except urllib.error.HTTPError as e:raise RuntimeError(f"HTTP {e.code}") from None
 except Exception as e:raise RuntimeError(type(e).__name__) from None
def live(fn,keys):
 out={}
 for name,(lat,lon) in COURSES.items():
  try:out[name]={"status":"ok",**fn(lat,lon,*keys)}
  except Exception as e:out[name]={"status":"failed","reason":str(e)}
 return out
def weatherapi(lat,lon,key):
 if not key:raise RuntimeError("WEATHERAPI_KEY secret missing")
 q=urllib.parse.urlencode({"key":key,"q":f"{lat},{lon}","days":3,"aqi":"no","alerts":"no"})
 d=get_json("https://api.weatherapi.com/v1/forecast.json?"+q)
 rows=[r for day in d.get("forecast",{}).get("forecastday",[]) if day.get("date")==DAY for r in day.get("hour",[]) if r.get("time","")[11:16] in HOURS]
 if not rows:raise RuntimeError("no target-date daytime rows")
 return {"rows":rows,"row_count":len(rows),"rain_probability_rows":sum(r.get("chance_of_rain") is not None for r in rows),"precipitation_rows":sum(r.get("precip_mm") is not None for r in rows)}
def openweather(lat,lon,key):
 if not key:raise RuntimeError("OPENWEATHER_API secret missing")
 q=urllib.parse.urlencode({"lat":lat,"lon":lon,"units":"metric","appid":key})
 d=get_json("https://api.openweathermap.org/data/2.5/forecast?"+q)
 rows=[]
 for r in d.get("list",[]):
  dt=datetime.fromtimestamp(r["dt"],timezone.utc).astimezone(TZ)
  if dt.date().isoformat()==DAY and dt.strftime("%H:%M") in HOURS:rows.append(r)
 if not rows:raise RuntimeError("no target-date rows (free endpoint is 3-hourly)")
 return {"rows":rows,"row_count":len(rows),"interval":"3-hour","rain_probability_rows":sum(r.get("pop") is not None for r in rows),"precipitation_rows":sum((r.get("rain") or {}).get("3h") is not None for r in rows)}
def xweather(lat,lon,cid,secret):
 if not cid or not secret:raise RuntimeError("XWEATHER_ID/XWEATHER_SECRET missing")
 q=urllib.parse.urlencode({"client_id":cid,"client_secret":secret,"filter":"1hr"})
 d=get_json(f"https://data.api.xweather.com/forecasts/{lat},{lon}?{q}")
 if d.get("success") is False:raise RuntimeError("API success=false")
 periods=(d.get("response") or [{}])[0].get("periods") or []
 rows=[r for r in periods if str(r.get("dateTimeISO",""))[:10]==DAY and str(r.get("dateTimeISO",""))[11:16] in HOURS]
 if not rows:raise RuntimeError("no target-date daytime hourly rows")
 return {"rows":rows,"row_count":len(rows),"rain_probability_rows":sum(r.get("pop") is not None for r in rows),"precipitation_rows":sum(r.get("precipMM") is not None for r in rows)}
def wwo(lat,lon,key):
 if not key:raise RuntimeError("WORLD_WEATHER_ONLINE_SECRET_KEY missing")
 q=urllib.parse.urlencode({"key":key,"q":f"{lat},{lon}","format":"json","num_of_days":3,"tp":1,"aqi":"no","alerts":"no"})
 d=get_json("https://api.worldweatheronline.com/premium/v1/weather.ashx?"+q)
 if (d.get("data") or {}).get("error"):raise RuntimeError("provider API error")
 days=(d.get("data") or {}).get("weather") or []
 rows=[r for day in days if day.get("date")==DAY for r in day.get("hourly",[]) if str(r.get("time","")).zfill(4)[:2]+":00" in HOURS]
 if not rows:raise RuntimeError("no target-date daytime rows")
 return {"rows":rows,"row_count":len(rows),"rain_probability_rows":sum(r.get("chanceofrain") is not None for r in rows),"precipitation_rows":sum(r.get("precipMM") is not None for r in rows)}
def cache(branch,provider):
 base="https://raw.githubusercontent.com/jenny6601/Taiwan-Golf-Weather-PWA/"
 idx=get_json(base+branch+"/index.json")
 dt=datetime.fromisoformat(str(idx["generated_at"]).replace("Z","+00:00"))
 age=(datetime.now(timezone.utc)-dt.astimezone(timezone.utc)).total_seconds()/3600
 out={}
 for name in COURSES:
  try:
   rel=idx.get("courses",{}).get(name)
   if not rel:raise RuntimeError("course absent")
   doc=get_json(base+branch+"/"+rel)
   entry=doc.get("courses",{}).get(name,{})
   block=((entry.get(DAY) or {}).get("providers") or {}).get(provider,{})
   if block.get("status") not in ("ok","success"):raise RuntimeError("cache status not ok for target date")
   rows=block.get("hourly") or []
   matched=[r for r in rows if str(r.get("time",""))[11:16] in HOURS]
   if age>36:raise RuntimeError(f"stale cache {age:.1f}h")
   if not matched:raise RuntimeError("no 09:00-15:00 rows today")
   out[name]={"status":"ok","rows":matched,"row_count":len(matched),"age_hours":round(age,1)}
  except Exception as e:out[name]={"status":"failed","reason":str(e)}
 return {"generated_at":idx["generated_at"],"courses":out}
def main():
 global COURSES
 COURSES=load_courses()
 report={"checked_at":datetime.now(TZ).isoformat(),"target_date":DAY,"window":"09:00-15:00 Asia/Taipei (next day)","sources":{}}
 for name,branch,provider in [("Visual Crossing","visual-crossing-cache","Visual Crossing"),("Foreca","foreca-cache","Foreca")]:
  try:report["sources"][name]=cache(branch,provider)
  except Exception as e:report["sources"][name]={"error":str(e),"courses":{}}
 report["sources"]["WeatherAPI"]={"courses":live(weatherapi,[os.getenv("WEATHERAPI_KEY","")])}
 report["sources"]["OpenWeather"]={"courses":live(openweather,[os.getenv("OPENWEATHER_API","")])}
 report["sources"]["Xweather"]={"courses":live(xweather,[os.getenv("XWEATHER_ID","") or os.getenv("XWEATHER_CLIENT_ID",""),os.getenv("XWEATHER_SECRET","") or os.getenv("XWEATHER_CLIENT_SECRET","")])}
 report["sources"]["World Weather Online"]={"courses":live(wwo,[os.getenv("WORLD_WEATHER_ONLINE_SECRET_KEY","") or os.getenv("WORLD_WEATHER_ONLINE_API_KEY","") or os.getenv("WWO_API_KEY","")])}
 for s,b in report["sources"].items():
  c=b.get("courses",{});b["success_courses"]=sum(x.get("status")=="ok" for x in c.values());b["failed_courses"]=len(COURSES)-b["success_courses"]
 with open("six-provider-recovery-report.json","w",encoding="utf-8") as f:json.dump(report,f,ensure_ascii=False,indent=2)
 for s,b in report["sources"].items():
  print(f"{s}: {b.get('success_courses',0)}/{len(COURSES)}")
  for c,v in b.get("courses",{}).items():
   if v.get("status")!="ok":print(f"  {c}: {v.get('reason','failed')}")
if __name__=="__main__":main()
