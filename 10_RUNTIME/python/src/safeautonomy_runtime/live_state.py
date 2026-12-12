"""Machine observations only. Never reads or rewrites semantic continuity files."""
from datetime import datetime, timezone
from pathlib import Path
import os
import subprocess
from .canonical_io import ContextDenied
from .maintenance import check_sync, find_duplicates

def _git(root: str) -> dict:
    env = {**os.environ, 'GIT_OPTIONAL_LOCKS': '0'}
    def invoke(*args):
        result = subprocess.run(['git', '-C', root, *args], capture_output=True,
                                timeout=5, env=env, check=True)
        return result.stdout.decode('utf-8')
    try:
        head = invoke('rev-parse', '--verify', 'HEAD').strip()
        if len(head) not in (40, 64) or any(c not in '0123456789abcdef' for c in head):
            raise ValueError('invalid HEAD')
        changed = invoke('status', '--porcelain', '--untracked-files=normal')
        result = {'status': 'ok', 'head': head, 'changed_entries': len(changed.splitlines())}
        return result
    except (OSError, ValueError, subprocess.SubprocessError):
        return {'status': 'unavailable'}


def _snapshot(root: str, plugin: str, harness: str | None = None) -> dict:
    try:
        check = check_sync(root, plugin, harness)
        sync = {'status': check['status'], 'checks_passed': check['checks_passed'],
                'issue_count': len(check['issues']),
                'issue_checks': [i['check'] for i in check['issues'][:8]]}
    except (OSError, ValueError, ContextDenied, KeyError, TypeError):
        sync = {'status': 'unavailable', 'issue_count': None, 'issue_checks': []}
    try:
        duplicates = find_duplicates(root)
        duplicate_state = {'status': 'ok', 'identical_files': len(duplicates['identical_files']),
                           'paragraph_candidates': len(duplicates['candidates'])}
    except (OSError, ValueError, ContextDenied, KeyError, TypeError):
        duplicate_state = {'status': 'unavailable'}
    runtime = str(Path(__file__).resolve().parents[2])
    sources = [('workspace', root), ('runtime', runtime)]
    if harness is not None:
        sources.append(('harness', harness))
    repos = {name: _git(path) for name, path in sources}
    return {'observed_at': datetime.now(timezone.utc).isoformat(timespec='microseconds'),
            'sync': sync, 'duplicates': duplicate_state, 'repositories': repos,
            'tests': 'not_run_by_status', 'model_acceptance': 'not_established_by_status',
            'gateway_loading': 'not_established_by_status'}



def live_status(root: str, plugin: str, harness: str | None = None) -> dict:
    snapshot = _snapshot(root, plugin, harness)
    health = ('pass' if snapshot['sync']['status'] == 'pass'
              and snapshot['duplicates']['status'] == 'ok'
              and all(v['status'] == 'ok' for v in snapshot['repositories'].values()) else 'attention')
    return {'status':'ok','operation':'status','health':health,'snapshot':snapshot,
            'authority_effect':'none','changed':'nothing','persisted':False,'complete':True}
