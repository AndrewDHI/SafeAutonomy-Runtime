"""Regression tests for modern seven-mode read-only maintenance checker.

Test imports operational code; operational runtime MUST NOT import these tests.
No production files are written or changed here.
"""
import os
from pathlib import Path
import unittest
from unittest.mock import patch

from safeautonomy_runtime.maintenance import (
    check_sync, _modern_context_tasks, _modern_bootstrap_counts,
)

V4_ROOT = Path(os.environ.get("SAFEAUTONOMY_V4_ROOT", Path(__file__).resolve().parents[2])).resolve()
PLUGIN = V4_ROOT / "10_RUNTIME" / "typescript"


class CurrentSevenModeMaintenanceTests(unittest.TestCase):
    def read(self, relative: str) -> str:
        return (PLUGIN / relative).read_text(encoding="utf-8")

    def test_operator_cli_no_harness_and_explicit_bad_harness(self):
        # The normal check must never require test infrastructure; an explicitly
        # requested missing test harness is still a real failure, not ignored.
        import contextlib
        import io
        from safeautonomy_runtime.cli import main
        base = ['check-sync', '--authority-root', str(V4_ROOT),
                '--runtime-plugin-root', str(PLUGIN)]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            exit_code = main(base)
        self.assertEqual(exit_code, 0)
        import json
        reported = json.loads(out.getvalue())
        self.assertEqual(reported['status'], 'pass')
        self.assertEqual(reported['issues'], [])
        explicit = io.StringIO()
        with contextlib.redirect_stdout(explicit):
            exit_code = main(base + ['--harness-root',
                                     str(V4_ROOT / 'nonexistent-test-harness')])
        self.assertEqual(exit_code, 2)
        reported = json.loads(explicit.getvalue())
        self.assertEqual(reported['status'], 'fail')
        self.assertTrue(any('nonexistent-test-harness' in x['check']
                            for x in reported['issues']))

    def test_current_original_v4_has_complete_clean_sync(self):
        result = check_sync(str(V4_ROOT), str(PLUGIN))
        self.assertEqual(result["status"], "pass", result["issues"])
        self.assertEqual(result["issues"], [])
        self.assertEqual(result["authority_effect"], "none")
        self.assertEqual(result["changed"], "nothing")
        self.assertIn("task-schema:src/index.ts", result["checked"])
        self.assertIn("task-schema:dist/index.js", result["checked"])
        self.assertIn("recommendation-context", result["checked"])

    def test_modern_source_and_dist_exact_modes_and_tasks(self):
        expected_modes = ("plan", "task_context", "section", "index",
                          "emergency", "continue", "capability")
        self.assertEqual(len(expected_modes), 7)
        results = []
        for base in ("src", "dist"):
            suffix = "ts" if base == "src" else "js"
            index = self.read(f"{base}/index.{suffix}")
            context = self.read(f"{base}/context-tool.{suffix}")
            strict = self.read(f"{base}/p4c2-strict-mode-schema.{suffix}")
            results.append(_modern_context_tasks(index, context, strict))
        self.assertEqual(results[0], results[1])
        self.assertIn("emergency_safety_decision", results[0])
        self.assertIn("discussion_only", results[0])

    def test_malformed_or_disconnected_modern_schema_fails_closed(self):
        index = self.read("src/index.ts")
        context = self.read("src/context-tool.ts")
        strict = self.read("src/p4c2-strict-mode-schema.ts")
        mutations = (
            (index.replace("parameters:p4c2ModeSchema",
                           "parameters:unverifiedSchema", 1), context, strict),
            (index.replace('from "./p4c2-strict-mode-schema.js"',
                           'from "./other-schema.js"', 1), context, strict),
            (index, context, strict.replace('Type.Literal("continue")',
                                             'Type.Literal("continue_unverified")', 1)),
            (index, context.replace("maxLength:64", "maxLength:65536"), strict),
            (index, context, strict.replace("additionalProperties:false",
                                            "additionalProperties:true")),
        )
        for i, (idx, ctx, mode) in enumerate(mutations):
            with self.subTest(mutation=i), self.assertRaises(ValueError):
                _modern_context_tasks(idx, ctx, mode)

    def test_modern_python_bootstrap_registry_counts_and_integrity(self):
        src = self.read("src/recommendation-context.ts")
        dist = self.read("dist/recommendation-context.js")
        self.assertEqual(_modern_bootstrap_counts(src), (7, 10, 17))
        self.assertEqual(_modern_bootstrap_counts(dist), (7, 10, 17))
        for i, altered in enumerate((
            src.replace('"route-contract"', '"obsolete-route-contract"', 1),
            src.replace('sha256(text)!==response.detail_sha256',
                        'sha256(text)!==unverifiedSource.detail_sha256', 1),
            src.replace('result.sections.length!==expectedCount',
                        'result.sections.length!==999', 1),
            src.replace('kind:"bootstrap"', 'kind:"untrusted"', 1),
        )):
            with self.subTest(mutation=i), self.assertRaises(ValueError):
                _modern_bootstrap_counts(altered)

    def test_changed_bootstrap_count_is_reported_not_silently_accepted(self):
        with patch("safeautonomy_runtime.maintenance._modern_bootstrap_counts",
                   return_value=(8, 10, 18)):
            output = check_sync(str(V4_ROOT), str(PLUGIN))
        self.assertEqual(output["status"], "fail")
        self.assertTrue(any(e["check"] == "recommendation-context"
                            for e in output["issues"]))
        self.assertIn("modern bootstrap counts differ", output["issues"][-1]["detail"])


if __name__ == "__main__":
    unittest.main()
