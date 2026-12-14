"""Offline contract tests for project checks; not browser/client QA."""
import copy
import hashlib
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('edm_project',ROOT/'scripts/edm_project.py')
edm=importlib.util.module_from_spec(spec); spec.loader.exec_module(edm)
try:
    from PIL import Image
except ImportError:
    Image=None

def project():
    return json.loads((ROOT/'assets/project-input.example.json').read_text())

class ComparisonPriceTests(unittest.TestCase):
    def setUp(self):
        self.p=project()
        self.offer=self.p['offers'][0]
        self.source=self.p['sources'][0]
        self.source['status']='confirmed'
        self.offer['period']['status']='confirmed'
        self.offer.update(status='confirmed',msrp=12000,regular_price=10000,price=8000,
                          discount_basis='regular_price',discount_source_id=self.source['id'])

    def test_basis_distinct_and_inputs_unchanged(self):
        original=copy.deepcopy(self.p)
        result=edm.validate_project(self.p)['discounts'][self.offer['id']]
        self.assertEqual((result['rate_percent'],result['display_percent'],result['saving_jpy']),('20.00',20,2000))
        self.assertFalse(result['legacy_arithmetic_only'])
        self.assertEqual(self.p,original)
        self.offer['discount_basis']='msrp'
        self.assertEqual(edm.validate_project(self.p)['discounts'][self.offer['id']]['display_percent'],33)
        self.offer['discount_basis']='regular_price'
        self.offer['discount_percent']=33
        report=edm.validate_project(self.p)
        self.assertFalse(report['ok'])
        self.assertNotIn(self.offer['id'],report['discounts'])

    def test_missing_or_unproven_never_falls_back_to_msrp(self):
        for row,key,value in [
                (self.offer,'discount_basis',None),(self.offer,'discount_basis','coupon_price'),
                (self.offer,'discount_source_id',None),(self.offer,'discount_source_id','unlinked'),
                (self.offer,'source_ids',[]),(self.offer,'regular_price',None),
                (self.offer,'tax','unknown'),(self.offer,'status','draft'),
                (self.source,'status','draft'),(self.source,'status','approved'),(self.source,'file','')]:
            with self.subTest(key=key,value=value):
                old=row[key]
                row[key]=value
                report=edm.validate_project(self.p)
                self.assertTrue(report['pending'] or report['errors'])
                self.assertNotIn(self.offer['id'],report['discounts'])
                row[key]=old
        del self.offer['regular_price']
        self.assertNotIn(self.offer['id'],edm.validate_project(self.p)['discounts'])

    def test_zero_malformed_or_too_low_comparison_rejected(self):
        for value in (0,-1,True,10000.0,'10000',7999):
            with self.subTest(value=value):
                self.offer['regular_price']=value
                report=edm.validate_project(self.p)
                self.assertFalse(report['ok'])
                self.assertNotIn(self.offer['id'],report['discounts'])
        with self.assertRaises(edm.ProjectError): edm.discount_rate(10000,0)

    def test_legacy_math_is_not_a_verified_discount(self):
        old=project()
        old['offers'][0]['discount_percent']=20
        report=edm.validate_project(old)
        self.assertTrue(report['discounts']['lock-market']['legacy_arithmetic_only'])
        self.assertIn('offers.lock-market.discount_basis',[x['path'] for x in report['pending']])

class ProjectTests(unittest.TestCase):
    def test_example_is_pending_not_ready(self):
        result=edm.validate_project(project())
        self.assertTrue(result['ok']); self.assertEqual(result['status'],'needs_confirmation')
        self.assertFalse(result['production_ready']); self.assertTrue(result['pending'])
    def test_decimal_discount_and_conservative_badge(self):
        self.assertEqual(str(edm.discount_rate(9980,7980)),'20.04')
        self.assertEqual(str(edm.discount_rate(16980,14260)),'16.02')
        self.assertEqual(str(edm.discount_rate(3,2)),'33.33')
        p=project(); p['offers'][0].update(msrp=10000,price=8001)
        r=edm.validate_project(p)
        self.assertEqual(r['discounts']['lock-market']['display_percent'],19)
    def test_missing_price_is_never_zero(self):
        p=project(); p['offers'][0]['price']=None
        r=edm.validate_project(p)
        self.assertTrue(r['ok']); self.assertNotIn('lock-market',r['discounts'])
        self.assertIn('offers.lock-market.price',[x['path'] for x in r['pending']])
    def test_bool_and_zero_price_rejected(self):
        for value in [True,False,0,-1,9.5,'8000']:
            with self.subTest(value=value):
                p=project(); p['offers'][0]['price']=value
                self.assertFalse(edm.validate_project(p)['ok'])
    def test_overstated_discount_rejected(self):
        p=project(); p['offers'][0]['discount_percent']=21
        self.assertFalse(edm.validate_project(p)['ok'])
        p['offers'][0]['discount_percent']='NaN'
        self.assertFalse(edm.validate_project(p)['ok'])
    def test_channel_scope_and_product_identity(self):
        p=project(); p['issues'][0]['modules'][1]['offer_ids']=['lock-official']
        self.assertFalse(edm.validate_project(p)['ok'])
        p=project(); p['issues'][0]['modules'][1]['product_ids']=['light']
        self.assertFalse(edm.validate_project(p)['ok'])
    def test_cross_channel_reference_cannot_be_confirmed(self):
        p=project(); p['offers'][1]['reference_channel']='amazon'
        self.assertTrue(edm.validate_project(p)['ok'])
        for status in ['confirmed','approved']:
            p['offers'][1]['status']=status
            self.assertFalse(edm.validate_project(p)['ok'])
    def test_coupon_code_stacking_pending(self):
        p=project(); p['coupons'][0]['code']=None
        r=edm.validate_project(p)
        self.assertTrue(r['ok'])
        self.assertIn('coupons.demo-reader-coupon.code',[x['path'] for x in r['pending']])
        self.assertIn('coupons.demo-reader-coupon.stacking',[x['path'] for x in r['pending']])
    def test_coupon_product_scope(self):
        p=project(); c=p['coupons'][0];c['all_products']=False;c['product_ids']=['light']
        p['issues'][0]['modules'][1]['coupon_ids']=[c['id']]
        self.assertFalse(edm.validate_project(p)['ok'])
    def test_confirmed_fact_with_draft_source_stays_pending(self):
        for status in ['confirmed','approved']:
            p=project();p['offers'][0]['status']=status
            report=edm.validate_project(p)
            self.assertTrue(report['ok'])
            self.assertIn('offers.lock-market.source_ids',[x['path'] for x in report['pending']])
        p=project();p['offers'][0]['status']='approved';p['sources'][0]['status']='confirmed'
        self.assertIn('offers.lock-market.source_ids',[x['path'] for x in edm.validate_project(p)['pending']])
    def test_issue_and_offer_coupon_periods_must_overlap(self):
        for collection in ['offers','coupons']:
            p=project();p[collection][0]['period']={'start':'2030-11-01T00:00:00+09:00','end':'2030-11-05T23:59:59+09:00','status':'confirmed'}
            result=edm.validate_project(p)
            self.assertFalse(result['ok'])
            self.assertTrue(any('不相交' in x['message'] for x in result['errors']))
    def test_coupon_issue_scope_not_enough_for_product_module(self):
        p=project();p['issues'][0]['channel_scope']=['amazon','official']
        p['issues'][0]['modules'][1]['coupon_ids']=['demo-reader-coupon']
        p['coupons'][0]['channel_scope']=['official']
        result=edm.validate_project(p)
        self.assertFalse(result['ok'])
        self.assertTrue(any('所有报价渠道' in x['message'] for x in result['errors']))
    def test_source_and_footer_required(self):
        p=project(); p['offers'][0]['source_ids']=['unknown']
        self.assertFalse(edm.validate_project(p)['ok'])
        p=project(); p['issues'][0]['modules'].pop()
        self.assertFalse(edm.validate_project(p)['ok'])
    def test_invalid_shapes_never_pass(self):
        cases=[None,[],{'schema_version':1},'hello']
        for key,val in [('status',{}),('source_ids',[{}]),('channel',[]),('product_id',[])]:
            p=project();p['offers'][0][key]=val;cases.append(p)
        for p in cases:
            with self.subTest(p=type(p)): self.assertFalse(edm.validate_project(p)['ok'])
    def test_date_without_timezone_and_backwards(self):
        p=project();p['offers'][0]['period']['start']='2030-10-10'
        self.assertFalse(edm.validate_project(p)['ok'])
        p=project();p['offers'][0]['period']['start']='2031-10-10T00:00:00+09:00'
        self.assertFalse(edm.validate_project(p)['ok'])
    def test_price_impact_does_not_spread_to_same_price_channel(self):
        old=project();new=copy.deepcopy(old);new['offers'][0]['price']=7900;new['revision']+=1
        result=edm.impact_projects(old,new)
        self.assertEqual([x['issue_id'] for x in result['changes']],['01','03'])
        for change in result['changes']:
            self.assertEqual(change['modules'],[{'module_id':'product-lock','change':'changed'}])
            self.assertEqual(change['ai_full_email'],'stale_requires_refresh')
    def test_subject_only_offer_dependency_detects_price_change(self):
        old=project()
        issue=old['issues'][1]
        issue['product_ids']=['lock'];issue['offer_ids']=['lock-market']
        issue['subject_options'][0]['preheader']='デモ価格 8,000円'
        new=copy.deepcopy(old);new['offers'][0]['price']=7900
        changes=edm.impact_projects(old,new)['changes']
        affected=next(c for c in changes if c['issue_id']=='02')
        self.assertEqual(affected['modules'],[])
        self.assertTrue(affected['subject_changed']);self.assertTrue(affected['issue_settings_changed'])
        self.assertEqual(affected['html'],'update')
        old['issues'][1]['offer_ids']=['lock-official']
        self.assertFalse(edm.validate_project(old)['ok'])
    def test_shared_footer_impact(self):
        old=project();new=copy.deepcopy(old);new['footers'][0]['copy']['brand']='DEMO UPDATED'
        changes=edm.impact_projects(old,new)['changes']
        self.assertEqual(len(changes),4)
        self.assertTrue(all(c['modules']==[{'module_id':'footer','change':'changed'}] for c in changes))
    def test_revision_only_is_not_content_change(self):
        old=project();new=copy.deepcopy(old);new['revision']+=1
        self.assertEqual(edm.impact_projects(old,new)['changes'],[])
    def test_order_subject_added_deleted_are_distinct(self):
        old=project();new=copy.deepcopy(old)
        new['issues'][0]['modules'][1:3]=reversed(new['issues'][0]['modules'][1:3])
        new['issues'][0]['subject_options'][0]['subject']='変更'
        new['issues'][1]['modules'].insert(1,{'id':'new','type':'scene','copy':{'headline':'新規'}})
        new['issues'][2]['modules'].pop(1)
        result=edm.impact_projects(old,new)['changes']
        self.assertTrue(result[0]['module_order_changed']);self.assertTrue(result[0]['subject_changed'])
        self.assertEqual(result[0]['modules'],[])
        self.assertEqual(result[1]['modules'],[{'module_id':'new','change':'added'}])
        self.assertEqual(result[2]['modules'],[{'module_id':'product-lock','change':'deleted'}])
    def test_reviewer_cannot_approve_claim_or_send(self):
        p=project();original=copy.deepcopy(p);s=edm.snapshot_project(p)
        comment={'id':'1','issue_id':'01','module_id':'hero','kind':'text','module_hash':s['issues']['01']['modules'][0]['hash'],'field':'headline','before':'デモ用の見出し','after':'最高の製品','approved':True,'role':'owner','claim_status':'approved','send':True}
        r=edm.review_plan(p,{'comments':[comment]})
        self.assertFalse(r['applied']);self.assertFalse(r['approval_changed']);self.assertEqual(p,original)
        self.assertEqual(r['plans'][0]['status'],'ready_for_human_review')
        self.assertEqual(r['claims_review'],'required_for_any_new_fact')
    def test_stale_before_or_module_hash_blocks(self):
        p=project();s=edm.snapshot_project(p)
        c={'issue_id':'01','module_id':'hero','kind':'text','module_hash':s['issues']['01']['modules'][0]['hash'],'field':'headline','before':'old','after':'new'}
        self.assertEqual(edm.review_plan(p,{'comments':[c]})['plans'][0]['status'],'blocked')
        c['before']='デモ用の見出し';c['module_hash']='old'
        self.assertEqual(edm.review_plan(p,{'comments':[c]})['plans'][0]['status'],'blocked')
    def test_old_image_comment_blocks(self):
        p=project();s=edm.snapshot_project(p)
        c={'issue_id':'01','module_id':'hero','kind':'image','module_hash':s['issues']['01']['modules'][0]['hash'],'image_sha256':'old','content':'Change scene'}
        self.assertEqual(edm.review_plan(p,{'comments':[c]})['plans'][0]['status'],'blocked')
    def test_cli_invalid_json_nonzero_and_json_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            f=Path(tmp)/'bad.json';f.write_text('{')
            r=subprocess.run([sys.executable,str(ROOT/'scripts/edm_project.py'),'validate',str(f)],text=True,capture_output=True)
            self.assertEqual(r.returncode,2);self.assertFalse(json.loads(r.stdout)['ok']);self.assertNotIn('Traceback',r.stderr)

@unittest.skipUnless(Image,'Pillow optional: image-byte checks skipped when unavailable')
class VisualTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.base=Path(self.temp.name)
        self.p=project();self.p['issues']=self.p['issues'][:1];s=edm.snapshot_project(self.p)['issues']['01']
        f=self.base/'full.png';Image.new('RGB',(600,2400),'white').save(f)
        self.manifest={'schema_version':1,'entries':[{'issue_id':'01','kind':'ai_full_email','input_hash':s['artifact_hash'],'module_ids':s['module_order'],'files':[{'path':'full.png','sha256':hashlib.sha256(f.read_bytes()).hexdigest(),'width':600,'height':2400,'module_ids':s['module_order']}]}]}
    def test_actual_raster_and_coverage_pass_not_semantics(self):
        r=edm.audit_visuals(self.p,self.manifest,self.base)
        self.assertTrue(r['ok']);self.assertFalse(r['production_ready']);self.assertEqual(r['semantic_visual_review'],'not_checked')
    def test_without_pillow_reports_not_checked(self):
        with mock.patch.dict(sys.modules,{'PIL':None}):
            result=edm.audit_visuals(self.p,self.manifest,self.base)
        self.assertFalse(result['ok'])
        self.assertEqual(result['entries'][0]['status'],'not_checked')
        self.assertTrue(result['entries'][0]['not_checked'])
    def test_hero_only_fails(self):
        self.manifest['entries'][0]['module_ids']=['hero'];self.manifest['entries'][0]['files'][0]['module_ids']=['hero']
        self.assertFalse(edm.audit_visuals(self.p,self.manifest,self.base)['ok'])
    def test_old_visual_fails_after_price_change(self):
        self.p['offers'][0]['price']=7900
        r=edm.audit_visuals(self.p,self.manifest,self.base)
        self.assertFalse(r['ok']);self.assertIn('依赖 hash 已过期或缺失',r['entries'][0]['errors'])
    def test_metadata_and_filename_cannot_replace_real_image(self):
        (self.base/'full.png').write_text('not a PNG')
        self.manifest['entries'][0]['files'][0]['sha256']=hashlib.sha256((self.base/'full.png').read_bytes()).hexdigest()
        self.assertFalse(edm.audit_visuals(self.p,self.manifest,self.base)['ok'])
    def test_html_render_is_not_ai_visual(self):
        self.manifest['entries'][0]['kind']='html_render'
        r=edm.audit_visuals(self.p,self.manifest,self.base)
        self.assertFalse(r['ok']);self.assertEqual(r['missing_ai_full_email'],['01'])
    def test_missing_file_and_bad_dimensions_fail(self):
        self.manifest['entries'][0]['files'][0]['width']=900
        self.assertFalse(edm.audit_visuals(self.p,self.manifest,self.base)['ok'])
        (self.base/'full.png').unlink()
        self.assertFalse(edm.audit_visuals(self.p,self.manifest,self.base)['ok'])

if __name__=='__main__':unittest.main()
