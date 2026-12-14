from pathlib import Path
from tempfile import TemporaryDirectory
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parent))
import ledger


class Ledger(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.data = {'brand':'SwitchBot','project':'S30','assets':[
            dict(id='price',channel='jp',path='price.txt',version='v1',share_with=['edm']),
            dict(id='mail',channel='edm',path='mail.html',version='v1',dependencies=['price']),
            dict(id='a',channel='edm',path='a.html',version='v1',dependencies=['mail'])]}
        self.p,self.m,self.a = self.data['assets']
        for r in self.data['assets']:
            (self.root/r['path']).write_text(r['id'])
        self.first=ledger.scan(self.root,self.data)

    def scan(self,**opts):
        return ledger.scan(self.root,self.data,self.first,**opts)

    def test_transitive_approval(self):
        self.a.update(status='accepted',review_digest=self.first['assets']['a']['digest'])
        self.assertEqual(self.scan()['assets']['a']['status'],'accepted')
        (self.root/'price.txt').write_text('revision')
        x=self.scan(only=['price'])
        self.assertEqual(x['impacted'],['a','mail'])
        self.assertEqual(x['assets']['a']['status'],'review')
        self.assertIn('same_version_changed:price',x['issues'])

    def test_local_only(self):
        self.a['version']='v2'
        self.assertIn('out_of_scope:a',self.scan(only=['price'])['issues'])

    def test_deleted(self):
        (self.root/'price.txt').unlink()
        self.assertIsNone(self.scan()['assets']['a']['digest'])
        self.data['assets'].remove(self.p)
        self.assertIn('missing_dependency:mail/price',self.scan()['issues'])

    def test_duplicate(self):
        (self.root/'price.txt').write_text('mail')
        self.assertEqual(self.scan()['duplicates'],[['mail','price']])

    def test_unapproved(self):
        self.first['assets']['a']['status']='accepted'
        self.assertEqual(self.scan()['assets']['a']['status'],'draft')
        self.assertFalse(self.scan()['publish_authorized'])
        self.assertTrue(self.scan()['content_matches_baseline'])

    def test_parallel_candidate(self):
        self.a['version']='v2'
        other=self.scan()
        self.a['version']='v3'
        self.assertIn('parallel_conflict:a', self.scan(parallel=other)['issues'])

    def test_parallel(self):
        self.data['assets'].append(dict(self.a,version='new'))
        with self.assertRaises(ValueError):self.scan()

    def test_bad_paths(self):
        (self.root/'link').symlink_to(self.root)
        (self.root/'target').symlink_to(self.root/'a.html')
        for p in ('../a.html','/a.html','link/a.html','target','.env'):
            self.a['path']=p
            with self.assertRaises((OSError, ValueError)):self.scan()

    def test_channel_brand(self):
        self.p['share_with']=[]
        with self.assertRaises(ValueError):self.scan()
        self.p['share_with']=['edm']
        self.m['brand']='VIKE'
        with self.assertRaises(ValueError):self.scan()

    def test_cycle(self):
        self.m['dependencies']=['a']
        with self.assertRaises(ValueError):self.scan()


if __name__=='__main__':
    unittest.main()
