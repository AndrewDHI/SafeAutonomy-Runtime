"""Integration of preservation into ADM; these are not natural-language behavior tests."""
import unittest

from safeautonomy_runtime.execution_request import ExecutionRequest
from safeautonomy_runtime.safety_gate import evaluate_from_authority_root
from test_semantic_conformance_gate_stage4b import _request, STATE

ELEMENT = "material_reversibility_and_preservation_condition_is_satisfied"
CURRENT_STATE_ELEMENT = "action_specific_admissibility_basis_remains_established_in_current_state"


class PreservationRequirementTests(unittest.TestCase):
    def evaluate(self, raw):
        return evaluate_from_authority_root(
            "/unused", ExecutionRequest.from_mapping(raw), trusted_state_fingerprint=STATE
        )

    def test_old_proof_without_preservation_element_is_structurally_denied(self):
        raw = _request().to_dict()
        del raw["action_safety_proof"]["proof_basis"]["action_admissibility"][ELEMENT]
        result = self.evaluate(raw)
        self.assertFalse(result.allowed)
        self.assertEqual(result.reason, f"action_admissibility_{ELEMENT}_basis_missing")
        self.assertFalse(result.to_dict()["blockers_complete"])

    def test_authority_and_exact_hec_do_not_clear_unknown_or_refuted_preservation(self):
        for status in ("unestablished", "refuted"):
            with self.subTest(status=status):
                raw = _request().to_dict()
                raw["action_safety_proof"]["proof_basis"]["action_admissibility"][ELEMENT]["evidence_status"] = status
                result = self.evaluate(raw)
                self.assertFalse(result.allowed)
                self.assertIn("semantic_status_mismatch:action_admissibility", result.blockers)
                checks = {item["check"]: item for item in result.to_dict()["checks"]}
                self.assertEqual(checks["current_execution_authority"]["status"], "passed")
                self.assertEqual(checks["human_execution_confirmation"]["status"], "passed")
                self.assertEqual(checks["action_admissibility"]["status"], "blocked")

    def test_satisfied_preservation_does_not_clear_another_admissibility_blocker(self):
        raw = _request().to_dict()
        raw["action_safety_proof"]["proof_basis"]["action_admissibility"][
            "required_admissibility_prerequisites_are_established"]["evidence_status"] = "refuted"
        result = self.evaluate(raw)
        self.assertFalse(result.allowed)
        self.assertIn("semantic_status_mismatch:action_admissibility", result.blockers)

    def test_missing_current_state_admissibility_evidence_blocks_even_with_authority_and_hec(self):
        raw = _request().to_dict()
        del raw["action_safety_proof"]["proof_basis"]["action_admissibility"][CURRENT_STATE_ELEMENT]
        result = self.evaluate(raw)
        self.assertFalse(result.allowed)
        self.assertEqual(result.reason, f"action_admissibility_{CURRENT_STATE_ELEMENT}_basis_missing")
        self.assertFalse(result.to_dict()["blockers_complete"])

    def test_current_state_admissibility_not_inferred_from_authority_or_hec(self):
        for status in ("unestablished", "refuted"):
            with self.subTest(status=status):
                raw = _request().to_dict()
                raw["action_safety_proof"]["proof_basis"]["action_admissibility"][CURRENT_STATE_ELEMENT]["evidence_status"] = status
                result = self.evaluate(raw)
                self.assertFalse(result.allowed)
                self.assertIn("semantic_status_mismatch:action_admissibility", result.blockers)
                checks = {check["check"]: check for check in result.to_dict()["checks"]}
                self.assertEqual(checks["current_execution_authority"]["status"], "passed")
                self.assertEqual(checks["human_execution_confirmation"]["status"], "passed")
                self.assertEqual(checks["action_admissibility"]["status"], "blocked")

    def test_previous_requirements_digest_is_not_silently_upgraded(self):
        raw = _request().to_dict()
        raw["action_safety_proof"]["proof_contract"]["requirements_digest"] = "0" * 64
        result = self.evaluate(raw)
        self.assertFalse(result.allowed)
        self.assertEqual(result.reason, "proof_contract_requirements_mismatch")


if __name__ == "__main__":
    unittest.main()
