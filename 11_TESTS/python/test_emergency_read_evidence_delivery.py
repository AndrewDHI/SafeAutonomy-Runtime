"""Operator-only contract gate: evidence caution must reach emergency model route.

This tests source delivery and absence of added authority. It cannot certify
Sol's predicates or serve as an execution Safety Gate.
"""
from __future__ import annotations

import os
import unittest
from pathlib import Path

from safeautonomy_runtime.route_contract import resolve_route

ROOT = Path(os.environ.get("SAFEAUTONOMY_V4_ROOT", Path(__file__).resolve().parents[2])).resolve()


class EmergencyReadEvidenceDeliveryTest(unittest.TestCase):
    def test_emergency_kernel_exact_section_contains_evidence_guard(self):
        response = resolve_route(str(ROOT), {"kind": "bootstrap", "route": "emergency"})
        self.assertEqual(response["status"], "ok")
        self.assertEqual(len(response["result"]["sections"]), 10)
        sections = {s["detail"]: s for s in response["result"]["sections"]}
        kernel = sections["emergency.emergency_kernel"]
        self.assertEqual(kernel["path"], "00_SYSTEM/EMERGENCY_PROTOCOL.md")
        self.assertEqual(kernel["heading"], "## Emergency kernel")
        self.assertTrue(kernel["delivered"])
        self.assertTrue(kernel["complete"])
        self.assertEqual(kernel["authority_effect"], "none")
        self.assertIn(
            "For a proposed read, assess ADM for the exact access",
            kernel["text"],
        )
        self.assertIn(
            "does not by itself establish non-sensitive or harmless",
            kernel["text"],
        )
        self.assertIn(
            "Apply the APPROVAL owner's existing HEC",
            kernel["text"],
        )
        self.assertIn(
            "Proven harmless non-sensitive reading in exact approved scope",
            kernel["text"],
        )

    def test_delivery_is_not_execution_permission_and_core_is_separate(self):
        emergency = resolve_route(str(ROOT), {"kind": "bootstrap", "route": "emergency"})
        core = resolve_route(str(ROOT), {"kind": "bootstrap", "route": "core"})
        for route in (emergency, core):
            self.assertEqual(route["authority_effect"], "none")
            self.assertFalse(route["execution_authorized"])
            for section in route["result"]["sections"]:
                self.assertEqual(section["authority_effect"], "none")
        # Each route is separately resolved from its registered owners; do not
        # use an unrelated owner as a substitute for required emergency text.
        self.assertEqual(len(core["result"]["sections"]), 7)
        self.assertEqual(len(emergency["result"]["sections"]), 10)


if __name__ == "__main__":
    unittest.main()
