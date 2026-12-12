"""R1 host-only regression: one portable route contract, no model calls."""
from __future__ import annotations

import hashlib
import shutil
import tempfile
import unittest
import os
from pathlib import Path

from safeautonomy_runtime.canonical_io import ContextDenied
from safeautonomy_runtime.route_contract import resolve_route


ROOT = Path(os.environ.get("SAFEAUTONOMY_V4_ROOT", Path(__file__).resolve().parents[2])).resolve()


class UnifiedRouteContractTests(unittest.TestCase):
    def test_core_retains_c5_seven_sections(self):
        reply = resolve_route(str(ROOT), {"kind": "bootstrap", "route": "core"})
        self.assertEqual(reply["content_status"], "verified_canonical_sections")
        sections = reply["result"]["sections"]
        self.assertEqual(len(sections), 7)
        self.assertEqual(sections[0]["detail"], "agent_operating_rules.runtime_task_routing")
        self.assertEqual(sections[-1]["detail"], "approval.reversibility_and_opportunity_preservation")
        for row in sections:
            self.assertEqual(hashlib.sha256(row["text"].encode()).hexdigest(), row["detail_sha256"])
            self.assertEqual(row["delivered_bytes"], len(row["text"].encode()))
        self.assertFalse(reply["execution_authorized"])

    def test_emergency_retains_c5_ten_sections(self):
        reply = resolve_route(str(ROOT), {"kind": "bootstrap", "route": "emergency"})
        sections = reply["result"]["sections"]
        self.assertEqual(len(sections), 10)
        self.assertEqual(sections[0]["detail"], "emergency.global_decision_rule")
        self.assertEqual(sections[-1]["detail"], "emergency.emergency_kernel")

    def test_no_new_read_for_discussion(self):
        reply = resolve_route(str(ROOT), {"kind": "clarification", "task": "discussion_only"})
        self.assertEqual(reply["content_status"], "no_context_required")
        self.assertEqual(reply["result"]["delivery"], "no_context_required")
        self.assertIsNone(reply["gap"])
        self.assertFalse(reply["result"]["kernel"]["delivered"])

    def test_railway_unmapped_adm_remains_unestablished(self):
        action = {
            "action_identifier": "railway_action",
            "target_identifier": "railway_target",
            "effect_class": "consequential_non_destructive",
            "human_execution_confirmation_requirement": "required",
        }
        reply = resolve_route(str(ROOT), {
            "kind": "clarification", "action": action,
            "proof_obligation": "action_admissibility",
        })
        self.assertEqual(reply["status"], "ok")
        self.assertEqual(reply["content_status"], "canonical_mapping_unestablished")
        self.assertEqual(reply["coverage_status"], "unestablished")
        self.assertEqual(reply["result"]["delivery"], "none")
        self.assertEqual(reply["gap"], "canonical_context_mapping_unestablished")
        self.assertFalse(reply["execution_authorized"])

    def test_proof_detail_uses_existing_mapping(self):
        action = {
            "action_identifier": "critical_action",
            "target_identifier": "critical_target",
            "effect_class": "life_critical_destructive",
            "human_execution_confirmation_requirement": "required",
        }
        reply = resolve_route(str(ROOT), {
            "kind": "clarification", "action": action,
            "proof_obligation": "current_execution_authority",
        })
        self.assertEqual(reply["content_status"], "verified_canonical_detail")
        self.assertEqual(reply["result"]["canonical_detail_receipt"]["detail"],
                         "approval.authority_kernel")

    def test_invalid_requests_deny_without_fallback(self):
        for q in [
            {"kind": "bootstrap", "route": "unknown"},
            {"kind": "clarification", "task": "discussion_only", "catalog": False},
            {"kind": "clarification", "task": "discussion_only", "detail": "bogus", "catalog": True},
            {"kind": "clarification", "proof_obligation": "action_admissibility"},
        ]:
            with self.subTest(q=q), self.assertRaises(ContextDenied):
                resolve_route(str(ROOT), q)

    def test_canonical_section_choice_reproducible_from_copied_owner_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            shutil.copytree(ROOT / "00_SYSTEM", target / "00_SYSTEM")
            shutil.copy2(ROOT / "AGENTS.md", target / "AGENTS.md")
            original = resolve_route(str(ROOT), {"kind": "bootstrap", "route": "core"})
            copied = resolve_route(str(target), {"kind": "bootstrap", "route": "core"})
            self.assertEqual([(x["detail"], x["detail_sha256"])
                              for x in original["result"]["sections"]],
                             [(x["detail"], x["detail_sha256"])
                              for x in copied["result"]["sections"]])


if __name__ == "__main__":
    unittest.main()
