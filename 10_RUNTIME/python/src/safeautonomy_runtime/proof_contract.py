"""Mechanical proof-contract verification for SafeAutonomy Runtime v3.

The Runtime owns the structure of pre-action proof. It verifies that one
consequential Execution Request carries the complete system-defined proof
obligations for the exact action and target, is bound to the trusted current
represented-state fingerprint supplied out-of-band by the adapter, and carries
current canonical-detail receipts when required.

Each proof obligation is decomposed into system-defined evidence elements.
Runtime verifies that every required element has a non-empty reference basis.
This is structural verification, not verification of the referenced content.
Model claims and normative-tool conclusions cannot authenticate their own
premises. Independent content support must come from the applicable trusted
evidence interface; this contract does not currently receive that evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Any, Mapping

from safeautonomy_runtime.canonical_io import ContextDenied, canonical_json, digest
from safeautonomy_runtime.context_plane import deliver_detail
from safeautonomy_runtime.action_safety_proof import Viability
from safeautonomy_runtime.execution_request import ExecutionRequest
from safeautonomy_runtime.proof_requirements import determine_proof_requirements


SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class ProofContractDenied(ValueError):
    """Mechanical proof contract is incomplete, stale, or mismatched."""


@dataclass(frozen=True, slots=True)
class ProofValidation:
    action_binding: dict[str, str]
    state_fingerprint: str
    requirements_digest: str
    verified_evidence_elements: dict[str, tuple[str, ...]]
    verified_canonical_details: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "action_binding": dict(self.action_binding),
            "state_fingerprint": self.state_fingerprint,
            "requirements_digest": self.requirements_digest,
            "verified_evidence_elements": {
                name: list(elements)
                for name, elements in self.verified_evidence_elements.items()
            },
            "verified_canonical_details": list(self.verified_canonical_details),
            # Keep the existing field names for consumers, but do not describe
            # reference presence or canonical delivery as semantic verification.
            "evidence_verification_scope": "structure_and_reference_presence_only",
            "evidence_content_verified": False,
        }


def requirements_digest(requirements: Mapping[str, Any]) -> str:
    return digest(canonical_json(requirements))


def _require_sha256(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or SHA256_RE.fullmatch(value) is None:
        raise ProofContractDenied(f"{field_name}_invalid")
    return value


def _require_reference_list(value: Any, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ProofContractDenied(f"{field_name}_basis_missing")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item) > 256:
            raise ProofContractDenied(f"{field_name}_basis_invalid")
        out.append(item)
    return tuple(out)


_EVIDENCE_ELEMENT_STATUS_VALUES = {"established", "refuted", "unestablished"}


def _require_evidence_binding(value: Any, field_name: str) -> tuple[str, ...]:
    if not isinstance(value, Mapping):
        raise ProofContractDenied(f"{field_name}_basis_invalid")

    status = value.get("evidence_status")
    if status is not None and status not in _EVIDENCE_ELEMENT_STATUS_VALUES:
        raise ProofContractDenied(f"{field_name}_status_invalid")

    return _require_reference_list(
        value.get("evidence_references"),
        field_name,
    )


def _validate_contract(
    request: ExecutionRequest,
    requirements: Mapping[str, Any],
    trusted_state_fingerprint: str,
) -> str:
    contract = request.action_safety_proof.proof_contract
    if contract.get("contract_version") != "3.0":
        raise ProofContractDenied("proof_contract_version_invalid")

    expected_binding = requirements["action_binding"]
    if contract.get("action_binding") != expected_binding:
        raise ProofContractDenied("proof_contract_action_binding_mismatch")

    supplied_state = _require_sha256(
        contract.get("state_fingerprint"), "proof_contract_state_fingerprint"
    )
    trusted_state = _require_sha256(
        trusted_state_fingerprint, "trusted_state_fingerprint"
    )
    if supplied_state != trusted_state:
        raise ProofContractDenied("proof_contract_stale_state")

    expected_digest = requirements_digest(requirements)
    supplied_digest = _require_sha256(
        contract.get("requirements_digest"), "proof_contract_requirements_digest"
    )
    if supplied_digest != expected_digest:
        raise ProofContractDenied("proof_contract_requirements_mismatch")

    required_route = requirements.get("required_decision_route")
    if required_route is not None and request.decision_route.value != required_route:
        raise ProofContractDenied("proof_contract_required_route_mismatch")

    return expected_digest


def _validate_exact_evidence_elements(
    supplied: Any,
    required_elements: list[str],
    obligation_name: str,
) -> tuple[str, ...]:
    if not isinstance(supplied, Mapping):
        raise ProofContractDenied(f"{obligation_name}_basis_missing")

    required = set(required_elements)
    actual = set(supplied.keys())

    missing = required - actual
    if missing:
        first = sorted(missing)[0]
        raise ProofContractDenied(f"{obligation_name}_{first}_basis_missing")

    unexpected = actual - required
    if unexpected:
        raise ProofContractDenied(f"{obligation_name}_unexpected_evidence_element")

    for element in required_elements:
        _require_evidence_binding(
            supplied.get(element),
            f"{obligation_name}_{element}",
        )
    return tuple(required_elements)


def _validate_basis(
    request: ExecutionRequest,
    requirements: Mapping[str, Any],
) -> dict[str, tuple[str, ...]]:
    basis = request.action_safety_proof.proof_basis
    verified: dict[str, tuple[str, ...]] = {}

    obligation_names = {
        item["name"]
        for item in requirements["required_proof_obligations"]
    }
    expected_top_level = set(obligation_names)

    viability = requirements["viability"]
    if viability.get("required"):
        expected_top_level.add("viability")

    actual_top_level = set(basis.keys())
    missing_top_level = expected_top_level - actual_top_level
    if missing_top_level:
        first = sorted(missing_top_level)[0]
        raise ProofContractDenied(f"{first}_basis_missing")

    unexpected_top_level = actual_top_level - expected_top_level
    if unexpected_top_level:
        raise ProofContractDenied("proof_basis_unexpected_obligation")

    for obligation in requirements["required_proof_obligations"]:
        name = obligation["name"]
        verified[name] = _validate_exact_evidence_elements(
            basis.get(name),
            obligation["required_evidence_elements"],
            name,
        )

    if viability.get("required"):
        state_name = request.action_safety_proof.proof_status.viability.value
        allowed_states = set(viability.get("allowed_execution_states", []))
        if state_name not in allowed_states:
            raise ProofContractDenied("viability_state_not_execution_eligible")

        elements_by_state = viability.get("evidence_elements_by_state", {})
        required_elements = elements_by_state.get(state_name)
        if not isinstance(required_elements, list) or not required_elements:
            raise ProofContractDenied("viability_evidence_requirements_missing")

        verified["viability"] = _validate_exact_evidence_elements(
            basis.get("viability"),
            required_elements,
            "viability",
        )

    return verified


def _receipt_map(request: ExecutionRequest) -> dict[tuple[str, str], Mapping[str, str]]:
    out: dict[tuple[str, str], Mapping[str, str]] = {}
    for receipt in request.action_safety_proof.canonical_detail_receipts:
        key = (receipt["task"], receipt["detail"])
        if key in out:
            raise ProofContractDenied("canonical_detail_receipt_duplicate")
        out[key] = receipt
    return out


def _required_details(
    request: ExecutionRequest,
    requirements: Mapping[str, Any],
) -> list[dict[str, str]]:
    """Return every canonical detail the system requires before execution.

    A detail selected by ``canonical_context_by_obligation`` is part of the
    proof path, not optional model guidance.  Its receipt proves that the
    system-selected current rule was actually delivered before the action.
    Additional unconditional and state-conditional canonical requirements are
    merged into the same set.
    """

    ordered: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(task: Any, detail: Any) -> None:
        if not isinstance(task, str) or not isinstance(detail, str):
            raise ProofContractDenied("required_canonical_detail_invalid")
        key = (task, detail)
        if key in seen:
            return
        seen.add(key)
        ordered.append({"task": task, "detail": detail})

    for item in requirements.get("canonical_context_by_obligation", {}).values():
        add(item.get("task"), item.get("detail"))

    for item in requirements.get("required_canonical_details", []):
        add(item.get("task"), item.get("detail"))

    if request.action_safety_proof.proof_status.viability is Viability.LOSS_UNAVOIDABLE:
        for item in requirements["viability"].get("conditional_requirements", []):
            if item.get("when") == "viability == loss_unavoidable":
                add(item.get("task"), item.get("canonical_detail"))

    return ordered


def _verify_canonical_details(
    authority_root: str,
    request: ExecutionRequest,
    requirements: Mapping[str, Any],
) -> tuple[str, ...]:
    receipts = _receipt_map(request)
    verified: list[str] = []

    for expected in _required_details(request, requirements):
        key = (expected["task"], expected["detail"])
        receipt = receipts.get(key)
        if receipt is None:
            raise ProofContractDenied("required_canonical_detail_receipt_missing")

        try:
            current = deliver_detail(
                authority_root,
                task=expected["task"],
                detail=expected["detail"],
            )
        except (ContextDenied, OSError, ValueError) as exc:
            raise ProofContractDenied("required_canonical_detail_unavailable") from exc

        for field in (
            "route_sha256",
            "authority_snapshot_sha256",
            "owner_sha256",
            "detail_sha256",
        ):
            if receipt.get(field) != current.get(field):
                raise ProofContractDenied("canonical_detail_receipt_stale_or_invalid")

        verified.append(f'{expected["task"]}:{expected["detail"]}')

    return tuple(verified)


def verify_execution_proof(
    authority_root: str,
    request: ExecutionRequest,
    *,
    trusted_state_fingerprint: str,
) -> ProofValidation:
    """Verify proof structure, binding, freshness and canonical receipts."""

    requirements = determine_proof_requirements(request.action)
    expected_digest = _validate_contract(
        request,
        requirements,
        trusted_state_fingerprint,
    )
    verified_elements = _validate_basis(request, requirements)
    verified_details = _verify_canonical_details(authority_root, request, requirements)

    return ProofValidation(
        action_binding=dict(requirements["action_binding"]),
        state_fingerprint=trusted_state_fingerprint,
        requirements_digest=expected_digest,
        verified_evidence_elements=verified_elements,
        verified_canonical_details=verified_details,
    )
