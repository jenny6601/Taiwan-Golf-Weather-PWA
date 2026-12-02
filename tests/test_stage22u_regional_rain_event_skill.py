import unittest
from scripts.stage22u_regional_rain_event_skill import cluster_regional, match_windows

class Stage22URegionalEventTests(unittest.TestCase):
    def test_cluster_courses_into_one_regional_window(self):
        episodes=[
            {"course":"A","date":"2026-11-24","start":9,"end":9},
            {"course":"B","date":"2026-11-24","start":10,"end":10},
            {"course":"C","date":"2026-11-24","start":13,"end":13},
        ]
        windows=cluster_regional(episodes,merge_gap=2)
        self.assertEqual(len(windows),2)
        self.assertEqual(windows[0]["courses"],["A","B"])

    def test_regional_match_reports_spatial_coverage(self):
        actual=[{"date":"2026-11-24","start":9,"end":9,"courses":["A","B","C"]}]
        forecast=[
            {"date":"2026-11-24","start":10,"end":10,"courses":["A","C"]},
            {"date":"2026-11-24","start":16,"end":16,"courses":["D"]},
        ]
        matches,miss,false_alarm=match_windows(actual,forecast,max_gap=2)
        self.assertEqual(len(matches),1)
        self.assertAlmostEqual(matches[0]["course_coverage"],2/3)
        self.assertEqual(matches[0]["start_offset_hours"],1)
        self.assertEqual(miss,0)
        self.assertEqual(false_alarm,1)

    def test_different_dates_do_not_match(self):
        actual=[{"date":"2026-11-24","start":9,"end":9,"courses":["A"]}]
        forecast=[{"date":"2026-11-25","start":9,"end":9,"courses":["A"]}]
        matches,miss,false_alarm=match_windows(actual,forecast,max_gap=2)
        self.assertEqual(matches,[])
        self.assertEqual((miss,false_alarm),(1,1))

if __name__=="__main__":
    unittest.main()
