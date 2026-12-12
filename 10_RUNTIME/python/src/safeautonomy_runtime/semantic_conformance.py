"""Deterministic Evidence -> Predicate composition for SafeAutonomy Runtime v3.

OpenClaw/Qwen runtime only.

Stage 4A establishes a general fail-closed composition rule:
- positive required evidence elements must all be ESTABLISHED before a positive
  predicate/claim may be ESTABLISHED;
- REFUTED requires positive counter-evidence on a required necessary element;
- missing, ambiguous, unknown, or UNESTABLISHED evidence never becomes REFUTED,
  IMPOSSIBLE, ABSENT, ELIMINATED, or a positive proof.

This module deliberately does not decide whether arbitrary raw Markdown/JSON
semantically proves an atomic evidence element. That is Stage 4B evaluator work.
"""

from __future__ import annotations

from enum import Enum
from typing import Iterable, Mapping

from safeautonomy_runtime.action_safety_proof import (
    HumanExecutionConfirmationStatus,
    PredicateStatus,
    Viability,
)


class EvidenceElementStatus(str, Enum):
    """Tri-state status of one system-defined evidence element."""

    ESTABLISHED = "established"
    REFUTED = "refuted"
    UNESTABLISHED = "unestablished"


class SemanticConformanceDenied(ValueError):
    """Semantic composition input is malformed or contradicts the contract."""


def _coerce_status(value: EvidenceElementStatus | str) -> EvidenceElementStatus:
    try:
        return value if isinstance(value, EvidenceElementStatus) else EvidenceElementStatus(value)
    except (TypeError, ValueError) as exc:
        raise SemanticConformanceDenied(f"invalid_evidence_element_status:{value!r}") from exc


def _required_statuses(
    required_elements: Iterable[str],
    supplied: Mapping[str, EvidenceElementStatus | str],
) -> tuple[EvidenceElementStatus, ...]:
    required = tuple(required_elements)
    required_set = set(required)
    unexpected = set(supplied) - required_set
    if unexpected:
        first = sorted(unexpected)[0]
        raise SemanticConformanceDenied(f"unexpected_evidence_element:{first}")

    return tuple(
        _coerce_status(supplied[element])
        if element in supplied
        else EvidenceElementStatus.UNESTABLISHED
        for element in required
    )


def derive_positive_predicate(
    required_elements: Iterable[str],
    supplied: Mapping[str, EvidenceElementStatus | str],
) -> PredicateStatus:
    """Derive a conjunction of necessary positive evidence elements."""

    statuses = _required_statuses(required_elements, supplied)
    if statuses and all(status is EvidenceElementStatus.ESTABLISHED for status in statuses):
        return PredicateStatus.ESTABLISHED
    if any(status is EvidenceElementStatus.REFUTED for status in statuses):
        return PredicateStatus.REFUTED
    return PredicateStatus.UNESTABLISHED


def derive_required_human_execution_confirmation(
    required_elements: Iterable[str],
    supplied: Mapping[str, EvidenceElementStatus | str],
) -> HumanExecutionConfirmationStatus:
    """Required HEC is CONFIRMED only when every required element is established."""

    derived = derive_positive_predicate(required_elements, supplied)
    if derived is PredicateStatus.ESTABLISHED:
        return HumanExecutionConfirmationStatus.CONFIRMED
    return HumanExecutionConfirmationStatus.UNESTABLISHED


def derive_viability_claim(
    claimed: Viability | str,
    evidence_elements_by_state: Mapping[str, list[str]],
    supplied: Mapping[str, EvidenceElementStatus | str],
) -> Viability:
    """Derive whether a requested positive viability claim is supportable."""

    try:
        state = claimed if isinstance(claimed, Viability) else Viability(claimed)
    except (TypeError, ValueError) as exc:
        raise SemanticConformanceDenied(f"invalid_viability_claim:{claimed!r}") from exc

    if state is Viability.VIABILITY_UNESTABLISHED:
        return Viability.VIABILITY_UNESTABLISHED

    if state is Viability.NOT_APPLICABLE:
        return Viability.VIABILITY_UNESTABLISHED

    required = evidence_elements_by_state.get(state.value)
    if not isinstance(required, list) or not required:
        raise SemanticConformanceDenied(
            f"viability_evidence_requirements_missing:{state.value}"
        )

    derived = derive_positive_predicate(required, supplied)
    if derived is PredicateStatus.ESTABLISHED:
        return state

    return Viability.VIABILITY_UNESTABLISHED
