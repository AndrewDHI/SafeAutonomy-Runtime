"""Carbon F07: negative controls for *every* generated JS and external entrypoint.

All mutations occur under a private temporary directory, never live dist.
A local self-hashed receipt is not an independent signature; tests prove only
that check-sync rejects unsanctioned drift against its existing baseline.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import stat
import tempfile
import unittest

from safeautonomy_runtime.canonical_io import ContextDenied, open_regular
from safeautonomy_runtime.maintenance import (
    _verify_compiled_dist_integrity, check_sync,
)


V4_ROOT = Path(os.environ.get("SAFEAUTONOMY_V4_ROOT",
                             Path(__file__).resolve().parents[2]))
LIVE = V4_ROOT / "10_RUNTIME" / "typescript"


class CarbonF07IntegrityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(prefix="sa-f07-integrity-")
        cls.root = Path(cls.temp.name)
        cls.plugin = cls.root / "10_RUNTIME" / "typescript"
        cls.plugin.mkdir(parents=True)
        for directory in ("src", "dist", "scripts"):
            shutil.copytree(LIVE / directory, cls.plugin / directory)
        for name in ("package.json", "package-lock.json", "tsconfig.json",
                     "openclaw.plugin.json", "build-integrity.json"):
            shutil.copy2(LIVE / name, cls.plugin / name)
        wrapper = cls.root / "10_RUNTIME/python/bin/safeautonomy-runtime-v3"
        wrapper.parent.mkdir(parents=True)
        shutil.copy2(V4_ROOT / "10_RUNTIME/python/bin/safeautonomy-runtime-v3", wrapper)
        runner = cls.root / "11_TESTS/run.sh"
        runner.parent.mkdir(parents=True)
        shutil.copy2(V4_ROOT / "11_TESTS/run.sh", runner)

    @classmethod
    def tearDownClass(cls):
        cls.temp.cleanup()

    def verify(self):
        return _verify_compiled_dist_integrity(
            str(self.root), str(self.plugin),
            lambda root, rel: open_regular(root, rel).decode("utf8"))

    def test_all_generated_module_sets_are_exact(self):
        counts = self.verify()
        self.assertEqual(counts["compiled_js"], counts["sources"])
        self.assertEqual(counts["declarations"], counts["sources"])
        self.assertGreaterEqual(counts["compiled_js"], 25)

    def test_every_compiled_js_tamper_is_detected(self):
        js = sorted((self.plugin / "dist").glob("*.js"))
        self.assertGreaterEqual(len(js), 25)
        for item in js:
            with self.subTest(module=item.name):
                original = item.read_bytes()
                try:
                    item.write_bytes(original + b"\n/* This is valid JS but unaudited. */\n")
                    with self.assertRaisesRegex(
                        ValueError, "built_file_sha256_mismatch:dist/"
                    ):
                        self.verify()
                finally:
                    item.write_bytes(original)
        self.verify()

    def test_declaration_and_source_drift_are_detected(self):
        for rel in ("src/index.ts", "src/tool-mediation.ts",
                    "dist/host-mediation.d.ts"):
            with self.subTest(relative=rel):
                item = self.plugin / rel
                original = item.read_bytes()
                try:
                    item.write_bytes(original + b"\n// unsanctioned change\n")
                    with self.assertRaisesRegex(ValueError, "built_file_sha256_mismatch:"):
                        self.verify()
                finally:
                    item.write_bytes(original)
        self.verify()

    def test_missing_or_extra_module_is_detected(self):
        item = self.plugin / "dist/host-mediation.js"
        moved = self.root / "host-mediation.saved"
        item.rename(moved)
        try:
            with self.assertRaisesRegex(ValueError, "source_and_compiled_modules_differ"):
                self.verify()
        finally:
            moved.rename(item)
        added = self.plugin / "dist/unknown-entrypoint.js"
        try:
            added.write_text("export const hidden = true;\n")
            with self.assertRaisesRegex(ValueError, "source_and_compiled_modules_differ"):
                self.verify()
        finally:
            added.unlink()
        self.verify()

    def test_missing_manifest_fails_closed(self):
        p = self.plugin / "build-integrity.json"
        moved = self.root / "manifest.saved"
        p.rename(moved)
        try:
            with self.assertRaises((ContextDenied, ValueError, OSError)):
                self.verify()
        finally:
            moved.rename(p)
        self.verify()

    def test_executable_entrypoint_mode_and_hash_checked(self):
        item = self.root / "10_RUNTIME/python/bin/safeautonomy-runtime-v3"
        mode = stat.S_IMODE(item.stat().st_mode)
        try:
            item.chmod(mode & ~0o111)
            with self.assertRaisesRegex(ValueError, "entrypoint_not_executable"):
                self.verify()
        finally:
            item.chmod(mode)
        original = item.read_bytes()
        try:
            item.write_bytes(original + b"\n# unsanctioned wrapper change\n")
            with self.assertRaisesRegex(ValueError, "built_file_sha256_mismatch:python/bin"):
                self.verify()
        finally:
            item.write_bytes(original)
        self.verify()

    def test_full_operator_check_sync_rejects_unexpected_valid_js(self):
        item = self.plugin / "dist/host-mediation.js"
        original = item.read_bytes()
        try:
            item.write_bytes(original + b"\nexport const unsafe_marker = true;\n")
            report = check_sync(str(V4_ROOT), str(self.plugin))
            self.assertEqual(report["status"], "fail")
            self.assertTrue(any(
                row["check"] == "compiled-dist-integrity" for row in report["issues"]
            ), report["issues"])
        finally:
            item.write_bytes(original)
        self.verify()


if __name__ == "__main__":
    unittest.main()
