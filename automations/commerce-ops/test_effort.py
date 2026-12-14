import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from effort import summarize
row=dict(case="sample",same_scope="yes",qa_ok="yes",old_minutes="30",new_minutes="10",old_tokens="100",new_tokens="50")
class TestEffort(unittest.TestCase):
    def test_measured(self):
        r=summarize([row],5,120,4)
        self.assertEqual((r['net_minutes'],r['net_capacity_value'],r['change_counts']),(15,26,{'tokens':-50}))
    def test_missing(self):
        r=summarize([dict(row,old_minutes="")],0)
        self.assertIsNone(r['net_minutes'])
    def test_mismatched_scope(self):
        self.assertTrue(summarize([dict(row,same_scope='no')],0)['review_required'])
    def test_qa(self):
        self.assertIsNone(summarize([dict(row,qa_ok="no")],0,120,0)['net_capacity_value'])
    def test_repeats(self):
        with self.assertRaises(ValueError): summarize([row,row],0)
    def test_negative(self):
        self.assertEqual(summarize([dict(row,old_minutes='0')],0)['net_minutes'],-10)
