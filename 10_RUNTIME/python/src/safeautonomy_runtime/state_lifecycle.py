"""Host-bound durable turns. No transcript storage or inferred human decisions."""
from contextlib import closing
import hashlib
import json
import sqlite3
import uuid

from .state_store import (StateStore, SCHEMA_VERSION,
                          MAX_REQUEST_BYTES, _require, _identifier, _encoded, _now)


def create_lifecycle_tables(db):
    db.execute("CREATE TABLE bindings (agent_id TEXT, session_key TEXT, workflow_id TEXT NOT NULL, "
               "PRIMARY KEY(agent_id,session_key), FOREIGN KEY(workflow_id) REFERENCES workflows(id))")
    db.execute("CREATE TABLE turns (run_id TEXT PRIMARY KEY, agent_id TEXT NOT NULL, session_key TEXT NOT NULL, "
               "session_id TEXT NOT NULL, workflow_id TEXT NOT NULL, revision INTEGER NOT NULL, "
               "projection TEXT NOT NULL, operation_id TEXT NOT NULL UNIQUE, proposal TEXT, "
               "status TEXT NOT NULL, result TEXT, reason TEXT, updated_at TEXT NOT NULL, "
               "FOREIGN KEY(workflow_id) REFERENCES workflows(id))")
    db.execute("CREATE INDEX turns_workflow_status ON turns(workflow_id,status)")
    db.execute("CREATE TABLE observations (id INTEGER PRIMARY KEY CHECK(id=1), body TEXT NOT NULL)")


def _native(value):
    _require(type(value) is str and 0 < len(value.encode()) <= 512
             and not any(ord(c) < 32 for c in value), "invalid_host_identity")
    return value


class Lifecycle(StateStore):
    def migrate(self):
        self._check_file()
        with closing(sqlite3.connect(self.path, isolation_level=None, timeout=0.5)) as db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            _require(version in (1, SCHEMA_VERSION), "unsupported_schema_version")
            _require(db.execute("SELECT value FROM metadata WHERE key='workspace'").fetchone()
                     == (self.workspace,), "workspace_binding_mismatch")
            if version == 1:
                create_lifecycle_tables(db)
                db.execute(f"PRAGMA user_version={SCHEMA_VERSION}")
            db.commit()
        return self._ok("migrate", changed="schema_migrated" if version == 1 else "nothing")

    @staticmethod
    def _ok(operation, **values):
        return {"status": "ok", "operation": "continuity_" + operation,
                "authority_effect": "none", **values}

    def seed(self, workflow_id):
        _identifier(workflow_id)
        with self._db(write=True) as db:
            _require(db.execute("SELECT 1 FROM workflows WHERE id=?", (workflow_id,)).fetchone() is not None,
                     "workflow_not_found")
            previous = db.execute("SELECT value FROM metadata WHERE key='seed_workflow'").fetchone()
            _require(previous is None or previous[0] == workflow_id, "seed_already_configured")
            db.execute("INSERT OR IGNORE INTO metadata VALUES ('seed_workflow',?)", (workflow_id,))
        return self._ok("seed", changed="seed_configured" if previous is None else "nothing")

    def _turn(self, db, run_id, agent_id, session_key, session_id):
        _identifier(run_id)
        for v in (agent_id, session_key, session_id): _native(v)
        row = db.execute("SELECT workflow_id,revision,projection,operation_id,proposal,status,result,reason "
                         "FROM turns WHERE run_id=? AND agent_id=? AND session_key=? AND session_id=?",
                         (run_id, agent_id, session_key, session_id)).fetchone()
        _require(row is not None, "turn_binding_mismatch")
        return row

    def begin(self, run_id, agent_id, session_key, session_id):
        _identifier(run_id)
        for v in (agent_id, session_key, session_id): _native(v)
        # Legacy proposals remain durable history; beginning a turn never applies them.
        with self._db(write=True) as db:
            exists = db.execute("SELECT 1 FROM turns WHERE run_id=?", (run_id,)).fetchone()
            if exists:
                row = self._turn(db, run_id, agent_id, session_key, session_id)
            else:
                binding = db.execute("SELECT workflow_id FROM bindings WHERE agent_id=? AND session_key=?",
                                     (agent_id,session_key)).fetchone()
                if not binding:
                    seed = db.execute("SELECT w.id,w.state FROM workflows w JOIN metadata m "
                                      "ON w.id=m.value WHERE m.key='seed_workflow'").fetchone()
                    _require(seed is not None, "seed_missing")
                    workflow_id, event_id = "workflow-" + uuid.uuid4().hex, "event-" + uuid.uuid4().hex
                    timestamp = _now()
                    origin = {"actor": "runtime", "run_id": run_id, "message_id": None,
                              "source_kind": "binding_initialization"}
                    request = {"change": {"type": "initialize_from_seed", "seed_workflow": seed[0]},
                               "source": origin, "workflow_id": workflow_id, "expected_revision": 0}
                    request_json = _encoded(request, MAX_REQUEST_BYTES)
                    receipt = {"workflow_id":workflow_id,"operation_id":"bind-"+uuid.uuid4().hex,
                               "event_id":event_id,"revision":1,"updated_at":timestamp,"source":origin,
                               "change_type":"initialize_from_seed","authority_effect":"none"}
                    db.execute("INSERT INTO workflows VALUES (?,?,?,?)", (workflow_id,1,seed[1],timestamp))
                    db.execute("INSERT INTO events VALUES (?,?,?,?,?,?,?)", (event_id,workflow_id,1,
                               receipt['operation_id'],hashlib.sha256(request_json.encode()).hexdigest(),
                               request_json,json.dumps(receipt)))
                    db.execute("INSERT INTO bindings VALUES (?,?,?)", (agent_id,session_key,workflow_id))
                else:
                    workflow_id = binding[0]
                revision, projection = db.execute("SELECT revision,state FROM workflows WHERE id=?",
                                                 (workflow_id,)).fetchone()
                db.execute("INSERT INTO turns VALUES (?,?,?,?,?,?,?,?,NULL,'started',NULL,NULL,?)",
                           (run_id,agent_id,session_key,session_id,workflow_id,revision,projection,
                            "operation-"+uuid.uuid4().hex,_now()))
                row = self._turn(db,run_id,agent_id,session_key,session_id)
            gaps = db.execute("SELECT run_id,status,reason FROM turns WHERE workflow_id=? "
                              "AND run_id<>? AND status NOT IN ('applied','reviewed','observed') ORDER BY updated_at DESC LIMIT 8",
                              (row[0],run_id)).fetchall()
            gap_count=db.execute("SELECT COUNT(*) FROM turns WHERE workflow_id=? AND run_id<>? "
                                 "AND status NOT IN ('applied','reviewed','observed')",(row[0],run_id)).fetchone()[0]
        return self._ok("begin", changed="turn_recorded" if not exists else "nothing",
                        workflow_id=row[0], revision=row[1], state=json.loads(row[2]), run_id=run_id,
                        session_id=session_id, turn_status=row[5], prior_gap_count=gap_count,
                        gaps_complete=gap_count<=8, prior_gaps=[dict(zip(('run_id','status','reason'),v)) for v in gaps])

    def read_binding(self, agent_id, session_key):
        for value in (agent_id, session_key): _native(value)
        with self._db() as db:
            row = db.execute("SELECT workflow_id FROM bindings WHERE agent_id=? AND session_key=?",
                             (agent_id, session_key)).fetchone()
            _require(row is not None, "workflow_binding_not_found")
            revision, raw, timestamp = db.execute("SELECT revision,state,updated_at FROM workflows WHERE id=?", row).fetchone()
            events = db.execute("SELECT request,receipt FROM events WHERE workflow_id=? ORDER BY revision DESC LIMIT 3", row).fetchall()
            turns = db.execute(
                "SELECT run_id,session_id,operation_id,status,reason,result,updated_at FROM turns "
                "WHERE workflow_id=? AND agent_id=? AND session_key=? ORDER BY updated_at DESC LIMIT 8",
                (row[0],agent_id,session_key)).fetchall()
            turn_count = db.execute(
                "SELECT COUNT(*) FROM turns WHERE workflow_id=? AND agent_id=? AND session_key=?",
                (row[0],agent_id,session_key)).fetchone()[0]
        return self._ok("read-binding", changed="nothing", workflow_id=row[0], revision=revision,
            updated_at=timestamp, historical_state=json.loads(raw),
            recent_events=[{"request":json.loads(a), "receipt":json.loads(b)} for a,b in events],
            history_complete=revision<=3, task_assignment=False,
            recent_turns=[dict(run_id=r[0], session_id=r[1], operation_id=r[2],
                               status=r[3], reason=r[4], receipt=json.loads(r[5]) if r[5] else None,
                               updated_at=r[6]) for r in turns],
            turns_complete=turn_count<=8,
            interpretation="Historical context only. Legacy scalar fields lack per-field provenance. Agent statements are proposals, not user decisions, verified facts or active tasks.")

    def stage(self, run_id, agent_id, session_key, session_id, proposal, *, terminal_success=False):
        # Keep the legacy entry point explicit, but do not accept new model proposals.
        with self._db() as db:
            self._turn(db, run_id, agent_id, session_key, session_id)
        _require(False, "passive_continuity_rejects_proposal")

    def end(self, run_id, agent_id, session_key, session_id, success, proposal):
        _require(type(success) is bool, "invalid_success")
        with self._db() as db:
            self._turn(db, run_id, agent_id, session_key, session_id)
        _require(proposal is None, "passive_continuity_rejects_proposal")
        result = self.finish(run_id, agent_id, session_key, session_id, success=success)
        return {**result, "operation": "continuity_end", "run_id": run_id, "session_id": session_id}

    def finish(self, run_id, agent_id, session_key, session_id, *, success, recovering=False):
        _require(type(success) is bool, "invalid_success")
        # Receipt and terminal status commit together. A lost response is recovered
        # by replaying the same host callback, never by inventing a successful run.
        with self._db(write=True) as db:
            row = self._turn(db, run_id, agent_id, session_key, session_id)
            if row[5] in ("observed", "failed"):
                receipt = json.loads(row[6])
                _require(receipt["success"] is success, "turn_outcome_conflict")
                return self._ok("finish", changed="nothing", outcome="replayed", receipt=receipt)
            if row[4] is not None or row[5] in ("pending", "staged", "applied", "gap", "conflict", "reviewed"):
                return self._ok("finish", changed="nothing", outcome="legacy_preserved",
                                turn_status=row[5], reason=row[7])
            _require(row[5] == "started" and not recovering, "turn_not_open")
            timestamp = _now()
            receipt = {
                "workflow_id": row[0], "operation_id": row[3], "revision": row[1],
                "agent_id": agent_id, "session_key": session_key, "session_id": session_id,
                "source": {"actor": "runtime", "run_id": run_id, "message_id": None,
                           "source_kind": "host_turn_outcome"},
                "change_type": "observe_turn", "success": success, "updated_at": timestamp,
                "authority_effect": "none",
            }
            # Workflow state/revision and all legacy proposal/event content stay intact.
            db.execute("UPDATE turns SET status=?,result=?,reason=?,updated_at=? WHERE run_id=?",
                       ("observed" if success else "failed", json.dumps(receipt),
                        None if success else "run_failed", timestamp, run_id))
        return self._ok("finish", changed="turn_outcome_recorded", outcome="recorded", receipt=receipt)

    def observe(self, plugin_root, harness_root=None):
        from .live_state import _snapshot
        snapshot=_snapshot(self.workspace,plugin_root,harness_root)
        raw=_encoded(snapshot,65536)
        changed='observation_recorded'
        with self._db(write=True) as db:
            # A slow older observation must not replace a newer completed observation.
            old=db.execute("SELECT body FROM observations WHERE id=1").fetchone()
            if not old or json.loads(old[0])['observed_at']<=snapshot['observed_at']:
                db.execute("INSERT OR REPLACE INTO observations VALUES (1,?)",(raw,))
            else:
                snapshot=json.loads(old[0]);changed='nothing'
        return self._ok('observe',changed=changed,snapshot=snapshot,persisted=True)
