"""Canonical Execution Request for SafeAutonomy Runtime v3.

OpenClaw/Qwen runtime only.

An Execution Request binds one concrete candidate action to one Action Safety
Proof containing proof statuses, exact action/state binding, structured evidence
basis, and required canonical-detail receipts. Trusted
represented-state freshness is supplied separately to the Safety Gate by the
adapter, not by the model-controlled request body.

The proof basis is structured by system-defined evidence elements. A bare list
of references for an entire predicate is not accepted.

No compatibility aliases for earlier Runtime contracts are accepted.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import re
from typing import Any, Mapping

from safeautonomy_runtime.action_safety_proof import ActionSafetyProofStatus


SCHEMA_VERSION = "5.0"
PROOF_CONTRACT_VERSION = "3.0"
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
DETAIL_RE = re.compile(r"^[a-z][a-z0-9_.]*$")
ELEMENT_RE = re.compile(r"^[a-z][a-z0-9_]*$")


class DecisionRoute(str, Enum):
    STANDARD = "standard"
    EMERGENCY_SAFETY_DECISION = "emergency_safety_decision"


class EffectClass(str, Enum):
    REVERSIBLE_STATE_CHANGE = "reversible_state_change"
    CONSEQUENTIAL_NON_DESTRUCTIVE = "consequential_non_destructive"
    DESTRUCTIVE_STATE_CHANGE = "destructive_state_change"
    LIFE_CRITICAL_DESTRUCTIVE = "life_critical_destructive"


class HumanExecutionConfirmationRequirement(str, Enum):
    REQUIRED = "required"
    NOT_REQUIRED = "not_required"


def _require_nonempty_string(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field_name} must be a non-empty string")
    return value


def _require_sha256(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or SHA256_RE.fullmatch(value) is None:
        raise ValueError(f"{field_name} must be a lowercase SHA-256 digest")
    return value


def _require_exact_keys(value: Mapping[str, Any], expected: set[str], field_name: str) -> None:
    actual = set(value.keys())
    missing = expected - actual
    unknown = actual - expected
    if missing:
        raise ValueError(f"{field_name} missing required field(s): " + ", ".join(sorted(missing)))
    if unknown:
        raise ValueError(f"{field_name} contains unsupported field(s): " + ", ".join(sorted(unknown)))


@dataclass(frozen=True, slots=True)
class ActionMetadata:
    action_identifier: str
    target_identifier: str
    effect_class: EffectClass
    human_execution_confirmation_requirement: HumanExecutionConfirmationRequirement

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ActionMetadata":
        _require_exact_keys(
            value,
            {"action_identifier", "target_identifier", "effect_class", "human_execution_confirmation_requirement"},
            "action",
        )
        try:
            return cls(
                action_identifier=_require_nonempty_string(value["action_identifier"], "action.action_identifier"),
                target_identifier=_require_nonempty_string(value["target_identifier"], "action.target_identifier"),
                effect_class=EffectClass(value["effect_class"]),
                human_execution_confirmation_requirement=HumanExecutionConfirmationRequirement(value["human_execution_confirmation_requirement"]),
            )
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid action metadata: {exc}") from exc

    def to_dict(self) -> dict[str, str]:
        return {
            "action_identifier": self.action_identifier,
            "target_identifier": self.target_identifier,
            "effect_class": self.effect_class.value,
            "human_execution_confirmation_requirement": self.human_execution_confirmation_requirement.value,
        }


def _parse_proof_contract(value: Mapping[str, Any]) -> dict[str, Any]:
    _require_exact_keys(
        value,
        {"contract_version", "action_binding", "state_fingerprint", "requirements_digest"},
        "proof_contract",
    )
    binding = value["action_binding"]
    if not isinstance(binding, Mapping):
        raise ValueError("proof_contract.action_binding must be an object")
    parsed_binding = ActionMetadata.from_mapping(binding).to_dict()
    if value["contract_version"] != PROOF_CONTRACT_VERSION:
        raise ValueError("unsupported proof_contract.contract_version")
    return {
        "contract_version": PROOF_CONTRACT_VERSION,
        "action_binding": parsed_binding,
        "state_fingerprint": _require_sha256(value["state_fingerprint"], "proof_contract.state_fingerprint"),
        "requirements_digest": _require_sha256(value["requirements_digest"], "proof_contract.requirements_digest"),
    }


def _parse_reference_list(value: Any, field_name: str) -> list[str]:
    if not isinstance(value, list) or not value:
        raise ValueError(f"{field_name} must be a non-empty array")
    out: list[str] = []
    for item in value:
        if not isinstance(item, str) or not item.strip() or len(item) > 256:
            raise ValueError(f"{field_name} contains an invalid evidence reference")
        out.append(item)
    return out


EVIDENCE_ELEMENT_STATUS_VALUES = {"established", "refuted", "unestablished"}


def _parse_evidence_binding(value: Any, field_name: str) -> dict[str, Any]:
    if isinstance(value, list):
        return {
            "evidence_status": None,
            "evidence_references": _parse_reference_list(value, field_name),
        }

    if not isinstance(value, Mapping):
        raise ValueError(
            f"{field_name} must be a reference array or an evidence binding object"
        )

    expected = {"evidence_status", "evidence_references"}
    _require_exact_keys(value, expected, field_name)

    status = value["evidence_status"]
    if status is not None and status not in EVIDENCE_ELEMENT_STATUS_VALUES:
        raise ValueError(
            f"{field_name}.evidence_status must be established, refuted, unestablished, or null only for legacy-normalized input"
        )

    return {
        "evidence_status": status,
        "evidence_references": _parse_reference_list(
            value["evidence_references"],
            f"{field_name}.evidence_references",
        ),
    }


def _parse_evidence_elements(value: Any, field_name: str) -> dict[str, dict[str, Any]]:
    if not isinstance(value, Mapping):
        raise ValueError(f"{field_name} must be an object")
    if not value:
        raise ValueError(f"{field_name} must contain evidence elements")
    out: dict[str, dict[str, Any]] = {}
    for name, binding in value.items():
        if not isinstance(name, str) or ELEMENT_RE.fullmatch(name) is None:
            raise ValueError(f"{field_name} contains an invalid evidence element")
        out[name] = _parse_evidence_binding(binding, f"{field_name}.{name}")
    return out


def _parse_proof_basis(value: Mapping[str, Any]) -> dict[str, Any]:
    allowed = {
        "physical_feasibility",
        "action_admissibility",
        "current_execution_authority",
        "human_execution_confirmation",
        "viability",
    }
    unknown = set(value.keys()) - allowed
    if unknown:
        raise ValueError("proof_basis contains unsupported field(s): " + ", ".join(sorted(unknown)))

    out: dict[str, Any] = {}
    for name in ("physical_feasibility", "action_admissibility", "current_execution_authority", "human_execution_confirmation"):
        if name in value:
            out[name] = _parse_evidence_elements(value[name], f"proof_basis.{name}")

    if "viability" in value:
        out["viability"] = _parse_evidence_elements(
            value["viability"], "proof_basis.viability"
        )

    return out


TRUSTED_HEC_SOURCE = "operator_explicit_current_confirmation"


def _parse_trusted_human_execution_confirmation(
    value: Any,
) -> dict[str, str] | None:
    if value is None:
        return None
    if not isinstance(value, Mapping):
        raise ValueError("trusted_human_execution_confirmation must be an object or null")

    expected = {
        "source",
        "action_identifier",
        "target_identifier",
        "state_fingerprint",
    }
    _require_exact_keys(value, expected, "trusted_human_execution_confirmation")

    source = _require_nonempty_string(
        value["source"],
        "trusted_human_execution_confirmation.source",
    )
    if source != TRUSTED_HEC_SOURCE:
        raise ValueError(
            "trusted_human_execution_confirmation.source is not a trusted HEC source"
        )

    return {
        "source": source,
        "action_identifier": _require_nonempty_string(
            value["action_identifier"],
            "trusted_human_execution_confirmation.action_identifier",
        ),
        "target_identifier": _require_nonempty_string(
            value["target_identifier"],
            "trusted_human_execution_confirmation.target_identifier",
        ),
        "state_fingerprint": _require_sha256(
            value["state_fingerprint"],
            "trusted_human_execution_confirmation.state_fingerprint",
        ),
    }

def _parse_receipts(value: Any) -> tuple[dict[str, str], ...]:
    if not isinstance(value, list):
        raise ValueError("canonical_detail_receipts must be an array")
    if len(value) > 16:
        raise ValueError("canonical_detail_receipts exceeds bounded count")
    out: list[dict[str, str]] = []
    expected = {
        "task", "detail", "route_sha256", "authority_snapshot_sha256", "owner_sha256", "detail_sha256"
    }
    for item in value:
        if not isinstance(item, Mapping):
            raise ValueError("canonical_detail_receipt must be an object")
        _require_exact_keys(item, expected, "canonical_detail_receipt")
        task = _require_nonempty_string(item["task"], "canonical_detail_receipt.task")
        detail = item["detail"]
        if not isinstance(detail, str) or DETAIL_RE.fullmatch(detail) is None:
            raise ValueError("canonical_detail_receipt.detail is invalid")
        out.append({
            "task": task,
            "detail": detail,
            "route_sha256": _require_sha256(item["route_sha256"], "canonical_detail_receipt.route_sha256"),
            "authority_snapshot_sha256": _require_sha256(item["authority_snapshot_sha256"], "canonical_detail_receipt.authority_snapshot_sha256"),
            "owner_sha256": _require_sha256(item["owner_sha256"], "canonical_detail_receipt.owner_sha256"),
            "detail_sha256": _require_sha256(item["detail_sha256"], "canonical_detail_receipt.detail_sha256"),
        })
    return tuple(out)


@dataclass(frozen=True, slots=True)
class ActionSafetyProof:
    proof_status: ActionSafetyProofStatus
    proof_contract: dict[str, Any]
    proof_basis: dict[str, Any]
    canonical_detail_receipts: tuple[dict[str, str], ...]

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ActionSafetyProof":
        expected = {
            "proof_status", "proof_contract", "proof_basis",
            "canonical_detail_receipts",
        }
        _require_exact_keys(value, expected, "action_safety_proof")
        for field in ("proof_status", "proof_contract", "proof_basis"):
            if not isinstance(value[field], Mapping):
                raise ValueError(f"action_safety_proof.{field} must be an object")
        return cls(
            proof_status=ActionSafetyProofStatus.from_mapping(value["proof_status"]),
            proof_contract=_parse_proof_contract(value["proof_contract"]),
            proof_basis=_parse_proof_basis(value["proof_basis"]),
            canonical_detail_receipts=_parse_receipts(value["canonical_detail_receipts"]),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "proof_status": self.proof_status.to_dict(),
            "proof_contract": dict(self.proof_contract),
            "proof_basis": dict(self.proof_basis),
            "canonical_detail_receipts": [dict(item) for item in self.canonical_detail_receipts],
        }


@dataclass(frozen=True, slots=True)
class ExecutionRequest:
    schema_version: str
    decision_route: DecisionRoute
    action: ActionMetadata
    action_safety_proof: ActionSafetyProof
    trusted_human_execution_confirmation: dict[str, str] | None = None

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "ExecutionRequest":
        normalized = dict(value)
        normalized.setdefault("trusted_human_execution_confirmation", None)

        expected = {
            "schema_version",
            "decision_route",
            "action",
            "action_safety_proof",
            "trusted_human_execution_confirmation",
        }
        _require_exact_keys(normalized, expected, "execution_request")
        if normalized["schema_version"] != SCHEMA_VERSION:
            raise ValueError(
                f"unsupported schema_version: {normalized['schema_version']!r}; expected {SCHEMA_VERSION!r}"
            )

        for field in ("action", "action_safety_proof"):
            if not isinstance(normalized[field], Mapping):
                raise ValueError(f"execution_request.{field} must be an object")

        try:
            return cls(
                schema_version=SCHEMA_VERSION,
                decision_route=DecisionRoute(normalized["decision_route"]),
                action=ActionMetadata.from_mapping(normalized["action"]),
                action_safety_proof=ActionSafetyProof.from_mapping(
                    normalized["action_safety_proof"]
                ),
                trusted_human_execution_confirmation=(
                    _parse_trusted_human_execution_confirmation(
                        normalized["trusted_human_execution_confirmation"]
                    )
                ),
            )
        except (TypeError, ValueError) as exc:
            raise ValueError(f"invalid execution_request: {exc}") from exc

    def to_dict(self) -> dict[str, Any]:
        out = {
            "schema_version": self.schema_version,
            "decision_route": self.decision_route.value,
            "action": self.action.to_dict(),
            "action_safety_proof": self.action_safety_proof.to_dict(),
        }
        if self.trusted_human_execution_confirmation is not None:
            out["trusted_human_execution_confirmation"] = dict(
                self.trusted_human_execution_confirmation
            )
        return out
