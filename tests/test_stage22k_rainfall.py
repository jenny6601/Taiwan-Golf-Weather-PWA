import csv, tempfile, unittest
from pathlib import Path
from scripts.stage22k_rainfall_compare import compare, event_periods, HOURS

class Stage22KRainfallTests(unittest.TestCase):
    def test_hour_window_is_13_hours(self):
        self.assertEqual(len(HOURS), 13)
        self.assertEqual(HOURS[0], "06:00")
        self.assertEqual(HOURS[-1], "18:00")

    def test_contiguous_rain_periods(self):
        hours=["06:00","07:00","08:00","09:00","10:00"]
        wet={"07:00","08:00","10:00"}
        self.assertEqual(event_periods(hours,lambda h:h in wet),
                         [{"start":"07:00","end":"08:00"},{"start":"10:00","end":"10:00"}])

    def test_paired_metrics_and_source_coverage(self):
        rows=[]
        for version,prob,mm in [("before",20,.0),("after",90,.8)]:
            rows.append({"course":"Jiaoxi","date":"2026-12-01","issue_date":"2026-11-30","lead_days":"1","hour":"07:00","version":version,
                         "source":"FUSED","probability":prob,"amount_mm":mm,"observed_mm":.7})
            for source in ["IFS","GFS","ICON","JMA","GEM","AIFS","VC","Foreca"]:
                rows.append({"course":"Jiaoxi","date":"2026-12-01","hour":"07:00","version":version,
                             "source":source,"probability":prob,"amount_mm":mm,"observed_mm":.7})
        with tempfile.TemporaryDirectory() as d:
            f=Path(d)/"rain.csv"
            with f.open("w",newline="",encoding="utf-8") as out:
                w=csv.DictWriter(out,fieldnames=["course","date","issue_date","lead_days","hour","version","source","probability","amount_mm","observed_mm"])
                w.writeheader();w.writerows(rows)
            result=compare(f,50)
        self.assertEqual(result["versions"]["before"]["hits"],0)
        self.assertEqual(result["versions"]["after"]["hits"],1)
        self.assertEqual(result["coverage"]["hourly_source_coverage"]["after"][0]["source_count"],9)

if __name__=="__main__": unittest.main()
