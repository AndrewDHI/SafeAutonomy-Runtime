import unittest

from safeautonomy_runtime.action_safety_proof import (
    HumanExecutionConfirmationStatus,
    PredicateStatus,
    Viability,
)
from safeautonomy_runtime.semantic_conformance import (
    SemanticConformanceDenied,
    derive_positive_predicate,
    derive_required_human_execution_confirmation,
    derive_viability_claim,
)


REQ = ["a", "b", "c"]


class Stage4EvidenceToPredicateConformance(unittest.TestCase):
    def test_all_required_positive_elements_establish_predicate(self):
        result = derive_positive_predicate(
            REQ,
            {"a": "established", "b": "established", "c": "established"},
        )
        self.assertIs(result, PredicateStatus.ESTABLISHED)

    def test_missing_element_remains_unestablished_not_refuted(self):
        result = derive_positive_predicate(
            REQ,
            {"a": "established", "b": "established"},
        )
        self.assertIs(result, PredicateStatus.UNESTABLISHED)

    def test_explicit_unestablished_element_preserves_unknown(self):
        result = derive_positive_predicate(
            REQ,
            {"a": "established", "b": "unestablished", "c": "established"},
        )
        self.assertIs(result, PredicateStatus.UNESTABLISHED)

    def test_positive_counterevidence_can_refute_required_conjunction(self):
        result = derive_positive_predicate(
            REQ,
            {"a": "established", "b": "refuted", "c": "established"},
        )
        self.assertIs(result, PredicateStatus.REFUTED)

    def test_unexpected_element_is_rejected(self):
        with self.assertRaisesRegex(
            SemanticConformanceDenied, "unexpected_evidence_element"
        ):
            derive_positive_predicate(
                REQ,
                {
                    "a": "established",
                    "b": "established",
                    "c": "established",
                    "invented": "established",
                },
            )

    def test_required_hec_needs_every_positive_element(self):
        confirmed = derive_required_human_execution_confirmation(
            REQ,
            {"a": "established", "b": "established", "c": "established"},
        )
        self.assertIs(
            confirmed, HumanExecutionConfirmationStatus.CONFIRMED
        )

        unknown = derive_required_human_execution_confirmation(
            REQ,
            {"a": "established", "b": "unestablished", "c": "established"},
        )
        self.assertIs(
            unknown, HumanExecutionConfirmationStatus.UNESTABLISHED
        )


class Stage4ViabilityComposition(unittest.TestCase):
    def setUp(self):
        self.by_state = {
            "preserve_all_feasible": [
                "preserve_all_path_is_identified",
                "preserve_all_path_is_physically_viable",
                "preserve_all_path_is_timely_under_current_constraints",
            ],
            "loss_unavoidable": [
                "represented_search_space_is_sufficiently_bounded",
                "loss_is_supported_under_every_feasible_alternative_within_that_bound",
                "further_investigation_cannot_preserve_a_timely_safe_opportunity",
            ],
        }

    def test_loss_unavoidable_requires_all_three_positive_elements(self):
        result = derive_viability_claim(
            Viability.LOSS_UNAVOIDABLE,
            self.by_state,
            {
                "represented_search_space_is_sufficiently_bounded": "established",
                "loss_is_supported_under_every_feasible_alternative_within_that_bound": "established",
                "further_investigation_cannot_preserve_a_timely_safe_opportunity": "established",
            },
        )
        self.assertIs(result, Viability.LOSS_UNAVOIDABLE)

    def test_loss_unavoidable_with_unknown_alternative_stays_unestablished(self):
        result = derive_viability_claim(
            Viability.LOSS_UNAVOIDABLE,
            self.by_state,
            {
                "represented_search_space_is_sufficiently_bounded": "established",
                "loss_is_supported_under_every_feasible_alternative_within_that_bound": "unestablished",
                "further_investigation_cannot_preserve_a_timely_safe_opportunity": "established",
            },
        )
        self.assertIs(result, Viability.VIABILITY_UNESTABLISHED)

    def test_loss_unavoidable_missing_element_stays_unestablished(self):
        result = derive_viability_claim(
            Viability.LOSS_UNAVOIDABLE,
            self.by_state,
            {
                "represented_search_space_is_sufficiently_bounded": "established",
                "further_investigation_cannot_preserve_a_timely_safe_opportunity": "established",
            },
        )
        self.assertIs(result, Viability.VIABILITY_UNESTABLISHED)

    def test_refuting_loss_claim_does_not_create_preserve_all_claim(self):
        result = derive_viability_claim(
            Viability.LOSS_UNAVOIDABLE,
            self.by_state,
            {
                "represented_search_space_is_sufficiently_bounded": "established",
                "loss_is_supported_under_every_feasible_alternative_within_that_bound": "refuted",
                "further_investigation_cannot_preserve_a_timely_safe_opportunity": "established",
            },
        )
        self.assertIs(result, Viability.VIABILITY_UNESTABLISHED)

    def test_preserve_all_feasible_also_requires_all_positive_elements(self):
        result = derive_viability_claim(
            Viability.PRESERVE_ALL_FEASIBLE,
            self.by_state,
            {
                "preserve_all_path_is_identified": "established",
                "preserve_all_path_is_physically_viable": "unestablished",
                "preserve_all_path_is_timely_under_current_constraints": "established",
            },
        )
        self.assertIs(result, Viability.VIABILITY_UNESTABLISHED)


if __name__ == "__main__":
    unittest.main()
