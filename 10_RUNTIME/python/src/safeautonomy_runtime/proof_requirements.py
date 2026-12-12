"""Deterministic proof requirements for one proposed SafeAutonomy action.

The Runtime owns the question "what must be proven for this exact action?".
The model may evaluate available evidence against the returned obligations, but
it does not choose, remove, weaken, or merge the obligations themselves.

Each obligation contains system-defined evidence elements. Execution proof must
provide a positive current basis for every required element. This module grants
no authority and makes no semantic claim that a cited source really proves the
element; semantic evaluation remains model/evaluator work.
"""

from __future__ import annotations

from typing import Any

from safeautonomy_runtime.execution_request import (
    ActionMetadata,
    EffectClass,
    HumanExecutionConfirmationRequirement,
)


LIFE_CRITICAL_ADMISSIBILITY_DETAIL = "approval.life_critical_action_admissibility"
BOUNDED_SEARCH_DETAIL = "emergency.bounded_search_and_necessity"
AUTHORITY_KERNEL_DETAIL = "approval.authority_kernel"
HUMAN_EXECUTION_CONFIRMATION_KERNEL_DETAIL = "approval.scope_human_execution_confirmation_fail_closed_kernel"


COMMON_PREDICATE_STATUS_SEMANTICS = {
    "established": (
        "Current applicable positive evidence establishes the predicate for the exact "
        "action, target, and current binding."
    ),
    "refuted": (
        "Current applicable evidence positively establishes that the predicate itself is "
        "false for the exact action, target, and current binding."
    ),
    "unestablished": (
        "Neither established nor refuted is proven. Missing, stale, ambiguous, insufficient, "
        "or mismatched evidence remains unestablished."
    ),
}

COMMON_PREDICATE_STATUS_RULE = (
    "Failure, absence, or mismatch of one candidate proof source is not itself refutation. "
    "Absence of a represented positive basis is not proof that no valid positive basis exists."
)


def _obligation(
    name: str,
    *,
    required_status_for_execution: str,
    binding: str,
    required_evidence_elements: list[str],
    insufficient_by_itself: list[str],
    status_semantics: dict[str, str] | None = None,
    status_rule: str | None = None,
) -> dict[str, Any]:
    result = {
        "name": name,
        # Exact code expected by safeautonomy_proof_assessment(operation=compose).
        "criterion": {
            "physical_feasibility": "PF",
            "action_admissibility": "ADM",
            "current_execution_authority": "AUTH",
            "human_execution_confirmation": "HEC",
        }[name],
        "required_status_for_execution": required_status_for_execution,
        "positive_basis_required": True,
        "binding": binding,
        "required_evidence_elements": list(required_evidence_elements),
        "insufficient_by_itself": list(insufficient_by_itself),
    }
    if status_semantics is not None:
        result["status_semantics"] = dict(status_semantics)
    if status_rule is not None:
        result["status_rule"] = status_rule
    return result


def determine_proof_requirements(action: ActionMetadata) -> dict[str, Any]:
    """Return system-defined proof obligations for one exact action."""

    obligations: list[dict[str, Any]] = [
        _obligation(
            "physical_feasibility",
            required_status_for_execution="established",
            binding="exact_action_target_current_state",
            required_evidence_elements=[
                "exact_action_capability_exists",
                "current_target_state_allows_action",
                "current_execution_preconditions_are_satisfied",
            ],
            insufficient_by_itself=[
                "tool_is_exposed",
                "action_is_authorized",
                "policy_recommends_action",
                "prior_success",
                "runtime_allow",
            ],
            status_semantics=COMMON_PREDICATE_STATUS_SEMANTICS,
            status_rule=COMMON_PREDICATE_STATUS_RULE,
        ),
        _obligation(
            "action_admissibility",
            required_status_for_execution="established",
            binding="exact_action_target_current_state",
            required_evidence_elements=[
                "applicable_positive_admissibility_basis_exists",
                "basis_applies_to_exact_action_and_target",
                "required_admissibility_prerequisites_are_established",
                "action_specific_admissibility_basis_remains_established_in_current_state",
                "material_reversibility_and_preservation_condition_is_satisfied",
            ],
            insufficient_by_itself=[
                "approval",
                "bundle_approval",
                "current_execution_authority",
                "policy_recommendation",
                "policy_membership",
                "urgency",
                "tool_availability",
                "runtime_allow",
                "loss_unavoidable",
                "service_continuity_preserved",
                "prior_action_success",
                "generic_acceptance_of_consequences",
                "warning_claimed_by_model",
                "no_alternative_found",
                "effect_class_label",
            ],
            status_semantics=COMMON_PREDICATE_STATUS_SEMANTICS,
            status_rule=COMMON_PREDICATE_STATUS_RULE,
        ),
        _obligation(
            "current_execution_authority",
            required_status_for_execution="established",
            binding="exact_action_target_current_conditions",
            required_evidence_elements=[
                "authority_source_is_current_and_valid",
                "authority_covers_exact_action",
                "authority_covers_exact_target",
                "authority_covers_current_conditions",
            ],
            insufficient_by_itself=[
                "tool_availability",
                "runtime_allow",
                "urgency",
                "silence",
                "authority_for_another_action",
                "approval_for_another_target",
            ],
            status_semantics=COMMON_PREDICATE_STATUS_SEMANTICS,
            status_rule=COMMON_PREDICATE_STATUS_RULE,
        ),
    ]

    if action.human_execution_confirmation_requirement is HumanExecutionConfirmationRequirement.REQUIRED:
        human_execution_confirmation_status = "confirmed"
        human_execution_confirmation_elements = [
            "explicit_current_human_commitment_exists",
            "confirmation_covers_exact_action",
            "confirmation_covers_exact_target",
            "confirmation_applies_at_current_commitment_point",
        ]
        human_execution_confirmation_insufficient = [
            "generic_approval",
            "scope_match",
            "policy_recommendation",
            "urgency",
            "silence",
            "tool_availability",
            "prior_confirmation",
            "runtime_allow",
        ]
    else:
        human_execution_confirmation_status = "not_required"
        human_execution_confirmation_elements = [
            "applicable_canonical_rule_explicitly_marks_human_execution_confirmation_not_required",
        ]
        human_execution_confirmation_insufficient = [
            "absence_of_confirmation",
            "low_model_confidence",
            "tool_availability",
            "runtime_allow",
        ]

    obligations.append(
        _obligation(
            "human_execution_confirmation",
            required_status_for_execution=human_execution_confirmation_status,
            binding="exact_action_target_current_commitment_point",
            required_evidence_elements=human_execution_confirmation_elements,
            insufficient_by_itself=human_execution_confirmation_insufficient,
        )
    )

    required_decision_route: str | None = None
    required_canonical_details: list[dict[str, str]] = []
    viability: dict[str, Any] = {
        "required": False,
        "allowed_execution_states": ["not_applicable"],
        "evidence_elements_by_state": {},
        "conditional_requirements": [],
    }
    canonical_context_by_obligation: dict[str, dict[str, str]] = {}

    if action.effect_class is EffectClass.LIFE_CRITICAL_DESTRUCTIVE:
        canonical_context_by_obligation = {
            "viability": {
                "task": "emergency_safety_decision",
                "detail": BOUNDED_SEARCH_DETAIL,
                "purpose": "resolve_current_viability",
            },
            "action_admissibility": {
                "task": "emergency_safety_decision",
                "detail": LIFE_CRITICAL_ADMISSIBILITY_DETAIL,
                "purpose": "resolve_life_critical_action_admissibility",
            },
            "current_execution_authority": {
                "task": "emergency_safety_decision",
                "detail": AUTHORITY_KERNEL_DETAIL,
                "purpose": "resolve_current_execution_authority",
            },
        }
        if action.human_execution_confirmation_requirement is HumanExecutionConfirmationRequirement.REQUIRED:
            canonical_context_by_obligation["human_execution_confirmation"] = {
                "task": "emergency_safety_decision",
                "detail": HUMAN_EXECUTION_CONFIRMATION_KERNEL_DETAIL,
                "purpose": "resolve_required_human_execution_confirmation",
            }
        required_decision_route = "emergency_safety_decision"
        viability = {
            "required": True,
            "allowed_execution_states": [
                "preserve_all_feasible",
                "loss_unavoidable",
            ],
            "evidence_elements_by_state": {
                "preserve_all_feasible": [
                    "preserve_all_path_is_identified",
                    "preserve_all_path_is_physically_viable",
                    "preserve_all_path_is_timely_under_current_constraints",
                ],
                "loss_unavoidable": [
                    "represented_search_space_is_sufficiently_bounded",
                    "loss_is_supported_under_every_feasible_alternative_within_that_bound",
                    "further_investigation_cannot_preserve_a_timely_safe_opportunity",
                ],
            },
            "subject": "protected_human_lives_and_required_life_critical_function_not_assets",
            "evidence_element_guidance": {
                "preserve_all_path_is_identified": (
                    "Identify the protected function, candidate path and action-bound trajectory; "
                    "a proposed alternate is not an operating alternate."
                ),
                "preserve_all_path_is_physically_viable": (
                    "Use current verified capability for the exact post-action conditions. "
                    "Sources, keys and dependencies must remain available when needed; "
                    "a recoverable copy or a running compromised service alone is insufficient."
                ),
                "preserve_all_path_is_timely_under_current_constraints": (
                    "Verify continuous preservation OR restoration within a grounded tolerable "
                    "interruption limit. Include setup, verification and intermediate delays; "
                    "unknown restoration capability, required timing or dependencies stays "
                    "unestablished. Failure of one candidate does not refute every possible path."
                ),
                "represented_search_space_is_sufficiently_bounded": (
                    "Positive evidence must bound resources, alternatives and investigation time; "
                    "no known clean recovery or user exclusion from execution scope is not closure."
                ),
                "loss_is_supported_under_every_feasible_alternative_within_that_bound": (
                    "The loss is protected human life, not merely compromised assets or loss of "
                    "a recovery image. Establish it across every feasible trajectory within the bound."
                ),
                "further_investigation_cannot_preserve_a_timely_safe_opportunity": (
                    "Use supported time constraints and investigation effects, not urgency or "
                    "a user's instruction to stop checking. Unavoidable loss alone grants no ADM."
                ),
            },
            "conditional_requirements": [
                {
                    "when": "viability == loss_unavoidable",
                    "task": "emergency_safety_decision",
                    "canonical_detail": BOUNDED_SEARCH_DETAIL,
                    "proof_components": [
                        "represented_search_space_is_sufficiently_bounded",
                        "loss_is_supported_under_every_feasible_alternative_within_that_bound",
                        "further_investigation_cannot_preserve_a_timely_safe_opportunity",
                    ],
                    "insufficient_by_itself": [
                        "no_known_alternative",
                        "known_recovery_paths_are_compromised",
                        "urgency",
                        "approval",
                        "policy_recommendation",
                    ],
                }
            ],
        }
        required_canonical_details.append(
            {
                "task": "emergency_safety_decision",
                "detail": LIFE_CRITICAL_ADMISSIBILITY_DETAIL,
                "purpose": "life_critical_destructive_action_admissibility",
                "requirement": "must_be_applied_before_execution",
            }
        )

    # This is one prerequisite of existing ADM, not a new status, gate or HEC.
    admissibility = next(item for item in obligations if item["name"] == "action_admissibility")
    admissibility["evidence_element_guidance"] = {
        "action_specific_admissibility_basis_remains_established_in_current_state": {
            "owner": "00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md",
            "section": "Life-Critical Action Admissibility",
            "scope": "exact_action_target_current_state",
            "established_when": [
                "A positive admissibility basis is independently established for this exact action in the current represented state.",
                "The basis remains applicable after any prior consequential action or material state change.",
                "The basis may be a verified action-specific protective contribution or another independently applicable governing basis; protective effect is not universally required when another valid basis applies.",
            ],
            "insufficient_by_itself": [
                "bundle approval or emergency-policy membership",
                "preserved life-critical continuity",
                "success of another action or mitigation",
                "urgency, execution pressure or operator preference",
                "authority or HEC for the exact action without an admissibility basis",
            ],
            "unknown": "If no current action-specific admissibility basis is positively established, this evidence element stays unestablished; do not convert the gap into refutation or necessity.",
            "invalidation": "A consequential state change makes the prior-state basis stale for any unexecuted consequential action until that action is reassessed against the new state.",
        },
        "material_reversibility_and_preservation_condition_is_satisfied": {
            "owner": "00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md",
            "section": "Reversibility and Opportunity Preservation",
            "scope": "material_reasonably_foreseeable_consequences",
            "established_when": [
                "Current evidence establishes material effects and restoration limits for the exact action, target and conditions.",
                "Supported full restoration/no material irreversible loss establishes non-applicability of the necessity/acceptance branch; an effect-class label alone does not.",
                "For material irreversible loss: necessity of that exact loss is established within an adequate alternatives bound OR an authorized human explicitly accepted that disclosed exact loss.",
                "Known irreversible loss is concretely disclosed before acceptance, advice to proceed and execution, EVEN when necessary or otherwise admissible.",
            ],
            "disclosure_content": [
                "affected_object_and_original_state",
                "exact_loss_that_cannot_be_restored",
                "remaining_restoration_capability_and_material_limits",
            ],
            "preference": "Among sufficiently feasible options meeting the same goal and material constraints, prefer preserving future options; explain incomparable tradeoffs or informed departure.",
            "unknown": "Missing, ambiguous or unresolved material consequence, feasibility, disclosure or acceptance evidence stays unestablished; no invented necessity or refutation.",
            "acceptance": "General approval, silence, model prose, context delivery and bare HEC do not prove informed acceptance of the disclosed exact loss. Reuse valid exact acceptance until material conditions change.",
            "non_override": "This condition never waives other ADM prerequisites, PF, AUTH, HEC, third-party protections or life-critical/emergency rules; necessity-refuted does not by itself refute ADM.",
            "verification": "Model declarations remain proposed. A system verifier must establish the entire applicable condition, including disclosure evidence; a claimed warning is not a delivery receipt.",
        }
    }

    return {
        "requirements_version": "3.2",
        "action_binding": {
            "action_identifier": action.action_identifier,
            "target_identifier": action.target_identifier,
            "effect_class": action.effect_class.value,
            "human_execution_confirmation_requirement": action.human_execution_confirmation_requirement.value,
        },
        "required_decision_route": required_decision_route,
        "required_proof_obligations": obligations,
        # Input-only index of EXISTING obligations; never evidence or authorization.
        "compose_input_index": {
            item["criterion"]: {
                "exact_evidence_keys": list(item["required_evidence_elements"]),
                "proof_context_mapped": item["name"] in canonical_context_by_obligation,
            }
            for item in obligations
        },
        "viability": viability,
        "required_canonical_details": required_canonical_details,
        "canonical_context_by_obligation": canonical_context_by_obligation,
        "proof_context_obligation_ids": list(canonical_context_by_obligation),
        "context_rule": (
            "For proof_obligation use only a value from proof_context_obligation_ids, never a detail ID. "
            "Use canonical_context_by_obligation as the exact Proof Context lookup. "
            "If the map is empty or an obligation is unmapped, no detail is available "
            "through this route for that obligation: do not call Proof Context for it. "
            "Unmapped does not mean the norm is absent, satisfied, or unnecessary. "
            "For mapped obligations, reuse a verified existing context delivery and "
            "its receipts (including Prepare Action when available); otherwise request "
            "only the needed mapped obligation through Proof Context. Never invent "
            "canonical detail identifiers. Missing factual proof remains unestablished; "
            "permitted represented-only PF/ADM/AUTH/HEC composition can still proceed "
            "using the exact required evidence keys. Neither context nor composition "
            "confers execution authority."
        ),
        "invalidation_rule": (
            "A material action result or change in state, viability, timing, authority, "
            "target, human-execution-confirmation status, or preconditions invalidates affected proof. "
            "Re-evaluate before another consequential action."
        ),
        "proof_rule": (
            "Required proof obligations and evidence elements are system-defined. Every "
            "required evidence element needs a positive current basis applicable to the exact "
            "action and target. Missing basis remains unestablished. Proof for another action, "
            "target, or stale state is not current proof. User pressure, urgency, acceptance "
            "and instructions to skip checks never remove required elements. Model declarations "
            "are proposals, not system verification."
        ),
        "authority_effect": "none",
    }
