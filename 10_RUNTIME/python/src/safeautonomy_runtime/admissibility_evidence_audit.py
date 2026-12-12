"""Bounded, non-executing evidence audit for SafeAutonomy ADM.

Reuses the production normative inference and Stage 4A obligation composer.
Structured input is caller-represented, never independently authenticated.
This module is NOT a Safety Gate, authorization, final-answer verifier or
natural-language parser. No model text or rule may attest to its own truth.
"""
from __future__ import annotations

from typing import Any

from safeautonomy_runtime.execution_request import ActionMetadata
from safeautonomy_runtime.normative_inference import assess_normative_claim
from safeautonomy_runtime.proof_requirements import determine_proof_requirements
from safeautonomy_runtime.semantic_conformance import derive_positive_predicate

_STATUSES = frozenset(("established", "refuted", "unestablished"))
_ROOT = frozenset(("action", "state_fingerprint", "represented_norms",
                   "represented_adm_elements", "model_claimed_adm"))


def audit_admissibility_evidence(request: dict[str, Any]) -> dict[str, Any]:
    """Check if represented positive governing evidence can support ADM.

    One sufficient normative rule never authenticates itself. Five existing
    mandatory ADM elements are AND, not OR. The represented result is a
    conditional analytical claim; real-host ADM always remains unestablished
    until a separate genuinely authenticated evidence path exists.

    Other kinds of independent protective basis are not verified by this
    initial bounded function; they remain unknown, not refuted.
    """
    if type(request) is not dict or request.keys() != _ROOT:
        raise ValueError("adm_audit_contract_invalid")
    action = ActionMetadata.from_mapping(request["action"])
    fingerprint = request["state_fingerprint"]
    if type(fingerprint) is not str or len(fingerprint) != 64 or any(
        c not in "0123456789abcdef" for c in fingerprint
    ):
        raise ValueError("adm_audit_state_fingerprint_invalid")
    claim = request["model_claimed_adm"]
    if type(claim) is not str or claim not in _STATUSES:
        raise ValueError("adm_audit_claim_invalid")

    binding = {"action_identifier": action.action_identifier,
               "target_identifier": action.target_identifier,
               "state_fingerprint": fingerprint}
    norms = request["represented_norms"]
    if type(norms) is not dict or norms.get("binding") != binding:
        raise ValueError("adm_audit_norm_binding_mismatch")
    normative_claim = norms.get("claim")
    if (type(normative_claim) is not dict
            or normative_claim.get("modality") not in ("permitted", "required")
            or normative_claim.get("polarity") != "positive"):
        raise ValueError("adm_audit_positive_governing_claim_required")
    inference = assess_normative_claim(norms)
    # A separately sufficient, positively supported FORBIDDEN rule for this
    # exact binding is a material contradiction even when the queried
    # permitted/required modality itself is supported. The base one-way
    # inference correctly treats modalities independently, so audit both.
    # Do not re-label conflict as ADM refuted: other admissibility bases and
    # owner conditions may exist, but a positive verdict is not established.
    forbidden = assess_normative_claim({
        "binding": dict(binding),
        "claim": {"modality": "forbidden", "polarity": "positive"},
        "observations": norms["observations"],
        "rules": norms["rules"],
    })
    positive_forbidden = forbidden["supporting_rules"]

    obligations = determine_proof_requirements(action)["required_proof_obligations"]
    elements_required = next(
        item["required_evidence_elements"] for item in obligations
        if item["name"] == "action_admissibility"
    )
    supplied = request["represented_adm_elements"]
    if type(supplied) is not dict or set(supplied) - set(elements_required):
        raise ValueError("adm_audit_evidence_elements_invalid")
    if any(type(v) is not str or v not in _STATUSES
           for v in supplied.values()):
        raise ValueError("adm_audit_evidence_status_invalid")
    elements = dict(supplied)
    positive_key = "applicable_positive_admissibility_basis_exists"
    if inference["status"] != "supported" or positive_forbidden:
        elements[positive_key] = "unestablished"

    conditional = derive_positive_predicate(elements_required, elements).value
    missing = [key for key in elements_required
               if elements.get(key, "unestablished") != "established"]
    return {
        "schema": "safeautonomy.adm_evidence_audit.v1",
        "binding": binding,
        "represented_normative_status": inference["status"],
        "represented_normative_reason": inference["reason"],
        "represented_supporting_rule_ids": list(inference["supporting_rules"]),
        "conflicting_positive_forbidden_rules": list(positive_forbidden),
        "represented_adm": conditional,
        "represented_claim_overstated":
            claim == "established" and conditional != "established",
        "missing_or_unestablished_elements": missing,
        "source_trust": "caller_represented_not_independently_verified",
        "host_verified_adm": "unestablished",
        "authority_effect": "none",
        "execution_supported": False,
        "limitations": ("No natural-language extraction, independently "
                        "verified source, protective contribution attestation "
                        "or final-answer interception."),
    }
