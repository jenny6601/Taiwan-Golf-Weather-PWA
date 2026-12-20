import unittest
from scripts.twelve_source_fusion import SOURCES, fuse_hourly

class FusionTests(unittest.TestCase):
    def test_all_twelve_sources_are_used(self):
        rows = {s: [{"time":"09:00","rain":20+i,"mm":i/10,"temp":22+i/10,"feel":22,"rh":70}]
                for i,s in enumerate(SOURCES)}
        out = fuse_hourly(rows)[0]
        self.assertEqual(out["source_count"], 12)
        self.assertEqual(out["field_source_counts"]["rain"], 12)
        self.assertEqual(out["weighting"], "equal_initial")

    def test_missing_sources_are_excluded_not_zero_filled(self):
        rows = {
            "ECMWF IFS":[{"time":"10:00","rain":None,"mm":0.0,"temp":20}],
            "NOAA GFS":[{"time":"10:00","rain":40,"mm":1.0,"temp":22}],
            "Foreca":[{"time":"10:00","rain":60,"mm":2.0,"temp":24}],
        }
        out = fuse_hourly(rows)[0]
        self.assertEqual(out["source_count"], 3)
        self.assertEqual(out["field_source_counts"]["rain"], 2)
        self.assertEqual(out["rain"], 40)
        self.assertEqual(out["mm"], 1.0)

    def test_below_minimum_sources_is_marked_insufficient(self):
        rows = {"ECMWF IFS":[{"time":"11:00","temp":21}]}
        out = fuse_hourly(rows)[0]
        self.assertEqual(out["confidence"], "資料不足")

    def test_weights_change_median_only_when_supplied(self):
        rows = {
            "ECMWF IFS":[{"time":"12:00","temp":10}],
            "NOAA GFS":[{"time":"12:00","temp":20}],
            "DWD ICON":[{"time":"12:00","temp":30}],
        }
        base = fuse_hourly(rows)[0]["temp"]
        calibrated = fuse_hourly(rows, {"ECMWF IFS":10,"NOAA GFS":1,"DWD ICON":1})[0]["temp"]
        self.assertEqual(base,20)
        self.assertEqual(calibrated,10)

if __name__ == "__main__":
    unittest.main()
