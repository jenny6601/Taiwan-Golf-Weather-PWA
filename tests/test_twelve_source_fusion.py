import unittest
from scripts.twelve_source_fusion import SOURCES, fuse_hourly, normalize_row

class FusionTests(unittest.TestCase):
    def test_twelve_sources_are_counted(self):
        rows = {s:[{"time":"09:00","rain":20+i,"mm":i/10,"temp":22+i/10,"feel":22,"rh":70}] for i,s in enumerate(SOURCES)}
        self.assertEqual(fuse_hourly(rows)[0]["source_count"], 12)

    def test_missing_fields_are_not_zero_filled(self):
        rows={"ECMWF IFS":[{"time":"10:00","rain":None,"mm":0}],
              "NOAA GFS":[{"time":"10:00","rain":40,"mm":1}],
              "Foreca":[{"time":"10:00","rain":60,"mm":2}]}
        out=fuse_hourly(rows)[0]
        self.assertEqual(out["field_source_counts"]["rain"],2)
        self.assertEqual(out["rain"],40)
        self.assertEqual(out["mm"],1)

    def test_openweather_pop_is_percent(self):
        row=normalize_row({"time":"0900","pop":0.75,"rain":{"3h":1.2},"main":{"temp":20}},"OpenWeather")
        self.assertEqual(row["rain"],75)
        self.assertEqual(row["mm"],1.2)  # OpenWeather rain.3h is a 3-hour accumulation, not hourly

    def test_vc_aliases(self):
        row=normalize_row({"time":"2026-12-20T09:00","precipitation_probability":80,
                           "precipitation":0.4,"temperature_2m":21,"apparent_temperature":20,"relative_humidity_2m":70},"Visual Crossing")
        self.assertEqual(row["rain"],80)
        self.assertEqual(row["mm"],0.4)
        self.assertEqual(row["temp"],21)

    def test_below_minimum_is_insufficient(self):
        self.assertEqual(fuse_hourly({"ECMWF IFS":[{"time":"11:00","temp":21}]})[0]["confidence"],"資料不足")

    def test_calibrated_weighting(self):
        rows={"ECMWF IFS":[{"time":"12:00","temp":10}],
              "NOAA GFS":[{"time":"12:00","temp":20}],
              "DWD ICON":[{"time":"12:00","temp":30}]}
        self.assertEqual(fuse_hourly(rows,{"ECMWF IFS":10,"NOAA GFS":1,"DWD ICON":1})[0]["temp"],10)

if __name__ == "__main__": unittest.main()
