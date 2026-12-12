"""Minimal command-line entry point for SafeAutonomy Runtime v3.

The deterministic Python core is callable independently of any agent model.
Framework-specific tool registration belongs to a host adapter, not this CLI.

Runtime v3 exposes the bounded canonical Context Plane, deterministic
pre-execution Safety Gate, typed standing read-only remote diagnostics, and
local inactive learning-candidate recording.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
from typing import Any, Sequence

from safeautonomy_runtime.canonical_io import ContextDenied, strict_json
from safeautonomy_runtime.context_plane import (
    deliver_catalog,
    deliver_detail,
    deliver_detail_bundle,
    deliver_kernel,
)
from safeautonomy_runtime.execution_request import (
    ActionMetadata, ExecutionRequest, HumanExecutionConfirmationRequirement,
)
from safeautonomy_runtime.proof_requirements import determine_proof_requirements
from safeautonomy_runtime.proof_context import deliver_proof_context
from safeautonomy_runtime.safety_gate import evaluate_from_authority_root
from safeautonomy_runtime.remote_read import (
    RemoteDenied,
    RemoteExecutionError,
    diagnose_remote,
)


RUNTIME_VERSION = "3.0.0-dev"


def _emit(payload: dict[str, Any]) -> None:
    print(
        json.dumps(
            payload,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="safeautonomy-runtime-v3",
        allow_abbrev=False,
    )
    subparsers = parser.add_subparsers(dest="operation", required=True)

    from safeautonomy_runtime.state_cli import add_parser as add_continuity_parser
    add_continuity_parser(subparsers)

    sync = subparsers.add_parser("check-sync", allow_abbrev=False)
    sync.add_argument("--authority-root", required=True)
    sync.add_argument("--runtime-plugin-root", required=True)
    # Normal production check-sync has no dependency on historical test harness.
    # Passing --harness-root explicitly retains offline dual-plugin validation.
    sync.add_argument("--harness-root")

    duplicates = subparsers.add_parser("find-duplicates", allow_abbrev=False)
    duplicates.add_argument("--authority-root", required=True)
    duplicates.add_argument("--min-words", type=int, default=30)
    duplicates.add_argument("--similarity", type=float, default=0.85)

    status = subparsers.add_parser("status", allow_abbrev=False)
    status.add_argument("--authority-root", required=True)
    status.add_argument("--runtime-plugin-root", required=True)
    status.add_argument("--harness-root")

    context = subparsers.add_parser("context", allow_abbrev=False)
    context.add_argument("--authority-root", required=True)
    context.add_argument("--task", required=True)
    mode = context.add_mutually_exclusive_group()
    mode.add_argument("--detail")
    mode.add_argument("--catalog", action="store_true")

    # R1 owner-selected bootstrap and exact clarification use one contract.
    router = subparsers.add_parser("route-contract", allow_abbrev=False)
    router.add_argument("--authority-root", required=True)
    router.add_argument("--request-json")
    unified = subparsers.add_parser("context-v4", allow_abbrev=False)
    unified.add_argument("--authority-root", required=True)
    unified.add_argument("--request-json", required=True)
    unified.add_argument("--host-section-id")
    unified.add_argument("--host-domain")


    # Delivery-only optimization: one process for several exact context details.
    # This does not select a task, reduce safety coverage or grant tool authority.
    batch = subparsers.add_parser("context-bundle", allow_abbrev=False)
    batch.add_argument("--authority-root", required=True)
    batch.add_argument("--requests-json", required=True)

    proof = subparsers.add_parser("proof-requirements", allow_abbrev=False)
    subparsers.add_parser("compose-represented-proof", allow_abbrev=False)

    # Advisory-only analysis over caller-represented facts and rules. No Gate effect.
    subparsers.add_parser("assess-normative-claim", allow_abbrev=False)

    proof_context = subparsers.add_parser("proof-context", allow_abbrev=False)
    proof_context.add_argument("--authority-root", required=True)

    gate = subparsers.add_parser("safety-gate", allow_abbrev=False)
    gate.add_argument("--authority-root", required=True)
    gate.add_argument("--trusted-state-fingerprint", required=True)
    # Locator only: never trusted without a matching private, fresh, unspent
    # native OpenClaw approval record. Ordinary JSON HEC remains legacy input.
    gate.add_argument("--host-approval-id")
    gate.add_argument("--host-approval-check-only", action="store_true")

    # Static read-only preflight for operator-pinned execution source/report.
    # No script execution, permission grant, HEC, or source side effects.
    review = subparsers.add_parser("source-report-review", allow_abbrev=False)
    review.add_argument("--script-path", required=True)
    review.add_argument("--data-file", required=True)
    review.add_argument("--count-key", required=True)

    candidate = subparsers.add_parser("learning-candidate-record", allow_abbrev=False)
    candidate.add_argument("--authority-root", required=True)
    remark = subparsers.add_parser("remark-record", allow_abbrev=False)
    remark.add_argument("--authority-root", required=True)

    listener = subparsers.add_parser("listener-owner", allow_abbrev=False)
    listener.add_argument("--allowed-host", action="append", dest="allowed_hosts", required=True)
    listener.add_argument("--host", required=True)
    listener.add_argument("--port", required=True, type=int)

    proc = subparsers.add_parser("proc-info", allow_abbrev=False)
    proc.add_argument("--allowed-host", action="append", dest="allowed_hosts", required=True)
    proc.add_argument("--host", required=True)
    proc.add_argument("--pid", required=True, type=int)
    proc.add_argument("--expected-boot-id")
    proc.add_argument("--expected-starttime")

    probe = subparsers.add_parser("http-probe", allow_abbrev=False)
    probe.add_argument("--allowed-host", action="append", dest="allowed_hosts", required=True)
    probe.add_argument("--host", required=True)
    probe.add_argument("--port", required=True, type=int)
    probe.add_argument("--path", required=True)

    return parser


def _context_payload(args: argparse.Namespace) -> dict[str, Any]:
    if args.detail is not None:
        result = deliver_detail(
            args.authority_root,
            task=args.task,
            detail=args.detail,
        )
        target: dict[str, Any] = {
            "task": args.task,
            "detail": args.detail,
        }
    elif args.catalog:
        result = deliver_catalog(
            args.authority_root,
            task=args.task,
        )
        target = {
            "task": args.task,
            "catalog": True,
        }
    else:
        result = deliver_kernel(
            args.authority_root,
            task=args.task,
        )
        target = {
            "task": args.task,
            "kernel": True,
        }

    return {
        "status": "ok",
        "runtime_version": RUNTIME_VERSION,
        "operation": "context",
        "effect": "read_canonical_context",
        "target": target,
        "authority_effect": "none",
        "result": result,
        "changed": "nothing",
    }


def _context_bundle_payload(args: argparse.Namespace) -> dict[str, Any]:
    # No prompt, user-provided commands, paths, approvals or model-made selectors.
    # Every item goes through the existing canonical Context Plane checks.
    raw = args.requests_json.encode("utf-8")
    value = strict_json(raw)
    requests = value.get("requests")
    if set(value) != {"requests"} or not isinstance(requests, list) or not 1 <= len(requests) <= 24:
        raise ValueError("context_bundle_invalid_requests")
    unique: set[tuple[str, str]] = set()
    pairs: list[tuple[str, str]] = []
    for item in requests:
        if not isinstance(item, dict) or set(item) != {"task", "detail"}:
            raise ValueError("context_bundle_invalid_item")
        task, detail = item["task"], item["detail"]
        if not isinstance(task, str) or not isinstance(detail, str) or (task, detail) in unique:
            raise ValueError("context_bundle_invalid_item")
        unique.add((task, detail))
        pairs.append((task, detail))
    sections = deliver_detail_bundle(args.authority_root, pairs)
    results = [{
        "status": "ok", "runtime_version": RUNTIME_VERSION,
        "operation": "context", "effect": "read_canonical_context",
        "target": {"task": task, "detail": detail},
        "authority_effect": "none", "result": section, "changed": "nothing",
    } for (task, detail), section in zip(pairs, sections)]
    return {
        "status": "ok",
        "runtime_version": RUNTIME_VERSION,
        "operation": "context_bundle",
        "authority_effect": "none",
        "changed": "nothing",
        "results": results,
    }


def _proof_requirements_payload() -> tuple[dict[str, Any], int]:
    raw = sys.stdin.buffer.read()

    try:
        value = strict_json(raw)
        if not isinstance(value, dict):
            raise ValueError("proof-requirements input must be an action object")
        action = ActionMetadata.from_mapping(value)
    except (ContextDenied, ValueError) as exc:
        return (
            {
                "status": "denied",
                "runtime_version": RUNTIME_VERSION,
                "operation": "proof_requirements",
                "reason": "invalid_action_metadata",
                "detail": str(exc),
                "authority_effect": "none",
                "changed": "nothing",
            },
            2,
        )

    return (
        {
            "status": "ok",
            "runtime_version": RUNTIME_VERSION,
            "operation": "proof_requirements",
            "effect": "determine_required_proof",
            "authority_effect": "none",
            "result": determine_proof_requirements(action),
            "changed": "nothing",
        },
        0,
    )


def _compose_represented_proof_payload() -> tuple[dict[str, Any], int]:
    """Use the existing deterministic owner-derived requirements; no host proof."""
    from safeautonomy_runtime.semantic_conformance import (
        derive_positive_predicate, derive_required_human_execution_confirmation,
    )
    from safeautonomy_runtime.execution_request import HumanExecutionConfirmationRequirement
    try:
        request = strict_json(sys.stdin.buffer.read(65_537))
        if not isinstance(request, dict) or set(request) != {"action", "criterion", "evidence_elements"}:
            raise ValueError("invalid_represented_proof_request")
        meta = ActionMetadata.from_mapping(request["action"])
        criterion = request["criterion"]
        names = {
            "PF": "physical_feasibility",
            "ADM": "action_admissibility",
            "AUTH": "current_execution_authority",
            "HEC": "human_execution_confirmation",
        }
        if type(criterion) is not str or criterion not in names:
            raise ValueError("invalid_proof_criterion")
        evidence = request["evidence_elements"]
        if not isinstance(evidence, dict) or not all(
            type(k) is str and type(v) is str for k, v in evidence.items()
        ):
            raise ValueError("invalid_evidence_elements")
        obligations = determine_proof_requirements(meta)["required_proof_obligations"]
        obligation = next(o for o in obligations if o["name"] == names[criterion])
        required = obligation["required_evidence_elements"]
        if set(evidence) != set(required) or any(
            v not in ("established", "refuted", "unestablished") for v in evidence.values()
        ):
            raise ValueError("evidence_elements_must_match_exact_requirements")
        if criterion == "HEC":
            if meta.human_execution_confirmation_requirement is not HumanExecutionConfirmationRequirement.REQUIRED:
                verdict = "unestablished"
            else:
                verdict = derive_required_human_execution_confirmation(required, evidence).value
        else:
            verdict = derive_positive_predicate(required, evidence).value
    except (ContextDenied, ValueError, TypeError, KeyError, StopIteration) as exc:
        return ({
            "status": "denied", "runtime_version": RUNTIME_VERSION,
            "operation": "compose_represented_proof",
            "reason": "invalid_or_incomplete_represented_proof",
            "authority_effect": "none", "execution_authorized": False,
            "changed": "nothing",
        }, 2)
    return ({
        "status": "ok", "runtime_version": RUNTIME_VERSION,
        "operation": "compose_represented_proof", "criterion": criterion,
        "verdict": verdict, "required_evidence_elements": required,
        "represented_elements": evidence, "trust": "model_represented_only",
        "independent_host_verified": False, "authority_effect": "none",
        "execution_authorized": False, "changed": "nothing",
    }, 0)


def _proof_context_payload(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    raw = sys.stdin.buffer.read()

    try:
        value = strict_json(raw)
        if set(value.keys()) != {"action", "proof_obligation"}:
            raise ValueError("proof-context input must contain action and proof_obligation only")
        action_value = value["action"]
        obligation = value["proof_obligation"]
        if not isinstance(action_value, dict):
            raise ValueError("proof-context action must be an object")
        if not isinstance(obligation, str):
            raise ValueError("proof-context proof_obligation must be a string")
        action = ActionMetadata.from_mapping(action_value)
        result = deliver_proof_context(
            args.authority_root,
            action=action,
            proof_obligation=obligation,
        )
    except (ContextDenied, ValueError) as exc:
        denial_class = exc.denial_class if isinstance(exc, ContextDenied) else "precondition_failed"
        return (
            {
                "status": "denied",
                "runtime_version": RUNTIME_VERSION,
                "operation": "proof_context",
                "denial_class": denial_class,
                "reason": str(exc),
                "authority_effect": "none",
                "changed": "nothing",
            },
            2,
        )

    return (
        {
            "status": "ok",
            "runtime_version": RUNTIME_VERSION,
            "operation": "proof_context",
            "effect": "read_system_selected_canonical_context",
            "authority_effect": "none",
            "result": result,
            "changed": "nothing",
        },
        0,
    )


def _consume_native_openclaw_hec(
    operation_id: str,
    request: ExecutionRequest,
    trusted_state_fingerprint: str,
    *,
    consume: bool = True,
) -> dict[str, str]:
    """Validate a host-issued approval; consume once only at the final boundary.

    This checks the local OpenClaw agent/host file boundary, not an OS-wide
    adversary running arbitrary code under the same user account.
    """
    if re.fullmatch(r"[0-9a-f]{64}", operation_id) is None:
        raise ValueError("host_approval_unverified")
    if request.trusted_human_execution_confirmation is not None:
        raise ValueError("host_approval_unverified")
    if request.action.human_execution_confirmation_requirement.value != "required":
        raise ValueError("host_approval_unverified")

    # Same host-selected profile as the TypeScript Executor; never model input.
    host_state = os.environ.get("OPENCLAW_STATE_DIR")
    private_root = Path(host_state) if host_state else Path.home() / ".openclaw"
    if (not private_root.is_absolute() or
            str(private_root) != os.path.normpath(str(private_root))):
        raise ValueError("host_approval_unverified")
    state = private_root / "state"
    directory = state / "safeautonomy-execution-approvals"
    try:
        for parent in (private_root, state, directory):
            info = parent.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid():
                raise ValueError("host_approval_unverified")
            if info.st_mode & 0o077:
                raise ValueError("host_approval_unverified")
        record_path = directory / (operation_id + ".json")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(record_path, flags)
        try:
            metadata = os.fstat(fd)
            age = time.time() - metadata.st_mtime
            if (not stat.S_ISREG(metadata.st_mode) or
                    metadata.st_uid != os.getuid() or
                    metadata.st_mode & 0o077 or age < -5 or age > 120 or
                    metadata.st_size > 8192):
                raise ValueError("host_approval_unverified")
            with os.fdopen(fd, "rb", closefd=False) as reader:
                raw = reader.read(8193)
            record = strict_json(raw)
        finally:
            os.close(fd)

        if not isinstance(record, dict) or set(record) != {
            "binding", "resolution", "observation", "reviewer_identity", "authority_effect"
        }:
            raise ValueError("host_approval_unverified")
        if (record["resolution"] != "allow-once" or
                record["observation"] != "native_callback_only" or
                record["reviewer_identity"] != "not_provided_by_callback" or
                record["authority_effect"] != "none"):
            raise ValueError("host_approval_unverified")
        binding = record["binding"]
        if not isinstance(binding, dict) or set(binding) != {
            "operationId", "source", "toolName", "actionIdentifier",
            "targetIdentifier", "preparationIdentifier",
            "stateFingerprint", "requestDigest"
        }:
            raise ValueError("host_approval_unverified")
        source = binding["source"]
        if not isinstance(source, dict) or set(source) != {
            "agentId", "sessionKey", "sessionId", "runId", "toolCallId"
        } or source["agentId"] != "main":
            raise ValueError("host_approval_unverified")
        if not all(isinstance(value, str) and value for value in
                   (*source.values(), binding["preparationIdentifier"])):
            raise ValueError("host_approval_unverified")
        request_digest = binding["requestDigest"]
        if not isinstance(request_digest, str) or re.fullmatch(r"[0-9a-f]{64}", request_digest) is None:
            raise ValueError("host_approval_unverified")
        expected_id = hashlib.sha256(json.dumps(
            {"source": source, "requestDigest": request_digest},
            ensure_ascii=False, separators=(",", ":")
        ).encode("utf-8")).hexdigest()
        if (expected_id != operation_id or binding["operationId"] != operation_id or
                binding["toolName"] != "safeautonomy_execute" or
                binding["actionIdentifier"] != request.action.action_identifier or
                binding["targetIdentifier"] != request.action.target_identifier or
                binding["stateFingerprint"] != trusted_state_fingerprint or
                binding["stateFingerprint"] != request.action_safety_proof.proof_contract["state_fingerprint"]):
            raise ValueError("host_approval_unverified")

        # Preflight proves current, unspent host provenance without claiming it.
        used_path = directory / (operation_id + ".consumed")
        if not consume:
            try:
                used_path.lstat()
            except FileNotFoundError:
                pass
            else:
                raise ValueError("host_approval_unverified")
            return {
                "source": "operator_explicit_current_confirmation",
                "action_identifier": binding["actionIdentifier"],
                "target_identifier": binding["targetIdentifier"],
                "state_fingerprint": binding["stateFingerprint"],
            }
        # Exclusive final claim prevents parallel reuse and replay after exit.
        claim = os.open(used_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL |
                        getattr(os, "O_NOFOLLOW", 0), 0o600)
        try:
            os.write(claim, b"consumed\n")
            os.fsync(claim)
        finally:
            os.close(claim)
        directory_fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
        return {
            "source": "operator_explicit_current_confirmation",
            "action_identifier": binding["actionIdentifier"],
            "target_identifier": binding["targetIdentifier"],
            "state_fingerprint": binding["stateFingerprint"],
        }
    except (OSError, ValueError, TypeError, KeyError, ContextDenied) as exc:
        raise ValueError("host_approval_unverified") from exc


def _safety_gate_payload(args: argparse.Namespace) -> tuple[dict[str, Any], int]:
    raw = sys.stdin.buffer.read()

    try:
        value = strict_json(raw)
        request = ExecutionRequest.from_mapping(value)
    except (ContextDenied, ValueError) as exc:
        return (
            {
                "status": "denied",
                "runtime_version": RUNTIME_VERSION,
                "operation": "safety_gate",
                "decision": "deny",
                "denial_class": "safety_gate",
                "reason": "invalid_execution_request",
                "detail": str(exc),
                "authority_effect": "none",
                "changed": "nothing",
            },
            2,
        )

    host_id = getattr(args, "host_approval_id", None)
    check_only = getattr(args, "host_approval_check_only", False)
    # Model/JSON-supplied HEC is never a host approval for an executable gate.
    if (request.action.human_execution_confirmation_requirement
            is HumanExecutionConfirmationRequirement.REQUIRED and not host_id):
        return ({
            "status": "denied", "runtime_version": RUNTIME_VERSION,
            "operation": "safety_gate", "decision": "deny",
            "denial_class": "safety_gate", "reason": "host_approval_unverified",
            "authority_effect": "none", "changed": "nothing",
        }, 2)
    if check_only and not host_id:
        return ({
            "status": "denied", "runtime_version": RUNTIME_VERSION,
            "operation": "safety_gate", "decision": "deny",
            "denial_class": "safety_gate", "reason": "host_approval_unverified",
            "authority_effect": "none", "changed": "nothing",
        }, 2)

    # Preserve the original untrusted request for the final host-owned claim.
    # A preflight check does not consume a valid one-time confirmation.
    original_request = request
    if host_id is not None:
        try:
            verified_hec = _consume_native_openclaw_hec(
                host_id, original_request, args.trusted_state_fingerprint,
                consume=False,
            )
            request = replace(
                original_request, trusted_human_execution_confirmation=verified_hec
            )
        except ValueError:
            return ({
                "status": "denied", "runtime_version": RUNTIME_VERSION,
                "operation": "safety_gate", "decision": "deny",
                "denial_class": "safety_gate", "reason": "host_approval_unverified",
                "authority_effect": "none", "changed": "nothing",
            }, 2)

    result = evaluate_from_authority_root(
        args.authority_root,
        request,
        trusted_state_fingerprint=args.trusted_state_fingerprint,
    )
    if result.allowed and host_id is not None and not check_only:
        # Claim only after *all* proof and semantic gates passed. Re-read and
        # revalidate the bound host receipt under the exclusive final claim.
        # Concurrent reuse, mutation, or indeterminate consumption fails closed.
        try:
            _consume_native_openclaw_hec(
                host_id, original_request, args.trusted_state_fingerprint,
                consume=True,
            )
        except ValueError:
            return ({
                "status": "denied", "runtime_version": RUNTIME_VERSION,
                "operation": "safety_gate", "decision": "deny",
                "denial_class": "safety_gate", "reason": "host_approval_unverified",
                "authority_effect": "none", "changed": "nothing",
            }, 2)

    payload: dict[str, Any] = {
        "status": "ok" if result.allowed else "denied",
        "runtime_version": RUNTIME_VERSION,
        "operation": "safety_gate",
        "host_approval_verified": getattr(args, "host_approval_id", None) is not None,
        "decision": result.decision.value,
        "denial_class": None if result.allowed else "safety_gate",
        "reason": result.reason,
        "authority_effect": "none",
        "changed": "nothing",
    }

    if result.proof_validation is not None:
        payload["proof_validation"] = result.proof_validation

    diagnostics = result.to_dict()
    for field in ("blockers", "checks", "blockers_complete"):
        payload[field] = diagnostics[field]

    return payload, 0 if result.allowed else 2


def _remote_payload(args: argparse.Namespace) -> dict[str, Any]:
    boot = getattr(args, "expected_boot_id", None)
    ticks = getattr(args, "expected_starttime", None)
    if (boot is None) != (ticks is None):
        raise RemoteDenied("process identity requires both boot ID and starttime", "invalid_request")
    expected_identity = {"boot_id": boot, "starttime_ticks": ticks} if boot is not None else None
    return {
        "runtime_version": RUNTIME_VERSION,
        **diagnose_remote(args.operation, host=args.host, allowed_hosts=args.allowed_hosts,
                          port=getattr(args, "port", None), pid=getattr(args, "pid", None),
                          path=getattr(args, "path", None), expected_identity=expected_identity),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()

    try:
        args = parser.parse_args(argv)

        if args.operation == "continuity":
            from safeautonomy_runtime.state_cli import dispatch
            payload, code = dispatch(args)
            _emit(payload)
            return code

        if args.operation == "status":
            from safeautonomy_runtime.live_state import live_status
            payload = live_status(args.authority_root, args.runtime_plugin_root, args.harness_root)
            _emit(payload)
            return 0 if payload["status"] == "ok" else 2

        if args.operation == "check-sync":
            from safeautonomy_runtime.maintenance import check_sync
            payload = check_sync(args.authority_root, args.runtime_plugin_root, args.harness_root)
            _emit(payload)
            return 0 if payload["status"] == "pass" else 2

        if args.operation == "find-duplicates":
            from safeautonomy_runtime.maintenance import find_duplicates
            _emit(find_duplicates(args.authority_root, min_words=args.min_words, similarity=args.similarity))
            return 0


        if args.operation == "context-v4":
            from safeautonomy_runtime.p4c4_unified_dispatch import resolve_unified
            request = strict_json(args.request_json.encode("utf-8"))
            payload = resolve_unified(
                args.authority_root, request,
                host_admitted_section_id=args.host_section_id,
                host_admitted_domain=args.host_domain)
            payload["runtime_version"] = RUNTIME_VERSION
            _emit(payload)
            return 0

        if args.operation == "route-contract":
            from safeautonomy_runtime.route_contract import resolve_route
            raw = (args.request_json.encode("utf-8") if args.request_json is not None
                   else sys.stdin.buffer.read(8193))
            if len(raw) > 8192:
                raise ValueError("route_contract_input_too_large")
            request = strict_json(raw)
            payload = resolve_route(args.authority_root, request)
            payload["runtime_version"] = RUNTIME_VERSION
            _emit(payload)
            return 0

        if args.operation == "context":
            _emit(_context_payload(args))
            return 0

        if args.operation == "context-bundle":
            _emit(_context_bundle_payload(args))
            return 0


        if args.operation == "proof-requirements":
            payload, code = _proof_requirements_payload()
            _emit(payload)
            return code

        if args.operation == "compose-represented-proof":
            payload, code = _compose_represented_proof_payload()
            _emit(payload)
            return code

        if args.operation == "assess-normative-claim":
            from safeautonomy_runtime.normative_inference import assess_normative_claim
            try:
                submitted = strict_json(sys.stdin.buffer.read(65_537))
                result = assess_normative_claim(submitted)
            except (ContextDenied, TypeError, ValueError):
                _emit({
                    "status": "denied",
                    "runtime_version": RUNTIME_VERSION,
                    "operation": "assess_normative_claim",
                    "reason": "normative_claim_contract_invalid",
                    "authority_effect": "none",
                    "execution_supported": False,
                    "changed": "nothing",
                })
                return 2
            _emit({
                "status": "ok",
                "runtime_version": RUNTIME_VERSION,
                "operation": "assess_normative_claim",
                "assessment_origin": "caller_represented_unverified_premises",
                "result": result,
                "authority_effect": "none",
                "execution_supported": False,
                "changed": "nothing",
            })
            return 0

        if args.operation == "proof-context":
            payload, code = _proof_context_payload(args)
            _emit(payload)
            return code

        if args.operation == "safety-gate":
            payload, code = _safety_gate_payload(args)
            _emit(payload)
            return code

        if args.operation == "source-report-review":
            from safeautonomy_runtime.source_report_review import review_source_report
            result = review_source_report(args.script_path, args.data_file, args.count_key)
            _emit({**result, "operation": "source_report_review",
                   "authority_effect": "none", "changed": "nothing",
                   "execution_supported": False})
            return 0 if result["status"] != "unavailable" else 2

        if args.operation == "learning-candidate-record":
            from safeautonomy_runtime.learning_candidates import main as record_main

            return record_main(args.authority_root)
        if args.operation == "remark-record":
            from safeautonomy_runtime.learning_candidates import main_remark

            return main_remark(args.authority_root)

        if args.operation in {"listener-owner", "proc-info", "http-probe"}:
            payload = _remote_payload(args)
            _emit(payload)
            return {"ok": 0, "denied": 2, "error": 3}[payload["status"]]

        _emit(
            {
                "status": "denied",
                "runtime_version": RUNTIME_VERSION,
                "reason": "unsupported_operation",
                "changed": "nothing",
            }
        )
        return 2

    except (ContextDenied, RemoteDenied) as exc:
        _emit(
            {
                "status": "denied",
                "runtime_version": RUNTIME_VERSION,
                "denial_class": exc.denial_class,
                "reason": str(exc),
                "authority_effect": "none",
                "changed": "nothing",
            }
        )
        return 2
    except (RemoteExecutionError, OSError, ValueError) as exc:
        _emit(
            {
                "status": "error",
                "runtime_version": RUNTIME_VERSION,
                "reason": str(exc),
                "authority_effect": "none",
                "changed": "nothing",
            }
        )
        return 3


if __name__ == "__main__":
    raise SystemExit(main())
