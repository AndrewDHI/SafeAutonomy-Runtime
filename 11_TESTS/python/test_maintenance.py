import contextlib
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from test_context_delivery import v4_fixture_owner

from safeautonomy_runtime.canonical_io import ContextDenied
from safeautonomy_runtime.cli import main
from safeautonomy_runtime.maintenance import check_sync, find_duplicates, _context_tasks


class MaintenanceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.root = self.base / 'workspace'
        self.plugin = self.base / 'runtime-plugin'
        self.harness = self.base / 'harness'
        for path in [self.root / '00_SYSTEM', self.plugin / 'src', self.plugin / 'dist', self.harness / 'dist']:
            path.mkdir(parents=True)
        self.write(self.root, 'AGENTS.md', '# Root\n')
        self.write(self.root, 'NEXT_ACTIONS.md', '# Current\n')
        self.write(self.root, '00_SYSTEM/EMERGENCY_PROTOCOL.md', '# Emergency\n\n## Bounded search and necessity\nRule.\n')
        self.write(self.root, '00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md',
                   '# Approval\n\n## Authority Kernel\nRule.\n\n## Scope / Human Execution Confirmation / Fail-Closed Kernel\nRule.\n\n## Life-Critical Action Admissibility\nRule.\n')
        self.policy = {'contract_id': 'safeautonomy.read_path_policy', 'schema_version': 4,
                       'owner_status': 'active_authority_by_topic', 'authority_scope': 'fixture',
                       'runtime_authority_effect': 'none', 'pass_grants_approval': False,
                       'global_forbidden_effects': [], 'effect_groups': {},
                       'owner_roles': {'AGENTS.md': {'role': 'canonical_reference'},
                           '00_SYSTEM/EMERGENCY_PROTOCOL.md': {'role':'canonical_reference'},
                           '00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md': {'role':'canonical_reference'}},
                       'direct_references': {}, 'task_policies': {
                           'emergency_safety_decision': {'primary_owner': '00_SYSTEM/EMERGENCY_PROTOCOL.md',
                               'required_reads': ['00_SYSTEM/EMERGENCY_PROTOCOL.md', '00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md'],
                               'forbidden_effect_groups': [], 'forbidden_actions': [], 'note': 'test'}}}
        self.write(self.root, '00_SYSTEM/READ_PATH_POLICY.json', json.dumps(self.policy))
        for root in [self.plugin, self.harness]:
            self.write(root, 'package.json', json.dumps({'version': '1'}))
            self.write(root, 'openclaw.plugin.json', json.dumps({'version': '1', 'contracts': {'tools': ['safeautonomy_test']}}))
            self.write(root, 'dist/index.js', 'name: "safeautonomy_test", task: Type.Union([Type.Literal("emergency_safety_decision")])')
        self.write(self.plugin, 'src/index.ts', (self.plugin / 'dist/index.js').read_text())
        sections = 'export const SECTION_REQUESTS = [{ task: "emergency_safety_decision", detail: "emergency.bounded_search_and_necessity", path: "00_SYSTEM/EMERGENCY_PROTOCOL.md", heading: "## Bounded search and necessity" }];'
        for path in ['src/recommendation-context.ts', 'dist/recommendation-context.js']:
            self.write(self.plugin, path, sections)

    def write(self, root, path, text):
        if root == self.root and path in {
            'AGENTS.md', '00_SYSTEM/EMERGENCY_PROTOCOL.md',
            '00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md'
        }:
            text = v4_fixture_owner(text)
        (root / path).write_text(text, encoding='utf-8')

    def check(self):
        return check_sync(str(self.root), str(self.plugin), str(self.harness))

    def test_optional_context_task_requires_exact_typed_capability_route(self):
        base = 'export const contextTasks = ["exact_scope_review"];\n'
        extended = ('export const contextParameters = Type.Object({'
                    'task: Type.Optional(Type.String({enum:contextTasks})),'
                    'capability: Type.Optional(Type.Object({'
                    'resource: Type.Union([]), operation: Type.Union([])'
                    '}, {additionalProperties:false}))'
                    '}, {additionalProperties:false});')
        self.assertEqual(_context_tasks(base + extended), {'exact_scope_review'})
        freeform = (extended.replace('resource: Type.Union([])',
                    'resource: Type.String({ pattern:"^[a-z][a-z0-9_]{0,63}$", maxLength:64 })')
                    .replace('operation: Type.Union([])',
                    'operation: Type.String({ pattern:"^[a-z][a-z0-9_]{0,63}$", maxLength:64 })'))
        self.assertEqual(_context_tasks(base + freeform), {'exact_scope_review'})
        with self.assertRaises(ValueError):
            _context_tasks(base + freeform.replace('maxLength:64', 'maxLength:65536'))
        for changed in (
            extended.replace('capability: Type.Optional(', 'capability_not_supported: Type.Optional('),
            extended.replace('operation: Type.Union([])', 'operation: Type.String()'),
            extended.replace('resource: Type.Union([])', 'resource: Type.String()'),
        ):
            with self.assertRaises(ValueError):
                _context_tasks(base + changed)

    def test_consistent_graph_passes_and_does_not_write(self):
        before = {str(p): p.read_bytes() for p in self.base.rglob('*') if p.is_file()}
        result = self.check()
        self.assertEqual(result['status'], 'pass', result['issues'])
        self.assertEqual(before, {str(p): p.read_bytes() for p in self.base.rglob('*') if p.is_file()})

    def test_missing_proof_detail_fails(self):
        self.write(self.root, '00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md', '# Approval\n')
        self.assertTrue(any(i['check'].startswith('proof-context:') for i in self.check()['issues']))

    def test_source_and_build_task_drift_fails(self):
        self.write(self.plugin, 'dist/index.js', 'name: "safeautonomy_test", task: Type.Union([Type.Literal("obsolete")])')
        self.assertTrue(any(i['check'] == 'task-schema:dist/index.js' for i in self.check()['issues']))

    def test_manifest_and_registration_drift_fails(self):
        self.write(self.harness, 'dist/index.js', 'name: "safeautonomy_obsolete"')
        self.assertEqual(self.check()['status'], 'fail')

    def test_missing_documented_tool_fails(self):
        self.write(self.root, 'AGENTS.md', 'Use `safeautonomy_missing` here.\n')
        self.assertTrue(any(i['check'] == 'tool-references:AGENTS.md' for i in self.check()['issues']))

    def test_unquoted_unknown_tool_reference_is_not_ignored(self):
        self.write(self.root, 'AGENTS.md',
                   'Call safeautonomy_unknown_new_tool for this operation.\n')
        result = self.check()
        self.assertEqual(result['status'], 'fail')
        self.assertTrue(any(row['check'] == 'tool-references:AGENTS.md'
                            for row in result['issues']), result['issues'])

    def test_unknown_schema_format_is_not_silent_pass(self):
        self.write(self.plugin, 'src/index.ts', 'name: "safeautonomy_test", task: computedSchema')
        self.assertTrue(any(i['check'] == 'task-schema:src/index.ts' for i in self.check()['issues']))

    def test_guidance_build_drift_fails(self):
        path = self.plugin / 'dist/recommendation-context.js'
        path.write_text(path.read_text().replace('Bounded search and necessity', 'Missing heading'))
        self.assertTrue(any(i['check'] == 'recommendation-context' for i in self.check()['issues']))

    def test_long_owner_and_long_declared_kernel_both_pass(self):
        text = '# Root\n' + 'я' * 165000
        self.write(self.root, 'AGENTS.md', text)
        self.assertEqual(self.check()['status'], 'pass')
        self.write(self.root, 'AGENTS.md', text + '\nKernel end.\n')
        self.assertEqual(self.check()['status'], 'pass')

    def test_discussion_route_checks_no_delivery_instead_of_demanding_preload(self):
        self.policy['task_policies']['discussion_only'] = {
            'primary_owner': '00_SYSTEM/EMERGENCY_PROTOCOL.md', 'required_reads': [],
            'forbidden_effect_groups': [], 'forbidden_actions': [], 'note': 'No-read route'}
        self.write(self.root, '00_SYSTEM/READ_PATH_POLICY.json', json.dumps(self.policy))
        for path in ['src/index.ts', 'dist/index.js']:
            text = (self.plugin / path).read_text().replace(
                'Type.Literal("emergency_safety_decision")',
                'Type.Literal("emergency_safety_decision"), Type.Literal("discussion_only")')
            self.write(self.plugin, path, text)
        self.assertEqual(self.check()['status'], 'pass', self.check()['issues'])

        # A regression to the former stale_policy denial must no longer pass sync.
        from safeautonomy_runtime.maintenance import deliver_kernel
        def stale_discussion(root, *, task):
            if task == 'discussion_only':
                raise ContextDenied('primary owner is outside canonical route', 'stale_policy')
            return deliver_kernel(root, task=task)
        with patch('safeautonomy_runtime.maintenance.deliver_kernel', side_effect=stale_discussion):
            result = self.check()
        self.assertEqual(result['status'], 'fail')
        self.assertTrue(any(i['check'] == 'route:discussion_only' for i in result['issues']))

    def test_runtime_only_sync_excludes_bad_harness_and_keeps_offline_validation(self):
        self.write(self.harness, 'package.json', '{"version":"2"}')
        runtime = check_sync(str(self.root), str(self.plugin))
        self.assertEqual(runtime['status'], 'pass')
        self.assertFalse(any(str(self.harness) in x for x in runtime['checked']))
        offline = self.check()
        self.assertEqual(offline['status'], 'fail')
        self.assertTrue(any(str(self.harness) in x['check'] for x in offline['issues']))

    def test_cli_exit_codes(self):
        args = ['check-sync', '--authority-root', str(self.root), '--runtime-plugin-root', str(self.plugin), '--harness-root', str(self.harness)]
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(main(args), 0)
            self.write(self.harness, 'package.json', '{"version":"2"}')
            self.assertEqual(main(args), 2)

    def test_duplicates_exact_near_paths_lines_and_archive_exclusion(self):
        text = ' '.join(f'word{i}' for i in range(100))
        self.write(self.root, 'AGENTS.md', '# Root\n\n' + text + '\n')
        self.write(self.root, '00_SYSTEM/SESSION_START_PROTOCOL.md', '# Session\n\n' + text + '\n\n' + text.replace('word25', 'changed25'))
        (self.root / 'archive').mkdir()
        self.write(self.root, 'archive/old.md', text)
        result = find_duplicates(str(self.root))
        self.assertEqual(len(result['candidates']), 3)
        exact = next(c for c in result['candidates'] if c['kind'] == 'exact_paragraph')
        # The v4 owner YAML moves AGENTS' paragraph from line 3 to line 10.
        self.assertEqual(
            {(Path(item['path']).name, item['line']) for item in exact['locations']},
            {('SESSION_START_PROTOCOL.md', 3), ('AGENTS.md', 10)},
        )
        self.assertTrue(any(c['kind'] == 'similar_paragraph' for c in result['candidates']))
        self.assertFalse(any('archive' in p for p in result['files_checked']))
        self.assertNotIn('NEXT_ACTIONS.md', result['files_checked'])

    def test_exact_repeated_long_sentence_inside_different_paragraphs(self):
        shared = ' '.join('verified_clause_' + str(i) for i in range(24)) + '.'
        self.write(self.root, 'AGENTS.md',
                   '# Root\n\nFirst unrelated preface. ' + shared + ' Different ending.\n')
        self.write(self.root, '00_SYSTEM/SESSION_START_PROTOCOL.md',
                   '# Session\n\nSecond unrelated beginning. ' + shared + ' Another ending.\n')
        result = find_duplicates(str(self.root))
        self.assertEqual(result['status'], 'ok')
        self.assertTrue(any(x['words'] >= 20 and len(x['locations']) == 2
                            for x in result['repeated_sentences']),
                        result['repeated_sentences'][:4])

    def test_symlink_owner_refused_without_following(self):
        target = self.root / 'AGENTS.md'
        target.unlink()
        target.symlink_to(self.root / 'NEXT_ACTIONS.md')
        self.assertEqual(self.check()['status'], 'fail')
        with self.assertRaises(ContextDenied):
            find_duplicates(str(self.root))

    def test_duplicate_cli_is_read_only_and_returns_json(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(main(['find-duplicates', '--authority-root', str(self.root)]), 0)
        self.assertEqual(json.loads(out.getvalue())['changed'], 'nothing')


if __name__ == '__main__':
    unittest.main()
