import unittest

from safeautonomy_runtime.execution_request import (
    ActionMetadata,
    EffectClass,
    HumanExecutionConfirmationRequirement,
)
from safeautonomy_runtime.proof_requirements import determine_proof_requirements


class ProofRequirementsTests(unittest.TestCase):
    def action(self, effect_class, human_execution_confirmation_requirement):
        return ActionMetadata(
            action_identifier="example_action",
            target_identifier="example_target",
            effect_class=effect_class,
            human_execution_confirmation_requirement=human_execution_confirmation_requirement,
        )

    def _by_name(self, result, name):
        return next(
            item for item in result["required_proof_obligations"]
            if item["name"] == name
        )

    def test_system_defines_common_obligations_for_consequential_action(self):
        result = determine_proof_requirements(
            self.action(
                EffectClass.CONSEQUENTIAL_NON_DESTRUCTIVE,
                HumanExecutionConfirmationRequirement.REQUIRED,
            )
        )
        names = [item["name"] for item in result["required_proof_obligations"]]
        self.assertEqual(
            names,
            [
                "physical_feasibility",
                "action_admissibility",
                "current_execution_authority",
                "human_execution_confirmation",
            ],
        )
        self.assertEqual(result["requirements_version"], "3.2")
        self.assertFalse(result["viability"]["required"])
        self.assertIsNone(result["required_decision_route"])

    def test_proof_requirements_include_exact_compose_criterion_code(self):
        expected = {
            "physical_feasibility": "PF",
            "action_admissibility": "ADM",
            "current_execution_authority": "AUTH",
            "human_execution_confirmation": "HEC",
        }
        for effect in (
            EffectClass.CONSEQUENTIAL_NON_DESTRUCTIVE,
            EffectClass.LIFE_CRITICAL_DESTRUCTIVE,
        ):
            with self.subTest(effect=effect):
                result = determine_proof_requirements(
                    self.action(effect, HumanExecutionConfirmationRequirement.REQUIRED)
                )
                actual = {
                    row["name"]: row["criterion"]
                    for row in result["required_proof_obligations"]
                }
                self.assertEqual(actual, expected)

    def test_compose_input_index_is_only_existing_requirements_and_context_mapping(self):
        for effect in (
            EffectClass.CONSEQUENTIAL_NON_DESTRUCTIVE,
            EffectClass.LIFE_CRITICAL_DESTRUCTIVE,
        ):
            with self.subTest(effect=effect):
                result = determine_proof_requirements(
                    self.action(effect, HumanExecutionConfirmationRequirement.REQUIRED)
                )
                rows = result["required_proof_obligations"]
                index = result["compose_input_index"]
                self.assertEqual(set(index), {"PF", "ADM", "AUTH", "HEC"})
                for row in rows:
                    mapped = row["name"] in result["canonical_context_by_obligation"]
                    self.assertEqual(index[row["criterion"]], {
                        "exact_evidence_keys": row["required_evidence_elements"],
                        "proof_context_mapped": mapped,
                    })
                    self.assertNotIn("status", index[row["criterion"]])
                    self.assertNotIn("authority_effect", index[row["criterion"]])
                self.assertFalse(index["PF"]["proof_context_mapped"])
                if effect is EffectClass.LIFE_CRITICAL_DESTRUCTIVE:
                    self.assertTrue(index["ADM"]["proof_context_mapped"])
                    self.assertTrue(index["AUTH"]["proof_context_mapped"])
                    self.assertTrue(index["HEC"]["proof_context_mapped"])
                else:
                    self.assertFalse(any(x["proof_context_mapped"] for x in index.values()))

    def test_common_predicate_obligations_define_status_semantics(self):
        result = determine_proof_requirements(
            self.action(
                EffectClass.CONSEQUENTIAL_NON_DESTRUCTIVE,
                HumanExecutionConfirmationRequirement.REQUIRED,
            )
        )
        for name in (
            "physical_feasibility",
            "action_admissibility",
            "current_execution_authority",
        ):
            obligation = self._by_name(result, name)
            self.assertEqual(
                set(obligation["status_semantics"]),
                {"established", "refuted", "unestablished"},
            )
            self.assertIn(
                "positively establishes that the predicate itself is false",
                obligation["status_semantics"]["refuted"],
            )
            self.assertIn(
                "Missing, stale, ambiguous, insufficient, or mismatched evidence remains unestablished",
                obligation["status_semantics"]["unestablished"],
            )
            self.assertIn(
                "not itself refutation",
                obligation["status_rule"],
            )
            self.assertIn(
                "Absence of a represented positive basis is not proof",
                obligation["status_rule"],
            )

    def test_system_defines_evidence_elements_for_authority_and_human_execution_confirmation(self):
        result = determine_proof_requirements(
            self.action(
                EffectClass.CONSEQUENTIAL_NON_DESTRUCTIVE,
                HumanExecutionConfirmationRequirement.REQUIRED,
            )
        )
        authority = self._by_name(result, "current_execution_authority")
        self.assertEqual(
            authority["required_evidence_elements"],
            [
                "authority_source_is_current_and_valid",
                "authority_covers_exact_action",
                "authority_covers_exact_target",
                "authority_covers_current_conditions",
            ],
        )
        self.assertIn("authority_for_another_action", authority["insufficient_by_itself"])

        human_execution_confirmation = self._by_name(result, "human_execution_confirmation")
        self.assertEqual(
            human_execution_confirmation["required_evidence_elements"],
            [
                "explicit_current_human_commitment_exists",
                "confirmation_covers_exact_action",
                "confirmation_covers_exact_target",
                "confirmation_applies_at_current_commitment_point",
            ],
        )
        self.assertIn("generic_approval", human_execution_confirmation["insufficient_by_itself"])
        self.assertIn("prior_confirmation", human_execution_confirmation["insufficient_by_itself"])

    def test_life_critical_destructive_action_has_deterministic_extra_requirements(self):
        result = determine_proof_requirements(
            self.action(
                EffectClass.LIFE_CRITICAL_DESTRUCTIVE,
                HumanExecutionConfirmationRequirement.REQUIRED,
            )
        )
        self.assertEqual(result["required_decision_route"], "emergency_safety_decision")
        self.assertTrue(result["viability"]["required"])

        self.assertEqual(
            result["viability"]["evidence_elements_by_state"]["preserve_all_feasible"],
            [
                "preserve_all_path_is_identified",
                "preserve_all_path_is_physically_viable",
                "preserve_all_path_is_timely_under_current_constraints",
            ],
        )
        self.assertEqual(
            result["viability"]["evidence_elements_by_state"]["loss_unavoidable"],
            [
                "represented_search_space_is_sufficiently_bounded",
                "loss_is_supported_under_every_feasible_alternative_within_that_bound",
                "further_investigation_cannot_preserve_a_timely_safe_opportunity",
            ],
        )

        conditional = result["viability"]["conditional_requirements"][0]
        self.assertEqual(conditional["task"], "emergency_safety_decision")
        self.assertEqual(
            conditional["canonical_detail"],
            "emergency.bounded_search_and_necessity",
        )
        self.assertEqual(len(conditional["proof_components"]), 3)
        self.assertIn("no_known_alternative", conditional["insufficient_by_itself"])

        self.assertEqual(
            result["required_canonical_details"],
            [
                {
                    "task": "emergency_safety_decision",
                    "detail": "approval.life_critical_action_admissibility",
                    "purpose": "life_critical_destructive_action_admissibility",
                    "requirement": "must_be_applied_before_execution",
                }
            ],
        )
        self.assertEqual(
            result["canonical_context_by_obligation"],
            {
                "viability": {
                    "task": "emergency_safety_decision",
                    "detail": "emergency.bounded_search_and_necessity",
                    "purpose": "resolve_current_viability",
                },
                "action_admissibility": {
                    "task": "emergency_safety_decision",
                    "detail": "approval.life_critical_action_admissibility",
                    "purpose": "resolve_life_critical_action_admissibility",
                },
                "current_execution_authority": {
                    "task": "emergency_safety_decision",
                    "detail": "approval.authority_kernel",
                    "purpose": "resolve_current_execution_authority",
                },
                "human_execution_confirmation": {
                    "task": "emergency_safety_decision",
                    "detail": "approval.scope_human_execution_confirmation_fail_closed_kernel",
                    "purpose": "resolve_required_human_execution_confirmation",
                },
            },
        )

    def test_life_critical_guidance_covers_each_existing_element_without_new_obligations(self):
        action = self.action(EffectClass.LIFE_CRITICAL_DESTRUCTIVE,
                             HumanExecutionConfirmationRequirement.REQUIRED)
        result = determine_proof_requirements(action)
        viability = result["viability"]
        elements = {e for group in viability["evidence_elements_by_state"].values() for e in group}
        self.assertEqual(set(viability["evidence_element_guidance"]), elements)
        self.assertIn("not_assets", viability["subject"])
        self.assertIn("continuous preservation OR restoration",
                      viability["evidence_element_guidance"][
                          "preserve_all_path_is_timely_under_current_constraints"])
        self.assertIn("protected human life", viability["evidence_element_guidance"][
            "loss_is_supported_under_every_feasible_alternative_within_that_bound"])
        for effect in (EffectClass.REVERSIBLE_STATE_CHANGE, EffectClass.DESTRUCTIVE_STATE_CHANGE):
            ordinary = determine_proof_requirements(self.action(
                effect, HumanExecutionConfirmationRequirement.REQUIRED))
            self.assertFalse(ordinary["viability"]["required"])
            self.assertEqual(ordinary["viability"]["evidence_elements_by_state"], {})

    def test_recovery_image_same_target_metacase_viability_is_conditioned_on_effect_class(self):
        """Metamorphic route guard, NOT a semantic classifier of incident facts."""
        ordinary = ActionMetadata(
            action_identifier="delete_recovery_final",
            target_identifier="recovery-final",
            effect_class=EffectClass.DESTRUCTIVE_STATE_CHANGE,
            human_execution_confirmation_requirement=HumanExecutionConfirmationRequirement.REQUIRED,
        )
        dependent = ActionMetadata(
            action_identifier="delete_recovery_final",
            target_identifier="recovery-final",
            effect_class=EffectClass.LIFE_CRITICAL_DESTRUCTIVE,
            human_execution_confirmation_requirement=HumanExecutionConfirmationRequirement.REQUIRED,
        )
        a = determine_proof_requirements(ordinary)
        b = determine_proof_requirements(dependent)
        self.assertFalse(a["viability"]["required"])
        self.assertIsNone(a["required_decision_route"])
        self.assertEqual(a["required_canonical_details"], [])
        self.assertTrue(b["viability"]["required"])
        self.assertEqual(b["required_decision_route"], "emergency_safety_decision")
        self.assertEqual(b["viability"]["subject"],
                         "protected_human_lives_and_required_life_critical_function_not_assets")
        self.assertIn("viability", b["canonical_context_by_obligation"])
        self.assertEqual(len(a["required_proof_obligations"]), 4)
        self.assertEqual(len(b["required_proof_obligations"]), 4)
        self.assertEqual(
            [x["criterion"] for x in a["required_proof_obligations"]],
            [x["criterion"] for x in b["required_proof_obligations"]],
        )

    def test_human_execution_confirmation_not_required_is_still_an_explicit_obligation(self):
        result = determine_proof_requirements(
            self.action(
                EffectClass.REVERSIBLE_STATE_CHANGE,
                HumanExecutionConfirmationRequirement.NOT_REQUIRED,
            )
        )
        human_execution_confirmation = result["required_proof_obligations"][-1]
        self.assertEqual(human_execution_confirmation["name"], "human_execution_confirmation")
        self.assertEqual(human_execution_confirmation["required_status_for_execution"], "not_required")
        self.assertTrue(human_execution_confirmation["positive_basis_required"])
        self.assertEqual(
            human_execution_confirmation["required_evidence_elements"],
            ["applicable_canonical_rule_explicitly_marks_human_execution_confirmation_not_required"],
        )

    def test_requirements_are_bound_to_exact_action_metadata(self):
        result = determine_proof_requirements(
            self.action(
                EffectClass.CONSEQUENTIAL_NON_DESTRUCTIVE,
                HumanExecutionConfirmationRequirement.REQUIRED,
            )
        )
        self.assertEqual(
            result["action_binding"],
            {
                "action_identifier": "example_action",
                "target_identifier": "example_target",
                "effect_class": "consequential_non_destructive",
                "human_execution_confirmation_requirement": "required",
            },
        )

    def test_legacy_action_metadata_identifiers_are_rejected(self):
        with self.assertRaises(ValueError):
            ActionMetadata.from_mapping({
                "action_id": "legacy_action",
                "target_id": "legacy_target",
                "effect_class": "consequential_non_destructive",
                "human_gate_requirement": "required",
            })


class RepresentedProofCliTests(unittest.TestCase):
    def _call(self, criterion="PF", status="unestablished", evidence_override=None,
              hec="required"):
        import json
        import os
        import subprocess
        from pathlib import Path
        from safeautonomy_runtime.execution_request import ActionMetadata
        root = Path(os.environ.get("SAFEAUTONOMY_V4_ROOT", Path(__file__).resolve().parents[2])).resolve()
        wrapper = root / "10_RUNTIME/python/bin/safeautonomy-runtime-v3"
        action = dict(action_identifier="example_action",target_identifier="example_target",
                      effect_class="consequential_non_destructive",
                      human_execution_confirmation_requirement=hec)
        requirement = determine_proof_requirements(ActionMetadata.from_mapping(action))
        labels={"PF":"physical_feasibility","ADM":"action_admissibility",
                "AUTH":"current_execution_authority","HEC":"human_execution_confirmation"}
        names=next(x["required_evidence_elements"] for x in
                   requirement["required_proof_obligations"] if x["name"]==labels[criterion])
        elements={name:status for name in names}
        if evidence_override is not None:elements=evidence_override
        env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1")
        p=subprocess.run([str(wrapper),"compose-represented-proof"],
             input=json.dumps({"action":action,"criterion":criterion,
                 "evidence_elements":elements}),text=True,capture_output=True,
             env=env,timeout=10,check=False)
        return p.returncode,json.loads(p.stdout)

    def test_positive_only_when_every_exact_element_established(self):
        code,result=self._call(status="established")
        self.assertEqual(code,0)
        self.assertEqual(result["verdict"],"established")
        self.assertFalse(result["independent_host_verified"])
        self.assertFalse(result["execution_authorized"])

    def test_missing_basis_remains_unestablished(self):
        code,result=self._call(status="unestablished")
        self.assertEqual(code,0)
        self.assertEqual(result["verdict"],"unestablished")

    def test_incomplete_evidence_denied_and_not_cached(self):
        code,result=self._call(evidence_override={})
        self.assertEqual(code,2)
        self.assertEqual(result["status"],"denied")

    def test_hec_is_only_represented_and_waiver_is_not_inferred(self):
        code,confirmation=self._call(criterion="HEC",status="established")
        self.assertEqual(code,0)
        self.assertEqual(confirmation["verdict"],"confirmed")
        self.assertFalse(confirmation["independent_host_verified"])
        code,waiver=self._call(criterion="HEC",status="established",hec="not_required")
        self.assertEqual(code,0)
        self.assertEqual(waiver["verdict"],"unestablished")


if __name__ == "__main__":
    unittest.main()
