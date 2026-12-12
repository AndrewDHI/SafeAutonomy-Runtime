"""Explicit administrative boundary; no automatic initialization or hook use."""
from __future__ import annotations

import sys

from .canonical_io import ContextDenied, strict_json
from .state_store import MAX_REQUEST_BYTES, Source, StateError
from .state_lifecycle import Lifecycle


def add_parser(subparsers):
    parser = subparsers.add_parser("continuity", allow_abbrev=False)
    commands = parser.add_subparsers(dest="state_command", required=True)
    for name in ("init", "read", "update", "history", "backup", "migrate", "seed", "begin", "end", "observe", "read-binding"):
        command = commands.add_parser(name, allow_abbrev=False)
        command.add_argument("--state-dir", required=True)
        command.add_argument("--workspace-root", required=True)
        if name in {"read", "update", "history", "seed"}:
            command.add_argument("--workflow-id", required=True)
        if name == "history":
            command.add_argument("--after-revision", type=int, default=0)
        if name == "backup":
            command.add_argument("--destination-dir", required=True)
        if name in {"begin", "end"}:
            for field in ("run-id", "agent-id", "session-key", "session-id"):
                command.add_argument("--" + field, required=True)
        if name == "read-binding":
            command.add_argument("--agent-id", required=True)
            command.add_argument("--session-key", required=True)
        if name == "observe":
            command.add_argument("--runtime-plugin-root", required=True)
            # Explicit offline multi-plugin diagnostics may still supply this.
            # Normal production observations must not require a test harness.
            command.add_argument("--harness-root")
        if name == "update":
            command.add_argument("--operation-id", required=True)
            command.add_argument("--actor", choices=("operator", "agent"), required=True)
            command.add_argument("--source-run", required=True)
            source=command.add_mutually_exclusive_group(required=True)
            source.add_argument("--source-message")
            source.add_argument("--source-record")


def dispatch(args):
    operation = "continuity_" + args.state_command
    write_started = False
    try:
        store = Lifecycle(args.state_dir, args.workspace_root)
        if args.state_command in {'begin', 'end', 'observe', 'migrate', 'seed'}:
            write_started = True
            if args.state_command in {'begin', 'end'}:
                scope=(args.run_id,args.agent_id,args.session_key,args.session_id)
                if args.state_command=='begin': result=store.begin(*scope)
                else:
                    raw=sys.stdin.buffer.read(MAX_REQUEST_BYTES+1)
                    if len(raw)>MAX_REQUEST_BYTES: raise StateError('payload_bound')
                    try: value=strict_json(raw)
                    except (ContextDenied,ValueError,RecursionError): raise StateError('invalid_request')
                    if set(value)!={'success','proposal'} or type(value['success']) is not bool:
                        raise StateError('invalid_request_shape')
                    result=store.end(*scope,value['success'],value['proposal'])
            elif args.state_command=='observe': result=store.observe(args.runtime_plugin_root,args.harness_root)
            elif args.state_command=='migrate': result=store.migrate()
            else: result=store.seed(args.workflow_id)
            return result,0
        if args.state_command == "read-binding":
            return store.read_binding(args.agent_id, args.session_key), 0
        if args.state_command == "update":
            raw = sys.stdin.buffer.read(MAX_REQUEST_BYTES + 1)
            if len(raw) > MAX_REQUEST_BYTES:
                raise StateError("payload_bound")
            try:
                value = strict_json(raw)
            except (ContextDenied, ValueError, RecursionError):
                raise StateError("invalid_request")
            if set(value) != {"expected_revision", "change"}:
                raise StateError("invalid_request_shape")
            write_started = True
            result = store.apply(args.workflow_id, value["expected_revision"], args.operation_id,
                                 value["change"], Source(args.actor, args.source_run,
                                 args.source_record or args.source_message,
                                 "operator_record" if args.source_record else None))
        elif args.state_command == "init":
            write_started = True
            result = store.initialize()
        elif args.state_command == "backup":
            write_started = True
            result = store.backup(args.destination_dir)
        elif args.state_command == "history":
            result = store.history(args.workflow_id, after_revision=args.after_revision)
        else:
            result = store.read(args.workflow_id)
        return result, 0
    except StateError as exc:
        reason, changed = exc.reason, exc.changed
    except FileExistsError:
        reason, changed = "destination_exists", "nothing"
    except Exception:
        # Never echo paths, input or exception text. A transport/storage failure
        # after starting a write is not evidence that nothing was persisted.
        reason, changed = "state_unavailable", "unknown" if write_started else "nothing"
    status = "error" if changed == "unknown" or reason in {"store_unavailable", "state_unavailable", "store_busy"} else "denied"
    return {"status": status, "operation": operation, "reason": reason,
            "changed": changed, "authority_effect": "none"}, 3 if status == "error" else 2
