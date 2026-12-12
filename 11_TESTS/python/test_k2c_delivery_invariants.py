"""M13/K2c host-side no-authority delivery regression; not a model acceptance test."""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path

from safeautonomy_runtime.canonical_io import ContextDenied
from safeautonomy_runtime.route_contract import resolve_route
from safeautonomy_runtime.p4c2_metadata_and_full_owners import resolve_prepared
from safeautonomy_runtime.p4c2_direct_references import resolve_direct_reference

ROOT = Path(os.environ.get("SAFEAUTONOMY_V4_ROOT", Path(__file__).resolve().parents[2])).resolve()
POLICY = ROOT / "00_SYSTEM/READ_PATH_POLICY.json"


class K2cDeliveryInvariants(unittest.TestCase):
    def setUp(self):
        self.registry = json.loads(POLICY.read_text(encoding="utf-8"))

    def test_plan_is_metadata_only_for_all_registered_routes(self):
        for task, policy in self.registry["task_policies"].items():
            with self.subTest(task=task):
                response = resolve_prepared(str(ROOT), {"mode": "plan", "task": task})
                self.assertEqual(response["required_owner_paths"], policy["required_reads"])
                self.assertIsNone(response["text"])
                self.assertFalse(response["mandatory_owners_delivered"])
                self.assertFalse(response["model_delivery_verified"])
                self.assertFalse(response["execution_authorized"])
                self.assertEqual(response["authority_effect"], "none")

    def test_task_context_delivers_every_mandatory_owner_whole_or_denies(self):
        for task, policy in self.registry["task_policies"].items():
            with self.subTest(task=task):
                if task == "emergency_safety_decision":
                    with self.assertRaises(ContextDenied):
                        resolve_prepared(str(ROOT), {"mode": "task_context", "task": task})
                    continue
                response = resolve_prepared(str(ROOT), {"mode": "task_context", "task": task})
                expected = policy["required_reads"]
                self.assertEqual(response["required_owner_paths"], expected)
                self.assertEqual([x["path"] for x in response["full_owner_sources"]], expected)
                self.assertEqual(response["source_total_bytes"], sum((ROOT / n).stat().st_size for n in expected))
                for item in response["full_owner_sources"]:
                    raw = (ROOT / item["path"]).read_bytes()
                    self.assertEqual(item["text"].encode(), raw)
                    self.assertEqual(item["bytes"], len(raw))
                    self.assertEqual(item["sha256"], hashlib.sha256(raw).hexdigest())
                    self.assertTrue(item["source_read_complete"])
                self.assertFalse(response["mandatory_owners_delivered"])
                self.assertFalse(response["model_delivery_verified"])
                self.assertFalse(response["execution_authorized"])
                self.assertEqual(response["changed"], "nothing")

    def test_bootstrap_overlap_is_source_text_not_permission_to_trim_full_owner(self):
        core = resolve_route(str(ROOT), {"kind": "bootstrap", "route": "core"})
        self.assertEqual(len(core["result"]["sections"]), 7)
        by_id = {x["detail"]: x for x in core["result"]["sections"]}
        context = resolve_prepared(str(ROOT), {"mode": "task_context", "task": "exact_scope_review"})
        self.assertEqual(context["full_owner_count"], 1)
        owner = context["full_owner_sources"][0]["text"]
        for section_id in (
            "agent_operating_rules.runtime_task_routing",
            "agent_operating_rules.review_recommendation_and_anti_loop_behavior",
        ):
            with self.subTest(section_id=section_id):
                section = by_id[section_id]
                self.assertIn(section["text"], owner)
                self.assertEqual(
                    hashlib.sha256(section["text"].encode()).hexdigest(),
                    section["detail_sha256"],
                )
        self.assertEqual(owner.encode(), (ROOT / "00_SYSTEM/AGENT_OPERATING_RULES.md").read_bytes())

    def test_unregistered_direct_reference_and_emergency_index_are_denied(self):
        unregistered = "approval.restricted_operation_human_execution_confirmation_check"
        with self.assertRaises(ContextDenied):
            resolve_direct_reference(
                str(ROOT),
                {"mode": "section", "section_id": unregistered},
                host_admitted_section_id=unregistered,
            )
        with self.assertRaises(ContextDenied):
            resolve_direct_reference(
                str(ROOT),
                {"mode": "index", "domain": "emergency"},
                host_admitted_domain="emergency",
            )
        with self.assertRaises(ContextDenied):
            resolve_direct_reference(
                str(ROOT),
                {"mode": "section", "section_id": "approval.scope_match"},
            )

    def test_registered_direct_reference_remains_exact_and_non_authorizing(self):
        self.assertEqual(len(self.registry["direct_references"]), 2)
        for section_id, record in self.registry["direct_references"].items():
            with self.subTest(section_id=section_id):
                response = resolve_direct_reference(
                    str(ROOT),
                    {"mode": "section", "section_id": section_id},
                    host_admitted_section_id=section_id,
                )
                self.assertEqual(response["owner_path"], record["owner"])
                self.assertEqual(response["heading"], record["heading"])
                self.assertIn(response["text"], (ROOT / record["owner"]).read_text())
                self.assertFalse(response["execution_authorized"])
                self.assertFalse(response["mandatory_owners_delivered"])
                self.assertFalse(response["model_delivery_verified"])
                self.assertEqual(response["changed"], "nothing")

    def test_missing_mandatory_owner_denied_without_substitution(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            shutil.copytree(ROOT / "00_SYSTEM", target / "00_SYSTEM")
            shutil.copy2(ROOT / "AGENTS.md", target / "AGENTS.md")
            (target / "00_SYSTEM/AGENT_OPERATING_RULES.md").unlink()
            with self.assertRaises(ContextDenied):
                resolve_prepared(str(target), {"mode": "task_context", "task": "exact_scope_review"})


if __name__ == "__main__":
    unittest.main()
