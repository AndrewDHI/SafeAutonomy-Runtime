"""Isolated continuity store. No hooks, transcript ingestion or execution authority.

The operator owns the directory and workspace binding. Source is host-supplied;
it records provenance, not semantic verification. This is not an OS sandbox.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import uuid

from .canonical_io import ContextDenied, canonical_json, reject_secret_like

SCHEMA_VERSION = 2
DATABASE = "continuity.sqlite3"
MAX_REQUEST_BYTES = 8192
MAX_STATE_BYTES = 16384
MAX_ITEMS = 24
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")


class StateError(Exception):
    def __init__(self, reason: str, *, changed: str = "nothing"):
        super().__init__(reason)
        self.reason, self.changed = reason, changed


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise StateError(reason)


def _identifier(value: object) -> str:
    _require(isinstance(value, str) and ID.fullmatch(value) is not None, "invalid_identifier")
    return value


def _text(value: object, *, allow_empty: bool = False) -> str:
    _require(isinstance(value, str) and (allow_empty or bool(value.strip())), "invalid_text")
    _require(len(value.encode("utf-8")) <= 2048 and "\x00" not in value, "text_bound")
    return value


def _encoded(value: object, limit: int) -> str:
    try:
        raw = json.dumps(value, ensure_ascii=False, sort_keys=True,
                         separators=(",", ":"), allow_nan=False).encode("utf-8")
        _require(len(raw) <= limit, "payload_bound")
        reject_secret_like(raw)
        # Also scan text fields individually: escaped JSON newlines must not
        # hide the canonical scanner's line-oriented credential patterns.
        def scan(item):
            if isinstance(item, str):
                reject_secret_like(item.encode("utf-8"))
            elif isinstance(item, dict):
                for k, v in item.items():
                    scan(k); scan(v)
            elif isinstance(item, list):
                for v in item:
                    scan(v)
        scan(value)
        return raw.decode("utf-8")
    except (ValueError, TypeError, UnicodeError, ContextDenied, RecursionError) as exc:
        raise StateError("invalid_or_sensitive_payload") from exc


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


@dataclass(frozen=True)
class Source:
    actor: str
    run_id: str
    message_id: str | None
    source_kind: str | None = None

    def data(self) -> dict:
        _require(self.actor in {"operator", "agent"}, "invalid_source_actor")
        if self.source_kind == "operator_record":
            _require(self.actor == "operator", "operator_source_required")
            return {"actor": self.actor, "run_id": _identifier(self.run_id), "message_id": None,
                    "source_kind": "operator_record", "record_reference": _text(self.message_id)}
        _require(self.source_kind is None, "invalid_source_kind")
        if self.message_id is None:
            _require(self.actor == "agent", "message_source_required")
            return {"actor": self.actor, "run_id": _identifier(self.run_id),
                    "message_id": None, "source_kind": "agent_run"}
        return {"actor": self.actor, "run_id": _identifier(self.run_id),
                "message_id": _identifier(self.message_id)}


def _private_directory(value: str | Path) -> Path:
    path = Path(value)
    _require(path.is_absolute() and path == path.resolve(strict=True), "noncanonical_directory")
    info = path.stat()
    _require(stat.S_ISDIR(info.st_mode) and info.st_uid == os.getuid()
             and stat.S_IMODE(info.st_mode) & 0o077 == 0, "private_directory_required")
    return path


class StateStore:
    def __init__(self, state_dir: str | Path, workspace_root: str | Path):
        self.directory = _private_directory(state_dir)
        root = Path(workspace_root)
        _require(root.is_absolute() and root.is_dir()
                 and root == root.resolve(strict=True), "invalid_workspace_binding")
        self.workspace = str(root)
        self.path = self.directory / DATABASE

    def initialize(self) -> dict:
        """Explicit, exclusive creation; ordinary reads/updates never create a DB."""
        fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
        os.close(fd)
        try:
            with closing(sqlite3.connect(self.path, isolation_level=None)) as db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
                db.execute("INSERT INTO metadata VALUES ('workspace', ?)", (self.workspace,))
                db.execute("CREATE TABLE workflows (id TEXT PRIMARY KEY, revision INTEGER NOT NULL, "
                           "state TEXT NOT NULL, updated_at TEXT NOT NULL)")
                db.execute("CREATE TABLE events (event_id TEXT PRIMARY KEY, workflow_id TEXT NOT NULL, "
                           "revision INTEGER NOT NULL, operation_id TEXT NOT NULL UNIQUE, "
                           "request_hash TEXT NOT NULL, request TEXT NOT NULL, receipt TEXT NOT NULL, "
                           "UNIQUE(workflow_id, revision), "
                           "FOREIGN KEY(workflow_id) REFERENCES workflows(id))")
                db.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
                from .state_lifecycle import create_lifecycle_tables
                create_lifecycle_tables(db)
                db.commit()
        except Exception:
            # Preserve a failed initialization for diagnosis; never replace it
            # with an empty 'successful' database on a subsequent invocation.
            raise StateError("initialization_incomplete", changed="unknown")
        return {"status": "ok", "operation": "continuity_init", "changed": "store_created",
                "schema_version": SCHEMA_VERSION, "authority_effect": "none"}

    def _check_file(self) -> None:
        _private_directory(self.directory)
        info = self.path.lstat()
        _require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1
                 and info.st_uid == os.getuid() and stat.S_IMODE(info.st_mode) & 0o077 == 0,
                 "private_regular_database_required")

    @contextmanager
    def _db(self, *, write: bool = False):
        self._check_file()
        db = None
        commit_attempted = False
        try:
            db = sqlite3.connect(self.path.as_uri() + ("?mode=rw" if write else "?mode=ro"),
                                 uri=True, timeout=0.5, isolation_level=None)
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            _require(db.execute("PRAGMA user_version").fetchone()[0] == SCHEMA_VERSION,
                     "unsupported_schema_version")
            binding = db.execute("SELECT value FROM metadata WHERE key='workspace'").fetchone()
            _require(binding == (self.workspace,), "workspace_binding_mismatch")
            yield db
            if write:
                commit_attempted = True
                db.commit()
        except sqlite3.Error as exc:
            code = getattr(exc, "sqlite_errorcode", 0) & 0xff
            reason = "store_busy" if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED) else "store_unavailable"
            raise StateError(reason, changed="unknown" if commit_attempted else "nothing") from exc
        finally:
            if db is not None:
                db.close()  # Rolls back an unfinished transaction, including reads.

    def read(self, workflow_id: str) -> dict:
        _identifier(workflow_id)
        with self._db() as db:
            row = db.execute("SELECT revision, state, updated_at FROM workflows WHERE id=?",
                             (workflow_id,)).fetchone()
            _require(row is not None, "workflow_not_found")
            event = db.execute("SELECT receipt FROM events WHERE workflow_id=? AND revision=?",
                               (workflow_id, row[0])).fetchone()
            _require(event is not None, "inconsistent_store")
            receipt = json.loads(event[0])
            return {"status": "ok", "operation": "continuity_read", "workflow_id": workflow_id,
                    "schema_version": SCHEMA_VERSION, "revision": row[0], "state": json.loads(row[1]),
                    "updated_at": row[2], "source": receipt["source"], "last_event_id": receipt["event_id"],
                    "authority_effect": "none", "changed": "nothing", "complete": True}

    def history(self, workflow_id: str, *, after_revision: int = 0) -> dict:
        _identifier(workflow_id)
        _require(type(after_revision) is int and after_revision >= 0, "invalid_revision")
        with self._db() as db:
            _require(db.execute("SELECT 1 FROM workflows WHERE id=?", (workflow_id,)).fetchone() is not None,
                     "workflow_not_found")
            rows = db.execute("SELECT request, receipt FROM events WHERE workflow_id=? AND revision>? "
                              "ORDER BY revision LIMIT 51", (workflow_id, after_revision)).fetchall()
            entries = [{"request": json.loads(a), "receipt": json.loads(b)} for a, b in rows[:50]]
            return {"status": "ok", "operation": "continuity_history", "events": entries,
                    "complete": len(rows) <= 50,
                    "next_revision": entries[-1]["receipt"]["revision"] if entries else after_revision,
                    "authority_effect": "none", "changed": "nothing"}

    def apply(self, workflow_id: str, expected_revision: int, operation_id: str,
              change: dict, source: Source) -> dict:
        _identifier(workflow_id); _identifier(operation_id)
        _require(type(expected_revision) is int and 0 <= expected_revision < 2**53 - 1, "invalid_revision")
        _require(type(change) is dict and isinstance(change.get("type"), str), "invalid_change")
        origin = source.data()
        request = {"workflow_id": workflow_id, "expected_revision": expected_revision,
                   "change": change, "source": origin}
        serialized = _encoded(request, MAX_REQUEST_BYTES)
        request_hash = hashlib.sha256(serialized.encode()).hexdigest()
        with self._db(write=True) as db:
            old = db.execute("SELECT request_hash, request, receipt FROM events WHERE operation_id=?",
                             (operation_id,)).fetchone()
            if old:
                _require(old[0] == request_hash and old[1] == serialized, "operation_id_conflict")
                return {"status": "ok", "operation": "continuity_update", "outcome": "replayed",
                        "receipt": json.loads(old[2]), "changed": "nothing", "authority_effect": "none"}
            row = db.execute("SELECT revision, state FROM workflows WHERE id=?", (workflow_id,)).fetchone()
            revision = row[0] if row else 0
            _require(expected_revision == revision, "revision_conflict")
            event_id = "event-" + uuid.uuid4().hex
            state = self._change(json.loads(row[1]) if row else None, change, origin, event_id)
            state_json = _encoded(state, MAX_STATE_BYTES)
            timestamp = _now()
            receipt = {"workflow_id": workflow_id, "operation_id": operation_id, "event_id": event_id,
                       "revision": revision + 1, "updated_at": timestamp, "source": origin,
                       "change_type": change["type"], "authority_effect": "none"}
            if row:
                db.execute("UPDATE workflows SET revision=?, state=?, updated_at=? WHERE id=?",
                           (revision + 1, state_json, timestamp, workflow_id))
            else:
                db.execute("INSERT INTO workflows VALUES (?, ?, ?, ?)",
                           (workflow_id, revision + 1, state_json, timestamp))
            db.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?, ?)",
                       (event_id, workflow_id, revision + 1, operation_id, request_hash,
                        serialized, canonical_json(receipt).decode()))
            return {"status": "ok", "operation": "continuity_update", "outcome": "applied",
                    "receipt": receipt, "changed": "continuity_event_recorded" if change["type"] == "no_change"
                    else "workflow_state_updated", "authority_effect": "none"}

    @staticmethod
    def _change(state: dict | None, change: dict, origin: dict, event_id: str) -> dict:
        kind = change["type"]
        if kind == "batch":
            _require(set(change) == {"type", "changes"} and isinstance(change["changes"], list)
                     and 1 <= len(change["changes"]) <= 8, "invalid_batch")
            for index, item in enumerate(change["changes"]):
                _require(type(item) is dict and isinstance(item.get("type"), str)
                         and item["type"] not in {"batch", "create", "no_change"}, "invalid_batch_item")
                state = StateStore._change(state, item, origin, f"{event_id}-{index}")
            return state
        shapes = {"create": {"goal"}, "set_goal": {"text"}, "set_current_work": {"text"},
                  "set_next_step": {"text"}, "add_constraint": {"text"}, "add_question": {"text"},
                  "add_finding": {"text", "evidence_reference"},
                  "resolve_question": {"id", "text"}, "resolve_constraint": {"id", "text"},
                  "set_status": {"status"}, "no_change": set()}
        _require(kind in shapes and set(change) == shapes[kind] | {"type"}, "invalid_change_shape")
        if kind == "create":
            _require(state is None and origin["actor"] == "operator", "operator_create_required")
            return {"goal": _text(change["goal"]), "current_work": "", "next_agreed_step": "",
                    "status": "active", "constraints": [], "open_questions": [], "findings": []}
        _require(state is not None, "workflow_not_found")
        # Agent-authored control fields are proposals, never task assignment.
        # Keep the original request/source in the immutable event for replay.
        if origin["actor"] == "agent" and kind in {
                "set_goal", "set_current_work", "set_next_step", "set_status", "add_constraint"}:
            if kind == "set_status":
                _require(change["status"] in ("active", "paused", "completion_proposed", "completed"), "invalid_status")
                _require(change["status"] != "completed", "completion_verification_required")
                text = change["status"]
            else:
                text = _text(change["text"], allow_empty=kind in {"set_current_work", "set_next_step"})
            _require(len(state["findings"]) < MAX_ITEMS, "collection_bound")
            state["findings"].append({"id": event_id, "text": text, "source": origin,
                "status": "proposed", "evidence_reference": "model_proposal:" + kind})
            return state
        if kind in {"set_goal", "set_current_work", "set_next_step"}:
            field = {"set_goal": "goal", "set_current_work": "current_work", "set_next_step": "next_agreed_step"}[kind]
            state[field] = _text(change["text"], allow_empty=field != "goal")
        elif kind in {"add_constraint", "add_question", "add_finding"}:
            field = {"add_constraint": "constraints", "add_question": "open_questions", "add_finding": "findings"}[kind]
            _require(len(state[field]) < MAX_ITEMS, "collection_bound")
            item = {"id": event_id, "text": _text(change["text"]), "source": origin,
                    "status": "proposed" if field == "findings" else "open"}
            if field == "findings":
                item["evidence_reference"] = _text(change["evidence_reference"])
            state[field].append(item)
        elif kind in {"resolve_question", "resolve_constraint"}:
            _require(origin["actor"] == "operator", "operator_resolution_required")
            field = "open_questions" if kind == "resolve_question" else "constraints"
            item = next((v for v in state[field] if v["id"] == _identifier(change["id"])), None)
            _require(item is not None and item["status"] == "open", "open_item_not_found")
            _text(change["text"])
            # Resolution and its source are preserved in the journal. The active
            # projection contains open items only, so resolved work cannot fill it.
            state[field].remove(item)
        elif kind == "set_status":
            status = change["status"]
            _require(status in ("active", "paused", "completion_proposed", "completed"), "invalid_status")
            _require(status != "completed" or origin["actor"] == "operator", "completion_verification_required")
            state["status"] = status
        return state

    def backup(self, destination_dir: str | Path) -> dict:
        """Operator-only API. Snapshot into an exclusive file in a private directory."""
        target = _private_directory(destination_dir) / DATABASE
        with self._db() as source:
            fd = os.open(target, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600)
            os.close(fd)
            try:
                with closing(sqlite3.connect(target)) as destination:
                    source.backup(destination)
                    _require(destination.execute("PRAGMA quick_check").fetchone() == ("ok",),
                             "backup_integrity_failed")
            except (sqlite3.Error, StateError):
                raise StateError("backup_incomplete", changed="unknown")
        return {"status": "ok", "operation": "continuity_backup", "changed": "backup_created",
                "authority_effect": "none"}
