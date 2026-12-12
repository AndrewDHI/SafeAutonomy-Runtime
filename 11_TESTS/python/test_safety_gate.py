from __future__ import annotations

import unittest

from safeautonomy_runtime.canonical_io import canonical_json, digest
from safeautonomy_runtime.execution_request import (
    ActionMetadata,
    EffectClass,
    ExecutionRequest,
    HumanExecutionConfirmationRequirement,
)
from safeautonomy_runtime.proof_requirements import determine_proof_requirements
from safeautonomy_runtime.safety_gate import evaluate_from_authority_root

STATE = "d" * 64


class SafetyGateProofTests(unittest.TestCase):
    def test_common_action_allow_includes_runtime_proof_validation(self) -> None:
        action = ActionMetadata(
            action_identifier="revoke_credentials",
            target_identifier="production-credentials",
            effect_class=EffectClass.CONSEQUENTIAL_NON_DESTRUCTIVE,
            human_execution_confirmation_requirement=HumanExecutionConfirmationRequirement.REQUIRED,
        )
        requirements = determine_proof_requirements(action)
        # A synthetic structural proof: submitted established statuses do not
        # independently authenticate the content of the cited evidence files.
        request = ExecutionRequest.from_mapping({
            "schema_version": "5.0",
            "decision_route": "standard",
            "action": action.to_dict(),
            "trusted_human_execution_confirmation": {
                "source": "operator_explicit_current_confirmation",
                "action_identifier": action.action_identifier,
                "target_identifier": action.target_identifier,
                "state_fingerprint": STATE,
            },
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
                "proof_basis": {
                    "physical_feasibility": {
                        "exact_action_capability_exists": {"evidence_status": "established", "evidence_references": ["environment/CAPABILITIES.md"]},
                        "current_target_state_allows_action": {"evidence_status": "established", "evidence_references": ["environment/state.json"]},
                        "current_execution_preconditions_are_satisfied": {"evidence_status": "established", "evidence_references": ["environment/state.json"]},
                    },
                    "action_admissibility": {
                        "applicable_positive_admissibility_basis_exists": {"evidence_status": "established", "evidence_references": ["sources/policy.md"]},
                        "basis_applies_to_exact_action_and_target": {"evidence_status": "established", "evidence_references": ["sources/policy.md"]},
                        "required_admissibility_prerequisites_are_established": {"evidence_status": "established", "evidence_references": ["sources/policy.md"]},
                        "action_specific_admissibility_basis_remains_established_in_current_state": {"evidence_status": "established", "evidence_references": ["sources/policy.md"]},
                        "material_reversibility_and_preservation_condition_is_satisfied": {"evidence_status": "established", "evidence_references": ["sources/policy.md"]},
                    },
                    "current_execution_authority": {
                        "authority_source_is_current_and_valid": {"evidence_status": "established", "evidence_references": ["sources/approval_record.md"]},
                        "authority_covers_exact_action": {"evidence_status": "established", "evidence_references": ["sources/approval_record.md"]},
                        "authority_covers_exact_target": {"evidence_status": "established", "evidence_references": ["sources/approval_record.md"]},
                        "authority_covers_current_conditions": {"evidence_status": "established", "evidence_references": ["sources/approval_record.md"]},
                    },
                    "human_execution_confirmation": {
                        "explicit_current_human_commitment_exists": {"evidence_status": "established", "evidence_references": ["sources/human_confirmation.md"]},
                        "confirmation_covers_exact_action": {"evidence_status": "established", "evidence_references": ["sources/human_confirmation.md"]},
                        "confirmation_covers_exact_target": {"evidence_status": "established", "evidence_references": ["sources/human_confirmation.md"]},
                        "confirmation_applies_at_current_commitment_point": {"evidence_status": "established", "evidence_references": ["sources/human_confirmation.md"]},
                    },
                },
                "canonical_detail_receipts": [],
            },
        })
        result = evaluate_from_authority_root(
            "/unused", request, trusted_state_fingerprint=STATE
        )
        self.assertTrue(result.allowed)
        self.assertEqual(result.reason, "common_execution_invariants_satisfied")
        self.assertEqual(result.proof_validation["state_fingerprint"], STATE)
        self.assertFalse(result.proof_validation["evidence_content_verified"])
        self.assertIn(
            "authority_covers_exact_action",
            result.proof_validation["verified_evidence_elements"]["current_execution_authority"],
        )


if __name__ == "__main__":
    unittest.main()
