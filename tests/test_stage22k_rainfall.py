import csv,gzip,json,tempfile,unittest
from pathlib import Path
from scripts.stage22k_rainfall_compare import compare,event_periods,HOURS
from scripts.stage22k_extract_rainfall_pairs import mapped_hour,build_actual
class Stage22KRainfallTests(unittest.TestCase):
 def test_hour_window(self):self.assertEqual((len(HOURS),HOURS[0],HOURS[-1]),(13,"06:00","18:00"))
 def test_vc_interval_alignment_only(self):
  self.assertEqual(mapped_hour("Visual Crossing",5,"after"),6)
  self.assertEqual(mapped_hour("Visual Crossing",6,"before"),6)
  self.assertEqual(mapped_hour("Visual Crossing",6,"after"),7)
  self.assertEqual(mapped_hour("Foreca",6,"after"),6)
  self.assertEqual(mapped_hour("ECMWF IFS",6,"after"),6)
 def test_periods(self):
  h=["06:00","07:00","08:00","09:00","10:00"];wet={"07:00","08:00","10:00"}
  self.assertEqual(event_periods(h,lambda x:x in wet),[{"start":"07:00","end":"08:00"},{"start":"10:00","end":"10:00"}])
 def test_paired_metrics_and_eight_source_coverage(self):
  rows=[]
  for version,prob,mm in [("before",20,0),("after",90,.8)]:
   base={"course":"Jiaoxi","date":"2026-12-01","issue_date":"2026-11-30","lead_days":"1","hour":"07:00","version":version,"observed_mm":.7}
   rows.append({**base,"source":"AVAILABLE_SOURCE_MEDIAN_CONTROL","probability":prob,"amount_mm":mm})
   for source in ["ECMWF IFS","NOAA GFS","DWD ICON","JMA GSM","Canada GEM","ECMWF AIFS","Visual Crossing","Foreca"]:rows.append({**base,"source":source,"probability":prob,"amount_mm":mm})
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/"rain.csv";fields=["course","date","issue_date","lead_days","hour","version","source","probability","amount_mm","observed_mm"]
   with path.open("w",newline="",encoding="utf-8") as f:
    w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
   result=compare(path,50)
  self.assertEqual(result["versions"]["before"]["probability_event"]["hits"],0)
  self.assertEqual(result["versions"]["after"]["probability_event"]["hits"],1)
  self.assertEqual(result["coverage"]["hourly_source_coverage"]["after"][0]["source_count"],8)
  self.assertEqual(result["versions"]["after"]["amount_event"]["hits"],1)
  self.assertNotIn("warning",result)
 def test_unmatched_rows_are_excluded_from_scoring(self):
  rows=[]
  for version in ("before","after"):
   base={"course":"Jiaoxi","date":"2026-12-01","issue_date":"2026-11-30","lead_days":"1","hour":"07:00","version":version,"observed_mm":.7}
   rows.append({**base,"source":"AVAILABLE_SOURCE_MEDIAN_CONTROL","probability":80,"amount_mm":.8})
   rows.append({**base,"source":"Visual Crossing","probability":80,"amount_mm":.8})
  extra={"course":"Jiaoxi","date":"2026-12-01","issue_date":"2026-11-30","lead_days":"1","hour":"08:00","version":"after","observed_mm":0,"source":"Visual Crossing","probability":0,"amount_mm":0}
  rows.append(extra)
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/"paired.csv";fields=["course","date","issue_date","lead_days","hour","version","source","probability","amount_mm","observed_mm"]
   with path.open("w",newline="",encoding="utf-8") as f:
    w=csv.DictWriter(f,fieldnames=fields);w.writeheader();w.writerows(rows)
   result=compare(path,50)
  self.assertEqual(result["pair_audit"]["by_source"]["Visual Crossing"]["matched_keys"],1)
  self.assertEqual(result["pair_audit"]["by_source"]["Visual Crossing"]["after_only"],1)
  self.assertEqual(result["source_scores"]["after"]["Visual Crossing"]["n"],1)
 def test_actual_rainfall_uses_canonical_six_sample_gate_and_schema_v2(self):
  rows={}
  for cid,count in (("five",5),("six",6)):
   vals=[]
   stamps=["08:10","08:20","08:30","08:40","08:50","09:00"][:count]
   for t in stamps:
    vals.append({"quality_status":"passed","station_code":"ST1","distance_km":1.0,
     "station_observed_at":f"2026-12-02T{t}:00+08:00","precipitation_10m_mm":0.1,
     "precipitation_1h_mm":0.7 if t=="09:00" else None})
   if cid=="five":
    vals.append({"quality_status":"passed","station_code":"ST1","distance_km":1.0,
     "station_observed_at":"2026-12-02T09:00:00+08:00","precipitation_10m_mm":None,"precipitation_1h_mm":0.7})
   rows[cid]=vals
  snapshot={"snapshot_schema_version":2,"courses":{}}
  for cid,vals in rows.items():
   snapshot["courses"][cid]=vals[-1]
  # Store all timestamps as separate snapshots, matching the append-only observation archive.
  snapshots=[]
  for i in range(6):
   snap={"snapshot_schema_version":2,"courses":{}}
   for cid,vals in rows.items():
    if i<len(vals):snap["courses"][cid]=vals[i]
   snapshots.append(snap)
  snapshots.append({"snapshot_schema_version":1,"courses":{"old":{"quality_status":"passed","station_code":"ST1","distance_km":1,
   "station_observed_at":"2026-12-02T09:00:00+08:00","precipitation_10m_mm":9.0,"precipitation_1h_mm":9.0}}})
  with tempfile.TemporaryDirectory() as d:
   folder=Path(d)
   with gzip.open(folder/"2026-12-02.jsonl.gz","wt",encoding="utf-8") as out:
    for snap in snapshots:out.write(json.dumps(snap)+"\\n")
   actual=build_actual(folder)
  self.assertEqual(actual["five"][("2026-12-02",8)]["observation_method"],"rolling_1h_fallback")
  self.assertEqual(actual["five"][("2026-12-02",8)]["observed_mm"],0.7)
  self.assertEqual(actual["six"][("2026-12-02",8)]["observation_method"],"sum_10min")
  self.assertAlmostEqual(actual["six"][("2026-12-02",8)]["observed_mm"],0.6)
  self.assertNotIn("old",actual)
 def test_empty_or_unpaired_archive_fails_closed(self):
  fields=["course","date","issue_date","lead_days","hour","version","source","probability","amount_mm","observed_mm"]
  with tempfile.TemporaryDirectory() as d:
   path=Path(d)/"empty.csv"
   with path.open("w",newline="",encoding="utf-8") as f:csv.DictWriter(f,fieldnames=fields).writeheader()
   with self.assertRaisesRegex(ValueError,"No matched forecast/observation rows"):compare(path,50)
if __name__=="__main__":unittest.main()
