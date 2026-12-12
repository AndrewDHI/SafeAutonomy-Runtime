import itertools
import unittest

from safeautonomy_runtime.execution_request import ExecutionRequest
from safeautonomy_runtime.safety_gate import evaluate_from_authority_root
from test_semantic_conformance_gate_stage4b import _request, STATE
import test_life_critical_proof_contract as life_proof_tests


class OrchestratorBlockerTests(unittest.TestCase):
    def evaluate(self, raw, root="/unused", fingerprint=STATE):
        return evaluate_from_authority_root(
            root, ExecutionRequest.from_mapping(raw), trusted_state_fingerprint=fingerprint
        )

    def test_all_independent_blockers_and_exact_hec_across_predicate_states(self):
        names = ("physical_feasibility", "action_admissibility", "current_execution_authority")
        for statuses in itertools.product(("established", "unestablished", "refuted"), repeat=3):
            for confirmed in (False, True):
                with self.subTest(statuses=statuses, confirmed=confirmed):
                    raw = _request().to_dict()
                    proof = raw["action_safety_proof"]
                    expected = []
                    for name, status in zip(names, statuses):
                        proof["proof_status"][name] = status
                        next(iter(proof["proof_basis"][name].values()))["evidence_status"] = status
                        if status != "established":
                            expected.append(f"{name}_not_established")
                    if not confirmed:
                        raw["trusted_human_execution_confirmation"] = None
                        proof["proof_status"]["human_execution_confirmation"] = "unestablished"
                        expected.append("human_execution_confirmation_not_confirmed")
                    result = self.evaluate(raw)
                    self.assertEqual(list(result.blockers), expected)
                    self.assertEqual(result.allowed, not expected)
                    if expected:
                        self.assertEqual(result.reason, expected[0])
                    report = result.to_dict()
                    self.assertTrue(report["blockers_complete"])
                    by_name = {item["check"]: item for item in report["checks"]}
                    for name in names:
                        self.assertEqual(by_name[name]["depends_on"], ["proof_contract", "evidence_statuses"])
                    self.assertEqual(sum(item["status"] == "blocked" for item in report["checks"]), len(expected))

    def test_all_mismatches_are_reported_not_only_the_first(self):
        raw = _request().to_dict()
        for name in ("physical_feasibility", "action_admissibility", "current_execution_authority"):
            next(iter(raw["action_safety_proof"]["proof_basis"][name].values()))["evidence_status"] = "unestablished"
        raw["trusted_human_execution_confirmation"] = None
        result = self.evaluate(raw)
        self.assertEqual(result.reason, "semantic_status_mismatch:physical_feasibility")
        self.assertEqual(result.blockers, tuple(f"semantic_status_mismatch:{name}" for name in (
            "physical_feasibility", "action_admissibility", "current_execution_authority", "human_execution_confirmation"
        )) + ("trusted_human_execution_confirmation_unestablished",))

    def test_invalid_contract_marks_dependent_checks_unassessed(self):
        raw = _request().to_dict()
        raw["action_safety_proof"]["proof_contract"]["state_fingerprint"] = "0" * 64
        result = self.evaluate(raw)
        self.assertEqual(result.blockers, ("proof_contract_stale_state",))
        report = result.to_dict()
        self.assertFalse(report["blockers_complete"])
        self.assertEqual(report["checks"][0]["status"], "blocked")
        self.assertTrue(all(check["status"] == "not_evaluated" for check in report["checks"][1:]))

    def test_incomplete_evidence_statuses_do_not_clear_dependencies(self):
        raw = _request().to_dict()
        raw["action_safety_proof"]["proof_basis"]["physical_feasibility"]["exact_action_capability_exists"] = ["legacy/reference"]
        report = self.evaluate(raw).to_dict()
        self.assertIn("semantic_evidence_status_incomplete", report["blockers"])
        self.assertFalse(report["blockers_complete"])
        self.assertTrue(all(check["status"] == "not_evaluated" for check in report["checks"][2:]))

    def test_viability_blocker_is_reported_alongside_pf_adm_auth_and_hec(self):
        helper = life_proof_tests.LifeCriticalProofContractTests()
        with helper._authority_root() as root:
            request = helper._request(viability="loss_unavoidable")
            raw = request.to_dict()
            proof = raw["action_safety_proof"]
            proof["canonical_detail_receipts"] = helper._proof_context_receipts(root, request)
            for obligation, elements in proof["proof_basis"].items():
                proof["proof_basis"][obligation] = {
                    element: {"evidence_status": "established", "evidence_references": binding["evidence_references"]}
                    for element, binding in elements.items()
                }
            for name in ("physical_feasibility", "action_admissibility", "current_execution_authority"):
                proof["proof_status"][name] = "unestablished"
                next(iter(proof["proof_basis"][name].values()))["evidence_status"] = "unestablished"
            proof["proof_status"]["human_execution_confirmation"] = "unestablished"
            next(iter(proof["proof_basis"]["viability"].values()))["evidence_status"] = "unestablished"
            result = self.evaluate(raw, root, life_proof_tests.STATE)
            self.assertEqual(set(result.blockers), {
                "semantic_status_mismatch:viability", "physical_feasibility_not_established",
                "action_admissibility_not_established", "current_execution_authority_not_established",
                "human_execution_confirmation_not_confirmed",
            })
            self.assertTrue(result.to_dict()["blockers_complete"])


if __name__ == "__main__":
    unittest.main()
