#!/usr/bin/env python3
"""Stage 22K isolated rainfall comparison. Read-only CSV in, JSON report out."""
from __future__ import annotations
import argparse,csv,json,math
from collections import defaultdict
from pathlib import Path
HOURS=[f"{h:02d}:00" for h in range(6,19)]
REQUIRED={"course","date","issue_date","lead_days","hour","version","source","probability","amount_mm","observed_mm"}
AGGREGATES={"FUSED","PWA","FUSION","AVAILABLE_SOURCE_MEDIAN_CONTROL"}
def number(v):
 if v is None or str(v).strip()=="":return None
 try:
  x=float(v);return x if math.isfinite(x) else None
 except (TypeError,ValueError):return None
def load_rows(path):
 with open(path,newline="",encoding="utf-8-sig") as f:
  rd=csv.DictReader(f);missing=REQUIRED-set(rd.fieldnames or [])
  if missing:raise ValueError(f"{path}: missing columns {sorted(missing)}")
  out=[]
  for n,raw in enumerate(rd,2):
   hour=raw["hour"].strip()
   if hour not in HOURS:continue
   p,mm,obs=(number(raw[k]) for k in ("probability","amount_mm","observed_mm"))
   if p is not None and not 0<=p<=100:raise ValueError(f"{path}:{n}: probability must be 0..100")
   if any(x is not None and x<0 for x in (mm,obs)):raise ValueError(f"{path}:{n}: negative rainfall")
   out.append({**raw,"hour":hour,"probability":p,"amount_mm":mm,"observed_mm":obs})
  return out
def event_periods(hours,wet):
 result=[];start=last=None
 for h in hours:
  if wet(h):
   if start is None:start=h
   last=h
  elif start is not None:result.append({"start":start,"end":last});start=last=None
 if start is not None:result.append({"start":start,"end":last})
 return result
def scores(rows,threshold,source):
 groups=defaultdict(dict)
 for r in rows:
  if r["source"].upper()==source.upper():groups[(r["course"],r["date"],r["issue_date"],r["lead_days"])][r["hour"]]=r
 pairs=[r for g in groups.values() for r in g.values() if r["observed_mm"] is not None and (r["probability"] is not None or r["amount_mm"] is not None)]
 prob=[r for r in pairs if r["probability"] is not None];amt=[r for r in pairs if r["amount_mm"] is not None]
 errors=[r["amount_mm"]-r["observed_mm"] for r in amt]
 wet_errors=[r["amount_mm"]-r["observed_mm"] for r in amt if r["observed_mm"]>.1]
 brier=sum((r["probability"]/100-(r["observed_mm"]>.1))**2 for r in prob)/len(prob) if prob else None
 ph=pm=pf=ah=am=af=0;timing=[]
 for (course,day,issue,lead),g in groups.items():
  common={h:r for h,r in g.items() if r["observed_mm"] is not None}
  obs={h for h,r in common.items() if r["observed_mm"]>.1}
  pp={h for h,r in common.items() if r["probability"] is not None and r["probability"]>=threshold}
  ap={h for h,r in common.items() if r["amount_mm"] is not None and r["amount_mm"]>.1}
  ph+=len(obs&pp);pm+=len(obs-pp);pf+=len(pp-obs);ah+=len(obs&ap);am+=len(obs-ap);af+=len(ap-obs)
  ordered=[h for h in HOURS if h in common];op=event_periods(ordered,lambda h:h in obs);fp=event_periods(ordered,lambda h:h in pp)
  if op or fp:
   mins=lambda t:int(t[:2])*60+int(t[3:])
   timing.append({"course":course,"date":day,"issue_date":issue,"lead_days":lead,"observed_periods":op,"forecast_periods":fp,
    "onset_error_min":mins(fp[0]["start"])-mins(op[0]["start"]) if op and fp else None,
    "end_error_min":mins(fp[-1]["end"])-mins(op[-1]["end"]) if op and fp else None})
 return {"n":len(pairs),"probability_n":len(prob),"brier":brier,"amount_n":len(amt),
  "amount_mae_mm":sum(abs(x) for x in errors)/len(errors) if errors else None,
  "amount_rmse_mm":math.sqrt(sum(x*x for x in errors)/len(errors)) if errors else None,
  "amount_bias_mm":sum(errors)/len(errors) if errors else None,"wet_amount_n":len(wet_errors),
  "wet_amount_mae_mm":sum(abs(x) for x in wet_errors)/len(wet_errors) if wet_errors else None,
  "wet_amount_rmse_mm":math.sqrt(sum(x*x for x in wet_errors)/len(wet_errors)) if wet_errors else None,
  "wet_amount_bias_mm":sum(wet_errors)/len(wet_errors) if wet_errors else None,
  "probability_event":{"hits":ph,"misses":pm,"false_alarms":pf,"POD":ph/(ph+pm) if ph+pm else None,"FAR":pf/(ph+pf) if ph+pf else None,"CSI":ph/(ph+pm+pf) if ph+pm+pf else None},
  "amount_event":{"hits":ah,"misses":am,"false_alarms":af,"POD":ah/(ah+am) if ah+am else None,"FAR":af/(ah+af) if ah+af else None,"CSI":ah/(ah+am+af) if ah+am+af else None},
  "event_cases":len(timing),"event_timing":timing}
def coverage(rows):
 by_hour=defaultdict(set);by_source=defaultdict(set)
 for r in rows:
  if r["probability"] is None and r["amount_mm"] is None:continue
  key=(r["version"],r["course"],r["date"],r["issue_date"],r["lead_days"],r["hour"])
  if r["source"].upper() not in AGGREGATES:by_hour[key].add(r["source"])
  by_source[(r["version"],r["source"])].add(key[1:])
 out=defaultdict(list)
 for (v,c,d,i,l,h),src in by_hour.items():out[v].append({"course":c,"date":d,"issue_date":i,"lead_days":l,"hour":h,"source_count":len(src),"sources":sorted(src)})
 return {"hourly_source_coverage":{v:sorted(x,key=lambda z:(z["course"],z["date"],z["issue_date"],int(z["lead_days"]),z["hour"])) for v,x in out.items()},
  "source_valid_hour_counts":{f"{v}|{s}":len(keys) for (v,s),keys in sorted(by_source.items())}}
def paired_rows_and_audit(rows):
 keys=defaultdict(set)
 for r in rows:
  k=(r["course"],r["date"],r["issue_date"],r["lead_days"],r["hour"],r["source"])
  keys[(r["version"],r["source"])].add(k)
 sources=sorted({r["source"] for r in rows})
 common_by_source={s:keys.get(("before",s),set()) & keys.get(("after",s),set()) for s in sources}
 audit={}
 for s in sources:
  b=keys.get(("before",s),set());a=keys.get(("after",s),set());c=common_by_source[s]
  audit[s]={"before_keys":len(b),"after_keys":len(a),"matched_keys":len(c),"before_only":len(b-c),"after_only":len(a-c)}
 common_keys={(v,k) for s,ks in common_by_source.items() for k in ks for v in ("before","after")}
 paired=[r for r in rows if (r["version"],(r["course"],r["date"],r["issue_date"],r["lead_days"],r["hour"],r["source"])) in common_keys]
 return paired,{"by_source":audit,"matched_rows":len(paired),"unmatched_rows":len(rows)-len(paired)}
def compare(path,threshold):
 rows=load_rows(path)
 if not rows:raise ValueError("No matched forecast/observation rows: refusing to emit an empty success report.")
 versions=sorted({r["version"] for r in rows})
 if versions!=["after","before"]:raise ValueError(f"Paired comparison requires both before and after rows; found {versions}.")
 paired,pair_audit=paired_rows_and_audit(rows)
 if not paired:raise ValueError("No identical before/after forecast keys: refusing an unpaired comparison.")
 names=sorted({r["source"] for r in paired})
 report={"input":str(path),"hours":"06:00–18:00","probability_threshold_pct":threshold,
  "scoring_basis":"Only identical course/date/issue_date/lead/hour/source keys present in both before and after versions are scored.",
  "pair_audit":pair_audit,"versions":{},"coverage":coverage(rows),"paired_coverage":coverage(paired),"source_scores":{},"threshold_sensitivity":{}}
 for v in versions:
  subset=[r for r in paired if r["version"]==v]
  report["versions"][v]=scores(subset,threshold,"AVAILABLE_SOURCE_MEDIAN_CONTROL")
  report["source_scores"][v]={n:scores(subset,threshold,n) for n in names}
 for t in (30.0,50.0,70.0):
  report["threshold_sensitivity"][str(t)]={v:scores([r for r in paired if r["version"]==v],t,"AVAILABLE_SOURCE_MEDIAN_CONTROL") for v in versions}
 vc_versions={v for v in versions if any(r["version"]==v and r["source"].casefold()=="visual crossing" for r in rows)}
 vc_matched=pair_audit["by_source"].get("Visual Crossing",{}).get("matched_keys",0)
 if vc_versions!={"before","after"} or vc_matched==0:report["warning"]="Visual Crossing has no identical before/after keys; no VC alignment conclusion is valid."
 report["interpretation_note"]="AVAILABLE_SOURCE_MEDIAN_CONTROL is an unweighted median diagnostic, not the PWA production fusion. Production fusion is not present in the immutable forecast archive."
 return report
def main():
 p=argparse.ArgumentParser();p.add_argument("csv");p.add_argument("--probability-threshold",type=float,default=50.0);p.add_argument("--output",default="stage22k-rainfall-report.json")
 a=p.parse_args();r=compare(a.csv,a.probability_threshold);Path(a.output).write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding="utf-8")
 print(json.dumps({"output":a.output,"versions":list(r["versions"]),"source_count":len(r["source_scores"].get("after",{})),"matched_rows":r["pair_audit"]["matched_rows"]},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
