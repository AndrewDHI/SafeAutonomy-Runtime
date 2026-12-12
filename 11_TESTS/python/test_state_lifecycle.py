from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from safeautonomy_runtime.state_store import Source, StateError
from safeautonomy_runtime.state_lifecycle import Lifecycle


class LifecycleTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name).resolve();self.state=self.root/'state';self.state.mkdir(mode=0o700)
        self.store=Lifecycle(self.state,self.root);self.store.initialize()
        self.store.apply('seed',0,'create',{'type':'create','goal':'SafeAutonomy'},Source('operator','migration','checkpoint-P03'))
        self.store.seed('seed')
        self.scope=('run-1','main','agent:main:main','session-1')
        self.proposal={'changes':[{'type':'set_next_step','text':'MODEL_ONLY_STEP'}]}
        self.legacy_proposal={'type':'batch','changes':self.proposal['changes']}

    def turn_row(self, run_id):
        with self.store._db() as db:
            return db.execute('SELECT * FROM turns WHERE run_id=?', (run_id,)).fetchone()

    def legacy_turn(self, scope, status, proposal=None, receipt=None, reason=None):
        # Construct a pre-cutover row in this temporary database. The new stage()
        # intentionally refuses proposals; it must not be used to fake migration.
        self.store.begin(*scope)
        with self.store._db(write=True) as db:
            db.execute('UPDATE turns SET status=?,proposal=?,result=?,reason=? WHERE run_id=?',
                       (status, json.dumps(proposal) if proposal is not None else None,
                        json.dumps(receipt) if receipt is not None else None, reason, scope[0]))
        return self.turn_row(scope[0])

    def test_success_without_footer_records_runtime_outcome_not_semantic_completion(self):
        first=self.store.begin(*self.scope)
        original=self.store.read(first['workflow_id'])
        events=self.store.history(first['workflow_id'])
        result=self.store.end(*self.scope,True,None)
        self.assertEqual(result['outcome'],'recorded')
        self.assertEqual(result['changed'],'turn_outcome_recorded')
        self.assertEqual(result['authority_effect'],'none')
        self.assertEqual(result['run_id'],self.scope[0])
        self.assertEqual(result['session_id'],self.scope[3])
        receipt=result['receipt']
        self.assertEqual(receipt['source'],{'actor':'runtime','run_id':self.scope[0],
                                          'message_id':None,'source_kind':'host_turn_outcome'})
        self.assertEqual((receipt['agent_id'],receipt['session_key'],receipt['session_id']),self.scope[1:])
        self.assertEqual(receipt['workflow_id'],first['workflow_id'])
        self.assertEqual(receipt['revision'],first['revision'])
        self.assertEqual(receipt['change_type'],'observe_turn')
        self.assertIs(receipt['success'],True)
        self.assertEqual(receipt['authority_effect'],'none')
        with self.store._db() as db:
            status,proposal,raw,reason,operation=db.execute(
                'SELECT status,proposal,result,reason,operation_id FROM turns WHERE run_id=?',
                (self.scope[0],)).fetchone()
        self.assertEqual((status,proposal,reason),('observed',None,None))
        self.assertEqual(json.loads(raw),receipt)
        self.assertEqual(operation,receipt['operation_id'])
        self.assertEqual(self.store.read(first['workflow_id']),original)
        self.assertEqual(self.store.history(first['workflow_id']),events)
        self.assertEqual(original['state']['status'],'active')
        later=self.store.begin('later',*self.scope[1:])
        self.assertEqual(later['prior_gaps'],[])
        self.assertEqual(later['prior_gap_count'],0)

    def test_failed_turn_remains_visible_and_cannot_be_reopened_as_success(self):
        first=self.store.begin(*self.scope)
        original=self.store.read(first['workflow_id'])
        result=self.store.end(*self.scope,False,None)
        self.assertEqual(result['outcome'],'recorded')
        self.assertIs(result['receipt']['success'],False)
        self.assertEqual(result['receipt']['source']['actor'],'runtime')
        stored=self.turn_row(self.scope[0])
        reopened=Lifecycle(self.state,self.root)
        retry=reopened.begin(*self.scope)
        self.assertEqual(retry['turn_status'],'failed')
        self.assertEqual(retry['revision'],first['revision'])
        with self.assertRaisesRegex(StateError,'turn_outcome_conflict'):
            reopened.end(*self.scope,True,None)
        self.assertEqual(self.turn_row(self.scope[0]),stored)
        later=reopened.begin('later',*self.scope[1:])
        self.assertEqual(later['prior_gaps'],[{'run_id':'run-1','status':'failed','reason':'run_failed'}])
        self.assertEqual(later['prior_gap_count'],1)
        self.assertEqual(self.store.read(first['workflow_id']),original)
        history=reopened.read_binding(*self.scope[1:3])
        failed=next(t for t in history['recent_turns'] if t['run_id']=='run-1')
        self.assertEqual(failed['status'],'failed')
        self.assertIs(failed['receipt']['success'],False)
        self.assertEqual(history['historical_state']['status'],'active')
        self.assertFalse(history['task_assignment'])

    def test_lost_receipt_replay_is_idempotent_and_opposite_outcome_is_rejected(self):
        for success in (True,False):
            with self.subTest(success=success):
                scope=(f'outcome-{success}',*self.scope[1:])
                first=self.store.begin(*scope)
                result=self.store.end(*scope,success,None)
                row=self.turn_row(scope[0])
                state=self.store.read(first['workflow_id'])
                events=self.store.history(first['workflow_id'])
                reopened=Lifecycle(self.state,self.root)
                for _ in range(2):
                    replay=reopened.end(*scope,success,None)
                    self.assertEqual(replay['outcome'],'replayed')
                    self.assertEqual(replay['changed'],'nothing')
                    self.assertEqual(replay['receipt'],result['receipt'])
                    self.assertEqual(self.turn_row(scope[0]),row)
                with self.assertRaisesRegex(StateError,'turn_outcome_conflict'):
                    reopened.end(*scope,not success,None)
                self.assertEqual(self.turn_row(scope[0]),row)
                self.assertEqual(self.store.read(first['workflow_id']),state)
                self.assertEqual(self.store.history(first['workflow_id']),events)

    def test_outcome_and_receipt_roll_back_together_on_interrupted_commit(self):
        first=self.store.begin(*self.scope)
        row=self.turn_row(self.scope[0])
        state=self.store.read(first['workflow_id'])
        events=self.store.history(first['workflow_id'])
        original_db=self.store._db

        @contextmanager
        def interrupt_write(*, write=False):
            with original_db(write=write) as db:
                yield db
                if write:
                    raise RuntimeError('simulated interruption before commit')

        with patch.object(self.store,'_db',interrupt_write):
            with self.assertRaisesRegex(RuntimeError,'simulated interruption'):
                self.store.end(*self.scope,True,None)
        self.assertEqual(self.turn_row(self.scope[0]),row)
        self.assertEqual(self.store.read(first['workflow_id']),state)
        self.assertEqual(self.store.history(first['workflow_id']),events)
        result=Lifecycle(self.state,self.root).end(*self.scope,True,None)
        self.assertEqual(result['outcome'],'recorded')
        self.assertEqual(result['receipt']['operation_id'],row[7])
        self.assertEqual(self.store.read(first['workflow_id']),state)

    def test_restart_does_not_infer_outcome_for_unfinished_turn(self):
        self.store.begin(*self.scope)
        row=self.turn_row(self.scope[0])
        reopened=Lifecycle(self.state,self.root)
        later=reopened.begin('later',*self.scope[1:])
        self.assertEqual(self.turn_row(self.scope[0]),row)
        self.assertIn({'run_id':'run-1','status':'started','reason':None},later['prior_gaps'])
        with self.assertRaisesRegex(StateError,'turn_not_open'):
            reopened.finish(*self.scope,success=True,recovering=True)
        self.assertEqual(self.turn_row(self.scope[0]),row)

    def test_binding_survives_restart_and_session_reset_without_restoring_model_work(self):
        first=self.store.begin(*self.scope)
        result=self.store.end(*self.scope,True,None)
        reopened=Lifecycle(self.state,self.root)
        same=reopened.begin('run-2','main','agent:main:main','session-2')
        other=reopened.begin('other','main','agent:main:other','session-other')
        self.assertEqual(first['workflow_id'],same['workflow_id'])
        self.assertNotEqual(same['workflow_id'],other['workflow_id'])
        self.assertEqual(same['state'],first['state'])
        self.assertEqual(same['revision'],first['revision'])
        history=reopened.read_binding('main','agent:main:main')
        prior=next(t for t in history['recent_turns'] if t['run_id']=='run-1')
        self.assertEqual(prior['receipt'],result['receipt'])
        self.assertEqual(prior['session_id'],'session-1')
        self.assertEqual({t['run_id'] for t in history['recent_turns']},{'run-1','run-2'})
        isolated=reopened.read_binding('main','agent:main:other')
        self.assertEqual([t['run_id'] for t in isolated['recent_turns']],['other'])

    def test_wrong_native_binding_is_rejected_before_proposal_or_outcome_handling(self):
        self.store.begin(*self.scope)
        row=self.turn_row(self.scope[0])
        for index in range(4):
            scope=list(self.scope);scope[index]='other'
            with self.subTest(field=index):
                if index:
                    with self.assertRaisesRegex(StateError,'turn_binding_mismatch'):
                        self.store.begin(*scope)
                for proposal in (None,{'changes':[{'type':[]}]}):
                    with self.assertRaisesRegex(StateError,'turn_binding_mismatch'):
                        self.store.end(*scope,True,proposal)
                with self.assertRaisesRegex(StateError,'turn_binding_mismatch'):
                    self.store.stage(*scope,self.proposal,terminal_success=True)
                self.assertEqual(self.turn_row(self.scope[0]),row)

    def test_all_model_proposals_are_rejected_without_persistence_including_no_change(self):
        first=self.store.begin(*self.scope)
        row=self.turn_row(self.scope[0])
        state=self.store.read(first['workflow_id'])
        events=self.store.history(first['workflow_id'])
        proposals=[
            self.proposal, {'changes':[]},
            {'changes':[{'type':'add_finding','text':'Claim','evidence_reference':'model'}]},
            {'changes':[{'type':'add_finding','text':'Missing reference'}]},
            {**self.proposal,'workflow_id':'seed'},
            {'changes':[{'type':'set_status','status':'completed'}]},
            {'changes':[{'type':'create','goal':'Other'}]},
            {'changes':[{'type':'add_question','text':'One'},{'type':'add_question','text':'Two'}]},
            *({'changes':[{'type':kind}]} for kind in ([],{},None,1)),
        ]
        for proposal in proposals:
            with self.subTest(proposal=proposal):
                for success in (True,False):
                    with self.assertRaisesRegex(StateError,'passive_continuity_rejects_proposal'):
                        self.store.end(*self.scope,success,proposal)
                with self.assertRaisesRegex(StateError,'passive_continuity_rejects_proposal'):
                    self.store.stage(*self.scope,proposal,terminal_success=True)
                self.assertEqual(self.turn_row(self.scope[0]),row)
                self.assertEqual(self.store.read(first['workflow_id']),state)
                self.assertEqual(self.store.history(first['workflow_id']),events)
        self.assertEqual(self.store.end(*self.scope,True,None)['outcome'],'recorded')

    def test_non_boolean_outcome_cannot_become_success(self):
        self.store.begin(*self.scope)
        row=self.turn_row(self.scope[0])
        for value in (None,0,1,'true',{},[]):
            with self.subTest(value=value):
                with self.assertRaisesRegex(StateError,'invalid_success'):
                    self.store.end(*self.scope,value,None)
                self.assertEqual(self.turn_row(self.scope[0]),row)

    def test_parallel_turn_outcomes_do_not_rebase_or_change_semantic_state(self):
        first=self.store.begin(*self.scope)
        second=('run-2',*self.scope[1:])
        self.store.begin(*second)
        state=self.store.read(first['workflow_id'])
        events=self.store.history(first['workflow_id'])
        one=self.store.end(*self.scope,True,None)
        two=self.store.end(*second,True,None)
        self.assertEqual(one['outcome'],'recorded')
        self.assertEqual(two['outcome'],'recorded')
        self.assertNotEqual(one['receipt']['operation_id'],two['receipt']['operation_id'])
        self.assertEqual(one['receipt']['revision'],two['receipt']['revision'])
        self.assertEqual(self.store.read(first['workflow_id']),state)
        self.assertEqual(self.store.history(first['workflow_id']),events)

    def test_legacy_pending_and_terminal_records_are_preserved_never_auto_applied(self):
        first=self.store.begin(*self.scope)
        state=self.store.read(first['workflow_id'])
        events=self.store.history(first['workflow_id'])
        rows={}
        for status in ('pending','staged','applied','gap','conflict','reviewed'):
            scope=(f'legacy-{status}',*self.scope[1:])
            rows[scope[0]]=self.legacy_turn(scope,status,self.legacy_proposal,
                reason='proposal_missing' if status=='gap' else None)
        reopened=Lifecycle(self.state,self.root)
        for _ in range(2):
            for run_id,row in rows.items():
                scope=(run_id,*self.scope[1:])
                reopened.begin(*scope)
                for success in (True,False):
                    result=reopened.end(*scope,success,None)
                    self.assertEqual(result['outcome'],'legacy_preserved')
                    self.assertEqual(result['changed'],'nothing')
                    self.assertNotIn('receipt',result)
                    self.assertEqual(self.turn_row(run_id),row)
        later=reopened.begin('after-restart',*self.scope[1:])
        self.assertEqual(later['state'],first['state'])
        self.assertEqual(later['revision'],first['revision'])
        self.assertEqual(self.store.read(first['workflow_id']),state)
        self.assertEqual(self.store.history(first['workflow_id']),events)
        history=reopened.read_binding(*self.scope[1:3])
        self.assertTrue(history['turns_complete'])
        for run_id in rows:
            turn=next(t for t in history['recent_turns'] if t['run_id']==run_id)
            self.assertEqual(turn['status'],run_id.removeprefix('legacy-'))
        # Preservation is not dependent on an old row already having a status
        # from the legacy terminal list.
        unfinished=('legacy-started',*self.scope[1:])
        row=self.legacy_turn(unfinished,'started',self.legacy_proposal)
        self.assertEqual(reopened.end(*unfinished,True,None)['outcome'],'legacy_preserved')
        self.assertEqual(self.turn_row(unfinished[0]),row)

    def test_legacy_event_and_receipt_remain_explicit_read_only_history(self):
        first=self.store.begin(*self.scope)
        # Existing StateStore API constructs historical content in the fixture;
        # lifecycle callbacks themselves must never invoke semantic apply.
        change={'type':'add_finding','text':'Historical claim','evidence_reference':'legacy-record'}
        legacy=self.store.apply(first['workflow_id'],first['revision'],'legacy-operation',
            change,Source('agent',self.scope[0],None))['receipt']
        self.legacy_turn(self.scope,'applied',change,legacy)
        with self.store._db(write=True) as db:
            db.execute('UPDATE turns SET operation_id=? WHERE run_id=?',
                       (legacy['operation_id'],self.scope[0]))
        state=self.store.read(first['workflow_id'])
        events=self.store.history(first['workflow_id'])
        row=self.turn_row(self.scope[0])
        result=Lifecycle(self.state,self.root).end(*self.scope,True,None)
        self.assertEqual(result['outcome'],'legacy_preserved')
        self.assertEqual(self.turn_row(self.scope[0]),row)
        before=self.store.path.read_bytes()
        history=self.store.read_binding(*self.scope[1:3])
        self.assertEqual(history['historical_state'],state['state'])
        self.assertEqual(history['historical_state']['findings'][-1]['status'],'proposed')
        self.assertEqual(history['recent_events'][0]['receipt'],legacy)
        self.assertEqual(history['recent_turns'][0]['receipt'],legacy)
        self.assertEqual(history['recent_turns'][0]['status'],'applied')
        self.assertEqual(history['changed'],'nothing')
        self.assertEqual(history['authority_effect'],'none')
        self.assertFalse(history['task_assignment'])
        self.assertEqual(self.store.path.read_bytes(),before)
        self.assertEqual(self.store.history(first['workflow_id']),events)
        for agent,key in (('another-agent',self.scope[2]),(self.scope[1],'other-session-key')):
            with self.assertRaisesRegex(StateError,'workflow_binding_not_found'):
                self.store.read_binding(agent,key)

    def test_gap_list_and_count_share_status_filter_and_exclude_current_turn(self):
        first=self.store.begin(*self.scope)
        self.store.end(*self.scope,True,None)
        excluded={'run-1','legacy-applied','legacy-reviewed'}
        for status in ('applied','reviewed'):
            self.legacy_turn((f'legacy-{status}',*self.scope[1:]),status)
        expected={}
        for status in ('started','pending','staged','gap','conflict'):
            run_id=f'legacy-{status}'
            reason='proposal_missing' if status=='gap' else None
            self.legacy_turn((run_id,*self.scope[1:]),status,reason=reason)
            expected[run_id]={'run_id':run_id,'status':status,'reason':reason}
        failed=('failed-turn',*self.scope[1:])
        self.store.begin(*failed);self.store.end(*failed,False,None)
        expected[failed[0]]={'run_id':failed[0],'status':'failed','reason':'run_failed'}
        self.store.begin('other-workflow','main','other-session-key','other-session')
        current=('current',*self.scope[1:])
        result=self.store.begin(*current)
        self.assertEqual(result['workflow_id'],first['workflow_id'])
        self.assertTrue(result['gaps_complete'])
        self.assertEqual(result['prior_gap_count'],len(expected))
        self.assertEqual({g['run_id']:g for g in result['prior_gaps']},expected)
        for index in range(4):
            self.store.begin(f'extra-{index}',*self.scope[1:])
        bounded=self.store.begin(*current)
        self.assertEqual(bounded['prior_gap_count'],len(expected)+4)
        self.assertEqual(len(bounded['prior_gaps']),8)
        self.assertFalse(bounded['gaps_complete'])
        self.assertTrue({g['run_id'] for g in bounded['prior_gaps']}.isdisjoint(
            excluded|{'current','other-workflow'}))
        self.assertTrue(all(g['status'] in {'started','pending','staged','gap','conflict','failed'}
                            for g in bounded['prior_gaps']))
        history=self.store.read_binding(*self.scope[1:3])
        self.assertEqual(len(history['recent_turns']),8)
        self.assertFalse(history['turns_complete'])

    def test_pending_legacy_row_with_already_applied_event_is_not_reapplied(self):
        first=self.store.begin(*self.scope)
        row=self.legacy_turn(self.scope,'pending',self.legacy_proposal)
        self.store.apply(first['workflow_id'],first['revision'],row[7],
                         self.legacy_proposal,Source('agent',self.scope[0],None))
        state=self.store.read(first['workflow_id'])
        events=self.store.history(first['workflow_id'])
        reopened=Lifecycle(self.state,self.root)
        later=reopened.begin('after-legacy-commit',*self.scope[1:])
        self.assertEqual(later['revision'],state['revision'])
        result=reopened.end(*self.scope,True,None)
        self.assertEqual(result['outcome'],'legacy_preserved')
        self.assertEqual(result['changed'],'nothing')
        self.assertNotIn('receipt',result)
        self.assertEqual(self.turn_row(self.scope[0]),row)
        self.assertEqual(self.store.read(first['workflow_id']),state)
        self.assertEqual(self.store.history(first['workflow_id']),events)

    def test_explicit_schema_migration_preserves_state_and_events(self):
        original=self.store.read('seed');history=self.store.history('seed')
        with closing(sqlite3.connect(self.store.path)) as db:
            for name in ('turns','bindings','observations'):db.execute('DROP TABLE '+name)
            db.execute('PRAGMA user_version=1');db.commit()
        with self.assertRaisesRegex(StateError,'unsupported_schema_version'):self.store.read('seed')
        self.store.migrate()
        self.assertEqual(self.store.read('seed'),original)
        self.assertEqual(self.store.history('seed'),history)
        self.assertEqual(self.store.migrate()['changed'],'nothing')

    def test_observation_does_not_change_workflow_and_older_cannot_replace_new(self):
        before=self.store.read('seed')
        with patch('safeautonomy_runtime.live_state._snapshot',return_value={'observed_at':'2026-09-27T12:00:00Z','tests':'not_run_by_status'}):
            self.store.observe('plugin','harness')
        with patch('safeautonomy_runtime.live_state._snapshot',return_value={'observed_at':'2026-09-27T11:00:00Z'}):
            result=self.store.observe('plugin','harness')
            self.assertEqual(result['changed'],'nothing')
            self.assertEqual(result['snapshot']['observed_at'],'2026-09-27T12:00:00Z')
        self.assertEqual(self.store.read('seed'),before)
        with self.store._db() as db:
            self.assertEqual(json.loads(db.execute('SELECT body FROM observations').fetchone()[0])['observed_at'],'2026-09-27T12:00:00Z')


