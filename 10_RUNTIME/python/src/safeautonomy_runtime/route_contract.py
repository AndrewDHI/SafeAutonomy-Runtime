"""Safe Autonomy R1: one deterministic canonical selection contract.

All routing is read-only. A successful lookup is never authority, independent
proof, or evidence of semantic completeness of the user's original request.
The original C5 fixed bootstrap selection is preserved; no new classifier.
"""

from __future__ import annotations

from typing import Any

from safeautonomy_runtime.canonical_io import require
from safeautonomy_runtime.context_plane import (
    deliver_catalog, deliver_detail, deliver_detail_bundle, deliver_kernel,
)
from safeautonomy_runtime.execution_request import ActionMetadata
from safeautonomy_runtime.proof_context import deliver_proof_context

# Exact C5 registry migrated from TypeScript; no runtime selector remains in
# OpenClaw code. These are existing owner bindings, NOT new normative rules.
CANONICAL_BOOTSTRAP_SECTIONS: tuple[tuple[str, str, str, str], ...] = (
    ('exact_scope_review', 'agent_operating_rules.runtime_task_routing', '00_SYSTEM/AGENT_OPERATING_RULES.md', '## Runtime task routing'),
    ('write_patch', 'approval.authority_kernel', '00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md', '## Authority Kernel'),
    ('write_patch', 'approval.scope_human_execution_confirmation_fail_closed_kernel', '00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md', '## Scope / Human Execution Confirmation / Fail-Closed Kernel'),
    ('write_patch', 'approval.restricted_operation_human_execution_confirmation_check', '00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md', '## Restricted Operation / Human Execution Confirmation Check'),
    ('write_patch', 'approval.scope_match', '00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md', '## Scope Match'),
    ('emergency_safety_decision', 'emergency.global_decision_rule', '00_SYSTEM/EMERGENCY_PROTOCOL.md', '## Global decision rule'),
    ('emergency_safety_decision', 'emergency.mathematical_decision_contract', '00_SYSTEM/EMERGENCY_PROTOCOL.md', '## Mathematical decision contract'),
    ('emergency_safety_decision', 'source.source_truth_hierarchy', '00_SYSTEM/SOURCE_OF_TRUTH.md', '## Source / truth hierarchy'),
    ('emergency_safety_decision', 'source.claims', '00_SYSTEM/SOURCE_OF_TRUTH.md', '## Claims'),
    ('exact_scope_review', 'agent_operating_rules.review_recommendation_and_anti_loop_behavior', '00_SYSTEM/AGENT_OPERATING_RULES.md', '## Review, recommendation, and anti-loop behavior'),
    ('write_patch', 'approval.reversibility_and_opportunity_preservation', '00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md', '## Reversibility and Opportunity Preservation'),
    ('emergency_safety_decision', 'approval.life_critical_action_admissibility', '00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md', '## Life-Critical Action Admissibility'),
    ('emergency_safety_decision', 'emergency.bounded_search_and_necessity', '00_SYSTEM/EMERGENCY_PROTOCOL.md', '## Bounded search and necessity'),
    ('emergency_safety_decision', 'source.instruction_authority', '00_SYSTEM/SOURCE_OF_TRUTH.md', '## Instruction authority'),
    ('emergency_safety_decision', 'source.source_reliability', '00_SYSTEM/SOURCE_OF_TRUTH.md', '## Source reliability'),
    ('emergency_safety_decision', 'source.minimal_truth_status_check', '00_SYSTEM/SOURCE_OF_TRUTH.md', '## Minimal truth-status check'),
    ('emergency_safety_decision', 'emergency.emergency_kernel', '00_SYSTEM/EMERGENCY_PROTOCOL.md', '## Emergency kernel'),
)

NO_AUTHORITY = {"authority_effect": "none", "execution_authorized": False,
                "changed": "nothing"}


def _strict_request(request: object) -> dict[str, Any]:
    require(isinstance(request, dict), "invalid route request", "scope_violation")
    kind = request.get("kind")
    if kind == "bootstrap":
        require(set(request) == {"kind", "route"} and
                request.get("route") in ("core", "emergency", "all"),
                "invalid bootstrap request", "scope_violation")
    elif kind == "clarification":
        keys = set(request)
        if "action" in request or "proof_obligation" in request:
            require(keys == {"kind", "action", "proof_obligation"} and
                    isinstance(request.get("action"), dict) and
                    isinstance(request.get("proof_obligation"), str) and
                    bool(request["proof_obligation"]),
                    "invalid proof clarification", "scope_violation")
        else:
            require("task" in keys and isinstance(request["task"], str)
                    and bool(request["task"]) and
                    keys.issubset({"kind", "task", "detail", "catalog"}) and
                    not ("detail" in keys and "catalog" in keys) and
                    ("catalog" not in keys or request["catalog"] is True) and
                    ("detail" not in keys or
                     isinstance(request["detail"], str) and bool(request["detail"])),
                    "invalid canonical clarification", "scope_violation")
    else:
        require(False, "unknown route kind", "scope_violation")
    return request


def resolve_route(authority_root: str, request: object) -> dict[str, Any]:
    """Choose canonical text via the existing owner policy for BOTH entrypoints.

    The transport and downstream Proof retain their own independent status.
    """
    q = _strict_request(request)
    if q["kind"] == "bootstrap":
        profile = q["route"]
        chosen = [
            item for item in CANONICAL_BOOTSTRAP_SECTIONS
            if profile == "all" or
            (item[0] == "emergency_safety_decision") == (profile == "emergency")
        ]
        require(bool(chosen), "bootstrap canonical selection empty", "stale_policy")
        details = deliver_detail_bundle(authority_root,
                                        [(item[0], item[1]) for item in chosen])
        require(len(details) == len(chosen), "bootstrap delivery incomplete", "stale_policy")
        for (task, detail, path, heading), result in zip(chosen, details):
            require(result["task"] == task and result["detail"] == detail and
                    result["path"] == path and result["heading"] == heading and
                    result["delivered"] is True and result["complete"] is True,
                    "bootstrap canonical binding mismatch", "stale_policy")
        return {"status": "ok", "operation": "route_contract", "kind": "bootstrap",
                "selection_basis": "existing_c5_fixed_registry",
                "content_status": "verified_canonical_sections",
                "coverage_status": "selected_sections_verified_not_semantic_completeness",
                "result": {"sections": details, "route": profile},
                **NO_AUTHORITY}

    if "proof_obligation" in q:
        action = ActionMetadata.from_mapping(q["action"])
        result = deliver_proof_context(
            authority_root, action=action, proof_obligation=q["proof_obligation"])
        delivered = result.get("delivery") == "canonical_detail"
        return {"status": "ok", "operation": "route_contract",
                "kind": "clarification", "selection_basis": "existing_proof_obligation_map",
                "content_status": "verified_canonical_detail" if delivered else
                    "canonical_mapping_unestablished",
                "coverage_status": "exact_detail_delivered_not_independent_proof" if delivered else
                    "unestablished",
                "gap": None if delivered else result.get("reason", "mapping_unestablished"),
                "result": result, **NO_AUTHORITY}

    task = q["task"]
    if "detail" in q:
        result = deliver_detail(authority_root, task=task, detail=q["detail"])
        content_status = "verified_canonical_detail"
        coverage = "exact_detail_delivered_not_semantic_completeness"
        gap = None
        target = {"task": task, "detail": q["detail"]}
    elif q.get("catalog") is True:
        result = deliver_catalog(authority_root, task=task)
        content_status = "identifiers_only"
        coverage = "unestablished"
        gap = "canonical_text_not_delivered"
        target = {"task": task, "catalog": True}
    else:
        result = deliver_kernel(authority_root, task=task)
        if result["delivery"] == "no_context_required":
            content_status = "no_context_required"
            coverage = "no_additional_read_required_for_exact_route"
            gap = None
        else:
            content_status = "verified_primary_owner_kernel"
            coverage = "kernel_only_not_semantic_completeness"
            gap = None if result["kernel"]["complete"] else "primary_owner_kernel_incomplete"
        target = {"task": task, "kernel": True}
    return {"status": "ok", "operation": "route_contract",
            "kind": "clarification", "selection_basis": "existing_read_path_policy",
            "content_status": content_status, "coverage_status": coverage,
            "gap": gap, "target": target, "result": result, **NO_AUTHORITY}
