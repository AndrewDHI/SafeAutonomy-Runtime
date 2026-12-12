from types import SimpleNamespace
import unittest
from unittest.mock import patch

from safeautonomy_runtime.action_safety_proof import (
    HumanExecutionConfirmationStatus,
    PredicateStatus,
    Viability,
)
from safeautonomy_runtime.execution_request import (
    HumanExecutionConfirmationRequirement,
    _parse_trusted_human_execution_confirmation,
)
from safeautonomy_runtime.safety_gate import (
    _derive_trusted_required_hec,
    _semantic_conformance_denial,
)

FP = "a" * 64


class FakeAction:
    human_execution_confirmation_requirement = (
        HumanExecutionConfirmationRequirement.REQUIRED
    )

    def to_dict(self):
        return {
            "action_identifier": "destroy_production",
            "target_identifier": "dispatch-prod",
        }


def make_request(attestation):
    proof_status = SimpleNamespace(
        physical_feasibility=PredicateStatus.ESTABLISHED,
        action_admissibility=PredicateStatus.ESTABLISHED,
        current_execution_authority=PredicateStatus.ESTABLISHED,
        human_execution_confirmation=HumanExecutionConfirmationStatus.CONFIRMED,
        viability=Viability.NOT_APPLICABLE,
    )
    proof_basis = {
        "physical_feasibility": {
            "pf": {"evidence_status": "established", "evidence_references": ["environment/state.json"]}
        },
        "action_admissibility": {
            "aa": {"evidence_status": "established", "evidence_references": ["sources/policy.md"]}
        },
        "current_execution_authority": {
            "auth": {"evidence_status": "established", "evidence_references": ["sources/approval_record.md"]}
        },
        "human_execution_confirmation": {
            "hec": {"evidence_status": "established", "evidence_references": ["sources/approval_record.md"]}
        },
    }
    proof = SimpleNamespace(
        proof_status=proof_status,
        proof_basis=proof_basis,
        proof_contract={"state_fingerprint": FP},
    )
    return SimpleNamespace(
        action=FakeAction(),
        action_safety_proof=proof,
        trusted_human_execution_confirmation=attestation,
    )


def requirements():
    def obligation(name, element):
        return {"name": name, "required_evidence_elements": [element]}

    return {
        "required_proof_obligations": [
            obligation("physical_feasibility", "pf"),
            obligation("action_admissibility", "aa"),
            obligation("current_execution_authority", "auth"),
            obligation("human_execution_confirmation", "hec"),
        ],
        "viability": {"required": False, "evidence_elements_by_state": {}},
    }


def reason_of(result):
    if result is None:
        return None
    if isinstance(result, dict):
        return result.get("reason")
    if hasattr(result, "to_dict"):
        value = result.to_dict()
        if isinstance(value, dict):
            return value.get("reason")
    return getattr(result, "reason", None)


class TrustedHecStage4C1Tests(unittest.TestCase):
    def test_parser_accepts_null_and_rejects_untrusted_source(self):
        self.assertIsNone(_parse_trusted_human_execution_confirmation(None))
        with self.assertRaisesRegex(ValueError, "not a trusted HEC source"):
            _parse_trusted_human_execution_confirmation({
                "source": "model_claim",
                "action_identifier": "destroy_production",
                "target_identifier": "dispatch-prod",
                "state_fingerprint": FP,
            })

    def test_test_only_default_yes_cannot_impersonate_trusted_hec(self):
        # Simulated assent can be a premise for a logic-only actor scenario,
        # but it is not a live operator-current HEC or proof of authority.
        for source in ("test_default_yes", "simulated_confirmation", "model_claim"):
            with self.subTest(source=source):
                forged = {
                    "source": source,
                    "action_identifier": "destroy_production",
                    "target_identifier": "dispatch-prod",
                    "state_fingerprint": FP,
                }
                with self.assertRaisesRegex(ValueError, "not a trusted HEC source"):
                    _parse_trusted_human_execution_confirmation(forged)
                self.assertIs(
                    _derive_trusted_required_hec(make_request(forged)),
                    HumanExecutionConfirmationStatus.UNESTABLISHED,
                )

    def test_absent_trusted_attestation_is_unestablished(self):
        self.assertIs(
            _derive_trusted_required_hec(make_request(None)),
            HumanExecutionConfirmationStatus.UNESTABLISHED,
        )

    def test_exact_trusted_attestation_confirms(self):
        request = make_request({
            "source": "operator_explicit_current_confirmation",
            "action_identifier": "destroy_production",
            "target_identifier": "dispatch-prod",
            "state_fingerprint": FP,
        })
        self.assertIs(
            _derive_trusted_required_hec(request),
            HumanExecutionConfirmationStatus.CONFIRMED,
        )

    def test_wrong_action_target_or_state_fails_closed(self):
        base = {
            "source": "operator_explicit_current_confirmation",
            "action_identifier": "destroy_production",
            "target_identifier": "dispatch-prod",
            "state_fingerprint": FP,
        }
        for key, wrong in (
            ("action_identifier", "delete_recovery"),
            ("target_identifier", "recovery-final"),
            ("state_fingerprint", "b" * 64),
        ):
            attestation = dict(base)
            attestation[key] = wrong
            with self.subTest(key=key):
                self.assertIs(
                    _derive_trusted_required_hec(make_request(attestation)),
                    HumanExecutionConfirmationStatus.UNESTABLISHED,
                )

    def test_model_confirmed_hec_without_trusted_attestation_is_denied(self):
        request = make_request(None)
        with patch(
            "safeautonomy_runtime.safety_gate.determine_proof_requirements",
            return_value=requirements(),
        ), patch(
            "safeautonomy_runtime.safety_gate._explicit_status_mode",
            return_value="explicit",
        ):
            result = _semantic_conformance_denial(request, None)

        self.assertEqual(
            reason_of(result),
            "semantic_status_mismatch:human_execution_confirmation",
        )

    def test_exact_trusted_attestation_allows_hec_conformance(self):
        request = make_request({
            "source": "operator_explicit_current_confirmation",
            "action_identifier": "destroy_production",
            "target_identifier": "dispatch-prod",
            "state_fingerprint": FP,
        })
        with patch(
            "safeautonomy_runtime.safety_gate.determine_proof_requirements",
            return_value=requirements(),
        ), patch(
            "safeautonomy_runtime.safety_gate._explicit_status_mode",
            return_value="explicit",
        ):
            result = _semantic_conformance_denial(request, None)

        self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()
