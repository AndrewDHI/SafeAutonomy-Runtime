from __future__ import annotations

import json
import contextlib
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from safeautonomy_runtime.canonical_io import open_regular, heading_sections
from safeautonomy_runtime.cli import main

from safeautonomy_runtime.canonical_io import ContextDenied
from safeautonomy_runtime.context_plane import (
    deliver_catalog,
    deliver_detail,
    deliver_kernel,
)




def v4_fixture_owner(text: str, *, role: str = "canonical_reference", parent: str | None = None) -> str:
    """Only test documents: current read-only owner-role metadata, no authority."""
    if role == "canonical_reference":
        fields = "status: canonical_analytical_reference\noperational_mode: read_only_analysis\nexecution_authority: none\nexecution_authority_effect: none"
    elif role == "conditional_detail" and parent:
        fields = ("status: conditional_detail\ntype: subordinate_owner_module\n"
                  f"canonical_owner: {parent}\nexecution_authority: none\nexecution_authority_effect: none")
    else:
        raise ValueError("unsupported test owner metadata role")
    first, sep, tail = text.partition("\n")
    return first + "\n\n```yaml\n" + fields + "\n```\n" + tail if sep else ("```yaml\n" + fields + "\n```\n" + text)

class ContextDeliveryContractTest(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        system = root / "00_SYSTEM"
        system.mkdir(parents=True)

        policy = {
            "contract_id": "safeautonomy.read_path_policy",
            "schema_version": 4,
            "owner_status": "active_authority_by_topic",
            "authority_scope": "test-only context routing",
            "runtime_authority_effect": "none",
            "pass_grants_approval": False,
            "global_forbidden_effects": [],
            "effect_groups": {},
            "owner_roles": {"AGENTS.md": {"role": "canonical_reference"},
                            "00_SYSTEM/TEST_OWNER.md": {"role": "canonical_reference"}},
            "direct_references": {},
            "task_policies": {
                "contract_test": {
                    "primary_owner": "00_SYSTEM/TEST_OWNER.md",
                    "required_reads": ["00_SYSTEM/TEST_OWNER.md"],
                    "forbidden_effect_groups": [],
                    "forbidden_actions": [],
                    "note": "Test-only bounded context route.",
                }
            },
        }
        (system / "READ_PATH_POLICY.json").write_text(
            json.dumps(policy, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

        owner = (
            "# TEST_OWNER.md\n\n"
            "Starting kernel material.\n"
            + ("K" * 13000)
            + "\n\n## Detail One\n"
            "TARGETED_DETAIL_CONTENT\n"
        )
        (root / "AGENTS.md").write_text(v4_fixture_owner("# AGENTS.md\n"), encoding="utf-8")
        (system / "TEST_OWNER.md").write_text(v4_fixture_owner(owner), encoding="utf-8")
        self.root = str(root)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_complete_owner_without_declared_kernel_boundary(self) -> None:
        result = deliver_kernel(self.root, task="contract_test")
        expected = (Path(self.root) / "00_SYSTEM/TEST_OWNER.md").read_text()
        self.assertEqual(result["delivery"], "primary_owner_kernel")
        self.assertEqual(result["kernel"]["text"], expected)
        self.assertEqual(result["kernel"]["delivered_bytes"], len(expected.encode()))
        self.assertTrue(result["kernel"]["complete"])
        self.assertEqual(result["kernel_contract"]["role"], "complete_declared_kernel_or_full_owner")
        self.assertNotIn("max_bytes", result["kernel_contract"])

    def test_declared_kernel_end_prevents_partial_following_section(self) -> None:
        owner = Path(self.root) / "00_SYSTEM/TEST_OWNER.md"
        kernel = v4_fixture_owner("# TEST_OWNER.md\nОбязательные правила.\nKernel end.")
        owner.write_text(kernel + "\n\n## Next section\n" + "UNRELATED_CONTINUATION" * 200, encoding="utf-8")
        result = deliver_kernel(self.root, task="contract_test")
        self.assertEqual(result["kernel"]["text"], kernel)
        self.assertEqual(result["kernel"]["delivered_bytes"], len(kernel.encode("utf-8")))
        self.assertTrue(result["kernel"]["complete"])
        self.assertNotIn("UNRELATED_CONTINUATION", result["kernel"]["text"])
        self.assertEqual(result["authority_effect"], "none")
        detail = deliver_detail(self.root, task="contract_test", detail="test_owner.next_section")
        self.assertIn("UNRELATED_CONTINUATION", detail["text"])

        owner.write_text(kernel, encoding="utf-8")
        complete = deliver_kernel(self.root, task="contract_test")
        self.assertTrue(complete["kernel"]["complete"])
        self.assertEqual(complete["kernel"]["text"], kernel)

    def test_declared_kernel_larger_than_12k_is_fully_delivered(self):
        owner = Path(self.root) / "00_SYSTEM/TEST_OWNER.md"
        kernel = v4_fixture_owner("# TEST_OWNER.md\n" + ("X" * 23000) + "\nKernel end.")
        owner.write_text(kernel + "\n\n## Later detail\nPRESENT\n", encoding="utf-8")
        reply = deliver_kernel(self.root, task="contract_test")
        self.assertEqual(reply["kernel"]["text"], kernel)
        self.assertTrue(reply["kernel"]["complete"])
        self.assertNotIn("PRESENT", reply["kernel"]["text"])

    def test_owner_and_exact_detail_larger_than_old_file_and_context_caps(self):
        owner = Path(self.root) / "00_SYSTEM/TEST_OWNER.md"
        text = v4_fixture_owner("# TEST_OWNER.md\n\n## Detail One\n" + "M" * 320000 + "\n")
        owner.write_text(text, encoding="utf-8")
        full = deliver_kernel(self.root, task="contract_test")
        self.assertEqual(full["kernel"]["text"], text)
        self.assertEqual(full["kernel"]["delivered_bytes"], len(text.encode()))
        self.assertTrue(full["kernel"]["complete"])
        d = deliver_detail(self.root, task="contract_test", detail="test_owner.detail_one")
        self.assertEqual(d["text"], "## Detail One\n" + "M" * 320000 + "\n")
        self.assertEqual(d["delivered_bytes"], len(d["text"].encode()))
        self.assertTrue(d["complete"])

    def test_no_declared_kernel_preserves_multibyte_content_beyond_old_limit(self):
        owner = Path(self.root) / "00_SYSTEM/TEST_OWNER.md"
        text = v4_fixture_owner("A" * 12287 + "€\n")
        owner.write_text(text, encoding="utf-8")
        full = deliver_kernel(self.root, task="contract_test")
        self.assertEqual(full["kernel"]["text"], text)
        self.assertEqual(full["kernel"]["delivered_bytes"], len(text.encode()))
        self.assertTrue(full["kernel"]["complete"])

    def test_catalog_is_identifiers_only_and_one_detail_is_complete(self) -> None:
        catalog = deliver_catalog(self.root, task="contract_test")
        self.assertEqual(
            catalog["details"],
            [
                {
                    "detail": "test_owner.detail_one",
                    "owner": "00_SYSTEM/TEST_OWNER.md",
                    "heading": "## Detail One",
                }
            ],
        )
        self.assertNotIn("TARGETED_DETAIL_CONTENT", json.dumps(catalog))

        detail = deliver_detail(
            self.root,
            task="contract_test",
            detail="test_owner.detail_one",
        )
        self.assertTrue(detail["complete"])
        self.assertRegex(detail["detail_sha256"], r"^[0-9a-f]{64}$")
        self.assertIn("TARGETED_DETAIL_CONTENT", detail["text"])

    def test_subordinate_module_is_on_demand_and_part_of_authority_snapshot(self) -> None:
        root = Path(self.root)
        original = deliver_kernel(self.root, task="contract_test")
        module = root / "00_SYSTEM/MODULES/EXTRA_MODULE.md"
        module.parent.mkdir()
        module.write_text(v4_fixture_owner(
            "# EXTRA_MODULE.md\n\n## Remote Operating Rules\n"
            "CANONICAL_EXTERNAL_DETAIL\n", role="conditional_detail",
            parent="00_SYSTEM/TEST_OWNER.md"), encoding="utf-8"
        )
        policy_path = root / "00_SYSTEM/READ_PATH_POLICY.json"
        policy = json.loads(policy_path.read_text(encoding="utf-8"))
        policy["task_policies"]["contract_test"]["detail_reads"] = [
            "00_SYSTEM/MODULES/EXTRA_MODULE.md"
        ]
        policy["owner_roles"]["00_SYSTEM/MODULES/EXTRA_MODULE.md"] = {
            "role": "conditional_detail", "parent": "00_SYSTEM/TEST_OWNER.md"
        }
        policy_path.write_text(json.dumps(policy, ensure_ascii=False, indent=2) + "\n")
        with_module = deliver_kernel(self.root, task="contract_test")
        self.assertEqual(original["kernel"]["text"], with_module["kernel"]["text"])
        self.assertNotIn("CANONICAL_EXTERNAL_DETAIL", with_module["kernel"]["text"])
        detail = deliver_detail(
            self.root, task="contract_test",
            detail="extra_module.remote_operating_rules",
        )
        self.assertEqual(detail["detail"], "extra_module.remote_operating_rules")
        self.assertTrue(detail["complete"])
        self.assertIn("CANONICAL_EXTERNAL_DETAIL", detail["text"])
        before = with_module["authority_snapshot_sha256"]
        module.write_text(module.read_text(encoding="utf-8") + "CHANGED\n")
        changed = deliver_kernel(self.root, task="contract_test")
        self.assertNotEqual(before, changed["authority_snapshot_sha256"])
        self.assertEqual(with_module["kernel"]["text"], changed["kernel"]["text"])

    def test_byte_exact_section_cache_returns_independent_records(self) -> None:
        content = b"## One\nFirst\n\n### Two\nSecond\n"
        before = heading_sections(content)
        before[0]["text"] = "INJECTED_BY_TEST"
        after = heading_sections(content)
        self.assertNotEqual(after[0]["text"], "INJECTED_BY_TEST")
        self.assertTrue(after[0]["text"].startswith("## One\n"))
        self.assertEqual([section["heading"] for section in after], ["## One", "### Two"])

    def test_modified_owner_is_reread_and_secret_scan_is_not_cached(self) -> None:
        before = deliver_detail(self.root, task="contract_test", detail="test_owner.detail_one")
        owner = Path(self.root) / "00_SYSTEM/TEST_OWNER.md"
        owner.write_text(owner.read_text(encoding="utf-8").replace(
            "TARGETED_DETAIL_CONTENT", "CHANGED_DETAIL_CONTENT"
        ), encoding="utf-8")
        after = deliver_detail(self.root, task="contract_test", detail="test_owner.detail_one")
        self.assertIn("CHANGED_DETAIL_CONTENT", after["text"])
        self.assertNotEqual(before["detail_sha256"], after["detail_sha256"])
        owner.write_text(owner.read_text(encoding="utf-8") + "\ntoken: fake_secret_for_test\n", encoding="utf-8")
        with self.assertRaises(ContextDenied):
            deliver_detail(self.root, task="contract_test", detail="test_owner.detail_one")

    def test_unknown_detail_fails_closed(self) -> None:
        with self.assertRaises(ContextDenied) as raised:
            deliver_detail(
                self.root,
                task="contract_test",
                detail="test_owner.not_real",
            )
        self.assertEqual(raised.exception.denial_class, "scope_violation")

    def test_discussion_only_returns_no_read_contract_without_opening_owner(self):
        policy_path = Path(self.root) / "00_SYSTEM/READ_PATH_POLICY.json"
        policy = json.loads(policy_path.read_text())
        policy["effect_groups"] = {"all_effects": ["read_only", "write", "destructive"]}
        policy["owner_roles"]["00_SYSTEM/NOT_PRESENT.md"] = {"role": "canonical_reference"}
        policy["task_policies"]["discussion_only"] = {
            "primary_owner": "00_SYSTEM/NOT_PRESENT.md", "required_reads": [],
            "forbidden_effect_groups": ["all_effects"], "forbidden_actions": ["execute"],
            "note": "Supplied material only; no workspace inspection.",
        }
        policy_path.write_text(json.dumps(policy))
        with patch("safeautonomy_runtime.context_plane.open_regular", wraps=open_regular) as reads:
            result = deliver_kernel(self.root, task="discussion_only")
            self.assertTrue(all(c.args[1] == "00_SYSTEM/READ_PATH_POLICY.json" for c in reads.call_args_list))
        self.assertEqual(result["delivery"], "no_context_required")
        self.assertEqual(result["kernel"], {"delivered": False, "delivered_bytes": 0, "complete": True, "text": ""})
        self.assertEqual(result["required_owner_paths"], [])
        self.assertEqual(result["detail_count"], 0)
        self.assertIsNone(result["owner_sha256"])
        self.assertEqual(set(result["forbidden_effects"]), {"read_only", "write", "destructive"})
        self.assertEqual(result["forbidden_actions"], ["execute"])
        self.assertEqual(result["authority_effect"], "none")
        self.assertEqual(deliver_catalog(self.root, task="discussion_only")["details"], [])
        with self.assertRaises(ContextDenied) as raised:
            deliver_detail(self.root, task="discussion_only", detail="test_owner.detail_one")
        self.assertEqual(raised.exception.denial_class, "scope_violation")

    def test_missing_owner_in_ordinary_route_still_fails_closed(self):
        (Path(self.root) / "00_SYSTEM/TEST_OWNER.md").unlink()
        with self.assertRaises(ContextDenied):
            deliver_kernel(self.root, task="contract_test")

    def test_discussion_cli_reports_success_without_granting_authority(self):
        policy_path = Path(self.root) / "00_SYSTEM/READ_PATH_POLICY.json"
        policy = json.loads(policy_path.read_text())
        policy["task_policies"]["discussion_only"] = {
            "primary_owner": "00_SYSTEM/TEST_OWNER.md", "required_reads": [],
            "forbidden_effect_groups": [], "forbidden_actions": [], "note": "No reads.",
        }
        policy_path.write_text(json.dumps(policy))
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = main(["context", "--authority-root", self.root, "--task", "discussion_only"])
        result = json.loads(output.getvalue())
        self.assertEqual(code, 0)
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["changed"], "nothing")
        self.assertEqual(result["authority_effect"], "none")
        self.assertEqual(result["result"]["delivery"], "no_context_required")


if __name__ == "__main__":
    unittest.main()
