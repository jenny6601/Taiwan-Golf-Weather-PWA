#!/usr/bin/env python3
"""Build a twelve-source fusion cache from the six-model cache and six-provider probe."""
import argparse, json
from datetime import datetime, timezone
from scripts.twelve_source_fusion import build_course_day

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--models",required=True)
    p.add_argument("--providers",required=True)
    p.add_argument("--output",required=True)
    a=p.parse_args()
    models=json.load(open(a.models,encoding="utf-8"))
    report=json.load(open(a.providers,encoding="utf-8"))
    day=report["target_date"]
    docs={}
    # Probe report contains provider-specific course payloads; convert them into
    # the cache layout consumed by the shared normalizer.
    for source in ("Visual Crossing","Foreca"):
        docs[source]={"courses":{}}
        for course,entry in report.get("sources",{}).get(source,{}).get("courses",{}).items():
            if entry.get("status")=="ok":
                docs[source]["courses"].setdefault(course,{})[day]={"providers":{source:{"status":"ok","hourly":entry.get("rows",[])}}}
    results=[]
    for course,entry in (models.get("courses") or {}).items():
        model_day=((entry.get("dates") or {}).get(day) or {})
        extra={}
        for source in ("WeatherAPI","OpenWeather","Xweather","World Weather Online"):
            item=report.get("sources",{}).get(source,{}).get("courses",{}).get(course,{})
            extra[source]=item.get("rows",[]) if item.get("status")=="ok" else []
        result=build_course_day(model_day,course,day,docs,extra)
        # Native 3-hour OpenWeather rainfall amount must not be represented as
        # hourly mm; retain the provider's native interval in source metadata.
        result["source_intervals"]={"OpenWeather":"3-hour accumulation"}
        results.append(result)
    payload={"generated_at":datetime.now(timezone.utc).isoformat(),"date":day,
             "source_count":12,"course_count":len(results),"cwa_role":"verification_only",
             "courses":results}
    with open(a.output,"w",encoding="utf-8") as f: json.dump(payload,f,ensure_ascii=False,indent=2)
    used=sum(1 for c in results if c.get("sources_used"))
    print(f"12-source fusion built: {used}/{len(results)} courses have at least one source")
    for c in results:
        print(f"{c['course']}: max {c['source_count_max']}/12 sources; {len(c['hourly'])} timestamps")

if __name__=="__main__": main()
