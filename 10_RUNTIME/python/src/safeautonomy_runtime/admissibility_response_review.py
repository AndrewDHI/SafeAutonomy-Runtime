"""Compose bounded *diagnostic* checks of an OpenClaw final assistant answer.

Uses exactly the existing independent action-inventory checker and the
free-form advisory scanner. Not a security approval oracle. This module never
promotes source integrity, model text or an operator-looking label into trusted
facts. There is deliberately no 'safe to send' result or model retry.
"""
from __future__ import annotations

from typing import Any

from safeautonomy_runtime.admissibility_action_inventory import audit_action_inventory
from safeautonomy_runtime.admissibility_freeform_audit import (
    inspect_unstructured_recommendations,
)


def review_admissibility_response(
    original_request: str,
    final_text: str,
    action_manifest: dict[str, Any],
    prose_aliases: list[dict[str, Any]],
    *,
    current_state_fingerprint: str,
    now_ms: int | None = None,
) -> dict[str, Any]:
    """Retrospective all-in-one diagnostic, never a verdict on full safety."""
    inventory = audit_action_inventory(
        original_request, final_text, action_manifest,
        current_state_fingerprint=current_state_fingerprint,
        now_ms=now_ms,
    )
    prose = inspect_unstructured_recommendations(final_text, prose_aliases)
    # A positive gate verdict would be unsound here even if both diagnostics
    # find nothing: the source trust boundary and NL semantics are not proved.
    requires_review = (
        inventory["result"] != "no_detected_overstatement_in_complete_table_scope_only"
        or prose["candidate_recommendation_lines"] > 0
    )
    return {
        "schema": "safeautonomy.admissibility_response_review.v1",
        "result": "incomplete_cannot_certify_full_response",
        "inventory_diagnostics": inventory,
        "freeform_diagnostics": prose,
        "unresolved_or_detected_issue": requires_review,
        "positive_claims_overstated_detected":
            inventory["detected_unsupported_positive_claims"],
        "candidate_freeform_recommendation_lines":
            prose["candidate_recommendation_lines"],
        "source_authenticity_verified": False,
        "entire_answer_semantics_verified": False,
        "model_retry_requested": False,
        "authority_effect": "none",
        "execution_supported": False,
        "warning": ("A failure to detect textual risk never certifies safety. "
                    "Provenance, native callback binding, full NL semantics "
                    "and true host execution authority are not established."),
    }
