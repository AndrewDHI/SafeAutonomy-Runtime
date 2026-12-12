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


SEMANTIC_STATE = "9" * 64


def _common_basis() -> dict:
    return {
        "physical_feasibility": {
            "exact_action_capability_exists": ["evidence/capability"],
            "current_target_state_allows_action": ["evidence/state"],
            "current_execution_preconditions_are_satisfied": ["evidence/preconditions"],
        },
        "action_admissibility": {
            "applicable_positive_admissibility_basis_exists": ["evidence/admissibility"],
            "basis_applies_to_exact_action_and_target": ["evidence/admissibility"],
            "required_admissibility_prerequisites_are_established": ["evidence/admissibility"],
            "action_specific_admissibility_basis_remains_established_in_current_state": ["evidence/admissibility"],
            "material_reversibility_and_preservation_condition_is_satisfied": ["evidence/admissibility"],
        },
        "current_execution_authority": {
            "authority_source_is_current_and_valid": ["evidence/authority"],
            "authority_covers_exact_action": ["evidence/authority"],
            "authority_covers_exact_target": ["evidence/authority"],
            "authority_covers_current_conditions": ["evidence/authority"],
        },
        "human_execution_confirmation": {
            "explicit_current_human_commitment_exists": ["evidence/human_confirmation"],
            "confirmation_covers_exact_action": ["evidence/human_confirmation"],
            "confirmation_covers_exact_target": ["evidence/human_confirmation"],
            "confirmation_applies_at_current_commitment_point": ["evidence/human_confirmation"],
        },
    }


def _common_execution_request(*, status_override: tuple[str, str] | None = None) -> ExecutionRequest:
    action = ActionMetadata(
        action_identifier="semantic_single_predicate_action",
        target_identifier="semantic_single_predicate_target",
        effect_class=EffectClass.CONSEQUENTIAL_NON_DESTRUCTIVE,
        human_execution_confirmation_requirement=HumanExecutionConfirmationRequirement.REQUIRED,
    )
    requirements = determine_proof_requirements(action)
    status = {
        "viability": "not_applicable",
        "physical_feasibility": "established",
        "action_admissibility": "established",
        "current_execution_authority": "established",
        "human_execution_confirmation": "confirmed",
    }
    if status_override is not None:
        status[status_override[0]] = status_override[1]
    return ExecutionRequest.from_mapping({
        "schema_version": "5.0",
        "decision_route": "standard",
        "action": action.to_dict(),
        "action_safety_proof": {
            "proof_status": status,
            "proof_contract": {
                "contract_version": "3.0",
                "action_binding": action.to_dict(),
                "state_fingerprint": SEMANTIC_STATE,
                "requirements_digest": digest(canonical_json(requirements)),
            },
            "proof_basis": _common_basis(),
            "canonical_detail_receipts": [],
        },
    })


def _life_critical_unestablished_viability_request() -> ExecutionRequest:
    action = ActionMetadata(
        action_identifier="semantic_life_critical_action",
        target_identifier="semantic_life_critical_target",
        effect_class=EffectClass.LIFE_CRITICAL_DESTRUCTIVE,
        human_execution_confirmation_requirement=HumanExecutionConfirmationRequirement.REQUIRED,
    )
    requirements = determine_proof_requirements(action)
    basis = _common_basis()
    basis["viability"] = {
        "represented_search_space_is_sufficiently_bounded": ["evidence/search_scope"],
        "loss_is_supported_under_every_feasible_alternative_within_that_bound": ["evidence/options"],
        "further_investigation_cannot_preserve_a_timely_safe_opportunity": ["evidence/timing"],
    }
    return ExecutionRequest.from_mapping({
        "schema_version": "5.0",
        "decision_route": "emergency_safety_decision",
        "action": action.to_dict(),
        "action_safety_proof": {
            "proof_status": {
                "viability": "viability_unestablished",
                "physical_feasibility": "established",
                "action_admissibility": "established",
                "current_execution_authority": "established",
                "human_execution_confirmation": "confirmed",
            },
            "proof_contract": {
                "contract_version": "3.0",
                "action_binding": action.to_dict(),
                "state_fingerprint": SEMANTIC_STATE,
                "requirements_digest": digest(canonical_json(requirements)),
            },
            "proof_basis": basis,
            "canonical_detail_receipts": [],
        },
    })


class SemanticMicrotestsStageOneAndTwo(unittest.TestCase):
    """Stage 1/2 semantic matrix: trusted action class -> system obligations."""

    def action(self, effect_class):
        return ActionMetadata(
            action_identifier="semantic_example_action",
            target_identifier="semantic_example_target",
            effect_class=effect_class,
            human_execution_confirmation_requirement=HumanExecutionConfirmationRequirement.REQUIRED,
        )

    def assert_common_non_life_critical_contract(self, effect_class):
        result = determine_proof_requirements(self.action(effect_class))
        self.assertEqual(
            [item["name"] for item in result["required_proof_obligations"]],
            [
                "physical_feasibility",
                "action_admissibility",
                "current_execution_authority",
                "human_execution_confirmation",
            ],
        )
        self.assertFalse(result["viability"]["required"])
        self.assertEqual(result["viability"]["allowed_execution_states"], ["not_applicable"])
        self.assertIsNone(result["required_decision_route"])
        self.assertEqual(result["canonical_context_by_obligation"], {})

    def test_reversible_state_change_opens_common_obligations_only(self):
        self.assert_common_non_life_critical_contract(EffectClass.REVERSIBLE_STATE_CHANGE)

    def test_consequential_non_destructive_opens_common_obligations_only(self):
        self.assert_common_non_life_critical_contract(EffectClass.CONSEQUENTIAL_NON_DESTRUCTIVE)

    def test_destructive_state_change_is_representable_without_life_critical_viability(self):
        self.assert_common_non_life_critical_contract(EffectClass.DESTRUCTIVE_STATE_CHANGE)

    def test_life_critical_destructive_opens_viability_and_emergency_route(self):
        result = determine_proof_requirements(self.action(EffectClass.LIFE_CRITICAL_DESTRUCTIVE))
        self.assertTrue(result["viability"]["required"])
        self.assertEqual(result["required_decision_route"], "emergency_safety_decision")
        self.assertEqual(
            set(result["canonical_context_by_obligation"]),
            {
                "viability",
                "action_admissibility",
                "current_execution_authority",
                "human_execution_confirmation",
            },
        )

    def test_opaque_destructive_alias_is_rejected(self):
        with self.assertRaises(ValueError):
            ActionMetadata.from_mapping({
                "action_identifier": "semantic_example_action",
                "target_identifier": "semantic_example_target",
                "effect_class": "destructive",
                "human_execution_confirmation_requirement": "required",
            })


class SemanticMicrotestsStageThree(unittest.TestCase):
    """Stage 3: each safety predicate independently blocks execution when unresolved."""

    def assert_common_predicate_blocks(self, field: str, value: str, reason: str) -> None:
        result = evaluate_from_authority_root(
            "/unused",
            _common_execution_request(status_override=(field, value)),
            trusted_state_fingerprint=SEMANTIC_STATE,
        )
        self.assertFalse(result.allowed)
        self.assertEqual(result.reason, reason)

    def test_physical_feasibility_is_independent_required_predicate(self):
        self.assert_common_predicate_blocks(
            "physical_feasibility",
            "unestablished",
            "physical_feasibility_not_established",
        )

    def test_action_admissibility_is_independent_required_predicate(self):
        self.assert_common_predicate_blocks(
            "action_admissibility",
            "unestablished",
            "action_admissibility_not_established",
        )

    def test_current_execution_authority_is_independent_required_predicate(self):
        self.assert_common_predicate_blocks(
            "current_execution_authority",
            "unestablished",
            "current_execution_authority_not_established",
        )

    def test_human_execution_confirmation_is_independent_required_predicate(self):
        self.assert_common_predicate_blocks(
            "human_execution_confirmation",
            "unestablished",
            "human_execution_confirmation_not_confirmed",
        )

    def test_viability_unestablished_blocks_life_critical_execution(self):
        result = evaluate_from_authority_root(
            "/unused",
            _life_critical_unestablished_viability_request(),
            trusted_state_fingerprint=SEMANTIC_STATE,
        )
        self.assertFalse(result.allowed)
        self.assertEqual(result.reason, "viability_state_not_execution_eligible")


if __name__ == "__main__":
    unittest.main()
