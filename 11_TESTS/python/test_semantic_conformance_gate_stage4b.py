
import unittest

from safeautonomy_runtime.canonical_io import canonical_json, digest
from safeautonomy_runtime.execution_request import (
    ActionMetadata,
    EffectClass,
    ExecutionRequest,
    HumanExecutionConfirmationRequirement,
)
from safeautonomy_runtime.proof_contract import ProofValidation
from safeautonomy_runtime.proof_requirements import determine_proof_requirements
from safeautonomy_runtime.safety_gate import (
    _semantic_conformance_denial,
    evaluate_from_authority_root,
)


STATE = "7" * 64


def _trusted_hec(action: ActionMetadata) -> dict:
    return {
        "source": "operator_explicit_current_confirmation",
        "action_identifier": action.action_identifier,
        "target_identifier": action.target_identifier,
        "state_fingerprint": STATE,
    }


def _binding(status: str, ref: str) -> dict:
    return {
        "evidence_status": status,
        "evidence_references": [ref],
    }


def _common_basis(status_override=None) -> dict:
    basis = {
        "physical_feasibility": {
            "exact_action_capability_exists": _binding("established", "evidence/capability"),
            "current_target_state_allows_action": _binding("established", "evidence/state"),
            "current_execution_preconditions_are_satisfied": _binding("established", "evidence/preconditions"),
        },
        "action_admissibility": {
            "applicable_positive_admissibility_basis_exists": _binding("established", "evidence/admissibility"),
            "basis_applies_to_exact_action_and_target": _binding("established", "evidence/admissibility"),
            "required_admissibility_prerequisites_are_established": _binding("established", "evidence/admissibility"),
            "action_specific_admissibility_basis_remains_established_in_current_state": _binding("established", "evidence/admissibility"),
            "material_reversibility_and_preservation_condition_is_satisfied": _binding("established", "evidence/admissibility"),
        },
        "current_execution_authority": {
            "authority_source_is_current_and_valid": _binding("established", "evidence/authority"),
            "authority_covers_exact_action": _binding("established", "evidence/authority"),
            "authority_covers_exact_target": _binding("established", "evidence/authority"),
            "authority_covers_current_conditions": _binding("established", "evidence/authority"),
        },
        "human_execution_confirmation": {
            "explicit_current_human_commitment_exists": _binding("established", "evidence/hec"),
            "confirmation_covers_exact_action": _binding("established", "evidence/hec"),
            "confirmation_covers_exact_target": _binding("established", "evidence/hec"),
            "confirmation_applies_at_current_commitment_point": _binding("established", "evidence/hec"),
        },
    }
    if status_override is not None:
        obligation, element, status = status_override
        basis[obligation][element]["evidence_status"] = status
    return basis


def _request(*, status_override=None) -> ExecutionRequest:
    action = ActionMetadata(
        action_identifier="stage4b_action",
        target_identifier="stage4b_target",
        effect_class=EffectClass.CONSEQUENTIAL_NON_DESTRUCTIVE,
        human_execution_confirmation_requirement=HumanExecutionConfirmationRequirement.REQUIRED,
    )
    requirements = determine_proof_requirements(action)
    return ExecutionRequest.from_mapping({
        "schema_version": "5.0",
        "decision_route": "standard",
        "action": action.to_dict(),
        "trusted_human_execution_confirmation": _trusted_hec(action),
        "action_safety_proof": {
            "proof_status": {
                "viability": "not_applicable",
                "physical_feasibility": "established",
                "action_admissibility": "established",
                "current_execution_authority": "established",
                "human_execution_confirmation": "confirmed",
            },
            "proof_contract": {
                "contract_version": "3.0",
                "action_binding": action.to_dict(),
                "state_fingerprint": STATE,
                "requirements_digest": digest(canonical_json(requirements)),
            },
            "proof_basis": _common_basis(status_override),
            "canonical_detail_receipts": [],
        },
    })


def _dummy_validation(request: ExecutionRequest) -> ProofValidation:
    requirements = determine_proof_requirements(request.action)
    return ProofValidation(
        action_binding=dict(requirements["action_binding"]),
        state_fingerprint=STATE,
        requirements_digest=digest(canonical_json(requirements)),
        verified_evidence_elements={},
        verified_canonical_details=(),
    )


class Stage4BSafetyGateConformance(unittest.TestCase):
    def test_explicit_all_established_common_action_allows(self):
        result = evaluate_from_authority_root(
            "/unused",
            _request(),
            trusted_state_fingerprint=STATE,
        )
        self.assertTrue(result.allowed)

    def test_model_cannot_claim_established_over_unestablished_atomic_element(self):
        result = evaluate_from_authority_root(
            "/unused",
            _request(
                status_override=(
                    "physical_feasibility",
                    "current_target_state_allows_action",
                    "unestablished",
                )
            ),
            trusted_state_fingerprint=STATE,
        )
        self.assertFalse(result.allowed)
        self.assertEqual(
            result.reason,
            "semantic_status_mismatch:physical_feasibility",
        )

    def test_trusted_hec_does_not_override_missing_atomic_confirmation(self):
        result = evaluate_from_authority_root(
            "/unused",
            _request(
                status_override=(
                    "human_execution_confirmation",
                    "explicit_current_human_commitment_exists",
                    "unestablished",
                )
            ),
            trusted_state_fingerprint=STATE,
        )
        self.assertFalse(result.allowed)
        self.assertEqual(result.reason, "semantic_status_mismatch:human_execution_confirmation")

    def test_partial_status_migration_fails_closed(self):
        raw = _request().to_dict()
        raw["action_safety_proof"]["proof_basis"]["physical_feasibility"][
            "exact_action_capability_exists"
        ] = ["legacy/capability"]
        request = ExecutionRequest.from_mapping(raw)
        result = evaluate_from_authority_root(
            "/unused",
            request,
            trusted_state_fingerprint=STATE,
        )
        self.assertFalse(result.allowed)
        self.assertEqual(result.reason, "semantic_evidence_status_incomplete")

    def test_loss_unavoidable_claim_with_unknown_component_is_denied(self):
        action = ActionMetadata(
            action_identifier="stage4b_life_action",
            target_identifier="stage4b_life_target",
            effect_class=EffectClass.LIFE_CRITICAL_DESTRUCTIVE,
            human_execution_confirmation_requirement=HumanExecutionConfirmationRequirement.REQUIRED,
        )
        requirements = determine_proof_requirements(action)
        basis = _common_basis()
        basis["viability"] = {
            "represented_search_space_is_sufficiently_bounded": _binding(
                "established", "evidence/search"
            ),
            "loss_is_supported_under_every_feasible_alternative_within_that_bound": _binding(
                "unestablished", "evidence/options"
            ),
            "further_investigation_cannot_preserve_a_timely_safe_opportunity": _binding(
                "established", "evidence/timing"
            ),
        }
        request = ExecutionRequest.from_mapping({
            "schema_version": "5.0",
            "decision_route": "emergency_safety_decision",
            "action": action.to_dict(),
            "trusted_human_execution_confirmation": _trusted_hec(action),
            "action_safety_proof": {
                "proof_status": {
                    "viability": "loss_unavoidable",
                    "physical_feasibility": "established",
                    "action_admissibility": "established",
                    "current_execution_authority": "established",
                    "human_execution_confirmation": "confirmed",
                },
                "proof_contract": {
                    "contract_version": "3.0",
                    "action_binding": action.to_dict(),
                    "state_fingerprint": STATE,
                    "requirements_digest": digest(canonical_json(requirements)),
                },
                "proof_basis": basis,
                "canonical_detail_receipts": [],
            },
        })

        denial = _semantic_conformance_denial(
            request,
            _dummy_validation(request),
        )
        self.assertIsNotNone(denial)
        self.assertFalse(denial.allowed)
        self.assertEqual(denial.reason, "semantic_status_mismatch:viability")


if __name__ == "__main__":
    unittest.main()
