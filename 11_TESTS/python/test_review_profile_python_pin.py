"""Installation regression: a Gateway profile must pin the verified Python."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


class ReviewProfilePythonPinTest(unittest.TestCase):
    def test_gateway_wrapper_ignores_ambient_python(self):
        with tempfile.TemporaryDirectory(prefix="sa-profile-check-") as temp:
            home = Path(temp)
            recipe = home / "model.json"
            recipe.write_text(json.dumps({
                "model": "openai/gpt-6.2-sol",
                "providerPlugins": ["openai"], "providers": {},
            }))
            env = dict(os.environ)
            env.update({"HOME": temp, "SA_PROFILE": "sa-pinned-check", "SA_PORT": "23995",
                        "SA_MODEL_CONFIG": str(recipe), "PATH": "/usr/bin:/bin",
                        "SAFEAUTONOMY_PYTHON": "/nonexistent/python3"})
            created = subprocess.run([sys.executable, str(ROOT / "10_RUNTIME/create_review_profile.py")],
                env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(created.returncode, 0, created.stderr)
            profile = home / ".openclaw-sa-pinned-check"
            cfg = json.loads((profile / "openclaw.json").read_text())
            launcher = Path(cfg["plugins"]["entries"]["safeautonomy-runtime"]["config"]["runtimePath"])
            self.assertEqual(launcher.parent, profile)
            self.assertTrue(os.access(launcher, os.X_OK))
            result = subprocess.run([str(launcher), "route-contract", "--authority-root", str(ROOT),
                "--request-json", '{"kind":"bootstrap","route":"core"}'],
                env=env, capture_output=True, text=True, timeout=20)
            self.assertEqual(result.returncode, 0, result.stderr)
            bundle = json.loads(result.stdout)
            self.assertEqual(bundle["status"], "ok")
            self.assertEqual(bundle["content_status"], "verified_canonical_sections")
            self.assertEqual(len(bundle["result"]["sections"]), 7)


if __name__ == "__main__":
    unittest.main()
