"""F09: regression guard for formerly undiscovered safety test and legacy smokes.

Read-only assertions: no live state is opened or changed by the discovery checks.
Historical test material stays available via an explicit opt-in legacy runner.
"""
from pathlib import Path
import os
import unittest

ROOT = Path(os.environ.get("SAFEAUTONOMY_V4_ROOT")
            or Path(__file__).resolve().parents[2])
TESTS = ROOT / "11_TESTS"
SOURCE = ROOT / "10_RUNTIME/typescript/src"


class CarbonF09SuiteDiscoveryTests(unittest.TestCase):
    def test_agent_scope_proposal_regression_is_a_discovered_method(self):
        from test_state_store import ContinuityTest

        expected = "test_agent_control_proposals_never_assign_work_or_constraints"
        discovered = unittest.defaultTestLoader.getTestCaseNames(ContinuityTest)
        self.assertIn(expected, discovered)
        self.assertGreaterEqual(len(discovered), 19)
        self.assertTrue(callable(getattr(ContinuityTest, expected)))
        self.assertEqual((TESTS / "python/test_state_store.py").read_text().count(
            "def " + expected + "("), 1)

    def test_default_js_smokes_exclude_retired_transports(self):
        archived = {"emergency_paged_transport_smoke.mjs",
                    "generic_context_paged_transport_smoke.mjs"}
        ordinary = {p.name for p in TESTS.glob("*_smoke.mjs")}
        self.assertIn("current_unified_transport_smoke.mjs", ordinary)
        self.assertTrue(archived.isdisjoint(ordinary))
        self.assertGreaterEqual(len(ordinary), 11)
        for name in archived:
            archived_file = TESTS / "LEGACY_SMOKE" / name
            self.assertTrue(archived_file.is_file())
            self.assertGreater(archived_file.stat().st_size, 1000)

    def test_current_runtime_keeps_native_context_run_bridge(self):
        index = (SOURCE / "index.ts").read_text()
        bridge = (SOURCE / "context-pages.ts").read_text()
        self.assertIn('import {NativeContextPageRuns} from "./context-pages.js"', index)
        self.assertIn("export class NativeContextPageRuns", bridge)
        self.assertIn("export class VerifiedContextPages", bridge)
        self.assertNotIn("VerifiedContextPages", index)
        self.assertNotIn("VerifiedEmergencyPages", index)
        unified = (SOURCE / "p4c5-context-adapter.ts").read_text()
        self.assertIn("UnifiedVerifiedNextCall", unified)
        self.assertIn("export class UnifiedVerifiedNextCall",
                      (SOURCE / "verified-next-call.ts").read_text())


if __name__ == "__main__":
    unittest.main()
