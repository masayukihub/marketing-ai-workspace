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

    def test_ignore_unused_claim_but_track_revocations(self):
        self.p["products"][0]["approved_claim_ids"].append("C2")
        self.assertEqual(c.compare(self.p, self.old)["impact"]["recheck"], [])
        self.p["products"][0]["approved_claim_ids"] = ["C2"]
        report = c.compare(self.p, self.old)
        self.assertEqual(report["impact"]["recheck"], ["M1", "M3"])
        self.assertEqual(set(report["issues"]), {"module/M1", "module/M3"})

    def test_bad_claim_ids(self):
        for bad in ([""], ["  "], ["C1", "C1"], [None], [" C1"], [{}], "C1"):
            with self.subTest(bad=bad):
                self.p["products"][0]["approved_claim_ids"] = self.m["claim_ids"] = bad
                self.assertIn("module/M1", c.inspect(self.p)["issues"])

    def with_regular_price(self):
        self.o.update(msrp=12000, regular_price=10000, price=8000, percent_off=20,
                      discount_basis="regular_price", discount_source_id="D")
        self.p["sources"].append(dict(self.p["sources"][0], id="D"))
        self.m.update(price=8000)

    def test_explicit_price_basis(self):
        self.with_regular_price()
        self.assertFalse(c.inspect(self.p)["issues"])
        prior=copy.deepcopy(self.p)
        self.p["sources"][1]["revision"]="r2"
        self.assertEqual(c.compare(self.p,prior)["impact"]["recheck"],["M1","M2"])
        self.m.update(discount_basis="msrp")
        self.assertIn("module/M1",c.inspect(self.p)["issues"])

    def test_wrong_price_basis_or_source(self):
        self.with_regular_price()
        for k,v in (("regular_price",0), ("discount_source_id","missing"), ("discount_basis","msrp"),
                    ("discount_basis","other"), ("regular_price",None), ("percent_off",33)):
            o=dict(self.o)
            self.o[k]=v
            self.assertIn("offer/O",c.inspect(self.p)["issues"])
            self.o.update(o)
        self.p["sources"][1]["market"]="US"
        self.assertIn("offer/O",c.inspect(self.p)["issues"])

    def test_minimal_handoff(self):
        self.o.update(price=8000, percent_off=20)
        self.p["sources"][0].setdefault("private_note","not forwarded")
        self.old["sources"][0].setdefault("private_note","not forwarded")
        view=c.handoff(self.p,c.compare(self.p,self.old),self.old)
        self.assertEqual(set(view["by_medium"]),{"EDM","LINE"})
        self.assertEqual(view["by_medium"]["EDM"][0]["action"],"confirm")
        self.assertEqual(view["by_medium"]["LINE"][0]["action"],"review")
        self.assertNotIn("not forwarded",json.dumps(view))
        self.assertNotIn("evidence_ref",json.dumps(view))
        self.assertFalse(view["can_write"] or view["publish_authorized"])

    def test_moved_and_retired_placements(self):
        self.m["medium"]="Gallery"
        self.p["modules"].pop()
        view=c.handoff(self.p,c.compare(self.p,self.old),self.old)
        self.assertEqual(set(view["by_medium"]),{"Gallery","EDM","KOL"})
        for medium in ("EDM","KOL"):
            self.assertEqual(view["by_medium"][medium][0]["action"],"check_previous_location")

    def test_not_changed_vs_unresolved(self):
        def repeat():
            return c.handoff(self.p,c.compare(self.p,self.p),self.p)["by_medium"]
        self.assertEqual(repeat(),{})
        self.m["claim_ids"]=["C0"]
        self.assertEqual(list(repeat()),["EDM"])

    def test_jpy_requires_int_in_ledger_and_copy(self):
        for key, n in (("msrp", 10000), ("price", 8200)):
            for bad in (float(n), str(n)):
                for row, ref in ((self.o, "offer/O"), (self.m, "module/M1")):
                    with self.subTest(key=key, bad=bad, ref=ref):
                        original = row.copy()
                        row[key] = bad
                        self.assertIn(ref, c.inspect(self.p)["issues"])
                        row.clear()
                        row.update(original)
        self.with_regular_price()
        self.m["regular_price"] = 10000.0
        self.assertIn("module/M1", c.inspect(self.p)["issues"])
        self.o.update(currency="USD", price="80.00", regular_price="100.00")
        self.m.update(price="80.00", regular_price="100.00")
        self.assertFalse(c.inspect(self.p)["issues"])

    def test_bad_claim_payload_is_not_forwarded(self):
        self.m["claim_ids"] = [{"note": "internal-demo"}]
        view = c.handoff(self.p, c.inspect(self.p))
        self.assertEqual(view["by_medium"]["EDM"][0]["action"], "confirm")
        self.assertNotIn("internal-demo", json.dumps(view))

    def test_reject_unsafe_identifiers_in_handoff(self):
        for key, value in (("medium", "https://example.org"), ("id", "x@example.org"),
                           ("claim_ids", ["token=demo"]), ("product_id", "www.example.org")):
            with self.subTest(key=key):
                data=copy.deepcopy(self.old)
                data["modules"][0][key] = value
                with self.assertRaises(ValueError):
                    c.handoff(data, c.inspect(data))
