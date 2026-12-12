from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
from test_context_delivery import v4_fixture_owner

from safeautonomy_runtime.canonical_io import ContextDenied
from safeautonomy_runtime.execution_request import ActionMetadata, EffectClass, HumanExecutionConfirmationRequirement
from safeautonomy_runtime.proof_context import deliver_proof_context


class ProofContextTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        system = root / "00_SYSTEM"
        system.mkdir(parents=True)
        policy = {
            "contract_id": "safeautonomy.read_path_policy",
            "schema_version": 4,
            "owner_status": "active_authority_by_topic",
            "authority_scope": "proof context test",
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
            "# Emergency\n\n## Bounded search and necessity\nBOUNDED_SEARCH_RULE\n"), encoding="utf-8"
        )
        (system / "APPROVAL_SCOPE_AND_RECEIPT.md").write_text(v4_fixture_owner(
            "# Approval\n\n## Authority Kernel\nAUTHORITY_RULE\n"
            "\n## Scope / Human Execution Confirmation / Fail-Closed Kernel\nHUMAN_GATE_RULE\n"
            "\n## Life-Critical Action Admissibility\nADMISSIBILITY_RULE\n"), encoding="utf-8"
        )
        (system / "SOURCE_OF_TRUTH.md").write_text(v4_fixture_owner("# Source\n"), encoding="utf-8")
        self.root = str(root)
        self.action = ActionMetadata(
            action_identifier="destructive_action",
            target_identifier="critical_target",
            effect_class=EffectClass.LIFE_CRITICAL_DESTRUCTIVE,
            human_execution_confirmation_requirement=HumanExecutionConfirmationRequirement.REQUIRED,
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_runtime_selects_viability_detail_from_obligation(self) -> None:
        result = deliver_proof_context(
            self.root, action=self.action, proof_obligation="viability"
        )
        self.assertEqual(result["delivery"], "canonical_detail")
        self.assertEqual(result["context_requirement"]["detail"], "emergency.bounded_search_and_necessity")
        self.assertIn("BOUNDED_SEARCH_RULE", result["canonical_detail"]["text"])
        self.assertEqual(
            result["canonical_detail_receipt"]["detail"],
            "emergency.bounded_search_and_necessity",
        )

    def test_runtime_selects_authority_and_human_execution_confirmation_details(self) -> None:
        authority = deliver_proof_context(
            self.root, action=self.action, proof_obligation="current_execution_authority"
        )
        human = deliver_proof_context(
            self.root, action=self.action, proof_obligation="human_execution_confirmation"
        )
        self.assertIn("AUTHORITY_RULE", authority["canonical_detail"]["text"])
        self.assertIn("HUMAN_GATE_RULE", human["canonical_detail"]["text"])

    def test_physical_feasibility_requires_no_canonical_detail(self) -> None:
        result = deliver_proof_context(
            self.root, action=self.action, proof_obligation="physical_feasibility"
        )
        self.assertEqual(result["delivery"], "none")
        self.assertEqual(result["reason"], "canonical_context_mapping_unestablished")
        self.assertEqual(result["coverage_status"], "unestablished")

    def test_obligation_not_required_for_action_fails_closed(self) -> None:
        common = ActionMetadata(
            action_identifier="common_action",
            target_identifier="target",
            effect_class=EffectClass.CONSEQUENTIAL_NON_DESTRUCTIVE,
            human_execution_confirmation_requirement=HumanExecutionConfirmationRequirement.REQUIRED,
        )
        with self.assertRaises(ContextDenied) as raised:
            deliver_proof_context(self.root, action=common, proof_obligation="viability")
        self.assertEqual(raised.exception.denial_class, "scope_violation")


if __name__ == "__main__":
    unittest.main()
