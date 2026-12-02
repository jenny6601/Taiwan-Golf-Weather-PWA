import unittest
from scripts.stage22t_rainfall_bias_diagnostics import episodes,event_gap,match_timing
class Tests(unittest.TestCase):
 def test_episodes(self):self.assertEqual(episodes({6:.2,7:.3,8:0,9:.5}),[(6,7),(9,9)])
 def test_gap(self):self.assertEqual(event_gap((6,7),(9,10)),2)
 def test_timing(self):
  o,m,f=match_timing([(8,9),(15,16)],[(7,8),(17,18)],6);self.assertEqual(sorted(o),[-1,2]);self.assertEqual((m,f),(0,0))
 def test_unmatched(self):self.assertEqual(match_timing([(1,1)],[(12,12)],6),([],1,1))
if __name__=="__main__":unittest.main()
