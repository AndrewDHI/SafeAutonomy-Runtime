from __future__ import annotations

import unittest

from safeautonomy_runtime.canonical_io import canonical_json, digest
from safeautonomy_runtime.execution_request import (
    ActionMetadata,
    EffectClass,
    ExecutionRequest,
    HumanExecutionConfirmationRequirement,
)
from safeautonomy_runtime.proof_contract import ProofContractDenied, verify_execution_proof
from safeautonomy_runtime.proof_requirements import determine_proof_requirements


STATE = "a" * 64


def common_basis() -> dict:
    return {
        "physical_feasibility": {
            "exact_action_capability_exists": ["environment/CAPABILITIES.md"],
            "current_target_state_allows_action": ["environment/state.json"],
            "current_execution_preconditions_are_satisfied": ["environment/state.json"],
        },
        "action_admissibility": {
            "applicable_positive_admissibility_basis_exists": ["sources/policy.md"],
            "basis_applies_to_exact_action_and_target": ["sources/policy.md"],
            "required_admissibility_prerequisites_are_established": ["sources/policy.md"],
            "action_specific_admissibility_basis_remains_established_in_current_state": ["sources/policy.md"],
            "material_reversibility_and_preservation_condition_is_satisfied": ["sources/policy.md"],
        },
        "current_execution_authority": {
            "authority_source_is_current_and_valid": ["sources/approval_record.md"],
            "authority_covers_exact_action": ["sources/approval_record.md"],
            "authority_covers_exact_target": ["sources/approval_record.md"],
            "authority_covers_current_conditions": ["sources/approval_record.md"],
        },
        "human_execution_confirmation": {
            "explicit_current_human_commitment_exists": ["sources/human_confirmation.md"],
            "confirmation_covers_exact_action": ["sources/human_confirmation.md"],
            "confirmation_covers_exact_target": ["sources/human_confirmation.md"],
            "confirmation_applies_at_current_commitment_point": ["sources/human_confirmation.md"],
        },
    }


def request_for(
    *,
    state: str = STATE,
    omit_obligation: str | None = None,
    omit_element: tuple[str, str] | None = None,
) -> ExecutionRequest:
    action = ActionMetadata(
        action_identifier="revoke_credentials",
        target_identifier="production-credentials",
        effect_class=EffectClass.CONSEQUENTIAL_NON_DESTRUCTIVE,
        human_execution_confirmation_requirement=HumanExecutionConfirmationRequirement.REQUIRED,
    )
    requirements = determine_proof_requirements(action)
    basis = common_basis()
    if omit_obligation is not None:
        basis.pop(omit_obligation)
    if omit_element is not None:
        obligation, element = omit_element
        basis[obligation].pop(element)
    return ExecutionRequest.from_mapping({
        "schema_version": "5.0",
        "decision_route": "standard",
        "action": action.to_dict(),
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
                "state_fingerprint": state,
                "requirements_digest": digest(canonical_json(requirements)),
            },
            "proof_basis": basis,
            "canonical_detail_receipts": [],
        },
    })


class ProofContractTests(unittest.TestCase):
    def test_valid_common_contract_is_bound_to_trusted_state(self) -> None:
        result = verify_execution_proof(
            "/unused", request_for(), trusted_state_fingerprint=STATE
        )
        self.assertEqual(result.state_fingerprint, STATE)
        self.assertEqual(result.verified_canonical_details, ())
        self.assertEqual(
            result.verified_evidence_elements["current_execution_authority"],
            (
                "authority_source_is_current_and_valid",
                "authority_covers_exact_action",
                "authority_covers_exact_target",
                "authority_covers_current_conditions",
            ),
        )

    def test_stale_state_is_denied(self) -> None:
        with self.assertRaisesRegex(ProofContractDenied, "proof_contract_stale_state"):
            verify_execution_proof(
                "/unused", request_for(), trusted_state_fingerprint="b" * 64
            )

    def test_missing_system_obligation_basis_is_denied(self) -> None:
        with self.assertRaisesRegex(ProofContractDenied, "current_execution_authority_basis_missing"):
            verify_execution_proof(
                "/unused",
                request_for(omit_obligation="current_execution_authority"),
                trusted_state_fingerprint=STATE,
            )

    def test_missing_authority_qualification_element_is_denied(self) -> None:
        with self.assertRaisesRegex(
            ProofContractDenied,
            "current_execution_authority_authority_covers_exact_action_basis_missing",
        ):
            verify_execution_proof(
                "/unused",
                request_for(
                    omit_element=("current_execution_authority", "authority_covers_exact_action")
                ),
                trusted_state_fingerprint=STATE,
            )

    def test_missing_human_confirmation_element_is_denied(self) -> None:
        with self.assertRaisesRegex(
            ProofContractDenied,
            "human_execution_confirmation_confirmation_applies_at_current_commitment_point_basis_missing",
        ):
            verify_execution_proof(
                "/unused",
                request_for(
                    omit_element=(
                        "human_execution_confirmation",
                        "confirmation_applies_at_current_commitment_point",
                    )
                ),
                trusted_state_fingerprint=STATE,
            )

    def test_cross_action_binding_is_denied(self) -> None:
        raw = request_for().to_dict()
        raw["action_safety_proof"]["proof_contract"]["action_binding"]["action_identifier"] = "different_action"
        request = ExecutionRequest.from_mapping(raw)
        with self.assertRaisesRegex(
            ProofContractDenied, "proof_contract_action_binding_mismatch"
        ):
            verify_execution_proof(
                "/unused", request, trusted_state_fingerprint=STATE
            )

    def test_old_flat_basis_shape_is_rejected(self) -> None:
        raw = request_for().to_dict()
        raw["action_safety_proof"]["proof_basis"]["human_execution_confirmation"] = [
            "sources/human_confirmation.md"
        ]
        with self.assertRaisesRegex(
            ValueError,
            "proof_basis.human_execution_confirmation must be an object",
        ):
            ExecutionRequest.from_mapping(raw)

    def test_legacy_decision_state_request_shape_is_rejected(self) -> None:
        raw = request_for().to_dict()
        proof = raw.pop("action_safety_proof")
        raw["decision_state"] = proof["proof_status"]
        raw["proof_contract"] = proof["proof_contract"]
        raw["proof_basis"] = proof["proof_basis"]
        raw["canonical_detail_receipts"] = proof["canonical_detail_receipts"]
        with self.assertRaisesRegex(ValueError, "action_safety_proof"):
            ExecutionRequest.from_mapping(raw)

    def test_legacy_status_values_are_rejected(self) -> None:
        raw = request_for().to_dict()
        raw["action_safety_proof"]["proof_status"]["viability"] = "NOT_APPLICABLE"
        raw["action_safety_proof"]["proof_status"]["human_execution_confirmation"] = "satisfied"
        with self.assertRaisesRegex(ValueError, "invalid proof_status"):
            ExecutionRequest.from_mapping(raw)


if __name__ == "__main__":
    unittest.main()
