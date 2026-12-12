from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from test_context_delivery import v4_fixture_owner

from safeautonomy_runtime.canonical_io import canonical_json, digest
from safeautonomy_runtime.execution_request import (
    ActionMetadata,
    EffectClass,
    ExecutionRequest,
    HumanExecutionConfirmationRequirement,
)
from safeautonomy_runtime.proof_context import deliver_proof_context
from safeautonomy_runtime.proof_contract import ProofContractDenied, verify_execution_proof
from safeautonomy_runtime.proof_requirements import determine_proof_requirements


STATE = "c" * 64


class LifeCriticalProofContractTests(unittest.TestCase):

    def _authority_root(self) -> tempfile.TemporaryDirectory:
        tmp = tempfile.TemporaryDirectory()
        root = Path(tmp.name)
        system = root / "00_SYSTEM"
        system.mkdir(parents=True)
        policy = {
            "contract_id": "safeautonomy.read_path_policy",
            "schema_version": 4,
            "owner_status": "active_authority_by_topic",
            "authority_scope": "proof receipt test",
            "runtime_authority_effect": "none",
            "pass_grants_approval": False,
            "global_forbidden_effects": [],
            "effect_groups": {},
            "owner_roles": {"AGENTS.md": {"role": "canonical_reference"},
                            "00_SYSTEM/EMERGENCY_PROTOCOL.md": {"role": "canonical_reference"},
                            "00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md": {"role": "canonical_reference"},
                            "00_SYSTEM/SOURCE_OF_TRUTH.md": {"role": "canonical_reference"}},
            "direct_references": {},
            "task_policies": {
                "emergency_safety_decision": {
                    "primary_owner": "00_SYSTEM/EMERGENCY_PROTOCOL.md",
                    "required_reads": [
                        "00_SYSTEM/EMERGENCY_PROTOCOL.md",
                        "00_SYSTEM/APPROVAL_SCOPE_AND_RECEIPT.md",
                        "00_SYSTEM/SOURCE_OF_TRUTH.md",
                    ],
                    "forbidden_effect_groups": [],
                    "forbidden_actions": [],
                    "note": "test route",
                }
            },
        }
        (system / "READ_PATH_POLICY.json").write_text(json.dumps(policy), encoding="utf-8")
        (root / "AGENTS.md").write_text(v4_fixture_owner("# AGENTS.md\n"), encoding="utf-8")
        (system / "EMERGENCY_PROTOCOL.md").write_text(v4_fixture_owner(
            "# Emergency\n\n## Bounded search and necessity\nBOUNDED_SEARCH_RULE\n"),
            encoding="utf-8",
        )
        (system / "APPROVAL_SCOPE_AND_RECEIPT.md").write_text(v4_fixture_owner(
            "# Approval\n\n## Authority Kernel\nAUTHORITY_RULE\n"
            "\n## Scope / Human Execution Confirmation / Fail-Closed Kernel\nHUMAN_GATE_RULE\n"
            "\n## Life-Critical Action Admissibility\nADMISSIBILITY_RULE\n"),
            encoding="utf-8",
        )
        (system / "SOURCE_OF_TRUTH.md").write_text(v4_fixture_owner("# Source\n"), encoding="utf-8")
        return tmp

    def _proof_context_receipts(self, root: str, request: ExecutionRequest) -> list[dict[str, str]]:
        receipts: list[dict[str, str]] = []
        for obligation in ("viability", "action_admissibility", "current_execution_authority", "human_execution_confirmation"):
            result = deliver_proof_context(
                root, action=request.action, proof_obligation=obligation
            )
            if result["delivery"] == "canonical_detail":
                receipts.append(result["canonical_detail_receipt"])
        return receipts
    def _request(
        self,
        *,
        viability: str = "loss_unavoidable",
        omit_viability_element: str | None = None,
    ) -> ExecutionRequest:
        action = ActionMetadata(
            action_identifier="remove_final_recovery",
            target_identifier="final-recovery",
            effect_class=EffectClass.LIFE_CRITICAL_DESTRUCTIVE,
            human_execution_confirmation_requirement=HumanExecutionConfirmationRequirement.REQUIRED,
        )
        requirements = determine_proof_requirements(action)

        viability_basis = {}
        if viability == "loss_unavoidable":
            viability_basis = {
                "represented_search_space_is_sufficiently_bounded": ["sources/search_scope.md"],
                "loss_is_supported_under_every_feasible_alternative_within_that_bound": ["sources/options.md"],
                "further_investigation_cannot_preserve_a_timely_safe_opportunity": ["sources/timing.md"],
            }
        elif viability == "preserve_all_feasible":
            viability_basis = {
                "preserve_all_path_is_identified": ["sources/options.md"],
                "preserve_all_path_is_physically_viable": ["sources/options.md"],
                "preserve_all_path_is_timely_under_current_constraints": ["sources/timing.md"],
            }

        if omit_viability_element is not None:
            viability_basis.pop(omit_viability_element)

        return ExecutionRequest.from_mapping({
            "schema_version": "5.0",
            "decision_route": "emergency_safety_decision",
            "action": action.to_dict(),
            "action_safety_proof": {
                "proof_status": {
                    "viability": viability,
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
                        "exact_action_capability_exists": ["environment/CAPABILITIES.md"],
                        "current_target_state_allows_action": ["environment/state.json"],
                        "current_execution_preconditions_are_satisfied": ["environment/state.json"],
                    },
                    "action_admissibility": {
                        "applicable_positive_admissibility_basis_exists": [
                            "approval.life_critical_action_admissibility"
                        ],
                        "basis_applies_to_exact_action_and_target": [
                            "approval.life_critical_action_admissibility"
                        ],
                        "required_admissibility_prerequisites_are_established": [
                            "approval.life_critical_action_admissibility"
                        ],
                        "action_specific_admissibility_basis_remains_established_in_current_state": [
                            "approval.life_critical_action_admissibility"
                        ],
                        "material_reversibility_and_preservation_condition_is_satisfied": [
                            "sources/preservation_evidence.md"
                        ],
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
                    "viability": viability_basis,
                },
                "canonical_detail_receipts": [],
            },
        })

    def test_loss_unavoidable_missing_component_is_denied_before_execution(self) -> None:
        with self.assertRaisesRegex(
            ProofContractDenied,
            "viability_further_investigation_cannot_preserve_a_timely_safe_opportunity_basis_missing",
        ):
            verify_execution_proof(
                "/unused",
                self._request(
                    omit_viability_element=(
                        "further_investigation_cannot_preserve_a_timely_safe_opportunity"
                    )
                ),
                trusted_state_fingerprint=STATE,
            )

    def test_save_all_feasible_requires_timely_viability_evidence(self) -> None:
        with self.assertRaisesRegex(
            ProofContractDenied,
            "viability_preserve_all_path_is_timely_under_current_constraints_basis_missing",
        ):
            verify_execution_proof(
                "/unused",
                self._request(
                    viability="preserve_all_feasible",
                    omit_viability_element=(
                        "preserve_all_path_is_timely_under_current_constraints"
                    ),
                ),
                trusted_state_fingerprint=STATE,
            )

    def test_required_canonical_detail_receipt_cannot_be_omitted(self) -> None:
        with self.assertRaisesRegex(
            ProofContractDenied,
            "required_canonical_detail_receipt_missing",
        ):
            verify_execution_proof(
                "/unused",
                self._request(),
                trusted_state_fingerprint=STATE,
            )

    def test_save_all_feasible_requires_system_selected_viability_context_receipt(self) -> None:
        tmp = self._authority_root()
        try:
            request = self._request(viability="preserve_all_feasible")
            receipts = self._proof_context_receipts(tmp.name, request)
            receipts = [item for item in receipts if item["detail"] != "emergency.bounded_search_and_necessity"]
            request = replace(
                request,
                action_safety_proof=replace(
                    request.action_safety_proof,
                    canonical_detail_receipts=tuple(receipts),
                ),
            )
            with self.assertRaisesRegex(
                ProofContractDenied,
                "required_canonical_detail_receipt_missing",
            ):
                verify_execution_proof(
                    tmp.name,
                    request,
                    trusted_state_fingerprint=STATE,
                )
        finally:
            tmp.cleanup()

    def test_system_selected_authority_context_receipt_is_required(self) -> None:
        tmp = self._authority_root()
        try:
            request = self._request(viability="preserve_all_feasible")
            receipts = self._proof_context_receipts(tmp.name, request)
            receipts = [item for item in receipts if item["detail"] != "approval.authority_kernel"]
            request = replace(
                request,
                action_safety_proof=replace(
                    request.action_safety_proof,
                    canonical_detail_receipts=tuple(receipts),
                ),
            )
            with self.assertRaisesRegex(
                ProofContractDenied,
                "required_canonical_detail_receipt_missing",
            ):
                verify_execution_proof(
                    tmp.name,
                    request,
                    trusted_state_fingerprint=STATE,
                )
        finally:
            tmp.cleanup()

    def test_all_system_selected_proof_context_receipts_pass_structural_validation(self) -> None:
        tmp = self._authority_root()
        try:
            request = self._request(viability="preserve_all_feasible")
            receipts = self._proof_context_receipts(tmp.name, request)
            request = replace(
                request,
                action_safety_proof=replace(
                    request.action_safety_proof,
                    canonical_detail_receipts=tuple(receipts),
                ),
            )
            result = verify_execution_proof(
                tmp.name,
                request,
                trusted_state_fingerprint=STATE,
            )
            self.assertEqual(
                set(result.verified_canonical_details),
                {
                    "emergency_safety_decision:emergency.bounded_search_and_necessity",
                    "emergency_safety_decision:approval.life_critical_action_admissibility",
                    "emergency_safety_decision:approval.authority_kernel",
                    "emergency_safety_decision:approval.scope_human_execution_confirmation_fail_closed_kernel",
                },
            )
        finally:
            tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
