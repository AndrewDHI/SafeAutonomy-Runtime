from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from safeautonomy_runtime.live_state import live_status

SNAPSHOT = {'observed_at':'2026-09-27T00:00:00Z',
            'sync':{'status':'pass','issue_checks':[]}, 'duplicates':{'status':'ok'},
            'repositories':{'workspace':{'status':'ok'}},
            'tests':'not_run_by_status','model_acceptance':'not_established_by_status'}

class ObservationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve()

    def test_status_never_reads_or_rewrites_legacy_file(self):
        path=self.root/'NEXT_ACTIONS.md';path.write_text('malformed legacy content')
        with patch('safeautonomy_runtime.live_state._snapshot',return_value=SNAPSHOT):
            result=live_status(str(self.root),'plugin','harness')
        self.assertEqual(result['changed'],'nothing');self.assertFalse(result['persisted'])
        self.assertEqual(path.read_text(),'malformed legacy content')
        self.assertNotIn('malformed',str(result))

    def test_no_legacy_file_required(self):
        with patch('safeautonomy_runtime.live_state._snapshot',return_value=SNAPSHOT):
            self.assertEqual(live_status(str(self.root),'p','h')['health'],'pass')
        self.assertEqual(list(self.root.iterdir()),[])

    def test_failed_check_is_attention_not_success_or_completion(self):
        for field in ['sync','duplicates']:
            snapshot={**SNAPSHOT,field:{'status':'unavailable'}}
            with patch('safeautonomy_runtime.live_state._snapshot',return_value=snapshot):
                result=live_status(str(self.root),'p','h')
            self.assertEqual(result['health'],'attention')
            self.assertEqual(result['snapshot']['tests'],'not_run_by_status')
            self.assertEqual(result['snapshot']['model_acceptance'],'not_established_by_status')

    def test_each_read_collects_new_observations(self):
        with patch('safeautonomy_runtime.live_state._snapshot',side_effect=[SNAPSHOT,{**SNAPSHOT,'observed_at':'later'}]):
            first=live_status(str(self.root),'p','h');second=live_status(str(self.root),'p','h')
        self.assertNotEqual(first['snapshot']['observed_at'],second['snapshot']['observed_at'])

    def test_production_status_never_requests_harness(self):
        with patch('safeautonomy_runtime.live_state._snapshot', return_value=SNAPSHOT) as read:
            result = live_status(str(self.root), 'runtime-plugin')
        read.assert_called_once_with(str(self.root), 'runtime-plugin', None)
        self.assertNotIn('harness', result['snapshot']['repositories'])

    def test_status_cli_accepts_runtime_without_test_harness(self):
        from safeautonomy_runtime.cli import build_parser
        args = build_parser().parse_args([
            "status", "--authority-root", str(self.root),
            "--runtime-plugin-root", "runtime-plugin",
        ])
        self.assertIsNone(args.harness_root)
