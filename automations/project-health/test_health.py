from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
import json
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import health as h

AT = date(2026, 12, 14)


def manifest(day, ref, kind='BASELINE'):
    stamp = f'2026-12-{day:02d}T09:00:00+08:00'
    return dict(schema_version=1, project_id='s30-mini', scope_type='FORMAL_PROJECT',
                generated_at=stamp, run_type=kind, run_ref=ref, collection_status='COMPLETE',
                formal_state_updated=False, approval_status='NOT_EVALUATED', sources=[
                    dict(evidence_ref='ref-a', status='success', coverage_complete=True, truncated=False,
                         source_as_of=None, kind='feishu_docx', last_attempt_at=stamp, last_successful_sync=stamp)])


class Health(TestCase):
    def setUp(self):
        self.old = manifest(7, 'old')
        self.new = manifest(14, 'new', 'INCREMENTAL')
        flags = dict(default_branch=True, live_feishu=True, checkpoint_uploaded=True,
                     draft_verified=True, coverage_checked=True)
        self.proofs = [dict(run='100', run_refs=['old'], **flags),
                       dict(run='101', previous_run='100', run_refs=['new'], checkpoint_restored=True, **flags)]

    def pair(self):
        return h.verified_pair({'cloud-s30-mini.json':self.old}, {'cloud-s30-mini.json':self.new},
                               self.proofs, AT, 7)

    def test_approved_collection_is_separate(self):
        self.assertTrue(self.pair())
        self.assertEqual(h.inspect_run(self.new, AT, 7)['unknown'], 1)
        self.new['formal_state_updated'] = True
        self.assertFalse(self.pair())

    def test_no_replay(self):
        self.new['run_ref'] = 'old'
        self.proofs[1]['run_refs'] = ['old']
        self.assertFalse(self.pair())

    def test_partial_or_truncated(self):
        self.new['sources'][0]['truncated'] = True
        self.assertFalse(self.pair())
        self.new['sources'][0]['truncated'] = False
        self.new['collection_status'] = 'PARTIAL'
        self.assertFalse(self.pair())

    def test_same_scope(self):
        self.new['sources'][0]['evidence_ref'] = 'ref-b'
        self.assertFalse(self.pair())

    def test_stale_or_missing_receipts(self):
        self.proofs[1]['previous_run'] = '99'
        self.assertFalse(self.pair())
        self.proofs = []
        self.assertFalse(self.pair())

    def test_source_cannot_be_future(self):
        self.new['sources'][0]['source_as_of'] = '2026-12-17'
        self.assertFalse(self.pair())

    def test_no_cached_attempt(self):
        self.new['sources'] = self.old['sources']
        self.assertFalse(self.pair())

    def test_invalid_scope_duplicate_source(self):
        self.new['sources'] *= 2
        with self.assertRaises(ValueError):
            self.pair()

    def test_dates(self):
        self.assertEqual(h.day('2026-12-12T18:05:00Z'),date(2026,12,13))
        self.assertEqual(h.age_class('2026-12-07', AT, 7), 'recent')
        self.assertEqual(h.age_class('2026-12-06', AT, 7), 'old')

    def test_cli_input_and_non_disclosure(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root/'skills/project-context-resolver/config/freshness.yaml'
            config.parent.mkdir(parents=True)
            config.write_text('active_project_max_age_days: 7\n')
            status = root/'projects/s30-mini/project.yaml'
            status.parent.mkdir(parents=True)
            status.write_text('project_id: s30-mini\nstatus: active\nstate_as_of: "2026-08-20"\n'
                              'freshness_status_at_manifest_update: current\nmanifest_updated_at: 2026-12-14\n')
            self.new['sources'][0]['extra'] = 'SYNTHETIC_DO_NOT_DISPLAY'
            (root/h.RUNS).mkdir(parents=True)
            (root/h.RUNS/'s30-pilot.json').write_text(json.dumps(self.new))
            result = h.health(root, AT)
            self.assertEqual(result['projects'][0]['age'],116)
            self.assertEqual(result['projects'][0]['freshness'],'stale')
            self.assertFalse(result['cloud_pair'])
            self.assertNotIn('SYNTHETIC_DO_NOT_DISPLAY', json.dumps(result))
            self.assertIn('过期', h.markdown(result))
            status.write_text(status.read_text().replace('2026-08-20','2026-12-15'))
            self.assertEqual(h.health(root, AT)['projects'][0]['freshness'],'unknown')


if __name__ == '__main__':
    main()
