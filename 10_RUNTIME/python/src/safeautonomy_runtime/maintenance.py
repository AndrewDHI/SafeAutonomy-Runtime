"""Read-only operator maintenance. No model calls, execution grants or auto-repair.

Inspect only current canonical owners and explicitly selected plugin surfaces.
Static JS/TS extraction supports the installed literal registration format; an
unrecognized format fails rather than pretending it was checked.
"""
from __future__ import annotations

from itertools import combinations
from pathlib import Path
import re
import json
from typing import Any

from .canonical_io import ContextDenied, digest, open_regular, strict_json
from .context_plane import deliver_catalog, deliver_detail, deliver_kernel
from .context_policy import ROUTE_PATH, validate_policy
from .execution_request import ActionMetadata, EffectClass, HumanExecutionConfirmationRequirement
from .proof_context import deliver_proof_context
from .proof_requirements import determine_proof_requirements
from .route_contract import CANONICAL_BOOTSTRAP_SECTIONS, resolve_route

TOOL_RE = re.compile(r'\bname:\s*"(safeautonomy_[a-z0-9_]+)"')
TASK_RE = re.compile(r'\btask:\s*Type\.Union\(\s*\[([\s\S]*?)\]')
SECTION_RE = re.compile(r'\{\s*task:\s*"([^"]+)",\s*detail:\s*"([^"]+)",\s*path:\s*"([^"]+)",\s*heading:\s*"([^"]+)"\s*\}')


def _text(root: str, relative: str) -> str:
    return open_regular(root, relative).decode('utf-8')


def _owners(root: str) -> tuple[dict[str, Any], list[str]]:
    policy = validate_policy(strict_json(open_regular(root, ROUTE_PATH)))
    paths = {'AGENTS.md'}
    for route in policy['task_policies'].values():
        paths.update([route['primary_owner'], *route['required_reads'], *route.get('detail_reads', [])])
    # Active top-level owners only. No archives, logs, node_modules or recursion.
    paths.update('00_SYSTEM/' + p.name for p in sorted((Path(root) / '00_SYSTEM').glob('*.md')))
    return policy, sorted(paths)


def _registered(source: str) -> set[str]:
    registration = re.search(r'tools:\s*\(tool\)\s*=>', source)
    if registration:
        source = source[registration.end():]
        # Count registrations, not the nested factory's returned tool object.
        calls = re.findall(r'\b(?:tool\(\s*|directTool\(tool,\s*)\{', source)
        names = re.findall(r'\b(?:tool\(\s*|directTool\(tool,\s*)\{\s*name:\s*"(safeautonomy_[a-z0-9_]+)"', source)
        if len(calls) != len(names):
            raise ValueError('unrecognized tool registration')
    else:
        names = TOOL_RE.findall(source)
    if not names or len(names) != len(set(names)):
        raise ValueError('unrecognized or duplicate literal tool registrations')
    return set(names)


def _tasks(source: str) -> set[str]:
    match = TASK_RE.search(source)
    if not match:
        raise ValueError('unrecognized literal task schema')
    names = re.findall(r'Type\.Literal\("([a-z0-9_]+)"\)', match[1])
    if not names or len(names) != len(set(names)):
        raise ValueError('empty or duplicate task literals')
    return set(names)


def _context_tasks(source: str) -> set[str]:
    """Recognize the shipped literal enum module; never execute plugin code."""
    blocks = re.findall(r'export const contextTasks\s*=\s*(\[[^;]*?\]);', source)
    old_task = re.search(
        r'export const contextParameters\s*=\s*Type\.Object\(\s*\{\s*task:\s*Type\.String\(\s*\{\s*enum:\s*contextTasks\b', source)
    typed_route = all(re.search(pattern, source) for pattern in (
        r'export const contextParameters\s*=\s*Type\.Object\(\s*\{\s*task:\s*Type\.Optional\(Type\.String\(\s*\{\s*enum:\s*contextTasks\b',
        r'capability:\s*Type\.Optional\(Type\.Object\(\s*\{',
    )) and (
        all(re.search(rf'{field}:\s*Type\.Union\(', source) for field in ('resource', 'operation'))
        or all(re.search(
            rf'{field}:\s*Type\.String\(\{{\s*pattern:\s*["]\^\[a-z\]\[a-z0-9_\]\{{0,63\}}\$["],\s*maxLength:\s*64',
            source) for field in ('resource', 'operation'))
    )
    if len(blocks) != 1 or not (old_task or typed_route):
        raise ValueError('unrecognized modular task schema')
    try:
        names = json.loads(re.sub(r',\s*]', ']', blocks[0]))
    except (ValueError, TypeError) as exc:
        raise ValueError('nonliteral context task enum') from exc
    if not names or any(not isinstance(n, str) or not re.fullmatch(r'[a-z0-9_]+', n) for n in names) or len(names) != len(set(names)):
        raise ValueError('empty, invalid or duplicate context tasks')
    return set(names)


# Exact current seven-mode contract; never infer an ALLOW from partial static parsing.
MODERN_CONTEXT_MODES = (
    'plan', 'task_context', 'section', 'index', 'emergency', 'continue', 'capability',
)


def _modern_context_tasks(index: str, context: str, strict_mode: str) -> set[str]:
    """Verify the actual registered context parameter schema and canonical tasks.

    The old contextParameters schema is still available for legacy fixtures but
    is no longer the installed safeautonomy_context registration.
    """
    if not re.search(r'import\s*\{[^}]*\bp4c2ModeSchema\b[^}]*\}\s*from\s*"\./p4c2-strict-mode-schema\.js"', index):
        raise ValueError('modern seven-mode schema is not imported')
    # Both the plugin registration AND the returned tool factory must use
    # the same strict schema. Finding just one can conceal an unguarded path.
    if len(re.findall(r'\bparameters:\s*p4c2ModeSchema\b', index)) != 2:
        raise ValueError('modern seven-mode schema must bind both tool surfaces')
    if len(re.findall(r'\bname:\s*"safeautonomy_context"', index)) != 2:
        raise ValueError('registered context tool/factory mismatch')
    if not re.search(r'import\s*\{[^}]*\bcontextTasks\b[^}]*\}\s*from\s*"\./context-tool\.js"', strict_mode):
        raise ValueError('canonical task enum is not imported into seven-mode schema')
    if not re.search(r'\b(?:export\s+)?const\s+p4c2ModeSchema\s*=\s*Type\.Union\(\s*\[', strict_mode):
        raise ValueError('seven-mode union not found')
    mode_blocks = re.findall(
        r'Type\.Object\(\s*\{\s*mode:\s*Type\.Literal\("([a-z_]+)"\)', strict_mode)
    match = re.search(r'\b(?:export\s+)?const\s+modeNames\s*=\s*Object\.freeze\(\s*(\[[\s\S]*?\])', strict_mode)
    if not match:
        raise ValueError('seven-mode names missing')
    try:
        declared = json.loads(match[1])
    except (ValueError, TypeError) as exc:
        raise ValueError('nonliteral seven-mode names') from exc
    if tuple(mode_blocks) != MODERN_CONTEXT_MODES or declared != list(MODERN_CONTEXT_MODES):
        raise ValueError('seven-mode schema/declared names mismatch')
    if len(re.findall(r'additionalProperties:\s*false', strict_mode)) < len(MODERN_CONTEXT_MODES):
        raise ValueError('seven-mode exact-arguments constraints missing')
    return _context_tasks(context)


def _modern_bootstrap_counts(text: str) -> tuple[int, int, int]:
    """Strictly recognize actual TS/JS route-contract invocation and page checks."""
    expected = (
        r'\bexpectedCount\s*=\s*route\s*={2,3}\s*"core"\s*\?\s*(\d+)\s*:'
        r'\s*route\s*={2,3}\s*"emergency"\s*\?\s*(\d+)\s*:\s*(\d+)\s*;'
    )
    match = re.search(expected, text)
    if not match or len(re.findall(expected, text)) != 1:
        raise ValueError('unrecognized canonical bootstrap section counts')
    required = [
        r'"route-contract"\s*,\s*"--authority-root"',
        r'"--request-json"',
        r'kind:\s*"bootstrap"\s*,\s*route',
        r'\bresult\.sections\.length\s*!==\s*expectedCount',
        r'\bsha256\(text\)\s*!==\s*response\.detail_sha256',
        r'\bresponse\.route_sha256',
        r'\bresponse\.owner_sha256',
    ]
    for pattern in required:
        if not re.search(pattern, text):
            raise ValueError('route-contract call or canonical integrity check missing')
    return tuple(int(x) for x in match.groups())


def _verify_compiled_dist_integrity(authority_root: str, plugin_root: str, read) -> dict[str, int]:
    """Verify every shipped JS/d.ts + TS source against build-time SHA receipts.

    No compiler or generated code runs inside check-sync. Syntax was tested
    with node --check at manifest generation. A separately trusted rebuild is
    required to establish reproducibility independent of the local receipt.
    """
    plugin = Path(plugin_root)
    package = strict_json(open_regular(plugin_root, 'package.json'))
    manifest_path = plugin / 'build-integrity.json'
    if package.get('name') != 'openclaw-plugin-safeautonomy-runtime':
        # Legacy small fixture/harness plugin, not the installed v4 build.
        if manifest_path.exists():
            raise ValueError('unexpected integrity manifest on non-production plugin')
        return {'sources': 0, 'compiled_js': 0, 'declarations': 0}
    obj = strict_json(read(plugin_root, 'build-integrity.json').encode('utf-8'))
    if not isinstance(obj, dict) or obj.get('schema') != 'safeautonomy-typescript-dist-integrity-v1' or (
        obj.get('generated_by') != 'scripts/write-build-integrity-manifest.mjs'
    ):
        raise ValueError('missing_or_invalid_compiled_integrity_manifest')
    counts = obj.get('counts')
    if not isinstance(counts, dict) or set(counts) != {'sources', 'compiled_js', 'declarations'}:
        raise ValueError('malformed_compiled_counts')
    src = plugin / 'src'
    dist = plugin / 'dist'
    if not src.is_dir() or src.is_symlink() or not dist.is_dir() or dist.is_symlink():
        raise ValueError('source_or_dist_directory_invalid')
    sources = sorted(p.name for p in src.iterdir() if p.name.endswith('.ts'))
    if not sources or any(not re.fullmatch(r'[a-z0-9-]+\.ts', name) for name in sources):
        raise ValueError('invalid_source_module_names')
    actual_dist = sorted(p.name for p in dist.iterdir())
    expected_js = sorted(name[:-3] + '.js' for name in sources)
    expected_dts = sorted(name[:-3] + '.d.ts' for name in sources)
    if actual_dist != sorted([*expected_js, *expected_dts]):
        raise ValueError('source_and_compiled_modules_differ')
    if counts != {'sources': len(sources), 'compiled_js': len(expected_js),
                  'declarations': len(expected_dts)}:
        raise ValueError('compiled_integrity_count_mismatch')
    syntax = obj.get('syntax')
    if syntax != {'method': 'node --check', 'validated_js_count': len(expected_js),
                  'status': 'pass'}:
        raise ValueError('compiled_js_syntax_attestation_missing')
    entries = obj.get('executable_entrypoints')
    scripts = {'python/bin/safeautonomy-runtime-v3': (
        str(plugin.parent / 'python'), 'bin/safeautonomy-runtime-v3'),
        'tests/11_TESTS/run.sh': (authority_root, '11_TESTS/run.sh')}
    if entries != {name: True for name in scripts}:
        raise ValueError('script_execution_metadata_missing')
    tracked = (['src/' + name for name in sources] +
               ['dist/' + name for name in actual_dist] +
               ['package.json', 'package-lock.json', 'tsconfig.json',
                'openclaw.plugin.json', 'scripts/write-build-integrity-manifest.mjs'] +
               list(scripts))
    hashes = obj.get('files')
    if not isinstance(hashes, dict) or set(hashes) != set(tracked):
        raise ValueError('missing_extra_or_duplicate_build_receipt_paths')
    for label in tracked:
        root, relative = scripts.get(label, (plugin_root, label))
        value = hashes[label]
        if not isinstance(value, str) or re.fullmatch('[0-9a-f]{64}', value) is None:
            raise ValueError('malformed_integrity_sha256:' + label)
        # open_regular enforces no symlinks and UTF-8 regular files.
        data = read(root, relative).encode('utf-8')
        if digest(data) != value:
            raise ValueError('built_file_sha256_mismatch:' + label)
        if label in scripts:
            import stat
            target = Path(root) / relative
            if not stat.S_ISREG(target.lstat().st_mode) or (
                target.lstat().st_mode & 0o111
            ) == 0:
                raise ValueError('entrypoint_not_executable:' + label)
    return counts


def check_sync(authority_root: str, runtime_plugin_root: str, harness_root: str | None = None) -> dict[str, Any]:
    issues: list[dict[str, Any]] = []
    checked: list[str] = []
    fingerprints: dict[str, str] = {}
    bindings: dict[tuple[str, str], str] = {}

    def run(label, operation):
        try:
            operation()
            checked.append(label)
        except (ContextDenied, OSError, ValueError, KeyError, TypeError) as exc:
            issues.append({'check': label, 'severity': 'error', 'detail': str(exc)})

    def expect(condition, reason):
        if not condition:
            raise ValueError(reason)

    def read(root, path):
        text = _text(root, path)
        fingerprint = digest(text.encode('utf-8'))
        previous = bindings.setdefault((root, path), fingerprint)
        expect(previous == fingerprint, f'file changed during check: {path}')
        fingerprints[str(Path(root) / path)] = fingerprint
        return text

    policy, owners = _owners(authority_root)
    for path in [ROUTE_PATH, *owners]:
        def owner(path=path):
            text = read(authority_root, path)
            # File scope, type, encoding and freshness are checked by read().
            # Declared kernel boundaries are semantic, never byte quotas.
        run(str(Path(authority_root) / path), owner)

    for task in policy['task_policies']:
        def route(task=task):
            if task == 'discussion_only':
                selected = policy['task_policies'][task]
                expect(not selected['required_reads'] and not selected.get('detail_reads'),
                       'discussion_only must not preload owners')
                expect(not deliver_catalog(authority_root, task=task)['details'],
                       'discussion_only unexpectedly exposes canonical details')
                result = deliver_kernel(authority_root, task=task)
                expect(result['delivery'] == 'no_context_required' and
                       result['kernel'] == {'delivered': False, 'delivered_bytes': 0,
                                            'complete': True, 'text': ''} and
                       result['required_owner_paths'] == [] and result['detail_count'] == 0 and
                       result['authority_effect'] == 'none',
                       'discussion_only must return a successful no-read contract')
                return
            deliver_kernel(authority_root, task=task)
            catalog = deliver_catalog(authority_root, task=task)
            # This exhaustive walk is operator validation, never a model read queue.
            for item in catalog['details']:
                detail = deliver_detail(authority_root, task=task, detail=item['detail'])
                expect(detail['complete'], f'incomplete detail: {item["detail"]}')
        run('route:' + task, route)

    for effect in EffectClass:
        for hec in HumanExecutionConfirmationRequirement:
            def proof(effect=effect, hec=hec):
                action = ActionMetadata('maintenance_probe', 'isolated_validation', effect, hec)
                req = determine_proof_requirements(action)
                for obligation in req['canonical_context_by_obligation']:
                    deliver_proof_context(authority_root, action=action, proof_obligation=obligation)
            run(f'proof-context:{effect.value}/{hec.value}', proof)

    all_tools: set[str] = set()
    # Production checks only the installed plugin. An explicit administrative
    # harness path retains the legacy two-plugin verification contract.
    plugin_surfaces = [(runtime_plugin_root, ['src/index.ts', 'dist/index.js'])]
    if harness_root is not None:
        plugin_surfaces.append((harness_root, ['dist/index.js']))
    for root, sources in plugin_surfaces:
        def plugin(root=root, sources=sources):
            manifest = strict_json(read(root, 'openclaw.plugin.json').encode())
            package = strict_json(read(root, 'package.json').encode())
            expected = manifest['contracts']['tools']
            expect(isinstance(expected, list) and len(expected) == len(set(expected)), 'invalid manifest tool list')
            expect(manifest['version'] == package['version'], 'package/manifest version mismatch')
            for path in sources:
                actual = _registered(read(root, path))
                expect(actual == set(expected), f'{path}: tool mismatch: {sorted(actual ^ set(expected))}')
            all_tools.update(expected)
        run('plugin:' + root, plugin)

    compiled_integrity: dict[str, int] = {}
    def compiled_dist_integrity():
        compiled_integrity.update(_verify_compiled_dist_integrity(
            authority_root, runtime_plugin_root, read))
    run('compiled-dist-integrity', compiled_dist_integrity)

    for path in ['src/index.ts', 'dist/index.js']:
        def task_schema(path=path):
            source = read(runtime_plugin_root, path)
            if TASK_RE.search(source):
                tasks = _tasks(source)
            elif re.search(r'\bparameters:\s*p4c2ModeSchema\b', source):
                module = read(runtime_plugin_root, path.replace('index.', 'context-tool.'))
                schema = read(runtime_plugin_root, path.replace('index.', 'p4c2-strict-mode-schema.'))
                tasks = _modern_context_tasks(source, module, schema)
            else:
                expect(re.search(r'import\s*\{[^}]*\bcontextParameters\b[^}]*\}\s*from\s*"\./context-tool\.js"', source),
                       'unrecognized context schema import')
                expect(re.search(r'parameters:\s*contextParameters\b', source), 'context schema is not used')
                module = read(runtime_plugin_root, path.replace('index.', 'context-tool.'))
                tasks = _context_tasks(module)
            expect(tasks == set(policy['task_policies']),
                   'plugin task literals differ from READ_PATH_POLICY.json')
        run('task-schema:' + path, task_schema)

    def recommendation_context():
        sources = [read(runtime_plugin_root, p) for p in
                   ['src/recommendation-context.ts', 'dist/recommendation-context.js']]
        legacy = [bool(re.search(r'SECTION_REQUESTS\s*=\s*\[', s)) for s in sources]
        expect(legacy[0] == legacy[1], 'source/build recommendation route format mismatch')
        if legacy[0]:
            requests_before = None
            for path, text in zip(['src/recommendation-context.ts', 'dist/recommendation-context.js'], sources):
                block = re.search(r'SECTION_REQUESTS\s*=\s*\[([\s\S]*?)\]', text)
                expect(block is not None, f'{path}: SECTION_REQUESTS missing')
                requests = SECTION_RE.findall(block[1])
                expect(bool(requests) and len(requests) == block[1].count('task:'),
                       f'{path}: unrecognized section requests')
                if requests_before is not None:
                    expect(requests == requests_before, 'source/build recommendation section mismatch')
                requests_before = requests
                for task, detail, owner, heading in requests:
                    delivered = deliver_detail(authority_root, task=task, detail=detail)
                    expect(delivered['path'] == owner and delivered['heading'] == heading and delivered['complete'],
                           f'{path}: wrong/incomplete section {detail}')
            return
        counts = [_modern_bootstrap_counts(s) for s in sources]
        expect(counts[0] == counts[1], 'source/build modern bootstrap count mismatch')
        registry = CANONICAL_BOOTSTRAP_SECTIONS
        expect(len(registry) == len(set(registry)) and bool(registry),
               'canonical bootstrap registry empty or duplicated')
        expected = {'all': len(registry),
                    'core': sum(t != 'emergency_safety_decision' for t, _, _, _ in registry),
                    'emergency': sum(t == 'emergency_safety_decision' for t, _, _, _ in registry)}
        expect(all(expected.values()) and counts[0] ==
               (expected['core'], expected['emergency'], expected['all']),
               'modern bootstrap counts differ from Python canonical source registry')
        for route in ('core', 'emergency', 'all'):
            packet = resolve_route(authority_root, {'kind': 'bootstrap', 'route': route})
            actual = packet['result']['sections']
            selected = [row for row in registry if route == 'all' or
                        (row[0] == 'emergency_safety_decision') == (route == 'emergency')]
            expect(packet['status'] == 'ok' and packet['authority_effect'] == 'none' and
                   packet['changed'] == 'nothing' and
                   packet['content_status'] == 'verified_canonical_sections' and
                   packet['result']['route'] == route and len(actual) == len(selected),
                   'canonical bootstrap delivery/authority mismatch')
            for (task, detail, owner, heading), delivered in zip(selected, actual):
                expect(delivered['task'] == task and delivered['detail'] == detail and
                       delivered['path'] == owner and delivered['heading'] == heading and
                       delivered['delivered'] is True and delivered['complete'] is True and
                       isinstance(delivered['detail_sha256'], str) and
                       re.fullmatch(r'[0-9a-f]{64}', delivered['detail_sha256']) is not None,
                       'modern canonical section identity/hash missing')
        # Static file/route-contract verification; not proof of Gateway activity or semantic safety.
    run('recommendation-context', recommendation_context)

    # Broaden from backtick-marked spellings to bare literal references.
    # Two exact YAML metadata identifiers contain the tool-name prefix but
    # are not callable tools; document this narrow exception explicitly.
    non_tool_metadata = {'safeautonomy_approval_scope_verification_receipt', 'safeautonomy_root'}
    for path in owners:
        def references(path=path):
            text = read(authority_root, path)
            refs = set(re.findall(r'\bsafeautonomy_[a-z0-9_]+\b', text))
            expect(refs - non_tool_metadata <= all_tools,
                   f'undocumented registration for referenced tool(s): {sorted(refs - non_tool_metadata - all_tools)}')
        run('tool-references:' + path, references)

    # Repeat the first-pass file snapshot reads but report them separately,
    # never inflate the number of independent assertions with each reread.
    reverified = list(bindings)
    def stable_files():
        for root, path in reverified:
            read(root, path)
    run('file-stability', stable_files)

    return {'status': 'pass' if not issues else 'fail', 'operation': 'check-sync',
            'changed': 'nothing', 'authority_effect': 'none', 'checks_passed': len(checked),
            'checked': checked, 'issues': issues, 'file_sha256': fingerprints,
            'compiled_integrity': compiled_integrity,
            'files_reverified': len(reverified),
            'limits': ['Static on-disk structural and SHA checks only; not semantic equivalence of prose.',
                       'Build integrity receipt is local and unsigned: independently rebuild to verify reproducibility.',
                       'JS syntax is parsed by node --check at build-time, never executed by check-sync.',
                       'No Gateway/config/allowlist or model-behavior validation.',
                       'No automatic edits. Long files and partial starting pages are normal.']}


def find_duplicates(authority_root: str, *, min_words: int = 30, similarity: float = 0.85) -> dict[str, Any]:
    if min_words < 10 or not 0.5 <= similarity <= 1:
        raise ValueError('min_words must be >= 10; similarity must be between 0.5 and 1')
    _, paths = _owners(authority_root)
    paragraphs = []
    whole_files: dict[str, list[str]] = {}
    sentence_locations: dict[str, list[dict[str, Any]]] = {}
    # Exact long repeated clauses may occur within differently-worded paragraphs.
    # This is an operator-only report; no duplicates are deleted or promoted.
    for path in paths:
        text = _text(authority_root, path)
        absolute = str(Path(authority_root) / path)
        whole_files.setdefault(digest(text.encode()), []).append(absolute)
        for match in re.finditer(r'\S[\s\S]*?(?=\n\s*\n|\Z)', text):
            # Whitespace normalization only: preserve negation, punctuation and case.
            normalized = ' '.join(match[0].split())
            words = normalized.split()
            if len(words) < min_words:
                continue
            shingles = {tuple(words[i:i + 5]) for i in range(len(words) - 4)}
            paragraphs.append((absolute, text.count('\n', 0, match.start()) + 1, normalized, shingles))
        for sentence in re.finditer(r'[^.!?]+(?:[.!?](?=\s|\Z)|\Z)', text):
            normalized = ' '.join(sentence[0].split())
            words = normalized.split()
            if 15 <= len(words) <= 200:
                sentence_locations.setdefault(normalized, []).append({
                    'path': absolute, 'line': text.count('\n', 0, sentence.start()) + 1,
                })
    candidates = []
    for a, b in combinations(paragraphs, 2):
        score = len(a[3] & b[3]) / len(a[3] | b[3])
        if score >= similarity:
            candidates.append({'kind': 'exact_paragraph' if a[2] == b[2] else 'similar_paragraph',
                               'similarity': round(score, 4),
                               'locations': [{'path': a[0], 'line': a[1]}, {'path': b[0], 'line': b[1]}]})
    repeated_sentences = [
        {'kind': 'exact_long_sentence', 'words': len(sentence.split()),
         'locations': locations}
        for sentence, locations in sentence_locations.items() if len(locations) > 1
    ]
    repeated_sentences.sort(key=lambda row: (-row['words'], row['locations'][0]['path']))
    return {'status': 'ok', 'operation': 'find-duplicates', 'changed': 'nothing', 'authority_effect': 'none',
            'files_checked': [str(Path(authority_root) / p) for p in paths],
            'parameters': {'min_words': min_words, 'similarity': similarity, 'shingle_words': 5,
                           'minimum_exact_sentence_words': 15},
            'identical_files': [items for items in whole_files.values() if len(items) > 1],
            'candidates': candidates, 'repeated_sentences': repeated_sentences,
            'limits': ['Candidates for human review, not proof of redundant authority or safe deletion.',
                       'Sentence segmentation is lexical, not semantic; code and headings may cause noise.',
                       'Active root/owner Markdown only; no archives or recursive corpus scan.',
                       'Paraphrases and semantic contradictions may not be detected.']}
