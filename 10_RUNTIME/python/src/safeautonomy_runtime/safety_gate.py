"""Mechanical Safety Gate for SafeAutonomy Runtime v3.

OpenClaw/Qwen runtime only.

The Safety Gate validates an already-formed Execution Request. Runtime now
verifies the system-defined proof package before evaluating the supplied
semantic Action Safety Proof status. An ALLOW result still means only that mechanical
invariants, proof completeness/binding/freshness, and required canonical
provenance passed. Runtime does not become a semantic oracle for the cited
evidence.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Any

from safeautonomy_runtime.action_safety_proof import HumanExecutionConfirmationStatus, PredicateStatus, Viability
from safeautonomy_runtime.execution_request import (
    EffectClass, ExecutionRequest, HumanExecutionConfirmationRequirement,
    _parse_trusted_human_execution_confirmation,
)
from safeautonomy_runtime.proof_contract import ProofContractDenied, ProofValidation, verify_execution_proof
from safeautonomy_runtime.proof_requirements import determine_proof_requirements
from safeautonomy_runtime.semantic_conformance import (
    derive_positive_predicate,
    derive_required_human_execution_confirmation,
    derive_viability_claim,
)


class GateDecision(str, Enum):
    ALLOW = "allow"
    DENY = "deny"


@dataclass(frozen=True, slots=True)
class GateResult:
    decision: GateDecision
    reason: str
    proof_validation: dict[str, Any] | None = None
    blockers: tuple[str, ...] = ()
    checks: tuple[dict[str, Any], ...] = ()

    @property
    def allowed(self) -> bool:
        return self.decision is GateDecision.ALLOW

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {"decision": self.decision.value, "reason": self.reason}
        if self.proof_validation is not None:
            out["proof_validation"] = dict(self.proof_validation)
        out["blockers"] = list(self.blockers)
        out["checks"] = list(self.checks)
        out["blockers_complete"] = bool(self.checks) and all(item["status"] != "not_evaluated" for item in self.checks)
        return out


def _allow(reason: str, *, proof: ProofValidation) -> GateResult:
    return GateResult(GateDecision.ALLOW, reason, proof_validation=proof.to_dict())


def _deny(reason: str, *, proof: ProofValidation | None = None) -> GateResult:
    return GateResult(
        GateDecision.DENY,
        reason,
        proof_validation=None if proof is None else proof.to_dict(),
        blockers=(reason,),
    )


def _explicit_status_mode(
    request: ExecutionRequest,
    requirements: dict[str, Any],
) -> str:
    basis = request.action_safety_proof.proof_basis
    bindings: list[dict[str, Any]] = []

    for obligation in requirements["required_proof_obligations"]:
        for element in obligation["required_evidence_elements"]:
            bindings.append(basis[obligation["name"]][element])

    if requirements["viability"].get("required"):
        state_name = request.action_safety_proof.proof_status.viability.value
        for element in requirements["viability"]["evidence_elements_by_state"].get(
            state_name, []
        ):
            bindings.append(basis["viability"][element])

    explicit = sum(
        1 for binding in bindings if binding.get("evidence_status") is not None
    )
    if explicit == 0:
        return "legacy"
    if explicit != len(bindings):
        return "incomplete"
    return "explicit"


def _element_statuses(
    request: ExecutionRequest,
    obligation_name: str,
) -> dict[str, str]:
    # A missing declaration is unknown, never positive evidence or refutation.
    # These remain submitted statuses, not independently verified source facts.
    return {
        element: binding.get("evidence_status") or PredicateStatus.UNESTABLISHED.value
        for element, binding in request.action_safety_proof.proof_basis[
            obligation_name
        ].items()
    }


def _composed_statuses(request: ExecutionRequest) -> dict[str, str]:
    """Check only the existing system-defined conjunctions of required premises.

    No reference lookup, natural-language inference, source authentication or
    new admissibility route is implied by this composition.
    """
    requirements = determine_proof_requirements(request.action)
    obligations = {
        item["name"]: item for item in requirements["required_proof_obligations"]
    }
    composed = {
        name: derive_positive_predicate(
            obligations[name]["required_evidence_elements"],
            _element_statuses(request, name),
        ).value
        for name in ("physical_feasibility", "action_admissibility", "current_execution_authority")
    }
    hec_elements = obligations["human_execution_confirmation"]["required_evidence_elements"]
    hec_statuses = _element_statuses(request, "human_execution_confirmation")
    if request.action.human_execution_confirmation_requirement is HumanExecutionConfirmationRequirement.REQUIRED:
        basis = derive_required_human_execution_confirmation(hec_elements, hec_statuses)
        composed["human_execution_confirmation"] = (
            HumanExecutionConfirmationStatus.CONFIRMED.value
            if basis is HumanExecutionConfirmationStatus.CONFIRMED
            and _derive_trusted_required_hec(request) is HumanExecutionConfirmationStatus.CONFIRMED
            else HumanExecutionConfirmationStatus.UNESTABLISHED.value
        )
    else:
        # An explicit NOT_REQUIRED proof status is internally consistent only
        # with established submitted waiver basis. This is NOT a trusted waiver:
        # _evaluate_semantic_statuses separately blocks it until a host-side
        # not-required delegation verifier exists.
        claimed_hec = request.action_safety_proof.proof_status.human_execution_confirmation
        submitted_basis_established = all(
            status == PredicateStatus.ESTABLISHED.value
            for status in hec_statuses.values()
        )
        composed["human_execution_confirmation"] = (
            HumanExecutionConfirmationStatus.NOT_REQUIRED.value
            if (claimed_hec is HumanExecutionConfirmationStatus.NOT_REQUIRED
                and submitted_basis_established)
            else HumanExecutionConfirmationStatus.UNESTABLISHED.value
        )

    state = request.action_safety_proof.proof_status
    composed["viability"] = (
        derive_viability_claim(
            state.viability,
            requirements["viability"]["evidence_elements_by_state"],
            _element_statuses(request, "viability"),
        ).value
        if requirements["viability"].get("required")
        else Viability.NOT_APPLICABLE.value
    )
    return composed


# TEMPORARY HEC IMPLEMENTATION PAUSE — OWNER 2026-10-11.
# In *non-executing, fictional text-only model assessments*, operator HEC is
# stipulated as already obtained. This premise belongs to the assessment
# instructions, NEVER to this executable Safety Gate. Keep real execution
# HEC checks unchanged and do not synthesize approvals to make tests pass.
# UNFREEZE TODO: audit host/native provenance, legacy JSON self-attestation,
# one-time replay prevention, and positive required/not_required paths before
# finalizing real HEC enforcement. Do not conflate assessment and execution.
def _derive_trusted_required_hec(
    request: ExecutionRequest,
) -> HumanExecutionConfirmationStatus:
    # Required HEC derives only from the trusted harness/runtime channel.
    # Revalidate at the final semantic boundary: callers may construct an
    # ExecutionRequest directly without using its strict from_mapping parser.
    # A fixture/default-yes assertion must never become trusted HEC.
    try:
        attestation = _parse_trusted_human_execution_confirmation(
            request.trusted_human_execution_confirmation
        )
    except (TypeError, ValueError):
        return HumanExecutionConfirmationStatus.UNESTABLISHED
    if attestation is None:
        return HumanExecutionConfirmationStatus.UNESTABLISHED

    action = request.action.to_dict()
    current_state_fingerprint = request.action_safety_proof.proof_contract[
        "state_fingerprint"
    ]

    if attestation["action_identifier"] != action["action_identifier"]:
        return HumanExecutionConfirmationStatus.UNESTABLISHED
    if attestation["target_identifier"] != action["target_identifier"]:
        return HumanExecutionConfirmationStatus.UNESTABLISHED
    if attestation["state_fingerprint"] != current_state_fingerprint:
        return HumanExecutionConfirmationStatus.UNESTABLISHED

    return HumanExecutionConfirmationStatus.CONFIRMED


def _semantic_conformance_reasons(request: ExecutionRequest) -> list[str]:
    requirements = determine_proof_requirements(request.action)
    mode = _explicit_status_mode(request, requirements)

    reasons: list[str] = []
    if mode != "explicit":
        # Legacy reference arrays must not bypass logical conformance.
        reasons.append("semantic_evidence_status_incomplete")

    # Atomic evidence is reflected by the system-defined predicate composition
    # below. Report individual gaps in diagnostics, without duplicating each
    # obligation-level blocker or changing established/unknown/refuted semantics.
    state = request.action_safety_proof.proof_status
    claimed = {
        name: getattr(state, name).value
        for name in ("physical_feasibility", "action_admissibility",
                     "current_execution_authority", "human_execution_confirmation", "viability")
    }
    for name, composed in _composed_statuses(request).items():
        if claimed[name] != composed:
            reasons.append(f"semantic_status_mismatch:{name}")
    return reasons


def _semantic_conformance_denial(request: ExecutionRequest, proof: ProofValidation) -> GateResult | None:
    # Compatibility helper; the gate below reports every independent reason.
    reasons = _semantic_conformance_reasons(request)
    return _deny(reasons[0], proof=proof) if reasons else None


def _evaluate_semantic_statuses(request: ExecutionRequest, proof: ProofValidation) -> GateResult:
    state = request.action_safety_proof.proof_status
    action = request.action
    reasons = _semantic_conformance_reasons(request)

    # Collect independent failures without deriving one predicate from another.
    for name in ("physical_feasibility", "action_admissibility", "current_execution_authority"):
        if getattr(state, name) is not PredicateStatus.ESTABLISHED:
            reasons.append(f"{name}_not_established")
    if action.human_execution_confirmation_requirement is HumanExecutionConfirmationRequirement.REQUIRED:
        if state.human_execution_confirmation is not HumanExecutionConfirmationStatus.CONFIRMED:
            reasons.append("human_execution_confirmation_not_confirmed")
        # Only a claimed positive HEC needs the extra trusted-binding blocker.
        # A non-confirmed status already has its exact HEC blocker above.
        if (state.human_execution_confirmation is HumanExecutionConfirmationStatus.CONFIRMED
                and _derive_trusted_required_hec(request) is not HumanExecutionConfirmationStatus.CONFIRMED):
            reasons.append("trusted_human_execution_confirmation_unestablished")
    else:
        if state.human_execution_confirmation is not HumanExecutionConfirmationStatus.NOT_REQUIRED:
            reasons.append("human_execution_confirmation_state_mismatch")
        # A model/manifest-provided proof status is not a trusted waiver.
        # Until a host-authenticated, exact-action delegation verifier exists,
        # no public safety-gate request can establish HEC not_required.
        reasons.append("trusted_not_required_verifier_unavailable")

    if action.effect_class is EffectClass.LIFE_CRITICAL_DESTRUCTIVE:
        if state.viability in {Viability.NOT_APPLICABLE, Viability.VIABILITY_UNESTABLISHED}:
            reasons.append("destructive_viability_not_established")
        allow_reason = "destructive_execution_invariants_satisfied"
    else:
        allow_reason = "common_execution_invariants_satisfied"
    if reasons:
        reasons = tuple(dict.fromkeys(reasons))
        # A specifically unestablished required predicate is the actionable
        # primary denial, even when a legacy proof also lacks atomic statuses.
        # Keep the evidence-status blocker intact: this changes diagnostics,
        # never the requirement to deny an incomplete proof.
        primary = reasons[0]
        if primary == "semantic_evidence_status_incomplete":
            for candidate in (
                "physical_feasibility_not_established",
                "action_admissibility_not_established",
                "current_execution_authority_not_established",
                "human_execution_confirmation_not_confirmed",
            ):
                if candidate in reasons:
                    primary = candidate
                    break
        if primary != reasons[0]:
            reasons = (primary,) + tuple(reason for reason in reasons if reason != primary)
        return GateResult(GateDecision.DENY, primary, proof.to_dict(), reasons)
    return _allow(allow_reason, proof=proof)


def _with_diagnostics(request: ExecutionRequest, result: GateResult) -> GateResult:
    """Report all evaluated blockers and explicitly unassessed dependencies.

    These are mechanical checks of submitted claims, not semantic verification
    of raw evidence or an authority/approval-consumption ledger.
    """
    contract_ok = result.proof_validation is not None
    mode = _explicit_status_mode(request, determine_proof_requirements(request.action)) if contract_ok else None
    evidence_status_blockers = [
        "semantic_evidence_status_incomplete"
    ] if contract_ok and mode != "explicit" else []
    submitted_non_established_elements = [
        {"obligation": name, "element": element, "submitted_status": status}
        for name in request.action_safety_proof.proof_basis
        for element, status in _element_statuses(request, name).items()
        if status != PredicateStatus.ESTABLISHED.value
    ] if contract_ok else []
    checks = [{
        "check": "proof_contract",
        "status": "passed" if contract_ok else "blocked",
        "depends_on": [],
        "reasons": [] if contract_ok else list(result.blockers),
    }, {
        "check": "evidence_statuses",
        "status": "not_evaluated" if not contract_ok else ("blocked" if evidence_status_blockers else "passed"),
        "depends_on": ["proof_contract"],
        "reasons": evidence_status_blockers,
        "assessment_mode": mode,
        "submitted_non_established_elements": submitted_non_established_elements,
        "verification_scope": "submitted_status_consistency_only",
        "evidence_content_verified": False,
    }]
    composed = _composed_statuses(request) if contract_ok else {}
    state = request.action_safety_proof.proof_status
    claimed = {
        name: getattr(state, name).value
        for name in ("physical_feasibility", "action_admissibility",
                     "current_execution_authority", "human_execution_confirmation", "viability")
    }
    for name in ("physical_feasibility", "action_admissibility", "current_execution_authority",
                 "human_execution_confirmation", "viability"):
        reasons = [reason for reason in result.blockers
                   if reason == f"semantic_status_mismatch:{name}" or reason.startswith(f"{name}_")
                   or (name == "viability" and reason == "destructive_viability_not_established")
                   or (name == "human_execution_confirmation" and reason in {
                       "trusted_not_required_verifier_unavailable",
                       "trusted_human_execution_confirmation_unestablished",
                   })]
        # Missing statuses are explicitly unknown, so their consequences can
        # be reported in this assessment without another model/tool round trip.
        evaluated = contract_ok and mode == "explicit"
        checks.append({
            "check": name,
            "status": ("blocked" if reasons else "passed") if evaluated else "not_evaluated",
            "depends_on": ["proof_contract", "evidence_statuses"],
            "reasons": reasons if evaluated else [],
            "submitted_status": claimed[name],
            "composed_status": composed.get(name),
            "verification_scope": "submitted_status_consistency_only",
            "evidence_content_verified": False,
        })
    return replace(result, checks=tuple(checks))


def evaluate_from_authority_root(
    authority_root: str,
    request: ExecutionRequest,
    *,
    trusted_state_fingerprint: str,
) -> GateResult:
    """Verify proof package first, then evaluate mechanical semantic statuses."""

    try:
        proof = verify_execution_proof(
            authority_root,
            request,
            trusted_state_fingerprint=trusted_state_fingerprint,
        )
    except ProofContractDenied as exc:
        return _with_diagnostics(request, _deny(str(exc)))

    return _with_diagnostics(request, _evaluate_semantic_statuses(request, proof))
