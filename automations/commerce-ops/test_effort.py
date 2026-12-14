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

class TestEffortReport(unittest.TestCase):
    @staticmethod
    def cases(n):
        return [dict(row,case=f'case-{i}') for i in range(n)]

    def test_preview_keeps_small_sample_results(self):
        r=summarize([row],5,120,4)
        self.assertEqual((r['mode'],r['net_minutes'],r['review_required']),('sample',15,False))
        self.assertEqual((r['ready_for_report'],r['remaining_pairs']),(False,19))

    def test_nineteen_is_short(self):
        r=summarize(self.cases(19),5,120,4,require_report=True)
        self.assertEqual((r['minimum_pairs'],r['remaining_pairs']),(20,1))
        self.assertEqual((r['ready_for_report'],r['review_required']),(False,True))
        self.assertEqual((r['net_minutes'],r['net_capacity_value']),(None,None))

    def test_twenty_is_ready(self):
        r=summarize(self.cases(20),5,120,4,require_report=True)
        self.assertEqual((r['mode'],r['ready_for_report'],r['review_required']),('report',True,False))
        self.assertEqual((r['eligible_pairs'],r['remaining_pairs']),(20,0))
        self.assertEqual((r['net_minutes'],r['net_capacity_value']),(395,786))

    def test_unverified_extra_case_blocks_report(self):
        for change in [dict(same_scope='no'),dict(old_minutes=''),dict(qa_ok='no')]:
            with self.subTest(change=change):
                cases=self.cases(21)
                cases[-1].update(change)
                r=summarize(cases,5,120,4,require_report=True)
                self.assertEqual((r['eligible_pairs'],r['remaining_pairs']),(20,0))
                self.assertEqual((r['ready_for_report'],r['review_required']),(False,True))
                self.assertEqual((r['net_minutes'],r['net_capacity_value']),(None,None))

    def test_unrecorded_cost_and_counts_stay_unknown(self):
        cases=self.cases(20)
        cases[-1]['old_tokens']=''
        r=summarize(cases,5,120,require_report=True)
        self.assertTrue(r['ready_for_report'])
        self.assertIsNone(r['net_capacity_value'])
        self.assertEqual(r['change_counts'],{})

    def test_template_columns_only(self):
        template=Path(__file__).with_name('effort-template.csv').read_text(encoding='utf-8')
        self.assertEqual(template.splitlines(),[
            'case,same_scope,qa_ok,old_minutes,new_minutes,old_tokens,new_tokens,old_revisions,new_revisions'])
