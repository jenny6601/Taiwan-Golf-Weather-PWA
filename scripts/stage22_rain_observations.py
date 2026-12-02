#!/usr/bin/env python3
"""Read-only CWA hourly rainfall reconstruction for Stage 22S/22T."""
from __future__ import annotations
import gzip, json, unicodedata
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

TZ=ZoneInfo("Asia/Taipei")
MIN_DISTANCE_KM=15.0
MIN_10M_SAMPLES=6

def normalize_course_name(value):
    return "".join(ch for ch in unicodedata.normalize("NFKC", str(value)).casefold() if ch.isalnum())

def build_actual_hourly(observations_dir: Path, as_of: date, window_days: int=60):
    """Return {normalized_course: {(YYYY-MM-DD, hour): {precip_mm,...}}}."""
    cutoff=as_of-timedelta(days=window_days-1)
    samples=defaultdict(dict)
    for path in sorted(Path(observations_dir).glob("*.jsonl.gz")):
        try:
            file_day=date.fromisoformat(path.name.split(".")[0])
        except ValueError:
            continue
        if file_day<cutoff or file_day>as_of:
            continue
        with gzip.open(path,"rt",encoding="utf-8") as handle:
            for line in handle:
                try: snapshot=json.loads(line)
                except json.JSONDecodeError: continue
                if snapshot.get("snapshot_schema_version",1)<2: continue
                for course_id,item in (snapshot.get("courses") or {}).items():
                    course=item.get("course_name") or course_id
                    station=item.get("station_code")
                    stamp_raw=item.get("station_observed_at")
                    if not station or not stamp_raw or item.get("quality_status")!="passed": continue
                    try:
                        stamp=datetime.fromisoformat(str(stamp_raw).replace("Z","+00:00"))
                        if stamp.tzinfo is None: stamp=stamp.replace(tzinfo=TZ)
                        local=stamp.astimezone(TZ)
                        distance=float(item.get("distance_km"))
                    except (TypeError,ValueError): continue
                    if distance>MIN_DISTANCE_KM: continue
                    hour=(local-timedelta(minutes=1)).hour
                    key=(normalize_course_name(course),local.date().isoformat(),hour,str(station))
                    val10=item.get("precipitation_10m_mm")
                    val1h=item.get("precipitation_1h_mm")
                    samples[key][local.isoformat()]={"at":local,
                        "mm10":float(val10) if isinstance(val10,(int,float)) and val10>=0 else None,
                        "mm1h":float(val1h) if isinstance(val1h,(int,float)) and val1h>=0 else None}
    hourly={}
    for (course,valid_date,hour,station),values in samples.items():
        ten=[v for v in values.values() if v["mm10"] is not None]
        if len(ten)>=MIN_10M_SAMPLES:
            amount=sum(v["mm10"] for v in ten); count=len(ten); method="sum_10min"
        else:
            end=datetime.fromisoformat(valid_date).replace(tzinfo=TZ)+timedelta(hours=hour+1)
            candidates=[v for v in values.values() if v["mm1h"] is not None and abs((v["at"]-end).total_seconds())<=900]
            if not candidates: continue
            chosen=min(candidates,key=lambda v:abs((v["at"]-end).total_seconds()))
            amount=chosen["mm1h"];count=1;method="rolling_1h_fallback"
        key=(course,(valid_date,hour))
        candidate={"precip_mm":round(amount,3),"station_code":station,"sample_count":count,"method":method}
        previous=hourly.get(key)
        if previous is None or (count,station)>(previous["sample_count"],previous["station_code"]):
            hourly[key]=candidate
    result=defaultdict(dict)
    for (course,valid_hour),value in hourly.items():
        result[course][valid_hour]=value
    return dict(result)
