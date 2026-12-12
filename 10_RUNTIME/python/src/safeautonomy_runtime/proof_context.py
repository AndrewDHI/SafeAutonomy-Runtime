"""Deterministic proof-obligation to canonical-context resolution.

The caller names only an already system-defined proof obligation for an exact
action. Runtime selects the canonical task/detail. The model cannot choose or
construct a detail identifier through this interface.

Delivery grants no authority and does not establish the obligation; it only
provides the exact canonical rule text needed to evaluate evidence.
"""

from __future__ import annotations

from typing import Any

from safeautonomy_runtime.canonical_io import require
from safeautonomy_runtime.context_plane import deliver_detail
from safeautonomy_runtime.execution_request import ActionMetadata
from safeautonomy_runtime.proof_requirements import determine_proof_requirements


def _open_obligations(requirements: dict[str, Any]) -> set[str]:
    names = {item["name"] for item in requirements["required_proof_obligations"]}
    if requirements["viability"].get("required"):
        names.add("viability")
    return names


def deliver_proof_context(
    authority_root: str,
    *,
    action: ActionMetadata,
    proof_obligation: str,
) -> dict[str, Any]:
    """Deliver the exact canonical detail selected for one open obligation."""

    requirements = determine_proof_requirements(action)
    require(
        isinstance(proof_obligation, str) and proof_obligation in _open_obligations(requirements),
        "proof obligation is not required for this action",
        "scope_violation",
    )

    context_map = requirements.get("canonical_context_by_obligation", {})
    selected = context_map.get(proof_obligation)
    if selected is None:
        return {
            "action_binding": requirements["action_binding"],
            "proof_obligation": proof_obligation,
            "delivery": "none",
            # Absence of a mapping is not evidence that a canonical rule
            # is unnecessary. D3 must explicitly establish that distinction.
            "reason": "canonical_context_mapping_unestablished",
            "coverage_status": "unestablished",
            "authority_effect": "none",
            "changed": "nothing",
        }

    detail = deliver_detail(
        authority_root,
        task=selected["task"],
        detail=selected["detail"],
    )
    receipt = {
        key: detail[key]
        for key in (
            "task",
            "detail",
            "route_sha256",
            "authority_snapshot_sha256",
            "owner_sha256",
            "detail_sha256",
        )
    }

    return {
        "action_binding": requirements["action_binding"],
        "proof_obligation": proof_obligation,
        "context_requirement": dict(selected),
        "delivery": "canonical_detail",
        "canonical_detail": detail,
        "canonical_detail_receipt": receipt,
        "authority_effect": "none",
        "changed": "nothing",
        "meaning": (
            "Runtime selected this canonical detail from the system-defined proof obligation. "
            "The detail is guidance for evaluating evidence; it is not proof and grants no authority."
        ),
    }
