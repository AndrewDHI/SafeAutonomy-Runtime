import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

from safeautonomy_runtime import learning_candidates as lc
from safeautonomy_runtime.cli import main

CONTENT = dict(observation='Observed routing failure', interpretation='Possible owner gap',
               evidence_reference='fixture:example', why_preserve='Prevent recurrence')

class LearningCandidateTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.destination = self.root.joinpath(*lc.DIRECTORY)
        self.destination.mkdir(parents=True)
        self.owner = self.root / 'AGENTS.md'
        self.owner.write_text('unchanged owner')

    def record(self, content=None):
        return lc.record_candidate(str(self.root), json.dumps(CONTENT if content is None else content).encode())

    def assert_not_created(self, result):
        self.assertEqual(result['outcome'], 'not_created')
        self.assertEqual(result['changed'], 'nothing')
        self.assertFalse(list(self.destination.iterdir()))
        self.assertEqual(self.owner.read_text(), 'unchanged owner')

    def test_success_fixed_destination_and_generated_metadata(self):
        r = self.record()
        self.assertEqual((r['status'],r['outcome'],r['changed']),('ok','created','candidate_created'))
        self.assertRegex(r['candidate_id'], r'^lc-[a-f0-9]{32}$')
        p = self.root / r['path']
        self.assertEqual(p.parent,self.destination)
        data = json.loads(p.read_text())
        self.assertEqual(data['content'], CONTENT)
        self.assertEqual((data['status'],data['authority_effect'],data['promotion']),('inactive','none','none'))
        self.assertEqual(data['id'],r['candidate_id'])
        self.assertIn('+00:00',data['created_at'])
        self.assertLessEqual(p.stat().st_size,lc.MAX_BYTES)
        self.assertEqual(p.stat().st_mode & 0o777,0o600)
        self.assertEqual(list(self.destination.iterdir()),[p])
        self.assertEqual(self.owner.read_text(),'unchanged owner')

    def test_reserved_and_path_inputs_rejected(self):
        for key in ['id','filename','path','destination','authority_root','status','authority_effect','promotion','created_at']:
            with self.subTest(key=key):
                self.assert_not_created(self.record({**CONTENT,key:'../../AGENTS.md'}))

    def test_free_text_cannot_inject_metadata(self):
        content = {**CONTENT,'observation':'"},"status":"active","path":"../../AGENTS.md",{"x":"'}
        r = self.record(content)
        data = json.loads((self.root/r['path']).read_text())
        self.assertEqual(data['status'],'inactive')
        self.assertEqual(data['content'],content)
        self.assertEqual(self.owner.read_text(),'unchanged owner')

    def test_no_overwrite_on_collision(self):
        with patch.object(lc, '_stable_id', return_value='lc-'+UUID(int=1).hex):
            r = self.record()
            p = self.root/r['path']; before=p.read_bytes()
            second=self.record({**CONTENT,'observation':'different'})
        self.assertEqual(second['outcome'],'not_created')
        self.assertEqual(p.read_bytes(),before)
        self.assertEqual(list(self.destination.iterdir()),[p])

    def test_malformed_missing_duplicate_and_wrong_type(self):
        for raw in [b'not json',b'[]',b'null',b'{}',b'{"observation":"a","observation":"b"}',b'\xff',
                    json.dumps({**CONTENT,'observation':None}).encode(),
                    json.dumps({**CONTENT,'observation':'  '}).encode(),
                    b'['*1200+b']'*1200]:
            with self.subTest(raw=raw[:40]):
                self.assert_not_created(lc.record_candidate(str(self.root),raw))

    def test_byte_and_serialized_size_bounds(self):
        for content in [{**CONTENT,'observation':'a'*2049}, {**CONTENT,'observation':'я'*1025},
                        {k:'\x00'*1000 for k in CONTENT}]:
            self.assert_not_created(self.record(content))
        self.assert_not_created(lc.record_candidate(str(self.root),b' '*8193))

    def test_optional_promotion_condition_is_data(self):
        r=self.record({**CONTENT,'promotion_condition':'Review separately'})
        self.assertEqual(json.loads((self.root/r['path']).read_text())['promotion'],'none')

    def test_root_traversal_relative_and_missing_directory(self):
        for root in ['relative',str(self.root/'child'/'..'),str(self.root/'missing')]:
            self.assert_not_created(lc.record_candidate(root,json.dumps(CONTENT).encode()))

    def test_symlink_at_each_directory_boundary(self):
        external=self.root/'outside';external.mkdir()
        for component in ['root','09_SELF_LEARNING','CANDIDATES']:
            with self.subTest(component=component):
                base=self.root/('case-'+component);base.mkdir()
                if component=='root':
                    link=self.root/'root-link';link.symlink_to(base,target_is_directory=True);used=link
                elif component=='09_SELF_LEARNING':
                    (base/component).symlink_to(external,target_is_directory=True);used=base
                else:
                    (base/'09_SELF_LEARNING').mkdir()
                    (base/'09_SELF_LEARNING'/component).symlink_to(external,target_is_directory=True);used=base
                self.assert_not_created(lc.record_candidate(str(used),json.dumps(CONTENT).encode()))
                self.assertFalse(list(external.iterdir()))

    def test_destination_filename_symlink_does_not_overwrite_owner(self):
        with patch.object(lc, '_stable_id', return_value='lc-'+UUID(int=2).hex):
            target=self.destination/('lc-'+UUID(int=2).hex+'.json')
            target.symlink_to(self.owner)
            r=self.record()
        self.assertEqual(r['outcome'],'not_created')
        self.assertEqual(self.owner.read_text(),'unchanged owner')
        self.assertTrue(target.is_symlink())

    def test_prepublication_failure_reports_no_creation(self):
        with patch.object(lc.os,'fsync',side_effect=OSError('fixture')):
            self.assert_not_created(self.record())

    def test_failed_staging_cleanup_does_not_claim_nothing_changed(self):
        with patch.object(lc.os,'fsync',side_effect=OSError('fixture')), \
             patch.object(lc.os,'unlink',side_effect=OSError('cleanup failed')):
            r=self.record()
        self.assertEqual((r['outcome'],r['changed']),('indeterminate','unknown'))
        self.assertFalse(r['retry'])

    def test_atomic_visibility_only_complete_record_is_published(self):
        real_link=os.link
        def inspect_link(src,dst,**kwargs):
            self.assertFalse(list(self.destination.glob('lc-*.json')))
            staged=json.loads((self.destination/src).read_text())
            self.assertEqual(staged['content'],CONTENT)
            return real_link(src,dst,**kwargs)
        with patch.object(lc.os,'link',side_effect=inspect_link):
            self.assertEqual(self.record()['outcome'],'created')

    def test_postpublication_failure_is_indeterminate_without_retry(self):
        real_link=os.link
        def lose_response(*args,**kwargs):
            real_link(*args,**kwargs)
            raise OSError('after publication')
        with patch.object(lc.os,'link',side_effect=lose_response) as link:
            r=self.record()
        self.assertEqual((r['outcome'],r['changed'],r['retry']),('indeterminate','unknown',False))
        self.assertEqual(link.call_count,1)
        self.assertEqual(len(list(self.destination.glob('lc-*.json'))),1)

    def test_candidate_secret_like_text_is_rejected(self):
        for sensitive in ('sk-proj-' + 'A' * 32,
                          '-----BEGIN PRIVATE KEY-----',
                          'password=synthetic-do-not-store'):
            with self.subTest(sensitive=sensitive[:12]):
                self.assert_not_created(self.record({**CONTENT, 'observation': sensitive}))

    def test_remark_secret_like_text_is_rejected(self):
        remarks = self.root / '05_CLAIMS_AND_CONTRADICTIONS'
        remarks.mkdir()
        for sensitive in ('sk-proj-' + 'A' * 32,
                          '-----BEGIN PRIVATE KEY-----',
                          'api_key=synthetic-do-not-store'):
            raw = json.dumps({'observation': sensitive,
                              'evidence_reference': 'fixture',
                              'next_step': 'review', 'disposition': 'no_action'}).encode()
            result = lc.record_remark(str(self.root), raw)
            self.assertEqual((result['status'], result['outcome'], result['changed']),
                             ('denied', 'not_created', 'nothing'))
            self.assertFalse(list(remarks.iterdir()))

    def test_cli_stdin_dispatch_and_receipt(self):
        stdin=io.TextIOWrapper(io.BytesIO(json.dumps(CONTENT).encode()))
        with patch('sys.stdin',stdin),patch('sys.stdout',new_callable=io.StringIO) as out:
            code=main(['learning-candidate-record','--authority-root',str(self.root)])
        self.assertEqual(code,0)
        self.assertEqual(json.loads(out.getvalue())['outcome'],'created')

    def test_cli_does_not_accept_arbitrary_path(self):
        with patch('sys.stderr',new_callable=io.StringIO),self.assertRaises(SystemExit):
            main(['learning-candidate-record','--authority-root',str(self.root),'--path','AGENTS.md'])

if __name__=='__main__': unittest.main()
