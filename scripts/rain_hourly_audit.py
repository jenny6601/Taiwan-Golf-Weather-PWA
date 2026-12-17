#!/usr/bin/env python3
"""Read-only extraction of 2026-12-17 archived CWA snapshots for five golf courses."""
from __future__ import annotations
import argparse,gzip,json
from pathlib import Path
COURSES=["礁溪","東方","美麗華","林口","大溪"]
def load(path):
    with gzip.open(path,"rt",encoding="utf-8") as f: raw=f.read()
    if path.name.endswith(".jsonl.gz"):
        return [json.loads(x) for x in raw.splitlines() if x.strip()]
    return json.loads(raw)
def find_records(obj,path="$",hits=None):
    if hits is None: hits=[]
    if isinstance(obj,dict):
        name=obj.get("course_name") or obj.get("courseName") or obj.get("name")
        if isinstance(name,str) and any(c in name for c in COURSES):
            hits.append({"path":path,"record":obj})
        for k,v in obj.items():
            if isinstance(k,str) and any(c in k for c in COURSES):
                hits.append({"path":path+"."+k,"record":v})
            find_records(v,path+"."+str(k),hits)
    elif isinstance(obj,list):
        for i,v in enumerate(obj): find_records(v,f"{path}[{i}]",hits)
    return hits
def main():
    ap=argparse.ArgumentParser();ap.add_argument("--date",required=True);ap.add_argument("--output-dir",default="audit-output");a=ap.parse_args()
    root=Path(".");out=Path(a.output_dir);out.mkdir(parents=True,exist_ok=True)
    files={"observations":root/f"observations/{a.date}.jsonl.gz","forecasts":root/f"forecasts/{a.date}.json.gz","rain_pairs":root/f"verification/rain-pairs/{a.date}.json.gz"}
    result={"date":a.date,"timezone":"Asia/Taipei","courses":COURSES,"archives":{}}
    for label,p in files.items():
        if not p.exists(): result["archives"][label]={"status":"missing"};continue
        data=load(p); matches=find_records(data)
        result["archives"][label]={"status":"read_ok","path":str(p),"bytes":p.stat().st_size,"root_type":type(data).__name__,"root_count":len(data) if hasattr(data,"__len__") else None,"matching_record_count":len(matches),"records":matches}
        if label=="observations":
            result["archives"][label]["snapshots"]=[{"snapshot_at":x.get("snapshot_at"),"source":x.get("source"),"course_count":x.get("course_count"),"coverage":x.get("coverage")} for x in data if isinstance(x,dict)]
    (out/"dec17_five_course_extract.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps({k:{x:y for x,y in v.items() if x!="records"} for k,v in result["archives"].items()},ensure_ascii=False))
    if not all(result["archives"].get(k,{}).get("status")=="read_ok" for k in files): raise SystemExit("Missing/unreadable archive.")
if __name__=="__main__":main()
