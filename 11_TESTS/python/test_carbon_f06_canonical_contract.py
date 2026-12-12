"""F06: Canonical statements agree with *current* code and tool exposure.

Checks historical governance approvals separately from runtime availability.
Never mutates owners, config, tool grants or any records.
"""
from pathlib import Path
import json
import os
import unittest


ROOT = Path(os.environ.get("SAFEAUTONOMY_V4_ROOT") or
            Path(__file__).resolve().parents[2])
OWNER = ROOT / "00_SYSTEM"


class CarbonF06CanonicalContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.approval = (OWNER / "APPROVAL_SCOPE_AND_RECEIPT.md").read_text()
        cls.memory = (OWNER / "MEMORY_RULES.md").read_text()
        cls.startup = (OWNER / "SESSION_START_PROTOCOL.md").read_text()
        cls.git = (OWNER / "GIT_WORKFLOW.md").read_text()
        cls.truth = (OWNER / "SOURCE_OF_TRUTH.md").read_text()
        cls.index = (ROOT / "10_RUNTIME/typescript/src/index.ts").read_text()

    def test_two_independent_approved_scopes_not_blanket_writes(self):
        for source in (self.approval, self.memory):
            with self.subTest(source=source[:32]):
                self.assertIn("2026-11-15", source)
                self.assertIn("safeautonomy_learning_candidate_record", source)
                self.assertIn("safeautonomy_remark_record", source)
                self.assertIn("create-only", source)
                self.assertIn("disabled", source.lower())
        self.assertIn("No general write", self.approval)

    def test_inactive_refers_to_record_not_permission(self):
        self.assertIn('status of a standing governance delegation', self.approval)
        self.assertIn('record state, not a callable tool', self.memory)
        self.assertNotIn('separate inactive candidate-recording delegation', self.approval)
        self.assertNotIn('only the v4 candidate-only recording grant', self.approval)

    def test_current_main_profile_does_not_expose_writers(self):
        path = Path.home() / ".openclaw-sa-v4-review/openclaw.json"
        if not path.is_file():
            self.skipTest("Live OpenClaw profile absent on standalone portable copy")
        j = json.loads(path.read_text())
        expected = {"safeautonomy_read", "safeautonomy_files",
                    "safeautonomy_context", "safeautonomy_normative_claim"}
        self.assertEqual(set(j["tools"]["allow"]), expected)
        self.assertEqual(set(j["agents"]["entries"]["main"]["tools"]["allow"]), expected)
        self.assertEqual(j["plugins"]["entries"]["safeautonomy-runtime"]["config"].get("executionPlans", []), [])

    def test_legacy_workflow_state_hooks_are_not_claimed_active(self):
        for doc in (self.startup, self.git):
            with self.subTest(doc=doc[:36]):
                self.assertIn("workflow-state", doc)
                self.assertIn("NOT", doc)
                self.assertNotIn("use the Python workflow-state Runtime", doc)
                self.assertNotIn("registered passive technical Continuity hooks", doc)
        self.assertNotIn('from "./workflow-state', self.index)
        self.assertNotIn('from "./workflow-lifecycle', self.index)
        self.assertIn('api.on("before_prompt_build"', self.index)
        self.assertIn('api.on("agent_end"', self.index)

    def test_truth_owner_links_are_explicit_and_files_exist(self):
        for rel in ("AGENT_OPERATING_RULES.md",
                    "EMERGENCY_PROTOCOL.md", "READ_PATH_POLICY.json"):
            with self.subTest(owner=rel):
                self.assertIn("00_SYSTEM/" + rel, self.truth)
                self.assertTrue((OWNER / rel).is_file())

    def test_core_analytical_status_never_claims_executor_activation(self):
        for doc in (self.approval, self.memory, self.startup, self.git, self.truth):
            with self.subTest(doc=doc[:32]):
                self.assertIn("execution_authority: none", doc)
                self.assertIn("operational_mode: read_only_analysis", doc)


if __name__ == "__main__":
    unittest.main()
