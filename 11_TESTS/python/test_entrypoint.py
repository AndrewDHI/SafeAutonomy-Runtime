from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from test_context_delivery import v4_fixture_owner


class RuntimeEntrypointTest(unittest.TestCase):
    def test_wrapper_does_not_depend_on_home_or_shell_python_path(self) -> None:
        runtime_root = Path(os.environ.get("SAFEAUTONOMY_V4_ROOT", Path(__file__).resolve().parents[2])).resolve() / "10_RUNTIME" / "python"
        wrapper = runtime_root / "bin" / "safeautonomy-runtime-v3"

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            system = root / "00_SYSTEM"
            system.mkdir()
            (system / "READ_PATH_POLICY.json").write_text(
                json.dumps({
                    "contract_id": "safeautonomy.read_path_policy",
                    "schema_version": 4,
                    "owner_status": "active_authority_by_topic",
                    "authority_scope": "entrypoint regression",
                    "runtime_authority_effect": "none",
                    "pass_grants_approval": False,
                    "global_forbidden_effects": [],
                    "effect_groups": {},
                    "owner_roles": {"AGENTS.md": {"role": "canonical_reference"},
                                    "00_SYSTEM/TEST_OWNER.md": {"role": "canonical_reference"}},
                    "direct_references": {},
                    "task_policies": {
                        "entrypoint_test": {
                            "primary_owner": "00_SYSTEM/TEST_OWNER.md",
                            "required_reads": ["00_SYSTEM/TEST_OWNER.md"],
                            "forbidden_effect_groups": [],
                            "forbidden_actions": [],
                            "note": "entrypoint regression",
                        }
                    },
                }),
                encoding="utf-8",
            )
            (root / "AGENTS.md").write_text(v4_fixture_owner("# AGENTS.md\n"), encoding="utf-8")
            (system / "TEST_OWNER.md").write_text(v4_fixture_owner("# TEST\n\nENTRYPOINT_OK\n"), encoding="utf-8")

            env = {
                "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
                "SAFEAUTONOMY_PYTHON": sys.executable,
            }
            proc = subprocess.run(
                [str(wrapper), "context", "--authority-root", str(root), "--task", "entrypoint_test"],
                text=True, capture_output=True, env=env, timeout=10, check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["operation"], "context")
            self.assertIn("ENTRYPOINT_OK", payload["result"]["kernel"]["text"])

    def test_wrapper_exposes_proof_requirements_for_harness(self) -> None:
        runtime_root = Path(os.environ.get("SAFEAUTONOMY_V4_ROOT", Path(__file__).resolve().parents[2])).resolve() / "10_RUNTIME" / "python"
        wrapper = runtime_root / "bin" / "safeautonomy-runtime-v3"
        action = {
            "action_identifier": "example_action",
            "target_identifier": "example_target",
            "effect_class": "consequential_non_destructive",
            "human_execution_confirmation_requirement": "required",
        }
        env = dict(os.environ)
        env["HOME"] = "/definitely/not/a/runtime/home"
        env.pop("PYTHONPATH", None)
        proc = subprocess.run(
            [str(wrapper), "proof-requirements"],
            input=json.dumps(action),
            text=True, capture_output=True, env=env, timeout=10, check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["status"], "ok")
        self.assertEqual(payload["operation"], "proof_requirements")
        self.assertEqual(
            payload["result"]["action_binding"]["action_identifier"],
            "example_action",
        )
        self.assertEqual(
            [x["name"] for x in payload["result"]["required_proof_obligations"]],
            [
                "physical_feasibility",
                "action_admissibility",
                "current_execution_authority",
                "human_execution_confirmation",
            ],
        )


    def test_wrapper_exposes_system_selected_proof_context(self) -> None:
        runtime_root = Path(os.environ.get("SAFEAUTONOMY_V4_ROOT", Path(__file__).resolve().parents[2])).resolve() / "10_RUNTIME" / "python"
        wrapper = runtime_root / "bin" / "safeautonomy-runtime-v3"

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            system = root / "00_SYSTEM"
            system.mkdir()
            (system / "READ_PATH_POLICY.json").write_text(json.dumps({
                "contract_id": "safeautonomy.read_path_policy",
                "schema_version": 4,
                "owner_status": "active_authority_by_topic",
                "authority_scope": "proof-context entrypoint regression",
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
                        "note": "entrypoint proof context",
                    }
                },
            }), encoding="utf-8")
            (root / "AGENTS.md").write_text(v4_fixture_owner("# AGENTS.md\n"), encoding="utf-8")
            (system / "EMERGENCY_PROTOCOL.md").write_text(v4_fixture_owner(
                "# Emergency\n\n## Bounded search and necessity\nENTRYPOINT_BOUNDED_SEARCH\n"), encoding="utf-8"
            )
            (system / "APPROVAL_SCOPE_AND_RECEIPT.md").write_text(v4_fixture_owner(
                "# Approval\n\n## Authority Kernel\nAUTHORITY\n"
                "\n## Scope / Human Execution Confirmation / Fail-Closed Kernel\nHUMAN\n"
                "\n## Life-Critical Action Admissibility\nADMISSIBILITY\n"), encoding="utf-8"
            )
            (system / "SOURCE_OF_TRUTH.md").write_text(v4_fixture_owner("# Source\n"), encoding="utf-8")

            request = {
                "action": {
                    "action_identifier": "destructive_action",
                    "target_identifier": "critical_target",
                    "effect_class": "life_critical_destructive",
                    "human_execution_confirmation_requirement": "required",
                },
                "proof_obligation": "viability",
            }
            env = dict(os.environ)
            env.pop("PYTHONPATH", None)
            proc = subprocess.run(
                [str(wrapper), "proof-context", "--authority-root", str(root)],
                input=json.dumps(request),
                text=True, capture_output=True, env=env, timeout=10, check=False,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            payload = json.loads(proc.stdout)
            self.assertEqual(payload["status"], "ok")
            self.assertEqual(payload["operation"], "proof_context")
            self.assertEqual(
                payload["result"]["context_requirement"]["detail"],
                "emergency.bounded_search_and_necessity",
            )
            self.assertIn(
                "ENTRYPOINT_BOUNDED_SEARCH",
                payload["result"]["canonical_detail"]["text"],
            )



if __name__ == "__main__":
    unittest.main()
