import unittest
from scripts.stage22v_independent_rain_event_ledger import event_id
from scripts.stage22u_regional_rain_event_skill import cluster_regional, match_windows

class Stage22VTests(unittest.TestCase):
    def test_multiple_courses_same_rain_window_are_one_event(self):
        eps=[{"course":"A","date":"2026-11-24","start":9,"end":10},
             {"course":"B","date":"2026-11-24","start":10,"end":11},
             {"course":"C","date":"2026-11-24","start":11,"end":11}]
        wins=cluster_regional(eps,2)
        self.assertEqual(len(wins),1)
        self.assertEqual(len(wins[0]["courses"]),3)

    def test_event_identity_stable_when_course_coverage_expands(self):
        a={"date":"2026-11-24","start":9,"end":10,"courses":["A","B"]}
        b={"date":"2026-11-24","start":9,"end":10,"courses":["B","A"]}
        c={"date":"2026-11-24","start":9,"end":10,"courses":["A","C"]}
        self.assertEqual(event_id(a),event_id(b))
        self.assertEqual(event_id(a),event_id(c))

    def test_one_to_one_matching_prevents_duplicate_forecast_hits(self):
        actual=[{"date":"2026-11-24","start":9,"end":10,"courses":["A"]}]
        forecasts=[{"date":"2026-11-24","start":9,"end":10,"courses":["A"]},
                   {"date":"2026-11-24","start":9,"end":10,"courses":["A"]}]
        matches,miss,fa=match_windows(actual,forecasts,2)
        self.assertEqual(len(matches),1)
        self.assertEqual((miss,fa),(0,1))

if __name__=="__main__": unittest.main()
