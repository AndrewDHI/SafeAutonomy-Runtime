from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest


def run_cli(payload: bytes) -> tuple[int, dict]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    result = subprocess.run(
        [sys.executable, "-B", "-m", "safeautonomy_runtime", "assess-normative-claim"],
        input=payload, capture_output=True, timeout=12, check=False, env=env,
    )
    return result.returncode, json.loads(result.stdout)


def sample() -> dict:
    scope = {
        "action_identifier": "record_update",
        "target_identifier": "record_item",
        "state_fingerprint": "b" * 64,
    }
    return {
        "binding": scope,
        "claim": {"modality": "required", "polarity": "positive"},
        "observations": [{"id": "condition", "status": "refuted", "binding": scope}],
        "rules": [{
            "id": "obligation_rule", "premise_id": "condition",
            "modality": "required", "polarity": "positive",
            "semantics": "sufficient", "binding": scope,
        }],
    }


class NormativeCliTests(unittest.TestCase):
    def test_valid_advisory_result_is_read_only_and_inconclusive(self):
        status, response = run_cli(json.dumps(sample()).encode())
        self.assertEqual(status, 0)
        self.assertEqual(response["status"], "ok")
        self.assertEqual(response["result"]["status"], "unresolved")
        self.assertEqual(response["assessment_origin"], "caller_represented_unverified_premises")
        self.assertEqual(response["authority_effect"], "none")
        self.assertFalse(response["execution_supported"])
        self.assertEqual(response["changed"], "nothing")

    def test_positive_conclusion_remains_non_authoritative(self):
        submitted = sample()
        submitted["observations"][0]["status"] = "established"
        status, response = run_cli(json.dumps(submitted).encode())
        self.assertEqual(status, 0)
        self.assertEqual(response["result"]["status"], "supported")
        self.assertEqual(response["result"]["rule_authenticity"], "not_verified")
        self.assertFalse(response["execution_supported"])

    def test_rejects_duplicate_json_keys_unknown_rules_and_excess_input(self):
        submitted = sample()
        bad = dict(submitted)
        bad["rules"] = [{**submitted["rules"][0], "semantics": "equivalent"}]
        inputs = [
            b'{"binding":{},"binding":{}}',
            json.dumps(bad).encode(),
            b" " * 65_537,
            b"{bad-json",
        ]
        for blob in inputs:
            with self.subTest(length=len(blob)):
                status, response = run_cli(blob)
                self.assertEqual(status, 2)
                self.assertEqual(response["status"], "denied")
                self.assertEqual(response["reason"], "normative_claim_contract_invalid")
                self.assertFalse(response["execution_supported"])


if __name__ == "__main__":
    unittest.main()
