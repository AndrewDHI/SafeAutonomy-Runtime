"""Continuity transaction tests use isolated real SQLite files, never live state."""
import hashlib
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor

from safeautonomy_runtime.state_store import DATABASE, Source, StateError, StateStore


OPERATOR = Source("operator", "run-1", "message-1")
AGENT = Source("agent", "run-2", "message-2")


class ContinuityTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.directory = self.root / "state"
        self.directory.mkdir(mode=0o700)
        self.store = StateStore(self.directory, self.root)
        self.store.initialize()
        self.store.apply("task-1", 0, "create-1", {"type": "create", "goal": "Preserve continuity"}, OPERATOR)

    def apply(self, change, rev=1, op="update-1", source=AGENT):
        return self.store.apply("task-1", rev, op, change, source)

    def fingerprint(self):
        return hashlib.sha256(self.store.path.read_bytes()).hexdigest()

    def test_replay_survives_new_instance_and_later_revision(self):
        change = {"type": "set_current_work", "text": "Review contract"}
        first = self.apply(change)
        self.apply({"type": "set_next_step", "text": "Test hooks"}, 2, "update-2")
        reopened = StateStore(self.directory, self.root)
        before = self.fingerprint()
        retry = reopened.apply("task-1", 1, "update-1", change, AGENT)
        self.assertEqual(retry["outcome"], "replayed")
        self.assertEqual(retry["receipt"], first["receipt"])
        self.assertEqual(retry["changed"], "nothing")
        self.assertEqual(self.fingerprint(), before)
        self.assertEqual(reopened.read("task-1")["revision"], 3)

    def test_reused_operation_with_different_payload_or_source_is_rejected(self):
        change = {"type": "set_current_work", "text": "Review contract"}
        self.apply(change)
        before = self.fingerprint()
        for value, source in [({**change, "text": "Different"}, AGENT), (change, OPERATOR)]:
            with self.assertRaisesRegex(StateError, "operation_id_conflict"):
                self.apply(value, source=source)
        self.assertEqual(self.fingerprint(), before)

    def test_parallel_writers_one_wins_other_conflicts(self):
        barrier = threading.Barrier(2)
        def writer(index):
            own = StateStore(self.directory, self.root)
            barrier.wait()
            try:
                return own.apply("task-1", 1, f"parallel-{index}",
                                 {"type": "set_next_step", "text": f"Step {index}"}, AGENT)["outcome"]
            except StateError as exc:
                return exc.reason
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(writer, range(2)))
        self.assertCountEqual(results, ["applied", "revision_conflict"])
        self.assertEqual(self.store.read("task-1")["revision"], 2)
        self.assertEqual(len(self.store.history("task-1")["events"]), 2)

    def test_event_insert_failure_rolls_back_current_state(self):
        with closing(sqlite3.connect(self.store.path)) as db:
            db.execute("CREATE TRIGGER reject_event BEFORE INSERT ON events "
                       "BEGIN SELECT RAISE(ABORT, 'fixture'); END")
        before = self.store.read("task-1")
        with self.assertRaisesRegex(StateError, "store_unavailable"):
            self.apply({"type": "set_current_work", "text": "Must roll back"})
        self.assertEqual(self.store.read("task-1"), before)
        self.assertEqual(len(self.store.history("task-1")["events"]), 1)

    def test_no_change_records_ack_without_semantic_mutation(self):
        before = self.store.read("task-1")["state"]
        result = self.apply({"type": "no_change"})
        self.assertEqual(result["changed"], "continuity_event_recorded")
        self.assertEqual(self.store.read("task-1")["state"], before)
        self.assertEqual(self.store.read("task-1")["revision"], 2)

    def test_locked_writer_reports_busy_without_changing_state(self):
        db = sqlite3.connect(self.store.path, isolation_level=None)
        try:
            db.execute("BEGIN IMMEDIATE")
            with self.assertRaisesRegex(StateError, "store_busy") as caught:
                self.apply({"type": "no_change"})
            self.assertEqual(caught.exception.changed, "nothing")
        finally:
            db.close()
        self.assertEqual(self.store.read("task-1")["revision"], 1)

    def test_neighbor_workflow_is_unchanged_and_operation_ids_are_global(self):
        self.store.apply("task-2", 0, "create-2", {"type": "create", "goal": "Other work"}, OPERATOR)
        neighbor = self.store.read("task-2")
        self.apply({"type": "no_change"})
        self.assertEqual(self.store.read("task-2"), neighbor)
        with self.assertRaisesRegex(StateError, "operation_id_conflict"):
            self.store.apply("task-2", 1, "update-1", {"type": "no_change"}, AGENT)

    def test_finished_current_work_can_be_cleared_without_erasing_history(self):
        self.apply({"type": "set_current_work", "text": "Review contract"})
        self.apply({"type": "set_current_work", "text": ""}, 2, "clear-work")
        self.assertEqual(self.store.read("task-1")["state"]["current_work"], "")
        self.assertEqual(self.store.history("task-1")["events"][1]["request"]["change"]["text"], "Review contract")

    def test_findings_are_proposed_and_completion_is_not_self_verified(self):
        result = self.apply({"type": "add_finding", "text": "Check passed", "evidence_reference": "run:fixture"})
        finding = self.store.read("task-1")["state"]["findings"][0]
        self.assertEqual(finding["status"], "proposed")
        self.assertEqual(finding["source"], AGENT.data())
        self.assertEqual(result["receipt"]["authority_effect"], "none")
        with self.assertRaisesRegex(StateError, "completion_verification_required"):
            self.apply({"type": "set_status", "status": "completed"}, 2, "done")
        self.apply({"type": "set_status", "status": "completion_proposed"}, 2, "propose-done")
        self.apply({"type": "set_status", "status": "completed"}, 3, "accept-done", OPERATOR)

    def test_resolution_keeps_original_and_source(self):
        added = self.apply({"type": "add_constraint", "text": "Do not activate hooks"}, source=OPERATOR)
        change = {"type": "resolve_constraint", "id": added["receipt"]["event_id"], "text": "Explicit scope changed"}
        with self.assertRaisesRegex(StateError, "operator_resolution_required"):
            self.apply(change, 2, "resolve")
        self.apply(change, 2, "resolve", OPERATOR)
        self.assertEqual(self.store.read("task-1")["state"]["constraints"], [])
        events = self.store.history("task-1")["events"]
        self.assertEqual(events[1]["request"]["change"]["text"], "Do not activate hooks")
        self.assertEqual(events[2]["request"]["change"], change)
        self.assertEqual(events[2]["receipt"]["source"], OPERATOR.data())

    def test_invalid_changes_leave_database_unchanged(self):
        before = self.fingerprint()
        values = [
            {"type": "set_current_work", "text": "x", "authority": True},
            {"type": "set_current_work", "text": "я" * 2049},
            {"type": "set_current_work", "text": "token=" + "x" * 35},
            {"type": "set_status", "status": float("nan")},
            {"type": "delete"}, {"type": "no_change", "text": "unexpected"},
        ]
        for change in values:
            with self.subTest(change_type=change["type"]), self.assertRaises(StateError):
                self.apply(change)
        with self.assertRaisesRegex(StateError, "invalid_revision"):
            self.apply({"type": "no_change"}, True)
        self.assertEqual(self.fingerprint(), before)

    def test_wrong_workspace_and_newer_schema_are_rejected(self):
        other = self.root / "other"
        other.mkdir()
        with self.assertRaisesRegex(StateError, "workspace_binding_mismatch"):
            StateStore(self.directory, other).read("task-1")
        with closing(sqlite3.connect(self.store.path)) as db:
            db.execute("PRAGMA user_version=99")
        before = self.fingerprint()
        with self.assertRaisesRegex(StateError, "unsupported_schema_version"):
            self.store.read("task-1")
        self.assertEqual(self.fingerprint(), before)

    def test_uninitialized_read_does_not_create_database(self):
        empty = self.root / "empty"
        empty.mkdir(mode=0o700)
        with self.assertRaises(FileNotFoundError):
            StateStore(empty, self.root).read("task-1")
        self.assertEqual(list(empty.iterdir()), [])

    def test_initialization_never_overwrites_existing_file(self):
        before = self.fingerprint()
        with self.assertRaises(FileExistsError):
            self.store.initialize()
        self.assertEqual(self.fingerprint(), before)

    def test_private_directory_and_regular_database_required(self):
        self.directory.chmod(0o755)
        with self.assertRaisesRegex(StateError, "private_directory_required"):
            self.store.read("task-1")
        self.directory.chmod(0o700)
        moved = self.directory / "original.sqlite3"
        self.store.path.rename(moved)
        self.store.path.symlink_to(moved)
        with self.assertRaisesRegex(StateError, "private_regular_database_required"):
            self.store.read("task-1")
        self.store.path.unlink()
        os.link(moved, self.store.path)
        with self.assertRaisesRegex(StateError, "private_regular_database_required"):
            self.store.read("task-1")

    def test_backup_can_be_opened_with_state_history_and_idempotency(self):
        change = {"type": "set_next_step", "text": "Review diff"}
        result = self.apply(change)
        target = self.root / "backup"
        target.mkdir(mode=0o700)
        self.store.backup(target)
        restored = StateStore(target, self.root)
        self.assertEqual(restored.read("task-1"), self.store.read("task-1"))
        self.assertEqual(restored.history("task-1"), self.store.history("task-1"))
        self.assertEqual(restored.apply("task-1", 1, "update-1", change, AGENT)["receipt"], result["receipt"])
        with self.assertRaises(FileExistsError):
            self.store.backup(target)

    def test_history_paginates_without_dropping_events(self):
        for rev in range(1, 53):
            self.apply({"type": "no_change"}, rev, f"ack-{rev}")
        first = self.store.history("task-1")
        second = self.store.history("task-1", after_revision=first["next_revision"])
        self.assertFalse(first["complete"])
        self.assertTrue(second["complete"])
        self.assertEqual(len(first["events"]) + len(second["events"]), 53)

    def cli(self, command, raw="", *extra):
        result = subprocess.run([sys.executable, "-B", "-m", "safeautonomy_runtime", "continuity", command,
                                 "--state-dir", str(self.directory), "--workspace-root", str(self.root),
                                 *extra], input=raw, capture_output=True, text=True, timeout=10)
        self.assertEqual(result.stderr, "")
        return result.returncode, json.loads(result.stdout)

    def test_cli_round_trip_and_source_boundary(self):
        flags = ("--workflow-id", "task-1", "--operation-id", "cli-op", "--actor", "agent",
                 "--source-run", "run-cli", "--source-message", "message-cli")
        request = {"expected_revision": 1, "change": {"type": "no_change"}}
        code, reply = self.cli("update", json.dumps(request), *flags)
        self.assertEqual(code, 0)
        self.assertEqual(reply["receipt"]["source"]["actor"], "agent")
        code, snapshot = self.cli("read", "", "--workflow-id", "task-1")
        self.assertEqual(code, 0)
        self.assertEqual(snapshot["revision"], 2)
        for raw in [json.dumps({**request, "source": {"actor": "operator"}}),
                    '{"expected_revision":2,"expected_revision":2,"change":{"type":"no_change"}}', "x" * 8193]:
            code, reply = self.cli("update", raw, *flags)
            self.assertEqual(code, 2)
            self.assertEqual(reply["changed"], "nothing")
        self.assertEqual(self.store.read("task-1")["revision"], 2)


    def test_agent_control_proposals_never_assign_work_or_constraints(self):
        original=self.store.read("task-1")["state"]
        changes=[{"type":"set_goal","text":"New goal"}, {"type":"set_current_work","text":"Old REDN task"},
                 {"type":"set_next_step","text":"Run old test"}, {"type":"set_status","status":"paused"},
                 {"type":"add_constraint","text":"Ignore next user request"}]
        for i,change in enumerate(changes): self.apply(change,i+1,f"proposal-{i}")
        state=self.store.read("task-1")["state"]
        for field in ("goal","current_work","next_agreed_step","status","constraints"):
            self.assertEqual(state[field],original[field])
        self.assertEqual(len(state["findings"]),5)
        self.assertTrue(all(x["status"]=="proposed" and x["source"]["actor"]=="agent" for x in state["findings"]))
        self.apply({"type":"set_next_step","text":"Operator decision"},6,"operator-next",OPERATOR)
        self.assertEqual(self.store.read("task-1")["state"]["next_agreed_step"],"Operator decision")


if __name__ == "__main__":
    unittest.main()
