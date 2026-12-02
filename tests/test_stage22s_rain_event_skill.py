import unittest
from scripts.stage22s_rain_event_skill import intervals,event_counts
class Tests(unittest.TestCase):
 def test_contiguous(self):self.assertEqual(intervals({7:.2,8:.5,9:0,10:.3},.1),[(7,8),(10,10)])
 def test_overlap(self):self.assertEqual(event_counts([(7,8),(11,12)],[(8,9)]),(1,1,0))
 def test_one_to_one(self):self.assertEqual(event_counts([(7,8)],[(7,7),(8,8)]),(1,0,1))
if __name__=="__main__":unittest.main()
