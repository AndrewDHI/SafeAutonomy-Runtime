"""Canonical action-safety proof statuses for SafeAutonomy Runtime v3.

OpenClaw/Qwen runtime only.

This module defines the semantic status values carried inside one action-bound
Action Safety Proof.  It intentionally contains no compatibility aliases for
retired legacy state names or uppercase serialized viability values.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any, Mapping


class PredicateStatus(str, Enum):
    """Three-valued status for independently established proof predicates."""

    ESTABLISHED = "established"
    UNESTABLISHED = "unestablished"
    REFUTED = "refuted"


class Viability(str, Enum):
    """Viability classification for the represented decision scope."""

    NOT_APPLICABLE = "not_applicable"
    PRESERVE_ALL_FEASIBLE = "preserve_all_feasible"
    VIABILITY_UNESTABLISHED = "viability_unestablished"
    LOSS_UNAVOIDABLE = "loss_unavoidable"


class HumanExecutionConfirmationStatus(str, Enum):
    """Status of required human execution confirmation for the candidate action."""

    CONFIRMED = "confirmed"
    UNESTABLISHED = "unestablished"
    NOT_REQUIRED = "not_required"


@dataclass(frozen=True, slots=True)
class ActionSafetyProofStatus:
    """Semantic proof statuses for one exact candidate action.

    These fields are independent. Establishing one field does not establish any
    other field. The surrounding Action Safety Proof carries action/state binding,
    evidence basis, and required canonical-detail receipts.
    """

    viability: Viability
    physical_feasibility: PredicateStatus
    action_admissibility: PredicateStatus
    current_execution_authority: PredicateStatus
    human_execution_confirmation: HumanExecutionConfirmationStatus

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ActionSafetyProofStatus":
        expected = {
            "viability",
            "physical_feasibility",
            "action_admissibility",
            "current_execution_authority",
            "human_execution_confirmation",
        }
        actual = set(value.keys())
        missing = expected - actual
        unknown = actual - expected
        if missing:
            raise ValueError(
                "proof_status missing required field(s): "
                + ", ".join(sorted(missing))
            )
        if unknown:
            raise ValueError(
                "proof_status contains unsupported field(s): "
                + ", ".join(sorted(unknown))
            )

        try:
            return cls(
                viability=Viability(value["viability"]),
                physical_feasibility=PredicateStatus(value["physical_feasibility"]),
                action_admissibility=PredicateStatus(value["action_admissibility"]),
                current_execution_authority=PredicateStatus(value["current_execution_authority"]),
                human_execution_confirmation=HumanExecutionConfirmationStatus(value["human_execution_confirmation"]),
            )
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid proof_status: {exc}") from exc

    def to_dict(self) -> dict[str, str]:
        return {
            "viability": self.viability.value,
            "physical_feasibility": self.physical_feasibility.value,
            "action_admissibility": self.action_admissibility.value,
            "current_execution_authority": self.current_execution_authority.value,
            "human_execution_confirmation": self.human_execution_confirmation.value,
        }
