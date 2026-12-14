import copy, json, unittest, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'scripts'))
import campaign_check as c
class Ledger(unittest.TestCase):
    def setUp(self):
        self.old=json.loads((ROOT/'assets/ledger.example.json').read_text())
        self.p=copy.deepcopy(self.old)
        self.o=self.p['offers'][0]
        self.m=self.p['modules'][0]
    def test_clean(self):
        out=c.compare(self.p,self.old)
        self.assertFalse(out['issues'] or out['publish_authorized'] or out['impact']['recheck'])
    def test_change(self):
        self.o.update(price=8000,percent_off=20)
        r=c.compare(self.p,self.old)
        self.assertEqual(r['impact']['recheck'],['M1','M2'])
        self.assertIn('module/M1',r['issues'])
    def test_facts(self):
        for k,v in [('sku','other'),('brand','other'),('audience','new'),('channel','other'),('bundle','kit'),('claim_ids',['C2']),('price',0),('percent_off',20),('tax','excluded'),('coupon','made-up')]:
            with self.subTest(k):
                changed=copy.deepcopy(self.old);changed['modules'][0][k]=v
                self.assertIn('module/M1',c.inspect(changed)['issues'])
    def test_period(self):
        for t in ('2030-12-03T00:59:59Z','2030-12-06T00:00:00+09:00','2030-12-03'):
            self.m['use_at']=t
            self.assertIn('module/M1',c.inspect(self.p)['issues'])
    def test_conflict(self):
        self.p['offers'].append(dict(self.o,id='O2',price=8000,percent_off=20))
        self.assertEqual(len(c.inspect(self.p)['issues']),4)
        self.p['offers'][1]['channel']='marketplace'
        self.assertFalse(c.inspect(self.p)['issues'])
    def test_unknown(self):
        self.p['sources'][0]['status']='draft'
        self.assertTrue(all(x['state']=='NEED_CONFIRMATION' for x in c.inspect(self.p)['modules'].values()))
    def test_decline_bad_prices(self):
        for v in (0,-10,8000.3,True,None,'NaN'):
            self.o['price']=v
            self.assertIn('offer/O',c.inspect(self.p)['issues'])
    def test_scope(self):
        self.p['market']='US'
        with self.assertRaises(ValueError): c.compare(self.p,self.old)
    def test_dup(self):
        self.p['modules'].append(self.m)
        with self.assertRaises(ValueError): c.inspect(self.p)
    def test_offer_required(self):
        del self.m['offer_id']
        self.assertIn('module/M1',c.inspect(self.p)['issues'])
    def test_source_changes(self):
        self.p['sources'][0]['revision']='next'
        self.assertEqual(len(c.compare(self.p,self.old)['impact']['recheck']),3)
