#!/usr/bin/env python3
"""Read-only schema probe for archived five-course hourly rainfall verification data."""
from __future__ import annotations
import argparse, gzip, json
from collections import Counter
from pathlib import Path
from typing import Any

COURSES = ["礁溪", "東方", "美麗華", "林口", "大溪"]

def load_gzip(path: Path):
    with gzip.open(path, "rt", encoding="utf-8") as f:
        raw = f.read()
    if path.name.endswith(".jsonl.gz"):
        rows = []
        for line in raw.splitlines():
            if line.strip():
                try: rows.append(json.loads(line))
                except json.JSONDecodeError: pass
        return rows
    return json.loads(raw)

def describe(value: Any, prefix="$", depth=0, out=None):
    if out is None: out = {}
    if depth > 7: return out
    if isinstance(value, dict):
        out[prefix] = {"type":"object", "keys":list(value.keys())[:100]}
        for k,v in list(value.items())[:100]:
            describe(v, f"{prefix}.{k}", depth+1, out)
    elif isinstance(value, list):
        out[prefix] = {"type":"array", "length":len(value)}
        if value:
            describe(value[0], prefix+"[0]", depth+1, out)
            if len(value)>1:
                describe(value[1], prefix+"[1]", depth+1, out)
    else:
        out[prefix] = {"type":type(value).__name__, "sample":value if isinstance(value,(str,int,float,bool)) or value is None else str(value)[:120]}
    return out

def find_course_mentions(value: Any, path="$", hits=None):
    if hits is None: hits=[]
    if isinstance(value, dict):
        for k,v in value.items():
            if any(c in str(k) for c in COURSES):
                hits.append({"path":path+"."+str(k),"value_type":type(v).__name__,"sample":str(v)[:500]})
            find_course_mentions(v,path+"."+str(k),hits)
    elif isinstance(value,list):
        for i,v in enumerate(value[:10000]):
            find_course_mentions(v,f"{path}[{i}]",hits)
    elif isinstance(value,str):
        for c in COURSES:
            if c in value:
                hits.append({"path":path,"value_type":"string","sample":value[:500]})
                break
    return hits

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--date",required=True)
    ap.add_argument("--output-dir",default="audit-output")
    args=ap.parse_args()
    date=args.date
    root=Path(".")
    paths={
      "observations":root/f"observations/{date}.jsonl.gz",
      "forecasts":root/f"forecasts/{date}.json.gz",
      "rain_pairs":root/f"verification/rain-pairs/{date}.json.gz",
    }
    out=Path(args.output_dir); out.mkdir(parents=True,exist_ok=True)
    report={"date":date,"scope":"read-only archive inspection","courses":COURSES,"archives":{}}
    for label,path in paths.items():
        if not path.exists():
            report["archives"][label]={"status":"missing","path":str(path)}
            continue
        data=load_gzip(path)
        schema=describe(data)
        hits=find_course_mentions(data)
        report["archives"][label]={
          "status":"read_ok","path":str(path),"bytes":path.stat().st_size,
          "root_type":type(data).__name__,
          "root_length":len(data) if isinstance(data,(dict,list)) else None,
          "schema":schema,"course_mentions":hits[:300],
          "course_mention_count":len(hits)
        }
    (out/"schema_probe.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
    inventory={k:{x:y for x,y in v.items() if x not in ("schema","course_mentions")} for k,v in report["archives"].items()}
    (out/"archive_inventory.json").write_text(json.dumps(inventory,ensure_ascii=False,indent=2),encoding="utf-8")
    print(json.dumps(inventory,ensure_ascii=False))
    if not all(report["archives"].get(k,{}).get("status")=="read_ok" for k in paths):
        raise SystemExit("One or more source archives are missing or unreadable; refusing success.")
if __name__=="__main__":
    main()
