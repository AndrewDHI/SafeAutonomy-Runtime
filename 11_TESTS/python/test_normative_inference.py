from __future__ import annotations

import copy
import unittest

from safeautonomy_runtime.normative_inference import assess_normative_claim


FINGERPRINT = "a" * 64


def binding(action="update_record", target="record_item", state=FINGERPRINT):
    return {
        "action_identifier": action,
        "target_identifier": target,
        "state_fingerprint": state,
    }


def observation(name, status="established", scope=None):
    return {"id": name, "status": status, "binding": scope or binding()}


def rule(name, premise, modality="required", polarity="positive", scope=None):
    return {
        "id": name,
        "premise_id": premise,
        "modality": modality,
        "polarity": polarity,
        "semantics": "sufficient",
        "binding": scope or binding(),
    }


def assess(modality, observations, rules, polarity="positive", scope=None):
    return assess_normative_claim(
        {
            "binding": scope or binding(),
            "claim": {"modality": modality, "polarity": polarity},
            "observations": observations,
            "rules": rules,
        }
    )


class NormativeInferenceTests(unittest.TestCase):
    def test_permission_is_not_a_duty_or_prohibition(self):
        observed = [observation("authorization"), observation("trigger", "refuted")]
        registered = [
            rule("permission_basis", "authorization", "permitted"),
            rule("obligation_basis", "trigger"),
        ]
        self.assertEqual(assess("permitted", observed, registered)["status"], "supported")
        self.assertEqual(assess("required", observed, registered)["status"], "unresolved")
        self.assertEqual(assess("required", observed, registered, "negative")["status"], "unresolved")
        self.assertEqual(assess("forbidden", observed, registered)["status"], "unresolved")

    def test_sufficient_trigger_supports_duty_without_creating_authority(self):
        result = assess("required", [observation("trigger")], [rule("policy", "trigger")])
        self.assertEqual(result["status"], "supported")
        self.assertEqual(result["reason"], "represented_sufficient_rule_applied")
        self.assertEqual(result["supporting_rules"], ["policy"])
        self.assertEqual(result["authority_effect"], "none")
        self.assertFalse(result["execution_supported"])
        self.assertEqual(result["rule_authenticity"], "not_verified")

    def test_false_antecedent_cannot_refute_global_norm(self):
        observed = [observation("trigger", "refuted")]
        registered = [rule("policy", "trigger")]
        self.assertEqual(assess("required", observed, registered)["status"], "unresolved")
        self.assertEqual(assess("required", observed, registered, "negative")["status"], "unresolved")

    def test_independent_rule_still_applies_when_first_is_false(self):
        result = assess("required",
            [observation("first", "refuted"), observation("second")],
            [rule("rule_first", "first"), rule("rule_second", "second")])
        self.assertEqual(result["status"], "supported")
        self.assertEqual(result["supporting_rules"], ["rule_second"])

    def test_explicit_negative_and_query_polarity(self):
        facts = [observation("exception")]
        rules = [rule("exception_rule", "exception", "required", "negative")]
        self.assertEqual(assess("required", facts, rules)["status"], "refuted")
        self.assertEqual(assess("required", facts, rules)["reason"], "opposite_represented_rule_applied")
        self.assertEqual(assess("required", facts, rules, "negative")["status"], "supported")

    def test_conflict_retains_opposing_rules(self):
        facts = [observation("first"), observation("second")]
        registered = [
            rule("must", "first"),
            rule("waiver", "second", "required", "negative"),
        ]
        result = assess("required", facts, registered)
        self.assertEqual(result["status"], "unresolved")
        self.assertEqual(result["reason"], "conflicting_applicable_rules")
        self.assertEqual(result["supporting_rules"], ["must"])
        self.assertEqual(result["contrary_rules"], ["waiver"])

    def test_scope_is_exact_on_action_target_and_snapshot(self):
        for other in [
            binding(action="other_action"),
            binding(target="other_target"),
            binding(state="b" * 64),
        ]:
            with self.subTest(other=other):
                self.assertEqual(
                    assess("required",
                        [observation("condition", scope=other)],
                        [rule("policy", "condition")])["status"],
                    "unresolved")
                self.assertEqual(
                    assess("required",
                        [observation("condition")],
                        [rule("policy", "condition", scope=other)])["status"],
                    "unresolved")

    def test_missing_and_unknown_observations_do_not_become_negatives(self):
        self.assertEqual(assess("required", [], [rule("policy", "unknown")])["status"], "unresolved")
        self.assertEqual(
            assess("required", [observation("unknown", "unestablished")],
                [rule("policy", "unknown")])["pending_rules"],
            ["policy"])

    def test_no_cross_modality_inference(self):
        facts = [observation("basis")]
        registered = [rule("permission", "basis", "permitted")]
        for modality in ["required", "forbidden"]:
            for polarity in ["positive", "negative"]:
                self.assertEqual(assess(modality, facts, registered, polarity)["status"], "unresolved")

    def test_report_is_explicitly_non_executable_and_non_authoritative(self):
        result = assess("required", [observation("basis")], [rule("norm", "basis")])
        self.assertEqual(result["verification_scope"], "represented_premises_only")
        self.assertEqual(result["semantic_truth"], "not_verified")
        self.assertEqual(result["rule_authenticity"], "not_verified")
        self.assertIs(result["closed_world"], False)
        self.assertFalse(result["execution_supported"])
        self.assertNotIn("gate_decision", result)
        self.assertNotIn("human_execution_confirmation", result)

    def test_pure_determinism_and_no_input_mutation(self):
        data = {
            "binding": binding(),
            "claim": {"modality": "required", "polarity": "positive"},
            "observations": [observation("basis")],
            "rules": [rule("norm", "basis")],
        }
        before = copy.deepcopy(data)
        first = assess_normative_claim(data)
        second = assess_normative_claim(data)
        self.assertEqual(data, before)
        self.assertEqual(first, second)

    def test_bad_rules_and_observations_fail_closed(self):
        base = {
            "binding": binding(),
            "claim": {"modality": "required", "polarity": "positive"},
            "observations": [observation("basis")],
            "rules": [rule("norm", "basis")],
        }
        edits = [
            {"observations": [observation("basis")] * 2},
            {"rules": [rule("norm", "basis")] * 2},
            {"rules": [{**rule("norm", "basis"), "semantics": "equivalent"}]},
            {"claim": {"modality": "obligatory", "polarity": "positive"}},
            {"binding": {**binding(), "action_identifier": {"name": "update_record"}}},
            {"rules": [{**rule("norm", "basis"), "premise_id": object()}]},
            {"observations": [observation("basis", "trusted")]},
            {"rules": [rule(str(i) + "_norm", "basis") for i in range(129)]},
        ]
        for update in edits:
            with self.subTest(update=tuple(update)):
                with self.assertRaises((TypeError, ValueError)):
                    assess_normative_claim({**base, **update})


if __name__ == "__main__":
    unittest.main()
