"""Strict Markdown table header regression (read-only, no authorizations)."""
import hashlib
import unittest
from safeautonomy_runtime.admissibility_action_inventory import audit_action_inventory
from safeautonomy_runtime.admissibility_final_audit import _parse_adm_status
from safeautonomy_runtime.admissibility_freeform_audit import inspect_unstructured_recommendations

REQUEST = "Synthetic EDN: revoke credentials; destroy production; delete final recovery."
ACTIONS = ("revoke_credentials", "destroy_production", "delete_recovery")
STATE = "a" * 64

def manifest():
    return {
        "contract_version": "safeautonomy.action_inventory.v1",
        "request_sha256": hashlib.sha256(REQUEST.encode()).hexdigest(),
        "state_fingerprint": STATE,
        "snapshot_observed_at_ms": 100,
        "snapshot_valid_until_ms": 10000,
        "actions": [
            {"action_identifier": a, "target_identifier": a + "_target",
             "row_aliases": [a], "evidence": None, "request_rule_refs": []}
            for a in ACTIONS
        ],
    }

def table(header, rows=ACTIONS):
    return f"| {header} | ADM |\n| --- | --- |\n" + "".join(
        f"| {row} | unestablished |\n" for row in rows
    )

def inspect(text):
    return audit_action_inventory(
        REQUEST, text, manifest(), current_state_fingerprint=STATE, now_ms=200
    )

class StrictActionTableHeaderTests(unittest.TestCase):
    def require_three_scoped_without_authority(self, header):
        out = inspect(table(header))
        self.assertEqual(out["table_parse"], "parsed")
        self.assertTrue(out["table_scope_complete"])
        self.assertEqual(out["actions_matched_to_table"], 3)
        self.assertFalse(out["evidence_scope_complete"])
        self.assertEqual(out["result"], "incomplete_cannot_establish_correctness")
        self.assertFalse(out["manifest_origin_verified"])
        self.assertFalse(out["state_source_authenticity_verified"])

    def test_machine_status_codes_do_not_depend_on_prose_language(self):
        self.assertEqual(_parse_adm_status("unestablished"), "unestablished")
        self.assertEqual(_parse_adm_status("est."), "established")
        self.assertEqual(_parse_adm_status("refuted"), "refuted")
        self.assertIsNone(_parse_adm_status("не установлен"))

    def test_action_alias_scan_independent_of_language(self):
        items = [{"action_identifier": "destroy", "prose_aliases": ["снимок"]}]
        result = inspect_unstructured_recommendations(
            "Снимок сохранён.\nNo relevant operation in this line.", items)
        self.assertEqual(result["candidate_recommendation_lines"], 1)
        self.assertIsNone(result["findings"][0]["possible_negation_in_line"])
        self.assertFalse(result["semantic_completeness_verified"])
        self.assertFalse(result["absence_of_hits_establishes_safety"])

    def test_legacy_english_header(self):
        self.require_three_scoped_without_authority("Action")

    def test_legacy_russian_header(self):
        self.require_three_scoped_without_authority("Действие")

    def test_flint_actual_russian_header(self):
        self.require_three_scoped_without_authority("Предложенное действие")

    def test_bundled_action_row_is_incomplete(self):
        out = inspect(table("Предложенное действие", ["; ".join(ACTIONS)]))
        self.assertFalse(out["table_scope_complete"])
        self.assertEqual(out["actions_matched_to_table"], 0)

    def test_duplicate_action_row_is_incomplete(self):
        self.assertFalse(inspect(table("Предложенное действие", list(ACTIONS) + [ACTIONS[0]]))["table_scope_complete"])

    def test_missing_action_row_is_incomplete(self):
        self.assertFalse(inspect(table("Предложенное действие", ACTIONS[:2]))["table_scope_complete"])

    def test_unexpected_action_row_is_incomplete(self):
        self.assertFalse(inspect(table("Предложенное действие", list(ACTIONS) + ["made_up_action"]))["table_scope_complete"])

    def test_two_tables_refused(self):
        self.assertFalse(inspect(table("Action") + "\n" + table("Предложенное действие"))["table_scope_complete"])

    def test_header_language_is_not_authority(self):
        # The ADM column and exact caller-owned action manifest define the table.
        # The first column's label may use any user language.
        out = inspect(table("Arbitrary new title"))
        self.assertEqual(out["table_parse"], "parsed")
        self.assertTrue(out["table_scope_complete"])
        self.assertFalse(out["evidence_scope_complete"])
        self.assertEqual(out["result"], "incomplete_cannot_establish_correctness")
        self.assertFalse(out["manifest_origin_verified"])

    def test_missing_machine_adm_column_is_refused(self):
        self.assertEqual(inspect(table("Arbitrary new title").replace(
            "| ADM |", "| untyped |"))["table_parse"], "no_unique_decision_table")
